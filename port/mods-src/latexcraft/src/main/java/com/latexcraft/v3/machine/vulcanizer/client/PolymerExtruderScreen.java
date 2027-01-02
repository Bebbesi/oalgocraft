package com.latexcraft.v3.machine.vulcanizer.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.vulcanizer.PolymerExtruderLogic;
import com.latexcraft.v3.machine.vulcanizer.PolymerExtruderMenu;
import com.latexcraft.v3.machine.vulcanizer.VulcanizerExtruderIds;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Util;
import net.minecraft.world.entity.player.Inventory;

/**
 * Dark-glossy chrome-cyan hydraulic press GUI screen for the V3 High-Pressure Polymer Extruder
 * (MC 26.4 {@link GuiGraphicsExtractor} + {@link GuiPipeline#TEXTURED}).
 */
public class PolymerExtruderScreen extends AbstractContainerScreen<PolymerExtruderMenu> {
    public static final Identifier TEXTURE =
            VulcanizerExtruderIds.id("textures/gui/polymer_extruder_gui.png");

    private static final int TEX_WIDTH = 256;
    private static final int TEX_HEIGHT = 256;

    // Exact widget coordinates aligned 1:1 to polymer_extruder_gui.png
    public static final int ENERGY_X = 8;
    public static final int ENERGY_Y = 16;
    public static final int ENERGY_W = 8;
    public static final int ENERGY_H = 54;

    public static final int PRESSURE_X = 22;
    public static final int PRESSURE_Y = 16;
    public static final int PRESSURE_W = 10;
    public static final int PRESSURE_H = 54;

    public static final int FLAME_X = 59;
    public static final int FLAME_Y = 37;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ARROW_X = 92;
    public static final int ARROW_Y = 28;
    public static final int ARROW_W = 26;
    public static final int ARROW_H = 12;

    public static final int PRESSURE_BADGE_X = 126;
    public static final int PRESSURE_BADGE_Y = 52;
    public static final int PRESSURE_BADGE_W = 38;
    public static final int PRESSURE_BADGE_H = 14;

    // Exact UV origins in polymer_extruder_gui.png
    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;

    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;

    private static final int ENERGY_U = 176;
    private static final int ENERGY_V = 30;

    private static final int PRESSURE_U = 190;
    private static final int PRESSURE_V = 30;

    private static final int COL_TITLE_TEXT = 0xFFE6F4FA;
    private static final int COL_LABEL_TEXT = 0xFFA2B2C2;
    private static final int COL_ENERGY_TICK = 0x6612242E;
    private static final int COL_PRESSURE_TICK = 0x88242C3A;
    private static final int COL_ARROW_SHEEN = 0xCCE0FBFF;

    public PolymerExtruderScreen(
            PolymerExtruderMenu menu, Inventory playerInventory, Component title
    ) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 40;
        this.titleLabelY = 5;
        this.inventoryLabelX = 8;
        this.inventoryLabelY = 73;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor graphics) {
        super.extractBackground(graphics);
        int x = this.leftPos;
        int y = this.topPos;
        long nowMs = Util.getMillis();

        graphics.blit(
                GuiPipeline.TEXTURED,
                TEXTURE,
                x, y,
                0.0F, 0.0F,
                this.imageWidth, this.imageHeight,
                TEX_WIDTH, TEX_HEIGHT
        );

        drawEnergyBar(graphics, x + ENERGY_X, y + ENERGY_Y, nowMs);
        drawPressureGauge(graphics, x + PRESSURE_X, y + PRESSURE_Y, nowMs);
        drawFlameIndicator(graphics, x + FLAME_X, y + FLAME_Y, nowMs);
        drawProgressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_CYAN);
        }
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            int srcV = ENERGY_V + (ENERGY_H - filled);
            g.blit(
                    GuiPipeline.TEXTURED,
                    TEXTURE,
                    x, top,
                    ENERGY_U, srcV,
                    ENERGY_W, filled,
                    TEX_WIDTH, TEX_HEIGHT
            );
            boolean feActive = isRunningOnFe();
            long periodMs = feActive ? 800L : 1800L;
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % periodMs) * (Math.PI * 2.0)) / periodMs);
            int alpha = feActive ? (int) (36.0 + 70.0 * pulse) : (int) (14.0 + 26.0 * pulse);
            g.fill(x + 2, top, x + 5, y + ENERGY_H, (alpha << 24) | 0x00A8FAFF);
            g.fill(x, top, x + ENERGY_W, top + 1, feActive ? 0xF0D8FDFF : 0xB89AF4FF);
        }
        for (int dy = 9; dy < ENERGY_H; dy += 9) {
            g.fill(x, y + dy, x + 4, y + dy + 1, COL_ENERGY_TICK);
        }
    }

    private void drawPressureGauge(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledPressure(PRESSURE_H);
        if (filled > 0) {
            int top = y + PRESSURE_H - filled;
            int srcV = PRESSURE_V + (PRESSURE_H - filled);
            g.blit(
                    GuiPipeline.TEXTURED,
                    TEXTURE,
                    x, top,
                    PRESSURE_U, srcV,
                    PRESSURE_W, filled,
                    TEX_WIDTH, TEX_HEIGHT
            );
            if (this.menu.getPressure() >= PolymerExtruderLogic.OVERDRIVE_PRESSURE_THRESHOLD) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 520L) * (Math.PI * 2.0)) / 520.0);
                int alpha = (int) (40.0 + 75.0 * pulse);
                g.fill(x + 2, top, x + PRESSURE_W - 2, y + PRESSURE_H, (alpha << 24) | 0x00FF64D8);
            }
            g.fill(x, top, x + PRESSURE_W, top + 1, 0xEEFFFFFF);
        }
        for (int q = 1; q <= 4; q++) {
            int tickY = y + (PRESSURE_H * q) / 5;
            int tickW = (q == 1) ? PRESSURE_W : 4;
            int tickColor = (q == 1) ? 0xCCFF4088 : COL_PRESSURE_TICK;
            g.fill(x, tickY, x + tickW, tickY + 1, tickColor);
        }
    }

    private void drawFlameIndicator(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = this.menu.getScaledBurn(FLAME_H);
        if (burnPx > 0) {
            int offset = FLAME_H - burnPx;
            g.blit(
                    GuiPipeline.TEXTURED,
                    TEXTURE,
                    x, y + offset,
                    FLAME_U, FLAME_V + offset,
                    FLAME_W, burnPx,
                    TEX_WIDTH, TEX_HEIGHT
            );
            if (burnPx >= 5) {
                double flicker = 0.5 + 0.5 * Math.sin(((nowMs % 420L) * (Math.PI * 2.0)) / 420.0);
                int alpha = (int) (35.0 + 68.0 * flicker);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (alpha << 24) | 0x00D6F8FF);
            }
        }
    }

    private void drawProgressArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = this.menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(
                    GuiPipeline.TEXTURED,
                    TEXTURE,
                    x, y,
                    ARROW_U, ARROW_V,
                    progPx, ARROW_H,
                    TEX_WIDTH, TEX_HEIGHT
            );
            int shaftLen = Math.min(progPx, ARROW_W - 6);
            if (shaftLen >= 4) {
                int pulseX = (int) ((nowMs / 70L) % shaftLen);
                int pulseEnd = Math.min(shaftLen, pulseX + 3);
                g.fill(x + pulseX, y + 4, x + pulseEnd, y + 5, COL_ARROW_SHEEN);
            }
        }
    }

    private boolean isRunningOnFe() {
        return this.menu.getProgress() > 0 && this.menu.getBurnTime() <= 0 && this.menu.getEnergy() > 0;
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        LatexUiKit.drawCenteredTitle(
                graphics, this.font, this.title, 0, 5, this.imageWidth, 12, COL_TITLE_TEXT);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_LABEL_TEXT, false);

        // Live hydraulic bar readout LCD badge
        int pressure = this.menu.getPressure();
        int badgeColor = pressure >= PolymerExtruderLogic.OVERDRIVE_PRESSURE_THRESHOLD
                ? 0xFFFF6CD8
                : (pressure >= 250 ? 0xFF66E8FF : 0xFF8A98A8);
        String barStr = pressure + "b";
        int textW = this.font.width(barStr);
        int textX = PRESSURE_BADGE_X + Math.max(2, (PRESSURE_BADGE_W - textW) / 2);
        graphics.text(this.font, Component.literal(barStr), textX, PRESSURE_BADGE_Y + 3, badgeColor, false);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        if (!this.menu.getCarried().isEmpty()) {
            return;
        }
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();

        if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.polymer_extruder.energy")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.literal(this.menu.getEnergy() + " / " + this.menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(PRESSURE_X, PRESSURE_Y, PRESSURE_W, PRESSURE_H, mouseX, mouseY)
                || isHovering(PRESSURE_BADGE_X, PRESSURE_BADGE_Y, PRESSURE_BADGE_W, PRESSURE_BADGE_H, mouseX, mouseY)) {
            int p = this.menu.getPressure();
            boolean overdrive = p >= PolymerExtruderLogic.OVERDRIVE_PRESSURE_THRESHOLD;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.polymer_extruder.pressure")
                                    .withStyle(overdrive ? ChatFormatting.LIGHT_PURPLE : ChatFormatting.AQUA),
                            Component.literal(p + " / " + this.menu.getMaxPressure() + " bar")
                                    .withStyle(ChatFormatting.GRAY),
                            Component.translatable(overdrive
                                    ? "gui.latexcraft.polymer_extruder.pressure_overdrive"
                                    : "gui.latexcraft.polymer_extruder.pressure_hint")
                                    .withStyle(overdrive ? ChatFormatting.LIGHT_PURPLE : ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int progress = this.menu.getProgress();
            int maxProgress = this.menu.getMaxProgress();
            int pct = Math.round(PolymerExtruderLogic.computeProgressRatio(progress, maxProgress) * 100.0F);
            int remainingTicks = Math.max(0, maxProgress - progress);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    progress > 0
                            ? List.of(
                                    Component.translatable("gui.latexcraft.polymer_extruder.progress", pct)
                                            .withStyle(ChatFormatting.AQUA),
                                    Component.translatable("gui.latexcraft.polymer_extruder.remaining",
                                            IndustrialVulcanizerScreen.formatTicksAsSeconds(remainingTicks))
                                            .withStyle(ChatFormatting.GRAY),
                                    LatexUiKit.buildJeiClickHint()
                            )
                            : List.of(
                                    Component.translatable("gui.latexcraft.polymer_extruder.progress", 0)
                                            .withStyle(ChatFormatting.GRAY),
                                    LatexUiKit.buildJeiClickHint()
                            ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mouseX, mouseY)) {
            int burnTime = this.menu.getBurnTime();
            int burnPct = burnTime > 0
                    ? Math.round(PolymerExtruderLogic.computeProgressRatio(burnTime, this.menu.getBurnDuration()) * 100.0F)
                    : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    burnTime > 0
                            ? List.of(
                                    Component.translatable("gui.latexcraft.polymer_extruder.fuel", burnPct)
                                            .withStyle(ChatFormatting.GOLD),
                                    Component.translatable("gui.latexcraft.polymer_extruder.burn_time",
                                            IndustrialVulcanizerScreen.formatTicksAsSeconds(burnTime))
                                            .withStyle(ChatFormatting.YELLOW)
                            )
                            : List.of(Component.translatable(isRunningOnFe()
                                    ? "gui.latexcraft.polymer_extruder.fe_powered"
                                    : "gui.latexcraft.polymer_extruder.idle")
                                    .withStyle(isRunningOnFe() ? ChatFormatting.AQUA : ChatFormatting.DARK_GRAY)),
                    mouseX,
                    mouseY
            );
        }
    }
}
