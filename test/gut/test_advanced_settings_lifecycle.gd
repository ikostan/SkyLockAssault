# gdlint: disable=max-public-methods
## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_advanced_settings_lifecycle.gd
##
## ADV: Advanced Settings on SettingsMenuBase (#1182).
##
## ADV-01 to ADV-05: today's exit behavior (confirm-first point 2). Written against the old
##   advanced_settings.gd and kept unchanged for the SettingsMenuBase version, so both behave
##   the same: Options shown, focus back on its Advanced button, Advanced freed.
## ADV-06 to ADV-08: Back restores exactly one live menu (double press, Godot + JS Back,
##   freed entries).
## ADV-09: after Advanced leaves the tree, nothing it connected still targets it.
## ADV-10 to ADV-13: web overlays and window callbacks on open, on Back and on unexpected
##   exit, with OS / JS bridge doubles (js_window is a Dictionary double). The exit overlays
##   are checked by replaying the evals against a DOM double (_replay_dom()).
## ADV-14: a previous menu without an Advanced button logs a warning, not an engine error.
## ADV-15: shape of the refactor (extends SettingsMenuBase, dead code gone).
## ADV-16: Back clears the window callbacks at once, not when the menu is freed (#1282
##   review), so no log level, FPS or Reset call can reach the closing menu.
## ADV-17 / 18: an older Advanced leaving the tree (after Back, or unexpectedly) doesn't clear
##   the callbacks a newer Advanced registered (#1282 review).
## ADV-19: Back from the JS overlay clears the window slots but keeps the callback refs, so
##   no callback is freed during its own call.
## ADV-20: JS Back, then Advanced reopened before the old one is freed: the old menu's
##   teardown doesn't hide the new menu's overlay controls (#1282 review).
## ADV-21: overlay cleanup still runs on both exit paths when window is unavailable.
## ADV-22: a delayed Back from the closing menu leaves the reopened menu alone.
## ADV-23: detaching a live menu releases its callback references on either exit path.

extends "res://addons/gut/test.gd"

# ==========================================
# MOCKS
# ==========================================


## Reports a web test build ("web" and "ci", like Web_test and Web_thread_off), so the menu
## takes its test-only web paths off web (#1191).
class MockOSWrapper:
	extends OSWrapper

	func has_feature(feature: String) -> bool:
		return feature == "web" or feature == "ci"


## Records every eval(), returns a Dictionary as `window`, and returns the Callable itself as
## the "JS callback", so a test can call window.advancedBackPressed([]) like the page does.
class SpyJSBridgeWrapper:
	extends JavaScriptBridgeWrapper
	var eval_calls: Array[String] = []
	var window: Dictionary = {"is_mock": true}  # Non-empty, so `if js_window:` is true.
	var window_available: bool = true

	func eval(code: String, _global_exec: bool = false) -> Variant:
		eval_calls.append(code)
		return null

	func get_interface(_interface: String) -> Variant:
		return window if window_available else null

	func create_callback(callable: Callable) -> Variant:
		return callable


## Collects every logged line while it is added with OS.add_logger().
class LogCapture:
	extends Logger
	var lines: Array[String] = []
	var _mutex: Mutex = Mutex.new()

	func _log_message(message: String, _error: bool) -> void:
		_mutex.lock()
		lines.append(message)
		_mutex.unlock()

	func count_containing(text: String) -> int:
		_mutex.lock()
		var found: int = 0
		for line: String in lines:
			if line.contains(text):
				found += 1
		_mutex.unlock()
		return found


# ==========================================
# FIXTURE
# ==========================================

const ADVANCED_SCENE: String = "res://scenes/advanced_settings.tscn"
## Two frames: the deferred focus grab, then one full frame of processing.
const SETTLE_FRAMES: int = 2
## The four DOM overlay controls Advanced owns.
const ADVANCED_OVERLAY_IDS: Array[String] = [
	"log-level-select", "advanced-back-button", "advanced-reset-button", "fps-toggle"
]
## The five Options menu buttons in the HTML overlay (custom_shell.html, back_flow_test.py).
## Written out here, not taken from SettingsMenuBase, so the expectation is independent.
const OPTIONS_BUTTON_IDS: Array[String] = [
	"controls-button", "audio-button", "advanced-button", "gameplay-button", "options-back-button"
]
## The four window callbacks Advanced registers on web.
const ADVANCED_WINDOW_CALLBACKS: Array[String] = [
	"changeLogLevel", "toggleFps", "advancedBackPressed", "advancedResetPressed"
]

var _advanced: Control
var _js: SpyJSBridgeWrapper
var _log: LogCapture
var _orig_settings: GameSettingsResource
## Matches one DOM display statement: document.getElementById('<id>').style.display = '<value>'
var _display_regex: RegEx = RegEx.create_from_string(
	"document\\.getElementById\\('([^']*)'\\)\\.style\\.display\\s*=\\s*'([^']*)'"
)


func before_each() -> void:
	Globals.hidden_menus.clear()
	_orig_settings = Globals.settings
	Globals.settings = GameSettingsResource.new()  # Advanced reads log level and show_fps.
	_advanced = null
	_js = null
	_log = null


func after_each() -> void:
	if _log != null:
		OS.remove_logger(_log)
		_log = null
	if is_instance_valid(_advanced):
		_advanced.free()
	Globals.hidden_menus.clear()
	Globals.settings = _orig_settings
	await wait_process_frames(1)


## Opens Advanced. With on_web, the menu gets web wrappers that share one JS double. set() is
## used so the old script, whose js_window is typed JavaScriptObject, can still be loaded.
func _open_advanced(on_web: bool = false, window_available: bool = true) -> Control:
	_advanced = load(ADVANCED_SCENE).instantiate()
	if on_web:
		_js = SpyJSBridgeWrapper.new()
		_js.window_available = window_available
		_advanced.set("os_wrapper", MockOSWrapper.new())
		_advanced.set("js_bridge_wrapper", _js)
	add_child(_advanced)
	await wait_process_frames(SETTLE_FRAMES)
	return _advanced


## Adds a hidden real Options menu to the stack, as Options does when it opens Advanced.
func _push_hidden_options() -> Node:
	var options: Node = load(GamePaths.OPTIONS_MENU_SCENE).instantiate()
	add_child_autofree(options)
	options.visible = false
	Globals.hidden_menus.push_back(options)
	return options


## Adds a hidden live Panel to the stack.
func _push_live_menu(menu_name: String) -> Panel:
	var menu := Panel.new()
	menu.name = menu_name
	add_child_autofree(menu)
	menu.visible = false
	Globals.hidden_menus.push_back(menu)
	return menu


## Pushes an entry that is freed while still on the stack.
func _push_freed_menu() -> void:
	var dead := Panel.new()
	Globals.hidden_menus.push_back(dead)
	dead.free()


## True if signal_obj has a connection whose target is the Advanced menu.
func _has_advanced_connection(signal_obj: Signal) -> bool:
	for connection: Dictionary in signal_obj.get_connections():
		var target: Callable = connection["callable"]
		if target.get_object() == _advanced:
			return true
	return false


## DOM double: replays every recorded eval in order and returns the last display value set
## per element id. It parses the JS itself instead of building the expected JS with the base's
## overlay builder, so a builder that writes the wrong ids or values fails these tests (#1282
## review).
func _replay_dom() -> Dictionary:
	var dom: Dictionary = {}
	for code: String in _js.eval_calls:
		for hit: RegExMatch in _display_regex.search_all(code):
			dom[hit.get_string(1)] = hit.get_string(2)
	return dom


## Number of recorded evals that set element_id's display to value.
func _count_evals_setting(element_id: String, value: String) -> int:
	var found: int = 0
	for code: String in _js.eval_calls:
		for hit: RegExMatch in _display_regex.search_all(code):
			if hit.get_string(1) == element_id and hit.get_string(2) == value:
				found += 1
				break
	return found


## Asserts the replayed DOM: each id in expected has that display value ("unset" = never set).
func _assert_dom(expected: Dictionary, context: String) -> void:
	var dom: Dictionary = _replay_dom()
	for element_id: String in expected:
		assert_eq(
			dom.get(element_id, "unset"),
			expected[element_id],
			"%s: #%s display" % [context, element_id]
		)


## Expected DOM after an exit that restores Options: its five buttons shown, the four
## Advanced controls hidden. Each Options button must be shown by exactly one eval.
func _assert_options_restored_dom(context: String) -> void:
	var expected: Dictionary = {}
	for element_id: String in OPTIONS_BUTTON_IDS:
		expected[element_id] = "block"
	for element_id: String in ADVANCED_OVERLAY_IDS:
		expected[element_id] = "none"
	_assert_dom(expected, context)
	for element_id: String in OPTIONS_BUTTON_IDS:
		assert_eq(
			_count_evals_setting(element_id, "block"),
			1,
			"%s: #%s shown once" % [context, element_id]
		)


## True if one eval shows the four Advanced controls. fps-toggle is shown through a guarded
## `fpsEl` variable (it may be missing from the page), the other three directly.
func _evals_show_advanced_overlay() -> bool:
	for code: String in _js.eval_calls:
		var all_shown: bool = true
		for id: String in ["log-level-select", "advanced-back-button", "advanced-reset-button"]:
			if not code.contains("getElementById('%s').style.display = 'block'" % id):
				all_shown = false
				break
		if (
			all_shown
			and code.contains("getElementById('fps-toggle')")
			and code.contains("fpsEl.style.display = 'block'")
		):
			return true
	return false


## Asserts every Advanced window callback is null (set, then cleared).
func _assert_window_callbacks_null(context: String) -> void:
	for callback_name: String in ADVANCED_WINDOW_CALLBACKS:
		assert_true(
			_js.window.has(callback_name), "%s: %s was registered" % [context, callback_name]
		)
		assert_null(_js.window.get(callback_name), "%s: %s is null" % [context, callback_name])


# ==========================================
# TODAY'S EXIT BEHAVIOR (confirm-first point 2)
# ==========================================


## ADV-01 | Back: Options is shown, focus returns to its Advanced button, Advanced is freed
func test_adv_01_back_shows_options_and_focuses_advanced_button() -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced()

	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "Options was popped")
	assert_true(options.advanced_settings_button.has_focus(), "Advanced button regained focus")


## ADV-02 | The Godot Back button (pressed signal) takes the same path as ADV-01
func test_adv_02_back_button_signal_takes_the_back_path() -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced()

	_advanced.advanced_back_button.pressed.emit()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	assert_true(options.advanced_settings_button.has_focus(), "Advanced button regained focus")


## ADV-03 | JS Back callback (the overlay's Back) takes the same path as ADV-01
func test_adv_03_js_back_callback_takes_the_back_path() -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced()

	_advanced._on_advanced_back_button_pressed_js([])
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	assert_true(options.advanced_settings_button.has_focus(), "Advanced button regained focus")


## ADV-04 | Unexpected exit: Options is shown and popped (no focus restore on this path,
## before or after the change)
func test_adv_04_unexpected_exit_shows_options() -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced()

	_advanced.queue_free()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "Options was popped")


## ADV-05 | Back with an empty stack: Advanced still closes, with no error
func test_adv_05_back_with_empty_stack_closes() -> void:
	await _open_advanced()

	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(Globals.hidden_menus.is_empty(), "Stack stays empty")


# ==========================================
# BACK NAVIGATION
# ==========================================


## ADV-06 | Two Back presses in one frame restore only one menu
func test_adv_06_second_back_press_restores_only_one_menu() -> void:
	await _open_advanced()
	var lower: Panel = _push_live_menu("Lower")
	var nearest: Panel = _push_live_menu("Nearest")

	_advanced._on_advanced_back_button_pressed()
	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(1)

	assert_true(nearest.visible, "The nearest menu is shown")
	assert_false(lower.visible, "The second press does not show a second menu")
	assert_eq(Globals.hidden_menus, [lower], "Only one entry was popped")


## ADV-07 | Godot Back and the JS Back callback in the same frame restore only one menu
func test_adv_07_godot_and_js_back_restore_only_one_menu() -> void:
	await _open_advanced(true)
	var lower: Panel = _push_live_menu("Lower")
	var nearest: Panel = _push_live_menu("Nearest")

	_advanced.advanced_back_button.pressed.emit()
	assert_null(_js.window.get("advancedBackPressed"), "Godot Back cleared the JS Back callback")
	_advanced._on_advanced_back_button_pressed_js([])  # A JS Back call already in flight.
	await wait_process_frames(1)

	assert_true(nearest.visible, "The nearest menu is shown")
	assert_false(lower.visible, "The JS Back does not show a second menu")
	assert_eq(Globals.hidden_menus, [lower], "Only one entry was popped")


## ADV-08 | A freed entry above Options is skipped and Options is shown
func test_adv_08_back_skips_freed_entry_and_shows_options() -> void:
	var options: Node = _push_hidden_options()
	_push_freed_menu()
	await _open_advanced()

	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "Freed entry and Options were popped")
	assert_true(options.advanced_settings_button.has_focus(), "Advanced button regained focus")


# ==========================================
# SIGNAL CLEANUP
# ==========================================


## ADV-09 | Detaching Advanced disconnects everything it connected while it is still alive
func test_adv_09_no_connections_left_after_tree_exit() -> void:
	await _open_advanced()
	var signals: Array[Signal] = [
		_advanced.fps_toggle.toggled,
		_advanced.fps_toggle.pressed,
		_advanced.advanced_back_button.pressed,
		_advanced.advanced_reset_button.pressed,
		_advanced.log_lvl_option.item_selected,
	]
	for source: Signal in signals:
		assert_true(_has_advanced_connection(source), "%s connected while open" % source)

	remove_child(_advanced)  # Leaves the tree but stays alive, so connections can be checked.

	for source: Signal in signals:
		assert_false(_has_advanced_connection(source), "%s disconnected after exit" % source)
	var tracked: Variant = _advanced.get("_tracked_connections")
	assert_eq(tracked, [], "No tracked connections left")


# ==========================================
# WEB OVERLAYS AND WINDOW CALLBACKS
# ==========================================


## ADV-10 | Open on web: the four Advanced controls are shown and the four callbacks are set
func test_adv_10_open_shows_overlay_and_registers_callbacks() -> void:
	await _open_advanced(true)

	assert_true(_evals_show_advanced_overlay(), "Advanced overlay shown on open")
	for callback_name: String in ADVANCED_WINDOW_CALLBACKS:
		assert_true(
			_js.window.get(callback_name) is Callable, "%s registered on open" % callback_name
		)


## ADV-11 | Back on web: Options buttons shown (once each) and Advanced controls hidden, and
## the four window callbacks are null once Advanced is freed
func test_adv_11_back_swaps_overlays_and_clears_callbacks() -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced(true)
	_js.eval_calls.clear()

	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	_assert_options_restored_dom("Back")
	_assert_window_callbacks_null("Back")


## ADV-12 | Unexpected exit on web: same swap and cleared callbacks as ADV-11
func test_adv_12_unexpected_exit_swaps_overlays_and_clears_callbacks() -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced(true)
	_js.eval_calls.clear()

	_advanced.queue_free()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(options.visible, "Options is shown")
	_assert_options_restored_dom("Unexpected exit")
	_assert_window_callbacks_null("Unexpected exit")


## ADV-13 | Back on web with an empty stack: Advanced controls hidden, Options buttons not
## shown, callbacks cleared
func test_adv_13_back_with_empty_stack_hides_overlay_only() -> void:
	await _open_advanced(true)
	_js.eval_calls.clear()

	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	var expected: Dictionary = {}
	for element_id: String in OPTIONS_BUTTON_IDS:
		expected[element_id] = "unset"  # No Options button touched: none shown.
	for element_id: String in ADVANCED_OVERLAY_IDS:
		expected[element_id] = "none"
	_assert_dom(expected, "Back with empty stack")
	_assert_window_callbacks_null("Back with empty stack")


# ==========================================
# FOCUS EDGE CASE
# ==========================================


## ADV-14 | The previous menu has no Advanced button: a warning is logged, no engine error,
## and the menu is still shown
func test_adv_14_missing_advanced_button_logs_warning_not_error() -> void:
	var plain: Panel = _push_live_menu("NotOptions")
	await _open_advanced()
	_log = LogCapture.new()
	OS.add_logger(_log)

	_advanced._on_advanced_back_button_pressed()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced is freed")
	assert_true(plain.visible, "The previous menu is shown")
	assert_eq(_log.count_containing("AdvancedSettingsButton not found"), 1, "Warning logged")
	assert_engine_error_count(0, "No engine error for the missing node")


# ==========================================
# REFACTOR SHAPE
# ==========================================


## ADV-15 | Advanced extends SettingsMenuBase, and get_log_level_index() is gone
func test_adv_15_extends_base_without_dead_code() -> void:
	await _open_advanced()
	assert_true(_advanced is SettingsMenuBase, "Advanced extends SettingsMenuBase")
	assert_false(_advanced.has_method("get_log_level_index"), "Dead helper removed")
	assert_true(_advanced.log_lvl_option.has_focus(), "Initial focus on the log level option")


## ADV-16 | Back from the JS overlay clears the four window callbacks at once, while the menu
## is still waiting to be freed, so a log level, FPS or Reset call can't change settings
func test_adv_16_js_back_clears_callbacks_before_free() -> void:
	_push_hidden_options()
	await _open_advanced(true)

	(_js.window["advancedBackPressed"] as Callable).call([])  # On web this runs between frames.

	assert_true(_advanced.is_queued_for_deletion(), "Advanced is closing but not freed yet")
	_assert_window_callbacks_null("Right after JS Back")


## Opens a second Advanced on the same JS double as _advanced, as a reopen from Options does.
func _open_second_advanced() -> Control:
	var second: Control = load(ADVANCED_SCENE).instantiate()
	second.set("os_wrapper", MockOSWrapper.new())
	second.set("js_bridge_wrapper", _js)
	add_child_autofree(second)
	return second


## Asserts every Advanced window callback targets the given menu.
func _assert_window_callbacks_owned_by(menu: Control, context: String) -> void:
	for callback_name: String in ADVANCED_WINDOW_CALLBACKS:
		var callback: Variant = _js.window.get(callback_name)
		assert_true(
			callback is Callable and (callback as Callable).get_object() == menu,
			"%s: %s belongs to the newer menu" % [context, callback_name]
		)


## ADV-17 | JS Back, then Advanced reopened before the old one is freed: the old menu's
## teardown keeps the new menu's callbacks
func test_adv_17_reopen_before_free_keeps_new_callbacks() -> void:
	_push_hidden_options()
	var old_menu: Control = await _open_advanced(true)

	(_js.window["advancedBackPressed"] as Callable).call([])  # Old menu closing, not freed.
	var new_menu: Control = _open_second_advanced()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(old_menu), "The old menu was freed")
	_assert_window_callbacks_owned_by(new_menu, "After the old menu's teardown")


## ADV-18 | An older Advanced exiting unexpectedly keeps a newer Advanced's callbacks
func test_adv_18_old_unexpected_exit_keeps_new_callbacks() -> void:
	var old_menu: Control = await _open_advanced(true)
	var new_menu: Control = _open_second_advanced()
	await wait_process_frames(SETTLE_FRAMES)

	old_menu.queue_free()
	await wait_process_frames(1)

	assert_false(is_instance_valid(old_menu), "The old menu was freed")
	_assert_window_callbacks_owned_by(new_menu, "After the old menu's unexpected exit")


## ADV-19 | JS Back clears the window slots but keeps the refs during its own call
func test_adv_19_js_back_keeps_refs_during_its_own_call() -> void:
	_push_hidden_options()
	await _open_advanced(true)

	(_js.window["advancedBackPressed"] as Callable).call([])

	assert_null(_js.window.get("advancedBackPressed"), "Window slot cleared")
	assert_not_null(_advanced.get("_advanced_back_button_pressed_cb"), "Ref kept until tree exit")


## ADV-20 | JS Back, then Advanced reopened before the old one is freed: the old menu's
## teardown leaves the new menu's four overlay controls shown
func test_adv_20_reopen_before_free_keeps_new_overlay_shown() -> void:
	_push_hidden_options()
	var old_menu: Control = await _open_advanced(true)

	(_js.window["advancedBackPressed"] as Callable).call([])  # Old menu closing, not freed.
	_js.eval_calls.clear()
	_open_second_advanced()  # Shows the four controls; fps-toggle through `fpsEl`.
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(old_menu), "The old menu was freed")
	assert_true(_evals_show_advanced_overlay(), "The new menu showed its overlay")
	# The new menu's open eval shows three controls directly and fps-toggle through `fpsEl`
	# (not a getElementById(...).style.display statement); nothing may hide them afterwards.
	_assert_dom(
		{
			"log-level-select": "block",
			"advanced-back-button": "block",
			"advanced-reset-button": "block",
			"fps-toggle": "unset",
		},
		"After the old menu's teardown"
	)


## ADV-21 | Overlay swaps depend on the bridge, even if there is no window for callbacks.
func test_adv_21_exit_swaps_overlays_without_window(
	exit_via_back: bool = use_parameters([true, false])
) -> void:
	var options: Node = _push_hidden_options()
	await _open_advanced(true, false)
	assert_true(_evals_show_advanced_overlay(), "Opening still shows the Advanced controls")
	_js.eval_calls.clear()

	if exit_via_back:
		_advanced.advanced_back_button.pressed.emit()
	else:
		_advanced.queue_free()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_advanced), "Advanced closed without a window")
	assert_true(options.visible, "Options was restored")
	assert_true(Globals.hidden_menus.is_empty(), "Options was popped")
	_assert_options_restored_dom("Exit without window")
	assert_eq(_js.eval_calls.size(), 1, "One overlay swap")
	assert_engine_error_count(0, "A missing window does not cause an engine error")


## ADV-22 | A previously captured Back callback can arrive after a replacement opens.
func test_adv_22_delayed_back_keeps_reopened_menu_active() -> void:
	var options: Node = _push_hidden_options()
	var old_menu: Control = await _open_advanced(true)
	var delayed_back: Callable = _js.window["advancedBackPressed"]
	delayed_back.call([])

	options.hide()
	Globals.hidden_menus.push_back(options)
	var new_menu: Control = _open_second_advanced()
	_js.eval_calls.clear()

	delayed_back.call([])
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(old_menu), "The closing menu was freed")
	assert_true(new_menu.is_visible_in_tree(), "The replacement stays open")
	assert_false(options.visible, "Options stays hidden behind the replacement")
	assert_eq(Globals.hidden_menus, [options], "Options remains on the stack for the new Back")
	assert_true(_js.eval_calls.is_empty(), "The stale Back and teardown send no overlay updates")
	_assert_window_callbacks_owned_by(new_menu, "After the delayed Back")


## ADV-23 | Leaving the tree releases retained callbacks even before the node is freed.
func test_adv_23_tree_exit_releases_all_callback_references(
	exit_via_back: bool = use_parameters([true, false])
) -> void:
	await _open_advanced(true)
	var callback_properties: Array[String] = [
		"_change_log_level_cb",
		"_fps_toggle_cb",
		"_advanced_back_button_pressed_cb",
		"_advanced_reset_cb",
	]
	for property: String in callback_properties:
		assert_true(_advanced.get(property) is Callable, "%s retained while open" % property)

	if exit_via_back:
		(_js.window["advancedBackPressed"] as Callable).call([])
	remove_child(_advanced)

	_assert_window_callbacks_null("After detaching Advanced")
	for property: String in callback_properties:
		assert_null(_advanced.get(property), "%s released on tree exit" % property)
