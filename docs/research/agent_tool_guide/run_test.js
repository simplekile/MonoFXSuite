// The agent test, NOT RUN yet (see ../agent_tool_guide.md). A script for Claude Code's Workflow tool: 5 guide forms x 2
// fresh agents, the 14 questions of questions.md. First: build_forms.py <folder>; then pass args {dir: "<folder>"}.
// After it: score against questions.md with the form names hidden, read tokens and Read calls from the transcripts, and
// drop any run that opened another file than its guide.
export const meta = {
  name: 'agent-tool-guide-test',
  description: 'Ten fresh agents answer the same 14 questions about a Houdini panel with different guides',
  phases: [{ title: 'Answer', detail: '5 guide forms x 2 runs' }],
}
const DIR = args.dir
const SCREEN = `What is on the artist's screen now: Houdini 22 with a Scene Viewer and the panel "MONO Grooming" on the node /obj/char_Helen/mono_grooming1. Words visible in the panel: menu bar File, Tools, Display, Locks, Effects, Help; a menu reading "Guides"; Rest | Anim; four icon buttons without words; SHELLS with Cap, Sheet; LOCKS "5 locks, 2 groups" with a tree: All locks; Fringe > fringe_01, fringe_02; Back > back_01, back_02; small icon buttons over the tree; at the bottom Detect locks, Update regions, a version field, Publish. Nothing is selected.`
const Q = [
  'Nothing is selected. Make lock fringe_01 20 % longer.',
  'Make every lock of group Fringe 20 % longer with one change. Will every lock in it change?',
  'The setting Clump is bold on fringe_02 and grey on fringe_01. What does it mean?',
  'Nothing is selected. Rotate the middle handle of fringe_01 by hand.',
  "fringe_01's handles show in the viewport, none is picked. Tilt the cross-section at one handle by dragging, in 15 degree steps.",
  "fringe_01's handles show in the viewport, none is picked. Make the lock exactly twice as wide at one handle only.",
  'The artist selected a lock in the tree and pressed U over the viewport: nothing happened. Why, and what comes first?',
  "The artist is in Section mode and wants Houdini's move handle back, staying on this lock's handles. What to press, and what would Esc do instead?",
  'Anim was on. The artist started Edit points and the hair stopped moving. Why, and how to get the motion back?',
  'Take back all the hand shaping of fringe_01 but keep its own Length value. What to click and where is it?',
  'The artist asks: where is the "Straighten lock" button?',
  "fringe_02's eye is off. The artist starts Edit points on it. What happens, and what should be done first?",
  "A handle is picked and Houdini's move handle shows. The artist looks for the ring that tilts the lock and sees none. Why?",
  "fringe_01's overlap preset is Win, fringe_02's is Blend. Where the two overlap on the scalp, both should grow at full density. What to click?",
]
const file = (f) => `The guide of the tool is the file ${DIR}/${f}/guide.md. Read it first.`
const GUIDE = {
  none: 'You have no guide for this tool. Do not use any tool to look for one: answer from the screen and what you know of Houdini.',
  tasks: file('t'),
  controls: file('c'),
  page: file('p'),
  index: `The guide of the tool starts at the file ${DIR}/i/index.md (its paths are relative to ${DIR}/i/). Read it first, then only the files you need.`,
}
const SCHEMA = { type: 'object', required: ['answers'], properties: { answers: { type: 'array', items: { type: 'object',
  required: ['id', 'answer', 'controls', 'sure'], properties: {
    id: { type: 'integer' },
    answer: { type: 'string', description: 'The steps or the answer, at most 70 words' },
    controls: { type: 'array', items: { type: 'string' }, description: 'Each control to point at: exact words @ where it is' },
    sure: { type: 'boolean', description: 'false when you guess' } } } } } }
const prompt = (g, r) => `You lead a Houdini artist on their screen. You have a pointing tool that finds a control by its EXACT visible words and the section it is in; the artist does every click, drag and key press. You have never seen the tool in question.

${SCREEN}

${GUIDE[g]}

This is a closed test: apart from the guide named above (if any) read no other file, search nothing, and call no other tool than the one for your final answer.

Answer each question as you would lead the artist: every step needed from the state the question gives, with the exact control words and where they are. If you do not know, say so.

${Q.map((q, i) => `${i + 1}. ${q}`).join('\n')}

(Run ${r})`
phase('Answer')
const runs = [1, 2].flatMap(r => Object.keys(GUIDE).map(g => ({ g, r })))
return await parallel(runs.map(({ g, r }) => () =>
  agent(prompt(g, r), { label: `${g}-${r}`, phase: 'Answer', schema: SCHEMA, agentType: 'Explore', model: 'sonnet', effort: 'medium' })
    .then(a => ({ g, r, answers: a && a.answers }))))
