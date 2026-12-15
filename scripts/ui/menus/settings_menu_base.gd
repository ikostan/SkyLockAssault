## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## res://scripts/ui/menus/settings_menu_base.gd
##
## Shared base class for settings sub-menus (Gameplay, Audio, Advanced and Key Mapping).
##
## Owns the boilerplate every settings menu used to repeat:
##   * Signal cleanup: connections created by safe_connect() are tracked and removed on
##     teardown (pre-existing connections are never touched). safe_disconnect() tolerates a
##     freed emitter or a missing connection.
##   * Web overlays: update_web_overlays() shows/hides DOM elements through the bridge, in
##     test builds only (_is_test_build(): web with the "ci" feature). The player build
##     (`Web`) and `Web_benchmark` make no overlay eval() (#1191).
##   * Menu stack: the nearest live Globals.hidden_menus entry is popped and re-shown on
##     exit (freed entries above it are discarded).
##   * Focus: _grab_initial_focus() routes through Globals.ensure_initial_focus().
##
## Exit paths (both restore at most one live menu):
##   Back button -> _go_back(): sets _intentional_exit, pops and shows the previous menu,
##                  swaps overlays, frees _get_node_to_free() (this menu by default). The
##                  tree_exited that follows does NOT pop.
##   Unexpected  -> tree_exited -> _teardown(): pops and shows the previous menu on every
##                  platform, returns focus to it (_on_previous_menu_restored()), then swaps
##                  overlays (test builds only: web + "ci").
##
## Teardown runs at most once per instance: the subclass _cleanup() hook first, then the
## tracked signals are disconnected, then (unexpected exit only) the stack/overlay handling
## above.
##
## Subclasses call super() at the top of _ready() and override the virtual hooks below
## (_get_menu_name, _get_overlay_ids, _get_previous_menu_overlay_ids,
## _get_initial_focus_control, _get_focus_controls, _on_previous_menu_restored, _cleanup,
## _get_node_to_free) as needed.

class_name SettingsMenuBase
extends Control

## DOM overlays of the Options menu, which is the menu every settings sub-menu returns to.
const OPTIONS_MENU_OVERLAY_IDS: Array[String] = [
	"controls-button", "audio-button", "advanced-button", "gameplay-button", "options-back-button"
]

## The wrappers abstract the JavaScriptBridge and OS singletons so tests can inject doubles.
var js_bridge_wrapper: JavaScriptBridgeWrapper = JavaScriptBridgeWrapper.new()
var os_wrapper: OSWrapper = OSWrapper.new()
## JS `window` interface; only set in test builds (web + "ci"). Variant so tests can inject a
## Dictionary.
var js_window: Variant
## True once the exit was requested through the Back button (_go_back()).
var _intentional_exit: bool = false
## True once _teardown() has run; makes repeated tree_exited / direct calls no-ops.
var _torn_down: bool = false
## True once the subclass _cleanup() hook has run.
var _cleanup_done: bool = false
## Connections created by safe_connect(): [{"signal": Signal, "callable": Callable}, ...]
var _tracked_connections: Array[Dictionary] = []


func _ready() -> void:
	## Common setup. Subclasses must call super() first in their own _ready().
	process_mode = Node.PROCESS_MODE_ALWAYS  # Settings menus are usable while paused.
	if not tree_exited.is_connected(_on_tree_exited):
		tree_exited.connect(_on_tree_exited)


# ==============================================================================
# SIGNAL HELPERS
# ==============================================================================


## Connects a signal to a callable and tracks it for automatic teardown cleanup.
##
## Only connections created here are tracked and later disconnected. Existing connections are
## left alone and not tracked.
##
## [param signal_obj]: The signal to connect, e.g. button.pressed.
## [param callable]: The handler to connect.
## [param flags]: Optional Object.ConnectFlags.
func safe_connect(signal_obj: Signal, callable: Callable, flags: int = 0) -> void:
	if signal_obj.is_null() or not callable.is_valid():
		_log("safe_connect: null signal or invalid callable - skipping.", Globals.LogLevel.WARNING)
		return
	if signal_obj.is_connected(callable):
		return
	signal_obj.connect(callable, flags)
	_tracked_connections.append({"signal": signal_obj, "callable": callable})


## Disconnects callable from signal_obj if safely possible.
##
## Safe when the emitter has already been freed and when the connection does not exist.
##
## [param signal_obj]: The signal to disconnect from.
## [param callable]: The connected handler.
## Returns true if a connection was actually removed.
func safe_disconnect(signal_obj: Signal, callable: Callable) -> bool:
	if signal_obj.is_null():
		return false
	var emitter: Object = signal_obj.get_object()
	if emitter == null or not is_instance_valid(emitter):
		return false
	if not signal_obj.is_connected(callable):
		return false
	signal_obj.disconnect(callable)
	return true


## Disconnects every connection registered through safe_connect(), newest first.
## :rtype: void
func _disconnect_tracked_signals() -> void:
	for i: int in range(_tracked_connections.size() - 1, -1, -1):
		var entry: Dictionary = _tracked_connections[i]
		safe_disconnect(entry["signal"], entry["callable"])
	_tracked_connections.clear()


# ==============================================================================
# WEB OVERLAY HELPERS
# ==============================================================================


## Shows visible_ids and hides hidden_ids in the DOM with a single eval() call.
##
## No-op outside a test build (see _is_test_build()), or when both lists are empty. The
## overlays are test-only DOM controls for Playwright, so players never get this eval() (#1191).
## Every id is escaped for a single-quoted JS string (see _escape_js_single_quoted()), so an
## id containing an apostrophe, backslash or line break cannot break out of the generated
## script.
##
## [param visible_ids]: DOM element ids to set to display 'block'.
## [param hidden_ids]: DOM element ids to set to display 'none'.
func update_web_overlays(visible_ids: Array, hidden_ids: Array) -> void:
	if visible_ids.is_empty() and hidden_ids.is_empty():
		return
	if not _is_test_build():
		return
	js_bridge_wrapper.eval(_build_overlay_js(visible_ids, hidden_ids), true)


## True when running on web with a usable JS bridge.
## :rtype: bool
func _is_web() -> bool:
	return os_wrapper != null and os_wrapper.has_feature("web") and js_bridge_wrapper != null


## True only in a web test build: _is_web() plus the "ci" feature (the `Web_test` and
## `Web_thread_off` presets). The player build (`Web`) and `Web_benchmark` have no "ci", so
## they get no test buttons, no overlay eval() and no `window.*` test callbacks (#1191).
## Subclasses use this, not _is_web(), for everything that exists only for Playwright.
## :rtype: bool
func _is_test_build() -> bool:
	return _is_web() and os_wrapper.has_feature("ci")


## Builds the DOM display toggles used by update_web_overlays().
##
## Each line checks that its element exists first, so an id missing from the page (for
## example a stale HTML shell) skips only that line instead of throwing and leaving every
## later element in the batch unchanged.
## :rtype: String
static func _build_overlay_js(visible_ids: Array, hidden_ids: Array) -> String:
	var statement: String = (
		"if (document.getElementById('%s')) "
		+ "document.getElementById('%s').style.display = '%s';"
	)
	var lines: PackedStringArray = []
	for id: Variant in visible_ids:
		var escaped: String = _escape_js_single_quoted(str(id))
		lines.append(statement % [escaped, escaped, "block"])
	for id: Variant in hidden_ids:
		var escaped: String = _escape_js_single_quoted(str(id))
		lines.append(statement % [escaped, escaped, "none"])
	return "\n".join(lines)


## Escapes value for use inside a single-quoted JS string literal.
##
## Backslash goes first so the escapes added afterwards are not doubled. Plain DOM ids come
## back unchanged, so the generated statements keep the format the DOM/Playwright tests use.
## :rtype: String
static func _escape_js_single_quoted(value: String) -> String:
	var escaped: String = value.replace("\\", "\\\\").replace("'", "\\'")
	escaped = escaped.replace("\n", "\\n").replace("\r", "\\r")
	return escaped.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


# ==============================================================================
# NAVIGATION & TEARDOWN
# ==============================================================================


## Back-button exit path. Call this from the subclass Back handler (Godot and JS).
##
## Marks the exit intentional, restores exactly one previous menu, swaps the overlays and
## frees the menu. Repeated calls before the node is freed are ignored, so a double click
## (or Godot + DOM Back in the same frame) cannot pop a second menu.
## :rtype: void
func _go_back() -> void:
	if _intentional_exit:
		_log(_get_menu_name() + ": Back already requested - ignoring.", Globals.LogLevel.DEBUG)
		return
	_intentional_exit = true
	_log(_get_menu_name() + ": Back button pressed.", Globals.LogLevel.DEBUG)

	var prev_menu: Node = _restore_previous_menu()
	if prev_menu != null:
		_on_previous_menu_restored(prev_menu)
		update_web_overlays(_get_previous_menu_overlay_ids(), _get_overlay_ids())
	else:
		_log("No hidden menu to show.", Globals.LogLevel.INFO)
		update_web_overlays([], _get_overlay_ids())

	_get_node_to_free().queue_free()


func _on_tree_exited() -> void:
	## Unexpected removal, or the tree_exited that follows _go_back()'s queue_free().
	_teardown()


## Single, idempotent teardown shared by both exit paths.
##
## Order: subclass _cleanup() -> tracked signal disconnects -> (unexpected exit only) menu
## stack restore, focus and overlay swap. After Back, _go_back() already did all three.
## :rtype: void
func _teardown() -> void:
	if _torn_down:
		return
	_torn_down = true
	_log(_get_menu_name() + ": teardown on tree exit.", Globals.LogLevel.DEBUG)

	_run_cleanup()
	_disconnect_tracked_signals()

	# Back path: _go_back() already restored the menu and swapped the overlays. Repeating the
	# hide here could hide the overlay of a replacement menu opened before this free (#1282).
	if _intentional_exit:
		return

	var prev_menu: Node = _restore_previous_menu()
	if prev_menu != null:
		_log(
			_get_menu_name() + " exited unexpectedly; restored menu: " + prev_menu.name,
			Globals.LogLevel.DEBUG
		)
		# Focus can't be taken outside the tree (e.g. during shutdown), so only a menu that is
		# still in it gets focus back (PR #1345).
		if prev_menu.is_inside_tree() and not prev_menu.is_queued_for_deletion():
			_on_previous_menu_restored(prev_menu)

	var visible_ids: Array = _get_previous_menu_overlay_ids() if prev_menu != null else []
	update_web_overlays(visible_ids, _get_overlay_ids())


## Runs the subclass _cleanup() hook at most once.
## :rtype: void
func _run_cleanup() -> void:
	if _cleanup_done:
		return
	_cleanup_done = true
	_cleanup()


## Pops Globals.hidden_menus down to the nearest live menu and makes it visible.
##
## Freed entries are stale and are discarded, so a live menu below them is still restored
## instead of leaving the player with no visible screen. The popping is done by
## Globals.pop_hidden_menu(), shared with every other menu that restores the previous one.
##
## :returns: The restored menu, or null if no live menu was left on the stack or Globals
##   is unavailable.
## :rtype: Node
func _restore_previous_menu() -> Node:
	if not is_instance_valid(Globals):
		return null
	var prev_menu: Node = Globals.pop_hidden_menu()
	if prev_menu == null:
		return null
	prev_menu.visible = true
	_log("Showing menu: " + prev_menu.name, Globals.LogLevel.DEBUG)
	return prev_menu


# ==============================================================================
# FOCUS
# ==============================================================================


## Gives initial keyboard/gamepad focus to _get_initial_focus_control().
## :rtype: void
func _grab_initial_focus() -> void:
	var candidate: Control = _get_initial_focus_control()
	if candidate == null or not is_instance_valid(Globals):
		return
	Globals.ensure_initial_focus(candidate, _get_focus_controls(), _get_menu_name())


# ==============================================================================
# VIRTUAL HOOKS (override in subclasses)
# ==============================================================================


## Human-readable menu name used in logs and focus context.
## :rtype: String
func _get_menu_name() -> String:
	return str(name)


## DOM overlay ids owned by this menu (shown on open, hidden on exit).
## :rtype: Array[String]
func _get_overlay_ids() -> Array[String]:
	return []


## DOM overlay ids of the menu restored from the stack.
## :rtype: Array[String]
func _get_previous_menu_overlay_ids() -> Array[String]:
	return OPTIONS_MENU_OVERLAY_IDS


## Control that receives initial focus; null skips the focus grab.
## :rtype: Control
func _get_initial_focus_control() -> Control:
	return null


## Controls that count as "focus already inside this menu".
## :rtype: Array[Control]
func _get_focus_controls() -> Array[Control]:
	return []


## Called right after the previous menu is shown, on Back and on an unexpected exit (on an
## unexpected exit only while that menu is still in the tree). Use it to restore focus in that
## menu.
## :param _prev_menu: The menu that was just restored.
## :type _prev_menu: Node
## :rtype: void
func _on_previous_menu_restored(_prev_menu: Node) -> void:
	pass


## Subclass teardown: release JS callbacks and any state the base does not track.
## Runs once, before the base disconnects tracked signals.
## :rtype: void
func _cleanup() -> void:
	pass


## Node that _go_back() frees. Defaults to this menu.
##
## A menu whose script sits on a child of its scene root returns the root instead, so Back
## doesn't leave the empty root in the tree. Key Mapping does this: its root is a CanvasLayer
## so it draws above the HUD (#1181).
## :rtype: Node
func _get_node_to_free() -> Node:
	return self


# ==============================================================================
# INTERNAL
# ==============================================================================


## Logs through Globals when it is still alive (it may be gone during shutdown).
## :rtype: void
func _log(message: String, level: Globals.LogLevel) -> void:
	if is_instance_valid(Globals):
		Globals.log_message(message, level)
