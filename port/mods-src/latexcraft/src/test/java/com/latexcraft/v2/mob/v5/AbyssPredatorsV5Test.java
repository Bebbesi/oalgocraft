package com.latexcraft.v2.mob.v5;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v5.abyss.AbyssalAnglerLeviathanEntity;
import com.latexcraft.v2.mob.v5.abyss.CoralMimicCrabEntity;
import com.latexcraft.v2.mob.v5.abyss.client.AbyssalAnglerLeviathanModel;
import com.latexcraft.v2.mob.v5.abyss.client.AbyssalAnglerLeviathanRenderState;
import com.latexcraft.v2.mob.v5.abyss.client.AbyssalAnglerLeviathanRenderer;
import com.latexcraft.v2.mob.v5.abyss.client.CoralMimicCrabModel;
import com.latexcraft.v2.mob.v5.abyss.client.CoralMimicCrabRenderState;
import com.latexcraft.v2.mob.v5.abyss.client.CoralMimicCrabRenderer;
import com.mojang.blaze3d.vertex.PoseStack;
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
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.63 verification suite for the 2 Deep Aquatic/Shoreline V5 Predators:
 * {@code latexcraft:abyssal_angler_leviathan} and {@code latexcraft:coral_mimic_crab}.
 */
class AbyssPredatorsV5Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void abyssalAnglerLeviathanModelBakesWithLanternLureAndSnappingJawAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "abyssal_angler_leviathan"),
                AbyssalAnglerLeviathanModel.LAYER_LOCATION.model());
        assertEquals("main", AbyssalAnglerLeviathanModel.LAYER_LOCATION.layer());

        ModelPart root = AbyssalAnglerLeviathanModel.createBodyLayer().bakeRoot();
        AbyssalAnglerLeviathanModel model = new AbyssalAnglerLeviathanModel(root);
        AbyssalAnglerLeviathanRenderState state = new AbyssalAnglerLeviathanRenderState();

        // Confirm articulated lantern-lure stalk + snapping jaw + tail hierarchy
        ModelPart body = root.getChild("body");
        ModelPart upperHead = body.getChild("upper_head");
        assertNotNull(upperHead.getChild("lure_stalk_base").getChild("lure_stalk_tip").getChild("lure_lantern"));
        assertNotNull(body.getChild("lower_jaw"));
        assertNotNull(body.getChild("tail_mid").getChild("tail_fin"));

        int[] cubeCount = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> cubeCount[0]++);
        assertTrue(cubeCount[0] >= 13, "Expected articulated angler model (>=13 cubes), got " + cubeCount[0]);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.inLiquid = (tick % 60) < 45;
            state.swimSpeed = (tick % 40 < 28) ? 1.25F : 0.15F;
            state.verticalPitch = (float) Math.sin(tick * 0.09) * 0.35F;
            state.lureFlare = (tick >= 40 && tick < 70) ? (tick - 40) / 30.0F : 0.0F;
            state.jawSnapProgress = (tick >= 70 && tick < 84) ? (tick - 70) / 14.0F : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "abyssal_angler_leviathan tick=" + tick);
        }

        // NaN / Infinity safety guard
        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NaN;
        state.lureFlare = Float.NaN;
        state.jawSnapProgress = Float.NEGATIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "abyssal_angler_leviathan NaN-guard");
    }

    @Test
    void coralMimicCrabModelBakesWithSixLegsTwinPincersAndCoralCrestAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "coral_mimic_crab"),
                CoralMimicCrabModel.LAYER_LOCATION.model());
        assertEquals("main", CoralMimicCrabModel.LAYER_LOCATION.layer());

        ModelPart root = CoralMimicCrabModel.createBodyLayer().bakeRoot();
        CoralMimicCrabModel model = new CoralMimicCrabModel(root);
        CoralMimicCrabRenderState state = new CoralMimicCrabRenderState();

        // Confirm 6 articulated 2-segment crab legs, twin snapping pincers, and glowing coral carapace spires
        ModelPart carapace = root.getChild("carapace");
        for (String leg : List.of("leg_r1", "leg_r2", "leg_r3", "leg_l1", "leg_l2", "leg_l3")) {
            assertNotNull(carapace.getChild(leg).getChild(leg + "_tip"), "Missing 2-segment crab leg: " + leg);
        }
        assertNotNull(carapace.getChild("pincer_arm_right").getChild("claw_right_upper"));
        assertNotNull(carapace.getChild("pincer_arm_right").getChild("claw_right_lower"));
        assertNotNull(carapace.getChild("pincer_arm_left").getChild("claw_left_upper"));
        assertNotNull(carapace.getChild("pincer_arm_left").getChild("claw_left_lower"));
        assertNotNull(carapace.getChild("coral_crest_center"));
        assertNotNull(carapace.getChild("coral_crest_right"));
        assertNotNull(carapace.getChild("coral_crest_left"));

        int[] cubeCount = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> cubeCount[0]++);
        assertTrue(cubeCount[0] >= 24, "Expected rich 6-leg crab + coral carapace (>=24 cubes), got " + cubeCount[0]);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.40F;
            state.walkAnimationSpeed = (tick % 45 < 32) ? 0.90F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.11) * 40.0F;
            state.guardCharge = (tick >= 50 && tick < 64) ? (tick - 50) / 14.0F : 0.0F;
            state.pincerSnapProgress = (tick >= 64 && tick < 76) ? (tick - 64) / 12.0F : 0.0F;
            state.inLiquid = (tick % 80) < 30;

            model.setupAnim(state);
            assertAllPartsFinite(root, "coral_mimic_crab tick=" + tick);
        }

        // NaN / Infinity safety guard
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.NEGATIVE_INFINITY;
        state.guardCharge = Float.NaN;
        state.pincerSnapProgress = Float.POSITIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "coral_mimic_crab NaN-guard");
    }

    @Test
    void entityContractsHealthZeroGcInvariantsAndConstructorCachedRenderTypesHold() throws Exception {
        assertEquals(42.0, AbyssalAnglerLeviathanEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(36.0, CoralMimicCrabEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/abyssal_angler_leviathan.png"),
                AbyssalAnglerLeviathanRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v5/coral_mimic_crab.png"),
                CoralMimicCrabRenderer.TEXTURE);

        for (Class<?> cls : List.of(AbyssalAnglerLeviathanEntity.class, CoralMimicCrabEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " constructor must be public");
            Method createAttr = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttr.getModifiers()) && Modifier.isStatic(createAttr.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttr.getReturnType());
            assertNotNull(createAttr.invoke(null));
        }

        // Zero-GC source audit on both entities, models, and renderers
        Path abyssDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v5/abyss");
        for (String entFile : List.of("AbyssalAnglerLeviathanEntity.java", "CoralMimicCrabEntity.java")) {
            String src = Files.readString(abyssDir.resolve(entFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("new Vec3("), entFile + " must not allocate Vec3");
            assertFalse(src.contains(".subtract("), entFile + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), entFile + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    entFile + " spawn rules must reuse SPAWN_CHECK_POS");
            assertTrue(src.contains("SPAWN_CHECK_POS"), entFile + " missing ThreadLocal SPAWN_CHECK_POS");
        }

        Path clientDir = abyssDir.resolve("client");
        for (String renFile : List.of("AbyssalAnglerLeviathanRenderer.java", "CoralMimicCrabRenderer.java")) {
            String src = Files.readString(clientDir.resolve(renFile), StandardCharsets.UTF_8);
            int rtIdx = src.indexOf("public RenderType renderType()");
            assertTrue(rtIdx >= 0, renFile + " missing EyesLayer.renderType()");
            String body = src.substring(rtIdx, src.indexOf('}', rtIdx) + 1);
            assertFalse(body.contains("RenderTypes.eyes("),
                    renFile + " must return constructor-cached RenderType instead of calling RenderTypes.eyes per frame");
        }

        for (String modFile : List.of("AbyssalAnglerLeviathanModel.java", "CoralMimicCrabModel.java")) {
            String src = Files.readString(clientDir.resolve(modFile), StandardCharsets.UTF_8);
            int idx = src.indexOf("public void setupAnim(");
            assertTrue(idx >= 0);
            String body = src.substring(idx);
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(body).find(),
                    modFile + ".setupAnim must have zero per-frame allocations");
        }
    }

    @Test
    void texturesAreCrisp64x64BlissSafeAndLootTablesAreNativeMc264SingularWithoutBossSeeds() throws IOException {
        for (String mobId : List.of("abyssal_angler_leviathan", "coral_mimic_crab")) {
            Path diffPath = assetsRoot.resolve("textures/entity/v5/" + mobId + ".png");
            Path emPath = assetsRoot.resolve("textures/entity/v5/" + mobId + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
            assertTrue(Files.isRegularFile(emPath), "Missing emissive texture: " + emPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage em = ImageIO.read(emPath.toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, em.getWidth());
            assertEquals(64, em.getHeight());

            int painted = 0;
            int glowing = 0;
            int maxEmRgb = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    if (((diff.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        painted++;
                    }
                    int argb = em.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        glowing++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        maxEmRgb = Math.max(maxEmRgb, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            assertTrue(painted >= 1200, mobId + " diffuse under-painted: " + painted);
            assertTrue(glowing >= 40, mobId + " emissive glow too sparse: " + glowing);
            assertTrue(maxEmRgb <= 232, mobId + " emissive violates Bliss maxRGB<=232: " + maxEmRgb);

            Path lootPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing entity loot table: " + lootPath);
            byte[] rawBytes = Files.readAllBytes(lootPath);
            assertFalse(rawBytes.length >= 3
                            && rawBytes[0] == (byte) 0xEF
                            && rawBytes[1] == (byte) 0xBB
                            && rawBytes[2] == (byte) 0xBF,
                    "UTF-8 BOM in " + lootPath);
            String raw = new String(rawBytes, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seeds forbidden in " + mobId);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy functions key forbidden in MC 26.4 loot table: " + mobId);
            assertFalse(raw.contains("\"conditions\""),
                    "Legacy plural conditions key forbidden in MC 26.4 loot table: " + mobId);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            assertTrue(obj.getAsJsonArray("pools").size() >= 3);
            for (JsonElement pEl : obj.getAsJsonArray("pools")) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemRef = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemRef.startsWith("latexcraft:"), "Unexpected loot ref: " + itemRef);
                    String stem = itemRef.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Loot table references missing latexcraft item: " + itemRef);
                }
            }
        }
    }

    private static void assertAllPartsFinite(ModelPart part, String ctx) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                ctx + ": non-finite translation");
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                ctx + ": non-finite rotation");
        for (ModelPart child : part.getAllParts()) {
            assertTrue(Float.isFinite(child.x) && Float.isFinite(child.y) && Float.isFinite(child.z),
                    ctx + ": non-finite child translation");
            assertTrue(Float.isFinite(child.xRot) && Float.isFinite(child.yRot) && Float.isFinite(child.zRot),
                    ctx + ": non-finite child rotation");
        }
    }
}
