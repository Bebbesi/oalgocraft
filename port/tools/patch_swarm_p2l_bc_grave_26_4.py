#!/usr/bin/env python3
"""Swarm Wave 3B (#436 / #434) Better Combat + GraveStone ASM patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames), verified with
CheckClassAdapter(..., true), ZIP_DEFLATED level 6 preserving existing
ZIP_STORED entries (exact file_size, CRC32, compress_type), full testzip()
plus nested-jar testzip(), entry metadata checks, and 8x retry atomic replace.

Fixes applied (2 jars, 2 classes, 4 sites):
  1. bettercombat-neoforge-3.2.2+26.4.jar (1 class, 3 sites):
     - net/bettercombat/neoforge/attachment/NeoForgePlayerAttachments:
       PlayerEntityMixin.post_Tick unconditionally writes both synced idle
       animation attachments every server tick. Because NeoForge
       AttachmentHolder.setData always calls syncData even on identical values
       (and AttachmentHolder.getData lazily inserts the default and also calls
       syncData when absent), this spams 40 redundant SyncAttachmentsPayload
       packets/sec per player to self + watchers while alive and 10,366+
       "Received synced attachments from unknown entity" WARNs while dead on
       DeathScreen (once deathTime >= 20 removes the player client-side).
       * setMainHandIdleAnimation(Player, String)V: skip setData when
         (hasData ? Objects.equals(getMainHandIdleAnimation(player), value)
                  : "".equals(value)).
       * setOffHandIdleAnimation(Player, String)V: same using
         OFF_HAND_IDLE_ANIMATION_TYPE / getOffHandIdleAnimation.
       * setCombatFlags(Player, byte)V: skip setData when
         (hasData ? getCombatFlags(player) == flags : flags == 0).

  2. gravestone-neoforge-1.0.42+26.4.jar (1 class, 1 site):
     - de/maxhenkel/gravestone/tileentity/render/GravestoneRenderer:
       renderSkull executed new SkullModel(this.renderer.bakeLayer(
       ModelLayers.PLAYER_HEAD)) on every rendered frame, baking a fresh model
       each frame and tripping EMF's 100-creation limit near graves.
       * Add private synthetic SkullModel oalgo$skullModel field and private
         synthetic SkullModel oalgo$getOrCreateSkullModel() lazy initializer
         (BlockEntityRenderers are recreated on resource reload).
       * Replace the 7-instruction new SkullModel(this.renderer.bakeLayer(
         ModelLayers.PLAYER_HEAD)) sequence in renderSkull with a call to
         this.oalgo$getOrCreateSkullModel() (leaves renderSkull control flow,
         StackMapTable, and LocalVariableTable intact).

Usage:
  python -B port/tools/patch_swarm_p2l_bc_grave_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p2l_bc_grave_26_4.py --apply [mods_dir] [--asm-dir <dir>]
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

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

BC_JAR = "bettercombat-neoforge-3.2.2+26.4.jar"
GS_JAR = "gravestone-neoforge-1.0.42+26.4.jar"

TARGETS: tuple[tuple[str, str, str], ...] = (
    ("bc_attach", BC_JAR, "net/bettercombat/neoforge/attachment/NeoForgePlayerAttachments.class"),
    ("gs_render", GS_JAR, "de/maxhenkel/gravestone/tileentity/render/GravestoneRenderer.class"),
)
OWNED_JARS = frozenset({BC_JAR, GS_JAR})
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP2lBcGraveAsmPatcher {
    private static final String OBJECT = "java/lang/Object";
    private static final String OBJECTS = "java/util/Objects";
    private static final String STRING = "java/lang/String";
    private static final String BYTE = "java/lang/Byte";

    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String PLAYER_DESC = "L" + PLAYER + ";";
    private static final String ATT_TYPE = "net/neoforged/neoforge/attachment/AttachmentType";
    private static final String ATT_TYPE_DESC = "L" + ATT_TYPE + ";";

    private static final String NPA = "net/bettercombat/neoforge/attachment/NeoForgePlayerAttachments";
    private static final String SET_STR_DESC = "(" + PLAYER_DESC + "L" + STRING + ";)V";
    private static final String GET_STR_DESC = "(" + PLAYER_DESC + ")L" + STRING + ";";
    private static final String SET_BYTE_DESC = "(" + PLAYER_DESC + "B)V";
    private static final String GET_BYTE_DESC = "(" + PLAYER_DESC + ")B";

    private static final String GR = "de/maxhenkel/gravestone/tileentity/render/GravestoneRenderer";
    private static final String BER_CTX = "net/minecraft/client/renderer/blockentity/BlockEntityRendererProvider$Context";
    private static final String BER_CTX_DESC = "L" + BER_CTX + ";";
    private static final String MODEL_LAYERS = "net/minecraft/client/model/geom/ModelLayers";
    private static final String MODEL_LAYER_LOC_DESC = "Lnet/minecraft/client/model/geom/ModelLayerLocation;";
    private static final String MODEL_PART_DESC = "Lnet/minecraft/client/model/geom/ModelPart;";
    private static final String SKULL_MODEL = "net/minecraft/client/model/object/skull/SkullModel";
    private static final String SKULL_MODEL_DESC = "L" + SKULL_MODEL + ";";
    private static final String RENDER_SKULL_DESC =
        "(Lnet/minecraft/client/renderer/SubmitNodeCollector;"
        + "Lde/maxhenkel/gravestone/tileentity/render/GravestoneRenderState;"
        + "Lcom/mojang/blaze3d/vertex/PoseStack;)V";
    private static final String CACHE_FIELD = "oalgo$skullModel";
    private static final String CACHE_HELPER = "oalgo$getOrCreateSkullModel";
    private static final String CACHE_HELPER_DESC = "()" + SKULL_MODEL_DESC;

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2lBcGraveAsmPatcher (--check|--apply) (<key> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        for (int i = 1; i < args.length; i += 2) {
            String key = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] raw = Files.readAllBytes(clsPath);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            int pending;
            if ("bc_attach".equals(key)) {
                pending = patchBetterCombatAttachments(cn, apply);
            } else if ("gs_render".equals(key)) {
                pending = patchGravestoneRenderer(cn, apply);
            } else {
                throw new IllegalArgumentException("Unknown patch key: " + key);
            }

            if (pending == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + pending);
            } else {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(clsPath, cw.toByteArray());
                System.out.println("PATCHED|" + key + "|" + pending);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return fn;
            }
        }
        return null;
    }

    private static int patchStringSetter(
            ClassNode cn, String setter, String getter, String typeField, boolean apply) {
        MethodNode mn = findMethod(cn, setter, SET_STR_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing " + NPA + "." + setter + SET_STR_DESC);
        }
        if (findMethod(cn, getter, GET_STR_DESC) == null) {
            throw new IllegalStateException("Missing " + NPA + "." + getter + GET_STR_DESC);
        }
        if (findField(cn, typeField, ATT_TYPE_DESC) == null) {
            throw new IllegalStateException("Missing " + NPA + "." + typeField);
        }
        boolean hasSetData = false;
        boolean hasHasData = false;
        boolean hasObjEquals = false;
        boolean hasGetter = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.getOpcode() == Opcodes.INVOKEVIRTUAL && PLAYER.equals(min.owner)
                        && "setData".equals(min.name)
                        && ("(" + ATT_TYPE_DESC + "L" + OBJECT + ";)L" + OBJECT + ";").equals(min.desc)) {
                    hasSetData = true;
                } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL && PLAYER.equals(min.owner)
                        && "hasData".equals(min.name)
                        && ("(" + ATT_TYPE_DESC + ")Z").equals(min.desc)) {
                    hasHasData = true;
                } else if (min.getOpcode() == Opcodes.INVOKESTATIC && OBJECTS.equals(min.owner)
                        && "equals".equals(min.name)
                        && ("(L" + OBJECT + ";L" + OBJECT + ";)Z").equals(min.desc)) {
                    hasObjEquals = true;
                } else if (min.getOpcode() == Opcodes.INVOKESTATIC && NPA.equals(min.owner)
                        && getter.equals(min.name) && GET_STR_DESC.equals(min.desc)) {
                    hasGetter = true;
                }
            }
        }
        if (!hasSetData) {
            throw new IllegalStateException("Unexpected body in " + setter + " (missing setData)");
        }
        if (hasHasData && hasObjEquals && hasGetter) {
            return 0;
        }
        if (!apply) {
            return 1;
        }

        InsnList code = new InsnList();
        LabelNode lNoData = new LabelNode();
        LabelNode lSet = new LabelNode();
        // if (!player.hasData(TYPE)) goto lNoData;
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new FieldInsnNode(Opcodes.GETSTATIC, NPA, typeField, ATT_TYPE_DESC));
        code.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "hasData", "(" + ATT_TYPE_DESC + ")Z", false));
        code.add(new JumpInsnNode(Opcodes.IFEQ, lNoData));
        // if (Objects.equals(getter(player), value)) return;
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPA, getter, GET_STR_DESC, false));
        code.add(new VarInsnNode(Opcodes.ALOAD, 1));
        code.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OBJECTS, "equals",
            "(L" + OBJECT + ";L" + OBJECT + ";)Z", false));
        code.add(new JumpInsnNode(Opcodes.IFEQ, lSet));
        code.add(new InsnNode(Opcodes.RETURN));
        // lNoData: if ("".equals(value)) return;
        code.add(lNoData);
        code.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {PLAYER, STRING}, 0, new Object[0]));
        code.add(new LdcInsnNode(""));
        code.add(new VarInsnNode(Opcodes.ALOAD, 1));
        code.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STRING, "equals", "(L" + OBJECT + ";)Z", false));
        code.add(new JumpInsnNode(Opcodes.IFEQ, lSet));
        code.add(new InsnNode(Opcodes.RETURN));
        // lSet: player.setData(TYPE, value);
        code.add(lSet);
        code.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {PLAYER, STRING}, 0, new Object[0]));
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new FieldInsnNode(Opcodes.GETSTATIC, NPA, typeField, ATT_TYPE_DESC));
        code.add(new VarInsnNode(Opcodes.ALOAD, 1));
        code.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "setData",
            "(" + ATT_TYPE_DESC + "L" + OBJECT + ";)L" + OBJECT + ";", false));
        code.add(new InsnNode(Opcodes.POP));
        code.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = code;
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        mn.localVariables = null;
        return 1;
    }

    private static int patchByteSetter(
            ClassNode cn, String setter, String getter, String typeField, boolean apply) {
        MethodNode mn = findMethod(cn, setter, SET_BYTE_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing " + NPA + "." + setter + SET_BYTE_DESC);
        }
        if (findMethod(cn, getter, GET_BYTE_DESC) == null) {
            throw new IllegalStateException("Missing " + NPA + "." + getter + GET_BYTE_DESC);
        }
        if (findField(cn, typeField, ATT_TYPE_DESC) == null) {
            throw new IllegalStateException("Missing " + NPA + "." + typeField);
        }
        boolean hasSetData = false;
        boolean hasHasData = false;
        boolean hasGetter = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.getOpcode() == Opcodes.INVOKEVIRTUAL && PLAYER.equals(min.owner)
                        && "setData".equals(min.name)
                        && ("(" + ATT_TYPE_DESC + "L" + OBJECT + ";)L" + OBJECT + ";").equals(min.desc)) {
                    hasSetData = true;
                } else if (min.getOpcode() == Opcodes.INVOKEVIRTUAL && PLAYER.equals(min.owner)
                        && "hasData".equals(min.name)
                        && ("(" + ATT_TYPE_DESC + ")Z").equals(min.desc)) {
                    hasHasData = true;
                } else if (min.getOpcode() == Opcodes.INVOKESTATIC && NPA.equals(min.owner)
                        && getter.equals(min.name) && GET_BYTE_DESC.equals(min.desc)) {
                    hasGetter = true;
                }
            }
        }
        if (!hasSetData) {
            throw new IllegalStateException("Unexpected body in " + setter + " (missing setData)");
        }
        if (hasHasData && hasGetter) {
            return 0;
        }
        if (!apply) {
            return 1;
        }

        InsnList code = new InsnList();
        LabelNode lNoData = new LabelNode();
        LabelNode lSet = new LabelNode();
        // if (!player.hasData(TYPE)) goto lNoData;
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new FieldInsnNode(Opcodes.GETSTATIC, NPA, typeField, ATT_TYPE_DESC));
        code.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "hasData", "(" + ATT_TYPE_DESC + ")Z", false));
        code.add(new JumpInsnNode(Opcodes.IFEQ, lNoData));
        // if (getter(player) == flags) return;
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NPA, getter, GET_BYTE_DESC, false));
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lSet));
        code.add(new InsnNode(Opcodes.RETURN));
        // lNoData: if (flags == 0) return;
        code.add(lNoData);
        code.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {PLAYER, Opcodes.INTEGER}, 0, new Object[0]));
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new JumpInsnNode(Opcodes.IFNE, lSet));
        code.add(new InsnNode(Opcodes.RETURN));
        // lSet: player.setData(TYPE, Byte.valueOf(flags));
        code.add(lSet);
        code.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {PLAYER, Opcodes.INTEGER}, 0, new Object[0]));
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new FieldInsnNode(Opcodes.GETSTATIC, NPA, typeField, ATT_TYPE_DESC));
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BYTE, "valueOf", "(B)L" + BYTE + ";", false));
        code.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "setData",
            "(" + ATT_TYPE_DESC + "L" + OBJECT + ";)L" + OBJECT + ";", false));
        code.add(new InsnNode(Opcodes.POP));
        code.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = code;
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        mn.localVariables = null;
        return 1;
    }

    private static int patchBetterCombatAttachments(ClassNode cn, boolean apply) {
        if (!NPA.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        int total = 0;
        total += patchStringSetter(cn, "setMainHandIdleAnimation", "getMainHandIdleAnimation",
            "MAIN_HAND_IDLE_ANIMATION_TYPE", apply);
        total += patchStringSetter(cn, "setOffHandIdleAnimation", "getOffHandIdleAnimation",
            "OFF_HAND_IDLE_ANIMATION_TYPE", apply);
        total += patchByteSetter(cn, "setCombatFlags", "getCombatFlags",
            "COMBAT_FLAGS_TYPE", apply);
        return total;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn;
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static int patchGravestoneRenderer(ClassNode cn, boolean apply) {
        if (!GR.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        if (findField(cn, "renderer", BER_CTX_DESC) == null) {
            throw new IllegalStateException("Missing GravestoneRenderer.renderer field");
        }
        MethodNode mn = findMethod(cn, "renderSkull", RENDER_SKULL_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing GravestoneRenderer.renderSkull");
        }

        boolean hasField = findField(cn, CACHE_FIELD, SKULL_MODEL_DESC) != null;
        boolean hasHelper = findMethod(cn, CACHE_HELPER, CACHE_HELPER_DESC) != null;
        boolean callsHelper = false;
        List<AbstractInsnNode[]> matches = new ArrayList<>();

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && GR.equals(min.owner)
                    && CACHE_HELPER.equals(min.name)
                    && CACHE_HELPER_DESC.equals(min.desc)) {
                callsHelper = true;
            }
            if (!(insn instanceof TypeInsnNode t0) || t0.getOpcode() != Opcodes.NEW || !SKULL_MODEL.equals(t0.desc)) {
                continue;
            }
            AbstractInsnNode i1 = nextReal(t0.getNext());
            AbstractInsnNode i2 = i1 == null ? null : nextReal(i1.getNext());
            AbstractInsnNode i3 = i2 == null ? null : nextReal(i2.getNext());
            AbstractInsnNode i4 = i3 == null ? null : nextReal(i3.getNext());
            AbstractInsnNode i5 = i4 == null ? null : nextReal(i4.getNext());
            AbstractInsnNode i6 = i5 == null ? null : nextReal(i5.getNext());
            if (i6 != null
                    && i1.getOpcode() == Opcodes.DUP
                    && i2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0
                    && i3 instanceof FieldInsnNode f3 && f3.getOpcode() == Opcodes.GETFIELD
                        && GR.equals(f3.owner) && "renderer".equals(f3.name) && BER_CTX_DESC.equals(f3.desc)
                    && i4 instanceof FieldInsnNode f4 && f4.getOpcode() == Opcodes.GETSTATIC
                        && MODEL_LAYERS.equals(f4.owner) && "PLAYER_HEAD".equals(f4.name)
                        && MODEL_LAYER_LOC_DESC.equals(f4.desc)
                    && i5 instanceof MethodInsnNode m5 && m5.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && BER_CTX.equals(m5.owner) && "bakeLayer".equals(m5.name)
                        && ("(" + MODEL_LAYER_LOC_DESC + ")" + MODEL_PART_DESC).equals(m5.desc)
                    && i6 instanceof MethodInsnNode m6 && m6.getOpcode() == Opcodes.INVOKESPECIAL
                        && SKULL_MODEL.equals(m6.owner) && "<init>".equals(m6.name)
                        && ("(" + MODEL_PART_DESC + ")V").equals(m6.desc)) {
                matches.add(new AbstractInsnNode[] {t0, i1, i2, i3, i4, i5, i6});
            }
        }

        if (hasField && hasHelper && callsHelper && matches.isEmpty()) {
            return 0;
        }
        if (matches.isEmpty() && !callsHelper) {
            throw new IllegalStateException("Missing new SkullModel(renderer.bakeLayer(PLAYER_HEAD)) in renderSkull");
        }
        if (matches.size() > 1) {
            throw new IllegalStateException("Multiple SkullModel allocations in renderSkull: " + matches.size());
        }
        if (!apply) {
            return 1;
        }

        if (!hasField) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                CACHE_FIELD,
                SKULL_MODEL_DESC,
                null,
                null
            ));
        }
        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                CACHE_HELPER,
                CACHE_HELPER_DESC,
                null,
                null
            );
            LabelNode lRet = new LabelNode();
            // SkullModel m = this.oalgo$skullModel;
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, GR, CACHE_FIELD, SKULL_MODEL_DESC));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // if (m != null) return m;
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            // m = new SkullModel(this.renderer.bakeLayer(ModelLayers.PLAYER_HEAD));
            helper.instructions.add(new TypeInsnNode(Opcodes.NEW, SKULL_MODEL));
            helper.instructions.add(new InsnNode(Opcodes.DUP));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, GR, "renderer", BER_CTX_DESC));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, MODEL_LAYERS, "PLAYER_HEAD",
                MODEL_LAYER_LOC_DESC));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BER_CTX, "bakeLayer",
                "(" + MODEL_LAYER_LOC_DESC + ")" + MODEL_PART_DESC, false));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SKULL_MODEL, "<init>",
                "(" + MODEL_PART_DESC + ")V", false));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // this.oalgo$skullModel = m;
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, GR, CACHE_FIELD, SKULL_MODEL_DESC));
            // lRet: return m;
            helper.instructions.add(lRet);
            helper.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                2, new Object[] {GR, SKULL_MODEL},
                0, new Object[0]
            ));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);
        }
        if (matches.size() == 1) {
            AbstractInsnNode[] seq = matches.get(0);
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GR, CACHE_HELPER, CACHE_HELPER_DESC, false));
            mn.instructions.insertBefore(seq[0], repl);
            for (AbstractInsnNode node : seq) {
                mn.instructions.remove(node);
            }
        }
        return 1;
    }
}
"""


def _default_java() -> Path:
    env = os.environ.get("OALGO_JAVA_EXE")
    if env:
        return Path(env)
    exe = "java.exe" if os.name == "nt" else "java"
    bundled = CLIENT_DIR / "runtime" / "java-25" / "bin" / exe
    if bundled.is_file():
        return bundled
    found = shutil.which("java")
    return Path(found) if found else bundled


def _default_javac() -> Path:
    env = os.environ.get("OALGO_JAVAC_EXE")
    if env:
        return Path(env)
    exe = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2*"), reverse=True))
    for home in homes:
        cand = home / "bin" / exe
        if cand.is_file():
            return cand
    found = shutil.which("javac")
    return Path(found) if found else Path(exe)


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2lBcGraveAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, payload: bytes, modified: bool) -> None:
    zinfo = zipfile.ZipInfo(
        filename=zi.filename,
        date_time=FIXED_ZIP_TIME if modified else zi.date_time,
    )
    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
    zinfo.compress_type = ctype
    zinfo.external_attr = zi.external_attr
    if not modified:
        zinfo.comment = zi.comment
        zinfo.extra = zi.extra
    if ctype == zipfile.ZIP_STORED:
        zinfo.file_size = len(payload)
        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
        zout.writestr(zinfo, payload)
    else:
        zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)


def rewrite_outer_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen_upd: set[str] = set()
        expected_meta: dict[str, tuple[int, int, int]] = {}
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    seen_upd.add(name)
                    payload = updates[name]
                    modified = True
                else:
                    payload = zin.read(name)
                    modified = False
                ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                expected_meta[name] = (len(payload), zlib.crc32(payload) & 0xFFFFFFFF, ctype)
                _write_entry(zout, zi, payload, modified=modified)
        missing = set(updates) - seen_upd
        if missing:
            raise RuntimeError(f"{jar_path.name}: missing updated entries {sorted(missing)}")
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"{jar_path.name}: corrupt entry after rewrite: {bad}")
            infos = zchk.infolist()
            if len(infos) != len({i.filename for i in infos}):
                raise RuntimeError(f"{jar_path.name}: duplicate entries after rewrite")
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise RuntimeError(f"{jar_path.name}: metadata mismatch for {info.filename}")
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    with zipfile.ZipFile(io.BytesIO(zchk.read(info.filename)), "r") as nz:
                        nbad = nz.testzip()
                        if nbad is not None:
                            raise RuntimeError(f"{jar_path.name}!{info.filename}: corrupt nested entry {nbad}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    unique_jars = sorted(OWNED_JARS)
    missing_jars = [j for j in unique_jars if not (mods_dir / j).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="swarm_p2l_bc_grave_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_meta: dict[str, tuple[str, str]] = {}

        by_jar: dict[str, list[tuple[str, str]]] = {}
        for k, j, e in TARGETS:
            by_jar.setdefault(j, []).append((k, e))

        for jar_name, items in by_jar.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for k, cls_entry in items:
                    if cls_entry not in names:
                        raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                    tmp_cls = work_dir / f"{k}.class"
                    tmp_cls.write_bytes(zf.read(cls_entry))
                    key_to_file[k] = tmp_cls
                    key_to_meta[k] = (jar_name, cls_entry)
                    cli_args.extend([k, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2lBcGraveAsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        upd_by_jar: dict[str, dict[str, bytes]] = {}
        problems = 0
        patched_sites = 0

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            jar_name, cls_entry = key_to_meta[key]
            loc = f"{jar_name} :: {cls_entry}"
            if status == "OK":
                print(f"[{'SKIP' if apply else 'OK':5s}] {loc}")
            elif status == "PENDING":
                cnt = int(parts[2])
                print(f"[FAIL ] {loc} ({cnt} site(s) pending)")
                problems += cnt
            elif status == "PATCHED":
                cnt = int(parts[2])
                patched_sites += cnt
                upd_by_jar.setdefault(jar_name, {})[cls_entry] = key_to_file[key].read_bytes()
                print(f"[PATCH] {loc} ({cnt} site(s))")
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

        if apply:
            jars_to_write = sorted(upd_by_jar)
            for jar_name in jars_to_write:
                rewrite_outer_jar(mods_dir / jar_name, upd_by_jar[jar_name])
            print(
                f"SUMMARY: applied {patched_sites} site(s) across "
                f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
            )
            return 0

        print(f"Checked {len(unique_jars)} jar(s) ({len(TARGETS)} class(es)): {problems} problem(s).")
        return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Wave 3B (#436) Better Combat + GraveStone ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(_default_java()), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(_default_javac()), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 2
    try:
        return run_patcher(
            mods_dir=mods_dir,
            apply=args.apply,
            asm_dir=Path(args.asm_dir),
            java_exe=Path(args.java),
            javac_exe=Path(args.javac),
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
