package com.latexcraft.compat.ifcompat;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.Optional;
import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.transfer.fluid.FluidResource;

/**
 * Optional, zero-hard-dependency interoperability layer for Industrial Foregoing.
 *
 * <p>This class deliberately contains ZERO direct class references or imports from
 * {@code com.buuz135.industrial} or {@code com.hrznstudio.titanium}. All integration goes through
 * {@link ModList#isLoaded(String)}, canonical IDs, and standard {@code c:latex} /
 * {@code c:plastics} tags so LatexCraft runs 100% standalone when Industrial Foregoing is absent.
 *
 * <p>Minecraft {@link Identifier} and {@link TagKey} constants are initialized lazily inside
 * {@link RuntimeIds} so pure-Java JUnit 5 tests can invoke all string-based and guard helpers
 * without triggering Minecraft registry/bootstrap static initialization.
 */
public final class IndustrialForegoingCompat {
    public static final String MOD_ID = ModIds.MOD_INDUSTRIAL_FOREGOING;

    // Pure-String canonical tag & resource IDs (zero MC static init)
    public static final String LATEX_FLUID_TAG_NAME = "c:latex";
    public static final String PLASTICS_ITEM_TAG_NAME = "c:plastics";

    // Industrial Foregoing canonical IDs (verified from Titanium-Suite-26.4.jar)
    public static final String IF_LATEX_FLUID_NAME = MOD_ID + ":latex";
    public static final String IF_LATEX_BUCKET_NAME = MOD_ID + ":latex_bucket";
    public static final String IF_DRY_RUBBER_NAME = MOD_ID + ":dryrubber";
    public static final String IF_TINY_DRY_RUBBER_NAME = MOD_ID + ":tinydryrubber";
    public static final String IF_PLASTIC_NAME = MOD_ID + ":plastic";

    // LatexCraft canonical liquid latex IDs
    public static final String OWN_LATEX_FLUID_NAME = ModIds.full(ModIds.LIQUID_LATEX);
    public static final String OWN_LATEX_FLOWING_NAME = ModIds.full(ModIds.LIQUID_LATEX_FLOWING);
    public static final String OWN_LATEX_BUCKET_NAME = ModIds.full(ModIds.LIQUID_LATEX_BUCKET);

    public static final int BOTTLE_LATEX_MB = 250;
    public static final int BUCKET_LATEX_MB = 1000;

    private static final Set<String> OWN_LATEX_FLUID_STRINGS = Set.of(
            OWN_LATEX_FLUID_NAME,
            OWN_LATEX_FLOWING_NAME
    );

    private static final Set<String> IF_LATEX_FLUID_STRINGS = Set.of(
            IF_LATEX_FLUID_NAME,
            MOD_ID + ":latex_flowing",
            MOD_ID + ":flowing_latex"
    );

    private static final Set<String> IF_RUBBER_ITEM_STRINGS = Set.of(
            IF_DRY_RUBBER_NAME,
            IF_TINY_DRY_RUBBER_NAME,
            IF_PLASTIC_NAME
    );

    /** Lazy holder isolating MC {@link Identifier}/{@link TagKey} static init from unit tests. */
    private static final class RuntimeIds {
        static final Identifier LATEX_FLUID_TAG_ID = Identifier.fromNamespaceAndPath("c", "latex");
        static final TagKey<Fluid> LATEX_FLUID_TAG = TagKey.create(Registries.FLUID, LATEX_FLUID_TAG_ID);
        static final Identifier PLASTICS_ITEM_TAG_ID = Identifier.fromNamespaceAndPath("c", "plastics");
        static final TagKey<Item> PLASTICS_ITEM_TAG = TagKey.create(Registries.ITEM, PLASTICS_ITEM_TAG_ID);
        static final Identifier IF_LATEX_FLUID_ID = Identifier.fromNamespaceAndPath(MOD_ID, "latex");
        static final Identifier IF_LATEX_FLOWING_ID = Identifier.fromNamespaceAndPath(MOD_ID, "latex_flowing");
        static final Identifier IF_FLOWING_LATEX_ID = Identifier.fromNamespaceAndPath(MOD_ID, "flowing_latex");
        static final Identifier IF_LATEX_BUCKET_ID = Identifier.fromNamespaceAndPath(MOD_ID, "latex_bucket");
        static final Identifier IF_DRY_RUBBER_ID = Identifier.fromNamespaceAndPath(MOD_ID, "dryrubber");
        static final Identifier IF_TINY_DRY_RUBBER_ID = Identifier.fromNamespaceAndPath(MOD_ID, "tinydryrubber");
        static final Identifier IF_PLASTIC_ID = Identifier.fromNamespaceAndPath(MOD_ID, "plastic");
        static final Identifier OWN_LATEX_FLUID_ID = ModIds.id(ModIds.LIQUID_LATEX);
        static final Identifier OWN_LATEX_FLOWING_ID = ModIds.id(ModIds.LIQUID_LATEX_FLOWING);
        static final Identifier OWN_LATEX_BUCKET_ID = ModIds.id(ModIds.LIQUID_LATEX_BUCKET);
        static final Set<Identifier> OWN_LATEX_FLUID_IDS = Set.of(OWN_LATEX_FLUID_ID, OWN_LATEX_FLOWING_ID);
        static final Set<Identifier> IF_LATEX_FLUID_IDS = Set.of(IF_LATEX_FLUID_ID, IF_LATEX_FLOWING_ID, IF_FLOWING_LATEX_ID);
    }

    private IndustrialForegoingCompat() {}

    // --- Lazy MC Identifier / TagKey accessors ---

    public static TagKey<Fluid> latexFluidTag() {
        return RuntimeIds.LATEX_FLUID_TAG;
    }

    public static TagKey<Item> plasticsItemTag() {
        return RuntimeIds.PLASTICS_ITEM_TAG;
    }

    public static Identifier ifLatexFluidId() {
        return RuntimeIds.IF_LATEX_FLUID_ID;
    }

    public static Identifier ifLatexBucketId() {
        return RuntimeIds.IF_LATEX_BUCKET_ID;
    }

    public static Identifier ifDryRubberId() {
        return RuntimeIds.IF_DRY_RUBBER_ID;
    }

    public static Identifier ifTinyDryRubberId() {
        return RuntimeIds.IF_TINY_DRY_RUBBER_ID;
    }

    public static Identifier ifPlasticId() {
        return RuntimeIds.IF_PLASTIC_ID;
    }

    public static Identifier ownLatexFluidId() {
        return RuntimeIds.OWN_LATEX_FLUID_ID;
    }

    public static Identifier ownLatexBucketId() {
        return RuntimeIds.OWN_LATEX_BUCKET_ID;
    }

    // --- Pure-Java guards & ID matching (100% unit-testable without MC runtime) ---

    /**
     * Pure-logic enablement guard suitable for unit testing without FML runtime.
     */
    public static boolean isEnabled(boolean modLoaded, boolean configEnabled) {
        return modLoaded && configEnabled;
    }

    private static volatile Boolean ifModPresent;

    /**
     * Safely checks whether the {@code industrialforegoing} mod is present in FML.
     * Returns {@code false} in headless unit tests where {@link ModList#get()} is {@code null}.
     */
    public static boolean isModPresent() {
        Boolean cached = ifModPresent;
        if (cached != null) {
            return cached;
        }
        try {
            ModList modList = ModList.get();
            if (modList != null) {
                boolean loaded = modList.isLoaded(MOD_ID);
                ifModPresent = loaded;
                return loaded;
            }
            return false;
        } catch (Throwable ignored) {
            return false;
        }
    }

    /**
     * Returns {@code true} only when Industrial Foregoing is loaded AND IF compat is enabled in config.
     */
    public static boolean isLoaded() {
        return isModPresent() && isEnabled(true, ModConfig.enableIfCompat());
    }

    /**
     * Pure-Java check verifying whether a fluid ID string should be accepted as liquid latex by the
     * Vulcanizer and Latex Vat. Always accepts LatexCraft's own liquid latex, and additionally
     * accepts Industrial Foregoing's {@code industrialforegoing:latex} when IF compat is active.
     */
    public static boolean isAcceptedLatexFluidId(String fluidId, boolean ifCompatEnabled) {
        if (fluidId == null || fluidId.isBlank()) {
            return false;
        }
        if (OWN_LATEX_FLUID_STRINGS.contains(fluidId)) {
            return true;
        }
        return ifCompatEnabled && IF_LATEX_FLUID_STRINGS.contains(fluidId);
    }

    /**
     * Zero-allocation {@link Identifier} overload comparing directly against cached constants.
     */
    public static boolean isAcceptedLatexFluidId(Identifier fluidId, boolean ifCompatEnabled) {
        if (fluidId == null) {
            return false;
        }
        if (RuntimeIds.OWN_LATEX_FLUID_IDS.contains(fluidId)) {
            return true;
        }
        return ifCompatEnabled && RuntimeIds.IF_LATEX_FLUID_IDS.contains(fluidId);
    }

    /**
     * Pure-logic fluid gating rule matching {@link #isLatexFluid(Fluid)}: gates ONLY
     * {@code industrialforegoing:*} fluids on {@code ifCompatEnabled}, while unconditionally
     * accepting LatexCraft V1/V2 fluids and any non-IF fluid tagged with {@code #c:latex}.
     */
    public static boolean isAcceptedLatexFluid(
            String fluidId,
            boolean isV2LatexFluid,
            boolean hasLatexTag,
            boolean ifCompatEnabled
    ) {
        if (fluidId == null || fluidId.isBlank()) {
            return false;
        }
        if (OWN_LATEX_FLUID_STRINGS.contains(fluidId)) {
            return true;
        }
        if (IF_LATEX_FLUID_STRINGS.contains(fluidId) || fluidId.startsWith(MOD_ID + ":")) {
            return ifCompatEnabled && (IF_LATEX_FLUID_STRINGS.contains(fluidId) || hasLatexTag);
        }
        return isV2LatexFluid || hasLatexTag;
    }

    /**
     * Pure-Java check for Industrial Foregoing solid rubber/plastic items
     * ({@code dryrubber}, {@code tinydryrubber}, {@code plastic}).
     */
    public static boolean isIfRubberOrPlasticId(String itemId, boolean ifCompatEnabled) {
        return ifCompatEnabled && itemId != null && IF_RUBBER_ITEM_STRINGS.contains(itemId);
    }

    /**
     * Pure-Java check for Industrial Foregoing's {@code industrialforegoing:latex_bucket}.
     */
    public static boolean isIfLatexBucketId(String itemId, boolean ifCompatEnabled) {
        return ifCompatEnabled && IF_LATEX_BUCKET_NAME.equals(itemId);
    }

    /**
     * Returns the liquid latex contribution in millibuckets for known bottle/bucket item IDs.
     */
    public static int getFluidContributionMb(String itemId, boolean ifCompatEnabled) {
        if (itemId == null) {
            return 0;
        }
        if (ModIds.full(ModIds.RAW_LATEX_BOTTLE).equals(itemId)) {
            return BOTTLE_LATEX_MB;
        }
        if (OWN_LATEX_BUCKET_NAME.equals(itemId)) {
            return BUCKET_LATEX_MB;
        }
        if (isIfLatexBucketId(itemId, ifCompatEnabled)) {
            return BUCKET_LATEX_MB;
        }
        return 0;
    }

    // --- Runtime Minecraft / NeoForge fluid & item helpers ---

    /**
     * Runtime check for whether a Minecraft {@link Fluid} is valid liquid latex for the Vulcanizer
     * or Latex Vat. Matches LatexCraft V1/V2 fluids and non-IF {@code #c:latex} fluids
     * unconditionally, gating ONLY {@code industrialforegoing:*} fluids on {@link #isLoaded()}.
     *
     * <p>Zero-allocation hot path: compares directly against cached {@link Identifier} constants.
     */
    public static boolean isLatexFluid(Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        Identifier key = BuiltInRegistries.FLUID.getKey(fluid);
        if (RuntimeIds.OWN_LATEX_FLUID_IDS.contains(key)) {
            return true;
        }
        if (RuntimeIds.IF_LATEX_FLUID_IDS.contains(key) || MOD_ID.equals(key.getNamespace())) {
            return isLoaded()
                    && (RuntimeIds.IF_LATEX_FLUID_IDS.contains(key)
                            || BuiltInRegistries.FLUID.wrapAsHolder(fluid).is(RuntimeIds.LATEX_FLUID_TAG));
        }
        if (ModFluidsV2.isAnyV2Fluid(fluid)) {
            return true;
        }
        return BuiltInRegistries.FLUID.wrapAsHolder(fluid).is(RuntimeIds.LATEX_FLUID_TAG);
    }

    /**
     * Runtime check for a {@link FluidStack}.
     */
    public static boolean isLatexFluid(FluidStack stack) {
        return stack != null && !stack.isEmpty() && isLatexFluid(stack.getFluid());
    }

    /**
     * Runtime check for a NeoForge 26.4 {@link FluidResource}.
     */
    public static boolean isLatexFluid(FluidResource resource) {
        return resource != null && !resource.isEmpty() && isLatexFluid(resource.getFluid());
    }

    /**
     * Resolves Industrial Foregoing's {@code industrialforegoing:latex} fluid if IF compat is active.
     */
    public static Optional<Fluid> getIfLatexFluid() {
        if (!isLoaded()) {
            return Optional.empty();
        }
        return BuiltInRegistries.FLUID.getOptional(RuntimeIds.IF_LATEX_FLUID_ID).filter(f -> f != Fluids.EMPTY);
    }

    /**
     * Resolves an optional Industrial Foregoing item by canonical {@link Identifier} when IF is loaded.
     */
    public static Optional<Item> getIfItem(Identifier id) {
        if (!isLoaded() || id == null || !MOD_ID.equals(id.getNamespace())) {
            return Optional.empty();
        }
        return BuiltInRegistries.ITEM.getOptional(id);
    }

    /**
     * Returns LatexCraft's own {@code latexcraft:liquid_latex} source fluid if registered,
     * falling back to {@code industrialforegoing:latex} if IF compat is active.
     */
    public static Optional<Fluid> getPreferredLatexFluid() {
        Optional<Fluid> own = BuiltInRegistries.FLUID.getOptional(RuntimeIds.OWN_LATEX_FLUID_ID)
                .filter(f -> f != Fluids.EMPTY);
        if (own.isPresent()) {
            return own;
        }
        return getIfLatexFluid();
    }
}
