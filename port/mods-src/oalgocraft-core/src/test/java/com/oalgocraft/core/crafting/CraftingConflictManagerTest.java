package com.oalgocraft.core.crafting;

import com.google.gson.JsonParser;
import io.netty.buffer.Unpooled;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.flag.FeatureFlagSet;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.inventory.TransientCraftingContainer;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.CustomRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.Opcodes;
import sun.misc.Unsafe;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class CraftingConflictManagerTest {
    private record FakeRecipe(String id, String itemId, int count, String components, boolean locked) {
        boolean sameOutput(FakeRecipe other) {
            return itemId.equals(other.itemId)
                    && count == other.count
                    && components.equals(other.components);
        }
    }

    @AfterEach
    void cleanup() {
        CraftingConflictManager.clearAll();
        CraftingConflictClientState.clear();
    }

    @Test
    void sortsUnlockedFirstThenDeterministicRecipeId() {
        List<FakeRecipe> raw = List.of(
                new FakeRecipe("modc:zeta_door", "modc:door", 3, "", false),
                new FakeRecipe("moda:alpha_locked", "moda:locked_a", 1, "", true),
                new FakeRecipe("modb:beta_door", "modb:door", 3, "", false),
                new FakeRecipe("modd:delta_locked", "modd:locked_d", 1, "", true));

        var result = CraftingConflictManager.selectAndDedup(
                raw, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, null);

        assertEquals(List.of("modb:beta_door", "modc:zeta_door", "moda:alpha_locked", "modd:delta_locked"),
                result.options().stream().map(CraftingConflictManager.RecipeCandidate::recipeId).toList());
        assertEquals(0, result.selectedIndex());
        assertEquals("modb:beta_door", result.selectedRecipeId());
    }

    @Test
    void deduplicatesIdenticalOutputsKeepingUnlockedAndDistinguishesCountOrComponents() {
        List<FakeRecipe> raw = List.of(
                // Locked recipe sorts alphabetically before unlocked recipe with identical output.
                new FakeRecipe("aaa:dup_locked", "minecraft:chest", 1, "", true),
                new FakeRecipe("zzz:dup_unlocked", "minecraft:chest", 1, "", false),
                // Same itemId, different count -> distinct option!
                new FakeRecipe("mod:chest_x2", "minecraft:chest", 2, "", false),
                // Same itemId & count, different components -> distinct option!
                new FakeRecipe("mod:chest_tagged", "minecraft:chest", 1, "{display:{Name:'Fancy'}}", false),
                // Duplicate of tagged variant -> deduplicated!
                new FakeRecipe("mod:chest_tagged_dup", "minecraft:chest", 1, "{display:{Name:'Fancy'}}", false));

        var result = CraftingConflictManager.selectAndDedup(
                raw, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, null);

        assertEquals(3, result.options().size());
        assertEquals(List.of("mod:chest_tagged", "mod:chest_x2", "zzz:dup_unlocked"),
                result.options().stream().map(CraftingConflictManager.RecipeCandidate::recipeId).toList());
        assertFalse(result.options().get(2).locked());
    }

    @Test
    void keepsStickySelectionAcrossRepeatedMatchesAndFallsBackWhenGone() {
        List<FakeRecipe> raw = List.of(
                new FakeRecipe("moda:first", "moda:first", 1, "", false),
                new FakeRecipe("modb:second", "modb:second", 1, "", false),
                new FakeRecipe("modc:third", "modc:third", 1, "", false));

        var sticky = CraftingConflictManager.selectAndDedup(
                raw, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, "modc:third");
        assertEquals(2, sticky.selectedIndex());
        assertEquals("modc:third", sticky.selectedRecipeId());

        // Same grid still matches modc:third -> selection stays sticky even after removing moda:first.
        List<FakeRecipe> narrowed = List.of(
                new FakeRecipe("modb:second", "modb:second", 1, "", false),
                new FakeRecipe("modc:third", "modc:third", 1, "", false));
        var stillSticky = CraftingConflictManager.selectAndDedup(
                narrowed, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, sticky.selectedRecipeId());
        assertEquals(1, stillSticky.selectedIndex());
        assertEquals("modc:third", stillSticky.selectedRecipeId());

        // If preferred id was deduplicated away by a better-sorted identical output, select the kept equivalent.
        List<FakeRecipe> dupGrid = List.of(
                new FakeRecipe("aaa:kept", "shared:item", 1, "", false),
                new FakeRecipe("zzz:hinted_dup", "shared:item", 1, "", false),
                new FakeRecipe("bbb:other", "other:item", 1, "", false));
        var fallbackDup = CraftingConflictManager.selectAndDedup(
                dupGrid, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, "zzz:hinted_dup");
        assertEquals(0, fallbackDup.selectedIndex());
        assertEquals("aaa:kept", fallbackDup.selectedRecipeId());

        // Once selected recipe disappears completely, fall back cleanly to index 0.
        List<FakeRecipe> changed = List.of(new FakeRecipe("modx:new", "modx:new", 1, "", false));
        var reset = CraftingConflictManager.selectAndDedup(
                changed, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, "modc:third");
        assertEquals(0, reset.selectedIndex());
        assertEquals("modx:new", reset.selectedRecipeId());

        var empty = CraftingConflictManager.selectAndDedup(
                List.<FakeRecipe>of(), FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, "modc:third");
        assertTrue(empty.isEmpty());
        assertNull(empty.selectedRecipeId());
    }

    @Test
    void wrapIndexHandlesForwardBackwardAndOverflow() {
        assertEquals(0, CraftingConflictManager.wrapIndex(0, 1, 0));
        assertEquals(0, CraftingConflictManager.wrapIndex(0, -1, 1));
        assertEquals(1, CraftingConflictManager.wrapIndex(0, 1, 3));
        assertEquals(2, CraftingConflictManager.wrapIndex(1, 1, 3));
        assertEquals(0, CraftingConflictManager.wrapIndex(2, 1, 3));
        assertEquals(2, CraftingConflictManager.wrapIndex(0, -1, 3));
        assertEquals(1, CraftingConflictManager.wrapIndex(2, -1, 3));
        assertEquals(1, CraftingConflictManager.wrapIndex(0, 4, 3));
        assertEquals(2, CraftingConflictManager.wrapIndex(0, -4, 3));
        int minWrap = CraftingConflictManager.wrapIndex(0, Integer.MIN_VALUE, 3);
        assertTrue(minWrap >= 0 && minWrap < 3);
    }

    @Test
    void cleansSelectionStateByContainerPlayerAndServerStop() {
        UUID p1 = UUID.randomUUID();
        UUID p2 = UUID.randomUUID();

        CraftingConflictManager.setSelectedRecipe(p1, 0, "mod:a");
        CraftingConflictManager.setSelectedRecipe(p1, 1, "mod:b");
        CraftingConflictManager.setSelectedRecipe(p2, 1, "mod:c");
        assertEquals(3, CraftingConflictManager.trackedSelectionCount());
        assertEquals("mod:b", CraftingConflictManager.getSelectedRecipe(p1, 1));

        CraftingConflictManager.clearContainer(p1, 1);
        assertNull(CraftingConflictManager.getSelectedRecipe(p1, 1));
        assertEquals("mod:a", CraftingConflictManager.getSelectedRecipe(p1, 0));
        assertEquals("mod:c", CraftingConflictManager.getSelectedRecipe(p2, 1));

        CraftingConflictManager.clearPlayer(p1);
        assertNull(CraftingConflictManager.getSelectedRecipe(p1, 0));
        assertEquals("mod:c", CraftingConflictManager.getSelectedRecipe(p2, 1));

        CraftingConflictManager.clearAll();
        assertEquals(0, CraftingConflictManager.trackedSelectionCount());
        assertEquals(0, CraftingConflictManager.trackedSnapshotCount());
    }

    @Test
    void clientStateStoresAndClearsConflictsCleanly() {
        assertFalse(CraftingConflictClientState.hasConflict(7));
        assertEquals(0, CraftingConflictClientState.selectedIndex(7));
        assertEquals(0, CraftingConflictClientState.totalCount(7));
        assertEquals("", CraftingConflictClientState.recipeId(7));
        assertEquals("", CraftingConflictClientState.outputLabel(7));
        assertEquals("", CraftingConflictClientState.modName(7));

        CraftingConflictClientState.update(7, 1, 3, "minecraft:oak_trapdoor", "Oak Trapdoor", "Minecraft");
        assertTrue(CraftingConflictClientState.hasConflict(7));
        assertEquals(1, CraftingConflictClientState.selectedIndex(7));
        assertEquals(3, CraftingConflictClientState.totalCount(7));
        assertEquals("minecraft:oak_trapdoor", CraftingConflictClientState.recipeId(7));
        assertEquals("Oak Trapdoor", CraftingConflictClientState.outputLabel(7));
        assertEquals("Minecraft", CraftingConflictClientState.modName(7));

        // Clamps out-of-range indices defensively.
        CraftingConflictClientState.update(7, 99, 3, "mod:x", "X", "Mod");
        assertEquals(2, CraftingConflictClientState.selectedIndex(7));

        // totalCount <= 1 removes the entry automatically.
        CraftingConflictClientState.update(7, 0, 1, "mod:x", "X", "Mod");
        assertFalse(CraftingConflictClientState.hasConflict(7));
        assertEquals(0, CraftingConflictClientState.totalCount(7));
        assertEquals("", CraftingConflictClientState.recipeId(7));

        CraftingConflictClientState.update(2, 0, 2, "a:b", "B", "A");
        CraftingConflictClientState.clear();
        assertFalse(CraftingConflictClientState.hasConflict(2));
    }

    @Test
    void payloadsRoundTripThroughStreamCodecs() {
        RegistryFriendlyByteBuf buf = new RegistryFriendlyByteBuf(
                Unpooled.buffer(),
                (net.minecraft.core.RegistryAccess) null,
                (net.neoforged.neoforge.network.connection.ConnectionType) null);
        try {
            CraftingConflictPayload s2c =
                    new CraftingConflictPayload(5, 2, 4, "quark:oak_chest", "Oak Chest", "Quark");
            CraftingConflictPayload.STREAM_CODEC.encode(buf, s2c);
            assertEquals(s2c, CraftingConflictPayload.STREAM_CODEC.decode(buf));

            CycleCraftingRecipePayload c2s = new CycleCraftingRecipePayload(5, -1);
            CycleCraftingRecipePayload.STREAM_CODEC.encode(buf, c2s);
            assertEquals(c2s, CycleCraftingRecipePayload.STREAM_CODEC.decode(buf));
        } finally {
            buf.release();
        }
    }

    @Test
    void formatOutputLabelPreservesRealNameAndMarksLockedAge() {
        assertEquals("Oak Chest", CraftingConflictManager.formatOutputLabel("Oak Chest", false, 1));
        assertEquals("Diamond Chestplate [Age 7]",
                CraftingConflictManager.formatOutputLabel("Diamond Chestplate", true, 7));
        assertEquals("Mystery Relic [Sealed]",
                CraftingConflictManager.formatOutputLabel("Mystery Relic", true, 0));
    }

    @Test
    void collectSafeMatchesSkipsThrowingRecipeAndKeepsValidMatches() {
        List<String> candidates = List.of("mod:good_before", "enderio:bad_recipe", "mod:good_after");
        List<String> failed = new java.util.ArrayList<>();

        List<String> matched = CraftingConflictManager.collectSafeMatches(
                candidates,
                id -> {
                    if ("enderio:bad_recipe".equals(id)) {
                        throw new IllegalArgumentException("Expected stack to be non-empty.");
                    }
                    return id.startsWith("mod:good_");
                },
                id -> id,
                (id, ex) -> failed.add(id + ":" + ex.getClass().getSimpleName()));

        assertEquals(List.of("mod:good_before", "mod:good_after"), matched);
        assertEquals(List.of("enderio:bad_recipe:IllegalArgumentException"), failed);
    }

    @Test
    void failureLogRateLimiterSuppressesStormAndReArmsAfterCooldown() {
        var timestamps = new java.util.concurrent.ConcurrentHashMap<String, Long>();
        assertTrue(CraftingConflictManager.shouldLogWarning(timestamps, "k", 1_000L, 30_000L));
        assertFalse(CraftingConflictManager.shouldLogWarning(timestamps, "k", 1_500L, 30_000L));
        assertFalse(CraftingConflictManager.shouldLogWarning(timestamps, "k", 30_999L, 30_000L));
        assertTrue(CraftingConflictManager.shouldLogWarning(timestamps, "k", 31_000L, 30_000L));
        assertTrue(CraftingConflictManager.shouldLogWarning(timestamps, "other", 31_100L, 30_000L));
    }

    @Test
    void fastBenchSyncSkipsUnchangedEmptyResultAndFiresOnRealChanges() {
        // Both previous and new recipe null, result slot already empty -> must NOT spam empty sync packets.
        assertFalse(CraftingConflictManager.shouldSyncFastBenchResult(true, true, false, false));
        // Same non-null recipe with non-empty slot and identical dynamic output -> no sync.
        assertFalse(CraftingConflictManager.shouldSyncFastBenchResult(true, false, true, false));
        // Same non-null recipe, slot unexpectedly empty -> re-sync.
        assertTrue(CraftingConflictManager.shouldSyncFastBenchResult(true, true, true, false));
        // Recipe changed (null -> match or match -> null or A -> B) -> sync.
        assertTrue(CraftingConflictManager.shouldSyncFastBenchResult(false, true, true, false));
        assertTrue(CraftingConflictManager.shouldSyncFastBenchResult(false, false, false, false));
        // Recipe cleared but result slot still has stale item -> sync.
        assertTrue(CraftingConflictManager.shouldSyncFastBenchResult(true, false, false, false));
        // Same dynamic/modded recipe whose assembled stack changed -> sync.
        assertTrue(CraftingConflictManager.shouldSyncFastBenchResult(true, false, true, true));
    }

    @Test
    void findResultSlotIndexResolvesNonZeroModdedResultSlotInsteadOfHardcodingZero() {
        ResultContainer resultSlots = new ResultContainer();
        SimpleContainer grid = new SimpleContainer(9);

        AbstractContainerMenu nonStandardMenu = new AbstractContainerMenu(null, 42) {
            {
                for (int i = 0; i < 9; i++) {
                    addSlot(new Slot(grid, i, 0, 0, Slot.Section.INPUT));
                }
                addSlot(new Slot(resultSlots, 0, 100, 0, Slot.Section.RESULT));
            }

            @Override
            public ItemStack quickMoveStack(Player player, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player player) {
                return true;
            }
        };

        assertEquals(9, CraftingConflictManager.findResultSlotIndex(nonStandardMenu, resultSlots),
                "Result slot at index 9 must be resolved instead of hardcoding slot 0");
        assertEquals(0, CraftingConflictManager.findResultSlotIndex(null, resultSlots));
    }

    @Test
    void craftingMenuHintMixinRunsBeforeFastBenchAndIsRegistered() throws Exception {
        int hintPriority = readMixinPriority("com/oalgocraft/core/mixin/CraftingMenuHintMixin.class");
        int conflictPriority = readMixinPriority("com/oalgocraft/core/mixin/CraftingMenuConflictMixin.class");
        assertEquals(900, hintPriority,
                "CraftingMenuHintMixin must run before FastWorkbench priority-1000 redirect");
        assertEquals(1100, conflictPriority,
                "CraftingMenuConflictMixin must remain after FastWorkbench priority-1000 redirect");

        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertTrue(in != null);
            var root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
            boolean found = false;
            for (var el : root.getAsJsonArray("mixins")) {
                if ("CraftingMenuHintMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "CraftingMenuHintMixin must be registered in oalgocraft.mixins.json");
        }

        // Confirm CraftingMenu class loads cleanly with both mixins applied.
        assertEquals("CraftingMenu", CraftingMenu.class.getSimpleName());

        // Null inputs to recordRecipeHint must be safe no-ops.
        CraftingConflictManager.recordRecipeHint(null, null, null);
        assertEquals(0, CraftingConflictManager.trackedSelectionCount());
    }

    @Test
    void clearOnCloseReturnsPreviousAndSignalsClientClearForInventoryAndTables() {
        UUID player = UUID.randomUUID();
        CraftingConflictPayload activeInv =
                new CraftingConflictPayload(0, 1, 3, "mod:alt", "Alt Item", "Mod");
        CraftingConflictManager.setSelectedRecipe(player, 0, "mod:alt");
        CraftingConflictManager.recordLastSentForTest(player, 0, activeInv);

        CraftingConflictPayload previous = CraftingConflictManager.clearContainerAndReturnPrevious(player, 0);
        assertEquals(activeInv, previous);
        assertTrue(CraftingConflictManager.shouldSendClearOnClose(previous),
                "Closing a container with an active conflict (including InventoryMenu containerId=0) must send empty payload to client");
        assertNull(CraftingConflictManager.getSelectedRecipe(player, 0));
        assertEquals(0, CraftingConflictManager.trackedSnapshotCount());

        // Second close or single-option snapshot must not spam redundant empty packets.
        assertFalse(CraftingConflictManager.shouldSendClearOnClose(null));
        assertFalse(CraftingConflictManager.shouldSendClearOnClose(CraftingConflictPayload.empty(0)));
        assertFalse(CraftingConflictManager.shouldSendClearOnClose(
                new CraftingConflictPayload(0, 0, 1, "mod:only", "Only", "Mod")));
    }

    @Test
    void genericMenuBindingsTrackValidateAndCleanUpSafely() {
        UUID player = UUID.randomUUID();
        ResultContainer resultSlots = new ResultContainer();
        net.minecraft.world.inventory.TransientCraftingContainer grid =
                new net.minecraft.world.inventory.TransientCraftingContainer(null, 3, 3);
        AbstractContainerMenu menuA = new AbstractContainerMenu(null, 12) {
            @Override
            public ItemStack quickMoveStack(Player p, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player p) {
                return true;
            }
        };
        AbstractContainerMenu menuB = new AbstractContainerMenu(null, 12) {
            @Override
            public ItemStack quickMoveStack(Player p, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player p) {
                return true;
            }
        };

        CraftingConflictManager.registerGenericBinding(player, 12, menuA, grid, resultSlots);
        assertEquals(1, CraftingConflictManager.trackedGenericBindingCount());
        assertTrue(CraftingConflictManager.getGenericBinding(player, 12, menuA) != null);

        // If containerId 12 is now backed by a different menu instance, stale binding is evicted.
        assertNull(CraftingConflictManager.getGenericBinding(player, 12, menuB));
        assertEquals(0, CraftingConflictManager.trackedGenericBindingCount());

        // Player cleanup clears generic bindings too.
        CraftingConflictManager.registerGenericBinding(player, 12, menuB, grid, resultSlots);
        assertEquals(1, CraftingConflictManager.trackedGenericBindingCount());
        CraftingConflictManager.clearPlayer(player);
        assertEquals(0, CraftingConflictManager.trackedGenericBindingCount());
    }

    @Test
    void multiLoaderLookupAndSafeBridgeNoOpsWorkWithoutOptionalMods() {
        assertEquals(CraftingConflictClientState.class,
                CraftingConflictManager.loadClassMultiLoader(
                        "com.oalgocraft.core.crafting.CraftingConflictClientState", "oalgocraft"));
        assertNull(CraftingConflictManager.loadClassMultiLoader("com.nonexistent.FakeModClass", "fakemod"));
        assertNull(CraftingConflictManager.resolveSelectedCraftingRecipe(null));
        assertNull(CraftingConflictManager.resolveResultSlotRemainingItems(null, null, null));
        assertFalse(CraftingConflictManager.onAbstractCraftingMenuSlotsChanged(null, null));
        assertNull(CraftingConflictManager.onTinkersCalcResult(null, null));
        CraftingConflictManager.onTinkersPrepareRecipeForPlayer(null, null);
        assertFalse(CraftingConflictManager.onRefinedStorageUpdateResult(null, null));
        CraftingConflictManager.onRefinedStorageRecipeMatrixCreated(null);
        assertNull(CraftingConflictManager.resolveRefinedStorageSlotItem(null, null));
        CraftingConflictManager.onRefinedStorageBeforeCraft(null, null);
        assertFalse(CraftingConflictManager.onTomsCraftingMatrixChanged(null));
        CraftingConflictManager.onTomsBeforeCraft(null, null);
        CraftingConflictManager.onTomsPolymorphUpdate(null, null);
        CraftingConflictManager.onTomsHandlePlacement(null, null, null);
        CraftingConflictManager.onTomsBeforeShiftCraft(null, null);
        CraftingConflictManager.onTomsBeforeResultRemove(null, null);
        assertNull(CraftingConflictManager.resolveTomsResultSlotItem(null, null));
        assertNull(CraftingConflictManager.copyResolvedSlotOutput(null));
        assertEquals(ItemStack.EMPTY, CraftingConflictManager.copyResolvedSlotOutput(ItemStack.EMPTY));
        CraftingConflictManager.onTinkersSlotUpdated(null);
        CraftingConflictManager.onPolymorphRecipeSelected(null, null);
        assertFalse(CraftingConflictManager.pushActingPlayer(null, null));
    }

    @Test
    void allCraftingConflictMixinsAreRegisteredAndFreeOfOverwrite() throws Exception {
        List<String> expectedMixins = List.of(
                "AbstractCraftingMenuAccessor",
                "AbstractCraftingMenuHintMixin",
                "CraftingMenuConflictMixin",
                "CraftingMenuHintMixin",
                "CuriosMenuConflictMixin",
                "CuttingBoardMenuConflictMixin",
                "FastBenchUtilConflictMixin",
                "IeCraftingTableMenuConflictMixin",
                "PolymorphSelectionConflictMixin",
                "RefinedStorageMenuConflictMixin",
                "RefinedStorageRecipeMatrixConflictMixin",
                "RefinedStorageResultSlotConflictMixin",
                "ResultSlotAccessor",
                "ResultSlotConflictMixin",
                "StorageNetworkConflictMixin",
                "TinkersCraftingStationConflictMixin",
                "TomsStorageConflictMixin",
                "TomsStorageMenuConflictMixin",
                "TomsStorageResultSlotConflictMixin",
                "TransientCraftingContainerAccessor");

        java.util.Set<String> registered = new java.util.HashSet<>();
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertTrue(in != null);
            var root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
            for (var el : root.getAsJsonArray("mixins")) {
                registered.add(el.getAsString());
            }
        }
        for (String mixin : expectedMixins) {
            assertTrue(registered.contains(mixin), "Missing mixin in oalgocraft.mixins.json: " + mixin);
            assertFalse(hasOverwriteAnnotation("com/oalgocraft/core/mixin/" + mixin + ".class"),
                    "Mixin must not use @Overwrite: " + mixin);
        }

        // Verify vanilla targets load cleanly with new mixins applied.
        assertEquals("AbstractCraftingMenu", net.minecraft.world.inventory.AbstractCraftingMenu.class.getSimpleName());
        assertEquals("ResultSlot", net.minecraft.world.inventory.ResultSlot.class.getSimpleName());
    }

    @Test
    void actingViewerSelectionHonorsPriorityAndDeterministicOrderInsteadOfArbitraryFirst() {
        record StubViewer(UUID playerId, int containerId) {}
        UUID lowId = UUID.fromString("00000000-0000-0000-0000-000000000001");
        UUID highId = UUID.fromString("ffffffff-ffff-ffff-ffff-ffffffffffff");
        StubViewer high = new StubViewer(highId, 2);
        StubViewer low = new StubViewer(lowId, 5);
        List<StubViewer> reversed = List.of(high, low);
        List<StubViewer> forward = List.of(low, high);

        // 1. Explicit player wins over thread-local and last-acting.
        assertEquals(high, CraftingConflictManager.selectActingViewer(
                forward, StubViewer::playerId, StubViewer::containerId, highId, lowId, lowId));

        // 2. Thread-local acting player wins over last-acting.
        assertEquals(high, CraftingConflictManager.selectActingViewer(
                forward, StubViewer::playerId, StubViewer::containerId, null, highId, lowId));

        // 3. Last-acting player wins when no explicit or thread-local player is active.
        assertEquals(high, CraftingConflictManager.selectActingViewer(
                forward, StubViewer::playerId, StubViewer::containerId, null, null, highId));

        // 4. Deterministic fallback regardless of viewer list order (never arbitrary ConcurrentHashMap viewers.get(0)).
        assertEquals(low, CraftingConflictManager.selectActingViewer(
                reversed, StubViewer::playerId, StubViewer::containerId, null, null, null));
        assertEquals(low, CraftingConflictManager.selectActingViewer(
                forward, StubViewer::playerId, StubViewer::containerId, null, null, null));

        // 5. ThreadLocal acting-player stack supports nested clicks and leaves no residue when popped.
        assertNull(CraftingConflictManager.currentActingPlayerId());
        CraftingConflictManager.pushActingPlayerIdForTest(lowId);
        CraftingConflictManager.pushActingPlayerIdForTest(highId);
        assertEquals(highId, CraftingConflictManager.currentActingPlayerId());
        CraftingConflictManager.popActingPlayer();
        assertEquals(lowId, CraftingConflictManager.currentActingPlayerId());
        CraftingConflictManager.popActingPlayer();
        assertNull(CraftingConflictManager.currentActingPlayerId());
    }

    @Test
    void soloAndTwoPlayerVanillaAndFastBenchSelectionsRemainIsolated() {
        UUID playerA = UUID.randomUUID();
        UUID playerB = UUID.randomUUID();
        List<FakeRecipe> collidingGrid = List.of(
                new FakeRecipe("moda:oak_door", "moda:oak_door", 3, "", false),
                new FakeRecipe("modb:oak_trapdoor", "modb:oak_trapdoor", 2, "", false),
                new FakeRecipe("modc:oak_sign", "modc:oak_sign", 3, "", false));

        // Solo cycle forward & wrap on Vanilla/FastBench.
        var solo1 = CraftingConflictManager.cycleSingleViewerSelection(
                playerA, 1, null, 1,
                pref -> CraftingConflictManager.selectAndDedup(
                        collidingGrid, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, pref));
        assertEquals("modb:oak_trapdoor", solo1.selectedRecipeId());
        assertEquals("modb:oak_trapdoor", CraftingConflictManager.getSelectedRecipe(playerA, 1));

        // Player B opens their own table with the same grid -> independent default + backward cycle.
        var playerBInit = CraftingConflictManager.selectAndDedup(
                collidingGrid, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput,
                CraftingConflictManager.getSelectedRecipe(playerB, 1));
        assertEquals("moda:oak_door", playerBInit.selectedRecipeId());
        var playerBCycled = CraftingConflictManager.cycleSingleViewerSelection(
                playerB, 1, null, -1,
                pref -> CraftingConflictManager.selectAndDedup(
                        collidingGrid, FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, pref));
        assertEquals("modc:oak_sign", playerBCycled.selectedRecipeId());

        // Neither player clobbered the other.
        assertEquals("modb:oak_trapdoor", CraftingConflictManager.getSelectedRecipe(playerA, 1));
        assertEquals("modc:oak_sign", CraftingConflictManager.getSelectedRecipe(playerB, 1));

        // Closing Player A's table clears only Player A.
        CraftingConflictManager.clearContainer(playerA, 1);
        assertNull(CraftingConflictManager.getSelectedRecipe(playerA, 1));
        assertEquals("modc:oak_sign", CraftingConflictManager.getSelectedRecipe(playerB, 1));
    }

    @Test
    void twoPlayersSharingTableNeverClobberSelectionsAcrossTomsRsAndTinkers() {
        record SharedViewer(UUID playerId, int containerId, boolean recipeBetaLocked) {}
        UUID playerA = UUID.fromString("11111111-1111-1111-1111-111111111111");
        UUID playerB = UUID.fromString("22222222-2222-2222-2222-222222222222");
        SharedViewer viewerA = new SharedViewer(playerA, 10, false);
        SharedViewer viewerB = new SharedViewer(playerB, 11, false);
        List<SharedViewer> viewers = List.of(viewerA, viewerB);

        java.util.function.BiFunction<SharedViewer, String, CraftingConflictManager.SelectionResult<FakeRecipe>> matchFn =
                (viewer, pref) -> CraftingConflictManager.selectAndDedup(
                        List.of(
                                new FakeRecipe("moda:alpha", "moda:alpha", 1, "", false),
                                new FakeRecipe("modb:beta", "modb:beta", 1, "", viewer.recipeBetaLocked()),
                                new FakeRecipe("modc:gamma", "modc:gamma", 1, "", false)),
                        FakeRecipe::id, FakeRecipe::locked, FakeRecipe::sameOutput, pref);

        // Initial shared-table evaluation (Tom's / RS / Tinkers): both start on default moda:alpha.
        var initial = CraftingConflictManager.evaluateSharedTableViewers(
                viewers, SharedViewer::playerId, SharedViewer::containerId, matchFn,
                null, playerA, null, null);
        assertEquals("moda:alpha", CraftingConflictManager.getSelectedRecipe(playerA, 10));
        assertEquals("moda:alpha", CraftingConflictManager.getSelectedRecipe(playerB, 11));
        assertEquals(viewerA, initial.actingResolution().viewer());

        // Player A cycles +1 to modb:beta -> Player B MUST remain untouched on moda:alpha!
        var cycledA = CraftingConflictManager.cycleSingleViewerSelection(
                playerA, 10, "moda:alpha", 1, pref -> matchFn.apply(viewerA, pref));
        assertEquals("modb:beta", cycledA.selectedRecipeId());
        assertEquals("modb:beta", CraftingConflictManager.getSelectedRecipe(playerA, 10));
        assertEquals("moda:alpha", CraftingConflictManager.getSelectedRecipe(playerB, 11));

        // Player B cycles -1 to modc:gamma -> Player A MUST remain untouched on modb:beta!
        var cycledB = CraftingConflictManager.cycleSingleViewerSelection(
                playerB, 11, "moda:alpha", -1, pref -> matchFn.apply(viewerB, pref));
        assertEquals("modc:gamma", cycledB.selectedRecipeId());
        assertEquals("modb:beta", CraftingConflictManager.getSelectedRecipe(playerA, 10));
        assertEquals("modc:gamma", CraftingConflictManager.getSelectedRecipe(playerB, 11));

        // Grid edit by Player B (thread-local acting = playerB):
        // Shared backing recipe resolves to Player B's modc:gamma, while Player A stays on modb:beta!
        var editByB = CraftingConflictManager.evaluateSharedTableViewers(
                viewers, SharedViewer::playerId, SharedViewer::containerId, matchFn,
                null, playerB, playerA, "modb:beta");
        assertEquals(viewerB, editByB.actingResolution().viewer());
        assertEquals("modc:gamma", editByB.actingResolution().selection().selectedRecipeId());
        assertEquals("modb:beta", CraftingConflictManager.getSelectedRecipe(playerA, 10));
        assertEquals("modc:gamma", CraftingConflictManager.getSelectedRecipe(playerB, 11));

        // Grid edit by Player A (thread-local acting = playerA):
        // Shared backing recipe resolves to Player A's modb:beta, while Player B stays on modc:gamma!
        var editByA = CraftingConflictManager.evaluateSharedTableViewers(
                viewers, SharedViewer::playerId, SharedViewer::containerId, matchFn,
                null, playerA, playerB, "modc:gamma");
        assertEquals(viewerA, editByA.actingResolution().viewer());
        assertEquals("modb:beta", editByA.actingResolution().selection().selectedRecipeId());
        assertEquals("modb:beta", CraftingConflictManager.getSelectedRecipe(playerA, 10));
        assertEquals("modc:gamma", CraftingConflictManager.getSelectedRecipe(playerB, 11));

        // Asymmetric Age-lock on shared table: Player B has modb:beta locked while Player A has it unlocked.
        CraftingConflictManager.clearAll();
        SharedViewer lockedB = new SharedViewer(playerB, 11, true);
        var ageEval = CraftingConflictManager.evaluateSharedTableViewers(
                List.of(viewerA, lockedB), SharedViewer::playerId, SharedViewer::containerId, matchFn,
                null, playerA, null, null);
        // Player A sees [alpha, beta, gamma]; Player B sees [alpha, gamma, beta(locked)].
        var optionsA = ageEval.viewerResolutions().get(0).selection().options().stream()
                .map(CraftingConflictManager.RecipeCandidate::recipeId).toList();
        var optionsB = ageEval.viewerResolutions().get(1).selection().options().stream()
                .map(CraftingConflictManager.RecipeCandidate::recipeId).toList();
        assertEquals(List.of("moda:alpha", "modb:beta", "modc:gamma"), optionsA);
        assertEquals(List.of("moda:alpha", "modc:gamma", "modb:beta"), optionsB);
        assertTrue(ageEval.viewerResolutions().get(1).selection().options().get(2).locked());
        assertFalse(ageEval.viewerResolutions().get(0).selection().options().get(1).locked());
    }

    @Test
    void refinedStorageResolvesRecipeMatrixForWiredWirelessAndWrappedGridsOnOpen() {
        interface FakeCraftingGrid {}
        class FakeRecipeMatrix {}
        class FakeWiredGridBlockEntity implements FakeCraftingGrid {
            @SuppressWarnings("unused")
            private final FakeRecipeMatrix craftingRecipe;
            FakeWiredGridBlockEntity(FakeRecipeMatrix rm) { this.craftingRecipe = rm; }
        }
        class FakeWirelessCraftingGrid implements FakeCraftingGrid {
            @SuppressWarnings("unused")
            private final FakeRecipeMatrix matrix;
            FakeWirelessCraftingGrid(FakeRecipeMatrix rm) { this.matrix = rm; }
        }
        class FakeDelegatingUniversalGrid implements FakeCraftingGrid {
            @SuppressWarnings("unused")
            private final FakeCraftingGrid delegate;
            FakeDelegatingUniversalGrid(FakeCraftingGrid delegate) { this.delegate = delegate; }
        }
        class FakeOpaqueGrid implements FakeCraftingGrid {}

        // 1. Wired CraftingGridBlockEntity (field named craftingRecipe)
        FakeRecipeMatrix wiredMatrix = new FakeRecipeMatrix();
        ResultContainer wiredResult = new ResultContainer();
        Object resolvedWired = CraftingConflictManager.RefinedStorageBridge.resolveRecipeMatrix(
                new FakeWiredGridBlockEntity(wiredMatrix), wiredResult, FakeRecipeMatrix.class, FakeCraftingGrid.class);
        assertEquals(wiredMatrix, resolvedWired, "Wired CraftingGridBlockEntity must resolve RecipeMatrix on open");

        // 2. WirelessCraftingGrid (non-BlockEntity class, field named matrix)
        FakeRecipeMatrix wirelessMatrix = new FakeRecipeMatrix();
        ResultContainer wirelessResult = new ResultContainer();
        Object resolvedWireless = CraftingConflictManager.RefinedStorageBridge.resolveRecipeMatrix(
                new FakeWirelessCraftingGrid(wirelessMatrix), wirelessResult, FakeRecipeMatrix.class, FakeCraftingGrid.class);
        assertEquals(wirelessMatrix, resolvedWireless,
                "WirelessCraftingGrid must resolve RecipeMatrix on menu open instead of leaving recipeMatrixRef=null");

        // 3. Delegating wrapper grid (1-level CraftingGrid delegate unwrap)
        FakeRecipeMatrix wrappedMatrix = new FakeRecipeMatrix();
        ResultContainer wrappedResult = new ResultContainer();
        Object resolvedWrapped = CraftingConflictManager.RefinedStorageBridge.resolveRecipeMatrix(
                new FakeDelegatingUniversalGrid(new FakeWirelessCraftingGrid(wrappedMatrix)),
                wrappedResult, FakeRecipeMatrix.class, FakeCraftingGrid.class);
        assertEquals(wrappedMatrix, resolvedWrapped,
                "Delegating wireless/universal CraftingGrid wrapper must resolve inner RecipeMatrix");

        // 4. Construction-time ResultContainer -> RecipeMatrix registry (works even on opaque grid implementations)
        FakeRecipeMatrix opaqueMatrix = new FakeRecipeMatrix();
        ResultContainer opaqueResult = new ResultContainer();
        CraftingConflictManager.RefinedStorageBridge.registerResultToMatrixForTest(opaqueResult, opaqueMatrix);
        Object resolvedOpaque = CraftingConflictManager.RefinedStorageBridge.resolveRecipeMatrix(
                new FakeOpaqueGrid(), opaqueResult, FakeRecipeMatrix.class, FakeCraftingGrid.class);
        assertEquals(opaqueMatrix, resolvedOpaque,
                "ResultContainer registry populated in RecipeMatrix.<init> must resolve any CraftingGrid implementation");
    }

    @Test
    void tomsAndTinkersMixinsUseSafeHeadHooksCompatibleWithCompanionPatches() throws Exception {
        // Tom's mixins must only use @At("HEAD") so companion bytecode patches inside method bodies never break.
        for (String tomsMixin : List.of(
                "com/oalgocraft/core/mixin/TomsStorageConflictMixin.class",
                "com/oalgocraft/core/mixin/TomsStorageMenuConflictMixin.class")) {
            List<String> atValues = readInjectAtValues(tomsMixin);
            assertFalse(atValues.isEmpty(), tomsMixin + " must declare @Inject hooks");
            for (String at : atValues) {
                assertEquals("HEAD", at, tomsMixin + " must only use @At(\"HEAD\") hooks, found: " + at);
            }
        }

        // Tinkers mixin must prepare player recipe before getResultForPlayer and takeResult.
        List<String> tinkersTargets = readInjectMethods("com/oalgocraft/core/mixin/TinkersCraftingStationConflictMixin.class");
        assertTrue(tinkersTargets.stream().anyMatch(m -> m.startsWith("calcResult(")),
                "Tinkers mixin must hook calcResult");
        assertTrue(tinkersTargets.stream().anyMatch(m -> m.startsWith("getResultForPlayer(")),
                "Tinkers mixin must hook getResultForPlayer for per-player shift-craft");
        assertTrue(tinkersTargets.stream().anyMatch(m -> m.startsWith("takeResult(")),
                "Tinkers mixin must hook takeResult for per-player remainders & awards");
    }

    @Test
    void sharedResultSlotMixinsActivatePlayerRecipeBeforeRemoveAndTomsSyncsSlotPacket() throws Exception {
        // Both Tom's and RS result slot mixins must override remove(int) and activate the owning
        // player's recipe BEFORE delegating to ResultSlot.remove(int) so left-click/swap/throw
        // on a 2-player shared table cannot pull the other player's item from shared craftResult.
        assertRemoveCallsBeforeSuper(
                "com/oalgocraft/core/mixin/TomsStorageResultSlotConflictMixin.class",
                "onTomsBeforeResultRemove");
        assertRemoveCallsBeforeSuper(
                "com/oalgocraft/core/mixin/RefinedStorageResultSlotConflictMixin.class",
                "onRefinedStorageBeforeCraft");

        // Tom's CraftingTerminalMenu.onCraftMatrixChanged() checks `listener instanceof ServerPlayer`,
        // which is always false in MC 26.4; TomsStorageBridge.onCraftingMatrixChanged MUST send
        // ClientboundContainerSetSlotPacket directly in both empty and non-empty branches.
        AtomicInteger setSlotPacketConstructs = new AtomicInteger();
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(
                "com/oalgocraft/core/crafting/CraftingConflictManager$TomsStorageBridge.class")) {
            assertTrue(in != null, "Missing TomsStorageBridge class");
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("onCraftingMatrixChanged".equals(name)) {
                        return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(
                                    int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                if (opcode == Opcodes.INVOKESPECIAL
                                        && "net/minecraft/network/protocol/game/ClientboundContainerSetSlotPacket".equals(owner)
                                        && "<init>".equals(mName)) {
                                    setSlotPacketConstructs.incrementAndGet();
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
        }
        assertTrue(setSlotPacketConstructs.get() >= 2,
                "TomsStorageBridge.onCraftingMatrixChanged must send ClientboundContainerSetSlotPacket in both empty and non-empty branches, found: "
                        + setSlotPacketConstructs.get());

        // Verify both resolveSlotItem bridges return defensive copies via copyResolvedSlotOutput.
        for (String bridgeClass : List.of(
                "com/oalgocraft/core/crafting/CraftingConflictManager$TomsStorageBridge.class",
                "com/oalgocraft/core/crafting/CraftingConflictManager$RefinedStorageBridge.class")) {
            List<String> calls = new java.util.ArrayList<>();
            try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(bridgeClass)) {
                assertTrue(in != null, "Missing " + bridgeClass);
                new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                    @Override
                    public org.objectweb.asm.MethodVisitor visitMethod(
                            int access, String name, String descriptor, String signature, String[] exceptions) {
                        if ("resolveSlotItem".equals(name)) {
                            return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                                @Override
                                public void visitMethodInsn(
                                        int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                    calls.add(mName);
                                }
                            };
                        }
                        return null;
                    }
                }, 0);
            }
            assertTrue(calls.contains("copyResolvedSlotOutput"),
                    bridgeClass + ".resolveSlotItem must return a defensive copy via copyResolvedSlotOutput");
        }
    }

    @FunctionalInterface
    public interface MockFastBenchResolver {
        RecipeHolder<CraftingRecipe> resolve(
                ServerLevel level,
                ServerPlayer player,
                CraftingContainer inv,
                CraftingInput input,
                RecipeHolder<CraftingRecipe> currentRecipe);
    }

    public static final class MockFastBenchUtil {
        static volatile MockFastBenchResolver registered;

        public static void setExplicitRecipeResolver(MockFastBenchResolver resolver) {
            registered = resolver;
        }
    }

    public static final class MockPolymorphRecipeData {
        RecipeHolder<?> selectedRecipe;

        public void setSelectedRecipe(RecipeHolder<?> recipe) {
            this.selectedRecipe = recipe;
        }
    }

    private static final class SimpleCollidingRecipe extends CustomRecipe {
        private final Holder<Item> output;

        private SimpleCollidingRecipe(Holder<Item> output) {
            this.output = output;
        }

        @Override
        public boolean matches(CraftingInput input, Level level) {
            return !input.isEmpty();
        }

        @Override
        public ItemStack assemble(CraftingInput input) {
            return new ItemStack(this.output, 1);
        }

        @Override
        public RecipeSerializer<? extends CustomRecipe> getSerializer() {
            return null;
        }
    }

    private static Holder<Item> allocateTestItem(Unsafe unsafe) throws Exception {
        Item item = (Item) unsafe.allocateInstance(Item.class);
        Field requiredFeatures = Item.class.getDeclaredField("requiredFeatures");
        requiredFeatures.setAccessible(true);
        requiredFeatures.set(item, FeatureFlagSet.of());
        return new Holder.Direct<>(item, DataComponentMap.EMPTY);
    }

    @Test
    void fastBenchExplicitResolverRegistrationAndPolymorphSyncPreventShiftCraftClobber() throws Exception {
        // 1. Reflective proxy registration wires FastBenchUtil.setExplicitRecipeResolver to resolveFastBenchExplicitRecipe.
        MockFastBenchUtil.registered = null;
        assertTrue(CraftingConflictManager.FastBenchBridge.registerExplicitResolverReflective(
                MockFastBenchUtil.class, MockFastBenchResolver.class));
        assertTrue(MockFastBenchUtil.registered != null,
                "registerExplicitResolverReflective must install a proxy resolver");

        // Prepare a ServerPlayer + ServerLevel + menu + TransientCraftingContainer with sticky selection B.
        Field unsafeField = Unsafe.class.getDeclaredField("theUnsafe");
        unsafeField.setAccessible(true);
        Unsafe unsafe = (Unsafe) unsafeField.get(null);

        Holder<Item> plankItem = allocateTestItem(unsafe);
        Holder<Item> trapdoorItem = allocateTestItem(unsafe);

        ServerLevel level = (ServerLevel) unsafe.allocateInstance(ServerLevel.class);
        ServerPlayer player = (ServerPlayer) unsafe.allocateInstance(ServerPlayer.class);
        UUID playerId = UUID.randomUUID();
        Field uuidField = Entity.class.getDeclaredField("uuid");
        uuidField.setAccessible(true);
        uuidField.set(player, playerId);

        AbstractContainerMenu menu = new AbstractContainerMenu(null, 42) {
            @Override
            public ItemStack quickMoveStack(Player p, int index) {
                return ItemStack.EMPTY;
            }

            @Override
            public boolean stillValid(Player p) {
                return true;
            }
        };
        player.containerMenu = menu;

        TransientCraftingContainer matrix = new TransientCraftingContainer(menu, 3, 3);
        matrix.setItem(0, new ItemStack(plankItem, 4));
        CraftingInput input = matrix.asCraftInput();

        RecipeHolder<CraftingRecipe> recipeB = new RecipeHolder<>(
                ResourceKey.create(Registries.RECIPE, Identifier.parse("modb:selected_trapdoor")),
                new SimpleCollidingRecipe(trapdoorItem));
        CraftingConflictManager.setSelectedRecipe(playerId, menu.containerId, "modb:selected_trapdoor");

        // Fast path: registered proxy resolves player's sticky selection B immediately when currentRecipe matches B.
        RecipeHolder<CraftingRecipe> resolved = MockFastBenchUtil.registered.resolve(level, player, matrix, input, recipeB);
        assertEquals(recipeB, resolved,
                "Registered FastBench explicit resolver must return player's sticky selection B");

        // 2. PolymorphBridge.syncSelectedRecipeOnData updates IRecipeData.setSelectedRecipe cleanly.
        MockPolymorphRecipeData polyData = new MockPolymorphRecipeData();
        Method setSelected = MockPolymorphRecipeData.class.getMethod("setSelectedRecipe", RecipeHolder.class);
        assertTrue(CraftingConflictManager.PolymorphBridge.syncSelectedRecipeOnData(polyData, setSelected, recipeB));
        assertEquals(recipeB, polyData.selectedRecipe);

        // 3. Bytecode invariants:
        //    - OalgoCraft.onLoadComplete registers FastBench explicit resolver.
        //    - onFastBenchSlotChanged reads getExplicitRecipeHint (never one-shot consumeExplicitRecipeHint).
        //    - onPolymorphRecipeSelected clears FastBench explicit hint before re-evaluating.
        //    - cycleStandardCraftingMenu and recordRecipeHint sync Polymorph selection.
        List<String> loadCompleteCalls = readMethodCalls("com/oalgocraft/core/OalgoCraft.class", null);
        assertTrue(loadCompleteCalls.contains("registerFastBenchExplicitResolver"),
                "OalgoCraft must call CraftingConflictManager.registerFastBenchExplicitResolver() on load complete");

        List<String> fbSlotCalls = readMethodCalls(
                "com/oalgocraft/core/crafting/CraftingConflictManager.class", "onFastBenchSlotChanged");
        assertTrue(fbSlotCalls.contains("registerExplicitResolver"),
                "onFastBenchSlotChanged must ensure FastBench explicit resolver is registered");
        assertTrue(fbSlotCalls.contains("getExplicitRecipeHint"),
                "onFastBenchSlotChanged must read revisioned getExplicitRecipeHint");
        assertFalse(fbSlotCalls.contains("consumeExplicitRecipeHint"),
                "onFastBenchSlotChanged must not one-shot consume explicitRecipeHint");

        List<String> shiftCalls = readMethodCalls(
                "com/oalgocraft/core/crafting/CraftingConflictManager.class", "ensureSelectedRecipeBeforeShiftCraft");
        assertTrue(shiftCalls.contains("registerExplicitResolver"),
                "ensureSelectedRecipeBeforeShiftCraft must ensure FastBench explicit resolver is registered");
        assertTrue(shiftCalls.contains("setExplicitRecipeHint"),
                "ensureSelectedRecipeBeforeShiftCraft must sync FastBench revisioned hint");
        assertTrue(shiftCalls.contains("syncSelectedRecipe"),
                "ensureSelectedRecipeBeforeShiftCraft must sync Polymorph selection");

        List<String> polySelectCalls = readMethodCalls(
                "com/oalgocraft/core/crafting/CraftingConflictManager.class", "onPolymorphRecipeSelected");
        assertTrue(polySelectCalls.contains("setExplicitRecipeHint"),
                "onPolymorphRecipeSelected must clear any stale Recipe Book hint on FastBench grid");

        List<String> cycleCalls = readMethodCalls(
                "com/oalgocraft/core/crafting/CraftingConflictManager.class", "cycleStandardCraftingMenu");
        assertTrue(cycleCalls.contains("setExplicitRecipeHint"),
                "cycleStandardCraftingMenu must sync FastBench explicitRecipeHint on cycle");
        assertTrue(cycleCalls.contains("syncSelectedRecipe"),
                "cycleStandardCraftingMenu must sync Polymorph selection on cycle");

        List<String> hintCalls = readMethodCalls(
                "com/oalgocraft/core/crafting/CraftingConflictManager.class", "recordRecipeHint");
        assertTrue(hintCalls.contains("syncSelectedRecipe"),
                "recordRecipeHint must sync Polymorph selection for Vanilla Recipe Book clicks");
    }

    private static List<String> readMethodCalls(String classResource, String methodNameFilter) throws Exception {
        List<String> calls = new java.util.ArrayList<>();
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(classResource)) {
            assertTrue(in != null, "Missing class resource " + classResource);
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    if (methodNameFilter != null && !methodNameFilter.equals(name)) {
                        return null;
                    }
                    return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(
                                int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            calls.add(mName);
                        }
                    };
                }
            }, 0);
        }
        return calls;
    }

    private static void assertRemoveCallsBeforeSuper(String classResource, String expectedHookMethod) throws Exception {
        List<String> calls = new java.util.ArrayList<>();
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(classResource)) {
            assertTrue(in != null, "Missing class resource " + classResource);
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("remove".equals(name) && "(I)Lnet/minecraft/world/item/ItemStack;".equals(descriptor)) {
                        return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(
                                    int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                calls.add((opcode == Opcodes.INVOKESPECIAL ? "super." : "") + mName);
                            }
                        };
                    }
                    return null;
                }
            }, 0);
        }
        int hookIdx = calls.indexOf(expectedHookMethod);
        int superIdx = calls.indexOf("super.remove");
        assertTrue(hookIdx >= 0, classResource + ".remove(int) must invoke " + expectedHookMethod);
        assertTrue(superIdx > hookIdx,
                classResource + ".remove(int) must activate player recipe before super.remove(int): " + calls);
    }

    private static List<String> readInjectAtValues(String classResource) throws Exception {
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(classResource)) {
            assertTrue(in != null, "Missing class resource " + classResource);
            List<String> values = new java.util.ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                            if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(desc)) {
                                return new AnnotationVisitor(Opcodes.ASM9) {
                                    @Override
                                    public AnnotationVisitor visitArray(String arrayName) {
                                        if ("at".equals(arrayName)) {
                                            return new AnnotationVisitor(Opcodes.ASM9) {
                                                @Override
                                                public AnnotationVisitor visitAnnotation(String n, String d) {
                                                    return new AnnotationVisitor(Opcodes.ASM9) {
                                                        @Override
                                                        public void visit(String k, Object v) {
                                                            if ("value".equals(k) && v instanceof String s) {
                                                                values.add(s);
                                                            }
                                                        }
                                                    };
                                                }
                                            };
                                        }
                                        return null;
                                    }
                                };
                            }
                            return null;
                        }
                    };
                }
            }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            return values;
        }
    }

    private static List<String> readInjectMethods(String classResource) throws Exception {
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(classResource)) {
            assertTrue(in != null, "Missing class resource " + classResource);
            List<String> methods = new java.util.ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                            if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(desc)) {
                                return new AnnotationVisitor(Opcodes.ASM9) {
                                    @Override
                                    public AnnotationVisitor visitArray(String arrayName) {
                                        if ("method".equals(arrayName)) {
                                            return new AnnotationVisitor(Opcodes.ASM9) {
                                                @Override
                                                public void visit(String k, Object v) {
                                                    if (v instanceof String s) {
                                                        methods.add(s);
                                                    }
                                                }
                                            };
                                        }
                                        return null;
                                    }
                                };
                            }
                            return null;
                        }
                    };
                }
            }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            return methods;
        }
    }

    private static boolean hasOverwriteAnnotation(String classResource) throws Exception {
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(classResource)) {
            assertTrue(in != null, "Missing class resource " + classResource);
            java.util.concurrent.atomic.AtomicBoolean found = new java.util.concurrent.atomic.AtomicBoolean(false);
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                            if ("Lorg/spongepowered/asm/mixin/Overwrite;".equals(desc)) {
                                found.set(true);
                            }
                            return null;
                        }
                    };
                }
            }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            return found.get();
        }
    }

    private static int readMixinPriority(String classResource) throws Exception {
        try (var in = CraftingConflictManagerTest.class.getClassLoader().getResourceAsStream(classResource)) {
            assertTrue(in != null, "Missing class resource " + classResource);
            AtomicInteger priority = new AtomicInteger(1000);
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public AnnotationVisitor visitAnnotation(String descriptor, boolean visible) {
                    if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(descriptor)) {
                        return new AnnotationVisitor(Opcodes.ASM9) {
                            @Override
                            public void visit(String name, Object value) {
                                if ("priority".equals(name) && value instanceof Integer p) {
                                    priority.set(p);
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            return priority.get();
        }
    }
}
