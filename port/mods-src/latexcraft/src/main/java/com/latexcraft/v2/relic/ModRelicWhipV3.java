package com.latexcraft.v2.relic;

import java.util.Objects;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Track G (v1.0.61) registration hook for Signature Boss Weapon 1:
 * {@code latexcraft:sovereign_abyssal_whip}.
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client-only class references) so the
 * integrator wires {@link #register(DeferredRegister.Items)} cleanly without touching shared
 * registry files during parallel development.
 */
public final class ModRelicWhipV3 {
    public static final String SOVEREIGN_ABYSSAL_WHIP_ID = SovereignAbyssalWhipMath.ITEM_ID;

    private static volatile DeferredItem<SovereignAbyssalWhipItem> registered;

    private ModRelicWhipV3() {}

    /**
     * Registers {@code latexcraft:sovereign_abyssal_whip} into the supplied item
     * {@link DeferredRegister.Items} and caches the resulting holder.
     */
    public static DeferredItem<SovereignAbyssalWhipItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<SovereignAbyssalWhipItem> whip = items.registerItem(
                SOVEREIGN_ABYSSAL_WHIP_ID,
                SovereignAbyssalWhipItem::new,
                SovereignAbyssalWhipItem::applyProperties
        );
        registered = whip;
        return whip;
    }

    /** Returns the registered Sovereign Abyssal Whip holder, or {@code null} if not yet wired. */
    public static DeferredItem<SovereignAbyssalWhipItem> getRegistered() {
        return registered;
    }
}
