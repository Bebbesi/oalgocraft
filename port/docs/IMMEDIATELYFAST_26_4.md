# ImmediatelyFast (MC 26.4 / NeoForge)

- **Upstream Repository:** `https://github.com/RaphiMC/ImmediatelyFast` (branch `26.4`, commit `1c7a1d304fa38e7840e4697f4b578d84927cb015`)
- **Version:** `1.18.1-SNAPSHOT+26.4`
- **License:** `LGPL-3.0-or-later` (standalone client-only JAR, unmodified upstream build)
- **Staged Artifact:** `ImmediatelyFast-NeoForge-26.4.jar` (`115,682` bytes, `SHA-256: F7FDE80ED63EDAE17E8E7E5ED95229FB3BB1DC1C502B08CE8F4CA8E515960B6C`)

## Build Recipe

```powershell
git clone --depth 1 --branch 26.4 https://github.com/RaphiMC/ImmediatelyFast.git
cd ImmediatelyFast
$env:JAVA_HOME = '<JDK 25 home>'
.\gradlew.bat :neoforge:build --no-daemon
# Output: neoforge/build/libs/ImmediatelyFast-NeoForge-1.18.1-SNAPSHOT+26.4.jar
```

## MC 26.4 Native Vulkan + Sodium + Iris Compatibility

- **Backend-agnostic RenderPearl optimizations (active on Native Vulkan):**
  - `fast_gui_layer_lookup` (`ScreenRectangleQuadTree` + `SpatialArrayList` on `GuiRenderState.hasIntersection`)
  - `fast_text_lookup` (`TextFeatureRenderer$GlyphRenderer` last `(RenderType, VertexConsumer)` cache)
  - `enhanced_batching` (`RenderTypeFeatureRenderer$Group` reorderability + built-in Iris compat `MixinIris_OuterWrappedRenderType`)
  - `batch_animated_item_updates` (`AnimatedItemAtlas` on `GuiRenderer`)
  - `font_atlas_resizing` (`1024x1024`), `map_atlas_generation` (`2048x2048`), `skip_text_translucency_sorting`
- **OpenGL-only paths:** `avoid_redundant_framebuffer_switching` and `fix_slow_buffer_upload_on_apple_gpu` are gated on `backendName.equals("OpenGL")` (no-op on Native Vulkan).
- **Iris safety:** `experimental_sign_text_buffering` is `false` in `config/immediatelyfast.json` (and auto-disabled by `ImmediatelyFast.earlyInit()` when Iris is present).
- **Client-only:** Never stage into dedicated server `mods/`.
