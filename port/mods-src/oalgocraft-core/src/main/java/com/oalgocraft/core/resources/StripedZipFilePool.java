package com.oalgocraft.core.resources;

import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.io.File;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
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
 * on concurrent access and retired via {@link #closeArchive(Path)} or {@link #closeAll()}.
 *
 * <p>Each returned {@link InputStream} holds a reference on its backing {@link StripeHandle} so
 * closing a {@code PackResources} instance (for example during an integrated server datapack
 * reload) or running {@code ModelManager.apply(...)} never tears down an archive while another
 * thread (such as the client {@code Sound engine} reading a {@code LoopingAudioStream}) is still
 * streaming from it. Once the last active stream closes, the retired {@link ZipFile} is closed
 * immediately so zero extra file descriptors linger.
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
        StripeHandle handle = set.getOrOpen(stripe);
        if (handle != null && handle.tryAcquire()) {
            boolean handedOff = false;
            try {
                ZipEntry entry = handle.zipFile.getEntry(entryPath);
                if (entry != null) {
                    InputStream raw = handle.zipFile.getInputStream(entry);
                    if (raw != null) {
                        handedOff = true;
                        return new TrackedInputStream(raw, handle);
                    }
                }
            } catch (IllegalStateException | IOException ignored) {
                // Pool was retired/closed concurrently; fall through transparently to fallback.
            } finally {
                if (!handedOff) {
                    handle.release();
                }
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
        private final AtomicReferenceArray<StripeHandle> stripes = new AtomicReferenceArray<>(STRIPES);
        private volatile boolean closed;

        StripeSet(Path path) {
            this.file = path.toFile();
        }

        StripeHandle getOrOpen(int idx) {
            if (closed) {
                return null;
            }
            StripeHandle existing = stripes.get(idx);
            if (existing != null) {
                return existing.isRetired() ? null : existing;
            }
            synchronized (this) {
                if (closed) {
                    return null;
                }
                existing = stripes.get(idx);
                if (existing != null) {
                    return existing.isRetired() ? null : existing;
                }
                try {
                    StripeHandle opened = new StripeHandle(new ZipFile(this.file));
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
                StripeHandle handle = stripes.getAndSet(i, null);
                if (handle != null) {
                    handle.retire();
                }
            }
        }
    }

    static final class StripeHandle {
        final ZipFile zipFile;
        private final AtomicInteger activeStreams = new AtomicInteger();
        private final AtomicBoolean closed = new AtomicBoolean();
        private volatile boolean retired;

        StripeHandle(ZipFile zipFile) {
            this.zipFile = zipFile;
        }

        boolean isRetired() {
            return retired;
        }

        boolean tryAcquire() {
            while (true) {
                if (retired) {
                    return false;
                }
                int cur = activeStreams.get();
                if (activeStreams.compareAndSet(cur, cur + 1)) {
                    if (!retired) {
                        return true;
                    }
                    // Raced with retire(): undo increment and close if we were the last holder.
                    release();
                    return false;
                }
            }
        }

        void release() {
            if (activeStreams.decrementAndGet() == 0 && retired) {
                closeQuietly();
            }
        }

        void retire() {
            retired = true;
            if (activeStreams.get() == 0) {
                closeQuietly();
            }
        }

        private void closeQuietly() {
            if (closed.compareAndSet(false, true)) {
                try {
                    zipFile.close();
                } catch (IOException ignored) {
                    // Best-effort cleanup.
                }
            }
        }
    }

    private static final class TrackedInputStream extends FilterInputStream {
        private final StripeHandle handle;
        private final AtomicBoolean released = new AtomicBoolean();

        TrackedInputStream(InputStream in, StripeHandle handle) {
            super(in);
            this.handle = handle;
        }

        @Override
        public void close() throws IOException {
            try {
                super.close();
            } finally {
                if (released.compareAndSet(false, true)) {
                    handle.release();
                }
            }
        }
    }
}
