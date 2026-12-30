package com.latexcraft.v2.mob.v5;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressEntity;
import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressMath;
import com.latexcraft.v2.mob.v5.boss.client.AbyssalObsidianEmpressModel;
import com.latexcraft.v2.mob.v5.boss.client.AbyssalObsidianEmpressRenderState;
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
 * Standalone JUnit 5 verification suite for Boss 5: {@code latexcraft:abyssal_obsidian_empress}.
 */
class AbyssalObsidianEmpressTest {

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
    void combatStatsTwoPhaseThresholdsScytheArcAndOrbitalNovaMathPassWithNaNSafety() {
        assertEquals("abyssal_obsidian_empress", AbyssalObsidianEmpressEntity.ENTITY_ID);
        assertEquals(420.0, AbyssalObsidianEmpressMath.MAX_HEALTH, 1.0E-6);
        assertEquals(12.0, AbyssalObsidianEmpressMath.ARMOR, 1.0E-6);
        assertEquals(4.0, AbyssalObsidianEmpressMath.ARMOR_TOUGHNESS, 1.0E-6);
        assertEquals(0.90, AbyssalObsidianEmpressMath.KNOCKBACK_RESISTANCE, 1.0E-6);
        assertEquals(13.0, AbyssalObsidianEmpressMath.ATTACK_DAMAGE, 1.0E-6);

        assertFalse(AbyssalObsidianEmpressMath.isPhase2ThresholdReached(0.51F));
        assertTrue(AbyssalObsidianEmpressMath.isPhase2ThresholdReached(0.49F));
        assertFalse(AbyssalObsidianEmpressMath.isPhase2ThresholdReached(Float.NaN));

        // Scythe crescent arc checks along +Z forward
        assertTrue(AbyssalObsidianEmpressMath.isInScytheCrescentArc(0.0, 5.0, 0.0, 1.0, 8.5));
        assertTrue(AbyssalObsidianEmpressMath.isInScytheCrescentArc(4.0, 5.0, 0.0, 1.0, 8.5));
        assertFalse(AbyssalObsidianEmpressMath.isInScytheCrescentArc(0.0, -5.0, 0.0, 1.0, 8.5));
        assertFalse(AbyssalObsidianEmpressMath.isInScytheCrescentArc(0.0, 9.5, 0.0, 1.0, 8.5));
        assertFalse(AbyssalObsidianEmpressMath.isInScytheCrescentArc(Double.NaN, 3.0, 0.0, 1.0, 8.5));

        // Twin orbital crystal nova: inner & outer rings hit cleanly; outside outer radius is 0
        float innerDmg = AbyssalObsidianEmpressMath.computeTwinOrbitalNovaDamage(2.0);
        float outerDmg = AbyssalObsidianEmpressMath.computeTwinOrbitalNovaDamage(8.0);
        assertTrue(innerDmg > 10.0F);
        assertTrue(outerDmg > 9.0F);
        assertEquals(0.0F, AbyssalObsidianEmpressMath.computeTwinOrbitalNovaDamage(12.0));
        assertEquals(0.0F, AbyssalObsidianEmpressMath.computeTwinOrbitalNovaDamage(Double.NaN));

        // Domain vortex pull speed decreases smoothly with KB resistance and stops outside radius
        double pullLight = AbyssalObsidianEmpressMath.computeDomainVortexPullSpeed(7.0, 0.0);
        double pullHeavy = AbyssalObsidianEmpressMath.computeDomainVortexPullSpeed(7.0, 0.9);
        assertTrue(pullLight > pullHeavy && pullHeavy > 0.0);
        assertEquals(0.0, AbyssalObsidianEmpressMath.computeDomainVortexPullSpeed(16.0, 0.0));
        assertEquals(0.0, AbyssalObsidianEmpressMath.computeDomainVortexPullSpeed(Double.NaN, 0.0));
    }

    @Test
    void modelBakesCleanlyAndAnimatesFourArmsHaloAndEighteenRibbonBonesAcross240Ticks() {
        assertEquals("latexcraft:abyssal_obsidian_empress", AbyssalObsidianEmpressModel.LAYER_LOCATION.model().toString());
        assertEquals("main", AbyssalObsidianEmpressModel.LAYER_LOCATION.layer());
        assertEquals(6, AbyssalObsidianEmpressModel.RIBBON_COUNT);
        assertEquals(3, AbyssalObsidianEmpressModel.RIBBON_SEGMENTS);

        ModelPart root = AbyssalObsidianEmpressModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        AbyssalObsidianEmpressModel model = new AbyssalObsidianEmpressModel(root);

        AbyssalObsidianEmpressRenderState state = new AbyssalObsidianEmpressRenderState();
        float[] tipMaxYaw = new float[AbyssalObsidianEmpressModel.RIBBON_COUNT];
        float[] baseRange = new float[AbyssalObsidianEmpressModel.RIBBON_COUNT];
        float[] baseMin = new float[AbyssalObsidianEmpressModel.RIBBON_COUNT];
        float[] baseMax = new float[AbyssalObsidianEmpressModel.RIBBON_COUNT];
        for (int i = 0; i < AbyssalObsidianEmpressModel.RIBBON_COUNT; i++) {
            baseMin[i] = Float.POSITIVE_INFINITY;
            baseMax[i] = Float.NEGATIVE_INFINITY;
        }
        float minUpperArm = Float.POSITIVE_INFINITY;
        float maxUpperArm = Float.NEGATIVE_INFINITY;
        float minLowerArm = Float.POSITIVE_INFINITY;
        float maxLowerArm = Float.NEGATIVE_INFINITY;
        float maxHaloRot = 0.0F;

        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.35F;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 60 < 35) ? 0.85F : 0.15F;
            state.phase2Ascendant = (tick >= 100);
            state.domainActive = (tick >= 130 && tick < 175);
            state.windupProgress = (tick >= 30 && tick < 42) ? (tick - 30) / 12.0F : 0.0F;
            state.scytheProgress = (tick >= 42 && tick < 64) ? (tick - 42) / 22.0F : 0.0F;
            state.blinkProgress = (tick >= 72 && tick < 88) ? (tick - 72) / 16.0F : 0.0F;
            state.roarProgress = (tick >= 100 && tick < 132) ? (tick - 100) / 32.0F : 0.0F;
            state.novaProgress = (tick >= 180 && tick < 206) ? (tick - 180) / 26.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.07) * 35.0F;
            state.xRot = (float) Math.cos(tick * 0.09) * 16.0F;
            state.deathTime = (tick >= 215) ? (tick - 215) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "empress tick=" + tick);

            if (tick < 215) {
                minUpperArm = Math.min(minUpperArm, model.getUpperArmLeft().xRot);
                maxUpperArm = Math.max(maxUpperArm, model.getUpperArmLeft().xRot);
                minLowerArm = Math.min(minLowerArm, model.getLowerArmLeft().xRot);
                maxLowerArm = Math.max(maxLowerArm, model.getLowerArmLeft().xRot);
                maxHaloRot = Math.max(maxHaloRot, Math.abs(model.getHaloCrown().zRot));

                for (int i = 0; i < AbyssalObsidianEmpressModel.RIBBON_COUNT; i++) {
                    float b = model.getRibbonBase(i).yRot;
                    baseMin[i] = Math.min(baseMin[i], b);
                    baseMax[i] = Math.max(baseMax[i], b);
                    tipMaxYaw[i] = Math.max(tipMaxYaw[i], Math.abs(model.getRibbonTip(i).yRot));
                }
            }
        }

        assertTrue((maxUpperArm - minUpperArm) > 1.2F, "Upper scythe arms must execute wide sweeps");
        assertTrue((maxLowerArm - minLowerArm) > 0.8F, "Lower casting arms must gesture during domain/nova");
        assertTrue(maxHaloRot > 0.25F, "Floating crystal halo crown must rotate dynamically");
        for (int i = 0; i < AbyssalObsidianEmpressModel.RIBBON_COUNT; i++) {
            baseRange[i] = baseMax[i] - baseMin[i];
            assertTrue(baseRange[i] > 0.35F, "Ribbon " + i + " base failed to animate");
            assertTrue(tipMaxYaw[i] > 0.35F, "Ribbon " + i + " tip failed to wave");
        }

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.scytheProgress = Float.NEGATIVE_INFINITY;
        state.blinkProgress = Float.NaN;
        state.novaProgress = Float.POSITIVE_INFINITY;
        state.roarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "empress NaN resilience");
    }

    @Test
    void entityAndClientEnforceBossBarCleanupZeroGcAndConstructorCachedEmissiveRenderType() throws Exception {
        Constructor<?> ctor = AbyssalObsidianEmpressEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = AbyssalObsidianEmpressEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Path entitySrcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v5/boss/AbyssalObsidianEmpressEntity.java");
        assertNoBom(entitySrcPath);
        String src = Files.readString(entitySrcPath, StandardCharsets.UTF_8);

        assertFalse(src.contains("net.minecraft.client."), "Boss entity must remain dedicated-server safe");
        assertFalse(src.contains("SoundEvents."), "Boss entity must use custom ModSoundsV2 SFX only");
        assertFalse(src.contains("new Vec3("), "Zero Vec3 allocations in boss hot paths");
        assertFalse(src.contains(".subtract("), "Use scalar math instead of Vec3.subtract");
        assertFalse(src.contains(".scale("), "Use scalar math instead of Vec3.scale");
        assertTrue(src.contains("BossEvent.BossBarColor.PURPLE"));
        assertTrue(src.contains("BossEvent.BossBarOverlay.NOTCHED_12"));
        assertTrue(src.contains("stalePlayersScratch"));
        assertTrue(src.contains("validTargetPredicate"));
        assertTrue(src.contains("clearBossBar()"));
        assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void die(DamageSource"));
        assertTrue(src.contains("public void remove(Entity.RemovalReason"));

        // Verify constructor-cached RenderTypes.eyes(...) and zero-alloc Model.setupAnim(...)
        Path layerPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v5/boss/client/AbyssalObsidianEmpressEmissiveLayer.java");
        assertNoBom(layerPath);
        String layerSrc = Files.readString(layerPath, StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("));

        Path modelPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v5/boss/client/AbyssalObsidianEmpressModel.java");
        assertNoBom(modelPath);
        String modelSrc = Files.readString(modelPath, StandardCharsets.UTF_8);
        int animIdx = modelSrc.indexOf("public void setupAnim(");
        int endIdx = modelSrc.indexOf("public ModelPart ", animIdx);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animIdx, endIdx)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void textures128x128BlissAntiBloomAndMc264BossLootTableAreValid() throws IOException {
        Path v5TexDir = assetsRoot.resolve("textures/entity/v5");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = v5TexDir.resolve("abyssal_obsidian_empress" + suf);
            assertTrue(Files.isRegularFile(p), "Missing boss texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img);
            assertEquals(128, img.getWidth(), p.getFileName() + " width must be 128");
            assertEquals(128, img.getHeight(), p.getFileName() + " height must be 128");

            int lit = 0;
            int maxRgb = 0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = img.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        lit++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            assertTrue(lit > 100, p.getFileName() + " must have rich painted coverage");
            if (suf.equals("_emissive.png")) {
                assertTrue(maxRgb <= 232,
                        p.getFileName() + " emissive maxRGB=" + maxRgb + " exceeds Bliss cap 232");
            }
        }

        // MC 26.4 Boss Loot Table verification
        Path ltPath = dataRoot.resolve("loot_table/entities/abyssal_obsidian_empress.json");
        assertTrue(Files.isRegularFile(ltPath), "Missing boss loot table: " + ltPath);
        assertNoBom(ltPath);
        String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
        assertFalse(raw.contains("latex_tree_seeds"), "Boss 5 must NOT drop Leviathan-exclusive latex_tree_seeds");
        assertFalse(raw.contains("\"functions\""), "Legacy 'functions' forbidden in MC 26.4");
        assertFalse(raw.contains("\"conditions\""), "Legacy 'conditions' forbidden in MC 26.4");

        JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", obj.get("type").getAsString());
        assertEquals("latexcraft:entities/abyssal_obsidian_empress", obj.get("random_sequence").getAsString());
        assertTrue(obj.getAsJsonArray("pools").size() >= 5);

        boolean dropsDiadem = false;
        for (JsonElement poolEl : obj.getAsJsonArray("pools")) {
            for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                String itemId = entEl.getAsJsonObject().get("name").getAsString();
                assertTrue(itemId.startsWith("latexcraft:"));
                if ("latexcraft:empress_obsidian_diadem".equals(itemId)) {
                    dropsDiadem = true;
                } else {
                    String itemPath = itemId.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemPath + ".json")),
                            "Boss loot references missing item: " + itemId);
                }
            }
        }
        assertTrue(dropsDiadem, "Boss 5 loot table must drop guaranteed latexcraft:empress_obsidian_diadem");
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
