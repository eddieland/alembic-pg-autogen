## ADDED Requirements

### Requirement: Recreated objects become a drop and a create

`_order_ops` SHALL take the set of recreated identities. A `REPLACE` of a view or function in the set SHALL become two
operations. The drop group SHALL hold a `DropViewOp` or `DropFunctionOp` with `recreate=True`. The create group SHALL
hold a `CreateViewOp` or `CreateFunctionOp` with `recreate=True`. A `REPLACE` of any other object SHALL stay a replace
operation.

#### Scenario: View column removed

- **WHEN** the view `v AS SELECT a, b FROM t` exists and `pg_views` declares `v AS SELECT a FROM t`
- **THEN** `upgrade()` holds `DROP VIEW` for `v` before the create of the new definition
- **AND** `downgrade()` drops the new view before it creates the old one
- **AND** a second autogenerate after the upgrade produces no operations

#### Scenario: Compatible changes

- **WHEN** a declared view only adds a column at the end, or a declared function only changes its body
- **THEN** the migration holds one `CREATE OR REPLACE` statement and no `DROP`

### Requirement: Grants on a recreated view

When `pg_grants` is managed, the current grants of a recreated view SHALL become implicit `RevokePrivilegesOp`
operations. The comparator SHALL emit the declared grants on the view as `GRANT` operations after the `CREATE VIEW`. The
upgrade SHALL execute no `REVOKE` for the view.

#### Scenario: Declared grant kept

- **WHEN** a role holds `SELECT` on view `v`, `pg_grants` declares the same grant, and the change recreates `v`
- **THEN** `upgrade()` holds `GRANT SELECT` on `v` after the create
- **AND** the role holds the privilege after the upgrade
- **AND** the role holds the privilege on the old view after the downgrade

### Requirement: Triggers on a recreated view

The comparator SHALL drop each current trigger on a recreated view before the `DROP VIEW`. It SHALL create each declared
trigger on the view after the `CREATE VIEW`. These operations SHALL replace the trigger operations of the diff for the
view.

#### Scenario: Unchanged trigger kept

- **WHEN** an `INSTEAD OF` trigger exists on view `v`, `pg_triggers` declares the same trigger, and the change recreates
  `v`
- **THEN** `upgrade()` holds `DROP TRIGGER` before `DROP VIEW` and `CREATE TRIGGER` after the create
- **AND** the trigger exists after the upgrade and after the downgrade
