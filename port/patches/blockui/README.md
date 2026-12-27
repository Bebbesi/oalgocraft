# `blockui` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `blockui`
- **Version**: `26.4-0.0.1`
- **JAR**: `blockui-neoforge-26.4-0.0.1.jar` (`517359` B, SHA-256 `7A9C7A4EDBF2E04B912A992E2957FEBD9C5F600A74EA7FE6E0F4F7D360825508`)
- **Owning Suite**: `Decor-Furniture-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# BlockUI: MC 26.4 port

- **Slug:** `blockui`
- **Upstream repository:** `https://github.com/ldtteam/BlockUI`
- **Branch / commit:** `port/26` @ `bc14ca5688c220f10fc93e7f759cde941fee994b`
- **Licence (LICENSE file at that commit):** GPL-3.0 (GNU General Public License Version 3; the mod metadata says "GPL3")
- **Mod id / version:** `blockui` / `26.4-0.0.1`
- **Dependencies:** none
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `blockui-neoforge-26.4-0.0.1.jar`

## Changes

- Minecraft 26.4, NeoForge `26.4.0.32-beta`; dependency ranges `[26.4,26.5)` and `[26.4,)`.
- GLFW removed: keys, mouse buttons and cursors use `InputConstants` and SDL. `CursorTexture` creates an SDL colour cursor and frees it. `TextField` starts and stops text input when it gains or loses focus.
- `OutOfJarTexture` and `CursorTexture` use the new texture provider API.
- **API change:** the pipeline constants and the pipeline parameters in `UiRenderMacros` are now `GuiPipeline` instead of `RenderPipeline`. The custom pipelines are registered as static pipelines.
- `BlockStatePipRenderer` submits to a `SubmitNodeCollector` and writes fluid quads itself.
- `BOGuiGraphics`: the pose is set after construction, because the vanilla constructor has no pose argument any more; the access transformer has the matching entry.
- Text formatting colours and names, screens, HUD subtitles, config types (`SYNCED`, `LOCAL`), lighting and item sheets moved to the 26.4 API.
- `FakeLevel`, `FakeChunk` and `FakeLevelChunkSection` follow the new `Level` constructor and biome access.

## Removed or degraded

- Items with their own font: item decorations always use the default font, because NeoForge removed `IClientItemExtensions.getFont`.
- `FakeLevel.potionBrewing()`, `fuelValues()` and `getBiomeManager()` are gone, because `Level` no longer has them.
- Not caused by this port: windows hooked into the world were already disabled upstream (`HookScreen.render` throws "need port fix"), and IME pre-edit text is an upstream TODO.

## Build and checks

- `build`: successful, 22 unit tests passed.
- `check_jar.py`: OK. The access transformer was compared with the 26.4 classes: every entry exists. The mod has no mixins.
- Not tested in game.
