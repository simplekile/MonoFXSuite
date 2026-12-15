# Put locks in groups

*A group holds settings for its locks, and hides or isolates them together.*

Needs: the locks selected (Shift / Ctrl + click).

1. Right click a selected row > Move to group > New group, or a group already there.
2. Type the new group's name. F2 renames it later.
3. Dragging rows does the same: onto a group to join it, up or down to reorder.

Check: the locks sit under the group's row.

- A lock's look changed: its inherited values now come from the new group. Its own values (bold) stay.
- Published before: the group and the lock are names in the USD (/groom/\<group>/\<lock>). Renaming a group, or moving a
  lock, changes them; `Publish` says which, and a material bound on the old name needs binding again.
- "Regions out of date" shows: `Update regions`.
- Careful: right click a group > Delete group deletes its drawn locks, and its other locks go to Deleted locks, without
  hair. Ctrl+Z brings all of it back.
