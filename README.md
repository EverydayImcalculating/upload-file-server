# Secure Upload

A minimal, zero-knowledge encrypted file transfer service.

- **The server never stores your passphrase.** It's used only in-memory, per request, to derive a key via **Argon2id** and encrypt/decrypt with **AES-256-GCM**.
- Even someone with full access to the disk and database cannot read file contents or original filenames without the passphrase.
- Links are meaningless without the passphrase, and vice versa — send them through two different channels.

## How it works

1. An uploader visits the page, picks a file, and chooses a passphrase — no login or key required by default (see **Upload access control** below if you want one).
2. The server derives a one-time key from the passphrase (random salt, Argon2id), streams the file through AES-256-GCM, and writes only ciphertext to disk. The plaintext passphrase is discarded the moment the request ends.
3. The uploader gets back a link containing a random file ID. They share the link and passphrase separately with the recipient.
4. The recipient supplies the passphrase; the server re-derives the key and streams the decrypted file back. The passphrase *is* the access control for reading a file's contents.
5. Optional: auto-expire after N hours, or self-destruct after first download ("burn after read"). After **10** failed passphrase attempts a file is deleted automatically (brute-force protection).

## Upload access control

**Upload has no credential, by design** — anyone who can reach the page can upload. This keeps things frictionless for non-technical uploaders, but means anyone with the URL can use your server as free storage or fill your disk (a DoS risk). This is a deliberate tradeoff, not an oversight — mitigate it with whichever of these costs you the least friction:

- **Don't publish the upload URL.** The passphrase protects file *contents*, but the upload page itself has no secrecy by default — treat its URL like an unlisted link. (This is already the case if you're only reachable over NetBird.)
- **Restrict at the network/reverse-proxy layer** — a NetBird-only deployment already does this implicitly; if fronting with Nginx Proxy Manager instead, add an IP Access List on the Proxy Host, or put it behind an NPM Access List (HTTP Basic Auth) — the browser prompts once, no in-page field needed.
- `MAX_UPLOAD_MB` and the built-in upload rate limit (20/minute per IP) already cap the blast radius of casual abuse either way.

## Security notes (OWASP Top 10 alignment)

| Concern | Mitigation |
|---|---|
| A01 Broken Access Control | Download gated by the passphrase-derived key; file IDs are random UUIDs, validated with a strict regex before any DB/filesystem lookup. Upload is open by default (see **Upload access control**) or optionally gated by a constant-time-compared API key. |
| A02 Cryptographic Failures | AES-256-GCM (AEAD) with per-file random salt/nonce, Argon2id KDF (memory-hard), zero-knowledge design — passphrase never persisted or logged. HSTS + TLS termination at your reverse proxy. |
| A03 Injection | All SQLite access uses parameterized queries; no string-built SQL. Uploaded filenames are never used as disk paths (files are stored under a random UUID). |
| A04 Insecure Design | Failed-attempt counter + auto-delete stops passphrase brute forcing; rate limiting per IP+file; upload rate limit + size cap bound abuse of the open upload endpoint. |
| A05 Security Misconfiguration | Hardened Docker image (non-root, read-only rootfs, dropped capabilities), strict CSP/security headers, no debug endpoints (`/docs` disabled), generic error messages. |
| A06 Vulnerable Components | Pinned dependency versions in `requirements.txt`; slim base image; rebuild regularly to pick up patches. |
| A07 Auth Failures | Constant-time API key comparison when `ADMIN_API_KEY` is configured; passphrase brute-force triggers file deletion; admin delete refuses all requests rather than default-opening if no key is set. |
| A08 Data Integrity Failures | AES-GCM authenticates ciphertext — any tampering is detected and rejected before data is trusted. |
| A09 Logging Failures | Structured logs record file IDs, IPs, and outcomes — never passphrases or plaintext content. |
| A10 SSRF | No outbound requests are made based on user input. |

Additional hardening: strict CSP (`default-src 'self'`, no inline scripts), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, downloads always served as `application/octet-stream` with `Content-Disposition: attachment` (prevents stored-file XSS via browser rendering), body-size limits enforced both at the app and reverse-proxy layer.

## Deploy on a Raspberry Pi, reachable over NetBird

No reverse proxy or public exposure needed. NetBird already gives every peer an encrypted WireGuard tunnel and a private overlay IP — the app just needs to listen on the Pi, and peers connect straight to it over that tunnel.

1. **Get the project onto the Pi.** SSH into the Pi and clone it directly from GitHub:

   ```bash
   git clone https://github.com/EverydayImcalculating/upload-file-server.git ~/secure-upload
   cd ~/secure-upload
   ```

   If you're actively editing locally instead, `rsync` your working copy over as an alternative:

   ```bash
   rsync -av --exclude .venv --exclude data --exclude .git ~/secure-upload/ pi@<pi-lan-ip>:~/secure-upload/
   ```

   Either way, build **on the Pi itself** rather than cross-building — `python:3.12-slim` has native `arm64`/`armv7` images, so a plain `docker build` on the Pi just works without any `buildx --platform` juggling.

2. **Configure.** On the Pi:

   ```bash
   cd ~/secure-upload
   cp .env.example .env
   ```

   Defaults are already right for this setup: upload is open (no credential), `BEHIND_TLS_PROXY=false` (no HSTS, since there's no TLS termination — NetBird's WireGuard tunnel already encrypts everything in transit).

   If the Pi is a low-power model (Pi Zero 2 W / older Pi with ≤1GB RAM), consider lowering the Argon2 cost so encryption doesn't crawl: `ARGON2_MEMORY_KB=19456` (19MB, still within OWASP's minimum-recommended range) and `ARGON2_TIME_COST=4`.

   `docker-compose.yml` stores data in `./data` (bind-mounted to `/data` in the container), so it's a normal folder right in the project directory — easy to find, back up, or inspect. But the container runs as an unprivileged user (`uid 999`), so that folder needs to be owned by `999` before the first run, or the app will fail to start with `unable to open database file`:

   ```bash
   mkdir -p data/uploads
   docker run --rm -v "$(pwd)/data:/data" alpine chown -R 999:999 /data
   ```

   (This avoids needing `sudo` on the Pi — the throwaway container does the chown as root internally.)

3. **Run.** A prebuilt `linux/arm64` image is published at `f4th/upload-server:latest`, so the Pi doesn't need to build anything (skips any `apt-get`-during-build DNS headaches on constrained networks):

   ```bash
   docker compose pull
   docker compose up -d
   ```

   To build from source on the Pi instead (e.g. for local edits), use `docker compose up -d --build` — this overwrites the local `f4th/upload-server:latest` tag with a Pi-built image instead of pulling.

4. **Find the Pi's NetBird address.** On the Pi (with the NetBird client installed and connected):

   ```bash
   netbird status
   ```

   This shows the Pi's NetBird overlay IP (typically in the `100.x.x.x` range) and, if your NetBird setup has DNS enabled, a resolvable peer hostname too — both are also visible in the NetBird admin dashboard's peer list.

5. **Peers connect** by running the NetBird client themselves, joining the same network, then visiting `http://<pi-netbird-ip>:8081` (or the hostname, e.g. `http://raspberrypi.netbird.cloud:8081`) in a browser. No port forwarding, no domain, no cert — the tunnel *is* the security boundary for transport, and the passphrase is the security boundary for each file.

   (Port `8081` on the host, not `8000` — `docker-compose.yml` maps `8081:8000`. `8000` and `8080` are both commonly already taken on a Pi running Pi-hole/Nginx Proxy Manager. If `8081` is also taken on your setup, find a free one with: `for p in 8080 8081 8181 8443 9000 9080 18080; do sudo ss -tln | grep -q ":$p " || { echo "$p is free"; break; }; done`, then update the host side of the `ports:` mapping to match.)

6. **Optional extra isolation:** restrict port 8081 to only the NetBird interface so it's unreachable even from your regular LAN:

   ```bash
   sudo apt install ufw
   sudo ufw allow in on wt0 to any port 8081
   sudo ufw deny 8081
   sudo ufw enable
   ```

   (NetBird's interface is usually `wt0` — confirm with `ip a`.)

### Alternative: behind Nginx Proxy Manager

If you'd rather front it with a real domain and browser padlock instead of connecting directly over NetBird: build the same image, remove the `ports:` mapping from `docker-compose.yml`, put `secure-upload` on the same Docker network as your NPM container (`docker network connect <npm-network> secure-upload`, or add a `networks:` block pointing at NPM's network), then in NPM add a Proxy Host forwarding to `secure-upload:8000` with Force SSL enabled and `BEHIND_TLS_PROXY=true` set in `.env`. Also cap `client_max_body_size` in NPM's Advanced tab to match `MAX_UPLOAD_MB`.

## Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATA_DIR=./data
mkdir -p data/uploads
uvicorn app.main:app --reload
```

## Configuration reference

See `.env.example` for all environment variables (upload size limits, expiry defaults, Argon2 cost parameters, rate limiting knobs).

## Operational notes

- **Backups**: `data/app.db` (metadata) and `data/uploads/` (ciphertext) must be backed up together — they're useless without each other, and both are useless without the passphrases (which are never stored anywhere).
- **Expired file cleanup**: expired files are purged lazily on access and once at container startup. For long-idle deployments, consider adding a periodic call to a small cleanup script/cron hitting the DB, or restart the container periodically.
- **Losing the passphrase = losing the file.** There is no recovery mechanism, by design.
