package com.oalgocraft.mind;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.CompanionCraftingHelper;
import com.oalgocraft.mind.companion.ai.CompanionMeleeCombat;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import com.oalgocraft.mind.companion.ai.CompanionPovFrameBus;
import com.oalgocraft.mind.companion.ai.CompanionRangedCombat;
import com.oalgocraft.mind.companion.ai.CompanionTaskQueue;
import com.oalgocraft.mind.companion.ai.TaczCompanionBridge;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovFrameChunkPayload;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Verifies L-31 {@link ServerStoppedEvent} cleanup in {@link OalgoMindMod}: all server-scoped
 * companion AI/navigation/combat/task/chat/POV static maps are cleared cleanly when a server stops.
 */
class CompanionServerStoppedCleanupTest {

    @AfterEach
    void tearDown() {
        OalgoMindMod.clearCompanionServerState(null);
        CompanionPovFrameBus.get().resetForTests();
    }

    @Test
    @SuppressWarnings("unchecked")
    void clearCompanionServerStateEmptiesAllStaticCompanionMapsAndPovBus() throws Exception {
        UUID companionId = UUID.randomUUID();
        UUID playerId = UUID.randomUUID();

        // 1. CompanionActionExecutor.BEHAVIORS
        CompanionActionExecutor.BehaviorState behavior = CompanionActionExecutor.getBehavior(companionId);
        behavior.mode = CompanionActionExecutor.BehaviorMode.FOLLOW;
        Map<UUID, ?> behaviors = staticMap(CompanionActionExecutor.class, "BEHAVIORS");
        assertEquals(1, behaviors.size());

        // 2. CompanionAutoEmoteController.STATES
        Map<UUID, Object> emoteStates = staticMap(CompanionAutoEmoteController.class, "STATES");
        emoteStates.put(companionId, newInnerInstance(
                "com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController$CompanionEmoteState"));
        assertEquals(1, emoteStates.size());

        // 3. CompanionChatRouter.PENDING
        Map<UUID, Object> chatPending = staticMap(CompanionChatRouter.class, "PENDING");
        Class<?> pendingCls = Class.forName(
                "com.oalgocraft.mind.companion.ai.CompanionChatRouter$PendingFallback");
        Constructor<?> pendingCtor = pendingCls.getDeclaredConstructors()[0];
        pendingCtor.setAccessible(true);
        Object[] pendingArgs = defaultArgs(pendingCtor.getParameterTypes());
        chatPending.put(companionId, pendingCtor.newInstance(pendingArgs));
        assertEquals(1, CompanionChatRouter.pendingFallbackCount());

        // 4. CompanionPathNavigator.STATES
        Map<UUID, Object> navStates = staticMap(CompanionPathNavigator.class, "STATES");
        navStates.put(companionId, newInnerInstance(
                "com.oalgocraft.mind.companion.ai.CompanionPathNavigator$NavState"));
        assertEquals(1, navStates.size());

        // 5. CompanionTaskQueue.QUEUES (also verifies queued task cancellation)
        CompanionTaskQueue queue = CompanionTaskQueue.get(companionId);
        AtomicBoolean cancelled = new AtomicBoolean(false);
        queue.enqueue("test_task", 1, new CompanionTaskQueue.TaskExecutor() {
            @Override
            public CompanionTaskQueue.StepOutcome step(long nowMs) {
                return CompanionTaskQueue.StepOutcome.running(0.1, "running");
            }

            @Override
            public void onCancel() {
                cancelled.set(true);
            }
        });
        Map<UUID, ?> queues = staticMap(CompanionTaskQueue.class, "QUEUES");
        assertEquals(1, queues.size());

        // 6. TaczCompanionBridge.STATES
        Map<UUID, Object> taczStates = staticMap(TaczCompanionBridge.class, "STATES");
        taczStates.put(companionId, newInnerInstance(
                "com.oalgocraft.mind.companion.ai.TaczCompanionBridge$CompanionGunState"));
        assertEquals(1, taczStates.size());

        // 7. CompanionPovFrameBus (latest frame + pending request)
        CompanionPovFrameBus povBus = CompanionPovFrameBus.get();
        povBus.resetForTests();
        byte[] jpeg = new byte[] {(byte) 0xFF, (byte) 0xD8, (byte) 0xFF, (byte) 0xE0, (byte) 0xFF, (byte) 0xD9};
        List<PovFrameChunkPayload> chunks = CompanionPovPayloads.splitFrameToChunks(
                "req-stop-1", companionId.toString(), 64, 64, "test", 1, 0f, 0f, jpeg);
        for (PovFrameChunkPayload chunk : chunks) {
            povBus.acceptChunk(playerId, chunk);
        }
        assertTrue(povBus.getLatestFrame(companionId.toString(), 60_000L).isPresent());

        // 8. Combat / Animation / Crafting companion maps
        Map<UUID, Object> meleeStates = staticMap(CompanionMeleeCombat.class, "STATES");
        meleeStates.put(companionId, newInnerInstance(
                "com.oalgocraft.mind.companion.ai.CompanionMeleeCombat$MeleeCombatState"));
        Map<UUID, Object> rangedStates = staticMap(CompanionRangedCombat.class, "STATES");
        rangedStates.put(companionId, newInnerInstance(
                "com.oalgocraft.mind.companion.ai.CompanionRangedCombat$RangedState"));
        Map<UUID, Object> animStates = staticMap(CompanionAnimationController.class, "STATES");
        animStates.put(companionId, newInnerInstance(
                "com.oalgocraft.mind.companion.ai.CompanionAnimationController$RuntimeAnimState"));
        assertTrue(CompanionCraftingHelper.tryAcquireInventoryLock(
                companionId, "test", System.currentTimeMillis(), 10_000L).isPresent());
        Map<UUID, ?> craftLocks = staticMap(CompanionCraftingHelper.class, "COMPANION_LOCKS");
        assertEquals(1, craftLocks.size());

        // Execute ServerStoppedEvent cleanup
        OalgoMindMod.clearCompanionServerState(null);

        assertTrue(behaviors.isEmpty(), "CompanionActionExecutor.BEHAVIORS must be empty");
        assertTrue(emoteStates.isEmpty(), "CompanionAutoEmoteController.STATES must be empty");
        assertEquals(0, CompanionChatRouter.pendingFallbackCount(), "CompanionChatRouter.PENDING must be empty");
        assertTrue(navStates.isEmpty(), "CompanionPathNavigator.STATES must be empty");
        assertTrue(queues.isEmpty(), "CompanionTaskQueue.QUEUES must be empty");
        assertTrue(cancelled.get(), "Queued companion task must be cancelled on clearAll()");
        assertTrue(taczStates.isEmpty(), "TaczCompanionBridge.STATES must be empty");
        assertTrue(povBus.getLatestFrame(companionId.toString(), 60_000L).isEmpty(),
                "CompanionPovFrameBus must be empty");
        assertTrue(meleeStates.isEmpty(), "CompanionMeleeCombat.STATES must be empty");
        assertTrue(rangedStates.isEmpty(), "CompanionRangedCombat.STATES must be empty");
        assertTrue(animStates.isEmpty(), "CompanionAnimationController.STATES must be empty");
        assertTrue(craftLocks.isEmpty(), "CompanionCraftingHelper.COMPANION_LOCKS must be empty");

        // Idempotent second call must not throw.
        OalgoMindMod.clearCompanionServerState(null);
    }

    @Test
    void oalgoMindModDeclaresServerStoppedEventHandler() throws Exception {
        Method handler = OalgoMindMod.class.getDeclaredMethod("onServerStopped", ServerStoppedEvent.class);
        assertNotNull(handler);
    }

    @SuppressWarnings("unchecked")
    private static <K, V> Map<K, V> staticMap(Class<?> owner, String fieldName) throws Exception {
        Field f = owner.getDeclaredField(fieldName);
        f.setAccessible(true);
        return (Map<K, V>) f.get(null);
    }

    private static Object newInnerInstance(String className) throws Exception {
        Class<?> cls = Class.forName(className);
        Constructor<?> ctor = cls.getDeclaredConstructor();
        ctor.setAccessible(true);
        return ctor.newInstance();
    }

    private static Object[] defaultArgs(Class<?>[] types) {
        Object[] args = new Object[types.length];
        for (int i = 0; i < types.length; i++) {
            Class<?> t = types[i];
            if (t == boolean.class) {
                args[i] = false;
            } else if (t == int.class) {
                args[i] = 0;
            } else if (t == long.class) {
                args[i] = 0L;
            } else if (t == double.class) {
                args[i] = 0.0;
            } else if (t == float.class) {
                args[i] = 0.0f;
            } else {
                args[i] = null;
            }
        }
        return args;
    }
}
