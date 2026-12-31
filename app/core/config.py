"""Application settings, read from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Every value the application reads from its environment.

    A value without a default here must be set in .env. See .env.example.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        # An error names the missing setting, but never shows passwords.
        hide_input_in_errors=True,
    )

    blog_name: str
    base_url: str
    # The React website, for links to posts.
    website_url: str
    # Websites that may call the API from a browser, such as the React app.
    allowed_origins: list[str] = []
    media_root: Path = PROJECT_ROOT / "media"

    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: SecretStr = SecretStr("")
    db_pool_size: int = Field(ge=1)
    db_max_overflow: int = Field(ge=0)

    redis_url: SecretStr | None = None
    redis_host: str
    redis_port: int
    redis_password: SecretStr = SecretStr("")

    # One Okta application and one authorization server serve all logins.
    okta_issuer: str = ""
    okta_audience: str
    okta_client_id: str = ""
    okta_client_secret: SecretStr = SecretStr("")
    okta_admin_group: str
    okta_agent_group: str

    # The optional chat assistant. See doc/chat-assistant.md.
    chat_enabled: bool = False
    openai_chat_model: str
    openai_embedding_model: str
    # The vector database of the assistant, in its own container.
    pgvector_host: str
    pgvector_port: int
    pgvector_db: str
    pgvector_user: str
    pgvector_password: SecretStr = SecretStr("")
    rag_collection: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,61}[a-z0-9]$")
    rag_max_distance: float = Field(ge=0, le=4)
    rag_debug: bool = False
    # What people without a sign-in may ask: each one per hour, and all together per day.
    visitor_questions_per_hour: int = Field(ge=0)
    visitor_questions_per_day: int = Field(ge=0)
    visitor_question_length: int = Field(ge=1, le=4000)

    @model_validator(mode="after")
    def tidyAddresses(self) -> "Settings":
        """Remove the slash at the end of each address.

        Returns:
            The validated settings.
        """
        self.base_url = self.base_url.rstrip("/")
        self.website_url = self.website_url.rstrip("/")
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
