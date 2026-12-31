#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TaCZ-Suite-26.4.jar (ballistic breaching vertex attrs).

Fixes MC 26.4 / NeoForge 26.4.0.32-beta / Iris render crash when firing TaCZ weapons,
rendering bullet decals, or rendering blood hit effects:
  java.lang.IllegalStateException: Missing elements in vertex:
    at com.mojang.blaze3d.vertex.BufferBuilder.endLastVertex(...)
    at com.victoriomods.taczballisticbreaching.ClientMuzzleSmokeRenderer.vertex(...)

Root cause:
  `TacticalRenderTypes.positionTexColorTranslucent(Identifier)` delegates to
  `RenderTypes.entityTranslucent(Identifier)`, whose pipeline uses `DefaultVertexFormat.ENTITY`
  (`[Position, Color, UV0, UV1/Overlay, UV2/Light, Normal]`; Iris extends `ENTITY` with
  auto-filled fields). Three renderers in `com/victoriomods/taczballisticbreaching/` call only
  `addVertex`, `setColor`, and `setUv`, omitting `setOverlay`, `setLight`, and `setNormal`:
    1. `ClientMuzzleSmokeRenderer`
    2. `BulletDecalManager`
    3. `ClientBloodHitFxHandler`
  (MC 26.4's `BufferBuilder.lambda$endLastVertex$0` masks `elementsToFill & i` instead of
  `& (1 << i)`, so missing only bits 3, 4, 6 prints a blank missing-elements list.)

Fix:
  Immediately after `INVOKEINTERFACE VertexConsumer.setUv(FF)VertexConsumer` (and before
  `POP; RETURN`) in each of the 3 `vertex(...)` methods, emit:
    GETSTATIC       net/minecraft/client/renderer/texture/OverlayTexture.NO_OVERLAY I
    INVOKEINTERFACE com/mojang/blaze3d/vertex/VertexConsumer.setOverlay(I)VertexConsumer
    LDC             15728880   (LightCoordsUtil.FULL_BRIGHT = 0x00F000F0)
    INVOKEINTERFACE com/mojang/blaze3d/vertex/VertexConsumer.setLight(I)VertexConsumer
    FCONST_0
    FCONST_1
    FCONST_0
    INVOKEINTERFACE com/mojang/blaze3d/vertex/VertexConsumer.setNormal(FFF)VertexConsumer
  Straight-line insertion matching `FlashbangGrenadeModelRenderer` call order (zero new locals,
  zero branches, zero `FrameNode` changes).

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` / `EXPAND_FRAMES`).
  - Verifies `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`, and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`, strips
    `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_tacz_muzzle_smoke_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_muzzle_smoke_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_muzzle_smoke_26_4.py --self-test [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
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
MARKER_FIELD = "oalgo$taczSmokeVertexAttrs"
MARKER_BYTES = MARKER_FIELD.encode("ascii")

TARGET_SPECS: tuple[tuple[str, str, str], ...] = (
    (
        "com/victoriomods/taczballisticbreaching/ClientMuzzleSmokeRenderer.class",
        "vertex",
        "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lorg/joml/Matrix4f;FFFLorg/joml/Vector3f;Lorg/joml/Vector3f;FFFFF)V",
    ),
    (
        "com/victoriomods/taczballisticbreaching/BulletDecalManager.class",
        "vertex",
        "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lorg/joml/Matrix4f;Lnet/minecraft/world/phys/Vec3;FFFFFF)V",
    ),
    (
        "com/victoriomods/taczballisticbreaching/ClientBloodHitFxHandler.class",
        "vertex",
        "(Lcom/mojang/blaze3d/vertex/VertexConsumer;Lorg/joml/Matrix4f;Lnet/minecraft/world/phys/Vec3;FFFFFF)V",
    ),
)
TARGET_CLASSES: tuple[str, ...] = tuple(spec[0] for spec in TARGET_SPECS)

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTaczMuzzleSmokeVertexAttrs {
    static final String VC = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String VC_DESC = "L" + VC + ";";
    static final String OVERLAY_TEX = "net/minecraft/client/renderer/texture/OverlayTexture";
    static final String MARKER_FIELD = "oalgo$taczSmokeVertexAttrs";
    static final int FULL_BRIGHT = 15728880; // LightCoordsUtil.FULL_BRIGHT (0x00F000F0)

    static boolean isVcCall(AbstractInsnNode n, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && VC.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc);
    }

    static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasAllTailAttrs(MethodNode m) {
        boolean hasOverlay = false;
        boolean hasLight = false;
        boolean hasNormal = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isVcCall(n, "setOverlay", "(I)" + VC_DESC)) {
                hasOverlay = true;
            } else if (isVcCall(n, "setLight", "(I)" + VC_DESC)) {
                hasLight = true;
            } else if (isVcCall(n, "setNormal", "(FFF)" + VC_DESC)) {
                hasNormal = true;
            }
        }
        return hasOverlay && hasLight && hasNormal;
    }

    static void verify(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69: " + major);
        }
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode vn = new ClassNode();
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
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException("Expected <in.class> <out.class> <methodName> <methodDesc>");
        }
        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);
        String methodName = args[2];
        String methodDesc = args[3];

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (methodName.equals(m.name) && methodDesc.equals(m.desc)) {
                if (target != null) {
                    throw new IllegalStateException("Duplicate target method " + cn.name + "." + methodName + methodDesc);
                }
                target = m;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + methodName + methodDesc);
        }

        boolean hasMarker = hasField(cn, MARKER_FIELD);
        boolean hasAttrs = hasAllTailAttrs(target);
        if (hasMarker && hasAttrs) {
            System.out.println("ALREADY_PATCHED " + cn.name);
            System.exit(10);
        }
        if (hasMarker != hasAttrs) {
            throw new IllegalStateException("Inconsistent patch state in " + cn.name + ": hasMarker=" + hasMarker + " hasAttrs=" + hasAttrs);
        }

        List<MethodInsnNode> sites = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isVcCall(n, "setUv", "(FF)" + VC_DESC)) {
                sites.add((MethodInsnNode) n);
            }
        }
        if (sites.size() != 1) {
            throw new IllegalStateException("Expected 1 setUv site in " + cn.name + "." + methodName + methodDesc + ", found " + sites.size());
        }

        MethodInsnNode setUv = sites.get(0);
        AbstractInsnNode after1 = nextRealInsn(setUv);
        AbstractInsnNode after2 = after1 != null ? nextRealInsn(after1) : null;
        if (after1 == null || after1.getOpcode() != Opcodes.POP
                || after2 == null || after2.getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException(
                "Unexpected tail after setUv in " + cn.name + "." + methodName + methodDesc
                + " (after1=" + (after1 == null ? "null" : after1.getOpcode())
                + ", after2=" + (after2 == null ? "null" : after2.getOpcode()) + ")"
            );
        }

        // Straight-line insert (no branches, no new locals): existing stack frames stay valid.
        InsnList extra = new InsnList();
        extra.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY_TEX, "NO_OVERLAY", "I"));
        extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setOverlay", "(I)" + VC_DESC, true));
        extra.add(new LdcInsnNode(Integer.valueOf(FULL_BRIGHT)));
        extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setLight", "(I)" + VC_DESC, true));
        extra.add(new InsnNode(Opcodes.FCONST_0));
        extra.add(new InsnNode(Opcodes.FCONST_1));
        extra.add(new InsnNode(Opcodes.FCONST_0));
        extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setNormal", "(FFF)" + VC_DESC, true));
        target.instructions.insert(setUv, extra);

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER_FIELD, "Z", null, Integer.valueOf(1)
        ));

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


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    return Path(TARGET_JAR)


def _class_is_patched(data: bytes) -> bool:
    return (
        MARKER_BYTES in data
        and b"setOverlay" in data
        and b"setLight" in data
        and b"setNormal" in data
        and b"OverlayTexture" in data
    )


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls_entry in TARGET_CLASSES:
            if cls_entry not in names:
                raise FileNotFoundError(f"Missing {cls_entry} in {jar_path}")
        return all(_class_is_patched(zf.read(cls_entry)) for cls_entry in TARGET_CLASSES)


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
    asm_cp = find_asm_classpath(asm_dir)

    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="patch_tacz_smoke_") as td:
        tdir = Path(td)
        src = tdir / "PatchTaczMuzzleSmokeVertexAttrs.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")

        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for idx, (cls_entry, method_name, method_desc) in enumerate(TARGET_SPECS):
                if cls_entry not in names:
                    raise FileNotFoundError(f"Missing {cls_entry} in {jar_path}")
                raw_cls = zin.read(cls_entry)
                cls_in = tdir / f"in_{idx}.class"
                cls_out = tdir / f"out_{idx}.class"
                cls_in.write_bytes(raw_cls)

                r = subprocess.run(
                    [java, "-XX:AOTMode=off", "-cp", cp, "PatchTaczMuzzleSmokeVertexAttrs",
                     str(cls_in), str(cls_out), method_name, method_desc],
                    capture_output=True,
                    text=True,
                )
                if r.returncode == 10:
                    print(r.stdout.strip())
                    continue
                if r.returncode != 0:
                    raise RuntimeError(f"ASM patch failed for {cls_entry}:\n{r.stdout}\n{r.stderr}")
                replacements[cls_entry] = cls_out.read_bytes()
                print(r.stdout.strip())

    if not replacements:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    _rewrite_jar(jar_path, replacements)
    print(f"APPLIED: {jar_path} (classes={len(replacements)})")
    return 0


def self_test(asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    gen_src = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
public final class GenSynthTaczSmoke {
    static final String VC = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String VC_DESC = "L" + VC + ";";

    static void emit(String outPath, String internalName, String methodDesc) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, internalName, null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "vertex", methodDesc, null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitInsn(Opcodes.FCONST_0);
        mv.visitInsn(Opcodes.FCONST_0);
        mv.visitInsn(Opcodes.FCONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, VC, "addVertex", "(Lorg/joml/Matrix4fc;FFF)" + VC_DESC, true);
        mv.visitInsn(Opcodes.FCONST_1);
        mv.visitInsn(Opcodes.FCONST_1);
        mv.visitInsn(Opcodes.FCONST_1);
        mv.visitInsn(Opcodes.FCONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, VC, "setColor", "(FFFF)" + VC_DESC, true);
        mv.visitInsn(Opcodes.FCONST_0);
        mv.visitInsn(Opcodes.FCONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, VC, "setUv", "(FF)" + VC_DESC, true);
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(Path.of(outPath), cw.toByteArray());
    }

    public static void main(String[] args) throws Exception {
        emit(args[0], args[1], args[2]);
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="tacz_smoke_selftest_") as td:
        tdir = Path(td)
        (tdir / "GenSynthTaczSmoke.java").write_text(gen_src, encoding="utf-8")
        c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tdir), str(tdir / "GenSynthTaczSmoke.java")],
            capture_output=True, text=True,
        )
        assert c.returncode == 0, f"javac synth failed:\n{c.stdout}\n{c.stderr}"
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"

        synth_entries: dict[str, bytes] = {}
        for idx, (cls_entry, _mname, mdesc) in enumerate(TARGET_SPECS):
            internal = cls_entry[:-len(".class")]
            out_cls = tdir / f"synth_{idx}.class"
            g = subprocess.run(
                [java, "-XX:AOTMode=off", "-cp", cp, "GenSynthTaczSmoke", str(out_cls), internal, mdesc],
                capture_output=True, text=True,
            )
            assert g.returncode == 0, f"synth gen failed:\n{g.stdout}\n{g.stderr}"
            synth_entries[cls_entry] = out_cls.read_bytes()

        def make_jar(p: Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as z:
                for name, raw in synth_entries.items():
                    z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), raw)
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
        h1_idem = hashlib.sha256(j1.read_bytes()).hexdigest()
        assert h1 == h1_idem, "patch must be idempotent"

        assert apply_jar(j2, asm_dir) == 0, "second apply failed"
        h2 = hashlib.sha256(j2.read_bytes()).hexdigest()
        assert h1 == h2, "patch must be deterministic"

        with zipfile.ZipFile(j1, "r") as z:
            assert "META-INF/DUMMY.SF" not in z.namelist(), "signature file must be stripped"
            assert z.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED, "JiJ must be ZIP_STORED"

        # Partial-state recovery test: patch 1 class, leave 2 unpatched, confirm check=False and apply finishes cleanly.
        j3 = tdir / "c.jar"
        with zipfile.ZipFile(j1, "r") as z_patched, zipfile.ZipFile(j3, "w", compression=zipfile.ZIP_DEFLATED) as z_mix:
            for idx, (cls_entry, _, _) in enumerate(TARGET_SPECS):
                data = z_patched.read(cls_entry) if idx == 0 else synth_entries[cls_entry]
                z_mix.writestr(zipfile.ZipInfo(cls_entry, date_time=(2026, 1, 1, 0, 0, 0)), data)
            jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=(2026, 1, 1, 0, 0, 0))
            jij.compress_type = zipfile.ZIP_STORED
            z_mix.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
        assert not check_jar(j3), "partially patched jar must report pending"
        assert apply_jar(j3, asm_dir) == 0, "partial recovery apply failed"
        assert check_jar(j3), "partially patched jar must be fully patched after apply"
        assert hashlib.sha256(j3.read_bytes()).hexdigest() == h1, "partial recovery must converge to identical jar"

    print(f"SELF_TEST_PASS IDEM=True DET=True PARTIAL=True sha256={h1}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Patch TaCZ ballistic breaching renderers to emit Overlay/Light/Normal for ENTITY format.")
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
    if not jar_path.is_file():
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
