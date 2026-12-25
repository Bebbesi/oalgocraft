#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for StorageNetwork-Suite-26.4.jar (Wave 4 Slice 24 audit).

Real, proven runtime bugs fixed (missed in Wave 3):
  1. PacketSyncEnergy.lambda$handle$0, PacketSyncFluid.lambda$handle$0,
     SortClientMessage.lambda$handle$0:
     - Null-guards Minecraft.getInstance().level before calling level.getBlockEntity(pos)
       (prevents client NPE during disconnect, dimension transfer, or early login packets).
  2. StackResponseClientMessage.lambda$handle$0:
     - Null-guards Minecraft.getInstance().player and player.containerMenu before calling
       containerMenu.setCarried(stack) (prevents client NPE when player/menu is null).
  3. PacketItemToggle.lambda$handle$0:
     - Adds msg.slot < 0 check alongside existing msg.slot >= slots.size() before
       containerMenu.getSlot(msg.slot) (prevents server IndexOutOfBoundsException).
  4. BlockFacadeMessage.lambda$handle$0:
     - Adds level.hasChunkAt(msg.pos) check before level.getBlockState(msg.pos) (prevents
       remote chunk-load exploit/DoS).
     - Null-guards getTileFacade(...) before calling ITileFacade.setFacade(...).
     - Null-guards msg.blockStateTag before calling blockStateTag.isEmpty() when erase == false.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\StorageNetwork-Suite-26.4.jar")

TARGET_CLASSES = [
    "com/lothrazar/library/packet/PacketSyncEnergy.class",
    "com/lothrazar/library/packet/PacketSyncFluid.class",
    "com/lothrazar/storagenetwork/network/SortClientMessage.class",
    "com/lothrazar/storagenetwork/network/StackResponseClientMessage.class",
    "com/lothrazar/library/packet/PacketItemToggle.class",
    "com/lothrazar/library/packet/BlockFacadeMessage.class",
]

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;

public class PatchSnW4 {
    static final String MARKER = "oalgo$snW4Audit264";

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

    static byte[] patchNullLevelClientPkt(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        String desc = "(L" + cn.name + ";)V";
        MethodNode mn = findMethod(cn, "lambda$handle$0", desc);
        // Insert at HEAD: if (Minecraft.getInstance().level == null) return;
        LabelNode ok = new LabelNode();
        InsnList head = new InsnList();
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
                "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        head.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(ok);
        head.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        mn.instructions.insert(head);
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchStackResponseClient(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "lambda$handle$0",
                "(Lcom/lothrazar/storagenetwork/network/StackResponseClientMessage;)V");
        // Replace body cleanly:
        //   LocalPlayer p = Minecraft.getInstance().player;
        //   if (p == null || p.containerMenu == null) return;
        //   p.containerMenu.setCarried(msg.stack);
        LabelNode ret = new LabelNode();
        InsnList il = new InsnList();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player",
                "Lnet/minecraft/client/player/LocalPlayer;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/LocalPlayer", "containerMenu",
                "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/LocalPlayer", "containerMenu",
                "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stack", "Lnet/minecraft/world/item/ItemStack;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/AbstractContainerMenu",
                "setCarried", "(Lnet/minecraft/world/item/ItemStack;)V", false));
        il.add(ret);
        il.add(new FrameNode(Opcodes.F_NEW, 2,
                new Object[]{cn.name, "net/minecraft/client/player/LocalPlayer"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.instructions.clear();
        mn.instructions.add(il);
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchPacketItemToggle(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "lambda$handle$0",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lcom/lothrazar/library/packet/PacketItemToggle;)V");
        // Original:
        //   aload 1; getfield slot; iload 3; if_icmplt LgetSlot; return
        // Insert before that: aload 1; getfield slot; iflt Lret
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("slot") && fi.desc.equals("I")) {
                AbstractInsnNode il3 = nextReal(fi);
                AbstractInsnNode jmp = il3 != null ? nextReal(il3) : null;
                if (il3 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 3
                        && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLT) {
                    AbstractInsnNode ret = nextReal(ji);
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
                                    4,
                                    new Object[]{
                                        "net/neoforged/neoforge/network/handling/IPayloadContext",
                                        cn.name,
                                        "net/minecraft/server/level/ServerPlayer",
                                        Opcodes.INTEGER
                                    },
                                    0,
                                    new Object[]{}));
                        }
                        AbstractInsnNode anchor = fi.getPrevious();
                        while (anchor != null && (anchor instanceof LineNumberNode || anchor instanceof LabelNode || anchor instanceof FrameNode)) {
                            anchor = anchor.getPrevious();
                        }
                        if (!(anchor instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 1)) {
                            throw new IllegalStateException(cn.name + ": expected aload 1 before getfield slot");
                        }
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slot", "I"));
                        guard.add(new JumpInsnNode(Opcodes.IFLT, retLbl));
                        mn.instructions.insertBefore(anchor, guard);
                        patched = true;
                        break;
                    }
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException(cn.name + ": slot bounds pattern not found");
        }
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchBlockFacadeMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "lambda$handle$0",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lcom/lothrazar/library/packet/BlockFacadeMessage;)V");
        // 1) After `astore 3` (ServerLevel), add `if (!level.hasChunkAt(msg.pos)) return;`
        boolean didChunk = false;
        boolean didTile = false;
        boolean didNbt = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!didChunk && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                LabelNode ok = new LabelNode();
                InsnList chk = new InsnList();
                chk.add(new VarInsnNode(Opcodes.ALOAD, 3));
                chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
                chk.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "Lnet/minecraft/core/BlockPos;"));
                chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                        "hasChunkAt", "(Lnet/minecraft/core/BlockPos;)Z", false));
                chk.add(new JumpInsnNode(Opcodes.IFNE, ok));
                chk.add(new InsnNode(Opcodes.RETURN));
                chk.add(ok);
                chk.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "net/neoforged/neoforge/network/handling/IPayloadContext",
                    cn.name,
                    "net/minecraft/server/level/ServerPlayer",
                    "net/minecraft/server/level/ServerLevel"
                }, 0, new Object[]{}));
                mn.instructions.insert(vi, chk);
                didChunk = true;
            }
            // 2) After `getTileFacade(...)` -> `astore 6`, add `if (tileFacade == null) return;`
            if (!didTile && n instanceof MethodInsnNode mi && mi.name.equals("getTileFacade")) {
                AbstractInsnNode st = nextReal(mi);
                if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == 6) {
                    LabelNode ok = new LabelNode();
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    chk.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                    chk.add(new InsnNode(Opcodes.RETURN));
                    chk.add(ok);
                    chk.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                        "net/neoforged/neoforge/network/handling/IPayloadContext",
                        cn.name,
                        "net/minecraft/server/level/ServerPlayer",
                        "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/world/level/block/state/BlockState",
                        "com/lothrazar/library/core/IBlockFacade",
                        "com/lothrazar/library/core/ITileFacade"
                    }, 0, new Object[]{}));
                    mn.instructions.insert(sv, chk);
                    didTile = true;
                }
            }
            // 3) Before `aload 1; getfield blockStateTag; invokevirtual CompoundTag.isEmpty`, guard != null
            if (!didNbt && n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/CompoundTag")
                    && mi.name.equals("isEmpty") && mi.desc.equals("()Z")) {
                AbstractInsnNode jmp = nextReal(mi);
                if (jmp instanceof JumpInsnNode ifne && ifne.getOpcode() == Opcodes.IFNE) {
                    LabelNode notNull = new LabelNode();
                    InsnList chk = new InsnList();
                    chk.add(new InsnNode(Opcodes.DUP));
                    chk.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
                    chk.add(new InsnNode(Opcodes.POP));
                    chk.add(new JumpInsnNode(Opcodes.GOTO, ifne.label));
                    chk.add(notNull);
                    chk.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                        "net/neoforged/neoforge/network/handling/IPayloadContext",
                        cn.name,
                        "net/minecraft/server/level/ServerPlayer",
                        "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/world/level/block/state/BlockState",
                        "com/lothrazar/library/core/IBlockFacade",
                        "com/lothrazar/library/core/ITileFacade"
                    }, 1, new Object[]{"net/minecraft/nbt/CompoundTag"}));
                    mn.instructions.insertBefore(mi, chk);
                    didNbt = true;
                }
            }
        }
        if (!didChunk || !didTile || !didNbt) {
            throw new IllegalStateException(cn.name + ": pattern missing chunk=" + didChunk + " tile=" + didTile + " nbt=" + didNbt);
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
            "com/lothrazar/library/packet/PacketSyncEnergy.class",
            "com/lothrazar/library/packet/PacketSyncFluid.class",
            "com/lothrazar/storagenetwork/network/SortClientMessage.class",
            "com/lothrazar/storagenetwork/network/StackResponseClientMessage.class",
            "com/lothrazar/library/packet/PacketItemToggle.class",
            "com/lothrazar/library/packet/BlockFacadeMessage.class",
        };
        for (int i = 0; i < targets.length; i++) {
            String rel = targets[i];
            byte[] src = Files.readAllBytes(inDir.resolve(rel));
            byte[] dst = switch (i) {
                case 0, 1, 2 -> patchNullLevelClientPkt(src);
                case 3 -> patchStackResponseClient(src);
                case 4 -> patchPacketItemToggle(src);
                case 5 -> patchBlockFacadeMessage(src);
                default -> throw new AssertionError();
            };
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
    with tempfile.TemporaryDirectory(prefix="sn_w4_") as td:
        work = Path(td)
        src = work / "PatchSnW4.java"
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
            [java, "-cp", f"{asm_cp};{cls}", "PatchSnW4", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchSnW4 failed:\n{r.stdout}\n{r.stderr}")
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
    with tempfile.TemporaryDirectory(prefix="sn_w4_st_") as td:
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
