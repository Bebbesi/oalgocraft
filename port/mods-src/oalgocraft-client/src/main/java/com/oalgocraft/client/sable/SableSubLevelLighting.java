package com.oalgocraft.client.sable;

import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.Pose3dc;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.LightLayer;
import org.joml.Vector3dc;

/**
 * Computes and merges main-world {@link LightLayer#BLOCK} light onto Sable sublevel geometry and
 * block entities.
 *
 * <p>Sable's sublevels live in remote plot chunks where {@code LightLayer.BLOCK == 0} unless the
 * contraption carries its own light sources. Sable scales {@code LightLayer.SKY} from the main
 * world but never incorporates the main world's {@code LightLayer.BLOCK}, causing contraptions
 * assembled indoors (e.g. a Create Aeronautics Physics Assembler inside a torch-lit base) to
 * render with packed light {@code 0} (completely dark/unlit).
 */
public final class SableSubLevelLighting {
    private static final int BLOCK_LIGHT_MASK = 0x000000F0;
    private static final ThreadLocal<BlockPos.MutableBlockPos> CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private SableSubLevelLighting() {}

    /**
     * Merges {@code worldBlockLight} (0..15) into a Minecraft packed light coordinate
     * ({@code (block << 4) | (sky << 20)}), keeping {@code max(plotBlockLight, worldBlockLight)}
     * and preserving sky light and all other bits unchanged.
     */
    public static int mergeBlockLight(int packedLight, int worldBlockLight) {
        int clampedWorld = Math.max(0, Math.min(15, worldBlockLight));
        int plotBlock = (packedLight >>> 4) & 0xF;
        if (clampedWorld <= plotBlock) {
            return packedLight;
        }
        return (packedLight & ~BLOCK_LIGHT_MASK) | (clampedWorld << 4);
    }

    /**
     * Samples the main world's {@link LightLayer#BLOCK} light at a Sable sublevel's world position.
     */
    public static int sampleWorldBlockLight(ClientLevel level, BoundingBox3dc bounds, Pose3dc pose) {
        if (level == null) {
            return 0;
        }
        int light = 0;
        BlockPos.MutableBlockPos cursor = CURSOR.get();
        if (bounds != null) {
            double minX = bounds.minX();
            double minY = bounds.minY();
            double minZ = bounds.minZ();
            double maxX = bounds.maxX();
            double maxY = bounds.maxY();
            double maxZ = bounds.maxZ();
            if (isFinite(minX, minY, minZ, maxX, maxY, maxZ) && bounds.volume() > 0.0) {
                double cx = (minX + maxX) * 0.5;
                double cy = (minY + maxY) * 0.5;
                double cz = (minZ + maxZ) * 0.5;
                light = Math.max(light, blockLightAt(level, cursor, cx, cy, cz));
                light = Math.max(light, blockLightAt(level, cursor, cx, maxY + 0.1, cz));
                light = Math.max(light, blockLightAt(level, cursor, cx, minY + 0.1, cz));
                if (bounds.volume() >= 9.0) {
                    double sampleY = cy + 0.1;
                    light = Math.max(light, blockLightAt(level, cursor, minX, sampleY, minZ));
                    light = Math.max(light, blockLightAt(level, cursor, maxX, sampleY, minZ));
                    light = Math.max(light, blockLightAt(level, cursor, minX, sampleY, maxZ));
                    light = Math.max(light, blockLightAt(level, cursor, maxX, sampleY, maxZ));
                }
                if (light == 0) {
                    light = Math.max(light, blockLightAt(level, cursor, cx, cy + 1.0, cz));
                    light = Math.max(light, blockLightAt(level, cursor, cx, cy - 1.0, cz));
                    light = Math.max(light, blockLightAt(level, cursor, cx + 1.0, cy, cz));
                    light = Math.max(light, blockLightAt(level, cursor, cx - 1.0, cy, cz));
                    light = Math.max(light, blockLightAt(level, cursor, cx, cy, cz + 1.0));
                    light = Math.max(light, blockLightAt(level, cursor, cx, cy, cz - 1.0));
                }
                return Math.max(0, Math.min(15, light));
            }
        }
        if (pose != null) {
            Vector3dc pos = pose.position();
            if (pos != null && Double.isFinite(pos.x()) && Double.isFinite(pos.y()) && Double.isFinite(pos.z())) {
                light = Math.max(light, blockLightAt(level, cursor, pos.x(), pos.y(), pos.z()));
                if (light == 0) {
                    light = Math.max(light, blockLightAt(level, cursor, pos.x(), pos.y() + 1.0, pos.z()));
                }
                if (light == 0) {
                    light = Math.max(light, blockLightAt(level, cursor, pos.x(), pos.y() - 1.0, pos.z()));
                }
            }
        }
        return Math.max(0, Math.min(15, light));
    }

    private static int blockLightAt(ClientLevel level, BlockPos.MutableBlockPos cursor, double x, double y, double z) {
        cursor.set(Math.floor(x), Math.floor(y), Math.floor(z));
        return level.getBrightness(LightLayer.BLOCK, cursor);
    }

    private static boolean isFinite(double a, double b, double c, double d, double e, double f) {
        return Double.isFinite(a)
                && Double.isFinite(b)
                && Double.isFinite(c)
                && Double.isFinite(d)
                && Double.isFinite(e)
                && Double.isFinite(f);
    }
}
