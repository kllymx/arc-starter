#!/usr/bin/env python3
"""Tests for the ARC plugin prototype: brain discovery, the hooks, and migration.

    python3 plugins/arc/scripts/test_plugin.py

Stdlib only. Builds throwaway brains and git repos under a temp folder. The
migration tests build a pre-plugin copy from this checkout's own root files,
which are the template's framework files.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
REPO = PLUGIN.parent.parent
SAMPLE = REPO / "examples" / "sample-brain"
HOOK = PLUGIN / "hooks" / "arc-hook.sh"
sys.path.insert(0, str(PLUGIN))

from scripts import arc_brain  # noqa: E402

GIT_ENV = {
    "GIT_AUTHOR_NAME": "ARC Test", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "ARC Test", "GIT_COMMITTER_EMAIL": "test@example.com",
}


def clean_env(**extra: str) -> dict:
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), **GIT_ENV}
    env.update(extra)
    return env


def run_hook(event: str, payload: dict, **env: str) -> str:
    base = clean_env(CLAUDE_PLUGIN_ROOT=str(PLUGIN), **env)
    proc = subprocess.run(
        ["bash", str(HOOK), event], input=json.dumps(payload), env=base,
        capture_output=True, text=True, timeout=60, cwd="/",
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=clean_env(), capture_output=True, text=True, check=True
    ).stdout


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="arc-plugin-test-"))
        self.saved = {k: os.environ.get(k) for k in (
            "ARC_BRAIN", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_OPTION_BRAIN_DIR",
            "CLAUDE_PLUGIN_OPTION_OUTSIDE_BRAIN")}
        for key in self.saved:
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sample_brain(self, name: str = "brain") -> Path:
        brain = self.tmp / name
        shutil.copytree(SAMPLE, brain)
        return brain


class BrainDiscovery(Base):
    def test_marker_found_from_subfolder(self) -> None:
        brain = self.sample_brain()
        found, how = arc_brain.find_brain(brain / "wiki" / "concepts")
        self.assertEqual((found, how), (brain.resolve(), "cwd"))

    def test_legacy_markers_count_as_a_brain(self) -> None:
        legacy = self.tmp / "legacy"
        (legacy / "context").mkdir(parents=True)
        (legacy / "wiki").mkdir()
        (legacy / "context" / "overview.md").write_text("x")
        (legacy / "wiki" / "index.md").write_text("x")
        self.assertEqual(arc_brain.find_brain(legacy)[0], legacy.resolve())
        self.assertFalse(arc_brain.has_legacy_framework(legacy))
        (legacy / "hooks").mkdir()
        (legacy / "hooks" / "session-start.sh").write_text("#")
        self.assertTrue(arc_brain.has_legacy_framework(legacy))

    def test_outside_a_brain_finds_nothing(self) -> None:
        self.assertEqual(arc_brain.find_brain(self.tmp), (None, "none"))

    def test_env_wins(self) -> None:
        brain = self.sample_brain()
        os.environ["ARC_BRAIN"] = str(brain)
        self.assertEqual(arc_brain.find_brain(self.tmp), (brain.resolve(), "env"))

    def test_project_dir_counts_when_claude_moved_away(self) -> None:
        brain = self.sample_brain()
        os.environ["CLAUDE_PROJECT_DIR"] = str(brain)
        self.assertEqual(arc_brain.find_brain(self.tmp)[0], brain.resolve())

    def test_configured_brain_only_when_allowed(self) -> None:
        brain = self.sample_brain()
        os.environ["CLAUDE_PLUGIN_OPTION_BRAIN_DIR"] = str(brain)
        self.assertEqual(arc_brain.find_brain(self.tmp), (None, "none"))
        self.assertEqual(
            arc_brain.find_brain(self.tmp, allow_configured=True),
            (brain.resolve(), "configured"),
        )

    def test_cwd_brain_beats_configured_brain(self) -> None:
        home_brain, team_brain = self.sample_brain("home"), self.sample_brain("team")
        os.environ["CLAUDE_PLUGIN_OPTION_BRAIN_DIR"] = str(home_brain)
        found, how = arc_brain.find_brain(team_brain, allow_configured=True)
        self.assertEqual((found, how), (team_brain.resolve(), "cwd"))


class Hooks(Base):
    def test_session_start_outside_brain_prints_nothing(self) -> None:
        out = run_hook("session-start", {"cwd": str(self.tmp), "source": "startup",
                                         "hook_event_name": "SessionStart"})
        self.assertEqual(out, "")

    def test_session_start_loads_context(self) -> None:
        brain = self.sample_brain()
        env_file = self.tmp / "env"
        out = run_hook("session-start", {"cwd": str(brain / "wiki"), "source": "clear",
                                         "hook_event_name": "SessionStart"},
                       CLAUDE_ENV_FILE=str(env_file))
        context = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("## ARC brain", context)
        self.assertIn(f"Brain folder: {brain.resolve()}", context)
        self.assertIn("Example Co", context)
        self.assertIn("[[pricing]]", context)
        self.assertIn(f"export ARC_BRAIN={brain.resolve()}", env_file.read_text())
        self.assertEqual((brain / ".arc" / ".gitignore").read_text(), "*\n!.gitignore\n!brain.json\n")

    def test_configured_brain_needs_outside_brain_option(self) -> None:
        brain = self.sample_brain()
        payload = {"cwd": str(self.tmp), "source": "clear", "hook_event_name": "SessionStart"}
        self.assertEqual(run_hook("session-start", payload,
                                  CLAUDE_PLUGIN_OPTION_BRAIN_DIR=str(brain)), "")
        out = run_hook("session-start", payload, CLAUDE_PLUGIN_OPTION_BRAIN_DIR=str(brain),
                       CLAUDE_PLUGIN_OPTION_OUTSIDE_BRAIN="context")
        self.assertIn("plugin's brain_dir option", out)

    def test_legacy_brain_gets_notice_and_no_capture(self) -> None:
        brain = self.sample_brain()
        (brain / "hooks").mkdir()
        (brain / "hooks" / "session-start.sh").write_text("#")
        out = run_hook("session-start", {"cwd": str(brain), "source": "startup",
                                         "hook_event_name": "SessionStart"})
        self.assertIn("arc:migrate", out)
        run_hook("session-end", {"cwd": str(brain), "session_id": "s",
                                 "hook_event_name": "SessionEnd", "reason": "other"})
        self.assertFalse((brain / ".arc" / "spool").exists())

    def test_session_end_hands_off_to_worker(self) -> None:
        brain = self.sample_brain()
        start = time.monotonic()
        run_hook("session-end", {"cwd": str(brain), "session_id": "s1",
                                 "transcript_path": str(self.tmp / "missing.jsonl"),
                                 "hook_event_name": "SessionEnd", "reason": "other"})
        self.assertLess(time.monotonic() - start, 1.5)
        log = brain / ".arc" / "logs" / "worker.log"
        for _ in range(100):
            if log.exists() and "git sync finished" in log.read_text():
                break
            time.sleep(0.1)
        text = log.read_text()
        self.assertIn("session_end for session s1", text)
        self.assertIn("skip capture: no transcript", text)
        self.assertEqual(list((brain / ".arc" / "spool").glob("*.json")), [])

    def test_non_session_end_payload_is_ignored(self) -> None:
        brain = self.sample_brain()
        run_hook("session-end", {"cwd": str(brain), "hook_event_name": "Stop"})
        self.assertFalse((brain / ".arc" / "spool").exists())


class Migration(Base):
    MIGRATE = PLUGIN / "scripts" / "migrate.py"

    def legacy_copy(self) -> Path:
        """A pre-plugin copy: this checkout's root files, without the prototype."""
        copy = self.tmp / "legacy"
        files = git(REPO, "ls-files", "-z").split("\0")
        for rel in filter(None, files):
            if rel.startswith(("plugins/", "examples/", ".claude-plugin/")) or \
               rel == ".github/workflows/plugin-prototype.yml":
                continue
            dest = copy / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / rel, dest)
        git(copy.parent, "init", "-q", "-b", "main", str(copy))
        git(copy, "add", "-A")
        git(copy, "commit", "-qm", "template")
        (copy / "wiki" / "concepts" / "pricing.md").write_text("# Pricing\n")
        (copy / "scripts" / "lint.py").write_text((copy / "scripts" / "lint.py").read_text() + "# mine\n")
        skill = copy / ".claude" / "skills" / "my-report" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: my-report\ndescription: x\n---\nRun `uv run python scripts/x.py`.\n")
        with open(copy / "CLAUDE.md", "a") as handle:
            handle.write("\n## My working style\n\nShort answers.\n")
        git(copy, "add", "-A")
        git(copy, "commit", "-qm", "founder work")
        (copy / "scripts" / "state.json").write_text("{}")
        return copy

    def migrate(self, brain: Path, *args: str) -> str:
        proc = subprocess.run(
            [sys.executable, str(self.MIGRATE), *args, "--brain", str(brain)],
            env=clean_env(), capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        return proc.stdout

    def test_manifest_covers_this_checkouts_framework_files(self) -> None:
        manifest = json.loads((PLUGIN / "migration" / "framework-blobs.json").read_text())
        copy = self.legacy_copy()
        plan = json.loads(self.migrate(copy, "plan", "--json"))
        self.assertEqual(plan["preserve"], ["scripts/lint.py"],
                         "framework files changed since framework-blobs.json was generated; "
                         "regenerate it with migrate.py manifest")
        self.assertIn("hooks/session-start.sh", manifest["paths"])

    def test_plan_apply_rollback(self) -> None:
        brain = self.legacy_copy()
        before = git(brain, "rev-parse", "HEAD").strip()
        plan = json.loads(self.migrate(brain, "plan", "--json"))
        self.assertIn("hooks/session-start.sh", plan["remove"])
        self.assertEqual(plan["custom"], [".claude/skills/my-report/SKILL.md"])
        self.assertEqual(plan["custom_using_framework"], [".claude/skills/my-report/SKILL.md"])
        self.assertIn("wiki/concepts/pricing.md", plan["keep"])

        self.migrate(brain, "apply", "--no-install")
        self.assertEqual(git(brain, "branch", "--show-current").strip(), "arc/migrate-to-plugin")
        self.assertEqual(git(brain, "rev-parse", "main").strip(), before)
        tracked = set(git(brain, "ls-files").split())
        self.assertFalse(any(p.startswith(("hooks/", "scripts/", ".codex/")) for p in tracked))
        self.assertIn("arc-legacy/scripts/lint.py", tracked)
        self.assertIn(".claude/skills/my-report/SKILL.md", tracked)
        self.assertIn(".arc/brain.json", tracked)
        self.assertTrue((brain / ".arc" / "state" / "state.json").exists())
        settings = json.loads((brain / ".claude" / "settings.json").read_text())
        self.assertNotIn("hooks", settings)
        self.assertTrue(settings["enabledPlugins"]["arc@arc-starter"])
        self.assertTrue(settings["extraKnownMarketplaces"]["arc-starter"]["autoUpdate"])
        self.assertIn("### My working style", (brain / "CLAUDE.md").read_text())
        self.assertFalse(arc_brain.has_legacy_framework(brain))

        self.migrate(brain, "rollback")
        self.assertEqual(git(brain, "branch", "--show-current").strip(), "main")
        self.assertEqual(git(brain, "rev-parse", "HEAD").strip(), before)
        self.assertEqual(git(brain, "status", "--porcelain"), "")
        self.assertTrue((brain / "scripts" / "state.json").exists())

    def test_rollback_after_merge_reverts(self) -> None:
        brain = self.legacy_copy()
        before_tree = git(brain, "rev-parse", "HEAD^{tree}").strip()
        self.migrate(brain, "apply", "--no-install")
        git(brain, "switch", "-q", "main")
        git(brain, "merge", "-q", "--ff-only", "arc/migrate-to-plugin")
        self.migrate(brain, "rollback")
        self.assertEqual(git(brain, "rev-parse", "HEAD^{tree}").strip(), before_tree)
        self.assertEqual(git(brain, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
