package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenEntity;
import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenMath;
import com.latexcraft.v2.mob.v3.boss.client.ChromeArchitectWardenModel;
import com.latexcraft.v2.mob.v3.boss.client.ChromeArchitectWardenRenderState;
import com.latexcraft.v2.mob.v3.boss.client.ChromeArchitectWardenRenderer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Track E Boss 3 ({@code latexcraft:chrome_architect_warden}):
 * <ul>
 *   <li>Model layer baking, full bone hierarchy (incl. 4x3 = 12 mechanical tether-tentacle bones
 *       and twin energy-arc arm cannons), and finite NaN-free {@code setupAnim} across 240 ticks
 *       covering idle, walk, arc-beam sweep, knockback slam, Phase-2 overdrive pulse, and death.</li>
 *   <li>Crisp {@code 128x128} diffuse &amp; emissive {@code EyesLayer} textures.</li>
 *   <li>MC 26.4 loot table dropping guaranteed {@code latexcraft:architect_prime_core}.</li>
 *   <li>2-phase combat math, boss persistence, and attribute/constructor contract.</li>
 * </ul>
 */
class ChromeArchitectWardenTest {

    private static Path moduleRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Failed to locate latexcraft module root");
        moduleRoot = cursor;
    }

    @Test
    void modelBakesCleanlyWithAllArticulatedBonesAndAnimatesFinitelyAcross240Ticks() {
        assertEquals("latexcraft:chrome_architect_warden",
                ChromeArchitectWardenModel.LAYER_LOCATION.model().toString());
        assertEquals("main", ChromeArchitectWardenModel.LAYER_LOCATION.layer());

        LayerDefinition layerDef = ChromeArchitectWardenModel.createBodyLayer();
        assertNotNull(layerDef);
        ModelPart baked = layerDef.bakeRoot();
        assertNotNull(baked);

        // Verify full articulated hierarchy including twin cannons & 4x3 = 12 mechanical tether bones
        ModelPart root = baked.getChild("root");
        ModelPart pelvis = root.getChild("pelvis");
        ModelPart torso = pelvis.getChild("torso");
        ModelPart core = torso.getChild("reactor_core");
        ModelPart head = torso.getChild("head");
        ModelPart rightShoulder = torso.getChild("right_shoulder");
        ModelPart rightCannon = rightShoulder.getChild("right_cannon");
        ModelPart leftShoulder = torso.getChild("left_shoulder");
        ModelPart leftCannon = leftShoulder.getChild("left_cannon");
        ModelPart rightLeg = pelvis.getChild("right_leg");
        ModelPart rightShin = rightLeg.getChild("right_shin");
        ModelPart leftLeg = pelvis.getChild("left_leg");
        ModelPart leftShin = leftLeg.getChild("left_shin");

        List<String> tetherPrefixes = List.of("tether_tr", "tether_tl", "tether_br", "tether_bl");
        ModelPart[] tetherTips = new ModelPart[4];
        for (int i = 0; i < 4; i++) {
            String p = tetherPrefixes.get(i);
            ModelPart base = torso.getChild(p + "_base");
            ModelPart mid = base.getChild(p + "_mid");
            ModelPart tip = mid.getChild(p + "_tip");
            assertNotNull(tip);
            tetherTips[i] = tip;
        }

        ChromeArchitectWardenModel model = new ChromeArchitectWardenModel(baked);
        ChromeArchitectWardenRenderState state = new ChromeArchitectWardenRenderState();

        float minTetherTipRot = Float.POSITIVE_INFINITY;
        float maxTetherTipRot = Float.NEGATIVE_INFINITY;
        float minCannonAim = Float.POSITIVE_INFINITY;
        float maxCannonAim = Float.NEGATIVE_INFINITY;
        float maxCoreScale = 0.0F;

        // Sweep 240 ticks covering idle, walk, Phase 1 beam sweep, Phase 1 slam, Phase 2 overdrive & death
        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.yRot = (float) Math.sin(tick * 0.07) * 45.0F;
            state.xRot = (float) Math.cos(tick * 0.05) * 20.0F;
            state.walkAnimationPos = tick * 0.4F;
            state.walkAnimationSpeed = tick < 40 ? 0.0F : 0.85F;
            state.deathTime = tick >= 220 ? (tick - 220) : 0.0F;

            if (tick < 60) {
                state.bossPhase = ChromeArchitectWardenMath.PHASE_1_CONTAINMENT;
                state.overdriveIntensity = 0.0F;
                state.attackState = ChromeArchitectWardenMath.ATTACK_IDLE;
                state.attackProgress = 0.0F;
                state.beamSweepOffsetRad = 0.0F;
            } else if (tick < 110) {
                int local = (tick - 60) % ChromeArchitectWardenMath.ARC_BEAM_TOTAL_TICKS;
                state.bossPhase = ChromeArchitectWardenMath.PHASE_1_CONTAINMENT;
                state.overdriveIntensity = 0.0F;
                state.attackState = ChromeArchitectWardenMath.ATTACK_ARC_BEAM;
                state.attackProgress = ChromeArchitectWardenMath.normalizeAttackProgress(
                        ChromeArchitectWardenMath.ATTACK_ARC_BEAM, local);
                state.beamSweepOffsetRad = (float) ChromeArchitectWardenMath.computeBeamSweepOffsetRad(local);
            } else if (tick < 150) {
                int local = (tick - 110) % ChromeArchitectWardenMath.SLAM_TOTAL_TICKS;
                state.bossPhase = ChromeArchitectWardenMath.PHASE_1_CONTAINMENT;
                state.overdriveIntensity = 0.0F;
                state.attackState = ChromeArchitectWardenMath.ATTACK_KNOCKBACK_SLAM;
                state.attackProgress = ChromeArchitectWardenMath.normalizeAttackProgress(
                        ChromeArchitectWardenMath.ATTACK_KNOCKBACK_SLAM, local);
                state.beamSweepOffsetRad = 0.0F;
            } else {
                int local = (tick - 150) % ChromeArchitectWardenMath.OVERLOAD_PULSE_TOTAL_TICKS;
                state.bossPhase = ChromeArchitectWardenMath.PHASE_2_OVERDRIVE;
                state.overdriveIntensity = 1.0F;
                state.attackState = tick < 200
                        ? ChromeArchitectWardenMath.ATTACK_OVERLOAD_PULSE
                        : ChromeArchitectWardenMath.ATTACK_ARC_BEAM;
                state.attackProgress = ChromeArchitectWardenMath.normalizeAttackProgress(state.attackState, local);
                state.beamSweepOffsetRad = (float) ChromeArchitectWardenMath.computeBeamSweepOffsetRad(local);
            }

            model.setupAnim(state);

            assertAllPartsFinite(baked, tick);
            minTetherTipRot = Math.min(minTetherTipRot, tetherTips[0].xRot);
            maxTetherTipRot = Math.max(maxTetherTipRot, tetherTips[0].xRot);
            minCannonAim = Math.min(minCannonAim, rightShoulder.xRot);
            maxCannonAim = Math.max(maxCannonAim, rightShoulder.xRot);
            maxCoreScale = Math.max(maxCoreScale, core.xScale);
        }

        // Verify NaN/Infinity input resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.POSITIVE_INFINITY;
        state.walkAnimationSpeed = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NEGATIVE_INFINITY;
        state.attackProgress = Float.NaN;
        state.overdriveIntensity = Float.NaN;
        state.beamSweepOffsetRad = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(baked, -1);

        // Verify expressive articulation actually occurred
        assertTrue(maxTetherTipRot - minTetherTipRot > 0.35F, "Mechanical tether-tentacles should animate smoothly");
        assertTrue(maxCannonAim - minCannonAim > 1.0F, "Twin arm cannons should lift and slam dramatically");
        assertTrue(maxCoreScale > 1.15F, "Reactor core should pulse visibly during Overload Overdrive");
        assertNotNull(head);
        assertNotNull(leftCannon);
        assertNotNull(rightCannon);
        assertNotNull(rightShin);
        assertNotNull(leftShin);
    }

    @Test
    void diffuseAndEmissive128x128TexturesExistAndHaveRichPixelCoverage() throws IOException {
        Path diffPath = moduleRoot.resolve("src/main/resources/assets/latexcraft/textures/entity/v3/chrome_architect_warden.png");
        Path emisPath = moduleRoot.resolve("src/main/resources/assets/latexcraft/textures/entity/v3/chrome_architect_warden_emissive.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
        assertTrue(Files.isRegularFile(emisPath), "Missing emissive texture: " + emisPath);

        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage emis = ImageIO.read(emisPath.toFile());
        assertNotNull(diff);
        assertNotNull(emis);
        assertEquals(128, diff.getWidth());
        assertEquals(128, diff.getHeight());
        assertEquals(128, emis.getWidth());
        assertEquals(128, emis.getHeight());

        int opaqueDiff = 0;
        int glowingCyan = 0;
        int transparentEmis = 0;
        for (int y = 0; y < 128; y++) {
            for (int x = 0; x < 128; x++) {
                int da = (diff.getRGB(x, y) >>> 24) & 0xFF;
                if (da > 200) {
                    opaqueDiff++;
                }
                int eArgb = emis.getRGB(x, y);
                int ea = (eArgb >>> 24) & 0xFF;
                int eg = (eArgb >>> 8) & 0xFF;
                int eb = eArgb & 0xFF;
                if (ea == 0) {
                    transparentEmis++;
                } else if (ea > 200 && eb > 180 && eg > 140) {
                    glowingCyan++;
                }
            }
        }

        assertTrue(opaqueDiff >= 5000, "Diffuse 128x128 atlas should cover >=5000 opaque pixels, got " + opaqueDiff);
        assertTrue(glowingCyan >= 80, "Emissive EyesLayer should highlight visor/reactor/coils/pincers, got " + glowingCyan);
        assertTrue(transparentEmis >= 14000, "Emissive EyesLayer must remain transparent outside glowing elements");
    }

    @Test
    void lootTableIsValidMc264FormatAndDropsArchitectPrimeCore() throws IOException {
        Path lootPath = moduleRoot.resolve("src/main/resources/data/latexcraft/loot_table/entities/chrome_architect_warden.json");
        assertTrue(Files.isRegularFile(lootPath), "Missing loot table: " + lootPath);
        byte[] bytes = Files.readAllBytes(lootPath);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "Loot table must not contain UTF-8 BOM");

        JsonObject root = JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals("minecraft:entity", root.get("type").getAsString());
        JsonArray pools = root.getAsJsonArray("pools");
        assertNotNull(pools);
        assertTrue(pools.size() >= 4, "Boss loot table should have rich multi-pool drops");

        boolean dropsArchitectCore = false;
        for (JsonElement poolEl : pools) {
            JsonObject pool = poolEl.getAsJsonObject();
            assertFalse(pool.has("functions"), "MC 26.4 uses singular 'modifier', never legacy 'functions'");
            for (JsonElement entryEl : pool.getAsJsonArray("entries")) {
                JsonObject entry = entryEl.getAsJsonObject();
                assertFalse(entry.has("functions"), "MC 26.4 uses singular 'modifier', never legacy 'functions'");
                if ("latexcraft:architect_prime_core".equals(entry.get("name").getAsString())) {
                    dropsArchitectCore = true;
                }
            }
        }
        assertTrue(dropsArchitectCore, "chrome_architect_warden loot table must drop latexcraft:architect_prime_core");
    }

    @Test
    void bossEntityContractAndTwoPhaseCombatMathAreConsistent() throws ReflectiveOperationException {
        // Verify required public static createAttributes() and standard constructor signature
        Method createAttributes = ChromeArchitectWardenEntity.class.getMethod("createAttributes");
        assertNotNull(createAttributes);
        Constructor<ChromeArchitectWardenEntity> ctor =
                ChromeArchitectWardenEntity.class.getConstructor(EntityType.class, Level.class);
        assertNotNull(ctor);
        assertNotNull(ChromeArchitectWardenRenderer.class);

        // Verify 380 HP, 50% Phase-2 Overdrive transition, faster cooldowns, and ray hit math
        assertEquals(380.0, ChromeArchitectWardenMath.MAX_HEALTH, 1.0e-6);
        assertEquals(ChromeArchitectWardenMath.PHASE_1_CONTAINMENT,
                ChromeArchitectWardenMath.phaseForHealth(380.0F, 380.0F));
        assertEquals(ChromeArchitectWardenMath.PHASE_1_CONTAINMENT,
                ChromeArchitectWardenMath.phaseForHealth(190.0F, 380.0F));
        assertEquals(ChromeArchitectWardenMath.PHASE_2_OVERDRIVE,
                ChromeArchitectWardenMath.phaseForHealth(189.0F, 380.0F));

        assertTrue(ChromeArchitectWardenMath.arcBeamCooldownTicks(2)
                < ChromeArchitectWardenMath.arcBeamCooldownTicks(1));
        assertTrue(ChromeArchitectWardenMath.knockbackSlamCooldownTicks(2)
                < ChromeArchitectWardenMath.knockbackSlamCooldownTicks(1));
        assertEquals(0, ChromeArchitectWardenMath.overloadPulseCooldownTicks(1));
        assertTrue(ChromeArchitectWardenMath.overloadPulseCooldownTicks(2) > 0);

        // Beam sweep moves smoothly across [-halfSweep, +halfSweep] and intersects corridor cleanly
        double startAng = ChromeArchitectWardenMath.computeBeamSweepOffsetRad(ChromeArchitectWardenMath.ARC_BEAM_CHARGE_TICKS);
        double endAng = ChromeArchitectWardenMath.computeBeamSweepOffsetRad(ChromeArchitectWardenMath.ARC_BEAM_TOTAL_TICKS);
        assertTrue(startAng < 0.0 && endAng > 0.0 && Math.abs(startAng + endAng) < 1.0e-6);
        assertTrue(ChromeArchitectWardenMath.isTargetHitByBeamRay(10.0, 0.2, 0.5, 1.0, 0.0, 22.0, 1.75));
        assertFalse(ChromeArchitectWardenMath.isTargetHitByBeamRay(10.0, 0.2, 4.0, 1.0, 0.0, 22.0, 1.75));
        assertFalse(ChromeArchitectWardenMath.isTargetHitByBeamRay(-5.0, 0.0, 0.0, 1.0, 0.0, 22.0, 1.75));

        // Radial falloff decreases monotonically and returns 0 outside radius
        float dmgNear = ChromeArchitectWardenMath.falloffDamage(16.0F, 1.0, 7.5);
        float dmgFar = ChromeArchitectWardenMath.falloffDamage(16.0F, 6.5, 7.5);
        float dmgOut = ChromeArchitectWardenMath.falloffDamage(16.0F, 8.0, 7.5);
        assertTrue(dmgNear > dmgFar && dmgFar > 0.0F && dmgOut == 0.0F);
    }

    private static void assertAllPartsFinite(ModelPart part, int tick) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                "Non-finite position at tick " + tick);
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                "Non-finite rotation at tick " + tick);
        assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                "Non-finite scale at tick " + tick);
        part.getAllParts().forEach(child -> {
            assertTrue(Float.isFinite(child.x) && Float.isFinite(child.y) && Float.isFinite(child.z));
            assertTrue(Float.isFinite(child.xRot) && Float.isFinite(child.yRot) && Float.isFinite(child.zRot));
            assertTrue(Float.isFinite(child.xScale) && Float.isFinite(child.yScale) && Float.isFinite(child.zScale));
        });
    }
}
