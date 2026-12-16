## 1. Plugin

- [x] 1.1 Add the `alembic_pg_autogen.warnings` comparator on `autogenerate` at `LAST`
- [x] 1.2 Add the rules for a possible rename, a `NOT NULL` column without a server default, and a type change
- [x] 1.3 Write the warnings as comments above the operations, and log them

## 2. Tests and documentation

- [x] 2.1 Integration tests for each rule, for columns that need no review, and for turning off the plugin
- [x] 2.2 README and CHANGELOG
