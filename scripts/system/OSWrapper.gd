## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## OSWrapper.gd
## Wrapper for OS singleton methods to enable mocking in unit tests.
##
## Provides instance methods mirroring OS static methods.
##
## Use this instead of direct OS calls for testability.

class_name OSWrapper

extends RefCounted


## Checks if the current platform has a specific feature.
##
## Mirrors OS.has_feature.
##
## [param feature]: The feature name to check (e.g., "web").
## Returns true if the platform has the feature, false otherwise.
func has_feature(feature: String) -> bool:
	return OS.has_feature(feature)


## Checks if files written to user:// survive a page reload.
##
## Mirrors OS.is_userfs_persistent.
##
## Returns false on web when the browser blocks storage, true otherwise.
func is_userfs_persistent() -> bool:
	return OS.is_userfs_persistent()
