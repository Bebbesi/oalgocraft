#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing JEG-N telescopic scope aspect-ratio distortion (#3346).

In `jegn-1.8.5+neoforge26.4.jar`, `ttv/migami/jeg/client/ScopeOverlayRenderer.render(...)`
stretched the 1:1 square `assets/jeg/textures/scope_long_overlay.png` (257x257 px) across the
entire `guiWidth x guiHeight` viewport with `256x256` bounds, turning the circular scope aperture
into a wide horizontal oval on 16:9 / 21:9 / 4K monitors and clipping 1px off the right/bottom.

Fix:
- Computes `size = Math.min(guiWidth, guiHeight)` and centers the 1:1 square `(x0, y0, size, size)`
  blitting all `257x257` pixels of `SCOPE_OVERLAY` with `(alpha << 24) | 0xFFFFFF`.
- Fills the 4 outer letterbox bars (top, bottom, left, right) via `GuiGraphicsExtractor.fill`
  (`GuiPipeline.DEFAULT`) with `(alpha << 24) | 0x151515` matching `scope_long_overlay.png`'s
  exact `(21, 21, 21, 255)` border color for a seamless fade-in with zero floating square.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero new branches ->
existing StackMapTable untouched). Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar`.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\jegn-1.8.5+neoforge26.4.jar")
TARGET_CLASS = "ttv/migami/jeg/client/ScopeOverlayRenderer.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchJegnScopeAspect {
    private static final String OWNER = "ttv/migami/jeg/client/ScopeOverlayRenderer";
    private static final String GUI_EXTRACTOR = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String GUI_PIPELINE = "net/minecraft/client/gui/GuiPipeline";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String BLIT_DESC =
        "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIIIIII)V";
    private static final String FILL_DESC =
        "(Lnet/minecraft/client/gui/GuiPipeline;IIIII)V";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static boolean isPatched(MethodNode mn) {
        int fills = 0;
        boolean has257 = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && GUI_EXTRACTOR.equals(m.owner)
                    && "fill".equals(m.name)
                    && FILL_DESC.equals(m.desc)) {
                fills++;
            } else if (n instanceof IntInsnNode i && i.getOpcode() == Opcodes.SIPUSH && i.operand == 257) {
                has257 = true;
            }
        }
        return fills == 4 && has257;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchJegnScopeAspect <check|apply> <in.class> [out.class]");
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

        MethodNode render = null;
        for (MethodNode mn : cn.methods) {
            if ("render".equals(mn.name) && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;F)V".equals(mn.desc)) {
                render = mn;
                break;
            }
        }
        if (render == null) {
            System.err.println("Missing ScopeOverlayRenderer.render");
            System.exit(2);
        }

        boolean alreadyPatched = isPatched(render);
        if ("check".equals(mode)) {
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (alreadyPatched) {
            Files.write(Path.of(args[2]), inBytes);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        // Locate `istore 6` (alpha) followed by `aload 0` ... `invokevirtual GuiGraphicsExtractor.blit` ... `return`
        AbstractInsnNode istore6 = null;
        for (AbstractInsnNode n = render.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && v.var == 6) {
                istore6 = v;
                break;
            }
        }
        if (istore6 == null) {
            System.err.println("Could not find istore 6 (alpha) anchor in ScopeOverlayRenderer.render");
            System.exit(2);
        }

        // Remove all instructions after istore 6 up to (and including) the trailing RETURN
        AbstractInsnNode cur = istore6.getNext();
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            render.instructions.remove(cur);
            cur = next;
        }
        render.localVariables = null;

        InsnList tail = new InsnList();
        // int guiW = guiGraphics.guiWidth(); (local 7)
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "guiWidth", "()I", false));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 7));

        // int guiH = guiGraphics.guiHeight(); (local 8)
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "guiHeight", "()I", false));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // int size = Math.min(guiW, guiH); (local 9)
        tail.add(new VarInsnNode(Opcodes.ILOAD, 7));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 8));
        tail.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // int x0 = (guiW - size) / 2; (local 10)
        tail.add(new VarInsnNode(Opcodes.ILOAD, 7));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tail.add(new InsnNode(Opcodes.ISUB));
        tail.add(new InsnNode(Opcodes.ICONST_2));
        tail.add(new InsnNode(Opcodes.IDIV));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // int y0 = (guiH - size) / 2; (local 11)
        tail.add(new VarInsnNode(Opcodes.ILOAD, 8));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tail.add(new InsnNode(Opcodes.ISUB));
        tail.add(new InsnNode(Opcodes.ICONST_2));
        tail.add(new InsnNode(Opcodes.IDIV));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // int x1 = x0 + size; (local 12)
        tail.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tail.add(new InsnNode(Opcodes.IADD));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 12));

        // int y1 = y0 + size; (local 13)
        tail.add(new VarInsnNode(Opcodes.ILOAD, 11));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tail.add(new InsnNode(Opcodes.IADD));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 13));

        // int barColor = (alpha << 24) | 0x151515; (local 14)
        tail.add(new VarInsnNode(Opcodes.ILOAD, 6));
        tail.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        tail.add(new InsnNode(Opcodes.ISHL));
        tail.add(new LdcInsnNode(0x151515));
        tail.add(new InsnNode(Opcodes.IOR));
        tail.add(new VarInsnNode(Opcodes.ISTORE, 14));

        // guiGraphics.blit(GuiPipeline.TEXTURED, SCOPE_OVERLAY, x0, y0, 0f, 0f, size, size, 257, 257, 257, 257, (alpha << 24) | 0xFFFFFF);
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "TEXTURED", "L" + GUI_PIPELINE + ";"));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "SCOPE_OVERLAY", "L" + IDENTIFIER + ";"));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 11));
        tail.add(new InsnNode(Opcodes.FCONST_0));
        tail.add(new InsnNode(Opcodes.FCONST_0));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 9));
        tail.add(new IntInsnNode(Opcodes.SIPUSH, 257));
        tail.add(new IntInsnNode(Opcodes.SIPUSH, 257));
        tail.add(new IntInsnNode(Opcodes.SIPUSH, 257));
        tail.add(new IntInsnNode(Opcodes.SIPUSH, 257));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 6));
        tail.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        tail.add(new InsnNode(Opcodes.ISHL));
        tail.add(new LdcInsnNode(0xFFFFFF));
        tail.add(new InsnNode(Opcodes.IOR));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "blit", BLIT_DESC, false));

        // Top bar: fill(DEFAULT, 0, 0, guiW, y0, barColor)
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "DEFAULT", "L" + GUI_PIPELINE + ";"));
        tail.add(new InsnNode(Opcodes.ICONST_0));
        tail.add(new InsnNode(Opcodes.ICONST_0));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 7));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 11));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 14));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "fill", FILL_DESC, false));

        // Bottom bar: fill(DEFAULT, 0, y1, guiW, guiH, barColor)
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "DEFAULT", "L" + GUI_PIPELINE + ";"));
        tail.add(new InsnNode(Opcodes.ICONST_0));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 13));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 7));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 8));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 14));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "fill", FILL_DESC, false));

        // Left bar: fill(DEFAULT, 0, y0, x0, y1, barColor)
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "DEFAULT", "L" + GUI_PIPELINE + ";"));
        tail.add(new InsnNode(Opcodes.ICONST_0));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 11));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 10));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 13));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 14));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "fill", FILL_DESC, false));

        // Right bar: fill(DEFAULT, x1, y0, guiW, y1, barColor)
        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tail.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PIPELINE, "DEFAULT", "L" + GUI_PIPELINE + ";"));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 12));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 11));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 7));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 13));
        tail.add(new VarInsnNode(Opcodes.ILOAD, 14));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR, "fill", FILL_DESC, false));

        tail.add(new InsnNode(Opcodes.RETURN));
        render.instructions.insert(istore6, tail);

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
    roots = [
        Path(r"C:\oalgocraft\_build\asm-libs"),
        Path(r"C:\oalgocraft\_build\neoforge-server\libraries\org\ow2\asm"),
        Path(os.environ.get("USERPROFILE", "")) / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    patterns = {
        "asm": re.compile(r"^asm-9\.\d+.*\.jar$"),
        "asm-tree": re.compile(r"^asm-tree-9\.\d+.*\.jar$"),
        "asm-analysis": re.compile(r"^asm-analysis-9\.\d+.*\.jar$"),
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
        if len(found) == 3:
            break
    if len(found) != 3:
        raise RuntimeError(f"OW2 ASM 9.x jars not found (found={list(found.keys())})")
    return os.pathsep.join(str(p) for p in found.values())


def compile_helper(tmp: Path, javac: str, asm_cp: str) -> Path:
    src = tmp / "PatchJegnScopeAspect.java"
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
    with tempfile.TemporaryDirectory(prefix="patch_jegn_scope_") as td:
        tmp = Path(td)
        compile_helper(tmp, javac, asm_cp)
        cp = f"{tmp}{os.pathsep}{asm_cp}"
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                print(f"MISSING {TARGET_CLASS} in {jar_path}", file=sys.stderr)
                return 2
            in_cls = tmp / "ScopeOverlayRenderer.class"
            in_cls.write_bytes(z.read(TARGET_CLASS))
        out_cls = tmp / "ScopeOverlayRenderer.out.class"
        cmd = [java, "-cp", cp, "PatchJegnScopeAspect", mode, str(in_cls)]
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
    with tempfile.TemporaryDirectory(prefix="jegn_scope_selftest_") as td:
        tmp = Path(td)
        copy1 = tmp / "j1.jar"
        copy2 = tmp / "j2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        rc_a1 = run_mode(copy1, "apply")
        rc_c1 = run_mode(copy1, "check")
        h1 = sha256_file(copy1)
        rc_a2 = run_mode(copy1, "apply")
        h2 = sha256_file(copy1)

        rc_b1 = run_mode(copy2, "apply")
        h3 = sha256_file(copy2)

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
    ap = argparse.ArgumentParser(description="Fix JEG-N telescopic scope aspect ratio and letterbox bars.")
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
