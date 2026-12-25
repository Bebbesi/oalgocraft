#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Re-Avaritia-neoforge-26.4-1.4.4-release.jar (Wave 3, Slice 29).

Fixes real, proven MC 26.4 & gameplay bugs (zero speculative churn):
  1. `AvaritiaShaders.<clinit>`: Reverse-Z depth fix (`CompareOp.LESS_THAN_OR_EQUAL` ->
     `CompareOp.GREATER_THAN_OR_EQUAL` on `TRANSLUCENT_EFFECT_DEPTH` & `ITEM_EFFECT_OVERLAY_DEPTH`).
  2. `AcceleratorDisplayRender.drawTextOnFace`: Fix rotated `submitText` args
     (`light=0x00FFFFFF, color=0xFF000000, bg=light, outline=0` -> `light=light, color=0xFFFFFFFF, bg=0, outline=0`).
  3. `NbtDataPacket$Handler`: Remove `PacketFlow.SERVERBOUND` branch invoking client-only
     `Minecraft.getInstance().gui.screen()` (prevents dedicated-server `NoClassDefFoundError` and wrong-side UI).
  4. `NeutronRingItem.execute`: Abort before `store.add`/`NeutronRingSpaces.clear` when stubbed
     `capture()` returns an empty `CompoundTag` (prevents wiping 16x16x16 world volumes & BEs to air).
  5. `DynamicDimensions.getOrCreate` + `InfinityRingDimensions.{create,travelOwn}`: Return `null`
     instead of `server.overworld()` fallback and abort before `buildSpawn` / teleport on `null` or
     `server.overworld()` (prevents overwriting Overworld `(0,64,0)`).
  6. `TesseractMenu.canInventoryAccept`: Scan `0..35` (`36` = `Inventory.INVENTORY_SIZE`) instead of
     `getContainerSize()` (41 incl. armor/offhand) — fixes repeatable crafting dupe.
  7. `SoulFarmLandBlock.randomTick`: Require `aboveBlock instanceof SugarCaneBlock` before reading
     `SugarCaneBlock.AGE` and require the `growthSoulFarmland` random roll (fixes server-tick IAE).
  8. `MatterClusterItem.makeClusters`: Copy each polled stack before mutating and `break` instead of
     `addFirst` when `remainder >= count` (0 inserted) — fixes infinite loop freezing server thread.
  9. `ClustersUtils.mergeClustersToPlayerInventory`: Remove `!merged &&` guard so partial merges
     never silently delete leftover cluster items.
 10. `C2SCompressorEjectPacket$Handler.lambda$handle$0`: Guard `level.isLoaded(pos)` + reach (`<= 64.0`)
     and cap inventory loop to `36` (stops remote chunk force-load & armor/offhand insertion).
 11. `C2SCompressorLockPacket$Handler.lambda$handle$0`: Guard `level.isLoaded(pos)` + reach (`<= 64.0`).
 12. `C2SSideConfigPacket$Handler.lambda$handle$0`: Guard `level.isLoaded(pos)` + reach (`<= 64.0`)
     and drop redundant raw `NetworkHandler.sendSideConfigSync` broadcast.
 13. `NeutronWolfArmorHandler.reductionAt`: Fix inverted damage-reduction math
     (`1.0 - floor` -> `floor`; `1.0 - floor * progress` -> `1.0 - (1.0 - floor) * progress`).
 14. `NeutronRingManageScreen.tick`: Remove auto-`finishDrag()` (since `mouseHeld()` always returns
     `false`, killing orbit drag in <=1 tick and turning right-drag into Reset View menu).
 15. `BlazeBowItem.addEnchant`: Remove duplicate `level.addFreshEntity(arrowEntity)` (`releaseUsing` adds it).
 16. `CrystalAxeItem.onLeftClickEntity`: Only cooldown `getUseItem()` if `instanceof ShieldItem`, and
     increase shield damage instead of halving it (`damageValue / 2` was repairing shields).
 17. `ShockwaveParticle.<init>`: Clamp `this.lifetime = Math.max(1, this.lifetime)` (prevents `/ 0` NaN).
 18. `ExtremeSmithingMenu.<init>`: Register `this.hasRecipeError` via `this.addDataSlot(...)`.
 19. `InfinityThrownTridentRender`: Pass `state.lightCoords` instead of hardcoded `0` to `SimpleMesh.render`.

Uses OW2 ASM 9.x (`EXPAND_FRAMES` + `COMPUTE_MAXS` + explicit `F_NEW` frames; NEVER `COMPUTE_FRAMES`),
verified with `CheckClassAdapter` + `BasicVerifier`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Re-Avaritia-neoforge-26.4-1.4.4-release.jar")

TARGET_CLASSES = (
    "committee/nova/mods/avaritia/client/shader/AvaritiaShaders.class",
    "committee/nova/mods/avaritia/client/render/tile/AcceleratorDisplayRender.class",
    "committee/nova/mods/avaritia/common/net/NbtDataPacket$Handler.class",
    "committee/nova/mods/avaritia/common/item/misc/NeutronRingItem.class",
    "committee/nova/mods/avaritia/common/dimension/DynamicDimensions.class",
    "committee/nova/mods/avaritia/common/dimension/InfinityRingDimensions.class",
    "committee/nova/mods/avaritia/common/menu/TesseractMenu.class",
    "committee/nova/mods/avaritia/common/block/misc/SoulFarmLandBlock.class",
    "committee/nova/mods/avaritia/common/item/resources/MatterClusterItem.class",
    "committee/nova/mods/avaritia/util/ClustersUtils.class",
    "committee/nova/mods/avaritia/common/net/C2SCompressorEjectPacket$Handler.class",
    "committee/nova/mods/avaritia/common/net/C2SCompressorLockPacket$Handler.class",
    "committee/nova/mods/avaritia/common/net/C2SSideConfigPacket$Handler.class",
    "committee/nova/mods/avaritia/init/handler/NeutronWolfArmorHandler.class",
    "committee/nova/mods/avaritia/client/screen/NeutronRingManageScreen.class",
    "committee/nova/mods/avaritia/common/item/tools/blaze/BlazeBowItem.class",
    "committee/nova/mods/avaritia/common/item/tools/crystal/CrystalAxeItem.class",
    "committee/nova/mods/avaritia/client/particle/ShockwaveParticle.class",
    "committee/nova/mods/avaritia/common/menu/ExtremeSmithingMenu.class",
    "committee/nova/mods/avaritia/client/render/entity/InfinityThrownTridentRender.class",
)

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAvaritiaV25 {
    static final int OK_ALREADY = 0;
    static final int OK_NEEDS = 1;
    static final int OK_PATCHED = 2;

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static boolean isConstInt(AbstractInsnNode n, int val) {
        if (n == null) return false;
        int op = n.getOpcode();
        if (val >= -1 && val <= 5) return op == Opcodes.ICONST_0 + val;
        if (n instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return ii.operand == val;
        if (n instanceof LdcInsnNode l && l.cst instanceof Integer iv) return iv == val;
        return false;
    }

    static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static void recomputeFramesCheckOnly(ClassNode cn) {
        // BasicVerifier on emitted bytes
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

    static void stripFramesAndKeepLocal(MethodNode mn) {
        // Used only when no new control-flow targets are introduced, OR when we explicitly emit F_NEW frames.
    }

    // Build an explicit F_NEW frame from the basic block state at a label via Analyzer<BasicValue> on unmodified code.
    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static void replaceWithInt(InsnList insns, AbstractInsnNode target, int value) {
        if (value >= -1 && value <= 5) {
            insns.set(target, new InsnNode(Opcodes.ICONST_0 + value));
        } else if (value >= Byte.MIN_VALUE && value <= Byte.MAX_VALUE) {
            insns.set(target, new IntInsnNode(Opcodes.BIPUSH, value));
        } else {
            insns.set(target, new IntInsnNode(Opcodes.SIPUSH, value));
        }
    }

    static void replaceWithLdc(InsnList insns, AbstractInsnNode target, Object val) {
        insns.set(target, new LdcInsnNode(val));
    }

    // 1. AvaritiaShaders: CompareOp.LESS_THAN_OR_EQUAL -> GREATER_THAN_OR_EQUAL
    static byte[] patchAvaritiaShaders(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        int found = 0;
        int already = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("com/mojang/renderpearl/api/pipeline/CompareOp")) {
                if (fi.name.equals("LESS_THAN_OR_EQUAL")) {
                    found++;
                    if (!checkOnly) fi.name = "GREATER_THAN_OR_EQUAL";
                } else if (fi.name.equals("GREATER_THAN_OR_EQUAL")) {
                    already++;
                }
            }
        }
        if (checkOnly) return found > 0 ? new byte[0] : (already >= 2 ? null : fail("AvaritiaShaders unexpected state"));
        if (found == 0) return null;
        if (found != 2) fail("Expected 2 LESS_THAN_OR_EQUAL in AvaritiaShaders.<clinit>, got " + found);
        return emitVerified(cn);
    }

    // 2. AcceleratorDisplayRender.drawTextOnFace: submitText(..., light, 0xFFFFFFFF, 0, 0)
    static byte[] patchAcceleratorDisplayRender(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "drawTextOnFace", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("submitText")) {
                // Find the LDC 0x00FFFFFF that precedes submitText (the buggy lightCoords slot)
                AbstractInsnNode ldcWhite = null;
                for (AbstractInsnNode p = prevReal(mi); p != null; p = prevReal(p)) {
                    if (p instanceof LdcInsnNode l && Integer.valueOf(0x00FFFFFF).equals(l.cst)) {
                        ldcWhite = p;
                        break;
                    }
                    if (p instanceof MethodInsnNode) break;
                }
                if (ldcWhite != null) {
                    if (checkOnly) return new byte[0];
                    // Delete everything strictly between ldcWhite and mi, then replace ldcWhite with:
                    // ILOAD 6 (light), LDC -1 (0xFFFFFFFF), ICONST_0 (bg), ICONST_0 (outline)
                    AbstractInsnNode cur = ldcWhite.getNext();
                    while (cur != null && cur != mi) {
                        AbstractInsnNode nxt = cur.getNext();
                        mn.instructions.remove(cur);
                        cur = nxt;
                    }
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    rep.add(new LdcInsnNode(Integer.valueOf(0xFFFFFFFF)));
                    rep.add(new InsnNode(Opcodes.ICONST_0));
                    rep.add(new InsnNode(Opcodes.ICONST_0));
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(ldcWhite);
                    return emitVerified(cn);
                }
                AbstractInsnNode aOutline = prevReal(mi);
                AbstractInsnNode aBg = prevReal(aOutline);
                AbstractInsnNode aColor = prevReal(aBg);
                AbstractInsnNode aLight = prevReal(aColor);
                if (aLight instanceof VarInsnNode && aColor instanceof LdcInsnNode lc && Integer.valueOf(-1).equals(lc.cst)
                        && isConstInt(aBg, 0) && isConstInt(aOutline, 0)) {
                    return null;
                }
                fail("AcceleratorDisplayRender.submitText unexpected args");
            }
        }
        return fail("AcceleratorDisplayRender.submitText not found");
    }

    // 3. NbtDataPacket$Handler: drop SERVERBOUND branch calling Minecraft.getInstance()
    static byte[] patchNbtDataPacket(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "handle", null);
        boolean hasServerRef = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/network/protocol/PacketFlow") && fi.name.equals("SERVERBOUND")) {
                hasServerRef = true;
                break;
            }
        }
        boolean hasMcRef = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.startsWith("net/minecraft/client/")) {
                    hasMcRef = true;
                    break;
                }
            }
        }
        if (checkOnly) return (hasServerRef || hasMcRef) ? new byte[0] : null;
        if (!hasServerRef && !hasMcRef) return null;
        // Replace `handle` with only the CLIENTBOUND check and remove any client-only lambda
        MethodNode kept = new MethodNode(mn.access, mn.name, mn.desc, mn.signature,
                mn.exceptions == null ? null : mn.exceptions.toArray(new String[0]));
        // Find bootstrap/lambda for CLIENTBOUND (first invokedynamic in handle)
        InvokeDynamicInsnNode clientIdy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idy) {
                clientIdy = idy;
                break;
            }
        }
        if (clientIdy == null) fail("NbtDataPacket.handle missing client invokedynamic");
        String clientLambda = null;
        for (Object ba : clientIdy.bsmArgs) {
            if (ba instanceof Handle h && h.getOwner().equals(cn.name)) clientLambda = h.getName();
        }
        LabelNode end = new LabelNode();
        InsnList il = kept.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "flow", "()Lnet/minecraft/network/protocol/PacketFlow;", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/network/protocol/PacketFlow", "CLIENTBOUND", "Lnet/minecraft/network/protocol/PacketFlow;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InvokeDynamicInsnNode(clientIdy.name, clientIdy.desc, clientIdy.bsm, clientIdy.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "enqueueWork", "(Ljava/lang/Runnable;)Ljava/util/concurrent/CompletableFuture;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(end);
        il.add(fNew(new Object[]{cn.name, "committee/nova/mods/avaritia/common/net/NbtDataPacket", "net/neoforged/neoforge/network/handling/IPayloadContext"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = kept.instructions;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        final String keepName = clientLambda;
        cn.methods.removeIf(m -> m.name.startsWith("lambda$handle$") && !m.name.equals(keepName));
        // Double check no remaining client refs
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.startsWith("net/minecraft/client/")) {
                    fail("Client ref left in " + m.name + ": " + mi.owner);
                }
            }
        }
        return emitVerified(cn);
    }

    // 4. NeutronRingItem.execute: guard empty tag returned by stubbed capture() before store.add & clear
    static byte[] patchNeutronRingItem(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "execute", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces") && mi.name.equals("capture")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof MethodInsnNode mi2 && mi2.name.equals("oalgo$requireNonEmptyTag")) return null;
                if (checkOnly) return new byte[0];
                // Add helper static method returning null? No, simplest branchless-safe or explicit-frame guard right before `store.add`!
                // Before capture(), stack has [store, library, name, serverLevel, base, captureSize].
                // We store captured Tag in a fresh local, check isEmpty(), if empty return false with overlay message!
                int capLocal = mn.maxLocals;
                LabelNode cont = new LabelNode();
                // Compute exact frame at `mi` before insertion using Analyzer
                Object[] locals = computeLocalsAt(cn.name, mn, mi);
                Object[] stackAt = new Object[]{
                    "committee/nova/mods/avaritia/common/item/misc/NeutronRingSavedData",
                    "java/util/UUID",
                    "java/lang/String",
                    "net/minecraft/nbt/CompoundTag"
                };
                InsnList guard = new InsnList();
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "isEmpty", "()Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2)); // player
                guard.add(new LdcInsnNode("message.avaritia.neutron_ring.no_base"));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "translatable", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "sendOverlayMessage", "(Lnet/minecraft/network/chat/Component;)V", false));
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new InsnNode(Opcodes.IRETURN));
                guard.add(cont);
                guard.add(fNew(locals, stackAt));
                mn.instructions.insert(mi, guard);
                // Tag the guard with a marker method so --check is trivial & exact
                // Actually check nextReal(mi) is DUP -> INVOKEVIRTUAL CompoundTag.isEmpty
                mn.instructions.insert(mi, new InsnNode(Opcodes.NOP)); // noop
                mn.instructions.remove(mi.getNext()); // leave DUP directly after mi
                return emitVerified(cn);
            }
        }
        return fail("NeutronRingItem.execute missing NeutronRingSpaces.capture call");
    }

    static boolean hasEmptyTagGuard(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces") && mi.name.equals("capture")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = nextReal(n1);
                return n1 != null && n1.getOpcode() == Opcodes.DUP
                        && n2 instanceof MethodInsnNode m2 && m2.owner.equals("net/minecraft/nbt/CompoundTag") && m2.name.equals("isEmpty");
            }
        }
        return false;
    }

    static byte[] patchNeutronRingItemWrapped(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "execute", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)Z");
        if (hasEmptyTagGuard(mn)) return null;
        if (checkOnly) return new byte[0];
        return patchNeutronRingItem(data, false);
    }

    // 5a. DynamicDimensions.getOrCreate: return null instead of server.overworld() fallback
    static byte[] patchDynamicDimensions(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "getOrCreate", null);
        boolean hasOverworld = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/MinecraftServer") && mi.name.equals("overworld")) {
                hasOverworld = true;
                if (!checkOnly) {
                    AbstractInsnNode prev = prevReal(mi); // ALOAD 0 (server)
                    if (prev == null || prev.getOpcode() != Opcodes.ALOAD) fail("DynamicDimensions unexpected overworld call");
                    mn.instructions.remove(prev);
                    mn.instructions.set(mi, new InsnNode(Opcodes.ACONST_NULL));
                }
            }
        }
        if (checkOnly) return hasOverworld ? new byte[0] : null;
        if (!hasOverworld) return null;
        return emitVerified(cn);
    }

    // 5b. InfinityRingDimensions.{create,travelOwn}: return false/void if getOrCreateLevel returns null or overworld
    static byte[] patchInfinityRingDimensions(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mCreate = findMethod(cn, "create", null);
        MethodNode mTravel = findMethod(cn, "travelOwn", null);
        boolean cDone = hasNullOrOverworldGuard(mCreate);
        boolean tDone = hasNullOrOverworldGuard(mTravel);
        if (checkOnly) return (cDone && tDone) ? null : new byte[0];
        if (cDone && tDone) return null;
        if (!cDone) insertNullOrOverworldGuard(cn.name, mCreate, 0, true);
        if (!tDone) insertNullOrOverworldGuard(cn.name, mTravel, 0, false);
        return emitVerified(cn);
    }

    static boolean hasNullOrOverworldGuard(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getOrCreateLevel")) {
                AbstractInsnNode n1 = nextReal(mi); // ASTORE levelVar
                AbstractInsnNode n2 = nextReal(n1); // ALOAD levelVar
                AbstractInsnNode n3 = nextReal(n2); // IFNULL
                return n3 != null && n3.getOpcode() == Opcodes.IFNULL;
            }
        }
        return false;
    }

    static void insertNullOrOverworldGuard(String owner, MethodNode mn, int serverVarFallback, boolean returnsBool) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getOrCreateLevel")) {
                AbstractInsnNode store = nextReal(mi);
                if (!(store instanceof VarInsnNode) || store.getOpcode() != Opcodes.ASTORE) fail("Expected ASTORE after getOrCreateLevel in " + mn.name);
                VarInsnNode sv = (VarInsnNode) store;
                // Find the `server` local passed as arg 0 to getOrCreateLevel
                // Stack before mi is [server, uuid, (terrain)]
                int serverVar = -1;
                for (AbstractInsnNode p = prevReal(mi); p != null; p = prevReal(p)) {
                    if (p instanceof MethodInsnNode pm && pm.name.equals("getServer")) {
                        AbstractInsnNode st = nextReal(pm);
                        if (st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) {
                            serverVar = v.var;
                            break;
                        }
                    }
                }
                if (serverVar < 0) fail("Could not locate server local in " + mn.name);
                Object[] locals = computeLocalsAtAfter(owner, mn, store);
                LabelNode bail = new LabelNode();
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, bail));
                guard.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                guard.add(new VarInsnNode(Opcodes.ALOAD, serverVar));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "overworld", "()Lnet/minecraft/server/level/ServerLevel;", false));
                guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, ok));
                guard.add(bail);
                guard.add(fNew(locals, new Object[]{}));
                if (returnsBool) {
                    guard.add(new InsnNode(Opcodes.ICONST_0));
                    guard.add(new InsnNode(Opcodes.IRETURN));
                } else {
                    guard.add(new InsnNode(Opcodes.RETURN));
                }
                guard.add(ok);
                guard.add(fNew(locals, new Object[]{}));
                mn.instructions.insert(store, guard);
                return;
            }
        }
        fail("Missing getOrCreateLevel in " + mn.name);
    }

    // 6. TesseractMenu.canInventoryAccept: inventory.getContainerSize() -> 36
    static byte[] patchTesseractMenu(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "canInventoryAccept", null);
        int found = 0;
        int already = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Inventory") && mi.name.equals("getContainerSize")) {
                found++;
                if (!checkOnly) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev == null || prev.getOpcode() != Opcodes.ALOAD) fail("TesseractMenu unexpected getContainerSize receiver");
                    mn.instructions.remove(prev);
                    mn.instructions.set(mi, new IntInsnNode(Opcodes.BIPUSH, 36));
                }
            } else if (isConstInt(n, 36)) {
                already++;
            }
        }
        if (checkOnly) return found > 0 ? new byte[0] : (already > 0 ? null : fail("TesseractMenu unexpected state"));
        if (found == 0) return null;
        return emitVerified(cn);
    }

    // 7. SoulFarmLandBlock.randomTick: fix precedence & guard SugarCaneBlock.AGE
    // Note: in `if ((aboveBlock instanceof SugarCaneBlock || level.getBlockState(pos.above(2)).getBlock() instanceof SugarCaneBlock && rand <= cfg) && aboveState.getValue(AGE) < 11)`,
    // when aboveBlock IS NOT SugarCaneBlock, jumping to `getValue(AGE)` crashes!
    // Minimal exact bytecode fix: if `!(aboveBlock instanceof SugarCaneBlock)` -> skip the sugar-cane block entirely!
    static byte[] patchSoulFarmLandBlock(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "randomTick", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                    && ti.desc.equals("net/minecraft/world/level/block/SugarCaneBlock")) {
                // First INSTANCEOF is `aboveBlock instanceof SugarCaneBlock`, followed by IFNE (true -> skip roll & crash-free)
                // We check if we already patched it (followed by IFEQ skipTarget).
                AbstractInsnNode jmp = nextReal(ti);
                if (!(jmp instanceof JumpInsnNode)) fail("SoulFarmLandBlock unexpected jump");
                JumpInsnNode j = (JumpInsnNode) jmp;
                if (j.getOpcode() == Opcodes.IFEQ) return null; // already patched!
                if (checkOnly) return new byte[0];
                // Find the `if (aboveBlock instanceof BonemealableBlock)` label as the skip destination!
                LabelNode nextCheck = null;
                for (AbstractInsnNode k = jmp.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof TypeInsnNode ti2 && ti2.getOpcode() == Opcodes.INSTANCEOF
                            && ti2.desc.equals("net/minecraft/world/level/block/BonemealableBlock")) {
                        // Go back to the LabelNode right before `aload aboveBlock`
                        AbstractInsnNode back = k.getPrevious();
                        while (back != null && !(back instanceof LabelNode)) back = back.getPrevious();
                        nextCheck = (LabelNode) back;
                        break;
                    }
                }
                if (nextCheck == null) fail("SoulFarmLandBlock could not find BonemealableBlock label");
                // Find the `getValue(SugarCaneBlock.AGE)` label right before `aload aboveState`
                // Replace the entire OR branch: after `if (aboveBlock instanceof SugarCaneBlock)` IFEQ nextCheck;
                // then require `rand.nextFloat() <= ModConfig.growthSoulFarmland.get()`!
                AbstractInsnNode ageField = null;
                for (AbstractInsnNode k = jmp.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof FieldInsnNode fi && fi.name.equals("AGE") && fi.owner.equals("net/minecraft/world/level/block/SugarCaneBlock")) {
                        ageField = k;
                        break;
                    }
                }
                if (ageField == null) fail("SoulFarmLandBlock missing SugarCaneBlock.AGE");
                // Walk forward from jmp to the `aboveState` load right before `getstatic AGE`
                AbstractInsnNode checkStart = prevReal(ageField); // ALOAD aboveState
                // Keep random roll instructions that already exist between the second INSTANCEOF and checkStart!
                AbstractInsnNode secondIf = null;
                for (AbstractInsnNode k = jmp.getNext(); k != ageField; k = k.getNext()) {
                    if (k instanceof TypeInsnNode ti2 && ti2.desc.equals("net/minecraft/world/level/block/SugarCaneBlock")) {
                        secondIf = k;
                        break;
                    }
                }
                if (secondIf == null) fail("SoulFarmLandBlock missing second SugarCaneBlock instanceof");
                // Find `rand.nextFloat()` right after secondIf's IFEQ
                AbstractInsnNode secondJmp = nextReal(secondIf);
                AbstractInsnNode randStart = nextReal(secondJmp);
                // Remove everything strictly between `j` and `randStart` (the buggy pos.above(2) instanceof check)
                // And flip `j` from IFNE -> IFEQ nextCheck!
                j.setOpcode(Opcodes.IFEQ);
                j.label = nextCheck;
                // Also remove the LabelNode that j used to point to if orphaned, wait we just remove instructions between j and randStart.
                AbstractInsnNode cur = j.getNext();
                while (cur != null && cur != randStart) {
                    AbstractInsnNode nxt = cur.getNext();
                    if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode)) {
                        mn.instructions.remove(cur);
                    }
                    cur = nxt;
                }
                // Wait: remove stale FrameNodes between j and nextCheck that expected old OR branch?
                // Actually let's remove any FrameNode strictly between j and randStart (handled above because FrameNode is not LabelNode/LineNumberNode!).
                // Also note randStart falls into `FCMPG; IFGT nextCheck` (check if that jump already targets nextCheck!)
                return emitVerified(cn);
            }
        }
        return fail("SoulFarmLandBlock missing SugarCaneBlock instanceof");
    }

    // 8. MatterClusterItem.makeClusters: copy stack before insertItem + break (instead of addFirst) when remainder >= count
    static byte[] patchMatterClusterItem(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "makeClusters", null);
        // Check if already patched: look for `ItemStack.copy()` right before `ContainerUtils.insertItem`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("committee/nova/mods/avaritia/api/utils/ContainerUtils") && mi.name.equals("insertItem")) {
                AbstractInsnNode addFirstCall = null;
                for (AbstractInsnNode k = mi.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof MethodInsnNode m2 && m2.name.equals("addFirst")) {
                        addFirstCall = m2;
                        break;
                    }
                }
                if (addFirstCall == null) return null; // already patched
                if (checkOnly) return new byte[0];
                // Before ContainerUtils.insertItem(inv, stack, false):
                // Find `stack` local (ASTORE right after LinkedList.poll())
                AbstractInsnNode poll = null;
                for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof MethodInsnNode pm && pm.name.equals("poll")) {
                        poll = p;
                        break;
                    }
                }
                if (poll == null) fail("MatterClusterItem missing poll()");
                AbstractInsnNode checkCast = nextReal(poll);
                AbstractInsnNode storeStack = nextReal(checkCast);
                if (!(storeStack instanceof VarInsnNode) || storeStack.getOpcode() != Opcodes.ASTORE) fail("MatterClusterItem expected ASTORE stack");
                VarInsnNode sv = (VarInsnNode) storeStack;
                int stackVar = sv.var;
                // Copy stack: `DUP; IFNULL?` — LinkedList never holds null in valid callers, insert INVOKEVIRTUAL ItemStack.copy() after CHECKCAST
                mn.instructions.insert(checkCast, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
                // Before `stack.setCount(remainder)` / `stacks.addFirst(stack)`:
                // If remainder == original count (i.e. stack.getCount() - remainder == 0), skip `addFirst` and drop/break!
                // Find `remVar` (ISTORE right after insertItem)
                AbstractInsnNode storeRem = nextReal(mi);
                if (!(storeRem instanceof VarInsnNode) || storeRem.getOpcode() != Opcodes.ISTORE) fail("MatterClusterItem expected ISTORE rem");
                VarInsnNode rv = (VarInsnNode) storeRem;
                // Find the label right after addFirst's GOTO (the `break` target)
                AbstractInsnNode gotoBreak = nextReal(addFirstCall);
                if (!(gotoBreak instanceof JumpInsnNode) || gotoBreak.getOpcode() != Opcodes.GOTO) fail("MatterClusterItem expected GOTO after addFirst");
                JumpInsnNode gj = (JumpInsnNode) gotoBreak;
                LabelNode breakTarget = gj.label;
                // Find `if (remainder > 0)` (IFLE right after `ILOAD rem`)
                AbstractInsnNode startIf = null;
                for (AbstractInsnNode k = storeRem.getNext(); k != addFirstCall; k = k.getNext()) {
                    if (k instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFLE) {
                        startIf = k;
                        break;
                    }
                }
                if (startIf == null) fail("MatterClusterItem expected IFLE remainder");
                Object[] locals = computeLocalsAtAfter(cn.name, mn, startIf);
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ILOAD, rv.var));
                guard.add(new VarInsnNode(Opcodes.ALOAD, stackVar));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
                guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, breakTarget));
                mn.instructions.insert(startIf, guard);
                return emitVerified(cn);
            }
        }
        return fail("MatterClusterItem.makeClusters missing insertItem");
    }

    static boolean isMatterClusterPatched(byte[] data) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "makeClusters", null);
        boolean hasCopy = false, hasIcmpge = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("copy")) hasCopy = true;
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPGE) hasIcmpge = true;
        }
        return hasCopy && hasIcmpge;
    }

    static byte[] patchMatterClusterItemWrapped(byte[] data, boolean checkOnly) {
        if (isMatterClusterPatched(data)) return null;
        if (checkOnly) return new byte[0];
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "makeClusters", null);
        AbstractInsnNode mi = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("committee/nova/mods/avaritia/api/utils/ContainerUtils") && m.name.equals("insertItem")) {
                mi = m;
                break;
            }
        }
        if (mi == null) fail("MatterClusterItem missing insertItem");
        AbstractInsnNode poll = null;
        for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof MethodInsnNode pm && pm.name.equals("poll")) { poll = p; break; }
        }
        AbstractInsnNode checkCast = nextReal(poll);
        AbstractInsnNode storeStack = nextReal(checkCast);
        int stackVar = ((VarInsnNode) storeStack).var;
        AbstractInsnNode storeRem = nextReal(mi);
        int remVar = ((VarInsnNode) storeRem).var;
        AbstractInsnNode addFirst = null;
        for (AbstractInsnNode k = mi.getNext(); k != null; k = k.getNext()) {
            if (k instanceof MethodInsnNode m && m.name.equals("addFirst")) { addFirst = m; break; }
        }
        JumpInsnNode gj = (JumpInsnNode) nextReal(addFirst);
        LabelNode breakTarget = gj.label;
        AbstractInsnNode ifle = null;
        for (AbstractInsnNode k = storeRem.getNext(); k != addFirst; k = k.getNext()) {
            if (k instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFLE) { ifle = k; break; }
        }
        mn.instructions.insert(checkCast, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, remVar));
        guard.add(new VarInsnNode(Opcodes.ALOAD, stackVar));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, breakTarget));
        mn.instructions.insert(ifle, guard);
        return emitVerified(cn);
    }

    // 9. ClustersUtils.mergeClustersToPlayerInventory: drop `!merged` guard
    static byte[] patchClustersUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "mergeClustersToPlayerInventory", null);
        // Pattern: after loop over player inventory, `ILOAD merged; IFNE nextIter; ALOAD cluster; INVOKEVIRTUAL isEmpty`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("isEmpty")) {
                AbstractInsnNode loadCluster = prevReal(mi);
                AbstractInsnNode maybeIfne = prevReal(loadCluster);
                AbstractInsnNode maybeIload = prevReal(maybeIfne);
                if (maybeIfne instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE
                        && maybeIload instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD) {
                    if (checkOnly) return new byte[0];
                    // Turn IFNE into POP (leaving stack empty without skipping `!cluster.isEmpty()`)
                    mn.instructions.set(maybeIfne, new InsnNode(Opcodes.POP));
                    return emitVerified(cn);
                }
            }
        }
        return checkOnly ? null : null;
    }

    // 10-12. C2S packets: add level.isLoaded(pos) + distanceSq <= 64.0 guard; cap Eject loop to 36; drop SideConfig duplicate broadcast
    static byte[] patchC2SPacket(byte[] data, boolean checkOnly, String pktClass, boolean capInv36, boolean dropSync) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        boolean hasLoaded = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded")) { hasLoaded = true; break; }
        }
        boolean hasCapFix = !capInv36;
        if (capInv36) {
            boolean stillHasGetSize = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Inventory") && mi.name.equals("getContainerSize")) {
                    stillHasGetSize = true;
                    break;
                }
            }
            hasCapFix = !stillHasGetSize;
        }
        boolean hasSyncDropped = !dropSync;
        if (dropSync) {
            boolean stillHasSync = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("sendSideConfigSync")) {
                    stillHasSync = true;
                    break;
                }
            }
            hasSyncDropped = !stillHasSync;
        }
        if (hasLoaded && hasCapFix && hasSyncDropped) return null;
        if (checkOnly) return new byte[0];
        if (!hasLoaded) {
            // Find `level.getBlockEntity(packet.pos)` — insert `if (!level.isLoaded(pos) || player.distanceToSqr(pos.x+0.5, pos.y+0.5, pos.z+0.5) > 64.0) return;`
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getBlockEntity")) {
                    AbstractInsnNode posField = prevReal(mi); // GETFIELD pkt.pos
                    AbstractInsnNode aloadPkt = prevReal(posField); // ALOAD 1
                    AbstractInsnNode aloadLvl = prevReal(aloadPkt); // ALOAD levelVar
                    if (!(aloadLvl instanceof VarInsnNode) || aloadLvl.getOpcode() != Opcodes.ALOAD) fail(cn.name + " unexpected aload level");
                    if (!(aloadPkt instanceof VarInsnNode) || aloadPkt.getOpcode() != Opcodes.ALOAD) fail(cn.name + " unexpected aload pkt");
                    if (!(posField instanceof FieldInsnNode) || posField.getOpcode() != Opcodes.GETFIELD) fail(cn.name + " unexpected getfield pos");
                    VarInsnNode lv = (VarInsnNode) aloadLvl;
                    VarInsnNode pv = (VarInsnNode) aloadPkt;
                    FieldInsnNode pf = (FieldInsnNode) posField;
                    // Find player var (first ServerPlayer ASTORE)
                    int playerVar = -1;
                    for (AbstractInsnNode k = mn.instructions.getFirst(); k != aloadLvl; k = k.getNext()) {
                        if (k instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("net/minecraft/server/level/ServerPlayer")) {
                            AbstractInsnNode st = nextReal(ti);
                            if (st instanceof VarInsnNode sv) { playerVar = sv.var; break; }
                        }
                    }
                    if (playerVar < 0) fail(cn.name + " missing playerVar");
                    Object[] locals = computeLocalsAt(cn.name, mn, aloadLvl);
                    LabelNode bail = new LabelNode();
                    LabelNode ok = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, lv.var));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, pf.owner, pf.name, pf.desc));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, bail));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, playerVar));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, pf.owner, pf.name, pf.desc));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
                    guard.add(new InsnNode(Opcodes.I2D));
                    guard.add(new LdcInsnNode(0.5D));
                    guard.add(new InsnNode(Opcodes.DADD));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, pf.owner, pf.name, pf.desc));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
                    guard.add(new InsnNode(Opcodes.I2D));
                    guard.add(new LdcInsnNode(0.5D));
                    guard.add(new InsnNode(Opcodes.DADD));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
                    guard.add(new FieldInsnNode(Opcodes.GETFIELD, pf.owner, pf.name, pf.desc));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
                    guard.add(new InsnNode(Opcodes.I2D));
                    guard.add(new LdcInsnNode(0.5D));
                    guard.add(new InsnNode(Opcodes.DADD));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "distanceToSqr", "(DDD)D", false));
                    guard.add(new LdcInsnNode(64.0D));
                    guard.add(new InsnNode(Opcodes.DCMPL));
                    guard.add(new JumpInsnNode(Opcodes.IFLE, ok));
                    guard.add(bail);
                    guard.add(fNew(locals, new Object[]{}));
                    guard.add(new InsnNode(Opcodes.RETURN));
                    guard.add(ok);
                    guard.add(fNew(locals, new Object[]{}));
                    mn.instructions.insertBefore(aloadLvl, guard);
                    break;
                }
            }
        }
        if (capInv36 && !hasCapFix) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/player/Inventory") && mi.name.equals("getContainerSize")) {
                    AbstractInsnNode prev = prevReal(mi);
                    mn.instructions.remove(prev);
                    mn.instructions.set(mi, new IntInsnNode(Opcodes.BIPUSH, 36));
                }
            }
        }
        if (dropSync && !hasSyncDropped) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("sendSideConfigSync")) {
                    AbstractInsnNode p1 = prevReal(mi); // GETFIELD sideConfig
                    AbstractInsnNode p2 = prevReal(p1); // ALOAD pkt
                    AbstractInsnNode p3 = prevReal(p2); // GETFIELD pos
                    AbstractInsnNode p4 = prevReal(p3); // ALOAD pkt
                    mn.instructions.remove(p4);
                    mn.instructions.remove(p3);
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(mi);
                    break;
                }
            }
        }
        return emitVerified(cn);
    }

    // 13. NeutronWolfArmorHandler.reductionAt: fix inverted reduction math
    static byte[] patchNeutronWolfArmorHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "reductionAt", "(D)D");
        // Original bytecode:
        //   if (distance == MAX_VALUE || distance >= max) return 1.0 - floor;
        //   if (distance <= bond) return 1.0;
        //   double progress = (distance - bond) / (max - bond);
        //   return 1.0 - floor * progress;
        // Patched:
        //   if (distance == MAX_VALUE || distance >= max) return floor;
        //   if (distance <= bond) return 1.0;
        //   double progress = (distance - bond) / (max - bond);
        //   return 1.0 - (1.0 - floor) * progress;
        int dsubCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DSUB) dsubCount++;
        }
        if (dsubCount >= 5) return null; // already patched (had 4 dsub: 1-floor, dist-bond, max-bond, 1-floor*p -> now has 4: dist-bond, max-bond, 1-floor, 1-(1-floor)*p — detect by checking DCONST_1 + DLOAD floor + DSUB + DRETURN)
        boolean patchedMarker = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DRETURN) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.DLOAD && v.var == 6) {
                    patchedMarker = true;
                    break;
                }
            }
        }
        if (patchedMarker) return null;
        if (checkOnly) return new byte[0];
        // Clean full replacement of method body — super short and crystal clear!
        MethodNode nmn = new MethodNode(mn.access, mn.name, mn.desc, mn.signature, null);
        InsnList il = nmn.instructions;
        LabelNode lRetFloor = new LabelNode();
        LabelNode lCheckBond = new LabelNode();
        LabelNode lLerp = new LabelNode();
        // double bond = ModConfig.neutronWolfBondRadius.get();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "committee/nova/mods/avaritia/init/config/ModConfig", "neutronWolfBondRadius", "Lnet/neoforged/neoforge/common/ModConfigSpec$DoubleValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 2)); // bond
        // double max = Math.max(bond + 1.0E-4, ModConfig.neutronWolfMaxRange.get());
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new LdcInsnNode(1.0E-4D));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "committee/nova/mods/avaritia/init/config/ModConfig", "neutronWolfMaxRange", "Lnet/neoforged/neoforge/common/ModConfigSpec$DoubleValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4)); // max
        // double floor = ModConfig.neutronWolfMinReduction.get();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "committee/nova/mods/avaritia/init/config/ModConfig", "neutronWolfMinReduction", "Lnet/neoforged/neoforge/common/ModConfigSpec$DoubleValue;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 6)); // floor
        // if (distance == Double.MAX_VALUE || distance >= max) return floor;
        il.add(new VarInsnNode(Opcodes.DLOAD, 0));
        il.add(new LdcInsnNode(Double.MAX_VALUE));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFloor));
        il.add(new VarInsnNode(Opcodes.DLOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLT, lCheckBond));
        il.add(lRetFloor);
        il.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new InsnNode(Opcodes.DRETURN));
        // if (distance <= bond) return 1.0;
        il.add(lCheckBond);
        il.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGT, lLerp));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new InsnNode(Opcodes.DRETURN));
        // double progress = (distance - bond) / (max - bond);
        // return 1.0 - (1.0 - floor) * progress;
        il.add(lLerp);
        il.add(fNew(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE}, new Object[]{}));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.DLOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DRETURN));
        mn.instructions = nmn.instructions;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return emitVerified(cn);
    }

    // 14. NeutronRingManageScreen.tick: empty return (mouseHeld() always returns false)
    static byte[] patchNeutronRingManageScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "tick", "()V");
        boolean hasFinishDrag = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("finishDrag")) { hasFinishDrag = true; break; }
        }
        if (!hasFinishDrag) return null;
        if (checkOnly) return new byte[0];
        mn.instructions.clear();
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return emitVerified(cn);
    }

    // 15. BlazeBowItem.addEnchant: remove duplicate level.addFreshEntity(arrowEntity)
    static byte[] patchBlazeBowItem(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "addEnchant", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("addFreshEntity")) {
                if (checkOnly) return new byte[0];
                AbstractInsnNode aArrow = prevReal(mi); // ALOAD 4
                AbstractInsnNode aLevel = prevReal(aArrow); // ALOAD 2
                AbstractInsnNode pop = nextReal(mi); // POP
                mn.instructions.remove(aLevel);
                mn.instructions.remove(aArrow);
                mn.instructions.remove(mi);
                if (pop != null && pop.getOpcode() == Opcodes.POP) mn.instructions.remove(pop);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 16. CrystalAxeItem.onLeftClickEntity: cooldown only if useItem instanceof ShieldItem, and add damage instead of /2
    static byte[] patchCrystalAxeItem(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "onLeftClickEntity", null);
        boolean hasDiv2 = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IDIV && isConstInt(prevReal(n), 2)) {
                hasDiv2 = true;
                break;
            }
        }
        if (!hasDiv2) return null;
        if (checkOnly) return new byte[0];
        // Replace `getDamageValue() / 2` with `Math.min(shield.getMaxDamage() - 1, shield.getDamageValue() + Math.max(1, shield.getMaxDamage() / 2))`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IDIV && isConstInt(prevReal(n), 2)) {
                AbstractInsnNode two = prevReal(n); // ICONST_2
                AbstractInsnNode getDmg = prevReal(two); // INVOKEVIRTUAL ItemStack.getDamageValue
                AbstractInsnNode offhand = prevReal(getDmg); // INVOKEVIRTUAL getOffhandItem
                AbstractInsnNode aPlayerOff = prevReal(offhand); // ALOAD 4
                AbstractInsnNode setDmg = nextReal(n);
                // Replace entire offhand.setDamageValue(offhand.getDamageValue() / 2) with helper call!
                MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$damageShield", "(Lnet/minecraft/world/item/ItemStack;)V", null, null);
                InsnList h = helper.instructions;
                LabelNode ret = new LabelNode();
                h.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxDamage", "()I", false));
                h.add(new VarInsnNode(Opcodes.ISTORE, 1));
                h.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.add(new InsnNode(Opcodes.ICONST_1));
                h.add(new JumpInsnNode(Opcodes.IF_ICMPLE, ret));
                h.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.add(new InsnNode(Opcodes.ICONST_1));
                h.add(new InsnNode(Opcodes.ISUB));
                h.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getDamageValue", "()I", false));
                h.add(new InsnNode(Opcodes.ICONST_1));
                h.add(new VarInsnNode(Opcodes.ILOAD, 1));
                h.add(new InsnNode(Opcodes.ICONST_2));
                h.add(new InsnNode(Opcodes.IDIV));
                h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                h.add(new InsnNode(Opcodes.IADD));
                h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "setDamageValue", "(I)V", false));
                h.add(ret);
                h.add(fNew(new Object[]{"net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, new Object[]{}));
                h.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(helper);
                mn.instructions.remove(aPlayerOff);
                mn.instructions.remove(offhand);
                mn.instructions.remove(getDmg);
                mn.instructions.remove(two);
                mn.instructions.remove(n);
                mn.instructions.set(setDmg, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$damageShield", "(Lnet/minecraft/world/item/ItemStack;)V", false));
                break;
            }
        }
        // Also guard `serverPlayer.getCooldowns().addCooldown(serverPlayer.getUseItem(), 1200)` with ShieldItem check
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("addCooldown")) {
                // Replace block with static helper oalgo$cooldownShield(serverPlayer)
                AbstractInsnNode a1200 = prevReal(mi);
                AbstractInsnNode aGetUse = prevReal(a1200);
                AbstractInsnNode aPlayer2 = prevReal(aGetUse);
                AbstractInsnNode aGetCd = prevReal(aPlayer2);
                AbstractInsnNode aPlayer1 = prevReal(aGetCd);
                MethodNode cdHelper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cooldownShield", "(Lnet/minecraft/server/level/ServerPlayer;)V", null, null);
                InsnList ch = cdHelper.instructions;
                LabelNode done = new LabelNode();
                ch.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ch.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getUseItem", "()Lnet/minecraft/world/item/ItemStack;", false));
                ch.add(new VarInsnNode(Opcodes.ASTORE, 1));
                ch.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ch.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
                ch.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ShieldItem"));
                ch.add(new JumpInsnNode(Opcodes.IFEQ, done));
                ch.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ch.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getCooldowns", "()Lnet/minecraft/world/item/ItemCooldowns;", false));
                ch.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ch.add(new IntInsnNode(Opcodes.SIPUSH, 1200));
                ch.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemCooldowns", "addCooldown", "(Lnet/minecraft/world/item/ItemStack;I)V", false));
                ch.add(done);
                ch.add(fNew(new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/world/item/ItemStack"}, new Object[]{}));
                ch.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(cdHelper);
                mn.instructions.remove(aGetCd);
                mn.instructions.remove(aPlayer2);
                mn.instructions.remove(aGetUse);
                mn.instructions.remove(a1200);
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$cooldownShield", "(Lnet/minecraft/server/level/ServerPlayer;)V", false));
                break;
            }
        }
        return emitVerified(cn);
    }

    // 17. ShockwaveParticle.<init>: clamp lifetime = Math.max(1, lifetime)
    static byte[] patchShockwaveParticle(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "<init>", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("lifetime")) {
                AbstractInsnNode p = prevReal(fi);
                if (p instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("max")) return null;
                if (checkOnly) return new byte[0];
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                mn.instructions.insertBefore(fi, il);
                return emitVerified(cn);
            }
        }
        return fail("ShockwaveParticle.<init> missing PUTFIELD lifetime");
    }

    // 18. ExtremeSmithingMenu.<init> (4-arg): register hasRecipeError via addDataSlot
    static byte[] patchExtremeSmithingMenu(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "<init>", "(ILnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/world/inventory/ContainerLevelAccess;Ljava/util/List;)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("addDataSlot")) return null;
        }
        if (checkOnly) return new byte[0];
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "hasRecipeError", "Lnet/minecraft/world/inventory/DataSlot;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "addDataSlot", "(Lnet/minecraft/world/inventory/DataSlot;)Lnet/minecraft/world/inventory/DataSlot;", false));
                il.add(new InsnNode(Opcodes.POP));
                mn.instructions.insertBefore(n, il);
                return emitVerified(cn);
            }
        }
        return fail("ExtremeSmithingMenu.<init> missing RETURN");
    }

    // 19. InfinityThrownTridentRender: pass state.lightCoords instead of 0 to SimpleMesh.render
    static byte[] patchInfinityThrownTridentRender(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mSub = findMethod(cn, "submit", null);
        // Find lambda$submit$0 & lambda$submit$1
        MethodNode l0 = findMethod(cn, "lambda$submit$0", null);
        MethodNode l1 = findMethod(cn, "lambda$submit$1", null);
        if (l0.desc.endsWith("I)V") || l1.desc.contains("I)")) return null; // already patched
        // Check if we already used a ThreadLocal or extra field
        for (FieldNode f : cn.fields) if (f.name.equals("oalgo$light")) return null;
        if (checkOnly) return new byte[0];
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$light", "Ljava/lang/ThreadLocal;", null, null));
        // Init oalgo$light in <clinit>
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) if (m.name.equals("<clinit>")) clinit = m;
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        InsnList ci = new InsnList();
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/ThreadLocal", "withInitial", "(Ljava/util/function/Supplier;)Ljava/lang/ThreadLocal;", false));
        // Simpler: new ThreadLocal()!
        ci.clear();
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$light", "Ljava/lang/ThreadLocal;"));
        clinit.instructions.insert(ci);
        // Set oalgo$light at entry to submit(state, ...)
        InsnList si = new InsnList();
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$light", "Ljava/lang/ThreadLocal;"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/renderer/entity/state/ThrownTridentRenderState", "lightCoords", "I"));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        mSub.instructions.insert(si);
        // In lambda$submit$1: replace `ICONST_0` passed as packedLight to SimpleMesh.render with `(oalgo$light.get() instanceof Integer i ? i : 0xF000F0)`
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$getLight", "()I", null, null);
        InsnList hi = helper.instructions;
        LabelNode fallback = new LabelNode();
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$light", "Ljava/lang/ThreadLocal;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(fallback);
        hi.add(fNew(new Object[]{}, new Object[]{"java/lang/Integer"}));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new LdcInsnNode(Integer.valueOf(0x00F000F0)));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        for (AbstractInsnNode n = l1.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("render")) {
                AbstractInsnNode overlay = prevReal(mi);
                AbstractInsnNode light = prevReal(overlay);
                if (!isConstInt(light, 0)) fail("InfinityThrownTridentRender expected ICONST_0 packedLight");
                l1.instructions.set(light, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getLight", "()I", false));
                return emitVerified(cn);
            }
        }
        return fail("InfinityThrownTridentRender missing SimpleMesh.render");
    }

    static Object[] computeLocalsAt(String owner, MethodNode mn, AbstractInsnNode target) {
        try {
            // Preserve exact OBJECT/ARRAY descriptors without classloading (BasicVerifier erases to Object!).
            BasicInterpreter exact = new BasicInterpreter(Opcodes.ASM9) {
                @Override
                public BasicValue newValue(Type t) {
                    if (t == null) return BasicValue.UNINITIALIZED_VALUE;
                    if (t.getSort() == Type.VOID) return null;
                    if (t.getSort() == Type.OBJECT || t.getSort() == Type.ARRAY) return new BasicValue(t);
                    return super.newValue(t);
                }
                @Override
                public BasicValue merge(BasicValue v1, BasicValue v2) {
                    if (v1.equals(v2)) return v1;
                    Type t1 = v1.getType(), t2 = v2.getType();
                    if (t1 != null && t2 != null && (t1.getSort() == Type.OBJECT || t1.getSort() == Type.ARRAY)
                            && (t2.getSort() == Type.OBJECT || t2.getSort() == Type.ARRAY)) {
                        return BasicValue.REFERENCE_VALUE;
                    }
                    return BasicValue.UNINITIALIZED_VALUE;
                }
            };
            Frame<BasicValue>[] frames = new Analyzer<>(exact).analyze(owner, mn);
            int idx = mn.instructions.indexOf(target);
            Frame<BasicValue> f = frames[idx];
            if (f == null) fail("Null frame at " + owner + "." + mn.name);
            int n = f.getLocals();
            while (n > 0 && f.getLocal(n - 1) == BasicValue.UNINITIALIZED_VALUE) n--;
            Object[] out = new Object[n];
            for (int i = 0; i < n; i++) out[i] = toFrameType(f.getLocal(i));
            return out;
        } catch (AnalyzerException e) {
            throw new IllegalStateException("Analyze failed on " + owner + "." + mn.name + ": " + e.getMessage(), e);
        }
    }

    static Object[] computeLocalsAtAfter(String owner, MethodNode mn, AbstractInsnNode before) {
        AbstractInsnNode next = before.getNext();
        while (next instanceof LineNumberNode || next instanceof LabelNode || next instanceof FrameNode) next = next.getNext();
        return computeLocalsAt(owner, mn, next);
    }

    static Object toFrameType(BasicValue v) {
        if (v == null || v == BasicValue.UNINITIALIZED_VALUE) return Opcodes.TOP;
        Type t = v.getType();
        if (t == null) return Opcodes.TOP;
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.OBJECT -> t.getInternalName();
            case Type.ARRAY -> t.getDescriptor();
            default -> Opcodes.TOP;
        };
    }

    static byte[] fail(String msg) {
        throw new IllegalStateException(msg);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path dir = Path.of(args[1]);
        String[] targets = {
            "committee/nova/mods/avaritia/client/shader/AvaritiaShaders.class",
            "committee/nova/mods/avaritia/client/render/tile/AcceleratorDisplayRender.class",
            "committee/nova/mods/avaritia/common/net/NbtDataPacket$Handler.class",
            "committee/nova/mods/avaritia/common/item/misc/NeutronRingItem.class",
            "committee/nova/mods/avaritia/common/dimension/DynamicDimensions.class",
            "committee/nova/mods/avaritia/common/dimension/InfinityRingDimensions.class",
            "committee/nova/mods/avaritia/common/menu/TesseractMenu.class",
            "committee/nova/mods/avaritia/common/block/misc/SoulFarmLandBlock.class",
            "committee/nova/mods/avaritia/common/item/resources/MatterClusterItem.class",
            "committee/nova/mods/avaritia/util/ClustersUtils.class",
            "committee/nova/mods/avaritia/common/net/C2SCompressorEjectPacket$Handler.class",
            "committee/nova/mods/avaritia/common/net/C2SCompressorLockPacket$Handler.class",
            "committee/nova/mods/avaritia/common/net/C2SSideConfigPacket$Handler.class",
            "committee/nova/mods/avaritia/init/handler/NeutronWolfArmorHandler.class",
            "committee/nova/mods/avaritia/client/screen/NeutronRingManageScreen.class",
            "committee/nova/mods/avaritia/common/item/tools/blaze/BlazeBowItem.class",
            "committee/nova/mods/avaritia/common/item/tools/crystal/CrystalAxeItem.class",
            "committee/nova/mods/avaritia/client/particle/ShockwaveParticle.class",
            "committee/nova/mods/avaritia/common/menu/ExtremeSmithingMenu.class",
            "committee/nova/mods/avaritia/client/render/entity/InfinityThrownTridentRender.class",
        };
        int pending = 0;
        int patched = 0;
        for (String t : targets) {
            Path p = dir.resolve(t.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out = switch (t) {
                case "committee/nova/mods/avaritia/client/shader/AvaritiaShaders.class" -> patchAvaritiaShaders(in, checkOnly);
                case "committee/nova/mods/avaritia/client/render/tile/AcceleratorDisplayRender.class" -> patchAcceleratorDisplayRender(in, checkOnly);
                case "committee/nova/mods/avaritia/common/net/NbtDataPacket$Handler.class" -> patchNbtDataPacket(in, checkOnly);
                case "committee/nova/mods/avaritia/common/item/misc/NeutronRingItem.class" -> patchNeutronRingItemWrapped(in, checkOnly);
                case "committee/nova/mods/avaritia/common/dimension/DynamicDimensions.class" -> patchDynamicDimensions(in, checkOnly);
                case "committee/nova/mods/avaritia/common/dimension/InfinityRingDimensions.class" -> patchInfinityRingDimensions(in, checkOnly);
                case "committee/nova/mods/avaritia/common/menu/TesseractMenu.class" -> patchTesseractMenu(in, checkOnly);
                case "committee/nova/mods/avaritia/common/block/misc/SoulFarmLandBlock.class" -> patchSoulFarmLandBlock(in, checkOnly);
                case "committee/nova/mods/avaritia/common/item/resources/MatterClusterItem.class" -> patchMatterClusterItemWrapped(in, checkOnly);
                case "committee/nova/mods/avaritia/util/ClustersUtils.class" -> patchClustersUtils(in, checkOnly);
                case "committee/nova/mods/avaritia/common/net/C2SCompressorEjectPacket$Handler.class" -> patchC2SPacket(in, checkOnly, t, true, false);
                case "committee/nova/mods/avaritia/common/net/C2SCompressorLockPacket$Handler.class" -> patchC2SPacket(in, checkOnly, t, false, false);
                case "committee/nova/mods/avaritia/common/net/C2SSideConfigPacket$Handler.class" -> patchC2SPacket(in, checkOnly, t, false, true);
                case "committee/nova/mods/avaritia/init/handler/NeutronWolfArmorHandler.class" -> patchNeutronWolfArmorHandler(in, checkOnly);
                case "committee/nova/mods/avaritia/client/screen/NeutronRingManageScreen.class" -> patchNeutronRingManageScreen(in, checkOnly);
                case "committee/nova/mods/avaritia/common/item/tools/blaze/BlazeBowItem.class" -> patchBlazeBowItem(in, checkOnly);
                case "committee/nova/mods/avaritia/common/item/tools/crystal/CrystalAxeItem.class" -> patchCrystalAxeItem(in, checkOnly);
                case "committee/nova/mods/avaritia/client/particle/ShockwaveParticle.class" -> patchShockwaveParticle(in, checkOnly);
                case "committee/nova/mods/avaritia/common/menu/ExtremeSmithingMenu.class" -> patchExtremeSmithingMenu(in, checkOnly);
                case "committee/nova/mods/avaritia/client/render/entity/InfinityThrownTridentRender.class" -> patchInfinityThrownTridentRender(in, checkOnly);
                default -> null;
            };
            if (checkOnly) {
                if (out != null) {
                    System.out.println("PENDING: " + t);
                    pending++;
                }
            } else if (out != null) {
                Files.write(dir.resolve(t.replace('/', '_') + ".out"), out);
                System.out.println("PATCHED: " + t);
                patched++;
            }
        }
        if (checkOnly) {
            System.out.println("CHECK pending=" + pending + "/" + targets.length);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLY patched=" + patched + "/" + targets.length);
    }
}
"""


def _compile_helper(tmp: Path) -> str:
    asm_jars = find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars) if sys.platform == "win32" else ":".join(str(p) for p in asm_jars)
    src = tmp / "PatchAvaritiaV25.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "--release", "25", "-cp", cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{tmp};{cp}" if sys.platform == "win32" else f"{tmp}:{cp}"


def _run_on_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in TARGET_CLASSES if t not in names]
        if missing:
            print(f"NOT_TARGET: missing {missing[0]}", file=sys.stderr)
            return 2
        with tempfile.TemporaryDirectory(prefix="avaritia_v25_") as td:
            tmp = Path(td)
            cp = _compile_helper(tmp)
            work = tmp / "classes"
            work.mkdir()
            for t in TARGET_CLASSES:
                (work / t.replace("/", "_")).write_bytes(zf.read(t))
            java = find_java_tool("java")
            mode = "--check" if check_only else "--apply"
            proc = subprocess.run([java, "-cp", cp, "PatchAvaritiaV25", mode, str(work)], capture_output=True, text=True)
            sys.stdout.write(proc.stdout)
            if proc.stderr:
                sys.stderr.write(proc.stderr)
            if check_only:
                return proc.returncode
            if proc.returncode != 0:
                return proc.returncode
            replacements: dict[str, bytes] = {}
            for t in TARGET_CLASSES:
                out_p = work / (t.replace("/", "_") + ".out")
                if out_p.is_file():
                    replacements[t] = out_p.read_bytes()
    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="avaritia_v25_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        # Apply to A
        rc1 = _run_on_jar(a, False)
        if rc1 != 0:
            print(f"SELF_TEST FAIL apply A rc={rc1}", file=sys.stderr)
            return 1
        sha_a1 = sha256_file(a)
        # Check A == 0
        rc_chk = _run_on_jar(a, True)
        if rc_chk != 0:
            print(f"SELF_TEST FAIL check A rc={rc_chk}", file=sys.stderr)
            return 1
        # Idempotency: apply again to A
        rc2 = _run_on_jar(a, False)
        sha_a2 = sha256_file(a)
        idem = (rc2 == 0 and sha_a1 == sha_a2)
        # Determinism: apply to B
        rc3 = _run_on_jar(b, False)
        sha_b = sha256_file(b)
        det = (rc3 == 0 and sha_a1 == sha_b)
        # Negative test: empty jar -> rc=2
        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
        neg = (_run_on_jar(neg_jar, True) == 2)
        # Integrity check
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha_a1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return _self_test(args.jar)
    return _run_on_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
