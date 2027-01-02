package com.latexcraft.fluid;

import com.latexcraft.ModIds;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FogType;
import net.minecraft.world.level.pathfinder.PathType;
import net.neoforged.neoforge.common.SoundActions;

/**
 * Physical, tint, fog, sound, and viscosity property specification for Liquid Latex.
 *
 * <p><strong>NeoForge 26.4 Note:</strong> NeoForge 26.4 removed {@code FluidType} and
 * {@code NeoForgeRegistries.FLUID_TYPES}, folding fluid traits directly into
 * {@link Fluid.Properties} ({@code FluidPropertiesExtension}) and client visuals into
 * {@code IClientFluidExtensions} / {@code RegisterFluidModelsEvent} (see
 * {@link com.latexcraft.fluid.client.LiquidLatexFluidClient}). This class preserves the canonical property contract and pure
 * visual/physics constants cleanly for both runtime and unit tests.
 */
public final class LiquidLatexFluidType {
    /** Creamy off-white ARGB tint ({@code #FFF4F1E8}) for liquid latex rendering & drip particles. */
    public static final int CREAMY_TINT_ARGB = 0xFFF4F1E8;

    /** RGB portion of {@link #CREAMY_TINT_ARGB} for {@link DustParticleOptions}. */
    public static final int CREAMY_TINT_RGB = CREAMY_TINT_ARGB & 0x00FFFFFF;

    /** Normalized RGBA fog color components when submerged in liquid latex. */
    public static final float FOG_RED = 0.957f;
    public static final float FOG_GREEN = 0.945f;
    public static final float FOG_BLUE = 0.910f;
    public static final float FOG_ALPHA = 1.0f;

    /** Short opaque milky fog start/end distances (blocks) when camera is inside liquid latex. */
    public static final float FOG_START_DISTANCE = 0.25f;
    public static final float FOG_END_DISTANCE = 4.5f;

    /** Smooth viscous fluid drag (water is ~0.8f; tuned so players wade smoothly at ~80% walk speed). */
    public static final float VISCOSITY_DRAG = 0.80f;

    /** Responsive movement damping applied each tick to entities wading in liquid latex. */
    public static final double HORIZONTAL_DAMPING = 0.78;
    public static final double VERTICAL_DAMPING = 0.80;

    /** Gentle upward buoyancy acceleration countering gravity in liquid latex. */
    public static final double BUOYANCY_UPWARD_ACCEL = 0.014;

    /** Responsive swim-up impulse when holding jump in liquid latex. */
    public static final double SWIM_UP_ACCEL = 0.045;

    /** Horizontal swim acceleration passed to {@code Entity.moveRelative} (~80.6% normal walk speed). */
    public static final float SWIM_ACCELERATION = 0.039f;

    /** Sprint acceleration multiplier while wading/swimming in liquid latex. */
    public static final float SPRINT_SWIM_MULTIPLIER = 1.22f;

    /** Item entity velocity multiplier inside liquid latex. */
    public static final double ITEM_MOVEMENT_MULTIPLIER = 0.90;

    /** Liquid latex cushions falls completely. */
    public static final float FALL_DISTANCE_MULTIPLIER = 0.0f;

    /** Viscous flow tick delay (water = 5, lava = 30, liquid latex = 18). */
    public static final int FLOW_TICK_DELAY = 18;

    /** Reduced slope-search range so thick liquid latex pools naturally. */
    public static final int SLOPE_FIND_DISTANCE = 2;

    /** Level drop-off per horizontal block (spreads ~4 blocks instead of water's 8). */
    public static final int DROP_OFF = 2;

    /** Sluggish fluid push scale (water = 0.014). */
    public static final double FLOW_PUSH_SCALE = 0.008;

    /** Sprite atlas paths registered via {@link LiquidLatexFluidClient}. */
    public static final Identifier STILL_TEXTURE = ModIds.id("block/liquid_latex_still");
    public static final Identifier FLOWING_TEXTURE = ModIds.id("block/liquid_latex_flow");

    private LiquidLatexFluidType() {}

    /** Creates the NeoForge 26.4 {@link Fluid.Properties} for {@link LiquidLatexFluid}. */
    public static Fluid.Properties createFluidProperties() {
        return Fluid.Properties.of()
                .bucketItem(ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.LIQUID_LATEX_BUCKET)))
                .soundEvent(SoundEvents.BUCKET_FILL)
                .sound(SoundActions.BUCKET_EMPTY, SoundEvents.BUCKET_EMPTY)
                .dripParticle(new DustParticleOptions(CREAMY_TINT_RGB, 0.85f))
                .explosionResistance(100.0f)
                .drag(VISCOSITY_DRAG)
                .fogType(FogType.WATER)
                .useCameraPositionForFogDetection()
                .fallDistanceMultiplier(FALL_DISTANCE_MULTIPLIER)
                .canPushEntity(true)
                .canDrown(true)
                .canExtinguish(true)
                .supportsBoating(false)
                .itemMovementMultiplier(ITEM_MOVEMENT_MULTIPLIER)
                .pathType(PathType.WATER)
                .adjacentPathType(PathType.WATER_BORDER)
                .canHydrate(false)
                .lightEmission(0)
                .rarity(Rarity.COMMON);
    }
}
