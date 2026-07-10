import { detectBlenderExecutable, runBridgeAction } from "../src/blender.js";

async function main() {
  const blenderPath = await detectBlenderExecutable();
  console.log(`Blender detectado: ${blenderPath}`);

  const version = await runBridgeAction("version");
  console.log("Version:", JSON.stringify(version, null, 2));

  const sceneInfo = await runBridgeAction("scene_info");
  console.log("Scene info:", JSON.stringify(sceneInfo, null, 2));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
