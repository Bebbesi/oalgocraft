package com.latexcraft.client.fbx;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.polish.FbxMaterialPolisher;
import com.latexcraft.client.fbx.polish.FbxPolishHooks;
import com.latexcraft.client.render.LatexArmorLayer;
import com.latexcraft.config.LatexClientConfig;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.classfile.AccessFlags;
import java.lang.classfile.Annotation;
import java.lang.classfile.AnnotationElement;
import java.lang.classfile.AnnotationValue;
import java.lang.classfile.Attribute;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.FieldModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.attribute.RuntimeInvisibleAnnotationsAttribute;
import java.lang.classfile.attribute.RuntimeVisibleAnnotationsAttribute;
import java.lang.classfile.constantpool.ClassEntry;
import java.lang.classfile.constantpool.PoolEntry;
import java.lang.reflect.AccessFlag;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import org.joml.Vector3f;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Verification suite for Bug #10 (v1.0.58): guarantees all 13 LatexCraft 3D FBX wearables are
 * present with smooth Bliss-safe LabPBR normal maps and that {@link FbxWearableLayer} is
 * explicitly allowlisted in {@code dev.fbxskins.client.SkinRenderer} via
 * {@code FbxSkinRendererMixin}.
 */
class FbxWearableLayerVisibilityTest {

    private static final String SHOULD_RENDER_LAYER_TARGET =
            "shouldRenderLayer(Lnet/minecraft/client/renderer/entity/layers/RenderLayer;)Z";
    private static final String IS_LAYER_COMPATIBLE_TARGET =
            "isLayerCompatible(Ljava/lang/Class;)Z";

    private static final String MIXIN_ANN_DESC = "Lorg/spongepowered/asm/mixin/Mixin;";
    private static final String INJECT_ANN_DESC = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    private static final String OVERWRITE_ANN_DESC = "Lorg/spongepowered/asm/mixin/Overwrite;";

    private static final Set<String> ALLOWED_PUBLIC_FBXSKINS_CLASSES = Set.of(
            "dev/fbxskins/client/SkinRenderer",
            "dev/fbxskins/client/SkinRenderer$Worn",
            "dev/fbxskins/model/SkinPose"
    );

    private static final Set<String> STRICT_SMOOTHED_NORMAL_PIECES = Set.of(
            "rubber_steel_chestplate",
            "rubber_steel_helmet",
            "tactical_gas_mask"
    );

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path mainClassesRoot;

    @BeforeAll
    static void locateModulePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root");
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
        mainClassesRoot = projectRoot.resolve("build/classes/java/main");
    }

    @Test
    void all13FbxModelsAndPbrTexturesExistAndAreValid() throws IOException {
        FbxWearableSlot[] slots = FbxWearableSlot.values();
        assertEquals(13, slots.length, "Expected exactly 13 FBX wearable slots");

        for (FbxWearableSlot slot : slots) {
            String piece = slot.pieceName();
            Path modelFile = assetsRoot.resolve("models/fbx/" + piece + ".fbx");
            assertTrue(Files.isRegularFile(modelFile), "Missing FBX model: " + modelFile);
            assertTrue(Files.size(modelFile) > 0L, "Empty FBX model: " + modelFile);

            for (String suffix : List.of("_base.png", "_n.png", "_s.png")) {
                Path texFile = assetsRoot.resolve("textures/fbx/" + piece + suffix);
                assertTrue(Files.isRegularFile(texFile), "Missing FBX texture: " + texFile);
                assertTrue(Files.size(texFile) > 0L, "Empty FBX texture: " + texFile);

                BufferedImage img = ImageIO.read(texFile.toFile());
                assertNotNull(img, "Unreadable PNG texture: " + texFile);
                assertTrue(img.getWidth() > 0 && img.getHeight() > 0,
                        "Invalid dimensions for " + texFile + ": " + img.getWidth() + "x" + img.getHeight());
            }
        }
    }

    @Test
    void all13FbxNormalMapsAreSmoothForBlissShaders() throws IOException {
        FbxWearableSlot[] slots = FbxWearableSlot.values();
        assertEquals(13, slots.length, "Expected exactly 13 FBX wearable slots");

        for (FbxWearableSlot slot : slots) {
            String piece = slot.pieceName();
            Path normalPath = assetsRoot.resolve("textures/fbx/" + piece + "_n.png");
            BufferedImage img = ImageIO.read(normalPath.toFile());
            assertNotNull(img, "Unreadable normal map: " + normalPath);

            int w = img.getWidth();
            int h = img.getHeight();
            int n = w * h;
            int[] pixels = img.getRGB(0, 0, w, h, null, 0, w);

            double sumR = 0.0;
            double sumG = 0.0;
            double sumSqR = 0.0;
            double sumSqG = 0.0;
            int minAlpha = 255;

            for (int argb : pixels) {
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                sumR += r;
                sumG += g;
                sumSqR += (double) r * r;
                sumSqG += (double) g * g;
                if (a < minAlpha) {
                    minAlpha = a;
                }
            }

            double meanR = sumR / n;
            double meanG = sumG / n;
            double stdR = Math.sqrt(Math.max(0.0, (sumSqR / n) - (meanR * meanR)));
            double stdG = Math.sqrt(Math.max(0.0, (sumSqG / n) - (meanG * meanG)));

            assertTrue(stdR <= 12.0,
                    piece + "_n.png R-channel std too high (" + String.format("%.2f", stdR) + " > 12.0)");
            assertTrue(stdG <= 12.0,
                    piece + "_n.png G-channel std too high (" + String.format("%.2f", stdG) + " > 12.0)");

            if (STRICT_SMOOTHED_NORMAL_PIECES.contains(piece)) {
                assertTrue(stdR <= 10.0,
                        piece + "_n.png smoothed R-channel std must be <= 10.0 (was " + String.format("%.2f", stdR) + ")");
                assertTrue(stdG <= 10.0,
                        piece + "_n.png smoothed G-channel std must be <= 10.0 (was " + String.format("%.2f", stdG) + ")");
            }

            assertTrue(meanR >= 118.0 && meanR <= 137.0,
                    piece + "_n.png R-channel mean drifted from neutral 127.5: " + String.format("%.2f", meanR));
            assertTrue(meanG >= 118.0 && meanG <= 137.0,
                    piece + "_n.png G-channel mean drifted from neutral 127.5: " + String.format("%.2f", meanG));
            assertTrue(minAlpha >= 1,
                    piece + "_n.png LabPBR height alpha must stay >= 1 (found " + minAlpha + ")");
        }
    }

    @Test
    void v66FbxPolishHotPathAndWearableTransparentRgbLeakHygienePass() throws IOException {
        // 1. All 13 FBX normal maps maintain calibrated Bliss AO (B >= 175) & POM (A >= 125) floors
        for (FbxWearableSlot slot : FbxWearableSlot.values()) {
            String piece = slot.pieceName();
            BufferedImage norm = ImageIO.read(assetsRoot.resolve("textures/fbx/" + piece + "_n.png").toFile());
            assertNotNull(norm);
            int[] pixels = norm.getRGB(0, 0, norm.getWidth(), norm.getHeight(), null, 0, norm.getWidth());
            int minB = 255;
            int minA = 255;
            for (int argb : pixels) {
                int a = (argb >>> 24) & 0xFF;
                int b = argb & 0xFF;
                if (b < minB) {
                    minB = b;
                }
                if (a < minA) {
                    minA = a;
                }
            }
            assertTrue(minB >= 175, piece + "_n.png AO B-channel dipped below 175: " + minB);
            assertTrue(minA >= 125, piece + "_n.png POM A-channel dipped below 125: " + minA);
        }

        // 2. FbxPolishHooks.polishColor(..., false) trusts passed shadowPass flag (zero redundant probes)
        //    and FbxMaterialPolisher.computeEffectiveGloss guards NaN/Inf cleanly (always finite in [0, 2]).
        float nanGloss = FbxMaterialPolisher.computeEffectiveGloss(Float.NaN, 1.5f, false);
        float nanBoost = FbxMaterialPolisher.computeEffectiveGloss(0.9f, Float.NaN, false);
        assertTrue(Float.isFinite(nanGloss) && nanGloss >= 0.0f && nanGloss <= 2.0f);
        assertTrue(Float.isFinite(nanBoost) && nanBoost >= 0.0f && nanBoost <= 2.0f);
        try {
            FbxMaterialPolisher.setOverridesForTesting(Boolean.TRUE, Boolean.FALSE);
            int directShadowOff = FbxPolishHooks.polishColor(FbxWearableSlot.CATSUIT, 0xFFCC1144, 0.95f, false);
            int directShadowOn = FbxPolishHooks.polishColor(FbxWearableSlot.CATSUIT, 0xFFCC1144, 0.95f, true);
            assertEquals(0xFFCC1144, directShadowOn, "shadowPass=true must skip specular lift");
            assertTrue(directShadowOff != directShadowOn,
                    "4-arg polishColor(..., false) must honor passed shadowPass=false without re-probing");
        } finally {
            FbxMaterialPolisher.setOverridesForTesting(null, null);
        }

        // 3. Zero transparent RGB leaks across wearable outfit icons, overlays, armor sheets & gas mask HUD
        List<String> zeroLeakPaths = List.of(
                "textures/misc/gas_mask_overlay.png",
                "textures/entity/equipment/humanoid/latex.png",
                "textures/entity/equipment/humanoid/gas_mask.png",
                "textures/entity/equipment/humanoid/tactical_gas_mask.png",
                "textures/entity/equipment/humanoid_leggings/latex.png",
                "textures/entity/equipment/humanoid_leggings/gas_mask.png",
                "textures/entity/equipment/humanoid_leggings/tactical_gas_mask.png",
                "textures/models/armor/latex_layer_1.png",
                "textures/models/armor/latex_layer_2.png",
                "textures/models/armor/rubber_steel_layer_1.png",
                "textures/models/armor/rubber_steel_layer_2.png",
                "textures/item/latex_catsuit_chest.png",
                "textures/item/latex_catsuit_leggings.png",
                "textures/item/latex_harness.png",
                "textures/item/latex_boots.png",
                "textures/item/latex_heels.png",
                "textures/item/latex_gloves.png",
                "textures/item/latex_collar.png",
                "textures/item/reinforced_collar.png",
                "textures/item/gas_mask.png",
                "textures/item/tactical_gas_mask.png",
                "textures/item/rubber_steel_helmet.png",
                "textures/item/rubber_steel_chestplate.png",
                "textures/item/rubber_steel_leggings.png",
                "textures/item/rubber_steel_boots.png"
        );
        for (String rel : zeroLeakPaths) {
            BufferedImage img = ImageIO.read(assetsRoot.resolve(rel).toFile());
            assertNotNull(img, "Missing texture: " + rel);
            int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
            for (int argb : px) {
                if (((argb >>> 24) & 0xFF) == 0) {
                    assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in " + rel);
                }
            }
        }
    }

    @Test
    void all13FbxSpecularMapsMeetLabPbr13StudioInvariants() throws IOException {
        FbxWearableSlot[] slots = FbxWearableSlot.values();
        assertEquals(13, slots.length, "Expected exactly 13 FBX wearable slots");

        for (FbxWearableSlot slot : slots) {
            String piece = slot.pieceName();
            Path specPath = assetsRoot.resolve("textures/fbx/" + piece + "_s.png");
            BufferedImage img = ImageIO.read(specPath.toFile());
            assertNotNull(img, "Unreadable specular map: " + specPath);

            int w = img.getWidth();
            int h = img.getHeight();
            int[] pixels = img.getRGB(0, 0, w, h, null, 0, w);

            int maxMetalR = 0;
            int maxDielectricR = 0;
            int glossyLatexPixels = 0;
            int emissivePixels = 0;

            for (int argb : pixels) {
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;

                if (a > 0 && a < 255) {
                    emissivePixels++;
                }

                if (g >= 230) {
                    if (r > maxMetalR) {
                        maxMetalR = r;
                    }
                    assertTrue(r < 245,
                            piece + "_s.png contains harsh mirror chrome metal pixel (R=" + r + ", G=" + g + ")");
                    assertTrue(r <= 210,
                            piece + "_s.png metal smoothness must stay <= 210 for Bliss Vulkan (found R=" + r + ")");
                } else {
                    if (r > maxDielectricR) {
                        maxDielectricR = r;
                    }
                    assertTrue(r < 245,
                            piece + "_s.png dielectric pixel has mirror-clipping smoothness R=" + r);
                    // Glossy latex / molded rubber zone (excluding intentionally matte soles/straps R<190)
                    if (r >= 190 && a == 255) {
                        glossyLatexPixels++;
                        assertTrue(r >= 205 && r <= 228,
                                piece + "_s.png glossy latex R out of studio [205..228]: R=" + r + " G=" + g);
                        assertTrue(g >= 30 && g <= 44,
                                piece + "_s.png glossy latex F0 G out of studio [30..44]: R=" + r + " G=" + g);
                    }
                }
            }

            assertTrue(glossyLatexPixels > 0,
                    piece + "_s.png must contain calibrated glossy latex pixels in R=[205..228], G=[30..44]");
            assertTrue(maxMetalR <= 210 && maxDielectricR <= 228,
                    piece + "_s.png max smoothness exceeded bounds: metal=" + maxMetalR + ", diel=" + maxDielectricR);

            if (slot == FbxWearableSlot.TACTICAL_GAS_MASK) {
                double emPct = (emissivePixels * 100.0) / pixels.length;
                assertTrue(emPct >= 5.0,
                        "tactical_gas_mask_s.png must preserve cyan NV LabPBR emissive pixels (found " + emPct + "%)");
            } else {
                assertEquals(0, emissivePixels,
                        piece + "_s.png must not have stray emissive pixels (found " + emissivePixels + ")");
            }
        }
    }

    @Test
    void all35ActualFbxMaterialNamesPreserveHardwareAndDyeLatexBody() {
        List<String> dyeable = List.of(
                "GasMask_Latex", "GasMask_Filter", "GasMask_Straps",
                "LatexBoots_Latex", "Latex_Catsuit", "Latex_Collar_Band",
                "LatexGloves_Latex", "LatexHarness_Latex", "LatexHeels_Latex",
                "ReinfCollar_Latex", "RSBoots_Rubber", "RSChest_Rubber",
                "RSHelm_Rubber", "RSLegs_Rubber", "TactMask_Latex"
        );
        List<String> preserved = List.of(
                "GasMask_Metal", "GasMask_Visor",
                "LatexBoots_Hardware", "LatexBoots_Sole",
                "Latex_Catsuit_Hardware",
                "Latex_Collar_Chrome",
                "LatexGloves_Metal",
                "LatexHarness_Steel",
                "LatexHeels_Hardware", "LatexHeels_Sole", "LatexHeels_CrimsonSole",
                "ReinfCollar_Steel",
                "RSBoots_Steel", "RSBoots_Sole",
                "RSChest_Steel",
                "RSHelm_Steel", "RSHelm_Visor",
                "RSLegs_Steel",
                "TactMask_Steel", "TactMask_Visor", "TactMask_Emissive",
                "Harness_Clasp", "Collar_Shackle", "Boot_Rivet", "Leash_Chain", "Tact_Optic"
        );

        int dye = 0xFFE02060;
        for (String name : dyeable) {
            assertTrue(FbxMaterialPolisher.shouldTintPart(name, false), "Must dye: " + name);
            assertEquals(dye, FbxMaterialPolisher.resolvePartTintArgb(name, false, dye, false));
        }
        for (String name : preserved) {
            assertFalse(FbxMaterialPolisher.shouldTintPart(name, false), "Must preserve untinted: " + name);
            assertTrue(FbxMaterialPolisher.isPreservedHardwarePartName(name), "Must be hardware: " + name);
            if (!FbxMaterialPolisher.isEmissivePartName(name)) {
                assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                        FbxMaterialPolisher.resolvePartTintArgb(name, false, dye, false));
            }
        }
        assertEquals(FbxMaterialPolisher.FULL_BRIGHT_LIGHT,
                FbxMaterialPolisher.resolvePartPackedLight("TactMask_Emissive", true, 0x00400040));
        assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                FbxMaterialPolisher.resolvePartTintArgb("TactMask_Emissive", false, dye, true));
        assertEquals(FbxMaterialPolisher.EMISSIVE_NV_OFF_TINT,
                FbxMaterialPolisher.resolvePartTintArgb("TactMask_Emissive", false, dye, false));
    }

    @Test
    void collarRigScalingAndVanillaArmorFallbackEdgeCasesHold() {
        // 1. Callie reference span (1.0x), tall custom avatar (1.5x), petite avatar (0.5x), extreme clamp
        FbxRetargeter.RigDescriptor tallRig = makeSimpleHipsHeadRig(FbxWearableLayer.CALLIE_REF_HIPS_TO_HEAD * 1.5f);
        Vector3f tallOff = FbxWearableLayer.getDefaultCollarDRingOffset(FbxWearableSlot.COLLAR, new Vector3f());
        FbxWearableLayer.scaleCollarOffsetForRig(tallRig, tallOff);
        assertEquals(FbxWearableLayer.DEFAULT_NECK_DRING_OFFSET_Z * 1.5f, tallOff.z, 1.0e-5f);

        FbxRetargeter.RigDescriptor petiteRig = makeSimpleHipsHeadRig(FbxWearableLayer.CALLIE_REF_HIPS_TO_HEAD * 0.5f);
        Vector3f petiteOff = FbxWearableLayer.getDefaultCollarDRingOffset(FbxWearableSlot.REINFORCED_COLLAR, new Vector3f());
        FbxWearableLayer.scaleCollarOffsetForRig(petiteRig, petiteOff);
        assertEquals(FbxWearableLayer.DEFAULT_REINFORCED_NECK_DRING_OFFSET_Z * 0.5f, petiteOff.z, 1.0e-5f);

        FbxRetargeter.RigDescriptor giantRig = makeSimpleHipsHeadRig(FbxWearableLayer.CALLIE_REF_HIPS_TO_HEAD * 10.0f);
        Vector3f giantOff = FbxWearableLayer.getDefaultCollarDRingOffset(FbxWearableSlot.COLLAR, new Vector3f());
        FbxWearableLayer.scaleCollarOffsetForRig(giantRig, giantOff);
        assertEquals(FbxWearableLayer.DEFAULT_NECK_DRING_OFFSET_Z * 4.0f, giantOff.z, 1.0e-5f);

        // 2. Vanilla armor suppression on FBX avatars (no boxy bleed-through when toggled off or baking)
        assertFalse(FbxWearableLayer.isSlotSuppressedOnFbxAvatar(false, FbxWearableSlot.CATSUIT));
        assertTrue(FbxWearableLayer.isSlotSuppressedOnFbxAvatar(true, FbxWearableSlot.CATSUIT));
        try {
            FbxWearableLayer.setTuningHook(new FbxWearableLayer.TuningHook() {
                @Override
                public boolean isSlotVisible(FbxWearableSlot slot) {
                    return slot != FbxWearableSlot.GAS_MASK;
                }
            });
            assertTrue(FbxWearableLayer.isSlotSuppressedOnFbxAvatar(true, FbxWearableSlot.GAS_MASK));
            assertFalse(FbxWearableLayer.isSlotSuppressedOnFbxAvatar(false, FbxWearableSlot.GAS_MASK));
        } finally {
            FbxWearableLayer.setTuningHook(null);
            LatexClientConfig.resetAll();
        }

        // 3. LatexArmorLayer specular pass alpha with glossSpecularBoost
        assertEquals(LatexArmorLayer.computeSpecularPassAlpha(0.8f),
                LatexArmorLayer.computeSpecularPassAlpha(0.8f, 1.0f));
        assertEquals(0, LatexArmorLayer.computeSpecularPassAlpha(0.8f, 0.0f));
        assertEquals(220, LatexArmorLayer.computeSpecularPassAlpha(1.0f, 2.0f));
        assertTrue(LatexArmorLayer.computeSpecularPassAlpha(Float.NaN, Float.NaN) > 0);
    }

    private static FbxRetargeter.RigDescriptor makeSimpleHipsHeadRig(float hipsToHeadDistance) {
        int[] parents = {-1, 0};
        float[] pivots = {
                0.0f, 0.0f, 0.0f,
                0.0f, -hipsToHeadDistance, 0.0f
        };
        int[] roles = new int[FbxRetargeter.BoneRole.COUNT];
        Arrays.fill(roles, -1);
        roles[FbxRetargeter.BoneRole.HIPS.ordinal()] = 0;
        roles[FbxRetargeter.BoneRole.HEAD.ordinal()] = 1;
        return FbxRetargeter.RigDescriptor.of(parents, pivots, roles);
    }

    @Test
    void fbxSkinRendererMixinHasBothDefenseInDepthAllowlistInjectors() throws IOException {
        Path mixinClassFile = mainClassesRoot.resolve(
                "com/latexcraft/client/fbx/mixin/FbxSkinRendererMixin.class");
        assertTrue(Files.isRegularFile(mixinClassFile),
                "Compiled FbxSkinRendererMixin.class not found at " + mixinClassFile);

        ClassModel model = ClassFile.of().parse(mixinClassFile);

        // 1. Verify @Mixin(value = SkinRenderer.class, remap = false)
        Annotation mixinAnn = findAnnotation(model.attributes(), MIXIN_ANN_DESC);
        assertNotNull(mixinAnn, "FbxSkinRendererMixin must carry @Mixin annotation");
        AnnotationValue remapVal = findElementValue(mixinAnn, "remap");
        assertNotNull(remapVal, "@Mixin must explicitly declare remap = false");
        assertFalse(((AnnotationValue.OfBoolean) remapVal).booleanValue(),
                "FbxSkinRendererMixin must keep remap = false");

        // 2. Verify both static HEAD cancellable require=0 injectors and zero @Overwrite methods
        boolean foundShouldRenderLayer = false;
        boolean foundIsLayerCompatible = false;

        for (MethodModel method : model.methods()) {
            assertTrue(findAnnotation(method.attributes(), OVERWRITE_ANN_DESC) == null,
                    "FbxSkinRendererMixin must NEVER use @Overwrite (found on " + method.methodName().stringValue() + ")");

            Annotation inject = findAnnotation(method.attributes(), INJECT_ANN_DESC);
            if (inject == null) {
                continue;
            }
            List<String> targets = extractStringArrayElement(inject, "method");
            if (targets.contains(SHOULD_RENDER_LAYER_TARGET)) {
                assertInjectAttributes(method, inject, SHOULD_RENDER_LAYER_TARGET,
                        "(Lnet/minecraft/client/renderer/entity/layers/RenderLayer;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
                foundShouldRenderLayer = true;
            }
            if (targets.contains(IS_LAYER_COMPATIBLE_TARGET)) {
                assertInjectAttributes(method, inject, IS_LAYER_COMPATIBLE_TARGET,
                        "(Ljava/lang/Class;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
                foundIsLayerCompatible = true;
            }
        }

        assertTrue(foundShouldRenderLayer,
                "FbxSkinRendererMixin must define an @Inject targeting " + SHOULD_RENDER_LAYER_TARGET);
        assertTrue(foundIsLayerCompatible,
                "FbxSkinRendererMixin must define an @Inject targeting " + IS_LAYER_COMPATIBLE_TARGET);

        // 3. Verify FbxWearableLayer is referenced and ZERO non-public dev.fbxskins.* classes are referenced
        boolean referencesWearableLayer = false;
        List<String> forbiddenNonPublicFbxClasses = new ArrayList<>();
        for (PoolEntry entry : model.constantPool()) {
            if (entry instanceof ClassEntry ce) {
                String internal = ce.asInternalName();
                if ("com/latexcraft/client/fbx/FbxWearableLayer".equals(internal)) {
                    referencesWearableLayer = true;
                }
                if (internal.startsWith("dev/fbxskins/") && !ALLOWED_PUBLIC_FBXSKINS_CLASSES.contains(internal)) {
                    forbiddenNonPublicFbxClasses.add(internal);
                }
            }
        }
        assertTrue(referencesWearableLayer,
                "FbxSkinRendererMixin must reference FbxWearableLayer in its allowlist injectors");
        assertEquals(List.of(), forbiddenNonPublicFbxClasses,
                "FbxSkinRendererMixin must not directly reference non-public dev.fbxskins.* classes");
    }

    @Test
    void fbxWearableLayerHasOneShotSubmitLogGuardAndZeroDirectFbxSkinsRefs() throws IOException {
        Path layerClassFile = mainClassesRoot.resolve("com/latexcraft/client/fbx/FbxWearableLayer.class");
        assertTrue(Files.isRegularFile(layerClassFile),
                "Compiled FbxWearableLayer.class not found at " + layerClassFile);

        ClassModel model = ClassFile.of().parse(layerClassFile);

        boolean hasAtomicBooleanGuard = false;
        for (FieldModel field : model.fields()) {
            if ("Ljava/util/concurrent/atomic/AtomicBoolean;".equals(field.fieldType().stringValue())
                    && field.flags().has(AccessFlag.STATIC)) {
                hasAtomicBooleanGuard = true;
                break;
            }
        }
        assertTrue(hasAtomicBooleanGuard,
                "FbxWearableLayer must define a static AtomicBoolean one-shot INFO log guard");

        for (PoolEntry entry : model.constantPool()) {
            if (entry instanceof ClassEntry ce) {
                String internal = ce.asInternalName();
                assertFalse(internal.startsWith("dev/fbxskins/"),
                        "FbxWearableLayer must stay isolated from dev.fbxskins.* (found " + internal + ")");
            }
        }
    }

    private static void assertInjectAttributes(
            MethodModel method,
            Annotation inject,
            String targetMethod,
            String expectedDescriptor
    ) {
        AccessFlags flags = method.flags();
        assertTrue(flags.has(AccessFlag.STATIC),
                "Injector for " + targetMethod + " must be static: " + method.methodName().stringValue());
        assertEquals(expectedDescriptor, method.methodType().stringValue(),
                "Unexpected injector method descriptor for " + targetMethod);

        AnnotationValue cancellable = findElementValue(inject, "cancellable");
        assertNotNull(cancellable, "@Inject for " + targetMethod + " must set cancellable = true");
        assertTrue(((AnnotationValue.OfBoolean) cancellable).booleanValue(),
                "@Inject for " + targetMethod + " must set cancellable = true");

        AnnotationValue require = findElementValue(inject, "require");
        assertNotNull(require, "@Inject for " + targetMethod + " must set require = 0");
        assertEquals(0, ((AnnotationValue.OfInt) require).intValue(),
                "@Inject for " + targetMethod + " must set require = 0");

        AnnotationValue atVal = findElementValue(inject, "at");
        assertNotNull(atVal, "@Inject for " + targetMethod + " must specify @At(\"HEAD\")");
        boolean foundHead = false;
        if (atVal instanceof AnnotationValue.OfArray arr) {
            for (AnnotationValue elem : arr.values()) {
                if (elem instanceof AnnotationValue.OfAnnotation nested) {
                    AnnotationValue loc = findElementValue(nested.annotation(), "value");
                    if (loc instanceof AnnotationValue.OfString s && "HEAD".equals(s.stringValue())) {
                        foundHead = true;
                    }
                }
            }
        } else if (atVal instanceof AnnotationValue.OfAnnotation nested) {
            AnnotationValue loc = findElementValue(nested.annotation(), "value");
            if (loc instanceof AnnotationValue.OfString s && "HEAD".equals(s.stringValue())) {
                foundHead = true;
            }
        }
        assertTrue(foundHead, "@Inject for " + targetMethod + " must inject at @At(\"HEAD\")");
    }

    private static Annotation findAnnotation(List<Attribute<?>> attributes, String descriptor) {
        for (Attribute<?> attr : attributes) {
            List<Annotation> list = null;
            if (attr instanceof RuntimeVisibleAnnotationsAttribute rva) {
                list = rva.annotations();
            } else if (attr instanceof RuntimeInvisibleAnnotationsAttribute ria) {
                list = ria.annotations();
            }
            if (list != null) {
                for (Annotation ann : list) {
                    if (descriptor.equals(ann.className().stringValue())) {
                        return ann;
                    }
                }
            }
        }
        return null;
    }

    private static AnnotationValue findElementValue(Annotation ann, String name) {
        for (AnnotationElement elem : ann.elements()) {
            if (name.equals(elem.name().stringValue())) {
                return elem.value();
            }
        }
        return null;
    }

    private static List<String> extractStringArrayElement(Annotation ann, String name) {
        AnnotationValue val = findElementValue(ann, name);
        List<String> out = new ArrayList<>();
        if (val instanceof AnnotationValue.OfArray arr) {
            for (AnnotationValue elem : arr.values()) {
                if (elem instanceof AnnotationValue.OfString s) {
                    out.add(s.stringValue());
                }
            }
        } else if (val instanceof AnnotationValue.OfString s) {
            out.add(s.stringValue());
        }
        return out;
    }
}
