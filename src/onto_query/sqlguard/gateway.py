from __future__ import annotations

from decimal import Decimal, InvalidOperation

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError


_HARD_MAX_LIMIT = 1000

_FORBIDDEN_NODE_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Lock,
)
_FORBIDDEN_FUNCTION_NAMES = {
    "nextval",
    "setval",
    "set_config",
    "pg_sleep",
    "pg_cancel_backend",
    "pg_terminate_backend",
    "pg_reload_conf",
    "pg_rotate_logfile",
    "pg_create_restore_point",
    "pg_switch_wal",
    "pg_wal_replay_pause",
    "pg_wal_replay_resume",
    "pg_promote",
    "pg_notify",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_stat_file",
    "pg_ls_dir",
    "pg_ls_logdir",
    "pg_ls_waldir",
    "pg_ls_archive_statusdir",
    "pg_ls_tmpdir",
    "pg_import_system_collations",
}
_FORBIDDEN_FUNCTION_PREFIXES = (
    "dblink",
    "postgres_fdw",
    "lo_",
    "pg_advisory_",
    "pg_replication_",
    "pg_logical_",
)


def assert_read_only_select(sql: str, max_limit: int = 1000) -> exp.Select:
    if (
        isinstance(max_limit, bool)
        or not isinstance(max_limit, int)
        or max_limit < 1
        or max_limit > _HARD_MAX_LIMIT
    ):
        raise ValueError(f"max_limit must be between 1 and {_HARD_MAX_LIMIT}")
    try:
        statements = parse(sql, read="postgres")
    except SqlglotError as exc:
        raise ValueError("Invalid SQL") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise ValueError("Exactly one SELECT statement is required")

    statement = statements[0]
    if statement.args.get("into") is not None:
        raise ValueError("SELECT INTO is not allowed")
    for node in statement.walk():
        if isinstance(node, exp.Select) and node.args.get("into") is not None:
            raise ValueError("SELECT INTO is not allowed")
        if isinstance(node, _FORBIDDEN_NODE_TYPES):
            raise ValueError(f"Forbidden SQL operation: {type(node).__name__}")
        if isinstance(node, exp.Func):
            function_name = node.name.lower()
            if function_name in _FORBIDDEN_FUNCTION_NAMES or function_name.startswith(
                _FORBIDDEN_FUNCTION_PREFIXES
            ):
                raise ValueError(f"Forbidden SQL function: {function_name}")
    if statement.args.get("limit") is None:
        raise ValueError("A top-level LIMIT is required")
    limit_expression = statement.args["limit"].expression
    if not isinstance(limit_expression, exp.Literal) or limit_expression.is_string:
        raise ValueError("LIMIT must be a positive integer literal")
    try:
        limit = Decimal(limit_expression.this)
    except InvalidOperation as exc:
        raise ValueError("LIMIT must be a positive integer literal") from exc
    if (
        not limit.is_finite()
        or limit != limit.to_integral_value()
        or limit < 1
        or limit > max_limit
    ):
        raise ValueError(f"LIMIT must be between 1 and {max_limit}")
    return statement
