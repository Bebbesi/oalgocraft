#!/usr/bin/env python3
"""
Idempotent, deterministic OW2 ASM 9.x patcher for ArsNouveau-Suite-26.4.jar
(and its nested JiJ META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar).

Fixes all verified MC 26.4 / SDL3 Spell Book UI & Spell Execution bugs:
  Part A (nuggets JiJ):
    1. CopyEditBox: wire MC 26.4 SDL3 text input (onTextInputFocusChange /
       setTextInputArea), call onValueChange(s) in deleteCharsToPos so
       Backspace/Delete re-filters search, and enforce opaque alpha on
       setTextColor / setTextColorUneditable.
    2. NoShadowTextField: enforce opaque alpha on all 4 text() calls and
       update SDL3 textInputArea in extractWidgetRenderState.
    3. GuiHelpers & NuggetMultilLineLabel$2: enforce opaque alpha on the
       unpatched centered/left-aligned text draw overloads.
    4. nuggets GuiRadialMenu: map SDL3 digit scancodes (30..38 -> 1..9, 39 -> 0)
       in keyPressed instead of legacy GLFW (key - 48).

  Part B (ArsNouveau-Suite outer jar):
    5. 18 velocity/physics classes (EffectLeap, EffectLaunch, EffectKnockback,
       EffectPull, EffectGravity, EffectRotate, EffectSnare, EffectAnimate,
       RewindEntityData, BounceTimedEvent, BounceEffect, GravityEffect,
       BeltOfLevitation, JumpingRing, ChimeraLeapRamGoal, DecoyBehavior,
       FrogBehavior, RepositoryCatalogTile): rewrite PUTFIELD Entity.needsSync
       -> Entity.syncVelocity so MC 26.4 ServerEntity sends
       ClientboundSetEntityMotionPacket to the caster/target client.
    6. PacketCastSpell & PacketQuickCast: call setYRot in addition to
       setYHeadRot (and restore both) so spells aim where the player looks.
    7. SearchBar, EnterTextField, GlyphUnlockMenu: replace 0-alpha 12694931
       (0x00C1B593) with legible opaque dark-parchment ink (0xFF5C4B3B).
    8. GuiSpellBook & BaseDocScreen: enable/disable SDL3 text input cleanly in
       init()/removed(), override isInputCaptured(), and fix GuiSpellBook's
       half-ported keyPressed scancode guard.
    9. RenderUtils.drawItemAsIcon: render translucent parchment dimming veil
       over invalid/unclickable glyphs when renderTransparent == true.
   10. KeyHandler & ModKeyBindings: respect KeyModifier (ALT/CTRL/SHIFT),
       isUnbound(), and InputConstants.Type (KEYBOARD vs MOUSE); replace
       legacy -1 keycodes with 0 (InputConstants.UNKNOWN); fix MouseButtonInfo
       left-click button 0 -> 1.
   11. arsnouveau GuiRadialMenu: map SDL3 digit scancodes and fix
       MouseButtonInfo(1, 0).
   12. SpellUtil.rayTrace: prevent MathUtil.getLookedAtEntity (unoccluded
       entity scan) from hijacking Touch/rayTrace casts when a solid block hit
       is closer than the entity hit.

Invariants:
  - ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY
  - Explicit FrameNode on every new branch target
  - Nested JiJ JAR written with ZIP_STORED; stale .SF/.RSA/.DSA/.EC stripped
  - Deterministic & idempotent (--check / --apply / --self-test)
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

from jar_tools import find_asm_classpath, find_java_tool as find_java_bin

JIJ_NUGGETS = "META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar"
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")

JAVA_ASM_TOOL = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class ArsSpellbookFullPatch {
    private static final String MARKER_FIELD = "oalgo$spellbookFullPatchedV1";
    private static final int PARCHMENT_INK = 0xFF5C4B3B;
    private static final int PARCHMENT_VEIL = 0xA8F0E2C8;

    private static final Set<String> VELOCITY_SYNC_CLASSES = Set.of(
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectLeap.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectLaunch.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectKnockback.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectPull.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectGravity.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectRotate.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectSnare.class",
        "com/hollingsworth/arsnouveau/common/spell/effect/EffectAnimate.class",
        "com/hollingsworth/arsnouveau/common/spell/rewind/RewindEntityData.class",
        "com/hollingsworth/arsnouveau/api/event/BounceTimedEvent.class",
        "com/hollingsworth/arsnouveau/common/potions/BounceEffect.class",
        "com/hollingsworth/arsnouveau/common/potions/GravityEffect.class",
        "com/hollingsworth/arsnouveau/common/items/curios/BeltOfLevitation.class",
        "com/hollingsworth/arsnouveau/common/items/curios/JumpingRing.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/chimera/ChimeraLeapRamGoal.class",
        "com/hollingsworth/arsnouveau/common/mob_jar/DecoyBehavior.class",
        "com/hollingsworth/arsnouveau/common/mob_jar/FrogBehavior.class",
        "com/hollingsworth/arsnouveau/common/block/tile/RepositoryCatalogTile.class"
    );

    private static final String[] NUGGETS_TARGETS = {
        "com/hollingsworth/nuggets/client/gui/CopyEditBox.class",
        "com/hollingsworth/nuggets/client/gui/NoShadowTextField.class",
        "com/hollingsworth/nuggets/client/gui/GuiHelpers.class",
        "com/hollingsworth/nuggets/client/gui/NuggetMultilLineLabel$2.class",
        "com/hollingsworth/nuggets/client/gui/radial/GuiRadialMenu.class"
    };

    private static final String[] ARS_EXTRA_TARGETS = {
        "com/hollingsworth/arsnouveau/common/network/PacketCastSpell.class",
        "com/hollingsworth/arsnouveau/common/network/PacketQuickCast.class",
        "com/hollingsworth/arsnouveau/client/gui/SearchBar.class",
        "com/hollingsworth/arsnouveau/client/gui/book/EnterTextField.class",
        "com/hollingsworth/arsnouveau/client/gui/book/GlyphUnlockMenu.class",
        "com/hollingsworth/arsnouveau/client/gui/book/GuiSpellBook.class",
        "com/hollingsworth/arsnouveau/client/gui/documentation/BaseDocScreen.class",
        "com/hollingsworth/arsnouveau/client/gui/utils/RenderUtils.class",
        "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings.class",
        "com/hollingsworth/arsnouveau/client/keybindings/KeyHandler.class",
        "com/hollingsworth/arsnouveau/client/gui/radial_menu/GuiRadialMenu.class",
        "com/hollingsworth/arsnouveau/api/util/SpellUtil.class"
    };

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER_FIELD.equals(f.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasMarker(cn)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER_FIELD, "Z", null, 1
            ));
        }
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    /** Branchless ARGB opaque-alpha fixup: (c & 0xFF000000) == 0 ? (c | 0xFF000000) : c */
    private static InsnList branchlessAlphaFixup() {
        InsnList il = new InsnList();
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.IUSHR));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.IOR));
        return il;
    }

    private static MethodNode makeSdlDigitIndexMethod() {
        // private static int oalgo$sdlDigitIndex(int key)
        // SDL3: KEY_1..KEY_9 = 30..38 -> 1..9; KEY_0 = 39 -> 0; else -1
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$sdlDigitIndex", "(I)I", null, null
        );
        LabelNode lCheckZero = new LabelNode();
        LabelNode lNeg = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 30));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lCheckZero));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 38));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCheckZero));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 29));
        mn.instructions.add(new InsnNode(Opcodes.ISUB));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lCheckZero);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 39));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNeg));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lNeg);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static byte[] writeClass(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // ---- PART A: NUGGETS JIJ ----

    private static byte[] patchCopyEditBox(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        final String SELF = "com/hollingsworth/nuggets/client/gui/CopyEditBox";

        // 1. Add protected void oalgo$syncTextInput()V
        if (!hasMethod(cn, "oalgo$syncTextInput", "()V")) {
            MethodNode syncM = new MethodNode(
                Opcodes.ACC_PROTECTED | Opcodes.ACC_SYNTHETIC,
                "oalgo$syncTextInput", "()V", null, null
            );
            LabelNode lEnd = new LabelNode();
            syncM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false
            ));
            syncM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            syncM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            syncM.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            syncM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            syncM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            syncM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            syncM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SELF, "canConsumeInput", "()Z", false
            ));
            syncM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            syncM.instructions.add(lEnd);
            syncM.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/client/Minecraft"}, 0, null
            ));
            syncM.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(syncM);
        }

        // 2. Add protected void oalgo$updateTextInputArea()V
        if (!hasMethod(cn, "oalgo$updateTextInputArea", "()V")) {
            MethodNode areaM = new MethodNode(
                Opcodes.ACC_PROTECTED | Opcodes.ACC_SYNTHETIC,
                "oalgo$updateTextInputArea", "()V", null, null
            );
            LabelNode lDone0 = new LabelNode();
            LabelNode lDone1 = new LabelNode();
            LabelNode lDone2 = new LabelNode();
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            areaM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SELF, "canConsumeInput", "()Z", false
            ));
            areaM.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone0));
            areaM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false
            ));
            areaM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            areaM.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone1));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            areaM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "textInputManager",
                "()Lcom/mojang/blaze3d/platform/TextInputManager;", false
            ));
            areaM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            areaM.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone2));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            areaM.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getX", "()I", false));
            areaM.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            areaM.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "getY", "()I", false));
            areaM.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            areaM.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            areaM.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            areaM.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            areaM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "width", "I"));
            areaM.instructions.add(new InsnNode(Opcodes.IADD));
            areaM.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            areaM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            areaM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SELF, "height", "I"));
            areaM.instructions.add(new InsnNode(Opcodes.IADD));
            areaM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/TextInputManager",
                "setTextInputArea", "(IIII)V", false
            ));
            areaM.instructions.add(lDone2);
            areaM.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 2,
                new Object[]{"net/minecraft/client/Minecraft", "com/mojang/blaze3d/platform/TextInputManager"},
                0, null
            ));
            areaM.instructions.add(new InsnNode(Opcodes.RETURN));
            areaM.instructions.add(lDone1);
            areaM.instructions.add(new FrameNode(
                Opcodes.F_CHOP, 1, null, 0, null
            ));
            areaM.instructions.add(new InsnNode(Opcodes.RETURN));
            areaM.instructions.add(lDone0);
            areaM.instructions.add(new FrameNode(
                Opcodes.F_CHOP, 1, null, 0, null
            ));
            areaM.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(areaM);
        }

        // 2b. Add private static int oalgo$mapEditKey(KeyEvent)I to map MC 26.4 SDL3 shortcutKey/scancodes
        // to the legacy GLFW keycodes expected by CopyEditBox.keyPressed's tableswitch (259..269).
        if (!hasMethod(cn, "oalgo$mapEditKey", "(Lnet/minecraft/client/input/KeyEvent;)I")) {
            MethodNode mapM = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$mapEditKey", "(Lnet/minecraft/client/input/KeyEvent;)I", null, null
            );
            LabelNode lKey = new LabelNode();
            LabelNode lDef = new LabelNode();
            LabelNode l259 = new LabelNode();
            LabelNode l261 = new LabelNode();
            LabelNode l262 = new LabelNode();
            LabelNode l263 = new LabelNode();
            LabelNode l268 = new LabelNode();
            LabelNode l269 = new LabelNode();

            mapM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mapM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "shortcutKey", "()I", false
            ));
            mapM.instructions.add(new LookupSwitchInsnNode(
                lKey,
                new int[]{8, 127, 1073741898, 1073741901, 1073741903, 1073741904},
                new LabelNode[]{l259, l261, l268, l269, l262, l263}
            ));

            mapM.instructions.add(lKey);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mapM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "key", "()I", false
            ));
            mapM.instructions.add(new LookupSwitchInsnNode(
                lDef,
                new int[]{42, 74, 76, 77, 79, 80},
                new LabelNode[]{l259, l268, l261, l269, l262, l263}
            ));

            mapM.instructions.add(l259);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 259));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));

            mapM.instructions.add(l261);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 261));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));

            mapM.instructions.add(l262);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 262));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));

            mapM.instructions.add(l263);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 263));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));

            mapM.instructions.add(l268);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 268));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));

            mapM.instructions.add(l269);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 269));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));

            mapM.instructions.add(lDef);
            mapM.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mapM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mapM.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "key", "()I", false
            ));
            mapM.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(mapM);
        }

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if ("keyPressed".equals(mn.name) && "(Lnet/minecraft/client/input/KeyEvent;)Z".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/client/input/KeyEvent".equals(mi.owner)
                            && "key".equals(mi.name) && "()I".equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, SELF, "oalgo$mapEditKey",
                            "(Lnet/minecraft/client/input/KeyEvent;)I", false
                        ));
                        hits++;
                        break;
                    }
                }
            } else if (("setFocused".equals(mn.name) || "setEditable".equals(mn.name) || "setVisible".equals(mn.name))
                    && "(Z)V".equals(mn.desc)) {
                List<AbstractInsnNode> rets = new ArrayList<>();
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn.getOpcode() == Opcodes.RETURN) rets.add(insn);
                }
                for (AbstractInsnNode r : rets) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "oalgo$syncTextInput", "()V", false));
                    mn.instructions.insertBefore(r, call);
                    hits++;
                }
            } else if ("extractWidgetRenderState".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V".equals(mn.desc)) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, "oalgo$updateTextInputArea", "()V", false));
                mn.instructions.insert(call);
                hits++;
            } else if ("deleteCharsToPos".equals(mn.name) && "(I)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "moveCursorTo".equals(mi.name) && "(IZ)V".equals(mi.desc)) {
                        InsnList call = new InsnList();
                        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        call.add(new MethodInsnNode(
                            Opcodes.INVOKESPECIAL, SELF, "onValueChange", "(Ljava/lang/String;)V", false
                        ));
                        mn.instructions.insert(mi, call);
                        hits++;
                        break;
                    }
                }
            } else if (("setTextColor".equals(mn.name) || "setTextColorUneditable".equals(mn.name))
                    && "(I)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD) {
                        mn.instructions.insertBefore(fi, branchlessAlphaFixup());
                        hits++;
                        break;
                    }
                }
            }
        }
        if (hits < 8) throw new IllegalStateException("CopyEditBox expected >=8 hits, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchNoShadowTextField(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if ("extractWidgetRenderState".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V".equals(mn.desc)) {
                InsnList areaCall = new InsnList();
                areaCall.add(new VarInsnNode(Opcodes.ALOAD, 0));
                areaCall.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "com/hollingsworth/nuggets/client/gui/CopyEditBox",
                    "oalgo$updateTextInputArea", "()V", false
                ));
                mn.instructions.insert(areaCall);
                hits++;

                List<AbstractInsnNode> targets = new ArrayList<>();
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/client/gui/GuiGraphicsExtractor".equals(mi.owner)
                            && "text".equals(mi.name)
                            && mi.desc.endsWith("IIIZ)V")) {
                        AbstractInsnNode shadowInsn = mi.getPrevious();
                        if (shadowInsn != null && (shadowInsn.getOpcode() == Opcodes.ICONST_0 || shadowInsn.getOpcode() == Opcodes.ICONST_1)) {
                            targets.add(shadowInsn);
                        }
                    }
                }
                for (AbstractInsnNode t : targets) {
                    mn.instructions.insertBefore(t, branchlessAlphaFixup());
                    hits++;
                }
            }
        }
        if (hits != 5) throw new IllegalStateException("NoShadowTextField expected 5 hits, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchGuiHelpers(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            boolean target =
                ("drawCenteredStringNoShadow".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/Font;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/util/FormattedCharSequence;III)V".equals(mn.desc))
                || ("drawCenteredString".equals(mn.name)
                    && ("(Lnet/minecraft/client/gui/Font;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/util/FormattedCharSequence;III)V".equals(mn.desc)
                        || "(Lnet/minecraft/client/gui/Font;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/network/chat/Component;III)V".equals(mn.desc)));
            if (!target) continue;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                    mn.instructions.insert(vi, branchlessAlphaFixup());
                    hits++;
                    break;
                }
            }
        }
        if (hits != 3) throw new IllegalStateException("GuiHelpers expected 3 hits, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchNuggetMultiLineLabel2(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (("renderLeftAligned".equals(mn.name) || "renderLeftAlignedNoShadow".equals(mn.name))
                    && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V".equals(mn.desc)
                    || ("renderLeftAlignedNoShadow".equals(mn.name)
                        && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)I".equals(mn.desc))) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 5) {
                        mn.instructions.insert(vi, branchlessAlphaFixup());
                        hits++;
                        break;
                    }
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("NuggetMultilLineLabel$2 expected 2 hits, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchRadialMenu(byte[] raw, boolean fixMouseButtonInfo) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        if (!hasMethod(cn, "oalgo$sdlDigitIndex", "(I)I")) {
            cn.methods.add(makeSdlDigitIndexMethod());
        }

        int keyHits = 0;
        int mouseHits = 0;
        for (MethodNode mn : cn.methods) {
            if ("keyPressed".equals(mn.name) && "(Lnet/minecraft/client/input/KeyEvent;)Z".equals(mn.desc)) {
                AbstractInsnNode cur = mn.instructions.getFirst();
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    if (cur instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 48
                            && next != null && next.getOpcode() == Opcodes.ISUB) {
                        AbstractInsnNode after = next.getNext();
                        mn.instructions.set(cur, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$sdlDigitIndex", "(I)I", false
                        ));
                        mn.instructions.remove(next);
                        keyHits++;
                        cur = after;
                        continue;
                    }
                    if (fixMouseButtonInfo && cur instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "net/minecraft/client/input/MouseButtonInfo".equals(mi.owner)
                            && "<init>".equals(mi.name) && "(II)V".equals(mi.desc)) {
                        AbstractInsnNode mods = mi.getPrevious();
                        AbstractInsnNode btn = mods != null ? mods.getPrevious() : null;
                        if (btn != null && btn.getOpcode() == Opcodes.ICONST_0) {
                            mn.instructions.set(btn, new InsnNode(Opcodes.ICONST_1));
                            mouseHits++;
                        }
                    }
                    cur = next;
                }
            }
        }
        if (keyHits != 1) throw new IllegalStateException(cn.name + " keyHits=" + keyHits);
        if (fixMouseButtonInfo && mouseHits != 1) throw new IllegalStateException(cn.name + " mouseHits=" + mouseHits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    // ---- PART B: ARS NOUVEAU OUTER JAR ----

    private static byte[] patchVelocitySync(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.PUTFIELD
                        && "needsSync".equals(fi.name)
                        && "Z".equals(fi.desc)) {
                    fi.name = "syncVelocity";
                    hits++;
                }
            }
        }
        if (hits == 0) throw new IllegalStateException(cn.name + " had 0 needsSync PUTFIELD hits");
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchPacketCastYRot(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if ("onServerReceived".equals(mn.name)) {
                List<MethodInsnNode> targets = new ArrayList<>();
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "setYHeadRot".equals(mi.name) && "(F)V".equals(mi.desc)) {
                        targets.add(mi);
                    }
                }
                for (MethodInsnNode mi : targets) {
                    InsnList dupAndSet = new InsnList();
                    dupAndSet.add(new InsnNode(Opcodes.DUP2));
                    dupAndSet.add(new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, mi.owner, "setYRot", "(F)V", false
                    ));
                    mn.instructions.insertBefore(mi, dupAndSet);
                    hits++;
                }
            }
        }
        if (hits != 2) throw new IllegalStateException(cn.name + " expected 2 setYHeadRot hits, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchParchmentTextColor(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof LdcInsnNode ldc && Integer.valueOf(12694931).equals(ldc.cst)) {
                    ldc.cst = PARCHMENT_INK;
                    hits++;
                }
            }
        }
        if (hits == 0) throw new IllegalStateException(cn.name + " expected >=1 ldc 12694931 hit");
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchRenderUtils(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if ("drawItemAsIcon".equals(mn.name)
                    && "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIIZ)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/client/gui/GuiGraphicsExtractor".equals(mi.owner)
                            && "item".equals(mi.name)
                            && "(Lnet/minecraft/world/item/ItemStack;II)V".equals(mi.desc)) {
                        LabelNode lSkip = new LabelNode();
                        InsnList veil = new InsnList();
                        veil.add(new VarInsnNode(Opcodes.ILOAD, 5));
                        veil.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
                        veil.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        veil.add(new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor",
                            "nextStratum", "()V", false
                        ));
                        veil.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        veil.add(new InsnNode(Opcodes.ICONST_0));
                        veil.add(new InsnNode(Opcodes.ICONST_0));
                        veil.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                        veil.add(new IntInsnNode(Opcodes.BIPUSH, 16));
                        veil.add(new LdcInsnNode(PARCHMENT_VEIL));
                        veil.add(new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor",
                            "fill", "(IIIII)V", false
                        ));
                        veil.add(lSkip);
                        veil.add(new FrameNode(
                            Opcodes.F_FULL,
                            8,
                            new Object[]{
                                "net/minecraft/world/item/ItemStack",
                                "net/minecraft/client/gui/GuiGraphicsExtractor",
                                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                                "org/joml/Matrix3x2fStack",
                                Opcodes.FLOAT
                            },
                            0, new Object[0]
                        ));
                        mn.instructions.insert(mi, veil);
                        hits++;
                        break;
                    }
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("RenderUtils expected 1 hit, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchGuiSpellBook(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        final String SELF = "com/hollingsworth/arsnouveau/client/gui/book/GuiSpellBook";

        // 1. Helper: private void oalgo$setBookTextInput(boolean active)
        if (!hasMethod(cn, "oalgo$setBookTextInput", "(Z)V")) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$setBookTextInput", "(Z)V", null, null
            );
            LabelNode lEnd = new LabelNode();
            LabelNode lAfterSearch = new LabelNode();
            LabelNode lAfterName = new LabelNode();
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            // mc.onTextInputFocusChange(this, active)
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            // if (!active) also clear searchBar & spellNameBox
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lAfterSearch));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            m.instructions.add(lAfterSearch);
            m.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/client/Minecraft"}, 0, null
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "spellNameBox", "Lcom/hollingsworth/arsnouveau/client/gui/book/EnterTextField;"
            ));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lAfterName));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "spellNameBox", "Lcom/hollingsworth/arsnouveau/client/gui/book/EnterTextField;"
            ));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            m.instructions.add(lAfterName);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(lEnd);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // 2. Helper: private static boolean oalgo$canAutoFocusSearch(KeyEvent ev)
        // Only return true for editing/clipboard keys that CopyEditBox.keyPressed actually consumes;
        // normal printable letters must fall through to charTyped so keyPressed never clears focus
        // and calls SDL_StopTextInput() before charTyped fires.
        if (!hasMethod(cn, "oalgo$canAutoFocusSearch", "(Lnet/minecraft/client/input/KeyEvent;)Z")) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$canAutoFocusSearch", "(Lnet/minecraft/client/input/KeyEvent;)Z", null, null
            );
            LabelNode lTrue = new LabelNode();
            LabelNode lCheckKey = new LabelNode();
            LabelNode lFalse = new LabelNode();
            for (String pred : new String[]{"isSelectAll", "isCopy", "isPaste", "isCut"}) {
                m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", pred, "()Z", false
                ));
                m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            }
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "shortcutKey", "()I", false
            ));
            m.instructions.add(new LookupSwitchInsnNode(
                lCheckKey,
                new int[]{8, 127, 1073741898, 1073741901, 1073741903, 1073741904},
                new LabelNode[]{lTrue, lTrue, lTrue, lTrue, lTrue, lTrue}
            ));
            m.instructions.add(lCheckKey);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "key", "()I", false
            ));
            m.instructions.add(new LookupSwitchInsnNode(
                lFalse,
                new int[]{42, 74, 76, 77, 79, 80},
                new LabelNode[]{lTrue, lTrue, lTrue, lTrue, lTrue, lTrue}
            ));

            m.instructions.add(lTrue);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            m.instructions.add(lFalse);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // 2b. Override setFocused(GuiEventListener) so clicking non-text widgets (e.g. GlyphButton)
        // reclaims SDL3 text input for GuiSpellBook's type-to-search.
        if (!hasMethod(cn, "setFocused", "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)V")) {
            MethodNode sf = new MethodNode(
                Opcodes.ACC_PUBLIC, "setFocused",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)V", null, null
            );
            LabelNode lDone = new LabelNode();
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            sf.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, cn.superName, "setFocused",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;)V", false
            ));
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            sf.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            sf.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDone));
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            sf.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "spellNameBox", "Lcom/hollingsworth/arsnouveau/client/gui/book/EnterTextField;"
            ));
            sf.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDone));
            sf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            sf.instructions.add(new InsnNode(Opcodes.ICONST_1));
            sf.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, SELF, "oalgo$setBookTextInput", "(Z)V", false
            ));
            sf.instructions.add(lDone);
            sf.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            sf.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(sf);
        }

        // 3. Add public void removed()V
        if (!hasMethod(cn, "removed", "()V")) {
            MethodNode rm = new MethodNode(Opcodes.ACC_PUBLIC, "removed", "()V", null, null);
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, cn.superName, "removed", "()V", false
            ));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rm.instructions.add(new InsnNode(Opcodes.ICONST_0));
            rm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, SELF, "oalgo$setBookTextInput", "(Z)V", false
            ));
            rm.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(rm);
        }

        // 4. Add public boolean isInputCaptured()Z
        if (!hasMethod(cn, "isInputCaptured", "()Z")) {
            MethodNode ic = new MethodNode(Opcodes.ACC_PUBLIC, "isInputCaptured", "()Z", null, null);
            LabelNode lCheckName = new LabelNode();
            LabelNode lFalse = new LabelNode();
            ic.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ic.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            ic.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCheckName));
            ic.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ic.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            ic.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/client/gui/SearchBar", "isFocused", "()Z", false
            ));
            ic.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCheckName));
            ic.instructions.add(new InsnNode(Opcodes.ICONST_1));
            ic.instructions.add(new InsnNode(Opcodes.IRETURN));

            ic.instructions.add(lCheckName);
            ic.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            ic.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ic.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "spellNameBox", "Lcom/hollingsworth/arsnouveau/client/gui/book/EnterTextField;"
            ));
            ic.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            ic.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ic.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "spellNameBox", "Lcom/hollingsworth/arsnouveau/client/gui/book/EnterTextField;"
            ));
            ic.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/client/gui/book/EnterTextField", "isFocused", "()Z", false
            ));
            ic.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            ic.instructions.add(new InsnNode(Opcodes.ICONST_1));
            ic.instructions.add(new InsnNode(Opcodes.IRETURN));

            ic.instructions.add(lFalse);
            ic.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            ic.instructions.add(new InsnNode(Opcodes.ICONST_0));
            ic.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(ic);
        }

        int initHits = 0;
        int kpHits = 0;
        for (MethodNode mn : cn.methods) {
            if ("init".equals(mn.name) && "()V".equals(mn.desc)) {
                List<AbstractInsnNode> rets = new ArrayList<>();
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn.getOpcode() == Opcodes.RETURN) rets.add(insn);
                }
                for (AbstractInsnNode r : rets) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    call.add(new InsnNode(Opcodes.ICONST_1));
                    call.add(new MethodInsnNode(
                        Opcodes.INVOKESPECIAL, SELF, "oalgo$setBookTextInput", "(Z)V", false
                    ));
                    mn.instructions.insertBefore(r, call);
                    initHits++;
                }
            } else if ("keyPressed".equals(mn.name) && "(Lnet/minecraft/client/input/KeyEvent;)Z".equals(mn.desc)) {
                // Find: sipush 224; if_icmpeq L_ret_false
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 224) {
                        AbstractInsnNode prev = ii.getPrevious();
                        AbstractInsnNode next = ii.getNext();
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2
                                && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ) {
                            LabelNode lRetFalse = ji.label;
                            // Insert before `iload_2; sipush 224`:
                            // if (!oalgo$canAutoFocusSearch(ev)) return false (jump to lRetFalse)
                            // if (spellNameBox != null && spellNameBox.isFocused()) jump to lRetFalse
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            guard.add(new MethodInsnNode(
                                Opcodes.INVOKESTATIC, SELF, "oalgo$canAutoFocusSearch",
                                "(Lnet/minecraft/client/input/KeyEvent;)Z", false
                            ));
                            guard.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
                            mn.instructions.insertBefore(prev, guard);
                            kpHits++;
                            break;
                        }
                    }
                }
            }
        }
        if (initHits == 0 || kpHits != 1) {
            throw new IllegalStateException("GuiSpellBook initHits=" + initHits + " kpHits=" + kpHits);
        }
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchBaseDocScreen(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        final String SELF = "com/hollingsworth/arsnouveau/client/gui/documentation/BaseDocScreen";
        if (!hasField(cn, "oalgo$transitioning")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$transitioning", "Z", null, null
            ));
        }
        if (!hasMethod(cn, "oalgo$enableDocTextInput", "()V")) {
            MethodNode en = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$enableDocTextInput", "()V", null, null
            );
            LabelNode lEnd = new LabelNode();
            en.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false
            ));
            en.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            en.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            en.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            en.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            en.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            en.instructions.add(new InsnNode(Opcodes.ICONST_1));
            en.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            en.instructions.add(lEnd);
            en.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/client/Minecraft"}, 0, null
            ));
            en.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(en);
        }
        if (!hasMethod(cn, "removed", "()V")) {
            MethodNode rm = new MethodNode(Opcodes.ACC_PUBLIC, "removed", "()V", null, null);
            LabelNode lNormal = new LabelNode();
            LabelNode lAfterSearch = new LabelNode();
            LabelNode lEnd = new LabelNode();
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rm.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "removed", "()V", false));
            // Skip SDL_StopTextInput when transitioning between BaseDocScreens (e.g. IndexScreen -> SearchScreen)
            rm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SELF, "oalgo$transitioning", "Z"));
            rm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));
            rm.instructions.add(new InsnNode(Opcodes.ICONST_0));
            rm.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, SELF, "oalgo$transitioning", "Z"));
            rm.instructions.add(new InsnNode(Opcodes.RETURN));

            rm.instructions.add(lNormal);
            rm.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            rm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
                "()Lnet/minecraft/client/Minecraft;", false
            ));
            rm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rm.instructions.add(new InsnNode(Opcodes.ICONST_0));
            rm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rm.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            rm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lAfterSearch));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rm.instructions.add(new FieldInsnNode(
                Opcodes.GETFIELD, SELF, "searchBar", "Lcom/hollingsworth/arsnouveau/client/gui/SearchBar;"
            ));
            rm.instructions.add(new InsnNode(Opcodes.ICONST_0));
            rm.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "onTextInputFocusChange",
                "(Lnet/minecraft/client/gui/components/events/GuiEventListener;Z)V", false
            ));
            rm.instructions.add(lAfterSearch);
            rm.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/client/Minecraft"}, 0, null
            ));
            rm.instructions.add(lEnd);
            rm.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            rm.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(rm);
        }
        int initHits = 0;
        int transHits = 0;
        for (MethodNode mn : cn.methods) {
            if ("init".equals(mn.name) && "()V".equals(mn.desc)) {
                List<AbstractInsnNode> rets = new ArrayList<>();
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn.getOpcode() == Opcodes.RETURN) rets.add(insn);
                }
                for (AbstractInsnNode r : rets) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SELF, "oalgo$enableDocTextInput", "()V", false));
                    mn.instructions.insertBefore(r, call);
                    initHits++;
                }
            } else if ("transition".equals(mn.name) || "goBack".equals(mn.name)) {
                List<MethodInsnNode> setScreens = new ArrayList<>();
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/client/gui/Gui".equals(mi.owner)
                            && "setScreen".equals(mi.name)
                            && "(Lnet/minecraft/client/gui/screens/Screen;)V".equals(mi.desc)) {
                        setScreens.add(mi);
                    }
                }
                for (MethodInsnNode mi : setScreens) {
                    InsnList before = new InsnList();
                    before.add(new InsnNode(Opcodes.ICONST_1));
                    before.add(new FieldInsnNode(Opcodes.PUTSTATIC, SELF, "oalgo$transitioning", "Z"));
                    mn.instructions.insertBefore(mi, before);
                    InsnList after = new InsnList();
                    after.add(new InsnNode(Opcodes.ICONST_0));
                    after.add(new FieldInsnNode(Opcodes.PUTSTATIC, SELF, "oalgo$transitioning", "Z"));
                    mn.instructions.insert(mi, after);
                    transHits++;
                }
            }
        }
        if (initHits == 0 || transHits != 2) {
            throw new IllegalStateException("BaseDocScreen initHits=" + initHits + " transHits=" + transHits);
        }
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchModKeyBindings(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int clinitHits = 0;
        int qsHits = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn.getOpcode() == Opcodes.ICONST_M1) {
                        AbstractInsnNode next = insn.getNext();
                        if (next instanceof FieldInsnNode fi && "CATEGORY".equals(fi.name)) {
                            mn.instructions.set(insn, new InsnNode(Opcodes.ICONST_0));
                            clinitHits++;
                        }
                    }
                }
            } else if ("usedQuickSlot".equals(mn.name) && "(I)I".equals(mn.desc)) {
                // Replace body cleanly: check !isUnbound() && value == key && modifier.isActive(context)
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lDone = new LabelNode();
                // if (key <= 0) return -1;
                mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFLE, lDone));
                mn.instructions.add(new FieldInsnNode(
                    Opcodes.GETSTATIC, "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings$QuickSlot",
                    "VALUES", "[Lcom/hollingsworth/arsnouveau/client/registry/ModKeyBindings$QuickSlot;"
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
                mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
                mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
                mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));

                mn.instructions.add(lLoop);
                mn.instructions.add(new FrameNode(
                    Opcodes.F_FULL, 4,
                    new Object[]{
                        Opcodes.INTEGER,
                        "[Lcom/hollingsworth/arsnouveau/client/registry/ModKeyBindings$QuickSlot;",
                        Opcodes.INTEGER, Opcodes.INTEGER
                    },
                    0, new Object[0]
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                mn.instructions.add(new InsnNode(Opcodes.AALOAD));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings$QuickSlot",
                    "key", "()Lnet/minecraft/client/KeyMapping;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping", "isUnbound", "()Z", false
                ));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                    "getKey", "()Lcom/mojang/blaze3d/platform/InputConstants$Key;", false
                ));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/InputConstants$Key", "getValue", "()I", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNext));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                    "getKeyModifier", "()Lnet/neoforged/neoforge/client/settings/KeyModifier;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                    "getKeyConflictContext", "()Lnet/neoforged/neoforge/client/settings/IKeyConflictContext;", false
                ));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/settings/KeyModifier",
                    "isActive", "(Lnet/neoforged/neoforge/client/settings/IKeyConflictContext;)Z", false
                ));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.add(new FieldInsnNode(
                    Opcodes.GETFIELD, "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings$QuickSlot",
                    "slot", "I"
                ));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));

                mn.instructions.add(lNext);
                mn.instructions.add(new FrameNode(
                    Opcodes.F_FULL, 4,
                    new Object[]{
                        Opcodes.INTEGER,
                        "[Lcom/hollingsworth/arsnouveau/client/registry/ModKeyBindings$QuickSlot;",
                        Opcodes.INTEGER, Opcodes.INTEGER
                    },
                    0, new Object[0]
                ));
                mn.instructions.add(new IincInsnNode(3, 1));
                mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

                mn.instructions.add(lDone);
                mn.instructions.add(new FrameNode(
                    Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]
                ));
                mn.instructions.add(new InsnNode(Opcodes.ICONST_M1));
                mn.instructions.add(new InsnNode(Opcodes.IRETURN));
                qsHits++;
            }
        }
        if (clinitHits != 11 || qsHits != 1) {
            throw new IllegalStateException("ModKeyBindings clinitHits=" + clinitHits + " qsHits=" + qsHits);
        }
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchKeyHandler(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        final String SELF = "com/hollingsworth/arsnouveau/client/keybindings/KeyHandler";

        if (!hasField(cn, "oalgo$isMouseEvent")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isMouseEvent", "Z", null, null
            ));
        }

        // Helper: private static boolean oalgo$matches(KeyMapping km, int code)
        if (!hasMethod(cn, "oalgo$matches", "(Lnet/minecraft/client/KeyMapping;I)Z")) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$matches", "(Lnet/minecraft/client/KeyMapping;I)Z", null, null
            );
            LabelNode lFalse = new LabelNode();
            LabelNode lKeyboard = new LabelNode();
            LabelNode lCheckType = new LabelNode();
            // if (km == null || code <= 0 || km.isUnbound()) return false;
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping", "isUnbound", "()Z", false
            ));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
            // InputConstants.Key k = km.getKey();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                "getKey", "()Lcom/mojang/blaze3d/platform/InputConstants$Key;", false
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/InputConstants$Key", "getValue", "()I", false
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
            // check type: MOUSE vs KEYBOARD
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/InputConstants$Key",
                "getType", "()Lcom/mojang/blaze3d/platform/InputConstants$Type;", false
            ));
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SELF, "oalgo$isMouseEvent", "Z"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lKeyboard));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "com/mojang/blaze3d/platform/InputConstants$Type",
                "MOUSE", "Lcom/mojang/blaze3d/platform/InputConstants$Type;"
            ));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCheckType));

            m.instructions.add(lKeyboard);
            m.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3,
                new Object[]{"net/minecraft/client/KeyMapping", Opcodes.INTEGER, "com/mojang/blaze3d/platform/InputConstants$Key"},
                1, new Object[]{"com/mojang/blaze3d/platform/InputConstants$Type"}
            ));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "com/mojang/blaze3d/platform/InputConstants$Type",
                "KEYBOARD", "Lcom/mojang/blaze3d/platform/InputConstants$Type;"
            ));

            m.instructions.add(lCheckType);
            m.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3,
                new Object[]{"net/minecraft/client/KeyMapping", Opcodes.INTEGER, "com/mojang/blaze3d/platform/InputConstants$Key"},
                2, new Object[]{"com/mojang/blaze3d/platform/InputConstants$Type", "com/mojang/blaze3d/platform/InputConstants$Type"}
            ));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
            // return km.getKeyModifier().isActive(km.getKeyConflictContext());
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                "getKeyModifier", "()Lnet/neoforged/neoforge/client/settings/KeyModifier;", false
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                "getKeyConflictContext", "()Lnet/neoforged/neoforge/client/settings/IKeyConflictContext;", false
            ));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/settings/KeyModifier",
                "isActive", "(Lnet/neoforged/neoforge/client/settings/IKeyConflictContext;)Z", false
            ));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            m.instructions.add(lFalse);
            m.instructions.add(new FrameNode(
                Opcodes.F_FULL, 2, new Object[]{"net/minecraft/client/KeyMapping", Opcodes.INTEGER}, 0, new Object[0]
            ));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // Helper: private static boolean oalgo$matchesRadial(IRadialProvider radial, int code)
        if (!hasMethod(cn, "oalgo$matchesRadial", "(Lcom/hollingsworth/arsnouveau/api/item/IRadialProvider;I)Z")) {
            MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$matchesRadial", "(Lcom/hollingsworth/arsnouveau/api/item/IRadialProvider;I)Z", null, null
            );
            LabelNode lGeneric = new LabelNode();
            LabelNode lFalse = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
            // If code matches OPEN_RADIAL_HUD's raw key value, require full modifier/type match!
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "com/hollingsworth/arsnouveau/api/item/IRadialProvider", "forKey", "()I", true
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings",
                "OPEN_RADIAL_HUD", "Lnet/minecraft/client/KeyMapping;"
            ));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/KeyMapping",
                "getKey", "()Lcom/mojang/blaze3d/platform/InputConstants$Key;", false
            ));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/InputConstants$Key", "getValue", "()I", false
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lGeneric));
            m.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings",
                "OPEN_RADIAL_HUD", "Lnet/minecraft/client/KeyMapping;"
            ));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, SELF, "oalgo$matches", "(Lnet/minecraft/client/KeyMapping;I)Z", false
            ));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            m.instructions.add(lGeneric);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            m.instructions.add(lFalse);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        int matchReplacements = 0;
        int mouseFixes = 0;
        int radialFixes = 0;
        int keyGuardFixes = 0;

        for (MethodNode mn : cn.methods) {
            if ("keyEvent".equals(mn.name)) {
                InsnList reset = new InsnList();
                reset.add(new InsnNode(Opcodes.ICONST_0));
                reset.add(new FieldInsnNode(Opcodes.PUTSTATIC, SELF, "oalgo$isMouseEvent", "Z"));
                mn.instructions.insert(reset);
            } else if ("mouseEvent".equals(mn.name)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "net/minecraft/client/input/MouseButtonInfo".equals(mi.owner)
                            && "<init>".equals(mi.name) && "(II)V".equals(mi.desc)) {
                        AbstractInsnNode mods = mi.getPrevious();
                        AbstractInsnNode btn = mods != null ? mods.getPrevious() : null;
                        if (btn != null && btn.getOpcode() == Opcodes.ICONST_0) {
                            mn.instructions.set(btn, new InsnNode(Opcodes.ICONST_1));
                            mouseFixes++;
                        }
                    } else if (insn instanceof MethodInsnNode mi
                            && "checkKeysPressed".equals(mi.name) && "(I)V".equals(mi.desc)) {
                        InsnList before = new InsnList();
                        before.add(new InsnNode(Opcodes.ICONST_1));
                        before.add(new FieldInsnNode(Opcodes.PUTSTATIC, SELF, "oalgo$isMouseEvent", "Z"));
                        mn.instructions.insertBefore(mi, before);
                        InsnList after = new InsnList();
                        after.add(new InsnNode(Opcodes.ICONST_0));
                        after.add(new FieldInsnNode(Opcodes.PUTSTATIC, SELF, "oalgo$isMouseEvent", "Z"));
                        mn.instructions.insert(mi, after);
                        mouseFixes++;
                    }
                }
            } else if ("checkKeysPressed".equals(mn.name)
                    || "checkCasterKeys".equals(mn.name)
                    || "checkCurioHotkey".equals(mn.name)) {
                // Rewrite:
                //   Pattern 1: iload_0; getstatic KM; invokevirtual getKey; invokevirtual getValue; if_icmpne L
                //   Pattern 2: aload_4; invokevirtual getKey; invokevirtual getValue; iload_0; if_icmpne L
                AbstractInsnNode cur = mn.instructions.getFirst();
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    if ("checkCasterKeys".equals(mn.name)
                            && cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 0
                            && next != null && next.getOpcode() == Opcodes.ICONST_M1
                            && next.getNext() instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                        mn.instructions.remove(next);
                        ji.setOpcode(Opcodes.IFGT);
                        keyGuardFixes++;
                        cur = ji.getNext();
                        continue;
                    }
                    // Pattern 1: iload_0; <getstatic KeyMapping>; getKey(); getValue(); if_icmpne L
                    if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 0
                            && next instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                            && "Lnet/minecraft/client/KeyMapping;".equals(fi.desc)) {
                        AbstractInsnNode m1 = fi.getNext();
                        AbstractInsnNode m2 = m1 != null ? m1.getNext() : null;
                        AbstractInsnNode j = m2 != null ? m2.getNext() : null;
                        if (m1 instanceof MethodInsnNode mi1 && "getKey".equals(mi1.name)
                                && m2 instanceof MethodInsnNode mi2 && "getValue".equals(mi2.name)
                                && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                            // Replace with: getstatic KM; iload_0; invokestatic oalgo$matches; ifeq L
                            mn.instructions.remove(vi);
                            mn.instructions.insert(fi, new VarInsnNode(Opcodes.ILOAD, 0));
                            mn.instructions.set(mi1, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, SELF, "oalgo$matches", "(Lnet/minecraft/client/KeyMapping;I)Z", false
                            ));
                            mn.instructions.remove(mi2);
                            ji.setOpcode(Opcodes.IFEQ);
                            matchReplacements++;
                            cur = ji.getNext();
                            continue;
                        }
                    }
                    // Pattern 2 (checkCurioHotkey): aload 4; getKey(); getValue(); iload_0; if_icmpne L
                    if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4
                            && next instanceof MethodInsnNode mi1 && "getKey".equals(mi1.name)) {
                        AbstractInsnNode m2 = mi1.getNext();
                        AbstractInsnNode l0 = m2 != null ? m2.getNext() : null;
                        AbstractInsnNode j = l0 != null ? l0.getNext() : null;
                        if (m2 instanceof MethodInsnNode mi2 && "getValue".equals(mi2.name)
                                && l0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ILOAD && v0.var == 0
                                && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                            mn.instructions.remove(mi1);
                            mn.instructions.remove(mi2);
                            mn.instructions.insert(v0, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, SELF, "oalgo$matches", "(Lnet/minecraft/client/KeyMapping;I)Z", false
                            ));
                            ji.setOpcode(Opcodes.IFEQ);
                            matchReplacements++;
                            cur = ji.getNext();
                            continue;
                        }
                    }
                    // Pattern 3 (checkCasterKeys radial): invokeinterface IRadialProvider.forKey()I; if_icmpne L
                    if ("checkCasterKeys".equals(mn.name)
                            && cur instanceof MethodInsnNode mi
                            && "com/hollingsworth/arsnouveau/api/item/IRadialProvider".equals(mi.owner)
                            && "forKey".equals(mi.name) && "()I".equals(mi.desc)
                            && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                        // Stack currently has [iload_0 (key), IRadialProvider] before forKey()!
                        // Wait: swap -> [IRadialProvider, key] -> invokestatic oalgo$matchesRadial -> ifeq L!
                        InsnList rep = new InsnList();
                        rep.add(new InsnNode(Opcodes.SWAP));
                        rep.add(new MethodInsnNode(
                            Opcodes.INVOKESTATIC, SELF, "oalgo$matchesRadial",
                            "(Lcom/hollingsworth/arsnouveau/api/item/IRadialProvider;I)Z", false
                        ));
                        mn.instructions.insertBefore(mi, rep);
                        mn.instructions.remove(mi);
                        ji.setOpcode(Opcodes.IFEQ);
                        radialFixes++;
                        cur = ji.getNext();
                        continue;
                    }
                    cur = next;
                }
            }
        }
        if (matchReplacements != 6 || mouseFixes != 2 || radialFixes != 1 || keyGuardFixes != 1) {
            throw new IllegalStateException(
                "KeyHandler mismatch: match=" + matchReplacements + " mouse=" + mouseFixes
                + " radial=" + radialFixes + " guard=" + keyGuardFixes
            );
        }
        addMarker(cn);
        return writeClass(cr, cn);
    }

    private static byte[] patchSpellUtilRayTrace(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasMarker(cn)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if ("rayTrace".equals(mn.name)
                    && "(Lnet/minecraft/world/entity/Entity;DFZ)Lnet/minecraft/world/phys/HitResult;".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;

                LabelNode lHasEntity = new LabelNode();
                LabelNode lRetBlock = new LabelNode();
                LabelNode lRetEntity = new LabelNode();

                // HitResult blockHit = entity.pick(length, lookOffset, isSensitive);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
                mn.instructions.add(new VarInsnNode(Opcodes.FLOAD, 3));
                mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "pick",
                    "(DFZ)Lnet/minecraft/world/phys/HitResult;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

                // EntityHitResult entityHit = MathUtil.getLookedAtEntity(entity, 25);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 25));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "com/hollingsworth/arsnouveau/api/util/MathUtil", "getLookedAtEntity",
                    "(Lnet/minecraft/world/entity/Entity;I)Lnet/minecraft/world/phys/EntityHitResult;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

                // if (entityHit == null) return blockHit;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasEntity));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));

                // if (blockHit == null || blockHit.getType() != BLOCK) return entityHit;
                mn.instructions.add(lHasEntity);
                mn.instructions.add(new FrameNode(
                    Opcodes.F_FULL, 6,
                    new Object[]{
                        "net/minecraft/world/entity/Entity",
                        Opcodes.DOUBLE,
                        Opcodes.FLOAT,
                        Opcodes.INTEGER,
                        "net/minecraft/world/phys/HitResult",
                        "net/minecraft/world/phys/EntityHitResult"
                    },
                    0, new Object[0]
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetEntity));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/HitResult", "getType",
                    "()Lnet/minecraft/world/phys/HitResult$Type;", false
                ));
                mn.instructions.add(new FieldInsnNode(
                    Opcodes.GETSTATIC, "net/minecraft/world/phys/HitResult$Type", "BLOCK",
                    "Lnet/minecraft/world/phys/HitResult$Type;"
                ));
                mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetEntity));

                // Vec3 eye = entity.getEyePosition(lookOffset);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.FLOAD, 3));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getEyePosition",
                    "(F)Lnet/minecraft/world/phys/Vec3;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

                // if (blockHit.getLocation().distanceToSqr(eye) <= entityHit.getLocation().distanceToSqr(eye)) return blockHit;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/HitResult", "getLocation",
                    "()Lnet/minecraft/world/phys/Vec3;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "distanceToSqr",
                    "(Lnet/minecraft/world/phys/Vec3;)D", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/HitResult", "getLocation",
                    "()Lnet/minecraft/world/phys/Vec3;", false
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
                mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "distanceToSqr",
                    "(Lnet/minecraft/world/phys/Vec3;)D", false
                ));
                mn.instructions.add(new InsnNode(Opcodes.DCMPL));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFLE, lRetBlock));

                mn.instructions.add(lRetEntity);
                mn.instructions.add(new FrameNode(
                    Opcodes.F_FULL, 6,
                    new Object[]{
                        "net/minecraft/world/entity/Entity",
                        Opcodes.DOUBLE,
                        Opcodes.FLOAT,
                        Opcodes.INTEGER,
                        "net/minecraft/world/phys/HitResult",
                        "net/minecraft/world/phys/EntityHitResult"
                    },
                    0, new Object[0]
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));

                mn.instructions.add(lRetBlock);
                mn.instructions.add(new FrameNode(
                    Opcodes.F_FULL, 6,
                    new Object[]{
                        "net/minecraft/world/entity/Entity",
                        Opcodes.DOUBLE,
                        Opcodes.FLOAT,
                        Opcodes.INTEGER,
                        "net/minecraft/world/phys/HitResult",
                        "net/minecraft/world/phys/EntityHitResult"
                    },
                    0, new Object[0]
                ));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("SpellUtil.rayTrace expected 1 hit, got " + hits);
        addMarker(cn);
        return writeClass(cr, cn);
    }

    // ---- DISPATCH ----

    private static byte[] patchNuggetsEntry(String entry, byte[] raw) {
        return switch (entry) {
            case "com/hollingsworth/nuggets/client/gui/CopyEditBox.class" -> patchCopyEditBox(raw);
            case "com/hollingsworth/nuggets/client/gui/NoShadowTextField.class" -> patchNoShadowTextField(raw);
            case "com/hollingsworth/nuggets/client/gui/GuiHelpers.class" -> patchGuiHelpers(raw);
            case "com/hollingsworth/nuggets/client/gui/NuggetMultilLineLabel$2.class" -> patchNuggetMultiLineLabel2(raw);
            case "com/hollingsworth/nuggets/client/gui/radial/GuiRadialMenu.class" -> patchRadialMenu(raw, false);
            default -> null;
        };
    }

    private static byte[] patchArsEntry(String entry, byte[] raw) {
        if (VELOCITY_SYNC_CLASSES.contains(entry)) {
            return patchVelocitySync(raw);
        }
        return switch (entry) {
            case "com/hollingsworth/arsnouveau/common/network/PacketCastSpell.class",
                 "com/hollingsworth/arsnouveau/common/network/PacketQuickCast.class" -> patchPacketCastYRot(raw);
            case "com/hollingsworth/arsnouveau/client/gui/SearchBar.class",
                 "com/hollingsworth/arsnouveau/client/gui/book/EnterTextField.class",
                 "com/hollingsworth/arsnouveau/client/gui/book/GlyphUnlockMenu.class" -> patchParchmentTextColor(raw);
            case "com/hollingsworth/arsnouveau/client/gui/book/GuiSpellBook.class" -> patchGuiSpellBook(raw);
            case "com/hollingsworth/arsnouveau/client/gui/documentation/BaseDocScreen.class" -> patchBaseDocScreen(raw);
            case "com/hollingsworth/arsnouveau/client/gui/utils/RenderUtils.class" -> patchRenderUtils(raw);
            case "com/hollingsworth/arsnouveau/client/registry/ModKeyBindings.class" -> patchModKeyBindings(raw);
            case "com/hollingsworth/arsnouveau/client/keybindings/KeyHandler.class" -> patchKeyHandler(raw);
            case "com/hollingsworth/arsnouveau/client/gui/radial_menu/GuiRadialMenu.class" -> patchRadialMenu(raw, true);
            case "com/hollingsworth/arsnouveau/api/util/SpellUtil.class" -> patchSpellUtilRayTrace(raw);
            default -> null;
        };
    }

    private static boolean isEntryMarked(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String jarPath = args[1];
        String nuggetsEntry = "META-INF/jarjar/nuggets-neoforge-26.4-1.1.1.jar";

        try (ZipFile zf = new ZipFile(jarPath)) {
            ZipEntry nugZe = zf.getEntry(nuggetsEntry);
            if (nugZe == null) {
                System.err.println("ASM_ERROR: missing nested JiJ " + nuggetsEntry);
                System.exit(2);
            }
            List<String> allArs = new ArrayList<>(VELOCITY_SYNC_CLASSES);
            allArs.addAll(Arrays.asList(ARS_EXTRA_TARGETS));
            Collections.sort(allArs);

            for (String e : allArs) {
                if (zf.getEntry(e) == null) {
                    System.err.println("ASM_ERROR: missing outer class " + e);
                    System.exit(2);
                }
            }

            byte[] nugJarBytes = zf.getInputStream(nugZe).readAllBytes();
            Path tmpNug = Files.createTempFile("oalgo_nug_", ".jar");
            try {
                Files.write(tmpNug, nugJarBytes);
                if ("check".equals(mode)) {
                    int unpatched = 0;
                    for (String e : allArs) {
                        byte[] raw = zf.getInputStream(zf.getEntry(e)).readAllBytes();
                        if (!isEntryMarked(raw)) unpatched++;
                    }
                    try (ZipFile nzf = new ZipFile(tmpNug.toFile())) {
                        for (String e : NUGGETS_TARGETS) {
                            ZipEntry ze = nzf.getEntry(e);
                            if (ze == null) {
                                System.err.println("ASM_ERROR: missing nuggets class " + e);
                                System.exit(2);
                            }
                            if (!isEntryMarked(nzf.getInputStream(ze).readAllBytes())) unpatched++;
                        }
                    }
                    if (unpatched == 0) {
                        System.out.println("ASM_PATCHED: all " + (allArs.size() + NUGGETS_TARGETS.length) + " classes marked");
                        System.exit(0);
                    } else {
                        System.out.println("ASM_UNPATCHED: pending=" + unpatched);
                        System.exit(1);
                    }
                } else if ("emit".equals(mode)) {
                    Path outDir = Path.of(args[2]);
                    int patchedOuter = 0;
                    for (String e : allArs) {
                        byte[] raw = zf.getInputStream(zf.getEntry(e)).readAllBytes();
                        byte[] out = patchArsEntry(e, raw);
                        if (out != null) {
                            Path dst = outDir.resolve("outer").resolve(e);
                            Files.createDirectories(dst.getParent());
                            Files.write(dst, out);
                            patchedOuter++;
                        }
                    }
                    int patchedNug = 0;
                    try (ZipFile nzf = new ZipFile(tmpNug.toFile())) {
                        for (String e : NUGGETS_TARGETS) {
                            ZipEntry ze = nzf.getEntry(e);
                            if (ze == null) {
                                System.err.println("ASM_ERROR: missing nuggets class " + e);
                                System.exit(2);
                            }
                            byte[] raw = nzf.getInputStream(ze).readAllBytes();
                            byte[] out = patchNuggetsEntry(e, raw);
                            if (out != null) {
                                Path dst = outDir.resolve("nuggets").resolve(e);
                                Files.createDirectories(dst.getParent());
                                Files.write(dst, out);
                                patchedNug++;
                            }
                        }
                    }
                    System.out.println("ASM_EMITTED: outer=" + patchedOuter + " nuggets=" + patchedNug);
                    System.exit(0);
                } else {
                    System.exit(2);
                }
            } finally {
                Files.deleteIfExists(tmpNug);
            }
        }
    }
}
"""


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def is_sig_file(name: str) -> bool:
    low = name.lower()
    return low.startswith("meta-inf/") and low.endswith(SIG_SUFFIXES)


def run_asm_tool(mode: str, jar_path: str, out_dir: str | None = None) -> subprocess.CompletedProcess[str]:
    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_cp = find_asm_classpath()

    tool_dir = os.path.join(tempfile.gettempdir(), "oalgo_ars_spellbook_full_v1")
    os.makedirs(tool_dir, exist_ok=True)
    src_file = os.path.join(tool_dir, "ArsSpellbookFullPatch.java")
    cls_file = os.path.join(tool_dir, "ArsSpellbookFullPatch.class")

    need_compile = not os.path.isfile(cls_file)
    if not need_compile and os.path.isfile(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            if f.read() != JAVA_ASM_TOOL:
                need_compile = True
    if need_compile:
        with open(src_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(JAVA_ASM_TOOL)
        res = subprocess.run([javac, "-cp", asm_cp, src_file], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")

    cp = f"{tool_dir}{os.pathsep}{asm_cp}"
    cmd = [java, "-cp", cp, "ArsSpellbookFullPatch", mode, jar_path]
    if out_dir is not None:
        cmd.append(out_dir)
    return subprocess.run(cmd, capture_output=True, text=True)


def check_jar(jar_path: str) -> tuple[bool, str, int]:
    asm_res = run_asm_tool("check", jar_path)
    if asm_res.returncode == 2:
        return False, asm_res.stderr.strip() or asm_res.stdout.strip(), 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        jij_bad = [
            i.filename
            for i in zf.infolist()
            if is_jij_jar(i.filename) and i.compress_type != zipfile.ZIP_STORED
        ]
    if asm_res.returncode == 0 and not jij_bad:
        return True, f"{asm_res.stdout.strip()} (JIJ STORED)", 0
    return False, f"{asm_res.stdout.strip()} jij_bad={len(jij_bad)}", 1


def rebuild_nested_jar(orig_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    if not replacements:
        return orig_bytes
    with tempfile.TemporaryDirectory(prefix="ars_nug_rebuild_") as td:
        in_p = os.path.join(td, "in.jar")
        out_p = os.path.join(td, "out.jar")
        with open(in_p, "wb") as f:
            f.write(orig_bytes)
        with zipfile.ZipFile(in_p, "r") as zin, zipfile.ZipFile(out_p, "w") as zout:
            for info in zin.infolist():
                if is_sig_file(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                ni = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                ni.external_attr = info.external_attr
                ni.compress_type = zipfile.ZIP_STORED if info.filename.endswith("/") else info.compress_type
                zout.writestr(ni, data)
        with zipfile.ZipFile(out_p, "r") as vz:
            bad = vz.testzip()
            if bad is not None:
                raise RuntimeError(f"nested nuggets testzip failed on {bad}")
        with open(out_p, "rb") as f:
            return f.read()


def collect_emitted(root: str) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    if not os.path.isdir(root):
        return out
    for dirpath, _, filenames in os.walk(root):
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace("\\", "/")
            with open(full, "rb") as f:
                out[rel] = f.read()
    return out


def apply_jar(jar_path: str) -> int:
    ok, detail, rc = check_jar(jar_path)
    if rc == 2:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 2
    if ok:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with tempfile.TemporaryDirectory(prefix="ars_sb_emit_") as emit_dir:
        emit_res = run_asm_tool("emit", jar_path, emit_dir)
        if emit_res.returncode != 0:
            print(f"ERROR: ASM emit failed: {emit_res.stdout} {emit_res.stderr}", file=sys.stderr)
            return emit_res.returncode

        outer_repl = collect_emitted(os.path.join(emit_dir, "outer"))
        nug_repl = collect_emitted(os.path.join(emit_dir, "nuggets"))

        with zipfile.ZipFile(jar_path, "r") as zf:
            tmp_fd, tmp_path = tempfile.mkstemp(
                prefix=".ars_sb_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
            )
            os.close(tmp_fd)
            try:
                with zipfile.ZipFile(tmp_path, "w") as out_zf:
                    for info in zf.infolist():
                        if is_sig_file(info.filename):
                            continue
                        if info.filename == JIJ_NUGGETS:
                            data = rebuild_nested_jar(zf.read(info.filename), nug_repl)
                        elif info.filename in outer_repl:
                            data = outer_repl[info.filename]
                        else:
                            data = zf.read(info.filename)
                        ni = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                        ni.external_attr = info.external_attr
                        if is_jij_jar(info.filename) or info.filename.endswith("/"):
                            ni.compress_type = zipfile.ZIP_STORED
                        else:
                            ni.compress_type = info.compress_type
                        out_zf.writestr(ni, data)
                with zipfile.ZipFile(tmp_path, "r") as verify_zf:
                    bad = verify_zf.testzip()
                    if bad is not None:
                        raise RuntimeError(f"testzip failed on {bad}")
            except Exception:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                raise

    try:
        os.replace(tmp_path, jar_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    ok_after, detail_after, _ = check_jar(jar_path)
    if not ok_after:
        print(f"ERROR: post-apply check failed: {detail_after}", file=sys.stderr)
        return 1
    print(f"APPLIED: {jar_path} ({emit_res.stdout.strip()}; {detail_after})")
    return 0


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="ars_sb_selftest_") as td:
        w1 = os.path.join(td, "j1.jar")
        w2 = os.path.join(td, "j2.jar")
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)

        _, _, rc_before = check_jar(w1)
        rc_a1 = apply_jar(w1)
        ok_after, _, rc_after = check_jar(w1)
        h1 = sha256_file(w1)

        rc_a2 = apply_jar(w1)
        h1_idem = sha256_file(w1)

        rc_b1 = apply_jar(w2)
        h2 = sha256_file(w2)

        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()

        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and rc_after == 0 and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST ({os.path.basename(jar_path)}): BEFORE={rc_before} APPLY1={rc_a1} "
            f"AFTER={rc_after} APPLY2={rc_a2} IDEM={idem} DET={det} NEG=rc{rc_neg} "
            f"TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fix Ars Nouveau Spell Book UI, SDL3 text input, keybinds, radial menu, aim, and velocity sync."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", help="Path to ArsNouveau-Suite-26.4.jar")
    args = parser.parse_args()

    if args.check:
        ok, detail, rc = check_jar(args.jar)
        print(f"{'PATCHED' if ok else 'UNPATCHED'}: {args.jar} ({detail})")
        return rc
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
