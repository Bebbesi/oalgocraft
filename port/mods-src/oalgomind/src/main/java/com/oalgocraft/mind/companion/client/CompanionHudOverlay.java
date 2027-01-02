package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.VoiceStatus;
import java.util.List;
import java.util.Locale;
import java.util.function.ToIntFunction;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;

/**
 * Compact, crisp, non-overlapping toggleable HUD overlay showing active synced AI companions,
 * vitals, task, distance, speaking/hearing indicators, and last message snippet.
 *
 * <p>Strictly {@code 0 B/frame} steady-state HUD render via immutable-snapshot layout caching,
 * pre-allocated reusable {@link CardLayout} slots, precomputed numeric/role label tables, and
 * O(log N) binary-search text truncation. Auto-hides when no companions are active, when F1
 * hides HUD, or when the F3 debug screen is open, and clamps cleanly against the bottom hotbar
 * and top-right {@link CompanionPovHudPreview} badge.
 */
public final class CompanionHudOverlay {
    public static final Identifier LAYER_ID = Identifier.fromNamespaceAndPath("oalgomind", "companion_hud");

    static final int CARD_WIDTH = 176;
    static final int MIN_CARD_WIDTH = 132;
    static final int CARD_HEIGHT_BASE = 40;
    static final int CARD_HEIGHT_MSG = 52;
    static final int CARD_GAP = 4;
    static final int MARGIN_X = 8;
    static final int MARGIN_Y = 8;
    static final int HOTBAR_SAFE_BOTTOM_MARGIN = 46;
    static final int POV_BADGE_RESERVED_WIDTH = 156;
    static final int MAX_VISIBLE_CARDS = 4;
    static final int BAR_HEIGHT = 9;
    static final int BAR_GAP = 6;

    private static final int COLOR_BG = 0xCC0E1422;
    private static final int COLOR_HIGHLIGHT = 0x1AFFFFFF;
    private static final int COLOR_BORDER = 0x66405478;
    private static final int COLOR_TITLE = 0xFFF1F5F9;
    private static final int COLOR_ROLE_TASK = 0xFFCBD5E1;
    private static final int COLOR_META = 0xFF94A3B8;
    private static final int COLOR_SPEAKING = 0xFF38BDF8;
    private static final int COLOR_PTT = 0xFFF97316;
    private static final int COLOR_MIC = 0xFF22C55E;
    private static final int COLOR_BAR_BG = 0xFF1F2937;
    private static final int COLOR_HP_OK = 0xFF22C55E;
    private static final int COLOR_HP_LOW = 0xFFEF4444;
    private static final int COLOR_FOOD = 0xFFF59E0B;
    private static final int COLOR_MSG = 0xFF93C5FD;
    private static final int COLOR_MORE_BG = 0xAA0E1422;

    private static final String ELLIPSIS = "...";
    private static final String LABEL_PTT = "\u25CF PTT";
    private static final String LABEL_MIC = "\u25CF MIC";
    private static final String[] SPEAKING_FRAMES = {
            "\u266A .  ",
            "\u266A .. ",
            "\u266A ..."
    };
    private static final String[] FOOD_LABELS = buildFoodLabels();
    private static final String[] HP_LABELS = buildHpLabels();
    private static final String[] DIST_LABELS = buildDistLabels();
    private static final String[] MORE_LABELS = buildMoreLabels();

    private static final HudRenderCache RENDER_CACHE = new HudRenderCache();

    private CompanionHudOverlay() {
    }

    private static String[] buildFoodLabels() {
        String[] arr = new String[21];
        for (int i = 0; i < arr.length; i++) {
            arr[i] = i + "/20";
        }
        return arr;
    }

    private static String[] buildHpLabels() {
        String[] arr = new String[251];
        for (int i = 0; i < arr.length; i++) {
            arr[i] = i + " HP";
        }
        return arr;
    }

    private static String[] buildDistLabels() {
        String[] arr = new String[257];
        for (int i = 0; i < arr.length; i++) {
            arr[i] = i + "m";
        }
        return arr;
    }

    private static String[] buildMoreLabels() {
        String[] arr = new String[33];
        arr[0] = "";
        for (int i = 1; i < arr.length; i++) {
            arr[i] = "+" + i + " more";
        }
        return arr;
    }

    public static void register(RegisterHudLayersEvent event) {
        if (event != null) {
            event.registerAboveAll(LAYER_ID, CompanionHudOverlay::render);
        }
    }

    /** Clears cached layout references (called on client disconnect/reset). */
    public static void resetCache() {
        RENDER_CACHE.reset();
    }

    public static void render(GuiGraphicsExtractor gui) {
        if (gui == null || !CompanionClientBridge.isHudVisible()) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || mc.level == null) {
            return;
        }
        if (mc.gui != null && mc.gui.hud != null && mc.gui.hud.isHidden()) {
            return;
        }
        if (mc.getDebugOverlay() != null && mc.getDebugOverlay().showDebugScreen()) {
            return;
        }

        List<CompanionRosterEntry> roster = CompanionClientBridge.getRoster();
        if (roster.isEmpty()) {
            return;
        }

        Font font = mc.font;
        if (font == null) {
            return;
        }

        VoiceStatus voice = CompanionClientBridge.getVoiceStatus();
        boolean pttActive = CompanionClientBridge.isPttActive();
        boolean povBadgeActive = CompanionPovHudPreview.isEnabled();
        int screenW = gui.guiWidth();
        int screenH = gui.guiHeight();
        long tickMs = System.currentTimeMillis();

        HudRenderCache cache = RENDER_CACHE;
        // Zero-allocation fast path: check cache identity keys before creating any lambda or object.
        if (cache.rosterRef != roster
                || cache.voiceRef != voice
                || cache.pttActive != pttActive
                || cache.povBadgeActive != povBadgeActive
                || cache.fontRef != font
                || cache.screenW != screenW
                || cache.screenH != screenH) {
            recomputeLayout(cache, roster, voice, pttActive, povBadgeActive, font, screenW, screenH, font::width);
        }
        if (cache.anySpeaking) {
            updateSpeakingAnimationInPlace(cache, tickMs);
        }

        int cardW = cache.cardWidth;
        int visible = cache.visibleCount;
        for (int i = 0; i < visible; i++) {
            CardLayout card = cache.cards[i];
            int y = card.y;
            int cardH = card.height;

            // Glassmorphic dark slate card with 1px top highlight and left accent bar
            gui.fill(MARGIN_X, y, MARGIN_X + cardW, y + cardH, COLOR_BG);
            gui.fill(MARGIN_X + 3, y + 1, MARGIN_X + cardW - 1, y + 2, COLOR_HIGHLIGHT);
            gui.fill(MARGIN_X, y, MARGIN_X + 3, y + cardH, card.accentColor);
            gui.outline(MARGIN_X, y, cardW, cardH, COLOR_BORDER);

            // Header: Name + non-overlapping right badge (speaking / PTT / MIC / distance)
            gui.text(font, card.titleTruncated, MARGIN_X + 7, y + 4, COLOR_TITLE, true);
            if (card.hasRightMeta) {
                gui.text(font, card.rightMeta, card.rightX, y + 4, card.rightColor, true);
            }

            // Role badge & task/status line
            gui.text(font, card.roleTaskTruncated, MARGIN_X + 7, y + 15, COLOR_ROLE_TASK, false);

            // Crisp non-overlapping HP bar (left) + Food bar (right)
            int barY = card.barY;
            gui.fill(card.hpBarX, barY, card.hpBarX + card.hpBarW, barY + BAR_HEIGHT, COLOR_BAR_BG);
            if (card.hpFillW > 0) {
                gui.fill(card.hpBarX, barY, card.hpBarX + card.hpFillW, barY + BAR_HEIGHT, card.hpBarColor);
            }
            gui.text(font, card.hpText, card.hpBarX + 2, barY + 1, 0xFFFFFFFF, true);

            gui.fill(card.foodBarX, barY, card.foodBarX + card.foodBarW, barY + BAR_HEIGHT, COLOR_BAR_BG);
            if (card.foodFillW > 0) {
                gui.fill(card.foodBarX, barY, card.foodBarX + card.foodFillW, barY + BAR_HEIGHT, COLOR_FOOD);
            }
            gui.text(font, card.foodText, card.foodBarX + 2, barY + 1, 0xFFFFFFFF, true);

            // Optional last message snippet (cleanly spaced below bars)
            if (card.hasMsg) {
                gui.text(font, card.msgTruncated, MARGIN_X + 7, card.msgY, COLOR_MSG, false);
            }
        }

        if (cache.moreCount > 0) {
            int moreY = cache.moreY;
            gui.fill(MARGIN_X, moreY, MARGIN_X + cache.moreBoxW, moreY + 12, COLOR_MORE_BG);
            gui.outline(MARGIN_X, moreY, cache.moreBoxW, 12, COLOR_BORDER);
            gui.text(font, cache.moreText, MARGIN_X + 5, moreY + 2, COLOR_META, false);
        }
    }

    /**
     * Pure-Java steady-state cache updater used by unit tests to verify both non-overlapping card
     * layout geometry and strict {@code 0 B/frame} steady-state allocations.
     *
     * @return {@code true} on cache miss (layout recomputed), {@code false} on zero-GC cache hit
     */
    static boolean updateLayoutCache(
            HudRenderCache cache,
            List<CompanionRosterEntry> roster,
            VoiceStatus voice,
            boolean pttActive,
            boolean povBadgeActive,
            Object fontIdentity,
            int screenW,
            int screenH,
            long tickMs,
            ToIntFunction<String> widthMeasurer
    ) {
        boolean miss = cache.rosterRef != roster
                || cache.voiceRef != voice
                || cache.pttActive != pttActive
                || cache.povBadgeActive != povBadgeActive
                || cache.fontRef != fontIdentity
                || cache.screenW != screenW
                || cache.screenH != screenH;
        if (miss) {
            recomputeLayout(cache, roster, voice, pttActive, povBadgeActive,
                    fontIdentity, screenW, screenH, widthMeasurer);
        }
        if (cache.anySpeaking) {
            updateSpeakingAnimationInPlace(cache, tickMs);
        }
        return miss;
    }

    private static void recomputeLayout(
            HudRenderCache cache,
            List<CompanionRosterEntry> roster,
            VoiceStatus voice,
            boolean pttActive,
            boolean povBadgeActive,
            Object fontIdentity,
            int screenW,
            int screenH,
            ToIntFunction<String> widthMeasurer
    ) {
        if (cache.fontRef != fontIdentity) {
            for (int f = 0; f < SPEAKING_FRAMES.length; f++) {
                cache.speakingFrameWidths[f] = widthMeasurer.applyAsInt(SPEAKING_FRAMES[f]);
            }
            cache.maxSpeakingWidth = Math.max(
                    cache.speakingFrameWidths[0],
                    Math.max(cache.speakingFrameWidths[1], cache.speakingFrameWidths[2])
            );
            cache.pttWidth = widthMeasurer.applyAsInt(LABEL_PTT);
            cache.micWidth = widthMeasurer.applyAsInt(LABEL_MIC);
        }

        int cardW = computeCardWidth(screenW, povBadgeActive);
        int maxBottomY = screenH > 0
                ? Math.max(MARGIN_Y + CARD_HEIGHT_MSG + 4, screenH - HOTBAR_SAFE_BOTTOM_MARGIN)
                : Integer.MAX_VALUE;

        int innerBarSpan = cardW - 14 - BAR_GAP;
        int hpBarW = innerBarSpan / 2;
        int foodBarW = innerBarSpan - hpBarW;
        int hpBarX = MARGIN_X + 7;
        int foodBarX = hpBarX + hpBarW + BAR_GAP;

        int y = MARGIN_Y;
        int total = roster != null ? roster.size() : 0;
        int maxCards = Math.min(MAX_VISIBLE_CARDS, total);
        int visible = 0;
        boolean anySpeaking = false;

        for (int i = 0; i < maxCards; i++) {
            CompanionRosterEntry c = roster.get(i);
            boolean hasMsg = c.lastMessage() != null && !c.lastMessage().isBlank();
            int cardH = hasMsg ? CARD_HEIGHT_MSG : CARD_HEIGHT_BASE;
            // Always show at least 1 card; stop before colliding with hotbar for additional cards.
            if (visible > 0 && y + cardH > maxBottomY) {
                break;
            }

            CardLayout slot = cache.cards[visible];
            slot.y = y;
            slot.height = cardH;
            slot.accentColor = CompanionClientBridge.presetAccentColor(c.skinId());
            slot.speaking = c.speaking();
            slot.hasMsg = hasMsg;

            int rightReservedW;
            if (c.speaking()) {
                anySpeaking = true;
                slot.rightMeta = SPEAKING_FRAMES[0];
                slot.rightColor = COLOR_SPEAKING;
                slot.hasRightMeta = true;
                slot.rightX = MARGIN_X + cardW - cache.speakingFrameWidths[0] - 5;
                // Reserve width of widest speaking animation frame so title never shifts or overlaps
                rightReservedW = cache.maxSpeakingWidth;
            } else if (pttActive || (c.voiceHearing() && voice != null && voice.hearingEnabled() && !voice.mutedByMe())) {
                slot.rightMeta = pttActive ? LABEL_PTT : LABEL_MIC;
                slot.rightColor = pttActive ? COLOR_PTT : COLOR_MIC;
                slot.hasRightMeta = true;
                int rw = pttActive ? cache.pttWidth : cache.micWidth;
                slot.rightX = MARGIN_X + cardW - rw - 5;
                rightReservedW = rw;
            } else if (c.distance() >= 0.0) {
                String distTxt = formatDistLabel(c.distance());
                int rw = widthMeasurer.applyAsInt(distTxt);
                slot.rightMeta = distTxt;
                slot.rightColor = COLOR_META;
                slot.hasRightMeta = true;
                slot.rightX = MARGIN_X + cardW - rw - 5;
                rightReservedW = rw;
            } else {
                slot.rightMeta = "";
                slot.rightColor = COLOR_META;
                slot.hasRightMeta = false;
                slot.rightX = MARGIN_X + cardW - 5;
                rightReservedW = 0;
            }

            int maxTitleW = Math.max(32, cardW - 12 - (slot.hasRightMeta ? rightReservedW + 6 : 0));
            slot.titleTruncated = truncateWithMeasurer(c.name(), maxTitleW, widthMeasurer);

            String task = (c.activeTask() != null && !c.activeTask().isBlank())
                    ? c.activeTask()
                    : (c.statusText() != null ? c.statusText() : "");
            String rolePrefix = formatRolePrefix(c.role());
            String roleLine = task.isEmpty() ? rolePrefix : (rolePrefix + task);
            slot.roleTaskTruncated = truncateWithMeasurer(roleLine, cardW - 12, widthMeasurer);

            slot.barY = y + 26;
            slot.hpBarX = hpBarX;
            slot.hpBarW = hpBarW;
            float hpFrac = clamp01(c.health() / Math.max(1.0f, c.maxHealth()));
            slot.hpFillW = Math.round(hpBarW * hpFrac);
            slot.hpBarColor = hpFrac < 0.35f ? COLOR_HP_LOW : COLOR_HP_OK;
            slot.hpText = truncateWithMeasurer(formatHpLabel(c.health()), hpBarW - 4, widthMeasurer);

            slot.foodBarX = foodBarX;
            slot.foodBarW = foodBarW;
            float foodFrac = clamp01(c.foodLevel() / 20.0f);
            slot.foodFillW = Math.round(foodBarW * foodFrac);
            slot.foodText = truncateWithMeasurer(formatFoodLabel(c.foodLevel()), foodBarW - 4, widthMeasurer);

            slot.msgY = y + 39;
            if (hasMsg) {
                slot.msgTruncated = truncateWithMeasurer("\"" + c.lastMessage() + "\"", cardW - 12, widthMeasurer);
            } else {
                slot.msgTruncated = "";
            }

            y += cardH + CARD_GAP;
            visible++;
        }

        int hidden = Math.max(0, total - visible);
        cache.moreCount = hidden;
        if (hidden > 0) {
            String moreTxt = formatMoreLabel(hidden);
            cache.moreText = moreTxt;
            cache.moreY = y;
            cache.moreBoxW = Math.min(cardW, Math.max(58, widthMeasurer.applyAsInt(moreTxt) + 10));
        } else {
            cache.moreText = "";
            cache.moreY = y;
            cache.moreBoxW = 0;
        }

        cache.rosterRef = roster;
        cache.voiceRef = voice;
        cache.pttActive = pttActive;
        cache.povBadgeActive = povBadgeActive;
        cache.fontRef = fontIdentity;
        cache.screenW = screenW;
        cache.screenH = screenH;
        cache.cardWidth = cardW;
        cache.visibleCount = visible;
        cache.anySpeaking = anySpeaking;
        cache.lastSpeakingFrame = anySpeaking ? 0 : -1;
    }

    /** Zero-allocation in-place speaking animation frame update (cycles every 180 ms). */
    private static void updateSpeakingAnimationInPlace(HudRenderCache cache, long tickMs) {
        int frame = (int) ((Math.max(0L, tickMs) / 180L) % 3L);
        if (frame == cache.lastSpeakingFrame) {
            return;
        }
        cache.lastSpeakingFrame = frame;
        String label = SPEAKING_FRAMES[frame];
        int rightX = MARGIN_X + cache.cardWidth - cache.speakingFrameWidths[frame] - 5;
        int visible = cache.visibleCount;
        for (int i = 0; i < visible; i++) {
            CardLayout slot = cache.cards[i];
            if (slot.speaking) {
                slot.rightMeta = label;
                slot.rightX = rightX;
            }
        }
    }

    static int computeCardWidth(int screenW, boolean povBadgeActive) {
        if (screenW <= 0) {
            return CARD_WIDTH;
        }
        if (povBadgeActive && screenW < CARD_WIDTH + POV_BADGE_RESERVED_WIDTH + MARGIN_X * 2) {
            return Math.max(MIN_CARD_WIDTH, screenW - POV_BADGE_RESERVED_WIDTH - MARGIN_X * 2);
        }
        return Math.min(CARD_WIDTH, Math.max(MIN_CARD_WIDTH, screenW - MARGIN_X * 2));
    }

    static String formatHpLabel(float health) {
        if (!Float.isFinite(health) || health <= 0.0f) {
            return HP_LABELS[0];
        }
        int rounded = Math.round(health);
        if (rounded >= 0 && rounded < HP_LABELS.length) {
            return HP_LABELS[rounded];
        }
        return rounded + " HP";
    }

    static String formatFoodLabel(int foodLevel) {
        int clamped = Math.max(0, Math.min(20, foodLevel));
        return FOOD_LABELS[clamped];
    }

    static String formatDistLabel(double distance) {
        if (!Double.isFinite(distance) || distance < 0.0) {
            return "";
        }
        long rounded = Math.round(distance);
        if (rounded >= 0L && rounded < DIST_LABELS.length) {
            return DIST_LABELS[(int) rounded];
        }
        return rounded + "m";
    }

    static String formatMoreLabel(int extraCount) {
        if (extraCount <= 0) {
            return "";
        }
        if (extraCount < MORE_LABELS.length) {
            return MORE_LABELS[extraCount];
        }
        return "+" + extraCount + " more";
    }

    static String formatRolePrefix(String role) {
        if (role == null || role.isEmpty()) {
            return "[AI] ";
        }
        return switch (role) {
            case "assistant", "ASSISTANT" -> "[ASSISTANT] ";
            case "architect", "ARCHITECT" -> "[ARCHITECT] ";
            case "engineer", "ENGINEER" -> "[ENGINEER] ";
            case "guard", "GUARD" -> "[GUARD] ";
            case "builder", "BUILDER" -> "[BUILDER] ";
            case "scout", "SCOUT" -> "[SCOUT] ";
            case "miner", "MINER" -> "[MINER] ";
            case "tester", "TESTER" -> "[TESTER] ";
            case "custom", "CUSTOM" -> "[CUSTOM] ";
            case "companion", "COMPANION" -> "[COMPANION] ";
            default -> "[" + role.toUpperCase(Locale.ROOT) + "] ";
        };
    }

    /**
     * O(log N) binary-search text truncation replacing the legacy O(N^2) char-by-char string
     * concatenation loop.
     */
    static String truncateWithMeasurer(String text, int maxWidth, ToIntFunction<String> widthMeasurer) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (widthMeasurer.applyAsInt(text) <= maxWidth) {
            return text;
        }
        int target = Math.max(0, maxWidth - widthMeasurer.applyAsInt(ELLIPSIS));
        if (target <= 0) {
            return ELLIPSIS;
        }
        int lo = 0;
        int hi = text.length();
        while (lo < hi) {
            int mid = (lo + hi + 1) >>> 1;
            if (widthMeasurer.applyAsInt(text.substring(0, mid)) <= target) {
                lo = mid;
            } else {
                hi = mid - 1;
            }
        }
        return lo == 0 ? ELLIPSIS : text.substring(0, lo) + ELLIPSIS;
    }

    private static float clamp01(float v) {
        if (Float.isNaN(v)) {
            return 0.0f;
        }
        return Math.max(0.0f, Math.min(1.0f, v));
    }

    /** Pre-allocated reusable layout slot for one companion HUD card. */
    static final class CardLayout {
        int y;
        int height;
        int accentColor;
        boolean speaking;
        boolean hasRightMeta;
        boolean hasMsg;
        String titleTruncated = "";
        String rightMeta = "";
        int rightX;
        int rightColor;
        String roleTaskTruncated = "";
        int barY;
        int hpBarX;
        int hpBarW;
        int hpFillW;
        int hpBarColor;
        String hpText = "";
        int foodBarX;
        int foodBarW;
        int foodFillW;
        String foodText = "";
        int msgY;
        String msgTruncated = "";

        void reset() {
            y = 0;
            height = 0;
            speaking = false;
            hasRightMeta = false;
            hasMsg = false;
            titleTruncated = "";
            rightMeta = "";
            roleTaskTruncated = "";
            hpText = "";
            foodText = "";
            msgTruncated = "";
        }
    }

    /** Mutable per-frame HUD layout cache holding 4 pre-allocated {@link CardLayout} instances. */
    static final class HudRenderCache {
        List<CompanionRosterEntry> rosterRef;
        VoiceStatus voiceRef;
        boolean pttActive;
        boolean povBadgeActive;
        Object fontRef;
        int screenW = -1;
        int screenH = -1;
        int cardWidth = CARD_WIDTH;
        int visibleCount = 0;
        boolean anySpeaking = false;
        int lastSpeakingFrame = -1;
        int moreCount = 0;
        int moreY = 0;
        int moreBoxW = 0;
        String moreText = "";
        final int[] speakingFrameWidths = new int[SPEAKING_FRAMES.length];
        int maxSpeakingWidth = 0;
        int pttWidth = 0;
        int micWidth = 0;
        final CardLayout[] cards = new CardLayout[MAX_VISIBLE_CARDS];

        HudRenderCache() {
            for (int i = 0; i < MAX_VISIBLE_CARDS; i++) {
                cards[i] = new CardLayout();
            }
        }

        void reset() {
            rosterRef = null;
            voiceRef = null;
            pttActive = false;
            povBadgeActive = false;
            fontRef = null;
            screenW = -1;
            screenH = -1;
            visibleCount = 0;
            anySpeaking = false;
            lastSpeakingFrame = -1;
            moreCount = 0;
            moreText = "";
            for (int i = 0; i < MAX_VISIBLE_CARDS; i++) {
                cards[i].reset();
            }
        }
    }
}
