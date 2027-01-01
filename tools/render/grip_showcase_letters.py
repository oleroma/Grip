"""The solid letters of the showcase clip (grip_showcase.py), in matte glass or chrome. Where they are is in letter_poses()
of grip_showcase_story.py; this makes their shapes and materials and puts them into the scene."""
import os

import bpy
import grip_showcase_story as story
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "blender", "fonts", "Rubik-Bold.ttf")
DEEP, ROUND = 0.13, 0.075       # half the thickness and the round edge of a letter, for capitals 1 high
SHARP = 0.6                     # radians: flatter edges than this are smooth


def material(name, values, waves):
    """(material, its shader, a normal that runs in soft waves over the letters: flat faces would mirror one spot only)"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    N, L = mat.node_tree.nodes, mat.node_tree.links
    shader = N["Principled BSDF"]
    for key, value in values.items():
        shader.inputs[key].default_value = value
    noise, bump = N.new("ShaderNodeTexNoise"), N.new("ShaderNodeBump")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 1.7, 0.0
    L.new(N.new("ShaderNodeTexCoord").outputs["Object"], noise.inputs["Vector"])
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 1.0, waves
    L.new(noise.outputs["Fac"], bump.inputs["Height"])
    L.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return mat, shader, bump.outputs["Normal"]


def glass():
    """Matte glass: the film shows through it as soft colours, and its frost catches the lamps."""
    mat, shader, _ = material("letters glass", {"Base Color": (0.95, 0.98, 1.0, 1), "Roughness": 0.20, "IOR": 1.45,
                              "Transmission Weight": 0.94, "Coat Weight": 0.8, "Coat Roughness": 0.04}, 6.0)
    return mat, None


def chrome():
    """Chrome that mirrors the film as if it went on all round the stage."""
    mat, shader, normal = material("letters chrome", {"Base Color": (0.86, 0.87, 0.90, 1), "Metallic": 1.0, "Roughness": 0.06}, 14.0)
    N, L = mat.node_tree.nodes, mat.node_tree.links
    away, turned, place = N.new("ShaderNodeNewGeometry"), N.new("ShaderNodeVectorMath"), N.new("ShaderNodeMapping")
    turned.operation = "REFLECT"
    ahead = N.new("ShaderNodeVectorMath")
    ahead.operation = "SCALE"
    ahead.inputs["Scale"].default_value = -1
    L.new(away.outputs["Incoming"], ahead.inputs[0])
    L.new(ahead.outputs[0], turned.inputs[0])
    L.new(normal, turned.inputs[1])
    flat = N.new("ShaderNodeSeparateXYZ")
    upright = N.new("ShaderNodeCombineXYZ")
    L.new(turned.outputs[0], flat.inputs[0])
    L.new(flat.outputs["X"], upright.inputs["X"])
    L.new(flat.outputs["Z"], upright.inputs["Y"])
    L.new(upright.outputs[0], place.inputs["Vector"])
    place.inputs["Location"].default_value, place.inputs["Scale"].default_value = (0.5, 0.5, 0), (0.5, 0.5, 1)
    image = N.new("ShaderNodeTexImage")
    image.extension = "MIRROR"
    L.new(place.outputs[0], image.inputs["Vector"])
    sky = N.new("ShaderNodeValToRGB")                       # a studio: dark floor, a bright line, a cool ceiling
    for at, colour in ((0.0, (0.02, 0.02, 0.03, 1)), (0.46, (0.05, 0.05, 0.07, 1)), (0.53, (0.75, 0.80, 0.95, 1)), (1.0, (0.10, 0.14, 0.24, 1))):
        step = sky.color_ramp.elements.new(at) if 0 < at < 1 else sky.color_ramp.elements[int(at)]
        step.color = colour
    height = N.new("ShaderNodeMapRange")
    height.inputs["From Min"].default_value = -1
    L.new(flat.outputs["Z"], height.inputs["Value"])
    L.new(height.outputs[0], sky.inputs["Fac"])
    both = N.new("ShaderNodeMix")
    both.data_type, both.blend_type = "RGBA", "ADD"
    both.inputs["Factor"].default_value = 1
    L.new(sky.outputs["Color"], both.inputs["A"])
    L.new(image.outputs["Color"], both.inputs["B"])
    L.new(both.outputs["Result"], shader.inputs["Emission Color"])
    return mat, (mat, image, shader.inputs["Emission Strength"], 0.30)


class Letters:
    """The letters in the scene `sc`, moved with motion blur; without a scene only their outlines, for the fluid."""

    def __init__(self, sc=None):
        self.sc, self.shapes, self.outlines, self.widths, self.on = sc, {}, {}, {}, {}
        self.material, self.film = None, None               # film: for the glows of the stage, where the material needs it
        if not story.SOLID:
            return
        self.font = bpy.data.fonts.load(FONT)
        self.size = 1.0
        self.size = 1.0 / self.measure("H")[1]
        if sc:
            self.material, self.film = {"glass": glass, "chrome": chrome}[story.LETTERS]()

    def mesh(self, text, solid):
        curve = bpy.data.curves.new("letter", "FONT")
        curve.body, curve.font, curve.size, curve.resolution_u = text, self.font, self.size, 10
        if solid:
            curve.extrude, curve.bevel_depth, curve.bevel_resolution, curve.offset = DEEP - ROUND, ROUND, 6, -ROUND * 0.8
        o = bpy.data.objects.new("letter", curve)
        me = bpy.data.meshes.new_from_object(o)
        bpy.data.objects.remove(o)
        bpy.data.curves.remove(curve)
        return me

    def points(self, me):
        points = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", points)
        return points.reshape(-1, 3)

    def measure(self, text):
        return np.ptp(self.points(self.mesh(text, False)), axis=0)

    def advance(self, c):
        if c not in self.widths:
            self.widths[c] = float(self.measure(f"H{c}H")[0] - self.measure("HH")[0])
        return self.widths[c]

    def meshes(self, t):
        """{key: (points, triangles, matrix)} for the fluid."""
        found = {}
        for key, (c, place) in story.letter_poses(t, self.advance).items():
            if c not in self.outlines:
                me = self.mesh(c, True)
                me.calc_loop_triangles()
                triangles = np.empty(len(me.loop_triangles) * 3, np.int32)
                me.loop_triangles.foreach_get("vertices", triangles)
                self.outlines[c] = self.points(me), triangles.reshape(-1, 3)
            found[key] = (*self.outlines[c], place)
        return found

    def shape(self, c):
        if c not in self.shapes:
            me = self.shapes[c] = self.mesh(c, True)
            me.materials.clear()
            me.materials.append(self.material)
            me.shade_smooth()
            me.set_sharp_from_angle(angle=SHARP)
        return self.shapes[c]

    def show(self, n, fps, shutter):
        for o in self.on.values():
            bpy.data.objects.remove(o)
        self.on = {}
        t = (n - 1) / fps
        now = story.letter_poses(t, self.advance)
        for d in (-shutter / 2, 0.0, shutter / 2):
            then = story.letter_poses(t + d / fps, self.advance)
            for key, (c, place) in now.items():
                o = self.on.get(key)
                if o is None:
                    o = self.on[key] = bpy.data.objects.new("letter", self.shape(c))
                    o.rotation_mode = "QUATERNION"
                    self.sc.collection.objects.link(o)
                move, turn, size = Matrix(then.get(key, (c, place))[1]).decompose()
                if d > -shutter / 2 and turn.dot(o.rotation_quaternion) < 0:
                    turn.negate()
                o.location, o.rotation_quaternion, o.scale = move, turn, size
                for channel in ("location", "rotation_quaternion", "scale"):
                    o.keyframe_insert(channel, frame=n + d)
