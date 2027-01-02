package com.latexcraft.v3.weapon.ranged;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained Wave 2 V3 common registry for all 5 Ranged, Grapple &amp; Aquatic Weapons and
 * their 5 custom projectile entities.
 *
 * <p>Strictly dedicated-server safe (zero client rendering imports). Wired deterministically via
 * {@code tools/v3_fragments/lc2_wpn_ranged.json} into {@code ModV3Bootstrap}. Client projectile
 * renderers are isolated in the companion {@code client} subpackage.
 */
public final class ModRangedWeaponsV3 {

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(RangedWeaponsV3Ids.MOD_ID);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(RangedWeaponsV3Ids.MOD_ID);

    // -------------------------------------------------------------------------
    // 5 Ranged, Grapple & Aquatic Weapons
    // -------------------------------------------------------------------------

    public static final DeferredItem<VulcanizedRailHarpoonItem> VULCANIZED_RAIL_HARPOON =
            ITEMS.registerItem(
                    RangedWeaponsV3Ids.VULCANIZED_RAIL_HARPOON,
                    VulcanizedRailHarpoonItem::new,
                    VulcanizedRailHarpoonItem::applyProperties
            );

    public static final DeferredItem<ChromePolymerCrossbowItem> CHROME_POLYMER_CROSSBOW =
            ITEMS.registerItem(
                    RangedWeaponsV3Ids.CHROME_POLYMER_CROSSBOW,
                    ChromePolymerCrossbowItem::new,
                    ChromePolymerCrossbowItem::applyProperties
            );

    public static final DeferredItem<TendrilGrappleWhipItem> TENDRIL_GRAPPLE_WHIP =
            ITEMS.registerItem(
                    RangedWeaponsV3Ids.TENDRIL_GRAPPLE_WHIP,
                    TendrilGrappleWhipItem::new,
                    TendrilGrappleWhipItem::applyProperties
            );

    public static final DeferredItem<MoltenCoreStaffItem> MOLTEN_CORE_STAFF =
            ITEMS.registerItem(
                    RangedWeaponsV3Ids.MOLTEN_CORE_STAFF,
                    MoltenCoreStaffItem::new,
                    MoltenCoreStaffItem::applyProperties
            );

    public static final DeferredItem<AbyssalBiolumTridentItem> ABYSSAL_BIOLUM_TRIDENT =
            ITEMS.registerItem(
                    RangedWeaponsV3Ids.ABYSSAL_BIOLUM_TRIDENT,
                    AbyssalBiolumTridentItem::new,
                    AbyssalBiolumTridentItem::applyProperties
            );

    // -------------------------------------------------------------------------
    // 5 Custom Projectile Entities
    // -------------------------------------------------------------------------

    public static final DeferredHolder<EntityType<?>, EntityType<RailHarpoonProjectileEntity>>
            RAIL_HARPOON_PROJECTILE = ENTITY_TYPES.registerEntityType(
                    RangedWeaponsV3Ids.RAIL_HARPOON_PROJECTILE,
                    RailHarpoonProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.45F, 0.45F)
                            .clientTrackingRange(8)
                            .updateInterval(1)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PressurizedBoltProjectileEntity>>
            PRESSURIZED_BOLT_PROJECTILE = ENTITY_TYPES.registerEntityType(
                    RangedWeaponsV3Ids.PRESSURIZED_BOLT_PROJECTILE,
                    PressurizedBoltProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.32F, 0.32F)
                            .clientTrackingRange(8)
                            .updateInterval(1)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<TendrilGrappleProjectileEntity>>
            TENDRIL_GRAPPLE_PROJECTILE = ENTITY_TYPES.registerEntityType(
                    RangedWeaponsV3Ids.TENDRIL_GRAPPLE_PROJECTILE,
                    TendrilGrappleProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.38F, 0.38F)
                            .clientTrackingRange(8)
                            .updateInterval(1)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<MoltenCoreGlobProjectileEntity>>
            MOLTEN_GLOB_PROJECTILE = ENTITY_TYPES.registerEntityType(
                    RangedWeaponsV3Ids.MOLTEN_GLOB_PROJECTILE,
                    MoltenCoreGlobProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.48F, 0.48F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
                            .fireImmune()
            );

    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalBiolumTridentEntity>>
            ABYSSAL_TRIDENT_PROJECTILE = ENTITY_TYPES.registerEntityType(
                    RangedWeaponsV3Ids.ABYSSAL_TRIDENT_PROJECTILE,
                    AbyssalBiolumTridentEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.50F, 0.50F)
                            .clientTrackingRange(8)
                            .updateInterval(1)
                            .fireImmune()
            );

    private static final AtomicBoolean MOD_BUS_REGISTERED = new AtomicBoolean(false);
    private static final AtomicBoolean GAME_BUS_REGISTERED = new AtomicBoolean(false);

    private ModRangedWeaponsV3() {}

    /** Ensures static DeferredRegister entries initialize cleanly. */
    public static void init() {}

    /** Idempotently attaches item &amp; projectile entity registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !MOD_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ITEMS.register(modEventBus);
        ENTITY_TYPES.register(modEventBus);
    }

    /** Idempotently attaches burst-fire tick &amp; server-stop cleanup hooks to NeoForge.EVENT_BUS. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !GAME_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(RangedBurstScheduler::onServerTickPost);
        gameEventBus.addListener(RangedBurstScheduler::onServerStopped);
    }
}
