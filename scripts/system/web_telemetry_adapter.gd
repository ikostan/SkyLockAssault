## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## web_telemetry_adapter.gd
## Dedicated telemetry adapter for WebGL E2E testing synchronization.
## Acts as a strict observer of FuelResource to push DOM updates to window.currentFuel.
## Exists only in web test builds (web + "ci", see _is_test_build()): the player build
## (`Web`) and `Web_benchmark` free it on _ready() and make no eval() (#1192).

class_name WebTelemetryAdapter
extends Node

var os_wrapper: OSWrapper = OSWrapper.new()
var js_bridge_wrapper: JavaScriptBridgeWrapper = JavaScriptBridgeWrapper.new()

var _fuel_resource: FuelResource = null
var _last_fuel_value: float = -1.0


func _ready() -> void:
	# Self-destruct immediately unless this is a web test build (web + "ci").
	# This ensures zero overhead on native builds, the player web build and the benchmark.
	if not _is_test_build():
		queue_free()
		return


## Safely binds the adapter to a specific FuelResource instance.
##
## Clears any existing connections to prevent memory leaks and connects to the fuel_changed
## signal. Does nothing outside a web test build: callers don't need their own check.
##
## [param resource]: The FuelResource instance to bind to the adapter.
func setup(resource: FuelResource) -> void:
	# Clear any existing connections first to prevent memory leaks
	teardown()

	# Outside a web test build, _ready() has queued this node for deletion, but it stays valid
	# until the end of the frame. Without this guard, a setup() call in that window would still
	# connect and publish once to the browser bridge.
	if not _is_test_build():
		return

	if not is_instance_valid(resource):
		return

	_fuel_resource = resource
	if not _fuel_resource.fuel_changed.is_connected(_on_fuel_changed):
		_fuel_resource.fuel_changed.connect(_on_fuel_changed)

		# Prime the DOM with the current value immediately upon connection
		_on_fuel_changed(_fuel_resource.current_fuel)


## Safely unbinds the adapter from the currently observed FuelResource.
func teardown() -> void:
	if (
		is_instance_valid(_fuel_resource)
		and _fuel_resource.fuel_changed.is_connected(_on_fuel_changed)
	):
		_fuel_resource.fuel_changed.disconnect(_on_fuel_changed)
	_fuel_resource = null
	_last_fuel_value = -1.0  # Reset cache


func _exit_tree() -> void:
	teardown()


## Signal listener for FuelResource updates.
## Pushes the effective value to the browser's DOM for Playwright assertions.
func _on_fuel_changed(new_value: float) -> void:
	# Guard: Unchanged fuel values do not produce redundant browser telemetry updates.
	if new_value == _last_fuel_value:
		return

	_last_fuel_value = new_value
	js_bridge_wrapper.eval("window.currentFuel = " + JSON.stringify(new_value))


## True only in a web test build: both the "web" and "ci" features (`Web_test`,
## `Web_thread_off`). `window.currentFuel` exists only for Playwright (#1192).
## :rtype: bool
func _is_test_build() -> bool:
	return os_wrapper.has_feature("web") and os_wrapper.has_feature("ci")
