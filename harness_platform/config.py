"""Platform configuration via pydantic-settings."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Platform server settings loaded from environment variables."""

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:80"]

    # Database
    database_url: str = "postgresql+asyncpg://harness:harness@localhost:5432/harness_platform"

    # Auth
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_days: int = 30

    # Daemon
    daemon_heartbeat_interval: int = 30   # seconds
    daemon_offline_threshold: int = 90    # seconds without heartbeat → offline

    # Task
    task_dispatch_timeout: int = 300      # 5 min for dispatched-but-never-started
    task_run_timeout: int = 9000          # 2.5 hours max run time
    task_max_retries: int = 2

    model_config = {"env_prefix": "PLATFORM_", "env_file": ".env"}


settings = Settings()
