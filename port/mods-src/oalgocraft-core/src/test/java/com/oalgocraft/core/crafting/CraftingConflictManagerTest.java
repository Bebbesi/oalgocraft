package com.oalgocraft.core.crafting;

import com.google.gson.JsonParser;
import io.netty.buffer.Unpooled;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingMenu;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.Opcodes;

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
        assertFalse(CraftingConflictManager.onRefinedStorageUpdateResult(null, null));
        CraftingConflictManager.onTinkersSlotUpdated(null);
        CraftingConflictManager.onPolymorphRecipeSelected(null, null);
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
                "RefinedStorageRecipeMatrixConflictMixin",
                "ResultSlotConflictMixin",
                "StorageNetworkConflictMixin",
                "TinkersCraftingStationConflictMixin",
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
