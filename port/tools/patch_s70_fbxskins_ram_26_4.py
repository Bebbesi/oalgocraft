#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x RAM/VRAM leak-cleanup patcher for fbxskins-1.3.0.jar.

Root causes verified via javap on baseline v1.0.72 `fbxskins-1.3.0.jar`:
  1. `ClientSkins.disconnected()` clears `OTHERS`/`BEFORE`/`DOWNLOADS`/`MOTIONS`/
     `MODEL_CACHE`/`LAST_VISIBLE_NANOS`/`REQUESTED`/`FAILED`/`INSTANCES`, but leaks:
       - `RETIRED` (`List<RetiredSkin>`): retired GPU `SkinInstance`s stay unclosed
         until 4 more render frames advance (never released while parked on TitleScreen).
       - `morph` (`ClientSkins$Morph`): retains two full `SkinModel` instances.
       - `automatic` / `automaticFor` (`List<Collider>` + `SkinModel`): strong static ref
         to the last `SkinModel` retained across disconnects and `replaceOwn(...)` swaps.
       - `SkinMeshGpu.PRECOMPILED` & `PRECOMPILED_LODS`: CPU mesh/tangent/LOD arrays
         linger in `WeakHashMap`s until GC runs.
       - `IrisPbr.PBR_BUILD_CACHE` (96 entries of up to 2048x2048 synthesized PBR maps),
         `IrisPbr.TEXTURE_SHA256`, and optional `OalgoIrisPbrFast.LRU` (192 raw RGBA
         entries when `patch_opt_fbx_tr7zw_26_4.py` is also applied).
       - `ImageFiles.CACHE` (`LinkedHashMap` capped at 96 MiB of decoded PNG `byte[]`).
  2. `ClientSkins.replaceOwn(...)` does not clear `automatic` / `automaticFor` before
     replacing `own`, keeping the previous player `SkinModel` pinned until `retouch()`.

Fix (zero edits to `LivingEntityRendererMixin`, `SkinLayer`, `FbxSkinsClient`,
`SkinFeatureRenderer`, `IrisPbr.buildPartPbr`, or `IrisPbr$1` — fully commutative with
`patch_fbxskins_shadow_skip_26_4.py`, `patch_mega_render_26_4.py`, and
`patch_opt_fbx_tr7zw_26_4.py`):
  - Adds `IrisPbr.oalgo$clearCaches()`, `ImageFiles.oalgo$clearCache()`,
    `SkinMeshGpu.oalgo$clearCaches()`, `ClientSkins.oalgo$s70ClearAutomatic()`, and
    `ClientSkins.oalgo$s70CleanupOnDisconnect()` (compiled with `javac --release 25`
    and transplanted with `ClassReader(..., 0)` + `ClassWriter(cr, COMPUTE_MAXS)` ONLY).
  - Never touches `own`, `ownInstance`, `offered`, or `offeredHash`, so the player's
    selected avatar continues working seamlessly across server reconnects.
  - Preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`, strips `.SF/.RSA/.DSA/.EC`,
    checks unique `(name, desc)` members, and verifies every emitted class with
    `CheckClassAdapter` + `BasicVerifier`.

Usage:
  py -3.14 port/tools/patch_s70_fbxskins_ram_26_4.py --check <jar_or_mods_dir>
  py -3.14 port/tools/patch_s70_fbxskins_ram_26_4.py --apply <jar_or_mods_dir>
  py -3.14 port/tools/patch_s70_fbxskins_ram_26_4.py --self-test <jar>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import struct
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
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "fbxskins-1.3.0.jar"
MARKER_NAME = "oalgo$s70RamPatched"
MARKER_BYTES = b"oalgo$s70RamPatched"

IRIS_PBR_ENTRY = "dev/fbxskins/client/IrisPbr.class"
IMAGE_FILES_ENTRY = "dev/fbxskins/client/ImageFiles.class"
SKIN_MESH_GPU_ENTRY = "dev/fbxskins/client/SkinMeshGpu.class"
CLIENT_SKINS_ENTRY = "dev/fbxskins/client/ClientSkins.class"
ALL_ENTRIES = (IRIS_PBR_ENTRY, IMAGE_FILES_ENTRY, SKIN_MESH_GPU_ENTRY, CLIENT_SKINS_ENTRY)

STUB_SOURCES: dict[str, str] = {
    "dev/fbxskins/model/SkinModel.java": "package dev.fbxskins.model; public final class SkinModel {}\n",
    "dev/fbxskins/model/Collider.java": "package dev.fbxskins.model; public final class Collider {}\n",
    "dev/fbxskins/client/SkinInstance.java": (
        "package dev.fbxskins.client;\n"
        "final class SkinInstance { void close() {} }\n"
    ),
    "dev/fbxskins/client/IrisPbr.java": (
        "package dev.fbxskins.client;\n"
        "import java.lang.reflect.Field;\n"
        "import java.util.Map;\n"
        "public final class IrisPbr {\n"
        "    private static final Map<Object, Object> PBR_BUILD_CACHE = new java.util.HashMap<>();\n"
        "    private static final Map<byte[], byte[]> TEXTURE_SHA256 = new java.util.WeakHashMap<>();\n"
        "    public static void oalgo$clearCaches() {\n"
        "        PBR_BUILD_CACHE.clear();\n"
        "        TEXTURE_SHA256.clear();\n"
        "        try {\n"
        "            Class<?> fast = Class.forName(\"dev.fbxskins.client.OalgoIrisPbrFast\", false, IrisPbr.class.getClassLoader());\n"
        "            Field lru = fast.getDeclaredField(\"LRU\");\n"
        "            lru.setAccessible(true);\n"
        "            Object map = lru.get(null);\n"
        "            if (map instanceof Map<?, ?> m) {\n"
        "                synchronized (map) {\n"
        "                    m.clear();\n"
        "                }\n"
        "            }\n"
        "        } catch (Throwable ignored) {\n"
        "        }\n"
        "        try {\n"
        "            Class<?> skinFast = Class.forName(\"dev.fbxskins.client.OalgoFbxSkinFast\", false, IrisPbr.class.getClassLoader());\n"
        "            skinFast.getDeclaredMethod(\"clearCache\").invoke(null);\n"
        "        } catch (Throwable ignored) {\n"
        "        }\n"
        "    }\n"
        "}\n"
    ),
    "dev/fbxskins/client/ImageFiles.java": (
        "package dev.fbxskins.client;\n"
        "import java.util.Map;\n"
        "final class ImageFiles {\n"
        "    private static final Map<String, Object> CACHE = new java.util.HashMap<>();\n"
        "    static void oalgo$clearCache() {\n"
        "        CACHE.clear();\n"
        "    }\n"
        "}\n"
    ),
    "dev/fbxskins/client/SkinMeshGpu.java": (
        "package dev.fbxskins.client;\n"
        "import java.util.Map;\n"
        "public final class SkinMeshGpu {\n"
        "    private static final Map<Object, Object> PRECOMPILED = new java.util.WeakHashMap<>();\n"
        "    private static final Map<Object, Object> PRECOMPILED_LODS = new java.util.WeakHashMap<>();\n"
        "    static void oalgo$clearCaches() {\n"
        "        PRECOMPILED.clear();\n"
        "        PRECOMPILED_LODS.clear();\n"
        "    }\n"
        "}\n"
    ),
    "dev/fbxskins/client/ClientSkins.java": (
        "package dev.fbxskins.client;\n"
        "import dev.fbxskins.model.Collider;\n"
        "import dev.fbxskins.model.SkinModel;\n"
        "import java.util.ArrayList;\n"
        "import java.util.List;\n"
        "final class ClientSkins {\n"
        "    record RetiredSkin(SkinInstance skin, long retireFrame) {}\n"
        "    static final class Morph {}\n"
        "    private static List<Collider> automatic;\n"
        "    private static SkinModel automaticFor;\n"
        "    private static Morph morph;\n"
        "    private static final List<RetiredSkin> RETIRED = new ArrayList<>();\n"
        "    static void oalgo$s70ClearAutomatic() {\n"
        "        automatic = null;\n"
        "        automaticFor = null;\n"
        "    }\n"
        "    static void oalgo$s70CleanupOnDisconnect() {\n"
        "        morph = null;\n"
        "        automatic = null;\n"
        "        automaticFor = null;\n"
        "        for (int i = RETIRED.size() - 1; i >= 0; i--) {\n"
        "            RetiredSkin retired = RETIRED.remove(i);\n"
        "            if (retired != null && retired.skin() != null) {\n"
        "                try {\n"
        "                    retired.skin().close();\n"
        "                } catch (Throwable ignored) {\n"
        "                }\n"
        "            }\n"
        "        }\n"
        "        SkinMeshGpu.oalgo$clearCaches();\n"
        "        IrisPbr.oalgo$clearCaches();\n"
        "        ImageFiles.oalgo$clearCache();\n"
        "    }\n"
        "}\n"
    ),
}

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchS70FbxSkinsRam {
    static final String MARKER = "oalgo$s70RamPatched";

    static final String IRIS_PBR = "dev/fbxskins/client/IrisPbr";
    static final String IMAGE_FILES = "dev/fbxskins/client/ImageFiles";
    static final String SKIN_MESH_GPU = "dev/fbxskins/client/SkinMeshGpu";
    static final String CLIENT_SKINS = "dev/fbxskins/client/ClientSkins";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path workDir = Path.of(args[1]);
        Path stubDir = Path.of(args[2]);

        byte[] irisRaw = Files.readAllBytes(workDir.resolve("in_IrisPbr.class"));
        byte[] imgRaw = Files.readAllBytes(workDir.resolve("in_ImageFiles.class"));
        byte[] meshRaw = Files.readAllBytes(workDir.resolve("in_SkinMeshGpu.class"));
        byte[] csRaw = Files.readAllBytes(workDir.resolve("in_ClientSkins.class"));

        if ("check".equals(mode)) {
            boolean ok = hasMarker(irisRaw) && hasMarker(imgRaw) && hasMarker(meshRaw) && hasMarker(csRaw)
                && hasValidIrisClearCaches(irisRaw)
                && hasDisconnectHook(csRaw) && hasReplaceOwnHook(csRaw);
            System.out.println(ok ? "PATCHED" : "UNPATCHED");
            return;
        }

        byte[] outIris = patchIrisPbr(
            irisRaw,
            Files.readAllBytes(stubDir.resolve(IRIS_PBR + ".class"))
        );
        byte[] outImg = patchSimpleHelper(
            imgRaw,
            Files.readAllBytes(stubDir.resolve(IMAGE_FILES + ".class")),
            "oalgo$clearCache", "()V",
            Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC
        );
        byte[] outMesh = patchSimpleHelper(
            meshRaw,
            Files.readAllBytes(stubDir.resolve(SKIN_MESH_GPU + ".class")),
            "oalgo$clearCaches", "()V",
            Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC
        );
        byte[] outCs = patchClientSkins(
            csRaw,
            Files.readAllBytes(stubDir.resolve(CLIENT_SKINS + ".class"))
        );

        Files.write(workDir.resolve("out_IrisPbr.class"), outIris);
        Files.write(workDir.resolve("out_ImageFiles.class"), outImg);
        Files.write(workDir.resolve("out_SkinMeshGpu.class"), outMesh);
        Files.write(workDir.resolve("out_ClientSkins.class"), outCs);
        System.out.println("APPLIED");
    }

    static ClassNode readCn(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    static boolean hasMarker(byte[] raw) {
        ClassNode cn = readCn(raw);
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static String findFieldDesc(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return f.desc;
            }
        }
        return null;
    }

    static boolean hasValidIrisClearCaches(byte[] irisRaw) {
        ClassNode cn = readCn(irisRaw);
        String pbrDesc = findFieldDesc(cn, "PBR_BUILD_CACHE");
        if (!"Ljava/util/Map;".equals(pbrDesc) && !"Ljava/util/concurrent/ConcurrentHashMap;".equals(pbrDesc)) {
            return false;
        }
        MethodNode mn = findMethod(cn, "oalgo$clearCaches", "()V");
        if (mn == null) {
            return false;
        }
        int pbrReads = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && IRIS_PBR.equals(fi.owner)
                && "PBR_BUILD_CACHE".equals(fi.name)) {
                if (!pbrDesc.equals(fi.desc)) {
                    return false;
                }
                pbrReads++;
            } else if ("Ljava/util/Map;".equals(pbrDesc)
                && n instanceof MethodInsnNode mi
                && "java/util/concurrent/ConcurrentHashMap".equals(mi.owner)
                && "clear".equals(mi.name)
                && "()V".equals(mi.desc)) {
                return false;
            }
        }
        return pbrReads > 0;
    }

    static byte[] patchIrisPbr(byte[] raw, byte[] stubRaw) throws Exception {
        ClassNode cn = readCn(raw);
        ClassNode stub = readCn(stubRaw);
        String pbrDesc = findFieldDesc(cn, "PBR_BUILD_CACHE");
        if (!"Ljava/util/Map;".equals(pbrDesc) && !"Ljava/util/concurrent/ConcurrentHashMap;".equals(pbrDesc)) {
            throw new IllegalStateException("Unexpected IrisPbr.PBR_BUILD_CACHE desc: " + pbrDesc);
        }
        cn.methods.removeIf(m -> "oalgo$clearCaches".equals(m.name) && "()V".equals(m.desc));
        copyMethod(cn, stub, "oalgo$clearCaches", "()V",
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC);
        if ("Ljava/util/concurrent/ConcurrentHashMap;".equals(pbrDesc)) {
            MethodNode mn = findMethod(cn, "oalgo$clearCaches", "()V");
            if (mn == null) {
                throw new IllegalStateException("Missing copied IrisPbr.oalgo$clearCaches()V");
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && IRIS_PBR.equals(fi.owner)
                    && "PBR_BUILD_CACHE".equals(fi.name)
                    && "Ljava/util/Map;".equals(fi.desc)) {
                    fi.desc = "Ljava/util/concurrent/ConcurrentHashMap;";
                    AbstractInsnNode next = fi.getNext();
                    if (next instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "java/util/Map".equals(mi.owner)
                        && "clear".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                        mi.setOpcode(Opcodes.INVOKEVIRTUAL);
                        mi.owner = "java/util/concurrent/ConcurrentHashMap";
                        mi.itf = false;
                    }
                }
            }
        }
        addMarker(cn);
        return emitAndVerify(raw, cn);
    }

    static boolean hasDisconnectHook(byte[] csRaw) {
        ClassNode cn = readCn(csRaw);
        MethodNode mn = findMethod(cn, "disconnected", "()V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && CLIENT_SKINS.equals(mi.owner)
                && "oalgo$s70CleanupOnDisconnect".equals(mi.name)
                && "()V".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasReplaceOwnHook(byte[] csRaw) {
        ClassNode cn = readCn(csRaw);
        MethodNode mn = findMethod(cn, "replaceOwn", "(Ldev/fbxskins/client/SkinLibrary$Loaded;Ldev/fbxskins/model/ModelSettings;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && CLIENT_SKINS.equals(mi.owner)
                && "oalgo$s70ClearAutomatic".equals(mi.name)
                && "()V".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, 1
            ));
        }
    }

    static void copyMethod(ClassNode target, ClassNode stub, String name, String desc, int access) {
        if (findMethod(target, name, desc) != null) {
            return;
        }
        MethodNode src = findMethod(stub, name, desc);
        if (src == null) {
            throw new IllegalStateException("Missing stub method " + stub.name + "." + name + desc);
        }
        MethodNode clone = new MethodNode(access, src.name, src.desc, src.signature,
            src.exceptions == null ? null : src.exceptions.toArray(String[]::new));
        src.accept(clone);
        target.methods.add(clone);
    }

    static byte[] patchSimpleHelper(byte[] raw, byte[] stubRaw, String methodName, String methodDesc, int access) throws Exception {
        ClassNode cn = readCn(raw);
        ClassNode stub = readCn(stubRaw);
        copyMethod(cn, stub, methodName, methodDesc, access);
        addMarker(cn);
        return emitAndVerify(raw, cn);
    }

    static byte[] patchClientSkins(byte[] raw, byte[] stubRaw) throws Exception {
        ClassNode cn = readCn(raw);
        ClassNode stub = readCn(stubRaw);
        copyMethod(cn, stub, "oalgo$s70ClearAutomatic", "()V",
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC);
        copyMethod(cn, stub, "oalgo$s70CleanupOnDisconnect", "()V",
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC);

        MethodNode disconnected = findMethod(cn, "disconnected", "()V");
        if (disconnected == null) {
            throw new IllegalStateException("Missing ClientSkins.disconnected()V");
        }
        if (!hasCall(disconnected, CLIENT_SKINS, "oalgo$s70CleanupOnDisconnect", "()V")) {
            int inserted = 0;
            for (AbstractInsnNode n = disconnected.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    disconnected.instructions.insertBefore(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, CLIENT_SKINS, "oalgo$s70CleanupOnDisconnect", "()V", false));
                    inserted++;
                }
            }
            if (inserted == 0) {
                throw new IllegalStateException("No RETURN found in ClientSkins.disconnected()V");
            }
        }

        String replaceDesc = "(Ldev/fbxskins/client/SkinLibrary$Loaded;Ldev/fbxskins/model/ModelSettings;)V";
        MethodNode replaceOwn = findMethod(cn, "replaceOwn", replaceDesc);
        if (replaceOwn == null) {
            throw new IllegalStateException("Missing ClientSkins.replaceOwn" + replaceDesc);
        }
        if (!hasCall(replaceOwn, CLIENT_SKINS, "oalgo$s70ClearAutomatic", "()V")) {
            replaceOwn.instructions.insert(new MethodInsnNode(
                Opcodes.INVOKESTATIC, CLIENT_SKINS, "oalgo$s70ClearAutomatic", "()V", false));
        }

        addMarker(cn);
        return emitAndVerify(raw, cn);
    }

    static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static byte[] emitAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — never COMPUTE_FRAMES / EXPAND_FRAMES!
        ClassReader origCr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Check unique (name, desc) fields & methods to catch #6308 classfile dupes.
        ClassNode verify = new ClassNode();
        new ClassReader(out).accept(verify, 0);
        if (verify.version > Opcodes.V25) {
            throw new IllegalStateException(verify.name + " classfile version > 69: " + verify.version);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode f : verify.fields) {
            if (!fieldKeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + verify.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode m : verify.methods) {
            if (!methodKeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + verify.name + ": " + m.name + m.desc);
            }
        }
        // Structural check with CheckClassAdapter + BasicVerifier (no off-classpath loading).
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : verify.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            analyzer.analyze(verify.name, m);
        }
        return out;
    }
}
"""


def _check_dup_members(raw: bytes, entry_name: str) -> None:
    """Pure-Python binary classfile check for duplicate (name, desc) fields/methods."""
    pos = 0
    magic, minor, major = struct.unpack_from(">IHH", raw, pos)
    pos += 8
    if magic != 0xCAFEBABE:
        raise ValueError(f"{entry_name}: bad class magic")
    if major > 69:
        raise ValueError(f"{entry_name}: classfile major {major} > 69")
    cp_count = struct.unpack_from(">H", raw, pos)[0]
    pos += 2
    cp: list[object] = [None] * cp_count
    i = 1
    while i < cp_count:
        tag = raw[pos]
        pos += 1
        if tag == 1:
            ln = struct.unpack_from(">H", raw, pos)[0]
            pos += 2
            cp[i] = raw[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif tag in (3, 4, 9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            i += 1
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
        elif tag == 15:
            pos += 3
        else:
            raise ValueError(f"{entry_name}: unknown constant pool tag {tag}")
        i += 1
    # access_flags, this_class, super_class
    pos += 6
    iface_count = struct.unpack_from(">H", raw, pos)[0]
    pos += 2 + iface_count * 2
    for label in ("field", "method"):
        count = struct.unpack_from(">H", raw, pos)[0]
        pos += 2
        seen: set[tuple[str, str]] = set()
        for _ in range(count):
            _, name_idx, desc_idx, attr_count = struct.unpack_from(">HHHH", raw, pos)
            pos += 8
            key = (str(cp[name_idx]), str(cp[desc_idx]))
            if key in seen:
                raise ValueError(f"{entry_name}: duplicate {label} {key}")
            seen.add(key)
            for _ in range(attr_count):
                attr_len = struct.unpack_from(">I", raw, pos + 2)[0]
                pos += 6 + attr_len


def _resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def _fast_is_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in ALL_ENTRIES:
            if entry not in names:
                return False
            if MARKER_BYTES not in zf.read(entry):
                return False
    return True


def _compile_tools(tdir: Path, java_bin: str, javac_bin: str, asm_cp: str) -> Path:
    stub_src = tdir / "stub_src"
    stub_out = tdir / "stub_out"
    stub_out.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    for rel, code in STUB_SOURCES.items():
        p = stub_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code, encoding="utf-8")
        files.append(str(p))
    subprocess.run([javac_bin, "--release", "25", "-d", str(stub_out), *files], check=True)

    patcher_java = tdir / "PatchS70FbxSkinsRam.java"
    patcher_java.write_text(JAVA_PATCHER, encoding="utf-8")
    subprocess.run([javac_bin, "--release", "25", "-cp", asm_cp, "-d", str(tdir), str(patcher_java)], check=True)
    return stub_out


def run_check(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    if not _fast_is_patched(jar_path):
        print(f"CHECK {jar_path.name}: UNPATCHED (missing {MARKER_NAME})")
        return 1
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="s70_fbx_ram_chk_") as td:
        tdir = Path(td)
        stub_out = _compile_tools(tdir, java_bin, javac_bin, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zf:
            (tdir / "in_IrisPbr.class").write_bytes(zf.read(IRIS_PBR_ENTRY))
            (tdir / "in_ImageFiles.class").write_bytes(zf.read(IMAGE_FILES_ENTRY))
            (tdir / "in_SkinMeshGpu.class").write_bytes(zf.read(SKIN_MESH_GPU_ENTRY))
            (tdir / "in_ClientSkins.class").write_bytes(zf.read(CLIENT_SKINS_ENTRY))
        res = subprocess.run(
            [java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS70FbxSkinsRam", "check", str(tdir), str(stub_out)],
            capture_output=True,
            text=True,
            check=True,
        )
        status = res.stdout.strip()
        print(f"CHECK {jar_path.name}: {status}")
        return 0 if status == "PATCHED" else 1


def run_apply(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    if _fast_is_patched(jar_path) and run_check(jar_path) == 0:
        print(f"APPLY {jar_path.name}: ALREADY_PATCHED sha256={sha256_file(jar_path)}")
        return 0
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="s70_fbx_ram_") as td:
        tdir = Path(td)
        stub_out = _compile_tools(tdir, java_bin, javac_bin, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zf:
            (tdir / "in_IrisPbr.class").write_bytes(zf.read(IRIS_PBR_ENTRY))
            (tdir / "in_ImageFiles.class").write_bytes(zf.read(IMAGE_FILES_ENTRY))
            (tdir / "in_SkinMeshGpu.class").write_bytes(zf.read(SKIN_MESH_GPU_ENTRY))
            (tdir / "in_ClientSkins.class").write_bytes(zf.read(CLIENT_SKINS_ENTRY))
        subprocess.run(
            [java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS70FbxSkinsRam", "apply", str(tdir), str(stub_out)],
            check=True,
        )
        replacements = {
            IRIS_PBR_ENTRY: (tdir / "out_IrisPbr.class").read_bytes(),
            IMAGE_FILES_ENTRY: (tdir / "out_ImageFiles.class").read_bytes(),
            SKIN_MESH_GPU_ENTRY: (tdir / "out_SkinMeshGpu.class").read_bytes(),
            CLIENT_SKINS_ENTRY: (tdir / "out_ClientSkins.class").read_bytes(),
        }
        for name, raw in replacements.items():
            _check_dup_members(raw, name)

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    fn_low = info.filename.lower()
                    compress = (
                        zipfile.ZIP_STORED
                        if (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                        else info.compress_type
                    )
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.compress_type = compress
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.flag_bits = info.flag_bits & ~0x8
                    zout.writestr(out_info, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                try:
                    tmp_jar.unlink()
                except OSError:
                    pass
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: PATCHED sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(baseline_jar: Path) -> int:
    if not baseline_jar.is_file():
        print(f"ERROR: baseline JAR not found: {baseline_jar}", file=sys.stderr)
        return 2
    javac_bin, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="s70_fbx_ram_st_") as td:
        tdir = Path(td)
        work_jar = tdir / TARGET_JAR_NAME
        shutil.copy2(baseline_jar, work_jar)
        rc_before = run_check(work_jar)
        if rc_before != 1:
            raise AssertionError(f"Expected baseline --check rc=1, got {rc_before}")
        rc_apply1 = run_apply(work_jar)
        if rc_apply1 != 0:
            raise AssertionError(f"Expected first --apply rc=0, got {rc_apply1}")
        sha1 = sha256_file(work_jar)
        rc_after = run_check(work_jar)
        if rc_after != 0:
            raise AssertionError(f"Expected patched --check rc=0, got {rc_after}")
        rc_apply2 = run_apply(work_jar)
        if rc_apply2 != 0:
            raise AssertionError(f"Expected second --apply rc=0, got {rc_apply2}")
        sha2 = sha256_file(work_jar)
        if sha1 != sha2:
            raise AssertionError(f"Non-idempotent apply: {sha1} != {sha2}")
        work_jar_b = tdir / ("det_" + TARGET_JAR_NAME)
        shutil.copy2(baseline_jar, work_jar_b)
        rc_b = run_apply(work_jar_b)
        if rc_b != 0:
            raise AssertionError(f"Expected fresh --apply rc=0, got {rc_b}")
        sha_b = sha256_file(work_jar_b)
        if sha1 != sha_b:
            raise AssertionError(f"Non-deterministic apply: {sha1} != {sha_b}")

        # Runtime -Xverify:all test of extracted stub helper classes (covers OalgoIrisPbrFast clear path too).
        test_src = tdir / "rt_src"
        test_out = tdir / "rt_out"
        test_out.mkdir(parents=True, exist_ok=True)
        files = []
        for rel, code in STUB_SOURCES.items():
            p = test_src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(code, encoding="utf-8")
            files.append(str(p))
        fast_stub = test_src / "dev/fbxskins/client/OalgoIrisPbrFast.java"
        fast_stub.write_text(
            "package dev.fbxskins.client;\n"
            "import java.util.*;\n"
            "public final class OalgoIrisPbrFast {\n"
            "    static final Map<Object, Object> LRU = new LinkedHashMap<>();\n"
            "}\n",
            encoding="utf-8",
        )
        skin_fast_stub = test_src / "dev/fbxskins/client/OalgoFbxSkinFast.java"
        skin_fast_stub.write_text(
            "package dev.fbxskins.client;\n"
            "public final class OalgoFbxSkinFast {\n"
            "    static int cleared;\n"
            "    public static void clearCache() { cleared++; }\n"
            "}\n",
            encoding="utf-8",
        )
        stub_skin_rt = test_src / "dev/fbxskins/client/SkinInstance.java"
        stub_skin_rt.write_text(
            "package dev.fbxskins.client;\n"
            "final class SkinInstance {\n"
            "    final Runnable onClose;\n"
            "    SkinInstance(Runnable onClose) { this.onClose = onClose; }\n"
            "    void close() { if (onClose != null) onClose.run(); }\n"
            "}\n",
            encoding="utf-8",
        )
        harness = test_src / "dev/fbxskins/client/RamCleanupHarness.java"
        harness.write_text(
            "package dev.fbxskins.client;\n"
            "import dev.fbxskins.model.Collider;\n"
            "import dev.fbxskins.model.SkinModel;\n"
            "import java.lang.reflect.Field;\n"
            "import java.util.*;\n"
            "public class RamCleanupHarness {\n"
            "    public static void main(String[] args) throws Exception {\n"
            "        OalgoIrisPbrFast.LRU.put(\"k\", \"v\");\n"
            "        Field autoF = ClientSkins.class.getDeclaredField(\"automatic\"); autoF.setAccessible(true);\n"
            "        Field autoForF = ClientSkins.class.getDeclaredField(\"automaticFor\"); autoForF.setAccessible(true);\n"
            "        Field morphF = ClientSkins.class.getDeclaredField(\"morph\"); morphF.setAccessible(true);\n"
            "        Field retF = ClientSkins.class.getDeclaredField(\"RETIRED\"); retF.setAccessible(true);\n"
            "        Field preF = SkinMeshGpu.class.getDeclaredField(\"PRECOMPILED\"); preF.setAccessible(true);\n"
            "        Field prelF = SkinMeshGpu.class.getDeclaredField(\"PRECOMPILED_LODS\"); prelF.setAccessible(true);\n"
            "        Field imgF = ImageFiles.class.getDeclaredField(\"CACHE\"); imgF.setAccessible(true);\n"
            "        Field pbrF = IrisPbr.class.getDeclaredField(\"PBR_BUILD_CACHE\"); pbrF.setAccessible(true);\n"
            "        Field shaF = IrisPbr.class.getDeclaredField(\"TEXTURE_SHA256\"); shaF.setAccessible(true);\n"
            "        final int[] closed = {0};\n"
            "        autoF.set(null, List.of(new Collider()));\n"
            "        autoForF.set(null, new SkinModel());\n"
            "        morphF.set(null, new ClientSkins.Morph());\n"
            "        ((List<ClientSkins.RetiredSkin>) retF.get(null)).add(new ClientSkins.RetiredSkin(new SkinInstance(() -> closed[0]++), 1L));\n"
            "        ((List<ClientSkins.RetiredSkin>) retF.get(null)).add(new ClientSkins.RetiredSkin(new SkinInstance(() -> { throw new RuntimeException(\"boom\"); }), 2L));\n"
            "        ((Map<Object, Object>) preF.get(null)).put(new Object(), new Object());\n"
            "        ((Map<Object, Object>) prelF.get(null)).put(new Object(), new Object());\n"
            "        ((Map<String, Object>) imgF.get(null)).put(\"a\", new Object());\n"
            "        ((Map<Object, Object>) pbrF.get(null)).put(\"a\", \"b\");\n"
            "        ((Map<byte[], byte[]>) shaF.get(null)).put(new byte[]{1}, new byte[]{2});\n"
            "        ClientSkins.oalgo$s70ClearAutomatic();\n"
            "        if (autoF.get(null) != null || autoForF.get(null) != null) throw new AssertionError(\"clearAutomatic failed\");\n"
            "        autoF.set(null, List.of(new Collider()));\n"
            "        autoForF.set(null, new SkinModel());\n"
            "        ClientSkins.oalgo$s70CleanupOnDisconnect();\n"
            "        if (autoF.get(null) != null || autoForF.get(null) != null || morphF.get(null) != null) throw new AssertionError(\"refs left\");\n"
            "        if (!((List<?>) retF.get(null)).isEmpty() || closed[0] != 1) throw new AssertionError(\"retired failed\");\n"
            "        if (!((Map<?, ?>) preF.get(null)).isEmpty() || !((Map<?, ?>) prelF.get(null)).isEmpty()) throw new AssertionError(\"mesh cache left\");\n"
            "        if (!((Map<?, ?>) imgF.get(null)).isEmpty()) throw new AssertionError(\"image cache left\");\n"
            "        if (!((Map<?, ?>) pbrF.get(null)).isEmpty() || !((Map<?, ?>) shaF.get(null)).isEmpty()) throw new AssertionError(\"pbr cache left\");\n"
            "        if (!OalgoIrisPbrFast.LRU.isEmpty()) throw new AssertionError(\"OalgoIrisPbrFast LRU left\");\n"
            "        if (OalgoFbxSkinFast.cleared != 1) throw new AssertionError(\"OalgoFbxSkinFast clearCache not called\");\n"
            "        System.out.println(\"UNIT_TESTS_PASS: 9/9\");\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )
        files.extend([str(fast_stub), str(skin_fast_stub), str(harness)])
        subprocess.run([javac_bin, "--release", "25", "-d", str(test_out), *files], check=True)
        rt = subprocess.run(
            [java_bin, "-Xverify:all", "-XX:AOTMode=off", "-cp", str(test_out), "dev.fbxskins.client.RamCleanupHarness"],
            capture_output=True,
            text=True,
            check=True,
        )
        print(f"SELF_TEST PASS NEG=True IDEM=True DET=True sha256={sha1} {rt.stdout.strip()}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="S70 RAM/VRAM leak-cleanup patcher for fbxskins-1.3.0.jar.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR_OR_DIR")
    group.add_argument("--apply", metavar="JAR_OR_DIR")
    group.add_argument("--self-test", metavar="BASELINE_JAR")
    args = parser.parse_args()
    if args.check:
        return run_check(_resolve_jar(Path(args.check)))
    if args.apply:
        return run_apply(_resolve_jar(Path(args.apply)))
    return run_self_test(Path(args.self_test))


if __name__ == "__main__":
    raise SystemExit(main())
