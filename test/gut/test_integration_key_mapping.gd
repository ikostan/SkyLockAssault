## Copyright (C) 2025 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_integration_key_mapping.gd
## GUT unit tests for integration of key mapping load, remap, persistence, and reset.
## Covers INT-01 to INT-03 from test plan.
## Test Plan:
## https://github.com/ikostan/SkyLockAssault/issues/350
## References: test_key_mapping_menu.gd, test_input_remap_button.gd, input_remap_button.gd, key_mapping.gd
## Assumes Settings.load_input_mappings() loads [input] section from config to InputMap.
## Assumes Settings.save_input_mappings() saves InputMap events to [input] as arrays of strings (e.g., ["key:87"] for KEY_W).
## Assumes Settings.reset_to_defaults(device_type) resets InputMap for that device and saves.
## Uses test config path to isolate; focuses on keyboard for brevity (extend for gamepad if needed).
## Uses "speed_up" as test action (from UI paths); assumes default keyboard is KEY_W ("W").
## Simulates remap via direct calls to private methods due to input event mocking complexity in GUT.

extends GutTest

# ==========================================================================
# Member Variables & Preloads
# ==========================================================================
const InputRemapButton: Script = preload(GamePaths.INPUT_REMAP_BUTTON)
const TEST_ACTION: String = "speed_up"
const TEST_CONFIG_PATH: String = "user://settings.cfg"
const KEY_W_CODE: int = Key.KEY_W
const KEY_Z_CODE: int = Key.KEY_Z

var menu: Control = null  # key_mapping.gd node; its CanvasLayer root is menu.owner
# New variable to prevent cross-suite state leakage
var _original_input_device: String = "keyboard"


# ==========================================================================
# Lifecycle & Setup / Teardown
# ==========================================================================

## Suite-wide setup: Cache global state and backup production config.
func before_all() -> void:
	# Cache the current state before this suite modifies it
	if is_instance_valid(Globals):
		_original_input_device = Settings.get_input_device()

	var backup_path: String = "user://settings_backup.cfg"
	if FileAccess.file_exists(TEST_CONFIG_PATH):
		var err: Error = DirAccess.copy_absolute(TEST_CONFIG_PATH, backup_path)
		assert_eq(err, OK, "Failed to backup config: " + str(err))


## Per-test setup: Reset global device tracking state and clear test configurations.
func before_each() -> void:
	# Enforce a clean keyboard baseline for each test within this suite
	if is_instance_valid(Globals):
		Settings.set_input_device("keyboard")

	if FileAccess.file_exists(TEST_CONFIG_PATH): 
		var err: Error = DirAccess.remove_absolute(TEST_CONFIG_PATH) 
		assert_eq(err, OK) 
		
	for action in Settings.ACTIONS: 
		if InputMap.has_action(action): 
			InputMap.action_erase_events(action) 
		else:
			InputMap.add_action(action) 
			
	Settings.load_input_mappings() 


## Per-test cleanup: Free menu and delete test configuration files.
func after_each() -> void:
	if is_instance_valid(menu):
		menu.owner.queue_free()
	if FileAccess.file_exists(TEST_CONFIG_PATH):
		var err: Error = DirAccess.remove_absolute(TEST_CONFIG_PATH)
		assert_eq(err, OK)
	await get_tree().process_frame


## Suite-wide cleanup: Restore original global input device and production config backup.
func after_all() -> void:
	# RESTORE: Safely put back the global state exactly how we found it
	if is_instance_valid(Globals):
		Settings.set_input_device(_original_input_device)

	var backup_path: String = "user://settings_backup.cfg"
	if FileAccess.file_exists(backup_path):
		if FileAccess.file_exists(TEST_CONFIG_PATH):
			var err: Error = DirAccess.remove_absolute(TEST_CONFIG_PATH)
			assert_eq(err, OK)
		var err: Error = DirAccess.copy_absolute(backup_path, TEST_CONFIG_PATH)
		assert_eq(err, OK, "Failed to restore config: " + str(err))
		err = DirAccess.remove_absolute(backup_path)
		assert_eq(err, OK)


## INT-01 | Load mappings → UI | Pre-saved config | UI shows correct mappings | Matches config file
## :rtype: void
func test_int_01_load_to_ui() -> void:
	gut.p("INT-01: Pre-saved config loads to InputMap and UI shows correct labels matching config.")
	# Setup: Create config with custom keyboard mapping (e.g., "Z" instead of default "W")
	var config: ConfigFile = ConfigFile.new()
	config.set_value("input", TEST_ACTION, ["key:" + str(KEY_Z_CODE)])  # Assume string format "key:<code>"
	
	# FIX: Save using encryption to prevent C++ errors during Settings.load_input_mappings()
	config.save_encrypted_pass(TEST_CONFIG_PATH, Globals.save_encryption_pass)
	
	# Load mappings to InputMap
	Settings.load_input_mappings()
	
	# Verify InputMap loaded correctly
	var events: Array[InputEvent] = InputMap.action_get_events(TEST_ACTION)
	var key_events: Array[InputEventKey] = []
	for ev: InputEvent in events:
		if ev is InputEventKey:
			key_events.append(ev)
	assert_eq(key_events.size(), 1, "Should have one keyboard event after load")
	var key_ev: InputEventKey = key_events[0]
	assert_eq(key_ev.physical_keycode, KEY_Z_CODE, "Loaded keycode should match config")
	
	# Instantiate menu and add to tree (UI updates in _ready via update_button_text)
	menu = GutTestHelper.key_mapping_menu_of(load(GamePaths.KEY_MAPPING_SCENE).instantiate())
	add_child(menu.owner)
	
	# Get specific remap button for test action (keyboard default)
	var speed_up_btn: InputRemapButton = menu.get_node("Panel/Options/KeyMapContainer/PlayerKeyMap/KeyMappingSpeedUp/SpeedUpInputRemap")
	assert_not_null(speed_up_btn, "SpeedUp remap button should exist")
	
	# Validation: UI matches config/loaded mapping
	assert_eq(speed_up_btn.text, "Z", "UI label should show loaded custom key 'Z'")
	
	# Double-check config unchanged
	config = ConfigFile.new()
	# FIX: Load using encryption to verify the file contents
	config.load_encrypted_pass(TEST_CONFIG_PATH, Globals.save_encryption_pass)
	
	var saved_events: Array = config.get_value("input", TEST_ACTION, [])
	assert_true(saved_events.any(func(s: String) -> bool: return s == "key:" + str(KEY_Z_CODE)), "Config should match")


## INT-02 | Remap + persist | Change action then save | Reload restores mapping | Disk & UI sync
## :rtype: void
func test_int_02_remap_persist() -> void:
	gut.p("INT-02: Remap updates InputMap/UI, saves to config; reload restores to disk/UI sync.")
	# Setup: Default mapping (assume reset sets to "W"); instantiate menu
	Settings.reset_to_defaults("keyboard")  # Ensure defaults loaded
	menu = GutTestHelper.key_mapping_menu_of(load(GamePaths.KEY_MAPPING_SCENE).instantiate())
	add_child(menu.owner)
	
	var speed_up_btn: InputRemapButton = menu.get_node("Panel/Options/KeyMapContainer/PlayerKeyMap/KeyMappingSpeedUp/SpeedUpInputRemap")
	assert_eq(speed_up_btn.text, "W", "Should start with default 'W'")
	
	# Simulate remap to "Z" (direct calls as in ref tests)
	speed_up_btn.button_pressed = true
	speed_up_btn._on_pressed()  # Start listening
	var temp_event := InputEventKey.new()
	temp_event.physical_keycode = KEY_Z_CODE
	temp_event.pressed = true
	speed_up_btn._input(temp_event)  # Triggers erase/add/save
	
	# Verify immediate UI/InputMap update
	assert_eq(speed_up_btn.text, "Z", "UI label should update to new key 'Z'")
	var events: Array[InputEvent] = InputMap.action_get_events(TEST_ACTION)
	var key_events: Array[InputEventKey] = []
	for ev: InputEvent in events:
		if ev is InputEventKey:
			key_events.append(ev)
	assert_eq(key_events.size(), 1, "Should have one keyboard event after remap")
	var key_ev: InputEventKey = key_events[0]
	assert_eq(key_ev.physical_keycode, KEY_Z_CODE, "InputMap should have new keycode")
	
	# Verify saved to config (persist)
	var config: ConfigFile = ConfigFile.new()
	# FIX: Load using encryption to verify what Settings securely saved
	config.load_encrypted_pass(TEST_CONFIG_PATH, Globals.save_encryption_pass)
	
	assert_true(config.has_section("input"), "Config should have input section after save")
	assert_true(config.has_section_key("input", TEST_ACTION), "Config should have key after save")
	var saved_events: Array = config.get_value("input", TEST_ACTION, [])
	assert_true(saved_events.any(func(s: String) -> bool: return s == "key:" + str(KEY_Z_CODE)), "Config should match new mapping")
	
	# Simulate reload: Erase InputMap, load from config, update UI
	InputMap.action_erase_events(TEST_ACTION)
	Settings.load_input_mappings()
	speed_up_btn.update_button_text()  # Or reinstantiate, but update suffices
	assert_eq(speed_up_btn.text, "Z", "UI should restore loaded mapping after reload")
	events = InputMap.action_get_events(TEST_ACTION)
	key_events = []
	for ev: InputEvent in events:
		if ev is InputEventKey:
			key_events.append(ev)
	assert_eq(key_events.size(), 1, "Should have one keyboard event after reload")
	key_ev = key_events[0]
	assert_eq(key_ev.physical_keycode, KEY_Z_CODE, "InputMap restored from disk")


## INT-03 | Reset via UI | Click reset | Mappings + config reset | Defaults in UI & file
## :rtype: void
func test_int_03_reset_via_ui() -> void:
	gut.p("INT-03: Reset button resets InputMap/config to defaults; UI/file show defaults.")
	# Setup: Set custom mapping in config/InputMap, then instantiate menu
	var config: ConfigFile = ConfigFile.new()
	config.set_value("input", TEST_ACTION, ["key:" + str(KEY_Z_CODE)])
	
	# FIX: Save using encryption
	config.save_encrypted_pass(TEST_CONFIG_PATH, Globals.save_encryption_pass)
	
	Settings.load_input_mappings()
	menu = GutTestHelper.key_mapping_menu_of(load(GamePaths.KEY_MAPPING_SCENE).instantiate())
	add_child(menu.owner)
	var speed_up_btn: InputRemapButton = menu.get_node("Panel/Options/KeyMapContainer/PlayerKeyMap/KeyMappingSpeedUp/SpeedUpInputRemap")
	assert_eq(speed_up_btn.text, "Z", "Should start with custom 'Z'")
	
	# Get reset button
	var reset_btn: Button = menu.get_node("Panel/Options/BtnContainer/ControlResetButton")
	# Simulate reset (keyboard mode default)
	reset_btn.pressed.emit()  # Triggers _on_reset_pressed → Settings.reset_to_defaults("keyboard") → update_all_remap_buttons
	
	# Verify UI/InputMap reset to default
	assert_eq(speed_up_btn.text, "W", "UI label should reset to default 'W'")
	var events: Array[InputEvent] = InputMap.action_get_events(TEST_ACTION)
	var key_events: Array[InputEventKey] = []
	for ev: InputEvent in events:
		if ev is InputEventKey:
			key_events.append(ev)
	assert_eq(key_events.size(), 1, "Should have one keyboard event after reset")
	var key_ev: InputEventKey = key_events[0]
	assert_eq(key_ev.physical_keycode, KEY_W_CODE, "InputMap should reset to default keycode")
	
	# Verify config reset (assume reset saves defaults)
	config = ConfigFile.new()
	# FIX: Load using encryption to verify
	config.load_encrypted_pass(TEST_CONFIG_PATH, Globals.save_encryption_pass)
	
	var saved_events: Array = config.get_value("input", TEST_ACTION, [])
	assert_true(saved_events.any(func(s: String) -> bool: return s == "key:" + str(KEY_W_CODE)), "Config should reset to default mapping")
