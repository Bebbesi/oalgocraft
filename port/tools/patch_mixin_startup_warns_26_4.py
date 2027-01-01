#!/usr/bin/env python3
"""Deterministic, idempotent patcher eliminating all 8 MC 26.4 startup Mixin warnings.

Targets and fixes:
  1. `kreno-neoforge-26.4-26.3.2.jar`
     - Warning: `Reference map '' for kreno.mixins.json could not be read.`
     - Root cause: `one.pkg.kreno.shared.ModMixinBootstrap.getRefMapperConfig()` returns `""`
       instead of `null` on unobfuscated MC 26.4.
     - Fix (ASM, COMPUTE_MAXS): rewrite `getRefMapperConfig()Ljava/lang/String;` to return `null`.

  2. `Ixeris-4.7.1+26.4-neoforge.jar`
     - Warning: `Reference map 'ixeris.mixins.refmap.json' for ixeris.mixins.json could not be read.`
     - Root cause: nested JiJ JAR `META-INF/jarjar/Ixeris-4.7.1+26.4-neoforge-mod.jar` declares
       `"refmap": "ixeris.mixins.refmap.json"` in `ixeris.mixins.json` while shipping no refmap
       (MC 26.4 uses unobfuscated official Mojang mappings).
     - Fix (JSON + JiJ): remove `"refmap"` from inner `ixeris.mixins.json`, repacking the inner
       JAR cleanly and keeping `META-INF/jarjar/*.jar` stored as `ZIP_STORED`.

  3. `papi-neoforge-26.4-1.4.2.jar`
     - Warning 3: `Error loading class: net/minecraft/client/renderer/texture/TextureUtil`
       Root cause: `PapiMixinConfigPlugin.resolveMinecraftVersion()` yields `""` on NeoForge 26.4
       because none of the checked system properties are set; `below("1.19.4")` then compares
       `""` (0) < `1.19.4` and returns `true`, enabling the pre-1.19.4 `TextureUtilFreeBufferMixin`
       (whose fix is already built into vanilla MC 26.4 `com.mojang.blaze3d.platform.TextureUtil`).
       Fix (ASM, COMPUTE_MAXS): guard `PapiMixinConfigPlugin.below(String)` to return `false` when
       `this.minecraftVersion` is null or empty.
     - Warning 4: `Error loading class: software/bernie/geckolib/renderer/GeoArmorRenderer`
       Root cause: obsolete 1.21 `GeckoLibArmorRendererMixin` (clears legacy `currentEntity` field
       which no longer exists in stateless MC 26.4 GeckoLib 5 `com.geckolib.renderer.GeoArmorRenderer`).
       Fix (JSON): remove `GeckoLibArmorRendererMixin` from `papi-modtarget.mixins.json`.
     - Warning 5: `Error loading class: mezz/jei/gui/recipes/RecipeTransferButton`
       Root cause: obsolete 1.21 `JeiRecipeTransferButtonMixin` (clears legacy `parentContainer`
       field; MC 26.4 JEI replaced `RecipeTransferButton` with `RecipeTransferButtonController`
       which uses a dynamic `Supplier` with no `parentContainer` field).
       Fix (JSON): remove `JeiRecipeTransferButtonMixin` from `papi-modtarget.mixins.json`.
     - Warning 6: `Error loading class: rearth/oritech/client/renderers/RefineryRenderer`
       Root cause (fix-dont-remove): Oritech moved `RefineryRenderer` to package
       `rearth.oritech.client.renderers.blocks.RefineryRenderer` in MC 26.4, and it STILL holds
       the mutable `private final Map<Long, VisualTankHeights> tankHeights` cleared by Papi's
       `StaleModStateFix` on client world leave!
       Fix (ASM, COMPUTE_MAXS): retarget `OritechRefineryRendererMixin`'s `@Mixin(targets=...)`
       from `rearth.oritech.client.renderers.RefineryRenderer` to
       `rearth.oritech.client.renderers.blocks.RefineryRenderer`, restoring the real leak fix!

  4. `Gnetum-4.8.0+26.4.1-neoforge.jar`
     - Warnings 7 & 8: `Error loading class: xaero/common/events/ClientEvents` and
       `Error loading class: xaero/common/core/XaeroMinimapCore`
     - Root cause: `gnetum.mixins.json` unconditionally registers two 100% empty stub `@Pseudo`
       mixin classes (`compat.xaerominimap.ClientEventsMixin`, `compat.xaerominimap.XaeroMinimapCoreMixin`)
       with zero fields/methods/injections, while Xaero's Minimap is not installed (JourneyMap is used).
     - Fix (JSON): remove those two empty stub entries from `gnetum.mixins.json` (touches NO `.class`
       files, stacking cleanly with Gnetum bytecode compat patchers).

Usage:
  python port/tools/patch_mixin_startup_warns_26_4.py --check --mods <mods_dir>
  python port/tools/patch_mixin_startup_warns_26_4.py --apply --mods <mods_dir>
  python port/tools/patch_mixin_startup_warns_26_4.py --self-test --mods <mods_dir>
  python port/tools/patch_mixin_startup_warns_26_4.py --check <mods_dir_or_jar>
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAR_KRENO = "kreno-neoforge-26.4-26.3.2.jar"
JAR_IXERIS = "Ixeris-4.7.1+26.4-neoforge.jar"
JAR_PAPI = "papi-neoforge-26.4-1.4.2.jar"
JAR_GNETUM = "Gnetum-4.8.0+26.4.1-neoforge.jar"

ALL_TARGET_JARS = (JAR_KRENO, JAR_IXERIS, JAR_PAPI, JAR_GNETUM)

KRENO_BOOTSTRAP_CLS = "one/pkg/kreno/shared/ModMixinBootstrap.class"
IXERIS_INNER_JAR = "META-INF/jarjar/Ixeris-4.7.1+26.4-neoforge-mod.jar"
IXERIS_MIXIN_JSON = "ixeris.mixins.json"
PAPI_PLUGIN_CLS = "com/dipilodopilasaurus/putapluginit/mixin/PapiMixinConfigPlugin.class"
PAPI_ORITECH_MIXIN_CLS = "com/dipilodopilasaurus/putapluginit/mixin/modtarget/OritechRefineryRendererMixin.class"
PAPI_MODTARGET_JSON = "papi-modtarget.mixins.json"
PAPI_REMOVE_MODTARGET = ("GeckoLibArmorRendererMixin", "JeiRecipeTransferButtonMixin")
GNETUM_MIXIN_JSON = "gnetum.mixins.json"
GNETUM_REMOVE_XAERO = (
    "compat.xaerominimap.ClientEventsMixin",
    "compat.xaerominimap.XaeroMinimapCoreMixin",
)

JAVA_ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMixinStartupWarns26_4 {
    static final String KRENO_CLS = "one/pkg/kreno/shared/ModMixinBootstrap";
    static final String PAPI_PLUGIN_CLS = "com/dipilodopilasaurus/putapluginit/mixin/PapiMixinConfigPlugin";
    static final String PAPI_ORITECH_CLS = "com/dipilodopilasaurus/putapluginit/mixin/modtarget/OritechRefineryRendererMixin";

    static final String OLD_ORITECH_TARGET = "rearth.oritech.client.renderers.RefineryRenderer";
    static final String NEW_ORITECH_TARGET = "rearth.oritech.client.renderers.blocks.RefineryRenderer";

    static void verifyClass(byte[] bytes, String label) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        if (vn.version > Opcodes.V25) {
            throw new IllegalStateException("Class major > JAVA_25 in " + label + ": " + vn.version);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "BasicVerifier failed in " + label + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            int t = n.getType();
            if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) {
                continue;
            }
            list.add(n);
        }
        return list;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    // --- 1. Kreno ModMixinBootstrap.getRefMapperConfig() -> null ---
    static boolean isKrenoPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = reqMethod(cn, "getRefMapperConfig", "()Ljava/lang/String;");
        List<AbstractInsnNode> insns = realInsns(mn);
        return insns.size() == 2
            && insns.get(0).getOpcode() == Opcodes.ACONST_NULL
            && insns.get(1).getOpcode() == Opcodes.ARETURN;
    }

    static byte[] patchKreno(byte[] raw) {
        if (isKrenoPatched(raw)) return null;
        ClassNode check = new ClassNode();
        new ClassReader(raw).accept(check, 0);
        MethodNode mn = reqMethod(check, "getRefMapperConfig", "()Ljava/lang/String;");
        List<AbstractInsnNode> insns = realInsns(mn);
        if (insns.size() != 2
            || !(insns.get(0) instanceof LdcInsnNode ldc)
            || !"".equals(ldc.cst)
            || insns.get(1).getOpcode() != Opcodes.ARETURN) {
            throw new IllegalStateException("Unexpected bytecode in Kreno getRefMapperConfig()");
        }
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor mv = super.visitMethod(access, name, desc, sig, ex);
                if ("getRefMapperConfig".equals(name) && "()Ljava/lang/String;".equals(desc)) {
                    mv.visitCode();
                    mv.visitInsn(Opcodes.ACONST_NULL);
                    mv.visitInsn(Opcodes.ARETURN);
                    mv.visitMaxs(1, 1);
                    mv.visitEnd();
                    return null;
                }
                return mv;
            }
        };
        cr.accept(cv, 0);
        byte[] out = cw.toByteArray();
        verifyClass(out, KRENO_CLS);
        if (!isKrenoPatched(out)) {
            throw new IllegalStateException("Post-check failed for " + KRENO_CLS);
        }
        return out;
    }

    // --- 2. Papi PapiMixinConfigPlugin.below(String) -> false on null/empty minecraftVersion ---
    static boolean isPapiPluginPatched(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = reqMethod(cn, "below", "(Ljava/lang/String;)Z");
        boolean sawGetField = false;
        boolean sawIfNull = false;
        boolean sawIsEmpty = false;
        boolean sawCompare = false;
        for (AbstractInsnNode n : realInsns(mn)) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETFIELD
                && PAPI_PLUGIN_CLS.equals(fi.owner)
                && "minecraftVersion".equals(fi.name)) {
                sawGetField = true;
            } else if (n.getOpcode() == Opcodes.IFNULL) {
                sawIfNull = true;
            } else if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "java/lang/String".equals(mi.owner)
                && "isEmpty".equals(mi.name)
                && "()Z".equals(mi.desc)) {
                sawIsEmpty = true;
            } else if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && PAPI_PLUGIN_CLS.equals(mi.owner)
                && "compareVersions".equals(mi.name)
                && "(Ljava/lang/String;Ljava/lang/String;)I".equals(mi.desc)) {
                sawCompare = true;
            }
        }
        return sawGetField && sawIfNull && sawIsEmpty && sawCompare;
    }

    static byte[] patchPapiPlugin(byte[] raw) {
        if (isPapiPluginPatched(raw)) return null;
        ClassNode check = new ClassNode();
        new ClassReader(raw).accept(check, 0);
        reqMethod(check, "below", "(Ljava/lang/String;)Z");
        reqMethod(check, "compareVersions", "(Ljava/lang/String;Ljava/lang/String;)I");

        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor mv = super.visitMethod(access, name, desc, sig, ex);
                if ("below".equals(name) && "(Ljava/lang/String;)Z".equals(desc)) {
                    Label lNullOrEmpty = new Label();
                    Label lRetFalse = new Label();
                    mv.visitCode();
                    mv.visitVarInsn(Opcodes.ALOAD, 0);
                    mv.visitFieldInsn(Opcodes.GETFIELD, PAPI_PLUGIN_CLS, "minecraftVersion", "Ljava/lang/String;");
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitJumpInsn(Opcodes.IFNULL, lNullOrEmpty);
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false);
                    mv.visitJumpInsn(Opcodes.IFNE, lNullOrEmpty);
                    mv.visitVarInsn(Opcodes.ALOAD, 1);
                    mv.visitMethodInsn(
                        Opcodes.INVOKESTATIC, PAPI_PLUGIN_CLS,
                        "compareVersions", "(Ljava/lang/String;Ljava/lang/String;)I", false);
                    mv.visitJumpInsn(Opcodes.IFGE, lRetFalse);
                    mv.visitInsn(Opcodes.ICONST_1);
                    mv.visitInsn(Opcodes.IRETURN);
                    mv.visitLabel(lNullOrEmpty);
                    mv.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[] { "java/lang/String" });
                    mv.visitInsn(Opcodes.POP);
                    mv.visitLabel(lRetFalse);
                    mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                    mv.visitInsn(Opcodes.ICONST_0);
                    mv.visitInsn(Opcodes.IRETURN);
                    mv.visitMaxs(2, 2);
                    mv.visitEnd();
                    return null;
                }
                return mv;
            }
        };
        cr.accept(cv, 0);
        byte[] out = cw.toByteArray();
        verifyClass(out, PAPI_PLUGIN_CLS);
        if (!isPapiPluginPatched(out)) {
            throw new IllegalStateException("Post-check failed for " + PAPI_PLUGIN_CLS);
        }
        return out;
    }

    // --- 3. Papi OritechRefineryRendererMixin @Mixin(targets=...) retarget ---
    static List<String> readMixinTargets(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        List<String> targets = new ArrayList<>();
        List<AnnotationNode> all = new ArrayList<>();
        if (cn.invisibleAnnotations != null) all.addAll(cn.invisibleAnnotations);
        if (cn.visibleAnnotations != null) all.addAll(cn.visibleAnnotations);
        for (AnnotationNode an : all) {
            if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("targets".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list) {
                        for (Object o : list) {
                            if (o instanceof String s) targets.add(s);
                        }
                    }
                }
            }
        }
        return targets;
    }

    static boolean isPapiOritechPatched(byte[] raw) {
        List<String> targets = readMixinTargets(raw);
        return targets.contains(NEW_ORITECH_TARGET) && !targets.contains(OLD_ORITECH_TARGET);
    }

    static byte[] patchPapiOritech(byte[] raw) {
        if (isPapiOritechPatched(raw)) return null;
        List<String> targets = readMixinTargets(raw);
        if (!targets.contains(OLD_ORITECH_TARGET)) {
            throw new IllegalStateException(
                "Expected target " + OLD_ORITECH_TARGET + " in " + PAPI_ORITECH_CLS + ", found " + targets);
        }
        final int[] replaced = { 0 };
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                AnnotationVisitor av = super.visitAnnotation(desc, visible);
                if (!"Lorg/spongepowered/asm/mixin/Mixin;".equals(desc) || av == null) {
                    return av;
                }
                return new AnnotationVisitor(Opcodes.ASM9, av) {
                    @Override
                    public AnnotationVisitor visitArray(String name) {
                        AnnotationVisitor arrAv = super.visitArray(name);
                        if (!"targets".equals(name) || arrAv == null) {
                            return arrAv;
                        }
                        return new AnnotationVisitor(Opcodes.ASM9, arrAv) {
                            @Override
                            public void visit(String elemName, Object value) {
                                if (OLD_ORITECH_TARGET.equals(value)) {
                                    replaced[0]++;
                                    super.visit(elemName, NEW_ORITECH_TARGET);
                                } else {
                                    super.visit(elemName, value);
                                }
                            }
                        };
                    }
                };
            }
        };
        cr.accept(cv, 0);
        if (replaced[0] != 1) {
            throw new IllegalStateException("Expected 1 target replacement in " + PAPI_ORITECH_CLS + ", got " + replaced[0]);
        }
        byte[] out = cw.toByteArray();
        verifyClass(out, PAPI_ORITECH_CLS);
        if (!isPapiOritechPatched(out)) {
            throw new IllegalStateException("Post-check failed for " + PAPI_ORITECH_CLS);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String op = args[0];
        String kind = args[1];
        Path inPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        if ("check".equals(op)) {
            boolean ok = switch (kind) {
                case "kreno" -> isKrenoPatched(raw);
                case "papi_plugin" -> isPapiPluginPatched(raw);
                case "papi_oritech" -> isPapiOritechPatched(raw);
                default -> throw new IllegalArgumentException("Unknown kind: " + kind);
            };
            System.out.println(ok ? "CHECK_OK" : "CHECK_PENDING");
            System.exit(ok ? 0 : 1);
            return;
        }
        if ("apply".equals(op)) {
            Path outPath = Path.of(args[3]);
            byte[] out = switch (kind) {
                case "kreno" -> patchKreno(raw);
                case "papi_plugin" -> patchPapiPlugin(raw);
                case "papi_oritech" -> patchPapiOritech(raw);
                default -> throw new IllegalArgumentException("Unknown kind: " + kind);
            };
            if (out == null) {
                System.out.println("ALREADY_PATCHED");
            } else {
                Files.createDirectories(outPath.getParent());
                Files.write(outPath, out);
                System.out.println("PATCHED");
            }
            return;
        }
        throw new IllegalArgumentException("Unknown op: " + op);
    }
}
"""

JAVA_RUNTIME_PROBE = r"""
import java.lang.reflect.*;

public class RuntimeVerifyProbe {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("papi".equals(mode)) {
            Class<?> cls = Class.forName("com.dipilodopilasaurus.putapluginit.mixin.PapiMixinConfigPlugin");
            Object plugin = cls.getDeclaredConstructor().newInstance();
            Field mcVer = cls.getDeclaredField("minecraftVersion");
            mcVer.setAccessible(true);
            Method below = cls.getDeclaredMethod("below", String.class);
            below.setAccessible(true);
            Method shouldApply = cls.getDeclaredMethod("shouldApplyMixin", String.class, String.class);

            // Empty string (NeoForge 26.4 when fml.mcVersion is unset)
            mcVer.set(plugin, "");
            if ((boolean) below.invoke(plugin, "1.19.4")) throw new AssertionError("empty should NOT be below 1.19.4");
            if ((boolean) below.invoke(plugin, "1.21.5")) throw new AssertionError("empty should NOT be below 1.21.5");
            // End-to-end shouldApplyMixin for TextureUtilFreeBufferMixin and MinecraftScreenshotMixin
            boolean applyTex = (boolean) shouldApply.invoke(
                plugin,
                "net.minecraft.client.renderer.texture.TextureUtil",
                "com.dipilodopilasaurus.putapluginit.mixin.memoryleakfix.TextureUtilFreeBufferMixin");
            if (applyTex) throw new AssertionError("TextureUtilFreeBufferMixin must NOT apply when mcVersion is empty");
            boolean applyShot = (boolean) shouldApply.invoke(
                plugin,
                "net.minecraft.client.Screenshot",
                "com.dipilodopilasaurus.putapluginit.mixin.memoryleakfix.MinecraftScreenshotMixin");
            if (applyShot) throw new AssertionError("MinecraftScreenshotMixin must NOT apply when mcVersion is empty");

            // Null string
            mcVer.set(plugin, null);
            if ((boolean) below.invoke(plugin, "1.19.4")) throw new AssertionError("null should NOT be below 1.19.4");

            // Explicit 26.4
            mcVer.set(plugin, "26.4");
            if ((boolean) below.invoke(plugin, "1.19.4")) throw new AssertionError("26.4 should NOT be below 1.19.4");
            if ((boolean) below.invoke(plugin, "1.21.5")) throw new AssertionError("26.4 should NOT be below 1.21.5");

            // Legacy 1.19.2 still returns true
            mcVer.set(plugin, "1.19.2");
            if (!(boolean) below.invoke(plugin, "1.19.4")) throw new AssertionError("1.19.2 SHOULD be below 1.19.4");

            // Load OritechRefineryRendererMixin without initializing to force full JVM bytecode verification
            Class.forName(
                "com.dipilodopilasaurus.putapluginit.mixin.modtarget.OritechRefineryRendererMixin",
                false, RuntimeVerifyProbe.class.getClassLoader());
            System.out.println("PAPI_RUNTIME_VERIFY_OK");
        } else if ("kreno".equals(mode)) {
            Class<?> cls = Class.forName(
                "one.pkg.kreno.shared.ModMixinBootstrap",
                false, RuntimeVerifyProbe.class.getClassLoader());
            Method m = cls.getDeclaredMethod("getRefMapperConfig");
            if (m.getReturnType() != String.class) {
                throw new AssertionError("Unexpected return type: " + m.getReturnType());
            }
            System.out.println("KRENO_RUNTIME_VERIFY_OK");
        }
    }
}
"""

JAVA_MIXIN_INFO_STUB = r"""
package org.spongepowered.asm.mixin.extensibility;
public interface IMixinInfo {}
"""

JAVA_MIXIN_PLUGIN_STUB = r"""
package org.spongepowered.asm.mixin.extensibility;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.tree.ClassNode;
public interface IMixinConfigPlugin {
    void onLoad(String mixinPackage);
    String getRefMapperConfig();
    boolean shouldApplyMixin(String targetClassName, String mixinClassName);
    void acceptTargets(Set<String> myTargets, Set<String> otherTargets);
    List<String> getMixins();
    void preApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo);
    void postApply(String targetClassName, ClassNode targetClass, String mixinClassName, IMixinInfo mixinInfo);
}
"""


class AsmRunner:
    """Compiles the inline OW2 ASM 9 helper once per run and invokes it for class transforms."""

    def __init__(self, asm_dir: str | None = None) -> None:
        self._asm_dir = asm_dir
        self._td: tempfile.TemporaryDirectory[str] | None = None
        self._wd: Path | None = None
        self._java: str = ""
        self._cp: str = ""

    def _ensure_compiled(self) -> None:
        if self._wd is not None:
            return
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(self._asm_dir)
        self._td = tempfile.TemporaryDirectory(prefix="mixin_hygiene_asm_")
        self._wd = Path(self._td.name)
        src = self._wd / "PatchMixinStartupWarns26_4.java"
        src.write_text(JAVA_ASM_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(self._wd), str(src)], check=True)
        sep = ";" if sys.platform == "win32" else ":"
        self._java = java
        self._cp = f"{self._wd}{sep}{asm_cp}"

    def check_class(self, kind: str, raw: bytes) -> bool:
        self._ensure_compiled()
        assert self._wd is not None
        in_file = self._wd / f"in_{kind}.class"
        in_file.write_bytes(raw)
        res = subprocess.run(
            [self._java, "-cp", self._cp, "PatchMixinStartupWarns26_4", "check", kind, str(in_file)],
            capture_output=True,
            text=True,
        )
        msg = (res.stdout + res.stderr).strip()
        if res.returncode == 0 and "CHECK_OK" in msg:
            return True
        if res.returncode == 1 and "CHECK_PENDING" in msg:
            return False
        raise RuntimeError(f"ASM check failed ({kind}, rc={res.returncode}): {msg}")

    def patch_class(self, kind: str, raw: bytes) -> bytes | None:
        self._ensure_compiled()
        assert self._wd is not None
        in_file = self._wd / f"in_{kind}.class"
        out_file = self._wd / f"out_{kind}.class"
        in_file.write_bytes(raw)
        if out_file.exists():
            out_file.unlink()
        res = subprocess.run(
            [self._java, "-cp", self._cp, "PatchMixinStartupWarns26_4", "apply", kind, str(in_file), str(out_file)],
            capture_output=True,
            text=True,
        )
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed ({kind}, rc={res.returncode}): {msg}")
        if "ALREADY_PATCHED" in msg and not out_file.exists():
            return None
        return out_file.read_bytes()

    def close(self) -> None:
        if self._td is not None:
            self._td.cleanup()
            self._td = None
            self._wd = None


def _is_jij_or_jar_entry(name: str) -> bool:
    low = name.lower()
    return low.endswith(".jar") or low.startswith("meta-inf/jarjar/") and low.endswith(".jar")


def _write_deterministic_zip_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, data: bytes) -> None:
    comp = (
        zipfile.ZIP_STORED
        if (zi.is_dir() or _is_jij_or_jar_entry(zi.filename) or zi.compress_type == zipfile.ZIP_STORED)
        else zipfile.ZIP_DEFLATED
    )
    out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
    out_zi.compress_type = comp
    out_zi.external_attr = zi.external_attr
    out_zi.create_system = zi.create_system
    out_zi.comment = zi.comment
    out_zi.extra = b""
    if comp == zipfile.ZIP_STORED:
        out_zi.file_size = len(data)
        out_zi.compress_size = len(data)
        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
    else:
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                if zi.filename in seen:
                    raise RuntimeError(f"Duplicate entry in source JAR {jar_path.name}: {zi.filename}")
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                _write_deterministic_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
            bad_jij = [
                i.filename
                for i in zchk.infolist()
                if i.filename.lower().startswith("meta-inf/jarjar/")
                and i.filename.lower().endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"Non-ZIP_STORED JiJ entries in {jar_path.name}: {bad_jij}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _rewrite_zip_bytes(raw_zip: bytes, replacements: dict[str, bytes]) -> bytes:
    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zin, zipfile.ZipFile(out_buf, "w") as zout:
        seen: set[str] = set()
        for zi in zin.infolist():
            if is_signature_entry(zi.filename):
                continue
            if zi.filename in seen:
                raise RuntimeError(f"Duplicate entry in nested JAR: {zi.filename}")
            seen.add(zi.filename)
            data = replacements.get(zi.filename)
            if data is None:
                data = zin.read(zi.filename)
            _write_deterministic_zip_entry(zout, zi, data)
    result = out_buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(result), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt entry in rewritten nested JAR: {bad}")
        if len(zchk.namelist()) != len(set(zchk.namelist())):
            raise RuntimeError("Duplicate entries in rewritten nested JAR")
    return result


# --- Per-JAR check & apply ---

def check_kreno(jar_path: Path, asm: AsmRunner) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if KRENO_BOOTSTRAP_CLS not in zf.namelist():
            raise RuntimeError(f"{jar_path.name}: missing {KRENO_BOOTSTRAP_CLS}")
        ok = asm.check_class("kreno", zf.read(KRENO_BOOTSTRAP_CLS))
    return ok, ("ModMixinBootstrap.getRefMapperConfig=null" if ok else "ModMixinBootstrap.getRefMapperConfig returns ''")


def apply_kreno(jar_path: Path, asm: AsmRunner) -> tuple[str, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if KRENO_BOOTSTRAP_CLS not in zf.namelist():
            raise RuntimeError(f"{jar_path.name}: missing {KRENO_BOOTSTRAP_CLS}")
        out = asm.patch_class("kreno", zf.read(KRENO_BOOTSTRAP_CLS))
    if out is None:
        return "ALREADY_PATCHED", "ModMixinBootstrap.getRefMapperConfig=null"
    _rewrite_jar(jar_path, {KRENO_BOOTSTRAP_CLS: out})
    return "PATCHED", "ModMixinBootstrap.getRefMapperConfig->null"


def check_ixeris(jar_path: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if IXERIS_INNER_JAR not in zf.namelist():
            raise RuntimeError(f"{jar_path.name}: missing {IXERIS_INNER_JAR}")
        inner_info = zf.getinfo(IXERIS_INNER_JAR)
        if inner_info.compress_type != zipfile.ZIP_STORED:
            return False, f"{IXERIS_INNER_JAR} is not ZIP_STORED"
        with zipfile.ZipFile(io.BytesIO(zf.read(IXERIS_INNER_JAR)), "r") as inner:
            if IXERIS_MIXIN_JSON not in inner.namelist():
                raise RuntimeError(f"{jar_path.name}!/{IXERIS_INNER_JAR}: missing {IXERIS_MIXIN_JSON}")
            cfg = json.loads(inner.read(IXERIS_MIXIN_JSON).decode("utf-8"))
            if "refmap" in cfg:
                return False, f"ixeris.mixins.json still has refmap={cfg['refmap']!r}"
    return True, "ixeris.mixins.json has no refmap + JiJ ZIP_STORED"


def apply_ixeris(jar_path: Path) -> tuple[str, str]:
    ok, msg = check_ixeris(jar_path)
    if ok:
        return "ALREADY_PATCHED", msg
    with zipfile.ZipFile(jar_path, "r") as zf:
        inner_raw = zf.read(IXERIS_INNER_JAR)
    with zipfile.ZipFile(io.BytesIO(inner_raw), "r") as inner:
        cfg = json.loads(inner.read(IXERIS_MIXIN_JSON).decode("utf-8"))
    removed = cfg.pop("refmap", None)
    new_json = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
    new_inner = _rewrite_zip_bytes(inner_raw, {IXERIS_MIXIN_JSON: new_json})
    _rewrite_jar(jar_path, {IXERIS_INNER_JAR: new_inner})
    return "PATCHED", f"removed refmap={removed!r} from {IXERIS_INNER_JAR}!/{IXERIS_MIXIN_JSON}"


def check_papi(jar_path: Path, asm: AsmRunner) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (PAPI_PLUGIN_CLS, PAPI_ORITECH_MIXIN_CLS, PAPI_MODTARGET_JSON):
            if req not in names:
                raise RuntimeError(f"{jar_path.name}: missing {req}")
        plugin_ok = asm.check_class("papi_plugin", zf.read(PAPI_PLUGIN_CLS))
        oritech_ok = asm.check_class("papi_oritech", zf.read(PAPI_ORITECH_MIXIN_CLS))
        cfg = json.loads(zf.read(PAPI_MODTARGET_JSON).decode("utf-8"))
        client_list = cfg.get("client", [])
        stale_present = [m for m in PAPI_REMOVE_MODTARGET if m in client_list]
        oritech_listed = "OritechRefineryRendererMixin" in client_list
        json_ok = (not stale_present) and oritech_listed
    ok = plugin_ok and oritech_ok and json_ok
    detail = f"below_guard={plugin_ok} oritech_retarget={oritech_ok} modtarget_json={json_ok}(stale={stale_present})"
    return ok, detail


def apply_papi(jar_path: Path, asm: AsmRunner) -> tuple[str, str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (PAPI_PLUGIN_CLS, PAPI_ORITECH_MIXIN_CLS, PAPI_MODTARGET_JSON):
            if req not in names:
                raise RuntimeError(f"{jar_path.name}: missing {req}")
        plugin_out = asm.patch_class("papi_plugin", zf.read(PAPI_PLUGIN_CLS))
        if plugin_out is not None:
            replacements[PAPI_PLUGIN_CLS] = plugin_out
            notes.append("PapiMixinConfigPlugin.below")
        oritech_out = asm.patch_class("papi_oritech", zf.read(PAPI_ORITECH_MIXIN_CLS))
        if oritech_out is not None:
            replacements[PAPI_ORITECH_MIXIN_CLS] = oritech_out
            notes.append("OritechRefineryRendererMixin->blocks.RefineryRenderer")
        cfg = json.loads(zf.read(PAPI_MODTARGET_JSON).decode("utf-8"))
        client_list = cfg.get("client", [])
        if any(m in client_list for m in PAPI_REMOVE_MODTARGET):
            cfg["client"] = [m for m in client_list if m not in PAPI_REMOVE_MODTARGET]
            replacements[PAPI_MODTARGET_JSON] = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
            notes.append("removed_obsolete_geckolib_jei_modtarget")
    if not replacements:
        return "ALREADY_PATCHED", "all 3 papi sub-patches present"
    _rewrite_jar(jar_path, replacements)
    return "PATCHED", ", ".join(notes)


def check_gnetum(jar_path: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if GNETUM_MIXIN_JSON not in zf.namelist():
            raise RuntimeError(f"{jar_path.name}: missing {GNETUM_MIXIN_JSON}")
        cfg = json.loads(zf.read(GNETUM_MIXIN_JSON).decode("utf-8"))
        client_list = cfg.get("client", [])
        present = [m for m in GNETUM_REMOVE_XAERO if m in client_list]
        if present:
            return False, f"gnetum.mixins.json still lists {present}"
    return True, "gnetum.mixins.json has no dead xaerominimap stub mixins"


def apply_gnetum(jar_path: Path) -> tuple[str, str]:
    ok, msg = check_gnetum(jar_path)
    if ok:
        return "ALREADY_PATCHED", msg
    with zipfile.ZipFile(jar_path, "r") as zf:
        cfg = json.loads(zf.read(GNETUM_MIXIN_JSON).decode("utf-8"))
    cfg["client"] = [m for m in cfg.get("client", []) if m not in GNETUM_REMOVE_XAERO]
    new_json = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
    _rewrite_jar(jar_path, {GNETUM_MIXIN_JSON: new_json})
    return "PATCHED", "removed dead compat.xaerominimap stubs from gnetum.mixins.json"


def _dispatch_check(jar_path: Path, asm: AsmRunner) -> tuple[bool, str]:
    name = jar_path.name
    if name == JAR_KRENO:
        return check_kreno(jar_path, asm)
    if name == JAR_IXERIS:
        return check_ixeris(jar_path)
    if name == JAR_PAPI:
        return check_papi(jar_path, asm)
    if name == JAR_GNETUM:
        return check_gnetum(jar_path)
    raise RuntimeError(f"Unsupported JAR for this patcher: {name}")


def _dispatch_apply(jar_path: Path, asm: AsmRunner) -> tuple[str, str]:
    name = jar_path.name
    if name == JAR_KRENO:
        return apply_kreno(jar_path, asm)
    if name == JAR_IXERIS:
        return apply_ixeris(jar_path)
    if name == JAR_PAPI:
        return apply_papi(jar_path, asm)
    if name == JAR_GNETUM:
        return apply_gnetum(jar_path)
    raise RuntimeError(f"Unsupported JAR for this patcher: {name}")


def _resolve_targets(target: Path, require_all: bool) -> list[Path]:
    if target.is_file():
        if target.name not in ALL_TARGET_JARS:
            raise RuntimeError(f"Unrecognized target JAR: {target.name} (expected one of {ALL_TARGET_JARS})")
        return [target]
    if not target.is_dir():
        raise RuntimeError(f"Path not found: {target}")
    found: list[Path] = []
    missing: list[str] = []
    for name in ALL_TARGET_JARS:
        p = target / name
        if p.is_file():
            found.append(p)
        else:
            missing.append(name)
    if require_all and missing:
        raise RuntimeError(f"Missing required target JAR(s) in {target}: {', '.join(missing)}")
    if not found:
        raise RuntimeError(f"No matching target JARs found in {target} (expected any of {', '.join(ALL_TARGET_JARS)})")
    if missing:
        print(f"INFO: skipping absent optional/client-only JAR(s): {', '.join(missing)}")
    return found


def _run_jvm_verify_probe(jar_path: Path, mode: str, asm_dir: str | None = None) -> None:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix=f"mixin_hygiene_jvm_{mode}_") as td:
        wd = Path(td)
        stub_dir = wd / "org" / "spongepowered" / "asm" / "mixin" / "extensibility"
        stub_dir.mkdir(parents=True, exist_ok=True)
        info_src = stub_dir / "IMixinInfo.java"
        info_src.write_text(JAVA_MIXIN_INFO_STUB, encoding="utf-8")
        stub_src = stub_dir / "IMixinConfigPlugin.java"
        stub_src.write_text(JAVA_MIXIN_PLUGIN_STUB, encoding="utf-8")
        probe_src = wd / "RuntimeVerifyProbe.java"
        probe_src.write_text(JAVA_RUNTIME_PROBE, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(info_src), str(stub_src), str(probe_src)], check=True)
        sep = ";" if sys.platform == "win32" else ":"
        cp = f"{wd}{sep}{asm_cp}{sep}{jar_path}"
        res = subprocess.run(
            [java, "-Xverify:all", "-cp", cp, "RuntimeVerifyProbe", mode],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(
                f"JVM -Xverify:all probe failed for {jar_path.name}: {(res.stdout + res.stderr).strip()}"
            )
        print(f"  JVM_VERIFY ({jar_path.name}): {res.stdout.strip()}")


def self_test(targets: list[Path], asm: AsmRunner, asm_dir: str | None = None) -> None:
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="mixin_hygiene_st_") as td:
        wd = Path(td)
        for src_jar in targets:
            dir_a = wd / "a"
            dir_b = wd / "b"
            dir_a.mkdir(exist_ok=True)
            dir_b.mkdir(exist_ok=True)
            a = dir_a / src_jar.name
            b = dir_b / src_jar.name
            shutil.copy2(src_jar, a)
            shutil.copy2(src_jar, b)

            r1, m1 = _dispatch_apply(a, asm)
            h1 = sha256_file(a)
            r1_idem, _ = _dispatch_apply(a, asm)
            h1_idem = sha256_file(a)
            idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)

            _dispatch_apply(b, asm)
            h2 = sha256_file(b)
            det = h1 == h2

            chk_ok, chk_msg = _dispatch_check(a, asm)
            verify_zip_integrity(a)
            with zipfile.ZipFile(a, "r") as zf:
                dups = len(zf.namelist()) - len(set(zf.namelist()))
                sigs = [n for n in zf.namelist() if is_signature_entry(n)]
                bad_jij = [
                    i.filename
                    for i in zf.infolist()
                    if i.filename.lower().startswith("meta-inf/jarjar/")
                    and i.filename.lower().endswith(".jar")
                    and i.compress_type != zipfile.ZIP_STORED
                ]
            if src_jar.name == JAR_PAPI:
                _run_jvm_verify_probe(a, "papi", asm_dir)
            elif src_jar.name == JAR_KRENO:
                _run_jvm_verify_probe(a, "kreno", asm_dir)

            ok = idem and det and chk_ok and dups == 0 and not sigs and not bad_jij
            print(
                f"SELF_TEST {src_jar.name}: r1={r1} ({m1}) check={chk_ok} ({chk_msg}) "
                f"IDEM={idem} DET={det} dups={dups} sigs={len(sigs)} bad_jij={bad_jij} sha256={h1[:12]}"
            )
            if not ok:
                all_ok = False
    if not all_ok:
        sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all present targets are patched")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Verify apply/idempotency/determinism/JVM-verify on copies")
    ap.add_argument("--mods", type=Path, default=None, help="Directory containing target mod JARs")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Optional positional mods dir or single JAR path")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    ap.add_argument("--require-all", action="store_true", help="Fail if any of the 4 target JARs is missing")
    args = ap.parse_args()

    target = args.mods if args.mods is not None else args.target
    if target is None:
        ap.error("Provide --mods <dir> or positional <mods_dir_or_jar>")

    try:
        targets = _resolve_targets(target, require_all=args.require_all)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    asm = AsmRunner(args.asm_dir)
    try:
        if args.self_test:
            self_test(targets, asm, args.asm_dir)
            return 0
        if args.check:
            all_ok = True
            for jar_path in targets:
                ok, msg = _dispatch_check(jar_path, asm)
                print(f"CHECK {jar_path.name}: {'OK' if ok else 'PENDING'} ({msg})")
                if not ok:
                    all_ok = False
            return 0 if all_ok else 1
        for jar_path in targets:
            status, msg = _dispatch_apply(jar_path, asm)
            print(f"APPLY {jar_path.name}: {status} ({msg}) sha256={sha256_file(jar_path)[:12]}")
        return 0
    finally:
        asm.close()


if __name__ == "__main__":
    raise SystemExit(main())
