package com.latexcraft.v3.machine.vulcanizer.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerLogic;
import com.latexcraft.v3.machine.vulcanizer.IndustrialVulcanizerMenu;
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
 * Dark-glossy industrial autoclave GUI screen for the V3 Industrial Vulcanizer (MC 26.4
 * {@link GuiGraphicsExtractor} + {@link GuiPipeline#TEXTURED}).
 */
public class IndustrialVulcanizerScreen extends AbstractContainerScreen<IndustrialVulcanizerMenu> {
    public static final Identifier TEXTURE =
            VulcanizerExtruderIds.id("textures/gui/vulcanizer_industrial_gui.png");

    private static final int TEX_WIDTH = 256;
    private static final int TEX_HEIGHT = 256;

    // Exact widget destination coordinates aligned 1:1 to vulcanizer_industrial_gui.png
    public static final int ENERGY_X = 7;
    public static final int ENERGY_Y = 16;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 54;

    public static final int TANK_X = 16;
    public static final int TANK_Y = 16;
    public static final int TANK_W = 14;
    public static final int TANK_H = 54;

    public static final int HEAT_X = 34;
    public static final int HEAT_Y = 16;
    public static final int HEAT_W = 6;
    public static final int HEAT_H = 54;

    public static final int FLAME_X = 61;
    public static final int FLAME_Y = 37;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ARROW_X = 92;
    public static final int ARROW_Y = 28;
    public static final int ARROW_W = 26;
    public static final int ARROW_H = 12;

    public static final int HEAT_BADGE_X = 126;
    public static final int HEAT_BADGE_Y = 52;
    public static final int HEAT_BADGE_W = 38;
    public static final int HEAT_BADGE_H = 14;

    // Exact UV origins in vulcanizer_industrial_gui.png
    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;

    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;

    private static final int TANK_LIQUID_U = 176;
    private static final int TANK_MOLTEN_U = 206;
    private static final int TANK_BLACK_U = 224;
    private static final int TANK_GOO_U = 240;
    private static final int TANK_V = 30;
    private static final int TANK_REPEAT_H = 40;
    private static final int TANK_RIPPLE_PERIOD = 10;

    private static final int ENERGY_U = 196;
    private static final int ENERGY_V = 30;

    private static final int HEAT_U = 196;
    private static final int HEAT_V = 90;

    private static final int COL_TITLE_TEXT = 0xFFF2E8EE;
    private static final int COL_LABEL_TEXT = 0xFFAAB2C2;
    private static final int COL_TANK_TICK = 0x99343A46;
    private static final int COL_TANK_TICK_HILITE = 0x33FFFFFF;
    private static final int COL_ENERGY_TICK = 0x6612242E;
    private static final int COL_ARROW_SHEEN = 0xCCFFCCE8;

    public IndustrialVulcanizerScreen(
            IndustrialVulcanizerMenu menu, Inventory playerInventory, Component title
    ) {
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
        drawFluidTank(graphics, x + TANK_X, y + TANK_Y, nowMs);
        drawHeatBar(graphics, x + HEAT_X, y + HEAT_Y, nowMs);
        drawFlameIndicator(graphics, x + FLAME_X, y + FLAME_Y, nowMs);
        drawProgressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_MAGENTA);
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
            long periodMs = feActive ? 850L : 1800L;
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % periodMs) * (Math.PI * 2.0)) / periodMs);
            int alpha = feActive ? (int) (36.0 + 72.0 * pulse) : (int) (14.0 + 26.0 * pulse);
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (alpha << 24) | 0x00A8FAFF);
            g.fill(x, top, x + ENERGY_W, top + 1, feActive ? 0xF0D8FDFF : 0xB89AF4FF);
        }

        for (int dy = 9; dy < ENERGY_H; dy += 9) {
            g.fill(x, y + dy, x + 3, y + dy + 1, COL_ENERGY_TICK);
        }
    }

    private void drawFluidTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledFluid(TANK_H);
        int kind = this.menu.getFluidKind();
        if (filled > 0) {
            int top = y + TANK_H - filled;
            int texU = switch (kind) {
                case IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX -> TANK_MOLTEN_U;
                case IndustrialVulcanizerLogic.FLUID_KIND_BLACK_LATEX -> TANK_BLACK_U;
                case IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_GOO -> TANK_GOO_U;
                default -> TANK_LIQUID_U;
            };

            int rippleOffset = (int) ((nowMs / 210L) % TANK_RIPPLE_PERIOD);
            int destY = top;
            int remaining = filled;
            int srcOffset = rippleOffset;
            while (remaining > 0) {
                int chunk = Math.min(remaining, TANK_REPEAT_H - srcOffset);
                g.blit(
                        GuiPipeline.TEXTURED,
                        TEXTURE,
                        x, destY,
                        texU, TANK_V + srcOffset,
                        TANK_W, chunk,
                        TEX_WIDTH, TEX_HEIGHT
                );
                destY += chunk;
                remaining -= chunk;
                srcOffset = 0;
            }

            int meniscus = switch (kind) {
                case IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX -> 0xEEFF6B3D;
                case IndustrialVulcanizerLogic.FLUID_KIND_BLACK_LATEX -> 0xEE4A5060;
                case IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_GOO -> 0xEED96BFF;
                default -> 0xEEFFFDF8;
            };
            g.fill(x, top, x + TANK_W, top + 1, meniscus);
        }

        for (int q = 1; q <= 3; q++) {
            int tickY = y + (TANK_H * q) / 4;
            int tickW = (q == 2) ? 7 : 4;
            g.fill(x, tickY, x + tickW, tickY + 1, COL_TANK_TICK);
            if (tickY + 1 < y + TANK_H) {
                g.fill(x, tickY + 1, x + tickW - 1, tickY + 2, COL_TANK_TICK_HILITE);
            }
        }
    }

    private void drawHeatBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledHeat(HEAT_H);
        if (filled > 0) {
            int top = y + HEAT_H - filled;
            int srcV = HEAT_V + (HEAT_H - filled);
            g.blit(
                    GuiPipeline.TEXTURED,
                    TEXTURE,
                    x, top,
                    HEAT_U, srcV,
                    HEAT_W, filled,
                    TEX_WIDTH, TEX_HEIGHT
            );
            if (this.menu.getHeat() >= IndustrialVulcanizerLogic.OVERDRIVE_HEAT_THRESHOLD) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 600L) * (Math.PI * 2.0)) / 600.0);
                int alpha = (int) (45.0 + 75.0 * pulse);
                g.fill(x + 1, top, x + 5, y + HEAT_H, (alpha << 24) | 0x00FF7B54);
            }
        }
        // Overdrive threshold hairline at 750 C (~74% height)
        int odY = y + HEAT_H - ((HEAT_H * 74) / 100);
        g.fill(x, odY, x + HEAT_W, odY + 1, 0xCCFF3B6B);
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
            int shaftLen = Math.min(progPx, ARROW_W - 6);
            if (shaftLen >= 4) {
                int pulseX = (int) ((nowMs / 75L) % shaftLen);
                int pulseEnd = Math.min(shaftLen, pulseX + 3);
                g.fill(x + pulseX, y + 4, x + pulseEnd, y + 5, COL_ARROW_SHEEN);
            }
        }
    }

    private boolean isRunningOnFe() {
        return this.menu.getProgress() > 0 && this.menu.getBurnTime() <= 0 && this.menu.getEnergy() > 0;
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
                graphics, this.font, this.title, 0, 5, this.imageWidth, 12, COL_TITLE_TEXT);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_LABEL_TEXT, false);

        // Live chamber heat LCD badge under output slots
        int heat = this.menu.getHeat();
        int badgeColor = heat >= IndustrialVulcanizerLogic.OVERDRIVE_HEAT_THRESHOLD
                ? 0xFFFF6890
                : (heat >= 300 ? 0xFFFFB86B : 0xFF8A94A8);
        String heatStr = heat + "C";
        int textW = this.font.width(heatStr);
        int textX = HEAT_BADGE_X + Math.max(2, (HEAT_BADGE_W - textW) / 2);
        graphics.text(this.font, Component.literal(heatStr), textX, HEAT_BADGE_Y + 3, badgeColor, false);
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
            Component fluidLabel = switch (this.menu.getFluidKind()) {
                case IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX ->
                        Component.translatable("gui.latexcraft.industrial_vulcanizer.fluid.molten")
                                .withStyle(ChatFormatting.RED);
                case IndustrialVulcanizerLogic.FLUID_KIND_BLACK_LATEX ->
                        Component.translatable("gui.latexcraft.industrial_vulcanizer.fluid.black")
                                .withStyle(ChatFormatting.DARK_GRAY);
                case IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_GOO ->
                        Component.translatable("gui.latexcraft.industrial_vulcanizer.fluid.goo")
                                .withStyle(ChatFormatting.LIGHT_PURPLE);
                default -> Component.translatable("gui.latexcraft.industrial_vulcanizer.tank")
                        .withStyle(ChatFormatting.WHITE);
            };
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            fluidLabel,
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
                            Component.translatable("gui.latexcraft.industrial_vulcanizer.energy")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.literal(this.menu.getEnergy() + " / " + this.menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(HEAT_X, HEAT_Y, HEAT_W, HEAT_H, mouseX, mouseY)
                || isHovering(HEAT_BADGE_X, HEAT_BADGE_Y, HEAT_BADGE_W, HEAT_BADGE_H, mouseX, mouseY)) {
            int heat = this.menu.getHeat();
            boolean overdrive = heat >= IndustrialVulcanizerLogic.OVERDRIVE_HEAT_THRESHOLD;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.industrial_vulcanizer.heat")
                                    .withStyle(overdrive ? ChatFormatting.LIGHT_PURPLE : ChatFormatting.GOLD),
                            Component.literal(heat + " / " + IndustrialVulcanizerLogic.MAX_HEAT + " C")
                                    .withStyle(ChatFormatting.GRAY),
                            Component.translatable(overdrive
                                    ? "gui.latexcraft.industrial_vulcanizer.heat_overdrive"
                                    : "gui.latexcraft.industrial_vulcanizer.heat_hint")
                                    .withStyle(overdrive ? ChatFormatting.RED : ChatFormatting.DARK_GRAY)
                    ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int progress = this.menu.getProgress();
            int maxProgress = this.menu.getMaxProgress();
            int pct = Math.round(IndustrialVulcanizerLogic.computeProgressRatio(progress, maxProgress) * 100.0F);
            int remainingTicks = Math.max(0, maxProgress - progress);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    progress > 0
                            ? List.of(
                                    Component.translatable("gui.latexcraft.industrial_vulcanizer.progress", pct)
                                            .withStyle(ChatFormatting.LIGHT_PURPLE),
                                    Component.translatable("gui.latexcraft.industrial_vulcanizer.remaining",
                                            formatTicksAsSeconds(remainingTicks)).withStyle(ChatFormatting.GRAY),
                                    LatexUiKit.buildJeiClickHint()
                            )
                            : List.of(
                                    Component.translatable("gui.latexcraft.industrial_vulcanizer.progress", 0)
                                            .withStyle(ChatFormatting.GRAY),
                                    LatexUiKit.buildJeiClickHint()
                            ),
                    mouseX,
                    mouseY
            );
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mouseX, mouseY)) {
            int burnTime = this.menu.getBurnTime();
            int burnPct = burnTime > 0
                    ? Math.round(IndustrialVulcanizerLogic.computeProgressRatio(burnTime, this.menu.getBurnDuration()) * 100.0F)
                    : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    burnTime > 0
                            ? List.of(
                                    Component.translatable("gui.latexcraft.industrial_vulcanizer.fuel", burnPct)
                                            .withStyle(ChatFormatting.GOLD),
                                    Component.translatable("gui.latexcraft.industrial_vulcanizer.burn_time",
                                            formatTicksAsSeconds(burnTime)).withStyle(ChatFormatting.YELLOW)
                            )
                            : List.of(Component.translatable(isRunningOnFe()
                                    ? "gui.latexcraft.industrial_vulcanizer.fe_powered"
                                    : "gui.latexcraft.industrial_vulcanizer.idle")
                                    .withStyle(isRunningOnFe() ? ChatFormatting.AQUA : ChatFormatting.DARK_GRAY)),
                    mouseX,
                    mouseY
            );
        }
    }
}
