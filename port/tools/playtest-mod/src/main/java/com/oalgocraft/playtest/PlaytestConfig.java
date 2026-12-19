package com.oalgocraft.playtest;

import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * Runtime flags, arena geometry, and safety blacklists for the temporary playtest harness.
 * Both features default to {@code false} so dropping the jar in without JVM properties is a no-op.
 */
public final class PlaytestConfig {
    public static final String PROP_PLAYTEST = "oalgocraft.playtest";
    public static final String PROP_PROFILE_STARTUP = "oalgocraft.profileStartup";
    public static final String PROP_PROFILE_MIN_MS = "oalgocraft.profileStartup.minMs";
    public static final String PROP_PHASE = "oalgocraft.playtest.phase";
    public static final String PROP_USE = "oalgocraft.playtest.use";
    public static final String PROP_RESET_CHECKPOINT = "oalgocraft.playtest.resetCheckpoint";

    public static final boolean PLAYTEST_ENABLED = Boolean.getBoolean(PROP_PLAYTEST);
    public static final boolean PROFILE_STARTUP_ENABLED = Boolean.getBoolean(PROP_PROFILE_STARTUP);
    public static final long PROFILE_MIN_MS = parseLong(PROP_PROFILE_MIN_MS, 250L, 1L, 600_000L);
    public static final String PHASE_FILTER = System.getProperty(PROP_PHASE, "").trim().toLowerCase(Locale.ROOT);
    public static final boolean USE_ENABLED = !"false".equalsIgnoreCase(System.getProperty(PROP_USE, "true"));
    public static final boolean RESET_CHECKPOINT = Boolean.getBoolean(PROP_RESET_CHECKPOINT);

    public static final int ARENA_ORIGIN_X = 2;
    public static final int ARENA_ORIGIN_Y = 200;
    public static final int ARENA_ORIGIN_Z = 2;
    public static final int BATCH_COLS = 8;
    public static final int BATCH_ROWS = 2;
    public static final int BATCH_SIZE = BATCH_COLS * BATCH_ROWS; // 16
    public static final int SLOT_SPACING = 4;

    public static final int BLOCK_TICK_WAIT = 6;
    public static final int CLIENT_BE_SYNC_TIMEOUT_TICKS = 10;
    public static final int ENTITY_TICK_WAIT = 5;
    public static final int DIM_TICK_WAIT = 10;
    public static final int MENU_FRAMES_TARGET = 2;
    public static final int MENU_TIMEOUT_TICKS = 35;
    public static final long MENU_TIMEOUT_MIN_MS = 3000L;
    public static final int INITIAL_DELAY_TICKS = 100;
    public static final int INITIAL_CLIENT_TICKS_REQUIRED = 10;
    public static final int PAUSE_SCREEN_DISMISS_TICKS = 5;
    public static final int ITEM_BATCH_PER_TICK = 250;
    public static final int RECIPE_BATCH_PER_TICK = 250;
    public static final int PROGRESS_FLUSH_INTERVAL = 25;

    public static final Set<String> ENTITY_SKIP_EXACT = Set.of(
            "minecraft:player",
            "minecraft:lightning_bolt",
            "minecraft:end_crystal",
            "minecraft:wither",
            "minecraft:ender_dragon",
            "minecraft:tnt",
            "minecraft:tnt_minecart",
            "minecraft:falling_block",
            "minecraft:area_effect_cloud",
            "minecraft:marker",
            "minecraft:interaction",
            "minecraft:block_display",
            "minecraft:item_display",
            "minecraft:text_display",
            "minecraft:experience_orb",
            "minecraft:fishing_bobber",
            "minecraft:eye_of_ender",
            "minecraft:ominous_item_spawner"
    );

    private static final Pattern ENTITY_SKIP_PATTERN = Pattern.compile(
            "(nuke|nuclear|bomb|missile|explosion|black_hole|singularity_burst|meteor|chaos_guardian|lightning|torpedo|warhead|grenade)",
            Pattern.CASE_INSENSITIVE
    );

    private static final Pattern BLOCK_SKIP_PLACE_PATTERN = Pattern.compile(
            "(tnt|nuke|nuclear|explosive|bomb|detonator|dynamite|(^|[:_])c4($|_)|fission|fusion_reactor|reactor_core|chaos_crystal|bed$|_bed$|respawn_anchor|portal|command_block|jigsaw|structure_block|end_gateway|(^|[:_])spawner$|trial_spawner|wither_skeleton_skull|black_hole|(^|:)debug_)",
            Pattern.CASE_INSENSITIVE
    );

    /**
     * MenuTypes known to intentionally lack a {@code MenuScreens} constructor and therefore
     * recorded as expected {@code SKIP} rather than {@code FAIL} during the audit.
     */
    public static final Map<String, String> MENU_SCREEN_SKIP_REASONS = Map.of(
            "environmental:slabfish_inventory", "opened via custom packet OpenSlabfishInventoryPayload",
            "draconicevolution:energy_crystal", "unused 0-caller dead stub MenuType",
            "brandonscore:player_access", "unported/disabled admin command MenuType stub, 0 screen classes"
    );

    private static final Pattern BLOCK_SKIP_USE_PATTERN = Pattern.compile(
            "(tnt|nuke|nuclear|explosive|bomb|mine_|reactor|fission|fusion|chaos|bed$|_bed$|respawn_anchor|portal|command|jigsaw|structure|gateway|spawner|wither|black_hole|detonator|dynamite|(^|[:_])c4($|_)|waystone|teleport|warp|campfire|bell$|note_block|jukebox)",
            Pattern.CASE_INSENSITIVE
    );

    private PlaytestConfig() {
    }

    public static boolean isPhaseEnabled(String phase) {
        if (PHASE_FILTER.isEmpty() || "all".equals(PHASE_FILTER)) {
            return true;
        }
        for (String part : PHASE_FILTER.split(",")) {
            if (part.trim().equals(phase)) {
                return true;
            }
        }
        return false;
    }

    public static boolean shouldSkipEntity(String entityId) {
        if (entityId == null || entityId.isEmpty()) {
            return true;
        }
        return ENTITY_SKIP_EXACT.contains(entityId) || ENTITY_SKIP_PATTERN.matcher(entityId).find();
    }

    public static boolean shouldSkipBlockPlace(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return true;
        }
        return BLOCK_SKIP_PLACE_PATTERN.matcher(blockId).find();
    }

    public static boolean shouldSkipBlockUse(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return true;
        }
        return shouldSkipBlockPlace(blockId) || BLOCK_SKIP_USE_PATTERN.matcher(blockId).find();
    }

    public static String menuScreenSkipReason(String menuId) {
        if (menuId == null || menuId.isEmpty()) {
            return null;
        }
        return MENU_SCREEN_SKIP_REASONS.get(menuId);
    }

    public static int slotX(int slot) {
        return ARENA_ORIGIN_X + (slot % BATCH_COLS) * SLOT_SPACING;
    }

    public static int slotZ(int slot) {
        return ARENA_ORIGIN_Z + (slot / BATCH_COLS) * SLOT_SPACING;
    }

    private static long parseLong(String prop, long fallback, long min, long max) {
        String raw = System.getProperty(prop);
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            long v = Long.parseLong(raw.trim());
            return Math.max(min, Math.min(max, v));
        } catch (NumberFormatException ignored) {
            return fallback;
        }
    }
}
