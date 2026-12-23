# Changelog

This file lists the changes in each release of alembic-pg-autogen. The top section, marked unreleased, lists the changes
since the last release. A change that can break existing code has a **Breaking:** label. The
[GitHub releases](https://github.com/eddieland/alembic-pg-autogen/releases) list every pull request.

## 0.7.2 (unreleased)

### Fixed

- A migration that drops and creates a view keeps the triggers of the view that `pg_triggers` does not manage. Before
  this fix, `DROP VIEW` removed these triggers, and the migration did not create them again. The upgrade now fails when
  such a trigger names a removed column, or when the same migration drops its function
  ([#113](https://github.com/eddieland/alembic-pg-autogen/pull/113)).
- A migration keeps the options of a view: `security_invoker`, `security_barrier`, and `WITH CHECK OPTION`. Before this
  fix, each `CREATE OR REPLACE VIEW` left them out, so the upgrade removed them from the view. A view without
  `security_invoker` runs with the rights of its owner and can skip row-level security. After this fix, the first run
  can show views that lost their options. If an `ALTER VIEW` set an option, add the option to `pg_views`. The migration
  removes an option that the declaration does not have, and a comment names it
  ([#111](https://github.com/eddieland/alembic-pg-autogen/pull/111)).
- Autogenerate logs a warning when a migration replaces a trigger that is disabled, or that has the state
  `ENABLE REPLICA` or `ENABLE ALWAYS`. The migration drops and creates the trigger, so the new trigger has the default
  state ([#120](https://github.com/eddieland/alembic-pg-autogen/pull/120)).
- A function, view, or trigger can contain `:name` in a string, such as `'{"a":true}'`. Before this fix, autogenerate
  or the upgrade stopped with an error. In a declaration, `\:` still means a plain colon, and `\\:` means a backslash
  and a colon. A downgrade keeps each `\:` of the old definition
  ([#119](https://github.com/eddieland/alembic-pg-autogen/pull/119)).
- Autogenerate logs a warning when the database has an overload of a declared function that `pg_functions` does not
  declare. A new parameter type creates a second function, and the migration keeps the old one. The README said that the
  migration drops it ([#118](https://github.com/eddieland/alembic-pg-autogen/pull/118)).
- A server default or a generated column with a `%` compares correctly on psycopg. Before this fix, the comparison
  doubled each `%`. A column that did not change got an operation that stored `'50%%'` in place of `'50%'`
  ([#110](https://github.com/eddieland/alembic-pg-autogen/pull/110)).
- Autogenerate logs a warning when a `REVOKE` in `upgrade()` also removes column privileges. `pg_grants` does not
  support column privileges, so the migration removes them and `downgrade()` does not restore them
  ([#117](https://github.com/eddieland/alembic-pg-autogen/pull/117)).
- A string in `pg_functions`, `pg_views`, or `pg_triggers` can hold more than one `CREATE` statement. Before this fix,
  autogenerate read only the first name. It dropped the other declared objects when they existed in the database, and
  it did not create them when they were missing
  ([#112](https://github.com/eddieland/alembic-pg-autogen/pull/112)).
- A trigger on a partitioned table gives no `DROP TRIGGER` for its partitions. Before this fix, each autogenerate on
  PostgreSQL 15 and later added these statements, and the upgrade failed. `inspect_triggers()` no longer returns the
  copies of a trigger that PostgreSQL makes for the partitions
  ([#114](https://github.com/eddieland/alembic-pg-autogen/pull/114)).
- `pg_functions` accepts `CREATE PROCEDURE`. Before this fix, autogenerate stopped with
  `Cannot parse function identity` ([#112](https://github.com/eddieland/alembic-pg-autogen/pull/112)).
- Autogenerate finds the table of a declared trigger through the whole `search_path` when the table has no schema.
  Before this fix, it used only the first schema. When the table was in a later schema, the migration dropped the
  declared trigger ([#116](https://github.com/eddieland/alembic-pg-autogen/pull/116)).

## 0.7.1 (2026-12-17)

### Removed

- The `docs` extra. The packages that build the documentation are now in the `docs` dependency group, which the
  published package does not include ([#98](https://github.com/eddieland/alembic-pg-autogen/pull/98)).

## 0.7.0 (2026-12-17)

### Added

- The `alembic_pg_autogen.warnings` plugin warns about two more operations. A `drop_table` next to a `create_table` in
  the same schema can be a renamed table. An `alter_column` that sets `NOT NULL` fails if a row holds `NULL`
  ([#88](https://github.com/eddieland/alembic-pg-autogen/issues/88)).
- The `alembic_pg_autogen.generated` plugin compares the expressions of generated columns through PostgreSQL. On
  PostgreSQL 17 and later, a changed expression gives `ALTER TABLE ... ALTER COLUMN ... SET EXPRESSION`. It replaces the
  text comparison of Alembic for generated columns. That comparison gave false warnings for expressions that did not
  change ([#89](https://github.com/eddieland/alembic-pg-autogen/issues/89)).

## 0.6.0 (2026-12-16)

### Fixed

- View inspection skips views that an extension owns. Before this fix, a declared `pg_views` list emitted `DROP VIEW`
  for the PostGIS views `geometry_columns` and `geography_columns`
  ([#59](https://github.com/eddieland/alembic-pg-autogen/pull/59)).
- The `autogenerate_plugins` examples list `alembic.autogenerate.checkconstraint_byname`. Without it, Alembic 1.19.2 and
  later do not detect added and removed named check constraints
  ([#65](https://github.com/eddieland/alembic-pg-autogen/issues/65)).
- A view change that removes, renames, or retypes a column, and a function change to the return type, now render as
  `DROP` and `CREATE`. Before this fix, autogenerate failed on these changes
  ([#61](https://github.com/eddieland/alembic-pg-autogen/issues/61)).
- Autogenerate orders view operations by the dependencies between views. A view that selects from another view is
  created after it and dropped before it. The order of the strings in `pg_views` no longer matters
  ([#63](https://github.com/eddieland/alembic-pg-autogen/issues/63)).

### Added

- A new plugin, `alembic_pg_autogen.warnings`, writes a comment above each operation that a person must review. The
  operations are a possible column rename, a `NOT NULL` column without a server default value, and a column type change.
  The plugin also logs each warning. The warnings never fail a run. Add `"~alembic_pg_autogen.warnings"` to
  `autogenerate_plugins` to disable them ([#68](https://github.com/eddieland/alembic-pg-autogen/issues/68)).

### Changed

- **Behavior change:** a new plugin, `alembic_pg_autogen.serverdefaults`, compares column server defaults on PostgreSQL.
  It compares the expressions that PostgreSQL stores and does not run them. It runs without
  `compare_server_default=True`, so the first run can show defaults that drifted. A `json` default no longer stops
  autogenerate. A `nextval()` default no longer advances its sequence. A `NULL` default no longer gives a change on each
  run. Add `"~alembic_pg_autogen.serverdefaults"` to `autogenerate_plugins` to disable it
  ([#67](https://github.com/eddieland/alembic-pg-autogen/issues/67)).
- `include_name` and `include_object` apply to functions, triggers, and views. The type strings are `"function"`,
  `"trigger"`, and `"view"`. A rejected object gets no create, replace, or drop. **Behavior change:** some
  `include_object` callbacks return `False` for each type that they do not know. Such a callback now also excludes these
  objects from the comparison. A filter that tests `type_ == "table"` is not affected
  ([#62](https://github.com/eddieland/alembic-pg-autogen/issues/62)).
- The package metadata uses `e@eddie.land` as the author email
  ([#60](https://github.com/eddieland/alembic-pg-autogen/pull/60)).
- CI runs the test suite on PostgreSQL 14, 15, 16, 17, and 18
  ([#66](https://github.com/eddieland/alembic-pg-autogen/issues/66)).

## 0.5.0 (2026-11-03)

- Add the `pg_grants` key. It compares table and schema grants with the PostgreSQL catalog.
- Compare index definitions (`WHERE` predicate, access method, `INCLUDE` columns, and operator classes) through
  PostgreSQL.
- Match unnamed check constraints by their canonical expression.
- Add a squash command that replaces the start of a revision chain with one revision.
- `alembic check` fails while the comparator keeps a check constraint.

## 0.4.0 (2026-11-03)

- Support check constraint enums with deferred validation.
- Add an opt-in rewriter that skips `drop_index` for tables that the same migration drops.

## 0.3.0 (2026-08-27)

- Quote the schema and view identifiers in a rendered `DROP VIEW`.

## 0.2.0 (2026-08-20)

- Add the `IGNORED` sentinel, which leaves an object type unmanaged. An absent key also means `IGNORED`.
- Compare check constraint expressions through PostgreSQL.
- Register the operation renderers when the package is imported.

## 0.1.0 (2026-07-22)

- Add PostgreSQL views.

## 0.0.4 (2026-02-26) and earlier

- First releases, with functions and triggers.
