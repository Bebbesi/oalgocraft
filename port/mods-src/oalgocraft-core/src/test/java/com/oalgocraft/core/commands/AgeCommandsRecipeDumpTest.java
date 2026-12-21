package com.oalgocraft.core.commands;

import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.ItemAges;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.CraftingBookCategory;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeBookCategory;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeInput;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.ShapelessRecipe;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class AgeCommandsRecipeDumpTest {
    @BeforeAll
    static void bindItemComponents() {
        DataComponentMap defaults = DataComponentMap.builder().set(DataComponents.MAX_STACK_SIZE, 64).build();
        for (Item item : List.of(Items.FLINT, Items.DIAMOND, Items.IRON_INGOT, Items.STICK, Items.TORCH)) {
            if (!item.builtInRegistryHolder().areComponentsBound()) {
                item.builtInRegistryHolder().bindComponents(defaults);
            }
        }
    }

    public static final class LegacyModdedRecipe implements Recipe<RecipeInput> {
        private final ItemStack result;
        private final List<Ingredient> ingredients;

        LegacyModdedRecipe(ItemStack result, List<Ingredient> ingredients) {
            this.result = result;
            this.ingredients = ingredients;
        }

        public ItemStack getResultItem(HolderLookup.Provider registries) {
            return result;
        }

        public List<Ingredient> getIngredients() {
            return ingredients;
        }

        @Override public boolean matches(RecipeInput input, Level level) { return false; }
        @Override public ItemStack assemble(RecipeInput input) { return result.copy(); }
        @Override public boolean showNotification() { return true; }
        @Override public String group() { return ""; }
        @Override public RecipeSerializer<? extends Recipe<RecipeInput>> getSerializer() { return null; }
        @SuppressWarnings({"unchecked", "rawtypes"})
        @Override public RecipeType<? extends Recipe<RecipeInput>> getType() { return (RecipeType) RecipeType.CRAFTING; }
        @Override public PlacementInfo placementInfo() { return PlacementInfo.NOT_PLACEABLE; }
        @Override public List<RecipeDisplay> display() { return List.of(); }
        @Override public RecipeBookCategory recipeBookCategory() { return null; }
    }

    public static final class DisplayOutputRecipe implements Recipe<RecipeInput> {
        private final ItemStack result;
        private final Ingredient input;

        DisplayOutputRecipe(ItemStack result, Ingredient input) {
            this.result = result;
            this.input = input;
        }

        public SlotDisplay getOutputDisplay() {
            return new SlotDisplay.ItemStackSlotDisplay(net.minecraft.world.item.ItemStackTemplate.fromNonEmptyStack(result));
        }

        @Override public boolean matches(RecipeInput input, Level level) { return false; }
        @Override public ItemStack assemble(RecipeInput input) { return result.copy(); }
        @Override public boolean showNotification() { return true; }
        @Override public String group() { return ""; }
        @Override public RecipeSerializer<? extends Recipe<RecipeInput>> getSerializer() { return null; }
        @SuppressWarnings({"unchecked", "rawtypes"})
        @Override public RecipeType<? extends Recipe<RecipeInput>> getType() { return (RecipeType) RecipeType.SMELTING; }
        @Override public PlacementInfo placementInfo() { return PlacementInfo.create(input); }
        @Override public List<RecipeDisplay> display() { return List.of(); }
        @Override public RecipeBookCategory recipeBookCategory() { return null; }
    }

    @Test
    void dumpsVanillaDisplayMekanismOutputDisplayAndLegacyModdedRecipes(@TempDir Path tempDir) throws Exception {
        String rulesJson = """
                {
                  "fallback_age": 16,
                  "items": {
                    "minecraft:diamond": 5,
                    "minecraft:flint": 1,
                    "minecraft:iron_ingot": 5,
                    "minecraft:stick": 1,
                    "minecraft:torch": 1
                  }
                }
                """;
        ItemAges ages = new ItemAges(AgeRules.parse(rulesJson));
        ContextMap ctx = ContextMap.EMPTY;

        RecipeHolder<?> vanillaHolder = new RecipeHolder<>(
                ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("oalgocraft", "a_vanilla_torch")),
                new ShapelessRecipe(
                        new Recipe.CommonInfo(true),
                        new net.minecraft.world.item.crafting.CraftingRecipe.CraftingBookInfo(CraftingBookCategory.MISC, ""),
                        net.minecraft.world.item.ItemStackTemplate.fromNonEmptyStack(new ItemStack(Items.TORCH, 4)),
                        List.of(Ingredient.of(Items.DIAMOND, Items.FLINT), Ingredient.of(Items.STICK))
                )
        );
        RecipeHolder<?> outputDisplayHolder = new RecipeHolder<>(
                ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("oalgocraft", "b_mek_style")),
                new DisplayOutputRecipe(new ItemStack(Items.IRON_INGOT, 2), Ingredient.of(Items.DIAMOND, Items.FLINT))
        );
        RecipeHolder<?> legacyHolder = new RecipeHolder<>(
                ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("oalgocraft", "c_legacy_mod")),
                new LegacyModdedRecipe(new ItemStack(Items.DIAMOND, 1), List.of(Ingredient.of(Items.IRON_INGOT)))
        );

        HolderLookup.Provider dummyProvider = HolderLookup.Provider.create(java.util.stream.Stream.empty());
        Path out = tempDir.resolve("recipes.tsv");
        int count = AgeCommands.writeRecipes(List.of(legacyHolder, vanillaHolder, outputDisplayHolder), ctx, dummyProvider, ages, out);

        assertEquals(3, count);
        List<String> lines = Files.readAllLines(out);
        assertEquals("recipe\ttype\tresult\tcount\tingredients", lines.get(0));
        assertEquals("oalgocraft:a_vanilla_torch\tminecraft:crafting\tminecraft:torch\t4\tminecraft:flint,minecraft:stick", lines.get(1));
        assertEquals("oalgocraft:b_mek_style\tminecraft:smelting\tminecraft:iron_ingot\t2\tminecraft:flint", lines.get(2));
        assertEquals("oalgocraft:c_legacy_mod\tminecraft:crafting\tminecraft:diamond\t1\tminecraft:iron_ingot", lines.get(3));
        assertTrue(AgeCommands.resolveRecipeResult(null, ctx, dummyProvider).isEmpty());
    }
}
