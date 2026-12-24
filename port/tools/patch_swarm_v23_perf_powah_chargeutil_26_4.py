#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Powah ChargeUtil (#3121 /boost Wave A).

Eliminates ~63.5 MB/min Stream/IntStream/ItemAccess allocation hotspot in:
- `owmii.powah.util.ChargeUtil#chargeItemsInInventory`
- `owmii.powah.util.ChargeUtil#dischargeItemsInInventory`
- `owmii.powah.util.ChargeUtil#chargeItemsInContainer`

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Adds private static `oalgo$transferRange(ResourceHandler, int, int, boolean, long, long, TransactionContext)J`
  using a direct indexed `for (int i = start; i < end; i++)` loop that skips empty slots via
  `handler.getResource(i).isEmpty()` before allocating `ItemAccess.forHandlerIndex(handler, i)`,
  and stops early as soon as `transferred >= totalEnergy`.
- Rewrites `chargeItemsInContainer`, `chargeItemsInInventory`, and `dischargeItemsInInventory` to call
  `oalgo$transferRange` directly with ZERO `IntStream` / `Stream` / `Iterator` allocations.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Powah-26.4.0-alpha.jar")
TARGET_CLASS = "owmii/powah/util/ChargeUtil.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchPowahChargeUtil {
    private static final String OWNER = "owmii/powah/util/ChargeUtil";
    private static final String HELPER_NAME = "oalgo$transferRange";
    private static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String RESOURCE = "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String ENERGY_HANDLER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    private static final String CAP_ENERGY = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    private static final String ITEM_CAP = "net/neoforged/neoforge/capabilities/ItemCapability";
    private static final String CONTAINER = "net/minecraft/world/Container";
    private static final String VANILLA_WRAP = "net/neoforged/neoforge/transfer/item/VanillaContainerWrapper";
    private static final String POWAH_INV = "owmii/powah/lib/logistics/inventory/Inventory";
    private static final String HELPER_DESC = "(L" + RES_HANDLER + ";IIZJJL" + TX_CTX + ";)J";

    private static MethodNode buildTransferRange() {
        // params: 0=handler, 1=start, 2=end, 3=insert(Z), 4-5=maxTransfer(J), 6-7=totalEnergy(J), 8=tx
        // locals: 9-10=transferred(J), 11=i(I), 12=eh(EnergyHandler), 13=remInt(I)
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode retZero = new LabelNode();
        LabelNode loopStart = new LabelNode();
        LabelNode doExtract = new LabelNode();
        LabelNode afterOp = new LabelNode();
        LabelNode loopNext = new LabelNode();
        LabelNode loopEnd = new LabelNode();

        Object[] paramLocals = new Object[]{
            RES_HANDLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.LONG, Opcodes.LONG, TX_CTX
        };
        Object[] loopLocals = new Object[]{
            RES_HANDLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.LONG, Opcodes.LONG, TX_CTX, Opcodes.LONG, Opcodes.INTEGER
        };
        Object[] opLocals = new Object[]{
            RES_HANDLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.LONG, Opcodes.LONG, TX_CTX, Opcodes.LONG, Opcodes.INTEGER,
            ENERGY_HANDLER, Opcodes.INTEGER
        };

        InsnList insns = mn.instructions;
        // if (handler == null || maxTransfer <= 0L || totalEnergy <= 0L || start >= end) return 0L;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, retZero));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 4));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 6));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retZero));

        // long transferred = 0L; (slots 9-10)
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 9));
        // int i = start; (slot 11)
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 11));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));

        // if (handler.getResource(i).isEmpty()) continue;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "getResource", "(I)L" + RESOURCE + ";", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOURCE, "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, loopNext));

        // EnergyHandler eh = ItemAccess.forHandlerIndex(handler, i).getCapability(Capabilities.Energy.ITEM);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forHandlerIndex",
                "(L" + RES_HANDLER + ";I)L" + ITEM_ACCESS + ";", true));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_ENERGY, "ITEM", "L" + ITEM_CAP + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_ACCESS, "getCapability",
                "(L" + ITEM_CAP + ";)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, ENERGY_HANDLER));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, loopNext));

        // int rem = Ints.saturatedCast(Math.min(maxTransfer, totalEnergy - transferred));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 4));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 6));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 9));
        insns.add(new InsnNode(Opcodes.LSUB));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 13));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 13));
        insns.add(new JumpInsnNode(Opcodes.IFLE, loopEnd));

        // int moved = insert ? eh.insert(rem, tx) : eh.extract(rem, tx);
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, doExtract));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 13));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENERGY_HANDLER, "insert", "(IL" + TX_CTX + ";)I", true));
        insns.add(new JumpInsnNode(Opcodes.GOTO, afterOp));

        insns.add(doExtract);
        insns.add(new FrameNode(Opcodes.F_FULL, opLocals.length, opLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 13));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENERGY_HANDLER, "extract", "(IL" + TX_CTX + ";)I", true));

        insns.add(afterOp);
        insns.add(new FrameNode(Opcodes.F_FULL, opLocals.length, opLocals, 1, new Object[]{Opcodes.INTEGER}));
        insns.add(new InsnNode(Opcodes.I2L));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 9));
        insns.add(new InsnNode(Opcodes.LADD));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 9));

        // if (transferred >= totalEnergy) break;
        insns.add(new VarInsnNode(Opcodes.LLOAD, 9));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 6));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFGE, loopEnd));

        insns.add(loopNext);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new IincInsnNode(11, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

        insns.add(loopEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 9));
        insns.add(new InsnNode(Opcodes.LRETURN));

        insns.add(retZero);
        insns.add(new FrameNode(Opcodes.F_FULL, paramLocals.length, paramLocals, 0, new Object[]{}));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LRETURN));
        return mn;
    }

    private static boolean hasValidRetZeroFrame(MethodNode mn) {
        FrameNode lastFrame = null;
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FrameNode fn) lastFrame = fn;
        }
        return lastFrame != null && lastFrame.type == Opcodes.F_FULL
                && lastFrame.local != null && lastFrame.local.size() == 7;
    }

    private static void rewriteChargeItemsInContainer(MethodNode mn) {
        // (Container 0, long maxTransfer 1-2, long totalEnergy 3-4, TransactionContext tx 5)J
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode retLbl = new LabelNode();
        InsnList insns = mn.instructions;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VANILLA_WRAP, "of", "(L" + CONTAINER + ";)L" + RES_HANDLER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "size", "()I", true));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 1));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 7));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 7));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFLE, retLbl));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONTAINER, "setChanged", "()V", true));
        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{RES_HANDLER, Opcodes.LONG}, 0, null));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 7));
        insns.add(new InsnNode(Opcodes.LRETURN));
    }

    private static void rewriteChargeItemsInInventory(MethodNode mn) {
        // (Inventory 0, int start 1, int end 2, long maxTransfer 3-4, long totalEnergy 5-6, TransactionContext tx 7)J
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList insns = mn.instructions;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 3));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        insns.add(new InsnNode(Opcodes.LRETURN));
    }

    private static void rewriteDischargeItemsInInventory(MethodNode mn) {
        // (Inventory 0, long maxTransfer 1-2, long totalEnergy 3-4, TransactionContext tx 5)J
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList insns = mn.instructions;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POWAH_INV, "size", "()I", false));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 1));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
        insns.add(new InsnNode(Opcodes.LRETURN));
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode mCont = null, mInv = null, mDis = null, mHelper = null;
        for (MethodNode mn : cn.methods) {
            if ("chargeItemsInContainer".equals(mn.name) && ("(L" + CONTAINER + ";JJL" + TX_CTX + ";)J").equals(mn.desc)) mCont = mn;
            else if ("chargeItemsInInventory".equals(mn.name) && ("(L" + POWAH_INV + ";IIJJL" + TX_CTX + ";)J").equals(mn.desc)) mInv = mn;
            else if ("dischargeItemsInInventory".equals(mn.name) && ("(L" + POWAH_INV + ";JJL" + TX_CTX + ";)J").equals(mn.desc)) mDis = mn;
            else if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) mHelper = mn;
        }
        if (mCont == null || mInv == null || mDis == null) {
            System.err.println("MISSING_METHODS chargeItemsInContainer/Inventory/discharge");
            System.exit(2);
        }

        boolean alreadyPatched = mHelper != null && hasValidRetZeroFrame(mHelper)
                && callsHelper(mCont) && callsHelper(mInv) && callsHelper(mDis);

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED Powah ChargeUtil (zero-stream indexed loops)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH Powah ChargeUtil");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED Powah ChargeUtil");
                System.exit(0);
            }
            if (mHelper != null) cn.methods.remove(mHelper);
            cn.methods.add(buildTransferRange());
            rewriteChargeItemsInContainer(mCont);
            rewriteChargeItemsInInventory(mInv);
            rewriteDischargeItemsInInventory(mDis);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED Powah ChargeUtil (zero-stream indexed loops)");
            System.exit(0);
        }
        System.exit(2);
    }

    private static boolean callsHelper(MethodNode mn) {
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && OWNER.equals(mi.owner) && HELPER_NAME.equals(mi.name) && HELPER_DESC.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="powah_cu_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchPowahChargeUtil.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchPowahChargeUtil", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
