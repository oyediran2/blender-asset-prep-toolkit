"""Asset Prep Toolkit: check, clean, export and render 3D assets in Blender.

Panel: 3D Viewport > Sidebar (N) > Asset Prep
"""

bl_info = {
    "name": "Asset Prep Toolkit",
    "author": "Oyediran Marius Oyebanji",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > Asset Prep",
    "description": "Mesh and UV checks, scene cleanup, batch .glb export with LODs, batch camera rendering",
    "category": "Import-Export",
}

import os

import bpy
import bmesh
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

REPORT_TEXT = "AssetPrep_Report"


# ---------------------------------------------------------------- helpers

def _targets(context, only_selected):
    objs = context.selected_objects if only_selected else context.scene.objects
    return [o for o in objs if o.type == "MESH"]


def check_mesh(obj, tol=1e-6):
    """Return a list of human-readable problems found on one mesh object."""
    problems = []
    me = obj.data

    if any(abs(s - 1.0) > 1e-4 for s in obj.scale):
        problems.append("unapplied scale (%s)" % ", ".join("%.3g" % s for s in obj.scale))
    if any(s < 0 for s in obj.scale):
        problems.append("negative scale (normals may flip on export)")
    if any(abs(r) > 1e-4 for r in obj.rotation_euler):
        problems.append("unapplied rotation")
    if not me.uv_layers:
        problems.append("no UV map")
    if not any(slot.material for slot in obj.material_slots):
        problems.append("no material")

    bm = bmesh.new()
    bm.from_mesh(me)
    try:
        non_manifold = sum(1 for e in bm.edges if not e.is_manifold and not e.is_boundary)
        boundary = sum(1 for e in bm.edges if e.is_boundary)
        loose_verts = sum(1 for v in bm.verts if not v.link_edges)
        loose_edges = sum(1 for e in bm.edges if not e.link_faces)
        ngons = sum(1 for f in bm.faces if len(f.verts) > 4)
        degenerate = sum(1 for f in bm.faces if f.calc_area() < tol)

        if non_manifold:
            problems.append("%d non-manifold edges" % non_manifold)
        if boundary:
            problems.append("%d open boundary edges" % boundary)
        if loose_verts:
            problems.append("%d loose vertices" % loose_verts)
        if loose_edges:
            problems.append("%d loose edges" % loose_edges)
        if ngons:
            problems.append("%d n-gons (faces with more than 4 sides)" % ngons)
        if degenerate:
            problems.append("%d zero-area faces" % degenerate)

        uv = bm.loops.layers.uv.active
        if uv is not None:
            outside = 0
            zero_uv = 0
            for f in bm.faces:
                coords = [l[uv].uv.copy() for l in f.loops]
                if any(c.x < -tol or c.x > 1 + tol or c.y < -tol or c.y > 1 + tol for c in coords):
                    outside += 1
                if len(coords) >= 3:
                    area = 0.0
                    for i in range(len(coords)):
                        a, b = coords[i], coords[(i + 1) % len(coords)]
                        area += a.x * b.y - b.x * a.y
                    if abs(area) * 0.5 < tol * tol:
                        zero_uv += 1
            if outside:
                problems.append("%d faces with UVs outside 0-1" % outside)
            if zero_uv:
                problems.append("%d faces with collapsed (zero-area) UVs" % zero_uv)
    finally:
        bm.free()
    return problems


def write_report(lines):
    txt = bpy.data.texts.get(REPORT_TEXT) or bpy.data.texts.new(REPORT_TEXT)
    txt.clear()
    txt.write("\n".join(lines) + "\n")
    return txt


# ---------------------------------------------------------------- settings

class APT_Settings(bpy.types.PropertyGroup):
    only_selected: BoolProperty(
        name="Selected only", default=True,
        description="Act on selected objects only; otherwise every mesh in the scene")
    export_dir: StringProperty(
        name="Export folder", subtype="DIR_PATH", default="//export/")
    export_mode: EnumProperty(
        name="Group by",
        items=[("OBJECT", "Object", "One .glb per object"),
               ("COLLECTION", "Collection", "One .glb per top-level collection")],
        default="OBJECT")
    make_lods: BoolProperty(name="Make LODs", default=False)
    lod_count: IntProperty(name="LOD levels", default=3, min=2, max=6)
    lod_ratio: FloatProperty(
        name="Ratio per level", default=0.5, min=0.05, max=0.95,
        description="Each LOD keeps this fraction of the previous level's faces")
    render_dir: StringProperty(
        name="Render folder", subtype="DIR_PATH", default="//renders/")


# ---------------------------------------------------------------- operators

class APT_OT_validate(bpy.types.Operator):
    """Check meshes for topology, UV, transform and material problems"""
    bl_idname = "asset_prep.validate"
    bl_label = "Check Meshes"
    bl_options = {"REGISTER"}

    def execute(self, context):
        s = context.scene.asset_prep
        objs = _targets(context, s.only_selected)
        if not objs:
            self.report({"WARNING"}, "No mesh objects to check")
            return {"CANCELLED"}
        lines, bad = ["Asset Prep mesh check", ""], 0
        for obj in objs:
            probs = check_mesh(obj)
            if probs:
                bad += 1
                lines.append("[FAIL] %s" % obj.name)
                lines += ["    - " + p for p in probs]
            else:
                lines.append("[OK]   %s" % obj.name)
        lines += ["", "%d of %d objects have problems." % (bad, len(objs))]
        write_report(lines)
        level = {"WARNING"} if bad else {"INFO"}
        self.report(level, "%d of %d objects have problems. See text '%s'." % (bad, len(objs), REPORT_TEXT))
        return {"FINISHED"}


class APT_OT_cleanup(bpy.types.Operator):
    """Apply transforms, rename mesh data, drop empty material slots and purge unused data"""
    bl_idname = "asset_prep.cleanup"
    bl_label = "Clean Up Scene"
    bl_options = {"REGISTER", "UNDO"}

    apply_transforms: BoolProperty(name="Apply rotation and scale", default=True)
    rename_data: BoolProperty(name="Name mesh data after object", default=True)
    clear_slots: BoolProperty(name="Remove empty material slots", default=True)
    purge: BoolProperty(name="Purge unused data", default=True)

    def execute(self, context):
        s = context.scene.asset_prep
        objs = _targets(context, s.only_selected)
        renamed = slots = 0

        if self.apply_transforms and objs:
            if context.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            prev_sel = list(context.selected_objects)
            prev_active = context.view_layer.objects.active
            bpy.ops.object.select_all(action="DESELECT")
            single_user = [o for o in objs if o.data.users == 1]
            for o in single_user:
                o.select_set(True)
            if single_user:
                context.view_layer.objects.active = single_user[0]
                bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
            skipped = len(objs) - len(single_user)
            if skipped:
                self.report({"WARNING"}, "%d objects share mesh data; transforms not applied to them" % skipped)
            bpy.ops.object.select_all(action="DESELECT")
            for o in prev_sel:
                o.select_set(True)
            context.view_layer.objects.active = prev_active

        for o in objs:
            if self.rename_data and o.data.users == 1 and o.data.name != o.name:
                o.data.name = o.name
                renamed += 1
            if self.clear_slots:
                for i in reversed(range(len(o.material_slots))):
                    if o.material_slots[i].material is None:
                        o.active_material_index = i
                        with context.temp_override(object=o):
                            bpy.ops.object.material_slot_remove()
                        slots += 1

        purged = 0
        if self.purge:
            before = sum(len(c) for c in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.textures))
            bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
            after = sum(len(c) for c in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.textures))
            purged = before - after

        self.report({"INFO"}, "Cleaned %d objects: %d data renamed, %d empty slots removed, %d unused blocks purged"
                    % (len(objs), renamed, slots, purged))
        return {"FINISHED"}


def _export_glb(context, objs, path):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_apply=True)


def _add_decimate(objs, ratio):
    mods = []
    for o in objs:
        if o.type == "MESH":
            m = o.modifiers.new("APT_LOD", "DECIMATE")
            m.ratio = ratio
            mods.append((o, m))
    return mods


class APT_OT_export_glb(bpy.types.Operator):
    """Export each object or collection to its own .glb, with optional LODs"""
    bl_idname = "asset_prep.export_glb"
    bl_label = "Batch Export .glb"
    bl_options = {"REGISTER"}

    def execute(self, context):
        s = context.scene.asset_prep
        out = bpy.path.abspath(s.export_dir)
        if not out:
            self.report({"ERROR"}, "Set an export folder (save the .blend first if using //)")
            return {"CANCELLED"}
        os.makedirs(out, exist_ok=True)
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        if s.export_mode == "OBJECT":
            groups = [(o.name, [o]) for o in _targets(context, s.only_selected)]
        else:
            groups = []
            for col in context.scene.collection.children:
                members = [o for o in col.all_objects if o.type in {"MESH", "ARMATURE", "EMPTY"}]
                if members:
                    groups.append((col.name, members))
        if not groups:
            self.report({"WARNING"}, "Nothing to export")
            return {"CANCELLED"}

        prev_sel = list(context.selected_objects)
        prev_active = context.view_layer.objects.active
        written = []
        try:
            for name, objs in groups:
                safe = bpy.path.clean_name(name)
                if not s.make_lods:
                    p = os.path.join(out, safe + ".glb")
                    _export_glb(context, objs, p)
                    written.append(p)
                    continue
                for lvl in range(s.lod_count):
                    mods = _add_decimate(objs, s.lod_ratio ** lvl) if lvl else []
                    try:
                        p = os.path.join(out, "%s_LOD%d.glb" % (safe, lvl))
                        _export_glb(context, objs, p)
                        written.append(p)
                    finally:
                        for o, m in mods:
                            o.modifiers.remove(m)
        finally:
            bpy.ops.object.select_all(action="DESELECT")
            for o in prev_sel:
                if o.name in bpy.data.objects:
                    o.select_set(True)
            context.view_layer.objects.active = prev_active

        self.report({"INFO"}, "Wrote %d .glb files to %s" % (len(written), out))
        return {"FINISHED"}


def render_all_cameras(scene, out_dir):
    """Render one still per camera in the scene. Returns the file paths written."""
    out_dir = bpy.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    original_cam = scene.camera
    original_path = scene.render.filepath
    written = []
    try:
        for cam in sorted((o for o in scene.objects if o.type == "CAMERA"), key=lambda o: o.name):
            scene.camera = cam
            path = os.path.join(out_dir, bpy.path.clean_name(cam.name))
            scene.render.filepath = path
            bpy.ops.render.render(write_still=True, scene=scene.name)
            written.append(path + scene.render.file_extension)
    finally:
        scene.camera = original_cam
        scene.render.filepath = original_path
    return written


class APT_OT_render_cameras(bpy.types.Operator):
    """Render a still from every camera in the scene"""
    bl_idname = "asset_prep.render_cameras"
    bl_label = "Render All Cameras"
    bl_options = {"REGISTER"}

    def execute(self, context):
        s = context.scene.asset_prep
        files = render_all_cameras(context.scene, s.render_dir)
        if not files:
            self.report({"WARNING"}, "No cameras in the scene")
            return {"CANCELLED"}
        self.report({"INFO"}, "Rendered %d cameras" % len(files))
        return {"FINISHED"}


# ---------------------------------------------------------------- UI

class APT_PT_panel(bpy.types.Panel):
    bl_label = "Asset Prep"
    bl_idname = "APT_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Asset Prep"

    def draw(self, context):
        s = context.scene.asset_prep
        col = self.layout.column()
        col.prop(s, "only_selected")

        box = col.box()
        box.label(text="Check and clean", icon="CHECKMARK")
        box.operator(APT_OT_validate.bl_idname, icon="VIEWZOOM")
        box.operator(APT_OT_cleanup.bl_idname, icon="BRUSH_DATA")

        box = col.box()
        box.label(text="Export", icon="EXPORT")
        box.prop(s, "export_dir")
        box.prop(s, "export_mode")
        box.prop(s, "make_lods")
        if s.make_lods:
            row = box.row(align=True)
            row.prop(s, "lod_count")
            row.prop(s, "lod_ratio")
        box.operator(APT_OT_export_glb.bl_idname, icon="FILE_3D")

        box = col.box()
        box.label(text="Render", icon="RENDER_STILL")
        box.prop(s, "render_dir")
        box.operator(APT_OT_render_cameras.bl_idname, icon="CAMERA_DATA")


classes = (
    APT_Settings,
    APT_OT_validate,
    APT_OT_cleanup,
    APT_OT_export_glb,
    APT_OT_render_cameras,
    APT_PT_panel,
)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.asset_prep = PointerProperty(type=APT_Settings)


def unregister():
    del bpy.types.Scene.asset_prep
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
