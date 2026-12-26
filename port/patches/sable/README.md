# Sable 2.0.7 — MC 26.4 / NeoForge 26.4.0.32-beta / Native Vulkan Port

Adapted from the pre-ported MC 26.4 / NeoForge 26.4.0.32-beta / RenderPearl Vulkan bundle (`sources/aero-sable-26.4-bundle/`) to compile and run cleanly against live `C:\oalgo_v3_test\game\mods\Create-Suite-26.4.jar` (Create `6.0.11`, Catnip/Ponder/Flywheel `1.0.7`, Registrate `1.6.0`, `sable-companion` `1.6.0`) with **ZERO** OpenGL/GLFW/`GlStateManager`/`blaze3d/opengl/` bytecode references across `sable` and all 3 nested JiJ JARs.

## Artifact
- **JAR**: `out\jars\sable-neoforge-26.4-2.0.7.jar` (13,019,418 B, 817 classes, bytecode major 69 / Java 25)
- **SHA-256**: `D312F034093630872CBB8917C6D016F9B37D1C34F7A0B0C57002F32E05764CBC`
- **Embedded JiJ JARs**:
  - `META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar` (7,607,497 B)
  - `META-INF/jarjar/sable-companion-common-26.4-1.6.0.jar` (34,933 B — exact 14/14 class match with `Create-Suite-26.4.jar`'s `sable-companion-common-1.21.1-1.6.0.jar`)
  - `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar` (3,442,668 B — **0** GL/GLFW/GSM hits across 938 classes)

## Changes Applied
### 1. Veil (`veil-neoforge-26.4-4.4.1.jar`) — Zero OpenGL
- Added `foundry.veil.api.client.render.VeilGLConstants` containing all 109 pure integer enum values extracted programmatically from `lwjgl-opengl-3.4.3-mojang.jar` (`javap -constants`).
- Replaced all `org.lwjgl.opengl.*` static imports / inline constants in 8 common files (`FramebufferAttachmentDefinition`, `ShaderFeature`, `ShaderSourceSet`, `ShaderPreProcessor`, `ProgramDefinition`, `TextureFilter`, `AbstractTextureExtension`, `NativeShaderProcessor`) with `VeilGLConstants`.
- Cleaned `VeilShaderLimits` (0 callers) to remove `GLCapabilities` / `glGetInteger`.
- Removed `DebugGlDebugMixin` (targets unused GL debug class `com.mojang.renderpearl.backend.opengl.GlDebug`) from `veil.debug.mixins.json`.
- Verified **0** `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `blaze3d/opengl/` bytecode references across all 938 Veil classes.

### 2. Sable (`sable-neoforge-26.4-2.0.7.jar`) — `Create-Suite-26.4.jar` Compatibility
- Re-wired `sable/neoforge/build.gradle` to compile against `C:\oalgo_v3_test\game\mods\Create-Suite-26.4.jar` + `toolchain\nested_libs\Registrate-MC26.4-1.6.0+nknown.jar` instead of the bundle's standalone `create-26.4-6.0.11.jar`.
- `ToolboxHandlerMixin`: remapped `net.createmod.catnip.api.data.WorldAttached` → `net.createmod.catnip.api.data.LevelAttached`.
- `DisplayLinkBlockEntityMixin` & `ChainConveyorBlockEntityMixin`: recompiled against `Create-Suite-26.4.jar`'s `com.simibubi.create.infrastructure.config.ConfigBase$ConfigInt`.
- `HarvesterRendererMixin`: updated `renderSafe` descriptor to `com.simibubi.create.foundation.render.MultiBufferSource`, added `require = 0`, replaced `superBuffer.rotateCentered(float, Direction)` with `TransformStack.of(superBuffer.getTransforms()).center().rotateYDegrees(...).uncenter()...`.
- `BigOutlinesMixin` & `TrackBlockOutlineMixin`: updated `AnimationTickHolder.getPartialTicks(level)` → 0-arg `AnimationTickHolder.getPartialTicks()`.
- `PointHolder`: replaced removed `NBTHelper.writeEnum`/`readEnum` with `CompoundTag#putString` / `getStringOr` + `ArmInteractionPoint.Mode.valueOf`.

## Verification Notes
- `verify_jar.py`: `817 classes, max_major=69, errors=0, warnings=1 (missing pack.mcmeta)`.
- `check_jar_links.py`: **0** non-optional link errors (`242` optional `imgui/*` / `foundry/imgui/*` guarded behind `Veil.IMGUIMC`, `5` `org/objectweb/asm/tree/*` inside `molang-compiler-3.1.1.19.jar` provided by NeoForge runtime).
- Bytecode scan across `sable` + all 3 JiJ JARs: **0** `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, `blaze3d/opengl/` hits.
- **Known coexistence boundary**: `sable` declares `scalablelux` `incompatible` and overlaps 44 Mixin targets with `VS2-Suite-26.4.jar` (run in **Profile A** without `VS2-Suite` and `ScalableLux`).
