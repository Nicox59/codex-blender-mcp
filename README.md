# Codex Blender MCP

Plugin repo-local para usar Blender desde Codex mediante MCP.

## Que incluye

- Herramientas para abrir, guardar, inspeccionar y renderizar escenas de Blender.
- Creacion de primitivas, texto 3D, transformaciones, parentesco y combinacion de objetos.
- Edicion de mallas con seleccion, transformacion de componentes, topologia cruda, atributos, vertex groups, shape keys, material slots por cara, flags de aristas, extrude, inset, bevel, subdivide, unsubdivide, bisect, wireframe, dissolve, cleanup, normals, fill, separate, UVs y operadores genericos de Blender.
- Modificadores, booleanas, materiales, importacion y exportacion.
- Un escape hatch con `blender_exec_python` para cualquier operacion avanzada con `bpy`.

## Requisitos

- Blender instalado localmente.
- Node.js 22+.
- En Windows, el servidor intenta detectar Blender automaticamente en:
  - `BLENDER_PATH`
  - `blender` en `PATH`
  - `C:\Program Files\Blender Foundation\Blender *\blender.exe`

## Instalacion

1. Instala dependencias y genera el bundle:

```bash
npm install
npm run build
```

2. Agrega este marketplace repo-local a Codex:

```bash
codex plugin marketplace add "c:\Users\LabiPC2\OneDrive - Universidad San Sebastian\Documents\Mcp blender\.agents\plugins"
```

3. Instala o habilita el plugin `codex-blender-mcp` desde Codex.

## Instalacion natural para IA en Windows

Si una persona o una IA ya tiene este repositorio localmente, la forma mas simple de dejarlo instalable en Codex es:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-codex-blender-mcp.ps1
```

Ese script:

- ejecuta `npm install`
- ejecuta `npm run build`
- copia el plugin a `~/plugins/codex-blender-mcp`
- actualiza `~/.agents/plugins/marketplace.json`

Con eso, un agente puede resolver la instalacion usando una sola orden natural despues de ubicar el repo.

Si solo quieres refrescar la entrada del marketplace y el plugin ya esta construido:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-codex-blender-mcp.ps1 -SkipNpmInstall -SkipBuild
```

## Uso recomendado

- Usa rutas absolutas para `.blend`, importaciones y exportaciones.
- Las herramientas mutantes guardan automaticamente sobre `blendFile` si existe.
- Si pasas `savePath`, guardan ahi en vez de sobrescribir el archivo base.
- Para operaciones complejas no cubiertas por herramientas dedicadas, usa `blender_exec_python`.

## Herramientas principales

- `blender_ping`
- `blender_version`
- `blender_scene_info`
- `blender_object_info`
- `blender_open_file`
- `blender_save_file`
- `blender_import_file`
- `blender_export_file`
- `blender_add_primitive`
- `blender_create_text`
- `blender_duplicate_objects`
- `blender_delete_objects`
- `blender_transform_object`
- `blender_set_origin`
- `blender_parent_objects`
- `blender_join_objects`
- `blender_add_modifier`
- `blender_apply_modifiers`
- `blender_boolean_operation`
- `blender_assign_material`
- `blender_mesh_info`
- `blender_mesh_get_geometry`
- `blender_mesh_create_from_data`
- `blender_mesh_replace_geometry`
- `blender_mesh_append_geometry`
- `blender_mesh_operator_catalog`
- `blender_mesh_run_operator`
- `blender_mesh_transform_selected`
- `blender_mesh_attribute_info`
- `blender_mesh_attribute_add`
- `blender_mesh_attribute_remove`
- `blender_mesh_attribute_get_values`
- `blender_mesh_attribute_set_values`
- `blender_material_slot_info`
- `blender_material_slot_add`
- `blender_material_slot_remove`
- `blender_mesh_face_material_assign`
- `blender_mesh_face_shading`
- `blender_mesh_edge_flags_get`
- `blender_mesh_edge_flags_set`
- `blender_vertex_group_info`
- `blender_vertex_group_add`
- `blender_vertex_group_remove`
- `blender_vertex_group_set_active`
- `blender_vertex_group_assign`
- `blender_vertex_group_remove_vertices`
- `blender_vertex_group_get_weights`
- `blender_vertex_group_normalize_all`
- `blender_shape_key_info`
- `blender_shape_key_add`
- `blender_shape_key_remove`
- `blender_shape_key_set_value`
- `blender_shape_key_get_coordinates`
- `blender_shape_key_set_coordinates`
- `blender_convert_to_mesh`
- `blender_mesh_select`
- `blender_mesh_edit`
- `blender_mesh_extrude`
- `blender_mesh_inset`
- `blender_mesh_bevel`
- `blender_mesh_subdivide`
- `blender_mesh_unsubdivide`
- `blender_mesh_fill`
- `blender_mesh_bridge_edge_loops`
- `blender_mesh_bisect`
- `blender_mesh_wireframe`
- `blender_mesh_symmetrize`
- `blender_mesh_duplicate_selected`
- `blender_mesh_merge_selected`
- `blender_mesh_dissolve`
- `blender_mesh_cleanup`
- `blender_mesh_normals`
- `blender_mesh_separate`
- `blender_uv_info`
- `blender_uv_get_coordinates`
- `blender_uv_set_coordinates`
- `blender_uv_add_layer`
- `blender_uv_remove_layer`
- `blender_uv_set_active_layer`
- `blender_uv_operator_catalog`
- `blender_uv_run_operator`
- `blender_uv_unwrap`
- `blender_uv_smart_project`
- `blender_uv_pack_islands`
- `blender_uv_average_islands_scale`
- `blender_uv_minimize_stretch`
- `blender_uv_project`
- `blender_object_operator_catalog`
- `blender_object_run_operator`
- `blender_render_image`
- `blender_exec_python`

## Smoke test

```bash
npm run smoke
```

Eso verifica deteccion de Blender, version y una inspeccion basica de escena.
