"""Runs the add-on against a generated scene. Run with: python tests/test_toolkit.py (needs the bpy module)."""

import os
import sys
import tempfile

import bpy

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import asset_prep_toolkit as apt  # noqa: E402


def fresh_scene():
    try:
        apt.unregister()
    except Exception:
        pass
    bpy.ops.wm.read_factory_settings(use_empty=True)
    apt.register()
    scene = bpy.context.scene
    scene.asset_prep.only_selected = False
    return scene


def test_validation():
    fresh_scene()
    # Clean cube: UVs from the primitive, material, applied transforms.
    bpy.ops.mesh.primitive_cube_add()
    good = bpy.context.object
    good.name = "Good"
    good.data.materials.append(bpy.data.materials.new("M"))
    assert apt.check_mesh(good) == [], apt.check_mesh(good)

    # Bad: scaled, no material, an n-gon, a loose vertex, an open edge, no UVs.
    bpy.ops.mesh.primitive_circle_add(vertices=8, fill_type="NGON")
    bad = bpy.context.object
    bad.name = "Bad"
    bad.scale = (2, 2, 2)
    bad.data.vertices.add(1)
    while bad.data.uv_layers:
        bad.data.uv_layers.remove(bad.data.uv_layers[0])
    probs = " | ".join(apt.check_mesh(bad))
    for expected in ("unapplied scale", "no UV map", "no material", "n-gons", "loose vertices", "open boundary"):
        assert expected in probs, (expected, probs)

    assert bpy.ops.asset_prep.validate() == {"FINISHED"}
    report = bpy.data.texts[apt.REPORT_TEXT].as_string()
    assert "[OK]   Good" in report and "[FAIL] Bad" in report
    print("validation ok:", probs)


def test_cleanup():
    scene = fresh_scene()
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    obj.name = "Crate"
    obj.scale = (3, 1, 1)
    obj.data.materials.append(None)
    bpy.data.materials.new("Orphan")
    assert bpy.ops.asset_prep.cleanup() == {"FINISHED"}
    assert tuple(round(s, 4) for s in obj.scale) == (1, 1, 1)
    assert obj.data.name == "Crate"
    assert len(obj.material_slots) == 0
    assert "Orphan" not in bpy.data.materials
    print("cleanup ok")


def test_export_and_lods():
    scene = fresh_scene()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16)
    sphere = bpy.context.object
    sphere.name = "Ball"
    faces0 = len(sphere.data.polygons)
    with tempfile.TemporaryDirectory() as d:
        scene.asset_prep.export_dir = d
        scene.asset_prep.make_lods = True
        scene.asset_prep.lod_count = 3
        assert bpy.ops.asset_prep.export_glb() == {"FINISHED"}
        files = sorted(os.listdir(d))
        assert files == ["Ball_LOD0.glb", "Ball_LOD1.glb", "Ball_LOD2.glb"], files
        sizes = [os.path.getsize(os.path.join(d, f)) for f in files]
        assert sizes[0] > sizes[1] > sizes[2], sizes
    assert not any(m.name == "APT_LOD" for m in sphere.modifiers), "LOD modifiers must be removed"
    assert len(sphere.data.polygons) == faces0
    print("export ok, LOD sizes:", sizes)


def test_render_cameras():
    scene = fresh_scene()
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = 64
    bpy.ops.mesh.primitive_cube_add()
    for name, loc in (("CamA", (6, -6, 4)), ("CamB", (-6, -6, 4))):
        bpy.ops.object.camera_add(location=loc)
        bpy.context.object.name = name
    with tempfile.TemporaryDirectory() as d:
        files = apt.render_all_cameras(scene, d)
        assert [os.path.basename(f) for f in files] == ["CamA.png", "CamB.png"], files
        assert all(os.path.getsize(f) > 0 for f in files)
    print("render ok")


if __name__ == "__main__":
    test_validation()
    test_cleanup()
    test_export_and_lods()
    test_render_cameras()
    print("ALL TESTS PASSED")
