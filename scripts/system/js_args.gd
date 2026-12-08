## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## js_args.gd
##
## Shared shape checks for the arguments that JavaScriptBridge callbacks receive (#1185).
##
## The page calls a callback as [code]window.changeLogLevel([2])[/code], so Godot receives
## [code]args = [<JS array>][/code] and the value is the first element of [code]args[0][/code].
## In the browser [code]args[0][/code] is a [JavaScriptObject]; in unit tests it is a plain
## [Array], or a stand-in object with a [code]length[/code] property and a [code]_get()[/code]
## that answers "0".
##
## Callers keep their own extra accepted shapes (scalars, strings), log messages, log levels and
## range checks. These helpers only answer "is there a first element, and what is it".
class_name JsArgs
extends RefCounted


## Returns true when [param value] is a non-empty [Array], or a JS array: an object whose
## [code]length[/code] is a number above 0.
## :param value: Usually [code]args[0][/code] of a JS callback.
## :type value: Variant
## :rtype: bool
static func is_array_like(value: Variant) -> bool:
	if value is Array:
		return not value.is_empty()
	if value is Object:
		var length: Variant = _js_length(value)
		return (typeof(length) == TYPE_INT or typeof(length) == TYPE_FLOAT) and length > 0
	return false


## Returns the first element of [code]args[0][/code] when [code]args[0][/code] is a non-empty
## Array or JS array (see [method is_array_like]); otherwise [code]null[/code].
## A first element that is itself [code]null[/code] also returns [code]null[/code]; use
## [method is_array_like] to tell the two apart.
## :param args: The arguments the JS callback received.
## :type args: Array
## :rtype: Variant
static func first_value(args: Array) -> Variant:
	if args.is_empty() or not is_array_like(args[0]):
		return null
	var first: Variant = args[0]
	if first is Array or first is JavaScriptObject:
		return first[0]
	# Test stand-in: GDScript objects can't take an int subscript, so ask _get() for "0".
	return first.get("0")


## Returns [method first_value] when it is an int or a float; otherwise [code]null[/code].
## :param args: The arguments the JS callback received.
## :type args: Array
## :rtype: Variant
static func first_number(args: Array) -> Variant:
	var value: Variant = first_value(args)
	if typeof(value) == TYPE_INT or typeof(value) == TYPE_FLOAT:
		return value
	return null


## Returns [method first_value] converted to bool when it is a bool, int or float; otherwise
## [code]null[/code].
## :param args: The arguments the JS callback received.
## :type args: Array
## :rtype: Variant
static func first_bool(args: Array) -> Variant:
	var value: Variant = first_value(args)
	if typeof(value) == TYPE_BOOL or typeof(value) == TYPE_INT or typeof(value) == TYPE_FLOAT:
		return bool(value)
	return null


## Reads [code]length[/code] from a JS object or a test stand-in. Returns [code]null[/code]
## for an object without one.
## :param obj: The object to read.
## :type obj: Variant
## :rtype: Variant
static func _js_length(obj: Variant) -> Variant:
	if obj is JavaScriptObject:
		# Dot notation reads the JS property; .get() would call a JS method instead.
		return obj.length
	if "length" in obj:
		return obj.get("length")
	return null
