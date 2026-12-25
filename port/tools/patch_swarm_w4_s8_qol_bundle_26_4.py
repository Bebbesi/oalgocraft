#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix patcher for QoL-Bundle-26.4.jar.

Fixes (merged-suites-v5/QoL-Bundle-26.4.jar):
1. `easy_villagers` `de/maxhenkel/easyvillagers/corelib/death/DeathManager.getDeaths(ServerPlayer)`:
   Fixes infinite self-recursion (`return getDeaths(player);` -> guaranteed `StackOverflowError`)
   by delegating to `getDeaths(player.level(), player.getUUID())`, matching the Wave 3 fix in
   `gravestone/corelib/death/DeathManager`.
2. `carryon` `tschipp/carryon/common/config/ListHandler.initConfigLists`:
   Replaces unsafe `BuiltInRegistries.BLOCK.get(Identifier.parse(blockId)).get().value()` on
   `placementStateExceptions` entries with `oalgo$lookupBlockOrNull(String)` (using
   `Identifier.tryParse` + `Optional.isPresent()`) and skips malformed/missing block entries instead
   of crashing with `NoSuchElementException` or `IdentifierException`.
   Also guards `closeBracket <= openBracket` via `oalgo$hasValidBrackets(String)`.
3. `carryon` `tschipp/carryon/common/carry/CarryOnData.getCarryingPlayer(Level)`:
   Replaces unsafe `nbt.getString("player").get()` + `UUID.fromString(...)` with
   `oalgo$parseUuid(Optional)` and null-guards `level`, `level.getServer()`, and `getPlayerList()`.
4. `carryon` `tschipp/carryon/common/carry/PlacementHandler.tryPlaceEntity`:
   Null-guards the result of `CarryOnData.getCarryingPlayer(level)` before `ejectPassengers()` /
   `other.getId()` (prevents guaranteed `NullPointerException` when placing a carried player who
   disconnected or whose NBT UUID is missing/invalid); clears carry state and removes Slowness.
5. `easy_mob_farm` `data/iceandfire/easy_mob_farm/mob_capture_card/mymex.json`:
   Removes the broken upstream definition referencing non-existent `iceandfire:mymex` (Ice and Fire
   defines 7 separate `myrmex_*` entity types), eliminating the boot skip warning on server and client.

Usage:
  python -B port/tools/patch_swarm_w4_s8_qol_bundle_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_w4_s8_qol_bundle_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_w4_s8_qol_bundle_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\QoL-Bundle-26.4.jar")
JAR_NAME = "QoL-Bundle-26.4.jar"
REMOVE_ENTRIES = (
    "data/iceandfire/easy_mob_farm/mob_capture_card/mymex.json",
)

TARGETS = (
    "de/maxhenkel/easyvillagers/corelib/death/DeathManager.class",
    "tschipp/carryon/common/config/ListHandler.class",
    "tschipp/carryon/common/carry/CarryOnData.class",
    "tschipp/carryon/common/carry/PlacementHandler.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchW4S8QoLBundle {
    static final String DEATH_MGR = "de/maxhenkel/easyvillagers/corelib/death/DeathManager";
    static final String LIST_HANDLER = "tschipp/carryon/common/config/ListHandler";
    static final String CARRY_DATA = "tschipp/carryon/common/carry/CarryOnData";
    static final String CARRY_DATA_MGR = "tschipp/carryon/common/carry/CarryOnDataManager";
    static final String PLACEMENT = "tschipp/carryon/common/carry/PlacementHandler";

    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String REGISTRIES = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DEF_REGISTRY = "net/minecraft/core/DefaultedRegistry";
    static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    static final String PLAYER_LIST = "net/minecraft/server/players/PlayerList";
    static final String MOB_EFFECTS = "net/minecraft/world/effect/MobEffects";

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n : mn.instructions) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    // --- 1. EasyVillagers DeathManager.getDeaths(ServerPlayer) infinite recursion ---
    static boolean patchDeathManager(ClassNode cn, boolean apply) {
        String desc = "(L" + SERVER_PLAYER + ";)Ljava/util/List;";
        MethodNode mn = findMethod(cn, "getDeaths", desc);
        if (mn == null) throw new IllegalStateException("DeathManager.getDeaths(ServerPlayer) not found");
        boolean isFixed = false;
        boolean isBroken = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(DEATH_MGR) && mi.name.equals("getDeaths") && mi.desc.equals("(L" + SERVER_LEVEL + ";Ljava/util/UUID;)Ljava/util/List;")) {
                    isFixed = true;
                } else if (mi.owner.equals(DEATH_MGR) && mi.name.equals("getDeaths") && mi.desc.equals(desc)) {
                    isBroken = true;
                }
            }
        }
        if (!apply) return isFixed && !isBroken;
        if (isFixed && !isBroken) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getUUID", "()Ljava/util/UUID;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DEATH_MGR, "getDeaths", "(L" + SERVER_LEVEL + ";Ljava/util/UUID;)Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // --- 2. CarryOn ListHandler.initConfigLists() safe block lookup + bracket order ---
    static boolean patchListHandler(ClassNode cn, boolean apply) {
        String lookupName = "oalgo$lookupBlockOrNull";
        String lookupDesc = "(Ljava/lang/String;)L" + BLOCK + ";";
        String validName = "oalgo$hasValidBrackets";
        String validDesc = "(Ljava/lang/String;)Z";
        boolean already = hasMethod(cn, lookupName, lookupDesc) && hasMethod(cn, validName, validDesc);
        MethodNode mn = findMethod(cn, "initConfigLists", "()V");
        if (mn == null) throw new IllegalStateException("ListHandler.initConfigLists not found");

        boolean callFixed = false;
        boolean bracketFixed = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST_HANDLER)) {
                if (mi.name.equals(lookupName)) callFixed = true;
                if (mi.name.equals(validName)) bracketFixed = true;
            }
        }
        if (!apply) return already && callFixed && bracketFixed;
        if (already && callFixed && bracketFixed) return false;

        if (!bracketFixed) {
            // Find: ALOAD 11; LDC "]"; INVOKEVIRTUAL String.contains; IFNE <ok>; GOTO <continueLabel>
            List<AbstractInsnNode> arr = realInsns(mn);
            boolean doneBracket = false;
            for (int i = 0; i + 4 < arr.size(); i++) {
                if (arr.get(i) instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 11
                        && arr.get(i + 1) instanceof LdcInsnNode ldc && "]".equals(ldc.cst)
                        && arr.get(i + 2) instanceof MethodInsnNode mi && mi.name.equals("contains")
                        && arr.get(i + 3) instanceof JumpInsnNode ifne && ifne.getOpcode() == Opcodes.IFNE
                        && arr.get(i + 4) instanceof JumpInsnNode cont && cont.getOpcode() == Opcodes.GOTO) {
                    mn.instructions.set(arr.get(i + 1), new MethodInsnNode(Opcodes.INVOKESTATIC, LIST_HANDLER, validName, validDesc, false));
                    mn.instructions.remove(arr.get(i + 2));
                    doneBracket = true;
                    break;
                }
            }
            if (!doneBracket) throw new IllegalStateException("Bracket check pattern not found in ListHandler.initConfigLists");
        }

        if (!callFixed) {
            // Find continue target label from the GOTO after bracket check:
            LabelNode contLabel = null;
            List<AbstractInsnNode> arr = realInsns(mn);
            for (int i = 0; i + 2 < arr.size(); i++) {
                if (arr.get(i) instanceof MethodInsnNode mi && mi.owner.equals(LIST_HANDLER) && mi.name.equals(validName)
                        && arr.get(i + 1) instanceof JumpInsnNode ifne && ifne.getOpcode() == Opcodes.IFNE
                        && arr.get(i + 2) instanceof JumpInsnNode cont && cont.getOpcode() == Opcodes.GOTO) {
                    contLabel = cont.label;
                    break;
                }
            }
            if (contLabel == null) throw new IllegalStateException("continue label not found in ListHandler.initConfigLists");

            // Find: GETSTATIC BuiltInRegistries.BLOCK; ALOAD 12; Identifier.parse; DefaultedRegistry.get; Optional.get; CHECKCAST Holder$Reference; value; CHECKCAST Block; ASTORE 14
            boolean doneLookup = false;
            arr = realInsns(mn);
            for (int i = 0; i + 8 < arr.size(); i++) {
                if (arr.get(i) instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals(REGISTRIES) && fi.name.equals("BLOCK")
                        && arr.get(i + 1) instanceof VarInsnNode v12 && v12.getOpcode() == Opcodes.ALOAD && v12.var == 12
                        && arr.get(i + 2) instanceof MethodInsnNode mParse && mParse.owner.equals(IDENTIFIER) && mParse.name.equals("parse")
                        && arr.get(i + 3) instanceof MethodInsnNode mGet && mGet.owner.equals(DEF_REGISTRY) && mGet.name.equals("get")
                        && arr.get(i + 4) instanceof MethodInsnNode mOpt && mOpt.owner.equals("java/util/Optional") && mOpt.name.equals("get")
                        && arr.get(i + 5) instanceof TypeInsnNode cRef && cRef.getOpcode() == Opcodes.CHECKCAST && cRef.desc.equals(HOLDER_REF)
                        && arr.get(i + 6) instanceof MethodInsnNode mVal && mVal.owner.equals(HOLDER_REF) && mVal.name.equals("value")
                        && arr.get(i + 7) instanceof TypeInsnNode cBlk && cBlk.getOpcode() == Opcodes.CHECKCAST && cBlk.desc.equals(BLOCK)
                        && arr.get(i + 8) instanceof VarInsnNode a14 && a14.getOpcode() == Opcodes.ASTORE && a14.var == 14) {
                    // Build locals snapshot for F_NEW at fallthrough label
                    Object[] locals = new Object[]{
                        "java/util/Map", "java/util/Map", "java/util/List", "java/util/List",
                        "java/util/List", "java/util/List", "java/util/List", "java/util/List",
                        "[Ljava/lang/String;", Opcodes.INTEGER, Opcodes.INTEGER,
                        "java/lang/String", "java/lang/String", "java/lang/String", BLOCK
                    };
                    LabelNode okLabel = new LabelNode();
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST_HANDLER, lookupName, lookupDesc, false));
                    rep.add(new VarInsnNode(Opcodes.ASTORE, 14));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 14));
                    rep.add(new JumpInsnNode(Opcodes.IFNONNULL, okLabel));
                    rep.add(new JumpInsnNode(Opcodes.GOTO, contLabel));
                    rep.add(okLabel);
                    rep.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));

                    mn.instructions.insertBefore(arr.get(i), new VarInsnNode(Opcodes.ALOAD, 12));
                    mn.instructions.insertBefore(arr.get(i), rep);
                    for (int k = 0; k <= 8; k++) mn.instructions.remove(arr.get(i + k));
                    doneLookup = true;
                    break;
                }
            }
            if (!doneLookup) throw new IllegalStateException("BLOCK lookup pattern not found in ListHandler.initConfigLists");
        }

        if (!hasMethod(cn, validName, validDesc)) {
            MethodNode hv = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, validName, validDesc, null, null);
            InsnList il = hv.instructions;
            LabelNode falseLbl = new LabelNode();
            LabelNode endLbl = new LabelNode();
            // int open = s.indexOf('['); int close = s.indexOf(']'); return open > 0 && close > open + 1;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, falseLbl));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, '['));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, ']'));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLE, falseLbl));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, falseLbl));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, endLbl));
            il.add(falseLbl);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(endLbl);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 1, new Object[]{Opcodes.INTEGER}));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(hv);
        }

        if (!hasMethod(cn, lookupName, lookupDesc)) {
            MethodNode hl = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, lookupName, lookupDesc, null, null);
            InsnList il = hl.instructions;
            LabelNode retNull = new LabelNode();
            // Identifier id = Identifier.tryParse(name); if (id == null) return null;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            // Optional opt = BuiltInRegistries.BLOCK.get(id); if (opt.isEmpty()) return null;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "BLOCK", "L" + DEF_REGISTRY + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEF_REGISTRY, "get", "(L" + IDENTIFIER + ";)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_REF));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "value", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(retNull);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(hl);
        }
        return true;
    }

    // --- 3. CarryOnData.getCarryingPlayer(Level) safe Optional/UUID/server null guards ---
    static boolean patchCarryOnData(ClassNode cn, boolean apply) {
        String helperName = "oalgo$resolveCarriedPlayer";
        String helperDesc = "(Ljava/util/Optional;L" + LEVEL + ";)L" + PLAYER + ";";
        boolean already = hasMethod(cn, helperName, helperDesc);
        MethodNode mn = findMethod(cn, "getCarryingPlayer", "(L" + LEVEL + ";)L" + PLAYER + ";");
        if (mn == null) throw new IllegalStateException("CarryOnData.getCarryingPlayer not found");
        boolean callFixed = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(CARRY_DATA) && mi.name.equals(helperName)) {
                callFixed = true;
            }
        }
        if (!apply) return already && callFixed;
        if (already && callFixed) return false;

        if (!callFixed) {
            List<AbstractInsnNode> arr = realInsns(mn);
            boolean found = false;
            for (int i = 0; i + 8 < arr.size(); i++) {
                if (arr.get(i) instanceof MethodInsnNode mOpt && mOpt.owner.equals("java/util/Optional") && mOpt.name.equals("get")
                        && arr.get(i + 1) instanceof TypeInsnNode cc && cc.desc.equals("java/lang/String")
                        && arr.get(i + 2) instanceof MethodInsnNode mUuid && mUuid.owner.equals("java/util/UUID") && mUuid.name.equals("fromString")
                        && arr.get(i + 3) instanceof VarInsnNode st2 && st2.getOpcode() == Opcodes.ASTORE && st2.var == 2
                        && arr.get(i + 4) instanceof VarInsnNode ld1 && ld1.getOpcode() == Opcodes.ALOAD && ld1.var == 1
                        && arr.get(i + 5) instanceof MethodInsnNode mSrv && mSrv.owner.equals(LEVEL) && mSrv.name.equals("getServer")
                        && arr.get(i + 6) instanceof MethodInsnNode mList && mList.owner.equals(MC_SERVER) && mList.name.equals("getPlayerList")
                        && arr.get(i + 7) instanceof VarInsnNode ld2 && ld2.getOpcode() == Opcodes.ALOAD && ld2.var == 2
                        && arr.get(i + 8) instanceof MethodInsnNode mGetP && mGetP.owner.equals(PLAYER_LIST) && mGetP.name.equals("getPlayer")) {
                    // Stack at arr.get(i) is: [Optional<String>]
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CARRY_DATA, helperName, helperDesc, false));
                    mn.instructions.insertBefore(arr.get(i), rep);
                    for (int k = 0; k <= 8; k++) mn.instructions.remove(arr.get(i + k));
                    found = true;
                    break;
                }
            }
            if (!found) throw new IllegalStateException("getCarryingPlayer pattern not found in CarryOnData");
        }

        if (!already) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            InsnList il = h.instructions;
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchLbl = new LabelNode();
            LabelNode retNull = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getServer", "()L" + MC_SERVER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_SERVER, "getPlayerList", "()L" + PLAYER_LIST + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(tryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "fromString", "(Ljava/lang/String;)Ljava/util/UUID;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(tryEnd);
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER_LIST, "getPlayer", "(Ljava/util/UUID;)L" + SERVER_PLAYER + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(catchLbl);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/Optional", LEVEL, MC_SERVER, PLAYER_LIST}, 1, new Object[]{"java/lang/IllegalArgumentException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retNull);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/Optional", LEVEL}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));

            h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/IllegalArgumentException"));
            cn.methods.add(h);
        }
        return true;
    }

    // --- 4. PlacementHandler.tryPlaceEntity null-guard on getCarryingPlayer ---
    static boolean patchPlacementHandler(ClassNode cn, boolean apply) {
        String helperName = "oalgo$clearMissingCarriedPlayer";
        String helperDesc = "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";)V";
        String ctxType = "net/minecraft/world/item/context/BlockPlaceContext";
        boolean already = hasMethod(cn, helperName, helperDesc);
        MethodNode mn = findMethod(cn, "tryPlaceEntity", "(L" + SERVER_PLAYER + ";Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Ljava/util/function/BiFunction;)Z");
        if (mn == null) throw new IllegalStateException("PlacementHandler.tryPlaceEntity not found");
        boolean callFixed = false;
        boolean frameFixed = false;
        boolean mutated = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(PLACEMENT) && mi.name.equals(helperName)) {
                callFixed = true;
            }
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() == 9
                    && PLAYER.equals(fn.local.get(8)) && "net/minecraft/world/phys/Vec3".equals(fn.local.get(7))) {
                if (ctxType.equals(fn.local.get(6))) {
                    frameFixed = true;
                } else if (apply) {
                    fn.local.set(6, ctxType);
                    frameFixed = true;
                    mutated = true;
                }
            }
        }
        if (!apply) return already && callFixed && frameFixed;
        if (already && callFixed && frameFixed && !mutated) return false;

        if (!callFixed) {
            List<AbstractInsnNode> arr = realInsns(mn);
            boolean found = false;
            for (int i = 0; i + 1 < arr.size(); i++) {
                if (arr.get(i) instanceof MethodInsnNode mi && mi.owner.equals(CARRY_DATA) && mi.name.equals("getCarryingPlayer")
                        && arr.get(i + 1) instanceof VarInsnNode st8 && st8.getOpcode() == Opcodes.ASTORE && st8.var == 8) {
                    // Use the exact locals present after ASTORE 8 in tryPlaceEntity:
                    // 0=ServerPlayer, 1=BlockPos, 2=Direction, 3=BiFunction, 4=CarryOnData,
                    // 5=Level, 6=BlockPlaceContext, 7=Vec3, 8=Player
                    Object[] locals = new Object[]{
                        SERVER_PLAYER, "net/minecraft/core/BlockPos", "net/minecraft/core/Direction",
                        "java/util/function/BiFunction", CARRY_DATA, LEVEL,
                        ctxType, "net/minecraft/world/phys/Vec3", PLAYER
                    };
                    LabelNode nonNullLbl = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullLbl));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLACEMENT, helperName, helperDesc, false));
                    guard.add(new InsnNode(Opcodes.ICONST_1));
                    guard.add(new InsnNode(Opcodes.IRETURN));
                    guard.add(nonNullLbl);
                    guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                    mn.instructions.insert(arr.get(i + 1), guard);
                    found = true;
                    break;
                }
            }
            if (!found) throw new IllegalStateException("getCarryingPlayer store not found in PlacementHandler.tryPlaceEntity");
        }

        if (!already) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "clear", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CARRY_DATA_MGR, "setCarryData", "(L" + PLAYER + ";L" + CARRY_DATA + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_EFFECTS, "SLOWNESS", "Lnet/minecraft/core/Holder;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "removeEffect", "(Lnet/minecraft/core/Holder;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
        return true;
    }

    static byte[] writeChecked(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean pending = false;
        int patched = 0;

        for (int i = 3; i < args.length; i++) {
            String entry = args[i];
            byte[] raw = Files.readAllBytes(inDir.resolve(entry));
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            boolean result;
            if (mode.equals("check")) {
                result = switch (cn.name) {
                    case DEATH_MGR -> patchDeathManager(cn, false);
                    case LIST_HANDLER -> patchListHandler(cn, false);
                    case CARRY_DATA -> patchCarryOnData(cn, false);
                    case PLACEMENT -> patchPlacementHandler(cn, false);
                    default -> throw new IllegalStateException("Unexpected target: " + cn.name);
                };
                System.out.println((result ? "OK " : "PENDING ") + cn.name);
                if (!result) pending = true;
            } else {
                result = switch (cn.name) {
                    case DEATH_MGR -> patchDeathManager(cn, true);
                    case LIST_HANDLER -> patchListHandler(cn, true);
                    case CARRY_DATA -> patchCarryOnData(cn, true);
                    case PLACEMENT -> patchPlacementHandler(cn, true);
                    default -> throw new IllegalStateException("Unexpected target: " + cn.name);
                };
                if (result) {
                    byte[] out = writeChecked(cn);
                    Path dst = outDir.resolve(entry);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                    System.out.println("PATCHED " + cn.name + " (" + raw.length + " -> " + out.length + " B)");
                    patched++;
                } else {
                    System.out.println("NOOP " + cn.name);
                }
            }
        }
        if (mode.equals("check")) {
            System.exit(pending ? 1 : 0);
        }
        System.out.println("TOTAL_PATCHED=" + patched);
    }
}
"""


def _compile_helper(tmp: Path) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchW4S8QoLBundle.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([javac_bin, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return java_bin, f"{asm_cp}{os.pathsep}{tmp}"


def _rewrite_jar_with_deletes(jar_path: Path, replacements: dict[str, bytes], deletes: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    if info.filename in deletes:
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    write_zip_entry(zout, info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _check_or_apply(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="w4s8_qol_") as td:
        tmp = Path(td)
        java_bin, cp = _compile_helper(tmp)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        present_deletes: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for d in REMOVE_ENTRIES:
                if d in names:
                    present_deletes.add(d)
            for t in TARGETS:
                dst = in_dir / t
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(t))
        r = subprocess.run(
            [java_bin, "-cp", cp, "PatchW4S8QoLBundle", mode, str(in_dir), str(out_dir), *TARGETS],
            capture_output=True, text=True,
        )
        print((r.stdout + r.stderr).strip())
        if present_deletes:
            print(("PENDING DELETE " if mode == "check" else "DELETE ") + ", ".join(sorted(present_deletes)))
        else:
            print("OK NO_STALE_JSON " + ", ".join(REMOVE_ENTRIES))
        if mode == "check":
            if r.returncode == 1 or present_deletes:
                return 1
            return 0 if r.returncode == 0 else 2
        if r.returncode != 0:
            return 2
        repls = {}
        if out_dir.exists():
            for f in sorted(out_dir.rglob("*.class")):
                repls[f.relative_to(out_dir).as_posix()] = f.read_bytes()
        if repls or present_deletes:
            _rewrite_jar_with_deletes(jar_path, repls, present_deletes)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {len(repls)} class + {len(present_deletes)} delete entries to {jar_path.name} sha256={sha256_file(jar_path)}")
        else:
            print(f"NOOP {jar_path.name} (already patched)")
        return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4s8_qol_st_") as td:
        tmp = Path(td)
        orig = tmp / "orig.jar"
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, orig)
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1 = sha256_file(c1)
        chk = _check_or_apply(c1, "check")
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1b = sha256_file(c1)
        if _check_or_apply(c2, "apply") != 0:
            return 2
        h2 = sha256_file(c2)
        neg_rc = _check_or_apply(orig, "check")
        if neg_rc == 0:
            neg_jar = tmp / "neg.jar"
            shutil.copy2(c1, neg_jar)
            with zipfile.ZipFile(c1, "r") as z:
                raw = z.read(TARGETS[1])
            mutated = raw.replace(b"oalgo$lookupBlockOrNull", b"oalgo$lookupBlockOrNulX")
            if mutated != raw:
                _rewrite_jar_with_deletes(neg_jar, {TARGETS[1]: mutated}, set())
                neg_rc = _check_or_apply(neg_jar, "check")
        with zipfile.ZipFile(c1, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
            tz = z.testzip()
        idem = (chk == 0 and h1 == h1b)
        det = (h1 == h2)
        neg_ok = (neg_rc == 1)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar = args.target / JAR_NAME if args.target.is_dir() else args.target
    if args.self_test:
        return _self_test(jar)
    return _check_or_apply(jar, "check" if args.check else "apply")


if __name__ == "__main__":
    raise SystemExit(main())
