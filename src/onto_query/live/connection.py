"""Read-only connection to the business ry-cloud database."""
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[3]
KEY_MAP = {
    "RYCLOUD_HOST": "host",
    "RYCLOUD_PORT": "port",
    "RYCLOUD_DATABASE": "dbname",
    "RYCLOUD_USER": "user",
    "RYCLOUD_PASSWORD": "password",
    "RYCLOUD_SSLMODE": "sslmode",
}


def business_config() -> dict[str, str]:
    values = {}
    raw_keys = set()
    for raw in (ROOT / ".env.rycloud.local").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key in KEY_MAP:
            raw_keys.add(key)
            values[KEY_MAP[key]] = value.strip().strip("\"'")
    missing = sorted(set(KEY_MAP) - raw_keys)
    if missing:
        raise RuntimeError(f"Missing ry-cloud keys: {', '.join(missing)}")
    values["connect_timeout"] = "10"
    values["options"] = "-c default_transaction_read_only=on -c statement_timeout=30000"
    return values


def connect_business():
    return psycopg.connect(**business_config())
