package com.latexcraft.v2.mob.v8;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenEntity;
import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenMath;
import com.latexcraft.v2.mob.v8.boss.client.VelvetAbyssHydraQueenModel;
import com.latexcraft.v2.mob.v8.boss.client.VelvetAbyssHydraQueenRenderState;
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
 * Standalone JUnit 5 verification suite for Boss 10: {@code latexcraft:velvet_abyss_hydra_queen}.
 */
class VelvetAbyssHydraQueenTest {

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
    void combatStatsPhase2TriBreathConstrictingNovaAndPrimordialTidalSurgeMathPassWithNaNSafety() {
        assertEquals("velvet_abyss_hydra_queen", VelvetAbyssHydraQueenEntity.ENTITY_ID);
        assertEquals("hydra_velvet_crown", VelvetAbyssHydraQueenMath.TROPHY_ID);
        assertEquals(540.0, VelvetAbyssHydraQueenMath.MAX_HEALTH, 1.0E-6);
        assertEquals(3.2F, VelvetAbyssHydraQueenMath.HITBOX_WIDTH, 1.0E-6F);
        assertEquals(3.0F, VelvetAbyssHydraQueenMath.HITBOX_HEIGHT, 1.0E-6F);
        assertEquals(14.0, VelvetAbyssHydraQueenMath.ARMOR, 1.0E-6);
        assertEquals(5.5, VelvetAbyssHydraQueenMath.ARMOR_TOUGHNESS, 1.0E-6);
        assertEquals(0.95, VelvetAbyssHydraQueenMath.KNOCKBACK_RESISTANCE, 1.0E-6);
        assertEquals(15.5, VelvetAbyssHydraQueenMath.ATTACK_DAMAGE, 1.0E-6);

        assertFalse(VelvetAbyssHydraQueenMath.isPhase2ThresholdReached(0.51F));
        assertTrue(VelvetAbyssHydraQueenMath.isPhase2ThresholdReached(0.49F));
        assertFalse(VelvetAbyssHydraQueenMath.isPhase2ThresholdReached(Float.NaN));

        // Tri-Elemental Goo Breath: forward = (0, 1) -> Center=1, Left (-34 deg) -> +X/+Z = 0, Right (+34 deg) -> -X/+Z = 2
        assertEquals(
                VelvetAbyssHydraQueenMath.HEAD_CENTER_OBSIDIAN,
                VelvetAbyssHydraQueenMath.classifyTriBreathHead(0.0, 8.0, 0.0, 1.0));
        assertEquals(
                VelvetAbyssHydraQueenMath.HEAD_LEFT_FROST,
                VelvetAbyssHydraQueenMath.classifyTriBreathHead(4.8, 7.0, 0.0, 1.0));
        assertEquals(
                VelvetAbyssHydraQueenMath.HEAD_RIGHT_CRIMSON,
                VelvetAbyssHydraQueenMath.classifyTriBreathHead(-4.8, 7.0, 0.0, 1.0));
        assertEquals(-1, VelvetAbyssHydraQueenMath.classifyTriBreathHead(0.0, -8.0, 0.0, 1.0));
        assertEquals(-1, VelvetAbyssHydraQueenMath.classifyTriBreathHead(0.0, 15.0, 0.0, 1.0));
        assertEquals(-1, VelvetAbyssHydraQueenMath.classifyTriBreathHead(Double.NaN, 5.0, 0.0, 1.0));

        float breathAlphaP2 = VelvetAbyssHydraQueenMath.computeTriBreathDamage(3.0, 1, true);
        float breathFrostP1 = VelvetAbyssHydraQueenMath.computeTriBreathDamage(3.0, 0, false);
        float breathFar = VelvetAbyssHydraQueenMath.computeTriBreathDamage(11.0, 0, false);
        assertTrue(breathAlphaP2 > breathFrostP1 && breathFrostP1 > breathFar && breathFar > 0.0F);
        assertEquals(0.0F, VelvetAbyssHydraQueenMath.computeTriBreathDamage(14.0, 1, true));
        assertEquals(0.0F, VelvetAbyssHydraQueenMath.computeTriBreathDamage(Double.NaN, 1, true));

        // Constricting Tendril Nova radial falloff & inward pull
        float novaNearP2 = VelvetAbyssHydraQueenMath.computeTendrilNovaDamage(2.0, true);
        float novaNearP1 = VelvetAbyssHydraQueenMath.computeTendrilNovaDamage(2.0, false);
        float novaFar = VelvetAbyssHydraQueenMath.computeTendrilNovaDamage(9.0, false);
        assertTrue(novaNearP2 > novaNearP1 && novaNearP1 > novaFar && novaFar > 0.0F);
        assertEquals(0.0F, VelvetAbyssHydraQueenMath.computeTendrilNovaDamage(11.0, true));

        double pullP2 = VelvetAbyssHydraQueenMath.computeTendrilPullSpeed(7.5, 0.0, true);
        double pullP1 = VelvetAbyssHydraQueenMath.computeTendrilPullSpeed(7.5, 0.0, false);
        double pullRes = VelvetAbyssHydraQueenMath.computeTendrilPullSpeed(7.5, 0.9, false);
        assertTrue(pullP2 > pullP1 && pullP1 > pullRes && pullRes > 0.0);
        assertEquals(0.0, VelvetAbyssHydraQueenMath.computeTendrilPullSpeed(1.5, 0.0, true));
        assertEquals(0.0, VelvetAbyssHydraQueenMath.computeTendrilPullSpeed(Double.NaN, 0.0, true));

        // Primordial Tidal Surge twin-ring shockwave & outward launch
        float tidalInner = VelvetAbyssHydraQueenMath.computeTidalSurgeDamage(4.0, true);
        float tidalOuter = VelvetAbyssHydraQueenMath.computeTidalSurgeDamage(12.0, true);
        assertTrue(tidalInner > tidalOuter && tidalOuter > 5.0F);
        assertEquals(0.0F, VelvetAbyssHydraQueenMath.computeTidalSurgeDamage(17.0, true));
        assertEquals(0.0F, VelvetAbyssHydraQueenMath.computeTidalSurgeDamage(Double.NaN, true));

        double launchInner = VelvetAbyssHydraQueenMath.computeTidalLaunchSpeed(4.0, 0.0, true);
        double launchOuter = VelvetAbyssHydraQueenMath.computeTidalLaunchSpeed(12.0, 0.0, true);
        assertTrue(launchInner > launchOuter && launchOuter > 0.0);
        assertEquals(0.0, VelvetAbyssHydraQueenMath.computeTidalLaunchSpeed(17.0, 0.0, true));
    }

    @Test
    void modelBakesWith43ArticulatedBonesAndAnimates3HeadsJaws6TendrilsDorsalCrestAndTail() {
        assertEquals("latexcraft:velvet_abyss_hydra_queen", VelvetAbyssHydraQueenModel.LAYER_LOCATION.model().toString());
        assertEquals("main", VelvetAbyssHydraQueenModel.LAYER_LOCATION.layer());
        assertEquals(3, VelvetAbyssHydraQueenModel.HEAD_COUNT);
        assertEquals(6, VelvetAbyssHydraQueenModel.TENDRIL_COUNT);
        assertEquals(3, VelvetAbyssHydraQueenModel.TENDRIL_SEGMENTS);
        assertTrue(VelvetAbyssHydraQueenModel.ARTICULATED_BONE_COUNT >= 32);

        ModelPart root = VelvetAbyssHydraQueenModel.createBodyLayer().bakeRoot();
        assertNotNull(root);

        int namedBones = root.getAllParts().size() - 1; // exclude synthetic root container
        assertTrue(namedBones >= 32, "Boss 10 must have 32+ articulated bones, got " + namedBones);
        assertEquals(VelvetAbyssHydraQueenModel.ARTICULATED_BONE_COUNT, namedBones);

        VelvetAbyssHydraQueenModel model = new VelvetAbyssHydraQueenModel(root);
        VelvetAbyssHydraQueenRenderState state = new VelvetAbyssHydraQueenRenderState();

        float[] jawMin = {Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY};
        float[] jawMax = {Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY};
        float[] headYawMin = {Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY};
        float[] headYawMax = {Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY};
        float[] tendrilBaseMin = new float[VelvetAbyssHydraQueenModel.TENDRIL_COUNT];
        float[] tendrilBaseMax = new float[VelvetAbyssHydraQueenModel.TENDRIL_COUNT];
        float[] tendrilTipMax = new float[VelvetAbyssHydraQueenModel.TENDRIL_COUNT];
        for (int i = 0; i < VelvetAbyssHydraQueenModel.TENDRIL_COUNT; i++) {
            tendrilBaseMin[i] = Float.POSITIVE_INFINITY;
            tendrilBaseMax[i] = Float.NEGATIVE_INFINITY;
        }
        float minCrest = Float.POSITIVE_INFINITY;
        float maxCrest = Float.NEGATIVE_INFINITY;
        float maxTailYaw = 0.0F;

        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.40F;
            state.walkAnimationSpeed = (tick % 60 < 36) ? 0.85F : 0.15F;
            state.inLiquid = (tick >= 35 && tick < 155);
            state.phase2Awakened = (tick >= 100);
            state.breathActive = (tick >= 50 && tick < 86) || (tick >= 145 && tick < 175);
            state.windupProgress = (tick >= 14 && tick < 28) ? (tick - 14) / 14.0F : 0.0F;
            state.leftBiteProgress = (tick >= 20 && tick < 38) ? (tick - 20) / 18.0F : 0.0F;
            state.centerBiteProgress = (tick >= 32 && tick < 50) ? (tick - 32) / 18.0F : 0.0F;
            state.rightBiteProgress = (tick >= 88 && tick < 106) ? (tick - 88) / 18.0F : 0.0F;
            state.tendrilNovaProgress = (tick >= 92 && tick < 116) ? (tick - 92) / 24.0F : 0.0F;
            state.roarProgress = (tick >= 100 && tick < 136) ? (tick - 100) / 36.0F : 0.0F;
            state.tidalSurgeProgress = (tick >= 176 && tick < 206) ? (tick - 176) / 30.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.08) * 34.0F;
            state.xRot = (float) Math.cos(tick * 0.09) * 14.0F;
            state.deathTime = (tick >= 216) ? (tick - 216) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "hydra queen tick=" + tick);

            if (tick < 216) {
                minCrest = Math.min(minCrest, model.getDorsalCrestMid().xRot);
                maxCrest = Math.max(maxCrest, model.getDorsalCrestMid().xRot);
                maxTailYaw = Math.max(maxTailYaw, Math.abs(model.getTailFin().yRot));

                for (int h = 0; h < VelvetAbyssHydraQueenModel.HEAD_COUNT; h++) {
                    float j = model.getJaw(h).xRot;
                    jawMin[h] = Math.min(jawMin[h], j);
                    jawMax[h] = Math.max(jawMax[h], j);
                    float hy = model.getHead(h).yRot;
                    headYawMin[h] = Math.min(headYawMin[h], hy);
                    headYawMax[h] = Math.max(headYawMax[h], hy);
                }
                for (int i = 0; i < VelvetAbyssHydraQueenModel.TENDRIL_COUNT; i++) {
                    float b = model.getTendrilBase(i).yRot;
                    tendrilBaseMin[i] = Math.min(tendrilBaseMin[i], b);
                    tendrilBaseMax[i] = Math.max(tendrilBaseMax[i], b);
                    tendrilTipMax[i] = Math.max(tendrilTipMax[i], Math.abs(model.getTendrilTip(i).yRot));
                }
            }
        }

        for (int h = 0; h < VelvetAbyssHydraQueenModel.HEAD_COUNT; h++) {
            assertTrue((jawMax[h] - jawMin[h]) > 0.70F, "Head " + h + " jaw must articulate widely");
            assertTrue((headYawMax[h] - headYawMin[h]) > 0.55F, "Head " + h + " must track & fan independently");
        }
        assertTrue((maxCrest - minCrest) > 0.45F, "Glowing dorsal crest must ripple & flare");
        assertTrue(maxTailYaw > 0.50F, "4-segment tail fin must sweep smoothly");
        for (int i = 0; i < VelvetAbyssHydraQueenModel.TENDRIL_COUNT; i++) {
            assertTrue((tendrilBaseMax[i] - tendrilBaseMin[i]) > 0.55F, "Tendril " + i + " base failed to sweep");
            assertTrue(tendrilTipMax[i] > 0.45F, "Tendril " + i + " barbed tip failed to lash");
        }

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.leftBiteProgress = Float.NEGATIVE_INFINITY;
        state.centerBiteProgress = Float.NaN;
        state.rightBiteProgress = Float.POSITIVE_INFINITY;
        state.tendrilNovaProgress = Float.NaN;
        state.tidalSurgeProgress = Float.POSITIVE_INFINITY;
        state.roarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "hydra queen NaN resilience");
    }

    @Test
    void entityAndClientEnforceBossBarCleanupZeroGcAmphibiousSafetyAndCachedEmissiveRenderType() throws Exception {
        Constructor<?> ctor = VelvetAbyssHydraQueenEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = VelvetAbyssHydraQueenEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Path entitySrcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v8/boss/VelvetAbyssHydraQueenEntity.java");
        assertNoBom(entitySrcPath);
        String src = Files.readString(entitySrcPath, StandardCharsets.UTF_8);

        assertFalse(src.contains("net.minecraft.client."), "Boss 10 entity must remain dedicated-server safe");
        assertFalse(src.contains("SoundEvents."), "Boss 10 entity must use custom ModSoundsV2 SFX only");
        assertFalse(src.contains("new Vec3("), "Zero Vec3 allocations in Boss 10 hot paths");
        assertFalse(src.contains(".subtract("), "Use scalar math instead of Vec3.subtract");
        assertFalse(src.contains(".scale("), "Use scalar math instead of Vec3.scale");
        assertFalse(src.contains("distanceTo("), "Use distanceToSqr instead of distanceTo");
        assertTrue(src.contains("BossEvent.BossBarColor.PURPLE"));
        assertTrue(src.contains("BossEvent.BossBarOverlay.NOTCHED_12"));
        assertTrue(src.contains("canBreatheUnderFluid(Fluid"));
        assertTrue(src.contains("shouldTakeDrowningDamage()"));
        assertTrue(src.contains("ModFluidsV2.isAnyV2Fluid("));
        assertTrue(src.contains("stalePlayersScratch"));
        assertTrue(src.contains("validTargetPredicate"));
        assertTrue(src.contains("clearBossBar()"));
        assertTrue(src.contains("public boolean isPushedByFluid(Fluid"));
        assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void die(DamageSource"));
        assertTrue(src.contains("public void remove(Entity.RemovalReason"));

        // Verify constructor-cached RenderTypes.eyes(...) and zero-alloc Model.setupAnim(...)
        Path layerPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v8/boss/client/VelvetAbyssHydraQueenEmissiveLayer.java");
        assertNoBom(layerPath);
        String layerSrc = Files.readString(layerPath, StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("));

        Path modelPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v8/boss/client/VelvetAbyssHydraQueenModel.java");
        assertNoBom(modelPath);
        String modelSrc = Files.readString(modelPath, StandardCharsets.UTF_8);
        int animIdx = modelSrc.indexOf("public void setupAnim(");
        int endIdx = modelSrc.indexOf("public ModelPart ", animIdx);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animIdx, endIdx)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void textures128x128BlissAntiBloomAndMc264BossLootTableAreValid() throws IOException {
        Path v8TexDir = assetsRoot.resolve("textures/entity/v8");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = v8TexDir.resolve("velvet_abyss_hydra_queen" + suf);
            assertTrue(Files.isRegularFile(p), "Missing Boss 10 texture: " + p);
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

        // MC 26.4 Boss 10 Loot Table verification
        Path ltPath = dataRoot.resolve("loot_table/entities/velvet_abyss_hydra_queen.json");
        assertTrue(Files.isRegularFile(ltPath), "Missing Boss 10 loot table: " + ltPath);
        assertNoBom(ltPath);
        String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
        assertFalse(raw.contains("latex_tree_seeds"), "Boss 10 must NOT drop Leviathan-exclusive latex_tree_seeds");
        assertFalse(raw.contains("\"functions\""), "Legacy 'functions' forbidden in MC 26.4");
        assertFalse(raw.contains("\"conditions\""), "Legacy 'conditions' forbidden in MC 26.4");

        JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", obj.get("type").getAsString());
        assertEquals("latexcraft:entities/velvet_abyss_hydra_queen", obj.get("random_sequence").getAsString());
        assertTrue(obj.getAsJsonArray("pools").size() >= 6);

        boolean dropsCrown = false;
        for (JsonElement poolEl : obj.getAsJsonArray("pools")) {
            for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                String itemId = entEl.getAsJsonObject().get("name").getAsString();
                assertTrue(itemId.startsWith("latexcraft:"));
                if ("latexcraft:hydra_velvet_crown".equals(itemId)) {
                    dropsCrown = true;
                } else {
                    String itemPath = itemId.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemPath + ".json")),
                            "Boss 10 loot references missing item: " + itemId);
                }
            }
        }
        assertTrue(dropsCrown, "Boss 10 loot table must drop guaranteed latexcraft:hydra_velvet_crown");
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
