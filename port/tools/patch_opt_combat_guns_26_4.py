#!/usr/bin/env python3
"""MC 26.4 Combat & Gun Suites optimization + safety patcher (Slice 9, Phase B).

Targets (in --mods directory):
  1. pointblank-neoforge-26.4-2.2.0.jar
     - Assets (Pillow LANCZOS, RGBA preserved, aspect preserved):
       * 6x 2900x2900 scope overlays -> 1024x1024 (-168.5 MB RGBA VRAM)
       * glow_outline.png 2048x2048 -> 512x512 (-15.0 MB RGBA VRAM)
       * pointblank.png 1080x1080 -> 256x256 (-4.2 MB RGBA VRAM)
       * blueprint-background-2.png 896x512 -> 512x292
       * 3x 1024x1024 FX sheets (launcher_muzzle, explosion_new, laser_muzzle) -> 512x512 (-9.0 MB VRAM)
     - ASM (ClassWriter.COMPUTE_MAXS only, CheckClassAdapter + BasicVerifier):
       * PlayerModelPlayerAnimatorMixin: upgrade cached Method.invoke + Object[2] alloc
         to cached MethodHandle.invokeExact (zero per-call array allocation).
       * 6 C2S packets (HitScanFire, ProjectileFire, FireMode, Reload, StopFire, ThrowProjectile):
         safe inventory slotIndex bounds check via oalgo$safeGetItem (prevents server AIOOBE)
         and remove System.err.println hotbar-race spam.
       * CommonEventHandler.sendRecipeSyncPacket & PrinterBlockEntity.createCraftingItem:
         remove System.err.println spam.
       * ShellCasingEntity: clientTrackingRange 64->4 chunks, updateInterval 1->3 ticks.
       * GenericThrowableProjectile$Builder: clientTrackingRange 1024->12 chunks (keep interval 1).
  2. TaCZ-Suite-26.4.jar
     - Lossless audio deduplication (ZERO lossy re-encoding / ZERO ffmpeg):
       * Deduplicate identical MD5 .ogg files inside tacz_default_gun/tacz_sounds/ and
         tacz_tactical_breaching/sounds/grenade/frag_explosion_{far,indoor}.ogg, remapping
         all exact JSON string references before dropping redundant files.
         Preserves lrtactical sounds/ vs tacz_sounds/ (separate resource loaders).
     - ASM (ClassWriter.COMPUTE_MAXS only):
       * 5 lrtactical grenade entities: clientTrackingRange 64->8 (keep updateInterval=1).
       * taczballisticbreaching.ModEntities: cap clientTrackingRange 96->8, 48->8, 32->6.
       * me.xjqsh.lrtactical.client.audio.SoundHandler: Field.get -> VarHandle.
       * com.victoriomods.taczballisticbreaching.ClientNightstickFlashlightHandler:
         cache currentBeam per (gameTime, playerId, x, y, z, yRot, xRot) and clear on clear().
       * com.tacz.guns.client.sound.SoundPlayManager: HashMap -> ConcurrentHashMap in <clinit>.
  3. jegn-1.8.5+neoforge26.4.jar
     - ASM (ClassWriter.COMPUTE_MAXS only):
       * 4 unpatched GeckoLibStateFieldHolder/RenderState pairs
         (Drone, PhantomGunner, SpecialExplosive, TerrorPhantom): Field.get -> VarHandle.
       * AttachmentScreen$PreviewStateAccess + AttachmentScreen: Field.get -> VarHandle
         (zero-boxing int accessor for activeLayerCount).
       * BulletTrailCalculator.findEntityHit: tighten shooter AABB.inflate(segLen) to
         new AABB(start, end).inflate(1.0D).
     - Lossless asset cleanup:
       * Remove 62 byte-identical assets/jeg/geo/* copies of assets/jeg/geckolib/models/*.
       * Remove 8 byte-identical assets/jeg/animations/* copies of assets/jeg/geckolib/animations/*.
       * Remove junk files (.backup, .sh, .sfk, .md, .txt excluding LICENSE*/NOTICE*).
       * Remove *backup* entries EXCEPT the 4 workbench models required by
         patch_swarm_v25_slice34_26_4.py (assets/jeg/models_backup_final/block/*_workbench.json).
  4. BetterCombat-Suite-26.4.jar
     - Repack 6 META-INF/jars/*.jar JiJ entries from ZIP_DEFLATED -> ZIP_STORED.
  5. armoroftheages-neoforge-26.4-1.8.0.jar
     - ASM: throttle ArmorSetEffectHandler.onPlayerTick to (tickCount & 7) == 0
       while preserving existing $s50$shouldTick (effect duration is 6000t, refresh <40t).
  6. ntgl-26.4-3.1.8.jar
     - ASM:
       * SoundHandler: Field.get -> VarHandle.
       * CustomHandler.onEntityContainerChange: remove System.out.println.
       * ClientPacketListenerMixin.handleSetEntityPassengersPacket: narrow HEAD hijack
         to WearableChassis entities only (non-chassis fall through to vanilla/Sable cleanly
         without logging 'Received passengers for unknown entity' or canceling).
  7. epic-knights-26.4.jar
     - ASM: MedievalShieldItem.onBlocked null-guard source before ModDamageSources.isAdditional
       and drop System.out.println inside catch(NullPointerException).

Usage:
  py -3.14 port/tools/patch_opt_combat_guns_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_opt_combat_guns_26_4.py --mods <dir> --apply
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from jar_tools import find_asm_classpath, find_java_tools, is_signature_entry

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
MARKER_ENTRY = "META-INF/oalgo-opt-combat-guns-26.4.marker"
MARKER_VERSION = b"oalgo-opt-combat-guns-26.4=v1\n"

JARS = {
    "pointblank": "pointblank-neoforge-26.4-2.2.0.jar",
    "tacz": "TaCZ-Suite-26.4.jar",
    "jegn": "jegn-1.8.5+neoforge26.4.jar",
    "bettercombat": "BetterCombat-Suite-26.4.jar",
    "aota": "armoroftheages-neoforge-26.4-1.8.0.jar",
    "ntgl": "ntgl-26.4-3.1.8.jar",
    "epic_knights": "epic-knights-26.4.jar",
}

PB_PNG_RESIZE_TARGETS: dict[str, tuple[int, int]] = {
    "assets/pointblank/textures/gui/augscope.png": (1024, 1024),
    "assets/pointblank/textures/gui/acogscope.png": (1024, 1024),
    "assets/pointblank/textures/gui/l96scope.png": (1024, 1024),
    "assets/pointblank/textures/gui/starscope.png": (1024, 1024),
    "assets/pointblank/textures/gui/scope.png": (1024, 1024),
    "assets/pointblank/textures/gui/javelinscope.png": (1024, 1024),
    "assets/pointblank/textures/gui/glow_outline.png": (512, 512),
    "pointblank.png": (256, 256),
    "assets/pointblank/textures/gui/blueprint-background-2.png": (512, 292),
    "assets/pointblank/textures/effect/launcher_muzzle.png": (512, 512),
    "assets/pointblank/textures/effect/explosion_new.png": (512, 512),
    "assets/pointblank/textures/effect/laser_muzzle.png": (512, 512),
}

TACZ_SOUND_PREFIX = "assets/tacz/custom/tacz_default_gun/assets/tacz/tacz_sounds/"
TACZ_BB_FRAG_KEEP = "assets/tacz_tactical_breaching/sounds/grenade/frag_explosion_close.ogg"
TACZ_BB_FRAG_DUPS = (
    "assets/tacz_tactical_breaching/sounds/grenade/frag_explosion_far.ogg",
    "assets/tacz_tactical_breaching/sounds/grenade/frag_explosion_indoor.ogg",
)

JEGN_KEEP_WORKBENCH_BACKUPS = frozenset({
    "assets/jeg/models_backup_final/block/gunmetal_workbench.json",
    "assets/jeg/models_backup_final/block/gunnite_workbench.json",
    "assets/jeg/models_backup_final/block/scrap_workbench.json",
    "assets/jeg/models_backup_final/block/bak_gunnite_workbench.json",
})
JEGN_JUNK_EXTS = (".backup", ".sh", ".sfk", ".md", ".txt")

PB_PACKETS = [
    "com/vicmatskiv/pointblank/network/HitScanFireRequestPacket.class",
    "com/vicmatskiv/pointblank/network/ProjectileFireRequestPacket.class",
    "com/vicmatskiv/pointblank/network/FireModeRequestPacket.class",
    "com/vicmatskiv/pointblank/network/ReloadRequestPacket.class",
    "com/vicmatskiv/pointblank/network/StopFireRequestPacket.class",
    "com/vicmatskiv/pointblank/network/ThrowProjectileRequestPacket.class",
]

TACZ_GRENADES = [
    "me/xjqsh/lrtactical/entity/GrenadeEntity.class",
    "me/xjqsh/lrtactical/entity/EffectCloudGrenadeEntity.class",
    "me/xjqsh/lrtactical/entity/SmokeGrenadeEntity.class",
    "me/xjqsh/lrtactical/entity/StickyGrenadeEntity.class",
    "me/xjqsh/lrtactical/entity/StunGrenadeEntity.class",
]

JEGN_GEO_RENDERERS = [
    "DroneGeoRenderer",
    "PhantomGunnerGeoRenderer",
    "SpecialExplosiveGeoRenderer",
    "TerrorPhantomGeoRenderer",
]

ASM_HELPER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class OptCombatGunsPatcher {
    private static final String VH = "java/lang/invoke/VarHandle";
    private static final String VH_DESC = "Ljava/lang/invoke/VarHandle;";
    private static final String MH = "java/lang/invoke/MethodHandle";
    private static final String MH_DESC = "Ljava/lang/invoke/MethodHandle;";
    private static final String MHS = "java/lang/invoke/MethodHandles";
    private static final String LOOKUP = "java/lang/invoke/MethodHandles$Lookup";
    private static final String LOOKUP_DESC = "Ljava/lang/invoke/MethodHandles$Lookup;";
    private static final String FIELD = "java/lang/reflect/Field";
    private static final String FIELD_DESC = "Ljava/lang/reflect/Field;";
    private static final String METHOD = "java/lang/reflect/Method";
    private static final String METHOD_DESC = "Ljava/lang/reflect/Method;";
    private static final String MTYPE = "java/lang/invoke/MethodType";
    private static final String MTYPE_DESC = "Ljava/lang/invoke/MethodType;";

    private static ClassNode read(byte[] raw) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: accept flags = 0 (NEVER EXPAND_FRAMES)
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn, String label) throws Exception {
        // HARD INVARIANT: COMPUTE_MAXS ONLY (NEVER COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] out = cw.toByteArray();
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(chk, true), 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions.size() == 0) continue;
            try {
                an.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (name.equals(fn.name)) return true;
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL || n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL || n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    private static void setIntConst(InsnList insns, AbstractInsnNode node, int val) {
        if (val >= -1 && val <= 5) {
            insns.set(node, new InsnNode(Opcodes.ICONST_0 + val));
        } else if (val >= -128 && val <= 127) {
            insns.set(node, new IntInsnNode(Opcodes.BIPUSH, val));
        } else {
            insns.set(node, new IntInsnNode(Opcodes.SIPUSH, val));
        }
    }

    private static Integer getIntConst(AbstractInsnNode node) {
        if (node == null) return null;
        int op = node.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (node instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return ii.operand;
        return null;
    }

    // ------------------------------------------------------------------
    // 1a. pointblank: PlayerModelPlayerAnimatorMixin MethodHandle cache
    // ------------------------------------------------------------------
    private static byte[] patchPbPlayerAnimMixin(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "oalgo$updatePartHandle")) return raw;

        String owner = cn.name;
        String applier = "dev/kosmx/playerAnim/impl/animation/AnimationApplier";
        String partKey = "dev/kosmx/playerAnim/api/PartKey";
        String modelPart = "net/minecraft/client/model/geom/ModelPart";

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$updatePartHandle", MH_DESC, null, null
        ));

        MethodNode mn = findMethod(cn, "pointblank$updatePart",
            "(L" + applier + ";L" + partKey + ";L" + modelPart + ";)V");
        if (mn == null) throw new IllegalStateException("pointblank$updatePart not found");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lStart = new LabelNode();
        LabelNode lInvoke = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/Throwable"));

        InsnList il = mn.instructions;
        il.add(lStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$updatePartHandle", MH_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lInvoke));

        // Method m = pointblank$updatePartMethod; if (m == null) { m = find...; pointblank$updatePartMethod = m; }
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "pointblank$updatePartMethod", METHOD_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        LabelNode lHaveMethod = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMethod));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "pointblank$findUpdatePartMethod",
            "(Ljava/lang/Class;Ljava/lang/Class;)" + METHOD_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "pointblank$updatePartMethod", METHOD_DESC));

        il.add(lHaveMethod);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{applier, partKey, modelPart, MH, METHOD}, 0, new Object[]{}));
        // mh = MethodHandles.lookup().unreflect(m).asType(MethodType.methodType(void.class, AnimationApplier.class, PartKey.class, ModelPart.class));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MHS, "lookup", "()" + LOOKUP_DESC, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP, "unreflect", "(" + METHOD_DESC + ")" + MH_DESC, false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Void", "TYPE", "Ljava/lang/Class;"));
        il.add(new LdcInsnNode(Type.getType("L" + applier + ";")));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getType("L" + partKey + ";")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new LdcInsnNode(Type.getType("L" + modelPart + ";")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTYPE, "methodType",
            "(Ljava/lang/Class;Ljava/lang/Class;[Ljava/lang/Class;)" + MTYPE_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MH, "asType", "(" + MTYPE_DESC + ")" + MH_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$updatePartHandle", MH_DESC));

        il.add(lInvoke);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{applier, partKey, modelPart, MH}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MH, "invokeExact",
            "(L" + applier + ";L" + partKey + ";L" + modelPart + ";)V", false));
        il.add(lEnd);
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{applier, partKey, modelPart}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Failed to apply Player Animator model part update"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>",
            "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));

        return writeAndVerify(cn, cn.name);
    }

    // ------------------------------------------------------------------
    // 1b. pointblank: 6 C2S packets safe slotIndex + remove stderr println
    // ------------------------------------------------------------------
    private static byte[] patchPbPacket(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasMethod(cn, "oalgo$safeGetItem", null)) return raw;

        String inv = "net/minecraft/world/entity/player/Inventory";
        String stack = "net/minecraft/world/item/ItemStack";

        MethodNode mn = findMethod(cn, "handleEnqueued", "(Lcom/vicmatskiv/pointblank/NetworkService$MessageContext;)V");
        if (mn == null) throw new IllegalStateException("handleEnqueued not found in " + cn.name);

        boolean replacedGet = false;
        boolean removedPrintln = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && inv.equals(min.owner) && "getItem".equals(min.name) && ("(I)L" + stack + ";").equals(min.desc)) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeGetItem",
                    "(L" + inv + ";I)L" + stack + ";", false));
                replacedGet = true;
            }
        }
        // Remove System.err ... println(String) block
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                    && "java/lang/System".equals(fin.owner) && "err".equals(fin.name)) {
                // Find println(String)V within 8 real insns
                AbstractInsnNode cur = n;
                List<AbstractInsnNode> toDrop = new ArrayList<>();
                boolean found = false;
                for (int k = 0; k < 10 && cur != null; k++, cur = cur.getNext()) {
                    int t = cur.getType();
                    if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) continue;
                    toDrop.add(cur);
                    if (cur instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/io/PrintStream".equals(min.owner) && "println".equals(min.name)
                            && "(Ljava/lang/String;)V".equals(min.desc)) {
                        found = true;
                        break;
                    }
                }
                if (found) {
                    AbstractInsnNode anchor = toDrop.get(0);
                    next = toDrop.get(toDrop.size() - 1).getNext();
                    mn.instructions.insertBefore(anchor, new InsnNode(Opcodes.NOP));
                    for (AbstractInsnNode d : toDrop) mn.instructions.remove(d);
                    removedPrintln = true;
                }
            }
            n = next;
        }
        if (!replacedGet) throw new IllegalStateException("Inventory.getItem not found in " + cn.name);
        if (!removedPrintln) throw new IllegalStateException("System.err.println not found in " + cn.name);

        // Add private static ItemStack oalgo$safeGetItem(Inventory inv, int idx)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeGetItem", "(L" + inv + ";I)L" + stack + ";", null, null
        );
        LabelNode lBad = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inv, "getContainerSize", "()I", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBad));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, inv, "getItem", "(I)L" + stack + ";", false));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(lBad);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{inv, Opcodes.INTEGER}, 0, new Object[]{}));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, stack, "EMPTY", "L" + stack + ";"));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        return writeAndVerify(cn, cn.name);
    }

    // Remove System.err/out.println(String)V calls cleanly (zero frame impact!)
    private static byte[] stripPrintlnInMethod(byte[] raw, String methodName, String methodDesc, String streamField) throws Exception {
        ClassNode cn = read(raw);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) return raw;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                    && "java/lang/System".equals(fin.owner) && streamField.equals(fin.name)) {
                List<AbstractInsnNode> toDrop = new ArrayList<>();
                boolean found = false;
                AbstractInsnNode cur = n;
                for (int k = 0; k < 10 && cur != null; k++, cur = cur.getNext()) {
                    int t = cur.getType();
                    if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) continue;
                    toDrop.add(cur);
                    if (cur instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/io/PrintStream".equals(min.owner) && "println".equals(min.name)
                            && ("(Ljava/lang/String;)V".equals(min.desc) || "(Ljava/lang/Object;)V".equals(min.desc))) {
                        found = true;
                        break;
                    }
                }
                if (found) {
                    next = toDrop.get(toDrop.size() - 1).getNext();
                    mn.instructions.insertBefore(toDrop.get(0), new InsnNode(Opcodes.NOP));
                    for (AbstractInsnNode d : toDrop) mn.instructions.remove(d);
                    changed = true;
                }
            }
            n = next;
        }
        return changed ? writeAndVerify(cn, cn.name) : raw;
    }

    // ------------------------------------------------------------------
    // Entity tracking caps
    // ------------------------------------------------------------------
    private static byte[] patchEntityTracking(byte[] raw, String mode) throws Exception {
        ClassNode cn = read(raw);
        boolean changed = false;
        String builder = "net/minecraft/world/entity/EntityType$Builder";
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof MethodInsnNode min) || !builder.equals(min.owner)) continue;
                AbstractInsnNode prev = prevReal(n);
                Integer v = getIntConst(prev);
                if (v == null) continue;
                if ("clientTrackingRange".equals(min.name)) {
                    int nv = v;
                    if ("pb_shell".equals(mode) && v == 64) nv = 4;
                    else if ("pb_throwable".equals(mode) && v == 1024) nv = 12;
                    else if ("tacz_grenade".equals(mode) && v == 64) nv = 8;
                    else if ("tacz_bb".equals(mode) && v >= 96) nv = 8;
                    else if ("tacz_bb".equals(mode) && v == 48) nv = 8;
                    else if ("tacz_bb".equals(mode) && v == 32) nv = 6;
                    if (nv != v) {
                        setIntConst(mn.instructions, prev, nv);
                        changed = true;
                    }
                } else if ("updateInterval".equals(min.name)) {
                    if ("pb_shell".equals(mode) && v == 1) {
                        setIntConst(mn.instructions, prev, 3);
                        changed = true;
                    }
                }
            }
        }
        return changed ? writeAndVerify(cn, cn.name) : raw;
    }

    // ------------------------------------------------------------------
    // 2a. TaCZ lrtactical SoundHandler: Field.get -> VarHandle
    // ------------------------------------------------------------------
    private static byte[] patchLrSoundHandler(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "oalgo$instanceToChannelVh")) return raw;

        String owner = cn.name;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$instanceToChannelVh", VH_DESC, null, null
        ));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("clinit not found in " + owner);
        boolean hooked = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && FIELD.equals(min.owner) && "setAccessible".equals(min.name)) {
                InsnList ins = new InsnList();
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MHS, "lookup", "()" + LOOKUP_DESC, false));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "INSTANCE_TO_CHANNEL_FIELD", FIELD_DESC));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP, "unreflectVarHandle", "(" + FIELD_DESC + ")" + VH_DESC, false));
                ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$instanceToChannelVh", VH_DESC));
                clinit.instructions.insert(n, ins);
                hooked = true;
                break;
            }
        }
        if (!hooked) throw new IllegalStateException("setAccessible not found in " + owner);

        MethodNode gp = findMethod(cn, "getPlayingSounds", "()Ljava/util/Map;");
        if (gp == null) throw new IllegalStateException("getPlayingSounds not found");
        gp.instructions.clear();
        gp.tryCatchBlocks.clear();
        if (gp.localVariables != null) gp.localVariables.clear();
        LabelNode lEmpty = new LabelNode();
        gp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$instanceToChannelVh", VH_DESC));
        gp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gp.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "soundEngine", "Lnet/minecraft/client/sounds/SoundEngine;"));
        gp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gp.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        gp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gp.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        gp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        gp.instructions.add(new InsnNode(Opcodes.ARETURN));
        gp.instructions.add(lEmpty);
        gp.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{owner, VH, "net/minecraft/client/sounds/SoundEngine"}, 0, new Object[]{}));
        gp.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
        gp.instructions.add(new InsnNode(Opcodes.ARETURN));

        return writeAndVerify(cn, owner);
    }

    // ------------------------------------------------------------------
    // 2b. TaCZ ClientNightstickFlashlightHandler: cache currentBeam
    // ------------------------------------------------------------------
    private static byte[] patchTaczFlashlight(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "oalgo$lastBeam")) return raw;

        String owner = cn.name;
        String level = "net/minecraft/client/multiplayer/ClientLevel";
        String player = "net/minecraft/client/player/LocalPlayer";
        String beam = owner + "$Beam";
        String desc = "(L" + level + ";L" + player + ";)L" + beam + ";";

        MethodNode orig = findMethod(cn, "currentBeam", desc);
        if (orig == null) throw new IllegalStateException("currentBeam not found");
        orig.name = "oalgo$computeBeam";

        int acc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        cn.fields.add(new FieldNode(acc, "oalgo$lastTick", "J", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastPid", "I", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastX", "D", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastY", "D", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastZ", "D", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastYaw", "F", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastPitch", "F", null, null));
        cn.fields.add(new FieldNode(acc, "oalgo$lastBeam", "L" + beam + ";", null, null));

        // Clear cache inside clear()
        MethodNode clr = findMethod(cn, "clear", "()V");
        if (clr != null) {
            InsnList ci = new InsnList();
            ci.add(new InsnNode(Opcodes.ACONST_NULL));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastBeam", "L" + beam + ";"));
            ci.add(new LdcInsnNode(-1L));
            ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastTick", "J"));
            clr.instructions.insert(ci);
        }

        // Write wrapper currentBeam(ClientLevel, LocalPlayer)
        MethodNode wrap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "currentBeam", desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lMiss = new LabelNode();
        LabelNode lStore = new LabelNode();
        // long t = level.getGameTime(); int pid = player.getId(); double x/y/z; float yaw/pitch
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, level, "getGameTime", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "getId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "getX", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "getY", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "getZ", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "getYRot", "()F", false));
        il.add(new VarInsnNode(Opcodes.FSTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "getXRot", "()F", false));
        il.add(new VarInsnNode(Opcodes.FSTORE, 12));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastBeam", "L" + beam + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastTick", "J"));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastPid", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMiss));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastX", "D"));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastY", "D"));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastZ", "D"));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new VarInsnNode(Opcodes.FLOAD, 11));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastYaw", "F"));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new VarInsnNode(Opcodes.FLOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$lastPitch", "F"));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
            level, player, Opcodes.LONG, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            Opcodes.FLOAT, Opcodes.FLOAT, beam
        }, 0, new Object[]{}));
        // Note: JVM FrameNode encodes LONG/DOUBLE as 1 slot each in ASM F_FULL! Wait — let's double-check local slot indices:
        // 0:level, 1:player, 2..3:long t, 4:int pid, 5..6:double x, 7..8:double y, 9..10:double z, 11:float yaw, 12:float pitch, 13:beam
        // In ASM FrameNode F_FULL, each LONG/DOUBLE takes ONE array element representing 2 local slots! So 10 elements total. Exact!
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$computeBeam", desc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastTick", "J"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastPid", "I"));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastX", "D"));
        il.add(new VarInsnNode(Opcodes.DLOAD, 7));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastY", "D"));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastZ", "D"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 11));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastYaw", "F"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 12));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastPitch", "F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$lastBeam", "L" + beam + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrap);

        return writeAndVerify(cn, owner);
    }

    // ------------------------------------------------------------------
    // 2c. TaCZ SoundPlayManager: HashMap -> ConcurrentHashMap
    // ------------------------------------------------------------------
    private static byte[] patchTaczSoundPlayManager(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("clinit not found");
        boolean changed = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(tin.desc)) {
                tin.desc = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            } else if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESPECIAL
                    && "java/util/HashMap".equals(min.owner) && "<init>".equals(min.name) && "()V".equals(min.desc)) {
                min.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            }
        }
        return changed ? writeAndVerify(cn, cn.name) : raw;
    }

    // ------------------------------------------------------------------
    // 3a. JEGN 4 GeoRenderers: GeckoLibStateFieldHolder & RenderState -> VarHandle
    // ------------------------------------------------------------------
    private static byte[] patchJegnGeoHolder(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "OALGO_VH")) return raw;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "OALGO_VH", VH_DESC, null, null
        ));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("clinit not found in " + cn.name);
        boolean hooked = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTSTATIC && cn.name.equals(fin.owner) && "FIELD".equals(fin.name)) {
                InsnList ins = new InsnList();
                // The field is private and added by GeckoLib's mixin; a VarHandle ignores setAccessible(true).
                ins.add(new LdcInsnNode(Type.getObjectType("net/minecraft/client/renderer/entity/state/EntityRenderState")));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MHS, "lookup", "()" + LOOKUP_DESC, false));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MHS, "privateLookupIn", "(Ljava/lang/Class;" + LOOKUP_DESC + ")" + LOOKUP_DESC, false));
                ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FIELD", FIELD_DESC));
                ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP, "unreflectVarHandle", "(" + FIELD_DESC + ")" + VH_DESC, false));
                ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "OALGO_VH", VH_DESC));
                clinit.instructions.insert(n, ins);
                hooked = true;
                break;
            }
        }
        if (!hooked) throw new IllegalStateException("PUTSTATIC FIELD not found in " + cn.name);
        return writeAndVerify(cn, cn.name);
    }

    private static byte[] patchJegnGeoState(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        MethodNode mn = findMethod(cn, "getDataMap", "()Ljava/util/Map;");
        if (mn == null) throw new IllegalStateException("getDataMap not found in " + cn.name);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin && "OALGO_VH".equals(fin.name)) return raw;
        }
        String holder = cn.name + "$GeckoLibStateFieldHolder";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, holder, "OALGO_VH", VH_DESC));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn, cn.name);
    }

    // ------------------------------------------------------------------
    // 3b. JEGN AttachmentScreen$PreviewStateAccess & AttachmentScreen -> VarHandle
    // ------------------------------------------------------------------
    private static byte[] patchJegnAttAccess(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "OALGO_VH_LAYERS")) return raw;
        String owner = cn.name;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "OALGO_VH_LAYERS", VH_DESC, null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "OALGO_VH_ACTIVE_LAYER_COUNT", VH_DESC, null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("clinit not found");
        AbstractInsnNode lastSetAcc = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && FIELD.equals(min.owner) && "setAccessible".equals(min.name)) {
                lastSetAcc = n;
            }
        }
        if (lastSetAcc == null) throw new IllegalStateException("setAccessible not found in " + owner);
        InsnList init = new InsnList();
        for (String f : new String[]{"LAYERS", "ACTIVE_LAYER_COUNT"}) {
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MHS, "lookup", "()" + LOOKUP_DESC, false));
            init.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, f, FIELD_DESC));
            init.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP, "unreflectVarHandle", "(" + FIELD_DESC + ")" + VH_DESC, false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO_VH_" + f, VH_DESC));
        }
        clinit.instructions.insert(lastSetAcc, init);

        MethodNode gL = new MethodNode(Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "getLayers", "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        gL.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO_VH_LAYERS", VH_DESC));
        gL.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gL.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gL.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gL);

        MethodNode gC = new MethodNode(Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "getActiveLayerCount", "(Ljava/lang/Object;)I", null, null);
        gC.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO_VH_ACTIVE_LAYER_COUNT", VH_DESC));
        gC.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gC.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH, "get", "(Ljava/lang/Object;)I", false));
        gC.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(gC);

        return writeAndVerify(cn, owner);
    }

    private static byte[] patchJegnAttScreen(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        String access = "ttv/migami/jeg/client/screen/AttachmentScreen$PreviewStateAccess";
        int rewritten = 0;
        for (MethodNode mn : cn.methods) {
            List<FieldInsnNode> gets = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                        && access.equals(fin.owner) && FIELD_DESC.equals(fin.desc)) {
                    gets.add(fin);
                }
            }
            for (FieldInsnNode fin : gets) {
                AbstractInsnNode aload = nextReal(fin);
                AbstractInsnNode call = nextReal(aload);
                if (!(call instanceof MethodInsnNode min && FIELD.equals(min.owner) && "get".equals(min.name))) {
                    throw new IllegalStateException("Unexpected Field.get pattern in " + cn.name + "." + mn.name);
                }
                if ("ACTIVE_LAYER_COUNT".equals(fin.name)) {
                    AbstractInsnNode cc = nextReal(call);
                    AbstractInsnNode iv = nextReal(cc);
                    if (!(cc instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.CHECKCAST && "java/lang/Integer".equals(tin.desc))
                            || !(iv instanceof MethodInsnNode im && "java/lang/Integer".equals(im.owner) && "intValue".equals(im.name))) {
                        throw new IllegalStateException("Expected Integer unbox after ACTIVE_LAYER_COUNT.get");
                    }
                    mn.instructions.remove(fin);
                    mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, access, "getActiveLayerCount", "(Ljava/lang/Object;)I", false));
                    mn.instructions.remove(cc);
                    mn.instructions.remove(iv);
                    rewritten++;
                } else if ("LAYERS".equals(fin.name)) {
                    mn.instructions.remove(fin);
                    mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, access, "getLayers", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    rewritten++;
                }
            }
        }
        return rewritten > 0 ? writeAndVerify(cn, cn.name) : raw;
    }

    // ------------------------------------------------------------------
    // 3c. JEGN BulletTrailCalculator.findEntityHit: tighten AABB
    // ------------------------------------------------------------------
    private static byte[] patchJegnBulletTrail(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        MethodNode mn = findMethod(cn, "findEntityHit",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/phys/EntityHitResult;");
        if (mn == null) throw new IllegalStateException("findEntityHit not found");
        String aabb = "net/minecraft/world/phys/AABB";
        String vec3 = "net/minecraft/world/phys/Vec3";
        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/entity/Entity".equals(min.owner) && "getBoundingBox".equals(min.name)) {
                AbstractInsnNode p = prevReal(n);
                AbstractInsnNode d = nextReal(n);
                AbstractInsnNode inf = nextReal(d);
                if (p instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 3
                        && d instanceof VarInsnNode vd && vd.getOpcode() == Opcodes.DLOAD && vd.var == 5
                        && inf instanceof MethodInsnNode mi && aabb.equals(mi.owner) && "inflate".equals(mi.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, aabb));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, aabb, "<init>", "(L" + vec3 + ";L" + vec3 + ";)V", false));
                    rep.add(new InsnNode(Opcodes.DCONST_1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, aabb, "inflate", "(D)L" + aabb + ";", false));
                    mn.instructions.insertBefore(p, rep);
                    mn.instructions.remove(p);
                    mn.instructions.remove(n);
                    mn.instructions.remove(d);
                    mn.instructions.remove(inf);
                    replaced = true;
                    break;
                }
            }
        }
        return replaced ? writeAndVerify(cn, cn.name) : raw;
    }

    // ------------------------------------------------------------------
    // 5. ArmorOfTheAges: throttle onPlayerTick via oalgo$shouldTick wrapper (zero branch impact!)
    // ------------------------------------------------------------------
    private static byte[] patchAotaEffects(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasMethod(cn, "oalgo$shouldTick", null)) return raw;
        String player = "net/minecraft/world/entity/player/Player";
        String desc = "(L" + player + ";)Z";
        MethodNode mn = findMethod(cn, "onPlayerTick", "(L" + player + ";)V");
        if (mn == null) throw new IllegalStateException("onPlayerTick not found");
        boolean replaced = false;
        String prevTarget = "$s50$shouldTick";
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(min.owner) && prevTarget.equals(min.name) && desc.equals(min.desc)) {
                min.name = "oalgo$shouldTick";
                replaced = true;
                break;
            }
        }
        if (!replaced) throw new IllegalStateException("$s50$shouldTick call not found in onPlayerTick");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$shouldTick", desc, null, null);
        LabelNode lSkip = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, player, "tickCount", "I"));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        h.instructions.add(new InsnNode(Opcodes.IAND));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, prevTarget, desc, false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lSkip);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{player}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        return writeAndVerify(cn, cn.name);
    }

    // ------------------------------------------------------------------
    // 6a. NTGL SoundHandler: Field.get -> VarHandle
    // ------------------------------------------------------------------
    private static byte[] patchNtglSoundHandler(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "oalgo$playingSoundsVh")) return raw;
        String owner = cn.name;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$playingSoundsVh", VH_DESC, null, null));

        // static VarHandle oalgo$initVh(Field f)
        MethodNode initH = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$initVh", "(" + FIELD_DESC + ")" + VH_DESC, null, null);
        LabelNode lS = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
        initH.tryCatchBlocks.add(new TryCatchBlockNode(lS, lE, lC, "java/lang/Throwable"));
        initH.instructions.add(lS);
        initH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        LabelNode lOk = new LabelNode();
        initH.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        initH.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        initH.instructions.add(new InsnNode(Opcodes.ARETURN));
        initH.instructions.add(lOk);
        initH.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{FIELD}, 0, new Object[]{}));
        initH.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MHS, "lookup", "()" + LOOKUP_DESC, false));
        initH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        initH.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOOKUP, "unreflectVarHandle", "(" + FIELD_DESC + ")" + VH_DESC, false));
        initH.instructions.add(lE);
        initH.instructions.add(new InsnNode(Opcodes.ARETURN));
        initH.instructions.add(lC);
        initH.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{FIELD}, 1, new Object[]{"java/lang/Throwable"}));
        initH.instructions.add(new InsnNode(Opcodes.POP));
        initH.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        initH.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(initH);

        // static Object oalgo$getMap(Field f, Object target) throws IllegalAccessException
        MethodNode getH = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getMap", "(" + FIELD_DESC + "Ljava/lang/Object;)Ljava/lang/Object;", null, new String[]{"java/lang/IllegalAccessException"});
        LabelNode lFallback = new LabelNode();
        getH.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$playingSoundsVh", VH_DESC));
        getH.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        getH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        getH.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        getH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        getH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        getH.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VH, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        getH.instructions.add(new InsnNode(Opcodes.ARETURN));
        getH.instructions.add(lFallback);
        getH.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{FIELD, "java/lang/Object", VH}, 0, new Object[]{}));
        getH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getH.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        getH.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIELD, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        getH.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getH);

        MethodNode initRef = findMethod(cn, "initReflection", "()V");
        if (initRef == null) throw new IllegalStateException("initReflection not found");
        boolean hookedInit = false;
        for (AbstractInsnNode n = initRef.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTFIELD && owner.equals(fin.owner) && "playingSounds".equals(fin.name)) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "playingSounds", FIELD_DESC));
                ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$initVh", "(" + FIELD_DESC + ")" + VH_DESC, false));
                ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$playingSoundsVh", VH_DESC));
                initRef.instructions.insert(n, ins);
                hookedInit = true;
                break;
            }
        }
        if (!hookedInit) throw new IllegalStateException("PUTFIELD playingSounds not found");

        MethodNode deaf = findMethod(cn, "deafenPlayer", "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Pre;)V");
        if (deaf == null) throw new IllegalStateException("deafenPlayer not found");
        boolean hookedGet = false;
        for (AbstractInsnNode n = deaf.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && FIELD.equals(min.owner) && "get".equals(min.name) && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(min.desc)) {
                deaf.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$getMap",
                    "(" + FIELD_DESC + "Ljava/lang/Object;)Ljava/lang/Object;", false));
                hookedGet = true;
            }
        }
        if (!hookedGet) throw new IllegalStateException("Field.get not found in deafenPlayer");
        return writeAndVerify(cn, owner);
    }

    // ------------------------------------------------------------------
    // 6b. NTGL CustomHandler: drop println
    // ------------------------------------------------------------------
    private static byte[] patchNtglCustomHandler(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        MethodNode mn = findMethod(cn, "onEntityContainerChange", "(Lcom/nukateam/chassis_core/common/events/ContainerChangedEvent;)V");
        if (mn == null) return raw;
        if (mn.instructions.size() <= 3) return raw;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(cn, cn.name);
    }

    // ------------------------------------------------------------------
    // 6c. NTGL ClientPacketListenerMixin: narrow HEAD hijack to WearableChassis ONLY
    // ------------------------------------------------------------------
    private static byte[] patchNtglPassengerMixin(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasField(cn, "oalgo$chassisOnlyPassengers")) return raw;
        String owner = cn.name;
        String pkt = "net/minecraft/network/protocol/game/ClientboundSetPassengersPacket";
        String ci = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
        String mc = "net/minecraft/client/Minecraft";
        String lvl = "net/minecraft/client/multiplayer/ClientLevel";
        String ent = "net/minecraft/world/entity/Entity";
        String chassis = "com/nukateam/chassis_core/common/foundation/entity/WearableChassis";

        MethodNode mn = findMethod(cn, "handleSetEntityPassengersPacket", "(L" + pkt + ";L" + ci + ";)V");
        if (mn == null) throw new IllegalStateException("handleSetEntityPassengersPacket not found");

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$chassisOnlyPassengers", "Z", null, Integer.valueOf(1)
        ));

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        // Minecraft mc = Minecraft.getInstance();
        // PacketUtils.ensureRunningOnSameThread(packet, this, mc.packetProcessor());
        // if (this.level == null) return;
        // Entity vehicle = this.level.getEntity(packet.getVehicle());
        // if (!(vehicle instanceof WearableChassis)) return; // let vanilla/Sable handle normally!
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mc, "packetProcessor", "()Lnet/minecraft/network/PacketProcessor;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/protocol/PacketUtils", "ensureRunningOnSameThread",
            "(Lnet/minecraft/network/protocol/Packet;Lnet/minecraft/network/PacketListener;Lnet/minecraft/network/PacketProcessor;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + lvl + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + lvl + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pkt, "getVehicle", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvl, "getEntity", "(I)L" + ent + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, chassis));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // WearableChassis: ejectPassengers, startRiding for each tracked passenger, skip mount.onboard, ci.cancel()
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "ejectPassengers", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pkt, "getPassengers", "()[I", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            owner, pkt, ci, mc, ent, "[I", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + lvl + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvl, "getEntity", "(I)L" + ent + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "startRiding", "(L" + ent + ";ZZ)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            owner, pkt, ci, mc, ent, "[I", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            owner, pkt, ci, mc, ent, "[I", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ci, "cancel", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{owner, pkt, ci, mc}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        return writeAndVerify(cn, owner);
    }

    // ------------------------------------------------------------------
    // 7. epic-knights MedievalShieldItem.onBlocked: null-guard DamageSource + drop println
    // ------------------------------------------------------------------
    private static byte[] patchEkShield(byte[] raw) throws Exception {
        ClassNode cn = read(raw);
        if (hasMethod(cn, "oalgo$safeIsAdditional", null)) return raw;
        String ds = "net/minecraft/world/damagesource/DamageSource";
        String mds = "com/magistuarmory/util/ModDamageSources";
        MethodNode mn = findMethod(cn, "onBlocked",
            "(Lnet/minecraft/world/item/ItemStack;FLnet/minecraft/world/entity/LivingEntity;L" + ds + ";)V");
        if (mn == null) throw new IllegalStateException("onBlocked not found");

        boolean swapped = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                    && mds.equals(min.owner) && "isAdditional".equals(min.name)) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeIsAdditional", "(L" + ds + ";)Z", false));
                swapped = true;
            }
        }
        if (!swapped) throw new IllegalStateException("ModDamageSources.isAdditional not found");

        // Strip System.out.println inside catch(NullPointerException)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                    && "java/lang/System".equals(fin.owner) && "out".equals(fin.name)) {
                List<AbstractInsnNode> drop = new ArrayList<>();
                boolean found = false;
                AbstractInsnNode cur = n;
                for (int k = 0; k < 8 && cur != null; k++, cur = cur.getNext()) {
                    int t = cur.getType();
                    if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) continue;
                    drop.add(cur);
                    if (cur instanceof MethodInsnNode min && "java/io/PrintStream".equals(min.owner) && "println".equals(min.name)) {
                        found = true;
                        break;
                    }
                }
                if (found) {
                    next = drop.get(drop.size() - 1).getNext();
                    mn.instructions.insertBefore(drop.get(0), new InsnNode(Opcodes.NOP));
                    for (AbstractInsnNode d : drop) mn.instructions.remove(d);
                }
            }
            n = next;
        }

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeIsAdditional", "(L" + ds + ";)Z", null, null);
        LabelNode lOk = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lOk);
        h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ds}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mds, "isAdditional", "(L" + ds + ";)Z", false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        return writeAndVerify(cn, cn.name);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        byte[] out = switch (mode) {
            case "pb_player_anim" -> patchPbPlayerAnimMixin(raw);
            case "pb_packet" -> patchPbPacket(raw);
            case "pb_common_err" -> stripPrintlnInMethod(raw, "sendRecipeSyncPacket",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)V", "err");
            case "pb_printer_err" -> stripPrintlnInMethod(raw, "createCraftingItem", "()V", "err");
            case "pb_shell", "pb_throwable", "tacz_grenade", "tacz_bb" -> patchEntityTracking(raw, mode);
            case "tacz_lr_sound" -> patchLrSoundHandler(raw);
            case "tacz_flashlight" -> patchTaczFlashlight(raw);
            case "tacz_sound_mgr" -> patchTaczSoundPlayManager(raw);
            case "jegn_geo_holder" -> patchJegnGeoHolder(raw);
            case "jegn_geo_state" -> patchJegnGeoState(raw);
            case "jegn_att_access" -> patchJegnAttAccess(raw);
            case "jegn_att_screen" -> patchJegnAttScreen(raw);
            case "jegn_bullet_trail" -> patchJegnBulletTrail(raw);
            case "aota_effects" -> patchAotaEffects(raw);
            case "ntgl_sound" -> patchNtglSoundHandler(raw);
            case "ntgl_custom_handler" -> patchNtglCustomHandler(raw);
            case "ntgl_passenger_mixin" -> patchNtglPassengerMixin(raw);
            case "ek_shield" -> patchEkShield(raw);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
        Files.write(Path.of(args[2]), out);
    }
}
"""


def _png_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def _resize_png(data: bytes, target_wh: tuple[int, int]) -> bytes | None:
    dims = _png_dims(data)
    if dims is None or (dims[0] <= target_wh[0] and dims[1] <= target_wh[1]):
        return None
    if Image is None:
        raise RuntimeError("Pillow (PIL) is required to downscale pointblank PNG textures")
    with Image.open(io.BytesIO(data)) as im:
        rgba = im.convert("RGBA")
        resized = rgba.resize(target_wh, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True, compress_level=9)
        out = buf.getvalue()
    with Image.open(io.BytesIO(out)) as chk:
        chk.verify()
    return out


def _strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if idx == 0:
            lines = [ln for ln in sec.splitlines() if not ln.startswith(("SHA-256-Digest:", "SHA1-Digest:", "SHA-1-Digest:"))]
            kept.append("\n".join(lines))
        else:
            lines = sec.splitlines()
            if any(ln.startswith(("SHA-256-Digest:", "SHA1-Digest:", "SHA-1-Digest:")) for ln in lines):
                continue
            if sec.strip():
                kept.append(sec)
    return ("\r\n\r\n".join(kept).rstrip("\r\n") + "\r\n\r\n").encode("utf-8")


def _compile_helper(td: Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    cp = find_asm_classpath(asm_dir)
    src = td / "OptCombatGunsPatcher.java"
    src.write_text(ASM_HELPER_JAVA, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac OptCombatGunsPatcher failed:\n{res.stderr}")
    return java, f"{td}{os.pathsep}{cp}"


def _run_asm(java: str, cp: str, td: Path, mode: str, raw: bytes, tag: str) -> bytes:
    in_p = td / f"{tag}_in.class"
    out_p = td / f"{tag}_out.class"
    in_p.write_bytes(raw)
    if out_p.exists():
        out_p.unlink()
    res = subprocess.run([java, "-cp", cp, "OptCombatGunsPatcher", mode, str(in_p), str(out_p)],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ASM mode={mode} tag={tag} failed:\n{res.stdout}\n{res.stderr}")
    return out_p.read_bytes()


def _rewrite_jar(
    jar_path: Path,
    replacements: dict[str, bytes],
    removals: set[str],
    force_stored_prefix: tuple[str, ...] = (),
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".opt9_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = zin.infolist()
            had_sigs = any(is_signature_entry(i.filename) for i in entries)
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in entries:
                    fn = info.filename
                    if fn in removals or is_signature_entry(fn) or fn == MARKER_ENTRY or fn in seen:
                        continue
                    seen.add(fn)
                    if fn in replacements:
                        data = replacements[fn]
                        dt = FIXED_ZIP_TIME
                    else:
                        data = zin.read(fn)
                        dt = info.date_time
                        if had_sigs and fn.upper() == "META-INF/MANIFEST.MF":
                            data = _strip_manifest_digests(data)
                    zi = zipfile.ZipInfo(fn, date_time=dt)
                    zi.external_attr = info.external_attr
                    fn_low = fn.lower()
                    is_jij = (fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")) and fn_low.endswith(".jar")
                    if info.is_dir() or is_jij or (force_stored_prefix and fn.startswith(force_stored_prefix)) or info.compress_type == zipfile.ZIP_STORED:
                        zi.compress_type = zipfile.ZIP_STORED
                    else:
                        zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data)
                mi = zipfile.ZipInfo(MARKER_ENTRY, date_time=FIXED_ZIP_TIME)
                mi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(mi, MARKER_VERSION)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"ZIP CRC check failed on {jar_path.name}: {bad}")
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate ZIP entries in {jar_path.name}")
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


_JSONC_TOKEN_RE = re.compile(
    r'(?P<comment>//[^\n]*|/\*.*?\*/)|(?P<str>"(?:\\.|[^"\\])*")',
    re.DOTALL,
)


def _remap_jsonc_strings(text: str, remap: dict[str, str]) -> tuple[str, int]:
    """Exact quoted-string value remapper supporting both strict JSON and JSONC comments."""
    count = 0

    def _sub(m: re.Match[str]) -> str:
        nonlocal count
        s = m.group("str")
        if s is None:
            return m.group(0)
        inner = s[1:-1]
        if inner not in remap:
            return s
        # Do not rewrite JSON object keys (next non-whitespace char is ':').
        end = m.end()
        while end < len(text) and text[end] in " \t\r\n":
            end += 1
        if end < len(text) and text[end] == ":":
            return s
        count += 1
        return f'"{remap[inner]}"'

    return _JSONC_TOKEN_RE.sub(_sub, text), count


def _remap_json_strings(obj: Any, remap: dict[str, str]) -> tuple[Any, int]:
    count = 0
    if isinstance(obj, str):
        if obj in remap:
            return remap[obj], 1
        return obj, 0
    if isinstance(obj, list):
        out = []
        for item in obj:
            v, c = _remap_json_strings(item, remap)
            out.append(v)
            count += c
        return out, count
    if isinstance(obj, dict):
        out_d = {}
        for k, v in obj.items():
            nv, c = _remap_json_strings(v, remap)
            out_d[k] = nv
            count += c
        return out_d, count
    return obj, 0


# ---------------------------------------------------------------------------
# Per-JAR check / apply
# ---------------------------------------------------------------------------

def _check_jar(key: str, path: Path) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"MISSING {path.name}"
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if MARKER_ENTRY not in names:
            return False, "missing marker"
        if key == "pointblank":
            for png, target_wh in PB_PNG_RESIZE_TARGETS.items():
                if png in names:
                    d = _png_dims(zf.read(png))
                    if d and (d[0] > target_wh[0] or d[1] > target_wh[1]):
                        return False, f"{png} still {d[0]}x{d[1]}"
            if b"oalgo$updatePartHandle" not in zf.read("com/vicmatskiv/pointblank/compat/playeranimator/mixin/PlayerModelPlayerAnimatorMixin.class"):
                return False, "PlayerModelPlayerAnimatorMixin unpatched"
            for pkt in PB_PACKETS:
                if b"oalgo$safeGetItem" not in zf.read(pkt):
                    return False, f"{pkt} unpatched"
        elif key == "tacz":
            if b"oalgo$instanceToChannelVh" not in zf.read("me/xjqsh/lrtactical/client/audio/SoundHandler.class"):
                return False, "lrtactical SoundHandler unpatched"
            if b"oalgo$lastBeam" not in zf.read("com/victoriomods/taczballisticbreaching/ClientNightstickFlashlightHandler.class"):
                return False, "ClientNightstickFlashlightHandler unpatched"
            if b"java/util/HashMap" in zf.read("com/tacz/guns/client/sound/SoundPlayManager.class"):
                # HashMap might appear elsewhere in SoundPlayManager; check <clinit> specifically only on apply
                pass
            for dup in TACZ_BB_FRAG_DUPS:
                if dup in names:
                    return False, f"{dup} still present"
        elif key == "jegn":
            for r in JEGN_GEO_RENDERERS:
                h = f"ttv/migami/jeg/client/render/entity/{r}$RenderState$GeckoLibStateFieldHolder.class"
                if b"OALGO_VH" not in zf.read(h):
                    return False, f"{r} Holder unpatched"
            if b"OALGO_VH_LAYERS" not in zf.read("ttv/migami/jeg/client/screen/AttachmentScreen$PreviewStateAccess.class"):
                return False, "AttachmentScreen$PreviewStateAccess unpatched"
            if any(n.endswith(".backup") for n in names):
                return False, "stale .backup files remain"
        elif key == "bettercombat":
            for info in zf.infolist():
                if info.filename.startswith("META-INF/jars/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        return False, f"{info.filename} not ZIP_STORED"
        elif key == "aota":
            if b"oalgo$shouldTick" not in zf.read("org/dawnoftime/armoroftheages/ArmorSetEffectHandler.class"):
                return False, "ArmorSetEffectHandler unpatched"
        elif key == "ntgl":
            if b"oalgo$playingSoundsVh" not in zf.read("com/nukateam/ntgl/client/util/handler/SoundHandler.class"):
                return False, "ntgl SoundHandler unpatched"
            if b"println" in zf.read("com/nukateam/chassis_core/common/events/CustomHandler.class"):
                return False, "CustomHandler still prints"
            if b"oalgo$chassisOnlyPassengers" not in zf.read("com/nukateam/ntgl/mixin/chassis/client/ClientPacketListenerMixin.class"):
                return False, "ClientPacketListenerMixin unpatched"
        elif key == "epic_knights":
            if b"oalgo$safeIsAdditional" not in zf.read("com/magistuarmory/item/MedievalShieldItem.class"):
                return False, "MedievalShieldItem unpatched"
    return True, "ALREADY_PATCHED"


def _apply_pointblank(path: Path, java: str, cp: str, td: Path) -> str:
    repl: dict[str, bytes] = {}
    resized_cnt = 0
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        for png, target_wh in PB_PNG_RESIZE_TARGETS.items():
            if png in names:
                out = _resize_png(zf.read(png), target_wh)
                if out is not None:
                    repl[png] = out
                    resized_cnt += 1
        tasks: list[tuple[str, str, str]] = [
            ("com/vicmatskiv/pointblank/compat/playeranimator/mixin/PlayerModelPlayerAnimatorMixin.class", "pb_player_anim", "pb_anim"),
            ("com/vicmatskiv/pointblank/CommonEventHandler.class", "pb_common_err", "pb_common"),
            ("com/vicmatskiv/pointblank/block/entity/PrinterBlockEntity.class", "pb_printer_err", "pb_printer"),
            ("com/vicmatskiv/pointblank/entity/ShellCasingEntity.class", "pb_shell", "pb_shell"),
            ("com/vicmatskiv/pointblank/entity/GenericThrowableProjectile$Builder.class", "pb_throwable", "pb_gtp"),
        ]
        for idx, pkt in enumerate(PB_PACKETS):
            tasks.append((pkt, "pb_packet", f"pb_pkt{idx}"))
        for entry, mode, tag in tasks:
            raw = zf.read(entry)
            new_b = _run_asm(java, cp, td, mode, raw, tag)
            if new_b != raw:
                repl[entry] = new_b
    _rewrite_jar(path, repl, set())
    return f"resized={resized_cnt}png classes={len(repl) - resized_cnt}"


def _apply_tacz(path: Path, java: str, cp: str, td: Path) -> str:
    repl: dict[str, bytes] = {}
    removals: set[str] = set()
    with zipfile.ZipFile(path, "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        names = {i.filename for i in infos}

        # 1. Lossless OGG dedup inside tacz_default_gun/tacz_sounds/
        ogg_groups: dict[str, list[str]] = defaultdict(list)
        for info in infos:
            if info.filename.startswith(TACZ_SOUND_PREFIX) and info.filename.endswith(".ogg"):
                ogg_groups[hashlib.md5(zf.read(info)).hexdigest()].append(info.filename)

        class_lua_blobs = b"\n".join(
            zf.read(i) for i in infos if i.filename.endswith((".class", ".lua"))
        )
        dup_id_remap: dict[str, str] = {}
        candidate_removals: dict[str, str] = {}
        for lst in ogg_groups.values():
            if len(lst) <= 1:
                continue
            lst.sort()
            canon = lst[0]
            canon_rel = canon[len(TACZ_SOUND_PREFIX):-4]
            for dup in lst[1:]:
                dup_rel = dup[len(TACZ_SOUND_PREFIX):-4]
                if dup_rel.encode("utf-8") in class_lua_blobs:
                    continue
                dup_id_remap[dup_rel] = canon_rel
                dup_id_remap[f"tacz:{dup_rel}"] = f"tacz:{canon_rel}"
                candidate_removals[dup] = dup_rel

        # Remap JSON references deterministically across assets/ & data/
        remapped_json_files = 0
        remapped_refs = 0
        remaining_json_text = []
        if dup_id_remap:
            dup_vals = tuple(candidate_removals.values())
            for info in infos:
                if info.filename.endswith(".json") and (
                    info.filename.startswith("assets/tacz/")
                    or info.filename.startswith("data/tacz/")
                    or info.filename.startswith("assets/lrtactical/")
                    or info.filename.startswith("assets/tacz_tactical_breaching/")
                ):
                    raw_txt = zf.read(info).decode("utf-8")
                    if any(k in raw_txt for k in dup_vals):
                        new_txt, cnt = _remap_jsonc_strings(raw_txt, dup_id_remap)
                        if cnt > 0:
                            repl[info.filename] = new_txt.encode("utf-8")
                            remapped_json_files += 1
                            remapped_refs += cnt
                            remaining_json_text.append(new_txt)
                        else:
                            remaining_json_text.append(raw_txt)
            # Only drop duplicate OGGs that have zero leftover references in any checked JSON
            joined_rem = "\n".join(remaining_json_text)
            for dup_path, dup_rel in candidate_removals.items():
                if f'"{dup_rel}"' in joined_rem or f'"tacz:{dup_rel}"' in joined_rem:
                    continue
                removals.add(dup_path)

        # 2. Lossless dedup for tacz_tactical_breaching frag_explosion_{far,indoor}.ogg
        bb_sj = "assets/tacz_tactical_breaching/sounds.json"
        if TACZ_BB_FRAG_KEEP in names and all(d in names for d in TACZ_BB_FRAG_DUPS) and bb_sj in names:
            h_keep = hashlib.md5(zf.read(TACZ_BB_FRAG_KEEP)).digest()
            if all(hashlib.md5(zf.read(d)).digest() == h_keep for d in TACZ_BB_FRAG_DUPS):
                sj = json.loads(zf.read(bb_sj).decode("utf-8"))
                bb_remap = {
                    "tacz_tactical_breaching:grenade/frag_explosion_far": "tacz_tactical_breaching:grenade/frag_explosion_close",
                    "tacz_tactical_breaching:grenade/frag_explosion_indoor": "tacz_tactical_breaching:grenade/frag_explosion_close",
                }
                new_sj, cnt = _remap_json_strings(sj, bb_remap)
                if cnt > 0:
                    repl[bb_sj] = json.dumps(new_sj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    removals.update(TACZ_BB_FRAG_DUPS)

        # 3. ASM patches
        tasks: list[tuple[str, str, str]] = [
            ("me/xjqsh/lrtactical/client/audio/SoundHandler.class", "tacz_lr_sound", "tacz_lrs"),
            ("com/victoriomods/taczballisticbreaching/ClientNightstickFlashlightHandler.class", "tacz_flashlight", "tacz_fl"),
            ("com/tacz/guns/client/sound/SoundPlayManager.class", "tacz_sound_mgr", "tacz_spm"),
            ("com/victoriomods/taczballisticbreaching/ModEntities.class", "tacz_bb", "tacz_bb"),
        ]
        for idx, g in enumerate(TACZ_GRENADES):
            tasks.append((g, "tacz_grenade", f"tacz_gr{idx}"))
        asm_changed = 0
        for entry, mode, tag in tasks:
            raw = zf.read(entry)
            new_b = _run_asm(java, cp, td, mode, raw, tag)
            if new_b != raw:
                repl[entry] = new_b
                asm_changed += 1

    _rewrite_jar(path, repl, removals)
    return f"dedup_ogg={len(removals)} json_remapped={remapped_json_files}({remapped_refs}) classes={asm_changed}"


def _apply_jegn(path: Path, java: str, cp: str, td: Path) -> str:
    repl: dict[str, bytes] = {}
    removals: set[str] = set()
    with zipfile.ZipFile(path, "r") as zf:
        infos = {i.filename: i for i in zf.infolist() if not i.is_dir()}
        non_backup_txt = "\n".join(
            zf.read(k).decode("latin1")
            for k in infos
            if k.endswith(".class") or (k.endswith(".json") and "backup" not in k.lower())
        )
        # 1. Remove byte-identical geo/ copies of geckolib/models/ (only if unreferenced)
        geo_rem = 0
        for k in sorted(infos):
            if k.startswith("assets/jeg/geo/"):
                other = "assets/jeg/geckolib/models/" + k[len("assets/jeg/geo/"):]
                if other in infos and hashlib.md5(zf.read(k)).digest() == hashlib.md5(zf.read(other)).digest():
                    rel = k[len("assets/jeg/"):]
                    if rel not in non_backup_txt:
                        removals.add(k)
                        geo_rem += 1
        # 2. Remove byte-identical animations/ copies of geckolib/animations/
        an_rem = 0
        for k in sorted(infos):
            if k.startswith("assets/jeg/animations/"):
                other = "assets/jeg/geckolib/animations/" + k[len("assets/jeg/animations/"):]
                if other in infos and hashlib.md5(zf.read(k)).digest() == hashlib.md5(zf.read(other)).digest():
                    rel = k[len("assets/jeg/"):]
                    if rel not in non_backup_txt:
                        removals.add(k)
                        an_rem += 1
        # 3. Remove junk & *backup* entries (STRICTLY keeping 4 workbench backups!)
        junk_rem = 0
        bkp_rem = 0
        for k in sorted(infos):
            if k in removals or k in JEGN_KEEP_WORKBENCH_BACKUPS:
                continue
            low = k.lower()
            base = k.rsplit("/", 1)[-1].upper()
            if "LICENSE" in base or "NOTICE" in base:
                continue
            if low.endswith(JEGN_JUNK_EXTS):
                removals.add(k)
                junk_rem += 1
            elif "backup" in low and not any(tok in non_backup_txt for tok in ("models_backup", "_backup")):
                removals.add(k)
                bkp_rem += 1

        # 4. ASM patches
        tasks: list[tuple[str, str, str]] = [
            ("ttv/migami/jeg/client/screen/AttachmentScreen$PreviewStateAccess.class", "jegn_att_access", "jegn_aa"),
            ("ttv/migami/jeg/client/screen/AttachmentScreen.class", "jegn_att_screen", "jegn_as"),
            ("ttv/migami/jeg/client/BulletTrailCalculator.class", "jegn_bullet_trail", "jegn_bt"),
        ]
        for r in JEGN_GEO_RENDERERS:
            tasks.append((f"ttv/migami/jeg/client/render/entity/{r}$RenderState$GeckoLibStateFieldHolder.class", "jegn_geo_holder", f"jegn_h_{r}"))
            tasks.append((f"ttv/migami/jeg/client/render/entity/{r}$RenderState.class", "jegn_geo_state", f"jegn_s_{r}"))
        asm_changed = 0
        for entry, mode, tag in tasks:
            raw = zf.read(entry)
            new_b = _run_asm(java, cp, td, mode, raw, tag)
            if new_b != raw:
                repl[entry] = new_b
                asm_changed += 1

    _rewrite_jar(path, repl, removals)
    return f"geo_rm={geo_rem} an_rm={an_rem} junk_rm={junk_rem} backup_rm={bkp_rem} classes={asm_changed}"


def _apply_bettercombat(path: Path) -> str:
    repacked = 0
    with zipfile.ZipFile(path, "r") as zf:
        for i in zf.infolist():
            if i.filename.startswith("META-INF/jars/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED:
                repacked += 1
    _rewrite_jar(path, {}, set(), force_stored_prefix=("META-INF/jars/",))
    return f"jij_stored={repacked}"


def _apply_simple_asm(path: Path, java: str, cp: str, td: Path, tasks: list[tuple[str, str, str]]) -> str:
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(path, "r") as zf:
        for entry, mode, tag in tasks:
            raw = zf.read(entry)
            new_b = _run_asm(java, cp, td, mode, raw, tag)
            if new_b != raw:
                repl[entry] = new_b
    _rewrite_jar(path, repl, set())
    return f"classes={len(repl)}"


def main() -> int:
    ap = argparse.ArgumentParser(description="MC 26.4 Combat & Gun Suites optimization patcher (Slice 9).")
    ap.add_argument("--mods", type=Path, required=True, help="Directory containing the 7 target JARs")
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all JARs already patched")
    mx.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    if not args.mods.is_dir():
        print(f"ERROR: mods dir not found: {args.mods}", file=sys.stderr)
        return 2

    if args.check:
        all_ok = True
        for key, fname in JARS.items():
            ok, msg = _check_jar(key, args.mods / fname)
            print(f"[{'OK' if ok else 'NEEDS_PATCH'}] {fname}: {msg}")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    # Check if any JAR actually needs work before compiling ASM helper
    pending = {k: args.mods / fn for k, fn in JARS.items() if not _check_jar(k, args.mods / fn)[0]}
    if not pending:
        print("ALL ALREADY_PATCHED (0 changes)")
        return 0

    for key, p in pending.items():
        if not p.is_file():
            print(f"ERROR: missing JAR: {p}", file=sys.stderr)
            return 2

    with tempfile.TemporaryDirectory(prefix="opt_combat9_") as tmp:
        td = Path(tmp)
        java, cp = _compile_helper(td, args.asm_dir)
        for key in ("pointblank", "tacz", "jegn", "bettercombat", "aota", "ntgl", "epic_knights"):
            p = pending.get(key)
            if p is None:
                print(f"[SKIP] {JARS[key]}: ALREADY_PATCHED")
                continue
            before = p.stat().st_size
            if key == "pointblank":
                msg = _apply_pointblank(p, java, cp, td)
            elif key == "tacz":
                msg = _apply_tacz(p, java, cp, td)
            elif key == "jegn":
                msg = _apply_jegn(p, java, cp, td)
            elif key == "bettercombat":
                msg = _apply_bettercombat(p)
            elif key == "aota":
                msg = _apply_simple_asm(p, java, cp, td, [
                    ("org/dawnoftime/armoroftheages/ArmorSetEffectHandler.class", "aota_effects", "aota"),
                ])
            elif key == "ntgl":
                msg = _apply_simple_asm(p, java, cp, td, [
                    ("com/nukateam/ntgl/client/util/handler/SoundHandler.class", "ntgl_sound", "ntgl_snd"),
                    ("com/nukateam/chassis_core/common/events/CustomHandler.class", "ntgl_custom_handler", "ntgl_ch"),
                    ("com/nukateam/ntgl/mixin/chassis/client/ClientPacketListenerMixin.class", "ntgl_passenger_mixin", "ntgl_pm"),
                ])
            elif key == "epic_knights":
                msg = _apply_simple_asm(p, java, cp, td, [
                    ("com/magistuarmory/item/MedievalShieldItem.class", "ek_shield", "ek_sh"),
                ])
            else:
                raise AssertionError(key)
            after = p.stat().st_size
            print(f"[PATCHED] {p.name}: {msg} | {before:,} -> {after:,} B ({after - before:+,} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
