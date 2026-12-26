package com.oalgocraft.core.resources;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import java.nio.file.Files;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class StripedZipFilePoolTest {

    @AfterEach
    void cleanup() {
        StripedZipFilePool.resetClientStoppingForTest();
        StripedZipFilePool.closeAll();
    }

    @Test
    void closedPackSkipsPoolReopenAndFallback(@TempDir Path tempDir) throws IOException {
        Path jar = writeSampleZip(tempDir.resolve("sample.jar"));
        AtomicBoolean packClosed = new AtomicBoolean(true);
        AtomicInteger fallbackCalls = new AtomicInteger();

        assertThrows(
                StripedZipFilePool.ArchiveClosedException.class,
                () -> StripedZipFilePool.openEntry(
                        jar,
                        "assets/test/a.json",
                        () -> {
                            fallbackCalls.incrementAndGet();
                            return new ByteArrayInputStream("{}".getBytes(StandardCharsets.UTF_8));
                        },
                        packClosed
                )
        );
        assertEquals(0, fallbackCalls.get(), "Closed pack must not invoke fallback ZipFile");
        assertEquals(0, StripedZipFilePool.activeArchiveCount(), "Closed pack must not reopen StripeSet");
    }

    @Test
    void fallbackZipFileClosedWrapsAsArchiveClosedException(@TempDir Path tempDir) {
        Path jar = tempDir.resolve("missing.jar");
        AtomicBoolean packClosed = new AtomicBoolean(false);
        StripedZipFilePool.markClientStopping();

        StripedZipFilePool.ArchiveClosedException ex = assertThrows(
                StripedZipFilePool.ArchiveClosedException.class,
                () -> StripedZipFilePool.openEntry(
                        jar,
                        "assets/test/a.json",
                        () -> {
                            throw new IllegalStateException("zip file closed");
                        },
                        packClosed
                )
        );
        assertTrue(StripedZipFilePool.isZipFileClosedException(ex));
        assertTrue(StripedZipFilePool.isZipFileClosedException(new IllegalStateException("zip file closed")));
        assertTrue(StripedZipFilePool.isZipFileClosedException(
                new RuntimeException("outer", new IllegalStateException("zip file closed"))));
        assertFalse(StripedZipFilePool.isZipFileClosedException(new IllegalStateException("other error")));
        assertEquals(0, StripedZipFilePool.activeArchiveCount(), "Shutdown must not allocate new StripeSet");
    }

    @Test
    void nonClosedFallbackReadsNormallyDuringShutdown(@TempDir Path tempDir) throws IOException {
        Path jar = writeSampleZip(tempDir.resolve("open.jar"));
        AtomicBoolean packClosed = new AtomicBoolean(false);
        StripedZipFilePool.markClientStopping();

        try (InputStream in = StripedZipFilePool.openEntry(
                jar,
                "assets/test/a.json",
                () -> new ByteArrayInputStream("ok".getBytes(StandardCharsets.UTF_8)),
                packClosed
        )) {
            assertEquals("ok", new String(in.readAllBytes(), StandardCharsets.UTF_8));
        }
        assertEquals(0, StripedZipFilePool.activeArchiveCount());
    }

    @Test
    void openArchiveReadsAndReleasesCleanlyOnWorkerStripe(@TempDir Path tempDir) throws Exception {
        Path jar = writeSampleZip(tempDir.resolve("striped.jar"));
        AtomicBoolean packClosed = new AtomicBoolean(false);
        AtomicInteger fallbackCalls = new AtomicInteger();

        // Try multiple threads so at least one lands on a non-zero stripe (threadId & 3 != 0).
        for (int i = 0; i < 8; i++) {
            AtomicBoolean ok = new AtomicBoolean();
            Thread t = new Thread(() -> {
                try (InputStream in = StripedZipFilePool.openEntry(
                        jar,
                        "assets/test/a.json",
                        () -> {
                            fallbackCalls.incrementAndGet();
                            return new ByteArrayInputStream("fallback".getBytes(StandardCharsets.UTF_8));
                        },
                        packClosed
                )) {
                    String content = new String(in.readAllBytes(), StandardCharsets.UTF_8);
                    ok.set("hello".equals(content) || "fallback".equals(content));
                } catch (IOException e) {
                    throw new RuntimeException(e);
                }
            }, "stripe-worker-" + i);
            t.start();
            t.join(5_000L);
            assertTrue(ok.get());
        }

        StripedZipFilePool.closeArchive(jar);
        assertEquals(0, StripedZipFilePool.activeArchiveCount());
    }

    private static Path writeSampleZip(Path path) throws IOException {
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(path))) {
            zos.putNextEntry(new ZipEntry("assets/test/a.json"));
            zos.write("hello".getBytes(StandardCharsets.UTF_8));
            zos.closeEntry();
        }
        return path;
    }
}
