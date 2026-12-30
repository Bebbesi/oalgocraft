package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import java.util.Objects;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Track G (v1.0.61) registry hook for Signature Boss Weapon 2:
 * {@code latexcraft:broodmother_crystal_fang}.
 *
 * <p>Strictly common-safe (zero {@code net.minecraft.client.*} references). Call
 * {@link #register(DeferredRegister.Items)} during mod bootstrap to register the weapon without
 * editing shared registry classes.
 */
public final class ModRelicFangV3 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;
    public static final String ITEM_ID = "broodmother_crystal_fang";

    private static volatile DeferredItem<BroodmotherCrystalFangItem> registered;

    private ModRelicFangV3() {}

    public static DeferredItem<BroodmotherCrystalFangItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<BroodmotherCrystalFangItem> holder = items.registerItem(
                ITEM_ID,
                BroodmotherCrystalFangItem::new,
                BroodmotherCrystalFangItem::applyProperties
        );
        registered = holder;
        return holder;
    }

    /** Returns the registered weapon holder, or {@code null} if {@link #register} has not run. */
    public static DeferredItem<BroodmotherCrystalFangItem> getRegistered() {
        return registered;
    }
}
