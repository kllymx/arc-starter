# Sharing your ARC brain with your team

This file governs how ARC works as a **company brain** shared across more than one
person. Solo? You don't need this yet — keep using ARC in personal mode and run
`/upgrade-to-company` when you're ready to bring teammates in.

## The model in one paragraph

The brain lives in **one shared git repo** that is the single source of truth.
Everyone clones it. The brain grows through a deliberate promotion step, not by
everyone's agent writing into the shared canon at once. Anything personal stays in a
local `private/` folder that is gitignored and never reaches the shared repo.

## The three things that make a brain "company" instead of "personal"

1. **Where it lives** — a private GitHub repo, not a local-only folder and not a
   cloud-synced shared folder. Dropbox/Drive corrupt concurrent markdown edits and
   lose history; git is the sync layer.
2. **Who writes the canon** — `main` is the source of truth. Captures land locally;
   approved knowledge is promoted into the shared `wiki/`. Designate a curator
   (usually the founder at first).
3. **What stays private** — the `private/` tier is gitignored from the shared repo, so
   personal context never leaves your machine through the company remote.

## How company mode actually behaves

When `context/sharing.md` says `- Mode: company` (set by `/upgrade-to-company`):

- New auto-captured knowledge compiles into **`private/wiki/`**, not the shared
  `wiki/`. The privacy default is fail-closed.
- Your raw session logs go to **`private/daily/`**, not the shared `daily/`. A daily
  log is a summary of everything said in a session, so it is personal by default.
- Your local retrieval and session-start context still span **both** tiers, so your
  own connections keep surfacing. Teammates only ever see the shared `wiki/`.
- Knowledge reaches the shared wiki only via **`/promote`**, which re-checks for
  sensitive content and asks you to confirm before moving anything.

## What is shared vs private

| Shared (in the company repo)        | Private (local only, in `private/`)        |
|-------------------------------------|--------------------------------------------|
| `wiki/` company knowledge           | personal finance, comp, equity             |
| `context/` company snapshot         | health, family                             |
| team roster, roles, ways of working | candid opinions about named people         |
| product, customers, process docs    | career / exit thoughts                     |
|                                     | raw session logs (`private/daily/`)        |
|                                     | credentials, secrets (also use `.env`)     |

When in doubt, it goes private. You can always `/promote` later; you can't un-leak.

## Daily use

- **Work normally.** New captures compile into `private/wiki/` by default.
- **Promote** durable, shareable knowledge with `/promote` (re-checks for sensitive
  content, asks you to confirm, moves it into shared `wiki/`, fixes links).
- **Sync** with `/sync` — it puts you on your branch, integrates teammates' work, and
  opens/updates your PR. ARC reminds you at the start of each session (and near end of
  day) when you have unsynced work.
- **Curate.** `/garden` and `/link` draft changes for review and never auto-apply.

## Multiplayer: branches, PRs, and conflicts

When several people use the brain at once, nobody pushes straight to `main`:

- **Everyone gets a personal branch** `arc/<you>`. Your sessions auto-commit and push
  that branch (Claude Code does it at session end, including in the desktop app's Code
  tab; on Codex and in Cowork you run `/sync`, or a nightly sync task does). The hook
  will not push `main` in company mode — that protects the shared base.
- **`main` is integrated through PRs.** `/sync` rebases your branch onto the latest
  `main`, pushes, and opens or updates a pull request. Review and merge when ready;
  ARC never auto-merges.
- **Conflicts are reconciled, not lost.** The wiki is additive, so when two people edit
  the same article `/reconcile` keeps **both** sides (union), and only asks you to
  decide when there's a genuine contradiction (a reversed decision, a changed number).
  If either version is marked private, the merged result stays private.
- **Stay current.** Pull/sync at the start of a work block so you build on teammates'
  latest. ARC's start-of-session reminder will nudge you when `main` has moved.

This works the same on Claude Code, Cursor, and Codex: the commands are identical. Only
the automatic session-end push is Claude Code only; Codex and Cowork cover it with
`/sync` or the nightly sync task. (On both harnesses, the background compile that
follows a captured session also commits and pushes your branch when it finishes.)

## Where the shared repo lives (and how people access it)

The company brain is **one private repo that everyone accesses with their own GitHub
account**. You do not need — and should not create — a shared "company login".

- **Best: a GitHub Organization.** Create a free org (a ~30-second browser step at
  <https://github.com/account/organizations/new> — the CLI can't create orgs), then your
  agent does the rest: `gh repo create <org>/arc-brain --private` and invites. Add each
  person as an org member. The org owns the repo, so it survives anyone leaving, and you
  get real access control. `/upgrade-to-company` walks you through all of this.
- **Quick (two people): collaborators.** One private repo with the second person added
  under Settings → Collaborators by their GitHub username. Fine to start; move to an org
  as the team grows.
- **Never:** a shared account both log into (shared password, broken 2FA, lost
  attribution), or using one person's existing personal repo as the shared home.

Each person authenticates as themselves (`gh auth login`, or their own SSH key / token).
GitHub grants access based on org membership or collaborator status — no one logs in as
anyone else.

## How the company repo starts

- **One clean commit.** `/upgrade-to-company` pushes a single snapshot of the
  shareable tree. Your personal-mode history (which still holds old drafts of notes
  you kept private) stays on a local branch, `arc-personal-history-<date>`, that ARC
  never pushes.
- **The template stays read-only.** If your copy started as a clone of arc-starter,
  the template becomes a fetch-only `upstream` remote. `/update-starter` reads
  framework updates from it; nothing can be pushed to it.
- **`gh` points at your repo.** The upgrade runs `gh repo set-default <org>/<repo>`,
  and ARC's skills pass `-R <org>/<repo>`, so pull requests never go to the template.

## Onboarding a teammate

A teammate does **not** clone arc-starter — they clone **this company repo** (it already
has the framework and the team's wiki), then let their agent set them up.

1. Add them to the org (or as a repo collaborator) by their GitHub username.
2. They `gh auth login` **as themselves**, then `git clone <org>/<repo>`.
3. They open it in their agent and say **"join the company brain"** (`/join-company`).
   That installs capture, creates their own local `private/` tier, configures their
   environment, and puts them on their own branch `arc/<their-name>` — without
   re-running the business interview.
4. They do **not** get your `private/` folder; it isn't in the repo.
5. Optional: non-technical teammates can open the repo as an Obsidian vault to browse
   the wiki without touching git.

## Teammates on the Claude desktop app

- **Code tab: full ARC.** A local Code tab session in the cloned folder (Worktree off)
  runs the same hooks and skills as Claude Code in a terminal: context at start,
  capture and push of their `arc/<slug>` branch at the end.
- **Cowork: read and capture.** Cowork can work in the connected folder but doesn't
  run ARC's hooks and can't push. Each person uploads `guides/cowork/arc-brain/SKILL.md`
  as a skill (or an Owner provisions it for everyone), and captures land in their
  `private/daily/`.
- **Nightly sync.** A local scheduled task in the Code tab runs `/nightly-sync` once a
  day: it compiles pending logs and pushes their branch and PR. It never merges.

Setup steps for all three are in
[`guides/desktop-and-cowork.md`](guides/desktop-and-cowork.md).

## Team and Enterprise plan checklist

If the company uses a Claude Team or Enterprise plan, an Owner should settle these
once. They are settings in Claude, not in this repo.

- [ ] **Own seats, own logins.** Every teammate uses their own Claude seat, just as
      they use their own GitHub account. Claude Code is included with Team seats; an
      Owner can control Code tab access in the desktop app.
      ([Claude Code on Team](https://support.claude.com/en/articles/11845131-use-claude-code-with-your-team-or-enterprise-plan),
      [Desktop admin settings](https://code.claude.com/docs/en/desktop))
- [ ] **Connectors.** An Owner enables each connector for the organization first, then
      every member signs in with their own account, so each person's ARC reaches only
      what that person can open.
      ([Connectors](https://support.claude.com/en/articles/11176164-use-connectors-to-extend-claude-s-capabilities))
- [ ] **Training and feedback.** By default Anthropic doesn't train on commercial
      (Team and Enterprise) inputs or outputs. The exception is feedback: a thumbs
      up/down rating stores the entire conversation for up to 5 years and may be used
      for training. Decide whether to turn off **Rate chats** (Organization settings >
      Data and Privacy), and tell the team not to rate chats that include `private/`
      content. Claude Code `/feedback` transcripts are also kept for 5 years.
      ([Model training](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training),
      [Feedback settings](https://support.claude.com/en/articles/10504844-manage-user-feedback-settings-on-team-and-enterprise-plans),
      [Claude Code data usage](https://code.claude.com/docs/en/data-usage))
- [ ] **Skills for Cowork.** Members can upload the `arc-brain` skill only when
      **Skills** and **User-created skills** (or **Members can create plugins**) are
      on. Or an Owner uploads it once for everyone under Organization settings >
      Plugins & skills.
      ([Upload a skill](https://claude.com/docs/skills/how-to),
      [Provision skills](https://support.claude.com/en/articles/13119606-provision-and-manage-skills-for-your-organization))
- [ ] **Cowork and the brain folder.** In the unified Claude experience, Cowork tasks
      run in Anthropic's cloud and reach a connected folder through the open desktop
      app. Decide whether teammates may connect the brain folder (it contains their
      `private/` tier) to Cowork. The network egress setting decides what Cowork can
      reach; pushing to GitHub happens from the Code tab or a terminal either way.
      ([Cowork surfaces](https://claude.com/docs/cowork/surfaces),
      [Cowork network access](https://claude.com/docs/cowork/guide/network-access))
- [ ] **Artifacts.** Artifacts (such as a `/business-snapshot` page) can be shared
      with the organization; sharing outside it starts off on Team. Keep it off unless
      you need it.
      ([Share artifacts](https://support.claude.com/en/articles/9547008-share-artifacts))

## Keep credentials out of the brain

Never put API keys, passwords, or true secrets in any article. Use `.env` (gitignored)
and keep secret values out of `imports/` too. The brain is context, not a vault.

## What this is not

This is the lightweight shared model. A full company rollout (role-based permissions,
scheduled agents, orchestration, server-enforced access) is a larger build and a
separate engagement. Start here; layer on sophistication when you actually need it.
