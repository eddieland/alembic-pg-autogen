## Why

Two schemas do not show whether some changes are safe. Autogenerate emits them with no marker:

- A renamed column appears as a drop and an add. The drop loses the data.
- A `NOT NULL` column without a server default value fails to add to a table that has rows.
- A column type change can rewrite the table under an `ACCESS EXCLUSIVE` lock.

The person who reviews the migration must find these operations without help.

## What Changes

- A new plugin, `alembic_pg_autogen.warnings`, runs after all other comparators. It marks each of the operations above.
- The renderers of `AddColumnOp`, `DropColumnOp`, and `AlterColumnOp` write the warnings of a marked operation as a
  comment above it.
- The plugin logs each warning and a summary line.
- The warnings never fail a run. A strict mode stays out of scope until someone asks for it.
- `"~alembic_pg_autogen.warnings"` in `autogenerate_plugins` disables the warnings.

## Capabilities

### New Capabilities

- `review-warnings`: comments and log lines for operations that a person must review.

## Impact

- New module `src/alembic_pg_autogen/review_warnings.py`, registered in `src/alembic_pg_autogen/__init__.py`.
- The module replaces the renderers of three Alembic operation types at import. An operation with no warnings renders as
  before.
- Checks for locks and rewrites in raw SQL come later, when postgast can classify statements.
