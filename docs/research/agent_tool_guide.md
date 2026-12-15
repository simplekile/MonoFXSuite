# A tool guide an agent grasps fast

First case: the MONO Grooming panel. 2026-12-15, code at `origin/main` f5794776.

## Recommendation

**A short index that points to small files. The list of controls is generated from the panel; the overview and the
how-tos are written by hand.**

> **Not proven yet.** No agent has been tested (0 runs), so there are no scores. The `claude` command on this PC has an
> expired login, and the app's permission check refused the run of ten fresh agents. The test is ready:
> [questions and key](agent_tool_guide/questions.md), [script](agent_tool_guide/run_test.js).

**To decide:** this form or another (table below), and whether to run the test first. The full guide is not written.

## What it looks like

```
index.md            by hand     the overview, and which file answers what
howto/<task>.md     by hand     one task a file, under 20 lines
controls/*.md       generated   every control by place, with its tooltip; never edited
```

One how-to, as the artist or the agent reads it ([all samples](agent_tool_guide/samples/)):

> **Tilt, widen or deepen a lock at a handle (Section mode)**
> Needs: Edit points on and the lock's handles showing. U does nothing before that.
> 1. Viewport: click the handle (Shift + click for more).
> 2. U, or `Section` in the toolbar above the viewport. Houdini's handle goes, rings show.
> 3. Drag sideways anywhere: tilt. Ctrl + drag: 15 degree steps. Shift + drag: width.
>
> Check: the HUD reads "Edit points: Section".
> A drag does nothing: no handle is picked.

One generated control, under its place "Properties column › OVERLAP":

> **Win** (button): Stack 0, Edge 0, Strength 4: this lock claims most of the overlap (about 80 / 20 next to a lock of
> Strength 1; it is relative); the other locks' roots stay out of its root area

## The forms compared

| Form | Read for one question | Strong at | Weak at |
|---|---|---|---|
| Task steps only | 2,450 characters | short; says what is needed first | silent outside its tasks: the four samples name about 14 of the 221 names listed |
| Generated controls only | 21,000 | every button; stays true to the panel | no order of steps, no inheritance rules, repeats wrong tooltips |
| One page with everything | 25,500 (about 6,400 tokens) | one read, nothing to choose | all of it for every question; grows with each how-to |
| **Index + small files** | **3,100 to 10,400 (about 800 to 2,600 tokens)** | same text as the page, reads only what it needs | the agent must open the right file |
| Structured data (JSON) | not built | a program can look a name up | hard for a person to read; useful later behind an MCP tool |

Read for one question: the whole guide, or the index plus one file. Tokens are characters / 4, not measured.

The user's doubt holds: task steps alone are not enough. Lead 105's three parts (Overview, How to, Controls) are the
right content; here they are separate files, and Controls is generated.

**The one real risk** is the last column: an agent that opens the wrong file. The test measures it. If it happens, the
same files joined make the one page.

## Why generate the controls

A prototype ([`gen_controls.py`](agent_tool_guide/gen_controls.py)) opens the panel without Houdini and writes what it
finds: 249 entries (221 different names) from the panel, its menus, the viewport toolbar, the right-click menus and the
keys.

- **It finds most of the help already written.** All 71 entries of the panel itself have a tooltip; 47 of the 74
  menu entries have none.
- **It shows how fast the panel moves.** In three days (12 to 15 December) 5 entries were new and 2 help texts changed.
- **It must live beside the panel with a test.** It could not read the panel of 8 December, whose code lacked names it
  relies on.

What it does not do yet:

- The tree's rows and eyes, the search field, the version field and two buttons without a name are left out.
- An icon button gets its spoken name, which is not on screen. One menu reads "Cross-section" on screen and "Section
  shape" in the list. Machimi looks for visible words, so both names are needed.
- Names from the test scene come along ("Fringe", "Effects 5").
- Not opened: several locks, a group, density, mask and effect layers, the Shell tool, Paint.

## Where the agent gets it

| Source | Verdict |
|---|---|
| Files in `tools/fx/grooming/guide/` | **Use.** The installer copies `tools/`, so they are on the artist's PC for Machimi |
| A skill | Optional: a thin one that points at the same index. A skill in this repo does not reach Machimi's sessions |
| The HDA's Help (F1) | Keep for the artist. It is already built from code, but covers the node's parameters, not the panel |
| An MCP tool, "the page for this control" | Later, over the same files. Machimi's to build |

## How it stays up to date

1. A test generates the controls again and fails when they differ.
2. A test looks up every control a hand-written file names ([`check_names.py`](agent_tool_guide/check_names.py), passes
   on the samples). It catches a renamed or removed control.
3. A person checks the steps. No test sees a step that became wrong while its names stayed. It happened here: a sample
   said one setting could not be reset alone, and only reading the code showed its `Reset` button.

## Writing the whole panel

- Finish the generator (the gaps above) and its two tests.
- About 15 to 20 how-tos, a rough count: detect and regions, groups, density layers, masks, paint, effects, draw lock,
  shells, root area and overlap, shading, motion and bones, publish, shot.
- Try each how-to step by step in Houdini. The samples were checked against the code only, and no artist has read them.

Template of a how-to:

```
# <what the artist wants, in their words> (<tool name>)
Needs: <what must be selected, on or open first>
1. <place>: `Exact words` ...      one action a step, the place first
Check: <what shows on screen when it worked>
<what goes wrong, as the artist says it>: <why, and what to do>
```

## Wrong texts found in the tool

Not changed here. A guide made from these tooltips repeats them, so fix them in the code.

- **The tilt ring.** Three texts say the ring tilts (`tools/fx/grooming/spine.py` lines 47, 57, 96). The rings show only
  in Section mode (`apps/houdini/grooming_points_state.py` line 1075).
- **Input numbers.** Anim's tooltip calls the animated hair mesh input 3; Motion's calls the same input 2.

## Sources

- **Anthropic, skill authoring best practices:** an overview that points to files read when needed, links one level
  deep, tests written before the long text.
- **SideFX, Houdini 22 help, "Documenting your assets":** summary, overview, parameters by tab. The first paragraph of a
  parameter's help is its tooltip: one text for both, as here.

Both read from copies on this PC; the web versions were not checked.
