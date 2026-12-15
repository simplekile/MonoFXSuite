# Read a character's State in a shot

*One or two words in the list; the column beside it says the rest.*

Needs: the `Shot` page, a character picked.

1. "not built", "not cached", "anim is newer", "groom is newer", "cache is older": nothing is wrong, run the button.
2. "publish again": its groom was published before shots could use it. Open the asset's scene and publish it again.
3. "2 at rest": these locks do not follow the anim. `Show them in Groom` selects them. Most often the rig in the anim is
   older than the groom: it has no tube for them.
4. "hair off head": the anim's hair is far from its head. The anim publish is wrong: publish the anim again.
5. "scalp at rest": no animated scalp was found, so the roots ride the hair rig, not the skin.
6. "hair changed": the hair was changed in this scene after its cache. Cache it again if you want the change.
7. "some frames": the cache holds only a part of the anim's range.

Check: `Check every frame` goes through the whole range without growing hair.

- "have a look": it found one of these and waits. `Cache anyway` caches it as it is.
- "failed": the reason is in the column beside the list. Nothing was written for that character.
