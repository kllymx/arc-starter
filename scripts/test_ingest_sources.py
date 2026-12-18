#!/usr/bin/env python3
"""Tests for scripts/ingest_sources.py: config, fetch windows, dedupe, file
names, the privacy tier, redaction, and a dry run against recorded Granola and
Google Drive responses (scripts/fixtures/ingest_sources/). Stdlib only; every
workspace is a temp folder."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import scripts.ingest_sources as ingest  # noqa: E402

FIXTURES = PROJECT_ROOT / "scripts" / "fixtures" / "ingest_sources"
GRANOLA = FIXTURES / "granola_get_meetings.txt"
DRIVE = FIXTURES / "drive_search_and_read.json"
ITEM = FIXTURES / "item_example.md"
NOW = datetime(2026, 12, 17, 22, 0, tzinfo=timezone.utc)

CONFIG = """# Connected sources

- Backfill: 10 days

## Granola
- Kind: meetings
- Watch: all my meetings

## Google Drive
- Watch: folder "Strategy" (id 1AbC)
- Watch: folder "Google Meet" (meeting notes by Gemini)

## Slack
- Watch: #sales
- Status: off
"""


def assert_equal(actual, expected, message: str) -> None:
    if actual != expected:
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r}")


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def make_ws(tmp: str, mode: str = "personal") -> ingest.Workspace:
    root = Path(tmp) / "ws"
    (root / "context").mkdir(parents=True)
    (root / "context" / "sharing.md").write_text(f"# Sharing\n\n- Mode: {mode}\n- Sync: pr\n")
    for tier in ([root, root / "private"] if mode == "company" else [root]):
        (tier / "wiki" / "concepts").mkdir(parents=True, exist_ok=True)
    config = root / ("private/context" if mode == "company" else "context") / "sources.md"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(CONFIG)
    return ingest.Workspace.at(root)


def granola_items() -> list[dict]:
    return ingest.parse_granola(GRANOLA.read_text(encoding="utf-8"))


def drive_items() -> tuple[list[dict], list[dict]]:
    return ingest.parse_drive(json.loads(DRIVE.read_text(encoding="utf-8")))


def finish(ws: ingest.Workspace, rel: str) -> None:
    """Stand in for the agent: fill every section of a staged note."""
    path = ws.root / rel
    text = re.sub(r"<!-- ARC:.*?-->", "Filled in.", path.read_text(encoding="utf-8"))
    path.write_text(text, encoding="utf-8")


def test_config_parse() -> None:
    config = ingest.parse_config(CONFIG)
    assert_equal(config["backfill_days"], 10, "Backfill setting")
    names = [s["name"] for s in config["sources"]]
    assert_equal(names, ["granola", "google-drive", "slack"], "source names are slugs of the headings")
    drive = config["sources"][1]
    assert_equal(drive["kind"], "doc", "Google Drive defaults to docs")
    assert_equal(len(drive["watch"]), 2, "repeated Watch lines build a list")
    assert_equal(config["sources"][2]["enabled"], False, "Status: off disables a source")
    assert_equal(config["errors"], [], "valid config has no errors")
    bad = ingest.parse_config("## Mystery tool\n- Watch: everything\n")
    assert_true(bad["errors"] and "Kind" in bad["errors"][0], "unknown connector without Kind is an error")


def test_status_windows() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        now = NOW.astimezone()
        report = ingest.status(ws, now=now)
        assert_equal(report["config"], "context/sources.md", "personal config path")
        granola = report["sources"][0]
        assert_equal(granola["since"], ingest.iso_z(NOW - timedelta(days=10)), "first run uses the backfill window")
        assert_true("digest_days" in report["sources"][2], "digest sources list the days to digest")
        assert_true(len(report["sources"][2]["digest_days"]) <= ingest.MAX_DIGEST_DAYS, "digest days are capped")
        assert_true(not ws.state_file.exists(), "status never creates state")

        state = {"version": 1, "sources": {"granola": {"last_run": "2026-12-17T20:00:00Z"}}, "items": {}}
        ws.state_file.parent.mkdir(parents=True)
        ws.state_file.write_text(json.dumps(state))
        granola = ingest.status(ws, now=now)["sources"][0]
        assert_equal(granola["since"], "2026-12-17T18:00:00Z", "later runs start at the last run minus the overlap")


def test_granola_dry_run_writes_nothing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        result = ingest.stage(ws, "granola", granola_items(), dry_run=True, now=NOW)
        assert_equal(result["counts"], {"new": 2, "updated": 0, "unchanged": 0, "skipped": 1}, "dry run counts")
        assert_equal(result["skipped"][0]["reason"], "no notes or text yet", "unsummarized meeting is skipped")
        assert_equal(
            [i["article"] for i in result["items"]],
            [
                "wiki/concepts/2026-12-15-weekly-pipeline-review.md",
                "wiki/concepts/2026-12-16-hiring-sync-founding-engineer.md",
            ],
            "dated meeting note paths",
        )
        assert_true(not (ws.root / "imports").exists(), "dry run writes no raw copies")
        assert_true(not ws.state_file.exists(), "dry run writes no state")
        assert_equal(list((ws.root / "wiki" / "concepts").iterdir()), [], "dry run writes no notes")


def test_granola_stage_personal() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        (ws.root / "wiki" / "concepts" / "jordan-patel.md").write_text("---\ntitle: Jordan Patel\n---\n")
        (ws.root / "wiki" / "concepts" / "northwind.md").write_text("---\ntitle: Northwind\n---\n")
        result = ingest.stage(ws, "granola", granola_items(), now=NOW)
        first = result["items"][0]
        assert_equal(first["raw"], "imports/sources/granola/2026-12-15-weekly-pipeline-review.md", "raw path")
        assert_equal(first["redactions"], 1, "the spoken password is redacted")
        assert_equal(first["people"]["Jordan Patel"], "jordan-patel", "existing person article is suggested")
        assert_equal(first["companies"]["northwind.example"], "northwind", "company found from the email domain")
        assert_equal(first["companies"].get("example.com"), None, "no article for the other domain yet")

        raw = (ws.root / first["raw"]).read_text(encoding="utf-8")
        meta, _ = ingest.parse_frontmatter(raw)
        assert_equal(meta["source_id"], "granola:not_a1b2c3d4e5f6g7", "raw copy carries the source key")
        assert_true("Tr0ub4dor" not in raw and "[redacted]" in raw, "secret never reaches the raw copy")
        assert_true("@" not in raw.split("---", 2)[1], "no email addresses in the raw frontmatter")

        note = (ws.root / first["article"]).read_text(encoding="utf-8")
        meta, _ = ingest.parse_frontmatter(note)
        assert_equal(meta["type"], "meeting", "meeting note type")
        assert_equal(meta["date"], "2026-12-15", "meeting date from the calendar start")
        assert_true("[[jordan-patel|Jordan Patel]]" in note, "participants link to person articles")
        assert_true("- [[northwind]]" in note, "Related links the company")
        for section in ("## Participants", "## Decisions", "## Action items"):
            assert_true(section in note, f"meeting note has {section}")
        assert_true("Tr0ub4dor" not in note and "@" not in note, "no secrets or emails in the note")

        second = (ws.root / result["items"][1]["raw"]).read_text(encoding="utf-8")
        assert_true("## My notes" in second, "private notes are kept with the summary")

        state = json.loads(ws.state_file.read_text())
        assert_equal(state["sources"]["granola"]["runs"], 1, "run recorded")
        assert_equal(state["items"]["granola:not_a1b2c3d4e5f6g7"]["status"], "staged", "item staged")
        assert_true("granola:not_o5p6q7r8s9t0u1" not in state["items"], "skipped items stay unrecorded")


def test_dedupe_and_updates() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        first = ingest.stage(ws, "granola", granola_items(), now=NOW)
        again = ingest.stage(ws, "granola", granola_items(), now=NOW + timedelta(hours=1))
        assert_equal(again["counts"], {"new": 0, "updated": 0, "unchanged": 2, "skipped": 1}, "rerun is a no-op")

        items = granola_items()
        items[0]["updated"] = "2026-12-16T09:00:00-05:00"
        same = ingest.stage(ws, "granola", items, now=NOW + timedelta(hours=2))
        assert_equal(same["counts"]["unchanged"], 2, "a new updated_at alone is not a change")

        items[0]["body"] += "\n- Avery: book the pilot kickoff."
        changed = ingest.stage(ws, "granola", items, now=NOW + timedelta(hours=3))
        assert_equal(changed["counts"]["updated"], 1, "edited notes come back as updated")
        updated = changed["items"][0]
        assert_equal(updated["article"], first["items"][0]["article"], "an update keeps the note's path")
        assert_equal(updated["raw"], first["items"][0]["raw"], "an update rewrites the same raw copy")
        assert_true(updated["article_exists"], "the agent is told to update, not create")
        assert_true("book the pilot kickoff" in (ws.root / updated["raw"]).read_text(), "raw copy refreshed")


def test_reconcile_marks_finished_notes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        result = ingest.stage(ws, "granola", granola_items(), now=NOW)
        pending = ingest.status(ws, now=NOW)["pending"]
        assert_equal(len(pending), 2, "unfinished notes are pending")
        finish(ws, result["items"][0]["article"])
        report = ingest.status(ws, now=NOW)
        assert_equal([p["key"] for p in report["pending"]], ["granola:not_h8i9j0k1l2m3n4"], "finished note leaves pending")
        state = json.loads(ws.state_file.read_text())
        assert_equal(state["items"]["granola:not_a1b2c3d4e5f6g7"]["status"], "ingested", "status reconciled")


def test_company_mode_lands_private() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp, mode="company")
        report = ingest.status(ws, now=NOW)
        assert_equal(report["config"], "private/context/sources.md", "company config is per person")
        assert_equal(report["lands_in"], "private", "company material lands in private/")
        result = ingest.stage(ws, "granola", granola_items(), now=NOW)
        for item in result["items"]:
            assert_true(item["raw"].startswith("private/imports/sources/granola/"), f"raw is private: {item['raw']}")
            assert_true(item["article"].startswith("private/wiki/concepts/"), f"note is private: {item['article']}")
        assert_true(not (ws.root / "imports").exists(), "nothing in the shared imports/")
        assert_equal(list((ws.root / "wiki" / "concepts").iterdir()), [], "nothing in the shared wiki/")

        # The person promotes one note, then the source changes and the state file is lost.
        note = result["items"][0]["article"]
        finish(ws, note)
        shared = ws.root / note[len("private/"):]
        (ws.root / note).rename(shared)
        ws.state_file.unlink()
        items = granola_items()
        items[0]["body"] += "\n- Late addition."
        changed = ingest.stage(ws, "granola", items, now=NOW + timedelta(days=1))
        update = next(i for i in changed["items"] if i["key"] == "granola:not_a1b2c3d4e5f6g7")
        assert_equal(update["status"], "updated", "the promoted note is recognised from its frontmatter")
        assert_equal(update["shared_article"], ws.rel(shared), "the agent is told where the shared note is")
        assert_true(update["article"].startswith("private/"), "the update still lands privately first")
        assert_true("Late addition" not in shared.read_text(), "the shared note is untouched")


def test_shared_config_fallback_warns() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp, mode="company")
        private_config = ws.root / "private" / "context" / "sources.md"
        (ws.root / "context" / "sources.md").write_text(private_config.read_text())
        private_config.unlink()
        report = ingest.status(ws, now=NOW)
        assert_equal(report["config"], "context/sources.md", "falls back to the shared file")
        assert_true(report["warnings"], "and says to move it to private/")


def test_drive_fixture() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        items, pre = drive_items()
        reasons = {s["title"]: s["reason"] for s in pre}
        assert_equal(reasons.get("Customer contract.pdf"), "content not fetched", "unread file is reported")
        assert_equal(reasons.get("Whiteboard.heic"), "no readable text", "image without text is reported")
        assert_true(all("Board materials" != i["title"] for i in items), "folders are ignored")
        result = ingest.stage(ws, "google-drive", items, pre_skipped=pre, now=NOW)
        by_title = {i["title"]: i for i in result["items"]}
        doc = by_title["Q1 operating plan"]
        assert_equal(doc["article"], "wiki/concepts/doc-q1-operating-plan.md", "doc summary path")
        assert_equal(doc["redactions"], 1, "API key in the doc is redacted")
        gemini = by_title["Weekly pipeline review"]
        assert_equal(gemini["kind"], "meeting", "Gemini notes become a meeting note")
        assert_equal(gemini["date"], "2026-12-15", "meeting date from the Gemini title")
        skipped = {s["title"]: s["reason"] for s in result["skipped"]}
        assert_true("credentials" in skipped.get("Team passwords and API keys", ""), "credential docs are never ingested")
        note = (ws.root / doc["article"]).read_text()
        meta, _ = ingest.parse_frontmatter(note)
        assert_equal(meta["type"], "source", "doc note type")
        assert_true(meta["source_url"].startswith("https://docs.google.com/"), "doc note keeps the source link")
        assert_true("sk-proj" not in note and "sk-proj" not in (ws.root / doc["raw"]).read_text(), "no key on disk")


def test_same_meeting_from_two_notetakers() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        granola = ingest.stage(ws, "granola", granola_items(), now=NOW)
        items, pre = drive_items()
        drive = ingest.stage(ws, "google-drive", items, pre_skipped=pre, now=NOW)
        gemini = next(i for i in drive["items"] if i["kind"] == "meeting")
        assert_equal(gemini["possible_duplicate"], granola["items"][0]["article"], "Gemini notes point at the Granola note")
        assert_true(gemini["article"] != granola["items"][0]["article"], "and never overwrite it")
        assert_equal(granola["items"][0]["possible_duplicate"], None, "the first note has no duplicate")


def test_empty_run_moves_the_window() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        out = io.StringIO()
        with redirect_stdout(out):
            code = ingest.main(["--root", str(ws.root), "stage", "--source", "granola"])
        assert_equal(code, 0, "stage without input")
        assert_equal(json.loads(out.getvalue())["counts"]["new"], 0, "nothing staged")
        state = json.loads(ws.state_file.read_text())
        assert_true(state["sources"]["granola"]["last_run"], "the run is recorded so the next window starts here")


def test_name_collisions() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        hand_written = ws.root / "wiki" / "concepts" / "2026-12-15-weekly-pipeline-review.md"
        hand_written.write_text("---\ntitle: My own notes\n---\n")
        result = ingest.stage(ws, "granola", granola_items(), now=NOW)
        path = result["items"][0]["article"]
        assert_true(re.fullmatch(r"wiki/concepts/2026-12-15-weekly-pipeline-review-[0-9a-f]{6}\.md", path), path)
        assert_equal(hand_written.read_text(), "---\ntitle: My own notes\n---\n", "hand-written note untouched")


def test_second_computer_dedupe() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        ingest.stage(ws, "granola", granola_items(), now=NOW)
        shutil.rmtree(ws.work_dir)
        again = ingest.stage(ws, "granola", granola_items(), now=NOW + timedelta(days=1))
        assert_equal(again["counts"]["unchanged"], 2, "raw copies in git stop re-ingesting on another machine")


def test_redaction() -> None:
    samples = {
        "aws AKIAABCDEFGHIJKLMNOP here": "AWS key",
        "token ghp_" + "a" * 36: "GitHub token",
        "xoxb-1234567890-abcdefghij": "Slack token",
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345": "bearer token",
        "postgres://admin:s3cretpass@db.internal:5432/app": "[redacted]",
        "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----": "private key",
        "the wifi password is Sunflower-42.": "[redacted]",
    }
    for text, marker in samples.items():
        clean, count = ingest.redact(text)
        assert_true(count >= 1 and marker in clean, f"{text!r} -> {clean!r}")
    for text in ("password: discussed the reset flow", "We talked about API keys and rotation."):
        clean, count = ingest.redact(text)
        assert_equal((clean, count), (text, 0), "ordinary prose is left alone")
    clean, _ = ingest.redact("password is Sunflower-42.")
    assert_true(clean.endswith("[redacted]."), "trailing punctuation survives")


def test_item_files_and_cli_inbox() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = make_ws(tmp)
        inbox = ws.inbox / "fireflies"
        inbox.mkdir(parents=True)
        shutil.copy(ITEM, inbox / "call.md")
        out = io.StringIO()
        with redirect_stdout(out):
            code = ingest.main(["--root", str(ws.root), "stage", "--source", "fireflies", "--input", str(inbox)])
        result = json.loads(out.getvalue())
        assert_equal(code, 0, "CLI exit code")
        item = result["items"][0]
        assert_equal(item["article"], "wiki/concepts/2026-12-17-customer-onboarding-call.md", "item file path")
        assert_equal(sorted(item["people"]), ["Avery Chen", "Riley Brooks"], "participants parsed from the item file")
        assert_true(not inbox.exists(), "processed inbox files are removed")
        assert_true(ws.inbox.exists(), "the inbox itself stays")

        out = io.StringIO()
        with redirect_stdout(out):
            code = ingest.main(["--root", str(ws.root), "status"])
        assert_equal(code, 0, "status exit code")
        assert_equal(len(json.loads(out.getvalue())["pending"]), 1, "status lists the unfinished note")


def test_granola_format_change_is_loud() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "granola.txt"
        path.write_text('{"meetings": [{"id": "not_x"}]}')
        try:
            ingest.read_input(path, "granola")
        except ValueError as exc:
            assert_true("item files" in str(exc), "error says what to do instead")
        else:
            raise AssertionError("an unparseable Granola response must not stage nothing silently")


def test_participant_parsing() -> None:
    people = ingest.parse_granola_participants(
        "Avery Chen (note creator) from Northwind (avery@northwind.example), Sam (sam@example.com), Pat Lee"
    )
    assert_equal(
        people,
        [
            {"name": "Avery Chen", "email": "avery@northwind.example", "org": "Northwind", "note_creator": True},
            {"name": "Sam", "email": "sam@example.com"},
            {"name": "Pat Lee"},
        ],
        "Granola known_participants",
    )


def main() -> int:
    os.environ.pop("ARC_MODE", None)
    tests = [
        test_config_parse,
        test_status_windows,
        test_granola_dry_run_writes_nothing,
        test_granola_stage_personal,
        test_dedupe_and_updates,
        test_reconcile_marks_finished_notes,
        test_company_mode_lands_private,
        test_shared_config_fallback_warns,
        test_drive_fixture,
        test_same_meeting_from_two_notetakers,
        test_empty_run_moves_the_window,
        test_name_collisions,
        test_second_computer_dedupe,
        test_redaction,
        test_item_files_and_cli_inbox,
        test_granola_format_change_is_loud,
        test_participant_parsing,
    ]
    for test in tests:
        test()
        print(f"ok {test.__name__}")
    print(f"All {len(tests)} tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
