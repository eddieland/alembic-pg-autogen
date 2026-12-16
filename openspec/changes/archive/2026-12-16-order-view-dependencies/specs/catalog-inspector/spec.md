## ADDED Requirements

### Requirement: Read the dependencies between views

The module SHALL provide `inspect_view_dependencies(conn, schemas=None)`. It SHALL return `(dependent, referenced)`
pairs, each side a `(schema, name)` tuple. Both sides SHALL be regular views. The schema filter SHALL apply to the
dependent view. The pairs SHALL come in the order of dependent schema, dependent name, referenced schema, and referenced
name.

#### Scenario: View over a table

- **WHEN** a view selects from a table only
- **THEN** the result holds no pair for that view

#### Scenario: View over a view in another schema

- **WHEN** view `dep_b.over_view` selects from view `dep_a.over_table`
- **THEN** the result holds `(("dep_b", "over_view"), ("dep_a", "over_table"))`
