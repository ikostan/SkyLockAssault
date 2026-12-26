# Fix docstring bot write batching

## Summary

Resolves [#1500](https://github.com/ikostan/SkyLockAssault/issues/1500).

- Fail a write run when all remaining candidates need manual fixes.
- Exclude files with unsafe legacy Doxygen tags before selecting the write batch.
- Report style and Doxygen warnings at their original source lines.
- Cover blocked-only runs, duplicate tags and batch limits with regression tests.

Audit and check behavior, batch limits and the workflow name remain unchanged.
These changes affect the Python documentation bot, not the game or web build.
