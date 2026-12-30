package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import java.util.Objects;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.65 registry hook for Boss 7 Signature Weapon:
 * {@code latexcraft:behemoth_abyssal_trident} ("Trench Behemoth's Abyssal Trident").
 *
 * <p>Strictly standalone and dedicated-server safe (zero client-only class references). Call
 * {@link #register(DeferredRegister.Items)} during mod initialization to wire the trident without
 * editing shared registry files.
 */
public final class ModRelicTridentV7 {

    public static final String BEHEMOTH_ABYSSAL_TRIDENT_ID = BehemothAbyssalTridentMath.ITEM_ID;
    public static final Identifier BEHEMOTH_ABYSSAL_TRIDENT_KEY = ModIdsV2.id(BEHEMOTH_ABYSSAL_TRIDENT_ID);

    private static volatile DeferredItem<BehemothAbyssalTridentItem> registered;

    private ModRelicTridentV7() {}

    /**
     * Registers {@code latexcraft:behemoth_abyssal_trident} into the caller-supplied
     * {@link DeferredRegister.Items} and caches the holder.
     */
    public static DeferredItem<BehemothAbyssalTridentItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<BehemothAbyssalTridentItem> holder = items.registerItem(
                BEHEMOTH_ABYSSAL_TRIDENT_ID,
                BehemothAbyssalTridentItem::new,
                BehemothAbyssalTridentItem::applyProperties
        );
        registered = holder;
        return holder;
    }

    /** Returns the registered Trench Behemoth's Abyssal Trident holder, or {@code null} if not yet wired. */
    public static DeferredItem<BehemothAbyssalTridentItem> getRegistered() {
        return registered;
    }
}
