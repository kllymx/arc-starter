# Skills — What They Are and How to Create Them

## What Is a Skill?

A skill is a reusable, agent-invoked solution to a recurring problem. Think of it like an SOP (Standard Operating Procedure) that the AI knows how to follow.

In Claude Code, custom slash commands have been merged into skills. Every skill can
be run two ways: you type `/<name>` (for example `/brainstorm`), or the agent uses it
on its own when your request matches the skill's description. ARC's own workflows
(`/setup`, `/sync`, `/brainstorm`, and the rest) are skills in `.claude/skills/`.
Older `.claude/commands/*.md` files still work, but new ones should be skills.
([Claude Code skills docs](https://code.claude.com/docs/en/skills))

| | Small skill | Larger skill |
|---|---|---|
| **Scope** | One specific task or workflow | A whole problem domain with multiple operations |
| **Files** | Just `SKILL.md` | `SKILL.md` plus templates, examples, or reference files |
| **When to create** | You find yourself writing the same prompt repeatedly | You have a recurring multi-step problem the agent should handle without being asked |

**The rule of thumb**: Start with a small skill. Add supporting files only when one
page of instructions isn't enough.

To keep a skill as a manual shortcut only (the agent never runs it on its own), add
`disable-model-invocation: true` to its frontmatter.

---

## Anatomy of a Skill

A skill lives in the `.claude/skills/` folder and typically has this structure:

```
.claude/skills/
└── my-skill/
    ├── SKILL.md          # Instructions for the agent
    └── (optional files)  # Templates, examples, reference data
```

Codex reads its own copies from `.codex/skills/<name>/SKILL.md`, in the same format.

### SKILL.md

This is the core file. It starts with a short header (YAML frontmatter) giving the
skill's `name` and a `description` of when to use it. The agent reads the description
to decide when the skill applies. The rest of the file tells the agent:
- What the skill does
- When to use it
- How to execute it
- What inputs it needs
- What output it should produce

### Example: A "weekly report" skill

```markdown
---
name: weekly-report
description: Generate the weekly business report. Use when the founder asks for a weekly report, weekly summary, or status update.
---

# Weekly Report Skill

Generate a weekly business report based on current data and priorities.

## When to use

When the founder asks for a weekly report, weekly summary, or status update.

## How to execute

1. Read wiki/index.md and drill into relevant wiki articles (priorities, strategy, metrics)
2. Review any recent documents, daily logs, or notes created this week
3. Generate a structured report covering:
   - Progress against priorities
   - Key decisions made
   - Blockers or risks
   - Recommended actions for next week
4. Save as reports/weekly-[date].md
```

---

## How to Create a Skill

### Step 1 — Notice a pattern

You've been doing the same kind of task multiple times. Maybe you keep asking the AI to "analyze this competitor" or "draft a client proposal" in a similar way.

### Step 2 — Write it down

Create a folder in `.claude/skills/` and write a `SKILL.md` that describes:
- What the skill does
- When the agent should use it
- Step-by-step instructions for how to do it
- What the output should look like

### Step 3 — Test it

Ask the agent to do the task. It should automatically find and follow the skill. If it doesn't, refine the "when to use" section.

### Step 4 — Iterate

Skills get better over time. When the output isn't quite right, update the SKILL.md with more specific instructions or examples.

---

## When NOT to Create a Skill

- If you've only done the task once — it's not a pattern yet
- If a simple slash command works fine — don't over-engineer
- If the task is different every time — skills work best for consistent processes
- If you're in the first few days of using the workspace — learn the basics first

---

## Skills vs Slash Commands vs MCPs

| Tool | Purpose | Example |
|---|---|---|
| **Skill run by name** | You type `/<name>` to start a reusable workflow | `/brainstorm`, `/audit` |
| **Skill run by the agent** | The agent picks it up when your request matches | Weekly report generation |
| **MCP** | External tool integration | Gmail access, calendar sync |

These compose together: a skill might use an MCP to pull data, and one skill can hand off to another. Start simple, add complexity only when you need it.
