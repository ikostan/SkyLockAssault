## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## gut_test_helper.gd
## Shared helper functions and mock builders for GUT unit tests.
class_name GutTestHelper
extends RefCounted

## Upper bound for a MUTE_HARDWARE_DELAY wait (Issue #1054): the deferred AudioServer cutoff
## of a manual mute (AudioManager.toggle_mute) or the Master feedback hold of a manual
## auto-mute, both of which let the confirmation click finish. Derived from AudioConstants so
## tests follow the delay if it changes; the 0.1 s margin matches HOLD_WAIT / CUTOFF_WAIT in
## the newer audio suites.
const MUTE_CUTOFF_WAIT: float = AudioConstants.MUTE_HARDWARE_DELAY + 0.1

const PLAYER_SCRIPT_PATH: String = GamePaths.PLAYER

## Path from the Key Mapping scene root to the Control child that carries key_mapping.gd. The
## root stays a CanvasLayer so the menu draws above the HUD (#1181).
const KEY_MAPPING_MENU_NODE: NodePath = "KeyMapping"


## Returns the Key Mapping menu (the node with key_mapping.gd) inside an instanced
## key_mapping_menu.tscn root. Add, remove and free the root; call menu methods on the result.
## [param scene_root]: The instanced key_mapping_menu.tscn root (a CanvasLayer).
static func key_mapping_menu_of(scene_root: Node) -> Control:
	return scene_root.get_node(KEY_MAPPING_MENU_NODE) as Control


## Helper to safely hard-free a node without causing engine crashes.
## Asserts the node is valid and safe to instantly destroy.
static func safe_hard_free(node: Node) -> void:
	if not is_instance_valid(node) or node.is_queued_for_deletion():
		return
	
	if node.is_inside_tree():
		node.get_parent().remove_child(node)
	
	node.free()


## Headless audio bus bootstrapper to keep test suite initialization DRY across runners.
static func bootstrap_headless_audio_buses(required_buses: Array[String]) -> void:
	for bus_name in required_buses:
		var idx := AudioServer.get_bus_index(bus_name)
		if idx == -1:
			AudioServer.add_bus()
			var new_idx := AudioServer.get_bus_count() - 1
			AudioServer.set_bus_name(new_idx, bus_name)


## Dynamically constructs the node hierarchy required by player.gd.
## :rtype: Node
static func build_mock_player_scene() -> Node:
	var root: Node = Node.new()
	root.name = "MockLevel"
	
	# --- UI Siblings ---
	var panel: Panel = Panel.new()
	panel.name = "PlayerStatsPanel"
	var stats: Control = Control.new()
	stats.name = "Stats"
	
	var fuel: Control = Control.new()
	fuel.name = "Fuel"
	var fuel_bar: ProgressBar = ProgressBar.new()
	fuel_bar.name = "FuelBar"
	var fuel_label: Label = Label.new()
	fuel_label.name = "FuelLabel"
	var f_timer: Timer = Timer.new()
	f_timer.name = "BlinkTimer"
	fuel_label.add_child(f_timer)
	fuel.add_child(fuel_bar)
	fuel.add_child(fuel_label)
	
	var speed: Control = Control.new()
	speed.name = "Speed"
	var speed_bar: ProgressBar = ProgressBar.new()
	speed_bar.name = "SpeedBar"
	var speed_label: Label = Label.new()
	speed_label.name = "SpeedLabel"
	var s_timer: Timer = Timer.new()
	s_timer.name = "BlinkTimer"
	speed_label.add_child(s_timer)
	speed.add_child(speed_bar)
	speed.add_child(speed_label)
	
	stats.add_child(fuel)
	stats.add_child(speed)
	panel.add_child(stats)
	
	# Assign the extracted hud.gd script directly to the mock panel
	var hud_script := load(GamePaths.HUD)
	if hud_script:
		panel.set_script(hud_script)
		
	root.add_child(panel)
	
	# --- Core Player ---
	var PlayerScript := load(PLAYER_SCRIPT_PATH)
	var p_node: Variant = PlayerScript.new()
	p_node.name = "Player"
	
	var cb2d: CharacterBody2D = CharacterBody2D.new()
	cb2d.name = "CharacterBody2D"
	
	for rotor_name: String in ["RotorRight", "RotorLeft"]:
		var rotor: Node2D = Node2D.new()
		rotor.name = rotor_name
		var sfx: AudioStreamPlayer2D = AudioStreamPlayer2D.new()
		sfx.name = "AudioStreamPlayer2D"
		var anim: AnimatedSprite2D = AnimatedSprite2D.new()
		anim.name = "AnimatedSprite2D"
		
		# Godot 4 automatically adds a "default" animation when you instantiate SpriteFrames.
		var frames: SpriteFrames = SpriteFrames.new()
		var dummy_tex: PlaceholderTexture2D = PlaceholderTexture2D.new()
		frames.add_frame("default", dummy_tex)
		anim.sprite_frames = frames
		
		rotor.add_child(anim)
		rotor.add_child(sfx)
		cb2d.add_child(rotor)
		
	var sprite: Sprite2D = Sprite2D.new()
	sprite.name = "Sprite2D"
	
	# FIX: Create a 1x1 dummy texture to prevent the 
	# "Player sprite texture missing" warning during _ready()
	var dummy_texture := ImageTexture.create_from_image(Image.create(1, 1, false, Image.FORMAT_RGBA8))
	sprite.texture = dummy_texture
	
	var coll: CollisionPolygon2D = CollisionPolygon2D.new()
	coll.name = "CollisionPolygon2D"
	
	var weapon: Node2D = Node2D.new()
	weapon.name = "Weapon"
	
	# Create a dummy script so player.gd's _ready() and _input() don't crash.
	# It extends Weapon because Player.weapon is typed as Weapon (#1138); the overrides keep it
	# inert (no slots to equip, no firing, no swapping).
	var mock_weapon_script: GDScript = GDScript.new()
	mock_weapon_script.source_code = """
extends Weapon
func _ready() -> void:
	pass
func fire() -> void:
	pass
func get_num_weapons() -> int:
	return 1
func switch_to(_idx: int) -> void:
	pass
func switch_to_next() -> void:
	pass
"""

	mock_weapon_script.reload()
	weapon.set_script(mock_weapon_script)
	
	cb2d.add_child(sprite)
	cb2d.add_child(coll)
	cb2d.add_child(weapon)
	
	var fuel_timer: Timer = Timer.new()
	fuel_timer.name = "FuelTimer"
	
	p_node.add_child(cb2d)
	p_node.add_child(fuel_timer)
	root.add_child(p_node)
	
	return root
