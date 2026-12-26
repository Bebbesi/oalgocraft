#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Aether-Suite-26.4.jar.

Fixes the NeoForge 26.4 `ClassCastException` on `AetherTitleScreen.init`:
  - `TitleScreen.init` (NeoForge patch) calls `addRenderableWidget(new ModsButton(...))`
    and casts the returned widget back to `net/neoforged/neoforge/client/gui/widget/ModsButton`.
  - `AetherTitleScreen.addRenderableWidget` previously checked `widget instanceof Button`
    and wrapped any matching main button into an `AetherMenuButton` (which extends `Button`,
    not `ModsButton`), causing `ClassCastException: AetherMenuButton cannot be cast to ModsButton`.
  - Inserts an early guard at the start of `AetherTitleScreen.addRenderableWidget`
    (`ALOAD 1; INSTANCEOF net/neoforged/neoforge/client/gui/widget/ModsButton; IFNE <fallback>`)
    jumping directly to `super.addRenderableWidget(widget)` so `ModsButton` is returned unwrapped.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS`,
`CheckClassAdapter`, `BasicVerifier`, fixed ZIP timestamps, and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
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
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Aether-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/aetherteam/aether/client/gui/screen/menu/AetherTitleScreen.class",
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAetherTitleScreenModsButton {
    static final String MARKER = "oalgo$AetherTitleScreenModsButton";

    static final String TARGET_CLS = "com/aetherteam/aether/client/gui/screen/menu/AetherTitleScreen";
    static final String TARGET_METHOD = "addRenderableWidget";
    static final String TARGET_DESC =
        "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)"
        + "Lnet/minecraft/client/gui/components/events/GuiEventListener;";

    static final String BUTTON_CLS = "net/minecraft/client/gui/components/Button";
    static final String MODS_BUTTON_CLS = "net/neoforged/neoforge/client/gui/widget/ModsButton";
    static final String TITLE_SCREEN_CLS = "net/minecraft/client/gui/screens/TitleScreen";

    static final String[] TARGETS = {
        TARGET_CLS + ".class"
    };

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode firstReal(InsnList insns) {
        AbstractInsnNode cur = insns.getFirst();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    static boolean isAload(AbstractInsnNode n, int var) {
        return n instanceof VarInsnNode v
            && v.getOpcode() == Opcodes.ALOAD
            && v.var == var;
    }

    static boolean isInstanceof(AbstractInsnNode n, String internalName) {
        return n instanceof TypeInsnNode t
            && t.getOpcode() == Opcodes.INSTANCEOF
            && internalName.equals(t.desc);
    }

    static boolean isSuperFallback(LabelNode label) {
        if (label == null) return false;
        AbstractInsnNode n0 = nextReal(label);
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        return isAload(n0, 0)
            && isAload(n1, 1)
            && n2 instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKESPECIAL
            && TITLE_SCREEN_CLS.equals(m.owner)
            && TARGET_METHOD.equals(m.name)
            && TARGET_DESC.equals(m.desc)
            && n3 != null && n3.getOpcode() == Opcodes.ARETURN;
    }

    static boolean isUnpatched(MethodNode mn) {
        AbstractInsnNode n0 = firstReal(mn.instructions);
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        return isAload(n0, 1)
            && isInstanceof(n1, BUTTON_CLS)
            && n2 instanceof JumpInsnNode j
            && j.getOpcode() == Opcodes.IFEQ
            && isSuperFallback(j.label);
    }

    static boolean isPatched(MethodNode mn) {
        AbstractInsnNode n0 = firstReal(mn.instructions);
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        AbstractInsnNode n4 = nextReal(n3);
        AbstractInsnNode n5 = nextReal(n4);
        return isAload(n0, 1)
            && isInstanceof(n1, MODS_BUTTON_CLS)
            && n2 instanceof JumpInsnNode j1
            && j1.getOpcode() == Opcodes.IFNE
            && isSuperFallback(j1.label)
            && isAload(n3, 1)
            && isInstanceof(n4, BUTTON_CLS)
            && n5 instanceof JumpInsnNode j2
            && j2.getOpcode() == Opcodes.IFEQ
            && j1.label == j2.label;
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(vn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] patchClass(String rel, byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = reqMethod(cn, TARGET_METHOD, TARGET_DESC);
        boolean unpatched = isUnpatched(mn);
        boolean patched = isPatched(mn);
        if (hasMarker(cn)) {
            if (!unpatched && patched) {
                return null;
            }
            throw new IllegalStateException(
                "Marker present in " + rel + " but bytecode state unexpected (unpatched="
                + unpatched + ", patched=" + patched + ")");
        }
        if (!unpatched) {
            throw new IllegalStateException(
                "Expected unpatched instanceof Button entry in "
                + TARGET_CLS + "." + TARGET_METHOD + " (patched=" + patched + ")");
        }

        AbstractInsnNode firstAload = firstReal(mn.instructions);
        AbstractInsnNode instOfBtn = nextReal(firstAload);
        JumpInsnNode ifeq = (JumpInsnNode) nextReal(instOfBtn);
        LabelNode fallback = ifeq.label;

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, MODS_BUTTON_CLS));
        guard.add(new JumpInsnNode(Opcodes.IFNE, fallback));
        mn.instructions.insertBefore(firstAload, guard);

        if (!isPatched(mn)) {
            throw new IllegalStateException("Post-patch verification failed in " + TARGET_CLS + "." + TARGET_METHOD);
        }

        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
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
                if (!Files.exists(p)) {
                    throw new IllegalStateException("Missing class entry: " + rel);
                }
                ClassNode cn = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
                MethodNode mn = reqMethod(cn, TARGET_METHOD, TARGET_DESC);
                if (hasMarker(cn) && !isUnpatched(mn) && isPatched(mn)) {
                    ok++;
                }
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
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing class entry: " + rel);
            }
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


def _run_java_helper(
    mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None = None
) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchAetherTitleScreenModsButton.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchAetherTitleScreenModsButton", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class in {jar_path.name}: {rel}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="aether_modsbtn_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode == 0 and "CHECK_OK" in msg:
            return True, msg
        if res.returncode == 1 and "CHECK_PENDING" in msg:
            return False, msg
        raise RuntimeError(f"Check failed (rc={res.returncode}): {msg}")


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nio = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nio.compress_type = (
                    zipfile.ZIP_STORED if zi.filename.endswith(".jar") else zi.compress_type
                )
                nio.external_attr = zi.external_attr
                zout.writestr(nio, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="aether_modsbtn_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        if not replacements:
            return "ALREADY_PATCHED", msg
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"classes={len(replacements)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="aether_modsbtn_st_") as td:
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
