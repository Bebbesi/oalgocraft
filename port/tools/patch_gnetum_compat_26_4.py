#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Gnetum-4.8.0+26.4.1-neoforge.jar.

Fixes two recurring client warnings every session:
1. Mixin overwrite conflict with Iceberg (`com.anthonyhilyard.iceberg.mixin.GuiGraphicsMixin`):
     Method overwrite conflict for getGuiRenderState in gnetum.mixins.json:Gui_Graphics_Accessor
     from mod gnetum, previously written by com.anthonyhilyard.iceberg.mixin.GuiGraphicsMixin.
     Skipping method.
   - Root cause: `me.decce.gnetum.mixins.Gui_Graphics_Accessor` defines `@Accessor getGuiRenderState()`
     on `net.minecraft.client.gui.GuiGraphicsExtractor`, colliding with Iceberg's `getGuiRenderState()`.
   - Fix: Renames the accessor method to `gnetum$getGuiRenderState()` with explicit
     `@Accessor("guiRenderState")` targeting `GuiGraphicsExtractor.guiRenderState`, and updates
     every Gnetum call site (`FramebufferBlitter`, `StatefulHudHandler`).

2. Sodium VertexBufferWriter slow-path warning:
     Class me.decce.gnetum.TileTrackingVertexConsumer does not support optimized vertex writing
     code paths, which may cause reduced rendering performance
   - Root cause: `TileTrackingVertexConsumer` implements `VertexConsumer` but not Sodium's
     `net.caffeinemc.mods.sodium.api.vertex.buffer.VertexBufferWriter`, forcing Sodium (e.g.
     `BakedGlyphMixin` HUD font rendering) to log a warning and fall back to slow per-vertex paths.
   - Fix: Adds `VertexBufferWriter` to `TileTrackingVertexConsumer` with javac-compiled:
       * `sodium$canUseIntrinsics()` -> `VertexBufferWriter.sodium$tryOf(this.delegate) != null`
         (safe fallback if a delegate ever lacks `VertexBufferWriter`).
       * `sodium$push(MemoryStack, long, int, VertexFormat)` -> scans `(x, y)` floats at the
         format's `"Position"` offset across all `count` vertices to update `minX/minY/maxX/maxY`
         identically to `addVertex(x, y, z)`, then delegates directly to
         `VertexBufferWriter.sodium$of(this.delegate).sodium$push(stack, ptr, count, format)`.

Stacking guarantee:
  Does NOT touch `gnetum.mixins.json` or any `xaerominimap` mixin class, so this patcher
  and `patch_mixin_startup_warns_26_4.py` are 100% disjoint and stack cleanly in either order.

ASM / JAR invariants:
  - Uses `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
    (NEVER `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Transplanted methods are compiled by Temurin `javac` so StackMapTable frames are exact.
  - Verified with `CheckClassAdapter`, `BasicVerifier`, `major <= 69`, and binary duplicate
    `(name, desc)` member checks.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` on nested JARs
    (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`) and directories.

Usage:
  python port/tools/patch_gnetum_compat_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_gnetum_compat_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_gnetum_compat_26_4.py --self-test <jar_or_mods_dir>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / precondition mismatch
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "Gnetum-4.8.0+26.4.1-neoforge.jar"
ACCESSOR_CLASS = "me/decce/gnetum/mixins/Gui_Graphics_Accessor.class"
CALLER_CLASSES = (
    "me/decce/gnetum/FramebufferBlitter.class",
    "me/decce/gnetum/versioned/StatefulHudHandler.class",
)
CONSUMER_CLASS = "me/decce/gnetum/TileTrackingVertexConsumer.class"
TARGET_CLASSES = (ACCESSOR_CLASS, *CALLER_CLASSES, CONSUMER_CLASS)

STUB_SOURCES: dict[str, str] = {
    "com/mojang/blaze3d/vertex/VertexConsumer.java": r"""
package com.mojang.blaze3d.vertex;
public interface VertexConsumer {}
""",
    "com/mojang/blaze3d/vertex/VertexFormatElement.java": r"""
package com.mojang.blaze3d.vertex;
public final class VertexFormatElement {
    public int offset() { return 0; }
}
""",
    "com/mojang/blaze3d/vertex/VertexFormat.java": r"""
package com.mojang.blaze3d.vertex;
public class VertexFormat {
    public int getVertexSize() { return 0; }
    public boolean contains(String name) { return false; }
    public VertexFormatElement getElement(String name) { return null; }
}
""",
    "org/lwjgl/system/MemoryStack.java": r"""
package org.lwjgl.system;
public class MemoryStack {}
""",
    "org/lwjgl/system/MemoryUtil.java": r"""
package org.lwjgl.system;
public final class MemoryUtil {
    public static float memGetFloat(long ptr) { return 0.0f; }
}
""",
    "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter.java": r"""
package net.caffeinemc.mods.sodium.api.vertex.buffer;
import com.mojang.blaze3d.vertex.VertexConsumer;
import com.mojang.blaze3d.vertex.VertexFormat;
import org.lwjgl.system.MemoryStack;

public interface VertexBufferWriter {
    static VertexBufferWriter sodium$of(VertexConsumer consumer) { return null; }
    static VertexBufferWriter sodium$tryOf(VertexConsumer consumer) { return null; }
    void sodium$push(MemoryStack stack, long ptr, int count, VertexFormat format);
    default boolean sodium$canUseIntrinsics() { return true; }
}
""",
    "me/decce/gnetum/TileTrackingVertexConsumer.java": r"""
package me.decce.gnetum;
import com.mojang.blaze3d.vertex.VertexConsumer;
import com.mojang.blaze3d.vertex.VertexFormat;
import com.mojang.blaze3d.vertex.VertexFormatElement;
import net.caffeinemc.mods.sodium.api.vertex.buffer.VertexBufferWriter;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.MemoryUtil;

public class TileTrackingVertexConsumer implements VertexConsumer, VertexBufferWriter {
    private VertexConsumer delegate;
    private float minX;
    private float minY;
    private float maxX;
    private float maxY;

    @Override
    public boolean sodium$canUseIntrinsics() {
        return VertexBufferWriter.sodium$tryOf(this.delegate) != null;
    }

    private static int oalgo$posOffset(VertexFormat format) {
        if (format.contains("Position")) {
            VertexFormatElement elem = format.getElement("Position");
            if (elem != null) {
                return elem.offset();
            }
        }
        return -1;
    }

    @Override
    public void sodium$push(MemoryStack stack, long ptr, int count, VertexFormat format) {
        if (count > 0 && ptr != 0L && format != null) {
            int stride = format.getVertexSize();
            int posOff = oalgo$posOffset(format);
            if (stride > 0 && posOff >= 0) {
                float minX = this.minX;
                float minY = this.minY;
                float maxX = this.maxX;
                float maxY = this.maxY;
                long p = ptr + (long) posOff;
                long step = (long) stride;
                for (int i = 0; i < count; i++) {
                    float x = MemoryUtil.memGetFloat(p);
                    float y = MemoryUtil.memGetFloat(p + 4L);
                    minX = Math.min(minX, x);
                    minY = Math.min(minY, y);
                    maxX = Math.max(maxX, x);
                    maxY = Math.max(maxY, y);
                    p += step;
                }
                this.minX = minX;
                this.minY = minY;
                this.maxX = maxX;
                this.maxY = maxY;
            }
        }
        VertexBufferWriter.sodium$of(this.delegate).sodium$push(stack, ptr, count, format);
    }
}
""",
}

PATCHER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchGnetumCompat {
    static final String ACCESSOR_OWNER = "me/decce/gnetum/mixins/Gui_Graphics_Accessor";
    static final String ACCESSOR_DESC = "()Lnet/minecraft/client/renderer/state/gui/GuiRenderState;";
    static final String OLD_METHOD = "getGuiRenderState";
    static final String NEW_METHOD = "gnetum$getGuiRenderState";
    static final String ACCESSOR_ANN = "Lorg/spongepowered/asm/mixin/gen/Accessor;";
    static final String TARGET_FIELD = "guiRenderState";

    static final String CONSUMER_OWNER = "me/decce/gnetum/TileTrackingVertexConsumer";
    static final String VBW_IFACE = "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter";
    static final String INTRINSICS_NAME = "sodium$canUseIntrinsics";
    static final String INTRINSICS_DESC = "()Z";
    static final String OFFSET_NAME = "oalgo$posOffset";
    static final String OFFSET_DESC = "(Lcom/mojang/blaze3d/vertex/VertexFormat;)I";
    static final String PUSH_NAME = "sodium$push";
    static final String PUSH_DESC = "(Lorg/lwjgl/system/MemoryStack;JILcom/mojang/blaze3d/vertex/VertexFormat;)V";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
        }
        return mn;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static AnnotationNode findAccessorAnn(MethodNode mn) {
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if (ACCESSOR_ANN.equals(an.desc)) {
                    return an;
                }
            }
        }
        return null;
    }

    static String getAnnotationString(AnnotationNode an, String key) {
        if (an == null || an.values == null) return null;
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i)) && an.values.get(i + 1) instanceof String s) {
                return s;
            }
        }
        return null;
    }

    static void setAnnotationString(AnnotationNode an, String key, String val) {
        if (an.values == null) {
            an.values = new ArrayList<>();
        }
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                an.values.set(i + 1, val);
                return;
            }
        }
        an.values.add(key);
        an.values.add(val);
    }

    static int countAccessorCalls(ClassNode cn, String methodName) {
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && ACCESSOR_OWNER.equals(mi.owner)
                        && methodName.equals(mi.name)
                        && ACCESSOR_DESC.equals(mi.desc)) {
                    count++;
                }
            }
        }
        return count;
    }

    static void verifyClass(byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc + " in " + cn.name);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + cn.name);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
    }

    static byte[] writeAndVerify(ClassReader cr, ClassNode cn) throws Exception {
        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        // args: <check|apply> <ioDir> <stubConsumerClass>
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            throw new IllegalArgumentException("Invalid mode: " + mode);
        }
        Path ioDir = Path.of(args[1]);
        Path stubConsumer = Path.of(args[2]);

        // 1. Inspect Gui_Graphics_Accessor
        Path accPath = ioDir.resolve(ACCESSOR_OWNER + ".class");
        byte[] accOrig = Files.readAllBytes(accPath);
        ClassReader accCr = new ClassReader(accOrig);
        ClassNode accCn = new ClassNode(Opcodes.ASM9);
        accCr.accept(accCn, 0);

        MethodNode oldAcc = findMethod(accCn, OLD_METHOD, ACCESSOR_DESC);
        MethodNode newAcc = findMethod(accCn, NEW_METHOD, ACCESSOR_DESC);
        boolean accPatched = (oldAcc == null && newAcc != null
            && TARGET_FIELD.equals(getAnnotationString(findAccessorAnn(newAcc), "value")));
        boolean accUnpatched = (oldAcc != null && newAcc == null && findAccessorAnn(oldAcc) != null);
        if (!accPatched && !accUnpatched) {
            throw new IllegalStateException("Unexpected Gui_Graphics_Accessor state");
        }

        // 2. Inspect callers
        String[] callerOwners = {
            "me/decce/gnetum/FramebufferBlitter",
            "me/decce/gnetum/versioned/StatefulHudHandler"
        };
        ClassReader[] callerCrs = new ClassReader[callerOwners.length];
        ClassNode[] callerCns = new ClassNode[callerOwners.length];
        boolean[] callerPatched = new boolean[callerOwners.length];
        for (int i = 0; i < callerOwners.length; i++) {
            byte[] raw = Files.readAllBytes(ioDir.resolve(callerOwners[i] + ".class"));
            callerCrs[i] = new ClassReader(raw);
            callerCns[i] = new ClassNode(Opcodes.ASM9);
            callerCrs[i].accept(callerCns[i], 0);
            int oldHits = countAccessorCalls(callerCns[i], OLD_METHOD);
            int newHits = countAccessorCalls(callerCns[i], NEW_METHOD);
            if (oldHits == 0 && newHits > 0) {
                callerPatched[i] = true;
            } else if (oldHits > 0 && newHits == 0) {
                callerPatched[i] = false;
            } else {
                throw new IllegalStateException("Unexpected call counts in " + callerOwners[i]
                    + ": old=" + oldHits + " new=" + newHits);
            }
        }

        // 3. Inspect TileTrackingVertexConsumer
        Path consPath = ioDir.resolve(CONSUMER_OWNER + ".class");
        byte[] consOrig = Files.readAllBytes(consPath);
        ClassReader consCr = new ClassReader(consOrig);
        ClassNode consCn = new ClassNode(Opcodes.ASM9);
        consCr.accept(consCn, 0);

        if (!hasField(consCn, "delegate", "Lcom/mojang/blaze3d/vertex/VertexConsumer;")
                || !hasField(consCn, "minX", "F")
                || !hasField(consCn, "minY", "F")
                || !hasField(consCn, "maxX", "F")
                || !hasField(consCn, "maxY", "F")) {
            throw new IllegalStateException("Missing expected fields on TileTrackingVertexConsumer");
        }
        boolean hasIface = consCn.interfaces.contains(VBW_IFACE);
        boolean hasIntr = findMethod(consCn, INTRINSICS_NAME, INTRINSICS_DESC) != null;
        boolean hasOff = findMethod(consCn, OFFSET_NAME, OFFSET_DESC) != null;
        boolean hasPush = findMethod(consCn, PUSH_NAME, PUSH_DESC) != null;
        boolean consPatched = hasIface && hasIntr && hasOff && hasPush;
        boolean consUnpatched = !hasIface && !hasIntr && !hasOff && !hasPush;
        if (!consPatched && !consUnpatched) {
            throw new IllegalStateException("Partial TileTrackingVertexConsumer VBW state");
        }

        boolean allPatched = accPatched && callerPatched[0] && callerPatched[1] && consPatched;
        boolean allUnpatched = !accPatched && !callerPatched[0] && !callerPatched[1] && !consPatched;

        if (allPatched) {
            verifyClass(accOrig);
            verifyClass(consOrig);
            for (String owner : callerOwners) {
                verifyClass(Files.readAllBytes(ioDir.resolve(owner + ".class")));
            }
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (!apply) {
            if (!allUnpatched) {
                System.err.println("PRECOND_FAIL partial Gnetum patch state");
                System.exit(2);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }

        // Apply 1: Gui_Graphics_Accessor
        if (!accPatched) {
            oldAcc.name = NEW_METHOD;
            AnnotationNode an = findAccessorAnn(oldAcc);
            setAnnotationString(an, "value", TARGET_FIELD);
            Files.write(accPath, writeAndVerify(accCr, accCn));
        }

        // Apply 2: Callers
        for (int i = 0; i < callerOwners.length; i++) {
            if (!callerPatched[i]) {
                int rewritten = 0;
                for (MethodNode mn : callerCns[i].methods) {
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi
                                && ACCESSOR_OWNER.equals(mi.owner)
                                && OLD_METHOD.equals(mi.name)
                                && ACCESSOR_DESC.equals(mi.desc)) {
                            mi.name = NEW_METHOD;
                            rewritten++;
                        }
                    }
                }
                if (rewritten == 0) {
                    throw new IllegalStateException("Rewrote 0 call sites in " + callerOwners[i]);
                }
                Files.write(ioDir.resolve(callerOwners[i] + ".class"), writeAndVerify(callerCrs[i], callerCns[i]));
            }
        }

        // Apply 3: TileTrackingVertexConsumer VertexBufferWriter
        if (!consPatched) {
            ClassNode stub = new ClassNode(Opcodes.ASM9);
            new ClassReader(Files.readAllBytes(stubConsumer)).accept(stub, 0);
            consCn.interfaces.add(VBW_IFACE);
            consCn.methods.add(requireMethod(stub, INTRINSICS_NAME, INTRINSICS_DESC));
            consCn.methods.add(requireMethod(stub, OFFSET_NAME, OFFSET_DESC));
            consCn.methods.add(requireMethod(stub, PUSH_NAME, PUSH_DESC));
            Files.write(consPath, writeAndVerify(consCr, consCn));
        }

        System.out.println("PATCHED accessor+callers+vbw");
    }
}
"""


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    low = name.lower()
    if (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise RuntimeError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(info.filename, info.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in output JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_tools(tmp: Path, asm_dir: str | None) -> tuple[str, str, Path]:
    asm_cp = find_asm_classpath(asm_dir)
    javac, java_exe = find_java_tools()

    stub_src = tmp / "stub_src"
    stub_out = tmp / "stub_out"
    stub_out.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-d", str(stub_out), *stub_files], check=True)

    patch_src = tmp / "PatchGnetumCompat.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_consumer = stub_out / "me/decce/gnetum/TileTrackingVertexConsumer.class"
    return cp, java_exe, stub_consumer


def resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def run_mode(jar_path: Path, apply: bool, cp: str, java_exe: str, stub_consumer: Path, tmp: Path) -> int:
    io_dir = tmp / f"io_{id(jar_path)}_{'a' if apply else 'c'}"
    if io_dir.exists():
        shutil.rmtree(io_dir)
    io_dir.mkdir(parents=True, exist_ok=True)

    orig_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for target in TARGET_CLASSES:
            if target not in names:
                print(f"ERROR: Missing {target} in {jar_path}", file=sys.stderr)
                return 2
            raw = zf.read(target)
            orig_map[target] = raw
            out = io_dir / target
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)
        # Ensure no unexpected class in the JAR still calls Gui_Graphics_Accessor.getGuiRenderState
        for name in zf.namelist():
            if name.endswith(".class") and name not in TARGET_CLASSES:
                raw = zf.read(name)
                if b"Gui_Graphics_Accessor" in raw and b"getGuiRenderState" in raw:
                    print(f"ERROR: Unexpected caller of Gui_Graphics_Accessor.getGuiRenderState: {name}", file=sys.stderr)
                    return 2

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "PatchGnetumCompat", mode, str(io_dir), str(stub_consumer)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 0:
        if apply and "PATCHED" in proc.stdout and "ALREADY_PATCHED" not in proc.stdout:
            replacements: dict[str, bytes] = {}
            for target in TARGET_CLASSES:
                new_bytes = (io_dir / target).read_bytes()
                if new_bytes != orig_map[target]:
                    replacements[target] = new_bytes
            if replacements:
                rewrite_jar_clean(jar_path, replacements)
                print(f"PATCHED {jar_path.name}: {msg} ({len(replacements)} classes) sha256={sha256_file(jar_path)}")
                return 0
        print(f"OK {jar_path.name}: {msg}")
        return 0
    if not apply and proc.returncode == 1:
        print(f"UNPATCHED {jar_path.name}: {msg}")
        return 1
    print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
    return 2


def run_self_test(jar_path: Path, cp: str, java_exe: str, stub_consumer: Path, tmp: Path) -> int:
    work1 = tmp / "st1.jar"
    work2 = tmp / "st2.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)

    c0 = run_mode(work1, False, cp, java_exe, stub_consumer, tmp)
    if c0 != 1:
        print(f"SELF_TEST FAIL: expected unpatched exit 1, got {c0}", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_consumer, tmp) != 0:
        return 2
    if run_mode(work2, True, cp, java_exe, stub_consumer, tmp) != 0:
        return 2
    sha1 = sha256_file(work1)
    sha2 = sha256_file(work2)
    if sha1 != sha2:
        print(f"SELF_TEST FAIL: non-deterministic output {sha1} != {sha2}", file=sys.stderr)
        return 2
    if run_mode(work1, False, cp, java_exe, stub_consumer, tmp) != 0:
        print("SELF_TEST FAIL: check after apply != 0", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_consumer, tmp) != 0:
        return 2
    if sha256_file(work1) != sha1:
        print("SELF_TEST FAIL: non-idempotent second apply", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as old, zipfile.ZipFile(work1, "r") as new:
        old_names = [n for n in old.namelist() if not is_signature_entry(n)]
        if old_names != new.namelist():
            print("SELF_TEST FAIL: unexpected entry list diff", file=sys.stderr)
            return 2
        for n in old_names:
            if n not in TARGET_CLASSES and old.read(n) != new.read(n):
                print(f"SELF_TEST FAIL: unrelated entry modified: {n}", file=sys.stderr)
                return 2
    print(f"SELF_TEST PASS: NEG=True DET=True IDEM=True DISJOINT_MIXINS_JSON=True sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run NEG/apply/DET/IDEM/check on temp copies")
    parser.add_argument("target", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_gnetum_compat_") as td:
            tmp = Path(td)
            cp, java_exe, stub_consumer = compile_tools(tmp, args.asm_dir)
            if args.self_test:
                return run_self_test(jar_path, cp, java_exe, stub_consumer, tmp)
            return run_mode(jar_path, args.apply, cp, java_exe, stub_consumer, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
