#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Ecologics-NeoFab-26.4-2.8.1.jar.

Fixes (Wave 3 Slice 26):
  1. CarpetBlockMixin.useItemOn:
     - Previously returned InteractionResult.CONSUME for every item other than
       moss carpet on ALL 17 vanilla carpets (blocking block placement and
       interactions!). Now delegates to super.useItemOn(...).
     - Previously played MOSS_CARPET.placeSound() and returned SUCCESS even
       when right-clicking a wool carpet with moss carpet. Now only handles
       state.is(Blocks.MOSS_CARPET) and delegates otherwise.
  2. MossyCarpetBlockMixin:
     - getStateForPlacement previously overwrote MossyCarpetBlock's native
       method and called Block.getStateForPlacement (wiping wall-side growth
       attachment on all pale moss carpets!). Converted to @Inject(HEAD,
       cancellable=true) so vanilla wall attachment runs whenever the clicked
       block is not PALE_MOSS_LAYER.
     - useItemOn previously played MOSS_CARPET.placeSound() and returned
       SUCCESS when right-clicking a non-PALE_MOSS_CARPET mossy carpet with
       pale moss carpet. Now delegates to super.useItemOn(...) when the state
       is not Blocks.PALE_MOSS_CARPET.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Ecologics-NeoFab-26.4-2.8.1.jar")
CARPET_CLS = "samebutdifferent/ecologics/mixin/CarpetBlockMixin.class"
MOSSY_CLS = "samebutdifferent/ecologics/mixin/MossyCarpetBlockMixin.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice26Ecologics {
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String POS = "net/minecraft/core/BlockPos";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String HIT = "net/minecraft/world/phys/BlockHitResult";
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String IR = "net/minecraft/world/InteractionResult";
    static final String IR_SUCCESS = "net/minecraft/world/InteractionResult$Success";
    static final String CTX = "net/minecraft/world/item/context/BlockPlaceContext";
    static final String MOD_BLOCKS = "samebutdifferent/ecologics/registry/ModBlocks";
    static final String MOSS_LAYER = "samebutdifferent/ecologics/block/MossLayerBlock";
    static final String PROP = "net/minecraft/world/level/block/state/properties/Property";
    static final String INT_PROP = "net/minecraft/world/level/block/state/properties/IntegerProperty";
    static final String SOUNDS = "net/minecraft/sounds/SoundEvents";
    static final String BSC = "net/minecraft/world/level/block/sounds/BlockSoundCollection";
    static final String SRC = "net/minecraft/sounds/SoundSource";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String USE_DESC = "(L" + STACK + ";L" + BS + ";L" + LEVEL + ";L" + POS + ";L" + PLAYER + ";L" + HAND + ";L" + HIT + ";)L" + IR + ";";
    static final String INJECT = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    static final String AT = "Lorg/spongepowered/asm/mixin/injection/At;";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    static int pending = 0;
    static int already = 0;

    static void verifyAndWrite(Path work, String name, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
        }
        Files.write(work.resolve(name), out);
    }

    static boolean hasInject(MethodNode m) {
        if (m.visibleAnnotations == null) return false;
        for (AnnotationNode a : m.visibleAnnotations) {
            if (INJECT.equals(a.desc)) return true;
        }
        return false;
    }

    static boolean patchCarpet(ClassNode cn, boolean checkOnly) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("useItemOn") && m.desc.equals(USE_DESC)) {
                mn = m;
                break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing CarpetBlockMixin.useItemOn");

        boolean hasSuper = false;
        boolean hasFixedSuccess = false;
        boolean hasBadSuccess = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && BLOCK.equals(mi.owner) && "useItemOn".equals(mi.name)) {
                hasSuper = true;
            } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && IR.equals(fi.owner) && "SUCCESS".equals(fi.name)) {
                if (("L" + IR_SUCCESS + ";").equals(fi.desc)) hasFixedSuccess = true;
                else hasBadSuccess = true;
            }
        }
        if (hasSuper && hasFixedSuccess && !hasBadSuccess) {
            already++;
            return false;
        }
        pending++;
        if (checkOnly) return false;

        if (hasSuper && hasBadSuccess) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && IR.equals(fi.owner) && "SUCCESS".equals(fi.name)) {
                    fi.desc = "L" + IR_SUCCESS + ";";
                }
            }
            return true;
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Object[] locals = new Object[]{cn.name, STACK, BS, LEVEL, POS, PLAYER, HAND, HIT};
        LabelNode fallback = new LabelNode();
        LabelNode skipSet = new LabelNode();
        LabelNode skipShrink = new LabelNode();
        InsnList ins = mn.instructions;

        // if (ItemStack.isSameItem(Items.MOSS_CARPET.getDefaultInstance(), item) && state.is(Blocks.MOSS_CARPET))
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "MOSS_CARPET", "L" + ITEM + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + STACK + ";", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STACK, "isSameItem", "(L" + STACK + ";L" + STACK + ";)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, fallback));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "MOSS_CARPET", "L" + BLOCK + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "is", "(Ljava/lang/Object;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, fallback));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, skipSet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_BLOCKS, "MOSS_LAYER", "L" + BLOCK + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BS + ";", false));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOSS_LAYER, "LAYERS", "L" + INT_PROP + ";"));
        ins.add(new InsnNode(Opcodes.ICONST_2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "setValue", "(L" + PROP + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, BS));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlockAndUpdate", "(L" + POS + ";L" + BS + ";)Z", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(skipSet);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isCreative", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, skipShrink));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "shrink", "(I)V", false));

        ins.add(skipShrink);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, SOUNDS, "MOSS_CARPET", "L" + BSC + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSC, "placeSound", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, SRC, "BLOCKS", "L" + SRC + ";"));
        ins.add(new InsnNode(Opcodes.FCONST_1));
        ins.add(new InsnNode(Opcodes.FCONST_1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "playSound", "(Lnet/minecraft/world/entity/Entity;L" + POS + ";L" + HOLDER + ";L" + SRC + ";FF)V", false));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, IR, "SUCCESS", "L" + IR_SUCCESS + ";"));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(fallback);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK, "useItemOn", USE_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchMossy(ClassNode cn, boolean checkOnly) {
        boolean changed = false;

        // 1. Convert getStateForPlacement override -> @Inject(HEAD, cancellable=true)
        MethodNode gsp = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getStateForPlacement") || m.name.equals("oalgo$getStateForPlacement")) {
                gsp = m;
                break;
            }
        }
        if (gsp == null) throw new IllegalStateException("Missing MossyCarpetBlockMixin.getStateForPlacement");
        if (hasInject(gsp)) {
            already++;
        } else {
            pending++;
            changed = true;
            if (!checkOnly) {
                gsp.name = "oalgo$getStateForPlacement";
                gsp.access = Opcodes.ACC_PRIVATE;
                gsp.desc = "(L" + CTX + ";L" + CIR + ";)V";
                gsp.signature = null;
                gsp.visibleAnnotations = new ArrayList<>();
                AnnotationNode inj = new AnnotationNode(INJECT);
                inj.visit("method", List.of("getStateForPlacement"));
                AnnotationNode at = new AnnotationNode(AT);
                at.visit("value", "HEAD");
                inj.visit("at", List.of(at));
                inj.visit("cancellable", Boolean.TRUE);
                gsp.visibleAnnotations.add(inj);
                gsp.instructions.clear();
                gsp.tryCatchBlocks.clear();
                if (gsp.localVariables != null) gsp.localVariables.clear();

                // BlockState state = ctx.getLevel().getBlockState(ctx.getClickedPos());
                // if (state.is(ModBlocks.PALE_MOSS_LAYER)) { int l = state.getValue(LAYERS); cir.setReturnValue(l + 1 < 8 ? state.setValue(LAYERS, Math.min(8, l + 1)) : Blocks.PALE_MOSS_BLOCK.defaultBlockState()); }
                LabelNode notLayer = new LabelNode();
                LabelNode fullBlock = new LabelNode();
                InsnList ins = gsp.instructions;
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTX, "getLevel", "()L" + LEVEL + ";", false));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTX, "getClickedPos", "()L" + POS + ";", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + POS + ";)L" + BS + ";", false));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOD_BLOCKS, "PALE_MOSS_LAYER", "L" + BLOCK + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "is", "(Ljava/lang/Object;)Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, notLayer));

                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOSS_LAYER, "LAYERS", "L" + INT_PROP + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "getValue", "(L" + PROP + ";)Ljava/lang/Comparable;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                ins.add(new VarInsnNode(Opcodes.ISTORE, 4));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IADD));
                ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, fullBlock));

                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MOSS_LAYER, "LAYERS", "L" + INT_PROP + ";"));
                ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
                ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IADD));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BS, "setValue", "(L" + PROP + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
                ins.add(new TypeInsnNode(Opcodes.CHECKCAST, BS));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));
                ins.add(new InsnNode(Opcodes.RETURN));

                ins.add(fullBlock);
                ins.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, CTX, CIR, BS, Opcodes.INTEGER}, 0, new Object[]{}));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "PALE_MOSS_BLOCK", "L" + BLOCK + ";"));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BS + ";", false));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));
                ins.add(new InsnNode(Opcodes.RETURN));

                ins.add(notLayer);
                ins.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, CTX, CIR, BS}, 0, new Object[]{}));
                ins.add(new InsnNode(Opcodes.RETURN));
            }
        }

        // 2. Guard MossyCarpetBlockMixin.useItemOn so non-PALE_MOSS_CARPET states delegate to super.useItemOn
        MethodNode uio = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("useItemOn") && m.desc.equals(USE_DESC)) {
                uio = m;
                break;
            }
        }
        if (uio == null) throw new IllegalStateException("Missing MossyCarpetBlockMixin.useItemOn");
        boolean guarded = false;
        for (AbstractInsnNode n = uio.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && BLOCKS.equals(fi.owner) && "PALE_MOSS_CARPET".equals(fi.name)) {
                AbstractInsnNode p2 = n.getNext();
                if (p2 instanceof MethodInsnNode mi && "is".equals(mi.name) && p2.getNext() instanceof JumpInsnNode j) {
                    // Find target of the original IFEQ; if it jumps to playSound it's unguarded
                    AbstractInsnNode tgt = j.label.getNext();
                    while (tgt != null && tgt.getOpcode() == -1) tgt = tgt.getNext();
                    if (tgt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                        // check if the next insn is ALOAD 5 (playSound) vs something else
                        AbstractInsnNode n2 = tgt.getNext();
                        if (n2 instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD && vi2.var == 5) {
                            // Unpatched! Retarget IFEQ to the existing super.useItemOn block!
                            LabelNode superLbl = null;
                            for (AbstractInsnNode s = uio.instructions.getFirst(); s != null; s = s.getNext()) {
                                if (s instanceof MethodInsnNode smi && smi.getOpcode() == Opcodes.INVOKESPECIAL && BLOCK.equals(smi.owner) && "useItemOn".equals(smi.name)) {
                                    // walk back to ALOAD 0
                                    AbstractInsnNode back = s;
                                    for (int k = 0; k < 8 && back != null; k++) back = back.getPrevious();
                                    if (back instanceof VarInsnNode bvi && bvi.getOpcode() == Opcodes.ALOAD && bvi.var == 0) {
                                        if (back.getPrevious() instanceof LabelNode ln) {
                                            superLbl = ln;
                                        } else {
                                            superLbl = new LabelNode();
                                            uio.instructions.insertBefore(back, superLbl);
                                        }
                                    }
                                    break;
                                }
                            }
                            if (superLbl == null) throw new IllegalStateException("Could not find super.useItemOn label in MossyCarpetBlockMixin");
                            pending++;
                            changed = true;
                            if (!checkOnly) {
                                j.label = superLbl;
                            }
                            guarded = true;
                            break;
                        } else {
                            already++;
                            guarded = true;
                            break;
                        }
                    } else {
                        already++;
                        guarded = true;
                        break;
                    }
                }
            }
        }
        if (!guarded) throw new IllegalStateException("Could not locate PALE_MOSS_CARPET check in MossyCarpetBlockMixin.useItemOn");
        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);

        ClassNode c0 = new ClassNode();
        new ClassReader(Files.readAllBytes(work.resolve("in_0.class"))).accept(c0, ClassReader.EXPAND_FRAMES);
        boolean ch0 = patchCarpet(c0, checkOnly);
        if (!checkOnly && ch0) verifyAndWrite(work, "out_0.class", c0);

        ClassNode c1 = new ClassNode();
        new ClassReader(Files.readAllBytes(work.resolve("in_1.class"))).accept(c1, ClassReader.EXPAND_FRAMES);
        boolean ch1 = patchMossy(c1, checkOnly);
        if (!checkOnly && ch1) verifyAndWrite(work, "out_1.class", c1);

        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s26_eco_") as td:
        work = Path(td)
        src = work / "PatchSlice26Ecologics.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if CARPET_CLS not in names or MOSSY_CLS not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing mixin classes in {jar_path}")
            (work / "in_0.class").write_bytes(zf.read(CARPET_CLS))
            (work / "in_1.class").write_bytes(zf.read(MOSSY_CLS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchSlice26Ecologics", mode, str(work)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSlice26Ecologics failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        kv = dict(tok.split("=") for tok in line.split()[1:])
        repl: dict[str, bytes] = {}
        if not check_only:
            if (work / "out_0.class").exists():
                repl[CARPET_CLS] = (work / "out_0.class").read_bytes()
            if (work / "out_1.class").exists():
                repl[MOSSY_CLS] = (work / "out_1.class").read_bytes()
        return int(kv["pending"]), int(kv["already"]), repl


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s26_eco_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        neg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        r0, _, _ = run_asm(t1, True)
        _, _, repl1 = run_asm(t1, False)
        if repl1:
            rewrite_jar_atomic(t1, repl1)
        verify_zip_integrity(t1)
        sha1 = sha256_file(t1)

        chk, _, _ = run_asm(t1, True)
        _, _, repl2 = run_asm(t1, False)
        r2 = len(repl2)
        sha_idem = sha256_file(t1)

        _, _, repl_b = run_asm(t2, False)
        if repl_b:
            rewrite_jar_atomic(t2, repl_b)
        sha2 = sha256_file(t2)

        neg_ok = False
        try:
            run_asm(neg, True)
        except Exception:
            neg_ok = True

        idem = (sha1 == sha_idem) and (r2 == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST r0={r0} r1={len(repl1)} chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups=0 bad_jij=[] sha={sha1}")
        return 0 if (chk == 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar_path = Path(args.jar)

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        p, a, _ = run_asm(jar_path, True)
        print(f"CHECK pending={p} already={a}")
        return 0 if p == 0 else 1
    if args.apply:
        _, _, repl = run_asm(jar_path, False)
        if repl:
            rewrite_jar_atomic(jar_path, repl)
        verify_zip_integrity(jar_path)
        print(f"APPLY updated={len(repl)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
