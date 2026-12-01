---
date: 2026-12-01
pr: 83
type: fixed
impact: low
title: The validation pack runs the monitoring tests
area: Validation
---
The validation pack of each release now runs and lists the application tests of environmental and utility monitoring under requirement OQ-018; the pack of the commit that added monitoring listed only its browser journey.

## Technical notes

- `monitoring/tests` is added to `testpaths` in `pyproject.toml`. The traceability check (`scripts/validation_pack.py`, run by `tests/test_validation_pack.py`) now refuses a test directory or a traced entry that pytest does not collect.
