# chemica (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

- **JAR:** `out/jars/chemica-0.7.2-mc26.4.jar` (`828,339` B)
- **SHA-256:** `B7DB3B2FA62248659E1C3995062A6F1AB5057DD547A7B245BB2315ADB6DB2825`
- **Bytecode:** 21 classes, max major `69` (`--release 25`)
- **Verification:** `verify_jar.py` static PASS (`21 classes, max_major=69, errors=0, warnings=0`; all 20 `check_jar_links.py` lines are purely `com/drmangotea/tfmg/*` from `out/jars/tfmg-1.3.3a-community-mc26.4.jar`). Zero nested stale `rutile-1.21.1-2.1.3.jar` — depends on standalone `out/jars/rutile-2.1.3-mc26.4.jar`.

## Key Changes
- **Build & Deps:** Ported from `sources/chemica/repo/` on `port_template` (Gradle 9.9.4, MDG 2.0.150, Java 25), wired `compileOnly` to `Create-Suite-26.4`, `Registrate-MC26.4-1.6.0+nknown`, `tfmg-1.3.3a-community-mc26.4`, and standalone `rutile-2.1.3-mc26.4`. Removed stale JiJ `rutile-1.21.1-2.1.3.jar`, empty `chemica.mixins.json`, and datagen-only `META-INF/accesstransformer.cfg`.
- **Datagen Cleanup:** Dropped 24 pure-datagen Java classes (`worldgen/**`, `data/recipes/**`, `ChemicaDataGenerators`, `Chemica*Provider`, `ChemicaRegistrateTags`); kept runtime `ChemicaTags` and `ChemMaterial`. Removed `ChemicaDataGenerators` listeners from `Chemica.java`.
- **MC 26.4 / Create 6.0.11 / TFMG 1.3.3a API:**
  - `ResourceLocation` -> `Identifier`; Catnip `api.lang.Lang`/`LangBuilder`, `api.client.lang.FontHelper`, `api.client.gui.element.ScreenElement`, `api.theme.Color`; Ponder `api.client.PonderPalette`; `NumberFormat` replacing `LangNumberFormat`.
  - `ChemicaFluids` / `ChemicaRegistrate`: removed `TransparentTintedFluidType` (`RenderSystem.setShaderFog*` GL calls) and TFMG 1.21 `AcidFluidType`/`GasFluidType`; migrated all liquid/acid/molten/fuel fluids to `REGISTRATE.standardFluid(name)` (`BaseFlowingFluid`) and gases to `TFMGRegistrate.gasFluid(name, color)` (`VirtualFluid`).
  - `ChemicaBlocks`: replaced `Tags.Blocks.*` with `createCommonBlockTag(...)`, removed `.loot(...)` datagen lambdas (bundled loot tables already present).
  - `ChemicaItems`: removed `.recipe(...)`/`.model(...)` datagen calls and simplified `cylinder(...)` builder.
  - `ChemicaGuiTextures`: migrated to `GuiGraphicsExtractor` + `net.minecraft.client.gui.GuiPipeline.TEXTURED` (zero `RenderSystem`).
- **Resources & Data:** Merged `src/generated/resources` into `src/main/resources`; generated 232 `assets/chemica/items/*.json`; normalized 244 data JSONs (BOM stripped, flat string recipe ingredients, `recipe_unlocked` `recipes` array, `neoforge:registered`); updated `pack.mcmeta` (`[104,0]..[129,0]`) and `neoforge.mods.toml` (explicit required deps on `create`, `tfmg`, and standalone `rutile`).
