# Development Guide for Sky Lock Assault

This guide provides practical tips and examples for developing
"Sky Lock Assault," a top-down airplane shooter built in Godot v4.5.
It's aimed at beginners learning game dev, focusing on the project's
current features (e.g., menu, movement) and future expansions
(e.g., Milestone 5: fuel/weapons). Expand as needed—contributions welcome!

## 1. Project Overview

- **Engine**: Godot v4.4 (64-bit Windows compatible).
- **Tools**: Docker Desktop v4.45 for local web testing (<http://localhost:9090>),
  GitHub Desktop v3.5 for version control, GDUnit4 v5.1.1 for unit tests.
- **Goal**: Web browser game deployed to itch.io via GitHub Actions.
- **Key Files**:
  - `project.godot`: Entry point.
  - `scenes/main_menu.tscn`: Menu scene with buttons.
  - `scripts/main_menu.gd`: Handles signals, quit logic.
  - `scripts/player.gd`: Top-down movement.
  - `scripts/Globals.gd`: Global vars (e.g., logging).
  - `.github/workflows/`: CI/CD for deploy, tests.

Run locally: Open in Godot editor, F5 for play. For web: Export to HTML5,
use Docker infra/compose.yaml.

## 2. Setup and Environment

1. Clone: `git clone https://github.com/ikostan/SkyLockAssault` via
   GitHub Desktop.
2. Import: Open project.godot in Godot editor.
3. Addons: Install GDUnit4 v5.1.1 from AssetLib for testing
   (e.g., player movement tests).
4. Docker: In infra/, run `docker compose up -d` for web preview.
5. Project Settings: Input > Actions for movement (e.g., "move_up" = W);
   Display > Window > Mode = Windowed.

Best Practice: Use branches for features (e.g., git checkout -b feature/fuel).

## 3. Core Mechanics

### Environment and Parallax Background (ParallaxManager)
<!-- markdownlint-disable line-length -->

The parallax background utilizes a strict **Observer Pattern** combined with **Dependency Injection** to ensure it remains completely decoupled from the `Player` node. The `main_scene.gd` script acts as the pure composition root.

**Architecture and Data Flow:**

1. **Data Ownership:** The `Player` node owns the runtime instances of `SpeedResource` and `FuelResource`. The `Globals` autoload manages the `GameSettingsResource`.
2. **Dependency Injection:** During `_ready()`, `main_scene.gd` extracts these authoritative resources and injects them into the `ParallaxManager` via its `setup()` method.
3. **Observation:** The `ParallaxManager` connects to the signals emitted by these resources. It dynamically updates its internal scroll multipliers, halts scrolling during a flameout (0 fuel), and scales speed based on the global difficulty setting, all without polling or relying on legacy physics signals.

**Wiring Example (`main_scene.gd`):**

```gdscript
@onready var player: Node2D = $Player
@onready var background: ParallaxManager = $Background

func _ready() -> void:
    var settings_res: GameSettingsResource = Globals.settings if is_instance_valid(Globals) else null
    
    # Inject resources into the newly refactored ParallaxManager
    if background.has_method("setup"):
        background.setup(player.speed_resource, player.fuel_resource, settings_res)
        background.auto_calculate_wrap_period()
```

### Top-Down Movement (player.gd)

Use CharacterBody2D for physics. Example code:

```gdscript
extends CharacterBody2D

@export var speed: float = 300.0

func _physics_process(delta: float) -> void:
    var direction: Vector2 = Input.get_vector("move_left", "move_right", "move_up", "move_down")
    velocity = direction * speed
    move_and_slide()
```

- Tip: Add boundaries with clamp() to prevent off-screen movement.
- Test: Run scene, use arrows/WASD.

### Menu System (main_menu.gd)

Use Control node for UI. Connect buttons with signals:

```gdscript
@onready var start_button: Button = $VBoxContainer/StartButton

func _ready() -> void:
    start_button.pressed.connect(_on_start_pressed)

func _on_start_pressed() -> void:
    get_tree().change_scene_to_file("res://scenes/game_level.tscn")
```

- Web Quit: Use JavaScriptBridge for browser close:

```gdscript
if OS.get_name() == "Web":
    JavaScriptBridge.eval("window.close()")
else:
    get_tree().quit()
```

- Tip: Use Tween for fades (e.g., modulate.a from 0 to 1).

### Adding a New Game Setting

To introduce a new global setting (e.g., `difficulty`), follow this pattern:

1. **Define the Property**: Add the variable to
   `res://scripts/resources/game_settings_resource.gd` with an `@export`
   annotation so it can be edited in the Godot inspector. Update the custom
   `_to_string` method. This resource holds the active state and emits a
   `setting_changed` signal upon modification.
2. **Persist the Value**: Persistence is exclusively managed by `globals.gd`.
   Update `_save_settings()` and `_load_settings()` in `globals.gd`
   to ensure the new property from `game_settings_resource.gd` is read from
   and written to `user://settings.cfg` using `ConfigFile`.

| Step               | File                                                | Action                                                                                          |
|:-------------------|:----------------------------------------------------|:------------------------------------------------------------------------------------------------|
| 1. Definition      | `res://scripts/resources/game_settings_resource.gd` | Add `@export var property_name: Type = DefaultValue` and update `_to_string()`                  |
| 2. Persistence     | `globals.gd`                                        | Add to ConfigFile `.set_value()` in `_save_settings()` and `.get_value()` in `_load_settings()` |
| 3. Observer Signal | `globals.gd`                                        | Add the variable name to `_on_setting_changed` to filter log spam or prevent excessive disk I/O |
| 4. UI Binding      | `res://scenes/options_menu.tscn`                    | Create slider/toggle and connect signals to update `Globals.settings.property_name`             |

#### The technical documentation for the "Working with Game Settings" section

This documentation explicitly defines the signal signature and the specific
files responsible for the **Observer Pattern** architecture.

To modify or observe game settings, interact with the `GameSettingsResource`.
The system uses a decoupled architecture where the UI only modifies data,
and a centralized observer handles persistence and logging.

#### 1. Signal Signature: `setting_changed`

When connecting a UI element or a new system to the settings resource,
use the following signature:

- **Signal Name**: `setting_changed`
- **Parameters**:
  - `setting_name`: **String** (The name of the property that changed, e.g., "difficulty")
  - `new_value`: **Variant** (The newly assigned, clamped value)

#### 2. Core Files Reference
<!-- markdownlint-disable MD033 -->
| Component                           | File Path                                           | Responsibility                                                                             |
|-------------------------------------|-----------------------------------------------------|--------------------------------------------------------------------------------------------|
| **Data Source (Subject)**           | `res://scripts/resources/game_settings_resource.gd` | Defines properties (difficulty, log level), performs clamping, and emits signals.          |
| <del>**Logic Observer**             | <del>`res://scripts/globals.gd`</del>               | <del>Connects to the resource to trigger centralized logging and `_save_settings()`.</del> |
| **UI Observer (Gameplay)**          | `res://scripts/ui/menus/gameplay_settings.gd`       | Syncs sliders and labels with the resource state using `set_value_no_signal`.              |
| **UI Observer (Advanced)**          | `res://scripts/ui/menus/advanced_settings.gd`       | Syncs log level dropdowns and handles web-specific JavaScript callbacks.                   |
| <del>**Persistence Settings**</del> | <del>`res://scripts/settings.gd`</del>              | <del>Manages low-level `InputMap` serialization and legacy migration logic.</del>          |
<!-- markdownlint-enable MD033 -->

#### 3. Connection Example for UI

To prevent infinite recursion, UI handlers should always check for equality or use `no_signal` methods when responding to the resource:

```gdscript
# Example from gameplay_settings.gd
func _ready() -> void:
    Globals.settings.setting_changed.connect(_on_external_setting_changed)

func _on_external_setting_changed(setting_name: String, new_value: Variant) -> void:
    if setting_name == "difficulty":
        difficulty_slider.set_value_no_signal(float(new_value))

```
<!-- markdownlint-enable line-length -->

### Global Utilities (Globals.gd)

Autoload for shared logic (e.g., logging):

```gdscript
extends Node

enum LogLevel { DEBUG, INFO, WARNING, ERROR }

func log_message(message: String, level: LogLevel = LogLevel.INFO) -> void:
    print("[%s] %s" % [LogLevel.keys()[level], message])
```

- Tip: Use for debug in _ready() functions.

## 4. Testing

- **Unit Tests**: GDUnit4 v5.1.1—write in `tests/`
  (e.g., test_player.gd for movement asserts).
- **Functional Tests**: browser_test.py with Playwright—tests web export
  (canvas load, title).
- CI/CD: Actions run on push/PR; check summaries in logs/artifacts.

Best Practice: Test web exports locally with Docker before pushing.

## 5. Deployment

- Export: Project > Export > Web preset to export/web.
- CI: `deploy_to_itch.yml` deploys to itch.io in two jobs. `build` injects
  `PRODUCTION_SALT`, exports the game and uploads it as the `web-export`
  artifact (kept for one day). `push` checks the artifact's SHA256 and sends
  it with Butler, using `ITCHIO_API_KEY`. `push` runs no repository code.
- Tip: Align paths (e.g., build/html5) across workflows.

### Deploying to staging

Merging to `main` publishes to the live game page. Staging lets you play a
branch before that, on the separate draft project
`sky-lock-assault-staging`.

#### When to use staging

| The PR changes                                                   | Staging? |
|:-----------------------------------------------------------------|:---------|
| Saves or settings                                                | Yes      |
| Export settings, the Godot version, web loading or deployment    | Yes      |
| Sound, controls, screen size or fullscreen                       | Yes      |
| New gameplay or visual effects                                   | Yes      |
| Only docs, tests or CI checks                                    | No       |

#### How to test a branch

1. Push the commits you want to test. If the branch was created before the
   latest deploy changes on `main`, update it from `main` first.
2. Dispatch the staging workflow from that branch. On GitHub, open
   **Actions**, then **Deploy to itch.io Staging**, choose **Run workflow**
   and pick the branch. Or run:

   ```bash
   gh workflow run deploy_staging.yml --ref <branch>
   ```

3. Approve twice: for `build-staging` before the build, then for
   `itch-staging` before the push. Approve only a branch whose code you
   trust, because the build runs that branch with the staging salt.
4. Open the staging page and then **Options**. The version must be
   `staging-` followed by the first 7 characters of the branch's last commit.
5. Play it. Check that the game loads, has sound, the controls work, and a
   changed setting is still there after a reload.

Staging does not update by itself: run it again after new commits. There is
one staging page, so each run replaces the previous build.

The built game is kept for one day. If you approve the push later than that,
choose **Re-run all jobs**, which builds it again.

Keep the staging project's HTML5 embed settings in sync with production,
including viewport size, SharedArrayBuffer support, fullscreen, mobile, and
scrollbar settings. In particular, SharedArrayBuffer support must match the
threaded Web export.

#### Checking a save or settings change

1. Deploy `main` to staging and change a setting.
2. Deploy your branch.
3. Reload the staging page. Open **Options** and check that the version is
   now your branch's.
4. Check that the setting survived.

### Deployment secrets

`ITCHIO_API_KEY` and `PRODUCTION_SALT` are Environment secrets, not
repository secrets. Don't add repository-level copies, because any workflow
on any branch of this repository could read them.

Each deploy uses two Environments, one per job, and each holds one secret:

<!-- markdownlint-disable line-length table-column-style -->
| Deploy     | `build` job: `PRODUCTION_SALT` | `push` job: `ITCHIO_API_KEY` |
|:-----------|:-------------------------------|:-----------------------------|
| Production | `build-production`             | `itch-production`            |
| Staging    | `build-staging`                | `itch-staging`               |
<!-- markdownlint-enable line-length table-column-style -->

Production and staging have their own values.

`build-production` and `itch-production` allow deployments from `main` only:
under Settings → Environments → the Environment, **Deployment branches and
tags** is set to **Selected branches and tags**, with `main` as the only rule.
They have no required reviewer. `build-staging` and `itch-staging` accept any
branch, so both have a required reviewer.

To replace an itch.io API key:

1. Generate a new key on the
   [itch.io API keys page](https://itch.io/user/settings/api-keys).
2. Put it in the Environment's `ITCHIO_API_KEY` secret.
3. Run a deploy to that Environment and check that it succeeds.
4. Revoke the old key on the same itch.io page.

Before changing `PRODUCTION_SALT`, read the
[Salt Rotation Rule](Production_Salt_Injection_&_Security_Guard_Architecture.md#6-salt-rotation-rule).

## 6. Best Practices and Tips

- **Godot Signals**: Prefer over polling for events (e.g., button presses).
- **Static Typing**: GDScript warnings are on in `project.godot` (#1271), with
  untyped declarations set to warn, so the editor flags untyped and unsafe code
  as you write it. Type all new code and any code you touch. Raising
  `untyped_declaration` back to error is a later decision, once the refactors
  have typed most of the code. The gdUnit4 CI job turns warnings off, because
  it runs Godot with `-d`, which reports a warning as a test error.
- **2D Nodes**: CharacterBody2D for physics, Area2D for collisions (e.g., bullets).
- **Web Optimizations**: Use JavaScriptBridge for browser-specific features;
  test in headless Chrome via Playwright.
- **Version Control**: Commit often; use issues for tasks
  (e.g., #82 for this guide).
- **Resources**: Official Godot docs (docs.godotengine.org);
  GDQuest tutorials for top-down shooters.

## 7. Future Expansions (Milestone 5+)

- Fuel: Timer in player.gd for depletion, ProgressBar UI.
- Weapons: Area2D bullets with _on_body_entered().
- Levels: Multiple tscn scenes, change_scene_to_file().
- Update this guide after implementations.

Contributions: See CONTRIBUTING.md. Report bugs in issues.
