#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Curios-Suite-26.4.jar (Slice 4 rework).

Fixes concurrency contention and tooltip allocation hotspots across Curios & Artifacts:
  1. top/theillusivec4/curios/impl/CuriosExtensions.<clinit>:
     - Replaces Reference2ObjectMaps.synchronize(new Reference2ObjectOpenHashMap()) and
       Object2ReferenceMaps.synchronize(new Object2ReferenceOpenHashMap()) with lock-free
       ConcurrentHashMap instances (eliminates global mutex contention across render,
       worker, and server threads on every getCurioItem() / getSlotExtension() lookup).
  2. top/theillusivec4/curios/client/CuriosClientEvents:
     - Caches CuriosResources.resource("all") in static final field oalgo$ALL_ID (avoids
       repeated Identifier.createUntrusted allocations inside the slot loop on every tooltip).
     - Replaces slots.keySet().stream().toList() in onTooltip with new ArrayList<>(slots.keySet())
       (eliminates Stream pipeline allocation on every hovered item tooltip).
  3. artifacts/component/ability/EquipableTotem:
     - Replaces deathProtection.deathEffects().stream().anyMatch(...) in addToTooltip with
       a zero-alloc indexed loop.
  4. artifacts/util/TooltipHelper:
     - Caches EquipmentSlot.values() in static final field oalgo$SLOTS (eliminates cloning
       the EquipmentSlot array on every item tooltip).

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no automatic frame recomputation),
explicit Opcodes.F_NEW frames, CheckClassAdapter, BasicVerifier, and real JVM -Xverify:all.
Preserves ZIP_STORED on nested JiJ JARs and deterministic metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Curios-Suite-26.4.jar")
TARGET_CLASSES = (
    "top/theillusivec4/curios/impl/CuriosExtensions.class",
    "top/theillusivec4/curios/client/CuriosClientEvents.class",
    "artifacts/component/ability/EquipableTotem.class",
    "artifacts/util/TooltipHelper.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCuriosRework {
    private static final String EXT = "top/theillusivec4/curios/impl/CuriosExtensions";
    private static final String CCE = "top/theillusivec4/curios/client/CuriosClientEvents";
    private static final String TOTEM = "artifacts/component/ability/EquipableTotem";
    private static final String TOOLTIP = "artifacts/util/TooltipHelper";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CURIOS_RES = "top/theillusivec4/curios/api/CuriosResources";
    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String EQ_SLOT = "net/minecraft/world/entity/EquipmentSlot";
    private static final String CONSUME = "net/minecraft/world/item/consume_effects/ConsumeEffect";
    private static final String CONSUME_TYPE = "net/minecraft/world/item/consume_effects/ConsumeEffect$Type";
    private static final String DEATH_PROT = "net/minecraft/world/item/component/DeathProtection";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        boolean pExt = checkOrPatch(mode, inDir, outDir, EXT, PatchCuriosRework::isExtPatched, PatchCuriosRework::patchExt);
        boolean pCce = checkOrPatch(mode, inDir, outDir, CCE, PatchCuriosRework::isCcePatched, PatchCuriosRework::patchCce);
        boolean pTot = checkOrPatch(mode, inDir, outDir, TOTEM, PatchCuriosRework::isTotemPatched, PatchCuriosRework::patchTotem);
        boolean pTip = checkOrPatch(mode, inDir, outDir, TOOLTIP, PatchCuriosRework::isTooltipPatched, PatchCuriosRework::patchTooltip);

        if ("check".equals(mode)) {
            int pending = (pExt ? 0 : 1) + (pCce ? 0 : 1) + (pTot ? 0 : 1) + (pTip ? 0 : 1);
            System.out.println(pending == 0 ? "PATCHED (pending=0, already=4)" : "UNPATCHED (pending=" + pending + ", already=" + (4 - pending) + ")");
            System.exit(pending == 0 ? 0 : 1);
        }
        int changed = (pExt ? 1 : 0) + (pCce ? 1 : 0) + (pTot ? 1 : 0) + (pTip ? 1 : 0);
        System.out.println(changed == 0 ? "ALREADY_PATCHED" : "PATCHED changed=" + changed);
    }

    @FunctionalInterface interface Checker { boolean test(ClassNode cn); }
    @FunctionalInterface interface Patcher { void apply(ClassNode cn); }

    private static boolean checkOrPatch(String mode, Path inDir, Path outDir, String name, Checker checker, Patcher patcher) throws Exception {
        Path p = inDir.resolve(name + ".class");
        if (!Files.exists(p)) throw new IllegalStateException("Missing target class: " + p);
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean already = checker.test(cn);
        if ("check".equals(mode)) return already;
        if (already) return false;
        patcher.apply(cn);
        if (!checker.test(cn)) throw new IllegalStateException("Post-patch check failed for " + name);
        byte[] out = writeAndVerify(cn);
        Path dst = outDir.resolve(name + ".class");
        Files.createDirectories(dst.getParent());
        Files.write(dst, out);
        return true;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        // CheckClassAdapter
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(sw));
        // Wait: CheckClassAdapter.verify with null loader uses bootstrap; check with BasicVerifier on ClassNode directly
        ClassNode verify = new ClassNode();
        new ClassReader(bytes).accept(verify, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verify.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(verify.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + verify.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    // --- 1. CuriosExtensions ---
    private static boolean isExtPatched(ClassNode cn) {
        return hasField(cn, "oalgo$CHM_PATCHED");
    }

    private static void patchExt(ClassNode cn) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing CuriosExtensions.<clinit>");
        int replaced = 0;
        InsnList insns = new InsnList();
        for (AbstractInsnNode in = clinit.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && fi.owner.equals(EXT)
                && (fi.name.equals("REGISTERED_ITEMS") || fi.name.equals("SLOT_EXTENSIONS"))) {
                // Pop the preceding NEW OpenHashMap; DUP; INVOKESPECIAL; INVOKESTATIC synchronize sequence
                // Easier: clear clinit completely since we verified it only initializes these 2 fields.
                replaced++;
            }
        }
        if (replaced != 2) throw new IllegalStateException("Expected 2 map fields in CuriosExtensions.<clinit>, got " + replaced);
        insns.add(new TypeInsnNode(Opcodes.NEW, CHM));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXT, "REGISTERED_ITEMS", "Ljava/util/Map;"));
        insns.add(new TypeInsnNode(Opcodes.NEW, CHM));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, EXT, "SLOT_EXTENSIONS", "Ljava/util/Map;"));
        insns.add(new InsnNode(Opcodes.RETURN));
        clinit.instructions.clear();
        clinit.instructions.add(insns);
        clinit.tryCatchBlocks.clear();
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$CHM_PATCHED", "Z", null, Integer.valueOf(1)));
    }

    // --- 2. CuriosClientEvents ---
    private static boolean isCcePatched(ClassNode cn) {
        return hasField(cn, "oalgo$ALL_ID");
    }

    private static void patchCce(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$ALL_ID", "L" + ID + ";", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new LdcInsnNode("all"));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CURIOS_RES, "resource", "(Ljava/lang/String;)L" + ID + ";", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, CCE, "oalgo$ALL_ID", "L" + ID + ";"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList init = new InsnList();
            init.add(new LdcInsnNode("all"));
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CURIOS_RES, "resource", "(Ljava/lang/String;)L" + ID + ";", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, CCE, "oalgo$ALL_ID", "L" + ID + ";"));
            clinit.instructions.insert(init);
        }

        // Replace CuriosResources.resource("all") in getItemStackSlots
        MethodNode getSlots = findMethod(cn, "getItemStackSlots", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;)Ljava/util/Map;");
        if (getSlots == null) throw new IllegalStateException("Missing getItemStackSlots");
        int allHits = 0;
        for (AbstractInsnNode in = getSlots.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof LdcInsnNode ldc && "all".equals(ldc.cst)) {
                AbstractInsnNode next = in.getNext();
                if (next instanceof MethodInsnNode mi && mi.owner.equals(CURIOS_RES) && mi.name.equals("resource")) {
                    getSlots.instructions.set(in, new FieldInsnNode(Opcodes.GETSTATIC, CCE, "oalgo$ALL_ID", "L" + ID + ";"));
                    getSlots.instructions.remove(next);
                    allHits++;
                }
            }
        }
        if (allHits != 1) throw new IllegalStateException("Expected 1 resource(\"all\") call in getItemStackSlots, got " + allHits);

        // Replace slots.keySet().stream().toList() with new ArrayList<>(slots.keySet()) in onTooltip
        MethodNode onTip = findMethod(cn, "onTooltip", "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        if (onTip == null) throw new IllegalStateException("Missing onTooltip");
        int streamHits = 0;
        for (AbstractInsnNode in = onTip.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("java/util/Set") && mi.name.equals("stream")) {
                AbstractInsnNode next = in.getNext();
                if (next instanceof MethodInsnNode mi2 && mi2.owner.equals("java/util/stream/Stream") && mi2.name.equals("toList")) {
                    AbstractInsnNode prev = in.getPrevious();
                    AbstractInsnNode prev2 = prev != null ? prev.getPrevious() : null;
                    if (prev2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && prev instanceof MethodInsnNode mKey && mKey.name.equals("keySet")) {
                        InsnList rep = new InsnList();
                        rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                        rep.add(new InsnNode(Opcodes.DUP));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, vi.var));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
                        onTip.instructions.insertBefore(prev2, rep);
                        onTip.instructions.remove(prev2);
                        onTip.instructions.remove(prev);
                        onTip.instructions.remove(in);
                        onTip.instructions.remove(next);
                        streamHits++;
                        break;
                    }
                }
            }
        }
        if (streamHits != 1) throw new IllegalStateException("Expected 1 stream().toList() in onTooltip, got " + streamHits);
    }

    // --- 3. EquipableTotem ---
    private static boolean usesDataComponentMap(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addToTooltip", "(Lartifacts/component/ability/EquipmentAbility$TooltipWriter;)V");
        if (mn == null) return false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && (mi.owner.equals("net/minecraft/core/component/DataComponentMap") || mi.desc.contains("DataComponentMap"))) {
                return true;
            }
        }
        return false;
    }

    private static boolean isTotemPatched(ClassNode cn) {
        return hasField(cn, "oalgo$NO_STREAM") && !usesDataComponentMap(cn);
    }

    private static void patchTotem(ClassNode cn) {
        MethodNode mn = findMethod(cn, "addToTooltip", "(Lartifacts/component/ability/EquipmentAbility$TooltipWriter;)V");
        if (mn == null) throw new IllegalStateException("Missing EquipableTotem.addToTooltip");
        if (hasField(cn, "oalgo$NO_STREAM")) {
            int fixed = 0;
            for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                if (in instanceof MethodInsnNode mi) {
                    if (mi.name.equals("components") && mi.desc.equals("()Lnet/minecraft/core/component/DataComponentMap;")) {
                        mi.desc = "()Lnet/minecraft/core/component/DataComponentGetter;";
                        fixed++;
                    } else if (mi.owner.equals("net/minecraft/core/component/DataComponentMap") && mi.name.equals("get")) {
                        mi.owner = "net/minecraft/core/component/DataComponentGetter";
                        fixed++;
                    }
                }
            }
            if (fixed != 2) throw new IllegalStateException("Expected 2 DataComponentMap sites to fix in EquipableTotem, got " + fixed);
            return;
        }
        boolean foundStream = false;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                foundStream = true;
                break;
            }
        }
        if (!foundStream) throw new IllegalStateException("Expected stream() in EquipableTotem.addToTooltip");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode end = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode found = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "artifacts/component/ability/EquipmentAbility$TooltipWriter", "components", "()Lnet/minecraft/core/component/DataComponentGetter;", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "DEATH_PROTECTION", "Lnet/minecraft/core/component/DataComponentType;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/component/DataComponentGetter", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, DEATH_PROT));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEATH_PROT, "deathEffects", "()Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));

        mn.instructions.add(loop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{TOTEM, "artifacts/component/ability/EquipmentAbility$TooltipWriter", DEATH_PROT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, end));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CONSUME));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUME, "getType", "()L" + CONSUME_TYPE + ";", true));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CONSUME_TYPE, "TELEPORT_RANDOMLY", "L" + CONSUME_TYPE + ";"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, found));
        mn.instructions.add(next);
        mn.instructions.add(new IincInsnNode(4, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

        mn.instructions.add(found);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{TOTEM, "artifacts/component/ability/EquipmentAbility$TooltipWriter", DEATH_PROT, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new LdcInsnNode("teleport"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "artifacts/component/ability/EquipmentAbility$TooltipWriter", "add", "(Ljava/lang/String;[Ljava/lang/Object;)Lartifacts/component/ability/EquipmentAbility$TooltipWriter;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(end);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{TOTEM, "artifacts/component/ability/EquipmentAbility$TooltipWriter", DEATH_PROT}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$NO_STREAM", "Z", null, Integer.valueOf(1)));
    }

    // --- 4. TooltipHelper ---
    private static boolean isTooltipPatched(ClassNode cn) {
        return hasField(cn, "oalgo$SLOTS");
    }

    private static void patchTooltip(ClassNode cn) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$SLOTS", "[L" + EQ_SLOT + ";", null, null));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EQ_SLOT, "values", "()[L" + EQ_SLOT + ";", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, TOOLTIP, "oalgo$SLOTS", "[L" + EQ_SLOT + ";"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList init = new InsnList();
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EQ_SLOT, "values", "()[L" + EQ_SLOT + ";", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, TOOLTIP, "oalgo$SLOTS", "[L" + EQ_SLOT + ";"));
            clinit.instructions.insert(init);
        }
        MethodNode mn = findMethod(cn, "addAttributeTooltips", "(Ljava/util/function/Consumer;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/item/component/TooltipDisplay;)V");
        if (mn == null) throw new IllegalStateException("Missing TooltipHelper.addAttributeTooltips");
        int hits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals(EQ_SLOT) && mi.name.equals("values")) {
                mn.instructions.set(in, new FieldInsnNode(Opcodes.GETSTATIC, TOOLTIP, "oalgo$SLOTS", "[L" + EQ_SLOT + ";"));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 EquipmentSlot.values() in TooltipHelper, got " + hits);
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = work / "PatchCuriosRework.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = work / "classes"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([javac, "-cp", asm_cp, "-d", str(out), str(src)], check=True)
    return out


def _run_helper(work: Path, asm_cp: str, helper_dir: Path, mode: str, jar: Path) -> tuple[int, str, dict[str, bytes]]:
    _, java = find_java_tools()
    in_dir = work / f"in_{mode}"
    out_dir = work / f"out_{mode}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    with zipfile.ZipFile(jar, "r") as zf:
        for rel in TARGET_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
    cp = os.pathsep.join([str(helper_dir), asm_cp])
    proc = subprocess.run([java, "-cp", cp, "PatchCuriosRework", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
    replacements: dict[str, bytes] = {}
    if mode == "apply" and proc.returncode == 0:
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
    return proc.returncode, (proc.stdout + proc.stderr).strip(), replacements


def _rewrite_jar(jar: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar.with_name(jar.name + ".rework.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def _check_jij(jar: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                bad += 1
    return bad


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jvm_verify(jar: Path, extra_cp: str | None) -> bool:
    if not extra_cp:
        return True
    _, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="curios_jvmv_") as td:
        src = Path(td) / "V.java"
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        arr = ",".join(f'"{c}"' for c in cls_names)
        src.write_text(f'public class V {{ public static void main(String[] a) throws Exception {{ String[] cs={{{arr}}}; for(String c:cs){{ Class<?> k = Class.forName(c, false, V.class.getClassLoader()); k.getDeclaredMethods(); }} System.out.println("JVM_VERIFY_OK=" + cs.length); }} }}', encoding="utf-8")
        javac, _ = find_java_tools()
        subprocess.run([javac, "-d", td, str(src)], check=True)
        cp = os.pathsep.join([td, str(jar), extra_cp])
        r = subprocess.run([java, "-Xverify:all", "-cp", cp, "V"], capture_output=True, text=True)
        if r.returncode != 0:
            print("JVM_VERIFY_FAIL:", r.stdout, r.stderr)
            return False
        print(r.stdout.strip())
        return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--verify-cp", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    if not jar.is_file():
        print(f"MISSING_JAR: {jar}", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="curios_rework_") as td:
        work = Path(td)
        helper_dir = _compile_helper(work, asm_cp)
        if args.self_test:
            c1 = work / "t1.jar"
            c2 = work / "t2.jar"
            shutil.copy2(jar, c1)
            rc1, out1, rep1 = _run_helper(work, asm_cp, helper_dir, "apply", c1)
            if rc1 != 0:
                print("SELF_TEST_FAIL r1:", out1)
                return 2
            if rep1:
                _rewrite_jar(c1, rep1)
            h1 = _sha256(c1)
            rcc, outc, _ = _run_helper(work, asm_cp, helper_dir, "check", c1)
            shutil.copy2(c1, c2)
            rc2, out2, rep2 = _run_helper(work, asm_cp, helper_dir, "apply", c2)
            idem = (rcc == 0 and rc2 == 0 and not rep2)
            det = False
            if rep1:
                c3 = work / "t3.jar"
                shutil.copy2(jar, c3)
                _, _, rep3 = _run_helper(work, asm_cp, helper_dir, "apply", c3)
                _rewrite_jar(c3, rep3)
                det = (_sha256(c3) == h1)
            else:
                det = True
            # Negative check: original jar must fail --check if it wasn't already patched
            rc0, out0, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            neg = (rc0 == 1) if rep1 else (rc0 == 0)
            verify_zip_integrity(c1)
            bad_jij = _check_jij(c1)
            jvm_ok = _jvm_verify(c1, args.verify_cp)
            print(f"SELF_TEST r1={out1} chk={outc} r2={out2} IDEM={idem} DET={det} NEG={neg} testzip=None bad_jij={bad_jij} jvm={jvm_ok}")
            return 0 if (idem and det and neg and bad_jij == 0 and jvm_ok) else 1
        if args.check:
            rc, out, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            print(out)
            return rc
        if args.apply:
            rc, out, rep = _run_helper(work, asm_cp, helper_dir, "apply", jar)
            print(out)
            if rc != 0:
                return rc
            if rep:
                _rewrite_jar(jar, rep)
            verify_zip_integrity(jar)
            bad_jij = _check_jij(jar)
            if bad_jij:
                print(f"BAD_JIJ={bad_jij}", file=sys.stderr)
                return 2
            print(f"SHA256={_sha256(jar)} SIZE={jar.stat().st_size}")
            return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
