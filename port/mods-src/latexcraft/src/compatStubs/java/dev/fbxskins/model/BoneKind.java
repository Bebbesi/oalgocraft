package dev.fbxskins.model;

public enum BoneKind {
    NONE,
    FINGER,
    THUMB,
    HAIR,
    CLOTH,
    TAIL,
    EAR,
    WING,
    SOFT;

    public static final int COUNT = values().length;

    public boolean swings() {
        return false;
    }

    public static BoneKind byIndex(int index) {
        return values()[index];
    }
}
