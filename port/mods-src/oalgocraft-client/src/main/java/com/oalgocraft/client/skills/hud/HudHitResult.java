package com.oalgocraft.client.skills.hud;

/**
 * Typed hit-test result produced by {@link HudLayout#hitTest(double, double, boolean, boolean)}.
 * Pure Java with zero Minecraft or OpenGL dependencies.
 */
public record HudHitResult(Kind kind, String branchId) {

    public static final HudHitResult NONE = new HudHitResult(Kind.NONE, "");

    public enum Kind {
        NONE,
        SEARCH_BOX,
        SEARCH_CLEAR,
        FILTER_ALL,
        FILTER_BRANCH,
        ZOOM_OUT,
        ZOOM_LABEL,
        ZOOM_IN,
        CENTER,
        RESET,
        VANILLA_UI,
        RESET_CONFIRM_YES,
        RESET_CONFIRM_CANCEL,
        RESET_MODAL_BACKDROP,
        TOP_BAR_BLOCKER,
        BRANCH_RAIL_BLOCKER,
        CONTROL_DOCK_BLOCKER
    }

    public HudHitResult {
        kind = kind == null ? Kind.NONE : kind;
        branchId = branchId == null ? "" : branchId;
    }

    public static HudHitResult of(Kind kind) {
        return kind == Kind.NONE || kind == null ? NONE : new HudHitResult(kind, "");
    }

    public static HudHitResult branch(String branchId) {
        return new HudHitResult(Kind.FILTER_BRANCH, branchId == null ? "" : branchId);
    }

    public boolean isHit() {
        return kind != Kind.NONE;
    }

    /** Returns {@code true} if pointer events at this location must not fall through to the canvas. */
    public boolean blocksCanvas() {
        return kind != Kind.NONE;
    }

    public boolean isResetModalAction() {
        return kind == Kind.RESET_CONFIRM_YES
                || kind == Kind.RESET_CONFIRM_CANCEL
                || kind == Kind.RESET_MODAL_BACKDROP;
    }
}
