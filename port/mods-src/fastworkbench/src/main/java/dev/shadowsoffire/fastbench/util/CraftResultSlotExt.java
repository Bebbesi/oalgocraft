package dev.shadowsoffire.fastbench.util;

import java.util.Collections;

import org.jetbrains.annotations.Nullable;

import net.minecraft.core.NonNullList;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.common.CommonHooks;
import net.neoforged.neoforge.event.EventHooks;

public class CraftResultSlotExt extends ResultSlot {

    protected final ResultContainer inv;

    @Nullable
    private RecipeHolder<CraftingRecipe> cachedRecipe;
    @Nullable
    private Level cachedLevel;
    private boolean cachedValid;
    @Nullable
    private CraftingInventoryExt.GridSnapshot cachedSnapshot;

    public CraftResultSlotExt(Player player, CraftingContainer matrix, ResultContainer inv, int slotIndex, int xPosition, int yPosition) {
        super(player, matrix, inv, slotIndex, xPosition, yPosition);
        this.inv = inv;
    }

    private void invalidateValidationCache() {
        this.cachedRecipe = null;
        this.cachedLevel = null;
        this.cachedValid = false;
    }

    @Override
    public ItemStack remove(int amount) {
        ItemStack current = this.getItem();
        if (!current.isEmpty()) {
            this.removeCount += Math.min(amount, current.getCount());
        }
        return current.copy();
    }

    @Override
    protected void onSwapCraft(int numItemsCrafted) {
        super.onSwapCraft(numItemsCrafted);
        this.inv.setItem(0, this.getItem().copy()); // https://github.com/Shadows-of-Fire/FastWorkbench/issues/62 - Vanilla's SWAP action will leak this stack here.
    }

    @Override
    public void set(ItemStack stack) {}

    @Override
    protected void checkTakeAchievements(ItemStack stack) {
        if (this.removeCount > 0) {
            stack.onCraftedBy(this.player, this.removeCount);
            EventHooks.firePlayerCraftingEvent(this.player, stack, this.craftSlots);
        }
        this.removeCount = 0;

        // Have to copy this code because vanilla nulls out the recipe, which shouldn't be done.
        RecipeHolder<?> recipe = this.inv.getRecipeUsed();
        if (recipe != null) {
            this.player.triggerRecipeCrafted(recipe, this.craftSlots.getItems());
            if (!recipe.value().isSpecial()
                    && (!(this.player instanceof ServerPlayer sp) || !sp.getRecipeBook().contains(recipe.id()))) {
                this.player.awardRecipes(Collections.singleton(recipe));
            }
        }
    }

    @Override
    @SuppressWarnings({ "unchecked" })
    public void onTake(Player player, ItemStack stack) {
        this.onTake(player, stack, this.craftSlots.asPositionedCraftInput(), (RecipeHolder<CraftingRecipe>) this.inv.getRecipeUsed(), false);
    }

    void onTake(Player player, ItemStack stack, CraftingInput.Positioned pos, @Nullable RecipeHolder<CraftingRecipe> recipe, boolean alreadyVerified) {
        this.checkTakeAchievements(stack);
        CraftingInput input = pos.input();
        int left = pos.left();
        int top = pos.top();

        final Player prevCraftingPlayer = CommonHooks.getCraftingPlayer();
        CommonHooks.setCraftingPlayer(player);
        try {
            if (recipe != null && (alreadyVerified || recipe.value().matches(input, player.level()))) {
                NonNullList<ItemStack> remaining = recipe.value().getRemainingItems(input);

                for (int x = 0; x < input.width(); x++) {
                    for (int y = 0; y < input.height(); y++) {
                        int realIdx = x + left + (y + top) * this.craftSlots.getWidth();
                        ItemStack current = this.craftSlots.getItem(realIdx);
                        int remIdx = x + y * input.width();
                        ItemStack remainder = remIdx < remaining.size() ? remaining.get(remIdx) : ItemStack.EMPTY;
                        if (!current.isEmpty()) {
                            this.craftSlots.removeItem(realIdx, 1);
                            current = this.craftSlots.getItem(realIdx);
                        }

                        if (!remainder.isEmpty()) {
                            if (current.isEmpty()) {
                                this.craftSlots.setItem(realIdx, remainder);
                            }
                            else if (ItemStack.isSameItemSameComponents(current, remainder)) {
                                int maxStack = Math.min(current.getMaxStackSize(), this.craftSlots.getMaxStackSize(current));
                                int mergeCount = computeRemainderGridMergeCount(current.getCount(), remainder.getCount(), maxStack);
                                if (mergeCount == remainder.getCount()) {
                                    remainder.grow(current.getCount());
                                    this.craftSlots.setItem(realIdx, remainder);
                                } else {
                                    if (mergeCount > 0) {
                                        current.grow(mergeCount);
                                        this.craftSlots.setItem(realIdx, current);
                                        remainder.shrink(mergeCount);
                                    }
                                    if (!remainder.isEmpty() && !this.player.getInventory().add(remainder)) {
                                        this.player.drop(remainder, false, net.minecraft.util.Prediction.PREDICTED);
                                    }
                                }
                            }
                            else if (!this.player.getInventory().add(remainder)) {
                                this.player.drop(remainder, false, net.minecraft.util.Prediction.PREDICTED);
                            }
                        }
                    }
                }
            }
        } finally {
            invalidateValidationCache();
            CommonHooks.setCraftingPlayer(prevCraftingPlayer);
        }
    }

    /**
     * Computes how many items from a crafting remainder stack can legally merge into an existing
     * crafting grid stack without exceeding {@code maxStackSize}.
     */
    static int computeRemainderGridMergeCount(int currentCount, int remainderCount, int maxStackSize) {
        int safeCurrent = Math.max(0, currentCount);
        int safeRemainder = Math.max(0, remainderCount);
        int safeMax = Math.max(1, maxStackSize);
        int space = Math.max(0, safeMax - safeCurrent);
        return Math.min(safeRemainder, space);
    }

    @Override
    @SuppressWarnings("unchecked")
    public ItemStack getItem() {
        ItemStack stack = super.getItem();
        if (stack.isEmpty() || player.level().isClientSide()) return stack;
        // Crafting Tweaks fakes 64x right click operations to right-click craft a stack to the "held" item, so we need to verify the recipe here.
        RecipeHolder<CraftingRecipe> recipe = (RecipeHolder<CraftingRecipe>) this.inv.getRecipeUsed();
        if (recipe == null) {
            invalidateValidationCache();
            return ItemStack.EMPTY;
        }
        Level level = player.level();
        boolean cacheable = !recipe.value().isSpecial();
        if (cacheable
                && recipe == this.cachedRecipe
                && level == this.cachedLevel
                && this.cachedSnapshot != null
                && this.cachedSnapshot.matches(this.craftSlots)) {
            return this.cachedValid ? stack : ItemStack.EMPTY;
        }
        boolean valid = recipe.value().matches(this.craftSlots.asCraftInput(), level);
        if (cacheable) {
            if (this.cachedSnapshot == null) {
                this.cachedSnapshot = new CraftingInventoryExt.GridSnapshot();
            }
            this.cachedSnapshot.capture(this.craftSlots);
            this.cachedRecipe = recipe;
            this.cachedLevel = level;
            this.cachedValid = valid;
        } else {
            invalidateValidationCache();
        }
        return valid ? stack : ItemStack.EMPTY;
    }

    /**
     * This method is only meaningfully used by the "throw all" click action (CTRL+Q), in which
     * it attempts to remove a stack, call onTake if it removed it, and returns the result (or empty).
     * <p>
     * However, it does this in a loop that runs until the stack is empty, which will deadlock the client.
     * Fortunately, we can just lie and say the client has nothing in this slot.
     */
    @Override
    public ItemStack safeTake(int amount, int maxAmount, Player player) {
        if (player.level().isClientSide()) {
            return ItemStack.EMPTY;
        }
        return super.safeTake(amount, maxAmount, player);
    }
}
