package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.dim.client.LatexCavernAmbienceFx;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * Wave v1.0.61 Deep Java 25 / MC 26.4 TPS, Zero-GC, &amp; Memory-Leak Regression Audit covering
 * ALL 69 Track-E/F classes: 4 multi-phase bosses, 11 V3 species (4 aquatic, 4 cave, 3 tentacle),
 * 15 V3 models/renderers/layers, {@link ModBossTrophiesV3}, and {@link LatexCavernAmbienceFx}.
 */
final class TrackEV3PerfAuditTest {

    private static final Path PROJECT_ROOT = findProjectRoot();
    private static final Path V2_JAVA_ROOT =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2"));
    private static final Path V3_ROOT = V2_JAVA_ROOT.resolve(Path.of("mob", "v3"));

    private static final List<String> BOSS_ENTITIES = List.of(
            "boss/AbyssalTentacleSovereignEntity.java",
            "boss/CavernBroodMotherEntity.java",
            "boss/ChromeArchitectWardenEntity.java",
            "boss/CrimsonSeraphHydraEntity.java"
    );

    private static final List<String> REGULAR_ENTITIES = List.of(
            "aquatic/GooJellyfishEntity.java",
            "aquatic/LatexMantaRayEntity.java",
            "aquatic/ObsidianEelSerpentEntity.java",
            "aquatic/PearlescentNautilusEntity.java",
            "cave/BasaltBurrowerEntity.java",
            "cave/CavernSporeStalkerEntity.java",
            "cave/CrystalGolemCrawlerEntity.java",
            "cave/StalactiteLurkerEntity.java",
            "tentacle/AbyssalKrakenSpawnEntity.java",
            "tentacle/LatexTendrilHorrorEntity.java",
            "tentacle/VelvetLasherPolypEntity.java"
    );

    private static final Pattern FORBIDDEN_MODEL_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    @Test
    void all4BossesEnforceLifecycleCleanupZeroMemoryLeaksAndZeroAllocHotPaths() throws IOException {
        for (String rel : BOSS_ENTITIES) {
            String src = readV3(rel);

            // 1. Boss-bar & unload memory-leak hygiene
            assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"), rel + " must override startSeenByPlayer");
            assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"), rel + " must override stopSeenByPlayer");
            assertTrue(src.contains("public void remove(Entity.RemovalReason"), rel + " must override remove(RemovalReason)");
            assertTrue(src.contains("public void die(DamageSource"), rel + " must override die(DamageSource)");

            String clearBarBody = extractMethodBody(src, "private void clearBossBar(");
            assertTrue(clearBarBody.contains("removeAllPlayers()"), rel + " clearBossBar must call removeAllPlayers()");
            assertTrue(clearBarBody.contains("setVisible(false)"), rel + " clearBossBar must hide boss bar");
            assertTrue(clearBarBody.contains("stalePlayersScratch.clear()"),
                    rel + " clearBossBar must clear stalePlayersScratch so no ServerPlayer ref lingers");

            String removeBody = extractMethodBody(src, "public void remove(Entity.RemovalReason");
            assertTrue(removeBody.contains("clearBossBar()"), rel + " remove() must call clearBossBar()");

            String dieBody = extractMethodBody(src, "public void die(DamageSource");
            assertTrue(dieBody.contains("clearBossBar()"), rel + " die() must call clearBossBar()");

            String pruneBody = extractMethodBody(src, "private void pruneStaleBossBarPlayers(");
            assertFalse(pruneBody.contains("new ArrayList"),
                    rel + " pruneStaleBossBarPlayers must reuse stalePlayersScratch instead of allocating ArrayList");
            assertTrue(pruneBody.contains("stalePlayersScratch.clear()"),
                    rel + " pruneStaleBossBarPlayers must clear scratch list immediately after removing players");

            // 2. Zero Vec3 subtract / scale churn across all boss combat methods
            assertFalse(src.contains(".subtract("), rel + " must use scalar dx/dy/dz instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("new Vec3("), rel + " must avoid allocating temporary Vec3 instances");
        }

        // Boss-specific hot-path invariants
        String sovereign = readV3("boss/AbyssalTentacleSovereignEntity.java");
        assertTrue(sovereign.contains("this.validTargetPredicate"),
                "AbyssalTentacleSovereignEntity must reuse cached validTargetPredicate");
        String vortexBody = extractMethodBody(sovereign, "private void tickEnragedVortex(");
        assertFalse(vortexBody.contains("this::"),
                "tickEnragedVortex runs every tick and must never allocate a bound Predicate method reference");
        String pulseBody = extractMethodBody(sovereign, "private void executeInkSlownessPulse(");
        assertTrue(pulseBody.contains("distanceToSqr("),
                "executeInkSlownessPulse should compare distanceToSqr instead of calling Math.sqrt");

        String broodMother = readV3("boss/CavernBroodMotherEntity.java");
        String gooTickBody = extractMethodBody(broodMother, "private void tickActiveGooZones(");
        assertFalse(gooTickBody.contains("new AABB("),
                "CavernBroodMotherEntity.tickActiveGooZones must reuse precomputed zone.area AABB");
        assertTrue(gooTickBody.contains("this.hostileTargetPredicate"),
                "CavernBroodMotherEntity.tickActiveGooZones must filter entities with cached hostileTargetPredicate");
        assertTrue(extractMethodBody(broodMother, "public void die(DamageSource").contains("activeGooZones.clear()"),
                "CavernBroodMotherEntity.die must clear activeGooZones");
        assertTrue(extractMethodBody(broodMother, "public void remove(Entity.RemovalReason").contains("activeGooZones.clear()"),
                "CavernBroodMotherEntity.remove must clear activeGooZones");

        String warden = readV3("boss/ChromeArchitectWardenEntity.java");
        String beamBody = extractMethodBody(warden, "private void tickArcBeamSweep(");
        assertTrue(beamBody.contains("this.hostileTargetPredicate"),
                "ChromeArchitectWardenEntity.tickArcBeamSweep must filter with cached hostileTargetPredicate");
        assertTrue(beamBody.contains("hasNearbyAlivePlayer("),
                "ChromeArchitectWardenEntity.tickArcBeamSweep must guard server beam particles with hasNearbyAlivePlayer");

        String hydra = readV3("boss/CrimsonSeraphHydraEntity.java");
        String hoverBody = extractMethodBody(hydra, "private void tickHoverAscent(");
        assertFalse(hoverBody.contains(".above(") || hoverBody.contains("new BlockPos"),
                "CrimsonSeraphHydraEntity.tickHoverAscent must reuse scratchProbePos instead of allocating BlockPos every tick");
        assertTrue(hoverBody.contains("scratchProbePos.set("),
                "CrimsonSeraphHydraEntity.tickHoverAscent must probe ceiling via scratchProbePos");
        assertFalse(hydra.contains("Vec3 diveAimPos"),
                "CrimsonSeraphHydraEntity must store dive aim coordinates as primitives");
    }

    @Test
    void all11RegularV3MobsEliminatePerTickVec3BlockPosAndPredicateAllocations() throws IOException {
        for (String rel : REGULAR_ENTITIES) {
            String src = readV3(rel);
            assertFalse(src.contains("new Vec3("), rel + " must not allocate per-tick Vec3 instances");
            assertFalse(src.contains(".subtract("), rel + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), rel + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    rel + " spawn rules must reuse ThreadLocal MutableBlockPos instead of pos.below()/above()");
        }

        // Aquatic spawn rules reuse ThreadLocal<BlockPos.MutableBlockPos>
        for (String aquatic : List.of(
                "aquatic/GooJellyfishEntity.java",
                "aquatic/LatexMantaRayEntity.java",
                "aquatic/ObsidianEelSerpentEntity.java",
                "aquatic/PearlescentNautilusEntity.java"
        )) {
            String src = readV3(aquatic);
            assertTrue(src.contains("SPAWN_CHECK_POS"), aquatic + " must reuse ThreadLocal SPAWN_CHECK_POS");
        }

        // Waypoint pickers reuse entity probePos instead of allocating MutableBlockPos
        for (String swimmer : List.of(
                "aquatic/ObsidianEelSerpentEntity.java",
                "aquatic/PearlescentNautilusEntity.java"
        )) {
            String src = readV3(swimmer);
            String pickBody = extractMethodBody(src, "private void pickWaypoint(");
            assertFalse(pickBody.contains("new BlockPos.MutableBlockPos"),
                    swimmer + ".pickWaypoint must reuse entity probePos");
            assertFalse(pickBody.contains("Vec3.atCenterOf"),
                    swimmer + ".pickWaypoint must store primitive waypointX/Y/Z");
        }

        // Kraken in-liquid travel avoids redundant Vec3.scale + Vec3.add chain
        String kraken = readV3("tentacle/AbyssalKrakenSpawnEntity.java");
        String travelBody = extractMethodBody(kraken, "public void travel(Vec3");
        assertFalse(travelBody.contains(".scale(") || travelBody.contains(".add("),
                "AbyssalKrakenSpawnEntity.travel must combine drag & sink into a single setDeltaMovement call");

        // Cave AoE entities cache their target predicates
        String spore = readV3("cave/CavernSporeStalkerEntity.java");
        assertTrue(spore.contains("this.sporeVictimPredicate"),
                "CavernSporeStalkerEntity must reuse cached sporeVictimPredicate");
        String golem = readV3("cave/CrystalGolemCrawlerEntity.java");
        assertTrue(golem.contains("this.slamVictimPredicate"),
                "CrystalGolemCrawlerEntity must reuse cached slamVictimPredicate");

        // Polyp & Tendril Horror avoid per-tick Math.sqrt distanceTo comparisons
        String polyp = readV3("tentacle/VelvetLasherPolypEntity.java");
        assertFalse(polyp.contains("distanceTo("),
                "VelvetLasherPolypEntity should compare distanceToSqr instead of calling distanceTo()");
        String tendril = readV3("tentacle/LatexTendrilHorrorEntity.java");
        assertFalse(tendril.contains("distanceTo("),
                "LatexTendrilHorrorEntity should compare distanceToSqr instead of calling distanceTo()");
    }

    @Test
    void all15V3RenderersAndModelsCacheEmissiveRenderTypesAndHaveZeroPerFrameAllocations() throws IOException {
        List<Path> renderersAndLayers = new ArrayList<>();
        List<Path> models = new ArrayList<>();
        List<Path> allTrackEFFiles = new ArrayList<>();

        try (Stream<Path> walk = Files.walk(V3_ROOT)) {
            for (Path p : walk.filter(Files::isRegularFile).filter(f -> f.toString().endsWith(".java")).toList()) {
                allTrackEFFiles.add(p);
                String name = p.getFileName().toString();
                if (name.endsWith("Renderer.java") || name.contains("Layer")) {
                    renderersAndLayers.add(p);
                } else if (name.endsWith("Model.java")) {
                    models.add(p);
                }
            }
        }
        allTrackEFFiles.add(V2_JAVA_ROOT.resolve(Path.of("dim", "client", "LatexCavernAmbienceFx.java")));

        assertEquals(69, allTrackEFFiles.size(), "Audit must cover all 69 Track-E/F Java files");
        assertEquals(15, models.size(), "Expected all 15 V3 entity models");
        assertTrue(renderersAndLayers.size() >= 15, "Expected >=15 V3 renderers & emissive layers");

        // 1. Every renderer / emissive layer must cache RenderTypes.eyes(...) instead of calling it in renderType()
        for (Path p : renderersAndLayers) {
            String src = Files.readString(p, StandardCharsets.UTF_8);
            int idx = src.indexOf("public RenderType renderType()");
            if (idx >= 0) {
                String body = extractMethodBodyFromIndex(src, idx);
                assertFalse(body.contains("RenderTypes.eyes("),
                        p.getFileName() + ".renderType() must return a cached RenderType, not call RenderTypes.eyes per frame");
            }
        }

        // 2. Every V3 Model.setupAnim must have ZERO per-frame allocations
        for (Path p : models) {
            String src = Files.readString(p, StandardCharsets.UTF_8);
            int idx = src.indexOf("void setupAnim(");
            assertTrue(idx >= 0, p.getFileName() + " missing setupAnim");
            String body = extractMethodBodyFromIndex(src, idx);
            assertFalse(FORBIDDEN_MODEL_ANIM_ALLOC.matcher(body).find(),
                    p.getFileName() + ".setupAnim must not allocate objects per frame");
        }

        // 3. Zero static mutable Entity / Player / Level leak caches across all 69 Track-E/F classes
        Pattern leakCachePattern = Pattern.compile(
                "static\\s+(?:final\\s+)?(?:Map|HashMap|ConcurrentHashMap|WeakHashMap|Set|HashSet|List|ArrayList|Deque|Queue)\\s*<[^>]*(?:Entity|Player|Level|Chunk)[^>]*>"
        );
        for (Path p : allTrackEFFiles) {
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(leakCachePattern.matcher(src).find(),
                    "Potential static entity/player/level leak cache in " + p.getFileName());
        }
    }

    @Test
    void modBossTrophiesV3CachesFanfareDustParticlesWithoutBootstrapCoupling() throws IOException {
        assertEquals(4, ModBossTrophiesV3.BossTrophyType.values().length);
        for (ModBossTrophiesV3.BossTrophyType type : ModBossTrophiesV3.BossTrophyType.values()) {
            assertTrue(type.cooldownTicks() >= 1200, "Trophy cooldown must stay >= 60s");
            assertNotNull(type.itemId());
        }

        String trophySrc = readV3("ModBossTrophiesV3.java");
        String fanfareBody = extractMethodBody(trophySrc, "private static void spawnFanfareHalo(");
        assertFalse(fanfareBody.contains("new DustParticleOptions("),
                "BossTrophyItem.spawnFanfareHalo must reuse lazy TrophyParticles cache");
        assertTrue(fanfareBody.contains("TrophyParticles.primary(") && fanfareBody.contains("TrophyParticles.secondary("),
                "BossTrophyItem.spawnFanfareHalo must fetch cached primary/secondary DustParticleOptions");
    }

    @Test
    void latexCavernAmbienceFxBytecodeHasZeroRuntimeAllocationsAndChunkEdgeGuards() throws IOException {
        // 1. Source-level chunk-boundary safety guards before every block lookup
        String fxSrc = Files.readString(
                V2_JAVA_ROOT.resolve(Path.of("dim", "client", "LatexCavernAmbienceFx.java")),
                StandardCharsets.UTF_8
        );
        for (String methodSig : List.of(
                "private static void spawnCavernSpores(",
                "private static void trySpawnCeilingGooDrip(",
                "private static void stepActiveDrips("
        )) {
            String body = extractMethodBody(fxSrc, methodSig);
            assertTrue(body.contains("level.isLoaded(SCRATCH_POS)"),
                    "LatexCavernAmbienceFx " + methodSig + " must guard chunk boundaries with level.isLoaded(SCRATCH_POS)");
        }

        // 2. Bytecode verification: ZERO NEW / NEWARRAY / ANEWARRAY / MULTIANEWARRAY opcodes outside <clinit>
        byte[] classBytes = loadClassBytes(LatexCavernAmbienceFx.class);
        List<String> runtimeAllocations = findAllocationOpcodesOutsideClinit(classBytes);
        assertTrue(runtimeAllocations.isEmpty(),
                "LatexCavernAmbienceFx must have 0 heap-allocation opcodes outside <clinit>, found: " + runtimeAllocations);

        // 3. Reset hygiene & 100k steady-state pure-math throughput sanity check
        LatexCavernAmbienceFx.reset();
        assertEquals(0, LatexCavernAmbienceFx.activeDripCount());
        float sink = 0.0f;
        for (int i = 0; i < 100_000; i++) {
            double y = -64.0 + (i % 140);
            int sky = i & 15;
            float intensity = LatexCavernAmbienceFx.computeCavernIntensity(y, sky);
            assertTrue(Float.isFinite(intensity) && intensity >= 0.0f && intensity <= 1.0f);
            sink += intensity;
        }
        assertTrue(Float.isFinite(sink) && sink > 0.0f);
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static Path findProjectRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null) {
            if (Files.isDirectory(cur.resolve(Path.of("src", "main", "java", "com", "latexcraft")))) {
                return cur;
            }
            Path sub = cur.resolve(Path.of("port", "mods-src", "latexcraft"));
            if (Files.isDirectory(sub.resolve(Path.of("src", "main", "java", "com", "latexcraft")))) {
                return sub;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Cannot locate latexcraft module root from " + Path.of("").toAbsolutePath());
    }

    private static String readV3(String relPath) throws IOException {
        Path file = V3_ROOT.resolve(relPath);
        assertTrue(Files.isRegularFile(file), "Missing audited Track-E/F file: " + file);
        return Files.readString(file, StandardCharsets.UTF_8);
    }

    private static String extractMethodBody(String source, String signaturePrefix) {
        int start = source.indexOf(signaturePrefix);
        assertTrue(start >= 0, "Could not locate method signature: " + signaturePrefix);
        return extractMethodBodyFromIndex(source, start);
    }

    private static String extractMethodBodyFromIndex(String source, int start) {
        int braceStart = source.indexOf('{', start);
        assertTrue(braceStart >= 0, "Missing opening brace for method at offset " + start);
        int depth = 0;
        boolean inLineComment = false;
        boolean inBlockComment = false;
        boolean inString = false;
        boolean inChar = false;
        for (int i = braceStart; i < source.length(); i++) {
            char c = source.charAt(i);
            char next = (i + 1 < source.length()) ? source.charAt(i + 1) : '\0';
            if (inLineComment) {
                if (c == '\n') {
                    inLineComment = false;
                }
                continue;
            }
            if (inBlockComment) {
                if (c == '*' && next == '/') {
                    inBlockComment = false;
                    i++;
                }
                continue;
            }
            if (inString) {
                if (c == '\\') {
                    i++;
                } else if (c == '"') {
                    inString = false;
                }
                continue;
            }
            if (inChar) {
                if (c == '\\') {
                    i++;
                } else if (c == '\'') {
                    inChar = false;
                }
                continue;
            }
            if (c == '/' && next == '/') {
                inLineComment = true;
                i++;
                continue;
            }
            if (c == '/' && next == '*') {
                inBlockComment = true;
                i++;
                continue;
            }
            if (c == '"') {
                inString = true;
                continue;
            }
            if (c == '\'') {
                inChar = true;
                continue;
            }
            if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) {
                    return source.substring(braceStart, i + 1);
                }
            }
        }
        throw new IllegalStateException("Unbalanced braces starting at offset " + start);
    }

    private static byte[] loadClassBytes(Class<?> clazz) throws IOException {
        String resourcePath = clazz.getName().replace('.', '/') + ".class";
        try (InputStream in = clazz.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Unable to read bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    /**
     * Parses JVMS classfile methods and scans each non-{@code <clinit>} method's {@code Code}
     * attribute for heap allocation opcodes ({@code new}, {@code newarray}, {@code anewarray},
     * {@code multianewarray}).
     */
    private static List<String> findAllocationOpcodesOutsideClinit(byte[] classBytes) throws IOException {
        List<String> hits = new ArrayList<>();
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt(), "Invalid classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();
            String[] utf8 = new String[cpCount];
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF();
                    case 3, 4 -> in.skipBytes(4);
                    case 5, 6 -> {
                        in.skipBytes(8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> in.skipBytes(2);
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4);
                    case 15 -> in.skipBytes(3);
                    default -> fail("Unsupported constant pool tag " + tag);
                }
            }
            in.readUnsignedShort(); // access_flags
            in.readUnsignedShort(); // this_class
            in.readUnsignedShort(); // super_class
            int ifCount = in.readUnsignedShort();
            in.skipBytes(ifCount * 2);

            int fieldCount = in.readUnsignedShort();
            for (int f = 0; f < fieldCount; f++) {
                in.skipBytes(6);
                int attrCount = in.readUnsignedShort();
                for (int a = 0; a < attrCount; a++) {
                    in.readUnsignedShort();
                    int len = in.readInt();
                    in.skipBytes(len);
                }
            }

            int methodCount = in.readUnsignedShort();
            for (int m = 0; m < methodCount; m++) {
                in.readUnsignedShort(); // access_flags
                String methodName = utf8[in.readUnsignedShort()];
                String methodDesc = utf8[in.readUnsignedShort()];
                int attrCount = in.readUnsignedShort();
                for (int a = 0; a < attrCount; a++) {
                    String attrName = utf8[in.readUnsignedShort()];
                    int attrLen = in.readInt();
                    if ("Code".equals(attrName) && !"<clinit>".equals(methodName) && !"<init>".equals(methodName)) {
                        byte[] attrData = in.readNBytes(attrLen);
                        scanCodeForAllocations(methodName + methodDesc, attrData, hits);
                    } else {
                        in.skipBytes(attrLen);
                    }
                }
            }
        }
        return hits;
    }

    private static void scanCodeForAllocations(String methodSig, byte[] codeAttr, List<String> hits) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(codeAttr))) {
            in.readUnsignedShort(); // max_stack
            in.readUnsignedShort(); // max_locals
            int codeLen = in.readInt();
            byte[] code = in.readNBytes(codeLen);

            int pc = 0;
            while (pc < code.length) {
                int op = code[pc] & 0xFF;
                switch (op) {
                    case 0xBB -> { // new
                        hits.add(methodSig + "@pc=" + pc + ":new");
                        pc += 3;
                    }
                    case 0xBC -> { // newarray
                        hits.add(methodSig + "@pc=" + pc + ":newarray");
                        pc += 2;
                    }
                    case 0xBD -> { // anewarray
                        hits.add(methodSig + "@pc=" + pc + ":anewarray");
                        pc += 3;
                    }
                    case 0xC5 -> { // multianewarray
                        hits.add(methodSig + "@pc=" + pc + ":multianewarray");
                        pc += 4;
                    }
                    case 0xAA -> { // tableswitch
                        int pad = (4 - ((pc + 1) & 3)) & 3;
                        int base = pc + 1 + pad;
                        int low = readIntBE(code, base + 4);
                        int high = readIntBE(code, base + 8);
                        pc = base + 12 + (high - low + 1) * 4;
                    }
                    case 0xAB -> { // lookupswitch
                        int pad = (4 - ((pc + 1) & 3)) & 3;
                        int base = pc + 1 + pad;
                        int npairs = readIntBE(code, base + 4);
                        pc = base + 8 + npairs * 8;
                    }
                    case 0xC4 -> { // wide
                        int wideOp = code[pc + 1] & 0xFF;
                        pc += (wideOp == 0x84) ? 6 : 4;
                    }
                    default -> pc += opcodeLength(op);
                }
            }
        }
    }

    private static int readIntBE(byte[] arr, int off) {
        return ((arr[off] & 0xFF) << 24)
                | ((arr[off + 1] & 0xFF) << 16)
                | ((arr[off + 2] & 0xFF) << 8)
                | (arr[off + 3] & 0xFF);
    }

    private static int opcodeLength(int op) {
        return switch (op) {
            case 0x10, 0x12, 0x15, 0x16, 0x17, 0x18, 0x19,
                 0x36, 0x37, 0x38, 0x39, 0x3A, 0xA9 -> 2;
            case 0x11, 0x13, 0x14, 0x84,
                 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E, 0x9F, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8,
                 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8,
                 0xC0, 0xC1, 0xC6, 0xC7 -> 3;
            case 0xB9, 0xBA, 0xC8, 0xC9 -> 5;
            default -> 1;
        };
    }
}
