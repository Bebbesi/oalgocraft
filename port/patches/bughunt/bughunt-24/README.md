# bughunt-24 — Global Translation, Tooltip & Creative Tab Audit Patches

Isolated patch staging directory for OalgoCraft (MC `26.4` / NeoForge `26.4.0.32-beta` / Java 25 `major<=69` / native Vulkan `RenderPearl`, `0` GL).

Audit executed across all **261** C1+R4+R5 JARs and **31** fused suites on assigned host `<worker-host>` (`<lan-ip>`; remote scratch cleaned up).

## Summary of Staged Fixes (`42` target JARs: `19` `.class` + `38` `.json` = `57` files)

### 1. CreativeModeTab Duplicate & Empty-Tab Fixes (`5` `.class` patches)
- **`appliedcreate-1.1.8-mc26.4.jar`** (`AppliedCreate.class`): Chained `REGISTRATE.defaultCreativeTab((ResourceKey) null)` in `<clinit>` to eliminate `CreativeModeTabs.SEARCH` duplicates across all AppliedCreate items.
- **`createcobblestone-1.5.1-mc26.4.jar`** (`CreateCobblestoneNeoForge.class`): Chained `REGISTRATE.defaultCreativeTab((ResourceKey) null)` in `<clinit>` to eliminate `mechanical_generator` duplicates in `SEARCH`.
- **`create_security-2.01-mc26.4.jar`** (`CreateSecurity.class`): Chained `REGISTRATE.defaultCreativeTab((ResourceKey) null)` in `<clinit>` so Registrate stops duplicating all 8 items already populated by `CreativeTabMixin`.
- **`create_jetpack-5.2.1-mc26.4.jar`** (`CJContent.class`): Chained `REGISTRATE.defaultCreativeTab((ResourceKey) null)` in `<clinit>` to prevent internal `jetpack_placeable` / `netherite_jetpack_placeable` dummy items from leaking into `SEARCH`.
- **`steampowered-3.2.1-mc26.4.jar`** (`SPTabs.class`): Fixed **100% empty** `steampowered:base` Creative Tab by calling `SteamPowered.REGISTRATE.defaultCreativeTab(SP_BASE_TAB.key())` in `SPTabs.register`.

### 2. Unguarded `ConfigValue.get()` in Tooltips, Goggles, Screens & Tabs (`14` `.class` patches)
Guarded `ModConfigSpec$*Value.get()` reads with `<SPEC>.isLoaded() ? val.get() : val.getDefault()` across:
- **`SYNCED` (server-synced, unloaded outside active world) configs:**
  - `ae2growthtiers-26.4-2.3.0.jar` (`GrowthAcceleratorConfig.class` — 21 getters used by `TieredItem.appendHoverText` & `GrowthAcceleratorScreen`)
  - `appliedcreate-1.1.8-mc26.4.jar` (`MEGearboxBlockEntity$Companion.class`, `KineticEnergyAcceptorBlockEntity$Companion.class` — used by `MEGearboxScreen` & Create `KineticStats` `ItemTooltipEvent`)
  - `createfactorycontroller-1.3.0-mc26.4.jar` (`ServerConfig.class` — 6 getters used by `ConfigureRecipeScreen` & `FactoryControllerScreen`)
  - `securitycraft-26.4-1.10.2.1-beta1.jar` (`UniversalBlockRemoverItem.class` — `appendHoverText` & `onItemUseFirst`; `FrameFeedHandler` left to `bughunt-8`)
  - `createsolar-1.2.2-mc26.4.jar` (`SolarPanelBlockEntity.class` — `addToGoggleTooltip`)
  - `immersive_mechanical-26.4-0.0.0-pre6.jar` (`GreenHouseFertilizerInfoArea.class` — `fillTooltipOverArea` reading `IEServerConfig.CONFIG_SPEC`)
- **Defensive tooltip / creative-tab `LOCAL` config guards:**
  - `steampowered-3.2.1-mc26.4.jar` (`SteamPoweredClient.onItemTooltip`)
  - `recursiveae2patternprovider-26.4-1.1.3.jar` (`Config.class` + `TooltipHandler.onItemTooltip`)
  - `darkerdepths-neoforge-26.4-2.1.6.jar` (`PlayerEvents.onItemTooltip`)
  - `displaydelight-neoforge-26.4-1.7.0.jar` (`DisplayDelight` creative tab lambda; `ItemMixin` left to `bughunt-12`)
  - `spartan_weaponry_unofficial-1.0.9-26.4.jar` (`WeaponOilConfig.isEnabled`, `DynamiteItem.appendHoverText`; `HeavyCrossbowItem` left to `bughunt-10`)

### 3. Translations (`en_us.json` + `it_it.json`), Format Specifiers & `sounds.json` (`38` `.json` patches)
- **Wiped `en_us.json` restorations (dropped during Registrate datagen, intact in sibling locales/source):**
  - `create_security-2.01-mc26.4.jar`: Fixed Cyrillic `с` (`U+0441`) typo in `assets/create_security/sounds.json` (`сreate_security.subtitles.inscribe` -> `create_security.subtitles.inscribe`) + restored **37** GUI, tooltip, subtitle, and Ponder keys.
  - `createatomic-1.3.2-mc26.4.jar`: Restored **103** reactor/rod/sensor/RTG/RHG/turbine tooltip, goggle, message, display source, effect, and Ponder keys.
  - `crowns-26.4-2.2.5.jar`: Restored **59** Ponder, display source, death message, unit symbol, subtitle, and nucleus keys.
  - `create-more-girder-26.4-2.3.0.jar`: Restored **13** copycat strut/bracket tooltip & placement message keys.
- **Broken `%` format specifiers & arg mismatches (`TranslatableFormatException` / `I18n` `"Format error: ..."`):**
  - `creatingspace-1.7.23-mc26.4.jar`: Fixed invalid `%i mb` / `%iN` -> `%s mb` / `%sN`, fixed `max_isp` 0-arg `.append(maxISP)` mismatch, added `container.my_item_menu`.
  - `solarpunk-2.2.1-mc26.4.jar`: Escaped `_10%_` -> `_10%%_` (fixed literal `"Format error: ..."` rendered by Create `ItemDescription` via `I18n.get`).
  - `create_flight_control`, `create_things_and_misc`, `ae2growthtiers` (`en_us` + `it_it`), `er2create` (`en_us` + `it_it`), `morepropulsion`, `brewinandchewin`, `darkerdepths`, `extradelight`, `hearthandharvest`, `legendary_monsters`, `pizzadelight`, `simplyswords`, `spartanshields`, `structurize`: escaped all unescaped/trailing `%` -> `%%` (intentionally leaving `create_sa` `item_desc.jetpack.desc2` untouched since `JetpackItem` calls `.replace("%", ...)`).
- **Locale parity, duplicate JSON keys & remaining missing keys:**
  - `securitycraft` (`it_it.json`): fixed `death.attack.securitycraft.taser` missing `%2$s` attacker placeholder.
  - `er2create`, `hostileneuralnetworks`: removed duplicate `_comment` JSON keys (`refurbished_furniture` `en_us.json` left to `bughunt-9`).
  - Added verified missing code/keybind/subtitle/death keys across `legendary_monsters`, `spartanshields`, `spartan_weaponry_unofficial`, `simplyswords`, `extradelight`, `lrtactical`, `hostileneuralnetworks`, `createmetalogistics`, `powergrid` (`en_us` + `it_it`), `create_radar`, `aeronautics_curios_compat`, `sable`, `framework`, `er2create` (`en_us` + `it_it`), `dndecor`, `hybrid_aquatic`, `tacz_tactical_breaching`, and `immersive_mechanical` (`enderscape` `en_us.json` left to `bughunt-7`).

## Verification
- **Bytecode (`.class`):** All `19/19` classes verified via OW2 ASM 9.11 `CheckClassAdapter` + `BasicVerifier`, `javap -v` (`major version == 69 <= 69`, `0` GL/GLFW/`GlStateManager` references), and `java -Xverify:all` (including live unloaded-config runtime tests on `GrowthAcceleratorConfig` and `ServerConfig`).
- **JSON (`.json`):** All `38/38` JSON files + `patch_manifest.json` verified via `json.load`, zero duplicate keys, MC 26.4 `TranslatableContents` format parser (`0` errors), and `en_us`/`it_it` placeholder parity.
- **Zero Collisions:** Automated cross-check verified `0` overlapping file paths against all sibling `out/patches/bughunt/*` directories.
