---
name: upgrade-to-company
description: Convert a personal ARC second brain into a shared company brain. A deliberate, reviewed ritual that crosses a trust boundary — default-deny, founder-approved, never a one-click switch. Trigger on "make this a company brain", "share this with my team", "upgrade to company", "set up the team version", or "/upgrade-to-company".
metadata:
  short-description: Personal → company brain, with a fail-closed privacy gate
---

# upgrade-to-company

Turn this personal ARC workspace into a **company** (shared) second brain: a single
git-backed source of truth the team clones, with a local-only `private/` tier that
never leaves the founder's machine.

This is a **trust-boundary crossing**, not a storage move. A personal brain
accumulates candid content (comp, equity, health, opinions about named people,
career thoughts) that is safe for one reader and a leak the moment the company can
read it. So the boundary is **structural and fail-closed**: nothing becomes
company-visible until the founder explicitly approves it.

## When to use

Recognize slash command and natural language: "make this a company brain", "share
this with my team", "upgrade to company", "set up the team version".

## Hard rules

- **Default-deny.** Nothing in the personal brain becomes shared until the founder
  approves it in the manifest. When unsure, an item stays private.
- **Never push to a public remote.** Check the new repo's visibility with an explicit
  `-R <owner>/<repo>` and abort if `PUBLIC` (same guardrail as `/sync`).
- **Never push to the arc-starter template.** It stays a fetch-only `upstream`
  remote for `/update-starter`.
- **Never push personal history.** Personal mode auto-commits every session, so old
  commits still hold the notes this flow moves into `private/`. The company repo
  starts from one snapshot commit (Step 5); the old history stays on a local branch.
- **Structure is the boundary.** Privacy is enforced by the `private/` folder +
  `.gitignore`, not by trusting frontmatter or prose.
- **You propose, the founder decides.** The classification pass is a draft manifest
  for human review. You will miss things; the sign-off is the real gate.

## Flow

### Step 0: Preconditions and the safety switch

1. Confirm `/setup` has run (a populated `wiki/` exists). If not, stop and run setup.
2. Switch on company mode **before** touching remotes. Set these two lines in
   `context/sharing.md`:
   - `- Mode: company`
   - `- Sync: pr` (keep `pr` until Step 5 is done, even if the team will use `direct`)

   From now on the session-end hook commits locally but never pushes `main`, and new
   captures land in `private/`. Without this, a session that ends mid-upgrade could
   push the personal history to the new repo.
3. Run `git status`. Commit or set aside unrelated work first, and switch to `main`.

### Step 0b: Set up the shared GitHub home (guided)

This is where the brain will live for the whole team. Walk the founder through it;
don't just dump commands. **Run the preflight first** so you know what you can automate:

```bash
uv run python scripts/github_status.py
```

That reports whether `gh` is installed/authenticated, the login, whether they can
create repos / invite org members, any orgs they already belong to, and how the
remotes relate to the public template.

**Free the `origin` name first.** Most copies started as a clone of the template, so
`origin` may still point at it:

```bash
uv run python scripts/github_status.py --free-origin
```

- `origin` is the template: it becomes a fetch-only `upstream` (pushes disabled), so
  `/update-starter` keeps working and nothing can reach the template.
- `origin` is the founder's own personal backup repo: the script stops and explains.
  Rerun with `--rename-origin-to personal` to keep it under that name. ARC never pushes
  to it again; the company repo becomes `origin`.

**Explain the options in plain language and recommend the org:**

- **GitHub Organization (recommended).** The org owns a fresh **private** repo. Each
  teammate joins with their **own** account: no shared logins, real access control,
  survives anyone leaving. Best for a company brain.
- **Collaborators on a private repo (fine for two people).** Quicker, but ownership is
  tied to one individual; migrate to an org later.
- **Never:** a shared "company account", or using a teammate's existing personal repo.

**Important capability note:** `gh` **cannot create an organization** (there is no
`gh org create`, and org creation isn't in the API for normal accounts). Org creation
is a ~30-second browser step. Everything after it you CAN automate.

**Org path:**
1. If the preflight lists an existing org they want to use, use it. Otherwise tell them:
   "Creating the org is the one step I can't do from here. Open
   <https://github.com/account/organizations/new>, pick the Free plan, name it (e.g.
   `acme-brains`), and tell me the org name when it's done." Wait for confirmation.
2. Create the private repo under the org, wire it as `origin`, and make it the default
   repo for `gh` (otherwise `gh` may pick the `upstream` template for PRs and checks).
   Do not push yet; Step 5 pushes a clean snapshot.
   ```bash
   gh repo create <org>/<repo> --private --source=. --remote=origin
   gh repo set-default <org>/<repo>
   gh repo view <org>/<repo> --json visibility -q .visibility   # must be PRIVATE or INTERNAL
   ```
3. Invite teammates (each keeps their own account):
   - If the preflight shows `admin:org`: `gh api -X PUT orgs/<org>/memberships/<user> -f role=member`
   - Else add them to the repo: `gh api -X PUT repos/<org>/<repo>/collaborators/<user> -f permission=push`
   - Else (no scope / gh limits): point them to the org's People > Invite, or
     `gh auth refresh -s admin:org` then retry.

**Collaborator path (no org):**
```bash
gh repo create <user>/<repo> --private --source=. --remote=origin
gh repo set-default <user>/<repo>
gh api -X PUT repos/<user>/<repo>/collaborators/<teammate> -f permission=push
```

**If `gh` is missing or unauthenticated:** walk them through install
(<https://cli.github.com>) and `gh auth login`, or fall back to creating the repo in the
browser (private, with no README) and `git remote add origin <url>`.

**Always** confirm the result is private
(`gh repo view <owner>/<repo> --json visibility -q .visibility`) and **abort if PUBLIC**.

### Step 1: Create the private tier (if absent)

1. Run the idempotent scaffold helper (creates `private/wiki/{concepts,connections,qa}/`,
   `private/context/`, `private/daily/`, `private/wiki/index.md` + `log.md`, and
   `private/README.md`):
   ```bash
   uv run python scripts/scaffold_private.py
   ```
2. Confirm `.gitignore` excludes `private/` and `.env` (both ship excluded by default).
   If `git ls-files` shows a tracked `.env` file, run `git rm --cached <file>` now.

### Step 2: Classify (the privacy gate)

1. Walk every article in `wiki/`, every file in `context/`, every daily log in
   `daily/`, and every file in `imports/`.
2. Classify each as **shared**, **private**, or **ambiguous**. Reuse the
   `/ai-leverage-brief` taxonomy and `business-snapshot` keep-personal labels.
   Flag as **private-by-default** anything touching: personal finance / comp /
   equity, health, family, candid opinions about named people, credentials or
   secrets, legal, career or exit thoughts.
   - **Daily logs default to private.** They are raw session notes. Propose moving all
     of `daily/` to `private/daily/` unless the founder picks specific logs to share.
   - **Imports** are source documents. Share one only if the founder wants the whole
     team to have the original file; otherwise it moves to `private/imports/`.
   - `context/workspace.md` is per-person setup; keep it, but strip anything personal.
3. Write `private/upgrade-manifest-{date}.md`: a table of
   `path | proposed visibility | reason | excerpt`. **Ambiguous defaults to private.**

### Step 3: Human review

1. Present the manifest. The founder approves, downgrades, or overrides per row.
2. **Move** (do not copy) everything marked private into `private/wiki/`,
   `private/context/`, `private/daily/`, or `private/imports/`, preserving wikilinks.
   Reuse `/link`'s verified-link logic so nothing dangles.
3. Run `/lint` and surface any link from a shared article into a now-private one. A
   shared article referencing a private one is a leak vector; fix or sever it.

### Step 4: Company scaffolding

1. `context/sharing.md` already says `- Mode: company` (Step 0). Ask the founder which
   sync strategy the team wants. `pr` (pull requests, the safe default) or, for a small
   trusted team that wants to move fast without pull requests, `direct` (everyone works
   on `main`; `/sync` rebases + reconciles + pushes main). Recommend `pr` unless they
   ask for direct. Record the choice, but leave the file on `Sync: pr` until Step 5 is
   done.
2. Interview the founder briefly and create team context articles:
   `wiki/concepts/team-roster.md`, `roles.md`, `access-tiers.md`, `ways-of-working.md`.
3. Update `context/overview.md` to read as a company brain (audience = the team).

### Step 5: Snapshot, push the shared base, and onboard the team

`origin` is already wired (Step 0b). Now publish a clean starting point:

1. **Snapshot `main`.** On `main`, run:
   ```bash
   uv run python scripts/github_status.py --snapshot-main
   ```
   It commits the current shareable tree as ONE commit ("Company brain: shared starting
   point") and moves the old personal history to a local-only branch
   `arc-personal-history-<date>`, which ARC never pushes. It refuses (and changes
   nothing) if any `private/` or `.env` file would be included. Check the output:
   `commits_on_branch: 1`, and `git ls-files private` prints nothing.
2. **Push.** Confirm the visibility one more time
   (`gh repo view <owner>/<repo> --json visibility -q .visibility`; abort if PUBLIC), then
   `git push -u origin main`. Never push the `arc-personal-history-*` branch.
3. If the founder chose `direct` in Step 4, change `context/sharing.md` to
   `- Sync: direct` now and commit it.
4. Put the founder on their own personal branch for future sessions (PR strategy):
   `git switch -c arc/<slug>` (get the exact name with
   `uv run python -c "from scripts.config import get_user_branch; print(get_user_branch())"`).
5. **Onboard teammates: they do NOT clone arc-starter; they clone THIS repo.** Tell the
   founder to send each teammate:
   - "You've been added to the `<org>/<repo>` brain. Run `gh auth login` as yourself,
     `git clone` it, open it in your agent (Claude Code, the Code tab of the Claude
     desktop app, or Codex), and say **join the company brain** (`/join-company`)."
   - Each person uses their **own** GitHub account; no shared credentials, ever.
   The `/join-company` flow sets up that person (their environment, private tier, personal
   branch, desktop app options) without re-running the business interview.

### Step 6: Govern and close out

1. Write or refresh `SHARING.md` at the repo root.
2. If the team is on a Claude Team or Enterprise plan, walk the founder through the
   "Team and Enterprise plan checklist" in `SHARING.md` (connectors, feedback and
   training settings, skills, who may use Cowork with the brain folder). These are
   admin settings in Claude, not in this repo.
3. Point desktop-app users at `guides/desktop-and-cowork.md`: the Code tab runs the
   full ARC loop; Cowork can read and capture but can't sync, so a nightly sync task
   in the Code tab closes the loop.
4. Summarize what is now shared, what stayed private (including daily logs), the
   capture-defaults-to-private rule, the local `arc-personal-history-*` branch, and how
   to promote (`/promote`) and sync (`/sync`).
5. Remind the founder: deeper company rollout (permissions, scheduling, orchestration)
   is a separate engagement, not part of this command.

## Out of scope (say plainly if asked)

Multi-user RBAC, encryption at rest, multi-remote selective sync, server-enforced
access. Those belong to a hosted product, not this starter kit.
