# create-aeronautics-gadgets-and-gizmos — Deferred Audit (MC 26.4 / Vulkan)

**Disposition:** **DEFERRED** out of OalgoCraft v2 (MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan). Confirmed by `@coordinator` (board #593). No JAR is shipped in `out\jars\`.

## Source Staged
- **Bundle JAR:** `i:\Desktop\oalgo 25.12.2026\sources\create-aeronautics-gadgets-and-gizmos\jars\gadgets-and-gizmos-bundled-2.2.4.jar` (`86,256,606` bytes)
- **Repo:** `i:\Desktop\oalgo 25.12.2026\sources\create-aeronautics-gadgets-and-gizmos\repo\` (contains `createthrusters` only; `gradle.properties` points to missing sibling `../Gadgets-And-Gizmos-Library-experimental`)

## Bytecode Audit Summary
| Nested JAR | Size | Top-level / Total Classes | Mixin Configs / Mixins | GL/GLFW/GSM Bytecode-Hit Classes | Notes |
|---|---:|---:|---:|---:|---|
| `META-INF/jarjar/createthrusters-2.2.4.jar` | 32,382,741 B | 1,224 / 2,260 (276 client, 131 network) | 3 configs | 20 | `org/lwjgl/glfw/` controller/input hooks, custom thruster rendering |
| `META-INF/jarjar/gadgetsngizmos-2.2.4.jar` | 55,579,255 B | 1,951 / 3,674 (405 client) | 2 configs / 242 mixins | 60 | **No upstream source repo**; custom GL FBO/depth-snapshot/metaball plume renderer (`MetaballPlumeRenderer`, `DepthTextureSnapshot`, `SceneRenderTargets`, `PlumeRenderQueue`, `RenderDrawScope`, `RenderSurfaceVisibility`, `HardwareControllers`) |
| **Total** | **86.3 MB** | **3,175 / 5,934** | **5 configs** | **80** | Heavy OpenGL/GLFW coupling |

## Reasons for Deferral
1. **Missing library source repository:** `gadgetsngizmos-2.2.4.jar` (3,674 classes, 242 mixins) has no staged upstream source repo (`../Gadgets-And-Gizmos-Library-experimental` is absent).
2. **Heavy custom OpenGL/GLFW pipeline:** 80 bytecode-hit classes across both JARs rely on OpenGL FBOs, depth-texture snapshots, custom metaball plume shaders, and GLFW hardware controller bindings incompatible with MC 26.4 native Vulkan (`RenderPearl`) + SDL3 (`lwjgl-sdl`).
3. **Zero active downstream dependents:** No other Active v2 mod in this pack depends on `gadgets-and-gizmos` / `createthrusters` / `gadgetsngizmos`.

## Re-entry Criteria (Future)
- Obtain an upstream MC 26.4 / Vulkan-native release or the complete `Gadgets-And-Gizmos-Library` source repo.
- Replace/strip the 60 GL/FBO plume/depth-snapshot classes onto `RenderPipeline` / `SubmitNodeCollector` and port the 20 GLFW controller classes to SDL3 / `InputConstants`.
