"""Render functions for emitting migration code for PostgreSQL objects."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from alembic.autogenerate.render import render_op, renderers
from alembic.operations.ops import CreateCheckConstraintOp
from sqlalchemy import text
from sqlalchemy.dialects.postgresql.base import PGDialect

from alembic_pg_autogen.canonicalize import escape_sql_colons
from alembic_pg_autogen.ops import (
    AlterGrantOptionOp,
    CreateCheckConstraintNotValidOp,
    CreateCheckConstraintTextOp,
    CreateFunctionOp,
    CreateIndexConcurrentlyOp,
    CreateTriggerOp,
    CreateViewOp,
    DropFunctionOp,
    DropIndexConcurrentlyOp,
    DropTriggerOp,
    DropViewOp,
    GrantPrivilegesOp,
    NoOp,
    ReplaceFunctionOp,
    ReplaceTriggerOp,
    ReplaceViewOp,
    RevokePrivilegesOp,
    SetGenerationExpressionOp,
    ValidateConstraintOp,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from collections.abc import Set as AbstractSet
    from typing import Final

    from alembic.autogenerate.api import AutogenContext
    from alembic.operations.ops import MigrateOperation

    from alembic_pg_autogen.inspect import GrantInfo

_PREPARER: Final = PGDialect(paramstyle="named").identifier_preparer
"""Quote identifiers for DDL that ``op.execute()`` runs.

The preparer of a ``pyformat`` dialect, such as psycopg, doubles each ``%`` in an identifier. ``op.execute()`` does not
undo that, so a table named ``50%off`` would become ``"50%%off"`` in the migration and fail. The ``named`` paramstyle
does not double ``%``. The quoting rules and reserved words are the same, because the dialect is the same.
"""


@renderers.dispatch_for(CreateFunctionOp)
def _render_create_function(_autogen_context: AutogenContext, op: CreateFunctionOp) -> str:
    """Render a CREATE OR REPLACE FUNCTION via op.execute()."""
    return _render_execute(op.desired.definition)


@renderers.dispatch_for(ReplaceFunctionOp)
def _render_replace_function(_autogen_context: AutogenContext, op: ReplaceFunctionOp) -> str:
    """Render a CREATE OR REPLACE FUNCTION (replace) via op.execute()."""
    return _render_execute(op.desired.definition)


@renderers.dispatch_for(DropFunctionOp)
def _render_drop_function(_autogen_context: AutogenContext, op: DropFunctionOp) -> str:
    """Render a DROP FUNCTION via op.execute().

    The drop half of a drop and create also renders a comment above the statement that says why.
    """
    import postgast

    drop = _render_execute(postgast.to_drop(op.current.definition))
    if op.recreate:
        return f"{_RECREATE_FUNCTION_COMMENT}\n{drop}"
    return drop


@renderers.dispatch_for(CreateTriggerOp)
def _render_create_trigger(_autogen_context: AutogenContext, op: CreateTriggerOp) -> str:
    """Render a CREATE TRIGGER via op.execute()."""
    return _render_execute(op.desired.definition)


@renderers.dispatch_for(ReplaceTriggerOp)
def _render_replace_trigger(_autogen_context: AutogenContext, op: ReplaceTriggerOp) -> list[str]:
    """Render DROP TRIGGER + CREATE TRIGGER via two op.execute() calls."""
    import postgast

    drop = _render_execute(postgast.to_drop(op.current.definition))
    create = _render_execute(op.desired.definition)
    return [drop, create]


@renderers.dispatch_for(DropTriggerOp)
def _render_drop_trigger(_autogen_context: AutogenContext, op: DropTriggerOp) -> str:
    """Render a DROP TRIGGER via op.execute()."""
    import postgast

    return _render_execute(postgast.to_drop(op.current.definition))


@renderers.dispatch_for(CreateViewOp)
def _render_create_view(_autogen_context: AutogenContext, op: CreateViewOp) -> str:
    """Render a CREATE OR REPLACE VIEW via op.execute()."""
    return _render_execute(op.desired.definition)


@renderers.dispatch_for(ReplaceViewOp)
def _render_replace_view(_autogen_context: AutogenContext, op: ReplaceViewOp) -> str:
    """Render a CREATE OR REPLACE VIEW (replace) via op.execute().

    The statement removes each option that the new definition does not have. A comment above the statement names these
    options, because the view can have an option that only an ``ALTER VIEW`` set.
    """
    replace = _render_execute(op.desired.definition)
    removed = _view_options(op.current.definition) - _view_options(op.desired.definition)
    if removed:
        return f"{_REMOVED_VIEW_OPTIONS_COMMENT.format(', '.join(sorted(removed)))}\n{replace}"
    return replace


@renderers.dispatch_for(DropViewOp)
def _render_drop_view(_autogen_context: AutogenContext, op: DropViewOp) -> str:
    """Render a DROP VIEW via op.execute().

    Unlike the other renderers, this one builds DDL from catalog identifiers rather than echoing a definition that
    PostgreSQL already quoted, so the schema and view name go through :data:`_PREPARER`.  Without it a view named
    ``Order Summary`` or ``orderView`` would render a migration that fails at runtime.

    The drop half of a drop and create also renders a comment above the statement that says why.
    """
    qualified = f"{_PREPARER.quote_schema(op.current.schema)}.{_PREPARER.quote(op.current.name)}"
    drop = _render_execute(f"DROP VIEW {qualified}")
    if op.recreate:
        return f"{_RECREATE_VIEW_COMMENT}\n{drop}"
    return drop


@renderers.dispatch_for(GrantPrivilegesOp)
def _render_grant_privileges(_autogen_context: AutogenContext, op: GrantPrivilegesOp) -> str:
    """Render a ``GRANT ... ON ... TO ...`` via op.execute()."""
    privileges, target, grantee = _grant_parts(op.grants, all_privileges=op.all_privileges)
    option = " WITH GRANT OPTION" if op.grants[0].grantable else ""
    return _render_execute(f"GRANT {privileges} ON {target} TO {grantee}{option}")


@renderers.dispatch_for(RevokePrivilegesOp)
def _render_revoke_privileges(_autogen_context: AutogenContext, op: RevokePrivilegesOp) -> str:
    """Render a ``REVOKE ... ON ... FROM ...`` via op.execute(), or a comment when the ``DROP`` does the revoke.

    The implicit form renders ``pass`` before the comment, so a body that holds nothing else stays valid Python. The
    statement in the comment goes through ``repr()``. An identifier can hold a line break, and a raw line break would
    end the comment and turn the rest of the identifier into Python source.
    """
    privileges, target, grantee = _grant_parts(op.grants, all_privileges=op.all_privileges)
    statement = f"REVOKE {privileges} ON {target} FROM {grantee}"
    if op.implicit:
        return f"pass  # The DROP of the object in this migration does: {statement!r}"
    return _render_execute(statement)


@renderers.dispatch_for(AlterGrantOptionOp)
def _render_alter_grant_option(_autogen_context: AutogenContext, op: AlterGrantOptionOp) -> str:
    """Render ``GRANT ... WITH GRANT OPTION`` or ``REVOKE GRANT OPTION FOR ...`` via op.execute()."""
    privileges, target, grantee = _grant_parts(op.grants, all_privileges=op.all_privileges)
    if op.grants[0].grantable:
        return _render_execute(f"GRANT {privileges} ON {target} TO {grantee} WITH GRANT OPTION")
    return _render_execute(f"REVOKE GRANT OPTION FOR {privileges} ON {target} FROM {grantee}")


@renderers.dispatch_for(ValidateConstraintOp)
def _render_validate_constraint(_autogen_context: AutogenContext, op: ValidateConstraintOp) -> str:
    """Render an ALTER TABLE ... VALIDATE CONSTRAINT via op.execute().

    The identifiers come from the catalog, so they go through :data:`_PREPARER` as in :func:`_render_drop_view`.  The
    schema qualifier is omitted when the operation carries no schema.
    """
    table = _PREPARER.quote(op.table_name)
    if op.schema is not None:
        table = f"{_PREPARER.quote_schema(op.schema)}.{table}"
    return _render_execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {_PREPARER.quote(op.constraint_name)}")


@renderers.dispatch_for(SetGenerationExpressionOp)
def _render_set_generation_expression(_autogen_context: AutogenContext, op: SetGenerationExpressionOp) -> str:
    """Render an ALTER TABLE ... ALTER COLUMN ... SET EXPRESSION AS via op.execute().

    The identifiers go through :data:`_PREPARER` as in :func:`_render_validate_constraint`. :func:`_render_execute`
    escapes the colons.
    """
    table = _PREPARER.quote(op.table_name)
    if op.schema is not None:
        table = f"{_PREPARER.quote_schema(op.schema)}.{table}"
    column = _PREPARER.quote(op.column_name)
    return _render_execute(f"ALTER TABLE {table} ALTER COLUMN {column} SET EXPRESSION AS ({op.expression})")


@renderers.dispatch_for(CreateCheckConstraintTextOp)
def _render_create_check_constraint_text(autogen_context: AutogenContext, op: CreateCheckConstraintTextOp) -> str:
    r"""Render Alembic's own ``create_check_constraint(...)`` call with the condition text exactly as the op holds it.

    Alembic's renderer compiles the condition, which doubles each ``%`` on a ``pyformat`` dialect and removes the
    escapes of ``\:``. The function compiles the condition the same way and puts the op's own text in place of that
    one rendered string. Everything else in the call stays as Alembic renders it.
    """
    render_parent = renderers.dispatch(CreateCheckConstraintOp)
    call = render_parent(autogen_context, op)
    assert isinstance(call, str), call
    if not isinstance(op.condition, str):
        return call
    compiled = autogen_context.migration_context.impl.render_ddl_sql_expr(text(op.condition))
    return call.replace(repr(compiled), repr(op.condition), 1)


@renderers.dispatch_for(CreateCheckConstraintNotValidOp)
def _render_create_check_constraint_not_valid(
    autogen_context: AutogenContext, op: CreateCheckConstraintNotValidOp
) -> list[str]:
    """Render Alembic's own ``create_check_constraint(...)`` call with ``postgresql_not_valid=True`` appended.

    Alembic's renderer for the parent class handles naming conventions, expression rendering, the schema argument, and
    the ``batch_op.`` prefix.  Before Alembic 1.20 it ignores dialect keywords.  Delegating to it and rewriting the
    closing parenthesis keeps every one of those behaviors.  Alembic 1.20 renders the dialect keywords itself, so the
    keyword is appended only when the call lacks it.  A narrowed value set also gets a comment that asks for a backfill.
    """
    call = _render_create_check_constraint_text(autogen_context, op)
    assert call.endswith(")"), call
    if "postgresql_not_valid=" not in call:
        call = f"{call[:-1]}, postgresql_not_valid=True)"
    if not op.removed_values:
        return [call]

    name = str(op.constraint_name)
    values = ", ".join(repr(value) for value in op.removed_values)
    return [
        f"# {name} no longer allows {op.column} IN ({values}). Rows that hold a removed value fail validation.",
        f"# Backfill those rows before the revision that validates {name}.",
        call,
    ]


@renderers.dispatch_for(NoOp)
def _render_noop(_autogen_context: AutogenContext, op: NoOp) -> str:
    """Render ``pass`` with the reason as a trailing comment, so a body that holds nothing else stays valid."""
    return f"pass  # {op.reason}"


@renderers.dispatch_for(CreateIndexConcurrentlyOp)
def _render_create_index_concurrently(autogen_context: AutogenContext, op: CreateIndexConcurrentlyOp) -> str:
    """Render an ``op.create_index(..., postgresql_concurrently=True)`` inside an autocommit block."""
    return _render_autocommit_block(autogen_context, op.inner)


@renderers.dispatch_for(DropIndexConcurrentlyOp)
def _render_drop_index_concurrently(autogen_context: AutogenContext, op: DropIndexConcurrentlyOp) -> str:
    """Render an ``op.drop_index(..., postgresql_concurrently=True)`` inside an autocommit block."""
    return _render_autocommit_block(autogen_context, op.inner)


def _render_autocommit_block(autogen_context: AutogenContext, inner: MigrateOperation) -> str:
    """Render *inner* with the Alembic renderer, inside ``op.get_context().autocommit_block()``.

    PostgreSQL refuses ``CREATE INDEX CONCURRENTLY`` inside a transaction block. By default, Alembic runs each migration
    in a transaction. ``autocommit_block()`` commits the open transaction and runs the body in autocommit mode. Then it
    opens a new transaction.

    :func:`~alembic.autogenerate.render.render_op` renders the body. Thus the generated call is identical to the
    Alembic call, with each ``postgresql_*`` keyword. This library adds only the block. Alembic indents the full
    rendered string by the same amount, so the body keeps its indentation relative to the ``with`` line.
    """
    body = "\n".join(render_op(autogen_context, inner))
    indented = "\n".join(f"    {line}" if line else line for line in body.splitlines())
    return f"with op.get_context().autocommit_block():\n{indented}"


def _grant_parts(grants: Sequence[GrantInfo], *, all_privileges: bool) -> tuple[str, str, str]:
    """Return the privilege list, the target, and the grantee of a ``GRANT`` or ``REVOKE`` statement.

    The identifiers come from the catalog or from parsed DDL, so they go through :data:`_PREPARER` as in
    :func:`_render_drop_view`.  The grantee ``public`` is the ``PUBLIC`` pseudo-role and renders as the keyword.
    *all_privileges* renders ``ALL`` in place of the privilege list.
    """
    first = grants[0]
    if all_privileges:
        privileges = "ALL"
    else:
        privileges = ", ".join(sorted((grant.privilege for grant in grants), key=_privilege_rank))
    if first.object_type == "SCHEMA":
        target = f"SCHEMA {_PREPARER.quote_schema(first.name)}"
    else:
        target = f"TABLE {_PREPARER.quote_schema(first.schema)}.{_PREPARER.quote(first.name)}"
    grantee = "PUBLIC" if first.grantee == "public" else _PREPARER.quote(first.grantee)
    return privileges, target, grantee


def _view_options(definition: str) -> AbstractSet[str]:
    """Return the names of the options in a view definition that :func:`inspect_views` built."""
    match = _VIEW_OPTIONS_PATTERN.match(definition)
    return {option.partition("=")[0] for option in match[1].split(", ")} if match else set()


_VIEW_OPTIONS_PATTERN: Final = re.compile(
    r"""CREATE OR REPLACE VIEW (?:"(?:[^"]|"")+"|[^".]+)\.(?:"(?:[^"]|"")+"|[^" ]+) WITH \(([^)]*)\) AS\n"""
)
_RECREATE_VIEW_COMMENT: Final = (
    "# CREATE OR REPLACE VIEW cannot make this change, so the migration drops the view and creates it again.\n"
    "# The drop also removes the comment on the view and any grant that the migration does not declare again.\n"
    "# The new view gets the role that runs the migration as its owner."
)
_REMOVED_VIEW_OPTIONS_COMMENT: Final = (
    "# The new definition does not have these options of the current view: {}.\n"
    "# CREATE OR REPLACE VIEW removes them. An option stays only when the declared view has it."
)
_RECREATE_FUNCTION_COMMENT: Final = (
    "# CREATE OR REPLACE FUNCTION cannot make this change, so the migration drops the function and creates it again.\n"
    "# The drop also removes the comment on the function and the grants on it.\n"
    "# The new function gets the role that runs the migration as its owner."
)
_PRIVILEGE_ORDER: Final = (
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
    "MAINTAIN",
    "USAGE",
    "CREATE",
)
"""The order of privileges in a rendered statement. It is the order of the PostgreSQL documentation."""


def _privilege_rank(privilege: str) -> tuple[int, str]:
    """Sort key that puts known privileges in documentation order and unknown privileges after them."""
    try:
        return (_PRIVILEGE_ORDER.index(privilege), privilege)
    except ValueError:
        return (len(_PRIVILEGE_ORDER), privilege)


def _render_execute(ddl: str) -> str:
    """Wrap a DDL string in an ``op.execute(...)`` call with safe quoting.

    ``op.execute()`` passes a string to :func:`~sqlalchemy.text`, so
    :func:`~alembic_pg_autogen.canonicalize.escape_sql_colons` protects the colons.
    """
    return f"op.execute({_quote_ddl(escape_sql_colons(ddl))})"


def _quote_ddl(ddl: str) -> str:
    r"""Quote a DDL string for inclusion in generated Python source.

    Alembic's ``_indent()`` adds leading spaces to *every* line of the rendered op text
    (``re.sub(r"^", "    ", text, flags=re.M)``).  Multi-line triple-quoted string literals
    would absorb that indentation into the string value, silently corrupting the DDL.

    To avoid this, multi-line DDL always uses ``repr()`` which escapes newlines as ``\n``,
    producing a single-line literal that is immune to re-indentation.  Single-line DDL may
    use triple-quoting for readability when it contains quotes or backslashes.
    """
    # Multi-line DDL must use repr() to keep the literal on one line.
    if "\n" in ddl:
        return repr(ddl)
    if "'" not in ddl and "\\" not in ddl:
        return repr(ddl)
    # Single-line DDL with quotes: triple-quoting avoids backslash escapes.  DDL that ends with
    # a quote or backslash would run into the closing delimiter — ``'''SELECT 'hi''''`` is not a
    # valid literal — so it falls through to repr() instead.
    if "'''" not in ddl and '"""' not in ddl and not ddl.endswith(("'", "\\")):
        if "\\" in ddl:
            return f"r'''{ddl}'''"
        return f"'''{ddl}'''"
    # Fallback: repr handles all edge cases (escapes quotes and backslashes).
    return repr(ddl)
