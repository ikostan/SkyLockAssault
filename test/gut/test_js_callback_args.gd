# gdlint: disable=max-public-methods
## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_js_callback_args.gd
##
## JSA: Characterization tests for the five JS callbacks that validate their arguments (#1185).
##
## Written against the code before JsArgs and kept for the JsArgs version, so both behave the
## same. The cases marked BEHAVIOR CHANGE are the changes #1185 expects:
## - #621: log level rejects a scalar or empty argument with a WARNING (before: runtime error).
## - Volume and mute also accept a plain GDScript Array as args[0] (before: JS object only).
##
## JSA-VOL: AudioWebBridge._validate_volume_args
## JSA-MUTE: AudioWebBridge._validate_mute_args
## JSA-DIFF: GameplaySettings._on_change_difficulty_js / _extract_js_difficulty
## JSA-LOG: AdvancedSettings._on_change_log_level_js
## JSA-FPS: AdvancedSettings._on_fps_toggle_js

extends "res://addons/gut/test.gd"

const AudioWebBridge = preload(GamePaths.AUDIO_WEB_BRIDGE)
const ADVANCED_SCENE: String = "res://scenes/advanced_settings.tscn"

const MSG_VOLUME_INVALID: String = "[ERROR] AudioWebBridge: Invalid volume args"
const MSG_MUTE_INVALID: String = "[ERROR] AudioWebBridge: Invalid mute args"
const MSG_DIFF_EMPTY_ARGS: String = "[WARNING] JS difficulty callback received empty args"
const MSG_DIFF_EMPTY_ARRAY: String = "[WARNING] JS callback: Array is empty."
const MSG_DIFF_NON_CONVERTIBLE: String = "[WARNING] JS difficulty callback received non-convert"
const MSG_LOG_EMPTY_ARGS: String = "[WARNING] JS change_log_level callback received empty args"
const MSG_LOG_INVALID_FIRST: String = "[WARNING] JS change_log_level callback received invalid"
const MSG_LOG_NON_CONVERTIBLE: String = "[WARNING] JS change_log_level callback received non-conv"
const MSG_LOG_OUT_OF_BOUNDS: String = "[WARNING] JS change_log_level callback received out-of-b"
const MSG_FPS_EMPTY_ARGS: String = "[WARNING] JS toggleFps callback received empty args"
const MSG_FPS_EMPTY_ARRAY: String = "[WARNING] JS toggleFps callback received an empty array"


## Desktop stand-in for the browser object that exposes length and index zero.
class JsArrayPayload:
	extends RefCounted
	var length: int = 1
	var _value: Variant

	func _init(value: Variant) -> void:
		_value = value

	func _get(property: StringName) -> Variant:
		return _value if property == &"0" else null


## Collects every logged line while it is added with OS.add_logger().
class LogCapture:
	extends Logger
	var lines: Array[String] = []
	var _mutex: Mutex = Mutex.new()

	func _log_message(message: String, _error: bool) -> void:
		_mutex.lock()
		lines.append(message)
		_mutex.unlock()

	## Number of captured lines that contain [param text].
	func count_containing(text: String) -> int:
		_mutex.lock()
		var found: int = 0
		for line: String in lines:
			if line.contains(text):
				found += 1
		_mutex.unlock()
		return found


var _log: LogCapture
var _orig_settings: GameSettingsResource


func before_each() -> void:
	_orig_settings = Globals.settings
	Globals.settings = GameSettingsResource.new()
	Globals.settings.current_log_level = Globals.LogLevel.DEBUG
	_log = LogCapture.new()
	OS.add_logger(_log)


func after_each() -> void:
	OS.remove_logger(_log)
	_log = null
	Globals.settings = _orig_settings
	await wait_process_frames(1)


## A bridge outside the tree: the validators only need Globals.
func _bridge() -> Node:
	return autofree(AudioWebBridge.new())


func _gameplay_menu() -> Control:
	var menu: Control = load(GamePaths.GAMEPLAY_SETTINGS_SCENE).instantiate()
	add_child_autofree(menu)
	await get_tree().process_frame
	return menu


func _advanced_menu() -> Control:
	var menu: Control = load(ADVANCED_SCENE).instantiate()
	add_child_autofree(menu)
	await get_tree().process_frame
	return menu


## The log level the Advanced menu maps item [param index] to.
func _level_for_index(menu: Control, index: int) -> Globals.LogLevel:
	var item_name: String = menu.log_lvl_option.get_item_text(index)
	return menu.log_level_display_to_enum.get(item_name, Globals.LogLevel.INFO)


# ==========================================
# JSA-VOL: _validate_volume_args
# ==========================================


func test_jsa_vol_01_empty_args_rejected() -> void:
	assert_eq(_bridge()._validate_volume_args([]), -1.0)
	assert_eq(_log.count_containing(MSG_VOLUME_INVALID), 1, "logs one ERROR")


func test_jsa_vol_02_scalar_rejected() -> void:
	var bridge: Node = _bridge()
	assert_eq(bridge._validate_volume_args([0.5]), -1.0, "scalar number")
	assert_eq(bridge._validate_volume_args(["0.5"]), -1.0, "scalar string")
	assert_eq(bridge._validate_volume_args([null]), -1.0, "scalar null")
	assert_eq(_log.count_containing(MSG_VOLUME_INVALID), 3)


func test_jsa_vol_03_empty_array_rejected() -> void:
	assert_eq(_bridge()._validate_volume_args([[]]), -1.0)
	assert_eq(_log.count_containing(MSG_VOLUME_INVALID), 1)


func test_jsa_vol_04_array_number_accepted_and_clamped() -> void:
	## BEHAVIOR CHANGE (#1185): a plain Array is accepted like the browser's JS array.
	var bridge: Node = _bridge()
	assert_almost_eq(bridge._validate_volume_args([[0.5]]), 0.5, 0.0001, "float")
	assert_almost_eq(bridge._validate_volume_args([[1]]), 1.0, 0.0001, "int")
	assert_almost_eq(bridge._validate_volume_args([[1.7]]), 1.0, 0.0001, "clamped to 1")
	assert_almost_eq(bridge._validate_volume_args([[-0.3]]), 0.0, 0.0001, "clamped to 0")
	assert_eq(_log.count_containing(MSG_VOLUME_INVALID), 0, "no ERROR for valid values")


func test_jsa_vol_05_array_non_number_rejected() -> void:
	var bridge: Node = _bridge()
	assert_eq(bridge._validate_volume_args([["0.5"]]), -1.0, "string")
	assert_eq(bridge._validate_volume_args([[true]]), -1.0, "bool")
	assert_eq(bridge._validate_volume_args([[null]]), -1.0, "null")
	assert_eq(_log.count_containing(MSG_VOLUME_INVALID), 3)


func test_jsa_vol_06_array_like_negative_number_clamps_to_zero() -> void:
	var bridge: Node = _bridge()
	assert_eq(bridge._validate_volume_args([JsArrayPayload.new(-0.5)]), 0.0)
	assert_eq(_log.count_containing(MSG_VOLUME_INVALID), 0)


# ==========================================
# JSA-MUTE: _validate_mute_args
# ==========================================


func test_jsa_mute_01_empty_args_rejected() -> void:
	assert_null(_bridge()._validate_mute_args([]))
	assert_eq(_log.count_containing(MSG_MUTE_INVALID), 1, "logs one ERROR")


func test_jsa_mute_02_scalar_and_empty_array_rejected() -> void:
	var bridge: Node = _bridge()
	assert_null(bridge._validate_mute_args([true]), "scalar bool")
	assert_null(bridge._validate_mute_args([1]), "scalar int")
	assert_null(bridge._validate_mute_args([[]]), "empty array")
	assert_eq(_log.count_containing(MSG_MUTE_INVALID), 3)


func test_jsa_mute_03_array_values_converted_to_bool() -> void:
	## BEHAVIOR CHANGE (#1185): a plain Array is accepted like the browser's JS array.
	var bridge: Node = _bridge()
	assert_eq(bridge._validate_mute_args([[true]]), true, "bool true")
	assert_eq(bridge._validate_mute_args([[false]]), false, "bool false")
	assert_eq(bridge._validate_mute_args([[1]]), true, "int 1")
	assert_eq(bridge._validate_mute_args([[0]]), false, "int 0")
	assert_eq(bridge._validate_mute_args([[0.0]]), false, "float 0")
	assert_eq(bridge._validate_mute_args([[2.5]]), true, "float non-zero")
	assert_eq(_log.count_containing(MSG_MUTE_INVALID), 0, "no ERROR for valid values")


func test_jsa_mute_04_array_non_bool_rejected() -> void:
	var bridge: Node = _bridge()
	assert_null(bridge._validate_mute_args([["true"]]), "string")
	assert_null(bridge._validate_mute_args([[null]]), "null")
	assert_eq(_log.count_containing(MSG_MUTE_INVALID), 2)


func test_jsa_mute_05_array_like_zero_is_valid_false() -> void:
	var bridge: Node = _bridge()
	assert_eq(bridge._validate_mute_args([JsArrayPayload.new(0)]), false)
	assert_eq(_log.count_containing(MSG_MUTE_INVALID), 0)


# ==========================================
# JSA-DIFF: _on_change_difficulty_js
# (the main payload shapes are in test_gameplay_settings_js.gd; these add the log lines)
# ==========================================


func test_jsa_diff_01_empty_args_warns() -> void:
	var menu: Control = await _gameplay_menu()
	var before: float = Globals.settings.difficulty
	menu._on_change_difficulty_js([])
	assert_eq(Globals.settings.difficulty, before, "unchanged")
	assert_eq(_log.count_containing(MSG_DIFF_EMPTY_ARGS), 1)


func test_jsa_diff_02_empty_array_warns() -> void:
	var menu: Control = await _gameplay_menu()
	var before: float = Globals.settings.difficulty
	menu._on_change_difficulty_js([[]])
	assert_eq(Globals.settings.difficulty, before, "unchanged")
	assert_eq(_log.count_containing(MSG_DIFF_EMPTY_ARRAY), 1)


func test_jsa_diff_03_array_null_is_silent() -> void:
	## An array holding null is not an empty array: no "Array is empty" warning.
	var menu: Control = await _gameplay_menu()
	var before: float = Globals.settings.difficulty
	menu._on_change_difficulty_js([[null]])
	assert_eq(Globals.settings.difficulty, before, "unchanged")
	assert_eq(_log.count_containing(MSG_DIFF_EMPTY_ARRAY), 0)
	assert_eq(_log.count_containing(MSG_DIFF_NON_CONVERTIBLE), 0)


func test_jsa_diff_04_scalar_still_accepted() -> void:
	var menu: Control = await _gameplay_menu()
	menu._on_change_difficulty_js([1.7])
	assert_almost_eq(Globals.settings.difficulty, 1.7, 0.0001, "scalar number")
	menu._on_change_difficulty_js(["1.2"])
	assert_almost_eq(Globals.settings.difficulty, 1.2, 0.0001, "scalar numeric string")


func test_jsa_diff_05_scalar_bool_non_convertible() -> void:
	var menu: Control = await _gameplay_menu()
	var before: float = Globals.settings.difficulty
	menu._on_change_difficulty_js([true])
	assert_eq(Globals.settings.difficulty, before, "unchanged")
	assert_eq(_log.count_containing(MSG_DIFF_NON_CONVERTIBLE), 1)


func test_jsa_diff_06_array_like_numeric_string_updates_setting() -> void:
	var menu: Control = await _gameplay_menu()
	menu._on_change_difficulty_js([JsArrayPayload.new("1.6"), [0.7]])
	assert_almost_eq(Globals.settings.difficulty, 1.6, 0.0001)
	assert_eq(_log.count_containing(MSG_DIFF_NON_CONVERTIBLE), 0)


# ==========================================
# JSA-LOG: _on_change_log_level_js
# ==========================================


func test_jsa_log_01_empty_args_warns() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_change_log_level_js([])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.DEBUG, "unchanged")
	assert_eq(_log.count_containing(MSG_LOG_EMPTY_ARGS), 1)


func test_jsa_log_02_int_index_selects_level() -> void:
	var menu: Control = await _advanced_menu()
	var expected: Globals.LogLevel = _level_for_index(menu, 1)
	menu._on_change_log_level_js([[1]])
	assert_eq(Globals.settings.current_log_level, expected)


func test_jsa_log_03_float_and_string_index_accepted() -> void:
	var menu: Control = await _advanced_menu()
	var expected_two: Globals.LogLevel = _level_for_index(menu, 2)
	menu._on_change_log_level_js([[2.0]])
	assert_eq(Globals.settings.current_log_level, expected_two, "float index")
	var expected_one: Globals.LogLevel = _level_for_index(menu, 1)
	menu._on_change_log_level_js([["1"]])
	assert_eq(Globals.settings.current_log_level, expected_one, "string index")


func test_jsa_log_04_out_of_bounds_warns() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_change_log_level_js([[99]])
	menu._on_change_log_level_js([[-1]])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.DEBUG, "unchanged")
	assert_eq(_log.count_containing(MSG_LOG_OUT_OF_BOUNDS), 2)


func test_jsa_log_05_non_convertible_warns() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_change_log_level_js([[true]])
	menu._on_change_log_level_js([[null]])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.DEBUG, "unchanged")
	assert_eq(_log.count_containing(MSG_LOG_NON_CONVERTIBLE), 2)


func test_jsa_log_06_bug_621_scalar_warns() -> void:
	## BEHAVIOR CHANGE (#621): before JsArgs this raised a runtime error (.size() on a number).
	var menu: Control = await _advanced_menu()
	menu._on_change_log_level_js([2])
	menu._on_change_log_level_js(["2"])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.DEBUG, "unchanged")
	assert_eq(_log.count_containing(MSG_LOG_INVALID_FIRST), 2)


func test_jsa_log_07_bug_621_empty_array_warns() -> void:
	## BEHAVIOR CHANGE (#621): before JsArgs this indexed an empty Array (out of bounds).
	var menu: Control = await _advanced_menu()
	menu._on_change_log_level_js([[]])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.DEBUG, "unchanged")
	assert_eq(_log.count_containing(MSG_LOG_INVALID_FIRST), 1)


func test_jsa_log_08_array_like_updates_level_and_selection() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_change_log_level_js([JsArrayPayload.new(1), [2]])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.INFO)
	assert_eq(menu.log_lvl_option.get_item_text(menu.log_lvl_option.selected), "INFO")
	assert_eq(_log.count_containing(MSG_LOG_INVALID_FIRST), 0)


# ==========================================
# JSA-FPS: _on_fps_toggle_js
# ==========================================


func test_jsa_fps_01_empty_args_warns() -> void:
	var menu: Control = await _advanced_menu()
	var before: bool = Globals.settings.show_fps
	menu._on_fps_toggle_js([])
	assert_eq(Globals.settings.show_fps, before, "unchanged")
	assert_eq(_log.count_containing(MSG_FPS_EMPTY_ARGS), 1)


func test_jsa_fps_02_empty_array_warns() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_fps_toggle_js([true])
	menu._on_fps_toggle_js([[]])
	assert_true(Globals.settings.show_fps, "empty array leaves FPS enabled")
	assert_true(menu.fps_toggle.button_pressed, "empty array leaves the button pressed")
	assert_eq(_log.count_containing(MSG_FPS_EMPTY_ARRAY), 1)


func test_jsa_fps_03_array_bool_and_number() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_fps_toggle_js([[true]])
	assert_true(Globals.settings.show_fps, "bool true")
	assert_true(menu.fps_toggle.button_pressed, "CheckButton follows")
	menu._on_fps_toggle_js([[false]])
	assert_false(Globals.settings.show_fps, "bool false")
	assert_false(menu.fps_toggle.button_pressed, "CheckButton follows")
	menu._on_fps_toggle_js([[1]])
	assert_true(Globals.settings.show_fps, "int 1")
	menu._on_fps_toggle_js([[0]])
	assert_false(Globals.settings.show_fps, "int 0")


func test_jsa_fps_04_array_string() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_fps_toggle_js([["TRUE"]])
	assert_true(Globals.settings.show_fps, '"TRUE" (any case)')
	menu._on_fps_toggle_js([["false"]])
	assert_false(Globals.settings.show_fps, '"false"')
	menu._on_fps_toggle_js([["true"]])
	menu._on_fps_toggle_js([["yes"]])
	assert_false(Globals.settings.show_fps, "any other string is false")


func test_jsa_fps_05_scalar_still_accepted() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_fps_toggle_js([true])
	assert_true(Globals.settings.show_fps, "scalar bool")
	menu._on_fps_toggle_js(["false"])
	assert_false(Globals.settings.show_fps, "scalar string")
	menu._on_fps_toggle_js([1])
	assert_true(Globals.settings.show_fps, "scalar int")


func test_jsa_fps_06_first_value_controls_toggle_with_trailing_values() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_fps_toggle_js([true])
	menu._on_fps_toggle_js([[false, true], [true]])
	assert_false(Globals.settings.show_fps)
	assert_false(menu.fps_toggle.button_pressed)
	assert_eq(_log.count_containing(MSG_FPS_EMPTY_ARRAY), 0)


func test_jsa_log_09_empty_js_array_warns() -> void:
	var menu: Control = await _advanced_menu()
	var empty: JsArrayPayload = JsArrayPayload.new(null)
	empty.length = 0
	menu._on_change_log_level_js([empty])
	assert_eq(Globals.settings.current_log_level, Globals.LogLevel.DEBUG, "unchanged")
	assert_eq(_log.count_containing(MSG_LOG_INVALID_FIRST), 1)


func test_jsa_fps_07_empty_js_array_warns() -> void:
	var menu: Control = await _advanced_menu()
	menu._on_fps_toggle_js([true])
	var empty: JsArrayPayload = JsArrayPayload.new(null)
	empty.length = 0
	menu._on_fps_toggle_js([empty])
	assert_true(Globals.settings.show_fps, "unchanged")
	assert_eq(_log.count_containing(MSG_FPS_EMPTY_ARRAY), 1)
