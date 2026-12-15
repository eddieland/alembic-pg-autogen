## ADDED Requirements

### Requirement: Compare server defaults as expressions

The plugin `alembic_pg_autogen.serverdefaults` SHALL compare the canonical declared default of each column with the
catalog default. It SHALL set `modify_server_default` on the `AlterColumnOp` when the two differ. It SHALL evaluate
neither default.

#### Scenario: json default

- **WHEN** a column has the default `'{}'` in the database and `server_default=text("'{}'")` in the model
- **THEN** autogenerate does not raise and emits no `alter_column`

#### Scenario: nextval default

- **WHEN** a column has the default `nextval('s')` in the database and in the model
- **THEN** autogenerate emits no `alter_column` and the sequence `s` does not advance

#### Scenario: NULL default

- **WHEN** a column has no default in the database and `server_default=text("NULL")` in the model
- **THEN** autogenerate emits no `alter_column`

#### Scenario: Changed default

- **WHEN** a column has the default `1` in the database and `server_default=text("2")` in the model
- **THEN** autogenerate emits one `alter_column` with `server_default=sa.text('2')`

### Requirement: Share columns with the comparators of Alembic

The comparator SHALL run at `DispatchPriority.FIRST` with the qualifier `postgresql`, and return `STOP` for each column
that it compares. It SHALL return `CONTINUE` when `compare_server_default` is a callable, when a column is computed or
an identity column, when the model column is the `SERIAL` column of its table, and when the model default is not a plain
`DefaultClause`.

#### Scenario: compare_server_default is True

- **WHEN** `compare_server_default=True` and a column has a `json` default
- **THEN** autogenerate does not raise

#### Scenario: Callable compare_server_default

- **WHEN** `compare_server_default` is a callable
- **THEN** the callable decides each column

#### Scenario: Plugin turned off

- **WHEN** `autogenerate_plugins` holds `"~alembic_pg_autogen.serverdefaults"`
- **THEN** the comparator does not run
