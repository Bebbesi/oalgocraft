package com.oalgocraft.client.mixin;

import com.oalgocraft.client.sable.SableSubLevelClip;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.BlockHitResult;
import org.spongepowered.asm.mixin.Mixin;

/**
 * Overrides {@link net.minecraft.world.level.BlockGetter#clip(ClipContext)} on {@link ClientLevel}
 * to ensure Sable sublevel raycast projection always runs on clients even when Sable's
 * {@code clip_overwrite.BlockGetterMixin} was not applied to the root {@code BlockGetter}
 * interface.
 */
@Mixin(ClientLevel.class)
public abstract class SableClientLevelClipMixin {
    public BlockHitResult clip(ClipContext context) {
        return SableSubLevelClip.clip((Level) (Object) this, context);
    }
}
