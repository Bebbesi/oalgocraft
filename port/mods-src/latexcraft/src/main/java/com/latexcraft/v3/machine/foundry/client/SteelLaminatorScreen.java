package com.latexcraft.v3.machine.foundry.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.foundry.FoundryLaminatorIds;
import com.latexcraft.v3.machine.foundry.SteelLaminatorLogic;
import com.latexcraft.v3.machine.foundry.SteelLaminatorMenu;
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
 * Client-only brushed-steel &amp; obsidian-latex hydraulic press GUI screen for the
 * <strong>Steel-Rubber Laminator</strong> (MC 26.4 {@link GuiGraphicsExtractor}).
 *
 * <p>Blits {@code latexcraft:textures/gui/steel_laminator_gui.png} ({@code 256×256}): armored
 * gunmetal chassis ({@code 176×166}), animated liquid-latex bonding adhesive tank, electric FE
 * bar, hydraulic drive indicator, dual-roller compression arrow, hydraulic pressure gauge
 * ({@code 0..1000 Bar}), and crisp localized tooltips.
 */
public class SteelLaminatorScreen extends AbstractContainerScreen<SteelLaminatorMenu> {
    public static final Identifier TEXTURE = FoundryLaminatorIds.id("textures/gui/steel_laminator_gui.png");

    private static final int TEX_WIDTH = 256;
    private static final int TEX_HEIGHT = 256;

    // Destination rects aligned 1:1 with steel_laminator_gui.png
    public static final int ENERGY_X = 7;
    public static final int ENERGY_Y = 17;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int TANK_X = 17;
    public static final int TANK_Y = 17;
    public static final int TANK_W = 18;
    public static final int TANK_H = 52;

    public static final int DRIVE_X = 59;
    public static final int DRIVE_Y = 38;
    public static final int DRIVE_W = 12;
    public static final int DRIVE_H = 12;

    public static final int ARROW_X = 91;
    public static final int ARROW_Y = 37;
    public static final int ARROW_W = 26;
    public static final int ARROW_H = 12;

    public static final int PRESSURE_X = 160;
    public static final int PRESSURE_Y = 17;
    public static final int PRESSURE_W = 8;
    public static final int PRESSURE_H = 52;

    // Sprite UV origins (x >= 176)
    private static final int DRIVE_U = 176;
    private static final int DRIVE_V = 0;

    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;

    private static final int TANK_U = 176;
    private static final int TANK_V = 30;
    private static final int TANK_REPEAT_H = 40;
    private static final int TANK_RIPPLE_PERIOD = 10;

    private static final int ENERGY_U = 198;
    private static final int ENERGY_V = 30;

    private static final int PRESSURE_U = 208;
    private static final int PRESSURE_V = 30;

    private static final int COL_TITLE_TEXT = 0xFFE6EEF6;
    private static final int COL_LABEL_TEXT = 0xFFAAB4C2;
    private static final int COL_MENISCUS_LATEX = 0xEEFFFDF8;
    private static final int COL_MENISCUS_GLINT = 0xFFFFFFFF;
    private static final int COL_TANK_TICK = 0x99343C48;
    private static final int COL_TANK_TICK_HILITE = 0x33FFFFFF;
    private static final int COL_ENERGY_TICK = 0x6612242E;
    private static final int COL_PRESSURE_TICK = 0x8814222B;
    private static final int COL_ARROW_SHEEN = 0xCCD8EEFF;

    public SteelLaminatorScreen(SteelLaminatorMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 44;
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
        drawBondingTank(graphics, x + TANK_X, y + TANK_Y, nowMs);
        drawDriveIndicator(graphics, x + DRIVE_X, y + DRIVE_Y, nowMs);
        drawPressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_AMBER);
        }
        drawPressureGauge(graphics, x + PRESSURE_X, y + PRESSURE_Y, nowMs);
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            int srcV = ENERGY_V + (ENERGY_H - filled);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, srcV, ENERGY_W, filled, TEX_WIDTH, TEX_HEIGHT);

            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 1400L) * Math.PI * 2.0) / 1400.0);
            int glowAlpha = (int) (20.0 + 48.0 * pulse);
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (glowAlpha << 24) | 0x008AF8FF);
            g.fill(x, top, x + ENERGY_W, top + 1, 0xD0C8FCFF);
        }
        for (int dy = 8; dy < ENERGY_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, COL_ENERGY_TICK);
        }
    }

    private void drawBondingTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledFluid(TANK_H);
        if (filled > 0) {
            int top = y + TANK_H - filled;
            int rippleOffset = (int) ((nowMs / 230L) % TANK_RIPPLE_PERIOD);
            int destY = top;
            int remaining = filled;
            int srcOffset = rippleOffset;
            while (remaining > 0) {
                int chunk = Math.min(remaining, TANK_REPEAT_H - srcOffset);
                g.blit(
                        GuiPipeline.TEXTURED,
                        TEXTURE,
                        x, destY,
                        TANK_U, TANK_V + srcOffset,
                        TANK_W, chunk,
                        TEX_WIDTH, TEX_HEIGHT
                );
                destY += chunk;
                remaining -= chunk;
                srcOffset = 0;
            }
            g.fill(x, top, x + TANK_W, top + 1, COL_MENISCUS_LATEX);
            int step = (int) ((nowMs / 300L) % 6L);
            int glintShift = step <= 3 ? step : (6 - step);
            int glintX = x + 1 + glintShift * 3;
            g.fill(glintX, top, Math.min(x + TANK_W - 1, glintX + 4), top + 1, COL_MENISCUS_GLINT);
        }

        for (int q = 1; q <= 3; q++) {
            int tickY = y + (TANK_H * q) / 4;
            int tickW = (q == 2) ? 9 : 5;
            g.fill(x, tickY, x + tickW, tickY + 1, COL_TANK_TICK);
            if (tickY + 1 < y + TANK_H) {
                g.fill(x, tickY + 1, x + tickW - 1, tickY + 2, COL_TANK_TICK_HILITE);
            }
        }
    }

    private void drawDriveIndicator(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = this.menu.getScaledBurn(DRIVE_H);
        boolean feActive = this.menu.getProgress() > 0 && burnPx <= 0 && this.menu.getEnergy() > 0;
        int showPx = feActive ? DRIVE_H : burnPx;
        if (showPx > 0) {
            int offset = DRIVE_H - showPx;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y + offset, DRIVE_U, DRIVE_V + offset, DRIVE_W, showPx, TEX_WIDTH, TEX_HEIGHT);
            if (feActive) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 600L) * Math.PI * 2.0) / 600.0);
                int alpha = (int) (30.0 + 60.0 * pulse);
                g.fill(x + 2, y + 2, x + DRIVE_W - 2, y + DRIVE_H - 2, (alpha << 24) | 0x0066E5FF);
            }
        }
    }

    private void drawPressArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = this.menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_WIDTH, TEX_HEIGHT);
            int shaftLen = Math.min(progPx, ARROW_W - 6);
            if (shaftLen >= 4) {
                int pulseX = (int) ((nowMs / 70L) % shaftLen);
                int pulseEnd = Math.min(shaftLen, pulseX + 3);
                g.fill(x + pulseX, y + 4, x + pulseEnd, y + 5, COL_ARROW_SHEEN);
            }
        }
    }

    private void drawPressureGauge(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int pressPx = this.menu.getScaledPressure(PRESSURE_H);
        if (pressPx > 0) {
            int top = y + PRESSURE_H - pressPx;
            int srcV = PRESSURE_V + (PRESSURE_H - pressPx);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, PRESSURE_U, srcV, PRESSURE_W, pressPx, TEX_WIDTH, TEX_HEIGHT);
            if (this.menu.getPressure() >= 850) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 480L) * Math.PI * 2.0) / 480.0);
                int alpha = (int) (30.0 + 60.0 * pulse);
                g.fill(x + 1, top, x + PRESSURE_W - 1, y + PRESSURE_H, (alpha << 24) | 0x00FF8096);
            }
        }
        for (int dy = 13; dy < PRESSURE_H; dy += 13) {
            g.fill(x, y + dy, x + 4, y + dy + 1, COL_PRESSURE_TICK);
        }
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        LatexUiKit.drawCenteredTitle(
                graphics, this.font, this.title, 0, this.titleLabelY, this.imageWidth, 12, COL_TITLE_TEXT);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_LABEL_TEXT, false);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        if (!this.menu.getCarried().isEmpty()) {
            return;
        }
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();

        if (isHovering(TANK_X, TANK_Y, TANK_W, TANK_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.steel_laminator.tank").withStyle(ChatFormatting.WHITE),
                            Component.literal(this.menu.getFluidAmountMb() + " / " + this.menu.getFluidCapacityMb() + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.steel_laminator.energy").withStyle(ChatFormatting.AQUA),
                            Component.literal(this.menu.getEnergy() + " / " + this.menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(PRESSURE_X, PRESSURE_Y, PRESSURE_W, PRESSURE_H, mouseX, mouseY)) {
            int pressure = this.menu.getPressure();
            ChatFormatting color = pressure >= 850 ? ChatFormatting.LIGHT_PURPLE
                    : (pressure >= SteelLaminatorLogic.PRESS_WORK_THRESHOLD ? ChatFormatting.GREEN : ChatFormatting.GRAY);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.steel_laminator.pressure").withStyle(color),
                            Component.literal(pressure + " / " + this.menu.getMaxPressure() + " Bar")
                                    .withStyle(ChatFormatting.GRAY),
                            Component.translatable(
                                    pressure >= 850
                                            ? "gui.latexcraft.steel_laminator.pressure_overdrive"
                                            : (pressure >= SteelLaminatorLogic.PRESS_WORK_THRESHOLD
                                                    ? "gui.latexcraft.steel_laminator.pressure_ready"
                                                    : "gui.latexcraft.steel_laminator.pressure_low")
                            ).withStyle(ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int progress = this.menu.getProgress();
            int maxProgress = this.menu.getMaxProgress();
            int pct = Math.round(SteelLaminatorLogic.computeProgressRatio(progress, maxProgress) * 100.0F);
            if (progress > 0) {
                int remaining = Math.max(0, maxProgress - progress);
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.steel_laminator.progress", pct)
                                        .withStyle(ChatFormatting.AQUA),
                                Component.translatable("gui.latexcraft.steel_laminator.remaining",
                                        MoltenFoundryScreen.formatTicksAsSeconds(remaining)).withStyle(ChatFormatting.GRAY),
                                LatexUiKit.buildJeiClickHint()
                        ),
                        mouseX,
                        mouseY
                );
            } else {
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.steel_laminator.progress", 0)
                                        .withStyle(ChatFormatting.GRAY),
                                LatexUiKit.buildJeiClickHint()
                        ),
                        mouseX,
                        mouseY
                );
            }
        } else if (isHovering(DRIVE_X, DRIVE_Y, DRIVE_W, DRIVE_H, mouseX, mouseY)) {
            int burn = this.menu.getBurnTime();
            int burnPct = burn > 0
                    ? Math.round(SteelLaminatorLogic.computeProgressRatio(burn, this.menu.getBurnDuration()) * 100.0F)
                    : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.steel_laminator.fuel", burnPct)
                                    .withStyle(burn > 0 ? ChatFormatting.GOLD : ChatFormatting.GRAY),
                            Component.translatable("gui.latexcraft.steel_laminator.burn_time",
                                    MoltenFoundryScreen.formatTicksAsSeconds(burn))
                                    .withStyle(burn > 0 ? ChatFormatting.YELLOW : ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        }
    }
}
