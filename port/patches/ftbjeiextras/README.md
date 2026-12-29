# FTB JEI Extras (`ftbjeiextras`) — MC 26.4 Port & Audit Notes

- **Target:** Minecraft 26.4 / NeoForge `26.4.0.32-beta` / Temurin JDK 25 / native Vulkan
- **Parent Suite:** `FTB-Suite-26.4.jar` (`ftblibrary`, `ftbteams`, `ftbquests`, `ftbxmodcompat`)
- **Upstream Base:** `FTBTeam/FTB-JEI-Extras` `main` / tag `v21.1.7` (`903b1422fd`, no upstream MC 26.1-26.4 branch or release exists)
- **Output Version:** `26.4.0` (`modId = "ftbjeiextras"`)
- **Artifact Size / SHA-256 / MD5:** `22,384` B | `def5d798288514f481504dda002faba08461326c517586a4f307ee40180357d4` | `3d55586dbeddd3f95bdba8eb7fbc5079`

## Audit Findings (1.21.1 `v21.1.7` vs Prior 2-Class Stub vs MC 26.4 Suites)

1. **Prior 2-class stub (`3,784` B) was incomplete:**
   - Dropped `IConditionalModPlugin`, `ExtendedAePlugin`, the three ExtendedAE recipe categories, `GlodiumHelpers`, `MinecraftHelpers`, and 20 of 21 `IModPlugin` delegation hooks on `ExtendedPluginLoader`.
   - Declared `jei` as `type = "required"` (`loaderVersion = "[1,)"`), mismatched with `FTB-Suite-26.4.jar` (`loaderVersion = "[4,)"`, `jei` `type = "optional"`).
2. **ExtendedAE native MC 26.4 JEI integration:**
   - `AE2-Suite-26.4.jar` ships ExtendedAE's native `@JeiPlugin` (`com.glodblock.github.extendedae.xmod.jei.JEIPlugin`), registering `CrystalAssemblerCategory`, `CircuitCutterCategory`, `CrystalFixerCategory`, `PulverizerCategory`, all recipes, `ENTRO_CRYSTAL`/`ENTRO_SEED` info, and `EX_CHARGER` catalyst (`EX_INSCRIBER` no longer exists in ExtendedAE 26.4).
   - Registering duplicate `IRecipeType` UIDs in JEI `32.4.0.8` throws `IllegalArgumentException` inside `RecipeCategoryRegistration.addRecipeCategories`.
3. **Genetics Resequenced scope:**
   - `geneticsresequenced` is absent from both the source modpack and MC 26.4 target suites; its conditional plugin is omitted to avoid unresolvable bytecode references while keeping `IConditionalModPlugin` and `ExtendedPluginLoader.registerPlugin(...)` extensible.

## Port Changes (`11` Classes, Pure Java 25 / MC 26.4 / JEI `32.4.0.8`)

- **`FTBJeiExtras`:** Migrated `ResourceLocation` -> `net.minecraft.resources.Identifier`; zero client imports for dedicated-server safety.
- **`loader.IConditionalModPlugin` & `loader.ExtendedPluginLoader` (`@JeiPlugin`):** Restored full conditional plugin API and delegated all 21 JEI `32.4.0.8` `IModPlugin` hooks (plus programmatic `registerPlugin(IConditionalModPlugin)`). Uses classload-safe reflection gating so `ExtendedAePlugin` is never loaded when `extendedae` is absent and automatically yields when `com.glodblock.github.extendedae.xmod.jei.JEIPlugin` is present.
- **`extendedae.ExtendedAePlugin` + Categories (`AssemblerRecipeCategory`, `CircuitCutterRecipeCategory`, `CrystalFixerRecipeCategory`):** Ported cleanly to MC 26.4 / JEI `32.4.0.8` (`AbstractRecipeCategory`, `IRecipeType.create`, `AppEngClient.getRecipeMapForType`, `GuiGraphicsExtractor` + JOML `Matrix3x2fStack`, `ItemStackTemplate`, `RecipeIngredientRole.INPUT`, `addCraftingStation`, `addIngredientInfo`), acting as a zero-conflict fallback when ExtendedAE's native JEI plugin is absent.
- **`modspecific.GlodiumHelpers` & `modspecific.MinecraftHelpers`:** Migrated to MC 26.4 `SlotDisplay` resolution via `IRecipeSlotBuilder.getContextMap()` and `FluidStackContentsFactory.INSTANCE` (zero OpenGL / zero internal GuideME coupling).
- **`META-INF/neoforge.mods.toml` & `pack.mcmeta`:** Aligned with `FTB-Suite-26.4.jar` (`modLoader = "javafml"`, `loaderVersion = "[4,)"`, `neoforge = "[26.4.0.32-beta,27)"`, `minecraft = "[26.4,27)"`, `jei = optional "[32.4,)"` `AFTER` `BOTH`; MC 26.4 `min_format: [104, 0]`, `max_format: [129, 0]`).

## Verification

- `verify_patched_jar.py`: PASS (`11` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- `javap -v -p`: PASS on `11/11` classes (`@Mod("ftbjeiextras")` and `@JeiPlugin` verified).
- Temurin 25 `-Xverify:all`: `11/11` PASS (full MC 26.4 + NeoForge + `FTB-Suite` + `JEI-Suite` + `AE2-Suite`), `5/5` PASS without `AE2-Suite`, `1/1` PASS for `@Mod` entry without `JEI-Suite`/`AE2-Suite` (dedicated-server safe), plus native-plugin guard behavioral smoke PASS (`true` with `AE2-Suite`, `false` without).
- Dry-run `merge_mod_jars.py --strict-collisions` atop `FTB-Suite-26.4.jar`: PASS (`5` mods, `0` split packages, `0` resource collisions, `0` warnings; fused JAR passes `verify_patched_jar.py`).
