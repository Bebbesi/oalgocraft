package com.oalgocraft.core.safety;

import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.world.Difficulty;
import net.minecraft.world.DifficultyInstance;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

final class ServerLevelDifficultyGuardTest {

    @Test
    void serverThreadUsesVanillaFastPath() {
        Thread current = Thread.currentThread();
        assertFalse(ServerLevelDifficultyGuard.shouldGuardOffThread(current, current));
    }

    @Test
    void offThreadAndNullServerThreadActivateGuard() throws InterruptedException {
        Thread serverThread = Thread.currentThread();
        assertTrue(ServerLevelDifficultyGuard.shouldGuardOffThread(serverThread, null));

        AtomicBoolean guardedOnWorker = new AtomicBoolean(false);
        Thread worker = new Thread(
                () -> guardedOnWorker.set(
                        ServerLevelDifficultyGuard.shouldGuardOffThread(Thread.currentThread(), serverThread)
                ),
                "Worker-Main-Test"
        );
        worker.start();
        worker.join(5_000L);
        assertFalse(worker.isAlive(), "Worker thread should have completed");
        assertTrue(guardedOnWorker.get(), "Off-thread caller must bypass blocking getChunk");
    }

    @Test
    void offThreadWithoutFullChunkUsesZeroInhabitedTimeAndZeroMoonBrightness() {
        AtomicInteger moonCalls = new AtomicInteger();
        DifficultyInstance actual = ServerLevelDifficultyGuard.resolveOffThreadDifficulty(
                Difficulty.HARD,
                240_000L,
                false,
                999_999L,
                () -> {
                    moonCalls.incrementAndGet();
                    return 1.0F;
                }
        );

        DifficultyInstance expected = new DifficultyInstance(Difficulty.HARD, 240_000L, 0L, 0.0F);
        assertEquals(0, moonCalls.get(), "Moon brightness must not be queried when chunk is unavailable");
        assertEquals(expected.getDifficulty(), actual.getDifficulty());
        assertEquals(expected.getEffectiveDifficulty(), actual.getEffectiveDifficulty(), 1e-6F);
        assertEquals(expected.getSpecialMultiplier(), actual.getSpecialMultiplier(), 1e-6F);
    }

    @Test
    void offThreadWithPresentFullChunkUsesInhabitedTimeAndMoonBrightness() {
        AtomicInteger moonCalls = new AtomicInteger();
        DifficultyInstance actual = ServerLevelDifficultyGuard.resolveOffThreadDifficulty(
                Difficulty.NORMAL,
                720_000L,
                true,
                3_600_000L,
                () -> {
                    moonCalls.incrementAndGet();
                    return 0.75F;
                }
        );

        DifficultyInstance expected = new DifficultyInstance(Difficulty.NORMAL, 720_000L, 3_600_000L, 0.75F);
        assertEquals(1, moonCalls.get(), "Moon brightness should be queried once when FULL chunk is present");
        assertEquals(expected.getDifficulty(), actual.getDifficulty());
        assertEquals(expected.getEffectiveDifficulty(), actual.getEffectiveDifficulty(), 1e-6F);
        assertEquals(expected.getSpecialMultiplier(), actual.getSpecialMultiplier(), 1e-6F);
    }

    @Test
    void offThreadMoonBrightnessNpeRaceFallsBackToZeroWithoutLosingInhabitedTime() {
        DifficultyInstance actual = ServerLevelDifficultyGuard.resolveOffThreadDifficulty(
                Difficulty.HARD,
                240_000L,
                true,
                3_600_000L,
                () -> {
                    throw new NullPointerException("cachedTickValue cleared by invalidateTickCache");
                }
        );

        DifficultyInstance expected = new DifficultyInstance(Difficulty.HARD, 240_000L, 3_600_000L, 0.0F);
        assertEquals(expected.getDifficulty(), actual.getDifficulty());
        assertEquals(expected.getEffectiveDifficulty(), actual.getEffectiveDifficulty(), 1e-6F);
        assertEquals(expected.getSpecialMultiplier(), actual.getSpecialMultiplier(), 1e-6F);

        assertThrows(IllegalStateException.class, () -> ServerLevelDifficultyGuard.resolveOffThreadDifficulty(
                Difficulty.NORMAL,
                240_000L,
                true,
                0L,
                () -> {
                    throw new IllegalStateException("non-NPE failure must propagate");
                }
        ));
    }
}
