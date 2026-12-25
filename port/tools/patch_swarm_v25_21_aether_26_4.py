#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON + JiJ patcher for Aether-Suite-26.4.jar (Slice 21).

Fixes (all verified against decompiled shipped JAR + MC 26.4 / NeoForge 26.4 + p8_latest.log):
  Top-level Aether-Suite-26.4.jar (17 classes + blocks.json):
   1. MoaSkinsScreen.mouseDragged:
      - SDL3 mouse button fix: event.button() == 0 -> event.button() == 1 (Left button in SDL3).
   2. Aerwhale + deep_aether.mixin.entity.AerwhaleMixin:
      - Eliminate CommonHooks foreign-entity SynchedEntityData.defineId WARN (p8_latest.log:1154)
        by declaring public static final DATA_STILL_ID / DATA_SADDLE_ID directly in Aerwhale.<clinit>,
        redirecting AerwhaleMixin references to Aerwhale, and dropping AerwhaleMixin.<clinit> + fields.
   3. assets/minecraft/atlases/blocks.json:
      - Clear dead gui/slots directory source (Aether has 0 textures/gui/slots/*.png and 0 refs)
        to stop cross-atlas duplicates with gui atlas (brandonscore 6x, supplementaries 2x).
   4. IncubatorBlockEntity.serverTick:
      - Null-guard itemstack.getCraftingRemainder() before .create() (guaranteed NPE on fuel burn).
   5. RainAercloudCloudFeature.place:
      - Fix negative-coordinate chunk snapping: pos.getX() - pos.getX() % 16 -> pos.getX() & -16 (and Z).
   6. DAFluids.lambda$static$0:
      - Fix bucket ID mismatch: "placeable_poison_bucket" -> "poison_bucket" (matches DAItems registration;
        fixes guaranteed IllegalStateException crash when scooping poison / filling via transfer API).
   7. SkyrootPoisonBucketWrapper.getResourceFrom:
      - Return POISON_FLUID only when accessResource.is(AetherItems.SKYROOT_POISON_BUCKET.get()),
        else FluidResource.EMPTY (fixes infinite poison fluid dupe).
   8. Aether$1 (TREASURE_CHEST DelegatingResourceHandler):
      - Override 3-arg slotless extract(ItemResource, int, TransactionContext) + bridge to check
        val$entity.getLocked() (fixes locked treasure chest extraction bypass).
   9. DAPlayerAttachment.lambda$static$0 (CODEC):
      - Fix "has_skyjade_set" getter from isSliderSlamActivated -> hasSkyjadeSet and rename duplicate
        BOOL key "get_wind_shield_cooldown" -> "is_floaty_scarf_wrapped_around_neck".
  10. DAEquipmentUtil.updateSkyjadeBehavior:
      - Fix inverted !speed.hasModifier(SPEED_BONUS.id()) check (IFEQ -> IFNE).
  11. IncubatorBlock.getTicker:
      - Return null when level.isClientSide() (stops running serverTick on client).
  12. MostDamageTargetGoal.tickAggro:
      - Fix || -> && in (!(aggro <= 0.0) && canAttack(...)) (stops aggro decaying to -Infinity).
  13. SunSpirit.isInvulnerableTo:
      - Check DamageTypeTags.BYPASSES_INVULNERABILITY before isFrozen() (/kill & void).
  14. LoreBookScreen.extractLabels:
      - Move clear()/currentPageNumber reset with lastStack == null guard before createPages/pages.get.
  15. ColorBox.extractWidgetRenderState:
      - Set opaque ARGB alpha (| 0xFF000000) and 14737632 -> 0xFFE0E0E0 (stops invisible hex text).
  16. SkyjadeAccessory.handleMiningSpeed:
      - Guard stack.getDamageValue() <= 0 -> return speed (fixes div-by-0 Infinity mining speed).
  17. SunAltarUpdatePacket.execute:
      - Guard payload.timeScale() <= 0 -> return (fixes div-by-0 server crash).

  Nested JiJ META-INF/jarjar/nitrogen_internals-26.4-1.3.5-neoforge.jar (3 classes):
  18. BossRoomTracker.lambda$trackPlayers$1:
      - Remove offline/cross-dimension players (player == null || !inRoom || !alive) and null-guard
        player before onDungeonPlayerRemoved (stops boss rooms staying permanently locked).
  19. UserSavedData.<init>(Map):
      - Copy decoded ImmutableMap into mutable new HashMap<>(storedUsers) (fixes UOE on put/remove).
  20. UserData$Server.parseUserData:
      - Use Optional.ofNullable (fixes NPE), swap currentTier/highestPastTier args to match
        User(highestPastTier, currentTier, ...), and catch IllegalArgumentException on Group.valueOf.

Uses ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) (NO ClassWriter.COMPUTE_FRAMES)
and BasicVerifier structural verification.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Aether-Suite-26.4.jar")
BLOCKS_ATLAS_ENTRY = "assets/minecraft/atlases/blocks.json"
EMPTY_ATLAS_BYTES = b'{\n  "sources": []\n}\n'
NITROGEN_JIJ = "META-INF/jarjar/nitrogen_internals-26.4-1.3.5-neoforge.jar"

TARGET_CLASSES = [
    "com/aetherteam/aether/client/gui/screen/perks/MoaSkinsScreen.class",
    "com/aetherteam/aether/entity/passive/Aerwhale.class",
    "io/github/razordevs/deep_aether/mixin/entity/AerwhaleMixin.class",
    "com/aetherteam/aether/blockentity/IncubatorBlockEntity.class",
    "io/github/razordevs/deep_aether/world/feature/features/RainAercloudCloudFeature.class",
    "io/github/razordevs/deep_aether/init/DAFluids.class",
    "io/github/razordevs/deep_aether/item/misc/SkyrootPoisonBucketWrapper.class",
    "com/aetherteam/aether/Aether$1.class",
    "io/github/razordevs/deep_aether/networking/attachment/DAPlayerAttachment.class",
    "io/github/razordevs/deep_aether/item/gear/DAEquipmentUtil.class",
    "com/aetherteam/aether/block/utility/IncubatorBlock.class",
    "com/aetherteam/aether/entity/ai/goal/MostDamageTargetGoal.class",
    "com/aetherteam/aether/entity/monster/dungeon/boss/SunSpirit.class",
    "com/aetherteam/aether/client/gui/screen/inventory/LoreBookScreen.class",
    "com/aetherteam/aether/client/gui/component/customization/ColorBox.class",
    "io/github/razordevs/deep_aether/item/gear/skyjade/SkyjadeAccessory.class",
    "com/aetherteam/aether/network/packet/serverbound/SunAltarUpdatePacket.class",
]

NITROGEN_CLASSES = [
    "com/aetherteam/nitrogen/entity/BossRoomTracker.class",
    "com/aetherteam/nitrogen/api/users/UserSavedData.class",
    "com/aetherteam/nitrogen/api/users/UserData$Server.class",
]

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchS21Aether {
    private static final String AERWHALE = "com/aetherteam/aether/entity/passive/Aerwhale";
    private static final String AERWHALE_MIXIN = "io/github/razordevs/deep_aether/mixin/entity/AerwhaleMixin";
    private static final String EDA_DESC = "Lnet/minecraft/network/syncher/EntityDataAccessor;";
    private static final String EDA_SIG = "Lnet/minecraft/network/syncher/EntityDataAccessor<Ljava/lang/Boolean;>;";

    private static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        try {
            new ClassReader(out).accept(vcn, 0);
        } catch (Exception e) {
            throw new IllegalStateException("ClassReader re-read failed for " + cn.name, e);
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed for " + vcn.name + "." + mn.name + mn.desc, e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && c.getOpcode() < 0) c = c.getNext();
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && c.getOpcode() < 0) c = c.getPrevious();
        return c;
    }

    // 1. MoaSkinsScreen.mouseDragged: event.button() == 0 -> event.button() == 1
    private static int patchMoaSkinsScreen(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
        if (mn == null) throw new IllegalStateException("Missing MoaSkinsScreen.mouseDragged");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/client/input/MouseButtonEvent".equals(mi.owner)
                    && "button".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode nx2 = nextReal(nx);
                    if (nx2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) return 0;
                }
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    if (apply) {
                        mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                        ji.setOpcode(Opcodes.IF_ICMPNE);
                    }
                    return 1;
                }
            }
        }
        throw new IllegalStateException("MoaSkinsScreen.mouseDragged anchor not found");
    }

    // 2a. Aerwhale: add public static final DATA_STILL_ID and DATA_SADDLE_ID
    private static int patchAerwhale(ClassNode cn, boolean apply) {
        boolean hasStill = hasField(cn, "DATA_STILL_ID");
        boolean hasSaddle = hasField(cn, "DATA_SADDLE_ID");
        if (hasStill && hasSaddle) return 0;
        if (!apply) return 1;
        if (!hasStill) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    "DATA_STILL_ID", EDA_DESC, EDA_SIG, null));
        }
        if (!hasSaddle) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    "DATA_SADDLE_ID", EDA_DESC, EDA_SIG, null));
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing Aerwhale.<clinit>");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("Missing RETURN in Aerwhale.<clinit>");
        InsnList ins = new InsnList();
        if (!hasStill) {
            ins.add(new LdcInsnNode(Type.getObjectType(AERWHALE)));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/syncher/EntityDataSerializers", "BOOLEAN",
                    "Lnet/minecraft/network/syncher/EntityDataSerializer;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/syncher/SynchedEntityData", "defineId",
                    "(Ljava/lang/Class;Lnet/minecraft/network/syncher/EntityDataSerializer;)Lnet/minecraft/network/syncher/EntityDataAccessor;", false));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, AERWHALE, "DATA_STILL_ID", EDA_DESC));
        }
        if (!hasSaddle) {
            ins.add(new LdcInsnNode(Type.getObjectType(AERWHALE)));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/syncher/EntityDataSerializers", "BOOLEAN",
                    "Lnet/minecraft/network/syncher/EntityDataSerializer;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/syncher/SynchedEntityData", "defineId",
                    "(Ljava/lang/Class;Lnet/minecraft/network/syncher/EntityDataSerializer;)Lnet/minecraft/network/syncher/EntityDataAccessor;", false));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, AERWHALE, "DATA_SADDLE_ID", EDA_DESC));
        }
        clinit.instructions.insertBefore(ret, ins);
        return 1;
    }

    // 2b. AerwhaleMixin: redirect DATA_STILL_ID / DATA_SADDLE_ID to Aerwhale and drop fields + <clinit>
    private static int patchAerwhaleMixin(ClassNode cn, boolean apply) {
        boolean hasFields = hasField(cn, "DATA_STILL_ID") || hasField(cn, "DATA_SADDLE_ID");
        boolean hasClinit = hasMethod(cn, "<clinit>", "()V");
        int refs = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && AERWHALE_MIXIN.equals(fi.owner)
                        && ("DATA_STILL_ID".equals(fi.name) || "DATA_SADDLE_ID".equals(fi.name))) {
                    if (apply) fi.owner = AERWHALE;
                    refs++;
                }
            }
        }
        if (!hasFields && !hasClinit && refs == 0) return 0;
        if (!apply) return 1;
        cn.fields.removeIf(fn -> "DATA_STILL_ID".equals(fn.name) || "DATA_SADDLE_ID".equals(fn.name));
        cn.methods.removeIf(mn -> "<clinit>".equals(mn.name));
        return 1;
    }

    // 4. IncubatorBlockEntity.serverTick: null-check getCraftingRemainder() before .create()
    private static int patchIncubator(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "serverTick", null);
        if (mn == null) throw new IllegalStateException("Missing IncubatorBlockEntity.serverTick");
        String hName = "oalgo$remainderOrEmpty";
        String hDesc = "(Lnet/minecraft/world/item/ItemStackTemplate;)Lnet/minecraft/world/item/ItemStack;";
        if (hasMethod(cn, hName, hDesc)) return 0;
        MethodInsnNode call = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "getCraftingRemainder".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof MethodInsnNode cmi && "net/minecraft/world/item/ItemStackTemplate".equals(cmi.owner)
                        && "create".equals(cmi.name)) {
                    call = cmi;
                    break;
                }
            }
        }
        if (call == null) throw new IllegalStateException("IncubatorBlockEntity.getCraftingRemainder().create() anchor not found");
        if (!apply) return 1;
        mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, hName, hDesc, null, null);
        LabelNode lNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate", "create", "()Lnet/minecraft/world/item/ItemStack;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lNull);
        h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return 1;
    }

    // 5. RainAercloudCloudFeature.place: pos.getX() - pos.getX() % 16 -> pos.getX() & -16 (and Z)
    private static int patchRainAercloud(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "place", "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)V");
        if (mn == null) throw new IllegalStateException("Missing RainAercloudCloudFeature.place");
        int already = 0;
        List<AbstractInsnNode[]> sites = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IAND) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == -16) already++;
            } else if (n.getOpcode() == Opcodes.IREM) {
                AbstractInsnNode p1 = prevReal(n);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                AbstractInsnNode nx = nextReal(n);
                if (p1 instanceof IntInsnNode ii && ii.operand == 16
                        && nx != null && nx.getOpcode() == Opcodes.ISUB) {
                    sites.add(new AbstractInsnNode[]{p3, p2, p1, n, nx});
                }
            }
        }
        if (sites.isEmpty() && already == 2) return 0;
        if (sites.size() != 2) throw new IllegalStateException("RainAercloud anchor mismatch: sites=" + sites.size() + " already=" + already);
        if (!apply) return 1;
        for (AbstractInsnNode[] s : sites) {
            mn.instructions.remove(s[0]);
            mn.instructions.remove(s[1]);
            mn.instructions.remove(s[2]);
            mn.instructions.remove(s[3]);
            mn.instructions.insertBefore(s[4], new IntInsnNode(Opcodes.BIPUSH, -16));
            mn.instructions.set(s[4], new InsnNode(Opcodes.IAND));
        }
        return 1;
    }

    // 6. DAFluids.lambda$static$0: "placeable_poison_bucket" -> "poison_bucket"
    private static int patchDAFluids(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$static$0", null);
        if (mn == null) throw new IllegalStateException("Missing DAFluids.lambda$static$0");
        boolean foundNew = false;
        LdcInsnNode foundOld = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("placeable_poison_bucket".equals(ldc.cst)) foundOld = ldc;
                else if ("poison_bucket".equals(ldc.cst)) foundNew = true;
            }
        }
        if (foundOld == null && foundNew) return 0;
        if (foundOld == null) throw new IllegalStateException("DAFluids bucket ID anchor not found");
        if (apply) foundOld.cst = "poison_bucket";
        return 1;
    }

    // 7. SkyrootPoisonBucketWrapper.getResourceFrom: check accessResource.is(SKYROOT_POISON_BUCKET)
    private static int patchSkyrootPoisonBucketWrapper(ClassNode cn, boolean apply) {
        String desc = "(Lnet/neoforged/neoforge/transfer/item/ItemResource;I)Lnet/neoforged/neoforge/transfer/fluid/FluidResource;";
        MethodNode mn = findMethod(cn, "getResourceFrom", desc);
        if (mn == null) throw new IllegalStateException("Missing SkyrootPoisonBucketWrapper.getResourceFrom");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "com/aetherteam/aether/item/AetherItems".equals(fi.owner)
                    && "SKYROOT_POISON_BUCKET".equals(fi.name)) {
                return 0;
            }
        }
        if (!apply) return 1;
        AbstractInsnNode first = mn.instructions.getFirst();
        LabelNode lPoison = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/aetherteam/aether/item/AetherItems", "SKYROOT_POISON_BUCKET",
                "Lnet/neoforged/neoforge/registries/DeferredItem;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredItem", "get",
                "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/ItemLike"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "is",
                "(Lnet/minecraft/world/level/ItemLike;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lPoison));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/transfer/fluid/FluidResource", "EMPTY",
                "Lnet/neoforged/neoforge/transfer/fluid/FluidResource;"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lPoison);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(first, ins);
        return 1;
    }

    // 8. Aether$1: override 3-arg extract(ItemResource, int, TransactionContext) + bridge
    private static int patchAetherTreasureChestHandler(ClassNode cn, boolean apply) {
        String itemDesc = "(Lnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I";
        String resDesc = "(Lnet/neoforged/neoforge/transfer/resource/Resource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I";
        boolean hasItem = hasMethod(cn, "extract", itemDesc);
        boolean hasRes = hasMethod(cn, "extract", resDesc);
        if (hasItem && hasRes) return 0;
        if (!hasField(cn, "val$entity")) throw new IllegalStateException("Missing Aether$1.val$entity");
        if (!apply) return 1;
        if (!hasItem) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "extract", itemDesc, null, null);
            LabelNode lUnlocked = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "val$entity",
                    "Lcom/aetherteam/aether/blockentity/TreasureChestBlockEntity;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "com/aetherteam/aether/blockentity/TreasureChestBlockEntity", "getLocked", "()Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lUnlocked));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lUnlocked);
            m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                    "net/neoforged/neoforge/transfer/DelegatingResourceHandler", "extract", resDesc, false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        if (!hasRes) {
            MethodNode b = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC,
                    "extract", resDesc, null, null);
            b.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            b.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            b.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/item/ItemResource"));
            b.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            b.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            b.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "extract", itemDesc, false));
            b.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(b);
        }
        return 1;
    }

    // 9. DAPlayerAttachment.lambda$static$0: fix has_skyjade_set getter and duplicate get_wind_shield_cooldown key
    private static int patchDAPlayerAttachment(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$static$0", null);
        if (mn == null) throw new IllegalStateException("Missing DAPlayerAttachment.lambda$static$0");
        boolean fixedGetter = false;
        boolean fixedKey = false;
        int changes = 0;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "has_skyjade_set".equals(ldc.cst)) {
                AbstractInsnNode cur = n;
                for (int i = 0; i < 6 && cur != null; i++, cur = cur.getNext()) {
                    if (cur instanceof InvokeDynamicInsnNode indy && indy.bsmArgs != null) {
                        for (int k = 0; k < indy.bsmArgs.length; k++) {
                            if (indy.bsmArgs[k] instanceof Handle h && cn.name.equals(h.getOwner())) {
                                if ("isSliderSlamActivated".equals(h.getName())) {
                                    if (apply) {
                                        indy.bsmArgs[k] = new Handle(h.getTag(), h.getOwner(), "hasSkyjadeSet", h.getDesc(), h.isInterface());
                                    }
                                    fixedGetter = true;
                                    changes++;
                                } else if ("hasSkyjadeSet".equals(h.getName())) {
                                    fixedGetter = true;
                                }
                            }
                        }
                        break;
                    }
                }
            }
        }
        int wsCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("get_wind_shield_cooldown".equals(ldc.cst)) {
                    wsCount++;
                    if (wsCount == 2) {
                        if (apply) ldc.cst = "is_floaty_scarf_wrapped_around_neck";
                        fixedKey = true;
                        changes++;
                    }
                } else if ("is_floaty_scarf_wrapped_around_neck".equals(ldc.cst)) {
                    fixedKey = true;
                }
            }
        }
        if (!fixedGetter || !fixedKey) {
            throw new IllegalStateException("DAPlayerAttachment anchor failed getter=" + fixedGetter + " key=" + fixedKey);
        }
        return changes;
    }

    // 10. DAEquipmentUtil.updateSkyjadeBehavior: flip IFEQ -> IFNE on speed.hasModifier(SPEED_BONUS.id())
    private static int patchDAEquipmentUtil(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "updateSkyjadeBehavior", "(Lnet/minecraft/world/entity/player/Player;Z)V");
        if (mn == null) throw new IllegalStateException("Missing DAEquipmentUtil.updateSkyjadeBehavior");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "SPEED_BONUS".equals(fi.name) && fi.getOpcode() == Opcodes.GETSTATIC) {
                AbstractInsnNode nx1 = nextReal(n);
                AbstractInsnNode nx2 = nextReal(nx1);
                AbstractInsnNode nx3 = nextReal(nx2);
                if (nx1 instanceof MethodInsnNode mi1 && "id".equals(mi1.name)
                        && nx2 instanceof MethodInsnNode mi2 && "hasModifier".equals(mi2.name)
                        && nx3 instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IFNE) return 0;
                    if (ji.getOpcode() == Opcodes.IFEQ) {
                        if (apply) ji.setOpcode(Opcodes.IFNE);
                        return 1;
                    }
                }
            }
        }
        throw new IllegalStateException("DAEquipmentUtil.updateSkyjadeBehavior anchor not found");
    }

    // 11. IncubatorBlock.getTicker: guard level.isClientSide() ? null : ...
    private static int patchIncubatorBlock(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "getTicker", null);
        if (mn == null) throw new IllegalStateException("Missing IncubatorBlock.getTicker");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "isClientSide".equals(mi.name)) {
                return 0;
            }
        }
        if (!apply) return 1;
        AbstractInsnNode first = mn.instructions.getFirst();
        LabelNode lServer = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lServer);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(first, ins);
        return 1;
    }

    // 12. MostDamageTargetGoal.tickAggro: flip IFGT lKeep -> IFLE lRemove (|| -> &&)
    private static int patchMostDamageTargetGoal(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tickAggro", "()V");
        if (mn == null) throw new IllegalStateException("Missing MostDamageTargetGoal.tickAggro");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DCMPG) {
                AbstractInsnNode jiNode = nextReal(n);
                if (jiNode instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IFLE) return 0;
                    if (ji.getOpcode() == Opcodes.IFGT) {
                        // Find canAttack(...); IFEQ lRemove
                        LabelNode lRemove = null;
                        AbstractInsnNode c = ji.getNext();
                        for (int i = 0; i < 12 && c != null; i++, c = c.getNext()) {
                            if (c instanceof MethodInsnNode mi && "canAttack".equals(mi.name)) {
                                AbstractInsnNode nx = nextReal(c);
                                if (nx instanceof JumpInsnNode eq && eq.getOpcode() == Opcodes.IFEQ) {
                                    lRemove = eq.label;
                                    break;
                                }
                            }
                        }
                        if (lRemove == null) throw new IllegalStateException("MostDamageTargetGoal lRemove not found");
                        if (apply) {
                            ji.setOpcode(Opcodes.IFLE);
                            ji.label = lRemove;
                        }
                        return 1;
                    }
                }
            }
        }
        throw new IllegalStateException("MostDamageTargetGoal.tickAggro anchor not found");
    }

    // 13. SunSpirit.isInvulnerableTo: check BYPASSES_INVULNERABILITY before isFrozen()
    private static int patchSunSpirit(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "isInvulnerableTo", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/damagesource/DamageSource;)Z");
        if (mn == null) throw new IllegalStateException("Missing SunSpirit.isInvulnerableTo");
        // Check if BYPASSES_INVULNERABILITY already precedes isFrozen()
        int frozenIdx = -1, bypassIdx = -1, idx = 0;
        AbstractInsnNode frozenCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (n instanceof MethodInsnNode mi && "isFrozen".equals(mi.name) && frozenIdx < 0) {
                frozenIdx = idx;
                frozenCall = n;
            }
            if (n instanceof FieldInsnNode fi && "BYPASSES_INVULNERABILITY".equals(fi.name) && bypassIdx < 0) {
                bypassIdx = idx;
            }
        }
        if (frozenCall == null || bypassIdx < 0) throw new IllegalStateException("SunSpirit anchors missing");
        if (bypassIdx < frozenIdx) return 0;
        if (!apply) return 1;
        // Insert right before ALOAD 0; INVOKEVIRTUAL isFrozen()
        AbstractInsnNode target = prevReal(frozenCall);
        if (target == null || target.getOpcode() != Opcodes.ALOAD) throw new IllegalStateException("SunSpirit ALOAD 0 missing before isFrozen");
        LabelNode lNotBypass = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/tags/DamageTypeTags", "BYPASSES_INVULNERABILITY",
                "Lnet/minecraft/tags/TagKey;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/damagesource/DamageSource", "is",
                "(Lnet/minecraft/tags/TagKey;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lNotBypass));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lNotBypass);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            cn.name,
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/world/damagesource/DamageSource"
        }, 0, new Object[0]));
        mn.instructions.insertBefore(target, ins);
        return 1;
    }

    // 14. LoreBookScreen.extractLabels: move clear/reset + null-check lastStack before createPages
    private static int patchLoreBookScreen(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "extractLabels", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (mn == null) throw new IllegalStateException("Missing LoreBookScreen.extractLabels");
        // Idempotency: check if lastStack null-check already appears before createPages
        int clearIdx = -1, createIdx = -1, idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (n instanceof MethodInsnNode mi && "clear".equals(mi.name) && "java/util/Map".equals(mi.owner) && clearIdx < 0) {
                clearIdx = idx;
            }
            if (n instanceof MethodInsnNode mi && "createPages".equals(mi.name) && createIdx < 0) {
                createIdx = idx;
            }
        }
        if (clearIdx < 0 || createIdx < 0) throw new IllegalStateException("LoreBookScreen anchors missing");
        if (clearIdx < createIdx) return 0;
        if (!apply) return 1;

        // Locate: astore 7 (itemStack) -> first `aload 7; invokevirtual isEmpty; ifne`
        AbstractInsnNode itemCheckStart = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 7) {
                itemCheckStart = nextReal(vi);
                break;
            }
        }
        // Locate trailing clear block starting at second `aload 7; invokevirtual isEmpty`
        AbstractInsnNode tailStart = null, tailEnd = null;
        int isEmptySeen = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "isEmpty".equals(mi.name) && "net/minecraft/world/item/ItemStack".equals(mi.owner)) {
                isEmptySeen++;
                if (isEmptySeen == 2) {
                    tailStart = prevReal(n); // aload 7
                }
            }
            if (tailStart != null && n instanceof FieldInsnNode fi && "currentPageNumber".equals(fi.name) && fi.getOpcode() == Opcodes.PUTFIELD) {
                tailEnd = n;
                break;
            }
        }
        if (itemCheckStart == null || tailStart == null || tailEnd == null) {
            throw new IllegalStateException("LoreBookScreen block anchors not found");
        }
        // Find jump target right after tailEnd (where previousButton.active = ... begins)
        AbstractInsnNode afterTail = nextReal(tailEnd);
        if (afterTail == null) throw new IllegalStateException("LoreBookScreen afterTail missing");

        // Replace trailing clear block instructions with NOPs (wait: keep frames valid -> jump around or remove carefully)
        // Safest: locate first `aload 0; getfield previousButton` right after tailEnd, remove nodes between tailStart..prev(afterTail),
        // and redirect any jumps pointing to tailStart to afterTail (Wait: frame at tailStart has 8 locals).
        // Even cleaner: keep the label/frame at tailStart and simply turn instructions [tailStart..tailEnd] into nothing?
        // Actually: remove all real insns [tailStart..tailEnd], leaving tailStart's preceding LabelNode+FrameNode pointing straight to afterTail!
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        AbstractInsnNode cur = tailStart;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            if (cur.getOpcode() >= 0) toRemove.add(cur);
            if (cur == tailEnd) break;
            cur = nxt;
        }
        for (AbstractInsnNode rem : toRemove) mn.instructions.remove(rem);

        // Build clean clear+reset block before itemCheckStart
        LabelNode lClear = new LabelNode();
        LabelNode lKeep = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lClear));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastStack", "Lnet/minecraft/world/item/ItemStack;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lClear));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lastStack", "Lnet/minecraft/world/item/ItemStack;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "is", "(Ljava/lang/Object;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lKeep));
        Object[] locals8 = new Object[]{
            cn.name,
            "net/minecraft/client/gui/GuiGraphicsExtractor",
            "net/minecraft/network/chat/Component",
            "net/minecraft/network/chat/Component",
            "net/minecraft/network/chat/Component",
            "net/minecraft/network/chat/Component",
            "net/minecraft/network/chat/Component",
            "net/minecraft/world/item/ItemStack"
        };
        ins.add(lClear);
        ins.add(new FrameNode(Opcodes.F_NEW, 8, locals8, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pages", "Ljava/util/Map;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentPageNumber", "I"));
        ins.add(lKeep);
        ins.add(new FrameNode(Opcodes.F_NEW, 8, locals8, 0, new Object[0]));
        mn.instructions.insertBefore(itemCheckStart, ins);

        // Collapse any adjacent FrameNodes (ignoring LabelNode/LineNumberNode) created by removing tailStart..tailEnd
        // and redirect lClear/lKeep? Wait: ensure any FrameNode at l274 has F_SAME (7 locals: 0..7? No: 8 locals, aload 7 is already live!).
        // Check `bci=135` (itemCheckStart): `aload 7` is live BEFORE our inserted block, so `lClear` needs F_APPEND(1, ItemStack) ONLY if
        // the preceding frame didn't already include local 7 — in original bytecode, `itemCheckStart` has NO frame before it, so F_APPEND(ItemStack) is exact!
        // Remove every FrameNode strictly after the FIRST FrameNode at each real instruction position:
        FrameNode activeFrame = null;
        AbstractInsnNode fnScan = mn.instructions.getFirst();
        while (fnScan != null) {
            AbstractInsnNode nxt = fnScan.getNext();
            if (fnScan.getOpcode() >= 0) {
                activeFrame = null;
            } else if (fnScan instanceof FrameNode fn) {
                if (activeFrame != null) {
                    mn.instructions.remove(fn);
                } else {
                    activeFrame = fn;
                }
            }
            fnScan = nxt;
        }
        // Also: make sure the single remaining FrameNode before afterTail matches locals 0..7 (no trailing dead frame at method end).
        // Remove any FrameNode with no real instruction after it:
        AbstractInsnNode endScan = mn.instructions.getLast();
        while (endScan != null && endScan.getOpcode() < 0) {
            AbstractInsnNode prev = endScan.getPrevious();
            if (endScan instanceof FrameNode) mn.instructions.remove(endScan);
            endScan = prev;
        }
        if (mn.localVariables != null) mn.localVariables.clear();
        return 1;
    }

    // 15. ColorBox.extractWidgetRenderState: | 0xFF000000 on decimal and 14737632 -> 0xFFE0E0E0
    private static int patchColorBox(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "extractWidgetRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (mn == null) throw new IllegalStateException("Missing ColorBox.extractWidgetRenderState");
        int changes = 0;
        boolean alreadyAlpha = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) {
                if (iv == 14737632) {
                    if (apply) ldc.cst = 0xFFE0E0E0;
                    changes++;
                } else if (iv == 0xFF000000 || iv == 0xFFE0E0E0) {
                    alreadyAlpha = true;
                }
            } else if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx instanceof MethodInsnNode mi && "setTextColor".equals(mi.name)) {
                    if (apply) {
                        mn.instructions.insert(vi, new InsnNode(Opcodes.IOR));
                        mn.instructions.insert(vi, new LdcInsnNode(0xFF000000));
                    }
                    changes++;
                } else if (nx instanceof LdcInsnNode ldc && Integer.valueOf(0xFF000000).equals(ldc.cst)) {
                    alreadyAlpha = true;
                }
            }
        }
        if (changes == 0 && alreadyAlpha) return 0;
        if (changes == 0) throw new IllegalStateException("ColorBox anchors not found");
        return changes;
    }

    // 16. SkyjadeAccessory.handleMiningSpeed: guard stack.getDamageValue() <= 0 -> return speed
    private static int patchSkyjadeAccessory(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "handleMiningSpeed", "(FLnet/minecraft/world/item/ItemStack;)F");
        if (mn == null) throw new IllegalStateException("Missing SkyjadeAccessory.handleMiningSpeed");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFGT) return 0;
        }
        if (!apply) return 1;
        AbstractInsnNode first = mn.instructions.getFirst();
        LabelNode lPos = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getDamageValue", "()I", false));
        ins.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        ins.add(new VarInsnNode(Opcodes.FLOAD, 0));
        ins.add(new InsnNode(Opcodes.FRETURN));
        ins.add(lPos);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(first, ins);
        return 1;
    }

    // 17. SunAltarUpdatePacket.execute: guard payload.timeScale() <= 0 -> return
    private static int patchSunAltarUpdatePacket(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "execute", null);
        if (mn == null) throw new IllegalStateException("Missing SunAltarUpdatePacket.execute");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFGT) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode mi && "timeScale".equals(mi.name)) return 0;
            }
        }
        if (!apply) return 1;
        AbstractInsnNode first = mn.instructions.getFirst();
        LabelNode lOk = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "timeScale", "()I", false));
        ins.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        ins.add(new InsnNode(Opcodes.RETURN));
        ins.add(lOk);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            cn.name,
            "net/neoforged/neoforge/network/handling/IPayloadContext"
        }, 0, new Object[0]));
        mn.instructions.insertBefore(first, ins);
        return 1;
    }

    // 18. nitrogen BossRoomTracker.lambda$trackPlayers$1: remove offline players + null-guard removal callback
    private static int patchBossRoomTracker(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$trackPlayers$1", "(Lnet/minecraft/world/entity/Mob;Ljava/util/UUID;)Z");
        if (mn == null) throw new IllegalStateException("Missing BossRoomTracker.lambda$trackPlayers$1");
        boolean flipped = false;
        boolean guarded = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getPlayerByUUID".equals(mi.name)) {
                AbstractInsnNode st = nextReal(n); // astore 3
                AbstractInsnNode ld = nextReal(st); // aload 3
                AbstractInsnNode j = nextReal(ld); // ifnull lFalse / ifnull lTrue
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode tgt = nextReal(ji.label);
                    if (tgt != null && tgt.getOpcode() == Opcodes.ICONST_1) {
                        flipped = true;
                    } else if (tgt != null && tgt.getOpcode() == Opcodes.ICONST_0) {
                        // Find ICONST_1 label right before `goto`
                        LabelNode lTrue = null;
                        for (AbstractInsnNode c = ji.getNext(); c != null; c = c.getNext()) {
                            if (c.getOpcode() == Opcodes.ICONST_1) {
                                AbstractInsnNode p = c.getPrevious();
                                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                                if (p instanceof LabelNode ln) {
                                    lTrue = ln;
                                    break;
                                }
                            }
                        }
                        if (lTrue == null) throw new IllegalStateException("BossRoomTracker lTrue not found");
                        if (apply) ji.label = lTrue;
                        flipped = true;
                    }
                }
            }
            if (n instanceof MethodInsnNode mi && "onDungeonPlayerRemoved".equals(mi.name)) {
                // Check if guarded by aload 3; ifnull before `aload 1; checkcast BossMob`
                AbstractInsnNode pLoadPlayer = prevReal(n); // aload 3
                AbstractInsnNode pCast = prevReal(pLoadPlayer); // checkcast BossMob
                AbstractInsnNode pLoadBoss = prevReal(pCast); // aload 1
                AbstractInsnNode pBefore = prevReal(pLoadBoss); // ifeq or ifnull
                if (pBefore instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    guarded = true;
                } else if (pBefore instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    if (apply) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        ins.add(new JumpInsnNode(Opcodes.IFNULL, ji.label));
                        mn.instructions.insertBefore(pLoadBoss, ins);
                    }
                    guarded = true;
                }
            }
        }
        if (!flipped || !guarded) throw new IllegalStateException("BossRoomTracker anchors failed flipped=" + flipped + " guarded=" + guarded);
        // Check idempotency carefully: re-check bytecode before modifying
        return 1;
    }

    // Separate idempotency-safe wrapper for BossRoomTracker
    private static int patchBossRoomTrackerSafe(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$trackPlayers$1", "(Lnet/minecraft/world/entity/Mob;Ljava/util/UUID;)Z");
        if (mn == null) throw new IllegalStateException("Missing BossRoomTracker.lambda$trackPlayers$1");
        int changes = 0;
        JumpInsnNode flipJi = null;
        LabelNode lTrue = null;
        AbstractInsnNode guardBefore = null;
        LabelNode guardTarget = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getPlayerByUUID".equals(mi.name)) {
                AbstractInsnNode st = nextReal(n);
                AbstractInsnNode ld = nextReal(st);
                AbstractInsnNode j = nextReal(ld);
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode tgt = nextReal(ji.label);
                    if (tgt != null && tgt.getOpcode() == Opcodes.ICONST_0) {
                        flipJi = ji;
                        for (AbstractInsnNode c = ji.getNext(); c != null; c = c.getNext()) {
                            if (c.getOpcode() == Opcodes.ICONST_1) {
                                AbstractInsnNode p = c.getPrevious();
                                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                                if (p instanceof LabelNode ln) {
                                    lTrue = ln;
                                    break;
                                }
                            }
                        }
                    } else if (tgt == null || tgt.getOpcode() != Opcodes.ICONST_1) {
                        throw new IllegalStateException("BossRoomTracker unexpected IFNULL target");
                    }
                }
            }
            if (n instanceof MethodInsnNode mi && "onDungeonPlayerRemoved".equals(mi.name)) {
                AbstractInsnNode pLoadPlayer = prevReal(n);
                AbstractInsnNode pCast = prevReal(pLoadPlayer);
                AbstractInsnNode pLoadBoss = prevReal(pCast);
                AbstractInsnNode pBefore = prevReal(pLoadBoss);
                if (pBefore instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    guardBefore = pLoadBoss;
                    guardTarget = ji.label;
                } else if (!(pBefore instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL)) {
                    throw new IllegalStateException("BossRoomTracker unexpected guard instruction");
                }
            }
        }
        if (flipJi != null) {
            if (lTrue == null) throw new IllegalStateException("BossRoomTracker lTrue missing");
            if (apply) flipJi.label = lTrue;
            changes++;
        }
        if (guardBefore != null) {
            if (apply) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, guardTarget));
                mn.instructions.insertBefore(guardBefore, ins);
            }
            changes++;
        }
        return changes;
    }

    // 19. nitrogen UserSavedData.<init>(Map): this.storedUsers = new HashMap<>(storedUsers)
    private static int patchUserSavedData(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "<init>", "(Ljava/util/Map;)V");
        if (mn == null) throw new IllegalStateException("Missing UserSavedData.<init>(Map)");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                return 0;
            }
        }
        FieldInsnNode put = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "storedUsers".equals(fi.name)) {
                put = fi;
                break;
            }
        }
        if (put == null) throw new IllegalStateException("UserSavedData PUTFIELD storedUsers missing");
        AbstractInsnNode load = prevReal(put);
        if (load == null || load.getOpcode() != Opcodes.ALOAD) throw new IllegalStateException("UserSavedData ALOAD missing");
        if (!apply) return 1;
        InsnList ins = new InsnList();
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(Ljava/util/Map;)V", false));
        mn.instructions.insertBefore(load, ins);
        mn.instructions.remove(load);
        return 1;
    }

    // 20. nitrogen UserData$Server.parseUserData:
    //     Optional.of -> Optional.ofNullable (3 calls), swap currentTier/highestPastTier args, NumberFormatException -> IllegalArgumentException
    private static int patchUserDataServer(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "parseUserData", null);
        if (mn == null) throw new IllegalStateException("Missing UserData$Server.parseUserData");
        int changes = 0;

        // 20a. Catch IllegalArgumentException instead of NumberFormatException + update handler stack map frames
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if ("java/lang/NumberFormatException".equals(tcb.type)) {
                if (apply) tcb.type = "java/lang/IllegalArgumentException";
                changes++;
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.stack != null) {
                for (int i = 0; i < fn.stack.size(); i++) {
                    if ("java/lang/NumberFormatException".equals(fn.stack.get(i))) {
                        if (apply) fn.stack.set(i, "java/lang/IllegalArgumentException");
                        changes++;
                    }
                }
            } else if (n instanceof MethodInsnNode mi && "java/lang/NumberFormatException".equals(mi.owner)) {
                if (apply) mi.owner = "java/lang/IllegalArgumentException";
                changes++;
            }
        }

        // 20b. Optional.of -> Optional.ofNullable (also track first 2 ALOAD vars before User.<init> to swap)
        List<MethodInsnNode> optCalls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner)
                    && "of".equals(mi.name) && "(Ljava/lang/Object;)Ljava/util/Optional;".equals(mi.desc)) {
                optCalls.add(mi);
            }
        }
        if (optCalls.size() == 3) {
            VarInsnNode v1 = (prevReal(optCalls.get(0)) instanceof VarInsnNode a) ? a : null;
            VarInsnNode v2 = (prevReal(optCalls.get(1)) instanceof VarInsnNode b) ? b : null;
            if (v1 == null || v2 == null) throw new IllegalStateException("UserData$Server tier ALOAD anchors missing");
            if (apply) {
                for (MethodInsnNode mi : optCalls) mi.name = "ofNullable";
                int tmp = v1.var;
                v1.var = v2.var;
                v2.var = tmp;
            }
            changes += 2;
        } else if (!optCalls.isEmpty()) {
            throw new IllegalStateException("UserData$Server unexpected Optional.of count=" + optCalls.size());
        }
        return changes;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = "apply".equals(args[0]);
        Path dir = Paths.get(args[1]);
        int need = 0;
        for (String rel : args[2].split(";")) {
            if (rel.isEmpty()) continue;
            Path p = dir.resolve(rel);
            ClassNode cn = readClass(Files.readAllBytes(p));
            int r;
            switch (cn.name) {
                case "com/aetherteam/aether/client/gui/screen/perks/MoaSkinsScreen" -> r = patchMoaSkinsScreen(cn, apply);
                case AERWHALE -> r = patchAerwhale(cn, apply);
                case AERWHALE_MIXIN -> r = patchAerwhaleMixin(cn, apply);
                case "com/aetherteam/aether/blockentity/IncubatorBlockEntity" -> r = patchIncubator(cn, apply);
                case "io/github/razordevs/deep_aether/world/feature/features/RainAercloudCloudFeature" -> r = patchRainAercloud(cn, apply);
                case "io/github/razordevs/deep_aether/init/DAFluids" -> r = patchDAFluids(cn, apply);
                case "io/github/razordevs/deep_aether/item/misc/SkyrootPoisonBucketWrapper" -> r = patchSkyrootPoisonBucketWrapper(cn, apply);
                case "com/aetherteam/aether/Aether$1" -> r = patchAetherTreasureChestHandler(cn, apply);
                case "io/github/razordevs/deep_aether/networking/attachment/DAPlayerAttachment" -> r = patchDAPlayerAttachment(cn, apply);
                case "io/github/razordevs/deep_aether/item/gear/DAEquipmentUtil" -> r = patchDAEquipmentUtil(cn, apply);
                case "com/aetherteam/aether/block/utility/IncubatorBlock" -> r = patchIncubatorBlock(cn, apply);
                case "com/aetherteam/aether/entity/ai/goal/MostDamageTargetGoal" -> r = patchMostDamageTargetGoal(cn, apply);
                case "com/aetherteam/aether/entity/monster/dungeon/boss/SunSpirit" -> r = patchSunSpirit(cn, apply);
                case "com/aetherteam/aether/client/gui/screen/inventory/LoreBookScreen" -> r = patchLoreBookScreen(cn, apply);
                case "com/aetherteam/aether/client/gui/component/customization/ColorBox" -> r = patchColorBox(cn, apply);
                case "io/github/razordevs/deep_aether/item/gear/skyjade/SkyjadeAccessory" -> r = patchSkyjadeAccessory(cn, apply);
                case "com/aetherteam/aether/network/packet/serverbound/SunAltarUpdatePacket" -> r = patchSunAltarUpdatePacket(cn, apply);
                case "com/aetherteam/nitrogen/entity/BossRoomTracker" -> r = patchBossRoomTrackerSafe(cn, apply);
                case "com/aetherteam/nitrogen/api/users/UserSavedData" -> r = patchUserSavedData(cn, apply);
                case "com/aetherteam/nitrogen/api/users/UserData$Server" -> r = patchUserDataServer(cn, apply);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            }
            if (r > 0) {
                need++;
                if (apply) {
                    Files.write(p, writeAndVerify(cn));
                    System.out.println("PATCHED " + cn.name);
                } else {
                    System.out.println("PENDING " + cn.name);
                }
            }
        }
        System.out.println("SUMMARY need=" + need + " mode=" + args[0]);
        if (!apply && need > 0) System.exit(1);
    }
}
"""


def rewrite_nested_zip_det(raw_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        infos = zin.infolist()
        seen: set[str] = set()
        for info in infos:
            if info.filename in seen:
                continue
            seen.add(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            data = replacements.get(info.filename, zin.read(info.filename))
            zout.writestr(zi, data)
    out = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as check:
        if check.testzip() is not None:
            raise RuntimeError("Corrupted rewritten nested JiJ")
    return out


def run_patcher(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for tc in TARGET_CLASSES:
            if tc not in names:
                print(f"ERROR: missing {tc} in {jar_path}", file=sys.stderr)
                return 2
        if BLOCKS_ATLAS_ENTRY not in names:
            print(f"ERROR: missing {BLOCKS_ATLAS_ENTRY} in {jar_path}", file=sys.stderr)
            return 2
        if NITROGEN_JIJ not in names:
            print(f"ERROR: missing {NITROGEN_JIJ} in {jar_path}", file=sys.stderr)
            return 2

        atlas_raw = z.read(BLOCKS_ATLAS_ENTRY)
        atlas_changed = (b"gui/slots" in atlas_raw) or (atlas_raw != EMPTY_ATLAS_BYTES and b'"sources": []' not in atlas_raw)
        nit_raw = z.read(NITROGEN_JIJ)

        javac, java = find_java_tools()
        cp = find_asm_classpath()
        with tempfile.TemporaryDirectory(prefix="s21_ae_") as td:
            td_path = Path(td)
            cls_dir = td_path / "cls"
            cls_dir.mkdir()
            orig_bytes: dict[str, bytes] = {}
            for tc in TARGET_CLASSES:
                data = z.read(tc)
                orig_bytes[tc] = data
                dst = cls_dir / tc
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)

            orig_nit: dict[str, bytes] = {}
            with zipfile.ZipFile(io.BytesIO(nit_raw), "r") as nz:
                nnames = set(nz.namelist())
                for nc in NITROGEN_CLASSES:
                    if nc not in nnames:
                        print(f"ERROR: missing {nc} in {NITROGEN_JIJ}", file=sys.stderr)
                        return 2
                    data = nz.read(nc)
                    orig_nit[nc] = data
                    dst = cls_dir / nc
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(data)

            src = td_path / "PatchS21Aether.java"
            src.write_text(JAVA_HELPER, encoding="utf-8")
            c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
            if c_res.returncode != 0:
                print(c_res.stderr, file=sys.stderr)
                return 2

            all_cls = TARGET_CLASSES + NITROGEN_CLASSES
            mode = "apply" if apply else "check"
            r_res = subprocess.run(
                [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchS21Aether", mode, str(cls_dir), ";".join(all_cls)],
                capture_output=True,
                text=True,
            )
            if r_res.stdout.strip():
                print(r_res.stdout.strip())
            if r_res.stderr.strip():
                print(r_res.stderr.strip(), file=sys.stderr)
            cls_rc = r_res.returncode

            if not apply:
                if atlas_changed:
                    print("PENDING " + BLOCKS_ATLAS_ENTRY)
                return 1 if (atlas_changed or cls_rc != 0) else 0

            if cls_rc != 0:
                return cls_rc

            replacements: dict[str, bytes] = {}
            if atlas_changed:
                replacements[BLOCKS_ATLAS_ENTRY] = EMPTY_ATLAS_BYTES
            for tc in TARGET_CLASSES:
                new_b = (cls_dir / tc).read_bytes()
                if new_b != orig_bytes[tc]:
                    replacements[tc] = new_b
            nit_repl: dict[str, bytes] = {}
            for nc in NITROGEN_CLASSES:
                new_b = (cls_dir / nc).read_bytes()
                if new_b != orig_nit[nc]:
                    nit_repl[nc] = new_b
            if nit_repl:
                replacements[NITROGEN_JIJ] = rewrite_nested_zip_det(nit_raw, nit_repl)

    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"WROTE {len(replacements)} entries -> {jar_path}")
    return 0


def check_jar_health(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with zipfile.ZipFile(z.open(n), "r") as jz:
                    if jz.testzip() is not None:
                        bad_jij.append(n)
    return tz, dups, bad_jij


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s21_ae_st_") as td:
        td_path = Path(td)
        neg_jar = td_path / "neg.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg_jar, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        neg_rc = run_patcher(neg_jar, apply=False)
        neg_ok = (neg_rc == 2)

        a_jar = td_path / "a.jar"
        b_jar = td_path / "b.jar"
        shutil.copy2(jar_path, a_jar)
        shutil.copy2(jar_path, b_jar)
        rc1 = run_patcher(a_jar, apply=True)
        sha1 = sha256_file(a_jar)
        rc2 = run_patcher(a_jar, apply=True)
        sha2 = sha256_file(a_jar)
        chk = run_patcher(a_jar, apply=False)
        rc3 = run_patcher(b_jar, apply=True)
        sha3 = sha256_file(b_jar)
        tz, dups, bad_jij = check_jar_health(a_jar)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and sha1 == sha2)
        det = (rc3 == 0 and sha1 == sha3)
        ok = idem and det and neg_ok and tz is None and dups == 0 and not bad_jij
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_patcher(args.jar, apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
