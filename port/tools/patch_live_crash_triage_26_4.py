#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x live-crash triage patcher (4 mod JARs, MC 26.4 / Java 25).

Fixes 4 confirmed live runtime crashes across 7 classes in 4 mod JARs:

  1. FarmersDelight-Suite-26.4.jar
     - `vectorwing/farmersdelight/common/mixin/PlacePumpkinPieMixin.usePumpkinPie`:
       guards against infinite `BlockItem.useOn -> super.useOn -> usePumpkinPie`
       recursion with both identity check (`this != Items.PUMPKIN_PIE`) and
       defense-in-depth `if ((Object) this instanceof BlockItem) return;`
       (composable with `patch_farmersdelight_pumpkin_pie_26_4.py`).
  2. Create-Suite-26.4.jar
     - `dev/simulated_team/simulated/neoforge/service/NeoForgeSimItemService.getBurnTime`:
       eliminates `NullPointerException: context is null` from
       `CookingFuel.burnTime().get(null, 0)` on `ResolvableInt$Reference` fuels
       (e.g., `PortableEngineBlockEntity` ticking) by null/empty-guarding `stack`
       and delegating to `com/simibubi/create/foundation/item/ItemHelper.getBurnTime`.
  3. sable-neoforge-26.4-2.0.7.jar
     - `dev/ryanhcode/sable/mixin/debug_render/DebugScreenOverlayMixin.sable$addDebugInfo`:
       guards `rightContents == null || rightContents.lines() == null` and wraps
       debug-line insertion in `try { ... } catch (UnsupportedOperationException ignored) {}`
       so pressing `F3` never crashes when `DebugGroupContents.lines()` is unmodifiable.
  4. mowziesmobs-26.4-1.8.2.jar
     - `MessageInterruptAbility.lambda$handleClient$0`,
       `MessageJumpToAbilitySectionServerToClient.lambda$handleClient$0`,
       `MessageUseAbility.lambda$handleClient$0`, and
       `MessagePlayerUseAbility.lambda$handleServer$0`:
       null-guard `player`/`level`/`AbilityData`/`types`/`abilityMap`/`Ability instance`
       and bounds-check `packet.index()` before calling `instance.isUsing()` /
       `activateAbility()` / `sendAbilityMessage()`.

Invariants enforced:
  - OW2 ASM `ClassReader(..., 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
    (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Explicit `F_FULL` `FrameNode`s, `CheckClassAdapter`, `BasicVerifier`,
    `max_major <= 69`, and binary duplicate `(name, desc)` checks.
  - Zero synthetic fields added to `@Mixin` classes.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips
    `.SF/.RSA/.DSA/.EC` signatures; atomic replace + ZIP integrity verification.

Usage:
  python port/tools/patch_live_crash_triage_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_live_crash_triage_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "Create-Suite-26.4.jar",
    "FarmersDelight-Suite-26.4.jar",
    "mowziesmobs-26.4-1.8.2.jar",
    "sable-neoforge-26.4-2.0.7.jar",
)

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchLiveCrashTriage {
    static final String FD_MIXIN = "vectorwing/farmersdelight/common/mixin/PlacePumpkinPieMixin";
    static final String FD_DESC =
        "(Lnet/minecraft/world/item/context/UseOnContext;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";

    static final String SIM_SVC = "dev/simulated_team/simulated/neoforge/service/NeoForgeSimItemService";
    static final String SIM_DESC = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)I";
    static final String CREATE_ITEM_HELPER = "com/simibubi/create/foundation/item/ItemHelper";

    static final String SABLE_DBG = "dev/ryanhcode/sable/mixin/debug_render/DebugScreenOverlayMixin";
    static final String SABLE_DESC =
        "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;"
        + "Lnet/minecraft/client/gui/components/debug/DebugGroupContents;)V";

    static final String MOW_INTERRUPT = "com/bobmowzie/mowziesmobs/server/message/MessageInterruptAbility";
    static final String MOW_JUMP = "com/bobmowzie/mowziesmobs/server/message/MessageJumpToAbilitySectionServerToClient";
    static final String MOW_USE = "com/bobmowzie/mowziesmobs/server/message/MessageUseAbility";
    static final String MOW_PLAYER_USE = "com/bobmowzie/mowziesmobs/server/message/MessagePlayerUseAbility";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode firstReal(InsnList list) {
        AbstractInsnNode n = list.getFirst();
        while (n != null && n.getOpcode() == -1) n = n.getNext();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = (n != null) ? n.getNext() : null;
        while (cur != null && cur.getOpcode() == -1) cur = cur.getNext();
        return cur;
    }

    static void verifyClassBytes(byte[] bytes, String entryName) {
        ClassReader cr = new ClassReader(bytes);
        int major = cr.readUnsignedShort(6);
        if (major > 69) {
            throw new IllegalStateException("Major version > 69 (" + major + ") in " + entryName);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        Set<String> fKeys = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fKeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc + " in " + entryName);
            }
        }
        Set<String> mKeys = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!mKeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + m.name + m.desc + " in " + entryName);
            }
        }

        ClassReader cr2 = new ClassReader(bytes);
        cr2.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            try {
                analyzer.analyze(cn.name, m);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + entryName + "#" + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 1. FarmersDelight: PlacePumpkinPieMixin.usePumpkinPie
    // -------------------------------------------------------------------------
    static JumpInsnNode findIdentityGuardJump(MethodNode mn) {
        AbstractInsnNode n0 = firstReal(mn.instructions);
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        if (n0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
            && n1 instanceof FieldInsnNode f1 && f1.getOpcode() == Opcodes.GETSTATIC
            && "net/minecraft/world/item/Items".equals(f1.owner)
            && "PUMPKIN_PIE".equals(f1.name)
            && "Lnet/minecraft/world/item/Item;".equals(f1.desc)
            && n2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IF_ACMPEQ
            && n3 != null && n3.getOpcode() == Opcodes.RETURN) {
            return j2;
        }
        return null;
    }

    static boolean hasBlockItemGuard(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && "net/minecraft/world/item/BlockItem".equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean patchPlacePumpkinPieMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "usePumpkinPie", FD_DESC);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing PlacePumpkinPieMixin.usePumpkinPie");
        }
        JumpInsnNode idJump = findIdentityGuardJump(mn);
        boolean hasBi = hasBlockItemGuard(mn);
        if (idJump != null && hasBi) {
            return false;
        }

        Object[] entryLocals = new Object[] {
            cn.name,
            "net/minecraft/world/item/context/UseOnContext",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        };

        if (idJump == null) {
            AbstractInsnNode first = firstReal(mn.instructions);
            if (first == null) throw new IllegalStateException("Empty PlacePumpkinPieMixin.usePumpkinPie");
            LabelNode lAfterId = new LabelNode();
            LabelNode lAfterBi = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "PUMPKIN_PIE", "Lnet/minecraft/world/item/Item;"));
            guard.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lAfterId));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lAfterId);
            guard.add(new FrameNode(Opcodes.F_FULL, 3, entryLocals, 0, new Object[] {}));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/BlockItem"));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lAfterBi));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lAfterBi);
            guard.add(new FrameNode(Opcodes.F_FULL, 3, entryLocals, 0, new Object[] {}));
            mn.instructions.insertBefore(first, guard);
        } else {
            // Preserve existing identity guard at bci 0 so patch_farmersdelight_pumpkin_pie_26_4.py --check stays green.
            AbstractInsnNode insertBefore = nextReal(idJump.label);
            if (insertBefore == null) throw new IllegalStateException("Missing target insn after identity guard");
            LabelNode lAfterBi = new LabelNode();
            InsnList biGuard = new InsnList();
            biGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            biGuard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/BlockItem"));
            biGuard.add(new JumpInsnNode(Opcodes.IFEQ, lAfterBi));
            biGuard.add(new InsnNode(Opcodes.RETURN));
            biGuard.add(lAfterBi);
            biGuard.add(new FrameNode(Opcodes.F_FULL, 3, entryLocals, 0, new Object[] {}));
            mn.instructions.insertBefore(insertBefore, biGuard);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Create-Suite: NeoForgeSimItemService.getBurnTime
    // -------------------------------------------------------------------------
    static boolean isSimGetBurnTimePatched(MethodNode mn) {
        boolean hasDelegate = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ("net/minecraft/world/level/storage/loot/providers/number/ints/ResolvableInt".equals(mi.owner)) {
                    return false;
                }
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                    && CREATE_ITEM_HELPER.equals(mi.owner)
                    && "getBurnTime".equals(mi.name)
                    && SIM_DESC.equals(mi.desc)) {
                    hasDelegate = true;
                }
            }
        }
        return hasDelegate;
    }

    static boolean patchNeoForgeSimItemService(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getBurnTime", SIM_DESC);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing NeoForgeSimItemService.getBurnTime");
        }
        if (isSimGetBurnTimePatched(mn)) {
            return false;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lZero = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lZero));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CREATE_ITEM_HELPER, "getBurnTime", SIM_DESC, false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lZero);
        ins.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] { cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/item/ItemStack" },
            0,
            new Object[] {}
        ));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. Sable: DebugScreenOverlayMixin.sable$addDebugInfo
    // -------------------------------------------------------------------------
    static boolean isSableDebugPatched(MethodNode mn) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if ("java/lang/UnsupportedOperationException".equals(tcb.type)) {
                return true;
            }
        }
        return false;
    }

    static boolean patchSableDebugScreenOverlayMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "sable$addDebugInfo", SABLE_DESC);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing DebugScreenOverlayMixin.sable$addDebugInfo");
        }
        if (isSableDebugPatched(mn)) {
            return false;
        }
        AbstractInsnNode first = firstReal(mn.instructions);
        AbstractInsnNode lastRet = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                lastRet = n;
                break;
            }
        }
        if (first == null || lastRet == null) {
            throw new IllegalStateException("Unexpected body in DebugScreenOverlayMixin.sable$addDebugInfo");
        }

        Object[] paramLocals = new Object[] {
            cn.name,
            "net/minecraft/client/gui/GuiGraphicsExtractor",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
            "net/minecraft/client/gui/components/debug/DebugGroupContents"
        };

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();

        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 3));
        head.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        head.add(new VarInsnNode(Opcodes.ALOAD, 3));
        head.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/gui/components/debug/DebugGroupContents",
            "lines",
            "()Ljava/util/List;",
            false
        ));
        head.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        head.add(lTryStart);
        mn.instructions.insertBefore(first, head);

        InsnList tail = new InsnList();
        tail.add(lTryEnd);
        tail.add(new JumpInsnNode(Opcodes.GOTO, lRet));
        tail.add(lCatch);
        tail.add(new FrameNode(Opcodes.F_FULL, 4, paramLocals, 1, new Object[] { "java/lang/UnsupportedOperationException" }));
        tail.add(new InsnNode(Opcodes.POP));
        tail.add(lRet);
        tail.add(new FrameNode(Opcodes.F_FULL, 4, paramLocals, 0, new Object[] {}));
        tail.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.insertBefore(lastRet, tail);
        mn.instructions.remove(lastRet);

        if (mn.tryCatchBlocks == null) {
            mn.tryCatchBlocks = new ArrayList<>();
        }
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/UnsupportedOperationException"));

        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (lv.index >= 4) {
                    lv.end = lTryEnd;
                }
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. MowziesMobs: Ability client/server payload null & bounds guards
    // -------------------------------------------------------------------------
    static boolean hasArrayLengthOp(MethodNode mn) {
        if (mn.instructions == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARRAYLENGTH) return true;
        }
        return false;
    }

    static boolean patchMowInterruptAbility(ClassNode cn) {
        String desc = "(L" + MOW_INTERRUPT + ";)V";
        MethodNode mn = findMethod(cn, "lambda$handleClient$0", desc);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing MessageInterruptAbility.lambda$handleClient$0");
        }
        if (hasArrayLengthOp(mn)) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lRet = new LabelNode();
        InsnList ins = mn.instructions;
        // Level level = MMCommon.PROXY.getClientLevel(); if (level == null) return;
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/MMCommon", "PROXY", "Lcom/bobmowzie/mowziesmobs/server/ServerProxy;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ServerProxy", "getClientLevel", "()Lnet/minecraft/world/level/Level;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Entity e = level.getEntity(packet.entityId()); if (!(e instanceof LivingEntity)) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_INTERRUPT, "entityId", "()I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // AbilityData data = DataHandler.getData(living, ABILITY_DATA); if (data == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "ABILITY_DATA", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "getData", "(Lnet/minecraft/world/entity/Entity;Lnet/neoforged/neoforge/registries/DeferredHolder;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/server/capability/AbilityData"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // AbilityType[] types = data.getAbilityTypesOnEntity(living); int idx = packet.index();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "getAbilityTypesOnEntity", "(Lnet/minecraft/world/entity/LivingEntity;)[Lcom/bobmowzie/mowziesmobs/server/ability/AbilityType;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_INTERRUPT, "index", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        // AbilityType abilityType = types[idx]; if (abilityType == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Map map = data.getAbilityMap(); if (map == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "getAbilityMap", "()Ljava/util/Map;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Ability instance = (Ability) map.get(abilityType); if (instance == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/server/ability/Ability"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // if (instance.isUsing()) instance.interrupt();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ability/Ability", "isUsing", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ability/Ability", "interrupt", "()V", false));
        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { MOW_INTERRUPT }, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchMowJumpSection(ClassNode cn) {
        String desc = "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;L" + MOW_JUMP + ";)V";
        MethodNode mn = findMethod(cn, "lambda$handleClient$0", desc);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing MessageJumpToAbilitySectionServerToClient.lambda$handleClient$0");
        }
        if (hasArrayLengthOp(mn)) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lRet = new LabelNode();
        InsnList ins = mn.instructions;
        // Player player = context.player(); if (player == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Level level = player.level(); if (level == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Entity e = level.getEntity(packet.entityId()); if (!(e instanceof LivingEntity)) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_JUMP, "entityId", "()I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // AbilityData data = DataHandler.getData(living, ABILITY_DATA); if (data == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "ABILITY_DATA", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "getData", "(Lnet/minecraft/world/entity/Entity;Lnet/neoforged/neoforge/registries/DeferredHolder;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/server/capability/AbilityData"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // AbilityType[] types = data.getAbilityTypesOnEntity(living); int idx = packet.index();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "getAbilityTypesOnEntity", "(Lnet/minecraft/world/entity/LivingEntity;)[Lcom/bobmowzie/mowziesmobs/server/ability/AbilityType;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_JUMP, "index", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        // AbilityType abilityType = types[idx]; if (abilityType == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Map map = data.getAbilityMap(); if (map == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "getAbilityMap", "()Ljava/util/Map;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Ability instance = (Ability) map.get(abilityType); if (instance == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/server/ability/Ability"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // if (instance.isUsing()) instance.jumpToSection(packet.sectionIndex());
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ability/Ability", "isUsing", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_JUMP, "sectionIndex", "()I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ability/Ability", "jumpToSection", "(I)V", false));
        ins.add(lRet);
        ins.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] { "net/neoforged/neoforge/network/handling/IPayloadContext", MOW_JUMP },
            0,
            new Object[] {}
        ));
        ins.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchMowUseAbility(ClassNode cn) {
        String desc = "(L" + MOW_USE + ";)V";
        MethodNode mn = findMethod(cn, "lambda$handleClient$0", desc);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing MessageUseAbility.lambda$handleClient$0");
        }
        if (hasArrayLengthOp(mn)) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lRet = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/MMCommon", "PROXY", "Lcom/bobmowzie/mowziesmobs/server/ServerProxy;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ServerProxy", "getClientLevel", "()Lnet/minecraft/world/level/Level;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_USE, "entityId", "()I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "ABILITY_DATA", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "getData", "(Lnet/minecraft/world/entity/Entity;Lnet/neoforged/neoforge/registries/DeferredHolder;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/server/capability/AbilityData"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "getAbilityTypesOnEntity", "(Lnet/minecraft/world/entity/LivingEntity;)[Lcom/bobmowzie/mowziesmobs/server/ability/AbilityType;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_USE, "index", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "activateAbility", "(Lnet/minecraft/world/entity/LivingEntity;Lcom/bobmowzie/mowziesmobs/server/ability/AbilityType;)V", false));
        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { MOW_USE }, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchMowPlayerUseAbility(ClassNode cn) {
        String desc = "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;L" + MOW_PLAYER_USE + ";)V";
        MethodNode mn = findMethod(cn, "lambda$handleServer$0", desc);
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing MessagePlayerUseAbility.lambda$handleServer$0");
        }
        if (hasArrayLengthOp(mn)) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lRet = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "ABILITY_DATA", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/bobmowzie/mowziesmobs/server/capability/DataHandler", "getData", "(Lnet/minecraft/world/entity/Entity;Lnet/neoforged/neoforge/registries/DeferredHolder;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/server/capability/AbilityData"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/capability/AbilityData", "getAbilityTypesOnEntity", "(Lnet/minecraft/world/entity/LivingEntity;)[Lcom/bobmowzie/mowziesmobs/server/ability/AbilityType;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOW_PLAYER_USE, "index", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/bobmowzie/mowziesmobs/server/ability/AbilityHandler", "INSTANCE", "Lcom/bobmowzie/mowziesmobs/server/ability/AbilityHandler;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/bobmowzie/mowziesmobs/server/ability/AbilityHandler", "sendAbilityMessage", "(Lnet/minecraft/world/entity/LivingEntity;Lcom/bobmowzie/mowziesmobs/server/ability/AbilityType;)V", false));
        ins.add(lRet);
        ins.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] { "net/neoforged/neoforge/network/handling/IPayloadContext", MOW_PLAYER_USE },
            0,
            new Object[] {}
        ));
        ins.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static Set<String> targetsFor(String jarName) {
        return switch (jarName) {
            case "FarmersDelight-Suite-26.4.jar" -> Set.of(FD_MIXIN + ".class");
            case "Create-Suite-26.4.jar" -> Set.of(SIM_SVC + ".class");
            case "sable-neoforge-26.4-2.0.7.jar" -> Set.of(SABLE_DBG + ".class");
            case "mowziesmobs-26.4-1.8.2.jar" -> Set.of(
                MOW_INTERRUPT + ".class",
                MOW_JUMP + ".class",
                MOW_USE + ".class",
                MOW_PLAYER_USE + ".class"
            );
            default -> Set.of();
        };
    }

    static boolean transform(String jarName, String entry, ClassNode cn) {
        return switch (jarName) {
            case "FarmersDelight-Suite-26.4.jar" ->
                (FD_MIXIN + ".class").equals(entry) && patchPlacePumpkinPieMixin(cn);
            case "Create-Suite-26.4.jar" ->
                (SIM_SVC + ".class").equals(entry) && patchNeoForgeSimItemService(cn);
            case "sable-neoforge-26.4-2.0.7.jar" ->
                (SABLE_DBG + ".class").equals(entry) && patchSableDebugScreenOverlayMixin(cn);
            case "mowziesmobs-26.4-1.8.2.jar" -> {
                if ((MOW_INTERRUPT + ".class").equals(entry)) yield patchMowInterruptAbility(cn);
                if ((MOW_JUMP + ".class").equals(entry)) yield patchMowJumpSection(cn);
                if ((MOW_USE + ".class").equals(entry)) yield patchMowUseAbility(cn);
                if ((MOW_PLAYER_USE + ".class").equals(entry)) yield patchMowPlayerUseAbility(cn);
                yield false;
            }
            default -> false;
        };
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchLiveCrashTriage <check|apply> <out_dir> <jar1> [jar2 ...]");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path outRoot = Path.of(args[1]);
        int pendingJars = 0;

        for (int i = 2; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            Set<String> targets = targetsFor(jarName);
            if (targets.isEmpty()) continue;

            int modCount = 0;
            int foundCount = 0;
            try (ZipFile zf = new ZipFile(jarPath.toFile())) {
                for (String entryName : new TreeSet<>(targets)) {
                    ZipEntry ze = zf.getEntry(entryName);
                    if (ze == null) {
                        throw new IllegalStateException("Missing target entry " + entryName + " in " + jarName);
                    }
                    foundCount++;
                    byte[] raw;
                    try (InputStream is = zf.getInputStream(ze)) {
                        raw = is.readAllBytes();
                    }
                    ClassReader cr = new ClassReader(raw);
                    ClassNode cn = new ClassNode(Opcodes.ASM9);
                    cr.accept(cn, 0);
                    if (!transform(jarName, entryName, cn)) {
                        continue;
                    }
                    ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] patched = cw.toByteArray();
                    verifyClassBytes(patched, jarName + "!" + entryName);
                    modCount++;
                    if (apply) {
                        Path dest = outRoot.resolve(jarName).resolve(entryName);
                        Files.createDirectories(dest.getParent());
                        Files.write(dest, patched);
                    }
                }
            }
            if (foundCount != targets.size()) {
                throw new IllegalStateException("Target count mismatch in " + jarName);
            }
            if (modCount > 0) {
                pendingJars++;
                System.out.println("ASM " + jarName + ": " + (apply ? "PATCHED" : "PENDING") + " (" + modCount + " mod)");
            } else {
                System.out.println("ASM " + jarName + ": APPLIED (0 pending)");
            }
        }

        if (!apply && pendingJars > 0) {
            System.exit(1);
        }
    }
}
"""


def resolve_targets(target: Path) -> list[Path]:
    if target.is_file():
        if target.name not in TARGET_JARS:
            raise SystemExit(f"ERROR: unsupported target JAR: {target.name}")
        return [target]
    if target.is_dir():
        found = [target / name for name in TARGET_JARS if (target / name).is_file()]
        if not found:
            raise SystemExit(f"ERROR: no live-crash-triage target JARs found in {target}")
        return found
    raise SystemExit(f"ERROR: path not found: {target}")


def rewrite_jar_entries(jar_path: Path, class_dir: Path) -> int:
    replacements: dict[str, bytes] = {}
    for cls_file in sorted(class_dir.rglob("*.class")):
        rel = cls_file.relative_to(class_dir).as_posix()
        replacements[rel] = cls_file.read_bytes()
    if not replacements:
        return 0

    tmp_path = jar_path.with_name(jar_path.name + ".lct.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                write_zip_entry(zout, info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return len(replacements)


def main() -> int:
    parser = argparse.ArgumentParser(description="Live-crash triage 4-JAR ASM patcher (MC 26.4 / Java 25)")
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Read-only compliance check (exit 0 if patched, 1 if pending)")
    mode_grp.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    parser.add_argument("target", type=Path, help="Single target JAR or mods directory")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    jars = resolve_targets(args.target)
    asm_cp = find_asm_classpath(args.asm_dir)
    javac_exe, java_exe = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="oalgo_lct_") as td:
        td_path = Path(td)
        src_path = td_path / "PatchLiveCrashTriage.java"
        cls_out = td_path / "classes"
        patch_out = td_path / "patched"
        cls_out.mkdir()
        patch_out.mkdir()
        src_path.write_text(JAVA_SRC, encoding="utf-8")

        comp = subprocess.run(
            [str(javac_exe), "-cp", asm_cp, "-d", str(cls_out), str(src_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        run_cp = f"{cls_out}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
        mode_str = "apply" if args.apply else "check"
        run = subprocess.run(
            [str(java_exe), "-XX:AOTMode=off", "-cp", run_cp, "PatchLiveCrashTriage", mode_str, str(patch_out)]
            + [str(j) for j in jars],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if run.returncode not in (0, 1):
            return 2
        if args.check:
            if run.returncode == 0:
                print(f"OK: all {len(jars)} live-crash-triage target JAR(s) patched.")
            return run.returncode

        for j in jars:
            j_dir = patch_out / j.name
            if j_dir.is_dir():
                rewrite_jar_entries(j, j_dir)
        print(f"DONE: processed {len(jars)} live-crash-triage target JAR(s).")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
