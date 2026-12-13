## Copyright (C) 2025 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_audio_web_bridge.gd
##
## GUT unit tests for the AudioWebBridge Autoload.
## Validates web environment initialization, DOM synchronization, and JS signal routing.

extends "res://addons/gut/test.gd"

const AudioWebBridge = preload(GamePaths.AUDIO_WEB_BRIDGE)

## The 14 Audio overlay IDs in custom_shell.html, written out here so a change to
## AudioWebBridge.BUS_DOM that drifts from the page fails these tests.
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

## The window.* name, slider ID and mute ID the HTML uses for each bus.
const EXPECTED_BUS_DOM: Dictionary = {
	"Master": ["changeMasterVolume", "toggleMuteMaster", "master-slider", "mute-master"],
	"Music": ["changeMusicVolume", "toggleMuteMusic", "music-slider", "mute-music"],
	"SFX": ["changeSfxVolume", "toggleMuteSfx", "sfx-slider", "mute-sfx"],
	"SFX_Weapon": ["changeWeaponVolume", "toggleMuteWeapon", "weapon-slider", "mute-weapon"],
	"SFX_Rotors": ["changeRotorsVolume", "toggleMuteRotors", "rotors-slider", "mute-rotors"],
	"SFX_Menu": ["changeMenuVolume", "toggleMuteMenu", "menu-slider", "mute-menu"],
}


## Where this suite's volume saves go, instead of the real user://settings.cfg.
const TEST_CONFIG_PATH: String = "user://test_audio_web_bridge.cfg"

## Real settings path and restore volumes, put back after each test.
var _original_config_path: String
var _original_last_audible: Dictionary = {}


## WHY: Returns the real Callable from create_callback(), so a test can call what the bridge
## stored on window and check which bus it reaches.
class CallableJSBridgeWrapper:
	extends JavaScriptBridgeWrapper
	var eval_calls: Array[String] = []
	# Non-empty: an empty Dictionary is falsy and the bridge would return early.
	var mock_window: Dictionary = {"is_mock": true}

	func eval(code: String, _global_exec: bool = false) -> Variant:
		eval_calls.append(code)
		return null

	func get_interface(interface: String) -> Variant:
		return mock_window if interface == "window" else null

	func create_callback(callable: Callable) -> Variant:
		return callable


## WHY: Lets _ready() run its web branch outside a web build. Reports a web test build:
## the bridge starts only with both "web" and "ci" (#1190).
class WebOSWrapper:
	extends OSWrapper

	func has_feature(feature: String) -> bool:
		return feature == "web" or feature == "ci"


func before_each() -> void:
	# FIX: Mute the global logger so our intentional negative tests don't spam the console
	Globals.settings.current_log_level = Globals.LogLevel.NONE

	# Callbacks that change a bus call AudioManager.save_volumes(). Send those saves to a test
	# file, so a local GUT run never overwrites the audio settings in user://settings.cfg.
	_original_config_path = AudioManager.current_config_path
	_original_last_audible = AudioManager._last_audible_volume.duplicate()
	if FileAccess.file_exists(TEST_CONFIG_PATH):
		DirAccess.remove_absolute(TEST_CONFIG_PATH)
	AudioManager.current_config_path = TEST_CONFIG_PATH

	# Reset AudioManager to a known clean state before each test
	AudioManager._init_to_defaults()
	AudioManager.apply_all_volumes()


func after_each() -> void:
	# Restore the logger so we don't blind other test suites
	Globals.settings.current_log_level = Globals.LogLevel.DEBUG

	# Clean up any stray states
	AudioManager._init_to_defaults()

	# Remove the test file and put back the real path and restore volumes.
	if FileAccess.file_exists(TEST_CONFIG_PATH):
		DirAccess.remove_absolute(TEST_CONFIG_PATH)
	AudioManager.current_config_path = _original_config_path
	AudioManager._last_audible_volume = _original_last_audible


# ==========================================
# HELPER FUNCTIONS
# ==========================================

## Creates and returns an AudioWebBridge instance that believes it is running 
## in a valid web browser. Use this for testing API and JS->Godot logic (TC-AWB-04 to 14).
func _create_active_bridge() -> Node:
	var bridge: Node = AudioWebBridge.new()
	
	# 1. Mock OSWrapper to return true for "web"
	var mock_os: Variant = double(OSWrapper).new()
	stub(mock_os, "has_feature").to_return(true)
	bridge.os_wrapper = mock_os
	
	# 2. Mock JavaScriptBridgeWrapper and Window
	var mock_js_bridge: Variant = double(JavaScriptBridgeWrapper).new()
	
	# FIX: An empty dictionary {} evaluates to false in Godot 4!
	# We must include a dummy key so 'if not js_window:' evaluates to true.
	var mock_window: Dictionary = {"is_valid_mock": true} 
	stub(mock_js_bridge, "get_interface").to_return(mock_window)
	
	# Stub the create_callback to just return a dummy string indicating success
	stub(mock_js_bridge, "create_callback").to_return("mock_callback")
	
	bridge.js_bridge_wrapper = mock_js_bridge
	
	# Add to tree to trigger _ready() and auto-free at end of test
	add_child_autofree(bridge)
	return bridge

## Creates a partial_double (spy) of the bridge for intercepting specific internal methods
func _create_spy_bridge() -> Variant:
	var bridge: Variant = partial_double(AudioWebBridge).new()
	
	var mock_os: Variant = double(OSWrapper).new()
	stub(mock_os, "has_feature").to_return(true)
	bridge.os_wrapper = mock_os
	
	var mock_js_bridge: Variant = double(JavaScriptBridgeWrapper).new()
	
	# FIX: Make the mock truthy
	var mock_window: Dictionary = {"is_valid_mock": true} 
	stub(mock_js_bridge, "get_interface").to_return(mock_window)
	stub(mock_js_bridge, "create_callback").to_return("mock_callback")
	bridge.js_bridge_wrapper = mock_js_bridge
	
	add_child_autofree(bridge)
	return bridge

# ==========================================
# INITIALIZATION TESTS
# ==========================================

func test_tc_awb_01_init_not_web() -> void:
	## Category: Initialization
	## Scenario: OSWrapper.has_feature("web") returns false.
	## Expected Result: Node calls queue_free() and early returns.
	var bridge: Node = AudioWebBridge.new()
	var mock_os: Variant = double(OSWrapper).new()
	
	stub(mock_os, "has_feature").to_return(false)
	bridge.os_wrapper = mock_os
	add_child_autofree(bridge)
	
	assert_true(bridge.is_queued_for_deletion())


func test_tc_awb_02_init_no_js_window() -> void:
	## Category: Initialization
	## Scenario: Web feature is true, but get_interface("window") returns null.
	## Expected Result: Logs an error: "Failed to get JS window interface" and early returns.
	var bridge: Node = AudioWebBridge.new()
	var mock_os: Variant = double(OSWrapper).new()
	var mock_js_bridge: Variant = double(JavaScriptBridgeWrapper).new()
	
	stub(mock_os, "has_feature").to_return(true)
	stub(mock_js_bridge, "get_interface").to_return(null)
	
	bridge.os_wrapper = mock_os
	bridge.js_bridge_wrapper = mock_js_bridge
	add_child_autofree(bridge)
	
	assert_false(bridge.is_queued_for_deletion())
	assert_null(bridge.js_window)
	assert_true(bridge._js_callbacks.is_empty(), "No callbacks are registered without a window")


func test_tc_awb_03_init_valid_environment() -> void:
	## Category: Initialization
	## Scenario: Valid web environment and valid JS window interface.
	## Expected Result: Callbacks registered globally, connects to AudioManager signals, logs success.
	var bridge: Node = _create_active_bridge()

	assert_eq(bridge._js_callbacks["audioBackPressed"], "mock_callback")
	assert_true(AudioManager.volume_changed.is_connected(bridge._on_godot_volume_changed))
	assert_true(AudioManager.mute_toggled.is_connected(bridge._on_godot_mute_toggled))

# ==========================================
# PUBLIC API TESTS
# ==========================================

func test_tc_awb_04_toggle_dom_visibility_false() -> void:
	## Category: Public API
	## Scenario: Call toggle_dom_visibility(false).
	## Expected Result: One js_bridge_wrapper.eval() sets style.display = 'none' for all 14
	## element IDs, in the global JavaScript context (#1187).
	var bridge: Node = _create_active_bridge()
	bridge.toggle_dom_visibility(false)

	assert_called_count(bridge.js_bridge_wrapper.eval, 1)
	var params: Array = get_call_parameters(bridge.js_bridge_wrapper, "eval")
	var code: String = params[0]
	assert_true(params[1], "Overlay toggles run in the global JavaScript context")
	assert_eq(code, SettingsMenuBase._build_overlay_js([], AUDIO_OVERLAY_IDS))
	for id: String in AUDIO_OVERLAY_IDS:
		assert_true(
			code.contains("document.getElementById('%s').style.display = 'none';" % id),
			id + " hidden"
		)
	assert_eq(code.count("'none'"), 14, "All 14 Audio overlay IDs are hidden")
	assert_false(code.contains("'block'"), "Nothing is shown")


func test_tc_awb_05_toggle_dom_visibility_true() -> void:
	## Category: Public API
	## Scenario: Call toggle_dom_visibility(true).
	## Expected Result: One eval() sets style.display = 'block' for all 14 IDs, then
	## sync_all_to_dom() pushes 6 bus volumes and 6 bus mutes (#1187).
	var bridge: Node = _create_active_bridge()
	bridge.toggle_dom_visibility(true)

	# 1 overlay toggle + 6 Bus Volumes Synced + 6 Bus Mutes Synced = 13 evals
	assert_called_count(bridge.js_bridge_wrapper.eval, 13)
	var params: Array = get_call_parameters(bridge.js_bridge_wrapper, "eval", 0)
	var code: String = params[0]
	assert_true(params[1], "Overlay toggles run in the global JavaScript context")
	assert_eq(code, SettingsMenuBase._build_overlay_js(AUDIO_OVERLAY_IDS, []))
	for id: String in AUDIO_OVERLAY_IDS:
		assert_true(
			code.contains("document.getElementById('%s').style.display = 'block';" % id),
			id + " shown"
		)
	assert_eq(code.count("'block'"), 14, "All 14 Audio overlay IDs are shown")
	assert_false(code.contains("'none'"), "Nothing is hidden")
	assert_called(bridge.js_bridge_wrapper.eval.bind("document.getElementById('master-slider').value = 1.0", false))
	assert_called(bridge.js_bridge_wrapper.eval.bind("document.getElementById('mute-menu').checked = true", false))

# ==========================================
# GODOT -> JS TESTS
# ==========================================

func test_tc_awb_06_godot_to_js_volume_changed() -> void:
	## Category: Godot -> JS
	## Scenario: AudioManager emits volume_changed (e.g., Music, 0.5).
	## Expected Result: Executes eval("document.getElementById('music-slider').value = 0.5").
	var bridge: Node = _create_active_bridge()
	
	AudioManager.volume_changed.emit(AudioConstants.BUS_MUSIC, 0.5)
	assert_called(bridge.js_bridge_wrapper.eval.bind("document.getElementById('music-slider').value = 0.5", false))


func test_tc_awb_07_godot_to_js_mute_toggled() -> void:
	## Category: Godot -> JS
	## Scenario: AudioManager emits mute_toggled (e.g., SFX, true).
	## Expected Result: Executes eval("document.getElementById('mute-sfx').checked = false") (inverted).
	var bridge: Node = _create_active_bridge()
	
	AudioManager.mute_toggled.emit(AudioConstants.BUS_SFX, true)
	assert_called(bridge.js_bridge_wrapper.eval.bind("document.getElementById('mute-sfx').checked = false", false))

# ==========================================
# JS -> GODOT TESTS
# ==========================================

func test_tc_awb_08_js_to_godot_invalid_volume_args() -> void:
	## Category: JS -> Godot
	## Scenario: JS sends invalid volume args to the volume callback (e.g., empty, string).
	## Expected Result: _validate_volume_args returns -1.0, logs error, returns early.
	var bridge: Node = _create_active_bridge()
	
	# Passing an empty array to trigger the invalid args check natively
	assert_eq(bridge._validate_volume_args([]), -1.0)


func test_tc_awb_09_js_to_godot_valid_volume_change() -> void:
	## Category: JS -> Godot
	## Scenario: JS sends valid volume change (e.g., Master, 0.75).
	## Expected Result: Value is clamped (0.0 to 1.0). Calls AudioManager.set_volume, apply, save.
	var bridge: Variant = _create_spy_bridge()
	
	stub(bridge, "_validate_volume_args").to_return(0.75)
	bridge._on_change_volume_js([], AudioConstants.BUS_MASTER)

	assert_eq(AudioManager.master_volume, 0.75)


func test_tc_awb_10_js_to_godot_blocked_by_parent_mute() -> void:
	## Category: JS -> Godot
	## Scenario: JS attempts to change a sub-bus (e.g., Music) while AudioManager.master_muted is true.
	## Expected Result: Returns early. Blocks the sub-bus adjustment.
	var bridge: Variant = _create_spy_bridge()
	stub(bridge, "_validate_volume_args").to_return(0.5)
	
	AudioManager.master_muted = true
	var initial_music_vol: float = AudioManager.music_volume
	
	bridge._on_change_volume_js([], AudioConstants.BUS_MUSIC)
	
	assert_eq(AudioManager.music_volume, initial_music_vol) # Remains unchanged


func test_tc_awb_11_js_to_godot_valid_mute_toggle() -> void:
	## Category: JS -> Godot
	## Scenario: JS sends valid mute toggle (e.g., [[true]] -> HTML checked).
	## Expected Result: Converts HTML checked state to Godot mute state (inverted). Updates AudioManager.
	var bridge: Variant = _create_spy_bridge()
	
	stub(bridge, "_validate_mute_args").to_return(true) # HTML true = checked = unmuted
	bridge._on_toggle_mute_js([], AudioConstants.BUS_MASTER)
	
	assert_false(AudioManager.master_muted)


func test_tc_awb_12_js_to_godot_invalid_mute_args() -> void:
	## Category: JS -> Godot
	## Scenario: JS sends invalid mute args (e.g., empty).
	## Expected Result: _validate_mute_args returns null, logs error, returns early.
	var bridge: Node = _create_active_bridge()
	
	assert_null(bridge._validate_mute_args([]))


func test_tc_awb_13_js_to_godot_back_button() -> void:
	## Category: JS -> Godot
	## Scenario: Browser triggers _on_audio_back_button_pressed_js.
	## Expected Result: Emits the web_back_requested signal.
	var bridge: Node = _create_active_bridge()
	
	watch_signals(bridge)
	bridge._on_audio_back_button_pressed_js([])
	assert_signal_emitted(bridge, "web_back_requested")


func test_tc_awb_14_js_to_godot_reset_button() -> void:
	## Category: JS -> Godot
	## Scenario: Browser triggers _on_audio_reset_js.
	## Expected Result: Emits the web_reset_requested signal.
	var bridge: Node = _create_active_bridge()
	
	watch_signals(bridge)
	bridge._on_audio_reset_js([])
	assert_signal_emitted(bridge, "web_reset_requested")


# ==========================================
# OPTIONS MENU DOM RESTORE (#1165)
# ==========================================

func test_tc_awb_15_restore_options_menu_dom_shows_all_five() -> void:
	## Category: Public API
	## Scenario: Audio Settings falls back to restore_options_menu_dom() on Back.
	## Expected Result: One eval() shows exactly SettingsMenuBase.OPTIONS_MENU_OVERLAY_IDS,
	## including controls-button, and hides nothing.
	var bridge: Node = _create_active_bridge()
	bridge.restore_options_menu_dom()

	assert_called_count(bridge.js_bridge_wrapper.eval, 1)
	var params: Array = get_call_parameters(bridge.js_bridge_wrapper, "eval")
	var code: String = params[0]
	assert_eq(
		code, SettingsMenuBase._build_overlay_js(SettingsMenuBase.OPTIONS_MENU_OVERLAY_IDS, [])
	)
	for id: String in SettingsMenuBase.OPTIONS_MENU_OVERLAY_IDS:
		assert_true(
			code.contains("getElementById('%s').style.display = 'block'" % id), id + " shown"
		)
	assert_eq(code.count("'block'"), 5, "Exactly the five Options buttons are shown")
	assert_false(code.contains("'none'"), "Nothing is hidden")


func test_tc_awb_16_restore_options_menu_dom_no_js_window() -> void:
	## Category: Public API
	## Scenario: restore_options_menu_dom() is called while js_window is null.
	## Expected Result: Returns early without calling eval().
	var bridge: Node = _create_active_bridge()
	bridge.js_window = null
	bridge.restore_options_menu_dom()

	assert_not_called(bridge.js_bridge_wrapper, "eval")


func test_tc_awb_17_restore_options_menu_dom_after_window_recovery() -> void:
	## Category: Public API
	## Scenario: restore_options_menu_dom() is called with no js_window, then again once the
	## window is available.
	## Expected Result: The first call makes no eval(); the second shows exactly the five
	## Options buttons in one eval() run in the global JavaScript context, and hides nothing.
	var bridge: Node = _create_active_bridge()
	var window: Variant = bridge.js_window
	bridge.js_window = null
	bridge.restore_options_menu_dom()
	assert_not_called(bridge.js_bridge_wrapper, "eval")

	bridge.js_window = window
	bridge.restore_options_menu_dom()

	assert_called_count(bridge.js_bridge_wrapper.eval, 1)
	var params: Array = get_call_parameters(bridge.js_bridge_wrapper, "eval")
	assert_true(params[1], "DOM restoration runs in the global JavaScript context")
	var code: String = params[0]
	assert_eq(code.count("'block'"), 5)
	assert_false(code.contains("difficulty-slider"), "Gameplay controls remain untouched")
	assert_false(code.contains("'none'"), "Restoring Options must not hide another overlay")


# ==========================================
# PARENT-MUTE GUARDS (Issue #1154)
# ==========================================
# Both guards ask AudioManager.get_muted_ancestor(). A change to a bus locked by a muted
# ancestor is rejected, the DOM control is resynced, and the warning names the ancestor
# (Master before SFX), exactly as before the change.

const GUARD_CASES: Array = [
	["Music", ["Master"], "Master"],
	["SFX", ["Master"], "Master"],
	["SFX_Weapon", ["Master"], "Master"],
	["SFX_Rotors", ["Master"], "Master"],
	["SFX_Menu", ["Master"], "Master"],
	["SFX_Weapon", ["SFX"], "SFX"],
	["SFX_Rotors", ["SFX"], "SFX"],
	["SFX_Menu", ["SFX"], "SFX"],
	["SFX_Menu", ["Master", "SFX"], "Master"],
]
const BRIDGE_BUSES: Array = ["Master", "Music", "SFX", "SFX_Weapon", "SFX_Rotors", "SFX_Menu"]


## Collects every logged line while it is added with OS.add_logger().
class LogCapture:
	extends Logger
	var lines: Array[String] = []
	var _mutex: Mutex = Mutex.new()

	func _log_message(message: String, _error: bool) -> void:
		_mutex.lock()
		lines.append(message)
		_mutex.unlock()

	## Returns true if any captured line contains [param text].
	func has_text(text: String) -> bool:
		_mutex.lock()
		var found: bool = false
		for line: String in lines:
			if line.contains(text):
				found = true
				break
		_mutex.unlock()
		return found


## Mutes exactly [param muted_buses] in AudioManager.
func _set_bridge_mutes(muted_buses: Array) -> void:
	for bus: String in BRIDGE_BUSES:
		AudioManager.set_muted(bus, bus in muted_buses)


func test_tc_awb_18_volume_change_blocked_by_muted_ancestor(
	params: Array = use_parameters(GUARD_CASES)
) -> void:
	## Category: JS -> Godot
	## Scenario: JS changes the volume of a bus whose parent (Master or SFX) is muted.
	## Expected Result: The volume is unchanged, the DOM slider is resynced to it, and the
	## warning names the locking ancestor.
	var bus: String = params[0]
	var bridge: Variant = _create_spy_bridge()
	stub(bridge, "_validate_volume_args").to_return(0.25)
	_set_bridge_mutes(params[1])
	var before: Dictionary = AudioManager.get_bus_state(bus)
	Globals.settings.current_log_level = Globals.LogLevel.WARNING
	var log_capture: LogCapture = LogCapture.new()
	OS.add_logger(log_capture)
	bridge._on_change_volume_js([0.25], bus)
	OS.remove_logger(log_capture)

	assert_eq(AudioManager.get_bus_state(bus), before, "%s must not change." % bus)
	assert_called(bridge, "_on_godot_volume_changed", [bus, before["volume"]])
	assert_true(
		log_capture.has_text("Warning dialog: %s muted, cannot adjust sub-volume" % params[2]),
		"%s: warning must name %s." % [bus, params[2]]
	)
	if params[2] == "Master":
		assert_false(log_capture.has_text("Warning dialog: SFX muted"), "Master is reported first.")


func test_tc_awb_19_mute_toggle_blocked_by_muted_ancestor(
	params: Array = use_parameters(GUARD_CASES)
) -> void:
	## Category: JS -> Godot
	## Scenario: JS toggles the mute of a bus whose parent (Master or SFX) is muted.
	## Expected Result: The mute state is unchanged, the DOM checkbox is resynced to it, and
	## the warning names the locking ancestor.
	var bus: String = params[0]
	var bridge: Variant = _create_spy_bridge()
	_set_bridge_mutes(params[1])
	var before: Dictionary = AudioManager.get_bus_state(bus)
	# HTML checked = unmuted: ask for the opposite of the current state.
	stub(bridge, "_validate_mute_args").to_return(before["muted"])
	# _set_bridge_mutes() already sent mute_toggled for this bus to the connected bridge, so
	# count the matching resync calls from here and require exactly one more.
	var resync_args: Array = [bus, before["muted"]]
	var resyncs_before: int = get_call_count(bridge, "_on_godot_mute_toggled", resync_args)
	Globals.settings.current_log_level = Globals.LogLevel.WARNING
	var log_capture: LogCapture = LogCapture.new()
	OS.add_logger(log_capture)
	await bridge._on_toggle_mute_js([], bus)
	OS.remove_logger(log_capture)

	assert_eq(AudioManager.get_bus_state(bus), before, "%s must not change." % bus)
	assert_eq(
		get_call_count(bridge, "_on_godot_mute_toggled", resync_args),
		resyncs_before + 1,
		"%s: the rejected toggle must resync the DOM checkbox once." % bus
	)
	assert_true(
		log_capture.has_text("Warning dialog: %s muted, cannot adjust sub-mute state" % params[2]),
		"%s: warning must name %s." % [bus, params[2]]
	)
	if params[2] == "Master":
		assert_false(log_capture.has_text("Warning dialog: SFX muted"), "Master is reported first.")


func test_tc_awb_20_unlocked_buses_accept_changes(
	params: Array = use_parameters(
		[
			["Master", ["Master"]],
			["Music", ["Music", "SFX"]],
			["SFX", ["SFX_Weapon"]],
			["SFX_Weapon", ["SFX_Weapon", "Music"]],
			["SFX_Rotors", ["SFX_Menu"]],
		]
	)
) -> void:
	## Category: JS -> Godot
	## Scenario: JS changes a bus whose own, sibling or child bus is muted, but no ancestor.
	## Expected Result: The change is applied and no parent-mute warning is logged.
	var bus: String = params[0]
	var bridge: Variant = _create_spy_bridge()
	stub(bridge, "_validate_volume_args").to_return(0.66)
	_set_bridge_mutes(params[1])
	Globals.settings.current_log_level = Globals.LogLevel.WARNING
	var log_capture: LogCapture = LogCapture.new()
	OS.add_logger(log_capture)
	bridge._on_change_volume_js([0.66], bus)
	OS.remove_logger(log_capture)

	assert_almost_eq(AudioManager.get_volume(bus), 0.66, 0.0001, "%s volume applied." % bus)
	assert_false(log_capture.has_text("Warning dialog:"), "%s: no parent-mute warning." % bus)


# ==========================================
# BUS TABLE, REGISTRATION AND SYNC (#1187)
# ==========================================


## Creates a bridge whose create_callback() returns the real Callable, so the callbacks the
## bridge stores on window can be called directly.
func _create_callable_bridge() -> Node:
	var bridge: Node = AudioWebBridge.new()
	bridge.os_wrapper = WebOSWrapper.new()
	bridge.js_bridge_wrapper = CallableJSBridgeWrapper.new()
	add_child_autofree(bridge)
	return bridge


func test_tc_awb_21_bus_table_covers_every_bus() -> void:
	## Category: Bus table
	## Scenario: Read AudioWebBridge.BUS_DOM.
	## Expected Result: One entry per bus in AudioConstants.BUS_CONFIG, with the slider ID, mute
	## ID and window.* names the HTML uses, and no ID or name used twice.
	var table: Dictionary = AudioWebBridge.BUS_DOM
	assert_eq(table.size(), AudioConstants.BUS_CONFIG.size(), "One entry per configured bus")

	var seen: Array[String] = []
	for bus: String in AudioConstants.BUS_CONFIG.keys():
		assert_true(table.has(bus), "BUS_DOM has an entry for " + bus)
		if not table.has(bus):
			continue
		var entry: Dictionary = table[bus]
		var expected: Array = EXPECTED_BUS_DOM[bus]
		assert_eq(entry.get("volume_cb"), expected[0], bus + " volume callback name")
		assert_eq(entry.get("mute_cb"), expected[1], bus + " mute callback name")
		assert_eq(entry.get("slider"), expected[2], bus + " slider ID")
		assert_eq(entry.get("mute"), expected[3], bus + " mute ID")
		for key: String in ["volume_cb", "mute_cb", "slider", "mute"]:
			var value: String = entry.get(key, "")
			assert_false(value in seen, "%s %s '%s' is unique" % [bus, key, value])
			seen.append(value)


func test_tc_awb_22_registration_sets_all_14_window_names() -> void:
	## Category: Initialization
	## Scenario: A valid web environment runs _ready().
	## Expected Result: All 14 window.* names are set, and _js_callbacks keeps a reference to
	## each one so it isn't garbage-collected.
	var bridge: Node = _create_callable_bridge()
	var window: Dictionary = bridge.js_window

	var names: Array[String] = ["audioBackPressed", "audioResetPressed"]
	for bus: String in EXPECTED_BUS_DOM.keys():
		names.append(EXPECTED_BUS_DOM[bus][0])
		names.append(EXPECTED_BUS_DOM[bus][1])

	assert_eq(bridge._js_callbacks.size(), 14, "14 callbacks are kept")
	for name: String in names:
		assert_true(window.has(name), "window.%s is set" % name)
		assert_true(bridge._js_callbacks.has(name), "%s is kept in _js_callbacks" % name)
		if window.has(name) and bridge._js_callbacks.has(name):
			assert_eq(window[name], bridge._js_callbacks[name], name + " is the same reference")


func test_tc_awb_23_volume_callback_reaches_its_own_bus(
	params: Variant = use_parameters(BRIDGE_BUSES)
) -> void:
	## Category: JS -> Godot
	## Scenario: The page calls window.change<Bus>Volume([0.4]).
	## Expected Result: Only that bus changes to 0.4; the bound bus arrives after the JS args.
	var bus: String = params
	var bridge: Node = _create_callable_bridge()
	var callback: Callable = bridge.js_window[EXPECTED_BUS_DOM[bus][0]]

	callback.call([[0.4]])

	for other: String in BRIDGE_BUSES:
		var expected: float = 0.4 if other == bus else 1.0
		assert_almost_eq(
			AudioManager.get_volume(other), expected, 0.0001, "%s after %s callback" % [other, bus]
		)


func test_tc_awb_24_mute_callback_reaches_its_own_bus(
	params: Variant = use_parameters(BRIDGE_BUSES)
) -> void:
	## Category: JS -> Godot
	## Scenario: The page calls window.toggleMute<Bus>([false]) (unchecked = muted).
	## Expected Result: Only that bus is muted; the bound bus arrives after the JS args.
	var bus: String = params
	var bridge: Node = _create_callable_bridge()
	var callback: Callable = bridge.js_window[EXPECTED_BUS_DOM[bus][1]]

	callback.call([[false]])
	await get_tree().process_frame

	for other: String in BRIDGE_BUSES:
		assert_eq(AudioManager.get_muted(other), other == bus, "%s after %s callback" % [other, bus])


func test_tc_awb_25_button_callbacks_emit_their_signals() -> void:
	## Category: JS -> Godot
	## Scenario: The page calls window.audioBackPressed() and window.audioResetPressed().
	## Expected Result: The registered callbacks emit web_back_requested and
	## web_reset_requested.
	var bridge: Node = _create_callable_bridge()
	watch_signals(bridge)

	(bridge.js_window["audioBackPressed"] as Callable).call([])
	(bridge.js_window["audioResetPressed"] as Callable).call([])

	assert_signal_emitted(bridge, "web_back_requested")
	assert_signal_emitted(bridge, "web_reset_requested")


func test_tc_awb_26_sync_all_to_dom_pushes_every_bus() -> void:
	## Category: Public API
	## Scenario: Each bus has its own volume and mute state, then sync_all_to_dom() runs.
	## Expected Result: One volume and one mute update per bus, with the current values.
	var bridge: Node = _create_callable_bridge()
	var js: CallableJSBridgeWrapper = bridge.js_bridge_wrapper
	var volumes: Dictionary = {}
	var step: float = 0.1
	for bus: String in BRIDGE_BUSES:
		AudioManager.set_bus_state(bus, step, bus in ["Music", "SFX_Rotors"])
		volumes[bus] = AudioManager.get_volume(bus)
		step += 0.1
	js.eval_calls.clear()

	bridge.sync_all_to_dom()

	assert_eq(js.eval_calls.size(), 12, "6 volume + 6 mute updates")
	for bus: String in BRIDGE_BUSES:
		var slider: String = EXPECTED_BUS_DOM[bus][2]
		var mute: String = EXPECTED_BUS_DOM[bus][3]
		var checked: String = "false" if bus in ["Music", "SFX_Rotors"] else "true"
		assert_has(
			js.eval_calls,
			"document.getElementById('%s').value = %s" % [slider, str(volumes[bus])],
			bus + " volume pushed"
		)
		assert_has(
			js.eval_calls,
			"document.getElementById('%s').checked = %s" % [mute, checked],
			bus + " mute pushed"
		)


func test_tc_awb_27_sync_all_to_dom_no_js_window() -> void:
	## Category: Public API
	## Scenario: sync_all_to_dom() is called while js_window is null.
	## Expected Result: Returns early without calling eval().
	var bridge: Node = _create_active_bridge()
	bridge.js_window = null
	bridge.sync_all_to_dom()

	assert_not_called(bridge.js_bridge_wrapper, "eval")


## AWB-28 | Opening the overlay refreshes both controls from state set before the bridge could
## receive any AudioManager signals, such as settings restored at startup.
func test_tc_awb_28_show_syncs_preexisting_audio_state() -> void:
	AudioManager.set_bus_state(AudioConstants.BUS_SFX_WEAPON, 0.25, true)
	var bridge: Node = _create_callable_bridge()
	var js: CallableJSBridgeWrapper = bridge.js_bridge_wrapper
	js.eval_calls.clear()

	bridge.toggle_dom_visibility(true)

	assert_has(js.eval_calls, "document.getElementById('weapon-slider').value = 0.25")
	assert_has(js.eval_calls, "document.getElementById('mute-weapon').checked = false")
	assert_does_not_have(js.eval_calls, "document.getElementById('mute-weapon').checked = true")


## AWB-29 | A missing browser window makes both visibility requests safe no-ops.
func test_tc_awb_29_visibility_without_js_window() -> void:
	var bridge: Node = _create_active_bridge()
	bridge.js_window = null

	bridge.toggle_dom_visibility(true)
	bridge.toggle_dom_visibility(false)

	assert_not_called(bridge.js_bridge_wrapper, "eval")


## AWB-30 | Invalid browser inputs do not update the mixer or write values back to the page.
func test_tc_awb_30_registered_callbacks_ignore_invalid_payloads() -> void:
	var bus: String = AudioConstants.BUS_SFX_ROTORS
	AudioManager.set_bus_state(bus, 0.5, true)
	var bridge: Node = _create_callable_bridge()
	var js: CallableJSBridgeWrapper = bridge.js_bridge_wrapper
	var volume_callback: Callable = bridge.js_window["changeRotorsVolume"]
	var mute_callback: Callable = bridge.js_window["toggleMuteRotors"]

	for payload: Array in [[], [[]], [["0"]]]:
		volume_callback.call(payload)
		await mute_callback.call(payload)
		assert_eq(AudioManager.get_volume(bus), 0.5, "Volume unchanged for %s" % [payload])
		assert_true(AudioManager.get_muted(bus), "Mute unchanged for %s" % [payload])

	assert_eq(js.eval_calls, [], "Invalid input must not trigger DOM writes")


## AWB-31 | The registered volume callback clamps both ends of the slider range.
func test_tc_awb_31_registered_volume_callback_clamps_input(
	params: Array = use_parameters([[-0.5, 0.0], [1.5, 1.0]])
) -> void:
	var bus: String = AudioConstants.BUS_MUSIC
	AudioManager.set_bus_state(bus, 0.5, false)
	var bridge: Node = _create_callable_bridge()
	var volume_callback: Callable = bridge.js_window["changeMusicVolume"]

	volume_callback.call([[params[0]]])

	assert_eq(AudioManager.get_volume(bus), params[1])


## AWB-32 | A JS volume change saves to this suite's test file, never to the real
## user://settings.cfg, so local GUT runs leave the player's audio settings alone.
func test_tc_awb_32_saves_go_to_test_config() -> void:
	var bridge: Node = _create_callable_bridge()
	var volume_callback: Callable = bridge.js_window["changeSfxVolume"]

	volume_callback.call([[0.3]])

	assert_eq(AudioManager.current_config_path, TEST_CONFIG_PATH, "Saves target the test file")
	assert_true(FileAccess.file_exists(TEST_CONFIG_PATH), "The volume change was saved there")
	assert_ne(TEST_CONFIG_PATH, Settings.CONFIG_PATH, "The test file is not the real settings file")




# ==========================================
# TEST-BUILD GATE (#1190)
# ==========================================


## WHY: Reports exactly the given feature tags, so a test can stand in for one export preset.
class FeatureOSWrapper:
	extends OSWrapper
	var features: Array = []

	func _init(p_features: Array = []) -> void:
		features = p_features

	func has_feature(feature: String) -> bool:
		return features.has(feature)


## AWB-33 | Web test build ("web" and "ci", like Web_test and Web_thread_off): the bridge
## stays, registers all 14 window.* callbacks and connects to both AudioManager signals,
## even when the build also has an unrelated feature tag.
func test_tc_awb_33_web_and_ci_starts_bridge(
	params: Array = use_parameters([["web", "ci"], ["web", "ci", "threads"]])
) -> void:
	var bridge: Node = AudioWebBridge.new()
	bridge.os_wrapper = FeatureOSWrapper.new(params)
	bridge.js_bridge_wrapper = CallableJSBridgeWrapper.new()
	add_child_autofree(bridge)

	assert_false(bridge.is_queued_for_deletion(), "The bridge stays in a web test build")
	var expected_names: Array[String] = [
		AudioWebBridge.BACK_CALLBACK_NAME, AudioWebBridge.RESET_CALLBACK_NAME
	]
	for bus: String in EXPECTED_BUS_DOM.keys():
		expected_names.append(EXPECTED_BUS_DOM[bus][0])
		expected_names.append(EXPECTED_BUS_DOM[bus][1])
	assert_eq(bridge._js_callbacks.size(), 14, "14 callbacks registered")
	for window_name: String in expected_names:
		assert_true(bridge.js_window.has(window_name), "window.%s registered" % window_name)
		assert_true(bridge._js_callbacks.has(window_name), "window.%s kept referenced" % window_name)
	assert_true(AudioManager.volume_changed.is_connected(bridge._on_godot_volume_changed))
	assert_true(AudioManager.mute_toggled.is_connected(bridge._on_godot_mute_toggled))


## AWB-34 | Any build without both "web" and "ci" frees the bridge before it touches
## JavaScript or AudioManager: the player build (Web: "web" only), Web_benchmark ("web" and
## "benchmark"), "ci" without "web", desktop (no tags), and a web build with a similar tag
## ("ci_preview"). A later volume or mute change runs no eval().
func test_tc_awb_34_without_web_and_ci_frees_bridge_untouched(
	params: Array = use_parameters([["web"], ["web", "benchmark"], ["ci"], [], ["web", "ci_preview"]])
) -> void:
	var bridge: Node = AudioWebBridge.new()
	bridge.os_wrapper = FeatureOSWrapper.new(params)
	var mock_js_bridge: Variant = double(JavaScriptBridgeWrapper).new()
	stub(mock_js_bridge, "get_interface").to_return({"is_valid_mock": true})
	stub(mock_js_bridge, "create_callback").to_return("mock_callback")
	bridge.js_bridge_wrapper = mock_js_bridge
	add_child_autofree(bridge)

	assert_true(bridge.is_queued_for_deletion(), "Features %s: the bridge frees itself" % [params])
	assert_not_called(mock_js_bridge, "get_interface")
	assert_not_called(mock_js_bridge, "create_callback")
	assert_null(bridge.js_window, "No window interface")
	assert_true(bridge._js_callbacks.is_empty(), "No window.* callbacks registered")
	assert_false(AudioManager.volume_changed.is_connected(bridge._on_godot_volume_changed))
	assert_false(AudioManager.mute_toggled.is_connected(bridge._on_godot_mute_toggled))

	AudioManager.volume_changed.emit(AudioConstants.BUS_MUSIC, 0.5)
	AudioManager.mute_toggled.emit(AudioConstants.BUS_SFX, true)
	assert_not_called(mock_js_bridge, "eval")

	await wait_process_frames(1)
	assert_false(is_instance_valid(bridge), "Features %s: the bridge was freed" % [params])
