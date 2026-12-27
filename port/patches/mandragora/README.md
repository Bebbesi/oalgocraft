# `mandragora` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `mandragora`
- **Version**: `1.0.0-mc26.4`
- **JAR**: `mandragora-26.4-1.0.0.jar` (`48767` B, SHA-256 `6788E8B1B3787DD4EB03DD4054AFED394F0ECEB4D9291AFB96BB4E821E3EBDDE`)
- **Owning Suite**: `QoL-Bundle-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Mandragora (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream**: **FOUND!** CurseForge project `690188` (`https://www.curseforge.com/minecraft/mc-mods/mandragora`), file `4806765` (`mandragora-1.0.0.jar`, Ferri_Arnus, SpookyJam 2022, Forge 1.20.1, `54,683` B).
- **Changes (1.20.1 Forge -> MC 26.4 NeoForge)**:
  - Rebuilt from decompiled sources using `port_template` (Gradle 9.9.4 + ModDevGradle 2.0.150 + Java 25 `--release 25`).
  - Migrated `ForgeRegistries` -> `DeferredRegister.Blocks` / `.Items` / `Registries.POTION` with MC 26.4 `.setId(...)` / `.useBlockDescriptionPrefix()`.
  - Migrated `SimpleChannel` / `MandragoraChannel` -> native `CustomPacketPayload` + `StreamCodec.composite` + `RegisterPayloadHandlersEvent` (`MandragoraPacket`).
  - Migrated `BlockEvent.BreakEvent` -> NeoForge 26.4 `BreakBlockEvent`, `Block.playerDestroy` -> `(ServerLevel, ServerPlayer, ...)`, `Item.use` -> `InteractionResult`, `EntityType.is(TagKey)` -> `builtInRegistryHolder().is(TagKey)`.
  - Replaced `BrewingRecipeRegistry` with native MC 26.4 data-driven `data/mandragora/recipe/brewing/potion_awkward_mandragora.json`.
  - Updated all 4 mixins (`AnimalMixin`, `ItemEntityMixin`, `PanicGoalMixin`, `SensingMixin`) from SRG names to MC 26.4 Mojmap; bumped `mixins.mandragora.json` to `JAVA_25`.
  - Live QA fix (`#1208`/`#1209`): removed invalid `@Shadow protected abstract void usePlayerItem(...)` from `AnimalMixin` (declared on `net.minecraft.world.entity.Mob`, not `Animal`, in MC 26.4) and repointed `invokevirtual` in `feedMandragora` (offset 71) to `net/minecraft/world/entity/Mob.usePlayerItem`.
  - Renamed `data/mandragora/loot_tables` -> `loot_table`, `tags/entity_types` -> `entity_type`; added `assets/mandragora/items/mandragora.json`, `pack.mcmeta` (`[104,0]..[129,0]`), and `META-INF/neoforge.mods.toml`.
- **Verification**: `verify_jar.py` (`check_jar_links.py`), `max_major=69`, `errors=0`, `warnings=0`; `0` GL/GLFW/`GlStateManager`; `0` bad PNG / non-mod4 / bad JSON / OOB UV / empty `en_us.json`.
