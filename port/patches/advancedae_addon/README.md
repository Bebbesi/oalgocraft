# AdvancedAE Addon — MC 26.4 Port Notes

- **Mod ID:** `advancedae_addon` (`AdvancedAE Addon`)
- **Version:** `26.4.0` (MIT License, upstream author `DancingSnow`)
- **Target Runtime:** Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Temurin JDK `25` (`major=69`, `JAVA_25`) · Native Vulkan (`0` OpenGL references)
- **Target Parent Suite:** `AE2-Suite-26.4.jar` (`ae2` `26.4.0-homebaked` + `advanced_ae` `26.4.0`)

## Upstream & Port Changes

1. **Upstream Base:** Ported cleanly from upstream MIT source `DancingSnow0517/AdvancedAE-Addon` (`26.1` branch, commit `6e23a221` / `v26.1.0`, matching KTA `advancedae_addon-21.1.0.jar` functionality: AE2 Crafting Card support on Advanced AE's Quantum Crafter).
2. **MC 26.4 / NeoForge 26.4 Recompilation (Temurin JDK 25 `--release 25`):**
   - Compiled directly against MC `26.4` (`Level.isClientSide()`, `ValueInput` / `ValueOutput`, `ItemStack.is(Object)` via `TypedInstance<Item>`), NeoForge `26.4.0.32-beta` (`FML 13.0.0`), and live `AE2-Suite-26.4.jar` (`QuantumCrafterEntity`, `QuantumCrafterEntity$CraftingJob`, `MultiCraftingTracker`, `Upgrades`, `UpgradeInventories`, `AAEBlocks`, `AEItems`).
   - Added lightweight defensive guards in `QuantumCrafterEntityMixin`: null-check on `node.getGrid()`, `Math.min(craftingJobs.size(), ADVANCEDAE_ADDON_PATTERN_SLOTS)` slot bound check, and hoisted `output.what().wrapForDisplayOrFilter().getItem()` outside the 18-slot `outputInv` scan loop.
   - Renamed `@WrapOperation` handler to `advancedae_addon$wrapUpgradesSize` for clean namespace hygiene.
3. **Suite Fusion & Metadata Hygiene (`AE2-Suite-26.4.jar`):**
   - Updated `META-INF/neoforge.mods.toml`: `loaderVersion="[13,)"`, `version="26.4.0"`, dependencies `neoforge [26.4.0.21-beta,)`, `minecraft [26.4,26.5)`, `ae2 [26.1.10-beta,)` (matches `26.4.0-homebaked`), `advanced_ae [26.4.0,)`. Removed build-time `[mc-publish]` tables.
   - Relocated logo from root `icon.png` to `assets/advancedae_addon/icon.png` (`logoFile="assets/advancedae_addon/icon.png"`) to prevent a resource collision with `AE2-Suite-26.4.jar`'s existing root `icon.png` during `merge_mod_jars.py` fusion.
   - Upgraded `advancedae_addon.mixins.json` `compatibilityLevel` from `JAVA_21` to `JAVA_25`.
   - Zero `@Overwrite`, zero inline instance field initializers in Mixin `<init>`, zero `@Shadow` on superclass methods, zero `IMixinConfigPlugin`.

## Verification Results

- **`verify_patched_jar.py` + `javap -v`:** PASS (`12,350` B, `2` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`, `javap` 2/2 rc=0).
- **Temurin 25 `-Xverify:all` Classlink:** 10/10 classes linked & verified against MC `26.4` + NeoForge `26.4.0.32-beta` + `AE2-Suite-26.4.jar` + `ae2addonlib-26.4.0.jar` + SpongeMixin `0.17.5` + MixinExtras `0.5.5` (`0` VerifyError / ClassFormatError / NoClassDefFoundError).
- **Deep ASM Reference & Mixin Target Audit:** `111/111` field/method references resolved (`0` errors); `6/6` `@Shadow` fields, `3/3` `@Shadow` methods, `4/4` `@Inject` targets (`<init>`, `hasCraftWork`, `saveAdditional`, `loadTag`), and `1/1` `@WrapOperation` `INVOKE` target (`UpgradeInventories.forMachine`) matched directly on `QuantumCrafterEntity`.
- **Dry-Run Fusion (`merge_mod_jars.py` atop `AE2-Suite-26.4.jar`):** PASS (`rc=0`, `31` mods, `35` mixin configs, `0` split packages, `0` resource collisions, `0` warnings; fused test JAR passed `verify_patched_jar.py`).
