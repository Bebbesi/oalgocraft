#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Storage-Addons-Suite-26.4.jar (Wave 4 Slice 24 audit).

Real, proven runtime bugs fixed (missed in Wave 3):
  1. StorageDrawers BlockEntityDrawers.syncClientCount(int, int):
     - Checked `if (getLevel() != null && getLevel().isClientSide()) return;`, so when
       getLevel() == null it fell straight through to `(ServerLevel) getLevel()` and threw
       NullPointerException inside ChameleonNetworking.sendToPlayersNear(...).
       Fixed to `if (getLevel() == null || getLevel().isClientSide()) return;` (matches sibling
       BlockEntityDrawersComp$GroupData.onAmountChanged).
  2. Pipez C2S packet handlers (CycleDistributionMessage, CycleFilterModeMessage,
     CycleRedstoneModeMessage, EditFilterMessage, RemoveFilterMessage, UpdateFilterMessage):
     - Bounds-checks `this.index < 0 || this.index >= pipeTypes.length` before indexing
       `pipe.getPipeTypes()[this.index]` (prevents server ArrayIndexOutOfBoundsException on
       invalid/spoofed packets; UpdateFilterMessage previously only checked `>= length`).
  3. Tom's Simple Storage updateServer() (InventoryCableConnectorBlockEntity,
     InventoryConnectorBlockEntity, InventoryInterfaceBlockEntity, LevelEmitterBlockEntity,
     OpenCrateBlockEntity, StorageTerminalBlockEntity):
     - Replaces `Math.abs(worldPosition.hashCode()) % N` with `(worldPosition.hashCode() & 0x7FFFFFFF) % N`
       because `Math.abs(Integer.MIN_VALUE)` stays negative, permanently disabling periodic
       server ticks for BlockPos coordinates whose hashCode is Integer.MIN_VALUE.

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier). Preserves ZIP_STORED on any nested JARs.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Storage-Addons-Suite-26.4.jar")

TARGET_CLASSES = [
    "com/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityDrawers.class",
    "de/maxhenkel/pipez/net/CycleDistributionMessage.class",
    "de/maxhenkel/pipez/net/CycleFilterModeMessage.class",
    "de/maxhenkel/pipez/net/CycleRedstoneModeMessage.class",
    "de/maxhenkel/pipez/net/EditFilterMessage.class",
    "de/maxhenkel/pipez/net/RemoveFilterMessage.class",
    "de/maxhenkel/pipez/net/UpdateFilterMessage.class",
    "com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class",
    "com/tom/storagemod/block/entity/InventoryConnectorBlockEntity.class",
    "com/tom/storagemod/block/entity/InventoryInterfaceBlockEntity.class",
    "com/tom/storagemod/block/entity/LevelEmitterBlockEntity.class",
    "com/tom/storagemod/block/entity/OpenCrateBlockEntity.class",
    "com/tom/storagemod/block/entity/StorageTerminalBlockEntity.class",
]

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchSaW4 {
    static final String MARKER = "oalgo$saW4Audit264";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (MARKER.equals(mn.name) && "()V".equals(mn.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static byte[] toBytes(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] out = cw.toByteArray();
        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : v.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static byte[] patchDrawersSyncClientCount(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "syncClientCount", "(II)V");
        // Original:
        //   aload 0; invokevirtual getLevel; ifnull Lsend
        //   aload 0; invokevirtual getLevel; invokevirtual isClientSide; ifeq Lsend
        //   return
        // Fix: redirect the ifnull to the return instruction so null level returns immediately.
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getLevel")) {
                AbstractInsnNode j = nextReal(mi);
                if (j instanceof JumpInsnNode ifnull && ifnull.getOpcode() == Opcodes.IFNULL) {
                    // Confirm next block ends in isClientSide -> ifeq -> return
                    AbstractInsnNode cur = nextReal(ifnull);
                    for (int k = 0; k < 5 && cur != null; k++, cur = nextReal(cur)) {
                        if (cur instanceof MethodInsnNode m2 && m2.name.equals("isClientSide")) {
                            AbstractInsnNode j2 = nextReal(m2);
                            if (j2 instanceof JumpInsnNode ifeq && ifeq.getOpcode() == Opcodes.IFEQ) {
                                AbstractInsnNode ret = nextReal(ifeq);
                                if (ret != null && ret.getOpcode() == Opcodes.RETURN) {
                                    AbstractInsnNode insertPos = ret;
                                    boolean hasFrame = false;
                                    for (AbstractInsnNode p = ret.getPrevious(); p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode); p = p.getPrevious()) {
                                        insertPos = p;
                                        if (p instanceof FrameNode) hasFrame = true;
                                    }
                                    LabelNode retLbl = new LabelNode();
                                    mn.instructions.insertBefore(insertPos, retLbl);
                                    if (!hasFrame) {
                                        mn.instructions.insertBefore(insertPos, new FrameNode(
                                                Opcodes.F_NEW,
                                                3,
                                                new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER},
                                                0,
                                                new Object[]{}));
                                    }
                                    ifnull.label = retLbl;
                                    patched = true;
                                    break;
                                }
                            }
                        }
                    }
                    if (patched) break;
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException(cn.name + ": getLevel() ifnull fallthrough pattern not found");
        }
        addMarker(cn);
        return toBytes(cn);
    }

    /**
     * The locals of `frame` plus those stored right after a cast before `end`. Three of four handlers store the
     * container after their last frame; without it the JVM refuses the class (VerifyError on `aload 3`).
     */
    static Object[] localsBefore(FrameNode frame, AbstractInsnNode end) {
        List<Object> locals = new ArrayList<>(frame.local);
        for (AbstractInsnNode n = frame; n != end; n = n.getNext()) {
            if (!(n instanceof TypeInsnNode cast) || cast.getOpcode() != Opcodes.CHECKCAST) continue;
            if (!(nextReal(n) instanceof VarInsnNode store) || store.getOpcode() != Opcodes.ASTORE) continue;
            while (locals.size() <= store.var) locals.add(Opcodes.TOP);
            locals.set(store.var, cast.desc);
        }
        return locals.toArray();
    }

    /** Fixes classes that an older version of this script patched with a frame that lacks the container. */
    static byte[] repairPipezFrame(ClassNode cn) {
        MethodNode mn = findMethod(cn, "executeServerSide",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        FrameNode before = null;
        AbstractInsnNode call = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.name.equals("oalgo$safePipeType")) call = n;
            if (!(n instanceof FrameNode frame)) continue;
            if (call == null) {
                before = frame;
                continue;
            }
            List<Object> wanted = Arrays.asList(localsBefore(before, call));
            if (frame.local.equals(wanted)) return null;
            frame.local = new ArrayList<>(wanted);
            return toBytes(cn);
        }
        return null;
    }

    static byte[] patchPipezMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return repairPipezFrame(cn);

        String pipeTypeOwner = "de/maxhenkel/pipez/blocks/tileentity/types/PipeType";
        String pipeTypeArrDesc = "[L" + pipeTypeOwner + ";";
        String helperName = "oalgo$safePipeType";
        String helperDesc = "(" + pipeTypeArrDesc + "I)L" + pipeTypeOwner + ";";

        MethodNode mn = findMethod(cn, "executeServerSide",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");

        // Replace `aaload` immediately following `getfield this.index` with helper call,
        // then null-check the returned PipeType and return if null!
        // Works cleanly for all 6 Pipez messages (including EditFilterMessage which keeps `this` on stack
        // and UpdateFilterMessage which already checks `>= length`).
        boolean patched = false;
        if (cn.name.endsWith("/UpdateFilterMessage")) {
            // UpdateFilterMessage already has `aload 4; ... iload; aload 4; arraylength; if_icmplt L; return`
            // Insert `aload 0; getfield index; iflt Lret` before `aload 0; getfield index; aload 4; arraylength`.
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.ARRAYLENGTH) {
                    AbstractInsnNode j = nextReal(n);
                    if (j instanceof JumpInsnNode iflt && iflt.getOpcode() == Opcodes.IF_ICMPLT) {
                        AbstractInsnNode ret = nextReal(iflt);
                        if (ret != null && ret.getOpcode() == Opcodes.RETURN) {
                            AbstractInsnNode insertPos = ret;
                            boolean hasFrame = false;
                            for (AbstractInsnNode p = ret.getPrevious(); p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode); p = p.getPrevious()) {
                                insertPos = p;
                                if (p instanceof FrameNode) hasFrame = true;
                            }
                            LabelNode retLbl = new LabelNode();
                            mn.instructions.insertBefore(insertPos, retLbl);
                            if (!hasFrame) {
                                mn.instructions.insertBefore(insertPos, new FrameNode(
                                        Opcodes.F_NEW,
                                        5,
                                        new Object[]{
                                            cn.name,
                                            "net/neoforged/neoforge/network/handling/IPayloadContext",
                                            "net/minecraft/server/level/ServerPlayer",
                                            "de/maxhenkel/pipez/gui/IPipeContainer",
                                            pipeTypeArrDesc
                                        },
                                        0,
                                        new Object[]{}));
                            }
                            InsnList neg = new InsnList();
                            neg.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            neg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
                            neg.add(new JumpInsnNode(Opcodes.IFLT, retLbl));
                            // Insert before `aload 0; getfield index; aload 4; arraylength`
                            // Locate the `aload 0` two/three real insns before ARRAYLENGTH
                            AbstractInsnNode anchor = n;
                            for (int back = 0; back < 4 && anchor != null; back++) {
                                anchor = anchor.getPrevious();
                                while (anchor != null && (anchor instanceof LineNumberNode || anchor instanceof LabelNode || anchor instanceof FrameNode)) {
                                    anchor = anchor.getPrevious();
                                }
                                if (anchor instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                                    break;
                                }
                            }
                            if (anchor == null) throw new IllegalStateException(cn.name + ": anchor not found");
                            mn.instructions.insertBefore(anchor, neg);
                            patched = true;
                            break;
                        }
                    }
                }
            }
        } else {
            // Add helper method: return (idx >= 0 && idx < types.length) ? types[idx] : null;
            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    helperName, helperDesc, null, null);
            LabelNode oob = new LabelNode();
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, oob));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFLT, oob));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
            helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, oob));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            helper.instructions.add(new InsnNode(Opcodes.AALOAD));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            helper.instructions.add(oob);
            helper.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{pipeTypeArrDesc, Opcodes.INTEGER}, 0, new Object[]{}));
            helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);

            // Find `getfield index; aaload` and replace `aaload` with `invokestatic oalgo$safePipeType`
            // plus `dup; ifnonnull Lcont; pop; (pop if EditFilterMessage); return; Lcont:`
            boolean isEdit = cn.name.endsWith("/EditFilterMessage");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals(cn.name) && fi.name.equals("index") && fi.desc.equals("I")) {
                    AbstractInsnNode nxt = nextReal(fi);
                    if (nxt != null && nxt.getOpcode() == Opcodes.AALOAD) {
                        // Use the exact local types from the preceding expanded FrameNode (4 locals: [this, ctx, ServerPlayer, ExtractContainer]).
                        FrameNode prevFrame = null;
                        for (AbstractInsnNode p = nxt.getPrevious(); p != null; p = p.getPrevious()) {
                            if (p instanceof FrameNode fn) { prevFrame = fn; break; }
                        }
                        if (prevFrame == null || prevFrame.local == null) {
                            throw new IllegalStateException(cn.name + ": missing preceding expanded FrameNode");
                        }
                        Object[] locals = localsBefore(prevFrame, nxt);
                        Object[] stack = isEdit
                                ? new Object[]{cn.name, pipeTypeOwner}
                                : new Object[]{pipeTypeOwner};

                        LabelNode cont = new LabelNode();
                        InsnList repl = new InsnList();
                        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
                        repl.add(new InsnNode(Opcodes.DUP));
                        repl.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
                        repl.add(new InsnNode(Opcodes.POP));
                        if (isEdit) {
                            repl.add(new InsnNode(Opcodes.POP));
                        }
                        repl.add(new InsnNode(Opcodes.RETURN));
                        repl.add(cont);
                        repl.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack));
                        mn.instructions.insertBefore(nxt, repl);
                        mn.instructions.remove(nxt);
                        patched = true;
                        break;
                    }
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException(cn.name + ": pipeTypes[index] pattern not found");
        }
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchTomHashAbs(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "updateServer", "()V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Math") && mi.name.equals("abs") && mi.desc.equals("(I)I")) {
                // Verify preceding real insn is BlockPos.hashCode()
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode || prev instanceof FrameNode)) {
                    prev = prev.getPrevious();
                }
                if (prev instanceof MethodInsnNode pm && pm.name.equals("hashCode") && pm.desc.equals("()I")) {
                    InsnList repl = new InsnList();
                    repl.add(new LdcInsnNode(Integer.MAX_VALUE));
                    repl.add(new InsnNode(Opcodes.IAND));
                    mn.instructions.insertBefore(n, repl);
                    mn.instructions.remove(n);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException(cn.name + ": expected 1 Math.abs(hashCode()) in updateServer(), found " + patched);
        }
        addMarker(cn);
        return toBytes(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        int pending = 0;

        String[] targets = {
            "com/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityDrawers.class",
            "de/maxhenkel/pipez/net/CycleDistributionMessage.class",
            "de/maxhenkel/pipez/net/CycleFilterModeMessage.class",
            "de/maxhenkel/pipez/net/CycleRedstoneModeMessage.class",
            "de/maxhenkel/pipez/net/EditFilterMessage.class",
            "de/maxhenkel/pipez/net/RemoveFilterMessage.class",
            "de/maxhenkel/pipez/net/UpdateFilterMessage.class",
            "com/tom/storagemod/block/entity/InventoryCableConnectorBlockEntity.class",
            "com/tom/storagemod/block/entity/InventoryConnectorBlockEntity.class",
            "com/tom/storagemod/block/entity/InventoryInterfaceBlockEntity.class",
            "com/tom/storagemod/block/entity/LevelEmitterBlockEntity.class",
            "com/tom/storagemod/block/entity/OpenCrateBlockEntity.class",
            "com/tom/storagemod/block/entity/StorageTerminalBlockEntity.class",
        };
        for (int i = 0; i < targets.length; i++) {
            String rel = targets[i];
            byte[] src = Files.readAllBytes(inDir.resolve(rel));
            byte[] dst;
            if (i == 0) dst = patchDrawersSyncClientCount(src);
            else if (i <= 6) dst = patchPipezMessage(src);
            else dst = patchTomHashAbs(src);
            if (dst != null) {
                pending++;
                if ("apply".equals(mode)) {
                    Path out = outDir.resolve(rel);
                    Files.createDirectories(out.getParent());
                    Files.write(out, dst);
                }
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_patcher(jar_path: Path, mode: str) -> tuple[int, dict[str, bytes]]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="sa_w4_") as td:
        work = Path(td)
        src = work / "PatchSaW4.java"
        cls = work / "cls"
        in_dir = work / "in"
        out_dir = work / "out"
        cls.mkdir()
        in_dir.mkdir()
        out_dir.mkdir()
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        r = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    raise RuntimeError(f"Missing target class in {jar_path.name}: {tc}")
                dst = in_dir / tc
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(tc))
        r = subprocess.run(
            [java, "-cp", f"{asm_cp};{cls}", "PatchSaW4", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchSaW4 failed:\n{r.stdout}\n{r.stderr}")
        pending = 0
        for line in r.stdout.splitlines():
            if line.startswith("PENDING="):
                pending = int(line.split("=", 1)[1].strip())
        repl: dict[str, bytes] = {}
        if mode == "apply":
            for tc in TARGET_CLASSES:
                p = out_dir / tc
                if p.exists():
                    repl[tc] = p.read_bytes()
        return pending, repl


def check_jar(jar_path: Path) -> int:
    pending, _ = _run_patcher(jar_path, "check")
    if pending == 0:
        print(f"CHECK {jar_path.name}: OK (0 pending)")
        return 0
    print(f"CHECK {jar_path.name}: PENDING ({pending} classes)")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, repl = _run_patcher(jar_path, "apply")
    if pending == 0 or not repl:
        print(f"APPLY {jar_path.name}: already up-to-date (0 pending)")
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched {len(repl)} entries (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="sa_w4_st_") as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = check_jar(a) == 1
        assert apply_jar(a) == 0
        sha1 = sha256_file(a)
        assert check_jar(a) == 0
        assert apply_jar(a) == 0
        sha2 = sha256_file(a)
        idem = sha1 == sha2
        assert apply_jar(b) == 0
        det = sha1 == sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
            bad_jij = [
                i.filename for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
