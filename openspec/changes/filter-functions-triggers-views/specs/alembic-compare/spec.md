## ADDED Requirements

### Requirement: Alembic filters for functions, triggers, and views

The comparator SHALL send each function, trigger, and view through the Alembic filters, with the type strings
`"function"`, `"trigger"`, and `"view"`. The name SHALL be the object name without a schema. `parent_names` SHALL hold
`schema_name`, with `None` for the default schema. A trigger SHALL also get `table_name`. A database object SHALL go
through `include_name` and then through `include_object` with `reflected=True` and `compare_to=None`. A declared object
SHALL go through `include_object` only, with `reflected=False` and the database object of the same identity as
`compare_to`. The comparator SHALL remove a rejected object from both sides of the comparison. It SHALL log one warning
for each declared object that a filter rejects. An object type that is not managed SHALL call no filter.

#### Scenario: Keep an undeclared function

- **WHEN** the database holds functions `keep_me()` and `drop_me()`, `pg_functions=[]`, and `include_name` returns
  `False` for type `"function"` and name `keep_me`
- **THEN** the migration holds a `DROP FUNCTION` for `drop_me` only

#### Scenario: Trigger parent names

- **WHEN** `pg_triggers` is managed and a trigger exists on table `t`
- **THEN** `include_name` receives `table_name="t"` in `parent_names`

#### Scenario: Declared object rejected

- **WHEN** `include_object` rejects a declared function
- **THEN** the comparator emits no operation for it and logs one warning that names it

#### Scenario: Unmanaged type

- **WHEN** `pg_functions` is absent
- **THEN** no filter receives the type `"function"`
