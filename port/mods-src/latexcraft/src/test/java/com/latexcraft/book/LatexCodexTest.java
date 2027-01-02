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
 * crafting recipes (including v1.0.56 biome material recipes), and server-safe opener bridge.
 */
class LatexCodexTest {

    private static final List<String> V56_BIOME_RECIPES = List.of(
            "v56_vulcanized_basalt_smelting",
            "v56_vulcanized_basalt_to_citadel_slate",
            "v56_metallic_rubber_shale_smelting",
            "v56_metallic_rubber_shale_to_panel",
            "v56_crimson_resin_stone_craft",
            "v56_crimson_resin_stone_to_tiles",
            "v56_chrome_latex_log_to_sheets",
            "v56_chrome_latex_log_smelting",
            "v56_chrome_latex_log_to_planks",
            "v56_crimson_resin_log_to_goo",
            "v56_crimson_resin_log_to_planks",
            "v56_rose_crystal_spire_craft",
            "v56_rose_crystal_light_strip",
            "v56_rubber_boulder_to_vulcanized_rubber",
            "v56_resin_lotus_to_pink_latex"
    );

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
        assertEquals(26, LatexCodexData.chapters().size());
        assertEquals(78, LatexCodexData.spreadCount());

        assertEquals(0, LatexCodexData.clampSpread(-5));
        assertEquals(77, LatexCodexData.clampSpread(999));
        assertEquals(0, LatexCodexData.prevSpread(0));
        assertEquals(1, LatexCodexData.nextSpread(0));
        assertEquals(77, LatexCodexData.nextSpread(77));
        assertEquals(76, LatexCodexData.prevSpread(77));

        Set<String> seenChapters = new HashSet<>();
        Set<String> seenIcons = new HashSet<>();
        int prevStart = -1;
        for (LatexCodexData.Chapter ch : LatexCodexData.chapters()) {
            assertTrue(seenChapters.add(ch.id()), "Duplicate chapter id: " + ch.id());
            assertTrue(seenIcons.add(ch.iconItemId()), "Duplicate chapter bookmark icon: " + ch.iconItemId());
            assertTrue(ch.firstSpreadIndex() > prevStart, "Chapters must start in ascending spread order");
            assertEquals(ch.id(), LatexCodexData.chapterForSpread(ch.firstSpreadIndex()).id());
            prevStart = ch.firstSpreadIndex();
        }
        assertEquals("primordial_sovereigns_and_monuments", LatexCodexData.chapters().get(16).id());
        assertEquals(43, LatexCodexData.chapters().get(16).firstSpreadIndex());
        assertEquals("centennial_arsenal_and_gallery", LatexCodexData.chapters().get(17).id());
        assertEquals(52, LatexCodexData.chapters().get(17).firstSpreadIndex());
        // Codex V4 Omega Chapters XIX–XXVI
        assertEquals("omega_dimension", LatexCodexData.chapters().get(18).id());
        assertEquals(60, LatexCodexData.chapters().get(18).firstSpreadIndex());
        assertEquals("omega_ores_minerals", LatexCodexData.chapters().get(19).id());
        assertEquals(62, LatexCodexData.chapters().get(19).firstSpreadIndex());
        assertEquals("omega_machines", LatexCodexData.chapters().get(20).id());
        assertEquals(65, LatexCodexData.chapters().get(20).firstSpreadIndex());
        assertEquals("omega_fauna", LatexCodexData.chapters().get(21).id());
        assertEquals(67, LatexCodexData.chapters().get(21).firstSpreadIndex());
        assertEquals("omega_weapons_gear", LatexCodexData.chapters().get(22).id());
        assertEquals(70, LatexCodexData.chapters().get(22).firstSpreadIndex());
        assertEquals("omega_bosses_arenas", LatexCodexData.chapters().get(23).id());
        assertEquals(72, LatexCodexData.chapters().get(23).firstSpreadIndex());
        assertEquals("omega_fbx_goo", LatexCodexData.chapters().get(24).id());
        assertEquals(75, LatexCodexData.chapters().get(24).firstSpreadIndex());
        assertEquals("omega_atlas_craft", LatexCodexData.chapters().getLast().id());
        assertEquals(77, LatexCodexData.chapters().getLast().firstSpreadIndex());

        // Dual-volume spine & 3-page paginated TOC math
        assertEquals(2, LatexCodexData.volumeCount());
        assertEquals(18, LatexCodexData.chaptersInVolume(0).size());
        assertEquals(8, LatexCodexData.chaptersInVolume(1).size());
        assertEquals(9, LatexCodexData.leftTabCountForVolume(0));
        assertEquals(4, LatexCodexData.leftTabCountForVolume(1));
        assertEquals(3, LatexCodexData.tocPageCount());
        assertEquals(9, LatexCodexData.chaptersForTocPage(0).size());
        assertEquals(9, LatexCodexData.chaptersForTocPage(1).size());
        assertEquals(8, LatexCodexData.chaptersForTocPage(2).size());
        Set<String> tocCovered = new HashSet<>();
        for (int p = 0; p < LatexCodexData.tocPageCount(); p++) {
            for (LatexCodexData.Chapter ch : LatexCodexData.chaptersForTocPage(p)) {
                assertTrue(tocCovered.add(ch.id()), "Duplicate chapter across TOC pages: " + ch.id());
            }
        }
        assertEquals(seenChapters, tocCovered, "Paginated TOC must cover 100% of chapters");

        for (int i = 0; i < LatexCodexData.spreadCount(); i++) {
            LatexCodexData.Spread sp = LatexCodexData.spreads().get(i);
            assertEquals(i, sp.index(), "Spread index must match list position");
            assertTrue(seenChapters.contains(sp.chapterId()), "Unknown chapterId on spread " + i);
            assertTrue(sp.left().showcaseItems().size() <= 6, "Left showcase strip max 6 items on spread " + i);
            assertTrue(sp.right().showcaseItems().size() <= 6, "Right showcase strip max 6 items on spread " + i);
        }
        assertTrue(LatexCodexData.spreads().getFirst().right().interactiveToc());
    }

    @Test
    void allReferencedItemsResolveToValidLatexCraftOrVanillaIds() {
        Set<String> validLatexItems = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        validLatexItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);
        validLatexItems.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3ItemIds());
        validLatexItems.addAll(com.latexcraft.v3.ModV3CreativeEntries.CURATED_V3_ITEM_IDS);

        Set<String> referenced = LatexCodexData.allReferencedItemIds();
        assertTrue(referenced.size() >= 250, "Expected rich v1+v2+v3+Omega V4 item coverage across Codex, got " + referenced.size());

        // Verify key v1.0.56 + Phase-2 + Track-E v3 showcase & recipe items are explicitly featured in Codex
        for (String featuredId : List.of(
                "latexcraft:glossy_obsidian_turf",
                "latexcraft:crimson_resin_stone",
                "latexcraft:vulcanized_basalt",
                "latexcraft:metallic_rubber_shale",
                "latexcraft:chrome_latex_log",
                "latexcraft:crimson_resin_log",
                "latexcraft:rose_crystal_spire",
                "latexcraft:resin_lotus",
                "latexcraft:latex_prowler_spawn_egg",
                "latexcraft:rubber_weaver_spawn_egg",
                "latexcraft:goo_swooper_spawn_egg",
                "latexcraft:vulcanized_juggernaut_spawn_egg",
                "latexcraft:spire_sentinel_spawn_egg",
                "latexcraft:abyssal_goo_hound_spawn_egg",
                "latexcraft:vulcanized_basalt_bricks",
                "latexcraft:citadel_slate_tiles",
                "latexcraft:ribbed_black_latex_panel",
                "latexcraft:quilted_obsidian_latex",
                "latexcraft:chrome_latex_planks",
                "latexcraft:crimson_resin_planks",
                "latexcraft:rose_neon_tube",
                "latexcraft:cyan_neon_tube",
                "latexcraft:violet_neon_tube",
                "latexcraft:latex_specimen_jar",
                "latexcraft:containment_monitor_terminal",
                "latexcraft:pressurized_latex_pipe",
                "latexcraft:latex_valve_wheel",
                "latexcraft:industrial_steel_railing",
                "latexcraft:hazard_striped_concrete",
                "latexcraft:latex_manta_ray_spawn_egg",
                "latexcraft:goo_jellyfish_spawn_egg",
                "latexcraft:obsidian_eel_serpent_spawn_egg",
                "latexcraft:pearlescent_nautilus_spawn_egg",
                "latexcraft:stalactite_lurker_spawn_egg",
                "latexcraft:crystal_golem_crawler_spawn_egg",
                "latexcraft:cavern_spore_stalker_spawn_egg",
                "latexcraft:basalt_burrower_spawn_egg",
                "latexcraft:latex_tendril_horror_spawn_egg",
                "latexcraft:velvet_lasher_polyp_spawn_egg",
                "latexcraft:abyssal_kraken_spawn_spawn_egg",
                "latexcraft:abyssal_tentacle_sovereign_spawn_egg",
                "latexcraft:cavern_brood_mother_spawn_egg",
                "latexcraft:chrome_architect_warden_spawn_egg",
                "latexcraft:crimson_seraph_hydra_spawn_egg",
                "latexcraft:sovereign_abyssal_crown",
                "latexcraft:broodmother_crystal_heart",
                "latexcraft:architect_prime_core",
                "latexcraft:crimson_seraph_halo",
                "latexcraft:sovereign_abyssal_whip",
                "latexcraft:broodmother_crystal_fang",
                "latexcraft:architect_arc_lance",
                "latexcraft:seraph_crimson_glaive",
                "latexcraft:obsidian_relic_pedestal",
                "latexcraft:sovereign_crown_pedestal",
                "latexcraft:obsidian_sovereign_throne",
                "latexcraft:velvet_lounge_sofa",
                "latexcraft:latex_holo_projector",
                "latexcraft:glowing_latex_coral_fan",
                "latexcraft:velvet_glow_moth_spawn_egg",
                "latexcraft:chrome_hummingbird_spawn_egg",
                "latexcraft:rubber_slime_pup_spawn_egg",
                "latexcraft:amethyst_crystal_beetle_spawn_egg",
                "latexcraft:luminous_koi_swimmer_spawn_egg",
                "latexcraft:cavern_crystal_wisp_spawn_egg",
                "latexcraft:abyssal_tide_amulet",
                "latexcraft:broodmother_chitin_sigil",
                "latexcraft:architect_kinetic_capacitor",
                "latexcraft:seraph_radiant_signet",
                "latexcraft:abyssal_structure_compass",
                "latexcraft:obsidian_resonance_obelisk",
                "latexcraft:resonance_return_shard",
                "latexcraft:velvet_banner_pillar",
                "latexcraft:chrome_eagle_banner",
                "latexcraft:abyssal_tentacle_fountain",
                "latexcraft:crystal_resonance_bell",
                "latexcraft:sovereign_summon_altar",
                "latexcraft:empress_obsidian_diadem",
                "latexcraft:colossus_vulcan_heart",
                "latexcraft:empress_diadem_pedestal",
                "latexcraft:colossus_heart_pedestal",
                "latexcraft:sovereign_abyssal_helmet",
                "latexcraft:sovereign_abyssal_chestplate",
                "latexcraft:sovereign_abyssal_leggings",
                "latexcraft:sovereign_abyssal_boots",
                "latexcraft:elixir_velvet_swiftness",
                "latexcraft:elixir_abyssal_depths",
                "latexcraft:elixir_obsidian_aegis",
                "latexcraft:elixir_seraph_levitation",
                "latexcraft:candied_resin_amber",
                "latexcraft:luminous_lotus_tea",
                "latexcraft:gilded_obsidian_bricks",
                "latexcraft:obsidian_brazier_obelisk",
                "latexcraft:abyssal_trench_behemoth_spawn_egg",
                "latexcraft:prismatic_geode_matriarch_spawn_egg",
                "latexcraft:behemoth_abyssal_fang",
                "latexcraft:matriarch_prismatic_crown",
                "latexcraft:behemoth_fang_pedestal",
                "latexcraft:matriarch_crown_pedestal",
                "latexcraft:empress_obsidian_scepter",
                "latexcraft:colossus_vulcan_hammer",
                "latexcraft:empress_velvet_veil_charm",
                "latexcraft:colossus_magma_core_charm",
                "latexcraft:sovereign_abyssal_pickaxe",
                "latexcraft:sovereign_crystal_bow",
                "latexcraft:chrome_jukebox_console",
                "latexcraft:obsidian_fireplace_hearth",
                "latexcraft:crystal_prism_lamp",
                "latexcraft:velvet_canopy_bed",
                "latexcraft:behemoth_abyssal_trident",
                "latexcraft:matriarch_prismatic_staff",
                "latexcraft:behemoth_hadal_gill_charm",
                "latexcraft:matriarch_prism_focus_charm",
                "latexcraft:music_disc_velvet_twilight",
                "latexcraft:music_disc_abyssal_depths",
                "latexcraft:music_disc_obsidian_citadel",
                "latexcraft:music_disc_boss_sovereigns",
                "latexcraft:latex_resonance_beacon",
                "latexcraft:amethyst_crystal_anvil",
                "latexcraft:obsidian_portal_waystone",
                "latexcraft:velvet_alchemy_cauldron",
                "latexcraft:bioluminescent_hanging_lantern",
                "latexcraft:amethyst_bark_log",
                "latexcraft:glowing_banyan_roots",
                "latexcraft:hydrothermal_vent_chimney",
                "latexcraft:obsidian_eclipse_archon_spawn_egg",
                "latexcraft:velvet_abyss_hydra_queen_spawn_egg",
                "latexcraft:archon_eclipse_scythe",
                "latexcraft:hydra_velvet_glaive",
                "latexcraft:archon_eclipse_charm",
                "latexcraft:hydra_regeneration_charm",
                "latexcraft:archon_eclipse_halo",
                "latexcraft:hydra_velvet_crown",
                "latexcraft:velvet_bridle_whistle",
                "latexcraft:abyssal_manta_lure",
                "latexcraft:music_disc_crystal_caverns",
                "latexcraft:music_disc_eclipse_pantheon",
                "latexcraft:obsidian_pipe_organ",
                "latexcraft:amethyst_crystal_globe",
                "latexcraft:velvet_mossy_obsidian",
                "latexcraft:glowing_spore_blossom_hanging",
                // Codex V4 Omega featured items across all 8 Omega chapters
                "latexcraft:molten_latex_bucket",
                "latexcraft:vulcanized_iron_ore",
                "latexcraft:abyssal_diamond_ore",
                "latexcraft:vulcanite_ingot",
                "latexcraft:elastium_ingot",
                "latexcraft:aether_elastomer_ingot",
                "latexcraft:industrial_vulcanizer",
                "latexcraft:polymer_extruder",
                "latexcraft:molten_latex_foundry",
                "latexcraft:steel_rubber_laminator",
                "latexcraft:polymer_centrifuge",
                "latexcraft:curing_autoclave",
                "latexcraft:bio_resin_synthesizer",
                "latexcraft:latex_steel_infuser",
                "latexcraft:vacuum_latex_condenser",
                "latexcraft:v3_luminous_manta_ray_spawn_egg",
                "latexcraft:v3_biolum_latex_shark_spawn_egg",
                "latexcraft:v3_molten_latex_strider_spawn_egg",
                "latexcraft:v3_fanatic_cenobite_warden_spawn_egg",
                "latexcraft:v3_leviathan_magma_cleaver",
                "latexcraft:v3_ferro_polymer_riot_shield",
                "latexcraft:v3_prismatic_barrier_aegis",
                "latexcraft:v3_elastomer_grappling_hook",
                "latexcraft:v3_omega_boss_locator_compass",
                "latexcraft:v3_obsidian_leviathan_spawn_egg",
                "latexcraft:v3_arch_inquisitor_spawn_egg",
                "latexcraft:v3_abyssal_kraken_empress_spawn_egg",
                "latexcraft:v3_ferro_juggernaut_spawn_egg",
                "latexcraft:v3_prismatic_seraph_spawn_egg",
                "latexcraft:v3_primordial_goomother_spawn_egg",
                "latexcraft:v3_leviathan_summon_altar",
                "latexcraft:v3_inquisitor_summon_altar",
                "latexcraft:v3_kraken_summon_altar",
                "latexcraft:v3_juggernaut_summon_altar",
                "latexcraft:v3_seraph_summon_altar",
                "latexcraft:v3_goomother_summon_altar",
                "latexcraft:tactical_gas_mask",
                "latexcraft:latex_heels"
        )) {
            assertTrue(referenced.contains(featuredId), "Codex missing showcase/recipe item: " + featuredId);
        }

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

    static JsonObject loadMergedLang(Path langDir, String locale) throws IOException {
        String raw = Files.readString(langDir.resolve(locale + ".json"), StandardCharsets.UTF_8);
        assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + locale + ".json");
        JsonObject base = JsonParser.parseString(raw).getAsJsonObject();
        List<Path> overlays = List.of(
                langDir.resolve("_p5_codex_adv_en_it.json"),
                findProjectRoot().resolve("src/test/resources/_fragments/_v67_codex_lang.json")
        );
        for (Path overlay : overlays) {
            if (Files.isRegularFile(overlay)) {
                String overlayRaw = Files.readString(overlay, StandardCharsets.UTF_8);
                assertFalse(overlayRaw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + overlay.getFileName());
                JsonObject overlayRoot = JsonParser.parseString(overlayRaw).getAsJsonObject();
                if (overlayRoot.has(locale)) {
                    for (var entry : overlayRoot.getAsJsonObject(locale).entrySet()) {
                        base.add(entry.getKey(), entry.getValue());
                    }
                }
            }
        }
        // Also overlay the Codex V4 V3 fragment so tests pass both before and after merge_v3_fragments.py
        Path v4Frag = findProjectRoot().resolve("tools/v3_fragments/lc3_codex_v4.json");
        if (Files.isRegularFile(v4Frag)) {
            String fragRaw = Files.readString(v4Frag, StandardCharsets.UTF_8);
            assertFalse(fragRaw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in lc3_codex_v4.json");
            JsonObject fragRoot = JsonParser.parseString(fragRaw).getAsJsonObject();
            String langField = "en_us".equals(locale) ? "lang_en" : "lang_it";
            if (fragRoot.has(langField)) {
                for (var entry : fragRoot.getAsJsonObject(langField).entrySet()) {
                    base.add(entry.getKey(), entry.getValue());
                }
            }
        }
        return base;
    }

    @Test
    void allCodexTranslationKeysExistInBothEnUsAndItIt() throws IOException {
        Path langDir = findProjectRoot().resolve("src/main/resources/assets/latexcraft/lang");
        JsonObject enUs = loadMergedLang(langDir, "en_us");
        JsonObject itIt = loadMergedLang(langDir, "it_it");

        assertEquals(enUs.keySet(), itIt.keySet(), "en_us.json and it_it.json must have 100% parity");

        Set<String> required = new HashSet<>(LatexCodexData.allTranslationKeys());
        required.addAll(List.of(
                "item.latexcraft.latex_codex",
                "tooltip.latexcraft.latex_codex.desc",
                "tooltip.latexcraft.latex_codex.hint",
                "tooltip.latexcraft.latex_codex.v4.desc",
                "tooltip.latexcraft.latex_codex.v4.hint",
                "gui.latexcraft.codex.title",
                "gui.latexcraft.codex.toc_hint",
                "gui.latexcraft.codex.toc_tab_core",
                "gui.latexcraft.codex.toc_tab_atlas",
                "gui.latexcraft.codex.toc_tab_omega",
                "gui.latexcraft.codex.toc_tab_core.tip",
                "gui.latexcraft.codex.toc_tab_atlas.tip",
                "gui.latexcraft.codex.toc_tab_omega.tip",
                "gui.latexcraft.codex.vol_classic_short",
                "gui.latexcraft.codex.vol_omega_short",
                "gui.latexcraft.codex.vol_switch_to_omega",
                "gui.latexcraft.codex.vol_switch_to_classic",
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

        // Verify Codex V4 tooltip advertises the exact 26-chapter / 156-page Omega length in both EN & IT
        String pageCountStr = String.valueOf(LatexCodexData.spreadCount() * 2);
        String chapterCountStr = String.valueOf(LatexCodexData.chapters().size());
        assertTrue(enUs.get("tooltip.latexcraft.latex_codex.v4.hint").getAsString().contains(pageCountStr),
                "EN codex V4 tooltip hint must advertise " + pageCountStr + " pages");
        assertTrue(itIt.get("tooltip.latexcraft.latex_codex.v4.hint").getAsString().contains(pageCountStr),
                "IT codex V4 tooltip hint must advertise " + pageCountStr + " pages");
        assertTrue(enUs.get("tooltip.latexcraft.latex_codex.v4.hint").getAsString().contains(chapterCountStr),
                "EN codex V4 tooltip hint must advertise " + chapterCountStr + " chapters");
        assertTrue(itIt.get("tooltip.latexcraft.latex_codex.v4.hint").getAsString().contains(chapterCountStr),
                "IT codex V4 tooltip hint must advertise " + chapterCountStr + " chapters");
    }

    @Test
    void allCodexPagesTipsTitlesAndRecipeLabelsFitScreenPixelBudgetsInEnAndIt() throws IOException {
        Path langDir = findProjectRoot().resolve("src/main/resources/assets/latexcraft/lang");
        JsonObject enUs = loadMergedLang(langDir, "en_us");
        JsonObject itIt = loadMergedLang(langDir, "it_it");

        for (java.util.Map.Entry<String, JsonObject> lang : List.of(
                java.util.Map.entry("en_us", enUs),
                java.util.Map.entry("it_it", itIt)
        )) {
            String code = lang.getKey();
            JsonObject dict = lang.getValue();
            for (LatexCodexData.Spread sp : LatexCodexData.spreads()) {
                for (boolean isRight : new boolean[]{false, true}) {
                    LatexCodexData.PageSpec page = isRight ? sp.right() : sp.left();
                    String title = dict.get(page.titleKey()).getAsString();
                    int titleMax = (isRight && sp.index() >= 60)
                            ? com.latexcraft.book.client.LatexCodexScreen.RIGHT_PAGE_TITLE_MAX_W
                            : 145;
                    assertTrue(estimateMcPixelWidth(title) <= titleMax,
                            code + " title exceeds " + titleMax + "px (" + page.titleKey() + "): " + title);

                    String body = dict.get(page.bodyKey()).getAsString();
                    int maxLines = page.recipe() != null ? 8 : 12;
                    int wrappedLines = countWrappedLines(body, 144);
                    assertTrue(wrappedLines <= maxLines,
                            code + " body exceeds " + maxLines + " lines (" + wrappedLines + ") for " + page.bodyKey());

                    if (page.tipKey() != null && !page.tipKey().isBlank()) {
                        String tip = dict.get(page.tipKey()).getAsString();
                        int tipLines = countWrappedLines(tip, 134);
                        assertTrue(tipLines <= 3,
                                code + " tip exceeds 3 lines (" + tipLines + ") for " + page.tipKey());
                    }
                    if (page.recipe() != null) {
                        String label = dict.get(page.recipe().labelKey()).getAsString();
                        assertTrue(estimateMcPixelWidth(label) <= 140,
                                code + " recipe label exceeds 140px (" + page.recipe().labelKey() + "): " + label);
                    }
                }
            }
        }
    }

    private static int estimateMcPixelWidth(String text) {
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

    private static int countWrappedLines(String text, int maxWidth) {
        int lines = 0;
        for (String para : text.split("\n", -1)) {
            if (para.isEmpty()) {
                lines++;
                continue;
            }
            String cur = "";
            for (String word : para.split(" ")) {
                String cand = cur.isEmpty() ? word : (cur + " " + word);
                if (estimateMcPixelWidth(cand) <= maxWidth) {
                    cur = cand;
                } else {
                    if (!cur.isEmpty()) {
                        lines++;
                    }
                    cur = word;
                }
            }
            if (!cur.isEmpty()) {
                lines++;
            }
        }
        return lines;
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

        // Verify all 15 new v1.0.56 biome material survival recipes parse cleanly with no BOM
        Path recipeDir = root.resolve("src/main/resources/data/latexcraft/recipe");
        for (String recipeId : V56_BIOME_RECIPES) {
            Path p = recipeDir.resolve(recipeId + ".json");
            assertTrue(Files.isRegularFile(p), "Missing v1.0.56 recipe: " + p);
            String raw = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + p);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertTrue(obj.has("type"), "Recipe missing 'type': " + recipeId);
            assertTrue(obj.has("result") && obj.get("result").isJsonObject(), "Recipe missing 'result': " + recipeId);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive seeds must not appear in recipe: " + recipeId);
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
        assertEquals(442, unified.size(), "Main LatexCraft tab must unify all 50 v1 + 392 v2..v9 items");
        assertEquals(442, new java.util.HashSet<>(unified).size(), "Unified tab must have zero duplicates");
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
