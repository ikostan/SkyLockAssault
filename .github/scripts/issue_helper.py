# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/issue_helper.py

"""
Fill in what a new issue is missing: type, parent epic and "blocked by" links.

Run by ``.github/workflows/issue_helper.yml``.

One issue (``--issue 123``, after it is opened or changed):

* sets the issue type from the title prefix, if it has none;
* links the epic named under **Parent epic** in the issue form, if the issue has
  no parent yet;
* links every open issue named under **Blocked by** in the issue form;
* keeps one comment with what only a person can decide, and deletes that comment
  once nothing is left.

Every open issue (``--all``, weekly): the same fixes, with the notes in the run's
summary instead of a comment on each issue. Only an epic whose sub-issues are all
closed gets a new comment; obsolete completion notes are removed.

It never edits a title or description, never removes a type or link, never moves
an issue to another milestone and never closes one. Issues from people without
write access are skipped. ``--dry-run`` only reports.

The one label it removes is ``stale``, from any open issue in a milestone,
whoever wrote it. The stale workflow skips those issues, so it can't do that.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from typing import Any

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
TIMEOUT_SECONDS = 30
PAGE_SIZE = 100
MILESTONE_LIMIT = 7
MARKER = "<!-- issue-helper -->"
BOT_LOGIN = "github-actions[bot]"
STALE_LABEL = "stale"  # Same as stale-issue-label in stale.yml
COMPLETION_NOTE = "All sub-issues are closed. Can this issue be closed too?"
WRITE_PERMISSIONS = {"write", "maintain", "admin"}
TYPES = {
    "BUG": "Bug",
    "FEATURE": "Feature",
    "TASK": "Task",
    "DOCS": "Docs",
    "EPIC": "EPIC",
}

PREFIX = re.compile(r"\s*\[([A-Za-z]+)\]")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
INLINE_CODE = re.compile(r"`[^`\n]*`")
PARENTHESES = re.compile(r"\([^()]*\)")
REFERENCE = re.compile(r"(?<!\w)(?<!/)(?<!&)#(\d+)\b")
NO_VALUE = re.compile(r"[\s_*]*(?:none|unknown|n/a|no response)\b", re.IGNORECASE)
FIELD = r"^\s*[-*]\s+\*\*{name}(?::\*\*|\*\*\s*:)[ \t]*(.*)$"
MENTIONED_BLOCKER = re.compile(
    r"(?<!not )(?<!longer )\bblocked by:?\s+((?:#\d+(?:\s*,\s*|\s+and\s+)?)+)",
    re.IGNORECASE,
)


class GitHub:
    """The few GitHub REST calls the helper needs, for one repository."""

    def __init__(self, repository: str, token: str, dry_run: bool = False) -> None:
        """Remember the repository, the token and whether writing is allowed."""
        self.repository = repository
        self.token = token
        self.dry_run = dry_run
        self.write_access: dict[str, bool] = {}

    def request(self, method: str, path: str, data: dict | None = None) -> Any:
        """Send one request and return the parsed answer, or None if it is empty."""
        request = urllib.request.Request(
            f"{API_URL}/repos/{self.repository}/{path}",
            data=None if data is None else json.dumps(data).encode("utf-8"),
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": API_VERSION,
            },
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
        return json.loads(body) if body else None

    def write(self, method: str, path: str, data: dict | None = None) -> Any:
        """Send a request that changes something, unless this is a dry run."""
        if self.dry_run:
            return None
        return self.request(method, path, data)

    def pages(self, path: str) -> list[dict]:
        """Return every item of a list, over all its pages."""
        items: list[dict] = []
        page = 1
        joiner = "&" if "?" in path else "?"
        while True:
            batch = self.request(
                "GET", f"{path}{joiner}per_page={PAGE_SIZE}&page={page}"
            )
            items += batch
            if len(batch) < PAGE_SIZE:
                return items
            page += 1

    def issue(self, number: int) -> dict | None:
        """Return an issue, or None if the number is a pull request or not found."""
        try:
            found = self.request("GET", f"issues/{number}")
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                return None
            raise
        return None if "pull_request" in found else found

    def open_issues(self, query: str = "") -> list[dict]:
        """Return the open issues, without pull requests."""
        found = self.pages(f"issues?state=open{query}")
        return [issue for issue in found if "pull_request" not in issue]

    def author_can_write(self, issue: dict) -> bool:
        """Check the issue author's effective repository permission."""
        login = (issue.get("user") or {}).get("login")
        if not login:
            return False
        if login in self.write_access:
            return self.write_access[login]
        path = f"collaborators/{urllib.parse.quote(login, safe='')}/permission"
        permission = self.request("GET", path)
        # A failed lookup raises above, so only real answers are remembered.
        can_write = (permission or {}).get("permission") in WRITE_PERMISSIONS
        self.write_access[login] = can_write
        return can_write


def readable_text(body: str | None) -> str:
    """Return the body without code blocks, inline code and HTML comments."""
    kept = []
    fence = ""
    for line in (body or "").replace("\r\n", "\n").split("\n"):
        match = FENCE.match(line)
        if fence:
            closes = match and match[1].startswith(fence) and not match[2].strip()
            fence = "" if closes else fence
        elif match:
            fence = match[1]
        else:
            kept.append(line)
    return INLINE_CODE.sub("", HTML_COMMENT.sub("", "\n".join(kept)))


def type_from_title(title: str) -> str | None:
    """Return the issue type for a title prefix such as ``[BUG]``, if known."""
    match = PREFIX.match(title)
    return TYPES.get(match[1].upper()) if match else None


def field_references(text: str, name: str) -> list[int]:
    """Return the issue numbers in a form line such as ``- **Blocked by**: #12``."""
    match = re.search(
        FIELD.format(name=re.escape(name)), text, re.IGNORECASE | re.MULTILINE
    )
    if not match or NO_VALUE.match(match[1]):
        return []
    value = PARENTHESES.sub("", match[1])
    return list(dict.fromkeys(int(number) for number in REFERENCE.findall(value)))


def mentioned_blockers(text: str) -> list[int]:
    """Return the issue numbers in sentences such as ``blocked by #12 and #13``."""
    found = [
        int(number)
        for group in MENTIONED_BLOCKER.findall(text)
        for number in REFERENCE.findall(group)
    ]
    return list(dict.fromkeys(found))


def finished_epic(issue: dict) -> bool:
    """Tell whether an open issue has sub-issues and all of them are closed."""
    summary = issue.get("sub_issues_summary") or {}
    total = summary.get("total", 0)
    if issue["state"] != "open" or total == 0:
        return False
    return summary.get("completed", 0) == total


def references(numbers: list[int]) -> str:
    """Return issue numbers as text, such as ``#12, #13``."""
    return ", ".join(f"#{number}" for number in numbers)


class Helper:
    """Applies the fixes to issues and collects what happened."""

    def __init__(self, github: GitHub) -> None:
        """Start with an empty report."""
        self.github = github
        self.changes: list[str] = []
        self.notes: list[str] = []
        self.failed = False
        self._issues: dict[int, dict | None] = {}
        self._linked_parents: dict[int, int] = {}

    def remove_stale_label(self, issue: dict) -> None:
        """
        Remove the stale label from an open issue that is in a milestone.

        The stale workflow skips such issues before its own label cleanup, so a
        label added before the issue was planned would stay forever.
        """
        if issue["state"] != "open" or not issue.get("milestone"):
            return
        if all(label["name"] != STALE_LABEL for label in issue.get("labels", [])):
            return
        number = issue["number"]
        try:
            self.github.write("DELETE", f"issues/{number}/labels/{STALE_LABEL}")
        except urllib.error.HTTPError as error:
            # 404: someone else removed it since the issue was read.
            if error.code != 404:
                raise
        else:
            self.changes.append(f"#{number}: {STALE_LABEL} label removed")

    def lookup(self, number: int) -> dict | None:
        """Return an issue by number, asking GitHub only once for each."""
        if number not in self._issues:
            self._issues[number] = self.github.issue(number)
        return self._issues[number]

    def link(self, path: str, data: dict, change: str) -> bool:
        """Add a link; a refusal, such as an existing link, becomes a note."""
        try:
            self.github.write("POST", path, data)
        except urllib.error.HTTPError as error:
            if error.code != 422:
                raise
            self.notes.append(f"{change}: refused by GitHub")
            return False
        else:
            self.changes.append(change)
            return not self.github.dry_run

    def set_type(self, issue: dict) -> None:
        """Set the type from the title prefix if the issue has none."""
        wanted = type_from_title(issue["title"])
        if issue.get("type") or not wanted:
            return
        number = issue["number"]
        answer = self.github.write("PATCH", f"issues/{number}", {"type": wanted})
        # GitHub ignores the type, without an error, if the token may not set it.
        if not self.github.dry_run and not (answer or {}).get("type"):
            raise RuntimeError(f"GitHub did not set the type of #{number}")
        self.changes.append(f"#{number}: type set to {wanted}")

    def link_parent(self, issue: dict, text: str) -> list[str]:
        """Link the epic from the form's Parent epic line if there is no parent."""
        numbers = field_references(text, "Parent epic")
        if issue.get("parent_issue_url") or not numbers:
            return []
        number = issue["number"]
        parent = self.lookup(numbers[0])
        if (
            parent is None
            or parent["number"] == number
            or type_from_title(parent["title"]) != "EPIC"
        ):
            return [
                f"Parent epic #{numbers[0]} is not an epic. Correct the **Parent epic** field."
            ]
        linked = self.link(
            f"issues/{parent['number']}/sub_issues",
            {"sub_issue_id": issue["id"]},
            f"#{number}: linked to epic #{parent['number']}",
        )
        if linked:
            self._linked_parents[number] = parent["number"]
        return []

    def link_blockers(self, issue: dict, text: str) -> list[int]:
        """Link the form's blockers; return open ones only mentioned in the text."""
        number = issue["number"]
        in_form = field_references(text, "Blocked by")
        named = list(dict.fromkeys(in_form + mentioned_blockers(text)))
        if not named:
            return []
        linked = {
            blocker["number"]
            for blocker in self.github.pages(f"issues/{number}/dependencies/blocked_by")
        }
        unlinked = []
        for blocker_number in named:
            if blocker_number in linked or blocker_number == number:
                continue
            blocker = self.lookup(blocker_number)
            if blocker is None or blocker["state"] != "open":
                continue
            if blocker_number not in in_form:
                unlinked.append(blocker_number)
                continue
            self.link(
                f"issues/{number}/dependencies/blocked_by",
                {"issue_id": blocker["id"]},
                f"#{number}: blocked by #{blocker_number} linked",
            )
        return unlinked

    def fix(self, issue: dict) -> list[str]:
        """Apply the fixes to one issue and return its notes for a person."""
        text = readable_text(issue.get("body"))
        self.set_type(issue)
        notes = self.link_parent(issue, text)
        unlinked = self.link_blockers(issue, text)
        if unlinked:
            notes.append(
                f'The text says "blocked by" {references(unlinked)}, but there is no '
                "link. Add it under **Relationships** if it still applies."
            )
        if finished_epic(issue):
            notes.append(COMPLETION_NOTE)
        return notes

    def milestone_note(self, issue: dict) -> list[str]:
        """Return a note if the issue's milestone has too many open issues."""
        milestone = issue.get("milestone")
        if not milestone or issue["state"] != "open":
            return []
        count = len(self.github.open_issues(f"&milestone={milestone['number']}"))
        if count <= MILESTONE_LIMIT:
            return []
        name = milestone["title"].split(":")[0]
        return [f"{name} has {count} open issues; the limit is {MILESTONE_LIMIT}."]

    def sync_comment(
        self,
        number: int,
        notes: list[str],
        cleanup_only: bool = False,
        milestone_issue: dict | None = None,
    ) -> None:
        """Create, update or delete the helper's one comment on an issue."""
        existing = next(
            (
                comment
                for comment in self.github.pages(f"issues/{number}/comments")
                if comment["user"]["login"] == BOT_LOGIN
                and comment["body"].startswith(MARKER)
            ),
            None,
        )
        if cleanup_only and existing is None:
            return
        if milestone_issue is not None:
            notes = notes + self.milestone_note(milestone_issue)
        if cleanup_only and notes and COMPLETION_NOTE not in existing["body"]:
            return
        body = "\n".join([MARKER, "**Issue helper**", ""] + [f"- {n}" for n in notes])
        if notes and existing is None:
            self.github.write("POST", f"issues/{number}/comments", {"body": body})
            self.changes.append(f"#{number}: comment added")
        elif notes and existing["body"].replace("\r\n", "\n").strip() != body:
            path = f"issues/comments/{existing['id']}"
            self.github.write("PATCH", path, {"body": body})
            self.changes.append(f"#{number}: comment updated")
        elif not notes and existing is not None:
            self.github.write("DELETE", f"issues/comments/{existing['id']}")
            self.changes.append(f"#{number}: comment deleted, nothing left to do")

    def parent_number(self, issue: dict) -> int | None:
        """Return the local parent number, rejecting foreign or malformed URLs."""
        try:
            url = urllib.parse.urlsplit(issue.get("parent_issue_url") or "")
        except ValueError:
            return None
        expected = f"/repos/{self.github.repository}/issues/"
        if (
            url.scheme != "https"
            or url.netloc.lower() != "api.github.com"
            or not url.path.lower().startswith(expected.lower())
            or url.query
            or url.fragment
        ):
            return None
        number = url.path[len(expected) :]
        return int(number) if number.isascii() and number.isdigit() else None

    def reconcile_parent(self, number: int, weekly: bool = False) -> None:
        """Refresh and reconcile an open parent whose author has write access."""
        parent = self.github.issue(number)
        if (
            parent is None
            or parent["state"] != "open"
            or not self.github.author_can_write(parent)
        ):
            return
        notes = self.fix(parent) + self.milestone_note(parent)
        self.sync_comment(
            number, notes, cleanup_only=weekly and not finished_epic(parent)
        )
        self.notes += [f"#{number}: {note}" for note in notes]

    def run_one(self, number: int) -> None:
        """Handle one issue and reconcile its trusted local parent."""
        issue = self.github.issue(number)
        if issue is None:
            self.notes.append(f"#{number} is not an issue")
            return
        self.remove_stale_label(issue)
        if not self.github.author_can_write(issue):
            self.notes.append(f"#{number}: skipped, the author has no write access")
            return
        if issue["state"] == "closed":
            self.sync_comment(number, [])
        else:
            notes = self.fix(issue) + self.milestone_note(issue)
            self.sync_comment(number, notes)
            self.notes += [f"#{number}: {note}" for note in notes]
        parent_number = self._linked_parents.get(number) or self.parent_number(issue)
        if parent_number is not None and parent_number != number:
            self.reconcile_parent(parent_number)

    def run_all(self) -> None:
        """Handle every open issue, with the notes in the summary only."""
        issues = self.github.open_issues()
        self._issues.update({issue["number"]: issue for issue in issues})
        milestones: Counter[str] = Counter()
        for issue in issues:
            if issue.get("milestone"):
                milestones[issue["milestone"]["title"].split(":")[0]] += 1
            try:
                self.remove_stale_label(issue)
                if not self.github.author_can_write(issue):
                    continue
                notes = self.fix(issue)
                self.sync_comment(
                    issue["number"],
                    notes,
                    cleanup_only=not finished_epic(issue),
                    milestone_issue=issue,
                )
            except (OSError, RuntimeError) as error:
                # One bad issue must not stop the rest; the run still fails.
                self.failed = True
                notes = [f"failed: {error}"]
            self.notes += [f"#{issue['number']}: {note}" for note in notes]
        for number in set(self._linked_parents.values()):
            try:
                self.reconcile_parent(number, weekly=True)
            except (OSError, RuntimeError) as error:
                self.failed = True
                self.notes.append(f"#{number}: failed: {error}")
        self.notes += [
            f"{name}: {count} open issues, the limit is {MILESTONE_LIMIT}"
            for name, count in milestones.items()
            if count > MILESTONE_LIMIT
        ]


def report(helper: Helper) -> str:
    """Return the run's summary as Markdown."""
    title = "Would change (dry run)" if helper.github.dry_run else "Changed"
    lines = ["## Issue helper", ""]
    for heading, items in ((title, helper.changes), ("For you", helper.notes)):
        lines += [f"### {heading}", ""]
        lines += [f"- {item}" for item in items] or ["Nothing."]
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Read the arguments, run the helper and write the summary."""
    parser = argparse.ArgumentParser(description="Fill in what issues are missing.")
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--issue", type=int, help="handle this issue")
    scope.add_argument("--all", action="store_true", help="handle all open issues")
    parser.add_argument("--dry-run", action="store_true", help="change nothing")
    args = parser.parse_args(argv)

    repository = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GH_TOKEN")
    if not repository or not token:
        parser.error("GITHUB_REPOSITORY and GH_TOKEN must be set")

    helper = Helper(GitHub(repository, token, args.dry_run))
    try:
        if args.all:
            helper.run_all()
        else:
            helper.run_one(args.issue)
    finally:
        summary = report(helper)
        print(summary)
        if path := os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(path, "a", encoding="utf-8") as file:
                file.write(summary)
    return 1 if helper.failed else 0


if __name__ == "__main__":
    sys.exit(main())
