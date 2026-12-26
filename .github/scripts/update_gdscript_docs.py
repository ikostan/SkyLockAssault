#!/usr/bin/env python3
"""
Deterministic GDScript Documentation Auditor and Transactional Injector.

DOCUMENTATION_CONTRACT_VERSION = "1.0"

Audits and synchronizes production GDScript files against documentation contract v1.0:
- AST parsing via gdtoolkit with explicit metadata collection.
- Top-level class scope isolation (matches contract validator).
- Operational 4-state classification (COMPLIANT, MISSING, NON_COMPLIANT, AMBIGUOUS).
- Bidirectional parameter contract enforcement for functions and signals.
- Project-approved single-pass BBCode grammar validation with case-insensitive code spans.
- Contiguous annotation/comment block resolution.
- Post-injection AST reparse and reclassification verification.
- Non-comment byte-for-byte SHA-256 integrity verification.
- Two-phase staged transaction with atomic replacement and filesystem rollback.
"""

DOCUMENTATION_CONTRACT_VERSION = "1.0"

import argparse
import difflib
import enum
import hashlib
import json
import os
import re
import shutil
import sys
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Sibling module; the path entry lets tests load this file by path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from docstring_style import (
    RE_SPHINX_TAG,
    find_style_errors,
    mask_strings,
    migrate_doc_style_with_line_numbers,
)

# -----------------------------------------------------------------------------
# Imports & Fail-Closed Environment Check
# -----------------------------------------------------------------------------
try:
    from gdtoolkit.parser import parser as gdparser
    from google import genai
    from google.genai import types
    from lark.lexer import Token
    from lark.tree import Tree
    from pydantic import BaseModel, Field, field_validator
except ImportError as err:
    print(f"[FAIL-CLOSED] Missing required dependency: {err}")
    sys.exit(1)

# -----------------------------------------------------------------------------
# Configuration & Limits
# -----------------------------------------------------------------------------
# Batch size per --write run. API quota is not the bottleneck: one request per slot,
# paced to ~12 RPM, against free-tier gemini-3.5-flash-lite limits of 15 RPM, 250K TPM
# and 500 requests/day. The caps keep each automation PR reviewable and the job well
# inside its 30-minute timeout (#1055 follow-up).
MAX_FILES_MODIFIED_PER_RUN = 5
MAX_DOC_SLOTS_MODIFIED_PER_RUN = 30
# Pause between Gemini requests (chunks and files): 60 / 5 = 12 RPM, under the 15 RPM limit.
REQUEST_PACING_SECONDS = 5
PINNED_MODEL = "gemini-3.5-flash-lite"
ALLOWED_SUBDIRS = ("core", "entities", "managers", "resources", "system", "ui")

RE_DOC_LINE = re.compile(r"^[ \t]*##(?:\s.*)?$")
RE_BANNED_FENCE = re.compile(r"```")
RE_DOXYGEN_TAG = re.compile(r"(?<![A-Za-z0-9_])@(param|return|brief)\b")

FORMATTING_TAGS = {"b", "i"}

SEMANTIC_TAG_RULES = {
    "param": re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$"),
    "constant": re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)?$"),
    "member": re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)?$"),
    "method": re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)?$"),
    "signal": re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)?$"),
    "enum": re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z_][a-zA-Z0-9_]*)?$"),
}

# Standalone annotations: Inspector section markers and class-level flags. They
# never belong to the next member, so they must not join its annotation block.
# Godot reads a member's `##` docs below `@export_group(...)`, directly above the
# member (game_settings_resource.gd `difficulty`, CodeRabbit review on #1369).
STANDALONE_ANNOTATIONS = {
    "export_group",
    "export_subgroup",
    "export_category",
    "tool",
    "icon",
    "static_unload",
}
PROPERTY_EXPORT_ANNOTATIONS = {
    "export",
    "export_range",
    "export_enum",
    "export_file",
    "export_file_path",
    "export_dir",
    "export_global_file",
    "export_global_dir",
    "export_multiline",
    "export_placeholder",
    "export_node_path",
    "export_flags",
    "export_flags_2d_physics",
    "export_flags_2d_render",
    "export_flags_3d_physics",
    "export_flags_3d_render",
    "export_color_no_alpha",
    "export_exp_easing",
    "export_storage",
    "export_custom",
    "export_tool_button",
}

RE_TOKEN_TAG = re.compile(r"\[(/?[a-zA-Z0-9_]+)(?:\s+([^\]]*))?\]")


class DocStatus(enum.Enum):
    COMPLIANT = "COMPLIANT"
    MISSING = "MISSING"
    NON_COMPLIANT = "NON_COMPLIANT"
    AMBIGUOUS = "AMBIGUOUS"


@dataclass
class DocumentationPayload:
    errors: List[str]
    param_names: List[str]
    tags: List[str]
    # Each valid [method|signal|member|constant|enum] link as (kind as written, target).
    references: List[Tuple[str, str]] = field(default_factory=list)


# -----------------------------------------------------------------------------
# Documentation Payload Normalization & BBCode Parser
# -----------------------------------------------------------------------------
def normalize_doc_payload(docs: List[str]) -> str:
    """Strips comment markers ('##') and leading whitespace, returning raw payload."""
    return "".join(re.sub(r"^[ \t]*##[ \t]?", "", line) for line in docs)


def validate_and_tokenize_bbcode(text: str, location_desc: str) -> DocumentationPayload:
    """
    Validates project-approved BBCode via a single-pass token stack.
    - [code] is case-insensitive, non-nesting, rejects attributes, and terminates at [/code].
    - [b], [i] enforce balanced opening/closing with no attributes.
    - Semantic tags enforce per-tag argument grammar and cannot be closed.
    """
    errors: List[str] = []
    param_names: List[str] = []
    found_tags: List[str] = []
    references: List[Tuple[str, str]] = []
    idx = 0
    length = len(text)
    tag_stack: List[str] = []

    while idx < length:
        # Check for malformed [code ...] with attributes
        m_code_attr = re.match(r"^\[code\s+[^\]]+\]", text[idx:], re.IGNORECASE)
        if m_code_attr:
            errors.append(f"{location_desc}: Tag '[code]' does not accept attributes.")
            idx += m_code_attr.end()
            continue

        # Valid [code] open tag
        m_code_open = re.match(r"^\[code\]", text[idx:], re.IGNORECASE)
        if m_code_open:
            found_tags.append("code")
            m_close = re.search(r"\[/code\]", text[idx + 6 :], re.IGNORECASE)
            if not m_close:
                errors.append(f"{location_desc}: Unclosed '[code]' block.")
                break

            end_code = (idx + 6) + m_close.start()
            inner_code = text[idx + 6 : end_code]
            if re.search(r"\[code\]", inner_code, re.IGNORECASE):
                errors.append(
                    f"{location_desc}: Nested '[code]' block detected inside code span."
                )

            idx = (idx + 6) + m_close.end()
            continue

        m_code_stray = re.match(r"^\[/code\]", text[idx:], re.IGNORECASE)
        if m_code_stray:
            errors.append(
                f"{location_desc}: Stray closing '[/code]' without preceding open '[code]'."
            )
            idx += m_code_stray.end()
            continue

        match = RE_TOKEN_TAG.match(text, idx)
        if not match:
            idx += 1
            continue

        raw_tag = match.group(0)
        tag_name = match.group(1).lower()
        tag_args = (match.group(2) or "").strip()
        idx = match.end()

        if tag_name == "codeblock":
            errors.append(
                f"{location_desc}: Unsupported project BBCode tag '[codeblock]'. Only inline [code] is permitted."
            )
            continue

        if tag_name.startswith("/"):
            base_tag = tag_name[1:]
            if tag_args:
                errors.append(
                    f"{location_desc}: Closing tag '[{tag_name}]' cannot contain arguments."
                )
                continue
            if base_tag not in FORMATTING_TAGS:
                errors.append(
                    f"{location_desc}: Unsupported or non-closeable tag '[{tag_name}]'."
                )
                continue
            if not tag_stack or tag_stack[-1] != base_tag:
                expected = f"[/{tag_stack[-1]}]" if tag_stack else "no open tags"
                errors.append(
                    f"{location_desc}: Mismatched closing tag '{raw_tag}', expected '{expected}'."
                )
                continue
            tag_stack.pop()
            continue

        if tag_name in FORMATTING_TAGS:
            found_tags.append(tag_name)
            if tag_args:
                errors.append(
                    f"{location_desc}: Formatting tag '[{tag_name}]' cannot take attributes."
                )
                continue
            tag_stack.append(tag_name)
            continue

        if tag_name in SEMANTIC_TAG_RULES:
            found_tags.append(tag_name)
            rule = SEMANTIC_TAG_RULES[tag_name]
            if not tag_args:
                errors.append(
                    f"{location_desc}: Semantic tag '[{tag_name}]' requires a target identifier argument."
                )
            elif not rule.match(tag_args):
                errors.append(
                    f"{location_desc}: Argument '{tag_args}' in '[{tag_name}]' violates {tag_name} grammar."
                )
            elif tag_name == "param":
                param_names.append(tag_args)
            else:
                references.append((match.group(1), tag_args))
            continue

        errors.append(
            f"{location_desc}: Unapproved or malformed BBCode tag '{raw_tag}'."
        )

    while tag_stack:
        unclosed = tag_stack.pop()
        errors.append(
            f"{location_desc}: Unclosed formatting tag '[{unclosed}]' at end of documentation."
        )

    return DocumentationPayload(
        errors=errors, param_names=param_names, tags=found_tags, references=references
    )


def validate_docstring_text(text: Optional[str], field_name: str) -> Optional[str]:
    if not text:
        return text
    if RE_BANNED_FENCE.search(text):
        raise ValueError(f"{field_name} contains banned Markdown code fences (```).")
    if RE_DOXYGEN_TAG.search(text):
        raise ValueError(
            f"{field_name} contains banned Doxygen tags (@param/@return/@brief)."
        )

    payload = validate_and_tokenize_bbcode(text, field_name)
    if payload.errors:
        raise ValueError(f"{field_name} BBCode violation: {'; '.join(payload.errors)}")

    return text.strip()


class ParamDoc(BaseModel):
    name: str = Field(
        description="Exact parameter identifier from required_parameters."
    )
    description: str = Field(
        description="Single-line description of what the value means or which values are accepted."
    )

    @field_validator("name", mode="after")
    @classmethod
    def check_name(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", v):
            raise ValueError(f"Invalid parameter identifier: '{v}'")
        return v

    @field_validator("description", mode="after")
    @classmethod
    def check_description(cls, v: str) -> str:
        validated = validate_docstring_text(v, "Parameter description")
        if not validated or "\n" in validated or "\r" in validated:
            raise ValueError(
                "Parameter description must be a non-empty single line without line breaks."
            )
        return validated


class MemberDoc(BaseModel):
    name: str = Field(description="Exact name of the target public member.")
    summary: str = Field(
        description="Single-line concise description starting with an active verb."
    )
    description: Optional[str] = Field(
        default=None, description="Optional extended details."
    )
    # A required list, not a dict: Gemini's response schema cannot express maps
    # with arbitrary keys, so a Dict field always came back empty (#1055). It is
    # not Optional either: google-genai 0.8.0 drops the item schema of a nullable
    # array, which would leave Gemini guessing the entry shape again. It has no
    # default, so the schema Gemini receives marks it required and the model
    # cannot silently skip it.
    parameters: List[ParamDoc] = Field(
        description=(
            "One entry per parameter listed in required_parameters, in declaration order. "
            "Use an empty list when required_parameters is empty."
        ),
    )
    returns: Optional[str] = Field(
        default=None, description="Optional return value description."
    )

    @field_validator("name", mode="after")
    @classmethod
    def check_name(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", v):
            raise ValueError(f"Invalid member name identifier: '{v}'")
        return v

    @field_validator("summary", mode="after")
    @classmethod
    def check_summary(cls, v: str) -> str:
        validated = validate_docstring_text(v, "Summary")
        if not validated or "\n" in validated or "\r" in validated:
            raise ValueError(
                "Summary must be a single non-empty line without line breaks."
            )
        return validated

    @field_validator("description", mode="after")
    @classmethod
    def check_description(cls, v: Optional[str]) -> Optional[str]:
        return validate_docstring_text(v, "Description")

    @field_validator("returns", mode="after")
    @classmethod
    def check_returns(cls, v: Optional[str]) -> Optional[str]:
        validated = validate_docstring_text(v, "Returns")
        if validated and ("\n" in validated or "\r" in validated):
            raise ValueError(
                "Return description must be a single line without line breaks."
            )
        return validated

    @field_validator("parameters", mode="before")
    @classmethod
    def coerce_null_params(cls, v: Any) -> Any:
        """Treats an explicit null 'parameters' from the model as an empty list.

        A missing key still fails validation, and the retry loop reports it back.
        """
        return [] if v is None else v

    @field_validator("parameters", mode="after")
    @classmethod
    def check_params_unique(cls, v: List[ParamDoc]) -> List[ParamDoc]:
        names = [p.name for p in v]
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate parameter entries: {names}")
        return v

    @property
    def param_map(self) -> Dict[str, str]:
        """Parameter name -> description; empty when no parameters were returned."""
        return {p.name: p.description for p in self.parameters}


class FileDocumentationResponse(BaseModel):
    members: List[MemberDoc] = Field(
        description="Documentation entries for all requested members."
    )


# -----------------------------------------------------------------------------
# AST Traversal & Member Extraction
# -----------------------------------------------------------------------------
@dataclass
class MemberDeclaration:
    name: str
    kind: str
    decl_line: int
    insert_line: int
    params: List[str]
    context_snippet: str
    status: DocStatus = DocStatus.MISSING
    return_type: Optional[str] = None
    existing_doc_lines: List[str] = field(default_factory=list)
    detached_doc_indices: List[int] = field(default_factory=list)


def _actionable(declarations: List[MemberDeclaration]) -> List[MemberDeclaration]:
    """Returns declarations whose documentation needs to be generated."""
    return [
        declaration
        for declaration in declarations
        if declaration.status in (DocStatus.MISSING, DocStatus.NON_COMPLIANT)
    ]


MAX_CONTEXT_LINES = (
    200  # Whole function body; cap protects the prompt from huge functions
)
RE_RETURN_TYPE = re.compile(r"\)\s*->\s*([^:]+?)\s*:")


def extract_return_type(source_lines: List[str], decl_line: int) -> Optional[str]:
    """Returns the declared return type ('void', 'bool', ...) or None if untyped.

    Joins the signature lines until the one ending in ':' so wrapped signatures work.
    """
    header = ""
    for line in source_lines[decl_line - 1 : decl_line + 9]:
        header += line.strip() + " "
        if line.rstrip().endswith(":"):
            break
    match = RE_RETURN_TYPE.search(header)
    return match.group(1).strip() if match else None


def get_function_body_snippet(
    node: Tree, source_lines: List[str], insert_line: int, decl_line: int
) -> str:
    """Returns the function from its docs to its last code line.

    gdtoolkit's end_line can point at the next statement, so trailing blank lines,
    comments (the next member's ## docs) and unindented lines (the next declaration) are
    trimmed. Body lines are always indented. The model must see the whole body; a partial
    body made it trust stale comments over code it never saw (PR #1024).
    """
    end_line = getattr(getattr(node, "meta", None), "end_line", None) or decl_line + 15
    end_line = min(end_line, len(source_lines))
    while end_line > decl_line:
        line = source_lines[end_line - 1]
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and line[:1] in (" ", "\t"):
            break
        end_line -= 1
    end_line = min(end_line, insert_line + MAX_CONTEXT_LINES)
    return "".join(source_lines[insert_line - 1 : end_line])


def get_declaration_snippet(
    source_lines: List[str],
    start_line: int,
    decl_line: int,
    stmt_end_lines: Dict[int, int],
) -> str:
    """Returns a non-function declaration from start_line to its last line.

    Multi-line constants, enums and properties with set/get blocks are sent
    whole, so the model sees values and accessors, not just the first line.
    Capped at MAX_CONTEXT_LINES like function bodies.
    """
    end_line = stmt_end_lines.get(decl_line, decl_line)
    end_line = min(max(end_line, decl_line), decl_line + MAX_CONTEXT_LINES)
    return "".join(source_lines[start_line - 1 : end_line])


def get_first_token_line(node: Any) -> Optional[int]:
    if isinstance(node, Token):
        return node.line
    if isinstance(node, Tree):
        if hasattr(node, "meta") and hasattr(node.meta, "line"):
            return node.meta.line
        for child in node.children:
            line = get_first_token_line(child)
            if line is not None:
                return line
    return None


def extract_annotation_name(anno_node: Tree) -> Optional[str]:
    for child in anno_node.children:
        if isinstance(child, Token) and child.type == "NAME":
            return str(child.value).lstrip("@")
    return None


def extract_func_name(func_node: Tree) -> Optional[str]:
    """Unwraps static_func_def -> func_def -> func_header to locate the function identifier."""
    target_def = func_node
    if target_def.data == "static_func_def":
        if not target_def.children or not isinstance(target_def.children[0], Tree):
            return None
        target_def = target_def.children[0]

    if not isinstance(target_def, Tree) or target_def.data != "func_def":
        return None

    func_header = None
    for child in target_def.children:
        if isinstance(child, Tree) and child.data == "func_header":
            func_header = child
            break

    if not func_header:
        if target_def.children and isinstance(target_def.children[0], Tree):
            func_header = target_def.children[0]
        else:
            return None

    for child in func_header.children:
        if isinstance(child, Token) and child.type == "NAME":
            return str(child.value)

    return None


def map_inline_annotations(statements: List[Any]) -> Dict[int, List[str]]:
    """Maps id() of each top-level declaration to its inline annotation names.

    gdtoolkit emits `@export var a` as an annotation statement followed by the
    declaration, in source order. An annotation is inline when the next
    declaration starts on its line, and it belongs to that declaration only:
    in `@export var a: int = 1; var b: int = 2`, b is not exported.
    """
    inline: Dict[int, List[str]] = {}
    pending: List[Tuple[int, str]] = []
    for stmt in statements:
        if not isinstance(stmt, Tree):
            continue
        line = get_first_token_line(stmt)
        if stmt.data == "annotation":
            name = extract_annotation_name(stmt)
            if line and name:
                pending.append((line, name))
            continue
        inline[id(stmt)] = [n for l, n in pending if l == line]
        pending = []
    return inline


def _declared_name(stmt_node: Tree) -> Optional[str]:
    """Returns the identifier declared by a var/const/enum statement.

    gdtoolkit wraps the identifier in a variant rule (``const_typed_assigned``,
    ``class_var_typed_assgnd``, ``enum_named``, ...), so the NAME token sits one
    level below the statement node. A direct NAME child is still accepted.
    Annotation children are skipped so ``@export`` is never read as the name.
    Anonymous enums (``enum { A, B }``) have no name and return None.
    """
    for child in stmt_node.children:
        if isinstance(child, Token) and child.type == "NAME":
            return str(child.value)
        if isinstance(child, Tree) and child.data != "annotation":
            for sub in child.children:
                if isinstance(sub, Token) and sub.type == "NAME":
                    return str(sub.value)
            return None
    return None


def extract_var_name(var_node: Tree) -> Optional[str]:
    return _declared_name(var_node)


def extract_signal_name(signal_node: Tree) -> Optional[str]:
    for child in signal_node.children:
        if isinstance(child, Token) and child.type == "NAME":
            return str(child.value)
    return None


def extract_const_name(const_node: Tree) -> Optional[str]:
    return _declared_name(const_node)


def extract_enum_name(enum_node: Tree) -> Optional[str]:
    return _declared_name(enum_node)


FUNC_ARG_RULES: Set[str] = {"func_arg_regular", "func_arg_typed", "func_arg_inf"}


def _first_name_token(node: Tree) -> Optional[str]:
    for child in node.children:
        if isinstance(child, Token) and child.type == "NAME":
            return str(child.value)
    return None


def extract_parameters_from_ast(func_node: Tree) -> Tuple[List[str], bool]:
    """
    Extracts the declared parameter identifiers of a function, in source order.

    Only the direct children of the function's own func_header > func_args node are
    inspected. Walking the whole subtree (iter_subtrees) would also collect the
    arguments of lambdas in the function body, e.g. the 'id' in
    `arr.filter(func(id: String) -> bool: ...)`, and would return them bottom-up.
    """
    target_def = func_node
    if target_def.data == "static_func_def":
        if not target_def.children or not isinstance(target_def.children[0], Tree):
            return [], False
        target_def = target_def.children[0]

    func_header = next(
        (
            c
            for c in target_def.children
            if isinstance(c, Tree) and c.data == "func_header"
        ),
        None,
    )
    if func_header is None:
        return [], False

    func_args = next(
        (
            c
            for c in func_header.children
            if isinstance(c, Tree) and c.data == "func_args"
        ),
        None,
    )
    if func_args is None:
        return [], True  # Parameterless function

    params: List[str] = []
    for arg in func_args.children:
        if not isinstance(arg, Tree):
            continue
        node = arg
        if node.data == "func_arg_variadic":
            # `...rest` wraps a regular/typed arg node; the name may also sit directly on it.
            name = _first_name_token(node)
            if name is None:
                inner = next((c for c in node.children if isinstance(c, Tree)), None)
                if inner is None or inner.data not in FUNC_ARG_RULES:
                    return [], False
                node = inner
            else:
                params.append(name)
                continue
        if node.data not in FUNC_ARG_RULES:
            return [], False
        name = _first_name_token(node)
        if name is None:
            return [], False
        params.append(name)

    return params, True


def extract_signal_parameters_from_ast(sig_node: Tree) -> List[str]:
    params = []
    signal_arg_rules: Set[str] = {"signal_arg_regular", "signal_arg_typed"}
    for subtree in sig_node.iter_subtrees():
        if subtree.data in signal_arg_rules:
            for child in subtree.children:
                if isinstance(child, Token) and child.type == "NAME":
                    params.append(str(child.value))
                    break
    return params


def get_top_level_statements(ast: Tree) -> List[Any]:
    """Extraction of top-level class body statements with safe fallback for script layouts."""
    if ast.data == "class_body":
        return ast.children
    if ast.data == "start":
        for child in ast.children:
            if isinstance(child, Tree) and child.data == "class_body":
                return child.children
        # Safe fallback with explicit diagnostic logging instead of silent failure
        print(
            f"[WARNING] Unrecognized AST root layout; falling back to direct children extraction."
        )
        return [c for c in ast.children if isinstance(c, Tree)]

    print(f"[FAIL-CLOSED] Unknown AST root type: {ast.data}")
    sys.exit(1)


def resolve_declaration_block(
    decl_line: int,
    source_lines: List[str],
    anno_map: Dict[int, List[str]],
) -> Tuple[int, List[str], List[int]]:
    """
    Resolves the contiguous annotation block, insertion anchor, and docstrings.
    Returns: (insert_line, existing_doc_lines, detached_doc_indices)
    """
    curr = decl_line - 1
    contiguous_lines: List[int] = []

    while curr > 0:
        line_str = source_lines[curr - 1].strip()
        if line_str == "":
            break  # Blank line strictly terminates the contiguous block
        if curr in anno_map or line_str.startswith("#"):
            contiguous_lines.append(curr)
            curr -= 1
        else:
            break

    member_annos = [l for l in contiguous_lines if l in anno_map]
    detached_indices: List[int] = []

    if member_annos:
        earliest_anno = min(member_annos)
        for mid in range(earliest_anno + 1, decl_line):
            if RE_DOC_LINE.match(source_lines[mid - 1]):
                detached_indices.append(mid - 1)

        block_top = earliest_anno
        while block_top > 1:
            line_above = source_lines[block_top - 2].strip()
            if line_above.startswith("#") and not RE_DOC_LINE.match(
                source_lines[block_top - 2]
            ):
                block_top -= 1
            else:
                break
        insert_line = block_top
    else:
        insert_line = decl_line

    doc_lines: List[str] = []
    idx = insert_line - 2
    while idx >= 0 and RE_DOC_LINE.match(source_lines[idx]):
        doc_lines.insert(0, source_lines[idx])
        idx -= 1

    return insert_line, doc_lines, detached_indices


def parse_declarations_from_ast(source: str) -> Tuple[List[MemberDeclaration], bool]:
    try:
        ast = gdparser.parse(source, gather_metadata=True)
        statements = get_top_level_statements(ast)
    except Exception as e:
        print(f"[FAIL-CLOSED] GDScript AST parse error: {e}")
        return [], False

    declarations: List[MemberDeclaration] = []
    raw_source_lines = source.splitlines(keepends=True)
    source_lines = mask_strings(raw_source_lines)

    anno_map: Dict[int, List[str]] = {}
    for anno_node in ast.find_data("annotation"):
        line = get_first_token_line(anno_node)
        anno_name = extract_annotation_name(anno_node)
        if line and anno_name and anno_name not in STANDALONE_ANNOTATIONS:
            anno_map.setdefault(line, []).append(anno_name)

    # An annotation on the same line as a top-level declaration is that
    # declaration's inline annotation (`@export var a`). It is not a standalone
    # annotation line above the next declaration, so it must not join that
    # declaration's block (it would read `a`'s docs and insert above `a`).
    stmt_lines: Set[int] = set()
    # Last line of the statements starting on each line. A property with a
    # set/get block is a `class_var_stmt` plus a `property_body_def` that both
    # start on the var's line, so the snippet must run to the later end.
    stmt_end_lines: Dict[int, int] = {}
    for stmt in statements:
        if isinstance(stmt, Tree) and stmt.data != "annotation":
            stmt_line = get_first_token_line(stmt)
            if stmt_line:
                stmt_lines.add(stmt_line)
                end_line = getattr(stmt.meta, "end_line", None) or stmt_line
                stmt_end_lines[stmt_line] = max(
                    stmt_end_lines.get(stmt_line, stmt_line), end_line
                )
    inline_annos_by_stmt = map_inline_annotations(statements)
    anno_map = {l: n for l, n in anno_map.items() if l not in stmt_lines}

    for node in statements:
        if not isinstance(node, Tree):
            continue

        # 1. Functions (regular and static)
        if node.data in ("func_def", "static_func_def"):
            func_name = extract_func_name(node)
            if not func_name or func_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                return [], False

            params, ok = extract_parameters_from_ast(node)
            insert_line, docs, detached = resolve_declaration_block(
                decl_line, source_lines, anno_map
            )

            decl = MemberDeclaration(
                name=func_name,
                kind="function",
                decl_line=decl_line,
                insert_line=insert_line,
                params=params,
                context_snippet=get_function_body_snippet(
                    node, raw_source_lines, insert_line, decl_line
                ),
                return_type=extract_return_type(source_lines, decl_line),
                existing_doc_lines=docs,
                detached_doc_indices=detached,
            )
            if not ok:
                decl.status = DocStatus.AMBIGUOUS
            declarations.append(decl)

        # 2. Exported Variables (@export)
        elif node.data == "class_var_stmt":
            var_name = extract_var_name(node)
            if not var_name or var_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                return [], False

            insert_line, docs, detached = resolve_declaration_block(
                decl_line, source_lines, anno_map
            )

            # Standalone annotation lines above the var, plus an inline
            # `@export var x` (gdtoolkit emits it as its own statement on the
            # var's line and it is not a child of the var node).
            member_anno_names = [
                name
                for l in range(insert_line, decl_line)
                for name in anno_map.get(l, [])
            ] + inline_annos_by_stmt.get(id(node), [])
            is_export = any(
                name in PROPERTY_EXPORT_ANNOTATIONS for name in member_anno_names
            )

            if not is_export:
                for child in node.children:
                    if isinstance(child, Tree) and child.data == "annotation":
                        child_name = extract_annotation_name(child)
                        if child_name in PROPERTY_EXPORT_ANNOTATIONS:
                            is_export = True

            if not is_export:
                continue

            declarations.append(
                MemberDeclaration(
                    name=var_name,
                    kind="export",
                    decl_line=decl_line,
                    insert_line=insert_line,
                    params=[],
                    context_snippet=get_declaration_snippet(
                        raw_source_lines, insert_line, decl_line, stmt_end_lines
                    ),
                    existing_doc_lines=docs,
                    detached_doc_indices=detached,
                )
            )

        # 3. Signals
        elif node.data == "signal_stmt":
            sig_name = extract_signal_name(node)
            if not sig_name or sig_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                return [], False

            sig_params = extract_signal_parameters_from_ast(node)
            insert_line, docs, detached = resolve_declaration_block(
                decl_line, source_lines, anno_map
            )

            declarations.append(
                MemberDeclaration(
                    name=sig_name,
                    kind="signal",
                    decl_line=decl_line,
                    insert_line=insert_line,
                    params=sig_params,
                    context_snippet=get_declaration_snippet(
                        raw_source_lines, decl_line, decl_line, stmt_end_lines
                    ),
                    existing_doc_lines=docs,
                    detached_doc_indices=detached,
                )
            )

        # 4. Public Constants
        elif node.data == "const_stmt":
            const_name = extract_const_name(node)
            if not const_name or const_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                return [], False

            insert_line, docs, detached = resolve_declaration_block(
                decl_line, source_lines, anno_map
            )

            declarations.append(
                MemberDeclaration(
                    name=const_name,
                    kind="constant",
                    decl_line=decl_line,
                    insert_line=insert_line,
                    params=[],
                    context_snippet=get_declaration_snippet(
                        raw_source_lines, decl_line, decl_line, stmt_end_lines
                    ),
                    existing_doc_lines=docs,
                    detached_doc_indices=detached,
                )
            )

        # 5. Public Enums
        elif node.data == "enum_stmt":
            enum_name = extract_enum_name(node)
            if not enum_name or enum_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                return [], False

            insert_line, docs, detached = resolve_declaration_block(
                decl_line, source_lines, anno_map
            )

            declarations.append(
                MemberDeclaration(
                    name=enum_name,
                    kind="enum",
                    decl_line=decl_line,
                    insert_line=insert_line,
                    params=[],
                    context_snippet=get_declaration_snippet(
                        raw_source_lines, decl_line, decl_line, stmt_end_lines
                    ),
                    existing_doc_lines=docs,
                    detached_doc_indices=detached,
                )
            )

    return declarations, True


# -----------------------------------------------------------------------------
# Classification Engine
# -----------------------------------------------------------------------------
RE_DOUBLE_RETURNS = re.compile(r"^\s*##\s*Returns?\b\s*:?\s*Returns?\b", re.IGNORECASE)
RE_RETURNS_DOC_LINE = re.compile(r"^\s*##\s*Returns?\b", re.IGNORECASE)
RE_PARAM_DOC_LINE = re.compile(r"^\s*##\s*\[param\s+(\w+)\]\s*:\s*(.*)$")


def has_doc_quality_defects(decl: MemberDeclaration) -> bool:
    """Mirrors validate_gdscript_docs.check_function_doc_quality (keep in sync).

    Defective docstrings are regenerated instead of failing the validator later.
    """
    if decl.kind != "function":
        return False
    for line in decl.existing_doc_lines:
        if RE_DOUBLE_RETURNS.match(line):
            return True
        if RE_RETURNS_DOC_LINE.match(line) and decl.return_type == "void":
            return True
        param_match = RE_PARAM_DOC_LINE.match(line)
        if param_match:
            name, desc = param_match.group(1), param_match.group(2).strip().rstrip(".")
            if desc.lower() in (
                f"the {name} parameter".lower(),
                f"the {name}".lower(),
                "",
            ):
                return True
    return False


def classify_member(decl: MemberDeclaration) -> None:
    """Classifies a member into COMPLIANT, MISSING, NON_COMPLIANT, or AMBIGUOUS."""
    if decl.status == DocStatus.AMBIGUOUS:
        return

    if decl.detached_doc_indices:
        decl.status = DocStatus.AMBIGUOUS
        return

    if not decl.existing_doc_lines:
        decl.status = DocStatus.MISSING
        return

    # The contract validator bans these tags outright. Regenerating the member is
    # safer than migrating it: a migrated `@return` on a void function, or an
    # `@param` beside an existing `[param]`, would still fail the validator.
    if any(RE_DOXYGEN_TAG.search(line) for line in decl.existing_doc_lines):
        decl.status = DocStatus.NON_COMPLIANT
        return

    # Sphinx tags render as plain text, and the validator bans them too.
    if any(RE_SPHINX_TAG.match(line) for line in decl.existing_doc_lines):
        decl.status = DocStatus.NON_COMPLIANT
        return

    raw_payload = normalize_doc_payload(decl.existing_doc_lines)
    payload = validate_and_tokenize_bbcode(raw_payload, f"Docstring for '{decl.name}'")
    if payload.errors:
        decl.status = DocStatus.NON_COMPLIANT
        return

    if len(payload.param_names) != len(set(payload.param_names)):
        decl.status = DocStatus.NON_COMPLIANT
        return

    if set(payload.param_names) != set(decl.params):
        decl.status = DocStatus.NON_COMPLIANT
        return

    if has_doc_quality_defects(decl):
        decl.status = DocStatus.NON_COMPLIANT
        return

    decl.status = DocStatus.COMPLIANT


# -----------------------------------------------------------------------------
# Formatting & Invariants
# -----------------------------------------------------------------------------
RE_LEADING_RETURNS = re.compile(r"^(?:returns?\b\s*:?\s*)+", re.IGNORECASE)


def format_doc_lines(doc: MemberDoc, decl: MemberDeclaration, indent: str) -> List[str]:
    max_width = 95  # Strict margin under gdlint's 100 character limit
    prefix = f"{indent}## "
    subsequent_prefix = f"{indent}## "

    lines: List[str] = []

    # 1. Summary
    wrapped_summary = textwrap.wrap(
        doc.summary.strip(),
        width=max_width,
        initial_indent=prefix,
        subsequent_indent=subsequent_prefix,
    )
    for line in wrapped_summary:
        lines.append(f"{line}\n")

    # 2. Extended Description
    if doc.description and doc.description.strip():
        lines.append(f"{indent}##\n")
        for para in doc.description.strip().splitlines():
            if not para.strip():
                lines.append(f"{indent}##\n")
                continue
            wrapped_desc = textwrap.wrap(
                para.strip(),
                width=max_width,
                initial_indent=prefix,
                subsequent_indent=subsequent_prefix,
            )
            for line in wrapped_desc:
                lines.append(f"{line}\n")

    # 3. Parameters
    param_map = doc.param_map
    if param_map and decl.kind in ("function", "signal"):
        lines.append(f"{indent}##\n")
        for p_name in decl.params:
            if p_name in param_map:
                p_desc = param_map[p_name].strip()
                param_prefix = f"{indent}## [param {p_name}]: "
                wrapped_param = textwrap.wrap(
                    p_desc,
                    width=max_width,
                    initial_indent=param_prefix,
                    subsequent_indent=subsequent_prefix,
                )
                for line in wrapped_param:
                    lines.append(f"{line}\n")

    # 4. Returns (never for void; strip a duplicated leading 'Returns' from the model)
    is_void = (decl.return_type or "").strip() == "void"
    if doc.returns and doc.returns.strip() and decl.kind == "function" and not is_void:
        ret_desc = RE_LEADING_RETURNS.sub("", doc.returns.strip())
        ret_prefix = f"{indent}## Returns "
        wrapped_ret = textwrap.wrap(
            ret_desc,
            width=max_width,
            initial_indent=ret_prefix,
            subsequent_indent=subsequent_prefix,
        )
        for line in wrapped_ret:
            lines.append(f"{line}\n")

    return lines


def compute_non_doc_bytes_sha256(source: str) -> str:
    """Computes exact SHA-256 over non-documentation UTF-8 byte stream."""
    raw_lines = source.splitlines(keepends=True)
    non_doc_bytes = b"".join(
        line.encode("utf-8")
        for line, seen in zip(raw_lines, mask_strings(raw_lines))
        if not RE_DOC_LINE.match(seen)
    )
    return hashlib.sha256(non_doc_bytes).hexdigest()


def verify_modification_allowlist(original: str, proposed: str) -> bool:
    """Rejects any modifications or deletions to lines that do not match RE_DOC_LINE."""
    diff = difflib.ndiff(
        mask_strings(original.splitlines(keepends=True)),
        mask_strings(proposed.splitlines(keepends=True)),
    )
    for line in diff:
        code = line[0]
        content = line[2:]
        if code in ("+", "-") and not RE_DOC_LINE.match(content):
            return False
    return True


# -----------------------------------------------------------------------------
# Legacy Doxygen Migration
# -----------------------------------------------------------------------------
# validate_gdscript_docs.py bans @param/@return/@brief on EVERY `##` line of a modified
# file, but the generator only regenerates public members. A touched file that still
# carried legacy tags on private members (e.g. player.gd `_ready`, `_on_fuel_changed`)
# failed the validator every run. Those lines are rewritten deterministically here,
# without Gemini, so the generator's output matches the validator's whole-file scope.
# Public members with legacy tags are NON_COMPLIANT (classify_member) and regenerated,
# so in practice only private members' doc blocks reach this migration.
LEGACY_DOC_MAX_WIDTH = 95  # Same margin as format_doc_lines (gdlint limit is 100)
RE_LEGACY_PARAM = re.compile(
    r"^([ \t]*)##[ \t]*@param[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*:?[ \t]*(.*?)[ \t]*$"
)
RE_LEGACY_RETURN = re.compile(r"^([ \t]*)##[ \t]*@return\b[ \t]*:?[ \t]*(.*?)[ \t]*$")
RE_LEGACY_BRIEF = re.compile(r"^([ \t]*)##[ \t]*@brief\b[ \t]*:?[ \t]*(.*?)[ \t]*$")
RE_VOID_RETURN_TEXT = re.compile(r"^void\b[ \t.]*$", re.IGNORECASE)
RE_NATIVE_PARAM_TAG = re.compile(r"\[param[ \t]+([A-Za-z_][A-Za-z0-9_]*)\]")
RE_STANDALONE_ANNOTATION = re.compile(r"^[ \t]*@[A-Za-z_]\w*(?:\(.*\))?[ \t]*$")
RE_FUNC_START = re.compile(r"^[ \t]*(?:static[ \t]+)?func\b")


def _wrap_doc_line(
    indent: str, lead: str, text: str, eol: str, newline: str
) -> List[str]:
    """Wraps text as GDScript doc lines with a target width of 95 columns.

    Preserves indent on each line and adds lead only to the first. Every line but
    the last ends with newline; the last keeps eol, the source line's own ending
    (empty on a final line without one), so wrapped lines never run together.
    Empty or whitespace-only text returns an empty list.
    """
    wrapped = textwrap.wrap(
        text,
        width=LEGACY_DOC_MAX_WIDTH,
        initial_indent=f"{indent}## {lead}",
        subsequent_indent=f"{indent}## ",
    )
    return [
        f"{line}{eol if i == len(wrapped) - 1 else newline}"
        for i, line in enumerate(wrapped)
    ]


def _doc_block_target_index(lines: List[str], after: int) -> Optional[int]:
    """Returns the index of the first line after a doc block that is not a
    standalone annotation, or None when the block ends the file.
    """
    for index in range(after, len(lines)):
        if not RE_STANDALONE_ANNOTATION.match(lines[index].rstrip("\r\n")):
            return index
    return None


def _documents_void_function(lines: List[str], block_end: int) -> bool:
    """True when the doc block ending at block_end documents a `-> void` function.

    Uses extract_return_type, which joins wrapped signature lines, so a signature
    whose `-> void:` sits on a later line is still recognised (CodeRabbit, #1087).
    """
    target = _doc_block_target_index(lines, block_end)
    return (
        target is not None
        and RE_FUNC_START.match(lines[target]) is not None
        and extract_return_type(lines, target + 1) == "void"
    )


def migrate_legacy_doxygen(source: str) -> Tuple[str, List[Tuple[int, str]]]:
    """Rewrites legacy Doxygen doc lines to Native BBCode.

    - `## @param name: desc` -> `## [param name]: desc`, or removed when the same
      doc block already has `[param name]` (no duplicate tags)
    - `## @return: void` / bare `## @return` -> line removed
    - `## @return: text` -> `## Returns text`, or removed when the documented
      declaration is a `-> void` function
    - `## @brief text` -> `## text` (removed when empty)

    Returns the migrated source and (1-based input line number, stripped line text)
    pairs for tagged doc lines that could not be migrated safely (tag mid-sentence,
    @param without a description). Those lines remain unchanged in the result.
    Only `##` lines are touched, so the non-doc byte integrity guards still hold.
    """
    lines = source.splitlines(keepends=True)
    view = mask_strings(lines)
    newline = "\r\n" if "\r\n" in source else "\n"
    out: List[str] = []
    unmigrated: List[Tuple[int, str]] = []
    idx = 0
    while idx < len(lines):
        if not RE_DOC_LINE.match(view[idx].rstrip("\r\n")):
            out.append(lines[idx])
            idx += 1
            continue

        # One doc block: consecutive `##` lines and the declaration they document
        block_end = idx
        while block_end < len(lines) and RE_DOC_LINE.match(
            view[block_end].rstrip("\r\n")
        ):
            block_end += 1
        documents_void = _documents_void_function(lines, block_end)
        seen_params = {
            name
            for line in lines[idx:block_end]
            if not RE_DOXYGEN_TAG.search(line)
            for name in RE_NATIVE_PARAM_TAG.findall(line)
        }

        for line_no in range(idx, block_end):
            line = lines[line_no]
            body = line.rstrip("\r\n")
            eol = line[len(body) :]
            if not RE_DOXYGEN_TAG.search(body):
                out.append(line)
                continue

            m = RE_LEGACY_PARAM.match(body)
            if m and m.group(3) and not RE_DOXYGEN_TAG.search(m.group(3)):
                indent, name, desc = m.groups()
                if name not in seen_params:
                    seen_params.add(name)
                    out.extend(
                        _wrap_doc_line(indent, f"[param {name}]: ", desc, eol, newline)
                    )
                continue

            m = RE_LEGACY_RETURN.match(body)
            if m and not RE_DOXYGEN_TAG.search(m.group(2)):
                indent, text = m.groups()
                text = RE_LEADING_RETURNS.sub("", text).strip()
                if documents_void or not text or RE_VOID_RETURN_TEXT.match(text):
                    continue
                out.extend(_wrap_doc_line(indent, "Returns ", text, eol, newline))
                continue

            m = RE_LEGACY_BRIEF.match(body)
            if m and not RE_DOXYGEN_TAG.search(m.group(2)):
                indent, text = m.groups()
                if text:
                    out.extend(_wrap_doc_line(indent, "", text, eol, newline))
                continue

            unmigrated.append((line_no + 1, body.strip()))
            out.append(line)
        idx = block_end
    return "".join(out), unmigrated


# -----------------------------------------------------------------------------
# Gemini Query
# -----------------------------------------------------------------------------


def find_incomplete_parameters(
    members: List[MemberDoc], target_by_name: Dict[str, MemberDeclaration]
) -> List[str]:
    """Lists 'member.param' entries the model left out or filled with a placeholder.

    These used to be back-filled with "The <name> parameter.", which the quality check in
    classify_member rejects after injection. Treating them as a failed response makes the
    retry loop ask Gemini again instead of aborting the whole run. Empty descriptions are
    already rejected by ParamDoc validation (#1055).
    """
    incomplete: List[str] = []
    for m in members:
        target = target_by_name.get(m.name)
        if target is None or target.kind not in ("function", "signal"):
            continue
        given = m.param_map
        for p_name in target.params:
            desc = (given.get(p_name) or "").strip().rstrip(".").lower()
            if desc in ("", f"the {p_name} parameter".lower(), f"the {p_name}".lower()):
                incomplete.append(f"{m.name}.{p_name}")
    return incomplete


def find_unexpected_parameters(
    members: List[MemberDoc], target_by_name: Dict[str, MemberDeclaration]
) -> List[str]:
    """Lists 'member.param' entries for parameters the target does not declare.

    Constants, exports and enums take no parameters, so any entry on them is unexpected.
    """
    unexpected: List[str] = []
    for m in members:
        target = target_by_name.get(m.name)
        if target is None:
            continue
        allowed = set(target.params) if target.kind in ("function", "signal") else set()
        for p_name in m.param_map:
            if p_name not in allowed:
                unexpected.append(f"{m.name}.{p_name}")
    return unexpected


def strip_gdscript_comments(source: str, keep_strings: bool = True) -> str:
    """Returns GDScript source with every '#' comment removed.

    A '#' starts a comment only outside a string literal, so a color such as
    "#ff0000" stays code, while an inline comment after code is removed with the
    rest of its line. Handles single, double and triple quotes and backslash
    escapes. The &"..." (StringName) and ^"..." (NodePath) prefixes need no case:
    they are ordinary characters before an ordinary quote. With keep_strings False,
    string contents are removed too (the quotes and newlines stay).
    """
    out: List[str] = []
    quote = ""  # Delimiter of the open string: ', ", ''' or """; "" outside one.
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        if quote:
            if ch == "\\":
                if keep_strings:
                    out.append(source[i : i + 2])
                i += 2
            elif source.startswith(quote, i):
                out.append(quote)
                i += len(quote)
                quote = ""
            else:
                if ch == "\n" and len(quote) == 1:
                    quote = ""  # Unterminated one-line string: stop at the line end.
                if keep_strings or ch == "\n":
                    out.append(ch)
                i += 1
        elif ch == "#":
            end = source.find("\n", i)
            if end == -1:
                break
            i = end  # Keep the newline itself.
        elif ch in "\"'":
            quote = ch * 3 if source.startswith(ch * 3, i) else ch
            out.append(quote)
            i += len(quote)
        else:
            out.append(ch)
            i += 1
    return "".join(out)


# A name used in this file's code: not after a '.', except after self. or super.
# (other.name is a member of another object). The lookbehind also skips the
# exponent of a float such as 1.5e3.
RE_SELF_ACCESS = re.compile(r"\b(?:self|super)[ \t]*\.[ \t]*")
RE_LOCAL_NAME = re.compile(r"(?<![\w.])[A-Za-z_][A-Za-z0-9_]*")
RE_LOCAL_SCOPE_DECL = re.compile(
    r"^[ \t]*(?:class_name|class|enum)[ \t]+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE
)


def code_names_in(source: str) -> Set[str]:
    """Names this file's own code uses or declares, for the stale-reference check.

    Comments and string contents are left out, and so is a name after a '.'
    (another object's member) unless it follows self. or super.
    """
    code = strip_gdscript_comments(source, keep_strings=False)
    return set(RE_LOCAL_NAME.findall(RE_SELF_ACCESS.sub("", code)))


def local_scope_names(source: str) -> Set[str]:
    """The file's own class_name and its inner class and named enum names.

    A reference qualified with one of these ([constant MyEnum.VALUE]) points into
    this file, so it can be checked like an unqualified one.
    """
    code = strip_gdscript_comments(source, keep_strings=False)
    return set(RE_LOCAL_SCOPE_DECL.findall(code))


def _semantic_refs(text: str) -> Dict[Tuple[str, str], Tuple[str, int]]:
    """Maps each semantic reference in text to its first spelling and its count.

    The references are the ones validate_and_tokenize_bbcode() accepts, read at its
    own token boundaries (CodeRabbit, #1287), so this check and the validator never
    disagree on what is a link:
    - The tag kind matches in any case; the target keeps its case, since GDScript
      names are case-sensitive.
    - Any whitespace may separate them or come before the "]", a line break
      included: format_doc_lines() wraps at spaces, and the target is stripped.
    - Text inside [code]...[/code] is a literal example, not a link. An unclosed
      [code] hides the rest of the text, as the tokenizer stops there.
    - A target that breaks its tag's grammar in SEMANTIC_TAG_RULES, such as
      [method OtherResource..save], is not a link, so a docstring may fix or drop it.
    - Text is never joined across a code span or another token: in
      [method save_input_[code]x[/code]mappings], the method target is
      "save_input_[code", which is not valid, so there is no link at all.

    The key is (kind in lowercase, target as written), so [METHOD foo] and
    [method foo] are the same reference and [method Foo] is a different one.
    """
    refs: Dict[Tuple[str, str], Tuple[str, int]] = {}
    for kind, ref in validate_and_tokenize_bbcode(text, "references").references:
        key = (kind.lower(), ref)
        spelling, count = refs.get(key, (f"[{kind} {ref}]", 0))
        refs[key] = (spelling, count + 1)
    return refs


def declaration_indent(source_lines: List[str], decl: MemberDeclaration) -> str:
    """Returns the indentation of decl's declaration line, which its docstring gets.

    prepare_file_change() writes the docstring with it and _member_doc_text() checks
    it with it, so both wrap the text the same way.
    """
    line = source_lines[decl.insert_line - 1]
    return line[: len(line) - len(line.lstrip())]


def _member_doc_text(doc: MemberDoc, decl: MemberDeclaration, indent: str = "") -> str:
    """Returns the text of a generated docstring as it will be written.

    Built from format_doc_lines(), so a field it leaves out doesn't count: returns
    on a void function or on a non-function, and parameter entries on a member that
    takes no parameters. A reference Gemini puts only there would be lost.
    indent is the declaration's indentation (see declaration_indent()): it shortens
    every doc line, so a word that fits at the top level can be split mid-word in an
    inner class (Qodo, #1287), and a reference split that way is lost too.
    """
    return normalize_doc_payload(format_doc_lines(doc, decl, indent))


def find_dropped_references(
    members: List[MemberDoc],
    target_by_name: Dict[str, MemberDeclaration],
    file_source: Optional[str] = None,
) -> List[str]:
    """Lists valid BBCode references that a regenerated docstring dropped.

    A member is regenerated as a whole even when only one tag breaks the contract,
    and Gemini then tends to rewrite every reference as plain text (PR #1285 turned
    [method save_input_mappings] and [signal bindings_changed] into plain words).
    Every [method], [signal], [member], [constant] and [enum] reference in the old
    docstring must survive, with one exception (prompt rule 10: stale comments):
    when file_source is given, a reference into this file may be dropped once its
    target name no longer appears in the file's code (see code_names_in(); names in
    comments, strings and other objects' members don't count). A reference into this
    file is an unqualified one, or one qualified with the file's own class_name,
    inner class or enum. Any other qualified reference ([method Settings.save])
    points into another file this check can't see, so it must always survive.
    Without file_source every reference must survive. file_source also gives each
    declaration's indentation, so the new docstring is wrapped as it will be written.

    The tag kind is compared in any case, as the validator accepts it ([METHOD x]
    survives as [method x]); the target must match exactly. A dropped reference is
    reported as it was written in the old docstring.

    Each copy counts: a docstring that links the same target twice (once in the
    description, once in a parameter line) must keep both. Losing some copies is
    reported as "[member x] (kept 1 of 2)".
    """
    code_names: Optional[Set[str]] = None
    local_scopes: Set[str] = set()
    source_lines: List[str] = []
    if file_source is not None:
        code_names = code_names_in(file_source)
        local_scopes = local_scope_names(file_source)
        source_lines = file_source.splitlines(keepends=True)

    dropped: List[str] = []
    for m in members:
        target = target_by_name.get(m.name)
        if target is None or not target.existing_doc_lines:
            continue
        old_refs = _semantic_refs(normalize_doc_payload(target.existing_doc_lines))
        indent = declaration_indent(source_lines, target) if source_lines else ""
        new_refs = _semantic_refs(_member_doc_text(m, target, indent))
        for key in sorted(old_refs):
            spelling, old_count = old_refs[key]
            new_count = new_refs.get(key, ("", 0))[1]
            if new_count >= old_count:
                continue
            if code_names is not None and _is_stale_local_ref(
                key[1], code_names, local_scopes
            ):
                continue
            kept = f" (kept {new_count} of {old_count})" if new_count else ""
            dropped.append(f"{m.name}: {spelling}{kept}")
    return dropped


def _is_stale_local_ref(ref: str, code_names: Set[str], local_scopes: Set[str]) -> bool:
    """True when ref points into this file and its target is gone from the code.

    A reference qualified with anything but a local scope points into another
    file and is never stale here.
    """
    qualifier, _, name = ref.rpartition(".")
    if qualifier and qualifier.split(".", 1)[0] not in local_scopes:
        return False
    return name not in code_names


def find_response_problems(
    members: List[MemberDoc],
    requested_names: Set[str],
    target_by_name: Dict[str, MemberDeclaration],
    file_source: Optional[str] = None,
) -> List[str]:
    """Describes everything wrong with a schema-valid response, for retry feedback.

    Each problem is something Gemini can fix on the next attempt, so it is fed back
    instead of aborting the run. Extra unrequested members are filtered out later and
    are not reported.
    """
    problems: List[str] = []
    missing_members = sorted(requested_names - {m.name for m in members})
    if missing_members:
        problems.append(
            f"Missing documentation for requested members: {missing_members}"
        )
    relevant = [m for m in members if m.name in requested_names]
    incomplete = find_incomplete_parameters(relevant, target_by_name)
    if incomplete:
        problems.append(f"Missing or placeholder parameter descriptions: {incomplete}")
    unexpected = find_unexpected_parameters(relevant, target_by_name)
    if unexpected:
        problems.append(
            f"Parameters not declared in the signature (remove them): {unexpected}"
        )
    dropped = find_dropped_references(relevant, target_by_name, file_source)
    if dropped:
        problems.append(
            "Existing BBCode references were dropped (keep each one exactly as "
            f"written): {dropped}"
        )
    return problems


def query_gemini_for_docs(
    client: genai.Client,
    file_path: Path,
    targets: List[MemberDeclaration],
    file_source: Optional[str] = None,
) -> Dict[str, MemberDoc]:
    target_names = [t.name for t in targets]
    if len(target_names) != len(set(target_names)):
        print(
            f"[FAIL-CLOSED] Duplicate target member names in {file_path.name}: {target_names}",
            flush=True,
        )
        sys.exit(1)

    target_by_name = {t.name: t for t in targets}
    doc_map = {}

    chunk_size = 1  # Process in safe batches to prevent JSON truncation
    total_chunks = (len(targets) + chunk_size - 1) // chunk_size

    for i in range(0, len(targets), chunk_size):
        chunk_targets = targets[i : i + chunk_size]
        current_chunk = (i // chunk_size) + 1
        chunk_names = [t.name for t in chunk_targets]

        print(
            f"[DEBUG] Generating docs for chunk {current_chunk}/{total_chunks} (Targets: {chunk_names})...",
            flush=True,
        )

        manifest = [
            {
                "name": t.name,
                "kind": t.kind,
                "required_parameters": t.params,
                "declared_return_type": t.return_type or "untyped",
                "existing_developer_comments": (
                    "".join(t.existing_doc_lines).strip()
                    if t.existing_doc_lines
                    else "None"
                ),
                "code_context": t.context_snippet.strip(),
            }
            for t in chunk_targets
        ]

        prompt = (
            f"You are an automated GDScript documentation assistant for Godot 4.\n"
            f"File: {file_path.name} (Batch {current_chunk})\n\n"
            f"Target declarations needing documentation:\n{json.dumps(manifest, indent=2)}\n\n"
            "Requirements:\n"
            "1. Supply documentation for EVERY target member in the manifest chunk.\n"
            "2. Return only requested member names. Do not invent members.\n"
            "3. If 'required_parameters' is non-empty, 'parameters' MUST be a list with exactly one {name, description} entry per required parameter, using the exact parameter name. Parameters are NOT separate members. If 'required_parameters' is empty, set 'parameters' to an empty list.\n"
            "4. BBCode allowed: [param], [constant], [member], [method], [signal], [enum], [code], [b], [i].\n"
            "5. Strictly NO Markdown code blocks (```) or Doxygen (@param/@return/@brief) tags.\n"
            "6. CRITICAL: Do NOT use [param] inside 'summary' or 'description'. Parameter documentation belongs exclusively in the 'parameters' list.\n"
            "7. CRITICAL: Do NOT wrap types or Godot classes in brackets (e.g. NEVER use [bool], [int], [String], [FileAccess], [Node]). Use [code]TypeName[/code] if mentioning a type.\n"
            "8. Keep descriptions concise and under 80 characters where possible.\n"
            "9. CRITICAL CONTEXT PRESERVATION: If 'existing_developer_comments' is provided, preserve its specific technical details, warnings, accepted values, formats and examples (e.g. 'key:code', '\"keyboard\" or \"gamepad\"') in your summary, description, and parameter fields.\n"
            "10. CODE IS THE SOURCE OF TRUTH: 'code_context' contains the whole function body. Existing comments can be stale. If a comment claims something the code does not do (e.g. 'pure' or 'no side effects' while the body changes global state, or support for a feature with no matching branch), drop or correct the claim. Never broaden a claim: 'every other action' must not become 'all actions', 'Xbox/PS' must not become 'Xbox and PlayStation' unless the code handles both.\n"
            "11. RETURN VALUES: If 'declared_return_type' is 'void', set 'returns' to null. Otherwise describe what is returned, including special values such as null, empty arrays or fallback strings. The 'returns' text is printed after the word 'Returns', so it MUST NOT start with 'Returns', 'Return' or 'Returns:' (write 'true if ...', not 'Returns true if ...').\n"
            "12. PARAMETERS: Each parameter description must say what the value means or which values are accepted. Never write filler such as 'The x parameter.'\n"
            "13. KEEP EXISTING REFERENCES: Copy every [method], [signal], [member], [constant] and [enum] reference from 'existing_developer_comments' unchanged, unless rule 10 shows its target no longer exists. Always keep a reference to another class, such as [method Settings.save]. Fix only the parts that break the rules above: write a bracketed class such as [InputMap] as [code]InputMap[/code], and a [param name] used in the summary or description as [code]name[/code]."
        )

        chunk_requested_names = {t.name for t in chunk_targets}

        max_retries = 3
        retry_delay = 35  # Clears 429 quota exhaustion windows (often ~30s)
        validated = None
        feedback: Optional[str] = None

        for attempt in range(max_retries):
            attempt_prompt = prompt
            if feedback:
                attempt_prompt += (
                    "\n\nYOUR PREVIOUS RESPONSE WAS REJECTED FOR THESE REASONS:\n"
                    f"{feedback}\n"
                    "Return a corrected response that fixes every problem listed above."
                )
            try:
                response = client.models.generate_content(
                    model=PINNED_MODEL,
                    contents=attempt_prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=FileDocumentationResponse,
                        temperature=0.0,
                    ),
                )
                validated = FileDocumentationResponse.model_validate_json(
                    response.text or ""
                )
                problems = find_response_problems(
                    validated.members,
                    chunk_requested_names,
                    target_by_name,
                    file_source,
                )
                if problems:
                    raise ValueError("; ".join(problems))
                print(
                    f"[DEBUG] API response received successfully for chunk {current_chunk}/{total_chunks}.",
                    flush=True,
                )
                break
            except Exception as e:
                if attempt == max_retries - 1:
                    print(
                        f"[FAIL-CLOSED] Gemini generation failed for {file_path} (chunk {current_chunk}) after {max_retries} attempts: {e}",
                        flush=True,
                    )
                    sys.exit(1)
                # pydantic.ValidationError subclasses ValueError: a bad response, not an
                # API fault. Feed the reason back and retry quickly; back off only on
                # API errors such as 429 quota exhaustion (#1055).
                if isinstance(e, ValueError):
                    feedback = str(e)[:2000]
                    delay, label = 5, "rejected response"
                else:
                    delay, label = retry_delay, "API failure"
                    retry_delay *= 2  # Exponential backoff
                print(
                    f"[WARNING] Gemini {label} (attempt {attempt + 1}/{max_retries}): {e}. Retrying in {delay}s...",
                    flush=True,
                )
                time.sleep(delay)

        # Filter out any unrequested extra members returned by the model.
        # The checks below repeat find_response_problems as a fail-closed guard.
        filtered_members = [
            m for m in validated.members if m.name in chunk_requested_names
        ]
        chunk_returned_names = {m.name for m in filtered_members}

        if chunk_requested_names != chunk_returned_names:
            print(
                f"[FAIL-CLOSED] Set mismatch in {file_path.name} chunk! Expected {chunk_requested_names}, got {chunk_returned_names}",
                flush=True,
            )
            sys.exit(1)

        validated.members = filtered_members

        for m in validated.members:
            target = target_by_name[m.name]

            m_param_set = set(m.param_map)
            target_param_set = set(target.params) if target.params else set()

            if target.kind in ("function", "signal"):
                unexpected = m_param_set - target_param_set
                if unexpected:
                    print(
                        f"[FAIL-CLOSED] Unexpected parameters returned for {m.name}: {list(unexpected)}",
                        flush=True,
                    )
                    sys.exit(1)
            elif m_param_set:
                print(
                    f"[FAIL-CLOSED] Unexpected parameters returned for non-parameterized member {m.name}: {list(m_param_set)}",
                    flush=True,
                )
                sys.exit(1)

            doc_map[m.name] = m

        # Pacing to avoid hitting the 15 RPM Free Tier Limit for Flash Lite
        if i + chunk_size < len(targets):
            time.sleep(REQUEST_PACING_SECONDS)

    return doc_map


# -----------------------------------------------------------------------------
# Transaction Management
# -----------------------------------------------------------------------------


@dataclass
class ProposedFileChange:
    file_path: Path
    original_source: str
    proposed_source: str
    slots_count: int


def _original_line(line_numbers: List[int], line_no: int) -> int:
    """Maps a line number in the migrated source back to the original file."""
    return line_numbers[line_no - 1]


def _blocking_doxygen(baseline: str, actionable: List[MemberDeclaration]):
    """Finds unsafe tags outside documentation that will be regenerated."""
    regenerated_lines = set()
    for decl in actionable:
        first_doc_line = decl.insert_line - len(decl.existing_doc_lines)
        regenerated_lines.update(range(first_doc_line, decl.insert_line))
    _, unmigrated = migrate_legacy_doxygen(baseline)
    return [(n, text) for n, text in unmigrated if n not in regenerated_lines]


def _warn_blocking_doxygen(file_path: Path, blocking, line_numbers: List[int]):
    """Reports unsafe tags at their original source locations."""
    for line_no, text in blocking:
        print(
            f"::warning file={file_path},"
            f"line={_original_line(line_numbers, line_no)}::"
            "Legacy Doxygen tag cannot be "
            f"migrated automatically: {text}"
        )
    print(
        f"[SKIPPED: LEGACY DOXYGEN] {file_path.name}: fix the lines above by hand; "
        "the rest of the batch continues.",
        flush=True,
    )


def prepare_file_change(
    client: Optional[genai.Client], file_path: Path, check_mode: bool
) -> Optional[ProposedFileChange]:
    """Prepares documentation changes for a UTF-8 GDScript file without writing it.

    Body docstrings and Sphinx tags are migrated first, so members are classified,
    and Gemini is prompted, with the author's text already in place.

    Returns None when there is nothing to change, or when the style migration or a
    legacy Doxygen tag leaves something for a person (checked before any Gemini
    call, with a ::warning each). Ambiguous members are skipped.
    In check_mode, returns the unchanged source and actionable member count without
    generation or legacy migration; client is not required.

    Otherwise, uses client to generate missing or noncompliant documentation and
    migrates legacy tags throughout the file, including private members. A file
    that only needs migration makes no Gemini call. Returns the original and
    proposed source with the count of regenerated members, after
    verifying that regenerated and previously compliant members are compliant and
    that non-documentation bytes are preserved.

    Raises SystemExit(1) on read or decoding errors, a required but missing client,
    exhausted generation retries, or failed parsing or integrity checks.
    """
    try:
        with open(file_path, "r", encoding="utf-8", newline="") as f:
            original_source = f.read()
    except (OSError, UnicodeError) as e:
        print(f"[FAIL-CLOSED] Unable to read {file_path}: {e}")
        sys.exit(1)

    # Phase 0: Deterministic style migration, before anything is classified.
    # Text it cannot convert must not be regenerated over, and would fail the
    # contract validator, so such a file is left for a person.
    baseline_source, style_notes, line_numbers = migrate_doc_style_with_line_numbers(
        original_source
    )
    style_errors = find_style_errors(baseline_source)
    if style_errors:
        for text in style_notes or [message for _, message in style_errors]:
            print(f"::warning file={file_path}::Doc style needs a manual fix: {text}")
        print(
            f"[SKIPPED: DOC STYLE] {file_path.name}: fix the items above by hand; "
            "the rest of the batch continues.",
            flush=True,
        )
        return None

    # Phase 1: Baseline AST Audit
    declarations, ok = parse_declarations_from_ast(baseline_source)
    if not ok:
        print(f"[FAIL-CLOSED] Baseline AST parse failed for {file_path}.")
        sys.exit(1)

    for decl in declarations:
        classify_member(decl)

    ambiguous = [d for d in declarations if d.status == DocStatus.AMBIGUOUS]
    for amb in ambiguous:
        print(
            f"[SKIPPED: AMBIGUOUS] {file_path.name}: Declaration '{amb.name}' on line {amb.decl_line} is ambiguous."
        )

    actionable = _actionable(declarations)
    if not actionable and baseline_source == original_source:
        return None

    if check_mode:
        return ProposedFileChange(
            file_path, original_source, original_source, len(actionable)
        )

    # Phase 1b: Legacy Doxygen pre-check, before any Gemini call. Doc lines of
    # actionable members are regenerated anyway; any other line the migration
    # cannot rewrite would fail the contract validator, so the file is skipped.
    blocking = _blocking_doxygen(baseline_source, actionable)
    if blocking:
        _warn_blocking_doxygen(file_path, blocking, line_numbers)
        return None

    # Phase 2: Generation & Construction
    generated_docs: Dict[str, MemberDoc] = {}
    if actionable:
        if not client:
            print("[FAIL-CLOSED] API client required in write mode.")
            sys.exit(1)
        generated_docs = query_gemini_for_docs(
            client, file_path, actionable, baseline_source
        )

    raw_lines = baseline_source.splitlines(keepends=True)
    new_lines = list(raw_lines)
    for decl in sorted(actionable, key=lambda d: d.insert_line, reverse=True):
        if decl.detached_doc_indices:
            print(
                f"[FAIL-CLOSED] {file_path.name}: Detached docstring detected between annotation and {decl.name}. Aborting."
            )
            sys.exit(1)

        if decl.existing_doc_lines:
            start_remove = decl.insert_line - 1 - len(decl.existing_doc_lines)
            del new_lines[start_remove : decl.insert_line - 1]
            insert_at = start_remove
        else:
            insert_at = decl.insert_line - 1

        indent = declaration_indent(raw_lines, decl)
        injected = format_doc_lines(generated_docs[decl.name], decl, indent)
        new_lines[insert_at:insert_at] = injected

    proposed_source = "".join(new_lines)

    # Phase 2b: Legacy Doxygen migration over the whole file. The contract validator
    # scans every `##` line of a modified file, private members included, so leftover
    # tags the generator never regenerates would fail the run after the PR is built.
    proposed_source, unmigrated = migrate_legacy_doxygen(proposed_source)
    if unmigrated:
        # Phase 1b already skipped files with such lines; reaching here is a bug.
        print(
            f"[FAIL-CLOSED] Legacy Doxygen left after migration in {file_path.name}: "
            f"{unmigrated}"
        )
        sys.exit(1)

    # Phase 3: Post-Injection Contract Re-Verification
    post_declarations, ok = parse_declarations_from_ast(proposed_source)
    if not ok:
        print(f"[FAIL-CLOSED] Post-injection AST parse failed for {file_path.name}.")
        sys.exit(1)

    if len(post_declarations) != len(declarations):
        print(
            f"[FAIL-CLOSED] Post-injection declaration count mismatch in {file_path.name}: "
            f"expected {len(declarations)}, got {len(post_declarations)}."
        )
        sys.exit(1)

    post_by_key = {(d.kind, d.name): d for d in post_declarations}
    if len(post_by_key) != len(post_declarations):
        print(
            f"[FAIL-CLOSED] Duplicate declarations detected in post-injection AST for {file_path.name}."
        )
        sys.exit(1)

    for orig_decl in actionable:
        key = (orig_decl.kind, orig_decl.name)
        post_decl = post_by_key.get(key)
        if not post_decl:
            print(
                f"[FAIL-CLOSED] Target declaration {key} missing from post-injection AST in {file_path.name}."
            )
            sys.exit(1)

        if post_decl.params != orig_decl.params:
            print(
                f"[FAIL-CLOSED] Target declaration {orig_decl.name} signature mutated during injection in {file_path.name}!"
            )
            sys.exit(1)

        classify_member(post_decl)
        if post_decl.status != DocStatus.COMPLIANT:
            raw_payload = normalize_doc_payload(post_decl.existing_doc_lines)
            payload = validate_and_tokenize_bbcode(
                raw_payload, f"Docstring for '{post_decl.name}'"
            )
            print(
                f"[FAIL-CLOSED] Target declaration {orig_decl.name} failed post-injection compliance in {file_path.name} "
                f"(status: {post_decl.status.value}).",
                flush=True,
            )
            print(f"[DEBUG] Raw payload:\n{raw_payload}", flush=True)
            if payload.errors:
                print(f"[DEBUG] BBCode errors: {payload.errors}", flush=True)
            if len(payload.param_names) != len(set(payload.param_names)):
                print(
                    f"[DEBUG] Duplicate params found: {payload.param_names}", flush=True
                )
            if set(payload.param_names) != set(orig_decl.params):
                print(
                    f"[DEBUG] Param mismatch: Expected {set(orig_decl.params)}, got {set(payload.param_names)}",
                    flush=True,
                )
            sys.exit(1)

    # Members that were already compliant must stay compliant: the migration may
    # only touch doc lines the generator does not regenerate.
    original_status = {(d.kind, d.name): d.status for d in declarations}
    for key, post_decl in post_by_key.items():
        if original_status.get(key) != DocStatus.COMPLIANT:
            continue
        classify_member(post_decl)
        if post_decl.status != DocStatus.COMPLIANT:
            print(
                f"[FAIL-CLOSED] Compliant declaration {post_decl.name} became "
                f"{post_decl.status.value} after legacy migration in {file_path.name}."
            )
            sys.exit(1)

    # Phase 4: Byte Integrity & Modification Allowlist Guards
    orig_fp = compute_non_doc_bytes_sha256(original_source)
    prop_fp = compute_non_doc_bytes_sha256(proposed_source)
    if orig_fp != prop_fp:
        print(f"[FAIL-CLOSED] Source integrity mismatch in {file_path}!")
        sys.exit(1)

    if not verify_modification_allowlist(original_source, proposed_source):
        print(f"[FAIL-CLOSED] Non-documentation lines modified in {file_path}!")
        sys.exit(1)

    return ProposedFileChange(
        file_path, original_source, proposed_source, len(actionable)
    )


def select_write_batch(
    actionable_files: List[Tuple[Path, int]],
    max_files: Optional[int] = None,
    max_slots: Optional[int] = None,
) -> List[Tuple[Path, int]]:
    """Takes files from the front of the queue until the file or slot budget is reached.

    Order is preserved and nothing is skipped, so every run continues where the last
    merged run stopped. The first file is always taken, even if it alone exceeds the slot
    budget, so a large file can never block the queue. Limits default to
    MAX_FILES_MODIFIED_PER_RUN and MAX_DOC_SLOTS_MODIFIED_PER_RUN, read at call time.
    """
    if max_files is None:
        max_files = MAX_FILES_MODIFIED_PER_RUN
    if max_slots is None:
        max_slots = MAX_DOC_SLOTS_MODIFIED_PER_RUN
    batch: List[Tuple[Path, int]] = []
    used_slots = 0
    for file_path, slots in actionable_files:
        if len(batch) >= max_files:
            break
        if batch and used_slots + slots > max_slots:
            break
        batch.append((file_path, slots))
        used_slots += slots
    return batch


def atomic_commit_all_changes(changes: List[ProposedFileChange]) -> None:
    """Staged file replacement with rollback-protected restoration on failure."""
    backups: Dict[Path, Path] = {}
    staged_files: List[Tuple[Path, Path]] = []

    try:
        for change in changes:
            tmp_path = change.file_path.with_suffix(".tmp_doc")
            backup_path = change.file_path.with_suffix(".bak_doc")

            if tmp_path.is_symlink() or tmp_path.exists():
                print(
                    f"[FAIL-CLOSED] Collision or symlink rejected at staging path: {tmp_path}"
                )
                sys.exit(1)
            if backup_path.is_symlink() or backup_path.exists():
                print(
                    f"[FAIL-CLOSED] Collision or symlink rejected at backup path: {backup_path}"
                )
                sys.exit(1)

            with open(tmp_path, "x", encoding="utf-8", newline="") as f:
                f.write(change.proposed_source)
                f.flush()
                os.fsync(f.fileno())

            shutil.copy2(change.file_path, backup_path, follow_symlinks=False)
            backups[change.file_path] = backup_path
            staged_files.append((tmp_path, change.file_path))

        for tmp_path, dest_path in staged_files:
            tmp_path.replace(dest_path)
            print(f"[COMMITTED] Successfully updated: {dest_path}")

        for bak in backups.values():
            if bak.exists():
                bak.unlink()

    except Exception as e:
        print(f"[FAIL-CLOSED] Write failure during commit: {e}. Executing rollback...")
        for dest_path, bak in backups.items():
            if bak.exists():
                bak.replace(dest_path)
        for tmp_path, _ in staged_files:
            if tmp_path.exists():
                tmp_path.unlink()
        sys.exit(1)


# -----------------------------------------------------------------------------
# Main CLI
# -----------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="GDScript Documentation Auditor & Transactional Injector"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--audit",
        action="store_true",
        help="Non-mutating full-inventory scan. Always exits 0 if scanner succeeds.",
    )
    group.add_argument(
        "--check",
        action="store_true",
        help="Non-mutating strict compliance check. Exits 0 if fully documented, 1 if gaps exist.",
    )
    group.add_argument(
        "--write",
        action="store_true",
        help="Generate and inject missing/non-compliant docstrings.",
    )
    args = parser.parse_args()

    client = None
    if args.write:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            print("[FAIL-CLOSED] Missing GEMINI_API_KEY environment variable.")
            sys.exit(1)
        client = genai.Client(api_key=api_key)

    raw_scripts_root = Path("scripts")
    if raw_scripts_root.is_symlink():
        print("[FAIL-CLOSED] 'scripts/' must not be a symlink.")
        sys.exit(1)

    scripts_root = raw_scripts_root.resolve()
    if not scripts_root.exists():
        print("[FAIL-CLOSED] 'scripts/' directory not found.")
        sys.exit(1)

    total_files_scanned = 0
    total_declarations = 0
    status_counts = {
        DocStatus.COMPLIANT: 0,
        DocStatus.MISSING: 0,
        DocStatus.NON_COMPLIANT: 0,
        DocStatus.AMBIGUOUS: 0,
    }
    actionable_files: List[Tuple[Path, int]] = []
    blocked_files: List[Path] = []
    style_files = 0

    for subdir_name in ALLOWED_SUBDIRS:
        raw_target = scripts_root / subdir_name
        if not raw_target.exists():
            continue

        if raw_target.is_symlink():
            print(f"[FAIL-CLOSED] Symlink directory rejected: {raw_target}")
            sys.exit(1)

        target_dir = raw_target.resolve()
        if not target_dir.is_relative_to(scripts_root):
            print(f"[FAIL-CLOSED] Approved directory {raw_target} escapes root.")
            sys.exit(1)

        for file_path in sorted(target_dir.rglob("*.gd")):
            if file_path.is_symlink():
                print(f"[FAIL-CLOSED] Symlink file rejected: {file_path}")
                sys.exit(1)

            resolved = file_path.resolve()
            if not resolved.is_relative_to(scripts_root):
                print(f"[FAIL-CLOSED] Invalid file path rejected: {file_path}")
                sys.exit(1)

            try:
                with open(resolved, "r", encoding="utf-8", newline="") as f:
                    content = f.read()
            except (OSError, UnicodeError) as e:
                print(f"[FAIL-CLOSED] Unable to read {resolved}: {e}")
                sys.exit(1)

            # Classify what prepare_file_change will see: the migrated source
            baseline, _, line_numbers = migrate_doc_style_with_line_numbers(content)
            needs_migration = baseline != content
            style_errors = find_style_errors(baseline)
            if needs_migration or style_errors:
                style_files += 1
            for line, message in style_errors:
                line = _original_line(line_numbers, line)
                print(
                    f"::warning file={resolved},line={line}::Doc style needs a manual fix: {message}"
                )

            decls, ok = parse_declarations_from_ast(baseline)
            if not ok:
                print(f"[FAIL-CLOSED] AST parse failed for {resolved.name}.")
                sys.exit(1)

            total_files_scanned += 1
            for decl in decls:
                total_declarations += 1
                classify_member(decl)
                status_counts[decl.status] += 1
            actionable = _actionable(decls)
            file_actionable_slots = len(actionable)

            # A file that only needs migration is written without a Gemini call
            if args.write and style_errors:
                blocked_files.append(resolved)
                continue
            if args.write:
                blocking = _blocking_doxygen(baseline, actionable)
                if blocking:
                    _warn_blocking_doxygen(resolved, blocking, line_numbers)
                    blocked_files.append(resolved)
                    continue
            if file_actionable_slots > 0 or needs_migration:
                actionable_files.append((resolved, file_actionable_slots))
            elif args.write:
                # Never queued, so warn here: other files may still be written.
                # Nothing was migrated, so decl_line is the original line.
                ambiguous = [d for d in decls if d.status == DocStatus.AMBIGUOUS]
                for decl in ambiguous:
                    print(
                        f"::warning file={resolved},line={decl.decl_line}::"
                        f"Declaration '{decl.name}' is ambiguous; fix it by hand."
                    )
                if ambiguous:
                    blocked_files.append(resolved)

    total_actionable_slots = (
        status_counts[DocStatus.MISSING] + status_counts[DocStatus.NON_COMPLIANT]
    )

    if args.audit:
        print(
            f"\n[AUDIT COMPLETE] GDScript Documentation Contract v{DOCUMENTATION_CONTRACT_VERSION}"
        )
        print(f"  Production files scanned: {total_files_scanned}")
        print(f"  Public members audited:   {total_declarations}")
        print(f"  - COMPLIANT:              {status_counts[DocStatus.COMPLIANT]}")
        print(f"  - MISSING:                {status_counts[DocStatus.MISSING]}")
        print(f"  - NON_COMPLIANT:          {status_counts[DocStatus.NON_COMPLIANT]}")
        print(f"  - AMBIGUOUS:              {status_counts[DocStatus.AMBIGUOUS]}")
        print(f"  Actionable files:         {len(actionable_files)}")
        print(f"  Actionable slots:         {total_actionable_slots}")
        print(f"  Doc style files:          {style_files}")
        sys.exit(0)

    if args.check:
        if (
            total_actionable_slots > 0
            or status_counts[DocStatus.AMBIGUOUS] > 0
            or style_files
        ):
            print(
                f"[CHECK FAILED] Documentation violations exist: {total_actionable_slots} actionable slot(s), "
                f"{status_counts[DocStatus.AMBIGUOUS]} ambiguous declaration(s) across {len(actionable_files)} file(s), "
                f"{style_files} file(s) with doc style violations."
            )
            sys.exit(1)
        print(
            f"[CHECK PASSED] All {total_declarations} public members in {total_files_scanned} files "
            f"are compliant with contract v{DOCUMENTATION_CONTRACT_VERSION}."
        )
        sys.exit(0)

    if args.write:
        if len(actionable_files) == 0:
            if blocked_files:
                print("[FAIL-CLOSED] Documentation needs a manual fix in:")
                for file_path in blocked_files:
                    print(
                        f"  - {file_path.relative_to(scripts_root.parent).as_posix()}"
                    )
                sys.exit(1)
            print(
                "[INFO] No actionable docstring slots found. Repository is up-to-date."
            )
            sys.exit(0)

        # The slot cap bounds this batch, not the repository total: a large backlog is
        # worked through over several runs instead of aborting every run.
        batch = select_write_batch(actionable_files)
        batch_slots = sum(slots for _, slots in batch)
        print(
            f"[WRITE BATCH] Processing {len(batch)} of {len(actionable_files)} actionable "
            f"file(s), {batch_slots} of {total_actionable_slots} slot(s):"
        )
        for file_path, slots in batch:
            print(f"  - {file_path.relative_to(scripts_root.parent)} ({slots} slot(s))")

        # All files are prepared before anything is written: a failure in any file still
        # fails closed and leaves the working tree untouched.
        changes: List[ProposedFileChange] = []
        for index, (file_path, _) in enumerate(batch):
            if index:
                time.sleep(REQUEST_PACING_SECONDS)
            change = prepare_file_change(client, file_path, check_mode=False)
            if change:
                changes.append(change)

        if changes:
            atomic_commit_all_changes(changes)


if __name__ == "__main__":
    main()
