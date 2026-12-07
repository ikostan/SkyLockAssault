## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_key_mapping_settings_base.gd
##
## KMB: Key Mapping on SettingsMenuBase (#1181).
##
## Key Mapping is opened through its two real openers, so the menu stack is built in the order
## the game builds it:
##   * Options: options_menu._open_sub_menu() adds Key Mapping to the root, then pushes itself.
##   * "Unbound Controls" dialog: Globals.load_key_mapping(panel) pushes the main menu Panel,
##     then adds Key Mapping to the root.
##
## KMB-01: shape of the refactor (CanvasLayer root, script on its Control child, base hooks).
## KMB-02 / 03: Back returns to the opener with focus, and frees the whole scene.
## KMB-04 / 05: an unexpected exit restores the opener on both paths.
## KMB-06 / 07: a second Back restores only one menu; a freed stack entry is skipped.
## KMB-08 / 09: web overlays on Back for both openers (wrapper doubles injected after open).
## KMB-10: controlsBackPressed is null once Key Mapping is freed.
## KMB-11: Back, Reset and the conflict dialog are tracked connections, removed on exit.
## KMB-12: _get_node_to_free() falls back to the menu node when it has no CanvasLayer owner.
## KMB-13: a second open request while Key Mapping is open is ignored (Sourcery, PR #1345).
## KMB-14: unexpected web exit restores only the opener's overlays.
## KMB-15: other JS openers are blocked until Options is visible again.
##
## Remapping, conflicts, Reset and the device toggles keep their own suites
## (test_key_mapping_menu.gd, test_bindings_api.gd, test_input_remap_esc_cancel.gd, ...).
## Web overlay edge cases (two Key Mappings, JS bursts) are KM-WEB and WCB.

extends "res://addons/gut/test.gd"

## Two frames: the deferred focus grab, then one full frame of processing.
const SETTLE_FRAMES: int = 2
## The five Options menu buttons in the HTML overlay (custom_shell.html, back_flow_test.py).
## Written out here, not taken from SettingsMenuBase, so the expectation is independent.
const OPTIONS_BUTTON_IDS: Array[String] = [
	"controls-button", "audio-button", "advanced-button", "gameplay-button", "options-back-button"
]
const KEY_MAPPING_SCRIPT: String = "res://scripts/ui/menus/key_mapping.gd"

var _js_bridge: Variant
var _window: Dictionary


func before_all() -> void:
	Settings._add_missing_defaults(ConfigFile.new())


func before_each() -> void:
	Globals.hidden_menus.clear()
	_js_bridge = null
	_window = {}


func after_each() -> void:
	# The real openers add Key Mapping to the tree root, outside GUT's autofree.
	for node: Node in get_tree().get_nodes_in_group("key_mapping_menu"):
		var root: Node = node.owner if node.owner != null else node
		if is_instance_valid(root) and not root.is_queued_for_deletion():
			root.free()
	Globals.hidden_menus.clear()
	Globals.options_open = false
	Globals.options_instance = null
	await wait_process_frames(1)


# ==============================================================================
# HELPERS
# ==============================================================================


## Adds a real Options menu (shown) and opens Key Mapping through its Key Mapping button.
## Returns [options, key_mapping_menu].
func _open_from_options() -> Array:
	var options: Node = load(GamePaths.OPTIONS_MENU_SCENE).instantiate()
	add_child_autofree(options)
	await wait_process_frames(1)
	options._on_key_mapping_button_pressed()
	var menu: Control = _current_key_mapping()
	await wait_process_frames(SETTLE_FRAMES)
	return [options, menu]


## Builds a stand-in for the main menu's ui_panel (named "Panel", with VBoxContainer/StartButton)
## and opens Key Mapping through Globals.load_key_mapping(), as the "Unbound Controls" dialog does.
## Returns [panel, start_button, key_mapping_menu].
func _open_from_unbound_dialog() -> Array:
	var panel: Panel = Panel.new()
	panel.name = "Panel"
	var vbox: VBoxContainer = VBoxContainer.new()
	vbox.name = "VBoxContainer"
	var start_button: Button = Button.new()
	start_button.name = "StartButton"
	start_button.focus_mode = Control.FOCUS_ALL
	vbox.add_child(start_button)
	panel.add_child(vbox)
	add_child_autofree(panel)
	Globals.load_key_mapping(panel)
	var menu: Control = _current_key_mapping()
	await wait_process_frames(SETTLE_FRAMES)
	return [panel, start_button, menu]


## The open Key Mapping menu node (the one with key_mapping.gd), or null.
func _current_key_mapping() -> Control:
	return get_tree().get_first_node_in_group("key_mapping_menu") as Control


## Makes an already open Key Mapping take its web paths: OS / JS bridge doubles plus a fake
## `window` that holds its Back callback, as _ready() would have set them up on web.
func _make_web(menu: Control) -> void:
	var mock_os: Variant = double(OSWrapper).new()
	stub(mock_os, "has_feature").to_return(true)
	_js_bridge = double(JavaScriptBridgeWrapper).new()
	_window = {"controlsBackPressed": "registered"}
	menu.os_wrapper = mock_os
	menu.js_bridge_wrapper = _js_bridge
	menu.js_window = _window
	menu.set("_window_callback_owner_id", menu.get_instance_id())


## Every eval() code string sent through the JS bridge double, oldest first.
func _eval_codes() -> Array[String]:
	var codes: Array[String] = []
	for i: int in get_call_count(_js_bridge, "eval"):
		codes.append(get_call_parameters(_js_bridge, "eval", i)[0])
	return codes


## True if signal_obj has a connection whose target is menu.
func _connected_to(signal_obj: Signal, menu: Object) -> bool:
	for connection: Dictionary in signal_obj.get_connections():
		if (connection["callable"] as Callable).get_object() == menu:
			return true
	return false


# ==============================================================================
# REFACTOR SHAPE
# ==============================================================================


## KMB-01 | The scene root stays a CanvasLayer (draws above the HUD); key_mapping.gd sits on its
## full-screen Control child and extends SettingsMenuBase
func test_kmb_01_canvas_layer_root_with_settings_menu_base_child() -> void:
	var root: Node = load(GamePaths.KEY_MAPPING_SCENE).instantiate()
	var menu: Control = GutTestHelper.key_mapping_menu_of(root)
	add_child_autofree(root)
	await wait_process_frames(SETTLE_FRAMES)

	assert_true(root is CanvasLayer, "Root is a CanvasLayer, so it draws above the HUD layer")
	assert_null(root.get_script(), "The root carries no script")
	assert_true(menu is SettingsMenuBase, "Key Mapping extends SettingsMenuBase")
	assert_eq(menu.get_script().resource_path, KEY_MAPPING_SCRIPT)
	assert_same(menu.owner, root, "The menu node is owned by the scene root")
	assert_eq(menu.process_mode, Node.PROCESS_MODE_ALWAYS, "Base _ready() ran: usable when paused")
	assert_true(menu.tree_exited.is_connected(menu._on_tree_exited), "Base teardown hook set")
	assert_eq(
		menu.mouse_filter, Control.MOUSE_FILTER_IGNORE, "Full-screen node lets clicks through"
	)
	assert_eq(menu.anchor_right, 1.0, "Full width, so the Panel stays centered")
	assert_eq(menu.anchor_bottom, 1.0, "Full height, so the Panel stays centered")
	assert_eq(menu._get_menu_name(), "Key Mapping Menu")
	assert_same(menu._get_initial_focus_control(), menu.keyboard)
	assert_true(menu.keyboard.has_focus(), "Keyboard gets initial focus")
	var focus_controls: Array[Control] = menu._get_focus_controls()
	for control: Control in [
		menu.keyboard, menu.gamepad, menu.controls_back_button, menu.controls_reset_button
	]:
		assert_has(focus_controls, control, "%s counts as inside the menu" % control.name)
	for remap: Node in get_tree().get_nodes_in_group("remap_buttons"):
		assert_has(focus_controls, remap, "%s counts as inside the menu" % remap.name)
	assert_same(menu._get_node_to_free(), root, "Back frees the whole scene")


# ==============================================================================
# BACK
# ==============================================================================


## KMB-02 | Opened from Options: Back shows Options, focuses its Key Mapping button and frees
## Key Mapping, CanvasLayer root included
func test_kmb_02_back_from_options_path() -> void:
	var opened: Array = await _open_from_options()
	var options: Node = opened[0]
	var menu: Control = opened[1]
	var root: Node = menu.owner
	assert_false(options.visible, "Precondition: Options is hidden behind Key Mapping")
	assert_eq(Globals.hidden_menus, [options], "Precondition: Options is on the stack")

	menu.controls_back_button.pressed.emit()
	await wait_process_frames(SETTLE_FRAMES)

	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "Options was popped")
	assert_true(options.key_mapping_button.has_focus(), "Key Mapping button regained focus")
	assert_false(is_instance_valid(menu), "Key Mapping is freed")
	assert_false(is_instance_valid(root), "Its CanvasLayer root is freed too")


## KMB-03 | Opened from the "Unbound Controls" dialog: Back shows the main menu and focuses Start
## through one deferred call (not taken at once, taken by the next frame, entered once)
func test_kmb_03_back_from_dialog_path_focuses_start_deferred() -> void:
	var opened: Array = await _open_from_unbound_dialog()
	var panel: Panel = opened[0]
	var start_button: Button = opened[1]
	var menu: Control = opened[2]
	var root: Node = menu.owner
	assert_false(panel.visible, "Precondition: the main menu is hidden behind Key Mapping")
	watch_signals(start_button)

	menu._on_controls_back_button_pressed()

	assert_true(panel.visible, "The main menu is shown")
	assert_false(start_button.has_focus(), "Focus is not taken at once: the grab is deferred")
	await wait_process_frames(1)
	assert_true(start_button.has_focus(), "Start has focus after the deferred call")
	assert_signal_emit_count(start_button, "focus_entered", 1)
	assert_true(Globals.hidden_menus.is_empty(), "The main menu was popped")
	assert_false(is_instance_valid(menu), "Key Mapping is freed")
	assert_false(is_instance_valid(root), "Its CanvasLayer root is freed too")


# ==============================================================================
# UNEXPECTED EXIT
# ==============================================================================


## KMB-04 | Opened from Options, removed without Back: Options is shown again and its Key Mapping
## button gets focus (Sourcery, PR #1345)
func test_kmb_04_unexpected_exit_restores_options() -> void:
	var opened: Array = await _open_from_options()
	var options: Node = opened[0]
	var menu: Control = opened[1]
	var root: Node = menu.owner

	root.get_parent().remove_child(root)

	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "Options was popped")
	assert_false(menu._intentional_exit, "The exit did not go through Back")
	root.free()
	await wait_process_frames(SETTLE_FRAMES)
	assert_true(options.key_mapping_button.has_focus(), "Key Mapping button regained focus")


## KMB-05 | Opened from the dialog, removed without Back: the main menu is shown again and
## Start gets focus (Sourcery, PR #1345)
func test_kmb_05_unexpected_exit_restores_main_menu() -> void:
	var opened: Array = await _open_from_unbound_dialog()
	var panel: Panel = opened[0]
	var start_button: Button = opened[1]
	var menu: Control = opened[2]
	var root: Node = menu.owner

	root.get_parent().remove_child(root)

	assert_true(panel.visible, "The main menu is shown")
	assert_true(Globals.hidden_menus.is_empty(), "The main menu was popped")
	root.free()
	await wait_process_frames(1)
	assert_true(start_button.has_focus(), "Start has focus")


# ==============================================================================
# MENU STACK
# ==============================================================================


## KMB-06 | Two Back presses in one frame restore only one menu (Pause → Options → Key Mapping)
func test_kmb_06_second_back_restores_only_one_menu() -> void:
	var lower: Panel = Panel.new()
	lower.name = "PauseMock"
	add_child_autofree(lower)
	lower.visible = false
	Globals.hidden_menus.push_back(lower)
	var opened: Array = await _open_from_options()
	var options: Node = opened[0]
	var menu: Control = opened[1]

	menu._on_controls_back_button_pressed()
	menu.controls_back_button.pressed.emit()  # same frame: the free hasn't run yet
	await wait_process_frames(1)

	assert_true(options.visible, "The first Back shows Options")
	assert_false(lower.visible, "The second Back does not show the menu below Options")
	assert_eq(Globals.hidden_menus, [lower], "Only one entry was popped")


## KMB-07 | A freed entry above Options is skipped: Options is shown and gets focus back
func test_kmb_07_back_skips_freed_entry() -> void:
	var opened: Array = await _open_from_options()
	var options: Node = opened[0]
	var menu: Control = opened[1]
	var stale: Panel = Panel.new()
	Globals.hidden_menus.push_back(stale)
	stale.free()

	menu._on_controls_back_button_pressed()
	await wait_process_frames(SETTLE_FRAMES)

	assert_true(options.visible, "Options is shown")
	assert_true(Globals.hidden_menus.is_empty(), "The freed entry and Options were popped")
	assert_true(options.key_mapping_button.has_focus(), "Key Mapping button regained focus")


# ==============================================================================
# WEB OVERLAYS
# ==============================================================================


## KMB-08 | Web, opened from Options: one eval shows the five Options buttons and hides
## controls-back-button. Options pushes itself only after Key Mapping's _ready(), so this also
## checks the restored menu is read on exit, not in _ready()
func test_kmb_08_web_options_path_shows_five_options_buttons() -> void:
	var opened: Array = await _open_from_options()
	var menu: Control = opened[1]
	_make_web(menu)

	menu._on_controls_back_button_pressed()

	assert_eq(get_call_count(_js_bridge, "eval"), 1, "One overlay swap")
	var code: String = _eval_codes()[0]
	for id: String in OPTIONS_BUTTON_IDS:
		assert_true(
			code.contains("getElementById('%s').style.display = 'block'" % id), id + " shown"
		)
	assert_eq(code.count("'block'"), 5, "Exactly the five Options buttons are shown")
	assert_true(code.contains("getElementById('controls-back-button').style.display = 'none'"))
	assert_null(_window["controlsBackPressed"], "Back cleared the window callback")


## KMB-09 | Web, opened from the dialog: no Options button is shown over the main menu, and
## controls-back-button is hidden
func test_kmb_09_web_dialog_path_shows_no_options_buttons() -> void:
	var opened: Array = await _open_from_unbound_dialog()
	var menu: Control = opened[2]
	_make_web(menu)

	menu._on_controls_back_button_pressed()

	assert_eq(get_call_count(_js_bridge, "eval"), 1, "One overlay swap")
	var code: String = _eval_codes()[0]
	assert_false(code.contains("'block'"), "Nothing is shown over the main menu")
	for id: String in OPTIONS_BUTTON_IDS:
		assert_false(code.contains(id), id + " is not touched")
	assert_true(code.contains("getElementById('controls-back-button').style.display = 'none'"))


## KMB-10 | controlsBackPressed is null after Key Mapping is freed (Back, then the free)
func test_kmb_10_window_callback_null_after_free() -> void:
	var opened: Array = await _open_from_options()
	var menu: Control = opened[1]
	_make_web(menu)

	menu._on_controls_back_button_pressed()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(menu), "Key Mapping is freed")
	assert_true(_window.has("controlsBackPressed"), "The slot existed")
	assert_null(_window["controlsBackPressed"], "controlsBackPressed is null")


## KMB-14 | Unexpected web exit restores the opener and swaps its overlays without Back.
func test_kmb_14_unexpected_web_exit_restores_opener_overlays(
	from_options: bool = use_parameters([true, false])
) -> void:
	var opener: Node
	var menu: Control
	if from_options:
		var opened: Array = await _open_from_options()
		opener = opened[0]
		menu = opened[1]
	else:
		var opened: Array = await _open_from_unbound_dialog()
		opener = opened[0]
		menu = opened[2]
	_make_web(menu)
	var root: Node = menu.owner
	assert_false(opener.visible)

	root.queue_free()
	await wait_process_frames(SETTLE_FRAMES)

	assert_false(is_instance_valid(root))
	assert_true(opener.visible, "Unexpected exit restores the opener")
	assert_eq(Globals.hidden_menus, [], "Only the opener was on the stack")
	assert_null(_window["controlsBackPressed"], "The removed menu no longer handles JS Back")
	var codes: Array[String] = _eval_codes()
	assert_eq(codes.size(), 1, "Unexpected exit makes one overlay swap")
	var code: String = "".join(codes)
	assert_true(code.contains("getElementById('controls-back-button').style.display = 'none'"))
	assert_eq(code.count("'block'"), OPTIONS_BUTTON_IDS.size() if from_options else 0)
	for id: String in OPTIONS_BUTTON_IDS:
		if from_options:
			assert_true(code.contains("getElementById('%s').style.display = 'block'" % id))
		else:
			assert_false(code.contains(id), id + " is untouched on the main menu")


# ==============================================================================
# SIGNAL CLEANUP
# ==============================================================================


## KMB-11 | Back, Reset and the conflict dialog's confirmed / canceled are tracked connections:
## connected while open, all gone once Key Mapping leaves the tree
func test_kmb_11_tracked_connections_removed_on_exit() -> void:
	var root: Node = load(GamePaths.KEY_MAPPING_SCENE).instantiate()
	var menu: Control = GutTestHelper.key_mapping_menu_of(root)
	add_child_autofree(root)
	await wait_process_frames(SETTLE_FRAMES)
	var signals: Array[Signal] = [
		menu.controls_back_button.pressed,
		menu.controls_reset_button.pressed,
		menu.conflict_dialog.confirmed,
		menu.conflict_dialog.canceled,
	]
	for source: Signal in signals:
		assert_true(_connected_to(source, menu), "%s connected while open" % source)
	assert_eq(menu.get("_tracked_connections").size(), signals.size(), "All four are tracked")

	remove_child(root)  # Leaves the tree but stays alive, so connections can be checked.

	for source: Signal in signals:
		assert_false(_connected_to(source, menu), "%s disconnected after exit" % source)
	assert_eq(menu.get("_tracked_connections"), [], "No tracked connections left")
	root.free()


## KMB-12 | Without a CanvasLayer owner (script used outside its scene), Back frees the menu
## node itself, never an unrelated parent
func test_kmb_12_node_to_free_falls_back_to_self() -> void:
	var bare: Control = (load(KEY_MAPPING_SCRIPT) as GDScript).new()
	var holder: Node = Node.new()
	holder.add_child(bare)
	bare.owner = holder

	assert_same(bare._get_node_to_free(), bare, "A non-CanvasLayer owner is not freed")
	holder.free()


# ==============================================================================
# DUPLICATE OPEN
# ==============================================================================


## KMB-13 | Options' JS Controls callback fired twice (the DOM buttons are hidden after the first
## call, but window.controlsPressed stays registered): one Key Mapping opens and Options is
## pushed once, so a later Back or unexpected exit restores Options only after Key Mapping is
## closed (Sourcery, PR #1345)
func test_kmb_13_second_open_request_is_ignored() -> void:
	var options: Node = load(GamePaths.OPTIONS_MENU_SCENE).instantiate()
	add_child_autofree(options)
	await wait_process_frames(1)

	options._on_controls_pressed_js([])
	options._on_controls_pressed_js([])  # same burst, before anything settles
	await wait_process_frames(SETTLE_FRAMES)

	assert_eq(
		get_tree().get_nodes_in_group("key_mapping_menu").size(), 1, "One Key Mapping is open"
	)
	assert_eq(Globals.hidden_menus, [options], "Options is on the stack once")
	assert_false(options.visible, "Options stays hidden behind Key Mapping")

	var menu: Control = _current_key_mapping()
	var root: Node = menu.owner
	root.get_parent().remove_child(root)  # unexpected exit
	root.free()

	assert_true(options.visible, "Options is shown once Key Mapping is gone")
	assert_true(Globals.hidden_menus.is_empty(), "The stack is empty")


## KMB-15 | Stale JS callbacks cannot open another submenu over Key Mapping. Once Back
## restores Options, a fresh open request works again.
func test_kmb_15_other_js_openers_are_blocked_until_options_returns() -> void:
	var opened: Array = await _open_from_options()
	var options: OptionsMenu = opened[0]
	var menu: Control = opened[1]
	var tree_root: Window = get_tree().root
	var children_before: Array[Node] = tree_root.get_children()

	options._on_audio_pressed_js([])
	options._on_advanced_pressed_js([])
	options._on_gameplay_settings_pressed_js([])

	var unexpected_children: Array[Node] = []
	for child: Node in tree_root.get_children():
		if child not in children_before:
			unexpected_children.append(child)
			autofree(child)
	assert_eq(unexpected_children, [], "No other submenu was added to the scene tree")
	assert_eq(Globals.hidden_menus, [options], "No callback pushed Options again")
	assert_false(options.visible, "Options remains hidden while Key Mapping is open")
	if not unexpected_children.is_empty():
		return

	menu.controls_back_button.pressed.emit()
	await wait_process_frames(SETTLE_FRAMES)
	assert_true(options.visible, "Back restored Options")
	assert_eq(Globals.hidden_menus, [])

	options._on_controls_pressed_js([])
	assert_not_null(_current_key_mapping(), "A new request can open Key Mapping again")
	assert_false(options.visible)
	assert_eq(Globals.hidden_menus, [options], "The new open pushed Options once")
