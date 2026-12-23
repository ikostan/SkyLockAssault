## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## Threaded Scene Loader: threaded_scene_loader.gd
##
## Shared base for screens that load a scene in the background behind a progress bar: the
## loading screen and the splash screen (#1183). It owns the whole loader, in four steps that
## run in this order:
##   1. [method _start_load] (from [method _ready]): resolves the target path, optionally checks
##      that it exists, and requests it through [method ResourceLoader.load_threaded_request].
##   2. [method _poll_resource_backend]: polls the threaded loader and only ever raises
##      [member display_target]; checks that the result is a [PackedScene].
##   3. [method _update_presentation_handler]: moves the bar toward [member display_target] at
##      [member presentation_speed] per second.
##   4. [method _evaluate_transition_router]: once the load has settled, the bar has reached
##      [constant TRANSITION_PROGRESS_THRESHOLD] and [member min_load_time] has passed, calls
##      [method _change_to_next_scene], which clears [member Globals.next_scene], waits for the
##      optional completion hold and swaps in the next scene (or a direct-load fallback).
##
## On web, a load that is still running after [constant SLOW_LOAD_SEC] lowers the frame rate
## until it settles ([method _update_slow_load_cap], #1364): when drawing takes all of the
## browser's time, the threaded loader hardly runs, and a load of under 1 s takes over 20 s.
##
## Subclasses don't override any logic: they set the settings below in [method Object._init].
## Settings must be set there (not in _ready()), because [method _ready] already uses them.
##
## :vartype min_load_time: float
## :vartype completion_hold_sec: float
## :vartype use_manual_swap: bool
## :vartype log_swap_timing: bool
## :vartype fallback_scene: String
## :vartype empty_path_uses_fallback: bool
## :vartype check_path_exists: bool
## :vartype use_sub_threads: bool
## :vartype label_prefix: String
## :vartype progress_bar_path: NodePath
## :vartype label_path: NodePath
## :vartype request_failed_message: String
## :vartype empty_target_message: String
## :vartype empty_target_log_level: int
## :vartype resolved_next_scene: String
## :vartype loader_progress: float
## :vartype display_target: float
## :vartype load_start_time: float
## :vartype is_scene_loaded: bool
## :vartype scene: PackedScene
## :vartype load_failed: bool
## :vartype transitioning: bool
## :vartype progress_bar: ProgressBar
## :vartype label: Label

class_name ThreadedSceneLoader
extends Control

## Scene used when there is no target path (see [member fallback_scene]).
const DEFAULT_STARTUP_SCENE := "res://scenes/main_menu.tscn"
## The bar must reach this value before the router may change the scene.
const TRANSITION_PROGRESS_THRESHOLD: float = 99.9
## Seconds a web load may take before the frame rate is lowered. Normal loads finish sooner.
const SLOW_LOAD_SEC: float = 1.5
## Frame rate limit while a slow web load is running.
const SLOW_LOAD_MAX_FPS: int = 10

## How fast the bar moves toward [member display_target], in percent per second.
@export_range(0.0, 500.0, 0.1, "or_greater") var presentation_speed: float:
	get:
		return _presentation_speed
	set(value):
		_presentation_speed = max(0.0, value)

# --- Settings (subclasses set these in _init()) ---

## Minimum time in seconds the screen stays up, so it never just flickers.
var min_load_time: float = 1.0
## Seconds to hold at 100% before the swap; 0 means no hold. The hold ignores time scale.
var completion_hold_sec: float = 0.0
## True: instantiate the scene, add it to the root and free this screen by hand.
## False: use [method SceneTree.change_scene_to_packed].
var use_manual_swap: bool = false
## Logs the "(ticks: N)" telemetry lines that tests/telemetry_and_hold_test.py (PW-HOLD-01)
## reads. These two lines must stay word for word.
var log_swap_timing: bool = false
## Scene to load when there is no target path.
var fallback_scene: String = DEFAULT_STARTUP_SCENE
## True: an empty [member Globals.next_scene] at start loads [member fallback_scene] (the splash
## screen at boot). False: it is an error, and the router falls back at transition time.
var empty_path_uses_fallback: bool = false
## Checks [method ResourceLoader.exists] before the threaded request.
var check_path_exists: bool = false
## Passed to [method ResourceLoader.load_threaded_request] as use_sub_threads.
var use_sub_threads: bool = false
## When not empty, the label shows this text plus the bar value, e.g. "Loading: 42%".
var label_prefix: String = ""
## Node paths of the bar and the label; they differ between the two scenes. Read by
## [method _get_progress_bar] and [method _get_label].
var progress_bar_path: NodePath = ^"ProgressBar"
var label_path: NodePath = ^"Label"
## Logged as ERROR when the threaded request is refused. {path} and {error} are filled in.
var request_failed_message: String = "Failed to start loading: {error}"
## Logged at [member empty_target_log_level] when the router finds no target path.
var empty_target_message: String = "Empty next_scene - returning to main menu."
var empty_target_log_level: Globals.LogLevel = Globals.LogLevel.ERROR

# --- State ---

var resolved_next_scene: String = ""  # Path requested in _ready(); polled and routed to.
var loader_progress: float = 0.0  # Current smoothed progress value shown by the bar.
var display_target: float = 0.0  # Value the bar moves toward; only ever goes up.
var load_start_time: float = 0.0  # Timestamp in seconds when the screen started.
var is_scene_loaded: bool = false  # True once the threaded load returned a PackedScene.
var scene: PackedScene = null  # The loaded scene.
var load_failed: bool = false  # True once the request or the load failed.
var transitioning: bool = false  # Locks the router so the scene changes only once.

var _presentation_speed: float = 50.0
var _is_web_build: bool = false  # Cached in _ready(); only web builds lower the frame rate.
var _slow_load_cap_active: bool = false  # True while the frame rate is lowered.
var _original_max_fps: int = 0  # Engine.max_fps from before the cap, put back afterwards.

@onready var progress_bar: ProgressBar = _get_progress_bar()
@onready var label: Label = _get_label()  # null when unused and absent (no label_prefix).


func _ready() -> void:
	load_start_time = Time.get_ticks_msec() / 1000.0
	_is_web_build = _is_web()
	_start_load()


func _process(delta: float) -> void:
	_poll_resource_backend()
	_update_slow_load_cap()
	_update_presentation_handler(delta)
	_evaluate_transition_router()


## Puts the frame rate back if the screen is removed while a slow load is still running.
func _exit_tree() -> void:
	_lift_slow_load_cap()


## Step 1: resolves [member resolved_next_scene] and requests it from the threaded loader.
## Every failure sets [member load_failed] and pushes the bar to the end, so the router can
## still reach the direct-load fallback.
func _start_load() -> void:
	resolved_next_scene = Globals.next_scene
	if resolved_next_scene.is_empty():
		if not empty_path_uses_fallback:
			_mark_load_failed("Next scene path is empty!")
			return
		resolved_next_scene = fallback_scene

	# Explicit check to catch missing/invalid paths immediately
	if check_path_exists and not ResourceLoader.exists(resolved_next_scene):
		_mark_load_failed("Next scene does not exist: " + resolved_next_scene)
		return

	var err: Error = _request_threaded_load(resolved_next_scene)
	if err != OK:
		_mark_load_failed(
			request_failed_message.format({"path": resolved_next_scene, "error": err})
		)
	else:
		Globals.log_message("Loading started successfully.", Globals.LogLevel.DEBUG)


## Step 2: polls the threaded loader until the load has finished or failed.
func _poll_resource_backend() -> void:
	# Once the load has settled there is nothing left to poll, and the bar's target is the end.
	if is_scene_loaded or load_failed:
		display_target = 100.0
		return

	var progress_array: Array = []
	var status: int = ResourceLoader.load_threaded_get_status(resolved_next_scene, progress_array)

	match status:
		ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			if progress_array.size() > 0:
				var backend_progress: float = progress_array[0] * 100.0
				# Preserve strictly monotonic progress scaling
				display_target = max(display_target, backend_progress)
			else:
				Globals.log_message(
					"Progress array empty during IN_PROGRESS.", Globals.LogLevel.WARNING
				)

		ResourceLoader.THREAD_LOAD_LOADED:
			display_target = 100.0
			var loaded_res := ResourceLoader.load_threaded_get(resolved_next_scene)

			# Type check validation on retrieved resource
			if loaded_res is PackedScene:
				scene = loaded_res
				is_scene_loaded = true
				Globals.log_message("Scene loaded successfully.", Globals.LogLevel.DEBUG)
			else:
				Globals.log_message(
					"Loaded resource is null or not a PackedScene.", Globals.LogLevel.ERROR
				)
				load_failed = true

		ResourceLoader.THREAD_LOAD_FAILED, ResourceLoader.THREAD_LOAD_INVALID_RESOURCE:
			_mark_load_failed("Loading failed or invalid.")


## Lowers the frame rate to [constant SLOW_LOAD_MAX_FPS] once a web load has been running for
## [constant SLOW_LOAD_SEC], and puts it back as soon as the load has settled. The idle time
## between frames is what lets the threaded loader finish (#1364).
func _update_slow_load_cap() -> void:
	if is_scene_loaded or load_failed:
		_lift_slow_load_cap()
		return
	if not _is_web_build or _slow_load_cap_active:
		return

	var elapsed_time: float = (Time.get_ticks_msec() / 1000.0) - load_start_time
	if elapsed_time < SLOW_LOAD_SEC:
		return
	# A lower limit that is already set helps the loader even more, so leave it alone.
	if Engine.max_fps > 0 and Engine.max_fps <= SLOW_LOAD_MAX_FPS:
		return

	_original_max_fps = Engine.max_fps
	_slow_load_cap_active = true
	Engine.max_fps = SLOW_LOAD_MAX_FPS
	Globals.log_message(
		"Slow load: frame rate limited to %d until it finishes." % SLOW_LOAD_MAX_FPS,
		Globals.LogLevel.DEBUG
	)


## Restores the frame rate limit from before the cap. Does nothing when no cap is active, or
## when something else has changed the limit in the meantime: the newer limit is kept.
func _lift_slow_load_cap() -> void:
	if not _slow_load_cap_active:
		return
	_slow_load_cap_active = false
	if Engine.max_fps == SLOW_LOAD_MAX_FPS:
		Engine.max_fps = _original_max_fps


## Step 3: steps the bar linearly toward [member display_target] and updates the label.
func _update_presentation_handler(delta: float) -> void:
	loader_progress = move_toward(loader_progress, display_target, presentation_speed * delta)

	progress_bar.value = loader_progress
	if not label_prefix.is_empty():
		label.text = label_prefix + str(int(loader_progress)) + "%"


## Step 4: changes the scene once the load has settled, the bar is full and the minimum time
## has passed. Runs at most once.
func _evaluate_transition_router() -> void:
	var elapsed_time: float = (Time.get_ticks_msec() / 1000.0) - load_start_time

	if (
		(is_scene_loaded or load_failed)
		and elapsed_time >= min_load_time
		and loader_progress >= TRANSITION_PROGRESS_THRESHOLD
		and not transitioning
	):
		transitioning = true  # Lock to prevent re-entry
		_change_to_next_scene()


## Fills the bar, clears [member Globals.next_scene], waits for the optional completion hold and
## then swaps in the loaded scene, or loads the target (or [member fallback_scene]) directly.
## With no hold it runs to the end synchronously.
func _change_to_next_scene() -> void:
	# Ensure the bar visually fills completely to 100%
	progress_bar.value = 100.0

	# Cache, then consume the global path before yielding, so a later loader never sees it.
	var target_path: String = resolved_next_scene
	Globals.next_scene = ""

	if log_swap_timing:
		# In-engine completion ticks, logged right before the hold
		Globals.log_message(
			"Scene loaded successfully. (ticks: %d)" % Time.get_ticks_msec(), Globals.LogLevel.DEBUG
		)

	if completion_hold_sec > 0.0:
		# Pause at 100% so the player clearly sees completion.
		await _wait_completion_hold()

	if target_path.is_empty():
		Globals.log_message(empty_target_message, empty_target_log_level)
		_change_scene_to_file(fallback_scene)
	elif load_failed:
		Globals.log_message("Fallback: Loading scene directly.", Globals.LogLevel.WARNING)
		_change_scene_to_file(target_path)
	elif not (is_instance_valid(scene) and scene is PackedScene):
		Globals.log_message(
			"PackedScene validation failed during scene transition. Direct load fallback.",
			Globals.LogLevel.ERROR
		)
		_change_scene_to_file(target_path)
	elif use_manual_swap:
		_swap_in_scene_manually(scene)
	else:
		_change_scene_to_packed(scene)


## Waits [member completion_hold_sec] of real time, whatever the time scale.
## Reads the clock instead of using a [SceneTreeTimer]: a timer is charged the whole delta of
## the frame it is created in, so after a slow frame the hold would end early (#1364).
func _wait_completion_hold() -> void:
	var tree: SceneTree = get_tree()
	var hold_end_msec: int = Time.get_ticks_msec() + ceili(completion_hold_sec * 1000.0)
	while Time.get_ticks_msec() < hold_end_msec:
		await tree.process_frame


## Logs [param message] as ERROR, sets [member load_failed] and pushes the bar to the end;
## polling stops once load_failed is set, so without that the router would wait forever.
func _mark_load_failed(message: String) -> void:
	Globals.log_message(message, Globals.LogLevel.ERROR)
	load_failed = true
	display_target = 100.0


## Instantiates [param packed], makes it the current scene and frees this screen.
func _swap_in_scene_manually(packed: PackedScene) -> void:
	if log_swap_timing:
		# In-engine instantiate ticks, logged immediately before instantiation
		Globals.log_message(
			"[SWAP TIMING] 1. .instantiate() (ticks: %d)" % Time.get_ticks_msec(),
			Globals.LogLevel.DEBUG
		)
	var new_scene_node := packed.instantiate()

	# Add to the root, which runs _enter_tree() and _ready()
	get_tree().root.add_child(new_scene_node)

	# Swap the active scene and free this screen
	get_tree().current_scene = new_scene_node
	queue_free()


## Returns the progress bar the loader drives: the node at [member progress_bar_path].
## Override it when the bar can't be found by a fixed path.
func _get_progress_bar() -> ProgressBar:
	return get_node(progress_bar_path)


## Returns the label that shows [member label_prefix]: the node at [member label_path].
## The label is only written when [member label_prefix] is set, so only then is it required:
## with an empty prefix a missing node gives [code]null[/code] instead of an error.
## Override it when the label can't be found by a fixed path.
func _get_label() -> Label:
	if label_prefix.is_empty():
		return get_node_or_null(label_path) as Label
	return get_node(label_path)


## Returns true in a web build. A separate method so tests can run the web branch.
func _is_web() -> bool:
	return OSWrapper.new().has_feature("web")


## Requests a threaded load of [param path] and returns the loader's result. A separate method
## so tests can force a failed request.
func _request_threaded_load(path: String) -> Error:
	return ResourceLoader.load_threaded_request(path, "", use_sub_threads)


## Changes the current scene to the file at [param path]. A separate method so tests can stub
## the scene change.
func _change_scene_to_file(path: String) -> void:
	get_tree().change_scene_to_file(path)


## Changes the current scene to [param packed]. A separate method so tests can stub the scene
## change.
func _change_scene_to_packed(packed: PackedScene) -> void:
	get_tree().change_scene_to_packed(packed)
