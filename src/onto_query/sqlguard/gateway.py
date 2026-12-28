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
# M0 has no catalog-validation entry point. Only these known built-in,
# read-only functions are accepted; every custom or schema-qualified call is
# rejected instead of relying on database privileges or a denylist.
_ALLOWED_FUNCTION_NAMES = frozenset(
    {
        "abs",
        "coalesce",
        "count",
        "date_trunc",
        "round",
        "sum",
        "st_area",
        "st_asewkt",
        "st_collectionextract",
        "st_difference",
        "st_dump",
        "st_equals",
        "st_geomfromewkt",
        "st_geomfromtext",
        "st_intersection",
        "st_isempty",
        "st_makevalid",
        "st_setsrid",
        "st_srid",
        "st_union",
    }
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
        if isinstance(node, exp.Operator):
            raise ValueError("PostgreSQL OPERATOR() syntax is not allowed")
        if isinstance(node, (exp.Binary, exp.Unary)):
            continue
        if isinstance(node, exp.Cast):
            cast_target = node.to.sql().lower()
            if cast_target not in {"geography", "geometry"}:
                raise ValueError(f"SQL cast target is not allowlisted: {cast_target}")
            continue
        if isinstance(node, exp.Func):
            function_name = (
                node.name.lower()
                if isinstance(node, exp.Anonymous)
                else node.sql_name().lower()
            )
            if isinstance(node.parent, exp.Dot):
                raise ValueError("Schema-qualified SQL functions are not allowed")
            if function_name not in _ALLOWED_FUNCTION_NAMES:
                raise ValueError(f"SQL function is not read-only allowlisted: {function_name}")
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
