## audio_web_bridge.gd
## Test-only autoload for the Playwright audio tests.
## Bridges the hidden Audio test controls in the HTML page to the AudioManager, and syncs
## Godot state to those controls. It starts only in test builds (web with the "ci" feature:
## Web_test, Web_thread_off) and frees itself everywhere else, including the player build
## (Web) and Web_benchmark (#1190). The game works without it: every caller checks that
## /root/AudioWebBridge exists before using it.
extends Node

# Custom signals for the UI to listen to
## Emitted when a web back request is received.
signal web_back_requested
## Emitted when a web reset is requested.
signal web_reset_requested

## The one place each bus's DOM IDs and window.* callback names are defined (#1187).
## "slider" and "mute" are the HTML element IDs; "volume_cb" and "mute_cb" are the window
## properties the HTML calls. Every key of AudioConstants.BUS_CONFIG needs an entry here.
const BUS_DOM: Dictionary = {
	AudioConstants.BUS_MASTER:
	{
		"slider": "master-slider",
		"mute": "mute-master",
		"volume_cb": "changeMasterVolume",
		"mute_cb": "toggleMuteMaster"
	},
	AudioConstants.BUS_MUSIC:
	{
		"slider": "music-slider",
		"mute": "mute-music",
		"volume_cb": "changeMusicVolume",
		"mute_cb": "toggleMuteMusic"
	},
	AudioConstants.BUS_SFX:
	{
		"slider": "sfx-slider",
		"mute": "mute-sfx",
		"volume_cb": "changeSfxVolume",
		"mute_cb": "toggleMuteSfx"
	},
	AudioConstants.BUS_SFX_WEAPON:
	{
		"slider": "weapon-slider",
		"mute": "mute-weapon",
		"volume_cb": "changeWeaponVolume",
		"mute_cb": "toggleMuteWeapon"
	},
	AudioConstants.BUS_SFX_ROTORS:
	{
		"slider": "rotors-slider",
		"mute": "mute-rotors",
		"volume_cb": "changeRotorsVolume",
		"mute_cb": "toggleMuteRotors"
	},
	AudioConstants.BUS_SFX_MENU:
	{
		"slider": "menu-slider",
		"mute": "mute-menu",
		"volume_cb": "changeMenuVolume",
		"mute_cb": "toggleMuteMenu"
	}
}

## DOM ID of the Audio overlay's Back button.
const BACK_BUTTON_ID: String = "audio-back-button"
## DOM ID of the Audio overlay's Reset button.
const RESET_BUTTON_ID: String = "audio-reset-button"

## window.* name of the Back button callback.
const BACK_CALLBACK_NAME: String = "audioBackPressed"
## window.* name of the Reset button callback.
const RESET_CALLBACK_NAME: String = "audioResetPressed"

var os_wrapper: OSWrapper = OSWrapper.new()
var js_bridge_wrapper: JavaScriptBridgeWrapper = JavaScriptBridgeWrapper.new()
var js_window: Variant

## JS callback references keyed by window.* name. They must stay referenced here, or the JS
## callbacks get garbage-collected.
var _js_callbacks: Dictionary[String, Variant] = {}


## Initializes the test bridge.
## Frees itself unless this is a web test build (both the "web" and "ci" features), so the
## player build and the benchmark build register no window.* callbacks, make no AudioManager
## connections and run no eval() (#1190).
## Otherwise, registers JS callbacks and connects to AudioManager signals.
## :rtype: void
func _ready() -> void:
	# 1. Self-destruct unless this is a web test build
	if not (os_wrapper.has_feature("web") and os_wrapper.has_feature("ci")):
		queue_free()
		return

	js_window = js_bridge_wrapper.get_interface("window")
	if not js_window:
		Globals.log_message(
			"AudioWebBridge: Failed to get JS window interface.", Globals.LogLevel.ERROR
		)
		return

	# 2. Register all JS -> Godot Callbacks
	_register_all_callbacks()

	# 3. Connect Godot -> JS Sync Signals
	AudioManager.volume_changed.connect(_on_godot_volume_changed)
	AudioManager.mute_toggled.connect(_on_godot_mute_toggled)

	Globals.log_message("AudioWebBridge initialized successfully.", Globals.LogLevel.DEBUG)


# ==========================================
# PUBLIC API (Called by audio_settings.gd)
# ==========================================


## Toggles visibility of all audio DOM overlays in the HTML shell with one eval() call.
##
## Instantly syncs Godot values to the DOM when shown.
##
## [param show]: Pass true to display elements ("block"), false to hide ("none").
func toggle_dom_visibility(show: bool) -> void:
	if not js_window:
		return

	var ids: Array[String] = _get_overlay_ids()
	var code: String = (
		SettingsMenuBase._build_overlay_js(ids, [])
		if show
		else SettingsMenuBase._build_overlay_js([], ids)
	)
	js_bridge_wrapper.eval(code, true)

	# If showing the menu, immediately sync the DOM to current Godot values
	if show:
		sync_all_to_dom()


# ==========================================
# GODOT -> JS (Updating the DOM)
# ==========================================


## Signal listener for AudioManager.volume_changed.
## Injects JavaScript to update the corresponding HTML range input.
## :param bus_name: The name of the audio bus.
## :type bus_name: String
## :param value: The new volume level (0.0 to 1.0).
## :type value: float
## :rtype: void
func _on_godot_volume_changed(bus_name: String, value: float) -> void:
	if not js_window:
		return
	var dom_id: String = _get_slider_id_for_bus(bus_name)
	if dom_id != "":
		js_bridge_wrapper.eval("document.getElementById('%s').value = %s" % [dom_id, str(value)])


## Signal listener for AudioManager.mute_toggled.
## Injects JavaScript to update the corresponding HTML checkbox.
## Note: Godot tracks "muted" (true = silent), while HTML tracks "checked" (true = sound on).
## :param bus_name: The name of the audio bus.
## :type bus_name: String
## :param is_muted: The new muted state.
## :type is_muted: bool
## :rtype: void
func _on_godot_mute_toggled(bus_name: String, is_muted: bool) -> void:
	if not js_window:
		return
	var dom_id: String = _get_mute_id_for_bus(bus_name)
	if dom_id != "":
		js_bridge_wrapper.eval(
			"document.getElementById('%s').checked = %s" % [dom_id, str(not is_muted).to_lower()]
		)


## Pushes every bus's volume and mute state to the HTML overlay.
## Called when the overlay is shown, and after a global reset so Playwright reads the
## correct values.
## :rtype: void
func sync_all_to_dom() -> void:
	if not js_window:
		return
	for bus: String in AudioConstants.BUS_CONFIG.keys():
		var state: Dictionary = AudioManager.get_bus_state(bus)
		_on_godot_volume_changed(bus, state["volume"])
		_on_godot_mute_toggled(bus, state["muted"])


# ==========================================
# JS -> GODOT (Handling Browser Inputs)
# ==========================================


## Handler for when an HTML range slider is moved. Registered once per bus, with the bus
## bound after the JS arguments.
## Validates the input and updates the AudioManager if parent buses allow it.
## :param args: Raw arguments passed from JavaScript.
## :type args: Array
## :param bus_name: The target audio bus.
## :type bus_name: String
## :rtype: void
func _on_change_volume_js(args: Array, bus_name: String) -> void:
	var value := _validate_volume_args(args)
	if value < 0.0:
		return

	# A muted ancestor locks this bus (Issue #1154): reject the change and resync the DOM
	var locked_by: String = AudioManager.get_muted_ancestor(bus_name)
	if not locked_by.is_empty():
		Globals.log_message(
			"Warning dialog: %s muted, cannot adjust sub-volume" % locked_by,
			Globals.LogLevel.WARNING
		)
		# Resync DOM to actual Godot value
		_on_godot_volume_changed(bus_name, AudioManager.get_volume(bus_name))
		return

	# Programmatic call (Issue #1042): the bridge is never a manual interaction, whatever has
	# focus in an open menu, so auto-mute stays silent and no feedback hold is scheduled.
	# AudioManager applies the rule and writes the mixer; no separate apply_volume_to_bus().
	AudioManager.change_volume(bus_name, value, false)
	AudioManager.save_volumes()


## Handler for when an HTML mute checkbox is toggled. Registered once per bus, with the bus
## bound after the JS arguments.
## Validates the input, checks parent mute states, and updates the AudioManager.
## :param args: Raw arguments passed from JavaScript.
## :type args: Array
## :param bus_name: The target audio bus.
## :type bus_name: String
## :rtype: void
func _on_toggle_mute_js(args: Array, bus_name: String) -> void:
	var checked: Variant = _validate_mute_args(args)
	if checked == null:
		return

	# A muted ancestor locks this bus (Issue #1154): reject the change and resync the DOM
	var locked_by: String = AudioManager.get_muted_ancestor(bus_name)
	if not locked_by.is_empty():
		Globals.log_message(
			"Warning dialog: %s muted, cannot adjust sub-mute state" % locked_by,
			Globals.LogLevel.WARNING
		)
		# Force the HTML DOM checkbox to revert to its previous (muted) state
		_on_godot_mute_toggled(bus_name, AudioManager.get_muted(bus_name))
		return

	var is_muted: bool = not bool(checked)  # Checkbox checked = unmuted

	# --- RESTORED UI LOGGING ---
	var log_name: String = bus_name.to_lower().replace("sfx_", "")
	Globals.log_message(
		"%s mute button toggled to: %s" % [log_name, str(bool(checked)).to_lower()],
		Globals.LogLevel.DEBUG
	)

	# Shared pipeline with the menu (Issue #1048). Programmatic: silent, immediate cutoff.
	# Unmuting at zero restores an audible volume (Issue #1046); the DOM slider follows
	# through the volume_changed signal.
	await AudioManager.toggle_mute(bus_name, is_muted, false)
	AudioManager.save_volumes()


## JS Callback for the HTML Back button.
## Emits a signal for the UI to handle menu navigation.
## :param _args: Unused raw arguments passed from JavaScript.
## :type _args: Array
## :rtype: void
func _on_audio_back_button_pressed_js(_args: Array) -> void:
	web_back_requested.emit()


## JS Callback for the HTML Reset button.
## Emits a signal for the UI to handle default restoration.
## :param _args: Unused raw arguments passed from JavaScript.
## :type _args: Array
## :rtype: void
func _on_audio_reset_js(_args: Array) -> void:
	web_reset_requested.emit()


# ==========================================
# HELPERS
# ==========================================


## Registers all 14 JavaScript callbacks: the two buttons, then a volume and a mute callback
## per bus in BUS_DOM, each with its bus bound after the JS arguments.
## :rtype: void
func _register_all_callbacks() -> void:
	_register_js_callback(_on_audio_back_button_pressed_js, BACK_CALLBACK_NAME)
	_register_js_callback(_on_audio_reset_js, RESET_CALLBACK_NAME)

	for bus: String in BUS_DOM.keys():
		var entry: Dictionary = BUS_DOM[bus]
		_register_js_callback(_on_change_volume_js.bind(bus), entry["volume_cb"])
		_register_js_callback(_on_toggle_mute_js.bind(bus), entry["mute_cb"])


## Creates a JavaScript wrapper for a Callable, exposes it on window, and keeps a reference
## in _js_callbacks so it isn't garbage-collected.
## :param callable: The GDScript callable to wrap. A bound bus comes after the JS arguments.
## :type callable: Callable
## :param window_property: The desired property name on the JS 'window' object.
## :type window_property: String
## :rtype: void
func _register_js_callback(callable: Callable, window_property: String) -> void:
	var callback: Variant = js_bridge_wrapper.create_callback(callable)
	js_window[window_property] = callback
	_js_callbacks[window_property] = callback


## Validates volume arguments passed from JavaScript.
## Ensures the payload is a JS array (or Array) holding a number, and clamps it to 0.0-1.0.
## :param args: Raw arguments passed from JavaScript.
## :type args: Array
## :rtype: float (-1.0 on failure)
func _validate_volume_args(args: Array) -> float:
	var value: Variant = JsArgs.first_number(args)
	if value == null:
		Globals.log_message("AudioWebBridge: Invalid volume args", Globals.LogLevel.ERROR)
		return -1.0
	return clamp(float(value), 0.0, 1.0)


## Validates mute arguments passed from JavaScript.
## Ensures the payload is a JS array (or Array) holding a bool, int or float (checkbox state).
## :param args: Raw arguments passed from JavaScript.
## :type args: Array
## :rtype: Variant (null on failure, bool on success)
func _validate_mute_args(args: Array) -> Variant:
	var checked: Variant = JsArgs.first_bool(args)
	if checked == null:
		Globals.log_message("AudioWebBridge: Invalid mute args", Globals.LogLevel.ERROR)
	return checked


## Returns the 14 Audio overlay DOM IDs: the two buttons, then every slider, then every mute
## checkbox, in BUS_DOM order.
## :rtype: Array[String]
func _get_overlay_ids() -> Array[String]:
	var ids: Array[String] = [BACK_BUTTON_ID, RESET_BUTTON_ID]
	for bus: String in BUS_DOM.keys():
		ids.append(BUS_DOM[bus]["slider"])
	for bus: String in BUS_DOM.keys():
		ids.append(BUS_DOM[bus]["mute"])
	return ids


## Maps an internal Godot bus name to its corresponding HTML input element ID.
## :param bus_name: The name of the audio bus.
## :type bus_name: String
## :rtype: String ("" for an unknown bus)
func _get_slider_id_for_bus(bus_name: String) -> String:
	return BUS_DOM.get(bus_name, {}).get("slider", "")


## Maps an internal Godot bus name to its corresponding HTML checkbox element ID.
## :param bus_name: The name of the audio bus.
## :type bus_name: String
## :rtype: String ("" for an unknown bus)
func _get_mute_id_for_bus(bus_name: String) -> String:
	return BUS_DOM.get(bus_name, {}).get("mute", "")


## Fallback to restore the Options Menu DOM elements.
##
## Shows all of [constant SettingsMenuBase.OPTIONS_MENU_OVERLAY_IDS] with one eval() call,
## so the list can't drift from the one the settings menus use (#1165).
func restore_options_menu_dom() -> void:
	if not js_window:
		return

	js_bridge_wrapper.eval(
		SettingsMenuBase._build_overlay_js(SettingsMenuBase.OPTIONS_MENU_OVERLAY_IDS, []), true
	)
