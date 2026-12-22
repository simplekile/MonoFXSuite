"""Reading ZBrush .ztl files (docs/architecture/ztl_import.md), on files written by ztl_sample."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
READER = HERE.parent / "tools/fx/monofx_pipeline_blender/monofx_pipeline_blender/ztl_reader.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


reader = _load("monofx_ztl_reader", READER)
sample = _load("monofx_ztl_sample", HERE / "ztl_sample.py")

UVS = [[(0.0, 0.0), (0.5, 0.0), (0.5, 0.25), (0.0, 0.25)]] * 6


def _tool(tmp_path, *samples, **kw):
    return sample.write_ztl(tmp_path / "tool.ztl", list(samples), **kw)


def _decode(path, index=0, cap=reader.FULL):
    m = reader.open_ztl(path)
    return reader.decode(m, reader.subtools(m)[index], cap)


def _faces(mesh):
    return [tuple(int(i) for i in f if i >= 0) for f in mesh.faces]


@pytest.mark.parametrize("kinds", [(11, 84, 19), (13, 85, 19), (13, 91, 19), (13, 74, 17)])
def test_subtools_and_names_whatever_the_version_calls_its_chunks(tmp_path, kinds):
    path = _tool(tmp_path, sample.cube(r"E:\高模\耳朵"), sample.pyramid("头发35"), sample.cube("D:/a1/a2_12"),
                 kinds=kinds)
    found = reader.scan(path)
    assert [s.name for s in found] == ["耳朵", "头发35", "a2_12"]
    assert all(s.has_mesh for s in found)


@pytest.mark.parametrize("make", [sample.cube, sample.pyramid])
@pytest.mark.parametrize("levels", [1, 2, 4])
def test_every_level_has_zbrush_numbering(tmp_path, make, levels):
    s = make("a", levels=levels)
    path = _tool(tmp_path, s)
    top_points, _ = sample.at_level(s, levels)
    for level in range(1, levels + 1):
        _, faces = sample.at_level(s, level)
        mesh = _decode(path, cap=len(faces))
        assert (mesh.level, mesh.levels, mesh.note) == (level, levels, "")
        assert _faces(mesh) == [tuple(f) for f in faces]
        assert np.allclose(mesh.points, top_points[: len(mesh.points)])


def test_a_base_over_the_cap_is_taken_as_it_is(tmp_path):
    assert _decode(_tool(tmp_path, sample.cube("a", levels=3)), cap=2).level == 1


def test_uvs_and_groups_follow_the_faces_up_a_level(tmp_path):
    path = _tool(tmp_path, sample.cube("a", levels=2, uvs=UVS, groups=[1, 1, 2, 2, 3, 9]))
    mesh = _decode(path)
    assert mesh.groups.tolist() == [g for g in (1, 1, 2, 2, 3, 9) for _ in range(4)]
    # the first face's children: each keeps its corner of the parent
    assert mesh.uvs[0].tolist() == [[0, 0], [0.25, 0], [0.25, 0.125], [0, 0.125]]
    assert mesh.uvs[2].tolist() == [[0.25, 0.125], [0.5, 0.125], [0.5, 0.25], [0.25, 0.25]]


def test_a_triangles_uvs(tmp_path):
    tri = [(0.0, 0.0), (0.6, 0.0), (0.0, 0.6)]
    s = sample.pyramid("a", levels=2, uvs=[UVS[0], tri, tri, tri, tri])
    mesh = _decode(_tool(tmp_path, s))
    assert np.allclose(mesh.uvs[4], [[0, 0], [0.3, 0], [0.2, 0.2], [0, 0.3]])
    assert np.allclose(mesh.uvs[6], [[0.2, 0.2], [0.3, 0.3], [0, 0.6], [0, 0.3]])


def test_paint_is_rgb_and_black_is_unpainted(tmp_path):
    path = _tool(tmp_path, sample.cube("a", paint=(10, 20, 30)), sample.cube("b", paint=(0, 0, 0)), sample.cube("c"))
    assert _decode(path, 0).rgb.tolist() == [[10, 20, 30]] * 8
    assert _decode(path, 1).rgb.tolist() == [[reader.UNPAINTED] * 3] * 8
    assert _decode(path, 2).rgb is None


def test_a_mesh_stored_before_the_subtools_own_is_not_taken(tmp_path):
    mesh = _decode(_tool(tmp_path, sample.cube("a", levels=2, groups=[4] * 6, stray_mesh=True)))
    assert len(mesh.faces) == 24 and set(mesh.groups.tolist()) == {4}


def test_a_subtool_without_a_mesh_is_said_and_the_rest_read(tmp_path):
    path = _tool(tmp_path, sample.cube("a"), sample.Sample("folder"), sample.cube("b"))
    assert [s.has_mesh for s in reader.scan(path)] == [True, False, True]
    with pytest.raises(reader.ZtlError, match="no mesh"):
        _decode(path, 1)


def test_levels_that_do_not_add_up_give_the_lowest_level(tmp_path):
    s = sample.cube("a")
    s.points = s.points + [(5.0, 5.0, 5.0)] * 3  # more vertices than any level of a cube has
    mesh = _decode(_tool(tmp_path, s))
    assert (len(mesh.faces), len(mesh.points)) == (6, 8) and "lowest level" in mesh.note


def test_faces_out_of_range_are_refused(tmp_path):
    s = sample.cube("a")
    s.points = s.points[:6]
    with pytest.raises(reader.ZtlError, match="vertices the file does not have"):
        _decode(_tool(tmp_path, s))


def test_files_that_are_not_tools(tmp_path):
    other = tmp_path / "x.ztl"
    other.write_bytes(b"not zbrush" * 20)
    with pytest.raises(reader.ZtlError, match="Not a ZBrush file"):
        reader.scan(other)
    (tmp_path / "empty.ztl").write_bytes(b"")
    with pytest.raises(reader.ZtlError, match="Not a ZBrush file"):
        reader.scan(tmp_path / "empty.ztl")
    with pytest.raises(reader.ZtlError, match="No mesh found.*2022.0.6"):
        reader.scan(_tool(tmp_path, sample.Sample("empty")))


def test_a_cut_file_is_an_error_not_a_crash(tmp_path):
    whole = _tool(tmp_path, sample.cube("a", levels=3, paint=(1, 2, 3))).read_bytes()
    cut = tmp_path / "cut.ztl"
    for n in range(100, len(whole), 97):
        cut.write_bytes(whole[:n])
        with pytest.raises(reader.ZtlError):
            reader.scan(cut)


def test_estimates_for_the_dialog(tmp_path):
    sub = reader.scan(_tool(tmp_path, sample.cube("a", levels=5)))[0]
    assert sub.top_faces == pytest.approx(6 * 4**4, rel=0.05)
    assert sub.faces_at(400) == pytest.approx(6 * 4**3, rel=0.05)
    assert sub.faces_at(1) == pytest.approx(6, abs=1)
    single = reader.scan(_tool(tmp_path, sample.pyramid("a")))[0]
    assert single.top_faces == single.faces_at(1) == 5


def test_shares_cover_every_subtool_once(tmp_path):
    found = reader.scan(_tool(tmp_path, *[sample.cube(str(i), levels=1 + i % 4) for i in range(9)]))
    shares = [reader.share(found, reader.FULL, part, 3) for part in range(3)]
    assert sorted(i for s in shares for i in s) == list(range(9))


def test_shares_of_the_picked_subtools_only(tmp_path):
    found = reader.scan(_tool(tmp_path, *[sample.cube(str(i)) for i in range(6)]))
    shares = [reader.share(found, 1, part, 2, only=[4, 1, 4, 99]) for part in range(2)]
    assert sorted(shares[0] + shares[1]) == [1, 4]


def _volume(mesh):
    """Signed: turning faces inside out changes its sign."""
    q = mesh.faces
    tri = np.concatenate([q[:, :3], q[q[:, 3] >= 0][:, [0, 2, 3]]])
    a, b, c = (mesh.points[tri[:, i]].astype(float) for i in range(3))
    return np.einsum("ij,ij->i", np.cross(a, b), c).sum() / 6


def test_a_reduced_mesh_keeps_its_shape_and_colours(tmp_path):
    path = _tool(tmp_path, sample.cube("a", levels=6, uvs=UVS, groups=[1, 1, 2, 2, 3, 9], paint=(255, 0, 51)))
    full = _decode(path)
    light = reader.reduced(full, 600)
    assert len(full.faces) == 6144
    assert 300 < len(light.faces) < 1200
    faces = _faces(light)
    assert all(len(set(f)) == 3 for f in faces)
    assert {i for f in faces for i in f} == set(range(len(light.points)))
    assert np.allclose(light.points.min(0), full.points.min(0), atol=0.15)
    assert np.allclose(light.points.max(0), full.points.max(0), atol=0.15)
    assert _volume(light) == pytest.approx(_volume(full), rel=0.15)
    assert (light.rgb == (255, 0, 51)).all()
    assert light.uvs is None and light.groups is None and light.reduced


def test_a_mesh_with_no_area_is_not_reduced(tmp_path):
    flat = reader.Mesh(np.zeros((3, 3), np.float32), np.array([[0, 1, 2, -1]]))
    assert reader.reduced(flat, 10) is flat


def test_worker_reads_the_picked_subtools_and_reduces_the_heavy(tmp_path):
    first = sample.write_ztl(tmp_path / "a.ztl", [sample.cube("a")])
    dense = sample.at_level(sample.cube("dense", levels=5), 5)
    second = sample.write_ztl(tmp_path / "b.ztl", [
        sample.cube("left out"), sample.Sample("dense", *dense, uvs=None), sample.pyramid("small", levels=3)])
    out = tmp_path / "out"
    out.mkdir()
    run = subprocess.run([sys.executable, "-I", str(READER), str(first), str(second), "--out", str(out),
                          "--cap", "1", "--reduce", "200", "--only", "1:2,1"], capture_output=True, check=True)
    events = [json.loads(line) for line in run.stdout.decode("utf-8").splitlines()]
    assert [(e["file"], e["subtools"]) for e in events if e["event"] == "file"] == [(1, 2)]
    got = {e["name"]: e for e in events if e["event"] == "subtool"}
    assert set(got) == {"dense", "small"}
    assert got["dense"]["reduced"] and got["dense"]["faces"] < 500 and not got["small"]["reduced"]
    assert {p.name[:7] for p in out.iterdir()} == {"01_0001", "01_0002"}


def test_worker_writes_flat_arrays_for_blender(tmp_path):
    path = _tool(tmp_path, sample.cube("头发", levels=2, uvs=UVS, groups=[1, 2, 1, 2, 1, 2], paint=(255, 0, 51)),
                 sample.Sample("folder"), sample.pyramid("b"))
    out = tmp_path / "out"
    out.mkdir()
    run = subprocess.run([sys.executable, "-I", str(READER), str(path), str(tmp_path / "gone.ztl"), "--out", str(out),
                          "--cap", "0", "--scale", "0.5", "--flip-v"], capture_output=True, check=True)
    events = [json.loads(line) for line in run.stdout.decode("utf-8").splitlines()]
    assert [e["event"] for e in events] == ["file", "subtool", "subtool", "subtool", "file_error", "done"]
    by_name = {e["name"]: e for e in events if e["event"] == "subtool"}
    assert "no mesh" in by_name["folder"]["error"]
    item = by_name["头发"]
    assert (item["faces"], item["level"], item["levels"]) == (24, 2, 2)

    def read(key, dtype):
        return np.fromfile(out / f"{item['stem']}_{key}.bin", dtype)

    assert read("co", "<f4")[:3].tolist() == [-0.5, -0.5, 0.5]  # (-1, -1, -1): x, z, -y, halved
    assert len(read("loops", "<i4")) == 96 and read("starts", "<i4")[:3].tolist() == [0, 4, 8]
    assert read("uv", "<f4")[:4].tolist() == [0, 1, 0.25, 1]  # flipped
    assert np.allclose(read("rgba", "<f4")[:4], [1, 0, 0.2, 1])
    assert read("groups", "<i4")[:5].tolist() == [1, 1, 1, 1, 2]
    assert by_name["b"]["arrays"] == ["co", "loops", "starts"]


def test_the_part_the_add_on_imports_needs_no_numpy():
    code = ("import runpy, sys; sys.modules['numpy'] = None; "
            f"m = runpy.run_path({str(READER)!r}); print('scan' in m)")
    run = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert run.stdout.strip() == "True", run.stderr
