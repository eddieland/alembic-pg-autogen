"""Comparator that compares column server defaults through PostgreSQL during autogenerate.

Alembic compares server defaults only under ``compare_server_default=True``. On PostgreSQL it then runs
``SELECT <catalog default> = <metadata default>``. That query compares two values, not two expressions. A ``json``
default has no ``=`` operator and stops the run. A ``nextval()`` default advances its sequence. A literal ``NULL``
default never converges, because PostgreSQL stores no default for it.

This comparator applies the declared default to an empty copy of the table with ``SET DEFAULT``. It reads the stored
default with ``pg_get_expr()``. It reads the catalog default through the same deparse, and compares the two strings.
PostgreSQL evaluates neither default. When the column type also changes, the copy gets the new type first.

The comparator runs for the ``postgresql`` dialect at :attr:`~alembic.util.DispatchPriority.FIRST`, before the server
default comparators of Alembic. For a column that it compares, it returns ``STOP``. The value comparison of Alembic
then does not run for that column. The comparator leaves a column to Alembic in these cases:

- ``compare_server_default`` is a callable.
- The column is computed or an identity column.
- The column is the ``SERIAL`` column of its table.
- The default is not a plain ``DefaultClause``.

When PostgreSQL rejects the declared default on the copy, the comparator emits the change and logs a warning.

The comparator is a separate plugin (``alembic_pg_autogen.serverdefaults``). Add ``~alembic_pg_autogen.serverdefaults``
to ``autogenerate_plugins`` to disable it.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from alembic.util import DispatchPriority, PriorityDispatchResult
from sqlalchemy.schema import DefaultClause
from sqlalchemy.types import NullType

from alembic_pg_autogen.canonicalize import canonicalize_server_defaults
from alembic_pg_autogen.inspect import current_schema, inspect_server_defaults

if TYPE_CHECKING:
    from typing import Any

    from alembic.autogenerate.api import AutogenContext
    from alembic.operations.ops import AlterColumnOp
    from alembic.runtime.plugins import Plugin
    from sqlalchemy import Column
    from sqlalchemy.engine import Dialect

log = logging.getLogger(__name__)


def setup(plugin: Plugin) -> None:
    """Register the server default comparator with the Alembic plugin system."""
    plugin.add_autogenerate_comparator(
        _compare_server_default,
        "column",
        "server_default",
        qualifier="postgresql",
        # The dispatcher runs the "postgresql" qualifier before "default" at each priority. At FIRST, this comparator
        # therefore runs before every server default comparator of Alembic, and its STOP skips them for the column.
        priority=DispatchPriority.FIRST,
    )
    log.debug("alembic-pg-autogen server default comparator registered")


def _compare_server_default(
    autogen_context: AutogenContext,
    alter_column_op: AlterColumnOp,
    schema: str | None,
    tname: str,
    cname: str,
    conn_col: Column[Any],
    metadata_col: Column[Any],
) -> PriorityDispatchResult:
    """Set ``modify_server_default`` when the canonical declared default differs from the catalog default."""
    conn = autogen_context.connection
    if conn is None or not _compares(autogen_context, conn_col, metadata_col):
        return PriorityDispatchResult.CONTINUE

    resolved_schema = schema if schema is not None else current_schema(conn)
    current = {
        info.column_name: info.expression
        for info in inspect_server_defaults(conn, schemas=[resolved_schema], table_names=[tname])
    }.get(cname)
    declared = _declared_default(metadata_col, autogen_context.dialect)
    alter_column_op.existing_server_default = conn_col.server_default

    canonical = declared
    if declared is not None and declared != current:
        types: dict[str, str] = {}
        if _type_changes(autogen_context, conn_col, metadata_col):
            types[cname] = metadata_col.type.compile(dialect=autogen_context.dialect)
        normalized = canonicalize_server_defaults(
            conn, schema=resolved_schema, table_name=tname, defaults={cname: declared}, types=types
        )
        if cname not in normalized:
            log.warning(
                "Could not compare the server default of column %s.%s. Autogenerate emits the declared default.",
                tname,
                cname,
            )
            alter_column_op.modify_server_default = metadata_col.server_default
            return PriorityDispatchResult.STOP
        canonical = normalized[cname]

    if canonical != current:
        alter_column_op.modify_server_default = metadata_col.server_default
        log.info("Detected changed server default on column %s.%s: %r to %r", tname, cname, current, canonical)
    return PriorityDispatchResult.STOP


def _compares(autogen_context: AutogenContext, conn_col: Column[Any], metadata_col: Column[Any]) -> bool:
    """Return whether this comparator decides the server default of the column, and not Alembic."""
    if callable(autogen_context.migration_context._user_compare_server_default):  # pyright: ignore[reportPrivateUsage]
        return False
    if any(column.computed is not None or column.identity is not None for column in (conn_col, metadata_col)):
        return False
    if metadata_col.server_default is None:
        # A SERIAL column has a sequence default in the catalog and none in the model.
        return metadata_col.table._autoincrement_column is not metadata_col  # pyright: ignore[reportPrivateUsage]
    return type(metadata_col.server_default) is DefaultClause and not metadata_col.server_default.for_update


def _type_changes(autogen_context: AutogenContext, conn_col: Column[Any], metadata_col: Column[Any]) -> bool:
    """Return whether autogenerate changes the type of the column, with the same rules as the type comparators."""
    if any(column.type._type_affinity is NullType for column in (conn_col, metadata_col)):  # pyright: ignore[reportPrivateUsage]
        return False
    context = autogen_context.migration_context
    user_compare = context._user_compare_type  # pyright: ignore[reportPrivateUsage]
    if user_compare is False:
        return False
    if callable(user_compare):
        changed = user_compare(context, conn_col, metadata_col, conn_col.type, metadata_col.type)
        if changed is not None:
            return bool(changed)
    return bool(context.impl.compare_type(conn_col, metadata_col))  # pyright: ignore[reportUnknownMemberType]


def _declared_default(column: Column[Any], dialect: Dialect) -> str | None:
    """Return the SQL text that ``CREATE TABLE`` writes for the server default of *column*, or *None*."""
    # ``get_column_default_string`` reads only the column. A compiler without a statement compiles nothing.
    compiler = dialect.ddl_compiler(dialect, None)  # pyright: ignore[reportArgumentType]
    return compiler.get_column_default_string(column)
