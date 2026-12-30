package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import java.util.Objects;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.64 registry hook for Boss 5 Signature Weapon:
 * {@code latexcraft:empress_obsidian_scepter} ("Sovereign's Obsidian Scepter").
 *
 * <p>Strictly standalone and dedicated-server safe (zero client-only class references). Call
 * {@link #register(DeferredRegister.Items)} during mod initialization to wire the scepter without
 * modifying shared registry files.
 */
public final class ModRelicScepterV6 {

    public static final String EMPRESS_OBSIDIAN_SCEPTER_ID = EmpressObsidianScepterMath.ITEM_ID;
    public static final Identifier EMPRESS_OBSIDIAN_SCEPTER_KEY = ModIdsV2.id(EMPRESS_OBSIDIAN_SCEPTER_ID);

    private static volatile DeferredItem<EmpressObsidianScepterItem> registered;

    private ModRelicScepterV6() {}

    /**
     * Registers {@code latexcraft:empress_obsidian_scepter} into the caller-supplied
     * {@link DeferredRegister.Items} and caches the holder.
     */
    public static DeferredItem<EmpressObsidianScepterItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<EmpressObsidianScepterItem> holder = items.registerItem(
                EMPRESS_OBSIDIAN_SCEPTER_ID,
                EmpressObsidianScepterItem::new,
                EmpressObsidianScepterItem::applyProperties
        );
        registered = holder;
        return holder;
    }

    /** Returns the registered Sovereign's Obsidian Scepter holder, or {@code null} if not yet wired. */
    public static DeferredItem<EmpressObsidianScepterItem> getRegistered() {
        return registered;
    }
}
