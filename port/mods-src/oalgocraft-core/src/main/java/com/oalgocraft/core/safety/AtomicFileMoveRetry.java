package com.oalgocraft.core.safety;

import com.mojang.logging.LogUtils;
import java.io.IOException;
import java.nio.file.AccessDeniedException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.CopyOption;
import java.nio.file.DirectoryNotEmptyException;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.FileSystemException;
import java.nio.file.NoSuchFileException;
import java.nio.file.NotDirectoryException;
import java.nio.file.Path;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.ReentrantLock;
import org.slf4j.Logger;

/**
 * Bounded Windows-safe retry and per-target-path serialization guard for
 * {@code net.neoforged.neoforge.common.IOUtilities#atomicWrite}.
 *
 * <p>On Windows NTFS, {@code Files.move(tmp, target, ATOMIC_MOVE)} delegates to
 * {@code MoveFileExW(MOVEFILE_REPLACE_EXISTING)} which immediately fails with
 * {@link AccessDeniedException} (or a sharing-violation {@link FileSystemException}) whenever
 * another reader (such as SimpleBackups pre-copying {@code world/} or an antivirus scanner)
 * momentarily holds a handle on {@code target}. Vanilla {@code Util.safeReplaceOrMoveFile}
 * retries up to 10 times, whereas NeoForge's {@code IOUtilities.atomicWrite} previously failed
 * on the first attempt, causing {@code SavedDataStorage} save errors (e.g.
 * {@code baguettelib/player_activity.dat}).</p>
 *
 * <p>Kill-switch: {@code -Doalgocraft.io.atomicMoveRetry=false}</p>
 */
public final class AtomicFileMoveRetry {
    private static final Logger LOGGER = LogUtils.getLogger();

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.io.atomicMoveRetry", "true"));

    private static final int STRIPE_COUNT = 256;
    private static final int STRIPE_MASK = STRIPE_COUNT - 1;
    private static final ReentrantLock[] PATH_STRIPES = createStripes();

    /**
     * Bounded progressive backoff schedule across 8 retries (9 total attempts, ~1.975 s max wait):
     * rides out brief SimpleBackups / Defender read locks without stalling shutdown or IO workers.
     */
    static final long[] DEFAULT_BACKOFF_MS = {15L, 30L, 60L, 120L, 250L, 500L, 500L, 500L};

    private static final AtomicLong TOTAL_RETRIES = new AtomicLong();
    private static final AtomicLong TOTAL_RECOVERIES = new AtomicLong();
    private static final AtomicLong TOTAL_EXHAUSTED = new AtomicLong();

    private AtomicFileMoveRetry() {
    }

    @FunctionalInterface
    public interface MoveOp {
        Path move(Path source, Path target, CopyOption[] options) throws IOException;
    }

    @FunctionalInterface
    interface SleepOp {
        void sleep(long millis) throws InterruptedException;
    }

    /**
     * Executes {@code moveOp} under a per-target-path striped lock, retrying transient Windows
     * file-lock exceptions with bounded progressive backoff.
     */
    public static Path moveWithRetry(
            Path source,
            Path target,
            CopyOption[] options,
            MoveOp moveOp
    ) throws IOException {
        return moveWithRetry(source, target, options, moveOp, DEFAULT_BACKOFF_MS, Thread::sleep, ENABLED);
    }

    static Path moveWithRetry(
            Path source,
            Path target,
            CopyOption[] options,
            MoveOp moveOp,
            long[] backoffMs,
            SleepOp sleeper,
            boolean enabled
    ) throws IOException {
        if (!enabled) {
            return moveOp.move(source, target, options);
        }

        ReentrantLock stripeLock = lockFor(target);
        stripeLock.lock();
        try {
            long[] delays = backoffMs != null ? backoffMs : DEFAULT_BACKOFF_MS;
            int attempt = 0;
            while (true) {
                try {
                    Path moved = moveOp.move(source, target, options);
                    if (attempt > 0) {
                        TOTAL_RECOVERIES.incrementAndGet();
                        LOGGER.debug(
                                "[oalgocraft] Recovered transient file move lock for {} after {} retry attempt(s)",
                                target != null ? target.getFileName() : "unknown",
                                attempt);
                    }
                    return moved;
                } catch (IOException ex) {
                    if (attempt >= delays.length || !isRetryableMoveException(ex)) {
                        if (attempt > 0) {
                            TOTAL_EXHAUSTED.incrementAndGet();
                        }
                        throw ex;
                    }
                    long waitMs = Math.max(1L, delays[attempt]);
                    attempt++;
                    TOTAL_RETRIES.incrementAndGet();
                    try {
                        sleeper.sleep(waitMs);
                    } catch (InterruptedException ie) {
                        Thread.currentThread().interrupt();
                        TOTAL_EXHAUSTED.incrementAndGet();
                        ex.addSuppressed(ie);
                        throw ex;
                    }
                }
            }
        } finally {
            stripeLock.unlock();
        }
    }

    /**
     * Identifies transient Windows file-lock/sharing exceptions that merit bounded retry.
     *
     * <p>Never retries structural/permanent errors such as {@link AtomicMoveNotSupportedException}
     * (which {@code IOUtilities.atomicWrite} must immediately catch to fall back to
     * {@code REPLACE_EXISTING}), {@link NoSuchFileException}, or {@link DirectoryNotEmptyException}.</p>
     */
    public static boolean isRetryableMoveException(Throwable error) {
        if (error == null) {
            return false;
        }
        if (error instanceof AtomicMoveNotSupportedException
                || error instanceof NoSuchFileException
                || error instanceof FileAlreadyExistsException
                || error instanceof DirectoryNotEmptyException
                || error instanceof NotDirectoryException) {
            return false;
        }
        if (error instanceof AccessDeniedException) {
            return true;
        }
        if (error instanceof FileSystemException fse) {
            return matchesTransientLockText(fse.getReason()) || matchesTransientLockText(fse.getMessage());
        }
        return false;
    }

    public static long totalRetries() {
        return TOTAL_RETRIES.get();
    }

    public static long totalRecoveries() {
        return TOTAL_RECOVERIES.get();
    }

    public static long totalExhausted() {
        return TOTAL_EXHAUSTED.get();
    }

    static void resetMetricsForTests() {
        TOTAL_RETRIES.set(0L);
        TOTAL_RECOVERIES.set(0L);
        TOTAL_EXHAUSTED.set(0L);
    }

    private static boolean matchesTransientLockText(String text) {
        if (text == null || text.isEmpty()) {
            return false;
        }
        String lower = text.toLowerCase(Locale.ROOT);
        return lower.contains("being used by another process")
                || lower.contains("process cannot access")
                || lower.contains("cannot access the file")
                || lower.contains("sharing violation")
                || lower.contains("lock violation")
                || lower.contains("access is denied");
    }

    private static ReentrantLock lockFor(Path target) {
        int hash = normalizePathKey(target).hashCode();
        // Mix high bits into low stripe index.
        int spread = hash ^ (hash >>> 16);
        return PATH_STRIPES[spread & STRIPE_MASK];
    }

    private static String normalizePathKey(Path target) {
        if (target == null) {
            return "";
        }
        try {
            return target.toAbsolutePath().normalize().toString().toLowerCase(Locale.ROOT);
        } catch (Exception ignored) {
            return target.toString().toLowerCase(Locale.ROOT);
        }
    }

    private static ReentrantLock[] createStripes() {
        ReentrantLock[] locks = new ReentrantLock[STRIPE_COUNT];
        for (int i = 0; i < STRIPE_COUNT; i++) {
            locks[i] = new ReentrantLock();
        }
        return locks;
    }
}
