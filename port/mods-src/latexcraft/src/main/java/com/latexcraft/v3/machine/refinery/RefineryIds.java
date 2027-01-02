package com.latexcraft.v3.machine.refinery;

import com.latexcraft.ModIds;
import java.util.Set;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths, fluid specifiers, and fluid-kind constants for the LatexCraft V3
 * Refinery machines ({@code polymer_centrifuge} and {@code curing_autoclave}).
 *
 * <p>Deliberately free of Minecraft registry static initialization so pure-Java JUnit 5 tests can
 * verify every constant, ID, and fluid classification helper without bootstrapping MC registries.
 */
public final class RefineryIds {
    public static final String MOD_ID = ModIds.MOD_ID;

    // Machine block / item / BE / menu paths
    public static final String POLYMER_CENTRIFUGE = "polymer_centrifuge";
    public static final String POLYMER_CENTRIFUGE_MENU = "polymer_centrifuge_menu";
    public static final String CENTRIFUGING_RECIPE = "centrifuging";

    public static final String CURING_AUTOCLAVE = "curing_autoclave";
    public static final String CURING_AUTOCLAVE_MENU = "curing_autoclave_menu";
    public static final String AUTOCLAVING_RECIPE = "autoclaving";

    // Synced fluid-kind discriminators (fit cleanly in 16-bit ContainerData)
    public static final int FLUID_KIND_EMPTY = 0;
    public static final int FLUID_KIND_LIQUID_LATEX = 1;
    public static final int FLUID_KIND_BLACK_LATEX = 2;
    public static final int FLUID_KIND_WHITE_LATEX = 3;
    public static final int FLUID_KIND_LIQUID_GOO = 4;
    public static final int FLUID_KIND_MOLTEN_LATEX = 5;
    public static final int FLUID_KIND_WATER = 6;

    // Canonical fluid IDs referenced across recipes & handlers (soft-resolved at runtime)
    public static final String FLUID_LIQUID_LATEX = "latexcraft:liquid_latex";
    public static final String FLUID_BLACK_LATEX = "latexcraft:black_liquid_latex";
    public static final String FLUID_WHITE_LATEX = "latexcraft:white_liquid_latex";
    public static final String FLUID_LIQUID_GOO = "latexcraft:liquid_goo";
    public static final String FLUID_MOLTEN_LATEX = "latexcraft:molten_latex";
    public static final String FLUID_MOLTEN_LATEX_ALT = "latexcraft:molten_latex_fluid";
    public static final String FLUID_WATER = "minecraft:water";

    // Recipe fluid spec aliases
    public static final String SPEC_ANY_LATEX = "any_latex";
    public static final String SPEC_ANY_GOO = "any_goo";
    public static final String SPEC_MOLTEN_LATEX = "molten_latex";
    public static final String SPEC_ANY_FLUID = "any_fluid";
    public static final String SPEC_TAG_LATEX = "#c:latex";

    private static final Set<String> MOLTEN_FLUID_IDS = Set.of(
            "latexcraft:molten_latex",
            "latexcraft:molten_latex_flowing",
            "latexcraft:molten_latex_fluid",
            "latexcraft:molten_latex_fluid_flowing",
            "latexcraft:molten_black_latex",
            "latexcraft:molten_black_latex_flowing"
    );

    private static final Set<String> BLACK_LATEX_FLUID_IDS = Set.of(
            "latexcraft:black_liquid_latex",
            "latexcraft:black_liquid_latex_flowing"
    );

    private static final Set<String> WHITE_LATEX_FLUID_IDS = Set.of(
            "latexcraft:white_liquid_latex",
            "latexcraft:white_liquid_latex_flowing"
    );

    private static final Set<String> GOO_FLUID_IDS = Set.of(
            "latexcraft:liquid_goo",
            "latexcraft:liquid_goo_flowing"
    );

    private static final Set<String> WATER_FLUID_IDS = Set.of(
            "minecraft:water",
            "minecraft:flowing_water"
    );

    private static final Set<String> STANDARD_LATEX_FLUID_IDS = Set.of(
            "latexcraft:liquid_latex",
            "latexcraft:liquid_latex_flowing",
            "industrialforegoing:latex",
            "industrialforegoing:latex_flowing",
            "industrialforegoing:flowing_latex"
    );

    private RefineryIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    /**
     * Classifies a canonical fluid ID string into a compact {@code FLUID_KIND_*} discriminator.
     */
    public static int classifyFluidId(String fluidId, boolean isTaggedLatex) {
        if (fluidId == null || fluidId.isBlank()) {
            return FLUID_KIND_EMPTY;
        }
        if (MOLTEN_FLUID_IDS.contains(fluidId)) {
            return FLUID_KIND_MOLTEN_LATEX;
        }
        if (GOO_FLUID_IDS.contains(fluidId)) {
            return FLUID_KIND_LIQUID_GOO;
        }
        if (BLACK_LATEX_FLUID_IDS.contains(fluidId)) {
            return FLUID_KIND_BLACK_LATEX;
        }
        if (WHITE_LATEX_FLUID_IDS.contains(fluidId)) {
            return FLUID_KIND_WHITE_LATEX;
        }
        if (WATER_FLUID_IDS.contains(fluidId)) {
            return FLUID_KIND_WATER;
        }
        if (STANDARD_LATEX_FLUID_IDS.contains(fluidId) || isTaggedLatex) {
            return FLUID_KIND_LIQUID_LATEX;
        }
        return FLUID_KIND_EMPTY;
    }

    /**
     * Returns whether a fluid ID + tag flag satisfies a recipe's fluid specification string.
     */
    public static boolean matchesFluidSpec(
            String spec,
            String actualFluidId,
            int actualFluidKind,
            boolean isTaggedLatex
    ) {
        if (spec == null || spec.isBlank() || "none".equalsIgnoreCase(spec)) {
            return true;
        }
        if (actualFluidKind == FLUID_KIND_EMPTY) {
            return false;
        }
        String normalized = spec.trim().toLowerCase(java.util.Locale.ROOT);
        return switch (normalized) {
            case SPEC_ANY_FLUID -> actualFluidKind != FLUID_KIND_EMPTY;
            case SPEC_ANY_LATEX, SPEC_TAG_LATEX -> actualFluidKind == FLUID_KIND_LIQUID_LATEX
                    || actualFluidKind == FLUID_KIND_BLACK_LATEX
                    || actualFluidKind == FLUID_KIND_WHITE_LATEX
                    || isTaggedLatex;
            case SPEC_ANY_GOO, "liquid_goo", FLUID_LIQUID_GOO -> actualFluidKind == FLUID_KIND_LIQUID_GOO;
            case SPEC_MOLTEN_LATEX, FLUID_MOLTEN_LATEX, FLUID_MOLTEN_LATEX_ALT ->
                    actualFluidKind == FLUID_KIND_MOLTEN_LATEX;
            case "black_liquid_latex", FLUID_BLACK_LATEX -> actualFluidKind == FLUID_KIND_BLACK_LATEX;
            case "white_liquid_latex", FLUID_WHITE_LATEX -> actualFluidKind == FLUID_KIND_WHITE_LATEX;
            case "liquid_latex", FLUID_LIQUID_LATEX -> actualFluidKind == FLUID_KIND_LIQUID_LATEX || isTaggedLatex;
            case "water", FLUID_WATER -> actualFluidKind == FLUID_KIND_WATER;
            default -> normalized.equals(actualFluidId);
        };
    }

    /**
     * Returns a translation key for displaying a synced {@code FLUID_KIND_*} discriminator in GUIs.
     */
    public static String fluidKindTranslationKey(int fluidKind) {
        return switch (fluidKind) {
            case FLUID_KIND_LIQUID_LATEX -> "gui.latexcraft.refinery.fluid.liquid_latex";
            case FLUID_KIND_BLACK_LATEX -> "gui.latexcraft.refinery.fluid.black_liquid_latex";
            case FLUID_KIND_WHITE_LATEX -> "gui.latexcraft.refinery.fluid.white_liquid_latex";
            case FLUID_KIND_LIQUID_GOO -> "gui.latexcraft.refinery.fluid.liquid_goo";
            case FLUID_KIND_MOLTEN_LATEX -> "gui.latexcraft.refinery.fluid.molten_latex";
            case FLUID_KIND_WATER -> "gui.latexcraft.refinery.fluid.water";
            default -> "gui.latexcraft.refinery.fluid.empty";
        };
    }

    /**
     * Returns an opaque ARGB tint color for rendering a synced fluid column in custom GUIs and BERs.
     */
    public static int fluidKindArgb(int fluidKind) {
        return switch (fluidKind) {
            case FLUID_KIND_LIQUID_LATEX -> 0xFFF2ECE0;
            case FLUID_KIND_BLACK_LATEX -> 0xFF1F222C;
            case FLUID_KIND_WHITE_LATEX -> 0xFFF7F8FC;
            case FLUID_KIND_LIQUID_GOO -> 0xFF8B3DF0;
            case FLUID_KIND_MOLTEN_LATEX -> 0xFFE62B5A;
            case FLUID_KIND_WATER -> 0xFF3A82F0;
            default -> 0x00000000;
        };
    }

    // --- 15-bit split energy packing for 16-bit signed ContainerData safety ---

    public static int packEnergyLow(int energy) {
        return Math.max(0, energy) & 0x7FFF;
    }

    public static int packEnergyHigh(int energy) {
        return (Math.max(0, energy) >>> 15) & 0x7FFF;
    }

    public static int unpackEnergy(int low15, int high15) {
        return ((high15 & 0x7FFF) << 15) | (low15 & 0x7FFF);
    }
}
