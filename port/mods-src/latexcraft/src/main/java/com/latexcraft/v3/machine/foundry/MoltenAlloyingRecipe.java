package com.latexcraft.v3.machine.foundry;

import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeBookCategories;
import net.minecraft.world.item.crafting.RecipeBookCategory;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.Level;
import org.jspecify.annotations.Nullable;

/**
 * Data-driven molten alloying recipe for the Molten Latex Foundry ({@code latexcraft:molten_alloying}).
 *
 * <p>Supports order-independent dual solid inputs plus required Molten Black Latex Lava fluid cost.
 *
 * <pre>{@code
 * {
 *   "type": "latexcraft:molten_alloying",
 *   "primary": "latexcraft:rubber_steel_ingot",
 *   "secondary": "minecraft:iron_ingot",          // optional
 *   "fluid_amount": 250,                          // required molten_latex mB (default 250)
 *   "result": { "id": "latexcraft:molten_foundry_steel_ingot", "count": 2 },
 *   "cooking_time": 200,                          // optional (default 200)
 *   "experience": 1.0,                            // optional (default 0.8)
 *   "group": ""                                   // optional
 * }
 * }</pre>
 */
public final class MoltenAlloyingRecipe implements Recipe<MoltenAlloyingRecipeInput> {
    public static final MapCodec<MoltenAlloyingRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.fieldOf("primary").forGetter(MoltenAlloyingRecipe::primary),
            Ingredient.CODEC.optionalFieldOf("secondary").forGetter(MoltenAlloyingRecipe::secondary),
            Codec.INT.optionalFieldOf("fluid_amount", 250).forGetter(MoltenAlloyingRecipe::fluidAmount),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(MoltenAlloyingRecipe::result),
            Codec.INT.optionalFieldOf("cooking_time", MoltenFoundryLogic.DEFAULT_COOK_TIME).forGetter(MoltenAlloyingRecipe::cookingTime),
            Codec.FLOAT.optionalFieldOf("experience", 0.8F).forGetter(MoltenAlloyingRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(MoltenAlloyingRecipe::group)
    ).apply(instance, MoltenAlloyingRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, MoltenAlloyingRecipe> STREAM_CODEC = StreamCodec.of(
            MoltenAlloyingRecipe::toNetwork,
            MoltenAlloyingRecipe::fromNetwork
    );

    private final Ingredient primary;
    private final Optional<Ingredient> secondary;
    private final int fluidAmount;
    private final ItemStackTemplate result;
    private final int cookingTime;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public MoltenAlloyingRecipe(
            Ingredient primary,
            Optional<Ingredient> secondary,
            int fluidAmount,
            ItemStackTemplate result,
            int cookingTime,
            float experience,
            String group
    ) {
        this.primary = primary;
        this.secondary = secondary == null ? Optional.empty() : secondary;
        this.fluidAmount = MoltenFoundryLogic.clampFluid(fluidAmount, MoltenFoundryLogic.TANK_CAPACITY_MB);
        this.result = result;
        this.cookingTime = MoltenFoundryLogic.clampCookTime(cookingTime);
        this.experience = MoltenFoundryLogic.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<MoltenAlloyingRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, MoltenAlloyingRecipe recipe) {
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.primary);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.secondary);
        buf.writeVarInt(recipe.fluidAmount);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeVarInt(recipe.cookingTime);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static MoltenAlloyingRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Ingredient primary = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> secondary = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        int fluidAmount = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        int cookingTime = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new MoltenAlloyingRecipe(primary, secondary, fluidAmount, result, cookingTime, experience, group);
    }

    public Ingredient primary() {
        return primary;
    }

    public Optional<Ingredient> secondary() {
        return secondary;
    }

    public int fluidAmount() {
        return fluidAmount;
    }

    public ItemStackTemplate result() {
        return result;
    }

    public int cookingTime() {
        return cookingTime;
    }

    public float experience() {
        return experience;
    }

    @Override
    public boolean matches(MoltenAlloyingRecipeInput input, Level level) {
        if (fluidAmount > 0) {
            if (input.moltenFluid().isEmpty()
                    || input.moltenFluid().getAmount() < fluidAmount
                    || !ModFoundryLaminatorV3.isMoltenLatexFluid(input.moltenFluid())) {
                return false;
            }
        }
        ItemStack s0 = input.primary();
        ItemStack s1 = input.secondary();
        if (secondary.isPresent()) {
            Ingredient sec = secondary.get();
            return (primary.test(s0) && sec.test(s1)) || (primary.test(s1) && sec.test(s0));
        }
        return (primary.test(s0) && s1.isEmpty()) || (primary.test(s1) && s0.isEmpty());
    }

    /**
     * Returns {@code true} if the recipe matched with slot 1 supplying {@code primary} (and slot 0
     * supplying {@code secondary} or empty).
     */
    public boolean isSwappedMatch(MoltenAlloyingRecipeInput input) {
        ItemStack s0 = input.primary();
        ItemStack s1 = input.secondary();
        if (secondary.isPresent()) {
            Ingredient sec = secondary.get();
            if (primary.test(s0) && sec.test(s1)) {
                return false;
            }
            return primary.test(s1) && sec.test(s0);
        }
        return s0.isEmpty() && primary.test(s1);
    }

    @Override
    public ItemStack assemble(MoltenAlloyingRecipeInput input) {
        return result.create();
    }

    @Override
    public boolean showNotification() {
        return true;
    }

    @Override
    public String group() {
        return group;
    }

    @Override
    public RecipeSerializer<? extends Recipe<MoltenAlloyingRecipeInput>> getSerializer() {
        return ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<MoltenAlloyingRecipeInput>> getType() {
        return ModFoundryLaminatorV3.MOLTEN_ALLOYING_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            List<Optional<Ingredient>> slots = new ArrayList<>(2);
            slots.add(Optional.of(primary));
            secondary.ifPresent(sec -> slots.add(Optional.of(sec)));
            placementInfo = PlacementInfo.createFromOptionals(slots);
        }
        return placementInfo;
    }

    @Override
    public RecipeBookCategory recipeBookCategory() {
        return RecipeBookCategories.FURNACE_MISC;
    }
}
