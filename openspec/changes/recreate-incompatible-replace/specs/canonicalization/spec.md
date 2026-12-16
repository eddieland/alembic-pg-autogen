## ADDED Requirements

### Requirement: Drop and execute again when CREATE OR REPLACE cannot apply

`canonicalize` SHALL execute each function statement and each view statement in its own nested savepoint. A function
statement can fail with SQLSTATE `42P13`, and a view statement can fail with SQLSTATE `42P16`. Then `canonicalize` SHALL
drop the existing object with `CASCADE` and execute the statement again. It SHALL then execute the earlier statements of
the same object type again. Every other error SHALL raise unchanged.

#### Scenario: View column removed

- **WHEN** the view `v AS SELECT a, b FROM t` exists and `view_ddl` declares `v AS SELECT a FROM t`
- **THEN** `canonicalize` does not raise
- **AND** the returned view `v` has the column `a` only
- **AND** the database still holds the old view after the call

#### Scenario: Function return type changed

- **WHEN** the function `f() RETURNS integer` exists and `function_ddl` declares `f() RETURNS bigint`
- **THEN** `canonicalize` does not raise

#### Scenario: The drop fails

- **WHEN** the drop of the existing object fails
- **THEN** `canonicalize` raises the original error of the statement

#### Scenario: Other errors

- **WHEN** a view statement fails with another SQLSTATE, for example an undefined column
- **THEN** `canonicalize` raises that error

### Requirement: Report the recreated objects

The module SHALL provide `canonicalize_details()`. It SHALL take the arguments of `canonicalize` and return a
`CanonicalDetails`. Its `state` field SHALL hold the `CanonicalState`. Its `recreated` field SHALL hold a set of
identities. The set SHALL hold each existing view and function that the drop or its cascade created again. A view
identity is `(schema, name)`. A function identity is `(schema, name, identity_args)`. `CanonicalState` SHALL keep three
fields.

#### Scenario: Only recreated objects

- **WHEN** the declared statements change view `v` with a removed column, add a column at the end of view `w`, and
  change the return type of function `f()`
- **THEN** the set is `{(schema, "v"), (schema, "f", "")}`
