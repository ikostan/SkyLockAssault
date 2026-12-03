## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## Loading Screen Script: loading_screen.gd
##
## Loads [member Globals.next_scene] in the background behind a smooth progress bar, then holds
## at 100% for 1 s and swaps the scene in by hand. Reached through
## [method Globals.load_scene_with_loading].
## All loader logic lives in [ThreadedSceneLoader] (#1183); this script only sets its values.

extends ThreadedSceneLoader


func _init() -> void:
	min_load_time = 0.3 if OS.has_feature("web") else 0.2
	presentation_speed = 120.0
	completion_hold_sec = 1.0
	use_manual_swap = true
	log_swap_timing = true  # PW-HOLD-01 reads these lines.
	check_path_exists = true
	use_sub_threads = true
	progress_bar_path = ^"Panel/Container/ProgressBar"
	label_path = ^"Panel/Container/Label"
