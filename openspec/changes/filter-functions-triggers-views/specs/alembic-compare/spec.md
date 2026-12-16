## ADDED Requirements

### Requirement: Alembic filters for functions, triggers, and views

The comparator SHALL call the Alembic filters for each function, trigger, and view. The type strings SHALL be
`"function"`, `"trigger"`, and `"view"`. The name SHALL be the object name without a schema. `parent_names` SHALL hold
`schema_name`, with `None` for the default schema. A trigger SHALL also get `table_name`.

The calls SHALL match the Alembic calls for tables:

- `include_name` SHALL get each database object.
- `include_object` SHALL get each declared object with `reflected=False`. `compare_to` SHALL be the database object of
  the same identity, or `None`.
- `include_object` SHALL get each database object with no declared counterpart, with `reflected=True` and
  `compare_to=None`.

The comparator SHALL remove a rejected object from both sides of the comparison. It SHALL log one warning for each
rejected declared object. An object type that is not managed SHALL call no filter.

#### Scenario: Keep an undeclared function

- **WHEN** the database holds functions `keep_me()` and `drop_me()`, `pg_functions=[]`, and `include_name` returns
  `False` for type `"function"` and name `keep_me`
- **THEN** the migration holds a `DROP FUNCTION` for `drop_me` only

#### Scenario: Trigger parent names

- **WHEN** `pg_triggers` is managed and a trigger exists on table `t`
- **THEN** `include_name` receives `table_name="t"` in `parent_names`

#### Scenario: Declared object with a database counterpart

- **WHEN** the database holds function `f()` and `pg_functions` declares `f()` with another body
- **THEN** `include_object` gets one call for `f`, with `reflected=False` and the database `f()` as `compare_to`

#### Scenario: Declared object rejected

- **WHEN** `include_object` rejects a declared function
- **THEN** the comparator emits no operation for it and logs one warning that names it

#### Scenario: Unmanaged type

- **WHEN** `pg_functions` is absent
- **THEN** no filter receives the type `"function"`
