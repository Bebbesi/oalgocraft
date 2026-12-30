package com.latexcraft.v2.relic;

import java.util.Objects;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.65 registration hook for Boss 8 Signature Weapon:
 * {@code latexcraft:matriarch_prismatic_staff} ("Matriarch's Prismatic Staff"), completing all
 * 8/8 Signature Boss Weapons.
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client-only references) so the
 * integrator wires {@link #register(DeferredRegister.Items)} cleanly without editing shared files.
 */
public final class ModRelicStaffV7 {
    public static final String MATRIARCH_PRISMATIC_STAFF_ID = MatriarchPrismaticStaffMath.ITEM_ID;

    private static volatile DeferredItem<MatriarchPrismaticStaffItem> registered;

    private ModRelicStaffV7() {}

    /**
     * Registers {@code latexcraft:matriarch_prismatic_staff} into the supplied item
     * {@link DeferredRegister.Items} and caches the resulting holder.
     */
    public static DeferredItem<MatriarchPrismaticStaffItem> register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<MatriarchPrismaticStaffItem> staff = items.registerItem(
                MATRIARCH_PRISMATIC_STAFF_ID,
                MatriarchPrismaticStaffItem::new,
                MatriarchPrismaticStaffItem::applyProperties
        );
        registered = staff;
        return staff;
    }

    /** Returns the registered Matriarch's Prismatic Staff holder, or {@code null} if not wired. */
    public static DeferredItem<MatriarchPrismaticStaffItem> getRegistered() {
        return registered;
    }
}
