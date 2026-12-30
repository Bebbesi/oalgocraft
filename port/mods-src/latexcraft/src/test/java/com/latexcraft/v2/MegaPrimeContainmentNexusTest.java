package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.Tag;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Exhaustive standalone MC 26.4 integrity, Native Option-A NBT (`DataVersion=5136`, lowercase
 * `id`/`properties`), 3D topology, Jigsaw 6-piece assembly, player walkability, boss entity,
 * and worldgen/loot schema verification for Boss Mega-Dungeon 3:
 * {@code latexcraft:mega_prime_containment_nexus}.
 */
class MegaPrimeContainmentNexusTest {

    private static final int MC_26_4_DATA_VERSION = 5136;
    private static final String STRUCTURE_ID = "mega_prime_containment_nexus";
    private static final String BOSS_ENTITY_ID = "latexcraft:chrome_architect_warden";
    private static final String EXPECTED_LOOT_TABLE = "latexcraft:chests/mega/" + STRUCTURE_ID;
    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");

    private static final List<String> PIECE_NAMES = List.of(
            "core_arena",
            "wing_command_gatehouse",
            "wing_conduit_reactor",
            "wing_watch_pylon",
            "wing_lab_treasury",
            "outer_approach_gate"
    );

    private static final Map<String, int[]> EXPECTED_DIMS = Map.of(
            "core_arena", new int[]{29, 32, 29},
            "wing_command_gatehouse", new int[]{17, 24, 17},
            "wing_conduit_reactor", new int[]{17, 26, 17},
            "wing_watch_pylon", new int[]{17, 30, 17},
            "wing_lab_treasury", new int[]{17, 24, 17},
            "outer_approach_gate", new int[]{13, 18, 9}
    );

    private static final Set<String> FORBIDDEN_BLOCKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant",
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block",
            "minecraft:chain"
    );

    private static final Set<String> BAR_BLOCKS = Set.of(
            "latexcraft:steel_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane"
    );

    private static final Set<String> NON_SOLID_LIGHT_SUPPORTS = Set.of(
            "minecraft:air",
            "minecraft:structure_void",
            "minecraft:jigsaw",
            "minecraft:chest",
            "latexcraft:cell_light_strip",
            "latexcraft:industrial_catwalk",
            "latexcraft:drain_grate",
            "latexcraft:rubber_steel_grate",
            "latexcraft:steel_prison_bars",
            "latexcraft:latex_prison_bars",
            "latexcraft:industrial_steel_railing",
            "latexcraft:reinforced_latex_glass_pane",
            "latexcraft:liquid_goo_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:latex_specimen_jar",
            "latexcraft:latex_valve_wheel",
            "latexcraft:reinforced_prison_door",
            "latexcraft:latex_tank_small"
    );

    private static final Map<String, int[]> OPPOSITE_DELTA = Map.of(
            "north", new int[]{0, 0, 1},
            "south", new int[]{0, 0, -1},
            "east", new int[]{-1, 0, 0},
            "west", new int[]{1, 0, 0},
            "up", new int[]{0, -1, 0},
            "down", new int[]{0, 1, 0}
    );

    private static final Map<String, int[]> DIR_XZ = Map.of(
            "north", new int[]{0, -1},
            "south", new int[]{0, 1},
            "east", new int[]{1, 0},
            "west", new int[]{-1, 0}
    );

    private static final Set<String> PASSABLE_WALK_BLOCKS = Set.of(
            "minecraft:air",
            "minecraft:jigsaw",
            "latexcraft:cell_light_strip",
            "latexcraft:reinforced_prison_door"
    );

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlockIds;
    private static Set<String> registeredItemIds;
    private static Set<String> registeredEntityIds;
    private static Map<String, ParsedPiece> pieces;

    private record Pos(int x, int y, int z) {}

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record BlockCell(PaletteEntry state, CompoundTag beNbt) {}

    private record EntityEntry(int bx, int by, int bz, double x, double y, double z, CompoundTag nbt) {}

    private record ParsedPiece(
            String name,
            int dataVersion,
            int sx,
            int sy,
            int sz,
            List<PaletteEntry> palette,
            Map<Pos, BlockCell> grid,
            List<EntityEntry> entities,
            CompoundTag rawRoot
    ) {
        String blockId(int x, int y, int z) {
            BlockCell c = grid.get(new Pos(x, y, z));
            return c == null ? "minecraft:air" : c.state.id;
        }
    }

    @BeforeAll
    static void loadPiecesAndRegistries() throws IOException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredBlockIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("blockstates"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredBlockIds.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }
        for (String id : ModIdsV2.BLOCK_IDS) {
            registeredBlockIds.add("latexcraft:" + id);
        }

        registeredItemIds = new HashSet<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            walk.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                registeredItemIds.add("latexcraft:" + fn.substring(0, fn.length() - 5));
            });
        }

        registeredEntityIds = new HashSet<>();
        for (String id : ModIdsV2.ENTITY_IDS) {
            registeredEntityIds.add("latexcraft:" + id);
        }

        pieces = new LinkedHashMap<>();
        for (String piece : PIECE_NAMES) {
            Path nbtPath = dataRoot.resolve("structure/" + STRUCTURE_ID + "/" + piece + ".nbt");
            assertTrue(Files.isRegularFile(nbtPath), "Missing Jigsaw piece NBT: " + nbtPath);
            pieces.put(piece, parseNativeMc264Nbt(piece, nbtPath));
        }
    }

    @Test
    void allSixPiecesUseNativeMc264NbtFormatAndValidBlockstates() {
        assertEquals(6, pieces.size());
        for (ParsedPiece p : pieces.values()) {
            assertEquals(MC_26_4_DATA_VERSION, p.dataVersion, p.name + ": must use MC 26.4 DataVersion 5136");
            int[] exp = EXPECTED_DIMS.get(p.name);
            assertNotNull(exp);
            assertEquals(exp[0], p.sx, p.name + ": unexpected X size");
            assertEquals(exp[1], p.sy, p.name + ": unexpected Y size");
            assertEquals(exp[2], p.sz, p.name + ": unexpected Z size");
            assertTrue(p.sx <= 32 && p.sy <= 32 && p.sz <= 32, p.name + ": exceeds 32x32x32 limit");
            assertFalse(p.palette.isEmpty(), p.name + ": empty palette");
            assertFalse(p.grid.isEmpty(), p.name + ": empty blocks");

            // Strictly verify Native MC 26.4 Option A palette keys: lowercase `id`/`properties`, ZERO `Name`/`Properties`
            ListTag rawPalette = p.rawRoot.getListOrEmpty("palette");
            assertEquals(p.palette.size(), rawPalette.size());
            for (int i = 0; i < rawPalette.size(); i++) {
                CompoundTag entry = rawPalette.getCompoundOrEmpty(i);
                assertTrue(entry.contains("id"), p.name + ": palette[" + i + "] missing MC 26.4 lowercase 'id'");
                assertFalse(entry.contains("Name"), p.name + ": palette[" + i + "] contains legacy 'Name'");
                assertFalse(entry.contains("Properties"), p.name + ": palette[" + i + "] contains legacy 'Properties'");
            }

            for (PaletteEntry pe : p.palette) {
                assertFalse(FORBIDDEN_BLOCKS.contains(pe.id), p.name + ": forbidden block " + pe.id);
                assertFalse("latexcraft:vulcanized_basalt".equals(pe.id) && pe.props.containsKey("axis"),
                        p.name + ": plain vulcanized_basalt must never carry 'axis'");
                if (pe.id.startsWith("latexcraft:")) {
                    assertTrue(registeredBlockIds.contains(pe.id),
                            p.name + ": unregistered latexcraft block " + pe.id);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(pe.id).matches(),
                            p.name + ": invalid minecraft block ID " + pe.id);
                }
            }
        }
    }

    @Test
    void allSixPiecesPass3DTopologyLightingTanksSpawnersChestsAndBossEntity() {
        int totalChests = 0;
        int totalSpawners = 0;
        int totalSmallTanks = 0;
        int totalLights = 0;

        for (ParsedPiece p : pieces.values()) {
            // 1. 6-neighbor BFS from y=0 foundation: ZERO floating blocks
            Set<Pos> nonAir = new HashSet<>();
            ArrayDeque<Pos> q = new ArrayDeque<>();
            Set<Pos> visited = new HashSet<>();
            for (Map.Entry<Pos, BlockCell> e : p.grid.entrySet()) {
                String id = e.getValue().state.id;
                if (!"minecraft:air".equals(id) && !"minecraft:structure_void".equals(id)) {
                    nonAir.add(e.getKey());
                    if (e.getKey().y == 0) {
                        visited.add(e.getKey());
                        q.add(e.getKey());
                    }
                }
            }
            assertFalse(visited.isEmpty(), p.name + ": missing y=0 solid foundation");
            while (!q.isEmpty()) {
                Pos c = q.poll();
                for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                    Pos nb = new Pos(c.x + d[0], c.y + d[1], c.z + d[2]);
                    if (nonAir.contains(nb) && visited.add(nb)) {
                        q.add(nb);
                    }
                }
            }
            Set<Pos> floating = new HashSet<>(nonAir);
            floating.removeAll(visited);
            assertTrue(floating.isEmpty(), p.name + ": found " + floating.size() + " floating block(s): "
                    + floating.stream().limit(5).toList());

            int pieceLights = 0;
            for (Map.Entry<Pos, BlockCell> e : p.grid.entrySet()) {
                Pos pos = e.getKey();
                PaletteEntry st = e.getValue().state;
                CompoundTag be = e.getValue().beNbt;

                if ("latexcraft:cell_light_strip".equals(st.id)) {
                    pieceLights++;
                    totalLights++;
                    int[] d = OPPOSITE_DELTA.get(st.props.get("facing"));
                    assertNotNull(d, p.name + ": invalid cell_light_strip facing at " + pos);
                    String sup = p.blockId(pos.x + d[0], pos.y + d[1], pos.z + d[2]);
                    assertFalse(NON_SOLID_LIGHT_SUPPORTS.contains(sup) || sup.endsWith("_stairs"),
                            p.name + ": unsupported cell_light_strip at " + pos + " (support=" + sup + ")");
                } else if (BAR_BLOCKS.contains(st.id)) {
                    boolean conn = "true".equals(st.props.get("north"))
                            || "true".equals(st.props.get("south"))
                            || "true".equals(st.props.get("east"))
                            || "true".equals(st.props.get("west"));
                    assertTrue(conn, p.name + ": isolated bar/railing at " + pos);
                } else if (st.id.endsWith("_stairs") && "bottom".equals(st.props.getOrDefault("half", "bottom"))) {
                    for (int dy = 1; dy <= 2; dy++) {
                        String above = p.blockId(pos.x, pos.y + dy, pos.z);
                        assertTrue("minecraft:air".equals(above) || "latexcraft:cell_light_strip".equals(above),
                                p.name + ": stair headroom blocked at " + pos + " y+" + dy + " by " + above);
                    }
                } else if ("latexcraft:reinforced_prison_door".equals(st.id) && "lower".equals(st.props.get("half"))) {
                    assertEquals("latexcraft:reinforced_prison_door", p.blockId(pos.x, pos.y + 1, pos.z),
                            p.name + ": unpaired door at " + pos);
                } else if ("latexcraft:latex_tank_small".equals(st.id)) {
                    assertNotNull(be, p.name + ": latex_tank_small missing BE NBT at " + pos);
                    assertEquals("latexcraft:latex_tank_be", be.getStringOr("id", ""));
                    assertEquals((byte) 1, be.getByteOr("Assembled", (byte) 0));
                    assertEquals(0, be.getIntOr("MasterOffsetX", -99));
                    assertEquals(0, be.getIntOr("MasterOffsetZ", -99));
                    if ("bottom".equals(st.props.get("part"))) {
                        totalSmallTanks++;
                        assertEquals("true", st.props.get("controller"));
                        assertEquals(0, be.getIntOr("MasterOffsetY", -99));
                        assertEquals(0, be.getIntOr("LocalY", -99));
                        int fillMb = be.getIntOr("FillAmountMb", -1);
                        assertTrue(fillMb >= 0 && fillMb <= 16_000, p.name + ": invalid small tank fill " + fillMb);
                        assertEquals("latexcraft:latex_tank_small", p.blockId(pos.x, pos.y + 1, pos.z));
                    } else {
                        assertEquals("top", st.props.get("part"));
                        assertEquals("false", st.props.get("controller"));
                        assertEquals(-1, be.getIntOr("MasterOffsetY", -99));
                        assertEquals(1, be.getIntOr("LocalY", -99));
                    }
                } else if ("minecraft:chest".equals(st.id)) {
                    totalChests++;
                    assertEquals("minecraft:air", p.blockId(pos.x, pos.y + 1, pos.z),
                            p.name + ": chest blocked above at " + pos);
                    assertNotNull(be, p.name + ": chest missing BE NBT at " + pos);
                    assertEquals("minecraft:chest", be.getStringOr("id", ""));
                    assertEquals(EXPECTED_LOOT_TABLE, be.getStringOr("LootTable", ""));
                } else if ("minecraft:spawner".equals(st.id)) {
                    totalSpawners++;
                    assertNotNull(be, p.name + ": spawner missing BE NBT at " + pos);
                    assertEquals("minecraft:mob_spawner", be.getStringOr("id", ""));
                    assertTrue(be.getShortOr("SpawnCount", (short) 99) <= 2, p.name + ": unsafe SpawnCount");
                    assertTrue(be.getShortOr("MaxNearbyEntities", (short) 99) <= 4, p.name + ": unsafe MaxNearbyEntities");
                    String entId = be.getCompoundOrEmpty("SpawnData")
                            .getCompoundOrEmpty("entity")
                            .getStringOr("id", "");
                    assertTrue(registeredEntityIds.contains(entId), p.name + ": unregistered spawner mob " + entId);
                }
            }
            assertTrue(pieceLights >= 6, p.name + ": expected >=6 wall-backed lights, got " + pieceLights);
        }

        assertTrue(totalLights >= 60, "Expected >=60 architectural lights across mega-dungeon, got " + totalLights);
        assertEquals(7, totalChests, "Expected 7 loot chests across the 6 mega-dungeon pieces");
        assertEquals(3, totalSpawners, "Expected 3 TPS-capped guardian spawners");
        assertEquals(6, totalSmallTanks, "Expected 6 pre-assembled rotation-invariant small tanks");

        // Verify dedicated Boss Entity: latexcraft:chrome_architect_warden in core_arena.nbt
        ParsedPiece core = pieces.get("core_arena");
        assertNotNull(core);
        assertEquals(1, core.entities.size(), "core_arena must embed exactly 1 dedicated boss entity");
        EntityEntry boss = core.entities.get(0);
        assertEquals(BOSS_ENTITY_ID, boss.nbt.getStringOr("id", ""));
        assertEquals((byte) 1, boss.nbt.getByteOr("PersistenceRequired", (byte) 0),
                "Boss entity must have PersistenceRequired=1b");
        assertEquals(14, boss.bx);
        assertEquals(5, boss.by);
        assertEquals(14, boss.bz);
        assertEquals(14.5, boss.x, 1e-6);
        assertEquals(5.0, boss.y, 1e-6);
        assertEquals(14.5, boss.z, 1e-6);
        assertFalse("minecraft:air".equals(core.blockId(boss.bx, boss.by - 1, boss.bz)),
                "Boss dais beneath spawn must be solid");
        for (int dy = 0; dy < 5; dy++) {
            for (int dx = -2; dx <= 2; dx++) {
                for (int dz = -2; dz <= 2; dz++) {
                    assertEquals("minecraft:air", core.blockId(boss.bx + dx, boss.by + dy, boss.bz + dz),
                            "Boss 5x5x5 arena spawn pocket obstructed at (" + (boss.bx + dx) + ","
                                    + (boss.by + dy) + "," + (boss.bz + dz) + ")");
                }
            }
        }
    }

    @Test
    void jigsawGraphAssembles63x32x72WithZeroOverlapsAndFullPlayerWalkability() throws IOException {
        record Box(int x0, int y0, int z0, int x1, int y1, int z1) {}
        record Placed(String name, int ox, int oy, int oz, int rot) {}

        Map<String, Box> placedBoxes = new LinkedHashMap<>();
        Map<String, Placed> placedMeta = new LinkedHashMap<>();
        ArrayDeque<Placed> queue = new ArrayDeque<>();

        ParsedPiece core = pieces.get("core_arena");
        placedBoxes.put("core_arena", new Box(0, 0, 0, core.sx - 1, core.sy - 1, core.sz - 1));
        Placed rootPlaced = new Placed("core_arena", 0, 0, 0, 0);
        placedMeta.put("core_arena", rootPlaced);
        queue.add(rootPlaced);

        while (!queue.isEmpty()) {
            Placed cur = queue.poll();
            ParsedPiece pb = pieces.get(cur.name);
            for (Map.Entry<Pos, BlockCell> e : pb.grid.entrySet()) {
                if (!"minecraft:jigsaw".equals(e.getValue().state.id)) {
                    continue;
                }
                CompoundTag jnbt = e.getValue().beNbt;
                assertNotNull(jnbt, cur.name + ": jigsaw missing BE NBT at " + e.getKey());
                assertEquals("minecraft:jigsaw", jnbt.getStringOr("id", ""));
                assertEquals("minecraft:air", jnbt.getStringOr("final_state", ""));
                assertEquals("aligned", jnbt.getStringOr("joint", ""));

                String pool = jnbt.getStringOr("pool", "");
                if ("minecraft:empty".equals(pool)) {
                    continue;
                }
                assertTrue(pool.startsWith("latexcraft:" + STRUCTURE_ID + "/"),
                        cur.name + ": unexpected jigsaw pool " + pool);
                String childName = pool.substring(("latexcraft:" + STRUCTURE_ID + "/").length());
                Path poolFile = dataRoot.resolve("worldgen/template_pool/" + STRUCTURE_ID + "/" + childName + ".json");
                assertTrue(Files.isRegularFile(poolFile), "Missing target template_pool JSON: " + poolFile);

                ParsedPiece cb = pieces.get(childName);
                assertNotNull(cb, "Unknown child piece " + childName);
                String target = jnbt.getStringOr("target", "");
                String pFaceLocal = e.getValue().state.props.get("orientation").split("_")[0];
                String pFaceWorld = rotateFacing(pFaceLocal, cur.rot);
                int[] rPos = rotateLocal(e.getKey().x, e.getKey().z, pb.sx, pb.sz, cur.rot);
                int[] d = DIR_XZ.get(pFaceWorld);
                int snapX = cur.ox + rPos[0] + d[0];
                int snapY = cur.oy + e.getKey().y;
                int snapZ = cur.oz + rPos[1] + d[1];

                // Locate matching child jigsaw
                Pos childJPos = null;
                String childFaceLocal = null;
                for (Map.Entry<Pos, BlockCell> ce : cb.grid.entrySet()) {
                    if ("minecraft:jigsaw".equals(ce.getValue().state.id)
                            && target.equals(ce.getValue().beNbt.getStringOr("name", ""))) {
                        assertNullMsg(childJPos, childName + ": duplicate jigsaw name " + target);
                        childJPos = ce.getKey();
                        childFaceLocal = ce.getValue().state.props.get("orientation").split("_")[0];
                    }
                }
                assertNotNull(childJPos, childName + ": missing child jigsaw named " + target);
                String wantFace = oppositeFacing(pFaceWorld);
                int crot = -1;
                for (int r = 0; r < 4; r++) {
                    if (wantFace.equals(rotateFacing(childFaceLocal, r))) {
                        crot = r;
                        break;
                    }
                }
                assertTrue(crot >= 0, "Could not align jigsaw facing for " + childName);

                int[] crPos = rotateLocal(childJPos.x, childJPos.z, cb.sx, cb.sz, crot);
                int cox = snapX - crPos[0];
                int coy = snapY - childJPos.y;
                int coz = snapZ - crPos[1];
                int rsx = (crot % 2 == 0) ? cb.sx : cb.sz;
                int rsz = (crot % 2 == 0) ? cb.sz : cb.sx;
                Box cbox = new Box(cox, coy, coz, cox + rsx - 1, coy + cb.sy - 1, coz + rsz - 1);

                for (Map.Entry<String, Box> other : placedBoxes.entrySet()) {
                    Box o = other.getValue();
                    boolean overlap = cbox.x0 <= o.x1 && cbox.x1 >= o.x0
                            && cbox.y0 <= o.y1 && cbox.y1 >= o.y0
                            && cbox.z0 <= o.z1 && cbox.z1 >= o.z0;
                    assertFalse(overlap, "Jigsaw piece overlap between " + childName + " and " + other.getKey());
                }

                placedBoxes.put(childName, cbox);
                Placed childPlaced = new Placed(childName, cox, coy, coz, crot);
                placedMeta.put(childName, childPlaced);
                queue.add(childPlaced);
            }
        }

        assertEquals(6, placedBoxes.size(), "All 6 Jigsaw pieces must attach cleanly");
        int minX = placedBoxes.values().stream().mapToInt(Box::x0).min().orElseThrow();
        int maxX = placedBoxes.values().stream().mapToInt(Box::x1).max().orElseThrow();
        int minY = placedBoxes.values().stream().mapToInt(Box::y0).min().orElseThrow();
        int maxY = placedBoxes.values().stream().mapToInt(Box::y1).max().orElseThrow();
        int minZ = placedBoxes.values().stream().mapToInt(Box::z0).min().orElseThrow();
        int maxZ = placedBoxes.values().stream().mapToInt(Box::z1).max().orElseThrow();
        assertEquals(63, maxX - minX + 1, "Expected 63-block assembled X span");
        assertEquals(32, maxY - minY + 1, "Expected 32-block assembled Y height");
        assertEquals(72, maxZ - minZ + 1, "Expected 72-block assembled Z span");

        // Build full assembled 3D world grid and verify player walkability from front approach gate to boss & all 7 chests!
        Map<Pos, String> world = new HashMap<>();
        List<Pos> chestPositions = new ArrayList<>();
        for (Placed pl : placedMeta.values()) {
            ParsedPiece p = pieces.get(pl.name);
            for (Map.Entry<Pos, BlockCell> e : p.grid.entrySet()) {
                int[] rp = rotateLocal(e.getKey().x, e.getKey().z, p.sx, p.sz, pl.rot);
                Pos wp = new Pos(pl.ox + rp[0], pl.oy + e.getKey().y, pl.oz + rp[1]);
                String id = e.getValue().state.id;
                world.put(wp, "minecraft:jigsaw".equals(id) ? "minecraft:air" : id);
                if ("minecraft:chest".equals(id)) {
                    chestPositions.add(wp);
                }
            }
        }
        assertEquals(7, chestPositions.size());

        // 2-block-tall player walkability BFS from outer_approach_gate entry (14, 5, -26)
        Pos start = new Pos(14, 5, -26);
        assertTrue(isStandable(world, start), "Outer approach gate entry (14,5,-26) must be standable");
        Set<Pos> walkable = new HashSet<>();
        ArrayDeque<Pos> wq = new ArrayDeque<>();
        walkable.add(start);
        wq.add(start);
        while (!wq.isEmpty()) {
            Pos c = wq.poll();
            for (int[] d : new int[][]{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}) {
                for (int dy : new int[]{0, 1, -1}) {
                    Pos nb = new Pos(c.x + d[0], c.y + dy, c.z + d[1]);
                    if (walkable.contains(nb) || !isStandable(world, nb)) {
                        continue;
                    }
                    // Stepping up requires extra headroom at current cell
                    if (dy == 1 && !PASSABLE_WALK_BLOCKS.contains(world.getOrDefault(new Pos(c.x, c.y + 2, c.z), "minecraft:air"))) {
                        continue;
                    }
                    walkable.add(nb);
                    wq.add(nb);
                }
            }
        }

        // Verify boss arena center is reachable on foot from outer gate!
        assertTrue(walkable.contains(new Pos(14, 5, 14)),
                "Boss arena center (14,5,14) must be walkable from outer_approach_gate!");
        // Verify ALL 7/7 loot chests are reachable within 2 blocks (player reach) from walkable positions!
        for (Pos ch : chestPositions) {
            boolean reached = false;
            for (int dx = -2; dx <= 2 && !reached; dx++) {
                for (int dy = -2; dy <= 1 && !reached; dy++) {
                    for (int dz = -2; dz <= 2 && !reached; dz++) {
                        if (walkable.contains(new Pos(ch.x + dx, ch.y + dy, ch.z + dz))) {
                            reached = true;
                        }
                    }
                }
            }
            assertTrue(reached, "Loot chest at assembled pos " + ch + " is not reachable by player!");
        }
    }

    @Test
    void worldgenStructurePoolsBiomeTagAndLootTableAreValidMc264NoBom() throws IOException {
        // 1. Structure JSON
        JsonObject st = parseJsonNoBom(dataRoot.resolve("worldgen/structure/" + STRUCTURE_ID + ".json"));
        assertEquals("minecraft:jigsaw", st.get("type").getAsString());
        assertEquals("#latexcraft:has_structure/" + STRUCTURE_ID, st.get("biomes").getAsString());
        assertEquals("latexcraft:" + STRUCTURE_ID + "/core_arena", st.get("start_pool").getAsString());
        assertEquals(2, st.get("size").getAsInt());
        assertEquals(80, st.get("max_distance_from_center").getAsInt());
        assertEquals("WORLD_SURFACE_WG", st.get("project_start_to_heightmap").getAsString());
        assertEquals("surface_structures", st.get("step").getAsString());
        assertEquals("ignore_waterlogging", st.get("liquid_settings").getAsString());
        JsonArray spawns = st.getAsJsonObject("spawn_overrides").getAsJsonObject("monster").getAsJsonArray("spawns");
        assertTrue(spawns.size() >= 3);
        for (JsonElement el : spawns) {
            JsonObject sp = el.getAsJsonObject();
            assertTrue(registeredEntityIds.contains(sp.get("type").getAsString()));
            assertTrue(sp.has("count"), "MC 26.4 spawn_overrides must use 'count'");
            assertFalse(sp.has("minCount") || sp.has("maxCount"), "Legacy minCount/maxCount forbidden");
        }

        // 2. Biome tag JSON
        JsonObject btag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/has_structure/" + STRUCTURE_ID + ".json"));
        Set<String> biomes = new HashSet<>();
        for (JsonElement el : btag.getAsJsonArray("values")) {
            biomes.add(el.getAsString());
        }
        assertEquals(
                Set.of("latexcraft:containment_citadel_grounds", "latexcraft:obsidian_spire_highlands"),
                biomes
        );

        // 3. All 6 Template Pools
        for (String piece : PIECE_NAMES) {
            JsonObject pool = parseJsonNoBom(
                    dataRoot.resolve("worldgen/template_pool/" + STRUCTURE_ID + "/" + piece + ".json"));
            assertEquals("minecraft:empty", pool.get("fallback").getAsString());
            JsonArray elems = pool.getAsJsonArray("elements");
            assertEquals(1, elems.size());
            JsonObject el = elems.get(0).getAsJsonObject().getAsJsonObject("element");
            assertEquals("minecraft:single_pool_element", el.get("element_type").getAsString());
            assertEquals("latexcraft:" + STRUCTURE_ID + "/" + piece, el.get("location").getAsString());
            assertEquals("rigid", el.get("projection").getAsString());
        }

        // 4. Chest Loot Table (MC 26.4 `modifier`, 0 dups per pool, 0 boss seeds, 100% valid items)
        Path ltPath = dataRoot.resolve("loot_table/chests/mega/" + STRUCTURE_ID + ".json");
        String ltRaw = readUtf8NoBom(ltPath);
        assertFalse(ltRaw.contains("latex_tree_seeds"), "Boss-exclusive latex_tree_seeds forbidden in chest loot");
        assertFalse(ltRaw.contains("latex_tree_sapling"), "Boss-exclusive latex_tree_sapling forbidden in chest loot");
        assertFalse(ltRaw.contains("latex_tree_fruit_block"), "Boss-exclusive latex_tree_fruit_block forbidden");
        assertFalse(ltRaw.contains("\"functions\"") || ltRaw.contains("\"function\""),
                "MC 26.4 loot tables must use singular 'modifier', not legacy 'functions'/'function'");
        JsonObject lt = JsonParser.parseString(ltRaw).getAsJsonObject();
        assertEquals("minecraft:chest", lt.get("type").getAsString());
        assertEquals(EXPECTED_LOOT_TABLE, lt.get("random_sequence").getAsString());
        JsonArray pools = lt.getAsJsonArray("pools");
        assertTrue(pools.size() >= 2, "Expected >=2 loot pools");
        for (JsonElement pe : pools) {
            Set<String> seenInPool = new HashSet<>();
            for (JsonElement ee : pe.getAsJsonObject().getAsJsonArray("entries")) {
                String itemId = ee.getAsJsonObject().get("name").getAsString();
                assertTrue(seenInPool.add(itemId), "Duplicate item in loot pool: " + itemId);
                if (itemId.startsWith("latexcraft:")) {
                    assertTrue(registeredItemIds.contains(itemId), "Unknown latexcraft loot item: " + itemId);
                } else {
                    assertTrue(VALID_MINECRAFT_ID.matcher(itemId).matches(), "Invalid vanilla item: " + itemId);
                }
            }
        }
    }

    private static boolean isStandable(Map<Pos, String> world, Pos p) {
        String feet = world.getOrDefault(p, "minecraft:air");
        String head = world.getOrDefault(new Pos(p.x, p.y + 1, p.z), "minecraft:air");
        String below = world.getOrDefault(new Pos(p.x, p.y - 1, p.z), "minecraft:air");
        boolean feetOk = PASSABLE_WALK_BLOCKS.contains(feet) || feet.endsWith("_stairs") || feet.endsWith("_slab");
        boolean headOk = PASSABLE_WALK_BLOCKS.contains(head);
        boolean supportOk = !PASSABLE_WALK_BLOCKS.contains(below)
                && !below.contains("liquid_")
                && !BAR_BLOCKS.contains(below);
        return feetOk && headOk && supportOk;
    }

    private static void assertNullMsg(Object o, String msg) {
        assertTrue(o == null, msg);
    }

    private static int[] rotateLocal(int x, int z, int sx, int sz, int rotCw) {
        return switch (rotCw) {
            case 0 -> new int[]{x, z};
            case 1 -> new int[]{sz - 1 - z, x};
            case 2 -> new int[]{sx - 1 - x, sz - 1 - z};
            case 3 -> new int[]{z, sx - 1 - x};
            default -> throw new IllegalArgumentException("rot=" + rotCw);
        };
    }

    private static String rotateFacing(String facing, int rotCw) {
        List<String> order = List.of("north", "east", "south", "west");
        return order.get((order.indexOf(facing) + rotCw) % 4);
    }

    private static String oppositeFacing(String facing) {
        return switch (facing) {
            case "north" -> "south";
            case "south" -> "north";
            case "east" -> "west";
            case "west" -> "east";
            default -> throw new IllegalArgumentException(facing);
        };
    }

    private static ParsedPiece parseNativeMc264Nbt(String name, Path path) throws IOException {
        byte[] gz = Files.readAllBytes(path);
        assertTrue(gz.length > 18 && gz[0] == 0x1F && gz[1] == (byte) 0x8B, name + ": invalid GZIP header");
        CompoundTag root = NbtIo.readCompressed(new ByteArrayInputStream(gz), NbtAccounter.unlimitedHeap());
        int dv = root.getIntOr("DataVersion", -1);
        ListTag sizeTag = root.getListOrEmpty("size");
        assertEquals(3, sizeTag.size(), name + ": invalid size list");
        int sx = sizeTag.getIntOr(0, 0);
        int sy = sizeTag.getIntOr(1, 0);
        int sz = sizeTag.getIntOr(2, 0);

        ListTag palTag = root.getListOrEmpty("palette");
        List<PaletteEntry> palette = new ArrayList<>(palTag.size());
        for (int i = 0; i < palTag.size(); i++) {
            CompoundTag pe = palTag.getCompoundOrEmpty(i);
            String id = pe.getStringOr("id", "");
            Map<String, String> props = new HashMap<>();
            CompoundTag propTag = pe.getCompoundOrEmpty("properties");
            for (String k : propTag.keySet()) {
                props.put(k, propTag.getStringOr(k, ""));
            }
            palette.add(new PaletteEntry(id, Map.copyOf(props)));
        }

        ListTag blocksTag = root.getListOrEmpty("blocks");
        Map<Pos, BlockCell> grid = new HashMap<>(blocksTag.size() * 2);
        for (int i = 0; i < blocksTag.size(); i++) {
            CompoundTag blk = blocksTag.getCompoundOrEmpty(i);
            ListTag posTag = blk.getListOrEmpty("pos");
            int x = posTag.getIntOr(0, -1);
            int y = posTag.getIntOr(1, -1);
            int z = posTag.getIntOr(2, -1);
            assertTrue(x >= 0 && x < sx && y >= 0 && y < sy && z >= 0 && z < sz,
                    name + ": block pos out of bounds");
            int stateIdx = blk.getIntOr("state", -1);
            assertTrue(stateIdx >= 0 && stateIdx < palette.size(), name + ": state index out of bounds");
            CompoundTag be = blk.contains("nbt") ? blk.getCompoundOrEmpty("nbt") : null;
            grid.put(new Pos(x, y, z), new BlockCell(palette.get(stateIdx), be));
        }

        ListTag entsTag = root.getListOrEmpty("entities");
        List<EntityEntry> entities = new ArrayList<>(entsTag.size());
        for (int i = 0; i < entsTag.size(); i++) {
            CompoundTag ent = entsTag.getCompoundOrEmpty(i);
            ListTag bp = ent.getListOrEmpty("blockPos");
            ListTag dp = ent.getListOrEmpty("pos");
            assertEquals(3, bp.size(), name + ": entity blockPos must have 3 ints");
            assertEquals(3, dp.size(), name + ": entity pos must have 3 doubles");
            Tag t0 = dp.get(0);
            assertEquals(Tag.TAG_DOUBLE, t0.getId(), name + ": entity pos must be TAG_Double");
            entities.add(new EntityEntry(
                    bp.getIntOr(0, 0), bp.getIntOr(1, 0), bp.getIntOr(2, 0),
                    dp.getDoubleOr(0, 0.0), dp.getDoubleOr(1, 0.0), dp.getDoubleOr(2, 0.0),
                    ent.getCompoundOrEmpty("nbt")
            ));
        }

        return new ParsedPiece(name, dv, sx, sy, sz, palette, grid, entities, root);
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
