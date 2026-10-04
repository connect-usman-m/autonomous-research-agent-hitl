
import os
from dataclasses import dataclass
from functools import lru_cache
from importlib import metadata

REQUIRED_ENV = ("GROQ_API_KEY", "GROQ_MODEL", "TAVILY_API_KEY")


def _version() -> str:
    try:
        return metadata.version("autonomous-research-agent")
    except metadata.PackageNotFoundError:
        return "0.0.0"


def _int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.environ.get(name, default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    cors_origins: list[str]
    max_concurrent_runs: int
    api_key: str | None
    version: str

    @classmethod
    def from_env(cls) -> "Settings":
        origins = os.environ.get("API_CORS_ORIGINS", "http://localhost:8501")
        return cls(
            host=os.environ.get("API_HOST", "127.0.0.1"),
            port=_int("API_PORT", 8000),
            cors_origins=[o.strip() for o in origins.split(",") if o.strip() and o.strip() != "*"],
            max_concurrent_runs=_int("API_MAX_CONCURRENT_RUNS", 2),
            api_key=os.environ.get("API_KEY") or None,
            version=_version(),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()


def missing_env() -> list[str]:
    return [key for key in REQUIRED_ENV if not os.environ.get(key)]