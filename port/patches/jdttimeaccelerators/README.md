# JDT Time Accelerators — MC 26.4 Port Notes

- **Mod ID:** `jdttimeaccelerators`
- **Version:** `26.4-2.2.0` (merged full `v2.2.0` feature set from upstream MIT `Uncraftbar/jdttimeaccelerators` branch `1.21.1` onto upstream `26.1.2` base and ported to MC `26.4`)
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Temurin JDK `25` (`major=69`, `JAVA_25`) / native Vulkan (`GL=0/0/0/0/0`)
- **Compiled Against:** `justdirethings-26.4.jar` (`1.6.11`), `AE2-Suite-26.4.jar` (incl. AE2, ExtendedAE, AdvancedAE, GuideME)

## Key Port Changes

1. **Full `v2.2.0` Feature Parity:** Preserved `AccelerationCoordinator`, `JDTTAConfig` (`ModConfig.Type.SYNCED`), `AE2AccelerationPayload`/`AE2AccelerationPacket`, `AE2_TIME_ACCELERATION_CARD` item (with MC 26.4 `items/ae2_time_acceleration_card.json` item model and string-ingredient recipe), `AE2IntegrationBootstrap`, and all 16 AE2/AdvancedAE/ExtendedAE/GuideME mixins and client buttons/screens.
2. **Gradle & NeoForge 26.4:** Upgraded Gradle wrapper to `9.4.1`, ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`, Java 25 toolchain (`major=69`), `jdttimeaccelerators.mixins.json` `JAVA_25`.
3. **MC 26.4 / Vulkan API Migration:** Migrated `DependentDeferredRegister` (`createMenuScreens`, `createBlockEntityRenderers`), `BlockSoundSets.METAL`, `IMenuProviderExtension.writeClientSideData`, `leftPos`/`topPos`, `GuiGraphicsExtractor` + `Blitter.icon(appeng.util.Icon)` + `Matrix3x2fStack`, `ClientPacketDistributor.sendToServer`, `Minecraft.getInstance().hasShiftDown()`, `ValueInput`/`ValueOutput` across all AE2 logic mixins, and unified MC 26.4 `TimeFluid` checks (removed `FluidType`).
4. **Java 25 Mixin Hygiene:** Replaced both `@Redirect` annotations in `AdvancedPatternProviderLogicMixin` with MixinExtras `@WrapOperation` (0 `@Redirect`, 0 `@Overwrite`), moved all inline Mixin instance field initializers into `<init>` `@Inject` handlers (0 `PUTFIELD` in Mixin `<init>`), and updated `AE2MixinPlugin` to `FMLLoader.getCurrent().getLoadingModList()` (zero `getClassLoader().getResource` calls).
5. **Data Migration:** Migrated both block loot tables (`time_accelerator_t1`, `time_accelerator_t2`) to MC 26.4 schema (`rolls: 1`, `condition: {type: "minecraft:survives_explosion"}`, removed `bonus_rolls`).

## Verification

- `verify_patched_jar.py`: **PASS** (`130,613` B, `52` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`)
- `javap -v -p`: **52/52 PASS** (`rc=0`, `0` Mixin `<init>` `PUTFIELD`, `0` `@Overwrite`, `0` `@Redirect`, `0` `IMixinConfigPlugin` `getResource`, `0` GL/GLFW, `0` common->client leaks)
- Mixin targets: **16/16 mixins (`17/17` targets) verified** against MC 26.4 + `AE2-Suite-26.4.jar` (AE2 + AdvancedAE + ExtendedAE)
- Temurin 25 `-Xverify:all -XX:AOTMode=off` classlink: **52/52 OK** (`verifyErr=0`, `fmtErr=0`, `ncdfe=0`, `other=0`)
- Resources: **20/20 JSONs valid**, `0` BOM, `0` legacy loot tables
- Dry-run `merge_mod_jars.py --strict-collisions` (`justdirethings-26.4.jar` + `jdte-26.4.jar` + `jdttimeaccelerators-26.4.jar`): **PASS** (`3` mods, `1,874` classes, `0` split packages, `0` resource collisions, `0` warnings)
