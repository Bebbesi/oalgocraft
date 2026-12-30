package com.latexcraft.v2.mob.v6;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothEntity;
import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothMath;
import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchEntity;
import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchMath;
import com.latexcraft.v2.mob.v6.pack.ModMobsV6Pack;
import com.latexcraft.v2.relic.ModBossTrophiesV6;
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
 * Common-safe Wave v1.0.64 (V6 — "The Centennial Sovereign") registry for Boss 7
 * ({@code abyssal_trench_behemoth}), Boss 8 ({@code prismatic_geode_matriarch}), the 4 V6
 * Dimension Creatures via {@link ModMobsV6Pack}, all 6 Spawn Eggs, attributes, and natural spawn
 * placements.
 *
 * <p>Client renderers &amp; model layers live strictly inside
 * {@code com.latexcraft.v2.mob.v6.client.ModEntityRenderersV6} for dedicated-server side safety.
 * Boss 7 and Boss 8 have ZERO wild spawn placements — they spawn exclusively inside Mega-Dungeons
 * #9/#10 and via {@code latexcraft:sovereign_summon_altar}.
 */
public final class ModEntitiesV6 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // 2 Centennial Apex Bosses (Mega-Dungeon #9/#10 & Summoning Altar Exclusive, NO wild spawn)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalTrenchBehemothEntity>> ABYSSAL_TRENCH_BEHEMOTH =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV6.ABYSSAL_TRENCH_BEHEMOTH,
                    AbyssalTrenchBehemothEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(AbyssalTrenchBehemothMath.HITBOX_WIDTH, AbyssalTrenchBehemothMath.HITBOX_HEIGHT)
                            .eyeHeight(1.35F)
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PrismaticGeodeMatriarchEntity>> PRISMATIC_GEODE_MATRIARCH =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV6.PRISMATIC_GEODE_MATRIARCH,
                    PrismaticGeodeMatriarchEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(PrismaticGeodeMatriarchMath.HITBOX_WIDTH, PrismaticGeodeMatriarchMath.HITBOX_HEIGHT)
                            .eyeHeight(2.40F)
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 4 Regular V6 Dimension Creatures (delegated to ModMobsV6Pack)
    // -------------------------------------------------------------------------
    public static final ModMobsV6Pack.RegisteredMobsV6Pack V6_PACK =
            ModMobsV6Pack.register(ENTITY_TYPES);

    // -------------------------------------------------------------------------
    // 6 V6 Spawn Eggs (2 Apex Bosses + 4 V6 Creatures)
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> ABYSSAL_TRENCH_BEHEMOTH_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV6.ABYSSAL_TRENCH_BEHEMOTH, ABYSSAL_TRENCH_BEHEMOTH);

    public static final DeferredItem<SpawnEggItem> PRISMATIC_GEODE_MATRIARCH_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV6.PRISMATIC_GEODE_MATRIARCH, PRISMATIC_GEODE_MATRIARCH);

    public static final List<DeferredItem<SpawnEggItem>> V6_PACK_SPAWN_EGGS =
            ModMobsV6Pack.registerSpawnEggs(ITEMS, V6_PACK);

    private ModEntitiesV6() {}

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
        event.put(ABYSSAL_TRENCH_BEHEMOTH.get(), AbyssalTrenchBehemothEntity.createAttributes().build());
        event.put(PRISMATIC_GEODE_MATRIARCH.get(), PrismaticGeodeMatriarchEntity.createAttributes().build());
        ModMobsV6Pack.registerAttributes(event);
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        ModMobsV6Pack.registerSpawnPlacements(event);
        // Intentionally ZERO wild spawn placements for Boss 7 & Boss 8.
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV6::registerAttributes);
        modEventBus.addListener(ModEntitiesV6::registerSpawnPlacements);
    }

    public static void init() {}
}
