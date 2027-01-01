package com.oalgocraft.core.crafting;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.mixin.AbstractCraftingMenuAccessor;
import com.oalgocraft.core.mixin.TransientCraftingContainerAccessor;
import com.oalgocraft.core.progression.AgeState;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.ItemAges;
import com.oalgocraft.core.rules.RulesManager;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.ref.WeakReference;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.BiConsumer;
import java.util.function.BiPredicate;
import java.util.function.Function;
import java.util.function.Predicate;
import net.minecraft.core.NonNullList;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.network.protocol.game.ClientboundContainerSetSlotPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AbstractCraftingMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.RecipeCraftingHolder;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.gamerules.GameRules;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.common.CommonHooks;
import net.neoforged.neoforge.event.entity.player.PlayerContainerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.network.PacketDistributor;
import org.jspecify.annotations.Nullable;

/**
 * Server-side crafting recipe conflict engine with sticky per-{@code (playerId, containerId)} selection.
 * <p>
 * Supports vanilla 3x3 {@code CraftingMenu}, 2x2 {@code InventoryMenu}, FastWorkbench
 * ({@code FastBenchUtil} + {@code CraftResultSlotExt}), Curios 2x2 {@code CuriosMenu}, Cooking for
 * Blockheads {@code CuttingBoardMenu}, Immersive Engineering {@code CraftingTableMenu}, Simple Storage
 * Network {@code ContainerNetwork}, Tinkers' Construct {@code CraftingStationBlockEntity}, Refined
 * Storage {@code RecipeMatrix}, Polymorph JEI {@code +} transfer hints, and any generic modded menu
 * delegating to {@code CraftingMenu.slotChangedCraftingGrid}.
 * <p>
 * The core sorting/dedup/selection/wrap helpers are pure Java with no Minecraft runtime bootstrapping
 * requirement so they can be thoroughly verified in plain JUnit 5 tests.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class CraftingConflictManager {
    public record MenuKey(UUID playerId, int containerId) {
    }

    public record RecipeCandidate<T>(String recipeId, T value, boolean locked) {
    }

    public record SelectionResult<T>(
            List<RecipeCandidate<T>> options,
            int selectedIndex,
            @Nullable String selectedRecipeId) {
        public boolean isEmpty() {
            return options.isEmpty();
        }

        public @Nullable RecipeCandidate<T> selected() {
            if (options.isEmpty() || selectedIndex < 0 || selectedIndex >= options.size()) {
                return null;
            }
            return options.get(selectedIndex);
        }

        public @Nullable T selectedValue() {
            RecipeCandidate<T> candidate = selected();
            return candidate == null ? null : candidate.value();
        }
    }

    private record MatchedOutput(
            RecipeHolder<CraftingRecipe> holder,
            ItemStack output,
            int requiredAge,
            boolean locked,
            String recipeId) {
    }

    private record GenericMenuBinding(
            WeakReference<AbstractContainerMenu> menuRef,
            CraftingContainer craftSlots,
            ResultContainer resultSlots) {
    }

    private static final ConcurrentHashMap<MenuKey, String> SELECTED_RECIPES = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<MenuKey, CraftingConflictPayload> LAST_SENT = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<MenuKey, GenericMenuBinding> GENERIC_BINDINGS = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, String> MOD_DISPLAY_NAMES = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, Long> FAILURE_LOG_TIMESTAMPS = new ConcurrentHashMap<>();
    private static final long FAILURE_LOG_COOLDOWN_MS = 30_000L;
    private static final int MAX_FAILURE_LOG_KEYS = 256;

    private CraftingConflictManager() {
    }

    // ------------------------------------------------------------------ pure selection engine

    /**
     * Sorts matching recipes deterministically (Age-unlocked first, then {@code recipeId} ascending),
     * deduplicates identical outputs keeping the first occurrence (so an unlocked duplicate always beats
     * a locked duplicate), and resolves the sticky selected index.
     */
    public static <T> SelectionResult<T> selectAndDedup(
            List<T> rawMatches,
            Function<T, String> idFn,
            Predicate<T> lockedFn,
            BiPredicate<T, T> sameOutputFn,
            @Nullable String preferredRecipeId) {
        if (rawMatches == null || rawMatches.isEmpty()) {
            return new SelectionResult<>(List.of(), 0, null);
        }

        List<RecipeCandidate<T>> sorted = new ArrayList<>(rawMatches.size());
        T preferredValue = null;
        for (T entry : rawMatches) {
            if (entry == null) {
                continue;
            }
            String id = idFn.apply(entry);
            if (id == null) {
                continue;
            }
            if (preferredRecipeId != null && preferredRecipeId.equals(id)) {
                preferredValue = entry;
            }
            sorted.add(new RecipeCandidate<>(id, entry, lockedFn.test(entry)));
        }
        if (sorted.isEmpty()) {
            return new SelectionResult<>(List.of(), 0, null);
        }

        sorted.sort(Comparator
                .<RecipeCandidate<T>, Boolean>comparing(RecipeCandidate::locked)
                .thenComparing(RecipeCandidate::recipeId));

        List<RecipeCandidate<T>> deduped = new ArrayList<>(sorted.size());
        for (RecipeCandidate<T> candidate : sorted) {
            boolean duplicate = false;
            for (RecipeCandidate<T> existing : deduped) {
                if (sameOutputFn.test(existing.value(), candidate.value())) {
                    duplicate = true;
                    break;
                }
            }
            if (!duplicate) {
                deduped.add(candidate);
            }
        }

        int selectedIndex = 0;
        if (preferredRecipeId != null) {
            int exactIndex = -1;
            int sameOutputIndex = -1;
            for (int i = 0; i < deduped.size(); i++) {
                RecipeCandidate<T> candidate = deduped.get(i);
                if (preferredRecipeId.equals(candidate.recipeId())) {
                    exactIndex = i;
                    break;
                }
                if (sameOutputIndex < 0 && preferredValue != null
                        && sameOutputFn.test(candidate.value(), preferredValue)) {
                    sameOutputIndex = i;
                }
            }
            if (exactIndex >= 0) {
                selectedIndex = exactIndex;
            } else if (sameOutputIndex >= 0) {
                selectedIndex = sameOutputIndex;
            }
        }

        return new SelectionResult<>(List.copyOf(deduped), selectedIndex, deduped.get(selectedIndex).recipeId());
    }

    /** Wraps {@code currentIndex + delta} into {@code [0, size - 1]} safely without integer overflow. */
    public static int wrapIndex(int currentIndex, int delta, int size) {
        if (size <= 1) {
            return 0;
        }
        return (int) Math.floorMod((long) currentIndex + delta, size);
    }

    /**
     * Returns whether closing a container must send an explicit empty {@link CraftingConflictPayload}
     * to clear client state (essential for {@code InventoryMenu} {@code containerId == 0}, whose
     * {@code removed()} clears grid slots with {@code removeItemNoUpdate} without firing
     * {@code slotsChanged}).
     */
    static boolean shouldSendClearOnClose(@Nullable CraftingConflictPayload previous) {
        return previous != null && previous.totalCount() > 1;
    }

    static @Nullable CraftingRecipe resolveSelectedCraftingRecipe(@Nullable RecipeHolder<?> used) {
        if (used != null && used.value() instanceof CraftingRecipe craftingRecipe) {
            return craftingRecipe;
        }
        return null;
    }

    // ------------------------------------------------------------------ state management & cleanup

    static @Nullable String getSelectedRecipe(UUID playerId, int containerId) {
        if (playerId == null) {
            return null;
        }
        return SELECTED_RECIPES.get(new MenuKey(playerId, containerId));
    }

    static void setSelectedRecipe(UUID playerId, int containerId, @Nullable String recipeId) {
        if (playerId == null) {
            return;
        }
        MenuKey key = new MenuKey(playerId, containerId);
        if (recipeId == null || recipeId.isEmpty()) {
            SELECTED_RECIPES.remove(key);
        } else {
            SELECTED_RECIPES.put(key, recipeId);
        }
    }

    static void recordLastSentForTest(UUID playerId, int containerId, CraftingConflictPayload payload) {
        if (playerId != null && payload != null) {
            LAST_SENT.put(new MenuKey(playerId, containerId), payload);
        }
    }

    static void registerGenericBinding(
            UUID playerId,
            int containerId,
            AbstractContainerMenu menu,
            CraftingContainer craftSlots,
            ResultContainer resultSlots) {
        if (playerId == null || menu == null || craftSlots == null || resultSlots == null) {
            return;
        }
        GENERIC_BINDINGS.put(
                new MenuKey(playerId, containerId),
                new GenericMenuBinding(new WeakReference<>(menu), craftSlots, resultSlots));
    }

    static @Nullable GenericMenuBinding getGenericBinding(UUID playerId, int containerId, AbstractContainerMenu menu) {
        if (playerId == null || menu == null) {
            return null;
        }
        MenuKey key = new MenuKey(playerId, containerId);
        GenericMenuBinding binding = GENERIC_BINDINGS.get(key);
        if (binding == null) {
            return null;
        }
        AbstractContainerMenu boundMenu = binding.menuRef().get();
        if (boundMenu != menu) {
            GENERIC_BINDINGS.remove(key, binding);
            return null;
        }
        return binding;
    }

    static @Nullable CraftingConflictPayload clearContainerAndReturnPrevious(UUID playerId, int containerId) {
        if (playerId == null) {
            return null;
        }
        MenuKey key = new MenuKey(playerId, containerId);
        SELECTED_RECIPES.remove(key);
        GENERIC_BINDINGS.remove(key);
        return LAST_SENT.remove(key);
    }

    static void clearContainer(UUID playerId, int containerId) {
        clearContainerAndReturnPrevious(playerId, containerId);
    }

    static void clearPlayer(UUID playerId) {
        if (playerId == null) {
            return;
        }
        SELECTED_RECIPES.keySet().removeIf(key -> key.playerId().equals(playerId));
        LAST_SENT.keySet().removeIf(key -> key.playerId().equals(playerId));
        GENERIC_BINDINGS.keySet().removeIf(key -> key.playerId().equals(playerId));
        TinkersBridge.clearPlayer(playerId);
        RefinedStorageBridge.clearPlayer(playerId);
    }

    static void clearAll() {
        SELECTED_RECIPES.clear();
        LAST_SENT.clear();
        GENERIC_BINDINGS.clear();
        FAILURE_LOG_TIMESTAMPS.clear();
        TinkersBridge.clearAll();
        RefinedStorageBridge.clearAll();
    }

    static int trackedSelectionCount() {
        return SELECTED_RECIPES.size();
    }

    static int trackedSnapshotCount() {
        return LAST_SENT.size();
    }

    static int trackedGenericBindingCount() {
        return GENERIC_BINDINGS.size();
    }

    @SubscribeEvent
    public static void onContainerOpen(PlayerContainerEvent.Open event) {
        if (!(event.getEntity() instanceof ServerPlayer serverPlayer)
                || !(serverPlayer.level() instanceof ServerLevel level)) {
            return;
        }
        AbstractContainerMenu menu = event.getContainer();
        if (menu == null) {
            return;
        }
        UUID playerId = serverPlayer.getUUID();
        int containerId = menu.containerId;
        CraftingConflictPayload stale = clearContainerAndReturnPrevious(playerId, containerId);
        if (shouldSendClearOnClose(stale) && !serverPlayer.hasDisconnected() && serverPlayer.connection != null) {
            PacketDistributor.sendToPlayer(serverPlayer, CraftingConflictPayload.empty(containerId));
        }

        if (menu instanceof AbstractCraftingMenu craftMenu) {
            AbstractCraftingMenuAccessor accessor = (AbstractCraftingMenuAccessor) craftMenu;
            CraftingContainer craftSlots = accessor.oalgocraft$getCraftSlots();
            ResultContainer resultSlots = accessor.oalgocraft$getResultSlots();
            if (craftSlots != null && resultSlots != null && !craftSlots.isEmpty()) {
                onVanillaSlotChanged(craftMenu, level, serverPlayer, craftSlots, resultSlots, null);
            }
            return;
        }
        if (TinkersBridge.onMenuOpen(level, serverPlayer, menu)) {
            return;
        }
        if (RefinedStorageBridge.onMenuOpen(level, serverPlayer, menu)) {
            return;
        }
        StorageNetworkBridge.onMenuOpen(level, serverPlayer, menu);
    }

    @SubscribeEvent
    public static void onContainerClose(PlayerContainerEvent.Close event) {
        if (event.getEntity() == null || event.getContainer() == null) {
            return;
        }
        UUID playerId = event.getEntity().getUUID();
        int containerId = event.getContainer().containerId;
        CraftingConflictPayload previous = clearContainerAndReturnPrevious(playerId, containerId);
        TinkersBridge.onMenuClose(playerId, containerId);
        RefinedStorageBridge.onMenuClose(playerId, containerId);
        if (event.getEntity() instanceof ServerPlayer serverPlayer
                && shouldSendClearOnClose(previous)
                && !serverPlayer.hasDisconnected()
                && serverPlayer.connection != null) {
            PacketDistributor.sendToPlayer(serverPlayer, CraftingConflictPayload.empty(containerId));
        }
    }

    @SubscribeEvent
    public static void onPlayerLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() == null) {
            return;
        }
        clearPlayer(event.getEntity().getUUID());
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        clearAll();
    }

    // ------------------------------------------------------------------ server hooks

    /**
     * Records an explicit recipe hint (e.g. from Recipe Book / JEI placement clicks) before
     * FastWorkbench's priority-1000 mixin cancels {@code CraftingMenu.slotChangedCraftingGrid},
     * so the subsequent queued FastWorkbench evaluation honors the exact recipe the player clicked.
     */
    public static void recordRecipeHint(
            @Nullable AbstractContainerMenu menu,
            @Nullable Player player,
            @Nullable RecipeHolder<CraftingRecipe> recipeHint) {
        if (menu == null || !(player instanceof ServerPlayer serverPlayer) || recipeHint == null) {
            return;
        }
        if (serverPlayer.containerMenu != menu) {
            return;
        }
        setSelectedRecipe(serverPlayer.getUUID(), menu.containerId, recipeIdString(recipeHint));
    }

    /**
     * Honors Polymorph's {@code CPacketPlayerRecipeSelection} (sent by JEI {@code +} transfer via
     * {@code PolymorphJeiPlugin} or Polymorph widgets) by recording the chosen recipe ID as sticky
     * selection and refreshing persistent crafting menus immediately.
     */
    public static void onPolymorphRecipeSelected(@Nullable ServerPlayer player, @Nullable Identifier recipeId) {
        if (player == null || recipeId == null || !(player.level() instanceof ServerLevel level)) {
            return;
        }
        AbstractContainerMenu menu = player.containerMenu;
        if (menu == null) {
            return;
        }
        setSelectedRecipe(player.getUUID(), menu.containerId, recipeId.toString());
        if (TinkersBridge.reapplySelection(level, player, menu)) {
            return;
        }
        RefinedStorageBridge.reapplySelection(level, player, menu);
    }

    /**
     * Resolves remaining items for vanilla {@link ResultSlot#onTake} using the active
     * {@link RecipeCraftingHolder#getRecipeUsed()} rather than querying {@code RecipeManager.getRecipeFor}
     * (which always picks recipe 0 and returns wrong remainders for non-default conflicting recipes).
     */
    public static @Nullable NonNullList<ItemStack> resolveResultSlotRemainingItems(
            @Nullable Container resultContainer,
            @Nullable CraftingInput input,
            @Nullable Level level) {
        if (!(level instanceof ServerLevel serverLevel)
                || input == null
                || !(resultContainer instanceof RecipeCraftingHolder holder)) {
            return null;
        }
        CraftingRecipe selected = resolveSelectedCraftingRecipe(holder.getRecipeUsed());
        if (selected == null) {
            return null;
        }
        try {
            if (!selected.matches(input, serverLevel)) {
                return null;
            }
            return selected.getRemainingItems(input);
        } catch (RuntimeException e) {
            logRecipeFailure(
                    "remaining:" + selected.getClass().getName(),
                    "[oalgocraft] Falling back to vanilla remaining items for {} ({})",
                    e.getMessage());
            return null;
        }
    }

    /**
     * Resolves the real menu slot index backing {@code resultSlots} instead of assuming index 0,
     * preventing non-standard modded crafting menus from overwriting slot 0 with a phantom result.
     */
    static int findResultSlotIndex(@Nullable AbstractContainerMenu menu, @Nullable ResultContainer resultSlots) {
        if (menu == null || menu.slots == null || menu.slots.isEmpty()) {
            return 0;
        }
        int fallbackResultSlot = -1;
        for (int i = 0, size = menu.slots.size(); i < size; i++) {
            Slot slot = menu.slots.get(i);
            if (slot == null) {
                continue;
            }
            if (resultSlots != null && slot.container == resultSlots) {
                if (slot.getContainerSlot() == 0) {
                    return i;
                }
                if (fallbackResultSlot < 0) {
                    fallbackResultSlot = i;
                }
            } else if (fallbackResultSlot < 0 && slot instanceof ResultSlot) {
                fallbackResultSlot = i;
            }
        }
        return fallbackResultSlot >= 0 ? fallbackResultSlot : 0;
    }

    /**
     * Handles {@code AbstractCraftingMenu} subclasses (such as Curios {@code CuriosMenu}) whose
     * {@code slotsChanged} bypassed {@code CraftingMenu.slotChangedCraftingGrid}.
     */
    public static boolean onAbstractCraftingMenuSlotsChanged(
            @Nullable AbstractCraftingMenu menu,
            @Nullable Player player) {
        if (menu == null || !(player instanceof ServerPlayer serverPlayer)
                || !(serverPlayer.level() instanceof ServerLevel serverLevel)) {
            return false;
        }
        AbstractCraftingMenuAccessor accessor = (AbstractCraftingMenuAccessor) menu;
        CraftingContainer craftSlots = accessor.oalgocraft$getCraftSlots();
        ResultContainer resultSlots = accessor.oalgocraft$getResultSlots();
        if (craftSlots == null || resultSlots == null) {
            return false;
        }
        onVanillaSlotChanged(menu, serverLevel, serverPlayer, craftSlots, resultSlots, null);
        return true;
    }

    /** Handles vanilla {@code CraftingMenu.slotChangedCraftingGrid} calls (3x3, 2x2, and modded callers). */
    public static void onVanillaSlotChanged(
            AbstractContainerMenu menu,
            ServerLevel level,
            Player player,
            CraftingContainer container,
            ResultContainer resultSlots,
            @Nullable RecipeHolder<CraftingRecipe> recipeHint) {
        if (!(player instanceof ServerPlayer serverPlayer) || menu == null) {
            return;
        }
        if (serverPlayer.containerMenu != menu) {
            return;
        }

        UUID playerId = serverPlayer.getUUID();
        int containerId = menu.containerId;
        if (!(menu instanceof AbstractCraftingMenu)) {
            registerGenericBinding(playerId, containerId, menu, container, resultSlots);
        }

        CraftingInput input = container.asCraftInput();
        String preferredId = recipeHint != null
                ? recipeIdString(recipeHint)
                : getSelectedRecipe(playerId, containerId);

        SelectionResult<MatchedOutput> selection = findAndSelect(level, serverPlayer, input, preferredId);
        MatchedOutput chosen = selection.selectedValue();
        ItemStack result = ItemStack.EMPTY;

        if (chosen != null) {
            if (resultSlots.setRecipeUsed(serverPlayer, chosen.holder())) {
                result = chosen.output().copy();
                setSelectedRecipe(playerId, containerId, chosen.recipeId());
            } else {
                resultSlots.setRecipeUsed(null);
                SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
            }
        } else {
            resultSlots.setRecipeUsed(null);
            SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
        }

        int resultSlotIndex = findResultSlotIndex(menu, resultSlots);
        resultSlots.setItem(0, result);
        if (menu instanceof AbstractCraftingMenu) {
            // FastWorkbench replaces AbstractCraftingMenu's ResultSlot with CraftResultSlotExt whose
            // client-side set() is a no-op; RecipePayload is required to update the client result slot.
            FastBenchBridge.sendRecipePayload(serverPlayer, result);
        }
        menu.setRemoteSlot(resultSlotIndex, result);
        serverPlayer.connection.send(
                new ClientboundContainerSetSlotPacket(containerId, menu.incrementStateId(), resultSlotIndex, result));
        CraftingConflictPayload snapshot = result.isEmpty()
                ? CraftingConflictPayload.empty(containerId)
                : buildPayload(containerId, selection);
        sendSnapshotIfChanged(serverPlayer, snapshot);
    }

    /** Handles FastWorkbench {@code FastBenchUtil.slotChangedCraftingGrid} with sticky conflict selection. */
    public static void onFastBenchSlotChanged(
            ServerLevel level,
            Player player,
            CraftingContainer inv,
            ResultContainer result) {
        if (!(player instanceof ServerPlayer serverPlayer)
                || !(inv instanceof TransientCraftingContainerAccessor accessor)) {
            return;
        }
        AbstractContainerMenu menu = accessor.oalgocraft$getMenu();
        if (menu == null || serverPlayer.containerMenu != menu) {
            return;
        }

        UUID playerId = serverPlayer.getUUID();
        int containerId = menu.containerId;
        CraftingInput input = inv.asCraftInput();
        @SuppressWarnings("unchecked")
        RecipeHolder<CraftingRecipe> oldRecipe = (RecipeHolder<CraftingRecipe>) result.getRecipeUsed();
        String preferredId = getSelectedRecipe(playerId, containerId);

        SelectionResult<MatchedOutput> selection = findAndSelect(level, serverPlayer, input, preferredId);
        MatchedOutput chosen = selection.selectedValue();
        RecipeHolder<CraftingRecipe> recipe = chosen != null ? chosen.holder() : null;
        ItemStack itemstack = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

        if (chosen != null) {
            setSelectedRecipe(playerId, containerId, chosen.recipeId());
        } else {
            SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
        }

        boolean outputMismatch = recipe != null && !ItemStack.matches(itemstack, result.getItem(0));
        if (shouldSyncFastBenchResult(oldRecipe == recipe, result.getItem(0).isEmpty(), recipe != null, outputMismatch)) {
            if (recipe != null) {
                if (!result.setRecipeUsed(serverPlayer, recipe)) {
                    result.setRecipeUsed(null);
                    itemstack = ItemStack.EMPTY;
                }
            } else {
                result.setRecipeUsed(null);
            }
            int resultSlotIndex = findResultSlotIndex(menu, result);
            result.setItem(0, itemstack);
            FastBenchBridge.sendRecipePayload(serverPlayer, itemstack);
            menu.setRemoteSlot(resultSlotIndex, itemstack);
            serverPlayer.connection.send(
                    new ClientboundContainerSetSlotPacket(containerId, menu.incrementStateId(), resultSlotIndex, itemstack));
        }

        CraftingConflictPayload snapshot = itemstack.isEmpty()
                ? CraftingConflictPayload.empty(containerId)
                : buildPayload(containerId, selection);
        sendSnapshotIfChanged(serverPlayer, snapshot);
    }

    /** Avoids sending redundant empty-slot sync packets when both previous and new recipes are null. */
    static boolean shouldSyncFastBenchResult(
            boolean sameRecipe,
            boolean resultEmpty,
            boolean hasRecipe,
            boolean dynamicMismatch) {
        boolean recipeChanged = !sameRecipe || (hasRecipe && resultEmpty);
        boolean emptyChanged = !hasRecipe && !resultEmpty;
        return recipeChanged || dynamicMismatch || emptyChanged;
    }

    /** Ensures FastWorkbench shift-craft uses the player's sticky selected recipe before looping. */
    public static void ensureSelectedRecipeBeforeShiftCraft(
            ServerLevel level,
            ServerPlayer player,
            AbstractContainerMenu menu,
            CraftingContainer craftMatrix,
            ResultContainer craftResult) {
        if (menu == null || player.containerMenu != menu) {
            return;
        }
        String selectedId = getSelectedRecipe(player.getUUID(), menu.containerId);
        if (selectedId == null) {
            return;
        }

        CraftingInput input = craftMatrix.asCraftInput();
        @SuppressWarnings("unchecked")
        RecipeHolder<CraftingRecipe> current = (RecipeHolder<CraftingRecipe>) craftResult.getRecipeUsed();
        if (current != null && selectedId.equals(recipeIdString(current)) && safeMatches(current, input, level)) {
            return;
        }

        SelectionResult<MatchedOutput> selection = findAndSelect(level, player, input, selectedId);
        MatchedOutput chosen = selection.selectedValue();
        if (chosen != null && chosen.recipeId().equals(selectedId)) {
            craftResult.setRecipeUsed(player, chosen.holder());
            craftResult.setItem(0, chosen.output().copy());
        }
    }

    /** Handles Simple Storage Network {@code ContainerNetwork.findMatchingRecipe}. */
    public static @Nullable CraftingRecipe onStorageNetworkSlotChanged(
            AbstractContainerMenu menu,
            Level level,
            Player player,
            CraftingContainer craftMatrix,
            ResultContainer craftResult) {
        if (!(level instanceof ServerLevel serverLevel) || !(player instanceof ServerPlayer serverPlayer)) {
            return null;
        }
        UUID playerId = serverPlayer.getUUID();
        int containerId = menu.containerId;
        String preferredId = getSelectedRecipe(playerId, containerId);
        SelectionResult<MatchedOutput> selection =
                findAndSelect(serverLevel, serverPlayer, craftMatrix.asCraftInput(), preferredId);
        MatchedOutput chosen = selection.selectedValue();

        ItemStack result = ItemStack.EMPTY;
        CraftingRecipe recipeCurrent = null;
        if (chosen != null) {
            if (craftResult.setRecipeUsed(serverPlayer, chosen.holder())) {
                result = chosen.output().copy();
                recipeCurrent = chosen.holder().value();
                setSelectedRecipe(playerId, containerId, chosen.recipeId());
            } else {
                craftResult.setRecipeUsed(null);
                SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
            }
        } else {
            craftResult.setRecipeUsed(null);
            SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
        }

        int resultSlotIndex = findResultSlotIndex(menu, craftResult);
        craftResult.setItem(0, result);
        menu.setRemoteSlot(resultSlotIndex, result);
        serverPlayer.connection.send(
                new ClientboundContainerSetSlotPacket(containerId, menu.incrementStateId(), resultSlotIndex, result));
        if (serverPlayer.containerMenu == menu) {
            CraftingConflictPayload snapshot = result.isEmpty()
                    ? CraftingConflictPayload.empty(containerId)
                    : buildPayload(containerId, selection);
            sendSnapshotIfChanged(serverPlayer, snapshot);
        }
        return recipeCurrent;
    }

    /** Resolves sticky selected recipe during Simple Storage Network {@code craftShift}. */
    public static @Nullable CraftingRecipe resolveStorageNetworkStickyRecipe(
            AbstractContainerMenu menu,
            Level level,
            @Nullable Player player,
            CraftingContainer craftMatrix) {
        if (!(level instanceof ServerLevel serverLevel) || !(player instanceof ServerPlayer serverPlayer)) {
            return null;
        }
        String preferredId = getSelectedRecipe(serverPlayer.getUUID(), menu.containerId);
        SelectionResult<MatchedOutput> selection =
                findAndSelect(serverLevel, serverPlayer, craftMatrix.asCraftInput(), preferredId);
        MatchedOutput chosen = selection.selectedValue();
        return chosen != null ? chosen.holder().value() : null;
    }

    /** Handles Tinkers' Construct {@code CraftingStationBlockEntity.calcResult(Player)}. */
    public static @Nullable ItemStack onTinkersCalcResult(Object blockEntity, @Nullable Player player) {
        return TinkersBridge.onCalcResult(blockEntity, player);
    }

    /** Clears Tinkers' Construct conflict state when the station grid becomes empty. */
    public static void onTinkersSlotUpdated(Object blockEntity) {
        TinkersBridge.onSlotUpdated(blockEntity);
    }

    /** Handles Refined Storage {@code RecipeMatrix.updateResult(Level)} when crafting viewers are open. */
    public static boolean onRefinedStorageUpdateResult(Object recipeMatrix, Level level) {
        return RefinedStorageBridge.onUpdateResult(recipeMatrix, level);
    }

    /** Cycles the active crafting recipe for the player's currently open container. */
    public static void cycle(ServerPlayer player, int containerId, int delta) {
        if (player == null || delta == 0 || !(player.level() instanceof ServerLevel level)) {
            return;
        }
        AbstractContainerMenu menu = player.containerMenu;
        if (menu == null || menu.containerId != containerId) {
            return;
        }

        if (menu instanceof AbstractCraftingMenu craftMenu) {
            AbstractCraftingMenuAccessor accessor = (AbstractCraftingMenuAccessor) craftMenu;
            cycleStandardCraftingMenu(
                    level, player, craftMenu,
                    accessor.oalgocraft$getCraftSlots(),
                    accessor.oalgocraft$getResultSlots(),
                    true, delta);
            return;
        }

        GenericMenuBinding generic = getGenericBinding(player.getUUID(), containerId, menu);
        if (generic != null) {
            cycleStandardCraftingMenu(
                    level, player, menu, generic.craftSlots(), generic.resultSlots(), false, delta);
            return;
        }

        if (StorageNetworkBridge.tryCycle(level, player, menu, delta)) {
            return;
        }
        if (TinkersBridge.tryCycle(level, player, menu, delta)) {
            return;
        }
        if (RefinedStorageBridge.tryCycle(level, player, menu, delta)) {
            return;
        }
        SophisticatedBridge.tryCycle(level, player, menu, delta);
    }

    private static void cycleStandardCraftingMenu(
            ServerLevel level,
            ServerPlayer player,
            AbstractContainerMenu menu,
            CraftingContainer craftSlots,
            ResultContainer resultSlots,
            boolean isAbstractCraftingMenu,
            int delta) {
        int containerId = menu.containerId;
        UUID playerId = player.getUUID();

        String currentId = getSelectedRecipe(playerId, containerId);
        if (currentId == null && resultSlots.getRecipeUsed() != null) {
            currentId = recipeIdString(resultSlots.getRecipeUsed());
        }

        SelectionResult<MatchedOutput> selection = findAndSelect(level, player, craftSlots.asCraftInput(), currentId);
        if (selection.options().size() <= 1) {
            if (selection.selected() != null) {
                setSelectedRecipe(playerId, containerId, selection.selected().recipeId());
            } else {
                SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
            }
            sendSnapshotIfChanged(player, buildPayload(containerId, selection));
            return;
        }

        int nextIndex = wrapIndex(selection.selectedIndex(), delta, selection.options().size());
        SelectionResult<MatchedOutput> updated =
                new SelectionResult<>(selection.options(), nextIndex, selection.options().get(nextIndex).recipeId());
        MatchedOutput chosen = updated.selectedValue();
        if (chosen == null) {
            return;
        }

        if (isAbstractCraftingMenu) {
            FastBenchBridge.cancelPending(craftSlots);
        }

        int resultSlotIndex = findResultSlotIndex(menu, resultSlots);
        ItemStack output = chosen.output().copy();
        setSelectedRecipe(playerId, containerId, chosen.recipeId());
        if (!resultSlots.setRecipeUsed(player, chosen.holder())) {
            resultSlots.setRecipeUsed(chosen.holder());
        }
        resultSlots.setItem(0, output);

        if (isAbstractCraftingMenu) {
            FastBenchBridge.sendRecipePayload(player, output);
        }
        menu.setRemoteSlot(resultSlotIndex, output);
        player.connection.send(new ClientboundContainerSetSlotPacket(containerId, menu.incrementStateId(), resultSlotIndex, output));
        menu.broadcastChanges();

        CraftingConflictPayload payload = buildPayload(containerId, updated);
        LAST_SENT.put(new MenuKey(playerId, containerId), payload);
        PacketDistributor.sendToPlayer(player, payload);
    }

    // ------------------------------------------------------------------ matching & payload helpers

    private static SelectionResult<MatchedOutput> findAndSelect(
            ServerLevel level,
            ServerPlayer player,
            CraftingInput input,
            @Nullable String preferredId) {
        if (input.isEmpty()) {
            return new SelectionResult<>(List.of(), 0, null);
        }

        Player previousCraftingPlayer = CommonHooks.getCraftingPlayer();
        CommonHooks.setCraftingPlayer(player);
        try {
            RecipeMap recipeMap = level.recipeAccess().recipeMap();
            List<RecipeHolder<CraftingRecipe>> matching;
            try {
                matching = recipeMap.getRecipesFor(RecipeType.CRAFTING, input, level).toList();
            } catch (RuntimeException e) {
                logRecipeFailure("getRecipesFor:" + e.getClass().getName(),
                        "[oalgocraft] Crafting recipe lookup failed for {} ({}); falling back to safe per-recipe matching",
                        e.getMessage());
                matching = collectSafeMatches(
                        recipeMap.byType(RecipeType.CRAFTING),
                        holder -> safeMatches(holder, input, level),
                        CraftingConflictManager::recipeIdString,
                        (id, ex) -> logRecipeFailure(
                                "match:" + id,
                                "[oalgocraft] Skipping failing crafting recipe match {} ({})",
                                ex.getMessage()));
            }
            if (matching.isEmpty()) {
                return new SelectionResult<>(List.of(), 0, null);
            }

            boolean limitedCrafting = level.getGameRules().get(GameRules.LIMITED_CRAFTING);
            ItemAges ages = RulesManager.server();
            boolean exemptCreative = player.isCreative() && ages.rules().exemptCreative();
            int playerAge = AgeState.getAge(player);
            var enabledFeatures = level.enabledFeatures();

            List<MatchedOutput> rawMatches = new ArrayList<>(matching.size());
            for (RecipeHolder<CraftingRecipe> holder : matching) {
                CraftingRecipe recipe = holder.value();
                if (limitedCrafting && !recipe.isSpecial() && !player.getRecipeBook().contains(holder.id())) {
                    continue;
                }
                ItemStack assembled = safeAssemble(holder, input);
                if (assembled.isEmpty() || !assembled.isItemEnabled(enabledFeatures)) {
                    continue;
                }
                int requiredAge = ages.age(assembled);
                boolean locked = !exemptCreative && requiredAge > playerAge;
                rawMatches.add(new MatchedOutput(holder, assembled, requiredAge, locked, recipeIdString(holder)));
            }

            return selectAndDedup(
                    rawMatches,
                    MatchedOutput::recipeId,
                    MatchedOutput::locked,
                    CraftingConflictManager::sameOutput,
                    preferredId);
        } finally {
            CommonHooks.setCraftingPlayer(previousCraftingPlayer);
        }
    }

    static <T> List<T> collectSafeMatches(
            Iterable<T> candidates,
            Predicate<T> matcher,
            Function<T, String> idFn,
            BiConsumer<String, RuntimeException> onFailure) {
        if (candidates == null) {
            return List.of();
        }
        List<T> matched = new ArrayList<>();
        for (T candidate : candidates) {
            if (candidate == null) {
                continue;
            }
            try {
                if (matcher.test(candidate)) {
                    matched.add(candidate);
                }
            } catch (RuntimeException ex) {
                if (onFailure != null) {
                    String id = idFn != null ? idFn.apply(candidate) : String.valueOf(candidate);
                    onFailure.accept(id, ex);
                }
            }
        }
        return matched;
    }

    static boolean shouldLogWarning(
            ConcurrentHashMap<String, Long> timestamps, String key, long nowMs, long cooldownMs) {
        if (timestamps.size() >= MAX_FAILURE_LOG_KEYS && !timestamps.containsKey(key)) {
            timestamps.clear();
        }
        Long previous = timestamps.get(key);
        if (previous != null && nowMs - previous < cooldownMs) {
            return false;
        }
        timestamps.put(key, nowMs);
        return true;
    }

    private static void logRecipeFailure(String key, String message, @Nullable String detail) {
        if (shouldLogWarning(FAILURE_LOG_TIMESTAMPS, key, System.currentTimeMillis(), FAILURE_LOG_COOLDOWN_MS)) {
            OalgoCraft.LOG.warn(message, key, detail);
        }
    }

    private static boolean safeMatches(RecipeHolder<CraftingRecipe> holder, CraftingInput input, ServerLevel level) {
        try {
            return holder.value().matches(input, level);
        } catch (RuntimeException e) {
            String id = recipeIdString(holder);
            logRecipeFailure(
                    "match:" + id,
                    "[oalgocraft] Skipping failing crafting recipe match {} ({})",
                    e.getMessage());
            return false;
        }
    }

    private static ItemStack safeAssemble(RecipeHolder<CraftingRecipe> holder, CraftingInput input) {
        try {
            ItemStack assembled = holder.value().assemble(input);
            return assembled == null ? ItemStack.EMPTY : assembled;
        } catch (RuntimeException e) {
            OalgoCraft.LOG.debug("[oalgocraft] skipping failing recipe assemble {}: {}",
                    recipeIdString(holder), e.getMessage());
            return ItemStack.EMPTY;
        }
    }

    private static boolean sameOutput(MatchedOutput a, MatchedOutput b) {
        ItemStack stackA = a.output();
        ItemStack stackB = b.output();
        return stackA.getCount() == stackB.getCount() && ItemStack.isSameItemSameComponents(stackA, stackB);
    }

    private static CraftingConflictPayload buildPayload(int containerId, SelectionResult<MatchedOutput> selection) {
        if (selection.options().size() <= 1) {
            return CraftingConflictPayload.empty(containerId);
        }
        MatchedOutput selected = selection.selectedValue();
        if (selected == null) {
            return CraftingConflictPayload.empty(containerId);
        }
        return buildPayload(
                containerId,
                selection.selectedIndex(),
                selection.options().size(),
                selected.recipeId(),
                selected.output(),
                selected.requiredAge(),
                selected.locked());
    }

    static String formatOutputLabel(String hoverName, boolean locked, int requiredAge) {
        if (!locked) {
            return hoverName;
        }
        return requiredAge > 0 ? hoverName + " [Age " + requiredAge + "]" : hoverName + " [Sealed]";
    }

    private static CraftingConflictPayload buildPayload(
            int containerId,
            int selectedIndex,
            int totalCount,
            String recipeId,
            ItemStack output,
            int requiredAge,
            boolean locked) {
        if (totalCount <= 1) {
            return CraftingConflictPayload.empty(containerId);
        }
        String label = formatOutputLabel(output.getHoverName().getString(), locked, requiredAge);
        String modName = resolveModDisplayName(output);
        return new CraftingConflictPayload(containerId, selectedIndex, totalCount, recipeId, label, modName);
    }

    private static void sendSnapshotIfChanged(ServerPlayer player, CraftingConflictPayload payload) {
        if (player.hasDisconnected() || player.connection == null) {
            return;
        }
        MenuKey key = new MenuKey(player.getUUID(), payload.containerId());
        if (payload.totalCount() <= 1) {
            CraftingConflictPayload previous = LAST_SENT.remove(key);
            if (previous != null && previous.totalCount() > 1) {
                PacketDistributor.sendToPlayer(player, payload);
            }
            return;
        }
        CraftingConflictPayload previous = LAST_SENT.put(key, payload);
        if (!payload.equals(previous)) {
            PacketDistributor.sendToPlayer(player, payload);
        }
    }

    private static String recipeIdString(RecipeHolder<?> holder) {
        return holder.id().identifier().toString();
    }

    private static String resolveModDisplayName(ItemStack stack) {
        Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        String namespace = id == null ? "" : id.getNamespace();
        if (namespace.isEmpty()) {
            return "";
        }
        return MOD_DISPLAY_NAMES.computeIfAbsent(namespace, ns -> {
            try {
                ModList list = ModList.get();
                if (list != null) {
                    return list.getModContainerById(ns)
                            .map(container -> container.getModInfo().getDisplayName())
                            .orElse(ns);
                }
            } catch (Throwable ignored) {
                // Standalone unit tests without ModList.
            }
            return ns;
        });
    }

    static boolean isModLoadedSafe(String modId) {
        try {
            ModList list = ModList.get();
            return list != null && list.isLoaded(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    static @Nullable Class<?> loadClassMultiLoader(String className, @Nullable String modId) {
        ClassLoader ownLoader = CraftingConflictManager.class.getClassLoader();
        try {
            return Class.forName(className, false, ownLoader);
        } catch (ClassNotFoundException ignored) {
            // Try TCCL and JPMS ModuleLayer classloaders below.
        }
        ClassLoader tccl = Thread.currentThread().getContextClassLoader();
        if (tccl != null && tccl != ownLoader) {
            try {
                return Class.forName(className, false, tccl);
            } catch (ClassNotFoundException ignored) {
                // Fall through to ModuleLayer lookup.
            }
        }
        ModuleLayer layer = CraftingConflictManager.class.getModule().getLayer();
        if (layer != null) {
            if (modId != null) {
                Optional<Module> modModule = layer.findModule(modId);
                if (modModule.isPresent()) {
                    ClassLoader modLoader = modModule.get().getClassLoader();
                    if (modLoader != null && modLoader != ownLoader && modLoader != tccl) {
                        try {
                            return Class.forName(className, false, modLoader);
                        } catch (ClassNotFoundException ignored) {
                            // Try remaining layer loaders below.
                        }
                    }
                }
            }
            java.util.Set<ClassLoader> tried = java.util.Collections.newSetFromMap(new java.util.IdentityHashMap<>());
            if (ownLoader != null) {
                tried.add(ownLoader);
            }
            if (tccl != null) {
                tried.add(tccl);
            }
            for (Module module : layer.modules()) {
                ClassLoader loader = module.getClassLoader();
                if (loader != null && tried.add(loader)) {
                    try {
                        return Class.forName(className, false, loader);
                    } catch (ClassNotFoundException ignored) {
                        // Continue searching distinct module classloaders.
                    }
                }
            }
        }
        try {
            return Class.forName(className);
        } catch (ClassNotFoundException ignored) {
            return null;
        }
    }

    // ------------------------------------------------------------------ optional mod bridges

    /**
     * JPMS-hardened reflective bridge so {@code oalgocraft-core} stays 100% standalone without
     * FastWorkbench while reliably syncing {@code RecipePayload} (required because
     * {@code CraftResultSlotExt.set(ItemStack)} is a no-op on clients) and cancelling stale pending
     * tick updates on recipe cycle.
     */
    private static final class FastBenchBridge {
        private static final @Nullable Handles HANDLES = resolveHandles();

        private record Handles(
                @Nullable MethodHandle recipePayloadCtorHandle,
                @Nullable Constructor<?> recipePayloadCtorFallback,
                @Nullable Class<?> craftingInventoryExtClass,
                @Nullable Method cancelPendingMethod,
                @Nullable Field pendingUpdatesMapField) {
        }

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("fastbench")) {
                return null;
            }
            Class<?> payloadClass = loadClassMultiLoader("dev.shadowsoffire.fastbench.net.RecipePayload", "fastbench");
            if (payloadClass == null) {
                OalgoCraft.LOG.warn("[oalgocraft] FastWorkbench RecipePayload class not found despite fastbench loaded");
                return null;
            }
            MethodHandle handle = null;
            Constructor<?> fallbackCtor = null;
            try {
                handle = MethodHandles.publicLookup().findConstructor(
                        payloadClass, MethodType.methodType(void.class, ItemStack.class));
            } catch (ReflectiveOperationException e) {
                try {
                    fallbackCtor = payloadClass.getConstructor(ItemStack.class);
                } catch (ReflectiveOperationException e2) {
                    OalgoCraft.LOG.warn("[oalgocraft] FastWorkbench RecipePayload bridge unavailable: {}", e2.getMessage());
                    return null;
                }
            }

            Class<?> extClass = loadClassMultiLoader("dev.shadowsoffire.fastbench.util.CraftingInventoryExt", "fastbench");
            Method cancelPending = null;
            Field updatesField = null;
            if (extClass != null) {
                Class<?> mgrClass = loadClassMultiLoader("dev.shadowsoffire.fastbench.util.SlotUpdateManager", "fastbench");
                if (mgrClass != null) {
                    try {
                        cancelPending = mgrClass.getDeclaredMethod("cancelPending", extClass);
                        cancelPending.setAccessible(true);
                    } catch (ReflectiveOperationException ignored) {
                        cancelPending = null;
                    }
                    if (cancelPending == null) {
                        try {
                            updatesField = mgrClass.getDeclaredField("UPDATES");
                            updatesField.setAccessible(true);
                        } catch (ReflectiveOperationException ignored) {
                            updatesField = null;
                        }
                    }
                }
            }
            return new Handles(handle, fallbackCtor, extClass, cancelPending, updatesField);
        }

        static void sendRecipePayload(ServerPlayer player, ItemStack output) {
            Handles h = HANDLES;
            if (h == null || player.hasDisconnected() || player.connection == null) {
                return;
            }
            try {
                ItemStack copy = output.copy();
                CustomPacketPayload payload;
                if (h.recipePayloadCtorHandle() != null) {
                    payload = (CustomPacketPayload) h.recipePayloadCtorHandle().invoke(copy);
                } else if (h.recipePayloadCtorFallback() != null) {
                    payload = (CustomPacketPayload) h.recipePayloadCtorFallback().newInstance(copy);
                } else {
                    return;
                }
                PacketDistributor.sendToPlayer(player, payload);
            } catch (Throwable t) {
                logRecipeFailure("fastbench:send",
                        "[oalgocraft] Failed sending FastWorkbench RecipePayload ({}): {}",
                        t.toString());
            }
        }

        static void cancelPending(@Nullable CraftingContainer craftSlots) {
            Handles h = HANDLES;
            if (h == null || craftSlots == null
                    || h.craftingInventoryExtClass() == null || !h.craftingInventoryExtClass().isInstance(craftSlots)) {
                return;
            }
            try {
                if (h.cancelPendingMethod() != null) {
                    h.cancelPendingMethod().invoke(null, craftSlots);
                } else if (h.pendingUpdatesMapField() != null
                        && h.pendingUpdatesMapField().get(null) instanceof java.util.Map<?, ?> pending) {
                    pending.remove(craftSlots);
                }
            } catch (Throwable ignored) {
                // Non-critical optimization.
            }
        }
    }

    /** Lazy reflective bridge for Simple Storage Network {@code ContainerNetwork}. */
    private static final class StorageNetworkBridge {
        private static final @Nullable Handles HANDLES = resolveHandles();

        private record Handles(
                Class<?> menuClass,
                Field matrixField,
                Field resultInventoryField,
                Field recipeCurrentField) {
        }

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("storagenetwork")) {
                return null;
            }
            try {
                Class<?> menuClass = loadClassMultiLoader(
                        "com.lothrazar.storagenetwork.gui.ContainerNetwork", "storagenetwork");
                if (menuClass == null) {
                    return null;
                }
                Field matrix = menuClass.getDeclaredField("matrix");
                matrix.setAccessible(true);
                Field resultInv = menuClass.getDeclaredField("resultInventory");
                resultInv.setAccessible(true);
                Field recipeCurrent = menuClass.getDeclaredField("recipeCurrent");
                recipeCurrent.setAccessible(true);
                return new Handles(menuClass, matrix, resultInv, recipeCurrent);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] StorageNetwork crafting bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void onMenuOpen(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return;
            }
            try {
                CraftingContainer matrix = (CraftingContainer) h.matrixField().get(menu);
                ResultContainer resultInv = (ResultContainer) h.resultInventoryField().get(menu);
                if (matrix != null && resultInv != null && !matrix.isEmpty()) {
                    CraftingRecipe current = onStorageNetworkSlotChanged(menu, level, player, matrix, resultInv);
                    h.recipeCurrentField().set(menu, current);
                }
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] StorageNetwork open sync failed: {}", e.getMessage());
            }
        }

        static boolean tryCycle(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, int delta) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                CraftingContainer matrix = (CraftingContainer) h.matrixField().get(menu);
                ResultContainer resultInv = (ResultContainer) h.resultInventoryField().get(menu);
                if (matrix == null || resultInv == null) {
                    return false;
                }
                int containerId = menu.containerId;
                UUID playerId = player.getUUID();
                String currentId = getSelectedRecipe(playerId, containerId);
                if (currentId == null && resultInv.getRecipeUsed() != null) {
                    currentId = recipeIdString(resultInv.getRecipeUsed());
                }
                SelectionResult<MatchedOutput> selection = findAndSelect(level, player, matrix.asCraftInput(), currentId);
                if (selection.options().size() <= 1) {
                    if (selection.selected() != null) {
                        setSelectedRecipe(playerId, containerId, selection.selected().recipeId());
                    } else {
                        SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
                    }
                    sendSnapshotIfChanged(player, buildPayload(containerId, selection));
                    return true;
                }

                int nextIndex = wrapIndex(selection.selectedIndex(), delta, selection.options().size());
                SelectionResult<MatchedOutput> updated =
                        new SelectionResult<>(selection.options(), nextIndex, selection.options().get(nextIndex).recipeId());
                MatchedOutput chosen = updated.selectedValue();
                if (chosen == null) {
                    return true;
                }

                ItemStack output = chosen.output().copy();
                setSelectedRecipe(playerId, containerId, chosen.recipeId());
                h.recipeCurrentField().set(menu, chosen.holder().value());
                if (!resultInv.setRecipeUsed(player, chosen.holder())) {
                    resultInv.setRecipeUsed(chosen.holder());
                }
                resultInv.setItem(0, output);

                int resultSlotIndex = findResultSlotIndex(menu, resultInv);
                menu.setRemoteSlot(resultSlotIndex, output);
                player.connection.send(new ClientboundContainerSetSlotPacket(
                        containerId, menu.incrementStateId(), resultSlotIndex, output));
                menu.broadcastChanges();

                CraftingConflictPayload payload = buildPayload(containerId, updated);
                LAST_SENT.put(new MenuKey(playerId, containerId), payload);
                PacketDistributor.sendToPlayer(player, payload);
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] StorageNetwork crafting cycle failed: {}", e.getMessage());
                return false;
            }
        }
    }

    /** Lazy reflective bridge for Tinkers' Construct {@code CraftingStationBlockEntity}. */
    private static final class TinkersBridge {
        private record Viewer(
                WeakReference<ServerPlayer> playerRef,
                WeakReference<AbstractContainerMenu> menuRef,
                WeakReference<Object> blockEntityRef) {
        }

        private record Handles(
                Class<?> menuClass,
                Method getTileMethod,
                Class<?> blockEntityClass,
                Field lastRecipeField,
                Field craftingInventoryField,
                Method updateRecipeMethod,
                Method syncRecipeMethod) {
        }

        private static final ConcurrentHashMap<MenuKey, Viewer> VIEWERS = new ConcurrentHashMap<>();
        private static final @Nullable Handles HANDLES = resolveHandles();

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("tconstruct")) {
                return null;
            }
            try {
                Class<?> menuClass = loadClassMultiLoader(
                        "slimeknights.tconstruct.tables.menu.CraftingStationContainerMenu", "tconstruct");
                Class<?> beClass = loadClassMultiLoader(
                        "slimeknights.tconstruct.tables.block.entity.table.CraftingStationBlockEntity", "tconstruct");
                if (menuClass == null || beClass == null) {
                    return null;
                }
                Method getTile = menuClass.getMethod("getTile");
                Field lastRecipe = beClass.getDeclaredField("lastRecipe");
                lastRecipe.setAccessible(true);
                Field craftingInventory = beClass.getDeclaredField("craftingInventory");
                craftingInventory.setAccessible(true);
                Method updateRecipe = beClass.getMethod("updateRecipe", RecipeHolder.class);
                Method syncRecipe = beClass.getMethod("syncRecipe", Player.class);
                return new Handles(menuClass, getTile, beClass, lastRecipe, craftingInventory, updateRecipe, syncRecipe);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] Tinkers Crafting Station bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void onMenuClose(UUID playerId, int containerId) {
            VIEWERS.remove(new MenuKey(playerId, containerId));
        }

        static void clearPlayer(UUID playerId) {
            VIEWERS.keySet().removeIf(k -> k.playerId().equals(playerId));
        }

        static void clearAll() {
            VIEWERS.clear();
        }

        static boolean onMenuOpen(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object be = h.getTileMethod().invoke(menu);
                if (be == null || !h.blockEntityClass().isInstance(be)) {
                    return false;
                }
                VIEWERS.put(new MenuKey(player.getUUID(), menu.containerId),
                        new Viewer(new WeakReference<>(player), new WeakReference<>(menu), new WeakReference<>(be)));
                onCalcResult(be, player);
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tinkers open sync failed: {}", e.getMessage());
                return false;
            }
        }

        static boolean reapplySelection(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object be = h.getTileMethod().invoke(menu);
                if (be == null || !h.blockEntityClass().isInstance(be)) {
                    return false;
                }
                h.updateRecipeMethod().invoke(be, new Object[] { null });
                onCalcResult(be, player);
                menu.broadcastChanges();
                return true;
            } catch (ReflectiveOperationException e) {
                return false;
            }
        }

        private static List<Viewer> collectLiveViewers(Object be) {
            List<Viewer> live = new ArrayList<>();
            VIEWERS.entrySet().removeIf(entry -> {
                Viewer v = entry.getValue();
                ServerPlayer vp = v.playerRef().get();
                AbstractContainerMenu vm = v.menuRef().get();
                Object vbe = v.blockEntityRef().get();
                if (vp == null || vm == null || vbe == null || vp.hasDisconnected() || vp.containerMenu != vm) {
                    return true;
                }
                if (vbe == be) {
                    live.add(v);
                }
                return false;
            });
            return live;
        }

        @SuppressWarnings("unchecked")
        static @Nullable ItemStack onCalcResult(Object be, @Nullable Player player) {
            Handles h = HANDLES;
            if (h == null || !(be instanceof BlockEntity blockEntity)
                    || !(blockEntity.getLevel() instanceof ServerLevel serverLevel)
                    || !h.blockEntityClass().isInstance(be)) {
                return null;
            }
            try {
                CraftingContainer craftMatrix = (CraftingContainer) h.craftingInventoryField().get(be);
                if (craftMatrix == null) {
                    return null;
                }
                CraftingInput input = craftMatrix.asCraftInput();
                List<Viewer> viewers = collectLiveViewers(be);
                if (input.isEmpty()) {
                    h.lastRecipeField().set(be, null);
                    for (Viewer v : viewers) {
                        ServerPlayer vp = v.playerRef().get();
                        AbstractContainerMenu vm = v.menuRef().get();
                        if (vp != null && vm != null) {
                            SELECTED_RECIPES.remove(new MenuKey(vp.getUUID(), vm.containerId));
                            sendSnapshotIfChanged(vp, CraftingConflictPayload.empty(vm.containerId));
                        }
                    }
                    return ItemStack.EMPTY;
                }

                ServerPlayer primary = null;
                AbstractContainerMenu primaryMenu = null;
                if (player instanceof ServerPlayer sp && h.menuClass().isInstance(sp.containerMenu)) {
                    Object tile = h.getTileMethod().invoke(sp.containerMenu);
                    if (tile == be) {
                        primary = sp;
                        primaryMenu = sp.containerMenu;
                    }
                }
                if (primary == null) {
                    for (Viewer v : viewers) {
                        ServerPlayer vp = v.playerRef().get();
                        AbstractContainerMenu vm = v.menuRef().get();
                        if (vp != null && vm != null) {
                            primary = vp;
                            primaryMenu = vm;
                            break;
                        }
                    }
                }
                if (primary == null || primaryMenu == null) {
                    return null;
                }

                RecipeHolder<CraftingRecipe> prevRecipe = (RecipeHolder<CraftingRecipe>) h.lastRecipeField().get(be);
                String preferredId = getSelectedRecipe(primary.getUUID(), primaryMenu.containerId);
                if (preferredId == null && prevRecipe != null) {
                    preferredId = recipeIdString(prevRecipe);
                }

                SelectionResult<MatchedOutput> selection = findAndSelect(serverLevel, primary, input, preferredId);
                MatchedOutput chosen = selection.selectedValue();
                RecipeHolder<CraftingRecipe> nextRecipe = chosen != null ? chosen.holder() : null;
                ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

                h.lastRecipeField().set(be, nextRecipe);
                boolean recipeChanged = nextRecipe != prevRecipe;

                boolean primarySynced = false;
                for (Viewer v : viewers) {
                    ServerPlayer vp = v.playerRef().get();
                    AbstractContainerMenu vm = v.menuRef().get();
                    if (vp == null || vm == null) {
                        continue;
                    }
                    if (vp == primary && vm == primaryMenu) {
                        primarySynced = true;
                    }
                    if (chosen != null) {
                        setSelectedRecipe(vp.getUUID(), vm.containerId, chosen.recipeId());
                    } else {
                        SELECTED_RECIPES.remove(new MenuKey(vp.getUUID(), vm.containerId));
                    }
                    if (recipeChanged && nextRecipe != null) {
                        h.syncRecipeMethod().invoke(be, vp);
                    }
                    sendSnapshotIfChanged(vp, buildPayload(vm.containerId, selection));
                }
                if (!primarySynced) {
                    if (chosen != null) {
                        setSelectedRecipe(primary.getUUID(), primaryMenu.containerId, chosen.recipeId());
                    } else {
                        SELECTED_RECIPES.remove(new MenuKey(primary.getUUID(), primaryMenu.containerId));
                    }
                    if (recipeChanged && nextRecipe != null) {
                        h.syncRecipeMethod().invoke(be, primary);
                    }
                    sendSnapshotIfChanged(primary, buildPayload(primaryMenu.containerId, selection));
                }
                return output;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tinkers calcResult conflict hook failed: {}", e.getMessage());
                return null;
            }
        }

        static void onSlotUpdated(Object be) {
            Handles h = HANDLES;
            if (h == null || !(be instanceof BlockEntity blockEntity)
                    || !(blockEntity.getLevel() instanceof ServerLevel)
                    || !(be instanceof Container container)
                    || !container.isEmpty()) {
                return;
            }
            try {
                h.lastRecipeField().set(be, null);
                for (Viewer v : collectLiveViewers(be)) {
                    ServerPlayer vp = v.playerRef().get();
                    AbstractContainerMenu vm = v.menuRef().get();
                    if (vp != null && vm != null) {
                        SELECTED_RECIPES.remove(new MenuKey(vp.getUUID(), vm.containerId));
                        sendSnapshotIfChanged(vp, CraftingConflictPayload.empty(vm.containerId));
                    }
                }
            } catch (ReflectiveOperationException ignored) {
                // Non-critical.
            }
        }

        @SuppressWarnings("unchecked")
        static boolean tryCycle(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, int delta) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object be = h.getTileMethod().invoke(menu);
                if (be == null || !h.blockEntityClass().isInstance(be)) {
                    return false;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.craftingInventoryField().get(be);
                if (craftMatrix == null) {
                    return false;
                }
                int containerId = menu.containerId;
                UUID playerId = player.getUUID();
                String currentId = getSelectedRecipe(playerId, containerId);
                if (currentId == null) {
                    RecipeHolder<CraftingRecipe> last = (RecipeHolder<CraftingRecipe>) h.lastRecipeField().get(be);
                    if (last != null) {
                        currentId = recipeIdString(last);
                    }
                }

                SelectionResult<MatchedOutput> selection =
                        findAndSelect(level, player, craftMatrix.asCraftInput(), currentId);
                if (selection.options().size() <= 1) {
                    if (selection.selected() != null) {
                        setSelectedRecipe(playerId, containerId, selection.selected().recipeId());
                    } else {
                        SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
                    }
                    sendSnapshotIfChanged(player, buildPayload(containerId, selection));
                    return true;
                }

                int nextIndex = wrapIndex(selection.selectedIndex(), delta, selection.options().size());
                SelectionResult<MatchedOutput> updated =
                        new SelectionResult<>(selection.options(), nextIndex, selection.options().get(nextIndex).recipeId());
                MatchedOutput chosen = updated.selectedValue();
                if (chosen == null) {
                    return true;
                }

                h.updateRecipeMethod().invoke(be, chosen.holder());
                List<Viewer> viewers = collectLiveViewers(be);
                boolean syncedSelf = false;
                for (Viewer v : viewers) {
                    ServerPlayer vp = v.playerRef().get();
                    AbstractContainerMenu vm = v.menuRef().get();
                    if (vp == null || vm == null) {
                        continue;
                    }
                    if (vp == player && vm == menu) {
                        syncedSelf = true;
                    }
                    setSelectedRecipe(vp.getUUID(), vm.containerId, chosen.recipeId());
                    h.syncRecipeMethod().invoke(be, vp);
                    vm.broadcastChanges();
                    CraftingConflictPayload payload = buildPayload(vm.containerId, updated);
                    LAST_SENT.put(new MenuKey(vp.getUUID(), vm.containerId), payload);
                    PacketDistributor.sendToPlayer(vp, payload);
                }
                if (!syncedSelf) {
                    setSelectedRecipe(playerId, containerId, chosen.recipeId());
                    h.syncRecipeMethod().invoke(be, player);
                    menu.broadcastChanges();
                    CraftingConflictPayload payload = buildPayload(containerId, updated);
                    LAST_SENT.put(new MenuKey(playerId, containerId), payload);
                    PacketDistributor.sendToPlayer(player, payload);
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tinkers crafting cycle failed: {}", e.getMessage());
                return false;
            }
        }
    }

    /** Lazy reflective bridge for Refined Storage {@code RecipeMatrix} & {@code AbstractCraftingGridContainerMenu}. */
    private static final class RefinedStorageBridge {
        private static final class Viewer {
            final WeakReference<ServerPlayer> playerRef;
            final WeakReference<AbstractContainerMenu> menuRef;
            final WeakReference<ResultContainer> resultRef;
            final WeakReference<CraftingContainer> matrixContainerRef;
            volatile @Nullable WeakReference<Object> recipeMatrixRef;

            Viewer(
                    ServerPlayer player,
                    AbstractContainerMenu menu,
                    ResultContainer result,
                    CraftingContainer matrixContainer,
                    @Nullable Object recipeMatrix) {
                this.playerRef = new WeakReference<>(player);
                this.menuRef = new WeakReference<>(menu);
                this.resultRef = new WeakReference<>(result);
                this.matrixContainerRef = new WeakReference<>(matrixContainer);
                this.recipeMatrixRef = recipeMatrix == null ? null : new WeakReference<>(recipeMatrix);
            }
        }

        private record Handles(
                Class<?> menuClass,
                Field craftingGridField,
                Method getCraftingMatrixMethod,
                Method getCraftingResultMethod,
                @Nullable Class<?> blockEntityClass,
                @Nullable Field blockEntityRecipeMatrixField,
                Class<?> recipeMatrixClass,
                Field rmMatrixField,
                Field rmResultField,
                Field rmRecipeTypeField,
                Field rmCurrentRecipeField,
                Method rmSetResultMethod,
                Method matrixIsMutedMethod) {
        }

        private static final ConcurrentHashMap<MenuKey, Viewer> VIEWERS = new ConcurrentHashMap<>();
        private static final @Nullable Handles HANDLES = resolveHandles();

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("refinedstorage")) {
                return null;
            }
            try {
                Class<?> menuClass = loadClassMultiLoader(
                        "com.refinedmods.refinedstorage.common.grid.AbstractCraftingGridContainerMenu", "refinedstorage");
                Class<?> craftingGridIface = loadClassMultiLoader(
                        "com.refinedmods.refinedstorage.common.grid.CraftingGrid", "refinedstorage");
                Class<?> recipeMatrixClass = loadClassMultiLoader(
                        "com.refinedmods.refinedstorage.common.support.RecipeMatrix", "refinedstorage");
                Class<?> matrixContainerClass = loadClassMultiLoader(
                        "com.refinedmods.refinedstorage.common.support.RecipeMatrixContainer", "refinedstorage");
                if (menuClass == null || craftingGridIface == null
                        || recipeMatrixClass == null || matrixContainerClass == null) {
                    return null;
                }
                Field craftingGridField = menuClass.getDeclaredField("craftingGrid");
                craftingGridField.setAccessible(true);
                Method getCraftingMatrix = craftingGridIface.getMethod("getCraftingMatrix");
                Method getCraftingResult = craftingGridIface.getMethod("getCraftingResult");

                Class<?> beClass = loadClassMultiLoader(
                        "com.refinedmods.refinedstorage.common.grid.CraftingGridBlockEntity", "refinedstorage");
                Field beMatrixField = null;
                if (beClass != null) {
                    try {
                        beMatrixField = beClass.getDeclaredField("craftingRecipe");
                        beMatrixField.setAccessible(true);
                    } catch (NoSuchFieldException ignored) {
                        beMatrixField = null;
                    }
                }

                Field rmMatrix = recipeMatrixClass.getDeclaredField("matrix");
                rmMatrix.setAccessible(true);
                Field rmResult = recipeMatrixClass.getDeclaredField("craftingResult");
                rmResult.setAccessible(true);
                Field rmType = recipeMatrixClass.getDeclaredField("recipeType");
                rmType.setAccessible(true);
                Field rmCurrent = recipeMatrixClass.getDeclaredField("currentRecipe");
                rmCurrent.setAccessible(true);
                Method rmSetResult = recipeMatrixClass.getDeclaredMethod("setResult", RecipeHolder.class, ItemStack.class);
                rmSetResult.setAccessible(true);
                Method isMuted = matrixContainerClass.getMethod("isMuted");
                return new Handles(
                        menuClass, craftingGridField, getCraftingMatrix, getCraftingResult,
                        beClass, beMatrixField,
                        recipeMatrixClass, rmMatrix, rmResult, rmType, rmCurrent, rmSetResult, isMuted);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] RefinedStorage crafting bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void onMenuClose(UUID playerId, int containerId) {
            VIEWERS.remove(new MenuKey(playerId, containerId));
        }

        static void clearPlayer(UUID playerId) {
            VIEWERS.keySet().removeIf(k -> k.playerId().equals(playerId));
        }

        static void clearAll() {
            VIEWERS.clear();
        }

        static boolean onMenuOpen(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object grid = h.craftingGridField().get(menu);
                if (grid == null) {
                    return false;
                }
                CraftingContainer matrix = (CraftingContainer) h.getCraftingMatrixMethod().invoke(grid);
                ResultContainer result = (ResultContainer) h.getCraftingResultMethod().invoke(grid);
                if (matrix == null || result == null) {
                    return false;
                }
                Object recipeMatrix = null;
                if (h.blockEntityClass() != null && h.blockEntityRecipeMatrixField() != null
                        && h.blockEntityClass().isInstance(grid)) {
                    recipeMatrix = h.blockEntityRecipeMatrixField().get(grid);
                }
                VIEWERS.put(
                        new MenuKey(player.getUUID(), menu.containerId),
                        new Viewer(player, menu, result, matrix, recipeMatrix));
                if (recipeMatrix != null && !matrix.isEmpty()) {
                    onUpdateResult(recipeMatrix, level);
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage open sync failed: {}", e.getMessage());
                return false;
            }
        }

        static boolean reapplySelection(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            Viewer viewer = VIEWERS.get(new MenuKey(player.getUUID(), menu.containerId));
            Object recipeMatrix = viewer != null && viewer.recipeMatrixRef != null ? viewer.recipeMatrixRef.get() : null;
            if (recipeMatrix != null) {
                onUpdateResult(recipeMatrix, level);
                menu.broadcastChanges();
                return true;
            }
            return false;
        }

        private static List<Viewer> collectLiveViewers(ResultContainer result, Object recipeMatrix) {
            List<Viewer> live = new ArrayList<>();
            VIEWERS.entrySet().removeIf(entry -> {
                Viewer v = entry.getValue();
                ServerPlayer vp = v.playerRef.get();
                AbstractContainerMenu vm = v.menuRef.get();
                ResultContainer vr = v.resultRef.get();
                if (vp == null || vm == null || vr == null || vp.hasDisconnected() || vp.containerMenu != vm) {
                    return true;
                }
                if (vr == result) {
                    if (v.recipeMatrixRef == null || v.recipeMatrixRef.get() != recipeMatrix) {
                        v.recipeMatrixRef = new WeakReference<>(recipeMatrix);
                    }
                    live.add(v);
                }
                return false;
            });
            return live;
        }

        @SuppressWarnings("unchecked")
        static boolean onUpdateResult(Object recipeMatrix, Level level) {
            Handles h = HANDLES;
            if (h == null || !(level instanceof ServerLevel serverLevel) || VIEWERS.isEmpty()
                    || !h.recipeMatrixClass().isInstance(recipeMatrix)) {
                return false;
            }
            try {
                if (h.rmRecipeTypeField().get(recipeMatrix) != RecipeType.CRAFTING) {
                    return false;
                }
                Object matrixObj = h.rmMatrixField().get(recipeMatrix);
                if (!(matrixObj instanceof CraftingContainer craftMatrix)
                        || (boolean) h.matrixIsMutedMethod().invoke(matrixObj)) {
                    return false;
                }
                ResultContainer result = (ResultContainer) h.rmResultField().get(recipeMatrix);
                if (result == null) {
                    return false;
                }
                List<Viewer> viewers = collectLiveViewers(result, recipeMatrix);
                if (viewers.isEmpty()) {
                    return false;
                }

                Viewer first = viewers.get(0);
                ServerPlayer primary = first.playerRef.get();
                AbstractContainerMenu primaryMenu = first.menuRef.get();
                if (primary == null || primaryMenu == null) {
                    return false;
                }

                RecipeHolder<CraftingRecipe> prevRecipe = (RecipeHolder<CraftingRecipe>) h.rmCurrentRecipeField().get(recipeMatrix);
                String preferredId = getSelectedRecipe(primary.getUUID(), primaryMenu.containerId);
                if (preferredId == null && prevRecipe != null) {
                    preferredId = recipeIdString(prevRecipe);
                }

                SelectionResult<MatchedOutput> selection =
                        findAndSelect(serverLevel, primary, craftMatrix.asCraftInput(), preferredId);
                MatchedOutput chosen = selection.selectedValue();
                RecipeHolder<CraftingRecipe> nextRecipe = chosen != null ? chosen.holder() : null;
                ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

                h.rmCurrentRecipeField().set(recipeMatrix, nextRecipe);
                h.rmSetResultMethod().invoke(recipeMatrix, nextRecipe, output);

                for (Viewer v : viewers) {
                    ServerPlayer vp = v.playerRef.get();
                    AbstractContainerMenu vm = v.menuRef.get();
                    if (vp == null || vm == null) {
                        continue;
                    }
                    if (chosen != null) {
                        setSelectedRecipe(vp.getUUID(), vm.containerId, chosen.recipeId());
                    } else {
                        SELECTED_RECIPES.remove(new MenuKey(vp.getUUID(), vm.containerId));
                    }
                    int resultSlotIndex = findResultSlotIndex(vm, result);
                    vm.setRemoteSlot(resultSlotIndex, output);
                    vp.connection.send(new ClientboundContainerSetSlotPacket(
                            vm.containerId, vm.incrementStateId(), resultSlotIndex, output));
                    sendSnapshotIfChanged(vp, buildPayload(vm.containerId, selection));
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage updateResult conflict hook failed: {}", e.getMessage());
                return false;
            }
        }

        @SuppressWarnings("unchecked")
        static boolean tryCycle(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, int delta) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Viewer selfViewer = VIEWERS.get(new MenuKey(player.getUUID(), menu.containerId));
                Object recipeMatrix = selfViewer != null && selfViewer.recipeMatrixRef != null
                        ? selfViewer.recipeMatrixRef.get()
                        : null;
                if (recipeMatrix == null) {
                    Object grid = h.craftingGridField().get(menu);
                    if (grid != null && h.blockEntityClass() != null
                            && h.blockEntityRecipeMatrixField() != null && h.blockEntityClass().isInstance(grid)) {
                        recipeMatrix = h.blockEntityRecipeMatrixField().get(grid);
                    }
                }
                if (recipeMatrix == null) {
                    return false;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.rmMatrixField().get(recipeMatrix);
                ResultContainer result = (ResultContainer) h.rmResultField().get(recipeMatrix);
                if (craftMatrix == null || result == null) {
                    return false;
                }

                int containerId = menu.containerId;
                UUID playerId = player.getUUID();
                String currentId = getSelectedRecipe(playerId, containerId);
                if (currentId == null) {
                    RecipeHolder<CraftingRecipe> cur = (RecipeHolder<CraftingRecipe>) h.rmCurrentRecipeField().get(recipeMatrix);
                    if (cur != null) {
                        currentId = recipeIdString(cur);
                    }
                }

                SelectionResult<MatchedOutput> selection =
                        findAndSelect(level, player, craftMatrix.asCraftInput(), currentId);
                if (selection.options().size() <= 1) {
                    if (selection.selected() != null) {
                        setSelectedRecipe(playerId, containerId, selection.selected().recipeId());
                    } else {
                        SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
                    }
                    sendSnapshotIfChanged(player, buildPayload(containerId, selection));
                    return true;
                }

                int nextIndex = wrapIndex(selection.selectedIndex(), delta, selection.options().size());
                SelectionResult<MatchedOutput> updated =
                        new SelectionResult<>(selection.options(), nextIndex, selection.options().get(nextIndex).recipeId());
                MatchedOutput chosen = updated.selectedValue();
                if (chosen == null) {
                    return true;
                }

                ItemStack output = chosen.output().copy();
                h.rmCurrentRecipeField().set(recipeMatrix, chosen.holder());
                h.rmSetResultMethod().invoke(recipeMatrix, chosen.holder(), output);

                List<Viewer> viewers = collectLiveViewers(result, recipeMatrix);
                boolean syncedSelf = false;
                for (Viewer v : viewers) {
                    ServerPlayer vp = v.playerRef.get();
                    AbstractContainerMenu vm = v.menuRef.get();
                    if (vp == null || vm == null) {
                        continue;
                    }
                    if (vp == player && vm == menu) {
                        syncedSelf = true;
                    }
                    setSelectedRecipe(vp.getUUID(), vm.containerId, chosen.recipeId());
                    int resultSlotIndex = findResultSlotIndex(vm, result);
                    vm.setRemoteSlot(resultSlotIndex, output);
                    vp.connection.send(new ClientboundContainerSetSlotPacket(
                            vm.containerId, vm.incrementStateId(), resultSlotIndex, output));
                    vm.broadcastChanges();
                    CraftingConflictPayload payload = buildPayload(vm.containerId, updated);
                    LAST_SENT.put(new MenuKey(vp.getUUID(), vm.containerId), payload);
                    PacketDistributor.sendToPlayer(vp, payload);
                }
                if (!syncedSelf) {
                    setSelectedRecipe(playerId, containerId, chosen.recipeId());
                    int resultSlotIndex = findResultSlotIndex(menu, result);
                    menu.setRemoteSlot(resultSlotIndex, output);
                    player.connection.send(new ClientboundContainerSetSlotPacket(
                            containerId, menu.incrementStateId(), resultSlotIndex, output));
                    menu.broadcastChanges();
                    CraftingConflictPayload payload = buildPayload(containerId, updated);
                    LAST_SENT.put(new MenuKey(playerId, containerId), payload);
                    PacketDistributor.sendToPlayer(player, payload);
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage crafting cycle failed: {}", e.getMessage());
                return false;
            }
        }
    }

    /** Lazy reflective bridge for Sophisticated Backpacks / Storage crafting upgrade menus. */
    private static final class SophisticatedBridge {
        private static final @Nullable Handles HANDLES = resolveHandles();

        private record Handles(
                Class<?> menuClass,
                Method getOpenContainer,
                Class<?> craftingUpgradeClass,
                Field matchedRecipesField,
                Field matchedResultsField,
                Field selectedIndexField,
                Method selectResultMethod) {
        }

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("sophisticatedcore")) {
                return null;
            }
            try {
                Class<?> menuClass = loadClassMultiLoader(
                        "net.p3pp3rf1y.sophisticatedcore.common.gui.StorageContainerMenuBase", "sophisticatedcore");
                Class<?> craftingClass = loadClassMultiLoader(
                        "net.p3pp3rf1y.sophisticatedcore.upgrades.crafting.CraftingUpgradeContainer", "sophisticatedcore");
                if (menuClass == null || craftingClass == null) {
                    return null;
                }
                Method getOpenContainer = menuClass.getMethod("getOpenContainer");
                Field matchedRecipes = craftingClass.getDeclaredField("matchedCraftingRecipes");
                matchedRecipes.setAccessible(true);
                Field matchedResults = craftingClass.getDeclaredField("matchedCraftingResults");
                matchedResults.setAccessible(true);
                Field selectedIndex = craftingClass.getDeclaredField("selectedCraftingResultIndex");
                selectedIndex.setAccessible(true);
                Method selectResult = craftingClass.getMethod("selectCraftingResult", int.class);
                return new Handles(
                        menuClass, getOpenContainer, craftingClass,
                        matchedRecipes, matchedResults, selectedIndex, selectResult);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] Sophisticated crafting upgrade bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        @SuppressWarnings("unchecked")
        static void tryCycle(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, int delta) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return;
            }
            try {
                Object openOpt = h.getOpenContainer().invoke(menu);
                if (!(openOpt instanceof Optional<?> opt) || opt.isEmpty()) {
                    return;
                }
                Object upgrade = opt.get();
                if (!h.craftingUpgradeClass().isInstance(upgrade)) {
                    return;
                }
                List<RecipeHolder<CraftingRecipe>> recipes =
                        (List<RecipeHolder<CraftingRecipe>>) h.matchedRecipesField().get(upgrade);
                List<ItemStack> results = (List<ItemStack>) h.matchedResultsField().get(upgrade);
                if (recipes == null || results == null || results.isEmpty() || recipes.size() != results.size()) {
                    return;
                }

                int count = results.size();
                int containerId = menu.containerId;
                if (count <= 1) {
                    sendSnapshotIfChanged(player, CraftingConflictPayload.empty(containerId));
                    return;
                }

                int currentIndex = h.selectedIndexField().getInt(upgrade);
                int nextIndex = wrapIndex(currentIndex, delta, count);
                h.selectResultMethod().invoke(upgrade, nextIndex);
                menu.broadcastChanges();

                RecipeHolder<CraftingRecipe> chosenRecipe = recipes.get(nextIndex);
                ItemStack chosenStack = results.get(nextIndex);
                String recipeId = recipeIdString(chosenRecipe);
                setSelectedRecipe(player.getUUID(), containerId, recipeId);

                int requiredAge = AgeLock.requiredAge(player, chosenStack);
                boolean locked = requiredAge > AgeLock.playerAge(player);
                CraftingConflictPayload payload =
                        buildPayload(containerId, nextIndex, count, recipeId, chosenStack, requiredAge, locked);
                LAST_SENT.put(new MenuKey(player.getUUID(), containerId), payload);
                PacketDistributor.sendToPlayer(player, payload);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Sophisticated crafting cycle failed: {}", e.getMessage());
            }
        }
    }
}
