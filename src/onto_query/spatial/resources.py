"""Installed PostGIS DDL resources."""

from importlib.resources import files


def schema_sql() -> str:
    """Return the M0 DDL from the installed package, not a worktree path."""
    return files("onto_query.spatial").joinpath("schema.sql").read_text(
        encoding="utf-8"
    )
