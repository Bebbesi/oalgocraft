# Create: Gunsmithing (`cgs`) — MC 26.4 Port

- **Mod ID**: `cgs`
- **Display Name**: `Create: Gunsmithing`
- **Upstream Version**: `1.4.9` (`create-gunsmithing-1.21.1-1.4.9.jar`)
- **Ported Version**: `1.4.9-mc26.4`
- **Group**: `com.nukateam`
- **License**: `All Rights Reserved`
- **Authors**: `Jetug, Dayton, melox`
- **Credits**: `Alessandra15204 - Italian localisation`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / NTGL `3.1.8` / GeckoLib `5.6-alpha-1` / Java `25` (`--release 25`, bytecode major `69`) / Vulkan

## Deliverable

- **JAR**: `i:\Desktop\oalgo 25.12.2026\out\jars\cgs-1.4.9-mc26.4.jar`
- **Size**: `1,771,461` bytes
- **SHA-256**: `0AD0E4B4C6A8B3E4E45564606FD55F439BF181A33C9391D44BD93AF79530B6A5`

## Verification

`python "i:\Desktop\oalgo 25.12.2026\toolchain\verify_jar.py" out\jars\cgs-1.4.9-mc26.4.jar`:

```text
[PASS] cgs-1.4.9-mc26.4.jar: 100 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  100 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
```

Bytecode hygiene audit:
- `100` classes, `max_major=69`
- Zero `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, `dev/oalgocraft/port`, `software/bernie/geckolib`, or `helloworld` references
- Zero `net/minecraft/client/` leaks in common classes (`CgsGunItem`, `HammerItem`, `LauncherItem` delegate client checks to `ClientUtils`)
- Removed stale SRG `META-INF/accesstransformer.cfg` (`m_6055_`) and excluded datagen `.cache/`

## Dependencies (`META-INF/neoforge.mods.toml`)

- `neoforge` `[26.4.0.32-beta,)` (required)
- `minecraft` `[26.4,26.5)` (required)
- `ntgl` `[3.1.8,)` (required, `AFTER`) — provides `com.nukateam.ntgl`, `chassis_core`, `geo`
- `create` `[6.0.11,)` (required, `AFTER`)
- Note: `ntgl` transitively requires `geckolib` `[5.0,)` (`GeckoLib-Suite-26.4.jar`, package `com.geckolib.*`)

## Caveats / Notes

- `cgs.mixin.json` is empty upstream (`server: []`, `mixins: []`, `client: []`); updated to `compatibilityLevel: "JAVA_25"` with no refmap.
- Unused datagen classes (`common/datagen/{Data*,providers,util}`) and unused worldgen bootstrap classes (`common/faundation/worldgen/**`) are excluded from compilation; all generated assets (`82` `items/*.json`, models, textures, sounds) and data (`95` recipes, `50` advancements, `7` loot tables, `9` weapons, `4` worldgen JSONs) remain packaged in the JAR.
- `CgsAmmoHolders.getBurnTime(ItemStack)` uses a static vanilla/CGS fuel lookup table (lava bucket/tank, coal/charcoal/block, blaze rod, dried kelp block, stick, burnable logs/planks/wooden slabs/stairs/fences/saplings) because MC 26.4 removed `ItemStack.getBurnTime(RecipeType)`.
- `CgsItems.GUANO` uses `BlockItem` (instead of removed `ItemNameBlockItem`).
- `CgsComponents.COCK` keeps upstream's `Ntgl.MOD_ID` (`ntgl`) registry namespace for compatibility with existing data.
- `ClientEventHandler` registers entity renderers and `BLUE_FLAME` particle provider via NeoForge 26.4 `DependentDeferredRegister` initialized from the client-only `@Mod(value = Gunsmithing.MOD_ID, dist = Dist.CLIENT)` class `CgsClient`.
- Worldgen updated for MC 26.4: moved `data/cgs/worldgen/configured_feature/{lead_ore,sulfur_ore}.json` -> `data/cgs/worldgen/feature/`, flattened legacy `{"Name": "..."}` BlockState objects to plain strings, and flattened the `minecraft:ore` `"config"` wrapper.
