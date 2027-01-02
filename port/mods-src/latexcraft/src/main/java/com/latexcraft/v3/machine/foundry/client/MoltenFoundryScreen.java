package com.latexcraft.v3.machine.foundry.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.foundry.FoundryLaminatorIds;
import com.latexcraft.v3.machine.foundry.MoltenFoundryLogic;
import com.latexcraft.v3.machine.foundry.MoltenFoundryMenu;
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
 * Client-only dark-crimson-glossy textured GUI screen for the <strong>Molten Latex Foundry</strong>
 * (MC 26.4 {@link GuiGraphicsExtractor} + {@link GuiPipeline#TEXTURED}).
 *
 * <p>Blits the 256×256 crucible atlas from {@code latexcraft:textures/gui/molten_foundry_gui.png}:
 * obsidian-crimson beveled panel ({@code 176×166}), animated molten black-latex lava reservoir
 * with pulsing glowing crimson veins, electric FE induction bar, volcanic hearth flame, molten
 * pouring progress arrow, crucible temperature thermometer ({@code 20°C..1600°C}), and hover tooltips.
 */
public class MoltenFoundryScreen extends AbstractContainerScreen<MoltenFoundryMenu> {
    public static final Identifier TEXTURE = FoundryLaminatorIds.id("textures/gui/molten_foundry_gui.png");

    private static final int TEX_WIDTH = 256;
    private static final int TEX_HEIGHT = 256;

    // Destination rects relative to (leftPos, topPos) — aligned 1:1 with molten_foundry_gui.png
    public static final int ENERGY_X = 7;
    public static final int ENERGY_Y = 17;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int TANK_X = 17;
    public static final int TANK_Y = 17;
    public static final int TANK_W = 18;
    public static final int TANK_H = 52;

    public static final int FLAME_X = 59;
    public static final int FLAME_Y = 38;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ARROW_X = 91;
    public static final int ARROW_Y = 37;
    public static final int ARROW_W = 26;
    public static final int ARROW_H = 12;

    public static final int HEAT_X = 160;
    public static final int HEAT_Y = 17;
    public static final int HEAT_W = 8;
    public static final int HEAT_H = 52;

    // Dynamic sprite UV origins inside molten_foundry_gui.png (x >= 176)
    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;

    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;

    private static final int TANK_U = 176;
    private static final int TANK_V = 30;
    private static final int TANK_REPEAT_H = 40;
    private static final int TANK_RIPPLE_PERIOD = 10;

    private static final int ENERGY_U = 198;
    private static final int ENERGY_V = 30;

    private static final int HEAT_U = 208;
    private static final int HEAT_V = 30;

    private static final int COL_TITLE_TEXT = 0xFFFFDCE2;
    private static final int COL_LABEL_TEXT = 0xFFC2ABB4;
    private static final int COL_MENISCUS_MOLTEN = 0xF0FF4A5C;
    private static final int COL_MENISCUS_GLINT = 0xFFFFC8A2;
    private static final int COL_TANK_TICK = 0xAA260C12;
    private static final int COL_TANK_TICK_HILITE = 0x44FF7A88;
    private static final int COL_ENERGY_TICK = 0x6612242E;
    private static final int COL_HEAT_TICK = 0x88381214;
    private static final int COL_ARROW_SHEEN = 0xCCFFE4B0;

    public MoltenFoundryScreen(MoltenFoundryMenu menu, Inventory playerInventory, Component title) {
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
        drawMoltenReservoir(graphics, x + TANK_X, y + TANK_Y, nowMs);
        drawFlameIndicator(graphics, x + FLAME_X, y + FLAME_Y, nowMs);
        drawProgressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_CRIMSON);
        }
        drawHeatThermometer(graphics, x + HEAT_X, y + HEAT_Y, nowMs);
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            int srcV = ENERGY_V + (ENERGY_H - filled);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, srcV, ENERGY_W, filled, TEX_WIDTH, TEX_HEIGHT);

            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 1200L) * Math.PI * 2.0) / 1200.0);
            int glowAlpha = (int) (24.0 + 52.0 * pulse);
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (glowAlpha << 24) | 0x008AF8FF);
            g.fill(x, top, x + ENERGY_W, top + 1, 0xD0C8FCFF);
        }
        for (int dy = 8; dy < ENERGY_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, COL_ENERGY_TICK);
        }
    }

    private void drawMoltenReservoir(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledFluid(TANK_H);
        if (filled > 0) {
            int top = y + TANK_H - filled;
            int rippleOffset = (int) ((nowMs / 240L) % TANK_RIPPLE_PERIOD);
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

            // Glowing crimson volcanic surface meniscus with drifting ember glint
            g.fill(x, top, x + TANK_W, top + 1, COL_MENISCUS_MOLTEN);
            int step = (int) ((nowMs / 280L) % 8L);
            int glintShift = step <= 4 ? step : (8 - step);
            int glintX = x + 1 + glintShift * 3;
            g.fill(glintX, top, Math.min(x + TANK_W - 1, glintX + 4), top + 1, COL_MENISCUS_GLINT);
        }

        // 2,000 mB crucible sight-glass ticks
        for (int q = 1; q <= 3; q++) {
            int tickY = y + (TANK_H * q) / 4;
            int tickW = (q == 2) ? 9 : 5;
            g.fill(x, tickY, x + tickW, tickY + 1, COL_TANK_TICK);
            if (tickY + 1 < y + TANK_H) {
                g.fill(x, tickY + 1, x + tickW - 1, tickY + 2, COL_TANK_TICK_HILITE);
            }
        }
    }

    private void drawFlameIndicator(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = this.menu.getScaledBurn(FLAME_H);
        if (burnPx > 0) {
            int offset = FLAME_H - burnPx;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y + offset, FLAME_U, FLAME_V + offset, FLAME_W, burnPx, TEX_WIDTH, TEX_HEIGHT);
            if (burnPx >= 5) {
                double flicker = 0.5 + 0.5 * Math.sin(((nowMs % 380L) * Math.PI * 2.0) / 380.0);
                int alpha = (int) (45.0 + 75.0 * flicker);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (alpha << 24) | 0x00FFDFB0);
            }
        }
    }

    private void drawProgressArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = this.menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_WIDTH, TEX_HEIGHT);
            int shaftLen = Math.min(progPx, ARROW_W - 6);
            if (shaftLen >= 4) {
                int pulseX = (int) ((nowMs / 65L) % shaftLen);
                int pulseEnd = Math.min(shaftLen, pulseX + 3);
                g.fill(x + pulseX, y + 4, x + pulseEnd, y + 5, COL_ARROW_SHEEN);
            }
        }
    }

    private void drawHeatThermometer(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int heatPx = this.menu.getScaledHeat(HEAT_H);
        if (heatPx > 0) {
            int top = y + HEAT_H - heatPx;
            int srcV = HEAT_V + (HEAT_H - heatPx);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, HEAT_U, srcV, HEAT_W, heatPx, TEX_WIDTH, TEX_HEIGHT);
            if (this.menu.getHeat() >= 1200) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 520L) * Math.PI * 2.0) / 520.0);
                int alpha = (int) (35.0 + 65.0 * pulse);
                g.fill(x + 1, top, x + HEAT_W - 1, y + HEAT_H, (alpha << 24) | 0x00FFB86C);
            }
        }
        // Threshold mark for smelting temp (300°C) and superheat boost (1200°C)
        for (int dy = 13; dy < HEAT_H; dy += 13) {
            g.fill(x, y + dy, x + 4, y + dy + 1, COL_HEAT_TICK);
        }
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
                            Component.translatable("gui.latexcraft.molten_foundry.tank").withStyle(ChatFormatting.RED),
                            Component.literal(this.menu.getFluidAmountMb() + " / " + this.menu.getFluidCapacityMb() + " mB")
                                    .withStyle(ChatFormatting.GRAY),
                            Component.translatable("gui.latexcraft.molten_foundry.self_heat_hint")
                                    .withStyle(ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.molten_foundry.energy").withStyle(ChatFormatting.AQUA),
                            Component.literal(this.menu.getEnergy() + " / " + this.menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(HEAT_X, HEAT_Y, HEAT_W, HEAT_H, mouseX, mouseY)) {
            int heat = this.menu.getHeat();
            ChatFormatting color = heat >= 1200 ? ChatFormatting.GOLD
                    : (heat >= MoltenFoundryLogic.MIN_SMELT_HEAT ? ChatFormatting.RED : ChatFormatting.GRAY);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.molten_foundry.heat").withStyle(color),
                            Component.literal(heat + " / " + this.menu.getMaxHeat() + " °C").withStyle(ChatFormatting.GRAY),
                            Component.translatable(
                                    heat >= 1200
                                            ? "gui.latexcraft.molten_foundry.heat_superheated"
                                            : (heat >= MoltenFoundryLogic.MIN_SMELT_HEAT
                                                    ? "gui.latexcraft.molten_foundry.heat_ready"
                                                    : "gui.latexcraft.molten_foundry.heat_cold")
                            ).withStyle(ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int progress = this.menu.getProgress();
            int maxProgress = this.menu.getMaxProgress();
            int pct = Math.round(MoltenFoundryLogic.computeProgressRatio(progress, maxProgress) * 100.0F);
            if (progress > 0) {
                int remaining = Math.max(0, maxProgress - progress);
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.molten_foundry.progress", pct)
                                        .withStyle(ChatFormatting.RED),
                                Component.translatable("gui.latexcraft.molten_foundry.remaining",
                                        formatTicksAsSeconds(remaining)).withStyle(ChatFormatting.GRAY),
                                LatexUiKit.buildJeiClickHint()
                        ),
                        mouseX,
                        mouseY
                );
            } else {
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.molten_foundry.progress", 0)
                                        .withStyle(ChatFormatting.GRAY),
                                LatexUiKit.buildJeiClickHint()
                        ),
                        mouseX,
                        mouseY
                );
            }
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mouseX, mouseY)) {
            int burn = this.menu.getBurnTime();
            int burnPct = burn > 0
                    ? Math.round(MoltenFoundryLogic.computeProgressRatio(burn, this.menu.getBurnDuration()) * 100.0F)
                    : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.molten_foundry.fuel", burnPct)
                                    .withStyle(burn > 0 ? ChatFormatting.GOLD : ChatFormatting.GRAY),
                            Component.translatable("gui.latexcraft.molten_foundry.burn_time",
                                    formatTicksAsSeconds(burn)).withStyle(burn > 0 ? ChatFormatting.YELLOW : ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        }
    }
}
