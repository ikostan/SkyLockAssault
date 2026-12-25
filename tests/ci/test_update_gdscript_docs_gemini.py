# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_update_gdscript_docs_gemini.py
"""Docs generator tests: formatting doc lines and the Gemini retry loop."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.ci.docs_bot_helpers import (
    FOCUS_PARAMS,
    REBIND_SOURCE,
    REJECTED_MARKER,
    fake_client,
    gemini_reply,
    good_member,
    make_decl,
    param_entries,
    rebind_decl,
    sent_prompts,
)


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
