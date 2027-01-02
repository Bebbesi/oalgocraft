package com.latexcraft.v3.blocks.flora;

/**
 * The six botanical families introduced by LatexCraft V3 Flora ({@link ModFloraV3}).
 */
public enum V3FloraFamily {
    FERNS_AND_GRASSES("ferns_and_grasses", false, false),
    BUSHES_AND_SHRUBS("bushes_and_shrubs", false, false),
    SPORE_CAPS_AND_FUNGI("spore_caps_and_fungi", false, false),
    HANGING_VINES("hanging_vines", false, true),
    SPIRE_AND_VOLCANIC("spire_and_volcanic", false, false),
    BIOLUMINESCENT_AQUATIC("bioluminescent_aquatic", true, false);

    private final String id;
    private final boolean aquatic;
    private final boolean hanging;

    V3FloraFamily(String id, boolean aquatic, boolean hanging) {
        this.id = id;
        this.aquatic = aquatic;
        this.hanging = hanging;
    }

    public String id() {
        return this.id;
    }

    public boolean isAquatic() {
        return this.aquatic;
    }

    public boolean isHanging() {
        return this.hanging;
    }
}
