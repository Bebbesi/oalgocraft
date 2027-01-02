package com.oalgocraft.client.skills.model;

/**
 * Clean abstraction separating {@code OalgoSkillsScreen} from Puffish Skills runtime classes.
 * Enables live reflective integration via {@link PuffishBridge} as well as headless JUnit tests
 * and offline smoke screenshots via {@link MockPuffishUiAdapter}.
 */
public interface PuffishUiAdapter {

    /**
     * Returns {@code true} when the animated OalgoCraft skills UI is enabled.
     */
    boolean isEnabled();

    /**
     * Reads an immutable snapshot of player skill state for the active category.
     */
    SkillsStateSnapshot readSnapshot(ConstellationMeta meta);

    /**
     * Dispatches an unlock request for {@code skillId}. Returns {@code true} if sent/applied.
     */
    boolean requestUnlock(String skillId);

    /**
     * Dispatches a category reset request (caller MUST obtain confirmation first).
     * Returns {@code true} if sent/applied.
     */
    boolean requestReset();

    /**
     * Opens Puffish's original vanilla {@code SkillsScreen} directly without recursion.
     * Returns {@code true} if the fallback screen was opened.
     */
    boolean openVanillaFallback();

    /**
     * Notifies the backend when the custom screen opens so unseen-points indicators and
     * category recency stay aligned with vanilla Puffish.
     */
    default void onScreenOpened() {}

    /**
     * Active category identifier string (defaults to {@code "puffish_skills:classes"}).
     */
    default String categoryId() {
        return ConstellationMetaLoader.DEFAULT_CATEGORY_ID;
    }
}
