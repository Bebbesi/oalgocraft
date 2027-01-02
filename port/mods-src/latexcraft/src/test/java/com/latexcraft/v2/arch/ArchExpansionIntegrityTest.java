package com.latexcraft.v2.arch;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModCreativeTabV2;
import com.latexcraft.v2.ModIdsV2;
import java.io.IOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.world.level.block.TintedGlassBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Integrity test locking in all 45 Phase-2 architectural, industrial lab, pipeline, neon lighting,
 * and timber expansion blocks across {@link ModIdsV2}, {@link ModArchExpansionV2}, Minecraft block
 * tags, {@code blocks_motion_no_leaves.json}, bilingual EN/IT localization, and Bliss Vulkan
 * {@code shaders/block.properties}.
 */
class ArchExpansionIntegrityTest {

    private static Path repoRoot;
    private static Path modRoot;
    private static Path resourcesRoot;
    private static Path mcTagsDir;
    private static Path langDir;

    @BeforeAll
    static void locatePaths() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        modRoot = candidate;
        resourcesRoot = modRoot.resolve("src/main/resources");
        mcTagsDir = resourcesRoot.resolve("data/minecraft/tags/block");
        langDir = resourcesRoot.resolve("assets/latexcraft/lang");

        Path cursor = modRoot;
        while (cursor != null && !Files.isRegularFile(cursor.resolve("shaders/block.properties"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate repo root containing shaders/block.properties");
        repoRoot = cursor;
    }

    @Test
    void all45ArchIdsAreUniqueValidRegisteredWiredAndInCreativeTab() throws IOException {
        List<String> archIds = ModIdsV2.ARCH_EXPANSION_BLOCK_IDS;
        assertEquals(45, archIds.size(), "Expected exactly 45 Phase-2 architectural expansion block IDs");
        assertEquals(archIds, ModArchExpansionV2.REGISTERED_BLOCK_IDS);

        Set<String> v1Ids = Set.copyOf(ModIds.ALL_CANONICAL_IDS);
        Set<String> unique = new HashSet<>();
        for (String id : archIds) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid path: " + id);
            assertTrue(unique.add(id), "Duplicate Phase-2 block ID: " + id);
            assertFalse(v1Ids.contains(id), "Phase-2 ID collides with v1 ModIds: " + id);
            assertTrue(ModIdsV2.BLOCK_IDS.contains(id), "Missing from ModIdsV2.BLOCK_IDS: " + id);
            assertTrue(ModIdsV2.PLACEABLE_BLOCK_ITEM_IDS.contains(id), "Missing from PLACEABLE_BLOCK_ITEM_IDS: " + id);
            assertTrue(ModIdsV2.ALL_V2_ITEM_IDS.contains(id), "Missing from ALL_V2_ITEM_IDS: " + id);
            assertTrue(ModCreativeTabV2.CURATED_V2_ITEM_ORDER.contains(id),
                    "Missing from ModCreativeTabV2.CURATED_V2_ITEM_ORDER: " + id);
        }

        // Verify exact 45 DeferredBlock + 45 DeferredItem fields declared on ModArchExpansionV2
        int blockFields = 0;
        int itemFields = 0;
        for (Field f : ModArchExpansionV2.class.getDeclaredFields()) {
            if (DeferredBlock.class.isAssignableFrom(f.getType())) {
                blockFields++;
            } else if (DeferredItem.class.isAssignableFrom(f.getType())) {
                itemFields++;
            }
        }
        assertEquals(45, blockFields, "ModArchExpansionV2 must declare 45 DeferredBlock fields");
        assertEquals(45, itemFields, "ModArchExpansionV2 must declare 45 DeferredItem fields");

        // Verify ModRegistries wires ModArchExpansionV2.register(modEventBus)
        String regSrc = Files.readString(
                modRoot.resolve("src/main/java/com/latexcraft/ModRegistries.java"), StandardCharsets.UTF_8);
        assertTrue(regSrc.contains("com.latexcraft.v2.arch.ModArchExpansionV2.register(modEventBus);"),
                "ModRegistries must register ModArchExpansionV2 on the mod event bus");
    }

    @Test
    void customInteractiveBlocksEnforceOcclusionLightBounceAndValveContracts() throws Exception {
        // RubberBumperBlock: 80% fall-damage reduction
        assertEquals(2.0, RubberBumperBlock.computeBumperFallDamage(10.0), 1e-6);
        assertEquals(0.0, RubberBumperBlock.computeBumperFallDamage(-5.0), 1e-9);

        // LatexValveWheelBlock: OPEN -> comparator 15, closed -> 0
        assertEquals(15, LatexValveWheelBlock.computeComparatorSignal(true));
        assertEquals(0, LatexValveWheelBlock.computeComparatorSignal(false));

        // Emissive light levels
        assertEquals(14, NeonTubeBlock.LIGHT_LEVEL);
        assertEquals(10, ContainmentMonitorTerminalBlock.LIGHT_LEVEL);
        assertEquals(11, LatexSpecimenJarBlock.LIGHT_LEVEL);

        // TintedContainmentGlassBlock must extend vanilla TintedGlassBlock (blocks light while translucent)
        assertTrue(TintedGlassBlock.class.isAssignableFrom(TintedContainmentGlassBlock.class),
                "TintedContainmentGlassBlock must extend TintedGlassBlock");

        // All custom non-full / glass blocks must override occlusion methods cleanly
        for (Class<?> cls : List.of(
                PressurizedLatexPipeBlock.class,
                LatexValveWheelBlock.class,
                NeonTubeBlock.class,
                ContainmentMonitorTerminalBlock.class,
                LatexSpecimenJarBlock.class,
                TintedContainmentGlassBlock.class
        )) {
            assertEquals(VoxelShape.class, cls.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType(),
                    cls.getSimpleName() + " must override getOcclusionShape");
            assertEquals(boolean.class, cls.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType(),
                    cls.getSimpleName() + " must override useShapeForLightOcclusion");
        }
    }

    @Test
    void all45BlocksAreTaggedInHeightmapMineableStairsSlabsWallsAndPlanks() throws IOException {
        Set<String> motionTag = readTagSet(mcTagsDir.resolve("blocks_motion_no_leaves.json"));
        Set<String> pickaxeTag = readTagSet(mcTagsDir.resolve("mineable/pickaxe.json"));
        Set<String> axeTag = readTagSet(mcTagsDir.resolve("mineable/axe.json"));
        Set<String> stairsTag = readTagSet(mcTagsDir.resolve("stairs.json"));
        Set<String> slabsTag = readTagSet(mcTagsDir.resolve("slabs.json"));
        Set<String> wallsTag = readTagSet(mcTagsDir.resolve("walls.json"));
        Set<String> planksTag = readTagSet(mcTagsDir.resolve("planks.json"));

        int pickaxeCount = 0;
        int axeCount = 0;
        for (String id : ModIdsV2.ARCH_EXPANSION_BLOCK_IDS) {
            String full = "latexcraft:" + id;
            assertTrue(motionTag.contains(full), "Missing from blocks_motion_no_leaves.json: " + full);

            boolean inPick = pickaxeTag.contains(full);
            boolean inAxe = axeTag.contains(full);
            assertTrue(inPick ^ inAxe, "Block must be in exactly one of mineable/pickaxe or mineable/axe: " + full);
            if (inPick) {
                pickaxeCount++;
            }
            if (inAxe) {
                axeCount++;
            }

            if (id.endsWith("_stairs")) {
                assertTrue(stairsTag.contains(full), "Missing from stairs.json: " + full);
            }
            if (id.endsWith("_slab")) {
                assertTrue(slabsTag.contains(full), "Missing from slabs.json: " + full);
            }
            if (id.endsWith("_wall")) {
                assertTrue(wallsTag.contains(full), "Missing from walls.json: " + full);
            }
            if (id.endsWith("_planks")) {
                assertTrue(planksTag.contains(full), "Missing from planks.json: " + full);
            }
        }
        assertEquals(26, pickaxeCount, "Expected 26 pickaxe-mineable Phase-2 blocks");
        assertEquals(19, axeCount, "Expected 19 axe-mineable Phase-2 blocks");
        assertEquals(26, stairsTag.size(), "Expected 26 stairs in stairs.json (10 v2..v7 + 16 v3 trees/structure)");
        assertEquals(27, slabsTag.size(), "Expected 27 slabs in slabs.json (10 v2..v7 + 17 v3 trees/structure/geology)");
        assertEquals(8, wallsTag.size(), "Expected 8 walls in walls.json (3 v2..v7 + 5 v3 structure)");
        assertEquals(13, planksTag.size(), "Expected 13 planks in planks.json (3 v2 + 10 v3 trees)");

        Set<String> allRegisteredBlocks = new HashSet<>(ModIdsV2.BLOCK_IDS);
        allRegisteredBlocks.addAll(com.latexcraft.ModIds.BLOCK_IDS);
        allRegisteredBlocks.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3BlockIds());
        for (Set<String> tagSet : List.of(stairsTag, slabsTag, wallsTag, planksTag)) {
            for (String entry : tagSet) {
                assertTrue(entry.startsWith("latexcraft:")
                        && allRegisteredBlocks.contains(entry.substring("latexcraft:".length())),
                        "Unregistered block in architectural tag: " + entry);
            }
        }
    }

    @Test
    void all45BlocksHaveEnUsAndItItParityZeroBomAndBlissShaderMappings() throws IOException {
        Path enPath = langDir.resolve("en_us.json");
        Path itPath = langDir.resolve("it_it.json");
        assertNoBom(enPath);
        assertNoBom(itPath);

        JsonObject en = JsonParser.parseString(Files.readString(enPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject it = JsonParser.parseString(Files.readString(itPath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals(en.keySet(), it.keySet(), "en_us.json and it_it.json must maintain 100% key parity");

        for (String id : ModIdsV2.ARCH_EXPANSION_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN lang key: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT lang key: " + key);
            assertFalse(en.get(key).getAsString().equals(it.get(key).getAsString()),
                    "IT translation should be localized into natural Italian, not identical to EN: " + key);
        }

        // Verify Bliss Vulkan shaders/block.properties mappings
        Path blockProps = repoRoot.resolve("shaders/block.properties");
        assertNoBom(blockProps);
        String bp = Files.readString(blockProps, StandardCharsets.UTF_8);
        for (String required : List.of(
                "latexcraft:tinted_containment_glass",
                "latexcraft:reinforced_latex_glass_pane",
                "latexcraft:industrial_steel_railing",
                "latexcraft:rose_neon_tube",
                "latexcraft:violet_neon_tube",
                "latexcraft:cyan_neon_tube",
                "latexcraft:containment_monitor_terminal",
                "latexcraft:latex_specimen_jar"
        )) {
            assertTrue(bp.contains(required), "Missing Bliss block.properties mapping for " + required);
        }
    }

    private static Set<String> readTagSet(Path tagFile) throws IOException {
        assertTrue(Files.isRegularFile(tagFile), "Missing tag file: " + tagFile);
        assertNoBom(tagFile);
        JsonObject obj = JsonParser.parseString(Files.readString(tagFile, StandardCharsets.UTF_8)).getAsJsonObject();
        assertTrue(obj.has("replace") && !obj.get("replace").getAsBoolean(),
                "Tag must specify \"replace\": false: " + tagFile);
        Set<String> set = new HashSet<>();
        for (JsonElement el : obj.getAsJsonArray("values")) {
            String val = el.getAsString();
            assertTrue(set.add(val), "Duplicate entry " + val + " in " + tagFile);
        }
        return set;
    }

    private static void assertNoBom(Path file) throws IOException {
        byte[] bytes = Files.readAllBytes(file);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + file);
    }
}
