package com.oalgocraft.core.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.lang.classfile.Annotation;
import java.lang.classfile.AnnotationElement;
import java.lang.classfile.AnnotationValue;
import java.lang.classfile.Attributes;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.FieldModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.attribute.RuntimeInvisibleAnnotationsAttribute;
import java.lang.classfile.attribute.RuntimeVisibleAnnotationsAttribute;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

/**
 * Verifies bytecode annotation visibility ({@code RuntimeVisibleAnnotations}) and exact MC 26.4
 * target class/field/method descriptor parity for all Wave 8 Spline & RandomSpread mixins using
 * JDK 25's standard {@link ClassFile} API (native major=69 support).
 */
final class WorldgenSplineRngMixinMetadataTest {
    private static final List<String> MIXIN_CLASSES = List.of(
            "com.oalgocraft.core.mixin.worldgen.SplineFunctionPointInputMixin",
            "com.oalgocraft.core.mixin.worldgen.SplineFunctionSamplerMixin",
            "com.oalgocraft.core.mixin.worldgen.RandomSpreadStructurePlacementMixin",
            "com.oalgocraft.core.mixin.worldgen.AbstractSpreadingStructurePlacementMixin");

    private static ClassModel parseClass(String binaryName) throws IOException {
        String resource = binaryName.replace('.', '/') + ".class";
        try (InputStream in = WorldgenSplineRngMixinMetadataTest.class.getClassLoader().getResourceAsStream(resource)) {
            assertNotNull(in, "Missing class resource: " + resource);
            return ClassFile.of().parse(in.readAllBytes());
        }
    }

    private static Annotation findAnnotation(List<Annotation> list, String desc) {
        for (Annotation ann : list) {
            if (desc.equals(ann.classSymbol().descriptorString())) {
                return ann;
            }
        }
        return null;
    }

    private static List<Annotation> visibleAnnotations(ClassModel model) {
        return model.findAttribute(Attributes.runtimeVisibleAnnotations())
                .map(RuntimeVisibleAnnotationsAttribute::annotations)
                .orElse(List.of());
    }

    private static List<Annotation> invisibleAnnotations(ClassModel model) {
        return model.findAttribute(Attributes.runtimeInvisibleAnnotations())
                .map(RuntimeInvisibleAnnotationsAttribute::annotations)
                .orElse(List.of());
    }

    private static List<Annotation> visibleAnnotations(FieldModel model) {
        return model.findAttribute(Attributes.runtimeVisibleAnnotations())
                .map(RuntimeVisibleAnnotationsAttribute::annotations)
                .orElse(List.of());
    }

    private static List<Annotation> invisibleAnnotations(FieldModel model) {
        return model.findAttribute(Attributes.runtimeInvisibleAnnotations())
                .map(RuntimeInvisibleAnnotationsAttribute::annotations)
                .orElse(List.of());
    }

    private static List<Annotation> visibleAnnotations(MethodModel model) {
        return model.findAttribute(Attributes.runtimeVisibleAnnotations())
                .map(RuntimeVisibleAnnotationsAttribute::annotations)
                .orElse(List.of());
    }

    private static List<Annotation> invisibleAnnotations(MethodModel model) {
        return model.findAttribute(Attributes.runtimeInvisibleAnnotations())
                .map(RuntimeInvisibleAnnotationsAttribute::annotations)
                .orElse(List.of());
    }

    private static AnnotationElement findElement(Annotation ann, String name) {
        for (AnnotationElement el : ann.elements()) {
            if (name.equals(el.name().stringValue())) {
                return el;
            }
        }
        return null;
    }

    private static List<String> stringArrayElement(Annotation ann, String name) {
        AnnotationElement el = findElement(ann, name);
        if (el == null) {
            return List.of();
        }
        AnnotationValue.OfArray arr = (AnnotationValue.OfArray) el.value();
        List<String> result = new ArrayList<>(arr.values().size());
        for (AnnotationValue v : arr.values()) {
            result.add(((AnnotationValue.OfString) v).stringValue());
        }
        return result;
    }

    private static String resolveTargetBinaryName(String mixinName, Annotation mixinAnn) {
        AnnotationElement valueEl = findElement(mixinAnn, "value");
        if (valueEl != null) {
            AnnotationValue.OfArray arr = (AnnotationValue.OfArray) valueEl.value();
            assertEquals(1, arr.values().size(), mixinName + " should target 1 class");
            AnnotationValue.OfClass cls = (AnnotationValue.OfClass) arr.values().getFirst();
            String desc = cls.classSymbol().descriptorString(); // e.g. Lnet/minecraft/...;
            return desc.substring(1, desc.length() - 1).replace('/', '.');
        }
        List<String> targets = stringArrayElement(mixinAnn, "targets");
        assertEquals(1, targets.size(), mixinName + " should specify 1 @Mixin target");
        return targets.getFirst();
    }

    @Test
    void allMixinsHaveRuntimeVisibleMemberAnnotationsAndExactMc264Targets() throws Exception {
        for (String mixinName : MIXIN_CLASSES) {
            ClassModel mixin = parseClass(mixinName);

            // 1. Class-level @Mixin (RetentionPolicy.CLASS -> RuntimeInvisibleAnnotations)
            Annotation mixinAnn = findAnnotation(
                    invisibleAnnotations(mixin), "Lorg/spongepowered/asm/mixin/Mixin;");
            if (mixinAnn == null) {
                mixinAnn = findAnnotation(
                        visibleAnnotations(mixin), "Lorg/spongepowered/asm/mixin/Mixin;");
            }
            assertNotNull(mixinAnn, mixinName + " missing @Mixin annotation");

            String targetBinaryName = resolveTargetBinaryName(mixinName, mixinAnn);
            ClassModel target = parseClass(targetBinaryName);

            Map<String, String> targetFields = new HashMap<>();
            for (FieldModel f : target.fields()) {
                targetFields.put(f.fieldName().stringValue(), f.fieldTypeSymbol().descriptorString());
            }
            Map<String, MethodModel> targetMethods = new HashMap<>();
            for (MethodModel m : target.methods()) {
                targetMethods.put(
                        m.methodName().stringValue() + m.methodTypeSymbol().descriptorString(), m);
            }

            // 2. Every field annotation must be RuntimeVisible (0 invisible); @Shadow fields must match MC 26.4
            for (FieldModel f : mixin.fields()) {
                String fname = f.fieldName().stringValue();
                assertTrue(
                        invisibleAnnotations(f).isEmpty(),
                        mixinName + "." + fname + " must have 0 RuntimeInvisibleAnnotations");
                List<Annotation> fVis = visibleAnnotations(f);
                if (findAnnotation(fVis, "Lorg/spongepowered/asm/mixin/Shadow;") != null) {
                    assertTrue(
                            targetFields.containsKey(fname),
                            mixinName + " @Shadow field missing in " + targetBinaryName + ": " + fname);
                    assertEquals(
                            targetFields.get(fname),
                            f.fieldTypeSymbol().descriptorString(),
                            mixinName + " @Shadow field descriptor mismatch for " + fname);
                }
            }

            // 3. Every method annotation must be RuntimeVisible (0 invisible); every @WrapMethod/@Inject target
            //    must exist verbatim in MC 26.4; no cancellable @Inject on hot paths.
            int injectorCount = 0;
            for (MethodModel m : mixin.methods()) {
                String mname = m.methodName().stringValue();
                assertTrue(
                        invisibleAnnotations(m).isEmpty(),
                        mixinName + "." + mname + " must have 0 RuntimeInvisibleAnnotations");
                List<Annotation> mVis = visibleAnnotations(m);

                Annotation wrapMethod = findAnnotation(
                        mVis, "Lcom/llamalad7/mixinextras/injector/wrapmethod/WrapMethod;");
                if (wrapMethod != null) {
                    injectorCount++;
                    List<String> methodRefs = stringArrayElement(wrapMethod, "method");
                    assertFalse(methodRefs.isEmpty(), mixinName + "." + mname + " @WrapMethod missing method=");
                    for (String ref : methodRefs) {
                        assertTrue(
                                targetMethods.containsKey(ref),
                                mixinName + "." + mname + " @WrapMethod target missing in "
                                        + targetBinaryName + ": " + ref);
                    }
                }

                Annotation inject = findAnnotation(
                        mVis, "Lorg/spongepowered/asm/mixin/injection/Inject;");
                if (inject != null) {
                    injectorCount++;
                    AnnotationElement cancellableEl = findElement(inject, "cancellable");
                    if (cancellableEl != null) {
                        assertFalse(
                                ((AnnotationValue.OfBoolean) cancellableEl.value()).booleanValue(),
                                mixinName + "." + mname + " must NOT use cancellable=true @Inject");
                    }
                    List<String> methodRefs = stringArrayElement(inject, "method");
                    assertFalse(methodRefs.isEmpty(), mixinName + "." + mname + " @Inject missing method=");
                    for (String ref : methodRefs) {
                        assertTrue(
                                targetMethods.containsKey(ref),
                                mixinName + "." + mname + " @Inject target missing in "
                                        + targetBinaryName + ": " + ref);
                    }
                }
            }
            assertTrue(injectorCount >= 1, mixinName + " must define at least one injector");
        }
    }
}
