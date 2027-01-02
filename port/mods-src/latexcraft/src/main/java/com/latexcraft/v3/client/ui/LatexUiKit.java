package com.latexcraft.v3.client.ui;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.Locale;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/**
 * Shared V3 UI Design System for LatexCraft on Minecraft 26.4 / NeoForge 26.4
 * ({@link GuiGraphicsExtractor} + {@link GuiPipeline#TEXTURED}).
 *
 * <p>Provides a cohesive dark-obsidian, gloss-latex, brushed-steel, and neon-accent widget library
 * shared across existing screens ({@code VulcanizerScreen}, {@code LatexCodexScreen}, HUD overlays)
 * and all 9 Wave 1 industrial machines ({@code industrial_vulcanizer}, {@code polymer_extruder},
 * {@code molten_latex_foundry}, {@code steel_rubber_laminator}, {@code polymer_centrifuge},
 * {@code curing_autoclave}, {@code bio_resin_synthesizer}, {@code latex_steel_infuser},
 * {@code vacuum_latex_condenser}).
 *
 * <p>Pure-Java layout records, atlas UV constants, and scaling/formatting helpers are deliberately
 * free of client bootstrap state in {@code <clinit>} so headless JUnit 5 tests can verify every
 * screen's bounds, title pixel budgets, and slot alignment directly.
 */
public final class LatexUiKit {

    // -------------------------------------------------------------------------
    // Shared V3 Texture Atlases
    // -------------------------------------------------------------------------
    public static final Identifier WIDGETS_ATLAS = ModIds.id("textures/gui/v3/widgets.png");
    public static final Identifier PANEL_BASE_TEXTURE = ModIds.id("textures/gui/v3/panel_base.png");
    public static final Identifier JEI_CARDS_ATLAS = ModIds.id("textures/gui/v3/jei_cards.png");
    public static final Identifier MACHINE_BADGES_ATLAS = ModIds.id("textures/gui/v3/machine_badges.png");

    public static final int ATLAS_SIZE = 256;
    public static final int BADGES_SIZE = 128;

    public static final int STANDARD_PANEL_W = 176;
    public static final int STANDARD_PANEL_H = 166;
    public static final int STANDARD_INV_X = 8;
    public static final int STANDARD_INV_Y = 84;
    public static final int STANDARD_HOTBAR_Y = 142;

    // -------------------------------------------------------------------------
    // Cohesive Obsidian / Gloss-Latex / Brushed-Steel / Neon Accent Palette
    // -------------------------------------------------------------------------
    public static final int COL_BG_OBSIDIAN = 0xFF1E222D;
    public static final int COL_BG_CHAMBER = 0xFF10131A;
    public static final int COL_BORDER_STEEL = 0xFF4A5366;
    public static final int COL_BORDER_DARK = 0xFF0A0C11;
    public static final int COL_SPECULAR_GLOSS = 0x33FFFFFF;

    public static final int COL_TEXT_TITLE = 0xFFEDEFF4;
    public static final int COL_TEXT_LABEL = 0xFFB0B8C8;
    public static final int COL_TEXT_BODY = 0xFFD4DAE8;
    public static final int COL_TEXT_MUTED = 0xFF8C96AD;

    public static final int COL_ACCENT_MAGENTA = 0xFFE24494;
    public static final int COL_ACCENT_CRIMSON = 0xFFEC4034;
    public static final int COL_ACCENT_CYAN = 0xFF3EE0F6;
    public static final int COL_ACCENT_AMBER = 0xFFF4AE3A;
    public static final int COL_ACCENT_VIOLET = 0xFFB25CF8;
    public static final int COL_ACCENT_EMERALD = 0xFF48E494;

    private static final int COL_MENISCUS_LIGHT = 0xEEFFFDF8;
    private static final int COL_MENISCUS_GLINT = 0xFFFFFFFF;
    private static final int COL_MENISCUS_SHADE = 0x660B0E14;
    private static final int COL_ARROW_SHEEN = 0xCCFFFFFF;

    // -------------------------------------------------------------------------
    // Exact Atlas UV Origins (verified 1:1 with tools/generate_v3_ui_assets.py)
    // -------------------------------------------------------------------------
    public static final int NINE_SLICE_SRC = 32;
    public static final int NINE_SLICE_BORDER = 8;

    public static final int TANK_FRAME_U = 0;
    public static final int TANK_FRAME_V = 68;
    public static final int TANK_FRAME_W = 18;
    public static final int TANK_FRAME_H = 54;

    public static final int TANK_GLASS_U = 20;
    public static final int TANK_GLASS_V = 68;
    public static final int TANK_INNER_W = 16;
    public static final int TANK_INNER_H = 52;
    public static final int TANK_RIPPLE_PERIOD = 10;
    public static final int TANK_REPEAT_H = 40;

    public static final int ENERGY_FRAME_U = 132;
    public static final int ENERGY_FRAME_V = 68;
    public static final int ENERGY_FRAME_W = 10;
    public static final int ENERGY_FRAME_H = 54;
    public static final int ENERGY_FILL_U = 144;
    public static final int ENERGY_FILL_V = 68;
    public static final int ENERGY_INNER_W = 8;
    public static final int ENERGY_INNER_H = 52;

    public static final int PRESSURE_FRAME_U = 154;
    public static final int PRESSURE_FRAME_V = 68;
    public static final int PRESSURE_FRAME_W = 12;
    public static final int PRESSURE_FRAME_H = 54;
    public static final int PRESSURE_FILL_U = 168;
    public static final int PRESSURE_FILL_V = 68;
    public static final int PRESSURE_INNER_W = 10;
    public static final int PRESSURE_INNER_H = 52;

    public static final int DIAL_PRESSURE_U = 180;
    public static final int DIAL_PRESSURE_V = 68;
    public static final int DIAL_ROTOR_U = 210;
    public static final int DIAL_ROTOR_V = 68;
    public static final int DIAL_GLASS_U = 180;
    public static final int DIAL_GLASS_V = 98;
    public static final int DIAL_SIZE = 28;

    public static final int ARROW_EMPTY_U = 0;
    public static final int ARROW_V = 128;
    public static final int ARROW_W = 26;
    public static final int ARROW_H = 16;

    public static final int WIDE_BAR_EMPTY_U = 0;
    public static final int WIDE_BAR_V = 148;
    public static final int WIDE_BAR_W = 44;
    public static final int WIDE_BAR_H = 10;

    public static final int FLAME_EMPTY_U = 0;
    public static final int FLAME_V = 164;
    public static final int FLAME_SIZE = 14;

    public static final int JEI_TAB_IDLE_U = 64;
    public static final int JEI_TAB_HOVER_U = 88;
    public static final int JEI_TAB_V = 164;
    public static final int JEI_TAB_W = 22;
    public static final int JEI_TAB_H = 18;

    public static final int LED_V = 164;
    public static final int LED_SIZE = 10;

    public static final int SLOT_HOVER_U = 148;
    public static final int SLOT_HOVER_V = 36;

    public static final int CODEX_RIGHT_TAB_V = 188;
    public static final int CODEX_RIGHT_TAB_H = 22;
    public static final int CODEX_RIGHT_TAB_IDLE_U = 0;
    public static final int CODEX_RIGHT_TAB_IDLE_W = 26;
    public static final int CODEX_RIGHT_TAB_HOVER_U = 32;
    public static final int CODEX_RIGHT_TAB_HOVER_W = 28;
    public static final int CODEX_RIGHT_TAB_ACTIVE_U = 64;
    public static final int CODEX_RIGHT_TAB_ACTIVE_W = 30;

    // -------------------------------------------------------------------------
    // Widget Enums
    // -------------------------------------------------------------------------
    public enum PanelTheme {
        OBSIDIAN_CHASSIS(0, 0),
        GLOSS_CHAMBER(32, 0),
        HEADER_STRIP(64, 0),
        TOOLTIP_CARD(96, 0);

        public final int u;
        public final int v;

        PanelTheme(int u, int v) {
            this.u = u;
            this.v = v;
        }
    }

    public enum SlotKind {
        STANDARD(0, 36, 18, 18, -1, -1),
        OUTPUT_LARGE(20, 36, 26, 26, -5, -5),
        CATALYST(48, 36, 18, 18, -1, -1),
        FUEL(68, 36, 18, 18, -1, -1),
        FLUID_IO(88, 36, 18, 18, -1, -1),
        UPGRADE(108, 36, 18, 18, -1, -1),
        ARMOR_INFUSE(128, 36, 18, 18, -1, -1);

        public final int u;
        public final int v;
        public final int w;
        public final int h;
        public final int offsetX;
        public final int offsetY;

        SlotKind(int u, int v, int w, int h, int offsetX, int offsetY) {
            this.u = u;
            this.v = v;
            this.w = w;
            this.h = h;
            this.offsetX = offsetX;
            this.offsetY = offsetY;
        }
    }

    public enum FluidStyle {
        CREAMY_LATEX(40, 68, 0xEEFFFDF8),
        MOLTEN_LATEX(58, 68, 0xEEFF8644),
        BIOLUMINESCENT_GEL(76, 68, 0xEE9CFFFF),
        BLACK_LATEX(94, 68, 0xEE9BB2DA),
        VIOLET_GOO(112, 68, 0xEEE8B2FF);

        public final int u;
        public final int v;
        public final int meniscusArgb;

        FluidStyle(int u, int v, int meniscusArgb) {
            this.u = u;
            this.v = v;
            this.meniscusArgb = meniscusArgb;
        }
    }

    public enum ProgressTheme {
        MAGENTA(28, 46, 0xCCFFD6EA),
        MOLTEN_CRIMSON(56, 92, 0xCCFFD0A0),
        NEON_CYAN(84, 138, 0xCCD8FFFF),
        STEEL_AMBER(112, 184, 0xCCFFF0B8),
        VIOLET_PLASMA(140, 46, 0xCCEED2FF);

        public final int arrowU;
        public final int wideBarU;
        public final int sheenArgb;

        ProgressTheme(int arrowU, int wideBarU, int sheenArgb) {
            this.arrowU = arrowU;
            this.wideBarU = wideBarU;
            this.sheenArgb = sheenArgb;
        }
    }

    public enum FlameStyle {
        AMBER(16, 0x00FFF8D6),
        MOLTEN_CRIMSON(32, 0x00FFBE98),
        ELECTRIC_CYAN(48, 0x00D8FFFF);

        public final int u;
        public final int flickerRgb;

        FlameStyle(int u, int flickerRgb) {
            this.u = u;
            this.flickerRgb = flickerRgb;
        }
    }

    public enum LedState {
        IDLE(112),
        ACTIVE(124),
        WARNING(136),
        FAULT(148);

        public final int u;

        LedState(int u) {
            this.u = u;
        }
    }

    public enum SmallIcon {
        PLUS(160),
        DROPLET(174),
        BOLT(188),
        PRESSURE(202),
        GEAR(216);

        public final int u;

        SmallIcon(int u) {
            this.u = u;
        }
    }

    // -------------------------------------------------------------------------
    // Pure-Java Geometry & Canonical Machine Layout Contracts
    // -------------------------------------------------------------------------
    public record Rect(int x, int y, int w, int h) {
        public Rect {
            if (w < 0 || h < 0) {
                throw new IllegalArgumentException("Rect dimensions must be non-negative: " + w + "x" + h);
            }
        }

        public int right() {
            return x + w;
        }

        public int bottom() {
            return y + h;
        }

        public boolean contains(double px, double py) {
            return px >= x && px < right() && py >= y && py < bottom();
        }

        public boolean intersects(Rect other) {
            return this.x < other.right()
                    && this.right() > other.x
                    && this.y < other.bottom()
                    && this.bottom() > other.y;
        }

        public boolean fitsInside(int boundW, int boundH) {
            return x >= 0 && y >= 0 && right() <= boundW && bottom() <= boundH;
        }
    }

    public record WidgetPlacement(String id, Rect bounds, String kind) {}

    /**
     * Canonical layout blueprint for a LatexCraft machine screen, used both by machine screens
     * and by the automated JUnit layout-bounds suite + QA preview sheet renderer.
     */
    public record MachineLayoutSpec(
            String machineId,
            String displayNameEn,
            String displayNameIt,
            int panelW,
            int panelH,
            int accentArgb,
            int headerSafeMarginX,
            Rect inventoryLabelRect,
            Rect jeiClickArea,
            List<WidgetPlacement> widgets
    ) {
        public int titleBudgetPx() {
            return panelW - (headerSafeMarginX * 2);
        }
    }

    /**
     * Verified zero-overlap layout specifications for ALL 10 LatexCraft machines
     * (legacy Vulcanizer + all 9 Wave 1 industrial machines).
     */
    public static final List<MachineLayoutSpec> CANONICAL_MACHINE_LAYOUTS = List.of(
            // 0: Legacy Vulcanizer (176x166, pixel-locked to vulcanizer.png)
            new MachineLayoutSpec(
                    "vulcanizer",
                    "Latex Vulcanizer",
                    "Vulcanizzatore di Lattice",
                    176, 166, COL_ACCENT_MAGENTA, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(92, 37, 26, 12),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 17, 6, 52), "energy"),
                            new WidgetPlacement("fluid_tank", new Rect(18, 17, 16, 52), "tank:creamy_latex"),
                            new WidgetPlacement("slot_latex", new Rect(45, 16, 18, 18), "slot:fluid"),
                            new WidgetPlacement("slot_catalyst", new Rect(67, 16, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("flame", new Rect(59, 37, 12, 12), "flame:amber"),
                            new WidgetPlacement("slot_fuel", new Rect(56, 52, 18, 18), "slot:fuel"),
                            new WidgetPlacement("progress_arrow", new Rect(92, 37, 26, 12), "arrow:magenta"),
                            new WidgetPlacement("slot_output", new Rect(123, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("status_led", new Rect(156, 19, 10, 10), "led:active")
                    )
            ),
            // 1: Industrial Vulcanizer
            new MachineLayoutSpec(
                    "industrial_vulcanizer",
                    "Industrial Vulcanizer",
                    "Vulcanizzatore Industriale",
                    176, 166, COL_ACCENT_MAGENTA, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(91, 35, 26, 16),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("fluid_tank", new Rect(20, 16, 18, 54), "tank:creamy_latex"),
                            new WidgetPlacement("slot_input", new Rect(44, 18, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_catalyst", new Rect(65, 18, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("flame", new Rect(56, 37, 14, 14), "flame:amber"),
                            new WidgetPlacement("slot_fuel", new Rect(54, 52, 18, 18), "slot:fuel"),
                            new WidgetPlacement("progress_arrow", new Rect(91, 35, 26, 16), "arrow:magenta"),
                            new WidgetPlacement("slot_output", new Rect(121, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 2: High-Pressure Polymer Extruder
            new MachineLayoutSpec(
                    "polymer_extruder",
                    "Polymer Extruder",
                    "Estrusore Polimeri",
                    176, 166, COL_ACCENT_AMBER, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(88, 35, 26, 16),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("pressure_bar", new Rect(20, 16, 12, 54), "pressure_bar"),
                            new WidgetPlacement("slot_polymer", new Rect(40, 20, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_die_metal", new Rect(61, 20, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("slot_upgrade", new Rect(50, 48, 18, 18), "slot:upgrade"),
                            new WidgetPlacement("progress_arrow", new Rect(88, 35, 26, 16), "arrow:amber"),
                            new WidgetPlacement("slot_output", new Rect(119, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 3: Molten Latex Foundry
            new MachineLayoutSpec(
                    "molten_latex_foundry",
                    "Molten Latex Foundry",
                    "Fonderia Lattice Fuso",
                    176, 166, COL_ACCENT_CRIMSON, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(91, 35, 26, 16),
                    List.of(
                            new WidgetPlacement("molten_tank", new Rect(8, 16, 18, 54), "tank:molten_latex"),
                            new WidgetPlacement("slot_bucket", new Rect(29, 52, 18, 18), "slot:fluid"),
                            new WidgetPlacement("slot_alloy_a", new Rect(46, 18, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_alloy_b", new Rect(67, 18, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("molten_flame", new Rect(59, 37, 14, 14), "flame:molten"),
                            new WidgetPlacement("slot_fuel", new Rect(57, 52, 18, 18), "slot:fuel"),
                            new WidgetPlacement("progress_arrow", new Rect(91, 35, 26, 16), "arrow:crimson"),
                            new WidgetPlacement("slot_output", new Rect(121, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 4: Steel-Rubber Laminator
            new MachineLayoutSpec(
                    "steel_rubber_laminator",
                    "Steel-Rubber Laminator",
                    "Laminatore Acciaio-Gomma",
                    176, 166, COL_ACCENT_AMBER, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(76, 54, 44, 10),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("slot_steel", new Rect(24, 20, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_rubber", new Rect(24, 44, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("pressure_dial", new Rect(52, 20, 28, 28), "dial:pressure"),
                            new WidgetPlacement("slot_core", new Rect(86, 25, 18, 18), "slot:armor"),
                            new WidgetPlacement("wide_progress", new Rect(76, 54, 44, 10), "widebar:amber"),
                            new WidgetPlacement("slot_output", new Rect(119, 25, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 5: Polymer Centrifuge & Ore Refinery
            new MachineLayoutSpec(
                    "polymer_centrifuge",
                    "Polymer Centrifuge",
                    "Centrifuga Polimeri",
                    176, 166, COL_ACCENT_VIOLET, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(73, 21, 28, 28),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("slot_ore_input", new Rect(24, 34, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_reagent", new Rect(46, 34, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("rotor_dial", new Rect(73, 21, 28, 28), "dial:rotor"),
                            new WidgetPlacement("wide_progress", new Rect(65, 54, 44, 10), "widebar:magenta"),
                            new WidgetPlacement("slot_out_primary", new Rect(114, 18, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_out_byproduct", new Rect(114, 42, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("fluid_out_tank", new Rect(136, 16, 18, 54), "tank:violet_goo"),
                            new WidgetPlacement("status_led", new Rect(158, 18, 10, 10), "led:active")
                    )
            ),
            // 6: Pressurized Curing Autoclave
            new MachineLayoutSpec(
                    "curing_autoclave",
                    "Curing Autoclave",
                    "Autoclave di Cura",
                    176, 166, COL_ACCENT_CRIMSON, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(91, 35, 26, 16),
                    List.of(
                            new WidgetPlacement("pressure_bar", new Rect(7, 16, 12, 54), "pressure_bar"),
                            new WidgetPlacement("fluid_tank", new Rect(22, 16, 18, 54), "tank:molten_latex"),
                            new WidgetPlacement("slot_item", new Rect(46, 20, 18, 18), "slot:armor"),
                            new WidgetPlacement("slot_reagent", new Rect(67, 20, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("pressure_dial", new Rect(52, 41, 28, 28), "dial:pressure"),
                            new WidgetPlacement("progress_arrow", new Rect(91, 35, 26, 16), "arrow:crimson"),
                            new WidgetPlacement("slot_output", new Rect(121, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 7: Bioluminescent Resin Synthesizer
            new MachineLayoutSpec(
                    "bio_resin_synthesizer",
                    "Bio-Resin Synthesizer",
                    "Sintetizzatore Bio-Resina",
                    176, 166, COL_ACCENT_CYAN, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(88, 35, 26, 16),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("bio_tank", new Rect(20, 16, 18, 54), "tank:bio_gel"),
                            new WidgetPlacement("slot_flora", new Rect(44, 20, 18, 18), "slot:standard"),
                            new WidgetPlacement("slot_phosphor", new Rect(65, 20, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("arc_flame", new Rect(57, 46, 14, 14), "flame:cyan"),
                            new WidgetPlacement("progress_arrow", new Rect(88, 35, 26, 16), "arrow:cyan"),
                            new WidgetPlacement("slot_output", new Rect(119, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 8: Latex-Steel Infusion Chamber
            new MachineLayoutSpec(
                    "latex_steel_infuser",
                    "Latex-Steel Infuser",
                    "Camera Infusione Acciaio",
                    176, 166, COL_ACCENT_VIOLET, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(92, 35, 26, 16),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("fluid_tank", new Rect(20, 16, 18, 54), "tank:black_latex"),
                            new WidgetPlacement("slot_blank", new Rect(44, 34, 18, 18), "slot:armor"),
                            new WidgetPlacement("slot_core_top", new Rect(66, 18, 18, 18), "slot:catalyst"),
                            new WidgetPlacement("slot_core_bot", new Rect(66, 50, 18, 18), "slot:upgrade"),
                            new WidgetPlacement("progress_arrow", new Rect(92, 35, 26, 16), "arrow:violet"),
                            new WidgetPlacement("slot_output", new Rect(122, 30, 26, 26), "slot:output"),
                            new WidgetPlacement("jei_tab", new Rect(150, 51, 22, 18), "jei_tab"),
                            new WidgetPlacement("status_led", new Rect(156, 18, 10, 10), "led:active")
                    )
            ),
            // 9: Vacuum Latex Condenser
            new MachineLayoutSpec(
                    "vacuum_latex_condenser",
                    "Vacuum Latex Condenser",
                    "Condensatore Sottovuoto",
                    176, 166, COL_ACCENT_EMERALD, 12,
                    new Rect(8, 73, 160, 9),
                    new Rect(62, 54, 44, 10),
                    List.of(
                            new WidgetPlacement("energy", new Rect(7, 16, 10, 54), "energy"),
                            new WidgetPlacement("pressure_dial", new Rect(24, 21, 28, 28), "dial:pressure"),
                            new WidgetPlacement("slot_filter", new Rect(60, 25, 18, 18), "slot:upgrade"),
                            new WidgetPlacement("slot_pearl_out", new Rect(86, 25, 18, 18), "slot:standard"),
                            new WidgetPlacement("wide_progress", new Rect(62, 54, 44, 10), "widebar:cyan"),
                            new WidgetPlacement("fluid_tank", new Rect(116, 16, 18, 54), "tank:creamy_latex"),
                            new WidgetPlacement("slot_bucket_io", new Rect(138, 34, 18, 18), "slot:fluid"),
                            new WidgetPlacement("status_led", new Rect(158, 18, 10, 10), "led:active")
                    )
            )
    );

    private LatexUiKit() {}

    // -------------------------------------------------------------------------
    // Pure-Java Scaling, Formatting & Text Budget Helpers
    // -------------------------------------------------------------------------

    public static float clamp01(float value) {
        if (!Float.isFinite(value)) {
            return 0.0F;
        }
        return Math.max(0.0F, Math.min(1.0F, value));
    }

    public static int scalePixels(int value, int max, int maxPixels) {
        if (value <= 0 || max <= 0 || maxPixels <= 0) {
            return 0;
        }
        if (value >= max) {
            return maxPixels;
        }
        return Math.max(1, (int) Math.ceil((double) value * maxPixels / (double) max));
    }

    public static int computePercent(int value, int max) {
        if (value <= 0 || max <= 0) {
            return 0;
        }
        if (value >= max) {
            return 100;
        }
        return Math.max(1, Math.min(100, Math.round((value * 100.0F) / max)));
    }

    public static String formatTicksAsSeconds(int ticks) {
        if (ticks <= 0) {
            return "0.0";
        }
        int tenths = (ticks * 10 + 10) / 20;
        return (tenths / 10) + "." + (tenths % 10);
    }

    public static String formatMillibuckets(int amountMb, int capacityMb) {
        int safeAmt = Math.max(0, amountMb);
        int safeCap = Math.max(1, capacityMb);
        return String.format(Locale.ROOT, "%d / %d mB (%d%%)", safeAmt, safeCap, computePercent(safeAmt, safeCap));
    }

    public static String formatEnergy(int energyFe, int capacityFe) {
        int safeAmt = Math.max(0, energyFe);
        int safeCap = Math.max(1, capacityFe);
        return String.format(Locale.ROOT, "%d / %d FE (%d%%)", safeAmt, safeCap, computePercent(safeAmt, safeCap));
    }

    public static String formatPressure(int psi, int maxPsi) {
        int safePsi = Math.max(0, psi);
        int safeMax = Math.max(1, maxPsi);
        return String.format(Locale.ROOT, "%d / %d PSI (%d%%)", safePsi, safeMax, computePercent(safePsi, safeMax));
    }

    /** Standard Minecraft bitmap font width estimate for headless layout-bounds tests. */
    public static int estimateTextWidthPx(String text) {
        if (text == null || text.isEmpty()) {
            return 0;
        }
        int width = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            width += switch (c) {
                case '!', ',', '.', ':', ';', '|', 'i' -> 2;
                case '\'', '`', 'l', 'ì' -> 3;
                case ' ', '[', ']', 't', 'I' -> 4;
                case '"', '(', ')', '*', '<', '>', '{', '}', 'f', 'k', '•' -> 5;
                case '@', '~', '—' -> 7;
                default -> 6;
            };
        }
        return width;
    }

    public static boolean isHovering(int originX, int originY, Rect relRect, double mouseX, double mouseY) {
        return relRect.contains(mouseX - originX, mouseY - originY);
    }

    // -------------------------------------------------------------------------
    // Panels & Nine-Slice Blitting
    // -------------------------------------------------------------------------

    /**
     * Blits the standard {@code 176x166} obsidian-steel base chassis with pre-etched player
     * inventory + hotbar wells at {@code (8, 84)} and {@code (8, 142)}, plus a glowing header accent.
     */
    public static void drawStandardMachineBase(GuiGraphicsExtractor g, int x, int y, int accentArgb) {
        g.blit(
                GuiPipeline.TEXTURED,
                PANEL_BASE_TEXTURE,
                x, y,
                0.0F, 0.0F,
                STANDARD_PANEL_W, STANDARD_PANEL_H,
                ATLAS_SIZE, ATLAS_SIZE
        );
        drawHeaderAccent(g, x, y, STANDARD_PANEL_W, accentArgb);
    }

    /** Draws a crisp 1px neon-latex gloss accent line cleanly across the top header separator. */
    public static void drawHeaderAccent(GuiGraphicsExtractor g, int x, int y, int panelW, int accentArgb) {
        int rgb = accentArgb & 0x00FFFFFF;
        g.fill(x + 12, y + 14, x + panelW - 12, y + 15, 0xCC000000 | rgb);
        int highlightW = Math.max(16, (panelW - 40) / 3);
        int hx = x + (panelW - highlightW) / 2;
        g.fill(hx, y + 14, hx + highlightW, y + 15, 0xFF000000 | rgb);
    }

    /** Draws an arbitrarily-sized rounded beveled panel using exact tiled 9-slice blitting. */
    public static void drawPanel(GuiGraphicsExtractor g, int x, int y, int w, int h, PanelTheme theme) {
        drawNineSlice(
                g, WIDGETS_ATLAS,
                x, y, w, h,
                theme.u, theme.v,
                NINE_SLICE_SRC, NINE_SLICE_SRC,
                NINE_SLICE_BORDER,
                ATLAS_SIZE, ATLAS_SIZE
        );
    }

    /**
     * Pixel-crisp tiled 9-slice renderer using standard MC 26.4 10-arg {@code blit} (zero blur or
     * corner distortion at any panel width/height).
     */
    public static void drawNineSlice(
            GuiGraphicsExtractor g,
            Identifier texture,
            int x, int y, int w, int h,
            int u, int v, int srcW, int srcH,
            int border,
            int texW, int texH
    ) {
        if (w <= 0 || h <= 0) {
            return;
        }
        int bX = Math.min(border, w / 2);
        int bY = Math.min(border, h / 2);
        int innerW = Math.max(0, w - bX * 2);
        int innerH = Math.max(0, h - bY * 2);
        int srcInnerW = Math.max(1, srcW - border * 2);
        int srcInnerH = Math.max(1, srcH - border * 2);

        // 4 corners
        g.blit(GuiPipeline.TEXTURED, texture, x, y, u, v, bX, bY, texW, texH);
        g.blit(GuiPipeline.TEXTURED, texture, x + w - bX, y, u + srcW - bX, v, bX, bY, texW, texH);
        g.blit(GuiPipeline.TEXTURED, texture, x, y + h - bY, u, v + srcH - bY, bX, bY, texW, texH);
        g.blit(GuiPipeline.TEXTURED, texture, x + w - bX, y + h - bY, u + srcW - bX, v + srcH - bY, bX, bY, texW, texH);

        // Top & bottom tiled edges
        for (int ox = 0; ox < innerW; ox += srcInnerW) {
            int cw = Math.min(srcInnerW, innerW - ox);
            g.blit(GuiPipeline.TEXTURED, texture, x + bX + ox, y, u + border, v, cw, bY, texW, texH);
            g.blit(GuiPipeline.TEXTURED, texture, x + bX + ox, y + h - bY, u + border, v + srcH - bY, cw, bY, texW, texH);
        }

        // Left & right tiled edges
        for (int oy = 0; oy < innerH; oy += srcInnerH) {
            int ch = Math.min(srcInnerH, innerH - oy);
            g.blit(GuiPipeline.TEXTURED, texture, x, y + bY + oy, u, v + border, bX, ch, texW, texH);
            g.blit(GuiPipeline.TEXTURED, texture, x + w - bX, y + bY + oy, u + srcW - bX, v + border, bX, ch, texW, texH);
        }

        // Tiled center fill
        for (int oy = 0; oy < innerH; oy += srcInnerH) {
            int ch = Math.min(srcInnerH, innerH - oy);
            for (int ox = 0; ox < innerW; ox += srcInnerW) {
                int cw = Math.min(srcInnerW, innerW - ox);
                g.blit(GuiPipeline.TEXTURED, texture, x + bX + ox, y + bY + oy, u + border, v + border, cw, ch, texW, texH);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Text & Title Clamping (Zero Clipping / Rivet Collision)
    // -------------------------------------------------------------------------

    /**
     * Draws a centered header title cleanly bounded within {@code [sideMargin, panelW - sideMargin]},
     * automatically ellipsizing if a locale string exceeds the header pixel budget.
     *
     * @return {@code true} if the title had to be truncated with {@code "..."}
     */
    public static boolean drawCenteredTitle(
            GuiGraphicsExtractor g,
            Font font,
            Component title,
            int originX,
            int titleY,
            int panelW,
            int sideMargin,
            int color
    ) {
        int maxWidth = Math.max(24, panelW - sideMargin * 2);
        String raw = title.getString();
        int rawW = font.width(raw);
        if (rawW <= maxWidth) {
            int drawX = originX + (panelW - rawW) / 2;
            g.text(font, title, drawX, titleY, color, false);
            return false;
        }
        int ellipsisW = font.width("...");
        String clipped = font.plainSubstrByWidth(raw, Math.max(0, maxWidth - ellipsisW)) + "...";
        int drawX = originX + (panelW - font.width(clipped)) / 2;
        g.text(font, clipped, drawX, titleY, color, false);
        return true;
    }

    /**
     * Draws single-line text left-aligned at {@code (x, y)}, ellipsizing cleanly if wider than
     * {@code maxWidth}.
     *
     * @return {@code true} if the string was truncated
     */
    public static boolean drawEllipsizedText(
            GuiGraphicsExtractor g,
            Font font,
            Component text,
            int x,
            int y,
            int maxWidth,
            int color
    ) {
        String raw = text.getString();
        if (font.width(raw) <= maxWidth) {
            g.text(font, text, x, y, color, false);
            return false;
        }
        int ellipsisW = font.width("...");
        String clipped = font.plainSubstrByWidth(raw, Math.max(0, maxWidth - ellipsisW)) + "...";
        g.text(font, clipped, x, y, color, false);
        return true;
    }

    // -------------------------------------------------------------------------
    // Slots
    // -------------------------------------------------------------------------

    /**
     * Draws a recessed obsidian item slot anchored to the container slot's 16×16 item origin
     * {@code (itemX, itemY)}. Automatically offsets by {@code -1,-1} (18×18) or {@code -5,-5}
     * (26×26 brushed-steel output pedestal).
     */
    public static void drawSlot(GuiGraphicsExtractor g, int itemX, int itemY, SlotKind kind) {
        g.blit(
                GuiPipeline.TEXTURED,
                WIDGETS_ATLAS,
                itemX + kind.offsetX,
                itemY + kind.offsetY,
                kind.u, kind.v,
                kind.w, kind.h,
                ATLAS_SIZE, ATLAS_SIZE
        );
    }

    /** Draws a grid of recessed slots with standard 18px pitch. */
    public static void drawSlotGrid(GuiGraphicsExtractor g, int startItemX, int startItemY, int cols, int rows, SlotKind kind) {
        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < cols; c++) {
                drawSlot(g, startItemX + c * 18, startItemY + r * 18, kind);
            }
        }
    }

    /** Draws a subtle gloss hover highlight frame around an interactive slot or area. */
    public static void drawSlotHoverGloss(GuiGraphicsExtractor g, int frameX, int frameY) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, frameX, frameY, SLOT_HOVER_U, SLOT_HOVER_V, 18, 18, ATLAS_SIZE, ATLAS_SIZE);
    }

    // -------------------------------------------------------------------------
    // Fluid Tanks, Energy Bars, Pressure Gauges & Dials
    // -------------------------------------------------------------------------

    /**
     * Draws a complete {@code 18x54} sight-glass fluid tank at {@code (frameX, frameY)} with
     * animated scrolling liquid fill, shifting glossy meniscus, and etched 25/50/75% graduation marks.
     */
    public static void drawFluidTank(
            GuiGraphicsExtractor g,
            int frameX,
            int frameY,
            int amountMb,
            int capacityMb,
            FluidStyle style,
            long nowMs
    ) {
        // 1. Recessed obsidian frame
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, frameX, frameY, TANK_FRAME_U, TANK_FRAME_V, TANK_FRAME_W, TANK_FRAME_H, ATLAS_SIZE, ATLAS_SIZE);

        // 2. Animated fluid fill inside (frameX+1, frameY+1, 16x52)
        int innerX = frameX + 1;
        int innerY = frameY + 1;
        int filled = scalePixels(amountMb, capacityMb, TANK_INNER_H);
        if (filled > 0) {
            int top = innerY + TANK_INNER_H - filled;
            int rippleOffset = (int) ((nowMs / 220L) % TANK_RIPPLE_PERIOD);
            int destY = top;
            int remaining = filled;
            int srcOffset = rippleOffset;
            while (remaining > 0) {
                int chunk = Math.min(remaining, TANK_REPEAT_H - srcOffset);
                g.blit(
                        GuiPipeline.TEXTURED,
                        WIDGETS_ATLAS,
                        innerX, destY,
                        style.u, style.v + srcOffset,
                        TANK_INNER_W, chunk,
                        ATLAS_SIZE, ATLAS_SIZE
                );
                destY += chunk;
                remaining -= chunk;
                srcOffset = 0;
            }

            // Shifting glossy liquid meniscus along surface
            g.fill(innerX, top, innerX + TANK_INNER_W, top + 1, style.meniscusArgb);
            int step = (int) ((nowMs / 300L) % 6L);
            int glintShift = step <= 3 ? step : (6 - step);
            int glintX = innerX + 1 + glintShift * 2;
            g.fill(glintX, top, Math.min(innerX + TANK_INNER_W, glintX + 4), top + 1, COL_MENISCUS_GLINT);
            if (filled >= 2) {
                g.fill(innerX, top + 1, innerX + TANK_INNER_W, top + 2, COL_MENISCUS_SHADE);
            }
        }

        // 3. Sight-glass reflection + etched graduation marks overlay
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, frameX, frameY, TANK_GLASS_U, TANK_GLASS_V, TANK_FRAME_W, TANK_FRAME_H, ATLAS_SIZE, ATLAS_SIZE);
    }

    /** Draws a complete {@code 10x54} electric cyan FE energy buffer bar at {@code (frameX, frameY)}. */
    public static void drawEnergyBar(
            GuiGraphicsExtractor g,
            int frameX,
            int frameY,
            int energyFe,
            int capacityFe,
            boolean activeDraw,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, frameX, frameY, ENERGY_FRAME_U, ENERGY_FRAME_V, ENERGY_FRAME_W, ENERGY_FRAME_H, ATLAS_SIZE, ATLAS_SIZE);
        int innerX = frameX + 1;
        int innerY = frameY + 1;
        int filled = scalePixels(energyFe, capacityFe, ENERGY_INNER_H);
        if (filled > 0) {
            int top = innerY + ENERGY_INNER_H - filled;
            int srcV = ENERGY_FILL_V + (ENERGY_INNER_H - filled);
            g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, innerX, top, ENERGY_FILL_U, srcV, ENERGY_INNER_W, filled, ATLAS_SIZE, ATLAS_SIZE);

            long periodMs = activeDraw ? 900L : 1800L;
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % periodMs) * Math.PI * 2.0) / periodMs);
            int glowAlpha = activeDraw ? (int) (36.0 + 74.0 * pulse) : (int) (14.0 + 28.0 * pulse);
            g.fill(innerX + 2, top, innerX + 5, innerY + ENERGY_INNER_H, (glowAlpha << 24) | 0x00A8FAFF);
            g.fill(innerX, top, innerX + ENERGY_INNER_W, top + 1, activeDraw ? 0xF0D8FDFF : 0xB89AF4FF);
        }
        for (int dy = 10; dy < ENERGY_INNER_H; dy += 10) {
            g.fill(innerX, innerY + dy, innerX + 3, innerY + dy + 1, 0x6612242E);
        }
    }

    /** Draws a {@code 12x54} emerald->amber->crimson pressurized gauge bar with redline pulse. */
    public static void drawPressureBar(
            GuiGraphicsExtractor g,
            int frameX,
            int frameY,
            int pressure,
            int maxPressure,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, frameX, frameY, PRESSURE_FRAME_U, PRESSURE_FRAME_V, PRESSURE_FRAME_W, PRESSURE_FRAME_H, ATLAS_SIZE, ATLAS_SIZE);
        int innerX = frameX + 1;
        int innerY = frameY + 1;
        int filled = scalePixels(pressure, maxPressure, PRESSURE_INNER_H);
        if (filled > 0) {
            int top = innerY + PRESSURE_INNER_H - filled;
            int srcV = PRESSURE_FILL_V + (PRESSURE_INNER_H - filled);
            g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, innerX, top, PRESSURE_FILL_U, srcV, PRESSURE_INNER_W, filled, ATLAS_SIZE, ATLAS_SIZE);
            float ratio = clamp01((float) pressure / Math.max(1, maxPressure));
            if (ratio >= 0.80F) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 450L) * Math.PI * 2.0) / 450.0);
                int warnAlpha = (int) (45.0 + 90.0 * pulse);
                g.fill(innerX, top, innerX + PRESSURE_INNER_W, top + 2, (warnAlpha << 24) | 0x00FF5244);
            } else {
                g.fill(innerX, top, innerX + PRESSURE_INNER_W, top + 1, COL_MENISCUS_LIGHT);
            }
        }
    }

    /**
     * Draws a {@code 28x28} brushed-steel circular pressure dial with animated needle and curved
     * glass dome reflection.
     */
    public static void drawPressureDial(
            GuiGraphicsExtractor g,
            int x,
            int y,
            float normalized01,
            int needleArgb,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, DIAL_PRESSURE_U, DIAL_PRESSURE_V, DIAL_SIZE, DIAL_SIZE, ATLAS_SIZE, ATLAS_SIZE);

        float clamped = clamp01(normalized01);
        // Subtle mechanical needle micro-tremor under high pressure
        float jitter = clamped > 0.75F ? (float) (Math.sin(nowMs * 0.04) * 0.015) : 0.0F;
        double deg = 135.0 + clamp01(clamped + jitter) * 270.0;
        double rad = Math.toRadians(deg);
        double cx = x + 13.5;
        double cy = y + 13.5;
        for (int r = 2; r <= 9; r++) {
            int px = (int) Math.round(cx + Math.cos(rad) * r);
            int py = (int) Math.round(cy + Math.sin(rad) * r);
            g.fill(px, py, px + 1, py + 1, needleArgb);
        }
        // Center brushed cap
        g.fill(x + 13, y + 13, x + 15, y + 15, 0xFFDCE4F2);
        // Glass reflection overlay
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, DIAL_GLASS_U, DIAL_GLASS_V, DIAL_SIZE, DIAL_SIZE, ATLAS_SIZE, ATLAS_SIZE);
    }

    /**
     * Draws a {@code 28x28} centrifuge chamber with 4-blade animated spinning rotor blades.
     */
    public static void drawCentrifugeRotor(
            GuiGraphicsExtractor g,
            int x,
            int y,
            boolean spinning,
            float speedRadPerSec,
            int bladeArgb,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, DIAL_ROTOR_U, DIAL_ROTOR_V, DIAL_SIZE, DIAL_SIZE, ATLAS_SIZE, ATLAS_SIZE);
        double baseAngle = spinning ? ((nowMs / 1000.0) * speedRadPerSec) : 0.35;
        double cx = x + 13.5;
        double cy = y + 13.5;
        int col = spinning ? bladeArgb : 0xFF5A647B;
        for (int b = 0; b < 4; b++) {
            double rad = baseAngle + b * (Math.PI / 2.0);
            for (int r = 3; r <= 9; r++) {
                int px = (int) Math.round(cx + Math.cos(rad) * r);
                int py = (int) Math.round(cy + Math.sin(rad) * r);
                g.fill(px, py, px + 1, py + 1, col);
            }
        }
        g.fill(x + 12, y + 12, x + 16, y + 16, spinning ? 0xFFE6C8FF : 0xFF7B869E);
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, DIAL_GLASS_U, DIAL_GLASS_V, DIAL_SIZE, DIAL_SIZE, ATLAS_SIZE, ATLAS_SIZE);
    }

    // -------------------------------------------------------------------------
    // Progress Arrows, Wide Bars, Flames, JEI Tabs, LEDs & Codex Tabs
    // -------------------------------------------------------------------------

    /** Draws a {@code 26x16} themed progress arrow with glossy traveling sheen pulse. */
    public static void drawProgressArrow(
            GuiGraphicsExtractor g,
            int x,
            int y,
            int progress,
            int maxProgress,
            ProgressTheme theme,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, ARROW_EMPTY_U, ARROW_V, ARROW_W, ARROW_H, ATLAS_SIZE, ATLAS_SIZE);
        int fillPx = scalePixels(progress, maxProgress, ARROW_W);
        if (fillPx > 0) {
            g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, theme.arrowU, ARROW_V, fillPx, ARROW_H, ATLAS_SIZE, ATLAS_SIZE);
            int shaftLen = Math.min(fillPx, ARROW_W - 8);
            if (shaftLen >= 4) {
                int pulseX = (int) ((nowMs / 75L) % shaftLen);
                int pulseEnd = Math.min(shaftLen, pulseX + 3);
                g.fill(x + pulseX, y + 6, x + pulseEnd, y + 7, theme.sheenArgb);
            }
        }
    }

    /** Draws a {@code 44x10} horizontal themed progress bar with glossy traveling sheen. */
    public static void drawWideProgressBar(
            GuiGraphicsExtractor g,
            int x,
            int y,
            int progress,
            int maxProgress,
            ProgressTheme theme,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, WIDE_BAR_EMPTY_U, WIDE_BAR_V, WIDE_BAR_W, WIDE_BAR_H, ATLAS_SIZE, ATLAS_SIZE);
        int fillPx = scalePixels(progress, maxProgress, WIDE_BAR_W);
        if (fillPx > 0) {
            g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, theme.wideBarU, WIDE_BAR_V, fillPx, WIDE_BAR_H, ATLAS_SIZE, ATLAS_SIZE);
            if (fillPx >= 6) {
                int pulseX = 2 + (int) ((nowMs / 65L) % Math.max(1, fillPx - 4));
                g.fill(x + pulseX, y + 2, Math.min(x + fillPx - 1, x + pulseX + 4), y + 3, COL_ARROW_SHEEN);
            }
        }
    }

    /** Draws a {@code 14x14} vertical-fill thermal flame indicator with warm core flicker. */
    public static void drawHeatFlame(
            GuiGraphicsExtractor g,
            int x,
            int y,
            int burnTime,
            int burnDuration,
            FlameStyle style,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, FLAME_EMPTY_U, FLAME_V, FLAME_SIZE, FLAME_SIZE, ATLAS_SIZE, ATLAS_SIZE);
        int burnPx = scalePixels(burnTime, burnDuration, FLAME_SIZE);
        if (burnPx > 0) {
            int offset = FLAME_SIZE - burnPx;
            g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y + offset, style.u, FLAME_V + offset, FLAME_SIZE, burnPx, ATLAS_SIZE, ATLAS_SIZE);
            if (burnPx >= 5) {
                double flicker = 0.5 + 0.5 * Math.sin(((nowMs % 420L) * Math.PI * 2.0) / 420.0);
                int alpha = (int) (35.0 + 70.0 * flicker);
                g.fill(x + 6, y + FLAME_SIZE - 4, x + 8, y + FLAME_SIZE - 2, (alpha << 24) | style.flickerRgb);
            }
        }
    }

    /** Draws a {@code 22x18} JEI recipe-click badge tab with hover neon highlight. */
    public static void drawJeiRecipeTab(GuiGraphicsExtractor g, int x, int y, boolean hovered) {
        int u = hovered ? JEI_TAB_HOVER_U : JEI_TAB_IDLE_U;
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, u, JEI_TAB_V, JEI_TAB_W, JEI_TAB_H, ATLAS_SIZE, ATLAS_SIZE);
    }

    /** Draws a subtle hover outline around any clickable JEI progress area. */
    public static void drawJeiHoverHighlight(GuiGraphicsExtractor g, int x, int y, int w, int h, int accentArgb) {
        int rgb = accentArgb & 0x00FFFFFF;
        g.fill(x - 1, y - 1, x + w + 1, y + h + 1, 0x22000000 | rgb);
        g.outline(x - 1, y - 1, w + 2, h + 2, 0x99000000 | rgb);
    }

    /** Draws a {@code 10x10} industrial machine status LED with subtle active pulse. */
    public static void drawStatusLed(GuiGraphicsExtractor g, int x, int y, LedState state, long nowMs) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, state.u, LED_V, LED_SIZE, LED_SIZE, ATLAS_SIZE, ATLAS_SIZE);
        if (state == LedState.ACTIVE || state == LedState.FAULT) {
            long period = state == LedState.FAULT ? 500L : 1400L;
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % period) * Math.PI * 2.0) / period);
            int alpha = (int) (30.0 + 75.0 * pulse);
            int rgb = state == LedState.FAULT ? 0x00FF4438 : 0x0066FFBE;
            g.fill(x + 3, y + 3, x + 7, y + 7, (alpha << 24) | rgb);
        }
    }

    /** Draws a {@code 12x12} crisp utility icon (plus, droplet, bolt, psi, gear). */
    public static void drawSmallIcon(GuiGraphicsExtractor g, int x, int y, SmallIcon icon) {
        g.blit(GuiPipeline.TEXTURED, WIDGETS_ATLAS, x, y, icon.u, LED_V, 12, 12, ATLAS_SIZE, ATLAS_SIZE);
    }

    /**
     * Draws a beveled rounded right-spine bookmark tab matching {@code latex_codex.png}'s left
     * spine geometry, eliminating flat untextured rectangles for Chapters X–XVIII.
     */
    public static void drawRightCodexTab(
            GuiGraphicsExtractor g,
            int drawX,
            int drawY,
            boolean hovered,
            boolean active,
            int accentRgb
    ) {
        int u = active ? CODEX_RIGHT_TAB_ACTIVE_U : (hovered ? CODEX_RIGHT_TAB_HOVER_U : CODEX_RIGHT_TAB_IDLE_U);
        int w = active ? CODEX_RIGHT_TAB_ACTIVE_W : (hovered ? CODEX_RIGHT_TAB_HOVER_W : CODEX_RIGHT_TAB_IDLE_W);
        g.blit(
                GuiPipeline.TEXTURED,
                WIDGETS_ATLAS,
                drawX, drawY,
                u, CODEX_RIGHT_TAB_V,
                w, CODEX_RIGHT_TAB_H,
                ATLAS_SIZE, ATLAS_SIZE
        );
        int fullAccent = 0xFF000000 | (accentRgb & 0x00FFFFFF);
        g.fill(drawX + w - 4, drawY + 3, drawX + w - 2, drawY + CODEX_RIGHT_TAB_H - 3, fullAccent);
        if (active || hovered) {
            g.fill(drawX + w - 5, drawY + 3, drawX + w - 4, drawY + CODEX_RIGHT_TAB_H - 3, 0x66000000 | (accentRgb & 0x00FFFFFF));
        }
    }

    // -------------------------------------------------------------------------
    // HUD Feathered Side Vignette Helper (Eliminates Hard Vertical HUD Seams)
    // -------------------------------------------------------------------------

    /**
     * Renders smooth 4-strip horizontally alpha-feathered left and right vignette bands so HUD
     * overlays ({@code GasMaskHudOverlay}, {@code RubberscreenHudOverlay}) never show hard vertical
     * seams on the sides of the screen.
     */
    public static void drawFeatheredSideVignette(
            GuiGraphicsExtractor g,
            int screenW,
            int screenH,
            int topBand,
            int bottomBand,
            int sideBand,
            int rgb,
            float maxAlpha
    ) {
        if (sideBand <= 0 || maxAlpha <= 0.002F) {
            return;
        }
        int y0 = Math.max(0, topBand);
        int y1 = Math.max(y0, screenH - bottomBand);
        if (y1 <= y0) {
            return;
        }
        int strips = 4;
        int cleanRgb = rgb & 0x00FFFFFF;
        for (int i = 0; i < strips; i++) {
            int xStart = (sideBand * i) / strips;
            int xEnd = (sideBand * (i + 1)) / strips;
            if (xEnd <= xStart) {
                continue;
            }
            // Quadratic falloff from screen edge inward
            float frac = 1.0F - ((i + 0.5F) / strips);
            float alpha = clamp01(maxAlpha * frac * frac);
            int aByte = Math.clamp(Math.round(alpha * 255.0F), 0, 255);
            if (aByte <= 0) {
                continue;
            }
            int argb = (aByte << 24) | cleanRgb;
            g.fill(xStart, y0, xEnd, y1, argb);
            g.fill(screenW - xEnd, y0, screenW - xStart, y1, argb);
        }
    }

    // -------------------------------------------------------------------------
    // Standardized Tooltip Builders
    // -------------------------------------------------------------------------

    public static List<Component> buildFluidTankTooltip(Component fluidTitle, int amountMb, int capacityMb) {
        return List.of(
                fluidTitle.copy().withStyle(ChatFormatting.WHITE),
                Component.literal(formatMillibuckets(amountMb, capacityMb)).withStyle(ChatFormatting.GRAY)
        );
    }

    public static List<Component> buildEnergyTooltip(Component title, int energyFe, int capacityFe, int activeFePerTick) {
        if (activeFePerTick > 0) {
            return List.of(
                    title.copy().withStyle(ChatFormatting.AQUA),
                    Component.literal(formatEnergy(energyFe, capacityFe)).withStyle(ChatFormatting.GRAY),
                    Component.translatableWithFallback(
                            "gui.latexcraft.common.fe_draw",
                            "Active Draw: %s FE/t",
                            activeFePerTick
                    ).withStyle(ChatFormatting.DARK_AQUA)
            );
        }
        return List.of(
                title.copy().withStyle(ChatFormatting.AQUA),
                Component.literal(formatEnergy(energyFe, capacityFe)).withStyle(ChatFormatting.GRAY)
        );
    }

    public static List<Component> buildPressureTooltip(Component title, int psi, int maxPsi) {
        float ratio = clamp01((float) psi / Math.max(1, maxPsi));
        ChatFormatting tone = ratio >= 0.80F
                ? ChatFormatting.RED
                : (ratio >= 0.55F ? ChatFormatting.GOLD : ChatFormatting.GREEN);
        return List.of(
                title.copy().withStyle(tone),
                Component.literal(formatPressure(psi, maxPsi)).withStyle(ChatFormatting.GRAY)
        );
    }

    public static Component buildJeiClickHint() {
        return Component.translatableWithFallback(
                "gui.latexcraft.common.jei_recipes",
                "Click to view recipes"
        ).withStyle(ChatFormatting.DARK_GRAY, ChatFormatting.ITALIC);
    }
}
