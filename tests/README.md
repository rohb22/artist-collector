# Tests

- `unit/` — pure logic: title normalization, qualifier classification, canonical
  dedup, YouTube candidate scoring, path sanitization, state DB.
- `golden/` — the acceptance scenarios from `docs/SPEC.md` §7, expressed as
  fixture discographies (no network). Any change to filtering or scoring must keep
  these green.

Run everything with `pytest`. Add a golden test whenever a new rule or bug fix
changes which tracks end up in the canonical list.
