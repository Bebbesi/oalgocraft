package de.maxhenkel.gravestone.corelib.death;

import java.util.UUID;
import net.minecraft.core.NonNullList;
import net.minecraft.world.item.ItemStack;

/** Compile-only stub for Gravestone's {@code Death} record (resolved at runtime from QoL-Bundle). */
public class Death {
    public UUID getId() {
        return null;
    }

    public UUID getPlayerUUID() {
        return null;
    }

    public String getPlayerName() {
        return null;
    }

    public NonNullList<ItemStack> getAdditionalItems() {
        return NonNullList.create();
    }
}
