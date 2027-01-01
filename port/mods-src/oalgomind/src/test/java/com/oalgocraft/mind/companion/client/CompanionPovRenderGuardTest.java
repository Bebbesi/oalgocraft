package com.oalgocraft.mind.companion.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.stream.IntStream;
import net.minecraft.client.renderer.culling.Frustum;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * JUnit 5 tests for {@link CompanionPovRenderGuard} covering single-entity self-hiding,
 * nested scopes, exception safety, multi-companion isolation, idempotent close, reset safety,
 * cross-thread visibility, and {@link OalgoCompanionRenderer#shouldRender} hook presence.
 */
class CompanionPovRenderGuardTest {

    private static final UUID AZY_UUID = UUID.fromString("11111111-1111-4111-8111-111111111111");
    private static final UUID KAIRA_UUID = UUID.fromString("22222222-2222-4222-8222-222222222222");
    private static final UUID COMPANION_B_UUID = UUID.fromString("33333333-3333-4333-8333-333333333333");
    private static final UUID COMPANION_C_UUID = UUID.fromString("44444444-4444-4444-8444-444444444444");

    @BeforeEach
    void setUp() {
        CompanionPovRenderGuard.clearAll();
    }

    @AfterEach
    void tearDown() {
        CompanionPovRenderGuard.clearAll();
    }

    @Test
    void defaultStateHidesNothing() {
        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID));
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(null));
        assertEquals(0, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
        assertEquals(0, CompanionPovRenderGuard.suppressionDepth(null));
        assertTrue(CompanionPovRenderGuard.suppressedEntitiesSnapshot().isEmpty());
    }

    @Test
    void suppressEntityHidesOnlyTargetAndRestoresOnClose() {
        CompanionPovRenderGuard.Scope capturedScope;
        try (CompanionPovRenderGuard.Scope scope = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
            capturedScope = scope;
            assertEquals(AZY_UUID, scope.entityUuid());
            assertFalse(scope.isClosed());

            assertTrue(CompanionPovRenderGuard.isAnySuppressed());
            assertEquals(1, CompanionPovRenderGuard.activeScopeCount());
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
            assertEquals(0, CompanionPovRenderGuard.suppressionDepth(KAIRA_UUID));
            assertEquals(Set.of(AZY_UUID), CompanionPovRenderGuard.suppressedEntitiesSnapshot());

            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(COMPANION_B_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(null));
        }

        assertTrue(capturedScope.isClosed());
        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
        assertEquals(0, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertTrue(CompanionPovRenderGuard.suppressedEntitiesSnapshot().isEmpty());
    }

    @Test
    void nestedScopesPreserveSuppressionUntilOutermostCloses() {
        try (CompanionPovRenderGuard.Scope outer = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.activeScopeCount());

            try (CompanionPovRenderGuard.Scope middle = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
                assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
                assertEquals(2, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
                assertEquals(2, CompanionPovRenderGuard.activeScopeCount());

                try (CompanionPovRenderGuard.Scope inner = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
                    assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
                    assertEquals(3, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
                    assertEquals(3, CompanionPovRenderGuard.activeScopeCount());
                    assertFalse(CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID));
                }

                assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
                assertEquals(2, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
                assertEquals(2, CompanionPovRenderGuard.activeScopeCount());
            }

            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.activeScopeCount());
        }

        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
        assertEquals(0, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
    }

    @Test
    void exceptionSafetyRestoresVisibilityOnThrownException() {
        IllegalStateException thrown = assertThrows(IllegalStateException.class, () -> {
            try (CompanionPovRenderGuard.Scope outer = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
                assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
                try (CompanionPovRenderGuard.Scope inner = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
                    assertEquals(2, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
                    throw new IllegalStateException("simulated POV render failure");
                }
            }
        });

        assertEquals("simulated POV render failure", thrown.getMessage());
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
        assertEquals(0, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
    }

    @Test
    void multiCompanionIsolationAndInterleavedClosing() {
        CompanionPovRenderGuard.Scope azyScope = CompanionPovRenderGuard.suppressEntity(AZY_UUID);
        CompanionPovRenderGuard.Scope bScope = CompanionPovRenderGuard.suppressEntity(COMPANION_B_UUID);
        try {
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(COMPANION_B_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(COMPANION_C_UUID));
            assertEquals(2, CompanionPovRenderGuard.activeScopeCount());
            assertEquals(Set.of(AZY_UUID, COMPANION_B_UUID),
                    CompanionPovRenderGuard.suppressedEntitiesSnapshot());

            // Close Azy out-of-order while Companion B remains suppressed
            azyScope.close();
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(COMPANION_B_UUID));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID));
            assertEquals(1, CompanionPovRenderGuard.activeScopeCount());
            assertEquals(Set.of(COMPANION_B_UUID), CompanionPovRenderGuard.suppressedEntitiesSnapshot());
        } finally {
            azyScope.close();
            bScope.close();
        }

        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(COMPANION_B_UUID));
        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
    }

    @Test
    void idempotentCloseDoesNotCorruptOuterScope() {
        try (CompanionPovRenderGuard.Scope outer = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
            CompanionPovRenderGuard.Scope inner = CompanionPovRenderGuard.suppressEntity(AZY_UUID);
            assertEquals(2, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));

            inner.close();
            assertTrue(inner.isClosed());
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));

            // Extra closes on inner must be no-ops and must NOT decrement outer's refcount
            inner.close();
            inner.close();
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.activeScopeCount());
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        }

        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
    }

    @Test
    void nullUuidReturnsSafeNoOpScope() {
        try (CompanionPovRenderGuard.Scope scope = CompanionPovRenderGuard.suppressEntity(null)) {
            assertNull(scope.entityUuid());
            assertTrue(scope.isClosed());
            assertFalse(CompanionPovRenderGuard.isAnySuppressed());
            assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(null));
            assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        }
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
    }

    @Test
    void clearAllInvalidatesStaleScopesWithoutCorruptingFreshScopes() {
        CompanionPovRenderGuard.Scope staleScope = CompanionPovRenderGuard.suppressEntity(AZY_UUID);
        assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));

        CompanionPovRenderGuard.clearAll();
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());

        try (CompanionPovRenderGuard.Scope freshScope = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));

            // Closing the stale pre-clearAll scope must NOT release freshScope
            staleScope.close();
            assertTrue(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.suppressionDepth(AZY_UUID));
            assertEquals(1, CompanionPovRenderGuard.activeScopeCount());
        }

        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
    }

    @Test
    void parallelWorkersObserveSuppressionAndConcurrentScopesLeaveZeroLeaks() throws Exception {
        // Verify parallel scanline workers (Engine B style) see Azy hidden and Kaira visible
        try (CompanionPovRenderGuard.Scope ignored = CompanionPovRenderGuard.suppressEntity(AZY_UUID)) {
            long hiddenCount = IntStream.range(0, 256).parallel()
                    .filter(i -> CompanionPovRenderGuard.shouldHideEntity(AZY_UUID)
                            && !CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID))
                    .count();
            assertEquals(256L, hiddenCount);
        }

        // Stress-test concurrent nested scopes for distinct and shared companions
        int threads = 8;
        int iterationsPerThread = 200;
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        CountDownLatch startGate = new CountDownLatch(1);
        List<Callable<Void>> tasks = new ArrayList<>();
        for (int t = 0; t < threads; t++) {
            final UUID target = (t % 2 == 0) ? AZY_UUID : COMPANION_B_UUID;
            tasks.add(() -> {
                assertTrue(startGate.await(5, TimeUnit.SECONDS));
                for (int i = 0; i < iterationsPerThread; i++) {
                    try (CompanionPovRenderGuard.Scope outer = CompanionPovRenderGuard.suppressEntity(target)) {
                        assertTrue(CompanionPovRenderGuard.shouldHideEntity(target));
                        assertFalse(CompanionPovRenderGuard.shouldHideEntity(KAIRA_UUID));
                        try (CompanionPovRenderGuard.Scope inner = CompanionPovRenderGuard.suppressEntity(target)) {
                            assertTrue(CompanionPovRenderGuard.shouldHideEntity(target));
                        }
                    }
                }
                return null;
            });
        }

        List<Future<Void>> futures = new ArrayList<>();
        for (Callable<Void> task : tasks) {
            futures.add(pool.submit(task));
        }
        startGate.countDown();
        for (Future<Void> future : futures) {
            future.get(10, TimeUnit.SECONDS);
        }
        pool.shutdownNow();

        assertFalse(CompanionPovRenderGuard.isAnySuppressed());
        assertEquals(0, CompanionPovRenderGuard.activeScopeCount());
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(AZY_UUID));
        assertFalse(CompanionPovRenderGuard.shouldHideEntity(COMPANION_B_UUID));
    }

    @Test
    void rendererDeclaresShouldRenderGuardOverride() throws NoSuchMethodException {
        Method shouldRender = OalgoCompanionRenderer.class.getDeclaredMethod(
                "shouldRender",
                OalgoCompanionEntity.class,
                Frustum.class,
                double.class,
                double.class,
                double.class,
                float.class
        );
        assertEquals(boolean.class, shouldRender.getReturnType());
    }
}
