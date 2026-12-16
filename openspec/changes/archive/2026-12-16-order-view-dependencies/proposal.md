## Why

A view that selects from another view is common. Before this change, `_order_ops` kept the `(schema, name)` order of
view operations. A new view `a_report` over a new view `z_base` rendered `CREATE VIEW a_report` first. Then
`alembic upgrade` failed with "relation does not exist". `canonicalize()` also executed `pg_views` in declaration order,
so a dependent view declared first failed at autogenerate time. Issue #63 asks for a fix.

## What Changes

- `canonicalize()` executes the view statements in passes. A statement that fails with SQLSTATE `42P01` (undefined
  table) waits for the next pass. When a pass applies no statement, the first error that remains raises. Every other
  error raises on the first pass.
- A new public function `inspect_view_dependencies(conn, schemas=None)` returns `(dependent, referenced)` pairs between
  regular views. Each side is a `(schema, name)` tuple.
- `canonicalize_details()` returns a `CanonicalDetails` with the fields `state`, `recreated`, and `view_dependencies`.
  The comparator reads the current edges from the live catalog and the desired edges from the savepoint.
- `_order_ops` sorts the view create group with the referenced view first, and the view drop group with the dependent
  view first. Ties keep the `(schema, name)` order.
- A view can stop selecting from a view that the migration drops. `_order_ops` puts the replace of that view before the
  view drops, when its new definition selects from no view that the migration creates.
- After a drop with `CASCADE`, `canonicalize()` executes the earlier view statements again in passes. The drop, the
  statement, and these passes run in one nested savepoint. When they fail, the savepoint rolls back, and the statement
  waits for the next pass.

## Non-goals

- **Functions and materialized views.** Their operations keep the `(schema, name)` order.
- **Unchanged dependent views.** A dependent view that the migration does not change still makes the `DROP` of a
  recreated view fail at upgrade.
- **A new `CanonicalState` field.** A test pins three fields on `CanonicalState`, so the edges go on `CanonicalDetails`.

## Capabilities

### Modified Capabilities

- `canonicalization`: execute view statements in passes, and return the desired view edges.
- `catalog-inspector`: read the dependencies between views.
- `alembic-compare`: order view operations by their dependencies.

## Impact

- `src/alembic_pg_autogen/canonicalize.py`, `compare.py`, `inspect.py`, and `__init__.py`.
