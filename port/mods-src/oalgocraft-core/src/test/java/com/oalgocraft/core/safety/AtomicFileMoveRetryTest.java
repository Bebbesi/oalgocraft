package com.oalgocraft.core.safety;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AccessDeniedException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.CopyOption;
import java.nio.file.DirectoryNotEmptyException;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.FileSystemException;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class AtomicFileMoveRetryTest {

    @BeforeEach
    void setUp() {
        AtomicFileMoveRetry.resetMetricsForTests();
    }

    @Test
    void succeedsImmediatelyWithoutRetryOrSleep() throws Exception {
        Path src = Path.of("player_activity.dat123.neoforge-tmp");
        Path dst = Path.of("player_activity.dat");
        AtomicInteger attempts = new AtomicInteger();
        List<Long> sleeps = new ArrayList<>();

        Path result = AtomicFileMoveRetry.moveWithRetry(
                src,
                dst,
                new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                (s, t, opts) -> {
                    attempts.incrementAndGet();
                    return t;
                },
                new long[]{10L, 20L, 40L},
                sleeps::add,
                true);

        assertSame(dst, result);
        assertEquals(1, attempts.get());
        assertTrue(sleeps.isEmpty());
        assertEquals(0L, AtomicFileMoveRetry.totalRetries());
        assertEquals(0L, AtomicFileMoveRetry.totalRecoveries());
    }

    @Test
    void recoversFromTransientWindowsAccessDeniedExceptionWithProgressiveBackoff() throws Exception {
        Path src = Path.of("world/data/baguettelib/player_activity.dat1129545.neoforge-tmp");
        Path dst = Path.of("world/data/baguettelib/player_activity.dat");
        AtomicInteger attempts = new AtomicInteger();
        List<Long> sleeps = new ArrayList<>();

        Path result = AtomicFileMoveRetry.moveWithRetry(
                src,
                dst,
                new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                (s, t, opts) -> {
                    int n = attempts.incrementAndGet();
                    if (n <= 3) {
                        throw new AccessDeniedException(s.toString(), t.toString(), "Access denied");
                    }
                    return t;
                },
                new long[]{15L, 30L, 60L, 120L},
                sleeps::add,
                true);

        assertSame(dst, result);
        assertEquals(4, attempts.get());
        assertEquals(List.of(15L, 30L, 60L), sleeps);
        assertEquals(3L, AtomicFileMoveRetry.totalRetries());
        assertEquals(1L, AtomicFileMoveRetry.totalRecoveries());
        assertEquals(0L, AtomicFileMoveRetry.totalExhausted());
    }

    @Test
    void recoversFromTransientSharingViolationFileSystemException() throws Exception {
        Path src = Path.of("tmp.neoforge-tmp");
        Path dst = Path.of("player_activity.dat");
        AtomicInteger attempts = new AtomicInteger();

        Path result = AtomicFileMoveRetry.moveWithRetry(
                src,
                dst,
                new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                (s, t, opts) -> {
                    if (attempts.incrementAndGet() == 1) {
                        throw new FileSystemException(
                                s.toString(),
                                t.toString(),
                                "The process cannot access the file because it is being used by another process");
                    }
                    return t;
                },
                new long[]{5L, 10L},
                ms -> {
                },
                true);

        assertSame(dst, result);
        assertEquals(2, attempts.get());
        assertEquals(1L, AtomicFileMoveRetry.totalRetries());
        assertEquals(1L, AtomicFileMoveRetry.totalRecoveries());
    }

    @Test
    void doesNotRetryNonTransientMoveExceptions() {
        Path src = Path.of("tmp.neoforge-tmp");
        Path dst = Path.of("target.dat");
        IOException[] nonRetryable = {
                new AtomicMoveNotSupportedException(src.toString(), dst.toString(), "unsupported"),
                new NoSuchFileException(src.toString()),
                new FileAlreadyExistsException(dst.toString()),
                new DirectoryNotEmptyException(dst.toString()),
                new IOException("disk full")
        };

        for (IOException expected : nonRetryable) {
            assertFalse(AtomicFileMoveRetry.isRetryableMoveException(expected),
                    "Must not retry " + expected.getClass().getSimpleName());
            AtomicInteger attempts = new AtomicInteger();
            IOException thrown = assertThrows(IOException.class, () ->
                    AtomicFileMoveRetry.moveWithRetry(
                            src,
                            dst,
                            new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                            (s, t, opts) -> {
                                attempts.incrementAndGet();
                                throw expected;
                            },
                            new long[]{5L, 10L, 20L},
                            ms -> {
                            },
                            true));
            assertSame(expected, thrown);
            assertEquals(1, attempts.get(), "Non-retryable exception must fail fast on attempt 1");
        }
    }

    @Test
    void exhaustsBoundedRetriesAndRethrowsAccessDeniedException() {
        Path src = Path.of("tmp.neoforge-tmp");
        Path dst = Path.of("player_activity.dat");
        AtomicInteger attempts = new AtomicInteger();
        List<Long> sleeps = new ArrayList<>();

        assertThrows(AccessDeniedException.class, () ->
                AtomicFileMoveRetry.moveWithRetry(
                        src,
                        dst,
                        new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                        (s, t, opts) -> {
                            attempts.incrementAndGet();
                            throw new AccessDeniedException(s.toString(), t.toString(), "still locked");
                        },
                        new long[]{10L, 20L, 40L},
                        sleeps::add,
                        true));

        assertEquals(4, attempts.get());
        assertEquals(List.of(10L, 20L, 40L), sleeps);
        assertEquals(3L, AtomicFileMoveRetry.totalRetries());
        assertEquals(0L, AtomicFileMoveRetry.totalRecoveries());
        assertEquals(1L, AtomicFileMoveRetry.totalExhausted());
    }

    @Test
    void interruptDuringBackoffAbortsImmediatelyAndRestoresInterruptFlag() {
        Path src = Path.of("tmp.neoforge-tmp");
        Path dst = Path.of("player_activity.dat");
        AtomicInteger attempts = new AtomicInteger();

        try {
            assertThrows(AccessDeniedException.class, () ->
                    AtomicFileMoveRetry.moveWithRetry(
                            src,
                            dst,
                            new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                            (s, t, opts) -> {
                                attempts.incrementAndGet();
                                throw new AccessDeniedException(s.toString(), t.toString(), "locked");
                            },
                            new long[]{10L, 20L, 40L},
                            ms -> {
                                throw new InterruptedException("shutdown");
                            },
                            true));
            assertEquals(1, attempts.get());
            assertTrue(Thread.currentThread().isInterrupted(), "Must preserve thread interrupt status");
        } finally {
            Thread.interrupted();
        }
    }

    @Test
    void killSwitchDisablesRetry() {
        Path src = Path.of("tmp.neoforge-tmp");
        Path dst = Path.of("player_activity.dat");
        AtomicInteger attempts = new AtomicInteger();

        assertThrows(AccessDeniedException.class, () ->
                AtomicFileMoveRetry.moveWithRetry(
                        src,
                        dst,
                        new CopyOption[]{StandardCopyOption.ATOMIC_MOVE},
                        (s, t, opts) -> {
                            attempts.incrementAndGet();
                            throw new AccessDeniedException(s.toString(), t.toString(), "locked");
                        },
                        new long[]{10L, 20L},
                        ms -> {
                        },
                        false));
        assertEquals(1, attempts.get());
    }

    @Test
    void concurrentRealFilesystemMovesSerializeCleanlyWithoutCorruption(@TempDir Path tempDir) throws Exception {
        Path target = tempDir.resolve("player_activity.dat");
        Files.writeString(target, "initial", StandardCharsets.UTF_8);

        int workers = 8;
        int iterationsPerWorker = 10;
        ExecutorService pool = Executors.newFixedThreadPool(workers);
        try {
            List<Callable<Void>> tasks = new ArrayList<>();
            for (int w = 0; w < workers; w++) {
                final int workerId = w;
                tasks.add(() -> {
                    for (int i = 0; i < iterationsPerWorker; i++) {
                        Path tmp = Files.createTempFile(tempDir, "player_activity.dat", ".neoforge-tmp");
                        String payload = "worker-" + workerId + "-iter-" + i;
                        Files.writeString(tmp, payload, StandardCharsets.UTF_8);
                        AtomicFileMoveRetry.moveWithRetry(
                                tmp,
                                target,
                                new CopyOption[]{StandardCopyOption.REPLACE_EXISTING},
                                Files::move);
                    }
                    return null;
                });
            }
            List<Future<Void>> futures = pool.invokeAll(tasks);
            for (Future<Void> f : futures) {
                f.get();
            }
        } finally {
            pool.shutdownNow();
        }

        String finalContent = Files.readString(target, StandardCharsets.UTF_8);
        assertTrue(finalContent.startsWith("worker-"), "Expected valid final payload, got: " + finalContent);
        try (var stream = Files.list(tempDir)) {
            long leftoverTmp = stream.filter(p -> p.getFileName().toString().endsWith(".neoforge-tmp")).count();
            assertEquals(0L, leftoverTmp, "No stray .neoforge-tmp files should remain");
        }
    }

    @Test
    void mixinRegisteredUnconditionallyAndUsesWrapOperationWithoutOverwrite() throws Exception {
        ClassLoader cl = AtomicFileMoveRetry.class.getClassLoader();
        String mixinsJson;
        try (InputStream in = cl.getResourceAsStream("oalgocraft.mixins.json")) {
            assertTrue(in != null, "oalgocraft.mixins.json must be on test classpath");
            mixinsJson = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
        assertTrue(mixinsJson.contains("\"IOUtilitiesAtomicMoveRetryMixin\""),
                "IOUtilitiesAtomicMoveRetryMixin must be registered in oalgocraft.mixins.json");

        String mixinBytecode;
        try (InputStream in = cl.getResourceAsStream(
                "com/oalgocraft/core/mixin/IOUtilitiesAtomicMoveRetryMixin.class")) {
            assertTrue(in != null, "IOUtilitiesAtomicMoveRetryMixin.class must be on test classpath");
            mixinBytecode = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
        }
        assertTrue(mixinBytecode.contains("WrapOperation"), "Must use MixinExtras @WrapOperation");
        assertFalse(mixinBytecode.contains("org/spongepowered/asm/mixin/Overwrite"),
                "Must never use @Overwrite");
        assertTrue(mixinBytecode.contains("moveWithRetry"),
                "Must delegate to AtomicFileMoveRetry.moveWithRetry");
        assertTrue(mixinBytecode.contains("net/neoforged/neoforge/common/IOUtilities"),
                "Must target net.neoforged.neoforge.common.IOUtilities");

        // Verify NeoForge's IOUtilities.atomicWrite actually invokes Files.move on this MC 26.4 classpath.
        try (InputStream ioIn = cl.getResourceAsStream("net/neoforged/neoforge/common/IOUtilities.class")) {
            assertTrue(ioIn != null, "IOUtilities.class must be on test classpath");
            var cn = new org.objectweb.asm.tree.ClassNode();
            new org.objectweb.asm.ClassReader(ioIn.readAllBytes()).accept(cn, 0);
            int moveInvokes = 0;
            for (var m : cn.methods) {
                if ("atomicWrite".equals(m.name)
                        && "(Ljava/nio/file/Path;Lnet/neoforged/neoforge/common/IOUtilities$WriteCallback;)V".equals(m.desc)) {
                    for (var insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn instanceof org.objectweb.asm.tree.MethodInsnNode call
                                && "java/nio/file/Files".equals(call.owner)
                                && "move".equals(call.name)
                                && "(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;".equals(call.desc)) {
                            moveInvokes++;
                        }
                    }
                }
            }
            assertEquals(2, moveInvokes,
                    "Expected IOUtilities.atomicWrite to contain both ATOMIC_MOVE and REPLACE_EXISTING Files.move calls");
        }
    }
}
