package com.latexcraft.v2.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.LabFurnitureBlock.BossHoloPreset;
import com.latexcraft.v2.decor.LabFurnitureBlock.BubbleIntensity;
import com.latexcraft.v2.decor.LabFurnitureBlock.InteractionMode;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.62 Track L verification suite locking in:
 * <ol>
 *   <li>{@link DecorSeatEntity} geometry, safe dismount candidates, non-persistence, immediate
 *       auto-discard lifecycle, and client-isolated {@code .client.DecorSeatRenderer}.</li>
 *   <li>Interactive {@link LabFurnitureBlock} upgrades: sittable {@code velvet_lounge_sofa} &amp;
 *       {@code obsidian_sovereign_throne}, 4-Boss cycling {@code latex_holo_projector}, and
 *       3-tier bubble toggling {@code bubbling_specimen_tube}.</li>
 *   <li>All 4 sculpted 3D Statues &amp; Banners in {@link ModInteractiveDecorV4}
 *       ({@code velvet_banner_pillar}, {@code chrome_eagle_banner},
 *       {@code abyssal_tentacle_fountain}, {@code crystal_resonance_bell}):
 *       {@link SimpleWaterloggedBlock}, zero 3D AABB/coplanar Z-fighting, Studio LabPBR 1.3 with
 *       ZERO transparent-pixel emissive leaks, MC 26.4 assets/loot/recipes, and 18-key EN/IT
 *       localization fragment parity.</li>
 * </ol>
 */
class InteractiveDecorV4Test {

    private static final List<String> EXPECTED_4_IDS = List.of(
            "velvet_banner_pillar",
            "chrome_eagle_banner",
            "abyssal_tentacle_fountain",
            "crystal_resonance_bell"
    );

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
    );

    private static Path moduleRoot;
    private static Path mainRes;
    private static Path testRes;
    private static Path decorJavaDir;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isRegularFile(cur.resolve("build.gradle"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        mainRes = moduleRoot.resolve(Path.of("src", "main", "resources"));
        testRes = moduleRoot.resolve(Path.of("src", "test", "resources"));
        decorJavaDir = moduleRoot.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2", "decor"));
    }

    @Test
    void decorSeatMathLifecycleAndClientIsolationAreSound() throws IOException {
        // Horizontal facing normalization & yaw mapping
        assertEquals(Direction.NORTH, DecorSeatEntity.normalizeHorizontal(null));
        assertEquals(Direction.NORTH, DecorSeatEntity.normalizeHorizontal(Direction.UP));
        assertEquals(180.0F, DecorSeatEntity.facingToYawDeg(Direction.NORTH));
        assertEquals(0.0F, DecorSeatEntity.facingToYawDeg(Direction.SOUTH));
        assertEquals(-90.0F, DecorSeatEntity.facingToYawDeg(Direction.EAST));
        assertEquals(90.0F, DecorSeatEntity.facingToYawDeg(Direction.WEST));

        // Seat offset clamping & world position placement
        assertEquals(DecorSeatEntity.DEFAULT_SEAT_Y_OFFSET, DecorSeatEntity.clampSeatYOffset(Float.NaN));
        assertEquals(0.15F, DecorSeatEntity.clampSeatYOffset(-5.0F));
        assertEquals(0.90F, DecorSeatEntity.clampSeatYOffset(9.0F));

        BlockPos seatBlock = new BlockPos(10, 64, -20);
        Vec3 sofaPos = DecorSeatEntity.computeSeatWorldPos(seatBlock, Direction.SOUTH, LabFurnitureBlock.SOFA_SEAT_Y_OFFSET);
        assertEquals(10.5, sofaPos.x, 1e-6);
        assertEquals(64.0 + LabFurnitureBlock.SOFA_SEAT_Y_OFFSET, sofaPos.y, 1e-5);
        assertEquals(-19.5 + DecorSeatEntity.FORWARD_SEAT_BIAS, sofaPos.z, 1e-6);

        // Dismount candidates prioritize directly in front of seat and include safe overhead fallback
        for (Direction dir : List.of(Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST)) {
            List<DecorSeatEntity.DismountOffset> candidates = DecorSeatEntity.computeDismountCandidates(dir);
            assertEquals(9, candidates.size());
            assertEquals(dir.getStepX(), candidates.get(0).dx(), 1e-6);
            assertEquals(dir.getStepZ(), candidates.get(0).dz(), 1e-6);
        }
        assertTrue(DecorSeatEntity.overheadFallbackOffset().dy() >= 1.0);

        // Auto-discard lifecycle
        assertFalse(DecorSeatEntity.shouldDiscardSeat(true, true, true, 0));
        assertTrue(DecorSeatEntity.shouldDiscardSeat(false, true, true, 0), "Broken block must immediately discard");
        assertTrue(DecorSeatEntity.shouldDiscardSeat(true, false, true, 0), "Empty after dismount must immediately discard");
        assertFalse(DecorSeatEntity.shouldDiscardSeat(true, false, false, 1), "Brief spawn grace before mount");
        assertTrue(DecorSeatEntity.shouldDiscardSeat(true, false, false, DecorSeatEntity.EMPTY_GRACE_TICKS),
                "Unmounted seat must auto-discard after grace window");

        // Verify server safety of DecorSeatEntity & client isolation of DecorSeatRenderer
        String seatSrc = Files.readString(decorJavaDir.resolve("DecorSeatEntity.java"), StandardCharsets.UTF_8);
        assertFalse(seatSrc.contains("net.minecraft.client"));
        assertTrue(seatSrc.contains("public boolean shouldBeSaved()"));

        Path rendererPath = decorJavaDir.resolve(Path.of("client", "DecorSeatRenderer.java"));
        assertTrue(Files.isRegularFile(rendererPath), "DecorSeatRenderer must reside strictly in .client subpackage");
        String rendererSrc = Files.readString(rendererPath, StandardCharsets.UTF_8);
        assertTrue(rendererSrc.contains("extends NoopRenderer<DecorSeatEntity>"));
    }

    @Test
    void interactiveLabFurnitureUpgradesAndPentatonicBellCycleCleanly() {
        // Sittable sofa & throne + interactive holo projector + specimen tube
        assertEquals(InteractionMode.SITTABLE_SOFA, ModLabFurnitureV3.FurnitureType.VELVET_LOUNGE_SOFA.interactionMode());
        assertEquals(InteractionMode.SITTABLE_THRONE, ModLabFurnitureV3.FurnitureType.OBSIDIAN_SOVEREIGN_THRONE.interactionMode());
        assertEquals(InteractionMode.HOLO_BOSS_CYCLE, ModLabFurnitureV3.FurnitureType.LATEX_HOLO_PROJECTOR.interactionMode());
        assertEquals(InteractionMode.SPECIMEN_BUBBLE_TOGGLE, ModLabFurnitureV3.FurnitureType.BUBBLING_SPECIMEN_TUBE.interactionMode());

        // 4 Boss hologram projection modes cycle cleanly with distinct pitches & keys
        BossHoloPreset p = BossHoloPreset.SOVEREIGN;
        Set<String> bossKeys = new HashSet<>();
        for (int i = 0; i < 4; i++) {
            assertEquals(i, p.modeValue());
            assertTrue(bossKeys.add(p.translationKey()));
            assertTrue(p.chimePitch() > 0.5F && p.chimePitch() < 2.0F);
            p = p.next();
        }
        assertEquals(BossHoloPreset.SOVEREIGN, p, "4th next() must wrap cleanly back to SOVEREIGN");

        // 3 Specimen bubble intensity tiers cycle cleanly
        BubbleIntensity b = BubbleIntensity.CALM;
        Set<String> bubbleKeys = new HashSet<>();
        for (int i = 0; i < 3; i++) {
            assertEquals(i, b.modeValue());
            assertTrue(bubbleKeys.add(b.translationKey()));
            b = b.next();
        }
        assertEquals(BubbleIntensity.CALM, b, "3rd next() must wrap cleanly back to CALM");

        // Crystal Resonance Bell pentatonic harmonic chime progression
        float prevPitch = 0.0F;
        int step = 0;
        for (int i = 0; i < InteractiveStatueBannerBlock.PENTATONIC_PITCHES.length; i++) {
            float pitch = InteractiveStatueBannerBlock.resonancePitchForStep(step);
            assertTrue(pitch > prevPitch, "Pentatonic bell pitches should ascend monotonically");
            prevPitch = pitch;
            step = InteractiveStatueBannerBlock.nextResonanceStep(step);
        }
        assertEquals(0, step, "Bell resonance step must wrap cleanly back to 0");
    }

    @Test
    void modInteractiveDecorV4Registers4StatuesBannersAndSeatEntityCleanly() throws IOException {
        assertEquals(EXPECTED_4_IDS, ModInteractiveDecorV4.REGISTERED_BLOCK_IDS);
        assertEquals(4, ModInteractiveDecorV4.StatueBannerSpec.values().length);
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(InteractiveStatueBannerBlock.class));

        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModIdsV2.MOD_ID);
        DeferredRegister.Entities entities = DeferredRegister.createEntities(ModIdsV2.MOD_ID);
        ModInteractiveDecorV4.RegisteredInteractiveDecor reg = ModInteractiveDecorV4.register(blocks, items, entities);
        assertNotNull(reg);
        assertNotNull(reg.decorSeat());
        assertEquals(ModIdsV2.MOD_ID + ":decor_seat", reg.decorSeat().getId().toString());
        assertEquals(4, reg.blocksAsList().size());
        assertEquals(4, reg.itemsAsList().size());
        for (int i = 0; i < EXPECTED_4_IDS.size(); i++) {
            assertEquals(ModIdsV2.MOD_ID + ":" + EXPECTED_4_IDS.get(i), reg.blocksAsList().get(i).getId().toString());
            assertEquals(ModIdsV2.MOD_ID + ":" + EXPECTED_4_IDS.get(i), reg.itemsAsList().get(i).getId().toString());
        }

        // Zero client imports & zero per-tick DustParticleOptions allocations in common decor classes
        for (String javaFile : List.of("InteractiveStatueBannerBlock.java", "ModInteractiveDecorV4.java")) {
            String src = Files.readString(decorJavaDir.resolve(javaFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), javaFile + " must be dedicated-server safe");
        }
        String blockSrc = Files.readString(decorJavaDir.resolve("InteractiveStatueBannerBlock.java"), StandardCharsets.UTF_8);
        int animIdx = blockSrc.indexOf("public void animateTick(");
        assertTrue(animIdx > 0);
        assertFalse(blockSrc.substring(animIdx).contains("new DustParticleOptions"),
                "InteractiveStatueBannerBlock.animateTick must reuse static DustParticleOptions");
    }

    @Test
    void all4StatuesAndBannersHaveZeroZFightModelsLabPbrZeroTransLeaksLootRecipesAndEnItParity() throws IOException {
        Path texDir = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "block"));

        for (String id : EXPECTED_4_IDS) {
            // 1. Blockstate
            JsonObject bs = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "blockstates", id + ".json")));
            JsonObject variants = bs.getAsJsonObject("variants");
            assertEquals(Set.of("facing=north", "facing=east", "facing=south", "facing=west"), variants.keySet());

            // 2. Sculpted 3D Block Model: 0 AABB overlap & 0 coplanar Z-fighting (<=0.05px)
            JsonObject bm = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "models", "block", id + ".json")));
            JsonObject textures = bm.getAsJsonObject("textures");
            assertTrue(textures.has("main") && textures.has("particle"));

            JsonArray elements = bm.getAsJsonArray("elements");
            assertTrue(elements.size() >= 12 && elements.size() <= 36, id + " elem count: " + elements.size());

            List<double[]> unrotFrom = new ArrayList<>();
            List<double[]> unrotTo = new ArrayList<>();
            List<JsonObject> unrotElems = new ArrayList<>();

            for (JsonElement elRaw : elements) {
                JsonObject el = elRaw.getAsJsonObject();
                double[] f = readVec3(el.getAsJsonArray("from"));
                double[] t = readVec3(el.getAsJsonArray("to"));
                for (int a = 0; a < 3; a++) {
                    assertTrue(f[a] >= 0.0 && f[a] < t[a] && t[a] <= 16.0, id + " bounds out of [0..16]");
                }
                if (el.has("rotation")) {
                    double angle = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ROTATIONS.contains(angle), id + " invalid rotation: " + angle);
                } else {
                    unrotFrom.add(f);
                    unrotTo.add(t);
                    unrotElems.add(el);
                }
                JsonObject faces = el.getAsJsonObject("faces");
                for (var fe : faces.entrySet()) {
                    String tx = fe.getValue().getAsJsonObject().get("texture").getAsString();
                    assertTrue(tx.startsWith("#") && textures.has(tx.substring(1)), id + " bad face tex: " + tx);
                }
            }

            // 3D AABB non-overlap check
            for (int i = 0; i < unrotElems.size(); i++) {
                for (int j = i + 1; j < unrotElems.size(); j++) {
                    double ox = Math.min(unrotTo.get(i)[0], unrotTo.get(j)[0]) - Math.max(unrotFrom.get(i)[0], unrotFrom.get(j)[0]);
                    double oy = Math.min(unrotTo.get(i)[1], unrotTo.get(j)[1]) - Math.max(unrotFrom.get(i)[1], unrotFrom.get(j)[1]);
                    double oz = Math.min(unrotTo.get(i)[2], unrotTo.get(j)[2]) - Math.max(unrotFrom.get(i)[2], unrotFrom.get(j)[2]);
                    assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4,
                            id + " 3D AABB overlap between unrotated elements " + i + " and " + j);
                }
            }

            // Exact & near-coplanar Z-fighting check (<= 0.05px)
            List<FaceQuad> quads = collectFaceQuads(unrotElems, unrotFrom, unrotTo);
            for (int i = 0; i < quads.size(); i++) {
                FaceQuad a = quads.get(i);
                for (int j = i + 1; j < quads.size(); j++) {
                    FaceQuad b = quads.get(j);
                    if (a.elemIdx == b.elemIdx || a.axis != b.axis) {
                        continue;
                    }
                    if (Math.abs(a.coord - b.coord) <= 0.05) {
                        double o1 = Math.min(a.max1, b.max1) - Math.max(a.min1, b.min1);
                        double o2 = Math.min(a.max2, b.max2) - Math.max(a.min2, b.min2);
                        assertFalse(o1 > 1e-4 && o2 > 1e-4,
                                id + " coplanar Z-fighting between elem " + a.elemIdx + "(" + a.face + ") and "
                                        + b.elemIdx + "(" + b.face + ")");
                    }
                }
            }

            // 3. MC 26.4 items & 8-slot models/item
            JsonObject itemDef = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "items", id + ".json")));
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", id + ".json")));
            assertEquals("latexcraft:block/" + id, itemModel.get("parent").getAsString());
            JsonObject display = itemModel.getAsJsonObject("display");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), id + " missing item display slot: " + slot);
            }

            // 4. 64x64 Studio LabPBR 1.3 textures + ZERO transparent-pixel emissive leaks!
            BufferedImage diff = ImageIO.read(texDir.resolve(id + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(id + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(id + "_s.png").toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());
            verifyStudioLabPbrNoTransLeaks(id, diff, norm, spec);

            // 5. MC 26.4 singular block loot table
            JsonObject lt = readJsonNoBom(mainRes.resolve(Path.of("data", "latexcraft", "loot_table", "blocks", id + ".json")));
            assertEquals("minecraft:block", lt.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, lt.get("random_sequence").getAsString());
            JsonObject pool = lt.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool.has("condition") && !pool.has("conditions"));

            // 6. MC 26.4 shaped recipe
            JsonObject rc = readJsonNoBom(mainRes.resolve(Path.of("data", "latexcraft", "recipe", "v62_" + id + ".json")));
            assertEquals("minecraft:crafting_shaped", rc.get("type").getAsString());
            assertEquals("latexcraft:" + id, rc.getAsJsonObject("result").get("id").getAsString());
        }

        // 7. Bilingual EN/IT localization fragment (18 keys, 100% parity, natural Italian, 0 BOM)
        JsonObject lang = readJsonNoBom(testRes.resolve(Path.of("_fragments", "_v62_interactive_lang.json")));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT fragment key sets must match 100%");
        assertEquals(18, en.size());
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank(), "Blank translation for " + key);
            assertFalse(enVal.equals(itVal), "Italian translation must be localized for " + key);
        }
    }

    private static double[] readVec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private record FaceQuad(int elemIdx, String face, int axis, double coord,
                            double min1, double max1, double min2, double max2) {}

    private static List<FaceQuad> collectFaceQuads(
            List<JsonObject> elems,
            List<double[]> froms,
            List<double[]> tos
    ) {
        List<FaceQuad> out = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            double[] f = froms.get(i);
            double[] t = tos.get(i);
            for (String face : elems.get(i).getAsJsonObject("faces").keySet()) {
                int axis = switch (face) {
                    case "west", "east" -> 0;
                    case "down", "up" -> 1;
                    default -> 2;
                };
                boolean maxSide = face.equals("east") || face.equals("up") || face.equals("south");
                double coord = maxSide ? t[axis] : f[axis];
                int a1 = (axis == 0) ? 1 : 0;
                int a2 = (axis == 2) ? 1 : 2;
                out.add(new FaceQuad(i, face, axis, coord, f[a1], t[a1], f[a2], t[a2]));
            }
        }
        return out;
    }

    private static void verifyStudioLabPbrNoTransLeaks(
            String id,
            BufferedImage diff,
            BufferedImage norm,
            BufferedImage spec
    ) {
        int count = 64 * 64;
        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        for (int y = 0; y < 64; y++) {
            for (int x = 0; x < 64; x++) {
                int da = (diff.getRGB(x, y) >>> 24) & 0xFF;
                int nArgb = norm.getRGB(x, y);
                int na = (nArgb >>> 24) & 0xFF;
                int nr = (nArgb >>> 16) & 0xFF;
                int ng = (nArgb >>> 8) & 0xFF;
                int nb = nArgb & 0xFF;
                assertTrue(nr >= 104 && nr <= 152 && ng >= 104 && ng <= 152, id + " noisy _n");
                assertTrue(nb >= 215 && na >= 190, id + " low _n B/A");
                sumR += nr;
                sumG += ng;
                sumR2 += (double) nr * nr;
                sumG2 += (double) ng * ng;

                int sArgb = spec.getRGB(x, y);
                int sa = (sArgb >>> 24) & 0xFF;
                int sr = (sArgb >>> 16) & 0xFF;
                int sg = (sArgb >>> 8) & 0xFF;
                assertTrue(sa >= 160, id + " invalid _s alpha: " + sa);
                if (da < 255) {
                    assertEquals(255, sa, id + " transparent-pixel emissive leak at (" + x + "," + y + ")");
                }
                if (sg >= 230) {
                    assertTrue(sr <= 185, id + " harsh metallic _s R=" + sr);
                }
            }
        }
        double stdR = Math.sqrt(Math.max(0.0, sumR2 / count - (sumR / count) * (sumR / count)));
        double stdG = Math.sqrt(Math.max(0.0, sumG2 / count - (sumG / count) * (sumG / count)));
        assertTrue(stdR <= 10.0 && stdG <= 10.0, id + " _n std > 10.0: (" + stdR + "," + stdG + ")");
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
