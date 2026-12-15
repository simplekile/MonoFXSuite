# A tool guide an agent grasps fast

First case: the MONO Grooming panel. 2026-12-15, code at `origin/main` f5794776.

## Recommendation

**A short index that points to small files. The list of controls is generated from the panel; the overview and the
how-tos are written by hand.**

> **Not proven yet.** No agent has been tested (0 runs), so there are no scores. The `claude` command on this PC has an
> expired login, and the app's permission check refused the run of ten fresh agents. The test is ready:
> [questions and key](agent_tool_guide/questions.md), [script](agent_tool_guide/run_test.js).

**Decided (the user, 2026-12-15): this form.** The full guide for MONO Grooming is in
[`tools/fx/grooming/guide/`](../../tools/fx/grooming/guide/index.md): an index, 25 how-tos and 8 control lists. Its steps
were checked against the code; nobody has followed them in Houdini yet.

## What it looks like

```
index.md            by hand     the overview, and which file answers what
howto/<task>.md     by hand     one task a file, under 20 lines
controls/*.md       generated   every control by place, with its tooltip; never edited
controls/panel.png  generated   the panel with its areas numbered
```

The pages are laid out as Houdini's own help: one sentence on top, "On this page", two-column tables, the viewport's
tools grouped by what the artist does ([the index](../../tools/fx/grooming/guide/index.md)).

**The picture on the index page,** drawn without Houdini but with Houdini 22's default theme colours and fonts, on a
small test scene. The node's icon differs inside Houdini:

![The panel, its areas numbered](../../tools/fx/grooming/guide/controls/panel.png)

**One how-to.** "Needs" and the last line are ours: an agent leading someone's clicks needs both.

> **Tilt, widen or deepen a lock at a handle (Section mode)**
>
> *Turns, widens or thickens the lock at the picked handles only.*
>
> Needs: Edit points on and the lock's handles showing. U does nothing before that.
> 1. Viewport: click the handle (Shift + click for more).
> 2. U, or `Section` in the toolbar above the viewport. Houdini's handle goes, rings show.
> 3. Drag sideways anywhere: tilt. Ctrl + drag: 15 degree steps. Shift + drag: width.
>
> Check: the HUD reads "Edit points: Section".
> A drag does nothing: no handle is picked.

**Two generated rows,** from "Properties › OVERLAP":

| Control | What it does |
|---|---|
| **Split** (button) | Stack 0, Edge 1, Strength 1: the overlap is cut by distance, each part to the nearer lock; the other locks' roots stay out of this lock's root area |
| **Edge** (slider and field) | 0: the overlap blends from one lock to the other; 1: it is cut by distance, each part to the stronger claim |

## The forms compared

Measured on the first samples (four how-tos, five control lists), before the full guide.

| Form | Read for one question | Strong at | Weak at |
|---|---|---|---|
| Task steps only | 2,700 characters | short; says what is needed first | silent outside its tasks: the first four how-tos named about 14 of the 209 names listed |
| Generated controls only | 26,000 | every button; stays true to the panel | no order of steps, no inheritance rules, repeats wrong tooltips |
| One page with everything | 31,000 (about 7,700 tokens) | one read, nothing to choose | all of it for every question; grows with each how-to |
| **Index + small files** | **3,600 to 11,500 (about 900 to 2,900 tokens)** | same text as the page, reads only what it needs | the agent must open the right file |
| Structured data (JSON) | not built | a program can look a name up | hard for a person to read; useful later behind an MCP tool |

Read for one question: the whole guide, or the index plus one file. Tokens are characters / 4, not measured.

The user's doubt holds: task steps alone are not enough. Lead 105's three parts (Overview, How to, Controls) are the
right content; here they are separate files, and Controls is generated.

**The one real risk** is the last column: an agent that opens the wrong file. The test measures it. If it happens, the
same files joined make the one page.

## Why generate the controls

The generator ([`tests/grooming_guide_gen.py`](../../tests/grooming_guide_gen.py)) opens the panel without Houdini and
writes what it finds. The first version found 261 entries (209 different names) from the panel, its menus, the viewport toolbar, the right-click menus and the
keys.

- **It finds most of the help already written.** All 75 entries of the panel itself have a tooltip; 36 of the 64
  menu entries have none.
- **It shows how fast the panel moves.** In three days (12 to 15 December) 5 entries were new and 2 help texts changed.
- **It must live beside the panel with a test.** It could not read the panel of 8 December, whose code lacked names it
  relies on.

It now opens the density, mask and effect layers, Paint, shells, groups, several locks and missing locks too.

What it does not do:

- The tree's rows, eyes and pictures are not listed.
- An icon button has no words on screen. The list says so, but Machimi looks for visible words and needs another way.
- The Shell tool's toolbar is not listed.
- A shell's right-click menu is not listed: it does not open (see "Faults found in the tool").

## Where the agent gets it

| Source | Verdict |
|---|---|
| Files in `tools/fx/grooming/guide/` | **Use.** The installer copies `tools/`, so they are on the artist's PC for Machimi |
| A skill | Optional: a thin one that points at the same index. A skill in this repo does not reach Machimi's sessions |
| The HDA's Help (F1) | Keep for the artist. It is already built from code, but covers the node's parameters, not the panel |
| An MCP tool, "the page for this control" | Later, over the same files. Machimi's to build |

## How it stays up to date

Both tests are in [`tests/test_grooming_guide.py`](../../tests/test_grooming_guide.py).

1. A test generates the controls again and fails when they differ.
2. A test looks up every control a hand-written file names and follows every link. It catches a renamed or removed control.
3. A person checks the steps. No test sees a step that became wrong while its names stayed. It happened here: a sample
   said one setting could not be reset alone, and only reading the code showed its `Reset` button.

## Writing the whole panel

Still to do: try each how-to step by step in Houdini, and let an artist read them.

Template of a how-to:

```
# <what the artist wants, in their words> (<tool name>)
*<one sentence: what it does>*
Needs: <what must be selected, on or open first>
1. <place>: `Exact words` ...      one action a step, the place first
Check: <what shows on screen when it worked>

- <what goes wrong, as the artist says it>: <why, and what to do>
```

## Faults found in the tool

Not changed here. The control lists repeat the wrong texts, so fix them in the code.

- **A shell's right-click menu does not open.** `tools/fx/grooming/ui_shells.py` line 218 asks for the icon `trash-2`,
  which is not in the icon table (`trash` is): `KeyError`. Seen with the panel opened offscreen, not in Houdini.
- **The tilt ring.** Three texts say the ring tilts (`tools/fx/grooming/spine.py` lines 47, 57, 96). The rings show only
  in Section mode (`apps/houdini/grooming_points_state.py` line 1075).
- **Input numbers.** Anim's tooltip calls the animated hair mesh input 3; Motion's calls the same input 2.

## Sources

- **Anthropic, skill authoring best practices:** an overview that points to files read when needed, links one level
  deep, tests written before the long text.
- **SideFX, "Documenting your assets"** (Houdini 22): summary, overview, parameters by tab. The first paragraph of a
  parameter's help is its tooltip: one text for both, as here.
- **SideFX, the pages themselves:** [Guide Groom](https://www.sidefx.com/docs/houdini/nodes/sop/guidegroom.html), one
  node to look things up, and
  [Creating and styling guide hair](https://www.sidefx.com/docs/houdini/fur/groom.html), sections by job. The same split
  as controls and how-tos here. The Guide Groom page is 19,500 characters, all of it for one question, so ours stays in
  small files.

The first two were read from copies on this PC; the two SideFX pages on the web.
