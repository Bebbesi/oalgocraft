package com.latexcraft.book;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java verification suite for The Latex Codex ({@code latexcraft:latex_codex}):
 * navigation math, referenced item IDs, bilingual IT/EN translation coverage, assets,
 * crafting recipes, and server-safe opener callback bridge.
 */
class LatexCodexTest {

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
    void navigationMathAndChaptersAreConsistent() {
        assertEquals(8, LatexCodexData.chapters().size());
        assertEquals(16, LatexCodexData.spreadCount());

        assertEquals(0, LatexCodexData.clampSpread(-5));
        assertEquals(15, LatexCodexData.clampSpread(999));
        assertEquals(0, LatexCodexData.prevSpread(0));
        assertEquals(1, LatexCodexData.nextSpread(0));
        assertEquals(15, LatexCodexData.nextSpread(15));
        assertEquals(14, LatexCodexData.prevSpread(15));

        Set<String> seenChapters = new HashSet<>();
        int prevStart = -1;
        for (LatexCodexData.Chapter ch : LatexCodexData.chapters()) {
            assertTrue(seenChapters.add(ch.id()), "Duplicate chapter id: " + ch.id());
            assertTrue(ch.firstSpreadIndex() > prevStart, "Chapters must start in ascending spread order");
            assertEquals(ch.id(), LatexCodexData.chapterForSpread(ch.firstSpreadIndex()).id());
            prevStart = ch.firstSpreadIndex();
        }
        assertTrue(LatexCodexData.spreads().getFirst().right().interactiveToc());
    }

    @Test
    void allReferencedItemsResolveToValidLatexCraftOrVanillaIds() {
        Set<String> validLatexItems = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        validLatexItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        Set<String> referenced = LatexCodexData.allReferencedItemIds();
        assertTrue(referenced.size() >= 40, "Expected rich item coverage across Codex");

        for (String fullId : referenced) {
            int colon = fullId.indexOf(':');
            assertTrue(colon > 0, "Expected namespaced item ID: " + fullId);
            String ns = fullId.substring(0, colon);
            String path = fullId.substring(colon + 1);
            if ("latexcraft".equals(ns)) {
                assertTrue(validLatexItems.contains(path), "Unknown latexcraft item in Codex: " + fullId);
            } else {
                assertEquals("minecraft", ns, "Unexpected external namespace in Codex: " + fullId);
                assertFalse(path.isBlank());
            }
        }
    }

    @Test
    void allCodexTranslationKeysExistInBothEnUsAndItIt() throws IOException {
        Path langDir = findProjectRoot().resolve("src/main/resources/assets/latexcraft/lang");
        JsonObject enUs = JsonParser.parseString(Files.readString(langDir.resolve("en_us.json"), StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject itIt = JsonParser.parseString(Files.readString(langDir.resolve("it_it.json"), StandardCharsets.UTF_8)).getAsJsonObject();

        assertEquals(enUs.keySet(), itIt.keySet(), "en_us.json and it_it.json must have 100% parity");

        Set<String> required = new HashSet<>(LatexCodexData.allTranslationKeys());
        required.addAll(List.of(
                "item.latexcraft.latex_codex",
                "tooltip.latexcraft.latex_codex.desc",
                "tooltip.latexcraft.latex_codex.hint",
                "gui.latexcraft.codex.title",
                "gui.latexcraft.codex.toc_hint",
                "gui.latexcraft.codex.prev",
                "gui.latexcraft.codex.next",
                "gui.latexcraft.codex.home",
                "gui.latexcraft.codex.close",
                "gui.latexcraft.codex.page_range",
                "gui.latexcraft.codex.chapter_badge"
        ));

        for (String key : required) {
            assertTrue(enUs.has(key) && !enUs.get(key).getAsString().isBlank(), "Missing en_us key: " + key);
            assertTrue(itIt.has(key) && !itIt.get(key).getAsString().isBlank(), "Missing it_it key: " + key);
        }
    }

    @Test
    void codexAssetsAndRecipesExistWithExpectedDimensionsAndNoBom() throws IOException {
        Path root = findProjectRoot();
        Path itemJson = root.resolve("src/main/resources/assets/latexcraft/items/latex_codex.json");
        Path modelJson = root.resolve("src/main/resources/assets/latexcraft/models/item/latex_codex.json");
        Path itemPng = root.resolve("src/main/resources/assets/latexcraft/textures/item/latex_codex.png");
        Path guiPng = root.resolve("src/main/resources/assets/latexcraft/textures/gui/latex_codex.png");
        Path recPrimary = root.resolve("src/main/resources/data/latexcraft/recipe/v2_latex_codex.json");
        Path recStarter = root.resolve("src/main/resources/data/latexcraft/recipe/v2_latex_codex_starter.json");

        for (Path p : List.of(itemJson, modelJson, recPrimary, recStarter)) {
            assertTrue(Files.isRegularFile(p), "Missing file: " + p);
            String raw = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + p);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertFalse(obj.isEmpty());
        }

        byte[] itemBytes = Files.readAllBytes(itemPng);
        assertEquals(64, readPngInt(itemBytes, 16), "Item icon width must be 64");
        assertEquals(64, readPngInt(itemBytes, 20), "Item icon height must be 64");

        byte[] guiBytes = Files.readAllBytes(guiPng);
        assertEquals(512, readPngInt(guiBytes, 16), "GUI atlas width must be 512");
        assertEquals(512, readPngInt(guiBytes, 20), "GUI atlas height must be 512");
    }

    @Test
    void openerBridgeSafelyNoOpsAndRegistersHandler() {
        LatexCodexOpener.reset();
        LatexCodexOpener.open(); // must not throw on server

        AtomicInteger calls = new AtomicInteger(0);
        LatexCodexOpener.registerClientHandler(calls::incrementAndGet);
        LatexCodexOpener.open();
        LatexCodexOpener.open();
        assertEquals(2, calls.get());

        LatexCodexOpener.reset();
        LatexCodexOpener.open();
        assertEquals(2, calls.get());
    }

    @Test
    void unifiedMainCreativeTabIncludesAllV1AndV2Items() {
        List<String> unified = com.latexcraft.ModCreativeTab.resolveUnifiedItemPaths(
                com.latexcraft.ModCreativeTab.CURATED_ITEM_ORDER,
                ModIdsV2.ALL_V2_ITEM_IDS
        );
        assertEquals(128, unified.size(), "Main LatexCraft tab must unify all 50 v1 + 78 v2/v1.0.56 items");
        assertEquals(128, new java.util.HashSet<>(unified).size(), "Unified tab must have zero duplicates");
        for (String expected : List.of(
                ModIdsV2.LATEX_CODEX,
                ModIdsV2.LATEX_VACBED,
                ModIdsV2.LATEX_TANK_SMALL,
                ModIdsV2.ST_ANDREWS_CROSS,
                ModIdsV2.LATEX_SHOWER,
                ModIdsV2.PADDED_CELL_WALL,
                ModIdsV2.GLOSSY_OBSIDIAN_TURF,
                ModIdsV2.CHROME_LATEX_LOG,
                ModIdsV2.ROSE_CRYSTAL_SPIRE,
                ModIdsV2.LATEX_PROWLER_SPAWN_EGG,
                ModIdsV2.VULCANIZED_JUGGERNAUT_SPAWN_EGG,
                ModIdsV2.ABYSSAL_GOO_HOUND_SPAWN_EGG
        )) {
            assertTrue(unified.contains(expected), "Unified main tab missing v2/v1.0.56 item: " + expected);
        }
    }

    private static int readPngInt(byte[] bytes, int offset) {
        return ((bytes[offset] & 0xFF) << 24)
                | ((bytes[offset + 1] & 0xFF) << 16)
                | ((bytes[offset + 2] & 0xFF) << 8)
                | (bytes[offset + 3] & 0xFF);
    }
}
