## ADDED Requirements

### Requirement: Canonicalize column defaults

The module SHALL provide `canonicalize_server_defaults(conn, *, schema, table_name, defaults, types=None)`. It SHALL
apply each default with `ALTER COLUMN ... SET DEFAULT` to an empty `TEMP` copy of the table in a savepoint. It SHALL
read each stored default with `pg_get_expr(adbin, adrelid)`. It SHALL then run `ROLLBACK TO SAVEPOINT`. For a column in
*types*, it SHALL change the column type of the copy before it sets the default. A default that PostgreSQL stores as no
default SHALL map to *None*. A default that PostgreSQL rejects SHALL be absent from the result.

#### Scenario: Round trip

- **WHEN** the defaults are `'{}'` on a `json` column, `nextval('s')`, `NULL`, and a call to a missing function
- **THEN** the result is `'{}'::json`, `nextval('s'::regclass)`, and *None*, and the missing function is absent
- **AND** the table has no default after the call
