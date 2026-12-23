"""Catalog inspection for PostgreSQL functions, triggers, views, check constraints, indexes, and grants."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Final, Literal, NamedTuple

from sqlalchemy import text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import Final, TypeAlias

    from sqlalchemy import Connection

log = logging.getLogger(__name__)


class FunctionInfo(NamedTuple):
    """A PostgreSQL function or procedure as loaded from the system catalog."""

    schema: str
    name: str
    identity_args: str
    definition: str


class TriggerInfo(NamedTuple):
    """A PostgreSQL trigger as loaded from the system catalog."""

    schema: str
    table_name: str
    trigger_name: str
    definition: str


class ViewInfo(NamedTuple):
    """A PostgreSQL view as loaded from the system catalog.

    Identity is ``(schema, name)``; ``definition`` is the last field by convention.
    """

    schema: str
    name: str
    definition: str


class CheckConstraintInfo(NamedTuple):
    """A PostgreSQL ``CHECK`` constraint as loaded from the system catalog.

    Identity is ``(schema, table_name, name)``, or ``info[:3]``.  Unlike the other catalog types, the payload field is
    ``expression`` rather than ``definition``: check constraints are rendered by Alembic's own
    ``op.create_check_constraint()`` / ``op.drop_constraint()`` operations, so what matters here is the normalized
    expression text that PostgreSQL deparses from the stored parse tree, not an executable ``ALTER TABLE`` statement.

    ``validated`` mirrors ``pg_constraint.convalidated``.  A constraint added with ``NOT VALID`` reads ``False`` until
    ``ALTER TABLE ... VALIDATE CONSTRAINT`` runs.  The default keeps four-field construction working.
    """

    schema: str
    table_name: str
    name: str
    expression: str
    validated: bool = True


class ServerDefaultInfo(NamedTuple):
    """A column default as stored in the PostgreSQL catalog.

    The identity is ``(schema, table_name, column_name)``. ``expression`` is the ``pg_get_expr(adbin, adrelid)`` deparse
    of the stored parse tree, for example ``nextval('s'::regclass)``.
    """

    schema: str
    table_name: str
    column_name: str
    expression: str


class GeneratedColumnInfo(NamedTuple):
    """A generated column as stored in the PostgreSQL catalog.

    The identity is ``(schema, table_name, column_name)``. ``expression`` is the ``pg_get_expr(adbin, adrelid)`` deparse
    of the generation expression, for example ``(a * 2)``. ``stored`` is *True* for a ``STORED`` column and *False* for a
    ``VIRTUAL`` column (PostgreSQL 18 and later).
    """

    schema: str
    table_name: str
    column_name: str
    expression: str
    stored: bool


class IndexInfo(NamedTuple):
    """A PostgreSQL index as stored in the system catalog.

    The identity is ``(schema, table_name, name)``. The payload is ``(unique, shape)``, not one ``definition`` field.
    ``UNIQUE`` is in the start of the ``CREATE INDEX`` statement, next to the name and the table of the identity. A
    separate field keeps *shape* as one fragment that compares as a plain string.

    ``shape`` is the ``pg_get_indexdef()`` output from ``USING`` to the end. It contains the access method, the key
    expressions and their operator classes, ``INCLUDE``, ``NULLS NOT DISTINCT``, the storage parameters, and the
    ``WHERE`` predicate::

        USING btree (lower(email)) INCLUDE (name) WHERE (deleted_at IS NULL)

    The shape contains no index name and no table. Thus two shapes compare correctly when they come from different
    tables. :func:`canonicalize_indexes <alembic_pg_autogen.canonicalize.canonicalize_indexes>` needs this property,
    because it reads each index back from an empty copy of the table.
    """

    schema: str
    table_name: str
    name: str
    unique: bool
    shape: str


GrantSource: TypeAlias = Literal["current", "initial", "default"]
"""The ACL that :func:`inspect_grants` reads: the current ACL, ``pg_init_privs``, or ``pg_default_acl``."""


class GrantInfo(NamedTuple):
    """One privilege that a role holds on a table or a schema, as stored in the system catalog.

    One ``GrantInfo`` holds one privilege. ``GRANT SELECT, INSERT ON t TO app`` gives two instances. The identity is
    ``(schema, object_type, name, grantee, privilege)``, or ``info[:-1]``. The payload is ``grantable``.

    ``object_type`` is ``"TABLE"`` or ``"SCHEMA"``. These are the keywords of the ``GRANT ... ON`` clause. A view, a
    materialized view, and a foreign table use ``"TABLE"``, as in PostgreSQL. For a schema grant, ``schema`` and
    ``name`` both hold the schema name. Thus the schema filter works the same way for both object types.

    ``grantee`` is a role name without quotes. The lowercase name ``"public"`` is the ``PUBLIC`` pseudo-role.
    PostgreSQL reserves that name, so no real role can have it. A role created as ``"PUBLIC"`` keeps its uppercase name.
    """

    schema: str
    object_type: str
    name: str
    grantee: str
    privilege: str
    grantable: bool = False


def inspect_functions(conn: Connection, schemas: Sequence[str] | None = None) -> Sequence[FunctionInfo]:
    """Bulk-load function definitions from PostgreSQL system catalogs.

    Queries ``pg_proc`` joined with ``pg_namespace`` to retrieve all user-defined functions and procedures.  Uses
    ``pg_get_functiondef()`` for canonical DDL and ``pg_get_function_identity_arguments()`` for the
    overload-distinguishing argument signature.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Optional list of schema names to inspect.  When *None*, all schemas except ``pg_catalog`` and
            ``information_schema`` are included.

    Returns:
        A sequence of :class:`FunctionInfo` instances, one per function/procedure.
    """
    schema_filter, params = _build_schema_filter(schemas)
    query = text(_FUNCTIONS_QUERY.format(schema_filter=schema_filter))
    rows = conn.execute(query, params)
    result = [
        FunctionInfo(schema=r.schema, name=r.name, identity_args=r.identity_args, definition=r.definition) for r in rows
    ]
    log.debug("Inspected %d functions (schemas=%s)", len(result), schemas)
    return result


def inspect_triggers(conn: Connection, schemas: Sequence[str] | None = None) -> Sequence[TriggerInfo]:
    """Bulk-load trigger definitions from PostgreSQL system catalogs.

    Queries ``pg_trigger`` joined with ``pg_class`` and ``pg_namespace`` to retrieve all user-defined (non-internal)
    triggers.  Uses ``pg_get_triggerdef()`` for canonical DDL.

    The query skips each trigger that PostgreSQL copied to a partition from the trigger of the partitioned table.
    PostgreSQL creates and drops these copies with the trigger of the partitioned table, and it rejects ``DROP
    TRIGGER`` on a copy.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Optional list of schema names to inspect.  When *None*, all schemas except ``pg_catalog`` and
            ``information_schema`` are included.

    Returns:
        A sequence of :class:`TriggerInfo` instances, one per trigger.
    """
    schema_filter, params = _build_schema_filter(schemas)
    query = text(_TRIGGERS_QUERY.format(schema_filter=schema_filter))
    rows = conn.execute(query, params)
    result = [
        TriggerInfo(schema=r.schema, table_name=r.table_name, trigger_name=r.trigger_name, definition=r.definition)
        for r in rows
    ]
    log.debug("Inspected %d triggers (schemas=%s)", len(result), schemas)
    return result


def inspect_views(conn: Connection, schemas: Sequence[str] | None = None) -> Sequence[ViewInfo]:
    """Bulk-load view definitions from PostgreSQL system catalogs.

    Queries ``pg_class`` joined with ``pg_namespace`` to retrieve all user-defined regular views (``relkind = 'v'``).
    Reconstructs the full ``CREATE OR REPLACE VIEW schema.name AS`` DDL by combining ``quote_ident()`` and
    ``pg_get_viewdef(oid, true)`` in the SQL query so that ``ViewInfo.definition`` contains complete DDL.

    ``pg_get_viewdef()`` returns the query only. The view options are in ``pg_class.reloptions``: ``security_barrier``,
    ``security_invoker``, and ``check_option``. The definition lists them in a ``WITH (...)`` clause, sorted by name.
    PostgreSQL stores ``WITH LOCAL CHECK OPTION`` as ``check_option=local``. It keeps the letter case of a quoted value
    such as ``'True'``. The definition has the value in lower case, because PostgreSQL ignores the letter case.

    The query skips each view that an extension owns, for example ``geometry_columns`` from PostGIS.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Optional list of schema names to inspect.  When *None*, all schemas except ``pg_catalog`` and
            ``information_schema`` are included.

    Returns:
        A sequence of :class:`ViewInfo` instances, one per view.
    """
    schema_filter, params = _build_schema_filter(schemas)
    query = text(_VIEWS_QUERY.format(schema_filter=schema_filter))
    rows = conn.execute(query, params)
    result = [ViewInfo(schema=r.schema, name=r.name, definition=r.definition) for r in rows]
    log.debug("Inspected %d views (schemas=%s)", len(result), schemas)
    return result


def inspect_view_dependencies(
    conn: Connection, schemas: Sequence[str] | None = None
) -> Sequence[tuple[tuple[str, str], tuple[str, str]]]:
    """Load the dependencies between regular views from PostgreSQL system catalogs.

    The query reads the ``_RETURN`` rule of each view from ``pg_rewrite`` and its ``pg_depend`` rows. Each result is a
    ``(dependent, referenced)`` pair, and each side is a ``(schema, name)`` tuple. A view over a table or a materialized
    view gives no pair.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Optional list of schema names. The filter applies to the dependent view. When *None*, all schemas
            except ``pg_catalog`` and ``information_schema`` are included.

    Returns:
        The pairs, sorted.
    """
    schema_filter, params = _build_schema_filter(schemas)
    rows = conn.execute(text(_VIEW_DEPENDENCIES_QUERY.format(schema_filter=schema_filter)), params)
    result = [((r.schema, r.name), (r.ref_schema, r.ref_name)) for r in rows]
    log.debug("Inspected %d view dependencies (schemas=%s)", len(result), schemas)
    return result


def inspect_check_constraints(
    conn: Connection,
    schemas: Sequence[str] | None = None,
    table_names: Sequence[str] | None = None,
) -> Sequence[CheckConstraintInfo]:
    """Bulk-load ``CHECK`` constraint expressions from PostgreSQL system catalogs.

    Queries ``pg_constraint`` joined with ``pg_class`` and ``pg_namespace`` for table-level check constraints
    (``contype = 'c'``).  Uses ``pg_get_expr(conbin, conrelid, true)`` to deparse the stored expression tree, which is
    the normalized form PostgreSQL itself produces — the same form :func:`canonicalize_check_constraints
    <alembic_pg_autogen.canonicalize.canonicalize_check_constraints>` reads back for desired-state expressions, so the
    two are directly comparable as strings.

    Constraints owned by an extension are excluded, as are domain constraints (they have no ``conrelid``) and — on
    PostgreSQL 18+ — ``NOT NULL`` constraints, which use ``contype = 'n'``.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Schemas to inspect.  When *None*, every schema except ``pg_catalog`` and ``information_schema``.
        table_names: Tables to restrict the query to.  When *None*, all tables are included.

    Returns:
        A sequence of :class:`CheckConstraintInfo` instances, one per check constraint.
    """
    schema_filter, params = _build_schema_filter(schemas)
    if table_names is not None:
        table_filter = "c.relname = ANY(:table_names)"
        params["table_names"] = list(table_names)
    else:
        table_filter = "true"
    query = text(_CHECK_CONSTRAINTS_QUERY.format(schema_filter=schema_filter, table_filter=table_filter))
    rows = conn.execute(query, params)
    result = [
        CheckConstraintInfo(
            schema=r.schema, table_name=r.table_name, name=r.name, expression=r.expression, validated=r.validated
        )
        for r in rows
    ]
    log.debug("Inspected %d check constraints (schemas=%s, tables=%s)", len(result), schemas, table_names)
    return result


def inspect_server_defaults(
    conn: Connection,
    schemas: Sequence[str] | None = None,
    table_names: Sequence[str] | None = None,
) -> Sequence[ServerDefaultInfo]:
    """Load the column defaults from ``pg_attrdef`` in one query.

    The query reads each default with ``pg_get_expr(adbin, adrelid)``. :func:`canonicalize_server_defaults
    <alembic_pg_autogen.canonicalize.canonicalize_server_defaults>` reads declared defaults through the same deparse, so
    the two compare as strings. The query does not evaluate a default.

    The result omits generated columns and dropped columns. It reads tables, partitioned tables, and foreign tables
    only. It includes tables that an extension owns, because Alembic compares those tables when the metadata has them.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Schemas to inspect. When *None*, every schema except ``pg_catalog`` and ``information_schema``.
        table_names: Tables to restrict the query to. When *None*, all tables are included.

    Returns:
        A sequence of :class:`ServerDefaultInfo` instances, one per column default.
    """
    schema_filter, params = _build_schema_filter(schemas)
    if table_names is not None:
        table_filter = "c.relname = ANY(:table_names)"
        params["table_names"] = list(table_names)
    else:
        table_filter = "true"
    query = text(_SERVER_DEFAULTS_QUERY.format(schema_filter=schema_filter, table_filter=table_filter))
    result = [
        ServerDefaultInfo(schema=r.schema, table_name=r.table_name, column_name=r.column_name, expression=r.expression)
        for r in conn.execute(query, params)
    ]
    log.debug("Inspected %d server defaults (schemas=%s, tables=%s)", len(result), schemas, table_names)
    return result


def inspect_generated_columns(
    conn: Connection,
    schemas: Sequence[str] | None = None,
    table_names: Sequence[str] | None = None,
) -> Sequence[GeneratedColumnInfo]:
    """Load the generation expressions of generated columns from ``pg_attrdef`` in one query.

    The query reads each expression with ``pg_get_expr(adbin, adrelid)``. :func:`canonicalize_generation_expressions
    <alembic_pg_autogen.canonicalize.canonicalize_generation_expressions>` reads declared expressions through the same
    deparse, so the two compare as strings. The query reads tables and partitioned tables only.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Schemas to inspect. When *None*, every schema except ``pg_catalog`` and ``information_schema``.
        table_names: Tables to restrict the query to. When *None*, all tables are included.

    Returns:
        A sequence of :class:`GeneratedColumnInfo` instances, one per generated column.
    """
    schema_filter, params = _build_schema_filter(schemas)
    if table_names is not None:
        table_filter = "c.relname = ANY(:table_names)"
        params["table_names"] = list(table_names)
    else:
        table_filter = "true"
    query = text(_GENERATED_COLUMNS_QUERY.format(schema_filter=schema_filter, table_filter=table_filter))
    result = [
        GeneratedColumnInfo(
            schema=r.schema,
            table_name=r.table_name,
            column_name=r.column_name,
            expression=r.expression,
            stored=r.stored,
        )
        for r in conn.execute(query, params)
    ]
    log.debug("Inspected %d generated columns (schemas=%s, tables=%s)", len(result), schemas, table_names)
    return result


def inspect_indexes(
    conn: Connection,
    schemas: Sequence[str] | None = None,
    table_names: Sequence[str] | None = None,
) -> Sequence[IndexInfo]:
    """Load all index definitions from the PostgreSQL system catalogs in one query.

    The query joins ``pg_index`` with ``pg_class`` and ``pg_namespace``. It uses ``pg_get_indexdef()`` to get the
    canonical ``CREATE INDEX`` statement from PostgreSQL. SQL removes the identity prefix of the statement,
    ``CREATE [UNIQUE] INDEX <name> ON <schema>.<table>``. Thus :attr:`IndexInfo.shape` holds only the definition of the
    index.

    The query checks the prefix before it removes it. It builds the prefix with ``quote_ident()`` and compares it with
    the first characters of the definition. If the definition does not start with the prefix, the function omits the
    index. An unstripped shape can never match a canonical shape, so it causes a permanent false difference.

    The result omits indexes that implement a constraint. A primary key, unique, or exclusion constraint owns its
    index, and Alembic compares the constraint. The result also omits indexes that an extension owns, as for functions
    and triggers.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Schemas to inspect. When *None*, every schema except ``pg_catalog`` and ``information_schema``.
        table_names: Tables to inspect. When *None*, the query includes all tables.

    Returns:
        A sequence of :class:`IndexInfo` instances, one per index.
    """
    schema_filter, params = _build_schema_filter(schemas)
    if table_names is not None:
        table_filter = "tc.relname = ANY(:table_names)"
        params["table_names"] = list(table_names)
    else:
        table_filter = "true"
    query = text(_INDEXES_QUERY.format(schema_filter=schema_filter, table_filter=table_filter))
    rows = conn.execute(query, params)
    result: list[IndexInfo] = []
    for r in rows:
        if r.shape is None:
            log.warning(
                "Could not normalize the definition of index %r on %r.%r; skipping it",
                r.name,
                r.schema,
                r.table_name,
            )
            continue
        result.append(IndexInfo(schema=r.schema, table_name=r.table_name, name=r.name, unique=r.unique, shape=r.shape))
    log.debug("Inspected %d indexes (schemas=%s, tables=%s)", len(result), schemas, table_names)
    return result


def inspect_grants(
    conn: Connection,
    schemas: Sequence[str] | None = None,
    *,
    source: GrantSource = "current",
) -> Sequence[GrantInfo]:
    """Load the table and schema privileges from the PostgreSQL system catalogs in one query.

    The query reads an ACL for each table and schema. ``aclexplode()`` expands each ACL to one row per grantee and
    privilege. The ``information_schema`` views are not used, because they show only the privileges that the current
    user can see.

    *source* selects the ACL:

    - ``"current"`` reads ``pg_class.relacl`` and ``pg_namespace.nspacl``, the privileges that apply now.
    - ``"initial"`` reads ``pg_init_privs``. ``initdb`` records the initial privileges of the ``public`` schema there.
      ``CREATE EXTENSION`` records the initial privileges of extension objects there.
    - ``"default"`` reads ``pg_default_acl`` for the owner of each object. These are the privileges that
      ``ALTER DEFAULT PRIVILEGES`` gives to each new table and schema of that owner. Entries for all schemas and
      entries for the schema of the table both apply.

    The result omits these privileges:

    - Privileges of the object owner. PostgreSQL gives them to the owner implicitly, so they are not grants.
    - Privileges on sequences. ``GRANT ... ON SEQUENCE`` uses other privilege names.
    - Column privileges. They are in ``pg_attribute.attacl``, not in ``relacl``.

    The result includes objects that an extension owns. Their initial privileges are in ``pg_init_privs``, so a caller
    can separate them from the grants that a user added later.

    Two grantors can give the same privilege to the same grantee. The result holds one row for the pair.
    ``grantable`` is ``True`` if one of the grantors gave the privilege ``WITH GRANT OPTION``.

    Args:
        conn: An open SQLAlchemy connection.
        schemas: Schemas to inspect. When *None*, every schema except ``pg_catalog`` and ``information_schema``.
        source: ``"current"``, ``"initial"``, or ``"default"``, as described above.

    Returns:
        A sequence of :class:`GrantInfo` instances, one per object, grantee, and privilege.

    Raises:
        ValueError: If *source* is not one of the three values.
    """
    if source not in _GRANT_ACLS:
        raise ValueError(f"source must be one of {sorted(_GRANT_ACLS)}, not {source!r}")
    table_acl, schema_acl = _GRANT_ACLS[source]
    schema_filter, params = _build_schema_filter(schemas)
    query = text(_GRANTS_QUERY.format(schema_filter=schema_filter, table_acl=table_acl, schema_acl=schema_acl))
    rows = conn.execute(query, params)
    result = [
        GrantInfo(
            schema=r.schema,
            object_type=r.object_type,
            name=r.name,
            grantee=r.grantee,
            privilege=r.privilege,
            grantable=r.grantable,
        )
        for r in rows
    ]
    log.debug("Inspected %d %s grants (schemas=%s)", len(result), source, schemas)
    return result


def current_schema(conn: Connection) -> str:
    """Return the connection's current schema, i.e. the first entry of its ``search_path``."""
    schema = conn.execute(text("SELECT current_schema()")).scalar()
    assert schema is not None, "Failed to read current_schema()"
    return schema


_EXCLUDED_SCHEMAS: Final = ("pg_catalog", "information_schema")

_GRANTS_QUERY: Final = """\
WITH objects AS (
    SELECT
        n.nspname AS schema,
        'TABLE'::text AS object_type,
        c.relname AS name,
        c.relowner AS owner,
        {table_acl} AS acl
    FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
      AND ({schema_filter})
    UNION ALL
    SELECT
        n.nspname,
        'SCHEMA'::text,
        n.nspname,
        n.nspowner,
        {schema_acl}
    FROM pg_catalog.pg_namespace n
    WHERE ({schema_filter})
)
SELECT
    o.schema,
    o.object_type,
    o.name,
    CASE WHEN a.grantee = 0 THEN 'public' ELSE pg_catalog.pg_get_userbyid(a.grantee) END AS grantee,
    a.privilege_type AS privilege,
    bool_or(a.is_grantable) AS grantable
FROM objects o
CROSS JOIN LATERAL pg_catalog.aclexplode(o.acl) a
WHERE a.grantee <> o.owner
GROUP BY o.schema, o.object_type, o.name, a.grantee, a.privilege_type
ORDER BY 1, 2, 3, 4, 5
"""
"""Read the privileges of tables and schemas. ``{table_acl}`` and ``{schema_acl}`` select the ACL to read."""

_INITIAL_ACL: Final = """(
            SELECT ip.initprivs FROM pg_catalog.pg_init_privs ip
            WHERE ip.classoid = 'pg_catalog.{catalog}'::regclass
              AND ip.objoid = {oid}
              AND ip.objsubid = 0
        )"""
"""Select the initial ACL of one object from ``pg_init_privs``. ``aclexplode(NULL)`` gives no rows."""

_DEFAULT_TABLE_ACL: Final = """NULLIF(ARRAY(
            SELECT pg_catalog.unnest(d.defaclacl) FROM pg_catalog.pg_default_acl d
            WHERE d.defaclrole = c.relowner
              AND d.defaclobjtype = 'r'
              AND d.defaclnamespace IN (0, c.relnamespace)
        ), '{}')"""
"""Collect the default ACL entries for new tables of the owner, for all schemas and for the schema of the table.

``aclexplode()`` rejects an empty array, so ``NULLIF`` turns it into ``NULL``, which gives no rows.
"""

_DEFAULT_SCHEMA_ACL: Final = """NULLIF(ARRAY(
            SELECT pg_catalog.unnest(d.defaclacl) FROM pg_catalog.pg_default_acl d
            WHERE d.defaclrole = n.nspowner
              AND d.defaclobjtype = 'n'
              AND d.defaclnamespace = 0
        ), '{}')"""
"""Collect the default ACL entries for new schemas of the owner. PostgreSQL allows them for all schemas only."""

_GRANT_ACLS: Final[Mapping[str, tuple[str, str]]] = {
    "current": ("c.relacl", "n.nspacl"),
    "initial": (
        _INITIAL_ACL.format(catalog="pg_class", oid="c.oid"),
        _INITIAL_ACL.format(catalog="pg_namespace", oid="n.oid"),
    ),
    "default": (_DEFAULT_TABLE_ACL, _DEFAULT_SCHEMA_ACL),
}
"""The table ACL and the schema ACL expression for each *source* of :func:`inspect_grants`."""

_VIEW_DEPENDENCIES_QUERY: Final = """\
SELECT DISTINCT
    n.nspname AS schema,
    c.relname AS name,
    rn.nspname AS ref_schema,
    rc.relname AS ref_name
FROM pg_catalog.pg_rewrite r
JOIN pg_catalog.pg_class c ON c.oid = r.ev_class AND c.relkind = 'v'
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_depend d
  ON d.classid = 'pg_catalog.pg_rewrite'::regclass
 AND d.objid = r.oid
 AND d.refclassid = 'pg_catalog.pg_class'::regclass
JOIN pg_catalog.pg_class rc ON rc.oid = d.refobjid AND rc.relkind = 'v'
JOIN pg_catalog.pg_namespace rn ON rn.oid = rc.relnamespace
WHERE r.rulename = '_RETURN'
  AND d.refobjid <> r.ev_class
  AND ({schema_filter})
ORDER BY 1, 2, 3, 4
"""

_VIEWS_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS name,
    'CREATE OR REPLACE VIEW ' || quote_ident(n.nspname) || '.' || quote_ident(c.relname)
        || CASE WHEN c.reloptions IS NULL THEN ''
                ELSE ' WITH ('
                    || array_to_string(ARRAY(SELECT lower(o) FROM unnest(c.reloptions) o ORDER BY 1), ', ')
                    || ')'
           END
        || ' AS' || chr(10) || pg_get_viewdef(c.oid, true) AS definition
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'v'
  AND ({schema_filter})
  AND NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_depend d
      WHERE d.classid = 'pg_catalog.pg_class'::regclass
        AND d.objid = c.oid
        AND d.deptype = 'e'
  )
ORDER BY n.nspname, c.relname
"""

_CHECK_CONSTRAINTS_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS table_name,
    con.conname AS name,
    pg_catalog.pg_get_expr(con.conbin, con.conrelid, true) AS expression,
    con.convalidated AS validated
FROM pg_catalog.pg_constraint con
JOIN pg_catalog.pg_class c ON c.oid = con.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE con.contype = 'c'
  AND ({schema_filter})
  AND ({table_filter})
  AND NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_depend d
      WHERE d.classid = 'pg_catalog.pg_constraint'::regclass
        AND d.objid = con.oid
        AND d.deptype = 'e'
  )
ORDER BY n.nspname, c.relname, con.conname
"""

_SERVER_DEFAULTS_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS table_name,
    a.attname AS column_name,
    pg_catalog.pg_get_expr(ad.adbin, ad.adrelid) AS expression
FROM pg_catalog.pg_attrdef ad
JOIN pg_catalog.pg_attribute a ON a.attrelid = ad.adrelid AND a.attnum = ad.adnum
JOIN pg_catalog.pg_class c ON c.oid = ad.adrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'f')
  AND NOT a.attisdropped
  AND a.attgenerated = ''
  AND ({schema_filter})
  AND ({table_filter})
ORDER BY n.nspname, c.relname, a.attname
"""

_GENERATED_COLUMNS_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS table_name,
    a.attname AS column_name,
    pg_catalog.pg_get_expr(ad.adbin, ad.adrelid) AS expression,
    a.attgenerated = 's' AS stored
FROM pg_catalog.pg_attrdef ad
JOIN pg_catalog.pg_attribute a ON a.attrelid = ad.adrelid AND a.attnum = ad.adnum
JOIN pg_catalog.pg_class c ON c.oid = ad.adrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p')
  AND NOT a.attisdropped
  AND a.attgenerated <> ''
  AND ({schema_filter})
  AND ({table_filter})
ORDER BY n.nspname, c.relname, a.attname
"""

_INDEXES_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    tc.relname AS table_name,
    ic.relname AS name,
    i.indisunique AS unique,
    CASE
        WHEN left(d.definition, length(d.prefix)) = d.prefix
        THEN substr(d.definition, length(d.prefix) + 1)
    END AS shape
FROM pg_catalog.pg_index i
JOIN pg_catalog.pg_class ic ON ic.oid = i.indexrelid
JOIN pg_catalog.pg_class tc ON tc.oid = i.indrelid
JOIN pg_catalog.pg_namespace n ON n.oid = tc.relnamespace
CROSS JOIN LATERAL (
    SELECT
        pg_catalog.pg_get_indexdef(i.indexrelid) AS definition,
        'CREATE '
            || CASE WHEN i.indisunique THEN 'UNIQUE ' ELSE '' END
            || 'INDEX '
            || pg_catalog.quote_ident(ic.relname)
            || ' ON '
            || pg_catalog.quote_ident(n.nspname) || '.' || pg_catalog.quote_ident(tc.relname)
            || ' ' AS prefix
) d
WHERE tc.relkind IN ('r', 'm', 'p')
  AND ({schema_filter})
  AND ({table_filter})
  AND NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_constraint con
      WHERE con.conindid = i.indexrelid
        AND con.contype IN ('p', 'u', 'x')
  )
  AND NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_depend dep
      WHERE dep.classid = 'pg_catalog.pg_class'::regclass
        AND dep.objid = i.indexrelid
        AND dep.deptype = 'e'
  )
ORDER BY n.nspname, tc.relname, ic.relname
"""

_FUNCTIONS_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    p.proname AS name,
    pg_get_functiondef(p.oid) AS definition,
    pg_catalog.pg_get_function_identity_arguments(p.oid) AS identity_args
FROM pg_catalog.pg_proc p
JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
WHERE p.prokind IN ('f', 'p')
  AND ({schema_filter})
  AND NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_depend d
      WHERE d.classid = 'pg_catalog.pg_proc'::regclass
        AND d.objid = p.oid
        AND d.deptype = 'e'
  )
ORDER BY n.nspname, p.proname, identity_args
"""

_TRIGGERS_QUERY: Final = """\
SELECT
    n.nspname AS schema,
    c.relname AS table_name,
    t.tgname AS trigger_name,
    pg_catalog.pg_get_triggerdef(t.oid) AS definition
FROM pg_catalog.pg_trigger t
JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE NOT t.tgisinternal
  AND t.tgparentid = 0
  AND ({schema_filter})
  AND NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_depend d
      WHERE d.classid = 'pg_catalog.pg_trigger'::regclass
        AND d.objid = t.oid
        AND d.deptype = 'e'
  )
ORDER BY n.nspname, c.relname, t.tgname
"""


def _build_schema_filter(schemas: Sequence[str] | None) -> tuple[str, dict[str, object]]:
    """Build the SQL WHERE clause fragment and bind params for schema filtering."""
    if schemas is not None:
        return "n.nspname = ANY(:schemas)", {"schemas": list(schemas)}
    excluded = list(_EXCLUDED_SCHEMAS)
    return "n.nspname != ALL(:excluded_schemas)", {"excluded_schemas": excluded}
