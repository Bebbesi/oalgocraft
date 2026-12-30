package com.latexcraft.v2.relic;

import java.util.Objects;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.64 registration hook for Boss 6 Signature Weapon:
 * {@code latexcraft:colossus_vulcan_hammer} ("Vulcanized Siege Greatmaul").
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client-only references) so the
 * integrator wires {@link #register(DeferredRegister.Items)} cleanly without editing shared files.
 */
public final class ModRelicHammerV6 {
    public static final String COLOSSUS_VULCAN_HAMMER_ID = ColossusVulcanHammerMath.ITEM_ID;

    private static volatile DeferredItem<ColossusVulcanHammerItem> registered;

    private ModRelicHammerV6() {}

    /**
     * Registers {@code latexcraft:colossus_vulcan_hammer} into the supplied item
     * {@link DeferredRegister.Items} and caches the resulting holder.
     */
    public static DeferredItem<ColossusVulcanHammerItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<ColossusVulcanHammerItem> hammer = items.registerItem(
                COLOSSUS_VULCAN_HAMMER_ID,
                ColossusVulcanHammerItem::new,
                ColossusVulcanHammerItem::applyProperties
        );
        registered = hammer;
        return hammer;
    }

    /** Returns the registered Vulcanized Siege Greatmaul holder, or {@code null} if not wired. */
    public static DeferredItem<ColossusVulcanHammerItem> getRegistered() {
        return registered;
    }
}
