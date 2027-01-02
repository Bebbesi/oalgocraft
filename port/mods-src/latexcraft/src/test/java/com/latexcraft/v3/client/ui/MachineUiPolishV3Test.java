package com.latexcraft.v3.client.ui;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.machine.client.VulcanizerScreen;
import com.latexcraft.v3.client.ui.LatexUiKit.MachineLayoutSpec;
import com.latexcraft.v3.client.ui.LatexUiKit.Rect;
import com.latexcraft.v3.client.ui.LatexUiKit.WidgetPlacement;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for the shared V3 UI Design System ({@link LatexUiKit}),
 * bespoke dark-obsidian/gloss-latex sprite atlases, polished existing screens/HUDs/JEI categories,
 * and zero-overlap / zero-clipping layout invariants across all 10 LatexCraft machine GUIs.
 */
class MachineUiPolishV3Test {

    private static final Path PROJECT_ROOT = findProjectRoot();
    private static final Path GUI_V3_DIR =
            PROJECT_ROOT.resolve("src/main/resources/assets/latexcraft/textures/gui/v3");

    private static Path findProjectRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/java"))) {
                return cur;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft module root from " + Path.of("").toAbsolutePath());
    }

    @Test
    void allTenCanonicalMachineLayoutsHaveZeroOverlapAndFitTitleAndChamberBounds() {
        List<MachineLayoutSpec> layouts = LatexUiKit.CANONICAL_MACHINE_LAYOUTS;
        assertEquals(10, layouts.size(), "Expected legacy Vulcanizer + 9 Wave 1 machine layouts");

        Set<String> seenIds = new HashSet<>();
        for (MachineLayoutSpec spec : layouts) {
            assertTrue(seenIds.add(spec.machineId()), "Duplicate machine layout id: " + spec.machineId());
            assertEquals(LatexUiKit.STANDARD_PANEL_W, spec.panelW(), spec.machineId() + " panel width");
            assertEquals(LatexUiKit.STANDARD_PANEL_H, spec.panelH(), spec.machineId() + " panel height");

            // EN & IT titles must fit comfortably between steel corner rivets (no truncation or rivet clash)
            int titleBudget = spec.titleBudgetPx();
            int enW = LatexUiKit.estimateTextWidthPx(spec.displayNameEn());
            int itW = LatexUiKit.estimateTextWidthPx(spec.displayNameIt());
            assertTrue(enW <= titleBudget,
                    spec.machineId() + " EN title (" + enW + "px) exceeds rivet-safe budget " + titleBudget + "px");
            assertTrue(itW <= titleBudget,
                    spec.machineId() + " IT title (" + itW + "px) exceeds rivet-safe budget " + titleBudget + "px");

            // Inventory label rect sits strictly between divider (y=72) and inventory slot top border (y=83)
            Rect invLabel = spec.inventoryLabelRect();
            assertTrue(invLabel.fitsInside(spec.panelW(), spec.panelH()), spec.machineId() + " inv label out of panel");
            assertTrue(invLabel.y() >= 72 && invLabel.bottom() <= 83,
                    spec.machineId() + " inv label collides with divider/slots: " + invLabel);

            // JEI click area strictly fits inside the upper machine workspace
            Rect jei = spec.jeiClickArea();
            assertTrue(jei.fitsInside(spec.panelW(), spec.panelH()), spec.machineId() + " JEI click area out of bounds");
            assertTrue(jei.y() >= 15 && jei.bottom() <= 71, spec.machineId() + " JEI click area outside upper chamber");

            // Every widget strictly inside upper chamber [4..panelW-4, 15..71] and pairwise non-overlapping
            List<WidgetPlacement> widgets = spec.widgets();
            assertTrue(widgets.size() >= 8, spec.machineId() + " expected >= 8 widgets");
            Set<String> widgetIds = new HashSet<>();
            for (int i = 0; i < widgets.size(); i++) {
                WidgetPlacement a = widgets.get(i);
                assertTrue(widgetIds.add(a.id()), spec.machineId() + " duplicate widget id: " + a.id());
                Rect ra = a.bounds();
                assertTrue(ra.x() >= 4 && ra.right() <= spec.panelW() - 4,
                        spec.machineId() + "." + a.id() + " horizontal bounds out of chamber: " + ra);
                assertTrue(ra.y() >= 15 && ra.bottom() <= 71,
                        spec.machineId() + "." + a.id() + " vertical bounds out of chamber (15..71): " + ra);

                for (int j = i + 1; j < widgets.size(); j++) {
                    WidgetPlacement b = widgets.get(j);
                    assertFalse(ra.intersects(b.bounds()),
                            spec.machineId() + " widget overlap: " + a.id() + " " + ra + " intersects " + b.id() + " " + b.bounds());
                }
            }
        }
    }

    @Test
    void v3SpriteAtlasesAndLegacyTexturesExistWithValidDimensionsAndNonEmptyRegions() throws IOException {
        BufferedImage widgets = readPng(GUI_V3_DIR.resolve("widgets.png"), 256, 256);
        BufferedImage panelBase = readPng(GUI_V3_DIR.resolve("panel_base.png"), 256, 256);
        BufferedImage jeiCards = readPng(GUI_V3_DIR.resolve("jei_cards.png"), 256, 256);
        BufferedImage badges = readPng(GUI_V3_DIR.resolve("machine_badges.png"), 128, 128);

        // Verify existing GUI & HUD PNGs remain intact
        readPng(PROJECT_ROOT.resolve("src/main/resources/assets/latexcraft/textures/gui/vulcanizer.png"), 256, 256);
        readPng(PROJECT_ROOT.resolve("src/main/resources/assets/latexcraft/textures/gui/latex_codex.png"), 512, 512);
        readPng(PROJECT_ROOT.resolve("src/main/resources/assets/latexcraft/textures/misc/gas_mask_overlay.png"), 512, 288);

        // Verify every PanelTheme 9-slice region in widgets.png is populated
        for (LatexUiKit.PanelTheme theme : LatexUiKit.PanelTheme.values()) {
            assertRegionHasOpaquePixels(widgets, theme.u, theme.v, LatexUiKit.NINE_SLICE_SRC, LatexUiKit.NINE_SLICE_SRC,
                    "PanelTheme." + theme.name());
        }
        // Verify every SlotKind in widgets.png is populated
        for (LatexUiKit.SlotKind slot : LatexUiKit.SlotKind.values()) {
            assertRegionHasOpaquePixels(widgets, slot.u, slot.v, slot.w, slot.h, "SlotKind." + slot.name());
        }
        // Verify all 5 FluidStyle strips + tank frame & glass overlay
        assertRegionHasOpaquePixels(widgets, LatexUiKit.TANK_FRAME_U, LatexUiKit.TANK_FRAME_V,
                LatexUiKit.TANK_FRAME_W, LatexUiKit.TANK_FRAME_H, "TankFrame");
        assertRegionHasNonZeroAlpha(widgets, LatexUiKit.TANK_GLASS_U, LatexUiKit.TANK_GLASS_V,
                LatexUiKit.TANK_FRAME_W, LatexUiKit.TANK_FRAME_H, "TankGlass");
        for (LatexUiKit.FluidStyle fs : LatexUiKit.FluidStyle.values()) {
            assertRegionHasOpaquePixels(widgets, fs.u, fs.v, LatexUiKit.TANK_INNER_W, LatexUiKit.TANK_INNER_H,
                    "FluidStyle." + fs.name());
        }
        // Verify energy, pressure, circular dials, arrows, wide bars, flames, JEI tabs, LEDs, Codex right tabs
        assertRegionHasOpaquePixels(widgets, LatexUiKit.ENERGY_FILL_U, LatexUiKit.ENERGY_FILL_V, 8, 52, "EnergyFill");
        assertRegionHasOpaquePixels(widgets, LatexUiKit.PRESSURE_FILL_U, LatexUiKit.PRESSURE_FILL_V, 10, 52, "PressureFill");
        assertRegionHasOpaquePixels(widgets, LatexUiKit.DIAL_PRESSURE_U, LatexUiKit.DIAL_PRESSURE_V, 28, 28, "PressureDial");
        assertRegionHasOpaquePixels(widgets, LatexUiKit.DIAL_ROTOR_U, LatexUiKit.DIAL_ROTOR_V, 28, 28, "RotorDial");
        for (LatexUiKit.ProgressTheme pt : LatexUiKit.ProgressTheme.values()) {
            assertRegionHasOpaquePixels(widgets, pt.arrowU, LatexUiKit.ARROW_V, LatexUiKit.ARROW_W, LatexUiKit.ARROW_H,
                    "Arrow." + pt.name());
            assertRegionHasOpaquePixels(widgets, pt.wideBarU, LatexUiKit.WIDE_BAR_V, LatexUiKit.WIDE_BAR_W, LatexUiKit.WIDE_BAR_H,
                    "WideBar." + pt.name());
        }
        for (LatexUiKit.FlameStyle fl : LatexUiKit.FlameStyle.values()) {
            assertRegionHasOpaquePixels(widgets, fl.u, LatexUiKit.FLAME_V, LatexUiKit.FLAME_SIZE, LatexUiKit.FLAME_SIZE,
                    "Flame." + fl.name());
        }
        assertRegionHasOpaquePixels(widgets, LatexUiKit.JEI_TAB_IDLE_U, LatexUiKit.JEI_TAB_V, LatexUiKit.JEI_TAB_W, LatexUiKit.JEI_TAB_H, "JeiTabIdle");
        assertRegionHasOpaquePixels(widgets, LatexUiKit.JEI_TAB_HOVER_U, LatexUiKit.JEI_TAB_V, LatexUiKit.JEI_TAB_W, LatexUiKit.JEI_TAB_H, "JeiTabHover");
        for (LatexUiKit.LedState led : LatexUiKit.LedState.values()) {
            assertRegionHasOpaquePixels(widgets, led.u, LatexUiKit.LED_V, LatexUiKit.LED_SIZE, LatexUiKit.LED_SIZE, "Led." + led.name());
        }
        assertRegionHasOpaquePixels(widgets, LatexUiKit.CODEX_RIGHT_TAB_IDLE_U, LatexUiKit.CODEX_RIGHT_TAB_V, 26, 22, "CodexRightTabIdle");
        assertRegionHasOpaquePixels(widgets, LatexUiKit.CODEX_RIGHT_TAB_ACTIVE_U, LatexUiKit.CODEX_RIGHT_TAB_V, 30, 22, "CodexRightTabActive");

        // Verify panel_base, jei_cards, machine_badges
        assertRegionHasOpaquePixels(panelBase, 0, 0, 176, 166, "PanelBase176x166");
        assertRegionHasOpaquePixels(jeiCards, 0, 0, 164, 70, "JeiVulcanizerCard");
        assertRegionHasOpaquePixels(jeiCards, 0, 72, 186, 76, "JeiLatexTapCard");
        assertRegionHasOpaquePixels(jeiCards, 192, 0, 18, 18, "JeiDarkSlot");
        assertRegionHasOpaquePixels(jeiCards, 192, 20, 26, 26, "JeiOutputSlot");
        assertRegionHasOpaquePixels(jeiCards, 220, 68, 26, 16, "JeiMagentaArrow");
        assertRegionHasOpaquePixels(jeiCards, 220, 86, 26, 16, "JeiCyanArrow");
        assertRegionHasOpaquePixels(badges, 0, 0, 128, 16, "MachineBadgesRow0");
        assertRegionHasOpaquePixels(badges, 0, 16, 32, 16, "MachineBadgesRow1");
    }

    @Test
    void uiKitScalingFormattingAndGeometryMathAreSafeAndExact() {
        assertEquals(0.0F, LatexUiKit.clamp01(Float.NaN), 1e-6F);
        assertEquals(0.0F, LatexUiKit.clamp01(Float.NEGATIVE_INFINITY), 1e-6F);
        assertEquals(0.0F, LatexUiKit.clamp01(-0.5F), 1e-6F);
        assertEquals(1.0F, LatexUiKit.clamp01(2.5F), 1e-6F);
        assertEquals(0.42F, LatexUiKit.clamp01(0.42F), 1e-6F);

        assertEquals(0, LatexUiKit.scalePixels(0, 4000, 52));
        assertEquals(0, LatexUiKit.scalePixels(-10, 4000, 52));
        assertEquals(1, LatexUiKit.scalePixels(1, 4000, 52));
        assertEquals(26, LatexUiKit.scalePixels(2000, 4000, 52));
        assertEquals(52, LatexUiKit.scalePixels(4000, 4000, 52));
        assertEquals(52, LatexUiKit.scalePixels(9999, 4000, 52));

        assertEquals(0, LatexUiKit.computePercent(0, 4000));
        assertEquals(1, LatexUiKit.computePercent(1, 4000));
        assertEquals(50, LatexUiKit.computePercent(2000, 4000));
        assertEquals(100, LatexUiKit.computePercent(4000, 4000));

        assertEquals("0.0", LatexUiKit.formatTicksAsSeconds(0));
        assertEquals("0.0", VulcanizerScreen.formatTicksAsSeconds(-3));
        assertEquals("10.0", VulcanizerScreen.formatTicksAsSeconds(200));
        assertEquals("2000 / 4000 mB (50%)", LatexUiKit.formatMillibuckets(2000, 4000));
        assertEquals("5000 / 20000 FE (25%)", LatexUiKit.formatEnergy(5000, 20000));
        assertEquals("180 / 240 PSI (75%)", LatexUiKit.formatPressure(180, 240));

        Rect a = new Rect(10, 20, 30, 40);
        Rect b = new Rect(40, 20, 10, 10); // adjacent right edge, zero overlap
        Rect c = new Rect(39, 59, 5, 5);   // 1px corner overlap
        assertFalse(a.intersects(b), "Adjacent edge-touching rects must NOT be considered overlapping");
        assertTrue(a.intersects(c), "1px overlapping rects must report intersection");
        assertTrue(a.contains(10, 20));
        assertFalse(a.contains(40, 20));
        assertTrue(LatexUiKit.isHovering(100, 50, a, 115, 75));
        assertFalse(LatexUiKit.isHovering(100, 50, a, 105, 75));
    }

    @Test
    void polishedExistingScreensHudsAndJeiCategoriesFixAllAuditDefectsAndStaySideSafe() throws IOException {
        // 1. VulcanizerScreen: dynamic centered title, header accent, status LED, JEI hover highlight
        String vulcSrc = readUtf8NoBom(PROJECT_ROOT.resolve("src/main/java/com/latexcraft/machine/client/VulcanizerScreen.java"));
        assertTrue(vulcSrc.contains("LatexUiKit.drawCenteredTitle("), "VulcanizerScreen must center/clamp EN & IT titles");
        assertTrue(vulcSrc.contains("LatexUiKit.drawHeaderAccent("), "VulcanizerScreen must draw V3 header accent");
        assertTrue(vulcSrc.contains("LatexUiKit.drawStatusLed("), "VulcanizerScreen must draw status LED");
        assertTrue(vulcSrc.contains("LatexUiKit.drawJeiHoverHighlight("), "VulcanizerScreen must highlight JEI arrow on hover");

        // 2. LatexCodexScreen: textured right-spine tabs + ellipsized title/TOC rows
        String codexSrc = readUtf8NoBom(PROJECT_ROOT.resolve("src/main/java/com/latexcraft/book/client/LatexCodexScreen.java"));
        assertTrue(codexSrc.contains("LatexUiKit.drawRightCodexTab("), "Codex right tabs must use textured V3 tab sprites");
        assertTrue(codexSrc.contains("LatexUiKit.drawEllipsizedText("), "Codex titles & TOC rows must clamp width cleanly");

        // 3. GasMaskHudOverlay: F1 hidden HUD guard + feathered side vignette + filter durability pill
        String maskSrc = readUtf8NoBom(PROJECT_ROOT.resolve("src/main/java/com/latexcraft/client/fbx/GasMaskHudOverlay.java"));
        assertTrue(maskSrc.contains("mc.gui.hud.isHidden()"), "GasMaskHudOverlay must hide cleanly on F1");
        assertTrue(maskSrc.contains("LatexUiKit.drawFeatheredSideVignette("), "GasMaskHudOverlay fallback must feather side seams");
        assertTrue(maskSrc.contains("renderFilterIntegrityPill("), "GasMaskHudOverlay must show sleek filter durability indicator");

        // 4. RubberscreenHudOverlay: feathered side bands + preserved hot-path guards
        String rubberSrc = readUtf8NoBom(PROJECT_ROOT.resolve("src/main/java/com/latexcraft/v2/client/fx/RubberscreenHudOverlay.java"));
        assertTrue(rubberSrc.contains("LatexUiKit.drawFeatheredSideVignette("), "RubberscreenHudOverlay must feather side vignette");
        assertTrue(rubberSrc.contains("getActiveEffectsMap().isEmpty()"), "Must keep empty-effects fast skip");

        // 5. JEI Categories: strictly dedicated-server safe (ZERO net.minecraft.client.* or *.client.* imports!)
        //    and generous bilingual EN/IT text widths eliminating the LatexTap overlap & bottom clip
        String jeiVulcSrc = readUtf8NoBom(PROJECT_ROOT.resolve("src/main/java/com/latexcraft/compat/jei/VulcanizerRecipeCategory.java"));
        String jeiTapSrc = readUtf8NoBom(PROJECT_ROOT.resolve("src/main/java/com/latexcraft/compat/jei/LatexTapRecipeCategory.java"));
        for (String jeiSrc : List.of(jeiVulcSrc, jeiTapSrc)) {
            assertFalse(jeiSrc.contains("net.minecraft.client."), "JEI category must not import net.minecraft.client.*");
            assertFalse(jeiSrc.contains(".client.ui."), "JEI category must not import client UI package");
            assertTrue(jeiSrc.contains("textures/gui/v3/jei_cards.png"), "JEI category must use V3 dark-obsidian card atlas");
        }
        assertTrue(jeiTapSrc.contains("WIDTH = 186") && jeiTapSrc.contains("HEIGHT = 76"),
                "LatexTapRecipeCategory must be widened to 186x76 for EN/IT zero-overlap");
        // Verify IT bottle_hint fits strictly inside LatexTap rate box (WIDTH - 12 = 174px)
        int itBottleRatePx = LatexUiKit.estimateTextWidthPx("250 mB / 25.0s (Ampolla di Vetro)");
        assertTrue(itBottleRatePx <= 174, "IT bottle rate (" + itBottleRatePx + "px) must fit on 1 line inside 174px box");
    }

    @Test
    void uiPolishFragmentHasStrictEnItParityAndQaPreviewSheetExists() throws IOException {
        Path fragPath = PROJECT_ROOT.resolve("tools/v3_fragments/lc1_mach_ui_pol.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        String raw = readUtf8NoBom(fragPath);
        JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
        JsonObject en = root.getAsJsonObject("lang_en");
        JsonObject it = root.getAsJsonObject("lang_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "lc1_mach_ui_pol.json lang_en and lang_it must have 100% key parity");
        assertTrue(en.size() >= 8, "Expected >= 8 bilingual UI polish lang keys");

        // Verify tracked QA asset & preview generator tools unconditionally (safe on clean clones / remote cluster nodes)
        Path assetGen = PROJECT_ROOT.resolve("tools/generate_v3_ui_assets.py");
        Path previewGen = PROJECT_ROOT.resolve("tools/render_machine_gui_preview.py");
        assertTrue(Files.isRegularFile(assetGen), "Missing V3 UI asset generator: " + assetGen);
        assertTrue(Files.isRegularFile(previewGen), "Missing QA GUI preview sheet generator: " + previewGen);
        readUtf8NoBom(assetGen);
        readUtf8NoBom(previewGen);

        // When rendered under untracked build/, also verify the QA preview sheet decodes at high-res 2x scale
        Path previewPng = PROJECT_ROOT.resolve("build/qa_gui_sheets/machine_guis_preview.png");
        if (Files.isRegularFile(previewPng)) {
            BufferedImage preview = ImageIO.read(previewPng.toFile());
            assertNotNull(preview, "Preview sheet must decode as a valid PNG");
            assertTrue(preview.getWidth() >= 1600 && preview.getHeight() >= 900,
                    "Preview sheet must be high-res 2x visual sheet, got " + preview.getWidth() + "x" + preview.getHeight());
        }
    }

    @Test
    void wave3AllTenMachineScreensJeiCardsAndUiPolishFragmentPassZeroOverlapAndLocalizationChecks() throws IOException {
        // 1. All 9 V3 machine screens clamp titles via LatexUiKit.drawCenteredTitle and highlight JEI click areas
        List<String> v3Screens = List.of(
                "src/main/java/com/latexcraft/v3/machine/vulcanizer/client/IndustrialVulcanizerScreen.java",
                "src/main/java/com/latexcraft/v3/machine/vulcanizer/client/PolymerExtruderScreen.java",
                "src/main/java/com/latexcraft/v3/machine/foundry/client/MoltenFoundryScreen.java",
                "src/main/java/com/latexcraft/v3/machine/foundry/client/SteelLaminatorScreen.java",
                "src/main/java/com/latexcraft/v3/machine/refinery/client/PolymerCentrifugeScreen.java",
                "src/main/java/com/latexcraft/v3/machine/refinery/client/CuringAutoclaveScreen.java",
                "src/main/java/com/latexcraft/v3/machine/synthesis/client/BioResinSynthesizerScreen.java",
                "src/main/java/com/latexcraft/v3/machine/synthesis/client/LatexSteelInfuserScreen.java",
                "src/main/java/com/latexcraft/v3/machine/synthesis/client/VacuumLatexCondenserScreen.java"
        );
        for (String rel : v3Screens) {
            String src = readUtf8NoBom(PROJECT_ROOT.resolve(rel));
            assertTrue(src.contains("LatexUiKit.drawCenteredTitle("), rel + " must clamp/center EN & IT titles");
            assertTrue(src.contains("LatexUiKit.drawJeiHoverHighlight("), rel + " must highlight JEI click area on hover");
            assertTrue(src.contains("LatexUiKit.buildJeiClickHint()"), rel + " must include JEI click tooltip hint");
        }

        // 2. Wave 3 JEI category fixes: 's' time suffix, widened VacuumCondenser card, localized fluid tooltips
        String indJei = readUtf8NoBom(PROJECT_ROOT.resolve(
                "src/main/java/com/latexcraft/v3/machine/vulcanizer/client/jei/IndustrialVulcanizerRecipeCategory.java"));
        assertTrue(indJei.contains("formatSeconds(cookTime) + \"s\""), "IndustrialVulcanizer JEI time must include 's'");
        String extJei = readUtf8NoBom(PROJECT_ROOT.resolve(
                "src/main/java/com/latexcraft/v3/machine/vulcanizer/client/jei/PolymerExtruderRecipeCategory.java"));
        assertTrue(extJei.contains("formatSeconds(time) + \"s\""), "PolymerExtruder JEI time must include 's'");
        String bioJei = readUtf8NoBom(PROJECT_ROOT.resolve(
                "src/main/java/com/latexcraft/v3/machine/synthesis/client/jei/BioSynthesisRecipeCategory.java"));
        assertTrue(bioJei.contains("jei.latexcraft.bio_synthesis.fluid_tooltip"), "BioSynthesis JEI fluid tooltip must be localized");
        String infJei = readUtf8NoBom(PROJECT_ROOT.resolve(
                "src/main/java/com/latexcraft/v3/machine/synthesis/client/jei/LatexInfusionRecipeCategory.java"));
        assertTrue(infJei.contains("jei.latexcraft.latex_infusion.fluid_tooltip"), "LatexInfusion JEI fluid tooltip must be localized");
        String vacJei = readUtf8NoBom(PROJECT_ROOT.resolve(
                "src/main/java/com/latexcraft/v3/machine/synthesis/client/jei/VacuumCondenserRecipeCategory.java"));
        assertTrue(vacJei.contains("WIDTH = 186") && vacJei.contains("HEIGHT = 76"),
                "VacuumCondenserRecipeCategory must be 186x76 for EN/IT zero-overlap");

        // 3. Wave 3 UI polish fragment exists, UTF-8 no BOM, 100% EN/IT parity, proper Italian 'Lattice'
        Path fragPath = PROJECT_ROOT.resolve("tools/v3_fragments/lc3_ui_polish.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        JsonObject root = JsonParser.parseString(readUtf8NoBom(fragPath)).getAsJsonObject();
        JsonObject en = root.getAsJsonObject("lang_en");
        JsonObject it = root.getAsJsonObject("lang_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "lc3_ui_polish.json EN/IT key parity");
        for (String key : it.keySet()) {
            String itVal = it.get(key).getAsString();
            assertFalse(itVal.toLowerCase().contains("latex"), "Italian must use 'Lattice': " + key + "=" + itVal);
        }

        // 4. When rendered under untracked build/, verify final_w3_items_catalog.png decodes cleanly
        Path catalogPng = PROJECT_ROOT.resolve("build/qa_gui_sheets/final_w3_items_catalog.png");
        if (Files.isRegularFile(catalogPng)) {
            BufferedImage cat = ImageIO.read(catalogPng.toFile());
            assertNotNull(cat, "Catalog sheet must decode cleanly");
            assertTrue(cat.getWidth() >= 1200 && cat.getHeight() >= 1200,
                    "Expected full high-res items catalog sheet, got " + cat.getWidth() + "x" + cat.getHeight());
        }
    }

    private static BufferedImage readPng(Path path, int expectedW, int expectedH) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing PNG asset: " + path);
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Failed to decode PNG: " + path);
        assertEquals(expectedW, img.getWidth(), "Unexpected width for " + path.getFileName());
        assertEquals(expectedH, img.getHeight(), "Unexpected height for " + path.getFileName());
        return img;
    }

    private static void assertRegionHasOpaquePixels(BufferedImage img, int x, int y, int w, int h, String label) {
        int opaque = 0;
        for (int yy = y; yy < y + h; yy++) {
            for (int xx = x; xx < x + w; xx++) {
                int a = (img.getRGB(xx, yy) >>> 24) & 0xFF;
                if (a >= 200) {
                    opaque++;
                }
            }
        }
        assertTrue(opaque > 0, "Expected non-empty opaque pixels in " + label + " (" + x + "," + y + " " + w + "x" + h + ")");
    }

    private static void assertRegionHasNonZeroAlpha(BufferedImage img, int x, int y, int w, int h, String label) {
        int visible = 0;
        for (int yy = y; yy < y + h; yy++) {
            for (int xx = x; xx < x + w; xx++) {
                int a = (img.getRGB(xx, yy) >>> 24) & 0xFF;
                if (a > 0) {
                    visible++;
                }
            }
        }
        assertTrue(visible > 0, "Expected visible pixels in " + label);
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "Unexpected UTF-8 BOM in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }
}
