## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_web_wrapper_routing.gd
##
## WWR: the web checks and JS calls in Main Menu, Pause Menu, Loading Screen and Globals go
## through OSWrapper and JavaScriptBridgeWrapper (#1186), so both branches run on desktop with
## wrapper doubles. One section per row of the #1186 table.

extends GutTest

const MAIN_MENU_SCENE: String = "res://scenes/main_menu.tscn"
const LOADING_SCREEN_SCRIPT: String = "res://scripts/ui/screens/loading_screen.gd"
const GlobalsScript = preload("res://scripts/core/globals.gd")

## The resource Globals._ready() loads. load() returns the cached copy, which is also the live
## Globals.settings, so tests must not change it through _ready() (see _run_globals_ready()).
const SETTINGS_RESOURCE: String = "res://config_resources/default_settings.tres"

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
## Unit tests run on source without the injected production salt.
const DEV_SALT: String = "CI_INJECT_" + "SALT_HERE"

## Fake JS `window`: a non-empty Dictionary when present, null when unavailable.
var _window: Variant
## Globals partial double for the Globals sections; null elsewhere.
var _globals: Variant


func before_each() -> void:
	_window = {"is_valid_mock": true}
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


## An OSWrapper double whose has_feature() reports [param on_web] for every feature, so "web"
## also comes with "ci": the web cases here run as a web test build. The web-without-"ci"
## cases (player and benchmark builds) are in test_core_web_test_build_gate.gd (#1192).
func _os_double(on_web: bool) -> Variant:
	var mock_os: Variant = double(OSWrapper).new()
	stub(mock_os, "has_feature").to_return(on_web)
	stub(mock_os, "is_userfs_persistent").to_return(true)
	return mock_os


## A JavaScriptBridgeWrapper double that hands out the fake window. Each callback it creates
## is tagged with its target method (see [method _tag_callback]), so a callback put on the
## wrong window property fails the checks.
func _js_double() -> Variant:
	var mock_js: Variant = double(JavaScriptBridgeWrapper).new()
	stub(mock_js, "get_interface").to_return(_window)
	stub(mock_js, "create_callback").to_call(_tag_callback)
	stub(mock_js, "eval").to_return(null)
	return mock_js


## What the bridge double's create_callback() returns: "cb:" plus the target method name.
func _tag_callback(callable: Callable) -> String:
	return "cb:" + String(callable.get_method())


## Injects both doubles into [param node] (before _ready() when it isn't in the tree yet).
func _inject(node: Object, on_web: bool) -> void:
	node.os_wrapper = _os_double(on_web)
	node.js_bridge_wrapper = _js_double()


## Every eval() code string sent through [param bridge], oldest first.
func _eval_codes(bridge: Variant) -> Array[String]:
	var codes: Array[String] = []
	for i: int in get_call_count(bridge, "eval"):
		codes.append(get_call_parameters(bridge, "eval", i)[0])
	return codes


## Method names of every Callable passed to create_callback(), oldest first.
func _callback_methods(bridge: Variant) -> Array[String]:
	var methods: Array[String] = []
	for i: int in get_call_count(bridge, "create_callback"):
		var callable: Callable = get_call_parameters(bridge, "create_callback", i)[0]
		methods.append(String(callable.get_method()))
	return methods


## Checks the registration a menu's _ready() makes on web.
## [param expected] maps each window property to the menu method its callback calls. Each
## property must hold the callback created for its own method, not just any callback.
func _assert_registered(menu: Node, expected: Dictionary) -> void:
	var bridge: Variant = menu.js_bridge_wrapper
	assert_called(menu.os_wrapper, "has_feature", ["web"])
	assert_called(bridge, "get_interface", ["window"])
	assert_eq(_callback_methods(bridge), Array(expected.values(), TYPE_STRING, "", null))
	for callback_name: String in expected:
		assert_eq(
			_window.get(callback_name, "missing"),
			"cb:" + expected[callback_name],
			callback_name + " holds the callback for " + expected[callback_name]
		)
	for i: int in get_call_count(bridge, "create_callback"):
		var callable: Callable = get_call_parameters(bridge, "create_callback", i)[0]
		assert_eq(callable.get_object(), menu, "Callback targets this menu")


## Checks that a menu's _ready() off web touched neither the bridge nor the window.
func _assert_nothing_registered(menu: Node, names: Array) -> void:
	assert_called(menu.os_wrapper, "has_feature", ["web"])
	assert_not_called(menu.js_bridge_wrapper, "get_interface")
	assert_not_called(menu.js_bridge_wrapper, "create_callback")
	assert_null(menu._js_window, "No window is stored off web")
	for callback_name: String in names:
		assert_false(_window.has(callback_name), callback_name + " not registered")


## A web menu can start even if the bridge cannot provide a window.
func _assert_missing_window_skips_registration(menu: Node) -> void:
	assert_called(menu.js_bridge_wrapper, "get_interface", ["window"])
	assert_not_called(menu.js_bridge_wrapper, "create_callback")
	assert_null(menu._js_window)


func _add_main_menu(on_web: bool) -> Control:
	var menu: Control = load(MAIN_MENU_SCENE).instantiate()
	_inject(menu, on_web)
	add_child_autofree(menu)
	return menu


func _add_pause_menu(on_web: bool) -> CanvasLayer:
	var menu: CanvasLayer = load(GamePaths.PAUSE_MENU_SCENE).instantiate()
	_inject(menu, on_web)
	add_child_autofree(menu)
	return menu


## A Globals partial double outside the tree, with disk I/O and logging stubbed out.
func _make_globals(on_web: bool) -> Variant:
	var globals: Variant = partial_double(GlobalsScript).new()
	autofree(globals)
	stub(globals, "_load_settings").to_do_nothing()
	stub(globals, "_save_settings").to_do_nothing()
	stub(globals, "log_message").to_do_nothing()
	_inject(globals, on_web)
	return globals


## Runs _globals._ready() without changing the shared settings or settings.cfg.
## With enable_debug_logging on, _ready() sets the shared resource to DEBUG, and the live
## Globals observer then saves that to disk. It is turned off for the call, then restored;
## the live Globals' load guard keeps both of those writes from being saved or logged.
func _run_globals_ready() -> void:
	var shared: GameSettingsResource = load(SETTINGS_RESOURCE)
	var debug_logging: bool = shared.enable_debug_logging
	var log_level: int = shared.current_log_level
	_set_shared_debug_logging(shared, false)

	_globals._ready()

	_set_shared_debug_logging(shared, debug_logging)
	assert_eq(shared.current_log_level, log_level, "Shared log level unchanged")


## Sets enable_debug_logging on the shared resource while the live Globals skips saving.
func _set_shared_debug_logging(shared: GameSettingsResource, enabled: bool) -> void:
	var was_loading: bool = Globals._is_loading_settings
	Globals._is_loading_settings = true
	shared.enable_debug_logging = enabled
	Globals._is_loading_settings = was_loading


# ==============================================================================
# MAIN MENU: JS callbacks for Playwright (row 1)
# ==============================================================================


## WWR-01 | Web: the main menu registers startPressed, optionsPressed and quitPressed
func test_wwr_01_main_menu_web_registers_callbacks() -> void:
	var menu: Control = _add_main_menu(true)

	_assert_registered(menu, MAIN_CALLBACKS)
	assert_eq(menu._js_window, _window, "Window is stored for cleanup")
	assert_eq(menu._start_pressed_cb, "cb:_on_start_pressed")
	assert_eq(menu._options_pressed_cb, "cb:_on_options_button_pressed")
	assert_eq(menu._quit_pressed_cb, "cb:_on_quit_pressed")
	assert_eq(_window.get("mainMenuReady"), true, "Web tests can wait for menu initialization")


## WWR-02 | Off web: the main menu registers nothing
func test_wwr_02_main_menu_off_web_registers_nothing() -> void:
	var menu: Control = _add_main_menu(false)

	_assert_nothing_registered(menu, MAIN_CALLBACKS.keys())
	assert_null(menu._start_pressed_cb)
	assert_false(_window.has("mainMenuReady"), "Desktop does not publish browser test readiness")


## WWR-20 | Web, no `window` interface: the main menu registers nothing and stores no window
func test_wwr_20_main_menu_web_missing_window_skips_registration() -> void:
	_window = null

	var menu: Control = _add_main_menu(true)

	_assert_missing_window_skips_registration(menu)


# ==============================================================================
# MAIN MENU: music starts on the first input (row 2)
# ==============================================================================


## WWR-03 | Web: the first input starts the menu music when it isn't playing
func test_wwr_03_main_menu_web_first_input_starts_music() -> void:
	var menu: Control = _add_main_menu(true)
	menu.background_music.stop()
	assert_false(menu.background_music.playing, "Precondition: music stopped")

	menu._input(InputEventMouseButton.new())

	assert_true(menu.background_music.playing, "Music started on the first input")


## WWR-04 | Off web: input doesn't start the menu music
func test_wwr_04_main_menu_off_web_input_keeps_music_stopped() -> void:
	var menu: Control = _add_main_menu(false)
	menu.background_music.stop()

	menu._input(InputEventMouseButton.new())

	assert_false(menu.background_music.playing, "Music not started off web")


# ==============================================================================
# MAIN MENU: itch.io quit redirect (row 3)
# ==============================================================================


## WWR-05 | Web: quitting hides the open dialog and schedules the itch.io redirect in JS after
## audio_flush_delay ms. The handler returns without suspending: the web branch has no await,
## so it never reaches the native quit timer or get_tree().quit().
func test_wwr_05_main_menu_web_quit_redirects_to_itch(
	params: Array = use_parameters([[0.0, 0], [0.25, 250], [0.12575, 125]])  # int() drops the fraction: 125.75 -> 125
) -> void:
	var menu: Control = _add_main_menu(true)
	menu.bypass_quit_for_testing = false
	menu.audio_flush_delay = params[0]
	menu.quit_dialog.show()
	assert_true(menu.quit_dialog.visible, "Precondition: dialog open")

	var pending: Variant = menu.call("_on_quit_dialog_confirmed")

	assert_null(pending, "Web quit doesn't wait on the native quit timer")
	assert_eq(_eval_codes(menu.js_bridge_wrapper), [ITCH_REDIRECT_JS % params[1]])
	assert_false(menu.quit_dialog.visible, "Dialog hidden right away")


## WWR-06 | Off web: quitting sends nothing to JS and takes the native path, which waits on
## the audio_flush_delay timer before get_tree().quit(). A call that stops at an await returns
## a pending GDScriptFunctionState, so that proves the timer was scheduled. Reaching quit()
## would end the test run, so the delay is set far beyond the run.
func test_wwr_06_main_menu_off_web_quit_schedules_native_quit() -> void:
	var menu: Control = _add_main_menu(false)
	menu.bypass_quit_for_testing = false
	menu.audio_flush_delay = 1.0e9

	var pending: Variant = menu.call("_on_quit_dialog_confirmed")

	assert_true(pending is Object, "Native quit is waiting on its timer")
	if pending is Object:
		assert_eq(pending.get_class(), "GDScriptFunctionState")
		assert_true(pending.is_valid(), "Still pending: quit() not reached yet")
	assert_not_called(menu.js_bridge_wrapper, "eval")
	assert_called(menu.os_wrapper, "has_feature", ["web"])


## WWR-07 | The quit bypass still returns before the web check (tests rely on it)
func test_wwr_07_main_menu_quit_bypass_skips_platform_paths() -> void:
	var menu: Control = _add_main_menu(true)
	menu.bypass_quit_for_testing = true
	menu._on_quit_dialog_confirmed()
	assert_not_called(menu.js_bridge_wrapper, "eval")


# ==============================================================================
# PAUSE MENU: JS callbacks for Playwright (row 4)
# ==============================================================================


## WWR-08 | Web: the pause menu registers its four callbacks
func test_wwr_08_pause_menu_web_registers_callbacks() -> void:
	var menu: CanvasLayer = _add_pause_menu(true)

	_assert_registered(menu, PAUSE_CALLBACKS)
	assert_eq(menu._js_window, _window, "Window is stored for cleanup")
	assert_eq(menu._toggle_pause_cb, "cb:_on_js_toggle_pause")
	assert_eq(menu._back_to_main_cb, "cb:_on_back_to_main_button_pressed")
	assert_eq(menu._resume_cb, "cb:_on_resume_button_pressed")
	assert_eq(menu._options_cb, "cb:_on_options_button_pressed")


## WWR-09 | Off web: the pause menu registers nothing
func test_wwr_09_pause_menu_off_web_registers_nothing() -> void:
	var menu: CanvasLayer = _add_pause_menu(false)

	_assert_nothing_registered(menu, PAUSE_CALLBACKS.keys())
	assert_null(menu._toggle_pause_cb)


## WWR-21 | Web, no `window` interface: the pause menu registers nothing and stores no window
func test_wwr_21_pause_menu_web_missing_window_skips_registration() -> void:
	_window = null

	var menu: CanvasLayer = _add_pause_menu(true)

	_assert_missing_window_skips_registration(menu)


# ==============================================================================
# LOADING SCREEN: minimum load time (row 5)
# ==============================================================================


## WWR-10 | min_load_time is 0.3 s on web and 0.2 s off web
func test_wwr_10_loading_screen_min_load_time(
	params: Array = use_parameters([[true, 0.3], [false, 0.2]])
) -> void:
	var on_web: bool = params[0]
	var screen: Node = autofree(load(LOADING_SCREEN_SCRIPT).new())
	screen.os_wrapper = _os_double(on_web)

	screen._apply_platform_min_load_time()

	assert_almost_eq(screen.min_load_time, params[1], 0.0001)
	assert_called(screen.os_wrapper, "has_feature", ["web"])


## WWR-11 | _init() applies the platform time: a desktop run gets the off-web value
func test_wwr_11_loading_screen_init_uses_platform_time() -> void:
	var screen: Node = autofree(load(LOADING_SCREEN_SCRIPT).new())
	assert_almost_eq(screen.min_load_time, 0.2, 0.0001)


# ==============================================================================
# GLOBALS: startup state for Playwright (row 6)
# ==============================================================================


## WWR-12 | Web: startup sets window.godotInitialized, then window.currentLogLevel
func test_wwr_12_globals_web_startup_sets_window_state() -> void:
	_globals = _make_globals(true)

	_run_globals_ready()

	var level: String = JSON.stringify(_globals.settings.current_log_level)
	assert_eq(
		_eval_codes(_globals.js_bridge_wrapper),
		["window.godotInitialized = true", "window.currentLogLevel = " + level]
	)


## WWR-13 | Off web: startup makes no eval() calls
func test_wwr_13_globals_off_web_startup_no_eval() -> void:
	_globals = _make_globals(false)

	_run_globals_ready()

	assert_not_called(_globals.js_bridge_wrapper, "eval")
	assert_called(_globals.os_wrapper, "has_feature", ["web"])


## WWR-22 | Web: startup sends the saved log level (loaded before it is sent), then forwards
## later changes through the settings listener; changes made during a settings load are not sent
func test_wwr_22_globals_web_startup_publishes_loaded_log_level_then_observes_changes() -> void:
	_globals = _make_globals(true)
	var loaded_settings := GameSettingsResource.new()
	loaded_settings.current_log_level = Globals.LogLevel.ERROR
	stub(_globals, "_load_settings").to_call(
		func(_path: String) -> void: _globals.settings = loaded_settings
	)

	_run_globals_ready()

	# Bulk changes must not publish intermediate values to the browser.
	_globals._is_loading_settings = true
	loaded_settings.current_log_level = Globals.LogLevel.INFO
	_globals._is_loading_settings = false
	loaded_settings.current_log_level = Globals.LogLevel.WARNING

	assert_eq(
		_eval_codes(_globals.js_bridge_wrapper),
		[
			"window.godotInitialized = true",
			"window.currentLogLevel = " + JSON.stringify(Globals.LogLevel.ERROR),
			"window.currentLogLevel = " + JSON.stringify(Globals.LogLevel.WARNING),
		]
	)


# ==============================================================================
# GLOBALS: log level mirror for Playwright (row 7)
# ==============================================================================


## WWR-14 | Web: a log level change updates window.currentLogLevel
func test_wwr_14_globals_web_log_level_change_updates_window() -> void:
	_globals = _make_globals(true)
	_globals.settings = GameSettingsResource.new()

	_globals._on_setting_changed("current_log_level", Globals.LogLevel.WARNING)

	assert_eq(
		_eval_codes(_globals.js_bridge_wrapper),
		["window.currentLogLevel = " + JSON.stringify(Globals.LogLevel.WARNING)]
	)


## WWR-15 | Off web: a log level change makes no eval() calls
func test_wwr_15_globals_off_web_log_level_change_no_eval() -> void:
	_globals = _make_globals(false)
	_globals.settings = GameSettingsResource.new()

	_globals._on_setting_changed("current_log_level", Globals.LogLevel.WARNING)

	assert_not_called(_globals.js_bridge_wrapper, "eval")
	assert_called(_globals.os_wrapper, "has_feature", ["web"])


## WWR-16 | Web: other settings never touch window.currentLogLevel
func test_wwr_16_globals_web_other_setting_no_eval() -> void:
	_globals = _make_globals(true)
	_globals.settings = GameSettingsResource.new()

	_globals._on_setting_changed("difficulty", 1.5)

	assert_not_called(_globals.js_bridge_wrapper, "eval")


# ==============================================================================
# GLOBALS: settings encryption key (row 8)
# ==============================================================================


## WWR-17 | Web: the key is built from "web_fallback" (same key as before #1186)
func test_wwr_17_globals_web_key_uses_web_fallback() -> void:
	_globals = _make_globals(true)

	assert_eq(_globals._get_encryption_key(), ("web_fallback" + DEV_SALT).sha256_text())


## WWR-18 | Off web: the key is built from OS.get_unique_id() (same key as before #1186)
func test_wwr_18_globals_off_web_key_uses_device_id() -> void:
	_globals = _make_globals(false)

	var key: String = _globals._get_encryption_key()

	assert_eq(key, (OS.get_unique_id() + DEV_SALT).sha256_text())
	assert_ne(key, ("web_fallback" + DEV_SALT).sha256_text(), "Web and desktop keys differ")


## WWR-19 | os_wrapper is set before save_encryption_pass is initialized: member initializers
## run in order and _get_encryption_key() reads os_wrapper, so the key is the desktop one here.
func test_wwr_19_globals_key_initializer_sees_os_wrapper() -> void:
	var globals: Variant = autofree(GlobalsScript.new())
	assert_eq(globals.save_encryption_pass, (OS.get_unique_id() + DEV_SALT).sha256_text())
