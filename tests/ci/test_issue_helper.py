# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_issue_helper.py
"""Tests for .github/scripts/issue_helper.py and its workflow. No network."""

import importlib.util
import urllib.error
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT_ROOT / ".github/scripts/issue_helper.py"
WORKFLOW = PROJECT_ROOT / ".github/workflows/issue_helper.yml"
STALE_WORKFLOW = PROJECT_ROOT / ".github/workflows/stale.yml"

SPEC = importlib.util.spec_from_file_location("issue_helper", SCRIPT)
issue_helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(issue_helper)

FORM = """### Dependencies

- **Parent epic**: #100
- **Blocked by**: #11, #12
- **Blocks**: #13
"""


def make_issue(number, title="[TASK] Something", **fields):
    """Return an issue with the fields the helper reads."""
    issue = {
        "id": number * 1000,
        "number": number,
        "title": title,
        "body": "",
        "state": "open",
        "type": {"name": "Task"},
        "milestone": None,
        "parent_issue_url": None,
        "sub_issues_summary": {"total": 0, "completed": 0},
        "author_association": "OWNER",
        "user": {"login": "author"},
    }
    issue.update(fields)
    return issue


def http_error(code):
    """Return the error urllib raises for an HTTP status."""
    return urllib.error.HTTPError("url", code, "refused", {}, None)


class FakeGitHub(issue_helper.GitHub):
    """Answers from memory and records every write."""

    def __init__(self, *issues, dry_run=False):
        """Hold the given issues, with no links or comments yet."""
        super().__init__("owner/repo", "token", dry_run)
        self.stored = {issue["number"]: issue for issue in issues}
        self.linked = {}
        self.comments = {}
        self.writes = []
        self.fail = {}
        self.ignore_type = False
        self.permissions = {"author": "admin"}

    def request(self, method, path, data=None):
        """Answer one request."""
        if path in self.fail:
            raise http_error(self.fail[path])
        if method != "GET":
            self.writes.append((method, path, data))
            if self.ignore_type:
                return {}
            reply = dict(data or {})
            if "type" in reply:
                reply["type"] = {"name": reply["type"]}
            return reply
        return self._get(path)

    def _get(self, path):
        """Answer a read request."""
        path, _, query = path.partition("?")
        if path == "issues":
            return self._open_issues(query)
        parts = path.split("/")
        if parts[0] == "collaborators":
            return {"permission": self.permissions.get(parts[1], "none")}
        number = int(parts[1])
        if len(parts) == 2:
            if number not in self.stored:
                raise http_error(404)
            return self.stored[number]
        if parts[2] == "comments":
            return self.comments.get(number, [])
        return [{"number": n} for n in self.linked.get(number, [])]

    def _open_issues(self, query):
        """Return open issues, optionally filtered by milestone."""
        found = [i for i in self.stored.values() if i["state"] == "open"]
        wanted = [p[10:] for p in query.split("&") if p.startswith("milestone=")]
        if wanted:
            found = [
                i
                for i in found
                if i["milestone"] and str(i["milestone"]["number"]) == wanted[0]
            ]
        return found


def run(github, number=None):
    """Run the helper for one issue, or for all of them, and return it."""
    helper = issue_helper.Helper(github)
    if number is None:
        helper.run_all()
    else:
        helper.run_one(number)
    return helper


def bot_comment(body, login="github-actions[bot]"):
    """Return an existing comment that starts with the helper's marker."""
    return {
        "id": 77,
        "user": {"login": login},
        "body": f"{issue_helper.MARKER}\n{body}",
    }


@pytest.mark.parametrize(
    "title, expected",
    [
        ("[BUG] Volume resets", "Bug"),
        ("[feature] New map", "Feature"),
        ("[TASK] Split Globals", "Task"),
        ("[DOCS] Test guide", "Docs"),
        ("[EPIC]: Phase 3", "EPIC"),
        ("[BUG/TASK] Calibrate", None),
        ("[CHORE] Cleanup", None),
        ("Add multiplayer", None),
        ("Fix the [BUG] prefix", None),
    ],
)
def test_type_from_title(title, expected):
    """Only a known prefix at the start of the title gives a type."""
    assert issue_helper.type_from_title(title) == expected


@pytest.mark.parametrize(
    "line, expected",
    [
        ("- **Blocked by**: #11, #12", [11, 12]),
        ("- **Blocked by:** #11 and #11", [11]),
        ("* **blocked by**: #11 (after #99)", [11]),
        ("- **Blocked by**: none", []),
        ("- **Blocked by**: none (#99 is done)", []),
        ("- **Blocked by**: _No response_", []),
        ("- **Blocked by**: unknown", []),
        ("- **Blocked by**:", []),
        ("- **Blocked by**:\n- **Blocks**: #13", []),
        ("- **Blocked by**: other/repo#11", []),
        ("- **Blocks**: #13", []),
    ],
)
def test_field_references(line, expected):
    """The form line gives its own issue numbers and nothing else."""
    assert issue_helper.field_references(line, "Blocked by") == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Milestone 42, blocked by #11 (checker) and #12.", [11]),
        ("Blocked by #11, #12 and #13.", [11, 12, 13]),
        ("Not blocked by #11.", []),
        ("No longer blocked by #11.", []),
        ("Blocks #11.", []),
    ],
)
def test_mentioned_blockers(text, expected):
    """Plain sentences are read cautiously: only numbers right after the words."""
    assert issue_helper.mentioned_blockers(text) == expected


def test_readable_text_drops_code_and_comments():
    """A template quoted in an issue isn't read as the issue's own form."""
    body = (
        "Before\r\n````markdown\r\n```text\r\n- **Blocked by**: #11\r\n```\r\n"
        "- **Parent epic**: #100\r\n````\r\n<!-- blocked by #12 -->\r\n"
        "`blocked by #13`\r\nAfter"
    )
    text = issue_helper.readable_text(body)
    assert "#" not in text
    assert "Before" in text and "After" in text


def test_readable_text_accepts_an_empty_body():
    """GitHub sends null for an issue without a description."""
    assert issue_helper.readable_text(None) == ""


def test_new_issue_gets_type_parent_and_blockers():
    """The three fixes are sent with the right IDs, and no comment is needed."""
    github = FakeGitHub(
        make_issue(1, "[BUG] Broken", type=None, body=FORM),
        make_issue(11),
        make_issue(12),
        make_issue(100, "[EPIC] Big"),
    )
    run(github, 1)
    assert github.writes == [
        ("PATCH", "issues/1", {"type": "Bug"}),
        ("POST", "issues/100/sub_issues", {"sub_issue_id": 1000}),
        ("POST", "issues/1/dependencies/blocked_by", {"issue_id": 11000}),
        ("POST", "issues/1/dependencies/blocked_by", {"issue_id": 12000}),
    ]


def test_second_run_changes_nothing():
    """An issue that already has everything is left alone."""
    github = FakeGitHub(
        make_issue(1, body=FORM, parent_issue_url="https://x/issues/100"),
        make_issue(11),
        make_issue(12),
    )
    github.linked[1] = [11, 12]
    helper = run(github, 1)
    assert not github.writes
    assert not helper.changes and not helper.notes


def test_existing_type_and_parent_are_kept():
    """A type or parent chosen by a person wins over the title and the form."""
    github = FakeGitHub(
        make_issue(
            1, "[BUG] Broken", body=FORM, parent_issue_url="https://x/issues/200"
        ),
        make_issue(100, "[EPIC] Big"),
    )
    run(github, 1)
    assert not github.writes


@pytest.mark.parametrize(
    "number, parent",
    [(100, None), (100, make_issue(100, "[TASK] Not an epic")), (1, None)],
)
@pytest.mark.parametrize("old", [None, "old note"])
def test_parent_must_be_an_epic(number, parent, old):
    """A missing, non-epic or self parent is reported in the comment and summary."""
    issues = [make_issue(1, body=f"- **Parent epic**: #{number}")]
    github = FakeGitHub(*issues + ([parent] if parent else []))
    github.comments[1] = [bot_comment(old)] if old else []
    helper = run(github, 1)
    note = f"Parent epic #{number} is not an epic. Correct the **Parent epic** field."
    assert [write[:2] for write in github.writes] == [
        ("PATCH", "issues/comments/77") if old else ("POST", "issues/1/comments")
    ]
    assert note in github.writes[0][2]["body"]
    assert helper.notes == [f"#1: {note}"]


def test_weekly_run_reports_invalid_parent_without_comment():
    """An invalid parent on an ordinary issue is reported only in the summary."""
    github = FakeGitHub(make_issue(1, body="- **Parent epic**: #100"))
    helper = run(github)
    assert not github.writes
    assert helper.notes == [
        "#1: Parent epic #100 is not an epic. Correct the **Parent epic** field."
    ]


def test_closed_missing_and_own_numbers_are_not_blockers():
    """Only other, open issues are linked; a pull request isn't an issue."""
    github = FakeGitHub(
        make_issue(1, body="- **Blocked by**: #1, #11, #12, #999"),
        make_issue(11, state="closed"),
        make_issue(12, pull_request={}),
    )
    run(github, 1)
    assert not github.writes


def test_blocker_named_only_in_a_sentence_gets_a_comment():
    """Free text is never turned into a link."""
    github = FakeGitHub(make_issue(1, body="Blocked by #11."), make_issue(11))
    run(github, 1)
    assert [write[:2] for write in github.writes] == [("POST", "issues/1/comments")]
    assert '"blocked by" #11' in github.writes[0][2]["body"]


@pytest.mark.parametrize("count, warns", [(7, False), (8, True)])
def test_milestone_warning_starts_above_the_limit(count, warns):
    """Seven open issues are fine; pull requests don't count."""
    milestone = {"number": 5, "title": "Milestone 27.5: Something"}
    issues = [make_issue(n, milestone=milestone) for n in range(1, count + 1)]
    github = FakeGitHub(*issues, make_issue(50, milestone=milestone, pull_request={}))
    helper = run(github, 1)
    expected = ["#1: Milestone 27.5 has 8 open issues; the limit is 7."]
    assert helper.notes == (expected if warns else [])
    assert len(github.writes) == (1 if warns else 0)


@pytest.mark.parametrize("old, method", [("old note", "PATCH"), (None, "POST")])
def test_only_one_comment_is_kept(old, method):
    """The existing comment is updated; a new one is added only without it."""
    github = FakeGitHub(make_issue(1, body="Blocked by #11."), make_issue(11))
    github.comments[1] = [bot_comment(old)] if old else []
    run(github, 1)
    assert [write[0] for write in github.writes] == [method]


def test_same_comment_is_not_saved_again():
    """An unchanged note causes no write."""
    github = FakeGitHub(make_issue(1, body="Blocked by #11."), make_issue(11))
    run(github, 1)
    body = github.writes.pop()[2]["body"]
    github.comments[1] = [
        {"id": 77, "user": {"login": "github-actions[bot]"}, "body": body}
    ]
    run(github, 1)
    assert not github.writes


def test_comment_is_deleted_when_nothing_is_left():
    """An outdated note doesn't stay on the issue."""
    github = FakeGitHub(make_issue(1))
    github.comments[1] = [bot_comment("old note")]
    run(github, 1)
    assert github.writes == [("DELETE", "issues/comments/77", None)]


def test_comments_of_other_people_are_never_touched():
    """The marker alone isn't enough: the comment must be the bot's own."""
    github = FakeGitHub(make_issue(1))
    github.comments[1] = [bot_comment("copied", login="someone")]
    run(github, 1)
    assert not github.writes


@pytest.mark.parametrize("completed, asks", [(3, False), (4, True)])
def test_closing_a_sub_issue_checks_its_epic(completed, asks):
    """The epic gets a comment once its last sub-issue is closed."""
    github = FakeGitHub(
        make_issue(
            1,
            state="closed",
            parent_issue_url="https://api.github.com/repos/owner/repo/issues/100",
        ),
        make_issue(
            100,
            "[EPIC] Big",
            type={"name": "EPIC"},
            sub_issues_summary={"total": 4, "completed": completed},
        ),
    )
    run(github, 1)
    paths = [write[1] for write in github.writes]
    assert paths == (["issues/100/comments"] if asks else [])


@pytest.mark.parametrize("association", ["NONE", "CONTRIBUTOR", "FIRST_TIMER"])
def test_issues_from_strangers_are_skipped(association):
    """People without write access can't make the helper link anything."""
    issues = (
        make_issue(1, type=None, body=FORM, author_association=association),
        make_issue(100, "[EPIC] Big"),
        make_issue(11),
    )
    for number in (1, None):
        github = FakeGitHub(*issues)
        github.permissions["author"] = "none"
        run(github, number)
        assert not github.writes


@pytest.mark.parametrize("association", ["MEMBER", "COLLABORATOR"])
@pytest.mark.parametrize("permission", ["read", "triage", "none"])
@pytest.mark.parametrize("number", [1, None])
def test_read_only_authors_cannot_direct_links(association, permission, number):
    """Association does not grant write access to the helper."""
    github = FakeGitHub(
        make_issue(1, type=None, body=FORM, author_association=association),
        make_issue(11),
        make_issue(100, "[EPIC] Big"),
    )
    github.permissions["author"] = permission
    run(github, number)
    assert not github.writes


@pytest.mark.parametrize("permission", ["write", "maintain", "admin"])
@pytest.mark.parametrize("number", [1, None])
def test_authors_with_write_access_are_processed(permission, number):
    """Effective write access permits processing regardless of association."""
    github = FakeGitHub(make_issue(1, type=None, author_association="NONE"))
    github.permissions["author"] = permission
    run(github, number)
    assert github.writes == [("PATCH", "issues/1", {"type": "Task"})]


@pytest.mark.parametrize("number", [1, None])
def test_deleted_author_is_skipped(number):
    """An issue without an author cannot be authorized."""
    github = FakeGitHub(make_issue(1, type=None, user=None))
    run(github, number)
    assert not github.writes


def test_closed_issue_does_not_process_parent_without_write_access():
    """A trusted sub-issue author cannot authorize an untrusted parent."""
    github = FakeGitHub(
        make_issue(
            1,
            state="closed",
            parent_issue_url="https://api.github.com/repos/owner/repo/issues/100",
        ),
        make_issue(100, "[EPIC] Big", type=None, user={"login": "reader"}),
    )
    github.permissions["reader"] = "read"
    run(github, 1)
    assert not github.writes


@pytest.mark.parametrize("state", ["open", "closed"])
@pytest.mark.parametrize(
    "url",
    [
        "https://api.github.com/repos/other/repo/issues/100",
        "https://api.github.com/repos/owner/other/issues/100",
        "https://example.com/repos/owner/repo/issues/100",
        "https://api.github.com/repos/owner/repo/issues/not-a-number",
        "https://[invalid",
    ],
)
def test_foreign_or_invalid_parent_is_not_reconciled(state, url):
    """A parent URL must identify an issue in the current repository."""
    github = FakeGitHub(
        make_issue(1, state=state, parent_issue_url=url),
        make_issue(100, "[EPIC] Big"),
    )
    github.comments[100] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    run(github, 1)
    assert not github.writes


def test_reopened_child_reconciles_parent_diagnostics():
    """Remove completion while retaining current blocker and milestone notes."""
    milestone = {"number": 5, "title": "Milestone 9: Full"}
    github = FakeGitHub(
        make_issue(
            1, parent_issue_url="https://api.github.com/repos/owner/repo/issues/100"
        ),
        make_issue(
            100,
            "[EPIC] Big",
            body="Blocked by #11.",
            milestone=milestone,
            sub_issues_summary={"total": 2, "completed": 1},
        ),
        make_issue(11),
        *[make_issue(n, milestone=milestone) for n in range(20, 27)],
    )
    github.comments[100] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    run(github, 1)
    assert len(github.writes) == 1
    method, path, data = github.writes[0]
    assert (method, path) == ("PATCH", "issues/comments/77")
    assert issue_helper.COMPLETION_NOTE not in data["body"]
    assert '"blocked by" #11' in data["body"]
    assert "Milestone 9 has 8 open issues" in data["body"]


@pytest.mark.parametrize(
    "parent_state, permission", [("closed", "admin"), ("open", "read")]
)
def test_reopened_child_does_not_change_closed_or_untrusted_parent(
    parent_state, permission
):
    """Reconciliation requires an open parent with a trusted author."""
    github = FakeGitHub(
        make_issue(
            1, parent_issue_url="https://api.github.com/repos/owner/repo/issues/100"
        ),
        make_issue(
            100, "[EPIC] Big", state=parent_state, user={"login": "parent-author"}
        ),
    )
    github.permissions["parent-author"] = permission
    github.comments[100] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    run(github, 1)
    assert not github.writes


@pytest.mark.parametrize("weekly", [False, True])
def test_new_link_reconciles_fresh_parent(weekly):
    """The parent is re-fetched after linking, rather than using cached data."""

    class LinkingGitHub(FakeGitHub):
        """Simulate a parent update after linking a sub-issue."""

        def request(self, method, path, data=None):
            """Update the parent summary after linking a sub-issue."""
            result = super().request(method, path, data)
            if method == "POST" and path == "issues/100/sub_issues":
                self.stored[100] = {
                    **self.stored[100],
                    "sub_issues_summary": {"total": 2, "completed": 1},
                }
            return result

    github = LinkingGitHub(
        make_issue(100, "[EPIC] Big", sub_issues_summary={"total": 1, "completed": 1}),
        make_issue(1, body="- **Parent epic**: #100"),
    )
    github.comments[100] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    run(github, None if weekly else 1)
    assert ("POST", "issues/100/sub_issues", {"sub_issue_id": 1000}) in github.writes
    assert ("DELETE", "issues/comments/77", None) in github.writes


def test_refused_parent_link_does_not_reconcile_parent():
    """Only a successful link identifies a new parent to reconcile."""
    github = FakeGitHub(
        make_issue(1, body="- **Parent epic**: #100"),
        make_issue(100, "[EPIC] Big"),
    )
    github.fail["issues/100/sub_issues"] = 422
    github.comments[100] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    run(github, 1)
    assert not github.writes


def test_weekly_removes_only_obsolete_completion_comments():
    """Weekly cleanup preserves diagnostics and does not create unfinished comments."""
    github = FakeGitHub(
        make_issue(1, body="Blocked by #11."),
        make_issue(2, body="Blocked by #11."),
        make_issue(3),
        make_issue(11),
    )
    github.comments[1] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    github.comments[3] = [bot_comment(issue_helper.COMPLETION_NOTE)]
    run(github)
    assert [write[:2] for write in github.writes] == [
        ("PATCH", "issues/comments/77"),
        ("DELETE", "issues/comments/77"),
    ]
    assert '"blocked by" #11' in github.writes[0][2]["body"]
    assert issue_helper.COMPLETION_NOTE not in github.writes[0][2]["body"]


def test_weekly_deletes_stale_blocker_comment():
    """A closed blocker no longer warrants an ordinary issue's helper comment."""
    github = FakeGitHub(
        make_issue(1, body="Blocked by #11."),
        make_issue(11, state="closed"),
    )
    github.comments[1] = [bot_comment('The text says "blocked by" #11.')]
    run(github)
    assert github.writes == [("DELETE", "issues/comments/77", None)]


def test_weekly_preserves_ordinary_comments_with_current_notes():
    """Weekly cleanup neither updates valid notes nor deletes milestone notes."""
    milestone = {"number": 5, "title": "Milestone 9: Full"}
    github = FakeGitHub(
        make_issue(1, body="Blocked by #11."),
        make_issue(2, body="Blocked by #12.", milestone=milestone),
        make_issue(3, body="Blocked by #11."),
        make_issue(11),
        make_issue(12, state="closed"),
        *[make_issue(n, milestone=milestone) for n in range(20, 27)],
    )
    github.comments[1] = [bot_comment("Previous blocker note")]
    github.comments[2] = [bot_comment("Previous milestone and blocker notes")]
    run(github)
    assert not github.writes


def test_weekly_run_continues_after_permission_lookup_failure():
    """An authorization error fails the run without blocking other issues."""
    github = FakeGitHub(
        make_issue(1, type=None, user={"login": "unavailable"}),
        make_issue(2, type=None),
    )
    github.fail["collaborators/unavailable/permission"] = 403
    helper = run(github)
    assert [write[1] for write in github.writes] == ["issues/2"]
    assert helper.failed
    assert helper.notes[0].startswith("#1: failed:")


def test_weekly_run_looks_up_each_author_once():
    """Issues by the same author share one permission request."""
    github = FakeGitHub(*(make_issue(n) for n in range(1, 5)))
    lookups = []
    original = github.request

    def counting_request(method, path, data=None):
        """Record collaborator lookups while forwarding requests."""
        if path.startswith("collaborators/"):
            lookups.append(path)
        return original(method, path, data)

    github.request = counting_request
    run(github)
    assert lookups == ["collaborators/author/permission"]


def test_failed_permission_lookup_is_not_remembered():
    """A later issue by the same author asks again after a failed lookup."""
    github = FakeGitHub(make_issue(1), make_issue(2))
    path = "collaborators/author/permission"
    github.fail[path] = 403
    with pytest.raises(urllib.error.HTTPError):
        github.author_can_write(github.stored[1])
    del github.fail[path]
    assert github.author_can_write(github.stored[2])


def test_ignored_type_is_an_error():
    """GitHub drops the type silently if the token may not set it."""
    github = FakeGitHub(make_issue(1, type=None))
    github.ignore_type = True
    with pytest.raises(RuntimeError, match="did not set the type of #1"):
        run(github, 1)


def test_refused_link_becomes_a_note():
    """A link someone added at the same moment doesn't fail the run."""
    github = FakeGitHub(make_issue(1, body="- **Blocked by**: #11"), make_issue(11))
    github.fail["issues/1/dependencies/blocked_by"] = 422
    helper = run(github, 1)
    assert not helper.changes
    assert helper.notes == ["#1: blocked by #11 linked: refused by GitHub"]


def test_weekly_run_fixes_all_and_comments_only_on_finished_epics():
    """Notes for the other issues go to the summary, not to each issue."""
    milestone = {"number": 5, "title": "Milestone 9: Full"}
    fillers = [make_issue(n, milestone=milestone) for n in range(20, 28)]
    github = FakeGitHub(
        make_issue(1, type=None),
        make_issue(2, body="Blocked by #1."),
        make_issue(100, "[EPIC] Big", sub_issues_summary={"total": 2, "completed": 2}),
        *fillers,
    )
    helper = run(github)
    assert [write[:2] for write in github.writes] == [
        ("PATCH", "issues/1"),
        ("POST", "issues/100/comments"),
    ]
    assert "Milestone 9: 8 open issues, the limit is 7" in helper.notes
    assert any(note.startswith("#2: The text says") for note in helper.notes)


def test_weekly_run_continues_after_a_failure():
    """One bad issue is reported, and the others are still handled."""
    github = FakeGitHub(make_issue(1, type=None), make_issue(2, type=None))
    github.fail["issues/1"] = 500
    helper = run(github)
    assert [write[1] for write in github.writes] == ["issues/2"]
    assert helper.failed
    assert helper.notes[0].startswith("#1: failed:")


def test_dry_run_reports_without_writing():
    """A dry run lists the same changes and sends none of them."""
    github = FakeGitHub(
        make_issue(1, type=None, body=FORM),
        make_issue(11),
        make_issue(12),
        make_issue(100, "[EPIC] Big"),
        dry_run=True,
    )
    helper = run(github, 1)
    assert not github.writes
    assert len(helper.changes) == 4
    assert "Would change (dry run)" in issue_helper.report(helper)


def test_lists_are_read_to_the_last_page(monkeypatch):
    """A list longer than one page is complete."""
    github = issue_helper.GitHub("owner/repo", "token")
    pages = {1: [{}] * issue_helper.PAGE_SIZE, 2: [{}] * 3}
    monkeypatch.setattr(
        github,
        "request",
        lambda method, path: pages[int(path.rsplit("page=", 1)[1])],
    )
    assert len(github.pages("issues?state=open")) == issue_helper.PAGE_SIZE + 3


PLANNED = {"number": 5, "title": "Milestone 1: Test"}


def stale_issue(**fields):
    """Return a planned issue that still carries the stale label."""
    fields = {"milestone": PLANNED, "labels": [{"name": "stale"}]} | fields
    return make_issue(1, **fields)


def label_removals(github):
    """Return the paths of the labels the helper deleted."""
    return [
        path
        for method, path, _ in github.writes
        if method == "DELETE" and "/labels/" in path
    ]


@pytest.mark.parametrize("number", [1, None], ids=["one issue", "all issues"])
@pytest.mark.parametrize("login", ["author", "outsider"])
def test_planned_issue_loses_the_stale_label(number, login):
    """A milestone clears the label, whoever wrote the issue."""
    github = FakeGitHub(stale_issue(user={"login": login}))
    helper = run(github, number)
    assert label_removals(github) == ["issues/1/labels/stale"]
    assert "#1: stale label removed" in helper.changes


@pytest.mark.parametrize(
    "fields",
    [
        {"milestone": None},
        {"state": "closed"},
        {"labels": [{"name": "bug"}]},
    ],
    ids=["no milestone", "closed", "not stale"],
)
def test_other_issues_keep_their_labels(fields):
    """Only an open, planned issue with the stale label is changed."""
    github = FakeGitHub(stale_issue(**fields))
    run(github, 1)
    assert not label_removals(github)


def test_dry_run_keeps_the_stale_label():
    """A dry run reports the removal without making it."""
    github = FakeGitHub(stale_issue(), dry_run=True)
    helper = run(github, 1)
    assert not github.writes
    assert "#1: stale label removed" in helper.changes


def test_stale_label_already_removed_is_not_an_error():
    """Losing a race with another removal is fine."""
    github = FakeGitHub(stale_issue())
    github.fail["issues/1/labels/stale"] = 404
    helper = run(github)
    assert not helper.failed
    assert "#1: stale label removed" not in helper.changes


def test_refused_stale_label_removal_fails_the_run():
    """Any other refusal is reported."""
    github = FakeGitHub(stale_issue())
    github.fail["issues/1/labels/stale"] = 500
    assert run(github).failed


def test_stale_label_matches_the_stale_workflow():
    """Both files name the same label."""
    job = yaml.safe_load(STALE_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["stale"]
    (step,) = job["steps"]
    assert issue_helper.STALE_LABEL == step["with"]["stale-issue-label"]


@pytest.mark.parametrize("failed, code", [(False, 0), (True, 1)])
def test_main_writes_the_summary(monkeypatch, tmp_path, failed, code):
    """The report reaches the run's summary, and a failure sets the exit code."""
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GH_TOKEN", "token")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(
        issue_helper.Helper, "run_all", lambda self: setattr(self, "failed", failed)
    )
    assert issue_helper.main(["--all"]) == code
    assert "## Issue helper" in summary.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def workflow():
    """Parse the workflow once for all tests in this module."""
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_workflow_permissions(workflow):
    """The job can write to issues and only read the code."""
    job = workflow["jobs"]["issue-helper"]
    assert workflow["permissions"] == {"contents": "read"}
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    assert "timeout-minutes" in job


def test_workflow_runs_by_hand_as_a_dry_run(workflow):
    """A run by hand changes nothing unless dry_run is switched off."""
    # PyYAML parses the bare `on:` key as boolean True.
    inputs = workflow[True]["workflow_dispatch"]["inputs"]
    assert inputs["dry_run"]["default"] is True


def test_workflow_passes_values_through_the_environment(workflow):
    """No expression is pasted into the shell script, and no issue text is used."""
    steps = workflow["jobs"]["issue-helper"]["steps"]
    assert all("${{" not in step.get("run", "") for step in steps)
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "event.issue.title" not in text and "event.issue.body" not in text
