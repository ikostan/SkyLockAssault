# Pin test add-ons and require the Godot checksum

- **Milestone:** 27.6: CI/CD security hardening
- **Related issue:** [#1361](https://github.com/ikostan/SkyLockAssault/issues/1361)
- **PR:** [#1496](https://github.com/ikostan/SkyLockAssault/pull/1496)

## Changes

- Fetch GUT 9.7.1 and gdUnit4 6.2.0 by their verified commit SHAs instead of
  mutable tag archives, and check the checked-out commit before installing.
- Require the Godot SHA-256 input and reject checksum mismatches in both
  test workflows.
- Add CI regression tests for pinning, commit verification and checksum
  enforcement. The existing gdUnit4 warning patch and test suites remain.
