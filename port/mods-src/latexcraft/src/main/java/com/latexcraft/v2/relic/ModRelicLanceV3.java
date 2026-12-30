package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import java.util.Objects;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Track G (v1.0.61) registry hook for Signature Boss Weapon 3:
 * {@code latexcraft:architect_arc_lance}.
 *
 * <p>Strictly standalone and dedicated-server safe (zero client-only class references). Call
 * {@link #register(DeferredRegister.Items)} during mod initialization to wire the Architect
 * Arc-Lance without editing shared registry classes.
 */
public final class ModRelicLanceV3 {

    public static final String ARCHITECT_ARC_LANCE_ID = ArchitectArcLanceMath.ITEM_ID;
    public static final Identifier ARCHITECT_ARC_LANCE_KEY = ModIdsV2.id(ARCHITECT_ARC_LANCE_ID);

    private static volatile DeferredItem<ArchitectArcLanceItem> registered;

    private ModRelicLanceV3() {}

    /**
     * Registers {@code latexcraft:architect_arc_lance} into the caller-supplied
     * {@link DeferredRegister.Items} and caches the holder.
     */
    public static DeferredItem<ArchitectArcLanceItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<ArchitectArcLanceItem> holder = items.registerItem(
                ARCHITECT_ARC_LANCE_ID,
                ArchitectArcLanceItem::new,
                ArchitectArcLanceItem::applyProperties
        );
        registered = holder;
        return holder;
    }

    /** Returns the registered Architect Arc-Lance holder, or {@code null} if not yet wired. */
    public static DeferredItem<ArchitectArcLanceItem> getRegistered() {
        return registered;
    }
}
