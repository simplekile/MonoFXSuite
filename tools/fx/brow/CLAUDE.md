# MONO Brow notes

- Spec and decisions: `docs/plans/brow_v0_1.md`. Core `tools/fx/brow/core.py` (numpy, no hou), Houdini side
  `apps/houdini/brow_adapter.py`, HDA built by `tools/fx/brow/build_hda.py` into `otls/mono_brow.hdalc`
  (PythonModule `from apps.houdini.brow_adapter import *`: every callback the HDA names is in `__all__`).
- Ramps have no defaults in a parm template: a new node gets them from `on_created` (YN preset, width profile).
  Ramps hold their real values (a ramp parm takes values past 1); Length x is the one multiplier. Head length (0.15)
  and the curve's place in the band (0.5) are fixed in core: the same in every measured brow.
- A subnet has four inputs: top and bottom outlines share input 3 (a prim above its centre curve is the top one).
- The ramps read u 0..1 from the head to the last root (Roots End), so presets stay valid whatever the curve's length.
- Never read the skin point by point for a strand's shape: a faceted mesh kinks it at every edge. Lay it in the
  root's tangent plane (smooth point N) and follow the skin with a fitted quadratic.
- Distances inside the HDA are relative to the brow's length (rays, tolerances): Helen's groom is in metres.
- Checks: `python -m pytest tests/test_brow_core.py`; hython `tests/houdini/brow/accept_brow.py` (suite on PYTHONPATH).
