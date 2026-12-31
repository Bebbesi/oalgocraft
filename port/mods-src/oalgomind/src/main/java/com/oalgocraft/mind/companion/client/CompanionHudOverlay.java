package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.VoiceStatus;
import java.util.List;
import java.util.Locale;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;

/**
 * Compact toggleable HUD overlay showing active synced AI companions, vitals, task, distance,
 * speaking/hearing indicators, and last message snippet. Auto-hides when no companions are active,
 * when F1 hides HUD, or when the F3 debug screen is open.
 */
public final class CompanionHudOverlay {
    public static final Identifier LAYER_ID = Identifier.fromNamespaceAndPath("oalgomind", "companion_hud");

    private static final int CARD_WIDTH = 176;
    private static final int CARD_GAP = 4;
    private static final int MARGIN_X = 8;
    private static final int MARGIN_Y = 8;
    private static final int MAX_VISIBLE_CARDS = 4;

    private CompanionHudOverlay() {
    }

    public static void register(RegisterHudLayersEvent event) {
        event.registerAboveAll(LAYER_ID, CompanionHudOverlay::render);
    }

    public static void render(GuiGraphicsExtractor gui) {
        if (!CompanionClientBridge.isHudVisible()) {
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
        VoiceStatus voice = CompanionClientBridge.getVoiceStatus();
        boolean pttActive = CompanionClientBridge.isPttActive();
        long tickMs = System.currentTimeMillis();

        int y = MARGIN_Y;
        int shown = Math.min(MAX_VISIBLE_CARDS, roster.size());
        for (int i = 0; i < shown; i++) {
            CompanionRosterEntry c = roster.get(i);
            boolean hasMsg = c.lastMessage() != null && !c.lastMessage().isBlank();
            int cardH = hasMsg ? 52 : 41;

            int accent = CompanionClientBridge.presetAccentColor(c.skinId());
            // Glassmorphic dark slate card with left accent bar
            gui.fill(MARGIN_X, y, MARGIN_X + CARD_WIDTH, y + cardH, 0xCC0E1422);
            gui.fill(MARGIN_X, y, MARGIN_X + 3, y + cardH, accent);
            gui.outline(MARGIN_X, y, CARD_WIDTH, cardH, 0x66405478);

            // Header: [AI] Name + distance + speaking/hearing badge
            String title = truncate(font, c.name(), 96);
            gui.text(font, title, MARGIN_X + 7, y + 4, 0xFFF1F5F9, true);

            String rightMeta = "";
            int rightColor = 0xFF94A3B8;
            if (c.speaking()) {
                int frame = (int) ((tickMs / 180L) % 3L);
                rightMeta = switch (frame) {
                    case 0 -> "\u266A .  ";
                    case 1 -> "\u266A .. ";
                    default -> "\u266A ...";
                };
                rightColor = 0xFF38BDF8;
            } else if (pttActive || (c.voiceHearing() && voice.hearingEnabled() && !voice.mutedByMe())) {
                rightMeta = pttActive ? "\u25CF PTT" : "\u25CF MIC";
                rightColor = pttActive ? 0xFFF97316 : 0xFF22C55E;
            } else if (c.distance() >= 0.0) {
                rightMeta = String.format(Locale.ROOT, "%.0fm", c.distance());
            }
            if (!rightMeta.isEmpty()) {
                int rw = font.width(rightMeta);
                gui.text(font, rightMeta, MARGIN_X + CARD_WIDTH - rw - 5, y + 4, rightColor, true);
            }

            // Role badge & task/status line
            String task = (c.activeTask() != null && !c.activeTask().isBlank())
                    ? c.activeTask()
                    : c.statusText();
            String roleLine = "[" + c.role().toUpperCase(Locale.ROOT) + "] " + task;
            gui.text(font, truncate(font, roleLine, CARD_WIDTH - 12), MARGIN_X + 7, y + 15, 0xFFCBD5E1, false);

            // Compact HP bar (left) + Food bar (right)
            int barY = y + 27;
            int barW = 76;
            int barH = 6;
            float hpFrac = clamp01(c.health() / Math.max(1.0f, c.maxHealth()));
            gui.fill(MARGIN_X + 7, barY, MARGIN_X + 7 + barW, barY + barH, 0xFF1F2937);
            gui.fill(MARGIN_X + 7, barY, MARGIN_X + 7 + Math.round(barW * hpFrac), barY + barH,
                    hpFrac < 0.35f ? 0xFFEF4444 : 0xFF22C55E);
            String hpTxt = String.format(Locale.ROOT, "%.0f HP", c.health());
            gui.text(font, hpTxt, MARGIN_X + 9, barY - 1, 0xFFFFFFFF, true);

            int foodX = MARGIN_X + 7 + barW + 8;
            float foodFrac = clamp01(c.foodLevel() / 20.0f);
            gui.fill(foodX, barY, foodX + barW, barY + barH, 0xFF1F2937);
            gui.fill(foodX, barY, foodX + Math.round(barW * foodFrac), barY + barH, 0xFFF59E0B);
            String foodTxt = c.foodLevel() + "/20";
            gui.text(font, foodTxt, foodX + 2, barY - 1, 0xFFFFFFFF, true);

            // Optional last message snippet
            if (hasMsg) {
                gui.text(font, truncate(font, "\"" + c.lastMessage() + "\"", CARD_WIDTH - 12),
                        MARGIN_X + 7, y + 38, 0xFF93C5FD, false);
            }

            y += cardH + CARD_GAP;
        }

        if (roster.size() > MAX_VISIBLE_CARDS) {
            gui.fill(MARGIN_X, y, MARGIN_X + 74, y + 12, 0xAA0E1422);
            gui.text(font, "+" + (roster.size() - MAX_VISIBLE_CARDS) + " more",
                    MARGIN_X + 5, y + 2, 0xFF94A3B8, false);
        }
    }

    private static float clamp01(float v) {
        if (Float.isNaN(v)) {
            return 0.0f;
        }
        return Math.max(0.0f, Math.min(1.0f, v));
    }

    private static String truncate(Font font, String text, int maxWidth) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (font.width(text) <= maxWidth) {
            return text;
        }
        String ell = "...";
        int target = Math.max(0, maxWidth - font.width(ell));
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < text.length(); i++) {
            char ch = text.charAt(i);
            if (font.width(sb.toString() + ch) > target) {
                break;
            }
            sb.append(ch);
        }
        return sb.append(ell).toString();
    }
}
