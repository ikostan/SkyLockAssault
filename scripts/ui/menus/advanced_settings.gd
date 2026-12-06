## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## res://scripts/ui/menus/advanced_settings.gd
##
## Advanced Settings menu: log level, FPS counter toggle and Reset.
## Signal cleanup, Back / unexpected-exit handling, menu-stack navigation, the web overlay
## swap on exit and focus are inherited from SettingsMenuBase (settings_menu_base.gd) (#1182).

extends SettingsMenuBase

## DOM overlay controls owned by this menu (shown on open, hidden on both exit paths).
const ADVANCED_OVERLAY_IDS: Array[String] = [
	"log-level-select", "advanced-back-button", "advanced-reset-button", "fps-toggle"
]
## The Options menu's Advanced Settings button, which gets focus back on the Back path.
## The path lookup is replaced by the menu stack in #1100.
const OPTIONS_ADVANCED_BUTTON_PATH: NodePath = "Panel/OptionsVBoxContainer/AdvancedSettingsButton"

## Instance ID of the Advanced menu whose callbacks are on `window`, or 0. An exiting menu
## clears them only while it still owns them, so it can't clear a newer menu's callbacks.
## Reading a slot back returns a new JavaScriptObject wrapper, so ownership is tracked here
## instead of by comparing callbacks (same as key_mapping.gd, #1166).
static var _window_callback_owner_id: int = 0

# Explicit mapping from display names to enum values
var log_level_display_to_enum: Dictionary = {
	"DEBUG": Globals.LogLevel.DEBUG,
	"INFO": Globals.LogLevel.INFO,
	"WARNING": Globals.LogLevel.WARNING,
	"ERROR": Globals.LogLevel.ERROR,
	"NONE": Globals.LogLevel.NONE
}
# JS callbacks (Variant, like js_window, so tests can inject doubles)
var _fps_toggle_cb: Variant
var _change_log_level_cb: Variant
# Reset button
var _advanced_reset_cb: Variant
# Back button
var _advanced_back_button_pressed_cb: Variant

@onready var advanced_back_button: Button = $Panel/Controls/BtnContainer/BackButton
@onready var advanced_reset_button: Button = $Panel/Controls/BtnContainer/ResetButton
@onready
var log_lvl_option: OptionButton = get_node("Panel/Controls/LogLevelContainer/LogLevelOptionButton")
@onready var fps_toggle: CheckButton = $Panel/Controls/FPSContainer/CheckButton


func _ready() -> void:
	super()  # process_mode = ALWAYS (usable while paused) + tree_exited -> teardown

	# Populate Log level with all LogLevel enum values
	for level: String in Globals.LogLevel.keys():
		if level != "NONE":
			log_lvl_option.add_item(level)
	log_lvl_option.add_item("NONE")

	# Set to current log level
	var current_value: int = Globals.settings.current_log_level
	var index: int = Globals.LogLevel.values().find(current_value)
	if index != -1:
		log_lvl_option.selected = index
	else:
		log_lvl_option.selected = 1
		Globals.log_message("Invalid saved log level—reset to INFO.", Globals.LogLevel.WARNING)

	# Set the initial visual state without triggering the toggle signal
	fps_toggle.set_pressed_no_signal(Globals.settings.show_fps)

	# Connect signals (tracked: the base disconnects them on teardown)
	safe_connect(fps_toggle.toggled, _on_fps_toggle_toggled)
	safe_connect(fps_toggle.pressed, _on_fps_toggle_pressed)
	safe_connect(advanced_back_button.pressed, _on_advanced_back_button_pressed)
	safe_connect(advanced_reset_button.pressed, _on_advanced_reset_button_pressed)
	safe_connect(log_lvl_option.item_selected, _on_log_level_item_selected)

	# Give keyboard focus to the log level option (deferred grab)
	_grab_initial_focus()

	# ==============================================================================
	# SINGLE CONSOLIDATED WEB BRIDGE GUARD
	# ==============================================================================
	if _is_web():
		# 1. Sync DOM overlays and initial state
		var initial_fps_state: String = "true" if Globals.settings.show_fps else "false"
		(
			js_bridge_wrapper
			. eval(
				(
					"""
			document.getElementById('log-level-select').style.display = 'block';
			document.getElementById('advanced-back-button').style.display = 'block';
			document.getElementById('advanced-reset-button').style.display = 'block';
			var fpsEl = document.getElementById('fps-toggle');
			if (fpsEl) {
				fpsEl.style.display = 'block';
				fpsEl.checked = %s;
			}
			"""
					% initial_fps_state
				),
				true
			)
		)

		# 2. Expose Callbacks to JS
		js_window = js_bridge_wrapper.get_interface("window")
		if js_window:
			_change_log_level_cb = js_bridge_wrapper.create_callback(
				Callable(self, "_on_change_log_level_js")
			)
			js_window.changeLogLevel = _change_log_level_cb

			_fps_toggle_cb = js_bridge_wrapper.create_callback(Callable(self, "_on_fps_toggle_js"))
			js_window.toggleFps = _fps_toggle_cb

			_advanced_back_button_pressed_cb = _register_js_callback(
				"_on_advanced_back_button_pressed_js", "advancedBackPressed"
			)
			_advanced_reset_cb = _register_js_callback(
				"_on_advanced_reset_js", "advancedResetPressed"
			)
			_window_callback_owner_id = get_instance_id()

	Globals.log_message("Advanced Settings menu loaded.", Globals.LogLevel.DEBUG)


## Registers a JS callback by creating and assigning it to window property.
## :param callback_method: Name of the GDScript method to call.
## :type callback_method: String
## :param window_property: Name of the JS window property to assign.
## :type window_property: String
## :rtype: Variant
func _register_js_callback(callback_method: String, window_property: String) -> Variant:
	var callback: Variant = js_bridge_wrapper.create_callback(Callable(self, callback_method))
	js_window[window_property] = callback
	return callback


# ==============================================================================
# SettingsMenuBase HOOKS
# ==============================================================================


func _get_menu_name() -> String:
	return "Advanced Settings"


## The base hides these on both exit paths, in the same eval that shows the five Options
## buttons (OPTIONS_MENU_OVERLAY_IDS) when Options is restored.
func _get_overlay_ids() -> Array[String]:
	return ADVANCED_OVERLAY_IDS


func _get_initial_focus_control() -> Control:
	return log_lvl_option


func _get_focus_controls() -> Array[Control]:
	return [log_lvl_option, fps_toggle, advanced_back_button, advanced_reset_button]


## Both exit paths: return focus to the Advanced Settings button in Options.
## get_node_or_null(), so a previous menu without that button logs a warning, not an error.
## :param prev_menu: The menu that was just restored.
## :type prev_menu: Node
## :rtype: void
func _on_previous_menu_restored(prev_menu: Node) -> void:
	var advanced_btn: Button = prev_menu.get_node_or_null(OPTIONS_ADVANCED_BUTTON_PATH) as Button
	if is_instance_valid(advanced_btn):
		Globals.ensure_initial_focus(advanced_btn, [advanced_btn], "Options Menu - Advanced Button")
	else:
		_log("AdvancedSettingsButton not found—skipping focus.", Globals.LogLevel.WARNING)


## Teardown hook (runs once, when the menu leaves the tree, before the base disconnects the
## tracked signals): detaches the JS entry points from `window` if this menu still owns them,
## and drops the callback refs. On Back the slots were already cleared by the Back handler.
## :rtype: void
func _cleanup() -> void:
	_unset_advanced_window_callbacks()
	_change_log_level_cb = null
	_fps_toggle_cb = null
	_advanced_back_button_pressed_cb = null
	_advanced_reset_cb = null


## Detaches the Advanced JS entry points from `window` (web only), only while this menu owns
## them (a newer Advanced may have replaced them). Idempotent. Safe inside one of these
## callbacks: it clears the `window` slots but keeps the refs, so no callback is freed during
## its own call.
func _unset_advanced_window_callbacks() -> void:
	if not os_wrapper.has_feature("web") or not js_window:
		return
	if _window_callback_owner_id != get_instance_id():
		return
	js_window.changeLogLevel = null
	js_window.toggleFps = null
	js_window.advancedBackPressed = null
	js_window.advancedResetPressed = null
	_window_callback_owner_id = 0


## RESET BUTTON
## Handles Advanced Settings reset button press.
func _on_advanced_reset_button_pressed() -> void:
	Globals.log_message("Advanced Settings reset pressed.", Globals.LogLevel.DEBUG)

	# Log level should be reset to INFO
	Globals.settings.current_log_level = Globals.LogLevel.INFO
	log_lvl_option.selected = Globals.LogLevel.values().find(Globals.LogLevel.INFO)

	# Reset FPS Toggle to default (false)
	Globals.settings.show_fps = false
	fps_toggle.set_pressed_no_signal(false)

	# Sync DOM overlay state
	if os_wrapper.has_feature("web") and js_bridge_wrapper:
		js_bridge_wrapper.eval(
			"var fpsEl = document.getElementById('fps-toggle'); if (fpsEl) fpsEl.checked = false;",
			true
		)


func _on_advanced_reset_js(_args: Array) -> void:
	_on_advanced_reset_button_pressed()


## Back button (Godot and JS overlay).
##
## Delegates to SettingsMenuBase._go_back(): restores exactly one previous menu, returns
## focus to Options' Advanced button (_on_previous_menu_restored()), swaps the web overlays
## and frees this menu. A second press before the free is ignored.
## The `window` callbacks are cleared first, not at the deferred free: on web a log level,
## FPS or Reset call can arrive in between and must not reach the closing menu (#1282).
## :rtype: void
func _on_advanced_back_button_pressed() -> void:
	_unset_advanced_window_callbacks()
	_go_back()


func _on_advanced_back_button_pressed_js(args: Array) -> void:
	## JS callback for back press.
	##
	## Routes to signal handler.
	##
	## :param args: Unused array from JS.
	## :type args: Array
	## :rtype: void
	Globals.log_message(
		"JS _advanced_back_button_pressed_cb callback called with args: " + str(args),
		Globals.LogLevel.DEBUG
	)
	_on_advanced_back_button_pressed()


# Change: Separate handler for signal (int index)
func _on_log_level_item_selected(index: int) -> void:
	## Handles log level selection from the OptionButton signal.
	##
	## Updates global log level, logs the change, and saves settings.
	##
	## :param index: The selected item index.
	## :type index: int
	## :rtype: void
	var selected_name: String = log_lvl_option.get_item_text(index)
	var selected_enum: Globals.LogLevel = log_level_display_to_enum.get(
		selected_name, Globals.LogLevel.INFO
	)
	# Only update the resource; the Observer handles the rest
	Globals.settings.current_log_level = selected_enum
	log_lvl_option.selected = Globals.LogLevel.values().find(selected_enum)
	# Temporary raw print to bypass log_message
	Globals.log_message("Log level changed to: " + selected_name, Globals.LogLevel.DEBUG)
	# Globals._save_settings()


# New: JS-specific callback (exactly one Array arg, no default)
func _on_change_log_level_js(args: Array) -> void:
	## JS callback for changing log level.
	##
	## Routes to the signal handler.
	##
	## :param args: Array containing the index (from JS).
	## :type args: Array
	## :rtype: void
	if args.is_empty():
		Globals.log_message(
			"JS change_log_level callback received empty args—skipping.", Globals.LogLevel.WARNING
		)
		return

	var first_arg: Variant = args[0]
	if (
		first_arg is not JavaScriptObject
		and typeof(first_arg) != TYPE_ARRAY
		and first_arg.size() == 0
		and first_arg.is_empty()
	):
		Globals.log_message(
			(
				"JS change_log_level callback received invalid first arg (not a non-empty array): "
				+ str(args)
			),
			Globals.LogLevel.WARNING
		)
		return

	var potential_index: Variant = first_arg[0]
	if (
		typeof(potential_index) != TYPE_INT
		and typeof(potential_index) != TYPE_FLOAT
		and typeof(potential_index) != TYPE_STRING
	):
		Globals.log_message(
			"JS change_log_level callback received non-convertible index value: " + str(args),
			Globals.LogLevel.WARNING
		)
		return

	var index: int = int(potential_index)
	if index < 0 or index >= log_lvl_option.item_count:
		Globals.log_message(
			(
				"JS change_log_level callback received out-of-bounds index: "
				+ str(index)
				+ " (args: "
				+ str(args)
				+ ")"
			),
			Globals.LogLevel.WARNING
		)
		return

	Globals.log_message(
		"JS change_log_level callback called with valid index: " + str(index),
		Globals.LogLevel.DEBUG
	)
	_on_log_level_item_selected(index)


func _on_fps_toggle_pressed() -> void:
	# This only fires on an explicit physical interaction (mouse click, enter key, gamepad)
	SfxManager.play_sfx(AudioConstants.SFX_CHECK)


func _on_fps_toggle_toggled(toggled_on: bool) -> void:
	Globals.log_message("FPS Toggle set to: " + str(toggled_on), Globals.LogLevel.DEBUG)
	Globals.settings.show_fps = toggled_on

	# Synchronize the DOM element when toggled via native keyboard/gamepad
	if os_wrapper.has_feature("web") and js_bridge_wrapper:
		var js_bool: String = "true" if toggled_on else "false"
		js_bridge_wrapper.eval(
			(
				"var fpsEl = document.getElementById('fps-toggle'); if (fpsEl) fpsEl.checked = "
				+ js_bool
				+ ";"
			),
			true
		)


func _on_fps_toggle_js(args: Array) -> void:
	if args.is_empty():
		Globals.log_message(
			"JS toggleFps callback received empty args—skipping.", Globals.LogLevel.WARNING
		)
		return

	var first_arg: Variant = args[0]
	var toggled_on: bool = false

	# JavaScriptBridge converts JS array arguments like [true] into a JavaScriptObject
	if first_arg is JavaScriptObject or typeof(first_arg) == TYPE_ARRAY:
		# Safely check if the nested JS array is empty before indexing into it
		if (
			(first_arg is JavaScriptObject and first_arg.length == 0)
			or (typeof(first_arg) == TYPE_ARRAY and first_arg.is_empty())
		):
			Globals.log_message(
				"JS toggleFps callback received an empty array—skipping.", Globals.LogLevel.WARNING
			)
			return

		var potential_bool: Variant = first_arg[0]

		# Handle explicit strings ("true"/"false") or direct JS booleans
		if typeof(potential_bool) == TYPE_STRING:
			toggled_on = (potential_bool.to_lower() == "true")
		else:
			toggled_on = bool(potential_bool)
	else:
		if typeof(first_arg) == TYPE_STRING:
			toggled_on = (first_arg.to_lower() == "true")
		else:
			toggled_on = bool(first_arg)

	Globals.log_message(
		"JS toggleFps callback called with state: " + str(toggled_on), Globals.LogLevel.DEBUG
	)

	# Keep the Godot in-engine CheckButton visually synchronized
	fps_toggle.set_pressed_no_signal(toggled_on)

	# Trigger setting update, persistence, and signal propagation
	_on_fps_toggle_toggled(toggled_on)
