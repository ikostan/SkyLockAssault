## Copyright (C) 2025 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_deduplication_on_reset.gd
## Additional GUT unit test to ensure reset doesn't add duplicates.
## Scenario: Reset with existing defaults → no extras.
## Fails if InputMap has duplicates after reset.
## :references: settings.gd reset_to_defaults(), key_mapping.gd _on_reset_pressed()

extends GutTest

const TEST_ACTION: String = "speed_up"

var menu: Control  # key_mapping.gd node; its CanvasLayer root is menu.owner


## Per-test: Setup menu with duplicate defaults manually added.
func before_each() -> void:
	# FIX: Only add the action if it doesn't already exist, then clear its events.
	if not InputMap.has_action(TEST_ACTION):
		InputMap.add_action(TEST_ACTION)
	InputMap.action_erase_events(TEST_ACTION)
	
	var def_ev: InputEventKey = InputEventKey.new()
	def_ev.physical_keycode = KEY_W
	InputMap.action_add_event(TEST_ACTION, def_ev)
	InputMap.action_add_event(TEST_ACTION, def_ev.duplicate())  # Duplicate
	
	menu = GutTestHelper.key_mapping_menu_of(load(GamePaths.KEY_MAPPING_SCENE).instantiate())
	add_child(menu.owner)
	menu.keyboard.button_pressed = true  # Keyboard mode


## Per-test: Free menu.
func after_each() -> void:
	if is_instance_valid(menu):
		menu.owner.queue_free()
	await get_tree().process_frame


## DEDUP-03 | Reset with existing duplicates → dedups to single default | Size 1 (per device)
func test_dedup_03_reset_with_duplicates() -> void:
	var reset_btn: Button = menu.get_node("Panel/Options/BtnContainer/ControlResetButton")
	reset_btn.pressed.emit()
	await get_tree().process_frame
	var events: Array[InputEvent] = InputMap.action_get_events(TEST_ACTION)
	var key_events: Array[InputEvent] = events.filter(func(ev: InputEvent) -> bool: return ev is InputEventKey)
	assert_eq(key_events.size(), 1, "Reset should dedup to single default key")
