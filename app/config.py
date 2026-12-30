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

    # One Okta application and one authorization server serve all logins.
    okta_issuer: str = ""
    okta_audience: str = "api://blog"
    okta_client_id: str = ""
    okta_client_secret: SecretStr = SecretStr("")
    okta_admin_group: str = Field(default="blog-admins", min_length=1)
    okta_agent_group: str = Field(default="blog-agents", min_length=1)

    # The chat agent. It uses the blog only through the MCP gateway of fast_api_blog_mcp.
    openai_api_key: SecretStr = SecretStr("")
    openai_chat_model: str = "gpt-4o-mini"
    mcp_gateway_url: str = "http://localhost:8100/me/mcp"

    chat_enabled: bool = False

    @model_validator(mode="after")
    def tidyAddresses(self) -> "Settings":
        """Remove the slash at the end of each address.

        Returns:
            The validated settings.
        """
        self.base_url = self.base_url.rstrip("/")
        self.allowed_origins = [origin.rstrip("/") for origin in self.allowed_origins]
        self.okta_issuer = self.okta_issuer.rstrip("/")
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
