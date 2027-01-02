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
 * Data-driven extrusion recipe for the V3 High-Pressure Polymer Extruder ({@code latexcraft:extruding}).
 *
 * <p>Extrudes polymer feedstock + optional metal/alloy reinforcement core under hydraulic pressure
 * ({@code min_pressure} in bar) into cables, armored tubing, elastic bands, grates, and
 * weapon/armor components with optional trim/scrap byproducts.
 */
public final class PolymerExtruderRecipe implements Recipe<PolymerExtruderRecipeInput> {
    public static final MapCodec<PolymerExtruderRecipe> CODEC = RecordCodecBuilder.mapCodec(instance -> instance.group(
            Ingredient.CODEC.fieldOf("polymer").forGetter(PolymerExtruderRecipe::polymer),
            Ingredient.CODEC.optionalFieldOf("core").forGetter(PolymerExtruderRecipe::core),
            Codec.INT.optionalFieldOf("min_pressure", 0).forGetter(PolymerExtruderRecipe::minPressure),
            ItemStackTemplate.CODEC.fieldOf("result").forGetter(PolymerExtruderRecipe::result),
            ItemStackTemplate.CODEC.optionalFieldOf("byproduct").forGetter(PolymerExtruderRecipe::byproduct),
            Codec.FLOAT.optionalFieldOf("byproduct_chance", 0.0F).forGetter(PolymerExtruderRecipe::byproductChance),
            Codec.INT.optionalFieldOf("extrusion_time", PolymerExtruderLogic.DEFAULT_EXTRUSION_TIME)
                    .forGetter(PolymerExtruderRecipe::extrusionTime),
            Codec.INT.optionalFieldOf("fe_per_tick", PolymerExtruderLogic.DEFAULT_FE_PER_TICK)
                    .forGetter(PolymerExtruderRecipe::fePerTick),
            Codec.FLOAT.optionalFieldOf("experience", 0.45F).forGetter(PolymerExtruderRecipe::experience),
            Codec.STRING.optionalFieldOf("group", "").forGetter(PolymerExtruderRecipe::group)
    ).apply(instance, PolymerExtruderRecipe::new));

    public static final StreamCodec<RegistryFriendlyByteBuf, PolymerExtruderRecipe> STREAM_CODEC = StreamCodec.of(
            PolymerExtruderRecipe::toNetwork,
            PolymerExtruderRecipe::fromNetwork
    );

    private final Ingredient polymer;
    private final Optional<Ingredient> core;
    private final int minPressure;
    private final ItemStackTemplate result;
    private final Optional<ItemStackTemplate> byproduct;
    private final float byproductChance;
    private final int extrusionTime;
    private final int fePerTick;
    private final float experience;
    private final String group;
    private @Nullable PlacementInfo placementInfo;

    public PolymerExtruderRecipe(
            Ingredient polymer,
            Optional<Ingredient> core,
            int minPressure,
            ItemStackTemplate result,
            Optional<ItemStackTemplate> byproduct,
            float byproductChance,
            int extrusionTime,
            int fePerTick,
            float experience,
            String group
    ) {
        this.polymer = polymer;
        this.core = core;
        this.minPressure = PolymerExtruderLogic.clampPressure(minPressure);
        this.result = result;
        this.byproduct = byproduct;
        this.byproductChance = PolymerExtruderLogic.clampChance(byproductChance);
        this.extrusionTime = PolymerExtruderLogic.clampExtrusionTime(extrusionTime);
        this.fePerTick = PolymerExtruderLogic.clampFePerTick(fePerTick);
        this.experience = PolymerExtruderLogic.sanitizeExperience(experience);
        this.group = group == null ? "" : group;
    }

    public static RecipeSerializer<PolymerExtruderRecipe> createSerializer() {
        return new RecipeSerializer<>(CODEC, STREAM_CODEC);
    }

    private static void toNetwork(RegistryFriendlyByteBuf buf, PolymerExtruderRecipe recipe) {
        Ingredient.CONTENTS_STREAM_CODEC.encode(buf, recipe.polymer);
        Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.encode(buf, recipe.core);
        buf.writeVarInt(recipe.minPressure);
        ItemStackTemplate.STREAM_CODEC.encode(buf, recipe.result);
        buf.writeBoolean(recipe.byproduct.isPresent());
        recipe.byproduct.ifPresent(bp -> ItemStackTemplate.STREAM_CODEC.encode(buf, bp));
        buf.writeFloat(recipe.byproductChance);
        buf.writeVarInt(recipe.extrusionTime);
        buf.writeVarInt(recipe.fePerTick);
        buf.writeFloat(recipe.experience);
        buf.writeUtf(recipe.group);
    }

    private static PolymerExtruderRecipe fromNetwork(RegistryFriendlyByteBuf buf) {
        Ingredient polymer = Ingredient.CONTENTS_STREAM_CODEC.decode(buf);
        Optional<Ingredient> core = Ingredient.OPTIONAL_CONTENTS_STREAM_CODEC.decode(buf);
        int minPressure = buf.readVarInt();
        ItemStackTemplate result = ItemStackTemplate.STREAM_CODEC.decode(buf);
        Optional<ItemStackTemplate> byproduct = buf.readBoolean()
                ? Optional.of(ItemStackTemplate.STREAM_CODEC.decode(buf))
                : Optional.empty();
        float byproductChance = buf.readFloat();
        int extrusionTime = buf.readVarInt();
        int fePerTick = buf.readVarInt();
        float experience = buf.readFloat();
        String group = buf.readUtf();
        return new PolymerExtruderRecipe(
                polymer, core, minPressure, result, byproduct, byproductChance,
                extrusionTime, fePerTick, experience, group
        );
    }

    public Ingredient polymer() {
        return polymer;
    }

    public Optional<Ingredient> core() {
        return core;
    }

    public int minPressure() {
        return minPressure;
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

    public int extrusionTime() {
        return extrusionTime;
    }

    public int fePerTick() {
        return fePerTick;
    }

    public float experience() {
        return experience;
    }

    public boolean meetsPressureRequirement(int currentPressure) {
        return currentPressure >= minPressure;
    }

    /**
     * Matches feedstock + optional core regardless of current hydraulic pressure so the extruder
     * knows to power up its hydraulic pump and pressurize to {@link #minPressure}.
     */
    @Override
    public boolean matches(PolymerExtruderRecipeInput input, Level level) {
        if (!polymer.test(input.polymer())) {
            return false;
        }
        if (core.isPresent()) {
            return core.get().test(input.core());
        }
        return input.core().isEmpty();
    }

    @Override
    public ItemStack assemble(PolymerExtruderRecipeInput input) {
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
    public RecipeSerializer<? extends Recipe<PolymerExtruderRecipeInput>> getSerializer() {
        return ModVulcanizerExtruderV3.EXTRUDING_SERIALIZER.get();
    }

    @Override
    public RecipeType<? extends Recipe<PolymerExtruderRecipeInput>> getType() {
        return ModVulcanizerExtruderV3.EXTRUDING_RECIPE_TYPE.get();
    }

    @Override
    public PlacementInfo placementInfo() {
        if (placementInfo == null) {
            List<Optional<Ingredient>> slots = new ArrayList<>(2);
            slots.add(Optional.of(polymer));
            if (core.isPresent()) {
                slots.add(core);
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
