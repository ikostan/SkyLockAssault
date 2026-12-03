## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## Splash Screen Script: splash_screen.gd
##
## Loads the startup scene in the background while showing a smooth progress bar. The target is
## [member Globals.next_scene], or [constant ThreadedSceneLoader.DEFAULT_STARTUP_SCENE] when that
## is empty, as it is at boot (#1167). The screen stays up for at least 1 s and changes to the
## loaded scene with [method SceneTree.change_scene_to_packed], with no hold.
## All loader logic lives in [ThreadedSceneLoader] (#1183); this script only sets its values.

extends ThreadedSceneLoader


func _init() -> void:
	min_load_time = 1.0
	presentation_speed = 50.0
	empty_path_uses_fallback = true
	label_prefix = "Loading: "
	request_failed_message = (
		"Threaded load request failed for '{path}' (error {error})."
		+ " Loading it directly instead."
	)
	empty_target_message = "Empty startup scene - returning to main menu."
	empty_target_log_level = Globals.LogLevel.WARNING
