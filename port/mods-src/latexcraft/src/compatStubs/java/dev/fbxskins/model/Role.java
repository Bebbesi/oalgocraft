package dev.fbxskins.model;

public enum Role {
    HIPS,
    SPINE,
    NECK,
    HEAD,
    LEFT_UPPER_ARM,
    LEFT_LOWER_ARM,
    LEFT_HAND,
    RIGHT_UPPER_ARM,
    RIGHT_LOWER_ARM,
    RIGHT_HAND,
    LEFT_UPPER_LEG,
    LEFT_LOWER_LEG,
    LEFT_FOOT,
    RIGHT_UPPER_LEG,
    RIGHT_LOWER_LEG,
    RIGHT_FOOT,
    CHEST,
    LEFT_SHOULDER,
    RIGHT_SHOULDER,
    LEFT_EYE,
    RIGHT_EYE,
    LEFT_EXTRA_SHOULDER,
    RIGHT_EXTRA_SHOULDER,
    LEFT_EXTRA_UPPER_ARM,
    LEFT_EXTRA_LOWER_ARM,
    LEFT_EXTRA_HAND,
    RIGHT_EXTRA_UPPER_ARM,
    RIGHT_EXTRA_LOWER_ARM,
    RIGHT_EXTRA_HAND;

    public static final int COUNT = values().length;

    public static Role byIndex(int index) {
        return values()[index];
    }
}
