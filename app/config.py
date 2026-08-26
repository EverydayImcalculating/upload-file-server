from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Auth
    # Optional: gates only the admin delete endpoint. Leave unset to disable
    # admin delete entirely. Upload has no credential — see README.
    admin_api_key: str | None = None

    # Storage
    data_dir: str = "/data"

    # Limits
    max_upload_mb: int = 100
    default_expiry_hours: int = 168
    max_expiry_hours: int = 720
    max_failed_attempts: int = 10

    # Argon2id KDF cost parameters
    argon2_time_cost: int = 3
    argon2_memory_kb: int = 65536
    argon2_parallelism: int = 4

    # Network / deployment
    allowed_origins: str = ""
    behind_tls_proxy: bool = True
    trusted_hosts: str = "*"

    @property
    def upload_dir(self) -> str:
        return f"{self.data_dir}/uploads"

    @property
    def db_path(self) -> str:
        return f"{self.data_dir}/app.db"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]


settings = Settings()
