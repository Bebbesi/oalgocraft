package com.latexcraft.v3.weapon.tactical;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common V3 bootstrap registry module for Wave 2 Tactical Shields, Mobility Gear, and the Omega
 * Boss Locator Compass.
 *
 * <p>Registered via {@code tools/v3_fragments/lc2_wpn_tools_shields.json} into
 * {@code ModV3Bootstrap} with dedicated V3 {@link DeferredRegister} instances (never mutating v1
 * {@code ModRegistries.ITEMS}). Strictly dedicated-server safe (zero client class references).
 */
public final class ModTacticalGearV3 {

    private static final AtomicBoolean MOD_BUS_REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(TacticalGearIds.MOD_ID);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(TacticalGearIds.MOD_ID);

    public static final DeferredItem<FerroPolymerRiotShieldItem> FERRO_POLYMER_RIOT_SHIELD =
            ITEMS.registerItem(
                    TacticalGearIds.FERRO_POLYMER_RIOT_SHIELD,
                    FerroPolymerRiotShieldItem::new,
                    FerroPolymerRiotShieldItem::applyProperties
            );

    public static final DeferredItem<PrismaticBarrierAegisItem> PRISMATIC_BARRIER_AEGIS =
            ITEMS.registerItem(
                    TacticalGearIds.PRISMATIC_BARRIER_AEGIS,
                    PrismaticBarrierAegisItem::new,
                    PrismaticBarrierAegisItem::applyProperties
            );

    public static final DeferredItem<ElastomerGrapplingHookItem> ELASTOMER_GRAPPLING_HOOK =
            ITEMS.registerItem(
                    TacticalGearIds.ELASTOMER_GRAPPLING_HOOK,
                    ElastomerGrapplingHookItem::new,
                    ElastomerGrapplingHookItem::applyProperties
            );

    public static final DeferredItem<OmegaBossLocatorCompassItem> OMEGA_BOSS_LOCATOR_COMPASS =
            ITEMS.registerItem(
                    TacticalGearIds.OMEGA_BOSS_LOCATOR_COMPASS,
                    OmegaBossLocatorCompassItem::new,
                    OmegaBossLocatorCompassItem::applyProperties
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ElastomerGrappleHookEntity>> ELASTOMER_GRAPPLE_HOOK_ENTITY =
            ENTITY_TYPES.registerEntityType(
                    TacticalGearIds.ELASTOMER_GRAPPLE_HOOK_ENTITY,
                    ElastomerGrappleHookEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.28F, 0.28F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
                            .fireImmune()
            );

    private ModTacticalGearV3() {}

    /** Idempotently attaches item and entity deferred registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !MOD_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ITEMS.register(modEventBus);
        ENTITY_TYPES.register(modEventBus);
    }

    /** Idempotently attaches tactical gear combat &amp; fall-cushioning listeners to {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        TacticalGearEventsV3.registerGameEvents(gameEventBus);
    }
}
