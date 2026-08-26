from pydantic import BaseModel


class UploadResponse(BaseModel):
    id: str
    expires_at: str
    burn_after_read: bool


class ErrorResponse(BaseModel):
    detail: str
