# MC 26.4 / Java 25 / Vulkan — 25-Agent Deep Bug Hunt & Live Verification Report

## Overview
- **Target runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java `25` (`class major <= 69`) / Vulkan `1.4.357`.
- **Swarm wave:** 25 deep audit/fix agents (`bughunt-1`..`bughunt-25`); **24/25** produced verified patch manifests (`9,719` entry replacements + `424` deletes across `183` unique JARs; `bughunt-21` was read-only mixin verification).
- **Suite fusion integrity:** `33` suites, **`531` unique modIds**, **`0` duplicates**, **`maxMajor <= 69`**, **`remEbs = 0`** across all 33/33 suites.

## Headline Fixes Applied & Live-Verified
1. **The End render crash (`simulated` 1.3.2):** Fixed missing `simulated:native/end_sea_shadow.vsh` shader and 28 Vulkan shaders + physics in `create-aeronautics-bundled-26.4-1.3.2.jar`. Live verified in `minecraft:the_end` at `28 FPS` with `end_sea_shadow=0`.
2. **Distant Horizons 3.4.1 x Sable/Veil 4.4.1:** Fixed Veil GLSL unary `++` semicolon drop at root for all shaders + `GpuShaderSource(ResourceManager)` default `"shaders"` + 30 `glsl-processor` fixes in `sable-neoforge-26.4-2.0.7.jar`. Live verified with `GlslNodeList=0`, `BlazeDhFogRenderer=0`, `Unexpected_Renderer_err=0`.
3. **Creative Inventory & Entity Renderers:** Fixed `ratatouille` duplicate Creative Tab stack root cause (`REGISTRATE.defaultCreativeTab(null)`), `steampowered:base` empty tab, `displaydelight` `DisplayConfig.CONFIG` `IConfigSpec -> ModConfigSpec` guard, and `createmechanicalcompanion:targeted_arrow` renderer (`no_renderer: 1 -> 0`). Live verified opening all `22` Creative Inventory pages with `0` crashes.
4. **Datapack & Worldgen Stage-1/Stage-2 Hardening:**
   - `darkerdepths`: `HugeGlowshroomFeature.CODEC` switched from `MapCodec.unit(INSTANCE)` to `MapCodec.unit(HugeGlowshroomFeature::new)` (`Supplier` overload) and `crystal_husk_ore.json` target fixed to `darkerdepths:living_crystal`.
   - `botanypotsmystical`: `MysticalCrop.resolveTagIngredient` avoids calling `HolderSet$Named.size()` on unbound tags during Stage-2 `RegistryDataLoader` (resolving all 142 crop recipes).
   - `create_aeronautics_automated_logistics`, `cr_aero_structures`, `berries_and_cherries`, `createpolymer`: fixed MC 26.4 `loot_table` schema (unregistered WIP block items, `minecraft:dyed_color` integer RGB, and untyped `{min,max}` providers).
5. **Cross-Pack Stability & Java 25 Optimizations:** Fixed `~815/975` null-level `BlockEntity.setRemoved()`, `6,468` MC 26.4 loot tables, `27` GLMs, `142` LMFT tag warnings, `962` `spartanshields` duplicate `shield_patterns.json` entries, `56` mipmap-4 PNGs, `313` removed model loaders, `crowns` scoped `@EventBusSubscriber`, and Java 25 hot-path optimizations across 43 classes.

## Final Live Vulkan 1.4.357 QA (RTX 3070)
- **Server (`136` JARs):** `Done (35.393s)!`, `errors=0`, `RegistryDataLoader=0`.
- **Client (`147` JARs, Vulkan `1.4.357`):** `reloads=1`, `caught=0`, `bnc_err=0`, `invalid_path=0`, `corrupt_img=0`, `fungi_err=0`, `verify_err=0`, `fatal=0`, `no_renderer=0`, `spartanshields_err=0`, `railways_byg_miss=0`.
- **Distant Horizons 3.4.1 x Sable/Veil x SeedGen 0.9.1:** `GlslNodeList=0`, `BlazeDhFogRenderer=0`, `Unexpected_Renderer_err=0`.
- **Dimensions & UI:** Overworld `29 FPS` (`loadedClientChunks=473`, DH LODs visible), The End `28 FPS` (`end_sea_shadow=0`), Creative Inventory `1 / 22` pages (`ratatouille_dup=0`, `0` crashes).
- **In-World `audit_items`:** `73,967` registry items, `277,780` creative stacks, `112,768` audited in `25.3s` — **`missingModelCount=0`**, **`tooltipErrorCount=0`**, **`attributeErrorCount=0`**, **`hoverNameErrorCount=0`**.

## Certified Core JARs & 33 Suites (SHA-256)

| Artifact | Size (bytes) | SHA-256 |
| :--- | ---: | :--- |
| `sable-neoforge-26.4-2.0.7.jar` | `13,006,520` | `E369D2227384E9EF41F1E91578777B59C05E2E3C52DF4FB53123D2EA3A7161C9` |
| `create-aeronautics-bundled-26.4-1.3.2.jar` | `33,580,701` | `9BB9CE6D62F1A03F7389279B03EAA70120E6DD4E3B69156CE3678D0A6BDBA554` |
| `AE2-Suite-26.4.jar` | `53,097,773` | `50AFB9A27DE6477D25D4967A99F447F7B925E00BA25413CEEBE81146B982F22A` |
| `Aero-Sable-Addons-Suite-26.4.jar` | `24,990,617` | `BA1F25E08F413504E7DF894601968755621031C55C4CF7B8CA8E9FB23E2CFC95` |
| `Biomes-R5-Suite-26.4.jar` | `161,462,970` | `3F36C8542F8516D999F59BC3C8F808B557C64D38C1C091290E9DBE5008C737D9` |
| `C1-LowCode-Compat-Suite-26.4.jar` | `921,843` | `4159F69C0275B5B834D0B6E21E2943164C28C7FA626846379C01949538F8F2FB` |
| `ClientQoL-Suite-26.4.jar` | `3,233,612` | `0E6591012F0C8F6DD662935D9CC716152E8BADE6A442A5F2F3C0FAAE3CA8E2FA` |
| `Combat-Weapons-R5-Suite-26.4.jar` | `27,399,468` | `033F7AA3B5FE8F6E4CD6D6E85F1FC59DF6D4BC59D0B715D781E88F794899B0BB` |
| `Create-C1-Addons-Suite-26.4.jar` | `90,449,521` | `4944F14817D4AFD29C339C01947D3964524CDB8A97B7E13C0C516F125A276F0A` |
| `Create-C1-Overrides-Suite-26.4.jar` | `6,799,843` | `D08D9F33538BF36BE882D78C4F5B068227139097E0CB391ABCF8A6E78BCF6ED3` |
| `Create-Kotlin-C1-Suite-26.4.jar` | `5,320,965` | `E2C23B73721A2CBEB823B2CA934D80F20A0143BD5E2D45169E19F057FA4948D5` |
| `Create-Suite-26.4.jar` | `110,057,451` | `41F304CF6CA34ACB93D9481A5FA9123D70009C17F566EF5CA2937240120CAADF` |
| `Curios-Suite-26.4.jar` | `1,560,772` | `258E3CD5035BCAFC854FBAC273FE7D7ACD97FDC5ED7C897520B1C6194834AD8C` |
| `Darkhax-Suite-26.4.jar` | `3,852,936` | `E7AAA416E5C502827E1CBB0FB6BEA43036748426C92A182B3FEE93B5F8204733` |
| `Decor-Furniture-R5-Suite-26.4.jar` | `21,235,386` | `AC98CAB1157753FD8955FFEC9B2DEBEA42985950D0EABE65E322918FAAF08383` |
| `EnderIO-Suite-26.4.jar` | `6,484,628` | `5C8644D3D1B64C230951C956C248943698FAA851314EF0CCD9788E16F8E2C89C` |
| `FTB-Suite-26.4.jar` | `3,727,627` | `A9C717DE25B260AAE1D63948398B499911EFB2C05EC3ED8B1A7F26AB3C3606EE` |
| `FarmersDelight-Suite-26.4.jar` | `48,214,133` | `67B2039A57C639664D6B5D252504605651E44FCDD50B6267526C2194CEB722B4` |
| `Fuzs-Suite-26.4.jar` | `2,532,128` | `3D48CD2C79F499CB9F9138084C0A3F7A2F34690939535B87BD443C2B66C20AA3` |
| `ImmersiveEngineering-Suite-26.4.jar` | `30,414,934` | `5372851A3A47AE663E2CE2CB145E10CC44CE36482A6FF39147B7755231EFB4A5` |
| `ImmersiveVehicles-Suite-26.4.jar` | `355,421,776` | `A60A54653CCDAA27652B52F6E9221AECD2CE6FDB5891718F943F354DC29AAD27` |
| `JEI-Suite-26.4.jar` | `8,536,789` | `52A0B2F8F021573B7DC17F93859B6598E82625F6D7A0FBC0D2672E0DFE1953B1` |
| `KotlinAddons-Suite-26.4.jar` | `13,704,805` | `7D2471C1B86E791B0BC898B856FCD5B4DB2725AA27A2C29F93B1E13C9CF2D528` |
| `Macaws-Suite-26.4.jar` | `33,374,962` | `536EEF0D760A4D00142EFC870D446E137212454F313C09F76DF423E0FBF4B56D` |
| `Mekanism-Suite-26.4.jar` | `25,108,737` | `324427DD4B279BA30E04F2A72D86301F04D4C2E1A7C92EF4487073B033FB72A0` |
| `MobOverhaul-R5-Suite-26.4.jar` | `46,954,004` | `057F48E6DA2D5BEA107473064754F414698775C1D9A714FB46ACA64A62214D52` |
| `ProductiveBees-Suite-26.4.jar` | `5,574,803` | `16EA810DFA9FB9A1D9BC2A8AC5DE35CB7D10545DF7B5A308C16BC480C55D1864` |
| `QoL-Bundle-26.4.jar` | `20,782,096` | `5BA31DE5658E9ACFAF508EACDC5034BCFA4A6B0EC41EDF4C8F57FD11B61DEFA5` |
| `Quark-Suite-26.4.jar` | `14,869,176` | `2E6C5C2DF91CA3A5237FCF18F542F8BF323F15264C23D0A944D499C080507265` |
| `R5-LowCode-Compat-Suite-26.4.jar` | `108,181` | `A5F97203B60F88AE5CFDC27C3C2DDC940B796A3218D8D4F82B0A0F8E80D6FE81` |
| `RefurbishedFurniture-Suite-26.4.jar` | `6,710,197` | `52864C72D7E617B806C9D5F59A93CC9E82A399B1728527BE6E6641305F299BFB` |
| `Security-Suite-26.4.jar` | `5,782,485` | `FDDD57D46E4D2BBA6FFC36D770DF4CDD5B466E8EF9B10A3E3F618672DA90C170` |
| `TaCZ-Suite-26.4.jar` | `203,421,345` | `4C0A0D39265755F5203A5C6F30EF997CC21CC3972F8A8F7A50EEAFD41328F08C` |
| `Titanium-Suite-26.4.jar` | `6,219,034` | `752F1F538F86CA8C77D418507464E4602FFB6A142905756DE5B49BCF03BED5E0` |
| `Worldgen-Suite-26.4.jar` | `86,083,494` | `DB7D8A511FB26A7312B1944EFC07E8A80E90505512CA8E58FDD3C44E90D929FD` |
