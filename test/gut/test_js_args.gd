## Copyright (C) 2026 Egor Kostan
## SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
## test_js_args.gd
##
## JSARGS: Unit tests for the JsArgs helper (#1185).
##
## JSARGS-01 to 05: is_array_like for Arrays, scalars and JS-object stand-ins.
## JSARGS-06 to 10: first_value for every argument shape.
## JSARGS-11 to 12: first_number accepts int and float only.
## JSARGS-13 to 14: first_bool accepts bool, int and float only.
## JSARGS-15: the helper has no state and no side effects on its arguments.
## JSARGS-16 to 17: invalid length and absent index zero.

extends "res://addons/gut/test.gd"


## Stands in for the JavaScriptObject the browser passes: a numeric `length` and elements read
## through _get("0"), like a JS array. `length` can be set to anything to test bad shapes.
class FakeJsArray:
	extends RefCounted
	var length: Variant = 0
	var _items: Array = []

	func _init(items: Array = []) -> void:
		_items = items
		length = items.size()

	## Same items, but `length` set to [param value] (null, a string, a negative number...).
	static func with_length(items: Array, value: Variant) -> FakeJsArray:
		var fake: FakeJsArray = FakeJsArray.new(items)
		fake.length = value
		return fake

	func _get(property: StringName) -> Variant:
		var key: String = String(property)
		if key.is_valid_int():
			var index: int = key.to_int()
			if index >= 0 and index < _items.size():
				return _items[index]
		return null


## An object with no `length` at all, like a JS object that isn't an array.
class PlainObject:
	extends RefCounted
	var value: int = 1


# ==========================================
# JSARGS-01 to 05: is_array_like
# ==========================================


func test_jsargs_01_non_empty_array_is_array_like() -> void:
	assert_true(JsArgs.is_array_like([1]))
	assert_true(JsArgs.is_array_like([null]), "an element that is null still counts")


func test_jsargs_02_empty_array_is_not_array_like() -> void:
	assert_false(JsArgs.is_array_like([]))


func test_jsargs_03_scalars_are_not_array_like() -> void:
	assert_false(JsArgs.is_array_like(1), "int")
	assert_false(JsArgs.is_array_like(1.5), "float")
	assert_false(JsArgs.is_array_like("abc"), "string")
	assert_false(JsArgs.is_array_like(true), "bool")
	assert_false(JsArgs.is_array_like(null), "null")
	assert_false(JsArgs.is_array_like({"length": 1}), "Dictionary")


func test_jsargs_04_js_stand_in_with_length_is_array_like() -> void:
	assert_true(JsArgs.is_array_like(FakeJsArray.new([0.5])), "int length")
	assert_true(JsArgs.is_array_like(FakeJsArray.with_length([0.5], 1.0)), "float length")


func test_jsargs_05_js_stand_in_without_valid_length_is_not_array_like() -> void:
	assert_false(JsArgs.is_array_like(FakeJsArray.new([])), "length 0")
	assert_false(JsArgs.is_array_like(FakeJsArray.with_length([0.5], null)), "length null")
	assert_false(JsArgs.is_array_like(FakeJsArray.with_length([0.5], "1")), "length is a string")
	assert_false(JsArgs.is_array_like(FakeJsArray.with_length([0.5], -1)), "negative length")
	assert_false(JsArgs.is_array_like(PlainObject.new()), "no length property")


# ==========================================
# JSARGS-06 to 10: first_value
# ==========================================


func test_jsargs_06_first_value_empty_args() -> void:
	assert_null(JsArgs.first_value([]))


func test_jsargs_07_first_value_from_array() -> void:
	assert_eq(JsArgs.first_value([[0.5]]), 0.5, "float")
	assert_eq(JsArgs.first_value([[2, 3]]), 2, "only the first element")
	assert_eq(JsArgs.first_value([["abc"]]), "abc", "string")
	assert_eq(JsArgs.first_value([[[1, 2]]]), [1, 2], "nested array is returned as is")
	assert_null(JsArgs.first_value([[null]]), "null element")


func test_jsargs_08_first_value_rejects_empty_and_scalar() -> void:
	assert_null(JsArgs.first_value([[]]), "empty array")
	assert_null(JsArgs.first_value([2]), "scalar int (#621)")
	assert_null(JsArgs.first_value(["2"]), "scalar string (#621)")
	assert_null(JsArgs.first_value([null]), "scalar null")


func test_jsargs_09_first_value_from_js_stand_in() -> void:
	assert_eq(JsArgs.first_value([FakeJsArray.new([0.75, 0.1])]), 0.75)


func test_jsargs_10_first_value_rejects_bad_js_stand_in() -> void:
	assert_null(JsArgs.first_value([FakeJsArray.new([])]), "empty JS array")
	assert_null(JsArgs.first_value([FakeJsArray.with_length([0.5], null)]), "no numeric length")
	assert_null(JsArgs.first_value([PlainObject.new()]), "object without length")


# ==========================================
# JSARGS-11 to 12: first_number
# ==========================================


func test_jsargs_11_first_number_accepts_int_and_float() -> void:
	assert_eq(JsArgs.first_number([[1]]), 1, "int stays int")
	assert_eq(typeof(JsArgs.first_number([[1]])), TYPE_INT)
	assert_eq(JsArgs.first_number([[0.25]]), 0.25, "float")
	assert_eq(JsArgs.first_number([FakeJsArray.new([0.4])]), 0.4, "JS stand-in")


func test_jsargs_12_first_number_rejects_other_types() -> void:
	assert_null(JsArgs.first_number([["0.5"]]), "string")
	assert_null(JsArgs.first_number([[true]]), "bool")
	assert_null(JsArgs.first_number([[null]]), "null")
	assert_null(JsArgs.first_number([0.5]), "scalar")
	assert_null(JsArgs.first_number([]), "empty args")


# ==========================================
# JSARGS-13 to 14: first_bool
# ==========================================


func test_jsargs_13_first_bool_converts_bool_int_float() -> void:
	assert_eq(JsArgs.first_bool([[true]]), true)
	assert_eq(JsArgs.first_bool([[false]]), false)
	assert_eq(JsArgs.first_bool([[1]]), true)
	assert_eq(JsArgs.first_bool([[0]]), false)
	assert_eq(JsArgs.first_bool([[0.0]]), false)
	assert_eq(JsArgs.first_bool([[0.5]]), true)
	assert_eq(JsArgs.first_bool([FakeJsArray.new([true])]), true, "JS stand-in")


func test_jsargs_14_first_bool_rejects_other_types() -> void:
	assert_null(JsArgs.first_bool([["true"]]), "string")
	assert_null(JsArgs.first_bool([[null]]), "null")
	assert_null(JsArgs.first_bool([true]), "scalar")
	assert_null(JsArgs.first_bool([[]]), "empty array")


# ==========================================
# JSARGS-15: no side effects
# ==========================================


func test_jsargs_15_arguments_are_not_modified() -> void:
	var inner: Array = [0.5, 1]
	var args: Array = [inner]
	JsArgs.first_value(args)
	JsArgs.first_number(args)
	JsArgs.first_bool(args)
	JsArgs.is_array_like(inner)
	assert_eq(args, [[0.5, 1]])
	assert_eq(inner, [0.5, 1])


func test_jsargs_16_rejects_invalid_length_even_when_index_zero_exists() -> void:
	for invalid_length: Variant in [true, 0.0, -0.5]:
		var payload: FakeJsArray = FakeJsArray.with_length([0.5], invalid_length)
		assert_false(JsArgs.is_array_like(payload), "invalid length: %s" % invalid_length)
		assert_null(JsArgs.first_value([payload]), "index 0 must not override invalid length")


func test_jsargs_17_missing_index_zero_does_not_fall_back() -> void:
	var payload: FakeJsArray = FakeJsArray.with_length([], 1)
	var args: Array = [payload, [0.5]]
	assert_true(JsArgs.is_array_like(payload), "positive length still describes an array")
	assert_null(JsArgs.first_number(args), "a later argument cannot supply the missing number")
	assert_null(JsArgs.first_bool(args), "a missing value is distinct from false")
