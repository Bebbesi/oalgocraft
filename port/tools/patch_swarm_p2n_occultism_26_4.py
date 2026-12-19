#!/usr/bin/env python3
"""Swarm Phase 2n (Goal Wave G7B-1) Occultism empty-resource extract patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta (occultism-26.4-neoforge-1.272.1.jar).
Deterministic, idempotent --apply / --check patcher using Python stdlib plus
OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) + explicit
FrameNode(F_FULL) + CheckClassAdapter(..., true)) fixing IllegalArgumentException
("Expected resource to be non-empty: minecraft:air [0]") on NeoForge 26.4
StacksResourceHandler.extract calls:

  1. SacrificialBowlBlock.useItemOn (all 6 sacrificial bowl blocks):
     - Empty bowl + empty hand previously fell into the else-branch and called
       handler.extract(0, ItemResource.of(ItemStack.EMPTY), 64, tx), crashing.
     - Retarget the empty-held-item branch (when bowl slot 0 is empty) directly
       to the InteractionResult.SUCCESS return (avoiding a wasted Transaction
       and setChanged()), AND route handler.extract(...) through a null/empty/
       non-positive guard helper oalgo$safeExtract(...).
  2. GoldenSacrificialBowlBlockEntity.stopRitual(boolean, boolean):
     - The success==true finish branch extracted slot 0 without checking
       resource.isEmpty() (unlike the interrupt branch below it). Route
       handler.extract(...) through oalgo$safeExtract(...).
  3. GreedyFamiliarEntity.mobInteract(Player, InteractionHand):
     - Extracted inventory slot 0 without checking resource.isEmpty() when
       handing back the offhand item. Route inventory.extract(...) through
       oalgo$safeExtract(...).

Archives are written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED
entries (including any nested Jar-in-Jar archives), verified with testzip()
and full entry (file_size, CRC32, compress_type) checks plus nested-jar
testzip() before retry atomic replacement.

Usage:
  python -B port/tools/patch_swarm_p2n_occultism_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2n_occultism_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

OCC_JAR = "occultism-26.4-neoforge-1.272.1.jar"
TARGET_JARS = (OCC_JAR,)

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

TARGET_CLASSES = (
    "com/klikli_dev/occultism/common/block/SacrificialBowlBlock.class",
    "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
    "com/klikli_dev/occultism/common/entity/familiar/GreedyFamiliarEntity.class",
)

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Guards Occultism ItemStacksResourceHandler.extract() against empty resources
 * (NeoForge 26.4 TransferPreconditions.checkNonEmpty) and fixes
 * SacrificialBowlBlock.useItemOn empty-hand + empty-bowl control flow.
 * Prints space-separated status integers: 1 = patched, 0 = already patched.
 */
public final class SwarmP2nOccultism {
    private static final String BOWL_BLOCK =
            "com/klikli_dev/occultism/common/block/SacrificialBowlBlock";
    private static final String GOLDEN_BOWL_BE =
            "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity";
    private static final String GREEDY_FAMILIAR =
            "com/klikli_dev/occultism/common/entity/familiar/GreedyFamiliarEntity";

    private static final String HANDLER =
            "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler";
    private static final String RESOURCE =
            "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String TX_CTX =
            "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";

    private static final String EXTRACT_DESC =
            "(IL" + RESOURCE + ";IL" + TX_CTX + ";)I";
    private static final String SAFE_EXTRACT_NAME = "oalgo$safeExtract";
    private static final String SAFE_EXTRACT_DESC =
            "(L" + HANDLER + ";IL" + RESOURCE + ";IL" + TX_CTX + ";)I";

    private static final String USE_ITEM_ON_DESC =
            "(Lnet/minecraft/world/item/ItemStack;"
                    + "Lnet/minecraft/world/level/block/state/BlockState;"
                    + "Lnet/minecraft/world/level/Level;"
                    + "Lnet/minecraft/core/BlockPos;"
                    + "Lnet/minecraft/world/entity/player/Player;"
                    + "Lnet/minecraft/world/InteractionHand;"
                    + "Lnet/minecraft/world/phys/BlockHitResult;)"
                    + "Lnet/minecraft/world/InteractionResult;";
    private static final String STOP_RITUAL_DESC = "(ZZ)V";
    private static final String MOB_INTERACT_DESC =
            "(Lnet/minecraft/world/entity/player/Player;"
                    + "Lnet/minecraft/world/InteractionHand;)"
                    + "Lnet/minecraft/world/InteractionResult;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode buildSafeExtractMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SAFE_EXTRACT_NAME,
                SAFE_EXTRACT_DESC,
                null,
                null);
        InsnList il = mn.instructions;
        LabelNode lZero = new LabelNode();
        Object[] locals = new Object[] {
            HANDLER, Opcodes.INTEGER, RESOURCE, Opcodes.INTEGER, TX_CTX
        };

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOURCE, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, HANDLER, "extract", EXTRACT_DESC, false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static int redirectExtracts(ClassNode cn, MethodNode mn, int expectedCount) {
        int replaced = 0;
        int already = 0;
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (!(cur instanceof MethodInsnNode mi)) {
                continue;
            }
            if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && HANDLER.equals(mi.owner)
                    && "extract".equals(mi.name)
                    && EXTRACT_DESC.equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = SAFE_EXTRACT_NAME;
                mi.desc = SAFE_EXTRACT_DESC;
                mi.itf = false;
                replaced++;
            } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(mi.owner)
                    && SAFE_EXTRACT_NAME.equals(mi.name)
                    && SAFE_EXTRACT_DESC.equals(mi.desc)) {
                already++;
            }
        }
        if (replaced + already != expectedCount) {
            throw new IllegalStateException(
                    "Expected " + expectedCount + " extract site(s) in "
                            + cn.name + "." + mn.name
                            + ", found replaced=" + replaced + " already=" + already);
        }
        return replaced;
    }

    private static int fixBowlEmptyHandBranch(MethodNode mn) {
        // Locate return-SUCCESS label from `if (!pLevel.isClientSide())` at method start.
        LabelNode retSuccessLabel = null;
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && LEVEL.equals(mi.owner)
                    && "isClientSide".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    AbstractInsnNode t1 = nextReal(ji.label);
                    AbstractInsnNode t2 = t1 != null ? nextReal(t1.getNext()) : null;
                    if (t1 instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && INTERACTION_RESULT.equals(fi.owner)
                            && "SUCCESS".equals(fi.name)
                            && t2 != null
                            && t2.getOpcode() == Opcodes.ARETURN) {
                        retSuccessLabel = ji.label;
                        break;
                    }
                }
            }
        }
        if (retSuccessLabel == null) {
            throw new IllegalStateException("Could not locate return-SUCCESS label in useItemOn");
        }

        // Match: aload 11; ItemStack.isEmpty(); ifeq L_ELSE; aload 8; ItemStack.isEmpty(); ifne L_TARGET
        int patched = 0;
        int already = 0;
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (!(cur instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(v1.getNext());
            if (!(n1 instanceof MethodInsnNode m1)
                    || m1.getOpcode() != Opcodes.INVOKEVIRTUAL
                    || !ITEM_STACK.equals(m1.owner)
                    || !"isEmpty".equals(m1.name)
                    || !"()Z".equals(m1.desc)) {
                continue;
            }
            AbstractInsnNode n2 = nextReal(m1.getNext());
            if (!(n2 instanceof JumpInsnNode j1) || j1.getOpcode() != Opcodes.IFEQ) {
                continue;
            }
            AbstractInsnNode n3 = nextReal(j1.getNext());
            if (!(n3 instanceof VarInsnNode v2) || v2.getOpcode() != Opcodes.ALOAD) {
                continue;
            }
            AbstractInsnNode n4 = nextReal(v2.getNext());
            if (!(n4 instanceof MethodInsnNode m2)
                    || m2.getOpcode() != Opcodes.INVOKEVIRTUAL
                    || !ITEM_STACK.equals(m2.owner)
                    || !"isEmpty".equals(m2.name)
                    || !"()Z".equals(m2.desc)) {
                continue;
            }
            AbstractInsnNode n5 = nextReal(m2.getNext());
            if (!(n5 instanceof JumpInsnNode j2) || j2.getOpcode() != Opcodes.IFNE) {
                continue;
            }
            if (j2.label == j1.label) {
                j2.label = retSuccessLabel;
                patched++;
            } else if (j2.label == retSuccessLabel) {
                already++;
            } else {
                throw new IllegalStateException("Unexpected empty-hand jump target in useItemOn");
            }
        }
        if (patched + already != 1) {
            throw new IllegalStateException(
                    "Expected 1 empty-bowl/empty-hand check in SacrificialBowlBlock.useItemOn, "
                            + "found patched=" + patched + " already=" + already);
        }
        return patched;
    }

    private static int patchClass(ClassNode cn) {
        int changes = 0;
        if (BOWL_BLOCK.equals(cn.name)) {
            MethodNode mn = findMethod(cn, "useItemOn", USE_ITEM_ON_DESC);
            if (mn == null) {
                throw new IllegalStateException("Missing useItemOn in " + cn.name);
            }
            changes += fixBowlEmptyHandBranch(mn);
            changes += redirectExtracts(cn, mn, 1);
        } else if (GOLDEN_BOWL_BE.equals(cn.name)) {
            MethodNode mn = findMethod(cn, "stopRitual", STOP_RITUAL_DESC);
            if (mn == null) {
                throw new IllegalStateException("Missing stopRitual in " + cn.name);
            }
            changes += redirectExtracts(cn, mn, 2);
        } else if (GREEDY_FAMILIAR.equals(cn.name)) {
            MethodNode mn = findMethod(cn, "mobInteract", MOB_INTERACT_DESC);
            if (mn == null) {
                throw new IllegalStateException("Missing mobInteract in " + cn.name);
            }
            changes += redirectExtracts(cn, mn, 1);
        } else {
            throw new IllegalStateException("Unexpected target class: " + cn.name);
        }

        boolean hasHelper = findMethod(cn, SAFE_EXTRACT_NAME, SAFE_EXTRACT_DESC) != null;
        if (changes > 0) {
            if (!hasHelper) {
                cn.methods.add(buildSafeExtractMethod());
            }
            return 1;
        }
        if (!hasHelper) {
            throw new IllegalStateException(
                    "Partially patched class (missing " + SAFE_EXTRACT_NAME + "): " + cn.name);
        }
        return 0;
    }

    public static void main(String[] args) throws Exception {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < args.length; i++) {
            Path p = Path.of(args[i]);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int changed = patchClass(cn);
            if (changed > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(p, cw.toByteArray());
            }
            if (i > 0) {
                out.append(' ');
            }
            out.append(changed);
        }
        System.out.println(out);
    }
}
"""


class PatchError(Exception):
    pass


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(
                p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
            )
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_occ_asm(class_blobs: list[bytes], asm_dir: str | None) -> list[tuple[int, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="swarm_p2n_occ_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2nOccultism.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, blob in enumerate(class_blobs):
            p = tmp / f"{idx}.class"
            p.write_bytes(blob)
            cli.append(p.name)
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2nOccultism.java", *cli],
            capture_output=True,
            cwd=tmp,
        )
        if res.returncode != 0:
            raise PatchError(
                "ASM helper failed:\n"
                + res.stdout.decode("utf-8", "replace")
                + res.stderr.decode("utf-8", "replace")
            )
        tokens = res.stdout.decode("utf-8", "replace").split()
        if len(tokens) != len(class_blobs):
            raise PatchError(
                f"ASM helper returned {len(tokens)} statuses for {len(class_blobs)} classes"
            )
        return [(int(tok), (tmp / f"{idx}.class").read_bytes()) for idx, tok in enumerate(tokens)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path} after {retries} attempts: {last_exc}")


def plan_jar(jar_path: Path, asm_dir: str | None) -> tuple[dict[str, bytes], list[str]]:
    name = jar_path.name
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate ZIP entries already present in {name}")
        for entry in names:
            if SIG_RE.match(entry):
                raise PatchError(f"Refusing to modify signed JAR {name} ({entry})")
        name_set = set(names)

        blobs: list[bytes] = []
        for cls in TARGET_CLASSES:
            if cls not in name_set:
                raise PatchError(f"Missing {cls} in {name}")
            blobs.append(zf.read(cls))

        results = run_occ_asm(blobs, asm_dir)
        for cls, (changed, out_bytes) in zip(TARGET_CLASSES, results):
            if changed:
                replacements[cls] = out_bytes
                notes.append(f"guard empty extract in {cls.rsplit('/', 1)[-1]}")

    return replacements, notes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    expected_meta: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    with tempfile.NamedTemporaryFile(
        dir=jar_path.parent, prefix=f".{jar_path.name}.", suffix=".tmp", delete=False
    ) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                ename = info.filename
                if ename in seen:
                    raise PatchError(f"Duplicate entry {ename} in {jar_path.name}")
                seen.add(ename)
                data = replacements.get(ename, zin.read(ename))
                zi = zipfile.ZipInfo(
                    ename, date_time=ENTRY_TIME if ename in replacements else info.date_time
                )
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if ename not in replacements:
                    zi.extra = info.extra
                if zi.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(
                        zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                    )
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                if ename.endswith(".jar") and not info.is_dir():
                    nested_jars.append(ename)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt entry {bad} after writing {jar_path.name}")
            infos = zchk.infolist()
            if len(infos) != len(expected_meta):
                raise PatchError(
                    f"Entry count mismatch in {jar_path.name}: {len(infos)} vs {len(expected_meta)}"
                )
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch on {jar_path.name}!{info.filename}")
            for nj in nested_jars:
                with zipfile.ZipFile(io.BytesIO(zchk.read(nj)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        raise PatchError(f"Corrupt nested jar entry {nj}!{nbad} in {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise PatchError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2n Occultism empty-resource extract patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise PatchError(f"No matching target jar found (expected {OCC_JAR})")
        pending = 0
        for jar in targets:
            replacements, notes = plan_jar(jar, args.asm_dir)
            if not replacements:
                print(f"OK   {jar.name}")
                continue
            if apply_mode:
                rewrite_jar(jar, replacements)
                print(f"FIX  {jar.name}: {'; '.join(notes)}")
            else:
                pending += 1
                print(f"NEED {jar.name}: {'; '.join(notes)}")
        return 1 if (not apply_mode and pending > 0) else 0
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
