# gdlint: disable=max-public-methods
## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_threaded_scene_loader.gd
##
## GUT suite for threaded_scene_loader.gd, the loader shared by the loading and splash screens
## (#1183). Covers what the per-screen suites (gdUnit4 test_loading_screen.gd, GUT
## test_splash_screen.gd) don't:
## 1. Completion hold: a hold of 0 swaps at once; a hold above 0 waits for it.
## 2. use_manual_swap picks the manual swap or change_scene_to_packed.
## 3. A custom fallback_scene is used when the path is empty, at start and at transition.
## 4. Each screen's settings carry through from its _init(); the bar and label come
##    from overridable getters.
## 5. Both screens still log the same lines, word for word (PW-HOLD-01 reads the ticks lines).
## 6. Slow web loads (#1364): the frame rate is lowered only on web and only after
##    SLOW_LOAD_SEC, and always put back.
## Scene changes are stubbed on partial doubles, except in the manual-swap log test, which swaps
## in a dummy scene and restores the previous current scene afterwards.

extends "res://addons/gut/test.gd"

const LOADER_SCRIPT_PATH: String = "res://scripts/ui/screens/threaded_scene_loader.gd"
const LOADING_SCREEN_PATH: String = "res://scenes/loading_screen.tscn"
const SPLASH_SCREEN_PATH: String = "res://scenes/splash_screen.tscn"
const DEFAULT_STARTUP_SCENE: String = "res://scenes/main_menu.tscn"
## A small scene used as a load target.
const ALT_TARGET_SCENE: String = "res://scenes/fps_counter.tscn"
## A real scene that is not the default, used as a custom fallback_scene.
const CUSTOM_FALLBACK_SCENE: String = "res://scenes/loading_screen.tscn"
const DUMMY_SCENE_NAME: String = "LoaderTestDummyScene"
## Frames a threaded load may take before a test gives up.
const MAX_FRAMES: int = 600


## Collects every logged line while it is added with OS.add_logger().
class LogCapture:
	extends Logger
	var lines: Array[String] = []
	var _mutex: Mutex = Mutex.new()

	func _log_message(message: String, _error: bool) -> void:
		_mutex.lock()
		lines.append(message)
		_mutex.unlock()

	## Returns every captured line that contains [param text], with the timestamp kept.
	func lines_with(text: String) -> Array[String]:
		_mutex.lock()
		var found: Array[String] = []
		for line: String in lines:
			if line.contains(text):
				found.append(line.strip_edges())
		_mutex.unlock()
		return found

	## Returns the captured lines that match [param pattern] (a RegEx).
	func lines_matching(pattern: String) -> Array[String]:
		var regex := RegEx.create_from_string(pattern)
		_mutex.lock()
		var found: Array[String] = []
		for line: String in lines:
			if regex.search(line.strip_edges()) != null:
				found.append(line.strip_edges())
		_mutex.unlock()
		return found


var _loader: Control
var _original_next_scene: String
var _original_settings: GameSettingsResource
var _original_current_scene: Node
var _original_max_fps: int
var _log: LogCapture = null


func before_each() -> void:
	_original_next_scene = Globals.next_scene
	_original_current_scene = get_tree().current_scene
	_original_settings = Globals.settings
	_original_max_fps = Engine.max_fps
	# Silence logs unless a test captures them
	Globals.settings = GameSettingsResource.new()
	Globals.settings.current_log_level = 4


func after_each() -> void:
	if _log != null:
		OS.remove_logger(_log)
		_log = null
	if is_instance_valid(_loader):
		_loader.set_process(false)
		await _drain_threaded_load(_loader.resolved_next_scene)
		# A loader added to the root by hand (not autofreed) whose swap never ran.
		if (
			is_instance_valid(_loader)
			and _loader.get_parent() == get_tree().root
			and not _loader.is_queued_for_deletion()
		):
			_loader.queue_free()
	Globals.next_scene = _original_next_scene
	Globals.settings = _original_settings
	# GUT frees the loader after this. If a failed test left the cap on, freeing the loader
	# would put the test's own limit back, so lift it first.
	if is_instance_valid(_loader):
		_loader._lift_slow_load_cap()
	Engine.max_fps = _original_max_fps
	_loader = null
	# Undo a real manual swap: restore the previous current scene and free the dummy.
	var current: Node = get_tree().current_scene
	if is_instance_valid(current) and current.name == DUMMY_SCENE_NAME:
		get_tree().current_scene = (
			_original_current_scene if is_instance_valid(_original_current_scene) else null
		)
		current.free()


## Waits for a threaded load of [param path] to finish and fetches it, so no request outlives
## its test (same rules as test_splash_screen.gd).
func _drain_threaded_load(path: String) -> void:
	if path.is_empty():
		return
	var frames: int = 0
	while (
		ResourceLoader.load_threaded_get_status(path) == ResourceLoader.THREAD_LOAD_IN_PROGRESS
		and frames < MAX_FRAMES
	):
		await get_tree().process_frame
		frames += 1
	var status: int = ResourceLoader.load_threaded_get_status(path)
	if status == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
		fail_test(
			"Threaded load of '%s' still in progress after %d frames; fetching it." % [path, frames]
		)
		ResourceLoader.load_threaded_get(path)
	elif status == ResourceLoader.THREAD_LOAD_LOADED or status == ResourceLoader.THREAD_LOAD_FAILED:
		ResourceLoader.load_threaded_get(path)


## Starts capturing log lines at DEBUG level.
func _capture_logs() -> void:
	Globals.settings.current_log_level = Globals.LogLevel.DEBUG
	_log = LogCapture.new()
	OS.add_logger(_log)


## Returns a PackedScene whose root is a plain Node2D named DUMMY_SCENE_NAME.
func _make_dummy_scene() -> PackedScene:
	var root := Node2D.new()
	root.name = DUMMY_SCENE_NAME
	var packed := PackedScene.new()
	packed.pack(root)
	root.free()
	return packed


## Builds a partial double of the bare ThreadedSceneLoader with a ProgressBar and a Label at
## its default node paths and every scene change stubbed. [param configure] runs before the
## loader enters the tree, so settings it sets are in place for _ready().
func _create_bare_loader(configure: Callable = Callable()) -> Control:
	var loader: Control = partial_double(load(LOADER_SCRIPT_PATH)).new()
	var bar := ProgressBar.new()
	bar.name = "ProgressBar"
	loader.add_child(bar)
	var text := Label.new()
	text.name = "Label"
	loader.add_child(text)
	stub(loader, "_change_scene_to_file").to_do_nothing()
	stub(loader, "_change_scene_to_packed").to_do_nothing()
	stub(loader, "_swap_in_scene_manually").to_do_nothing()
	if configure.is_valid():
		configure.call(loader)
	add_child_autofree(loader)
	return loader


## Instantiates a partial double of the scene at [param path] with its scene changes stubbed.
## [param request_error]: When not OK, _request_threaded_load() returns it.
func _create_stubbed_screen(path: String, request_error: Error = OK) -> Control:
	var screen: Control = partial_double(load(path)).instantiate()
	stub(screen, "_change_scene_to_file").to_do_nothing()
	stub(screen, "_change_scene_to_packed").to_do_nothing()
	stub(screen, "_swap_in_scene_manually").to_do_nothing()
	if request_error != OK:
		stub(screen, "_request_threaded_load").to_return(request_error)
	add_child_autofree(screen)
	return screen


## Puts [param loader] in the "loaded" state with [param packed] and its own polling stopped.
func _settle_as_loaded(loader: Control, packed: PackedScene) -> void:
	loader.set_process(false)
	await _drain_threaded_load(loader.resolved_next_scene)
	loader.scene = packed
	loader.is_scene_loaded = true
	loader.load_failed = false


# ==========================================================================
# 1. COMPLETION HOLD
# ==========================================================================


## A bare loader has no hold, so the swap happens in the same call.
func test_zero_hold_swaps_without_waiting() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader()
	assert_eq(_loader.completion_hold_sec, 0.0, "A bare loader must default to no hold.")
	var packed := _make_dummy_scene()
	await _settle_as_loaded(_loader, packed)

	_loader._change_to_next_scene()

	assert_called(_loader, "_change_scene_to_packed", [packed])
	assert_eq(Globals.next_scene, "", "The transition must consume Globals.next_scene.")


## With a hold, nothing changes until the hold has passed: the swap is still pending partway
## through, and it happens no earlier than the hold (Sourcery, #1287: a swap after 0.001 s
## used to pass). A SceneTreeTimer is charged the whole delta of the frame it is created in,
## which is how long the previous frame took, so the hold really starts that long before it
## is requested: the clock starts there too. Under CI load that delta can pass 0.1 s, so a
## fixed margin is not enough (a swap 0.38 s into a 0.5 s hold, from a correct loader).
## The pending check runs every frame against the measured time, not after a second timer
## (Qodo, #1287): with a fixed sleep, one CI frame that stalls past the hold expires both
## timers together, and the swap lands before the check although the loader is correct.
## A stalled frame only skips the check here; it can't fail it.
func test_positive_hold_waits_before_swapping() -> void:
	const HOLD_SEC := 0.5
	const TIMING_MARGIN_SEC := 0.05
	const TIMEOUT_SEC := HOLD_SEC + 2.0
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader(func(l: Control) -> void: l.completion_hold_sec = HOLD_SEC)
	var packed := _make_dummy_scene()
	await _settle_as_loaded(_loader, packed)
	var swap_usecs: Array[int] = []
	stub(_loader, "_change_scene_to_packed").to_call(
		func(_packed: PackedScene) -> void: swap_usecs.append(Time.get_ticks_usec())
	)
	await get_tree().process_frame
	var lead_sec := get_process_delta_time()  # Charged to the hold timer in this frame.
	var start_usec := Time.get_ticks_usec() - int(lead_sec * 1_000_000.0)

	_loader._change_to_next_scene()

	assert_not_called(_loader, "_change_scene_to_packed")
	assert_eq(_loader.progress_bar.value, 100.0, "The bar must be full during the hold.")
	assert_eq(Globals.next_scene, "", "Globals.next_scene must be cleared before the hold.")

	# Each pass reads the clock after the frame's wait: a swap recorded by then came no later
	# than now, so while now is still inside the hold, no swap may be recorded yet.
	var elapsed_sec := 0.0
	var pending_checks := 0
	var early_swap_seen_sec := -1.0
	while swap_usecs.is_empty() and elapsed_sec < TIMEOUT_SEC:
		await get_tree().process_frame
		elapsed_sec = (Time.get_ticks_usec() - start_usec) / 1_000_000.0
		if elapsed_sec < HOLD_SEC - TIMING_MARGIN_SEC:
			if swap_usecs.is_empty():
				pending_checks += 1
			else:
				early_swap_seen_sec = elapsed_sec
	assert_lt(
		early_swap_seen_sec,
		0.0,
		(
			"The swap must still be pending partway through the hold, but it was done %.3f s in."
			% early_swap_seen_sec
		)
	)
	gut.p("Swap still pending on %d frame checks inside the hold." % pending_checks)

	assert_called(_loader, "_change_scene_to_packed", [packed])
	assert_eq(swap_usecs.size(), 1, "The swap must happen exactly once.")
	if not swap_usecs.is_empty():
		var held_sec := (swap_usecs[0] - start_usec) / 1_000_000.0
		gut.p("Hold started %.3f s before it was requested." % lead_sec)
		assert_gte(
			held_sec,
			HOLD_SEC - TIMING_MARGIN_SEC,
			"The swap came %.3f s in, before the %.1f s hold." % [held_sec, HOLD_SEC]
		)


## A slow frame right before the hold must not shorten it (#1364). A SceneTreeTimer is charged
## that whole frame, so at 10 FPS a 1.0 s hold ended after about 0.88 s. The clock here starts
## when the hold is requested, with no allowance for the slow frame.
func test_slow_frame_before_hold_does_not_shorten_it() -> void:
	const HOLD_SEC := 0.3
	const SLOW_FRAME_MSEC := 200
	const TIMEOUT_MSEC := 3000
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader(func(l: Control) -> void: l.completion_hold_sec = HOLD_SEC)
	await _settle_as_loaded(_loader, _make_dummy_scene())
	var swap_msecs: Array[int] = []
	stub(_loader, "_change_scene_to_packed").to_call(
		func(_packed: PackedScene) -> void: swap_msecs.append(Time.get_ticks_msec())
	)
	await get_tree().process_frame
	OS.delay_msec(SLOW_FRAME_MSEC)
	await get_tree().process_frame  # This frame's delta now holds the slow frame.
	assert_gte(get_process_delta_time(), 0.1, "The test must run the hold after a slow frame.")

	var start_msec := Time.get_ticks_msec()
	_loader._change_to_next_scene()
	while swap_msecs.is_empty() and Time.get_ticks_msec() - start_msec < TIMEOUT_MSEC:
		await get_tree().process_frame

	assert_eq(swap_msecs.size(), 1, "The swap must happen exactly once.")
	if not swap_msecs.is_empty():
		assert_gte(
			swap_msecs[0] - start_msec, int(HOLD_SEC * 1000.0), "The hold must last its full time."
		)


## The hold runs on real time and the failed load keeps its original destination.
func test_completion_hold_preserves_next_request_at_slow_time_scale() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader(
		func(loader: Control) -> void:
			loader.completion_hold_sec = 0.1
			stub(loader, "_request_threaded_load").to_return(ERR_CANT_OPEN)
	)
	_loader.set_process(false)
	_loader.load_start_time = (Time.get_ticks_msec() / 1000.0) - 2.0
	_loader.loader_progress = 100.0

	var original_time_scale := Engine.time_scale
	Engine.time_scale = 0.01
	_loader._evaluate_transition_router()

	assert_eq(Globals.next_scene, "", "The old target must be consumed before yielding.")
	assert_not_called(_loader, "_change_scene_to_file")
	Globals.next_scene = CUSTOM_FALLBACK_SCENE
	_loader._evaluate_transition_router()

	var deadline := Time.get_ticks_msec() + 1500
	while get_call_count(_loader, "_change_scene_to_file") == 0 and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	Engine.time_scale = original_time_scale

	assert_called(_loader, "_change_scene_to_file", [ALT_TARGET_SCENE])
	assert_called_count(_loader._change_scene_to_file, 1)
	assert_eq(Globals.next_scene, CUSTOM_FALLBACK_SCENE, "The new request must survive the swap.")


# ==========================================================================
# 2. SWAP METHOD
# ==========================================================================


func test_missing_packed_scene_at_swap_uses_resolved_file() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader()
	await _settle_as_loaded(_loader, _make_dummy_scene())
	_loader.scene = null

	_loader._change_to_next_scene()

	assert_called(_loader, "_change_scene_to_file", [ALT_TARGET_SCENE])
	assert_not_called(_loader, "_change_scene_to_packed")
	assert_not_called(_loader, "_swap_in_scene_manually")


## use_manual_swap = true swaps the scene in by hand.
func test_manual_swap_setting_uses_manual_swap() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader(func(l: Control) -> void: l.use_manual_swap = true)
	var packed := _make_dummy_scene()
	await _settle_as_loaded(_loader, packed)

	_loader._change_to_next_scene()

	assert_called(_loader, "_swap_in_scene_manually", [packed])
	assert_not_called(_loader, "_change_scene_to_packed")
	assert_not_called(_loader, "_change_scene_to_file")


## use_manual_swap = false (the default) uses change_scene_to_packed.
func test_packed_swap_setting_uses_change_scene_to_packed() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader()
	assert_false(_loader.use_manual_swap, "A bare loader must default to the packed swap.")
	var packed := _make_dummy_scene()
	await _settle_as_loaded(_loader, packed)

	_loader._change_to_next_scene()

	assert_called(_loader, "_change_scene_to_packed", [packed])
	assert_not_called(_loader, "_swap_in_scene_manually")
	assert_not_called(_loader, "_change_scene_to_file")


## A failed load takes the direct-load fallback whatever the swap setting.
func test_failed_load_ignores_swap_setting() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_bare_loader(func(l: Control) -> void: l.use_manual_swap = true)
	_loader.set_process(false)
	await _drain_threaded_load(_loader.resolved_next_scene)
	_loader.load_failed = true

	_loader._change_to_next_scene()

	assert_called(_loader, "_change_scene_to_file", [ALT_TARGET_SCENE])
	assert_not_called(_loader, "_swap_in_scene_manually")
	assert_not_called(_loader, "_change_scene_to_packed")


# ==========================================================================
# 3. FALLBACK SCENE
# ==========================================================================


## With empty_path_uses_fallback, an empty Globals.next_scene requests the custom fallback.
func test_custom_fallback_scene_is_requested_when_path_empty_at_start() -> void:
	Globals.next_scene = ""
	_loader = _create_bare_loader(
		func(l: Control) -> void:
			l.fallback_scene = CUSTOM_FALLBACK_SCENE
			l.empty_path_uses_fallback = true
	)

	assert_eq(_loader.resolved_next_scene, CUSTOM_FALLBACK_SCENE)
	assert_false(_loader.load_failed, "Resolving to the fallback is not a failure.")
	assert_ne(
		ResourceLoader.load_threaded_get_status(CUSTOM_FALLBACK_SCENE),
		ResourceLoader.THREAD_LOAD_INVALID_RESOURCE,
		"_ready() must request the custom fallback scene."
	)


## Without empty_path_uses_fallback, an empty path fails at start and the router loads the
## custom fallback directly.
func test_custom_fallback_scene_is_loaded_when_target_empty_at_transition() -> void:
	Globals.next_scene = ""
	_capture_logs()
	_loader = _create_bare_loader(
		func(l: Control) -> void: l.fallback_scene = CUSTOM_FALLBACK_SCENE
	)

	assert_true(_loader.load_failed, "An empty path must fail at start by default.")
	assert_eq(_loader.display_target, 100.0, "A failed start must push the bar to the end.")

	_loader._change_to_next_scene()

	assert_called(_loader, "_change_scene_to_file", [CUSTOM_FALLBACK_SCENE])
	assert_not_called(_loader, "_change_scene_to_file", [DEFAULT_STARTUP_SCENE])
	assert_eq(_log.lines_with("Next scene path is empty!").size(), 1)


# ==========================================================================
# 4. SETTINGS CARRY THROUGH TO SUBCLASSES
# ==========================================================================


## The loading screen's _init() values are in place on an instance.
func test_loading_screen_settings_carry_through() -> void:
	var screen: Control = autofree(load(LOADING_SCREEN_PATH).instantiate())

	assert_true(screen is ThreadedSceneLoader, "The loading screen must extend the shared loader.")
	assert_eq(screen.min_load_time, 0.3 if OS.has_feature("web") else 0.2)
	assert_eq(screen.presentation_speed, 120.0)
	assert_eq(screen.completion_hold_sec, 1.0)
	assert_true(screen.use_manual_swap)
	assert_true(screen.log_swap_timing)
	assert_true(screen.check_path_exists)
	assert_true(screen.use_sub_threads)
	assert_false(screen.empty_path_uses_fallback)
	assert_eq(screen.label_prefix, "")
	assert_eq(screen.fallback_scene, DEFAULT_STARTUP_SCENE)


## The splash screen's _init() values are in place on an instance.
func test_splash_screen_settings_carry_through() -> void:
	var screen: Control = autofree(load(SPLASH_SCREEN_PATH).instantiate())

	assert_true(screen is ThreadedSceneLoader, "The splash screen must extend the shared loader.")
	assert_eq(screen.min_load_time, 1.0)
	assert_eq(screen.presentation_speed, 50.0)
	assert_eq(screen.completion_hold_sec, 0.0)
	assert_false(screen.use_manual_swap)
	assert_false(screen.log_swap_timing)
	assert_false(screen.check_path_exists)
	assert_false(screen.use_sub_threads)
	assert_true(screen.empty_path_uses_fallback)
	assert_eq(screen.label_prefix, "Loading: ")
	assert_eq(screen.fallback_scene, DEFAULT_STARTUP_SCENE)


## The node paths resolve to each scene's own bar and label.
func test_progress_bar_and_label_resolve_per_scene() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	var loading: Control = _create_stubbed_screen(LOADING_SCREEN_PATH)
	loading.set_process(false)
	assert_eq(loading.progress_bar, loading.get_node("Panel/Container/ProgressBar"))
	assert_eq(loading.label, loading.get_node("Panel/Container/Label"))
	await _drain_threaded_load(loading.resolved_next_scene)

	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_stubbed_screen(SPLASH_SCREEN_PATH)
	assert_eq(_loader.progress_bar, _loader.get_node("ProgressBar"))
	assert_eq(_loader.label, _loader.get_node("Label"))


## The bar and label come from the overridable getters, not only from the node paths.
func test_overridden_getters_supply_bar_and_label() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	var custom_bar := ProgressBar.new()
	custom_bar.name = "CustomBar"
	var custom_label := Label.new()
	custom_label.name = "CustomLabel"
	_loader = _create_bare_loader(
		func(l: Control) -> void:
			l.add_child(custom_bar)
			l.add_child(custom_label)
			stub(l, "_get_progress_bar").to_return(custom_bar)
			stub(l, "_get_label").to_return(custom_label)
	)
	_loader.set_process(false)

	assert_eq(_loader.progress_bar, custom_bar, "progress_bar must come from the getter.")
	assert_eq(_loader.label, custom_label, "label must come from the getter.")
	_loader.label_prefix = "Loading: "
	_loader.display_target = 40.0
	_loader._update_presentation_handler(1.0)
	assert_eq(custom_bar.value, 40.0)
	assert_eq(custom_label.text, "Loading: 40%")


## Builds a bare loader with only a ProgressBar child (no Label) and its scene changes
## stubbed. [param prefix] is set before the loader enters the tree.
func _create_loader_without_label(prefix: String) -> Control:
	var loader: Control = partial_double(load(LOADER_SCRIPT_PATH)).new()
	var bar := ProgressBar.new()
	bar.name = "ProgressBar"
	loader.add_child(bar)
	stub(loader, "_change_scene_to_file").to_do_nothing()
	stub(loader, "_change_scene_to_packed").to_do_nothing()
	stub(loader, "_swap_in_scene_manually").to_do_nothing()
	loader.label_prefix = prefix
	add_child_autofree(loader)
	return loader


## Qodo (#1287): with no label_prefix the label is never written, so a screen without a
## Label node starts and runs with no missing-node error.
func test_missing_label_is_fine_without_label_prefix() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_loader_without_label("")
	_loader.set_process(false)

	assert_null(_loader.label, "An unused, absent label must resolve to null.")
	_loader.display_target = 50.0
	_loader._update_presentation_handler(1.0)
	assert_eq(_loader.progress_bar.value, 50.0, "The bar must still move.")
	assert_eq(get_errors().size(), 0, "No missing-node error may be raised.")


## A screen that shows a label_prefix still requires its label: a missing node is an error.
func test_missing_label_is_an_error_with_label_prefix() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_loader_without_label("Loading: ")
	_loader.set_process(false)

	assert_null(_loader.label)
	var errors: Array = get_errors()
	assert_gt(errors.size(), 0, "A required label that is missing must raise an error.")
	for err: Variant in errors:
		err.handled = true


## Only a screen with a label_prefix updates its label.
func test_label_prefix_controls_label_text() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	var loading: Control = _create_stubbed_screen(LOADING_SCREEN_PATH)
	loading.set_process(false)
	await _drain_threaded_load(loading.resolved_next_scene)
	var original_text: String = loading.label.text
	loading.display_target = 50.0
	loading._update_presentation_handler(1.0)
	assert_eq(loading.label.text, original_text, "The loading screen must not change its label.")

	Globals.next_scene = ALT_TARGET_SCENE
	_loader = _create_stubbed_screen(SPLASH_SCREEN_PATH)
	_loader.set_process(false)
	_loader.loader_progress = 0.0
	_loader.display_target = 50.0
	_loader._update_presentation_handler(0.5)  # 50 per second -> 25
	assert_eq(_loader.label.text, "Loading: 25%")


# ==========================================================================
# 5. LOG LINES, WORD FOR WORD
# ==========================================================================


## Loading screen, normal run: the start line, the loaded line and both PW-HOLD-01 ticks lines,
## in that order. Uses a real manual swap into a dummy scene (undone in after_each()).
func test_loading_screen_logs_unchanged_on_success() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_capture_logs()
	_loader = load(LOADING_SCREEN_PATH).instantiate()
	get_tree().root.add_child(_loader)
	_loader.set_process(false)
	# Let the real poll fetch the result, so "Scene loaded successfully." is logged.
	var frames: int = 0
	while not _loader.is_scene_loaded and not _loader.load_failed and frames < MAX_FRAMES:
		await get_tree().process_frame
		_loader._poll_resource_backend()
		frames += 1
	assert_true(_loader.is_scene_loaded, "The loading screen must load its target.")
	_loader.scene = _make_dummy_scene()
	_loader.completion_hold_sec = 0.0  # The text is under test here, not the hold.

	_loader._change_to_next_scene()

	assert_eq(_log.lines_matching(r"\[DEBUG\] Loading started successfully\.$").size(), 1)
	assert_eq(_log.lines_matching(r"\[DEBUG\] Scene loaded successfully\.$").size(), 1)
	var ticks_lines := _log.lines_matching(r"\[DEBUG\] Scene loaded successfully\. \(ticks: \d+\)$")
	var swap_lines := _log.lines_matching(
		r"\[DEBUG\] \[SWAP TIMING\] 1\. \.instantiate\(\) \(ticks: \d+\)$"
	)
	assert_eq(ticks_lines.size(), 1, "The completion ticks line must be logged word for word.")
	assert_eq(swap_lines.size(), 1, "The instantiate ticks line must be logged word for word.")
	assert_lt(
		_index_of(ticks_lines[0]),
		_index_of(swap_lines[0]),
		"The completion line must come before the instantiate line."
	)
	assert_eq(get_tree().current_scene.name, DUMMY_SCENE_NAME, "The manual swap must run.")


## Loading screen failure lines are unchanged.
func test_loading_screen_logs_unchanged_on_failures() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_capture_logs()
	_loader = _create_stubbed_screen(LOADING_SCREEN_PATH, ERR_CANT_OPEN)
	_loader.set_process(false)
	assert_eq(
		_log.lines_matching(r"\[ERROR\] Failed to start loading: %d$" % ERR_CANT_OPEN).size(), 1
	)

	_loader.resolved_next_scene = ""
	_loader._change_to_next_scene()
	# The loading screen's 1.0 s hold comes first.
	var empty_target_pattern := r"\[ERROR\] Empty next_scene - returning to main menu\.$"
	var deadline_msec := Time.get_ticks_msec() + 5000
	while (
		_log.lines_matching(empty_target_pattern).is_empty()
		and Time.get_ticks_msec() < deadline_msec
	):
		await get_tree().process_frame
	assert_eq(_log.lines_matching(empty_target_pattern).size(), 1)
	assert_eq(_log.lines_with("Empty startup scene").size(), 0)


## Splash screen lines are unchanged, and it logs no ticks lines.
func test_splash_screen_logs_unchanged() -> void:
	Globals.next_scene = ALT_TARGET_SCENE
	_capture_logs()
	_loader = _create_stubbed_screen(SPLASH_SCREEN_PATH, ERR_CANT_OPEN)
	_loader.set_process(false)

	var expected_request := (
		"[ERROR] Threaded load request failed for '%s' (error %d). Loading it directly instead."
		% [ALT_TARGET_SCENE, ERR_CANT_OPEN]
	)
	assert_eq(_log.lines_with(expected_request).size(), 1)

	_loader._change_to_next_scene()
	assert_eq(_log.lines_matching(r"\[WARNING\] Fallback: Loading scene directly\.$").size(), 1)

	_loader.transitioning = false
	_loader.resolved_next_scene = ""
	_loader._change_to_next_scene()
	assert_eq(
		_log.lines_matching(r"\[WARNING\] Empty startup scene - returning to main menu\.$").size(),
		1
	)
	assert_eq(_log.lines_with("(ticks:").size(), 0, "The splash screen must not log ticks lines.")


# ==========================================================================
# 6. SLOW WEB LOADS (#1364)
# ==========================================================================


## Builds a bare loader whose load is still running, [param elapsed_sec] seconds after it
## started. Polling is off, so the test decides when the load settles.
func _create_running_loader(is_web: bool, elapsed_sec: float) -> Control:
	Globals.next_scene = ALT_TARGET_SCENE
	var loader: Control = _create_bare_loader(
		func(l: Control) -> void: stub(l, "_is_web").to_return(is_web)
	)
	loader.set_process(false)
	loader.load_start_time = Time.get_ticks_msec() / 1000.0 - elapsed_sec
	return loader


## A slow web load lowers the frame rate, and the end of the load puts the old limit back.
func test_slow_web_load_lowers_frame_rate_until_loaded() -> void:
	Engine.max_fps = 60
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)

	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS, "The cap must stay on.")

	_loader.is_scene_loaded = true
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 60, "The limit from before the cap must come back.")


## A failed load puts the frame rate back too.
func test_slow_web_load_restores_frame_rate_on_failure() -> void:
	Engine.max_fps = 0
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS)

	_loader.load_failed = true
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 0, "0 (no limit) must come back.")


## Removing the screen in the middle of a slow load must not leave the game at 10 FPS.
func test_slow_web_load_restores_frame_rate_when_screen_is_removed() -> void:
	Engine.max_fps = 0
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS)

	remove_child(_loader)
	assert_eq(Engine.max_fps, 0)
	add_child(_loader)  # after_each() and autofree expect it in the tree.
	_loader.set_process(false)


## A web load that is still within SLOW_LOAD_SEC runs at the normal frame rate.
func test_fast_web_load_keeps_frame_rate() -> void:
	Engine.max_fps = 0
	_loader = _create_running_loader(true, 0.0)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 0)


## Other platforms never lower the frame rate, however long the load takes.
func test_slow_load_outside_web_keeps_frame_rate() -> void:
	Engine.max_fps = 0
	_loader = _create_running_loader(false, ThreadedSceneLoader.SLOW_LOAD_SEC + 60.0)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 0)


## A limit that is already below the cap is not raised to it.
func test_slow_web_load_keeps_a_lower_existing_limit() -> void:
	Engine.max_fps = 5
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 5)
	_loader.is_scene_loaded = true
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 5)


## A limit already at the cap belongs to the caller, even if it changes before the load ends.
func test_slow_web_load_does_not_claim_an_equal_existing_limit() -> void:
	Engine.max_fps = ThreadedSceneLoader.SLOW_LOAD_MAX_FPS
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	_loader._update_slow_load_cap()

	Engine.max_fps = 30
	_loader.is_scene_loaded = true
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 30, "Settling must not restore a limit the loader never set.")


## A limit that something else sets during a slow load is newer than the saved one, so it stays.
func test_slow_web_load_keeps_a_limit_set_during_the_cap() -> void:
	Engine.max_fps = 60
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS)

	Engine.max_fps = 30
	_loader.is_scene_loaded = true
	_loader._update_slow_load_cap()
	assert_eq(Engine.max_fps, 30)


## _process() runs the check itself, so a slow load is capped with no other call.
func test_process_applies_slow_load_cap() -> void:
	Engine.max_fps = 0
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	await _drain_threaded_load(_loader.resolved_next_scene)
	stub(_loader, "_poll_resource_backend").to_do_nothing()

	_loader._process(0.016)
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS)
	_loader.load_failed = true
	_loader._process(0.016)
	assert_eq(Engine.max_fps, 0)


## A load that settles during polling restores the frame rate before the same frame's swap.
func test_process_restores_frame_rate_before_swapping_loaded_scene() -> void:
	Engine.max_fps = 60
	_loader = _create_running_loader(true, ThreadedSceneLoader.SLOW_LOAD_SEC + 1.0)
	await _drain_threaded_load(_loader.resolved_next_scene)
	stub(_loader, "_poll_resource_backend").to_do_nothing()
	_loader._process(0.016)
	assert_eq(Engine.max_fps, ThreadedSceneLoader.SLOW_LOAD_MAX_FPS)

	var packed := _make_dummy_scene()
	_loader.loader_progress = 100.0
	stub(_loader, "_poll_resource_backend").to_call(
		func() -> void:
			_loader.scene = packed
			_loader.is_scene_loaded = true
			_loader.display_target = 100.0
	)
	var fps_at_swap: Array[int] = []
	stub(_loader, "_change_scene_to_packed").to_call(
		func(_packed: PackedScene) -> void: fps_at_swap.append(Engine.max_fps)
	)

	_loader._process(0.016)
	assert_eq(fps_at_swap, [60], "The scene should swap once at the original frame limit.")


## Returns the position of [param line] among the captured lines (stripped), or -1.
func _index_of(line: String) -> int:
	for i: int in range(_log.lines.size()):
		if _log.lines[i].strip_edges() == line:
			return i
	return -1
