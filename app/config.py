import os

from dotenv import load_dotenv

load_dotenv()


def _database_url():
    """Return a SQLAlchemy-compatible DATABASE_URL.

    Render (and Heroku) set DATABASE_URL with the ``postgres://`` scheme.
    Additionally, SQLAlchemy 2.1+ defaults 'postgresql://' to the 'psycopg' (v3) driver,
    whereas 'psycopg2-binary' is installed. We normalize postgres:// and postgresql://
    to 'postgresql+psycopg2://' so it connects reliably across all environments.
    """
    url = os.getenv("DATABASE_URL", "sqlite:///erap.db")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PROPAGATE_EXCEPTIONS = False


class DevelopmentConfig(Config):
    DEBUG = True
    PROPAGATE_EXCEPTIONS = False


class TestingConfig(Config):
    DEBUG = False
    TESTING = True
    WTF_CSRF_ENABLED = False
    PROPAGATE_EXCEPTIONS = False


class ProductionConfig(Config):
    DEBUG = False
    PROPAGATE_EXCEPTIONS = False

    # Secure cookie defaults for production behind HTTPS
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # PostgreSQL connection-pool tuning (sensible defaults for Render free/starter)
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": 5,
        "max_overflow": 10,
    }

    @staticmethod
    def init_app(app):
        """Validate required production settings at startup."""
        if not app.config.get("SECRET_KEY"):
            raise RuntimeError(
                "SECRET_KEY environment variable is required in production. "
                'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
            )


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}

