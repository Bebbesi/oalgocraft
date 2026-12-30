package com.oalgocraft.client.nametag;

import java.lang.ref.WeakReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.chat.Component;
import net.minecraft.world.scores.DisplaySlot;
import net.minecraft.world.scores.Objective;
import net.minecraft.world.scores.ReadOnlyScoreInfo;
import net.minecraft.world.scores.Scoreboard;

public final class VrcHudOverlay {
    private static WeakReference<Component> lastDisplayNameCompRef;
    private static String lastDisplayNameStr;
    private static int lastHealthRounded = Integer.MIN_VALUE;
    private static String lastHealthText = "20 HEALTH";
    private static int lastScoreValue = Integer.MIN_VALUE;
    private static WeakReference<Component> lastScoreLabelCompRef;
    private static String lastScoreText;

    private VrcHudOverlay() {}

    public static String resolvePlayerName(Minecraft mc) {
        if (mc != null) {
            if (mc.player != null) {
                Component dispComp = mc.player.getDisplayName();
                if (dispComp != null) {
                    Component cached = lastDisplayNameCompRef != null ? lastDisplayNameCompRef.get() : null;
                    if (cached == dispComp && lastDisplayNameStr != null) {
                        return lastDisplayNameStr;
                    }
                    String disp = dispComp.getString();
                    if (disp != null && !disp.isBlank()) {
                        lastDisplayNameCompRef = new WeakReference<>(dispComp);
                        lastDisplayNameStr = disp;
                        return disp;
                    }
                }
            }
            if (mc.getUser() != null && mc.getUser().getName() != null && !mc.getUser().getName().isBlank()) {
                return mc.getUser().getName();
            }
        }
        return "Player";
    }

    public static String resolveBelowName(Minecraft mc) {
        if (mc != null && mc.player != null) {
            LocalPlayer player = mc.player;
            if (mc.level != null) {
                Scoreboard board = mc.level.getScoreboard();
                Objective obj = board.getDisplayObjective(DisplaySlot.BELOW_NAME);
                if (obj != null) {
                    ReadOnlyScoreInfo info = board.getPlayerScoreInfo(player, obj);
                    if (info != null) {
                        int score = info.value();
                        Component labelComp = obj.getDisplayName();
                        Component cachedLabel = lastScoreLabelCompRef != null ? lastScoreLabelCompRef.get() : null;
                        if (score == lastScoreValue && labelComp == cachedLabel && lastScoreText != null) {
                            return lastScoreText;
                        }
                        String label = labelComp.getString();
                        if (label != null && !label.isBlank()) {
                            String formatted = score + " " + label;
                            lastScoreValue = score;
                            lastScoreLabelCompRef = new WeakReference<>(labelComp);
                            lastScoreText = formatted;
                            return formatted;
                        }
                    }
                }
            }
            int hp = Math.round(player.getHealth());
            if (hp != lastHealthRounded) {
                lastHealthRounded = hp;
                lastHealthText = hp + " HEALTH";
            }
            return lastHealthText;
        }
        return "20 HEALTH";
    }

    public static void drawThemedPanel(GuiGraphicsExtractor g, Font font, int x, int y, int w, int h, UiTheme theme, boolean showTag) {
        g.fill(x, y, x + w, y + h, theme.panelBgArgb);
        if (theme.scanlines) {
            for (int sy = y + 2; sy < y + h - 1; sy += 3) {
                g.fill(x + 1, sy, x + w - 1, sy + 1, 0x14FFFFFF);
            }
        }
        int topThick = theme.cyberBrackets ? 2 : 1;
        g.fill(x, y, x + w, y + topThick, theme.accentPrimaryArgb);
        g.fill(x, y + h - 1, x + w, y + h, theme.accentSecondaryArgb);

        if (theme.cyberBrackets) {
            int len = 8;
            int thick = 2;
            int p = theme.accentPrimaryArgb;
            int s = theme.accentSecondaryArgb;
            g.fill(x, y, x + len, y + thick, p);
            g.fill(x, y, x + thick, y + len, p);
            g.fill(x + w - len, y, x + w, y + thick, s);
            g.fill(x + w - thick, y, x + w, y + len, s);
            g.fill(x, y + h - thick, x + len, y + h, s);
            g.fill(x, y + h - len, x + thick, y + h, s);
            g.fill(x + w - len, y + h - thick, x + w, y + h, p);
            g.fill(x + w - thick, y + h - len, x + w, y + h, p);
        }

        if (showTag && !theme.badgeTag.isEmpty() && font != null) {
            g.pose().pushMatrix();
            g.pose().translate((float) (x + 5), (float) (y + 3));
            g.pose().scale(0.55f, 0.55f);
            g.text(font, theme.badgeTag, 0, 0, 0xDD000000 | (theme.accentPrimaryArgb & 0x00FFFFFF), false);
            g.pose().popMatrix();
        }
    }

    public static void renderCenteredPreview(GuiGraphicsExtractor graphics, Minecraft mc, Font font, int centerX, int centerY) {
        NameTagTweakConfig.ConfigSnapshot cfg = NameTagTweakConfig.snapshot();
        float renderScale = Math.max(0.40f, Math.min(1.85f, cfg.scale() / 0.62f));
        renderScaledNameplate(graphics, font, centerX, centerY, resolvePlayerName(mc), resolveBelowName(mc), renderScale, true, cfg);
    }

    public static void renderCornerBadge(GuiGraphicsExtractor graphics, Minecraft mc, Font font) {
        if (mc == null || font == null) return;
        NameTagTweakConfig.ConfigSnapshot cfg = NameTagTweakConfig.snapshot();
        UiTheme theme = cfg.uiTheme();
        String name = resolvePlayerName(mc);
        String sub = resolveBelowName(mc);
        float renderScale = Math.max(0.45f, Math.min(1.25f, cfg.scale() / 0.62f));
        int maxTextW = Math.max(font.width(name), font.width(sub));
        float iconExtra = cfg.vrcVoiceIcon() ? (22.0f + Math.max(0.0f, cfg.voiceIconOffsetX())) : 0.0f;
        int cardW = Math.max(104, Math.round((maxTextW + 30 + iconExtra) * Math.min(1.05f, Math.max(0.85f, renderScale))));
        int cardH = theme.cyberBrackets ? 48 : 44;
        int x = 10, y = 10;
        drawThemedPanel(graphics, font, x, y, cardW, cardH, theme, true);
        int cx = x + (cardW - Math.round(iconExtra * 0.4f)) / 2;
        int cy = y + cardH / 2 + (theme.cyberBrackets ? 3 : 1);
        renderScaledNameplate(graphics, font, cx, cy, name, sub, renderScale, false, cfg);
    }

    private static void renderScaledNameplate(
        GuiGraphicsExtractor graphics, Font font, int anchorX, int anchorY,
        String name, String sub, float renderScale, boolean animateWhenIdle,
        NameTagTweakConfig.ConfigSnapshot cfg
    ) {
        int nw = font.width(name);
        int sw = font.width(sub);
        int dy = Math.round(cfg.pillOffsetY() * 0.6f);
        int nameY = -12 + dy;
        int subY = 4 + dy;

        graphics.pose().pushMatrix();
        graphics.pose().translate((float) anchorX, (float) anchorY);
        graphics.pose().scale(renderScale, renderScale);

        drawLine(graphics, font, 0, nameY, name, nw, cfg);
        drawLine(graphics, font, 0, subY, sub, sw, cfg);

        if (cfg.vrcVoiceIcon()) {
            int ix = nw / 2 + 10 + Math.round(cfg.voiceIconOffsetX() * 0.8f);
            int iy = nameY - 3;
            graphics.blitSprite(GuiPipeline.TEXTURED, VrcIconHelper.currentSelfVoiceSprite(animateWhenIdle), ix, iy, 14, 14);
        }

        graphics.pose().popMatrix();
    }

    private static void drawLine(GuiGraphicsExtractor g, Font font, int cx, int y, String text, int tw,
                                 NameTagTweakConfig.ConfigSnapshot cfg) {
        int pad = 9, h = 14;
        int x1 = cx - tw / 2 - pad;
        int x2 = cx + tw / 2 + pad;
        if (cfg.backgroundOpacity() > 0.01f) {
            int a = Math.min(255, Math.max(0, Math.round(cfg.backgroundOpacity() * 255.0f)));
            g.fill(x1 + 2, y - 2, x2 - 2, y + 10, a << 24);
        }
        if (cfg.vrcPillStyle()) {
            UiTheme theme = cfg.uiTheme();
            int tint = cfg.plateTintArgb(1.0f);
            int cap = 14;
            int midW = Math.max(2, (x2 - x1) - cap * 2);
            int py = y - 3;
            g.blitSprite(GuiPipeline.TEXTURED, VrcIconHelper.plateLeftId(theme), x1, py, cap, h, tint);
            g.blitSprite(GuiPipeline.TEXTURED, VrcIconHelper.plateMidId(theme), x1 + cap - 1, py, midW + 2, h, tint);
            g.blitSprite(GuiPipeline.TEXTURED, VrcIconHelper.plateRightId(theme), x1 + cap + midW, py, cap, h, tint);
        }
        int textArgb = 0xFF000000 | cfg.effectiveTextRgb();
        g.text(font, text, cx - tw / 2, y, textArgb, cfg.dropShadow());
    }
}
