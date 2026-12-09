---
name: lead-coordination
description: Use when this session leads other sessions in MonoFXSuite (a lead / điều phối session for Grooming or another tool) - handing out work, relaying child reports to the user, GUI test turns across sessions, a child waiting on a permission prompt, or handing the lead to a new session.
---

# Leading sessions in MonoFXSuite

Cost rules (briefs, never poll, when to start a new lead) are in the global skill `session-cost`; read it too.
This page adds what MonoFXSuite learned leading Grooming (077, 2026-12-04 to 12-09).

## The plan file is the lead's memory

- One plan per line of work (`docs/plans/<name>.md`) with the user's decisions, a newest-first handoff section and the
  `Trạng thái` column (`✅` / `◐` / `○` + session or commit). Only the lead edits that column.
- Every decision the user makes goes there in the same turn, with the date and the user's words where they matter.
- A child's report is checked (its commit, its numbers, its grabs) before it is relayed as done.

## Briefs to children

- Stand alone: what, files, branch, sandbox folder `E:/01 Dev/sandbox/claude/<tool>/tests/<tNN>/`, what done looks
  like, checks, "report once, when done or blocked". Say plainly: no step-by-step progress messages.
- Name the owner of each file. Two children never write the same files; the one that owns a file fixes what a test
  finds in it (send check findings to the builder directly).
- Paste the plan's HARD RULES section reference, not a summary of it.

## GUI tests across sessions

- Tell the user before any GUI test round; a round they approved ("cứ tự bấm") covers that round only.
- One Houdini GUI at a time on the secondary screen: `tests/gui.lock`, taken with noclobber, holding the run's name,
  pid and time; removed at the end only if it still names your own run. A lock held long with its session idle means
  a hung run: ask the owner to check its log and a PrintWindow grab, stop its own pid, release.
- Pictures are PrintWindow grabs of Houdini's own window or offscreen grabs, never screen grabs.

## Children and permissions

- A permission prompt shows only in the child's own session; the lead cannot answer it and must not do the denied
  action itself (permission laundering). When a child sits in `needs_input`, tell the user at once, naming the session
  and, if known, the command.
- `list_sessions {"linked": true}` shows each child's state; check it when the user asks "sao rồi" instead of guessing.

## Relaying to the user

- One relay per real result: what passed, what failed with its cause, what waits on the user (one question), files sent
  with SendUserFile. "Still running" notes from children get at most one short line, and none when nothing changed.

## Handing the lead over

- Around 150 turns / 250k context, at a natural end: write a handoff entry at the top of the plan's handoff section
  (branches with heads, test results with run folders, each child's queue, what waits on the user, sessions not to
  archive), commit, start the new lead with a brief that points at that entry.
- A session started by start_session nests under its starter and reports to it. Start the new lead, then
  `detach_session` it (top level, its own reports), and detach each running child too, after telling it to send its
  reports to the new lead by SendMessage: the app cannot re-parent, but detaching stops the old lead being woken.
  New work goes to sessions the new lead starts. The old lead is archived only with the user's yes.
