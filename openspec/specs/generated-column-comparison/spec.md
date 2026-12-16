# generated-column-comparison

## Purpose

Compares the expressions of generated columns through PostgreSQL. The comparator adds the declared expression to an
empty copy of the table and compares the stored expression with the catalog expression. PostgreSQL evaluates neither
expression.

## Requirements

### Requirement: Compare generation expressions

The plugin `alembic_pg_autogen.generated` SHALL compare the canonical declared expression of each generated column with
the catalog expression. It SHALL skip the server default comparison of Alembic for a generated column.

#### Scenario: Expression did not change

- **WHEN** a column has the expression `(a)::text || 'x'::text` in the database and `Computed("a::text || 'x'")` in the
  model
- **THEN** autogenerate emits no operation and logs no warning

#### Scenario: Changed expression on PostgreSQL 17 or later

- **WHEN** a column has the expression `(a * 2)` in the database and `Computed("a * 3")` in the model
- **THEN** the upgrade executes `ALTER TABLE t ALTER COLUMN b SET EXPRESSION AS (a * 3)`
- **AND** the downgrade sets the expression `(a * 2)`

#### Scenario: Changed expression on PostgreSQL 16 or earlier

- **WHEN** the expression changes and the server is PostgreSQL 16 or earlier
- **THEN** autogenerate emits no operation and logs a warning

### Requirement: Report changes that need a drop and an add

The plugin SHALL log a warning and emit no operation when a column becomes generated or stops being generated.

#### Scenario: Column becomes generated

- **WHEN** a plain column in the database is a `Computed` column in the model
- **THEN** autogenerate logs a warning that names the column and emits no operation

### Requirement: Disable the plugin

The plugin SHALL emit nothing when `autogenerate_plugins` excludes `alembic_pg_autogen.generated`.

#### Scenario: Plugin excluded

- **WHEN** `autogenerate_plugins` contains `~alembic_pg_autogen.generated`
- **THEN** a changed expression gives no `SET EXPRESSION`
