package com.oalgocraft.createcontrol;

import java.util.List;
import net.neoforged.neoforge.common.ModConfigSpec;

/** config/create_control-common.toml. Only the server's copy matters. */
public final class ControlConfig {
    public static final ModConfigSpec SPEC;
    private static final ModConfigSpec.ConfigValue<List<? extends String>> ADMINS;
    private static final ModConfigSpec.BooleanValue SHOW_ALL_POSITIONS;

    static {
        ModConfigSpec.Builder builder = new ModConfigSpec.Builder();
        ADMINS = builder
                .comment("Players who may delete machines and teleport to them. Exact player names, upper and lower case count.")
                .defineListAllowEmpty("admins", AccessControl.DEFAULT_ADMINS, () -> "", value -> value instanceof String);
        SHOW_ALL_POSITIONS = builder
                .comment("true: every player sees the coordinates of every machine.",
                        "false: players see only the coordinates of their own machines, admins see all of them.")
                .define("showPositionsToEveryone", false);
        SPEC = builder.build();
    }

    private ControlConfig() {
    }

    public static boolean isAdmin(String playerName) {
        return AccessControl.isAdmin(ADMINS.get(), playerName);
    }

    public static boolean canSeePosition(String viewer, String owner) {
        return AccessControl.canSeePosition(isAdmin(viewer), SHOW_ALL_POSITIONS.get(), viewer, owner);
    }
}
