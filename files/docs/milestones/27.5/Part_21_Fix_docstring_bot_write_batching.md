# Fix docstring bot write batching

## Summary

Resolves [#1500](https://github.com/ikostan/SkyLockAssault/issues/1500).

- Fail a write run when all remaining candidates need manual fixes.
- Exclude files with unsafe legacy Doxygen tags before selecting the write batch.
- Report style and Doxygen warnings at their original source lines.
- Keep a moved body docstring on its own line when it ended the file without
  a newline.
- Cover blocked-only runs, duplicate tags and batch limits with regression tests.
- Keep the pacing rule: one pause between batch files. A skipped Doxygen file no
  longer adds a pause, so `test_write_continues_after_unsafe_legacy_file` expects
  one pause for its two Gemini calls, not two.

Audit and check behavior, batch limits and the workflow name remain unchanged.
These changes affect the Python documentation bot, not the game or web build.
