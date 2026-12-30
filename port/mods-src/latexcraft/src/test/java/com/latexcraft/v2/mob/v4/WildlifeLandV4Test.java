package com.latexcraft.v2.mob.v4;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v4.land.AmethystCrystalBeetleEntity;
import com.latexcraft.v2.mob.v4.land.RubberSlimePupEntity;
import com.latexcraft.v2.mob.v4.land.client.AmethystCrystalBeetleModel;
import com.latexcraft.v2.mob.v4.land.client.AmethystCrystalBeetleRenderState;
import com.latexcraft.v2.mob.v4.land.client.RubberSlimePupModel;
import com.latexcraft.v2.mob.v4.land.client.RubberSlimePupRenderState;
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
 * Standalone JUnit 5 verification suite for Wave v1.0.62 Track K Land Wildlife:
 * {@code rubber_slime_pup} and {@code amethyst_crystal_beetle}.
 */
class WildlifeLandV4Test {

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
    void rubberSlimePupModelBakesCleanlyAndAnimatesEarsTailAndHappyHopAcross200Ticks() {
        assertEquals("latexcraft:rubber_slime_pup", RubberSlimePupModel.LAYER_LOCATION.model().toString());
        assertEquals("main", RubberSlimePupModel.LAYER_LOCATION.layer());

        ModelPart root = RubberSlimePupModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        RubberSlimePupModel model = new RubberSlimePupModel(root);

        RubberSlimePupRenderState state = new RubberSlimePupRenderState();
        float maxTailWag = 0.0F;
        float maxTailTipWag = 0.0F;
        float minEarLeftZ = Float.POSITIVE_INFINITY;
        float maxEarLeftZ = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.35F;
            state.walkAnimationPos = tick * 0.5F;
            state.walkAnimationSpeed = (tick % 50 < 30) ? 0.85F : 0.1F;
            state.tempted = (tick >= 40 && tick < 90);
            state.happy = (tick >= 90 && tick < 130);
            state.happyProgress = state.happy ? (130 - tick) / 40.0F : 0.0F;
            state.onGround = !(tick >= 95 && tick <= 105);
            state.yRot = (float) Math.sin(tick * 0.08) * 35.0F;
            state.xRot = (float) Math.cos(tick * 0.10) * 18.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "rubber_slime_pup tick=" + tick);

            if (tick < 180) {
                maxTailWag = Math.max(maxTailWag, Math.abs(model.getTailBase().yRot));
                maxTailTipWag = Math.max(maxTailTipWag, Math.abs(model.getTailTip().yRot));
                minEarLeftZ = Math.min(minEarLeftZ, model.getEarLeft().zRot);
                maxEarLeftZ = Math.max(maxEarLeftZ, model.getEarLeft().zRot);
            }
        }

        assertTrue(maxTailWag > 0.35F, "Pup tail should wag enthusiastically");
        assertTrue(maxTailTipWag > maxTailWag, "Pup tail tip should whip wider than tail base");
        assertTrue((maxEarLeftZ - minEarLeftZ) > 0.35F, "Pup floppy ears should bounce and perk dynamically");

        // NaN / Infinity defense
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.POSITIVE_INFINITY;
        state.walkAnimationSpeed = Float.NaN;
        state.happyProgress = Float.NEGATIVE_INFINITY;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "rubber_slime_pup NaN resilience");
    }

    @Test
    void amethystCrystalBeetleModelBakesCleanlyAndAnimatesSixLegsAndMandiblesAcross200Ticks() {
        assertEquals("latexcraft:amethyst_crystal_beetle", AmethystCrystalBeetleModel.LAYER_LOCATION.model().toString());
        assertEquals("main", AmethystCrystalBeetleModel.LAYER_LOCATION.layer());

        ModelPart root = AmethystCrystalBeetleModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        AmethystCrystalBeetleModel model = new AmethystCrystalBeetleModel(root);

        AmethystCrystalBeetleRenderState state = new AmethystCrystalBeetleRenderState();
        float[] legMinYaw = new float[AmethystCrystalBeetleModel.LEG_COUNT];
        float[] legMaxYaw = new float[AmethystCrystalBeetleModel.LEG_COUNT];
        for (int i = 0; i < AmethystCrystalBeetleModel.LEG_COUNT; i++) {
            legMinYaw[i] = Float.POSITIVE_INFINITY;
            legMaxYaw[i] = Float.NEGATIVE_INFINITY;
        }
        float minMandible = Float.POSITIVE_INFINITY;
        float maxMandible = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.55F;
            state.walkAnimationSpeed = (tick % 45 < 30) ? 0.9F : 0.15F;
            state.skittering = (tick >= 50 && tick < 110);
            state.startled = (tick >= 110 && tick < 150);
            state.yRot = (float) Math.sin(tick * 0.09) * 28.0F;
            state.xRot = (float) Math.cos(tick * 0.07) * 14.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "amethyst_crystal_beetle tick=" + tick);

            if (tick < 180) {
                for (int i = 0; i < AmethystCrystalBeetleModel.LEG_COUNT; i++) {
                    float y = model.getLeg(i).yRot;
                    legMinYaw[i] = Math.min(legMinYaw[i], y);
                    legMaxYaw[i] = Math.max(legMaxYaw[i], y);
                }
                float m = model.getMandibleLeft().yRot;
                minMandible = Math.min(minMandible, m);
                maxMandible = Math.max(maxMandible, m);
            }
        }

        for (int i = 0; i < AmethystCrystalBeetleModel.LEG_COUNT; i++) {
            assertTrue((legMaxYaw[i] - legMinYaw[i]) > 0.40F, "Beetle leg " + i + " failed to skitter");
        }
        assertTrue((maxMandible - minMandible) > 0.20F, "Beetle mandibles failed to click/animate");

        // NaN / Infinity defense
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.NEGATIVE_INFINITY;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "amethyst_crystal_beetle NaN resilience");
    }

    @Test
    void entitiesAndClientClassesEnforceContractsZeroGcAndCachedEmissiveRenderTypes() throws Exception {
        for (Class<?> cls : List.of(RubberSlimePupEntity.class, AmethystCrystalBeetleEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " needs public (EntityType, Level) ctor");

            Method createAttrs = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

            Path srcPath = moduleRoot.resolve(
                    "src/main/java/com/latexcraft/v2/mob/v4/land/" + cls.getSimpleName() + ".java");
            assertNoBom(srcPath);
            String src = Files.readString(srcPath, StandardCharsets.UTF_8);
            assertFalse(src.contains("SoundEvents."), cls.getSimpleName() + " must not use vanilla SoundEvents.*");
            assertFalse(src.contains("net.minecraft.client."), cls.getSimpleName() + " must remain server-safe");
            assertFalse(src.contains("new Vec3("), cls.getSimpleName() + " must avoid Vec3 allocations");
            assertTrue(src.contains("SPAWN_CHECK_POS"), cls.getSimpleName() + " must reuse ThreadLocal SPAWN_CHECK_POS");
        }

        // Verify constructor-cached RenderTypes.eyes(...) and zero-alloc Model.setupAnim(...)
        Path clientDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v4/land/client");
        for (String layerName : List.of("RubberSlimePupEmissiveLayer.java", "AmethystCrystalBeetleEmissiveLayer.java")) {
            Path p = clientDir.resolve(layerName);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            int rtIdx = src.indexOf("public RenderType renderType()");
            assertTrue(rtIdx > 0);
            String rtBody = src.substring(rtIdx);
            assertFalse(rtBody.contains("RenderTypes.eyes("),
                    layerName + ".renderType() must return cached RenderType, not call RenderTypes.eyes per frame");
        }
        for (String modelName : List.of("RubberSlimePupModel.java", "AmethystCrystalBeetleModel.java")) {
            Path p = clientDir.resolve(modelName);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            int animIdx = src.indexOf("public void setupAnim(");
            assertTrue(animIdx > 0);
            int bodyEnd = src.indexOf("public ModelPart ", animIdx);
            String animBody = bodyEnd > animIdx ? src.substring(animIdx, bodyEnd) : src.substring(animIdx);
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(animBody).find(),
                    modelName + ".setupAnim must have zero per-frame allocations");
        }
    }

    @Test
    void v4TexturesBlissAntiBloomCapsAndMc264EntityLootTablesAreValid() throws IOException {
        Path v4TexDir = assetsRoot.resolve("textures/entity/v4");
        for (String id : List.of("rubber_slime_pup", "amethyst_crystal_beetle")) {
            for (String suf : List.of(".png", "_emissive.png")) {
                Path p = v4TexDir.resolve(id + suf);
                assertTrue(Files.isRegularFile(p), "Missing v4 texture: " + p);
                BufferedImage img = ImageIO.read(p.toFile());
                assertNotNull(img);
                assertEquals(64, img.getWidth(), p.getFileName() + " width must be 64");
                assertEquals(64, img.getHeight(), p.getFileName() + " height must be 64");

                int lit = 0;
                int maxRgb = 0;
                for (int y = 0; y < 64; y++) {
                    for (int x = 0; x < 64; x++) {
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
                assertTrue(lit > 20, p.getFileName() + " must have painted pixels");
                if (suf.equals("_emissive.png")) {
                    assertTrue(maxRgb <= 232,
                            p.getFileName() + " emissive maxRGB=" + maxRgb + " exceeds Bliss anti-bloom cap 232");
                }
            }

            // Validate MC 26.4 entity loot tables
            Path ltPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing loot table: " + ltPath);
            assertNoBom(ltPath);
            String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seeds leaked into " + id);
            assertFalse(raw.contains("\"functions\""), "Legacy 'functions' found in " + id);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, obj.get("random_sequence").getAsString());
            assertTrue(obj.getAsJsonArray("pools").size() >= 3);
            for (JsonElement poolEl : obj.getAsJsonArray("pools")) {
                for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entEl.getAsJsonObject().get("name").getAsString();
                    if (itemId.startsWith("latexcraft:")) {
                        String itemPath = itemId.substring("latexcraft:".length());
                        assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemPath + ".json")),
                                "Loot table " + id + " references missing item: " + itemId);
                    } else {
                        assertTrue(itemId.startsWith("minecraft:"), "Unexpected item namespace: " + itemId);
                    }
                }
            }
        }

        // Verify beetle drops amethyst_shard & resin as specified
        String beetleLoot = Files.readString(
                dataRoot.resolve("loot_table/entities/amethyst_crystal_beetle.json"), StandardCharsets.UTF_8);
        assertTrue(beetleLoot.contains("minecraft:amethyst_shard"));
        assertTrue(beetleLoot.contains("resin"));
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
