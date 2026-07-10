#!/usr/bin/env python3
import contextlib
import io
import json
import math
import os
import sys
import traceback

import bmesh
import bpy
from mathutils import Matrix, Vector


def normalize_path(raw_path):
    return os.path.abspath(os.path.expanduser(raw_path))


def ensure_parent_dir(file_path):
    parent = os.path.dirname(file_path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def degrees_to_radians(values):
    if values is None:
        return None
    return tuple(math.radians(float(value)) for value in values)


def vector_from(values, default=(0.0, 0.0, 0.0)):
    source = values if values is not None else default
    return Vector((float(source[0]), float(source[1]), float(source[2])))


def start_empty_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_scene():
    return bpy.context.scene


def deselect_all_objects():
    for obj in bpy.context.selected_objects:
        obj.select_set(False)


def set_active_object(obj):
    deselect_all_objects()
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def ensure_object_mode():
    active = bpy.context.view_layer.objects.active
    if active is not None and active.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def ensure_edit_mode(obj):
    set_active_object(obj)
    if obj.mode != "EDIT":
        bpy.ops.object.mode_set(mode="EDIT")


def get_object(name):
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise ValueError(f"No existe el objeto '{name}'.")
    return obj


def summarize_modifier(modifier):
    return {
        "name": modifier.name,
        "type": modifier.type,
        "showView": modifier.show_viewport,
        "showRender": modifier.show_render,
    }


def mesh_counts(obj):
    if obj.type != "MESH" or obj.data is None:
        return None
    mesh = obj.data
    return {
        "vertices": len(mesh.vertices),
        "edges": len(mesh.edges),
        "faces": len(mesh.polygons),
    }


def mesh_topology_summary(obj):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)

    triangle_faces = 0
    quad_faces = 0
    ngon_faces = 0
    loose_vertices = 0
    loose_edges = 0
    manifold_edges = 0
    boundary_edges = 0
    non_manifold_edges = 0
    sharp_edges = 0

    for face in bm.faces:
        vertex_count = len(face.verts)
        if vertex_count == 3:
            triangle_faces += 1
        elif vertex_count == 4:
            quad_faces += 1
        elif vertex_count > 4:
            ngon_faces += 1

    for vert in bm.verts:
        if not vert.link_edges:
            loose_vertices += 1

    for edge in bm.edges:
        if not edge.link_faces:
            loose_edges += 1
        if edge.is_boundary:
            boundary_edges += 1
        if edge.is_manifold:
            manifold_edges += 1
        else:
            non_manifold_edges += 1
        if not edge.smooth:
            sharp_edges += 1

    selected_vertices = sum(1 for vert in mesh.vertices if vert.select)
    selected_edges = sum(1 for edge in mesh.edges if edge.select)
    selected_faces = sum(1 for face in mesh.polygons if face.select)
    uv_layer_count = len(mesh.uv_layers)
    color_attribute_count = len(mesh.color_attributes)
    material_slot_count = len(obj.material_slots)
    vertex_group_count = len(obj.vertex_groups)
    has_custom_normals = bool(getattr(mesh, "has_custom_normals", False))

    bm.free()

    return {
        "vertices": len(mesh.vertices),
        "edges": len(mesh.edges),
        "faces": len(mesh.polygons),
        "selectedVertices": selected_vertices,
        "selectedEdges": selected_edges,
        "selectedFaces": selected_faces,
        "triangleFaces": triangle_faces,
        "quadFaces": quad_faces,
        "ngonFaces": ngon_faces,
        "looseVertices": loose_vertices,
        "looseEdges": loose_edges,
        "boundaryEdges": boundary_edges,
        "manifoldEdges": manifold_edges,
        "nonManifoldEdges": non_manifold_edges,
        "sharpEdges": sharp_edges,
        "uvLayerCount": uv_layer_count,
        "colorAttributeCount": color_attribute_count,
        "materialSlotCount": material_slot_count,
        "vertexGroupCount": vertex_group_count,
        "hasCustomNormals": has_custom_normals,
        "isClosedVolumeEstimate": boundary_edges == 0 and non_manifold_edges == 0 and loose_edges == 0 and loose_vertices == 0,
    }


def set_mesh_shading(mesh, shade_smooth=None):
    if shade_smooth is None:
        return
    for polygon in mesh.polygons:
        polygon.use_smooth = bool(shade_smooth)


def validate_index_range(index, upper_bound, label):
    if index < 0 or index >= upper_bound:
        raise ValueError(f"Indice fuera de rango en {label}: {index} (max {upper_bound - 1})")


def build_mesh_from_pydata(mesh, vertices, edges, faces, shade_smooth=None):
    mesh.clear_geometry()
    mesh.from_pydata(vertices, edges, faces)
    mesh.update(calc_edges=True)
    set_mesh_shading(mesh, shade_smooth)
    mesh.validate(verbose=False)


def mesh_geometry_dump(obj, max_vertices=None, max_edges=None, max_faces=None):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    mesh = obj.data
    vertices = [[float(coord) for coord in vert.co] for vert in mesh.vertices]
    edges = [[int(index) for index in edge.vertices] for edge in mesh.edges]
    faces = [[int(index) for index in poly.vertices] for poly in mesh.polygons]

    limited_vertices = vertices[:max_vertices] if max_vertices is not None else vertices
    limited_edges = edges[:max_edges] if max_edges is not None else edges
    limited_faces = faces[:max_faces] if max_faces is not None else faces

    return {
        "vertexCount": len(vertices),
        "edgeCount": len(edges),
        "faceCount": len(faces),
        "verticesTruncated": max_vertices is not None and len(vertices) > max_vertices,
        "edgesTruncated": max_edges is not None and len(edges) > max_edges,
        "facesTruncated": max_faces is not None and len(faces) > max_faces,
        "vertices": limited_vertices,
        "edges": limited_edges,
        "faces": limited_faces,
    }


def append_mesh_geometry(obj, vertices, edges, faces, index_space="local", shade_smooth=None):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    existing_vertex_count = len(bm.verts)

    created_verts = []
    for vertex in vertices:
        created_verts.append(bm.verts.new(tuple(float(value) for value in vertex)))
    bm.verts.ensure_lookup_table()

    def resolve_vertex(index, label):
        if index_space == "local":
            validate_index_range(index, len(created_verts), label)
            return created_verts[index]

        total_vertex_count = existing_vertex_count + len(created_verts)
        validate_index_range(index, total_vertex_count, label)
        if index < existing_vertex_count:
            return bm.verts[index]
        return created_verts[index - existing_vertex_count]

    for edge_index, edge in enumerate(edges):
        if len(edge) != 2:
            raise ValueError(f"Cada arista debe tener 2 indices. Error en edge[{edge_index}]")
        start_vert = resolve_vertex(int(edge[0]), f"edge[{edge_index}][0]")
        end_vert = resolve_vertex(int(edge[1]), f"edge[{edge_index}][1]")
        try:
            bm.edges.new((start_vert, end_vert))
        except ValueError:
            pass

    for face_index, face in enumerate(faces):
        face_verts = [resolve_vertex(int(index), f"face[{face_index}]") for index in face]
        try:
            bm.faces.new(face_verts)
        except ValueError:
            pass

    bm.normal_update()
    bm.to_mesh(mesh)
    mesh.update(calc_edges=True)
    set_mesh_shading(mesh, shade_smooth)
    mesh.validate(verbose=False)
    bm.free()


def list_operator_names(namespace):
    operator_namespace = getattr(bpy.ops, namespace, None)
    if operator_namespace is None:
        raise ValueError(f"No existe bpy.ops.{namespace}")
    return sorted(name for name in dir(operator_namespace) if not name.startswith("_"))


def describe_operator(namespace, operator_name):
    operator_namespace = getattr(bpy.ops, namespace, None)
    if operator_namespace is None or not hasattr(operator_namespace, operator_name):
        raise ValueError(f"No existe bpy.ops.{namespace}.{operator_name}")

    operator = getattr(operator_namespace, operator_name)
    properties = []
    for prop in operator.get_rna_type().properties:
        if prop.identifier == "rna_type":
            continue
        enum_items = None
        if prop.type == "ENUM":
            enum_items = [item.identifier for item in getattr(prop, "enum_items", [])]
        properties.append(
            {
                "identifier": prop.identifier,
                "type": prop.type,
                "required": bool(getattr(prop, "is_required", False)),
                "default": getattr(prop, "default", None),
                "description": getattr(prop, "description", None),
                "enumItems": enum_items,
                "isArray": bool(getattr(prop, "is_array", False)),
            }
        )
    return {
        "namespace": namespace,
        "name": operator_name,
        "properties": properties,
    }


def resolve_uv_layer(mesh, layer_name=None, create_if_missing=False):
    if layer_name:
        layer = mesh.uv_layers.get(layer_name)
        if layer is None and create_if_missing:
            layer = mesh.uv_layers.new(name=layer_name)
    else:
        layer = mesh.uv_layers.active
        if layer is None and create_if_missing:
            layer = mesh.uv_layers.new(name="UVMap")

    if layer is None:
        missing_name = layer_name or "activa"
        raise ValueError(f"No existe la capa UV '{missing_name}'.")

    for index, candidate in enumerate(mesh.uv_layers):
        if candidate.name == layer.name:
            mesh.uv_layers.active_index = index
            break
    return layer


def summarize_uv_info(obj):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    mesh = obj.data
    active_layer = mesh.uv_layers.active
    layers = []
    for index, layer in enumerate(mesh.uv_layers):
        layers.append(
            {
                "index": index,
                "name": layer.name,
                "loopCount": len(layer.data),
                "active": active_layer is not None and layer.name == active_layer.name,
                "activeRender": bool(getattr(layer, "active_render", False)),
                "activeClone": bool(getattr(layer, "active_clone", False)),
            }
        )
    return {
        "layerCount": len(mesh.uv_layers),
        "activeLayerName": active_layer.name if active_layer is not None else None,
        "layers": layers,
    }


def uv_coordinates_dump(obj, layer_name=None, max_loops=None):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    mesh = obj.data
    layer = resolve_uv_layer(mesh, layer_name=layer_name, create_if_missing=False)
    loop_payload = []
    total_loops = len(layer.data)
    loops_truncated = max_loops is not None and total_loops > max_loops

    emitted = 0
    for polygon in mesh.polygons:
        for loop_index in polygon.loop_indices:
            if max_loops is not None and emitted >= max_loops:
                break
            uv_data = layer.data[loop_index]
            mesh_loop = mesh.loops[loop_index]
            loop_payload.append(
                {
                    "loopIndex": loop_index,
                    "faceIndex": polygon.index,
                    "vertexIndex": mesh_loop.vertex_index,
                    "uv": [float(uv_data.uv.x), float(uv_data.uv.y)],
                    "pin": bool(getattr(uv_data, "pin_uv", False)),
                    "select": bool(getattr(uv_data, "select", False)),
                    "selectEdge": bool(getattr(uv_data, "select_edge", False)),
                }
            )
            emitted += 1
        if max_loops is not None and emitted >= max_loops:
            break

    return {
        "layerName": layer.name,
        "loopCount": total_loops,
        "loopsTruncated": loops_truncated,
        "loops": loop_payload,
    }


def selected_bmesh_verts(bm):
    selected = set()
    for vert in bm.verts:
        if vert.select:
            selected.add(vert)
    for edge in bm.edges:
        if edge.select:
            selected.update(edge.verts)
    for face in bm.faces:
        if face.select:
            selected.update(face.verts)
    return list(selected)


def compute_mesh_selection_pivot(obj, selected_verts, args):
    pivot_mode = args.get("pivotMode", "MEDIAN")
    if pivot_mode == "ORIGIN":
        return Vector((0.0, 0.0, 0.0))
    if pivot_mode == "CURSOR":
        return obj.matrix_world.inverted() @ bpy.context.scene.cursor.location
    if pivot_mode == "CUSTOM":
        return vector_from(args.get("customPivot"), (0.0, 0.0, 0.0))
    if not selected_verts:
        return Vector((0.0, 0.0, 0.0))
    center = Vector((0.0, 0.0, 0.0))
    for vert in selected_verts:
        center += vert.co
    return center / len(selected_verts)


def transform_selected_mesh_geometry(obj, args):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    bm = bmesh.from_edit_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    selected_verts = selected_bmesh_verts(bm)
    if not selected_verts:
        raise ValueError("No hay geometria seleccionada para transformar.")

    pivot = compute_mesh_selection_pivot(obj, selected_verts, args)
    mode = args["mode"]

    if mode == "translate":
        translation = vector_from(args.get("translation"), (0.0, 0.0, 0.0))
        for vert in selected_verts:
            vert.co = vert.co + translation
    elif mode == "rotate":
        axis = vector_from(args.get("axis"), (0.0, 0.0, 1.0))
        if axis.length == 0:
            raise ValueError("El eje de rotacion no puede ser cero.")
        rotation = Matrix.Rotation(
            math.radians(float(args.get("angleDegrees", 0.0))),
            3,
            axis.normalized(),
        )
        for vert in selected_verts:
            vert.co = pivot + rotation @ (vert.co - pivot)
    elif mode == "scale":
        factors = vector_from(args.get("scaleFactors"), (1.0, 1.0, 1.0))
        scale_matrix = Matrix(
            (
                (float(factors.x), 0.0, 0.0),
                (0.0, float(factors.y), 0.0),
                (0.0, 0.0, float(factors.z)),
            )
        )
        for vert in selected_verts:
            vert.co = pivot + scale_matrix @ (vert.co - pivot)
    else:
        raise ValueError(f"Modo de transformacion no soportado: {mode}")

    bm.normal_update()
    bmesh.update_edit_mesh(obj.data)


def execute_uv_operator_on_object(obj, operator_name, *, properties=None, selection=None, layer_name=None, ensure_layer=False):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    mesh = obj.data
    ensure_edit_mode(obj)
    apply_selection(obj, selection)
    resolve_uv_layer(mesh, layer_name=layer_name, create_if_missing=ensure_layer)

    if not hasattr(bpy.ops.uv, operator_name) or operator_name.startswith("_"):
        raise ValueError(f"No existe bpy.ops.uv.{operator_name}")

    operator = getattr(bpy.ops.uv, operator_name)
    return operator(**(properties or {}))


def ensure_mesh_object(obj):
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    return obj.data


def mesh_domain_size(mesh, domain):
    if domain == "POINT":
        return len(mesh.vertices)
    if domain == "EDGE":
        return len(mesh.edges)
    if domain == "FACE":
        return len(mesh.polygons)
    if domain == "CORNER":
        return len(mesh.loops)
    raise ValueError(f"Dominio de atributo no soportado para malla: {domain}")


def summarize_mesh_attributes(obj):
    mesh = ensure_mesh_object(obj)
    attributes = []
    active_color_name = None
    render_color_name = None
    if hasattr(mesh, "color_attributes") and mesh.color_attributes is not None:
        active_color = getattr(mesh.color_attributes, "active_color", None)
        render_color = getattr(mesh.color_attributes, "render_color_index", None)
        active_color_name = active_color.name if active_color is not None else None
        if render_color is not None and 0 <= render_color < len(mesh.color_attributes):
            render_color_name = mesh.color_attributes[render_color].name
    for attribute in mesh.attributes:
        attributes.append(
            {
                "name": attribute.name,
                "domain": attribute.domain,
                "dataType": attribute.data_type,
                "elementCount": len(attribute.data),
                "domainSize": mesh_domain_size(mesh, attribute.domain) if attribute.domain in {"POINT", "EDGE", "FACE", "CORNER"} else None,
                "isInternal": bool(getattr(attribute, "is_internal", False)),
                "isRequired": bool(getattr(attribute, "is_required", False)),
            }
        )
    return {
        "count": len(attributes),
        "activeColorName": active_color_name,
        "renderColorName": render_color_name,
        "attributes": attributes,
    }


def resolve_mesh_attribute(mesh, attribute_name, *, create_if_missing=False, data_type=None, domain=None):
    attribute = mesh.attributes.get(attribute_name)
    if attribute is None and create_if_missing:
        if not data_type or not domain:
            raise ValueError("Para crear un atributo faltan dataType o domain.")
        attribute = mesh.attributes.new(name=attribute_name, type=data_type, domain=domain)
    if attribute is None:
        raise ValueError(f"No existe el atributo '{attribute_name}'.")
    return attribute


def attribute_value_to_python(attribute, item):
    if hasattr(item, "vector"):
        return [jsonable(value) for value in item.vector]
    if hasattr(item, "color"):
        return [jsonable(value) for value in item.color]
    if hasattr(item, "value"):
        value = item.value
        if isinstance(value, Matrix):
            return [[float(entry) for entry in row] for row in value]
        if hasattr(value, "__iter__") and not isinstance(value, str):
            return [jsonable(entry) for entry in value]
        return jsonable(value)
    raise ValueError(f"No se como leer el atributo '{attribute.name}'.")


def assign_attribute_value(attribute, item, value):
    if hasattr(item, "vector"):
        item.vector = tuple(value)
        return
    if hasattr(item, "color"):
        item.color = tuple(value)
        return
    if not hasattr(item, "value"):
        raise ValueError(f"No se como escribir el atributo '{attribute.name}'.")

    current = item.value
    if isinstance(current, Matrix) or attribute.data_type == "FLOAT4X4":
        item.value = Matrix(value)
        return
    if hasattr(current, "__iter__") and not isinstance(current, str):
        item.value = value
        return
    item.value = value


def dump_attribute_values(obj, attribute_name, max_items=None):
    mesh = ensure_mesh_object(obj)
    attribute = resolve_mesh_attribute(mesh, attribute_name)
    total_items = len(attribute.data)
    values = []
    limit = max_items if max_items is not None else total_items
    for index in range(min(total_items, limit)):
        values.append(
            {
                "index": index,
                "value": attribute_value_to_python(attribute, attribute.data[index]),
            }
        )
    return {
        "name": attribute.name,
        "domain": attribute.domain,
        "dataType": attribute.data_type,
        "elementCount": total_items,
        "truncated": max_items is not None and total_items > max_items,
        "values": values,
    }


def summarize_vertex_groups(obj):
    mesh = ensure_mesh_object(obj)
    groups = []
    active = obj.vertex_groups.active
    for group in obj.vertex_groups:
        assigned_vertex_count = 0
        for vertex in mesh.vertices:
            if any(weight.group == group.index for weight in vertex.groups):
                assigned_vertex_count += 1
        groups.append(
            {
                "index": group.index,
                "name": group.name,
                "lockWeight": bool(getattr(group, "lock_weight", False)),
                "assignedVertexCount": assigned_vertex_count,
                "active": active is not None and active.index == group.index,
            }
        )
    return {
        "count": len(groups),
        "activeGroupName": active.name if active is not None else None,
        "groups": groups,
    }


def resolve_vertex_group(obj, group_name=None):
    group = obj.vertex_groups.active if group_name is None else obj.vertex_groups.get(group_name)
    if group is None:
        missing = group_name or "activo"
        raise ValueError(f"No existe el vertex group '{missing}'.")
    return group


def dump_vertex_group_weights(obj, group_name, max_vertices=None):
    mesh = ensure_mesh_object(obj)
    group = resolve_vertex_group(obj, group_name)
    weights = []
    for vertex in mesh.vertices:
        for membership in vertex.groups:
            if membership.group == group.index:
                weights.append(
                    {
                        "vertexIndex": vertex.index,
                        "weight": float(membership.weight),
                    }
                )
                break
    limited = weights[:max_vertices] if max_vertices is not None else weights
    return {
        "groupName": group.name,
        "assignedVertexCount": len(weights),
        "truncated": max_vertices is not None and len(weights) > max_vertices,
        "weights": limited,
    }


def normalize_all_vertex_groups(obj, lock_active=True):
    mesh = ensure_mesh_object(obj)
    active_group = obj.vertex_groups.active
    active_index = active_group.index if active_group is not None else None
    for vertex in mesh.vertices:
        memberships = list(vertex.groups)
        if not memberships:
            continue
        locked_weight = 0.0
        unlocked = []
        for membership in memberships:
            if lock_active and active_index is not None and membership.group == active_index:
                locked_weight += float(membership.weight)
            else:
                unlocked.append(membership)
        available = max(0.0, 1.0 - locked_weight)
        total_unlocked = sum(float(item.weight) for item in unlocked)
        if total_unlocked <= 0:
            continue
        scale = available / total_unlocked
        for membership in unlocked:
            group = obj.vertex_groups[membership.group]
            group.add([vertex.index], float(membership.weight) * scale, "REPLACE")


def summarize_shape_keys(obj):
    mesh = ensure_mesh_object(obj)
    key_data = mesh.shape_keys
    if key_data is None:
        return {
            "count": 0,
            "activeKeyName": None,
            "keys": [],
        }
    active_key = obj.active_shape_key
    keys = []
    for index, key_block in enumerate(key_data.key_blocks):
        keys.append(
            {
                "index": index,
                "name": key_block.name,
                "value": float(key_block.value),
                "mute": bool(key_block.mute),
                "lockShape": bool(key_block.lock_shape),
                "sliderMin": float(key_block.slider_min),
                "sliderMax": float(key_block.slider_max),
                "interpolation": key_block.interpolation,
                "vertexGroup": key_block.vertex_group or None,
                "relativeKey": key_block.relative_key.name if key_block.relative_key is not None else None,
                "vertexCount": len(key_block.data),
                "active": active_key is not None and key_block.name == active_key.name,
            }
        )
    return {
        "count": len(keys),
        "activeKeyName": active_key.name if active_key is not None else None,
        "keys": keys,
    }


def resolve_shape_key(obj, key_name=None):
    mesh = ensure_mesh_object(obj)
    if mesh.shape_keys is None:
        raise ValueError(f"El objeto '{obj.name}' no tiene shape keys.")
    if key_name is None:
        key_block = obj.active_shape_key
    else:
        key_block = mesh.shape_keys.key_blocks.get(key_name)
    if key_block is None:
        missing = key_name or "activa"
        raise ValueError(f"No existe la shape key '{missing}'.")
    return key_block


def dump_shape_key_coordinates(obj, key_name, max_vertices=None):
    key_block = resolve_shape_key(obj, key_name)
    total_vertices = len(key_block.data)
    values = []
    limit = max_vertices if max_vertices is not None else total_vertices
    for index in range(min(total_vertices, limit)):
        point = key_block.data[index]
        values.append(
            {
                "vertexIndex": index,
                "co": [float(coord) for coord in point.co],
            }
        )
    return {
        "keyName": key_block.name,
        "vertexCount": total_vertices,
        "truncated": max_vertices is not None and total_vertices > max_vertices,
        "coordinates": values,
    }


def summarize_object(obj):
    materials = []
    if obj.data and hasattr(obj.data, "materials"):
        materials = [slot.name for slot in obj.data.materials if slot is not None]

    dimensions = [round(float(value), 6) for value in obj.dimensions]
    bbox = None
    try:
        bbox = [
            [round(float(coord), 6) for coord in (obj.matrix_world @ Vector(corner))]
            for corner in obj.bound_box
        ]
    except Exception:
        bbox = None

    return {
        "name": obj.name,
        "type": obj.type,
        "location": [round(float(value), 6) for value in obj.location],
        "rotationDegrees": [round(math.degrees(float(value)), 6) for value in obj.rotation_euler],
        "scale": [round(float(value), 6) for value in obj.scale],
        "dimensions": dimensions,
        "parent": obj.parent.name if obj.parent else None,
        "materials": materials,
        "modifiers": [summarize_modifier(modifier) for modifier in obj.modifiers],
        "meshStats": mesh_counts(obj),
        "boundBoxWorld": bbox,
    }


def scene_summary():
    scene = get_scene()
    objects = list(scene.objects)
    return {
        "name": scene.name,
        "filepath": bpy.data.filepath or None,
        "objectCount": len(objects),
        "objects": [summarize_object(obj) for obj in objects],
    }


def maybe_save(args, *, mutated):
    if not mutated:
        return None
    target_path = args.get("savePath") or args.get("blendFile")
    if not target_path:
        return None
    normalized = normalize_path(target_path)
    ensure_parent_dir(normalized)
    bpy.ops.wm.save_as_mainfile(filepath=normalized)
    return normalized


def detect_format(file_path, requested_format):
    if requested_format and requested_format != "auto":
        return requested_format.lower()

    extension = os.path.splitext(file_path)[1].lower()
    mapping = {
        ".obj": "obj",
        ".stl": "stl",
        ".fbx": "fbx",
        ".glb": "glb",
        ".gltf": "gltf",
        ".ply": "ply",
        ".abc": "abc",
        ".usd": "usd",
        ".usda": "usd",
        ".usdc": "usd",
        ".usdz": "usd",
    }
    detected = mapping.get(extension)
    if not detected:
        raise ValueError(f"No pude inferir el formato para '{file_path}'.")
    return detected


def import_file_by_format(file_path, import_format):
    if import_format == "obj":
        bpy.ops.wm.obj_import(filepath=file_path)
    elif import_format == "stl":
        bpy.ops.wm.stl_import(filepath=file_path)
    elif import_format == "fbx":
        bpy.ops.import_scene.fbx(filepath=file_path)
    elif import_format in {"glb", "gltf"}:
        bpy.ops.import_scene.gltf(filepath=file_path)
    elif import_format == "ply":
        bpy.ops.wm.ply_import(filepath=file_path)
    elif import_format == "abc":
        bpy.ops.wm.alembic_import(filepath=file_path)
    elif import_format == "usd":
        bpy.ops.wm.usd_import(filepath=file_path)
    else:
        raise ValueError(f"Formato de importacion no soportado: {import_format}")


def export_file_by_format(file_path, export_format, *, use_selection, apply_modifiers):
    if export_format == "obj":
        bpy.ops.wm.obj_export(filepath=file_path, export_selected_objects=use_selection, apply_modifiers=apply_modifiers)
    elif export_format == "stl":
        bpy.ops.wm.stl_export(filepath=file_path, export_selected_objects=use_selection, apply_modifiers=apply_modifiers)
    elif export_format == "fbx":
        bpy.ops.export_scene.fbx(filepath=file_path, use_selection=use_selection, use_mesh_modifiers=apply_modifiers)
    elif export_format in {"glb", "gltf"}:
        export_format_value = "GLB" if export_format == "glb" else "GLTF_SEPARATE"
        bpy.ops.export_scene.gltf(
            filepath=file_path,
            export_format=export_format_value,
            use_selection=use_selection,
            export_apply=apply_modifiers,
        )
    elif export_format == "ply":
        bpy.ops.wm.ply_export(filepath=file_path, export_selected_objects=use_selection, apply_modifiers=apply_modifiers)
    elif export_format == "abc":
        bpy.ops.wm.alembic_export(filepath=file_path, selected=use_selection)
    elif export_format == "usd":
        bpy.ops.wm.usd_export(filepath=file_path, selected_objects_only=use_selection)
    else:
        raise ValueError(f"Formato de exportacion no soportado: {export_format}")


def set_selection_mode(selection_mode):
    bpy.ops.mesh.select_mode(type=selection_mode)


def apply_index_selection(obj, selection):
    if not selection:
        return

    strategy = selection.get("strategy")
    if strategy != "indices":
        return

    mode = selection.get("mode", "FACE")
    indices = selection.get("indices") or []
    bm = bmesh.from_edit_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for vert in bm.verts:
        vert.select = False
    for edge in bm.edges:
        edge.select = False
    for face in bm.faces:
        face.select = False

    if mode == "VERT":
        for index in indices:
            if index < len(bm.verts):
                bm.verts[index].select = True
    elif mode == "EDGE":
        for index in indices:
            if index < len(bm.edges):
                bm.edges[index].select = True
    else:
        for index in indices:
            if index < len(bm.faces):
                bm.faces[index].select = True

    bmesh.update_edit_mesh(obj.data)


def apply_selection(obj, selection):
    if not selection:
        return

    selection_mode = selection.get("mode")
    if selection_mode:
        set_selection_mode(selection_mode)

    strategy = selection.get("strategy")
    if strategy == "all":
        bpy.ops.mesh.select_all(action="SELECT")
    elif strategy == "none":
        bpy.ops.mesh.select_all(action="DESELECT")
    elif strategy == "indices":
        apply_index_selection(obj, selection)
    elif strategy == "loose":
        bpy.ops.mesh.select_loose(extend=bool(selection.get("extend", False)))
    elif strategy == "non_manifold":
        bpy.ops.mesh.select_non_manifold(
            extend=bool(selection.get("extend", True)),
            use_wire=bool(selection.get("useWire", True)),
            use_boundary=bool(selection.get("useBoundary", True)),
            use_multi_face=bool(selection.get("useMultiFace", True)),
            use_non_contiguous=bool(selection.get("useNonContiguous", True)),
            use_verts=bool(selection.get("useVerts", True)),
        )
    elif strategy == "interior_faces":
        bpy.ops.mesh.select_interior_faces()
    elif strategy == "sharp_edges":
        bpy.ops.mesh.edges_select_sharp(
            sharpness=math.radians(float(selection.get("sharpnessDegrees", 30.0)))
        )
    elif strategy == "linked":
        bpy.ops.mesh.select_linked(delimit=set(selection.get("delimit") or []))
    elif strategy == "more":
        bpy.ops.mesh.select_more(use_face_step=bool(selection.get("useFaceStep", True)))
    elif strategy == "less":
        bpy.ops.mesh.select_less(use_face_step=bool(selection.get("useFaceStep", True)))


def execute_mesh_operation(operation):
    op_type = operation.get("type")
    if op_type == "select_all":
        bpy.ops.mesh.select_all(action="SELECT")
    elif op_type == "invert_selection":
        bpy.ops.mesh.select_all(action="INVERT")
    elif op_type == "extrude_region":
        bpy.ops.mesh.extrude_region_shrink_fatten(
            TRANSFORM_OT_shrink_fatten={"value": float(operation.get("amount", 0.1))}
        )
    elif op_type == "extrude_individual":
        bpy.ops.mesh.extrude_faces_move(
            MESH_OT_extrude_faces_indiv={},
            TRANSFORM_OT_shrink_fatten={"value": float(operation.get("amount", 0.1))},
        )
    elif op_type == "inset":
        bpy.ops.mesh.inset(
            thickness=float(operation.get("thickness", 0.05)),
            depth=float(operation.get("depth", 0.0)),
        )
    elif op_type == "bevel":
        bpy.ops.mesh.bevel(
            offset=float(operation.get("offset", 0.05)),
            segments=int(operation.get("segments", 1)),
        )
    elif op_type == "subdivide":
        bpy.ops.mesh.subdivide(number_cuts=int(operation.get("cuts", 1)))
    elif op_type == "merge_by_distance":
        bpy.ops.mesh.remove_doubles(threshold=float(operation.get("distance", 0.0001)))
    elif op_type == "delete":
        delete_context = operation.get("context", "FACE")
        if delete_context == "VERTS":
            delete_context = "VERT"
        elif delete_context == "EDGES":
            delete_context = "EDGE"
        elif delete_context == "FACES":
            delete_context = "FACE"
        bpy.ops.mesh.delete(type=delete_context)
    elif op_type == "triangulate":
        bpy.ops.mesh.quads_convert_to_tris()
    elif op_type == "quads_convert":
        bpy.ops.mesh.tris_convert_to_quads()
    elif op_type == "recalculate_normals":
        bpy.ops.mesh.normals_make_consistent(inside=False)
    elif op_type == "flip_normals":
        bpy.ops.mesh.flip_normals()
    elif op_type == "shade_smooth":
        bpy.ops.mesh.faces_shade_smooth()
    elif op_type == "separate":
        bpy.ops.mesh.separate(type=operation.get("separateType", "SELECTED"))
    elif op_type == "poke":
        bpy.ops.mesh.poke(offset=float(operation.get("offset", 0.0)))
    elif op_type == "smooth_vertices":
        bpy.ops.mesh.vertices_smooth(repeat=int(operation.get("repeat", 1)))
    elif op_type == "unsubdivide":
        bpy.ops.mesh.unsubdivide(iterations=int(operation.get("iterations", 2)))
    elif op_type == "fill":
        bpy.ops.mesh.fill(use_beauty=bool(operation.get("useBeauty", True)))
    elif op_type == "beautify_fill":
        bpy.ops.mesh.beautify_fill(
            angle_limit=math.radians(float(operation.get("angleLimitDegrees", 180.0)))
        )
    elif op_type == "fill_holes":
        bpy.ops.mesh.fill_holes(sides=int(operation.get("sides", 8)))
    elif op_type == "bridge_edge_loops":
        bpy.ops.mesh.bridge_edge_loops(
            type=operation.get("bridgeType", "SINGLE"),
            use_merge=bool(operation.get("useMerge", False)),
            merge_factor=float(operation.get("mergeFactor", 0.5)),
            twist_offset=int(operation.get("twistOffset", 0)),
            number_cuts=int(operation.get("numberCuts", 0)),
            interpolation=operation.get("interpolation", "PATH"),
            smoothness=float(operation.get("smoothness", 1.0)),
            profile_shape_factor=float(operation.get("profileShapeFactor", 0.0)),
            profile_shape=operation.get("profileShape", "SMOOTH"),
        )
    elif op_type == "wireframe":
        bpy.ops.mesh.wireframe(
            use_boundary=bool(operation.get("useBoundary", True)),
            use_even_offset=bool(operation.get("useEvenOffset", True)),
            use_relative_offset=bool(operation.get("useRelativeOffset", False)),
            use_replace=bool(operation.get("useReplace", True)),
            thickness=float(operation.get("thickness", 0.01)),
            offset=float(operation.get("offset", 0.0)),
            use_crease=bool(operation.get("useCrease", False)),
            crease_weight=float(operation.get("creaseWeight", 0.0)),
        )
    elif op_type == "symmetrize":
        bpy.ops.mesh.symmetrize(
            direction=operation.get("symmetryDirection", "NEGATIVE_X"),
            threshold=float(operation.get("threshold", 0.0001)),
        )
    elif op_type == "duplicate_selected":
        bpy.ops.mesh.duplicate_move(
            MESH_OT_duplicate={"mode": 1},
            TRANSFORM_OT_translate={"value": tuple(operation.get("translation") or [0.0, 0.0, 0.0])},
        )
    elif op_type == "split_edges":
        bpy.ops.mesh.edge_split(type=operation.get("splitType", "EDGE"))
    elif op_type == "mark_sharp":
        bpy.ops.mesh.mark_sharp(
            clear=bool(operation.get("clear", False)),
            use_verts=bool(operation.get("useVerts", False)),
        )
    elif op_type == "merge":
        bpy.ops.mesh.merge(
            type=operation.get("mergeType", "CENTER"),
            uvs=bool(operation.get("useUvs", False)),
        )
    elif op_type == "dissolve_verts":
        bpy.ops.mesh.dissolve_verts(
            use_face_split=bool(operation.get("useFaceSplit", False)),
            use_boundary_tear=bool(operation.get("useBoundaryTear", False)),
        )
    elif op_type == "dissolve_edges":
        bpy.ops.mesh.dissolve_edges(
            use_verts=bool(operation.get("useVerts", True)),
            angle_threshold=math.radians(float(operation.get("angleLimitDegrees", 180.0))),
            use_face_split=bool(operation.get("useFaceSplit", False)),
        )
    elif op_type == "dissolve_faces":
        bpy.ops.mesh.dissolve_faces(use_verts=bool(operation.get("useVerts", False)))
    elif op_type == "dissolve_limited":
        bpy.ops.mesh.dissolve_limited(
            angle_limit=math.radians(float(operation.get("angleLimitDegrees", 5.0))),
            use_dissolve_boundaries=bool(operation.get("useDissolveBoundaries", False)),
            delimit=set(operation.get("delimit") or []),
        )
    elif op_type == "dissolve_degenerate":
        bpy.ops.mesh.dissolve_degenerate(
            threshold=float(operation.get("threshold", 0.0001))
        )
    elif op_type == "delete_loose":
        bpy.ops.mesh.delete_loose(
            use_verts=bool(operation.get("useVerts", True)),
            use_edges=bool(operation.get("useEdges", True)),
            use_faces=bool(operation.get("useFaces", False)),
        )
    elif op_type == "bisect":
        bpy.ops.mesh.bisect(
            plane_co=tuple(operation.get("planePoint") or [0.0, 0.0, 0.0]),
            plane_no=tuple(operation.get("planeNormal") or [0.0, 0.0, 1.0]),
            use_fill=bool(operation.get("useFill", False)),
            clear_inner=bool(operation.get("clearInner", False)),
            clear_outer=bool(operation.get("clearOuter", False)),
            threshold=float(operation.get("threshold", 0.0001)),
            flip=bool(operation.get("flip", False)),
        )
    elif op_type == "smooth_normals":
        bpy.ops.mesh.smooth_normals(factor=float(operation.get("factor", 0.5)))
    elif op_type == "set_normals_from_faces":
        bpy.ops.mesh.set_normals_from_faces(
            keep_sharp=bool(operation.get("keepSharp", False))
        )
    else:
        raise ValueError(f"Operacion de malla no soportada: {op_type}")


def set_object_transform(obj, args):
    transform_mode = args.get("transformMode", "set")
    location = args.get("location")
    rotation_degrees = args.get("rotationDegrees")
    scale = args.get("scale")

    if location is not None:
        location_vector = vector_from(location)
        if transform_mode == "offset":
            obj.location = obj.location + location_vector
        else:
            obj.location = location_vector

    if rotation_degrees is not None:
        rotation_radians = Vector(degrees_to_radians(rotation_degrees))
        if transform_mode == "offset":
            obj.rotation_euler = (
                obj.rotation_euler[0] + rotation_radians[0],
                obj.rotation_euler[1] + rotation_radians[1],
                obj.rotation_euler[2] + rotation_radians[2],
            )
        else:
            obj.rotation_euler = rotation_radians

    if scale is not None:
        scale_vector = vector_from(scale, (1.0, 1.0, 1.0))
        if transform_mode == "offset":
            obj.scale = (
                obj.scale[0] * scale_vector[0],
                obj.scale[1] * scale_vector[1],
                obj.scale[2] * scale_vector[2],
            )
        else:
            obj.scale = scale_vector


def apply_object_transform_flags(obj, apply_transforms):
    if not apply_transforms:
        return
    set_active_object(obj)
    ensure_object_mode()
    requested = set(apply_transforms)
    bpy.ops.object.transform_apply(
        location="location" in requested,
        rotation="rotation" in requested,
        scale="scale" in requested,
    )


def make_camera_look_at(camera_obj, target):
    direction = target - camera_obj.location
    camera_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def compute_world_bounds(objects):
    min_corner = Vector((float("inf"), float("inf"), float("inf")))
    max_corner = Vector((float("-inf"), float("-inf"), float("-inf")))
    found = False

    for obj in objects:
        if obj.type not in {"MESH", "CURVE", "SURFACE", "FONT"}:
            continue
        found = True
        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ Vector(corner)
            min_corner.x = min(min_corner.x, world_corner.x)
            min_corner.y = min(min_corner.y, world_corner.y)
            min_corner.z = min(min_corner.z, world_corner.z)
            max_corner.x = max(max_corner.x, world_corner.x)
            max_corner.y = max(max_corner.y, world_corner.y)
            max_corner.z = max(max_corner.z, world_corner.z)

    if not found:
        return None

    return min_corner, max_corner


def ensure_camera(camera_name=None, object_names=None):
    if camera_name:
        camera = get_object(camera_name)
        if camera.type != "CAMERA":
            raise ValueError(f"El objeto '{camera_name}' no es una camara.")
        return camera, False

    scene = get_scene()
    if scene.camera is not None:
        return scene.camera, False

    camera_data = bpy.data.cameras.new("CodexCamera")
    camera_obj = bpy.data.objects.new("CodexCamera", camera_data)
    scene.collection.objects.link(camera_obj)

    targets = [get_object(name) for name in (object_names or [])] if object_names else list(scene.objects)
    bounds = compute_world_bounds(targets)
    if bounds is None:
        center = Vector((0.0, 0.0, 0.0))
        distance = 8.0
    else:
        min_corner, max_corner = bounds
        center = (min_corner + max_corner) / 2.0
        size = max(max_corner.x - min_corner.x, max_corner.y - min_corner.y, max_corner.z - min_corner.z)
        distance = max(size * 2.2, 4.0)

    camera_obj.location = center + Vector((distance, -distance, max(distance * 0.7, 2.5)))
    make_camera_look_at(camera_obj, center)
    return camera_obj, True


def jsonable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Vector):
        return [float(item) for item in value]
    if isinstance(value, (list, tuple, set)):
        return [jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if hasattr(value, "__dict__"):
        return jsonable(value.__dict__)
    return str(value)


def handle_version(_args):
    return {
        "blenderVersion": bpy.app.version_string,
    }


def handle_scene_info(_args):
    return {
        "scene": scene_summary(),
    }


def handle_object_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
    }


def handle_mesh_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
    }


def handle_mesh_get_geometry(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "geometry": mesh_geometry_dump(
            obj,
            max_vertices=args.get("maxVertices"),
            max_edges=args.get("maxEdges"),
            max_faces=args.get("maxFaces"),
        ),
    }


def handle_open_file(_args):
    return {
        "filepath": bpy.data.filepath,
        "scene": scene_summary(),
    }


def handle_save_file(args):
    save_path = normalize_path(args["savePath"])
    ensure_parent_dir(save_path)
    bpy.ops.wm.save_as_mainfile(filepath=save_path)
    return {
        "savedFile": save_path,
        "scene": scene_summary(),
    }


def handle_convert_to_mesh(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    set_active_object(obj)
    bpy.ops.object.convert(target="MESH")
    converted = bpy.context.active_object
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(converted),
        "mesh": mesh_topology_summary(converted),
        "savedFile": saved_file,
    }


def handle_mesh_create_from_data(args):
    ensure_object_mode()
    mesh_name = args.get("meshName") or f"{args['objectName']}Mesh"
    mesh = bpy.data.meshes.new(mesh_name)
    build_mesh_from_pydata(
        mesh,
        args.get("vertices") or [],
        args.get("edges") or [],
        args.get("faces") or [],
        shade_smooth=args.get("shadeSmooth"),
    )
    obj = bpy.data.objects.new(args["objectName"], mesh)
    get_scene().collection.objects.link(obj)

    if args.get("location") is not None:
        obj.location = vector_from(args["location"])
    if args.get("rotationDegrees") is not None:
        obj.rotation_euler = degrees_to_radians(args["rotationDegrees"])
    if args.get("scale") is not None:
        obj.scale = vector_from(args["scale"], (1.0, 1.0, 1.0))

    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "savedFile": saved_file,
    }


def handle_mesh_replace_geometry(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    build_mesh_from_pydata(
        obj.data,
        args.get("vertices") or [],
        args.get("edges") or [],
        args.get("faces") or [],
        shade_smooth=args.get("shadeSmooth"),
    )
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "savedFile": saved_file,
    }


def handle_mesh_append_geometry(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    append_mesh_geometry(
        obj,
        args.get("vertices") or [],
        args.get("edges") or [],
        args.get("faces") or [],
        index_space=args.get("indexSpace", "local"),
        shade_smooth=args.get("shadeSmooth"),
    )
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "savedFile": saved_file,
    }


def handle_mesh_operator_catalog(args):
    requested_names = args.get("operatorNames")
    operator_names = requested_names or list_operator_names("mesh")
    operators = [describe_operator("mesh", name) for name in operator_names]
    return {
        "operatorCount": len(operators),
        "operators": operators,
    }


def handle_mesh_run_operator(args):
    obj = get_object(args["objectName"])
    if obj.type != "MESH":
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")

    operator_name = args["operatorName"]
    ensure_edit_mode(obj)
    apply_selection(obj, args.get("selection"))
    properties = args.get("properties") or {}
    if not hasattr(bpy.ops.mesh, operator_name) or operator_name.startswith("_"):
        raise ValueError(f"No existe bpy.ops.mesh.{operator_name}")
    operator = getattr(bpy.ops.mesh, operator_name)
    operator_result = operator(**properties)
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "operatorName": operator_name,
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "properties": properties,
        "savedFile": saved_file,
    }


def handle_mesh_transform_selected(args):
    obj = get_object(args["objectName"])
    if obj.type != "MESH":
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    ensure_edit_mode(obj)
    apply_selection(obj, args.get("selection"))
    transform_selected_mesh_geometry(obj, args)
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "transformMode": args["mode"],
        "savedFile": saved_file,
    }


def handle_uv_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
    }


def handle_uv_get_coordinates(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": uv_coordinates_dump(
            obj,
            layer_name=args.get("layerName"),
            max_loops=args.get("maxLoops"),
        ),
    }


def handle_uv_set_coordinates(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    layer = resolve_uv_layer(
        obj.data,
        layer_name=args.get("layerName"),
        create_if_missing=bool(args.get("createIfMissing", False)),
    )
    for update in args.get("updates") or []:
        loop_index = int(update["loopIndex"])
        validate_index_range(loop_index, len(layer.data), f"loopIndex={loop_index}")
        uv_data = layer.data[loop_index]
        uv_data.uv = (float(update["uv"][0]), float(update["uv"][1]))
        if "pin" in update:
            uv_data.pin_uv = bool(update["pin"])
        if "select" in update:
            uv_data.select = bool(update["select"])
        if "selectEdge" in update:
            uv_data.select_edge = bool(update["selectEdge"])
    obj.data.update()
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": uv_coordinates_dump(obj, layer_name=layer.name),
        "savedFile": saved_file,
    }


def handle_uv_add_layer(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    layer_name = args.get("layerName")
    layer = obj.data.uv_layers.new(name=layer_name) if layer_name else obj.data.uv_layers.new()
    if bool(args.get("setActive", True)):
        for index, candidate in enumerate(obj.data.uv_layers):
            if candidate.name == layer.name:
                obj.data.uv_layers.active_index = index
                break
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "uv": summarize_uv_info(obj),
        "savedFile": saved_file,
    }


def handle_uv_remove_layer(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    layer = resolve_uv_layer(obj.data, layer_name=args.get("layerName"), create_if_missing=False)
    obj.data.uv_layers.remove(layer)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "uv": summarize_uv_info(obj),
        "savedFile": saved_file,
    }


def handle_uv_set_active_layer(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    if obj.type != "MESH" or obj.data is None:
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    layer = resolve_uv_layer(obj.data, layer_name=args["layerName"], create_if_missing=False)
    if "setRender" in args:
        layer.active_render = bool(args["setRender"])
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "uv": summarize_uv_info(obj),
        "savedFile": saved_file,
    }


def handle_uv_operator_catalog(args):
    requested_names = args.get("operatorNames")
    operator_names = requested_names or list_operator_names("uv")
    operators = [describe_operator("uv", name) for name in operator_names]
    return {
        "operatorCount": len(operators),
        "operators": operators,
    }


def handle_uv_run_operator(args):
    obj = get_object(args["objectName"])
    operator_result = execute_uv_operator_on_object(
        obj,
        args["operatorName"],
        properties=args.get("properties") or {},
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", False)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorName": args["operatorName"],
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "properties": args.get("properties") or {},
        "savedFile": saved_file,
    }


def handle_uv_unwrap(args):
    obj = get_object(args["objectName"])
    operator_result = execute_uv_operator_on_object(
        obj,
        "unwrap",
        properties={
            "method": args.get("method", "CONFORMAL"),
            "fill_holes": bool(args.get("fillHoles", False)),
            "correct_aspect": bool(args.get("correctAspect", True)),
            "use_subsurf_data": bool(args.get("useSubsurfData", False)),
            "margin_method": args.get("marginMethod", "SCALED"),
            "margin": float(args.get("margin", 0.001)),
            "no_flip": bool(args.get("noFlip", False)),
            "iterations": int(args.get("iterations", 10)),
            "use_weights": bool(args.get("useWeights", False)),
            "weight_group": args.get("weightGroup", "uv_importance"),
            "weight_factor": float(args.get("weightFactor", 1.0)),
        },
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", True)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "savedFile": saved_file,
    }


def handle_uv_smart_project(args):
    obj = get_object(args["objectName"])
    operator_result = execute_uv_operator_on_object(
        obj,
        "smart_project",
        properties={
            "angle_limit": math.radians(float(args.get("angleLimitDegrees", 66.0))),
            "margin_method": args.get("marginMethod", "SCALED"),
            "rotate_method": args.get("rotateMethod", "AXIS_ALIGNED_Y"),
            "island_margin": float(args.get("islandMargin", 0.0)),
            "area_weight": float(args.get("areaWeight", 0.0)),
            "correct_aspect": bool(args.get("correctAspect", True)),
            "scale_to_bounds": bool(args.get("scaleToBounds", False)),
        },
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", True)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "savedFile": saved_file,
    }


def handle_uv_pack_islands(args):
    obj = get_object(args["objectName"])
    operator_result = execute_uv_operator_on_object(
        obj,
        "pack_islands",
        properties={
            "rotate": bool(args.get("rotate", True)),
            "rotate_method": args.get("rotateMethod", "ANY"),
            "scale": bool(args.get("scale", True)),
            "merge_overlap": bool(args.get("mergeOverlap", False)),
            "margin_method": args.get("marginMethod", "SCALED"),
            "margin": float(args.get("margin", 0.001)),
            "pin": bool(args.get("pin", False)),
            "pin_method": args.get("pinMethod", "LOCKED"),
            "shape_method": args.get("shapeMethod", "CONCAVE"),
        },
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", True)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "savedFile": saved_file,
    }


def handle_uv_average_islands_scale(args):
    obj = get_object(args["objectName"])
    operator_result = execute_uv_operator_on_object(
        obj,
        "average_islands_scale",
        properties={
            "scale_uv": bool(args.get("scaleUv", False)),
            "shear": bool(args.get("shear", False)),
        },
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", True)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "savedFile": saved_file,
    }


def handle_uv_minimize_stretch(args):
    obj = get_object(args["objectName"])
    operator_result = execute_uv_operator_on_object(
        obj,
        "minimize_stretch",
        properties={
            "fill_holes": bool(args.get("fillHoles", True)),
            "blend": float(args.get("blend", 0.0)),
            "iterations": int(args.get("iterations", 0)),
        },
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", True)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "savedFile": saved_file,
    }


def handle_uv_project(args):
    obj = get_object(args["objectName"])
    mode = args["mode"]
    operator_name = {
        "cube": "cube_project",
        "cylinder": "cylinder_project",
        "sphere": "sphere_project",
        "reset": "reset",
    }[mode]
    properties = {}
    if mode == "cube":
        properties = {
            "cube_size": float(args.get("cubeSize", 1.0)),
            "correct_aspect": bool(args.get("correctAspect", True)),
            "clip_to_bounds": bool(args.get("clipToBounds", False)),
            "scale_to_bounds": bool(args.get("scaleToBounds", False)),
        }
    elif mode == "cylinder":
        properties = {
            "direction": args.get("direction", "VIEW_ON_EQUATOR"),
            "align": args.get("align", "POLAR_ZX"),
            "pole": args.get("pole", "PINCH"),
            "seam": bool(args.get("seam", False)),
            "radius": float(args.get("radius", 1.0)),
            "correct_aspect": bool(args.get("correctAspect", True)),
            "clip_to_bounds": bool(args.get("clipToBounds", False)),
            "scale_to_bounds": bool(args.get("scaleToBounds", False)),
        }
    elif mode == "sphere":
        properties = {
            "direction": args.get("direction", "VIEW_ON_EQUATOR"),
            "align": args.get("align", "POLAR_ZX"),
            "pole": args.get("pole", "PINCH"),
            "seam": bool(args.get("seam", False)),
            "correct_aspect": bool(args.get("correctAspect", True)),
            "clip_to_bounds": bool(args.get("clipToBounds", False)),
            "scale_to_bounds": bool(args.get("scaleToBounds", False)),
        }
    operator_result = execute_uv_operator_on_object(
        obj,
        operator_name,
        properties=properties,
        selection=args.get("selection"),
        layer_name=args.get("layerName"),
        ensure_layer=bool(args.get("ensureLayer", True)),
    )
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "uv": summarize_uv_info(obj),
        "operatorName": operator_name,
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "savedFile": saved_file,
    }


def handle_mesh_attribute_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "attributes": summarize_mesh_attributes(obj),
    }


def handle_mesh_attribute_add(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    attribute = resolve_mesh_attribute(
        mesh,
        args["attributeName"],
        create_if_missing=True,
        data_type=args.get("dataType"),
        domain=args.get("domain"),
    )
    if attribute.name == args["attributeName"] and attribute.data_type != args.get("dataType", attribute.data_type):
        raise ValueError(f"Ya existe '{attribute.name}' con tipo {attribute.data_type}.")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "attributes": summarize_mesh_attributes(obj),
        "createdAttribute": {
            "name": attribute.name,
            "domain": attribute.domain,
            "dataType": attribute.data_type,
            "elementCount": len(attribute.data),
        },
        "savedFile": saved_file,
    }


def handle_mesh_attribute_remove(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    attribute = resolve_mesh_attribute(mesh, args["attributeName"])
    mesh.attributes.remove(attribute)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "attributes": summarize_mesh_attributes(obj),
        "savedFile": saved_file,
    }


def handle_mesh_attribute_get_values(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "attribute": dump_attribute_values(
            obj,
            args["attributeName"],
            max_items=args.get("maxItems"),
        ),
    }


def handle_mesh_attribute_set_values(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    attribute = resolve_mesh_attribute(
        mesh,
        args["attributeName"],
        create_if_missing=bool(args.get("createIfMissing", False)),
        data_type=args.get("dataType"),
        domain=args.get("domain"),
    )
    for update in args.get("updates") or []:
        index = int(update["index"])
        validate_index_range(index, len(attribute.data), f"attribute[{attribute.name}].index")
        assign_attribute_value(attribute, attribute.data[index], update["value"])
    mesh.update()
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "attribute": dump_attribute_values(
            obj,
            attribute.name,
            max_items=args.get("maxItems"),
        ),
        "savedFile": saved_file,
    }


def handle_vertex_group_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "vertexGroups": summarize_vertex_groups(obj),
    }


def handle_vertex_group_add(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    group = obj.vertex_groups.get(args["groupName"])
    if group is None:
        group = obj.vertex_groups.new(name=args["groupName"])
    if bool(args.get("setActive", True)):
        obj.vertex_groups.active_index = group.index
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "vertexGroups": summarize_vertex_groups(obj),
        "savedFile": saved_file,
    }


def handle_vertex_group_remove(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    group = resolve_vertex_group(obj, args["groupName"])
    obj.vertex_groups.remove(group)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "vertexGroups": summarize_vertex_groups(obj),
        "savedFile": saved_file,
    }


def handle_vertex_group_set_active(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    group = resolve_vertex_group(obj, args["groupName"])
    obj.vertex_groups.active_index = group.index
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "vertexGroups": summarize_vertex_groups(obj),
        "savedFile": saved_file,
    }


def handle_vertex_group_assign(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    group = resolve_vertex_group(obj, args["groupName"])
    vertex_indices = [int(index) for index in args.get("vertexIndices") or []]
    for vertex_index in vertex_indices:
        validate_index_range(vertex_index, len(mesh.vertices), f"vertexIndices[{vertex_index}]")
    group.add(vertex_indices, float(args.get("weight", 1.0)), args.get("mode", "REPLACE"))
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "vertexGroups": summarize_vertex_groups(obj),
        "weights": dump_vertex_group_weights(obj, group.name, max_vertices=args.get("maxVertices")),
        "savedFile": saved_file,
    }


def handle_vertex_group_remove_vertices(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    group = resolve_vertex_group(obj, args["groupName"])
    vertex_indices = [int(index) for index in args.get("vertexIndices") or []]
    for vertex_index in vertex_indices:
        validate_index_range(vertex_index, len(mesh.vertices), f"vertexIndices[{vertex_index}]")
    group.remove(vertex_indices)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "vertexGroups": summarize_vertex_groups(obj),
        "weights": dump_vertex_group_weights(obj, group.name, max_vertices=args.get("maxVertices")),
        "savedFile": saved_file,
    }


def handle_vertex_group_get_weights(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "weights": dump_vertex_group_weights(
            obj,
            args["groupName"],
            max_vertices=args.get("maxVertices"),
        ),
    }


def handle_vertex_group_normalize_all(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    normalize_all_vertex_groups(obj, lock_active=bool(args.get("lockActive", True)))
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "vertexGroups": summarize_vertex_groups(obj),
        "savedFile": saved_file,
    }


def handle_shape_key_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "shapeKeys": summarize_shape_keys(obj),
    }


def handle_shape_key_add(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    key_block = obj.shape_key_add(
        name=args.get("keyName", "Key"),
        from_mix=bool(args.get("fromMix", False)),
    )
    if args.get("relativeTo") is not None and obj.data.shape_keys is not None:
        relative_key = obj.data.shape_keys.key_blocks.get(args["relativeTo"])
        if relative_key is None:
            raise ValueError(f"No existe la shape key relativa '{args['relativeTo']}'.")
        key_block.relative_key = relative_key
    if args.get("vertexGroup") is not None:
        key_block.vertex_group = args["vertexGroup"]
    if args.get("sliderMin") is not None:
        key_block.slider_min = float(args["sliderMin"])
    if args.get("sliderMax") is not None:
        key_block.slider_max = float(args["sliderMax"])
    if args.get("interpolation") is not None:
        key_block.interpolation = args["interpolation"]
    if args.get("mute") is not None:
        key_block.mute = bool(args["mute"])
    if args.get("value") is not None:
        key_block.value = float(args["value"])
    if bool(args.get("setActive", True)):
        obj.active_shape_key_index = len(obj.data.shape_keys.key_blocks) - 1
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "shapeKeys": summarize_shape_keys(obj),
        "savedFile": saved_file,
    }


def handle_shape_key_remove(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    key_block = resolve_shape_key(obj, args.get("keyName"))
    obj.shape_key_remove(key_block)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "shapeKeys": summarize_shape_keys(obj),
        "savedFile": saved_file,
    }


def handle_shape_key_set_value(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    key_block = resolve_shape_key(obj, args["keyName"])
    key_block.value = float(args["value"])
    if args.get("mute") is not None:
        key_block.mute = bool(args["mute"])
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "shapeKeys": summarize_shape_keys(obj),
        "savedFile": saved_file,
    }


def handle_shape_key_get_coordinates(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "shapeKeys": summarize_shape_keys(obj),
        "coordinates": dump_shape_key_coordinates(
            obj,
            args["keyName"],
            max_vertices=args.get("maxVertices"),
        ),
    }


def handle_shape_key_set_coordinates(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    key_block = resolve_shape_key(obj, args["keyName"])
    total_vertices = len(key_block.data)
    for update in args.get("updates") or []:
        vertex_index = int(update["vertexIndex"])
        validate_index_range(vertex_index, total_vertices, f"shapeKey[{key_block.name}].vertexIndex")
        key_block.data[vertex_index].co = tuple(float(value) for value in update["co"])
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "shapeKeys": summarize_shape_keys(obj),
        "coordinates": dump_shape_key_coordinates(
            obj,
            key_block.name,
            max_vertices=args.get("maxVertices"),
        ),
        "savedFile": saved_file,
    }


def handle_material_slot_info(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "materialSlots": summarize_material_slots(obj),
        "faceMaterials": dump_face_materials(obj, max_faces=args.get("maxFaces")),
    }


def handle_material_slot_add(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    material_name = args["materialName"]
    existing_index = None
    if not bool(args.get("allowDuplicate", False)):
        for index, slot in enumerate(obj.material_slots):
            if slot.material is not None and slot.material.name == material_name:
                existing_index = index
                break
    if existing_index is None:
        material = ensure_material(material_name)
        apply_basic_material_settings(
            material,
            base_color=args.get("baseColor"),
            metallic=args.get("metallic"),
            roughness=args.get("roughness"),
            alpha=args.get("alpha"),
        )
        obj.data.materials.append(material)
        slot_index = len(obj.material_slots) - 1
    else:
        slot_index = existing_index
    if bool(args.get("setActive", True)):
        obj.active_material_index = slot_index
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "materialSlots": summarize_material_slots(obj),
        "savedFile": saved_file,
    }


def handle_material_slot_remove(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    slot_index = resolve_material_slot_index(
        obj,
        slot_index=args.get("slotIndex"),
        material_name=args.get("materialName"),
        create_if_missing=False,
    )
    obj.data.materials.pop(index=slot_index)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "materialSlots": summarize_material_slots(obj),
        "savedFile": saved_file,
    }


def handle_mesh_face_material_assign(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    slot_index = resolve_material_slot_index(
        obj,
        slot_index=args.get("slotIndex"),
        material_name=args.get("materialName"),
        create_if_missing=bool(args.get("createIfMissing", False)),
    )
    face_indices = resolve_face_indices(
        mesh,
        face_indices=args.get("faceIndices"),
        use_selection=bool(args.get("useSelection", False)),
        apply_to_all=bool(args.get("applyToAll", False)),
    )
    for face_index in face_indices:
        mesh.polygons[face_index].material_index = slot_index
    mesh.update()
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "materialSlots": summarize_material_slots(obj),
        "faceMaterials": dump_face_materials(obj, max_faces=args.get("maxFaces")),
        "savedFile": saved_file,
    }


def handle_mesh_face_shading(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    face_indices = resolve_face_indices(
        mesh,
        face_indices=args.get("faceIndices"),
        use_selection=bool(args.get("useSelection", False)),
        apply_to_all=bool(args.get("applyToAll", False)),
    )
    for face_index in face_indices:
        mesh.polygons[face_index].use_smooth = bool(args["useSmooth"])
    mesh.update()
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "faceMaterials": dump_face_materials(obj, max_faces=args.get("maxFaces")),
        "savedFile": saved_file,
    }


def handle_mesh_edge_flags_get(args):
    obj = get_object(args["objectName"])
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "edgeFlags": dump_edge_flags(obj, max_edges=args.get("maxEdges")),
    }


def handle_mesh_edge_flags_set(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    mesh = ensure_mesh_object(obj)
    edge_indices = resolve_edge_indices(
        mesh,
        edge_indices=args.get("edgeIndices"),
        use_selection=bool(args.get("useSelection", False)),
        apply_to_all=bool(args.get("applyToAll", False)),
    )
    for edge_index in edge_indices:
        edge = mesh.edges[edge_index]
        if "useSeam" in args:
            edge.use_seam = bool(args["useSeam"])
        if "useSharp" in args:
            edge.use_edge_sharp = bool(args["useSharp"])
        if "select" in args:
            edge.select = bool(args["select"])
        if "hide" in args:
            edge.hide = bool(args["hide"])
    mesh.update()
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "edgeFlags": dump_edge_flags(obj, max_edges=args.get("maxEdges")),
        "savedFile": saved_file,
    }


def handle_object_operator_catalog(args):
    requested_names = args.get("operatorNames")
    operator_names = requested_names or list_operator_names("object")
    operators = [describe_operator("object", name) for name in operator_names]
    return {
        "operatorCount": len(operators),
        "operators": operators,
    }


def handle_object_run_operator(args):
    obj = get_object(args["objectName"])
    operator_result = execute_object_operator_on_mesh_object(
        obj,
        args["operatorName"],
        properties=args.get("properties") or {},
        object_mode=args.get("objectMode", "OBJECT"),
        selection=args.get("selection"),
    )
    ensure_object_mode()
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj) if obj.type == "MESH" else None,
        "materialSlots": summarize_material_slots(obj) if obj.type == "MESH" else None,
        "operatorName": args["operatorName"],
        "operatorResult": list(operator_result) if isinstance(operator_result, set) else operator_result,
        "properties": args.get("properties") or {},
        "savedFile": saved_file,
    }


def handle_import_file(args):
    scene = get_scene()
    before_names = {obj.name for obj in scene.objects}
    file_path = normalize_path(args["inputPath"])
    import_format = detect_format(file_path, args.get("format"))
    import_file_by_format(file_path, import_format)
    after_names = [obj.name for obj in scene.objects if obj.name not in before_names]
    saved_file = maybe_save(args, mutated=True)
    return {
        "importedPath": file_path,
        "importFormat": import_format,
        "importedObjects": after_names,
        "savedFile": saved_file,
        "scene": scene_summary(),
    }


def handle_export_file(args):
    ensure_object_mode()
    scene = get_scene()
    output_path = normalize_path(args["outputPath"])
    ensure_parent_dir(output_path)
    export_format = detect_format(output_path, args.get("format"))
    object_names = args.get("objectNames") or []
    use_selection = bool(args.get("useSelection", False) or object_names)
    apply_modifiers = bool(args.get("applyModifiers", True))

    if object_names:
        deselect_all_objects()
        for name in object_names:
            get_object(name).select_set(True)
        bpy.context.view_layer.objects.active = get_object(object_names[0])

    export_file_by_format(
        output_path,
        export_format,
        use_selection=use_selection,
        apply_modifiers=apply_modifiers,
    )
    return {
        "outputPath": output_path,
        "exportFormat": export_format,
        "usedSelection": use_selection,
        "objectNames": object_names if object_names else [obj.name for obj in scene.objects],
    }


def handle_add_primitive(args):
    ensure_object_mode()
    primitive = args.get("primitive", "cube")
    size = float(args.get("size", 2.0))
    location = args.get("location") or [0.0, 0.0, 0.0]
    rotation_degrees = args.get("rotationDegrees") or [0.0, 0.0, 0.0]
    segments = int(args.get("segments", 32))
    ring_count = int(args.get("ringCount", 16))
    subdivisions = int(args.get("subdivisions", 2))

    if primitive == "cube":
        bpy.ops.mesh.primitive_cube_add(size=size, location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "plane":
        bpy.ops.mesh.primitive_plane_add(size=size, location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "uv_sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=size / 2.0,
            segments=segments,
            ring_count=ring_count,
            location=location,
            rotation=degrees_to_radians(rotation_degrees),
        )
    elif primitive == "ico_sphere":
        bpy.ops.mesh.primitive_ico_sphere_add(
            radius=size / 2.0,
            subdivisions=subdivisions,
            location=location,
            rotation=degrees_to_radians(rotation_degrees),
        )
    elif primitive == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(radius=size / 2.0, depth=size, vertices=segments, location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "cone":
        bpy.ops.mesh.primitive_cone_add(radius1=size / 2.0, depth=size, vertices=segments, location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "torus":
        bpy.ops.mesh.primitive_torus_add(major_radius=size / 2.0, minor_radius=size / 6.0, major_segments=segments, location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "circle":
        bpy.ops.mesh.primitive_circle_add(radius=size / 2.0, vertices=segments, location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "grid":
        bpy.ops.mesh.primitive_grid_add(size=size, x_subdivisions=max(2, segments), y_subdivisions=max(2, segments), location=location, rotation=degrees_to_radians(rotation_degrees))
    elif primitive == "monkey":
        bpy.ops.mesh.primitive_monkey_add(size=size, location=location, rotation=degrees_to_radians(rotation_degrees))
    else:
        raise ValueError(f"Primitiva no soportada: {primitive}")

    obj = bpy.context.active_object
    if args.get("objectName"):
        obj.name = args["objectName"]

    if args.get("scale"):
        obj.scale = vector_from(args["scale"], (1.0, 1.0, 1.0))

    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "savedFile": saved_file,
    }


def handle_create_text(args):
    ensure_object_mode()
    bpy.ops.object.text_add(
        location=args.get("location") or [0.0, 0.0, 0.0],
        rotation=degrees_to_radians(args.get("rotationDegrees") or [0.0, 0.0, 0.0]),
    )
    obj = bpy.context.active_object
    obj.data.body = args["text"]
    obj.data.size = float(args.get("size", 1.0))
    obj.data.extrude = float(args.get("extrude", 0.0))
    obj.data.bevel_depth = float(args.get("bevelDepth", 0.0))
    if args.get("objectName"):
        obj.name = args["objectName"]
    if args.get("convertToMesh"):
        set_active_object(obj)
        bpy.ops.object.convert(target="MESH")
        obj = bpy.context.active_object
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "savedFile": saved_file,
    }


def handle_duplicate_objects(args):
    duplicates = []
    offset = vector_from(args.get("offset"), (0.0, 0.0, 0.0))
    linked = bool(args.get("linked", False))
    for name in args["objectNames"]:
        source = get_object(name)
        duplicate = source.copy()
        if source.data is not None and not linked:
            duplicate.data = source.data.copy()
        if source.animation_data and source.animation_data.action:
            duplicate.animation_data_create()
            duplicate.animation_data.action = source.animation_data.action
        target_collections = list(source.users_collection) or [get_scene().collection]
        for collection in target_collections:
            collection.objects.link(duplicate)
        duplicate.location = source.location + offset
        duplicates.append(duplicate.name)
    saved_file = maybe_save(args, mutated=True)
    return {
        "duplicatedObjects": duplicates,
        "savedFile": saved_file,
        "scene": scene_summary(),
    }


def handle_delete_objects(args):
    ensure_object_mode()
    deleted = []
    for name in args["objectNames"]:
        obj = get_object(name)
        deleted.append(obj.name)
        bpy.data.objects.remove(obj, do_unlink=True)
    saved_file = maybe_save(args, mutated=True)
    return {
        "deletedObjects": deleted,
        "savedFile": saved_file,
        "scene": scene_summary(),
    }


def handle_transform_object(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    set_object_transform(obj, args)
    apply_object_transform_flags(obj, args.get("applyTransforms"))
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "savedFile": saved_file,
    }


def handle_set_origin(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    set_active_object(obj)
    bpy.ops.object.origin_set(type=args["mode"], center="MEDIAN")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "savedFile": saved_file,
    }


def handle_parent_objects(args):
    ensure_object_mode()
    parent = get_object(args["parentName"])
    keep_transform = bool(args.get("keepTransform", True))
    child_names = []
    for child_name in args["childNames"]:
        child = get_object(child_name)
        if keep_transform:
            world_matrix = child.matrix_world.copy()
            child.parent = parent
            child.matrix_parent_inverse = parent.matrix_world.inverted()
            child.matrix_world = world_matrix
        else:
            child.parent = parent
        child_names.append(child.name)
    saved_file = maybe_save(args, mutated=True)
    return {
        "parentName": parent.name,
        "childNames": child_names,
        "savedFile": saved_file,
    }


def handle_join_objects(args):
    ensure_object_mode()
    object_names = args["objectNames"]
    active_name = args.get("activeObjectName") or object_names[0]
    active = get_object(active_name)
    deselect_all_objects()
    for name in object_names:
        get_object(name).select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(joined),
        "joinedNames": object_names,
        "savedFile": saved_file,
    }


def apply_modifier_settings(modifier, settings):
    skipped = []
    if not settings:
        return skipped
    object_reference_fields = {"object", "mirror_object", "offset_object", "target"}
    for key, value in settings.items():
        try:
            if key in object_reference_fields and isinstance(value, str):
                value = get_object(value)
            setattr(modifier, key, value)
        except Exception as error:
            skipped.append({"field": key, "reason": str(error)})
    return skipped


def handle_add_modifier(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    modifier = obj.modifiers.new(
        name=args.get("modifierName") or args["modifierType"].title(),
        type=args["modifierType"],
    )
    skipped_settings = apply_modifier_settings(modifier, args.get("settings"))
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "modifier": summarize_modifier(modifier),
        "skippedSettings": skipped_settings,
        "savedFile": saved_file,
    }


def handle_apply_modifiers(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    set_active_object(obj)
    requested = args.get("modifierNames")
    applied = []
    for modifier in list(obj.modifiers):
        if requested and modifier.name not in requested:
            continue
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        applied.append(modifier.name)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "appliedModifiers": applied,
        "savedFile": saved_file,
    }


def handle_boolean_operation(args):
    ensure_object_mode()
    target = get_object(args["targetName"])
    operand = get_object(args["operandName"])
    modifier = target.modifiers.new(
        name=args.get("modifierName") or f"Boolean_{args['operation']}",
        type="BOOLEAN",
    )
    modifier.object = operand
    modifier.operation = args["operation"]
    modifier.solver = args.get("solver", "EXACT")
    if bool(args.get("applyModifier", True)):
        set_active_object(target)
        bpy.ops.object.modifier_apply(modifier=modifier.name)
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(target),
        "operation": args["operation"],
        "operandName": operand.name,
        "savedFile": saved_file,
    }


def ensure_material(material_name):
    material = bpy.data.materials.get(material_name)
    if material is None:
        material = bpy.data.materials.new(name=material_name)
    material.use_nodes = True
    return material


def apply_basic_material_settings(material, *, base_color=None, metallic=None, roughness=None, alpha=None):
    material.use_nodes = True
    node_tree = material.node_tree
    principled = node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        if base_color is not None:
            principled.inputs["Base Color"].default_value = base_color
        if metallic is not None:
            principled.inputs["Metallic"].default_value = float(metallic)
        if roughness is not None:
            principled.inputs["Roughness"].default_value = float(roughness)
        if alpha is not None:
            principled.inputs["Alpha"].default_value = float(alpha)
    if alpha is not None and float(alpha) < 1.0:
        material.blend_method = "BLEND"


def summarize_material_slots(obj):
    slots = []
    active_slot = obj.material_slots[obj.active_material_index] if obj.material_slots and obj.active_material_index < len(obj.material_slots) else None
    for index, slot in enumerate(obj.material_slots):
        material = slot.material
        assigned_face_count = 0
        if obj.type == "MESH" and obj.data is not None:
            assigned_face_count = sum(1 for poly in obj.data.polygons if poly.material_index == index)
        slots.append(
            {
                "slotIndex": index,
                "slotName": slot.name,
                "link": slot.link,
                "materialName": material.name if material is not None else None,
                "assignedFaceCount": assigned_face_count,
                "active": active_slot is not None and slot.name == active_slot.name,
            }
        )
    return {
        "count": len(slots),
        "activeSlotIndex": obj.active_material_index if obj.material_slots else None,
        "slots": slots,
    }


def resolve_material_slot_index(obj, *, slot_index=None, material_name=None, create_if_missing=False):
    if slot_index is not None:
        slot_index = int(slot_index)
        if slot_index < 0 or slot_index >= len(obj.material_slots):
            raise ValueError(f"Material slot fuera de rango: {slot_index}")
        return slot_index

    if material_name is not None:
        for index, slot in enumerate(obj.material_slots):
            if slot.material is not None and slot.material.name == material_name:
                return index
        if create_if_missing:
            material = ensure_material(material_name)
            obj.data.materials.append(material)
            return len(obj.material_slots) - 1
        raise ValueError(f"No existe un material slot para '{material_name}'.")

    raise ValueError("Debes indicar slotIndex o materialName.")


def resolve_face_indices(mesh, *, face_indices=None, use_selection=False, apply_to_all=False):
    if face_indices is not None:
        resolved = sorted(set(int(index) for index in face_indices))
        for face_index in resolved:
            validate_index_range(face_index, len(mesh.polygons), f"faceIndex={face_index}")
        return resolved
    if use_selection:
        resolved = [poly.index for poly in mesh.polygons if poly.select]
        if not resolved:
            raise ValueError("No hay caras seleccionadas.")
        return resolved
    if apply_to_all:
        return list(range(len(mesh.polygons)))
    raise ValueError("Debes indicar faceIndices, useSelection o applyToAll.")


def resolve_edge_indices(mesh, *, edge_indices=None, use_selection=False, apply_to_all=False):
    if edge_indices is not None:
        resolved = sorted(set(int(index) for index in edge_indices))
        for edge_index in resolved:
            validate_index_range(edge_index, len(mesh.edges), f"edgeIndex={edge_index}")
        return resolved
    if use_selection:
        resolved = [edge.index for edge in mesh.edges if edge.select]
        if not resolved:
            raise ValueError("No hay aristas seleccionadas.")
        return resolved
    if apply_to_all:
        return list(range(len(mesh.edges)))
    raise ValueError("Debes indicar edgeIndices, useSelection o applyToAll.")


def dump_edge_flags(obj, max_edges=None):
    mesh = ensure_mesh_object(obj)
    edge_payload = []
    total_edges = len(mesh.edges)
    limit = max_edges if max_edges is not None else total_edges
    for edge in mesh.edges[:limit]:
        edge_payload.append(
            {
                "edgeIndex": edge.index,
                "vertices": [int(index) for index in edge.vertices],
                "select": bool(edge.select),
                "hide": bool(edge.hide),
                "useSeam": bool(edge.use_seam),
                "useSharp": bool(edge.use_edge_sharp),
                "isLoose": bool(edge.is_loose),
            }
        )
    return {
        "edgeCount": total_edges,
        "truncated": max_edges is not None and total_edges > max_edges,
        "seamCount": sum(1 for edge in mesh.edges if edge.use_seam),
        "sharpCount": sum(1 for edge in mesh.edges if edge.use_edge_sharp),
        "edges": edge_payload,
    }


def dump_face_materials(obj, max_faces=None):
    mesh = ensure_mesh_object(obj)
    face_payload = []
    total_faces = len(mesh.polygons)
    limit = max_faces if max_faces is not None else total_faces
    for poly in mesh.polygons[:limit]:
        slot_index = poly.material_index
        material_name = None
        if 0 <= slot_index < len(obj.material_slots):
            slot = obj.material_slots[slot_index]
            material_name = slot.material.name if slot.material is not None else None
        face_payload.append(
            {
                "faceIndex": poly.index,
                "materialIndex": slot_index,
                "materialName": material_name,
                "useSmooth": bool(poly.use_smooth),
                "select": bool(poly.select),
            }
        )
    return {
        "faceCount": total_faces,
        "truncated": max_faces is not None and total_faces > max_faces,
        "faces": face_payload,
    }


def execute_object_operator_on_mesh_object(obj, operator_name, *, properties=None, object_mode="OBJECT", selection=None):
    if not hasattr(bpy.ops.object, operator_name) or operator_name.startswith("_"):
        raise ValueError(f"No existe bpy.ops.object.{operator_name}")
    set_active_object(obj)
    if object_mode == "EDIT":
        ensure_edit_mode(obj)
        if selection is not None:
            apply_selection(obj, selection)
    else:
        ensure_object_mode()
    operator = getattr(bpy.ops.object, operator_name)
    return operator(**(properties or {}))


def handle_assign_material(args):
    ensure_object_mode()
    obj = get_object(args["objectName"])
    material = ensure_material(args["materialName"])
    node_tree = material.node_tree
    principled = node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        if args.get("baseColor") is not None:
            principled.inputs["Base Color"].default_value = args["baseColor"]
        if args.get("metallic") is not None:
            principled.inputs["Metallic"].default_value = float(args["metallic"])
        if args.get("roughness") is not None:
            principled.inputs["Roughness"].default_value = float(args["roughness"])
        if args.get("alpha") is not None:
            principled.inputs["Alpha"].default_value = float(args["alpha"])

    alpha = args.get("alpha")
    if alpha is not None and float(alpha) < 1.0:
        material.blend_method = "BLEND"

    if obj.data is None or not hasattr(obj.data, "materials"):
        raise ValueError(f"El objeto '{obj.name}' no admite materiales.")

    if len(obj.data.materials) == 0:
        obj.data.materials.append(material)
    else:
        obj.data.materials[0] = material

    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "material": {
            "name": material.name,
            "blendMethod": material.blend_method,
        },
        "savedFile": saved_file,
    }


def handle_mesh_select(args):
    obj = get_object(args["objectName"])
    if obj.type != "MESH":
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    ensure_edit_mode(obj)
    apply_selection(obj, args.get("selection"))
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "mesh": mesh_topology_summary(obj),
        "selection": args.get("selection"),
        "savedFile": saved_file,
    }


def handle_mesh_edit(args):
    obj = get_object(args["objectName"])
    if obj.type != "MESH":
        raise ValueError(f"El objeto '{obj.name}' no es de tipo MESH.")
    ensure_edit_mode(obj)
    apply_selection(obj, args.get("selection"))
    for operation in args["operations"]:
        execute_mesh_operation(operation)
    bpy.ops.object.mode_set(mode="OBJECT")
    saved_file = maybe_save(args, mutated=True)
    return {
        "object": summarize_object(obj),
        "operations": args["operations"],
        "savedFile": saved_file,
    }


def handle_render_image(args):
    ensure_object_mode()
    scene = get_scene()
    output_path = normalize_path(args["outputPath"])
    ensure_parent_dir(output_path)

    requested_engine = args.get("engine", "BLENDER_WORKBENCH")
    if requested_engine in bpy.app.build_options:
        scene.render.engine = requested_engine
    else:
        try:
            scene.render.engine = requested_engine
        except Exception:
            scene.render.engine = "BLENDER_WORKBENCH"

    scene.render.resolution_x = int(args.get("resolutionX", 1600))
    scene.render.resolution_y = int(args.get("resolutionY", 1200))
    scene.render.film_transparent = bool(args.get("transparentBackground", False))
    if scene.render.engine == "CYCLES":
        scene.cycles.samples = int(args.get("samples", 64))
    elif scene.render.engine in {"BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"} and hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = int(args.get("samples", 64))

    camera, created_temporarily = ensure_camera(args.get("cameraName"), args.get("objectNames"))
    scene.camera = camera
    scene.render.filepath = output_path
    bpy.ops.render.render(write_still=True)

    if created_temporarily:
        pass

    return {
        "outputPath": output_path,
        "cameraName": camera.name,
        "engine": scene.render.engine,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
    }


def handle_exec_python(args):
    stdout_buffer = io.StringIO()
    namespace = {
        "bpy": bpy,
        "bmesh": bmesh,
        "math": math,
        "Vector": Vector,
        "scene": get_scene(),
        "RESULT": None,
    }
    with contextlib.redirect_stdout(stdout_buffer):
        exec(args["pythonCode"], namespace, namespace)
    saved_file = maybe_save(args, mutated=True)
    return {
        "result": jsonable(namespace.get("RESULT")),
        "stdout": stdout_buffer.getvalue(),
        "savedFile": saved_file,
        "scene": scene_summary(),
    }


HANDLERS = {
    "version": handle_version,
    "scene_info": handle_scene_info,
    "object_info": handle_object_info,
    "mesh_info": handle_mesh_info,
    "mesh_get_geometry": handle_mesh_get_geometry,
    "open_file": handle_open_file,
    "save_file": handle_save_file,
    "convert_to_mesh": handle_convert_to_mesh,
    "mesh_create_from_data": handle_mesh_create_from_data,
    "mesh_replace_geometry": handle_mesh_replace_geometry,
    "mesh_append_geometry": handle_mesh_append_geometry,
    "mesh_operator_catalog": handle_mesh_operator_catalog,
    "mesh_run_operator": handle_mesh_run_operator,
    "mesh_transform_selected": handle_mesh_transform_selected,
    "uv_info": handle_uv_info,
    "uv_get_coordinates": handle_uv_get_coordinates,
    "uv_set_coordinates": handle_uv_set_coordinates,
    "uv_add_layer": handle_uv_add_layer,
    "uv_remove_layer": handle_uv_remove_layer,
    "uv_set_active_layer": handle_uv_set_active_layer,
    "uv_operator_catalog": handle_uv_operator_catalog,
    "uv_run_operator": handle_uv_run_operator,
    "uv_unwrap": handle_uv_unwrap,
    "uv_smart_project": handle_uv_smart_project,
    "uv_pack_islands": handle_uv_pack_islands,
    "uv_average_islands_scale": handle_uv_average_islands_scale,
    "uv_minimize_stretch": handle_uv_minimize_stretch,
    "uv_project": handle_uv_project,
    "mesh_attribute_info": handle_mesh_attribute_info,
    "mesh_attribute_add": handle_mesh_attribute_add,
    "mesh_attribute_remove": handle_mesh_attribute_remove,
    "mesh_attribute_get_values": handle_mesh_attribute_get_values,
    "mesh_attribute_set_values": handle_mesh_attribute_set_values,
    "vertex_group_info": handle_vertex_group_info,
    "vertex_group_add": handle_vertex_group_add,
    "vertex_group_remove": handle_vertex_group_remove,
    "vertex_group_set_active": handle_vertex_group_set_active,
    "vertex_group_assign": handle_vertex_group_assign,
    "vertex_group_remove_vertices": handle_vertex_group_remove_vertices,
    "vertex_group_get_weights": handle_vertex_group_get_weights,
    "vertex_group_normalize_all": handle_vertex_group_normalize_all,
    "shape_key_info": handle_shape_key_info,
    "shape_key_add": handle_shape_key_add,
    "shape_key_remove": handle_shape_key_remove,
    "shape_key_set_value": handle_shape_key_set_value,
    "shape_key_get_coordinates": handle_shape_key_get_coordinates,
    "shape_key_set_coordinates": handle_shape_key_set_coordinates,
    "material_slot_info": handle_material_slot_info,
    "material_slot_add": handle_material_slot_add,
    "material_slot_remove": handle_material_slot_remove,
    "mesh_face_material_assign": handle_mesh_face_material_assign,
    "mesh_face_shading": handle_mesh_face_shading,
    "mesh_edge_flags_get": handle_mesh_edge_flags_get,
    "mesh_edge_flags_set": handle_mesh_edge_flags_set,
    "object_operator_catalog": handle_object_operator_catalog,
    "object_run_operator": handle_object_run_operator,
    "import_file": handle_import_file,
    "export_file": handle_export_file,
    "add_primitive": handle_add_primitive,
    "create_text": handle_create_text,
    "duplicate_objects": handle_duplicate_objects,
    "delete_objects": handle_delete_objects,
    "transform_object": handle_transform_object,
    "set_origin": handle_set_origin,
    "parent_objects": handle_parent_objects,
    "join_objects": handle_join_objects,
    "add_modifier": handle_add_modifier,
    "apply_modifiers": handle_apply_modifiers,
    "boolean_operation": handle_boolean_operation,
    "assign_material": handle_assign_material,
    "mesh_select": handle_mesh_select,
    "mesh_edit": handle_mesh_edit,
    "render_image": handle_render_image,
    "exec_python": handle_exec_python,
}


def main():
    if len(sys.argv) < 3:
        raise SystemExit("Uso: blender_bridge.py <request.json> <response.json>")

    request_path = sys.argv[-2]
    response_path = sys.argv[-1]

    try:
        with open(request_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)

        action = payload["action"]
        args = payload.get("args", {})

        if not args.get("blendFile"):
            start_empty_scene()

        handler = HANDLERS.get(action)
        if handler is None:
            raise ValueError(f"Accion no soportada: {action}")

        result = handler(args)
        response = {
            "ok": True,
            **result,
        }
    except Exception as error:
        response = {
            "ok": False,
            "error": str(error),
            "details": {
                "traceback": traceback.format_exc(),
            },
        }

    ensure_parent_dir(response_path)
    with open(response_path, "w", encoding="utf-8") as handle:
        json.dump(jsonable(response), handle, indent=2)


if __name__ == "__main__":
    main()
