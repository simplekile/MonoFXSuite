## [0.1.55] - 2026-12-11

### Houdini
- **MONO Grooming, Edit points**: Esc, Enter or a double-click right after an undo (Ctrl+Z after a paste) no longer steps on the picks from before the undo, so the focus no longer jumps to the undone lock and back.

### Fusion
- **MonoFX DOF**: each press of Auto Units, Auto Range, Auto Max Radius or Set Focus from Picker is one undo step; Ctrl+Z right after one undid the change made before it.

### Shared / tests
- Grooming GUI checks: a step whose Houdini main thread hangs fails after 150 s with the stack saved, and double-click / Esc checks hold on a loaded machine.