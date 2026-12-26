## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_menu_window_callbacks.gd
##
## WCB: menus clear their `window.*` callbacks when freed (#1166).
##
## Options and Key Mapping use wrapper doubles, so they run their real web paths here. The Main
## and Pause tests inject the `window` Dictionary that _ready() would store in a web test build,
## and mark the menu as one (_as_test_build()), because their clean-up only touches `window`
## with both "web" and "ci" (#1192). Their web registration through the wrappers is covered by
## WWR-01/08 (test_web_wrapper_routing.gd) and CTG-02/08 (test_core_web_test_build_gate.gd).

extends "res://addons/gut/test.gd"

const MAIN_MENU_SCENE: String = "res://scenes/main_menu.tscn"
const OPTIONS_CALLBACKS: Array[String] = [
	"optionsBackPressed", "controlsPressed", "audioPressed", "advancedPressed", "gameplayPressed"
]
const MAIN_CALLBACKS: Array[String] = ["startPressed", "optionsPressed", "quitPressed"]
const PAUSE_CALLBACKS: Array[String] = [
	"togglePause", "mainMenuPressed", "resumePressed", "pauseOptionsPressed"
]

## Shared fake JS `window`. Non-empty, so `if js_window:` is true.
var _window: Dictionary


func before_each() -> void:
	Globals.hidden_menus.clear()
	_window = {"is_valid_mock": true}


func after_each() -> void:
	Globals.hidden_menus.clear()
	Globals.options_open = false
	Globals.options_instance = null
	get_tree().paused = false


# ==============================================================================
# HELPERS
# ==============================================================================


## Injects OS/JS wrapper doubles into a menu that supports them, before _ready() runs.
## [param callback] is what create_callback() returns, so tests can tell instances apart.
func _inject_wrappers(menu: Node, on_web: bool, callback: String = "mock_callback") -> void:
	var mock_os: Variant = double(OSWrapper).new()
	stub(mock_os, "has_feature").to_return(on_web)
	var mock_js: Variant = double(JavaScriptBridgeWrapper).new()
	stub(mock_js, "get_interface").to_return(_window)
	stub(mock_js, "create_callback").to_return(callback)
	menu.os_wrapper = mock_os
	menu.js_bridge_wrapper = mock_js


## Makes an already-added Main or Pause menu report a web test build ("web" + "ci"), so its
## clean-up treats the injected `window` as its own. Set after _ready(), so nothing registers.
func _as_test_build(menu: Node) -> void:
	var mock_os: Variant = double(OSWrapper).new()
	stub(mock_os, "has_feature").to_return(true)
	menu.os_wrapper = mock_os


func _add_options(on_web: bool = true) -> CanvasLayer:
	var menu: CanvasLayer = load(GamePaths.OPTIONS_MENU_SCENE).instantiate()
	_inject_wrappers(menu, on_web)
	add_child_autofree(menu)
	return menu


## Returns the key_mapping.gd node; its scene root (a CanvasLayer) is menu.owner.
func _add_key_mapping(on_web: bool = true, callback: String = "mock_callback") -> Control:
	var menu: Control = GutTestHelper.key_mapping_menu_of(
		load(GamePaths.KEY_MAPPING_SCENE).instantiate()
	)
	_inject_wrappers(menu, on_web, callback)
	add_child_autofree(menu.owner)
	return menu


## Removes a menu from the tree, which runs its exit handling like a scene change does.
## Key Mapping's scene root (menu.owner, a CanvasLayer) is removed, not just its menu node.
## Waits a frame first, so the focus calls the menu deferred in _ready() run while it's
## still in the tree.
func _exit(menu: Node) -> void:
	await get_tree().process_frame
	var node: Node = menu.owner if menu.owner is CanvasLayer else menu
	node.get_parent().remove_child(node)


func _assert_window_values(names: Array[String], expected: Variant, context: String) -> void:
	for callback_name: String in names:
		assert_eq(_window.get(callback_name, "missing"), expected, context + ": " + callback_name)


## Every eval() code string sent through a menu's JS bridge double, oldest first.
func _eval_codes(menu: Node) -> Array[String]:
	var codes: Array[String] = []
	var bridge: Variant = menu.js_bridge_wrapper
	for i: int in get_call_count(bridge, "eval"):
		codes.append(get_call_parameters(bridge, "eval", i)[0])
	return codes


## Puts registered-looking callbacks on the fake window, as Main/Pause _ready() would in a web
## test build.
func _fill_window(names: Array[String]) -> void:
	for callback_name: String in names:
		_window[callback_name] = "registered"


# ==============================================================================
# OPTIONS MENU
# ==============================================================================


## WCB-01 | Freeing Options clears its five callbacks and drops the stored refs
func test_wcb_01_options_exit_clears_callbacks() -> void:
	var menu: CanvasLayer = _add_options()
	_assert_window_values(OPTIONS_CALLBACKS, "mock_callback", "Registered on web")

	await _exit(menu)

	_assert_window_values(OPTIONS_CALLBACKS, null, "Cleared on exit")
	# The exit can run inside one of these callbacks, so the refs outlive the current call.
	assert_eq(menu._options_back_button_pressed_cb, "mock_callback", "Ref kept this frame")
	await get_tree().process_frame
	assert_null(menu._options_back_button_pressed_cb)
	assert_null(menu._controls_pressed_cb)
	assert_null(menu._audio_pressed_cb)
	assert_null(menu._advanced_pressed_cb)
	assert_null(menu._gameplay_settings_pressed_cb)


## WCB-02 | Options Back clears the callbacks straight away, before the deferred free
func test_wcb_02_options_back_clears_callbacks_immediately() -> void:
	var menu: CanvasLayer = _add_options()

	menu._on_options_back_button_pressed()

	assert_true(menu.is_queued_for_deletion())
	_assert_window_values(OPTIONS_CALLBACKS, null, "Cleared on Back")


## WCB-03 | Reopening Options straight after Back keeps the new instance's callbacks
func test_wcb_03_options_reopened_after_back_keeps_new_callbacks() -> void:
	var old_menu: CanvasLayer = _add_options()
	old_menu._on_options_back_button_pressed()  # queue_free(): still in the tree this frame
	_add_options()  # the new instance registers before the old one is freed

	await get_tree().process_frame  # the old instance's _exit_tree() runs now

	assert_false(is_instance_valid(old_menu), "Old Options instance was freed")
	_assert_window_values(OPTIONS_CALLBACKS, "mock_callback", "New instance keeps its callbacks")


## WCB-04 | Off web: freeing Options touches no window and drops the refs
func test_wcb_04_options_off_web_no_window_changes() -> void:
	var menu: CanvasLayer = _add_options(false)
	menu.js_window = _window  # even if a window were set, the web check comes first
	_window["optionsBackPressed"] = "untouched"

	await _exit(menu)

	assert_eq(_window["optionsBackPressed"], "untouched")
	assert_false(_window.has("audioPressed"), "No window keys are written off web")
	await get_tree().process_frame
	assert_null(menu._options_back_button_pressed_cb)


## WCB-05 | Options cleanup is safe to call twice
func test_wcb_05_options_cleanup_twice_is_safe() -> void:
	var menu: CanvasLayer = _add_options()

	menu._unset_options_menu_window_callbacks()
	menu._unset_options_menu_window_callbacks()
	await get_tree().process_frame

	_assert_window_values(OPTIONS_CALLBACKS, null, "Still cleared")
	assert_null(menu._audio_pressed_cb)


## WCB-18 | Options reopened through Globals.load_options() in the same frame as Back: the old
## instance's tree_exited handler must not pop the new instance's parent or clear its state
func test_wcb_18_old_options_exit_keeps_reopened_options_tracked() -> void:
	var main_panel: Panel = Panel.new()
	main_panel.name = "Panel"
	add_child_autofree(main_panel)
	Globals.load_options(main_panel)
	var old_options: CanvasLayer = Globals.options_instance
	await get_tree().process_frame  # let _ready()'s deferred focus calls run

	old_options._on_options_back_button_pressed()  # queue_free(): exits at end of frame
	Globals.load_options(main_panel)  # reopened in the same frame
	var new_options: CanvasLayer = Globals.options_instance
	await get_tree().process_frame  # the old instance leaves the tree now

	assert_false(is_instance_valid(old_options), "Old Options was freed")
	assert_eq(Globals.options_instance, new_options, "Reopened Options is still tracked")
	assert_true(Globals.options_open, "Options is still open")
	assert_eq(Globals.hidden_menus, [main_panel], "The parent is still on the stack")
	assert_false(main_panel.visible, "The parent stays hidden while Options is open")

	new_options._on_options_back_button_pressed()

	assert_true(main_panel.visible, "The reopened Options' Back restores its parent")
	assert_eq(Globals.hidden_menus.size(), 0)
	await get_tree().process_frame


## WCB-19 | Options cleanup with no window still drops all five refs, one frame later
func test_wcb_19_options_missing_window_still_drops_refs() -> void:
	var menu: CanvasLayer = _add_options()
	menu.js_window = null

	menu._unset_options_menu_window_callbacks()

	assert_eq(menu._audio_pressed_cb, "mock_callback", "Active callback survives this call")
	await get_tree().process_frame
	assert_null(menu._options_back_button_pressed_cb)
	assert_null(menu._controls_pressed_cb)
	assert_null(menu._audio_pressed_cb)
	assert_null(menu._advanced_pressed_cb)
	assert_null(menu._gameplay_settings_pressed_cb)

## WCB-20 | Options' deferred ref drop doesn't touch callbacks registered after its cleanup
func test_wcb_20_options_deferred_cleanup_keeps_later_registration() -> void:
	var menu: CanvasLayer = _add_options()
	menu._unset_options_menu_window_callbacks()
	for callback_name: String in OPTIONS_CALLBACKS:
		_window[callback_name] = "replacement_" + callback_name

	await get_tree().process_frame

	assert_null(menu._audio_pressed_cb, "Old references were released")
	for callback_name: String in OPTIONS_CALLBACKS:
		assert_eq(_window[callback_name], "replacement_" + callback_name)

## WCB-21 | A tracked Options that is out of the tree counts as exited: the exit handler restores
## only the top parent and resets the Options state
func test_wcb_21_options_exit_with_detached_instance_restores_top_parent() -> void:
	var outer: Panel = Panel.new()
	var parent: Panel = Panel.new()
	add_child_autofree(outer)
	add_child_autofree(parent)
	outer.hide()
	parent.hide()
	Globals.hidden_menus.assign([outer, parent])
	var detached: CanvasLayer = CanvasLayer.new()
	autofree(detached)
	Globals.options_instance = detached
	Globals.options_open = true

	Globals._on_options_exited_unexpectedly()

	assert_true(parent.visible)
	assert_false(outer.visible, "Only the immediate parent is restored")
	assert_eq(Globals.hidden_menus, [outer])
	assert_false(Globals.options_open)
	assert_null(Globals.options_instance)


# ==============================================================================
# KEY MAPPING
# ==============================================================================


## WCB-06 | Key Mapping Back clears controlsBackPressed
func test_wcb_06_key_mapping_back_clears_callback() -> void:
	var menu: Control = _add_key_mapping()
	assert_eq(_window.get("controlsBackPressed"), "mock_callback", "Registered on web")

	menu._on_controls_back_button_pressed()

	assert_null(_window["controlsBackPressed"])
	# Back runs inside this callback when pressed from JS: the ref must outlive the call.
	assert_eq(menu._controls_back_button_pressed_cb, "mock_callback", "Ref kept this frame")


## WCB-07 | Unexpected Key Mapping exit (no Back) clears controlsBackPressed
func test_wcb_07_key_mapping_unexpected_exit_clears_callback() -> void:
	var menu: Control = _add_key_mapping()

	await _exit(menu)

	assert_false(menu._intentional_exit, "Exit did not go through Back")
	assert_null(_window["controlsBackPressed"])
	await get_tree().process_frame
	assert_null(menu._controls_back_button_pressed_cb)


## WCB-08 | Key Mapping reopened in the same frame as Back keeps the new instance's callback
func test_wcb_08_key_mapping_reopened_after_back_keeps_new_callback() -> void:
	var old_menu: Control = _add_key_mapping()
	old_menu._on_controls_back_button_pressed()  # clears now, frees at end of frame
	var new_menu: Control = _add_key_mapping()
	assert_eq(_window["controlsBackPressed"], "mock_callback", "New instance registered")

	await get_tree().process_frame  # the old instance's _exit_tree() runs now

	assert_false(is_instance_valid(old_menu), "Old Key Mapping instance was freed")
	assert_eq(_window["controlsBackPressed"], "mock_callback", "Old exit kept the new callback")
	assert_eq(new_menu._controls_back_button_pressed_cb, "mock_callback")


## WCB-16 | Two Key Mappings open (Controls pressed twice): the older one's exit keeps the newer
## one's callback, and the newer one's exit still clears it
func test_wcb_16_key_mapping_older_exit_keeps_newer_callback() -> void:
	var older: Control = _add_key_mapping(true, "cb_older")
	var newer: Control = _add_key_mapping(true, "cb_newer")
	assert_eq(_window["controlsBackPressed"], "cb_newer", "The newer instance owns the slot")

	await _exit(older)

	assert_eq(_window["controlsBackPressed"], "cb_newer", "Older exit kept the newer callback")
	await get_tree().process_frame
	assert_null(older._controls_back_button_pressed_cb, "Older instance released its own ref")
	assert_eq(newer._controls_back_button_pressed_cb, "cb_newer")

	await _exit(newer)

	assert_null(_window["controlsBackPressed"], "The owner still clears the slot")


## WCB-17 | Two Key Mappings open: the older one's Back keeps the newer one's callback
func test_wcb_17_key_mapping_older_back_keeps_newer_callback() -> void:
	var older: Control = _add_key_mapping(true, "cb_older")
	_add_key_mapping(true, "cb_newer")

	older._on_controls_back_button_pressed()

	assert_eq(_window["controlsBackPressed"], "cb_newer", "Older Back kept the newer callback")
	for code: String in _eval_codes(older):
		assert_false(
			code.contains("getElementById('controls-back-button').style.display = 'none'"),
			"Older Back must leave the shared Back button shown for the newer instance"
		)


## WCB-09 | Off web: freeing Key Mapping touches no window
func test_wcb_09_key_mapping_off_web_no_window_changes() -> void:
	var menu: Control = _add_key_mapping(false)
	menu.js_window = _window
	_window["controlsBackPressed"] = "untouched"

	await _exit(menu)

	assert_eq(_window["controlsBackPressed"], "untouched")
	await get_tree().process_frame
	assert_null(menu._controls_back_button_pressed_cb)


## WCB-10 | Key Mapping cleanup is safe to call twice
func test_wcb_10_key_mapping_cleanup_twice_is_safe() -> void:
	var menu: Control = _add_key_mapping()

	menu._unset_key_mapping_window_callbacks()
	menu._unset_key_mapping_window_callbacks()
	await get_tree().process_frame

	assert_null(_window["controlsBackPressed"])
	assert_null(menu._controls_back_button_pressed_cb)


## WCB-22 | Key Mapping cleanup run twice, then a newer Key Mapping registers: the newer one keeps
## and later clears its slot
func test_wcb_22_key_mapping_repeated_cleanup_keeps_later_owner() -> void:
	var older: Control = _add_key_mapping(true, "older_callback")
	older._unset_key_mapping_window_callbacks()
	older._unset_key_mapping_window_callbacks()
	var newer: Control = _add_key_mapping(true, "newer_callback")

	await get_tree().process_frame

	assert_null(older._controls_back_button_pressed_cb)
	assert_eq(_window["controlsBackPressed"], "newer_callback")
	assert_eq(newer._controls_back_button_pressed_cb, "newer_callback")
	await _exit(newer)
	assert_null(_window["controlsBackPressed"], "The replacement still owns and clears its slot")


# ==============================================================================
# MAIN MENU
# ==============================================================================


## WCB-11 | Freeing the main menu clears its three callbacks and drops the stored refs
func test_wcb_11_main_menu_exit_clears_callbacks() -> void:
	var menu: Control = load(MAIN_MENU_SCENE).instantiate()
	add_child_autofree(menu)
	_as_test_build(menu)
	menu._js_window = _window  # what _ready() stores in a web test build
	_fill_window(MAIN_CALLBACKS)
	_window["mainMenuReady"] = true
	# What _ready() stores in a web test build (elsewhere they stay null, proving nothing).
	menu._start_pressed_cb = "start_cb"
	menu._options_pressed_cb = "options_cb"
	menu._quit_pressed_cb = "quit_cb"

	await _exit(menu)

	_assert_window_values(MAIN_CALLBACKS, null, "Cleared on exit")
	assert_false(_window["mainMenuReady"], "Readiness cleared on exit")
	assert_eq(menu._start_pressed_cb, "start_cb", "Refs are kept until the current call returns")
	await get_tree().process_frame
	assert_null(menu._start_pressed_cb)
	assert_null(menu._options_pressed_cb)
	assert_null(menu._quit_pressed_cb)


## WCB-12 | Off web the main menu stores no window, so freeing it changes nothing
func test_wcb_12_main_menu_off_web_no_window_changes() -> void:
	var menu: Control = load(MAIN_MENU_SCENE).instantiate()
	add_child_autofree(menu)
	assert_null(menu._js_window, "No window is stored off web")

	await _exit(menu)
	menu._unset_main_menu_window_callbacks()  # twice is safe
	await get_tree().process_frame

	assert_null(menu._start_pressed_cb)


## WCB-13 | The old main menu's deferred cleanup doesn't touch a newer menu's callbacks:
## a new registration made after the old menu exits, but before its deferred ref drop runs,
## survives that drop. Real web registration is covered by PW-CB-01.
func test_wcb_13_old_main_menu_deferred_cleanup_keeps_new_callbacks() -> void:
	var old_menu: Control = load(MAIN_MENU_SCENE).instantiate()
	add_child_autofree(old_menu)
	_as_test_build(old_menu)
	old_menu._js_window = _window
	old_menu._start_pressed_cb = "old_start_cb"
	_fill_window(MAIN_CALLBACKS)
	await _exit(old_menu)  # Start Game: the scene change takes the old menu out of the tree
	assert_eq(old_menu._start_pressed_cb, "old_start_cb", "Old ref drop is still pending")

	# A newer main menu registers in the same frame (off web its _ready() can't, so write it).
	for callback_name: String in MAIN_CALLBACKS:
		_window[callback_name] = "new_" + callback_name
	await get_tree().process_frame  # the old menu's deferred ref drop runs now

	assert_null(old_menu._start_pressed_cb, "Old menu released its own ref")
	for callback_name: String in MAIN_CALLBACKS:
		assert_eq(_window[callback_name], "new_" + callback_name, "New callback kept")


## WCB-23 | Main menu cleanup with no window still drops the seeded refs, one frame later
func test_wcb_23_main_menu_missing_window_still_drops_refs() -> void:
	var menu: Control = load(MAIN_MENU_SCENE).instantiate()
	add_child_autofree(menu)
	menu._start_pressed_cb = "active_start"
	menu._options_pressed_cb = "active_options"
	menu._quit_pressed_cb = "active_quit"
	menu._js_window = null

	menu._unset_main_menu_window_callbacks()

	assert_eq(menu._start_pressed_cb, "active_start")
	await get_tree().process_frame
	assert_null(menu._start_pressed_cb)
	assert_null(menu._options_pressed_cb)
	assert_null(menu._quit_pressed_cb)


# ==============================================================================
# PAUSE MENU
# ==============================================================================


## WCB-14 | Freeing the pause menu clears its four callbacks and drops the stored refs
func test_wcb_14_pause_menu_exit_clears_callbacks() -> void:
	var menu: CanvasLayer = load(GamePaths.PAUSE_MENU_SCENE).instantiate()
	add_child_autofree(menu)
	_as_test_build(menu)
	menu._js_window = _window
	_fill_window(PAUSE_CALLBACKS)
	# What _ready() stores in a web test build (elsewhere they stay null, proving nothing).
	menu._toggle_pause_cb = "toggle_cb"
	menu._back_to_main_cb = "back_cb"
	menu._resume_cb = "resume_cb"
	menu._options_cb = "options_cb"

	await _exit(menu)

	_assert_window_values(PAUSE_CALLBACKS, null, "Cleared on exit")
	assert_eq(menu._toggle_pause_cb, "toggle_cb", "Refs are kept until the current call returns")
	await get_tree().process_frame
	assert_null(menu._toggle_pause_cb)
	assert_null(menu._back_to_main_cb)
	assert_null(menu._resume_cb)
	assert_null(menu._options_cb)


## WCB-15 | Off web the pause menu stores no window; its cleanup is safe to call twice
func test_wcb_15_pause_menu_off_web_and_twice_is_safe() -> void:
	var menu: CanvasLayer = load(GamePaths.PAUSE_MENU_SCENE).instantiate()
	add_child_autofree(menu)
	assert_null(menu._js_window, "No window is stored off web")

	await _exit(menu)
	menu._unset_pause_menu_window_callbacks()
	await get_tree().process_frame

	assert_null(menu._toggle_pause_cb)


## WCB-24 | Pause cleanup runs in _exit_tree(), inside the Main Menu callback when the scene change
## takes Pause out of the tree; its deferred ref drop keeps callbacks registered afterwards
func test_wcb_24_pause_deferred_cleanup_keeps_later_registration() -> void:
	var menu: CanvasLayer = load(GamePaths.PAUSE_MENU_SCENE).instantiate()
	add_child_autofree(menu)
	_as_test_build(menu)
	menu._js_window = _window
	_fill_window(PAUSE_CALLBACKS)
	menu._resume_cb = "active_resume"

	menu._unset_pause_menu_window_callbacks()

	_assert_window_values(PAUSE_CALLBACKS, null, "Detached immediately")
	assert_eq(menu._resume_cb, "active_resume", "Active callback survives this call")
	for callback_name: String in PAUSE_CALLBACKS:
		_window[callback_name] = "replacement_" + callback_name
	await get_tree().process_frame

	assert_null(menu._resume_cb)
	for callback_name: String in PAUSE_CALLBACKS:
		assert_eq(_window[callback_name], "replacement_" + callback_name)
