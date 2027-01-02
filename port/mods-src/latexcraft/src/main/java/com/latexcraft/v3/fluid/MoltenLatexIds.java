package com.latexcraft.v3.fluid;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.regex.Pattern;
import net.minecraft.resources.Identifier;

/**
 * Canonical V3 registry identifiers and tag paths for Molten Black Latex Lava
 * ({@code com.latexcraft.v3.fluid}).
 *
 * <p>Kept completely free of Minecraft registry bootstrap so pure-Java JUnit 5 tests can validate
 * every ID and cross-module contract directly.
 */
public final class MoltenLatexIds {
    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String MOLTEN_LATEX = "molten_latex";
    public static final String MOLTEN_LATEX_FLOWING = "molten_latex_flowing";
    public static final String MOLTEN_LATEX_BLOCK = "molten_latex_block";
    public static final String MOLTEN_LATEX_BUCKET = "molten_latex_bucket";

    public static final String FLUID_TAG_MOLTEN_LATEX = "molten_latex";
    public static final String ITEM_TAG_MOLTEN_LATEX_BUCKETS = "buckets/molten_latex";

    public static final List<String> FLUID_IDS = List.of(
            MOLTEN_LATEX,
            MOLTEN_LATEX_FLOWING
    );

    public static final List<String> BLOCK_IDS = List.of(
            MOLTEN_LATEX_BLOCK
    );

    public static final List<String> ITEM_IDS = List.of(
            MOLTEN_LATEX_BUCKET
    );

    private static final Pattern VALID_PATH = Pattern.compile("^[a-z0-9_]+$");

    private MoltenLatexIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    public static boolean isValidPath(String path) {
        return path != null && VALID_PATH.matcher(path).matches();
    }
}
