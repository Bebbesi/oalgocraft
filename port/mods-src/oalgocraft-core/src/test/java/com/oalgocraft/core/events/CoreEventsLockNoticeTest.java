package com.oalgocraft.core.events;

import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.rules.AgeLock;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.inventory.AnvilMenu;
import net.minecraft.world.inventory.BeaconMenu;
import net.minecraft.world.inventory.BrewingStandMenu;
import net.minecraft.world.inventory.ChestMenu;
import net.minecraft.world.inventory.EnchantmentMenu;
import net.minecraft.world.inventory.SmithingMenu;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.living.LivingEquipmentChangeEvent;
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
import sun.misc.Unsafe;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNull;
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

    @Test
    void enforcementListenersRunAtHighestPriorityToBeatFtbUltimineAndIncludeEntityAndArmorGuards() throws Exception {
        assertHighestPriority("onRightClickItem", PlayerInteractEvent.RightClickItem.class);
        assertHighestPriority("onEntityInteract", PlayerInteractEvent.EntityInteract.class);
        assertHighestPriority("onRightClickBlock", PlayerInteractEvent.RightClickBlock.class);
        assertHighestPriority("onBlockPlace", BlockEvent.EntityPlaceEvent.class);
        assertHighestPriority("onContainerOpen", PlayerContainerEvent.Open.class);
        assertHighestPriority("onEquipmentChange", LivingEquipmentChangeEvent.class);
        assertHighestPriority("onLeftClickBlock", PlayerInteractEvent.LeftClickBlock.class);
        assertHighestPriority("onAttack", AttackEntityEvent.class);
        assertHighestPriority("onBreak", BreakBlockEvent.class);
        assertHighestPriority("onDimensionTravel", EntityTravelToDimensionEvent.class);
    }

    @Test
    void anvilVariantsInheritCanonicalAnvilLockAndWorkstationMenusMapAccurately() throws Exception {
        // Chipped/damaged/modded anvil with unlocked own ID still locks when canonical minecraft:anvil is locked.
        assertTrue(CoreEvents.isLockedBlockOrAnvilVariant(true, () -> false, () -> true));
        assertFalse(CoreEvents.isLockedBlockOrAnvilVariant(false, () -> false, () -> true));
        assertTrue(CoreEvents.isLockedBlockOrAnvilVariant(false, () -> true, () -> false));
        assertFalse(CoreEvents.isLockedBlockOrAnvilVariant(true, () -> false, () -> false));

        Unsafe u = unsafe();
        assertEquals(Items.ANVIL, CoreEvents.workstationItemForMenu((AnvilMenu) u.allocateInstance(AnvilMenu.class)));
        assertEquals(Items.BEACON, CoreEvents.workstationItemForMenu((BeaconMenu) u.allocateInstance(BeaconMenu.class)));
        assertEquals(Items.ENCHANTING_TABLE, CoreEvents.workstationItemForMenu((EnchantmentMenu) u.allocateInstance(EnchantmentMenu.class)));
        assertEquals(Items.SMITHING_TABLE, CoreEvents.workstationItemForMenu((SmithingMenu) u.allocateInstance(SmithingMenu.class)));
        assertEquals(Items.BREWING_STAND, CoreEvents.workstationItemForMenu((BrewingStandMenu) u.allocateInstance(BrewingStandMenu.class)));
        assertNull(CoreEvents.workstationItemForMenu((ChestMenu) u.allocateInstance(ChestMenu.class)));
        assertNull(CoreEvents.workstationItemForMenu(null));
    }

    @Test
    void vehicleDimensionTravelDetectsLockedPassengersSoRocketsCannotAbandonRiders() {
        // Rocket entity itself is not locked, but its indirect passenger is an Age-locked player.
        assertTrue(CoreEvents.hasLockedDimensionTraveler(
                "rocket",
                List.of("seat", "locked_player"),
                "locked_player"::equals));
        // Direct player travel locked.
        assertTrue(CoreEvents.hasLockedDimensionTraveler(
                "locked_player",
                List.of(),
                "locked_player"::equals));
        // Unlocked rocket with unlocked passengers proceeds.
        assertFalse(CoreEvents.hasLockedDimensionTraveler(
                "rocket",
                List.of("unlocked_player"),
                "locked_player"::equals));
        assertFalse(CoreEvents.hasLockedDimensionTraveler(null, null, s -> true));
    }

    @Test
    void fakePlayersReturnMinAgeWithoutTouchingScoreboardOrLeakingNoticeCache() throws Exception {
        FakePlayer fake = (FakePlayer) unsafe().allocateInstance(FakePlayer.class);
        assertEquals(AgeState.MIN_AGE, AgeState.getAge(fake));
        assertEquals(AgeState.MIN_AGE, AgeState.setAge(fake, 10, true));
        assertEquals(AgeState.MIN_AGE, AgeState.unlock(fake, 10));
        AgeState.restoreLostScore(fake);
        AgeState.sync(fake);
        CoreEvents.notifyLocked(fake);

        Field noticesField = CoreEvents.class.getDeclaredField("LAST_LOCK_NOTICE_NS");
        noticesField.setAccessible(true);
        assertTrue(((java.util.Map<?, ?>) noticesField.get(null)).isEmpty(),
                "FakePlayer must not pollute LAST_LOCK_NOTICE_NS");
    }

    @Test
    void fakePlayersAreExemptFromBreakPlaceAttackAndInteractAgeLocks() throws Exception {
        Unsafe u = unsafe();
        FakePlayer fake = (FakePlayer) u.allocateInstance(FakePlayer.class);

        BreakBlockEvent breakEvent = new BreakBlockEvent(null, BlockPos.ZERO, null, fake);
        CoreEvents.onBreak(breakEvent);
        assertFalse(breakEvent.isCanceled(), "FakePlayer BreakBlockEvent (e.g. Ars Nouveau Break spell) must not be canceled");

        BlockEvent.EntityPlaceEvent placeEvent = (BlockEvent.EntityPlaceEvent)
                u.allocateInstance(BlockEvent.EntityPlaceEvent.class);
        Field entityField = BlockEvent.EntityPlaceEvent.class.getDeclaredField("entity");
        entityField.setAccessible(true);
        entityField.set(placeEvent, fake);
        CoreEvents.onBlockPlace(placeEvent);
        assertFalse(placeEvent.isCanceled(), "FakePlayer EntityPlaceEvent must not be canceled");

        AttackEntityEvent attackEvent = new AttackEntityEvent(fake, null);
        CoreEvents.onAttack(attackEvent);
        assertFalse(attackEvent.isCanceled(), "FakePlayer AttackEntityEvent must not be canceled");

        PlayerContainerEvent.Open containerEvent = new PlayerContainerEvent.Open(fake, null);
        CoreEvents.onContainerOpen(containerEvent);
    }

    @Test
    void ageLockItemOverloadShortCircuitsNullAndAirWithoutStackAllocation() {
        assertEquals(0, AgeLock.requiredAge(null, (net.minecraft.world.item.Item) null));
        assertEquals(0, AgeLock.requiredAge(null, Items.AIR));
    }

    @Test
    void attunementLookupUsesZeroPaddedItemIdsForSingleDigitAges() {
        assertEquals(6, CoreEvents.ATTUNEMENT_BY_ITEM_ID.size());
        for (String id : List.of("07", "09", "13", "14", "15", "16")) {
            assertTrue(
                    CoreEvents.ATTUNEMENT_BY_ITEM_ID.containsKey(
                            net.minecraft.resources.Identifier.fromNamespaceAndPath("oalgocraft", "attunement_age" + id)),
                    "Missing attunement_age" + id);
        }
    }

    @Test
    void structureNoticeCooldownWorksAtTimestampZeroAndClearsProperly() {
        StructureGateEvents.clearAllNoticeState();
        try {
            UUID alice = UUID.randomUUID();
            assertFalse(StructureGateEvents.shouldSendStructureNotice(null, 0L));
            assertTrue(StructureGateEvents.shouldSendStructureNotice(alice, 0L));
            assertFalse(StructureGateEvents.shouldSendStructureNotice(alice, 1_999L * MS));
            assertTrue(StructureGateEvents.shouldSendStructureNotice(alice, 2_000L * MS));

            StructureGateEvents.clearNoticeState(alice);
            assertTrue(StructureGateEvents.shouldSendStructureNotice(alice, 2_050L * MS));
        } finally {
            StructureGateEvents.clearAllNoticeState();
        }
    }

    private static Unsafe unsafe() throws Exception {
        Field f = Unsafe.class.getDeclaredField("theUnsafe");
        f.setAccessible(true);
        return (Unsafe) f.get(null);
    }

    private static void assertHighestPriority(String methodName, Class<?> eventType) throws Exception {
        Method m = CoreEvents.class.getMethod(methodName, eventType);
        SubscribeEvent ann = m.getAnnotation(SubscribeEvent.class);
        assertTrue(ann != null, methodName + " must have @SubscribeEvent");
        assertEquals(EventPriority.HIGHEST, ann.priority(),
                methodName + " must run at HIGHEST priority so HIGH-priority mods cannot bypass Age locks");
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
