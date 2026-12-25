# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs.py
"""Regression tests for the GDScript docs generator schema and retry loop (#1055)."""

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml
from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT_ROOT / ".github/scripts/update_gdscript_docs.py"
REQUIREMENTS = PROJECT_ROOT / ".github/scripts/requirements-docs.txt"
FOCUS_PARAMS = ["candidate", "allowed_controls", "context"]
REJECTED_MARKER = "YOUR PREVIOUS RESPONSE WAS REJECTED"


# -----------------------------------------------------------------------------
# Fixtures & helpers
# -----------------------------------------------------------------------------
@pytest.fixture(scope="module")
def docs():
    """Load update_gdscript_docs.py as a module (.github is not a package)."""
    spec = importlib.util.spec_from_file_location("update_gdscript_docs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sleeps(monkeypatch):
    """Record time.sleep calls instead of waiting."""
    calls = []
    monkeypatch.setattr("time.sleep", calls.append)
    return calls


def make_decl(
    docs, name="ensure_initial_focus", kind="function", params=None, return_type="void"
):
    """Build a MemberDeclaration without parsing GDScript."""
    return docs.MemberDeclaration(
        name=name,
        kind=kind,
        decl_line=1,
        insert_line=1,
        params=list(FOCUS_PARAMS if params is None else params),
        context_snippet="",
        return_type=return_type,
    )


def param_entries(names=None):
    """Parameter list in the shape Gemini returns (defaults to FOCUS_PARAMS)."""
    names = FOCUS_PARAMS if names is None else names
    return [
        {"name": n, "description": f"Meaningful description of {n}."} for n in names
    ]


def good_member(**overrides):
    """A valid MemberDoc payload for ensure_initial_focus."""
    data = {
        "name": "ensure_initial_focus",
        "summary": "Moves keyboard focus to the first usable control.",
        "description": None,
        "parameters": param_entries(),
        "returns": None,
    }
    data.update(overrides)
    return data


def gemini_reply(*members):
    """Fake generate_content response."""
    return SimpleNamespace(text=json.dumps({"members": list(members)}))


def fake_client(*outcomes):
    """Client whose generate_content returns (or raises) each outcome in turn."""
    client = MagicMock()
    client.models.generate_content.side_effect = list(outcomes)
    return client


def sent_prompts(client):
    """Prompts passed to generate_content, in call order."""
    return [c.kwargs["contents"] for c in client.models.generate_content.call_args_list]


def walk(node):
    """Yield every dict nested in a JSON schema."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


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


# Old docstring of Settings.rebind() from PR #1285: valid references plus two
# contract breaks ([InputMap] and a second [param unbind_from]).
REBIND_DOC_LINES = [
    "## Binds an event to an action, replacing the action's binding for the same device.\n",
    "##\n",
    "## Removes the input from each action in [param unbind_from] first. Does not save;\n",
    "## caller saves with [method save_input_mappings]. Emits [signal bindings_changed].\n",
    "##\n",
    '## [param action]: Action to bind, e.g. "fire". Must exist in [InputMap].\n',
    "## [param unbind_from]: Actions that lose this exact input first.\n",
]
REBIND_SOURCE = (
    "signal bindings_changed\n"
    "func save_input_mappings() -> void:\n"
    "\tpass\n"
    "func rebind(action: String, unbind_from: Array[String] = []) -> void:\n"
    "\tbindings_changed.emit()\n"
)


def rebind_decl(docs):
    """rebind() as the generator sees it: the old #1285 docstring, two parameters."""
    decl = make_decl(docs, name="rebind", params=["action", "unbind_from"])
    decl.existing_doc_lines = list(REBIND_DOC_LINES)
    return decl


def rebind_member(docs, description):
    """A valid regenerated rebind() docstring with the given description."""
    return docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description=description,
            parameters=param_entries(["action", "unbind_from"]),
        )
    )


def test_find_dropped_references_flags_plain_text_rewrite(docs):
    """PR #1285: references rewritten as plain words are reported."""
    member = rebind_member(
        docs, "Caller saves with save_input_mappings. Emits bindings_changed."
    )
    dropped = docs.find_dropped_references(
        [member], {"rebind": rebind_decl(docs)}, REBIND_SOURCE
    )
    assert dropped == [
        "rebind: [method save_input_mappings]",
        "rebind: [signal bindings_changed]",
    ]


def test_find_dropped_references_passes_kept_references(docs):
    """Kept references pass; dropping [param] and the class bracket is allowed."""
    member = rebind_member(
        docs,
        "Removes the input from each action in [code]unbind_from[/code] first. "
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_allows_dropping_stale_targets(docs):
    """A reference whose target is gone from the code may be dropped (rule 10)."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace("func save_input_mappings", "func save_all")
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_ignores_names_only_in_comments(docs):
    """A name that survives only in comments counts as gone from the code."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        "# save_input_mappings was removed\n## See save_input_mappings.\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_ignores_names_only_in_inline_comments(docs):
    """A name left only in an inline comment after code counts as gone too."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        "func save_all() -> void:\n\tpass  # was save_input_mappings\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_allows_dropping_names_only_in_strings(docs):
    """Qodo (#1287): a name left only in a string is not a live target, so a
    reference to it may be dropped (rewritten: strings used to count as code).
    """
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        'func save_all() -> void:\n\tcall("save_input_mappings")\n',
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_dropped_references_keeps_declared_targets_used_via_strings(docs):
    """A target still declared in the file stays live, even if code reaches it only
    through a string such as connect("bindings_changed", ...).
    """
    member = rebind_member(docs, "Caller saves with [method save_input_mappings].")
    source = REBIND_SOURCE.replace(
        "\tbindings_changed.emit()\n", '\temit_signal("bindings_changed")\n'
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == [
        "rebind: [signal bindings_changed]"
    ]


def test_find_dropped_references_ignores_other_objects_members(docs):
    """Qodo (#1287): other.name is another object's member, not this file's target."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        "func save_all() -> void:\n\tstore.save_input_mappings()\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


@pytest.mark.parametrize("prefix", ["self.", "super.", "self . "])
def test_find_dropped_references_counts_self_and_super_access(docs, prefix):
    """self.name and super.name are this file's (or its base class's) members."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        f"func save_all() -> void:\n\t{prefix}save_input_mappings()\n",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == [
        "rebind: [method save_input_mappings]"
    ]


# 91 characters: with "]" the word is 92, which fits a top-level doc line ("## " is 3 of
# the 95 columns) but not one in an inner class ("\t## " is 4), where textwrap splits it.
LONG_TARGET = "refresh_" + "x" * 83
LONG_REF_SOURCE = (
    "extends Node\n"
    "class Inner:\n"
    "\tfunc step() -> void:\n"
    f"\t\t{LONG_TARGET}()\n"
    f"\tfunc {LONG_TARGET}() -> void:\n"
    "\t\tpass\n"
)


def long_ref_decl(docs):
    """Inner.step(), indented one tab, whose old docstring links LONG_TARGET."""
    decl = make_decl(docs, name="step", params=[])
    decl.insert_line = 3
    decl.existing_doc_lines = [f"\t## Calls [method {LONG_TARGET}] first.\n"]
    return decl


def test_declaration_indent_is_the_declaration_lines_indentation(docs):
    """The docstring gets the indentation of its declaration line, none at the top."""
    lines = LONG_REF_SOURCE.splitlines(keepends=True)
    inner_decl = long_ref_decl(docs)
    top_decl = make_decl(docs, name="step", params=[])
    assert docs.declaration_indent(lines, inner_decl) == "\t"
    assert docs.declaration_indent(lines, top_decl) == ""


def test_find_dropped_references_wraps_with_the_declaration_indent(docs):
    """Qodo (#1287): the check wraps the docstring as it will be written. In an inner
    class the indentation splits LONG_TARGET's reference, so the written docstring
    loses it; the check must report that instead of passing an unindented copy.
    """
    member = docs.MemberDoc.model_validate(
        good_member(
            name="step", summary=f"Calls [method {LONG_TARGET}] first.", parameters=[]
        )
    )
    decl = long_ref_decl(docs)
    written = docs.format_doc_lines(member, decl, "\t")
    assert f"[method {LONG_TARGET}]" not in docs.normalize_doc_payload(written)
    targets = {"step": decl}
    assert docs.find_dropped_references([member], targets, LONG_REF_SOURCE) == [
        f"step: [method {LONG_TARGET}]"
    ]
    assert docs.find_dropped_references([member], targets) == []


# Old docstring of GameSettingsResource.max_speed: a reference into another class.
MAX_SPEED_DOC_LINES = [
    "## Top speed, copied with [member min_speed] through "
    "[method SpeedResource.set_speed_limits].\n",
]
MAX_SPEED_SOURCE = (
    "class_name GameSettingsResource\n"
    "extends Resource\n"
    "@export var min_speed: float = 0.0\n"
    "@export var max_speed: float = 1.0\n"
)


def max_speed_member(docs, summary):
    """A valid regenerated max_speed docstring with the given summary."""
    return docs.MemberDoc.model_validate(
        good_member(name="max_speed", summary=summary, parameters=[])
    )


def max_speed_decl(docs, doc_lines=None):
    """max_speed as an export, with MAX_SPEED_DOC_LINES as its old docstring."""
    decl = make_decl(docs, name="max_speed", params=[])
    decl.kind = "export"
    decl.existing_doc_lines = list(doc_lines or MAX_SPEED_DOC_LINES)
    return decl


def test_find_dropped_references_keeps_references_into_other_classes(docs):
    """Qodo (#1287): [method SpeedResource.set_speed_limits] can't be checked from
    this file, so dropping it is reported even though the name isn't in the code.
    """
    member = max_speed_member(docs, "Top speed, copied with [member min_speed].")
    targets = {"max_speed": max_speed_decl(docs)}
    assert docs.find_dropped_references([member], targets, MAX_SPEED_SOURCE) == [
        "max_speed: [method SpeedResource.set_speed_limits]"
    ]


def test_find_dropped_references_passes_kept_references_into_other_classes(docs):
    """Keeping the external reference passes."""
    member = max_speed_member(
        docs,
        "Top speed, copied with [member min_speed] through "
        "[method SpeedResource.set_speed_limits].",
    )
    targets = {"max_speed": max_speed_decl(docs)}
    assert docs.find_dropped_references([member], targets, MAX_SPEED_SOURCE) == []


@pytest.mark.parametrize(
    "ref, source_extra, stale",
    [
        # Qualified with the file's own class_name: checked against this file.
        ("[member GameSettingsResource.min_speed]", "", False),
        ("[member GameSettingsResource.old_speed]", "", True),
        # Qualified with a local enum: its values are this file's names.
        ("[constant Mode.FAST]", "enum Mode { SLOW, FAST }\n", False),
        ("[constant Mode.TURBO]", "enum Mode { SLOW, FAST }\n", True),
        # Qualified with a local inner class.
        (
            "[method Limits.clamp_speed]",
            "class Limits:\n\tfunc clamp_speed():\n\t\tpass\n",
            False,
        ),
        (
            "[method Limits.gone]",
            "class Limits:\n\tfunc clamp_speed():\n\t\tpass\n",
            True,
        ),
        # The same names behind another class's qualifier are never stale here.
        ("[member OtherResource.old_speed]", "", False),
        ("[constant OtherEnum.TURBO]", "enum Mode { SLOW, FAST }\n", False),
    ],
)
def test_find_dropped_references_resolves_local_qualifiers(
    docs, ref, source_extra, stale
):
    """A qualifier naming this file's class_name, enum or inner class points into the
    file: the reference may be dropped once its name is gone, like an unqualified
    one. Any other qualifier keeps the reference.
    """
    member = max_speed_member(docs, "Top speed.")
    targets = {"max_speed": max_speed_decl(docs, [f"## Top speed, see {ref}.\n"])}
    dropped = docs.find_dropped_references(
        [member], targets, MAX_SPEED_SOURCE + source_extra
    )
    assert dropped == ([] if stale else [f"max_speed: {ref}"])


def test_find_dropped_references_keeps_external_references_without_source(docs):
    """Without the file source every reference, external ones included, must survive."""
    member = max_speed_member(docs, "Top speed.")
    targets = {"max_speed": max_speed_decl(docs)}
    assert docs.find_dropped_references([member], targets) == [
        "max_speed: [member min_speed]",
        "max_speed: [method SpeedResource.set_speed_limits]",
    ]


@pytest.mark.parametrize(
    "source, expected",
    [
        ('call("save")  # note\n', {"call"}),
        ("var c = '#fff' + name\n", {"var", "c", "name"}),
        ('var t = """a\nhidden\n"""\n', {"var", "t"}),
        ('var s = "a \\" hidden"\n', {"var", "s"}),
        ("other.hidden()\nself.mine()\nsuper.base()\n", {"other", "mine", "base"}),
        ("var f = 1.5e3\n", {"var", "f"}),
        ('emit_signal(&"changed")\n', {"emit_signal"}),
    ],
    ids=[
        "string-and-comment",
        "single-quoted-string",
        "triple-quoted-string",
        "escaped-quote",
        "member-access",
        "float-exponent",
        "stringname",
    ],
)
def test_code_names_in(docs, source, expected):
    """Only names this file's code uses: no comments, strings or other.member."""
    assert docs.code_names_in(source) == expected


@pytest.mark.parametrize("tag", ["code", "CODE", "Code"])
def test_find_dropped_references_ignores_examples_in_code_spans(docs, tag):
    """Sourcery (#1287): a tag inside [code]...[/code] is a literal example, not a
    link, so changing or removing the example is not a dropped reference.
    """
    decl = rebind_decl(docs)
    decl.existing_doc_lines = REBIND_DOC_LINES + [
        f"## Example: [{tag}][method rebind][/{tag}] in a script.\n"
    ]
    member = rebind_member(
        docs,
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


def test_find_dropped_references_code_span_is_not_a_kept_link(docs):
    """A reference the new text only quotes inside [code] is no longer a link."""
    member = rebind_member(
        docs,
        "Caller saves with [code][method save_input_mappings][/code]. "
        "Emits [signal bindings_changed].",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_spans_code_across_lines(docs):
    """A [code] span wrapped over two doc lines is still skipped."""
    decl = rebind_decl(docs)
    decl.existing_doc_lines = REBIND_DOC_LINES + [
        "## Example: [code]call_deferred(\n",
        "## [method rebind])[/code].\n",
    ]
    member = rebind_member(
        docs,
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


def test_strip_gdscript_comments_can_drop_strings(docs):
    """keep_strings=False empties strings but keeps quotes and newlines."""
    source = 'var a = "x # y"  # z\nvar t = """1\n2"""\n'
    assert (
        docs.strip_gdscript_comments(source, keep_strings=False)
        == 'var a = ""  \nvar t = """\n"""\n'
    )


def test_find_dropped_references_hash_in_string_is_not_a_comment(docs):
    """A '#' inside a string doesn't hide the code after it on the same line."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace(
        "func save_input_mappings() -> void:\n\tpass\n",
        'func save_all() -> void:\n\tprint("#ff0000", save_input_mappings)\n',
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == [
        "rebind: [method save_input_mappings]"
    ]


def uppercase_rebind_decl(docs):
    """rebind() whose old docstring spells the tag kinds in upper or mixed case."""
    decl = rebind_decl(docs)
    decl.existing_doc_lines = [
        line.replace(
            "[method save_input_mappings]", "[METHOD save_input_mappings]"
        ).replace("[signal bindings_changed]", "[Signal bindings_changed]")
        for line in REBIND_DOC_LINES
    ]
    return decl


def test_find_dropped_references_flags_dropped_uppercase_references(docs):
    """Qodo (#1287): [METHOD x] passes the validator, so dropping it is reported too,
    in the spelling the old docstring used.
    """
    member = rebind_member(
        docs, "Caller saves with save_input_mappings. Emits bindings_changed."
    )
    targets = {"rebind": uppercase_rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [METHOD save_input_mappings]",
        "rebind: [Signal bindings_changed]",
    ]


@pytest.mark.parametrize(
    "description",
    [
        "Caller saves with [METHOD save_input_mappings]. "
        "Emits [Signal bindings_changed].",
        "Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    ],
    ids=["kept-as-written", "kind-lowercased"],
)
def test_find_dropped_references_keeps_uppercase_references_in_any_case(
    docs, description
):
    """An uppercase reference counts as kept as written or with the kind lowercased."""
    member = rebind_member(docs, description)
    targets = {"rebind": uppercase_rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_target_case_must_match(docs):
    """Only the tag kind is case-insensitive: a recased target is a different name."""
    member = rebind_member(
        docs,
        "Caller saves with [method Save_Input_Mappings]. "
        "Emits [signal bindings_changed].",
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_allows_dropping_stale_uppercase_references(docs):
    """An uppercase reference whose target is gone from the code may be dropped."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    source = REBIND_SOURCE.replace("func save_input_mappings", "func save_all")
    targets = {"rebind": uppercase_rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_response_problems_reports_dropped_uppercase_references(docs):
    """The retry feedback names the dropped uppercase reference as written."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    targets = {"rebind": uppercase_rebind_decl(docs)}
    problems = docs.find_response_problems([member], {"rebind"}, targets, REBIND_SOURCE)
    assert any("[METHOD save_input_mappings]" in p for p in problems), problems


@pytest.mark.parametrize(
    "source, expected",
    [
        ("var a = 1  # note\n", "var a = 1  \n"),
        ("# whole line\nvar a = 1\n", "\nvar a = 1\n"),
        ('var c = "#fff"  # color\n', 'var c = "#fff"  \n'),
        ("var c = '#fff'\n", "var c = '#fff'\n"),
        ('var s = "a \\" # b"  # c\n', 'var s = "a \\" # b"  \n'),
        ('var t = """x\n# y\n"""  # z\n', 'var t = """x\n# y\n"""  \n'),
        ('var n = &"x#y" + ^"p#q"  # z\n', 'var n = &"x#y" + ^"p#q"  \n'),
        ('var u = "open\nvar b = 2  # z\n', 'var u = "open\nvar b = 2  \n'),
        ("var a = 1  # no newline at end", "var a = 1  "),
    ],
    ids=[
        "inline",
        "full-line",
        "hash-in-double-quotes",
        "hash-in-single-quotes",
        "escaped-quote",
        "triple-quoted",
        "stringname-nodepath",
        "unterminated-string",
        "no-trailing-newline",
    ],
)
def test_strip_gdscript_comments(docs, source, expected):
    """Comments go, string contents stay, and newlines are kept."""
    assert docs.strip_gdscript_comments(source) == expected


def repeated_rebind_decl(docs, extra_line):
    """rebind() whose old docstring also links a target again in a parameter line."""
    decl = rebind_decl(docs)
    decl.existing_doc_lines = [
        line
        for line in REBIND_DOC_LINES
        if not line.startswith("## [param unbind_from]")
    ] + [extra_line]
    return decl


REPEATED_PARAM_LINE = (
    "## [param unbind_from]: Actions to clear; caller saves with "
    "[method save_input_mappings].\n"
)
KEPT_DESCRIPTION = (
    "Caller saves with [method save_input_mappings]. Emits [signal bindings_changed]."
)


def repeated_member(docs, param_description):
    """A rebind() docstring that keeps the description links and sets unbind_from."""
    return docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description=KEPT_DESCRIPTION,
            parameters=[
                {"name": "action", "description": 'Action to bind, e.g. "fire".'},
                {"name": "unbind_from", "description": param_description},
            ],
        )
    )


def test_find_dropped_references_flags_a_lost_repeated_copy(docs):
    """Sourcery (#1287): a target linked twice keeps both links. Dropping the copy in
    the parameter line is reported, even though the description still links it.
    """
    member = repeated_member(docs, "Actions to clear; caller saves the mappings.")
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings] (kept 1 of 2)"
    ]


@pytest.mark.parametrize(
    "param_description",
    [
        "Actions to clear; caller saves with [method save_input_mappings].",
        "Actions to clear; see [method save_input_mappings] and "
        "[method save_input_mappings].",
    ],
    ids=["same-count", "more-copies"],
)
def test_find_dropped_references_passes_all_copies_kept(docs, param_description):
    """Keeping every copy (or adding more) passes."""
    member = repeated_member(docs, param_description)
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_counts_copies_in_any_case(docs):
    """[METHOD x] and [method x] are copies of one reference, counted together."""
    line = REPEATED_PARAM_LINE.replace("[method", "[METHOD")
    member = repeated_member(
        docs, "Actions to clear; see [method save_input_mappings]."
    )
    targets = {"rebind": repeated_rebind_decl(docs, line)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_ignores_copies_in_code_spans(docs):
    """A copy inside [code] is an example, not a link, so it isn't counted."""
    line = (
        "## [param unbind_from]: Actions to clear, as in "
        "[code][method save_input_mappings][/code].\n"
    )
    member = repeated_member(docs, "Actions to clear.")
    targets = {"rebind": repeated_rebind_decl(docs, line)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_allows_dropping_copies_of_stale_targets(docs):
    """A target gone from the code may lose some or all of its copies (rule 10)."""
    source = REBIND_SOURCE.replace("func save_input_mappings", "func save_all")
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    member = repeated_member(docs, "Actions to clear.")
    assert docs.find_dropped_references([member], targets, source) == []


def test_find_response_problems_reports_lost_copies(docs):
    """The retry feedback says how many copies were kept."""
    member = repeated_member(docs, "Actions to clear; caller saves the mappings.")
    targets = {"rebind": repeated_rebind_decl(docs, REPEATED_PARAM_LINE)}
    problems = docs.find_response_problems([member], {"rebind"}, targets, REBIND_SOURCE)
    assert len(problems) == 1
    assert "rebind: [method save_input_mappings] (kept 1 of 2)" in problems[0]


def wrapped_reference_lines(docs):
    """Doc lines from format_doc_lines() whose wrap splits [method save_input_mappings]
    between the tag kind and its target, as the docs bot can write them.
    """
    decl = make_decl(docs, name="rebind", params=[])
    for pad in range(1, 40):
        member = docs.MemberDoc.model_validate(
            good_member(
                name="rebind",
                summary="Binds an event to an action for the event's device.",
                description=" ".join(["word"] * pad)
                + " then saves with [method save_input_mappings] later.",
                parameters=[],
            )
        )
        lines = docs.format_doc_lines(member, decl, "")
        if any(line.rstrip().endswith("[method") for line in lines):
            return lines
    raise AssertionError(
        "No padding made format_doc_lines() wrap inside the reference."
    )


def test_find_dropped_references_sees_references_wrapped_across_lines(docs):
    """CodeRabbit (#1287): a reference the bot wrapped over two doc lines is still a
    reference, so dropping it on the next regeneration is reported.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = wrapped_reference_lines(docs)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Then saves with save_input_mappings later.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_keeps_wrapped_reference_written_on_one_line(docs):
    """The same reference on one line in the new text counts as kept."""
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = wrapped_reference_lines(docs)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Then saves with [method save_input_mappings] later.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


def test_wrapped_reference_is_valid_bbcode(docs):
    """The validator's tokenizer already accepts the wrapped form, so the check must
    treat it as a reference too.
    """
    payload = docs.normalize_doc_payload(wrapped_reference_lines(docs))
    result = docs.validate_and_tokenize_bbcode(payload, "rebind")
    assert result.errors == []
    assert "method" in result.tags


# Whitespace before "]": a space, a tab, several spaces, and "]" wrapped to the next line.
CLOSING_GAPS = [" ", "\t", "   ", "\n## "]


def closing_gap_doc_lines(gap):
    """An old rebind() docstring whose reference has gap before its closing bracket."""
    text = f"## Caller saves with [method save_input_mappings{gap}] afterwards.\n"
    return text.splitlines(keepends=True)


@pytest.mark.parametrize("gap", CLOSING_GAPS)
def test_reference_with_whitespace_before_bracket_is_valid_bbcode(docs, gap):
    """The validator strips the target, so whitespace before the "]" is valid."""
    payload = docs.normalize_doc_payload(closing_gap_doc_lines(gap))
    result = docs.validate_and_tokenize_bbcode(payload, "rebind")
    assert result.errors == []
    assert "method" in result.tags


@pytest.mark.parametrize("gap", CLOSING_GAPS)
def test_find_dropped_references_sees_whitespace_before_bracket(docs, gap):
    """CodeRabbit (#1287): [method save_input_mappings ] is a valid reference, so
    rewriting it as plain text is reported, as written but with the space dropped.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = closing_gap_doc_lines(gap)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with save_input_mappings afterwards.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


@pytest.mark.parametrize("gap", CLOSING_GAPS)
def test_find_dropped_references_keeps_reference_without_the_whitespace(docs, gap):
    """The same reference written without the space before "]" counts as kept."""
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = closing_gap_doc_lines(gap)
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with [method save_input_mappings] afterwards.",
            parameters=[],
        )
    )
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


# An old docstring that opens a [code] span and never closes it: everything after it,
# [method rebind] included, is code to the validator. The reference before it is real.
UNCLOSED_CODE_DOC_LINES = [
    "## Caller saves with [method save_input_mappings]. Example:\n",
    "## [code][method rebind]\n",
]


@pytest.mark.parametrize("tag", ["[code]", "[CODE]"])
def test_unclosed_code_span_hides_the_rest_from_the_tokenizer(docs, tag):
    """The tokenizer reports the unclosed span and stops, so no tag after it counts."""
    lines = [line.replace("[code]", tag) for line in UNCLOSED_CODE_DOC_LINES]
    result = docs.validate_and_tokenize_bbcode(
        docs.normalize_doc_payload(lines), "rebind"
    )
    assert any("Unclosed '[code]'" in e for e in result.errors)
    assert result.tags == ["method", "code"]


@pytest.mark.parametrize("tag", ["[code]", "[CODE]"])
def test_find_dropped_references_skips_unclosed_code_span(docs, tag):
    """CodeRabbit (#1287): [method rebind] after an unclosed [code] is code, not a
    reference, so a fixed docstring may drop it. The reference before the span is
    still a reference and must survive.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = [
        line.replace("[code]", tag) for line in UNCLOSED_CODE_DOC_LINES
    ]
    kept = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with [method save_input_mappings].",
            parameters=[],
        )
    )
    dropped = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Caller saves with save_input_mappings.",
            parameters=[],
        )
    )
    targets = {"rebind": decl}
    assert docs.find_dropped_references([kept], targets, REBIND_SOURCE) == []
    assert docs.find_dropped_references([dropped], targets, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


# Targets the tag grammar rejects: an empty qualifier part, a trailing dot, a leading dot
# and two qualifiers.
INVALID_TARGETS = [
    "OtherResource..save",
    "save_input_mappings.",
    ".save_input_mappings",
    "Settings.Inner.save",
]


@pytest.mark.parametrize("target", INVALID_TARGETS)
def test_invalid_reference_target_is_a_grammar_error(docs, target):
    """The validator already rejects these targets, so they are not references."""
    result = docs.validate_and_tokenize_bbcode(
        f"Saves with [method {target}].", "rebind"
    )
    assert result.errors == [
        f"rebind: Argument '{target}' in '[method]' violates method grammar."
    ]


@pytest.mark.parametrize("target", INVALID_TARGETS)
def test_find_dropped_references_ignores_invalid_targets(docs, target):
    """CodeRabbit (#1287): an old reference whose target breaks the tag grammar is not
    a reference, so the regenerated docstring may correct or drop it. A valid
    reference next to it must still survive.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = [
        f"## Saves with [method {target}], then emits [signal bindings_changed].\n"
    ]
    corrected = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description=(
                "Saves with [method OtherResource.save], then emits "
                "[signal bindings_changed]."
            ),
            parameters=[],
        )
    )
    dropped = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Saves the mappings, then emits bindings_changed.",
            parameters=[],
        )
    )
    targets = {"rebind": decl}
    assert docs.find_dropped_references([corrected], targets, REBIND_SOURCE) == []
    assert docs.find_dropped_references([dropped], targets, REBIND_SOURCE) == [
        "rebind: [signal bindings_changed]"
    ]


# Old docstrings where text around a code span or inside another token only looks like a
# link once that span is cut out. The tokenizer sees no valid reference in any of them.
SPLIT_BY_TOKEN_DOCS = [
    "Saves with [method save_input_[code]example[/code]mappings].",
    "Saves with [method [code]x[/code]save_input_mappings].",
    "Saves with [i [method save_input_mappings]] first.",
]


@pytest.mark.parametrize("text", SPLIT_BY_TOKEN_DOCS)
def test_tokenizer_sees_no_reference_across_tokens(docs, text):
    """The validator reads these at its own token boundaries: no valid link."""
    result = docs.validate_and_tokenize_bbcode(text, "rebind")
    assert result.errors
    assert result.references == []


@pytest.mark.parametrize("text", SPLIT_BY_TOKEN_DOCS)
def test_find_dropped_references_does_not_join_text_across_tokens(docs, text):
    """CodeRabbit (#1287): cutting a code span out must not make a reference that the
    validator never saw, so a docstring that fixes the text to plain words passes.
    A real reference after it must still survive.
    """
    decl = make_decl(docs, name="rebind", params=[])
    decl.existing_doc_lines = [f"## {text} Emits [signal bindings_changed].\n"]
    fixed = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Saves with save_input_mappings. Emits [signal bindings_changed].",
            parameters=[],
        )
    )
    dropped = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Saves with save_input_mappings. Emits bindings_changed.",
            parameters=[],
        )
    )
    targets = {"rebind": decl}
    assert docs.find_dropped_references([fixed], targets, REBIND_SOURCE) == []
    assert docs.find_dropped_references([dropped], targets, REBIND_SOURCE) == [
        "rebind: [signal bindings_changed]"
    ]


def test_tokenizer_records_references_as_written(docs):
    """The tokenizer lists each valid link with its kind as written and its target
    stripped, in order and with repeats; [param] is not a link.
    """
    text = (
        "[METHOD save_input_mappings ] and [param action], then [signal\n"
        "bindings_changed]; [code][method rebind][/code] [method save_input_mappings]."
    )
    result = docs.validate_and_tokenize_bbcode(text, "rebind")
    assert result.errors == []
    assert result.references == [
        ("METHOD", "save_input_mappings"),
        ("signal", "bindings_changed"),
        ("method", "save_input_mappings"),
    ]


@pytest.mark.parametrize(
    "kind, return_type",
    [("function", "void"), ("signal", None), ("constant", None)],
    ids=["void-function", "signal", "constant"],
)
def test_find_dropped_references_ignores_returns_that_is_not_written(
    docs, kind, return_type
):
    """CodeRabbit (#1287): format_doc_lines() drops 'returns' for void functions and
    non-functions, so a reference moved there is lost and must be reported.
    """
    decl = rebind_decl(docs)
    decl.kind, decl.return_type = kind, return_type
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    member.returns = "nothing, but see [method save_input_mappings]."
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == [
        "rebind: [method save_input_mappings]"
    ]


@pytest.mark.parametrize("return_type", ["bool", None], ids=["typed", "untyped"])
def test_find_dropped_references_counts_returns_that_is_written(docs, return_type):
    """On a function that returns a value, a reference in 'returns' is written."""
    decl = rebind_decl(docs)
    decl.return_type = return_type
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    member.returns = "true once [method save_input_mappings] has run."
    assert docs.find_dropped_references([member], {"rebind": decl}, REBIND_SOURCE) == []


@pytest.mark.parametrize("kind", ["constant", "export", "enum"])
def test_find_dropped_references_ignores_parameters_that_are_not_written(docs, kind):
    """Parameter entries are only written for functions and signals."""
    decl = make_decl(docs, name="MAX_SPEED", kind=kind, params=[], return_type=None)
    decl.existing_doc_lines = ["## Top speed; see [method save_input_mappings].\n"]
    member = docs.MemberDoc.model_validate(
        good_member(
            name="MAX_SPEED",
            summary="Top speed.",
            parameters=[
                {"name": "x", "description": "See [method save_input_mappings]."}
            ],
        )
    )
    assert docs.find_dropped_references(
        [member], {"MAX_SPEED": decl}, REBIND_SOURCE
    ) == ["MAX_SPEED: [method save_input_mappings]"]


def test_find_dropped_references_requires_all_without_source(docs):
    """Without the file source every old reference must survive."""
    member = rebind_member(docs, "Emits [signal bindings_changed].")
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets) == [
        "rebind: [method save_input_mappings]"
    ]


def test_find_dropped_references_checks_every_text_field(docs):
    """References may move to the summary, returns or a parameter description."""
    member = docs.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event and emits [signal bindings_changed].",
            parameters=[
                {"name": "action", "description": 'Action to bind, e.g. "fire".'},
                {
                    "name": "unbind_from",
                    "description": "Actions to clear; see [method save_input_mappings].",
                },
            ],
        )
    )
    targets = {"rebind": rebind_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_dropped_references_skips_members_without_old_docs(docs):
    """Missing docstrings have nothing to preserve."""
    member = docs.MemberDoc.model_validate(good_member())
    targets = {"ensure_initial_focus": make_decl(docs)}
    assert docs.find_dropped_references([member], targets, REBIND_SOURCE) == []


def test_find_response_problems_reports_dropped_references(docs):
    """Dropped references are fed back like the other response problems."""
    member = rebind_member(docs, "Caller saves with save_input_mappings.")
    problems = docs.find_response_problems(
        [member], {"rebind"}, {"rebind": rebind_decl(docs)}, REBIND_SOURCE
    )
    assert len(problems) == 1
    assert "Existing BBCode references were dropped" in problems[0]
    assert "rebind: [method save_input_mappings]" in problems[0]
    assert "rebind: [signal bindings_changed]" in problems[0]


# -----------------------------------------------------------------------------
# 5. format_doc_lines
# -----------------------------------------------------------------------------
def param_line_names(lines):
    """Names from the '## [param name]:' lines, in output order."""
    names = []
    for line in lines:
        match = re.match(r"\s*## \[param (\w+)\]:", line)
        if match:
            names.append(match.group(1))
    return names


def test_format_orders_params_by_declaration(docs):
    """Param lines follow the signature order, not the response order."""
    doc = docs.MemberDoc.model_validate(
        good_member(parameters=list(reversed(param_entries())))
    )
    lines = docs.format_doc_lines(doc, make_decl(docs), "")
    assert param_line_names(lines) == FOCUS_PARAMS
    for name in FOCUS_PARAMS:
        assert f"## [param {name}]: Meaningful description of {name}.\n" in lines


def test_format_wraps_long_descriptions(docs):
    """Every generated line stays within the 95-column margin."""
    long_text = " ".join(["Describes the accepted control values in detail."] * 8)
    entries = [{"name": n, "description": long_text} for n in FOCUS_PARAMS]
    doc = docs.MemberDoc.model_validate(good_member(parameters=entries))
    lines = docs.format_doc_lines(doc, make_decl(docs), "\t")
    assert all(len(line.rstrip("\n")) <= 95 for line in lines)
    assert all(line.startswith("\t##") for line in lines)


def test_format_signal_gets_param_lines(docs):
    """Signals document their arguments too."""
    names = ["old_value", "new_value"]
    doc = docs.MemberDoc.model_validate(
        good_member(name="value_changed", parameters=param_entries(names))
    )
    decl = make_decl(
        docs, name="value_changed", kind="signal", params=names, return_type=None
    )
    assert param_line_names(docs.format_doc_lines(doc, decl, "")) == names


def test_format_void_function_has_no_returns_line(docs):
    """A void function never gets a Returns line, even if the model sent one."""
    doc = docs.MemberDoc.model_validate(good_member(returns="nothing useful"))
    lines = docs.format_doc_lines(doc, make_decl(docs, return_type="void"), "")
    assert not any(line.startswith("## Returns") for line in lines)


def test_format_strips_duplicated_returns_prefix(docs):
    """A model-supplied leading 'Returns' is not doubled."""
    doc = docs.MemberDoc.model_validate(
        good_member(returns="Returns true if focus moved.")
    )
    lines = docs.format_doc_lines(doc, make_decl(docs, return_type="bool"), "")
    assert "## Returns true if focus moved.\n" in lines


@pytest.mark.parametrize("kind", ["function", "signal", "constant", "export", "enum"])
def test_format_empty_parameters_adds_no_parameter_section(docs, kind):
    """Empty parameter lists do not leave stray sections or blank doc lines."""
    member = docs.MemberDoc.model_validate(good_member(parameters=[]))
    decl = make_decl(docs, kind=kind, params=[])
    assert docs.format_doc_lines(member, decl, "\t") == [f"\t## {member.summary}\n"]


# -----------------------------------------------------------------------------
# 6. query_gemini_for_docs (mocked client)
# -----------------------------------------------------------------------------
def query(docs, client, decl=None):
    """Run query_gemini_for_docs for a single target."""
    return docs.query_gemini_for_docs(
        client, Path("globals.gd"), [decl or make_decl(docs)]
    )


def test_query_returns_docs_on_first_good_response(docs, sleeps):
    """A valid first response is accepted without retries or sleeps."""
    client = fake_client(gemini_reply(good_member()))
    result = query(docs, client)
    assert set(result["ensure_initial_focus"].param_map) == set(FOCUS_PARAMS)
    assert client.models.generate_content.call_count == 1
    assert sleeps == []
    request = client.models.generate_content.call_args.kwargs
    assert request["model"] == docs.PINNED_MODEL
    assert request["config"].response_schema is docs.FileDocumentationResponse
    assert request["config"].response_mime_type == "application/json"
    assert request["config"].temperature == 0.0


def test_query_recovers_from_oct18_failure_shape_with_feedback(docs, sleeps):
    """Parameters emitted as empty-summary members trigger a fast retry with feedback."""
    bad = gemini_reply(
        good_member(parameters=None),
        *({"name": n, "summary": ""} for n in FOCUS_PARAMS),
    )
    client = fake_client(bad, gemini_reply(good_member()))

    result = query(docs, client)

    assert "ensure_initial_focus" in result
    first, second = sent_prompts(client)
    assert REJECTED_MARKER not in first
    assert REJECTED_MARKER in second
    assert "Summary must be a single non-empty line" in second
    assert sleeps == [5]


def test_query_backs_off_on_api_errors_without_feedback(docs, sleeps):
    """API errors use exponential backoff and add no rejection text."""
    client = fake_client(
        RuntimeError("429 RESOURCE_EXHAUSTED"),
        RuntimeError("503 UNAVAILABLE"),
        gemini_reply(good_member()),
    )
    query(docs, client)
    assert sleeps == [35, 70]
    assert not any(REJECTED_MARKER in p for p in sent_prompts(client))


def test_query_retries_dropped_references_with_feedback(docs, sleeps):
    """PR #1285: a rewrite that drops references is sent back once with the list."""
    plain = good_member(
        name="rebind",
        summary="Binds an event to an action for the event's device.",
        description="Caller saves with save_input_mappings. Emits bindings_changed.",
        parameters=param_entries(["action", "unbind_from"]),
    )
    kept = dict(
        plain,
        description="Caller saves with [method save_input_mappings]. "
        "Emits [signal bindings_changed].",
    )
    client = fake_client(gemini_reply(plain), gemini_reply(kept))

    result = docs.query_gemini_for_docs(
        client, Path("settings.gd"), [rebind_decl(docs)], REBIND_SOURCE
    )

    assert "[method save_input_mappings]" in result["rebind"].description
    first, second = sent_prompts(client)
    assert "13. KEEP EXISTING REFERENCES" in first
    assert "Always keep a reference to another class" in first
    assert REJECTED_MARKER in second
    assert "rebind: [signal bindings_changed]" in second
    assert sleeps == [5]


def test_query_exits_when_references_stay_dropped(docs, sleeps):
    """Dropping references on every attempt fails closed like other problems."""
    plain = gemini_reply(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description="Emits bindings_changed.",
            parameters=param_entries(["action", "unbind_from"]),
        )
    )
    client = fake_client(plain, plain, plain)
    with pytest.raises(SystemExit) as exc:
        docs.query_gemini_for_docs(
            client, Path("settings.gd"), [rebind_decl(docs)], REBIND_SOURCE
        )
    assert exc.value.code == 1
    assert sleeps == [5, 5]


def test_query_exits_when_parameters_stay_missing(docs, sleeps):
    """Three responses without parameters fail closed."""
    reply = gemini_reply(good_member(parameters=None))
    client = fake_client(reply, reply, reply)
    with pytest.raises(SystemExit) as exc:
        query(docs, client)
    assert exc.value.code == 1
    assert sleeps == [5, 5]


def test_query_retries_unexpected_parameter_with_feedback(docs, sleeps):
    """An undeclared parameter is fed back to Gemini instead of aborting the run."""
    bad = gemini_reply(good_member(parameters=param_entries(FOCUS_PARAMS + ["bogus"])))
    client = fake_client(bad, gemini_reply(good_member()))

    result = query(docs, client)

    assert set(result["ensure_initial_focus"].param_map) == set(FOCUS_PARAMS)
    second = sent_prompts(client)[1]
    assert REJECTED_MARKER in second
    assert "ensure_initial_focus.bogus" in second
    assert sleeps == [5]


def test_query_exits_when_unexpected_parameter_persists(docs, sleeps):
    """An undeclared parameter on every attempt still fails closed."""
    bad = gemini_reply(good_member(parameters=param_entries(FOCUS_PARAMS + ["bogus"])))
    client = fake_client(bad, bad, bad)
    with pytest.raises(SystemExit) as exc:
        query(docs, client)
    assert exc.value.code == 1
    assert sleeps == [5, 5]


@pytest.mark.parametrize("kind", ["constant", "export", "enum"])
def test_query_retries_parameters_on_non_parameterized_member(docs, sleeps, kind):
    """Parameters on a constant, export or enum are retried, then fail closed."""
    decl = make_decl(docs, name="MAX_SPEED", kind=kind, params=[], return_type=None)
    bad = gemini_reply(good_member(name="MAX_SPEED", parameters=param_entries(["x"])))
    client = fake_client(bad, bad, bad)
    with pytest.raises(SystemExit) as exc:
        query(docs, client, decl)
    assert exc.value.code == 1
    assert "MAX_SPEED.x" in sent_prompts(client)[1]


def test_query_retries_missing_member_with_feedback(docs, sleeps):
    """A response without the requested member is retried with feedback."""
    other = gemini_reply(good_member(name="other", parameters=[]))
    client = fake_client(other, gemini_reply(good_member()))

    result = query(docs, client)

    assert "ensure_initial_focus" in result
    assert "Missing documentation for requested members" in sent_prompts(client)[1]


def test_query_retries_missing_parameters_key(docs, sleeps):
    """A member without a 'parameters' key is retried, not accepted as empty."""
    without_key = good_member()
    del without_key["parameters"]
    client = fake_client(gemini_reply(without_key), gemini_reply(good_member()))

    query(docs, client)

    assert "parameters" in sent_prompts(client)[1].split(REJECTED_MARKER)[1]
    assert sleeps == [5]


@pytest.mark.parametrize("text", [None, "", "not json", '{"members":', "null", "{}"])
def test_query_retries_malformed_response_text(docs, sleeps, text):
    """Empty, truncated or structurally invalid JSON gets a fast corrective retry."""
    client = fake_client(SimpleNamespace(text=text), gemini_reply(good_member()))

    result = query(docs, client)

    assert set(result) == {"ensure_initial_focus"}
    assert client.models.generate_content.call_count == 2
    assert REJECTED_MARKER in sent_prompts(client)[1]
    assert sleeps == [5]


@pytest.mark.parametrize(
    "parameters, reason",
    [
        (param_entries(["candidate", "candidate"]), "Duplicate parameter entries"),
        ([{"name": "candidate"}], "description"),
        ({"candidate": "Receives focus."}, "parameters"),
        (
            [{"name": "a-b", "description": "Receives focus."}],
            "Invalid parameter identifier",
        ),
        (
            [{"name": "candidate", "description": "The candidate parameter."}],
            "Missing or placeholder parameter descriptions",
        ),
    ],
    ids=[
        "duplicate",
        "missing-description",
        "legacy-map",
        "invalid-name",
        "placeholder",
    ],
)
def test_query_retries_bad_parameter_entries(docs, sleeps, parameters, reason):
    """Nested schema and semantic errors both reach the retry feedback."""
    client = fake_client(
        gemini_reply(good_member(parameters=parameters)), gemini_reply(good_member())
    )

    result = query(docs, client)

    assert result["ensure_initial_focus"].param_map == {
        name: f"Meaningful description of {name}." for name in FOCUS_PARAMS
    }
    assert reason in sent_prompts(client)[1].split(REJECTED_MARKER)[1]
    assert client.models.generate_content.call_count == 2
    assert sleeps == [5]


@pytest.mark.parametrize("kind", ["function", "signal", "constant", "export", "enum"])
@pytest.mark.parametrize("parameters", [[], None], ids=["empty-list", "explicit-null"])
def test_query_accepts_parameterless_members(docs, sleeps, kind, parameters):
    """An explicit empty or null list is valid when the declaration has no arguments."""
    client = fake_client(gemini_reply(good_member(parameters=parameters)))
    result = query(docs, client, make_decl(docs, kind=kind, params=[]))
    assert result["ensure_initial_focus"].parameters == []
    assert client.models.generate_content.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize("api_error_first", [False, True])
def test_query_mixed_failures_keep_feedback_and_backoff_separate(
    docs, sleeps, api_error_first
):
    """API failures preserve corrective feedback and use their own backoff delay."""
    bad = gemini_reply(good_member(parameters=[]))
    error = RuntimeError("503 UNAVAILABLE")
    outcomes = [error, bad] if api_error_first else [bad, error]
    client = fake_client(*outcomes, gemini_reply(good_member()))

    result = query(docs, client)

    assert set(result) == {"ensure_initial_focus"}
    first, second, third = sent_prompts(client)
    assert REJECTED_MARKER not in first
    assert sleeps == ([35, 5] if api_error_first else [5, 35])
    if api_error_first:
        assert second == first
        assert "ensure_initial_focus.context" in third.split(REJECTED_MARKER)[1]
    else:
        assert second == third
        assert "ensure_initial_focus.context" in second.split(REJECTED_MARKER)[1]


def test_query_replaces_outdated_validation_feedback(docs, sleeps):
    """Each correction describes the latest rejection without accumulating old errors."""
    client = fake_client(
        gemini_reply(good_member(parameters=[])),
        gemini_reply(good_member(parameters=param_entries(FOCUS_PARAMS + ["bogus"]))),
        gemini_reply(good_member()),
    )

    query(docs, client)

    first, second, third = sent_prompts(client)
    assert "Missing or placeholder parameter descriptions" in second
    assert "Parameters not declared in the signature" in third
    assert "Missing or placeholder parameter descriptions" not in third
    assert third.count(REJECTED_MARKER) == 1
    assert third.split("\n\n" + REJECTED_MARKER)[0] == first
    assert sleeps == [5, 5]


def test_query_bounds_validation_feedback_length(docs, sleeps):
    """Large validation errors cannot grow the corrective prompt without a bound."""
    names = [f"required_control_{index}" for index in range(150)]
    client = fake_client(
        gemini_reply(good_member(parameters=[])),
        gemini_reply(good_member(parameters=param_entries(names))),
    )

    result = query(docs, client, make_decl(docs, params=names))

    feedback = sent_prompts(client)[1].split(f"{REJECTED_MARKER} FOR THESE REASONS:\n")[
        1
    ]
    feedback = feedback.split("\nReturn a corrected response")[0]
    assert len(feedback) == 2000
    assert feedback.startswith("Missing or placeholder parameter descriptions:")
    assert "ensure_initial_focus.required_control_149" not in feedback
    assert set(result["ensure_initial_focus"].param_map) == set(names)
    assert sleeps == [5]


@pytest.mark.parametrize(
    "api_failure", [False, True], ids=["invalid-json", "api-failure"]
)
def test_query_stops_after_three_failed_attempts(docs, sleeps, capsys, api_failure):
    """Exhausted retries exit with no sleep or extra call after the final failure."""
    outcome = (
        RuntimeError("503 UNAVAILABLE") if api_failure else SimpleNamespace(text=None)
    )
    client = fake_client(outcome, outcome, outcome)

    with pytest.raises(SystemExit) as exc:
        query(docs, client)

    assert exc.value.code == 1
    assert client.models.generate_content.call_count == 3
    assert sleeps == ([35, 70] if api_failure else [5, 5])
    assert "after 3 attempts" in capsys.readouterr().out


def test_query_scopes_validation_and_feedback_to_each_chunk(docs, sleeps):
    """Extra future members are ignored and do not carry rejected docs to their chunk."""
    first = good_member()
    extra = good_member(name="other", parameters=param_entries(["bogus"]))
    corrected = good_member(
        name="other",
        parameters=param_entries(["value"]),
        summary="Stores the new value.",
    )
    client = fake_client(
        gemini_reply(good_member(parameters=[])),
        gemini_reply(first, extra),
        gemini_reply(corrected),
    )
    targets = [make_decl(docs), make_decl(docs, name="other", params=["value"])]

    result = docs.query_gemini_for_docs(client, Path("globals.gd"), targets)

    assert set(result) == {"ensure_initial_focus", "other"}
    assert result["other"].param_map == {"value": "Meaningful description of value."}
    assert result["other"].summary == "Stores the new value."
    prompts = sent_prompts(client)
    assert REJECTED_MARKER in prompts[1]
    assert REJECTED_MARKER not in prompts[2]
    manifests = [
        json.JSONDecoder().raw_decode(
            prompt.split("Target declarations needing documentation:\n")[1]
        )[0]
        for prompt in (prompts[0], prompts[2])
    ]
    assert [[entry["name"] for entry in manifest] for manifest in manifests] == [
        ["ensure_initial_focus"],
        ["other"],
    ]
    assert sleeps == [5, 5]  # One corrective retry, then pacing between chunks.


def test_query_resets_api_backoff_for_each_chunk(docs, sleeps):
    """A new chunk starts with the initial API delay after an earlier chunk recovers."""
    client = fake_client(
        RuntimeError("429 RESOURCE_EXHAUSTED"),
        gemini_reply(good_member()),
        RuntimeError("429 RESOURCE_EXHAUSTED"),
        gemini_reply(good_member(name="other", parameters=[])),
    )
    targets = [make_decl(docs), make_decl(docs, name="other", params=[])]

    result = docs.query_gemini_for_docs(client, Path("globals.gd"), targets)

    assert set(result) == {"ensure_initial_focus", "other"}
    assert client.models.generate_content.call_count == 4
    assert sleeps == [35, 5, 35]
    assert not any(REJECTED_MARKER in prompt for prompt in sent_prompts(client))


# -----------------------------------------------------------------------------
# 7. Write batches
# -----------------------------------------------------------------------------
def queue(*slot_counts):
    """Actionable-file queue entries with the given slot counts."""
    return [(Path(f"scripts/core/file_{i}.gd"), n) for i, n in enumerate(slot_counts)]


def test_batch_stops_at_file_limit(docs):
    """No more than max_files files are taken, in queue order."""
    files = queue(1, 1, 1, 1)
    assert docs.select_write_batch(files, max_files=2, max_slots=30) == files[:2]


def test_batch_stops_before_exceeding_slot_budget(docs):
    """A file that would overflow the slot budget ends the batch, keeping order."""
    files = queue(10, 15, 10, 1)
    assert docs.select_write_batch(files, max_files=5, max_slots=30) == files[:2]


def test_batch_always_takes_first_file(docs):
    """An oversized first file is still processed, alone, so it cannot block the queue."""
    files = queue(40, 1)
    assert docs.select_write_batch(files, max_files=5, max_slots=30) == files[:1]


def test_batch_defaults_follow_module_limits(docs, monkeypatch):
    """Without arguments the batch uses the module-level limits."""
    monkeypatch.setattr(docs, "MAX_FILES_MODIFIED_PER_RUN", 1)
    files = queue(1, 1)
    assert docs.select_write_batch(files) == files[:1]


def test_batch_of_empty_queue_is_empty(docs):
    """Nothing to do yields an empty batch."""
    assert docs.select_write_batch([], max_files=5, max_slots=30) == []


def test_batch_limits_stay_within_free_tier_quota(docs):
    """Pacing stays under 15 RPM, and a worst-case batch fits the 500 requests/day."""
    assert 60 / docs.REQUEST_PACING_SECONDS <= 15
    assert docs.MAX_DOC_SLOTS_MODIFIED_PER_RUN * 3 <= 500  # 3 attempts per slot


GD_TEMPLATE = "extends Node\n\n\nfunc {name}(value: int) -> void:\n\tpass\n"


@pytest.fixture
def scripts_tree(tmp_path, monkeypatch):
    """A fake repo with three undocumented production scripts; cwd set to it."""
    for sub, name in [("core", "a_one"), ("core", "b_two"), ("ui", "c_three")]:
        path = tmp_path / "scripts" / sub / f"{name}.gd"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(GD_TEMPLATE.format(name=name), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    return tmp_path


def run_write(docs, monkeypatch, max_files):
    """Run main() --write with a fake client; return prepared and committed files."""
    prepared, committed = [], []
    monkeypatch.setattr(docs, "MAX_FILES_MODIFIED_PER_RUN", max_files)
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())

    def fake_prepare(client, path, check_mode):
        """Record the file and return an empty change instead of calling Gemini."""
        prepared.append(path.name)
        return docs.ProposedFileChange(path, "", "", 1)

    monkeypatch.setattr(docs, "prepare_file_change", fake_prepare)
    monkeypatch.setattr(
        docs,
        "atomic_commit_all_changes",
        lambda changes: committed.extend(c.file_path.name for c in changes),
    )
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])
    docs.main()
    return prepared, committed


def test_write_with_default_limits_takes_whole_small_queue(
    docs, scripts_tree, monkeypatch, sleeps
):
    """With the shipped limits, a small queue is cleared in one run."""
    prepared, committed = run_write(docs, monkeypatch, docs.MAX_FILES_MODIFIED_PER_RUN)
    assert prepared == committed == ["a_one.gd", "b_two.gd", "c_three.gd"]


def test_write_processes_a_batch_in_queue_order(
    docs, scripts_tree, monkeypatch, sleeps
):
    """--write prepares several files in order and commits them together."""
    prepared, committed = run_write(docs, monkeypatch, max_files=2)
    assert prepared == ["a_one.gd", "b_two.gd"]
    assert committed == ["a_one.gd", "b_two.gd"]
    assert sleeps == [docs.REQUEST_PACING_SECONDS]  # paced between files


def test_write_skips_files_with_manual_style_errors(
    docs, scripts_tree, monkeypatch, sleeps, capsys
):
    """A manual style fix warns and takes no slot in the write batch."""
    manual_file = scripts_tree / "scripts/core/a_one.gd"
    manual_file.write_text(
        "extends Node\n## :param: needs manual correction\n"
        "func a_one(value: int) -> void:\n\tpass\n",
        encoding="utf-8",
    )

    prepared, committed = run_write(docs, monkeypatch, max_files=3)

    assert prepared == committed == ["b_two.gd", "c_three.gd"]
    assert "Doc style needs a manual fix" in capsys.readouterr().out


def test_check_fails_for_files_with_manual_style_errors(
    docs, scripts_tree, monkeypatch, capsys
):
    """--check continues to fail when a manual style fix is required."""
    manual_file = scripts_tree / "scripts/core/a_one.gd"
    manual_file.write_text(
        "extends Node\n## :param: needs manual correction\n"
        "func a_one(value: int) -> void:\n\tpass\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--check"])

    with pytest.raises(SystemExit) as exc:
        docs.main()

    assert exc.value.code == 1
    assert "Doc style needs a manual fix" in capsys.readouterr().out


def test_write_commits_nothing_when_a_file_fails(
    docs, scripts_tree, monkeypatch, sleeps
):
    """A failure in a later file fails closed before anything is written."""
    committed = []

    def fake_prepare(client, path, check_mode):
        """Fail closed on the second file, as prepare_file_change does on errors."""
        if path.name == "b_two.gd":
            sys.exit(1)
        return docs.ProposedFileChange(path, "", "", 1)

    monkeypatch.setattr(docs.genai, "Client", lambda api_key: object())
    monkeypatch.setattr(docs, "prepare_file_change", fake_prepare)
    monkeypatch.setattr(docs, "atomic_commit_all_changes", committed.extend)
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])
    with pytest.raises(SystemExit):
        docs.main()
    assert committed == []


# -----------------------------------------------------------------------------
# 8. Round trip through prepare_file_change
# -----------------------------------------------------------------------------
FIXTURE_GD = (
    "extends Node\n"
    "\n"
    "\n"
    "func ensure_initial_focus(candidate: Control, allowed_controls: Array, context: String) -> void:\n"
    "\tpass\n"
)


def test_round_trip_injection_is_compliant_and_preserves_code(docs, tmp_path, sleeps):
    """Injected docs re-parse as COMPLIANT and non-doc bytes are unchanged."""
    gd_file = tmp_path / "focus.gd"
    gd_file.write_text(FIXTURE_GD, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    for name in FOCUS_PARAMS:
        assert f"## [param {name}]: " in change.proposed_source
    decls, ok = docs.parse_declarations_from_ast(change.proposed_source)
    assert ok
    (decl,) = decls
    docs.classify_member(decl)
    assert decl.status == docs.DocStatus.COMPLIANT
    assert docs.compute_non_doc_bytes_sha256(
        FIXTURE_GD
    ) == docs.compute_non_doc_bytes_sha256(change.proposed_source)


def test_round_trip_drops_stale_local_reference_but_keeps_external_link(
    docs, validator, tmp_path, sleeps
):
    """A rewrite can remove a dead local link, but must retry for an external one."""
    source = (
        "extends Node\n\n\n"
        "## Moves keyboard focus using [InputMap].\n"
        "## Supersedes [method old_focus]; see [method Settings.save].\n"
        "func ensure_initial_focus() -> void:\n"
        "\tpass\n"
    )
    gd_file = tmp_path / "focus.gd"
    gd_file.write_text(source, encoding="utf-8")
    plain = good_member(parameters=[], description="See Settings.save.")
    kept = dict(plain, description="See [method Settings.save].")
    client = fake_client(gemini_reply(plain), gemini_reply(kept))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    _, retry = sent_prompts(client)
    feedback = retry.split(REJECTED_MARKER, 1)[1]
    assert "ensure_initial_focus: [method Settings.save]" in feedback
    assert "[method old_focus]" not in feedback
    assert "[method Settings.save]" in change.proposed_source
    assert "[method old_focus]" not in change.proposed_source
    assert docs.verify_modification_allowlist(source, change.proposed_source)
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


@pytest.mark.parametrize(
    "script",
    ["scripts/core/settings.gd", "scripts/ui/components/input_remap_button.gd"],
)
def test_corrected_input_docstrings_pass_contract(validator, script):
    """The PR's corrections for invalid input tags pass the production validator.

    A member with no docstring at all is the docs bot's backlog, not a tag error,
    so "is missing docstrings." findings are left out. They became visible once
    constants, enums and exports were parsed again (section 12).
    """
    errors = validator.validate_file(PROJECT_ROOT / script)
    assert [e for e in errors if not e.endswith(" is missing docstrings.")] == []


# -----------------------------------------------------------------------------
# 9. Dependency pins
# -----------------------------------------------------------------------------
def test_docs_workflow_cache_tracks_shared_requirements():
    """Changing the shared pins invalidates the documentation workflow's pip cache."""
    workflow = yaml.safe_load(
        (PROJECT_ROOT / ".github/workflows/bi_weekly_gd_docstrings.yml").read_text(
            encoding="utf-8"
        )
    )
    setups = [
        step
        for step in workflow["jobs"]["sync-docstrings"]["steps"]
        if step.get("uses", "").startswith("actions/setup-python@")
    ]
    assert len(setups) == 1
    assert setups[0]["with"]["cache"] == "pip"
    assert (
        setups[0]["with"]["cache-dependency-path"]
        == REQUIREMENTS.relative_to(PROJECT_ROOT).as_posix()
    )


def test_every_workflow_running_ci_tests_installs_docs_requirements():
    """Any workflow that runs tests/ci/ must install the docs pins (#1058).

    test_update_gdscript_docs.py cannot even be collected without them, so a new
    runner of tests/ci/ that forgets the install breaks CI.
    """
    workflows = sorted((PROJECT_ROOT / ".github/workflows").glob("*.yml"))
    missing = []
    for path in workflows:
        text = path.read_text(encoding="utf-8")
        runs_ci_tests = re.search(
            r"pytest[^\n]*tests/ci|test_path:\s*\"tests/ci/", text
        )
        if runs_ci_tests and ".github/scripts/requirements-docs.txt" not in text:
            missing.append(path.name)
    assert missing == [], missing


def test_docs_requirements_are_exact_pins():
    """requirements-docs.txt pins exactly the three docs dependencies."""
    entries = [
        line.strip()
        for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    names = []
    for entry in entries:
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)", entry)
        assert match, f"Not an exact pin: {entry!r}"
        # PEP 503 normalisation: google_genai, Google.GenAI and google-genai match
        names.append(re.sub(r"[-_.]+", "-", match.group(1)).lower())
    assert len(names) == len(set(names)), f"Package pinned more than once: {names}"
    assert set(names) == {"google-genai", "pydantic", "gdtoolkit"}


@pytest.mark.parametrize(
    "workflow_path, job",
    [
        (".github/workflows/bi_weekly_gd_docstrings.yml", "sync-docstrings"),
        (".github/workflows/test_ci_scripts.yml", "test-python"),
        # The "CI & Security" browser shard also runs tests/ci/*.py (#1058)
        (".github/workflows/browser_test.yml", "test-shard"),
    ],
)
def test_workflows_install_docs_requirements_file(workflow_path, job):
    """Every workflow that runs these tests installs the shared pins, never inline."""
    workflow = yaml.safe_load(
        (PROJECT_ROOT / workflow_path).read_text(encoding="utf-8")
    )
    # Only active shell lines count: a commented-out install must not pass
    active_lines = [
        line.strip()
        for step in workflow["jobs"][job]["steps"]
        for line in step.get("run", "").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(
        re.fullmatch(r"pip install -r \.github/scripts/requirements-docs\.txt", line)
        for line in active_lines
    ), active_lines
    assert not any(
        re.search(r"\b(google-genai|gdtoolkit|pydantic)==", line)
        for line in active_lines
    )


# -----------------------------------------------------------------------------
# 10. Legacy Doxygen migration (run 40159019327: player.gd private members)
# -----------------------------------------------------------------------------
VALIDATOR = PROJECT_ROOT / ".github/scripts/validate_gdscript_docs.py"


@pytest.fixture(scope="module")
def validator():
    """Load validate_gdscript_docs.py as a module (.github is not a package)."""
    spec = importlib.util.spec_from_file_location("validate_gdscript_docs", VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "line, expected",
    [
        (
            "## @param event: The input event.\n",
            ["## [param event]: The input event.\n"],
        ),
        (
            "## @param event The input event.\n",
            ["## [param event]: The input event.\n"],
        ),
        (
            "\t## @param event: The input event.\n",
            ["\t## [param event]: The input event.\n"],
        ),
        ("## @return: void\n", []),
        ("## @return void.\n", []),
        ("## @return\n", []),
        ("## @return: The current speed.\n", ["## Returns The current speed.\n"]),
        (
            "## @return: Returns the current speed.\n",
            ["## Returns the current speed.\n"],
        ),
        ("## @brief Moves the plane.\n", ["## Moves the plane.\n"]),
        ("## @brief\n", []),
        (
            "## @param event: The input event.\r\n",
            ["## [param event]: The input event.\r\n"],
        ),
        (
            "  ##\t@param\t_control2 \t: \tThe café control.\t\n",
            ["  ## [param _control2]: The café control.\n"],
        ),
        ("## @param _: Ignored value.", ["## [param _]: Ignored value."]),
        ("## @return: VOID. \t\r\n", []),
        ("## @return:\t\n", []),
        ("## @return: Returns: return: void.\n", []),
        (
            "## @return: RETURN: Returns: the result.\n",
            ["## Returns the result.\n"],
        ),
        (
            "## @return: void when no control exists.\n",
            ["## Returns void when no control exists.\n"],
        ),
        ("  ## @brief: Résumé.\r\n", ["  ## Résumé.\r\n"]),
        ("## @brief: \t\r\n", []),
    ],
)
def test_migrate_rewrites_legacy_line(docs, line, expected):
    """Each legacy tag shape becomes Native BBCode (or is dropped) with its EOL kept."""
    migrated, unmigrated = docs.migrate_legacy_doxygen(line)
    assert unmigrated == []
    assert migrated == "".join(expected)
    assert not docs.RE_DOXYGEN_TAG.search(migrated)


@pytest.mark.parametrize(
    "line",
    [
        "## Mirrors @param handling in the parser.\n",
        "## @param event:\n",
        "## @param event: See @return of fire().\n",
        "## @param\n",
        "## @param 9event: The event.\n",
        "## @param event: \t\n",
        "## @return: See @param event.\n",
        "## @brief: See @return below.\n",
        "## @brief: See @brief below.\n",
        "## Describes @return values.\n",
        "## Describes @brief summaries.\n",
    ],
)
def test_migrate_reports_lines_it_cannot_rewrite(docs, line):
    """Mid-sentence tags and empty @param descriptions are left alone and reported."""
    migrated, unmigrated = docs.migrate_legacy_doxygen(line)
    assert migrated == line
    assert unmigrated == [(1, line.strip())]


def test_migrate_ignores_code_and_plain_comments(docs):
    """Only `##` doc lines are touched; code and `#` comments keep their @ text."""
    source = (
        "# @param kept in a plain comment\n"
        'var tag := "@return"\n'
        "## @return: void\n"
        "func _ready() -> void:\n"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert migrated == source.replace("## @return: void\n", "")
    assert docs.compute_non_doc_bytes_sha256(
        source
    ) == docs.compute_non_doc_bytes_sha256(migrated)
    assert docs.verify_modification_allowlist(source, migrated)


def test_migrate_wraps_long_param_lines_under_gdlint_limit(docs):
    """`[param x]:` is longer than `@param x:`, so long lines are re-wrapped."""
    desc = " ".join(["word"] * 30)
    migrated, unmigrated = docs.migrate_legacy_doxygen(f"\t## @param value: {desc}\n")
    assert unmigrated == []
    lines = migrated.splitlines()
    assert len(lines) > 1
    assert lines[0].startswith("\t## [param value]: ")
    assert all(line.startswith("\t## ") for line in lines)
    assert all(len(line) <= docs.LEGACY_DOC_MAX_WIDTH for line in lines)
    assert unwrap_param(lines, "value") == desc


@pytest.mark.parametrize(
    "source",
    [
        "",
        "\n\t\n",
        "##\r\n## Already native [param value]: [b]café[/b].\r\n",
        "## @parameter value, @returns and @briefly are different words.\n",
        "## Contact user@param or refer to key@return and key@brief.\n",
        'var tag := "@brief" # @param stays inline\r\n',
        "# @return: void\n### @brief stays an ordinary comment\n",
        "var value := 1 ## @param stays inline\n",
        "##@param value: No whitespace after the comment marker.\n",
        "## " + "Unchanged native documentation. " * 5,
    ],
    ids=[
        "empty",
        "whitespace",
        "native-bbcode",
        "tag-suffixes",
        "embedded-at",
        "code",
        "plain-comments",
        "inline-comment",
        "non-doc-marker",
        "long-native",
    ],
)
def test_migrate_preserves_source_without_legacy_doc_tags(docs, source):
    """Unrelated text and already native docs must remain byte-for-byte identical."""
    assert docs.migrate_legacy_doxygen(source) == (source, [])


@pytest.mark.parametrize(
    "legacy_lead, native_lead",
    [
        ("@param value: ", "[param value]: "),
        ("@return: ", "Returns "),
        ("@brief: ", ""),
    ],
    ids=["param", "return", "brief"],
)
@pytest.mark.parametrize("extra_columns", [0, 1], ids=["at-margin", "past-margin"])
@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_migrate_wraps_at_margin_without_losing_description(
    docs, legacy_lead, native_lead, extra_columns, eol
):
    """All tag types wrap at 95 columns, preserving prose, indentation and EOLs."""
    prefix = "  ## "
    description_width = 95 - len(prefix + native_lead) + extra_columns
    description = "x " * ((description_width - 1) // 2)
    description += "x" * (description_width - len(description))

    migrated, unmigrated = docs.migrate_legacy_doxygen(
        f"{prefix}{legacy_lead}{description}{eol}"
    )

    assert unmigrated == []
    lines = migrated.splitlines(keepends=True)
    assert len(lines) == 1 + extra_columns
    assert all(line.startswith(prefix) and line.endswith(eol) for line in lines)
    assert all(len(line.removesuffix(eol)) <= 95 for line in lines)
    payload = " ".join(line.removesuffix(eol).removeprefix(prefix) for line in lines)
    assert payload == native_lead + description
    assert docs.migrate_legacy_doxygen(migrated) == (migrated, [])


def test_migrate_reports_original_line_numbers_after_removal_and_wrapping(docs):
    """Diagnostics refer to input lines even when earlier migrations change length."""
    long_description = "word " * 30
    source = (
        "## @return: void\n"
        f"## @brief {long_description}\n"
        "  ## @param event: \t\n"
        "func _ready() -> void:\n"
        "\tpass\n"
        "\t## See @return below."
    )

    migrated, unmigrated = docs.migrate_legacy_doxygen(source)

    assert unmigrated == [(3, "## @param event:"), (6, "## See @return below.")]
    assert migrated.startswith("## word ")
    assert "@brief" not in migrated
    assert migrated.endswith("\t## See @return below.")
    assert "  ## @param event: \t\n" in migrated


def test_migrate_preserves_mixed_eols_and_non_doc_bytes(docs):
    """Removing and wrapping docs preserves code, Unicode and a missing final EOL."""
    description = "word " * 30
    code = 'extends Node\r\n# @param café stays\nvar label := "café @return"'
    source = (
        "## @brief: Résumé.\r\n"
        "extends Node\r\n"
        "## @return: void\n"
        "# @param café stays\n"
        f"## @param value: {description}\r\n"
        'var label := "café @return"'
    )

    migrated, unmigrated = docs.migrate_legacy_doxygen(source)

    assert unmigrated == []
    assert migrated.startswith("## Résumé.\r\nextends Node\r\n")
    assert "## @return: void" not in migrated
    assert (
        "".join(
            line
            for line in migrated.splitlines(keepends=True)
            if not line.lstrip(" \t").startswith("##")
        )
        == code
    )
    wrapped = [line for line in migrated.splitlines(keepends=True) if "word" in line]
    assert len(wrapped) > 1
    assert all(line.endswith("\r\n") for line in wrapped)
    assert docs.compute_non_doc_bytes_sha256(
        source
    ) == docs.compute_non_doc_bytes_sha256(migrated)
    assert docs.verify_modification_allowlist(source, migrated)
    assert docs.migrate_legacy_doxygen(migrated) == (migrated, [])


def unwrap_param(lines, name):
    """Rejoin a wrapped `[param name]:` description into one string."""
    first, *rest = (line.strip() for line in lines)
    prefix = f"## [param {name}]: "
    assert first.startswith(prefix), first
    return " ".join([first[len(prefix) :]] + [line[len("## ") :] for line in rest])


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_migrate_wraps_final_line_without_eol(docs, newline):
    """Sourcery: a long last line with no EOL must still wrap into separate lines.

    Wrapped lines are separated by the file's own newline style, and the last
    one keeps the missing EOL, so the file ending does not change.
    """
    desc = " ".join(["word"] * 30)
    source = f"extends Node{newline}{newline}## @param value: {desc}"
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert not migrated.endswith(("\n", "\r"))
    doc_lines = migrated.split(newline)[2:]
    assert len(doc_lines) > 1
    assert all(len(line) <= docs.LEGACY_DOC_MAX_WIDTH for line in doc_lines)
    assert all("\n" not in line and "\r" not in line for line in doc_lines)
    assert unwrap_param(doc_lines, "value") == desc


def test_migrate_drops_legacy_param_already_documented_natively(docs):
    """Sourcery: a block with `[param x]` and `@param x` keeps one `[param x]` only."""
    source = (
        "## Moves.\n"
        "## [param x]: The native description.\n"
        "## @param x: The legacy description.\n"
        "## @param y: The second value.\n"
        "## @param y: A repeated legacy entry.\n"
        "func _move(x: int, y: int) -> void:\n"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert migrated == (
        "## Moves.\n"
        "## [param x]: The native description.\n"
        "## [param y]: The second value.\n"
        "func _move(x: int, y: int) -> void:\n"
        "\tpass\n"
    )


@pytest.mark.parametrize(
    "declaration, kept",
    [
        ("func _speed() -> void:", False),
        ("static func _speed() -> void:", False),
        ("func _speed() -> float:", True),
        ("func _speed():", True),
    ],
    ids=["void", "static-void", "float", "untyped"],
)
def test_migrate_return_text_follows_declared_return_type(docs, declaration, kept):
    """Sourcery: `@return: text` on a `-> void` function is dropped, not migrated
    into a `Returns` line the validator rejects for void functions.
    """
    source = (
        "## Reads the speed.\n"
        "## @return: The current speed.\n"
        '@warning_ignore("unused_parameter")\n'
        f"{declaration}\n"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert ("## Returns The current speed.\n" in migrated) is kept
    assert not docs.RE_DOXYGEN_TAG.search(migrated)


@pytest.mark.parametrize(
    "signature, kept",
    [
        ("func _move(\n\tx: int,\n\ty: int\n) -> void:\n", False),
        ("static func _move(\n\tx: int, y: int\n) -> void:\n", False),
        ("func _move(\n\tx: int,\n\ty: int\n) -> float:\n", True),
        ("func _move(\n\tx: int,\n\ty: int\n):\n", True),
        ("var speed: float = 0.0\n", True),
    ],
    ids=[
        "wrapped-void",
        "wrapped-static-void",
        "wrapped-float",
        "wrapped-untyped",
        "var",
    ],
)
def test_migrate_return_text_follows_wrapped_signature(docs, signature, kept):
    """CodeRabbit: a signature whose `-> void:` is on a later line is still void.

    Only a `func` declaration can be void; a `var` after the block keeps its text.
    """
    source = (
        "## Moves the plane.\n"
        "## @return: The new position.\n"
        '@warning_ignore("unused_parameter")\n'
        f"{signature}"
        "\tpass\n"
    )
    migrated, unmigrated = docs.migrate_legacy_doxygen(source)
    assert unmigrated == []
    assert ("## Returns The new position.\n" in migrated) is kept
    assert not docs.RE_DOXYGEN_TAG.search(migrated)
    assert migrated.endswith(f"{signature}\tpass\n")


def test_migrate_return_text_kept_when_block_ends_file(docs):
    """A doc block with no declaration after it keeps its migrated Returns line."""
    migrated, unmigrated = docs.migrate_legacy_doxygen("## @return: The value.\n")
    assert unmigrated == []
    assert migrated == "## Returns The value.\n"


@pytest.mark.parametrize(
    "legacy_line",
    [
        "## @return: The value.\n",
        "## @brief Moves the plane.\n",
        "## Mirrors @param handling.\n",
    ],
    ids=["return", "brief", "mid-sentence"],
)
def test_public_member_with_legacy_tag_is_non_compliant(docs, legacy_line):
    """Sourcery: public docs with legacy tags are regenerated, never migrated.

    The tokenizer accepts these lines, so before the fix such members counted
    as COMPLIANT and the migration rewrote them into validator failures.
    """
    source = f"extends Node\n\n\n## Moves.\n{legacy_line}func stop() -> void:\n\tpass\n"
    decls, ok = docs.parse_declarations_from_ast(source)
    assert ok
    (decl,) = decls
    docs.classify_member(decl)
    assert decl.status == docs.DocStatus.NON_COMPLIANT


LEGACY_FIXTURE_GD = (
    "extends Node\n"
    "\n"
    "\n"
    "## Called when the node enters the scene tree.\n"
    "## @return: void\n"
    "func _ready() -> void:\n"
    "\tpass\n"
    "\n"
    "\n"
    "## Captures input events.\n"
    "## @param event: The input event detected by the engine.\n"
    "## @return: void\n"
    "func _input(event: InputEvent) -> void:\n"
    "\tpass\n"
    "\n"
    "\n"
    "## Moves focus.\n"
    "## @param candidate: Control to focus.\n"
    "## @return: void\n"
    "func ensure_initial_focus(candidate: Control, allowed_controls: Array, context: String) -> void:\n"
    "\tpass\n"
)


def test_generator_output_passes_validator_with_private_legacy_tags(
    docs, validator, tmp_path, sleeps
):
    """Regression for run 40159019327: the generator regenerated the public member,
    left private `_ready`/`_input` Doxygen tags in place, and the contract validator
    (which scans every `##` line of a modified file) failed the job.
    """
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(LEGACY_FIXTURE_GD, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    assert not docs.RE_DOXYGEN_TAG.search(change.proposed_source)
    assert "## [param event]: The input event detected by the engine.\n" in (
        change.proposed_source
    )
    assert docs.compute_non_doc_bytes_sha256(
        LEGACY_FIXTURE_GD
    ) == docs.compute_non_doc_bytes_sha256(change.proposed_source)

    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


def test_generator_skips_file_with_unmigratable_legacy_tag(
    docs, tmp_path, sleeps, capsys
):
    """A tag the migration cannot rewrite skips that file (with a ::warning) before
    any Gemini call, instead of producing a change the validator would reject later.
    """
    source = LEGACY_FIXTURE_GD.replace(
        "## Captures input events.\n", "## Captures input events, see @param below.\n"
    )
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is None
    client.models.generate_content.assert_not_called()
    out = capsys.readouterr().out
    # Sourcery: the warning points at the line in the unchanged file on disk
    assert f"::warning file={gd_file},line=10::" in out
    assert "[SKIPPED: LEGACY DOXYGEN] player.gd" in out
    assert gd_file.read_text(encoding="utf-8") == source


def test_unmigratable_tag_in_regenerated_member_does_not_skip(
    docs, validator, tmp_path, sleeps
):
    """A tag the migration cannot rewrite is fine inside a member Gemini regenerates."""
    source = LEGACY_FIXTURE_GD.replace(
        "## Moves focus.\n", "## Moves focus, see @param below.\n"
    )
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    assert not docs.RE_DOXYGEN_TAG.search(change.proposed_source)
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


PUBLIC_LEGACY_FIXTURE_GD = LEGACY_FIXTURE_GD + (
    "\n"
    "\n"
    "## Stops the rotors.\n"
    "## @return: Nothing useful.\n"
    "func stop() -> void:\n"
    "\tpass\n"
)


def test_public_member_with_legacy_return_is_regenerated(
    docs, validator, tmp_path, sleeps
):
    """Sourcery: a public void function with `@return: text` is regenerated by
    Gemini, so no `Returns` line reaches the validator.
    """
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(PUBLIC_LEGACY_FIXTURE_GD, encoding="utf-8")
    stop = good_member(name="stop", summary="Stops both rotors.", parameters=[])
    client = fake_client(gemini_reply(good_member()), gemini_reply(stop))

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    assert change.slots_count == 2
    assert "## Stops both rotors.\nfunc stop() -> void:\n" in change.proposed_source
    assert "Returns" not in change.proposed_source
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


def test_generator_fails_closed_when_migration_breaks_compliant_member(
    docs, tmp_path, sleeps, monkeypatch, capsys
):
    """Members that were COMPLIANT are re-verified after the whole-file migration."""
    source = (
        LEGACY_FIXTURE_GD + "\n\n## Stops the rotors.\nfunc stop() -> void:\n\tpass\n"
    )
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    real_migrate = docs.migrate_legacy_doxygen

    def corrupting_migrate(text):
        """Real migration, then an unclosed [b] in the compliant member's docs."""
        migrated, unmigrated = real_migrate(text)
        return migrated.replace("## Stops the rotors.\n", "## [b]Stops.\n"), unmigrated

    monkeypatch.setattr(docs, "migrate_legacy_doxygen", corrupting_migrate)
    client = fake_client(gemini_reply(good_member()))

    with pytest.raises(SystemExit) as exc:
        docs.prepare_file_change(client, gd_file, check_mode=False)

    assert exc.value.code == 1
    assert "Compliant declaration stop became" in capsys.readouterr().out
    assert gd_file.read_text(encoding="utf-8") == source


def test_generator_fails_closed_when_tags_survive_migration(
    docs, tmp_path, sleeps, monkeypatch, capsys
):
    """Tags left after injection (pre-check bypassed) fail closed, never ship."""
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(LEGACY_FIXTURE_GD, encoding="utf-8")
    real_migrate = docs.migrate_legacy_doxygen
    calls = []

    def leaky_migrate(text):
        """Pass the pre-check, then report a leftover tag after injection."""
        calls.append(text)
        migrated, _ = real_migrate(text)
        return migrated, ([] if len(calls) == 1 else [(5, "## @return: void")])

    monkeypatch.setattr(docs, "migrate_legacy_doxygen", leaky_migrate)
    client = fake_client(gemini_reply(good_member()))

    with pytest.raises(SystemExit) as exc:
        docs.prepare_file_change(client, gd_file, check_mode=False)

    assert exc.value.code == 1
    assert len(calls) == 2
    assert "Legacy Doxygen left after migration" in capsys.readouterr().out


def test_generator_check_mode_leaves_legacy_docs_untouched(docs, tmp_path):
    """Checking actionable members neither migrates private docs nor calls Gemini."""
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(LEGACY_FIXTURE_GD, encoding="utf-8")
    client = fake_client()

    change = docs.prepare_file_change(client, gd_file, check_mode=True)

    assert change is not None
    assert change.slots_count == 1
    assert change.original_source == change.proposed_source == LEGACY_FIXTURE_GD
    client.models.generate_content.assert_not_called()
    assert gd_file.read_text(encoding="utf-8") == LEGACY_FIXTURE_GD


def test_generator_does_not_migrate_files_without_actionable_members(docs, tmp_path):
    """Legacy private docs alone must not cause an otherwise untouched file to change."""
    source = LEGACY_FIXTURE_GD.split("## Moves focus.\n")[0]
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client()

    assert docs.prepare_file_change(client, gd_file, check_mode=False) is None

    client.models.generate_content.assert_not_called()
    assert gd_file.read_text(encoding="utf-8") == source


def test_generator_reports_every_unsafe_legacy_line(docs, tmp_path, sleeps, capsys):
    """A skipped file reports all unsafe lines with their path and input line number."""
    source = LEGACY_FIXTURE_GD.replace(
        "## Called when the node enters the scene tree.", "## See @brief below."
    ).replace("## Captures input events.", "## See @param below.")
    gd_file = tmp_path / "player.gd"
    gd_file.write_text(source, encoding="utf-8")
    client = fake_client(gemini_reply(good_member()))

    assert docs.prepare_file_change(client, gd_file, check_mode=False) is None

    warnings = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("::warning ")
    ]
    assert warnings == [
        f"::warning file={gd_file},line={line_number}::Legacy Doxygen tag cannot be "
        f"migrated automatically: {line}"
        for line_number, line in enumerate(source.splitlines(), start=1)
        if line in ("## See @brief below.", "## See @param below.")
    ]
    assert len(warnings) == 2
    assert gd_file.read_text(encoding="utf-8") == source


def test_write_continues_after_unsafe_legacy_file(
    docs, validator, scripts_tree, monkeypatch, sleeps, capsys
):
    """Skip an unsafe file while writing valid files before and after it."""
    paths = [
        scripts_tree / "scripts/core/a_one.gd",
        scripts_tree / "scripts/core/b_two.gd",
        scripts_tree / "scripts/ui/c_three.gd",
    ]
    unsafe_source = LEGACY_FIXTURE_GD.replace(
        "## Captures input events.", "## See @param below."
    )
    for path in paths:
        source = unsafe_source if path == paths[1] else LEGACY_FIXTURE_GD
        path.write_text(source, encoding="utf-8")
    client = fake_client(*(gemini_reply(good_member()) for _ in paths))
    monkeypatch.setattr(docs.genai, "Client", lambda api_key: client)
    monkeypatch.setattr("sys.argv", ["update_gdscript_docs.py", "--write"])

    docs.main()

    assert paths[1].read_text(encoding="utf-8") == unsafe_source
    for path in (paths[0], paths[2]):
        proposed = path.read_text(encoding="utf-8")
        assert proposed != LEGACY_FIXTURE_GD
        assert "## [param event]: The input event detected by the engine." in proposed
        assert not docs.RE_DOXYGEN_TAG.search(proposed)
        assert validator.validate_file(path) == []
        assert docs.compute_non_doc_bytes_sha256(
            proposed
        ) == docs.compute_non_doc_bytes_sha256(LEGACY_FIXTURE_GD)
    # The unsafe file is skipped before its Gemini call (Phase 1b), so only the two
    # written files use quota; pacing between files is unchanged.
    assert client.models.generate_content.call_count == 2
    assert sleeps == [docs.REQUEST_PACING_SECONDS] * 2
    assert "[SKIPPED: LEGACY DOXYGEN] b_two.gd" in capsys.readouterr().out
    assert sorted((scripts_tree / "scripts").rglob("*.*")) == sorted(paths)


# -----------------------------------------------------------------------------
# 11. Production scripts stay migratable
# -----------------------------------------------------------------------------
PRODUCTION_SCRIPTS = sorted(
    path
    for subdir in ("core", "entities", "managers", "resources", "system", "ui")
    for path in (PROJECT_ROOT / "scripts" / subdir).rglob("*.gd")
)


@pytest.mark.parametrize(
    "script",
    PRODUCTION_SCRIPTS,
    ids=[p.relative_to(PROJECT_ROOT).as_posix() for p in PRODUCTION_SCRIPTS],
)
def test_production_script_legacy_docs_migrate_cleanly(docs, script):
    """Every legacy Doxygen line in a real production script can be migrated.

    A line the migration cannot rewrite (a tag mid-sentence, an empty @param)
    makes the docs sync skip that whole file, so it would never be documented.
    This catches such a line in the PR that adds it, not weeks later in the
    scheduled run. The migration must also keep code bytes identical and be
    idempotent, so a second docs sync run changes nothing.
    """
    source = script.read_text(encoding="utf-8")

    migrated, unmigrated = docs.migrate_legacy_doxygen(source)

    assert (
        unmigrated == []
    ), f"{script.name}: rewrite these doc lines by hand (Native BBCode): {unmigrated}"
    assert not docs.RE_DOXYGEN_TAG.search(
        "".join(
            line
            for line in migrated.splitlines(keepends=True)
            if docs.RE_DOC_LINE.match(line.rstrip("\r\n"))
        )
    )
    assert docs.compute_non_doc_bytes_sha256(
        source
    ) == docs.compute_non_doc_bytes_sha256(migrated)
    assert docs.verify_modification_allowlist(source, migrated)
    assert docs.migrate_legacy_doxygen(migrated) == (migrated, [])
    assert all(
        len(line.rstrip("\r\n")) <= 100
        for line in migrated.splitlines()
        if docs.RE_DOC_LINE.match(line)
    )


def test_production_scripts_are_found():
    """Guards the parametrized test above against silently collecting nothing."""
    assert len(PRODUCTION_SCRIPTS) >= 30
    assert PROJECT_ROOT / "scripts/entities/player.gd" in PRODUCTION_SCRIPTS


# -----------------------------------------------------------------------------
# 12. Member extraction on real gdtoolkit ASTs
# -----------------------------------------------------------------------------
# gdtoolkit wraps a const/var/enum identifier in a variant rule
# (const_typed_assigned, class_var_typed_assgnd, enum_named, ...) and emits an
# inline `@export var x` annotation as its own statement on the var's line. The
# name extractors once missed both, so every constant, enum and export was
# skipped and the audit reported 169/169 compliant while 66 members had no docs.
# These tests parse real source instead of hand-built declarations.
MEMBER_FORMS_SOURCE = (
    "extends Node\n"
    "\n"
    "signal value_changed(old_value: int, new_value: int)\n"
    "enum Mode { SLOW, FAST }\n"
    "enum { ANON_A, ANON_B }\n"
    "const TYPED_CONST: int = 3\n"
    "const UNTYPED_CONST = 4\n"
    'const PreloadedScript = preload("res://scripts/core/globals.gd")\n'
    "const _PRIVATE_CONST := 5\n"
    "@export var inline_export: float = 1.0\n"
    "@export_range(0, 1) var ranged_export := 0.5\n"
    "@export\n"
    "var stacked_export: int = 2\n"
    "@export var _private_export := 6\n"
    "var plain_var := 1\n"
    "\n"
    "\n"
    "func public_method() -> void:\n"
    "\tpass\n"
)

EXPECTED_MEMBERS = {
    ("signal", "value_changed"),
    ("enum", "Mode"),
    ("constant", "TYPED_CONST"),
    ("constant", "UNTYPED_CONST"),
    ("constant", "PreloadedScript"),
    ("export", "inline_export"),
    ("export", "ranged_export"),
    ("export", "stacked_export"),
    ("function", "public_method"),
}

NOT_MEMBERS = ["ANON_A", "_PRIVATE_CONST", "_private_export", "plain_var"]


def test_parser_extracts_every_contract_member_kind(docs):
    """Constants, named enums and inline or stacked exports are all collected."""
    decls, ok = docs.parse_declarations_from_ast(MEMBER_FORMS_SOURCE)
    assert ok
    assert {(d.kind, d.name) for d in decls} == EXPECTED_MEMBERS


def test_validator_flags_every_undocumented_contract_member(validator, tmp_path):
    """The validator reports the same members the generator collects."""
    gd_file = tmp_path / "member_forms.gd"
    gd_file.write_text(MEMBER_FORMS_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    for _, name in EXPECTED_MEMBERS:
        assert any(f"'{name}' is missing docstrings." in e for e in errors), name
    for name in NOT_MEMBERS:
        assert not any(f"'{name}'" in e for e in errors), name


def test_production_audit_sees_non_function_members(docs):
    """Guard against the extractors silently going blind again.

    The production scripts declare dozens of public constants and exports.
    """
    kinds = {}
    for script in PRODUCTION_SCRIPTS:
        decls, ok = docs.parse_declarations_from_ast(script.read_text(encoding="utf-8"))
        assert ok, script
        for d in decls:
            kinds[d.kind] = kinds.get(d.kind, 0) + 1
    assert kinds.get("constant", 0) >= 50
    assert kinds.get("export", 0) >= 30
    assert kinds.get("enum", 0) >= 1


BACK_TO_BACK_SOURCE = (
    "extends Node\n"
    "\n"
    "## Documented first export.\n"
    "@export var first_export: int = 1\n"
    "@export var second_export: int = 2\n"
    "@export var third_export: int = 3\n"
    "const AFTER_EXPORTS: int = 4\n"
)


def test_inline_annotation_line_does_not_join_next_declaration(docs):
    """Keep an inline-annotated line out of the next declaration's block.

    `@export var a` directly above `@export var b` is a's line, not b's annotation
    block: b must not inherit a's docs or get its docs inserted above a.
    """
    decls, ok = docs.parse_declarations_from_ast(BACK_TO_BACK_SOURCE)
    assert ok
    by_name = {d.name: d for d in decls}
    assert by_name["first_export"].existing_doc_lines
    for name in ("second_export", "third_export", "AFTER_EXPORTS"):
        decl = by_name[name]
        assert decl.existing_doc_lines == [], name
        assert decl.insert_line == decl.decl_line, name


def test_validator_does_not_borrow_docs_across_inline_annotations(validator, tmp_path):
    """The validator agrees: only the undocumented back-to-back members are flagged."""
    gd_file = tmp_path / "back_to_back.gd"
    gd_file.write_text(BACK_TO_BACK_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert not any("'first_export'" in e for e in errors)
    for name in ("second_export", "third_export", "AFTER_EXPORTS"):
        assert any(f"'{name}' is missing docstrings." in e for e in errors), name


ROUND_TRIP_MEMBERS_GD = (
    "extends Node\n"
    "\n"
    "enum Mode { SLOW, FAST }\n"
    "const MAX_SPEED: float = 10.0\n"
    "@export var first_export: int = 1\n"
    "@export var second_export: int = 2\n"
    "@export_range(0, 1)\n"
    "var stacked_export: float = 0.5\n"
)
ROUND_TRIP_MEMBER_NAMES = [
    "Mode",
    "MAX_SPEED",
    "first_export",
    "second_export",
    "stacked_export",
]


def test_round_trip_documents_constants_enums_and_exports(
    docs, validator, tmp_path, sleeps
):
    """Document constants, enums and exports end to end.

    Each docstring lands directly above its own declaration (above the annotation
    line when stacked), the result passes the validator, and code bytes are
    unchanged.
    """
    gd_file = tmp_path / "members.gd"
    gd_file.write_text(ROUND_TRIP_MEMBERS_GD, encoding="utf-8")
    replies = [
        {
            "name": n,
            "summary": f"Summary for {n}.",
            "description": None,
            "parameters": [],
            "returns": None,
        }
        for n in ROUND_TRIP_MEMBER_NAMES
    ]
    client = fake_client(*[gemini_reply(*replies)] * 5)

    change = docs.prepare_file_change(client, gd_file, check_mode=False)

    assert change is not None
    lines = change.proposed_source.splitlines()
    for name, decl_prefix in [
        ("Mode", "enum Mode"),
        ("MAX_SPEED", "const MAX_SPEED"),
        ("first_export", "@export var first_export"),
        ("second_export", "@export var second_export"),
        ("stacked_export", "@export_range(0, 1)"),
    ]:
        idx = next((i for i, l in enumerate(lines) if l.startswith(decl_prefix)), None)
        assert idx is not None, f"no line starts with {decl_prefix!r}"
        assert lines[idx - 1] == f"## Summary for {name}.", name
    assert docs.compute_non_doc_bytes_sha256(
        ROUND_TRIP_MEMBERS_GD
    ) == docs.compute_non_doc_bytes_sha256(change.proposed_source)
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


MULTI_LINE_DECLS_SOURCE = (
    "extends Node\n"
    "\n"
    "@export var clamped: int = 3:\n"
    "\tset(value):\n"
    "\t\tclamped = clampi(value, 0, 9)\n"
    "\n"
    "const LOOKUP: Dictionary = {\n"
    '\t"a": 1,\n'
    "}\n"
    "enum Mode {\n"
    "\tSLOW,\n"
    "\tFAST,\n"
    "}\n"
)


def test_declaration_snippets_include_the_whole_declaration(docs):
    """Send setters, multi-line values and enum bodies to the model.

    A property with a set/get block is two statements starting on the var's
    line; the snippet must cover both (Sourcery review on #1369).
    """
    decls, ok = docs.parse_declarations_from_ast(MULTI_LINE_DECLS_SOURCE)
    assert ok
    snippets = {d.name: d.context_snippet for d in decls}
    assert snippets["clamped"] == (
        "@export var clamped: int = 3:\n"
        "\tset(value):\n"
        "\t\tclamped = clampi(value, 0, 9)\n"
    )
    assert snippets["LOOKUP"] == 'const LOOKUP: Dictionary = {\n\t"a": 1,\n}\n'
    assert snippets["Mode"] == "enum Mode {\n\tSLOW,\n\tFAST,\n}\n"


COMMENT_ABOVE_ANNOTATION_SOURCE = (
    "extends Node\n"
    "\n"
    "## Documented export.\n"
    "# Ordinary comment between the docs and the annotation.\n"
    "@export_range(0, 1)\n"
    "var documented: float = 0.5\n"
    "\n"
    "## Documented function.\n"
    "# Ordinary comment between the docs and the annotation.\n"
    '@warning_ignore("unused_private_class_variable")\n'
    "func documented_func() -> void:\n"
    "\tpass\n"
    "\n"
    "# Ordinary comment, no docs yet.\n"
    "@export_range(0, 1)\n"
    "var undocumented: float = 0.5\n"
)


def test_validator_accepts_docs_above_comments_before_annotation(
    docs, validator, tmp_path, sleeps
):
    """Use the same docs anchor in the generator and the validator.

    The generator reads and writes docs above ordinary `#` comments that sit
    directly above a member's annotations; the validator must accept them
    there (Sourcery review on #1369), including docs the bot just wrote.
    """
    decls, ok = docs.parse_declarations_from_ast(COMMENT_ABOVE_ANNOTATION_SOURCE)
    assert ok
    for d in decls:
        docs.classify_member(d)
    status = {d.name: d.status for d in decls}
    assert status["documented"] == docs.DocStatus.COMPLIANT
    assert status["documented_func"] == docs.DocStatus.COMPLIANT
    assert status["undocumented"] == docs.DocStatus.MISSING

    gd_file = tmp_path / "comments.gd"
    gd_file.write_text(COMMENT_ABOVE_ANNOTATION_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert [e for e in errors if "'documented" in e] == []
    assert any("'undocumented' is missing docstrings." in e for e in errors)

    reply = {
        "name": "undocumented",
        "summary": "Summary for undocumented.",
        "description": None,
        "parameters": [],
        "returns": None,
    }
    client = fake_client(*[gemini_reply(reply)] * 3)
    change = docs.prepare_file_change(client, gd_file, check_mode=False)
    assert change is not None
    assert (
        "## Summary for undocumented.\n# Ordinary comment, no docs yet.\n"
        in change.proposed_source
    )
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []


SAME_LINE_DECLS_SOURCE = (
    "extends Node\n"
    "\n"
    "@export var first_on_line: int = 1; var plain_on_line: int = 2\n"
    "var plain_first: int = 3; @export var exported_second: int = 4\n"
)


def test_inline_annotation_applies_only_to_the_next_declaration(
    docs, validator, tmp_path
):
    """Attach an inline annotation to one declaration, not to its whole line.

    With two declarations on one line, `@export` covers only the declaration
    right after it (CodeRabbit review on #1369), in both scripts.
    """
    decls, ok = docs.parse_declarations_from_ast(SAME_LINE_DECLS_SOURCE)
    assert ok
    assert {(d.kind, d.name) for d in decls} == {
        ("export", "first_on_line"),
        ("export", "exported_second"),
    }

    gd_file = tmp_path / "same_line.gd"
    gd_file.write_text(SAME_LINE_DECLS_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    for name in ("first_on_line", "exported_second"):
        assert any(f"'{name}' is missing docstrings." in e for e in errors), name
    for name in ("plain_on_line", "plain_first"):
        assert not any(f"'{name}'" in e for e in errors), name


@pytest.mark.parametrize(
    "annotations",
    [
        '@export\n@warning_ignore("unused_private_class_variable") ',
        '@warning_ignore("unused_private_class_variable")\n@export ',
        '@warning_ignore("unused_private_class_variable") @export ',
        '@export @warning_ignore("unused_private_class_variable") ',
    ],
    ids=["standalone-export", "inline-export", "export-last", "export-first"],
)
def test_export_detection_with_mixed_annotations(
    docs, validator, tmp_path, annotations
):
    """Either position of @export counts, and a warning annotation alone does not."""
    source = (
        "extends Node\n"
        + annotations
        + "var configured: int\n"
        + '@warning_ignore("unused_private_class_variable") var plain: int\n'
    )
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    assert [(d.kind, d.name) for d in decls] == [("export", "configured")]
    assert decls[0].insert_line == 2

    gd_file = tmp_path / "mixed_annotations.gd"
    gd_file.write_text(source, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert len(errors) == 1
    assert errors[0].endswith("Exported property 'configured' is missing docstrings.")


@pytest.mark.parametrize("blank_line", ["", "\n"], ids=["attached", "separated"])
@pytest.mark.parametrize(
    ("declaration", "kind", "name", "label"),
    [
        ("const LIMIT := 5", "constant", "LIMIT", "Public constant"),
        ("enum Mode { ACTIVE = 1 }", "enum", "Mode", "Public enum"),
        ("signal ready_to_start", "signal", "ready_to_start", "Public signal"),
    ],
    ids=["constant", "enum", "signal"],
)
def test_annotated_member_doc_anchor_stops_at_blank_line(
    docs, validator, tmp_path, declaration, kind, name, label, blank_line
):
    """Ordinary comments join an annotation block; a blank line breaks it."""
    source = (
        "extends Node\n"
        "## Documents the member.\n"
        f"{blank_line}"
        "# Keep this comment with the annotation.\n"
        '@warning_ignore("unused_signal")\n'
        f"{declaration}\n"
    )
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    assert [(d.kind, d.name) for d in decls] == [(kind, name)]
    decl = decls[0]
    assert decl.insert_line == (4 if blank_line else 3)
    docs.classify_member(decl)
    expected_status = docs.DocStatus.MISSING if blank_line else docs.DocStatus.COMPLIANT
    assert decl.status is expected_status

    gd_file = tmp_path / "annotation_anchor.gd"
    gd_file.write_text(source, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    if blank_line:
        assert errors == [f"{gd_file}:6 {label} '{name}' is missing docstrings."]
    else:
        assert errors == []


def test_docstring_inside_mixed_export_annotation_block_is_detached(
    docs, validator, tmp_path
):
    """Docs below a standalone annotation stay detached when the export is inline."""
    source = (
        "extends Node\n"
        "## Configures the maximum speed.\n"
        '@warning_ignore("unused_private_class_variable")\n'
        "## This line belongs above the annotation block.\n"
        "@export var max_speed: float\n"
    )
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    (decl,) = decls
    assert decl.existing_doc_lines == ["## Configures the maximum speed.\n"]
    docs.classify_member(decl)
    assert decl.status is docs.DocStatus.AMBIGUOUS

    gd_file = tmp_path / "detached_export_doc.gd"
    gd_file.write_text(source, encoding="utf-8")
    assert validator.validate_file(gd_file) == [
        f"{gd_file}: Docstring placed between annotation and exported property "
        "'max_speed' (line 4)."
    ]


def test_long_declaration_context_is_bounded(docs, monkeypatch):
    """Keep the declaration and its first body lines when the context limit is hit."""
    monkeypatch.setattr(docs, "MAX_CONTEXT_LINES", 2)
    source = "extends Node\nconst ITEMS = [\n\t1,\n\t2,\n\t3,\n]\n"
    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    (decl,) = decls
    assert decl.context_snippet == "const ITEMS = [\n\t1,\n\t2,\n"


def test_multiline_signal_context_stops_before_next_member(docs):
    """Include the complete signature without the following member or its docs."""
    signature = "signal moved(\n\tprevious: Vector2,\n\tcurrent: Vector2\n)\n"
    source = "extends Node\n" + signature + "## Default speed.\nconst SPEED = 5\n"

    decls, ok = docs.parse_declarations_from_ast(source)

    assert ok
    signal, constant = decls
    assert signal.kind == "signal"
    assert signal.context_snippet == signature
    assert constant.existing_doc_lines == ["## Default speed.\n"]


def test_function_snippet_preserves_multiline_string_contents(docs):
    """Gemini receives literal source inside multiline strings unchanged."""
    source = (
        'func visible() -> void:\n\tvar example = """\n'
        "## :param value: literal text\n\t\"\"\"\n\tpass\n"
    )

    (decl,), ok = docs.parse_declarations_from_ast(source)

    assert ok
    assert "## :param value: literal text\n" in decl.context_snippet


EXPORT_GROUP_SOURCE = (
    "@tool\n"
    "extends Resource\n"
    "\n"
    '@export_group("Gameplay")\n'
    "## Documented below the group marker.\n"
    "@export var documented: float = 1.0\n"
    "\n"
    '@export_group("Input")\n'
    "@export var undocumented: String = ''\n"
)


def test_export_group_is_not_a_member_annotation(docs, validator, tmp_path, sleeps):
    """Keep section markers out of the next member's annotation block.

    `@export_group` starts an Inspector group; Godot reads the member's docs
    below it, directly above the member. Both scripts must accept them there,
    and the bot must insert new docs below the marker, not above it
    (game_settings_resource.gd `difficulty`, CodeRabbit review on #1369).
    """
    decls, ok = docs.parse_declarations_from_ast(EXPORT_GROUP_SOURCE)
    assert ok
    for d in decls:
        docs.classify_member(d)
    status = {d.name: d.status for d in decls}
    assert status == {
        "documented": docs.DocStatus.COMPLIANT,
        "undocumented": docs.DocStatus.MISSING,
    }

    gd_file = tmp_path / "groups.gd"
    gd_file.write_text(EXPORT_GROUP_SOURCE, encoding="utf-8")
    errors = validator.validate_file(gd_file)
    assert [e for e in errors if "'documented'" in e or "between" in e] == []

    reply = {
        "name": "undocumented",
        "summary": "Summary for undocumented.",
        "description": None,
        "parameters": [],
        "returns": None,
    }
    client = fake_client(*[gemini_reply(reply)] * 3)
    change = docs.prepare_file_change(client, gd_file, check_mode=False)
    assert change is not None
    assert (
        '@export_group("Input")\n## Summary for undocumented.\n@export var undocumented'
        in change.proposed_source
    )
    gd_file.write_text(change.proposed_source, encoding="utf-8")
    assert validator.validate_file(gd_file) == []
