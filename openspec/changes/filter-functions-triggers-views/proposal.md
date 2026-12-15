## Why

Inside a managed type, the extension drops every object that the user did not declare. A user cannot keep one function
that another tool owns, such as a partition maintenance function. Alembic's `include_name` and `include_object` hooks
already filter check constraints, indexes, and grants in this project. `_compare_pg_objects` did not call them for
functions, triggers, or views. Issue #62 asks for a fix.

## What Changes

- `_compare_pg_objects` filters both sides of the comparison after canonicalization and before `diff()`.
- The type strings are `"function"`, `"trigger"`, and `"view"`. `parent_names` holds `schema_name`, with `None` for the
  default schema. A trigger also gets `table_name`.
- A database object goes through `include_name`, then `include_object` with `reflected=True`. A declared object goes
  through `include_object` only, with `reflected=False` and the database object of the same identity as `compare_to`.
- A rejected object leaves both sides. Each declared object that a filter rejects gets one warning.

## Non-goals

- **Grants on views.** They keep skipping the table filters.
- **New configuration keys.** The change uses the Alembic hooks only.

## Capabilities

### Modified Capabilities

- `alembic-compare`: apply the Alembic filters to functions, triggers, and views.

## Impact

- `src/alembic_pg_autogen/compare.py`.
- Behavior change: an `include_object` that returns `False` for each unknown type now also excludes functions, triggers,
  and views.
