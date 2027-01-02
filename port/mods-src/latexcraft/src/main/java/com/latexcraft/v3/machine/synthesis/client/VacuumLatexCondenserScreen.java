package com.latexcraft.v3.machine.synthesis.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
import com.latexcraft.v3.machine.synthesis.SynthesisMath;
import com.latexcraft.v3.machine.synthesis.VacuumCondenserLogic;
import com.latexcraft.v3.machine.synthesis.VacuumLatexCondenserMenu;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.util.Util;
import net.minecraft.world.entity.player.Inventory;

/**
 * Brushed-steel &amp; luminescent teal GUI screen for the <strong>Vacuum Latex Condenser</strong>
 * ({@code textures/gui/vacuum_condenser_gui.png}).
 */
public class VacuumLatexCondenserScreen extends AbstractContainerScreen<VacuumLatexCondenserMenu> {
    public static final Identifier TEXTURE = SynthesisIdsV3.id("textures/gui/vacuum_condenser_gui.png");

    private static final int TEX_W = 256;
    private static final int TEX_H = 256;

    public static final int ENERGY_X = 7;
    public static final int ENERGY_Y = 18;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int TANK_X = 18;
    public static final int TANK_Y = 18;
    public static final int TANK_W = 16;
    public static final int TANK_H = 52;

    public static final int TELEMETRY_X = 40;
    public static final int TELEMETRY_Y = 17;
    public static final int TELEMETRY_W = 66;
    public static final int TELEMETRY_H = 30;

    public static final int MODE_BTN_X = 40;
    public static final int MODE_BTN_Y = 51;
    public static final int MODE_BTN_W = 66;
    public static final int MODE_BTN_H = 18;

    public static final int ARROW_X = 112;
    public static final int ARROW_Y = 24;
    public static final int ARROW_W = 24;
    public static final int ARROW_H = 12;

    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;
    private static final int TANK_U = 176;
    private static final int TANK_V = 30;
    private static final int TANK_REPEAT_H = 40;
    private static final int TANK_RIPPLE_PERIOD = 10;
    private static final int ENERGY_U = 196;
    private static final int ENERGY_V = 30;
    private static final int BTN_U = 176;
    private static final int BTN_IDLE_V = 84;
    private static final int BTN_HOVER_V = 104;

    private static final int COL_TITLE = 0xFF9DF8E0;
    private static final int COL_LABEL = 0xFF9BB4B0;

    public VacuumLatexCondenserScreen(VacuumLatexCondenserMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 36;
        this.titleLabelY = 5;
        this.inventoryLabelX = 8;
        this.inventoryLabelY = 74;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor g) {
        super.extractBackground(g);
        int x = this.leftPos;
        int y = this.topPos;
        long nowMs = Util.getMillis();

        g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, 0.0F, 0.0F, this.imageWidth, this.imageHeight, TEX_W, TEX_H);

        drawEnergyBar(g, x + ENERGY_X, y + ENERGY_Y, nowMs);
        drawFluidTank(g, x + TANK_X, y + TANK_Y, nowMs);
        drawPearlProgress(g, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, g.mouseX(), g.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(g, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_EMERALD);
        }
        drawTelemetryPanel(g, x + TELEMETRY_X, y + TELEMETRY_Y);
        drawModeButton(g, x + MODE_BTN_X, y + MODE_BTN_Y, g.mouseX(), g.mouseY());
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, ENERGY_V + (ENERGY_H - filled),
                    ENERGY_W, filled, TEX_W, TEX_H);
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 900L) * Math.PI * 2.0) / 900.0);
            int alpha = (int) (30.0 + 70.0 * pulse);
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (alpha << 24) | 0x0082FFDC);
        }
    }

    private void drawFluidTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledFluid(TANK_H);
        if (filled > 0) {
            int top = y + TANK_H - filled;
            int ripple = (int) ((nowMs / 220L) % TANK_RIPPLE_PERIOD);
            int destY = top;
            int rem = filled;
            int srcOff = ripple;
            while (rem > 0) {
                int chunk = Math.min(rem, TANK_REPEAT_H - srcOff);
                g.blit(GuiPipeline.TEXTURED, TEXTURE, x, destY, TANK_U, TANK_V + srcOff,
                        TANK_W, chunk, TEX_W, TEX_H);
                destY += chunk;
                rem -= chunk;
                srcOff = 0;
            }
            g.fill(x, top, x + TANK_W, top + 1, 0xEEFFFDF8);
        }
        for (int q = 1; q <= 3; q++) {
            int ty = y + (TANK_H * q) / 4;
            g.fill(x, ty, x + (q == 2 ? 8 : 5), ty + 1, 0x99233D3A);
        }
    }

    private void drawPearlProgress(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = menu.getScaledPearlProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_W, TEX_H);
            int shaft = Math.min(progPx, ARROW_W - 6);
            if (shaft >= 4) {
                int pulseX = (int) ((nowMs / 75L) % shaft);
                g.fill(x + pulseX, y + 4, x + Math.min(shaft, pulseX + 4), y + 6, 0xD8B4FFEE);
            }
        }
    }

    private void drawTelemetryPanel(GuiGraphicsExtractor g, int x, int y) {
        int maxW = TELEMETRY_W - 6;
        int rate = menu.getHarvestRateMbPerSec();
        String rateStr = rate + " mB/s";
        int rateCol = rate > 0 ? (menu.isOverclocked() ? 0xFF55FFCC : 0xFF9DF8E0) : 0xFF6B7B78;
        LatexUiKit.drawEllipsizedText(g, this.font, Component.literal(rateStr), x + 3, y + 4, maxW, rateCol);

        String envStr = (menu.isInLatexDimension() ? "DIM " : "")
                + "T:" + menu.getDetectedTreeCount()
                + " L:" + menu.getDetectedLiquidCount();
        LatexUiKit.drawEllipsizedText(g, this.font, Component.literal(envStr), x + 3, y + 16, maxW, 0xFF95AEB5);
    }

    private void drawModeButton(GuiGraphicsExtractor g, int x, int y, int mouseX, int mouseY) {
        boolean hovered = mouseX >= x && mouseX < x + MODE_BTN_W && mouseY >= y && mouseY < y + MODE_BTN_H;
        g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, BTN_U, hovered ? BTN_HOVER_V : BTN_IDLE_V,
                MODE_BTN_W, MODE_BTN_H, TEX_W, TEX_H);

        VacuumCondenserLogic.CondenserMode mode = menu.getMode();
        Component label = Component.translatable("gui.latexcraft.vacuum_condenser.mode." + mode.translationSuffix());
        LatexUiKit.drawCenteredTitle(g, this.font, label, x, y + 5, MODE_BTN_W, 2, hovered ? 0xFFFFFFFF : 0xFFC8F7EA);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean isDoubleClick) {
        if (event.isLeftMouse()) {
            int bx = this.leftPos + MODE_BTN_X;
            int by = this.topPos + MODE_BTN_Y;
            if (event.x() >= bx && event.x() < bx + MODE_BTN_W
                    && event.y() >= by && event.y() < by + MODE_BTN_H) {
                if (this.minecraft != null && this.minecraft.gameMode != null) {
                    this.minecraft.gameMode.handleInventoryButtonClick(
                            this.menu.containerId, VacuumCondenserLogic.BUTTON_CYCLE_MODE);
                    Minecraft.getInstance().getSoundManager().play(
                            SimpleSoundInstance.forUI(SoundEvents.UI_BUTTON_CLICK, 1.0F, 0.55F));
                    return true;
                }
            }
        }
        return super.mouseClicked(event, isDoubleClick);
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        LatexUiKit.drawCenteredTitle(
                graphics, this.font, this.title, 0, this.titleLabelY, this.imageWidth, 12, COL_TITLE);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_LABEL, false);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        if (!this.menu.getCarried().isEmpty()) {
            return;
        }
        int mx = graphics.mouseX();
        int my = graphics.mouseY();

        if (isHovering(TANK_X, TANK_Y, TANK_W, TANK_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.vacuum_condenser.tank")
                                    .withStyle(ChatFormatting.WHITE),
                            Component.literal(menu.getFluidAmountMb() + " / " + menu.getFluidCapacityMb() + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.vacuum_condenser.energy")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.literal(menu.getEnergy() + " / " + menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY),
                            Component.translatable(menu.isOverclocked()
                                    ? "gui.latexcraft.vacuum_condenser.overclock_on"
                                    : "gui.latexcraft.vacuum_condenser.overclock_off")
                                    .withStyle(menu.isOverclocked() ? ChatFormatting.GREEN : ChatFormatting.DARK_GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(TELEMETRY_X, TELEMETRY_Y, TELEMETRY_W, TELEMETRY_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.vacuum_condenser.intake_title")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.translatable("gui.latexcraft.vacuum_condenser.rate",
                                    menu.getHarvestRateMbPerSec()).withStyle(ChatFormatting.GREEN),
                            Component.translatable("gui.latexcraft.vacuum_condenser.sources",
                                    menu.getDetectedTreeCount(), menu.getDetectedLiquidCount())
                                    .withStyle(ChatFormatting.GRAY),
                            Component.translatable(menu.isInLatexDimension()
                                    ? "gui.latexcraft.vacuum_condenser.dim_active"
                                    : "gui.latexcraft.vacuum_condenser.dim_inactive")
                                    .withStyle(menu.isInLatexDimension() ? ChatFormatting.LIGHT_PURPLE : ChatFormatting.DARK_GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(MODE_BTN_X, MODE_BTN_Y, MODE_BTN_W, MODE_BTN_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.vacuum_condenser.mode_title")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.translatable("gui.latexcraft.vacuum_condenser.mode_click_hint")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mx, my)) {
            int pct = Math.round(SynthesisMath.computeRatio(menu.getPearlProgress(), menu.getPearlMaxProgress()) * 100.0F);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.vacuum_condenser.pearl_progress", pct)
                                    .withStyle(ChatFormatting.GREEN),
                            LatexUiKit.buildJeiClickHint()
                    ),
                    mx, my
            );
        }
    }
}
