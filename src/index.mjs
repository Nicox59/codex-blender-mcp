import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import { detectBlenderExecutable, runBridgeAction } from "./blender.js";

const serverVersion = "0.1.0";
const server = new McpServer({
  name: "codex-blender-mcp",
  version: serverVersion,
});

const vector3Schema = z.tuple([z.number(), z.number(), z.number()]);
const edgeIndexSchema = z.tuple([z.number().int().nonnegative(), z.number().int().nonnegative()]);
const faceIndexSchema = z.array(z.number().int().nonnegative()).min(3);
const vector2Schema = z.tuple([z.number(), z.number()]);
const color4Schema = z.tuple([z.number(), z.number(), z.number(), z.number()]);
const meshDelimitSchema = z.enum(["NORMAL", "MATERIAL", "SEAM", "SHARP", "UV"]);
const uvMarginMethodSchema = z.enum(["SCALED", "ADD", "FRACTION"]);
const meshAttributeDomainSchema = z.enum(["POINT", "EDGE", "FACE", "CORNER"]);
const meshAttributeDataTypeSchema = z.enum([
  "FLOAT",
  "INT",
  "BOOLEAN",
  "FLOAT_VECTOR",
  "FLOAT_COLOR",
  "QUATERNION",
  "FLOAT4X4",
  "STRING",
  "INT8",
  "INT16_2D",
  "INT32_2D",
  "FLOAT2",
  "BYTE_COLOR",
]);
const meshSelectionSchema = z
  .object({
    mode: z.enum(["VERT", "EDGE", "FACE"]).optional(),
    strategy: z
      .enum([
        "all",
        "none",
        "indices",
        "loose",
        "non_manifold",
        "interior_faces",
        "sharp_edges",
        "linked",
        "more",
        "less",
      ])
      .optional(),
    indices: z.array(z.number().int().nonnegative()).optional(),
    extend: z.boolean().optional(),
    sharpnessDegrees: z.number().nonnegative().optional(),
    useWire: z.boolean().optional(),
    useBoundary: z.boolean().optional(),
    useMultiFace: z.boolean().optional(),
    useNonContiguous: z.boolean().optional(),
    useVerts: z.boolean().optional(),
    delimit: z.array(meshDelimitSchema).optional(),
    useFaceStep: z.boolean().optional(),
  })
  .strict();
const meshOperationSchema = z
  .object({
    type: z.enum([
      "select_all",
      "invert_selection",
      "extrude_region",
      "extrude_individual",
      "inset",
      "bevel",
      "subdivide",
      "merge_by_distance",
      "delete",
      "triangulate",
      "quads_convert",
      "recalculate_normals",
      "flip_normals",
      "shade_smooth",
      "separate",
      "poke",
      "smooth_vertices",
      "unsubdivide",
      "fill",
      "beautify_fill",
      "fill_holes",
      "bridge_edge_loops",
      "wireframe",
      "symmetrize",
      "duplicate_selected",
      "split_edges",
      "mark_sharp",
      "merge",
      "dissolve_verts",
      "dissolve_edges",
      "dissolve_faces",
      "dissolve_limited",
      "dissolve_degenerate",
      "delete_loose",
      "bisect",
      "smooth_normals",
      "set_normals_from_faces",
    ]),
    amount: z.number().optional(),
    offset: z.number().optional(),
    thickness: z.number().optional(),
    depth: z.number().optional(),
    segments: z.number().int().positive().optional(),
    cuts: z.number().int().positive().optional(),
    distance: z.number().nonnegative().optional(),
    context: z
      .enum(["VERT", "VERTS", "EDGE", "EDGES", "FACE", "FACES", "EDGE_FACE", "ONLY_FACE"])
      .optional(),
    separateType: z.enum(["SELECTED", "MATERIAL", "LOOSE"]).optional(),
    repeat: z.number().int().positive().optional(),
    iterations: z.number().int().positive().optional(),
    useBeauty: z.boolean().optional(),
    angleLimitDegrees: z.number().nonnegative().optional(),
    sides: z.number().int().positive().optional(),
    bridgeType: z.enum(["SINGLE", "CLOSED", "PAIRS"]).optional(),
    useMerge: z.boolean().optional(),
    mergeFactor: z.number().optional(),
    twistOffset: z.number().int().optional(),
    numberCuts: z.number().int().nonnegative().optional(),
    interpolation: z.enum(["LINEAR", "PATH", "SURFACE"]).optional(),
    smoothness: z.number().optional(),
    profileShapeFactor: z.number().optional(),
    profileShape: z
      .enum(["SMOOTH", "SPHERE", "ROOT", "INVERSE_SQUARE", "SHARP", "LINEAR"])
      .optional(),
    translation: vector3Schema.optional(),
    splitType: z.enum(["EDGE", "VERT"]).optional(),
    clear: z.boolean().optional(),
    mergeType: z.enum(["CENTER", "CURSOR", "COLLAPSE", "FIRST", "LAST"]).optional(),
    useUvs: z.boolean().optional(),
    useFaceSplit: z.boolean().optional(),
    useBoundaryTear: z.boolean().optional(),
    useDissolveBoundaries: z.boolean().optional(),
    delimit: z.array(meshDelimitSchema).optional(),
    useEdges: z.boolean().optional(),
    useFaces: z.boolean().optional(),
    planePoint: vector3Schema.optional(),
    planeNormal: vector3Schema.optional(),
    useFill: z.boolean().optional(),
    clearInner: z.boolean().optional(),
    clearOuter: z.boolean().optional(),
    threshold: z.number().nonnegative().optional(),
    flip: z.boolean().optional(),
    factor: z.number().optional(),
    keepSharp: z.boolean().optional(),
    useEvenOffset: z.boolean().optional(),
    useRelativeOffset: z.boolean().optional(),
    useReplace: z.boolean().optional(),
    useCrease: z.boolean().optional(),
    creaseWeight: z.number().optional(),
    symmetryDirection: z
      .enum([
        "NEGATIVE_X",
        "POSITIVE_X",
        "NEGATIVE_Y",
        "POSITIVE_Y",
        "NEGATIVE_Z",
        "POSITIVE_Z",
      ])
      .optional(),
  })
  .passthrough();

function buildToolResult(text, structuredContent) {
  return {
    content: [
      {
        type: "text",
        text,
      },
    ],
    structuredContent,
  };
}

async function invokeBlender(action, args, textFactory, options = {}) {
  const result = await runBridgeAction(action, args, options);
  return buildToolResult(textFactory(result), result);
}

function meshToolInput(extra = {}) {
  return {
    blendFile: z.string().min(1).optional(),
    savePath: z.string().min(1).optional(),
    objectName: z.string().min(1),
    selection: meshSelectionSchema.optional(),
    ...extra,
  };
}

function buildMeshEditArgs(args, operations) {
  return {
    blendFile: args.blendFile,
    savePath: args.savePath,
    objectName: args.objectName,
    selection: args.selection,
    operations,
  };
}

function registerMeshOperationTool({
  name,
  title,
  description,
  extraInput = {},
  buildOperations,
  successText,
}) {
  server.registerTool(
    name,
    {
      title,
      description,
      inputSchema: meshToolInput(extraInput),
    },
    async (args) =>
      invokeBlender(
        "mesh_edit",
        buildMeshEditArgs(args, buildOperations(args)),
        (result) => successText?.(result, args) ?? `Operacion de malla completada en ${result.object.name}.`,
      ),
  );
}

server.registerTool(
  "blender_ping",
  {
    title: "Blender Ping",
    description: "Verifica que el MCP esta vivo y que Blender es detectable en esta maquina.",
    outputSchema: {
      ok: z.boolean(),
      server: z.string(),
      version: z.string(),
      blenderDetected: z.boolean(),
      blenderPath: z.string().nullable(),
      timestamp: z.string(),
    },
  },
  async () => {
    let blenderPath = null;
    let blenderDetected = false;
    try {
      blenderPath = await detectBlenderExecutable();
      blenderDetected = true;
    } catch {
      blenderDetected = false;
    }

    const structuredContent = {
      ok: true,
      server: "codex-blender-mcp",
      version: serverVersion,
      blenderDetected,
      blenderPath,
      timestamp: new Date().toISOString(),
    };

    return buildToolResult(
      blenderDetected
        ? `Servidor listo. Blender detectado en ${blenderPath}.`
        : "Servidor listo, pero Blender no fue detectado.",
      structuredContent,
    );
  },
);

server.registerTool(
  "blender_version",
  {
    title: "Blender Version",
    description: "Devuelve la version real de Blender encontrada por el servidor.",
  },
  async () =>
    invokeBlender(
      "version",
      {},
      (result) => `Blender ${result.blenderVersion} detectado en ${result.blenderExecutable}.`,
    ),
);

server.registerTool(
  "blender_scene_info",
  {
    title: "Blender Scene Info",
    description: "Abre opcionalmente un .blend y devuelve un resumen estructurado de la escena.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
    },
  },
  async ({ blendFile }) =>
    invokeBlender(
      "scene_info",
      { blendFile },
      (result) => `Escena inspeccionada: ${result.scene.name} con ${result.scene.objectCount} objetos.`,
    ),
);

server.registerTool(
  "blender_object_info",
  {
    title: "Blender Object Info",
    description: "Inspecciona un objeto especifico y devuelve transformaciones, materiales, modificadores y estadisticas.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, objectName }) =>
    invokeBlender(
      "object_info",
      { blendFile, objectName },
      (result) => `Objeto ${result.object.name} (${result.object.type}) inspeccionado.`,
    ),
);

server.registerTool(
  "blender_mesh_info",
  {
    title: "Blender Mesh Info",
    description: "Inspecciona la topologia de una malla y devuelve estadisticas de vertices, aristas, caras y manifold.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, objectName }) =>
    invokeBlender(
      "mesh_info",
      { blendFile, objectName },
      (result) => `Malla ${result.object.name} inspeccionada: ${result.mesh.vertices} verts, ${result.mesh.edges} edges, ${result.mesh.faces} faces.`,
    ),
);

server.registerTool(
  "blender_mesh_get_geometry",
  {
    title: "Blender Mesh Get Geometry",
    description: "Devuelve vertices, aristas y caras de una malla para inspeccion o reconstruccion externa.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      maxVertices: z.number().int().positive().optional(),
      maxEdges: z.number().int().positive().optional(),
      maxFaces: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, maxVertices, maxEdges, maxFaces }) =>
    invokeBlender(
      "mesh_get_geometry",
      { blendFile, objectName, maxVertices, maxEdges, maxFaces },
      (result) => `Geometria leida de ${result.object.name}: ${result.geometry.vertexCount} vertices, ${result.geometry.edgeCount} aristas, ${result.geometry.faceCount} caras.`,
    ),
);

server.registerTool(
  "blender_mesh_create_from_data",
  {
    title: "Blender Mesh Create From Data",
    description: "Crea un nuevo objeto de malla a partir de vertices, aristas y caras explicitas.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      meshName: z.string().min(1).optional(),
      vertices: z.array(vector3Schema),
      edges: z.array(edgeIndexSchema).optional(),
      faces: z.array(faceIndexSchema).optional(),
      location: vector3Schema.optional(),
      rotationDegrees: vector3Schema.optional(),
      scale: vector3Schema.optional(),
      shadeSmooth: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_create_from_data",
      args,
      (result) => `Malla creada desde datos: ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_replace_geometry",
  {
    title: "Blender Mesh Replace Geometry",
    description: "Reemplaza toda la geometria de un objeto de malla conservando el objeto y sus referencias.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      vertices: z.array(vector3Schema),
      edges: z.array(edgeIndexSchema).optional(),
      faces: z.array(faceIndexSchema).optional(),
      shadeSmooth: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_replace_geometry",
      args,
      (result) => `Geometria reemplazada en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_append_geometry",
  {
    title: "Blender Mesh Append Geometry",
    description: "Agrega vertices, aristas y caras a una malla existente en espacio de indices local o global.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      vertices: z.array(vector3Schema),
      edges: z.array(edgeIndexSchema).optional(),
      faces: z.array(faceIndexSchema).optional(),
      indexSpace: z.enum(["local", "global"]).optional(),
      shadeSmooth: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_append_geometry",
      args,
      (result) => `Geometria agregada a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_operator_catalog",
  {
    title: "Blender Mesh Operator Catalog",
    description: "Lista operadores disponibles bajo bpy.ops.mesh y sus propiedades para cubrir herramientas no envueltas aun.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      operatorNames: z.array(z.string().min(1)).optional(),
    },
  },
  async ({ blendFile, operatorNames }) =>
    invokeBlender(
      "mesh_operator_catalog",
      { blendFile, operatorNames },
      (result) => `Catalogo de operadores de malla: ${result.operatorCount} operador(es).`,
    ),
);

server.registerTool(
  "blender_mesh_run_operator",
  {
    title: "Blender Mesh Run Operator",
    description: "Ejecuta directamente un bpy.ops.mesh.<operador> con propiedades arbitrarias sobre una malla en edit mode.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      operatorName: z.string().min(1),
      properties: z.record(z.string(), z.any()).optional(),
    },
  },
  async ({ blendFile, savePath, objectName, selection, operatorName, properties }) =>
    invokeBlender(
      "mesh_run_operator",
      { blendFile, savePath, objectName, selection, operatorName, properties },
      (result) => `Operador bpy.ops.mesh.${result.operatorName} ejecutado sobre ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_transform_selected",
  {
    title: "Blender Mesh Transform Selected",
    description: "Transforma la geometria seleccionada en edit mode con translate, rotate o scale.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      mode: z.enum(["translate", "rotate", "scale"]),
      translation: vector3Schema.optional(),
      axis: vector3Schema.optional(),
      angleDegrees: z.number().optional(),
      scaleFactors: vector3Schema.optional(),
      pivotMode: z.enum(["MEDIAN", "ORIGIN", "CURSOR", "CUSTOM"]).optional(),
      customPivot: vector3Schema.optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_transform_selected",
      args,
      (result) => `Transformacion de seleccion aplicada a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_info",
  {
    title: "Blender UV Info",
    description: "Devuelve informacion de capas UV y de la capa activa de una malla.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, objectName }) =>
    invokeBlender(
      "uv_info",
      { blendFile, objectName },
      (result) => `UV info leida de ${result.object.name}: ${result.uv.layerCount} capa(s).`,
    ),
);

server.registerTool(
  "blender_uv_get_coordinates",
  {
    title: "Blender UV Get Coordinates",
    description: "Lee coordenadas UV por loop de la capa activa o una capa UV especifica.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      layerName: z.string().min(1).optional(),
      maxLoops: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, layerName, maxLoops }) =>
    invokeBlender(
      "uv_get_coordinates",
      { blendFile, objectName, layerName, maxLoops },
      (result) => `UVs leidas de ${result.object.name}: ${result.uv.loopCount} loops.`,
    ),
);

server.registerTool(
  "blender_uv_set_coordinates",
  {
    title: "Blender UV Set Coordinates",
    description: "Escribe coordenadas UV por loop sobre una capa UV.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      layerName: z.string().min(1).optional(),
      createIfMissing: z.boolean().optional(),
      updates: z
        .array(
          z.object({
            loopIndex: z.number().int().nonnegative(),
            uv: vector2Schema,
            pin: z.boolean().optional(),
            select: z.boolean().optional(),
            selectEdge: z.boolean().optional(),
          }),
        )
        .min(1),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_set_coordinates",
      args,
      (result) => `UVs actualizadas en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_add_layer",
  {
    title: "Blender UV Add Layer",
    description: "Crea una nueva capa UV para una malla.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      layerName: z.string().min(1).optional(),
      setActive: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_add_layer",
      args,
      (result) => `Capa UV creada en ${result.object.name}: ${result.uv.activeLayerName}.`,
    ),
);

server.registerTool(
  "blender_uv_remove_layer",
  {
    title: "Blender UV Remove Layer",
    description: "Elimina una capa UV por nombre o la activa si no se especifica.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      layerName: z.string().min(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_remove_layer",
      args,
      (result) => `Capa UV eliminada en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_set_active_layer",
  {
    title: "Blender UV Set Active Layer",
    description: "Activa una capa UV existente y opcionalmente la marca para render.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      layerName: z.string().min(1),
      setRender: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_set_active_layer",
      args,
      (result) => `Capa UV activa en ${result.object.name}: ${result.uv.activeLayerName}.`,
    ),
);

server.registerTool(
  "blender_uv_operator_catalog",
  {
    title: "Blender UV Operator Catalog",
    description: "Lista operadores disponibles bajo bpy.ops.uv y sus propiedades.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      operatorNames: z.array(z.string().min(1)).optional(),
    },
  },
  async ({ blendFile, operatorNames }) =>
    invokeBlender(
      "uv_operator_catalog",
      { blendFile, operatorNames },
      (result) => `Catalogo de operadores UV: ${result.operatorCount} operador(es).`,
    ),
);

server.registerTool(
  "blender_uv_run_operator",
  {
    title: "Blender UV Run Operator",
    description: "Ejecuta directamente un bpy.ops.uv.<operador> sobre la malla en edit mode.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      operatorName: z.string().min(1),
      properties: z.record(z.string(), z.any()).optional(),
      ensureLayer: z.boolean().optional(),
      layerName: z.string().min(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_run_operator",
      args,
      (result) => `Operador bpy.ops.uv.${result.operatorName} ejecutado sobre ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_unwrap",
  {
    title: "Blender UV Unwrap",
    description: "Hace unwrap de la seleccion de malla usando los metodos nativos de Blender.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      layerName: z.string().min(1).optional(),
      method: z.enum(["ANGLE_BASED", "CONFORMAL", "MINIMUM_STRETCH"]).optional(),
      fillHoles: z.boolean().optional(),
      correctAspect: z.boolean().optional(),
      useSubsurfData: z.boolean().optional(),
      marginMethod: uvMarginMethodSchema.optional(),
      margin: z.number().nonnegative().optional(),
      noFlip: z.boolean().optional(),
      iterations: z.number().int().positive().optional(),
      useWeights: z.boolean().optional(),
      weightGroup: z.string().min(1).optional(),
      weightFactor: z.number().optional(),
      ensureLayer: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_unwrap",
      args,
      (result) => `UV unwrap aplicado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_smart_project",
  {
    title: "Blender UV Smart Project",
    description: "Ejecuta Smart UV Project sobre la seleccion.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      layerName: z.string().min(1).optional(),
      angleLimitDegrees: z.number().nonnegative().optional(),
      marginMethod: uvMarginMethodSchema.optional(),
      rotateMethod: z.enum(["AXIS_ALIGNED", "AXIS_ALIGNED_X", "AXIS_ALIGNED_Y"]).optional(),
      islandMargin: z.number().nonnegative().optional(),
      areaWeight: z.number().nonnegative().optional(),
      correctAspect: z.boolean().optional(),
      scaleToBounds: z.boolean().optional(),
      ensureLayer: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_smart_project",
      args,
      (result) => `Smart UV Project aplicado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_pack_islands",
  {
    title: "Blender UV Pack Islands",
    description: "Empaqueta islas UV de la capa activa o de una capa especificada.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      layerName: z.string().min(1).optional(),
      rotate: z.boolean().optional(),
      rotateMethod: z.enum(["ANY", "CARDINAL", "AXIS_ALIGNED", "AXIS_ALIGNED_X", "AXIS_ALIGNED_Y"]).optional(),
      scale: z.boolean().optional(),
      mergeOverlap: z.boolean().optional(),
      marginMethod: uvMarginMethodSchema.optional(),
      margin: z.number().nonnegative().optional(),
      pin: z.boolean().optional(),
      pinMethod: z.enum(["SCALE", "ROTATION", "ROTATION_SCALE", "LOCKED"]).optional(),
      shapeMethod: z.enum(["CONCAVE", "CONVEX", "AABB"]).optional(),
      ensureLayer: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_pack_islands",
      args,
      (result) => `Pack Islands aplicado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_average_islands_scale",
  {
    title: "Blender UV Average Islands Scale",
    description: "Promedia la escala de islas UV para uniformar texel density.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      layerName: z.string().min(1).optional(),
      scaleUv: z.boolean().optional(),
      shear: z.boolean().optional(),
      ensureLayer: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_average_islands_scale",
      args,
      (result) => `Average Islands Scale aplicado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_minimize_stretch",
  {
    title: "Blender UV Minimize Stretch",
    description: "Reduce stretching UV sobre la seleccion.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      layerName: z.string().min(1).optional(),
      fillHoles: z.boolean().optional(),
      blend: z.number().optional(),
      iterations: z.number().int().nonnegative().optional(),
      ensureLayer: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_minimize_stretch",
      args,
      (result) => `Minimize Stretch aplicado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_uv_project",
  {
    title: "Blender UV Project",
    description: "Aplica proyeccion UV tipo cube, cylinder, sphere o reset.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      layerName: z.string().min(1).optional(),
      mode: z.enum(["cube", "cylinder", "sphere", "reset"]),
      cubeSize: z.number().positive().optional(),
      radius: z.number().positive().optional(),
      direction: z.enum(["VIEW_ON_EQUATOR", "VIEW_ON_POLES", "ALIGN_TO_OBJECT"]).optional(),
      align: z.enum(["POLAR_ZX", "POLAR_ZY"]).optional(),
      pole: z.enum(["PINCH", "FAN"]).optional(),
      seam: z.boolean().optional(),
      correctAspect: z.boolean().optional(),
      clipToBounds: z.boolean().optional(),
      scaleToBounds: z.boolean().optional(),
      ensureLayer: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "uv_project",
      args,
      (result) => `UV projection aplicada a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_attribute_info",
  {
    title: "Blender Mesh Attribute Info",
    description: "Lista los atributos de malla del objeto y resume sus dominios y tipos.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, objectName }) =>
    invokeBlender(
      "mesh_attribute_info",
      { blendFile, objectName },
      (result) => `Atributos de ${result.object.name}: ${result.attributes.count}.`,
    ),
);

server.registerTool(
  "blender_mesh_attribute_add",
  {
    title: "Blender Mesh Attribute Add",
    description: "Crea un atributo de malla por nombre, dominio y tipo.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      attributeName: z.string().min(1),
      domain: meshAttributeDomainSchema,
      dataType: meshAttributeDataTypeSchema,
      createIfMissing: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_attribute_add",
      { ...args, createIfMissing: args.createIfMissing ?? true },
      (result) => `Atributo creado en ${result.object.name}: ${result.createdAttribute.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_attribute_remove",
  {
    title: "Blender Mesh Attribute Remove",
    description: "Elimina un atributo de malla existente.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      attributeName: z.string().min(1),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_attribute_remove",
      args,
      (result) => `Atributo eliminado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_attribute_get_values",
  {
    title: "Blender Mesh Attribute Get Values",
    description: "Lee valores de un atributo de malla por indice.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      attributeName: z.string().min(1),
      maxItems: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, attributeName, maxItems }) =>
    invokeBlender(
      "mesh_attribute_get_values",
      { blendFile, objectName, attributeName, maxItems },
      (result) => `Valores leidos del atributo ${result.attribute.name} en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_attribute_set_values",
  {
    title: "Blender Mesh Attribute Set Values",
    description: "Escribe valores en un atributo de malla por indice.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      attributeName: z.string().min(1),
      createIfMissing: z.boolean().optional(),
      domain: meshAttributeDomainSchema.optional(),
      dataType: meshAttributeDataTypeSchema.optional(),
      maxItems: z.number().int().positive().optional(),
      updates: z
        .array(
          z.object({
            index: z.number().int().nonnegative(),
            value: z.any(),
          }),
        )
        .min(1),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_attribute_set_values",
      args,
      (result) => `Valores actualizados en el atributo ${result.attribute.name} de ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_info",
  {
    title: "Blender Vertex Group Info",
    description: "Lista vertex groups del objeto de malla y resume cuantos vertices tiene cada uno.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, objectName }) =>
    invokeBlender(
      "vertex_group_info",
      { blendFile, objectName },
      (result) => `Vertex groups de ${result.object.name}: ${result.vertexGroups.count}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_add",
  {
    title: "Blender Vertex Group Add",
    description: "Crea un vertex group y opcionalmente lo deja activo.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      groupName: z.string().min(1),
      setActive: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "vertex_group_add",
      args,
      (result) => `Vertex group agregado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_remove",
  {
    title: "Blender Vertex Group Remove",
    description: "Elimina un vertex group por nombre.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      groupName: z.string().min(1),
    },
  },
  async (args) =>
    invokeBlender(
      "vertex_group_remove",
      args,
      (result) => `Vertex group eliminado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_set_active",
  {
    title: "Blender Vertex Group Set Active",
    description: "Activa un vertex group existente.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      groupName: z.string().min(1),
    },
  },
  async (args) =>
    invokeBlender(
      "vertex_group_set_active",
      args,
      (result) => `Vertex group activo en ${result.object.name}: ${result.vertexGroups.activeGroupName}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_assign",
  {
    title: "Blender Vertex Group Assign",
    description: "Asigna una lista de vertices a un vertex group con peso configurable.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      groupName: z.string().min(1),
      vertexIndices: z.array(z.number().int().nonnegative()).min(1),
      weight: z.number().min(0).max(1).optional(),
      mode: z.enum(["REPLACE", "ADD", "SUBTRACT"]).optional(),
      maxVertices: z.number().int().positive().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "vertex_group_assign",
      args,
      (result) => `Vertices asignados al vertex group ${result.weights.groupName} en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_remove_vertices",
  {
    title: "Blender Vertex Group Remove Vertices",
    description: "Quita vertices de un vertex group.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      groupName: z.string().min(1),
      vertexIndices: z.array(z.number().int().nonnegative()).min(1),
      maxVertices: z.number().int().positive().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "vertex_group_remove_vertices",
      args,
      (result) => `Vertices quitados del vertex group ${result.weights.groupName} en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_get_weights",
  {
    title: "Blender Vertex Group Get Weights",
    description: "Lee los pesos asignados en un vertex group.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      groupName: z.string().min(1),
      maxVertices: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, groupName, maxVertices }) =>
    invokeBlender(
      "vertex_group_get_weights",
      { blendFile, objectName, groupName, maxVertices },
      (result) => `Pesos leidos del vertex group ${result.weights.groupName} en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_vertex_group_normalize_all",
  {
    title: "Blender Vertex Group Normalize All",
    description: "Normaliza todos los pesos de vertex groups por vertice.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      lockActive: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "vertex_group_normalize_all",
      args,
      (result) => `Vertex groups normalizados en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_shape_key_info",
  {
    title: "Blender Shape Key Info",
    description: "Lista las shape keys del objeto de malla y resume su estado.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, objectName }) =>
    invokeBlender(
      "shape_key_info",
      { blendFile, objectName },
      (result) => `Shape keys de ${result.object.name}: ${result.shapeKeys.count}.`,
    ),
);

server.registerTool(
  "blender_shape_key_add",
  {
    title: "Blender Shape Key Add",
    description: "Crea una nueva shape key con opciones de mezcla y propiedades base.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      keyName: z.string().min(1).optional(),
      fromMix: z.boolean().optional(),
      relativeTo: z.string().min(1).optional(),
      vertexGroup: z.string().min(1).optional(),
      sliderMin: z.number().optional(),
      sliderMax: z.number().optional(),
      interpolation: z.enum(["KEY_LINEAR", "KEY_CARDINAL", "KEY_CATMULL_ROM", "KEY_BSPLINE"]).optional(),
      mute: z.boolean().optional(),
      value: z.number().optional(),
      setActive: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "shape_key_add",
      args,
      (result) => `Shape key agregada en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_shape_key_remove",
  {
    title: "Blender Shape Key Remove",
    description: "Elimina una shape key por nombre.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      keyName: z.string().min(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "shape_key_remove",
      args,
      (result) => `Shape key eliminada en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_shape_key_set_value",
  {
    title: "Blender Shape Key Set Value",
    description: "Ajusta el valor de una shape key existente.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      keyName: z.string().min(1),
      value: z.number(),
      mute: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "shape_key_set_value",
      args,
      (result) => `Valor de shape key actualizado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_shape_key_get_coordinates",
  {
    title: "Blender Shape Key Get Coordinates",
    description: "Lee coordenadas por vertice de una shape key.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      keyName: z.string().min(1),
      maxVertices: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, keyName, maxVertices }) =>
    invokeBlender(
      "shape_key_get_coordinates",
      { blendFile, objectName, keyName, maxVertices },
      (result) => `Coordenadas leidas de shape key ${result.coordinates.keyName} en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_shape_key_set_coordinates",
  {
    title: "Blender Shape Key Set Coordinates",
    description: "Actualiza coordenadas parciales de una shape key por indice de vertice.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      keyName: z.string().min(1),
      maxVertices: z.number().int().positive().optional(),
      updates: z
        .array(
          z.object({
            vertexIndex: z.number().int().nonnegative(),
            co: vector3Schema,
          }),
        )
        .min(1),
    },
  },
  async (args) =>
    invokeBlender(
      "shape_key_set_coordinates",
      args,
      (result) => `Coordenadas de shape key actualizadas en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_material_slot_info",
  {
    title: "Blender Material Slot Info",
    description: "Lista material slots del objeto y resume la asignacion por cara.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      maxFaces: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, maxFaces }) =>
    invokeBlender(
      "material_slot_info",
      { blendFile, objectName, maxFaces },
      (result) => `Material slots de ${result.object.name}: ${result.materialSlots.count}.`,
    ),
);

server.registerTool(
  "blender_material_slot_add",
  {
    title: "Blender Material Slot Add",
    description: "Agrega un material slot al objeto de malla y opcionalmente configura un material basico.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      materialName: z.string().min(1),
      allowDuplicate: z.boolean().optional(),
      setActive: z.boolean().optional(),
      baseColor: color4Schema.optional(),
      metallic: z.number().min(0).max(1).optional(),
      roughness: z.number().min(0).max(1).optional(),
      alpha: z.number().min(0).max(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "material_slot_add",
      args,
      (result) => `Material slot agregado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_material_slot_remove",
  {
    title: "Blender Material Slot Remove",
    description: "Elimina un material slot por indice o por nombre de material.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      slotIndex: z.number().int().nonnegative().optional(),
      materialName: z.string().min(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "material_slot_remove",
      args,
      (result) => `Material slot eliminado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_face_material_assign",
  {
    title: "Blender Mesh Face Material Assign",
    description: "Asigna un material slot a una lista de caras, a la seleccion o a toda la malla.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      slotIndex: z.number().int().nonnegative().optional(),
      materialName: z.string().min(1).optional(),
      createIfMissing: z.boolean().optional(),
      faceIndices: z.array(z.number().int().nonnegative()).optional(),
      useSelection: z.boolean().optional(),
      applyToAll: z.boolean().optional(),
      maxFaces: z.number().int().positive().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_face_material_assign",
      args,
      (result) => `Material asignado por cara en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_face_shading",
  {
    title: "Blender Mesh Face Shading",
    description: "Cambia el shading flat o smooth por cara.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      useSmooth: z.boolean(),
      faceIndices: z.array(z.number().int().nonnegative()).optional(),
      useSelection: z.boolean().optional(),
      applyToAll: z.boolean().optional(),
      maxFaces: z.number().int().positive().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_face_shading",
      args,
      (result) => `Shading de caras actualizado en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_edge_flags_get",
  {
    title: "Blender Mesh Edge Flags Get",
    description: "Lee flags de arista como seam y sharp.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      objectName: z.string().min(1),
      maxEdges: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, objectName, maxEdges }) =>
    invokeBlender(
      "mesh_edge_flags_get",
      { blendFile, objectName, maxEdges },
      (result) => `Flags de arista leidos de ${result.object.name}: ${result.edgeFlags.edgeCount} edges.`,
    ),
);

server.registerTool(
  "blender_mesh_edge_flags_set",
  {
    title: "Blender Mesh Edge Flags Set",
    description: "Actualiza flags de arista como seam y sharp por indices, seleccion o toda la malla.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      edgeIndices: z.array(z.number().int().nonnegative()).optional(),
      useSelection: z.boolean().optional(),
      applyToAll: z.boolean().optional(),
      useSeam: z.boolean().optional(),
      useSharp: z.boolean().optional(),
      select: z.boolean().optional(),
      hide: z.boolean().optional(),
      maxEdges: z.number().int().positive().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "mesh_edge_flags_set",
      args,
      (result) => `Flags de arista actualizados en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_object_operator_catalog",
  {
    title: "Blender Object Operator Catalog",
    description: "Lista operadores disponibles bajo bpy.ops.object y sus propiedades.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      operatorNames: z.array(z.string().min(1)).optional(),
    },
  },
  async ({ blendFile, operatorNames }) =>
    invokeBlender(
      "object_operator_catalog",
      { blendFile, operatorNames },
      (result) => `Catalogo de operadores object: ${result.operatorCount} operador(es).`,
    ),
);

server.registerTool(
  "blender_object_run_operator",
  {
    title: "Blender Object Run Operator",
    description: "Ejecuta directamente un bpy.ops.object.<operador> sobre un objeto de malla activo.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      objectMode: z.enum(["OBJECT", "EDIT"]).optional(),
      selection: meshSelectionSchema.optional(),
      operatorName: z.string().min(1),
      properties: z.record(z.string(), z.any()).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "object_run_operator",
      args,
      (result) => `Operador bpy.ops.object.${result.operatorName} ejecutado sobre ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_convert_to_mesh",
  {
    title: "Blender Convert To Mesh",
    description: "Convierte un objeto compatible, como texto o curva, a malla editable.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
    },
  },
  async ({ blendFile, savePath, objectName }) =>
    invokeBlender(
      "convert_to_mesh",
      { blendFile, savePath, objectName },
      (result) => `Objeto convertido a malla: ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_open_file",
  {
    title: "Blender Open File",
    description: "Carga un archivo .blend y devuelve el resumen de la escena activa.",
    inputSchema: {
      blendFile: z.string().min(1),
    },
  },
  async ({ blendFile }) =>
    invokeBlender(
      "open_file",
      { blendFile },
      (result) => `Archivo abierto: ${result.filepath}. Escena activa: ${result.scene.name}.`,
    ),
);

server.registerTool(
  "blender_save_file",
  {
    title: "Blender Save File",
    description: "Guarda la escena actual o una copia de un .blend en una nueva ruta.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1),
    },
  },
  async ({ blendFile, savePath }) =>
    invokeBlender(
      "save_file",
      { blendFile, savePath },
      (result) => `Archivo guardado en ${result.savedFile}.`,
    ),
);

server.registerTool(
  "blender_import_file",
  {
    title: "Blender Import File",
    description: "Importa un archivo 3D en la escena actual o en un .blend dado y guarda el resultado.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      inputPath: z.string().min(1),
      format: z.enum(["auto", "obj", "stl", "fbx", "glb", "gltf", "ply", "abc", "usd"]).optional(),
    },
  },
  async ({ blendFile, savePath, inputPath, format }) =>
    invokeBlender(
      "import_file",
      { blendFile, savePath, inputPath, format },
      (result) => `Importacion completada: ${result.importedPath}. Objetos creados: ${result.importedObjects.join(", ") || "0"}.`,
    ),
);

server.registerTool(
  "blender_export_file",
  {
    title: "Blender Export File",
    description: "Exporta toda la escena o solo objetos seleccionados a formatos 3D comunes.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      outputPath: z.string().min(1),
      format: z.enum(["auto", "obj", "stl", "fbx", "glb", "gltf", "ply", "abc", "usd"]).optional(),
      objectNames: z.array(z.string().min(1)).optional(),
      useSelection: z.boolean().optional(),
      applyModifiers: z.boolean().optional(),
    },
  },
  async ({ blendFile, outputPath, format, objectNames, useSelection, applyModifiers }) =>
    invokeBlender(
      "export_file",
      { blendFile, outputPath, format, objectNames, useSelection, applyModifiers },
      (result) => `Exportacion completada: ${result.outputPath}.`,
    ),
);

server.registerTool(
  "blender_add_primitive",
  {
    title: "Blender Add Primitive",
    description: "Crea una primitiva de malla en una escena nueva o sobre un .blend existente.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      primitive: z.enum([
        "cube",
        "plane",
        "uv_sphere",
        "ico_sphere",
        "cylinder",
        "cone",
        "torus",
        "circle",
        "grid",
        "monkey",
      ]).optional(),
      objectName: z.string().min(1).optional(),
      location: vector3Schema.optional(),
      rotationDegrees: vector3Schema.optional(),
      scale: vector3Schema.optional(),
      size: z.number().positive().optional(),
      segments: z.number().int().positive().optional(),
      ringCount: z.number().int().positive().optional(),
      subdivisions: z.number().int().positive().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "add_primitive",
      args,
      (result) => `Primitiva creada: ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_create_text",
  {
    title: "Blender Create Text",
    description: "Crea texto 3D opcionalmente convertido a malla.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1).optional(),
      text: z.string().min(1),
      location: vector3Schema.optional(),
      rotationDegrees: vector3Schema.optional(),
      size: z.number().positive().optional(),
      extrude: z.number().nonnegative().optional(),
      bevelDepth: z.number().nonnegative().optional(),
      convertToMesh: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "create_text",
      args,
      (result) => `Texto 3D creado: ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_duplicate_objects",
  {
    title: "Blender Duplicate Objects",
    description: "Duplica una lista de objetos, con opcion de duplicado vinculado.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectNames: z.array(z.string().min(1)).min(1),
      linked: z.boolean().optional(),
      offset: vector3Schema.optional(),
    },
  },
  async ({ blendFile, savePath, objectNames, linked, offset }) =>
    invokeBlender(
      "duplicate_objects",
      { blendFile, savePath, objectNames, linked, offset },
      (result) => `Objetos duplicados: ${result.duplicatedObjects.join(", ")}.`,
    ),
);

server.registerTool(
  "blender_delete_objects",
  {
    title: "Blender Delete Objects",
    description: "Borra objetos por nombre.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectNames: z.array(z.string().min(1)).min(1),
    },
  },
  async ({ blendFile, savePath, objectNames }) =>
    invokeBlender(
      "delete_objects",
      { blendFile, savePath, objectNames },
      (result) => `Objetos eliminados: ${result.deletedObjects.join(", ")}.`,
    ),
);

server.registerTool(
  "blender_transform_object",
  {
    title: "Blender Transform Object",
    description: "Mueve, rota o escala un objeto en modo absoluto o incremental.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      transformMode: z.enum(["set", "offset"]).optional(),
      location: vector3Schema.optional(),
      rotationDegrees: vector3Schema.optional(),
      scale: vector3Schema.optional(),
      applyTransforms: z.array(z.enum(["location", "rotation", "scale"])).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "transform_object",
      args,
      (result) => `Transformacion aplicada a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_set_origin",
  {
    title: "Blender Set Origin",
    description: "Cambia el origen de un objeto usando los modos nativos de Blender.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      mode: z.enum([
        "GEOMETRY_ORIGIN",
        "ORIGIN_GEOMETRY",
        "ORIGIN_CURSOR",
        "ORIGIN_CENTER_OF_MASS",
        "ORIGIN_CENTER_OF_VOLUME",
      ]),
    },
  },
  async ({ blendFile, savePath, objectName, mode }) =>
    invokeBlender(
      "set_origin",
      { blendFile, savePath, objectName, mode },
      (result) => `Origen actualizado para ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_parent_objects",
  {
    title: "Blender Parent Objects",
    description: "Asigna un parent a uno o varios objetos hijo.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      parentName: z.string().min(1),
      childNames: z.array(z.string().min(1)).min(1),
      keepTransform: z.boolean().optional(),
    },
  },
  async ({ blendFile, savePath, parentName, childNames, keepTransform }) =>
    invokeBlender(
      "parent_objects",
      { blendFile, savePath, parentName, childNames, keepTransform },
      (result) => `Parent aplicado a ${result.childNames.length} objeto(s).`,
    ),
);

server.registerTool(
  "blender_join_objects",
  {
    title: "Blender Join Objects",
    description: "Une varios objetos compatibles en uno solo.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectNames: z.array(z.string().min(1)).min(2),
      activeObjectName: z.string().min(1).optional(),
    },
  },
  async ({ blendFile, savePath, objectNames, activeObjectName }) =>
    invokeBlender(
      "join_objects",
      { blendFile, savePath, objectNames, activeObjectName },
      (result) => `Objetos unidos en ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_add_modifier",
  {
    title: "Blender Add Modifier",
    description: "Agrega un modificador a un objeto y aplica settings simples por nombre de propiedad.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      modifierType: z.enum([
        "ARRAY",
        "BEVEL",
        "BOOLEAN",
        "DECIMATE",
        "MIRROR",
        "REMESH",
        "SCREW",
        "SHRINKWRAP",
        "SKIN",
        "SOLIDIFY",
        "SUBSURF",
        "TRIANGULATE",
        "WELD",
      ]),
      modifierName: z.string().min(1).optional(),
      settings: z.record(z.string(), z.any()).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "add_modifier",
      args,
      (result) => `Modificador ${result.modifier.name} agregado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_apply_modifiers",
  {
    title: "Blender Apply Modifiers",
    description: "Aplica todos o algunos modificadores de un objeto.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      modifierNames: z.array(z.string().min(1)).optional(),
    },
  },
  async ({ blendFile, savePath, objectName, modifierNames }) =>
    invokeBlender(
      "apply_modifiers",
      { blendFile, savePath, objectName, modifierNames },
      (result) => `Modificadores aplicados en ${result.object.name}: ${result.appliedModifiers.join(", ") || "ninguno"}.`,
    ),
);

server.registerTool(
  "blender_boolean_operation",
  {
    title: "Blender Boolean Operation",
    description: "Crea y opcionalmente aplica una booleana entre dos mallas.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      targetName: z.string().min(1),
      operandName: z.string().min(1),
      operation: z.enum(["UNION", "DIFFERENCE", "INTERSECT"]),
      solver: z.enum(["FAST", "EXACT"]).optional(),
      applyModifier: z.boolean().optional(),
      modifierName: z.string().min(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "boolean_operation",
      args,
      (result) => `Booleana ${result.operation} ejecutada sobre ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_assign_material",
  {
    title: "Blender Assign Material",
    description: "Crea o actualiza un material simple y lo asigna al objeto indicado.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      materialName: z.string().min(1),
      baseColor: color4Schema.optional(),
      metallic: z.number().min(0).max(1).optional(),
      roughness: z.number().min(0).max(1).optional(),
      alpha: z.number().min(0).max(1).optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "assign_material",
      args,
      (result) => `Material ${result.material.name} asignado a ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_select",
  {
    title: "Blender Mesh Select",
    description: "Aplica una seleccion sobre una malla y la deja guardada en el .blend si corresponde.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema,
    },
  },
  async ({ blendFile, savePath, objectName, selection }) =>
    invokeBlender(
      "mesh_select",
      { blendFile, savePath, objectName, selection },
      (result) => `Seleccion aplicada sobre ${result.object.name}.`,
    ),
);

server.registerTool(
  "blender_mesh_edit",
  {
    title: "Blender Mesh Edit",
    description: "Ejecuta una secuencia de operaciones de edicion sobre una malla usando una seleccion opcional.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      objectName: z.string().min(1),
      selection: meshSelectionSchema.optional(),
      operations: z.array(meshOperationSchema).min(1),
    },
  },
  async ({ blendFile, savePath, objectName, selection, operations }) =>
    invokeBlender(
      "mesh_edit",
      { blendFile, savePath, objectName, selection, operations },
      (result) => `Edicion de malla completada en ${result.object.name}. Operaciones: ${result.operations.length}.`,
    ),
);

registerMeshOperationTool({
  name: "blender_mesh_extrude",
  title: "Blender Mesh Extrude",
  description: "Extruye la seleccion de malla con modo region o individual.",
  extraInput: {
    mode: z.enum(["region", "individual"]).optional(),
    amount: z.number().optional(),
  },
  buildOperations: (args) => [
    {
      type: args.mode === "individual" ? "extrude_individual" : "extrude_region",
      amount: args.amount ?? 0.1,
    },
  ],
  successText: (result) => `Extrusion aplicada a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_inset",
  title: "Blender Mesh Inset",
  description: "Aplica inset a la seleccion de caras.",
  extraInput: {
    thickness: z.number().positive().optional(),
    depth: z.number().optional(),
  },
  buildOperations: (args) => [
    {
      type: "inset",
      thickness: args.thickness ?? 0.05,
      depth: args.depth ?? 0.0,
    },
  ],
  successText: (result) => `Inset aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_bevel",
  title: "Blender Mesh Bevel",
  description: "Aplica bevel a la seleccion de aristas o vertices.",
  extraInput: {
    offset: z.number().positive().optional(),
    segments: z.number().int().positive().optional(),
  },
  buildOperations: (args) => [
    {
      type: "bevel",
      offset: args.offset ?? 0.05,
      segments: args.segments ?? 1,
    },
  ],
  successText: (result) => `Bevel aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_subdivide",
  title: "Blender Mesh Subdivide",
  description: "Subdivide la seleccion con un numero configurable de cortes.",
  extraInput: {
    cuts: z.number().int().positive().optional(),
  },
  buildOperations: (args) => [
    {
      type: "subdivide",
      cuts: args.cuts ?? 1,
    },
  ],
  successText: (result) => `Subdivision aplicada a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_unsubdivide",
  title: "Blender Mesh Unsubdivide",
  description: "Reduce una malla subdividida aplicando unsubdivide.",
  extraInput: {
    iterations: z.number().int().positive().optional(),
  },
  buildOperations: (args) => [
    {
      type: "unsubdivide",
      iterations: args.iterations ?? 2,
    },
  ],
  successText: (result) => `Unsubdivide aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_fill",
  title: "Blender Mesh Fill",
  description: "Rellena agujeros o loops seleccionados con fill, beautify fill o fill holes.",
  extraInput: {
    mode: z.enum(["fill", "beautify_fill", "fill_holes"]).optional(),
    useBeauty: z.boolean().optional(),
    angleLimitDegrees: z.number().nonnegative().optional(),
    sides: z.number().int().positive().optional(),
  },
  buildOperations: (args) => {
    const mode = args.mode ?? "fill";
    if (mode === "beautify_fill") {
      return [
        {
          type: "beautify_fill",
          angleLimitDegrees: args.angleLimitDegrees ?? 180,
        },
      ];
    }
    if (mode === "fill_holes") {
      return [
        {
          type: "fill_holes",
          sides: args.sides ?? 8,
        },
      ];
    }
    return [
      {
        type: "fill",
        useBeauty: args.useBeauty ?? true,
      },
    ];
  },
  successText: (result) => `Relleno aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_bridge_edge_loops",
  title: "Blender Mesh Bridge Edge Loops",
  description: "Conecta loops de aristas seleccionados para cerrar o generar superficies.",
  extraInput: {
    bridgeType: z.enum(["SINGLE", "CLOSED", "PAIRS"]).optional(),
    useMerge: z.boolean().optional(),
    mergeFactor: z.number().optional(),
    twistOffset: z.number().int().optional(),
    numberCuts: z.number().int().nonnegative().optional(),
    interpolation: z.enum(["LINEAR", "PATH", "SURFACE"]).optional(),
    smoothness: z.number().optional(),
    profileShapeFactor: z.number().optional(),
    profileShape: z
      .enum(["SMOOTH", "SPHERE", "ROOT", "INVERSE_SQUARE", "SHARP", "LINEAR"])
      .optional(),
  },
  buildOperations: (args) => [
    {
      type: "bridge_edge_loops",
      bridgeType: args.bridgeType ?? "SINGLE",
      useMerge: args.useMerge ?? false,
      mergeFactor: args.mergeFactor ?? 0.5,
      twistOffset: args.twistOffset ?? 0,
      numberCuts: args.numberCuts ?? 0,
      interpolation: args.interpolation ?? "PATH",
      smoothness: args.smoothness ?? 1.0,
      profileShapeFactor: args.profileShapeFactor ?? 0.0,
      profileShape: args.profileShape ?? "SMOOTH",
    },
  ],
  successText: (result) => `Bridge edge loops aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_bisect",
  title: "Blender Mesh Bisect",
  description: "Corta una malla con un plano y opcionalmente rellena o elimina un lado.",
  extraInput: {
    planePoint: vector3Schema.optional(),
    planeNormal: vector3Schema.optional(),
    useFill: z.boolean().optional(),
    clearInner: z.boolean().optional(),
    clearOuter: z.boolean().optional(),
    threshold: z.number().nonnegative().optional(),
    flip: z.boolean().optional(),
  },
  buildOperations: (args) => [
    {
      type: "bisect",
      planePoint: args.planePoint ?? [0, 0, 0],
      planeNormal: args.planeNormal ?? [0, 0, 1],
      useFill: args.useFill ?? false,
      clearInner: args.clearInner ?? false,
      clearOuter: args.clearOuter ?? false,
      threshold: args.threshold ?? 0.0001,
      flip: args.flip ?? false,
    },
  ],
  successText: (result) => `Bisect aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_wireframe",
  title: "Blender Mesh Wireframe",
  description: "Convierte la seleccion en una estructura tipo wireframe.",
  extraInput: {
    thickness: z.number().positive().optional(),
    offset: z.number().optional(),
    useBoundary: z.boolean().optional(),
    useEvenOffset: z.boolean().optional(),
    useRelativeOffset: z.boolean().optional(),
    useReplace: z.boolean().optional(),
    useCrease: z.boolean().optional(),
    creaseWeight: z.number().optional(),
  },
  buildOperations: (args) => [
    {
      type: "wireframe",
      thickness: args.thickness ?? 0.01,
      offset: args.offset ?? 0.0,
      useBoundary: args.useBoundary ?? true,
      useEvenOffset: args.useEvenOffset ?? true,
      useRelativeOffset: args.useRelativeOffset ?? false,
      useReplace: args.useReplace ?? true,
      useCrease: args.useCrease ?? false,
      creaseWeight: args.creaseWeight ?? 0.0,
    },
  ],
  successText: (result) => `Wireframe aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_symmetrize",
  title: "Blender Mesh Symmetrize",
  description: "Refleja y corrige una malla a partir de un eje de simetria.",
  extraInput: {
    symmetryDirection: z
      .enum([
        "NEGATIVE_X",
        "POSITIVE_X",
        "NEGATIVE_Y",
        "POSITIVE_Y",
        "NEGATIVE_Z",
        "POSITIVE_Z",
      ])
      .optional(),
    threshold: z.number().nonnegative().optional(),
  },
  buildOperations: (args) => [
    {
      type: "symmetrize",
      symmetryDirection: args.symmetryDirection ?? "NEGATIVE_X",
      threshold: args.threshold ?? 0.0001,
    },
  ],
  successText: (result) => `Symmetrize aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_duplicate_selected",
  title: "Blender Mesh Duplicate Selected",
  description: "Duplica la geometria seleccionada dentro de la misma malla.",
  extraInput: {
    translation: vector3Schema.optional(),
  },
  buildOperations: (args) => [
    {
      type: "duplicate_selected",
      translation: args.translation ?? [0, 0, 0],
    },
  ],
  successText: (result) => `Geometria duplicada en ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_merge_selected",
  title: "Blender Mesh Merge Selected",
  description: "Fusiona la seleccion de vertices usando las opciones nativas de merge.",
  extraInput: {
    mergeType: z.enum(["CENTER", "CURSOR", "COLLAPSE", "FIRST", "LAST"]).optional(),
    useUvs: z.boolean().optional(),
  },
  buildOperations: (args) => [
    {
      type: "merge",
      mergeType: args.mergeType ?? "CENTER",
      useUvs: args.useUvs ?? false,
    },
  ],
  successText: (result) => `Merge aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_dissolve",
  title: "Blender Mesh Dissolve",
  description: "Disuelve vertices, aristas o caras seleccionadas, con variantes limitadas o degeneradas.",
  extraInput: {
    mode: z.enum(["verts", "edges", "faces", "limited", "degenerate"]).optional(),
    angleLimitDegrees: z.number().nonnegative().optional(),
    useFaceSplit: z.boolean().optional(),
    useBoundaryTear: z.boolean().optional(),
    useVerts: z.boolean().optional(),
    useDissolveBoundaries: z.boolean().optional(),
    delimit: z.array(meshDelimitSchema).optional(),
    threshold: z.number().nonnegative().optional(),
  },
  buildOperations: (args) => {
    switch (args.mode ?? "edges") {
      case "verts":
        return [
          {
            type: "dissolve_verts",
            useFaceSplit: args.useFaceSplit ?? false,
            useBoundaryTear: args.useBoundaryTear ?? false,
          },
        ];
      case "faces":
        return [
          {
            type: "dissolve_faces",
            useVerts: args.useVerts ?? false,
          },
        ];
      case "limited":
        return [
          {
            type: "dissolve_limited",
            angleLimitDegrees: args.angleLimitDegrees ?? 5,
            useDissolveBoundaries: args.useDissolveBoundaries ?? false,
            delimit: args.delimit ?? [],
          },
        ];
      case "degenerate":
        return [
          {
            type: "dissolve_degenerate",
            threshold: args.threshold ?? 0.0001,
          },
        ];
      default:
        return [
          {
            type: "dissolve_edges",
            useVerts: args.useVerts ?? true,
            angleLimitDegrees: args.angleLimitDegrees ?? 180,
            useFaceSplit: args.useFaceSplit ?? false,
          },
        ];
    }
  },
  successText: (result) => `Dissolve aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_cleanup",
  title: "Blender Mesh Cleanup",
  description: "Aplica tareas de limpieza comunes como merge by distance, delete loose, dissolve degenerate y recalc normals.",
  extraInput: {
    mergeDistance: z.number().nonnegative().optional(),
    deleteLoose: z.boolean().optional(),
    dissolveDegenerate: z.boolean().optional(),
    degenerateThreshold: z.number().nonnegative().optional(),
    recalculateNormals: z.boolean().optional(),
    fillHolesSides: z.number().int().positive().optional(),
  },
  buildOperations: (args) => {
    const operations = [
      {
        type: "merge_by_distance",
        distance: args.mergeDistance ?? 0.0001,
      },
    ];
    if (args.deleteLoose ?? true) {
      operations.push({
        type: "delete_loose",
        useVerts: true,
        useEdges: true,
        useFaces: false,
      });
    }
    if (args.dissolveDegenerate ?? true) {
      operations.push({
        type: "dissolve_degenerate",
        threshold: args.degenerateThreshold ?? 0.0001,
      });
    }
    if (args.fillHolesSides != null) {
      operations.push({
        type: "fill_holes",
        sides: args.fillHolesSides,
      });
    }
    if (args.recalculateNormals ?? true) {
      operations.push({
        type: "recalculate_normals",
      });
    }
    return operations;
  },
  successText: (result) => `Cleanup aplicado a ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_normals",
  title: "Blender Mesh Normals",
  description: "Gestiona normales de malla: recalcular, invertir, suavizar o copiar desde caras.",
  extraInput: {
    mode: z.enum(["recalculate_outside", "flip", "smooth", "set_from_faces"]).optional(),
    factor: z.number().optional(),
    keepSharp: z.boolean().optional(),
  },
  buildOperations: (args) => {
    switch (args.mode ?? "recalculate_outside") {
      case "flip":
        return [{ type: "flip_normals" }];
      case "smooth":
        return [{ type: "smooth_normals", factor: args.factor ?? 0.5 }];
      case "set_from_faces":
        return [{ type: "set_normals_from_faces", keepSharp: args.keepSharp ?? false }];
      default:
        return [{ type: "recalculate_normals" }];
    }
  },
  successText: (result) => `Normales actualizadas en ${result.object.name}.`,
});

registerMeshOperationTool({
  name: "blender_mesh_separate",
  title: "Blender Mesh Separate",
  description: "Separa la seleccion en un nuevo objeto por seleccion, material o partes sueltas.",
  extraInput: {
    separateType: z.enum(["SELECTED", "MATERIAL", "LOOSE"]).optional(),
  },
  buildOperations: (args) => [
    {
      type: "separate",
      separateType: args.separateType ?? "SELECTED",
    },
  ],
  successText: (result) => `Separate aplicado a ${result.object.name}.`,
});

server.registerTool(
  "blender_render_image",
  {
    title: "Blender Render Image",
    description: "Renderiza una imagen fija a disco usando la camara actual o una temporal.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      outputPath: z.string().min(1),
      cameraName: z.string().min(1).optional(),
      objectNames: z.array(z.string().min(1)).optional(),
      engine: z.enum(["BLENDER_WORKBENCH", "BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"]).optional(),
      resolutionX: z.number().int().positive().optional(),
      resolutionY: z.number().int().positive().optional(),
      samples: z.number().int().positive().optional(),
      transparentBackground: z.boolean().optional(),
    },
  },
  async (args) =>
    invokeBlender(
      "render_image",
      args,
      (result) => `Render guardado en ${result.outputPath}.`,
      { timeoutMs: 300000 },
    ),
);

server.registerTool(
  "blender_exec_python",
  {
    title: "Blender Exec Python",
    description: "Ejecuta codigo Python arbitrario dentro de Blender. Usa RESULT para devolver un objeto estructurado.",
    inputSchema: {
      blendFile: z.string().min(1).optional(),
      savePath: z.string().min(1).optional(),
      pythonCode: z.string().min(1),
      timeoutSeconds: z.number().int().positive().optional(),
    },
  },
  async ({ blendFile, savePath, pythonCode, timeoutSeconds }) =>
    invokeBlender(
      "exec_python",
      { blendFile, savePath, pythonCode },
      (result) => `Python ejecutado en Blender.${result.stdout ? " Revisa stdout en structuredContent." : ""}`,
      { timeoutMs: (timeoutSeconds ?? 180) * 1000 },
    ),
);

async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
  console.error("codex-blender-mcp listo en stdio");
}

main().catch((error) => {
  console.error("Error iniciando codex-blender-mcp:", error);
  process.exit(1);
});
