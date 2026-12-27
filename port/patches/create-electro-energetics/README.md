# Create Electro Energetics — MC 26.4 Port

- **Mod ID**: `electroenergetics` (upstream `Create-Electro-Energetics` 1.21.1-1.2.0)
- **Version**: `1.2.0-mc26.4`
- **Target Stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`) / Ponder & Flywheel 26.4 / Java `25` (`--release 25`, bytecode major `69`) / Native Vulkan + SDL3
- **Authors / License**: George VI / MIT
- **Optional Compile Dependencies**: `CC-Suite-26.4.jar` (CC:Tweaked compat preserved behind `CCProxy`), `JEI-Suite-26.4.jar`
- **Dependencies (`neoforge.mods.toml`)**: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.11,)`
- **Mixins (`electroenergetics.mixins.json`)**: `compatibilityLevel: "JAVA_25"`, no refmap, 11 common + 5 client mixins (all verified against live MC 26.4 & `Create-Suite-26.4.jar` via `javap -p -s`)

## Verification
- `.\gradlew.bat --no-daemon build`: `BUILD SUCCESSFUL` (Java 25, `--release 25`, major `69`)
- `toolchain\verify_jar.py`: `[PASS] electroenergetics-1.2.0-mc26.4.jar: 599 classes, max_major=69, errors=0, warnings=0`
- `check_jar_links.py`: `rc=0, 613 changed classes, 0 new problems`
- Zero OpenGL / GLFW / `GlStateManager` / `blaze3d/opengl/` / `dev.oalgocraft.port` / placeholder `mod_id` hits in bytecode
- Zero `worldgen/configured_feature/`, `neoforge:false`, or `neoforge:item_exists` hits

## Caveats
- Optional absent-mod integrations disabled/removed to avoid missing dependencies:
  - `sable` (`SubLevelAssemblyHelperMixin`, `compat/ElectricFanBlockEntityMixin`, and `SableCompanion` transforms replaced with identity no-ops)
  - `struts` (`compat/strut_your_stuff/*`)
  - `simulated` (`SimBlocks`/`SimLang`/`SimPartialModels` removed from `AltitudeSensorPanelAttachment`, `VelocitySensorPanelAttachment`, `CEEPanelAttachmentTypes`)
  - `supplementaries` (`BuntingAttachmentType`, `BuntingWireInteractionBehaviour` kept as registered no-ops)
- Disabled 2 client mixins whose MC 26.4 targets were replaced by render-state classes: `ItemInHandRendererMixin` (`FirstPersonHandsAndItemsRenderer`) and `HumanoidModelMixin` (`setupAnim(HumanoidRenderState)`).
- `ElectricalPanelClientTicker.renderHighlightBlock` and `AccumulatorBlock.renderHighlightBlock` are stubbed no-ops pending Vulkan custom block outline migration (`ExtractBlockOutlineRenderStateEvent`).
- `LinemansStickRenderer` drops offhand Banner/ClampMeter preview in first person (only wire damper `CachedBuffers.partial` preview retained) because `Minecraft.getItemRenderer()` was removed.
- `EnergyMeterScreen` / `PanelEnergyMeterScreen` omit the decorative 3D `GuiGameElement` icon render (all controls, digit reels, tooltips, and packet logic intact).
- Dead datagen-only classes removed (`CEERecipeGen`, `CEECompactingRecipeGen`, `CEEMixingRecipeGen`, `CEEMechanicalCraftingRecipeGen`, `CEEGeneratedEntriesProvider`, `CEECriterionTriggerBase`); `.blockstate(...)`/`.model(...)`/`.loot(...)`/`.lang(...)` stripped from `CEEBlocks`/`CEEItems` (all 98 blockstates, 96 block loot tables, 127 item models, and 127 `items/*.json` are pre-generated in `src/main/resources/`).
- Runtime advancement trigger registration is preserved for all 7 builtin triggers via rewritten `SimpleCEETrigger` / `CEEAdvancement` / `CEEAdvancements`.
- Not yet live-booted in Gate 3/4.
