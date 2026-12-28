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
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.network.protocol.game.ClientboundContainerSetSlotPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.AbstractCraftingMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.gamerules.GameRules;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.entity.player.PlayerContainerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.network.PacketDistributor;
import org.jspecify.annotations.Nullable;

/**
 * Server-side crafting recipe conflict engine with sticky per-{@code (playerId, containerId)} selection.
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

    private static final ConcurrentHashMap<MenuKey, String> SELECTED_RECIPES = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<MenuKey, CraftingConflictPayload> LAST_SENT = new ConcurrentHashMap<>();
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

    static void clearContainer(UUID playerId, int containerId) {
        if (playerId == null || (SELECTED_RECIPES.isEmpty() && LAST_SENT.isEmpty())) {
            return;
        }
        MenuKey key = new MenuKey(playerId, containerId);
        SELECTED_RECIPES.remove(key);
        LAST_SENT.remove(key);
    }

    static void clearPlayer(UUID playerId) {
        if (playerId == null || (SELECTED_RECIPES.isEmpty() && LAST_SENT.isEmpty())) {
            return;
        }
        SELECTED_RECIPES.keySet().removeIf(key -> key.playerId().equals(playerId));
        LAST_SENT.keySet().removeIf(key -> key.playerId().equals(playerId));
    }

    static void clearAll() {
        SELECTED_RECIPES.clear();
        LAST_SENT.clear();
        FAILURE_LOG_TIMESTAMPS.clear();
    }

    static int trackedSelectionCount() {
        return SELECTED_RECIPES.size();
    }

    static int trackedSnapshotCount() {
        return LAST_SENT.size();
    }

    @SubscribeEvent
    public static void onContainerClose(PlayerContainerEvent.Close event) {
        if (event.getEntity() == null || event.getContainer() == null) {
            return;
        }
        clearContainer(event.getEntity().getUUID(), event.getContainer().containerId);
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
        CraftingInput input = container.asCraftInput();
        String preferredId = recipeHint != null
                ? recipeIdString(recipeHint)
                : getSelectedRecipe(playerId, containerId);

        SelectionResult<MatchedOutput> selection = findAndSelect(level, serverPlayer, input, preferredId);
        MatchedOutput chosen = selection.selectedValue();
        ItemStack result = ItemStack.EMPTY;

        if (chosen != null) {
            result = chosen.output().copy();
            resultSlots.setRecipeUsed(serverPlayer, chosen.holder());
            setSelectedRecipe(playerId, containerId, chosen.recipeId());
        } else {
            resultSlots.setRecipeUsed(null);
            SELECTED_RECIPES.remove(new MenuKey(playerId, containerId));
        }

        int resultSlotIndex = findResultSlotIndex(menu, resultSlots);
        resultSlots.setItem(0, result);
        menu.setRemoteSlot(resultSlotIndex, result);
        serverPlayer.connection.send(
                new ClientboundContainerSetSlotPacket(containerId, menu.incrementStateId(), resultSlotIndex, result));
        sendSnapshotIfChanged(serverPlayer, buildPayload(containerId, selection));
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
                result.setRecipeUsed(serverPlayer, recipe);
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

        sendSnapshotIfChanged(serverPlayer, buildPayload(containerId, selection));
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
            cycleAbstractCraftingMenu(level, player, craftMenu, delta);
            return;
        }

        SophisticatedBridge.tryCycle(level, player, menu, delta);
    }

    private static void cycleAbstractCraftingMenu(
            ServerLevel level,
            ServerPlayer player,
            AbstractCraftingMenu craftMenu,
            int delta) {
        AbstractCraftingMenuAccessor accessor = (AbstractCraftingMenuAccessor) craftMenu;
        CraftingContainer craftSlots = accessor.oalgocraft$getCraftSlots();
        ResultContainer resultSlots = accessor.oalgocraft$getResultSlots();
        int containerId = craftMenu.containerId;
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

        int resultSlotIndex = findResultSlotIndex(craftMenu, resultSlots);
        ItemStack output = chosen.output().copy();
        setSelectedRecipe(playerId, containerId, chosen.recipeId());
        resultSlots.setRecipeUsed(player, chosen.holder());
        resultSlots.setItem(0, output);

        FastBenchBridge.sendRecipePayload(player, output);
        craftMenu.setRemoteSlot(resultSlotIndex, output);
        player.connection.send(new ClientboundContainerSetSlotPacket(containerId, craftMenu.incrementStateId(), resultSlotIndex, output));
        craftMenu.broadcastChanges();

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
        return MOD_DISPLAY_NAMES.computeIfAbsent(namespace, ns ->
                ModList.get().getModContainerById(ns)
                        .map(container -> container.getModInfo().getDisplayName())
                        .orElse(ns));
    }

    // ------------------------------------------------------------------ optional mod bridges

    /** Lazy reflective bridge so {@code oalgocraft-core} stays 100% standalone without FastWorkbench. */
    private static final class FastBenchBridge {
        private static final @Nullable MethodHandle RECIPE_PAYLOAD_CTOR = resolveCtor();

        private static @Nullable MethodHandle resolveCtor() {
            if (!ModList.get().isLoaded("fastbench")) {
                return null;
            }
            try {
                Class<?> payloadClass = Class.forName("dev.shadowsoffire.fastbench.net.RecipePayload");
                return MethodHandles.publicLookup().findConstructor(
                        payloadClass, MethodType.methodType(void.class, ItemStack.class));
            } catch (ReflectiveOperationException e) {
                OalgoCraft.LOG.warn("[oalgocraft] FastWorkbench RecipePayload bridge unavailable: {}", e.getMessage());
                return null;
            }
        }

        static void sendRecipePayload(ServerPlayer player, ItemStack output) {
            if (RECIPE_PAYLOAD_CTOR == null) {
                return;
            }
            try {
                CustomPacketPayload payload = (CustomPacketPayload) RECIPE_PAYLOAD_CTOR.invoke(output.copy());
                PacketDistributor.sendToPlayer(player, payload);
            } catch (Throwable t) {
                OalgoCraft.LOG.debug("[oalgocraft] Failed sending FastWorkbench RecipePayload: {}", t.getMessage());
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
            if (!ModList.get().isLoaded("sophisticatedcore")) {
                return null;
            }
            try {
                Class<?> menuClass = Class.forName(
                        "net.p3pp3rf1y.sophisticatedcore.common.gui.StorageContainerMenuBase");
                Method getOpenContainer = menuClass.getMethod("getOpenContainer");
                Class<?> craftingClass = Class.forName(
                        "net.p3pp3rf1y.sophisticatedcore.upgrades.crafting.CraftingUpgradeContainer");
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
