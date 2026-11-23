"""Standalone Blender 3.3 renderer: RGB/mask plus signed local XYZ in millimeters."""
import hashlib
import json
import os
from pathlib import Path

import bpy
from mathutils import Matrix
import numpy as np

cad = Path(os.environ["FR3_CAD"])
out = Path(os.environ["FR3_TEMPLATE_OUTPUT"])
poses = np.load(os.environ["FR3_POSES"], allow_pickle=False)
color = [float(x) for x in os.environ["FR3_COLOR"].split(",")]
out.mkdir(parents=True, exist_ok=True)
if poses.shape != (42, 4, 4):
    raise ValueError("Expected SAM-6D's 42 official template poses")
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_mesh.ply(filepath=str(cad))
objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if len(objects) != 1:
    raise ValueError("Expected a single centered CAD mesh")
obj = objects[0]
vertices = np.array([tuple(v.co) for v in obj.data.vertices])
bounds = np.array([vertices.min(0), vertices.max(0)])
if not np.allclose(bounds.mean(0), 0, atol=0.01):
    raise ValueError("CAD must be centered before rendering; imported bounds=" + repr(bounds.tolist()))
scale = 1.0 / (2 * np.linalg.norm(bounds, axis=1).max())
obj.scale = (scale,) * 3
obj.data.materials.clear()
material = bpy.data.materials.new("RepresentativeColor")
material.use_nodes = True
# GUI/config RGB is display sRGB; Blender material inputs are linear.
linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in color]
material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*linear, 1)
material.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.65
obj.data.materials.append(material)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 16
scene.cycles.use_denoising = False
scene.render.resolution_x = scene.render.resolution_y = 512
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
scene.view_settings.exposure = 0
scene.view_settings.gamma = 1
world = bpy.data.worlds.new("TemplateWorld")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
scene.world = world
camera_data = bpy.data.cameras.new("TemplateCamera")
camera_data.lens = 50
camera_data.sensor_width = 36
camera_data.sensor_fit = "HORIZONTAL"
camera_data.clip_start = 0.001
camera_data.clip_end = 100
camera = bpy.data.objects.new("TemplateCamera", camera_data)
scene.collection.objects.link(camera)
scene.camera = camera
light_data = bpy.data.lights.new("TemplateLight", type="POINT")
light_data.energy = 1000
light = bpy.data.objects.new("TemplateLight", light_data)
scene.collection.objects.link(light)
xyz_material = bpy.data.materials.new("SignedXYZ")
xyz_material.use_nodes = True
nodes = xyz_material.node_tree.nodes
nodes.clear()
tex = nodes.new("ShaderNodeTexCoord")
multiply = nodes.new("ShaderNodeVectorMath")
multiply.operation = "SCALE"
multiply.inputs[3].default_value = 0.5 * scale
add = nodes.new("ShaderNodeVectorMath")
add.operation = "ADD"
add.inputs[1].default_value = (0.5, 0.5, 0.5)
emission = nodes.new("ShaderNodeEmission")
output = nodes.new("ShaderNodeOutputMaterial")
links = xyz_material.node_tree.links
links.new(tex.outputs["Object"], multiply.inputs[0])
links.new(multiply.outputs["Vector"], add.inputs[0])
links.new(add.outputs["Vector"], emission.inputs[0])
links.new(emission.outputs[0], output.inputs["Surface"])
metadata = {"complete": False, "render_scale": float(scale), "bounds_mm": bounds.tolist(),
            "resolution": [512, 512], "K": [[50 / 36 * 512, 0, 255.5], [0, 50 / 36 * 512, 255.5], [0, 0, 1]],
            "xyz_units": os.environ.get('FR3_XYZ_UNITS', "mm, signed local centered CAD"), "texture": False,
            "representative_rgb": color, "poses_opencv": []}
for i, official in enumerate(poses):
    pose = official.copy()
    pose[:3, 1:3] *= -1
    pose[:3, 3] *= 0.002
    camera.matrix_world = Matrix(pose.tolist())
    light.location = tuple(pose[:3, 3] * 2.5)
    cv_pose = pose.copy()
    cv_pose[:3, 1:3] *= -1
    metadata["poses_opencv"].append(cv_pose.tolist())
    obj.data.materials[0] = material
    scene.cycles.samples = 16
    scene.cycles.filter_width = 1.5
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(out / ("rgb_%d.png" % i))
    bpy.ops.render.render(write_still=True)
    obj.data.materials[0] = xyz_material
    scene.cycles.samples = 1
    scene.cycles.filter_width = 0.01
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32"
    exr = out / ("coordinates_%d.exr" % i)
    scene.render.filepath = str(exr)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(exr), check_existing=False)
    pixels = np.empty(512 * 512 * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    rgba = pixels.reshape(512, 512, 4)[::-1].copy()
    xyz = (rgba[:, :, :3] - 0.5) * (2.0 / scale)
    mask = rgba[:, :, 3] > 0.5
    xyz[~mask] = 0
    if not mask.any() or not np.isfinite(xyz).all():
        raise ValueError("Invalid XYZ in view %d" % i)
    np.save(out / ("xyz_%d.npy" % i), xyz.astype(np.float32))
    bpy.data.images.remove(image)
    exr.unlink()
    # Blender saves RGBA; the coordinator converts these to scalar mask/RGB images.
    mask_image = bpy.data.images.new("mask_%d" % i, width=512, height=512, alpha=True)
    mask_rgba = np.ones((512, 512, 4), dtype=np.float32)
    mask_rgba[:, :, :3] = mask[:, :, None]
    mask_image.pixels.foreach_set(mask_rgba[::-1].flatten())
    mask_image.filepath_raw = str(out / ("mask_%d.png" % i))
    mask_image.file_format = "PNG"
    mask_image.save()
    bpy.data.images.remove(mask_image)
    print("TEMPLATE %d/42" % (i + 1), flush=True)
metadata["complete"] = True
(out / "render_info.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
