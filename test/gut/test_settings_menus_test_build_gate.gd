## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_settings_menus_test_build_gate.gd
##
## TBG: the settings menus register their `window.*` test callbacks and show their test
## buttons only in test builds: web with the "ci" feature (#1191).
##
## Builds, as their export presets report them (export_presets.cfg custom_features):
##   Web_test / Web_thread_off -> "web" + "ci"         (test build: callbacks and overlays)
##   Web (players)             -> "web"                (nothing for Playwright)
##   Web_benchmark             -> "web" + "benchmark"  (nothing for Playwright)
##
## TBG-01: SettingsMenuBase._is_test_build() is true only with both "web" and "ci".
## TBG-02: OptionsMenu._is_test_build() is true only with both "web" and "ci".
## TBG-03: update_web_overlays() makes no eval() on web without "ci", one eval() with it.
## TBG-04: Options, test build: registers its five callbacks and shows its five buttons.
## TBG-05: Options, player and benchmark builds: no callbacks, no eval(), also on Back.
## TBG-06: Options clean-up and overlay hide do nothing without "ci".
## TBG-07: Gameplay, test build: registers its three callbacks and shows its overlays.
## TBG-08: Gameplay, player and benchmark builds: no callbacks, no eval(), also on Back.
## TBG-09: Gameplay clean-up does nothing without "ci".
## TBG-10: Advanced, test build: registers its four callbacks and shows its overlays.
## TBG-11: Advanced, player and benchmark builds: no callbacks, no eval() on open, FPS
##   toggle, Reset or Back.
## TBG-12: Advanced clean-up does nothing without "ci".
## TBG-13: Key Mapping, test build: registers its callback and shows its Back overlay.
## TBG-14: Key Mapping, player and benchmark builds: no callback, no eval(), also on Back.
## TBG-15: Key Mapping clean-up does nothing without "ci".

extends "res://addons/gut/test.gd"

# ==========================================
# MOCKS
# ==========================================


## Reports exactly the features it is given, like an export preset.
class FeatureOSWrapper:
	extends OSWrapper
	var features: Array[String] = []

	func _init(p_features: Array[String] = []) -> void:
		features = p_features

	func has_feature(feature: String) -> bool:
		return features.has(feature)


## Records every eval() and returns a Dictionary as `window`. create_callback() returns the
## Callable itself as the "JS callback", so a test can check that each `window` entry is the
## right menu handler (not null).
class SpyJSBridgeWrapper:
	extends JavaScriptBridgeWrapper
	var eval_calls: Array[String] = []
	var window: Dictionary = {"is_mock": true}  # Non-empty, so `if js_window:` is true.
	var get_interface_calls: int = 0
	var create_callback_calls: int = 0

	func eval(code: String, _global_exec: bool = false) -> Variant:
		eval_calls.append(code)
		return null

	func get_interface(_interface: String) -> Variant:
		get_interface_calls += 1
		return window

	func create_callback(callable: Callable) -> Variant:
		create_callback_calls += 1
		return callable


# ==========================================
# FIXTURE
# ==========================================

const ADVANCED_SCENE: String = "res://scenes/advanced_settings.tscn"
## Two frames: the deferred focus grab, then one full frame of processing.
const SETTLE_FRAMES: int = 2

const TEST_BUILD: Array[String] = ["web", "ci"]
const PLAYER_BUILD: Array[String] = ["web"]
const BENCHMARK_BUILD: Array[String] = ["web", "benchmark"]

## Written out here, not taken from the scripts, so the expectations are independent.
## `window` callback name -> the menu method it must call.
const OPTIONS_HANDLERS: Dictionary = {
	"optionsBackPressed": "_on_options_back_button_pressed_js",
	"controlsPressed": "_on_controls_pressed_js",
	"audioPressed": "_on_audio_pressed_js",
	"advancedPressed": "_on_advanced_pressed_js",
	"gameplayPressed": "_on_gameplay_settings_pressed_js",
}
const OPTIONS_CALLBACKS: Array[String] = [
	"optionsBackPressed", "controlsPressed", "audioPressed", "advancedPressed", "gameplayPressed"
]
const OPTIONS_BUTTON_IDS: Array[String] = [
	"controls-button", "audio-button", "advanced-button", "gameplay-button", "options-back-button"
]
const GAMEPLAY_HANDLERS: Dictionary = {
	"changeDifficulty": "_on_change_difficulty_js",
	"gameplayBackPressed": "_on_gameplay_back_button_pressed_js",
	"gameplayResetPressed": "_on_gameplay_reset_js",
}
const GAMEPLAY_CALLBACKS: Array[String] = [
	"changeDifficulty", "gameplayBackPressed", "gameplayResetPressed"
]
const GAMEPLAY_OVERLAY_IDS: Array[String] = [
	"difficulty-slider", "gameplay-back-button", "gameplay-reset-button"
]
const ADVANCED_HANDLERS: Dictionary = {
	"changeLogLevel": "_on_change_log_level_js",
	"toggleFps": "_on_fps_toggle_js",
	"advancedBackPressed": "_on_advanced_back_button_pressed_js",
	"advancedResetPressed": "_on_advanced_reset_js",
}
const ADVANCED_CALLBACKS: Array[String] = [
	"changeLogLevel", "toggleFps", "advancedBackPressed", "advancedResetPressed"
]
const ADVANCED_OVERLAY_IDS: Array[String] = [
	"log-level-select", "advanced-back-button", "advanced-reset-button", "fps-toggle"
]
const KEY_MAPPING_HANDLERS: Dictionary = {
	"controlsBackPressed": "_on_controls_back_button_pressed_js",
}
const KEY_MAPPING_CALLBACKS: Array[String] = ["controlsBackPressed"]

var _orig_settings: GameSettingsResource
var _js: SpyJSBridgeWrapper
## One DOM display assignment, direct: document.getElementById('<id>').style.display = '<v>'
var _direct_display_regex: RegEx = RegEx.create_from_string(
	"document\\.getElementById\\('([^']*)'\\)\\.style\\.display\\s*=\\s*'([^']*)'"
)
## An element alias: var <name> = document.getElementById('<id>')
var _alias_regex: RegEx = RegEx.create_from_string(
	"var\\s+(\\w+)\\s*=\\s*document\\.getElementById\\('([^']*)'\\)"
)
## A display assignment through an alias: <name>.style.display = '<v>'
var _alias_display_regex: RegEx = RegEx.create_from_string(
	"\\b(\\w+)\\.style\\.display\\s*=\\s*'([^']*)'"
)


func before_each() -> void:
	Globals.hidden_menus.clear()
	_orig_settings = Globals.settings
	Globals.settings = GameSettingsResource.new()  # Gameplay/Advanced read and write settings.
	_js = SpyJSBridgeWrapper.new()


func after_each() -> void:
	_reset_callback_owners()
	Globals.hidden_menus.clear()
	Globals.options_open = false
	Globals.options_instance = null
	Globals.settings = _orig_settings
	await wait_process_frames(1)


# ==========================================
# HELPERS
# ==========================================


## Advanced and Key Mapping keep their callback owner id in a static var; clear both so no
## test leaks one to another (TBG-12/15 set it by hand).
func _reset_callback_owners() -> void:
	for path: String in [
		"res://scripts/ui/menus/advanced_settings.gd", "res://scripts/ui/menus/key_mapping.gd"
	]:
		var script: GDScript = load(path)
		script.set("_window_callback_owner_id", 0)


## Gives menu the OS double for features and the shared JS spy, before _ready() runs.
func _inject(menu: Node, features: Array[String]) -> void:
	menu.os_wrapper = FeatureOSWrapper.new(features)
	menu.js_bridge_wrapper = _js


func _open_options(features: Array[String]) -> CanvasLayer:
	var menu: CanvasLayer = load(GamePaths.OPTIONS_MENU_SCENE).instantiate()
	_inject(menu, features)
	add_child_autofree(menu)
	await wait_process_frames(SETTLE_FRAMES)
	return menu


func _open_gameplay(features: Array[String]) -> Control:
	var menu: Control = load(GamePaths.GAMEPLAY_SETTINGS_SCENE).instantiate()
	_inject(menu, features)
	add_child_autofree(menu)
	await wait_process_frames(SETTLE_FRAMES)
	return menu


func _open_advanced(features: Array[String]) -> Control:
	var menu: Control = load(ADVANCED_SCENE).instantiate()
	_inject(menu, features)
	add_child_autofree(menu)
	await wait_process_frames(SETTLE_FRAMES)
	return menu


## Returns the key_mapping.gd node; its scene root (a CanvasLayer) is menu.owner.
func _open_key_mapping(features: Array[String]) -> Control:
	var root: Node = load(GamePaths.KEY_MAPPING_SCENE).instantiate()
	var menu: Control = GutTestHelper.key_mapping_menu_of(root)
	_inject(menu, features)
	add_child_autofree(root)
	await wait_process_frames(SETTLE_FRAMES)
	return menu


## The display value each element ends up with after every eval(), oldest first: id -> value.
## Each assignment is matched to its own element, directly or through a `var x =
## document.getElementById(...)` alias (Advanced's fps-toggle), so another element's 'block'
## in the same batch can't count for this one.
func _final_display_values() -> Dictionary:
	var values: Dictionary = {}
	for code: String in _js.eval_calls:
		var aliases: Dictionary = {}
		for hit: RegExMatch in _alias_regex.search_all(code):
			aliases[hit.get_string(1)] = hit.get_string(2)
		var assignments: Array = []  # [position, id, value], applied in source order
		for hit: RegExMatch in _direct_display_regex.search_all(code):
			assignments.append([hit.get_start(), hit.get_string(1), hit.get_string(2)])
		for hit: RegExMatch in _alias_display_regex.search_all(code):
			if aliases.has(hit.get_string(1)):
				var id: String = aliases[hit.get_string(1)]
				assignments.append([hit.get_start(), id, hit.get_string(2)])
		assignments.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
		for assignment: Array in assignments:
			values[assignment[1]] = assignment[2]
	return values


## Asserts that each id's own display assignment ends up 'block'.
func _assert_shown(ids: Array[String], context: String) -> void:
	var values: Dictionary = _final_display_values()
	for id: String in ids:
		assert_eq(values.get(id, "unset"), "block", context + ": %s shown" % id)


## Asserts one callback was created per name, and each `window` entry is the callback for
## the menu's own handler: not null, not another menu's, not another handler's.
func _assert_registered(menu: Node, handlers: Dictionary, context: String) -> void:
	assert_eq(_js.create_callback_calls, handlers.size(), context + ": callbacks created")
	for callback_name: String in handlers.keys():
		var expected: Callable = Callable(menu, handlers[callback_name])
		assert_true(menu.has_method(handlers[callback_name]), context + ": handler exists")
		assert_eq(_js.window.get(callback_name), expected, context + ": window." + callback_name)


## Asserts the menu touched no JS at all: no window lookup, callback, key or eval().
func _assert_no_js(menu: Node, context: String) -> void:
	assert_eq(_js.eval_calls, [] as Array[String], context + ": no eval()")
	assert_eq(_js.get_interface_calls, 0, context + ": window never looked up")
	assert_eq(_js.create_callback_calls, 0, context + ": no callback created")
	assert_eq(_js.window, {"is_mock": true}, context + ": window untouched")
	assert_null(menu.js_window, context + ": no js_window stored")


## Puts sentinels on the fake window and hands it to menu, as if a test build had run.
func _prefill_window(menu: Node, names: Array[String]) -> void:
	for callback_name: String in names:
		_js.window[callback_name] = "untouched"
	menu.js_window = _js.window


func _assert_window_untouched(names: Array[String], context: String) -> void:
	for callback_name: String in names:
		assert_eq(_js.window.get(callback_name), "untouched", context + ": " + callback_name)


# ==========================================
# GATES
# ==========================================


## TBG-01 | SettingsMenuBase._is_test_build() is true only with both "web" and "ci"
func test_tbg_01_base_is_test_build_needs_web_and_ci() -> void:
	var cases: Array[Dictionary] = [
		{"features": TEST_BUILD, "expected": true, "name": "web + ci (Web_test)"},
		{"features": PLAYER_BUILD, "expected": false, "name": "web only (Web)"},
		{"features": BENCHMARK_BUILD, "expected": false, "name": "web + benchmark"},
		{"features": ["ci"] as Array[String], "expected": false, "name": "ci only (desktop)"},
		{"features": [] as Array[String], "expected": false, "name": "no features"},
	]
	for case: Dictionary in cases:
		var base: SettingsMenuBase = autofree(SettingsMenuBase.new())
		base.os_wrapper = FeatureOSWrapper.new(case["features"])
		base.js_bridge_wrapper = _js
		assert_eq(base._is_test_build(), case["expected"], case["name"])

	var no_bridge: SettingsMenuBase = autofree(SettingsMenuBase.new())
	no_bridge.os_wrapper = FeatureOSWrapper.new(TEST_BUILD)
	no_bridge.js_bridge_wrapper = null
	assert_false(no_bridge._is_test_build(), "web + ci but no JS bridge")


## TBG-02 | OptionsMenu._is_test_build() is true only with both "web" and "ci"
func test_tbg_02_options_is_test_build_needs_web_and_ci() -> void:
	var menu: CanvasLayer = autofree(load(GamePaths.OPTIONS_MENU_SCENE).instantiate())
	menu.os_wrapper = FeatureOSWrapper.new(TEST_BUILD)
	assert_true(menu._is_test_build(), "web + ci")
	menu.os_wrapper = FeatureOSWrapper.new(PLAYER_BUILD)
	assert_false(menu._is_test_build(), "web only")
	menu.os_wrapper = FeatureOSWrapper.new(BENCHMARK_BUILD)
	assert_false(menu._is_test_build(), "web + benchmark")
	menu.os_wrapper = FeatureOSWrapper.new(["ci"] as Array[String])
	assert_false(menu._is_test_build(), "ci only")


## TBG-03 | update_web_overlays() makes no eval() on web without "ci", one eval() with it
func test_tbg_03_update_web_overlays_needs_ci() -> void:
	for features: Array[String] in [PLAYER_BUILD, BENCHMARK_BUILD]:
		var base: SettingsMenuBase = autofree(SettingsMenuBase.new())
		base.os_wrapper = FeatureOSWrapper.new(features)
		base.js_bridge_wrapper = _js
		base.update_web_overlays(["a-button"], ["b-button"])
	assert_eq(_js.eval_calls.size(), 0, "No eval() on web without ci")

	var test_base: SettingsMenuBase = autofree(SettingsMenuBase.new())
	test_base.os_wrapper = FeatureOSWrapper.new(TEST_BUILD)
	test_base.js_bridge_wrapper = _js
	test_base.update_web_overlays(["a-button"], ["b-button"])
	assert_eq(_js.eval_calls.size(), 1, "One eval() in a test build")


# ==========================================
# OPTIONS
# ==========================================


## TBG-04 | Options, test build: registers its five callbacks and shows its five buttons
func test_tbg_04_options_test_build_registers_and_shows() -> void:
	var menu: CanvasLayer = await _open_options(TEST_BUILD)

	_assert_registered(menu, OPTIONS_HANDLERS, "Options test build")
	_assert_shown(OPTIONS_BUTTON_IDS, "Options test build")
	assert_eq(menu.js_window, _js.window, "js_window stored")


## TBG-05 | Options, player and benchmark builds: no callbacks and no eval(), also on Back
func test_tbg_05_options_player_and_benchmark_builds_touch_no_js() -> void:
	for features: Array[String] in [PLAYER_BUILD, BENCHMARK_BUILD]:
		_js = SpyJSBridgeWrapper.new()
		var context: String = "Options " + str(features)
		var menu: CanvasLayer = await _open_options(features)
		_assert_no_js(menu, context + " open")

		menu._on_options_back_button_pressed()
		await wait_process_frames(1)

		assert_false(is_instance_valid(menu), context + ": Back closes Options")
		assert_eq(_js.eval_calls, [] as Array[String], context + ": no eval() on Back")
		assert_eq(_js.window, {"is_mock": true}, context + ": window untouched on Back")


## TBG-06 | Options clean-up and overlay hide do nothing without "ci"
func test_tbg_06_options_cleanup_needs_ci() -> void:
	var menu: CanvasLayer = await _open_options(PLAYER_BUILD)
	_prefill_window(menu, OPTIONS_CALLBACKS)

	menu._unset_options_menu_window_callbacks()
	menu._hide_web_overlays()

	_assert_window_untouched(OPTIONS_CALLBACKS, "Options clean-up without ci")
	assert_eq(_js.eval_calls, [] as Array[String], "No hide eval() without ci")


# ==========================================
# GAMEPLAY
# ==========================================


## TBG-07 | Gameplay, test build: registers its three callbacks and shows its overlays
func test_tbg_07_gameplay_test_build_registers_and_shows() -> void:
	var menu: Control = await _open_gameplay(TEST_BUILD)

	_assert_registered(menu, GAMEPLAY_HANDLERS, "Gameplay test build")
	_assert_shown(GAMEPLAY_OVERLAY_IDS, "Gameplay test build")
	assert_eq(menu.js_window, _js.window, "js_window stored")


## TBG-08 | Gameplay, player and benchmark builds: no callbacks and no eval(), also on Back
func test_tbg_08_gameplay_player_and_benchmark_builds_touch_no_js() -> void:
	for features: Array[String] in [PLAYER_BUILD, BENCHMARK_BUILD]:
		_js = SpyJSBridgeWrapper.new()
		var context: String = "Gameplay " + str(features)
		var menu: Control = await _open_gameplay(features)
		_assert_no_js(menu, context + " open")

		menu._on_gameplay_back_button_pressed()
		await wait_process_frames(1)

		assert_false(is_instance_valid(menu), context + ": Back closes Gameplay")
		assert_eq(_js.eval_calls, [] as Array[String], context + ": no eval() on Back")
		assert_eq(_js.window, {"is_mock": true}, context + ": window untouched on Back")


## TBG-09 | Gameplay clean-up does nothing without "ci"
func test_tbg_09_gameplay_cleanup_needs_ci() -> void:
	var menu: Control = await _open_gameplay(PLAYER_BUILD)
	_prefill_window(menu, GAMEPLAY_CALLBACKS)

	menu._unset_gameplay_settings_window_callbacks()

	_assert_window_untouched(GAMEPLAY_CALLBACKS, "Gameplay clean-up without ci")


# ==========================================
# ADVANCED
# ==========================================


## TBG-10 | Advanced, test build: registers its four callbacks and shows its overlays
func test_tbg_10_advanced_test_build_registers_and_shows() -> void:
	var menu: Control = await _open_advanced(TEST_BUILD)

	_assert_registered(menu, ADVANCED_HANDLERS, "Advanced test build")
	_assert_shown(ADVANCED_OVERLAY_IDS, "Advanced test build")
	assert_eq(menu.js_window, _js.window, "js_window stored")


## TBG-11 | Advanced, player and benchmark builds: no callbacks and no eval() on open, FPS
## toggle, Reset or Back; the settings themselves still change
func test_tbg_11_advanced_player_and_benchmark_builds_touch_no_js() -> void:
	for features: Array[String] in [PLAYER_BUILD, BENCHMARK_BUILD]:
		_js = SpyJSBridgeWrapper.new()
		var context: String = "Advanced " + str(features)
		var menu: Control = await _open_advanced(features)
		_assert_no_js(menu, context + " open")

		menu.fps_toggle.button_pressed = true  # emits toggled: the DOM sync path
		assert_true(Globals.settings.show_fps, context + ": FPS toggle still works")
		menu._on_advanced_reset_button_pressed()
		assert_false(Globals.settings.show_fps, context + ": Reset still works")
		assert_eq(_js.eval_calls, [] as Array[String], context + ": no FPS/Reset DOM sync")

		menu._on_advanced_back_button_pressed()
		await wait_process_frames(1)

		assert_false(is_instance_valid(menu), context + ": Back closes Advanced")
		assert_eq(_js.eval_calls, [] as Array[String], context + ": no eval() on Back")
		assert_eq(_js.window, {"is_mock": true}, context + ": window untouched on Back")


## TBG-12 | Advanced clean-up does nothing without "ci"
func test_tbg_12_advanced_cleanup_needs_ci() -> void:
	var menu: Control = await _open_advanced(PLAYER_BUILD)
	_prefill_window(menu, ADVANCED_CALLBACKS)
	menu._window_callback_owner_id = menu.get_instance_id()  # as if this menu registered them

	menu._unset_advanced_window_callbacks()

	_assert_window_untouched(ADVANCED_CALLBACKS, "Advanced clean-up without ci")


# ==========================================
# KEY MAPPING
# ==========================================


## TBG-13 | Key Mapping, test build: registers its callback and shows its Back overlay
func test_tbg_13_key_mapping_test_build_registers_and_shows() -> void:
	var menu: Control = await _open_key_mapping(TEST_BUILD)

	_assert_registered(menu, KEY_MAPPING_HANDLERS, "Key Mapping test build")
	_assert_shown(["controls-back-button"] as Array[String], "Key Mapping test build")
	assert_eq(menu.js_window, _js.window, "js_window stored")


## TBG-14 | Key Mapping, player and benchmark builds: no callback and no eval(), also on Back
func test_tbg_14_key_mapping_player_and_benchmark_builds_touch_no_js() -> void:
	for features: Array[String] in [PLAYER_BUILD, BENCHMARK_BUILD]:
		_js = SpyJSBridgeWrapper.new()
		var context: String = "Key Mapping " + str(features)
		var menu: Control = await _open_key_mapping(features)
		var root: Node = menu.owner
		_assert_no_js(menu, context + " open")

		menu._on_controls_back_button_pressed()
		await wait_process_frames(1)

		assert_false(is_instance_valid(root), context + ": Back closes Key Mapping")
		assert_eq(_js.eval_calls, [] as Array[String], context + ": no eval() on Back")
		assert_eq(_js.window, {"is_mock": true}, context + ": window untouched on Back")


## TBG-15 | Key Mapping clean-up does nothing without "ci"
func test_tbg_15_key_mapping_cleanup_needs_ci() -> void:
	var menu: Control = await _open_key_mapping(PLAYER_BUILD)
	_prefill_window(menu, KEY_MAPPING_CALLBACKS)
	menu._window_callback_owner_id = menu.get_instance_id()  # as if this menu registered it

	menu._unset_key_mapping_window_callbacks()

	_assert_window_untouched(KEY_MAPPING_CALLBACKS, "Key Mapping clean-up without ci")
