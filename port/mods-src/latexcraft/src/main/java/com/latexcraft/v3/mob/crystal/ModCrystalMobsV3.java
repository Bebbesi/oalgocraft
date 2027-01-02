package com.latexcraft.v3.mob.crystal;

import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained V3 common registry module for the 3 Crystalline &amp; Chrome-Industrial
 * creatures, their spawn eggs, studio SFX events, attributes, and natural spawn placements:
 *
 * <ol>
 *   <li>{@code latexcraft:v3_ferro_polymer_sentinel} — Armored rubber-steel patrol construct ({@code 54 HP})</li>
 *   <li>{@code latexcraft:v3_prismatic_crystal_stag} — Majestic glowing-antler crystal stag ({@code 36 HP}, neutral)</li>
 *   <li>{@code latexcraft:v3_chrome_drone_automaton} — Hovering chrome-latex security orb ({@code 26 HP})</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client references). Wired into {@code ModV3Bootstrap} via
 * {@code tools/v3_fragments/lc2_mob_crystal.json}.
 */
public final class ModCrystalMobsV3 {

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final String MOD_ID = CrystalMobsV3Ids.MOD_ID;
    public static final List<String> REGISTERED_ENTITY_IDS = CrystalMobsV3Ids.ALL_ENTITY_IDS;

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, MOD_ID);

    // --- Entity Types (3) ---

    public static final DeferredHolder<EntityType<?>, EntityType<FerroPolymerSentinelEntity>> FERRO_POLYMER_SENTINEL =
            ENTITIES.registerEntityType(
                    CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL,
                    FerroPolymerSentinelEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.98F, 2.25F)
                            .eyeHeight(1.92F)
                            .fireImmune()
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PrismaticCrystalStagEntity>> PRISMATIC_CRYSTAL_STAG =
            ENTITIES.registerEntityType(
                    CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG,
                    PrismaticCrystalStagEntity::new,
                    MobCategory.CREATURE,
                    builder -> builder
                            .sized(1.15F, 2.35F)
                            .eyeHeight(1.98F)
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ChromeDroneAutomatonEntity>> CHROME_DRONE_AUTOMATON =
            ENTITIES.registerEntityType(
                    CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON,
                    ChromeDroneAutomatonEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.85F, 0.95F)
                            .eyeHeight(0.50F)
                            .fireImmune()
                            .clientTrackingRange(14)
                            .updateInterval(2)
            );

    // --- Spawn Eggs (3) ---

    public static final DeferredItem<SpawnEggItem> FERRO_POLYMER_SENTINEL_SPAWN_EGG =
            registerSpawnEgg(CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL, FERRO_POLYMER_SENTINEL);

    public static final DeferredItem<SpawnEggItem> PRISMATIC_CRYSTAL_STAG_SPAWN_EGG =
            registerSpawnEgg(CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG, PRISMATIC_CRYSTAL_STAG);

    public static final DeferredItem<SpawnEggItem> CHROME_DRONE_AUTOMATON_SPAWN_EGG =
            registerSpawnEgg(CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON, CHROME_DRONE_AUTOMATON);

    // --- Studio SFX Events (3) ---

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_FERRO_SENTINEL_PULSE =
            SOUNDS.register(
                    CrystalMobsV3Ids.SOUND_FERRO_SENTINEL_PULSE,
                    () -> SoundEvent.createVariableRangeEvent(
                            CrystalMobsV3Ids.id(CrystalMobsV3Ids.SOUND_FERRO_SENTINEL_PULSE))
            );

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_PRISMATIC_STAG_CHIME =
            SOUNDS.register(
                    CrystalMobsV3Ids.SOUND_PRISMATIC_STAG_CHIME,
                    () -> SoundEvent.createVariableRangeEvent(
                            CrystalMobsV3Ids.id(CrystalMobsV3Ids.SOUND_PRISMATIC_STAG_CHIME))
            );

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_CHROME_DRONE_SCAN =
            SOUNDS.register(
                    CrystalMobsV3Ids.SOUND_CHROME_DRONE_SCAN,
                    () -> SoundEvent.createVariableRangeEvent(
                            CrystalMobsV3Ids.id(CrystalMobsV3Ids.SOUND_CHROME_DRONE_SCAN))
            );

    private ModCrystalMobsV3() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> holder
    ) {
        return ITEMS.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(holder.get())
        );
    }

    /** Idempotently attaches DeferredRegisters, entity attributes, and spawn placements to the mod bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModCrystalMobsV3::registerAttributes);
        modEventBus.addListener(ModCrystalMobsV3::registerSpawnPlacements);
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(FERRO_POLYMER_SENTINEL.get(), FerroPolymerSentinelEntity.createAttributes().build());
        event.put(PRISMATIC_CRYSTAL_STAG.get(), PrismaticCrystalStagEntity.createAttributes().build());
        event.put(CHROME_DRONE_AUTOMATON.get(), ChromeDroneAutomatonEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                FERRO_POLYMER_SENTINEL.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                FerroPolymerSentinelEntity::checkSentinelSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                PRISMATIC_CRYSTAL_STAG.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PrismaticCrystalStagEntity::checkStagSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CHROME_DRONE_AUTOMATON.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ChromeDroneAutomatonEntity::checkDroneSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }
}
