package com.oalgocraft.client.skills.hud;

import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillDefinitionInfo;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillTier;
import java.util.IllegalFormatException;
import java.util.Locale;
import net.minecraft.client.gui.Font;
import net.minecraft.client.resources.language.I18n;

/**
 * Localization and safe text-fitting utilities backed by W10 {@code oalgocraft.skills_ui.*}
 * and {@code oalgocraft.skill.*} translation keys. Uses MC 26.4 {@link I18n#get(String, Object...)}
 * with resilient fallbacks so missing keys or headless environments never throw.
 */
public final class HudText {
    public static final String KEY_TITLE = "oalgocraft.skills_ui.title";
    public static final String KEY_SUBTITLE = "oalgocraft.skills_ui.subtitle";
    public static final String KEY_MULTI_BRANCH_BANNER = "oalgocraft.skills_ui.multi_branch_banner";
    public static final String KEY_POINTS_AVAILABLE = "oalgocraft.skills_ui.points_available";
    public static final String KEY_POINTS_SPENT = "oalgocraft.skills_ui.points_spent";
    public static final String KEY_UNLOCKED_COUNT = "oalgocraft.skills_ui.unlocked_count";
    public static final String KEY_HUD_LEVEL_MAX = "oalgocraft.skills_ui.hud_level_max";
    public static final String KEY_HUD_XP_PROGRESS = "oalgocraft.skills_ui.hud_xp_progress";
    public static final String KEY_HUD_ZOOM_LEVEL = "oalgocraft.skills_ui.hud_zoom_level";
    public static final String KEY_SEARCH_PLACEHOLDER = "oalgocraft.skills_ui.search_placeholder";
    public static final String KEY_SEARCH_CLEAR = "oalgocraft.skills_ui.search_clear";
    public static final String KEY_SEARCH_RESULTS = "oalgocraft.skills_ui.search_results";
    public static final String KEY_SEARCH_NO_RESULTS = "oalgocraft.skills_ui.search_no_results";
    public static final String KEY_FILTER_ALL = "oalgocraft.skills_ui.filter_all";
    public static final String KEY_FILTER_ALL_TOOLTIP = "oalgocraft.skills_ui.filter_all_tooltip";
    public static final String KEY_FILTER_BRANCH_TOOLTIP = "oalgocraft.skills_ui.filter_branch_tooltip";
    public static final String KEY_BTN_ZOOM_IN = "oalgocraft.skills_ui.btn_zoom_in";
    public static final String KEY_BTN_ZOOM_IN_TOOLTIP = "oalgocraft.skills_ui.btn_zoom_in_tooltip";
    public static final String KEY_BTN_ZOOM_OUT = "oalgocraft.skills_ui.btn_zoom_out";
    public static final String KEY_BTN_ZOOM_OUT_TOOLTIP = "oalgocraft.skills_ui.btn_zoom_out_tooltip";
    public static final String KEY_BTN_CENTER = "oalgocraft.skills_ui.btn_center";
    public static final String KEY_BTN_CENTER_TOOLTIP = "oalgocraft.skills_ui.btn_center_tooltip";
    public static final String KEY_BTN_RESET = "oalgocraft.skills_ui.btn_reset";
    public static final String KEY_BTN_RESET_TOOLTIP = "oalgocraft.skills_ui.btn_reset_tooltip";
    public static final String KEY_RESET_CONFIRM_TITLE = "oalgocraft.skills_ui.reset_confirm_title";
    public static final String KEY_RESET_CONFIRM_BODY = "oalgocraft.skills_ui.reset_confirm_body";
    public static final String KEY_RESET_CONFIRM_YES = "oalgocraft.skills_ui.reset_confirm_yes";
    public static final String KEY_RESET_CONFIRM_CANCEL = "oalgocraft.skills_ui.reset_confirm_cancel";
    public static final String KEY_TOOLTIP_BRANCH = "oalgocraft.skills_ui.tooltip_branch";
    public static final String KEY_TOOLTIP_BRIDGE_CONNECTS = "oalgocraft.skills_ui.tooltip_bridge_connects";
    public static final String KEY_TOOLTIP_BRIDGE_HINT = "oalgocraft.skills_ui.tooltip_bridge_hint";
    public static final String KEY_TOOLTIP_COST = "oalgocraft.skills_ui.tooltip_cost";
    public static final String KEY_TOOLTIP_FREE = "oalgocraft.skills_ui.tooltip_free";
    public static final String KEY_TOOLTIP_REQUIRES_SPENT = "oalgocraft.skills_ui.tooltip_requires_spent";
    public static final String KEY_TOOLTIP_LOCKED_HINT = "oalgocraft.skills_ui.tooltip_locked_hint";
    public static final String KEY_TOOLTIP_NOT_ENOUGH_POINTS = "oalgocraft.skills_ui.tooltip_not_enough_points";
    public static final String KEY_TOOLTIP_CLICK_UNLOCK = "oalgocraft.skills_ui.tooltip_click_unlock";
    public static final String KEY_TOOLTIP_ALREADY_UNLOCKED = "oalgocraft.skills_ui.tooltip_already_unlocked";

    private HudText() {}

    /** Translates {@code key} via MC 26.4 {@link I18n#get(String, Object...)}, falling back cleanly if absent. */
    public static String tr(String key, String fallback, Object... args) {
        if (key != null && !key.isBlank()) {
            try {
                String resolved = (args == null || args.length == 0)
                        ? I18n.get(key)
                        : I18n.get(key, args);
                if (resolved != null && !resolved.isBlank() && !resolved.equals(key)) {
                    return resolved;
                }
            } catch (Throwable ignored) {
                // Headless test environment or malformed format override; fall back cleanly.
            }
        }
        return formatFallback(fallback, args);
    }

    public static String branchTitle(BranchMeta branch) {
        if (branch == null) {
            return "";
        }
        return tr(branch.titleKey(), humanizeId(branch.id()));
    }

    public static String branchShort(BranchMeta branch) {
        if (branch == null) {
            return "";
        }
        String fallback = branch.id().length() >= 3
                ? branch.id().substring(0, 3).toUpperCase(Locale.ROOT)
                : branch.id().toUpperCase(Locale.ROOT);
        return tr(branch.shortKey(), fallback);
    }

    public static String branchTagline(BranchMeta branch) {
        if (branch == null) {
            return "";
        }
        return tr(branch.taglineKey(), branch.constellationName());
    }

    public static String nodeTitle(NodeMeta node, SkillDefinitionInfo definition) {
        if (definition != null && !definition.title().isBlank() && !definition.title().startsWith("oalgocraft.")) {
            return definition.title();
        }
        if (node == null) {
            return "";
        }
        return tr(node.titleKey(), humanizeId(node.id()));
    }

    public static String nodeDescription(NodeMeta node, SkillDefinitionInfo definition) {
        if (definition != null && !definition.description().isBlank()
                && !definition.description().startsWith("oalgocraft.")) {
            return definition.description();
        }
        if (node == null) {
            return "";
        }
        return tr(node.descriptionKey(), "");
    }

    public static String tierLabel(SkillTier tier) {
        SkillTier safe = tier == null ? SkillTier.MINOR : tier;
        String fallback = switch (safe) {
            case NEXUS -> "Origin Nexus";
            case MINOR -> "Minor Star";
            case NOTABLE -> "Notable Star";
            case BRIDGE -> "Cross-Branch Bridge";
            case KEYSTONE -> "Apex Keystone";
        };
        return tr(safe.translationKey(), fallback);
    }

    public static String stateLabel(SkillNodeState state, boolean modMissing) {
        if (modMissing) {
            return "Mod Missing";
        }
        SkillNodeState safe = state == null ? SkillNodeState.LOCKED : state;
        String fallback = switch (safe) {
            case UNLOCKED -> "Unlocked";
            case AFFORDABLE -> "Ready to Unlock";
            case AVAILABLE -> "Available";
            case EXCLUDED -> "Excluded";
            case LOCKED -> "Locked";
        };
        return tr(safe.translationKey(), fallback);
    }

    /** Truncates {@code text} with a clean ellipsis so it fits strictly within {@code maxWidthPx}. */
    public static String ellipsize(Font font, String text, int maxWidthPx) {
        if (text == null || text.isEmpty() || font == null || maxWidthPx <= 0) {
            return "";
        }
        if (font.width(text) <= maxWidthPx) {
            return text;
        }
        String ellipsis = "...";
        int ellipsisW = font.width(ellipsis);
        if (maxWidthPx <= ellipsisW) {
            return font.plainSubstrByWidth(text, maxWidthPx);
        }
        String trimmed = font.plainSubstrByWidth(text, maxWidthPx - ellipsisW);
        return trimmed + ellipsis;
    }

    /** Returns the trailing slice of {@code text} that fits in {@code maxWidthPx} (for active search input). */
    public static String tailFit(Font font, String text, int maxWidthPx) {
        if (text == null || text.isEmpty() || font == null || maxWidthPx <= 0) {
            return "";
        }
        if (font.width(text) <= maxWidthPx) {
            return text;
        }
        return font.plainSubstrByWidth(text, maxWidthPx, true);
    }

    public static String humanizeId(String id) {
        if (id == null || id.isBlank()) {
            return "";
        }
        String[] parts = id.split("_+");
        StringBuilder sb = new StringBuilder(id.length());
        for (String part : parts) {
            if (part.isEmpty()) {
                continue;
            }
            if (sb.length() > 0) {
                sb.append(' ');
            }
            sb.append(Character.toUpperCase(part.charAt(0)));
            if (part.length() > 1) {
                sb.append(part.substring(1).toLowerCase(Locale.ROOT));
            }
        }
        return sb.toString();
    }

    private static String formatFallback(String fallback, Object... args) {
        if (fallback == null) {
            return "";
        }
        if (args == null || args.length == 0) {
            return fallback;
        }
        try {
            return String.format(Locale.ROOT, fallback, args);
        } catch (IllegalFormatException ignored) {
            return fallback;
        }
    }
}
