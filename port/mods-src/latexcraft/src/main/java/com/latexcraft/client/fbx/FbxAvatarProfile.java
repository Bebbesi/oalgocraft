package com.latexcraft.client.fbx;

import java.util.Locale;
import org.jetbrains.annotations.Nullable;

/**
 * Canonical avatar geometry profile selecting which fitted 3D FBX wearable asset family to load
 * for a given {@code fbxskins} player avatar.
 *
 * <p>Pure-Java enum with zero {@code dev.fbxskins.*} or {@code net.minecraft.*} imports so it is
 * dedicated-server safe and directly unit-testable.
 */
public enum FbxAvatarProfile {
    /**
     * Standard anthro/muzzled default profile (100% backward-compatible root asset paths under
     * {@code models/fbx/<piece>.fbx} and {@code textures/fbx/<piece>_{base,n,s}.png}).
     */
    DEFAULT("default", ""),

    /**
     * Human-proportioned / non-muzzle slim humanoid profile under
     * {@code models/fbx/humanoid_slim/<piece>.fbx} and
     * {@code textures/fbx/humanoid_slim/<piece>_{base,n,s}.png}.
     */
    HUMANOID_SLIM("humanoid_slim", "humanoid_slim");

    private static final FbxAvatarProfile[] VALUES = values();

    private final String id;
    private final String resourceSubdir;

    FbxAvatarProfile(String id, String resourceSubdir) {
        this.id = id;
        this.resourceSubdir = resourceSubdir;
    }

    /** Canonical lowercase identifier used in config, commands, and diagnostics. */
    public String id() {
        return id;
    }

    /**
     * Resource subdirectory segment under {@code models/fbx/} and {@code textures/fbx/}, or empty
     * string ({@code ""}) for {@link #DEFAULT}.
     */
    public String resourceSubdir() {
        return resourceSubdir;
    }

    /** Returns {@code true} iff this is the backward-compatible {@link #DEFAULT} profile. */
    public boolean isDefault() {
        return this == DEFAULT;
    }

    /** Returns all profiles without allocating a fresh array. */
    public static FbxAvatarProfile[] all() {
        return VALUES;
    }

    /**
     * Parses a user-facing profile token ({@code "default"}, {@code "humanoid_slim"}, etc.) or
     * returns {@code null} for unrecognized values (including {@code "auto"}).
     */
    public static @Nullable FbxAvatarProfile parse(@Nullable String raw) {
        if (raw == null) {
            return null;
        }
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return switch (norm) {
            case "", "default", "anthro", "standard" -> DEFAULT;
            case "humanoid_slim", "humanoid-slim", "slim", "humanoid" -> HUMANOID_SLIM;
            default -> null;
        };
    }
}
