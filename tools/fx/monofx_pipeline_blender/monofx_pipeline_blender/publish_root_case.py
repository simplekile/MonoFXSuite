"""One asset, one spelling of its geometry root (no bpy; pxr only to read a publish).

New geometry roots are ``geo``; assets published before are ``Geo``. USD paths are case-sensitive and
the lookdev binds by path, so the UV model publish, the rig (and the anim cached from it) and the
lookdev of one asset must all say the same. A prim keeps the name of the artist's object: nothing is
renamed here, a publish that would change the case is refused and says which object to rename.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional

_VERSION_RE = re.compile(r"^v(\d+)$", re.IGNORECASE)
_USD_SUFFIXES = {".usd", ".usdc", ".usda"}


def asset_dir(path: str | Path) -> Optional[Path]:
    """``.../01_assets/<group>/<asset>`` of a file anywhere inside the asset."""
    parts = Path(path).parts
    low = [p.casefold() for p in parts]
    if "01_assets" not in low:
        return None
    end = low.index("01_assets") + 3
    return Path(*parts[:end]) if len(parts) > end else None


def uv_publish_root(asset: Path) -> Path:
    return asset / "01_modelling" / "03_uv" / "publish"


def top_prims(usd_file: Path) -> list[str]:
    """Names of the file's root prims; empty when it cannot be read."""
    try:
        from pxr import Sdf

        layer = Sdf.Layer.FindOrOpen(str(usd_file))
        return [p.name for p in layer.rootPrims] if layer is not None else []
    except Exception:
        return []


def published_name(name: str, publish_root: Path, skip: str = "") -> tuple[str, str]:
    """``(root prim, version)`` of the newest publish holding ``name`` in any case; ``("", "")`` if none.

    ``skip``: the version folder being written again.
    """
    try:
        versions = [d for d in publish_root.iterdir() if d.is_dir() and _VERSION_RE.match(d.name)]
    except OSError:
        return "", ""
    for folder in sorted(versions, key=lambda d: int(d.name[1:]), reverse=True):
        if folder.name.casefold() == skip.casefold():
            continue
        same: list[str] = []
        for f in sorted(folder.iterdir()):
            if f.suffix.lower() in _USD_SUFFIXES and f.is_file():
                same += [t for t in top_prims(f) if t.casefold() == name.casefold()]
        if same:
            return (name if name in same else same[0]), folder.name
    return "", ""


def conflict(names: Iterable[str], publish_roots: Iterable[Path], skip: str = "", skip_root: Optional[Path] = None) -> str:
    """What differs only in case from the asset's publishes, as a sentence for the artist; ``""`` if nothing.

    ``skip`` is the version of ``skip_root`` being written. The first root that holds the name decides.
    """
    roots = list(dict.fromkeys(publish_roots))
    for name in dict.fromkeys(names):
        for root in roots:
            found, version = published_name(name, root, skip if root == skip_root else "")
            if not found:
                continue
            if found != name:
                task = root.parent.name
                return f"The geometry root is '{name}', but this asset's {task} {version} says '{found}': the lookdev would not bind."
            break
    return ""


__all__ = ["asset_dir", "conflict", "published_name", "top_prims", "uv_publish_root"]
