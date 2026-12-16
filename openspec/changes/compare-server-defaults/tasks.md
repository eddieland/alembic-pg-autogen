## 1. Inspect and canonicalize

- [x] 1.1 Add `ServerDefaultInfo` and `inspect_server_defaults()`
- [x] 1.2 Add `canonicalize_server_defaults()` on an empty `TEMP` copy of the table

## 2. Comparator

- [x] 2.1 Add the `alembic_pg_autogen.serverdefaults` plugin at `FIRST` for the `postgresql` qualifier
- [x] 2.2 Leave callable `compare_server_default`, computed, identity, and `SERIAL` columns to Alembic

## 3. Tests and documentation

- [x] 3.1 Integration tests for `json`, `nextval()`, `NULL`, a changed default, a removed default, and `SERIAL`
- [x] 3.2 Integration tests for turning off the plugin and for a callable `compare_server_default`
- [x] 3.3 README and CHANGELOG
