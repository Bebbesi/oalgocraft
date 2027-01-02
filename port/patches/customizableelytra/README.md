# Customizable Elytra — MC 26.4 Port

- **Slug:** `customizableelytra`
- **Upstream repo:** `https://github.com/Hidoni/CustomizableElytra`
- **Branch / Commit:** `26.3` @ `02e5114e67`
- **License:** MIT (`LICENSE` at that commit)
- **Mod id / version:** `customizableelytra` `2.2.10`
- **Dependencies:** minecraft `[26.4,26.5)`, neoforge `[26.4,)`
- **Outcome:** Built. Not tested in game.
- **Built jar:** `customizableelytra-neoforge-2.2.10+26.4.jar` (198,727 bytes)
- **Build environment:** Temurin JDK 25, Gradle wrapper, NeoForge `26.4.0.32-beta`, NeoForm `26.4-1`, ModDevGradle `2.0.150`
- **Result:** `:NeoForge:build` succeeded. `check_jar.py`: OK (52 classes, class major 69, no OpenGL/GLFW/`GlStateManager`/Fabric references). All 10 mixins were checked statically against the 26.4 bytecode (targets, injection points, accessors, shadows): no problems.
- **Summary of changes:**
  1. Build files: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`; only the `Common` and `NeoForge` projects are included in the build.
  2. `WingsLayerMixin`: `EquipmentLayerRenderer.renderLayers` now returns the next submit order (`int`), so the redirect target and handler return `int`. With the old descriptor the mixin compiled but would have failed to apply at runtime.
  3. `CustomizableElytraLayerHelper`: returns the next submit order as well; `DyeColor.getTextureDiffuseColor()` is gone, replaced with `CommonColors.TEXTURE_TINT_COLORS` (also in `ElytraWingItem`).
  4. `TextureUtils`: `AbstractTexture`/`DynamicTexture`/`SimpleTexture` were replaced by texture providers. The greyscale copy is built with `TextureResources` and registered through `ExternalTextureProvider`, and the source image is now closed.
  5. New `SkinTextureDownloaderMixin`: downloaded capes and elytra textures no longer keep their pixels in memory, so their local cache file is remembered and used for the greyscale copy.
  6. `NeoForgeEventHelper`: item tint sources and select item model properties are now real client registries, registered with `RegisterEvent`.
  7. `NeoForgeRegistryHelper`: `DeferredHolder.getKey()` -> `unwrapKey()`.

## Removed or degraded

- Cape textures that another mod registers only in memory (not a resource, not a vanilla download) cannot be read back; on a dyed or bannered wing they are tinted without the greyscale step.
- The Fabric and Forge projects of the upstream repository are not part of this port.
