package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.*;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.lang.reflect.Proxy;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionException;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.locks.LockSupport;
import net.minecraft.server.ServerInterface;
import net.minecraft.server.dedicated.DedicatedServer;
import net.minecraft.server.rcon.thread.GenericThread;
import net.minecraft.server.rcon.thread.RconClient;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.MethodNode;

final class RconShutdownGuardTest {

    @Test
    void mc264TargetSignaturesMatchMixinsExactly() throws Exception {
        // GenericThread fields & methods targeted by GenericThreadMixin
        Field runningField = GenericThread.class.getDeclaredField("running");
        assertTrue(Modifier.isVolatile(runningField.getModifiers()));
        assertSame(boolean.class, runningField.getType());

        Field nameField = GenericThread.class.getDeclaredField("name");
        assertSame(String.class, nameField.getType());

        Field threadField = GenericThread.class.getDeclaredField("thread");
        assertSame(Thread.class, threadField.getType());

        Method gtStart = GenericThread.class.getDeclaredMethod("start");
        assertSame(boolean.class, gtStart.getReturnType());

        Method gtStop = GenericThread.class.getDeclaredMethod("stop");
        assertSame(void.class, gtStop.getReturnType());
        assertTrue(Modifier.isSynchronized(gtStop.getModifiers()));

        // RconClient fields, ctor & methods targeted by RconClientMixin
        Constructor<RconClient> rconCtor =
                RconClient.class.getDeclaredConstructor(ServerInterface.class, String.class, Socket.class);
        assertNotNull(rconCtor);

        Field clientField = RconClient.class.getDeclaredField("client");
        assertSame(Socket.class, clientField.getType());

        Method rconRun = RconClient.class.getDeclaredMethod("run");
        assertSame(void.class, rconRun.getReturnType());

        Method rconStop = RconClient.class.getDeclaredMethod("stop");
        assertSame(void.class, rconStop.getReturnType());

        Method closeSocket = RconClient.class.getDeclaredMethod("closeSocket");
        assertSame(void.class, closeSocket.getReturnType());

        // DedicatedServer method targeted by DedicatedServerRconMixin
        Method runCommand = DedicatedServer.class.getDeclaredMethod("runCommand", String.class);
        assertSame(String.class, runCommand.getReturnType());

        Method executeBlocking = DedicatedServer.class.getMethod("executeBlocking", Runnable.class);
        assertSame(void.class, executeBlocking.getReturnType());
    }

    @Test
    void mixinsContainNoOverwriteAndNoInheritedShadows() throws Exception {
        String[] mixinResources = {
                "/com/oalgocraft/core/mixin/GenericThreadMixin.class",
                "/com/oalgocraft/core/mixin/RconClientMixin.class",
                "/com/oalgocraft/core/mixin/DedicatedServerRconMixin.class"
        };
        for (String res : mixinResources) {
            byte[] bytes;
            try (var in = RconShutdownGuardTest.class.getResourceAsStream(res)) {
                assertNotNull(in, "Missing compiled mixin class: " + res);
                bytes = in.readAllBytes();
            }
            ClassNode cn = new ClassNode();
            new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
            for (MethodNode m : cn.methods) {
                if (m.visibleAnnotations != null) {
                    for (AnnotationNode ann : m.visibleAnnotations) {
                        assertNotEquals(
                                "Lorg/spongepowered/asm/mixin/Overwrite;",
                                ann.desc,
                                res + "#" + m.name + " must not use @Overwrite");
                    }
                }
            }
            if (res.endsWith("RconClientMixin.class")) {
                for (FieldNode f : cn.fields) {
                    assertNotEquals("running", f.name, "Must not @Shadow superclass field GenericThread#running");
                    assertNotEquals("thread", f.name, "Must not @Shadow superclass field GenericThread#thread");
                }
            }
        }
    }

    @Test
    void effectiveSocketTimeoutReplacesInfiniteTimeoutWithBoundedDefault() {
        assertEquals(RconShutdownGuard.DEFAULT_SOCKET_SO_TIMEOUT_MS, RconShutdownGuard.effectiveSocketTimeoutMs(0));
        assertEquals(RconShutdownGuard.DEFAULT_SOCKET_SO_TIMEOUT_MS, RconShutdownGuard.effectiveSocketTimeoutMs(-1));
        assertEquals(1250, RconShutdownGuard.effectiveSocketTimeoutMs(1250));
    }

    @Test
    void shouldRejectCommandWhenNotRunningOrStopped() {
        assertFalse(RconShutdownGuard.shouldRejectCommand(true, false));
        assertTrue(RconShutdownGuard.shouldRejectCommand(false, false));
        assertTrue(RconShutdownGuard.shouldRejectCommand(true, true));
        assertTrue(RconShutdownGuard.shouldRejectCommand(false, true));
    }

    @Test
    void readWhileRunningRetriesTimeoutsForPersistentConnectionsAndExitsOnStop() throws Exception {
        AtomicBoolean running = new AtomicBoolean(true);
        AtomicInteger attempts = new AtomicInteger();

        int bytesRead = RconShutdownGuard.readWhileRunning(running::get, () -> {
            if (attempts.incrementAndGet() <= 3) {
                throw new SocketTimeoutException("idle");
            }
            return 42;
        });
        assertEquals(42, bytesRead);
        assertEquals(4, attempts.get());

        // Now verify stopping exits promptly after the next timeout without hanging.
        attempts.set(0);
        int eof = RconShutdownGuard.readWhileRunning(running::get, () -> {
            if (attempts.incrementAndGet() == 2) {
                running.set(false);
            }
            throw new SocketTimeoutException("idle");
        });
        assertEquals(-1, eof);
        assertEquals(2, attempts.get());
    }

    @Test
    void realLoopbackSocketUnblocksPromptlyWithBoundedTimeoutAndShutdownInput() throws Exception {
        try (ServerSocket server = new ServerSocket(0, 1, InetAddress.getLoopbackAddress());
             Socket clientSide = new Socket(InetAddress.getLoopbackAddress(), server.getLocalPort());
             Socket serverSide = server.accept()) {

            serverSide.setSoTimeout(RconShutdownGuard.effectiveSocketTimeoutMs(0));
            AtomicBoolean running = new AtomicBoolean(true);
            CountDownLatch enteredRead = new CountDownLatch(1);
            AtomicInteger readResult = new AtomicInteger(Integer.MIN_VALUE);

            Thread reader = new Thread(() -> {
                try {
                    BufferedInputStream in = new BufferedInputStream(serverSide.getInputStream());
                    byte[] buf = new byte[64];
                    enteredRead.countDown();
                    readResult.set(RconShutdownGuard.readWhileRunning(
                            running::get,
                            () -> in.read(buf, 0, buf.length)));
                } catch (IOException e) {
                    readResult.set(-2);
                }
            }, "test-rcon-socket-reader");
            RconShutdownGuard.markDaemonBeforeStart(reader);
            assertTrue(reader.isDaemon());
            reader.start();

            assertTrue(enteredRead.await(2, TimeUnit.SECONDS));
            // Let the reader experience at least one idle read window, then shut it down cleanly.
            running.set(false);
            RconShutdownGuard.shutdownSocketInput(serverSide);
            serverSide.close();

            long startNanos = System.nanoTime();
            boolean stoppedCleanly = RconShutdownGuard.stopThreadBounded(
                    "RCON Client /127.0.0.1", reader, 2_000L, 50L, 50L);
            long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);

            assertTrue(stoppedCleanly, "RCON reader thread must terminate cleanly on socket shutdown");
            assertFalse(reader.isAlive());
            assertTrue(elapsedMs < 1_000L, "Expected fast socket unblock, took " + elapsedMs + "ms");
            assertTrue(readResult.get() == -1 || readResult.get() == -2);
        }
    }

    @Test
    void awaitServerCommandCompletesNormallyAndPreservesStopCommandGrace() {
        // Normal command completes cleanly.
        CompletableFuture<Void> normal = CompletableFuture.completedFuture(null);
        assertTrue(RconShutdownGuard.awaitServerCommand(normal, () -> true, () -> false, () -> true, 20L, 200L));

        // /stop command flips running=false while still executing on the current tick; grace window allows it to finish.
        AtomicBoolean running = new AtomicBoolean(true);
        CompletableFuture<Void> stopCmd = new CompletableFuture<>();
        Thread fakeServerTick = new Thread(() -> {
            try {
                Thread.sleep(30L);
                running.set(false);
                Thread.sleep(60L);
                stopCmd.complete(null);
            } catch (InterruptedException ignored) {
            }
        });
        fakeServerTick.setDaemon(true);
        fakeServerTick.start();

        assertTrue(RconShutdownGuard.awaitServerCommand(stopCmd, running::get, () -> false, () -> true, 20L, 400L));
    }

    @Test
    void awaitServerCommandPropagatesExecutionExceptionAsCompletionException() {
        CompletableFuture<Void> failed = new CompletableFuture<>();
        failed.completeExceptionally(new IllegalArgumentException("bad syntax"));

        CompletionException thrown = assertThrows(
                CompletionException.class,
                () -> RconShutdownGuard.awaitServerCommand(failed, () -> true, () -> false, () -> true, 20L, 200L));
        assertInstanceOf(IllegalArgumentException.class, thrown.getCause());
        assertEquals("bad syntax", thrown.getCause().getMessage());
    }

    @Test
    void awaitServerCommandBreaksAbBaShutdownDeadlockWithoutHanging() throws Exception {
        // Reproduce the exact shutdown deadlock: RCON client submits a command whose future will never
        // be drained because the Server thread already exited the tick loop and is stopping RCON.
        CompletableFuture<Void> neverDrained = new CompletableFuture<>();
        AtomicBoolean running = new AtomicBoolean(false);
        AtomicBoolean stopped = new AtomicBoolean(false);
        CountDownLatch waitingOnFuture = new CountDownLatch(1);
        AtomicBoolean commandResult = new AtomicBoolean(true);

        Thread rconWorker = new Thread(() -> {
            waitingOnFuture.countDown();
            boolean ok = RconShutdownGuard.awaitServerCommand(
                    neverDrained, running::get, stopped::get, () -> true, 25L, 2_000L);
            commandResult.set(ok);
        }, "test-rcon-abba-worker");
        RconShutdownGuard.markDaemonBeforeStart(rconWorker);
        rconWorker.start();

        assertTrue(waitingOnFuture.await(2, TimeUnit.SECONDS));
        Thread.sleep(30L);

        long startNanos = System.nanoTime();
        boolean stoppedCleanly = RconShutdownGuard.stopThreadBounded(
                "RCON Client /127.0.0.1", rconWorker, 2_000L, 20L, 50L);
        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);

        assertTrue(stoppedCleanly, "RCON worker must unblock via interrupt instead of deadlocking forever");
        assertFalse(rconWorker.isAlive());
        assertFalse(commandResult.get());
        assertTrue(neverDrained.isCancelled(), "Unrun server task must be cancelled on abort");
        assertTrue(elapsedMs < 500L, "AB-BA deadlock must break promptly, took " + elapsedMs + "ms");
    }

    @Test
    void awaitServerCommandAbortsPromptlyWhenServerStoppedEvenWithoutInterrupt() {
        CompletableFuture<Void> neverDrained = new CompletableFuture<>();
        long startNanos = System.nanoTime();
        boolean completed = RconShutdownGuard.awaitServerCommand(
                neverDrained, () -> false, () -> true, () -> true, 20L, 500L);
        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);

        assertFalse(completed);
        assertTrue(neverDrained.isCancelled());
        assertTrue(elapsedMs < 300L, "Expected fast abort when stopped=true, took " + elapsedMs + "ms");
    }

    @Test
    void stopThreadBoundedAbandonsUninterruptibleThreadWithinBudgetInsteadOfHangingForever() {
        AtomicBoolean release = new AtomicBoolean(false);
        CountDownLatch started = new CountDownLatch(1);
        Thread stubborn = new Thread(() -> {
            started.countDown();
            while (!release.get()) {
                // Intentionally ignore interrupts (simulates uninterruptible native/park hang).
                LockSupport.parkNanos(TimeUnit.MILLISECONDS.toNanos(25L));
                Thread.interrupted();
            }
        }, "test-uninterruptible-generic-thread");
        RconShutdownGuard.markDaemonBeforeStart(stubborn);
        stubborn.start();

        try {
            assertTrue(started.await(2, TimeUnit.SECONDS));
            long startNanos = System.nanoTime();
            boolean stoppedCleanly = RconShutdownGuard.stopThreadBounded(
                    "RCON Client /stubborn", stubborn, 250L, 20L, 50L);
            long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNanos);

            assertFalse(stoppedCleanly, "Uninterruptible thread should time out cleanly");
            assertTrue(elapsedMs >= 200L && elapsedMs < 1_500L,
                    "Expected bounded wait around 250ms, took " + elapsedMs + "ms");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            fail(e);
        } finally {
            release.set(true);
            LockSupport.unpark(stubborn);
        }
    }

    @Test
    void stopThreadBoundedSkipsSelfJoinAndFormatsStack() {
        assertTrue(RconShutdownGuard.stopThreadBounded("null-thread", null));
        assertFalse(RconShutdownGuard.stopThreadBounded("self-thread", Thread.currentThread()));

        String formatted = RconShutdownGuard.formatTopStack(Thread.currentThread().getStackTrace());
        assertNotNull(formatted);
        assertTrue(formatted.contains("RconShutdownGuardTest"));
        assertEquals("empty", RconShutdownGuard.formatTopStack(new StackTraceElement[0]));
    }

    @Test
    void weavedRconClientAndGenericThreadMixinsWorkEndToEndOverLoopback() throws Exception {
        ServerInterface fakeServer = (ServerInterface) Proxy.newProxyInstance(
                ServerInterface.class.getClassLoader(),
                new Class<?>[]{ServerInterface.class},
                (proxy, method, args) -> {
                    if ("runCommand".equals(method.getName())) {
                        return "ok:" + args[0];
                    }
                    if ("toString".equals(method.getName())) {
                        return "FakeServerInterface";
                    }
                    if ("hashCode".equals(method.getName())) {
                        return System.identityHashCode(proxy);
                    }
                    if ("equals".equals(method.getName())) {
                        return proxy == args[0];
                    }
                    throw new UnsupportedOperationException(method.getName());
                }
        );

        try (ServerSocket server = new ServerSocket(0, 1, InetAddress.getLoopbackAddress());
             Socket clientSide = new Socket(InetAddress.getLoopbackAddress(), server.getLocalPort());
             Socket serverSide = server.accept()) {
            clientSide.setSoTimeout(3_000);

            RconClient rconClient = new RconClient(fakeServer, "s3cr3t", serverSide);
            // Proves RconClientMixin @ModifyArg replaced setSoTimeout(0) with DEFAULT_SOCKET_SO_TIMEOUT_MS.
            assertEquals(
                    RconShutdownGuard.DEFAULT_SOCKET_SO_TIMEOUT_MS,
                    serverSide.getSoTimeout(),
                    "RconClientMixin must set bounded SO_TIMEOUT instead of infinite 0");

            assertTrue(rconClient.start());
            Field threadField = GenericThread.class.getDeclaredField("thread");
            threadField.setAccessible(true);
            Thread rconThread = (Thread) threadField.get(rconClient);
            assertNotNull(rconThread);
            // Proves GenericThreadMixin @Inject marked the thread as daemon before start().
            assertTrue(rconThread.isDaemon(), "GenericThreadMixin must mark RCON worker threads as daemon");

            // Idle longer than one SO_TIMEOUT window to prove persistent connections are NOT dropped.
            Thread.sleep(RconShutdownGuard.DEFAULT_SOCKET_SO_TIMEOUT_MS + 150L);
            assertTrue(rconClient.isRunning(), "Idle persistent RCON connection must survive SO_TIMEOUT wakeups");
            assertTrue(rconThread.isAlive());

            // Authenticate and execute a command after the idle window.
            writeRconPacket(clientSide, 10, 3, "s3cr3t");
            int[] authHdr = readRconHeader(clientSide.getInputStream());
            assertEquals(10, authHdr[0], "Expected matching auth request id");
            assertEquals(2, authHdr[1], "Expected SERVERDATA_AUTH_RESPONSE");

            writeRconPacket(clientSide, 11, 2, "list");
            String response = readRconResponsePayload(clientSide.getInputStream(), 11);
            assertEquals("ok:list", response);

            // Stop while idle in read() and assert rapid shutdown.
            long stopStart = System.nanoTime();
            rconClient.stop();
            long stopMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - stopStart);
            assertFalse(rconThread.isAlive(), "RconClient worker must terminate on stop()");
            assertTrue(stopMs < 1_000L, "RconClient.stop() should complete promptly, took " + stopMs + "ms");
        }
    }

    @Test
    void weavedGenericThreadStopInterruptsPromptlyWithoutOneSecondVanillaDelay() throws Exception {
        CountDownLatch enteredSleep = new CountDownLatch(1);
        GenericThread sleepingThread = new GenericThread("RCON Test Sleeper") {
            @Override
            public void run() {
                enteredSleep.countDown();
                try {
                    Thread.sleep(60_000L);
                } catch (InterruptedException ignored) {
                    // Expected prompt interrupt from GenericThreadMixin bounded stop.
                }
            }
        };

        assertTrue(sleepingThread.start());
        assertTrue(enteredSleep.await(2, TimeUnit.SECONDS));

        long stopStart = System.nanoTime();
        sleepingThread.stop();
        long stopMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - stopStart);
        // Vanilla GenericThread.stop() waits a full 1000ms before calling interrupt(); our mixin interrupts after 50ms.
        assertTrue(stopMs < 600L, "Expected prompt GenericThreadMixin interrupt stop (<600ms), took " + stopMs + "ms");
    }

    private static void writeRconPacket(Socket socket, int requestId, int type, String payload) throws IOException {
        byte[] body = payload.getBytes(StandardCharsets.UTF_8);
        int length = 4 + 4 + body.length + 2;
        ByteArrayOutputStream out = new ByteArrayOutputStream(4 + length);
        DataOutputStream data = new DataOutputStream(out);
        data.writeInt(Integer.reverseBytes(length));
        data.writeInt(Integer.reverseBytes(requestId));
        data.writeInt(Integer.reverseBytes(type));
        data.write(body);
        data.write(0);
        data.write(0);
        socket.getOutputStream().write(out.toByteArray());
        socket.getOutputStream().flush();
    }

    private static int[] readRconHeader(InputStream in) throws IOException {
        byte[] lenBytes = in.readNBytes(4);
        assertEquals(4, lenBytes.length);
        int len = ByteBuffer.wrap(lenBytes).order(ByteOrder.LITTLE_ENDIAN).getInt();
        byte[] body = in.readNBytes(len);
        assertEquals(len, body.length);
        ByteBuffer bb = ByteBuffer.wrap(body).order(ByteOrder.LITTLE_ENDIAN);
        return new int[]{bb.getInt(), bb.getInt()};
    }

    private static String readRconResponsePayload(InputStream in, int expectedRequestId) throws IOException {
        byte[] lenBytes = in.readNBytes(4);
        assertEquals(4, lenBytes.length);
        int len = ByteBuffer.wrap(lenBytes).order(ByteOrder.LITTLE_ENDIAN).getInt();
        byte[] body = in.readNBytes(len);
        assertEquals(len, body.length);
        ByteBuffer bb = ByteBuffer.wrap(body).order(ByteOrder.LITTLE_ENDIAN);
        int reqId = bb.getInt();
        int type = bb.getInt();
        assertEquals(expectedRequestId, reqId);
        assertEquals(0, type);
        return new String(body, 8, len - 10, StandardCharsets.UTF_8);
    }
}
