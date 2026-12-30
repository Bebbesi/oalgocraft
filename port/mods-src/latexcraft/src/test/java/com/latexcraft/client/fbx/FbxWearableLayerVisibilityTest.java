package com.latexcraft.client.fbx;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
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

            assertTrue(stdR <= 16.0,
                    piece + "_n.png R-channel std too high (" + String.format("%.2f", stdR) + " > 16.0)");
            assertTrue(stdG <= 16.0,
                    piece + "_n.png G-channel std too high (" + String.format("%.2f", stdG) + " > 16.0)");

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
