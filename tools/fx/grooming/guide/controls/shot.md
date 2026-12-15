# Shot page

The grooms of a shot: each character's published groom on its anim, then cached. A button is listed the first time it shows; the number on it is how many characters it takes.

On this page: [Always there](#always-there) · [A character with a node](#a-character-with-a-node) · [While it runs](#while-it-runs) · [A newer anim or groom is out](#a-newer-anim-or-groom-is-out) · [A character that waits for a second click](#a-character-that-waits-for-a-second-click) · [On the Groom page, with a shot's node](#on-the-groom-page-with-a-shots-node)

## Always there

| Control | What it does |
|---|---|
| **the shot's name** (button) | The shot the list is read from. Click: another shot of the project |
| **Read again** (icon, no words on screen) | The shot's files and the scene (F5). Coming back to the window does it too |
| **First** (field) | The frames to cache: the anim's own unless you type others. Empty both for the anim's |
| **Last** (field) | The frames to cache: the anim's own unless you type others. Empty both for the anim's |
| **Build only** (button) | Bring the published grooms onto the anim and stop there, to look at them before the cache |
| **Build and cache** (button) | Writes 02_fx/groom/publish/vNNN/<character>, what the MonoFX Loader reads: a new version each, never over another |

## A character with a node

| Control | What it does |
|---|---|
| **Open in Groom** (button) | This character's node on the Groom page; its locks at rest selected |
| **Check every frame** (button) | Cook every frame's follow (no hair): which locks stay at rest, where the scalp is lost |
| **Cache** (button) | Writes 02_fx/groom/publish/vNNN/<character>, what the MonoFX Loader reads: a new version each, never over another |

## While it runs

| Control | What it does |
|---|---|
| **Cancel** (button) | Stop (Esc): the character it is at leaves nothing, the caches finished before it stay |

## A newer anim or groom is out

| Control | What it does |
|---|---|
| **Update only** (button) | Bring the published grooms onto the anim and stop there, to look at them before the cache |
| **Update and cache** (button) | Writes 02_fx/groom/publish/vNNN/<character>, what the MonoFX Loader reads: a new version each, never over another |

## A character that waits for a second click

| Control | What it does |
|---|---|
| **Show them in Groom** (button) | This character's node on the Groom page; its locks at rest selected |
| **Cache anyway** (button) | Writes 02_fx/groom/publish/vNNN/<character>, what the MonoFX Loader reads: a new version each, never over another |

## On the Groom page, with a shot's node

In the place of Publish and its version.

| Control | What it does |
|---|---|
| **Open in Shot** (button) | This node is char_Helen in shot sh010: its hair is cached on the Shot page. The asset's groom is published from the asset's own node |
