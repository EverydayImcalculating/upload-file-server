import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from starlette.background import BackgroundTask

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.base import BaseHTTPMiddleware

from . import crypto, db
from .config import settings
from .schemas import UploadResponse
from .security import (
    SecurityHeadersMiddleware,
    download_rate_key,
    limiter,
    require_admin_key,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("secure-upload")

FILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
CHUNK_SIZE = 1024 * 1024  # 1 MiB


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    removed = db.purge_expired()
    if removed:
        log.info("startup cleanup removed %d expired file(s)", removed)
    yield


app = FastAPI(
    title="Secure Upload",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SecurityHeadersMiddleware)

if settings.trusted_hosts_list and settings.trusted_hosts_list != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)

if settings.allowed_origins_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["X-Api-Key", "X-Passphrase", "Content-Type"],
    )


class ContentLengthGuard(BaseHTTPMiddleware):
    """Best-effort early rejection of oversized bodies before we start
    parsing multipart data. The authoritative limit should also be
    enforced at the reverse proxy (see Caddyfile)."""

    async def dispatch(self, request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl is not None:
            try:
                if int(cl) > settings.max_upload_bytes + (1024 * 1024):
                    return _too_large()
            except ValueError:
                pass
        return await call_next(request)


def _too_large():
    from starlette.responses import JSONResponse

    return JSONResponse(status_code=413, content={"detail": "file too large"})


app.add_middleware(ContentLengthGuard)

static_dir = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(static_dir / "index.html")


@app.get("/healthz", include_in_schema=False)
async def healthz():
    return {"status": "ok"}


def _validate_file_id(file_id: str) -> None:
    if not FILE_ID_RE.match(file_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")


def _sanitized_filename(name: str) -> str:
    name = os.path.basename(name or "file")
    name = name.strip().replace("\x00", "")
    return name[:255] or "file"


@app.post("/api/upload", response_model=UploadResponse)
@limiter.limit("20/minute")
async def upload_file(
    request: Request,
    file: UploadFile,
    passphrase: str = Form(...),
    expiry_hours: int = Form(default=settings.default_expiry_hours),
    burn_after_read: bool = Form(default=False),
):
    if len(passphrase) < 10:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="passphrase must be at least 10 characters",
        )
    expiry_hours = max(1, min(expiry_hours, settings.max_expiry_hours))

    file_id = uuid.uuid4().hex
    salt = crypto.new_salt()
    key = crypto.derive_key(passphrase, salt)
    aad = file_id.encode("utf-8")

    nonce = crypto.new_nonce()
    encryptor = crypto.StreamEncryptor(key, nonce, aad)

    final_path = Path(settings.upload_dir) / file_id
    tmp_path = Path(settings.upload_dir) / f"{file_id}.tmp"

    total = 0
    try:
        with open(tmp_path, "wb") as out:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="file too large",
                    )
                out.write(encryptor.update(chunk))
            tail, tag = encryptor.finalize()
            if tail:
                out.write(tail)
    except HTTPException:
        tmp_path.unlink(missing_ok=True)
        raise
    except Exception:
        tmp_path.unlink(missing_ok=True)
        log.exception("upload failed while writing ciphertext")
        raise HTTPException(status_code=500, detail="upload failed")
    finally:
        await file.close()

    safe_name = _sanitized_filename(file.filename or "file")
    fn_nonce = crypto.new_nonce()
    fn_ct, fn_tag = crypto.encrypt_bytes(key, fn_nonce, safe_name.encode("utf-8"), aad)

    try:
        expires_at = db.insert_file(
            file_id=file_id,
            salt=salt,
            nonce=nonce,
            tag=tag,
            filename_nonce=fn_nonce,
            filename_tag=fn_tag,
            filename_ct=fn_ct,
            size_bytes=total,
            expiry_hours=expiry_hours,
            burn_after_read=burn_after_read,
        )
    except Exception:
        tmp_path.unlink(missing_ok=True)
        log.exception("upload failed while writing metadata")
        raise HTTPException(status_code=500, detail="upload failed")

    os.replace(tmp_path, final_path)
    log.info("upload id=%s size=%d expires=%s burn=%s", file_id, total, expires_at, burn_after_read)

    return UploadResponse(id=file_id, expires_at=expires_at, burn_after_read=burn_after_read)


@app.get("/api/files/{file_id}/download")
@limiter.limit("10/minute", key_func=download_rate_key)
async def download_file(
    request: Request,
    file_id: str,
    x_passphrase: str = Header(default=""),
):
    _validate_file_id(file_id)

    row = db.get_file(file_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    if db.is_expired(row):
        db.delete_file(file_id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    if row["failed_attempts"] >= settings.max_failed_attempts:
        db.delete_file(file_id)
        log.warning("id=%s deleted after exceeding failed attempt threshold", file_id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    if not x_passphrase:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="passphrase required")

    aad = file_id.encode("utf-8")
    key = crypto.derive_key(x_passphrase, row["salt"])

    try:
        filename_bytes = crypto.decrypt_bytes(
            key, row["filename_nonce"], row["filename_ct"], row["filename_tag"], aad
        )
    except crypto.DecryptionError:
        attempts = db.increment_failed_attempts(file_id)
        log.warning("id=%s failed decrypt attempt %d", file_id, attempts)
        if attempts >= settings.max_failed_attempts:
            db.delete_file(file_id)
            log.warning("id=%s self-destructed after too many failed attempts", file_id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid passphrase")

    filename = filename_bytes.decode("utf-8", errors="replace")
    file_path = Path(settings.upload_dir) / file_id
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")

    decryptor = crypto.StreamDecryptor(key, row["nonce"], row["tag"], aad)
    burn = bool(row["burn_after_read"])

    def stream():
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break
                yield decryptor.update(chunk)
        # Filename was already authenticated with the same key/AAD context,
        # so a wrong passphrase is rejected before any file bytes are sent.
        # finalize() re-validates the body's own GCM tag for integrity.
        tail = decryptor.finalize()
        if tail:
            yield tail

    quoted = quote(filename)
    headers = {
        "Content-Disposition": f"attachment; filename=\"file\"; filename*=UTF-8''{quoted}",
        "Content-Length": str(row["size_bytes"]),
    }
    log.info("download id=%s burn=%s", file_id, burn)
    return StreamingResponse(
        stream(),
        media_type="application/octet-stream",
        headers=headers,
        background=BackgroundTask(db.delete_file, file_id) if burn else None,
    )


@app.delete("/api/files/{file_id}", dependencies=[Depends(require_admin_key)])
async def delete_file_admin(file_id: str):
    _validate_file_id(file_id)
    row = db.get_file(file_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    db.delete_file(file_id)
    log.info("admin delete id=%s", file_id)
    return {"status": "deleted"}
