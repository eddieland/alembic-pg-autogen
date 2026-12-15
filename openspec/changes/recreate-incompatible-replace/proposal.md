## Why

PostgreSQL rejects `CREATE OR REPLACE VIEW` when the new query removes, renames, reorders, or retypes a column (SQLSTATE
`42P16`). It rejects `CREATE OR REPLACE FUNCTION` when the return type or an input parameter name changes (SQLSTATE
`42P13`). These are ordinary edits. Before this change, `canonicalize()` raised the error and stopped
`alembic revision --autogenerate`. A rendered `CREATE OR REPLACE` would also fail at `alembic upgrade`. Issue #61 asks
for a fix.

## What Changes

- `canonicalize()` executes each function statement and each view statement in its own nested savepoint. On `42P13` for
  a function or `42P16` for a view, it drops the existing object with `CASCADE` and executes the statement again. Then
  it executes the earlier statements of the same object type again. Every other error raises unchanged.
- A new function `canonicalize_with_recreated()` returns the `CanonicalState` and the identities of the existing views
  and functions that the drop or its cascade created again. `CanonicalState` keeps its three fields.
- `_order_ops` turns a `REPLACE` of such an object into a `DROP` in the drop group and a `CREATE` in the create group.
- `CreateViewOp`, `DropViewOp`, `CreateFunctionOp`, and `DropFunctionOp` take a `recreate` keyword. `reverse()` keeps
  it.
- The renderer puts a comment above a `DROP` with `recreate=True`. The `DROP` has no `CASCADE`.
- When `pg_grants` is managed, the comparator ignores the current grants of a recreated view. The declared grants come
  out as `GRANT` after the `CREATE VIEW`.

## Non-goals

- **Dependent objects.** A view or trigger that depends on the recreated object, and that the migration does not change,
  makes the `DROP` fail at upgrade. PostgreSQL names the object in the error. Issue #63 orders view operations by their
  dependencies.
- **Prediction in Python.** The change does not compare column lists. PostgreSQL decides.

## Capabilities

### Modified Capabilities

- `canonicalization`: handle `42P16` and `42P13`, and report the recreated objects.
- `alembic-compare`: order a recreated object as a drop and a create, and grant again on a recreated view.
- `alembic-render`: comment above the drop of a recreated object.

## Impact

- `src/alembic_pg_autogen/canonicalize.py`, `compare.py`, `ops.py`, and `render.py`.
- New tests in `tests/alembic_pg_autogen/test_e2e_recreate.py`.
- README and `docs/quickstart.rst` gain a section on changes that need `DROP` and `CREATE`.
