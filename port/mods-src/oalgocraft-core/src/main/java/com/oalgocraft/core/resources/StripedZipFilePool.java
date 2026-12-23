package com.oalgocraft.core.resources;

import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import net.minecraft.server.packs.resources.IoSupplier;

/**
 * Eliminates {@link ZipFile} monitor contention across parallel {@code Worker-Main-*} threads
 * during resource/model/atlas reload (measured at ~6s monitor wait in Phase 2 JFR).
 *
 * <p>For large archive JARs (&gt;= 4 MiB, e.g. merged suites &amp; Minecraft client JAR that hold
 * &gt;85% of all PNG sprites and JSON models), maintains a lazy 4-stripe {@link ZipFile} array
 * indexed by {@code Thread.currentThread().threadId() & 3}. Extra handles are opened lazily only
 * on concurrent access and closed cleanly via {@link #closeAll()} at the end of
 * {@code ModelManager.apply(...)} so zero extra file descriptors linger during gameplay.
 */
public final class StripedZipFilePool {
    static final int STRIPES = 4;
    static final long MIN_FILE_BYTES = 4L * 1024L * 1024L;

    private static final ConcurrentHashMap<Path, StripeSet> POOL = new ConcurrentHashMap<>(64);
    private static final ConcurrentHashMap<Path, Boolean> ELIGIBLE = new ConcurrentHashMap<>(256);

    private StripedZipFilePool() {}

    public static IoSupplier<InputStream> createSupplier(
            Path jarPath, String entryPath, IoSupplier<InputStream> fallback) {
        if (!OalgoPerfFlags.STRIPED_ZIP_READS || jarPath == null || entryPath == null) {
            return fallback;
        }
        if (!isEligibleArchive(jarPath)) {
            return fallback;
        }
        return () -> openEntry(jarPath, entryPath, fallback);
    }

    static boolean isEligibleArchive(Path jarPath) {
        Boolean cached = ELIGIBLE.get(jarPath);
        if (cached != null) {
            return cached;
        }
        boolean ok = false;
        try {
            ok = Files.isRegularFile(jarPath) && Files.size(jarPath) >= MIN_FILE_BYTES;
        } catch (IOException ignored) {
            ok = false;
        }
        ELIGIBLE.putIfAbsent(jarPath, ok);
        return ok;
    }

    static InputStream openEntry(Path jarPath, String entryPath, IoSupplier<InputStream> fallback)
            throws IOException {
        int stripe = (int) (Thread.currentThread().threadId() & (STRIPES - 1));
        if (stripe == 0) {
            // Stripe 0 uses the pack's own primary ZipFile to avoid opening a duplicate handle.
            return fallback.get();
        }
        StripeSet set = POOL.computeIfAbsent(jarPath, StripeSet::new);
        ZipFile zf = set.getOrOpen(stripe);
        if (zf != null) {
            try {
                ZipEntry entry = zf.getEntry(entryPath);
                if (entry != null) {
                    return zf.getInputStream(entry);
                }
            } catch (IllegalStateException | IOException ignored) {
                // Pool was closed concurrently by closeAll(); fall through transparently to fallback.
            }
        }
        return fallback.get();
    }

    public static void closeArchive(Path jarPath) {
        if (jarPath == null) {
            return;
        }
        StripeSet set = POOL.remove(jarPath);
        if (set != null) {
            set.closeAll();
        }
    }

    public static void closeAll() {
        for (Path key : POOL.keySet().toArray(Path[]::new)) {
            StripeSet set = POOL.remove(key);
            if (set != null) {
                set.closeAll();
            }
        }
    }

    static int activeArchiveCount() {
        return POOL.size();
    }

    private static final class StripeSet {
        private final File file;
        private final AtomicReferenceArray<ZipFile> stripes = new AtomicReferenceArray<>(STRIPES);
        private volatile boolean closed;

        StripeSet(Path path) {
            this.file = path.toFile();
        }

        ZipFile getOrOpen(int idx) {
            if (closed) {
                return null;
            }
            ZipFile existing = stripes.get(idx);
            if (existing != null) {
                return existing;
            }
            synchronized (this) {
                if (closed) {
                    return null;
                }
                existing = stripes.get(idx);
                if (existing != null) {
                    return existing;
                }
                try {
                    ZipFile opened = new ZipFile(this.file);
                    stripes.set(idx, opened);
                    return opened;
                } catch (IOException ignored) {
                    return null;
                }
            }
        }

        synchronized void closeAll() {
            closed = true;
            for (int i = 0; i < STRIPES; i++) {
                ZipFile zf = stripes.getAndSet(i, null);
                if (zf != null) {
                    try {
                        zf.close();
                    } catch (IOException ignored) {
                        // Best-effort cleanup.
                    }
                }
            }
        }
    }
}
