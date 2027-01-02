package com.latexcraft.machine.client;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.machine.VulcanizerLogic;
import com.latexcraft.machine.VulcanizerMenu;
import com.latexcraft.v3.client.ui.LatexUiKit;
import java.util.ArrayList;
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
 * Client-only textured GUI screen for the Vulcanizer workstation (MC 26.4
 * {@link GuiGraphicsExtractor} + {@link GuiPipeline#TEXTURED}).
 *
 * <p>Blits the 256×256 studio chassis and dynamic widget sprites from
 * {@code latexcraft:textures/gui/vulcanizer.png}: beveled dark-slate panel ({@code 176×166}),
 * animated creamy liquid-latex tank gauge with glossy shifting meniscus, glowing cyan FE energy
 * bar, dynamic burning furnace flame, glossy pink-magenta curing progress arrow, and crisp hover
 * tooltips with exact fluid, energy, curing progress + remaining seconds, and fuel burn time.
 */
public class VulcanizerScreen extends AbstractContainerScreen<VulcanizerMenu> {
    /** 256×256 RGBA Vulcanizer GUI texture atlas (panel at 0,0; dynamic widgets at x >= 176). */
    public static final Identifier TEXTURE = ModIds.id("textures/gui/vulcanizer.png");

    private static final int TEX_WIDTH = 256;
    private static final int TEX_HEIGHT = 256;

    // Gauge & indicator destination rects relative to (leftPos, topPos) — aligned 1:1 to vulcanizer.png
    private static final int ENERGY_X = 7;
    private static final int ENERGY_Y = 17;
    private static final int ENERGY_W = 6;
    private static final int ENERGY_H = 52;

    private static final int TANK_X = 18;
    private static final int TANK_Y = 17;
    private static final int TANK_W = 16;
    private static final int TANK_H = 52;

    private static final int FLAME_X = 59;
    private static final int FLAME_Y = 37;
    private static final int FLAME_W = 12;
    private static final int FLAME_H = 12;

    private static final int ARROW_X = 92;
    private static final int ARROW_Y = 37;
    private static final int ARROW_W = 26;
    private static final int ARROW_H = 12;

    private static final int LED_X = 156;
    private static final int LED_Y = 19;
    private static final int LED_SIZE = LatexUiKit.LED_SIZE;
    private static final int HEADER_SIDE_MARGIN = 12;

    // Exact UV origins of dynamic widget sprites in vulcanizer.png (verified pixel-for-pixel)
    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;

    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;

    private static final int TANK_U = 176;
    private static final int TANK_V = 30;
    /** Periodic 40px slice inside tank fill (v=30..69) with exact 10px ripple repeat. */
    private static final int TANK_REPEAT_H = 40;
    private static final int TANK_RIPPLE_PERIOD = 10;

    private static final int ENERGY_U = 196;
    private static final int ENERGY_V = 30;

    // Subtle overlay / text colors
    private static final int COL_TITLE_TEXT = 0xFFEAECEF;
    private static final int COL_LABEL_TEXT = 0xFFB0B7C4;
    private static final int COL_MENISCUS_BASE = 0xEEFFFDF8;
    private static final int COL_MENISCUS_GLINT = 0xFFFFFFFF;
    private static final int COL_MENISCUS_SHADE = 0x66C7BEB0;
    private static final int COL_TANK_TICK = 0x993A404D;
    private static final int COL_TANK_TICK_HILITE = 0x33FFFFFF;
    private static final int COL_ENERGY_TICK = 0x6612242E;
    private static final int COL_ARROW_SHEEN = 0xCCFFD6EA;

    public VulcanizerScreen(VulcanizerMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = HEADER_SIDE_MARGIN;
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

        // Main 176x166 industrial chassis panel (includes recessed slot wells, conduits & empty gauge sockets)
        graphics.blit(
                GuiPipeline.TEXTURED,
                TEXTURE,
                x, y,
                0.0F, 0.0F,
                this.imageWidth, this.imageHeight,
                TEX_WIDTH, TEX_HEIGHT
        );

        // Crisp V3 gloss magenta accent strip beneath header bar
        LatexUiKit.drawHeaderAccent(graphics, x, y, this.imageWidth, LatexUiKit.COL_ACCENT_MAGENTA);

        // Glowing cyan FE energy bar
        drawEnergyBar(graphics, x + ENERGY_X, y + ENERGY_Y, nowMs);

        // Animated creamy liquid-latex tank gauge + glossy meniscus + sight-glass ticks
        drawFluidTank(graphics, x + TANK_X, y + TANK_Y, nowMs);

        // Dynamic burning fuel flame indicator
        drawFlameIndicator(graphics, x + FLAME_X, y + FLAME_Y, nowMs);

        // Glossy pink-magenta curing progress arrow (+ subtle JEI hover highlight rim)
        drawProgressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_MAGENTA);
        }

        // V3 industrial machine status LED
        LatexUiKit.drawStatusLed(graphics, x + LED_X, y + LED_Y, resolveLedState(), nowMs);
    }

    private LatexUiKit.LedState resolveLedState() {
        if (this.menu.getProgress() > 0) {
            return LatexUiKit.LedState.ACTIVE;
        }
        if (this.menu.isLit() || this.menu.getEnergy() >= ModConfig.vulcanizerFePerTick()) {
            return LatexUiKit.LedState.WARNING;
        }
        return LatexUiKit.LedState.IDLE;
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

            // Subtle breathing cyan glow core (brighter when actively powering curing via FE)
            boolean feActive = isRunningOnFe();
            long periodMs = feActive ? 900L : 1800L;
            double phase = ((nowMs % periodMs) * (Math.PI * 2.0)) / periodMs;
            double pulse = 0.5 + 0.5 * Math.sin(phase);
            int glowAlpha = feActive
                    ? (int) (36.0 + 74.0 * pulse)
                    : (int) (14.0 + 28.0 * pulse);
            int glowColor = (glowAlpha << 24) | 0x00A8FAFF;
            g.fill(x + 1, top, x + 3, y + ENERGY_H, glowColor);

            // Crisp energized top cap
            g.fill(x, top, x + ENERGY_W, top + 1, feActive ? 0xF0D8FDFF : 0xB89AF4FF);
        }

        // Sight-glass measurement ticks cleanly overlaid in front of bar
        for (int dy = 8; dy < ENERGY_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, COL_ENERGY_TICK);
        }
    }

    private void drawFluidTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledFluid(TANK_H);
        if (filled > 0) {
            int top = y + TANK_H - filled;

            // Gently rising creamy liquid-latex ripple animation wrapped strictly inside periodic v=30..69
            int rippleOffset = (int) ((nowMs / 220L) % TANK_RIPPLE_PERIOD);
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

            // Glossy shifting liquid meniscus across top surface
            g.fill(x, top, x + TANK_W, top + 1, COL_MENISCUS_BASE);
            int step = (int) ((nowMs / 300L) % 6L);
            int glintShift = step <= 3 ? step : (6 - step);
            int glintX = x + 1 + glintShift * 2;
            g.fill(glintX, top, glintX + 4, top + 1, COL_MENISCUS_GLINT);
            if (filled >= 2) {
                g.fill(x, top + 1, x + TANK_W, top + 2, COL_MENISCUS_SHADE);
            }
        }

        // Etched 1000 mB sight-glass graduation ticks overlaid cleanly in front of liquid
        for (int q = 1; q <= 3; q++) {
            int tickY = y + (TANK_H * q) / 4;
            int tickW = (q == 2) ? 8 : 5;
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
            g.blit(
                    GuiPipeline.TEXTURED,
                    TEXTURE,
                    x, y + offset,
                    FLAME_U, FLAME_V + offset,
                    FLAME_W, burnPx,
                    TEX_WIDTH, TEX_HEIGHT
            );

            // Subtle warm core flicker pulse when flame is actively roaring
            if (burnPx >= 5) {
                double flicker = 0.5 + 0.5 * Math.sin(((nowMs % 420L) * (Math.PI * 2.0)) / 420.0);
                int alpha = (int) (35.0 + 70.0 * flicker);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (alpha << 24) | 0x00FFF8D6);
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

            // Glossy traveling sheen pulse along the filled arrow shaft
            int shaftLen = Math.min(progPx, ARROW_W - 6);
            if (shaftLen >= 4) {
                int pulseX = (int) ((nowMs / 75L) % shaftLen);
                int pulseEnd = Math.min(shaftLen, pulseX + 3);
                g.fill(x + pulseX, y + 4, x + pulseEnd, y + 5, COL_ARROW_SHEEN);
            }
        }
    }

    private boolean isRunningOnFe() {
        return this.menu.getProgress() > 0
                && this.menu.getBurnTime() <= 0
                && this.menu.getEnergy() > 0;
    }

    /** Formats a Minecraft tick duration as {@code "X.Y"} seconds (locale-independent). */
    public static String formatTicksAsSeconds(int ticks) {
        return LatexUiKit.formatTicksAsSeconds(ticks);
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        // Dynamically center title cleanly between corner rivets (prevents IT clipping at x=169)
        LatexUiKit.drawCenteredTitle(
                graphics,
                this.font,
                this.title,
                0,
                this.titleLabelY,
                this.imageWidth,
                HEADER_SIDE_MARGIN,
                COL_TITLE_TEXT
        );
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
                    LatexUiKit.buildFluidTankTooltip(
                            Component.translatable("gui.latexcraft.vulcanizer.tank"),
                            this.menu.getFluidAmountMb(),
                            this.menu.getFluidCapacityMb()
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mouseX, mouseY)) {
            int activeFe = isRunningOnFe() ? ModConfig.vulcanizerFePerTick() : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    LatexUiKit.buildEnergyTooltip(
                            Component.translatable("gui.latexcraft.vulcanizer.energy"),
                            this.menu.getEnergy(),
                            this.menu.getEnergyCapacity(),
                            activeFe
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int progress = this.menu.getProgress();
            int maxProgress = this.menu.getMaxProgress();
            int pct = Math.round(VulcanizerLogic.computeProgressRatio(progress, maxProgress) * 100.0F);
            List<Component> lines = new ArrayList<>(3);
            if (progress > 0) {
                int remainingTicks = Math.max(0, maxProgress - progress);
                lines.add(Component.translatable("gui.latexcraft.vulcanizer.progress", pct)
                        .withStyle(ChatFormatting.LIGHT_PURPLE));
                lines.add(Component.translatable("gui.latexcraft.vulcanizer.remaining",
                        formatTicksAsSeconds(remainingTicks)).withStyle(ChatFormatting.GRAY));
            } else {
                lines.add(Component.translatable("gui.latexcraft.vulcanizer.progress", 0)
                        .withStyle(ChatFormatting.GRAY));
            }
            lines.add(LatexUiKit.buildJeiClickHint());
            graphics.setComponentTooltipForNextFrame(this.font, lines, mouseX, mouseY);
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mouseX, mouseY)) {
            int burnTime = this.menu.getBurnTime();
            int burnPct = burnTime > 0
                    ? Math.round(VulcanizerLogic.computeProgressRatio(burnTime, this.menu.getBurnDuration()) * 100.0F)
                    : 0;
            if (burnTime > 0) {
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.vulcanizer.fuel", burnPct)
                                        .withStyle(ChatFormatting.GOLD),
                                Component.translatable("gui.latexcraft.vulcanizer.burn_time",
                                        formatTicksAsSeconds(burnTime)).withStyle(ChatFormatting.YELLOW)
                        ),
                        mouseX,
                        mouseY
                );
            } else if (isRunningOnFe()) {
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.vulcanizer.fuel", 0)
                                        .withStyle(ChatFormatting.GRAY),
                                Component.translatable("gui.latexcraft.vulcanizer.fe_powered")
                                        .withStyle(ChatFormatting.AQUA)
                        ),
                        mouseX,
                        mouseY
                );
            } else {
                graphics.setComponentTooltipForNextFrame(
                        this.font,
                        List.of(
                                Component.translatable("gui.latexcraft.vulcanizer.fuel", 0)
                                        .withStyle(ChatFormatting.GRAY),
                                Component.translatable("gui.latexcraft.vulcanizer.burn_time",
                                        formatTicksAsSeconds(0)).withStyle(ChatFormatting.DARK_GRAY)
                        ),
                        mouseX,
                        mouseY
                );
            }
        } else if (isHovering(LED_X, LED_Y, LED_SIZE, LED_SIZE, mouseX, mouseY)) {
            LatexUiKit.LedState led = resolveLedState();
            Component statusLine = switch (led) {
                case ACTIVE -> Component.translatableWithFallback(
                        "gui.latexcraft.common.status_active", "Status: Active").withStyle(ChatFormatting.GREEN);
                case WARNING -> Component.translatableWithFallback(
                        "gui.latexcraft.common.status_standby", "Status: Powered (Standby)").withStyle(ChatFormatting.GOLD);
                default -> Component.translatableWithFallback(
                        "gui.latexcraft.common.status_idle", "Status: Idle").withStyle(ChatFormatting.GRAY);
            };
            graphics.setComponentTooltipForNextFrame(this.font, List.of(statusLine), mouseX, mouseY);
        } else {
            renderEmptySlotHintTooltip(graphics, mouseX, mouseY);
        }
    }

    private void renderEmptySlotHintTooltip(GuiGraphicsExtractor graphics, int mouseX, int mouseY) {
        if (isHovering(VulcanizerMenu.LATEX_SLOT_X, VulcanizerMenu.LATEX_SLOT_Y, 16, 16, mouseX, mouseY)
                && !this.menu.slots.get(VulcanizerLogic.SLOT_LATEX_INPUT).hasItem()) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(Component.translatableWithFallback(
                            "gui.latexcraft.vulcanizer.slot_latex",
                            "Input: Raw Latex, Bucket, Sheet, or Rubber"
                    ).withStyle(ChatFormatting.GRAY)),
                    mouseX, mouseY
            );
        } else if (isHovering(VulcanizerMenu.CATALYST_SLOT_X, VulcanizerMenu.CATALYST_SLOT_Y, 16, 16, mouseX, mouseY)
                && !this.menu.slots.get(VulcanizerLogic.SLOT_CATALYST).hasItem()) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(Component.translatableWithFallback(
                            "gui.latexcraft.vulcanizer.slot_catalyst",
                            "Catalyst: Coal, Iron, Slime, Sulfur (Optional)"
                    ).withStyle(ChatFormatting.GRAY)),
                    mouseX, mouseY
            );
        } else if (isHovering(VulcanizerMenu.FUEL_SLOT_X, VulcanizerMenu.FUEL_SLOT_Y, 16, 16, mouseX, mouseY)
                && !this.menu.slots.get(VulcanizerLogic.SLOT_FUEL).hasItem()) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(Component.translatableWithFallback(
                            "gui.latexcraft.vulcanizer.slot_fuel",
                            "Fuel: Furnace Fuel (or supply FE)"
                    ).withStyle(ChatFormatting.GRAY)),
                    mouseX, mouseY
            );
        } else if (isHovering(VulcanizerMenu.OUTPUT_SLOT_X, VulcanizerMenu.OUTPUT_SLOT_Y, 16, 16, mouseX, mouseY)
                && !this.menu.slots.get(VulcanizerLogic.SLOT_OUTPUT).hasItem()) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(Component.translatableWithFallback(
                            "gui.latexcraft.vulcanizer.slot_output",
                            "Output: Cured Rubber / Rubber-Steel"
                    ).withStyle(ChatFormatting.GRAY)),
                    mouseX, mouseY
            );
        }
    }
}
