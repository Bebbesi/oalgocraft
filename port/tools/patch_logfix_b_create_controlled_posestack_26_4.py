#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + NBT patcher for Create-Suite-26.4.jar.

Fixes two verified issues:
  1. DRK-06 (P2): `ControlledContraptionEntity` triggers
     `Lithium Class Analysis Error: NoClassDefFoundError: com/mojang/blaze3d/vertex/PoseStack`
     on dedicated server because NeoForge 26.4 does not strip `@OnlyIn(Dist.CLIENT)`
     methods at runtime, and `Class.getDeclaredMethod(...)` resolves every method's
     descriptor parameter types.
     No external mod in the pack references `applyLocalTransforms` — only 6 classes
     inside `Create-Suite-26.4.jar` (`AbstractContraptionEntity`,
     `ControlledContraptionEntity`, `OrientedContraptionEntity`,
     `GantryContraptionEntity`, `ContraptionMatrices`, `ContraptionVisual`).
     Changes `applyLocalTransforms`'s descriptor from
     `(Lcom/mojang/blaze3d/vertex/PoseStack;F)V` to `(Ljava/lang/Object;F)V` across
     all 6 classes (adding a `CHECKCAST PoseStack` at method entry on the two
     implementations that use it; `getDeclaredMethods0` never resolves method-body
     bytecode types).
  2. KAY-02 (partial): Converts the 2 legacy `{X,Y,Z}` compound `LastKnownPos`
     fields in `data/create/structure/gametest/fluids/spouting.nbt` to MC 26.4
     `TAG_Int_Array` `[I;x,y,z]` (matching `NBTHelper.readBlockPos` / `BlockPos.CODEC`).
     (Worldgen `LastKnownPos` NBTs live in `Worldgen-Suite-26.4.jar`, handled by Batch C.)

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP/gzip
entries, and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
import gzip
import io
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Create-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/simibubi/create/content/contraptions/AbstractContraptionEntity.class",
    "com/simibubi/create/content/contraptions/ControlledContraptionEntity.class",
    "com/simibubi/create/content/contraptions/OrientedContraptionEntity.class",
    "com/simibubi/create/content/contraptions/gantry/GantryContraptionEntity.class",
    "com/simibubi/create/content/contraptions/render/ContraptionMatrices.class",
    "com/simibubi/create/content/contraptions/render/ContraptionVisual.class",
)
TARGET_NBT = "data/create/structure/gametest/fluids/spouting.nbt"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchCreateContraptionPoseStack {
    static final String MARKER = "oalgo$ContraptionPoseStackErasure";
    static final String METHOD = "applyLocalTransforms";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String OLD_DESC = "(L" + POSE_STACK + ";F)V";
    static final String NEW_DESC = "(Ljava/lang/Object;F)V";

    static final String[] DECL_CLASSES = {
        "com/simibubi/create/content/contraptions/AbstractContraptionEntity",
        "com/simibubi/create/content/contraptions/ControlledContraptionEntity",
        "com/simibubi/create/content/contraptions/OrientedContraptionEntity",
        "com/simibubi/create/content/contraptions/gantry/GantryContraptionEntity",
    };
    static final String[] CALL_CLASSES = {
        "com/simibubi/create/content/contraptions/render/ContraptionMatrices",
        "com/simibubi/create/content/contraptions/render/ContraptionVisual",
    };
    static final String[] TARGETS = {
        DECL_CLASSES[0] + ".class",
        DECL_CLASSES[1] + ".class",
        DECL_CLASSES[2] + ".class",
        DECL_CLASSES[3] + ".class",
        CALL_CLASSES[0] + ".class",
        CALL_CLASSES[1] + ".class",
    };

    static boolean isDeclClass(String rel) {
        for (String c : DECL_CLASSES) {
            if ((c + ".class").equals(rel)) return true;
        }
        return false;
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean checkPatched(String rel, ClassNode cn) {
        if (!hasMarker(cn)) return false;
        if (isDeclClass(rel)) {
            boolean foundNew = false;
            for (MethodNode mn : cn.methods) {
                if (METHOD.equals(mn.name)) {
                    if (OLD_DESC.equals(mn.desc)) return false;
                    if (NEW_DESC.equals(mn.desc)) foundNew = true;
                }
            }
            return foundNew;
        }
        boolean foundNew = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && METHOD.equals(mi.name)) {
                    if (OLD_DESC.equals(mi.desc)) return false;
                    if (NEW_DESC.equals(mi.desc)) foundNew = true;
                }
            }
        }
        return foundNew;
    }

    static byte[] patchClass(String rel, byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) {
            if (!checkPatched(rel, cn)) {
                throw new IllegalStateException("Marker present but bytecode inconsistent in " + rel);
            }
            return null;
        }

        if (isDeclClass(rel)) {
            int count = 0;
            for (MethodNode mn : cn.methods) {
                if (METHOD.equals(mn.name) && OLD_DESC.equals(mn.desc)) {
                    mn.desc = NEW_DESC;
                    if ((mn.access & Opcodes.ACC_ABSTRACT) == 0 && mn.instructions != null) {
                        boolean isEmptyReturn = true;
                        for (AbstractInsnNode n : mn.instructions.toArray()) {
                            if (n.getOpcode() >= 0 && n.getOpcode() != Opcodes.RETURN) {
                                isEmptyReturn = false;
                                break;
                            }
                        }
                        if (!isEmptyReturn) {
                            InsnList prefix = new InsnList();
                            prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            prefix.add(new TypeInsnNode(Opcodes.CHECKCAST, POSE_STACK));
                            prefix.add(new VarInsnNode(Opcodes.ASTORE, 1));
                            mn.instructions.insert(prefix);
                            if (mn.maxStack < 1) mn.maxStack = 1;
                        }
                        // Ensure local variable metadata matches new slot-1 descriptor if present
                        if (mn.localVariables != null) {
                            for (LocalVariableNode lv : mn.localVariables) {
                                if (lv.index == 1 && ("L" + POSE_STACK + ";").equals(lv.desc)) {
                                    lv.desc = "Ljava/lang/Object;";
                                }
                            }
                        }
                    }
                    count++;
                }
            }
            if (count != 1) {
                throw new IllegalStateException("Expected 1 applyLocalTransforms(PoseStack,F) in " + rel + ", got " + count);
            }
        } else {
            int count = 0;
            for (MethodNode mn : cn.methods) {
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && METHOD.equals(mi.name) && OLD_DESC.equals(mi.desc)) {
                        mi.desc = NEW_DESC;
                        count++;
                    }
                }
            }
            if (count != 1) {
                throw new IllegalStateException("Expected 1 call to applyLocalTransforms(PoseStack,F) in " + rel + ", got " + count);
            }
        }

        addMarker(cn);
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, rel);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        if ("check".equals(mode)) {
            int ok = 0;
            for (String rel : TARGETS) {
                Path p = inDir.resolve(rel);
                if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
                ClassNode cn = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
                if (checkPatched(rel, cn)) ok++;
            }
            if (ok == TARGETS.length) {
                System.out.println("CHECK_OK " + ok + "/" + TARGETS.length);
            } else {
                System.out.println("CHECK_PENDING " + ok + "/" + TARGETS.length);
                System.exit(1);
            }
            return;
        }
        int modified = 0;
        for (String rel : TARGETS) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
            byte[] out = patchClass(rel, Files.readAllBytes(p));
            if (out != null) {
                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, out);
                modified++;
            }
        }
        System.out.println("PATCHED=" + modified);
    }
}
"""


# ---- Minimal deterministic NBT reader/writer for spouting.nbt ----
def _read_nbt(data: bytes) -> tuple[str, dict]:
    pos = [0]

    def u8() -> int:
        v = data[pos[0]]
        pos[0] += 1
        return v

    def i16() -> int:
        v = struct.unpack_from(">h", data, pos[0])[0]
        pos[0] += 2
        return v

    def i32() -> int:
        v = struct.unpack_from(">i", data, pos[0])[0]
        pos[0] += 4
        return v

    def i64() -> int:
        v = struct.unpack_from(">q", data, pos[0])[0]
        pos[0] += 8
        return v

    def f32() -> float:
        v = struct.unpack_from(">f", data, pos[0])[0]
        pos[0] += 4
        return v

    def f64() -> float:
        v = struct.unpack_from(">d", data, pos[0])[0]
        pos[0] += 8
        return v

    def s() -> str:
        ln = struct.unpack_from(">H", data, pos[0])[0]
        pos[0] += 2
        val = data[pos[0] : pos[0] + ln].decode("utf-8")
        pos[0] += ln
        return val

    def read_payload(tag: int):
        if tag == 1:
            v = struct.unpack_from(">b", data, pos[0])[0]
            pos[0] += 1
            return (1, v)
        if tag == 2:
            return (2, i16())
        if tag == 3:
            return (3, i32())
        if tag == 4:
            return (4, i64())
        if tag == 5:
            return (5, f32())
        if tag == 6:
            return (6, f64())
        if tag == 7:
            ln = i32()
            raw = data[pos[0] : pos[0] + ln]
            pos[0] += ln
            return (7, raw)
        if tag == 8:
            return (8, s())
        if tag == 9:
            et = u8()
            ln = i32()
            return (9, (et, [read_payload(et) for _ in range(ln)]))
        if tag == 10:
            items: list[tuple[str, tuple]] = []
            while True:
                ct = u8()
                if ct == 0:
                    break
                name = s()
                items.append((name, read_payload(ct)))
            return (10, items)
        if tag == 11:
            ln = i32()
            vals = list(struct.unpack_from(f">{ln}i", data, pos[0]))
            pos[0] += 4 * ln
            return (11, vals)
        if tag == 12:
            ln = i32()
            vals = list(struct.unpack_from(f">{ln}q", data, pos[0]))
            pos[0] += 8 * ln
            return (12, vals)
        raise ValueError(f"Unsupported NBT tag {tag}")

    root_tag = u8()
    if root_tag != 10:
        raise ValueError(f"Expected root TAG_Compound, got {root_tag}")
    root_name = s()
    return root_name, read_payload(10)


def _write_nbt(root_name: str, root_val: tuple) -> bytes:
    buf = bytearray()

    def w_str(val: str) -> None:
        enc = val.encode("utf-8")
        buf.extend(struct.pack(">H", len(enc)))
        buf.extend(enc)

    def w_payload(tag: int, val) -> None:
        if tag == 1:
            buf.extend(struct.pack(">b", val))
        elif tag == 2:
            buf.extend(struct.pack(">h", val))
        elif tag == 3:
            buf.extend(struct.pack(">i", val))
        elif tag == 4:
            buf.extend(struct.pack(">q", val))
        elif tag == 5:
            buf.extend(struct.pack(">f", val))
        elif tag == 6:
            buf.extend(struct.pack(">d", val))
        elif tag == 7:
            buf.extend(struct.pack(">i", len(val)))
            buf.extend(val)
        elif tag == 8:
            w_str(val)
        elif tag == 9:
            et, elems = val
            buf.append(et)
            buf.extend(struct.pack(">i", len(elems)))
            for t, v in elems:
                assert t == et
                w_payload(et, v)
        elif tag == 10:
            for name, (ct, cv) in val:
                buf.append(ct)
                w_str(name)
                w_payload(ct, cv)
            buf.append(0)
        elif tag == 11:
            buf.extend(struct.pack(">i", len(val)))
            for x in val:
                buf.extend(struct.pack(">i", x))
        elif tag == 12:
            buf.extend(struct.pack(">i", len(val)))
            for x in val:
                buf.extend(struct.pack(">q", x))
        else:
            raise ValueError(f"Unsupported NBT tag {tag}")

    buf.append(10)
    w_str(root_name)
    w_payload(10, root_val[1])
    return bytes(buf)


def _convert_compound_pos(node: tuple) -> tuple[tuple, int]:
    tag, val = node
    if tag == 9:
        et, elems = val
        changed = 0
        new_elems = []
        for elem in elems:
            ne, c = _convert_compound_pos(elem)
            new_elems.append(ne)
            changed += c
        return (9, (et, new_elems)), changed
    if tag == 10:
        changed = 0
        new_items = []
        for k, (ct, cv) in val:
            if k in ("LastKnownPos", "Controller") and ct == 10:
                coords = {ck: cv2 for ck, (ct2, cv2) in cv if ct2 == 3}
                if set(coords.keys()) == {"X", "Y", "Z"} and len(cv) == 3:
                    new_items.append((k, (11, [coords["X"], coords["Y"], coords["Z"]])))
                    changed += 1
                    continue
            nv, c = _convert_compound_pos((ct, cv))
            new_items.append((k, nv))
            changed += c
        return (10, new_items), changed
    return node, 0


def _gzip_deterministic(raw: bytes) -> bytes:
    bio = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", compresslevel=6, mtime=0, fileobj=bio) as gz:
        gz.write(raw)
    return bio.getvalue()


def _check_or_patch_nbt(raw_gz: bytes) -> tuple[bool, bytes | None, int]:
    dec = gzip.decompress(raw_gz) if raw_gz[:2] == b"\x1f\x8b" else raw_gz
    root_name, root_val = _read_nbt(dec)
    new_val, changed = _convert_compound_pos(root_val)
    if changed == 0:
        return True, None, 0
    return False, _gzip_deterministic(_write_nbt(root_name, new_val)), changed


def _run_java_helper(
    mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None = None
) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchCreateContraptionPoseStack.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchCreateContraptionPoseStack", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> bytes:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class {rel} in {jar_path}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))
        if TARGET_NBT not in names:
            raise RuntimeError(f"Missing target NBT {TARGET_NBT} in {jar_path}")
        return zf.read(TARGET_NBT)


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if zi.filename in seen or is_signature_entry(zi.filename):
                    continue
                seen.add(zi.filename)
                if zi.filename in replacements:
                    data = replacements[zi.filename]
                    dt = FIXED_ZIP_TIME
                    ctype = zipfile.ZIP_DEFLATED
                else:
                    data = zin.read(zi.filename)
                    dt = zi.date_time
                    ctype = zi.compress_type
                out_zi = zipfile.ZipInfo(zi.filename, date_time=dt)
                out_zi.compress_type = zipfile.ZIP_STORED if zi.is_dir() else ctype
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b""
                zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="create_posestack_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        nbt_raw = _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        nbt_ok, _, nbt_pending = _check_or_patch_nbt(nbt_raw)
        msg = f"{(res.stdout + res.stderr).strip()} nbt_ok={nbt_ok} nbt_pending={nbt_pending}"
        return (res.returncode == 0 and nbt_ok), msg


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="create_posestack_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        nbt_raw = _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        nbt_ok, nbt_new, nbt_changed = _check_or_patch_nbt(nbt_raw)
        if not nbt_ok and nbt_new is not None:
            replacements[TARGET_NBT] = nbt_new
        if not replacements:
            return "ALREADY_PATCHED", f"{msg} nbt_changed=0"
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"entries={len(replacements)} {msg} nbt_changed={nbt_changed}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="create_posestack_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM jars")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar, args.asm_dir)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar, args.asm_dir)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
