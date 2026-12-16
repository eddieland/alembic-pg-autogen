## 1. Canonicalization

- [x] 1.1 Execute view statements in passes, and retry a statement that fails with `42P01`
- [x] 1.2 Raise the first remaining error when a pass applies no statement
- [x] 1.3 Read the view edges in the savepoint and return them on `CanonicalDetails`

## 2. Inspect and compare

- [x] 2.1 Add `inspect_view_dependencies()` and export it
- [x] 2.2 Sort the view create group and the view drop group in `_order_ops`
- [x] 2.3 Put a replace that removes a reference to a dropped view before the view drops
- [x] 2.4 Run the drop, the statement, and the replay in one nested savepoint, and replay in passes

## 3. Tests and documentation

- [x] 3.1 Integration tests for create order, drop order, a chain, recreated views, and errors
- [x] 3.4 Integration tests for a recreated chain declared in reverse, and for a replace before a drop
- [x] 3.2 Integration tests for `inspect_view_dependencies()`
- [x] 3.3 README, quickstart, and CHANGELOG
