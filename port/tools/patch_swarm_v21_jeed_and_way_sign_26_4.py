#!/usr/bin/env python3
"""Deterministic, idempotent MC 26.4 patcher for JEED Shift CTD (#1979) and
Supplementaries Way Sign / Cannon Boat texture fixes (#1976).

Sub-targets (auto-detected by JAR contents or explicit --target):
1. JEI-Suite-26.4.jar (--target jei):
   - net/mehvahdjukaar/jeed/common/EffectRenderer.class:
     * Replaces `private static boolean isShiftDown()` (which called the removed
       2-arg `InputConstants.isKeyDown(Window, int)` with legacy GLFW codes 340
       and 344, throwing `NoSuchMethodError` immediately when hovering any active
       status effect icon in inventory) with null-safe MC 26.4 native:
       `Minecraft mc = Minecraft.getInstance(); return mc != null && mc.hasShiftDown();`
       (which checks SDL3 shift scancodes 225/229 via 1-arg `InputConstants.isKeyDown(int)`).
     * Preserves all prior JEI-Suite patches (including PR #314 ItemStackHelper
       and EnchantmentRegistry perf patches).

2. Supplementaries-Suite-26.4.jar (--target supp):
   - assets/supplementaries/models/block/way_signs/template.json:
     * Fixes singular `supplementaries:block/way_sign/way_sign_oak` typo in both
       `particle` and `sign` textures to plural
       `supplementaries:block/way_signs/way_sign_oak`.
   - net/mehvahdjukaar/supplementaries/dynamicpack/ModClientDynamicResources.class:
     * In `createBoatItemTexture(ResourceManager, WoodType, Respriter)`, updates
       the `catch (Exception)` handler of the `boat != null` branch so failures
       opening a modded boat item texture fall through cleanly to the existing
       `woodType.planks` palette fallback instead of throwing `RuntimeException`
       and dropping the dynamic cannon boat item texture.

All bytecode edits use OW2 ASM 9.x with ClassWriter.COMPUTE_MAXS and explicit
FrameNode stack frames only, strict precondition guards (exit code 2 on
mismatch), and deterministic ZIP timestamps (1980-01-01 00:00:00).

Usage:
  python -B port/tools/patch_swarm_v21_jeed_and_way_sign_26_4.py --check <jar_or_dir>...
  python -B port/tools/patch_swarm_v21_jeed_and_way_sign_26_4.py --apply <jar_or_dir>...
Exit codes:
  0: already up to date (--check) or applied cleanly (--apply)
  1: pending changes (--check)
  2: error / precondition failure / missing target
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ZIP_DT = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|DSA|RSA|EC)$", re.IGNORECASE)

JEED_CLASS = "net/mehvahdjukaar/jeed/common/EffectRenderer.class"
SUPP_DYN_CLASS = (
    "net/mehvahdjukaar/supplementaries/dynamicpack/ModClientDynamicResources.class"
)
SUPP_WAY_SIGN_TEMPLATE = (
    "assets/supplementaries/models/block/way_signs/template.json"
)
WAY_SIGN_OLD_TEX = "supplementaries:block/way_sign/way_sign_oak"
WAY_SIGN_NEW_TEX = "supplementaries:block/way_signs/way_sign_oak"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Iterator;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchJeedAndWaySign {
    private static final String MC_CLS = "net/minecraft/client/Minecraft";
    private static final String INPUT_CLS = "com/mojang/blaze3d/platform/InputConstants";
    private static final String OLD_IS_KEY_DESC = "(Lcom/mojang/blaze3d/platform/Window;I)Z";
    private static final String DYN_DESC =
        "(Lnet/minecraft/server/packs/resources/ResourceManager;"
        + "Lnet/mehvahdjukaar/moonlight/api/set/wood/WoodType;"
        + "Lnet/mehvahdjukaar/moonlight/api/resources/textures/Respriter;)"
        + "Lnet/mehvahdjukaar/moonlight/api/resources/textures/TextureImage;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchJeedAndWaySign <op> <mode:check|apply> <classFile>");
            System.exit(2);
        }
        String op = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Invalid mode: " + args[1]);
            System.exit(2);
        }
        Path path = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(path);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        int changed;
        if ("jeed_shift".equals(op)) {
            changed = patchJeedShift(cn);
        } else if ("supp_boat_fallback".equals(op)) {
            changed = patchSuppBoatFallback(cn);
        } else {
            System.err.println("Unknown op: " + op);
            System.exit(2);
            return;
        }

        if (changed > 0 && apply) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(new CheckClassAdapter(cw, true));
            byte[] out = cw.toByteArray();
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Files.write(path, out);
        }
        System.out.println(changed);
    }

    private static int patchJeedShift(ClassNode cn) {
        if (!"net/mehvahdjukaar/jeed/common/EffectRenderer".equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("isShiftDown".equals(mn.name) && "()Z".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("EffectRenderer.isShiftDown()Z not found");
        }

        boolean hasOldCall = false;
        boolean hasNewCall = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (INPUT_CLS.equals(mi.owner)
                        && "isKeyDown".equals(mi.name)
                        && OLD_IS_KEY_DESC.equals(mi.desc)) {
                    hasOldCall = true;
                }
                if (MC_CLS.equals(mi.owner)
                        && "hasShiftDown".equals(mi.name)
                        && "()Z".equals(mi.desc)) {
                    hasNewCall = true;
                }
            }
        }

        if (hasNewCall && !hasOldCall) {
            return 0;
        }
        if (!hasOldCall) {
            throw new IllegalStateException(
                "EffectRenderer.isShiftDown()Z neither unpatched nor patched");
        }

        InsnList insns = new InsnList();
        LabelNode lNull = new LabelNode();
        insns.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, MC_CLS, "getInstance", "()L" + MC_CLS + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, MC_CLS, "hasShiftDown", "()Z", false));
        insns.add(new InsnNode(Opcodes.IRETURN));
        insns.add(lNull);
        insns.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { MC_CLS }, 0, null));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        target.instructions.clear();
        target.instructions.add(insns);
        if (target.tryCatchBlocks != null) {
            target.tryCatchBlocks.clear();
        }
        if (target.localVariables != null) {
            target.localVariables.clear();
        }
        return 1;
    }

    private static int patchSuppBoatFallback(ClassNode cn) {
        if (!"net/mehvahdjukaar/supplementaries/dynamicpack/ModClientDynamicResources"
                .equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("createBoatItemTexture".equals(mn.name) && DYN_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("createBoatItemTexture not found");
        }

        // Locate the first catch (java/lang/Exception) block (for the boat != null branch).
        TryCatchBlockNode boatCatch = null;
        for (TryCatchBlockNode tcb : target.tryCatchBlocks) {
            if ("java/lang/Exception".equals(tcb.type)) {
                boatCatch = tcb;
                break;
            }
        }
        if (boatCatch == null) {
            throw new IllegalStateException("No catch(Exception) in createBoatItemTexture");
        }

        // Skip labels, line numbers, frames after handler label to find first real insn.
        AbstractInsnNode firstReal = nextReal(boatCatch.handler.getNext());
        if (firstReal == null) {
            throw new IllegalStateException("Empty boat catch handler");
        }

        // Already patched check: POP followed by ALOAD 4; IFNONNULL.
        if (firstReal.getOpcode() == Opcodes.POP) {
            AbstractInsnNode afterPop = nextReal(firstReal.getNext());
            if (afterPop instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ALOAD
                    && vi.var == 4) {
                AbstractInsnNode afterLoad = nextReal(afterPop.getNext());
                if (afterLoad instanceof JumpInsnNode ji
                        && ji.getOpcode() == Opcodes.IFNONNULL) {
                    return 0;
                }
            }
            throw new IllegalStateException("Unexpected POP shape in boat catch handler");
        }

        // Match exact unpatched sequence:
        // ASTORE 6; NEW RuntimeException; DUP; ALOAD 6; INVOKESPECIAL <init>(Throwable); ATHROW
        AbstractInsnNode i0 = firstReal;
        AbstractInsnNode i1 = nextReal(i0.getNext());
        AbstractInsnNode i2 = i1 == null ? null : nextReal(i1.getNext());
        AbstractInsnNode i3 = i2 == null ? null : nextReal(i2.getNext());
        AbstractInsnNode i4 = i3 == null ? null : nextReal(i3.getNext());
        AbstractInsnNode i5 = i4 == null ? null : nextReal(i4.getNext());
        AbstractInsnNode afterThrow = i5 == null ? null : nextReal(i5.getNext());

        boolean matches =
            i0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ASTORE
            && i1 instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.NEW
                && "java/lang/RuntimeException".equals(t1.desc)
            && i2 != null && i2.getOpcode() == Opcodes.DUP
            && i3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == v0.var
            && i4 instanceof MethodInsnNode m4 && m4.getOpcode() == Opcodes.INVOKESPECIAL
                && "java/lang/RuntimeException".equals(m4.owner)
                && "<init>".equals(m4.name)
                && "(Ljava/lang/Throwable;)V".equals(m4.desc)
            && i5 != null && i5.getOpcode() == Opcodes.ATHROW
            && afterThrow instanceof VarInsnNode vAfter && vAfter.getOpcode() == Opcodes.ALOAD
                && vAfter.var == 4;

        if (!matches) {
            throw new IllegalStateException(
                "createBoatItemTexture catch(Exception) does not match expected unpatched shape");
        }

        int catchSlot = ((VarInsnNode) i0).var;
        target.instructions.insertBefore(i0, new InsnNode(Opcodes.POP));
        target.instructions.remove(i0);
        target.instructions.remove(i1);
        target.instructions.remove(i2);
        target.instructions.remove(i3);
        target.instructions.remove(i4);
        target.instructions.remove(i5);

        // Remove stale LVT entry for the caught exception variable if it started at handler.
        if (target.localVariables != null) {
            Iterator<LocalVariableNode> it = target.localVariables.iterator();
            while (it.hasNext()) {
                LocalVariableNode lv = it.next();
                if (lv.index == catchSlot && lv.start == boatCatch.handler) {
                    it.remove();
                }
            }
        }
        return 1;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    needed = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    roots: list[Path] = []
    if explicit_dir:
        roots.append(Path(explicit_dir))
    env_asm = os.environ.get("OALGO_ASM_DIR")
    if env_asm:
        roots.append(Path(env_asm))
    gradle_home = Path(
        os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle"))
    )
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")

    found: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for jar in sorted(root.rglob("*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for pref in needed:
                if name.startswith(pref):
                    prev = found.get(pref)
                    if prev is None or name > prev.name:
                        found[pref] = jar
    missing = [p for p in needed if p not in found]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars: {missing}")
    return [found[p] for p in needed]


def compile_java_patcher(work_dir: Path, asm_jars: list[Path]) -> tuple[Path, str]:
    src = work_dir / "PatchJeedAndWaySign.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join([str(p) for p in asm_jars])
    proc = subprocess.run(
        ["javac", "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return work_dir, os.pathsep.join([str(work_dir), cp])


def run_java_op(cp: str, op: str, mode: str, class_file: Path) -> int:
    proc = subprocess.run(
        ["java", "-cp", cp, "PatchJeedAndWaySign", op, mode, str(class_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ASM op {op} ({mode}) failed (rc={proc.returncode}):\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return int(proc.stdout.strip().splitlines()[-1])


def verify_jar_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry in {jar_path}: {bad}")
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"Duplicate ZIP entries in {jar_path}")
        for info in zf.infolist():
            if SIG_RE.match(info.filename):
                raise RuntimeError(f"Residual signature in {jar_path}: {info.filename}")
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(
                ".jar"
            ):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(
                        f"Compressed JiJ entry in {jar_path}: {info.filename}"
                    )


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".patch_tmp_", suffix=".jar", dir=str(jar_path.parent)
    )
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries: list[tuple[zipfile.ZipInfo, bytes]] = []
            seen: set[str] = set()
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    raise RuntimeError(f"Duplicate source entry: {info.filename}")
                seen.add(info.filename)
                data = updates.get(info.filename, zin.read(info.filename))
                entries.append((info, data))
            for k in updates:
                if k not in seen:
                    raise RuntimeError(f"Update entry missing in source JAR: {k}")

        entries.sort(key=lambda pair: pair[0].filename)
        with zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for src_info, data in entries:
                zi = zipfile.ZipInfo(src_info.filename, date_time=ZIP_DT)
                zi.external_attr = src_info.external_attr
                is_jij = src_info.filename.startswith(
                    "META-INF/jarjar/"
                ) and src_info.filename.endswith(".jar")
                if is_jij or src_info.compress_type == zipfile.ZIP_STORED:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(
                        zi,
                        data,
                        compress_type=zipfile.ZIP_DEFLATED,
                        compresslevel=DEFLATE_LEVEL,
                    )
        verify_jar_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def detect_target(jar_path: Path, forced: str | None) -> str | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if forced == "jei":
        if JEED_CLASS not in names:
            raise RuntimeError(f"{jar_path} missing {JEED_CLASS}")
        return "jei"
    if forced == "supp":
        if SUPP_DYN_CLASS not in names or SUPP_WAY_SIGN_TEMPLATE not in names:
            raise RuntimeError(f"{jar_path} missing Supplementaries targets")
        return "supp"
    if JEED_CLASS in names:
        return "jei"
    if SUPP_DYN_CLASS in names and SUPP_WAY_SIGN_TEMPLATE in names:
        return "supp"
    return None


def process_jei(jar_path: Path, apply: bool, cp: str, work_dir: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls_bytes = zf.read(JEED_CLASS)
    cls_file = work_dir / "EffectRenderer.class"
    cls_file.write_bytes(cls_bytes)
    changed = run_java_op(cp, "jeed_shift", "apply" if apply else "check", cls_file)
    if changed > 0 and apply:
        rewrite_jar(jar_path, {JEED_CLASS: cls_file.read_bytes()})
    return changed


def process_supp(jar_path: Path, apply: bool, cp: str, work_dir: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls_bytes = zf.read(SUPP_DYN_CLASS)
        tpl_bytes = zf.read(SUPP_WAY_SIGN_TEMPLATE)

    tpl_text = tpl_bytes.decode("utf-8")
    old_cnt = tpl_text.count(WAY_SIGN_OLD_TEX)
    new_cnt = tpl_text.count(WAY_SIGN_NEW_TEX)
    tpl_changed = 0
    if old_cnt == 2 and new_cnt == 0:
        tpl_changed = 1
        new_tpl_bytes = tpl_text.replace(WAY_SIGN_OLD_TEX, WAY_SIGN_NEW_TEX).encode(
            "utf-8"
        )
    elif old_cnt == 0 and new_cnt == 2:
        new_tpl_bytes = tpl_bytes
    else:
        raise RuntimeError(
            f"Unexpected way_signs/template.json texture counts: old={old_cnt} new={new_cnt}"
        )

    cls_file = work_dir / "ModClientDynamicResources.class"
    cls_file.write_bytes(cls_bytes)
    cls_changed = run_java_op(
        cp, "supp_boat_fallback", "apply" if apply else "check", cls_file
    )

    total = tpl_changed + cls_changed
    if total > 0 and apply:
        updates: dict[str, bytes] = {}
        if tpl_changed:
            updates[SUPP_WAY_SIGN_TEMPLATE] = new_tpl_bytes
        if cls_changed:
            updates[SUPP_DYN_CLASS] = cls_file.read_bytes()
        rewrite_jar(jar_path, updates)
    return total


def collect_jars(inputs: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in inputs:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            jars.append(p)
        elif p.is_dir():
            jars.extend(sorted(p.glob("*.jar")))
        else:
            raise RuntimeError(f"Input not found or not a JAR/dir: {raw}")
    return jars


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Patch JEED EffectRenderer.isShiftDown and Supplementaries way_sign/boat textures."
    )
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Check if patches needed")
    mode_grp.add_argument("--apply", action="store_true", help="Apply patches in place")
    parser.add_argument(
        "--target", choices=("jei", "supp"), default=None, help="Force specific target"
    )
    parser.add_argument("--asm-dir", default=None, help="Directory with OW2 ASM 9.x JARs")
    parser.add_argument("paths", nargs="+", help="Target JAR files or directories")
    args = parser.parse_args(argv)

    try:
        jars = collect_jars(args.paths)
        matched: list[tuple[Path, str]] = []
        for jar in jars:
            tgt = detect_target(jar, args.target)
            if tgt is not None:
                matched.append((jar, tgt))
        if not matched:
            print("ERROR: No matching JEI-Suite or Supplementaries-Suite JAR found.", file=sys.stderr)
            return 2

        asm_jars = find_asm_jars(args.asm_dir)
        work_dir = Path(tempfile.mkdtemp(prefix="patch_jeed_supp_"))
        try:
            _, cp = compile_java_patcher(work_dir, asm_jars)
            total_changes = 0
            for jar, tgt in matched:
                if tgt == "jei":
                    n = process_jei(jar, args.apply, cp, work_dir)
                else:
                    n = process_supp(jar, args.apply, cp, work_dir)
                status = (
                    ("APPLIED" if args.apply else "PENDING")
                    if n > 0
                    else "UP_TO_DATE"
                )
                print(f"[{tgt}] {jar.name}: {status} (sites={n})")
                total_changes += n
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

        if args.check:
            return 1 if total_changes > 0 else 0
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
