package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.boss.AbyssalTentacleSovereignEntity;
import com.latexcraft.v2.mob.v3.boss.client.AbyssalTentacleSovereignModel;
import com.latexcraft.v2.mob.v3.boss.client.AbyssalTentacleSovereignRenderState;
import com.mojang.blaze3d.vertex.PoseStack;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Track E Boss 1 ({@code latexcraft:abyssal_tentacle_sovereign}):
 * 24-bone articulated tentacle model baking, 200-tick multi-phase finite animation sweep,
 * 128x128 diffuse &amp; Bliss-calibrated emissive textures, MC 26.4 boss loot table, and boss
 * contract invariants.
 */
class AbyssalTentacleSovereignTest {

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        modRoot = cursor;
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void modelBakesAll24TentacleBonesAndAnimatesFiniteAcross200TicksAndAllBossPhases() {
        assertEquals("latexcraft:abyssal_tentacle_sovereign",
                AbyssalTentacleSovereignModel.LAYER_LOCATION.model().toString());
        assertEquals("main", AbyssalTentacleSovereignModel.LAYER_LOCATION.layer());

        ModelPart bakedRoot = AbyssalTentacleSovereignModel.createBodyLayer().bakeRoot();
        AbyssalTentacleSovereignModel model = new AbyssalTentacleSovereignModel(bakedRoot);

        // Verify all 8 x 3 = 24 articulated tentacle bones + crown/arms/jaw exist cleanly
        ModelPart modelRoot = bakedRoot.getChild("root");
        ModelPart pelvis = modelRoot.getChild("pelvis");
        ModelPart torso = pelvis.getChild("torso");
        ModelPart head = torso.getChild("neck").getChild("head");
        assertTrue(head.hasChild("crown_horn_right"));
        assertTrue(head.hasChild("crown_horn_left"));
        assertTrue(head.hasChild("jaw"));
        assertTrue(torso.hasChild("right_arm") && torso.hasChild("left_arm"));

        int tentacleBoneCount = 0;
        for (int i = 0; i < 8; i++) {
            ModelPart parent = (i < 4) ? pelvis : torso;
            ModelPart base = parent.getChild("tentacle_" + i + "_base");
            ModelPart mid = base.getChild("tentacle_" + i + "_mid");
            ModelPart tip = mid.getChild("tentacle_" + i + "_tip");
            assertNotNull(tip);
            tentacleBoneCount += 3;
        }
        assertEquals(24, tentacleBoneCount, "Expected exactly 8 x 3 = 24 articulated tentacle bones");

        // Count total baked cubes (47 zero-overlap cubes)
        int[] cubeCount = {0};
        bakedRoot.visit(new PoseStack(), (pose, path, idx, cube) -> cubeCount[0]++);
        assertEquals(47, cubeCount[0], "Expected all 47 sovereign geometry cubes");

        // Verify distinct Phase 1 idle vs Phase 2 slam & death poses
        AbyssalTentacleSovereignRenderState idleState = new AbyssalTentacleSovereignRenderState();
        idleState.ageInTicks = 10.0F;
        model.setupAnim(idleState);
        float idleT4X = torso.getChild("tentacle_4_base").xRot;
        float idlePelvisY = pelvis.y;

        AbyssalTentacleSovereignRenderState slamState = new AbyssalTentacleSovereignRenderState();
        slamState.ageInTicks = 10.0F;
        slamState.phase2Enraged = true;
        slamState.slamProgress = 0.5F;
        model.setupAnim(slamState);
        assertTrue(torso.getChild("tentacle_4_base").xRot > idleT4X + 0.8F,
                "Tentacle slam must whip dorsal tentacles sharply forward");

        AbyssalTentacleSovereignRenderState deathState = new AbyssalTentacleSovereignRenderState();
        deathState.ageInTicks = 10.0F;
        deathState.deathTime = 20.0F;
        model.setupAnim(deathState);
        assertTrue(pelvis.y > idlePelvisY + 8.0F, "Death collapse must lower sovereign mantle toward floor");

        // Sweep 200 ticks across Phase 1, Phase 2 enraged, vortex, slam, pulse, shockwave, roar & NaN
        for (int t = 0; t <= 200; t++) {
            AbyssalTentacleSovereignRenderState s = new AbyssalTentacleSovereignRenderState();
            s.ageInTicks = (t == 0) ? Float.NaN : (float) t;
            s.walkAnimationPos = (t == 1) ? Float.POSITIVE_INFINITY : t * 0.45F;
            s.walkAnimationSpeed = (t % 5) * 0.25F;
            s.yRot = -60.0F + (t % 120);
            s.xRot = -30.0F + (t % 60);
            s.phase2Enraged = (t >= 100);
            s.vortexActive = (t >= 110 && t <= 160);
            s.windupProgress = (t % 25 < 10) ? ((t % 25) / 10.0F) : 0.0F;
            s.slamProgress = (t % 30 < 15) ? ((t % 30) / 15.0F) : 0.0F;
            s.pulseProgress = (t % 40 < 12) ? ((t % 40) / 12.0F) : 0.0F;
            s.shockwaveProgress = (t >= 100 && t % 35 < 16) ? ((t % 35) / 16.0F) : 0.0F;
            s.roarProgress = (t >= 95 && t <= 115) ? ((t - 95) / 20.0F) : 0.0F;
            s.deathTime = (t >= 185) ? (t - 185) : 0.0F;

            model.setupAnim(s);
            assertAllPartsFinite("AbyssalTentacleSovereignModel(tick=" + t + ")", model.allParts());
        }
    }

    @Test
    void sovereign128x128DiffuseAndBlissEmissiveTexturesAreValidAndCalibrated() throws IOException {
        Path diffPath = assetsRoot.resolve("textures/entity/v3/abyssal_tentacle_sovereign.png");
        Path eyesPath = assetsRoot.resolve("textures/entity/v3/abyssal_tentacle_sovereign_eyes.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing 128x128 diffuse texture: " + diffPath);
        assertTrue(Files.isRegularFile(eyesPath), "Missing 128x128 emissive texture: " + eyesPath);

        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage eyes = ImageIO.read(eyesPath.toFile());
        assertNotNull(diff);
        assertNotNull(eyes);
        assertEquals(128, diff.getWidth());
        assertEquals(128, diff.getHeight());
        assertEquals(128, eyes.getWidth());
        assertEquals(128, eyes.getHeight());

        int diffVis = 0;
        int eyesVis = 0;
        int maxEmRgb = 0;
        int overBloom = 0;
        for (int y = 0; y < 128; y++) {
            for (int x = 0; x < 128; x++) {
                if (((diff.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                    diffVis++;
                }
                int argb = eyes.getRGB(x, y);
                if (((argb >>> 24) & 0xFF) > 0) {
                    eyesVis++;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    maxEmRgb = Math.max(maxEmRgb, Math.max(r, Math.max(g, b)));
                    double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                    if (lum > 210.0) {
                        overBloom++;
                    }
                }
            }
        }
        assertTrue(diffVis >= 7000, "Expected rich 128x128 boss atlas coverage, got " + diffVis);
        assertTrue(eyesVis >= 40, "Expected emissive crown/core/eye pixels, got " + eyesVis);
        assertTrue(maxEmRgb <= 232, "Emissive exceeds Bliss anti-clipping cap 232: " + maxEmRgb);
        assertEquals(0, overBloom, "Emissive contains over-blooming pixels (luma > 210)");
    }

    @Test
    void sovereignLootTableAndBossContractsHold() throws IOException {
        Path lootPath = dataRoot.resolve("loot_table/entities/abyssal_tentacle_sovereign.json");
        assertTrue(Files.isRegularFile(lootPath), "Missing boss loot table: " + lootPath);
        String raw = Files.readString(lootPath, StandardCharsets.UTF_8);
        assertFalse(raw.contains("latex_tree_seeds"), "latex_tree_seeds remain exclusive to latex_leviathan");

        JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", root.get("type").getAsString());
        assertEquals("latexcraft:entities/abyssal_tentacle_sovereign", root.get("random_sequence").getAsString());
        JsonArray pools = root.getAsJsonArray("pools");
        assertNotNull(pools);
        assertTrue(pools.size() >= 4, "Expected rich multi-pool boss loot table");
        assertTrue(raw.contains("latexcraft:sovereign_abyssal_crown"),
                "Boss loot table must drop guaranteed latexcraft:sovereign_abyssal_crown");

        // Boss numeric & combat math contracts
        assertEquals(320.0, AbyssalTentacleSovereignEntity.MAX_HEALTH, 1e-6);
        assertEquals(0.85, AbyssalTentacleSovereignEntity.KNOCKBACK_RESISTANCE, 1e-6);
        assertFalse(AbyssalTentacleSovereignEntity.isBelowPhase2Threshold(0.50F));
        assertTrue(AbyssalTentacleSovereignEntity.isBelowPhase2Threshold(0.49F));
        assertEquals(15.0F, AbyssalTentacleSovereignEntity.computeRadialFalloffDamage(15.0F, 0.0, 10.0), 1e-4F);
        assertEquals(0.0F, AbyssalTentacleSovereignEntity.computeRadialFalloffDamage(15.0F, 10.0, 10.0), 1e-4F);

        // Dedicated-server safety & persistence contract on entity source
        String entitySrc = Files.readString(
                modRoot.resolve("src/main/java/com/latexcraft/v2/mob/v3/boss/AbyssalTentacleSovereignEntity.java"),
                StandardCharsets.UTF_8);
        assertFalse(entitySrc.contains("net.minecraft.client."), "Entity class must be 100% dedicated-server safe");
        assertFalse(entitySrc.contains("SoundEvents."), "Entity must wire custom ModSoundsV2/ModSounds only");
        assertTrue(entitySrc.contains("BossEvent.BossBarColor.PURPLE"));
        assertTrue(entitySrc.contains("BossEvent.BossBarOverlay.NOTCHED_10"));
        assertTrue(entitySrc.contains("public boolean removeWhenFarAway(double") && entitySrc.contains("return false;"));
    }

    private static void assertAllPartsFinite(String ctx, List<ModelPart> parts) {
        assertFalse(parts.isEmpty(), "Empty part list for " + ctx);
        for (ModelPart p : parts) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z),
                    "Non-finite position in " + ctx);
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot),
                    "Non-finite rotation in " + ctx);
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale),
                    "Non-finite scale in " + ctx);
        }
    }
}
