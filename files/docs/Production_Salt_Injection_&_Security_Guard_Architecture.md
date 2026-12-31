# CI/CD Production Salt Injection & Security Guard Architecture

This document defines the architectural design, code contracts, and
verification gates governing the production encryption salt injection
pipeline. This system ensures that production builds are securely
provisioned with a cryptographic salt while explicitly preventing
silent, weak-key fallbacks or build-time code corruption.

---

## 1. Architectural Overview

The game utilizes a deterministic SHA-256 key derivation architecture
for local configuration encryption, combining unique hardware
identifiers with a project-specific salt. To preserve open-source
integrity, the true production salt is completely decoupled from the
source control repository and injected exclusively during the
automated release pipeline hosted on GitHub Actions.

To ensure the system fails safe, the codebase contains a runtime
**Security Guard**. If a production build executes without a
successfully provisioned secret, the engine triggers an immediate,
explicit crash, so that players never get a build that uses the public
placeholder as its salt. The guard does not make saved data secret. See
[What the Salt Protects, and What It Doesn't](#7-what-the-salt-protects-and-what-it-doesnt).

---

## 2. The Shared Code Contract

The integration between the automation layer (`inject_salt.sh`) and
the engine singleton (`globals.gd`) is established via a strict
structural text contract. Two explicit code patterns serve as the
single source of truth:

<!-- markdownlint-disable line-length table-column-style -->
| Pattern Type        | Exact GDScript Code Literal                | Pipeline Role                                             |
|:--------------------|:-------------------------------------------|:----------------------------------------------------------|
| **Variable Target** | `var salt: String = "CI_INJECT_SALT_HERE"` | The token targeted for cryptographic secret substitution. |
| **Guard Target**    | `if salt == "CI_INJECT_SALT_HERE":`        | The logical gate scanned to verify structural integrity.  |
<!-- markdownlint-enable line-length table-column-style -->

Both literals must remain perfectly identical in both the application
source code and the automation scripts. Modifying or splitting these
strings in either environment will cause an intentional build-stage
failure.

---

## 3. The Injection Pipeline Workflow

The script `inject_salt.sh` processes the engine singleton using a
precise, non-greedy stream editing sequence:

1. **Environment Secret Extraction:** The deploy's `build` job reads the raw
   `PRODUCTION_SALT` secret from the GitHub Environment it runs in:
   `build-production` for `main`, `build-staging` for staging. The `push`
   job never gets the salt. There is no repository-level copy. See
   [Deployment secrets](Development_Guide.md#deployment-secrets).
2. **Newline & CR Stripping:** All carriage returns and newlines are
   stripped (`tr -d '\r\n'`) to ensure whitespace formatting
   variations do not truncate or corrupt the string literal parsing
   downstream.
3. **Godot Parser Escaping:** Special characters like backslashes
   (`\`) and double quotes (`"`) are escaped to match Godot's
   internal string syntax requirements.
4. **Sed Delimiter Escaping:** Delimiters like pipes (`|`),
   ampersands (`&`), and regex-specific tokens are escaped to
   safeguard the `sed` substitution execution.
5. **Targeted Substitution:** The `sed` operation explicitly bounds
   the pattern matching to the variable assignment statement
   (`TARGET_VAR_PATTERN`), functioning as a surgical replacement
   rather than a blind, global search-and-replace sweep.

---

## 4. Automated Verification Gates

To ensure no corrupted code is ever compiled or shipped to production,
the injection script executes three hard validation checkpoints
immediately following the substitution step. If any check fails, the
pipeline exits with a non-zero status (`exit 1`) and aborts the
deployment:

* **The Empty Input Gate:** Validates that the sanitized secret payload
  is not empty. If an environment configuration failure occurs and the
  secret evaluates to blank, the pipeline triggers a hard stop.
* **The Substitution Verification Gate:** Executes a fast `grep` check
  on the file for the original `TARGET_VAR_PATTERN`. If the literal
  pattern is still present, the pipeline declares an injection failure
  and terminates.
* **The Guard Integrity Gate:** Executes a fast `grep` check on the
  file for the original `TARGET_GUARD_PATTERN`. If this exact
  conditional block cannot be found, it indicates that the structural
  logic was accidentally corrupted or globally overwritten during the
  injection. The pipeline throws a fatal error and halts the build.

---

## 5. Automated Regression Protection

To permanently eliminate configuration regression or accidental deletion
of these safety mechanisms, the infrastructure test suite
(`test_salt_injection.py`) strictly enforces both positive and negative
validation paths via automated testing:

* **Value Rigidity Testing:** Validates that complex passwords
  containing multi-line content, special regex tokens, backreferences,
  path slashes, and Unicode characters are safely handled without
  breaking the script execution or polluting the workspace with temporary
  file artifacts.
* **Target Isolation Testing:** Mocks files containing multiple
  placeholder strings across dictionaries and conditionals to verify
  that the injection logic targets *only* the variable assignment while
  leaving downstream references unaffected.
* **Missing Guard Failure Testing (Negative Path):** Simulates an
  invalid source code file where a developer has omitted the safety
  check block. Asserts that `inject_salt.sh` successfully catches the
  omission, throws a fatal error, and flags a non-zero exit status.
* **Malformed Guard Failure Testing (Negative Path):** Simulates a file
  where the safety check contains a typo or structural deviation. Asserts
  that the script actively blocks the compilation process, enforcing code
  discipline prior to any external deployment.

---

## 6. Salt Rotation Rule

**Do not rotate `PRODUCTION_SALT` without a migration path.**

The save key is `sha256(device_id + salt)`. On web builds `device_id` is
the fixed string `"web_fallback"`, so every web player's
`user://settings.cfg` is encrypted with the same key, and that key
depends only on the salt.

If the salt changes, the next build can't decrypt any existing save.
`Globals.safe_load_config()` gets `ERR_FILE_CORRUPT`, moves the file to
`settings.cfg.corrupt` and loads defaults
([#1144](https://github.com/ikostan/SkyLockAssault/issues/1144)). For
every web player, at once:

* Gameplay settings, key bindings and audio volumes reset to defaults.
* The main menu shows "Settings could not be read and were reset." once.
* The old file stays as `settings.cfg.corrupt`, but the game never reads
  it again.

Desktop saves react the same way to a salt change, and also to a change
in `OS.get_unique_id()` on that machine.

A rotation needs a migration first, for example:

1. Keep the previous salt in the build next to the new one.
2. When decryption with the new key fails, try the previous key.
3. If that works, re-save the file with the new key.
4. Remove the previous salt only after enough players have loaded the
   game once.

Neither the migration nor restoring settings from a `.corrupt` file is
implemented yet. The "Inject Production Salt into GDScript" step in
`deploy_to_itch.yml` links to this section.

The production salt was replaced once, on 2026-12-29
([#1231](https://github.com/ikostan/SkyLockAssault/issues/1231)), when it
moved to the `itch-production` Environment (it now lives in
`build-production`). The game had not been released yet, so no migration was
done, and settings saved with the old salt reset once. The rule above applies
from now on. Keep a copy of the value outside GitHub, because GitHub never
shows a secret again.

---

## 7. What the Salt Protects, and What It Doesn't

The salt keeps honest mistakes and casual edits out. It does not keep
anything secret from a player.

**It protects:**

* **The repository:** the production value is never committed.
* **The encrypted file:** `settings.cfg` can't be read or changed in a
  text editor. A file that fails decryption is moved to
  `settings.cfg.corrupt`. After other load errors, such as a parse error,
  the file stays where it is.
* **Releases:** the Security Guard crashes a production build whose salt
  is still the placeholder. It doesn't crash on an empty salt:
  `inject_salt.sh` rejects that at build time. A build made without the
  script, with an empty salt, saves settings in plain text.

**It doesn't protect:**

* **The salt itself:** it ships inside every player's `.pck`. The presets
  use `encrypt_pck=false`, and `script_export_mode=2` only compresses
  scripts, so a decompiler recovers it.
* **Web saves:** every web player's `settings.cfg` uses the same key
  (see section 6). Anyone with the salt can decrypt, change and
  re-encrypt it.
* **Against a plaintext file:** `Globals.safe_load_config()` still loads
  an unencrypted `settings.cfg` as a legacy save and encrypts it again.
  A player who replaces the file with plain text needs no salt at all.

**Rule:** never store credentials, tokens or personal data in
`settings.cfg`, or in anything else encrypted with
`save_encryption_pass`. Login and API features must not rely on this
encryption.

This is acceptable today because `settings.cfg` holds only game
preferences, such as gameplay settings, key bindings and audio volumes.
