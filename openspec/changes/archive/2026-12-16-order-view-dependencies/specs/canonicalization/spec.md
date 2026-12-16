## ADDED Requirements

### Requirement: Declaration order of views does not matter

`canonicalize` SHALL execute the view statements in passes. A view statement that fails with SQLSTATE `42P01` SHALL wait
for the next pass. When a pass applies no statement, `canonicalize` SHALL raise the error of the first statement that
still fails. Every other error SHALL raise on the first pass.

#### Scenario: Dependent view declared first

- **WHEN** `view_ddl` declares `a_report AS SELECT x FROM z_base` before `z_base AS SELECT 1 AS x`
- **THEN** `canonicalize` does not raise

#### Scenario: Cascade drops a chain declared dependent view first

- **WHEN** views `a_top`, `b_mid`, and `c_low` form a chain, `view_ddl` declares them in that order, and `c_low` needs a
  drop
- **THEN** the drop of `c_low` with `CASCADE` removes `b_mid` and `a_top`
- **AND** `canonicalize` executes `b_mid` again before `a_top`, and does not raise

#### Scenario: Statement fails after the drop

- **WHEN** a view statement needs a drop, and the cascade removes a view that the new definition selects from
- **THEN** the nested savepoint rolls back, and the statement waits for the next pass

#### Scenario: Relation that no statement creates

- **WHEN** a view statement selects from a relation that no statement creates
- **THEN** `canonicalize` raises the PostgreSQL error of that statement

### Requirement: Report the desired view dependencies

`canonicalize_details()` SHALL return a `CanonicalDetails` with a `view_dependencies` field. The field SHALL hold the
edges that `inspect_view_dependencies` reads in the savepoint after the view statements run.

#### Scenario: Edges inside the savepoint

- **WHEN** `view_ddl` declares `a_report AS SELECT x FROM z_base` and `z_base AS SELECT 1 AS x`
- **THEN** `view_dependencies` holds `((schema, "a_report"), (schema, "z_base"))`
