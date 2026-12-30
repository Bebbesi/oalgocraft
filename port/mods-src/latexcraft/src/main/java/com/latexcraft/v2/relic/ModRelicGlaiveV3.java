package com.latexcraft.v2.relic;

import java.util.Objects;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Track G (v1.0.61) registration hook for Signature Boss Weapon 4:
 * {@code latexcraft:seraph_crimson_glaive}.
 *
 * <p>Kept strictly standalone and common-safe (zero {@code net.minecraft.client.*} references)
 * so {@code @integrator} can wire it via {@link #register(DeferredRegister.Items)} without
 * editing shared registry files during parallel development.
 */
public final class ModRelicGlaiveV3 {

    public static final String ITEM_ID = SeraphCrimsonGlaiveItem.ITEM_ID;

    private static volatile DeferredItem<SeraphCrimsonGlaiveItem> registeredGlaive;

    private ModRelicGlaiveV3() {}

    /**
     * Registers {@code latexcraft:seraph_crimson_glaive} into the caller-supplied
     * {@link DeferredRegister.Items} and caches the resulting holder.
     */
    public static DeferredItem<SeraphCrimsonGlaiveItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<SeraphCrimsonGlaiveItem> holder = items.registerItem(
                ITEM_ID,
                SeraphCrimsonGlaiveItem::new,
                SeraphCrimsonGlaiveItem::applyProperties
        );
        registeredGlaive = holder;
        return holder;
    }

    /** Returns the registered glaive holder once wired, or {@code null} beforehand. */
    public static DeferredItem<SeraphCrimsonGlaiveItem> getRegistered() {
        return registeredGlaive;
    }
}
