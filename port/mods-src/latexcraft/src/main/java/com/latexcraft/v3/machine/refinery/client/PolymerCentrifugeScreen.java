package com.latexcraft.v3.machine.refinery.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeLogic;
import com.latexcraft.v3.machine.refinery.PolymerCentrifugeMenu;
import com.latexcraft.v3.machine.refinery.RefineryIds;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.Util;
import net.minecraft.world.entity.player.Inventory;

/**
 * Custom dark-obsidian &amp; neon-cyan studio GUI for the Polymer Centrifuge &amp; Ore Refinery
 * ({@code textures/gui/polymer_centrifuge_gui.png}).
 *
 * <p>Displays dual fluid tanks (input + separated output) with live fluid color tinting and
 * animated meniscus, FE power gauge, furnace flame, live animated spinning rotor indicator,
 * progress bar, RPM meter, and rich tooltips.
 */
public final class PolymerCentrifugeScreen extends AbstractContainerScreen<PolymerCentrifugeMenu> {
    public static final Identifier TEXTURE = RefineryIds.id("textures/gui/polymer_centrifuge_gui.png");

    private static final int TEX_W = 256;
    private static final int TEX_H = 256;

    // Destination rectangles aligned 1:1 with polymer_centrifuge_gui.png
    public static final int ENERGY_X = 6;
    public static final int ENERGY_Y = 17;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int IN_TANK_X = 16;
    public static final int IN_TANK_Y = 17;
    public static final int TANK_W = 16;
    public static final int TANK_H = 52;

    public static final int OUT_TANK_X = 152;
    public static final int OUT_TANK_Y = 17;

    public static final int FLAME_X = 42;
    public static final int FLAME_Y = 39;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ROTOR_X = 68;
    public static final int ROTOR_Y = 20;
    public static final int ROTOR_SIZE = 20;

    public static final int ARROW_X = 64;
    public static final int ARROW_Y = 44;
    public static final int ARROW_W = 28;
    public static final int ARROW_H = 12;

    public static final int RPM_X = 64;
    public static final int RPM_Y = 59;
    public static final int RPM_W = 28;
    public static final int RPM_H = 5;

    // JEI click area spans rotor + progress arrow cleanly
    public static final int JEI_CLICK_X = 63;
    public static final int JEI_CLICK_Y = 19;
    public static final int JEI_CLICK_W = 30;
    public static final int JEI_CLICK_H = 38;

    // Sprite UV origins in the right atlas strip (x >= 176)
    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;
    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;
    private static final int TANK_SHEEN_U = 176;
    private static final int TANK_SHEEN_V = 30;
    private static final int ENERGY_U = 196;
    private static final int ENERGY_V = 30;
    private static final int RPM_U = 206;
    private static final int RPM_V = 30;

    private static final int COL_TITLE = 0xFFE6F4FA;
    private static final int COL_INV_LABEL = 0xFFAAB6C6;
    private static final int COL_TICK = 0x99384252;
    private static final int COL_TICK_HI = 0x33FFFFFF;
    private static final int COL_ROTOR_RING = 0xFF283546;
    private static final int COL_ROTOR_HUB = 0xFFCBD9E8;

    public PolymerCentrifugeScreen(PolymerCentrifugeMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 8;
        this.titleLabelY = 5;
        this.inventoryLabelX = 8;
        this.inventoryLabelY = 74;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor graphics) {
        super.extractBackground(graphics);
        int x = this.leftPos;
        int y = this.topPos;
        long nowMs = Util.getMillis();

        // Main 176x166 obsidian-steel centrifuge chassis
        graphics.blit(
                GuiPipeline.TEXTURED,
                TEXTURE,
                x, y,
                0.0F, 0.0F,
                this.imageWidth, this.imageHeight,
                TEX_W, TEX_H
        );

        drawEnergyBar(graphics, x + ENERGY_X, y + ENERGY_Y, nowMs);
        drawDynamicFluidTank(graphics, x + IN_TANK_X, y + IN_TANK_Y,
                this.menu.getScaledInputFluid(TANK_H), this.menu.getInputFluidKind(), nowMs);
        drawDynamicFluidTank(graphics, x + OUT_TANK_X, y + OUT_TANK_Y,
                this.menu.getScaledOutputFluid(TANK_H), this.menu.getOutputFluidKind(), nowMs);
        drawFlame(graphics, x + FLAME_X, y + FLAME_Y, nowMs);
        drawAnimatedRotor(graphics, x + ROTOR_X, y + ROTOR_Y, nowMs);
        drawProgressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(JEI_CLICK_X, JEI_CLICK_Y, JEI_CLICK_W, JEI_CLICK_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + JEI_CLICK_X, y + JEI_CLICK_Y, JEI_CLICK_W, JEI_CLICK_H, LatexUiKit.COL_ACCENT_CYAN);
        }
        drawRpmBar(graphics, x + RPM_X, y + RPM_Y, nowMs);
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            int srcV = ENERGY_V + (ENERGY_H - filled);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, srcV, ENERGY_W, filled, TEX_W, TEX_H);

            boolean active = this.menu.getRpm() > 0 && this.menu.getBurnTime() <= 0;
            double phase = ((nowMs % (active ? 800L : 1800L)) * (Math.PI * 2.0)) / (active ? 800.0 : 1800.0);
            int alpha = (int) ((active ? 40.0 : 16.0) + (active ? 64.0 : 24.0) * (0.5 + 0.5 * Math.sin(phase)));
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (alpha << 24) | 0x00A6FAFF);
            g.fill(x, top, x + ENERGY_W, top + 1, 0xE8D4FCFF);
        }
        for (int dy = 8; dy < ENERGY_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, 0x6610202A);
        }
    }

    private void drawDynamicFluidTank(
            GuiGraphicsExtractor g, int x, int y, int filledPx, int fluidKind, long nowMs
    ) {
        if (filledPx > 0 && fluidKind != RefineryIds.FLUID_KIND_EMPTY) {
            int top = y + TANK_H - filledPx;
            int baseColor = RefineryIds.fluidKindArgb(fluidKind);
            int r = ARGB.red(baseColor);
            int gr = ARGB.green(baseColor);
            int b = ARGB.blue(baseColor);

            // Base fluid column with subtle vertical depth gradient & animated horizontal ripple bands
            int darkCol = ARGB.color(255, Math.max(0, r - 28), Math.max(0, gr - 28), Math.max(0, b - 24));
            int hiCol = ARGB.color(255, Math.min(255, r + 32), Math.min(255, gr + 32), Math.min(255, b + 32));
            g.fill(x, top, x + TANK_W, y + TANK_H, baseColor);
            g.fill(x, top, x + 2, y + TANK_H, darkCol);
            g.fill(x + TANK_W - 2, top, x + TANK_W, y + TANK_H, darkCol);
            g.fill(x + 3, top, x + 6, y + TANK_H, hiCol);

            // Gentle animated liquid swirl bands
            int ripple = (int) ((nowMs / 180L) % 8L);
            int bandCol = ARGB.color(56, Math.min(255, r + 60), Math.min(255, gr + 60), Math.min(255, b + 60));
            for (int row = y + TANK_H - 1 - ripple; row >= top; row -= 8) {
                g.fill(x + 1, row, x + TANK_W - 1, row + 1, bandCol);
            }

            // Glass highlight strip overlay from sprite sheet
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, TANK_SHEEN_U, TANK_SHEEN_V + (TANK_H - filledPx),
                    TANK_W, filledPx, TEX_W, TEX_H);

            // Glossy shifting top meniscus
            int meniscus = ARGB.color(235, Math.min(255, r + 85), Math.min(255, gr + 85), Math.min(255, b + 85));
            g.fill(x, top, x + TANK_W, top + 1, meniscus);
            int glintShift = (int) ((nowMs / 260L) % 6L);
            int gx = x + 1 + (glintShift <= 3 ? glintShift : 6 - glintShift) * 2;
            g.fill(gx, top, gx + 4, top + 1, 0xEEFFFFFF);
        }

        // Sight-glass measurement ticks
        for (int q = 1; q <= 3; q++) {
            int ty = y + (TANK_H * q) / 4;
            int tw = (q == 2) ? 8 : 5;
            g.fill(x, ty, x + tw, ty + 1, COL_TICK);
            if (ty + 1 < y + TANK_H) {
                g.fill(x, ty + 1, x + tw - 1, ty + 2, COL_TICK_HI);
            }
        }
    }

    private void drawFlame(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = this.menu.getScaledBurn(FLAME_H);
        if (burnPx > 0) {
            int off = FLAME_H - burnPx;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y + off, FLAME_U, FLAME_V + off, FLAME_W, burnPx, TEX_W, TEX_H);
            if (burnPx >= 5) {
                double f = 0.5 + 0.5 * Math.sin(((nowMs % 400L) * Math.PI * 2.0) / 400.0);
                int a = (int) (36.0 + 64.0 * f);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (a << 24) | 0x00FFF6CC);
            }
        }
    }

    private void drawAnimatedRotor(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int cx = x + ROTOR_SIZE / 2;
        int cy = y + ROTOR_SIZE / 2;
        int rpm = this.menu.getRpm();

        // Recessed circular drum housing
        g.fill(x + 3, y + 1, x + ROTOR_SIZE - 3, y + ROTOR_SIZE - 1, COL_ROTOR_RING);
        g.fill(x + 1, y + 3, x + ROTOR_SIZE - 1, y + ROTOR_SIZE - 3, COL_ROTOR_RING);
        g.fill(x + 3, y + 3, x + ROTOR_SIZE - 3, y + ROTOR_SIZE - 3, 0xFF10151F);

        // Compute spin angle proportional to live RPM
        double speed = rpm > 0 ? (0.002 + 0.018 * ((double) rpm / PolymerCentrifugeLogic.MAX_RPM)) : 0.0;
        double angle = rpm > 0 ? (nowMs * speed) : 0.0;

        int bladeColor = rpm >= PolymerCentrifugeLogic.OPERATING_RPM
                ? 0xFF42E8F5
                : (rpm > 0 ? 0xFF39A8B8 : 0xFF5A687A);
        int tipColor = rpm >= PolymerCentrifugeLogic.MAX_RPM - 500 ? 0xFFFFC95C : 0xFFB8F8FF;

        // Draw 4 symmetric rotating turbine blades
        for (int b = 0; b < 4; b++) {
            double theta = angle + b * (Math.PI * 0.5);
            double dx = Math.cos(theta);
            double dy = Math.sin(theta);
            for (int r = 2; r <= 7; r++) {
                int px = (int) Math.round(cx + dx * r);
                int py = (int) Math.round(cy + dy * r);
                g.fill(px - 1, py, px + 1, py + 1, r >= 6 ? tipColor : bladeColor);
            }
        }

        // Brushed titanium center hub
        g.fill(cx - 2, cy - 2, cx + 2, cy + 2, COL_ROTOR_HUB);
        g.fill(cx - 1, cy - 1, cx + 1, cy + 1, rpm > 0 ? 0xFF2BF0FF : 0xFF2A3240);
    }

    private void drawProgressArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = this.menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_W, TEX_H);
            int shaft = Math.min(progPx, ARROW_W - 6);
            if (shaft >= 4) {
                int pulse = (int) ((nowMs / 70L) % shaft);
                g.fill(x + pulse, y + 4, x + Math.min(shaft, pulse + 3), y + 5, 0xCCD2FAFF);
            }
        }
    }

    private void drawRpmBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int rpmPx = this.menu.getScaledRpm(RPM_W);
        if (rpmPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, RPM_U, RPM_V, rpmPx, RPM_H, TEX_W, TEX_H);
            if (this.menu.getRpm() >= PolymerCentrifugeLogic.OPERATING_RPM) {
                double p = 0.5 + 0.5 * Math.sin(((nowMs % 600L) * Math.PI * 2.0) / 600.0);
                int a = (int) (40.0 + 70.0 * p);
                g.fill(x, y, x + rpmPx, y + 1, (a << 24) | 0x00FFF2AA);
            }
        }
        // Operating threshold notch at 50% (6,000 RPM)
        int opX = x + (RPM_W * PolymerCentrifugeLogic.OPERATING_RPM) / PolymerCentrifugeLogic.MAX_RPM;
        g.fill(opX, y, opX + 1, y + RPM_H, 0xAAFFFFFF);
    }

    public static String formatTicksAsSeconds(int ticks) {
        if (ticks <= 0) {
            return "0.0";
        }
        int tenths = (ticks * 10 + 10) / 20;
        return (tenths / 10) + "." + (tenths % 10);
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        LatexUiKit.drawCenteredTitle(
                graphics, this.font, this.title, 0, this.titleLabelY, this.imageWidth, 12, COL_TITLE);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_INV_LABEL, false);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        if (!this.menu.getCarried().isEmpty()) {
            return;
        }
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();

        if (isHovering(IN_TANK_X, IN_TANK_Y, TANK_W, TANK_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.polymer_centrifuge.input_tank")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.translatable(RefineryIds.fluidKindTranslationKey(this.menu.getInputFluidKind()))
                                    .withStyle(ChatFormatting.WHITE),
                            Component.literal(this.menu.getInputFluidMb() + " / "
                                    + PolymerCentrifugeLogic.INPUT_TANK_CAPACITY_MB + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(OUT_TANK_X, OUT_TANK_Y, TANK_W, TANK_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.polymer_centrifuge.output_tank")
                                    .withStyle(ChatFormatting.LIGHT_PURPLE),
                            Component.translatable(RefineryIds.fluidKindTranslationKey(this.menu.getOutputFluidKind()))
                                    .withStyle(ChatFormatting.WHITE),
                            Component.literal(this.menu.getOutputFluidMb() + " / "
                                    + PolymerCentrifugeLogic.OUTPUT_TANK_CAPACITY_MB + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.refinery.energy").withStyle(ChatFormatting.AQUA),
                            Component.literal(this.menu.getEnergy() + " / " + this.menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(ROTOR_X, ROTOR_Y, ROTOR_SIZE, ROTOR_SIZE, mouseX, mouseY)
                || isHovering(RPM_X, RPM_Y, RPM_W, RPM_H, mouseX, mouseY)) {
            int rpm = this.menu.getRpm();
            ChatFormatting rpmColor = rpm >= PolymerCentrifugeLogic.OPERATING_RPM
                    ? ChatFormatting.AQUA : ChatFormatting.GOLD;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.polymer_centrifuge.rpm", rpm, PolymerCentrifugeLogic.MAX_RPM)
                                    .withStyle(rpmColor),
                            Component.translatable("gui.latexcraft.polymer_centrifuge.rpm_operating",
                                    PolymerCentrifugeLogic.OPERATING_RPM).withStyle(ChatFormatting.GRAY),
                            LatexUiKit.buildJeiClickHint()
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int prog = this.menu.getProgress();
            int max = this.menu.getMaxProgress();
            int pct = Math.round(PolymerCentrifugeLogic.computeRatio(prog, max) * 100.0F);
            int rem = Math.max(0, max - prog);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.polymer_centrifuge.progress", pct)
                                    .withStyle(ChatFormatting.AQUA),
                            Component.translatable("gui.latexcraft.refinery.remaining", formatTicksAsSeconds(rem))
                                    .withStyle(ChatFormatting.GRAY),
                            LatexUiKit.buildJeiClickHint()
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mouseX, mouseY)) {
            int burn = this.menu.getBurnTime();
            int pct = burn > 0 ? Math.round(PolymerCentrifugeLogic.computeRatio(burn, this.menu.getBurnDuration()) * 100.0F) : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.refinery.fuel", pct)
                                    .withStyle(burn > 0 ? ChatFormatting.GOLD : ChatFormatting.GRAY),
                            Component.translatable("gui.latexcraft.refinery.burn_time", formatTicksAsSeconds(burn))
                                    .withStyle(burn > 0 ? ChatFormatting.YELLOW : ChatFormatting.DARK_GRAY)
                    ),
                    mouseX, mouseY
            );
        }
    }
}
