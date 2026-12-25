# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_schema.py
"""Docs generator tests: response schema, models, missing parameters (#1055)."""

import pytest
from pydantic import ValidationError

from tests.ci.docs_bot_helpers import (
    FOCUS_PARAMS,
    good_member,
    make_decl,
    param_entries,
    walk,
)


# -----------------------------------------------------------------------------
# 1. Schema shape
# -----------------------------------------------------------------------------
def test_parameters_schema_is_array_of_name_description_objects(docs):
    """Gemini must receive a list of {name, description} objects, not a map."""
    schema = docs.FileDocumentationResponse.model_json_schema()
    defs = schema["$defs"]
    params = defs["MemberDoc"]["properties"]["parameters"]
    assert params["type"] == "array", params
    item_def = defs[params["items"]["$ref"].split("/")[-1]]
    assert set(item_def["required"]) == {"name", "description"}


def test_gemini_schema_keeps_parameter_item_shape(docs):
    """The schema google-genai actually sends still describes each parameter entry.

    google-genai 0.8.0 drops 'items' from a nullable (Optional) array, so this
    checks the converted schema, not just the pydantic one (#1055).
    """
    from google.genai import Client, _transformers

    api_client = Client(api_key="test-key")._api_client
    schema = _transformers.t_schema(api_client, docs.FileDocumentationResponse)
    dumped = schema.model_dump(exclude_none=True)
    params = dumped["properties"]["members"]["items"]["properties"]["parameters"]
    assert params["type"] == "ARRAY", params
    assert set(params["items"]["properties"]) == {"name", "description"}
    assert set(params["items"]["required"]) == {"name", "description"}


def test_gemini_schema_requires_parameters(docs):
    """Gemini sees 'parameters' as required, so it cannot silently skip the field.

    google-genai builds the schema from pydantic, where a field with a default is
    optional; Gemini then often leaves it out (Sourcery review, #1057).
    """
    from google.genai import Client, _transformers

    api_client = Client(api_key="test-key")._api_client
    schema = _transformers.t_schema(api_client, docs.FileDocumentationResponse)
    member = schema.model_dump(exclude_none=True)["properties"]["members"]["items"]
    assert "parameters" in member["required"], member["required"]


def test_response_schema_has_no_free_form_maps(docs):
    """A Dict field reaches Gemini as an object without properties (#1055)."""
    schema = docs.FileDocumentationResponse.model_json_schema()
    for node in walk(schema):
        assert not isinstance(node.get("additionalProperties"), dict), node
        if node.get("type") == "object":
            assert node.get("properties"), node


# -----------------------------------------------------------------------------
# 2. ParamDoc validation
# -----------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["candidate", "_", "_control2", "Control2"])
def test_param_doc_accepts_valid_entry(docs, name):
    """A valid entry passes and its description is stripped."""
    entry = docs.ParamDoc(
        name=name, description="  Control that should receive focus.  "
    )
    assert entry.name == name
    assert entry.description == "Control that should receive focus."


@pytest.mark.parametrize("name", ["1abc", "a-b", "", "a.b", " candidate", "café"])
def test_param_doc_rejects_invalid_identifier(docs, name):
    """Parameter names must be GDScript identifiers."""
    with pytest.raises(ValidationError):
        docs.ParamDoc(name=name, description="Control that should receive focus.")


@pytest.mark.parametrize(
    "description",
    [
        "",
        "   ",
        "First line.\nSecond line.",
        "First line.\rSecond line.",
        "First line.\r\nSecond line.",
        "Uses ```code``` fences.",
        "@param candidate the control",
        "[b]Unclosed bold",
        "[codeblock]x[/codeblock]",
    ],
    ids=[
        "empty",
        "blank",
        "multi-line",
        "carriage-return",
        "crlf",
        "fence",
        "doxygen",
        "unclosed-b",
        "codeblock",
    ],
)
def test_param_doc_rejects_invalid_description(docs, description):
    """Descriptions follow the same contract as the rest of the docstring."""
    with pytest.raises(ValidationError):
        docs.ParamDoc(name="candidate", description=description)


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"name": "candidate"}, "description"),
        ({"description": "Receives focus."}, "name"),
        ({"name": None, "description": "Receives focus."}, "name"),
        ({"name": 42, "description": "Receives focus."}, "name"),
        ({"name": "candidate", "description": None}, "description"),
        ({"name": "candidate", "description": 42}, "description"),
    ],
    ids=[
        "missing-description",
        "missing-name",
        "null-name",
        "numeric-name",
        "null-description",
        "numeric-description",
    ],
)
def test_param_doc_requires_string_name_and_description(docs, payload, field):
    """Incomplete or wrongly typed entries identify the offending field."""
    with pytest.raises(ValidationError) as exc:
        docs.ParamDoc.model_validate(payload)
    assert field in {error["loc"][0] for error in exc.value.errors()}


def test_param_doc_preserves_valid_bbcode(docs):
    """Useful inline formatting survives parameter validation unchanged."""
    description = "Accepts [code]keyboard[/code] or [b]gamepad[/b] controls."
    entry = docs.ParamDoc(name="context", description=f"  {description}  ")
    assert entry.description == description


# -----------------------------------------------------------------------------
# 3. MemberDoc
# -----------------------------------------------------------------------------
def test_member_doc_rejects_duplicate_parameters(docs):
    """Each parameter may appear only once."""
    with pytest.raises(ValidationError):
        docs.MemberDoc.model_validate(
            good_member(parameters=param_entries(["candidate", "candidate"]))
        )


def test_member_doc_param_map(docs):
    """param_map maps names to descriptions and is empty without parameters."""
    doc = docs.MemberDoc.model_validate(good_member())
    assert doc.param_map == {n: f"Meaningful description of {n}." for n in FOCUS_PARAMS}
    assert docs.MemberDoc.model_validate(good_member(parameters=[])).param_map == {}


def test_member_doc_treats_null_parameters_as_empty(docs):
    """An explicit null 'parameters' from the model becomes an empty list."""
    doc = docs.MemberDoc.model_validate(good_member(parameters=None))
    assert doc.parameters == []


def test_member_doc_rejects_missing_parameters_key(docs):
    """Leaving 'parameters' out fails validation, so the retry loop reports it."""
    without_key = good_member()
    del without_key["parameters"]
    with pytest.raises(ValidationError, match="parameters"):
        docs.MemberDoc.model_validate(without_key)


@pytest.mark.parametrize(
    "parameters",
    [{}, {"candidate": "Receives focus."}, "candidate", [None]],
    ids=["empty-map", "legacy-map", "string", "null-entry"],
)
def test_member_doc_rejects_invalid_parameter_shapes(docs, parameters):
    """Only a list of structured entries can replace the old dictionary schema."""
    with pytest.raises(ValidationError) as exc:
        docs.MemberDoc.model_validate(good_member(parameters=parameters))
    assert all(error["loc"][0] == "parameters" for error in exc.value.errors())


def test_member_doc_keeps_case_distinct_parameter_names(docs):
    """Uniqueness uses exact identifiers, since GDScript is case-sensitive."""
    member = docs.MemberDoc.model_validate(
        good_member(parameters=param_entries(["control", "Control"]))
    )
    assert member.param_map == {
        "control": "Meaningful description of control.",
        "Control": "Meaningful description of Control.",
    }


# -----------------------------------------------------------------------------
# 4. find_incomplete_parameters
# -----------------------------------------------------------------------------
def test_find_incomplete_flags_missing_parameter(docs):
    """A required parameter absent from the response is reported."""
    doc = docs.MemberDoc.model_validate(
        good_member(parameters=param_entries(FOCUS_PARAMS[:2]))
    )
    result = docs.find_incomplete_parameters(
        [doc], {"ensure_initial_focus": make_decl(docs)}
    )
    assert result == ["ensure_initial_focus.context"]


@pytest.mark.parametrize("placeholder", ["The context parameter.", "the context"])
def test_find_incomplete_flags_placeholders(docs, placeholder):
    """Filler descriptions are reported."""
    entries = param_entries(FOCUS_PARAMS[:2]) + [
        {"name": "context", "description": placeholder}
    ]
    doc = docs.MemberDoc.model_validate(good_member(parameters=entries))
    result = docs.find_incomplete_parameters(
        [doc], {"ensure_initial_focus": make_decl(docs)}
    )
    assert result == ["ensure_initial_focus.context"]


def test_find_incomplete_passes_complete_set(docs):
    """Nothing is reported when every parameter is described."""
    doc = docs.MemberDoc.model_validate(good_member())
    assert (
        docs.find_incomplete_parameters(
            [doc], {"ensure_initial_focus": make_decl(docs)}
        )
        == []
    )


def test_find_incomplete_skips_non_parameterized_kinds(docs):
    """Constants, exports and enums are never checked for parameters."""
    doc = docs.MemberDoc.model_validate(good_member(name="MAX_SPEED", parameters=None))
    target = make_decl(
        docs, name="MAX_SPEED", kind="constant", params=["x"], return_type=None
    )
    assert docs.find_incomplete_parameters([doc], {"MAX_SPEED": target}) == []


def test_find_unexpected_flags_undeclared_parameter(docs):
    """A parameter the signature does not declare is reported."""
    doc = docs.MemberDoc.model_validate(
        good_member(parameters=param_entries(FOCUS_PARAMS + ["bogus"]))
    )
    result = docs.find_unexpected_parameters(
        [doc], {"ensure_initial_focus": make_decl(docs)}
    )
    assert result == ["ensure_initial_focus.bogus"]


@pytest.mark.parametrize("kind", ["constant", "export", "enum"])
def test_find_unexpected_flags_any_parameter_on_non_parameterized_kind(docs, kind):
    """Constants, exports and enums take no parameters at all."""
    doc = docs.MemberDoc.model_validate(
        good_member(name="MAX_SPEED", parameters=param_entries(["x"]))
    )
    target = make_decl(docs, name="MAX_SPEED", kind=kind, params=[], return_type=None)
    assert docs.find_unexpected_parameters([doc], {"MAX_SPEED": target}) == [
        "MAX_SPEED.x"
    ]


def test_find_response_problems_reports_missing_member(docs):
    """A requested member absent from the response is reported."""
    other = docs.MemberDoc.model_validate(good_member(name="other", parameters=[]))
    problems = docs.find_response_problems(
        [other], {"ensure_initial_focus"}, {"ensure_initial_focus": make_decl(docs)}
    )
    assert len(problems) == 1
    assert "ensure_initial_focus" in problems[0]


def test_find_response_problems_passes_good_response(docs):
    """A complete, correct response has no problems."""
    doc = docs.MemberDoc.model_validate(good_member())
    assert (
        docs.find_response_problems(
            [doc], {"ensure_initial_focus"}, {"ensure_initial_focus": make_decl(docs)}
        )
        == []
    )


def test_find_response_problems_collects_all_requested_member_errors(docs):
    """One retry can report missing members, filler, omissions and extra parameters."""
    member = docs.MemberDoc.model_validate(
        good_member(
            parameters=[
                {"name": "candidate", "description": "  THE CANDIDATE PARAMETER...  "},
                {"name": "bogus", "description": "Selects a control."},
            ]
        )
    )
    targets = {"ensure_initial_focus": make_decl(docs)}
    problems = docs.find_response_problems(
        [member], {"z_missing", "ensure_initial_focus", "a_missing"}, targets
    )

    assert len(problems) == 3
    assert "['a_missing', 'z_missing']" in problems[0]
    assert "Missing or placeholder parameter descriptions" in problems[1]
    for name in FOCUS_PARAMS:
        assert f"ensure_initial_focus.{name}" in problems[1]
    assert "Parameters not declared in the signature" in problems[2]
    assert "ensure_initial_focus.bogus" in problems[2]


def test_parameter_checks_ignore_unrequested_members(docs):
    """Extra members cannot force retries, even when their parameters are wrong."""
    requested = docs.MemberDoc.model_validate(good_member())
    extra = docs.MemberDoc.model_validate(
        good_member(name="other", parameters=param_entries(["bogus"]))
    )
    unknown = docs.MemberDoc.model_validate(good_member(name="unknown"))
    targets = {
        "ensure_initial_focus": make_decl(docs),
        "other": make_decl(docs, name="other"),
    }

    assert docs.find_incomplete_parameters([unknown], targets) == []
    assert docs.find_unexpected_parameters([unknown], targets) == []
    assert (
        docs.find_response_problems(
            [requested, extra, unknown], {"ensure_initial_focus"}, targets
        )
        == []
    )


def test_signal_parameters_are_checked_in_both_directions(docs):
    """Signals need every declared argument and cannot invent new ones."""
    member = docs.MemberDoc.model_validate(
        good_member(name="value_changed", parameters=param_entries(["old", "bogus"]))
    )
    target = make_decl(docs, name="value_changed", kind="signal", params=["old", "new"])
    targets = {"value_changed": target}
    assert docs.find_incomplete_parameters([member], targets) == ["value_changed.new"]
    assert docs.find_unexpected_parameters([member], targets) == ["value_changed.bogus"]
