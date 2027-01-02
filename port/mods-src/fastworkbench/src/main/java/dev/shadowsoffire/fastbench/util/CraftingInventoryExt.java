package dev.shadowsoffire.fastbench.util;

import java.util.Objects;

import org.jetbrains.annotations.Nullable;

import net.minecraft.core.component.DataComponentPatch;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.TransientCraftingContainer;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.CraftingRecipe;
import net.minecraft.world.item.crafting.RecipeHolder;

public class CraftingInventoryExt extends TransientCraftingContainer {

    /**
     * If this boolean is changed to false, then invocations to {@link AbstractContainerMenu#slotsChanged} will not incur a recipe re-lookup.<br>
     * It is very important that this state is properly reset, as otherwise the grid will fail to update.
     */
    public boolean checkChanges = true;

    /**
     * Monotonic mutation counter bumped whenever slots are updated through {@link CraftingContainer} mutators.
     */
    public int revision = 0;

    @Nullable
    private final AbstractContainerMenu parentMenu;

    private record RevisionedRecipeHint(Object recipe, int revision) {}

    @Nullable
    private volatile RevisionedRecipeHint explicitRecipeHint;

    public CraftingInventoryExt(AbstractContainerMenu container, int width, int height) {
        super(container, width, height);
        this.parentMenu = container;
    }

    @Nullable
    AbstractContainerMenu getParentMenu() {
        return this.parentMenu;
    }

    public void setExplicitRecipeHint(@Nullable RecipeHolder<CraftingRecipe> hint) {
        setExplicitRecipeHintRaw(hint);
    }

    @Nullable
    @SuppressWarnings("unchecked")
    public RecipeHolder<CraftingRecipe> getExplicitRecipeHint() {
        return (RecipeHolder<CraftingRecipe>) getExplicitRecipeHintRaw();
    }

    @Nullable
    @SuppressWarnings("unchecked")
    public RecipeHolder<CraftingRecipe> consumeExplicitRecipeHint() {
        return (RecipeHolder<CraftingRecipe>) consumeExplicitRecipeHintRaw();
    }

    void setExplicitRecipeHintRaw(@Nullable Object hint) {
        this.explicitRecipeHint = hint == null ? null : new RevisionedRecipeHint(hint, this.revision);
    }

    @Nullable
    Object getExplicitRecipeHintRaw() {
        RevisionedRecipeHint current = this.explicitRecipeHint;
        if (current == null) {
            return null;
        }
        if (current.revision() != this.revision) {
            this.explicitRecipeHint = null;
            return null;
        }
        return current.recipe();
    }

    @Nullable
    Object consumeExplicitRecipeHintRaw() {
        RevisionedRecipeHint current = this.explicitRecipeHint;
        this.explicitRecipeHint = null;
        if (current == null || current.revision() != this.revision) {
            return null;
        }
        return current.recipe();
    }

    @Override
    public ItemStack removeItemNoUpdate(int slot) {
        ItemStack removed = super.removeItemNoUpdate(slot);
        if (!removed.isEmpty()) {
            this.revision++;
            this.explicitRecipeHint = null;
        }
        return removed;
    }

    @Override
    public ItemStack removeItem(int slot, int amount) {
        ItemStack removed = super.removeItem(slot, amount);
        if (!removed.isEmpty()) {
            this.revision++;
            this.explicitRecipeHint = null;
        }
        return removed;
    }

    @Override
    public void setItem(int slot, ItemStack stack) {
        this.revision++;
        this.explicitRecipeHint = null;
        super.setItem(slot, stack);
    }

    @Override
    public void clearContent() {
        this.revision++;
        this.explicitRecipeHint = null;
        super.clearContent();
    }

    /**
     * Reusable, zero-allocation exact snapshot of a crafting matrix's slot contents.
     * Comparing {@link Item}, count, and {@link DataComponentPatch} avoids both {@link net.minecraft.world.item.crafting.CraftingInput}
     * allocations and 32-bit hash collision hazards.
     */
    static final class GridSnapshot {
        private int width;
        private int height;
        private int size;
        private Item[] items = new Item[0];
        private int[] counts = new int[0];
        private DataComponentPatch[] patches = new DataComponentPatch[0];
        private boolean initialized;

        void capture(CraftingContainer container) {
            int w = container.getWidth();
            int h = container.getHeight();
            int n = container.getContainerSize();
            ensureCapacity(n);
            this.width = w;
            this.height = h;
            this.size = n;
            for (int i = 0; i < n; i++) {
                ItemStack stack = container.getItem(i);
                if (stack.isEmpty()) {
                    this.items[i] = null;
                    this.counts[i] = 0;
                    this.patches[i] = null;
                } else {
                    this.items[i] = stack.getItem();
                    this.counts[i] = stack.getCount();
                    this.patches[i] = stack.getComponentsPatch();
                }
            }
            this.initialized = true;
        }

        boolean matches(CraftingContainer container) {
            if (!this.initialized) {
                return false;
            }
            int n = container.getContainerSize();
            if (this.width != container.getWidth() || this.height != container.getHeight() || this.size != n) {
                return false;
            }
            for (int i = 0; i < n; i++) {
                ItemStack stack = container.getItem(i);
                Item expectedItem = this.items[i];
                if (stack.isEmpty()) {
                    if (expectedItem != null) {
                        return false;
                    }
                    continue;
                }
                if (expectedItem != stack.getItem() || this.counts[i] != stack.getCount()) {
                    return false;
                }
                DataComponentPatch expectedPatch = this.patches[i];
                DataComponentPatch actualPatch = stack.getComponentsPatch();
                if (expectedPatch != actualPatch && !Objects.equals(expectedPatch, actualPatch)) {
                    return false;
                }
            }
            return true;
        }

        boolean equalsSnapshot(GridSnapshot other) {
            if (!this.initialized || !other.initialized) {
                return false;
            }
            if (this.width != other.width || this.height != other.height || this.size != other.size) {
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

        void copyFrom(GridSnapshot other) {
            ensureCapacity(other.size);
            this.width = other.width;
            this.height = other.height;
            this.size = other.size;
            System.arraycopy(other.items, 0, this.items, 0, other.size);
            System.arraycopy(other.counts, 0, this.counts, 0, other.size);
            System.arraycopy(other.patches, 0, this.patches, 0, other.size);
            this.initialized = other.initialized;
        }

        private void ensureCapacity(int n) {
            if (this.items.length < n) {
                this.items = new Item[n];
                this.counts = new int[n];
                this.patches = new DataComponentPatch[n];
            }
        }
    }

}
