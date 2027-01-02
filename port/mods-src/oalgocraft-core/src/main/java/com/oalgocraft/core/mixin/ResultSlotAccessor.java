package com.oalgocraft.core.mixin;

import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.ResultSlot;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link ResultSlot#player} so per-player shared-table result slot overrides (Tom's Simple
 * Storage, Refined Storage) can resolve the owning player without reflection overhead.
 */
@Mixin(ResultSlot.class)
public interface ResultSlotAccessor {
    @Accessor("player")
    Player oalgocraft$getPlayer();
}
