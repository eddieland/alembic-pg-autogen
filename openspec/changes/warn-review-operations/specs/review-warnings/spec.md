## ADDED Requirements

### Requirement: Warn above operations that a person must review

The plugin `alembic_pg_autogen.warnings` SHALL check the upgrade operations after all other comparators. It SHALL write
a comment above each operation below in the migration file. The comment SHALL start with `WARNING:`. The plugin SHALL
log the warning at the `WARNING` level. It SHALL escape each character in the warning that is not printable.

- A `drop_column` on a table that also gets an `add_column` in the same upgrade.
- An `add_column` with `nullable=False`, no identity, no computed value, and no server default value. A `FetchedValue`
  marker and a literal `NULL` default give no value.
- An `alter_column` that changes the column type.

#### Scenario: Possible rename

- **WHEN** the database has column `t.old_name` and the model has column `t.new_name` instead
- **THEN** the comment above `op.drop_column('t', 'old_name')` names both columns and `new_column_name`

#### Scenario: NOT NULL column without a server default

- **WHEN** the model adds column `t.n` with `nullable=False` and no server default
- **THEN** the comment above `op.add_column` says that the add fails if the table has rows

#### Scenario: Server default with no value

- **WHEN** the model adds column `t.n` with `nullable=False` and `server_default=FetchedValue()`
- **THEN** the comment above `op.add_column` says that the add fails if the table has rows

#### Scenario: Type change

- **WHEN** the model changes column `t.n` from `integer` to `bigint`
- **THEN** the comment above `op.alter_column` names the `ACCESS EXCLUSIVE` lock

#### Scenario: Column that needs no review

- **WHEN** the model adds a nullable column, a column with a server default, or an identity column
- **THEN** the migration has no warning comment and the plugin logs no warning

### Requirement: Warnings never fail a run

The plugin SHALL NOT raise and SHALL NOT change the operations. `"~alembic_pg_autogen.warnings"` in
`autogenerate_plugins` SHALL disable the comments and the log lines.

#### Scenario: Plugin disabled

- **WHEN** `autogenerate_plugins` holds `"~alembic_pg_autogen.warnings"` and the model changes a column type
- **THEN** the migration has `op.alter_column` and no warning comment
