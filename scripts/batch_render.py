"""Render one still per camera, for every .blend file given, without opening the Blender UI.

Usage:
    blender -b --python scripts/batch_render.py -- OUT_DIR file1.blend [file2.blend ...]

Output: OUT_DIR/<blend name>/<camera name>.<ext>
"""

import os
import sys

import bpy


def render_cameras(out_dir):
    scene = bpy.context.scene
    os.makedirs(out_dir, exist_ok=True)
    cams = sorted((o for o in scene.objects if o.type == "CAMERA"), key=lambda o: o.name)
    written = []
    for cam in cams:
        scene.camera = cam
        scene.render.filepath = os.path.join(out_dir, bpy.path.clean_name(cam.name))
        bpy.ops.render.render(write_still=True)
        written.append(scene.render.filepath + scene.render.file_extension)
    return written


def main(argv):
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    if len(args) < 2:
        print(__doc__)
        return 1
    out_root, blends = os.path.abspath(args[0]), args[1:]
    failures = 0
    for blend in blends:
        name = os.path.splitext(os.path.basename(blend))[0]
        try:
            bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
            files = render_cameras(os.path.join(out_root, name))
            print("[OK]   %s: %d images" % (blend, len(files)))
        except Exception as exc:  # keep going through the batch
            failures += 1
            print("[FAIL] %s: %s" % (blend, exc))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
