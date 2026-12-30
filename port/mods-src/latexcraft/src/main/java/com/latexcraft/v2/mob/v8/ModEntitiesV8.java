package com.latexcraft.v2.mob.v8;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v8.boss.ObsidianEclipseArchonEntity;
import com.latexcraft.v2.mob.v8.boss.ObsidianEclipseArchonMath;
import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenEntity;
import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenMath;
import com.latexcraft.v2.mob.v8.mount.ModMountsV8;
import com.latexcraft.v2.mob.v8.pack.ModMobsV8Pack;
import java.util.List;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.item.SpawnEggItem;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common-safe Wave v1.0.66 (V8 — "The Grand Sovereign Apotheosis") entity registry uniting:
 * <ul>
 *   <li>Boss 9 ({@code latexcraft:obsidian_eclipse_archon}, 500 HP) &amp; Boss 10
 *       ({@code latexcraft:velvet_abyss_hydra_queen}, 540 HP) — strictly Mega-Dungeon #12/#13 and
 *       Summoning Altar exclusive (ZERO wild spawn placements)</li>
 *   <li>2 Rideable Mounts &amp; their summon tools via {@link ModMountsV8}</li>
 *   <li>4 Exotic Dimension Creatures via {@link ModMobsV8Pack}</li>
 *   <li>All 8 V8 Spawn Eggs, attributes, and 6 natural spawn placements</li>
 * </ul>
 *
 * <p>Client renderers &amp; model layers live strictly inside
 * {@code com.latexcraft.v2.mob.v8.client.ModEntityRenderersV8} for dedicated-server side safety.
 */
public final class ModEntitiesV8 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // 2 Grand Apotheosis Bosses (Mega-Dungeon #12/#13 & Summoning Altar Exclusive, NO wild spawn)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<ObsidianEclipseArchonEntity>> OBSIDIAN_ECLIPSE_ARCHON =
            ENTITY_TYPES.registerEntityType(
                    ObsidianEclipseArchonMath.ENTITY_ID,
                    ObsidianEclipseArchonEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(ObsidianEclipseArchonMath.HITBOX_WIDTH, ObsidianEclipseArchonMath.HITBOX_HEIGHT)
                            .eyeHeight(ObsidianEclipseArchonMath.EYE_HEIGHT)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<VelvetAbyssHydraQueenEntity>> VELVET_ABYSS_HYDRA_QUEEN =
            ENTITY_TYPES.registerEntityType(
                    VelvetAbyssHydraQueenMath.ENTITY_ID,
                    VelvetAbyssHydraQueenEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(VelvetAbyssHydraQueenMath.HITBOX_WIDTH, VelvetAbyssHydraQueenMath.HITBOX_HEIGHT)
                            .eyeHeight(2.35F)
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 2 Rideable Mounts & Summon Tools (ModMountsV8) + 4 V8 Creatures (ModMobsV8Pack)
    // -------------------------------------------------------------------------
    public static final ModMountsV8.RegisteredMountsV8 V8_MOUNTS =
            ModMountsV8.register(ENTITY_TYPES);

    public static final ModMountsV8.RegisteredMountItemsV8 V8_MOUNT_ITEMS =
            ModMountsV8.registerItems(ITEMS);

    public static final ModMobsV8Pack.RegisteredMobsV8Pack V8_PACK =
            ModMobsV8Pack.register(ENTITY_TYPES);

    // -------------------------------------------------------------------------
    // 8 V8 Spawn Eggs (2 Grand Bosses + 2 Rideable Mounts + 4 V8 Creatures)
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> OBSIDIAN_ECLIPSE_ARCHON_SPAWN_EGG =
            registerSpawnEgg(ObsidianEclipseArchonMath.ENTITY_ID, OBSIDIAN_ECLIPSE_ARCHON);

    public static final DeferredItem<SpawnEggItem> VELVET_ABYSS_HYDRA_QUEEN_SPAWN_EGG =
            registerSpawnEgg(VelvetAbyssHydraQueenMath.ENTITY_ID, VELVET_ABYSS_HYDRA_QUEEN);

    public static final List<DeferredItem<SpawnEggItem>> V8_MOUNT_SPAWN_EGGS =
            ModMountsV8.registerSpawnEggs(ITEMS, V8_MOUNTS);

    public static final List<DeferredItem<SpawnEggItem>> V8_PACK_SPAWN_EGGS =
            ModMobsV8Pack.registerSpawnEggs(ITEMS, V8_PACK);

    private ModEntitiesV8() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> entityHolder
    ) {
        return ITEMS.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(entityHolder.get())
        );
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(OBSIDIAN_ECLIPSE_ARCHON.get(), ObsidianEclipseArchonEntity.createAttributes().build());
        event.put(VELVET_ABYSS_HYDRA_QUEEN.get(), VelvetAbyssHydraQueenEntity.createAttributes().build());
        ModMountsV8.registerAttributes(event);
        ModMobsV8Pack.registerAttributes(event);
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        ModMountsV8.registerSpawnPlacements(event);
        ModMobsV8Pack.registerSpawnPlacements(event);
        // Intentionally ZERO wild spawn placements for Boss 9 & Boss 10.
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV8::registerAttributes);
        modEventBus.addListener(ModEntitiesV8::registerSpawnPlacements);
    }

    public static void init() {}
}
