package com.oalgocraft.client.skills;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.BridgeMeta;
import com.oalgocraft.client.skills.model.CanvasBounds;
import com.oalgocraft.client.skills.model.CanvasConfig;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.ConstellationMetaLoader;
import com.oalgocraft.client.skills.model.EdgeMeta;
import com.oalgocraft.client.skills.model.MockPuffishUiAdapter;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillTier;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import java.io.IOException;
import java.io.InputStream;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

final class ConstellationMetaLoaderTest {

    static final String FIXTURE_RESOURCE = "/com/oalgocraft/client/skills/constellation_meta.json";

    static String readFixtureJson() throws IOException {
        try (InputStream in = ConstellationMetaLoaderTest.class.getResourceAsStream(FIXTURE_RESOURCE)) {
            assertNotNull(in, "Embedded W10 constellation_meta.json fixture must exist at " + FIXTURE_RESOURCE);
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    static ConstellationMeta loadFixtureMeta() throws IOException {
        ConstellationMeta meta = ConstellationMetaLoader.parse(readFixtureJson());
        assertFalse(meta.isEmpty(), "Parsed W10 fixture must not be empty");
        return meta;
    }

    @Test
    void parsesRealW10ConstellationMetaFromClasspathAndDisk(@TempDir Path tempDir) throws IOException {
        String rawJson = readFixtureJson();
        ConstellationMeta parsed = ConstellationMetaLoader.parse(rawJson);

        Path diskFile = tempDir.resolve("constellation_meta.json");
        Files.writeString(diskFile, rawJson, StandardCharsets.UTF_8);
        ConstellationMeta fromDisk = ConstellationMetaLoader.loadFromPath(diskFile);

        assertW10Contract(parsed);
        assertW10Contract(fromDisk);
        assertEquals(parsed.nodeCount(), fromDisk.nodeCount());
        assertEquals(parsed.edgeCount(), fromDisk.edgeCount());
        assertEquals(parsed.bounds(), fromDisk.bounds());

        // When merged with W10 config in the pack root, also verify the live config file if present.
        Path relativePackConfig = Path.of("..", "..", "..", "config", "puffish_skills",
                "categories", "classes", "constellation_meta.json").normalize();
        if (Files.isRegularFile(relativePackConfig)) {
            assertW10Contract(ConstellationMetaLoader.loadFromPath(relativePackConfig));
        }
    }

    private static void assertW10Contract(ConstellationMeta meta) {
        assertFalse(meta.isEmpty());
        assertEquals(1, meta.schemaVersion());
        assertEquals("puffish_skills:classes", meta.categoryId());

        // Exact W10 structural cardinalities.
        assertEquals(151, meta.nodeCount(), "Expected 151 constellation nodes");
        assertEquals(151, meta.nodeList().size());
        assertEquals(198, meta.edgeCount(), "Expected 198 constellation edges");
        assertEquals(10, meta.branchCount(), "Expected 10 skill branches");
        assertEquals(10, meta.bridgeCount(), "Expected 10 outer star-ring bridges");

        // Exact bounds & canvas configuration.
        CanvasBounds bounds = meta.bounds();
        assertEquals(-480, bounds.minX());
        assertEquals(476, bounds.maxX());
        assertEquals(-473, bounds.minY());
        assertEquals(470, bounds.maxY());
        assertEquals(956, bounds.width());
        assertEquals(943, bounds.height());
        assertFalse(bounds.isEmpty());

        CanvasConfig canvas = meta.canvas();
        assertEquals(0, canvas.centerX());
        assertEquals(0, canvas.centerY());
        assertEquals(List.of(108, 250, 392, 480), canvas.astrolabeRings());
        assertEquals(392, canvas.bridgeRingRadius());
        assertEquals(0.65f, canvas.defaultZoom(), 1e-4f);
        assertEquals(0.35f, canvas.minZoom(), 1e-4f);
        assertEquals(2.0f, canvas.maxZoom(), 1e-4f);
        assertEquals(0x12192E, canvas.bgPalette().skyCenterRgb());
        assertEquals(0x080B14, canvas.bgPalette().skyEdgeRgb());
        assertEquals(0xFFE8A3, canvas.bgPalette().nexusGoldRgb());
        assertEquals(0xE8F0FF, canvas.bgPalette().bridgeStarlightRgb());

        // Origin nexus invariants.
        NodeMeta nexus = meta.node("origin_nexus").orElseThrow();
        assertEquals(SkillTier.NEXUS, nexus.tier());
        assertEquals(0, nexus.x());
        assertEquals(0, nexus.y());
        assertEquals(0, nexus.cost());
        assertEquals(0, nexus.depth());
        assertTrue(nexus.isNexus());
        assertEquals(10, meta.neighbors("origin_nexus").size(), "Origin nexus must connect to all 10 branches");

        // Tier breakdown: 1 nexus, 80 minor, 40 notable, 10 bridge, 20 keystone.
        Map<SkillTier, Integer> tierCounts = new EnumMap<>(SkillTier.class);
        for (NodeMeta node : meta.nodeList()) {
            tierCounts.merge(node.tier(), 1, Integer::sum);
            assertTrue(node.x() >= bounds.minX() && node.x() <= bounds.maxX(),
                    "Node X out of declared bounds: " + node.id());
            assertTrue(node.y() >= bounds.minY() && node.y() <= bounds.maxY(),
                    "Node Y out of declared bounds: " + node.id());
            assertFalse(node.icon().isBlank(), "Node must specify an icon texture path: " + node.id());
        }
        assertEquals(1, tierCounts.get(SkillTier.NEXUS));
        assertEquals(80, tierCounts.get(SkillTier.MINOR));
        assertEquals(40, tierCounts.get(SkillTier.NOTABLE));
        assertEquals(10, tierCounts.get(SkillTier.BRIDGE));
        assertEquals(20, tierCounts.get(SkillTier.KEYSTONE));

        // 5 combat + 5 industry branches, 14 nodes each, valid entry & keystone references.
        assertEquals(5, meta.branchesInGroup("combat").size());
        assertEquals(5, meta.branchesInGroup("industry").size());
        for (BranchMeta branch : meta.branches()) {
            assertEquals(14, meta.branchNodeCount(branch.id()),
                    "Each branch must have 14 nodes: " + branch.id());
            assertTrue(meta.node(branch.entryNodeId()).isPresent(),
                    "Missing entry node for branch " + branch.id());
            assertEquals(2, branch.keystoneNodeIds().size(),
                    "Each branch must have 2 keystones: " + branch.id());
            for (String ks : branch.keystoneNodeIds()) {
                assertEquals(SkillTier.KEYSTONE, meta.node(ks).orElseThrow().tier());
            }
            assertEquals(16, meta.nodesForBranchIncludingBridges(branch.id()).size(),
                    "Branch + 2 adjacent bridges must total 16 nodes: " + branch.id());
            assertTrue(Double.isFinite(meta.branchCenterX(branch.id())));
            assertTrue(Double.isFinite(meta.branchCenterY(branch.id())));
        }

        // 10 bridges all backed by nodes & valid anchors.
        for (BridgeMeta bridge : meta.bridges()) {
            NodeMeta bridgeNode = meta.node(bridge.id()).orElseThrow();
            assertTrue(bridgeNode.isBridge());
            assertTrue(meta.branch(bridge.branchA()).isPresent());
            assertTrue(meta.branch(bridge.branchB()).isPresent());
            assertTrue(meta.node(bridge.anchorANodeId()).isPresent());
            assertTrue(meta.node(bridge.anchorBNodeId()).isPresent());
            assertTrue(bridge.connectsBranch(bridge.branchA()));
            assertTrue(bridge.connectsBranch(bridge.branchB()));
        }

        // Edge referential integrity & style breakdown (10 nexus_ray + 20 bridge_ring + 168 constellation = 198).
        Map<String, Integer> edgeStyles = new HashMap<>();
        for (EdgeMeta edge : meta.edges()) {
            assertTrue(meta.node(edge.from()).isPresent(), "Dangling edge from: " + edge.from());
            assertTrue(meta.node(edge.to()).isPresent(), "Dangling edge to: " + edge.to());
            edgeStyles.merge(edge.style(), 1, Integer::sum);
        }
        assertEquals(10, edgeStyles.get(EdgeMeta.STYLE_NEXUS_RAY));
        assertEquals(20, edgeStyles.get(EdgeMeta.STYLE_BRIDGE_RING));
        assertEquals(168, edgeStyles.get(EdgeMeta.STYLE_CONSTELLATION));
    }

    @Test
    void missingCorruptAndUnsupportedSchemaDegradeGracefully(@TempDir Path tempDir) throws IOException {
        // Missing files, null paths, and directories never throw.
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.loadFromPath(null));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.loadFromPath(tempDir.resolve("missing.json")));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.loadFromPath(tempDir));

        // Null / blank / malformed / wrong-type / unsupported-schema strings.
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse((String) null));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse("   "));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse((Reader) null));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse("{not valid json"));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse("[]"));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse("\"string\""));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse(
                "{\"schema_version\": 99, \"nodes\": {\"origin_nexus\": {\"tier\": \"nexus\"}}}"));
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.parse(
                "{\"schema_version\": 1, \"nodes\": {}}"));

        // Corrupt file on disk also returns EMPTY without throwing.
        Path corrupt = tempDir.resolve("corrupt.json");
        Files.writeString(corrupt, "{ \"schema_version\": 1, \"nodes\": [broken", StandardCharsets.UTF_8);
        assertSame(ConstellationMeta.EMPTY, ConstellationMetaLoader.loadFromPath(corrupt));

        // Minimal valid JSON without explicit canvas computes bounds from nodes automatically.
        ConstellationMeta minimal = ConstellationMetaLoader.parse("""
                {
                  "schema_version": 1,
                  "nodes": {
                    "origin_nexus": { "branch": "nexus", "tier": "nexus", "x": -10, "y": 5 },
                    "vanguard_t1_pommel": { "branch": "vanguard", "tier": "minor", "x": 40, "y": -25 }
                  }
                }
                """);
        assertFalse(minimal.isEmpty());
        assertEquals(2, minimal.nodeCount());
        assertEquals(new CanvasBounds(-10, 40, -25, 5), minimal.bounds());

        // Hex RGB parser tolerance.
        assertEquals(0xE08E45, ConstellationMetaLoader.parseHexRgb("#E08E45", 0x112233));
        assertEquals(0xE08E45, ConstellationMetaLoader.parseHexRgb("e08e45", 0x112233));
        assertEquals(0xE08E45, ConstellationMetaLoader.parseHexRgb("0xE08E45", 0x112233));
        assertEquals(0xE08E45, ConstellationMetaLoader.parseHexRgb("#FFE08E45", 0x112233));
        assertEquals(0x112233, ConstellationMetaLoader.parseHexRgb("not-a-color", 0x112233));
        assertEquals(0x112233, ConstellationMetaLoader.parseHexRgb("", 0x112233));

        // Cache clear & headless load fallback never throw.
        ConstellationMetaLoader.clearCache();
        assertNotNull(ConstellationMetaLoader.load());
    }

    @Test
    void mockAdapterVerifiesZeroLockoutMultiBranchUnlocksAndReset() throws IOException {
        ConstellationMeta meta = loadFixtureMeta();
        MockPuffishUiAdapter adapter = MockPuffishUiAdapter.fresh(meta, 10)
                .withExcludedNodes(Set.of("bridge_scholar_arcanist"));

        SkillsStateSnapshot initial = adapter.readSnapshot(meta);
        assertEquals(SkillNodeState.AFFORDABLE, initial.stateOf("origin_nexus"));
        assertEquals(SkillNodeState.LOCKED, initial.stateOf("vanguard_t1_pommel"));
        assertEquals(SkillNodeState.EXCLUDED, initial.stateOf("bridge_scholar_arcanist"));
        assertTrue(initial.isModMissing("bridge_scholar_arcanist"));
        assertFalse(initial.canReset());

        // Unlock origin_nexus (free, 0 points) -> all 10 branch entry nodes open simultaneously!
        assertTrue(adapter.requestUnlock("origin_nexus"));
        SkillsStateSnapshot afterNexus = adapter.readSnapshot(meta);
        assertEquals(10, afterNexus.pointsAvailable());
        assertEquals(0, afterNexus.spentPoints());
        for (BranchMeta branch : meta.branches()) {
            assertEquals(SkillNodeState.AFFORDABLE, afterNexus.stateOf(branch.entryNodeId()),
                    "All 10 branch entries must be simultaneously affordable after origin_nexus: " + branch.id());
        }

        // Unlock BOTH Combat (vanguard) and Industry (engineer) entries -> zero lockout!
        assertTrue(adapter.requestUnlock("vanguard_t1_pommel"));
        assertTrue(adapter.requestUnlock("engineer_t1_drive_axle"));
        assertFalse(adapter.requestUnlock("bridge_scholar_arcanist"), "Excluded mod-missing bridge must not unlock");

        SkillsStateSnapshot multiBranch = adapter.readSnapshot(meta);
        assertTrue(multiBranch.isUnlocked("origin_nexus"));
        assertTrue(multiBranch.isUnlocked("vanguard_t1_pommel"));
        assertTrue(multiBranch.isUnlocked("engineer_t1_drive_axle"));
        assertEquals(2, multiBranch.spentPoints());
        assertEquals(8, multiBranch.pointsAvailable());
        assertEquals(1, multiBranch.branchUnlockedCount("vanguard"));
        assertEquals(1, multiBranch.branchUnlockedCount("engineer"));
        assertEquals(3, multiBranch.totalUnlockedCount());
        assertTrue(multiBranch.canReset());

        // Reset restores points & clears unlocks cleanly.
        assertTrue(adapter.requestReset());
        SkillsStateSnapshot afterReset = adapter.readSnapshot(meta);
        assertEquals(0, afterReset.spentPoints());
        assertEquals(10, afterReset.pointsAvailable());
        assertEquals(0, afterReset.totalUnlockedCount());
        assertEquals(SkillNodeState.AFFORDABLE, afterReset.stateOf("origin_nexus"));
    }
}
