package com.latexcraft.v2.mob.v6;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothEntity;
import com.latexcraft.v2.mob.v6.boss.AbyssalTrenchBehemothMath;
import com.latexcraft.v2.mob.v6.boss.client.AbyssalTrenchBehemothModel;
import com.latexcraft.v2.mob.v6.boss.client.AbyssalTrenchBehemothRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Boss 7: {@code latexcraft:abyssal_trench_behemoth}.
 */
class AbyssalTrenchBehemothTest {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void combatStatsTwoPhaseThresholdsWhirlpoolInkPulseAndSonarShockwaveMathPassWithNaNSafety() {
        assertEquals("abyssal_trench_behemoth", AbyssalTrenchBehemothEntity.ENTITY_ID);
        assertEquals("behemoth_abyssal_fang", AbyssalTrenchBehemothMath.TROPHY_ID);
        assertEquals(480.0, AbyssalTrenchBehemothMath.MAX_HEALTH, 1.0E-6);
        assertEquals(2.8F, AbyssalTrenchBehemothMath.HITBOX_WIDTH, 1.0E-6F);
        assertEquals(2.4F, AbyssalTrenchBehemothMath.HITBOX_HEIGHT, 1.0E-6F);
        assertEquals(13.0, AbyssalTrenchBehemothMath.ARMOR, 1.0E-6);
        assertEquals(5.0, AbyssalTrenchBehemothMath.ARMOR_TOUGHNESS, 1.0E-6);
        assertEquals(0.95, AbyssalTrenchBehemothMath.KNOCKBACK_RESISTANCE, 1.0E-6);
        assertEquals(14.5, AbyssalTrenchBehemothMath.ATTACK_DAMAGE, 1.0E-6);

        assertFalse(AbyssalTrenchBehemothMath.isPhase2ThresholdReached(0.52F));
        assertTrue(AbyssalTrenchBehemothMath.isPhase2ThresholdReached(0.49F));
        assertFalse(AbyssalTrenchBehemothMath.isPhase2ThresholdReached(Float.NaN));

        // Whirlpool pull strengthens in Phase 2, scales down with KB resistance, stops outside radius
        double pullP1 = AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(7.0, 0.0, false);
        double pullP2 = AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(7.0, 0.0, true);
        double pullHeavy = AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(7.0, 0.9, false);
        assertTrue(pullP2 > pullP1 && pullP1 > pullHeavy && pullHeavy > 0.0);
        assertEquals(0.0, AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(1.5, 0.0, true));
        assertEquals(0.0, AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(15.0, 0.0, true));
        assertEquals(0.0, AbyssalTrenchBehemothMath.computeWhirlpoolPullSpeed(Double.NaN, 0.0, true));

        // Ink-Pulse radial falloff
        float inkNearP1 = AbyssalTrenchBehemothMath.computeInkPulseDamage(2.0, false);
        float inkNearP2 = AbyssalTrenchBehemothMath.computeInkPulseDamage(2.0, true);
        float inkFarP1 = AbyssalTrenchBehemothMath.computeInkPulseDamage(8.0, false);
        assertTrue(inkNearP2 > inkNearP1 && inkNearP1 > inkFarP1 && inkFarP1 > 0.0F);
        assertEquals(0.0F, AbyssalTrenchBehemothMath.computeInkPulseDamage(10.0, true));
        assertEquals(0.0F, AbyssalTrenchBehemothMath.computeInkPulseDamage(Double.NaN, false));

        // Sonar Shockwave: 360-deg inner core + wide forward cone out to 15 blocks
        assertTrue(AbyssalTrenchBehemothMath.isInSonarShockwave(0.0, -4.5, 0.0, 1.0)); // inner core hits behind too
        assertTrue(AbyssalTrenchBehemothMath.isInSonarShockwave(0.0, 12.0, 0.0, 1.0)); // forward cone
        assertTrue(AbyssalTrenchBehemothMath.isInSonarShockwave(8.0, 8.0, 0.0, 1.0)); // 45-deg forward cone
        assertFalse(AbyssalTrenchBehemothMath.isInSonarShockwave(0.0, -10.0, 0.0, 1.0)); // far behind excluded
        assertFalse(AbyssalTrenchBehemothMath.isInSonarShockwave(0.0, 16.0, 0.0, 1.0)); // outside outer radius
        assertFalse(AbyssalTrenchBehemothMath.isInSonarShockwave(Double.NaN, 5.0, 0.0, 1.0));

        float sonarInner = AbyssalTrenchBehemothMath.computeSonarShockwaveDamage(3.0, true);
        float sonarOuter = AbyssalTrenchBehemothMath.computeSonarShockwaveDamage(11.0, true);
        assertTrue(sonarInner > sonarOuter && sonarOuter > 5.0F);
        assertEquals(0.0F, AbyssalTrenchBehemothMath.computeSonarShockwaveDamage(16.0, true));
        assertEquals(0.0F, AbyssalTrenchBehemothMath.computeSonarShockwaveDamage(Double.NaN, true));
    }

    @Test
    void modelBakesWith32ArticulatedBonesAndAnimatesJawsSixTentaclesFinsAndTailAcross240Ticks() {
        assertEquals("latexcraft:abyssal_trench_behemoth", AbyssalTrenchBehemothModel.LAYER_LOCATION.model().toString());
        assertEquals("main", AbyssalTrenchBehemothModel.LAYER_LOCATION.layer());
        assertEquals(6, AbyssalTrenchBehemothModel.TENTACLE_COUNT);
        assertEquals(3, AbyssalTrenchBehemothModel.TENTACLE_SEGMENTS);
        assertTrue(AbyssalTrenchBehemothModel.ARTICULATED_BONE_COUNT >= 24);

        ModelPart root = AbyssalTrenchBehemothModel.createBodyLayer().bakeRoot();
        assertNotNull(root);

        int namedBones = root.getAllParts().size() - 1; // exclude synthetic root container
        assertTrue(namedBones >= 24, "Boss 7 must have 24+ articulated bones, got " + namedBones);
        assertEquals(AbyssalTrenchBehemothModel.ARTICULATED_BONE_COUNT, namedBones);

        AbyssalTrenchBehemothModel model = new AbyssalTrenchBehemothModel(root);
        AbyssalTrenchBehemothRenderState state = new AbyssalTrenchBehemothRenderState();

        float[] baseMin = new float[AbyssalTrenchBehemothModel.TENTACLE_COUNT];
        float[] baseMax = new float[AbyssalTrenchBehemothModel.TENTACLE_COUNT];
        float[] tipMaxYaw = new float[AbyssalTrenchBehemothModel.TENTACLE_COUNT];
        for (int i = 0; i < AbyssalTrenchBehemothModel.TENTACLE_COUNT; i++) {
            baseMin[i] = Float.POSITIVE_INFINITY;
            baseMax[i] = Float.NEGATIVE_INFINITY;
        }
        float minJaw = Float.POSITIVE_INFINITY;
        float maxJaw = Float.NEGATIVE_INFINITY;
        float maxDorsalFlare = 0.0F;
        float maxTailYaw = 0.0F;
        float maxLureSpin = 0.0F;

        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.42F;
            state.walkAnimationSpeed = (tick % 60 < 38) ? 0.85F : 0.15F;
            state.inLiquid = (tick >= 40 && tick < 160);
            state.phase2Hadal = (tick >= 100);
            state.whirlpoolActive = (tick >= 50 && tick < 90) || (tick >= 135 && tick < 170);
            state.windupProgress = (tick >= 15 && tick < 27) ? (tick - 15) / 12.0F : 0.0F;
            state.jawSnapProgress = (tick >= 27 && tick < 45) ? (tick - 27) / 18.0F : 0.0F;
            state.inkPulseProgress = (tick >= 90 && tick < 114) ? (tick - 90) / 24.0F : 0.0F;
            state.roarProgress = (tick >= 100 && tick < 134) ? (tick - 100) / 34.0F : 0.0F;
            state.sonarProgress = (tick >= 175 && tick < 203) ? (tick - 175) / 28.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.08) * 32.0F;
            state.xRot = (float) Math.cos(tick * 0.09) * 14.0F;
            state.deathTime = (tick >= 215) ? (tick - 215) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "behemoth tick=" + tick);

            if (tick < 215) {
                minJaw = Math.min(minJaw, model.getJawLower().xRot);
                maxJaw = Math.max(maxJaw, model.getJawLower().xRot);
                maxDorsalFlare = Math.max(maxDorsalFlare, Math.abs(model.getDorsalCrestLeft().zRot));
                maxTailYaw = Math.max(maxTailYaw, Math.abs(model.getTailFluke().yRot));
                maxLureSpin = Math.max(maxLureSpin, Math.abs(model.getLureOrb().yRot));

                for (int i = 0; i < AbyssalTrenchBehemothModel.TENTACLE_COUNT; i++) {
                    float b = model.getTentacleBase(i).yRot;
                    baseMin[i] = Math.min(baseMin[i], b);
                    baseMax[i] = Math.max(baseMax[i], b);
                    tipMaxYaw[i] = Math.max(tipMaxYaw[i], Math.abs(model.getTentacleTip(i).yRot));
                }
            }
        }

        assertTrue((maxJaw - minJaw) > 0.70F, "Bioluminescent lower jaw must articulate widely");
        assertTrue(maxDorsalFlare > 0.75F, "Dorsal crests must flare during sonar/roar");
        assertTrue(maxTailYaw > 0.45F, "Sea-serpent tail fluke must sweep smoothly");
        assertTrue(maxLureSpin > 1.0F, "Trench lantern orb must rotate smoothly");
        for (int i = 0; i < AbyssalTrenchBehemothModel.TENTACLE_COUNT; i++) {
            assertTrue((baseMax[i] - baseMin[i]) > 0.40F, "Tentacle " + i + " base failed to sweep");
            assertTrue(tipMaxYaw[i] > 0.40F, "Tentacle " + i + " tip failed to lash");
        }

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.jawSnapProgress = Float.NEGATIVE_INFINITY;
        state.inkPulseProgress = Float.NaN;
        state.sonarProgress = Float.POSITIVE_INFINITY;
        state.roarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "behemoth NaN resilience");
    }

    @Test
    void entityAndClientEnforceBossBarCleanupZeroGcAmphibiousSafetyAndCachedEmissiveRenderType() throws Exception {
        Constructor<?> ctor = AbyssalTrenchBehemothEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = AbyssalTrenchBehemothEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Path entitySrcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v6/boss/AbyssalTrenchBehemothEntity.java");
        assertNoBom(entitySrcPath);
        String src = Files.readString(entitySrcPath, StandardCharsets.UTF_8);

        assertFalse(src.contains("net.minecraft.client."), "Boss 7 entity must remain dedicated-server safe");
        assertFalse(src.contains("SoundEvents."), "Boss 7 entity must use custom ModSoundsV2 SFX only");
        assertFalse(src.contains("new Vec3("), "Zero Vec3 allocations in Boss 7 hot paths");
        assertFalse(src.contains(".subtract("), "Use scalar math instead of Vec3.subtract");
        assertFalse(src.contains(".scale("), "Use scalar math instead of Vec3.scale");
        assertFalse(src.contains("distanceTo("), "Use distanceToSqr instead of distanceTo");
        assertTrue(src.contains("BossEvent.BossBarColor.BLUE"));
        assertTrue(src.contains("BossEvent.BossBarOverlay.NOTCHED_12"));
        assertTrue(src.contains("stalePlayersScratch"));
        assertTrue(src.contains("validTargetPredicate"));
        assertTrue(src.contains("clearBossBar()"));
        assertTrue(src.contains("public boolean isPushedByFluid()"));
        assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void die(DamageSource"));
        assertTrue(src.contains("public void remove(Entity.RemovalReason"));

        // Verify constructor-cached RenderTypes.eyes(...) and zero-alloc Model.setupAnim(...)
        Path layerPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v6/boss/client/AbyssalTrenchBehemothEmissiveLayer.java");
        assertNoBom(layerPath);
        String layerSrc = Files.readString(layerPath, StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("));

        Path modelPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v6/boss/client/AbyssalTrenchBehemothModel.java");
        assertNoBom(modelPath);
        String modelSrc = Files.readString(modelPath, StandardCharsets.UTF_8);
        int animIdx = modelSrc.indexOf("public void setupAnim(");
        int endIdx = modelSrc.indexOf("public ModelPart ", animIdx);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animIdx, endIdx)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void textures128x128BlissAntiBloomAndMc264BossLootTableAreValid() throws IOException {
        Path v6TexDir = assetsRoot.resolve("textures/entity/v6");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = v6TexDir.resolve("abyssal_trench_behemoth" + suf);
            assertTrue(Files.isRegularFile(p), "Missing Boss 7 texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img);
            assertEquals(128, img.getWidth(), p.getFileName() + " width must be 128");
            assertEquals(128, img.getHeight(), p.getFileName() + " height must be 128");

            int lit = 0;
            int maxRgb = 0;
            double maxLuma = 0.0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = img.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        lit++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                        maxLuma = Math.max(maxLuma, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                    }
                }
            }
            assertTrue(lit > 500, p.getFileName() + " must have rich painted coverage");
            if (suf.equals("_emissive.png")) {
                assertTrue(maxRgb <= 232,
                        p.getFileName() + " emissive maxRGB=" + maxRgb + " exceeds Bliss cap 232");
                assertTrue(maxLuma <= 210.0,
                        p.getFileName() + " emissive maxLuma=" + maxLuma + " exceeds Bliss cap 210");
            }
        }

        // MC 26.4 Boss 7 Loot Table verification
        Path ltPath = dataRoot.resolve("loot_table/entities/abyssal_trench_behemoth.json");
        assertTrue(Files.isRegularFile(ltPath), "Missing Boss 7 loot table: " + ltPath);
        assertNoBom(ltPath);
        String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
        assertFalse(raw.contains("latex_tree_seeds"), "Boss 7 must NOT drop Leviathan-exclusive latex_tree_seeds");
        assertFalse(raw.contains("\"functions\""), "Legacy 'functions' forbidden in MC 26.4");
        assertFalse(raw.contains("\"conditions\""), "Legacy 'conditions' forbidden in MC 26.4");

        JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", obj.get("type").getAsString());
        assertEquals("latexcraft:entities/abyssal_trench_behemoth", obj.get("random_sequence").getAsString());
        assertTrue(obj.getAsJsonArray("pools").size() >= 5);

        boolean dropsFang = false;
        for (JsonElement poolEl : obj.getAsJsonArray("pools")) {
            for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                String itemId = entEl.getAsJsonObject().get("name").getAsString();
                assertTrue(itemId.startsWith("latexcraft:"));
                if ("latexcraft:behemoth_abyssal_fang".equals(itemId)) {
                    dropsFang = true;
                } else {
                    String itemPath = itemId.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemPath + ".json")),
                            "Boss 7 loot references missing item: " + itemId);
                }
            }
        }
        assertTrue(dropsFang, "Boss 7 loot table must drop guaranteed latexcraft:behemoth_abyssal_fang");
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    context + ": non-finite translation on part");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    context + ": non-finite rotation on part");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    context + ": non-finite scale on part");
        }
    }

    private static void assertNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
    }
}
