# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/docstring_style.py
"""Deterministic GDScript doc comment style rules and migration (#1368).

Godot reads a ``##`` block as documentation only when it sits above a member, and
renders Sphinx tags (``:param x:``) as plain text. This module finds both and
rewrites them without Gemini. Only ``##`` lines are ever added, moved or removed.

It uses the standard library only, so the contract validator and the docs
generator can both import it.
"""

import re
import textwrap
from typing import Dict, List, Optional, Tuple

DOC_WIDTH = 95  # Same margin as update_gdscript_docs (gdlint limit is 100)

RE_DOC_LINE = re.compile(r"^[ \t]*##(?:\s.*)?$")
# Field lists with no converter (:ivar, :raises, :arg, ...) are reported and left
# as written
_SPHINX_FIELDS = (
    "param|type|rtype|returns?|vartype|ivar|cvar|var|raises?|"
    "parameter|arg|argument|key|keyword|kwarg|kwtype|except|exception|"
    "yields?|ytype|meta"
)
RE_SPHINX_TAG = re.compile(rf"^[ \t]*##[ \t]*:(?:{_SPHINX_FIELDS})\b[^:]*:")

_RE_TAG_PARTS = re.compile(
    r"^([ \t]*)##[ \t]*:(param|type|rtype|returns?|vartype)\b"
    r"[ \t]*([A-Za-z_]\w*)?[ \t]*:[ \t]*(.*?)[ \t]*$"
)
_RE_FUNC = re.compile(
    r"^[ \t]*(?:@\w+(?:\([^)]*\))?[ \t]+)*(?:static[ \t]+)?func[ \t]+(\w+)[ \t]*\("
)
_RE_ANNOTATION_LINE = re.compile(r"^[ \t]*@[A-Za-z_]\w*(?:\(.*\))?[ \t]*(?:#.*)?$")
# A line that documents a parameter; a [param] mention inside prose does not
_RE_PARAM_LINE = re.compile(r"^[ \t]*##[ \t]*\[param[ \t]+([A-Za-z_]\w*)\][ \t]*:")
_TYPE = r"([A-Za-z_][\w.]*(?:\[[\w., \[\]]*\])?)"
_RE_TYPE_NOTE = re.compile(rf"^{_TYPE}[ \t]+\((.+)\)\.?$")
_RE_TYPED_PARAM = re.compile(rf"[(,]\s*(\w+)\s*:\s*{_TYPE}")
# Apply only to a signature cut at its closing ':', as _declared_types does. The
# end anchor skips a lambda default's type but misses a full one-line function.
_RE_RETURN_TYPE = re.compile(rf"->\s*{_TYPE}\s*:\s*$")
_RE_TYPED_MEMBER = re.compile(
    rf"^(?:@\w+(?:\([^)]*\))?\s+)*(?:static\s+)?(?:var|const)\s+(\w+)\s*:\s*{_TYPE}"
)
_RE_LEADING_RETURNS = re.compile(r"^(?:returns?\b\s*:?\s*)+", re.IGNORECASE)
_RE_LEADING_WORD = re.compile(r"^(The|A|An|True|False)\b")


def _scan_signature(
    lines: List[str], start: int, allow_inline: bool = False
) -> Optional[Tuple[int, int]]:
    """Returns the line and column of the ':' ending the signature at start.

    Skips strings and comments and tracks bracket depth, so wrapped signatures and
    default values work. By default, excludes one-line functions with no body block.
    """
    depth = 0
    opened = False
    quote = ""
    for index in range(start, len(lines)):
        text = lines[index].rstrip("\r\n")
        pos = 0
        while pos < len(text):
            char = text[pos]
            if quote:
                if char == "\\":
                    pos += 2
                elif text.startswith(quote, pos):
                    pos += len(quote)
                    quote = ""
                else:
                    pos += 1
                continue
            if char == "#":
                break
            if char in "\"'":
                quote = char * 3 if text.startswith(char * 3, pos) else char
                pos += len(quote)
                continue
            if char in "([{":
                depth += 1
                opened = True
            elif char in ")]}":
                depth -= 1
            elif char == ":" and opened and depth == 0:
                rest = text[pos:][1:].strip()
                if allow_inline or not rest or rest.startswith("#"):
                    return index, pos
                return None
            pos += 1
    return None


def _open_quote(line: str, quote: str) -> str:
    """Returns the string quote still open after line, or "" when none is."""
    pos = 0
    while pos < len(line):
        char = line[pos]
        if quote:
            if char == "\\":
                pos += 2
                continue
            if line.startswith(quote, pos):
                pos += len(quote)
                quote = ""
                continue
        elif char == "#":
            break
        elif char in "\"'":
            quote = char * 3 if line.startswith(char * 3, pos) else char
            pos += len(quote)
            continue
        pos += 1
    return quote


def mask_strings(lines: List[str]) -> List[str]:
    """Returns lines, NUL-prefixing those that begin inside a string literal.

    Such a line is string content even when it looks like a ``##`` comment, so match
    against this view and edit the original lines.
    """
    masked = []
    quote = ""
    for line in lines:
        masked.append(f"\x00{line}" if quote else line)
        quote = _open_quote(line, quote)
    return masked


def _functions(lines: List[str]) -> List[Tuple[str, int, int]]:
    """Returns (name, first line index, signature end index) for every named function.

    Lines inside multi-line strings are ignored.
    """
    found = []
    for index, line in enumerate(mask_strings(lines)):
        match = _RE_FUNC.match(line)
        if match:
            end = _scan_signature(lines, index)
            if end is not None:
                found.append((match.group(1), index, end[0]))
    return found


def _doc_run_end(lines: List[str], start: int) -> int:
    """Returns the index after the contiguous ``##`` lines beginning at start."""
    end = start
    while end < len(lines) and RE_DOC_LINE.match(lines[end].rstrip("\r\n")):
        end += 1
    return end


def find_style_errors(source: str) -> List[Tuple[int, str]]:
    """Returns (1-based line number, message) for every banned doc comment style."""
    lines = source.splitlines(keepends=True)
    view = mask_strings(lines)
    errors = [
        (
            number,
            "Banned Sphinx tag (:param, :type, :rtype, etc.). Use Native BBCode.",
        )
        for number, line in enumerate(view, start=1)
        if RE_SPHINX_TAG.match(line)
    ]
    for name, _, sig_end in _functions(lines):
        if _doc_run_end(view, sig_end + 1) > sig_end + 1:
            errors.append(
                (
                    sig_end + 2,
                    f"Docstring inside the body of '{name}'. Move it above the 'func'.",
                )
            )
    return sorted(errors)


def _payload(line: str) -> str:
    """Returns the text of a doc line without its marker."""
    return line.strip()[2:].strip()


def _entries(block: List[str]) -> List[str]:
    """Joins the wrapped lines of a block into one string per paragraph or tag.

    Only whitespace is normalized: signs, operators and case change the meaning.
    Lines inside a code block keep their indentation and line breaks.
    """
    entries: List[str] = []
    joining = False
    in_code = False
    for line in block:
        raw = line.strip()[2:]
        text = " ".join(raw.split())
        if in_code:
            entries[-1] = f"{entries[-1]}\n{raw}"
        elif joining and _continues(line):
            entries[-1] = f"{entries[-1]} {text}"
        elif text:
            entries.append(text)
        joining = bool(text)
        opened, closed = line.rfind("[codeblock"), line.rfind("[/codeblock")
        if max(opened, closed) >= 0:
            in_code = opened > closed
    return entries


def _says(entry: str, text: str) -> bool:
    """True when text appears in entry as whole sentences."""
    sentences = rf"(?:^|(?<=[.!?] )){re.escape(text)}(?:$|(?<=[.!?])(?= ))"
    return re.search(sentences, entry) is not None


def _unmatched_lines(copy: List[str], *kept: List[str]) -> List[str]:
    """Returns the entries of copy that no entry of the kept blocks says."""
    known = [entry for block in kept for entry in _entries(block)]
    return [
        text for text in _entries(copy) if not any(_says(item, text) for item in known)
    ]


def _wrap(indent: str, lead: str, text: str, newline: str) -> List[str]:
    """Wraps text into doc lines; lead is added to the first line only."""
    wrapped = textwrap.wrap(
        text,
        width=DOC_WIDTH,
        initial_indent=f"{indent}## {lead}",
        subsequent_indent=f"{indent}## ",
        break_long_words=False,
        break_on_hyphens=False,
    )
    return [f"{line}{newline}" for line in wrapped]


def _returns_line(indent: str, text: str, newline: str) -> List[str]:
    """Formats a return description as 'Returns text'."""
    text = _RE_LEADING_RETURNS.sub("", text).strip()
    text = _RE_LEADING_WORD.sub(lambda match: match.group(1).lower(), text)
    return _wrap(indent, "Returns ", text, newline) if text else []


def _continues(line: str) -> bool:
    """True when the doc line carries on the description of the tag above it."""
    text = _payload(line)
    return bool(text) and not text.startswith((":", "@", "[param ", "Returns "))


def _tidy(block: List[str]) -> List[str]:
    """Removes leading, trailing and repeated blank doc lines.

    Blank lines inside a code block are part of the code, so they stay.
    """
    tidy: List[str] = []
    in_code = False
    for line in block:
        if not (in_code or _payload(line)) and (not tidy or not _payload(tidy[-1])):
            continue
        tidy.append(line)
        opened, closed = line.rfind("[codeblock"), line.rfind("[/codeblock")
        if max(opened, closed) >= 0:
            in_code = opened > closed
    while not in_code and tidy and not _payload(tidy[-1]):
        tidy.pop()
    return tidy


class _BlockConverter:
    """Rewrites the tags of one doc block, collecting output lines and notes."""

    def __init__(self, block: List[str], declared: Dict[str, str], newline: str):
        self.block = block
        self.declared = declared  # Name (or "return") -> type written in the code
        self.newline = newline
        self.indent = ""
        self.out: List[str] = []
        self.notes: List[str] = []
        self.has_tags = any(map(_RE_PARAM_LINE.match, block))
        self.line_number = 0

    def add(self, new: List[str]) -> None:
        """Appends converted lines; the first tag after prose gets a blank line."""
        if new and not self.has_tags and self.out and _payload(self.out[-1]):
            self.out.append(
                _SourceLine(f"{self.indent}##{self.newline}", self.line_number)
            )
        self.has_tags = self.has_tags or bool(new)
        self.out.extend(_SourceLine(line, self.line_number) for line in new)

    def keep(self, original: List[str], reason: str) -> None:
        """Leaves a tag as written, so that its text is not lost."""
        self.out.extend(original)
        self.notes.append(f"left as written ({reason}): {_payload(original[0])}")

    def param(self, name: Optional[str], text: str, original: List[str]) -> None:
        """Converts ':param name: text' unless name is already documented."""
        documented = filter(None, map(_RE_PARAM_LINE.match, self.block + self.out))
        if name and any(match.group(1) == name for match in documented):
            # A repeat is only dropped when the block already says the same
            repeat = [f"## [param {name}]: {text}"]
            if _unmatched_lines(repeat, self.block, self.out):
                self.keep(original, f"'{name}' is already documented differently")
        elif not name or not text:
            self.keep(original, "no name or description")
        else:
            lead = f"[param {name}]: "
            self.add(_wrap(self.indent, lead, text, self.newline))

    def returns(self, text: str, original: List[str]) -> None:
        """Converts a return description; a void function gets none."""
        if self.declared.get("return") != "void":
            self.add(_returns_line(self.indent, text, self.newline))
        elif text.rstrip(".").lower() not in ("", "none", "void", "nothing"):
            self.keep(original, "return text on a void function")

    def type_tag(
        self, tag: str, name: Optional[str], text: str, original: List[str]
    ) -> None:
        """Drops a type tag only when the declaration itself states that type.

        A note such as 'float (-1.0 on failure)' on ':rtype:' becomes return text.
        """
        match = _RE_TYPE_NOTE.match(text) if tag == "rtype" else None
        kind, note = match.groups() if match else (text, "")
        if kind and not self._declares("return" if tag == "rtype" else name, kind):
            self.keep(original, f"the code does not declare the type in ':{tag}'")
        elif note:
            self.returns(f"{note.rstrip('.')}.", original)

    def _declares(self, name: Optional[str], kind: str) -> bool:
        """True when the declaration of name says at least what kind says."""
        declared = self.declared.get(name or "", "")
        if name == "return" and kind in ("void", "None"):
            return declared == "void"
        return bool(declared) and kind in (declared, declared.split("[")[0])


def _convert_block(
    block: List[str], declared: Dict[str, str], newline: str
) -> Tuple[List[str], List[str]]:
    """Converts the Sphinx tags of one doc block to Native BBCode.

    Returns the new block and notes about text that needs a manual look.
    """
    if not any(RE_SPHINX_TAG.match(line) for line in block):
        return block, []

    converter = _BlockConverter(block, declared, newline)
    lines = iter(enumerate(block))
    in_code = False
    for index, line in lines:
        converter.line_number = line.original_line
        opened, closed = line.rfind("[codeblock"), line.rfind("[/codeblock")
        was_in_code = in_code
        if max(opened, closed) >= 0:
            in_code = opened > closed
        if was_in_code or _payload(line).startswith("[codeblock"):
            converter.out.append(line)
            continue
        match = _RE_TAG_PARTS.match(line.rstrip("\r\n"))
        if not match:
            converter.out.append(line)
            continue
        converter.indent, tag, name, text = match.groups()
        original = [line]
        if tag in ("type", "rtype", "vartype"):
            converter.type_tag(tag, name, text, original)
            continue
        # A description may wrap onto the following lines, but a code block that
        # starts on its own line is not part of it
        for following in block[index:][1:]:
            if "[codeblock" in text:
                break
            if not _continues(following) or _payload(following).startswith(
                "[codeblock"
            ):
                break
            text = f"{text} {_payload(following)}".strip()
            original.append(next(lines)[1])
            opened = following.rfind("[codeblock")
            closed = following.rfind("[/codeblock")
            if max(opened, closed) >= 0:
                in_code = opened > closed
        if "[codeblock" in text:
            # Rewrapping would squash the code into one line
            converter.keep(original, "a code block starts inside the description")
        elif tag == "param":
            converter.param(name, text, original)
        else:
            converter.returns(text, original)
    return _tidy(converter.out), converter.notes


def _declaration_after(lines: List[str], start: int) -> Optional[int]:
    """Returns the first line at or after start that is not an annotation or comment."""
    for index in range(start, len(lines)):
        text = lines[index].strip()
        if text.startswith("#") or _RE_ANNOTATION_LINE.match(lines[index].rstrip()):
            continue
        return index if text else None
    return None


def _member_types(view: List[str]) -> Dict[str, str]:
    """Returns the types written on the variables and constants of a script."""
    return dict(m.groups() for m in map(_RE_TYPED_MEMBER.match, view) if m)


def _without_defaults(signature: str) -> str:
    """Drops default values, so what they hold is not read as a declared type."""
    depth = 0
    in_default = False
    kept = []
    for char in signature:
        if char in ")]}":
            depth -= 1
        # A default ends at the parameter's comma or the list's closing bracket
        if in_default and (depth == 0 or (depth == 1 and char == ",")):
            in_default = False
        elif depth == 1 and char == "=":
            in_default = True
        if char in "([{":
            depth += 1
        if not in_default:
            kept.append(char)
    return "".join(kept)


def _declared_types(
    lines: List[str],
    signatures: Dict[int, Tuple[int, int]],
    target: Optional[int],
    members: Dict[str, str],
) -> Dict[str, str]:
    """Returns the types that apply to the block documenting the line at target.

    A function uses its own signature; anything else uses the member declarations.
    """
    if target not in signatures:
        return members
    end, column = signatures[target]
    parts = lines[target:end] + [lines[end][: column + 1]]
    quote = ""
    masked = []
    for line in parts:
        pos = 0
        while pos < len(line):
            char = line[pos]
            if quote:
                if char == "\\":
                    masked.append("  ")
                    pos += 2
                elif line.startswith(quote, pos):
                    masked.append(" " * len(quote))
                    pos += len(quote)
                    quote = ""
                else:
                    masked.append(" ")
                    pos += 1
            elif char == "#":
                break
            elif char in "\"'":
                quote = char * 3 if line.startswith(char * 3, pos) else char
                masked.append(" " * len(quote))
                pos += len(quote)
            else:
                masked.append(char)
                pos += 1
        masked.append(" ")
    signature = _without_defaults("".join(masked))
    types = dict(_RE_TYPED_PARAM.findall(signature))
    returned = _RE_RETURN_TYPE.search(signature)
    if returned:
        types["return"] = returned.group(1)
    return types


class _SourceLine(str):
    """A line carrying its original 1-based position through migration."""

    def __new__(cls, text: str, original_line: int):
        instance = super().__new__(cls, text)
        instance.original_line = original_line
        return instance


def _convert_tags(source: str) -> Tuple[List[str], List[str]]:
    """Converts the Sphinx tags in every doc block of source."""
    lines = [
        _SourceLine(line, number)
        for number, line in enumerate(source.splitlines(keepends=True), start=1)
    ]
    newline = "\r\n" if "\r\n" in source else "\n"
    view = mask_strings(lines)
    signatures = {
        start: end
        for start, line in enumerate(view)
        if _RE_FUNC.match(line)
        if (end := _scan_signature(lines, start, allow_inline=True)) is not None
    }
    bodies = {end + 1: start for _, start, end in _functions(lines)}
    members = _member_types(view)
    out: List[str] = []
    notes: List[str] = []
    index = 0
    while index < len(lines):
        end = _doc_run_end(view, index)
        if end == index:
            out.append(lines[index])
            index += 1
            continue
        # A body block describes the function it sits in
        target = bodies.get(index, _declaration_after(view, end))
        declared = _declared_types(lines, signatures, target, members)
        block, block_notes = _convert_block(lines[index:end], declared, newline)
        out.extend(block)
        notes.extend(f"line {index + 1}: {note}" for note in block_notes)
        index = end
    return out, notes


def _anchor(lines: List[str], func_index: int) -> Tuple[int, int]:
    """Returns (insert index, top of the comment region) for the function.

    Mirrors update_gdscript_docs.resolve_declaration_block (keep in sync): docs go
    above the annotations and any ordinary comments directly above them.
    """
    top = func_index
    annotations = []
    while top > 0:
        above = lines[top - 1].strip()
        if _RE_ANNOTATION_LINE.match(above):
            annotations.append(top - 1)
        elif not above.startswith("#"):
            break
        top -= 1
    if not annotations:
        return func_index, top
    insert = min(annotations)
    while insert > 0:
        above = lines[insert - 1].strip()
        if not above.startswith("#") or RE_DOC_LINE.match(above):
            break
        insert -= 1
    return insert, top


def _doc_run_start(lines: List[str], end: int) -> int:
    """Returns the index where the contiguous ``##`` lines ending before end begin."""
    start = end
    while start > 0 and RE_DOC_LINE.match(lines[start - 1].rstrip("\r\n")):
        start -= 1
    return start


def _move_one(
    lines: List[str], name: str, func_index: int, sig_end: int
) -> Optional[str]:
    """Moves the body block of one function, editing lines in place.

    A body block is only dropped when the block above already has all its text.

    Returns a note when something needs a manual look.
    """
    start = sig_end + 1
    if _doc_run_end(lines, start) == start:  # Cheap check before masking
        return None
    view = mask_strings(lines)
    end = _doc_run_end(view, start)
    insert, top = _anchor(view, func_index)
    above = _doc_run_start(view, insert)
    if above < insert:
        extra = _unmatched_lines(lines[start:end], lines[above:insert])
        if not extra:
            del lines[start:end]
            return None
        # One line, so a code block does not cut the CI warning short
        missing = " | ".join(entry.replace("\n", " ") for entry in extra)
        return (
            f"'{name}': left the body docstring in place; merge it by hand. "
            f"Not in the block above: {missing}"
        )
    if any(RE_DOC_LINE.match(item.rstrip("\r\n")) for item in view[top:insert]):
        return f"'{name}': doc lines above are detached; fix by hand."
    line = lines[func_index]
    indent = line[: len(line) - len(line.lstrip())]
    newline = line[len(line.rstrip("\r\n")) :]
    # Only the file's last line has no ending; moved up, it needs one
    block = [
        _SourceLine(
            f"{indent}{body.lstrip()}"
            + ("" if body.endswith(("\r", "\n")) else newline),
            body.original_line,
        )
        for body in lines[start:end]
    ]
    del lines[start:end]
    lines[insert:insert] = block
    return None


def _move_body_docstrings(lines: List[str]) -> Tuple[List[str], List[str]]:
    """Moves each in-body doc block above its function, or drops an exact repeat."""
    # Bottom-up, so earlier indices stay valid while lines move
    notes = [_move_one(lines, *func) for func in reversed(_functions(lines))]
    return lines, [note for note in reversed(notes) if note]


def migrate_doc_style(source: str) -> Tuple[str, List[str]]:
    """Converts Sphinx tags, then moves in-body docstrings above declarations.

    Converting first means both copies of a docstring are compared in one form.

    Text that would otherwise be lost stays where it is, with a note, and still
    fails find_style_errors until someone merges it. Running it again on the
    result changes nothing.

    Returns the migrated source and the notes.
    """
    migrated, notes, _ = migrate_doc_style_with_line_numbers(source)
    return migrated, notes


def migrate_doc_style_with_line_numbers(
    source: str,
) -> Tuple[str, List[str], List[int]]:
    """Migrates style and maps each output line to its original line number."""
    converted, tag_notes = _convert_tags(source)
    moved, move_notes = _move_body_docstrings(converted)
    return (
        "".join(moved),
        tag_notes + move_notes,
        [line.original_line for line in moved],
    )
