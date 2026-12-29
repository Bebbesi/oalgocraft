package dev.shadowsoffire.fastbench.util;

import org.jetbrains.annotations.Nullable;

import dev.shadowsoffire.fastbench.api.ICraftingContainer;
import dev.shadowsoffire.fastbench.mixin.AbstractContainerMenuInvoker;
import dev.shadowsoffire.fastbench.net.RecipePayload;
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
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingInput;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.Level;
import net.neoforged.neoforge.network.PacketDistributor;

@SuppressWarnings("unchecked")
public class FastBenchUtil {

    /**
     * Queues an update for the grid that will execute after the next 5-tick window.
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
        CraftingInput input = inv.asCraftInput();

        RecipeHolder<CraftingRecipe> oldRecipe = (RecipeHolder<CraftingRecipe>) result.getRecipeUsed();
        RecipeHolder<CraftingRecipe> recipe = oldRecipe;
        if (recipe == null || !recipe.value().matches(input, level)) recipe = findRecipe(input, level);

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

        // Need to check if the output is empty, because if the recipe book is being used, the recipe will already be set.
        if (oldRecipe != recipe || (recipe != null && result.getItem(0).isEmpty()) || (recipe == null && !result.getItem(0).isEmpty())) {
            PacketDistributor.sendToPlayer(serverPlayer, new RecipePayload(itemstack));
            result.setItem(0, itemstack);
            result.setRecipeUsed(recipe);
        }
        else if (recipe != null) {
            // https://github.com/Shadows-of-Fire/FastWorkbench/issues/72 - Some modded or component-sensitive recipes
            // may update the output stack without marking themselves special or changing the RecipeHolder instance.
            if (recipe.value().isSpecial() || !ItemStack.matches(itemstack, result.getItem(0))) {
                PacketDistributor.sendToPlayer(serverPlayer, new RecipePayload(itemstack));
                result.setItem(0, itemstack);
                result.setRecipeUsed(recipe);
            }
        }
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
                hash = 31 * hash + stack.getComponentsPatch().hashCode();
            }
        }
        return hash;
    }

    public static ItemStack handleShiftCraft(Player player, AbstractContainerMenu container, Slot resultSlot, CraftingInventoryExt craftMatrix, ResultContainer craftResult, OutputMover mover) {
        ItemStack outputCopy = ItemStack.EMPTY;

        if (resultSlot != null && resultSlot.hasItem()) {
            craftMatrix.checkChanges = false;
            try {
                RecipeHolder<CraftingRecipe> recipe = (RecipeHolder<CraftingRecipe>) craftResult.getRecipeUsed();
                int iterations = 0;
                while (recipe != null) {
                    CraftingInput input = craftMatrix.asCraftInput();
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

                    int beforeGrid = gridStateFingerprint(craftMatrix);
                    if (resultSlot instanceof ResultSlot rs) {
                        rs.removeCount += outputCopy.getCount();
                    }
                    // Handles achievements/crafting events once with the full crafted count and removes input items.
                    resultSlot.onTake(player, outputCopy);
                    if (!player.level().isClientSide() && !recipeOutput.isEmpty()) {
                        player.drop(recipeOutput, false, Prediction.PREDICTED);
                        break;
                    }
                    int afterGrid = gridStateFingerprint(craftMatrix);
                    if (!shouldContinueShiftCraft(beforeGrid, afterGrid, ++iterations)) {
                        break;
                    }
                }
            } finally {
                craftMatrix.checkChanges = true;
            }
            if (player.level() instanceof ServerLevel sl) {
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
