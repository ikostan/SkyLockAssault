## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## globals.gd
## Global autoload singleton. Currently owns:
## - Logging: log_message() and the LogLevel enum.
## - Gameplay settings: the shared GameSettingsResource and its encrypted persistence
##   (persisted_schema, _load_settings/_save_settings). Only schema keys are saved;
##   runtime state on the resource (fuel, speed, thresholds) is never written to disk.
## - Config file I/O shared by other autoloads: encryption key, safe_load_config(),
##   save_config(). An unreadable encrypted file is kept as <path>.corrupt, and the main menu
##   is told once through consume_settings_reset_notice() (#1144). Every save goes through
##   save_config(), which falls back to plaintext when the key is empty (#1145).
## - Menu overlay stack: hidden_menus, options_open, options_instance,
##   load_options(), load_key_mapping().
## - Scene transitions: load_scene_with_loading() and next_scene.
## - UI focus helper. (The current input device lives in Settings, #1101.)
##
## Autoload order contract (project.godot): Globals must stay the FIRST autoload.
## Settings and AudioManager call Globals.safe_load_config() from their _ready(),
## and every autoload uses Globals.log_message(). Current order:
## Globals -> Settings -> AudioConstants -> SfxManager -> AudioManager
## -> AudioWebBridge -> UiManager.

@tool
extends Node

enum LogLevel { DEBUG, INFO, WARNING, ERROR, NONE = 4 }

## ConfigFile section owned by Globals. The audio and input managers write their own
## sections to the same settings.cfg, so Globals must never touch anything outside this one.
const SETTINGS_SECTION: String = "Settings"

## Keys that older builds wrote to SETTINGS_SECTION and that nothing reads anymore.
## _save_settings() erases them, so old files are cleaned on the next save. Any other
## unknown key is kept. current_fuel: live fuel moved to FuelResource (#1143).
const RETIRED_SETTINGS_KEYS: Array[String] = ["current_fuel"]

## Suffix for the copy of an encrypted config file that could not be decrypted (#1144).
## safe_load_config() keeps one copy per path, so a later failure replaces it.
const CORRUPT_BACKUP_SUFFIX: String = ".corrupt"

# --- ISSUE #470: Table-driven settings serialization ---
## Persistence schema for GameSettingsResource properties.
##
## Each entry maps a resource property name to:
##   "key"   - On-disk key inside SETTINGS_SECTION. NEVER rename an existing key:
##             player saves in the wild depend on it.
##   "types" - Accepted Variant.Type values for the raw value read from disk.
##             Anything else is rejected and the current default is kept.
##   "cast"  - (Optional) Variant.Type the value is converted to after the type check,
##             e.g. an int written by an older build becoming a float.
##   "min"   - (Optional) Inclusive lower bound. Out-of-range values are rejected, not clamped.
##   "max"   - (Optional) Inclusive upper bound. Out-of-range values are rejected, not clamped.
##
## Adding a persisted setting is a one-entry change here. Dictionary insertion order is
## preserved, so it also defines load and save order.
## Declared as a mutable static var (snake_case per gdlint's class-variable-name rule) so
## tests can extend or replace the schema; production code must treat it as read-only.
static var persisted_schema: Dictionary = {
	"current_log_level":
	{
		"key": "log_level",
		"types": [TYPE_INT],
		"min": LogLevel.DEBUG,
		"max": LogLevel.NONE,
	},
	"difficulty":
	{
		"key": "difficulty",
		"types": [TYPE_FLOAT, TYPE_INT],
		"cast": TYPE_FLOAT,
	},
	"enable_debug_logging":
	{
		"key": "enable_debug_logging",
		"types": [TYPE_BOOL],
	},
	"max_fuel":
	{
		"key": "max_fuel",
		"types": [TYPE_FLOAT, TYPE_INT],
		"cast": TYPE_FLOAT,
	},
	"show_fps":
	{
		"key": "show_fps",
		"types": [TYPE_BOOL],
	},
}

## Mockable wrapper for the web checks (#1186). Declared before save_encryption_pass:
## member initializers run in order, and _get_encryption_key() reads it.
var os_wrapper: OSWrapper = OSWrapper.new()

# --- TASK #529: Encryption Key Management ---
## Centralized key for securing local configuration files.
## This ensures consistent encryption/decryption across different game systems.
## Define the variable by pulling from ProjectSettings.
## If the setting doesn't exist, it falls back to a non-secure string.
var save_encryption_pass: String = _get_encryption_key()

# Add the resource reference here
var settings: GameSettingsResource
# In globals.gd (add after @export vars)
var options_instance: CanvasLayer = null
# var hidden_menu: Node = null
var hidden_menus: Array[Node] = []
var options_open: bool = false
## Key Mapping scene for direct loading from warning dialogs.
# var key_mapping_scene: PackedScene = preload("res://scenes/key_mapping_menu.tscn")
## No longer read by any menu: audio_settings.gd used it as its Back fallback with an empty
## hidden_menus stack until it moved onto SettingsMenuBase (#1180). Some tests still blank
## it; it can be removed together with those lines.
var previous_scene: String = "res://scenes/main_menu.tscn"
# var options_scene: PackedScene = preload("res://scenes/options_menu.tscn")
var next_scene: String = ""  # Path to the next scene to load via loading screen.
## Mockable wrapper for JavaScriptBridge calls (web builds only).
var js_bridge_wrapper: JavaScriptBridgeWrapper = JavaScriptBridgeWrapper.new()
var _is_loading_settings: bool = false  # Guard flag
## Set when safe_load_config() moved an unreadable file aside and defaults were used.
## Read and cleared by consume_settings_reset_notice(). Never saved, so the notice shows once.
var _settings_reset_notice_pending: bool = false
## Test-only: makes ensure_encryption_key() return an empty key without regenerating it.
## Set and cleared only by set_test_empty_encryption_key().
var _force_empty_key_for_tests: bool = false


func _ready() -> void:
	# Keep processing inputs even when the game is paused!
	process_mode = Node.PROCESS_MODE_ALWAYS

	# Prevent editor execution from dirtying local config files and state
	if Engine.is_editor_hint():
		return

	# Load the resource here instead of preloading at the top
	settings = load("res://config_resources/default_settings.tres") as GameSettingsResource
	if settings == null:
		# Use push_error since Globals logging might not be ready
		push_error("CRITICAL: 'GameSettingsResource' failed to load at path.")
		# Fallback to in-memory defaults so Globals remains operational
		settings = GameSettingsResource.new()
		settings.current_log_level = LogLevel.WARNING

		# FIX: Manually inject the scenes into the fallback instance to avoid null UI errors
		settings.key_mapping_scene = load("res://scenes/key_mapping_menu.tscn")
		settings.options_scene = load("res://scenes/options_menu.tscn")

	if settings.enable_debug_logging:
		settings.current_log_level = LogLevel.DEBUG
	log_message("Log level set to: " + LogLevel.keys()[settings.current_log_level], LogLevel.DEBUG)
	_load_settings()  # Load persisted settings first

	# Connect to the resource signal to centralize side effects
	if is_instance_valid(settings):
		settings.setting_changed.connect(_on_setting_changed)

	# Signal Playwright that the engine is ready and initialize current log level state.
	# Web test builds only (web + "ci", #1192): players and the benchmark get no eval() here.
	if _is_test_build():
		js_bridge_wrapper.eval("window.godotInitialized = true")
		if is_instance_valid(settings):
			js_bridge_wrapper.eval(
				"window.currentLogLevel = " + JSON.stringify(settings.current_log_level)
			)
		if is_instance_valid(settings):
			js_bridge_wrapper.eval(
				"window.currentLogLevel = " + JSON.stringify(settings.current_log_level)
			)


## Reactive handler for the Observer Pattern connected to GameSettingsResource signals.
##
## Triggers centralized side effects whenever a persisted setting is mutated: DEBUG
## logging and encrypted disk persistence. Properties outside persisted_schema (runtime
## tuning such as max_speed or the fuel thresholds) are ignored, because _save_settings
## never writes them and each save is a full decrypt + encrypt + write of settings.cfg
## (issue #616). Live fuel is not on the settings resource at all: it lives on the
## player's FuelResource (#1143).
## On web builds, current_log_level is also mirrored to window.currentLogLevel for
## Playwright E2E tests.
## In web test builds (see _is_test_build()), current_log_level is also mirrored to
## window.currentLogLevel for Playwright E2E tests.
##
## :param setting_name: The string identifier of the modified setting property.
## :type setting_name: String
## :param new_value: The updated property value.
## :type new_value: Variant
## :rtype: void
func _on_setting_changed(setting_name: String, new_value: Variant) -> void:
	# Guard: Skip persistence, logging, and JS bridge calls during bulk settings loading
	# to prevent disk I/O lag, log spam, and redundant bridge updates during initialization.
	if _is_loading_settings:
		return

	# Web / E2E state synchronization: Expose current log level to window.currentLogLevel
	# (web test builds only, #1192)
	if setting_name == "current_log_level":
		if _is_test_build():
			js_bridge_wrapper.eval("window.currentLogLevel = " + JSON.stringify(new_value))

	# Runtime state is not persisted: no log, no disk I/O.
	if not persisted_schema.has(setting_name):
		return

	log_message("Setting '%s' updated to: %s" % [setting_name, str(new_value)], LogLevel.DEBUG)
	_save_settings()


## True only in a web test build: both the "web" and "ci" features (`Web_test`,
## `Web_thread_off`). The player build (`Web`) and `Web_benchmark` have no "ci", so they get
## no `window.godotInitialized` / `window.currentLogLevel` from GDScript and no eval() on a
## log-level change (#1192). The encryption key's device ID check stays on plain "web".
## :rtype: bool
func _is_test_build() -> bool:
	return os_wrapper.has_feature("web") and os_wrapper.has_feature("ci")


## Ensures keyboard or controller focus is set correctly within this menu.
##
## Checks whether the focus is already inside this menu's allowed controls. If not, defers
## grab_focus() on the candidate and logs the action; otherwise, logs the skip.
##
## [param candidate]: The control to receive focus if none of the allowed controls currently
## own it.
## [param allowed_controls]: An array of controls that are considered valid current focus
## owners.
## [param context]: Optional context string used for logging clarity.
func ensure_initial_focus(
	candidate: Control, allowed_controls: Array[Control] = [], context: String = ""
) -> void:
	if not is_instance_valid(candidate):
		log_message(
			"ensure_initial_focus: Candidate is null or freed - skipping.", LogLevel.WARNING
		)
		return

	var focus_owner: Control = get_tree().root.get_viewport().gui_get_focus_owner()

	var already_has_focus := false
	if is_instance_valid(focus_owner):
		for ctrl: Control in allowed_controls:
			if focus_owner == ctrl:
				already_has_focus = true
				break

	var ctx: String = " (" + context + ")" if not context.is_empty() else ""

	if not already_has_focus:
		candidate.call_deferred("grab_focus")
		log_message("Grabbed initial focus on " + candidate.name + ctx, LogLevel.DEBUG)
	else:
		log_message(
			"Focus already on a menu control" + ctx + " — skipping initial grab.", LogLevel.DEBUG
		)


## Pops hidden_menus down to the nearest live menu and returns it.
##
## A menu freed while it is still on the stack leaves a stale entry. Freed entries are
## discarded, so a live menu below them is still returned. Every caller that restores the
## previous menu uses this, so a stale entry never stops a Back or cleanup path (#1211).
##
## Only pops; showing the returned menu, focus and overlays stay with the caller.
##
## :returns: The nearest live menu, or null if the stack is empty or holds only freed
##   entries (they are all popped).
## :rtype: Node
func pop_hidden_menu() -> Node:
	while not hidden_menus.is_empty():
		# Pop into a Variant first: assigning a freed instance straight to a typed Node var
		# raises "Trying to assign invalid previously freed instance" and aborts the caller.
		var popped: Variant = hidden_menus.pop_back()
		if is_instance_valid(popped):
			return popped
		log_message("Discarding freed entry from hidden_menus.", LogLevel.DEBUG)
	return null


## Undoes a failed load's push onto hidden_menus and shows that menu again.
##
## Removes only the entry the load pushed, so a menu another screen left on the stack is
## never popped or shown by the rollback. Does nothing when the load pushed nothing (its
## menu_to_hide was null or freed) (#1211).
##
## :param pushed_menu: The menu the failed load pushed, or null if it pushed none.
## :type pushed_menu: Node
## :returns: True if the pushed menu was removed from the stack and shown again.
## :rtype: bool
func _roll_back_hidden_menu(pushed_menu: Node) -> bool:
	if pushed_menu == null:
		return false
	var index: int = hidden_menus.rfind(pushed_menu)
	if index == -1:
		return false
	hidden_menus.remove_at(index)
	if not is_instance_valid(pushed_menu):
		return false
	pushed_menu.visible = true
	return true


## Loads Key Mapping menu directly while keeping background video visible.
##
## Loads the Key Mapping menu, hides the specified menu node, and keeps the background video
## visible and processing when found at one of the expected relative paths.
##
## [param menu_to_hide]: The menu node to hide while the key mapping menu is displayed.
func load_key_mapping(menu_to_hide: Node) -> void:
	var pushed_menu: Node = null
	if is_instance_valid(menu_to_hide):
		hidden_menus.push_back(menu_to_hide)
		pushed_menu = menu_to_hide
		menu_to_hide.visible = false

		# Robust video lookup (works for both Panel and root Control)
		var video: VideoStreamPlayer = menu_to_hide.get_node_or_null("../VideoStreamPlayer")
		if not is_instance_valid(video):
			video = menu_to_hide.get_node_or_null("VideoStreamPlayer")
		if is_instance_valid(video):
			video.visible = true
			video.process_mode = Node.PROCESS_MODE_ALWAYS  # keep playing
	# FIX: We must call .instantiate() on the PackedScene inside settings
	if settings.key_mapping_scene == null:
		log_message("Error: Key mapping scene not configured.", LogLevel.ERROR)
		_roll_back_hidden_menu(pushed_menu)
		return
	var km_instance: CanvasLayer = settings.key_mapping_scene.instantiate()
	get_tree().root.add_child(km_instance)


## Loads persisted settings with backward compatibility for plaintext files.
##
## Iterates persisted_schema: for each entry, reads the on-disk key, checks the raw
## value's type, applies the optional cast, and rejects out-of-range values. Missing keys
## and rejected values leave the current default untouched.
##
## :param path: Config file path (default: Settings.CONFIG_PATH).
## :type path: String
## :rtype: void
func _load_settings(path: String = Settings.CONFIG_PATH) -> void:
	var load_data: Dictionary = safe_load_config(path)
	var config: ConfigFile = load_data["config"]
	var err: int = load_data["err"]
	var needs_migration: bool = load_data["is_legacy"]

	if needs_migration:
		log_message("Legacy plaintext settings found. Migration required.", LogLevel.INFO)

	if err == OK:
		# Guard covers the whole loop: setters emit setting_changed, and the observer must
		# not persist, log, or bridge to JS while we are bulk-applying values.
		_is_loading_settings = true

		for prop: String in persisted_schema:
			var spec: Dictionary = persisted_schema[prop]
			var disk_key: String = spec["key"]

			if not config.has_section_key(SETTINGS_SECTION, disk_key):
				continue  # Missing key: keep current default.

			if not (prop in settings):
				log_message(
					"Schema error: '%s' is not a GameSettingsResource property." % prop,
					LogLevel.ERROR
				)
				continue

			var value: Variant = config.get_value(SETTINGS_SECTION, disk_key)

			if not (typeof(value) in spec["types"]):
				log_message(
					(
						"Ignoring persisted '%s': unexpected type %s."
						% [disk_key, type_string(typeof(value))]
					),
					LogLevel.WARNING
				)
				continue

			if spec.has("cast"):
				value = type_convert(value, spec["cast"])

			var below_min: bool = spec.has("min") and value < spec["min"]
			var above_max: bool = spec.has("max") and value > spec["max"]
			if below_min or above_max:
				log_message(
					"Ignoring persisted '%s': value %s out of range." % [disk_key, str(value)],
					LogLevel.WARNING
				)
				continue

			settings.set(prop, value)

			# Fields without schema bounds rely on the resource setter to clamp. Keep that
			# behavior, but make it visible instead of silently accepting the disk value.
			var applied: Variant = settings.get(prop)
			if applied != value:
				log_message(
					(
						"Persisted '%s' value %s was clamped to %s."
						% [disk_key, str(value), str(applied)]
					),
					LogLevel.WARNING
				)

		_is_loading_settings = false
		log_message("Settings synchronization complete.", LogLevel.DEBUG)

		if needs_migration:
			log_message("Upgrading settings file to encrypted format...", LogLevel.INFO)
			_save_settings(path)

	elif err == ERR_FILE_NOT_FOUND:
		log_message("No configuration file found; using defaults.", LogLevel.DEBUG)
	else:
		log_message("Failed to load settings (Error %d)." % err, LogLevel.ERROR)


## Persists current settings to an encrypted config file.
##
## Re-reads the existing file first so sections owned by other managers (audio, input)
## survive, then writes every persisted_schema property into SETTINGS_SECTION and erases
## the RETIRED_SETTINGS_KEYS. Other unknown keys are kept. Writes through save_config(), so
## an empty key saves plaintext. Does not touch _is_loading_settings.
##
## :param path: Config file path (default: Settings.CONFIG_PATH).
## :type path: String
## :rtype: void
func _save_settings(path: String = Settings.CONFIG_PATH) -> void:
	var load_data: Dictionary = safe_load_config(path)
	var config: ConfigFile = load_data["config"]
	var err: int = load_data["err"]

	if err != OK and err != ERR_FILE_NOT_FOUND:
		log_message(
			(
				"CRITICAL: Could not load settings from "
				+ path
				+ ", aborting save to prevent data loss."
			),
			LogLevel.ERROR
		)
		return

	for prop: String in persisted_schema:
		# Guard: settings.get() on a missing property returns null, and
		# ConfigFile.set_value(..., null) ERASES the key instead of writing it.
		if not (prop in settings):
			log_message(
				"Schema error: '%s' is not a GameSettingsResource property." % prop, LogLevel.ERROR
			)
			continue
		config.set_value(SETTINGS_SECTION, persisted_schema[prop]["key"], settings.get(prop))

	for retired_key: String in RETIRED_SETTINGS_KEYS:
		if config.has_section_key(SETTINGS_SECTION, retired_key):
			config.erase_section_key(SETTINGS_SECTION, retired_key)

	err = save_config(config, path)
	if err != OK:
		log_message(
			(
				"🚨 CRITICAL ENCRYPTION FAILURE: Failed to save encrypted settings (Error: "
				+ str(err)
				+ ")"
			),
			LogLevel.ERROR
		)
	else:
		log_message("🔒 Encrypted settings persisted successfully.", LogLevel.DEBUG)


func _on_options_exited_unexpectedly() -> void:
	## Handles unexpected tree exit of options_instance.
	##
	## Resets flag if stuck open; cleans ref.
	##
	## Does nothing when the tracked options_instance is still in the tree: then the node that
	## exited is an older Options (freed at the end of the frame after its Back, while a new one
	## was opened in the same frame), and the new one's parent and state must stay (#1166 review).
	##
	## Also does nothing when options_open is already false: Options' own _teardown() runs from
	## _exit_tree() before tree_exited fires, has restored its menu and reset the state, so a pop
	## here would show a second menu (#1211 review).
	##
	## :rtype: void
	if is_instance_valid(options_instance) and options_instance.is_inside_tree():
		return
	if not options_open:
		return
	log_message("Options instance exited unexpectedly—resetting flag.", LogLevel.WARNING)

	var prev_menu: Node = pop_hidden_menu()
	if prev_menu != null:
		prev_menu.visible = true

	options_open = false
	options_instance = null


## Loads options menu and hides the caller menu if valid.
##
## Guards against re-entrancy by checking existing instance before loading the options scene
## and hiding the caller.
##
## [param menu_to_hide]: The menu node to hide, guarded against null or invalid instances.
func load_options(menu_to_hide: Node) -> void:
	## Loads options menu and hides the caller menu (if valid).
	##
	## Guards against re-entrancy by checking existing instance.
	##
	## :param menu_to_hide: The menu node to hide (guarded against null/invalid).
	## :type menu_to_hide: Node
	## :rtype: void
	if is_instance_valid(options_instance):
		log_message("Options menu already open—ignoring load request.", LogLevel.WARNING)
		return

	var pushed_menu: Node = null
	if menu_to_hide == null:
		log_message("load_options: Called with null menu_to_hide—skipping hide.", LogLevel.WARNING)
	elif not is_instance_valid(menu_to_hide):
		log_message(
			"load_options: Invalid/freed menu_to_hide (" + str(menu_to_hide) + ")—skipping hide.",
			LogLevel.WARNING
		)
	else:
		hidden_menus.push_back(menu_to_hide)
		pushed_menu = menu_to_hide
		menu_to_hide.visible = false
		log_message("Hiding menu: " + menu_to_hide.name, LogLevel.DEBUG)

	if settings.options_scene:
		## Set flag before adding child to block pause immediately.
		options_open = true  # Set early as before
		# FIX: Assign the instance to the global variable
		options_instance = settings.options_scene.instantiate()
		if options_instance == null:
			log_message("Failed to instantiate options scene—resetting flag.", LogLevel.ERROR)
			options_open = false  # Reset to avoid stuck state
			_roll_back_hidden_menu(pushed_menu)  # Restore if we bailed
			return

		# Optional: Connect to tree_exited for unexpected free (extra safety)
		options_instance.tree_exited.connect(_on_options_exited_unexpectedly)
		get_tree().root.add_child(options_instance)
	else:
		log_message("Error: Options scene not found!", LogLevel.ERROR)
		if _roll_back_hidden_menu(pushed_menu):
			log_message("Restored visibility of menu: " + pushed_menu.name, LogLevel.WARNING)


# Custom logging function with timestamp and level filtering.
# @param message: The string message to log.
# @param level: The log level (default INFO).
## Prints a formatted log message if it meets the configured log level threshold.
##
## Converts the given log level enum to a string, prepends a system timestamp, and prints the
## message if the level is greater than or equal to the current configured threshold in
## settings.
##
## [param message]: The string message to be logged.
## [param level]: The severity level of the log message.
func log_message(message: String, level: LogLevel = LogLevel.INFO) -> void:
	# FIX: Guard the log level check.
	# If settings is null, print everything.
	if is_instance_valid(settings) and level < settings.current_log_level:
		return  # Skip if below threshold

	var level_str: String = LogLevel.keys()[level]  # Converts enum to string: "INFO", etc.
	var timestamp: String = Time.get_datetime_string_from_system()
	print("[%s] [%s] %s" % [timestamp, level_str, message])


# Override to handle engine notifications, like window close requests.
# @param what: The notification ID (int constant from Godot).
func _notification(what: int) -> void:
	# Prevent the editor's close routine from executing game quit logic
	if Engine.is_editor_hint():
		return

	if what == NOTIFICATION_WM_CLOSE_REQUEST:
		# Cleanup logic here—runs just before quit.
		log_message("Window close requested—performing cleanup...", LogLevel.DEBUG)

		# Example: Save game state if you have a save system.
		# Replace with your actual save function, e.g., from a save_manager.gd.
		# NEW: Explicitly save all settings right before the game quits
		_save_settings()

		# After cleanup, let the quit proceed (optional on desktop; auto on web).
		get_tree().quit()


## Queues a scene change via the loading screen.
##
## Sets the next scene path and transitions to the loading screen scene. Handles empty paths
## gracefully.
##
## [param target_path]: The destination scene file path to load.
func load_scene_with_loading(target_path: String) -> void:
	# Queues a scene change via the loading screen.
	# Sets next_scene and transitions to loading_screen.tscn.
	# Handles empty paths gracefully.
	# Handles empty/invalid paths gracefully.

	if target_path == "":
		log_message("Cannot load empty scene path.", LogLevel.ERROR)
		return

	next_scene = target_path
	get_tree().change_scene_to_file("res://scenes/loading_screen.tscn")


# Static helpers for version (add after _ready())
## Returns the game version from project settings.
##
## Retrieves the version string from the application configuration settings, defaulting to
## "n/a" if not set.
## Returns The application configuration version string, or "n/a" if not set.
static func get_game_version() -> String:
	return ProjectSettings.get_setting("application/config/version", "n/a") as String


# For tests only—avoids direct writes in prod
## Sets the game version project setting for automated testing.
##
## Updates the application configuration version setting in ProjectSettings using the provided
## string value.
##
## [param value]: The application configuration version string to apply.
static func set_game_version_for_tests(value: String) -> void:
	ProjectSettings.set_setting("application/config/version", value)


## Ensures the encryption key is initialized and returns it.
## Centralizes the safety check so other scripts don't have to repeat it.
func ensure_encryption_key() -> String:
	if _force_empty_key_for_tests:
		return ""
	if save_encryption_pass.is_empty():
		save_encryption_pass = _get_encryption_key()
		if save_encryption_pass.is_empty():
			log_message(
				"🚨 KEY GENERATION FAILED: Generated encryption key is empty!", LogLevel.ERROR
			)
		else:
			log_message(
				"🔑 Encryption key successfully generated and cached in memory.", LogLevel.DEBUG
			)
	return save_encryption_pass


## Generates a unique, deterministic encryption key for local save files.
##
## This function combines the device's hardware ID (`OS.get_unique_id()`) with a
## project-specific salt retrieved from `ProjectSettings`, returning a SHA-256 hash.
##
## Security Guard:
## In production builds (when neither 'editor' nor 'debug' features are present),
## this function strictly validates that a secure salt was successfully injected
## during the CI/CD deployment.
## If the salt is missing or matches the weak development
## fallback, it forces an immediate engine crash.
## This prevents the game from silently
## encrypting data with a weak/empty key.
##
## :rtype: String (The SHA-256 hashed key)
## Generates a unique, deterministic encryption key for local save files.
func _get_encryption_key() -> String:
	# Safe placeholder.
	# This is an open source repo, so the REAL salt
	# is injected by GitHub Actions / CI pipeline during the build process.
	var salt: String = "CI_INJECT_SALT_HERE"

	# 1. FAILSAFE: If the salt is literally empty, always abort
	if salt.is_empty():
		log_message("🚨 ENCRYPTION ABORTED: Salt is empty.", LogLevel.WARNING)
		return ""

	# 2. SECURITY GUARD: Prevent silent weak-key fallback in production.
	# We use a custom "ci" feature flag instead of a blanket "web" check
	# to keep the production security guard fully active on itch.io.
	var is_automated_test: bool = OS.has_feature("ci")
	log_message(
		"⚙️ ENV CHECK (is_automated_test): " + str(is_automated_test), Globals.LogLevel.DEBUG
	)

	if not OS.has_feature("editor") and not OS.has_feature("debug") and not is_automated_test:
		# CI CONTRACT: The injection pipeline strictly verifies this exact literal string pattern.
		# Do not alter or split this line without updating the build scripts.
		if salt == "CI_INJECT_SALT_HERE":
			var error_msg: String = "CRITICAL SECURITY ERROR: Missing production salt."
			push_error(error_msg)
			OS.crash(error_msg)

	# FIX: Removed JavaScriptBridge.eval() from here.
	# Calling JS from a
	# class-level variable initialization silently crashes the WebAssembly module!
	var device_id: String = "web_fallback"
	if not os_wrapper.has_feature("web"):
		device_id = OS.get_unique_id()

	# Logging the key length immediately after generation gives you the cleanest
	# signal whether the real production salt was used.
	var final_key: String = (device_id + salt).sha256_text()
	# NEW: Log key length for easier debugging of injection issues
	log_message("Generated key length: %d" % final_key.length(), LogLevel.DEBUG)

	return final_key


## Determine if a config file is encrypted.
##
## Checks whether the specified file exists and whether its magic number matches the Godot
## encrypted file magic number 0x43454447 ("GDEC").
##
## [param path]: The path to the file to check.
## Returns true if the file is encrypted, false otherwise.
func is_file_encrypted(path: String) -> bool:
	if not FileAccess.file_exists(path):
		return false
	var f: FileAccess = FileAccess.open(path, FileAccess.READ)
	if not f:
		return false
	if f.get_length() < 4:
		f.close()
		return false
	var magic: int = f.get_32()
	f.close()
	# Godot Encrypted File Magic Number: 0x43454447 ("GDEC")
	return magic == 0x43454447


## Saves a config file with the current key, or as plaintext if the key is empty.
##
## The only place that writes config files, so every section of [code]settings.cfg[/code]
## follows one rule (#1145). An empty key is rare: [method _get_encryption_key] returns one
## only when the salt is empty. A plaintext file is read back by [method safe_load_config] as
## legacy and re-encrypted by the existing migration once a key is available. Logs only the
## plaintext case; callers keep their own success and error messages.
##
## [param config]: The ConfigFile to write.
## [param path]: Destination file path.
## Returns the error from [method ConfigFile.save_encrypted_pass] or [method ConfigFile.save].
func save_config(config: ConfigFile, path: String) -> int:
	var key: String = ensure_encryption_key()
	if not key.is_empty():
		return config.save_encrypted_pass(path, key)

	var err: int = config.save(path)
	if err == OK:
		log_message("⚠️ FAILSAFE ACTIVE: Saved in PLAINTEXT: " + path, LogLevel.WARNING)
	else:
		log_message(
			"🚨 CRITICAL FAILURE: Failed to save plaintext %s (Error: %d)" % [path, err],
			LogLevel.ERROR
		)
	return err


## Safely loads a config file, handling encrypted and legacy plaintext formats.
##
## Loads an encrypted file with the device key, or a plaintext file as a legacy fallback that
## needs migration. If an encrypted file fails with [code]ERR_FILE_CORRUPT[/code] or
## [code]ERR_INVALID_DATA[/code] (damaged, or written with another key), it is moved to
## [code]path + CORRUPT_BACKUP_SUFFIX[/code] by [method _preserve_unreadable_config] and
## reported as [code]ERR_FILE_NOT_FOUND[/code], so callers fall back to defaults. If that
## move fails, the file stays in place and the original error is returned. Other decryption
## errors and all plaintext load errors are returned unchanged and the file is kept.
##
## With an empty key, an encrypted file is not decrypted or moved: that doesn't mean it is
## corrupt. [code]ERR_UNCONFIGURED[/code] is returned, so callers skip saving and the file
## is never overwritten (#1145).
##
## [param path]: The file system path to the configuration file to load.
## Returns a Dictionary with [code]config[/code] ([code]ConfigFile[/code]), [code]err[/code]
## ([code]int[/code]) and [code]is_legacy[/code] ([code]bool[/code], true only for a plaintext
## file that loaded successfully).
func safe_load_config(path: String) -> Dictionary:
	var key: String = ensure_encryption_key()

	var config: ConfigFile = ConfigFile.new()
	var err: int = OK
	var is_legacy: bool = false
	var file_exists: bool = FileAccess.file_exists(path)
	var encrypted: bool = file_exists and is_file_encrypted(path)

	if not file_exists:
		err = ERR_FILE_NOT_FOUND
		log_message(
			"Config file not found at: " + path + " (Normal for first-time boot)", LogLevel.DEBUG
		)
	elif encrypted and key.is_empty():
		err = ERR_UNCONFIGURED
		log_message(
			(
				"⚠️ No encryption key: can't read encrypted file "
				+ path
				+ ". Keeping it unchanged and skipping saves to it."
			),
			LogLevel.WARNING
		)
	elif encrypted:
		err = config.load_encrypted_pass(path, key)
		if err != OK:
			log_message(
				"🚨 DECRYPTION FAILED for file: " + path + " (Error code: " + str(err) + ").",
				LogLevel.ERROR
			)

			# Only a damaged file or a wrong key (bad password/hash) is moved aside (#1144).
			if err == ERR_FILE_CORRUPT or err == ERR_INVALID_DATA:
				err = _preserve_unreadable_config(path, err)
			else:
				log_message(
					(
						"⚠️ File is unreadable but NOT explicitly corrupted. "
						+ "Keeping it in place to prevent accidental data loss."
					),
					LogLevel.WARNING
				)
		else:
			log_message("🔓 Successfully decrypted file: " + path, LogLevel.DEBUG)
	else:
		err = config.load(path)
		if err == OK:
			is_legacy = true
			log_message(
				"⚠️ Loaded unencrypted plaintext file: " + path + ". Migration needed.",
				LogLevel.WARNING
			)
		else:
			log_message(
				"Failed to load plaintext file: " + path + " (Error: " + str(err) + ")",
				LogLevel.ERROR
			)

	return {"config": config, "err": err, "is_legacy": is_legacy}


## Moves an encrypted config file that could not be decrypted out of the way.
##
## The file goes to [code]path + CORRUPT_BACKUP_SUFFIX[/code] with its contents unchanged, so
## it can still be inspected. Only the latest copy is kept: an existing backup is removed
## first. On success, the settings reset notice is set and [code]ERR_FILE_NOT_FOUND[/code] is
## returned, so callers take the first-boot path and load defaults. If the old backup can't be
## removed or the rename fails, the file is left in place and [param load_err] is returned, so
## callers don't save over it.
##
## [param path]: The config file that failed to decrypt.
## [param load_err]: The error from the failed decryption.
## Returns [code]ERR_FILE_NOT_FOUND[/code] after a successful move, otherwise [param load_err].
func _preserve_unreadable_config(path: String, load_err: int) -> int:
	var backup_path: String = path + CORRUPT_BACKUP_SUFFIX
	log_message("📦 Moving unreadable save file to: " + backup_path, LogLevel.INFO)

	if FileAccess.file_exists(backup_path):
		var remove_err: int = DirAccess.remove_absolute(backup_path)
		if remove_err != OK:
			log_message(
				(
					"❌ FAILED to remove the old backup at %s (Error: %d). Keeping %s in place."
					% [backup_path, remove_err, path]
				),
				LogLevel.ERROR
			)
			return load_err

	var rename_err: int = DirAccess.rename_absolute(path, backup_path)
	if rename_err != OK:
		log_message(
			(
				"❌ FAILED to move unreadable file %s to %s (Error: %d). Game may be unable to save!"
				% [path, backup_path, rename_err]
			),
			LogLevel.ERROR
		)
		return load_err

	_settings_reset_notice_pending = true
	log_message(
		"⚠️ Settings reset to defaults. The unreadable file was kept as: " + backup_path,
		LogLevel.WARNING
	)
	# Treat as a first-time boot so the game generates fresh defaults
	return ERR_FILE_NOT_FOUND


## Returns true once after a save file was preserved and reset to defaults.
##
## Clears the flag, so a second call returns false until another file is moved aside. The
## main menu calls this at startup to show its reset notice.
func consume_settings_reset_notice() -> bool:
	var pending: bool = _settings_reset_notice_pending
	_settings_reset_notice_pending = false
	return pending


## Overrides the encryption key with a deterministic value for unit tests.
##
## This decouples test artifacts from specific hardware IDs so failures are reproducible.
##
## [param override_key]: The string value used to replace the current encryption key.
func set_test_encryption_key(override_key: String = "test_deterministic_key_123") -> void:
	save_encryption_pass = override_key
	log_message("Encryption key overridden for testing.", LogLevel.DEBUG)


## Test-only: forces [method ensure_encryption_key] to return an empty key.
##
## Setting [member save_encryption_pass] to "" doesn't simulate a failed key, because
## [method ensure_encryption_key] regenerates a blank key. Tests that enable this must call it
## again with [code]false[/code] in their cleanup. The cached key is not changed.
##
## [param enabled]: True to force an empty key, false to restore normal behavior.
func set_test_empty_encryption_key(enabled: bool = true) -> void:
	_force_empty_key_for_tests = enabled
	log_message("Empty encryption key forced for testing: " + str(enabled), LogLevel.DEBUG)
