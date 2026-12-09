# SPDX-License-Identifier: GPL-3.0-or-later
# offset_tree is adapted from EasyMold (https://github.com/M1STERS/EasyMold,
# GPL-3.0-or-later, copyright 2026 Eddy Moncada Garcia).

"""Building blocks for mold pieces. So far: the offset surface (the master
grown by a distance), which shells, skins and silicone estimates use."""

import math

import bpy

OFFSET_TREE = "Dots Bench Offset"


def can_offset():
    """Blender has the SDF grid nodes (5.1+) the offset needs."""
    return hasattr(bpy.types, "GeometryNodeMeshToSDFGrid") and \
        hasattr(bpy.types, "GeometryNodeGridToMesh")


def offset_tree(source, distance, voxel, adaptivity=0.0):
    """Geometry Nodes group: ``source`` -> SDF grid -> mesh ``distance``
    outside it (inside when negative)."""
    ng = bpy.data.node_groups.new(OFFSET_TREE, 'GeometryNodeTree')
    ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    nodes, links = ng.nodes, ng.links
    out = nodes.new('NodeGroupOutput')
    info = nodes.new('GeometryNodeObjectInfo')
    info.transform_space = 'RELATIVE'
    info.inputs["Object"].default_value = source
    to_sdf = nodes.new('GeometryNodeMeshToSDFGrid')
    to_sdf.inputs["Voxel Size"].default_value = voxel
    to_sdf.inputs["Band Width"].default_value = int(math.ceil(abs(distance) / voxel)) + 3
    to_mesh = nodes.new('GeometryNodeGridToMesh')
    to_mesh.inputs["Threshold"].default_value = distance
    to_mesh.inputs["Adaptivity"].default_value = adaptivity
    links.new(info.outputs["Geometry"], to_sdf.inputs["Mesh"])
    links.new(to_sdf.outputs["SDF Grid"], to_mesh.inputs["Grid"])
    links.new(to_mesh.outputs["Mesh"], out.inputs["Geometry"])
    return ng


def offset_mesh(context, source, distance, voxel=None, adaptivity=0.0, name="Offset"):
    """New mesh (world space) ``distance`` outside the closed object
    ``source``. ``voxel`` defaults to a resolution that keeps it quick."""
    if not can_offset():
        raise RuntimeError("Needs Blender 5.1 or newer")
    if voxel is None:
        size = max(source.dimensions) or 1.0
        voxel = max(size / 200.0, abs(distance) / 4.0, 1e-4)
    holder = bpy.data.objects.new("Dots Bench Offset", bpy.data.meshes.new(name))
    context.scene.collection.objects.link(holder)
    ng = offset_tree(source, distance, voxel, adaptivity)
    try:
        mod = holder.modifiers.new("Offset", 'NODES')
        mod.node_group = ng
        depsgraph = context.evaluated_depsgraph_get()
        depsgraph.update()
        me = bpy.data.meshes.new_from_object(holder.evaluated_get(depsgraph))
        me.name = name
    finally:
        old = holder.data
        bpy.data.objects.remove(holder)
        if old.users == 0:
            bpy.data.meshes.remove(old)
        bpy.data.node_groups.remove(ng)
    return me
