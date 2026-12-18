<p align="center">
  <img src="arc-system.png" alt="ARC by Arcane Intelligence" width="700" />
</p>

# ARC

**By Arcane Intelligence — Built by Max Kelly**

ARC gives you an AI operating partner that actually knows your business, and gets
smarter every time you use it.

Open it in your AI tool, answer a few questions, and you get a workspace that has
learned how your business works. From then on you stop re-explaining yourself, and
every conversation adds to a knowledge base that compounds over time.

It works for both technical and non-technical founders, in Claude Code (terminal,
IDE, or the Code tab of the Claude desktop app), Cursor, and Codex. Cowork in the
desktop app can read it and add notes too.

<p align="center">
  <img src="guides/assets/arc-demo.gif" alt="A founder tells ARC about a new farmers market stall. After the session, ARC has filed it in the wiki, and a new session answers questions about it without being told again." width="720" />
</p>

---

## Start in two minutes (Claude desktop app)

You need the Claude desktop app and a paid Claude plan (Pro, Max, Ultra, Team, or
Enterprise). [Download the app here](https://code.claude.com/docs/en/desktop-quickstart).

1. **Get ARC.** At the top of this page, click the green **Code** button, then
   **Download ZIP**. Unzip it and keep the folder (`arc-starter-main`) somewhere
   permanent, such as Documents. Rename it if you like.
2. **Open the Code tab.** Open the Claude app, sign in, and click **Code** at the top
   of the sidebar.
3. **Choose the folder.** In the row under the prompt box, click the first control and
   pick the top entry under **Local**. Click the folder control next to it, choose
   **Open folder…**, and select your ARC folder. If you see a **Worktree** switch,
   leave it off. Set the permission mode in the same row to **Accept edits**, so ARC
   can write your notes without asking each time.
4. **Say "let's set up".** If Claude asks whether to trust the folder, say yes. That's
   what lets ARC load and save your notes automatically. ARC installs its capture
   (about 30 seconds), then interviews you about your business.

From then on, every session in this folder starts with what ARC knows and saves what
you decide. Using the terminal, VS Code, Cursor, or Codex instead? See
[Getting started](#getting-started).

---

## The idea in one minute

Most people use AI like a smart intern in a blank chat: they re-explain everything
every time, get generic answers, and never build any continuity.

ARC fixes that. Behind the scenes it keeps a **wiki**: a set of short, linked notes
about your business that the AI writes and maintains for you. It covers what you do
and how you make money, who you are and where you need help, the tools you use, your
current priorities, and how all of it connects.

You never edit the wiki by hand. The AI captures what matters from each session and
files it away automatically. You just talk to it, and it keeps getting more useful.

It is inspired by [Andrej Karpathy's LLM knowledge-base
pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f).

---

## Two modes

ARC works in two modes. You start in personal mode and switch to company mode only
when you are ready to bring other people in.

### Personal brain (the default)

A single founder's operating partner. The wiki is yours, it lives on your machine
(and optionally in your own private GitHub repo as a backup), and it grows as you
work. This is where everyone starts.

### Company brain (a shared, multiplayer brain)

When you want teammates to share the brain, run **"upgrade to company"**. ARC turns
your personal workspace into a shared one that several people use at once:

- The brain lives in **one private GitHub repo** that the whole team uses. Each
  person signs in with **their own** GitHub account. No shared logins.
- Anything personal stays in a private folder on your own machine that is never
  shared. New notes are captured privately first, and you decide what to share with
  the team by saying **"promote this"**.
- Everyone works safely at the same time: each person has their own lane, changes
  come together through pull requests, and ARC merges overlapping edits for you
  instead of making you untangle them.
- A new teammate just clones the company repo and says **"join the company brain"**.
  ARC sets them up in a couple of minutes without re-interviewing the business.

The full team playbook lives in [`SHARING.md`](SHARING.md).

---

## Getting started

> **On Windows?** Install Git for Windows first (it includes Git Bash), then your AI
> tool. See [`guides/windows-setup.md`](guides/windows-setup.md) for the full path.

**1. Get the project.** Clone or download this repo. It creates a folder called
`arc-starter`.

**2. Open it in your AI tool and say "let's set up".**

- **VS Code or Cursor + Claude Code**: open the folder, open the Claude Code panel,
  say "let's set up".
- **Codex**: open the folder, say "let's set up" in plain language.
- **Claude Code in the terminal**: `cd` into the folder, run `claude`, say "let's set
  up".
- **Claude desktop app**: open the **Code** tab, start a local session in the folder
  (leave **Worktree** off), say "let's set up". The Code tab is Claude Code, so
  everything works the same as in the terminal.

> **Cowork** (the desktop app's agent mode) can read your ARC folder and capture notes
> with a small skill you upload, but the automatic capture and GitHub sync run in the
> Code tab, Claude Code, or Codex. See
> [`guides/desktop-and-cowork.md`](guides/desktop-and-cowork.md), including a nightly
> sync task that closes the loop.

**3. That's it.** The agent will:

1. Install the automatic capture (about 30 seconds, once).
2. Ask which tool you're using and how technical to be.
3. Interview you about your business (about 15 to 30 minutes).
4. Build your starting wiki (roughly 15 to 25 linked notes).
5. Offer you a useful first win straight away.

You can pick **quick setup** (about 15 minutes) or **deep setup** (about 30).

**Have documents already?** Drop pitch decks, plans, or one-pagers into the
`imports/` folder before setup and ARC will read them first.

> **A note on permissions:** the first time you open the project, your AI tool may ask
> you to approve the project's hooks. Approve them. That's what lets ARC capture
> knowledge and stay current in the background. Codex asks again whenever an update
> changes a hook (open `/hooks` to review them).

---

## Using it day to day

Just talk to it. A few things you can ask for by name (or in plain language):

- **"Give me a quick win"** — it does one useful thing immediately.
- Ask questions about your business and get answers grounded in your wiki.
- **"Ingest this"** after dropping a document in `imports/`.
- **"Pull in my meetings"** to bring notes and docs in from Granola, Google Drive and
  other connected tools (`guides/ingest-sources.md`).
- **"What should I automate?"** to brainstorm leverage.
- **"Audit my tasks"** for a systematic inventory.
- **"Explore this idea"** to research and spec something.

The wiki grows on its own as you go. You don't maintain it.

---

## Commands

You can type `/command` where your tool supports it, or just say the plain-language
version. ARC understands both.

**Everyday**

| Command | Or just say... | What it does |
|---|---|---|
| `/setup` | "let's set up" | Interviews you and builds the wiki |
| `/first-win` | "give me a quick win" | Does the fastest useful thing |
| `/reflect` | "review what we learned" | Compiles recent work into the wiki |
| `/brainstorm` | "what should I automate?" | Suggests leverage from your wiki |
| `/audit` | "audit my tasks" | Finds what to automate first |
| `/explore` | "explore this idea" | Researches and specs an idea |
| `/ingest` | "ingest this" | Turns a document into wiki notes |
| `/ingest-sources` | "pull in my meetings" | Brings new meeting notes and docs in from Granola, Google Drive and other connected tools |

**Keeping the wiki healthy**

| Command | Or just say... | What it does |
|---|---|---|
| `/lint` | "check the wiki" | Finds gaps, contradictions, orphans |
| `/garden` | "tidy the wiki" | Light hygiene pass; drafts changes for review |
| `/link` | "add wikilinks" | Proposes verified links and maps of content |
| `/consolidate` | "clean up the wiki" | Heavier merge/prune pass; drafts for review |

**Keeping ARC current**

| Command | Or just say... | What it does |
|---|---|---|
| `/update-starter` | "update arc-starter" | Pulls the latest framework from the template; never touches your notes |
| `/nightly-sync` | "set up a nightly sync" | Daily compile + sync from a scheduled task in the desktop app's Code tab |
| `/doctor` | "check ARC" | Checks that capture, sync, and privacy are working, and offers fixes |

**Sharing with a team (company mode)**

| Command | Or just say... | What it does |
|---|---|---|
| `/upgrade-to-company` | "make this a company brain" | Turns your personal brain into a shared one |
| `/join-company` | "join the company brain" | Sets up a teammate on an existing shared brain |
| `/promote` | "share this with the team" | Moves a private note into the shared wiki |
| `/sync` | "sync my changes" | Saves your work and opens/updates a pull request |
| `/reconcile` | "fix the conflicts" | Merges two people's overlapping edits |

There are a few more advanced commands (`/business-snapshot`, `/ai-leverage-brief`,
`/prototype-system`, `/skill-audit`). Ask ARC about them when you're ready.

---

## What stays private

ARC is careful about the line between your personal notes and the company's:

- A `private/` folder on your machine is **local only**. It is never shared, even in
  company mode. Personal finances, candid notes, half-formed ideas live here.
- In company mode, new captures and your raw session logs land in your private
  folder first. Nothing reaches the team until you say **"promote this"**, which
  double-checks for sensitive content before sharing.
- When you upgrade to company mode, the shared repo starts from a clean snapshot, so
  your personal history (and old drafts of notes you kept private) never reaches it.
- Real secrets (API keys, passwords) never belong in the wiki at all. Use a `.env`
  file. It is gitignored, so ARC never commits it.

---

## How it works under the hood

You don't need this to use ARC, but if you're curious:

- **The wiki has three layers.** Raw sources (`imports/` and auto-captured session
  logs in `daily/`), the AI-maintained wiki (`wiki/`), and the instructions that tell
  the AI how to run it (`CLAUDE.md` / `AGENTS.md`).
- **Capture is automatic, via hooks.** At session start ARC loads a lean summary so
  the AI is oriented without bloat. During and at the end of a session it captures
  what was discussed, and compiles it into wiki notes. This works in Claude Code
  (terminal, IDE, and the desktop app's Code tab) and Codex. Cowork can read and
  capture, but doesn't run the hooks or sync.
- **Everything ships in the repo.** Hooks, skills, and scripts are all included, so
  a fresh clone works out of the box after setup.
- **Updates come from the template, never your own repo.** `/update-starter` fetches
  from the public arc-starter template through a fetch-only `upstream` remote, and
  ARC's hooks never push to the template.

Want to check that ARC is healthy? Say **"check ARC"** (`/doctor`). If capture or sync
stops working, ARC also tells you at the start of your next session.

---

## Workspace structure

```
arc-starter/
├── CLAUDE.md / AGENTS.md   # How the AI runs the workspace (same content, two files)
├── README.md               # You are here
├── SHARING.md              # The team / company-mode playbook
├── context/                # Quick-scan snapshot the AI reads each session
├── wiki/                   # The compounding knowledge base (AI-maintained)
├── private/                # Your personal layer — local only, never shared
├── daily/                  # Auto-captured session logs
├── imports/                # Drop documents here to ingest
├── hooks/                  # Automatic capture + sync
├── scripts/                # Compile, retrieve, maintain, sync helpers
├── .claude/                # Claude Code settings and skills (the slash commands)
├── .codex/                 # Codex hooks, skills, agents
└── guides/                 # Plain-English reference material
```

---

## Guides

- **what-is-this.md** — Plain-English explanation of the workspace
- **session-roadmap.md** — How ARC grows from personal use to team infrastructure
- **privacy-and-imports.md** — Importing documents safely
- **skills-explained.md** / **mcps-explained.md** — Extending ARC
- **context-hygiene.md** / **wiki-retrieval.md** — Keeping it lean and finding things
- **troubleshooting.md** / **next-steps.md** — When you're stuck or ready for more
- **desktop-and-cowork.md**: Using ARC from the Claude desktop app (Code tab and Cowork)
- **ingest-sources.md**: Bringing in meeting notes and docs from Granola, Drive and other tools
- **update-prompt.md**: How framework updates work, step by step

And [`SHARING.md`](SHARING.md) for everything about running ARC as a shared company
brain.

---

*ARC by [Arcane Intelligence](https://www.arcaneintelligence.io). MIT licensed.*
