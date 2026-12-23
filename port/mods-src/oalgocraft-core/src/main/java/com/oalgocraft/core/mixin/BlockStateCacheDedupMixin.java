package com.oalgocraft.core.mixin;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.perf.BlockStateCacheDedup;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.lang.reflect.Field;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Deduplicates immutable {@code BlockStateBase$Cache} wrapper objects, {@code occlusionShape}, and
 * {@code occlusionShapesByFace} arrays after {@code initCache()} completes.
 *
 * <p>Runs at priority 1500 so FerriteCore 9.0.0's {@code BlockStateBaseMixin} (default priority
 * 1000) finishes deduplicating internal fields first; we then collapse identical immutable
 * {@code Cache} wrappers across all ~2.13M {@code BlockState} instances.
 */
@Mixin(value = BlockBehaviour.BlockStateBase.class, priority = 1500)
public abstract class BlockStateCacheDedupMixin {
    @Shadow
    private VoxelShape occlusionShape;

    @Shadow
    private VoxelShape[] occlusionShapesByFace;

    @Unique
    private static final VarHandle OALGOCRAFT$CACHE_FIELD;

    @Unique
    private static final VarHandle OALGOCRAFT$COLLISION_SHAPE;

    @Unique
    private static final VarHandle OALGOCRAFT$LARGE_COLLISION;

    @Unique
    private static final VarHandle OALGOCRAFT$FACE_STURDY;

    @Unique
    private static final VarHandle OALGOCRAFT$FULL_COLLISION;

    static {
        VarHandle cacheField = null;
        VarHandle collisionShape = null;
        VarHandle largeCollision = null;
        VarHandle faceSturdy = null;
        VarHandle fullCollision = null;
        try {
            MethodHandles.Lookup lookup = MethodHandles.lookup();
            Field cf = BlockBehaviour.BlockStateBase.class.getDeclaredField("cache");
            cf.setAccessible(true);
            cacheField = lookup.unreflectVarHandle(cf);

            Class<?> cacheClass = cf.getType();
            Field cs = cacheClass.getDeclaredField("collisionShape");
            cs.setAccessible(true);
            collisionShape = lookup.unreflectVarHandle(cs);

            Field lc = cacheClass.getDeclaredField("largeCollisionShape");
            lc.setAccessible(true);
            largeCollision = lookup.unreflectVarHandle(lc);

            Field fs = cacheClass.getDeclaredField("faceSturdy");
            fs.setAccessible(true);
            faceSturdy = lookup.unreflectVarHandle(fs);

            Field fc = cacheClass.getDeclaredField("isCollisionShapeFullBlock");
            fc.setAccessible(true);
            fullCollision = lookup.unreflectVarHandle(fc);
        } catch (Throwable t) {
            OalgoCraft.LOG.warn(
                    "[oalgocraft-perf] BlockStateBase$Cache handles unavailable; disabling cache dedup: {}",
                    t.toString());
        }
        OALGOCRAFT$CACHE_FIELD = cacheField;
        OALGOCRAFT$COLLISION_SHAPE = collisionShape;
        OALGOCRAFT$LARGE_COLLISION = largeCollision;
        OALGOCRAFT$FACE_STURDY = faceSturdy;
        OALGOCRAFT$FULL_COLLISION = fullCollision;
    }

    @Inject(method = "initCache", at = @At("TAIL"))
    private void oalgocraft$deduplicateWholeCache(CallbackInfo ci) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP) {
            return;
        }
        try {
            if (this.occlusionShape != null) {
                this.occlusionShape = BlockStateCacheDedup.internShape(
                        this.occlusionShape, ((VoxelShapeAccessor) this.occlusionShape).oalgocraft$getShape());
            }
            VoxelShape[] faces = this.occlusionShapesByFace;
            if (faces != null && faces.length > 0) {
                VoxelShape[] fastFaces = BlockStateCacheDedup.tryFastFaceArray(faces);
                if (fastFaces != null) {
                    this.occlusionShapesByFace = fastFaces;
                } else {
                    // Copy-on-write: occlusionShapesByFace may already be a shared array (vanilla
                    // EMPTY/FULL constants or FerriteCore/#329's OalgoOcclusionDedup map key).
                    VoxelShape[] copy = null;
                    for (int i = 0; i < faces.length; i++) {
                        VoxelShape f = faces[i];
                        if (f != null) {
                            VoxelShape interned = BlockStateCacheDedup.internShape(
                                    f, ((VoxelShapeAccessor) f).oalgocraft$getShape());
                            if (interned != f) {
                                if (copy == null) {
                                    copy = faces.clone();
                                }
                                copy[i] = interned;
                            }
                        }
                    }
                    VoxelShape[] result = BlockStateCacheDedup.internFaceArray(copy != null ? copy : faces);
                    BlockStateCacheDedup.recordFastFaceArray(faces, result);
                    this.occlusionShapesByFace = result;
                }
            }

            if (OALGOCRAFT$CACHE_FIELD == null) {
                return;
            }
            Object rawCache = OALGOCRAFT$CACHE_FIELD.get(this);
            if (rawCache == null) {
                return;
            }
            VoxelShape rawCollision = (VoxelShape) OALGOCRAFT$COLLISION_SHAPE.get(rawCache);
            VoxelShape canonCollision = rawCollision != null
                    ? BlockStateCacheDedup.internShape(
                            rawCollision, ((VoxelShapeAccessor) rawCollision).oalgocraft$getShape())
                    : null;
            boolean large = (boolean) OALGOCRAFT$LARGE_COLLISION.get(rawCache);
            boolean[] sturdy = (boolean[]) OALGOCRAFT$FACE_STURDY.get(rawCache);
            boolean full = (boolean) OALGOCRAFT$FULL_COLLISION.get(rawCache);

            Object canonical = BlockStateCacheDedup.internCache(rawCache, canonCollision, large, sturdy, full);
            if (canonical != rawCache) {
                OALGOCRAFT$CACHE_FIELD.set(this, canonical);
            }
        } catch (Throwable ignored) {
            // Never disrupt block state initialization.
        }
    }
}
