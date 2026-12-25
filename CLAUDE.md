# CLAUDE.md — ShabadNotes.com

Operating instructions for AI sessions in this repo. Keep this file lean and stable.

## Read first

Project state, people, open decisions, and history live in **`SHABADSWAR-CONTEXT.md`**.
Read it when a task needs project context (it is not auto-imported, to save tokens).
Notation spec lives in **`SARGAM.md`**.

## What this is

A Gurbani kirtan notation & search site (Astro static site, no backend), built as a
*seva* project. Sacred musical content — **wrong notation is worse than no notation.**

## Commands

- `npm run dev` — local dev (auto-builds the search index)
- `npm run build` — production build (auto-builds the search index)
- `npm test` — sync, notation and site rules; run `npm run build` first
- `WORKBOOK_URL=... python3 scripts/sync_workbook.py --dry-run` — what the weekly sync would do
- `npm run fetch-base` / `fetch-notation` / `fetch-data` — data crawls
- `npm run publish-notation` — publish reviewed notation
- `npm run build-search-index` — rebuild search index

## Workflow rules

- **One feature at a time. Merge before starting the next.**
- **All code changes go through a branch off `main` → review → merge.** No direct
  commits to `main` for code. Data-only notation publishes may go direct-to-main
  after review.
- **Merge method by change type** (`main` auto-deploys to Cloudflare Pages, so
  `main` = production):
  - Docs/config only, already eyeballed (e.g. `CLAUDE.md`, context file,
    `.gitignore`) → fast-forward merge locally is fine, no PR needed.
  - Anything users see — notation rendering, search, layout, crawl/schema
    changes → **open a PR and verify the Cloudflare preview deploy before
    merging.** Never fast-forward user-facing changes straight to `main`.
  - Reviewed notation-data publishes (via `publish-notation`, which has its own
    pre-publish review gate) are exempt and may go direct-to-main.
  - When a change needs review, the Cloudflare preview link is already posted on
    the PR — share it with the reviewer.
- **Weekly workbook sync is unattended** (owner's decision, 2026-12-24).
  `.github/workflows/sync-workbook.yml` commits class drafts straight to `main`
  every Sunday. It must stay strict: hold a tab back with a reason, never invent
  a note or a beat, never write `shabads.json`.
- **Never delete notation, always update it** (2026-12-25). Nothing that happens
  in the workbook or the form Sheet may remove notation from the site; edits
  replace it, and the old copy goes to `src/data/notation-history.json`
  (add-only, never shown). `scripts/check_no_loss.py` must pass before publishing.
- **After changing how tabs are read or matched, raise `READER_VERSION`** in
  `scripts/sync_workbook.py`. Unchanged tabs are skipped, so without it the
  change never reaches them.
- **Never guess notation.** Human-gated decisions (e.g. the Ma swar convention)
  must be confirmed by Ustaad ji before encoding — leave them open, don't invent.
- Keep the crawl (infrequent) decoupled from notation merging, with a
  diff-and-confirm checkpoint.

## Maintenance

When a change alters project state (branch merged, decision resolved, feature
shipped, PDFs received), update `SHABADSWAR-CONTEXT.md` **in the same commit as
the change** — not as a deferred end-of-session step — and bump its `Last updated`
date. For context-heavy tasks, read `SHABADSWAR-CONTEXT.md` before starting.
