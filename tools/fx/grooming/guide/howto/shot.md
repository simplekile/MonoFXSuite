# Cache the hair of a shot

*Puts each character's published groom on its anim and writes the files the MonoFX Loader reads.*

Needs: the groom published, the shot's anim published, and the Houdini scene saved in the project.

1. Top of the panel: `Shot`. A scene saved in a shot's folder opens on that shot. Another shot: click the shot's name.
2. Select the characters. The ones that need work are selected already.
3. `Build and cache`. `Build only` stops before the cache, so you can look first with `Open in Groom`.
4. A character waits with an amber line: read it, then `Cache anyway`, or fix it first.
5. A newer anim or groom came out: the State says so. `Update and cache`.

Check: the State says "up to date", and the cache is in 02_fx/groom/publish/vNNN/\<character>.

- Every cache is a new version. The loader does not move to it by itself: update it there.
- `Cancel` or Esc: the character it was at leaves nothing, the ones finished before it stay.
- Frames: the anim's own range unless you type another.
- On the Groom page a shot's node has `Open in Shot` where `Publish` was: publish the asset from its own node.
- A character is not in the list: it has no anim in this shot, or no published groom (named under the list).
