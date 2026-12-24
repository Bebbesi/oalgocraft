#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher guarding Radiante SpriteContentsMixin against closed NativeImage NPEs on resource-pack reload (#3324).

Fixes resource-pack reload crash in `Radiante-NeoForge-26.4.jar`:
  java.lang.NullPointerException
    at org.lwjgl.system.Checks.check(188)
    at org.lwjgl.system.MemoryUtil.memByteBuffer(972)
    at com.mojang.blaze3d.platform.NativeImage.getPixelBytes(472)
    at net.minecraft.client.renderer.texture.SpriteContents.radiante$mipImages(520)
hitting both `BlockLooks.average` (disabling DH terrain in Radiante) and `EmissionTiles.upload`
(hard crash `ReportedException: Render Frame`).

Patches `com/g2806/radiante/mixin/texture/SpriteContentsMixin.class`:
1. `radiante$mipImages()Ljava/nio/ByteBuffer;`: guards null/empty `byMipLevel` (returns `new ByteBuffer[0]`)
   and wraps each `NativeImage.getPixelBytes()` call in `try/catch (RuntimeException)` returning `null`
   for closed/unallocated `NativeImage` entries (all 6 callers: `BlockLooks`, `EmissionTiles` x2,
   `EmissionMaps`, `RedstoneGlow`, `AtlasMirror`, `AnimationMirror` already handle `length == 0` and
   `null` elements).
2. `radiante$fullImage()Lcom/mojang/blaze3d/platform/NativeImage;`: guards null/empty `byMipLevel`
   and probes `getPixelBytes()` in `try/catch (RuntimeException)` returning `null` if closed so
   `BlockKinds` never throws `IllegalStateException("Image is not allocated.")`.
3. `radiante$mipWidth(I)I`: guards null `byMipLevel` and negative/out-of-bounds `level` (returns `1`).

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` + explicit `F_FULL` `FrameNode`s).
Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar` entries.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\optional-rtx\Radiante-NeoForge-26.4.jar")
TARGET_CLASS = "com/g2806/radiante/mixin/texture/SpriteContentsMixin.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchRadianteReloadNpe {
    private static final String OWNER = "com/g2806/radiante/mixin/texture/SpriteContentsMixin";
    private static final String NATIVE_IMAGE = "com/mojang/blaze3d/platform/NativeImage";
    private static final String NATIVE_IMAGE_ARR = "[Lcom/mojang/blaze3d/platform/NativeImage;";
    private static final String BYTE_BUFFER = "java/nio/ByteBuffer";
    private static final String BYTE_BUFFER_ARR = "[Ljava/nio/ByteBuffer;";
    private static final String RUNTIME_EX = "java/lang/RuntimeException";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasRuntimeCatch(MethodNode mn) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (RUNTIME_EX.equals(tcb.type)) return true;
        }
        return false;
    }

    private static boolean hasNegativeIndexGuard(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFLT) return true;
        }
        return false;
    }

    private static void rewriteMipImages(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lEmpty = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, RUNTIME_EX));

        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "byMipLevel", NATIVE_IMAGE_ARR));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));

        ins.add(lEmpty);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, NATIVE_IMAGE_ARR}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, BYTE_BUFFER));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lNonEmpty);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, NATIVE_IMAGE_ARR}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, BYTE_BUFFER));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{OWNER, NATIVE_IMAGE_ARR, BYTE_BUFFER_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NATIVE_IMAGE, "getPixelBytes", "()Ljava/nio/ByteBuffer;", false));
        ins.add(new InsnNode(Opcodes.AASTORE));
        ins.add(lTryEnd);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{OWNER, NATIVE_IMAGE_ARR, BYTE_BUFFER_ARR, Opcodes.INTEGER, NATIVE_IMAGE}, 1, new Object[]{RUNTIME_EX}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.AASTORE));

        ins.add(lNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{OWNER, NATIVE_IMAGE_ARR, BYTE_BUFFER_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new IincInsnNode(3, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{OWNER, NATIVE_IMAGE_ARR, BYTE_BUFFER_ARR, Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void rewriteFullImage(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNull = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, RUNTIME_EX));

        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "byMipLevel", NATIVE_IMAGE_ARR));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lNull));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NATIVE_IMAGE, "getPixelBytes", "()Ljava/nio/ByteBuffer;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lTryEnd);

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, NATIVE_IMAGE_ARR, NATIVE_IMAGE}, 1, new Object[]{RUNTIME_EX}));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, NATIVE_IMAGE_ARR}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void rewriteMipWidth(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lFallback = new LabelNode();

        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "byMipLevel", NATIVE_IMAGE_ARR));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lFallback));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NATIVE_IMAGE, "getWidth", "()I", false));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lFallback);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, Opcodes.INTEGER, NATIVE_IMAGE_ARR}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchRadianteReloadNpe <check|apply> <in.class> [out.class]");
            System.exit(2);
        }
        String mode = args[0];
        byte[] inBytes = Files.readAllBytes(Path.of(args[1]));
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!OWNER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        MethodNode mMipImages = findMethod(cn, "radiante$mipImages", "()[Ljava/nio/ByteBuffer;");
        MethodNode mFullImage = findMethod(cn, "radiante$fullImage", "()Lcom/mojang/blaze3d/platform/NativeImage;");
        MethodNode mMipWidth = findMethod(cn, "radiante$mipWidth", "(I)I");
        if (mMipImages == null || mFullImage == null || mMipWidth == null) {
            System.err.println("Missing expected SpriteContentsMixin methods");
            System.exit(2);
        }

        boolean alreadyPatched = hasRuntimeCatch(mMipImages)
                && hasRuntimeCatch(mFullImage)
                && hasNegativeIndexGuard(mMipWidth);

        if ("check".equals(mode)) {
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (alreadyPatched) {
            Files.write(Path.of(args[2]), inBytes);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        rewriteMipImages(mMipImages);
        rewriteFullImage(mFullImage);
        rewriteMipWidth(mMipWidth);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(Path.of(args[2]), outBytes);
        System.out.println("PATCHED");
    }
}
"""


def find_jdk() -> tuple[str, str, str]:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25"),
        Path(os.environ.get("JAVA_HOME", "")),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot"),
    ]
    for base in candidates:
        if not str(base):
            continue
        javac = base / "bin" / "javac.exe"
        java = base / "bin" / "java.exe"
        javap = base / "bin" / "javap.exe"
        if javac.exists() and java.exists() and javap.exists():
            return str(javac), str(java), str(javap)
    raise RuntimeError("JDK 25 not found (set JAVA_HOME)")


def find_asm_cp() -> str:
    import re
    roots = [
        Path(r"C:\oalgocraft\_build\asm-libs"),
        Path(r"C:\oalgocraft\_build\neoforge-server\libraries\org\ow2\asm"),
        Path(os.environ.get("USERPROFILE", "")) / ".gradle" / "caches",
    ]
    patterns = {
        "asm": re.compile(r"^asm-9\.\d+.*\.jar$"),
        "asm-tree": re.compile(r"^asm-tree-9\.\d+.*\.jar$"),
        "asm-analysis": re.compile(r"^asm-analysis-9\.\d+.*\.jar$"),
        "asm-commons": re.compile(r"^asm-commons-9\.\d+.*\.jar$"),
        "asm-util": re.compile(r"^asm-util-9\.\d+.*\.jar$"),
    }
    found: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for jar in sorted(root.rglob("asm*.jar"), reverse=True):
            name = jar.name
            if "sources" in name or "javadoc" in name:
                continue
            for key, pat in patterns.items():
                if key not in found and pat.match(name):
                    found[key] = jar
        if "asm" in found and "asm-tree" in found and "asm-analysis" in found:
            break
    if not ("asm" in found and "asm-tree" in found and "asm-analysis" in found):
        raise RuntimeError(f"OW2 ASM 9.x jars not found (found={list(found.keys())})")
    return os.pathsep.join(str(p) for p in found.values())


def compile_helper(tmp: Path, javac: str, asm_cp: str) -> Path:
    src = tmp / "PatchRadianteReloadNpe.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return tmp


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_out = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_out, "w") as zout:
        for info in zin.infolist():
            data = replacements.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename)
            ni.date_time = FIXED_ZIP_TIME if info.filename in replacements else info.date_time
            ni.external_attr = info.external_attr
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                compress = zipfile.ZIP_STORED
            else:
                compress = info.compress_type
            ni.compress_type = compress
            zout.writestr(ni, data, compress_type=compress)
    os.replace(tmp_out, jar_path)


def run_mode(jar_path: Path, mode: str) -> int:
    javac, java, javap = find_jdk()
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="patch_radiante_") as td:
        tmp = Path(td)
        compile_helper(tmp, javac, asm_cp)
        cp = f"{tmp}{os.pathsep}{asm_cp}"
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                print(f"MISSING {TARGET_CLASS} in {jar_path}", file=sys.stderr)
                return 2
            in_cls = tmp / "SpriteContentsMixin.class"
            in_cls.write_bytes(z.read(TARGET_CLASS))
        out_cls = tmp / "SpriteContentsMixin.out.class"
        cmd = [java, "-cp", cp, "PatchRadianteReloadNpe", mode, str(in_cls)]
        if mode == "apply":
            cmd.append(str(out_cls))
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout.strip():
            print(res.stdout.strip())
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)
        if mode == "check":
            return res.returncode
        if res.returncode != 0:
            return res.returncode
        if res.stdout.strip() == "ALREADY_PATCHED":
            return 0
        # Verify javap -p -c -v has zero errors
        jp = subprocess.run([javap, "-p", "-c", "-v", str(out_cls)], capture_output=True, text=True)
        if jp.returncode != 0 or "Error:" in jp.stdout or "Error:" in jp.stderr:
            print("javap verification failed!", file=sys.stderr)
            return 2
        rewrite_jar(jar_path, {TARGET_CLASS: out_cls.read_bytes()})
        with zipfile.ZipFile(jar_path, "r") as z:
            bad = z.testzip()
            if bad is not None:
                print(f"Corrupt zip entry: {bad}", file=sys.stderr)
                return 2
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="radiante_selftest_") as td:
        tmp = Path(td)
        copy1 = tmp / "r1.jar"
        copy2 = tmp / "r2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        rc_a1 = run_mode(copy1, "apply")
        rc_c1 = run_mode(copy1, "check")
        h1 = sha256_file(copy1)
        rc_a2 = run_mode(copy1, "apply")
        h2 = sha256_file(copy1)

        rc_b1 = run_mode(copy2, "apply")
        h3 = sha256_file(copy2)

        # Negative test: corrupt class name / missing target jar
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = run_mode(neg_jar, "check")

        with zipfile.ZipFile(copy1, "r") as z:
            tz = z.testzip()

        ok = (
            rc_a1 == 0
            and rc_c1 == 0
            and rc_a2 == 0
            and rc_b1 == 0
            and h1 == h2
            and h1 == h3
            and rc_neg == 2
            and tz is None
        )
        print(
            f"SELF_TEST: {'PASS' if ok else 'FAIL'} | "
            f"IDEM={h1 == h2} DET={h1 == h3} NEG={rc_neg == 2} testzip={tz} sha256={h1}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Radiante SpriteContentsMixin for closed NativeImage reload safety.")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.jar)
    if args.check:
        return run_mode(args.jar, "check")
    return run_mode(args.jar, "apply")


if __name__ == "__main__":
    raise SystemExit(main())
