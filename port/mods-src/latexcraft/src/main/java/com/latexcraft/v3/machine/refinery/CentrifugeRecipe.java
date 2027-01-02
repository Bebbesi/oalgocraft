package com.latexcraft.v3.machine.refinery;

import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.List;
import java.util.Optional;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.resources.Identifier;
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
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.neoforged.neoforge.fluids.FluidStack;
import org.jspecify.annotations.Nullable;

/**
 * Data-driven centrifugal refining &amp; separation recipe ({@code latexcraft:centrifuging}).
 *
 * <p>Supports ore-doubling solid inputs (1 raw ore -&gt; 2 dusts + optional chance byproduct),
 * fluid-only separation (liquid latex/goo -&gt; purified elastomers + pigment + output fluid), and
 * hybrid solid+fluid washes.
 */
public final class CentrifugeRecipe implements Recipe<CentrifugeRecipeInput> {
    public static final MapCodec<CentrifugeRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.optionalFieldOf("input").forGetter(CentrifugeRecipe::input),
            Codec.INT.optionalFieldOf("input_count", 1).forGetter(CentrifugeRecipe::inputCount),
            Codec.STRING.optionalFieldOf("input_fluid", "").forGetter(CentrifugeRecipe::inputFluid),
            Codec.INT.optionalFieldOf("input_fluid_amount", 0).forGetter(CentrifugeRecipe::inputFluidAmount),
            ItemStackTemplate.CODEC.fieldOf("primary_output").forGetter(CentrifugeRecipe::primaryOutput),
            ItemStackTemplate.CODEC.optionalFieldOf("byproduct_output").forGetter(CentrifugeRecipe::byproductOutput),
            Codec.FLOAT.optionalFieldOf("byproduct_chance", 1.0F).forGetter(CentrifugeRecipe::byproductChance),
            Codec.STRING.optionalFieldOf("output_fluid", "").forGetter(CentrifugeRecipe::outputFluid),
            Codec.INT.optionalFieldOf("output_fluid_amount", 0).forGetter(CentrifugeRecipe::outputFluidAmount),
            Codec.INT.optionalFieldOf("process_time", PolymerCentrifugeLogic.DEFAULT_PROCESS_TIME)
                    .forGetter(CentrifugeRecipe::processTime),
            Codec.INT.optionalFieldOf("fe_per_tick", PolymerCentrifugeLogic.DEFAULT_FE_PER_TICK)
                    .forGetter(CentrifugeRecipe::fePerTick),
            Codec.FLOAT.optionalFieldOf("experience", 0.45F).forGetter(CentrifugeRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(CentrifugeRecipe::group)
    ).apply(instance, CentrifugeRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, CentrifugeRecipe> STREAM_CODEC = StreamCodec.of(
            CentrifugeRecipe::toNetwork,
            CentrifugeRecipe::fromNetwork
    );

    private final Optional<Ingredient> input;
    private final int inputCount;
    private final String inputFluid;
    private final int inputFluidAmount;
    private final ItemStackTemplate primaryOutput;
    private final Optional<ItemStackTemplate> byproductOutput;
    private final float byproductChance;
    private final String outputFluid;
    private final int outputFluidAmount;
    private final int processTime;
    private final int fePerTick;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public CentrifugeRecipe(
            Optional<Ingredient> input,
            int inputCount,
            String inputFluid,
            int inputFluidAmount,
            ItemStackTemplate primaryOutput,
            Optional<ItemStackTemplate> byproductOutput,
            float byproductChance,
            String outputFluid,
            int outputFluidAmount,
            int processTime,
            int fePerTick,
            float experience,
            String group
    ) {
        this.input = input == null ? Optional.empty() : input;
        this.inputCount = PolymerCentrifugeLogic.clampInputCount(inputCount);
        this.inputFluid = inputFluid == null ? "" : inputFluid.trim();
        this.inputFluidAmount = Math.max(0, Math.min(inputFluidAmount, PolymerCentrifugeLogic.INPUT_TANK_CAPACITY_MB));
        this.primaryOutput = primaryOutput;
        this.byproductOutput = byproductOutput == null ? Optional.empty() : byproductOutput;
        this.byproductChance = PolymerCentrifugeLogic.clampChance(byproductChance);
        this.outputFluid = outputFluid == null ? "" : outputFluid.trim();
        this.outputFluidAmount = Math.max(0, Math.min(outputFluidAmount, PolymerCentrifugeLogic.OUTPUT_TANK_CAPACITY_MB));
        this.processTime = PolymerCentrifugeLogic.clampProcessTime(processTime);
        this.fePerTick = PolymerCentrifugeLogic.clampFePerTick(fePerTick);
        this.experience = PolymerCentrifugeLogic.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<CentrifugeRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, CentrifugeRecipe recipe) {
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.input);
        buf.writeVarInt(recipe.inputCount);
        buf.writeUtf(recipe.inputFluid);
        buf.writeVarInt(recipe.inputFluidAmount);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.primaryOutput);
        buf.writeBoolean(recipe.byproductOutput.isPresent());
        if (recipe.byproductOutput.isPresent()) {
            ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.byproductOutput.get());
        }
        buf.writeFloat(recipe.byproductChance);
        buf.writeUtf(recipe.outputFluid);
        buf.writeVarInt(recipe.outputFluidAmount);
        buf.writeVarInt(recipe.processTime);
        buf.writeVarInt(recipe.fePerTick);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static CentrifugeRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Optional<Ingredient> input = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        int inputCount = buf.readVarInt();
        String inputFluid = buf.readUtf();
        int inputFluidAmount = buf.readVarInt();
        ItemStackTemplate primaryOutput = ItemStackTemplate.STREAM_CODEC.decode(buf);
        Optional<ItemStackTemplate> byproductOutput = buf.readBoolean()
                ? Optional.of(ItemStackTemplate.STREAM_CODEC.decode(buf))
                : Optional.empty();
        float byproductChance = buf.readFloat();
        String outputFluid = buf.readUtf();
        int outputFluidAmount = buf.readVarInt();
        int processTime = buf.readVarInt();
        int fePerTick = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new CentrifugeRecipe(
                input,
                inputCount,
                inputFluid,
                inputFluidAmount,
                primaryOutput,
                byproductOutput,
                byproductChance,
                outputFluid,
                outputFluidAmount,
                processTime,
                fePerTick,
                experience,
                group
        );
    }

    public Optional<Ingredient> input() {
        return input;
    }

    public int inputCount() {
        return inputCount;
    }

    public String inputFluid() {
        return inputFluid;
    }

    public int inputFluidAmount() {
        return inputFluidAmount;
    }

    public ItemStackTemplate primaryOutput() {
        return primaryOutput;
    }

    public Optional<ItemStackTemplate> byproductOutput() {
        return byproductOutput;
    }

    public float byproductChance() {
        return byproductChance;
    }

    public String outputFluid() {
        return outputFluid;
    }

    public int outputFluidAmount() {
        return outputFluidAmount;
    }

    public int processTime() {
        return processTime;
    }

    public int fePerTick() {
        return fePerTick;
    }

    public float experience() {
        return experience;
    }

    public Optional<Fluid> resolveOutputFluid() {
        if (outputFluid.isEmpty() || outputFluidAmount <= 0) {
            return Optional.empty();
        }
        Identifier parsed = Identifier.tryParse(outputFluid);
        if (parsed == null) {
            return Optional.empty();
        }
        return BuiltInRegistries.FLUID.getOptional(parsed).filter(f -> f != Fluids.EMPTY);
    }

    @Override
    public boolean matches(CentrifugeRecipeInput recipeInput, Level level) {
        if (inputFluidAmount > 0) {
            FluidStack tankFluid = recipeInput.inputFluid();
            if (tankFluid.isEmpty() || tankFluid.getAmount() < inputFluidAmount) {
                return false;
            }
            Fluid fluid = tankFluid.getFluid();
            String fluidId = BuiltInRegistries.FLUID.getKey(fluid).toString();
            boolean isTaggedLatex = IndustrialForegoingCompat.isLatexFluid(fluid);
            int kind = RefineryIds.classifyFluidId(fluidId, isTaggedLatex);
            if (!RefineryIds.matchesFluidSpec(inputFluid, fluidId, kind, isTaggedLatex)) {
                return false;
            }
        }

        if (input.isPresent()) {
            ItemStack stack = recipeInput.item();
            return !stack.isEmpty() && stack.getCount() >= inputCount && input.get().test(stack);
        } else {
            return recipeInput.item().isEmpty();
        }
    }

    @Override
    public ItemStack assemble(CentrifugeRecipeInput recipeInput) {
        return primaryOutput.create();
    }

    public ItemStack assembleByproduct() {
        return byproductOutput.map(ItemStackTemplate::create).orElse(ItemStack.EMPTY);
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
    public RecipeSerializer<? extends Recipe<CentrifugeRecipeInput>> getSerializer() {
        return RefineryMachinesV3.CENTRIFUGING_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<CentrifugeRecipeInput>> getType() {
        return RefineryMachinesV3.CENTRIFUGING_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            placementInfo = input.isPresent()
                    ? PlacementInfo.createFromOptionals(List.of(input))
                    : PlacementInfo.NOT_PLACEABLE;
        }
        return placementInfo;
    }

    @Override
    public RecipeBookCategory recipeBookCategory() {
        return RecipeBookCategories.FURNACE_MISC;
    }
}
