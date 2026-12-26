## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_core_web_test_build_gate.gd
##
## CTG: the main menu, the pause menu, Globals and the fuel telemetry adapter expose their
## Playwright-only JS only in web test builds: web with the "ci" feature (#1192).
##
## Feature sets, one per export preset:
##   Web_test / Web_thread_off -> "web" + "ci"         (test build: callbacks and window state)
##   Web (players)             -> "web"                (no test JS)
##   Web_benchmark             -> "web" + "benchmark"  (no test JS)
##   Desktop                   -> none                 (no test JS)
##
## CTG-01: every _is_test_build() is true only with both "web" and "ci".
## CTG-02: Main menu, test build: registers startPressed, optionsPressed, quitPressed.
## CTG-03: Main menu, outside web test builds: registers nothing, no window lookup.
## CTG-04: Main menu clean-up does nothing to `window` outside web test builds.
## CTG-05: Main menu clean-up clears its callbacks in a test build.
## CTG-06: Main menu, web without "ci": the first input still starts the music.
## CTG-07: Main menu, web without "ci": quitting still schedules the itch.io redirect.
## CTG-08: Pause menu, test build: registers its four callbacks.
## CTG-09: Pause menu, outside web test builds: registers nothing, no window lookup.
## CTG-10: Pause menu clean-up does nothing to `window` outside web test builds.
## CTG-11: Pause menu clean-up clears its callbacks in a test build.
## CTG-12: Globals, test build: startup sets godotInitialized and currentLogLevel, and a log
##         level change updates currentLogLevel.
## CTG-13: Globals, outside web test builds: no eval() at startup or on a log level change.
## CTG-14: Globals, web without "ci": the encryption key still uses "web_fallback".
## CTG-15: Telemetry adapter, player and benchmark builds: frees itself, publishes nothing.
## CTG-16: Telemetry adapter, player and benchmark builds: setup() doesn't connect or eval().
## CTG-17: Telemetry adapter, test build: stays, connects and publishes window.currentFuel.

extends GutTest

const MAIN_MENU_SCENE: String = "res://scenes/main_menu.tscn"
const GlobalsScript = preload("res://scripts/core/globals.gd")
const TelemetryAdapter = preload("res://scripts/system/web_telemetry_adapter.gd")

## The resource Globals._ready() loads; also the live Globals.settings (see _run_globals_ready()).
const SETTINGS_RESOURCE: String = "res://config_resources/default_settings.tres"

const TEST_BUILD: Array[String] = ["web", "ci"]
const PLAYER_BUILD: Array[String] = ["web"]
const BENCHMARK_BUILD: Array[String] = ["web", "benchmark"]
const DESKTOP_BUILD: Array[String] = []
const CI_ONLY: Array[String] = ["ci"]

const MAIN_CALLBACKS: Dictionary = {
	"startPressed": "_on_start_pressed",
	"optionsPressed": "_on_options_button_pressed",
	"quitPressed": "_on_quit_pressed",
}
const PAUSE_CALLBACKS: Dictionary = {
	"togglePause": "_on_js_toggle_pause",
	"mainMenuPressed": "_on_back_to_main_button_pressed",
	"resumePressed": "_on_resume_button_pressed",
	"pauseOptionsPressed": "_on_options_button_pressed",
}
const ITCH_REDIRECT_JS: String = (
	"setTimeout(function() "
	+ "{ window.top.location.href = 'https://ikostan.itch.io/sky-lock-assault'; }"
	+ ", %d);"
)
## The salt placeholder in globals.gd, split so the deploy check's grep never matches it here.
const DEV_SALT: String = "CI_INJECT_" + "SALT_HERE"
## What _prefill_window() puts on each `window` property, as if a callback were registered.
const PREFILLED: String = "registered"


## Records every eval() and hands out the fake window; create_callback() returns a tag.
class SpyBridge:
	extends JavaScriptBridgeWrapper

	var window: Variant = {"is_mock": true}
	var eval_calls: Array[String] = []
	var get_interface_calls: int = 0
	var created: Array[String] = []

	func eval(code: String, _global_exec: bool = false) -> Variant:
		eval_calls.append(code)
		return null

	func get_interface(_name: String) -> Variant:
		get_interface_calls += 1
		return window

	func create_callback(callable: Callable) -> Variant:
		created.append(String(callable.get_method()))
		return "cb:" + String(callable.get_method())


## Reports exactly the features it was built with.
class FeatureOS:
	extends OSWrapper

	var features: Array[String] = []

	func _init(p_features: Array[String] = []) -> void:
		features = p_features

	func has_feature(feature_name: String) -> bool:
		return features.has(feature_name)


var _js: SpyBridge
## Globals partial double for the Globals cases; null elsewhere.
var _globals: Variant


func before_each() -> void:
	_js = SpyBridge.new()
	_globals = null


func after_each() -> void:
	# Globals._ready() connects to the shared default_settings.tres resource.
	if _globals != null and is_instance_valid(_globals.settings):
		if _globals.settings.setting_changed.is_connected(_globals._on_setting_changed):
			_globals.settings.setting_changed.disconnect(_globals._on_setting_changed)
	Globals.hidden_menus.clear()
	Globals.options_open = false
	get_tree().paused = false


# ==============================================================================
# HELPERS
# ==============================================================================


func _inject(node: Object, features: Array[String]) -> void:
	node.os_wrapper = FeatureOS.new(features)
	node.js_bridge_wrapper = _js


func _add_main_menu(features: Array[String]) -> Control:
	var menu: Control = load(MAIN_MENU_SCENE).instantiate()
	_inject(menu, features)
	add_child_autofree(menu)
	return menu


func _add_pause_menu(features: Array[String]) -> CanvasLayer:
	var menu: CanvasLayer = load(GamePaths.PAUSE_MENU_SCENE).instantiate()
	_inject(menu, features)
	add_child_autofree(menu)
	return menu


## A Globals partial double outside the tree, with disk I/O and logging stubbed out.
func _make_globals(features: Array[String]) -> Variant:
	var globals: Variant = partial_double(GlobalsScript).new()
	autofree(globals)
	stub(globals, "_load_settings").to_do_nothing()
	stub(globals, "_save_settings").to_do_nothing()
	stub(globals, "log_message").to_do_nothing()
	_inject(globals, features)
	return globals


## Runs _globals._ready() without changing the shared settings or settings.cfg (as in WWR).
func _run_globals_ready() -> void:
	var shared: GameSettingsResource = load(SETTINGS_RESOURCE)
	var debug_logging: bool = shared.enable_debug_logging
	var log_level: int = shared.current_log_level
	_set_shared_debug_logging(shared, false)

	_globals._ready()

	_set_shared_debug_logging(shared, debug_logging)
	assert_eq(shared.current_log_level, log_level, "Shared log level unchanged")


func _set_shared_debug_logging(shared: GameSettingsResource, enabled: bool) -> void:
	var was_loading: bool = Globals._is_loading_settings
	Globals._is_loading_settings = true
	shared.enable_debug_logging = enabled
	Globals._is_loading_settings = was_loading


## Adds a telemetry adapter for [param features] to the tree (its _ready() runs).
func _add_adapter(features: Array[String]) -> Node:
	var adapter: Node = TelemetryAdapter.new()
	_inject(adapter, features)
	add_child_autoqfree(adapter)
	return adapter


## Stores the fake window on [param menu] and sets every name on it, as if registered.
func _prefill_window(menu: Node, names: Array) -> void:
	for callback_name: String in names:
		_js.window[callback_name] = PREFILLED
	menu._js_window = _js.window


func _assert_registered(menu: Node, expected: Dictionary, context: String) -> void:
	assert_eq(_js.get_interface_calls, 1, context + ": one window lookup")
	assert_eq(_js.created, Array(expected.values(), TYPE_STRING, "", null), context)
	for callback_name: String in expected:
		assert_eq(
			_js.window.get(callback_name, "missing"),
			"cb:" + expected[callback_name],
			context + ": " + callback_name + " holds its own callback"
		)
	assert_eq(menu._js_window, _js.window, context + ": window stored for clean-up")


func _assert_no_js(menu: Node, names: Array, context: String) -> void:
	assert_eq(_js.get_interface_calls, 0, context + ": no window lookup")
	assert_eq(_js.created, [] as Array[String], context + ": no callbacks created")
	assert_eq(_js.eval_calls, [] as Array[String], context + ": no eval()")
	assert_null(menu._js_window, context + ": no window stored")
	for callback_name: String in names:
		assert_false(_js.window.has(callback_name), context + ": " + callback_name + " unset")


func _assert_window_still_prefilled(names: Array, context: String) -> void:
	for callback_name: String in names:
		assert_eq(_js.window.get(callback_name), PREFILLED, context + ": " + callback_name)


func _assert_window_cleared(names: Array, context: String) -> void:
	for callback_name: String in names:
		assert_null(_js.window.get(callback_name, "missing"), context + ": " + callback_name)


# ==============================================================================
# CTG-01: THE GATE
# ==============================================================================


## CTG-01 | _is_test_build() is true only with both "web" and "ci", in every gated script
func test_ctg_01_is_test_build_needs_web_and_ci(
	params: Array = use_parameters(
		[
			[TEST_BUILD, true],
			[PLAYER_BUILD, false],
			[BENCHMARK_BUILD, false],
			[DESKTOP_BUILD, false],
			[CI_ONLY, false],
		]
	)
) -> void:
	var features: Array[String] = params[0]
	var expected: bool = params[1]
	var main_menu: Control = autofree(load(MAIN_MENU_SCENE).instantiate())
	var pause_menu: CanvasLayer = autofree(load(GamePaths.PAUSE_MENU_SCENE).instantiate())
	var globals: Node = autofree(GlobalsScript.new())
	var adapter: Node = autofree(TelemetryAdapter.new())

	for node: Node in [main_menu, pause_menu, globals, adapter]:
		node.os_wrapper = FeatureOS.new(features)
		assert_eq(
			node._is_test_build(),
			expected,
			"%s with %s" % [node.get_script().resource_path.get_file(), str(features)]
		)


# ==============================================================================
# MAIN MENU
# ==============================================================================


## CTG-02 | Main menu, test build: registers its three callbacks on `window`
func test_ctg_02_main_menu_test_build_registers_callbacks() -> void:
	var menu: Control = _add_main_menu(TEST_BUILD)

	_assert_registered(menu, MAIN_CALLBACKS, "Main menu test build")
	assert_true(_js.window.get("mainMenuReady", false), "Main menu is ready")


## CTG-03 | Main menu, outside web test builds: no window lookup, no callbacks
func test_ctg_03_main_menu_non_test_builds_register_nothing(
	params: Array = use_parameters(
		[[PLAYER_BUILD], [BENCHMARK_BUILD], [DESKTOP_BUILD], [CI_ONLY]]
	)
) -> void:
	var features: Array[String] = params[0]
	var menu: Control = _add_main_menu(features)

	_assert_no_js(menu, MAIN_CALLBACKS.keys(), "Main menu " + str(features))
	assert_null(menu._start_pressed_cb, "No callback refs kept")


## CTG-04 | Main menu clean-up leaves `window` alone outside web test builds
func test_ctg_04_main_menu_cleanup_needs_web_and_ci(
	params: Array = use_parameters([[PLAYER_BUILD], [CI_ONLY]])
) -> void:
	var features: Array[String] = params[0]
	var menu: Control = _add_main_menu(features)
	_prefill_window(menu, MAIN_CALLBACKS.keys())
	_js.window["mainMenuReady"] = true

	menu._unset_main_menu_window_callbacks()

	_assert_window_still_prefilled(MAIN_CALLBACKS.keys(), "Preserve callbacks for " + str(features))
	assert_true(_js.window["mainMenuReady"], "Readiness unchanged outside test builds")


## CTG-05 | Main menu clean-up clears its callbacks in a test build (#1166 still holds)
func test_ctg_05_main_menu_cleanup_clears_in_test_build() -> void:
	var menu: Control = _add_main_menu(TEST_BUILD)
	assert_true(_js.window.get("mainMenuReady", false), "Precondition: main menu is ready")

	menu._unset_main_menu_window_callbacks()

	_assert_window_cleared(MAIN_CALLBACKS.keys(), "Main menu clean-up with ci")
	assert_false(_js.window["mainMenuReady"], "Readiness cleared on cleanup")


## CTG-06 | Main menu, web without "ci": the first input still starts the menu music
func test_ctg_06_main_menu_player_build_first_input_starts_music() -> void:
	var menu: Control = _add_main_menu(PLAYER_BUILD)
	menu.background_music.stop()
	assert_false(menu.background_music.playing, "Precondition: music stopped")

	menu._input(InputEventMouseButton.new())

	assert_true(menu.background_music.playing, "Players still get the menu music")


## CTG-07 | Main menu, web without "ci": quitting still schedules the itch.io redirect
func test_ctg_07_main_menu_player_build_quit_redirects_to_itch() -> void:
	var menu: Control = _add_main_menu(PLAYER_BUILD)
	menu.bypass_quit_for_testing = false
	menu.audio_flush_delay = 0.25

	var pending: Variant = menu.call("_on_quit_dialog_confirmed")

	assert_null(pending, "Web quit doesn't wait on the native quit timer")
	assert_eq(_js.eval_calls, [ITCH_REDIRECT_JS % 250] as Array[String], "Redirect scheduled")


# ==============================================================================
# PAUSE MENU
# ==============================================================================


## CTG-08 | Pause menu, test build: registers its four callbacks on `window`
func test_ctg_08_pause_menu_test_build_registers_callbacks() -> void:
	var menu: CanvasLayer = _add_pause_menu(TEST_BUILD)

	_assert_registered(menu, PAUSE_CALLBACKS, "Pause menu test build")


## CTG-09 | Pause menu, outside web test builds: no window lookup, no callbacks
func test_ctg_09_pause_menu_non_test_builds_register_nothing(
	params: Array = use_parameters(
		[[PLAYER_BUILD], [BENCHMARK_BUILD], [DESKTOP_BUILD], [CI_ONLY]]
	)
) -> void:
	var features: Array[String] = params[0]
	var menu: CanvasLayer = _add_pause_menu(features)

	_assert_no_js(menu, PAUSE_CALLBACKS.keys(), "Pause menu " + str(features))
	assert_null(menu._toggle_pause_cb, "No callback refs kept")


## CTG-10 | Pause menu clean-up leaves `window` alone outside web test builds
func test_ctg_10_pause_menu_cleanup_needs_web_and_ci(
	params: Array = use_parameters([[PLAYER_BUILD], [CI_ONLY]])
) -> void:
	var features: Array[String] = params[0]
	var menu: CanvasLayer = _add_pause_menu(features)
	_prefill_window(menu, PAUSE_CALLBACKS.keys())

	menu._unset_pause_menu_window_callbacks()

	_assert_window_still_prefilled(PAUSE_CALLBACKS.keys(), "Preserve callbacks for " + str(features))


## CTG-11 | Pause menu clean-up clears its callbacks in a test build (#1166 still holds)
func test_ctg_11_pause_menu_cleanup_clears_in_test_build() -> void:
	var menu: CanvasLayer = _add_pause_menu(TEST_BUILD)

	menu._unset_pause_menu_window_callbacks()

	_assert_window_cleared(PAUSE_CALLBACKS.keys(), "Pause menu clean-up with ci")


# ==============================================================================
# GLOBALS
# ==============================================================================


## CTG-12 | Globals, test build: startup sets window.godotInitialized and
## window.currentLogLevel, and a log level change updates window.currentLogLevel
func test_ctg_12_globals_test_build_sets_window_state() -> void:
	_globals = _make_globals(TEST_BUILD)

	_run_globals_ready()
	var level: String = JSON.stringify(_globals.settings.current_log_level)
	_globals._on_setting_changed("current_log_level", Globals.LogLevel.WARNING)

	assert_eq(
		_js.eval_calls,
		(
			[
				"window.godotInitialized = true",
				"window.currentLogLevel = " + level,
				"window.currentLogLevel = " + JSON.stringify(Globals.LogLevel.WARNING),
			]
			as Array[String]
		)
	)


## CTG-13 | Globals, outside web test builds: no eval() at startup or on a log level change
func test_ctg_13_globals_non_test_builds_make_no_eval(
	params: Array = use_parameters(
		[[PLAYER_BUILD], [BENCHMARK_BUILD], [DESKTOP_BUILD], [CI_ONLY]]
	)
) -> void:
	var features: Array[String] = params[0]
	_globals = _make_globals(features)

	_run_globals_ready()
	_globals._on_setting_changed("current_log_level", Globals.LogLevel.WARNING)

	assert_eq(_js.eval_calls, [] as Array[String], "No eval() with " + str(features))


## CTG-14 | Globals, web without "ci": the settings key still uses "web_fallback" (unchanged)
func test_ctg_14_globals_player_build_key_uses_web_fallback() -> void:
	_globals = _make_globals(PLAYER_BUILD)

	assert_eq(_globals._get_encryption_key(), ("web_fallback" + DEV_SALT).sha256_text())


# ==============================================================================
# FUEL TELEMETRY ADAPTER
# ==============================================================================


## CTG-15 | Adapter, player and benchmark builds: frees itself and publishes nothing
func test_ctg_15_adapter_player_and_benchmark_free_themselves(
	params: Array = use_parameters([[PLAYER_BUILD], [BENCHMARK_BUILD]])
) -> void:
	var features: Array[String] = params[0]
	var adapter: Node = _add_adapter(features)

	assert_true(adapter.is_queued_for_deletion(), "Queued for deletion with " + str(features))
	await wait_process_frames(1)
	assert_false(is_instance_valid(adapter), "Freed with " + str(features))
	assert_eq(_js.eval_calls, [] as Array[String], "No eval() with " + str(features))


## CTG-16 | Adapter, player and benchmark builds: setup() before the free connects nothing and
## makes no eval()
func test_ctg_16_adapter_player_and_benchmark_setup_is_a_no_op(
	params: Array = use_parameters([[PLAYER_BUILD], [BENCHMARK_BUILD]])
) -> void:
	var features: Array[String] = params[0]
	var adapter: Node = _add_adapter(features)
	var fuel := FuelResource.new()

	adapter.setup(fuel)
	fuel.current_fuel = fuel.current_fuel / 2.0

	assert_false(fuel.fuel_changed.is_connected(adapter._on_fuel_changed), "Not connected")
	assert_eq(_js.eval_calls, [] as Array[String], "No eval() with " + str(features))


## CTG-17 | Adapter, test build: stays, connects and publishes window.currentFuel
func test_ctg_17_adapter_test_build_publishes_fuel() -> void:
	var adapter: Node = _add_adapter(TEST_BUILD)
	var fuel := FuelResource.new()

	adapter.setup(fuel)

	assert_false(adapter.is_queued_for_deletion(), "Adapter kept in a test build")
	assert_true(fuel.fuel_changed.is_connected(adapter._on_fuel_changed), "Connected")
	assert_eq(
		_js.eval_calls,
		["window.currentFuel = " + JSON.stringify(fuel.current_fuel)] as Array[String]
	)
