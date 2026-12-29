package com.oalgocraft.createcontrol;

import java.util.List;

/** Who may do what. Players are identified by name on purpose, never by UUID. */
public final class AccessControl {
    public static final List<String> DEFAULT_ADMINS = List.of("Bebbesii", "Kaira666", "NEKO_SENPAI_");

    private AccessControl() {
    }

    /** Exact match: on an offline-mode server "bebbesii" and "Bebbesii" are two different players. */
    public static boolean isAdmin(List<? extends String> admins, String playerName) {
        return playerName != null && !playerName.isEmpty() && admins.contains(playerName);
    }

    public static boolean canSeePosition(boolean admin, boolean showToEveryone, String viewer, String owner) {
        return admin || showToEveryone || (!owner.isEmpty() && owner.equals(viewer));
    }
}
