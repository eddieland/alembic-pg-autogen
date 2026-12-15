## ADDED Requirements

### Requirement: Drop of a recreated object

A `DropViewOp` or `DropFunctionOp` with `recreate=True` SHALL render comment lines above the `DROP` statement. The
comment SHALL say that `CREATE OR REPLACE` cannot make the change, and that the drop removes the comment and the grants
on the object. The `DROP` statement SHALL have no `CASCADE`.

#### Scenario: View

- **WHEN** a `DropViewOp` for `public.v` with `recreate=True` renders
- **THEN** the output starts with `# CREATE OR REPLACE VIEW cannot make this change`
- **AND** its last line is `op.execute('DROP VIEW public.v')`
