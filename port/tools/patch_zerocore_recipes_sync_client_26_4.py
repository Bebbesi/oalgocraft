#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ExtremeReactors-Suite-26.4.jar.

Fixes `zerocore:recipes_sync` failing on remote multiplayer clients with:
  `IllegalStateException: RegistryAccess not available`

Root cause:
  `it.zerono.mods.zerocore.internal.recipe.ModRecipeTypeRegistry.onClientRecipesSync`
  (bytecode 27-35) calls `s_splitter.get()` -> `lambda$splitter$0()` ->
  `CodeHelper.getRegistryAccess().orElseThrow(...)`, which only queries
  `ServerLifecycleHooks.getCurrentServer()` (always empty on a remote MP client).

Fix:
  Replaces `GETSTATIC s_splitter; INVOKEINTERFACE Supplier.get; CHECKCAST HeadlessSplitter`
  in `onClientRecipesSync(ClientRecipesSyncPayload, IPayloadContext)` with:
    `PayloadSplitter.headless(context.player().registryAccess(), Recipe.STREAM_CODEC)`
  which uses the side-safe `IPayloadContext.player().registryAccess()` on both
  singleplayer and remote multiplayer clients.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ExtremeReactors-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry.class",
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchZeroCoreRecipesSyncClient {
    static final String MARKER = "oalgo$ZeroCoreRecipesSyncClient";

    static final String TARGET_CLS = "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry";
    static final String TARGET_METHOD = "onClientRecipesSync";
    static final String TARGET_DESC =
        "(Lit/zerono/mods/zerocore/internal/recipe/ClientRecipesSyncPayload;"
        + "Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V";

    static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String SPLITTER = "it/zerono/mods/zerocore/lib/network/payload/splitter/PayloadSplitter";
    static final String HEADLESS = SPLITTER + "$HeadlessSplitter";
    static final String HEADLESS_DESC =
        "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/network/codec/StreamCodec;)L" + HEADLESS + ";";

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

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    static boolean isGetSplitter(AbstractInsnNode n) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == Opcodes.GETSTATIC
            && TARGET_CLS.equals(f.owner)
            && "s_splitter".equals(f.name)
            && "Ljava/util/function/Supplier;".equals(f.desc);
    }

    static boolean isSupplierGet(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEINTERFACE
            && "java/util/function/Supplier".equals(m.owner)
            && "get".equals(m.name)
            && "()Ljava/lang/Object;".equals(m.desc);
    }

    static boolean isCheckcastHeadless(AbstractInsnNode n) {
        return n instanceof TypeInsnNode t
            && t.getOpcode() == Opcodes.CHECKCAST
            && HEADLESS.equals(t.desc);
    }

    static boolean isCtxPlayer(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEINTERFACE
            && PAYLOAD_CTX.equals(m.owner)
            && "player".equals(m.name)
            && ("()L" + PLAYER + ";").equals(m.desc);
    }

    static boolean isPlayerRegistryAccess(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && PLAYER.equals(m.owner)
            && "registryAccess".equals(m.name)
            && "()Lnet/minecraft/core/RegistryAccess;".equals(m.desc);
    }

    static boolean isRecipeStreamCodec(AbstractInsnNode n) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == Opcodes.GETSTATIC
            && RECIPE.equals(f.owner)
            && "STREAM_CODEC".equals(f.name)
            && "Lnet/minecraft/network/codec/StreamCodec;".equals(f.desc);
    }

    static boolean isPayloadSplitterHeadless(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKESTATIC
            && SPLITTER.equals(m.owner)
            && "headless".equals(m.name)
            && HEADLESS_DESC.equals(m.desc);
    }

    static int countUnpatchedSites(MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (!isGetSplitter(n)) continue;
            AbstractInsnNode n1 = nextReal(n);
            AbstractInsnNode n2 = nextReal(n1);
            if (isSupplierGet(n1) && isCheckcastHeadless(n2)) {
                hits++;
            }
        }
        return hits;
    }

    static int countPatchedSites(MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (!(n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1)) continue;
            AbstractInsnNode n1 = nextReal(n);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            if (isCtxPlayer(n1) && isPlayerRegistryAccess(n2)
                    && isRecipeStreamCodec(n3) && isPayloadSplitterHeadless(n4)) {
                hits++;
            }
        }
        return hits;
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
        int unpatched = countUnpatchedSites(mn);
        int patched = countPatchedSites(mn);
        if (hasMarker(cn)) {
            if (unpatched == 0 && patched == 1) {
                return null;
            }
            throw new IllegalStateException(
                "Marker present in " + rel + " but bytecode state unexpected (unpatched="
                + unpatched + ", patched=" + patched + ")");
        }
        if (unpatched != 1) {
            throw new IllegalStateException(
                "Expected 1 s_splitter.get() site in " + TARGET_CLS + "." + TARGET_METHOD
                + ", got " + unpatched + " (patched=" + patched + ")");
        }

        int fixed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (!isGetSplitter(n)) continue;
            AbstractInsnNode n1 = nextReal(n);
            AbstractInsnNode n2 = nextReal(n1);
            if (isSupplierGet(n1) && isCheckcastHeadless(n2)) {
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                repl.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
                repl.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, PLAYER, "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
                repl.add(new FieldInsnNode(
                    Opcodes.GETSTATIC, RECIPE, "STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;"));
                repl.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, SPLITTER, "headless", HEADLESS_DESC, false));
                mn.instructions.insertBefore(n, repl);
                mn.instructions.remove(n);
                mn.instructions.remove(n1);
                mn.instructions.remove(n2);
                fixed++;
            }
        }
        if (fixed != 1) {
            throw new IllegalStateException("Expected 1 rewrite in " + TARGET_CLS + "." + TARGET_METHOD + ", got " + fixed);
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
                int unpatched = countUnpatchedSites(mn);
                int patched = countPatchedSites(mn);
                if (hasMarker(cn) && unpatched == 0 && patched == 1) {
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
    src = wd / "PatchZeroCoreRecipesSyncClient.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchZeroCoreRecipesSyncClient", mode, str(in_dir), str(out_dir)],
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
    with tempfile.TemporaryDirectory(prefix="zerocore_recipes_chk_") as td:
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
    with tempfile.TemporaryDirectory(prefix="zerocore_recipes_app_") as td:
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
    with tempfile.TemporaryDirectory(prefix="zerocore_recipes_st_") as td:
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
