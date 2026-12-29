package com.latexcraft.machine;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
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
 * Data-driven curing recipe for the Vulcanizer workstation ({@code latexcraft:vulcanizing}).
 *
 * <p>Supports fluid-only curing, fluid + catalyst curing, solid primary + optional catalyst curing,
 * and Industrial Foregoing conditional recipes.
 *
 * <pre>{@code
 * {
 *   "type": "latexcraft:vulcanizing",
 *   "primary": "latexcraft:raw_latex_bottle",     // optional
 *   "catalyst": "minecraft:iron_ingot",           // optional
 *   "fluid_amount": 500,                          // optional (default 0 mB of c:latex)
 *   "result": { "id": "latexcraft:rubber_steel_ingot", "count": 1 },
 *   "cooking_time": 240,                          // optional (default 200)
 *   "experience": 0.7,                            // optional (default 0.35)
 *   "group": ""                                   // optional
 * }
 * }</pre>
 */
public final class VulcanizerRecipe implements Recipe<VulcanizerRecipeInput> {
    public static final MapCodec<VulcanizerRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.optionalFieldOf("primary").forGetter(VulcanizerRecipe::primary),
            Ingredient.CODEC.optionalFieldOf("catalyst").forGetter(VulcanizerRecipe::catalyst),
            Codec.INT.optionalFieldOf("fluid_amount", 0).forGetter(VulcanizerRecipe::fluidAmount),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(VulcanizerRecipe::result),
            Codec.INT.optionalFieldOf("cooking_time", VulcanizerLogic.DEFAULT_COOK_TIME).forGetter(VulcanizerRecipe::cookingTime),
            Codec.FLOAT.optionalFieldOf("experience", 0.35F).forGetter(VulcanizerRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(VulcanizerRecipe::group)
    ).apply(instance, VulcanizerRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, VulcanizerRecipe> STREAM_CODEC = StreamCodec.of(
            VulcanizerRecipe::toNetwork,
            VulcanizerRecipe::fromNetwork
    );

    private final Optional<Ingredient> primary;
    private final Optional<Ingredient> catalyst;
    private final int fluidAmount;
    private final ItemStackTemplate result;
    private final int cookingTime;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public VulcanizerRecipe(
            Optional<Ingredient> primary,
            Optional<Ingredient> catalyst,
            int fluidAmount,
            ItemStackTemplate result,
            int cookingTime,
            float experience,
            String group
    ) {
        this.primary = primary;
        this.catalyst = catalyst;
        this.fluidAmount = Math.max(0, Math.min(fluidAmount, VulcanizerLogic.MAX_SYNCED_TICKS));
        this.result = result;
        this.cookingTime = VulcanizerLogic.clampCookTime(cookingTime);
        this.experience = VulcanizerLogic.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<VulcanizerRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, VulcanizerRecipe recipe) {
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.primary);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.catalyst);
        buf.writeVarInt(recipe.fluidAmount);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeVarInt(recipe.cookingTime);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static VulcanizerRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Optional<Ingredient> primary = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> catalyst = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        int fluidAmount = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        int cookingTime = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new VulcanizerRecipe(primary, catalyst, fluidAmount, result, cookingTime, experience, group);
    }

    public Optional<Ingredient> primary() {
        return primary;
    }

    public Optional<Ingredient> catalyst() {
        return catalyst;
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
    public boolean matches(VulcanizerRecipeInput input, Level level) {
        if (fluidAmount > 0) {
            if (input.fluid().isEmpty()
                    || input.fluid().getAmount() < fluidAmount
                    || !IndustrialForegoingCompat.isLatexFluid(input.fluid())) {
                return false;
            }
        }

        if (primary.isPresent()) {
            if (!primary.get().test(input.primary())) {
                return false;
            }
        } else if (!input.primary().isEmpty()) {
            return false;
        }

        if (catalyst.isPresent()) {
            return catalyst.get().test(input.catalyst());
        } else {
            return input.catalyst().isEmpty();
        }
    }

    @Override
    public ItemStack assemble(VulcanizerRecipeInput input) {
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
    public RecipeSerializer<? extends Recipe<VulcanizerRecipeInput>> getSerializer() {
        return MachineRegistry.VULCANIZER_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<VulcanizerRecipeInput>> getType() {
        return MachineRegistry.VULCANIZER_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            List<Optional<Ingredient>> slots = new ArrayList<>(2);
            if (primary.isPresent()) {
                slots.add(primary);
            }
            if (catalyst.isPresent()) {
                slots.add(catalyst);
            }
            placementInfo = slots.isEmpty()
                    ? PlacementInfo.NOT_PLACEABLE
                    : PlacementInfo.createFromOptionals(slots);
        }
        return placementInfo;
    }

    @Override
    public RecipeBookCategory recipeBookCategory() {
        return RecipeBookCategories.FURNACE_MISC;
    }
}
