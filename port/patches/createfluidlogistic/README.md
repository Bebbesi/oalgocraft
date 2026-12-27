# Create FluidLogistics — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `fluidlogistics`
- **Display Name**: `Create FluidLogistics`
- **Version**: `1.3.3-mc26.4` (upstream `1.3.3`, MC 1.21.1 / NeoForge 21.1.219)
- **License**: `BSD-3-Clause`
- **Author**: `Yision`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11` (`Create-Suite-26.4.jar`, includes `create_dragons_plus 1.11.9` & `create_enchantment_industry 2.5.4b`), Registrate `1.6.0`, JEI `32.4.0.8`, Jade `26.4.1`, CC:Tweaked `1.122.0`, Java `25` (`--release 25`, class major `69`), Vulkan + SDL3.

## Artifact

- **JAR**: `out/jars/fluidlogistics-1.3.3-mc26.4.jar`
- **Size**: `2,877,712` bytes (`1,650` entries, `713` classes)
- **Bytecode**: `max_major=69` (Java 25)
- **SHA-256**: `57154B1AB54BC4C8170890C86ECD201B0CB53B6604F562E8F126BE137C42F5FE`

## Verification

```
[PASS] fluidlogistics-1.3.3-mc26.4.jar: 713 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  713 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
```

Additional static audits:
- Zero `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, `blaze3d/opengl/`, `dev/oalgocraft/port`, `helloworld`, `createfluidlogistic` placeholder, or `.cache/` entries in the JAR.
- `fluidlogistics.mixins.json`: `JAVA_25`, no refmap, `30` common + `23` client mixins (`53/53` present as `.class` in JAR; all targets/descriptors audited via `javap -c -p -s` against live `Create-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, and MC 26.4).
- `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`.
- Removed obsolete `data/neoforge/loot_modifiers/global_loot_modifiers.json` (retaining `data/fluidlogistics/loot_modifiers/factory_gauge_drops.json`).
- Zero legacy `worldgen/configured_feature/`, `neoforge:false`, or `neoforge:item_exists` entries.

## Dependencies (`META-INF/neoforge.mods.toml`)

- Required: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.11,)` (`AFTER`)
- Optional: `jei [19.0.0,)` (`CLIENT`), `jade [26.0.0,)`, `create_enchantment_industry [2.3.1,)`, `create_dragons_plus [1.10.0,)`

## Caveats

- **EMI compat excluded** (`com/yision/fluidlogistics/compat/emi/**`): EMI is absent from the MC 26.4 suite; no external code references `compat.emi`.
- **`CopperBucketModel`**: compile-safe placeholder pending MC 26.4 data-driven `items/copper_bucket.json` if dynamic fluid-bucket retexturing is desired (`CopperBucketColor` implements `ItemTintSource` and `CopperBucketSpriteSource` exposes `CODEC`, registered via `ClientRegistries`).
- **`FluidProxyItemRenderer`**: ported to `SpecialModelRenderer<FluidStack>`; `Item.initializeClient` / `BlockEntityWithoutLevelRenderer` were removed in MC 26.4.
- **`SnowGolemFreezerBlockEntity.tick()`**: keeps pre-existing `if (level.isClientSide())` guards around `VisualizationManager.supportsVisualization` and `SnowGolemFreezerRenderer.tickHeadAnimation`.
- **`FluidSchematicGuiGraphics`**: accesses private `GuiGraphicsExtractor.guiRenderState` via cached reflection (unobfuscated in MC 26.4).
- **Jade `usePickedResult`**: removed in Jade 26.4.1 (`FluidLogisticsJadePlugin`).
- **`AllBlocks` / `AllBlockEntities` / `AllMenuTypes`**: contain only double-supplier lambda bootstrap constants (`CreateRegistrate.blockModel`, `.renderer(() -> ...)`, `MenuBuilder` screen lambda), matching Create 6.0.11 itself.
- **Not yet live-booted in Gate 3/4** (build + upgraded `verify_jar.py` + bytecode/mixin audits passed).
