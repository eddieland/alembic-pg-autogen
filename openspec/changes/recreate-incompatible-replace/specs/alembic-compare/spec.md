## ADDED Requirements

### Requirement: Recreated objects become a drop and a create

`_order_ops` SHALL take the set of recreated identities. A `REPLACE` of a view or function in the set SHALL become a
`DropViewOp` or `DropFunctionOp` with `recreate=True` in the drop group, and a `CreateViewOp` or `CreateFunctionOp` with
`recreate=True` in the create group. A `REPLACE` of any other object SHALL stay a replace operation.

#### Scenario: View column removed

- **WHEN** the view `v AS SELECT a, b FROM t` exists and `pg_views` declares `v AS SELECT a FROM t`
- **THEN** `upgrade()` holds `DROP VIEW` for `v` before the create of the new definition
- **AND** `downgrade()` drops the new view before it creates the old one
- **AND** a second autogenerate after the upgrade produces no operations

#### Scenario: Compatible changes

- **WHEN** a declared view only adds a column at the end, or a declared function only changes its body
- **THEN** the migration holds one `CREATE OR REPLACE` statement and no `DROP`

### Requirement: Grants on a recreated view

When `pg_grants` is managed, the comparator SHALL ignore the current grants of a recreated view. The declared grants on
it SHALL come out as `GRANT` operations after the `CREATE VIEW`. No `REVOKE` SHALL come out for it.

#### Scenario: Declared grant kept

- **WHEN** a role holds `SELECT` on view `v`, `pg_grants` declares the same grant, and the change recreates `v`
- **THEN** `upgrade()` holds `GRANT SELECT` on `v` after the create
- **AND** the role holds the privilege after the upgrade
