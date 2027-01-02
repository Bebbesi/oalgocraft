package dev.shadowsoffire.fastbench.util;

import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
import java.util.function.Predicate;
import java.util.function.Supplier;

import org.jetbrains.annotations.Nullable;

import dev.shadowsoffire.fastbench.api.ICraftingContainer;
import dev.shadowsoffire.fastbench.mixin.AbstractContainerMenuInvoker;
import dev.shadowsoffire.fastbench.net.RecipePayload;
import net.minecraft.core.component.DataComponentPatch;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.Prediction;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.player.StackedItemContents;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.Level;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.network.PacketDistributor;

@SuppressWarnings("unchecked")
public class FastBenchUtil {

    @FunctionalInterface
    public interface ExplicitRecipeResolver {
        @Nullable
        RecipeHolder<CraftingRecipe> resolve(
                ServerLevel level,
                ServerPlayer player,
                CraftingInventoryExt inv,
                CraftingInput input,
                @Nullable RecipeHolder<CraftingRecipe> currentRecipe);
    }

    @Nullable
    private static volatile ExplicitRecipeResolver explicitRecipeResolver;

    public static void setExplicitRecipeResolver(@Nullable ExplicitRecipeResolver resolver) {
        explicitRecipeResolver = resolver;
    }

    @Nullable
    public static ExplicitRecipeResolver getExplicitRecipeResolver() {
        return explicitRecipeResolver;
    }

    static final int RECIPE_CACHE_CAPACITY = 256;
    private static final Object NO_RECIPE = new Object();
    private static final Object RECIPE_CACHE_LOCK = new Object();
    private static final Map<MatrixKey, Object> RECIPE_CACHE = new LinkedHashMap<>(64, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<MatrixKey, Object> eldest) {
            return size() > RECIPE_CACHE_CAPACITY;
        }
    };
    @Nullable
    private static WeakReference<Object> cachedRecipeAccess;
    @Nullable
    private static WeakReference<Object> cachedRecipeMap;
    private static final MatrixKey LOOKUP_KEY = new MatrixKey();

    static final class MatrixKey {
        private int width;
        private int height;
        private int size;
        private Item[] items = new Item[0];
        private int[] counts = new int[0];
        private DataComponentPatch[] patches = new DataComponentPatch[0];
        private int hash;

        void load(CraftingInput input) {
            int w = input.width();
            int h = input.height();
            int n = input.size();
            if (this.items.length < n) {
                this.items = new Item[n];
                this.counts = new int[n];
                this.patches = new DataComponentPatch[n];
            }
            this.width = w;
            this.height = h;
            this.size = n;
            int code = 31 * w + h;
            for (int i = 0; i < n; i++) {
                ItemStack stack = input.getItem(i);
                code = 31 * code + i;
                if (stack.isEmpty()) {
                    this.items[i] = null;
                    this.counts[i] = 0;
                    this.patches[i] = null;
                    code = 31 * code;
                } else {
                    Item item = stack.getItem();
                    int count = stack.getCount();
                    DataComponentPatch patch = stack.getComponentsPatch();
                    this.items[i] = item;
                    this.counts[i] = count;
                    this.patches[i] = patch;
                    code = 31 * code + System.identityHashCode(item);
                    code = 31 * code + count;
                    if (patch != DataComponentPatch.EMPTY) {
                        code = 31 * code + patch.hashCode();
                    }
                }
            }
            this.hash = code;
        }

        MatrixKey copy() {
            MatrixKey clone = new MatrixKey();
            clone.width = this.width;
            clone.height = this.height;
            clone.size = this.size;
            clone.items = new Item[this.size];
            clone.counts = new int[this.size];
            clone.patches = new DataComponentPatch[this.size];
            System.arraycopy(this.items, 0, clone.items, 0, this.size);
            System.arraycopy(this.counts, 0, clone.counts, 0, this.size);
            System.arraycopy(this.patches, 0, clone.patches, 0, this.size);
            clone.hash = this.hash;
            return clone;
        }

        static MatrixKey syntheticForTest(int width, int height, int salt) {
            MatrixKey key = new MatrixKey();
            key.width = width;
            key.height = height;
            key.size = 1;
            key.items = new Item[1];
            key.counts = new int[] { salt };
            key.patches = new DataComponentPatch[1];
            key.hash = 31 * (31 * width + height) + salt;
            return key;
        }

        @Override
        public int hashCode() {
            return this.hash;
        }

        @Override
        public boolean equals(Object obj) {
            if (this == obj) {
                return true;
            }
            if (!(obj instanceof MatrixKey other)) {
                return false;
            }
            if (this.hash != other.hash || this.width != other.width || this.height != other.height || this.size != other.size) {
                return false;
            }
            for (int i = 0; i < this.size; i++) {
                if (this.items[i] != other.items[i] || this.counts[i] != other.counts[i]) {
                    return false;
                }
                DataComponentPatch a = this.patches[i];
                DataComponentPatch b = other.patches[i];
                if (a != b && !Objects.equals(a, b)) {
                    return false;
                }
            }
            return true;
        }
    }

    /**
     * Clears the bounded matrix-to-recipe cache (called on resource reload and server stop).
     */
    public static void clearRecipeCache() {
        synchronized (RECIPE_CACHE_LOCK) {
            RECIPE_CACHE.clear();
            cachedRecipeAccess = null;
            cachedRecipeMap = null;
        }
    }

    static int recipeCacheSize() {
        synchronized (RECIPE_CACHE_LOCK) {
            return RECIPE_CACHE.size();
        }
    }

    private static void syncRecipeCacheEpoch(Object recipeAccess, Object recipeMap) {
        Object prevAccess = cachedRecipeAccess != null ? cachedRecipeAccess.get() : null;
        Object prevMap = cachedRecipeMap != null ? cachedRecipeMap.get() : null;
        if (prevAccess != recipeAccess || prevMap != recipeMap) {
            RECIPE_CACHE.clear();
            cachedRecipeAccess = new WeakReference<>(recipeAccess);
            cachedRecipeMap = new WeakReference<>(recipeMap);
        }
    }

    @Nullable
    static Object cacheLookupForTest(Object recipeAccess, Object recipeMap, MatrixKey key) {
        synchronized (RECIPE_CACHE_LOCK) {
            syncRecipeCacheEpoch(recipeAccess, recipeMap);
            return RECIPE_CACHE.get(key);
        }
    }

    static void cachePutForTest(Object recipeAccess, Object recipeMap, MatrixKey key, @Nullable Object value) {
        synchronized (RECIPE_CACHE_LOCK) {
            syncRecipeCacheEpoch(recipeAccess, recipeMap);
            RECIPE_CACHE.put(key.copy(), value == null ? NO_RECIPE : value);
        }
    }

    /**
     * Queues an update for the grid that will execute after the next gridUpdateInterval tick window.
     * Multiple queue-ups will not stack, and only the latest one will be processed.
     */
    public static void queueSlotUpdate(Level level, Player player, CraftingInventoryExt inv, ResultContainer result) {
        SlotUpdateManager.queueSlotUpdate(level, player, inv, result);
    }

    /**
     * Called when a slot is changed in the crafting grid in a {@link ICraftingContainer}
     * Does no work on the client.
     * On the server, checks if a recipe is cached, and checks if it still matches. If it doesn't match, a new match is attempted to be found.
     * If any match is found, it gathers the result of that match and presents it in the output slot.
     * It also notifies the client iff the recipe has changed, or the recipe is not null and the recipe is dynamic (special).
     *
     * @apiNote Use {@link #queueSlotUpdate(Level, Player, CraftingInventoryExt, ResultContainer)} unless you need immediate results for some reason.
     */
    public static void slotChangedCraftingGrid(ServerLevel level, Player player, CraftingInventoryExt inv, ResultContainer result) {
        if (!inv.checkChanges || !(player instanceof ServerPlayer serverPlayer)) {
            return;
        }

        ItemStack itemstack = ItemStack.EMPTY;
        RecipeHolder<CraftingRecipe> oldRecipe = (RecipeHolder<CraftingRecipe>) result.getRecipeUsed();
        RecipeHolder<CraftingRecipe> recipe = null;

        if (!inv.isEmpty()) {
            CraftingInput input = inv.asCraftInput();
            RecipeHolder<CraftingRecipe> explicit = resolveExplicitRecipe(
                    level, serverPlayer, inv, input, oldRecipe, explicitRecipeResolver == null);
            if (explicit != null) {
                recipe = explicit;
            } else {
                recipe = oldRecipe;
                if (recipe == null || !recipe.value().matches(input, level)) {
                    recipe = findRecipeCached(input, level);
                }
            }

            if (recipe != null) {
                if (result.setRecipeUsed(serverPlayer, recipe)) {
                    ItemStack assembled = recipe.value().assemble(input);
                    if (assembled.isItemEnabled(level.enabledFeatures())) {
                        itemstack = assembled;
                    } else {
                        // setRecipeUsed(serverPlayer, recipe) already stored recipe on result; clear it when feature-disabled.
                        result.setRecipeUsed(null);
                        recipe = null;
                    }
                } else {
                    recipe = null;
                }
            }
        } else {
            inv.setExplicitRecipeHint(null);
        }

        // Need to check if the output is empty, because if the recipe book is being used, the recipe will already be set.
        if (oldRecipe != recipe || (recipe != null && result.getItem(0).isEmpty()) || (recipe == null && !result.getItem(0).isEmpty())) {
            PacketDistributor.sendToPlayer(serverPlayer, new RecipePayload(itemstack));
            result.setItem(0, itemstack);
            result.setRecipeUsed(recipe);
            syncRemoteResultSlot(inv, result, itemstack);
        }
        else if (recipe != null) {
            // https://github.com/Shadows-of-Fire/FastWorkbench/issues/72 - Some modded or component-sensitive recipes
            // may update the output stack without marking themselves special or changing the RecipeHolder instance.
            if (recipe.value().isSpecial() || !ItemStack.matches(itemstack, result.getItem(0))) {
                PacketDistributor.sendToPlayer(serverPlayer, new RecipePayload(itemstack));
                result.setItem(0, itemstack);
                result.setRecipeUsed(recipe);
                syncRemoteResultSlot(inv, result, itemstack);
            }
        }
    }

    private static void syncRemoteResultSlot(CraftingInventoryExt inv, ResultContainer result, ItemStack itemstack) {
        AbstractContainerMenu menu = inv.getParentMenu();
        if (menu == null || menu.slots.isEmpty()) {
            return;
        }
        Slot first = menu.slots.get(0);
        if (first != null && first.container == result) {
            menu.setRemoteSlot(0, itemstack);
            return;
        }
        for (int i = 1, size = menu.slots.size(); i < size; i++) {
            Slot slot = menu.slots.get(i);
            if (slot != null && slot.container == result && slot.getContainerSlot() == 0) {
                menu.setRemoteSlot(i, itemstack);
                return;
            }
        }
    }

    @Nullable
    private static RecipeHolder<CraftingRecipe> findRecipeCached(CraftingInput input, ServerLevel level) {
        if (input.isEmpty()) {
            return null;
        }
        var recipeAccess = level.recipeAccess();
        var recipeMap = recipeAccess.recipeMap();
        Object cached;
        synchronized (RECIPE_CACHE_LOCK) {
            syncRecipeCacheEpoch(recipeAccess, recipeMap);
            LOOKUP_KEY.load(input);
            cached = RECIPE_CACHE.get(LOOKUP_KEY);
        }
        if (cached == NO_RECIPE) {
            return null;
        }
        if (cached instanceof RecipeHolder<?> holder) {
            RecipeHolder<CraftingRecipe> typed = (RecipeHolder<CraftingRecipe>) holder;
            if (typed.value().matches(input, level)) {
                return typed;
            }
            synchronized (RECIPE_CACHE_LOCK) {
                syncRecipeCacheEpoch(recipeAccess, recipeMap);
                LOOKUP_KEY.load(input);
                RECIPE_CACHE.remove(LOOKUP_KEY);
            }
        }
        RecipeHolder<CraftingRecipe> found = findRecipe(input, level);
        if (found == null || !found.value().isSpecial()) {
            synchronized (RECIPE_CACHE_LOCK) {
                syncRecipeCacheEpoch(recipeAccess, recipeMap);
                LOOKUP_KEY.load(input);
                RECIPE_CACHE.put(LOOKUP_KEY.copy(), found == null ? NO_RECIPE : found);
            }
        }
        return found;
    }

    /**
     * Handles the shift-click-crafting operation.
     * Assuming the result slot is not null, and an item (a crafting result) is present:
     * We tell the crafting matrix to stop checking changes, and retrieve the recipe.
     * As long as that recipe is not null, and it continues matching:
     * Retrieve the output and copy it, and notify it that it has been crafted.
     * Try and insert that item into the output inventory based on the indicies.
     * If it fails, we return empty (stopping this operation, and preventing it from being called again)
     * Otherwise we notify the slot that however much of that item has been crafted, and take it.
     * Once the recipe becomes invalid, we check changes and return the crafted item for vanilla to do... something
     * 
     * @param player      The crafting player
     * @param container   The crafting container
     * @param resultSlot  The result (output) slot, should be a CraftResultSlotExt if everything has been applied correctly.
     * @param craftMatrix The crafting matrix
     * @param craftResult The crafting result inventory
     * @param outStart    The index of slots to begin trying to place the output
     * @param outEnd      The index of slots to stop trying to place the output.
     * @return
     */
    public static ItemStack handleShiftCraft(Player player, AbstractContainerMenu container, Slot resultSlot, CraftingInventoryExt craftMatrix, ResultContainer craftResult, int outStart, int outEnd) {
        return handleShiftCraft(player, container, resultSlot, craftMatrix, craftResult, (menu, stack) -> !((AbstractContainerMenuInvoker) menu)._moveItemStackTo(stack, outStart, outEnd, true));
    }

    static final int MAX_SHIFT_CRAFT_ITERATIONS = 4096;

    static boolean shouldContinueShiftCraft(int beforeFingerprint, int afterFingerprint, int completedIterations) {
        return beforeFingerprint != afterFingerprint && completedIterations < MAX_SHIFT_CRAFT_ITERATIONS;
    }

    static int gridStateFingerprint(CraftingContainer craftMatrix) {
        int hash = 1;
        int size = craftMatrix.getContainerSize();
        for (int i = 0; i < size; i++) {
            ItemStack stack = craftMatrix.getItem(i);
            hash = 31 * hash + i;
            if (stack.isEmpty()) {
                hash = 31 * hash;
            } else {
                hash = 31 * hash + System.identityHashCode(stack.getItem());
                hash = 31 * hash + stack.getCount();
                DataComponentPatch patch = stack.getComponentsPatch();
                if (patch != DataComponentPatch.EMPTY) {
                    hash = 31 * hash + patch.hashCode();
                }
            }
        }
        return hash;
    }

    /**
     * Pure-Java precedence resolver guaranteeing that explicit per-player selections (Recipe Book
     * hint, external conflict resolver such as {@code CraftingConflictManager}, or Polymorph player
     * selection) ALWAYS beat cached {@code oldRecipe} and the shared global {@code RECIPE_CACHE},
     * and never consult or pollute the global cache when an explicit selection matches.
     */
    @Nullable
    static <T> T selectRecipeByPrecedence(
            @Nullable T explicitHint,
            @Nullable T resolverSelection,
            @Nullable T polymorphSelection,
            @Nullable T cachedOldRecipe,
            Supplier<@Nullable T> globalCacheLookup) {
        if (explicitHint != null) {
            return explicitHint;
        }
        if (resolverSelection != null) {
            return resolverSelection;
        }
        if (polymorphSelection != null) {
            return polymorphSelection;
        }
        if (cachedOldRecipe != null) {
            return cachedOldRecipe;
        }
        return globalCacheLookup != null ? globalCacheLookup.get() : null;
    }

    static boolean shouldAllowPolymorphFallbackForShiftCraft(
            boolean currentMatches,
            boolean hasExplicitResolver,
            boolean hasPendingSlotUpdate) {
        if (hasExplicitResolver) {
            return false;
        }
        return !currentMatches || hasPendingSlotUpdate;
    }

    @Nullable
    static <T> T resolveExplicitSelection(
            CraftingInventoryExt inv,
            boolean hasExplicitResolver,
            boolean allowPolymorphFallback,
            @Nullable Supplier<@Nullable T> resolverLookup,
            @Nullable Supplier<@Nullable T> polymorphLookup,
            Predicate<T> matchesFn) {
        T rawHint = (T) inv.getExplicitRecipeHintRaw();
        T matchingHint = rawHint != null && matchesFn.test(rawHint) ? rawHint : null;

        T matchingResolved = null;
        if (matchingHint == null && hasExplicitResolver && resolverLookup != null) {
            T resolved = resolverLookup.get();
            if (resolved != null && matchesFn.test(resolved)) {
                matchingResolved = resolved;
            }
        }

        T matchingPolymorph = null;
        if (matchingHint == null && matchingResolved == null && allowPolymorphFallback && polymorphLookup != null) {
            T candidate = polymorphLookup.get();
            if (candidate != null && matchesFn.test(candidate)) {
                matchingPolymorph = candidate;
            }
        }

        return selectRecipeByPrecedence(matchingHint, matchingResolved, matchingPolymorph, null, null);
    }

    @Nullable
    static <T> T resolveShiftCraftSelection(
            CraftingInventoryExt craftMatrix,
            @Nullable T currentRecipe,
            boolean hasResultOutput,
            boolean hasExplicitResolver,
            @Nullable Supplier<@Nullable T> resolverLookup,
            @Nullable Supplier<@Nullable T> polymorphLookup,
            Predicate<T> matchesFn) {
        if (craftMatrix.isEmpty()) {
            return null;
        }
        boolean currentMatches = currentRecipe != null && hasResultOutput && matchesFn.test(currentRecipe);
        boolean allowPolymorphFallback = shouldAllowPolymorphFallbackForShiftCraft(
                currentMatches, hasExplicitResolver, SlotUpdateManager.hasPending(craftMatrix));
        return resolveExplicitSelection(
                craftMatrix, hasExplicitResolver, allowPolymorphFallback, resolverLookup, polymorphLookup, matchesFn);
    }

    @Nullable
    private static RecipeHolder<CraftingRecipe> resolveExplicitRecipe(
            ServerLevel level,
            ServerPlayer player,
            CraftingInventoryExt inv,
            CraftingInput input,
            @Nullable RecipeHolder<CraftingRecipe> oldRecipe,
            boolean allowPolymorphFallback) {
        ExplicitRecipeResolver resolver = explicitRecipeResolver;
        return resolveExplicitSelection(
                inv,
                resolver != null,
                allowPolymorphFallback,
                resolver == null ? null : () -> resolver.resolve(level, player, inv, input, oldRecipe),
                () -> PolymorphSelectionBridge.findSelectedCraftingRecipe(player, input, level),
                holder -> holder.value().matches(input, level));
    }

    private static void syncExplicitSelectionBeforeShiftCraft(
            Player player,
            CraftingInventoryExt craftMatrix,
            ResultContainer craftResult) {
        if (!(player instanceof ServerPlayer serverPlayer)
                || !(player.level() instanceof ServerLevel serverLevel)
                || craftMatrix.isEmpty()) {
            return;
        }
        ExplicitRecipeResolver resolver = explicitRecipeResolver;
        if (craftMatrix.getExplicitRecipeHint() == null
                && resolver == null
                && !PolymorphSelectionBridge.isAvailable()) {
            return;
        }
        CraftingInput input = craftMatrix.asCraftInput();
        RecipeHolder<CraftingRecipe> current = (RecipeHolder<CraftingRecipe>) craftResult.getRecipeUsed();
        RecipeHolder<CraftingRecipe> explicit = resolveShiftCraftSelection(
                craftMatrix,
                current,
                !craftResult.isEmpty(),
                resolver != null,
                resolver == null ? null : () -> resolver.resolve(serverLevel, serverPlayer, craftMatrix, input, current),
                () -> PolymorphSelectionBridge.findSelectedCraftingRecipe(serverPlayer, input, serverLevel),
                holder -> holder.value().matches(input, serverLevel));
        if (explicit != null && (explicit != current || craftResult.isEmpty())) {
            if (craftResult.setRecipeUsed(serverPlayer, explicit)) {
                ItemStack assembled = explicit.value().assemble(input);
                if (assembled.isItemEnabled(serverLevel.enabledFeatures())) {
                    craftResult.setItem(0, assembled);
                } else {
                    craftResult.setRecipeUsed(null);
                    craftResult.setItem(0, ItemStack.EMPTY);
                }
            }
        }
    }

    static <T> void restoreExplicitHintAfterPartialShiftCraft(
            CraftingInventoryExt craftMatrix,
            @Nullable T activeHint,
            Predicate<T> matchesFn) {
        if (activeHint != null && !craftMatrix.isEmpty() && matchesFn.test(activeHint)) {
            craftMatrix.setExplicitRecipeHintRaw(activeHint);
        }
    }

    private static final class PolymorphSelectionBridge {
        @Nullable
        private static final Handles HANDLES = resolveHandles();

        private record Handles(Method getInstance, Method getPlayerRecipeData, Method getSelectedRecipe) {}

        private static @Nullable Handles resolveHandles() {
            try {
                ModList list = ModList.get();
                if (list == null || !list.isLoaded("polymorph")) {
                    return null;
                }
                Class<?> apiClass = Class.forName(
                        "com.illusivesoulworks.polymorph.api.PolymorphApi",
                        false,
                        FastBenchUtil.class.getClassLoader());
                Class<?> recipeDataClass = Class.forName(
                        "com.illusivesoulworks.polymorph.api.common.capability.IRecipeData",
                        false,
                        apiClass.getClassLoader());
                Method getInstance = apiClass.getMethod("getInstance");
                Method getPlayerRecipeData = apiClass.getMethod("getPlayerRecipeData", Player.class);
                Method getSelectedRecipe = recipeDataClass.getMethod("getSelectedRecipe");
                return new Handles(getInstance, getPlayerRecipeData, getSelectedRecipe);
            } catch (Throwable ignored) {
                return null;
            }
        }

        static boolean isAvailable() {
            return HANDLES != null;
        }

        @Nullable
        static RecipeHolder<CraftingRecipe> findSelectedCraftingRecipe(
                ServerPlayer player,
                CraftingInput input,
                ServerLevel level) {
            Handles h = HANDLES;
            if (h == null) {
                return null;
            }
            try {
                Object api = h.getInstance().invoke(null);
                if (api == null) {
                    return null;
                }
                Object data = h.getPlayerRecipeData().invoke(api, player);
                if (data == null) {
                    return null;
                }
                Object selected = h.getSelectedRecipe().invoke(data);
                if (selected instanceof RecipeHolder<?> holder && holder.value() instanceof CraftingRecipe) {
                    RecipeHolder<CraftingRecipe> typed = (RecipeHolder<CraftingRecipe>) holder;
                    if (typed.value().matches(input, level)) {
                        return typed;
                    }
                }
            } catch (Throwable ignored) {
                // Polymorph unavailable or incompatible signature; fall back safely.
            }
            return null;
        }
    }

    public static ItemStack handleShiftCraft(Player player, AbstractContainerMenu container, Slot resultSlot, CraftingInventoryExt craftMatrix, ResultContainer craftResult, OutputMover mover) {
        ItemStack outputCopy = ItemStack.EMPTY;

        syncExplicitSelectionBeforeShiftCraft(player, craftMatrix, craftResult);
        RecipeHolder<CraftingRecipe> activeHint = craftMatrix.getExplicitRecipeHint();

        if (resultSlot != null && resultSlot.hasItem()) {
            craftMatrix.checkChanges = false;
            try {
                RecipeHolder<CraftingRecipe> recipe = (RecipeHolder<CraftingRecipe>) craftResult.getRecipeUsed();
                int iterations = 0;
                CraftingInventoryExt.GridSnapshot beforeSnap = null;
                CraftingInventoryExt.GridSnapshot afterSnap = null;
                boolean hasPrevState = false;
                while (recipe != null) {
                    CraftingInput.Positioned pos = craftMatrix.asPositionedCraftInput();
                    CraftingInput input = pos.input();
                    if (!recipe.value().matches(input, player.level())) {
                        break;
                    }
                    ItemStack recipeOutput = recipe.value().assemble(input);
                    if (recipeOutput.isEmpty()) {
                        throw new RuntimeException("A recipe matched but produced an empty output - Offending Recipe : " + recipe.id() + " - This is NOT a bug in FastWorkbench!");
                    }
                    if (!recipeOutput.isItemEnabled(player.level().enabledFeatures())) {
                        break;
                    }

                    outputCopy = recipeOutput.copy();

                    if (!player.level().isClientSide() && mover.merge(container, recipeOutput)) {
                        outputCopy = ItemStack.EMPTY;
                        break;
                    }

                    if (!hasPrevState) {
                        if (beforeSnap == null) {
                            beforeSnap = new CraftingInventoryExt.GridSnapshot();
                            afterSnap = new CraftingInventoryExt.GridSnapshot();
                        }
                        beforeSnap.capture(craftMatrix);
                    }
                    if (resultSlot instanceof ResultSlot rs) {
                        rs.removeCount += outputCopy.getCount();
                    }
                    // Handles achievements/crafting events once with the full crafted count and removes input items.
                    if (resultSlot instanceof CraftResultSlotExt extSlot) {
                        extSlot.onTake(player, outputCopy, pos, recipe, true);
                    } else {
                        resultSlot.onTake(player, outputCopy);
                    }
                    if (!player.level().isClientSide() && !recipeOutput.isEmpty()) {
                        player.drop(recipeOutput, false, Prediction.PREDICTED);
                        break;
                    }
                    afterSnap.capture(craftMatrix);
                    boolean changed = !afterSnap.equalsSnapshot(beforeSnap);
                    if (!shouldContinueShiftCraft(changed ? 1 : 0, 0, ++iterations)) {
                        break;
                    }
                    CraftingInventoryExt.GridSnapshot tmp = beforeSnap;
                    beforeSnap = afterSnap;
                    afterSnap = tmp;
                    hasPrevState = true;
                }
            } finally {
                craftMatrix.checkChanges = true;
            }
            SlotUpdateManager.cancelPending(craftMatrix);
            if (player.level() instanceof ServerLevel sl) {
                restoreExplicitHintAfterPartialShiftCraft(
                        craftMatrix, activeHint, holder -> holder.value().matches(craftMatrix.asCraftInput(), sl));
                slotChangedCraftingGrid(sl, player, craftMatrix, craftResult);
            }
        }
        return outputCopy;
    }

    @Nullable
    public static RecipeHolder<CraftingRecipe> findRecipe(CraftingInput input, ServerLevel level) {
        return level.recipeAccess().getRecipeFor(RecipeType.CRAFTING, input, level).orElse(null);
    }

    /**
     * Resets the {@link StackedItemContents} held by a {@link CraftingInput} so that it reflects the current state of the input.
     * <p>
     * Without this, the contents will always reflect the initial state of the input, as the contents is only filled once at construction time.
     */
    public static void resetStackedContents(CraftingInput input) {
        StackedItemContents contents = input.stackedContents();
        contents.clear();
        for (ItemStack i : input.items()) {
            if (!i.isEmpty()) {
                contents.accountStack(i, 1);
            }
        }
    }

    public static interface OutputMover {
        boolean merge(AbstractContainerMenu container, ItemStack recipeOutput);
    }

}
