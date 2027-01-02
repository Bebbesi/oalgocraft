package com.latexcraft.v3.machine.vulcanizer;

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
 * Data-driven curing recipe for the V3 Industrial Vulcanizer ({@code latexcraft:industrial_vulcanizing}).
 *
 * <p>Supports liquid latex, black/white latex, goo, and volcanic molten latex fluid inputs,
 * optional primary feedstock + catalyst slots, minimum chamber temperature ({@code min_heat}),
 * probabilistic secondary byproducts, configurable FE/t draw, and cooking duration.
 */
public final class IndustrialVulcanizerRecipe implements Recipe<IndustrialVulcanizerRecipeInput> {
    public static final MapCodec<IndustrialVulcanizerRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.optionalFieldOf("primary").forGetter(IndustrialVulcanizerRecipe::primary),
            Ingredient.CODEC.optionalFieldOf("catalyst").forGetter(IndustrialVulcanizerRecipe::catalyst),
            Codec.STRING.optionalFieldOf("fluid_kind", IndustrialVulcanizerLogic.FLUID_REQ_ANY_LATEX)
                    .forGetter(IndustrialVulcanizerRecipe::fluidKind),
            Codec.INT.optionalFieldOf("fluid_amount", 0).forGetter(IndustrialVulcanizerRecipe::fluidAmount),
            Codec.INT.optionalFieldOf("min_heat", 0).forGetter(IndustrialVulcanizerRecipe::minHeat),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(IndustrialVulcanizerRecipe::result),
            ItemStackTemplate.CODEC.optionalFieldOf("byproduct").forGetter(IndustrialVulcanizerRecipe::byproduct),
            Codec.FLOAT.optionalFieldOf("byproduct_chance", 0.0F).forGetter(IndustrialVulcanizerRecipe::byproductChance),
            Codec.INT.optionalFieldOf("cooking_time", IndustrialVulcanizerLogic.DEFAULT_COOK_TIME)
                    .forGetter(IndustrialVulcanizerRecipe::cookingTime),
            Codec.INT.optionalFieldOf("fe_per_tick", IndustrialVulcanizerLogic.DEFAULT_FE_PER_TICK)
                    .forGetter(IndustrialVulcanizerRecipe::fePerTick),
            Codec.FLOAT.optionalFieldOf("experience", 0.5F).forGetter(IndustrialVulcanizerRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(IndustrialVulcanizerRecipe::group)
    ).apply(instance, IndustrialVulcanizerRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, IndustrialVulcanizerRecipe> STREAM_CODEC = StreamCodec.of(
            IndustrialVulcanizerRecipe::toNetwork,
            IndustrialVulcanizerRecipe::fromNetwork
    );

    private final Optional<Ingredient> primary;
    private final Optional<Ingredient> catalyst;
    private final String fluidKind;
    private final int fluidAmount;
    private final int minHeat;
    private final ItemStackTemplate result;
    private final Optional<ItemStackTemplate> byproduct;
    private final float byproductChance;
    private final int cookingTime;
    private final int fePerTick;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public IndustrialVulcanizerRecipe(
            Optional<Ingredient> primary,
            Optional<Ingredient> catalyst,
            String fluidKind,
            int fluidAmount,
            int minHeat,
            ItemStackTemplate result,
            Optional<ItemStackTemplate> byproduct,
            float byproductChance,
            int cookingTime,
            int fePerTick,
            float experience,
            String group
    ) {
        this.primary = primary;
        this.catalyst = catalyst;
        this.fluidKind = IndustrialVulcanizerLogic.normalizeFluidRequirement(fluidKind);
        this.fluidAmount = IndustrialVulcanizerLogic.clampFluid(fluidAmount, IndustrialVulcanizerLogic.TANK_CAPACITY_MB);
        this.minHeat = Math.max(0, Math.min(minHeat, IndustrialVulcanizerLogic.MAX_HEAT));
        this.result = result;
        this.byproduct = byproduct;
        this.byproductChance = IndustrialVulcanizerLogic.clampChance(byproductChance);
        this.cookingTime = IndustrialVulcanizerLogic.clampCookTime(cookingTime);
        this.fePerTick = IndustrialVulcanizerLogic.clampFePerTick(fePerTick);
        this.experience = IndustrialVulcanizerLogic.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<IndustrialVulcanizerRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, IndustrialVulcanizerRecipe recipe) {
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.primary);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.catalyst);
        buf.writeUtf(recipe.fluidKind);
        buf.writeVarInt(recipe.fluidAmount);
        buf.writeVarInt(recipe.minHeat);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeBoolean(recipe.byproduct.isPresent());
        recipe.byproduct.ifPresent(bp -> ItemStackTemplate.STREAM_CODEC.encode(buf, bp));
        buf.writeFloat(recipe.byproductChance);
        buf.writeVarInt(recipe.cookingTime);
        buf.writeVarInt(recipe.fePerTick);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static IndustrialVulcanizerRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Optional<Ingredient> primary = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> catalyst = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        String fluidKind = buf.readUtf();
        int fluidAmount = buf.readVarInt();
        int minHeat = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        Optional<ItemStackTemplate> byproduct = buf.readBoolean()
                ? Optional.of(ItemStackTemplate.STREAM_CODEC.decode(buf))
                : Optional.empty();
        float byproductChance = buf.readFloat();
        int cookingTime = buf.readVarInt();
        int fePerTick = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new IndustrialVulcanizerRecipe(
                primary, catalyst, fluidKind, fluidAmount, minHeat,
                result, byproduct, byproductChance, cookingTime, fePerTick, experience, group
        );
    }

    public Optional<Ingredient> primary() {
        return primary;
    }

    public Optional<Ingredient> catalyst() {
        return catalyst;
    }

    public String fluidKind() {
        return fluidKind;
    }

    public int fluidAmount() {
        return fluidAmount;
    }

    public int minHeat() {
        return minHeat;
    }

    public ItemStackTemplate result() {
        return result;
    }

    public Optional<ItemStackTemplate> byproduct() {
        return byproduct;
    }

    public float byproductChance() {
        return byproductChance;
    }

    public int cookingTime() {
        return cookingTime;
    }

    public int fePerTick() {
        return fePerTick;
    }

    public float experience() {
        return experience;
    }

    /**
     * Checks whether the current chamber heat satisfies this recipe's curing temperature threshold.
     */
    public boolean meetsHeatRequirement(int currentHeat) {
        return currentHeat >= minHeat;
    }

    /**
     * Matches items and internal fluid (deliberately NOT rejecting on low heat so a cold autoclave
     * detects the queued recipe, ignites its heating coils, and begins curing once {@link #minHeat}
     * is reached).
     */
    @Override
    public boolean matches(IndustrialVulcanizerRecipeInput input, Level level) {
        if (fluidAmount > 0) {
            if (input.fluid().isEmpty()
                    || input.fluid().getAmount() < fluidAmount
                    || !IndustrialVulcanizerLogic.matchesFluidRequirement(fluidKind, input.fluidKind())) {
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
        }
        return input.catalyst().isEmpty();
    }

    @Override
    public ItemStack assemble(IndustrialVulcanizerRecipeInput input) {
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
    public RecipeSerializer<? extends Recipe<IndustrialVulcanizerRecipeInput>> getSerializer() {
        return ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<IndustrialVulcanizerRecipeInput>> getType() {
        return ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZING_RECIPE_TYPE.get();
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
