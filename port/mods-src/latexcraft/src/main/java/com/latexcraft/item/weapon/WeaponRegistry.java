package com.latexcraft.item.weapon;

import com.latexcraft.ModIds;
import com.latexcraft.ModRegistries;
import com.latexcraft.entity.LatexGooProjectileEntity;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;

/**
 * Registers all 5 LatexCraft weapons and the {@code latex_goo_projectile} entity type into
 * {@link ModRegistries}, wires combat event listeners, and exposes pure-Java balance/formula
 * helpers delegating to {@link WeaponMechanics}.
 */
public final class WeaponRegistry {
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public static final DeferredItem<RubberSteelBatonItem> RUBBER_STEEL_BATON =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_BATON,
                    RubberSteelBatonItem::new,
                    RubberSteelBatonItem::applyProperties
            );

    public static final DeferredItem<RubberSteelMaulItem> RUBBER_STEEL_MAUL =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_MAUL,
                    RubberSteelMaulItem::new,
                    RubberSteelMaulItem::applyProperties
            );

    public static final DeferredItem<LatexWhipItem> LATEX_WHIP =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_WHIP,
                    LatexWhipItem::new,
                    LatexWhipItem::applyProperties
            );

    public static final DeferredItem<RubberSteelBladeItem> RUBBER_STEEL_BLADE =
            ModRegistries.ITEMS.registerItem(
                    ModIds.RUBBER_STEEL_BLADE,
                    RubberSteelBladeItem::new,
                    RubberSteelBladeItem::applyProperties
            );

    public static final DeferredItem<LatexGooSprayerItem> GOO_SPRAYER =
            ModRegistries.ITEMS.registerItem(
                    ModIds.GOO_SPRAYER,
                    LatexGooSprayerItem::new,
                    LatexGooSprayerItem::applyProperties
            );

    public static final DeferredHolder<EntityType<?>, EntityType<LatexGooProjectileEntity>> LATEX_GOO_PROJECTILE =
            ModRegistries.ENTITY_TYPES.registerEntityType(
                    ModIds.LATEX_GOO_PROJECTILE,
                    LatexGooProjectileEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.32f, 0.32f)
                            .clientTrackingRange(4)
                            .updateInterval(10)
            );

    private WeaponRegistry() {}

    /**
     * Triggers static item/entity registrations and attaches weapon combat listeners (idempotent).
     * Wired by {@code lc-integrator-release} inside {@link ModRegistries#registerAll}.
     */
    public static void init() {
        if (EVENTS_REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(RubberSteelBladeItem::onLivingIncomingDamage);
        }
    }

    // -------------------------------------------------------------------------
    // Pure-Java balance & formula helpers (delegating to WeaponMechanics)
    // -------------------------------------------------------------------------

    public static double getWhipTotalReach() {
        return WeaponMechanics.getWhipTotalReach();
    }

    public static float computeWhipGooBonusDamage(float baseDamage, boolean stuckInGoo) {
        return WeaponMechanics.computeWhipGooBonusDamage(baseDamage, stuckInGoo);
    }

    public static float computeWhipTotalDamage(float baseDamage, boolean stuckInGoo) {
        return WeaponMechanics.computeWhipTotalDamage(baseDamage, stuckInGoo);
    }

    public static WeaponMechanics.Vec3d computeBatonShockwaveVector(
            double dx,
            double dz,
            double distance,
            double knockbackResistance
    ) {
        return WeaponMechanics.computeBatonShockwaveVector(dx, dz, distance, knockbackResistance);
    }

    public static float computeMaulSlamDamage(double fallDistance, double distance) {
        return WeaponMechanics.computeMaulSlamDamage(fallDistance, distance);
    }

    public static WeaponMechanics.Vec3d computeMaulBounceVector(
            double dx,
            double dz,
            double distance,
            double fallDistance
    ) {
        return WeaponMechanics.computeMaulBounceVector(dx, dz, distance, fallDistance);
    }

    public static float computeBladeParryDamage(float incomingDamage, boolean perfectParry) {
        return WeaponMechanics.computeBladeParryDamage(incomingDamage, perfectParry);
    }

    public static WeaponMechanics.Vec3d computeBladeReboundVector(
            double dx,
            double dz,
            boolean perfectParry
    ) {
        return WeaponMechanics.computeBladeReboundVector(dx, dz, perfectParry);
    }

    public static float clampGooSprayerSpread(float spread) {
        return WeaponMechanics.clampGooSprayerSpread(spread);
    }

    public static float clampGooSprayerSpeed(float speed) {
        return WeaponMechanics.clampGooSprayerSpeed(speed);
    }
}
