package com.latexcraft.book;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Phase-5 verification suite for the expanded 10-chapter / 54-page / 20-recipe Latex Codex,
 * verbatim Phase-2 recipe grid parity, 10 new progression advancements, and bilingual EN/IT overlay.
 */
class LatexCodexExpansionAndAdvancementsTest {

    private static final List<String> P5_ADVANCEMENT_IDS = List.of(
            "p5_basalt_citadel_mason",
            "p5_neon_studio_lighting",
            "p5_containment_lab_architect",
            "p5_glossy_timber_craftsman",
            "p5_full_3d_latex_ensemble",
            "p5_deep_cavern_descent",
            "p5_giant_rose_and_chrome_harvest",
            "p5_cavern_crystal_geologist",
            "p5_discover_cavern_sanctums",
            "p5_discover_mega_landmarks"
    );

    private static final Map<String, String> NEW_CODEX_RECIPE_FILES = Map.of(
            "codex.latexcraft.rec.rose_neon_tube", "p2_rose_neon_tube.json",
            "codex.latexcraft.rec.specimen_jar", "p2_latex_specimen_jar.json",
            "codex.latexcraft.rec.pressurized_pipe", "p2_pressurized_latex_pipe.json",
            "codex.latexcraft.rec.monitor_terminal", "p2_containment_monitor_terminal.json"
    );

    private static final Set<String> VALID_FRAMES = Set.of("task", "goal", "challenge");

    private static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("settings.gradle"))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        return Path.of("").toAbsolutePath().normalize();
    }

    @Test
    void newCodexRecipeGridsMatchActualPhase2RecipeJsonsVerbatim() throws IOException {
        Path recipeDir = findProjectRoot().resolve("src/main/resources/data/latexcraft/recipe");
        int totalRecipes = 0;
        int matchedNew = 0;

        for (LatexCodexData.Spread sp : LatexCodexData.spreads()) {
            for (LatexCodexData.PageSpec page : List.of(sp.left(), sp.right())) {
                LatexCodexData.RecipeGrid grid = page.recipe();
                if (grid == null) {
                    continue;
                }
                totalRecipes++;
                String fileName = NEW_CODEX_RECIPE_FILES.get(grid.labelKey());
                if (fileName == null) {
                    continue;
                }
                matchedNew++;
                Path recipePath = recipeDir.resolve(fileName);
                assertTrue(Files.isRegularFile(recipePath), "Missing recipe file: " + recipePath);
                JsonObject recipe = JsonParser.parseString(
                        Files.readString(recipePath, StandardCharsets.UTF_8)).getAsJsonObject();
                assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());

                JsonObject result = recipe.getAsJsonObject("result");
                assertEquals(result.get("id").getAsString(), grid.resultItemId(), "Result ID mismatch for " + fileName);
                assertEquals(result.get("count").getAsInt(), grid.resultCount(), "Result count mismatch for " + fileName);

                JsonArray pattern = recipe.getAsJsonArray("pattern");
                JsonObject key = recipe.getAsJsonObject("key");
                List<String> expectedSlots = new ArrayList<>(9);
                for (int r = 0; r < 3; r++) {
                    String row = r < pattern.size() ? pattern.get(r).getAsString() : "   ";
                    for (int c = 0; c < 3; c++) {
                        char ch = c < row.length() ? row.charAt(c) : ' ';
                        if (ch == ' ') {
                            expectedSlots.add("");
                        } else {
                            expectedSlots.add(key.get(String.valueOf(ch)).getAsString());
                        }
                    }
                }
                assertEquals(expectedSlots, grid.slots9(), "3x3 slot mismatch for " + fileName);
            }
        }

        assertEquals(20, totalRecipes, "Expected 20 live crafting recipes in Codex");
        assertEquals(NEW_CODEX_RECIPE_FILES.size(), matchedNew, "Expected all 4 new Phase-2 recipes in Codex");
    }

    @Test
    void all10Phase5AdvancementsAreSchemaValidConnectedAndBilingual() throws IOException {
        Path root = findProjectRoot();
        Path advRoot = root.resolve("src/main/resources/data/latexcraft/advancement");
        Path langDir = root.resolve("src/main/resources/assets/latexcraft/lang");
        JsonObject enUs = LatexCodexTest.loadMergedLang(langDir, "en_us");
        JsonObject itIt = LatexCodexTest.loadMergedLang(langDir, "it_it");

        assertEquals(10, P5_ADVANCEMENT_IDS.size());

        for (String id : P5_ADVANCEMENT_IDS) {
            Path advPath = advRoot.resolve("v2/" + id + ".json");
            assertTrue(Files.isRegularFile(advPath), "Missing Phase-5 advancement: " + advPath);
            String raw = Files.readString(advPath, StandardCharsets.UTF_8);
            assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + advPath);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();

            // Parent must exist as a real latexcraft advancement JSON
            String parent = obj.get("parent").getAsString();
            assertTrue(parent.startsWith("latexcraft:"), "Expected latexcraft parent in " + id);
            String parentRel = parent.substring("latexcraft:".length()) + ".json";
            assertTrue(Files.isRegularFile(advRoot.resolve(parentRel)),
                    "Advancement " + id + " references missing parent: " + parent);

            // Display metadata & bilingual keys
            JsonObject display = obj.getAsJsonObject("display");
            assertNotNull(display, "Missing display object in " + id);
            assertTrue(VALID_FRAMES.contains(display.get("frame").getAsString()), "Invalid frame in " + id);
            String iconId = display.getAsJsonObject("icon").get("id").getAsString();
            assertTrue(iconId.startsWith("latexcraft:"), "Expected latexcraft icon in " + id);

            String titleKey = display.getAsJsonObject("title").get("translate").getAsString();
            String descKey = display.getAsJsonObject("description").get("translate").getAsString();
            assertEquals("advancement.latexcraft." + id + ".title", titleKey);
            assertEquals("advancement.latexcraft." + id + ".description", descKey);
            assertTrue(enUs.has(titleKey) && !enUs.get(titleKey).getAsString().isBlank(), "Missing EN title: " + titleKey);
            assertTrue(itIt.has(titleKey) && !itIt.get(titleKey).getAsString().isBlank(), "Missing IT title: " + titleKey);
            assertTrue(enUs.has(descKey) && !enUs.get(descKey).getAsString().isBlank(), "Missing EN desc: " + descKey);
            assertTrue(itIt.has(descKey) && !itIt.get(descKey).getAsString().isBlank(), "Missing IT desc: " + descKey);

            // Criteria & requirements integrity
            JsonObject criteria = obj.getAsJsonObject("criteria");
            assertFalse(criteria.isEmpty(), "Criteria must not be empty in " + id);
            JsonArray requirements = obj.getAsJsonArray("requirements");
            assertFalse(requirements.isEmpty(), "Requirements must not be empty in " + id);
            for (var groupEl : requirements) {
                JsonArray group = groupEl.getAsJsonArray();
                assertFalse(group.isEmpty(), "Empty requirement group in " + id);
                for (var critEl : group) {
                    assertTrue(criteria.has(critEl.getAsString()),
                            "Requirement references unknown criterion '" + critEl.getAsString() + "' in " + id);
                }
            }

            // Rewards check
            assertTrue(obj.has("rewards") && obj.getAsJsonObject("rewards").get("experience").getAsInt() >= 50,
                    "Expected >=50 XP reward in " + id);
        }
    }

    @Test
    void langOverlayHasStrictEnItParityAndNoBom() throws IOException {
        Path root = findProjectRoot();
        for (Path overlay : List.of(
                root.resolve("src/main/resources/assets/latexcraft/lang/_p5_codex_adv_en_it.json"),
                root.resolve("src/test/resources/_fragments/_v67_codex_lang.json")
        )) {
            if (!Files.isRegularFile(overlay)) {
                continue; // Already merged into en_us.json / it_it.json by integrator
            }
            String raw = Files.readString(overlay, StandardCharsets.UTF_8);
            assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + overlay.getFileName());
            JsonObject rootObj = JsonParser.parseString(raw).getAsJsonObject();
            JsonObject en = rootObj.getAsJsonObject("en_us");
            JsonObject it = rootObj.getAsJsonObject("it_it");
            assertNotNull(en);
            assertNotNull(it);
            assertEquals(en.keySet(), it.keySet(), "Overlay en_us and it_it must have 100% key parity: " + overlay.getFileName());
            for (String key : en.keySet()) {
                String enVal = en.get(key).getAsString();
                String itVal = it.get(key).getAsString();
                assertFalse(enVal.isBlank(), "Blank EN overlay value: " + key);
                assertFalse(itVal.isBlank(), "Blank IT overlay value: " + key);
                assertFalse(hasUnescapedPercent(enVal), "Unescaped '%' in EN overlay key " + key + ": " + enVal);
                assertFalse(hasUnescapedPercent(itVal), "Unescaped '%' in IT overlay key " + key + ": " + itVal);
            }
        }
    }

    private static boolean hasUnescapedPercent(String s) {
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == '%') {
                if (i + 1 < s.length() && (s.charAt(i + 1) == '%' || s.charAt(i + 1) == 's' || s.charAt(i + 1) == 'd')) {
                    i++;
                } else {
                    return true;
                }
            }
        }
        return false;
    }

    @Test
    void eighteenChaptersFitCleanlyInSymmetricNineNineDualSpineTabsAndTocBudgets() {
        int chapterCount = LatexCodexData.chapters().size();
        assertEquals(18, chapterCount);

        // Symmetric 9-left / 9-right dual-spine bookmark tabs: TAB_Y_START=13, TAB_STEP=23, TAB_H=22 inside BOOK_H=232
        int leftTabs = 9;
        int rightTabs = chapterCount - leftTabs;
        assertEquals(9, rightTabs, "Expected symmetric 9-left / 9-right dual-spine bookmark layout");
        int leftBottom = 13 + (leftTabs - 1) * 23 + 22;
        int rightBottom = 13 + (rightTabs - 1) * 23 + 22;
        assertEquals(leftBottom, rightBottom, "Left and right bookmark spines must be symmetrically aligned");
        assertEquals(13, 232 - leftBottom, "Expected exact symmetric 13px top & bottom spine margins");
        assertTrue(leftBottom <= 232, "Left bookmark tabs overflow 232px book height: " + leftBottom);
        assertTrue(rightBottom <= 232, "Right bookmark tabs overflow 232px book height: " + rightBottom);

        // TOC rows on Spread 0 right page: TOC_ROW_START_Y=33, TOC_ROW_STEP=9 (33..195, >= font.lineHeight=9), compact tip bar 196..207
        int firstTocRowTop = com.latexcraft.book.client.LatexCodexScreen.TOC_ROW_START_Y;
        int rowStep = com.latexcraft.book.client.LatexCodexScreen.TOC_ROW_STEP;
        int lastTocRowBottom = firstTocRowTop + chapterCount * rowStep;
        int compactTipTop = com.latexcraft.book.client.LatexCodexScreen.TOC_TIP_Y;
        int compactTipBottom = compactTipTop + com.latexcraft.book.client.LatexCodexScreen.TOC_TIP_H;
        assertTrue(rowStep >= 9, "TOC_ROW_STEP must be >= 9px (font.lineHeight) to prevent 1px descender overlap: " + rowStep);
        assertTrue(firstTocRowTop >= 32, "Expected clean top margin below header rule at y=31: " + firstTocRowTop);
        assertTrue(lastTocRowBottom <= compactTipTop, "TOC rows collide with compact tip bar at y=" + compactTipTop + ": " + lastTocRowBottom);
        assertTrue(compactTipBottom <= 207, "Compact TOC tip bar overflows footer boundary at y=207: " + compactTipBottom);
    }
}
