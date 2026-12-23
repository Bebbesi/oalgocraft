#!/usr/bin/env python3
"""Idempotent ASM patcher for Mekanism-Suite-26.4.jar creative-tab duplicate guard.

Root cause (MC 26.4 / NeoForge 26.4 / Mekanism 10.8.0):
  CreativeTabDeferredRegister.addToDisplay() emits the default uncharged stack
  first (`custom.addDefault() -> output.accept(item, visibility)`), then calls
  `custom.addItems(...)` (e.g. ItemBlockEnergyCube, ItemBlockExtraEnergyCube,
  ItemEnergized, ItemElectricBow, ItemFreeRunners, ItemMekaSuitArmor,
  IChemicalItem, IFluidItem). When BuildCreativeModeTabContentsEvent fires while
  Mekanism server configs (such as MekanismConfig.tiers) are not loaded (e.g.
  early ConfigSyncPacket or post-disconnect/shutdown packet drain),
  CapableContainerType's capability provider returns null, so
  EnergyContainerType.getFilledVariant() returns an uncharged stack identical
  to the default stack already in the tab. CreativeTabDeferredRegister's
  lambda$addToDisplay$1 then calls output.accept(stack, visibility), causing
  BuildCreativeModeTabContentsEvent.assertNewEntryDoesNotAlreadyExists() to
  throw:
    IllegalArgumentException: Itemstack 1 mekanism:basic_energy_cube already exists in the tab's list
  (and CreativeModeTab$ItemDisplayBuilder throws IllegalStateException).

Fix:
  Guard CreativeTabDeferredRegister.lambda$addToDisplay$1 so it:
    1. Skips null/empty stacks.
    2. For BuildCreativeModeTabContentsEvent, checks getParentEntries() /
       getSearchEntries() matching the TabVisibility before calling accept()
       (zero exception overhead on duplicates).
    3. Wraps output.accept(stack, visibility) in a try/catch for
       IllegalArgumentException and IllegalStateException (covering
       package-private CreativeModeTab$ItemDisplayBuilder duplicates too).
  When server configs ARE loaded, charged variants differ in data components
  and are still added normally with zero gameplay change.

Uses ASM ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS with explicit
StackMapTable FrameNodes only.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_CLASS = "mekanism/common/registration/impl/CreativeTabDeferredRegister.class"
FIXED_DT = (1980, 1, 1, 0, 0, 0)
SIG_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")

ASM_JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class MekanismTabDedupPatch {
    private static final String METHOD_NAME = "lambda$addToDisplay$1";
    private static final String METHOD_DESC =
        "(Lnet/minecraft/world/item/CreativeModeTab$Output;"
        + "Lnet/minecraft/world/item/CreativeModeTab$TabVisibility;"
        + "Lnet/minecraft/world/item/ItemStack;)V";
    private static final String OUTPUT = "net/minecraft/world/item/CreativeModeTab$Output";
    private static final String VIS = "net/minecraft/world/item/CreativeModeTab$TabVisibility";
    private static final String STACK = "net/minecraft/world/item/ItemStack";
    private static final String EVENT = "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent";
    private static final String SORTED_SET = "it/unimi/dsi/fastutil/objects/ObjectSortedSet";

    private static boolean isAlreadyPatched(MethodNode mn) {
        boolean hasParent = false, hasSearch = false, hasIae = false, hasIse = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(EVENT)) {
                if (mi.name.equals("getParentEntries")) hasParent = true;
                if (mi.name.equals("getSearchEntries")) hasSearch = true;
            }
        }
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if ("java/lang/IllegalArgumentException".equals(tcb.type)) hasIae = true;
                if ("java/lang/IllegalStateException".equals(tcb.type)) hasIse = true;
            }
        }
        return hasParent && hasSearch && hasIae && hasIse;
    }

    private static boolean isExpectedOriginal(MethodNode mn) {
        int realInsns = 0;
        boolean hasAccept = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            int op = n.getOpcode();
            if (op < 0) continue;
            realInsns++;
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(OUTPUT)
                    && mi.name.equals("accept")
                    && mi.desc.equals("(L" + STACK + ";L" + VIS + ";)V")) {
                hasAccept = true;
            }
        }
        return hasAccept && realInsns == 5;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: MekanismTabDedupPatch <check|apply> <classFile> [outFile]");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(METHOD_NAME) && mn.desc.equals(METHOD_DESC)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("ERROR: missing " + METHOD_NAME + METHOD_DESC);
            System.exit(2);
        }

        if (isAlreadyPatched(target)) {
            System.out.println("ALREADY_PATCHED");
            if ("apply".equals(mode) && args.length >= 3) {
                Files.write(Paths.get(args[2]), raw);
            }
            System.exit(0);
        }

        if (!isExpectedOriginal(target)) {
            System.err.println("ERROR: unexpected bytecode shape in " + METHOD_NAME + METHOD_DESC);
            System.exit(2);
        }

        if ("check".equals(mode)) {
            System.out.println("NEEDS_PATCH");
            System.exit(1);
        }
        if (!"apply".equals(mode) || args.length < 3) {
            System.err.println("ERROR: invalid args");
            System.exit(2);
        }

        InsnList insns = new InsnList();
        LabelNode lCheckSearch = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatchIae = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        LabelNode lRet = new LabelNode();

        // if (stack == null || stack.isEmpty()) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // if (output instanceof BuildCreativeModeTabContentsEvent ev) {
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, EVENT));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lTryStart));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, EVENT));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (visibility != TabVisibility.SEARCH_TAB_ONLY && ev.getParentEntries().contains(stack)) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, VIS, "SEARCH_TAB_ONLY", "L" + VIS + ";"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCheckSearch));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getParentEntries", "()L" + SORTED_SET + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "contains", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        insns.add(lCheckSearch);
        insns.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{EVENT}, 0, null));
        // if (visibility != TabVisibility.PARENT_TAB_ONLY && ev.getSearchEntries().contains(stack)) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, VIS, "PARENT_TAB_ONLY", "L" + VIS + ";"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lTryStart));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "getSearchEntries", "()L" + SORTED_SET + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "contains", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // try { output.accept(stack, visibility); }
        insns.add(lTryStart);
        insns.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OUTPUT, "accept", "(L" + STACK + ";L" + VIS + ";)V", true));
        insns.add(lTryEnd);
        insns.add(new InsnNode(Opcodes.RETURN));

        // catch (IllegalArgumentException ignored) { return; }
        insns.add(lCatchIae);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalArgumentException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new InsnNode(Opcodes.RETURN));

        // catch (IllegalStateException ignored) { return; }
        insns.add(lCatchIse);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lRet);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.RETURN));

        target.instructions = insns;
        target.tryCatchBlocks = new ArrayList<>();
        target.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIae, "java/lang/IllegalArgumentException"));
        target.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));
        target.localVariables = null;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Paths.get(args[2]), cw.toByteArray());
        System.out.println("PATCHED");
    }
}
"""


def find_asm_jars() -> list[Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "")
    if env_cp:
        jars = [Path(p) for p in env_cp.split(os.pathsep) if p and Path(p).is_file()]
        if jars:
            return jars

    candidates: list[Path] = []
    home = Path.home()
    roots = [
        home / ".gradle" / "caches",
        home / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        Path("C:/oalgocraft/_tools"),
        Path("C:/gradle"),
    ]
    needed = ("asm-9", "asm-tree-9")
    found: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = jar
        if len(found) == len(needed):
            break
    if len(found) == len(needed):
        candidates = [found[k] for k in needed]
    return candidates


def compile_helper(work_dir: Path, asm_jars: list[Path]) -> str:
    src = work_dir / "MekanismTabDedupPatch.java"
    src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
    cp = os.pathsep.join(str(j) for j in asm_jars)
    res = subprocess.run(
        ["javac", "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return os.pathsep.join([str(work_dir), cp])


def is_signature_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(SIG_SUFFIXES)


def is_jij_jar(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def write_deterministic_jar(src_jar: Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir() or is_signature_entry(info.filename):
                continue
            entries[info.filename] = replacements.get(info.filename, zin.read(info.filename))
    for k, v in replacements.items():
        entries[k] = v

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".mek_tab_", suffix=".jar", dir=str(src_jar.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                zi = zipfile.ZipInfo(filename=name, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_STORED if is_jij_jar(name) else zipfile.ZIP_DEFLATED
                zout.writestr(zi, entries[name])
        shutil.move(str(tmp_path), str(src_jar))
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently guard Mekanism CreativeTabDeferredRegister against duplicate stack exceptions."
    )
    parser.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if needs patch, 2 on error.")
    parser.add_argument("jar", type=Path, help="Path to Mekanism-Suite-26.4.jar")
    args = parser.parse_args(argv)

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"ERROR: {TARGET_CLASS} not found in {jar_path}", file=sys.stderr)
                return 2
            cls_bytes = zf.read(TARGET_CLASS)
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid JAR {jar_path}: {exc}", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars()
    if len(asm_jars) < 2:
        print("ERROR: ASM 9.x jars (asm, asm-tree) not found (set OALGO_ASM_CP).", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="mek_tab_patch_") as td:
        work = Path(td)
        cp = compile_helper(work, asm_jars)
        in_cls = work / "in.class"
        out_cls = work / "out.class"
        in_cls.write_bytes(cls_bytes)

        mode = "check" if args.check else "apply"
        cmd = ["java", "-cp", cp, "MekanismTabDedupPatch", mode, str(in_cls)]
        if mode == "apply":
            cmd.append(str(out_cls))
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and "ALREADY_PATCHED" in res.stdout:
            print(f"CHECK_OK: CreativeTabDeferredRegister duplicate guard already patched in {jar_path.name}")
            return 0
        if res.returncode == 1 and args.check:
            print(f"NEEDS_PATCH: CreativeTabDeferredRegister missing duplicate guard in {jar_path.name}")
            return 1
        if res.returncode != 0:
            print(res.stderr.strip() or res.stdout.strip(), file=sys.stderr)
            return 2

        new_bytes = out_cls.read_bytes()
        write_deterministic_jar(jar_path, {TARGET_CLASS: new_bytes})
        print(f"PATCHED: CreativeTabDeferredRegister duplicate guard applied to {jar_path.name}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
