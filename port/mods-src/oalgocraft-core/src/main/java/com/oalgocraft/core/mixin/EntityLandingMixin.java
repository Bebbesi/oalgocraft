package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Share;
import com.llamalad7.mixinextras.sugar.ref.LocalBooleanRef;
import com.oalgocraft.core.compat.LegacyLanding;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;

/** Tells Create's blocks about ordinary landings, which 26.4 no longer does; see {@link LegacyLanding}. */
@Mixin(Entity.class)
public abstract class EntityLandingMixin {
    @Shadow
    public boolean verticalCollisionBelow;

    @Shadow
    public double fallDistance;

    @WrapOperation(
            method = "restituteMovementAfterCollisions(Lnet/minecraft/core/BlockPos;"
                    + "Lnet/minecraft/world/level/block/state/BlockState;ZZLnet/minecraft/world/phys/Vec3;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/block/Block;bounceOn(Lnet/minecraft/world/level/Level;"
                            + "Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;"
                            + "Lnet/minecraft/world/entity/Entity;D)V"))
    private void oalgocraft$rememberBounce(
            Block block,
            Level level,
            BlockState state,
            BlockPos pos,
            Entity entity,
            double fall,
            Operation<Void> original,
            @Share("bounced") LocalBooleanRef bounced) {
        bounced.set(true);
        original.call(block, level, state, pos, entity, fall);
    }

    /** The block sees the falling speed, as it used to; unless it changes that speed, the entity stops. */
    @WrapMethod(
            method = "restituteMovementAfterCollisions(Lnet/minecraft/core/BlockPos;"
                    + "Lnet/minecraft/world/level/block/state/BlockState;ZZLnet/minecraft/world/phys/Vec3;)V")
    private void oalgocraft$landOnBlock(
            BlockPos pos,
            BlockState state,
            boolean xCollision,
            boolean zCollision,
            Vec3 movement,
            Operation<Void> original,
            @Share("bounced") LocalBooleanRef bounced) {
        Entity self = (Entity) (Object) this;
        double fallingSpeed = self.getDeltaMovement().y;
        original.call(pos, state, xCollision, zCollision, movement);
        if (bounced.get() || !this.verticalCollisionBelow || !LegacyLanding.reactsToLanding(state.getBlock())) {
            return;
        }
        Vec3 stopped = self.getDeltaMovement();
        self.setDeltaMovement(stopped.x, fallingSpeed, stopped.z);
        state.getBlock().bounceOn(self.level(), state, pos, self, this.fallDistance);
        Vec3 after = self.getDeltaMovement();
        if (after.y == fallingSpeed) {
            self.setDeltaMovement(after.x, stopped.y, after.z);
        }
    }
}
