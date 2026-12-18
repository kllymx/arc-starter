# ARC brain

This folder is an ARC brain: the business wiki (`wiki/`), the context snapshot
(`context/`), session logs (`daily/`), and raw source material (`imports/`). The
ARC plugin (`arc@arc-starter`) runs it. It loads the brain's context when a session
starts, captures and syncs when a session ends, and provides the `/arc:*` skills.
ARC's own instructions ship with the plugin and update with it, so this file only
holds what is specific to this brain.

## Working in this brain

- Answer from the wiki first, and name the article you used.
- New knowledge goes to today's daily log first (`/arc:capture`). The compiler
  turns daily logs into wiki articles.
- Never write secrets, passwords, or API keys into this folder.
- In company mode (`context/sharing.md` says `Mode: company`), new captures stay
  in the local `private/` folder, and nothing moves from `private/` into shared
  folders except through promote.

## Local preferences

Add preferences for this brain here. The ARC plugin never edits this file.
