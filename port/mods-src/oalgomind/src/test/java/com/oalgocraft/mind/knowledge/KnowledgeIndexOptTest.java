package com.oalgocraft.mind.knowledge;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.IngredientChoice;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeIndexSnapshot;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeOutput;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeSummary;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeTreeNode;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.BlockEntry;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.EntityEntry;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.FluidEntry;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.ItemEntry;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.MenuEntry;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.ModEntry;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.SearchHit;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.SearchResult;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.Snapshot;
import com.oalgocraft.mind.knowledge.RegistryKnowledgeIndex.TagEntry;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Comprehensive Wave 16 Track 1 unit & parity tests for:
 * <ul>
 *   <li>{@link RecipeKnowledgeIndex}: pre-sized flat {@code byOutput}, lazy two-level inverted
 *       {@code byIngredient} + {@code tagToItems}, pooled scratch-stack {@code buildRecipeTree},
 *       zero-boxing {@code collectRawMaterials}, and flyweight {@code toJson}</li>
 *   <li>{@link RegistryKnowledgeIndex}: lazy CSR trigram + inverted tag search index, O(1)
 *       {@code itemsForTag}/{@code blocksForTag}, and bounded top-K ranking parity</li>
 *   <li>{@link PackKnowledgeReader}: pre-lowercased + lazy trigram quest/guide search, single-pass
 *       Markdown/Patchouli cleaners, precomputed KubeJS actions, and fast-path JSON5/SNBT parser</li>
 * </ul>
 */
class KnowledgeIndexOptTest {

    // -------------------------------------------------------------------------
    // 1. RecipeKnowledgeIndex: Inverted Indices, Tag Groups, Edge Cases & Concurrency
    // -------------------------------------------------------------------------

    @Test
    void recipeIndexHandlesUniformDivergentHybridTagsAndCrossTypeDedup() {
        List<String> planks = List.of("minecraft:oak_planks", "minecraft:spruce_planks", "minecraft:birch_planks");
        List<String> metals = List.of("minecraft:iron_ingot", "minecraft:copper_ingot");

        // Uniform tag #minecraft:planks shared across 20 recipes
        List<RecipeSummary> corpus = new ArrayList<>();
        for (int i = 0; i < 20; i++) {
            corpus.add(new RecipeSummary(
                    "test:plank_item_" + i,
                    "minecraft:crafting",
                    "integrated_server",
                    "minecraft:crafting_table",
                    2, 2, 0, 0f,
                    List.of(new RecipeOutput("test:plank_out_" + i, 1)),
                    List.of(
                            IngredientChoice.ofTag("#minecraft:planks", planks, 2),
                            IngredientChoice.ofItem("minecraft:stick", 1)
                    ),
                    List.of("#minecraft:planks")
            ));
        }

        // Hybrid item: minecraft:oak_planks used BOTH via #minecraft:planks AND directly!
        RecipeSummary directOak = RecipeSummary.ofSimple(
                "test:oak_slab", "minecraft:crafting", "minecraft:oak_slab", 6,
                List.of("minecraft:oak_planks", "minecraft:oak_planks", "minecraft:oak_planks"));
        corpus.add(directOak);

        // Multi-tag item: minecraft:iron_ingot belongs to #c:ingots AND #c:metals AND direct usage
        RecipeSummary usesIngotTag = new RecipeSummary(
                "test:from_ingot_tag", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:ingot_part", 1)),
                List.of(IngredientChoice.ofTag("#c:ingots", metals, 1)),
                List.of("#c:ingots"));
        RecipeSummary usesMetalTag = new RecipeSummary(
                "test:from_metal_tag", "minecraft:smelting", "integrated_server", "", 0, 0, 200, 0.5f,
                List.of(new RecipeOutput("test:metal_part", 1)),
                List.of(IngredientChoice.ofTag("#c:metals", metals, 1)),
                List.of("#c:metals"));
        RecipeSummary usesIronDirect = RecipeSummary.ofSimple(
                "test:iron_door", "minecraft:crafting", "minecraft:iron_door", 3,
                List.of("minecraft:iron_ingot"));
        corpus.add(usesIngotTag);
        corpus.add(usesMetalTag);
        corpus.add(usesIronDirect);

        // Divergent tag: #custom:plates has [a, b] in recipe 1 and [a, b, c] in recipe 2
        RecipeSummary div1 = new RecipeSummary(
                "test:div_1", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:div_out_1", 1)),
                List.of(IngredientChoice.ofTag("#custom:plates", List.of("mod:plate_a", "mod:plate_b"), 1)),
                List.of("#custom:plates"));
        RecipeSummary div2 = new RecipeSummary(
                "test:div_2", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:div_out_2", 1)),
                List.of(IngredientChoice.ofTag("#custom:plates", List.of("mod:plate_a", "mod:plate_b", "mod:plate_c"), 1)),
                List.of("#custom:plates"));
        // Tag-only via ingredientTags (no choice itemIds) on #custom:plates
        RecipeSummary divTagOnly = new RecipeSummary(
                "test:div_3", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:div_out_3", 1)),
                List.of(IngredientChoice.ofItem("minecraft:coal", 1)),
                List.of("#custom:plates"));
        corpus.add(div1);
        corpus.add(div2);
        corpus.add(divTagOnly);

        // Cross-type identical recipe ID: both must be kept!
        RecipeSummary sameIdCraft = RecipeSummary.ofSimple(
                "shared:dual", "minecraft:crafting", "test:dual_craft", 1, List.of("minecraft:stone"));
        RecipeSummary sameIdCrush = RecipeSummary.ofSimple(
                "shared:dual", "create:crushing", "test:dual_crush", 2, List.of("minecraft:stone"));
        corpus.add(sameIdCraft);
        corpus.add(sameIdCrush);

        // Duplicate (same type + id) where richer version must win!
        RecipeSummary poorDup = RecipeSummary.ofSimple(
                "test:oak_slab", "minecraft:crafting", "minecraft:oak_slab", 6, List.of("minecraft:oak_planks"));
        // directOak has 3 ingredients (richness 25) vs poorDup has 1 ingredient (richness 15) -> directOak wins
        corpus.add(poorDup);

        // Anonymous recipe (empty id)
        RecipeSummary anon = new RecipeSummary(
                "", "create:mixing", "jei", "create:basin", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:brass_mix", 2)),
                List.of(IngredientChoice.ofItem("minecraft:copper_ingot", 1)),
                List.of());
        corpus.add(anon);

        RecipeIndexSnapshot snap = RecipeKnowledgeIndex.buildIndexes(corpus, Map.of(), "test");

        // Total deduplicated count (poorDup collapsed into directOak)
        Assertions.assertEquals(corpus.size() - 1, snap.totalRecipes());
        Assertions.assertEquals(1, snap.recipesForOutput("test:dual_craft").size());
        Assertions.assertEquals(1, snap.recipesForOutput("test:dual_crush").size());
        Assertions.assertEquals(3, snap.recipesForOutput("oak_slab").get(0).ingredients().size(),
                "Richer duplicate recipe must win");

        // Uniform tag-only member lookup (spruce_planks has no direct recipes -> 20 plank recipes)
        Assertions.assertEquals(20, snap.recipesForIngredient("spruce_planks").size());
        Assertions.assertEquals(20, snap.recipesForIngredient("#minecraft:planks").size());

        // Hybrid member lookup (oak_planks has 20 tag recipes + 1 direct oak_slab = 21)
        List<RecipeSummary> oakUses = snap.recipesForIngredient("minecraft:oak_planks");
        Assertions.assertEquals(21, oakUses.size());
        Assertions.assertTrue(oakUses.stream().anyMatch(r -> r.id().equals("test:oak_slab")));

        // Multi-tag + direct lookup (iron_ingot in #c:ingots, #c:metals, and direct iron_door = 3)
        List<RecipeSummary> ironUses = snap.recipesForIngredient("iron_ingot");
        Assertions.assertEquals(3, ironUses.size());
        // Sorted order: minecraft:crafting recipes before minecraft:smelting
        Assertions.assertEquals("minecraft:crafting", ironUses.get(0).type());
        Assertions.assertEquals("minecraft:crafting", ironUses.get(1).type());
        Assertions.assertEquals("minecraft:smelting", ironUses.get(2).type());

        // Divergent tag exact isolation: plate_c MUST ONLY match div2, NOT div1 or divTagOnly!
        Assertions.assertEquals(2, snap.recipesForIngredient("mod:plate_a").size());
        Assertions.assertEquals(2, snap.recipesForIngredient("mod:plate_b").size());
        Assertions.assertEquals(1, snap.recipesForIngredient("mod:plate_c").size());
        Assertions.assertEquals("test:div_2", snap.recipesForIngredient("mod:plate_c").get(0).id());
        Assertions.assertEquals(3, snap.recipesForIngredient("#custom:plates").size());

        // Inverted tagId -> items lookup
        Map<String, List<String>> tagToItems = snap.tagToItems();
        Assertions.assertEquals(planks, snap.itemsForTag("minecraft:planks"));
        Assertions.assertEquals(planks, snap.itemsForTag("#minecraft:planks"));
        Assertions.assertEquals(Set.of("mod:plate_a", "mod:plate_b", "mod:plate_c"),
                new HashSet<>(tagToItems.get("#custom:plates")));

        // Map contract parity: size == keySet.size() == entrySet.size()
        Assertions.assertEquals(snap.byIngredient().size(), snap.byIngredient().keySet().size());
        Assertions.assertEquals(snap.byIngredient().size(), snap.byIngredient().entrySet().size());
        Assertions.assertEquals(snap.byOutput().size(), snap.byOutput().keySet().size());
        Assertions.assertEquals(snap.byOutput().size(), snap.byOutput().entrySet().size());

        // Immutability checks
        Assertions.assertThrows(UnsupportedOperationException.class, () -> snap.byOutput().clear());
        Assertions.assertThrows(UnsupportedOperationException.class, () -> snap.byIngredient().clear());
        Assertions.assertThrows(UnsupportedOperationException.class, () -> snap.allRecipes().clear());
    }

    @Test
    void recipeTreeLargeBomCycleAndPooledStateIsolation() {
        // Build a recipe requiring 40 distinct raw leaf materials (exercises >24 hash-indexed RawMaterialAccumulator + >32 sort)
        List<String> fortyLeaves = new ArrayList<>(40);
        for (int i = 39; i >= 0; i--) { // reverse order to verify alphabetical sorting!
            fortyLeaves.add(String.format("mod:leaf_%02d", i));
        }
        // Add duplicate leaves to verify accumulation
        fortyLeaves.add("mod:leaf_00");
        fortyLeaves.add("mod:leaf_39");

        RecipeSummary bigRoot = RecipeSummary.ofSimple("r_big", "minecraft:crafting", "mod:mega_core", 1, fortyLeaves);
        RecipeSummary cycA = RecipeSummary.ofSimple("r_cyc_a", "minecraft:crafting", "mod:cyc_a", 1, List.of("mod:cyc_b"));
        RecipeSummary cycB = RecipeSummary.ofSimple("r_cyc_b", "minecraft:crafting", "mod:cyc_b", 1, List.of("mod:cyc_a"));
        RecipeIndexSnapshot snap = RecipeKnowledgeIndex.buildIndexes(List.of(bigRoot, cycA, cycB));

        // 1. Run a cyclic query first (exercises cycleItems on pooled TreeBuildState)
        RecipeTreeNode cycleTree = RecipeKnowledgeIndex.buildRecipeTree("mod:cyc_a", 1, snap.byOutput(), 5);
        Assertions.assertTrue(RecipeKnowledgeIndex.containsCycle(cycleTree));

        // 2. Immediately run a non-cyclic 40-leaf query on the SAME thread (verifies pooled state reset!)
        RecipeTreeNode bigTree = RecipeKnowledgeIndex.buildRecipeTree("mod:mega_core", 2, snap.byOutput(), 4);
        Assertions.assertFalse(RecipeKnowledgeIndex.containsCycle(bigTree));
        Map<String, Integer> raw = RecipeKnowledgeIndex.collectRawMaterials(bigTree);
        Assertions.assertEquals(40, raw.size());
        Assertions.assertEquals(4, raw.get("mod:leaf_00")); // 2 per craft * 2 batches
        Assertions.assertEquals(4, raw.get("mod:leaf_39"));
        Assertions.assertEquals(2, raw.get("mod:leaf_15"));
        // Verify strict alphabetical iteration order
        List<String> keys = new ArrayList<>(raw.keySet());
        List<String> sortedKeys = new ArrayList<>(keys);
        sortedKeys.sort(null);
        Assertions.assertEquals(sortedKeys, keys);

        // 3. Verify toJson() fields match contract
        JsonObject json = bigTree.toJson();
        Assertions.assertEquals("mod:mega_core", json.get("item").getAsString());
        Assertions.assertEquals(2, json.get("requiredCount").getAsInt());
        Assertions.assertEquals("r_big", json.get("recipeId").getAsString());
        Assertions.assertEquals("minecraft:crafting", json.get("recipeType").getAsString());
        Assertions.assertEquals(40, json.getAsJsonArray("children").size());

        // 4. Verify maxNodes truncation
        RecipeTreeNode truncated = RecipeKnowledgeIndex.buildRecipeTree("mod:mega_core", 1, snap.byOutput(), 4, 5);
        Assertions.assertTrue(truncated.children().size() <= 4);
    }

    @Test
    void recipeIndexConcurrentLazyMaterializationIsThreadSafe() throws Exception {
        List<RecipeSummary> recipes = new ArrayList<>(1000);
        List<String> planks = List.of("minecraft:oak_planks", "minecraft:spruce_planks", "minecraft:birch_planks");
        for (int i = 0; i < 1000; i++) {
            recipes.add(new RecipeSummary(
                    "bench:r_" + i,
                    (i % 2 == 0) ? "minecraft:crafting" : "minecraft:smelting",
                    "integrated_server",
                    "", 0, 0, 0, 0f,
                    List.of(new RecipeOutput("mod:out_" + (i % 200), 1)),
                    List.of(
                            IngredientChoice.ofItem("minecraft:iron_ingot", 1),
                            IngredientChoice.ofTag("#minecraft:planks", planks, 1)
                    ),
                    List.of("#minecraft:planks")
            ));
        }
        RecipeIndexSnapshot snap = RecipeKnowledgeIndex.buildIndexes(recipes, Map.of(), "concurrent");

        ExecutorService pool = Executors.newFixedThreadPool(8);
        try {
            List<Callable<Integer>> tasks = new ArrayList<>();
            for (int t = 0; t < 16; t++) {
                final int tid = t;
                tasks.add(() -> {
                    int acc = 0;
                    for (int k = 0; k < 50; k++) {
                        List<RecipeSummary> out = snap.byOutput().get("mod:out_" + ((tid * 7 + k) % 200));
                        Assertions.assertNotNull(out);
                        Assertions.assertEquals(5, out.size());
                        acc += out.size();
                        List<RecipeSummary> iron = snap.byIngredient().get("minecraft:iron_ingot");
                        Assertions.assertEquals(1000, iron.size());
                        List<RecipeSummary> oak = snap.byIngredient().get("minecraft:oak_planks");
                        Assertions.assertEquals(1000, oak.size());
                        Assertions.assertEquals(3, snap.itemsForTag("minecraft:planks").size());
                    }
                    return acc;
                });
            }
            for (Future<Integer> f : pool.invokeAll(tasks)) {
                Assertions.assertEquals(250, f.get());
            }
        } finally {
            pool.shutdownNow();
        }
    }

    // -------------------------------------------------------------------------
    // 2. RegistryKnowledgeIndex: Trigram & Inverted Tag Search Parity
    // -------------------------------------------------------------------------

    @Test
    void registrySearchIndexMatchesReferenceScoringAndInvertedTagLookups() {
        List<ModEntry> mods = List.of(
                new ModEntry("minecraft", "Minecraft", "26.4", "Vanilla game", "minecraft"),
                new ModEntry("create", "Create", "6.0", "Kinetic machinery", "create"),
                new ModEntry("mekanism", "Mekanism", "10.7", "Tech & reactors", "mekanism"),
                new ModEntry("testmod", "Test Mod", "1.0", "Synthetic items", "testmod")
        );

        List<ItemEntry> items = new ArrayList<>(1200);
        List<BlockEntry> blocks = new ArrayList<>(300);
        Map<String, List<String>> itemTagMembers = new TreeMap<>();
        List<String> ingotMembers = new ArrayList<>();
        List<String> specialMembers = new ArrayList<>();

        for (int i = 0; i < 1195; i++) {
            String ns = (i % 3 == 0) ? "create" : (i % 3 == 1 ? "mekanism" : "testmod");
            String path = "component_" + i + ((i % 25 == 0) ? "_ingot" : "_gear");
            String id = ns + ":" + path;
            List<String> tags = (i % 25 == 0) ? List.of("c:ingots", "c:metals") : List.of("oalgocraft:parts");
            if (i % 25 == 0) {
                ingotMembers.add(id);
            }
            items.add(new ItemEntry(id, ns, path, RegistryKnowledgeIndex.prettifyPath(path),
                    "item." + ns + "." + path, 64, 0, tags, List.of(),
                    false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null));
        }

        // Targeted edge-case items: exact match, tag-only match, multi-tag match, short token match
        items.add(new ItemEntry("create:mechanical_press", "create", "mechanical_press", "Mechanical Press",
                "item.create.mechanical_press", 64, 0, List.of("create:kinetics", "oalgocraft:machines"), List.of(),
                false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, "create:mechanical_press"));
        items.add(new ItemEntry("testmod:obscure_widget", "testmod", "obscure_widget", "Obscure Widget",
                "item.testmod.obscure_widget", 64, 0, List.of("c:special_alloy", "c:ingots"), List.of(),
                false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null));
        ingotMembers.add("testmod:obscure_widget");
        specialMembers.add("testmod:obscure_widget");
        items.add(new ItemEntry("minecraft:iron_pickaxe", "minecraft", "iron_pickaxe", "Iron Pickaxe",
                "item.minecraft.iron_pickaxe", 1, 250, List.of("minecraft:pickaxes"), List.of(),
                false, 0, 0f, false, true, 6f, 1, 2, false, false, false, 0, 0f, null, null, null, null));
        items.add(new ItemEntry("mekanism:fe_cable", "mekanism", "fe_cable", "FE Cable",
                "item.mekanism.fe_cable", 64, 0, List.of("c:cables"), List.of(),
                false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null));
        items.add(new ItemEntry("testmod:cafe_latte", "testmod", "cafe_latte", "Caf\u00e9 Latte",
                "item.testmod.cafe_latte", 16, 0, List.of("c:drinks"), List.of(),
                true, 4, 0.5f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null));

        for (int i = 0; i < 300; i++) {
            String ns = (i % 2 == 0) ? "create" : "minecraft";
            String path = (i == 0) ? "mechanical_press" : "block_frame_" + i;
            String id = ns + ":" + path;
            List<String> tags = (i % 10 == 0) ? List.of("minecraft:mineable/pickaxe") : List.of();
            blocks.add(new BlockEntry(id, ns, path, RegistryKnowledgeIndex.prettifyPath(path),
                    "block." + ns + "." + path, 2f, 6f, i == 0, Map.of(), List.of(), tags, id));
        }

        itemTagMembers.put("c:ingots", List.copyOf(ingotMembers));
        itemTagMembers.put("c:special_alloy", List.copyOf(specialMembers));

        List<TagEntry> allTags = List.of(
                new TagEntry("item", "c:ingots", "c", "ingots", ingotMembers.size(), ingotMembers.subList(0, 5)),
                new TagEntry("item", "c:special_alloy", "c", "special_alloy", 1, specialMembers)
        );

        Snapshot snap = Snapshot.create(
                System.currentTimeMillis(), 1.0, mods, blocks, items,
                List.of(new FluidEntry("minecraft:water", "minecraft", "water", "minecraft:water_bucket", true, List.of("minecraft:water"))),
                List.of(new EntityEntry("minecraft:zombie", "minecraft", "zombie", "Zombie", "entity.minecraft.zombie", "monster", false, true, 0.6f, 1.95f, 1.74f, false, List.of("minecraft:undead"))),
                List.of(new MenuEntry("minecraft:crafting", "minecraft", "crafting")),
                allTags, Map.of(), itemTagMembers, Map.of(), Map.of(), 0);

        // 1. Exact & multi-token trigram search
        SearchResult pressRes = RegistryKnowledgeIndex.searchSnapshot(snap, "mechanical press", "item", "", 10);
        Assertions.assertEquals(1, pressRes.totalMatches());
        Assertions.assertEquals("create:mechanical_press", pressRes.hits().get(0).id());

        // 2. Tag-only match soundness: "special_alloy" does NOT appear in item ID/name, ONLY in tags!
        SearchResult tagOnlyRes = RegistryKnowledgeIndex.searchSnapshot(snap, "special_alloy", "item", "", 10);
        Assertions.assertEquals(1, tagOnlyRes.totalMatches());
        Assertions.assertEquals("testmod:obscure_widget", tagOnlyRes.hits().get(0).id());

        // 3. Explicit #tag query and multi-#tag intersection
        SearchResult singleTagRes = RegistryKnowledgeIndex.searchSnapshot(snap, "#c:ingots", "item", "", 200);
        Assertions.assertEquals(ingotMembers.size(), singleTagRes.totalMatches());
        SearchResult multiTagRes = RegistryKnowledgeIndex.searchSnapshot(snap, "#c:ingots #special_alloy", "item", "", 10);
        Assertions.assertEquals(1, multiTagRes.totalMatches());
        Assertions.assertEquals("testmod:obscure_widget", multiTagRes.hits().get(0).id());

        // 4. Short 2-char token & non-ASCII token fallback
        SearchResult shortTok = RegistryKnowledgeIndex.searchSnapshot(snap, "fe", "item", "", 20);
        Assertions.assertTrue(shortTok.hits().stream().anyMatch(h -> h.id().equals("mekanism:fe_cable")));
        SearchResult nonAscii = RegistryKnowledgeIndex.searchSnapshot(snap, "caf\u00e9", "item", "", 10);
        Assertions.assertEquals(1, nonAscii.totalMatches());
        Assertions.assertEquals("testmod:cafe_latte", nonAscii.hits().get(0).id());

        // 5. Broad query exercises bounded top-K heap (totalMatches > 1000, limit = 10)
        SearchResult broad = RegistryKnowledgeIndex.searchSnapshot(snap, "component", "item", "", 10);
        Assertions.assertEquals(1195, broad.totalMatches());
        Assertions.assertEquals(10, broad.hits().size());
        // Verify strict ordering of top-K matches reference comparator
        for (int i = 1; i < broad.hits().size(); i++) {
            SearchHit prev = broad.hits().get(i - 1);
            SearchHit cur = broad.hits().get(i);
            Assertions.assertTrue(prev.score() >= cur.score());
        }

        // 6. O(1) inverted tag lookups (both explicit map and lazy entry-tag fallback)
        Assertions.assertEquals(ingotMembers.size(), RegistryKnowledgeIndex.itemsForTag(snap, "#c:ingots").size());
        Assertions.assertEquals(ingotMembers.size(), RegistryKnowledgeIndex.itemsForTag(snap, "c:ingots").size());
        // blockMembersByTag was Map.of(), so blocksForTag falls back to lazy inverted entry-tag index!
        Assertions.assertEquals(30, RegistryKnowledgeIndex.blocksForTag(snap, "minecraft:mineable/pickaxe").size());
        Assertions.assertEquals(30, RegistryKnowledgeIndex.blocksForTag(snap, "#mineable/pickaxe").size());
    }

    // -------------------------------------------------------------------------
    // 3. PackKnowledgeReader: Trigram Quests/Guides, Cleaners, KubeJS, Fast Parser
    // -------------------------------------------------------------------------

    @Test
    void packKnowledgeReaderIndexesAndSearchesQuestsGuidesKubeJsAndJarBooks(@TempDir Path tempDir) throws Exception {
        // 1. Create 100 quests in quests/content/ (>64 to exercise lazy TrigramIndex!)
        Path contentDir = tempDir.resolve("quests").resolve("content");
        Files.createDirectories(contentDir);
        StringBuilder questsJson = new StringBuilder();
        questsJson.append("{\"age\": 5, \"key\": \"age5_tech\", \"chapter_title\": \"Industrial Dawn\", \"quests\": [");
        for (int i = 0; i < 100; i++) {
            if (i > 0) questsJson.append(',');
            String title = (i == 42) ? "Build Fission Reactor" : ("Machine Task " + i);
            String desc = (i == 42) ? "Assemble the Mekanism fission reactor safely." : ("Routine step " + i);
            questsJson.append("{\"id\":\"q_").append(i)
                    .append("\",\"title\":\"").append(title)
                    .append("\",\"description\":\"").append(desc)
                    .append("\",\"tasks\":[{\"type\":\"item\",\"item\":\"mekanism:part_").append(i).append("\"}]}");
        }
        questsJson.append("]}");
        Files.writeString(contentDir.resolve("age5.json"), questsJson.toString(), StandardCharsets.UTF_8);

        // 2. Create 80 documentation markdown files + 1 mod JAR with GuideME, Patchouli & Modonomicon
        Path docDir = tempDir.resolve("documentation");
        Files.createDirectories(docDir);
        for (int i = 0; i < 80; i++) {
            String md = (i == 17)
                    ? "---\ntitle: front\n---\n# Nuclear Cooling Guide\nUse [Sodium Coolant](https://example.invalid) in `fission_reactor` pipes.\n"
                    : "# Guide Topic " + i + "\nGeneral documentation body number " + i + ".\n";
            Files.writeString(docDir.resolve("doc_" + i + ".md"), md, StandardCharsets.UTF_8);
        }

        Path modsDir = tempDir.resolve("mods");
        Files.createDirectories(modsDir);
        Path fakeJar = modsDir.resolve("test_guides.jar");
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(fakeJar))) {
            // GuideME en_us + fr_fr (en_us should win)
            putZipEntry(zos, "assets/ae2/guideme_guides/guide/en_us/channels.md",
                    "# ME Channels\nConnect dense cables to an ME Controller.");
            putZipEntry(zos, "assets/ae2/guideme_guides/guide/fr_fr/channels.md",
                    "# Canaux ME\nVersion francaise qui doit etre dedup.");
            // Patchouli book entry with formatting codes
            putZipEntry(zos, "assets/create/patchouli_books/manual/en_us/entries/press.json",
                    "{\"name\":\"$(item)Mechanical Press$()\",\"pages\":[{\"text\":\"Press **iron** into sheets\\nusing kinetic rotation.\"}]}");
            // Modonomicon entry + lang file
            putZipEntry(zos, "assets/occult/lang/en_us.json",
                    "{\"book.occult.ritual.name\":\"Pentacle Ritual\",\"book.occult.ritual.text\":\"[#](ff0000)Summon spirits cleanly.\"}");
            putZipEntry(zos, "assets/occult/modonomicon/books/dict/entries/ritual.json",
                    "{\"name\":\"book.occult.ritual.name\",\"pages\":[{\"text\":\"book.occult.ritual.text\"}]}");
        }

        // 3. Create KubeJS server & client scripts
        Path kjsServer = tempDir.resolve("kubejs").resolve("server_scripts");
        Path kjsClient = tempDir.resolve("kubejs").resolve("client_scripts");
        Files.createDirectories(kjsServer);
        Files.createDirectories(kjsClient);
        Files.writeString(kjsServer.resolve("unify.js"), """
                // comment mentioning event.remove('minecraft:dirt')
                ServerEvents.recipes(event => {
                  event.remove({ output: 'minecraft:iron_ingot' })
                  event.shaped('oalgocraft:steel_plate', ['II'], { I: 'mekanism:ingot_steel' })
                  event.smelting('minecraft:glass', 'minecraft:sand')
                })
                """, StandardCharsets.UTF_8);
        Files.writeString(kjsClient.resolve("jei_hide.js"), """
                JEIEvents.hideItems(event => {
                  event.hide('obsolete:item')
                })
                """, StandardCharsets.UTF_8);

        PackKnowledgeReader reader = new PackKnowledgeReader(tempDir);

        // Verify Quests search (trigram narrowed + exact match + miss)
        JsonObject qHit = reader.handleQuests(obj("{\"query\":\"fission reactor\"}"));
        Assertions.assertTrue(qHit.get("ok").getAsBoolean());
        Assertions.assertEquals(100, qHit.get("totalQuests").getAsInt());
        Assertions.assertEquals(1, qHit.get("matched").getAsInt());
        Assertions.assertEquals("q_42", qHit.getAsJsonArray("results").get(0).getAsJsonObject().get("id").getAsString());

        JsonObject qMiss = reader.handleQuests(obj("{\"query\":\"nonexistent_xyzzy\"}"));
        Assertions.assertEquals(0, qMiss.get("matched").getAsInt());

        // Verify Guides search: markdown cleaner + Patchouli cleaner + Modonomicon lang + locale dedup
        JsonObject gCooling = reader.handleGuides(obj("{\"query\":\"sodium coolant fission\"}"));
        Assertions.assertEquals(1, gCooling.get("matched").getAsInt());
        JsonObject coolDoc = gCooling.getAsJsonArray("results").get(0).getAsJsonObject();
        Assertions.assertEquals("Nuclear Cooling Guide", coolDoc.get("title").getAsString());
        Assertions.assertTrue(coolDoc.get("excerpt").getAsString().contains("Sodium Coolant"));
        Assertions.assertFalse(coolDoc.get("excerpt").getAsString().contains("https://"));

        JsonObject gPress = reader.handleGuides(obj("{\"query\":\"kinetic rotation\"}"));
        Assertions.assertEquals(1, gPress.get("matched").getAsInt());
        JsonObject pressDoc = gPress.getAsJsonArray("results").get(0).getAsJsonObject();
        Assertions.assertEquals("Mechanical Press", pressDoc.get("title").getAsString());
        Assertions.assertFalse(pressDoc.get("excerpt").getAsString().contains("**"));

        JsonObject gRitual = reader.handleGuides(obj("{\"query\":\"pentacle summon\"}"));
        Assertions.assertEquals(1, gRitual.get("matched").getAsInt());
        Assertions.assertEquals("Pentacle Ritual", gRitual.getAsJsonArray("results").get(0).getAsJsonObject().get("title").getAsString());

        JsonObject gChannels = reader.handleGuides(obj("{\"modId\":\"ae2\"}"));
        Assertions.assertEquals(1, gChannels.get("matched").getAsInt(), "fr_fr duplicate should be skipped when en_us exists");

        // Verify KubeJS precomputed lineActions & case-insensitive search
        JsonObject kjsSearch = reader.handleKubeJs(obj("{\"query\":\"IRON_INGOT\",\"recipesOnly\":true}"));
        Assertions.assertEquals(1, kjsSearch.get("matchCount").getAsInt());
        JsonObject match0 = kjsSearch.getAsJsonArray("matches").get(0).getAsJsonObject();
        Assertions.assertEquals("remove", match0.get("action").getAsString());
        Assertions.assertEquals(3, match0.get("line").getAsInt());

        JsonObject kjsAll = reader.handleKubeJs(obj("{\"scope\":\"client_scripts\",\"query\":\"hideItems\"}"));
        Assertions.assertEquals(1, kjsAll.get("matchCount").getAsInt());
        Assertions.assertEquals("jei", kjsAll.getAsJsonArray("matches").get(0).getAsJsonObject().get("action").getAsString());
    }

    @Test
    void lenientParserFastPathHandlesEscapesNumbersHexBooleansAndSnbt() {
        String raw = """
                {
                  /* block comment */
                  plain: "no_escapes_here",
                  escaped: "line1\\nline2\\t\\"quoted\\"\\u0041",
                  hexPos: 0xFF,
                  hexNeg: -0x10,
                  longVal: 123456789012L,
                  byteVal: 1b,
                  shortVal: 42s,
                  floatVal: 3.5f,
                  doubleVal: 2.25d,
                  boolT: true,
                  boolF: FALSE,
                  nilVal: null,
                  typedArr: [L; 10L, 20L, 30L],
                }
                """;
        JsonObject parsed = PackKnowledgeReader.parseJson5OrSnbt(raw).getAsJsonObject();
        Assertions.assertEquals("no_escapes_here", parsed.get("plain").getAsString());
        Assertions.assertEquals("line1\nline2\t\"quoted\"A", parsed.get("escaped").getAsString());
        Assertions.assertEquals(255L, parsed.get("hexPos").getAsLong());
        Assertions.assertEquals(-16L, parsed.get("hexNeg").getAsLong());
        Assertions.assertEquals(123456789012L, parsed.get("longVal").getAsLong());
        Assertions.assertEquals(1L, parsed.get("byteVal").getAsLong());
        Assertions.assertEquals(42L, parsed.get("shortVal").getAsLong());
        Assertions.assertEquals(3.5, parsed.get("floatVal").getAsDouble(), 1e-6);
        Assertions.assertEquals(2.25, parsed.get("doubleVal").getAsDouble(), 1e-6);
        Assertions.assertTrue(parsed.get("boolT").getAsBoolean());
        Assertions.assertFalse(parsed.get("boolF").getAsBoolean());
        Assertions.assertTrue(parsed.get("nilVal").isJsonNull());
        JsonArray arr = parsed.getAsJsonArray("typedArr");
        Assertions.assertEquals(3, arr.size());
        Assertions.assertEquals(30L, arr.get(2).getAsLong());
    }

    // -------------------------------------------------------------------------
    // 4. Verifier Regression Tests (spill byte, duplicate tags CSR, demote dedup)
    // -------------------------------------------------------------------------

    @Test
    void readStreamUtf8BoundedPreservesAllBytesOnUnderestimatedSizeHintAndExactMaxBytes() throws Exception {
        String payload = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
        byte[] bytes = payload.getBytes(StandardCharsets.UTF_8);

        // 1. Underestimated sizeHint (spill path must NOT drop byte at index 10!)
        String spilled = PackKnowledgeReader.readStreamUtf8Bounded(
                new ByteArrayInputStream(bytes), 1024, 10L);
        Assertions.assertEquals(payload, spilled);

        // 2. Underestimated sizeHint hitting maxBytes cap cleanly (must NOT lose byte at index 10 or exceed maxBytes)
        String spilledCapped = PackKnowledgeReader.readStreamUtf8Bounded(
                new ByteArrayInputStream(bytes), 15, 10L);
        Assertions.assertEquals(payload.substring(0, 15), spilledCapped);

        // 3. Exact maxBytes == sizeHint (must return exact prefix without extra read or overflow)
        String exactCap = PackKnowledgeReader.readStreamUtf8Bounded(
                new ByteArrayInputStream(bytes), 10, 10L);
        Assertions.assertEquals(payload.substring(0, 10), exactCap);

        // 4. Exact sizeHint == actual length
        String exactLen = PackKnowledgeReader.readStreamUtf8Bounded(
                new ByteArrayInputStream(bytes), 1024, bytes.length);
        Assertions.assertEquals(payload, exactLen);

        // 5. Overestimated sizeHint > actual length
        String overHint = PackKnowledgeReader.readStreamUtf8Bounded(
                new ByteArrayInputStream(bytes), 1024, bytes.length + 50L);
        Assertions.assertEquals(payload, overHint);
    }

    @Test
    void registryKindSearchIndexDeduplicatesDuplicateEntryTagsWithoutPhantomIndexZero() {
        // Entry 0 does NOT have tag "c:special_dup"; Entry 1 has duplicate "c:special_dup" twice!
        List<ItemEntry> items = List.of(
                new ItemEntry("testmod:entry_zero", "testmod", "entry_zero", "Entry Zero",
                        "item.testmod.entry_zero", 64, 0, List.of("c:unrelated"), List.of(),
                        false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null),
                new ItemEntry("testmod:entry_one", "testmod", "entry_one", "Entry One",
                        "item.testmod.entry_one", 64, 0, List.of("c:special_dup", "c:special_dup", "c:special_dup"), List.of(),
                        false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null),
                new ItemEntry("testmod:entry_two", "testmod", "entry_two", "Entry Two",
                        "item.testmod.entry_two", 64, 0, List.of("c:other"), List.of(),
                        false, 0, 0f, false, false, 0f, 0, 0, false, false, false, 0, 0f, null, null, null, null)
        );
        Snapshot snap = Snapshot.create(
                System.currentTimeMillis(), 0.1,
                List.of(new ModEntry("testmod", "Test Mod", "1.0", "", "testmod")),
                List.of(), items, List.of(), List.of(), List.of(), List.of(),
                Map.of(), Map.of(), Map.of(), Map.of(), 0);

        // Must ONLY return testmod:entry_one — NEVER phantom entry 0 (testmod:entry_zero)!
        List<String> tagMembers = RegistryKnowledgeIndex.itemsForTag(snap, "#c:special_dup");
        Assertions.assertEquals(List.of("testmod:entry_one"), tagMembers);

        SearchResult searchRes = RegistryKnowledgeIndex.searchSnapshot(snap, "#c:special_dup", "item", "", 10);
        Assertions.assertEquals(1, searchRes.totalMatches());
        Assertions.assertEquals("testmod:entry_one", searchRes.hits().get(0).id());
    }

    @Test
    void recipeLazyInvertedIndexNeverDuplicatesRecipeWhenDemoteMovesRecipeOffBucketTail() {
        // r0 establishes uniform tag #custom:alloys = [mod:x, mod:y]
        RecipeSummary r0 = new RecipeSummary(
                "test:r0", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:out0", 1)),
                List.of(IngredientChoice.ofTag("#custom:alloys", List.of("mod:x", "mod:y"), 1)),
                List.of("#custom:alloys"));

        // r1 FIRST adds direct mod:x (builder[mod:x] tail == r1),
        // THEN triggers demoteTagGroup(#custom:alloys) via divergent [mod:x, mod:y, mod:z] (moving r1 off tail when r0 appends!),
        // THEN adds mod:x again via addDivergentTagItems AND a trailing direct slot mod:x!
        RecipeSummary r1 = new RecipeSummary(
                "test:r1", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:out1", 1)),
                List.of(
                        IngredientChoice.ofItem("mod:x", 1),
                        IngredientChoice.ofTag("#custom:alloys", List.of("mod:x", "mod:y", "mod:z"), 1),
                        IngredientChoice.ofItem("mod:x", 1)
                ),
                List.of("#custom:alloys"));

        // r2 establishes uniform tag #custom:wires = [mod:w], then r3 adds direct mod:w + extraTag #custom:wires + direct mod:w
        RecipeSummary r2 = new RecipeSummary(
                "test:r2", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:out2", 1)),
                List.of(IngredientChoice.ofTag("#custom:wires", List.of("mod:w"), 1)),
                List.of("#custom:wires"));
        RecipeSummary r3 = new RecipeSummary(
                "test:r3", "minecraft:crafting", "integrated_server", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("test:out3", 1)),
                List.of(IngredientChoice.ofItem("mod:w", 1), IngredientChoice.ofItem("mod:w", 1)),
                List.of("#custom:wires"));

        RecipeIndexSnapshot snap = RecipeKnowledgeIndex.buildIndexes(List.of(r0, r1, r2, r3), Map.of(), "demote");

        List<RecipeSummary> xUses = snap.recipesForIngredient("mod:x");
        Assertions.assertEquals(2, xUses.size(), "r1 must not be duplicated in mod:x after tag demotion");
        Assertions.assertEquals(Set.of("test:r0", "test:r1"), Set.of(xUses.get(0).id(), xUses.get(1).id()));

        List<RecipeSummary> alloyUses = snap.recipesForIngredient("#custom:alloys");
        Assertions.assertEquals(2, alloyUses.size());

        List<RecipeSummary> wUses = snap.recipesForIngredient("mod:w");
        Assertions.assertEquals(2, wUses.size(), "r3 must not be duplicated in mod:w after extraTags demotion");
        Assertions.assertEquals(Set.of("test:r2", "test:r3"), Set.of(wUses.get(0).id(), wUses.get(1).id()));
    }

    private static void putZipEntry(ZipOutputStream zos, String name, String content) throws IOException {
        zos.putNextEntry(new ZipEntry(name));
        zos.write(content.getBytes(StandardCharsets.UTF_8));
        zos.closeEntry();
    }

    private static JsonObject obj(String json) {
        return com.google.gson.JsonParser.parseString(json).getAsJsonObject();
    }
}
