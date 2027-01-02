package com.latexcraft.v3.fluid;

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
 * Physical, thermal, visual, fog, sound, and armor-mitigation specification for
 * <strong>Molten Black Latex Lava</strong> ({@code latexcraft:molten_latex}).
 *
 * <p><strong>NeoForge 26.4 Architecture:</strong> Fluid properties are constructed via
 * {@link Fluid.Properties} ({@code FluidPropertiesExtension}) and client visuals are registered
 * strictly on {@code Dist.CLIENT} via {@code MoltenLatexFluidClient}.
 * This class contains zero client imports and preserves pure constants for runtime and unit tests.
 */
public final class MoltenLatexFluidType {
    /** Neutral white sprite tint so pre-rendered obsidian-black + crimson/amber emissive frames render unshifted. */
    public static final int SPRITE_TINT_ARGB = 0xFFFFFFFF;

    /** Glossy volcanic pitch-black latex crust RGB ({@code #100D14}). */
    public static final int PITCH_LATEX_RGB = 0x100D14;

    /** Glowing crimson-magenta lava vein RGB ({@code #E81C5A}). */
    public static final int MAGMA_VEIN_CRIMSON_RGB = 0xE81C5A;

    /** Incandescent molten amber core RGB ({@code #FF7220}). */
    public static final int MAGMA_VEIN_AMBER_RGB = 0xFF7220;

    /** Deep vulcanized violet edge flare RGB ({@code #A828F0}). */
    public static final int MAGMA_VEIN_VIOLET_RGB = 0xA828F0;

    /** Submerged volcanic obsidian-crimson fog RGBA components. */
    public static final float FOG_RED = 0.24f;
    public static final float FOG_GREEN = 0.045f;
    public static final float FOG_BLUE = 0.095f;
    public static final float FOG_ALPHA = 1.0f;

    /** Submerged fog distances (blocks): dramatic volcanic haze while keeping escape ledges readable. */
    public static final float FOG_START_DISTANCE = 0.15f;
    public static final float FOG_END_DISTANCE = 2.6f;

    /** Dramatic volcanic molten drag (faster and smoother than vanilla lava 0.50 / cobweb, never locks player). */
    public static final float VISCOSITY_DRAG = 0.66f;
    public static final double HORIZONTAL_DAMPING = 0.66;
    public static final double VERTICAL_DAMPING = 0.70;

    /** Gentle upward buoyancy and responsive scramble-up acceleration in molten latex. */
    public static final double BUOYANCY_UPWARD_ACCEL = 0.008;
    public static final double SWIM_UP_ACCEL = 0.038;

    /** Horizontal wading acceleration (~50.8% normal walk speed, ~2.8x smoother than vanilla lava). */
    public static final float SWIM_ACCELERATION = 0.038f;
    public static final float SPRINT_SWIM_MULTIPLIER = 1.18f;

    /** Item entity velocity multiplier inside molten latex. */
    public static final double ITEM_MOVEMENT_MULTIPLIER = 0.72;

    /** Partial fall cushioning from thick molten polymer (0.35x fall distance retained). */
    public static final float FALL_DISTANCE_MULTIPLIER = 0.35f;

    /** Slow dramatic volcanic flow rate (water = 5, vanilla overworld lava = 30, molten latex = 26). */
    public static final int FLOW_TICK_DELAY = 26;

    /** Slope search radius allowing dramatic cascades over volcanic spire cliffs. */
    public static final int SLOPE_FIND_DISTANCE = 3;

    /** Level drop-off per horizontal block (spreads 4 blocks horizontally like overworld lava). */
    public static final int DROP_OFF = 2;

    /** Heavy volcanic current push scale (vanilla overworld lava = 0.00233..0.007). */
    public static final double FLOW_PUSH_SCALE = 0.0045;

    /** Strong emissive volcanic light level (illuminates calderas & caverns cleanly without blowing out shaders). */
    public static final int LIGHT_EMISSION = 14;

    /** High-energy furnace & Vulcanizer fuel duration: 24,000 ticks (120 items; vanilla lava = 20,000). */
    public static final int BUCKET_BURN_TIME_TICKS = 24_000;

    /** Elevated thermal cook speed multiplier for MC 26.4 CookingFuel component. */
    public static final float BUCKET_COOK_SPEED_MULTIPLIER = 1.25f;

    /** Millibuckets per bucket for Foundry / Industrial Vulcanizer thermal recipes. */
    public static final int BUCKET_VOLUME_MB = 1_000;

    /** Base vulcanizing molten-latex damage per hazard tick (vanilla lava = 4.0f). */
    public static final float BASE_VULCANIZING_DAMAGE = 3.5f;

    /** Ticks between vulcanizing molten-latex damage ticks per entity. */
    public static final long DAMAGE_INTERVAL_TICKS = 14L;

    /** Base ignition duration (seconds) for unarmored entities touching molten latex. */
    public static final float IGNITE_SECONDS_UNARMORED = 6.0f;

    /** Per-piece vulcanizing heat reduction for Rubber-Steel Armor (4 pcs + set bonus = 60% reduction). */
    public static final float RUBBER_STEEL_REDUCTION_PER_PIECE = 0.14f;
    public static final float RUBBER_STEEL_FULL_SET_BONUS = 0.04f;

    /** Per-piece vulcanizing heat reduction for Latex Sovereign Abyssal Armor (4 pcs + set bonus = 82% reduction). */
    public static final float SOVEREIGN_REDUCTION_PER_PIECE = 0.19f;
    public static final float SOVEREIGN_FULL_SET_BONUS = 0.06f;

    /** Minimum non-immune damage multiplier floor when stacking heat-resistant armor. */
    public static final float MIN_ARMOR_DAMAGE_MULTIPLIER = 0.15f;

    /** Subtle balanced bubbling particle probability denominator per animateTick. */
    public static final int AMBIENT_POP_CHANCE_DENOM = 140;

    /** Soft non-spammy bubbling sound probability denominator per animateTick (vanilla lava = 200). */
    public static final int AMBIENT_SOUND_CHANCE_DENOM = 420;

    /** Global minimum wall-clock interval (ms) between ambient molten pop sounds to prevent caldera audio stacking. */
    public static final long AMBIENT_SOUND_MIN_INTERVAL_MS = 1_800L;

    /** Per-entity server debounce (ticks) for molten sizzle/hurt sound cues. */
    public static final long HURT_SOUND_DEBOUNCE_TICKS = 22L;

    /** Soft bounded ambient sound volume & pitch window. */
    public static final float AMBIENT_SOUND_BASE_VOLUME = 0.18f;
    public static final float AMBIENT_SOUND_VOLUME_SPREAD = 0.10f;
    public static final float AMBIENT_SOUND_BASE_PITCH = 0.58f;
    public static final float AMBIENT_SOUND_PITCH_SPREAD = 0.18f;

    /** Sprite atlas paths bound on {@code Dist.CLIENT} via {@code MoltenLatexFluidClient}. */
    public static final Identifier STILL_TEXTURE = MoltenLatexIds.id("block/molten_latex_still");
    public static final Identifier FLOWING_TEXTURE = MoltenLatexIds.id("block/molten_latex_flow");

    private MoltenLatexFluidType() {}

    /** Creates the MC 26.4 / NeoForge 26.4 {@link Fluid.Properties} for Molten Black Latex Lava. */
    public static Fluid.Properties createFluidProperties() {
        return Fluid.Properties.of()
                .applyExtendedLavaProperties()
                .bucketItem(ResourceKey.create(Registries.ITEM, MoltenLatexIds.id(MoltenLatexIds.MOLTEN_LATEX_BUCKET)))
                .soundEvent(SoundEvents.BUCKET_FILL_LAVA)
                .sound(SoundActions.BUCKET_EMPTY, SoundEvents.BUCKET_EMPTY_LAVA)
                .dripParticle(new DustParticleOptions(MAGMA_VEIN_CRIMSON_RGB, 0.90f))
                .explosionResistance(100.0f)
                .drag(VISCOSITY_DRAG)
                .fogType(FogType.LAVA)
                .useCameraPositionForFogDetection()
                .fallDistanceMultiplier(FALL_DISTANCE_MULTIPLIER)
                .canPushEntity(true)
                .canDrown(false)
                .canExtinguish(false)
                .supportsBoating(false)
                .itemMovementMultiplier(ITEM_MOVEMENT_MULTIPLIER)
                .pathType(PathType.LAVA)
                .adjacentPathType(PathType.FIRE_IN_NEIGHBOR)
                .canHydrate(false)
                .lightEmission(LIGHT_EMISSION)
                .rarity(Rarity.UNCOMMON);
    }
}
