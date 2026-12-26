## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## Main Menu Script
##
## Handles initialization, button connections, and platform-specific behaviors
## for the main menu scene.
##
## This script manages the main menu UI, including button presses,
## quit confirmation, and scene transitions.
##
## It includes platform-specific handling for web exports.

extends Control

## Default path to the quit confirmation dialog, relative to the main menu.
const QUIT_DIALOG_DEFAULT_PATH: String = "VideoStreamPlayer/Panel/VBoxContainer/QuitDialog"
## Path to the quit confirmation dialog; override in the Inspector if the scene changes.
@export var quit_dialog_path: NodePath = NodePath(QUIT_DIALOG_DEFAULT_PATH)
## Seconds before the menu panel starts fading in. The Inspector range keeps it in bounds.
@export_range(0.0, 5.0, 0.1) var intro_delay: float = 3.0
## Seconds the menu panel takes to fade in.
@export_range(0.0, 3.0, 0.1) var fade_duration: float = 1.0
## Seconds to wait after the quit is confirmed, so the confirmation sound finishes before the
## game closes (desktop) or redirects to itch.io (web).
@export_range(0.0, 2.0, 0.05) var audio_flush_delay: float = 0.2
## Seconds the settings reset notice stays visible (#1144).
@export_range(0.0, 30.0, 0.1) var settings_reset_notice_duration: float = 5.0

# Reference to the quit dialog node, assigned in setup_quit_dialog or _ready()
var quit_dialog: ConfirmationDialog
# The unbound controls warning dialog
var unbound_dialog: ConfirmationDialog
var last_focused_button: Button = null  # Tracks which button opened the dialog
# FIX: Safety flag to shield test runners from process termination loops
var bypass_quit_for_testing: bool = false
## Mockable wrappers for the web checks and JS calls, so tests can run the web paths (#1186).
var os_wrapper: OSWrapper = OSWrapper.new()
var js_bridge_wrapper: JavaScriptBridgeWrapper = JavaScriptBridgeWrapper.new()
# Variant (not JavaScriptObject) so tests can seed them: off web they'd always be null.
var _start_pressed_cb: Variant
var _options_pressed_cb: Variant
var _quit_pressed_cb: Variant
## JS `window` interface; only set in web test builds (see _is_test_build()). Variant so
## tests can inject a Dictionary.
var _js_window: Variant
## True once Start has requested the game scene. Later presses before the menu is freed (a
## double click or a burst of JS calls) are ignored, so Start makes one transition request.
var _start_transition_requested: bool = false

@onready var ui_panel: Panel = $VideoStreamPlayer/Panel
@onready var ui_container: VBoxContainer = $VideoStreamPlayer/Panel/VBoxContainer
@onready var start_button: Button = $VideoStreamPlayer/Panel/VBoxContainer/StartButton
@onready var options_button: Button = $VideoStreamPlayer/Panel/VBoxContainer/OptionsButton
@onready var quit_button: Button = $VideoStreamPlayer/Panel/VBoxContainer/QuitButton
@onready var background_music: AudioStreamPlayer2D = $AudioStreamPlayer2D
@onready var menu: Panel = $VideoStreamPlayer/Panel
@onready var settings_reset_notice: Label = $VideoStreamPlayer/SettingsResetNotice
@onready var storage_warning: Label = $VideoStreamPlayer/StorageWarning


## Initializes the main menu when the node enters the scene tree.
##
## Connects button signals and sets up the quit dialog.
## Exposes functions to JS for the web test overlays, in web test builds only (web + "ci").
func _ready() -> void:
	Globals.log_message("Initializing main menu...", Globals.LogLevel.DEBUG)

	# 1. Connect core button signals on Frame 1 (Metadata is already set in _enter_tree)
	@warning_ignore("return_value_discarded")
	start_button.pressed.connect(_on_start_pressed)

	@warning_ignore("return_value_discarded")
	options_button.pressed.connect(_on_options_button_pressed)

	@warning_ignore("return_value_discarded")
	quit_button.pressed.connect(_on_quit_pressed)

	# 2. Run dialog configurations instantly
	_setup_quit_dialog()
	_setup_unbound_dialog()

	# 3. Expose JS callbacks for Playwright, in web test builds only (web + "ci", #1192).
	# The player build (`Web`) and `Web_benchmark` have no "ci", so `window` gets nothing.
	if _is_test_build():
		_js_window = js_bridge_wrapper.get_interface("window")
		if _js_window:
			_start_pressed_cb = js_bridge_wrapper.create_callback(
				Callable(self, "_on_start_pressed")
			)
			_js_window.startPressed = _start_pressed_cb
			_options_pressed_cb = js_bridge_wrapper.create_callback(
				Callable(self, "_on_options_button_pressed")
			)
			_js_window.optionsPressed = _options_pressed_cb
			_quit_pressed_cb = js_bridge_wrapper.create_callback(Callable(self, "_on_quit_pressed"))
			_js_window.quitPressed = _quit_pressed_cb
			Globals.log_message(
				"Exposed main menu callbacks to JS for web overlays.", Globals.LogLevel.DEBUG
			)

	# 4. Handle visual fade-in sequence asynchronously in the background
	_run_fade_in_sequence()

	# 5. Tell the player once if their save file was unreadable and reset (#1144)
	_show_settings_reset_notice_if_pending()

	# 6. Warn while the browser can't save the player's settings (#650)
	_show_storage_warning_if_needed()
	if _js_window:
		_js_window.mainMenuReady = true


## Shows the settings reset notice if Globals moved an unreadable save file aside.
##
## Reads the one-shot flag through [method Globals.consume_settings_reset_notice], so the
## notice appears on the first main menu load only. The label ignores the mouse and can't take
## focus, so it never blocks the buttons. It hides after
## [member settings_reset_notice_duration] seconds.
func _show_settings_reset_notice_if_pending() -> void:
	if not Globals.consume_settings_reset_notice():
		return

	# Label defaults, set here so the notice never blocks the menu even if the scene changes
	settings_reset_notice.mouse_filter = Control.MOUSE_FILTER_IGNORE
	settings_reset_notice.focus_mode = Control.FOCUS_NONE
	settings_reset_notice.visible = true
	Globals.log_message("Showing the settings reset notice.", Globals.LogLevel.INFO)

	await get_tree().create_timer(settings_reset_notice_duration).timeout

	# Safe exit if the menu scene was torn down while the notice was showing
	if not is_inside_tree() or not is_instance_valid(settings_reset_notice):
		return
	settings_reset_notice.visible = false


## Shows the storage warning if files in user:// won't survive a reload (#650).
##
## A browser can block the game's storage, for example when third-party cookies are off and the
## game runs in a frame. Desktop always reports persistent storage. The label ignores the mouse
## and can't take focus, so it never blocks the buttons. It stays while the menu is open, and
## hides while another screen, such as Options, hides the menu panel.
func _show_storage_warning_if_needed() -> void:
	if os_wrapper.is_userfs_persistent():
		return

	# Label defaults, set here so the warning never blocks the menu even if the scene changes
	storage_warning.mouse_filter = Control.MOUSE_FILTER_IGNORE
	storage_warning.focus_mode = Control.FOCUS_NONE
	storage_warning.visible = true
	@warning_ignore("return_value_discarded")
	ui_panel.visibility_changed.connect(_sync_storage_warning_visibility)
	Globals.log_message(
		"Browser storage is blocked; settings won't be saved.", Globals.LogLevel.WARNING
	)


## Shows the storage warning only while the menu panel shows. Connected only when storage is
## blocked.
func _sync_storage_warning_visibility() -> void:
	storage_warning.visible = ui_panel.visible


## Assign protection metadata before child nodes trigger node_added signals.
func _enter_tree() -> void:
	var path := "VideoStreamPlayer/Panel/VBoxContainer/"
	get_node(path + "StartButton").set_meta("no_global_sound", true)
	get_node(path + "OptionsButton").set_meta("no_global_sound", true)
	get_node(path + "QuitButton").set_meta("no_global_sound", true)


## Clears the main menu's JS entry points whenever the menu leaves the tree (#1166).
func _exit_tree() -> void:
	_unset_main_menu_window_callbacks()


## Detaches the main menu JS entry points from `window` and drops the callback refs.
## Does nothing to `window` outside a web test build (see _is_test_build()). Idempotent.
func _unset_main_menu_window_callbacks() -> void:
	# This can run inside one of these callbacks (a JS press that frees the menu), so drop the
	# refs after the call returns: a callback must not be freed during its own call.
	_drop_main_menu_callback_refs.call_deferred()
	if not _is_test_build() or not _js_window:
		return
	_js_window.startPressed = null
	_js_window.optionsPressed = null
	_js_window.quitPressed = null


func _drop_main_menu_callback_refs() -> void:
	_start_pressed_cb = null
	_options_pressed_cb = null
	_quit_pressed_cb = null


## True only in a web test build: both the "web" and "ci" features (`Web_test`,
## `Web_thread_off`). The player build (`Web`) and `Web_benchmark` have no "ci", so they get
## no `window.*` test callbacks (#1192). The first-input music start and the itch.io quit
## redirect stay on plain "web": players need them.
func _is_test_build() -> bool:
	return os_wrapper.has_feature("web") and os_wrapper.has_feature("ci")


## Manages the initial main menu background layout animation.
func _run_fade_in_sequence() -> void:
	menu.visible = true
	menu.modulate.a = 0.0  # Start invisible

	# Non-blocking background sequence wait using configured properties
	await get_tree().create_timer(intro_delay).timeout

	# GUARD 1: Safe exit if the menu scene was torn down during the intro delay
	if not is_inside_tree() or not is_instance_valid(menu):
		return

	var panel_tween := create_tween()
	(
		panel_tween
		. tween_property(menu, "modulate:a", 1.0, fade_duration)
		. set_ease(Tween.EASE_OUT)
		. set_trans(Tween.TRANS_QUAD)
	)

	if panel_tween and panel_tween.is_valid():
		Globals.log_message("Waiting for fade-in tween to finish.", Globals.LogLevel.DEBUG)
		await panel_tween.finished

		# GUARD 2: Safe exit if the menu scene was torn down during the fade animation
		if not is_inside_tree() or not is_instance_valid(start_button):
			return

		Globals.log_message("Fade-in complete—granting focus.", Globals.LogLevel.DEBUG)
	else:
		Globals.log_message("Invalid tween—grabbing focus immediately.", Globals.LogLevel.WARNING)

	# GUARD 3: Another menu (e.g. Options) opened during the intro hid this one. Taking focus
	# now would move keyboard/gamepad focus to a hidden StartButton and strand that menu.
	if not start_button.is_visible_in_tree():
		Globals.log_message("Main menu hidden—skipping intro focus.", Globals.LogLevel.DEBUG)
		return

	Globals.ensure_initial_focus(
		start_button, [start_button, options_button, quit_button], "Main Menu"
	)


func _setup_unbound_dialog() -> void:
	# Create and configure the unbound controls warning dialog once
	unbound_dialog = ConfirmationDialog.new()
	unbound_dialog.title = "Unbound Controls"
	unbound_dialog.dialog_text = "Some critical controls are unbound.\nGo to Key Mapping to fix?"
	unbound_dialog.get_ok_button().text = "Open Key Mapping"
	unbound_dialog.get_cancel_button().text = "Start Anyway"
	# Make the dialog modal to prevent clicks outside or propagation issues
	unbound_dialog.exclusive = true
	add_child(unbound_dialog)  # Add to the scene tree so it can be shown
	unbound_dialog.hide()  # Start hidden

	# Connect confirmed (OK button or Enter): Load key mapping and hide
	unbound_dialog.confirmed.connect(
		func() -> void:
			Globals.load_key_mapping(ui_panel)
			unbound_dialog.hide()
	)

	# Connect only to cancel button pressed (click "Start Anyway"): Hide then load scene
	var cancel_button: Button = unbound_dialog.get_cancel_button()
	cancel_button.pressed.connect(
		func() -> void:
			unbound_dialog.hide()
			Globals.load_scene_with_loading("res://scenes/main_scene.tscn")
	)

	# Handle close button (X): Just hide
	unbound_dialog.close_requested.connect(
		func() -> void:
			Globals.log_message("Close requested triggered.", Globals.LogLevel.DEBUG)
			unbound_dialog.hide()
	)

	# Re-enable and focus Start button after fully hidden (handles all non-load cases safely)
	unbound_dialog.visibility_changed.connect(
		func() -> void:
			if not unbound_dialog.visible and is_instance_valid(start_button):
				start_button.disabled = false
				start_button.call_deferred("grab_focus")
	)


## Handles input events for the main menu.
func _input(_event: InputEvent) -> void:
	# Keep your existing Web platform audio gesture unlock logic intact
	if os_wrapper.has_feature("web") and not background_music.playing:
		background_music.play()
		Globals.log_message(
			"User gesture detected—starting background music.", Globals.LogLevel.DEBUG
		)


## Sets up the quit confirmation dialog.
## Finds the dialog node and connects signals if not already connected.
## Hides the dialog initially.
func _setup_quit_dialog() -> void:
	quit_dialog = get_node_or_null(quit_dialog_path)
	if is_instance_valid(quit_dialog):
		# Confirmed = user wants to quit
		if not quit_dialog.confirmed.is_connected(_on_quit_dialog_confirmed):
			quit_dialog.confirmed.connect(_on_quit_dialog_confirmed)

		# Centralized Dismissal: In Godot, 'canceled' covers the explicit Cancel button,
		# the Escape key, and title-bar Close (X) actions natively. Connecting close_requested
		# here is redundant and would cause double audio triggers.
		if not quit_dialog.canceled.is_connected(_on_quit_dialog_canceled):
			quit_dialog.canceled.connect(_on_quit_dialog_canceled)

		# No sanitizing needed on the internal OK and Cancel buttons: SfxManager skips
		# buttons inside an AcceptDialog, so confirming or canceling plays one sound (#1169).

		# Ensure initially hidden
		quit_dialog.hide()
		Globals.log_message("QuitDialog signals connected.", Globals.LogLevel.DEBUG)
	else:
		Globals.log_message(
			"QuitDialog not found at path: " + str(quit_dialog_path), Globals.LogLevel.ERROR
		)


## Called when Start Game is pressed.
## Checks for unbound critical actions and shows warning if needed.
## Warning now appears only for the currently selected device (keyboard/gamepad).
## Loads and transitions to the main game scene.
##
## [param _args]: Optional arguments from web overlays (unused).
func _on_start_pressed(_args: Array = []) -> void:
	Globals.log_message("Start Game menu button pressed.", Globals.LogLevel.DEBUG)
	if _start_transition_requested:
		Globals.log_message(
			"Start Game ignored: transition already requested.", Globals.LogLevel.DEBUG
		)
		return

	# Play confirmation sound locally due to no_global_sound metadata block
	SfxManager.play_sfx("ui_accept", AudioConstants.BUS_SFX_MENU)

	if Settings.has_unbound_critical_actions_for_current_device():
		# Guard: Disable button to prevent spamming while dialog is open
		start_button.disabled = true
		unbound_dialog.popup_centered()  # Show the reused dialog
	else:
		_start_transition_requested = true
		Globals.log_message("Start Game transition requested.", Globals.LogLevel.DEBUG)
		Globals.load_scene_with_loading("res://scenes/main_scene.tscn")


## Handles the Options button press.
##
## Loads options and logs the action.
##
## [param _args]: Optional arguments from web overlays (unused).
func _on_options_button_pressed(_args: Array = []) -> void:
	Globals.log_message("Options button pressed.", Globals.LogLevel.DEBUG)

	# Play confirmation sound locally due to no_global_sound metadata block
	SfxManager.play_sfx("ui_accept", AudioConstants.BUS_SFX_MENU)

	Globals.load_options(ui_panel)  # Your existing load


## Handles the Quit button press.
##
## Shows the quit confirmation dialog if available.
##
## [param _args]: Optional arguments from web overlays (unused).
func _on_quit_pressed(_args: Array = []) -> void:
	Globals.log_message("Quit button pressed.", Globals.LogLevel.DEBUG)

	# Play confirmation sound locally due to no_global_sound metadata block
	SfxManager.play_sfx("ui_accept", AudioConstants.BUS_SFX_MENU)

	# Show confirmation dialog
	if is_instance_valid(quit_dialog):
		last_focused_button = quit_button  # Remember the opener
		quit_dialog.show()
		Globals.log_message("Attempting to show QuitDialog.", Globals.LogLevel.DEBUG)
		quit_dialog.popup_centered()  # Sets visible=true internally
	else:
		Globals.log_message("No quit_dialog found.", Globals.LogLevel.ERROR)


## Handles quit dialog confirmation.
## Performs platform-specific quit actions.
func _on_quit_dialog_confirmed() -> void:
	# 1. Fire the confirmation sound asset
	SfxManager.play_sfx("ui_accept", AudioConstants.BUS_SFX_MENU)

	# 2. Hide the panel immediately so the player gets immediate feedback
	if is_instance_valid(quit_dialog):
		quit_dialog.hide()

	# FIX: Guard against terminating the engine/editor during automated test execution
	if bypass_quit_for_testing:
		Globals.log_message(
			"Bypassing game quit execution for unit testing.", Globals.LogLevel.DEBUG
		)
		return

	# 3. Execute platform-specific quit execution path
	if os_wrapper.has_feature("web"):
		# Offload the delay to JavaScript instead of utilizing a Godot await
		var ms_delay: int = int(audio_flush_delay * 1000.0)
		js_bridge_wrapper.eval(
			(
				"setTimeout(function() "
				+ "{ window.top.location.href = 'https://ikostan.itch.io/sky-lock-assault'; }"
				+ ", %d);" % ms_delay
			)
		)
		Globals.log_message("Web quit: Scheduled JS timeout redirect.", Globals.LogLevel.DEBUG)
	else:
		# Desktop/editor: Use the clean, configurable export delay parameter
		await get_tree().create_timer(audio_flush_delay).timeout
		get_tree().quit()
		Globals.log_message("Native quit executed!", Globals.LogLevel.DEBUG)


## Handles quit dialog cancellation visual resets and focus recovery.
func _on_quit_dialog_canceled() -> void:
	SfxManager.play_sfx("ui_cancel", AudioConstants.BUS_SFX_MENU)
	quit_dialog.hide()
	Globals.log_message("Quit canceled.", Globals.LogLevel.DEBUG)

	# Return focus to the button that opened the dialog
	if is_instance_valid(last_focused_button):
		last_focused_button.call_deferred("grab_focus")
		Globals.log_message(
			"Restored focus to: " + last_focused_button.name, Globals.LogLevel.DEBUG
		)
	else:
		if is_instance_valid(quit_button):
			quit_button.call_deferred("grab_focus")
