# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/docs_bot_helpers.py
"""Shared helpers and fixtures for the GDScript docs generator tests."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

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
    docs_module,
    name="ensure_initial_focus",
    kind="function",
    params=None,
    return_type="void",
):
    """Build a MemberDeclaration without parsing GDScript."""
    return docs_module.MemberDeclaration(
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


# Old docstring of Settings.rebind() from PR #1285: valid references plus two
# contract breaks ([InputMap] and a second [param unbind_from]).
REBIND_DOC_LINES = [
    "## Binds an event to an action, "
    "replacing the action's binding for the same device.\n",
    "##\n",
    "## Removes the input from each action in [param unbind_from] first. "
    "Does not save;\n",
    "## caller saves with [method save_input_mappings]. "
    "Emits [signal bindings_changed].\n",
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


def rebind_decl(docs_module):
    """rebind() as the generator sees it: the old #1285 docstring, two parameters."""
    decl = make_decl(docs_module, name="rebind", params=["action", "unbind_from"])
    decl.existing_doc_lines = list(REBIND_DOC_LINES)
    return decl


def rebind_member(docs_module, description):
    """A valid regenerated rebind() docstring with the given description."""
    return docs_module.MemberDoc.model_validate(
        good_member(
            name="rebind",
            summary="Binds an event to an action for the event's device.",
            description=description,
            parameters=param_entries(["action", "unbind_from"]),
        )
    )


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


# -----------------------------------------------------------------------------
# 11. Production scripts stay migratable
# -----------------------------------------------------------------------------
PRODUCTION_SCRIPTS = sorted(
    path
    for subdir in ("core", "entities", "managers", "resources", "system", "ui")
    for path in (PROJECT_ROOT / "scripts" / subdir).rglob("*.gd")
)
