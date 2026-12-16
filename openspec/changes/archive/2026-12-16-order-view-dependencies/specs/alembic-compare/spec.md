## ADDED Requirements

### Requirement: Order view operations by their dependencies

The view create group holds `CREATE`, `REPLACE`, and the create of a recreated view. The comparator SHALL sort this
group over the desired edges, referenced view first. It SHALL sort the view drop group over the current edges, dependent
view first. Views without a dependency between them SHALL keep the `(schema, name)` order. The position of the view
groups relative to functions and triggers SHALL not change.

#### Scenario: New views

- **WHEN** `pg_views` declares `a_report AS SELECT x FROM z_base` and `z_base AS SELECT 1 AS x` on an empty schema
- **THEN** `upgrade()` creates `z_base` before `a_report`
- **AND** `downgrade()` drops `a_report` before `z_base`

#### Scenario: Removed views

- **WHEN** view `z_report` selects from view `a_base`, and `pg_views` is empty
- **THEN** `upgrade()` drops `z_report` before `a_base`

#### Scenario: Replace that removes a reference to a dropped view

- **WHEN** view `z_report` selects from view `a_base`, and `pg_views` declares only `z_report AS SELECT 2 AS x`
- **THEN** `upgrade()` replaces `z_report` before it drops `a_base`
- **AND** `downgrade()` creates `a_base` before it replaces `z_report`

#### Scenario: Independent views

- **WHEN** no view selects from another view
- **THEN** the view operations keep the `(schema, name)` order
