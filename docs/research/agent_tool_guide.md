# A tool guide an agent grasps fast (first case: MONO Grooming)

2026-12-15, code at `origin/main` f5794776. Samples, questions and scripts: [`agent_tool_guide/`](agent_tool_guide/).

## Result

**Recommended form: a short index plus small files read on demand, the control reference generated from the panel, the
overview and the how-tos written by hand.**

**The agent test has not been run, so this is a recommendation without agent scores.** `claude -p` on this PC has an
expired login, and the app's permission check refused the run of ten fresh agents. The questions and the key were
committed before the samples (4ea627d4); the test is ready in `run_test.js`. What was measured without agents:

- **The reference can be generated.** A 200-line prototype opens the panel offscreen (no Houdini) and writes every
  control it sees with its place, kind, tooltip, menus, keys and viewport toolbar: 249 entries, about 21,000
  characters (roughly 5,000 tokens). Every panel control it listed had a name and help text.
- **Generated text alone is not enough.** It lacks what must be true first, what happens across tools, and how values
  are inherited. It also repeats the code's mistakes (see "Found on the way").
- **Task steps alone are not enough.** The four how-tos name 25 of the 221 different names in the reference, so "what
  is this button" goes unanswered outside the four tasks.
- **Reading cost for one question:** one page is about 25,300 characters every time (about 6,300 tokens); the index
  plus one file is 3,100 to 10,200 (about 800 to 2,600 tokens).

The user's doubt about task lists alone holds. Lead 105's three parts (Overview, How to, Controls) are the right
content; what changes is that Controls is generated and the parts are separate files.

## Scores

| Form | Correct (of 33) | Wrong names | Missing preconditions (of 10) | Tokens | Turns |
|---|---|---|---|---|---|
| No guide | not run | not run | not run | not run | not run |
| Task steps only | not run | not run | not run | not run | not run |
| Generated controls only | not run | not run | not run | not run | not run |
| One page | not run | not run | not run | not run | not run |
| Index + small files | not run | not run | not run | not run | not run |

Runs made: 0. Planned: 10 (5 forms, 2 each, Sonnet), then single-question runs of page against index for the tokens.

### What each form contains (a reading by the author, not a score)

Which of the key's 33 points the text gives at all. The author of this table also wrote the questions and the samples,
so it can show what is **absent** from a form, never how well an agent does with it.

| Form | Points in the text | Not there | Characters read |
|---|---|---|---|
| Task steps only | 29 | overlap preset (Q14), full inheritance order (Q3), that an unknown button does not exist (Q11) | 2,400 |
| Generated controls only | 27 | a lock's own value beats its group's (Q2), inheritance order (Q3), no handles on a hidden lock (Q12), that an unknown button does not exist (Q11); contradicts itself on the tilt ring (Q13) | 20,900 |
| One page / index + files | 33 | nothing (same text in both) | 25,300 / 2,800 + files |

Task steps look good here because 11 of the 14 questions lie inside the four tasks.

## The forms compared

| Form | For | Against |
|---|---|---|
| Task steps only | shortest; says preconditions | silent outside its tasks; all by hand |
| One page | one read, nothing to choose; fits (about 6,300 tokens) | the whole page for each question; grows with every how-to |
| **Index + small files** | reads what the question needs; a changed task touches one file | an extra read or two; the index line must say when to open a file |
| Structured data (JSON) | a program can look a name up | same facts in more characters; nobody reads it by hand. Useful later behind an MCP tool, from the same generator |
| Generated reference + hand how-tos | stays true to the panel | needs a test to keep both in step |

Where the agent gets it:

| Source | Verdict |
|---|---|
| Files in the repo, shipped with the suite | **Use.** The installer copies `tools/*`, so Machimi finds them on any artist's PC |
| A skill | A thin one can point at the same index; a project skill alone does not reach Machimi's sessions |
| The HDA's Help (F1) | Keep for the artist. It documents the node's parameter pane, not the panel's controls; it is already built from code (`build_hda.help_section`, guarded by `test_grooming_parm_help.py`) and can take the overview and how-tos later |
| An MCP tool ("page for this control") | Later, if reading files proves slow: the same files behind it. It is Machimi's to build |

What the official documents say (local copies; the web download was refused, so the online versions were not checked):

- Anthropic, skill authoring best practices: an overview file that points to details read when needed; main file under
  500 lines; references one level deep, since nested ones may be read only in part; one term for one thing; write the
  evaluations before the long documentation.
- SideFX, Houdini 22 help, "Documenting your assets": title, one-sentence summary, what / why / where, inputs,
  parameters by tab with `#id`. The first paragraph of a parameter's help becomes its tooltip: one text for both, as
  proposed here. SideFX's own Guide Groom page puts tools and keys before its parameters.

## Template

```
tools/fx/grooming/guide/
  index.md          by hand, under 60 lines: what it is, where things are, how it behaves, list of files
  howto/<task>.md   by hand, under 20 lines each
  controls/*.md     generated, never edited
```

`index.md`: **What it is** (2 sentences), **Where things are** (each area and its side of the screen), **How it
behaves** (selection, inheritance, modes, undo: the rules no single control shows), **Read next** (one line a file:
what it answers, in the artist's words), and "a control in none of these files does not exist: say so".

A how-to:

```
# <what the artist wants, in their words> (<tool name>)
Needs: <what must be selected, on or open first>
1. <place>: `Exact words` ...      one action a step, place first
Check: <what shows on screen when it worked>
<what goes wrong, as the artist says it>: <why and what to do>
```

A control (generated): `- **Exact words** (kind[, greyed in this state]): tooltip`, under its place and state.

Samples in this form: [`index.md`](agent_tool_guide/samples/index.md),
[`howto/`](agent_tool_guide/samples/howto/), [`controls/`](agent_tool_guide/samples/controls/). One text serves both
readers: the artist reads the same how-tos, the agent adds the pointing.

## Keeping it up to date

The panel's UI files changed in 123 commits from 3 to 15 December. From 12 to 15 December the reference gained 5
entries, lost none, and 2 help texts changed. The same prototype could not read the panel of 8 December: it uses names
inside the panel's code that did not exist yet. So it must live in the repo and be tested with the panel.

1. A test regenerates `controls/` and fails when it differs, with the command to run.
2. A test checks each `name` in backticks in the hand-written files against the reference (`check_names.py`; it
   passes on the samples). It catches renamed and removed controls.
3. Neither catches a step that became wrong while its names stayed. While writing the samples, one sentence said a single
   setting could only be reset with all the others; the code has a reset button per setting, and only reading the code
   found it. So a change to a tool's behaviour includes its how-to, and a reviewer tries the steps.

## What the whole panel would take

- Generator: from prototype to tool with its test. Missing states: several locks, a group, an orphan, density / mask /
  effect layers selected, the Shell tool, Paint. Tree rows, eyes and sliders without a label are not listed yet.
- About 15 to 20 how-tos by a rough count of the tools (Detect and Update regions, groups, density layers, masks,
  paint, each kind of effect, draw lock, shells, root area and overlap, shading, motion and bones, publish, shot).
- Each how-to checked step by step against the code or in Houdini.

## Found on the way (tool texts, not changed)

- **The tilt ring.** The tooltips of Edit points (`spine.py:47`), the T / R / E shortcut (`spine.py:96`) and the panel's Tilt
  field (`spine.py:57`) say the ring tilts. The rings show only in Section mode (`grooming_points_state.py:1075`).
- **Input numbers.** The Anim tooltip counts inputs from 1 ("animated hair mesh wired into input 3"); Motion's counts the same
  input from 0 ("animated rig mesh (input 2)") and then says "animated scalp (input 4)", which counts from 1.

A guide made from these texts repeats them, so they are best fixed in the code.

## Not tested

- Any agent, with or without a guide: no scores, no measured tokens or turns. Token figures are characters / 4.
- Whether an agent opens the right file from the index, the one real risk of the recommended form. If it does
  not, fall back to one page: the same files joined.
- The samples on screen, in Houdini or with Machimi. Steps were checked against the code only.
- An artist reading it.
