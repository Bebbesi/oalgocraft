package com.latexcraft.v3.machine.refinery;

import com.latexcraft.ModDataComponents;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.component.DyedItemColor;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeBookCategories;
import net.minecraft.world.item.crafting.RecipeBookCategory;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.item.equipment.trim.ArmorTrim;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.material.Fluid;
import net.neoforged.neoforge.fluids.FluidStack;
import org.jspecify.annotations.Nullable;

/**
 * Data-driven pressurized thermal infusion recipe ({@code latexcraft:autoclaving}).
 *
 * <p>Infuses armor, weapons, silicone-crystal cores, and boss reagents under controlled pressure
 * ({@code required_pressure} kPa) with molten black latex, bioluminescent liquid goo, or purified
 * liquid latex. When {@code preserve_components} is {@code true}, player enchantments, custom name,
 * repair cost, armor trim, and latex dye color are preserved from the primary input onto the
 * upgraded result.
 */
public final class AutoclaveRecipe implements Recipe<AutoclaveRecipeInput> {
    public static final MapCodec<AutoclaveRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.fieldOf("primary").forGetter(AutoclaveRecipe::primary),
            Ingredient.CODEC.optionalFieldOf("reagent").forGetter(AutoclaveRecipe::reagent),
            Codec.STRING.optionalFieldOf("fluid_type", RefineryIds.SPEC_ANY_LATEX).forGetter(AutoclaveRecipe::fluidType),
            Codec.INT.optionalFieldOf("fluid_amount", 500).forGetter(AutoclaveRecipe::fluidAmount),
            Codec.INT.optionalFieldOf("required_pressure", CuringAutoclaveLogic.DEFAULT_REQUIRED_PRESSURE_KPA)
                    .forGetter(AutoclaveRecipe::requiredPressure),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(AutoclaveRecipe::result),
            Codec.INT.optionalFieldOf("curing_time", CuringAutoclaveLogic.DEFAULT_CURING_TIME)
                    .forGetter(AutoclaveRecipe::curingTime),
            Codec.INT.optionalFieldOf("fe_per_tick", CuringAutoclaveLogic.DEFAULT_FE_PER_TICK)
                    .forGetter(AutoclaveRecipe::fePerTick),
            Codec.FLOAT.optionalFieldOf("experience", 0.85F).forGetter(AutoclaveRecipe::experience),
            Codec.BOOL.optionalFieldOf("preserve_components", false).forGetter(AutoclaveRecipe::preserveComponents),
            Codec.STRING.optionalFieldOf("group", "").forGetter(AutoclaveRecipe::group)
    ).apply(instance, AutoclaveRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, AutoclaveRecipe> STREAM_CODEC = StreamCodec.of(
            AutoclaveRecipe::toNetwork,
            AutoclaveRecipe::fromNetwork
    );

    private final Ingredient primary;
    private final Optional<Ingredient> reagent;
    private final String fluidType;
    private final int fluidAmount;
    private final int requiredPressure;
    private final ItemStackTemplate result;
    private final int curingTime;
    private final int fePerTick;
    private final float experience;
    private final boolean preserveComponents;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public AutoclaveRecipe(
            Ingredient primary,
            Optional<Ingredient> reagent,
            String fluidType,
            int fluidAmount,
            int requiredPressure,
            ItemStackTemplate result,
            int curingTime,
            int fePerTick,
            float experience,
            boolean preserveComponents,
            String group
    ) {
        this.primary = primary;
        this.reagent = reagent == null ? Optional.empty() : reagent;
        this.fluidType = fluidType == null ? "" : fluidType.trim();
        this.fluidAmount = CuringAutoclaveLogic.clampFluid(fluidAmount);
        this.requiredPressure = CuringAutoclaveLogic.clampPressure(requiredPressure);
        this.result = result;
        this.curingTime = CuringAutoclaveLogic.clampCuringTime(curingTime);
        this.fePerTick = CuringAutoclaveLogic.clampFePerTick(fePerTick);
        this.experience = CuringAutoclaveLogic.sanitizeExperience(experience);
        this.preserveComponents = preserveComponents;
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<AutoclaveRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, AutoclaveRecipe recipe) {
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.primary);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.reagent);
        buf.writeUtf(recipe.fluidType);
        buf.writeVarInt(recipe.fluidAmount);
        buf.writeVarInt(recipe.requiredPressure);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeVarInt(recipe.curingTime);
        buf.writeVarInt(recipe.fePerTick);
        buf.writeFloat(recipe.experience);
        buf.writeBoolean(recipe.preserveComponents);
        buf.writeUtf(recipe.group);
    }

    private static AutoclaveRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Ingredient primary = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> reagent = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        String fluidType = buf.readUtf();
        int fluidAmount = buf.readVarInt();
        int requiredPressure = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        int curingTime = buf.readVarInt();
        int fePerTick = buf.readVarInt();
        float experience = buf.readFloat();
        boolean preserveComponents = buf.readBoolean();
        String group = buf.readUtf();
        return new AutoclaveRecipe(
                primary,
                reagent,
                fluidType,
                fluidAmount,
                requiredPressure,
                result,
                curingTime,
                fePerTick,
                experience,
                preserveComponents,
                group
        );
    }

    public Ingredient primary() {
        return primary;
    }

    public Optional<Ingredient> reagent() {
        return reagent;
    }

    public String fluidType() {
        return fluidType;
    }

    public int fluidAmount() {
        return fluidAmount;
    }

    public int requiredPressure() {
        return requiredPressure;
    }

    public ItemStackTemplate result() {
        return result;
    }

    public int curingTime() {
        return curingTime;
    }

    public int fePerTick() {
        return fePerTick;
    }

    public float experience() {
        return experience;
    }

    public boolean preserveComponents() {
        return preserveComponents;
    }

    @Override
    public boolean matches(AutoclaveRecipeInput input, Level level) {
        if (input.primary().isEmpty() || !primary.test(input.primary())) {
            return false;
        }
        if (reagent.isPresent()) {
            if (input.reagent().isEmpty() || !reagent.get().test(input.reagent())) {
                return false;
            }
        } else if (!input.reagent().isEmpty()) {
            return false;
        }

        if (fluidAmount > 0) {
            FluidStack tankFluid = input.fluid();
            if (tankFluid.isEmpty() || tankFluid.getAmount() < fluidAmount) {
                return false;
            }
            Fluid fluid = tankFluid.getFluid();
            String fluidId = BuiltInRegistries.FLUID.getKey(fluid).toString();
            boolean isTaggedLatex = IndustrialForegoingCompat.isLatexFluid(fluid);
            int kind = RefineryIds.classifyFluidId(fluidId, isTaggedLatex);
            if (!RefineryIds.matchesFluidSpec(fluidType, fluidId, kind, isTaggedLatex)) {
                return false;
            }
        }

        return true;
    }

    @Override
    public ItemStack assemble(AutoclaveRecipeInput input) {
        ItemStack out = result.create();
        if (preserveComponents && !input.primary().isEmpty() && !out.isEmpty()) {
            copyPreservedComponents(input.primary(), out);
        }
        return out;
    }

    /**
     * Copies player enchantments, custom name, repair cost, armor trim, and latex dye color onto
     * the upgraded output stack without leaking incompatible components.
     */
    public static void copyPreservedComponents(ItemStack source, ItemStack target) {
        ItemEnchantments enchantments = source.get(DataComponents.ENCHANTMENTS);
        if (enchantments != null && !enchantments.isEmpty()) {
            target.set(DataComponents.ENCHANTMENTS, enchantments);
        }
        Component customName = source.get(DataComponents.CUSTOM_NAME);
        if (customName != null) {
            target.set(DataComponents.CUSTOM_NAME, customName);
        }
        Integer repairCost = source.get(DataComponents.REPAIR_COST);
        if (repairCost != null && repairCost > 0) {
            target.set(DataComponents.REPAIR_COST, repairCost);
        }
        ArmorTrim trim = source.get(DataComponents.TRIM);
        if (trim != null) {
            target.set(DataComponents.TRIM, trim);
        }
        DyedItemColor dyed = source.get(DataComponents.DYED_COLOR);
        if (dyed != null) {
            target.set(DataComponents.DYED_COLOR, dyed);
        }
        if (ModDataComponents.LATEX_COLOR.isBound()) {
            Integer latexColor = source.get(ModDataComponents.LATEX_COLOR.get());
            if (latexColor != null) {
                target.set(ModDataComponents.LATEX_COLOR.get(), latexColor);
            }
        }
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
    public RecipeSerializer<? extends Recipe<AutoclaveRecipeInput>> getSerializer() {
        return RefineryMachinesV3.AUTOCLAVING_RECIPE_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<AutoclaveRecipeInput>> getType() {
        return RefineryMachinesV3.AUTOCLAVING_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            List<Optional<Ingredient>> slots = new ArrayList<>(2);
            slots.add(Optional.of(primary));
            if (reagent.isPresent()) {
                slots.add(reagent);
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
