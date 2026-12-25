#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for FTB-Suite-26.4.jar.

Fixes Wave 3 Slice 32 proven bugs across ftblibrary, ftbteams, ftbquests, and ftbxmodcompat:
  1. BaseScreen.keyPressed: SDLK F3 (1073741884) -> SDL3 scancode 60, 'b' (98) -> 5 (fixes P0 IOOBE crash).
  2. TextBox.keyPressed: SDLK lookupswitch keys (8,9,13,27,127,1073741898,1073741901,1073741903,
     1073741904,1073741912) -> SDL3 scancodes (40,41,42,43,74,76,77,79,80,88).
  3. Key: enter() 1073741912 -> 40||88, backspace() 8 -> 42, deselectAll() 100 -> 7.
  4. EditConfigScreen, AbstractGroupedButtonListScreen, NBTEditorScreen: KP_MINUS 1073742036 -> 86.
  5. NBTEditorScreen$ButtonNBTMap.updateHoverIcon: "Count" -> "count" (MC 26.4 ItemStack NBT).
  6. MyTeamScreen.keyPressed: TAB 9 -> SDL3 scancode 43.
  7. Color4I.fromJson: inner array.size() >= 3 -> >= 4 (fixes IOOBE on [r,g,b] arrays).
  8. CursorType: HRESIZE 16 -> 7 (EW_RESIZE), VRESIZE 14 -> 8 (NS_RESIZE).
  9. ScrollBar.setValue: clamp max = Math.max(min, max) before Math.clamp (prevents IAE).
 10. RainbowIconRenderer.render: OR color with 0xFF000000 so alpha is opaque in MC 26.4.
 11. ImageIconRenderer.render: icon.tileSize <= 0.0 -> < 1.0 (prevents 0-step TiledBlit loop).
 12. MultilineTextBox: require isFocused() in mouseDragged and keyPressed.
 13. NeoBlockEntityTransferImpl.getItems: preserve handler.getAmountAsInt(i) (split by maxStackSize).
 14. ClientTeamManagerImpl.updatePresence: use existing oalgo$selfId(User) for offline-mode UUID.
 15. PartyTeam: kickPlayerForcibly excludes kicked owner and sorts descending (OFFICER before MEMBER).
 16. NeoEventHandler.livingDrops: invert file.dropBookOnDeath() check (prevents deleting book when true).
 17. QuestBarrierBlock.getCloneItemStack: guard ClientQuestFile.canClientPlayerEdit() to client side.
 18. PermissionsHelper.canPlayerEdit(Player): pass player.level().isClientSide() to getQuestFile.
 19. BaseBarrierBlockEntity$TeleportData: fix withDestX/withDestY Z=getZ(); teleportPlayer uses Set.of().
 20. ChapterPanel.alignWidgets: Math.clamp(wd, Math.min(lbWidth, 800), 800) (prevents >800px IAE).
 21. ViewQuestPanel$ViewQuestLinksButton.gotoLink: scrollTo(x, y) instead of (x, x).
 22. Quest.removeDependency: remove q.id instead of this.id from depControlPoints.
 23. FTBQuestsNetClient.syncEditingMode: stop overwriting editor permission with editingMode toggle.
 24. QuestCategory.draw: draw this.background before rendering quest title.
 25. BarrierComponentProvider.getIcon: null-guard TeamData.get(player).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, Opcodes.F_NEW, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v3\FTB-Suite-26.4.jar")

TARGETS = [
    "dev/ftb/mods/ftblibrary/client/gui/widget/BaseScreen.class",
    "dev/ftb/mods/ftblibrary/client/gui/widget/TextBox.class",
    "dev/ftb/mods/ftblibrary/client/gui/input/Key.class",
    "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigScreen.class",
    "dev/ftb/mods/ftblibrary/client/gui/screens/AbstractGroupedButtonListScreen.class",
    "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen.class",
    "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen$ButtonNBTMap.class",
    "dev/ftb/mods/ftbteams/client/gui/MyTeamScreen.class",
    "dev/ftb/mods/ftblibrary/icon/Color4I.class",
    "dev/ftb/mods/ftblibrary/client/gui/CursorType.class",
    "dev/ftb/mods/ftblibrary/client/gui/widget/ScrollBar.class",
    "dev/ftb/mods/ftblibrary/client/icon/RainbowIconRenderer.class",
    "dev/ftb/mods/ftblibrary/client/icon/ImageIconRenderer.class",
    "dev/ftb/mods/ftblibrary/client/gui/widget/MultilineTextBox.class",
    "dev/ftb/mods/ftblibrary/neoforge/platform/transfer/simple/NeoBlockEntityTransferImpl.class",
    "dev/ftb/mods/ftbteams/data/ClientTeamManagerImpl.class",
    "dev/ftb/mods/ftbteams/data/PartyTeam.class",
    "dev/ftb/mods/ftbquests/neoforge/NeoEventHandler.class",
    "dev/ftb/mods/ftbquests/block/QuestBarrierBlock.class",
    "dev/ftb/mods/ftbquests/integration/PermissionsHelper.class",
    "dev/ftb/mods/ftbquests/block/entity/BaseBarrierBlockEntity$TeleportData.class",
    "dev/ftb/mods/ftbquests/client/gui/quests/ChapterPanel.class",
    "dev/ftb/mods/ftbquests/client/gui/quests/ViewQuestPanel$ViewQuestLinksButton.class",
    "dev/ftb/mods/ftbquests/quest/Quest.class",
    "dev/ftb/mods/ftbquests/client/FTBQuestsNetClient.class",
    "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestCategory.class",
    "dev/ftb/mods/ftbxmodcompat/ftbquests/jade/BarrierComponentProvider.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice32FTB {
    static int pending = 0;
    static int already = 0;

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && isMeta(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static boolean isInt(AbstractInsnNode n, int val) {
        if (n instanceof IntInsnNode ii) return ii.operand == val;
        if (n instanceof LdcInsnNode l && l.cst instanceof Integer i) return i == val;
        if (val >= -1 && val <= 5) return n != null && n.getOpcode() == Opcodes.ICONST_0 + val;
        return false;
    }

    static AbstractInsnNode pushInt(int val) {
        if (val >= -1 && val <= 5) return new InsnNode(Opcodes.ICONST_0 + val);
        if (val >= -128 && val <= 127) return new IntInsnNode(Opcodes.BIPUSH, val);
        if (val >= -32768 && val <= 32767) return new IntInsnNode(Opcodes.SIPUSH, val);
        return new LdcInsnNode(val);
    }

    static void bump(boolean isAlready) {
        if (isAlready) already++; else pending++;
    }

    static ClassNode readClass(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. BaseScreen: isKeyDown(1073741884) && event.is(98) -> 60 && 5
    static boolean patchBaseScreen(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "keyPressed", "(Ldev/ftb/mods/ftblibrary/client/gui/input/Key;)Z");
        boolean changed = false;
        boolean hitF3 = false, hitB = false;
        List<AbstractInsnNode> f3Nodes = new ArrayList<>(), bNodes = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isInt(n, 1073741884) && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("isKeyDown")) {
                f3Nodes.add(n); hitF3 = true;
            } else if (isInt(n, 60) && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("isKeyDown")) {
                bump(true); hitF3 = true;
            }
            if (isInt(n, 98) && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("is")) {
                bNodes.add(n); hitB = true;
            } else if (isInt(n, 5) && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("is")) {
                bump(true); hitB = true;
            }
        }
        for (AbstractInsnNode n : f3Nodes) {
            bump(false);
            if (!chk) { m.instructions.set(n, pushInt(60)); changed = true; }
        }
        for (AbstractInsnNode n : bNodes) {
            bump(false);
            if (!chk) { m.instructions.set(n, pushInt(5)); changed = true; }
        }
        if (!hitF3 || !hitB) throw new IllegalStateException("BaseScreen.keyPressed unexpected pattern f3=" + hitF3 + " b=" + hitB);
        return changed;
    }

    // 2. TextBox: SDLK lookupswitch -> SDL3 scancodes (sorted strictly ascending)
    static boolean patchTextBox(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "keyPressed", "(Ldev/ftb/mods/ftblibrary/client/gui/input/Key;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LookupSwitchInsnNode ls) {
                if (ls.keys.contains(40) && ls.keys.contains(88) && !ls.keys.contains(1073741912)) {
                    bump(true); return false;
                }
                Map<Integer, Integer> map = Map.of(
                    8, 42, 9, 43, 13, 40, 27, 41, 127, 76,
                    1073741898, 74, 1073741901, 77, 1073741903, 79,
                    1073741904, 80, 1073741912, 88
                );
                if (ls.keys.size() != 10) throw new IllegalStateException("TextBox lookupswitch size=" + ls.keys.size());
                bump(false);
                if (!chk) {
                    TreeMap<Integer, LabelNode> sorted = new TreeMap<>();
                    for (int i = 0; i < ls.keys.size(); i++) {
                        int oldK = ls.keys.get(i);
                        Integer newK = map.get(oldK);
                        if (newK == null) throw new IllegalStateException("Unexpected TextBox key " + oldK);
                        sorted.put(newK, ls.labels.get(i));
                    }
                    ls.keys.clear();
                    ls.labels.clear();
                    for (var e : sorted.entrySet()) {
                        ls.keys.add(e.getKey());
                        ls.labels.add(e.getValue());
                    }
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("TextBox.keyPressed missing lookupswitch");
    }

    // 3. Key: enter() 1073741912 -> 40||88; backspace() 8 -> 42; deselectAll() 100 -> 7
    static boolean patchKey(ClassNode cn, boolean chk) {
        boolean changed = false;
        MethodNode enter = reqMethod(cn, "enter", "()Z");
        boolean enterOk = false;
        for (AbstractInsnNode n = enter.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isInt(n, 40)) { enterOk = true; break; }
        }
        if (enterOk) { bump(true); }
        else {
            bump(false);
            if (!chk) {
                enter.instructions.clear();
                LabelNode lTrue = new LabelNode();
                enter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                enter.instructions.add(pushInt(40));
                enter.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "is", "(I)Z", false));
                enter.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
                enter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                enter.instructions.add(pushInt(88));
                enter.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "is", "(I)Z", false));
                enter.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
                enter.instructions.add(new InsnNode(Opcodes.ICONST_0));
                enter.instructions.add(new InsnNode(Opcodes.IRETURN));
                enter.instructions.add(lTrue);
                enter.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                enter.instructions.add(new InsnNode(Opcodes.ICONST_1));
                enter.instructions.add(new InsnNode(Opcodes.IRETURN));
                changed = true;
            }
        }
        changed |= replaceKeyConst(reqMethod(cn, "backspace", "()Z"), 8, 42, chk);
        changed |= replaceKeyConst(reqMethod(cn, "deselectAll", "()Z"), 100, 7, chk);
        return changed;
    }

    static boolean replaceKeyConst(MethodNode m, int oldVal, int newVal, boolean chk) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isInt(n, newVal) && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("is")) {
                bump(true); return false;
            }
            if (isInt(n, oldVal) && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("is")) {
                bump(false);
                if (!chk) { m.instructions.set(n, pushInt(newVal)); return true; }
                return false;
            }
        }
        throw new IllegalStateException("Missing key constant " + oldVal + "/" + newVal + " in " + m.name);
    }

    // 4 & 6. Single key.is(old) -> key.is(new)
    static boolean patchSingleKey(ClassNode cn, int oldVal, int newVal, boolean chk) {
        MethodNode m = reqMethod(cn, "keyPressed", "(Ldev/ftb/mods/ftblibrary/client/gui/input/Key;)Z");
        return replaceKeyConst(m, oldVal, newVal, chk);
    }

    // 5. NBTEditorScreen$ButtonNBTMap.updateHoverIcon: "Count" -> "count"
    static boolean patchNBTButtonMap(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "updateHoverIcon", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "count".equals(l.cst)) { bump(true); return false; }
            if (n instanceof LdcInsnNode l && "Count".equals(l.cst)) {
                bump(false);
                if (!chk) { l.cst = "count"; return true; }
                return false;
            }
        }
        throw new IllegalStateException("NBTEditorScreen$ButtonNBTMap.updateHoverIcon missing Count");
    }

    // 7. Color4I.fromJson: inner array.size() >= 3 -> >= 4
    static boolean patchColor4I(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "fromJson", "(Lcom/google/gson/JsonElement;)Ldev/ftb/mods/ftblibrary/icon/Color4I;");
        List<AbstractInsnNode> checks = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("com/google/gson/JsonArray") && mi.name.equals("size")) {
                checks.add(nextReal(mi));
            }
        }
        if (checks.size() != 2) throw new IllegalStateException("Color4I.fromJson expected 2 array.size(), got " + checks.size());
        AbstractInsnNode inner = checks.get(1);
        if (isInt(inner, 4)) { bump(true); return false; }
        if (isInt(inner, 3)) {
            bump(false);
            if (!chk) { m.instructions.set(inner, pushInt(4)); return true; }
            return false;
        }
        throw new IllegalStateException("Color4I.fromJson unexpected inner size constant");
    }

    // 8. CursorType: HRESIZE 16 -> 7, VRESIZE 14 -> 8
    static boolean patchCursorType(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "<clinit>", "()V");
        boolean changed = false;
        for (String[] spec : new String[][]{{"HRESIZE", "16", "7"}, {"VRESIZE", "14", "8"}}) {
            String field = spec[0];
            int oldV = Integer.parseInt(spec[1]), newV = Integer.parseInt(spec[2]);
            boolean hit = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode l && field.equals(l.cst)) {
                    AbstractInsnNode ord = nextReal(l);
                    AbstractInsnNode shape = nextReal(ord);
                    if (isInt(shape, newV)) { bump(true); hit = true; break; }
                    if (isInt(shape, oldV)) {
                        bump(false); hit = true;
                        if (!chk) { m.instructions.set(shape, pushInt(newV)); changed = true; }
                        break;
                    }
                }
            }
            if (!hit) throw new IllegalStateException("CursorType missing " + field);
        }
        return changed;
    }

    // 9. ScrollBar.setValue: clamp max = Math.max(min, max)
    static boolean patchScrollBar(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "setValue", "(D)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$safeClamp")) { bump(true); return false; }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("clamp") && mi.desc.equals("(DDD)D")) {
                bump(false);
                if (!chk) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeClamp", "(DDD)D", false));
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeClamp", "(DDD)D", null, null);
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 4));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
                    h.instructions.add(new InsnNode(Opcodes.DRETURN));
                    cn.methods.add(h);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("ScrollBar.setValue missing Math.clamp");
    }

    // 10. RainbowIconRenderer.render: color | 0xFF000000
    static boolean patchRainbowIcon(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "render", "(Ldev/ftb/mods/ftblibrary/icon/RainbowIcon;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/gui/GuiGraphicsExtractor") && mi.name.equals("fill")) {
                AbstractInsnNode p = prevReal(mi);
                if (p != null && p.getOpcode() == Opcodes.IOR) { bump(true); return false; }
                bump(false);
                if (!chk) {
                    InsnList ins = new InsnList();
                    ins.add(new LdcInsnNode(0xFF000000));
                    ins.add(new InsnNode(Opcodes.IOR));
                    m.instructions.insertBefore(mi, ins);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("RainbowIconRenderer.render missing fill");
    }

    // 11. ImageIconRenderer.render: icon.tileSize <= 0.0 -> < 1.0
    static boolean patchImageIcon(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "render", "(Ldev/ftb/mods/ftblibrary/icon/ImageIcon;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("tileSize")) {
                AbstractInsnNode c = nextReal(fi);
                if (c != null && (c.getOpcode() == Opcodes.DCONST_1 || (c instanceof LdcInsnNode l && Double.valueOf(1.0).equals(l.cst)))) { bump(true); return false; }
                if (c != null && c.getOpcode() == Opcodes.DCONST_0) {
                    AbstractInsnNode cmp = nextReal(c);
                    AbstractInsnNode jmp = nextReal(cmp);
                    if (cmp != null && (cmp.getOpcode() == Opcodes.DCMPG || cmp.getOpcode() == Opcodes.DCMPL) && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGT) {
                        bump(false);
                        if (!chk) {
                            m.instructions.set(c, new InsnNode(Opcodes.DCONST_1));
                            ji.setOpcode(Opcodes.IFGE);
                            return true;
                        }
                        return false;
                    }
                }
                break;
            }
        }
        throw new IllegalStateException("ImageIconRenderer.render missing tileSize <= 0.0");
    }

    // 12. MultilineTextBox: require isFocused() in mouseDragged and keyPressed
    static boolean patchMultilineTextBox(ClassNode cn, boolean chk) {
        boolean changed = false;
        MethodNode md = reqMethod(cn, "mouseDragged", "(IDD)Z");
        boolean mdHas = false;
        for (AbstractInsnNode n = md.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isFocused")) { mdHas = true; break; }
        }
        if (mdHas) { bump(true); }
        else {
            AbstractInsnNode imo = null;
            for (AbstractInsnNode n = md.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("isMouseOver")) { imo = mi; break; }
            }
            if (imo == null) throw new IllegalStateException("MultilineTextBox.mouseDragged missing isMouseOver");
            AbstractInsnNode jmp = nextReal(imo);
            if (!(jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ)) throw new IllegalStateException("MultilineTextBox.mouseDragged expected IFEQ");
            bump(false);
            if (!chk) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isFocused", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFEQ, ji.label));
                md.instructions.insert(ji, ins);
                changed = true;
            }
        }
        MethodNode kp = reqMethod(cn, "keyPressed", "(Ldev/ftb/mods/ftblibrary/client/gui/input/Key;)Z");
        AbstractInsnNode first = kp.instructions.getFirst();
        while (first != null && isMeta(first)) first = first.getNext();
        if (first instanceof VarInsnNode v && v.var == 0 && nextReal(v) instanceof MethodInsnNode mi && mi.name.equals("isFocused")) {
            bump(true);
        } else {
            bump(false);
            if (!chk) {
                LabelNode lOk = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isFocused", "()Z", false));
                ins.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(lOk);
                ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "dev/ftb/mods/ftblibrary/client/gui/input/Key"}, 0, new Object[]{}));
                kp.instructions.insert(ins);
                changed = true;
            }
        }
        return changed;
    }

    // 13. NeoBlockEntityTransferImpl.getItems: preserve amount (split by maxStackSize)
    static boolean patchNeoBlockEntityTransfer(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "getItems", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Lnet/minecraft/core/NonNullList;");
        MethodNode existing = findMethod(cn, "oalgo$addStacks", "(Lnet/minecraft/core/NonNullList;Lnet/neoforged/neoforge/transfer/ResourceHandler;I)V");
        if (existing != null) {
            boolean usesBadDesc = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/neoforge/transfer/ResourceHandler")
                        && mi.name.equals("getResource") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                    usesBadDesc = true;
                    break;
                }
            }
            if (!usesBadDesc) { bump(true); return false; }
            bump(false);
            if (!chk) {
                for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/neoforge/transfer/ResourceHandler")
                            && mi.name.equals("getResource") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                        mi.desc = "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;";
                        break;
                    }
                }
                return true;
            }
            return false;
        }
        // Replace body inside loop or replace entire getItems cleanly
        bump(false);
        if (!chk) {
            m.instructions.clear();
            LabelNode lLoop = new LabelNode(), lEnd = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Item", "BLOCK", "Lnet/neoforged/neoforge/capabilities/BlockCapability;"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getCapability", "(Lnet/neoforged/neoforge/capabilities/BlockCapability;Lnet/minecraft/core/BlockPos;Ljava/lang/Object;)Ljava/lang/Object;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/ResourceHandler"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/NonNullList", "create", "()Lnet/minecraft/core/NonNullList;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
            m.instructions.add(lLoop);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/minecraft/core/Direction", "net/neoforged/neoforge/transfer/ResourceHandler",
                "net/minecraft/core/NonNullList", Opcodes.INTEGER
            }, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "size", "()I", true));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$addStacks", "(Lnet/minecraft/core/NonNullList;Lnet/neoforged/neoforge/transfer/ResourceHandler;I)V", false));
            m.instructions.add(new IincInsnNode(6, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            m.instructions.add(lEnd);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name, "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/minecraft/core/Direction", "net/neoforged/neoforge/transfer/ResourceHandler",
                "net/minecraft/core/NonNullList"
            }, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$addStacks", "(Lnet/minecraft/core/NonNullList;Lnet/neoforged/neoforge/transfer/ResourceHandler;I)V", null, null);
            LabelNode lDone = new LabelNode(), lWhile = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/item/ItemResource"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "getAmountAsInt", "(I)I", true));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lDone));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "toStack", "()Lnet/minecraft/world/item/ItemStack;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
            h.instructions.add(lWhile);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/core/NonNullList", "net/neoforged/neoforge/transfer/ResourceHandler",
                Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource",
                Opcodes.INTEGER, "net/minecraft/world/item/ItemStack", Opcodes.INTEGER
            }, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lDone));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "toStack", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "add", "(Ljava/lang/Object;)Z", false));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
            h.instructions.add(new InsnNode(Opcodes.ISUB));
            h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lWhile));
            h.instructions.add(lDone);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                "net/minecraft/core/NonNullList", "net/neoforged/neoforge/transfer/ResourceHandler",
                Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource", Opcodes.INTEGER
            }, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            return true;
        }
        return false;
    }

    // 14. ClientTeamManagerImpl.updatePresence: reuse oalgo$selfId(User)
    static boolean patchClientTeamManager(ClassNode cn, boolean chk) {
        if (!hasMethod(cn, "oalgo$selfId", "(Lnet/minecraft/client/User;)Ljava/util/UUID;")) {
            throw new IllegalStateException("ClientTeamManagerImpl missing p3f oalgo$selfId helper");
        }
        MethodNode m = reqMethod(cn, "updatePresence", "(Ldev/ftb/mods/ftbteams/api/client/KnownClientPlayer;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$selfId")) { bump(true); return false; }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/User") && mi.name.equals("getProfileId")) {
                bump(false);
                if (!chk) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$selfId", "(Lnet/minecraft/client/User;)Ljava/util/UUID;", false));
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("ClientTeamManagerImpl.updatePresence missing getProfileId");
    }

    // 15. PartyTeam: kickPlayerForcibly excludes self & sorts descending
    static boolean patchPartyTeam(ClassNode cn, boolean chk) {
        boolean changed = false;
        MethodNode cmp = reqMethod(cn, "lambda$kickPlayerForcibly$0", "(Ljava/util/UUID;Ljava/util/UUID;)I");
        AbstractInsnNode ic = null;
        for (AbstractInsnNode n = cmp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Integer") && mi.name.equals("compare")) { ic = mi; break; }
        }
        if (ic == null) throw new IllegalStateException("PartyTeam lambda missing Integer.compare");
        // Check if already swapped (first VarInsnNode loading param is var 2)
        AbstractInsnNode firstP = null;
        for (AbstractInsnNode n = cmp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && (v.var == 1 || v.var == 2)) { firstP = v; break; }
        }
        if (firstP instanceof VarInsnNode fp && fp.var == 2) { bump(true); }
        else {
            bump(false);
            if (!chk) {
                for (AbstractInsnNode n = cmp.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                        if (v.var == 1) v.var = 2;
                        else if (v.var == 2) v.var = 1;
                    }
                }
                changed = true;
            }
        }
        // Exclude kicked owner before selecting members.getFirst()
        MethodNode k = reqMethod(cn, "kickPlayerForcibly", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        if (hasMethod(cn, "oalgo$notSelf", "(Ljava/util/UUID;Ljava/util/UUID;)Z")) {
            bump(true);
        } else {
            AbstractInsnNode sorted = null;
            for (AbstractInsnNode n = k.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("sorted")) { sorted = mi; break; }
            }
            if (sorted == null) throw new IllegalStateException("PartyTeam.kickPlayerForcibly missing Stream.sorted");
            bump(false);
            if (!chk) {
                InsnList filt = new InsnList();
                filt.add(new VarInsnNode(Opcodes.ALOAD, 1));
                filt.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getUUID", "()Ljava/util/UUID;", false));
                filt.add(new InvokeDynamicInsnNode("test", "(Ljava/util/UUID;)Ljava/util/function/Predicate;",
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getType("(Ljava/lang/Object;)Z"),
                    new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$notSelf", "(Ljava/util/UUID;Ljava/util/UUID;)Z", false),
                    Type.getType("(Ljava/util/UUID;)Z")));
                filt.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "filter", "(Ljava/util/function/Predicate;)Ljava/util/stream/Stream;", true));
                k.instructions.insert(sorted, filt);
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$notSelf", "(Ljava/util/UUID;Ljava/util/UUID;)Z", null, null);
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/UUID", "equals", "(Ljava/lang/Object;)Z", false));
                LabelNode lF = new LabelNode();
                h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lF));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(lF);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/UUID", "java/util/UUID"}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);
                changed = true;
            }
        }
        return changed;
    }

    // 16. NeoEventHandler.lambda$livingDrops$0: invert dropBookOnDeath() (IFEQ -> IFNE)
    static boolean patchNeoEventHandler(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "lambda$livingDrops$0", "(Lnet/minecraft/world/entity/LivingEntity;Lnet/neoforged/neoforge/event/entity/living/LivingDropsEvent;Ldev/ftb/mods/ftbquests/quest/ServerQuestFile;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("dropBookOnDeath")) {
                AbstractInsnNode j = nextReal(mi);
                if (j instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IFNE) { bump(true); return false; }
                    if (ji.getOpcode() == Opcodes.IFEQ) {
                        bump(false);
                        if (!chk) { ji.setOpcode(Opcodes.IFNE); return true; }
                        return false;
                    }
                }
            }
        }
        throw new IllegalStateException("NeoEventHandler missing dropBookOnDeath jump");
    }

    // 17. QuestBarrierBlock.getCloneItemStack: guard ClientQuestFile.canClientPlayerEdit() to client side
    static boolean patchQuestBarrierBlock(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "getCloneItemStack", "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Z)Lnet/minecraft/world/item/ItemStack;");
        if (hasMethod(cn, "oalgo$canClientEdit", "(Lnet/minecraft/world/level/LevelReader;)Z")) { bump(true); return false; }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("dev/ftb/mods/ftbquests/client/ClientQuestFile") && mi.name.equals("canClientPlayerEdit")) {
                bump(false);
                if (!chk) {
                    m.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 1));
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canClientEdit", "(Lnet/minecraft/world/level/LevelReader;)Z", false));
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canClientEdit", "(Lnet/minecraft/world/level/LevelReader;)Z", null, null);
                    LabelNode lC = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "isClientSide", "()Z", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lC));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.instructions.add(lC);
                    h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/LevelReader"}, 0, new Object[]{}));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/ftb/mods/ftbquests/client/ClientQuestFile", "canClientPlayerEdit", "()Z", false));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(h);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("QuestBarrierBlock.getCloneItemStack missing canClientPlayerEdit");
    }

    // 18. PermissionsHelper.canPlayerEdit(Player): pass player.level().isClientSide()
    static boolean patchPermissionsHelper(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "canPlayerEdit", "(Lnet/minecraft/world/entity/player/Player;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getQuestFile")) {
                AbstractInsnNode arg = prevReal(mi);
                if (arg instanceof MethodInsnNode am && am.name.equals("isClientSide")) { bump(true); return false; }
                if (arg != null && arg.getOpcode() == Opcodes.ICONST_0) {
                    bump(false);
                    if (!chk) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
                        m.instructions.insertBefore(arg, ins);
                        m.instructions.remove(arg);
                        return true;
                    }
                    return false;
                }
            }
        }
        throw new IllegalStateException("PermissionsHelper.canPlayerEdit missing getQuestFile(false)");
    }

    // 19. BaseBarrierBlockEntity$TeleportData: withDestX/Y Z=getZ(); teleportPlayer Relative.ALL -> Set.of()
    static boolean patchTeleportData(ClassNode cn, boolean chk) {
        boolean changed = false;
        for (String name : new String[]{"withDestX", "withDestY"}) {
            MethodNode m = reqMethod(cn, name, "(I)Ldev/ftb/mods/ftbquests/block/entity/BaseBarrierBlockEntity$TeleportData;");
            MethodInsnNode lastGet = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && (mi.name.equals("getY") || mi.name.equals("getZ"))) lastGet = mi;
            }
            if (lastGet == null) throw new IllegalStateException("TeleportData." + name + " missing BlockPos getter");
            if (lastGet.name.equals("getZ")) { bump(true); }
            else {
                bump(false);
                if (!chk) { lastGet.name = "getZ"; changed = true; }
            }
        }
        MethodNode tp = reqMethod(cn, "teleportPlayer", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        boolean foundAll = false, foundOf = false;
        for (AbstractInsnNode n = tp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/entity/Relative") && fi.name.equals("ALL")) {
                foundAll = true; bump(false);
                if (!chk) {
                    tp.instructions.set(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
                    changed = true;
                }
                break;
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Set") && mi.name.equals("of")) foundOf = true;
        }
        if (!foundAll && foundOf) bump(true);
        else if (!foundAll) throw new IllegalStateException("TeleportData.teleportPlayer missing Relative.ALL");
        return changed;
    }

    // 20. ChapterPanel.alignWidgets: Math.clamp(wd, Math.min(lbW, 800), 800)
    static boolean patchChapterPanel(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "alignWidgets", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$clampWidth")) { bump(true); return false; }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("clamp") && mi.desc.equals("(JII)I")) {
                bump(false);
                if (!chk) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clampWidth", "(JII)I", false));
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clampWidth", "(JII)I", null, null);
                    h.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(h);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("ChapterPanel.alignWidgets missing Math.clamp(JII)I");
    }

    // 21. ViewQuestPanel$ViewQuestLinksButton.gotoLink: scrollTo(x+0.5, y+0.5)
    static boolean patchViewQuestLinksButton(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "gotoLink", "(Ldev/ftb/mods/ftbquests/quest/QuestLink;)V");
        List<MethodInsnNode> xs = new ArrayList<>();
        boolean hasY = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("dev/ftb/mods/ftbquests/quest/QuestLink")) {
                if (mi.name.equals("getX")) xs.add(mi);
                if (mi.name.equals("getY")) hasY = true;
            }
        }
        if (hasY) { bump(true); return false; }
        if (xs.size() != 2) throw new IllegalStateException("gotoLink expected 2 getX(), got " + xs.size());
        bump(false);
        if (!chk) { xs.get(1).name = "getY"; return true; }
        return false;
    }

    // 22. Quest.removeDependency: remove q.id instead of this.id from depControlPoints
    static boolean patchQuest(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "removeDependency", "(Ldev/ftb/mods/ftbquests/quest/QuestObject;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("depControlPoints")) {
                AbstractInsnNode ld = nextReal(fi);
                if (ld instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD) {
                    if (lv.var == 2) { bump(true); return false; }
                    if (lv.var == 0) {
                        bump(false);
                        if (!chk) { lv.var = 2; return true; }
                        return false;
                    }
                }
            }
        }
        throw new IllegalStateException("Quest.removeDependency missing depControlPoints.remove(this.id)");
    }

    // 23. FTBQuestsNetClient.syncEditingMode: drop setEditorPermission(editingMode)
    static boolean patchFTBQuestsNetClient(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "syncEditingMode", "(Ljava/util/UUID;Z)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setEditorPermission")) {
                AbstractInsnNode ld = prevReal(mi);
                if (ld instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ILOAD && lv.var == 1) {
                    bump(false);
                    if (!chk) {
                        m.instructions.remove(lv);
                        m.instructions.remove(mi);
                        return true;
                    }
                    return false;
                }
            }
        }
        bump(true);
        return false;
    }

    // 24. QuestCategory.draw: draw background(graphics, 0, 0) at entry
    static boolean patchQuestCategory(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "draw", "(Ldev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuest;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("mezz/jei/api/gui/drawable/IDrawable") && mi.name.equals("draw")) {
                bump(true); return false;
            }
        }
        bump(false);
        if (!chk) {
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "background", "Lmezz/jei/api/gui/drawable/IDrawable;"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/drawable/IDrawable", "draw", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V", true));
            m.instructions.insert(ins);
            return true;
        }
        return false;
    }

    // 25. BarrierComponentProvider.getIcon: null-guard TeamData.get(player)
    static boolean patchBarrierComponentProvider(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "getIcon", "(Lsnownee/jade/api/BlockAccessor;Lsnownee/jade/api/config/IPluginConfig;Lsnownee/jade/api/ui/Element;)Lsnownee/jade/api/ui/Element;");
        if (hasMethod(cn, "oalgo$canEdit", "(Lnet/minecraft/world/entity/player/Player;)Z")) { bump(true); return false; }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("dev/ftb/mods/ftbquests/quest/TeamData") && mi.name.equals("get")) {
                AbstractInsnNode p2 = nextReal(mi); // getPlayer()
                AbstractInsnNode ce = nextReal(nextReal(p2)); // getCanEdit(player)
                if (ce instanceof MethodInsnNode cm && cm.name.equals("getCanEdit")) {
                    bump(false);
                    if (!chk) {
                        // Replace TeamData.get(p).getCanEdit(p) -> oalgo$canEdit(p)
                        AbstractInsnNode dupCall = nextReal(mi); // invokeinterface BlockAccessor.getPlayer()
                        AbstractInsnNode aload1 = prevReal(dupCall);
                        // Wait: exact sequence is aload 1; getPlayer(); invokestatic TeamData.get; aload 1; getPlayer(); invokevirtual getCanEdit
                        // Easiest: leave first getPlayer(), remove TeamData.get + second aload 1 + second getPlayer(), replace getCanEdit with oalgo$canEdit(Player)Z
                        AbstractInsnNode a1b = nextReal(mi);
                        AbstractInsnNode gp2 = nextReal(a1b);
                        m.instructions.remove(mi);
                        m.instructions.remove(a1b);
                        m.instructions.remove(gp2);
                        m.instructions.set(cm, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canEdit", "(Lnet/minecraft/world/entity/player/Player;)Z", false));
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$canEdit", "(Lnet/minecraft/world/entity/player/Player;)Z", null, null);
                        LabelNode lF = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lF));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/ftb/mods/ftbquests/quest/TeamData", "get", "(Lnet/minecraft/world/entity/player/Player;)Ldev/ftb/mods/ftbquests/quest/TeamData;", false));
                        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lF));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/ftb/mods/ftbquests/quest/TeamData", "getCanEdit", "(Lnet/minecraft/world/entity/player/Player;)Z", false));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        h.instructions.add(lF);
                        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
                        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        cn.methods.add(h);
                        return true;
                    }
                    return false;
                }
            }
        }
        throw new IllegalStateException("BarrierComponentProvider.getIcon missing TeamData.get().getCanEdit()");
    }

    static boolean dispatch(ClassNode cn, boolean chk) {
        return switch (cn.name) {
            case "dev/ftb/mods/ftblibrary/client/gui/widget/BaseScreen" -> patchBaseScreen(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/gui/widget/TextBox" -> patchTextBox(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/gui/input/Key" -> patchKey(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/config/gui/EditConfigScreen" -> patchSingleKey(cn, 1073742036, 86, chk);
            case "dev/ftb/mods/ftblibrary/client/gui/screens/AbstractGroupedButtonListScreen" -> patchSingleKey(cn, 1073742036, 86, chk);
            case "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen" -> patchSingleKey(cn, 1073742036, 86, chk);
            case "dev/ftb/mods/ftblibrary/nbtedit/NBTEditorScreen$ButtonNBTMap" -> patchNBTButtonMap(cn, chk);
            case "dev/ftb/mods/ftbteams/client/gui/MyTeamScreen" -> patchSingleKey(cn, 9, 43, chk);
            case "dev/ftb/mods/ftblibrary/icon/Color4I" -> patchColor4I(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/gui/CursorType" -> patchCursorType(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/gui/widget/ScrollBar" -> patchScrollBar(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/icon/RainbowIconRenderer" -> patchRainbowIcon(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/icon/ImageIconRenderer" -> patchImageIcon(cn, chk);
            case "dev/ftb/mods/ftblibrary/client/gui/widget/MultilineTextBox" -> patchMultilineTextBox(cn, chk);
            case "dev/ftb/mods/ftblibrary/neoforge/platform/transfer/simple/NeoBlockEntityTransferImpl" -> patchNeoBlockEntityTransfer(cn, chk);
            case "dev/ftb/mods/ftbteams/data/ClientTeamManagerImpl" -> patchClientTeamManager(cn, chk);
            case "dev/ftb/mods/ftbteams/data/PartyTeam" -> patchPartyTeam(cn, chk);
            case "dev/ftb/mods/ftbquests/neoforge/NeoEventHandler" -> patchNeoEventHandler(cn, chk);
            case "dev/ftb/mods/ftbquests/block/QuestBarrierBlock" -> patchQuestBarrierBlock(cn, chk);
            case "dev/ftb/mods/ftbquests/integration/PermissionsHelper" -> patchPermissionsHelper(cn, chk);
            case "dev/ftb/mods/ftbquests/block/entity/BaseBarrierBlockEntity$TeleportData" -> patchTeleportData(cn, chk);
            case "dev/ftb/mods/ftbquests/client/gui/quests/ChapterPanel" -> patchChapterPanel(cn, chk);
            case "dev/ftb/mods/ftbquests/client/gui/quests/ViewQuestPanel$ViewQuestLinksButton" -> patchViewQuestLinksButton(cn, chk);
            case "dev/ftb/mods/ftbquests/quest/Quest" -> patchQuest(cn, chk);
            case "dev/ftb/mods/ftbquests/client/FTBQuestsNetClient" -> patchFTBQuestsNetClient(cn, chk);
            case "dev/ftb/mods/ftbxmodcompat/ftbquests/jei/QuestCategory" -> patchQuestCategory(cn, chk);
            case "dev/ftb/mods/ftbxmodcompat/ftbquests/jade/BarrierComponentProvider" -> patchBarrierComponentProvider(cn, chk);
            default -> throw new IllegalStateException("Unexpected class " + cn.name);
        };
    }

    public static void main(String[] args) throws Exception {
        boolean chk = args[0].equals("check");
        Path work = Path.of(args[1]);
        int count = Integer.parseInt(args[2]);
        for (int i = 0; i < count; i++) {
            ClassNode cn = readClass(Files.readAllBytes(work.resolve("in_" + i + ".class")));
            boolean changed = dispatch(cn, chk);
            if (!chk && changed) Files.write(work.resolve("out_" + i + ".class"), writeAndVerify(cn));
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def _build_helper(work: Path, asm_dir: str | None) -> tuple[str, Path]:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    src = work / "PatchSlice32FTB.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    subprocess.check_call([find_java_tool("javac"), "-cp", cp, str(src)], cwd=work)
    return f"{work}{os.pathsep}{cp}", Path(find_java_tool("java"))


def _rewrite_jar(jar_path: Path, repl: dict[str, bytes]) -> None:
    with tempfile.TemporaryDirectory(prefix="ftb_rw_") as td:
        tmp = Path(td) / jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if name in seen:
                    continue
                seen.add(name)
                data = repl.get(name, zin.read(name))
                ctype = zipfile.ZIP_STORED if (name.startswith("META-INF/jarjar/") and name.endswith(".jar")) else info.compress_type
                ni = zipfile.ZipInfo(name, date_time=info.date_time)
                ni.compress_type = ctype
                ni.external_attr = info.external_attr
                zout.writestr(ni, data)
        shutil.move(str(tmp), str(jar_path))


def _bad_jij(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        return [i.filename for i in z.infolist() if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED]


def run_patch(jar_path: Path, check_only: bool, asm_dir: str | None) -> tuple[int, int]:
    with tempfile.TemporaryDirectory(prefix="s32_ftb_") as td:
        work = Path(td)
        cp, java = _build_helper(work, asm_dir)
        with zipfile.ZipFile(jar_path, "r") as z:
            for i, entry in enumerate(TARGETS):
                (work / f"in_{i}.class").write_bytes(z.read(entry))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", cp, "PatchSlice32FTB", mode, str(work), str(len(TARGETS))], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSlice32FTB failed (rc={r.returncode}):\n{r.stdout}\n{r.stderr}")
        p = a = -1
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                kv = dict(x.split("=") for x in line.split()[1:])
                p, a = int(kv["pending"]), int(kv["already"])
        if p < 0:
            raise RuntimeError(f"Missing RESULT: {r.stdout}")
        if not check_only and p > 0:
            repl = {entry: (work / f"out_{i}.class").read_bytes() for i, entry in enumerate(TARGETS) if (work / f"out_{i}.class").exists()}
            _rewrite_jar(jar_path, repl)
        return p, a


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="s32_ftb_st_") as td:
        t = Path(td)
        a = t / "a.jar"
        b = t / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg_p, neg_a = run_patch(a, True, asm_dir)
        run_patch(a, False, asm_dir)
        sha1 = sha256_file(a)
        run_patch(a, False, asm_dir)
        sha2 = sha256_file(a)
        run_patch(b, False, asm_dir)
        shab = sha256_file(b)
        chk_p, chk_a = run_patch(a, True, asm_dir)
        tz = verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as z:
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
        bj = _bad_jij(a)
        ok = (neg_p > 0) and (sha1 == sha2) and (sha1 == shab) and (chk_p == 0) and (tz is None) and (dups == 0) and (not bj)
        print(f"SELF_TEST[ftb] IDEM={sha1 == sha2} DET={sha1 == shab} NEG={neg_p > 0} (neg_p={neg_p}, neg_a={neg_a}, post_p={chk_p}, post_a={chk_a}) testzip={tz} dups={dups} bad_jij={bj} sha256={sha1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.target)
    if args.self_test:
        return self_test(jar, args.asm_dir)
    if args.check:
        p, a = run_patch(jar, True, args.asm_dir)
        print(f"{'ALREADY_PATCHED' if p == 0 else 'NEEDS_PATCH'} {jar.name} (pending={p}, already={a})")
        return 0 if p == 0 else 1
    p, a = run_patch(jar, False, args.asm_dir)
    print(f"APPLIED {jar.name} pending={p} already={a} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
