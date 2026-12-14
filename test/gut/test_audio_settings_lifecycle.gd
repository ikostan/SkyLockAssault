## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_audio_settings_lifecycle.gd
##
## ASL: Audio Settings on SettingsMenuBase (#1180).
##
## ASL-01 to ASL-05: label colors (a label is yellow while its slider or mute button has
##   focus, white otherwise). Written against the old per-frame _process() polling and kept
##   unchanged for the focus-signal version, so both behave the same.
## ASL-06: after Audio leaves the tree, it has no connections left on AudioManager,
##   AudioWebBridge or its own controls.
## ASL-07 to ASL-09: Back restores exactly one live menu (double press, freed entries).
## ASL-10: no per-frame work while the menu is open.
## ASL-11 to ASL-13: web overlays on Back and on unexpected exit, with an AudioWebBridge
##   double at /root/AudioWebBridge and a JS bridge double shared by the bridge and the menu.
## ASL-14 to ASL-17: immediate focus updates, focus restoration from both Back signals,
##   and unexpected exit after the web bridge is freed.

extends "res://addons/gut/test.gd"

# ==========================================
# MOCKS
# ==========================================


## Reports a web test build ("web" and "ci", like Web_test and Web_thread_off), so the menu
## and the bridge take their test-only web paths off web (#1191).
class MockOSWrapper:
	extends OSWrapper

	func has_feature(feature: String) -> bool:
		return feature == "web" or feature == "ci"


## Records every eval() instead of running JavaScript.
class SpyJSBridgeWrapper:
	extends JavaScriptBridgeWrapper
	var eval_calls: Array[String] = []

	func eval(code: String, _global_exec: bool = false) -> Variant:
		eval_calls.append(code)
		return null


## AudioWebBridge double: skips the real _ready() (it frees itself off web and registers JS
## callbacks) and records toggle_dom_visibility() instead of sending 14 evals.
class SpyBridge:
	extends "res://scripts/system/audio_web_bridge.gd"
	var visibility_calls: Array[bool] = []

	func _ready() -> void:
		pass

	func toggle_dom_visibility(show: bool) -> void:
		visibility_calls.append(show)


# ==========================================
# FIXTURE
# ==========================================

const YELLOW: Color = Color("f5f50d")
const WHITE: Color = Color("ffffff")
## Two frames: the deferred initial focus grab, then one full frame of processing.
const SETTLE_FRAMES: int = 2
## [label, slider, mute button] property names on the Audio menu.
const LABEL_GROUPS: Array = [
	["master_label", "master_slider", "mute_master"],
	["music_label", "music_slider", "mute_music"],
	["sfx_label", "sfx_slider", "mute_sfx"],
	["weapon_label", "weapon_slider", "mute_weapon"],
	["rotor_label", "rotor_slider", "mute_rotor"],
	["menu_label", "menu_slider", "mute_menu"],
]

var _audio: Control
var _bridge: SpyBridge
var _js: SpyJSBridgeWrapper


func before_each() -> void:
	Globals.hidden_menus.clear()
	_audio = null
	_bridge = null
	_js = null


func after_each() -> void:
	if is_instance_valid(_audio):
		_audio.free()
	if is_instance_valid(_bridge):
		_bridge.free()
	Globals.hidden_menus.clear()
	await wait_process_frames(1)


## Opens the Audio menu. With on_web, an AudioWebBridge double is put at /root first and the
## menu gets web wrappers that share its JS double. set() is used so this also runs against
## an Audio script that has no os_wrapper / js_bridge_wrapper properties.
func _open_audio(on_web: bool = false) -> Control:
	if on_web:
		_js = SpyJSBridgeWrapper.new()
		_bridge = SpyBridge.new()
		_bridge.name = "AudioWebBridge"
		_bridge.os_wrapper = MockOSWrapper.new()
		_bridge.js_bridge_wrapper = _js
		_bridge.js_window = {"is_mock": true}  # Non-empty, so `if js_window:` is true.
		assert_null(get_tree().root.get_node_or_null("AudioWebBridge"), "No real bridge left")
		get_tree().root.add_child(_bridge)
	_audio = load(GamePaths.AUDIO_SETTINGS_SCENE).instantiate()
	if on_web:
		_audio.set("os_wrapper", MockOSWrapper.new())
		_audio.set("js_bridge_wrapper", _js)
	add_child(_audio)
	await wait_process_frames(SETTLE_FRAMES)
	return _audio


## Adds a hidden Options menu to the stack, as Options does when it opens Audio.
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


## Asserts that only the labels at highlighted indexes are yellow.
func _assert_label_colors(highlighted: Array, context: String) -> void:
	for i: int in LABEL_GROUPS.size():
		var label: Label = _audio.get(LABEL_GROUPS[i][0])
		var expected: Color = YELLOW if highlighted.has(i) else WHITE
		assert_eq(
			label.modulate,
			expected,
			"%s: %s is %s" % [context, label.name, "yellow" if highlighted.has(i) else "white"]
		)


## True if signal_obj has a connection whose target is the Audio menu.
func _has_audio_connection(signal_obj: Signal) -> bool:
	for connection: Dictionary in signal_obj.get_connections():
		var target: Callable = connection["callable"]
		if target.get_object() == _audio:
			return true
	return false


## The JS that shows the five Options buttons in one eval.
func _options_restore_js() -> String:
	return SettingsMenuBase._build_overlay_js(SettingsMenuBase.OPTIONS_MENU_OVERLAY_IDS, [])


# ==========================================
# LABEL COLORS
# ==========================================


## ASL-01 | Each slider's focus highlights its own label only
func test_asl_01_slider_focus_highlights_its_label() -> void:
	await _open_audio()
	for i: int in LABEL_GROUPS.size():
		var slider: HSlider = _audio.get(LABEL_GROUPS[i][1])
		slider.grab_focus()
		await wait_process_frames(SETTLE_FRAMES)
		_assert_label_colors([i], slider.name + " focused")


## ASL-02 | Each mute button's focus highlights its own label only
func test_asl_02_mute_focus_highlights_its_label() -> void:
	await _open_audio()
	for i: int in LABEL_GROUPS.size():
		var mute: CheckButton = _audio.get(LABEL_GROUPS[i][2])
		mute.grab_focus()
		await wait_process_frames(SETTLE_FRAMES)
		_assert_label_colors([i], LABEL_GROUPS[i][2] + " focused")


## ASL-03 | Back or Reset focused: every label is white
func test_asl_03_button_focus_leaves_all_labels_white() -> void:
	await _open_audio()
	_audio.master_slider.grab_focus()
	await wait_process_frames(SETTLE_FRAMES)
	_audio.audio_back_button.grab_focus()
	await wait_process_frames(SETTLE_FRAMES)
	_assert_label_colors([], "Back focused")
	_audio.audio_reset_button.grab_focus()
	await wait_process_frames(SETTLE_FRAMES)
	_assert_label_colors([], "Reset focused")


## ASL-04 | On open, initial focus is on the Master slider and only its label is yellow
func test_asl_04_open_highlights_master_label() -> void:
	await _open_audio()
	assert_true(_audio.master_slider.has_focus(), "Initial focus on the Master slider")
	_assert_label_colors([0], "On open")


## ASL-05 | Focus leaves the menu: the last highlighted label turns white
func test_asl_05_focus_released_turns_label_white() -> void:
	await _open_audio()
	_audio.sfx_slider.grab_focus()
	await wait_process_frames(SETTLE_FRAMES)
	_audio.sfx_slider.release_focus()
	await wait_process_frames(SETTLE_FRAMES)
	_assert_label_colors([], "Focus released")


# ==========================================
# SIGNAL CLEANUP
# ==========================================


## ASL-06 | Detaching Audio disconnects its external and local controls while it is still alive
func test_asl_06_no_connections_left_after_tree_exit() -> void:
	await _open_audio(true)
	var signals: Array[Signal] = [
		AudioManager.volume_changed,
		AudioManager.mute_toggled,
		_bridge.web_back_requested,
		_bridge.web_reset_requested,
		_audio.master_warning_dialog.confirmed,
		_audio.sfx_warning_dialog.canceled,
		_audio.music_slider.gui_input,
		_audio.mute_music.gui_input,
		_audio.mute_music.toggled,
		_audio.music_slider.focus_entered,
		_audio.mute_music.focus_exited,
		_audio.audio_back_button.pressed,
		_audio.audio_reset_button.pressed,
	]
	for source: Signal in signals:
		assert_true(_has_audio_connection(source), "%s connected while open" % source)

	remove_child(_audio)  # Leaves the tree but stays alive, so connections can be checked.

	for source: Signal in signals:
		assert_false(_has_audio_connection(source), "%s disconnected after exit" % source)


# ==========================================
# BACK NAVIGATION
# ==========================================


## ASL-07 | Two Back presses in one frame restore only one menu
func test_asl_07_second_back_press_restores_only_one_menu() -> void:
	await _open_audio()
	var lower: Panel = _push_live_menu("Lower")
	var nearest: Panel = _push_live_menu("Nearest")

	_audio._on_back_button_pressed()
	_audio._on_back_button_pressed()
	await wait_process_frames(1)

	assert_true(nearest.visible, "The nearest menu is shown")
	assert_false(lower.visible, "The second press does not show a second menu")
	assert_eq(Globals.hidden_menus, [lower], "Only one entry was popped")


## ASL-08 | Godot Back and browser Back in the same frame restore only one menu
func test_asl_08_godot_and_web_back_restore_only_one_menu() -> void:
	await _open_audio(true)
	var lower: Panel = _push_live_menu("Lower")
	var nearest: Panel = _push_live_menu("Nearest")

	_audio._on_back_button_pressed()
	_bridge.web_back_requested.emit()
	await wait_process_frames(1)

	assert_true(nearest.visible, "The nearest menu is shown")
	assert_false(lower.visible, "The browser Back does not show a second menu")
	assert_eq(Globals.hidden_menus, [lower], "Only one entry was popped")


## ASL-09 | A freed entry above Options is skipped and Options is shown
func test_asl_09_back_skips_freed_entry_and_shows_options() -> void:
	await _open_audio()
	var options: Node = _push_hidden_options()
	_push_freed_menu()

	_audio._on_back_button_pressed()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_audio), "Audio is freed")
	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "Freed entry and Options were popped")


# ==========================================
# PER-FRAME WORK
# ==========================================


## ASL-10 | No _process() while open (label colors follow focus signals)
func test_asl_10_no_per_frame_work_while_open() -> void:
	await _open_audio()
	assert_false(_audio.has_method("_process"), "Audio defines no _process()")
	assert_false(_audio.is_processing(), "Audio is not processing every frame")


# ==========================================
# WEB OVERLAYS
# ==========================================


## ASL-11 | Back: the Audio overlay is hidden and the five Options buttons are shown
func test_asl_11_back_hides_audio_overlay_and_shows_options_buttons() -> void:
	await _open_audio(true)
	assert_eq(_bridge.visibility_calls, [true], "Audio overlay shown on open")
	var options: Node = _push_hidden_options()
	_js.eval_calls.clear()

	_audio._on_back_button_pressed()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_audio), "Audio is freed")
	assert_true(options.visible, "Options is shown")
	assert_eq(_bridge.visibility_calls, [true, false], "Audio overlay hidden once")
	assert_eq(_js.eval_calls.count(_options_restore_js()), 1, "Five Options buttons shown once")


## ASL-12 | Unexpected exit: the Audio overlay is hidden and the five Options buttons are
## shown
func test_asl_12_unexpected_exit_hides_audio_overlay_and_shows_options_buttons() -> void:
	await _open_audio(true)
	var options: Node = _push_hidden_options()
	_js.eval_calls.clear()

	_audio.queue_free()
	await wait_process_frames(1)

	assert_false(is_instance_valid(_audio), "Audio is freed")
	assert_true(options.visible, "Options is shown")
	assert_eq(_bridge.visibility_calls, [true, false], "Audio overlay hidden once")
	assert_eq(_js.eval_calls.count(_options_restore_js()), 1, "Five Options buttons shown once")


## ASL-13 | Back with no menu left: Audio closes, its overlay is hidden, and the Options
## buttons are not shown (no "previous_scene" fallback, so nothing replaces the scene)
func test_asl_13_back_with_empty_stack_closes_without_options_buttons() -> void:
	var original_previous_scene: String = Globals.previous_scene
	Globals.previous_scene = ""  # The old fallback would replace the test runner's scene.
	await _open_audio(true)
	_js.eval_calls.clear()

	_audio._on_back_button_pressed()
	await wait_process_frames(1)
	Globals.previous_scene = original_previous_scene

	assert_false(is_instance_valid(_audio), "Audio is freed")
	assert_eq(_bridge.visibility_calls, [true, false], "Audio overlay hidden once")
	assert_eq(_js.eval_calls.count(_options_restore_js()), 0, "Options buttons not shown")

# ==========================================
# FOCUS AND TEARDOWN EDGE CASES
# ==========================================

## ASL-14 | Moving focus within a bus or to another bus updates colors in the same frame
func test_asl_14_focus_changes_update_colors_immediately() -> void:
	await _open_audio()

	_audio.music_slider.grab_focus()
	_assert_label_colors([1], "Focus moved to the Music slider")
	_audio.mute_music.grab_focus()
	assert_true(_audio.mute_music.has_focus(), "Focus actually moved within Music")
	_assert_label_colors([1], "Music stays highlighted on its mute button")
	_audio.mute_sfx.grab_focus()
	_assert_label_colors([2], "Only SFX is highlighted after switching buses")
	_audio.mute_sfx.release_focus()
	_assert_label_colors([], "Releasing focus clears the highlight immediately")


## ASL-15 | Browser Back alone returns keyboard focus to the Audio button in Options
func test_asl_15_web_back_restores_options_audio_button_focus() -> void:
	var options: Node = _push_hidden_options()
	await _open_audio(true)

	_bridge.web_back_requested.emit()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_audio), "Browser Back closes Audio")
	assert_true(options.visible, "Options is shown")
	assert_true(options.audio_settings_button.has_focus(), "The Audio button regained focus")


## ASL-16 | The Godot Back button returns focus to Start when the previous menu is a Panel
func test_asl_16_back_button_restores_start_button_focus() -> void:
	var panel: Panel = _push_live_menu("MainMenuPanel")
	var buttons := VBoxContainer.new()
	buttons.name = "VBoxContainer"
	panel.add_child(buttons)
	var start := Button.new()
	start.name = "StartButton"
	buttons.add_child(start)
	await _open_audio()

	_audio.audio_back_button.pressed.emit()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(_audio), "Godot Back closes Audio")
	assert_true(panel.visible, "The main menu panel is shown")
	assert_true(start.has_focus(), "Start regained focus")


## ASL-17 | Losing the cached bridge before detaching Audio still restores Options
func test_asl_17_detach_with_freed_web_bridge_still_restores_options() -> void:
	var options: Node = _push_hidden_options()
	await _open_audio(true)
	_bridge.free()
	_js.eval_calls.clear()

	remove_child(_audio)

	assert_true(options.visible, "Options is restored even though the Audio bridge is gone")
	assert_true(Globals.hidden_menus.is_empty(), "Options was popped from the stack")
	assert_false(_has_audio_connection(AudioManager.volume_changed), "Manager disconnected")
	assert_eq(_js.eval_calls.count(_options_restore_js()), 1, "Options buttons shown once")


## ASL-18: player web build (web without "ci", #1190): the real AudioWebBridge frees itself,
##   and the menu opens, resets and goes Back without it.



# ==========================================
# PLAYER WEB BUILD WITHOUT THE BRIDGE (#1190)
# ==========================================


## Reports the player web build: "web" without "ci".
class PlayerWebOSWrapper:
	extends OSWrapper

	func has_feature(feature: String) -> bool:
		return feature == "web"


## ASL-18 | Player web build: the real AudioWebBridge frees itself, and the Audio menu still
## opens, Reset restores the defaults and Back returns to Options, with no errors and no
## Audio overlay JavaScript
func test_asl_18_player_web_build_works_without_bridge() -> void:
	const TEST_CONFIG_PATH: String = "user://test_audio_settings_lifecycle.cfg"
	var original_config_path: String = AudioManager.current_config_path
	var original_states: Dictionary = {}
	for bus: String in AudioConstants.BUS_CONFIG.keys():
		original_states[bus] = AudioManager.get_bus_state(bus)
	# Reset's save_volumes() overwrites the last audible volumes with the defaults; keep them.
	var original_last_audible: Dictionary = AudioManager._last_audible_volume.duplicate()
	AudioManager.current_config_path = TEST_CONFIG_PATH  # Reset saves; keep settings.cfg safe.

	# The real bridge at /root, in a player build: it frees itself before Audio opens.
	_js = SpyJSBridgeWrapper.new()
	var real_bridge: Node = load(GamePaths.AUDIO_WEB_BRIDGE).new()
	real_bridge.name = "AudioWebBridge"
	real_bridge.os_wrapper = PlayerWebOSWrapper.new()
	real_bridge.js_bridge_wrapper = _js
	get_tree().root.add_child(real_bridge)
	assert_true(real_bridge.is_queued_for_deletion(), "The bridge frees itself for players")
	await wait_process_frames(1)
	assert_null(get_tree().root.get_node_or_null("AudioWebBridge"), "No bridge at /root")

	# Open Audio on web, with no bridge.
	var options: Node = _push_hidden_options()
	_audio = load(GamePaths.AUDIO_SETTINGS_SCENE).instantiate()
	_audio.set("os_wrapper", PlayerWebOSWrapper.new())
	_audio.set("js_bridge_wrapper", _js)
	add_child(_audio)
	await wait_process_frames(SETTLE_FRAMES)
	assert_true(_audio.visible, "Audio opens")
	assert_true(_audio.master_slider.has_focus(), "Initial focus on the Master slider")

	# Reset: a changed bus goes back to its default, in AudioManager and on the menu.
	var bus: String = AudioConstants.BUS_MUSIC
	var default_volume: float = AudioConstants.BUS_CONFIG[bus]["default_volume"]
	AudioManager.set_bus_state(bus, 0.25, true)
	_audio.audio_reset_button.pressed.emit()
	await wait_process_frames(1)
	assert_almost_eq(AudioManager.get_volume(bus), default_volume, 0.0001, "Reset volume")
	assert_eq(
		AudioManager.get_muted(bus), AudioConstants.BUS_CONFIG[bus]["default_muted"], "Reset mute"
	)
	# Within one step: the slider snaps to its step (0.033), so 1.0 shows as 0.99.
	assert_almost_eq(
		_audio.music_slider.value, default_volume, _audio.music_slider.step, "Slider shows default"
	)

	# Back: Audio closes and Options is shown.
	_audio.audio_back_button.pressed.emit()
	await wait_process_frames(SETTLE_FRAMES)
	assert_false(is_instance_valid(_audio), "Back closes Audio")
	assert_true(options.visible, "Options is shown")

	# The bridge never ran: none of the 14 Audio overlay IDs (the two buttons, six sliders and
	# six mute checkboxes in custom_shell.html) reached JavaScript, so no overlay toggle and no
	# slider/mute sync. Written out, so a change to the bridge's own table can't hide a leak.
	# Matched as 'id', the way getElementById() quotes it, so no ID matches inside another.
	const AUDIO_OVERLAY_IDS: Array[String] = [
		"audio-back-button",
		"audio-reset-button",
		"master-slider",
		"music-slider",
		"sfx-slider",
		"weapon-slider",
		"rotors-slider",
		"menu-slider",
		"mute-master",
		"mute-music",
		"mute-sfx",
		"mute-weapon",
		"mute-rotors",
		"mute-menu",
	]
	# Player build (#1191): the menus make no overlay eval() at all, so the loop below has
	# nothing to check; this assert is what proves it.
	assert_eq(_js.eval_calls, [] as Array[String], "No overlay JavaScript in the player build")
	for code: String in _js.eval_calls:
		for id: String in AUDIO_OVERLAY_IDS:
			assert_false(code.contains("'%s'" % id), "No Audio overlay JavaScript (%s)" % id)

	if FileAccess.file_exists(TEST_CONFIG_PATH):
		DirAccess.remove_absolute(TEST_CONFIG_PATH)
	AudioManager.current_config_path = original_config_path
	for state_bus: String in original_states.keys():
		var state: Dictionary = original_states[state_bus]
		AudioManager.set_bus_state(state_bus, state["volume"], state["muted"])
	AudioManager.apply_all_volumes()
	AudioManager._last_audible_volume = original_last_audible
