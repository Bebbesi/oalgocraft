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
import java.lang.reflect.Proxy;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BiConsumer;
import java.util.function.BiFunction;
import java.util.function.BiPredicate;
import java.util.function.Function;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;
import net.minecraft.core.NonNullList;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.network.protocol.game.ClientboundContainerSetSlotPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Inventory;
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
import net.minecraft.world.item.crafting.Recipe;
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
    private static final ThreadLocal<ArrayDeque<UUID>> ACTING_PLAYER_STACK = ThreadLocal.withInitial(ArrayDeque::new);
    private static final long FAILURE_LOG_COOLDOWN_MS = 30_000L;
    private static final int MAX_FAILURE_LOG_KEYS = 256;

    record ViewerResolution<V, T>(V viewer, SelectionResult<T> selection) {
    }

    record SharedTableEvaluation<V, T>(
            List<ViewerResolution<V, T>> viewerResolutions,
            @Nullable ViewerResolution<V, T> actingResolution) {
    }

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

    // ------------------------------------------------------------------ acting-player & shared-table engine

    /**
     * Pushes the currently acting server player's immutable {@link UUID} onto a thread-local stack
     * and records acting-player attribution on any shared crafting table matching {@code menu}.
     * Only stores {@link UUID} values so no player/menu/level references can ever be retained.
     */
    public static boolean pushActingPlayer(@Nullable AbstractContainerMenu menu, @Nullable Player player) {
        if (!(player instanceof ServerPlayer serverPlayer)) {
            return false;
        }
        UUID playerId = serverPlayer.getUUID();
        if (playerId == null) {
            return false;
        }
        ACTING_PLAYER_STACK.get().push(playerId);
        if (menu != null) {
            TinkersBridge.recordActingPlayerForMenu(playerId, menu.containerId);
            RefinedStorageBridge.recordActingPlayerForMenu(playerId, menu.containerId);
            TomsStorageBridge.recordActingPlayerForMenu(playerId, menu.containerId);
        }
        return true;
    }

    public static void popActingPlayer() {
        ArrayDeque<UUID> stack = ACTING_PLAYER_STACK.get();
        if (!stack.isEmpty()) {
            stack.pop();
        }
        if (stack.isEmpty()) {
            ACTING_PLAYER_STACK.remove();
        }
    }

    static @Nullable UUID currentActingPlayerId() {
        ArrayDeque<UUID> stack = ACTING_PLAYER_STACK.get();
        UUID top = stack.peek();
        if (stack.isEmpty()) {
            ACTING_PLAYER_STACK.remove();
        }
        return top;
    }

    static void pushActingPlayerIdForTest(@Nullable UUID playerId) {
        if (playerId != null) {
            ACTING_PLAYER_STACK.get().push(playerId);
        }
    }

    static void clearActingPlayerStack() {
        ACTING_PLAYER_STACK.remove();
    }

    /**
     * Selects the acting viewer for a shared crafting table in strict priority order:
     * explicit player -> thread-local acting player -> table's last acting player ->
     * deterministic {@code (UUID, containerId)} order (never arbitrary {@link ConcurrentHashMap}
     * iteration order).
     */
    static <V> @Nullable V selectActingViewer(
            List<V> viewers,
            Function<V, UUID> playerIdFn,
            ToIntFunction<V> containerIdFn,
            @Nullable UUID explicitPlayerId,
            @Nullable UUID threadActingPlayerId,
            @Nullable UUID lastActingPlayerId) {
        if (viewers == null || viewers.isEmpty()) {
            return null;
        }
        V matched = findViewerByPlayer(viewers, playerIdFn, containerIdFn, explicitPlayerId);
        if (matched != null) {
            return matched;
        }
        matched = findViewerByPlayer(viewers, playerIdFn, containerIdFn, threadActingPlayerId);
        if (matched != null) {
            return matched;
        }
        matched = findViewerByPlayer(viewers, playerIdFn, containerIdFn, lastActingPlayerId);
        if (matched != null) {
            return matched;
        }
        V best = null;
        UUID bestId = null;
        int bestCid = Integer.MAX_VALUE;
        for (V viewer : viewers) {
            if (viewer == null) {
                continue;
            }
            UUID id = playerIdFn.apply(viewer);
            int cid = containerIdFn.applyAsInt(viewer);
            if (best == null || compareViewerOrder(id, cid, bestId, bestCid) < 0) {
                best = viewer;
                bestId = id;
                bestCid = cid;
            }
        }
        return best;
    }

    private static <V> @Nullable V findViewerByPlayer(
            List<V> viewers,
            Function<V, UUID> playerIdFn,
            ToIntFunction<V> containerIdFn,
            @Nullable UUID targetPlayerId) {
        if (targetPlayerId == null) {
            return null;
        }
        V best = null;
        int bestCid = Integer.MAX_VALUE;
        for (V viewer : viewers) {
            if (viewer == null) {
                continue;
            }
            if (targetPlayerId.equals(playerIdFn.apply(viewer))) {
                int cid = containerIdFn.applyAsInt(viewer);
                if (best == null || cid < bestCid) {
                    best = viewer;
                    bestCid = cid;
                }
            }
        }
        return best;
    }

    private static int compareViewerOrder(@Nullable UUID idA, int cidA, @Nullable UUID idB, int cidB) {
        if (idA == null && idB != null) {
            return 1;
        }
        if (idA != null && idB == null) {
            return -1;
        }
        if (idA != null) {
            int cmp = Long.compareUnsigned(idA.getMostSignificantBits(), idB.getMostSignificantBits());
            if (cmp != 0) {
                return cmp;
            }
            cmp = Long.compareUnsigned(idA.getLeastSignificantBits(), idB.getLeastSignificantBits());
            if (cmp != 0) {
                return cmp;
            }
        }
        return Integer.compare(cidA, cidB);
    }

    /**
     * Evaluates every viewer on a shared crafting table independently against their own sticky
     * {@code SELECTED_RECIPES} entry so two players viewing the same block never overwrite each
     * other's recipe choice.
     */
    static <V, T> SharedTableEvaluation<V, T> evaluateSharedTableViewers(
            List<V> viewers,
            Function<V, UUID> playerIdFn,
            ToIntFunction<V> containerIdFn,
            BiFunction<V, @Nullable String, SelectionResult<T>> selectorFn,
            @Nullable UUID explicitPlayerId,
            @Nullable UUID threadActingPlayerId,
            @Nullable UUID lastActingPlayerId,
            @Nullable String soloFallbackRecipeId) {
        if (viewers == null || viewers.isEmpty()) {
            return new SharedTableEvaluation<>(List.of(), null);
        }
        V actingViewer = selectActingViewer(
                viewers, playerIdFn, containerIdFn, explicitPlayerId, threadActingPlayerId, lastActingPlayerId);
        List<ViewerResolution<V, T>> resolutions = new ArrayList<>(viewers.size());
        ViewerResolution<V, T> actingResolution = null;
        boolean singleViewer = viewers.size() == 1;
        for (V viewer : viewers) {
            if (viewer == null) {
                continue;
            }
            UUID playerId = playerIdFn.apply(viewer);
            int containerId = containerIdFn.applyAsInt(viewer);
            String preferredId = getSelectedRecipe(playerId, containerId);
            if (preferredId == null && singleViewer && soloFallbackRecipeId != null) {
                preferredId = soloFallbackRecipeId;
            }
            SelectionResult<T> selection = selectorFn.apply(viewer, preferredId);
            String selectedId = selection.selectedRecipeId();
            if (selectedId != null) {
                setSelectedRecipe(playerId, containerId, selectedId);
            } else {
                SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
            }
            ViewerResolution<V, T> res = new ViewerResolution<>(viewer, selection);
            resolutions.add(res);
            if (viewer == actingViewer) {
                actingResolution = res;
            }
        }
        return new SharedTableEvaluation<>(List.copyOf(resolutions), actingResolution);
    }

    /**
     * Cycles the sticky selection for a single viewer on a shared table without modifying any other
     * viewer's {@code SELECTED_RECIPES} entry.
     */
    static <T> SelectionResult<T> cycleSingleViewerSelection(
            UUID playerId,
            int containerId,
            @Nullable String fallbackCurrentId,
            int delta,
            Function<@Nullable String, SelectionResult<T>> selectorFn) {
        String currentId = getSelectedRecipe(playerId, containerId);
        if (currentId == null) {
            currentId = fallbackCurrentId;
        }
        SelectionResult<T> selection = selectorFn.apply(currentId);
        if (selection.options().size() <= 1) {
            if (selection.selected() != null) {
                setSelectedRecipe(playerId, containerId, selection.selected().recipeId());
            } else {
                SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
            }
            return selection;
        }
        int nextIndex = wrapIndex(selection.selectedIndex(), delta, selection.options().size());
        String nextId = selection.options().get(nextIndex).recipeId();
        SelectionResult<T> updated = new SelectionResult<>(selection.options(), nextIndex, nextId);
        setSelectedRecipe(playerId, containerId, nextId);
        return updated;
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
        TomsStorageBridge.clearPlayer(playerId);
    }

    static void clearAll() {
        SELECTED_RECIPES.clear();
        LAST_SENT.clear();
        GENERIC_BINDINGS.clear();
        FAILURE_LOG_TIMESTAMPS.clear();
        clearActingPlayerStack();
        TinkersBridge.clearAll();
        RefinedStorageBridge.clearAll();
        TomsStorageBridge.clearAll();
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
        if (TomsStorageBridge.onMenuOpen(level, serverPlayer, menu)) {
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
        TomsStorageBridge.onMenuClose(playerId, containerId);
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
     * Registers {@link #resolveFastBenchExplicitRecipe} with FastWorkbench's
     * {@code FastBenchUtil.setExplicitRecipeResolver} hook so shift-craft and deferred grid sync
     * always honor OalgoCraft's sticky per-player selection ahead of Polymorph fallback.
     */
    public static boolean registerFastBenchExplicitResolver() {
        return FastBenchBridge.registerExplicitResolver();
    }

    /**
     * Callback registered with {@code FastBenchUtil.setExplicitRecipeResolver} so FastWorkbench
     * resolves the player's sticky selection from {@link CraftingConflictManager} before consulting
     * Polymorph's {@code IPlayerRecipeData} fallback.
     */
    public static @Nullable RecipeHolder<CraftingRecipe> resolveFastBenchExplicitRecipe(
            @Nullable ServerLevel level,
            @Nullable ServerPlayer player,
            @Nullable CraftingContainer inv,
            @Nullable CraftingInput input,
            @Nullable RecipeHolder<CraftingRecipe> currentRecipe) {
        if (level == null || player == null || inv == null || input == null || input.isEmpty()) {
            return null;
        }
        AbstractContainerMenu menu = (inv instanceof TransientCraftingContainerAccessor accessor)
                ? accessor.oalgocraft$getMenu()
                : null;
        if (menu == null || player.containerMenu != menu) {
            return null;
        }
        UUID playerId = player.getUUID();
        int containerId = menu.containerId;
        String selectedId = getSelectedRecipe(playerId, containerId);
        if (selectedId != null
                && currentRecipe != null
                && selectedId.equals(recipeIdString(currentRecipe))
                && safeMatches(currentRecipe, input, level)) {
            return currentRecipe;
        }
        SelectionResult<MatchedOutput> selection = findAndSelect(level, player, input, selectedId);
        MatchedOutput chosen = selection.selectedValue();
        if (chosen != null) {
            setSelectedRecipe(playerId, containerId, chosen.recipeId());
            return chosen.holder();
        }
        return null;
    }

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
        PolymorphBridge.syncSelectedRecipe(serverPlayer, recipeHint);
    }

    /**
     * Honors Polymorph's {@code CPacketPlayerRecipeSelection} (sent by JEI {@code +} transfer via
     * {@code PolymorphJeiPlugin} or Polymorph widgets) by recording the chosen recipe ID as sticky
     * selection and refreshing the player's open crafting menu immediately.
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
        if (menu instanceof AbstractCraftingMenu craftMenu) {
            AbstractCraftingMenuAccessor accessor = (AbstractCraftingMenuAccessor) craftMenu;
            CraftingContainer craftSlots = accessor.oalgocraft$getCraftSlots();
            ResultContainer resultSlots = accessor.oalgocraft$getResultSlots();
            if (craftSlots != null && resultSlots != null) {
                FastBenchBridge.cancelPending(craftSlots);
                FastBenchBridge.setExplicitRecipeHint(craftSlots, null);
                onVanillaSlotChanged(craftMenu, level, player, craftSlots, resultSlots, null);
            }
            return;
        }
        GenericMenuBinding generic = getGenericBinding(player.getUUID(), menu.containerId, menu);
        if (generic != null) {
            onVanillaSlotChanged(menu, level, player, generic.craftSlots(), generic.resultSlots(), null);
            return;
        }
        if (StorageNetworkBridge.reapplySelection(level, player, menu)) {
            return;
        }
        if (TomsStorageBridge.reapplySelection(level, player, menu)) {
            return;
        }
        if (TinkersBridge.reapplySelection(level, player, menu)) {
            return;
        }
        if (RefinedStorageBridge.reapplySelection(level, player, menu)) {
            return;
        }
        SophisticatedBridge.reapplySelection(level, player, menu, recipeId);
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

        FastBenchBridge.registerExplicitResolver();

        UUID playerId = serverPlayer.getUUID();
        int containerId = menu.containerId;
        CraftingInput input = inv.asCraftInput();
        @SuppressWarnings("unchecked")
        RecipeHolder<CraftingRecipe> oldRecipe = (RecipeHolder<CraftingRecipe>) result.getRecipeUsed();
        RecipeHolder<?> explicitHint = FastBenchBridge.getExplicitRecipeHint(inv);
        String preferredId = explicitHint != null
                ? recipeIdString(explicitHint)
                : getSelectedRecipe(playerId, containerId);

        SelectionResult<MatchedOutput> selection = findAndSelect(level, serverPlayer, input, preferredId);
        MatchedOutput chosen = selection.selectedValue();
        RecipeHolder<CraftingRecipe> recipe = chosen != null ? chosen.holder() : null;
        ItemStack itemstack = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

        if (chosen != null) {
            setSelectedRecipe(playerId, containerId, chosen.recipeId());
            if (explicitHint != null && !chosen.recipeId().equals(recipeIdString(explicitHint))) {
                FastBenchBridge.setExplicitRecipeHint(inv, chosen.holder());
            }
        } else {
            SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
            FastBenchBridge.setExplicitRecipeHint(inv, null);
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
        FastBenchBridge.registerExplicitResolver();
        FastBenchBridge.cancelPending(craftMatrix);

        String selectedId = getSelectedRecipe(player.getUUID(), menu.containerId);
        if (selectedId == null) {
            return;
        }

        CraftingInput input = craftMatrix.asCraftInput();
        @SuppressWarnings("unchecked")
        RecipeHolder<CraftingRecipe> current = (RecipeHolder<CraftingRecipe>) craftResult.getRecipeUsed();
        if (current != null
                && !craftResult.getItem(0).isEmpty()
                && selectedId.equals(recipeIdString(current))
                && safeMatches(current, input, level)) {
            FastBenchBridge.setExplicitRecipeHint(craftMatrix, current);
            PolymorphBridge.syncSelectedRecipe(player, current);
            return;
        }

        SelectionResult<MatchedOutput> selection = findAndSelect(level, player, input, selectedId);
        MatchedOutput chosen = selection.selectedValue();
        if (chosen != null && chosen.recipeId().equals(selectedId)) {
            craftResult.setRecipeUsed(player, chosen.holder());
            craftResult.setItem(0, chosen.output().copy());
            FastBenchBridge.setExplicitRecipeHint(craftMatrix, chosen.holder());
            PolymorphBridge.syncSelectedRecipe(player, chosen.holder());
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

    /** Activates the crafting player's selected recipe on Tinkers' Crafting Station before take/shift-craft. */
    public static void onTinkersPrepareRecipeForPlayer(Object blockEntity, @Nullable Player player) {
        TinkersBridge.prepareRecipeForPlayer(blockEntity, player);
    }

    /** Clears Tinkers' Construct conflict state when the station grid becomes empty. */
    public static void onTinkersSlotUpdated(Object blockEntity) {
        TinkersBridge.onSlotUpdated(blockEntity);
    }

    /** Registers every Refined Storage {@code RecipeMatrix} (wired & wireless) at construction time. */
    public static void onRefinedStorageRecipeMatrixCreated(Object recipeMatrix) {
        RefinedStorageBridge.onRecipeMatrixCreated(recipeMatrix);
    }

    /** Handles Refined Storage {@code RecipeMatrix.updateResult(Level)} when crafting viewers are open. */
    public static boolean onRefinedStorageUpdateResult(Object recipeMatrix, Level level) {
        return RefinedStorageBridge.onUpdateResult(recipeMatrix, level);
    }

    /** Returns the per-viewer output stack for Refined Storage {@code CraftingGridResultSlot.getItem()}. */
    public static @Nullable ItemStack resolveRefinedStorageSlotItem(Slot resultSlot, @Nullable Player player) {
        return RefinedStorageBridge.resolveSlotItem(resultSlot, player);
    }

    /** Activates the crafting player's selected recipe before Refined Storage take / shift-craft. */
    public static void onRefinedStorageBeforeCraft(Slot resultSlot, @Nullable Player player) {
        RefinedStorageBridge.onBeforeCraft(resultSlot, player);
    }

    /** Handles Tom's Simple Storage {@code CraftingTerminalBlockEntity.onCraftingMatrixChanged()}. */
    public static boolean onTomsCraftingMatrixChanged(Object blockEntity) {
        return TomsStorageBridge.onCraftingMatrixChanged(blockEntity);
    }

    /** Activates the crafting player's selected recipe before Tom's Simple Storage {@code craft(Player)}. */
    public static void onTomsBeforeCraft(Object blockEntity, @Nullable Player player) {
        TomsStorageBridge.onBeforeCraft(blockEntity, player);
    }

    /** Records the acting player when Tom's {@code polymorphUpdate(Player)} is triggered. */
    public static void onTomsPolymorphUpdate(Object blockEntity, @Nullable Player player) {
        TomsStorageBridge.onPolymorphUpdate(blockEntity, player);
    }

    /** Records an explicit Recipe Book placement hint on Tom's {@code CraftingTerminalMenu}. */
    public static void onTomsHandlePlacement(
            @Nullable AbstractContainerMenu menu,
            @Nullable RecipeHolder<?> recipe,
            @Nullable Inventory playerInventory) {
        TomsStorageBridge.onHandlePlacement(menu, recipe, playerInventory);
    }

    /** Activates the crafting player's selected recipe before Tom's shift-click craft. */
    public static void onTomsBeforeShiftCraft(@Nullable AbstractContainerMenu menu, @Nullable Player player) {
        TomsStorageBridge.onBeforeShiftCraft(menu, player);
    }

    /** Returns the per-viewer output stack for Tom's {@code CraftingTerminalMenu$Result.getItem()}. */
    public static @Nullable ItemStack resolveTomsResultSlotItem(Slot resultSlot, @Nullable Player player) {
        return TomsStorageBridge.resolveSlotItem(resultSlot, player);
    }

    /** Activates the owning player's selected recipe on Tom's shared result container before {@code ResultSlot.remove}. */
    public static void onTomsBeforeResultRemove(@Nullable Slot resultSlot, @Nullable Player player) {
        TomsStorageBridge.onBeforeResultRemove(resultSlot, player);
    }

    /**
     * Returns a defensive copy of a cached per-viewer slot output stack so callers that mutate
     * {@code Slot.getItem()} in-place (such as {@code moveItemStackTo} during shift-craft) can
     * never corrupt the stored viewer snapshot.
     */
    static @Nullable ItemStack copyResolvedSlotOutput(@Nullable ItemStack resolved) {
        if (resolved == null) {
            return null;
        }
        return resolved.isEmpty() ? ItemStack.EMPTY : resolved.copy();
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
        if (TomsStorageBridge.tryCycle(level, player, menu, delta)) {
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
            FastBenchBridge.setExplicitRecipeHint(craftSlots, chosen.holder());
        }

        int resultSlotIndex = findResultSlotIndex(menu, resultSlots);
        ItemStack output = chosen.output().copy();
        setSelectedRecipe(playerId, containerId, chosen.recipeId());
        PolymorphBridge.syncSelectedRecipe(player, chosen.holder());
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
    static final class FastBenchBridge {
        private static final @Nullable Handles HANDLES = resolveHandles();
        private static final AtomicBoolean RESOLVER_REGISTERED = new AtomicBoolean(false);

        private record Handles(
                @Nullable MethodHandle recipePayloadCtorHandle,
                @Nullable Constructor<?> recipePayloadCtorFallback,
                @Nullable Class<?> craftingInventoryExtClass,
                @Nullable Method cancelPendingMethod,
                @Nullable Field pendingUpdatesMapField,
                @Nullable Method getExplicitHintMethod,
                @Nullable Method setExplicitHintMethod,
                @Nullable Method consumeExplicitHintMethod,
                @Nullable Class<?> fastBenchUtilClass,
                @Nullable Class<?> explicitResolverIface) {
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
            Class<?> utilClass = loadClassMultiLoader("dev.shadowsoffire.fastbench.util.FastBenchUtil", "fastbench");
            Class<?> resolverIface = loadClassMultiLoader(
                    "dev.shadowsoffire.fastbench.util.FastBenchUtil$ExplicitRecipeResolver", "fastbench");
            Method cancelPending = null;
            Field updatesField = null;
            Method getExplicitHint = null;
            Method setExplicitHint = null;
            Method consumeExplicitHint = null;
            if (extClass != null) {
                try {
                    getExplicitHint = extClass.getMethod("getExplicitRecipeHint");
                } catch (ReflectiveOperationException ignored) {
                    getExplicitHint = null;
                }
                try {
                    setExplicitHint = extClass.getMethod("setExplicitRecipeHint", RecipeHolder.class);
                } catch (ReflectiveOperationException ignored) {
                    setExplicitHint = null;
                }
                try {
                    consumeExplicitHint = extClass.getDeclaredMethod("consumeExplicitRecipeHint");
                    consumeExplicitHint.setAccessible(true);
                } catch (ReflectiveOperationException ignored) {
                    consumeExplicitHint = null;
                }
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
            return new Handles(
                    handle, fallbackCtor, extClass, cancelPending, updatesField,
                    getExplicitHint, setExplicitHint, consumeExplicitHint,
                    utilClass, resolverIface);
        }

        static boolean registerExplicitResolver() {
            Handles h = HANDLES;
            if (h == null || h.fastBenchUtilClass() == null || h.explicitResolverIface() == null) {
                return false;
            }
            if (RESOLVER_REGISTERED.get()) {
                return true;
            }
            if (registerExplicitResolverReflective(h.fastBenchUtilClass(), h.explicitResolverIface())) {
                RESOLVER_REGISTERED.set(true);
                return true;
            }
            return false;
        }

        static boolean registerExplicitResolverReflective(
                @Nullable Class<?> utilClass,
                @Nullable Class<?> resolverIface) {
            if (utilClass == null || resolverIface == null || !resolverIface.isInterface()) {
                return false;
            }
            try {
                Method setter = utilClass.getMethod("setExplicitRecipeResolver", resolverIface);
                Object proxy = Proxy.newProxyInstance(
                        resolverIface.getClassLoader(),
                        new Class<?>[] { resolverIface },
                        (p, method, args) -> {
                            if (method.getDeclaringClass() == Object.class) {
                                return switch (method.getName()) {
                                    case "equals" -> p == (args != null && args.length > 0 ? args[0] : null);
                                    case "hashCode" -> System.identityHashCode(p);
                                    case "toString" -> "OalgoCraftFastBenchExplicitRecipeResolver";
                                    default -> null;
                                };
                            }
                            if ("resolve".equals(method.getName()) && args != null && args.length == 5
                                    && args[0] instanceof ServerLevel level
                                    && args[1] instanceof ServerPlayer player
                                    && args[2] instanceof CraftingContainer inv
                                    && args[3] instanceof CraftingInput input) {
                                @SuppressWarnings("unchecked")
                                RecipeHolder<CraftingRecipe> current = args[4] instanceof RecipeHolder<?> rh
                                        ? (RecipeHolder<CraftingRecipe>) rh
                                        : null;
                                return resolveFastBenchExplicitRecipe(level, player, inv, input, current);
                            }
                            return null;
                        });
                setter.invoke(null, proxy);
                return true;
            } catch (Throwable t) {
                logRecipeFailure("fastbench:resolver",
                        "[oalgocraft] Failed registering FastWorkbench explicit recipe resolver ({}): {}",
                        t.toString());
                return false;
            }
        }

        static @Nullable RecipeHolder<?> getExplicitRecipeHint(@Nullable CraftingContainer craftSlots) {
            Handles h = HANDLES;
            if (h == null || craftSlots == null
                    || h.craftingInventoryExtClass() == null || !h.craftingInventoryExtClass().isInstance(craftSlots)) {
                return null;
            }
            Method reader = h.getExplicitHintMethod() != null ? h.getExplicitHintMethod() : h.consumeExplicitHintMethod();
            if (reader == null) {
                return null;
            }
            try {
                Object hint = reader.invoke(craftSlots);
                return hint instanceof RecipeHolder<?> holder ? holder : null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        static void setExplicitRecipeHint(@Nullable CraftingContainer craftSlots, @Nullable RecipeHolder<?> hint) {
            Handles h = HANDLES;
            if (h == null || craftSlots == null || h.setExplicitHintMethod() == null
                    || h.craftingInventoryExtClass() == null || !h.craftingInventoryExtClass().isInstance(craftSlots)) {
                return;
            }
            try {
                h.setExplicitHintMethod().invoke(craftSlots, hint);
            } catch (Throwable ignored) {
                // Fail-safe no-op if FastWorkbench signature differs.
            }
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

    /**
     * Lazy reflective bridge to keep Polymorph's {@code IPlayerRecipeData.selectedRecipe} aligned
     * with OalgoCraft's cycler and Vanilla Recipe Book hints (pure setter, no packet/slot re-entry).
     */
    static final class PolymorphBridge {
        private static final @Nullable Handles HANDLES = resolveHandles();

        private record Handles(
                Method getInstanceMethod,
                Method getPlayerRecipeDataMethod,
                Method setSelectedRecipeMethod) {
        }

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("polymorph")) {
                return null;
            }
            try {
                Class<?> apiClass = loadClassMultiLoader(
                        "com.illusivesoulworks.polymorph.api.PolymorphApi", "polymorph");
                Class<?> recipeDataClass = loadClassMultiLoader(
                        "com.illusivesoulworks.polymorph.api.common.capability.IRecipeData", "polymorph");
                if (apiClass == null || recipeDataClass == null) {
                    return null;
                }
                Method getInstance = apiClass.getMethod("getInstance");
                Method getPlayerRecipeData = apiClass.getMethod("getPlayerRecipeData", Player.class);
                Method setSelectedRecipe = recipeDataClass.getMethod("setSelectedRecipe", RecipeHolder.class);
                return new Handles(getInstance, getPlayerRecipeData, setSelectedRecipe);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Polymorph selection sync bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void syncSelectedRecipe(@Nullable Player player, @Nullable RecipeHolder<?> recipe) {
            Handles h = HANDLES;
            if (h == null || player == null) {
                return;
            }
            try {
                Object api = h.getInstanceMethod().invoke(null);
                if (api == null) {
                    return;
                }
                Object data = h.getPlayerRecipeDataMethod().invoke(api, player);
                syncSelectedRecipeOnData(data, h.setSelectedRecipeMethod(), recipe);
            } catch (Throwable ignored) {
                // Polymorph unavailable or signature mismatch; fail-safe no-op.
            }
        }

        static boolean syncSelectedRecipeOnData(
                @Nullable Object recipeData,
                @Nullable Method setSelectedRecipeMethod,
                @Nullable RecipeHolder<?> recipe) {
            if (recipeData == null || setSelectedRecipeMethod == null) {
                return false;
            }
            try {
                setSelectedRecipeMethod.invoke(recipeData, recipe);
                return true;
            } catch (Throwable ignored) {
                return false;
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

        static boolean reapplySelection(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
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
                CraftingRecipe current = onStorageNetworkSlotChanged(menu, level, player, matrix, resultInv);
                h.recipeCurrentField().set(menu, current);
                menu.broadcastChanges();
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] StorageNetwork reapply failed: {}", e.getMessage());
                return false;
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
        private static final class Viewer {
            final UUID playerId;
            final int containerId;
            final WeakReference<ServerPlayer> playerRef;
            final WeakReference<AbstractContainerMenu> menuRef;
            final WeakReference<Object> blockEntityRef;
            volatile @Nullable RecipeHolder<CraftingRecipe> lastSyncedRecipe;

            Viewer(ServerPlayer player, AbstractContainerMenu menu, Object blockEntity) {
                this.playerId = player.getUUID();
                this.containerId = menu.containerId;
                this.playerRef = new WeakReference<>(player);
                this.menuRef = new WeakReference<>(menu);
                this.blockEntityRef = new WeakReference<>(blockEntity);
            }
        }

        private record Handles(
                Class<?> menuClass,
                Method getTileMethod,
                @Nullable Field menuResultSlotField,
                @Nullable Field slotLastNormalResultField,
                @Nullable Field slotLastPlayerResultField,
                Class<?> blockEntityClass,
                Field lastRecipeField,
                Field craftingInventoryField,
                Method updateRecipeMethod,
                Method syncRecipeMethod) {
        }

        private static final ConcurrentHashMap<MenuKey, Viewer> VIEWERS = new ConcurrentHashMap<>();
        private static final Map<Object, UUID> LAST_ACTING_PLAYER =
                Collections.synchronizedMap(new WeakHashMap<>());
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
                Field menuResultSlot = null;
                Field lastNormalResult = null;
                Field lastPlayerResult = null;
                try {
                    menuResultSlot = menuClass.getDeclaredField("resultSlot");
                    menuResultSlot.setAccessible(true);
                    Class<?> slotClass = loadClassMultiLoader(
                            "slimeknights.tconstruct.tables.menu.slot.PlayerSensitiveLazyResultSlot", "tconstruct");
                    if (slotClass != null) {
                        lastNormalResult = slotClass.getDeclaredField("lastNormalResult");
                        lastNormalResult.setAccessible(true);
                        lastPlayerResult = slotClass.getDeclaredField("lastPlayerResult");
                        lastPlayerResult.setAccessible(true);
                    }
                } catch (ReflectiveOperationException ignored) {
                    menuResultSlot = null;
                    lastNormalResult = null;
                    lastPlayerResult = null;
                }
                Field lastRecipe = beClass.getDeclaredField("lastRecipe");
                lastRecipe.setAccessible(true);
                Field craftingInventory = beClass.getDeclaredField("craftingInventory");
                craftingInventory.setAccessible(true);
                Method updateRecipe = beClass.getMethod("updateRecipe", RecipeHolder.class);
                Method syncRecipe = beClass.getMethod("syncRecipe", Player.class);
                return new Handles(
                        menuClass, getTile, menuResultSlot, lastNormalResult, lastPlayerResult,
                        beClass, lastRecipe, craftingInventory, updateRecipe, syncRecipe);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] Tinkers Crafting Station bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void recordActingPlayerForMenu(UUID playerId, int containerId) {
            Viewer viewer = VIEWERS.get(new MenuKey(playerId, containerId));
            Object be = viewer != null ? viewer.blockEntityRef.get() : null;
            if (be != null) {
                LAST_ACTING_PLAYER.put(be, playerId);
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
            LAST_ACTING_PLAYER.clear();
        }

        private static void invalidatePlayerResultSlot(Handles h, AbstractContainerMenu menu) {
            if (h.menuResultSlotField() == null
                    || h.slotLastNormalResultField() == null
                    || h.slotLastPlayerResultField() == null) {
                return;
            }
            try {
                Object slot = h.menuResultSlotField().get(menu);
                if (slot != null) {
                    h.slotLastNormalResultField().set(slot, null);
                    h.slotLastPlayerResultField().set(slot, null);
                }
            } catch (ReflectiveOperationException ignored) {
                // Non-critical fallback.
            }
        }

        private static void syncRecipeForSinglePlayer(
                Handles h,
                Object be,
                ServerPlayer player,
                @Nullable RecipeHolder<CraftingRecipe> recipe,
                boolean keepOnBlockEntity) throws ReflectiveOperationException {
            Object previous = h.lastRecipeField().get(be);
            h.lastRecipeField().set(be, recipe);
            try {
                if (recipe != null) {
                    h.syncRecipeMethod().invoke(be, player);
                }
            } finally {
                if (!keepOnBlockEntity) {
                    h.lastRecipeField().set(be, previous);
                }
            }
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
                VIEWERS.put(new MenuKey(player.getUUID(), menu.containerId), new Viewer(player, menu, be));
                LAST_ACTING_PLAYER.putIfAbsent(be, player.getUUID());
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
                LAST_ACTING_PLAYER.put(be, player.getUUID());
                invalidatePlayerResultSlot(h, menu);
                ItemStack output = onCalcResult(be, player);
                if (output != null && h.menuResultSlotField() != null
                        && h.menuResultSlotField().get(menu) instanceof Slot resultSlot) {
                    menu.setRemoteSlot(resultSlot.index, output);
                    player.connection.send(new ClientboundContainerSetSlotPacket(
                            menu.containerId, menu.incrementStateId(), resultSlot.index, output));
                }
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
                ServerPlayer vp = v.playerRef.get();
                AbstractContainerMenu vm = v.menuRef.get();
                Object vbe = v.blockEntityRef.get();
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
                        ServerPlayer vp = v.playerRef.get();
                        AbstractContainerMenu vm = v.menuRef.get();
                        v.lastSyncedRecipe = null;
                        if (vp != null && vm != null) {
                            SELECTED_RECIPES.remove(new MenuKey(vp.getUUID(), vm.containerId));
                            sendSnapshotIfChanged(vp, CraftingConflictPayload.empty(vm.containerId));
                        }
                    }
                    return ItemStack.EMPTY;
                }

                // Explicit player evaluation (from PlayerSensitiveLazyResultSlot.getItem / onMenuOpen / reapply):
                // resolve ONLY this player's sticky selection without clobbering any other viewer on the station.
                if (player instanceof ServerPlayer sp && h.menuClass().isInstance(sp.containerMenu)) {
                    Object tile = h.getTileMethod().invoke(sp.containerMenu);
                    if (tile == be) {
                        AbstractContainerMenu spMenu = sp.containerMenu;
                        MenuKey spKey = new MenuKey(sp.getUUID(), spMenu.containerId);
                        Viewer selfViewer = VIEWERS.get(spKey);
                        if (selfViewer == null) {
                            selfViewer = new Viewer(sp, spMenu, be);
                            VIEWERS.put(spKey, selfViewer);
                        }
                        String preferredId = getSelectedRecipe(sp.getUUID(), spMenu.containerId);
                        if (preferredId == null && viewers.size() <= 1) {
                            RecipeHolder<CraftingRecipe> prevRecipe =
                                    (RecipeHolder<CraftingRecipe>) h.lastRecipeField().get(be);
                            if (prevRecipe != null) {
                                preferredId = recipeIdString(prevRecipe);
                            }
                        }
                        SelectionResult<MatchedOutput> selection = findAndSelect(serverLevel, sp, input, preferredId);
                        MatchedOutput chosen = selection.selectedValue();
                        RecipeHolder<CraftingRecipe> nextRecipe = chosen != null ? chosen.holder() : null;
                        ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

                        if (chosen != null) {
                            setSelectedRecipe(sp.getUUID(), spMenu.containerId, chosen.recipeId());
                        } else {
                            SELECTED_RECIPES.remove(spKey);
                        }

                        UUID actingId = currentActingPlayerId();
                        boolean keepOnBe = viewers.size() <= 1
                                || sp.getUUID().equals(actingId)
                                || sp.getUUID().equals(LAST_ACTING_PLAYER.get(be));
                        if (selfViewer.lastSyncedRecipe != nextRecipe) {
                            syncRecipeForSinglePlayer(h, be, sp, nextRecipe, keepOnBe);
                            selfViewer.lastSyncedRecipe = nextRecipe;
                        } else if (keepOnBe) {
                            h.lastRecipeField().set(be, nextRecipe);
                        }
                        sendSnapshotIfChanged(sp, output.isEmpty()
                                ? CraftingConflictPayload.empty(spMenu.containerId)
                                : buildPayload(spMenu.containerId, selection));
                        return output;
                    }
                }

                // Unattributed LazyResultContainer.getResult() call (player == null):
                // attribute to the acting viewer deterministically and never clobber other viewers' selections.
                if (viewers.isEmpty()) {
                    return null;
                }
                Viewer acting = selectActingViewer(
                        viewers, v -> v.playerId, v -> v.containerId,
                        null, currentActingPlayerId(), LAST_ACTING_PLAYER.get(be));
                if (acting == null) {
                    return null;
                }
                ServerPlayer actingPlayer = acting.playerRef.get();
                AbstractContainerMenu actingMenu = acting.menuRef.get();
                if (actingPlayer == null || actingMenu == null) {
                    return null;
                }
                String preferredId = getSelectedRecipe(acting.playerId, acting.containerId);
                if (preferredId == null && viewers.size() == 1) {
                    RecipeHolder<CraftingRecipe> prevRecipe =
                            (RecipeHolder<CraftingRecipe>) h.lastRecipeField().get(be);
                    if (prevRecipe != null) {
                        preferredId = recipeIdString(prevRecipe);
                    }
                }
                SelectionResult<MatchedOutput> selection =
                        findAndSelect(serverLevel, actingPlayer, input, preferredId);
                MatchedOutput chosen = selection.selectedValue();
                RecipeHolder<CraftingRecipe> nextRecipe = chosen != null ? chosen.holder() : null;
                ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

                if (chosen != null) {
                    setSelectedRecipe(acting.playerId, acting.containerId, chosen.recipeId());
                } else {
                    SELECTED_RECIPES.remove(new MenuKey(acting.playerId, acting.containerId));
                }
                h.lastRecipeField().set(be, nextRecipe);
                LAST_ACTING_PLAYER.put(be, acting.playerId);
                return output;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tinkers calcResult conflict hook failed: {}", e.getMessage());
                return null;
            }
        }

        static void prepareRecipeForPlayer(Object be, @Nullable Player player) {
            Handles h = HANDLES;
            if (h == null || !(player instanceof ServerPlayer serverPlayer)
                    || !(be instanceof BlockEntity blockEntity)
                    || !(blockEntity.getLevel() instanceof ServerLevel serverLevel)
                    || !h.blockEntityClass().isInstance(be)) {
                return;
            }
            try {
                AbstractContainerMenu menu = serverPlayer.containerMenu;
                if (menu == null || !h.menuClass().isInstance(menu) || h.getTileMethod().invoke(menu) != be) {
                    return;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.craftingInventoryField().get(be);
                if (craftMatrix == null) {
                    return;
                }
                LAST_ACTING_PLAYER.put(be, serverPlayer.getUUID());
                CraftingInput input = craftMatrix.asCraftInput();
                if (input.isEmpty()) {
                    h.lastRecipeField().set(be, null);
                    return;
                }
                String preferredId = getSelectedRecipe(serverPlayer.getUUID(), menu.containerId);
                SelectionResult<MatchedOutput> selection =
                        findAndSelect(serverLevel, serverPlayer, input, preferredId);
                MatchedOutput chosen = selection.selectedValue();
                h.lastRecipeField().set(be, chosen != null ? chosen.holder() : null);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tinkers prepareRecipeForPlayer failed: {}", e.getMessage());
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
                    v.lastSyncedRecipe = null;
                    ServerPlayer vp = v.playerRef.get();
                    AbstractContainerMenu vm = v.menuRef.get();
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
                MenuKey key = new MenuKey(playerId, containerId);
                Viewer selfViewer = VIEWERS.computeIfAbsent(key, k -> new Viewer(player, menu, be));
                LAST_ACTING_PLAYER.put(be, playerId);

                CraftingInput input = craftMatrix.asCraftInput();
                RecipeHolder<CraftingRecipe> fallbackLast = (RecipeHolder<CraftingRecipe>) h.lastRecipeField().get(be);
                String fallbackId = selfViewer.lastSyncedRecipe != null
                        ? recipeIdString(selfViewer.lastSyncedRecipe)
                        : (fallbackLast != null ? recipeIdString(fallbackLast) : null);

                SelectionResult<MatchedOutput> updated = cycleSingleViewerSelection(
                        playerId, containerId, fallbackId, delta,
                        preferred -> findAndSelect(level, player, input, preferred));
                if (updated.options().size() <= 1) {
                    sendSnapshotIfChanged(player, buildPayload(containerId, updated));
                    return true;
                }
                MatchedOutput chosen = updated.selectedValue();
                if (chosen == null) {
                    return true;
                }

                // Update ONLY the cycling player's slot preview, synced recipe, and conflict HUD.
                // Never overwrite other viewers' SELECTED_RECIPES or wipe their result previews.
                syncRecipeForSinglePlayer(h, be, player, chosen.holder(), true);
                selfViewer.lastSyncedRecipe = chosen.holder();
                invalidatePlayerResultSlot(h, menu);

                ItemStack output = chosen.output().copy();
                if (h.menuResultSlotField() != null && h.menuResultSlotField().get(menu) instanceof Slot resultSlot) {
                    menu.setRemoteSlot(resultSlot.index, output);
                    player.connection.send(new ClientboundContainerSetSlotPacket(
                            containerId, menu.incrementStateId(), resultSlot.index, output));
                }
                menu.broadcastChanges();

                CraftingConflictPayload payload = buildPayload(containerId, updated);
                LAST_SENT.put(key, payload);
                PacketDistributor.sendToPlayer(player, payload);
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tinkers crafting cycle failed: {}", e.getMessage());
                return false;
            }
        }
    }

    /** Lazy reflective bridge for Refined Storage {@code RecipeMatrix} & {@code AbstractCraftingGridContainerMenu}. */
    static final class RefinedStorageBridge {
        private static final class Viewer {
            final UUID playerId;
            final int containerId;
            final WeakReference<ServerPlayer> playerRef;
            final WeakReference<AbstractContainerMenu> menuRef;
            final WeakReference<ResultContainer> resultRef;
            final WeakReference<CraftingContainer> matrixContainerRef;
            volatile @Nullable WeakReference<Object> recipeMatrixRef;
            volatile @Nullable RecipeHolder<CraftingRecipe> resolvedRecipe;
            volatile @Nullable ItemStack resolvedOutput;

            Viewer(
                    ServerPlayer player,
                    AbstractContainerMenu menu,
                    ResultContainer result,
                    CraftingContainer matrixContainer,
                    @Nullable Object recipeMatrix) {
                this.playerId = player.getUUID();
                this.containerId = menu.containerId;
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
                Class<?> craftingGridIface,
                Method getCraftingMatrixMethod,
                Method getCraftingResultMethod,
                @Nullable Field resultSlotCraftingGridField,
                Class<?> recipeMatrixClass,
                Field rmMatrixField,
                Field rmResultField,
                Field rmRecipeTypeField,
                Field rmCurrentRecipeField,
                Method rmSetResultMethod,
                Method matrixIsMutedMethod) {
        }

        private static final ConcurrentHashMap<MenuKey, Viewer> VIEWERS = new ConcurrentHashMap<>();
        private static final Map<ResultContainer, WeakReference<Object>> RESULT_TO_MATRIX =
                Collections.synchronizedMap(new WeakHashMap<>());
        private static final Map<Object, UUID> LAST_ACTING_PLAYER =
                Collections.synchronizedMap(new WeakHashMap<>());
        private static final ConcurrentHashMap<Class<?>, Optional<Field>> GRID_MATRIX_FIELD_CACHE =
                new ConcurrentHashMap<>();
        private static final ConcurrentHashMap<Class<?>, Optional<Field>> GRID_DELEGATE_FIELD_CACHE =
                new ConcurrentHashMap<>();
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

                Field resultSlotGridField = null;
                Class<?> resultSlotClass = loadClassMultiLoader(
                        "com.refinedmods.refinedstorage.common.grid.CraftingGridResultSlot", "refinedstorage");
                if (resultSlotClass != null) {
                    try {
                        resultSlotGridField = resultSlotClass.getDeclaredField("craftingGrid");
                        resultSlotGridField.setAccessible(true);
                    } catch (NoSuchFieldException ignored) {
                        resultSlotGridField = null;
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
                        menuClass, craftingGridField, craftingGridIface, getCraftingMatrix, getCraftingResult,
                        resultSlotGridField,
                        recipeMatrixClass, rmMatrix, rmResult, rmType, rmCurrent, rmSetResult, isMuted);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] RefinedStorage crafting bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void registerResultToMatrixForTest(ResultContainer result, Object recipeMatrix) {
            if (result != null && recipeMatrix != null) {
                RESULT_TO_MATRIX.put(result, new WeakReference<>(recipeMatrix));
            }
        }

        static void onRecipeMatrixCreated(@Nullable Object recipeMatrix) {
            Handles h = HANDLES;
            if (h == null || recipeMatrix == null || !h.recipeMatrixClass().isInstance(recipeMatrix)) {
                return;
            }
            try {
                Object resultObj = h.rmResultField().get(recipeMatrix);
                if (resultObj instanceof ResultContainer result) {
                    RESULT_TO_MATRIX.put(result, new WeakReference<>(recipeMatrix));
                }
            } catch (ReflectiveOperationException ignored) {
                // Non-critical; fallback field discovery still applies.
            }
        }

        /**
         * Resolves the backing {@code RecipeMatrix} for ANY {@code CraftingGrid} implementation
         * (wired {@code CraftingGridBlockEntity}, {@code WirelessCraftingGrid}, universal grids, or
         * delegated wrappers) so {@code viewer.recipeMatrixRef} is populated immediately on menu open.
         */
        static @Nullable Object resolveRecipeMatrix(
                @Nullable Object grid,
                @Nullable ResultContainer result,
                @Nullable Class<?> recipeMatrixClass,
                @Nullable Class<?> craftingGridIface) {
            if (result != null) {
                WeakReference<Object> ref = RESULT_TO_MATRIX.get(result);
                Object existing = ref != null ? ref.get() : null;
                if (existing != null && (recipeMatrixClass == null || recipeMatrixClass.isInstance(existing))) {
                    return existing;
                }
            }
            if (grid == null || recipeMatrixClass == null) {
                return null;
            }
            Object found = findRecipeMatrixReflective(grid, recipeMatrixClass, craftingGridIface, 0);
            if (found != null && result != null) {
                RESULT_TO_MATRIX.put(result, new WeakReference<>(found));
            }
            return found;
        }

        private static @Nullable Object findRecipeMatrixReflective(
                Object target,
                Class<?> recipeMatrixClass,
                @Nullable Class<?> craftingGridIface,
                int depth) {
            Optional<Field> matrixFieldOpt = GRID_MATRIX_FIELD_CACHE.computeIfAbsent(target.getClass(), cls -> {
                Field fallback = null;
                for (Class<?> c = cls; c != null && c != Object.class; c = c.getSuperclass()) {
                    for (Field f : c.getDeclaredFields()) {
                        if (recipeMatrixClass.isAssignableFrom(f.getType())) {
                            f.setAccessible(true);
                            if ("craftingRecipe".equals(f.getName())) {
                                return Optional.of(f);
                            }
                            if (fallback == null) {
                                fallback = f;
                            }
                        }
                    }
                }
                return Optional.ofNullable(fallback);
            });
            if (matrixFieldOpt.isPresent()) {
                try {
                    Object value = matrixFieldOpt.get().get(target);
                    if (value != null && recipeMatrixClass.isInstance(value)) {
                        return value;
                    }
                } catch (ReflectiveOperationException ignored) {
                    // Continue to delegate unwrap below.
                }
            }
            if (depth == 0 && craftingGridIface != null) {
                Optional<Field> delegateFieldOpt = GRID_DELEGATE_FIELD_CACHE.computeIfAbsent(target.getClass(), cls -> {
                    for (Class<?> c = cls; c != null && c != Object.class; c = c.getSuperclass()) {
                        for (Field f : c.getDeclaredFields()) {
                            if (craftingGridIface.isAssignableFrom(f.getType())) {
                                f.setAccessible(true);
                                return Optional.of(f);
                            }
                        }
                    }
                    return Optional.empty();
                });
                if (delegateFieldOpt.isPresent()) {
                    try {
                        Object delegate = delegateFieldOpt.get().get(target);
                        if (delegate != null && delegate != target) {
                            return findRecipeMatrixReflective(delegate, recipeMatrixClass, craftingGridIface, 1);
                        }
                    } catch (ReflectiveOperationException ignored) {
                        return null;
                    }
                }
            }
            return null;
        }

        static void recordActingPlayerForMenu(UUID playerId, int containerId) {
            Viewer viewer = VIEWERS.get(new MenuKey(playerId, containerId));
            Object recipeMatrix = viewer != null && viewer.recipeMatrixRef != null
                    ? viewer.recipeMatrixRef.get()
                    : null;
            if (recipeMatrix != null) {
                LAST_ACTING_PLAYER.put(recipeMatrix, playerId);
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
            RESULT_TO_MATRIX.clear();
            LAST_ACTING_PLAYER.clear();
            GRID_MATRIX_FIELD_CACHE.clear();
            GRID_DELEGATE_FIELD_CACHE.clear();
        }

        private static @Nullable Object resolveViewerMatrix(Handles h, Viewer viewer, AbstractContainerMenu menu)
                throws ReflectiveOperationException {
            Object recipeMatrix = viewer.recipeMatrixRef != null ? viewer.recipeMatrixRef.get() : null;
            if (recipeMatrix != null) {
                return recipeMatrix;
            }
            Object grid = h.craftingGridField().get(menu);
            ResultContainer result = viewer.resultRef.get();
            recipeMatrix = resolveRecipeMatrix(grid, result, h.recipeMatrixClass(), h.craftingGridIface());
            if (recipeMatrix != null) {
                viewer.recipeMatrixRef = new WeakReference<>(recipeMatrix);
            }
            return recipeMatrix;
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
                Object recipeMatrix = resolveRecipeMatrix(grid, result, h.recipeMatrixClass(), h.craftingGridIface());
                Viewer viewer = new Viewer(player, menu, result, matrix, recipeMatrix);
                VIEWERS.put(new MenuKey(player.getUUID(), menu.containerId), viewer);
                if (recipeMatrix != null) {
                    LAST_ACTING_PLAYER.putIfAbsent(recipeMatrix, player.getUUID());
                }
                if (!matrix.isEmpty()) {
                    syncSingleViewer(h, level, player, menu, viewer, recipeMatrix, false);
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage open sync failed: {}", e.getMessage());
                return false;
            }
        }

        @SuppressWarnings("unchecked")
        private static void syncSingleViewer(
                Handles h,
                ServerLevel level,
                ServerPlayer player,
                AbstractContainerMenu menu,
                Viewer viewer,
                @Nullable Object recipeMatrix,
                boolean writeSharedMatrix) throws ReflectiveOperationException {
            CraftingContainer craftMatrix = viewer.matrixContainerRef.get();
            ResultContainer result = viewer.resultRef.get();
            if (craftMatrix == null || result == null) {
                return;
            }
            CraftingInput input = craftMatrix.asCraftInput();
            if (input.isEmpty()) {
                viewer.resolvedRecipe = null;
                viewer.resolvedOutput = ItemStack.EMPTY;
                SELECTED_RECIPES.remove(new MenuKey(viewer.playerId, viewer.containerId));
                int resultSlotIndex = findResultSlotIndex(menu, result);
                menu.setRemoteSlot(resultSlotIndex, ItemStack.EMPTY);
                player.connection.send(new ClientboundContainerSetSlotPacket(
                        viewer.containerId, menu.incrementStateId(), resultSlotIndex, ItemStack.EMPTY));
                sendSnapshotIfChanged(player, CraftingConflictPayload.empty(viewer.containerId));
                return;
            }
            String preferredId = getSelectedRecipe(viewer.playerId, viewer.containerId);
            if (preferredId == null && recipeMatrix != null) {
                List<Viewer> live = collectLiveViewers(result, recipeMatrix);
                if (live.size() <= 1) {
                    RecipeHolder<CraftingRecipe> cur =
                            (RecipeHolder<CraftingRecipe>) h.rmCurrentRecipeField().get(recipeMatrix);
                    if (cur != null) {
                        preferredId = recipeIdString(cur);
                    }
                }
            }
            SelectionResult<MatchedOutput> selection = findAndSelect(level, player, input, preferredId);
            MatchedOutput chosen = selection.selectedValue();
            RecipeHolder<CraftingRecipe> nextRecipe = chosen != null ? chosen.holder() : null;
            ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

            viewer.resolvedRecipe = nextRecipe;
            viewer.resolvedOutput = output;
            if (chosen != null) {
                setSelectedRecipe(viewer.playerId, viewer.containerId, chosen.recipeId());
            } else {
                SELECTED_RECIPES.remove(new MenuKey(viewer.playerId, viewer.containerId));
            }
            if (writeSharedMatrix && recipeMatrix != null) {
                h.rmCurrentRecipeField().set(recipeMatrix, nextRecipe);
                h.rmSetResultMethod().invoke(recipeMatrix, nextRecipe, output);
                LAST_ACTING_PLAYER.put(recipeMatrix, viewer.playerId);
            }
            int resultSlotIndex = findResultSlotIndex(menu, result);
            menu.setRemoteSlot(resultSlotIndex, output);
            player.connection.send(new ClientboundContainerSetSlotPacket(
                    viewer.containerId, menu.incrementStateId(), resultSlotIndex, output));
            sendSnapshotIfChanged(player, output.isEmpty()
                    ? CraftingConflictPayload.empty(viewer.containerId)
                    : buildPayload(viewer.containerId, selection));
        }

        static boolean reapplySelection(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Viewer viewer = VIEWERS.get(new MenuKey(player.getUUID(), menu.containerId));
                if (viewer == null) {
                    return false;
                }
                Object recipeMatrix = resolveViewerMatrix(h, viewer, menu);
                syncSingleViewer(h, level, player, menu, viewer, recipeMatrix, true);
                menu.broadcastChanges();
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage reapplySelection failed: {}", e.getMessage());
                return false;
            }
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
            if (h == null || !(level instanceof ServerLevel serverLevel)
                    || !h.recipeMatrixClass().isInstance(recipeMatrix)) {
                return false;
            }
            try {
                if (h.rmRecipeTypeField().get(recipeMatrix) != RecipeType.CRAFTING) {
                    return false;
                }
                ResultContainer result = (ResultContainer) h.rmResultField().get(recipeMatrix);
                if (result == null) {
                    return false;
                }
                RESULT_TO_MATRIX.put(result, new WeakReference<>(recipeMatrix));
                if (VIEWERS.isEmpty()) {
                    return false;
                }
                Object matrixObj = h.rmMatrixField().get(recipeMatrix);
                if (!(matrixObj instanceof CraftingContainer craftMatrix)
                        || (boolean) h.matrixIsMutedMethod().invoke(matrixObj)) {
                    return false;
                }
                List<Viewer> viewers = collectLiveViewers(result, recipeMatrix);
                if (viewers.isEmpty()) {
                    return false;
                }

                CraftingInput input = craftMatrix.asCraftInput();
                if (input.isEmpty()) {
                    h.rmCurrentRecipeField().set(recipeMatrix, null);
                    h.rmSetResultMethod().invoke(recipeMatrix, null, ItemStack.EMPTY);
                    for (Viewer v : viewers) {
                        v.resolvedRecipe = null;
                        v.resolvedOutput = ItemStack.EMPTY;
                        ServerPlayer vp = v.playerRef.get();
                        AbstractContainerMenu vm = v.menuRef.get();
                        if (vp != null && vm != null) {
                            SELECTED_RECIPES.remove(new MenuKey(v.playerId, v.containerId));
                            int resultSlotIndex = findResultSlotIndex(vm, result);
                            vm.setRemoteSlot(resultSlotIndex, ItemStack.EMPTY);
                            vp.connection.send(new ClientboundContainerSetSlotPacket(
                                    vm.containerId, vm.incrementStateId(), resultSlotIndex, ItemStack.EMPTY));
                            sendSnapshotIfChanged(vp, CraftingConflictPayload.empty(vm.containerId));
                        }
                    }
                    return true;
                }

                RecipeHolder<CraftingRecipe> prevRecipe =
                        (RecipeHolder<CraftingRecipe>) h.rmCurrentRecipeField().get(recipeMatrix);
                String soloFallbackId = prevRecipe != null ? recipeIdString(prevRecipe) : null;
                SharedTableEvaluation<Viewer, MatchedOutput> evaluation = evaluateSharedTableViewers(
                        viewers,
                        v -> v.playerId,
                        v -> v.containerId,
                        (v, preferredId) -> {
                            ServerPlayer vp = v.playerRef.get();
                            if (vp == null) {
                                return new SelectionResult<>(List.of(), 0, null);
                            }
                            return findAndSelect(serverLevel, vp, input, preferredId);
                        },
                        null,
                        currentActingPlayerId(),
                        LAST_ACTING_PLAYER.get(recipeMatrix),
                        soloFallbackId);

                ViewerResolution<Viewer, MatchedOutput> actingRes = evaluation.actingResolution();
                if (actingRes != null) {
                    MatchedOutput actingChosen = actingRes.selection().selectedValue();
                    RecipeHolder<CraftingRecipe> actingRecipe = actingChosen != null ? actingChosen.holder() : null;
                    ItemStack actingOutput = actingChosen != null ? actingChosen.output().copy() : ItemStack.EMPTY;
                    h.rmCurrentRecipeField().set(recipeMatrix, actingRecipe);
                    h.rmSetResultMethod().invoke(recipeMatrix, actingRecipe, actingOutput);
                    LAST_ACTING_PLAYER.put(recipeMatrix, actingRes.viewer().playerId);
                }

                for (ViewerResolution<Viewer, MatchedOutput> res : evaluation.viewerResolutions()) {
                    Viewer v = res.viewer();
                    ServerPlayer vp = v.playerRef.get();
                    AbstractContainerMenu vm = v.menuRef.get();
                    MatchedOutput chosen = res.selection().selectedValue();
                    ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;
                    v.resolvedRecipe = chosen != null ? chosen.holder() : null;
                    v.resolvedOutput = output;
                    if (vp == null || vm == null) {
                        continue;
                    }
                    int resultSlotIndex = findResultSlotIndex(vm, result);
                    vm.setRemoteSlot(resultSlotIndex, output);
                    vp.connection.send(new ClientboundContainerSetSlotPacket(
                            vm.containerId, vm.incrementStateId(), resultSlotIndex, output));
                    sendSnapshotIfChanged(vp, output.isEmpty()
                            ? CraftingConflictPayload.empty(vm.containerId)
                            : buildPayload(vm.containerId, res.selection()));
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage updateResult conflict hook failed: {}", e.getMessage());
                return false;
            }
        }

        static @Nullable ItemStack resolveSlotItem(@Nullable Slot resultSlot, @Nullable Player player) {
            if (resultSlot == null || !(player instanceof ServerPlayer serverPlayer)
                    || serverPlayer.containerMenu == null) {
                return null;
            }
            Viewer viewer = VIEWERS.get(new MenuKey(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId));
            if (viewer == null || viewer.resultRef.get() != resultSlot.container) {
                return null;
            }
            CraftingContainer craftMatrix = viewer.matrixContainerRef.get();
            if (craftMatrix != null && craftMatrix.isEmpty()) {
                return ItemStack.EMPTY;
            }
            return copyResolvedSlotOutput(viewer.resolvedOutput);
        }

        static void onBeforeCraft(@Nullable Slot resultSlot, @Nullable Player player) {
            Handles h = HANDLES;
            if (h == null || resultSlot == null || !(player instanceof ServerPlayer serverPlayer)
                    || !(serverPlayer.level() instanceof ServerLevel serverLevel)
                    || serverPlayer.containerMenu == null) {
                return;
            }
            try {
                MenuKey key = new MenuKey(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId);
                Viewer viewer = VIEWERS.get(key);
                Object recipeMatrix = viewer != null && viewer.recipeMatrixRef != null
                        ? viewer.recipeMatrixRef.get()
                        : null;
                if (recipeMatrix == null && h.resultSlotCraftingGridField() != null
                        && resultSlot.container instanceof ResultContainer resultContainer) {
                    Object grid = h.resultSlotCraftingGridField().get(resultSlot);
                    recipeMatrix = resolveRecipeMatrix(
                            grid, resultContainer, h.recipeMatrixClass(), h.craftingGridIface());
                    if (viewer != null && recipeMatrix != null) {
                        viewer.recipeMatrixRef = new WeakReference<>(recipeMatrix);
                    }
                }
                if (recipeMatrix == null) {
                    return;
                }
                LAST_ACTING_PLAYER.put(recipeMatrix, serverPlayer.getUUID());
                CraftingContainer craftMatrix = (CraftingContainer) h.rmMatrixField().get(recipeMatrix);
                if (craftMatrix == null) {
                    return;
                }
                CraftingInput input = craftMatrix.asCraftInput();
                if (input.isEmpty()) {
                    h.rmCurrentRecipeField().set(recipeMatrix, null);
                    h.rmSetResultMethod().invoke(recipeMatrix, null, ItemStack.EMPTY);
                    if (viewer != null) {
                        viewer.resolvedRecipe = null;
                        viewer.resolvedOutput = ItemStack.EMPTY;
                    }
                    return;
                }
                String preferredId = getSelectedRecipe(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId);
                SelectionResult<MatchedOutput> selection =
                        findAndSelect(serverLevel, serverPlayer, input, preferredId);
                MatchedOutput chosen = selection.selectedValue();
                RecipeHolder<CraftingRecipe> holder = chosen != null ? chosen.holder() : null;
                ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;
                h.rmCurrentRecipeField().set(recipeMatrix, holder);
                h.rmSetResultMethod().invoke(recipeMatrix, holder, output);
                if (viewer != null) {
                    viewer.resolvedRecipe = holder;
                    viewer.resolvedOutput = output;
                }
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage onBeforeCraft failed: {}", e.getMessage());
            }
        }

        @SuppressWarnings("unchecked")
        static boolean tryCycle(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, int delta) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                int containerId = menu.containerId;
                UUID playerId = player.getUUID();
                MenuKey key = new MenuKey(playerId, containerId);
                Viewer selfViewer = VIEWERS.get(key);
                Object recipeMatrix = selfViewer != null ? resolveViewerMatrix(h, selfViewer, menu) : null;
                if (recipeMatrix == null) {
                    Object grid = h.craftingGridField().get(menu);
                    if (grid != null) {
                        CraftingContainer matrix = (CraftingContainer) h.getCraftingMatrixMethod().invoke(grid);
                        ResultContainer result = (ResultContainer) h.getCraftingResultMethod().invoke(grid);
                        recipeMatrix = resolveRecipeMatrix(grid, result, h.recipeMatrixClass(), h.craftingGridIface());
                        if (matrix != null && result != null) {
                            selfViewer = new Viewer(player, menu, result, matrix, recipeMatrix);
                            VIEWERS.put(key, selfViewer);
                        }
                    }
                }
                if (recipeMatrix == null || selfViewer == null) {
                    return false;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.rmMatrixField().get(recipeMatrix);
                ResultContainer result = (ResultContainer) h.rmResultField().get(recipeMatrix);
                if (craftMatrix == null || result == null) {
                    return false;
                }

                CraftingInput input = craftMatrix.asCraftInput();
                RecipeHolder<CraftingRecipe> fallbackRecipe = selfViewer.resolvedRecipe != null
                        ? selfViewer.resolvedRecipe
                        : (RecipeHolder<CraftingRecipe>) h.rmCurrentRecipeField().get(recipeMatrix);
                String fallbackId = fallbackRecipe != null ? recipeIdString(fallbackRecipe) : null;

                SelectionResult<MatchedOutput> updated = cycleSingleViewerSelection(
                        playerId, containerId, fallbackId, delta,
                        preferred -> findAndSelect(level, player, input, preferred));
                if (updated.options().size() <= 1) {
                    sendSnapshotIfChanged(player, buildPayload(containerId, updated));
                    return true;
                }
                MatchedOutput chosen = updated.selectedValue();
                if (chosen == null) {
                    return true;
                }

                ItemStack output = chosen.output().copy();
                selfViewer.resolvedRecipe = chosen.holder();
                selfViewer.resolvedOutput = output;
                LAST_ACTING_PLAYER.put(recipeMatrix, playerId);
                h.rmCurrentRecipeField().set(recipeMatrix, chosen.holder());
                h.rmSetResultMethod().invoke(recipeMatrix, chosen.holder(), output);

                // Sync ONLY the cycling player; other viewers retain their independent selections & previews.
                int resultSlotIndex = findResultSlotIndex(menu, result);
                menu.setRemoteSlot(resultSlotIndex, output);
                player.connection.send(new ClientboundContainerSetSlotPacket(
                        containerId, menu.incrementStateId(), resultSlotIndex, output));
                menu.broadcastChanges();

                CraftingConflictPayload payload = buildPayload(containerId, updated);
                LAST_SENT.put(key, payload);
                PacketDistributor.sendToPlayer(player, payload);
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] RefinedStorage crafting cycle failed: {}", e.getMessage());
                return false;
            }
        }
    }

    /** Lazy reflective bridge for Tom's Simple Storage {@code CraftingTerminalBlockEntity} & {@code CraftingTerminalMenu}. */
    private static final class TomsStorageBridge {
        private static final class Viewer {
            final UUID playerId;
            final int containerId;
            final WeakReference<ServerPlayer> playerRef;
            final WeakReference<AbstractContainerMenu> menuRef;
            final WeakReference<Object> blockEntityRef;
            final WeakReference<CraftingContainer> craftMatrixRef;
            final WeakReference<ResultContainer> craftResultRef;
            volatile @Nullable RecipeHolder<CraftingRecipe> resolvedRecipe;
            volatile @Nullable ItemStack resolvedOutput;

            Viewer(
                    ServerPlayer player,
                    AbstractContainerMenu menu,
                    Object blockEntity,
                    CraftingContainer craftMatrix,
                    ResultContainer craftResult) {
                this.playerId = player.getUUID();
                this.containerId = menu.containerId;
                this.playerRef = new WeakReference<>(player);
                this.menuRef = new WeakReference<>(menu);
                this.blockEntityRef = new WeakReference<>(blockEntity);
                this.craftMatrixRef = new WeakReference<>(craftMatrix);
                this.craftResultRef = new WeakReference<>(craftResult);
            }
        }

        private record Handles(
                Class<?> menuClass,
                Field menuTeField,
                Field menuCraftMatrixField,
                Field menuCraftResultField,
                Method menuOnCraftMatrixChangedMethod,
                Class<?> blockEntityClass,
                Field beCurrentRecipeField,
                Field beCraftMatrixField,
                Field beCraftResultField,
                Field beRefillingGridField,
                Field beReadingField) {
        }

        private static final ConcurrentHashMap<MenuKey, Viewer> VIEWERS = new ConcurrentHashMap<>();
        private static final Map<Object, UUID> LAST_ACTING_PLAYER =
                Collections.synchronizedMap(new WeakHashMap<>());
        private static final @Nullable Handles HANDLES = resolveHandles();

        private static @Nullable Handles resolveHandles() {
            if (!isModLoadedSafe("toms_storage")) {
                return null;
            }
            try {
                Class<?> storageMenuClass = loadClassMultiLoader(
                        "com.tom.storagemod.menu.StorageTerminalMenu", "toms_storage");
                Class<?> menuClass = loadClassMultiLoader(
                        "com.tom.storagemod.menu.CraftingTerminalMenu", "toms_storage");
                Class<?> beClass = loadClassMultiLoader(
                        "com.tom.storagemod.block.entity.CraftingTerminalBlockEntity", "toms_storage");
                if (storageMenuClass == null || menuClass == null || beClass == null) {
                    return null;
                }
                Field menuTe = storageMenuClass.getDeclaredField("te");
                menuTe.setAccessible(true);
                Field menuMatrix = menuClass.getDeclaredField("craftMatrix");
                menuMatrix.setAccessible(true);
                Field menuResult = menuClass.getDeclaredField("craftResult");
                menuResult.setAccessible(true);
                Method menuChanged = menuClass.getMethod("onCraftMatrixChanged");

                Field beCurrentRecipe = beClass.getDeclaredField("currentRecipe");
                beCurrentRecipe.setAccessible(true);
                Field beCraftMatrix = beClass.getDeclaredField("craftMatrix");
                beCraftMatrix.setAccessible(true);
                Field beCraftResult = beClass.getDeclaredField("craftResult");
                beCraftResult.setAccessible(true);
                Field beRefillingGrid = beClass.getDeclaredField("refillingGrid");
                beRefillingGrid.setAccessible(true);
                Field beReading = beClass.getDeclaredField("reading");
                beReading.setAccessible(true);

                return new Handles(
                        menuClass, menuTe, menuMatrix, menuResult, menuChanged,
                        beClass, beCurrentRecipe, beCraftMatrix, beCraftResult, beRefillingGrid, beReading);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] Tom's Storage crafting terminal bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void recordActingPlayerForMenu(UUID playerId, int containerId) {
            Viewer viewer = VIEWERS.get(new MenuKey(playerId, containerId));
            Object be = viewer != null ? viewer.blockEntityRef.get() : null;
            if (be != null) {
                LAST_ACTING_PLAYER.put(be, playerId);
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
            LAST_ACTING_PLAYER.clear();
        }

        private static List<Viewer> collectLiveViewers(Object be) {
            List<Viewer> live = new ArrayList<>();
            VIEWERS.entrySet().removeIf(entry -> {
                Viewer v = entry.getValue();
                ServerPlayer vp = v.playerRef.get();
                AbstractContainerMenu vm = v.menuRef.get();
                Object vbe = v.blockEntityRef.get();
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

        static boolean onMenuOpen(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object be = h.menuTeField().get(menu);
                if (be == null || !h.blockEntityClass().isInstance(be)) {
                    return false;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.menuCraftMatrixField().get(menu);
                ResultContainer craftResult = (ResultContainer) h.menuCraftResultField().get(menu);
                if (craftMatrix == null || craftResult == null) {
                    return false;
                }
                Viewer viewer = new Viewer(player, menu, be, craftMatrix, craftResult);
                VIEWERS.put(new MenuKey(player.getUUID(), menu.containerId), viewer);
                LAST_ACTING_PLAYER.putIfAbsent(be, player.getUUID());
                if (!craftMatrix.isEmpty()) {
                    syncSingleViewer(h, level, player, menu, viewer, be, false);
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tom's Storage open sync failed: {}", e.getMessage());
                return false;
            }
        }

        @SuppressWarnings("unchecked")
        private static void syncSingleViewer(
                Handles h,
                ServerLevel level,
                ServerPlayer player,
                AbstractContainerMenu menu,
                Viewer viewer,
                Object be,
                boolean writeSharedBe) throws ReflectiveOperationException {
            CraftingContainer craftMatrix = viewer.craftMatrixRef.get();
            ResultContainer craftResult = viewer.craftResultRef.get();
            if (craftMatrix == null || craftResult == null) {
                return;
            }
            CraftingInput input = craftMatrix.asCraftInput();
            if (input.isEmpty()) {
                viewer.resolvedRecipe = null;
                viewer.resolvedOutput = ItemStack.EMPTY;
                SELECTED_RECIPES.remove(new MenuKey(viewer.playerId, viewer.containerId));
                int resultSlotIndex = findResultSlotIndex(menu, craftResult);
                menu.setRemoteSlot(resultSlotIndex, ItemStack.EMPTY);
                player.connection.send(new ClientboundContainerSetSlotPacket(
                        viewer.containerId, menu.incrementStateId(), resultSlotIndex, ItemStack.EMPTY));
                sendSnapshotIfChanged(player, CraftingConflictPayload.empty(viewer.containerId));
                return;
            }

            String preferredId = getSelectedRecipe(viewer.playerId, viewer.containerId);
            if (preferredId == null && collectLiveViewers(be).size() <= 1) {
                Optional<RecipeHolder<CraftingRecipe>> currentOpt =
                        (Optional<RecipeHolder<CraftingRecipe>>) h.beCurrentRecipeField().get(be);
                if (currentOpt != null && currentOpt.isPresent()) {
                    preferredId = recipeIdString(currentOpt.get());
                }
            }
            SelectionResult<MatchedOutput> selection = findAndSelect(level, player, input, preferredId);
            MatchedOutput chosen = selection.selectedValue();
            RecipeHolder<CraftingRecipe> nextRecipe = chosen != null ? chosen.holder() : null;
            ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;

            viewer.resolvedRecipe = nextRecipe;
            viewer.resolvedOutput = output;
            if (chosen != null) {
                setSelectedRecipe(viewer.playerId, viewer.containerId, chosen.recipeId());
            } else {
                SELECTED_RECIPES.remove(new MenuKey(viewer.playerId, viewer.containerId));
            }
            if (writeSharedBe) {
                h.beCurrentRecipeField().set(be, Optional.ofNullable(nextRecipe));
                craftResult.setRecipeUsed(nextRecipe);
                craftResult.setItem(0, output);
                LAST_ACTING_PLAYER.put(be, viewer.playerId);
            }

            int resultSlotIndex = findResultSlotIndex(menu, craftResult);
            menu.setRemoteSlot(resultSlotIndex, output);
            player.connection.send(new ClientboundContainerSetSlotPacket(
                    viewer.containerId, menu.incrementStateId(), resultSlotIndex, output));
            sendSnapshotIfChanged(player, output.isEmpty()
                    ? CraftingConflictPayload.empty(viewer.containerId)
                    : buildPayload(viewer.containerId, selection));
        }

        @SuppressWarnings("unchecked")
        static boolean onCraftingMatrixChanged(@Nullable Object be) {
            Handles h = HANDLES;
            if (h == null || !(be instanceof BlockEntity blockEntity)
                    || !(blockEntity.getLevel() instanceof ServerLevel serverLevel)
                    || !h.blockEntityClass().isInstance(be)) {
                return false;
            }
            try {
                if (h.beRefillingGridField().getBoolean(be)) {
                    return false;
                }
                List<Viewer> viewers = collectLiveViewers(be);
                if (viewers.isEmpty()) {
                    return false;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.beCraftMatrixField().get(be);
                ResultContainer craftResult = (ResultContainer) h.beCraftResultField().get(be);
                if (craftMatrix == null || craftResult == null) {
                    return false;
                }
                CraftingInput input = craftMatrix.asCraftInput();
                if (input.isEmpty()) {
                    h.beCurrentRecipeField().set(be, Optional.empty());
                    craftResult.setRecipeUsed(null);
                    craftResult.setItem(0, ItemStack.EMPTY);
                    for (Viewer v : viewers) {
                        v.resolvedRecipe = null;
                        v.resolvedOutput = ItemStack.EMPTY;
                        ServerPlayer vp = v.playerRef.get();
                        AbstractContainerMenu vm = v.menuRef.get();
                        if (vp != null && vm != null) {
                            SELECTED_RECIPES.remove(new MenuKey(v.playerId, v.containerId));
                            int resultSlotIndex = findResultSlotIndex(vm, craftResult);
                            vm.setRemoteSlot(resultSlotIndex, ItemStack.EMPTY);
                            if (!vp.hasDisconnected() && vp.connection != null) {
                                vp.connection.send(new ClientboundContainerSetSlotPacket(
                                        vm.containerId, vm.incrementStateId(), resultSlotIndex, ItemStack.EMPTY));
                            }
                            h.menuOnCraftMatrixChangedMethod().invoke(vm);
                            sendSnapshotIfChanged(vp, CraftingConflictPayload.empty(vm.containerId));
                        }
                    }
                    if (!h.beReadingField().getBoolean(be)) {
                        blockEntity.setChanged();
                    }
                    return true;
                }

                Optional<RecipeHolder<CraftingRecipe>> prevOpt =
                        (Optional<RecipeHolder<CraftingRecipe>>) h.beCurrentRecipeField().get(be);
                String soloFallbackId = (prevOpt != null && prevOpt.isPresent())
                        ? recipeIdString(prevOpt.get())
                        : null;
                SharedTableEvaluation<Viewer, MatchedOutput> evaluation = evaluateSharedTableViewers(
                        viewers,
                        v -> v.playerId,
                        v -> v.containerId,
                        (v, preferredId) -> {
                            ServerPlayer vp = v.playerRef.get();
                            if (vp == null) {
                                return new SelectionResult<>(List.of(), 0, null);
                            }
                            return findAndSelect(serverLevel, vp, input, preferredId);
                        },
                        null,
                        currentActingPlayerId(),
                        LAST_ACTING_PLAYER.get(be),
                        soloFallbackId);

                ViewerResolution<Viewer, MatchedOutput> actingRes = evaluation.actingResolution();
                if (actingRes != null) {
                    MatchedOutput actingChosen = actingRes.selection().selectedValue();
                    RecipeHolder<CraftingRecipe> actingRecipe = actingChosen != null ? actingChosen.holder() : null;
                    ItemStack actingOutput = actingChosen != null ? actingChosen.output().copy() : ItemStack.EMPTY;
                    h.beCurrentRecipeField().set(be, Optional.ofNullable(actingRecipe));
                    craftResult.setRecipeUsed(actingRecipe);
                    craftResult.setItem(0, actingOutput);
                    LAST_ACTING_PLAYER.put(be, actingRes.viewer().playerId);
                }

                for (ViewerResolution<Viewer, MatchedOutput> res : evaluation.viewerResolutions()) {
                    Viewer v = res.viewer();
                    ServerPlayer vp = v.playerRef.get();
                    AbstractContainerMenu vm = v.menuRef.get();
                    MatchedOutput chosen = res.selection().selectedValue();
                    ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;
                    v.resolvedRecipe = chosen != null ? chosen.holder() : null;
                    v.resolvedOutput = output;
                    if (vp == null || vm == null) {
                        continue;
                    }
                    int resultSlotIndex = findResultSlotIndex(vm, craftResult);
                    vm.setRemoteSlot(resultSlotIndex, output);
                    if (!vp.hasDisconnected() && vp.connection != null) {
                        vp.connection.send(new ClientboundContainerSetSlotPacket(
                                vm.containerId, vm.incrementStateId(), resultSlotIndex, output));
                    }
                    h.menuOnCraftMatrixChangedMethod().invoke(vm);
                    sendSnapshotIfChanged(vp, output.isEmpty()
                            ? CraftingConflictPayload.empty(vm.containerId)
                            : buildPayload(vm.containerId, res.selection()));
                }

                if (!h.beReadingField().getBoolean(be)) {
                    blockEntity.setChanged();
                }
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tom's Storage onCraftingMatrixChanged failed: {}", e.getMessage());
                return false;
            }
        }

        static void onBeforeCraft(@Nullable Object be, @Nullable Player player) {
            Handles h = HANDLES;
            if (h == null || !(player instanceof ServerPlayer serverPlayer)
                    || !(be instanceof BlockEntity blockEntity)
                    || !(blockEntity.getLevel() instanceof ServerLevel serverLevel)
                    || !h.blockEntityClass().isInstance(be)
                    || serverPlayer.containerMenu == null) {
                return;
            }
            try {
                LAST_ACTING_PLAYER.put(be, serverPlayer.getUUID());
                CraftingContainer craftMatrix = (CraftingContainer) h.beCraftMatrixField().get(be);
                ResultContainer craftResult = (ResultContainer) h.beCraftResultField().get(be);
                if (craftMatrix == null || craftResult == null) {
                    return;
                }
                CraftingInput input = craftMatrix.asCraftInput();
                MenuKey key = new MenuKey(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId);
                Viewer viewer = VIEWERS.get(key);
                if (input.isEmpty()) {
                    h.beCurrentRecipeField().set(be, Optional.empty());
                    craftResult.setRecipeUsed(null);
                    craftResult.setItem(0, ItemStack.EMPTY);
                    if (viewer != null) {
                        viewer.resolvedRecipe = null;
                        viewer.resolvedOutput = ItemStack.EMPTY;
                    }
                    return;
                }
                String preferredId = getSelectedRecipe(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId);
                SelectionResult<MatchedOutput> selection =
                        findAndSelect(serverLevel, serverPlayer, input, preferredId);
                MatchedOutput chosen = selection.selectedValue();
                RecipeHolder<CraftingRecipe> holder = chosen != null ? chosen.holder() : null;
                ItemStack output = chosen != null ? chosen.output().copy() : ItemStack.EMPTY;
                h.beCurrentRecipeField().set(be, Optional.ofNullable(holder));
                craftResult.setRecipeUsed(holder);
                craftResult.setItem(0, output);
                if (viewer != null) {
                    viewer.resolvedRecipe = holder;
                    viewer.resolvedOutput = output;
                }
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tom's Storage onBeforeCraft failed: {}", e.getMessage());
            }
        }

        static void onBeforeShiftCraft(@Nullable AbstractContainerMenu menu, @Nullable Player player) {
            Handles h = HANDLES;
            if (h == null || menu == null || !h.menuClass().isInstance(menu)) {
                return;
            }
            try {
                Object be = h.menuTeField().get(menu);
                if (be != null) {
                    onBeforeCraft(be, player);
                }
            } catch (ReflectiveOperationException ignored) {
                // Non-critical.
            }
        }

        static void onPolymorphUpdate(@Nullable Object be, @Nullable Player player) {
            if (be != null && player instanceof ServerPlayer serverPlayer && serverPlayer.getUUID() != null) {
                LAST_ACTING_PLAYER.put(be, serverPlayer.getUUID());
            }
        }

        @SuppressWarnings("unchecked")
        static void onHandlePlacement(
                @Nullable AbstractContainerMenu menu,
                @Nullable RecipeHolder<?> recipe,
                @Nullable Inventory playerInventory) {
            if (menu == null || recipe == null || !(recipe.value() instanceof CraftingRecipe)
                    || playerInventory == null || !(playerInventory.player instanceof ServerPlayer serverPlayer)) {
                return;
            }
            recordRecipeHint(menu, serverPlayer, (RecipeHolder<CraftingRecipe>) recipe);
            recordActingPlayerForMenu(serverPlayer.getUUID(), menu.containerId);
        }

        static boolean reapplySelection(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object be = h.menuTeField().get(menu);
                if (be == null || !h.blockEntityClass().isInstance(be)) {
                    return false;
                }
                MenuKey key = new MenuKey(player.getUUID(), menu.containerId);
                Viewer viewer = VIEWERS.get(key);
                if (viewer == null) {
                    CraftingContainer craftMatrix = (CraftingContainer) h.menuCraftMatrixField().get(menu);
                    ResultContainer craftResult = (ResultContainer) h.menuCraftResultField().get(menu);
                    if (craftMatrix == null || craftResult == null) {
                        return false;
                    }
                    viewer = new Viewer(player, menu, be, craftMatrix, craftResult);
                    VIEWERS.put(key, viewer);
                }
                syncSingleViewer(h, level, player, menu, viewer, be, true);
                h.menuOnCraftMatrixChangedMethod().invoke(menu);
                menu.broadcastChanges();
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tom's Storage reapplySelection failed: {}", e.getMessage());
                return false;
            }
        }

        static void onBeforeResultRemove(@Nullable Slot resultSlot, @Nullable Player player) {
            Handles h = HANDLES;
            if (h == null || resultSlot == null || !(player instanceof ServerPlayer serverPlayer)
                    || serverPlayer.containerMenu == null) {
                return;
            }
            MenuKey key = new MenuKey(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId);
            Viewer viewer = VIEWERS.get(key);
            Object be = null;
            if (viewer != null && viewer.craftResultRef.get() == resultSlot.container) {
                be = viewer.blockEntityRef.get();
            }
            if (be == null && h.menuClass().isInstance(serverPlayer.containerMenu)) {
                try {
                    be = h.menuTeField().get(serverPlayer.containerMenu);
                } catch (ReflectiveOperationException ignored) {
                    be = null;
                }
            }
            if (be != null) {
                onBeforeCraft(be, serverPlayer);
            }
        }

        static @Nullable ItemStack resolveSlotItem(@Nullable Slot resultSlot, @Nullable Player player) {
            if (resultSlot == null || !(player instanceof ServerPlayer serverPlayer)
                    || serverPlayer.containerMenu == null) {
                return null;
            }
            Viewer viewer = VIEWERS.get(new MenuKey(serverPlayer.getUUID(), serverPlayer.containerMenu.containerId));
            if (viewer == null || viewer.craftResultRef.get() != resultSlot.container) {
                return null;
            }
            CraftingContainer craftMatrix = viewer.craftMatrixRef.get();
            if (craftMatrix != null && craftMatrix.isEmpty()) {
                return ItemStack.EMPTY;
            }
            return copyResolvedSlotOutput(viewer.resolvedOutput);
        }

        @SuppressWarnings("unchecked")
        static boolean tryCycle(ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, int delta) {
            Handles h = HANDLES;
            if (h == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object be = h.menuTeField().get(menu);
                if (be == null || !h.blockEntityClass().isInstance(be)) {
                    return false;
                }
                CraftingContainer craftMatrix = (CraftingContainer) h.menuCraftMatrixField().get(menu);
                ResultContainer craftResult = (ResultContainer) h.menuCraftResultField().get(menu);
                if (craftMatrix == null || craftResult == null) {
                    return false;
                }
                int containerId = menu.containerId;
                UUID playerId = player.getUUID();
                MenuKey key = new MenuKey(playerId, containerId);
                Viewer selfViewer = VIEWERS.computeIfAbsent(key,
                        k -> new Viewer(player, menu, be, craftMatrix, craftResult));

                CraftingInput input = craftMatrix.asCraftInput();
                RecipeHolder<CraftingRecipe> fallbackRecipe = selfViewer.resolvedRecipe;
                if (fallbackRecipe == null) {
                    Optional<RecipeHolder<CraftingRecipe>> currentOpt =
                            (Optional<RecipeHolder<CraftingRecipe>>) h.beCurrentRecipeField().get(be);
                    if (currentOpt != null && currentOpt.isPresent()) {
                        fallbackRecipe = currentOpt.get();
                    }
                }
                String fallbackId = fallbackRecipe != null ? recipeIdString(fallbackRecipe) : null;

                SelectionResult<MatchedOutput> updated = cycleSingleViewerSelection(
                        playerId, containerId, fallbackId, delta,
                        preferred -> findAndSelect(level, player, input, preferred));
                if (updated.options().size() <= 1) {
                    sendSnapshotIfChanged(player, buildPayload(containerId, updated));
                    return true;
                }
                MatchedOutput chosen = updated.selectedValue();
                if (chosen == null) {
                    return true;
                }

                ItemStack output = chosen.output().copy();
                selfViewer.resolvedRecipe = chosen.holder();
                selfViewer.resolvedOutput = output;
                LAST_ACTING_PLAYER.put(be, playerId);
                h.beCurrentRecipeField().set(be, Optional.of(chosen.holder()));
                craftResult.setRecipeUsed(chosen.holder());
                craftResult.setItem(0, output);

                // Sync ONLY the cycling player; other viewers retain their independent selections & previews.
                int resultSlotIndex = findResultSlotIndex(menu, craftResult);
                menu.setRemoteSlot(resultSlotIndex, output);
                player.connection.send(new ClientboundContainerSetSlotPacket(
                        containerId, menu.incrementStateId(), resultSlotIndex, output));
                menu.broadcastChanges();

                CraftingConflictPayload payload = buildPayload(containerId, updated);
                LAST_SENT.put(key, payload);
                PacketDistributor.sendToPlayer(player, payload);
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Tom's Storage crafting cycle failed: {}", e.getMessage());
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
                Method selectResultMethod,
                @Nullable Method setRecipeUsedMethod) {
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
                Method setRecipeUsed = null;
                try {
                    setRecipeUsed = craftingClass.getMethod("setRecipeUsed", ResourceKey.class);
                } catch (NoSuchMethodException ignored) {
                    setRecipeUsed = null;
                }
                return new Handles(
                        menuClass, getOpenContainer, craftingClass,
                        matchedRecipes, matchedResults, selectedIndex, selectResult, setRecipeUsed);
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] Sophisticated crafting upgrade bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static boolean reapplySelection(
                ServerLevel level, ServerPlayer player, AbstractContainerMenu menu, Identifier recipeId) {
            Handles h = HANDLES;
            if (h == null || h.setRecipeUsedMethod() == null || !h.menuClass().isInstance(menu)) {
                return false;
            }
            try {
                Object openOpt = h.getOpenContainer().invoke(menu);
                if (!(openOpt instanceof Optional<?> opt) || opt.isEmpty()) {
                    return false;
                }
                Object upgrade = opt.get();
                if (!h.craftingUpgradeClass().isInstance(upgrade)) {
                    return false;
                }
                ResourceKey<Recipe<?>> key = ResourceKey.create(Registries.RECIPE, recipeId);
                h.setRecipeUsedMethod().invoke(upgrade, key);
                menu.broadcastChanges();
                return true;
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.debug("[oalgocraft] Sophisticated reapplySelection failed: {}", e.getMessage());
                return false;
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
