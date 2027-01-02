package com.latexcraft.v3.machine.foundry;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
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
 * Data-driven hydraulic roller lamination recipe for the Steel-Rubber Laminator
 * ({@code latexcraft:laminating}).
 *
 * <pre>{@code
 * {
 *   "type": "latexcraft:laminating",
 *   "base": "latexcraft:molten_foundry_tempered_plate",
 *   "layer": "latexcraft:vulcanized_rubber",
 *   "fluid_amount": 0,                            // optional liquid latex bonding adhesive mB
 *   "result": { "id": "latexcraft:steel_laminator_armored_plate", "count": 2 },
 *   "pressing_time": 160,                         // optional (default 160)
 *   "experience": 0.9,                            // optional (default 0.7)
 *   "group": ""                                   // optional
 * }
 * }</pre>
 */
public final class LaminatingRecipe implements Recipe<LaminatingRecipeInput> {
    public static final MapCodec<LaminatingRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.fieldOf("base").forGetter(LaminatingRecipe::base),
            Ingredient.CODEC.fieldOf("layer").forGetter(LaminatingRecipe::layer),
            Codec.INT.optionalFieldOf("fluid_amount", 0).forGetter(LaminatingRecipe::fluidAmount),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(LaminatingRecipe::result),
            Codec.INT.optionalFieldOf("pressing_time", SteelLaminatorLogic.DEFAULT_PRESS_TIME).forGetter(LaminatingRecipe::pressingTime),
            Codec.FLOAT.optionalFieldOf("experience", 0.7F).forGetter(LaminatingRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(LaminatingRecipe::group)
    ).apply(instance, LaminatingRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, LaminatingRecipe> STREAM_CODEC = StreamCodec.of(
            LaminatingRecipe::toNetwork,
            LaminatingRecipe::fromNetwork
    );

    private final Ingredient base;
    private final Ingredient layer;
    private final int fluidAmount;
    private final ItemStackTemplate result;
    private final int pressingTime;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public LaminatingRecipe(
            Ingredient base,
            Ingredient layer,
            int fluidAmount,
            ItemStackTemplate result,
            int pressingTime,
            float experience,
            String group
    ) {
        this.base = base;
        this.layer = layer;
        this.fluidAmount = SteelLaminatorLogic.clampFluid(fluidAmount, SteelLaminatorLogic.TANK_CAPACITY_MB);
        this.result = result;
        this.pressingTime = SteelLaminatorLogic.clampPressTime(pressingTime);
        this.experience = SteelLaminatorLogic.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<LaminatingRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, LaminatingRecipe recipe) {
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.base);
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.layer);
        buf.writeVarInt(recipe.fluidAmount);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeVarInt(recipe.pressingTime);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static LaminatingRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Ingredient base = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Ingredient layer = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        int fluidAmount = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        int pressingTime = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new LaminatingRecipe(base, layer, fluidAmount, result, pressingTime, experience, group);
    }

    public Ingredient base() {
        return base;
    }

    public Ingredient layer() {
        return layer;
    }

    public int fluidAmount() {
        return fluidAmount;
    }

    public ItemStackTemplate result() {
        return result;
    }

    public int pressingTime() {
        return pressingTime;
    }

    public float experience() {
        return experience;
    }

    @Override
    public boolean matches(LaminatingRecipeInput input, Level level) {
        if (fluidAmount > 0) {
            if (input.bondingFluid().isEmpty()
                    || input.bondingFluid().getAmount() < fluidAmount
                    || !IndustrialForegoingCompat.isLatexFluid(input.bondingFluid())) {
                return false;
            }
        }
        ItemStack s0 = input.base();
        ItemStack s1 = input.layer();
        return (base.test(s0) && layer.test(s1)) || (base.test(s1) && layer.test(s0));
    }

    @Override
    public ItemStack assemble(LaminatingRecipeInput input) {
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
    public RecipeSerializer<? extends Recipe<LaminatingRecipeInput>> getSerializer() {
        return ModFoundryLaminatorV3.LAMINATING_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<LaminatingRecipeInput>> getType() {
        return ModFoundryLaminatorV3.LAMINATING_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            placementInfo = PlacementInfo.createFromOptionals(List.of(Optional.of(base), Optional.of(layer)));
        }
        return placementInfo;
    }

    @Override
    public RecipeBookCategory recipeBookCategory() {
        return RecipeBookCategories.FURNACE_MISC;
    }
}
