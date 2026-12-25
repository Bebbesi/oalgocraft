# tacz-mesh-loader (TacZ Mesh Loader) — MC 26.4

- **Slug:** `tacz-mesh-loader`
- **Mod ID:** `taczmeshloader`
- **Version:** `0.3.0`
- **License:** `GPL-3.0-or-later` (`neoforge.mods.toml` declares `GPL-3.0-only`)
- **Upstream repo:** `https://github.com/VellEagle/TacZMeshLoader` (branch `1.21.1`)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, `net.neoforged.moddev` `2.0.150`, Java `25`, Gradle `9.2.1`
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\taczmeshloader-neoforge-26.4-0.3.0.jar`
- **Verification:** `ZipFile.testzip() == None`, 52 classes, max class major `69`, `0` `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, or `GlStateManager` references.

## Summary of 26.4 Port Changes

- Updated Gradle wrapper to `9.2.1`, ModDevGradle to `2.0.150`, Java toolchain to `25`, and NeoForge to `26.4.0.32-beta` (using local 26.4 TaCZ + extracted `simplebedrockmodel` JARs).
- Updated `META-INF/neoforge.mods.toml` dependency ranges to `neoforge [26.4.0.32-beta,)` and `minecraft [26.4,26.5)`.
- Migrated `ResourceLocation` -> `Identifier`, `net.minecraft.Util` -> `net.minecraft.util.Util`, `RenderType` -> `net.minecraft.client.renderer.rendertype.RenderType` / `RenderTypes`, `MultiBufferSource` -> `com.github.mcmodderanchor.simplebedrockmodel.v1.client.renderer.MultiBufferSource`, `PoseStack.mulPose(Quaternionfc)` -> `PoseStack.rotate(Axis, float)`, and `FMLLoader.getDist()` -> `FMLLoader.getCurrent().getDist()`.
- Removed OpenGL/VBO/GL11/stencil/lightTexture calls (`VertexBuffer`, `BufferUploader`, `Tesselator`, `GL11`, `RenderSystem.stencilFunc/stencilOp/clearStencil/clear`, `lightTexture().turnOnLightLayer/turnOffLightLayer`, `ScopeThermalRenderer.ThermalBuffers`) in favor of MC 26.4 Vulkan-compatible `VertexConsumer` + `RenderHelper` paths.
- See `changes.patch.txt` for the full diff.
