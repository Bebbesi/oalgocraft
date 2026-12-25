#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for hexerei-26.4.jar (Wave 3 Slice 15).

Fixes proven P0/P1 bugs verified in bytecode & MC 26.4 APIs:
  1. `BookOfShadowsAltarTile.tickBook(ItemStack, boolean)`: guards all 3 `this.currentBook =
     itemHandler.getStackInSlot(0).get(BOOK)` overwrites with `if (!fromItem)` so handheld Books
     of Shadows do not immediately wipe `currentBook` to null and close on tick 1.
  2. `BookOfShadowsAltarTile.removeItemNoUpdate`, `CofferTile.removeItemNoUpdate`,
     `BroomStandTile.removeItemNoUpdate`: saves previous stack before clearing the slot instead
     of always returning `ItemStack.EMPTY` (prevents voiding items).
  3. `OwlCourierSendScreen$ListButton.isValidClickButton(int)`: SDL3 left button `1` instead of `0`.
  4. `MixingCauldronScreen.mouseClicked(MouseButtonEvent, boolean)`: SDL3 `showRecipe` `1` (left)
     and `showUses` `3` (right) instead of `0`/`1`, and gates dump click on button `1`.
  5. `BookWritableTextBox$Client.keyPressed(int)`: remaps legacy GLFW switch codes
     (257, 335, 259, 261-265, 268, 269) to SDL3 scancodes (40, 88, 42, 76, 79-82, 74, 77), sorted
     ascending per JVM `lookupswitch` rules.
  6. `CrowWhitelistEvent`:
     - `selectBlockPosition(InputEvent$MouseButton$Pre)`: right-click release `3` instead of `1`.
     - `selectBlockPosition(RightClickBlock)`: checks `whiteListingCrow != null` before the
       `MAIN_HAND / else setUseBlock(FALSE)` branch so client offhand block interactions work.
  7. `AbstractCandleBlockMixin.extinguish`: null-checks `CandleTile` and calls `ci.cancel()` so
     vanilla `AbstractCandleBlock.extinguish` does not run a second time.
  8. `KeyboardHandlerMixin.beforeKeyPress`: cancels only when `(action == 1 || action == 2)` and
     `writable.client.keyPressed(...)` returned true (stops eating key-release events).
  9. `Candle.useItemOn` (Fire Charge branch): lights candles where `hasCandle == true` (not `!`).
     `Candle.setPlacedBy`: assigns `DYED_COLOR` to `candles.get(i)` instead of `candles.get(0)`.
 10. `MixingCauldron.useItemOn`:
     - Sigil placement uses `stack.copyWithCount(1)` instead of mutating live held stack with
       `stack.setCount(1)` (stops deleting extra sigils in stack).
     - Potion bottle fill checks `cauldronFluid.getAmount() >= 250` (stops infinite potion dupe).
 11. `MixingCauldronTile.craft`:
     - Fixes `FluidMixingRecipe` heat check jump so `!needsHeat` bypasses the `LIT` property check
       above unlit furnaces/campfires/candles.
     - Replaces `new FluidStack(output.getFluid(), amount)` with `output.copyWithAmount(amount)` to
       preserve fluid components.
 12. `HerbJarTile`:
     - `loadFromTag`: decodes `DyeColor` from `tag.get("DyeColor")` with `.result()` instead of
       `getCompoundOrEmpty("DyeColor")` + `getOrThrow()` (stops `IllegalStateException` crash on
       every dyed jar reload/sync).
     - `takeItems`: clamps taken count to `getCount()` instead of `getMaxStackSize()` (stops dupe).
 13. `DryingRackTile`:
     - `getNumberOfItems`: loops `< 3` instead of `< 8` (stops `IndexOutOfBoundsException`).
     - `removeItem`: checks `index == 0 / 1 / 2` instead of `0 / 0 / 0`.
 14. `CandleDipperTile.lambda$craft$1`: removes premature `dipperSlot.state = NON` reset inside
     the multi-recipe loop (post-loop cleanup already handles unmatched slots).
 15. `OwlCourierDepotTile.save` & `SageBurningPlateTile.save`: delegates to `saveToTag(tag, reg)`
     instead of returning an empty `CompoundTag`.
 16. Assets: remaps missing `hexerei:block/altar_bottom` in
     `assets/hexerei/models/block/book_of_shadows_altar_{main,corner,end}.json` to existing
     `hexerei:block/altar_top` (`"1"`) and `hexerei:block/altar_particle` (`"particle"`).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\hexerei-26.4.jar")

TARGET_CLASSES = (
    "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class",
    "net/joefoxe/hexerei/tileentity/CofferTile.class",
    "net/joefoxe/hexerei/tileentity/BroomStandTile.class",
    "net/joefoxe/hexerei/screen/OwlCourierSendScreen$ListButton.class",
    "net/joefoxe/hexerei/screen/MixingCauldronScreen.class",
    "net/joefoxe/hexerei/data/books/BookWritableTextBox$Client.class",
    "net/joefoxe/hexerei/events/CrowWhitelistEvent.class",
    "net/joefoxe/hexerei/mixin/AbstractCandleBlockMixin.class",
    "net/joefoxe/hexerei/mixin/KeyboardHandlerMixin.class",
    "net/joefoxe/hexerei/block/custom/Candle.class",
    "net/joefoxe/hexerei/block/custom/MixingCauldron.class",
    "net/joefoxe/hexerei/tileentity/MixingCauldronTile.class",
    "net/joefoxe/hexerei/tileentity/HerbJarTile.class",
    "net/joefoxe/hexerei/tileentity/DryingRackTile.class",
    "net/joefoxe/hexerei/tileentity/CandleDipperTile.class",
    "net/joefoxe/hexerei/tileentity/OwlCourierDepotTile.class",
    "net/joefoxe/hexerei/tileentity/SageBurningPlateTile.class",
)

ALTAR_MODELS = (
    "assets/hexerei/models/block/book_of_shadows_altar_main.json",
    "assets/hexerei/models/block/book_of_shadows_altar_corner.json",
    "assets/hexerei/models/block/book_of_shadows_altar_end.json",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS15Hexerei {
    static final String M_REFRESH_BOOK = "oalgo$refreshCurrentBook";
    static final String M_TAKE_SLOT = "oalgo$takeSlot";
    static final String M_EXT_CANCEL = "oalgo$extinguishAndCancel";
    static final String M_POTION_AMT = "oalgo$isPotionWithAmount";
    static final String M_READ_DYE = "oalgo$readDyeColor";
    static final String F_S15 = "oalgo$s15Patched";

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (f.name.equals(name)) return true;
        return false;
    }

    static void addMarkerField(ClassNode cn) {
        if (!hasField(cn, F_S15)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                F_S15, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static boolean isIconst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        int op = n.getOpcode();
        if (val >= -1 && val <= 5) return op == Opcodes.ICONST_0 + val;
        if (n instanceof IntInsnNode ii) return ii.operand == val;
        return false;
    }

    static void setIconst(InsnList list, AbstractInsnNode target, int val) {
        AbstractInsnNode rep = (val >= -1 && val <= 5)
            ? new InsnNode(Opcodes.ICONST_0 + val)
            : new IntInsnNode(Opcodes.BIPUSH, val);
        list.set(target, rep);
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static byte[] patchAltar(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_REFRESH_BOOK)) return null;
        if (checkOnly) return new byte[0];

        // 1) tickBook: replace all `this.currentBook = this.itemHandler.getStackInSlot(0).get(BOOK)` with helper guarded by !fromItem
        MethodNode tick = findMethod(cn, "tickBook", "(Lnet/minecraft/world/item/ItemStack;Z)V");
        int count = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof FieldInsnNode pf && pf.getOpcode() == Opcodes.PUTFIELD
                && pf.owner.equals(cn.name) && pf.name.equals("currentBook")) {
                AbstractInsnNode a7 = prevReal(pf); // checkcast BookData
                AbstractInsnNode a6 = prevReal(a7); // invokevirtual ItemStack.get
                AbstractInsnNode a5 = prevReal(a6); // getstatic ModDataComponents.BOOK
                AbstractInsnNode a4 = prevReal(a5); // invokevirtual getStackInSlot
                AbstractInsnNode a3 = prevReal(a4); // iconst_0
                AbstractInsnNode a2 = prevReal(a3); // getfield itemHandler
                AbstractInsnNode a1 = prevReal(a2); // aload_0 (for getfield itemHandler)
                AbstractInsnNode a0 = prevReal(a1); // aload_0 (for putfield currentBook)
                if (a0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                    && a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 0
                    && a2 instanceof FieldInsnNode gf && gf.name.equals("itemHandler")
                    && isIconst(a3, 0)
                    && a4 instanceof MethodInsnNode m4 && m4.name.equals("getStackInSlot")
                    && a5 instanceof FieldInsnNode f5 && f5.name.equals("BOOK")
                    && a6 instanceof MethodInsnNode m6 && m6.name.equals("get")
                    && a7 instanceof TypeInsnNode t7 && t7.getOpcode() == Opcodes.CHECKCAST) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, M_REFRESH_BOOK,
                        "(L" + cn.name + ";Z)V", false));
                    tick.instructions.insertBefore(a0, rep);
                    for (AbstractInsnNode rem : new AbstractInsnNode[]{a0, a1, a2, a3, a4, a5, a6, a7, pf}) {
                        tick.instructions.remove(rem);
                    }
                    count++;
                }
            }
            n = nx;
        }
        if (count != 2) throw new IllegalStateException("Expected 2 unguarded currentBook overwrites in tickBook, got " + count);

        // private static void oalgo$refreshCurrentBook(BookOfShadowsAltarTile self, boolean fromItem)
        MethodNode mRef = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_REFRESH_BOOK, "(L" + cn.name + ";Z)V", null, null);
        LabelNode lEnd = new LabelNode();
        mRef.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mRef.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        mRef.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRef.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRef.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemHandler", "Lnet/joefoxe/hexerei/util/itemhandler/ItemStackHandler;"));
        mRef.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mRef.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/joefoxe/hexerei/util/itemhandler/ItemStackHandler", "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        mRef.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/joefoxe/hexerei/item/ModDataComponents", "BOOK", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        mRef.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        mRef.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/joefoxe/hexerei/item/data_components/BookData"));
        mRef.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentBook", "Lnet/joefoxe/hexerei/item/data_components/BookData;"));
        mRef.instructions.add(lEnd);
        mRef.instructions.add(fNew(new Object[]{cn.name, Opcodes.INTEGER}, new Object[]{}));
        mRef.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mRef);

        // 2) removeItemNoUpdate fix
        patchRemoveItemNoUpdate(cn, "itemHandler");
        return emitVerified(cn);
    }

    static byte[] patchRemoveOnly(byte[] data, String handlerField, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_TAKE_SLOT)) return null;
        if (checkOnly) return new byte[0];
        patchRemoveItemNoUpdate(cn, handlerField);
        return emitVerified(cn);
    }

    static void patchRemoveItemNoUpdate(ClassNode cn, String handlerField) {
        MethodNode mn = findMethod(cn, "removeItemNoUpdate", "(I)Lnet/minecraft/world/item/ItemStack;");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mSet && mSet.name.equals("setStackInSlot")
                && mSet.owner.equals("net/joefoxe/hexerei/util/itemhandler/ItemStackHandler")) {
                AbstractInsnNode s3 = prevReal(mSet); // EMPTY
                AbstractInsnNode s2 = prevReal(s3);   // iload_1
                AbstractInsnNode s1 = prevReal(s2);   // getfield handler
                AbstractInsnNode s0 = prevReal(s1);   // aload_0
                AbstractInsnNode g0 = nextReal(mSet); // aload_0
                AbstractInsnNode g1 = nextReal(g0);   // getfield handler
                AbstractInsnNode g2 = nextReal(g1);   // iload_1
                AbstractInsnNode g3 = nextReal(g2);   // invokevirtual getStackInSlot
                if (s0 instanceof VarInsnNode && s1 instanceof FieldInsnNode fs && fs.name.equals(handlerField)
                    && s2 instanceof VarInsnNode && s3 instanceof FieldInsnNode fe && fe.name.equals("EMPTY")
                    && g0 instanceof VarInsnNode && g1 instanceof FieldInsnNode fg && fg.name.equals(handlerField)
                    && g2 instanceof VarInsnNode && g3 instanceof MethodInsnNode mg && mg.name.equals("getStackInSlot")) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, handlerField, "Lnet/joefoxe/hexerei/util/itemhandler/ItemStackHandler;"));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, M_TAKE_SLOT,
                        "(Lnet/joefoxe/hexerei/util/itemhandler/ItemStackHandler;I)Lnet/minecraft/world/item/ItemStack;", false));
                    mn.instructions.insertBefore(s0, rep);
                    for (AbstractInsnNode rem : new AbstractInsnNode[]{s0, s1, s2, s3, mSet, g0, g1, g2, g3}) {
                        mn.instructions.remove(rem);
                    }
                    patched++;
                    break;
                }
            }
            n = nx;
        }
        if (patched != 1) throw new IllegalStateException("Expected setStackInSlot+getStackInSlot in " + cn.name + ".removeItemNoUpdate");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_TAKE_SLOT, "(Lnet/joefoxe/hexerei/util/itemhandler/ItemStackHandler;I)Lnet/minecraft/world/item/ItemStack;", null, null);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/joefoxe/hexerei/util/itemhandler/ItemStackHandler", "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/joefoxe/hexerei/util/itemhandler/ItemStackHandler", "setStackInSlot", "(ILnet/minecraft/world/item/ItemStack;)V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    static byte[] patchOwlButton(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "isValidClickButton", "(I)Z");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 1) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insert(vi, new InsnNode(Opcodes.ICONST_1));
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected pButton == 0 check in ListButton.isValidClickButton");
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchCauldronScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int btn0 = 0, btn1 = 0, dumpGate = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/joefoxe/hexerei/integration/jei/HexereiJei")) {
                if (mi.name.equals("showRecipe")) {
                    // Find preceding iload 8; ifne
                    for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                        if (b instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE
                            && prevReal(b) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 8) {
                            mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                            ji.setOpcode(Opcodes.IF_ICMPNE);
                            btn0++;
                            break;
                        }
                    }
                } else if (mi.name.equals("showUses")) {
                    // Find preceding iload 8; iconst_1; if_icmpne, change iconst_1 -> iconst_3, and insert dump gate at jump target
                    for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                        if (b instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE
                            && isIconst(prevReal(b), 1)
                            && prevReal(prevReal(b)) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 8) {
                            mn.instructions.set(prevReal(b), new InsnNode(Opcodes.ICONST_3));
                            btn1++;
                            // Insert `if (button != 1) return mouseClicked;` at ji.label (right before dump isMouseOver)
                            LabelNode endTarget = null;
                            for (AbstractInsnNode s = ji.label; s != null; s = s.getNext()) {
                                if (s instanceof JumpInsnNode sj && sj.getOpcode() == Opcodes.IFEQ
                                    && prevReal(sj) instanceof MethodInsnNode sm && sm.name.equals("isClientSide")) {
                                    endTarget = sj.label;
                                    break;
                                }
                            }
                            if (endTarget == null) throw new IllegalStateException("Missing endTarget in MixingCauldronScreen.mouseClicked");
                            AbstractInsnNode afterFrame = ji.label.getNext();
                            while (afterFrame instanceof FrameNode || afterFrame instanceof LineNumberNode) afterFrame = afterFrame.getNext();
                            InsnList gate = new InsnList();
                            gate.add(new VarInsnNode(Opcodes.ILOAD, 8));
                            gate.add(new InsnNode(Opcodes.ICONST_1));
                            gate.add(new JumpInsnNode(Opcodes.IF_ICMPNE, endTarget));
                            mn.instructions.insertBefore(afterFrame, gate);
                            dumpGate++;
                            break;
                        }
                    }
                }
            }
        }
        if (btn0 != 1 || btn1 != 1 || dumpGate != 1) {
            throw new IllegalStateException("MixingCauldronScreen patch mismatch: btn0=" + btn0 + " btn1=" + btn1 + " dumpGate=" + dumpGate);
        }
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchTextBox(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "keyPressed", "(I)Z");
        Map<Integer, Integer> remap = Map.of(
            257, 40,  // KEY_RETURN
            335, 88,  // KEY_NUMPADENTER
            259, 42,  // KEY_BACKSPACE
            261, 76,  // KEY_DELETE
            262, 79,  // KEY_RIGHT
            263, 80,  // KEY_LEFT
            264, 81,  // KEY_DOWN
            265, 82,  // KEY_UP
            268, 74,  // KEY_HOME
            269, 77   // KEY_END
        );
        int switches = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LookupSwitchInsnNode ls) {
                TreeMap<Integer, LabelNode> sorted = new TreeMap<>();
                for (int i = 0; i < ls.keys.size(); i++) {
                    int k = ls.keys.get(i);
                    int nk = remap.getOrDefault(k, k);
                    sorted.put(nk, ls.labels.get(i));
                }
                ls.keys.clear();
                ls.labels.clear();
                for (var e : sorted.entrySet()) {
                    ls.keys.add(e.getKey());
                    ls.labels.add(e.getValue());
                }
                switches++;
            }
        }
        if (switches != 1) throw new IllegalStateException("Expected 1 lookupswitch in BookWritableTextBox$Client.keyPressed, got " + switches);
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchCrowWhitelist(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        // 1) MouseButton$Pre: button 1 -> 3 (SDL3 Right)
        MethodNode mBtn = findMethod(cn, "selectBlockPosition", "(Lnet/neoforged/neoforge/client/event/InputEvent$MouseButton$Pre;)V");
        int btnFixed = 0;
        for (AbstractInsnNode n = mBtn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getButton")
                && isIconst(nextReal(n), 1)) {
                mnSetConst(mBtn.instructions, nextReal(n), 3);
                btnFixed++;
                break;
            }
        }
        if (btnFixed != 1) throw new IllegalStateException("Expected getButton() == 1 in CrowWhitelistEvent");

        // 2) RightClickBlock: move `if (whiteListingCrow == null) return;` BEFORE `if (getHand() == MAIN_HAND)`
        MethodNode mRc = findMethod(cn, "selectBlockPosition", "(Lnet/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickBlock;)V");
        int rcFixed = 0;
        for (AbstractInsnNode n = mRc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getHand")) {
                AbstractInsnNode a0 = prevReal(n); // aload_0
                AbstractInsnNode p1 = nextReal(n); // getstatic MAIN_HAND
                AbstractInsnNode p2 = nextReal(p1); // if_acmpne L436
                AbstractInsnNode p3 = nextReal(p2); // getstatic whiteListingCrow
                AbstractInsnNode p4 = nextReal(p3); // ifnull L443
                if (a0 instanceof VarInsnNode && p2 instanceof JumpInsnNode jHand && jHand.getOpcode() == Opcodes.IF_ACMPNE
                    && p3 instanceof FieldInsnNode fw && fw.name.equals("whiteListingCrow")
                    && p4 instanceof JumpInsnNode jNull && jNull.getOpcode() == Opcodes.IFNULL) {
                    InsnList guard = new InsnList();
                    guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "whiteListingCrow", "Lnet/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity;"));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, jNull.label));
                    mRc.instructions.insertBefore(a0, guard);
                    rcFixed++;
                    break;
                }
            }
        }
        if (rcFixed != 1) throw new IllegalStateException("Expected getHand/whiteListingCrow pattern in CrowWhitelistEvent");
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static void mnSetConst(InsnList list, AbstractInsnNode n, int v) {
        setIconst(list, n, v);
    }

    static byte[] patchCandleMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_EXT_CANCEL)) return null;
        if (checkOnly) return new byte[0];

        MethodNode mn = findMethod(cn, "extinguish",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/joefoxe/hexerei/block/custom/Candle")
                && mi.name.equals("extinguish")) {
                mn.instructions.insertBefore(n, new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, M_EXT_CANCEL,
                    "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/joefoxe/hexerei/tileentity/CandleTile;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                    false));
                patched++;
                break;
            }
        }
        if (patched != 1) throw new IllegalStateException("Expected Candle.extinguish call in AbstractCandleBlockMixin");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_EXT_CANCEL,
            "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/joefoxe/hexerei/tileentity/CandleTile;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
            null, null);
        LabelNode lEnd = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/joefoxe/hexerei/block/custom/Candle", "extinguish",
            "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/joefoxe/hexerei/tileentity/CandleTile;)V",
            false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", "cancel", "()V", false));
        h.instructions.add(lEnd);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            "net/joefoxe/hexerei/tileentity/CandleTile",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
        }, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    static byte[] patchKeyboardMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "beforeKeyPress",
            "(JILnet/minecraft/client/input/KeyEvent;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        MethodInsnNode clearCall = null;
        VarInsnNode cancelLoad = null;
        MethodInsnNode cancelCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("clearDisplayCache")) clearCall = mi;
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("CallbackInfo") && mi.name.equals("cancel")) {
                cancelCall = mi;
                cancelLoad = (VarInsnNode) prevReal(mi);
            }
        }
        if (clearCall == null || cancelCall == null || cancelLoad == null) {
            throw new IllegalStateException("Expected clearDisplayCache and ci.cancel() in KeyboardHandlerMixin");
        }
        int ciVar = cancelLoad.var;
        mn.instructions.remove(cancelLoad);
        mn.instructions.remove(cancelCall);
        // Remove any FrameNode left back-to-back with a following FrameNode (avoids ASM offset_delta underflow).
        FrameNode prevFrame = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof FrameNode fn) {
                if (prevFrame != null) mn.instructions.remove(prevFrame);
                prevFrame = fn;
            } else if (!(n instanceof LabelNode) && !(n instanceof LineNumberNode)) {
                prevFrame = null;
            }
            n = nx;
        }
        InsnList moved = new InsnList();
        moved.add(new VarInsnNode(Opcodes.ALOAD, ciVar));
        moved.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo", "cancel", "()V", false));
        mn.instructions.insert(clearCall, moved);
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchCandle(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        // 1) Fire Charge in useItemOn: flip the 4 IFNE after getfield hasCandle -> IFEQ
        MethodNode use = findMethod(cn, "useItemOn",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;");
        AbstractInsnNode fcNode = null;
        for (AbstractInsnNode n = use.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("FIRECHARGE_USE")) { fcNode = n; break; }
        }
        if (fcNode == null) throw new IllegalStateException("Missing FIRECHARGE_USE in Candle.useItemOn");
        int flipped = 0;
        for (AbstractInsnNode b = prevReal(fcNode); b != null && flipped < 4; b = prevReal(b)) {
            if (b instanceof FieldInsnNode fi && fi.name.equals("hasCandle")) {
                AbstractInsnNode j = nextReal(b);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    ji.setOpcode(Opcodes.IFEQ);
                    flipped++;
                }
            }
        }
        if (flipped != 4) throw new IllegalStateException("Expected 4 inverted hasCandle checks before FIRECHARGE_USE, got " + flipped);

        // 2) lambda$setPlacedBy$0: DYED_COLOR writes to candles.get(0) -> candles.get(i) (local var 4)
        int dyeFixed = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("lambda$setPlacedBy$0")) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.name.equals("dyeColor") && fi.getOpcode() == Opcodes.PUTFIELD) {
                        // Look backward for `getfield candles; iconst_0; invokevirtual NonNullList.get`
                        for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                            if (b instanceof MethodInsnNode gm && gm.name.equals("get") && gm.owner.equals("net/minecraft/core/NonNullList")
                                && isIconst(prevReal(b), 0)
                                && prevReal(prevReal(b)) instanceof FieldInsnNode fc && fc.name.equals("candles")) {
                                mn.instructions.set(prevReal(b), new VarInsnNode(Opcodes.ILOAD, 4));
                                dyeFixed++;
                                break;
                            }
                            if (b instanceof FieldInsnNode f2 && f2.name.equals("DYED_COLOR") && f2.getOpcode() == Opcodes.GETSTATIC) continue;
                        }
                    }
                }
            }
        }
        if (dyeFixed != 1) throw new IllegalStateException("Expected 1 candles.get(0).dyeColor bug in Candle, got " + dyeFixed);
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchMixingCauldronBlock(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_POTION_AMT)) return null;
        if (checkOnly) return new byte[0];

        MethodNode use = findMethod(cn, "useItemOn",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/phys/BlockHitResult;)Lnet/minecraft/world/InteractionResult;");
        // 1) Sigil placement: remove `aload_1; iconst_1; invokevirtual setCount(1)` and pass `aload_1; iconst_1; invokevirtual copyWithCount(1)` to setItem(9, ...)
        int sigilFixed = 0;
        for (AbstractInsnNode n = use.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mSet && mSet.owner.equals("net/minecraft/world/item/ItemStack")
                && mSet.name.equals("setCount") && mSet.desc.equals("(I)V")
                && isIconst(prevReal(n), 1)
                && prevReal(prevReal(n)) instanceof VarInsnNode vStack && vStack.getOpcode() == Opcodes.ALOAD) {
                // Check next is cauldronTile.setItem(9, stack)
                AbstractInsnNode s0 = nextReal(n); // aload tile
                AbstractInsnNode s1 = nextReal(s0); // bipush 9
                AbstractInsnNode s2 = nextReal(s1); // aload stack
                AbstractInsnNode s3 = nextReal(s2); // invokevirtual setItem
                if (isIconst(s1, 9) && s2 instanceof VarInsnNode v2 && v2.var == vStack.var
                    && s3 instanceof MethodInsnNode mPut && mPut.name.equals("setItem")) {
                    use.instructions.remove(prevReal(prevReal(n)));
                    use.instructions.remove(prevReal(n));
                    use.instructions.remove(n);
                    InsnList copyArg = new InsnList();
                    copyArg.add(new InsnNode(Opcodes.ICONST_1));
                    copyArg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copyWithCount", "(I)Lnet/minecraft/world/item/ItemStack;", false));
                    use.instructions.insert(s2, copyArg);
                    sigilFixed++;
                }
            }
            n = nx;
        }
        if (sigilFixed != 2) throw new IllegalStateException("Expected 2 sigil setCount(1) in MixingCauldron.useItemOn, got " + sigilFixed);

        // 2) Potion bottle fill: replace `cauldronFluid.getFluid() instanceof PotionFluid` with `oalgo$isPotionWithAmount(cauldronFluid)`
        int potFixed = 0;
        for (AbstractInsnNode n = use.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && ti.desc.equals("net/joefoxe/hexerei/fluid/PotionFluid")
                && prevReal(n) instanceof MethodInsnNode mg && mg.name.equals("getFluid")) {
                use.instructions.set(mg, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, M_POTION_AMT,
                    "(Lnet/neoforged/neoforge/fluids/FluidStack;)Z", false));
                use.instructions.remove(n);
                potFixed++;
                break;
            }
            n = nx;
        }
        if (potFixed != 1) throw new IllegalStateException("Expected 1 PotionFluid instanceof in MixingCauldron.useItemOn, got " + potFixed);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_POTION_AMT, "(Lnet/neoforged/neoforge/fluids/FluidStack;)Z", null, null);
        LabelNode lFalse = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack", "getFluid", "()Lnet/minecraft/world/level/material/Fluid;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/joefoxe/hexerei/fluid/PotionFluid"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack", "getAmount", "()I", false));
        h.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 250));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        h.instructions.add(fNew(new Object[]{"net/neoforged/neoforge/fluids/FluidStack"}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return emitVerified(cn);
    }

    static byte[] patchMixingCauldronTile(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        MethodNode craft = findMethod(cn, "craft", "()V");
        // 1) Fix FluidMixingRecipe heat check: `iload needsHeat; ifeq L_hasProperty` -> jump to L_craftingTrue (after LIT check)
        int heatFixed = 0;
        for (AbstractInsnNode n = craft.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("HEAT_SOURCES") && fi.getOpcode() == Opcodes.GETSTATIC) {
                AbstractInsnNode prev1 = prevReal(n); // aload heatSource
                AbstractInsnNode prev2 = prevReal(prev1); // ifeq L_litCheck
                if (prev2 instanceof JumpInsnNode jNeeds && jNeeds.getOpcode() == Opcodes.IFEQ) {
                    AbstractInsnNode litCheckStart = nextReal(jNeeds.label);
                    if (litCheckStart instanceof VarInsnNode && nextReal(litCheckStart) instanceof FieldInsnNode fl && fl.name.equals("LIT")) {
                        // Find `iconst_1; putfield crafting` after LIT check
                        for (AbstractInsnNode s = jNeeds.label; s != null; s = s.getNext()) {
                            if (s instanceof FieldInsnNode fp && fp.name.equals("crafting") && fp.getOpcode() == Opcodes.PUTFIELD) {
                                // Walk back to label right before `aload_0; iconst_1; putfield crafting`
                                AbstractInsnNode aStart = prevReal(prevReal(fp));
                                LabelNode tgt = null;
                                for (AbstractInsnNode lb = aStart.getPrevious(); lb != null; lb = lb.getPrevious()) {
                                    if (lb instanceof LabelNode ln) { tgt = ln; break; }
                                    if (!(lb instanceof LineNumberNode) && !(lb instanceof FrameNode)) break;
                                }
                                if (tgt == null) throw new IllegalStateException("No label before crafting=true in MixingCauldronTile.craft");
                                jNeeds.label = tgt;
                                heatFixed++;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (heatFixed != 1) throw new IllegalStateException("Expected 1 broken FluidMixingRecipe heat check in MixingCauldronTile.craft, got " + heatFixed);

        // 2) Replace `new FluidStack(recipe.getLiquidOutput().getFluid(), amt)` with `recipe.getLiquidOutput().copyWithAmount(amt)`
        int outFixed = 0;
        for (AbstractInsnNode n = craft.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && ti.desc.equals("net/neoforged/neoforge/fluids/FluidStack")) {
                AbstractInsnNode dup = nextReal(ti);
                if (dup != null && dup.getOpcode() == Opcodes.DUP) {
                    // Find matching getLiquidOutput().getFluid() and <init>(Fluid, I)V
                    AbstractInsnNode gGet = null, initCall = null;
                    for (AbstractInsnNode s = dup.getNext(); s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode mi && mi.name.equals("getFluid") && mi.owner.equals("net/neoforged/neoforge/fluids/FluidStack")) gGet = s;
                        if (s instanceof MethodInsnNode mi && mi.name.equals("<init>") && mi.owner.equals("net/neoforged/neoforge/fluids/FluidStack")
                            && mi.desc.equals("(Lnet/minecraft/world/level/material/Fluid;I)V")) {
                            initCall = s;
                            break;
                        }
                    }
                    if (gGet != null && initCall != null) {
                        craft.instructions.remove(ti);
                        craft.instructions.remove(dup);
                        craft.instructions.remove(gGet);
                        craft.instructions.set(initCall, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack", "copyWithAmount",
                            "(I)Lnet/neoforged/neoforge/fluids/FluidStack;", false));
                        outFixed++;
                    }
                }
            }
            n = nx;
        }
        if (outFixed != 1) throw new IllegalStateException("Expected 1 FluidStack strip in MixingCauldronTile.craft, got " + outFixed);

        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchHerbJar(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_READ_DYE)) return null;
        if (checkOnly) return new byte[0];

        // 1) loadFromTag: replace DyeColor decode block with oalgo$readDyeColor(tag, this.dyeColor)
        MethodNode load = findMethod(cn, "loadFromTag", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)V");
        int dyeFixed = 0;
        for (AbstractInsnNode n = load.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/CompoundTag")
                && mi.name.equals("getCompoundOrEmpty")
                && prevReal(n) instanceof LdcInsnNode ldc && "DyeColor".equals(ldc.cst)) {
                // Walk back to `getstatic DyedItemColor.CODEC` and forward to `putfield dyeColor`
                AbstractInsnNode pField = null;
                for (AbstractInsnNode f = n.getNext(); f != null; f = f.getNext()) {
                    if (f instanceof FieldInsnNode fi && fi.name.equals("dyeColor") && fi.getOpcode() == Opcodes.PUTFIELD) { pField = f; break; }
                }
                AbstractInsnNode pCodec = null;
                for (AbstractInsnNode b = n.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/item/component/DyedItemColor") && fi.name.equals("CODEC")) { pCodec = b; break; }
                }
                if (pCodec != null && pField != null) {
                    AbstractInsnNode cur = pCodec;
                    while (cur != pField) {
                        AbstractInsnNode next = cur.getNext();
                        load.instructions.remove(cur);
                        cur = next;
                    }
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dyeColor", "Lnet/minecraft/world/item/component/DyedItemColor;"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, M_READ_DYE,
                        "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/world/item/component/DyedItemColor;)Lnet/minecraft/world/item/component/DyedItemColor;", false));
                    load.instructions.insertBefore(pField, rep);
                    dyeFixed++;
                    break;
                }
            }
            n = nx;
        }
        if (dyeFixed != 1) throw new IllegalStateException("Expected 1 DyeColor getCompoundOrEmpty in HerbJarTile.loadFromTag, got " + dyeFixed);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_READ_DYE,
            "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/world/item/component/DyedItemColor;)Lnet/minecraft/world/item/component/DyedItemColor;",
            null, null);
        LabelNode lRetFallback = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new LdcInsnNode("DyeColor"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "get", "(Ljava/lang/String;)Lnet/minecraft/nbt/Tag;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetFallback));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/component/DyedItemColor", "CODEC", "Lcom/mojang/serialization/Codec;"));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/nbt/NbtOps", "INSTANCE", "Lnet/minecraft/nbt/NbtOps;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/Codec", "parse", "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lcom/mojang/serialization/DataResult;", true));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/component/DyedItemColor"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lRetFallback);
        h.instructions.add(fNew(new Object[]{
            "net/minecraft/nbt/CompoundTag",
            "net/minecraft/world/item/component/DyedItemColor",
            "net/minecraft/nbt/Tag"
        }, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        // 2) takeItems: getMaxStackSize() -> getCount()
        MethodNode take = findMethod(cn, "takeItems", "(II)Lnet/minecraft/world/item/ItemStack;");
        int takeFixed = 0;
        for (AbstractInsnNode n = take.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack")
                && mi.name.equals("getMaxStackSize") && mi.desc.equals("()I")) {
                mi.name = "getCount";
                takeFixed++;
                break;
            }
        }
        if (takeFixed != 1) throw new IllegalStateException("Expected 1 getMaxStackSize in HerbJarTile.takeItems, got " + takeFixed);
        return emitVerified(cn);
    }

    static byte[] patchDryingRack(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        MethodNode gn = findMethod(cn, "getNumberOfItems", "()I");
        int gFixed = 0;
        for (AbstractInsnNode n = gn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIconst(n, 8)) {
                setIconst(gn.instructions, n, 3);
                gFixed++;
                break;
            }
        }
        if (gFixed != 1) throw new IllegalStateException("Expected bipush 8 in DryingRackTile.getNumberOfItems");

        MethodNode rm = findMethod(cn, "removeItem", "(II)Lnet/minecraft/world/item/ItemStack;");
        int idxSeen = 0;
        for (AbstractInsnNode n = rm.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 1
                && nextReal(n) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                idxSeen++;
                if (idxSeen == 2) {
                    rm.instructions.insert(vi, new InsnNode(Opcodes.ICONST_1));
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                } else if (idxSeen == 3) {
                    rm.instructions.insert(vi, new InsnNode(Opcodes.ICONST_2));
                    ji.setOpcode(Opcodes.IF_ICMPNE);
                }
            }
        }
        if (idxSeen != 3) throw new IllegalStateException("Expected 3 index==0 checks in DryingRackTile.removeItem, got " + idxSeen);
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchCandleDipper(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];

        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$craft$")) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.name.equals("NON") && fi.owner.endsWith("DipperState")) {
                        // Find enclosing `iload 5; ifeq L_end` before `dipperSlot.isCrafting()`
                        JumpInsnNode jIf = null;
                        for (AbstractInsnNode b = prevReal(n); b != null; b = prevReal(b)) {
                            if (b instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ
                                && prevReal(b) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                                jIf = ji;
                                break;
                            }
                        }
                        if (jIf != null) {
                            // Replace `iload 5` with `iconst_0` so `ifeq L_end` always jumps without removing a frame anchor.
                            mn.instructions.set(prevReal(jIf), new InsnNode(Opcodes.ICONST_0));
                            fixed++;
                            break;
                        }
                    }
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected 1 premature NON reset in CandleDipperTile.lambda$craft$, got " + fixed);
        addMarkerField(cn);
        return emitVerified(cn);
    }

    static byte[] patchSaveDelegate(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, F_S15)) return null;
        if (checkOnly) return new byte[0];
        MethodNode mn = findMethod(cn, "save", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/nbt/CompoundTag;");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN && prevReal(n) instanceof VarInsnNode vi && vi.var == 1) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                call.add(new VarInsnNode(Opcodes.ALOAD, 2));
                call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "saveToTag",
                    "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)V", false));
                mn.instructions.insertBefore(prevReal(n), call);
                fixed++;
                break;
            }
        }
        if (fixed != 1) throw new IllegalStateException("Expected empty save() in " + cn.name);
        addMarkerField(cn);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path workDir = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path in = workDir.resolve(rel);
            byte[] data = Files.readAllBytes(in);
            byte[] out = switch (rel) {
                case "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class" -> patchAltar(data, checkOnly);
                case "net/joefoxe/hexerei/tileentity/CofferTile.class" -> patchRemoveOnly(data, "itemStackHandler", checkOnly);
                case "net/joefoxe/hexerei/tileentity/BroomStandTile.class" -> patchRemoveOnly(data, "itemHandler", checkOnly);
                case "net/joefoxe/hexerei/screen/OwlCourierSendScreen$ListButton.class" -> patchOwlButton(data, checkOnly);
                case "net/joefoxe/hexerei/screen/MixingCauldronScreen.class" -> patchCauldronScreen(data, checkOnly);
                case "net/joefoxe/hexerei/data/books/BookWritableTextBox$Client.class" -> patchTextBox(data, checkOnly);
                case "net/joefoxe/hexerei/events/CrowWhitelistEvent.class" -> patchCrowWhitelist(data, checkOnly);
                case "net/joefoxe/hexerei/mixin/AbstractCandleBlockMixin.class" -> patchCandleMixin(data, checkOnly);
                case "net/joefoxe/hexerei/mixin/KeyboardHandlerMixin.class" -> patchKeyboardMixin(data, checkOnly);
                case "net/joefoxe/hexerei/block/custom/Candle.class" -> patchCandle(data, checkOnly);
                case "net/joefoxe/hexerei/block/custom/MixingCauldron.class" -> patchMixingCauldronBlock(data, checkOnly);
                case "net/joefoxe/hexerei/tileentity/MixingCauldronTile.class" -> patchMixingCauldronTile(data, checkOnly);
                case "net/joefoxe/hexerei/tileentity/HerbJarTile.class" -> patchHerbJar(data, checkOnly);
                case "net/joefoxe/hexerei/tileentity/DryingRackTile.class" -> patchDryingRack(data, checkOnly);
                case "net/joefoxe/hexerei/tileentity/CandleDipperTile.class" -> patchCandleDipper(data, checkOnly);
                case "net/joefoxe/hexerei/tileentity/OwlCourierDepotTile.class",
                     "net/joefoxe/hexerei/tileentity/SageBurningPlateTile.class" -> patchSaveDelegate(data, checkOnly);
                default -> throw new IllegalArgumentException("Unexpected class: " + rel);
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(in, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_java(jar_path: Path, check_only: bool) -> dict[str, bytes]:
    asm_jars = find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="s15_hex_") as td:
        tmp = Path(td)
        src = tmp / "PatchS15Hexerei.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        subprocess.run([javac, "-cp", cp, "-d", str(tmp), str(src)], check=True)
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in TARGET_CLASSES:
                out = tmp / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(zf.read(rel))
        cmd = [java, "-cp", f"{tmp};{cp}", "PatchS15Hexerei", "--check" if check_only else "--apply", str(tmp), *TARGET_CLASSES]
        res = subprocess.run(cmd, text=True, capture_output=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchS15Hexerei failed rc={res.returncode}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        pending_line = [l for l in res.stdout.splitlines() if l.startswith("PENDING=")]
        pending = int(pending_line[0].split("=", 1)[1]) if pending_line else 0
        if check_only:
            return {"__pending__": bytes([1])} if pending > 0 else {}
        repl: dict[str, bytes] = {}
        if pending > 0:
            for rel in TARGET_CLASSES:
                repl[rel] = (tmp / rel).read_bytes()
        return repl


def _patch_assets(jar_path: Path, check_only: bool) -> dict[str, bytes]:
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in ALTAR_MODELS:
            raw = zf.read(rel).decode("utf-8-sig")
            d = json.loads(raw)
            tex = d.get("textures", {})
            changed = False
            if tex.get("1") == "hexerei:block/altar_bottom":
                tex["1"] = "hexerei:block/altar_top"
                changed = True
            if tex.get("particle") == "hexerei:block/altar_bottom":
                tex["particle"] = "hexerei:block/altar_particle"
                changed = True
            if changed:
                if check_only:
                    return {"__pending__": b"1"}
                repl[rel] = (json.dumps(d, indent=2) + "\n").encode("utf-8")
    return repl


def check_jar(jar_path: Path) -> bool:
    return bool(_run_java(jar_path, True)) or bool(_patch_assets(jar_path, True))


def apply_jar(jar_path: Path) -> int:
    repl = _run_java(jar_path, False)
    repl.update(_patch_assets(jar_path, False))
    if not repl:
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    return len(repl)


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s15_hex_st_") as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        assert check_jar(a), "NEG failed: expected pending on unpatched copy"
        n1 = apply_jar(a)
        assert n1 > 0, "apply returned 0"
        assert not check_jar(a), "check failed after apply"
        sha1 = sha256_file(a)
        n2 = apply_jar(a)
        sha2 = sha256_file(a)
        assert n2 == 0 and sha1 == sha2, f"IDEM failed: n2={n2} {sha1} != {sha2}"
        apply_jar(b)
        shab = sha256_file(b)
        assert sha1 == shab, f"DET failed: {sha1} != {shab}"
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        assert dups == 0 and tz is None and not bad_jij, f"zip integrity failed: dups={dups} testzip={tz} bad_jij={bad_jij}"
        print(f"SELF_TEST OK: patched={n1} IDEM=True DET=True NEG=True testzip=None dups=0 bad_jij=[] sha256={sha1}")


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        pending = check_jar(args.jar)
        print("PENDING" if pending else "OK")
        return 1 if pending else 0
    n = apply_jar(args.jar)
    print(f"APPLIED={n} sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
