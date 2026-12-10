"""Settings from environment variables and an optional ``.env`` at the project root.

Real environment variables win over ``.env``. Use ``get_settings()``; tests may
call ``reset_settings()`` after changing the environment.

Variables: ORECHAIN_DATA_DIR, ORECHAIN_DATABASE_URL, ORECHAIN_RAW_DIR,
ORECHAIN_SEEDS_DIR, ORECHAIN_HOST, ORECHAIN_PORT, ORECHAIN_SESSION_SECRET,
ORECHAIN_DEV_NO_AUTH, ORECHAIN_COOKIE_SECURE.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

# backend/orechain/core/config.py -> project root is three levels above core/
ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = ROOT_DIR / "backend"


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines; ignores blanks and ``#`` comments, strips quotes."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    data_dir: Path
    raw_dir: Path
    seeds_dir: Path
    database_url: str
    host: str
    port: int
    dev_no_auth: bool
    cookie_secure: bool = False  # session cookie sent over HTTPS only
    _session_secret: str | None = None

    @property
    def session_secret(self) -> str:
        """Secret from env, else ``<data>/secret.key`` (created on first use)."""
        if self._session_secret:
            return self._session_secret
        key_file = self.data_dir / "secret.key"
        if key_file.is_file():
            value = key_file.read_text(encoding="utf-8").strip()
            if value:
                return value
        self.data_dir.mkdir(parents=True, exist_ok=True)
        value = secrets.token_urlsafe(48)
        key_file.write_text(value, encoding="utf-8")
        return value

    def __repr__(self) -> str:  # never print the secret
        return (f"Settings(data_dir={self.data_dir!s}, database_url={self.database_url!r}, "
                f"host={self.host!r}, port={self.port}, dev_no_auth={self.dev_no_auth}, "
                f"cookie_secure={self.cookie_secure})")


def load_settings(env: dict[str, str] | None = None) -> Settings:
    merged = parse_env_file(ROOT_DIR / ".env")
    merged.update(os.environ if env is None else env)
    get = merged.get

    data_dir = Path(get("ORECHAIN_DATA_DIR") or ROOT_DIR / "data").resolve()
    raw_dir = Path(get("ORECHAIN_RAW_DIR") or data_dir / "raw").resolve()
    seeds_dir = Path(get("ORECHAIN_SEEDS_DIR") or ROOT_DIR / "seeds").resolve()
    db_url = get("ORECHAIN_DATABASE_URL") or f"sqlite:///{(data_dir / 'app.db').as_posix()}"
    return Settings(
        root_dir=ROOT_DIR,
        data_dir=data_dir,
        raw_dir=raw_dir,
        seeds_dir=seeds_dir,
        database_url=db_url,
        host=get("ORECHAIN_HOST") or "127.0.0.1",
        port=int(get("ORECHAIN_PORT") or 8000),
        dev_no_auth=_truthy(get("ORECHAIN_DEV_NO_AUTH")),
        cookie_secure=_truthy(get("ORECHAIN_COOKIE_SECURE")),
        _session_secret=get("ORECHAIN_SESSION_SECRET") or None,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def reset_settings() -> None:
    get_settings.cache_clear()
