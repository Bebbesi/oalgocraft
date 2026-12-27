package com.oalgocraft.core.dh;

import java.io.File;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.BiomeManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Automatically wipes stale Distant Horizons SQLite cache files when a world's seed changes
 * (covering Client MP, Client SP, and Dedicated Server) while strictly preserving all non-DH
 * files in {@code saveDir} (such as vanilla {@code world/data/*.dat}).
 */
public final class DhSeedCacheGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger(DhSeedCacheGuard.class);
    public static final String MARKER_FILE_NAME = ".oalgo-dh-seed";
    private static final String MARKER_PREFIX = "v1:";

    private static final Object SEED_SHARING_LOCK = new Object();
    private static final Object[] DIR_LOCK_STRIPES = createLockStripes(64);
    private static volatile boolean seedSharingChecked;
    private static volatile Method seedSharingSharedBasis;
    private static volatile Method worldBasisSeed;

    private static Object[] createLockStripes(int count) {
        Object[] stripes = new Object[count];
        for (int i = 0; i < count; i++) {
            stripes[i] = new Object();
        }
        return stripes;
    }

    private static Object lockForDir(Path dirPath) {
        Path normalized = dirPath.toAbsolutePath().normalize();
        return DIR_LOCK_STRIPES[Math.floorMod(normalized.hashCode(), DIR_LOCK_STRIPES.length)];
    }

    private DhSeedCacheGuard() {}

    /**
     * Extracts a deterministic 64-bit world seed hash from the wrapped Minecraft level:
     * <ol>
     *   <li>{@link ServerLevel} (Dedicated Server / SP integrated server):
     *       {@link BiomeManager#obfuscateSeed(long)} of {@link ServerLevel#getSeed()}.</li>
     *   <li>Client {@link Level} (MC 26.4 removed {@code Level#getBiomeManager()} and
     *       {@code CommonPlayerSpawnInfo#seed}): checks DistantHorizonsSeedGen's
     *       {@code SeedSharing#sharedBasis(ResourceKey)} (MP) and integrated server
     *       {@code Minecraft#getSingleplayerServer()} (SP), falling back to
     *       {@code fallbackHashedSeed}.</li>
     * </ol>
     */
    public static long extractSeedHash(Object wrappedMcLevel, long fallbackHashedSeed) {
        if (wrappedMcLevel instanceof ServerLevel sl) {
            return BiomeManager.obfuscateSeed(sl.getSeed());
        }
        if (wrappedMcLevel instanceof Level lvl) {
            ResourceKey<Level> dim = lvl.dimension();
            long mpHash = extractFromSeedSharing(dim);
            if (mpHash != 0L) {
                return mpHash;
            }
            long spHash = extractFromSingleplayerServer(dim);
            if (spHash != 0L) {
                return spHash;
            }
        }
        return fallbackHashedSeed;
    }

    private static long extractFromSeedSharing(ResourceKey<Level> dimension) {
        if (dimension == null) {
            return 0L;
        }
        if (!seedSharingChecked) {
            synchronized (SEED_SHARING_LOCK) {
                if (!seedSharingChecked) {
                    try {
                        Class<?> sharingCls = Class.forName("mobius.seedrenderer.net.SeedSharing");
                        Method sharedBasis = sharingCls.getMethod("sharedBasis", ResourceKey.class);
                        Class<?> basisCls = Class.forName("mobius.seedrenderer.dh.WorldBasis");
                        Method seedMethod = basisCls.getMethod("seed");
                        // Publish method handles before setting the checked flag so concurrent
                        // callers never observe seedSharingChecked == true with null handles.
                        seedSharingSharedBasis = sharedBasis;
                        worldBasisSeed = seedMethod;
                        seedSharingChecked = true;
                    } catch (ClassNotFoundException | NoSuchMethodException | LinkageError ignored) {
                        seedSharingChecked = true;
                    } catch (Throwable ignored) {
                        return 0L;
                    }
                }
            }
        }
        try {
            Method sharedBasis = seedSharingSharedBasis;
            Method seedMethod = worldBasisSeed;
            if (sharedBasis != null && seedMethod != null) {
                Object basis = sharedBasis.invoke(null, dimension);
                if (basis != null) {
                    long seed = (Long) seedMethod.invoke(basis);
                    return BiomeManager.obfuscateSeed(seed);
                }
            }
        } catch (Throwable ignored) {
            // SeedGen not yet synced for this dimension; fall through cleanly.
        }
        return 0L;
    }

    private static long extractFromSingleplayerServer(ResourceKey<Level> dimension) {
        if (dimension == null) {
            return 0L;
        }
        try {
            Class<?> mcCls = Class.forName("net.minecraft.client.Minecraft");
            Object mc = mcCls.getMethod("getInstance").invoke(null);
            if (mc == null) {
                return 0L;
            }
            Object srvObj = mcCls.getMethod("getSingleplayerServer").invoke(mc);
            if (srvObj instanceof MinecraftServer srv) {
                ServerLevel sl = srv.getLevel(dimension);
                if (sl != null) {
                    return BiomeManager.obfuscateSeed(sl.getSeed());
                }
            }
        } catch (Throwable ignored) {
            // Dedicated server (no client classes) or multiplayer (no integrated server).
        }
        return 0L;
    }

    public static String formatMarker(long seedHash) {
        return String.format(Locale.ROOT, "%s%016x\n", MARKER_PREFIX, seedHash);
    }

    static boolean isDhSqliteFile(String fileName) {
        if (fileName == null) {
            return false;
        }
        return fileName.equals("DistantHorizons.sqlite")
                || fileName.equals("DistantHorizons.sqlite-wal")
                || fileName.equals("DistantHorizons.sqlite-shm")
                || fileName.equals("DistantHorizons.sqlite-journal")
                || fileName.startsWith("DistantHorizons.sqlite.corrupted");
    }

    /**
     * Verifies {@code .oalgo-dh-seed} inside {@code saveDir} before DH opens SQLite.
     *
     * @return {@code true} if stale DH SQLite files were wiped due to seed mismatch, {@code false} otherwise.
     */
    public static boolean ensureSeedMatches(File saveDir, long seedHash, String levelId) {
        if (saveDir == null || seedHash == 0L) {
            return false;
        }

        Path dirPath = saveDir.toPath();
        Path markerPath = dirPath.resolve(MARKER_FILE_NAME);
        String expectedLine = String.format(Locale.ROOT, "%s%016x", MARKER_PREFIX, seedHash);

        synchronized (lockForDir(dirPath)) {
            if (Files.isRegularFile(markerPath)) {
                String existingRaw;
                try {
                    existingRaw = Files.readString(markerPath, StandardCharsets.UTF_8).trim();
                } catch (IOException e) {
                    LOGGER.warn("[OalgoCraft] Failed reading {} in {}: {}", MARKER_FILE_NAME, dirPath, e.toString());
                    return false;
                }
                if (expectedLine.equals(existingRaw)) {
                    return false;
                }

                LOGGER.info(
                        "[OalgoCraft] Distant Horizons world seed changed (old={}, new={}) for {} ({}) — deleting stale DH SQLite cache",
                        existingRaw, expectedLine, dirPath, levelId);
                deleteDhSqliteFiles(dirPath);
                writeMarkerAtomically(dirPath, markerPath, formatMarker(seedHash));
                return true;
            }

            // First run / upgrade: record current seed without wiping an unmarked pre-existing DB.
            writeMarkerAtomically(dirPath, markerPath, formatMarker(seedHash));
            return false;
        }
    }

    private static void deleteDhSqliteFiles(Path dirPath) {
        File[] children = dirPath.toFile().listFiles();
        if (children == null) {
            return;
        }
        for (File child : children) {
            if (child.isFile() && isDhSqliteFile(child.getName())) {
                try {
                    Files.deleteIfExists(child.toPath());
                } catch (IOException e) {
                    LOGGER.warn("[OalgoCraft] Failed deleting stale DH cache file {}: {}", child.getAbsolutePath(), e.toString());
                }
            }
        }
    }

    private static void writeMarkerAtomically(Path dirPath, Path markerPath, String content) {
        Path tmpPath = null;
        try {
            Files.createDirectories(dirPath);
            tmpPath = dirPath.resolve(
                    MARKER_FILE_NAME + ".tmp." + Thread.currentThread().threadId() + "." + System.nanoTime());
            Files.writeString(tmpPath, content, StandardCharsets.UTF_8);
            try {
                Files.move(tmpPath, markerPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tmpPath, markerPath, StandardCopyOption.REPLACE_EXISTING);
            }
            tmpPath = null;
        } catch (IOException e) {
            LOGGER.warn("[OalgoCraft] Failed writing {} in {}: {}", MARKER_FILE_NAME, dirPath, e.toString());
        } finally {
            if (tmpPath != null) {
                try {
                    Files.deleteIfExists(tmpPath);
                } catch (IOException ignored) {
                }
            }
        }
    }
}
