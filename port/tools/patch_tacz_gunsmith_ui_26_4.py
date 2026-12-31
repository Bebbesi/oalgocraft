#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TaCZ-Suite-26.4.jar (GunSmithTableScreen HUD flicker).

Fixes translucent-backdrop HUD strobing behind `GunSmithTableScreen` and `GunRefitScreen`
under Gnetum multi-pass HUD caching (`numberOfPasses = 2`, `screenMaxFps = 20`):

Root cause:
  `com/tacz/guns/client/event/PreventsHotbarEvent.onRenderHotbarEvent` listens to
  `RenderHudEvent$Pre`. Gnetum's `Gui_Layer_Manager_Mixin.gnetum$render$pre` wraps
  `NeoForge.EVENT_BUS.post(RenderHudEvent$Pre)` and only invokes listeners whose mod pass
  matches `Gnetum.pass`, so `PreventsHotbarEvent` cancels HUD rendering only on TaCZ's
  assigned pass. On the alternate pass, other mods' HUD layers render into Gnetum's
  framebuffer and swap right behind `GunSmithTableScreen`'s 75-81% translucent backdrop
  (`0xC0101010..0xD0101010`), causing strobing every pass cycle.

Fix:
  Retarget `PreventsHotbarEvent.onRenderHotbarEvent` from `RenderHudEvent$Pre` to
  `RenderHudLayerEvent$Pre`, which Gnetum's `gnetum$renderInner` posts directly to
  `NeoForge.EVENT_BUS.post(...)` without per-mod pass filtering:
    - Descriptor: `(Lnet/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre;)V`
    - Both `setCanceled(Z)V` call sites -> `INVOKEINTERFACE net/neoforged/bus/api/ICancellableEvent.setCanceled (Z)V`
      (`RenderHudLayerEvent$Pre` inherits default `setCanceled` from `ICancellableEvent`)
    - Update `LocalVariableTable` descriptor and `InnerClasses` entry
    - Keep `@SubscribeEvent`, `@EventBusSubscriber(value = Dist.CLIENT, modid = "tacz")`,
      and existing relative `StackMapTable` frames (`F_APPEND [Screen]`, `F_SAME`) intact
    - Add synthetic marker `oalgo$taczGunsmithHudLayerCancel`

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` / `EXPAND_FRAMES`).
  - Verifies `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`, and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`, strips
    `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_tacz_gunsmith_ui_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_gunsmith_ui_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_gunsmith_ui_26_4.py --self-test [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR = "TaCZ-Suite-26.4.jar"
TARGET_CLASS = "com/tacz/guns/client/event/PreventsHotbarEvent.class"
MARKER_FIELD = "oalgo$taczGunsmithHudLayerCancel"
MARKER_BYTES = MARKER_FIELD.encode("ascii")

OLD_EVT_INTERNAL = b"net/neoforged/neoforge/client/event/RenderHudEvent$Pre"
NEW_EVT_DESC = b"(Lnet/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre;)V"
ICANCELLABLE = b"net/neoforged/bus/api/ICancellableEvent"

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTaczGunsmithUi {
    static final String METHOD_NAME = "onRenderHotbarEvent";
    static final String OLD_OUTER = "net/neoforged/neoforge/client/event/RenderHudEvent";
    static final String OLD_EVT = OLD_OUTER + "$Pre";
    static final String OLD_EVT_DESC = "L" + OLD_EVT + ";";
    static final String OLD_METHOD_DESC = "(" + OLD_EVT_DESC + ")V";

    static final String NEW_OUTER = "net/neoforged/neoforge/client/event/RenderHudLayerEvent";
    static final String NEW_EVT = NEW_OUTER + "$Pre";
    static final String NEW_EVT_DESC = "L" + NEW_EVT + ";";
    static final String NEW_METHOD_DESC = "(" + NEW_EVT_DESC + ")V";

    static final String ICANCELLABLE = "net/neoforged/bus/api/ICancellableEvent";
    static final String MARKER_FIELD = "oalgo$taczGunsmithHudLayerCancel";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    static boolean isSetCanceled(AbstractInsnNode n, String owner, int opcode) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && owner.equals(mi.owner)
                && "setCanceled".equals(mi.name)
                && "(Z)V".equals(mi.desc);
    }

    static int countSetCanceled(MethodNode m, String owner, int opcode) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isSetCanceled(n, owner, opcode)) {
                count++;
            }
        }
        return count;
    }

    static void verify(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69: " + major);
        }
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode vn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(vn, 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + vn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + vn.name + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e
                );
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Expected <in.class> <out.class>");
        }
        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: flags = 0 (preserve existing compressed frames)
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (METHOD_NAME.equals(m.name)) {
                if (target != null) {
                    throw new IllegalStateException("Duplicate method " + cn.name + "." + METHOD_NAME);
                }
                target = m;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + METHOD_NAME);
        }

        boolean hasMarker = hasField(cn, MARKER_FIELD);
        boolean isNewDesc = NEW_METHOD_DESC.equals(target.desc);
        if (hasMarker && isNewDesc) {
            int newCalls = countSetCanceled(target, ICANCELLABLE, Opcodes.INVOKEINTERFACE);
            int oldCalls = countSetCanceled(target, OLD_EVT, Opcodes.INVOKEVIRTUAL);
            if (newCalls == 2 && oldCalls == 0) {
                System.out.println("ALREADY_PATCHED " + cn.name);
                System.exit(10);
            }
            throw new IllegalStateException(
                "Inconsistent patched state in " + cn.name + ": newCalls=" + newCalls + " oldCalls=" + oldCalls
            );
        }
        if (hasMarker != isNewDesc) {
            throw new IllegalStateException(
                "Inconsistent patch state in " + cn.name + ": hasMarker=" + hasMarker + " desc=" + target.desc
            );
        }
        if (!OLD_METHOD_DESC.equals(target.desc)) {
            throw new IllegalStateException("Unexpected descriptor on " + METHOD_NAME + ": " + target.desc);
        }
        if (target.signature != null) {
            throw new IllegalStateException("Unexpected generic signature on " + METHOD_NAME + ": " + target.signature);
        }

        int replaced = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isSetCanceled(n, OLD_EVT, Opcodes.INVOKEVIRTUAL)) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.setOpcode(Opcodes.INVOKEINTERFACE);
                mi.owner = ICANCELLABLE;
                mi.itf = true;
                replaced++;
            } else if (n instanceof MethodInsnNode mi && OLD_EVT.equals(mi.owner)) {
                throw new IllegalStateException("Unexpected call to " + mi.owner + "." + mi.name + mi.desc);
            } else if (n instanceof TypeInsnNode ti && OLD_EVT.equals(ti.desc)) {
                throw new IllegalStateException("Unexpected TypeInsnNode referencing " + OLD_EVT);
            }
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 setCanceled calls on " + OLD_EVT + ", found " + replaced);
        }

        target.desc = NEW_METHOD_DESC;

        if (target.localVariables != null) {
            for (LocalVariableNode lv : target.localVariables) {
                if (OLD_EVT_DESC.equals(lv.desc)) {
                    lv.desc = NEW_EVT_DESC;
                }
            }
        }

        if (cn.innerClasses == null) {
            cn.innerClasses = new ArrayList<>();
        }
        boolean foundInner = false;
        boolean hasNewInner = false;
        for (InnerClassNode ic : cn.innerClasses) {
            if (OLD_EVT.equals(ic.name)) {
                ic.name = NEW_EVT;
                ic.outerName = NEW_OUTER;
                ic.innerName = "Pre";
                foundInner = true;
                hasNewInner = true;
            } else if (NEW_EVT.equals(ic.name)) {
                hasNewInner = true;
            }
        }
        if (!foundInner && !hasNewInner) {
            cn.innerClasses.add(new InnerClassNode(
                NEW_EVT, NEW_OUTER, "Pre", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC
            ));
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER_FIELD, "Z", null, Integer.valueOf(1)
        ));

        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES).
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verify(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + cn.name + " " + raw.length + "->" + outBytes.length);
    }
}
"""


def _is_jij_entry(name: str) -> bool:
    low = name.lower()
    return (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar")


def _resolve_asm_cp(asm_dir: str | None) -> str:
    env_cp = os.environ.get("ASM_CP", "")
    if asm_dir is None and env_cp:
        return env_cp
    return find_asm_classpath(asm_dir)


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path | None:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
        return target
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    return None


def _parse_class_check_state(data: bytes) -> tuple[bool, bool, int, int]:
    """Parse JVM classfile structure (fields, methods, Code invoke ops) without spawning a JVM.

    Returns (has_marker, is_new_desc, new_set_canceled_count, old_set_canceled_count).
    Ignoring inert constant-pool entries left by `ClassWriter(cr, COMPUTE_MAXS)`.
    """
    pos = 8
    cp_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2
    cp: list[object] = [None] * cp_count
    idx = 1
    while idx < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:  # Utf8
            ln = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            cp[idx] = data[pos : pos + ln]
            pos += ln
        elif tag in (3, 4, 9, 10, 11, 12, 17, 18):
            if tag in (9, 10, 11, 12):
                cp[idx] = (tag, *struct.unpack_from(">HH", data, pos))
            pos += 4
        elif tag in (5, 6):
            pos += 8
            idx += 1
        elif tag in (7, 8, 16, 19, 20):
            if tag == 7:
                cp[idx] = (tag, struct.unpack_from(">H", data, pos)[0])
            pos += 2
        elif tag == 15:
            pos += 3
        else:
            raise ValueError(f"Unsupported constant pool tag {tag} at index {idx}")
        idx += 1

    def utf8(cp_idx: int) -> bytes:
        val = cp[cp_idx]
        return val if isinstance(val, bytes) else b""

    def class_name(cp_idx: int) -> bytes:
        val = cp[cp_idx]
        if isinstance(val, tuple) and val[0] == 7:
            return utf8(val[1])
        return b""

    def ref_triple(cp_idx: int) -> tuple[int, bytes, bytes, bytes] | None:
        val = cp[cp_idx]
        if not (isinstance(val, tuple) and val[0] in (9, 10, 11)):
            return None
        tag, cls_i, nat_i = val
        nat = cp[nat_i]
        if not (isinstance(nat, tuple) and nat[0] == 12):
            return None
        return (tag, class_name(cls_i), utf8(nat[1]), utf8(nat[2]))

    pos += 6  # access_flags, this_class, super_class
    iface_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2 + 2 * iface_count

    has_marker = False
    field_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2
    for _ in range(field_count):
        _facc, name_i, desc_i, ac = struct.unpack_from(">HHHH", data, pos)
        pos += 8
        if utf8(name_i) == MARKER_BYTES and utf8(desc_i) == b"Z":
            has_marker = True
        for _ in range(ac):
            _an_i, alen = struct.unpack_from(">HI", data, pos)
            pos += 6 + alen

    is_new_desc = False
    new_calls = 0
    old_calls = 0
    method_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2
    for _ in range(method_count):
        _macc, name_i, desc_i, ac = struct.unpack_from(">HHHH", data, pos)
        pos += 8
        is_target = utf8(name_i) == b"onRenderHotbarEvent"
        if is_target:
            is_new_desc = utf8(desc_i) == NEW_EVT_DESC
        for _ in range(ac):
            an_i, alen = struct.unpack_from(">HI", data, pos)
            attr_start = pos + 6
            pos = attr_start + alen
            if is_target and utf8(an_i) == b"Code":
                code_len = struct.unpack_from(">I", data, attr_start + 4)[0]
                code_start = attr_start + 8
                code = data[code_start : code_start + code_len]
                # Scan exact invokevirtual (0xB6) / invokeinterface (0xB9) targets matching setCanceled.
                # For safety on variable-length ops, walk sequentially from code_start.
                pc = 0
                while pc < code_len:
                    op = code[pc]
                    if op in (0xB6, 0xB7, 0xB8, 0xB2, 0xB3, 0xB4, 0xB5, 0xBB, 0xBD, 0xC0, 0xC1, 0x13, 0x14, 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E, 0x9F, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xC6, 0xC7):
                        if op == 0xB6:
                            ref = ref_triple(struct.unpack_from(">H", code, pc + 1)[0])
                            if ref == (10, OLD_EVT_INTERNAL, b"setCanceled", b"(Z)V"):
                                old_calls += 1
                        pc += 3
                    elif op == 0xB9:
                        ref = ref_triple(struct.unpack_from(">H", code, pc + 1)[0])
                        if ref == (11, ICANCELLABLE, b"setCanceled", b"(Z)V"):
                            new_calls += 1
                        pc += 5
                    elif op == 0xBA:
                        pc += 5
                    elif op in (0xC8, 0xC9):
                        pc += 5
                    elif op in (0x10, 0x12, 0x15, 0x16, 0x17, 0x18, 0x19, 0x36, 0x37, 0x38, 0x39, 0x3A, 0xA9, 0xBC):
                        pc += 2
                    elif op == 0x84:
                        pc += 3
                    elif op == 0xC5:
                        pc += 4
                    elif op == 0xAA:  # tableswitch
                        pad = (4 - ((pc + 1) % 4)) % 4
                        low, high = struct.unpack_from(">ii", code, pc + 1 + pad + 4)
                        pc += 1 + pad + 12 + 4 * (high - low + 1)
                    elif op == 0xAB:  # lookupswitch
                        pad = (4 - ((pc + 1) % 4)) % 4
                        npairs = struct.unpack_from(">i", code, pc + 1 + pad + 4)[0]
                        pc += 1 + pad + 8 + 8 * npairs
                    elif op == 0xC4:  # wide
                        pc += 6 if code[pc + 1] == 0x84 else 4
                    else:
                        pc += 1

    return (has_marker, is_new_desc, new_calls, old_calls)


def _class_is_patched(data: bytes) -> bool:
    has_marker, is_new_desc, new_calls, old_calls = _parse_class_check_state(data)
    return has_marker and is_new_desc and new_calls == 2 and old_calls == 0


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise FileNotFoundError(f"Missing {TARGET_CLASS} in {jar_path}")
        return _class_is_patched(zf.read(TARGET_CLASS))


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                oi = zipfile.ZipInfo(name, date_time=info.date_time)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = info.extra
                oi.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jij_entry(name))
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(oi, data)
        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            out_names = zchk.namelist()
            if len(out_names) != len(set(out_names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    if check_jar(jar_path):
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = _resolve_asm_cp(asm_dir)

    with tempfile.TemporaryDirectory(prefix="patch_tacz_gunsmith_ui_") as td:
        tdir = Path(td)
        src = tdir / "PatchTaczGunsmithUi.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")

        cp = f"{tdir}{os.pathsep}{asm_cp}"
        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_CLASS not in zin.namelist():
                raise FileNotFoundError(f"Missing {TARGET_CLASS} in {jar_path}")
            raw_cls = zin.read(TARGET_CLASS)

        cls_in = tdir / "in.class"
        cls_out = tdir / "out.class"
        cls_in.write_bytes(raw_cls)

        r = subprocess.run(
            [java, "-XX:AOTMode=off", "-cp", cp, "PatchTaczGunsmithUi", str(cls_in), str(cls_out)],
            capture_output=True,
            text=True,
        )
        if r.returncode == 10:
            print(r.stdout.strip())
            return 0
        if r.returncode != 0:
            raise RuntimeError(f"ASM patch failed for {TARGET_CLASS}:\n{r.stdout}\n{r.stderr}")
        print(r.stdout.strip())
        new_cls = cls_out.read_bytes()

    _rewrite_jar(jar_path, {TARGET_CLASS: new_cls})
    print(f"APPLIED: {jar_path} (classes=1)")
    return 0


def self_test(asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = _resolve_asm_cp(asm_dir)

    gen_src = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
public final class GenSynthPreventsHotbar {
    static final String CLS = "com/tacz/guns/client/event/PreventsHotbarEvent";
    static final String OLD_OUTER = "net/neoforged/neoforge/client/event/RenderHudEvent";
    static final String OLD_EVT = OLD_OUTER + "$Pre";
    static final String SCREEN = "net/minecraft/client/gui/screens/Screen";

    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_SUPER, CLS, null, "java/lang/Object", null);
        cw.visitInnerClass(OLD_EVT, OLD_OUTER, "Pre", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC);

        AnnotationVisitor cAnn = cw.visitAnnotation("Lnet/neoforged/fml/common/EventBusSubscriber;", true);
        AnnotationVisitor valArr = cAnn.visitArray("value");
        valArr.visitEnum(null, "Lnet/neoforged/api/distmarker/Dist;", "CLIENT");
        valArr.visitEnd();
        cAnn.visit("modid", "tacz");
        cAnn.visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        MethodVisitor mv = cw.visitMethod(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "onRenderHotbarEvent",
            "(L" + OLD_EVT + ";)V",
            null,
            null
        );
        mv.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true).visitEnd();
        mv.visitCode();
        Label lStart = new Label();
        Label lLocal = new Label();
        Label lSecond = new Label();
        Label lEnd = new Label();
        mv.visitLabel(lStart);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false);
        mv.visitFieldInsn(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gui",
                "Lnet/minecraft/client/gui/Gui;");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/Gui", "screen",
                "()L" + SCREEN + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitLabel(lLocal);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, "com/tacz/guns/client/gui/GunSmithTableScreen");
        mv.visitJumpInsn(Opcodes.IFEQ, lSecond);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, OLD_EVT, "setCanceled", "(Z)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLabel(lSecond);
        mv.visitFrame(Opcodes.F_APPEND, 1, new Object[] { SCREEN }, 0, null);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, "com/tacz/guns/client/gui/GunRefitScreen");
        mv.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, OLD_EVT, "setCanceled", "(Z)V", false);
        mv.visitLabel(lEnd);
        mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLocalVariable("event", "L" + OLD_EVT + ";", null, lStart, lEnd, 0);
        mv.visitLocalVariable("screen", "L" + SCREEN + ";", null, lLocal, lEnd, 1);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        Files.write(Path.of(args[0]), cw.toByteArray());
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="tacz_gunsmith_ui_selftest_") as td:
        tdir = Path(td)
        (tdir / "GenSynthPreventsHotbar.java").write_text(gen_src, encoding="utf-8")
        c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tdir), str(tdir / "GenSynthPreventsHotbar.java")],
            capture_output=True, text=True,
        )
        assert c.returncode == 0, f"javac synth failed:\n{c.stdout}\n{c.stderr}"
        cp = f"{tdir}{os.pathsep}{asm_cp}"

        out_cls = tdir / "synth.class"
        g = subprocess.run(
            [java, "-XX:AOTMode=off", "-cp", cp, "GenSynthPreventsHotbar", str(out_cls)],
            capture_output=True, text=True,
        )
        assert g.returncode == 0, f"synth gen failed:\n{g.stdout}\n{g.stderr}"
        synth_bytes = out_cls.read_bytes()

        def make_jar(p: Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr(zipfile.ZipInfo(TARGET_CLASS, date_time=(2026, 1, 1, 0, 0, 0)), synth_bytes)
                jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=(2026, 1, 1, 0, 0, 0))
                jij.compress_type = zipfile.ZIP_STORED
                z.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
                sig = zipfile.ZipInfo("META-INF/DUMMY.SF", date_time=(2026, 1, 1, 0, 0, 0))
                z.writestr(sig, b"Signature-Version: 1.0\n")

        j1 = tdir / "a.jar"
        j2 = tdir / "b.jar"
        make_jar(j1)
        make_jar(j2)

        assert not check_jar(j1), "unpatched jar must report pending"
        assert apply_jar(j1, asm_dir) == 0, "apply failed"
        assert check_jar(j1), "patched jar must report patched"
        h1 = hashlib.sha256(j1.read_bytes()).hexdigest()

        assert apply_jar(j1, asm_dir) == 0, "idempotent apply failed"
        assert hashlib.sha256(j1.read_bytes()).hexdigest() == h1, "patch must be idempotent"

        assert apply_jar(j2, asm_dir) == 0, "second apply failed"
        assert hashlib.sha256(j2.read_bytes()).hexdigest() == h1, "patch must be deterministic"

        with zipfile.ZipFile(j1, "r") as z:
            names = z.namelist()
            assert "META-INF/DUMMY.SF" not in names, "signature file must be stripped"
            assert z.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED, "JiJ must be ZIP_STORED"
            patched_bytes = z.read(TARGET_CLASS)
            has_marker, is_new_desc, new_calls, old_calls = _parse_class_check_state(patched_bytes)
            assert has_marker, "marker field must be present"
            assert is_new_desc, "new RenderHudLayerEvent$Pre desc must be present"
            assert new_calls == 2 and old_calls == 0, (
                f"expected 2 ICancellableEvent.setCanceled and 0 old calls, got {new_calls}/{old_calls}"
            )

        # Negative test: structurally valid class with marker field but old descriptor must fail closed.
        j_bad2 = tdir / "bad2.jar"
        bad_gen_src = gen_src.replace(
            'cw.visitInnerClass(OLD_EVT, OLD_OUTER, "Pre", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC);',
            'cw.visitInnerClass(OLD_EVT, OLD_OUTER, "Pre", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC);\n'
            '        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, "oalgo$taczGunsmithHudLayerCancel", "Z", null, 1).visitEnd();'
        ).replace("GenSynthPreventsHotbar", "GenSynthPreventsHotbarBad")
        (tdir / "GenSynthPreventsHotbarBad.java").write_text(bad_gen_src, encoding="utf-8")
        c2 = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tdir), str(tdir / "GenSynthPreventsHotbarBad.java")],
            capture_output=True, text=True,
        )
        assert c2.returncode == 0, f"javac bad synth failed:\n{c2.stdout}\n{c2.stderr}"
        bad_cls = tdir / "synth_bad.class"
        g2 = subprocess.run(
            [java, "-XX:AOTMode=off", "-cp", cp, "GenSynthPreventsHotbarBad", str(bad_cls)],
            capture_output=True, text=True,
        )
        assert g2.returncode == 0, f"bad synth gen failed:\n{g2.stdout}\n{g2.stderr}"
        with zipfile.ZipFile(j_bad2, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(zipfile.ZipInfo(TARGET_CLASS, date_time=(2026, 1, 1, 0, 0, 0)), bad_cls.read_bytes())
        bad_rc2 = 0
        try:
            apply_jar(j_bad2, asm_dir)
        except RuntimeError:
            bad_rc2 = 2
        assert bad_rc2 == 2, "marker+old-desc state must fail closed"

    print(f"SELF_TEST_PASS IDEM=True DET=True SIG_STRIP=True JIJ_STORED=True NEG=rc2 sha256={h1}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Retarget TaCZ PreventsHotbarEvent to RenderHudLayerEvent$Pre to stop Gnetum HUD strobing behind GunSmithTableScreen."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    g.add_argument("--apply", action="store_true", help="Apply patch atomically")
    g.add_argument("--self-test", action="store_true", help="Run synthetic idempotency & determinism self-test")
    ap.add_argument("--mods", type=Path, default=None, help="Mods directory containing TaCZ-Suite-26.4.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Optional JAR or directory path")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test(args.asm_dir)

    jar_path = resolve_jar(args.target, args.mods)
    if jar_path is None or not jar_path.is_file():
        sys.stderr.write(f"Jar not found: {jar_path}\n")
        return 2
    try:
        if args.check:
            ok = check_jar(jar_path)
            print(("PATCHED: " if ok else "PENDING: ") + str(jar_path))
            return 0 if ok else 1
        return apply_jar(jar_path, args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
