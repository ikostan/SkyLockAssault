## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_main_menu_storage_warning.gd
##
## When the browser blocks storage, the main menu says that settings won't be saved. The
## warning must not take focus or block the menu buttons (#650).
##
## Issue: https://github.com/ikostan/SkyLockAssault/issues/650

extends GutTest

const MAIN_MENU_PATH: String = "res://scenes/main_menu.tscn"
const WARNING_PATH: String = "VideoStreamPlayer/Panel/StorageWarning"
const NOTICE_PATH: String = "VideoStreamPlayer/SettingsResetNotice"
const START_BUTTON_PATH: String = "VideoStreamPlayer/Panel/VBoxContainer/StartButton"
const PANEL_PATH: String = "VideoStreamPlayer/Panel"
const WARNING_TEXT: String = "This browser is blocking storage. Settings won't be saved."
const WARNING_LOG: String = "Browser storage is blocked; settings won't be saved."

var _original_notice_pending: bool


## An OSWrapper whose storage is persistent or blocked, as the test chooses.
class StorageOSWrapper:
	extends OSWrapper

	var persistent: bool

	func _init(is_persistent: bool) -> void:
		persistent = is_persistent

	func is_userfs_persistent() -> bool:
		return persistent


class StorageWarningLog:
	extends Logger

	var _lines: Array[String] = []
	var _mutex: Mutex = Mutex.new()

	func _log_message(message: String, _error: bool) -> void:
		if message.contains(WARNING_LOG):
			_mutex.lock()
			_lines.append(message)
			_mutex.unlock()

	func snapshot() -> Array[String]:
		_mutex.lock()
		var lines: Array[String] = _lines.duplicate()
		_mutex.unlock()
		return lines


func before_each() -> void:
	_original_notice_pending = Globals._settings_reset_notice_pending
	Globals._settings_reset_notice_pending = false


func after_each() -> void:
	Globals._settings_reset_notice_pending = _original_notice_pending


## Creates the main menu with a short intro and the given storage state.
func _make_main_menu(persistent: bool) -> Node:
	var main_menu: Node = load(MAIN_MENU_PATH).instantiate()
	main_menu.os_wrapper = StorageOSWrapper.new(persistent)
	main_menu.intro_delay = 0.1
	main_menu.fade_duration = 0.1
	return main_menu


func _add_main_menu(persistent: bool) -> Node:
	var main_menu: Node = _make_main_menu(persistent)
	add_child_autofree(main_menu)
	return main_menu


## The opacity [param item] is drawn with: its own times every parent's.
func _shown_alpha(item: CanvasItem) -> float:
	var alpha: float = item.self_modulate.a
	var node: Node = item
	while node is CanvasItem:
		alpha *= (node as CanvasItem).modulate.a
		node = node.get_parent()
	return alpha


func test_warning_shows_when_storage_is_blocked() -> void:
	var main_menu: Node = _add_main_menu(false)
	var warning: Label = main_menu.get_node(WARNING_PATH)

	assert_true(warning.visible, "the warning must show")
	assert_eq(warning.text, WARNING_TEXT)


func test_warning_stays_hidden_with_persistent_storage() -> void:
	var main_menu: Node = _add_main_menu(true)

	assert_false((main_menu.get_node(WARNING_PATH) as Label).visible)


func test_warning_log_matches_storage_state(
	persistent: bool = use_parameters([false, true])) -> void:
	# Isolate the logging threshold from the player's settings without modifying them.
	var original_settings: GameSettingsResource = Globals.settings
	Globals.settings = GameSettingsResource.new()
	Globals.settings.current_log_level = Globals.LogLevel.DEBUG
	var capture := StorageWarningLog.new()
	OS.add_logger(capture)
	_add_main_menu(persistent)
	OS.remove_logger(capture)
	Globals.settings = original_settings

	var lines: Array[String] = capture.snapshot()
	assert_eq(lines.size(), 0 if persistent else 1)
	if not persistent and lines.size() == 1:
		assert_string_contains(lines[0], "[WARNING] " + WARNING_LOG)


func test_warning_stays_non_interactive_if_scene_defaults_change() -> void:
	var main_menu: Node = _make_main_menu(false)
	var warning: Label = main_menu.get_node(WARNING_PATH)
	warning.mouse_filter = Control.MOUSE_FILTER_STOP
	warning.focus_mode = Control.FOCUS_ALL

	add_child_autofree(main_menu)

	assert_true(warning.visible)
	assert_eq(warning.mouse_filter, Control.MOUSE_FILTER_IGNORE)
	assert_eq(warning.focus_mode, Control.FOCUS_NONE)


## The real wrapper on desktop, where storage is always persistent.
func test_warning_stays_hidden_on_desktop() -> void:
	var main_menu: Node = load(MAIN_MENU_PATH).instantiate()
	add_child_autofree(main_menu)

	assert_false((main_menu.get_node(WARNING_PATH) as Label).visible)


func test_start_button_keeps_focus_while_warning_shows() -> void:
	var main_menu: Node = _add_main_menu(false)
	var warning: Label = main_menu.get_node(WARNING_PATH)
	var start_button: Button = main_menu.get_node(START_BUTTON_PATH)

	assert_eq(warning.focus_mode, Control.FOCUS_NONE)
	assert_eq(warning.mouse_filter, Control.MOUSE_FILTER_IGNORE)

	# Intro (0.1 s) and fade (0.1 s) finish, then StartButton gets focus.
	await wait_seconds(0.4)

	assert_true(warning.visible, "the warning must stay while the menu is open")
	assert_same(get_viewport().gui_get_focus_owner(), start_button)


## The warning must not show alone over the video before the menu fades in.
func test_warning_fades_in_with_the_menu() -> void:
	var main_menu: Node = _add_main_menu(false)
	var warning: Label = main_menu.get_node(WARNING_PATH)

	assert_almost_eq(_shown_alpha(warning), 0.0, 0.001, "transparent during the intro delay")

	# Intro (0.1 s) and fade (0.1 s) finish.
	await wait_seconds(0.4)

	assert_almost_eq(_shown_alpha(warning), 1.0, 0.001, "opaque once the menu has faded in")


## Options and Key Mapping hide the menu panel; the warning belongs to the main menu only.
func test_warning_follows_the_menu_panel() -> void:
	var main_menu: Node = _add_main_menu(false)
	var warning: Label = main_menu.get_node(WARNING_PATH)
	var panel: Panel = main_menu.get_node(PANEL_PATH)

	panel.visible = false
	assert_false(warning.is_visible_in_tree(), "the warning must hide with the menu panel")

	panel.visible = true
	assert_true(warning.is_visible_in_tree(), "the warning must return with the menu panel")


func test_panel_changes_do_not_show_the_warning_with_persistent_storage() -> void:
	var main_menu: Node = _add_main_menu(true)
	var panel: Panel = main_menu.get_node(PANEL_PATH)

	panel.visible = false
	panel.visible = true

	assert_false((main_menu.get_node(WARNING_PATH) as Label).visible)


## Returning to the main menu builds a new one, which warns again.
func test_warning_shows_again_when_the_menu_is_reloaded() -> void:
	var first_menu: Node = _add_main_menu(false)
	assert_true((first_menu.get_node(WARNING_PATH) as Label).visible)
	first_menu.free()

	var second_menu: Node = _add_main_menu(false)

	assert_true((second_menu.get_node(WARNING_PATH) as Label).visible)


## Both messages can apply at once (#1144); they must not cover each other.
func test_warning_and_reset_notice_show_together_without_overlap() -> void:
	Globals._settings_reset_notice_pending = true

	var main_menu: Node = _add_main_menu(false)
	await wait_process_frames(2)
	var warning: Label = main_menu.get_node(WARNING_PATH)
	var notice: Label = main_menu.get_node(NOTICE_PATH)

	assert_true(warning.visible)
	assert_true(notice.visible)
	assert_false(warning.get_global_rect().intersects(notice.get_global_rect()))
