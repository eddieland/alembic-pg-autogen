"""Comparator that compares the expressions of generated columns through PostgreSQL during autogenerate.

Alembic emits no operation when the expression of a generated column changes. With ``compare_server_default=True``, it
logs ``Computed default ... cannot be modified``. It compares the two expressions as text with spaces, parentheses, and
quotes removed. ``pg_get_expr()`` adds casts, so an expression that did not change can also give that warning.

This comparator adds the declared expression to an empty copy of the table and reads it back with ``pg_get_expr()``. It
compares the result with the catalog expression as a string. PostgreSQL evaluates neither expression. On PostgreSQL 17
and later, a changed expression gives :class:`~alembic_pg_autogen.ops.SetGenerationExpressionOp`, which renders as
``ALTER TABLE ... ALTER COLUMN ... SET EXPRESSION AS (...)``. The downgrade sets the old expression.

The comparator emits no operation and logs a warning in these cases. A person must drop and add the column:

- The server is PostgreSQL 16 or earlier. These versions have no ``SET EXPRESSION``.
- A column becomes generated, or stops being generated.

The comparator is a separate plugin (``alembic_pg_autogen.generated``). Add ``~alembic_pg_autogen.generated`` to
``autogenerate_plugins`` to disable it. It runs only for the ``postgresql`` dialect.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Final

from alembic.util import DispatchPriority, PriorityDispatchResult

from alembic_pg_autogen.canonicalize import canonicalize_generation_expressions, undouble_percents
from alembic_pg_autogen.inspect import current_schema, inspect_generated_columns
from alembic_pg_autogen.ops import SetGenerationExpressionOp

if TYPE_CHECKING:
    from typing import Any

    from alembic.autogenerate.api import AutogenContext
    from alembic.operations.ops import AlterColumnOp, ModifyTableOps
    from alembic.runtime.plugins import Plugin
    from sqlalchemy import Column, Table
    from sqlalchemy.engine import Connection, Dialect

log = logging.getLogger(__name__)

#: The first PostgreSQL major version with ``ALTER TABLE ... ALTER COLUMN ... SET EXPRESSION``.
_SET_EXPRESSION_VERSION: Final = 17


def setup(plugin: Plugin) -> None:
    """Register the generated column comparators with the Alembic plugin system."""
    plugin.add_autogenerate_comparator(
        _skip_alembic_computed_comparison,
        "column",
        "server_default",
        qualifier="postgresql",
        # At FIRST, the "postgresql" qualifier runs before every server default comparator of Alembic. Its STOP skips
        # the text comparison of Alembic, which gives a false warning for an expression that did not change.
        priority=DispatchPriority.FIRST,
    )
    plugin.add_autogenerate_comparator(
        _compare_generation_expressions,
        "table",
        "generation_expressions",
        qualifier="postgresql",
        # LAST puts the operations after the column operations of Alembic. A new expression can use a column that the
        # same migration adds.
        priority=DispatchPriority.LAST,
    )
    log.debug("alembic-pg-autogen generated column comparator registered")


def _skip_alembic_computed_comparison(
    autogen_context: AutogenContext,
    alter_column_op: AlterColumnOp,
    schema: str | None,
    tname: str,
    cname: str,
    conn_col: Column[Any],
    metadata_col: Column[Any],
) -> PriorityDispatchResult:
    """Stop the server default comparison for a generated column. The table comparator decides the column."""
    del autogen_context, alter_column_op, schema, tname, cname
    if conn_col.computed is not None or metadata_col.computed is not None:
        return PriorityDispatchResult.STOP
    return PriorityDispatchResult.CONTINUE


def _compare_generation_expressions(
    autogen_context: AutogenContext,
    modify_table_ops: ModifyTableOps,
    schema: str | None,
    table_name: str,
    conn_table: Table | None,
    metadata_table: Table | None,
) -> PriorityDispatchResult:
    """Emit :class:`SetGenerationExpressionOp` for each generated column with a changed expression."""
    # Alembic handles a table that exists on one side only. The expression is part of the CREATE TABLE.
    if conn_table is None or metadata_table is None:
        return PriorityDispatchResult.CONTINUE
    conn = autogen_context.connection
    if conn is None:  # offline autogenerate has no database for the comparison
        return PriorityDispatchResult.CONTINUE

    pairs = [
        (conn_table.c[column.name], column)
        for column in metadata_table.c
        if column.name in conn_table.c
        and (conn_table.c[column.name].computed is not None or column.computed is not None)
    ]
    if not pairs:
        return PriorityDispatchResult.CONTINUE

    table = f"{schema}.{table_name}" if schema else table_name
    declared: dict[str, str] = {}
    for conn_col, metadata_col in pairs:
        if conn_col.computed is None or metadata_col.computed is None:
            change = "becomes generated" if conn_col.computed is None else "stops being generated"
            log.warning(
                "Column %s.%s %s. PostgreSQL cannot change this in place. Autogenerate emits no operation. Drop and "
                "add the column in the migration.",
                table,
                metadata_col.name,
                change,
            )
            continue
        declared[metadata_col.name] = _declared_expression(metadata_col, autogen_context.dialect)
    if not declared:
        return PriorityDispatchResult.CONTINUE

    resolved_schema = schema if schema is not None else current_schema(conn)
    current = {
        info.column_name: info
        for info in inspect_generated_columns(conn, schemas=[resolved_schema], table_names=[table_name])
    }
    changed = {name: text for name, text in declared.items() if name in current and text != current[name].expression}
    if not changed:
        return PriorityDispatchResult.CONTINUE

    types = {name: metadata_table.c[name].type.compile(dialect=autogen_context.dialect) for name in changed}
    canonical = canonicalize_generation_expressions(
        conn, schema=resolved_schema, table_name=table_name, expressions=changed, types=types
    )
    for name, expression in changed.items():
        existing = current[name]
        if name in canonical and canonical[name] == existing.expression:
            continue
        if name not in canonical:
            log.warning(
                "Could not compare the generation expression of column %s.%s. Autogenerate emits the declared "
                "expression.",
                table,
                name,
            )
        if _major_version(conn) < _SET_EXPRESSION_VERSION:
            log.warning(
                "The generation expression of column %s.%s changed. PostgreSQL %d has no SET EXPRESSION. Autogenerate "
                "emits no operation. Drop and add the column in the migration.",
                table,
                name,
                _major_version(conn),
            )
            continue
        log.info("Detected changed generation expression on column %s.%s: %r", table, name, expression)
        modify_table_ops.ops.append(
            SetGenerationExpressionOp(
                table_name, name, expression, existing.expression, schema=schema, stored=existing.stored
            )
        )
    return PriorityDispatchResult.CONTINUE


def _declared_expression(column: Column[Any], dialect: Dialect) -> str:
    """Return the SQL text of the generation expression of *column*, as ``CREATE TABLE`` writes it."""
    assert column.computed is not None
    compiled = str(column.computed.sqltext.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))
    return undouble_percents(compiled, dialect)


def _major_version(conn: Connection) -> int:
    """Return the PostgreSQL major version of the server behind *conn*."""
    version = conn.dialect.server_version_info
    return int(version[0]) if version else 0
