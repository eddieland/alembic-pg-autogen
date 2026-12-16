## 1. Canonicalization

- [x] 1.1 Execute each function and view statement in its own nested savepoint in `canonicalize()`
- [x] 1.2 On `42P13` (function) or `42P16` (view), drop the object with `CASCADE`, execute the statement again, and
  execute the earlier statements again
- [x] 1.3 Raise the original error when the drop fails, and every other error unchanged
- [x] 1.4 Add `canonicalize_with_recreated()`. It compares object OIDs before and after the drops.

## 2. Compare, operations, and render

- [x] 2.1 Add the `recreate` keyword to `CreateViewOp`, `DropViewOp`, `CreateFunctionOp`, and `DropFunctionOp`
- [x] 2.2 Split a recreated `REPLACE` into a drop and a create in `_order_ops`
- [x] 2.3 Render a comment above the drop of a recreated object
- [x] 2.4 Make the current grants of a recreated view implicit revokes in `_compare_grants`
- [x] 2.5 Drop and create the triggers on a recreated view

## 3. Tests and documentation

- [x] 3.1 Integration tests for a removed, renamed, and retyped view column, and for a new function return type and
  parameter name
- [x] 3.2 Tests that a trailing view column and a function body change still render one `CREATE OR REPLACE`
- [x] 3.3 Test that another error still raises, and that the database does not change during autogenerate
- [x] 3.4 Test that a declared grant on a recreated view comes after the create, and that the downgrade restores it
- [x] 3.6 Test that a trigger on a recreated view exists after the upgrade and after the downgrade
- [x] 3.5 README and `docs/quickstart.rst` section, and a CHANGELOG entry
