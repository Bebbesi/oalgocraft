package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.client.model.GooSlimeStalkerModel;
import com.latexcraft.v2.client.model.GooSwooperModel;
import com.latexcraft.v2.client.model.LatexDroneModel;
import com.latexcraft.v2.client.model.LatexProwlerModel;
import com.latexcraft.v2.client.model.RubberWeaverModel;
import com.latexcraft.v2.entity.drone.LatexDroneEntity;
import com.latexcraft.v2.entity.drone.client.LatexDroneRenderState;
import com.latexcraft.v2.entity.goo.client.GooSlimeStalkerRenderState;
import com.latexcraft.v2.entity.prowler.LatexProwlerEntity;
import com.latexcraft.v2.entity.prowler.client.LatexProwlerRenderState;
import com.latexcraft.v2.entity.swooper.GooSwooperEntity;
import com.latexcraft.v2.entity.swooper.client.GooSwooperRenderState;
import com.latexcraft.v2.entity.weaver.RubberWeaverEntity;
import com.latexcraft.v2.entity.weaver.client.RubberWeaverRenderState;
import com.mojang.blaze3d.vertex.PoseStack;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.joml.Matrix4f;
import org.joml.Vector4f;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive Wave 1–5 regression lock-in suite for Mob Pack A ({@code latex_prowler},
 * {@code rubber_weaver}, {@code goo_swooper}, {@code goo_slime_stalker}, {@code latex_drone}):
 *
 * <ul>
 *   <li>Validates all 5 editable Blockbench {@code modded_entity} {@code .bbmodel} files under
 *       {@code blockbench_models/w56/} (bone hierarchy, 1:1 compiled Java {@code EntityModel}
 *       pivot/cube parity, embedded 128x128 PNG byte-sync, and strict zero UV overlaps).</li>
 *   <li>Validates all 11 Pack A entity &amp; Bliss HDR-calibrated emissive {@code 128x128} PNG
 *       textures (zero unpainted UV texels, zero over-bloom pixels) and all 5 spawn egg
 *       {@code 16x16}/{@code 32x32} textures.</li>
 *   <li>Bakes all 5 real MC 26.4 {@code EntityModel} hierarchies and sweeps multi-phase animations
 *       (idle, sprint/alert, telegraph wind-up, lunge/bite/dive attacks, death collapse, plus NaN
 *       inputs) asserting finite transforms on every {@code ModelPart} and distinct phase poses.</li>
 *   <li>Audits all 35 Pack A Java sources for 100% custom {@code ModSoundsV2}/{@code ModSounds}
 *       SFX, guarded {@code SynchedEntityData} writes, despawn/particle/chunk safety, balanced
 *       4-pool biome loot tables, and zero-warning/dead-code hygiene.</li>
 * </ul>
 */
class MobPackAAnimationsTest {

    private static final Map<String, Integer> PACK_A_EXPECTED_CUBES = new LinkedHashMap<>();

    static {
        PACK_A_EXPECTED_CUBES.put("latex_prowler", 32);
        PACK_A_EXPECTED_CUBES.put("rubber_weaver", 31);
        PACK_A_EXPECTED_CUBES.put("goo_swooper", 26);
        PACK_A_EXPECTED_CUBES.put("goo_slime_stalker", 39);
        PACK_A_EXPECTED_CUBES.put("latex_drone", 40);
    }

    private static final List<String> PACK_A_ENTITY_SOURCES = List.of(
            "src/main/java/com/latexcraft/v2/entity/prowler/LatexProwlerEntity.java",
            "src/main/java/com/latexcraft/v2/entity/weaver/RubberWeaverEntity.java",
            "src/main/java/com/latexcraft/v2/entity/swooper/GooSwooperEntity.java",
            "src/main/java/com/latexcraft/v2/entity/goo/GooSlimeStalkerEntity.java",
            "src/main/java/com/latexcraft/v2/entity/drone/LatexDroneEntity.java"
    );

    private static final Pattern MOD_SOUNDS_V2_REF =
            Pattern.compile("\\bModSoundsV2\\.([A-Z0-9_]+)\\b");

    private static Path projectRoot;
    private static Path bbDir;
    private static Path assetsRoot;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        projectRoot = cursor;
        bbDir = projectRoot.resolve("blockbench_models/w56");
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
    }

    // -------------------------------------------------------------------------
    // 1. Blockbench modded_entity .bbmodel Schema, Hierarchy & Embedded PNGs
    // -------------------------------------------------------------------------

    @Test
    void allFivePackABbmodelsParseCleanlyWithModdedEntityFormatBoneHierarchyAndEmbedded128x128Textures()
            throws IOException {
        for (Map.Entry<String, Integer> entry : PACK_A_EXPECTED_CUBES.entrySet()) {
            String mobId = entry.getKey();
            int expectedCubes = entry.getValue();
            Path bbPath = bbDir.resolve(mobId + ".bbmodel");
            assertTrue(Files.isRegularFile(bbPath), "Missing Pack A .bbmodel: " + bbPath);

            JsonObject root = JsonParser.parseString(Files.readString(bbPath, StandardCharsets.UTF_8))
                    .getAsJsonObject();

            JsonObject meta = root.getAsJsonObject("meta");
            assertNotNull(meta, "Missing meta object in " + mobId);
            assertEquals("modded_entity", meta.get("model_format").getAsString(),
                    "model_format must be modded_entity in " + mobId);
            assertTrue(meta.get("box_uv").getAsBoolean(), "box_uv must be true in " + mobId);

            JsonObject res = root.getAsJsonObject("resolution");
            assertNotNull(res, "Missing resolution in " + mobId);
            assertEquals(128, res.get("width").getAsInt(), "Expected 128 width in " + mobId);
            assertEquals(128, res.get("height").getAsInt(), "Expected 128 height in " + mobId);

            JsonArray elements = root.getAsJsonArray("elements");
            assertNotNull(elements, "Missing elements array in " + mobId);
            assertEquals(expectedCubes, elements.size(), "Cube count mismatch in " + mobId);

            Set<String> elementUuids = new HashSet<>();
            for (JsonElement el : elements) {
                JsonObject cube = el.getAsJsonObject();
                String uuid = cube.get("uuid").getAsString();
                assertTrue(elementUuids.add(uuid), "Duplicate element UUID in " + mobId + ": " + uuid);
                assertTrue(cube.has("from") && cube.has("to") && cube.has("uv_offset"),
                        "Cube missing geometry/uv_offset in " + mobId);
            }

            // Verify outliner bone hierarchy references every single cube UUID
            JsonArray outliner = root.getAsJsonArray("outliner");
            assertNotNull(outliner, "Missing outliner in " + mobId);
            assertFalse(outliner.isEmpty(), "Empty outliner in " + mobId);
            Set<String> referencedUuids = new HashSet<>();
            Set<String> boneNames = new HashSet<>();
            collectOutlinerRefs(outliner, referencedUuids, boneNames);
            assertEquals(elementUuids, referencedUuids,
                    "Outliner bone hierarchy must reference every cube 1:1 in " + mobId);
            assertTrue(boneNames.size() >= 6, "Expected articulated multi-bone hierarchy in " + mobId);

            // Verify embedded 128x128 base + emissive PNG data URIs
            JsonArray textures = root.getAsJsonArray("textures");
            assertNotNull(textures, "Missing textures array in " + mobId);
            int expectedTexCount = mobId.equals("latex_drone") ? 3 : 2;
            assertEquals(expectedTexCount, textures.size(), "Unexpected embedded texture count in " + mobId);

            for (JsonElement texEl : textures) {
                JsonObject tex = texEl.getAsJsonObject();
                String source = tex.get("source").getAsString();
                assertTrue(source.startsWith("data:image/png;base64,"),
                        "Embedded texture must be PNG data URI in " + mobId);
                byte[] decoded = Base64.getDecoder().decode(source.substring("data:image/png;base64,".length()));
                int[] dims = readPngDimsFromBytes(decoded, mobId + "/" + tex.get("name").getAsString());
                assertEquals(128, dims[0], "Embedded PNG width must be 128 in " + mobId);
                assertEquals(128, dims[1], "Embedded PNG height must be 128 in " + mobId);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Zero Box-UV Overlaps & Strict 128x128 Atlas Bounds Across All 5 Models
    // -------------------------------------------------------------------------

    @Test
    void allFivePackABbmodelsHaveZeroUvOverlapsAndStayInside128x128Atlas() throws IOException {
        for (String mobId : PACK_A_EXPECTED_CUBES.keySet()) {
            Path bbPath = bbDir.resolve(mobId + ".bbmodel");
            JsonObject root = JsonParser.parseString(Files.readString(bbPath, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            int atlasW = root.getAsJsonObject("resolution").get("width").getAsInt();
            int atlasH = root.getAsJsonObject("resolution").get("height").getAsInt();

            Map<Long, String> occupiedTexels = new HashMap<>();
            for (JsonElement el : root.getAsJsonArray("elements")) {
                JsonObject cube = el.getAsJsonObject();
                String name = cube.get("name").getAsString();
                JsonArray from = cube.getAsJsonArray("from");
                JsonArray to = cube.getAsJsonArray("to");
                JsonArray uvOff = cube.getAsJsonArray("uv_offset");

                int u = uvOff.get(0).getAsInt();
                int v = uvOff.get(1).getAsInt();
                int w = Math.round(to.get(0).getAsFloat() - from.get(0).getAsFloat());
                int h = Math.round(to.get(1).getAsFloat() - from.get(1).getAsFloat());
                int d = Math.round(to.get(2).getAsFloat() - from.get(2).getAsFloat());
                assertTrue(w > 0 && h > 0 && d > 0, "Non-positive cube dimensions in " + mobId + "." + name);

                int[][] faceRects = {
                        {u + d, v, w, d},                 // top
                        {u + d + w, v, w, d},             // bottom
                        {u, v + d, d, h},                 // right
                        {u + d, v + d, w, h},             // front
                        {u + d + w, v + d, d, h},         // left
                        {u + 2 * d + w, v + d, w, h}      // back
                };
                for (int f = 0; f < faceRects.length; f++) {
                    int rx = faceRects[f][0];
                    int ry = faceRects[f][1];
                    int rw = faceRects[f][2];
                    int rh = faceRects[f][3];
                    assertTrue(rx >= 0 && ry >= 0 && rx + rw <= atlasW && ry + rh <= atlasH,
                            "UV rect out of bounds for " + mobId + "." + name + " face " + f);
                    for (int py = ry; py < ry + rh; py++) {
                        for (int px = rx; px < rx + rw; px++) {
                            long key = (((long) py) << 16) | (px & 0xFFFFL);
                            String prev = occupiedTexels.putIfAbsent(key, name);
                            assertTrue(prev == null,
                                    "UV overlap in " + mobId + " at (" + px + "," + py + ") between "
                                            + prev + " and " + name);
                        }
                    }
                }
            }
            assertTrue(occupiedTexels.size() > 1500, "Expected rich UV coverage in " + mobId);
        }
    }

    // -------------------------------------------------------------------------
    // 3. All 11 Entity/Emissive 128x128 Textures & 3 Spawn Egg 16x16 Textures
    // -------------------------------------------------------------------------

    @Test
    void allFivePackAEntityAndEmissiveTexturesAreValid128x128Pngs() throws IOException {
        List<String> entityTextures = List.of(
                "latex_prowler.png", "latex_prowler_eyes.png",
                "rubber_weaver.png", "rubber_weaver_eyes.png",
                "goo_swooper.png", "goo_swooper_eyes.png",
                "goo_slime_stalker.png", "goo_slime_stalker_eyes.png",
                "latex_drone.png", "latex_drone_eyes.png", "latex_drone_eyes_alert.png"
        );
        for (String tex : entityTextures) {
            Path p = assetsRoot.resolve("textures/entity/" + tex);
            assertTrue(Files.isRegularFile(p), "Missing entity texture: " + p);
            int[] dims = readPngDimsFromBytes(Files.readAllBytes(p), tex);
            assertEquals(128, dims[0], "Width must be 128 for " + tex);
            assertEquals(128, dims[1], "Height must be 128 for " + tex);
        }

        for (String egg : List.of(
                "latex_prowler_spawn_egg.png",
                "rubber_weaver_spawn_egg.png",
                "goo_swooper_spawn_egg.png",
                "goo_slime_stalker_spawn_egg.png",
                "latex_drone_spawn_egg.png"
        )) {
            Path p = assetsRoot.resolve("textures/item/" + egg);
            assertTrue(Files.isRegularFile(p), "Missing spawn egg texture: " + p);
            int[] dims = readPngDimsFromBytes(Files.readAllBytes(p), egg);
            assertEquals(dims[0], dims[1], "Spawn egg texture must be square for " + egg);
            assertTrue(dims[0] == 16 || dims[0] == 32,
                    "Spawn egg resolution must be 16x16 or 32x32 for " + egg + ", got " + dims[0]);
        }
    }

    // -------------------------------------------------------------------------
    // 4. Live Bake & Multi-Phase Animation Invariants (NaN-Free + Distinct Poses)
    // -------------------------------------------------------------------------

    @Test
    void allFivePackAModelsBakeAndAnimateFiniteAcrossIdleSprintTelegraphAttackAndDeath() {
        // --- 1. LatexProwlerModel ---
        ModelPart prowlerRoot = LatexProwlerModel.createBodyLayer().bakeRoot();
        LatexProwlerModel prowler = new LatexProwlerModel(prowlerRoot);
        LatexProwlerRenderState ps = new LatexProwlerRenderState();

        ps.ageInTicks = 20.0F;
        prowler.setupAnim(ps);
        float prowlerIdleBodyY = prowlerRoot.getChild("body").y;

        ps.stalking = true;
        ps.stalkCharge = 1.0F;
        prowler.setupAnim(ps);
        float prowlerStalkBodyY = prowlerRoot.getChild("body").y;
        assertTrue(prowlerStalkBodyY > prowlerIdleBodyY + 1.5F,
                "Prowler stalk crouch telegraph must drop body noticeably lower than idle");

        ps.stalking = false;
        ps.pounceProgress = 0.5F;
        prowler.setupAnim(ps);
        assertAllPartsFinite("LatexProwlerModel(pounce)", prowler.allParts());

        ps.pounceProgress = 0.0F;
        ps.deathTime = 18.0F;
        prowler.setupAnim(ps);
        assertTrue(prowlerRoot.getChild("body").y > prowlerIdleBodyY + 4.0F,
                "Prowler death collapse must drop body toward ground");
        assertAllPartsFinite("LatexProwlerModel(death)", prowler.allParts());

        // Hostile NaN/Infinity resilience + sweep
        for (int i = 0; i <= 40; i++) {
            ps = new LatexProwlerRenderState();
            ps.ageInTicks = i == 0 ? Float.NaN : i * 11.3F;
            ps.walkAnimationPos = i == 1 ? Float.POSITIVE_INFINITY : i * 2.1F;
            ps.walkAnimationSpeed = (i % 5) * 0.25F;
            ps.yRot = -90.0F + i * 4.5F;
            ps.xRot = -60.0F + i * 3.0F;
            ps.stalking = (i % 3) == 0;
            ps.stalkCharge = (i % 4) / 3.0F;
            ps.pounceProgress = (i % 5) / 4.0F;
            ps.attackProgress = (i % 6) / 5.0F;
            ps.deathTime = (i % 7 == 0) ? (i % 20) : 0.0F;
            prowler.setupAnim(ps);
            assertAllPartsFinite("LatexProwlerModel(sweep=" + i + ")", prowler.allParts());
        }

        // --- 2. RubberWeaverModel ---
        ModelPart weaverRoot = RubberWeaverModel.createBodyLayer().bakeRoot();
        RubberWeaverModel weaver = new RubberWeaverModel(weaverRoot);
        RubberWeaverRenderState ws = new RubberWeaverRenderState();

        ws.ageInTicks = 15.0F;
        weaver.setupAnim(ws);
        float weaverIdleAbdX = weaverRoot.getChild("body").getChild("abdomen").xRot;

        ws.spitCharging = true;
        ws.spitChargeProgress = 1.0F;
        weaver.setupAnim(ws);
        assertTrue(weaverRoot.getChild("body").getChild("abdomen").xRot > weaverIdleAbdX + 0.18F,
                "Weaver spit telegraph must elevate pressurized abdomen");

        ws.spitCharging = false;
        ws.deathTime = 18.0F;
        weaver.setupAnim(ws);
        assertTrue(weaverRoot.getChild("body").y > 19.0F, "Weaver death collapse must lower body");

        for (int i = 0; i <= 40; i++) {
            ws = new RubberWeaverRenderState();
            ws.ageInTicks = i == 0 ? Float.NaN : i * 9.7F;
            ws.walkAnimationPos = i * 1.9F;
            ws.walkAnimationSpeed = (i % 4) * 0.33F;
            ws.spitCharging = (i % 3) == 0;
            ws.spitChargeProgress = (i % 5) / 4.0F;
            ws.biteProgress = (i % 4) / 3.0F;
            ws.spitRecoilProgress = (i % 6) / 5.0F;
            ws.deathTime = (i % 8 == 0) ? 14.0F : 0.0F;
            weaver.setupAnim(ws);
            assertAllPartsFinite("RubberWeaverModel(sweep=" + i + ")", weaver.allParts());
        }

        // --- 3. GooSwooperModel ---
        ModelPart swooperRoot = GooSwooperModel.createBodyLayer().bakeRoot();
        GooSwooperModel swooper = new GooSwooperModel(swooperRoot);
        GooSwooperRenderState ss = new GooSwooperRenderState();

        ss.ageInTicks = 25.0F;
        ss.diveWindupProgress = 1.0F;
        swooper.setupAnim(ss);
        assertTrue(swooperRoot.getChild("body").xRot < -0.25F,
                "Swooper pre-dive shriek flare must pitch nose upward");

        ss.diveWindupProgress = 0.0F;
        ss.diving = true;
        ss.verticalPitch = 0.2F;
        swooper.setupAnim(ss);
        assertTrue(swooperRoot.getChild("body").xRot > 0.5F,
                "Swooper peregrine dive must pitch nose steeply downward");

        ss.diving = false;
        ss.deathTime = 18.0F;
        swooper.setupAnim(ss);
        assertTrue(swooperRoot.getChild("body").y > 18.5F, "Swooper death collapse must lower body");

        for (int i = 0; i <= 40; i++) {
            ss = new GooSwooperRenderState();
            ss.ageInTicks = i == 0 ? Float.NaN : i * 13.1F;
            ss.diving = (i % 3) == 1;
            ss.diveWindupProgress = (i % 4) == 0 ? 0.75F : 0.0F;
            ss.strikeProgress = (i % 5) / 4.0F;
            ss.verticalPitch = i == 2 ? Float.NaN : -0.5F + (i % 10) * 0.1F;
            ss.deathTime = (i % 9 == 0) ? 16.0F : 0.0F;
            swooper.setupAnim(ss);
            assertAllPartsFinite("GooSwooperModel(sweep=" + i + ")", swooper.allParts());
        }

        // --- 4. GooSlimeStalkerModel ---
        ModelPart stalkerRoot = GooSlimeStalkerModel.createBodyLayer().bakeRoot();
        GooSlimeStalkerModel stalker = new GooSlimeStalkerModel(stalkerRoot);
        GooSlimeStalkerRenderState gs = new GooSlimeStalkerRenderState();

        gs.ageInTicks = 18.0F;
        gs.pounceWindupProgress = 1.0F;
        stalker.setupAnim(gs);
        assertTrue(stalkerRoot.getChild("body").getChild("torso_upper").getChild("left_arm").xRot < -1.2F,
                "Stalker leap wind-up must pull heavy left slam-claw high overhead");

        gs.pounceWindupProgress = 0.0F;
        gs.deathTime = 18.0F;
        stalker.setupAnim(gs);
        assertTrue(stalkerRoot.getChild("body").y > 18.0F, "Stalker death collapse must slump downward");

        for (int i = 0; i <= 40; i++) {
            gs = new GooSlimeStalkerRenderState();
            gs.ageInTicks = i == 0 ? Float.NaN : i * 8.5F;
            gs.walkAnimationPos = i * 1.7F;
            gs.walkAnimationSpeed = (i % 5) * 0.25F;
            gs.pounceWindupProgress = (i % 4) == 0 ? 0.8F : 0.0F;
            gs.isLeaping = (i % 5) == 1;
            gs.ticksSinceKineticHitFeedback = (i % 6) == 0 ? 5.0F : 0.0F;
            gs.deathTime = (i % 10 == 0) ? 15.0F : 0.0F;
            stalker.setupAnim(gs);
            stalker.applyAttackLunge((i % 5) * 0.25F);
            assertAllPartsFinite("GooSlimeStalkerModel(sweep=" + i + ")", stalker.allParts());
        }

        // --- 5. LatexDroneModel ---
        ModelPart droneRoot = LatexDroneModel.createBodyLayer().bakeRoot();
        LatexDroneModel<LatexDroneRenderState> drone = new LatexDroneModel<>(droneRoot);
        LatexDroneRenderState ds = new LatexDroneRenderState();

        ds.ageInTicks = 30.0F;
        drone.setupAnim(ds);
        float droneIdleArmX = droneRoot.getChild("root").getChild("pelvis")
                .getChild("torso").getChild("right_arm").xRot;

        ds.scannerAlert = true;
        ds.spitCharging = true;
        ds.spitChargeProgress = 1.0F;
        drone.setupAnim(ds);
        float droneChargeArmX = droneRoot.getChild("root").getChild("pelvis")
                .getChild("torso").getChild("right_arm").xRot;
        assertTrue(droneChargeArmX < droneIdleArmX - 0.5F,
                "Drone spit-charge telegraph must raise hydraulic arms forward");

        ds.spitCharging = false;
        ds.deathTime = 18.0F;
        drone.setupAnim(ds);
        assertTrue(droneRoot.getChild("root").getChild("pelvis").y > -8.0F,
                "Drone death collapse must slump pelvis downward");

        for (int i = 0; i <= 40; i++) {
            ds = new LatexDroneRenderState();
            ds.ageInTicks = i == 0 ? Float.NaN : i * 10.2F;
            ds.walkAnimationPos = i * 1.4F;
            ds.walkAnimationSpeed = (i % 4) * 0.3F;
            ds.scannerAlert = (i % 2) == 0;
            ds.spitCharging = (i % 3) == 0;
            ds.spitChargeProgress = (i % 5) / 4.0F;
            ds.hoverTiltPitch = i == 2 ? Float.NaN : ((i % 5) - 2) * 0.08F;
            ds.hoverTiltRoll = i == 3 ? Float.POSITIVE_INFINITY : ((i % 5) - 2) * 0.08F;
            ds.attackProgress = (i % 4) / 3.0F;
            ds.deathTime = (i % 9 == 0) ? 18.0F : 0.0F;
            drone.setupAnim(ds);
            drone.applyAttackProgress((i % 4) / 3.0F);
            assertAllPartsFinite("LatexDroneModel(sweep=" + i + ")", drone.allParts());
        }

        // --- 6. Phase-5 Polish Regressions: Fluid Wingbeat, Sleek Hover Tilt, Spine Sway & Lunge ---
        // Swooper: asymmetric wingbeat + dynamic banking roll & tail rudder response
        GooSwooperRenderState swBankL = new GooSwooperRenderState();
        swBankL.ageInTicks = 12.0F;
        swBankL.bankRoll = 0.35F;
        swooper.setupAnim(swBankL);
        float bankPosZ = swooperRoot.getChild("body").zRot;
        float rudderPosY = swooperRoot.getChild("body").getChild("tail_base").yRot;

        GooSwooperRenderState swBankR = new GooSwooperRenderState();
        swBankR.ageInTicks = 12.0F;
        swBankR.bankRoll = -0.35F;
        swooper.setupAnim(swBankR);
        assertTrue(bankPosZ > swooperRoot.getChild("body").zRot + 0.35F,
                "Swooper bankRoll must visibly roll body into aerial turns");
        assertTrue(Math.abs(rudderPosY - swooperRoot.getChild("body").getChild("tail_base").yRot) > 0.12F,
                "Swooper tail rudder must counter-steer into aerial banks");

        // Drone: sleek hover pitch/roll tilt & vent thruster flap pitch
        LatexDroneRenderState droneIdle = new LatexDroneRenderState();
        droneIdle.ageInTicks = 16.0F;
        drone.setupAnim(droneIdle);
        ModelPart dPelvis = droneRoot.getChild("root").getChild("pelvis");
        ModelPart dTorso = dPelvis.getChild("torso");
        ModelPart dRightVent = dTorso.getChild("right_vent");
        float dIdlePitch = dTorso.xRot;
        float dIdleRoll = dPelvis.zRot;
        float dIdleVentX = dRightVent.xRot;

        LatexDroneRenderState droneGlide = new LatexDroneRenderState();
        droneGlide.ageInTicks = 16.0F;
        droneGlide.walkAnimationSpeed = 0.85F;
        droneGlide.hoverTiltPitch = 0.22F;
        droneGlide.hoverTiltRoll = 0.20F;
        drone.setupAnim(droneGlide);
        assertTrue(dTorso.xRot > dIdlePitch + 0.18F,
                "LatexDrone sleek hover glide must pitch torso smoothly forward");
        assertTrue(dPelvis.zRot > dIdleRoll + 0.08F,
                "LatexDrone hoverTiltRoll must bank chassis cleanly");
        assertTrue(dRightVent.xRot > dIdleVentX + 0.20F,
                "LatexDrone dorsal thruster vents must pitch back under forward glide");

        // Stalker: crisp two-phase melee attack lunge applied directly in setupAnim & damped on death
        GooSlimeStalkerRenderState gsWindup = new GooSlimeStalkerRenderState();
        gsWindup.ageInTicks = 10.0F;
        gsWindup.attackLungeProgress = 0.20F;
        stalker.setupAnim(gsWindup);
        float gsWindupTorsoX = stalkerRoot.getChild("body").getChild("torso_upper").xRot;

        GooSlimeStalkerRenderState gsStrike = new GooSlimeStalkerRenderState();
        gsStrike.ageInTicks = 10.0F;
        gsStrike.attackLungeProgress = 0.58F;
        stalker.setupAnim(gsStrike);
        assertTrue(stalkerRoot.getChild("body").getChild("torso_upper").xRot > gsWindupTorsoX + 0.30F,
                "Stalker two-phase melee lunge must transition from rear windup to forward slam");

        // Prowler: sinuous lateral feline spine sway during sprint
        LatexProwlerRenderState prStride = new LatexProwlerRenderState();
        prStride.ageInTicks = 12.0F;
        prStride.walkAnimationPos = 0.0F;
        prStride.walkAnimationSpeed = 0.9F;
        prowler.setupAnim(prStride);
        float ribYawA = prowlerRoot.getChild("body").getChild("ribcage").yRot;
        prStride.walkAnimationPos = (float) (Math.PI / 0.6662);
        prowler.setupAnim(prStride);
        float ribYawB = prowlerRoot.getChild("body").getChild("ribcage").yRot;
        assertTrue(Math.abs(ribYawA - ribYawB) > 0.16F,
                "LatexProwler must exhibit sinuous lateral spine undulation while running");
    }

    // -------------------------------------------------------------------------
    // 5. Custom ModSoundsV2 SFX Wiring Verification (Zero Vanilla SoundEvents)
    // -------------------------------------------------------------------------

    @Test
    void allFivePackAEntitiesWireCustomModSoundsWithZeroVanillaPlaceholders() throws IOException {
        Set<String> registeredV2SoundPaths = new HashSet<>();
        for (DeferredHolder<?, ?> holder : ModSoundsV2.SOUNDS.getEntries()) {
            registeredV2SoundPaths.add(holder.getId().getPath());
        }
        JsonObject soundsJson = JsonParser.parseString(
                Files.readString(assetsRoot.resolve("sounds.json"), StandardCharsets.UTF_8)
        ).getAsJsonObject();

        Set<String> referencedConstants = new HashSet<>();
        for (String relPath : PACK_A_ENTITY_SOURCES) {
            Path srcPath = projectRoot.resolve(relPath);
            assertTrue(Files.isRegularFile(srcPath), "Missing Pack A entity source: " + srcPath);
            String src = Files.readString(srcPath, StandardCharsets.UTF_8);

            assertFalse(src.contains("SoundEvents."),
                    "Pack A entity must NOT use vanilla SoundEvents placeholders: " + relPath);
            assertFalse(src.contains("import net.minecraft.sounds.SoundEvents;"),
                    "Unused vanilla SoundEvents import in: " + relPath);

            Matcher m = MOD_SOUNDS_V2_REF.matcher(src);
            int refsInFile = 0;
            while (m.find()) {
                String constName = m.group(1);
                String soundPath = constName.toLowerCase();
                assertTrue(registeredV2SoundPaths.contains(soundPath),
                        "Unregistered ModSoundsV2 constant " + constName + " in " + relPath);
                assertTrue(soundsJson.has(soundPath),
                        "Missing sounds.json entry for " + soundPath + " referenced by " + relPath);
                referencedConstants.add(soundPath);
                refsInFile++;
            }
            assertTrue(refsInFile >= 3, "Expected >=3 ModSoundsV2 SFX hooks in " + relPath);
        }

        // All 12 dedicated Pack A studio SFX events must be actively wired
        for (String required : List.of(
                "prowler_idle", "prowler_pounce", "prowler_hurt", "prowler_death",
                "weaver_idle", "weaver_spit", "weaver_hurt", "weaver_death",
                "swooper_idle", "swooper_swoop", "swooper_hurt", "swooper_death"
        )) {
            assertTrue(referencedConstants.contains(required),
                    "Dedicated Pack A sound event not wired in entity code: " + required);
        }
    }

    // -------------------------------------------------------------------------
    // 6. Wave 3: Bliss Emissive Calibration & .bbmodel Byte-Parity Sync
    // -------------------------------------------------------------------------

    @Test
    void allFivePackAEmissiveTexturesAreBlissBloomCalibratedAndSyncedWithBbmodels() throws IOException {
        List<String> emissiveTextures = List.of(
                "latex_prowler_eyes.png",
                "rubber_weaver_eyes.png",
                "goo_swooper_eyes.png",
                "goo_slime_stalker_eyes.png",
                "latex_drone_eyes.png",
                "latex_drone_eyes_alert.png"
        );
        for (String texName : emissiveTextures) {
            Path texPath = assetsRoot.resolve("textures/entity/" + texName);
            BufferedImage img = ImageIO.read(texPath.toFile());
            assertNotNull(img, "Failed to decode emissive PNG: " + texName);
            assertEquals(128, img.getWidth(), "Emissive width must be 128: " + texName);
            assertEquals(128, img.getHeight(), "Emissive height must be 128: " + texName);

            int litPixels = 0;
            int maxRgb = 0;
            int overBloomPixels = 0;
            for (int y = 0; y < img.getHeight(); y++) {
                for (int x = 0; x < img.getWidth(); x++) {
                    int argb = img.getRGB(x, y);
                    int alpha = (argb >>> 24) & 0xFF;
                    if (alpha == 0) {
                        continue;
                    }
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    litPixels++;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                    if (lum > 210.0) {
                        overBloomPixels++;
                    }
                }
            }
            assertTrue(litPixels >= 25 && litPixels <= 140,
                    "Bliss-calibrated emissive pixel budget out of range [25..140] for " + texName + ": " + litPixels);
            assertTrue(maxRgb <= 235,
                    "Emissive max RGB exceeds Bliss anti-clipping cap (235) for " + texName + ": " + maxRgb);
            assertEquals(0, overBloomPixels,
                    "Emissive contains over-blooming pixels (luma > 210) in " + texName);
        }

        // Verify all 5 .bbmodel embedded PNGs stay byte-for-byte synced with live entity textures
        for (String mobId : PACK_A_EXPECTED_CUBES.keySet()) {
            Path bbPath = bbDir.resolve(mobId + ".bbmodel");
            JsonObject root = JsonParser.parseString(Files.readString(bbPath, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            for (JsonElement texEl : root.getAsJsonArray("textures")) {
                JsonObject tex = texEl.getAsJsonObject();
                String name = tex.get("name").getAsString();
                String source = tex.get("source").getAsString();
                byte[] embedded = Base64.getDecoder().decode(source.substring("data:image/png;base64,".length()));
                byte[] onDisk = Files.readAllBytes(assetsRoot.resolve("textures/entity/" + name));
                assertTrue(Arrays.equals(onDisk, embedded),
                        "Embedded texture " + name + " in " + mobId + ".bbmodel is out of sync with disk PNG");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 7. Wave 3: Rewarding Biome-Integrated Loot Tables (Zero Boss Seeds)
    // -------------------------------------------------------------------------

    @Test
    void allFivePackALootTablesAreValidRewardingLootingScaledAndBossSeedFree() throws IOException {
        Set<String> canonicalItems = new HashSet<>();
        canonicalItems.addAll(ModIds.ALL_CANONICAL_IDS);
        canonicalItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        Path lootDir = projectRoot.resolve("src/main/resources/data/latexcraft/loot_table/entities");
        for (String mobId : PACK_A_EXPECTED_CUBES.keySet()) {
            Path lootPath = lootDir.resolve(mobId + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing Pack A loot table: " + lootPath);
            String raw = Files.readString(lootPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"),
                    "Non-boss Pack A mob must NEVER drop boss-exclusive latex_tree_seeds: " + mobId);

            JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", root.get("type").getAsString(), "Bad loot type in " + mobId);
            assertEquals("latexcraft:entities/" + mobId, root.get("random_sequence").getAsString(),
                    "Bad random_sequence in " + mobId);

            JsonArray pools = root.getAsJsonArray("pools");
            assertNotNull(pools, "Missing pools in " + mobId);
            assertTrue(pools.size() >= 4, "Expected >=4 rewarding loot pools in " + mobId);

            boolean hasLooting = false;
            boolean hasRareBiomeDrop = false;
            for (JsonElement poolEl : pools) {
                JsonObject pool = poolEl.getAsJsonObject();
                JsonArray entries = pool.getAsJsonArray("entries");
                assertNotNull(entries, "Pool missing entries in " + mobId);
                for (JsonElement entryEl : entries) {
                    JsonObject entry = entryEl.getAsJsonObject();
                    String itemName = entry.get("name").getAsString();
                    assertTrue(itemName.startsWith("latexcraft:"),
                            "Expected latexcraft item in " + mobId + ", got " + itemName);
                    String itemId = itemName.substring("latexcraft:".length());
                    assertTrue(canonicalItems.contains(itemId),
                            "Unknown item '" + itemName + "' in loot table " + mobId);
                    if (itemId.equals(ModIdsV2.ROSE_CRYSTAL_SPIRE)
                            || itemId.equals(ModIdsV2.PROCESSED_LATEX_ORB)) {
                        hasRareBiomeDrop = true;
                    }
                    if (entry.toString().contains("enchanted_count_increase")
                            && entry.toString().contains("minecraft:looting")) {
                        hasLooting = true;
                    }
                }
            }
            assertTrue(hasLooting, "Missing Looting enchantment scaling in " + mobId);
            assertTrue(hasRareBiomeDrop, "Missing rare biome reward (rose_crystal_spire / processed_latex_orb) in " + mobId);
        }
    }

    // -------------------------------------------------------------------------
    // 8. Wave 3: Combat AI & Aerial Altitude Envelope Invariants
    // -------------------------------------------------------------------------

    @Test
    void packACombatAiAndAltitudeEnvelopeInvariantsHold() {
        // Swooper clean [6..16] block cruise band above ground + void/skybox guards
        assertEquals(76.0, GooSwooperEntity.clampCruiseAltitude(68.0, 70.0, -64.0, 320.0), 1.0e-6);
        assertEquals(86.0, GooSwooperEntity.clampCruiseAltitude(140.0, 70.0, -64.0, 320.0), 1.0e-6);
        assertEquals(81.0, GooSwooperEntity.clampCruiseAltitude(81.0, 70.0, -64.0, 320.0), 1.0e-6);
        // Never stuck in void floor or above world skybox
        assertTrue(GooSwooperEntity.clampCruiseAltitude(-90.0, -64.0, -64.0, 320.0) >= -58.0);
        assertTrue(GooSwooperEntity.clampCruiseAltitude(400.0, 310.0, -64.0, 320.0) <= 316.0);

        // Fair Weaver web-snare cooldown + clean melee fallback below spit minimum range
        assertTrue(RubberWeaverEntity.SPIT_COOLDOWN_TICKS >= 80);
        assertTrue(RubberWeaverEntity.MELEE_FALLBACK_RANGE < RubberWeaverEntity.SPIT_MIN_RANGE);
        // Crisp Prowler recovery window + fair Drone melee fallback
        assertTrue(LatexProwlerEntity.POUNCE_RECOVERY_TICKS >= 10);
        assertTrue(LatexDroneEntity.MELEE_FALLBACK_RANGE < LatexDroneEntity.SPIT_MIN_RANGE);
    }

    // -------------------------------------------------------------------------
    // 9. Wave 4: Multiplayer Bandwidth, Despawn Hygiene, Particle Caps & Chunk Safety
    // -------------------------------------------------------------------------

    @Test
    void allFivePackAEntitiesGuardSynchedEntityDataWritesAndImplementDespawnAndParticleCaps()
            throws IOException {
        Pattern sendParticlesCount = Pattern.compile(
                "sendParticles\\([^;]*?,\\s*(\\d+)\\s*,\\s*[0-9.]+\\s*,\\s*[0-9.]+\\s*,\\s*[0-9.]+\\s*,\\s*[0-9.]+\\s*\\)"
        );

        for (String relPath : PACK_A_ENTITY_SOURCES) {
            Path srcPath = projectRoot.resolve(relPath);
            List<String> lines = Files.readAllLines(srcPath, StandardCharsets.UTF_8);
            String fullSrc = String.join("\n", lines);

            // 1. Every entityData.set(...) must be directly guarded by an entityData.get(...) check
            int setCount = 0;
            for (int i = 0; i < lines.size(); i++) {
                String line = lines.get(i);
                if (line.contains("entityData.set(")) {
                    setCount++;
                    String prev1 = i >= 1 ? lines.get(i - 1) : "";
                    String prev2 = i >= 2 ? lines.get(i - 2) : "";
                    boolean guarded = prev1.contains("entityData.get(") || prev2.contains("entityData.get(");
                    assertTrue(guarded,
                            "Unguarded entityData.set() at " + relPath + ":" + (i + 1)
                                    + " — must compare against entityData.get() first to avoid redundant sync packets");
                }
            }
            assertTrue(setCount >= 1, "Expected at least one guarded entityData.set() in " + relPath);

            // 2. Despawn hygiene respecting isPersistenceRequired()
            assertTrue(fullSrc.contains("public boolean removeWhenFarAway(double"),
                    "Missing explicit removeWhenFarAway override in " + relPath);
            assertTrue(fullSrc.contains("!this.isPersistenceRequired()"),
                    "removeWhenFarAway must respect isPersistenceRequired() in " + relPath);

            // 3. Zero unbounded static/instance Map caches
            assertFalse(fullSrc.contains("HashMap<") || fullSrc.contains("ConcurrentHashMap<"),
                    "Unbounded map cache found in " + relPath);

            // 4. Server particle burst rate-limiter and per-call count cap <= 12
            assertTrue(fullSrc.contains("canEmitServerBurst()"),
                    "Missing server particle burst cooldown guard in " + relPath);
            Matcher pm = sendParticlesCount.matcher(fullSrc);
            while (pm.find()) {
                int count = Integer.parseInt(pm.group(1));
                assertTrue(count <= 12,
                        "Server sendParticles count " + count + " exceeds 12-particle cap in " + relPath);
            }
        }

        // Verify LatexDroneEntity uses pre-allocated DustParticleOptions (zero per-tick allocations)
        String droneSrc = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/drone/LatexDroneEntity.java"),
                StandardCharsets.UTF_8
        );
        int spawnVisorIdx = droneSrc.indexOf("private void spawnVisorScannerParticles()");
        int nextMethodIdx = droneSrc.indexOf("private boolean canEmitServerBurst()", spawnVisorIdx);
        assertTrue(spawnVisorIdx > 0 && nextMethodIdx > spawnVisorIdx);
        String visorBody = droneSrc.substring(spawnVisorIdx, nextMethodIdx);
        assertFalse(visorBody.contains("new DustParticleOptions("),
                "LatexDroneEntity.spawnVisorScannerParticles must reuse static DustParticleOptions");
    }

    @Test
    void gooSwooperAltitudeSamplingGuardsUnloadedChunksAndAvoidsBlockPosAlloc() throws IOException {
        String swooperSrc = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/swooper/GooSwooperEntity.java"),
                StandardCharsets.UTF_8
        );
        assertTrue(swooperSrc.contains("BlockPos.MutableBlockPos"),
                "GooSwooperEntity should reuse BlockPos.MutableBlockPos for ground height probes");
        assertTrue(swooperSrc.contains("isLoaded(this.groundProbePos)"),
                "GooSwooperEntity.sampleGroundY must guard level.getHeight() with level.isLoaded(...)");
        assertTrue(swooperSrc.contains("hasChunk(") && swooperSrc.contains("SectionPos.blockToSectionCoord("),
                "GooSwooperEntity.checkSwooperSpawnRules must use non-deprecated LevelReader.hasChunk(SectionPos...)");
        assertFalse(swooperSrc.contains("hasChunkAt("),
                "GooSwooperEntity must not call deprecated LevelReader.hasChunkAt(BlockPos)");

        int isLoadedIdx = swooperSrc.indexOf("isLoaded(this.groundProbePos)");
        int getHeightIdx = swooperSrc.indexOf("getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES");
        assertTrue(isLoadedIdx > 0 && getHeightIdx > isLoadedIdx,
                "level.isLoaded(...) guard must precede level.getHeight(...) in GooSwooperEntity");
    }

    // -------------------------------------------------------------------------
    // 10. Wave 5: 1:1 .bbmodel <-> Compiled Java ModelPart Parity & Diffuse Coverage
    // -------------------------------------------------------------------------

    @Test
    void allFivePackABbmodelsMatchCompiledJavaEntityModelsOneToOneWithZeroEmptyDiffuseTexels()
            throws IOException {
        Map<String, Supplier<LayerDefinition>> layerSuppliers = new LinkedHashMap<>();
        layerSuppliers.put("latex_prowler", LatexProwlerModel::createBodyLayer);
        layerSuppliers.put("rubber_weaver", RubberWeaverModel::createBodyLayer);
        layerSuppliers.put("goo_swooper", GooSwooperModel::createBodyLayer);
        layerSuppliers.put("goo_slime_stalker", GooSlimeStalkerModel::createBodyLayer);
        layerSuppliers.put("latex_drone", LatexDroneModel::createBodyLayer);

        int totalBonesVerified = 0;
        int totalCubesVerified = 0;

        for (Map.Entry<String, Supplier<LayerDefinition>> entry : layerSuppliers.entrySet()) {
            String mobId = entry.getKey();
            ModelPart bakedRoot = entry.getValue().get().bakeRoot();

            Path bbPath = bbDir.resolve(mobId + ".bbmodel");
            JsonObject bbRoot = JsonParser.parseString(Files.readString(bbPath, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            BufferedImage diffuse = ImageIO.read(assetsRoot.resolve("textures/entity/" + mobId + ".png").toFile());
            assertNotNull(diffuse, "Failed to decode diffuse PNG for " + mobId);

            Map<String, JsonObject> elemsByUuid = new HashMap<>();
            for (JsonElement el : bbRoot.getAsJsonArray("elements")) {
                JsonObject obj = el.getAsJsonObject();
                elemsByUuid.put(obj.get("uuid").getAsString(), obj);
            }

            int[] counts = new int[2]; // [0]=bones, [1]=cubes
            verifyOutlinerAgainstBakedPart(
                    mobId,
                    bbRoot.getAsJsonArray("outliner"),
                    bakedRoot,
                    0.0F,
                    0.0F,
                    0.0F,
                    elemsByUuid,
                    diffuse,
                    counts
            );

            // bakedRoot.getAllParts() includes the synthetic top-level root itself
            int expectedBakedBones = bakedRoot.getAllParts().size() - 1;
            assertEquals(expectedBakedBones, counts[0],
                    "Total bone count mismatch between compiled Java EntityModel and .bbmodel for " + mobId);
            assertEquals(PACK_A_EXPECTED_CUBES.get(mobId), counts[1],
                    "Total cube count mismatch between compiled Java EntityModel and .bbmodel for " + mobId);
            totalBonesVerified += counts[0];
            totalCubesVerified += counts[1];
        }

        assertEquals(94, totalBonesVerified, "Expected all 94 articulated bones across Pack A");
        assertEquals(168, totalCubesVerified, "Expected all 168 geometry cubes across Pack A");
    }

    // -------------------------------------------------------------------------
    // 11. Wave 5: Zero-Warning, Dead-Code & Source Hygiene Lock-In (All 35 Pack A Files)
    // -------------------------------------------------------------------------

    @Test
    void allPackAJavaSourcesPassZeroWarningDeadCodeAndHygieneAudit() throws IOException {
        List<Path> packASources = new ArrayList<>();
        for (String pkg : List.of("prowler", "weaver", "swooper", "goo", "drone")) {
            Path dir = projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/" + pkg);
            try (Stream<Path> walk = Files.walk(dir)) {
                walk.filter(p -> p.toString().endsWith(".java")).forEach(packASources::add);
            }
        }
        for (String modelClass : List.of(
                "LatexProwlerModel.java",
                "RubberWeaverModel.java",
                "GooSwooperModel.java",
                "GooSlimeStalkerModel.java",
                "LatexDroneModel.java"
        )) {
            packASources.add(projectRoot.resolve("src/main/java/com/latexcraft/v2/client/model/" + modelClass));
        }

        assertEquals(34, packASources.size(), "Expected all 34 Pack A production Java source files");

        Pattern todoPattern = Pattern.compile("\\b(TODO|FIXME|XXX|HACK)\\b");
        Pattern importPattern = Pattern.compile("^\\s*import\\s+(?:static\\s+)?([\\w.]+);\\s*$", Pattern.MULTILINE);

        for (Path srcPath : packASources) {
            String raw = Files.readString(srcPath, StandardCharsets.UTF_8);
            String rel = projectRoot.relativize(srcPath).toString();

            assertFalse(todoPattern.matcher(raw).find(), "Stale TODO/FIXME/HACK marker in " + rel);
            assertFalse(raw.contains("System.out.") || raw.contains("printStackTrace("),
                    "Debug stdout/printStackTrace call found in " + rel);
            assertFalse(raw.contains("SoundEvents."), "Vanilla SoundEvents placeholder found in " + rel);
            assertFalse(raw.contains("hasChunkAt("), "Deprecated LevelReader.hasChunkAt() call in " + rel);
            assertFalse(raw.contains("w5-int-registries"), "Stale internal wave comment in " + rel);
            assertFalse(raw.contains("public static final String SOUND_"),
                    "Obsolete Wave-1 SOUND_* string constant in " + rel);

            // Strip comments and import declarations to verify zero unused imports
            String noBlockComments = raw.replaceAll("(?s)/\\*.*?\\*/", " ");
            String noComments = noBlockComments.replaceAll("//.*", "");
            String body = noComments.replaceAll("(?m)^\\s*import\\s+.*?;\\s*$", "");

            Matcher im = importPattern.matcher(noComments);
            while (im.find()) {
                String fqn = im.group(1);
                String symbol = fqn.substring(fqn.lastIndexOf('.') + 1);
                Pattern symUse = Pattern.compile("\\b" + Pattern.quote(symbol) + "\\b");
                assertTrue(symUse.matcher(body).find(), "Unused import '" + fqn + "' in " + rel);
            }
        }

        // Lock in `public final class` on constructors passing `this` (eliminates JDK 25 -Xlint:this-escape)
        for (String finalClassRel : List.of(
                "src/main/java/com/latexcraft/v2/entity/swooper/GooSwooperEntity.java",
                "src/main/java/com/latexcraft/v2/entity/prowler/client/LatexProwlerRenderer.java",
                "src/main/java/com/latexcraft/v2/entity/weaver/client/RubberWeaverRenderer.java",
                "src/main/java/com/latexcraft/v2/entity/swooper/client/GooSwooperRenderer.java",
                "src/main/java/com/latexcraft/v2/entity/goo/client/GooSlimeStalkerRenderer.java",
                "src/main/java/com/latexcraft/v2/entity/drone/client/LatexDroneRenderer.java"
        )) {
            String src = Files.readString(projectRoot.resolve(finalClassRel), StandardCharsets.UTF_8);
            assertTrue(src.contains("public final class "),
                    "Expected `public final class` to prevent JDK 25 -Xlint:this-escape in " + finalClassRel);
        }
    }

    // -------------------------------------------------------------------------
    // 12. Rubber Weaver Arachnid Stance, Outward Tibias & Non-Colliding Tetrapod Gait
    // -------------------------------------------------------------------------

    @Test
    void rubberWeaverTetrapodGaitEnforcesOutwardStanceGroundContactAndZeroLegCollisions() {
        ModelPart root = RubberWeaverModel.createBodyLayer().bakeRoot();
        RubberWeaverModel model = new RubberWeaverModel(root);
        ModelPart body = root.getChild("body");

        ModelPart[] rFemurs = new ModelPart[4];
        ModelPart[] rTibias = new ModelPart[4];
        ModelPart[] lFemurs = new ModelPart[4];
        ModelPart[] lTibias = new ModelPart[4];
        for (int i = 0; i < 4; i++) {
            String rn = "leg_r" + (i + 1);
            rFemurs[i] = body.getChild(rn);
            rTibias[i] = rFemurs[i].getChild(rn + "_tibia");
            String ln = "leg_l" + (i + 1);
            lFemurs[i] = body.getChild(ln);
            lTibias[i] = lFemurs[i].getChild(ln + "_tibia");
        }

        // 1. Rest pose: high arched knees, outward-splaying tibias, feet planted cleanly at Y=24.0
        RubberWeaverRenderState restState = new RubberWeaverRenderState();
        restState.ageInTicks = 0.0F;
        restState.walkAnimationSpeed = 0.0F;
        model.setupAnim(restState);

        for (int i = 0; i < 4; i++) {
            float[][] rPts = evalWeaverLegWorldPoints(body, rFemurs[i], rTibias[i], -7.5F, 11.0F);
            float[][] lPts = evalWeaverLegWorldPoints(body, lFemurs[i], lTibias[i], 7.5F, 11.0F);

            assertWeaverRestLeg("leg_r" + (i + 1), body.y, rPts);
            assertWeaverRestLeg("leg_l" + (i + 1), body.y, lPts);
        }

        // 2. Full 0..2*PI walk cycle (72 steps at walkSpeed=1.0): true tetrapod gait, zero leg collisions
        float[] restRightY = new float[4];
        float[] restLeftY = new float[4];
        for (int i = 0; i < 4; i++) {
            restRightY[i] = rFemurs[i].getInitialPose().yRot();
            restLeftY[i] = lFemurs[i].getInitialPose().yRot();
        }

        int steps = 72;
        for (int step = 0; step < steps; step++) {
            float targetGait = (float) ((2.0 * Math.PI * step) / steps);
            RubberWeaverRenderState ws = new RubberWeaverRenderState();
            ws.ageInTicks = 0.0F;
            ws.walkAnimationPos = targetGait / 0.92F;
            ws.walkAnimationSpeed = 1.0F;
            model.setupAnim(ws);

            // True alternating tetrapod gait: Group A (R0, L1, R2, L3) strictly 180 deg out of phase
            // with Group B (L0, R1, L2, R3) — zero per-leg phase drift!
            float dR0 = rFemurs[0].yRot - restRightY[0];
            float dR1 = rFemurs[1].yRot - restRightY[1];
            float dR2 = rFemurs[2].yRot - restRightY[2];
            float dR3 = rFemurs[3].yRot - restRightY[3];
            float dL0 = lFemurs[0].yRot - restLeftY[0];
            float dL1 = lFemurs[1].yRot - restLeftY[1];
            float dL2 = lFemurs[2].yRot - restLeftY[2];
            float dL3 = lFemurs[3].yRot - restLeftY[3];

            assertEquals(dR0, dR2, 1.0e-4F, "Tetrapod Group A right pair (R1,R3) must stay in phase");
            assertEquals(dR1, dR3, 1.0e-4F, "Tetrapod Group B right pair (R2,R4) must stay in phase");
            assertEquals(dR0, -dR1, 1.0e-4F, "Adjacent right legs must remain 180 deg anti-phase");
            assertEquals(dL0, dL2, 1.0e-4F, "Tetrapod Group B left pair (L1,L3) must stay in phase");
            assertEquals(dL1, dL3, 1.0e-4F, "Tetrapod Group A left pair (L2,L4) must stay in phase");
            assertEquals(dR0, dL0, 1.0e-4F, "Opposite front legs (R1,L1) must alternate (dR0 == dL0 in mirrored coords)");

            // Strict monotonic non-collision yaw separation across adjacent legs (>= 0.06 rad)
            for (int i = 0; i < 3; i++) {
                float gapR = rFemurs[i + 1].yRot - rFemurs[i].yRot;
                float gapL = lFemurs[i].yRot - lFemurs[i + 1].yRot;
                assertTrue(gapR >= 0.06F,
                        "Right legs R" + (i + 1) + "/R" + (i + 2) + " too close/crossing at step " + step
                                + ": gap=" + gapR + " rad");
                assertTrue(gapL >= 0.06F,
                        "Left legs L" + (i + 1) + "/L" + (i + 2) + " too close/crossing at step " + step
                                + ": gap=" + gapL + " rad");
            }

            // Evaluate real MC 26.4 PoseStack 3D coordinates for all 8 legs
            float[][][] rPts = new float[4][][];
            float[][][] lPts = new float[4][][];
            for (int i = 0; i < 4; i++) {
                rPts[i] = evalWeaverLegWorldPoints(body, rFemurs[i], rTibias[i], -7.5F, 11.0F);
                lPts[i] = evalWeaverLegWorldPoints(body, lFemurs[i], lTibias[i], 7.5F, 11.0F);

                // Every tibia remains strictly outward-splaying throughout the full stride
                float rOut = radialDistXZ(rPts[i][0], rPts[i][2]) - radialDistXZ(rPts[i][0], rPts[i][1]);
                float lOut = radialDistXZ(lPts[i][0], lPts[i][2]) - radialDistXZ(lPts[i][0], lPts[i][1]);
                assertTrue(rOut >= 1.5F,
                        "Right tibia R" + (i + 1) + " bent inward at step " + step + ": out=" + rOut);
                assertTrue(lOut >= 1.5F,
                        "Left tibia L" + (i + 1) + " bent inward at step " + step + ": out=" + lOut);
            }

            // 3D segment clearance across adjacent outer femurs & tibias (never scissor/clip)
            for (int i = 0; i < 3; i++) {
                float minDistR = minAdjacentLegDistance3d(rPts[i], rPts[i + 1]);
                float minDistL = minAdjacentLegDistance3d(lPts[i], lPts[i + 1]);
                assertTrue(minDistR >= 1.95F,
                        "3D collision between R" + (i + 1) + " and R" + (i + 2) + " at step " + step
                                + ": dist=" + minDistR);
                assertTrue(minDistL >= 1.95F,
                        "3D collision between L" + (i + 1) + " and L" + (i + 2) + " at step " + step
                                + ": dist=" + minDistL);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void verifyOutlinerAgainstBakedPart(
            String mobId,
            JsonArray outlinerNodes,
            ModelPart parentPart,
            float parentCumX,
            float parentCumY,
            float parentCumZ,
            Map<String, JsonObject> elemsByUuid,
            BufferedImage diffuse,
            int[] counts) {
        for (JsonElement nodeEl : outlinerNodes) {
            if (!nodeEl.isJsonObject()) {
                continue;
            }
            JsonObject bone = nodeEl.getAsJsonObject();
            String boneName = bone.get("name").getAsString();
            assertTrue(parentPart.hasChild(boneName),
                    "Compiled Java EntityModel missing bone '" + boneName + "' declared in " + mobId + ".bbmodel");
            counts[0]++;

            ModelPart part = parentPart.getChild(boneName);
            PartPose pose = part.getInitialPose();
            float cumX = parentCumX + pose.x();
            float cumY = parentCumY + pose.y();
            float cumZ = parentCumZ + pose.z();

            // Verify 1:1 world-space pivot parity: Blockbench modded_entity origin = (cumX, 24 - cumY, cumZ)
            JsonArray bbOrigin = bone.getAsJsonArray("origin");
            assertEquals(cumX, bbOrigin.get(0).getAsFloat(), 0.02F,
                    "Pivot X mismatch on " + mobId + "." + boneName);
            assertEquals(24.0F - cumY, bbOrigin.get(1).getAsFloat(), 0.02F,
                    "Pivot Y mismatch on " + mobId + "." + boneName);
            assertEquals(cumZ, bbOrigin.get(2).getAsFloat(), 0.02F,
                    "Pivot Z mismatch on " + mobId + "." + boneName);

            // Verify 1:1 bone rotation parity when Blockbench bone specifies rest rotation
            if (bone.has("rotation") && bone.get("rotation").isJsonArray()) {
                JsonArray bbRot = bone.getAsJsonArray("rotation");
                assertEquals((float) -Math.toDegrees(pose.xRot()), bbRot.get(0).getAsFloat(), 0.15F,
                        "Rotation X mismatch on " + mobId + "." + boneName);
                assertEquals((float) -Math.toDegrees(pose.yRot()), bbRot.get(1).getAsFloat(), 0.15F,
                        "Rotation Y mismatch on " + mobId + "." + boneName);
                assertEquals((float) Math.toDegrees(pose.zRot()), bbRot.get(2).getAsFloat(), 0.15F,
                        "Rotation Z mismatch on " + mobId + "." + boneName);
            }

            List<String> bbCubeUuids = new ArrayList<>();
            JsonArray childNodes = new JsonArray();
            if (bone.has("children") && bone.get("children").isJsonArray()) {
                for (JsonElement ch : bone.getAsJsonArray("children")) {
                    if (ch.isJsonPrimitive()) {
                        bbCubeUuids.add(ch.getAsString());
                    } else if (ch.isJsonObject()) {
                        childNodes.add(ch);
                    }
                }
            }

            List<ModelPart.Cube> directCubes = new ArrayList<>();
            part.visit(new PoseStack(), (stackPose, path, idx, cube) -> {
                if (path.isEmpty()) {
                    directCubes.add(cube);
                }
            });
            assertEquals(bbCubeUuids.size(), directCubes.size(),
                    "Cube count mismatch on " + mobId + "." + boneName);

            for (int i = 0; i < directCubes.size(); i++) {
                ModelPart.Cube jc = directCubes.get(i);
                JsonObject bc = elemsByUuid.get(bbCubeUuids.get(i));
                assertNotNull(bc, "Missing .bbmodel element UUID in " + mobId + "." + boneName);
                counts[1]++;

                JsonArray from = bc.getAsJsonArray("from");
                JsonArray to = bc.getAsJsonArray("to");
                assertEquals(cumX + jc.minX, from.get(0).getAsFloat(), 0.02F,
                        "Cube from.x mismatch on " + mobId + "." + boneName + "[" + i + "]");
                assertEquals(24.0F - (cumY + jc.maxY), from.get(1).getAsFloat(), 0.02F,
                        "Cube from.y mismatch on " + mobId + "." + boneName + "[" + i + "]");
                assertEquals(cumZ + jc.minZ, from.get(2).getAsFloat(), 0.02F,
                        "Cube from.z mismatch on " + mobId + "." + boneName + "[" + i + "]");
                assertEquals(cumX + jc.maxX, to.get(0).getAsFloat(), 0.02F,
                        "Cube to.x mismatch on " + mobId + "." + boneName + "[" + i + "]");
                assertEquals(24.0F - (cumY + jc.minY), to.get(1).getAsFloat(), 0.02F,
                        "Cube to.y mismatch on " + mobId + "." + boneName + "[" + i + "]");
                assertEquals(cumZ + jc.maxZ, to.get(2).getAsFloat(), 0.02F,
                        "Cube to.z mismatch on " + mobId + "." + boneName + "[" + i + "]");

                // Assert zero transparent/unpainted texels on all 6 mapped box-UV faces in diffuse PNG
                JsonArray uv = bc.getAsJsonArray("uv_offset");
                int u = uv.get(0).getAsInt();
                int v = uv.get(1).getAsInt();
                int w = Math.round(jc.maxX - jc.minX);
                int h = Math.round(jc.maxY - jc.minY);
                int d = Math.round(jc.maxZ - jc.minZ);
                int[][] faceRects = {
                        {u + d, v, w, d},
                        {u + d + w, v, w, d},
                        {u, v + d, d, h},
                        {u + d, v + d, w, h},
                        {u + d + w, v + d, d, h},
                        {u + 2 * d + w, v + d, w, h}
                };
                for (int[] rect : faceRects) {
                    for (int py = rect[1]; py < rect[1] + rect[3]; py++) {
                        for (int px = rect[0]; px < rect[0] + rect[2]; px++) {
                            int alpha = (diffuse.getRGB(px, py) >>> 24) & 0xFF;
                            assertTrue(alpha > 0,
                                    "Unpainted transparent UV pixel (" + px + "," + py + ") on "
                                            + mobId + "." + boneName + "[" + i + "]");
                        }
                    }
                }
            }

            if (!childNodes.isEmpty()) {
                verifyOutlinerAgainstBakedPart(
                        mobId, childNodes, part, cumX, cumY, cumZ, elemsByUuid, diffuse, counts);
            }
        }
    }

    private static void collectOutlinerRefs(JsonArray arr, Set<String> uuids, Set<String> boneNames) {
        for (JsonElement el : arr) {
            if (el.isJsonPrimitive()) {
                uuids.add(el.getAsString());
            } else if (el.isJsonObject()) {
                JsonObject bone = el.getAsJsonObject();
                if (bone.has("name")) {
                    boneNames.add(bone.get("name").getAsString());
                }
                if (bone.has("children") && bone.get("children").isJsonArray()) {
                    collectOutlinerRefs(bone.getAsJsonArray("children"), uuids, boneNames);
                }
            }
        }
    }

    private static void assertAllPartsFinite(String context, List<ModelPart> parts) {
        assertFalse(parts.isEmpty(), "Model has zero parts: " + context);
        for (ModelPart p : parts) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z),
                    "Non-finite position in " + context);
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot),
                    "Non-finite rotation in " + context);
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale),
                    "Non-finite scale in " + context);
        }
    }

    private static int[] readPngDimsFromBytes(byte[] bytes, String label) {
        assertTrue(bytes.length >= 24, "PNG too short: " + label);
        assertEquals((byte) 0x89, bytes[0], "Bad PNG magic[0]: " + label);
        assertEquals((byte) 0x50, bytes[1], "Bad PNG magic[1]: " + label);
        assertEquals((byte) 0x4E, bytes[2], "Bad PNG magic[2]: " + label);
        assertEquals((byte) 0x47, bytes[3], "Bad PNG magic[3]: " + label);
        ByteBuffer buf = ByteBuffer.wrap(bytes, 16, 8);
        return new int[]{buf.getInt(), buf.getInt()};
    }

    private static void assertWeaverRestLeg(String legName, float bodyY, float[][] pts) {
        float[] sock = pts[0];
        float[] knee = pts[1];
        float[] foot = pts[2];
        assertTrue(knee[1] < bodyY - 3.0F,
                legName + " knee must arch high above body: kneeY=" + knee[1] + ", bodyY=" + bodyY);
        assertTrue(foot[1] >= 23.75F && foot[1] <= 24.25F,
                legName + " foot must rest cleanly at ground Y=24.0, got " + foot[1]);
        float outward = radialDistXZ(sock, foot) - radialDistXZ(sock, knee);
        assertTrue(outward >= 2.5F,
                legName + " tibia must splay cleanly outward (not inward under belly): outward=" + outward);
    }

    private static float[][] evalWeaverLegWorldPoints(
            ModelPart body, ModelPart femur, ModelPart tibia, float kneeLocalX, float tibiaLenY) {
        PoseStack stack = new PoseStack();
        stack.pushPose();
        body.translateAndRotate(stack);
        femur.translateAndRotate(stack);
        float[] sock = transformModelPoint(stack.last().pose(), 0.0F, 0.0F, 0.0F);
        float[] knee = transformModelPoint(stack.last().pose(), kneeLocalX, 0.0F, 0.0F);
        tibia.translateAndRotate(stack);
        float[] foot = transformModelPoint(stack.last().pose(), 0.0F, tibiaLenY, 0.0F);
        stack.popPose();
        return new float[][]{sock, knee, foot};
    }

    private static float[] transformModelPoint(Matrix4f mat, float px, float py, float pz) {
        Vector4f v = new Vector4f(px / 16.0F, py / 16.0F, pz / 16.0F, 1.0F);
        mat.transform(v);
        return new float[]{v.x * 16.0F, v.y * 16.0F, v.z * 16.0F};
    }

    private static float radialDistXZ(float[] origin, float[] pt) {
        float dx = pt[0] - origin[0];
        float dz = pt[2] - origin[2];
        return (float) Math.hypot(dx, dz);
    }

    private static float minAdjacentLegDistance3d(float[][] legA, float[][] legB) {
        float[] femA0 = lerp3(legA[0], legA[1], 0.25F);
        float[] femB0 = lerp3(legB[0], legB[1], 0.25F);
        float d1 = segmentDistance3d(femA0, legA[1], femB0, legB[1]);
        float d2 = segmentDistance3d(legA[0], legA[1], legB[1], legB[2]);
        float d3 = segmentDistance3d(legA[1], legA[2], legB[0], legB[1]);
        float d4 = segmentDistance3d(legA[1], legA[2], legB[1], legB[2]);
        return Math.min(Math.min(d1, d2), Math.min(d3, d4));
    }

    private static float[] lerp3(float[] a, float[] b, float t) {
        return new float[]{
                a[0] + (b[0] - a[0]) * t,
                a[1] + (b[1] - a[1]) * t,
                a[2] + (b[2] - a[2]) * t
        };
    }

    private static float segmentDistance3d(float[] p1, float[] p2, float[] q1, float[] q2) {
        double ux = p2[0] - p1[0], uy = p2[1] - p1[1], uz = p2[2] - p1[2];
        double vx = q2[0] - q1[0], vy = q2[1] - q1[1], vz = q2[2] - q1[2];
        double wx = p1[0] - q1[0], wy = p1[1] - q1[1], wz = p1[2] - q1[2];
        double a = ux * ux + uy * uy + uz * uz;
        double b = ux * vx + uy * vy + uz * vz;
        double c = vx * vx + vy * vy + vz * vz;
        double d = ux * wx + uy * wy + uz * wz;
        double e = vx * wx + vy * wy + vz * wz;
        double denom = a * c - b * b;
        double sN, sD = denom;
        double tN, tD = denom;
        if (denom < 1.0e-8) {
            sN = 0.0;
            sD = 1.0;
            tN = e;
            tD = c;
        } else {
            sN = b * e - c * d;
            tN = a * e - b * d;
            if (sN < 0.0) {
                sN = 0.0;
                tN = e;
                tD = c;
            } else if (sN > sD) {
                sN = sD;
                tN = e + b;
                tD = c;
            }
        }
        if (tN < 0.0) {
            tN = 0.0;
            if (-d < 0.0) {
                sN = 0.0;
            } else if (-d > a) {
                sN = sD;
            } else {
                sN = -d;
                sD = a;
            }
        } else if (tN > tD) {
            tN = tD;
            if (-d + b < 0.0) {
                sN = 0.0;
            } else if (-d + b > a) {
                sN = sD;
            } else {
                sN = -d + b;
                sD = a;
            }
        }
        double sc = Math.abs(sN) < 1.0e-8 ? 0.0 : sN / sD;
        double tc = Math.abs(tN) < 1.0e-8 ? 0.0 : tN / tD;
        double dx = wx + sc * ux - tc * vx;
        double dy = wy + sc * uy - tc * vy;
        double dz = wz + sc * uz - tc * vz;
        return (float) Math.sqrt(dx * dx + dy * dy + dz * dz);
    }
}
