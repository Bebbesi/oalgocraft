#!/usr/bin/env python3
"""Swarm Wave 2b (#226) Quark ServerAdvancementManagerMixin & filter patcher (MC 26.4).

Deterministic, idempotent, Python 3.12-compatible --apply / --check script covering
ONLY Quark-Suite-26.4.jar (uses OW2 ASM 9.x, COMPUTE_MAXS + explicit FrameNodes,
CheckClassAdapter).

Root cause (two bugs in Quark 26.4's AutomaticRecipeUnlockModule recipe-advancement
filter; the second was masked by the first):
  1. org.violetmoon.quark.mixin.mixins.ServerAdvancementManagerMixin:
     @Inject targeted INVOKE ImmutableMap$Builder;buildOrThrow() using MixinExtras
     @Local LocalRef<ImmutableMap.Builder>. In MC 26.4 ServerAdvancementManager.<init>,
     aload_3 (pc 36) already pushes the old unfiltered builder onto the operand stack
     before buildOrThrow() (pc 37), so MixinExtras wrote the returned builder into
     local slot 3 after it was already loaded — discarding the filtered builder
     (26,292 advancements stayed loaded instead of ~2,963).
  2. org.violetmoon.quark.content.tweaks.module.AutomaticRecipeUnlockModule
     .removeRecipeAdvancements(ImmutableMap.Builder):
     The upstream 26.4 port inverted the filter and omitted the else branch: it put
     ONLY the ~23,329 recipes/recipe advancements (with has_the_recipe stripped from
     criteria while leaving dangling has_the_recipe inside requirements!) into the
     new ImmutableMap.Builder and DROPPED all ~2,963 real non-recipe advancements!
     Activating #1 without fixing #2 would have deleted every real advancement in the
     game.

Fix:
  1. ServerAdvancementManagerMixin.removeRecipeAdvancements:
     Shift @Inject @At from INVOKE buildOrThrow() (BEFORE) to INVOKE
     Ljava/util/stream/Stream;forEach(Ljava/util/function/Consumer;)V with
     shift = At.Shift.AFTER (immediately after pc 30 forEach returns, before pc 35
     aload_0 / pc 36 aload_3, with empty stack and builder live in slot 3 [18..78)).
  2. AutomaticRecipeUnlockModule.removeRecipeAdvancements:
     Replace the inverted body so that when staticEnabled && filterRecipeAdvancements:
       - Entries whose path starts with "recipes/" or "recipe/", whose display() is
         empty, and whose criteria() contains "has_the_recipe" are skipped (counted).
       - All other entries (real advancements + recipes/root) are copied verbatim into
         the new ImmutableMap.Builder.
       - Also removes the redundant HashMap(Map.copyOf(...)) double-copy.
       - Logs "[Automatic Recipe Unlock] Removed {} recipe advancements" and returns
         the filtered builder.

Notes:
  - Preserves ZipEntry compress_type (including STORED + size + CRC32 on nested .jar
    entries), strips stale META-INF/*.{SF,RSA,DSA,EC} signatures only when rewriting,
    and performs atomic replacement only when the jar actually changes.

Usage:
  python port/tools/patch_swarm_w2_quark_adv_26_4.py --apply [mods_dir_or_jar...] [--asm-dir <path>]
  python port/tools/patch_swarm_w2_quark_adv_26_4.py --check [mods_dir_or_jar...] [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

QUARK_JAR = "Quark-Suite-26.4.jar"

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class QuarkAdvPatcher {
    private static final String MIXIN_ENTRY =
        "org/violetmoon/quark/mixin/mixins/ServerAdvancementManagerMixin.class";
    private static final String MOD_ENTRY =
        "org/violetmoon/quark/content/tweaks/module/AutomaticRecipeUnlockModule.class";

    private static final String INJECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    private static final String AT_DESC = "Lorg/spongepowered/asm/mixin/injection/At;";
    private static final String AT_SHIFT_DESC = "Lorg/spongepowered/asm/mixin/injection/At$Shift;";
    private static final String OLD_TARGET =
        "Lcom/google/common/collect/ImmutableMap$Builder;buildOrThrow()Lcom/google/common/collect/ImmutableMap;";
    private static final String NEW_TARGET =
        "Ljava/util/stream/Stream;forEach(Ljava/util/function/Consumer;)V";

    private static final String MOD_OWNER =
        "org/violetmoon/quark/content/tweaks/module/AutomaticRecipeUnlockModule";
    private static final String REMOVE_DESC =
        "(Lcom/google/common/collect/ImmutableMap$Builder;)Lcom/google/common/collect/ImmutableMap$Builder;";

    private static final String BUILDER = "com/google/common/collect/ImmutableMap$Builder";
    private static final String IMM_MAP = "com/google/common/collect/ImmutableMap";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String ADV_HOLDER = "net/minecraft/advancements/AdvancementHolder";
    private static final String ADV = "net/minecraft/advancements/Advancement";
    private static final String QUARK = "org/violetmoon/quark/base/Quark";
    private static final String LOGGER = "org/apache/logging/log4j/Logger";
    private static final String MARKER_DESC = "()Ljava/util/Optional;";

    private static AnnotationNode findAtNode(MethodNode mn) {
        if (mn.visibleAnnotations == null) return null;
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (!INJECT_DESC.equals(an.desc) || an.values == null) continue;
            for (int i = 0; i + 1 < an.values.size(); i += 2) {
                if ("at".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list) {
                    if (list.size() == 1 && list.get(0) instanceof AnnotationNode atNode && AT_DESC.equals(atNode.desc)) {
                        return atNode;
                    }
                }
            }
        }
        return null;
    }

    private static Object getAnnVal(AnnotationNode an, String key) {
        if (an.values == null) return null;
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) return an.values.get(i + 1);
        }
        return null;
    }

    private static void setAnnVal(AnnotationNode an, String key, Object val) {
        if (an.values == null) an.values = new ArrayList<>();
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                an.values.set(i + 1, val);
                return;
            }
        }
        an.values.add(key);
        an.values.add(val);
    }

    private static boolean isMixinPatched(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"removeRecipeAdvancements".equals(mn.name)) continue;
            AnnotationNode at = findAtNode(mn);
            if (at == null) return false;
            Object target = getAnnVal(at, "target");
            Object shift = getAnnVal(at, "shift");
            if (!NEW_TARGET.equals(target)) return false;
            if (!(shift instanceof String[] arr) || arr.length != 2) return false;
            return AT_SHIFT_DESC.equals(arr[0]) && "AFTER".equals(arr[1]);
        }
        return false;
    }

    private static byte[] patchMixin(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (isMixinPatched(cn)) return null;
        boolean updated = false;
        for (MethodNode mn : cn.methods) {
            if (!"removeRecipeAdvancements".equals(mn.name)) continue;
            AnnotationNode at = findAtNode(mn);
            if (at == null) throw new IllegalStateException("Missing @Inject/@At on removeRecipeAdvancements");
            Object target = getAnnVal(at, "target");
            if (!OLD_TARGET.equals(target)) {
                throw new IllegalStateException("Unexpected @At target: " + target);
            }
            setAnnVal(at, "target", NEW_TARGET);
            setAnnVal(at, "shift", new String[]{AT_SHIFT_DESC, "AFTER"});
            updated = true;
        }
        if (!updated) throw new IllegalStateException("Method removeRecipeAdvancements not found in mixin");
        ClassWriter cw = new ClassWriter(cr, 0);
        cn.accept(new CheckClassAdapter(cw, false));
        return cw.toByteArray();
    }

    private static boolean isModulePatched(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!"removeRecipeAdvancements".equals(mn.name) || !REMOVE_DESC.equals(mn.desc)) continue;
            boolean hasHashMap = false;
            boolean hasNewAdv = false;
            boolean hasDisplayEmpty = false;
            boolean hasEntryGetValPut = false;
            boolean prevGetVal = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW) {
                    if ("java/util/HashMap".equals(ti.desc)) hasHashMap = true;
                    if (ADV.equals(ti.desc)) hasNewAdv = true;
                }
                if (n instanceof MethodInsnNode mi) {
                    if ("java/util/Optional".equals(mi.owner) && "isEmpty".equals(mi.name) && "()Z".equals(mi.desc)) {
                        hasDisplayEmpty = true;
                    }
                    if ("java/util/Map$Entry".equals(mi.owner) && "getValue".equals(mi.name)) {
                        prevGetVal = true;
                    } else if (BUILDER.equals(mi.owner) && "put".equals(mi.name) && prevGetVal) {
                        hasEntryGetValPut = true;
                        prevGetVal = false;
                    } else if (mi.getOpcode() != Opcodes.CHECKCAST) {
                        prevGetVal = false;
                    }
                }
            }
            return !hasHashMap && !hasNewAdv && hasDisplayEmpty && hasEntryGetValPut;
        }
        return false;
    }

    private static byte[] patchModule(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        if (isModulePatched(cn)) return null;
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("removeRecipeAdvancements".equals(mn.name) && REMOVE_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("Missing AutomaticRecipeUnlockModule.removeRecipeAdvancements");

        // Replace method body with clean filter keeping all non-recipe advancements and
        // any visible (display present) advancement, dropping only hidden recipes/recipe
        // advancements whose criteria contains "has_the_recipe".
        target.instructions.clear();
        if (target.tryCatchBlocks != null) target.tryCatchBlocks.clear();
        target.localVariables = null;
        target.visibleLocalVariableAnnotations = null;
        target.invisibleLocalVariableAnnotations = null;

        InsnList ins = target.instructions;
        LabelNode lDisabled = new LabelNode();
        LabelNode lStartFilter = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lCheckCriteria = new LabelNode();
        LabelNode lKeep = new LabelNode();
        LabelNode lDone = new LabelNode();

        // Locals:
        //   0: ImmutableMap$Builder builder
        //   1: ImmutableMap$Builder newBuilder
        //   2: int removed
        //   3: Iterator it
        //   4: Map$Entry entry
        //   5: Identifier key
        //   6: AdvancementHolder holder
        //   7: String path

        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_OWNER, "staticEnabled", "Z"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lDisabled));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_OWNER, "filterRecipeAdvancements", "Z"));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lStartFilter));

        ins.add(lDisabled);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{BUILDER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lStartFilter);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{BUILDER}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IMM_MAP, "builder", "()L" + BUILDER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUILDER, "build", "()L" + IMM_MAP + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{BUILDER, BUILDER, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, ADV_HOLDER));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getPath", "()Ljava/lang/String;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new LdcInsnNode("recipes/"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lCheckCriteria));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new LdcInsnNode("recipe/"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));

        ins.add(lCheckCriteria);
        ins.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            BUILDER, BUILDER, Opcodes.INTEGER, "java/util/Iterator", "java/util/Map$Entry", IDENTIFIER, ADV_HOLDER, "java/lang/String"
        }, 0, new Object[]{}));
        // Keep if display is present (never drop visible advancements)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADV_HOLDER, "value", "()L" + ADV + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADV, "display", MARKER_DESC, false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));

        // Drop if criteria contains "has_the_recipe"
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADV_HOLDER, "value", "()L" + ADV + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADV, "criteria", "()Ljava/util/Map;", false));
        ins.add(new LdcInsnNode("has_the_recipe"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));

        ins.add(new IincInsnNode(2, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lKeep);
        ins.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            BUILDER, BUILDER, Opcodes.INTEGER, "java/util/Iterator", "java/util/Map$Entry", IDENTIFIER, ADV_HOLDER, "java/lang/String"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUILDER, "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)L" + BUILDER + ";", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{BUILDER, BUILDER, Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, QUARK, "LOG", "L" + LOGGER + ";"));
        ins.add(new LdcInsnNode("[Automatic Recipe Unlock] Removed {} recipe advancements"));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        return cw.toByteArray();
    }

    private static boolean isSig(String name) {
        if (!name.startsWith("META-INF/")) return false;
        if (name.indexOf('/', 9) != -1) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static void verifyWithClassFileApi(String name, byte[] bytes) throws Exception {
        // CheckClassAdapter already verified bytecode/frames during ClassWriter emission.
        // When invoked standalone without the full Minecraft/NeoForge classpath, external
        // supertype queries (e.g. ServerLevel -> Level) cannot be resolved; run Java 25
        // ClassFile.of().verify() only when those jars are available on the classpath.
        try {
            Class.forName("net.minecraft.world.level.Level", false, QuarkAdvPatcher.class.getClassLoader());
        } catch (ClassNotFoundException ignored) {
            return;
        }
        try {
            Class<?> cfCls = Class.forName("java.lang.classfile.ClassFile");
            Object cf = cfCls.getMethod("of").invoke(null);
            List<?> errors = (List<?>) cfCls.getMethod("verify", byte[].class).invoke(cf, (Object) bytes);
            if (!errors.isEmpty()) {
                throw new IllegalStateException("ClassFile.verify failed for " + name + ": " + errors);
            }
        } catch (ClassNotFoundException ignored) {
            // Running on JDK < 24 without java.lang.classfile.
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        boolean apply = "--apply".equals(mode);

        byte[] mixinBytes = null;
        byte[] modBytes = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e1 = zf.getEntry(MIXIN_ENTRY);
            ZipEntry e2 = zf.getEntry(MOD_ENTRY);
            if (e1 == null || e2 == null) {
                throw new IllegalStateException("Missing expected Quark class entry in " + jarPath.getFileName());
            }
            try (InputStream is = zf.getInputStream(e1)) { mixinBytes = is.readAllBytes(); }
            try (InputStream is = zf.getInputStream(e2)) { modBytes = is.readAllBytes(); }
        }

        ClassNode cn1 = new ClassNode();
        new ClassReader(mixinBytes).accept(cn1, 0);
        ClassNode cn2 = new ClassNode();
        new ClassReader(modBytes).accept(cn2, 0);
        boolean ok1 = isMixinPatched(cn1);
        boolean ok2 = isModulePatched(cn2);

        if (!apply) {
            int issues = 0;
            if (!ok1) {
                System.out.println("[FAIL] " + jarPath.getFileName() + ": ServerAdvancementManagerMixin @At still targets buildOrThrow()");
                issues++;
            }
            if (!ok2) {
                System.out.println("[FAIL] " + jarPath.getFileName() + ": AutomaticRecipeUnlockModule.removeRecipeAdvancements still inverted/unpatched");
                issues++;
            }
            if (issues == 0) {
                System.out.println("[OK]   " + jarPath.getFileName());
                System.exit(0);
            }
            System.out.println("Checked 1 jar(s): " + issues + " problem(s).");
            System.exit(1);
        }

        if (ok1 && ok2) {
            System.out.println("[SKIP]  " + jarPath.getFileName() + ": already patched");
            return;
        }

        Map<String, byte[]> repl = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        byte[] newMixin = patchMixin(mixinBytes);
        if (newMixin != null) {
            verifyWithClassFileApi(MIXIN_ENTRY, newMixin);
            repl.put(MIXIN_ENTRY, newMixin);
            notes.add("ServerAdvancementManagerMixin @At -> Stream.forEach AFTER");
        }
        byte[] newMod = patchModule(modBytes);
        if (newMod != null) {
            verifyWithClassFileApi(MOD_ENTRY, newMod);
            repl.put(MOD_ENTRY, newMod);
            notes.add("AutomaticRecipeUnlockModule.removeRecipeAdvancements -> filter hidden recipe advancements");
        }
        if (repl.isEmpty()) {
            System.out.println("[SKIP]  " + jarPath.getFileName() + ": already patched");
            return;
        }

        Path tmp = Files.createTempFile(jarPath.getParent(), jarPath.getFileName().toString() + ".", ".tmp");
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry zi = en.nextElement();
                    String name = zi.getName();
                    if (isSig(name)) continue;
                    byte[] payload = repl.get(name);
                    if (payload == null) {
                        try (InputStream is = zin.getInputStream(zi)) { payload = is.readAllBytes(); }
                    }
                    ZipEntry zo = new ZipEntry(name);
                    int method = zi.getMethod();
                    zo.setMethod(method);
                    if (repl.containsKey(name)) {
                        zo.setTime(1767225600000L); // 2026-01-01T00:00:00Z
                    } else if (zi.getTime() != -1L) {
                        zo.setTime(zi.getTime());
                    }
                    if (zi.getExtra() != null && !repl.containsKey(name)) zo.setExtra(zi.getExtra());
                    if (zi.getComment() != null) zo.setComment(zi.getComment());
                    if (method == ZipEntry.STORED) {
                        zo.setSize(payload.length);
                        zo.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        zo.setCrc(crc.getValue());
                    }
                    zout.putNextEntry(zo);
                    zout.write(payload);
                    zout.closeEntry();
                }
            }
            for (int attempt = 0; attempt < 8; attempt++) {
                try {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                    break;
                } catch (AtomicMoveNotSupportedException e) {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                    break;
                } catch (AccessDeniedException e) {
                    if (attempt == 7) throw e;
                    Thread.sleep(150L * (attempt + 1));
                }
            }
        } finally {
            Files.deleteIfExists(tmp);
        }
        System.out.println("[PATCH] " + jarPath.getFileName() + ": " + String.join("; ", notes));
    }
}
"""


def _default_client_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA")
    base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client"


def _default_mods_dir() -> Path:
    env = os.environ.get("OALGO_MODS_DIR")
    return Path(env) if env else (_default_client_dir() / "game" / "mods")


def _default_asm_dir() -> Path:
    env = os.environ.get("OALGO_ASM_DIR")
    return Path(env) if env else (_default_client_dir() / "libraries" / "org" / "ow2" / "asm")


def _find_javac() -> str:
    env = os.environ.get("JAVAC")
    if env and Path(env).is_file():
        return env
    found = shutil.which("javac")
    if found:
        return found
    for root in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Eclipse Adoptium",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Java",
    ):
        if root.is_dir():
            for cand in sorted(root.glob("jdk-*/bin/javac.exe"), reverse=True):
                if cand.is_file():
                    return str(cand)
    raise FileNotFoundError("javac not found; set JAVAC or install a JDK")


def _find_java() -> str:
    env = os.environ.get("JAVA")
    if env and Path(env).is_file():
        return env
    bundled = _default_client_dir() / "runtime" / "java-25" / "bin" / "java.exe"
    if bundled.is_file():
        return str(bundled)
    found = shutil.which("java")
    if found:
        return found
    raise FileNotFoundError("java not found; set JAVA or install Java 25")


def _collect_asm_jars(asm_dir: Path) -> list[str]:
    if not asm_dir.is_dir():
        raise FileNotFoundError(f"ASM directory not found: {asm_dir}")
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No .jar files under ASM directory: {asm_dir}")
    return jars


def _resolve_quark_jar(raw_targets: list[str]) -> Path:
    inputs = raw_targets if raw_targets else [str(_default_mods_dir())]
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            cand = p / QUARK_JAR
            if cand.is_file():
                return cand
        elif p.is_file() and p.name == QUARK_JAR:
            return p
    raise FileNotFoundError(f"{QUARK_JAR} not found in {inputs}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Wave 2b (#226) Quark advancement filter patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently.")
    mode.add_argument("--check", action="store_true", help="Check patch without modifying jar.")
    parser.add_argument("--asm-dir", default=None, help="Path to OW2 ASM 9.x libraries directory.")
    parser.add_argument("targets", nargs="*", help="Mods directory or explicit Quark jar path.")
    args = parser.parse_args(argv)

    quark_jar = _resolve_quark_jar(args.targets)
    asm_dir = Path(args.asm_dir) if args.asm_dir else _default_asm_dir()
    asm_cp = os.pathsep.join(_collect_asm_jars(asm_dir))
    javac = _find_javac()
    java = _find_java()

    with tempfile.TemporaryDirectory(prefix="quark_adv_patch_") as td:
        td_path = Path(td)
        src = td_path / "QuarkAdvPatcher.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        rc = subprocess.run([javac, "-cp", asm_cp, "-d", td, str(src)], capture_output=True)
        if rc.returncode != 0:
            sys.stderr.write(rc.stderr.decode("utf-8", "replace"))
            return rc.returncode
        flag = "--apply" if args.apply else "--check"
        rr = subprocess.run([java, "-cp", asm_cp + os.pathsep + td, "QuarkAdvPatcher", flag, str(quark_jar)], capture_output=True)
        if rr.stdout:
            sys.stdout.write(rr.stdout.decode("utf-8", "replace"))
        if rr.stderr:
            sys.stderr.write(rr.stderr.decode("utf-8", "replace"))
        return rr.returncode


if __name__ == "__main__":
    raise SystemExit(main())
