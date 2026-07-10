---
name: blender-modeling
description: Usa el MCP local de Blender para inspeccionar escenas, editar mallas, crear geometria y exportar resultados desde Codex.
---

# Blender Modeling

Usa esta skill cuando el usuario pida trabajar con archivos `.blend`, crear mallas, editar objetos 3D, aplicar modificadores, asignar materiales o exportar modelos.

## Flujo recomendado

1. Empieza con `blender_scene_info` o `blender_object_info` para entender el archivo antes de editarlo.
2. Usa herramientas dedicadas para primitives, transformaciones, modificadores, booleanas y `blender_mesh_edit`.
3. Guarda sobre `blendFile` o en `savePath` para no perder el estado entre invocaciones.
4. Si una tarea excede las herramientas de alto nivel, usa `blender_exec_python` con `RESULT` para devolver datos estructurados.

## Notas

- Prefiere rutas absolutas para archivos `.blend`, importaciones y exportaciones.
- `blender_mesh_edit` es stateless: define la seleccion dentro de la misma llamada cuando importe el contexto.
- `blender_exec_python` es el escape hatch para `bpy`, `bmesh`, materiales avanzados, geometry nodes o automatizaciones especificas.
