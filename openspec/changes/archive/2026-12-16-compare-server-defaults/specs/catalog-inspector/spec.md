## ADDED Requirements

### Requirement: Read column defaults from the PostgreSQL catalog

The module SHALL provide `ServerDefaultInfo` with the fields `schema`, `table_name`, `column_name`, and `expression`. It
SHALL provide `inspect_server_defaults(conn, schemas=None, table_names=None)`. The function SHALL read
`pg_get_expr(adbin, adrelid)` from `pg_attrdef` in one query. It SHALL omit generated columns and dropped columns. It
SHALL include the tables that an extension owns.

#### Scenario: Generated column

- **WHEN** a table has a column with `DEFAULT 1` and a generated column
- **THEN** the result holds the default of the first column only
