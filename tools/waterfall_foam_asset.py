import math
import sys
from pathlib import Path

import bpy


OUTPUT = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(bpy.data.filepath)
ROOT_NAME = "Waterfall Bubbles"
COLLECTION_NAME = "Waterfall_Modular"
MATERIAL_NAME = "Waterfall Foam"
SAMPLE_FRAMES = (1, 7, 13, 19)


def clear_children(root):
    for child in list(root.children_recursive):
        data = child.data
        bpy.data.objects.remove(child, do_unlink=True)
        if data is not None and data.users == 0:
            collection = getattr(bpy.data, data.bl_rna.identifier.lower() + "s", None)
            if collection is not None:
                collection.remove(data)


def socket(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value


def build_material():
    material = bpy.data.materials.get(MATERIAL_NAME)
    if material is None:
        material = bpy.data.materials.new(MATERIAL_NAME)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.name = "Foam Output"
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    shader.name = "Foam Principled"
    socket(shader, "Metallic", 0.0)
    socket(shader, "Roughness", 0.38)
    socket(shader, "IOR", 1.33)
    socket(shader, "Specular IOR Level", 0.42)
    socket(shader, "Emission Strength", 0.18)

    texcoord = tree.nodes.new("ShaderNodeTexCoord")
    texcoord.name = "Foam Coordinates"
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.name = "Foam Breakup"
    noise.noise_dimensions = "3D"
    socket(noise, "Scale", 8.0)
    socket(noise, "Detail", 3.0)
    socket(noise, "Roughness", 0.72)
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.name = "Foam Colour Ramp"
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].position = 0.34
    ramp.color_ramp.elements[0].color = (0.52, 0.82, 0.96, 1.0)
    ramp.color_ramp.elements[1].position = 0.58
    ramp.color_ramp.elements[1].color = (0.90, 0.98, 1.0, 1.0)
    bright = ramp.color_ramp.elements.new(0.76)
    bright.color = (1.0, 1.0, 1.0, 1.0)

    layer = tree.nodes.new("ShaderNodeLayerWeight")
    layer.name = "Foam Rim Facing"
    socket(layer, "Blend", 0.34)
    rim_ramp = tree.nodes.new("ShaderNodeValToRGB")
    rim_ramp.name = "Foam Rim Ramp"
    rim_ramp.color_ramp.elements[0].position = 0.12
    rim_ramp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    rim_ramp.color_ramp.elements[1].position = 0.68
    rim_ramp.color_ramp.elements[1].color = (0.46, 0.78, 0.94, 1.0)

    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.name = "Foam Rim Mix"
    mix.blend_type = "SCREEN"
    mix.inputs[0].default_value = 0.58
    emission_mix = tree.nodes.new("ShaderNodeMixRGB")
    emission_mix.name = "Foam Emission Tint"
    emission_mix.blend_type = "MULTIPLY"
    emission_mix.inputs[0].default_value = 1.0
    emission_mix.inputs[2].default_value = (0.58, 0.84, 0.98, 1.0)

    tree.links.new(texcoord.outputs["Generated"], noise.inputs["Vector"])
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    tree.links.new(layer.outputs["Facing"], rim_ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], mix.inputs[1])
    tree.links.new(rim_ramp.outputs["Color"], mix.inputs[2])
    tree.links.new(mix.outputs[0], shader.inputs["Base Color"])
    tree.links.new(mix.outputs[0], emission_mix.inputs[1])
    tree.links.new(emission_mix.outputs[0], shader.inputs["Emission Color"])
    tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def finish_object(obj, root, material, name, base, amplitude, phase):
    obj.name = name
    obj.data.name = name + " Mesh"
    obj.parent = root
    obj.data.materials.clear()
    obj.data.materials.append(material)
    for step, frame in enumerate(SAMPLE_FRAMES):
        sample = 0 if step == 3 else step
        angle = phase + sample * math.tau / 3.0
        obj.location = (
            base[0] + amplitude[0] * math.cos(angle),
            base[1] + amplitude[1] * math.sin(angle),
            base[2] + amplitude[2] * math.sin(angle + 0.65),
        )
        obj.keyframe_insert("location", frame=frame)
    if obj.animation_data and obj.animation_data.action:
        action = obj.animation_data.action
        # Blender 5 actions use layered channels; the default interpolation is
        # sufficient because production exports sample only the authored keys.
        action.name = name + " Position"


def add_bubble(root, material, index, base, radius, squash, amplitude, phase):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=radius,
                                         location=(0.0, 0.0, 0.0))
    obj = bpy.context.object
    obj.scale = (1.0, 0.88, squash)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    finish_object(obj, root, material, "Waterfall Foam Bubble %02d" % index,
                  base, amplitude, phase)


def add_ring(root, material, index, base, major, stretch, amplitude, phase):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=0.012,
                                    major_segments=16, minor_segments=6,
                                    location=(0.0, 0.0, 0.0))
    obj = bpy.context.object
    obj.scale = (stretch, 0.72, 0.45)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    finish_object(obj, root, material, "Waterfall Foam Ring %02d" % index,
                  base, amplitude, phase)


root = bpy.data.objects.get(ROOT_NAME)
if root is None:
    root = bpy.data.objects.new(ROOT_NAME, None)
    bpy.data.collections[COLLECTION_NAME].objects.link(root)
clear_children(root)
material = build_material()

bubbles = (
    ((-0.285, 0.015, 0.036), 0.055, 0.55, (0.020, 0.030, 0.008), 0.1),
    ((-0.205, -0.050, 0.030), 0.040, 0.48, (0.026, 0.020, 0.007), 1.7),
    ((-0.125, 0.055, 0.042), 0.070, 0.58, (0.018, 0.025, 0.010), 3.2),
    ((-0.035, -0.010, 0.027), 0.036, 0.45, (0.028, 0.028, 0.006), 4.8),
    ((0.045, 0.065, 0.036), 0.052, 0.52, (0.020, 0.024, 0.008), 2.2),
    ((0.130, -0.045, 0.043), 0.068, 0.58, (0.018, 0.030, 0.010), 5.5),
    ((0.215, 0.030, 0.029), 0.042, 0.48, (0.025, 0.020, 0.007), 3.9),
    ((0.285, -0.020, 0.034), 0.052, 0.53, (0.020, 0.026, 0.008), 1.0),
)
for index, args in enumerate(bubbles, 1):
    add_bubble(root, material, index, *args)

rings = (
    ((-0.245, -0.020, 0.010), 0.052, 1.35, (0.018, 0.016, 0.003), 2.5),
    ((-0.085, 0.020, 0.010), 0.062, 1.45, (0.016, 0.020, 0.003), 5.0),
    ((0.090, -0.015, 0.010), 0.056, 1.38, (0.018, 0.016, 0.003), 0.6),
    ((0.245, 0.025, 0.010), 0.050, 1.30, (0.016, 0.020, 0.003), 3.7),
)
for index, args in enumerate(rings, 1):
    add_ring(root, material, index, *args)

bpy.context.scene.frame_start = 1
# The shared blend's flat-water renderer still owns frames 1-32. Foam samples
# only 1, 7 and 13, but must not shorten the production animation range.
bpy.context.scene.frame_end = max(bpy.context.scene.frame_end, 32)
bpy.context.scene.frame_set(1)
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(OUTPUT))
print("WATERFALL_FOAM_SAVED", OUTPUT)
