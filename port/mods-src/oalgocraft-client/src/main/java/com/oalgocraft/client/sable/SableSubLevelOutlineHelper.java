package com.oalgocraft.client.sable;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.jspecify.annotations.Nullable;

/**
 * Pure coordinate and selection helpers for projecting vanilla block selection wireframes and
 * Create/Catnip outliner shapes onto Sable / Create Aeronautics subgrids.
 *
 * <p>Kept free of Sable runtime types so unit tests can exercise all math and selection edge cases
 * without Sable on the test classpath.
 */
public final class SableSubLevelOutlineHelper {
    private SableSubLevelOutlineHelper() {}

    /** Pair of a matched client sublevel and the center of the first plot block inside it. */
    public record SubLevelMatch<T>(T subLevel, Vec3 center) {}

    /** Primitive XZ lookup function to avoid boxing on hot render paths. */
    @FunctionalInterface
    public interface SubLevelLookup<T> {
        @Nullable T getContaining(double x, double z);
    }

    /**
     * Computes the camera-relative translation for a block outline when a Sable plot transform is
     * present, falling back to vanilla's {@code (fallbackX, fallbackY, fallbackZ)} when any input
     * is absent.
     */
    public static Vec3 resolveCameraRelativeOrigin(
            double fallbackX,
            double fallbackY,
            double fallbackZ,
            @Nullable Vec3 globalOrigin,
            @Nullable Vec3 cameraPos) {
        if (globalOrigin == null || cameraPos == null) {
            return new Vec3(fallbackX, fallbackY, fallbackZ);
        }
        return globalOrigin.subtract(cameraPos);
    }

    /**
     * Returns whether newly constructed Catnip {@code AABBOutline} instances should default to
     * applying Sable's sublevel projection transform (matching {@code DeployToolMixin}'s opt-out
     * semantics).
     */
    public static boolean shouldDefaultAABBTransform() {
        return true;
    }

    /**
     * Offsets the camera vector passed to Catnip's {@code BlockClusterOutline.render} by Sable's
     * sublevel rotation point so that {@code posePlotToProjected} followed by
     * {@code translate(anchor - camera')} places the cluster at
     * {@code (pose.position - camera) + R(pose.orientation) * (anchor - pose.rotationPoint)}.
     */
    public static @Nullable Vec3 adjustClusterCamera(
            @Nullable Vec3 camera, @Nullable Vec3 subLevelTranslation) {
        if (camera == null || subLevelTranslation == null || Vec3.ZERO.equals(subLevelTranslation)) {
            return camera;
        }
        return camera.add(subLevelTranslation);
    }

    /**
     * Captures immutable representative {@link BlockPos} entries (at most one per XZ chunk) from a
     * cluster selection. Because Sable plots are chunk-aligned, one sample per chunk suffices to
     * locate any containing sublevel while avoiding per-frame full-selection scans or concurrent
     * mutation of caller-owned collections.
     */
    public static List<BlockPos> snapshotChunkRepresentatives(@Nullable Iterable<BlockPos> selection) {
        if (selection == null) {
            return List.of();
        }
        Set<Long> seenChunks = new HashSet<>();
        List<BlockPos> samples = new ArrayList<>();
        try {
            for (BlockPos pos : selection) {
                if (pos == null) {
                    continue;
                }
                long chunkKey = packChunkXZ(pos.getX() >> 4, pos.getZ() >> 4);
                if (seenChunks.add(chunkKey)) {
                    samples.add(pos.immutable());
                }
            }
        } catch (RuntimeException ignored) {
            // Guard against one-shot Iterables already exhausted by BlockClusterOutline's constructor.
        }
        return samples.isEmpty() ? List.of() : List.copyOf(samples);
    }

    /**
     * Finds the first position in {@code positions} whose block center {@code (x + 0.5, z + 0.5)}
     * belongs to a client sublevel.
     */
    public static <T> @Nullable SubLevelMatch<T> findFirstSubLevelMatch(
            @Nullable Iterable<BlockPos> positions,
            @Nullable SubLevelLookup<T> containingLookup) {
        if (positions == null || containingLookup == null) {
            return null;
        }
        for (BlockPos pos : positions) {
            if (pos == null) {
                continue;
            }
            T subLevel = containingLookup.getContaining(pos.getX() + 0.5, pos.getZ() + 0.5);
            if (subLevel != null) {
                return new SubLevelMatch<>(subLevel, Vec3.atCenterOf(pos));
            }
        }
        return null;
    }

    private static long packChunkXZ(int chunkX, int chunkZ) {
        return (((long) chunkX) << 32) ^ (chunkZ & 0xFFFFFFFFL);
    }
}
