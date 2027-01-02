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
 * Data-driven recipe for the Bioluminescent Resin Synthesizer ({@code latexcraft:bio_synthesis}).
 *
 * <pre>{@code
 * {
 *   "type": "latexcraft:bio_synthesis",
 *   "primary": "latexcraft:abyssal_kelp_frond",
 *   "secondary": "minecraft:glow_ink_sac",        // optional
 *   "fluid_amount": 250,                          // mB of liquid latex
 *   "result": { "id": "latexcraft:bio_synthesizer_gel", "count": 2 },
 *   "byproduct": { "id": "latexcraft:bio_synthesizer_gel", "count": 1 }, // optional
 *   "byproduct_chance": 0.25,                     // optional (0..1)
 *   "processing_time": 160,                       // optional (default 180)
 *   "experience": 0.45,                           // optional
 *   "group": "bio_synthesizer_gel"                // optional
 * }
 * }</pre>
 */
public final class BioSynthesisRecipe implements Recipe<BioSynthesisRecipeInput> {
    public static final MapCodec<BioSynthesisRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.fieldOf("primary").forGetter(BioSynthesisRecipe::primary),
            Ingredient.CODEC.optionalFieldOf("secondary").forGetter(BioSynthesisRecipe::secondary),
            Codec.INT.optionalFieldOf("fluid_amount", 250).forGetter(BioSynthesisRecipe::fluidAmount),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(BioSynthesisRecipe::result),
            ItemStackTemplate.CODEC.optionalFieldOf("byproduct").forGetter(BioSynthesisRecipe::byproduct),
            Codec.FLOAT.optionalFieldOf("byproduct_chance", 0.0F).forGetter(BioSynthesisRecipe::byproductChance),
            Codec.INT.optionalFieldOf("processing_time", BioSynthesizerLogic.DEFAULT_PROCESSING_TIME)
                    .forGetter(BioSynthesisRecipe::processingTime),
            Codec.FLOAT.optionalFieldOf("experience", 0.45F).forGetter(BioSynthesisRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(BioSynthesisRecipe::group)
    ).apply(instance, BioSynthesisRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, BioSynthesisRecipe> STREAM_CODEC = StreamCodec.of(
            BioSynthesisRecipe::toNetwork,
            BioSynthesisRecipe::fromNetwork
    );

    private final Ingredient primary;
    private final Optional<Ingredient> secondary;
    private final int fluidAmount;
    private final ItemStackTemplate result;
    private final Optional<ItemStackTemplate> byproduct;
    private final float byproductChance;
    private final int processingTime;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public BioSynthesisRecipe(
            Ingredient primary,
            Optional<Ingredient> secondary,
            int fluidAmount,
            ItemStackTemplate result,
            Optional<ItemStackTemplate> byproduct,
            float byproductChance,
            int processingTime,
            float experience,
            String group
    ) {
        this.primary = primary;
        this.secondary = secondary == null ? Optional.empty() : secondary;
        this.fluidAmount = SynthesisMath.clampFluid(fluidAmount, BioSynthesizerLogic.TANK_CAPACITY_MB);
        this.result = result;
        this.byproduct = byproduct == null ? Optional.empty() : byproduct;
        this.byproductChance = this.byproduct.isPresent() ? SynthesisMath.sanitizeChance(byproductChance) : 0.0F;
        this.processingTime = SynthesisMath.clampTicks(processingTime, BioSynthesizerLogic.DEFAULT_PROCESSING_TIME);
        this.experience = SynthesisMath.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<BioSynthesisRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, BioSynthesisRecipe recipe) {
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.primary);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.secondary);
        buf.writeVarInt(recipe.fluidAmount);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeBoolean(recipe.byproduct.isPresent());
        if (recipe.byproduct.isPresent()) {
            ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.byproduct.get());
        }
        buf.writeFloat(recipe.byproductChance);
        buf.writeVarInt(recipe.processingTime);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static BioSynthesisRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Ingredient primary = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> secondary = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        int fluidAmount = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        Optional<ItemStackTemplate> byproduct = buf.readBoolean()
                ? Optional.of(ItemStackTemplate.STREAM_CODEC.decode(buf))
                : Optional.empty();
        float byproductChance = buf.readFloat();
        int processingTime = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new BioSynthesisRecipe(
                primary, secondary, fluidAmount, result, byproduct, byproductChance,
                processingTime, experience, group
        );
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

    public Optional<ItemStackTemplate> byproduct() {
        return byproduct;
    }

    public float byproductChance() {
        return byproductChance;
    }

    public int processingTime() {
        return processingTime;
    }

    public float experience() {
        return experience;
    }

    @Override
    public boolean matches(BioSynthesisRecipeInput input, Level level) {
        if (fluidAmount > 0) {
            if (input.fluid().isEmpty()
                    || input.fluid().getAmount() < fluidAmount
                    || !IndustrialForegoingCompat.isLatexFluid(input.fluid())) {
                return false;
            }
        }
        if (!primary.test(input.primary())) {
            return false;
        }
        if (secondary.isPresent()) {
            return secondary.get().test(input.secondary());
        }
        return input.secondary().isEmpty();
    }

    @Override
    public ItemStack assemble(BioSynthesisRecipeInput input) {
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
    public RecipeSerializer<? extends Recipe<BioSynthesisRecipeInput>> getSerializer() {
        return ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<BioSynthesisRecipeInput>> getType() {
        return ModSynthesisMachinesV3.BIO_SYNTHESIS_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            List<Optional<Ingredient>> slots = new ArrayList<>(2);
            slots.add(Optional.of(primary));
            if (secondary.isPresent()) {
                slots.add(secondary);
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
