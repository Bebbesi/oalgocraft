package com.latexcraft.v3.machine.synthesis;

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
 * Data-driven recipe for the Latex-Steel Infusion Chamber ({@code latexcraft:latex_infusion}).
 *
 * <pre>{@code
 * {
 *   "type": "latexcraft:latex_infusion",
 *   "base": "latexcraft:infusion_chamber_weapon_blank",
 *   "core": "latexcraft:sovereign_abyssal_crown",
 *   "catalyst": "latexcraft:infusion_chamber_aether_core", // optional
 *   "fluid_amount": 2000,                                  // mB of pressurized liquid latex
 *   "min_pressure": 600,                                   // optional min chamber pressure (0..1000 kPa)
 *   "result": { "id": "latexcraft:sovereign_abyssal_whip", "count": 1 },
 *   "processing_time": 360,
 *   "experience": 2.0,
 *   "group": "latex_infusion_weapons"
 * }
 * }</pre>
 */
public final class LatexInfusionRecipe implements Recipe<LatexInfusionRecipeInput> {
    public static final MapCodec<LatexInfusionRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.fieldOf("base").forGetter(LatexInfusionRecipe::base),
            Ingredient.CODEC.fieldOf("core").forGetter(LatexInfusionRecipe::core),
            Ingredient.CODEC.optionalFieldOf("catalyst").forGetter(LatexInfusionRecipe::catalyst),
            Codec.INT.optionalFieldOf("fluid_amount", 500).forGetter(LatexInfusionRecipe::fluidAmount),
            Codec.INT.optionalFieldOf("min_pressure", 0).forGetter(LatexInfusionRecipe::minPressure),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(LatexInfusionRecipe::result),
            Codec.INT.optionalFieldOf("processing_time", InfusionChamberLogic.DEFAULT_PROCESSING_TIME)
                    .forGetter(LatexInfusionRecipe::processingTime),
            Codec.FLOAT.optionalFieldOf("experience", 1.0F).forGetter(LatexInfusionRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(LatexInfusionRecipe::group)
    ).apply(instance, LatexInfusionRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, LatexInfusionRecipe> STREAM_CODEC = StreamCodec.of(
            LatexInfusionRecipe::toNetwork,
            LatexInfusionRecipe::fromNetwork
    );

    private final Ingredient base;
    private final Ingredient core;
    private final Optional<Ingredient> catalyst;
    private final int fluidAmount;
    private final int minPressure;
    private final ItemStackTemplate result;
    private final int processingTime;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public LatexInfusionRecipe(
            Ingredient base,
            Ingredient core,
            Optional<Ingredient> catalyst,
            int fluidAmount,
            int minPressure,
            ItemStackTemplate result,
            int processingTime,
            float experience,
            String group
    ) {
        this.base = base;
        this.core = core;
        this.catalyst = catalyst == null ? Optional.empty() : catalyst;
        this.fluidAmount = SynthesisMath.clampFluid(fluidAmount, InfusionChamberLogic.TANK_CAPACITY_MB);
        this.minPressure = SynthesisMath.clampPressure(minPressure, InfusionChamberLogic.MAX_PRESSURE_KPA);
        this.result = result;
        this.processingTime = SynthesisMath.clampTicks(processingTime, InfusionChamberLogic.DEFAULT_PROCESSING_TIME);
        this.experience = SynthesisMath.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<LatexInfusionRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, LatexInfusionRecipe recipe) {
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.base);
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.core);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.catalyst);
        buf.writeVarInt(recipe.fluidAmount);
        buf.writeVarInt(recipe.minPressure);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeVarInt(recipe.processingTime);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static LatexInfusionRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Ingredient base = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Ingredient core = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> catalyst = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        int fluidAmount = buf.readVarInt();
        int minPressure = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        int processingTime = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new LatexInfusionRecipe(
                base, core, catalyst, fluidAmount, minPressure, result,
                processingTime, experience, group
        );
    }

    public Ingredient base() {
        return base;
    }

    public Ingredient core() {
        return core;
    }

    public Optional<Ingredient> catalyst() {
        return catalyst;
    }

    public int fluidAmount() {
        return fluidAmount;
    }

    public int minPressure() {
        return minPressure;
    }

    public ItemStackTemplate result() {
        return result;
    }

    public int processingTime() {
        return processingTime;
    }

    public float experience() {
        return experience;
    }

    @Override
    public boolean matches(LatexInfusionRecipeInput input, Level level) {
        if (fluidAmount > 0) {
            if (input.fluid().isEmpty()
                    || input.fluid().getAmount() < fluidAmount
                    || !IndustrialForegoingCompat.isLatexFluid(input.fluid())) {
                return false;
            }
        }
        if (!base.test(input.base()) || !core.test(input.core())) {
            return false;
        }
        if (catalyst.isPresent()) {
            return catalyst.get().test(input.catalyst());
        }
        return input.catalyst().isEmpty();
    }

    /** True when the chamber currently meets this recipe's pressurization threshold. */
    public boolean meetsPressure(int chamberPressureKpa) {
        return chamberPressureKpa >= minPressure;
    }

    @Override
    public ItemStack assemble(LatexInfusionRecipeInput input) {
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
    public RecipeSerializer<? extends Recipe<LatexInfusionRecipeInput>> getSerializer() {
        return ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<LatexInfusionRecipeInput>> getType() {
        return ModSynthesisMachinesV3.LATEX_INFUSION_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            List<Optional<Ingredient>> slots = new ArrayList<>(3);
            slots.add(Optional.of(base));
            slots.add(Optional.of(core));
            if (catalyst.isPresent()) {
                slots.add(catalyst);
            }
            placementInfo = PlacementInfo.createFromOptionals(slots);
        }
        return placementInfo;
    }

    @Override
    public RecipeBookCategory recipeBookCategory() {
        return RecipeBookCategories.FURNACE_MISC;
    }
}
