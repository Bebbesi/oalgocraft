package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.PlayerMovementThresholdHelper;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.Constant;
import org.spongepowered.asm.mixin.injection.ModifyConstant;

/**
 * Relaxes vanilla's hardcoded player movement speed thresholds ({@code 300.0F} elytra,
 * {@code 100.0F} non-elytra) and airborne {@code moved wrongly!} discrepancy ({@code 0.0625D})
 * inside {@link ServerGamePacketListenerImpl#handlePlayerPositionChange} via bounded helpers in
 * {@link PlayerMovementThresholdHelper}.
 *
 * <p>Prevents rubberbanding and {@code moved too quickly!} log storms during modded fast travel,
 * spell dashes, Elytra flight, and post-tick-hiccup packet bursts while keeping on-foot
 * {@code 0.0625D} anti-clipping intact.
 */
@Mixin(ServerGamePacketListenerImpl.class)
public abstract class ServerGamePacketListenerPlayerSpeedMixin {
    @Shadow
    public ServerPlayer player;

    @ModifyConstant(
            method = "handlePlayerPositionChange(DDDFFZZ)V",
            constant = @Constant(floatValue = 300.0F)
    )
    private float oalgo$playerElytraMovedTooQuicklyThreshold(float original) {
        return PlayerMovementThresholdHelper.elytraMovedTooQuicklyThreshold(this.player, original);
    }

    @ModifyConstant(
            method = "handlePlayerPositionChange(DDDFFZZ)V",
            constant = @Constant(floatValue = 100.0F)
    )
    private float oalgo$playerNonElytraMovedTooQuicklyThreshold(float original) {
        return PlayerMovementThresholdHelper.nonElytraMovedTooQuicklyThreshold(this.player, original);
    }

    @ModifyConstant(
            method = "handlePlayerPositionChange(DDDFFZZ)V",
            constant = @Constant(doubleValue = 0.0625D)
    )
    private double oalgo$playerMovedWronglyThreshold(double original) {
        return PlayerMovementThresholdHelper.movedWronglyThreshold(this.player, original);
    }
}
