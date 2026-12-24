"""The low quality of the animation scripts: plain colours and the fastest shading, no printed-plastic material.

    import grip_quick_look
    grip_quick_look.apply(sc, material)        # once, after the scene is built; material: the render material or a copy

Only Cycles on the processor is used, because GitHub's machines have no graphics card. A 640x480 frame takes 2-3 s on 4 cores.
"""
import grip_render as R

RESOLUTION_PERCENTAGE = 40        # of 1600x1200
SAMPLES = 8


def apply(sc, material):
    """Swap the nodes of `material` for one plain colour per face (R.COLOURS, by the attribute "grip_color") and cut
    the scene's render settings down. Only in memory: don't save the file after it."""
    plain_colours(material)
    fast_settings(sc)


def fast_settings(sc):
    sc.render.resolution_percentage = RESOLUTION_PERCENTAGE
    cy = sc.cycles
    cy.samples, cy.adaptive_min_samples = SAMPLES, 4
    cy.max_bounces = 1
    cy.denoising_prefilter = "FAST"
    if not R.enable_gpu():
        cy.device, cy.denoiser = "CPU", "OPENIMAGEDENOISE"


def plain_colours(material):
    nt, count = material.node_tree, len(R.COLOURS)
    nt.nodes.clear()
    index = nt.nodes.new("ShaderNodeAttribute")
    index.attribute_type, index.attribute_name = "GEOMETRY", "grip_color"
    place = nt.nodes.new("ShaderNodeMath")          # the middle of the colour's step on the ramp
    place.operation = "MULTIPLY_ADD"
    place.inputs[1].default_value, place.inputs[2].default_value = 1 / count, 0.5 / count
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    steps = ramp.color_ramp.elements
    while len(steps) < count:
        steps.new(1.0)
    for i in range(count):
        steps[i].position = i / count
    for i, (_, rgb) in enumerate(R.COLOURS):
        steps[i].color = (*rgb, 1)
    shader, out = nt.nodes.new("ShaderNodeBsdfDiffuse"), nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(index.outputs["Fac"], place.inputs[0])
    nt.links.new(place.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], shader.inputs["Color"])
    nt.links.new(shader.outputs[0], out.inputs["Surface"])
