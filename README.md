# Asset Prep Toolkit for Blender

A Blender add-on for getting 3D assets ready to ship: check meshes for common problems, clean up the scene, batch-export `.glb` files with LODs, and render every camera in one go.

Works in Blender 4.2 and later (tested on Blender 5.3).

## Features

**Check Meshes** writes a report to the Text Editor (`AssetPrep_Report`) for each mesh, flagging:
- non-manifold edges, open boundary edges, loose vertices and edges
- n-gons and zero-area faces
- missing UV maps, UVs outside 0-1, collapsed (zero-area) UVs
- unapplied rotation or scale, negative scale
- missing material

**Clean Up Scene**
- applies rotation and scale (skips objects that share mesh data)
- renames mesh data to match its object
- removes empty material slots
- purges unused data blocks

**Batch Export .glb**
- one `.glb` per object, or per top-level collection
- optional LODs: `Name_LOD0.glb`, `Name_LOD1.glb`, ... each keeping a set fraction of the previous level's faces (Decimate), without changing your original meshes

**Render All Cameras**: renders one still per camera to a folder, named after the camera.

## Install

1. Download `asset_prep_toolkit.zip` from Releases (or zip the `asset_prep_toolkit` folder).
2. In Blender: Edit > Preferences > Get Extensions > the drop-down arrow > Install from Disk, and choose the zip. In Blender 4.1 or earlier: Edit > Preferences > Add-ons > Install.
3. Open the 3D Viewport sidebar (N) and pick the **Asset Prep** tab.

Untick **Selected only** to act on every mesh in the scene.

## Command-line batch render

Render every camera in several `.blend` files without opening Blender's interface:

```
blender -b --python scripts/batch_render.py -- renders/ shot01.blend shot02.blend
```

Images go to `renders/<blend name>/<camera name>.png`.

## Tests

Tests build scenes from scratch and run every feature. They need Blender's Python module:

```
pip install bpy
python tests/test_toolkit.py
```

## Licence

GPL-3.0-or-later, as required for Blender add-ons.
