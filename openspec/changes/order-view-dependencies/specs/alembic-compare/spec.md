## ADDED Requirements

### Requirement: Order view operations by their dependencies

The comparator SHALL sort the view create group (`CREATE`, `REPLACE`, and the create of a recreated view) over the
desired edges, referenced view first. It SHALL sort the view drop group over the current edges, dependent view first.
Views without a dependency between them SHALL keep the `(schema, name)` order. The position of the view groups relative
to functions and triggers SHALL not change.

#### Scenario: New views

- **WHEN** `pg_views` declares `a_report AS SELECT x FROM z_base` and `z_base AS SELECT 1 AS x` on an empty schema
- **THEN** `upgrade()` creates `z_base` before `a_report`
- **AND** `downgrade()` drops `a_report` before `z_base`

#### Scenario: Removed views

- **WHEN** both views exist and `pg_views` is empty
- **THEN** `upgrade()` drops `a_report` before `z_base`

#### Scenario: Independent views

- **WHEN** no view selects from another view
- **THEN** the view operations keep the `(schema, name)` order
