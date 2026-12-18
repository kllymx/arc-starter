---
name: doctor
description: "Check that ARC itself is working: hooks and folder trust, recent capture and compile, the capture model, sync, remote privacy, .env, and the starter version. Use when the user says check ARC, is ARC working, ARC doctor, or capture seems broken, or when session context shows an ARC health notice. (For the wiki's content, use the lint workflow.)"
metadata:
  short-description: Check ARC's hooks, capture, model, sync, and privacy
---

# doctor: is ARC healthy?

ARC's background capture once failed silently for months. This skill checks the
machinery, not the wiki's content (that's `/lint`).

## 1. Run the check

```bash
uv run python scripts/doctor.py
```

If `uv` is missing, run `python3 scripts/doctor.py --offline` (`python` on Windows)
and treat "uv is not installed" as the first problem to fix. Add `--offline` when
there's no network. The full check makes one tiny model call to confirm the capture
model answers.

## 2. Report in plain language

Lead with one line: healthy, or how many problems. Then, for each `FAIL` and
`warn` line, one sentence on what it means for the person and the fix. Skip the
`ok` lines unless asked. Match the technical level in `context/workspace.md`.

What the checks mean:

| Check | Healthy means |
|---|---|
| hooks | The Claude Code and Codex hooks are wired up, `uv` is installed, and the hooks have run recently |
| trust | Claude Code (and Codex, if used) trust this folder, so the hooks are allowed to run |
| capture | Session capture last succeeded recently and its latest attempt didn't fail |
| compile | The wiki compile last succeeded and its latest attempt didn't fail |
| model | The capture model (`ARC_CLAUDE_MODEL`, default `sonnet`) answers; a dated model ID is a warning because it will retire |
| sync | No unpushed commits; in company mode, work is on your `arc/<slug>` branch with a PR |
| remote | `origin` is a private repo, not public and not the arc-starter template |
| env | `.env` is gitignored and not tracked |
| version | This copy has every update the template has published |

## 3. Offer the fixes

Ask before each one. Never change a remote, a repo's visibility, or git history
without an explicit yes, and never print secrets.

- **uv missing or `.venv` missing:** run `bash setup.sh` (`setup.ps1` on Windows).
- **Hooks missing:** "update arc-starter" (`/update-starter`) restores them.
- **Not trusted:** the person opens the folder in Claude Code (or a local Code tab
  session in the desktop app) and accepts the trust prompt; in Codex, opens `/hooks`
  and trusts the ARC hooks. You can't do this for them.
- **Capture or compile failed:** read the latest errors in `scripts/flush.log` or
  `scripts/compile.log`. A login error means the person runs `claude auth login`.
  A model error means removing a pinned `ARC_CLAUDE_MODEL` or updating arc-starter.
  After fixing, `uv run python scripts/compile.py` compiles anything pending.
- **Unpushed commits, or on shared `main` in company mode:** `/sync`.
- **Remote is public:** offer `gh repo edit <owner>/<repo> --visibility private
  --accept-visibility-change-consequences`. If the repo ever held `.env`, keys must be rotated.
- **origin is the template:** `/sync` sets up the person's own private repo.
- **`.env` tracked:** `git rm --cached .env`, commit, and rotate the keys if the repo
  was ever shared.
- **Updates available:** `/update-starter`.

Run the check again after fixing to confirm.
