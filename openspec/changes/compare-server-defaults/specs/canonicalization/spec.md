## ADDED Requirements

### Requirement: Canonicalize column defaults

The module SHALL provide `canonicalize_server_defaults(conn, *, schema, table_name, defaults)`. It SHALL apply each
default with `ALTER COLUMN ... SET DEFAULT` to an empty `TEMP` copy of the table in a savepoint, read it back with
`pg_get_expr(adbin, adrelid)`, and roll back the savepoint. A default that PostgreSQL stores as no default SHALL map to
*None*. A default that PostgreSQL rejects SHALL be absent from the result.

#### Scenario: Round trip

- **WHEN** the defaults are `'{}'` on a `json` column, `nextval('s')`, `NULL`, and a call to a missing function
- **THEN** the result is `'{}'::json`, `nextval('s'::regclass)`, and *None*, and the missing function is absent
- **AND** the table has no default after the call
