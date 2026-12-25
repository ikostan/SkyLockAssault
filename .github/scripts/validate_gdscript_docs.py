#!/usr/bin/env python3
"""
Strict GDScript Documentation Contract Validator.

Audits production GDScript files against documentation contract v1.0:
1. Native Godot 4 '##' documentation comments on audited public class-level members:
   - Public functions (regular and static)
   - Exported properties (@export and property-level export variants)
   - Public signals
   - Public constants
   - Public named enums
2. Complete parameter contract: every signature parameter is documented
   exactly once with '[param name]', and every '[param]' references a declared parameter.
3. Complete rejection of banned constructs: Markdown code fences (```), and boundary-isolated
   Doxygen tags (@param, @return, @brief), Sphinx tags (:param, :type, :rtype, :returns)
   and '##' blocks inside function bodies (see docstring_style.py).
4. Project-approved BBCode grammar validated by a single-pass, stack-based parser:
   - Formatting tags: [b], [i]
   - Opaque code tags: [code] is non-nesting and terminates at the first literal [/code];
     nested code spans or unclosed tags are strictly invalid.
   - Semantic void tags: [param], [constant], [member], [method], [signal], [enum].
   - Unsupported Godot tags (e.g. [codeblock], [kbd], [url]) produce explicit rejection errors.
5. Placement: standalone documentation comments must immediately precede the declaration
   or its associated contiguous annotation block. Ordinary '#' comments may occur inside a
   contiguous annotation block; blank lines terminate the block.
6. Explicit exclusions: inline documentation comments ('var x ## doc'), unexported public
   variables, enum values, inner classes, and extended Godot BBCode features outside the
   project subset are deliberately outside this contract.
"""

DOCUMENTATION_CONTRACT_VERSION = "1.0"

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from gdtoolkit.parser import parser as gdparser
    from lark.lexer import Token
    from lark.tree import Tree
except ImportError:
    print("[ERROR] 'gdtoolkit' is required. Run: pip install gdtoolkit")
    sys.exit(1)

# Sibling module; the path entry lets tests load this file by path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from docstring_style import find_style_errors, mask_strings

ALLOWED_SUBDIRS = ("core", "entities", "managers", "resources", "system", "ui")

RE_DOC_LINE = re.compile(r"^[ \t]*##(?:\s.*)?$")
RE_BANNED_FENCE = re.compile(r"```")
RE_DOXYGEN_TAG = re.compile(r"(?<![A-Za-z0-9_])@(param|return|brief)\b")

# Project-approved documentation BBCode grammar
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
# Mirrors update_gdscript_docs.STANDALONE_ANNOTATIONS (keep in sync).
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


@dataclass
class DocumentationPayload:
    errors: List[str]
    param_names: List[str]
    tags: List[str]


# -----------------------------------------------------------------------------
# Documentation Payload Normalization & BBCode Parser
# -----------------------------------------------------------------------------
def normalize_doc_payload(docs: List[str]) -> str:
    """Strips comment markers ('##') and leading whitespace, returning raw payload."""
    return "".join(re.sub(r"^[ \t]*##[ \t]?", "", line) for line in docs)


def validate_and_tokenize_bbcode(text: str, location_desc: str) -> DocumentationPayload:
    errors: List[str] = []
    param_names: List[str] = []
    found_tags: List[str] = []
    idx = 0
    length = len(text)
    tag_stack: List[str] = []

    while idx < length:
        if text[idx:].startswith("[code]"):
            found_tags.append("code")
            end_code = text.find("[/code]", idx + 6)
            if end_code == -1:
                errors.append(f"{location_desc}: Unclosed '[code]' block.")
                break

            inner_code = text[idx + 6 : end_code]
            if "[code]" in inner_code:
                errors.append(
                    f"{location_desc}: Nested '[code]' block detected inside code span."
                )

            idx = end_code + 7
            continue

        if text[idx:].startswith("[/code]"):
            errors.append(
                f"{location_desc}: Stray closing '[/code]' without preceding open '[code]'."
            )
            idx += 7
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
            else:
                if tag_name == "param":
                    param_names.append(tag_args)
            continue

        errors.append(
            f"{location_desc}: Unapproved or malformed BBCode tag '{raw_tag}'."
        )

    while tag_stack:
        unclosed = tag_stack.pop()
        errors.append(
            f"{location_desc}: Unclosed formatting tag '[{unclosed}]' at end of documentation."
        )

    return DocumentationPayload(errors=errors, param_names=param_names, tags=found_tags)


# -----------------------------------------------------------------------------
# AST Traversal & Member Extraction
# -----------------------------------------------------------------------------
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


def extract_params(func_node: Tree) -> List[str]:
    """
    Returns the declared parameter identifiers of a function, in source order.

    Only the direct children of the function's own func_header > func_args node are
    inspected, so arguments of lambdas in the function body (e.g. the 'id' in
    `arr.filter(func(id: String) -> bool: ...)`) are not mistaken for parameters.
    Must stay in sync with extract_parameters_from_ast in update_gdscript_docs.py.
    """
    target_def = func_node
    if target_def.data == "static_func_def" and target_def.children:
        target_def = target_def.children[0]
    if not isinstance(target_def, Tree):
        return []

    func_header = next(
        (
            c
            for c in target_def.children
            if isinstance(c, Tree) and c.data == "func_header"
        ),
        None,
    )
    if func_header is None:
        return []
    func_args = next(
        (
            c
            for c in func_header.children
            if isinstance(c, Tree) and c.data == "func_args"
        ),
        None,
    )
    if func_args is None:
        return []

    params: List[str] = []
    for arg in func_args.children:
        if not isinstance(arg, Tree):
            continue
        node = arg
        if node.data == "func_arg_variadic" and _first_name_token(node) is None:
            node = next((c for c in node.children if isinstance(c, Tree)), node)
        name = _first_name_token(node)
        if name is not None:
            params.append(name)
    return params


def extract_signal_params(signal_node: Tree) -> List[str]:
    params = []
    signal_arg_rules: Set[str] = {"signal_arg_regular", "signal_arg_typed"}
    for subtree in signal_node.iter_subtrees():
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


def check_doc_presence(lines: List[str], insert_line: int) -> List[str]:
    doc_lines = []
    idx = insert_line - 2
    while idx >= 0 and RE_DOC_LINE.match(lines[idx]):
        doc_lines.insert(0, lines[idx])
        idx -= 1
    return doc_lines


def doc_anchor_line(lines: List[str], anno_line: Optional[int], decl_line: int) -> int:
    """Returns the line a member's docstring must sit directly above.

    Mirrors update_gdscript_docs.resolve_declaration_block (keep in sync): with
    annotations, the anchor moves up over ordinary `#` comments directly above
    the first annotation, because the generator inserts docs above them.
    """
    if not anno_line:
        return decl_line
    top = anno_line
    while top > 1:
        above = lines[top - 2]
        if above.strip().startswith("#") and not RE_DOC_LINE.match(above):
            top -= 1
        else:
            break
    return top


def check_detached_docs(
    lines: List[str],
    anno_line: Optional[int],
    decl_line: Optional[int],
    member_kind: str,
    member_name: str,
) -> List[str]:
    errs = []
    if anno_line and decl_line and anno_line < decl_line:
        anno_idx = anno_line - 1
        decl_idx = decl_line - 1
        for idx in range(anno_idx + 1, decl_idx):
            if RE_DOC_LINE.match(lines[idx]):
                errs.append(
                    f"Docstring placed between annotation and {member_kind} '{member_name}' (line {idx + 1})."
                )
    return errs


# -----------------------------------------------------------------------------
# File Validation
# -----------------------------------------------------------------------------
RE_RETURN_TYPE = re.compile(r"\)\s*->\s*([^:]+?)\s*:")
RE_RETURNS_LINE = re.compile(r"^\s*##\s*Returns?\b", re.IGNORECASE)
RE_DOUBLE_RETURNS = re.compile(r"^\s*##\s*Returns?\b\s*:?\s*Returns?\b", re.IGNORECASE)
RE_PARAM_LINE = re.compile(r"^\s*##\s*\[param\s+(\w+)\]\s*:\s*(.*)$")


def extract_return_type(lines: List[str], decl_line: int) -> Optional[str]:
    """Returns the declared return type of the function at decl_line, or None if untyped."""
    header = ""
    for line in lines[decl_line - 1 : decl_line + 9]:
        header += line.strip() + " "
        if line.rstrip().endswith(":"):
            break
    match = RE_RETURN_TYPE.search(header)
    return match.group(1).strip() if match else None


def check_function_doc_quality(
    docs: List[str], func_name: str, return_type: Optional[str], location: str
) -> List[str]:
    """Rejects generator artefacts seen in PR #1024 that pass the BBCode contract."""
    errors: List[str] = []
    for line in docs:
        if RE_DOUBLE_RETURNS.match(line):
            errors.append(
                f"{location} Function '{func_name}' has a duplicated 'Returns Returns'."
            )
        elif RE_RETURNS_LINE.match(line) and return_type == "void":
            errors.append(
                f"{location} Function '{func_name}' returns void but documents a return value."
            )
        param_match = RE_PARAM_LINE.match(line)
        if param_match:
            name, desc = param_match.group(1), param_match.group(2).strip().rstrip(".")
            if desc.lower() in (
                f"the {name} parameter".lower(),
                f"the {name}".lower(),
                "",
            ):
                errors.append(
                    f"{location} Function '{func_name}' has a placeholder description "
                    f"for [param {name}]."
                )
    return errors


def validate_file(file_path: Path) -> List[str]:
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except (OSError, UnicodeError) as e:
        return [f"{file_path}: unable to read file: {e}"]

    errors: List[str] = []

    try:
        ast = gdparser.parse(content, gather_metadata=True)
        statements = get_top_level_statements(ast)
    except Exception as e:
        return [f"{file_path}: GDScript AST syntax error: {e}"]

    # String content is masked, so it is never read as a comment
    lines = mask_strings(content.splitlines(keepends=True))

    # 1. Banned formatting checks
    for idx, line in enumerate(lines, start=1):
        if RE_DOC_LINE.match(line):
            if RE_BANNED_FENCE.search(line):
                errors.append(
                    f"{file_path}:{idx} Banned Markdown code fence (```) in docstring."
                )
            if RE_DOXYGEN_TAG.search(line):
                errors.append(
                    f"{file_path}:{idx} Banned Doxygen tag (@param/@return/@brief). Use Native Godot BBCode."
                )

    # Sphinx tags and docstrings inside function bodies, private members included
    errors.extend(
        f"{file_path}:{number} {message}"
        for number, message in find_style_errors(content)
    )

    # 2. Collect class-level annotations
    annotations: List[Tuple[int, str]] = []
    for anno_node in ast.find_data("annotation"):
        line = get_first_token_line(anno_node)
        anno_name = extract_annotation_name(anno_node)
        if line and anno_name and anno_name not in STANDALONE_ANNOTATIONS:
            annotations.append((line, anno_name))

    # An annotation on the same line as a top-level declaration is that
    # declaration's inline annotation (`@export var a`). It is not a standalone
    # annotation line above the next declaration, so it must not join that
    # declaration's block (mirrors update_gdscript_docs.parse_declarations_from_ast).
    stmt_lines: Set[int] = set()
    for stmt in statements:
        if isinstance(stmt, Tree) and stmt.data != "annotation":
            stmt_line = get_first_token_line(stmt)
            if stmt_line:
                stmt_lines.add(stmt_line)
    standalone_annos = [(l, n) for l, n in annotations if l not in stmt_lines]
    inline_annos_by_stmt = map_inline_annotations(statements)

    def find_associated_annotation_line(target_line: int) -> Optional[int]:
        curr = target_line - 1
        earliest_line = None
        anno_map = {l: name for l, name in standalone_annos}
        while curr > 0:
            line_str = lines[curr - 1].strip()
            if curr in anno_map:
                earliest_line = curr
                curr -= 1
            elif line_str.startswith("#"):
                curr -= 1
            else:
                break
        return earliest_line

    # 3. Validate Top-Level Declarations
    for node in statements:
        if not isinstance(node, Tree):
            continue

        # Functions (regular and static)
        if node.data in ("func_def", "static_func_def"):
            func_name = extract_func_name(node)
            if not func_name or func_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                continue
            anno_line = find_associated_annotation_line(decl_line)
            insert_line = doc_anchor_line(lines, anno_line, decl_line)

            for detached_err in check_detached_docs(
                lines, anno_line, decl_line, "function", func_name
            ):
                errors.append(f"{file_path}: {detached_err}")

            docs = check_doc_presence(lines, insert_line)
            if not docs:
                errors.append(
                    f"{file_path}:{decl_line} Public function '{func_name}' is missing docstrings."
                )
            else:
                raw_payload = normalize_doc_payload(docs)
                payload = validate_and_tokenize_bbcode(
                    raw_payload, f"{file_path}:{decl_line} ({func_name})"
                )
                errors.extend(payload.errors)

                errors.extend(
                    check_function_doc_quality(
                        docs,
                        func_name,
                        extract_return_type(lines, decl_line),
                        f"{file_path}:{decl_line}",
                    )
                )

                sig_params = extract_params(node)
                doc_params = payload.param_names
                if len(doc_params) != len(set(doc_params)):
                    errors.append(
                        f"{file_path}:{decl_line} Function '{func_name}' has duplicate [param] tags."
                    )

                missing = [p for p in sig_params if p not in doc_params]
                unexpected = [p for p in doc_params if p not in sig_params]

                for p in missing:
                    errors.append(
                        f"{file_path}:{decl_line} Function '{func_name}' is missing docstring tag for [param {p}]."
                    )
                for p in unexpected:
                    errors.append(
                        f"{file_path}:{decl_line} Function '{func_name}' docstring references undeclared [param {p}]."
                    )

        # Exported Properties
        elif node.data == "class_var_stmt":
            var_name = extract_var_name(node)
            if not var_name or var_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                continue
            anno_line = find_associated_annotation_line(decl_line)

            # Standalone annotation lines above the var, plus an inline
            # `@export var x` (gdtoolkit emits it as its own statement on the
            # var's line, so it is not a child of the var node).
            is_export = any(
                name in PROPERTY_EXPORT_ANNOTATIONS
                and (anno_line is not None and anno_line <= l < decl_line)
                for l, name in standalone_annos
            ) or any(
                name in PROPERTY_EXPORT_ANNOTATIONS
                for name in inline_annos_by_stmt.get(id(node), [])
            )

            if not is_export:
                for child in node.children:
                    if isinstance(child, Tree) and child.data == "annotation":
                        child_name = extract_annotation_name(child)
                        if child_name in PROPERTY_EXPORT_ANNOTATIONS:
                            is_export = True

            if not is_export:
                continue

            insert_line = doc_anchor_line(lines, anno_line, decl_line)
            for detached_err in check_detached_docs(
                lines, anno_line, decl_line, "exported property", var_name
            ):
                errors.append(f"{file_path}: {detached_err}")

            docs = check_doc_presence(lines, insert_line)
            if not docs:
                errors.append(
                    f"{file_path}:{decl_line} Exported property '{var_name}' is missing docstrings."
                )
            else:
                raw_payload = normalize_doc_payload(docs)
                payload = validate_and_tokenize_bbcode(
                    raw_payload, f"{file_path}:{decl_line} (@export {var_name})"
                )
                errors.extend(payload.errors)

        # Public Signals
        elif node.data == "signal_stmt":
            sig_name = extract_signal_name(node)
            if not sig_name or sig_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                continue
            anno_line = find_associated_annotation_line(decl_line)
            insert_line = doc_anchor_line(lines, anno_line, decl_line)

            for detached_err in check_detached_docs(
                lines, anno_line, decl_line, "signal", sig_name
            ):
                errors.append(f"{file_path}: {detached_err}")

            docs = check_doc_presence(lines, insert_line)
            if not docs:
                errors.append(
                    f"{file_path}:{decl_line} Public signal '{sig_name}' is missing docstrings."
                )
            else:
                raw_payload = normalize_doc_payload(docs)
                payload = validate_and_tokenize_bbcode(
                    raw_payload, f"{file_path}:{decl_line} (signal {sig_name})"
                )
                errors.extend(payload.errors)

                sig_params = extract_signal_params(node)
                doc_params = payload.param_names
                if len(doc_params) != len(set(doc_params)):
                    errors.append(
                        f"{file_path}:{decl_line} Signal '{sig_name}' has duplicate [param] tags."
                    )

                missing = [p for p in sig_params if p not in doc_params]
                unexpected = [p for p in doc_params if p not in sig_params]

                for p in missing:
                    errors.append(
                        f"{file_path}:{decl_line} Signal '{sig_name}' is missing docstring tag for [param {p}]."
                    )
                for p in unexpected:
                    errors.append(
                        f"{file_path}:{decl_line} Signal '{sig_name}' references undeclared [param {p}]."
                    )

        # Public Constants
        elif node.data == "const_stmt":
            const_name = extract_const_name(node)
            if not const_name or const_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                continue
            anno_line = find_associated_annotation_line(decl_line)
            insert_line = doc_anchor_line(lines, anno_line, decl_line)

            for detached_err in check_detached_docs(
                lines, anno_line, decl_line, "constant", const_name
            ):
                errors.append(f"{file_path}: {detached_err}")

            docs = check_doc_presence(lines, insert_line)
            if not docs:
                errors.append(
                    f"{file_path}:{decl_line} Public constant '{const_name}' is missing docstrings."
                )
            else:
                raw_payload = normalize_doc_payload(docs)
                payload = validate_and_tokenize_bbcode(
                    raw_payload, f"{file_path}:{decl_line} (const {const_name})"
                )
                errors.extend(payload.errors)

        # Public Enums
        elif node.data == "enum_stmt":
            enum_name = extract_enum_name(node)
            if not enum_name or enum_name.startswith("_"):
                continue

            decl_line = get_first_token_line(node)
            if not decl_line:
                continue
            anno_line = find_associated_annotation_line(decl_line)
            insert_line = doc_anchor_line(lines, anno_line, decl_line)

            for detached_err in check_detached_docs(
                lines, anno_line, decl_line, "enum", enum_name
            ):
                errors.append(f"{file_path}: {detached_err}")

            docs = check_doc_presence(lines, insert_line)
            if not docs:
                errors.append(
                    f"{file_path}:{decl_line} Public enum '{enum_name}' is missing docstrings."
                )
            else:
                raw_payload = normalize_doc_payload(docs)
                payload = validate_and_tokenize_bbcode(
                    raw_payload, f"{file_path}:{decl_line} (enum {enum_name})"
                )
                errors.extend(payload.errors)

    return errors


# -----------------------------------------------------------------------------
# Main Execution
# -----------------------------------------------------------------------------
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="GDScript Documentation Contract Validator"
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Optional specific files to validate. If omitted, scans all approved subtrees.",
    )
    args = parser.parse_args()

    raw_scripts_root = Path("scripts")
    if raw_scripts_root.is_symlink():
        print("[ERROR] 'scripts/' must not be a symlink.")
        sys.exit(1)

    scripts_root = raw_scripts_root.resolve()
    if not scripts_root.exists():
        print("[ERROR] 'scripts/' directory not found.")
        sys.exit(1)

    all_errors: List[str] = []

    # If specific files are passed (e.g. from git diff), validate only those
    if args.files:
        for file_str in args.files:
            fpath = Path(file_str)
            if fpath.is_symlink():
                all_errors.append(f"Symlink file rejected: {fpath}")
                continue
            resolved = fpath.resolve()
            if not resolved.is_relative_to(scripts_root):
                all_errors.append(f"Path escaping root rejected: {fpath}")
                continue
            all_errors.extend(validate_file(resolved))
    else:
        # Full-tree scan
        for subdir in ALLOWED_SUBDIRS:
            raw_target = scripts_root / subdir
            if not raw_target.exists():
                continue
            if raw_target.is_symlink():
                all_errors.append(f"Symlink directory rejected: {raw_target}")
                continue
            target = raw_target.resolve()
            if not target.is_relative_to(scripts_root):
                all_errors.append(f"Directory escaping root rejected: {raw_target}")
                continue
            for fpath in sorted(target.rglob("*.gd")):
                if fpath.is_symlink():
                    all_errors.append(f"Symlink file rejected: {fpath}")
                    continue
                resolved = fpath.resolve()
                if not resolved.is_relative_to(scripts_root):
                    all_errors.append(f"Path escaping root rejected: {fpath}")
                    continue
                all_errors.extend(validate_file(resolved))

    if all_errors:
        print(
            f"\n[FAIL] Documentation contract validation v{DOCUMENTATION_CONTRACT_VERSION} failed with {len(all_errors)} error(s):"
        )
        for e in all_errors:
            print(f"  - {e}")
        sys.exit(1)

    print(
        f"[SUCCESS] All targeted GDScript documentation contracts (v{DOCUMENTATION_CONTRACT_VERSION}) validated successfully."
    )


if __name__ == "__main__":
    main()
