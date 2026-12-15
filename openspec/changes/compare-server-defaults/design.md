## Context

Alembic runs its server default comparators for each column that exists on both sides. They share the dispatch subgroup
`server_default`. `_user_compare_server_default` runs at `FIRST`. It returns `STOP` when `compare_server_default` is
`False`, so the default setting skips every later comparator of the subgroup. The value comparison,
`_dialect_impl_compare_server_default`, runs at `LAST`. It raises for a `json` default.

The dispatcher runs the qualifiers in the order `postgresql`, then `default`, at each priority. A comparator with the
`postgresql` qualifier at `FIRST` therefore runs before every comparator of Alembic in the subgroup.

## Decisions

### D1: The comparator replaces the value comparison of Alembic for the columns that it compares

The comparator registers on `column` / `server_default`, qualifier `postgresql`, priority `FIRST`. For a column that it
compares, it sets `existing_server_default`, sets `modify_server_default` on a change, and returns `STOP`. Alembic's
comparators for the subgroup then do not run for that column.

Options that we rejected:

- **Warn when both run.** The comparator of Alembic runs first in its own chain and can raise. A warning cannot stop the
  `json` failure or the `nextval()` side effect for a user who set `compare_server_default=True`.
- **Defer to Alembic when `compare_server_default=True`.** The three failures stay for the users who asked for default
  comparison.
- **Run after Alembic and correct its result.** Alembic's comparison has already run, so it has already raised or
  advanced the sequence.

### D2: The comparator runs when `compare_server_default` is `False`

A `FIRST` comparator in the `postgresql` qualifier runs before Alembic's `STOP`. The proposal asks for activation
without configuration. Users turn it off with `"~alembic_pg_autogen.serverdefaults"` in `autogenerate_plugins`. The
CHANGELOG marks this as a behavior change.

### D3: Some columns stay with Alembic

The comparator returns `CONTINUE` and Alembic decides in these cases:

- `compare_server_default` is a callable. The user wrote the rule.
- The model column or the database column is computed or an identity column. Alembic has comparators for both.
- The model column is the `SERIAL` column of its table (`table._autoincrement_column`) and has no server default.
- The model default is not a plain `DefaultClause`, for example `FetchedValue`.
- Autogenerate runs offline.

### D4: The declared default is the `CREATE TABLE` text

`DDLCompiler.get_column_default_string()` gives the text that SQLAlchemy writes in `CREATE TABLE`. A Python string
becomes a quoted literal. When this text equals the catalog text, the comparator skips the round trip.

### D5: The round trip runs on an empty `TEMP` copy of the table

`canonicalize_server_defaults()` reuses the copy that check constraints use (`CREATE TEMP TABLE ... (LIKE ...)`). A
default cannot reference a column, so the copy always gives the real table's form. A rejected default logs a warning and
gives no operation.

## Risks

- **A default and a type change on one column.** The copy has the current column type. The canonical default can then
  differ from the form after the type change, and the next run shows one more `alter_column`.
- **Expressions with equal values.** `now()` and `CURRENT_TIMESTAMP` give a change, as the proposal states.
