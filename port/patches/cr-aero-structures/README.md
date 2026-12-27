# cr-aero-structures — MC 26.4 Port

- **Mod ID**: `cr_aero_structures`
- **Version**: `1.1.0-Beta-3.1`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Sable `2.0.7` / Aeronautics `1.3.2` / GeckoLib `5.6-alpha-1` / Java 25 (`--release 25`, class major 69)

## Changes
- `cr_aero_structures`: Migrated `ClickEvent(Action.OPEN_URL, ...)` to `new ClickEvent.OpenUrl(URI.create(...))`.
- `ModEntities`: Keyed `EntityType.Builder.build(ResourceKey<EntityType<?>>)` and exposed `VILLAGER_CREATE_ENGINEER` as `DeferredHolder`.
- `ClientSetup`: Replaced removed `EntityRenderersEvent.RegisterRenderers` with `@Mod(value = "cr_aero_structures", dist = Dist.CLIENT)` + `DependentDeferredRegister.createEntityRenderers("cr_aero_structures")`.
- `VillagerCreateEngineerRenderer`: Migrated from GeckoLib 4 (`software.bernie.geckolib.*`) to GeckoLib 5.6 (`com.geckolib.*`), `GeoEntityRenderer<VillagerCreateEngineerEntity, LivingEntityRenderState>`, and `GeoModel` taking `GeoRenderState`.
- `VillagerCreateEngineerEntity`: Migrated GeckoLib 5.6 imports and `AnimationTest` controller callbacks (`state.setAndContinue` / `state.setAnimation`, `LoopType.PLAY_ONCE`, `PlayState.CONTINUE`); `BuiltInRegistries.ITEM.get(...)` -> `getValue(...)`; `level().isClientSide` -> `isClientSide()`; `level().isNight()` -> `isDarkOutside()`; implemented `Merchant#stillValid(Player)`.
- `ZombieAttackHandler`: Updated `Zombie` import to `net.minecraft.world.entity.monster.zombie.Zombie` and `isClientSide()`.
- `META-INF/neoforge.mods.toml`: Updated `geckolib` dependency range from `[4.8.0,)` to `[5.0.0,)`.
- `data/cr_aero_structures/worldgen/structure/airballoon.json`: Fixed upstream typo `cr_aero_structures:aiballoon` -> `cr_aero_structures:airballoon`.

## Verification
- `verify_jar.py --base-mods C:\oalgo_v3_test\game\mods`: **PASS** — 24 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` link errors, `0` GL/GLFW/GSM references.

## Caveats
- Upstream structure `.nbt` files carry `DataVersion=3955` (MC 1.21.1) and rely on MC 26.4 datafixers on load.
- Upstream `VillagerCreateEngineerEntity` ticks `restockTimer` inside `if (this.level().isClientSide())`; behavior preserved as-is.
- Upstream `Config.SPEC` is built before `SHOW_LOGIN_MESSAGE` is defined; behavior preserved as-is (caught by `IllegalStateException` guard on login).
- `airballoon.json` / other structure JSONs retain upstream `project_start_to_heightmap: false` and `structure` sub-object fields.
- GeckoLib 5.6 geo/animation JSON compatibility (`format_version: 1.12.0` / `1.14.0`) should be smoke-tested in-game.
