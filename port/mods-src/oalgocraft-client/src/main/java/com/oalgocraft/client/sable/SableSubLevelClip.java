package com.oalgocraft.client.sable;

import com.oalgocraft.client.mixin.OalgoClipContextAccessor;
import dev.ryanhcode.sable.ActiveSableCompanion;
import dev.ryanhcode.sable.Sable;
import dev.ryanhcode.sable.api.sublevel.SubLevelContainer;
import dev.ryanhcode.sable.companion.math.BoundingBox3d;
import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.JOMLConversion;
import dev.ryanhcode.sable.companion.math.Pose3dc;
import dev.ryanhcode.sable.mixinterface.clip_overwrite.ClipContextExtension;
import dev.ryanhcode.sable.mixinterface.clip_overwrite.LevelPoseProviderExtension;
import dev.ryanhcode.sable.sublevel.SubLevel;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Predicate;
import java.util.stream.Collectors;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.BlockAndLightGetter;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.joml.Vector3d;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Mirrors Sable's {@code clip_overwrite.BlockGetterMixin.clip(ClipContext)} on
 * {@code ClientLevel}.
 *
 * <p>On the client, Sable's {@code clip_overwrite.BlockGetterMixin} and
 * {@code plot.lighting.BlockAndTintGetterMixin} were not applied to the root interfaces
 * ({@link BlockGetter} / {@link BlockAndLightGetter}) in {@code debug.log}, even with Lithium's
 * {@code mixin.world.raycast} disabled — causing client raycasts (block outline, breaking,
 * right-click UI/lever interaction, hand-pushing, and Jade) to pass straight through assembled
 * Sable / Create Aeronautics contraptions to the blocks behind them.
 *
 * <p>Implementing the exact projection on {@code ClientLevel.clip(ClipContext)} bypasses the
 * missing interface mixin while using {@link BlockGetter#traverseBlocks} directly (no recursion).
 */
public final class SableSubLevelClip {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-sable");
    private static final AtomicBoolean LOGGED_INTERFACE_STATE = new AtomicBoolean();
    private static final AtomicBoolean LOGGED_SUBLEVEL_HIT = new AtomicBoolean();
    private static final boolean HAS_SABLE_BLOCK_GETTER_CLIP = detectSableBlockGetterClip();

    private SableSubLevelClip() {}

    public static boolean hasSableBlockGetterClip() {
        return HAS_SABLE_BLOCK_GETTER_CLIP;
    }

    public static boolean isCloserHit(
            HitResult.Type currentType, double currentDist, HitResult.Type candidateType, double candidateDist) {
        return SableClipMath.isCloserHit(currentType, currentDist, candidateType, candidateDist);
    }

    public static BlockHitResult clip(Level level, ClipContext context) {
        logInterfaceStateOnce();

        if ((Object) context instanceof ClipContextExtension ext && ext.sable$doNotProject()) {
            return originalClip(level, context);
        }

        SubLevel ignored = null;
        Predicate<SubLevel> ignoring = null;
        boolean ignoreMainLevel = false;
        if ((Object) context instanceof ClipContextExtension ext) {
            ignored = ext.sable$getIgnoredSubLevel();
            ignoring = ext.sable$getSubLevelIgnoring();
            ignoreMainLevel = ext.sable$isIgnoreMainLevel();
        }

        ActiveSableCompanion helper = Sable.HELPER;
        if (helper == null) {
            return originalClip(level, context);
        }

        // Fast path: when no Sable sublevels exist in this dimension (the common case on
        // client frames), avoid per-raycast BoundingBox3d/iterator/plot-lookup allocations
        // and guard against Sable's null-container NPE in ActiveSableCompanion.getAllIntersecting.
        SubLevelContainer container = SubLevelContainer.getContainer(level);
        List<? extends SubLevel> allSubLevels = container != null ? container.getAllSubLevels() : null;
        if (allSubLevels == null || allSubLevels.isEmpty()) {
            if (ignoreMainLevel) {
                Vec3 diff = context.getFrom().subtract(context.getTo());
                return BlockHitResult.miss(
                        context.getTo(),
                        Direction.getApproximateNearest(diff.x, diff.y, diff.z),
                        BlockPos.containing(context.getTo()));
            }
            return originalClip(level, context);
        }

        SubLevel fromSub = helper.getContaining(level, context.getFrom());
        if (fromSub != null) {
            Pose3dc pose = getPose(level, fromSub);
            Vector3d worldFrom = pose.transformPosition(JOMLConversion.toJOML(context.getFrom()));
            context = copyContext(context, JOMLConversion.toMojang(worldFrom), context.getTo());
        }

        SubLevel toSub = helper.getContaining(level, context.getTo());
        if (toSub != null) {
            Pose3dc pose = getPose(level, toSub);
            Vector3d worldTo = pose.transformPosition(JOMLConversion.toJOML(context.getTo()));
            context = copyContext(context, context.getFrom(), JOMLConversion.toMojang(worldTo));
        }

        BlockHitResult bestHit;
        double bestDistSqr;
        if (ignoreMainLevel) {
            Vec3 diff = context.getFrom().subtract(context.getTo());
            bestHit = BlockHitResult.miss(
                    context.getTo(),
                    Direction.getApproximateNearest(diff.x, diff.y, diff.z),
                    BlockPos.containing(context.getTo()));
            bestDistSqr = Double.MAX_VALUE;
        } else {
            bestHit = originalClip(level, context);
            bestDistSqr = -1.0;
        }

        BoundingBox3d rayBox = new BoundingBox3d(context.getFrom(), context.getTo());
        Iterable<SubLevel> candidates = helper.getAllIntersecting(level, rayBox);
        if (candidates == null) {
            return bestHit;
        }

        Vec3 rayFrom = context.getFrom();
        Vec3 rayTo = context.getTo();
        Vector3d fromLocal = null;
        Vector3d toLocal = null;

        for (SubLevel subLevel : candidates) {
            if (subLevel == null || subLevel == ignored) {
                continue;
            }
            if (ignoring != null && ignoring.test(subLevel)) {
                continue;
            }

            Pose3dc pose = getPose(level, subLevel);
            if (fromLocal == null) {
                fromLocal = new Vector3d(rayFrom.x, rayFrom.y, rayFrom.z);
                toLocal = new Vector3d(rayTo.x, rayTo.y, rayTo.z);
            } else {
                fromLocal.set(rayFrom.x, rayFrom.y, rayFrom.z);
                toLocal.set(rayTo.x, rayTo.y, rayTo.z);
            }
            pose.transformPositionInverse(fromLocal);
            pose.transformPositionInverse(toLocal);

            SubLevel containingFrom = helper.getContaining(level, fromLocal);
            if (containingFrom != subLevel) {
                continue;
            }

            ClipContext subCtx = copyContext(
                    context, JOMLConversion.toMojang(fromLocal), JOMLConversion.toMojang(toLocal));
            Level subWorld = subLevel.getLevel();
            if (subWorld == null) {
                continue;
            }
            BlockHitResult subHit = originalClip(subWorld, subCtx);
            double subDistSqr = subHit.getLocation().distanceToSqr(subCtx.getFrom());
            if (bestDistSqr < 0.0) {
                bestDistSqr = bestHit.getLocation().distanceToSqr(context.getFrom());
            }

            if (LOGGED_SUBLEVEL_HIT.compareAndSet(false, true)) {
                BoundingBox3dc bb = subLevel.boundingBox();
                LOGGER.info(
                        "[oalgocraft-sable] ClientLevel.clip tested sublevel {} bounds=[{},{},{}..{},{},{}] fromLocal=({},{},{}) subHit={} pos={} dist={} vs mainDist={}",
                        subLevel.getClass().getSimpleName(),
                        round2(bb.minX()),
                        round2(bb.minY()),
                        round2(bb.minZ()),
                        round2(bb.maxX()),
                        round2(bb.maxY()),
                        round2(bb.maxZ()),
                        round2(fromLocal.x),
                        round2(fromLocal.y),
                        round2(fromLocal.z),
                        subHit.getType(),
                        subHit.getBlockPos(),
                        round2(Math.sqrt(subDistSqr)),
                        round2(bestDistSqr == Double.MAX_VALUE ? Double.MAX_VALUE : Math.sqrt(bestDistSqr)));
            }

            if (SableClipMath.isCloserHit(bestHit.getType(), bestDistSqr, subHit.getType(), subDistSqr)) {
                bestHit = subHit;
                bestDistSqr = subDistSqr;
            }
        }

        return bestHit;
    }

    private static Pose3dc getPose(Level level, SubLevel subLevel) {
        if ((Object) level instanceof LevelPoseProviderExtension ext) {
            Pose3dc pose = ext.sable$getPose(subLevel);
            if (pose != null) {
                return pose;
            }
        }
        return subLevel.logicalPose();
    }

    private static ClipContext copyContext(ClipContext source, Vec3 from, Vec3 to) {
        OalgoClipContextAccessor acc = (OalgoClipContextAccessor) (Object) source;
        return new ClipContext(from, to, acc.oalgo$getBlock(), acc.oalgo$getFluid(), acc.oalgo$getCollisionContext());
    }

    private static BlockHitResult originalClip(BlockGetter getter, ClipContext context) {
        return BlockGetter.traverseBlocks(
                context.getFrom(),
                context.getTo(),
                context,
                (ctx, pos) -> {
                    BlockState blockState = getter.getBlockState(pos);
                    FluidState fluidState = getter.getFluidState(pos);
                    Vec3 from = ctx.getFrom();
                    Vec3 to = ctx.getTo();
                    VoxelShape blockShape = ctx.getBlockShape(blockState, getter, pos);
                    BlockHitResult blockHit = getter.clipWithInteractionOverride(from, to, pos, blockShape, blockState);
                    VoxelShape fluidShape = ctx.getFluidShape(fluidState, getter, pos);
                    BlockHitResult fluidHit = fluidShape.clip(from, to, pos);
                    double blockDistSqr = blockHit == null ? Double.MAX_VALUE : from.distanceToSqr(blockHit.getLocation());
                    double fluidDistSqr = fluidHit == null ? Double.MAX_VALUE : from.distanceToSqr(fluidHit.getLocation());
                    return blockDistSqr <= fluidDistSqr ? blockHit : fluidHit;
                },
                ctx -> {
                    Vec3 diff = ctx.getFrom().subtract(ctx.getTo());
                    return BlockHitResult.miss(
                            ctx.getTo(),
                            Direction.getApproximateNearest(diff.x, diff.y, diff.z),
                            BlockPos.containing(ctx.getTo()));
                });
    }

    private static boolean detectSableBlockGetterClip() {
        for (Method m : BlockGetter.class.getDeclaredMethods()) {
            if (m.getName().contains("originalClip")) {
                return true;
            }
        }
        return false;
    }

    private static void logInterfaceStateOnce() {
        if (!LOGGED_INTERFACE_STATE.compareAndSet(false, true)) {
            return;
        }
        String bgMethods = Arrays.stream(BlockGetter.class.getDeclaredMethods())
                .map(Method::getName)
                .collect(Collectors.joining(", "));
        String balMethods = Arrays.stream(BlockAndLightGetter.class.getDeclaredMethods())
                .map(Method::getName)
                .collect(Collectors.joining(", "));
        LOGGER.info(
                "[oalgocraft-sable] BlockGetter hasSableClip={} methods=[{}] | BlockAndLightGetter methods=[{}]",
                HAS_SABLE_BLOCK_GETTER_CLIP,
                bgMethods,
                balMethods);
    }

    private static double round2(double value) {
        return Math.rint(value * 100.0) / 100.0;
    }
}
