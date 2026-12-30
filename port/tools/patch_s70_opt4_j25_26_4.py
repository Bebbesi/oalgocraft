#!/usr/bin/env python3
"""MC 26.4 / Java 25 lazy-helper + zero-regex hotpath optimizer (s70-opt-4).

Applies two zero-behavior-change bytecode optimizations across s70-opt-4's
unpatched JARs (strictly avoiding all peer-owned and safety-excluded classes):
  1. Windows-safe J25OptEngine pass (reuses j25_opt_core.JAVA_ENGINE, fixing
     the Windows open-ZipFile lock bug by closing ZipFile before Files.move):
       - Lazy Enum.values() caching ($j25$get$*, explicit F_SAME1, zero <clinit> side effects)
       - Constant Pattern.compile() hoisting ($j25$pat$*)
       - Math.random() -> ThreadLocalRandom.current().nextDouble()
       - Local non-escaping StringBuffer -> StringBuilder
     On 8 pending JARs: Jade, KotlinAddons, Placebo, QoL-Bundle, SecurityCraft,
     Storage-Addons, SuperMartijn642, fbxskins.
     Hard denylist excludes: GunRefitScreen (#1171), BlockBehaviorMixin (#1356 / s70-fix-12),
     fbxskins ClientSkins/SkinMeshGpu/IrisPbr/ImageFiles (s70-ram-1),
     SuperMartijn642 RenderUtils/OalgoFusionBakeCache (s70-vram-5 / s70-ram-4),
     ftbultimine ShapeRegistry (s70-fix-9), Jade Color (already wrapped oalgo$s50j22WsPat).
  2. Balm-Suite-26.4.jar: WarpPlateBlock.getGalacticIdentifier(UUID)
     Replaces uuid.toString().replaceAll("[0-9\\\\-]", "").substring(0, min(8, len))
     with a pure zero-regex char[8] scan loop (stops as soon as 8 chars collected;
     100% identical output for every UUID, zero Pattern/Matcher allocations).

Invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES).
  - Explicit FrameNodes matching exact local slots; CheckClassAdapter + BasicVerifier.
  - Raw duplicate (name, desc) guard; classfile major <= 69.
  - Strip META-INF/*.SF/.RSA/.DSA/.EC; preserve ZIP_STORED for META-INF/jarjar/*.jar.
  - Strict --check (exit 0 iff fully patched, read-only) / idempotent --apply.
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

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import j25_opt_core  # noqa: E402
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

J25_TARGETS = (
    "Jade-mc26.4-NeoForge-26.4.1.jar",
    "KotlinAddons-Suite-26.4.jar",
    "Placebo-Suite-26.4.jar",
    "QoL-Bundle-26.4.jar",
    "SecurityCraft-26.4.jar",
    "Storage-Addons-Suite-26.4.jar",
    "SuperMartijn642-Suite-26.4.jar",
    "fbxskins-1.3.0.jar",
)
BALM_JAR = "Balm-Suite-26.4.jar"
WARP_CLASS = "net/blay09/mods/waystones/block/WarpPlateBlock.class"
WARP_MARKER = "oalgo$s70WarpFast"
WARP_MARKER_BYTES = WARP_MARKER.encode("ascii")

ALL_TARGETS = (*J25_TARGETS, BALM_JAR)

# Exact internal class names excluded for safety or peer-worker zero-overlap.
DENY_CLASSES = (
    "baunilla/primity/mixins/BlockBehaviorMixin",
    "dev/fbxskins/client/ClientSkins",
    "dev/fbxskins/client/SkinMeshGpu",
    "dev/fbxskins/client/IrisPbr",
    "dev/fbxskins/client/ImageFiles",
    "dev/fbxskins/util/ImageFiles",
    "com/supermartijn642/core/render/RenderUtils",
    "com/supermartijn642/fusion/model/OalgoFusionBakeCache",
    "dev/ftb/mods/ftbultimine/shape/ShapeRegistry",
    "snownee/jade/api/ui/Color",
)

WARP_PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.HashSet;
import java.util.Set;

public final class PatchWarpPlate {
    private static final String MARKER = "oalgo$s70WarpFast";
    private static final String DESC = "(Ljava/util/UUID;)Ljava/lang/String;";

    public static void main(String[] args) throws Exception {
        byte[] input = Files.readAllBytes(Path.of(args[0]));
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (cn.fields != null) {
            for (FieldNode f : cn.fields) {
                if (MARKER.equals(f.name)) {
                    Files.write(Path.of(args[1]), input);
                    return;
                }
            }
        }

        boolean found = false;
        for (MethodNode mn : cn.methods) {
            if ("getGalacticIdentifier".equals(mn.name) && DESC.equals(mn.desc)) {
                // Equivalent pure-char loop for:
                //   String s = uuid.toString();
                //   char[] out = new char[8];
                //   int n = 0;
                //   for (int i = 0, len = s.length(); i < len && n < 8; i++) {
                //       char c = s.charAt(i);
                //       if ((c < '0' || c > '9') && c != '-') out[n++] = c;
                //   }
                //   return new String(out, 0, n);
                InsnList il = new InsnList();
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lTake = new LabelNode();
                LabelNode lDone = new LabelNode();

                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/UUID", "toString", "()Ljava/lang/String;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_CHAR));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // n
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // len

                il.add(lLoop);
                il.add(new FrameNode(
                    Opcodes.F_FULL,
                    6,
                    new Object[] { "java/util/UUID", "java/lang/String", "[C", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER },
                    0,
                    new Object[] {}
                ));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
                il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // c

                // if (c < '0' || c > '9') goto checkDash; else goto lNext
                LabelNode lCheckDash = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 48)); // '0'
                il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lCheckDash));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 57)); // '9'
                il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNext));

                il.add(lCheckDash);
                il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { Opcodes.INTEGER }, 0, null));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 45)); // '-'
                il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lNext));

                il.add(lTake);
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new IincInsnNode(3, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 6));
                il.add(new InsnNode(Opcodes.CASTORE));

                il.add(lNext);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new IincInsnNode(4, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
                il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([CII)V", false));
                il.add(new InsnNode(Opcodes.ARETURN));

                mn.instructions = il;
                if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
                if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
                mn.maxStack = 5;
                mn.maxLocals = 7;
                found = true;
            }
        }
        if (!found) {
            throw new IllegalStateException("getGalacticIdentifier(UUID) not found");
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Integer.valueOf(1)
        ));

        Set<String> seenF = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenF.add(f.name + ":" + f.desc)) throw new IllegalStateException("Duplicate field: " + f.name + f.desc);
        }
        Set<String> seenM = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!seenM.add(m.name + ":" + m.desc)) throw new IllegalStateException("Duplicate method: " + m.name + m.desc);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader outCr = new ClassReader(out);
        if ((outCr.readShort(6) & 0xFFFF) > 69) throw new IllegalStateException("Classfile major > 69");
        outCr.accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}), 0);
        ClassNode outCn = new ClassNode(Opcodes.ASM9);
        outCr.accept(outCn, 0);
        for (MethodNode m : outCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(outCn.name, m);
        }
        Files.write(Path.of(args[1]), out);
    }
}
"""


def _build_safe_j25_java_source() -> str:
    src = j25_opt_core.JAVA_ENGINE
    # 1. Inject our explicit overlap/safety denylist right after GunRefitScreen skip.
    deny_checks = "\n".join(
        f'        if ("{cls}".equals(cn.name)) return null;' for cls in DENY_CLASSES
    )
    anchor_skip = '        if (cn.name.endsWith("/GunRefitScreen")) {\n            return null;\n        }'
    src_norm = src.replace("\r\n", "\n")
    if anchor_skip not in src_norm:
        raise RuntimeError("Could not locate GunRefitScreen anchor in j25_opt_core.JAVA_ENGINE")
    src_norm = src_norm.replace(anchor_skip, anchor_skip + "\n" + deny_checks, 1)

    # 2. Fix Windows open-ZipFile lock bug: close ZipFile BEFORE Files.move(tmp, jarPath).
    old_block = """            IOException last = null;
            for (int attempt = 0; attempt < 8; attempt++) {
                try {
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                    last = null;
                    break;
                } catch (IOException ex) {
                    last = ex;
                    Thread.sleep(400);
                }
            }
            if (last != null) {
                Files.deleteIfExists(tmp);
                throw last;
            }
        }
        return true;"""
    new_block = """        }
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;"""
    if old_block not in src_norm:
        raise RuntimeError("Could not locate Files.move anchor in j25_opt_core.JAVA_ENGINE")
    src_norm = src_norm.replace(old_block, new_block, 1)
    # Also declare Path tmp outside try (ZipFile zf) block so it is in scope after close.
    old_try = "        try (ZipFile zf = new ZipFile(jarPath.toFile())) {"
    new_try = "        Path tmp = null;\n        try (ZipFile zf = new ZipFile(jarPath.toFile())) {"
    if old_try not in src_norm:
        raise RuntimeError("Could not locate ZipFile try anchor in j25_opt_core.JAVA_ENGINE")
    src_norm = src_norm.replace(old_try, new_try, 1)
    src_norm = src_norm.replace(
        '            Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".j25tmp");',
        '            tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".j25tmp");',
        1,
    )
    return src_norm


def _compile_engines(javac: str, asm_cp: str) -> Path:
    cache_root = Path(os.environ.get("OALGO_PATCH_CACHE_DIR", Path(tempfile.gettempdir()) / "oalgo_asm_cache"))
    cache_root.mkdir(parents=True, exist_ok=True)
    j25_src = _build_safe_j25_java_source()
    h = hashlib.sha256()
    h.update(b"s70_opt4_j25_v1:")
    h.update(j25_src.encode("utf-8"))
    h.update(WARP_PATCHER_JAVA.encode("utf-8"))
    h.update(javac.encode("utf-8", errors="replace"))
    target_dir = cache_root / f"s70_opt4_j25_{h.hexdigest()[:20]}"
    if (target_dir / "J25OptEngine.class").is_file() and (target_dir / "PatchWarpPlate.class").is_file():
        return target_dir
    tmp_dir = Path(tempfile.mkdtemp(prefix="s70j25_", dir=str(cache_root)))
    try:
        (tmp_dir / "J25OptEngine.java").write_text(j25_src, encoding="utf-8", newline="\n")
        (tmp_dir / "PatchWarpPlate.java").write_text(WARP_PATCHER_JAVA, encoding="utf-8", newline="\n")
        subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(tmp_dir / "J25OptEngine.java"), str(tmp_dir / "PatchWarpPlate.java")],
            cwd=str(tmp_dir),
            check=True,
        )
        try:
            os.replace(tmp_dir, target_dir)
        except OSError:
            if not (target_dir / "J25OptEngine.class").is_file():
                raise
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return target_dir
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


def _warp_is_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        if WARP_CLASS not in zf.namelist():
            return False
        return WARP_MARKER_BYTES in zf.read(WARP_CLASS)


def _apply_warp(jar_path: Path, java: str, cls_dir: Path, asm_cp: str) -> bool:
    if _warp_is_patched(jar_path):
        print(f"ALREADY_PATCHED: {jar_path.name} (WarpPlateBlock)")
        return False
    with tempfile.TemporaryDirectory(prefix="s70_warp_") as td:
        tdir = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zin:
            if WARP_CLASS not in zin.namelist():
                raise KeyError(f"{WARP_CLASS} not found in {jar_path.name}")
            in_bytes = zin.read(WARP_CLASS)
        in_cls = tdir / "in.class"
        out_cls = tdir / "out.class"
        in_cls.write_bytes(in_bytes)
        subprocess.run(
            [java, "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "PatchWarpPlate", str(in_cls), str(out_cls)],
            check=True,
        )
        new_bytes = out_cls.read_bytes()

    tmp_jar = jar_path.with_name(jar_path.name + ".s70tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = new_bytes if info.filename == WARP_CLASS else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                fn_low = info.filename.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    except BaseException:
        tmp_jar.unlink(missing_ok=True)
        raise
    print(f"PATCHED: {jar_path.name} (WarpPlateBlock {len(in_bytes)} -> {len(new_bytes)} B)")
    return True


def _resolve_targets(raw_targets: list[str]) -> tuple[list[Path], list[Path]]:
    j25_paths: list[Path] = []
    balm_paths: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in J25_TARGETS:
                cand = (p / name).resolve()
                if cand.is_file() and cand not in seen:
                    seen.add(cand)
                    j25_paths.append(cand)
            bc = (p / BALM_JAR).resolve()
            if bc.is_file() and bc not in seen:
                seen.add(bc)
                balm_paths.append(bc)
        elif p.is_file():
            rp = p.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            if p.name == BALM_JAR:
                balm_paths.append(rp)
            elif p.name in J25_TARGETS:
                j25_paths.append(rp)
    return j25_paths, balm_paths


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe Windows-fixed J25OptEngine + WarpPlateBlock zero-regex patcher (s70-opt-4).")
    parser.add_argument("--mods", default=None, help="Directory containing target mod JARs.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="*", metavar="PATH", help="Read-only check; exit 0 iff patched.")
    mode.add_argument("--apply", nargs="*", metavar="PATH", help="Apply patches idempotently.")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory.")
    args = parser.parse_args()

    is_apply = args.apply is not None
    raw_targets = list(args.apply if is_apply else args.check)
    if args.mods:
        raw_targets.append(args.mods)
    if not raw_targets:
        parser.error("Provide --mods DIR or at least one PATH.")

    j25_paths, balm_paths = _resolve_targets(raw_targets)
    if not j25_paths and not balm_paths:
        print("ERROR: no matching target JARs found", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    cls_dir = _compile_engines(javac, asm_cp)

    pending = False
    if j25_paths:
        m = "apply" if is_apply else "check"
        proc = subprocess.run(
            [java, "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "J25OptEngine", m, *[str(p) for p in j25_paths]],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        sys.stdout.write(proc.stdout)
        if not is_apply and proc.returncode == 1:
            pending = True
        elif proc.returncode != 0:
            return proc.returncode

    for bp in balm_paths:
        if is_apply:
            _apply_warp(bp, java, cls_dir, asm_cp)
        else:
            ok = _warp_is_patched(bp)
            print(f"{'OK' if ok else 'PENDING'}: {bp.name} (WarpPlateBlock)")
            if not ok:
                pending = True

    return 1 if (not is_apply and pending) else 0


if __name__ == "__main__":
    raise SystemExit(main())
