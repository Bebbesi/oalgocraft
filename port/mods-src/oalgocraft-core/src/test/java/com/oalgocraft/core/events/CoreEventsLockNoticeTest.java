package com.oalgocraft.core.events;

import com.oalgocraft.core.rules.AgeLock;
import java.lang.reflect.Method;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.AttackEntityEvent;
import net.neoforged.neoforge.event.entity.player.PlayerContainerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;
import net.neoforged.neoforge.event.entity.EntityTravelToDimensionEvent;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.level.block.BreakBlockEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class CoreEventsLockNoticeTest {
    private static final long MS = TimeUnit.MILLISECONDS.toNanos(1L);

    @BeforeEach
    @AfterEach
    void resetState() {
        CoreEvents.clearAllLockNoticeState();
    }

    @Test
    void enforcesTwoSecondCooldownPerPlayerAndAllowsFirstNoticeImmediately() {
        UUID alice = UUID.randomUUID();
        UUID bob = UUID.randomUUID();

        // Works even when monotonic timestamp is 0 or negative (unlike gameTime default 0L).
        assertTrue(CoreEvents.shouldSendLockNotice(alice, 0L));
        assertFalse(CoreEvents.shouldSendLockNotice(alice, 1L));
        assertFalse(CoreEvents.shouldSendLockNotice(alice, 1_999L * MS));

        // Independent per-player cooldown.
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 500L * MS));
        assertFalse(CoreEvents.shouldSendLockNotice(bob, 2_499L * MS));
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 2_500L * MS));

        // Alice eligible again at exact 2,000 ms boundary.
        assertTrue(CoreEvents.shouldSendLockNotice(alice, 2_000L * MS));
        assertFalse(CoreEvents.shouldSendLockNotice(alice, 3_500L * MS));
    }

    @Test
    void burstOfEventsProducesSingleNotice() {
        UUID player = UUID.randomUUID();
        int sent = 0;
        for (int i = 0; i < 29; i++) {
            if (CoreEvents.shouldSendLockNotice(player, 10_000L * MS + i * 14L * MS)) {
                sent++;
            }
        }
        assertEquals(1, sent);
    }

    @Test
    void logoutAndServerStopClearStateAndNullIsSafe() {
        UUID alice = UUID.randomUUID();
        UUID bob = UUID.randomUUID();

        assertFalse(CoreEvents.shouldSendLockNotice(null, 100L));
        CoreEvents.clearLockNoticeState(null);

        assertTrue(CoreEvents.shouldSendLockNotice(alice, 100L * MS));
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 100L * MS));

        // Logout clears only Alice's cooldown.
        CoreEvents.clearLockNoticeState(alice);
        assertTrue(CoreEvents.shouldSendLockNotice(alice, 150L * MS));
        assertFalse(CoreEvents.shouldSendLockNotice(bob, 150L * MS));

        // Server stop clears everyone.
        CoreEvents.clearAllLockNoticeState();
        assertTrue(CoreEvents.shouldSendLockNotice(bob, 150L * MS));
    }

    @Test
    void lockedNoticeUsesTranslatableSealedItemKeyWithHelpfulFallback() {
        TranslatableContents contents =
                assertInstanceOf(TranslatableContents.class, CoreEvents.LOCKED_NOTICE.getContents());
        assertEquals(AgeLock.SEALED_NOTICE_KEY, contents.getKey());
        assertEquals(AgeLock.SEALED_NOTICE_FALLBACK, contents.getFallback());
        assertTrue(CoreEvents.LOCKED_NOTICE.getString().contains("store it for later"));
        assertTrue(CoreEvents.LOCKED_NOTICE.getString().contains("cannot craft, equip, or use it yet"));
    }

    @Test
    void pickupBlockingEventRemovedWhileUseAttackBreakCraftAndDimensionLocksRemainSubscribed() {
        for (Method m : CoreEvents.class.getDeclaredMethods()) {
            if (!m.isAnnotationPresent(SubscribeEvent.class)) continue;
            for (Class<?> param : m.getParameterTypes()) {
                assertFalse(
                        param.getName().contains("ItemEntityPickupEvent"),
                        "Pickup blocking listener must be removed: " + m.getName()
                );
            }
        }

        assertSubscribed("onPlayerTick", PlayerTickEvent.Post.class);
        assertSubscribed("onRightClickItem", PlayerInteractEvent.RightClickItem.class);
        assertSubscribed("onRightClickBlock", PlayerInteractEvent.RightClickBlock.class);
        assertSubscribed("onLeftClickBlock", PlayerInteractEvent.LeftClickBlock.class);
        assertSubscribed("onAttack", AttackEntityEvent.class);
        assertSubscribed("onBreak", BreakBlockEvent.class);
        assertSubscribed("onCraft", PlayerEvent.ItemCraftedEvent.class);
        assertSubscribed("onDimensionTravel", EntityTravelToDimensionEvent.class);
        assertSubscribed("onFinalBossDeath", LivingDeathEvent.class);
        assertSubscribed("onBlockPlace", BlockEvent.EntityPlaceEvent.class);
        assertSubscribed("onContainerOpen", PlayerContainerEvent.Open.class);
    }

    @Test
    void interactiveStationHelperMatchesExpectedSignature() throws Exception {
        Method helper = CoreEvents.class.getDeclaredMethod("isInteractiveStation", BlockState.class, Level.class, BlockPos.class);
        assertEquals(boolean.class, helper.getReturnType());
    }

    private static void assertSubscribed(String methodName, Class<?> eventType) {
        try {
            Method m = CoreEvents.class.getMethod(methodName, eventType);
            assertTrue(m.isAnnotationPresent(SubscribeEvent.class), methodName + " must remain @SubscribeEvent");
        } catch (NoSuchMethodException e) {
            throw new AssertionError("Missing expected event listener " + methodName + "(" + eventType.getSimpleName() + ")", e);
        }
    }
}
