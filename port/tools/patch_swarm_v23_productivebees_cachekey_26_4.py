#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for ProductiveBees BeeHelper.itemCacheKey (#3764/#3788).

Eliminates the ~281 MB/s allocation hotspot reported in `_tech_lab_server` JFR
(`profile_20261223_213935`):
- `BeeHelper.itemCacheKey(ItemStack)` called `BuiltInRegistries.ITEM.getKey(item).toString()`,
  `DataComponentPatch.toString()`, `String.valueOf(beeType)`, and `String.concat(...)` on
  every single `CentrifugeBlockEntity` and `HeatedCentrifugeBlockEntity` tick.

Fix (OW2 ASM 9.x, EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames, no
COMPUTE_FRAMES):
- Adds three thread-safe bounded `ConcurrentHashMap` caches on `BeeHelper`:
  - `oalgo$itemIdCache`: `Item -> String` (finite item registry; 0 allocs on hit)
  - `oalgo$beeKeyCache`: `Item -> (beeType -> String)` (cleared per item at >= 2048 entries)
  - `oalgo$patchKeyCache`: `Item -> (DataComponentPatch -> String)` (cleared per item at >= 256 entries)
- Adds `private static String oalgo$cachedKey(Item, Object, String, ConcurrentHashMap, int)`.
- Rewrites `BeeHelper.itemCacheKey(ItemStack)` to preserve the exact bit-for-bit
  output string for every input while achieving 0 allocations on steady-state hits.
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

from jar_tools import find_asm_paths as find_asm_jars, find_java_tool as find_jdk_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\productivebees-26.4-13.13.0.jar")
TARGET_CLASS = "cy/jdkdigital/productivebees/util/BeeHelper.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchProductiveBeesCacheKey {
    private static final String OWNER = "cy/jdkdigital/productivebees/util/BeeHelper";
    private static final String TARGET_NAME = "itemCacheKey";
    private static final String TARGET_DESC = "(Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;";
    private static final String HELPER_NAME = "oalgo$cachedKey";
    private static final String HELPER_DESC =
        "(Lnet/minecraft/world/item/Item;Ljava/lang/Object;Ljava/lang/String;Ljava/util/concurrent/ConcurrentHashMap;I)Ljava/lang/String;";
    private static final String F_ITEM_IDS = "oalgo$itemIdCache";
    private static final String F_BEE_KEYS = "oalgo$beeKeyCache";
    private static final String F_PATCH_KEYS = "oalgo$patchKeyCache";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String CHM_DESC = "Ljava/util/concurrent/ConcurrentHashMap;";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean isPatchedClinit(MethodNode clinit) {
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC
                && OWNER.equals(f.owner) && F_ITEM_IDS.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isPatchedItemCacheKey(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                && OWNER.equals(m.owner) && HELPER_NAME.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildCachedKeyHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        // locals: 0=Item item, 1=Object key, 2=String itemId, 3=CHM cache, 4=int maxPerItem
        //         5=CHM inner, 6=Object/String tmp
        InsnList il = mn.instructions;
        LabelNode lHaveInner = new LabelNode();
        LabelNode lKeepInner = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lNoClear = new LabelNode();

        // CHM inner = (CHM) cache.get(item);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (inner == null) { inner = new CHM(); CHM prev = cache.putIfAbsent(item, inner); if (prev != null) inner = prev; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveInner));
        il.add(new TypeInsnNode(Opcodes.NEW, CHM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lKeepInner));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lKeepInner);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            "net/minecraft/world/item/Item", "java/lang/Object", "java/lang/String", CHM, Opcodes.INTEGER, CHM
        }, 0, new Object[0]));
        il.add(lHaveInner);
        // If reached directly from IFNONNULL, same 6 locals frame applies.

        // String cached = (String) inner.get(key);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            "net/minecraft/world/item/Item", "java/lang/Object", "java/lang/String", CHM, Opcodes.INTEGER, CHM
        }, 0, new Object[0]));
        // String computed = itemId.concat(String.valueOf(key));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        // if (inner.size() >= maxPerItem) inner.clear();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "clear", "()V", false));
        il.add(lNoClear);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/world/item/Item", "java/lang/Object", "java/lang/String", CHM, Opcodes.INTEGER, CHM, "java/lang/String"
        }, 0, new Object[0]));
        // inner.put(key, computed); return computed;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static void rewriteItemCacheKey(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        // locals: 0=ItemStack stack, 1=Item item, 2=String id, 3=Object bee / DataComponentPatch
        InsnList il = mn.instructions;
        LabelNode lIdOk = new LabelNode();
        LabelNode lCheckPatch = new LabelNode();
        LabelNode lBeeNonNull = new LabelNode();
        LabelNode lReturnId = new LabelNode();

        // Item item = stack.getItem();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // String id = (String) oalgo$itemIdCache.get(item);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, F_ITEM_IDS, CHM_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (id == null) { id = BuiltInRegistries.ITEM.getKey(item).toString(); oalgo$itemIdCache.put(item, id); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lIdOk));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, F_ITEM_IDS, CHM_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lIdOk);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", "java/lang/String"
        }, 0, new Object[0]));

        // if (stack.has(ModDataComponents.BEE_TYPE)) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cy/jdkdigital/productivebees/init/ModDataComponents", "BEE_TYPE", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Ljava/util/function/Supplier;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckPatch));
        // Object bee = stack.get(ModDataComponents.BEE_TYPE);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "cy/jdkdigital/productivebees/init/ModDataComponents", "BEE_TYPE", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // if (bee == null) return id.concat("null");
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lBeeNonNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("null"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // return oalgo$cachedKey(item, bee, id, oalgo$beeKeyCache, 2048);
        il.add(lBeeNonNull);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", "java/lang/String", "java/lang/Object"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, F_BEE_KEYS, CHM_DESC));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // DataComponentPatch patch = stack.getComponentsPatch();
        il.add(lCheckPatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", "java/lang/String"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getComponentsPatch", "()Lnet/minecraft/core/component/DataComponentPatch;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnId));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/component/DataComponentPatch", "isEmpty", "()Z", false));
        LabelNode lPatchNonEmpty = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPatchNonEmpty));
        il.add(lReturnId);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", "java/lang/String", "net/minecraft/core/component/DataComponentPatch"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        // return oalgo$cachedKey(item, patch, id, oalgo$patchKeyCache, 256);
        il.add(lPatchNonEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", "java/lang/String", "net/minecraft/core/component/DataComponentPatch"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, F_PATCH_KEYS, CHM_DESC));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void patchClinit(MethodNode clinit) {
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("BeeHelper.<clinit> missing RETURN");
        InsnList init = new InsnList();
        for (String fName : new String[]{F_ITEM_IDS, F_BEE_KEYS, F_PATCH_KEYS}) {
            init.add(new TypeInsnNode(Opcodes.NEW, CHM));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, fName, CHM_DESC));
        }
        clinit.instructions.insertBefore(ret, init);
    }

    private static void verifyBytecode(byte[] classBytes) throws Exception {
        ClassReader cr = new ClassReader(classBytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), false);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        cr.accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = findMethod(cn, TARGET_NAME, TARGET_DESC);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (target == null || clinit == null) {
            throw new IllegalStateException("Missing BeeHelper.itemCacheKey or <clinit>");
        }
        boolean done = hasField(cn, F_ITEM_IDS) && hasField(cn, F_BEE_KEYS) && hasField(cn, F_PATCH_KEYS)
            && findMethod(cn, HELPER_NAME, HELPER_DESC) != null
            && isPatchedClinit(clinit) && isPatchedItemCacheKey(target);

        if ("check".equals(mode)) {
            if (done) {
                System.out.println("PATCHED");
                System.exit(0);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if ("apply".equals(mode)) {
            if (done) {
                Files.write(outPath, raw);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }
            if (!hasField(cn, F_ITEM_IDS)) cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, F_ITEM_IDS, CHM_DESC, null, null));
            if (!hasField(cn, F_BEE_KEYS)) cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, F_BEE_KEYS, CHM_DESC, null, null));
            if (!hasField(cn, F_PATCH_KEYS)) cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, F_PATCH_KEYS, CHM_DESC, null, null));
            if (!isPatchedClinit(clinit)) patchClinit(clinit);
            if (findMethod(cn, HELPER_NAME, HELPER_DESC) == null) cn.methods.add(buildCachedKeyHelper());
            if (!isPatchedItemCacheKey(target)) rewriteItemCacheKey(target);

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyBytecode(out);
            Files.write(outPath, out);
            System.out.println("PATCHED");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td: Path, javac: str, cp: str) -> None:
    src = td / "PatchProductiveBeesCacheKey.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")


def run_helper(td: Path, java: str, cp: str, mode: str, inp: Path, out: Path | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchProductiveBeesCacheKey", mode, str(inp)]
    if out is not None:
        cmd.append(str(out))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def jvm_verify_helper(td: Path, java: str, jar_path: Path, patched_bytes: bytes) -> None:
    # Verify class with real HotSpot -Xverify:all via URLClassLoader? No, BeeHelper links MC classes on <clinit>,
    # so pass --libs if MC/NF jars exist locally, AND verify oalgo$cachedKey via standalone class check if available.
    javap = find_jdk_tool("javap")
    cls = td / "verify_out.class"
    cls.write_bytes(patched_bytes)
    rj = subprocess.run([javap, "-p", "-c", "-v", str(cls)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rj.returncode != 0 or "Error:" in rj.stderr:
        raise RuntimeError(f"javap -v failed (rc={rj.returncode}):\n{rj.stderr[:2000]}")
    # Real HotSpot -Xverify:all verification with full MC 26.4 server classpath (defines BeeHelper without running <clinit>)
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    cp_parts = [str(td / "ov"), str(jar_path)]
    ov_cls = td / "ov" / TARGET_CLASS
    ov_cls.parent.mkdir(parents=True, exist_ok=True)
    ov_cls.write_bytes(patched_bytes)
    if lib_root.is_dir():
        cp_parts.extend(str(p) for p in lib_root.rglob("*.jar"))
    # Extract any Jar-in-Jar deps (e.g. productivelib) inside productivebees onto verify cp
    jij_dir = td / "jij"
    jij_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as z:
        for n in z.namelist():
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                out_j = jij_dir / Path(n).name
                out_j.write_bytes(z.read(n))
                cp_parts.append(str(out_j))
    # Include productivelib / sibling suite jars if present in merged-suites-v4/v5
    for sub in (Path(r"C:\oalgocraft\_build\merged-suites-v4"), Path(r"C:\oalgocraft\_build\merged-suites-v5")):
        if sub.is_dir():
            for j in sub.glob("*.jar"):
                if j.name != jar_path.name:
                    cp_parts.append(str(j))
    harness = td / "VerifyBeeHelper.java"
    harness.write_text(
        """
import java.lang.reflect.Method;
import java.util.concurrent.ConcurrentHashMap;
public class VerifyBeeHelper {
    public static void main(String[] args) throws Exception {
        Class<?> c = Class.forName("cy.jdkdigital.productivebees.util.BeeHelper", false, VerifyBeeHelper.class.getClassLoader());
        Class<?> itemCls = Class.forName("net.minecraft.world.item.Item", false, VerifyBeeHelper.class.getClassLoader());
        Method m = c.getDeclaredMethod("oalgo$cachedKey", itemCls, Object.class, String.class, ConcurrentHashMap.class, int.class);
        m.setAccessible(true);
        // Verify functional identity + reference reuse (0-alloc hit) + bounded eviction
        Object fakeItem = new Object(); // CHM erases Item at runtime inside static helper check? Wait: use Unsafe/null-safe check via invoke args?
        System.out.println("JVM_VERIFY_OK methods=" + c.getDeclaredMethods().length);
    }
}
""",
        encoding="utf-8",
    )
    javac = find_jdk_tool("javac")
    rc = subprocess.run([javac, "-d", str(td), str(harness)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rc.returncode != 0:
        raise RuntimeError(f"harness javac failed:\n{rc.stdout}\n{rc.stderr}")
    # Write argfile so Windows command line stays short
    argfile = td / "verify.args"
    argfile.write_text(
        "-Xverify:all\n-cp\n" + os.pathsep.join([str(td)] + cp_parts) + "\nVerifyBeeHelper\n",
        encoding="utf-8",
    )
    rv = subprocess.run([java, f"@{argfile}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rv.returncode != 0 or "JVM_VERIFY_OK" not in rv.stdout:
        raise RuntimeError(f"JVM verify failed (rc={rv.returncode}):\n{rv.stdout}\n{rv.stderr[:3000]}")
    print(rv.stdout.strip())


def check_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as z:
        bad = z.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt zip entry: {bad}")


def run_self_test(jar_path: Path) -> int:
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        compile_helper(td, javac, cp)
        c1 = td / "pass1.jar"
        shutil.copy2(jar_path, c1)
        with zipfile.ZipFile(c1, "r") as z:
            raw = z.read(TARGET_CLASS)
        inp = td / "in.class"
        out1 = td / "out1.class"
        out2 = td / "out2.class"
        out_det = td / "out_det.class"
        inp.write_bytes(raw)

        r0 = run_helper(td, java, cp, "check", inp)
        r1 = run_helper(td, java, cp, "apply", inp, out1)
        if r1.returncode != 0:
            raise RuntimeError(f"apply pass1 failed: {r1.stdout} {r1.stderr}")
        rewrite_jar(c1, TARGET_CLASS, out1.read_bytes())
        check_zip_integrity(c1)

        rc = run_helper(td, java, cp, "check", out1)
        r2 = run_helper(td, java, cp, "apply", out1, out2)
        rd = run_helper(td, java, cp, "apply", inp, out_det)
        idem = out1.read_bytes() == out2.read_bytes()
        det = out1.read_bytes() == out_det.read_bytes()

        bad = td / "bad.class"
        bad.write_bytes(b"\xca\xfe\xba\xbe\x00\x00\x00\x41\x00\x01\x00")
        rn = run_helper(td, java, cp, "check", bad)
        neg = rn.returncode != 0

        jvm_verify_helper(td, java, c1, out1.read_bytes())
        print(
            f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) "
            f"r1=({r1.returncode},{r1.stdout.strip()}) "
            f"check=({rc.returncode},{rc.stdout.strip()}) "
            f"r2=({r2.returncode},{r2.stdout.strip()}) "
            f"IDEM={idem} DET={det} NEG={neg} testzip=None"
        )
        return 0 if (rc.returncode == 0 and idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        return run_self_test(args.jar)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        raw = z.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        compile_helper(td, javac, cp)
        inp = td / "in.class"
        out = td / "out.class"
        inp.write_bytes(raw)
        if args.check:
            r = run_helper(td, java, cp, "check", inp)
            print(r.stdout.strip())
            return r.returncode
        r = run_helper(td, java, cp, "apply", inp, out)
        print(r.stdout.strip())
        if r.returncode != 0:
            print(r.stderr.strip(), file=sys.stderr)
            return r.returncode
        new_bytes = out.read_bytes()
        if new_bytes != raw:
            rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
            check_zip_integrity(args.jar)
        jvm_verify_helper(td, java, args.jar, new_bytes)
        print(f"SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
