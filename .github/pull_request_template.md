<!-- markdownlint-disable MD041 -->
## Purpose

<!-- What this PR does and why, in 2-3 sentences. -->

## Related Issue

Closes #
<!-- Parent epic / milestone, if any. -->

## Key Changes

-

**Breaking changes**:
<!-- none, or what callers must migrate
(renamed signals, moved constants, save-format changes) -->

## Design Decisions

<!-- Choices made and alternatives rejected. Note anything deliberately
left out of scope, with the follow-up issue. -->

## Testing

- [ ] GUT:
- [ ] gdUnit4:
- [ ] Playwright (web build):
- [ ] Benchmark: no unexplained regression in the PR table
  <!-- explain any change -->
- [ ] Manual check:
  <!-- Godot version, OS, build (editor / desktop / itch.io web),
  what you played through -->
- [ ] Played on staging, or not needed
  <!-- See "When to use staging" in files/docs/Development_Guide.md -->
- [ ] Screenshots/GIFs attached (if UI-related)

## Reviewer's Guide

<!-- Where to start reading, which files carry the real change,
what's mechanical. -->

## Checklist

- [ ] Code follows the Godot style guide; script files use snake_case names
- [ ] gdlint passes; no errors in the Godot Output panel or browser console
- [ ] No test cases removed; coverage not reduced
- [ ] New files carry the PolyForm Noncommercial 1.0.0 header
- [ ] JS/web bridge code stays test-only and isn't added to the production
  build
- [ ] If export presets changed: the `Web` preset still has thread support on
- [ ] Milestone note added under `files/docs/milestones/<milestone>/`, or not
  needed: no change to game code (only docs, tests, CI or comments)

## Contributors

- **Human**:
- **AI & bots**:
  <!-- e.g., @claude (Opus 5.5) for X; Sourcery review; Dependabot -->
