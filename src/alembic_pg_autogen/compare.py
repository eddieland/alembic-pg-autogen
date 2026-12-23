"""Comparator functions for detecting PostgreSQL object diffs during autogenerate."""

from __future__ import annotations

import difflib
import heapq
import itertools
import logging
from typing import TYPE_CHECKING, Final, NamedTuple, Protocol, TypeVar

from alembic.operations.ops import DropTableOp
from alembic.runtime.plugins import Plugin
from alembic.util import PriorityDispatchResult
from sqlalchemy import Connection, MetaData, Table, text

from alembic_pg_autogen.canonicalize import (
    CanonicalState,
    all_grant_privileges,
    canonicalize_details,
    parse_grants,
)
from alembic_pg_autogen.diff import Action, TriggerOp, diff, diff_grants
from alembic_pg_autogen.inspect import (
    TriggerInfo,
    current_schema,
    inspect_functions,
    inspect_grants,
    inspect_triggers,
    inspect_view_dependencies,
    inspect_views,
)
from alembic_pg_autogen.ops import (
    AlterGrantOptionOp,
    CreateFunctionOp,
    CreateTriggerOp,
    CreateViewOp,
    DropFunctionOp,
    DropTriggerOp,
    DropViewOp,
    GrantPrivilegesOp,
    ReplaceFunctionOp,
    ReplaceTriggerOp,
    ReplaceViewOp,
    RevokePrivilegesOp,
)
from alembic_pg_autogen.sentinels import IGNORED

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from typing import Final

    from alembic.autogenerate.api import AutogenContext
    from alembic.operations.ops import MigrateOperation, UpgradeOps

    from alembic_pg_autogen.diff import FunctionOp, GrantOp, ViewOp
    from alembic_pg_autogen.inspect import FunctionInfo, GrantInfo, ViewInfo
    from alembic_pg_autogen.sentinels import Ignored

log = logging.getLogger(__name__)

_DESIRED_STATE_KEYS: Final = ("pg_functions", "pg_triggers", "pg_views", "pg_grants")
"""Configuration keys this comparator reads from ``autogen_context.opts``."""

_RECOGNIZED_KEYS: Final = (*_DESIRED_STATE_KEYS, "pg_check_constraint_validation")
"""Every ``pg_*`` option this package reads, including the check constraint comparator's validation mode."""

_TYPO_CUTOFF: Final = 0.8
"""Similarity above which an unrecognized ``pg_*`` option is reported as a probable misspelling."""


class _HasText(Protocol):
    """Protocol for objects with a ``.text`` string attribute (e.g. SQLAlchemy ``TextClause``)."""

    @property
    def text(self) -> str: ...


class SQLCreatable(Protocol):
    """Protocol for alembic-utils-style objects that produce DDL via ``to_sql_statement_create()``.

    Any object implementing this method (e.g. ``PGFunction``, ``PGView``, ``PGTrigger`` from alembic-utils) can be
    passed wherever this library expects DDL strings.  The DDL is extracted by calling
    ``obj.to_sql_statement_create().text``.
    """

    def to_sql_statement_create(self) -> _HasText:  # noqa: D102
        ...


def setup(plugin: Plugin) -> None:
    """Register the PostgreSQL object comparator with Alembic's plugin system."""
    plugin.add_autogenerate_comparator(_compare_pg_objects, "schema")
    log.debug("alembic-pg-autogen comparator registered")


def _compare_pg_objects(
    autogen_context: AutogenContext,
    upgrade_ops: UpgradeOps,
    schemas: set[str | None],
) -> PriorityDispatchResult:
    """Compare current database state against desired functions, triggers, views, and grants."""
    opts = autogen_context.opts
    log.debug(
        "_compare_pg_objects called, schemas=%r, declared keys=%r",
        schemas,
        [key for key in _DESIRED_STATE_KEYS if key in opts],
    )
    _warn_unrecognized_options(opts)

    pg_functions = _resolve_ddl(opts.get("pg_functions", IGNORED))
    pg_triggers = _resolve_ddl(opts.get("pg_triggers", IGNORED))
    pg_views = _resolve_ddl(opts.get("pg_views", IGNORED))
    pg_grants = _resolve_ddl(opts.get("pg_grants", IGNORED))

    declared_by_label = {
        "functions": pg_functions,
        "triggers": pg_triggers,
        "views": pg_views,
        "grants": pg_grants,
    }
    unmanaged = [label for label, declared in declared_by_label.items() if declared is IGNORED]
    if len(unmanaged) == len(declared_by_label):
        log.debug("No object types are managed, skipping")
        return PriorityDispatchResult.CONTINUE
    if unmanaged:
        log.info("PostgreSQL object types left unmanaged: %s", ", ".join(unmanaged))

    conn = autogen_context.connection
    assert conn is not None  # guaranteed during online autogenerate

    resolved_schemas = _resolve_schemas(conn, schemas)
    log.debug("resolved_schemas=%r", resolved_schemas)

    current_functions: Sequence[FunctionInfo] = ()
    current_triggers: Sequence[TriggerInfo] = ()
    current_views: Sequence[ViewInfo] = ()
    current_view_dependencies: Sequence[tuple[tuple[str, str], tuple[str, str]]] = ()
    if pg_functions is not IGNORED:
        current_functions = inspect_functions(conn, resolved_schemas)
    if pg_triggers is not IGNORED:
        current_triggers = inspect_triggers(conn, resolved_schemas)
    if pg_views is not IGNORED:
        current_views = inspect_views(conn, resolved_schemas)
        current_view_dependencies = inspect_view_dependencies(conn, resolved_schemas)
    current = CanonicalState(functions=current_functions, triggers=current_triggers, views=current_views)
    log.info(
        "Found %d functions, %d triggers, and %d views in database",
        len(current_functions),
        len(current_triggers),
        len(current_views),
    )

    canonical, recreated, desired_view_dependencies = canonicalize_details(
        conn, function_ddl=pg_functions, view_ddl=pg_views, trigger_ddl=pg_triggers
    )
    canonical = _filter_to_schemas(canonical, resolved_schemas)
    desired = _filter_to_declared(canonical, pg_functions, pg_triggers, pg_views, conn)
    log.debug(
        "desired: %d functions, %d triggers, %d views",
        len(desired.functions),
        len(desired.triggers),
        len(desired.views),
    )

    current, desired = _apply_alembic_filters(autogen_context, current, desired, current_schema(conn))

    result = diff(current, desired)

    # ``DROP VIEW`` also drops the triggers that this package does not manage, so the migration creates them again. No
    # inspection ran for the triggers when ``pg_triggers`` is absent, and a filter can reject some of them.
    if recreated and pg_triggers is IGNORED:
        current_triggers = inspect_triggers(conn, resolved_schemas)
    unmanaged_triggers = [trigger for trigger in current_triggers if trigger not in current.triggers]
    trigger_ops = _recreate_view_triggers(
        result.trigger_ops,
        [*current.triggers, *unmanaged_triggers],
        [*desired.triggers, *unmanaged_triggers],
        result.view_ops,
        recreated,
    )
    _warn_trigger_states(conn, trigger_ops)
    ops = _order_ops(
        result.function_ops,
        trigger_ops,
        result.view_ops,
        recreated,
        _ViewDependencies(current=current_view_dependencies, desired=desired_view_dependencies),
    )
    revoke_ops: list[MigrateOperation] = []
    grant_ops: list[MigrateOperation] = []
    if pg_grants is not IGNORED:
        dropped = _dropped_relations(upgrade_ops, result.view_ops, current_schema(conn))
        recreated_views = {
            (op.current.schema, op.current.name) for op in ops if isinstance(op, DropViewOp) and op.recreate
        }
        revoke_ops, grant_ops = _compare_grants(
            autogen_context, conn, pg_grants, resolved_schemas, dropped, frozenset(recreated_views)
        )
    log.info(
        "Autogenerate produced %d migration ops: %r",
        len(revoke_ops) + len(ops) + len(grant_ops),
        [type(o).__name__ for o in (*revoke_ops, *ops, *grant_ops)],
    )
    # Revokes go before every other operation, including the table operations of Alembic, which ran first. Grants go
    # last, after the CREATE TABLE and CREATE VIEW of their object. ``downgrade()`` reverses the list, so the same
    # rules hold there. A revoke on an object that this migration drops is implicit; see ``_grant_migration_ops``.
    upgrade_ops.ops[:0] = revoke_ops
    upgrade_ops.ops.extend(ops)
    upgrade_ops.ops.extend(grant_ops)

    return PriorityDispatchResult.CONTINUE


def _warn_trigger_states(conn: Connection, trigger_ops: Sequence[TriggerOp]) -> None:
    """Log a warning for each trigger that the migration drops and creates while it is not in the default state.

    ``CREATE TRIGGER`` cannot disable a trigger. An ``ALTER TABLE`` does that, and :class:`TriggerInfo` does not hold
    the state. The new trigger is thus enabled, after the upgrade and after the downgrade.
    """
    created = {op.desired[:-1] for op in trigger_ops if op.desired is not None}
    replaced = created & {op.current[:-1] for op in trigger_ops if op.current is not None}
    if not replaced:
        return
    params = {"names": sorted({name for _, _, name in replaced})}
    for row in conn.execute(text(_TRIGGER_STATES_QUERY), params):
        if (row.schema, row.table_name, row.name) in replaced:
            log.warning(
                "The trigger %s on %s.%s has the state %s. The migration drops the trigger and creates it again with the "
                "default state ENABLE. To keep the state, add ALTER TABLE ... %s TRIGGER to upgrade() and downgrade().",
                row.name,
                row.schema,
                row.table_name,
                row.state,
                row.state,
            )


_TRIGGER_STATES_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS table_name,
    t.tgname AS name,
    CASE t.tgenabled WHEN 'D' THEN 'DISABLE' WHEN 'R' THEN 'ENABLE REPLICA' ELSE 'ENABLE ALWAYS' END AS state
FROM pg_catalog.pg_trigger t
JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE t.tgname = ANY(:names)
  AND NOT t.tgisinternal
  AND t.tgenabled <> 'O'
ORDER BY 1, 2, 3
"""


def _apply_alembic_filters(
    autogen_context: AutogenContext, current: CanonicalState, desired: CanonicalState, default_schema: str
) -> tuple[CanonicalState, CanonicalState]:
    """Remove the functions, triggers, and views that ``include_name`` or ``include_object`` rejects.

    A rejected object leaves both *current* and *desired*, so the migration neither creates nor drops it. The type
    strings are ``"function"``, ``"trigger"``, and ``"view"``. An object type that is not managed has no objects, so no
    filter runs for it.
    """
    functions = _filter_objects(autogen_context, current.functions, desired.functions, "function", default_schema)
    triggers = _filter_objects(autogen_context, current.triggers, desired.triggers, "trigger", default_schema)
    views = _filter_objects(autogen_context, current.views, desired.views, "view", default_schema)
    return (
        CanonicalState(functions=functions[0], triggers=triggers[0], views=views[0]),
        CanonicalState(functions=functions[1], triggers=triggers[1], views=views[1]),
    )


def _filter_objects(
    autogen_context: AutogenContext,
    current: Sequence[_InfoT],
    desired: Sequence[_InfoT],
    type_: str,
    default_schema: str,
) -> tuple[Sequence[_InfoT], Sequence[_InfoT]]:
    """Return *current* and *desired* without the objects that the Alembic filters reject.

    The calls match the Alembic calls for tables. The extension calls ``include_name`` for each database object. It
    calls ``include_object`` with ``reflected=True`` for each database object that has no declared counterpart. It
    calls ``include_object`` with ``reflected=False`` for each declared object. That call gets the database object of
    the same identity as ``compare_to``, or ``None``. The identity is every field before ``definition``.

    Each rejected declared object gets one warning. Without the warning, ``alembic check`` passes while the object is
    missing.
    """
    # Alembic types these filters for SQLAlchemy schema items. The extension passes its own catalog tuples and type
    # strings, as the issue and alembic_utils do. The calls therefore use plain callables.
    run_name_filters: Callable[..., bool] = autogen_context.run_name_filters
    run_object_filters: Callable[..., bool] = autogen_context.run_object_filters
    current_by_key = {info[:-1]: info for info in current}
    desired_keys = {info[:-1] for info in desired}
    excluded: set[tuple[str, ...]] = set()
    for key, info in current_by_key.items():
        name, parent_names = _filter_names(info, default_schema)
        if not run_name_filters(name, type_, parent_names):
            excluded.add(key)
        elif key not in desired_keys and not run_object_filters(info, name, type_, True, None):
            excluded.add(key)
    for info in desired:
        name, _ = _filter_names(info, default_schema)
        if not run_object_filters(info, name, type_, False, current_by_key.get(info[:-1])):
            excluded.add(info[:-1])
    for info in desired:
        if info[:-1] in excluded:
            log.warning(
                "pg_%ss declares %s %s, but include_name or include_object excludes it. Autogenerate does not "
                "compare it.",
                type_,
                type_,
                _describe(info),
            )
    return [info for info in current if info[:-1] not in excluded], [
        info for info in desired if info[:-1] not in excluded
    ]


def _describe(info: FunctionInfo | TriggerInfo | ViewInfo) -> str:
    """Return the qualified name of *info* for a log message."""
    if isinstance(info, TriggerInfo):
        return f"{info.trigger_name} on {info.schema}.{info.table_name}"
    if len(info) == 4:
        return f"{info.schema}.{info.name}({info[2]})"
    return f"{info.schema}.{info.name}"


def _filter_names(
    info: FunctionInfo | TriggerInfo | ViewInfo, default_schema: str
) -> tuple[str, dict[str, str | None]]:
    """Return the name and the ``parent_names`` that the Alembic filters receive for *info*.

    The default schema is ``None`` in ``parent_names``, as Alembic passes it for tables. A trigger also gets its
    ``table_name``.
    """
    parent_names: dict[str, str | None] = {"schema_name": None if info.schema == default_schema else info.schema}
    if isinstance(info, TriggerInfo):
        parent_names["table_name"] = info.table_name
        return info.trigger_name, parent_names
    return info.name, parent_names


def _warn_unrecognized_options(opts: Mapping[str, object]) -> None:
    """Warn about ``pg_*`` options that look like a misspelled desired-state key.

    An absent key leaves its object type unmanaged, so a misspelling such as ``pg_view`` would otherwise silently
    disable management of that type.  Only close matches are reported: a ``pg_*`` option belonging to another plugin is
    not a typo and is left alone.
    """
    for key in opts:
        if key in _RECOGNIZED_KEYS or not key.startswith("pg_"):
            continue
        matches = difflib.get_close_matches(key, _RECOGNIZED_KEYS, n=1, cutoff=_TYPO_CUTOFF)
        if matches:
            log.warning("Unrecognized autogenerate option %r — did you mean %r?", key, matches[0])


def _resolve_ddl(items: Sequence[str | SQLCreatable] | Ignored) -> tuple[str, ...] | Ignored:
    """Convert a mixed sequence of DDL strings and ``SQLCreatable`` objects to plain DDL strings.

    Strings are passed through unchanged.  ``SQLCreatable`` objects (e.g. alembic-utils entities) are converted by
    calling ``obj.to_sql_statement_create().text``.  :data:`~alembic_pg_autogen.IGNORED` is passed through unchanged.
    """
    if items is IGNORED:
        return IGNORED
    return tuple(item if isinstance(item, str) else item.to_sql_statement_create().text for item in items)


def _filter_to_declared(
    canonical: CanonicalState,
    pg_functions: Sequence[str] | Ignored,
    pg_triggers: Sequence[str] | Ignored,
    pg_views: Sequence[str] | Ignored,
    conn: Connection,
) -> CanonicalState:
    """Filter canonical state to only include objects declared in user DDL.

    ``canonicalize()`` returns a full catalog snapshot after executing DDL, which includes pre-existing objects.  This
    function parses identity info from the raw DDL strings and keeps only those canonical entries that match.  Object
    types marked :data:`~alembic_pg_autogen.IGNORED` yield an empty desired set without parsing any DDL.
    """
    functions: Sequence[FunctionInfo] = ()
    if pg_functions is not IGNORED:
        fn_names = _parse_function_names(pg_functions, conn)
        functions = [f for f in canonical.functions if (f.schema, f.name) in fn_names]
        if pg_functions and not functions:
            log.warning("No canonical functions matched user DDL — check schema qualifiers in pg_functions")

    triggers: Sequence[TriggerInfo] = ()
    if pg_triggers is not IGNORED:
        trg_ids = _parse_trigger_identities(pg_triggers, conn, canonical.triggers)
        triggers = [t for t in canonical.triggers if (t.schema, t.table_name, t.trigger_name) in trg_ids]
        if pg_triggers and not triggers:
            log.warning("No canonical triggers matched user DDL — check schema qualifiers in pg_triggers")

    views: Sequence[ViewInfo] = ()
    if pg_views is not IGNORED:
        view_names = _parse_view_names(pg_views, conn)
        views = [v for v in canonical.views if (v.schema, v.name) in view_names]
        if pg_views and not views:
            log.warning("No canonical views matched user DDL — check schema qualifiers in pg_views")

    fn_dropped = len(canonical.functions) - len(functions)
    trg_dropped = len(canonical.triggers) - len(triggers)
    view_dropped = len(canonical.views) - len(views)
    if fn_dropped or trg_dropped or view_dropped:
        log.debug(
            "Filtered out %d functions, %d triggers, and %d views not in user DDL",
            fn_dropped,
            trg_dropped,
            view_dropped,
        )

    return CanonicalState(functions=functions, triggers=triggers, views=views)


def _parse_function_names(ddl_list: Sequence[str], conn: Connection) -> set[tuple[str, str]]:
    """Extract ``(schema, name)`` pairs from function and procedure DDL strings via postgast.

    One string can hold more than one statement. PostgreSQL runs all of them, so the result holds the name of each
    one. A missing name would make the comparator drop a declared function.

    Raises:
        ValueError: If any DDL string does not contain a ``CREATE FUNCTION`` or ``CREATE PROCEDURE`` statement.
    """
    import postgast
    from postgast.pg_query_pb2 import CreateFunctionStmt

    default_schema = current_schema(conn)
    names: set[tuple[str, str]] = set()
    for ddl in ddl_list:
        nodes = list(postgast.find_nodes(postgast.parse(ddl), CreateFunctionStmt))
        if not nodes:
            raise ValueError(f"Cannot parse function identity from pg_functions DDL: {ddl!r}")
        for node in nodes:
            *qualifier, name = [part.string.sval for part in node.funcname]
            names.add((qualifier[-1] if qualifier else default_schema, name))
    return names


def _parse_trigger_identities(
    ddl_list: Sequence[str], conn: Connection, canonical: Sequence[TriggerInfo] = ()
) -> set[tuple[str, str, str]]:
    """Extract ``(schema, table_name, trigger_name)`` triples from trigger DDL strings via postgast.

    The result holds the identity of each statement in a string, as in :func:`_parse_function_names`.

    ``CREATE TRIGGER`` finds a table without a schema through the whole ``search_path``. The trigger of the statement
    is in *canonical*, so the first schema of the ``search_path`` that has this trigger there is the schema of the
    table.

    Raises:
        ValueError: If any DDL string does not contain a valid ``CREATE TRIGGER`` statement.
    """
    import postgast
    from postgast.pg_query_pb2 import CreateTrigStmt

    default_schema = current_schema(conn)
    search_path: Sequence[str] = conn.execute(text("SELECT current_schemas(false)")).scalar() or ()
    existing = {(t.schema, t.table_name, t.trigger_name) for t in canonical}
    identities: set[tuple[str, str, str]] = set()
    for ddl in ddl_list:
        nodes = list(postgast.find_nodes(postgast.parse(ddl), CreateTrigStmt))
        if not nodes:
            raise ValueError(f"Cannot parse trigger identity from pg_triggers DDL: {ddl!r}")
        for node in nodes:
            # ``schemaname`` is the empty string, not None, when the DDL leaves the table unqualified.
            schema, table = node.relation.schemaname, node.relation.relname
            candidates = [(candidate, table, node.trigname) for candidate in ((schema,) if schema else search_path)]
            unmatched = (schema or default_schema, table, node.trigname)
            identities.add(next((candidate for candidate in candidates if candidate in existing), unmatched))
    return identities


def _parse_view_names(ddl_list: Sequence[str], conn: Connection) -> set[tuple[str, str]]:
    """Extract ``(schema, name)`` pairs from view DDL strings via postgast.

    The result holds the name of each view in a string, as in :func:`_parse_function_names`.

    Raises:
        ValueError: If any DDL string does not contain a valid ``CREATE VIEW`` statement.
    """
    import postgast
    from postgast.pg_query_pb2 import ViewStmt

    default_schema = current_schema(conn)
    names: set[tuple[str, str]] = set()
    for ddl in ddl_list:
        views = [node.view for node in postgast.find_nodes(postgast.parse(ddl), ViewStmt)]
        if not views:
            raise ValueError(f"Cannot parse view identity from pg_views DDL: {ddl!r}")
        # ``schemaname`` is the empty string, not None, when the DDL leaves the view unqualified.
        names.update((view.schemaname or default_schema, view.relname) for view in views)
    return names


def _resolve_schemas(conn: Connection, schemas: Iterable[str | None]) -> list[str] | None:
    """Convert Alembic's schema set to a list suitable for inspect functions.

    Alembic passes ``{None}`` to mean "only the default schema".  This function resolves ``None`` to the connection's
    ``current_schema()`` so inspect functions receive concrete schema names.  If the resulting set covers all user
    schemas, returns ``None`` (meaning "no filter").
    """
    if not schemas:
        return None

    resolved: list[str] = []
    for s in schemas:
        if s is None:
            resolved.append(current_schema(conn))
        else:
            resolved.append(s)
    return resolved


def _filter_to_schemas(state: CanonicalState, schemas: Iterable[str] | None) -> CanonicalState:
    """Filter a CanonicalState to only include objects in the given schemas."""
    if schemas is None:
        return state
    schema_set = set(schemas)
    return CanonicalState(
        functions=[f for f in state.functions if f.schema in schema_set],
        triggers=[t for t in state.triggers if t.schema in schema_set],
        views=[v for v in state.views if v.schema in schema_set],
    )


def _compare_grants(
    autogen_context: AutogenContext,
    conn: Connection,
    pg_grants: Sequence[str],
    schemas: Sequence[str] | None,
    dropped: AbstractSet[tuple[str, str]],
    recreated: AbstractSet[tuple[str, str]],
) -> tuple[list[MigrateOperation], list[MigrateOperation]]:
    """Compare the declared grants with the catalog and return ``(early, late)`` migration operations.

    *dropped* holds the ``(schema, name)`` of each table and view that this migration drops. *recreated* holds the
    ``(schema, name)`` of each view that this migration drops and creates again. The drop removes the grants of such a
    view. So the current grants of the view become implicit revokes, and the declared grants become ``GRANT`` after
    the create. The downgrade then grants the current privileges again on the old view. See
    :func:`_grant_migration_ops` for the two lists.
    """
    states = _grant_states(autogen_context, conn, pg_grants, schemas)
    removed: list[GrantInfo] = []
    if recreated:
        removed = [g for g in states.current if g.object_type == "TABLE" and (g.schema, g.name) in recreated]
        states = states._replace(current=[g for g in states.current if g not in removed])
    log.info("Found %d grants in database and %d declared grants", len(states.current), len(states.desired))
    for schema, name in sorted({(g.schema, g.name) for g in states.desired if (g.schema, g.name) in dropped}):
        log.warning(
            "pg_grants declares grants on %s.%s, which this migration drops. Remove these grants from pg_grants, or "
            "the next autogenerate emits a GRANT on a relation that does not exist.",
            schema,
            name,
        )
    grant_ops = [*diff_grants(states.current, states.desired), *diff_grants(removed, [])]
    if not grant_ops:
        return [], []
    revoked = [op.current for op in grant_ops if op.action is Action.DROP and op.current is not None]
    _warn_column_privileges(conn, [g for g in revoked if (g.schema, g.name) not in dropped | recreated])
    return _grant_migration_ops(grant_ops, all_grant_privileges(conn), dropped | recreated, states.declared_all)


def _warn_column_privileges(conn: Connection, revoked: Sequence[GrantInfo]) -> None:
    """Log a warning for each column privilege that a ``REVOKE`` on the table also removes.

    PostgreSQL removes the privilege from each column of the table when it removes the privilege from the table.
    ``pg_grants`` does not support column privileges, so the migration cannot keep them.
    """
    keys = {(g.schema, g.name, g.grantee, g.privilege) for g in revoked if g.object_type == "TABLE"}
    if not keys:
        return
    params = {"schemas": sorted({key[0] for key in keys}), "names": sorted({key[1] for key in keys})}
    for row in conn.execute(text(_COLUMN_PRIVILEGES_QUERY), params):
        if (row.schema, row.name, row.grantee, row.privilege) in keys:
            log.warning(
                "The migration revokes %s on %s.%s from %s. PostgreSQL then also removes this privilege on the "
                "columns %s, and downgrade() does not restore it. Grant it again after the REVOKE to keep it.",
                row.privilege,
                row.schema,
                row.name,
                row.grantee,
                ", ".join(row.columns),
            )


_COLUMN_PRIVILEGES_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS name,
    COALESCE(r.rolname, 'public') AS grantee,
    acl.privilege_type AS privilege,
    array_agg(DISTINCT a.attname::text) AS columns
FROM pg_catalog.pg_attribute a
JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL pg_catalog.aclexplode(a.attacl) AS acl
LEFT JOIN pg_catalog.pg_roles r ON r.oid = acl.grantee
WHERE n.nspname = ANY(:schemas)
  AND c.relname = ANY(:names)
  AND NOT a.attisdropped
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4
"""


class _GrantStates(NamedTuple):
    """The grants that :func:`_compare_grants` compares, from :func:`_grant_states`."""

    current: list[GrantInfo]
    desired: list[GrantInfo]
    declared_all: AbstractSet[tuple[str, str, str, str]]
    """The ``(schema, object_type, name, grantee)`` targets that the declaration grants with ``ALL``."""


def _grant_states(
    autogen_context: AutogenContext,
    conn: Connection,
    pg_grants: Sequence[str],
    schemas: Sequence[str] | None,
) -> _GrantStates:
    """Return the current and the desired grants that this comparator manages.

    These privileges are unmanaged unless ``pg_grants`` declares them. The function removes them from the current side
    only, so a declared one is still compared:

    - Initial privileges in ``pg_init_privs``. ``initdb`` gives ``USAGE`` on the ``public`` schema to ``PUBLIC``.
      ``CREATE EXTENSION`` gives privileges on extension objects.
    - Default privileges in ``pg_default_acl``. ``ALTER DEFAULT PRIVILEGES`` gives them to each new table and schema,
      so a declared list cannot know them ahead of time.
    - The default privileges of ``PUBLIC`` on the ``public`` schema: ``USAGE``, and ``CREATE`` before PostgreSQL 15.
      ``DROP SCHEMA public`` removes the ``pg_init_privs`` row, and a script that creates the schema again often
      grants them again.

    Without these rules, a ``pg_grants`` list that does not mention them would revoke them. A user who revoked one of
    them by hand also does not get it back.

    Grants on the Alembic version table, and on objects that ``include_name`` or ``include_object`` excludes, are
    removed from both sides. A declared grant that a filter removes gives a warning.
    """
    default_schema = current_schema(conn)
    declared = parse_grants(conn, pg_grants)
    desired = _in_compared_schemas(declared.grants, schemas)
    declared_keys = {grant[:-1] for grant in desired}
    unmanaged = {
        grant[:-1] for source in ("initial", "default") for grant in inspect_grants(conn, schemas, source=source)
    }
    public_defaults = _public_schema_defaults(conn)
    current = [
        grant
        for grant in inspect_grants(conn, schemas)
        if grant[:-1] in declared_keys
        or not (grant[:-1] in unmanaged or _is_public_schema_default(grant, public_defaults))
    ]

    objects = {grant[:3] for grant in (*current, *desired)}
    tables = _existing_tables(conn, {(schema, name) for schema, object_type, name in objects if object_type == "TABLE"})
    included = _included_objects(autogen_context, objects, default_schema, tables)
    for schema, object_type, name in sorted({g[:3] for g in desired if g[:3] not in included}):
        log.warning(
            "pg_grants declares grants on %s %s, but include_name, include_object, or the version table rule excludes "
            "it. Autogenerate does not compare these grants.",
            object_type,
            schema if object_type == "SCHEMA" else f"{schema}.{name}",
        )
    return _GrantStates(
        current=[g for g in current if g[:3] in included],
        desired=[g for g in desired if g[:3] in included],
        declared_all=declared.all_privileges,
    )


def _in_compared_schemas(grants: Sequence[GrantInfo], schemas: Sequence[str] | None) -> list[GrantInfo]:
    """Return the grants in *schemas*, and warn once for each declared object outside them.

    Autogenerate does not read the catalog outside the compared schemas, so it cannot compare these grants. A silent
    drop would let ``alembic check`` pass with the grants missing.
    """
    if schemas is None:
        return list(grants)
    schema_set = set(schemas)
    outside = sorted({grant[:3] for grant in grants if grant.schema not in schema_set})
    for schema, object_type, name in outside:
        target = schema if object_type == "SCHEMA" else f"{schema}.{name}"
        log.warning(
            "pg_grants declares grants on %s %s, but autogenerate does not compare schema %r. Set "
            "include_schemas=True in context.configure(), or remove these grants.",
            object_type,
            target,
            schema,
        )
    return [grant for grant in grants if grant.schema in schema_set]


def _public_schema_defaults(conn: Connection) -> frozenset[str]:
    """Return the privileges that ``initdb`` gives ``PUBLIC`` on the ``public`` schema of this server version.

    PostgreSQL 15 removed ``CREATE`` from the defaults. Only these privileges are unmanaged, so a declared ``CREATE``
    that the user later removes from ``pg_grants`` is revoked again.
    """
    version = conn.dialect.server_version_info
    major = int(version[0]) if version else 0
    return frozenset({"USAGE"} if major >= 15 else {"USAGE", "CREATE"})


def _is_public_schema_default(grant: GrantInfo, defaults: AbstractSet[str]) -> bool:
    """Return whether *grant* is a default privilege of ``PUBLIC`` on the ``public`` schema."""
    return (
        grant.object_type == "SCHEMA"
        and grant.name == "public"
        and grant.grantee == "public"
        and grant.privilege in defaults
    )


def _included_objects(
    autogen_context: AutogenContext,
    objects: AbstractSet[tuple[str, str, str]],
    default_schema: str,
    tables: AbstractSet[tuple[str, str]],
) -> set[tuple[str, str, str]]:
    """Return the ``(schema, object_type, name)`` objects that the Alembic filters and the version table allow.

    The table filters apply only to the relations that Alembic's table comparator also sees: the tables in
    ``target_metadata``, and the tables, partitioned tables, and foreign tables in *tables* (from
    :func:`_existing_tables`). Alembic never sends a view through ``include_object``, so a filter that rejects every
    reflected relation must not remove the grants of a view. Views, materialized views, and relations that do not exist
    yet, such as a view that ``pg_views`` creates in the same migration, therefore skip the table filters.

    A table goes through ``include_name`` with type ``"table"``, as Alembic's table comparator does. The default schema
    is ``None`` in ``parent_names``. A table then goes through ``include_object``. The object is the metadata
    ``Table`` when ``target_metadata`` has one, with ``reflected=False``. Otherwise it is a ``Table`` with a name and a
    schema but no columns, with ``reflected=True``. A schema goes through ``include_name`` with type ``"schema"``, with
    ``None`` for the default schema, as Alembic passes it.
    """
    migration_context = autogen_context.migration_context
    version_table = (migration_context.version_table_schema or default_schema, migration_context.version_table)
    metadata_tables = autogen_context.table_key_to_table if autogen_context.metadata is not None else {}

    included: set[tuple[str, str, str]] = set()
    for schema, object_type, name in objects:
        if object_type == "SCHEMA":
            if autogen_context.run_name_filters(None if name == default_schema else name, "schema", {}):
                included.add((schema, object_type, name))
            continue
        if (schema, name) == version_table:
            continue
        schema_name = None if schema == default_schema else schema
        # ``Table`` defines no truth value, so the lookups test for ``None`` and never use ``or``.
        table = metadata_tables.get(f"{schema}.{name}")
        if table is None and schema_name is None:
            table = metadata_tables.get(name)
        if table is None and (schema, name) not in tables:
            included.add((schema, object_type, name))
            continue
        if not autogen_context.run_name_filters(name, "table", {"schema_name": schema_name}):
            continue
        reflected = table is None
        if table is None:
            table = Table(name, MetaData(), schema=schema_name)
        if autogen_context.run_object_filters(table, name, "table", reflected, None):
            included.add((schema, object_type, name))
    return included


def _existing_tables(conn: Connection, relations: AbstractSet[tuple[str, str]]) -> frozenset[tuple[str, str]]:
    """Return the ``(schema, name)`` pairs in *relations* that exist as a table, a partitioned table, or a foreign table.

    Views and materialized views are not in the result, because Alembic's table comparator does not see them.
    """
    if not relations:
        return frozenset()
    pairs = sorted(relations)
    params = {"schemas": [schema for schema, _ in pairs], "names": [name for _, name in pairs]}
    rows = conn.execute(text(_EXISTING_TABLES_QUERY), params)
    return frozenset((row.schema, row.name) for row in rows)


_EXISTING_TABLES_QUERY: Final = """\
SELECT n.nspname AS schema, c.relname AS name
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN unnest(CAST(:schemas AS text[]), CAST(:names AS text[])) AS r(schema, name)
  ON n.nspname = r.schema AND c.relname = r.name
WHERE c.relkind IN ('r', 'p', 'f')
"""


def _dropped_relations(
    upgrade_ops: UpgradeOps,
    view_ops: Sequence[ViewOp],
    default_schema: str,
) -> frozenset[tuple[str, str]]:
    """Return the ``(schema, name)`` of each table and view that this migration drops.

    Alembic's table comparator runs before this comparator, so its ``DropTableOp`` instances are already in
    *upgrade_ops*. A ``DropTableOp`` without a schema drops a table in the default schema.
    """
    tables = {(op.schema or default_schema, op.table_name) for op in upgrade_ops.ops if isinstance(op, DropTableOp)}
    views = {(op.current.schema, op.current.name) for op in view_ops if op.action is Action.DROP and op.current}
    return frozenset(tables | views)


def _grant_migration_ops(
    grant_ops: Sequence[GrantOp],
    all_privileges: Mapping[str, AbstractSet[str]],
    dropped: AbstractSet[tuple[str, str]],
    declared_all: AbstractSet[tuple[str, str, str, str]],
) -> tuple[list[MigrateOperation], list[MigrateOperation]]:
    """Group per-privilege diff ops into one migration op per object, grantee, and kind of change.

    Returns ``(early, late)``. *early* holds the revokes and the grant option changes. They apply to objects that exist
    before the migration. *late* holds the new grants. Their objects can be new in the same migration.

    A group renders ``ALL`` when it holds every privilege in *all_privileges* for its object type and *declared_all*
    holds its target, that is, when the declaration itself says ``ALL``. ``ALL`` means the privilege set of the server
    that runs the migration. A list of privileges declared one by one therefore stays a list, or it would grant
    ``MAINTAIN`` on PostgreSQL 17 when it was generated on PostgreSQL 14.

    On a table or view in *dropped*, a revoke is implicit and a grant option change is omitted. The ``DROP`` removes
    every privilege, and a ``REVOKE`` before it can fail with "dependent privileges exist" where the ``DROP`` alone
    succeeds.
    """

    def covers_all(group: Sequence[GrantInfo]) -> bool:
        first = group[0]
        return (first.schema, first.object_type, first.name, first.grantee) in declared_all and {
            grant.privilege for grant in group
        } == all_privileges.get(first.object_type)

    def is_dropped(group: Sequence[GrantInfo]) -> bool:
        return group[0].object_type == "TABLE" and (group[0].schema, group[0].name) in dropped

    revokes = [op.current for op in grant_ops if op.action is Action.DROP and op.current is not None]
    options = [op.desired for op in grant_ops if op.action is Action.REPLACE and op.desired is not None]
    grants = [op.desired for op in grant_ops if op.action is Action.CREATE and op.desired is not None]

    early: list[MigrateOperation] = [
        RevokePrivilegesOp(group, all_privileges=covers_all(group), implicit=is_dropped(group))
        for group in _group_grants(revokes)
    ]
    early.extend(
        AlterGrantOptionOp(group, all_privileges=covers_all(group))
        for group in _group_grants(options)
        if not is_dropped(group)
    )
    late: list[MigrateOperation] = [
        GrantPrivilegesOp(group, all_privileges=covers_all(group)) for group in _group_grants(grants)
    ]
    return early, late


def _group_grants(grants: Sequence[GrantInfo]) -> list[list[GrantInfo]]:
    """Split *grants* into groups that share object, grantee, and ``grantable``, so one statement holds each group."""

    def group_key(grant: GrantInfo) -> tuple[str, str, str, str, bool]:
        return (grant.schema, grant.object_type, grant.name, grant.grantee, grant.grantable)

    return [list(group) for _, group in itertools.groupby(sorted(grants, key=group_key), key=group_key)]


class _ViewDependencies(NamedTuple):
    """The ``(dependent, referenced)`` view pairs before and after the migration."""

    current: Sequence[tuple[tuple[str, str], tuple[str, str]]]
    desired: Sequence[tuple[tuple[str, str], tuple[str, str]]]


_NONE_RECREATED: Final[AbstractSet[tuple[str, ...]]] = frozenset()


def _order_ops(
    function_ops: Sequence[FunctionOp],
    trigger_ops: Sequence[TriggerOp],
    view_ops: Sequence[ViewOp],
    recreated: AbstractSet[tuple[str, ...]] = _NONE_RECREATED,
    dependencies: _ViewDependencies | None = None,
) -> list[MigrateOperation]:
    """Convert diff ops to MigrateOperation instances in dependency-safe order.

    Order: drop triggers, drop views, drop functions, create/replace functions, create/replace views,
    create/replace triggers.

    A ``REPLACE`` of a view or a function whose identity is in *recreated* becomes a drop in the drop group and a
    create in the create group, because ``CREATE OR REPLACE`` cannot apply the change. See
    :func:`~alembic_pg_autogen.canonicalize.canonicalize_details`.

    *dependencies* orders the view operations. The view drops come dependent view first, over the current edges. The
    view creates and replaces come referenced view first, over the desired edges. Views without an edge between them
    keep the ``(schema, name)`` order of the diff. Some replaces come before the view drops. See
    :func:`_early_replaces`.
    """
    views = [_split_recreated(op, recreated) for op in view_ops]
    drop_views = [(op, recreate) for op, recreate in views if op.action is Action.DROP or recreate]
    create_views = [(op, recreate) for op, recreate in views if op.action is not Action.DROP]
    early_views: list[tuple[ViewOp, bool]] = []
    if dependencies is not None:
        early_views = _early_replaces(drop_views, create_views, dependencies)
        create_views = [view for view in create_views if view not in early_views]
        early_views = _sort_views(early_views, dependencies.desired, referenced_first=True)
        drop_views = _sort_views(drop_views, dependencies.current, referenced_first=False)
        create_views = _sort_views(create_views, dependencies.desired, referenced_first=True)
    functions = [_split_recreated(op, recreated) for op in function_ops]
    result: list[MigrateOperation] = []

    # 1. Drop triggers first (frees views and functions for removal)
    for op in trigger_ops:
        if op.action is Action.DROP:
            assert op.current is not None
            result.append(DropTriggerOp(op.current))

    # 2. Replace the views that stop selecting from a dropped view, then drop views (frees functions for removal)
    for view_op, _ in early_views:
        assert view_op.current is not None and view_op.desired is not None
        result.append(ReplaceViewOp(view_op.current, view_op.desired))
    for view_op, recreate in drop_views:
        assert view_op.current is not None
        result.append(DropViewOp(view_op.current, recreate=recreate))

    # 3. Drop functions
    for function_op, recreate in functions:
        if function_op.action is Action.DROP or recreate:
            assert function_op.current is not None
            result.append(DropFunctionOp(function_op.current, recreate=recreate))

    # 4. Create/replace functions (must exist before views reference them)
    for function_op, recreate in functions:
        if function_op.action is Action.CREATE or recreate:
            assert function_op.desired is not None
            result.append(CreateFunctionOp(function_op.desired, recreate=recreate))
        elif function_op.action is Action.REPLACE:
            assert function_op.current is not None and function_op.desired is not None
            result.append(ReplaceFunctionOp(function_op.current, function_op.desired))

    # 5. Create/replace views (must exist before INSTEAD OF triggers reference them)
    for view_op, recreate in create_views:
        if view_op.action is Action.CREATE or recreate:
            assert view_op.desired is not None
            result.append(CreateViewOp(view_op.desired, recreate=recreate))
        elif view_op.action is Action.REPLACE:
            assert view_op.current is not None and view_op.desired is not None
            result.append(ReplaceViewOp(view_op.current, view_op.desired))

    # 6. Create/replace triggers
    for op in trigger_ops:
        if op.action is Action.CREATE:
            assert op.desired is not None
            result.append(CreateTriggerOp(op.desired))
        elif op.action is Action.REPLACE:
            assert op.current is not None and op.desired is not None
            result.append(ReplaceTriggerOp(op.current, op.desired))

    return result


def _recreate_view_triggers(
    trigger_ops: Sequence[TriggerOp],
    current: Sequence[TriggerInfo],
    desired: Sequence[TriggerInfo],
    view_ops: Sequence[ViewOp],
    recreated: AbstractSet[tuple[str, ...]],
) -> Sequence[TriggerOp]:
    """Drop and create each trigger on a view that the migration drops and creates again.

    ``DROP VIEW`` also drops the triggers of the view. The diff has no operation for a trigger that does not change, so
    the migration would lose it. For each such view, the function replaces the trigger operations with a ``DROP`` of
    each current trigger and a ``CREATE`` of each declared trigger. A trigger that is not managed is in both *current*
    and *desired*, so the migration restores it without a change. :func:`_order_ops` puts the drops before the drop
    of the view and the creates after the create of the view, so the downgrade restores the old triggers too.
    """
    views = {op.current[:-1] for op in view_ops if _split_recreated(op, recreated)[1] and op.current is not None}
    if not views:
        return trigger_ops

    def on_view(trigger: TriggerInfo | None) -> bool:
        return trigger is not None and (trigger.schema, trigger.table_name) in views

    result = [op for op in trigger_ops if not (on_view(op.current) or on_view(op.desired))]
    result.extend(TriggerOp(Action.DROP, trigger, None) for trigger in current if on_view(trigger))
    result.extend(TriggerOp(Action.CREATE, None, trigger) for trigger in desired if on_view(trigger))
    return result


_OpT = TypeVar("_OpT", "FunctionOp", "ViewOp")
_InfoT = TypeVar("_InfoT", "FunctionInfo", "TriggerInfo", "ViewInfo")


def _split_recreated(op: _OpT, recreated: AbstractSet[tuple[str, ...]]) -> tuple[_OpT, bool]:
    """Pair *op* with ``True`` when it replaces an object that the migration must drop and create."""
    return op, op.action is Action.REPLACE and op.current is not None and op.current[:-1] in recreated


def _sort_views(
    ops: Sequence[tuple[ViewOp, bool]],
    edges: Sequence[tuple[tuple[str, str], tuple[str, str]]],
    *,
    referenced_first: bool,
) -> list[tuple[ViewOp, bool]]:
    """Sort view operations topologically over *edges*, and break ties by ``(schema, name)``.

    The sort runs over the whole graph, so a view between two operated views still orders them. A cycle cannot occur
    between PostgreSQL views. If the catalog shows one anyway, the remaining views keep their order.
    """
    by_key = {_view_key(op): (op, recreate) for op, recreate in ops}
    graph: dict[tuple[str, str], set[tuple[str, str]]] = {key: set() for key in by_key}
    for dependent, referenced in edges:
        before, after = (referenced, dependent) if referenced_first else (dependent, referenced)
        graph.setdefault(after, set()).add(before)
        graph.setdefault(before, set())
    waiting = {key: len(preceding) for key, preceding in graph.items()}
    following: dict[tuple[str, str], list[tuple[str, str]]] = {key: [] for key in graph}
    for key, preceding in graph.items():
        for other in preceding:
            following[other].append(key)
    ready = [key for key, count in waiting.items() if count == 0]
    heapq.heapify(ready)
    order: list[tuple[str, str]] = []
    while ready:
        key = heapq.heappop(ready)
        order.append(key)
        for other in following[key]:
            waiting[other] -= 1
            if waiting[other] == 0:
                heapq.heappush(ready, other)
    order.extend(sorted(key for key, count in waiting.items() if count > 0))
    return [by_key[key] for key in order if key in by_key]


def _early_replaces(
    drop_views: Sequence[tuple[ViewOp, bool]],
    create_views: Sequence[tuple[ViewOp, bool]],
    dependencies: _ViewDependencies,
) -> list[tuple[ViewOp, bool]]:
    """Return the view replaces that must come before the view drops.

    The current definition of such a view selects from a view that the migration drops. PostgreSQL refuses that drop
    until the replace removes the reference. The new definition must not select from a view that the migration creates,
    because the creates come after the drops.
    """
    dropped = {_view_key(op) for op, _ in drop_views}
    created = {_view_key(op) for op, recreate in create_views if op.action is Action.CREATE or recreate}
    current_refs = _references(dependencies.current)
    desired_refs = _references(dependencies.desired)
    return [
        (op, recreate)
        for op, recreate in create_views
        if op.action is Action.REPLACE
        and not recreate
        and current_refs.get(_view_key(op), frozenset()) & dropped
        and not desired_refs.get(_view_key(op), frozenset()) & created
    ]


def _references(
    edges: Sequence[tuple[tuple[str, str], tuple[str, str]]],
) -> Mapping[tuple[str, str], AbstractSet[tuple[str, str]]]:
    """Map each dependent view to the views that it selects from."""
    result: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for dependent, referenced in edges:
        result.setdefault(dependent, set()).add(referenced)
    return result


def _view_key(op: ViewOp) -> tuple[str, str]:
    """Return the ``(schema, name)`` of the view that *op* changes."""
    info = op.desired or op.current
    assert info is not None
    return info.schema, info.name
