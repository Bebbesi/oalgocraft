package com.oalgocraft.core.mixin;

import net.minecraft.core.Direction;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Thread-safe face-shape cache in {@link VoxelShape#getFaceShape(Direction)}.
 *
 * <p>Vanilla {@code VoxelShape.getFaceShape} lazily allocates and writes the non-volatile
 * {@code this.faces} array without synchronization. During {@code BlockCallbacksParallelInit}
 * (parallel {@code BlockStateBase.initCache()}), concurrent worker threads calling
 * {@code getFaceShape} on shared shapes while FerriteCore's {@code BlockStateCacheImpl#replaceInternals}
 * swaps {@code this.faces} (potentially to {@code null} from an unpopulated canonical shape) can
 * trigger {@code NullPointerException: Cannot store to object array because "this.faces" is null}.
 *
 * <p>Snapshotting {@code this.faces} into a local variable on the lock-free fast path and
 * synchronizing lazy allocation + slot writes into a non-null local reference eliminates the
 * race with zero overhead after warm-up and full compatibility with FerriteCore and Lithium.
 */
@Mixin(VoxelShape.class)
public abstract class VoxelShapeFaceCacheMixin {
    @Shadow
    @Nullable
    private VoxelShape[] faces;

    @Shadow
    public abstract boolean isEmpty();

    @Shadow
    protected abstract VoxelShape calculateFace(Direction direction);

    @Inject(method = "getFaceShape", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$threadSafeGetFaceShape(
            Direction direction,
            CallbackInfoReturnable<VoxelShape> cir
    ) {
        if (this.isEmpty() || (Object) this == Shapes.block()) {
            cir.setReturnValue((VoxelShape) (Object) this);
            return;
        }
        int idx = direction.ordinal();
        VoxelShape[] arr = this.faces;
        if (arr != null) {
            VoxelShape cached = arr[idx];
            if (cached != null) {
                cir.setReturnValue(cached);
                return;
            }
        }
        VoxelShape calculated = this.calculateFace(direction);
        synchronized (this) {
            VoxelShape[] cur = this.faces;
            if (cur == null) {
                cur = new VoxelShape[6];
                this.faces = cur;
            }
            VoxelShape existing = cur[idx];
            if (existing != null) {
                cir.setReturnValue(existing);
                return;
            }
            cur[idx] = calculated;
        }
        cir.setReturnValue(calculated);
    }
}
