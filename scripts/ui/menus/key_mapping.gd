## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## res://scripts/ui/menus/key_mapping.gd
##
## Key Mapping menu: device toggles, remap buttons, the conflict dialog and Reset.
## Signal cleanup, Back / unexpected-exit handling, menu-stack navigation, the web overlay
## swap on exit and focus are inherited from SettingsMenuBase (settings_menu_base.gd) (#1181).
##
## The scene root stays a CanvasLayer so the menu draws above the HUD; this script sits on its
## full-screen Control child (KeyMapping), and Back frees the root (_get_node_to_free()).
##
## Key Mapping opens two ways:
##   * From Options (options_menu._open_sub_menu()): Back returns to Options and shows its
##     DOM buttons.
##   * From the main menu's "Unbound Controls" dialog (Globals.load_key_mapping()): Back
##     returns to the main menu and shows no Options buttons (#1165).

extends SettingsMenuBase

## DOM overlay control owned by this menu (shown on open, hidden on both exit paths).
const KEY_MAPPING_OVERLAY_IDS: Array[String] = ["controls-back-button"]
## The main menu's Start button, relative to the main menu Panel restored by Back.
## The path lookup is replaced by the menu stack in #1100.
const MAIN_MENU_START_BUTTON_PATH: NodePath = "VBoxContainer/StartButton"

## Instance ID of the Key Mapping whose callback is in `window.controlsBackPressed`, or 0
## (#1166). Reading the slot back returns a new JavaScriptObject wrapper, so ownership is tracked
## here instead of by comparing callbacks.
static var _window_callback_owner_id: int = 0

# ── Conflict dialog (created in code – no scene edit needed) ─────
var conflict_dialog: ConfirmationDialog
var current_remap_button: InputRemapButton = null
var current_pending_event: InputEvent = null
var current_conflicts: Array[String] = []
# local
var _controls_back_button_pressed_cb: Variant
## True once an exit path restored the Options menu (not the main menu), so the Options DOM
## buttons are shown again. Set by _restore_previous_menu() on both exit paths.
var _restored_options_menu: bool = false

@onready var controls_back_button: Button = $Panel/Options/BtnContainer/ControlsBackButton
@onready var controls_reset_button: Button = $Panel/Options/BtnContainer/ControlResetButton
# NEW: Onreadys for device switcher
@onready var keyboard: CheckButton = $Panel/Options/DeviceTypeContainer/Keyboard
@onready var gamepad: CheckButton = $Panel/Options/DeviceTypeContainer/Gamepad
@onready var device_group: ButtonGroup = ButtonGroup.new()  # Mutual exclusivity


## Initializes the controls menu.
##
## Connects signals (tracked: the base disconnects them on teardown) and sets the initial
## device selection using `set_pressed_no_signal` to prevent triggering audio playback during
## initialization.
func _ready() -> void:
	super()  # process_mode = ALWAYS (usable while paused) + tree_exited -> teardown

	safe_connect(controls_back_button.pressed, _on_controls_back_button_pressed)
	safe_connect(controls_reset_button.pressed, _on_reset_pressed)

	# Assign ButtonGroup for mutual exclusivity
	keyboard.button_group = device_group
	gamepad.button_group = device_group

	# FIX: Use set_pressed_no_signal() to set the default state without
	# triggering the _on_keyboard_toggled / _on_gamepad_toggled audio callbacks
	keyboard.set_pressed_no_signal(Settings.get_input_device() == "keyboard")
	gamepad.set_pressed_no_signal(Settings.get_input_device() == "gamepad")

	_grab_initial_focus()

	# Conflicting key remap functionality/setup
	add_to_group("key_mapping_menu")

	# Create the conflict dialog
	conflict_dialog = ConfirmationDialog.new()
	conflict_dialog.title = "Input Already Used"
	conflict_dialog.exclusive = true
	conflict_dialog.get_ok_button().text = "Reassign (unbind other)"
	conflict_dialog.get_cancel_button().text = "Cancel"
	add_child(conflict_dialog)

	safe_connect(conflict_dialog.confirmed, _on_conflict_confirmed)
	safe_connect(conflict_dialog.canceled, _on_conflict_canceled)

	Globals.log_message("Controls menu loaded.", Globals.LogLevel.DEBUG)

	# Test builds only (web + "ci"): the overlay and `window` callback exist for Playwright.
	if _is_test_build():
		js_window = js_bridge_wrapper.get_interface("window")
		if js_window:
			update_web_overlays(KEY_MAPPING_OVERLAY_IDS, [])
			_controls_back_button_pressed_cb = js_bridge_wrapper.create_callback(
				Callable(self, "_on_controls_back_button_pressed_js")
			)
			js_window.controlsBackPressed = _controls_back_button_pressed_cb
			_window_callback_owner_id = get_instance_id()

	update_all_remap_buttons()


# ==============================================================================
# SettingsMenuBase HOOKS
# ==============================================================================


func _get_menu_name() -> String:
	return "Key Mapping Menu"


## controls-back-button is shared by every Key Mapping: it belongs to this menu only while
## this instance owns the `window` callback, or no instance does. A newer Key Mapping that took
## over still needs it, so it is not hidden then (#1166).
func _get_overlay_ids() -> Array[String]:
	if _owns_web_back_button():
		return KEY_MAPPING_OVERLAY_IDS
	return []


## The five Options buttons, only when an exit path restored the Options menu. When the
## "Unbound Controls" dialog opened Key Mapping, the main menu comes back instead and owns
## none of them (#1165). Not while a newer Key Mapping still owns the Back button: it is
## open over Options.
func _get_previous_menu_overlay_ids() -> Array[String]:
	if _restored_options_menu and _owns_web_back_button():
		return OPTIONS_MENU_OVERLAY_IDS
	return []


func _get_initial_focus_control() -> Control:
	return keyboard


## Device toggles, Back, Reset and every remap button count as "focus already inside".
func _get_focus_controls() -> Array[Control]:
	var controls: Array[Control] = [keyboard, gamepad, controls_back_button, controls_reset_button]
	if not is_inside_tree():
		return controls
	for btn: Node in get_tree().get_nodes_in_group("remap_buttons"):
		if btn is Control:
			controls.append(btn)
	return controls


## Records which menu an exit path restored, for _get_previous_menu_overlay_ids().
##
## Recorded here, on both exit paths, rather than in _ready(): Options opens Key Mapping before
## it pushes itself onto Globals.hidden_menus, so in _ready() the top of the stack is still the
## menu below Options.
## :rtype: Node
func _restore_previous_menu() -> Node:
	var prev_menu: Node = super()
	_restored_options_menu = prev_menu is OptionsMenu
	return prev_menu


## Both exit paths: return focus to Options' Key Mapping button, or to Start when the main
## menu comes back. The name and path checks are replaced by the menu stack in #1100.
## :param prev_menu: The menu that was just restored.
## :type prev_menu: Node
## :rtype: void
func _on_previous_menu_restored(prev_menu: Node) -> void:
	if prev_menu is OptionsMenu:
		(prev_menu as OptionsMenu).grab_focus_on_key_mapping_button()
	elif prev_menu.name == "Panel" or prev_menu is Panel:
		var start_button: Button = prev_menu.get_node_or_null(MAIN_MENU_START_BUTTON_PATH) as Button
		if is_instance_valid(start_button):
			# Deferred so the focus grab runs after the main menu is visible again.
			start_button.call_deferred("grab_focus")
			_log("Focus restored to Start Game button (deferred)", Globals.LogLevel.DEBUG)


## Teardown hook (runs once, when the menu leaves the tree, before the base disconnects the
## tracked signals): detaches the JS entry point from `window` if this menu still owns it.
## On Back the slot was already cleared by the Back handler.
## :rtype: void
func _cleanup() -> void:
	_unset_key_mapping_window_callbacks()
	Globals.log_message("Key Mapping menu exited (left the tree).", Globals.LogLevel.DEBUG)


## Back frees the CanvasLayer scene root, not just this Control, so no empty layer is left in
## the tree. Falls back to this node when it was not instanced from the scene.
## :rtype: Node
func _get_node_to_free() -> Node:
	if owner is CanvasLayer and is_instance_valid(owner):
		return owner
	return self


# ==============================================================================
# CONFLICT DIALOG
# ==============================================================================


## Display a confirmation dialog when a duplicate input binding is detected.
##
## Called from InputRemapButton when a keyboard key, gamepad button or gamepad axis is already
## bound to another action. Populates and centers the conflict dialog.
##
## [param btn]: The InputRemapButton that triggered the duplicate binding.
## [param new_event]: The InputEvent (key, joypad button or joypad motion) that caused the
## conflict.
## [param conflicts]: An array of conflicting action names.
func show_conflict_dialog(
	btn: InputRemapButton, new_event: InputEvent, conflicts: Array[String]
) -> void:
	current_remap_button = btn
	current_pending_event = new_event
	current_conflicts = conflicts

	var txt: String = "The input you just pressed is already used by:\n\n"
	for c in conflicts:
		txt += "• " + c.to_upper().replace("_", " ") + "\n"
	txt += "\nReassign anyway? The conflicting mapping(s) will be set to Unbound."

	conflict_dialog.dialog_text = txt
	conflict_dialog.popup_centered()


## Applies the pending remap after the player confirms the conflict dialog.
##
## [method Settings.rebind] unbinds the same input from the conflicting actions (only that
## device's event), replaces the button's binding and emits [signal Settings.bindings_changed],
## which clears and re-checks the unbound-controls warning in MainScene.
func _on_conflict_confirmed() -> void:
	if not current_remap_button or not current_pending_event:
		return

	Settings.rebind(current_remap_button.action, current_pending_event, current_conflicts)

	Globals.log_message(
		(
			"Remapped %s (device-specific unbind of %s)"
			% [current_remap_button.action, str(current_conflicts)]
		),
		Globals.LogLevel.DEBUG
	)

	# Saves the bindings and updates the button text
	current_remap_button.finish_remap()
	update_all_remap_buttons()

	_clear_conflict_state()


func _on_conflict_canceled() -> void:
	if not current_remap_button:
		return
	# Just stop listening – original binding stays
	current_remap_button.button_pressed = false
	current_remap_button.listening = false
	current_remap_button.update_button_text()
	_clear_conflict_state()


func _clear_conflict_state() -> void:
	current_remap_button = null
	current_pending_event = null
	current_conflicts.clear()


# ==============================================================================
# REMAP BUTTONS & RESET
# ==============================================================================


## Updates all remap buttons.
## :rtype: void
func update_all_remap_buttons() -> void:
	var current: InputRemapButton.DeviceType = (
		InputRemapButton.DeviceType.KEYBOARD
		if keyboard.button_pressed
		else InputRemapButton.DeviceType.GAMEPAD
	)
	var buttons: Array[Node] = get_tree().get_nodes_in_group("remap_buttons")
	for btn: InputRemapButton in buttons:
		btn.current_device = current
		btn.update_button_text()


## Resets the selected device's bindings (keyboard or gamepad) to defaults and refreshes the
## buttons. [method Settings.reset_to_defaults] saves and emits
## [signal Settings.bindings_changed].
func _on_reset_pressed() -> void:
	var device_type: String = "keyboard" if keyboard.button_pressed else "gamepad"
	Settings.reset_to_defaults(device_type)
	# You must update the UI buttons so they show the new defaults!
	update_all_remap_buttons()
	Globals.log_message("Resetting " + device_type + " controls.", Globals.LogLevel.DEBUG)


# ==============================================================================
# BACK BUTTON & JS ENTRY POINT
# ==============================================================================


## Back button (Godot and JS overlay).
##
## Delegates to SettingsMenuBase._go_back(): restores exactly one previous menu, returns
## focus there (_on_previous_menu_restored()), swaps the web overlays and frees this menu. A
## second press before the free is ignored.
## The `window` callback is cleared first, not at the deferred free: on web a second JS press
## can arrive in between and must not reach the closing menu.
## :rtype: void
func _on_controls_back_button_pressed() -> void:
	_unset_key_mapping_window_callbacks()
	_go_back()


func _on_controls_back_button_pressed_js(args: Array) -> void:
	## JS callback for back press.
	##
	## Routes to signal handler.
	##
	## :param args: Unused array from JS.
	## :type args: Array
	## :rtype: void
	Globals.log_message(
		"JS _controls_back_button_pressed_cb callback called with args: " + str(args),
		Globals.LogLevel.DEBUG
	)
	_on_controls_back_button_pressed()


## True while controls-back-button belongs to this instance: it owns the `window` callback, or
## no instance does (#1166).
## :rtype: bool
func _owns_web_back_button() -> bool:
	return _window_callback_owner_id == 0 or _window_callback_owner_id == get_instance_id()


## Detaches the Key Mapping JS entry point from `window` (test builds only) and drops the
## callback ref.
##
## Clears the slot only while this instance owns it. Another Key Mapping can take it over before
## this one exits: one reopened in the same frame as Back (this instance's teardown runs at
## the end of the frame), or a second one opened while this one is still open. That instance's
## callback must stay (#1166). Idempotent.
func _unset_key_mapping_window_callbacks() -> void:
	# This can run inside one of these callbacks (a JS press that frees the menu), so drop the
	# refs after the call returns: a callback must not be freed during its own call.
	_drop_key_mapping_callback_refs.call_deferred()
	if not _is_test_build() or not js_window:
		return
	if _window_callback_owner_id != get_instance_id():
		return
	js_window.controlsBackPressed = null
	_window_callback_owner_id = 0


func _drop_key_mapping_callback_refs() -> void:
	_controls_back_button_pressed_cb = null


# ==============================================================================
# DEVICE TOGGLES
# ==============================================================================


## Callback triggered when the keyboard device toggle is interacted with.
## Saves the input preference to persistent settings, updates the UI button mappings,
## and plays confirmation audio feedback using the centralized SFX map.
## [param toggled_on]: The current boolean state of the toggle button.
func _on_keyboard_toggled(toggled_on: bool) -> void:
	if toggled_on:
		_select_device("keyboard")


## Callback triggered when the gamepad device toggle is interacted with.
## Saves the input preference to persistent settings, updates the UI button mappings,
## and plays confirmation audio feedback using the centralized SFX map.
## [param toggled_on]: The current boolean state of the toggle button.
func _on_gamepad_toggled(toggled_on: bool) -> void:
	if toggled_on:
		_select_device("gamepad")


## Makes [param device] current in Settings, saves it, refreshes the remap buttons and plays
## the toggle confirmation sound.
## [param device]: [code]keyboard[/code] or [code]gamepad[/code].
func _select_device(device: String) -> void:
	Settings.set_input_device(device)
	Settings.save_last_input_device(device)
	update_all_remap_buttons()
	# FIX: Pass BUS_SFX_MENU explicitly as requested by reviewer
	SfxManager.play_sfx(AudioConstants.SFX_CHECK, AudioConstants.BUS_SFX_MENU)
	Globals.log_message("Current input device set to: " + device, Globals.LogLevel.DEBUG)
