"""Application settings, read from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Every value the application reads from its environment."""

    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    blog_name: str = "FastAPI Blog"
    base_url: str = "http://localhost:8000"
    # Websites that may call the API from a browser, such as the React app.
    allowed_origins: list[str] = []
    media_root: Path = PROJECT_ROOT / "media"

    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str = "fastapi_blog"
    db_user: str = "fastapi_user"
    db_password: SecretStr = SecretStr("")
    db_pool_size: int = Field(default=20, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)

    redis_url: SecretStr | None = None
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: SecretStr = SecretStr("")

    okta_user_issuer: str = ""
    okta_user_audience: str = "api://blog-user"
    okta_user_client_id: str = ""
    okta_user_client_secret: SecretStr = SecretStr("")

    okta_admin_issuer: str = ""
    okta_admin_audience: str = "api://blog-admin"
    okta_admin_client_id: str = ""
    okta_admin_client_secret: SecretStr = SecretStr("")
    okta_admin_group: str = Field(default="blog-admins", min_length=1)
    okta_allow_shared_issuer: bool = False

    chat_enabled: bool = False

    @model_validator(mode="after")
    def checkSettings(self) -> "Settings":
        """Tidy the addresses and make sure that the two logins are separate.

        Returns:
            The validated settings.

        Raises:
            ValueError: If both logins use one client, or share an issuer
                without the explicit opt-in.
        """
        self.base_url = self.base_url.rstrip("/")
        self.allowed_origins = [origin.rstrip("/") for origin in self.allowed_origins]
        self.okta_user_issuer = self.okta_user_issuer.rstrip("/")
        self.okta_admin_issuer = self.okta_admin_issuer.rstrip("/")

        if self.okta_user_client_id != "" and self.okta_user_client_id == self.okta_admin_client_id:
            raise ValueError("OKTA_USER_CLIENT_ID and OKTA_ADMIN_CLIENT_ID must be different")

        sharesIssuer = self.okta_user_issuer != "" and self.okta_user_issuer == self.okta_admin_issuer
        if sharesIssuer and not self.okta_allow_shared_issuer:
            raise ValueError(
                "OKTA_USER_ISSUER and OKTA_ADMIN_ISSUER must be different. "
                "Set OKTA_ALLOW_SHARED_ISSUER=true only if your Okta plan has a single authorization server."
            )
        return self

    def buildDatabaseUrl(self) -> URL:
        """Build the SQLAlchemy address of the PostgreSQL database.

        Returns:
            The database URL, with the password safely escaped.
        """
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value() or None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )

    def usesHttps(self) -> bool:
        """Tell whether the API has an https:// address.

        Returns:
            True when BASE_URL starts with https://.
        """
        return self.base_url.startswith("https://")


# lru_cache remembers the result, so the settings are read only once.
@lru_cache(maxsize=1)
def getSettings() -> Settings:
    """Load the settings once and reuse them.

    Returns:
        The application settings.

    Raises:
        pydantic.ValidationError: If a value is missing or invalid.
    """
    return Settings()
