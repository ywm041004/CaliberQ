"""Local-only PostGIS test connection loading; never logs connection values."""

from pathlib import Path

import psycopg


ENV_PATH = Path(__file__).resolve().parents[2] / ".env.postgis.local"
_KEY_MAP = {
    "ONTO_TEST_PG_HOST": "host",
    "ONTO_TEST_PG_PORT": "port",
    "ONTO_TEST_PG_DATABASE": "dbname",
    "ONTO_TEST_PG_USER": "user",
    "ONTO_TEST_PG_PASSWORD": "password",
    "ONTO_TEST_PG_SSLMODE": "sslmode",
}


def load_postgis_config(path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator and key.strip() in _KEY_MAP:
            values[key.strip()] = value.strip().strip("\"'")

    missing = sorted(set(_KEY_MAP) - set(values))
    if missing:
        raise RuntimeError(f"Missing local PostGIS keys: {', '.join(missing)}")

    config = {_KEY_MAP[key]: value for key, value in values.items()}
    config["connect_timeout"] = "10"
    return config


def connect_postgis() -> psycopg.Connection:
    config = load_postgis_config()
    try:
        return psycopg.connect(**config)
    except Exception as exc:
        message = str(exc)
        for key, value in config.items():
            if value:
                message = message.replace(value, f"<redacted:{key}>")
        raise RuntimeError(
            f"PostGIS connection failed ({type(exc).__name__}): {message}"
        ) from None
