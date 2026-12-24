#!/usr/bin/env python3
"""Swarm Phase 2o dedicated-server multiplayer client NPE ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing all 4 dedicated-server-only
client NPEs found during 4-client multiplayer verification (plus 324-jar + 136-JiJ scan):

1. `compactmachines-neoforge-7.0.89.jar`
   - `dev/compactmods/machines/compat/jei/CompactMachinesJeiPlugin.registerRecipes`:
     unconditionally called `ServerLifecycleHooks.getCurrentServer().registryAccess()`,
     throwing NPE on remote dedicated-server clients where `getCurrentServer() == null`
     (also aborting before registering `PERSONAL_SHRINKING_DEVICE` JEI info).
   - Replaces `getCurrentServer().registryAccess()` + `RoomTemplateHelper.getTemplateHolders`
     with a synthetic helper `oalgo$getTemplateHolders()` that resolves `RegistryAccess`
     from `Minecraft.getInstance().level` -> `mc.getConnection()` ->
     `ServerLifecycleHooks.getCurrentServer()`, returning `Stream.empty()` if none is
     available.
2. `Super Factory Manager (SFM)-MC26.4-4.34.0.jar`
   - `ca/teamdman/sfm/client/jei/SFMJEIPlugin.registerRecipes`:
     asserted `ServerLifecycleHooks.getCurrentServer() != null` and called
     `getCurrentServer().getRecipeManager().recipeMap()`, throwing NPE on remote clients
     and skipping `FallingAnvilDisenchantRecipe` + `FallingAnvilExperienceShardRecipe`.
   - Replaces the assert + `getCurrentServer().getRecipeManager().recipeMap()` preamble
     with a synthetic helper `oalgo$getRecipeMap()` that uses `srv.getRecipeManager().recipeMap()`
     when an integrated/local server is present and falls back to
     `mezz.jei.common.Internal.getClientSyncedRecipes()` (or `RecipeMap.EMPTY` if null).
3. `Curios-Suite-26.4.jar`
   - `top/theillusivec4/curios/impl/CuriosSlots.getSidedSlots(boolean)`:
     returned `CuriosSlotResources.SERVER` whenever `isClient == false`. On remote
     dedicated-server clients, `CuriosSlotResources.SERVER` is `null` while
     `CuriosSlotResources.CLIENT` is eagerly initialized and synced via `SPacketSyncData`.
     Callers such as Iron's Spellbooks `UpgradeUtils.getRelevantEquipmentSlot(ItemStack)`
     (invoked 234x by `ArcaneAnvilJeiRecipe.getRecipeItems`) pass `isClient = false`,
     triggering 234x NPE.
   - Falls back to `CuriosSlotResources.CLIENT` when `isClient == false` and `SERVER == null`,
     preserving `SERVER` identically on dedicated servers and singleplayer.
4. `ntgl-26.4-3.1.8.jar`
   - `com/nukateam/ntgl/modules/datapack/managers/NetworkProjectileManager.get()`:
     `instance` was only set in `register(AddServerReloadListenersEvent)` (which never runs
     on remote dedicated-server clients), causing `ClientPlayHandler.handleUpdateProjectile`
     (`ntgl:s2c_message_update_projectiles`) to throw NPE on `NetworkProjectileManager.get().update(...)`
     and drop all synced projectile configs.
   - Lazily allocates `instance = new NetworkProjectileManager()` inside `get()` when null,
     matching server/singleplayer behavior when `register()` sets `instance` and retaining
     synced projectile configs on remote clients.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW`
frames, `CheckClassAdapter(..., true)`), `ZIP_DEFLATED` level 6 preserving `ZipEntry.STORED`
+ exact CRC32 + size on existing `STORED` entries and directories, verifies 0 duplicate ZIP
entries + full stream/CRC before `8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2o_mp_npes_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2o_mp_npes_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

CM_JAR = "compactmachines-neoforge-7.0.89.jar"
SFM_JAR = "Super Factory Manager (SFM)-MC26.4-4.34.0.jar"
CURIOS_JAR = "Curios-Suite-26.4.jar"
NTGL_JAR = "ntgl-26.4-3.1.8.jar"

ALL_JARS: tuple[str, ...] = (
    CM_JAR,
    SFM_JAR,
    CURIOS_JAR,
    NTGL_JAR,
)

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2oMpNpesAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;
    private static final int IO_BUF = 65536;

    // Shared MC / NeoForge / JEI internal names
    private static final String SLH = "net/neoforged/neoforge/server/ServerLifecycleHooks";
    private static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String CLIENT_CONN = "net/minecraft/client/multiplayer/ClientPacketListener";
    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String REG_ACCESS_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String RECIPE_MGR = "net/minecraft/world/item/crafting/RecipeManager";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String JEI_INTERNAL = "mezz/jei/common/Internal";
    private static final String JEI_REG_DESC = "(Lmezz/jei/api/registration/IRecipeRegistration;)V";

    // 1. CompactMachines
    private static final String CM_JAR = "compactmachines-neoforge-7.0.89.jar";
    private static final String CM_PLUGIN = "dev/compactmods/machines/compat/jei/CompactMachinesJeiPlugin";
    private static final String CM_HELPER = "dev/compactmods/machines/api/room/template/RoomTemplateHelper";
    private static final String CM_SYNTH = "oalgo$getTemplateHolders";
    private static final String CM_SYNTH_DESC = "()L" + STREAM + ";";

    // 2. Super Factory Manager (SFM)
    private static final String SFM_JAR = "Super Factory Manager (SFM)-MC26.4-4.34.0.jar";
    private static final String SFM_PLUGIN = "ca/teamdman/sfm/client/jei/SFMJEIPlugin";
    private static final String SFM_SYNTH = "oalgo$getRecipeMap";
    private static final String SFM_SYNTH_DESC = "()L" + RECIPE_MAP + ";";

    // 3. Curios
    private static final String CURIOS_JAR = "Curios-Suite-26.4.jar";
    private static final String CURIOS_SLOTS = "top/theillusivec4/curios/impl/CuriosSlots";
    private static final String CURIOS_RES = "top/theillusivec4/curios/common/data/CuriosSlotResources";
    private static final String CURIOS_RES_DESC = "L" + CURIOS_RES + ";";

    // 4. NTGL
    private static final String NTGL_JAR = "ntgl-26.4-3.1.8.jar";
    private static final String NTGL_NPM = "com/nukateam/ntgl/modules/datapack/managers/NetworkProjectileManager";
    private static final String NTGL_NPM_DESC = "L" + NTGL_NPM + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2oMpNpesAsmPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path modsDir = Path.of(args[1]);
        int issues = 0;
        issues += handleJar(modsDir.resolve(CM_JAR), CM_PLUGIN + ".class", apply,
            SwarmP2oMpNpesAsmPatcher::patchCompactMachines);
        issues += handleJar(modsDir.resolve(SFM_JAR), SFM_PLUGIN + ".class", apply,
            SwarmP2oMpNpesAsmPatcher::patchSfm);
        issues += handleJar(modsDir.resolve(CURIOS_JAR), CURIOS_SLOTS + ".class", apply,
            SwarmP2oMpNpesAsmPatcher::patchCurios);
        issues += handleJar(modsDir.resolve(NTGL_JAR), NTGL_NPM + ".class", apply,
            SwarmP2oMpNpesAsmPatcher::patchNtgl);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] patch(byte[] raw, List<String> notes, boolean apply);
    }

    private static int handleJar(Path jarPath, String entryName, boolean apply, ClassPatcher fn)
        throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing jar: " + jarPath);
        }
        byte[] original;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) {
                throw new FileNotFoundException("Missing " + entryName + " in " + fname);
            }
            original = readAll(zf.getInputStream(ze));
        }
        List<String> notes = new ArrayList<>();
        byte[] updated = fn.patch(original, notes, apply);
        if (!apply) {
            if (notes.isEmpty()) {
                new ClassReader(original).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                System.out.println("OK " + fname + " :: " + entryName);
            } else {
                for (String note : notes) {
                    System.out.println("ASM_ISSUE: " + fname + " :: " + note);
                }
            }
            return notes.size();
        }
        if (updated == null) {
            System.out.println("ALREADY_PATCHED " + fname + " :: " + entryName);
            return 0;
        }
        rewriteJarSingleEntry(jarPath, entryName, updated);
        System.out.println("PATCHED " + fname + " :: " + entryName + " (" + String.join("; ", notes) + ")");
        return 0;
    }

    // 1. CompactMachinesJeiPlugin.registerRecipes
    private static byte[] patchCompactMachines(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode reg = requireMethod(cn, "registerRecipes", JEI_REG_DESC);
        MethodNode helper = findMethod(cn, CM_SYNTH, CM_SYNTH_DESC);
        boolean callsHelper = hasCall(reg, Opcodes.INVOKESTATIC, CM_PLUGIN, CM_SYNTH, CM_SYNTH_DESC);
        boolean callsSlh = hasCall(reg, Opcodes.INVOKESTATIC, SLH, "getCurrentServer", "()L" + MC_SERVER + ";");

        if (helper != null && callsHelper && !callsSlh) {
            return null;
        }
        if (helper != null || callsHelper) {
            throw new IllegalStateException("Partially patched " + CM_PLUGIN);
        }

        // Locate exact 3-instruction sequence:
        //   INVOKESTATIC ServerLifecycleHooks.getCurrentServer()LMinecraftServer;
        //   INVOKEVIRTUAL MinecraftServer.registryAccess()LRegistryAccess$Frozen;
        //   INVOKESTATIC RoomTemplateHelper.getTemplateHolders(LRegistryAccess;)LStream;
        List<AbstractInsnNode> real = realInsns(reg);
        AbstractInsnNode i0 = null, i1 = null, i2 = null;
        for (int i = 0; i + 2 < real.size(); i++) {
            AbstractInsnNode a = real.get(i);
            AbstractInsnNode b = real.get(i + 1);
            AbstractInsnNode c = real.get(i + 2);
            if (isMethod(a, Opcodes.INVOKESTATIC, SLH, "getCurrentServer", "()L" + MC_SERVER + ";")
                && isMethod(b, Opcodes.INVOKEVIRTUAL, MC_SERVER, "registryAccess", "()L" + REG_ACCESS_FROZEN + ";")
                && isMethod(c, Opcodes.INVOKESTATIC, CM_HELPER, "getTemplateHolders", "(L" + REG_ACCESS + ";)L" + STREAM + ";")) {
                if (i0 != null) {
                    throw new IllegalStateException("Multiple getCurrentServer().registryAccess() sequences in " + CM_PLUGIN);
                }
                i0 = a;
                i1 = b;
                i2 = c;
            }
        }
        if (i0 == null) {
            throw new IllegalStateException("Expected getCurrentServer().registryAccess() sequence not found in " + CM_PLUGIN);
        }
        notes.add("CompactMachinesJeiPlugin.registerRecipes -> " + CM_SYNTH + "()");
        if (!apply) {
            return null;
        }

        reg.instructions.set(i0, new MethodInsnNode(Opcodes.INVOKESTATIC, CM_PLUGIN, CM_SYNTH, CM_SYNTH_DESC, false));
        reg.instructions.remove(i1);
        reg.instructions.remove(i2);
        cn.methods.add(buildCmTemplateHelper());
        return emitClass(cr, cn);
    }

    private static MethodNode buildCmTemplateHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            CM_SYNTH, CM_SYNTH_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lCheckConn = new LabelNode();
        LabelNode lCheckSrv = new LabelNode();
        LabelNode lHaveRa = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        // RegistryAccess ra = null; Minecraft mc = Minecraft.getInstance();
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lCheckSrv));

        // if (mc.level != null) ra = mc.level.registryAccess();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lCheckConn));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "registryAccess", "()L" + REG_ACCESS + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lCheckSrv));

        // else if (mc.getConnection() != null) ra = mc.getConnection().registryAccess();
        ins.add(lCheckConn);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{REG_ACCESS, MINECRAFT}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "getConnection", "()L" + CLIENT_CONN + ";", false));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lCheckSrv));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "getConnection", "()L" + CLIENT_CONN + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_CONN, "registryAccess", "()L" + REG_ACCESS_FROZEN + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));

        // if (ra == null) { MinecraftServer srv = ServerLifecycleHooks.getCurrentServer(); if (srv != null) ra = srv.registryAccess(); }
        ins.add(lCheckSrv);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{REG_ACCESS, MINECRAFT}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveRa));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLH, "getCurrentServer", "()L" + MC_SERVER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lHaveRa));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_SERVER, "registryAccess", "()L" + REG_ACCESS_FROZEN + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));

        // return ra != null ? RoomTemplateHelper.getTemplateHolders(ra) : Stream.empty();
        ins.add(lHaveRa);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{REG_ACCESS, MINECRAFT}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CM_HELPER, "getTemplateHolders", "(L" + REG_ACCESS + ";)L" + STREAM + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lEmpty);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{REG_ACCESS, MINECRAFT}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
        ins.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        return mn;
    }

    // 2. SFMJEIPlugin.registerRecipes
    private static byte[] patchSfm(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode reg = requireMethod(cn, "registerRecipes", JEI_REG_DESC);
        MethodNode helper = findMethod(cn, SFM_SYNTH, SFM_SYNTH_DESC);
        boolean callsHelper = hasCall(reg, Opcodes.INVOKESTATIC, SFM_PLUGIN, SFM_SYNTH, SFM_SYNTH_DESC);
        boolean callsSlh = hasCall(reg, Opcodes.INVOKESTATIC, SLH, "getCurrentServer", "()L" + MC_SERVER + ";");

        if (helper != null && callsHelper && !callsSlh) {
            return null;
        }
        if (helper != null || callsHelper) {
            throw new IllegalStateException("Partially patched " + SFM_PLUGIN);
        }

        // Verify exact preamble ending at `INVOKEVIRTUAL RecipeManager.recipeMap()LRecipeMap;`
        // followed by `GETSTATIC SFMRecipeTypes.PRINTING_PRESS`.
        AbstractInsnNode endRecipeMap = null;
        for (AbstractInsnNode insn : reg.instructions.toArray()) {
            if (isMethod(insn, Opcodes.INVOKEVIRTUAL, RECIPE_MGR, "recipeMap", "()L" + RECIPE_MAP + ";")) {
                if (endRecipeMap != null) {
                    throw new IllegalStateException("Multiple recipeMap() calls in " + SFM_PLUGIN + ".registerRecipes");
                }
                endRecipeMap = insn;
            }
        }
        if (endRecipeMap == null || !callsSlh) {
            throw new IllegalStateException("Expected getCurrentServer/recipeMap preamble not found in " + SFM_PLUGIN);
        }
        // Confirm real instructions up through endRecipeMap contain only the assert + getRecipeManager + astore_2 + aload_2 + recipeMap
        List<AbstractInsnNode> prefixReal = new ArrayList<>();
        for (AbstractInsnNode cur = reg.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) prefixReal.add(cur);
            if (cur == endRecipeMap) break;
        }
        if (prefixReal.size() < 5
            || !isMethod(prefixReal.get(prefixReal.size() - 4), Opcodes.INVOKEVIRTUAL, MC_SERVER, "getRecipeManager", "()L" + RECIPE_MGR + ";")
            || !(prefixReal.get(prefixReal.size() - 3) instanceof VarInsnNode vStore && vStore.getOpcode() == Opcodes.ASTORE && vStore.var == 2)
            || !(prefixReal.get(prefixReal.size() - 2) instanceof VarInsnNode vLoad && vLoad.getOpcode() == Opcodes.ALOAD && vLoad.var == 2)) {
            throw new IllegalStateException("Unexpected preamble layout in " + SFM_PLUGIN + ".registerRecipes");
        }
        notes.add("SFMJEIPlugin.registerRecipes -> " + SFM_SYNTH + "() (client fallback via Internal.getClientSyncedRecipes)");
        if (!apply) {
            return null;
        }

        // Insert replacement right after endRecipeMap, then remove all real instructions & FrameNodes
        // up through endRecipeMap (keeping LabelNodes/LineNumberNodes intact so LocalVariableTable stays valid).
        InsnList rep = new InsnList();
        rep.add(new InsnNode(Opcodes.ACONST_NULL));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 2));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SFM_PLUGIN, SFM_SYNTH, SFM_SYNTH_DESC, false));
        reg.instructions.insert(endRecipeMap, rep);

        List<AbstractInsnNode> toRemove = new ArrayList<>();
        for (AbstractInsnNode cur = reg.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0 || cur instanceof FrameNode) {
                toRemove.add(cur);
            }
            if (cur == endRecipeMap) break;
        }
        for (AbstractInsnNode r : toRemove) {
            reg.instructions.remove(r);
        }

        cn.methods.add(buildSfmRecipeMapHelper());
        return emitClass(cr, cn);
    }

    private static MethodNode buildSfmRecipeMapHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SFM_SYNTH, SFM_SYNTH_DESC, null, null);
        InsnList ins = mn.instructions;
        LabelNode lClient = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        // MinecraftServer srv = ServerLifecycleHooks.getCurrentServer();
        // if (srv != null) return srv.getRecipeManager().recipeMap();
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLH, "getCurrentServer", "()L" + MC_SERVER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lClient));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_SERVER, "getRecipeManager", "()L" + RECIPE_MGR + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MGR, "recipeMap", "()L" + RECIPE_MAP + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // RecipeMap synced = Internal.getClientSyncedRecipes();
        // return synced != null ? synced : RecipeMap.EMPTY;
        ins.add(lClient);
        ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MC_SERVER}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_INTERNAL, "getClientSyncedRecipes", "()L" + RECIPE_MAP + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lEmpty);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{MC_SERVER, RECIPE_MAP}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_MAP, "EMPTY", "L" + RECIPE_MAP + ";"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    // 3. CuriosSlots.getSidedSlots(boolean): fall back to CLIENT when SERVER == null
    private static byte[] patchCurios(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = requireMethod(cn, "getSidedSlots", "(Z)" + CURIOS_RES_DESC);
        List<AbstractInsnNode> real = realInsns(mn);

        // Exact patched shape check (12 real insns):
        //   0: iload 0, 1: ifeq L_srv, 2: getstatic CLIENT, 3: areturn,
        //   4: getstatic SERVER, 5: astore 1, 6: aload 1, 7: ifnull L_fb, 8: aload 1, 9: areturn,
        //   10: getstatic CLIENT, 11: areturn  -> 12 real insns
        if (real.size() == 12
            && real.get(0).getOpcode() == Opcodes.ILOAD
            && real.get(1).getOpcode() == Opcodes.IFEQ
            && isField(real.get(2), Opcodes.GETSTATIC, CURIOS_RES, "CLIENT", CURIOS_RES_DESC)
            && real.get(3).getOpcode() == Opcodes.ARETURN
            && isField(real.get(4), Opcodes.GETSTATIC, CURIOS_RES, "SERVER", CURIOS_RES_DESC)
            && real.get(5).getOpcode() == Opcodes.ASTORE
            && real.get(6).getOpcode() == Opcodes.ALOAD
            && real.get(7).getOpcode() == Opcodes.IFNULL
            && real.get(8).getOpcode() == Opcodes.ALOAD
            && real.get(9).getOpcode() == Opcodes.ARETURN
            && isField(real.get(10), Opcodes.GETSTATIC, CURIOS_RES, "CLIENT", CURIOS_RES_DESC)
            && real.get(11).getOpcode() == Opcodes.ARETURN) {
            return null;
        }
        // Unpatched shape check (6 real insns):
        //   0: iload 0, 1: ifeq, 2: getstatic CLIENT, 3: goto, 4: getstatic SERVER, 5: areturn
        if (real.size() != 6
            || real.get(0).getOpcode() != Opcodes.ILOAD
            || real.get(1).getOpcode() != Opcodes.IFEQ
            || !isField(real.get(2), Opcodes.GETSTATIC, CURIOS_RES, "CLIENT", CURIOS_RES_DESC)
            || real.get(3).getOpcode() != Opcodes.GOTO
            || !isField(real.get(4), Opcodes.GETSTATIC, CURIOS_RES, "SERVER", CURIOS_RES_DESC)
            || real.get(5).getOpcode() != Opcodes.ARETURN) {
            throw new IllegalStateException("Unexpected CuriosSlots.getSidedSlots body (real insns=" + real.size() + ")");
        }
        notes.add("CuriosSlots.getSidedSlots(boolean): fall back to CLIENT when SERVER == null");
        if (!apply) {
            return null;
        }

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();

        LabelNode lServer = new LabelNode();
        LabelNode lFallback = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, CURIOS_RES, "CLIENT", CURIOS_RES_DESC));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lServer);
        ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, CURIOS_RES, "SERVER", CURIOS_RES_DESC));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lFallback);
        ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, CURIOS_RES}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, CURIOS_RES, "CLIENT", CURIOS_RES_DESC));
        ins.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 1;
        mn.maxLocals = 2;
        return emitClass(cr, cn);
    }

    // 4. NetworkProjectileManager.get(): lazy init instance when null on remote client
    private static byte[] patchNtgl(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = requireMethod(cn, "get", "()" + NTGL_NPM_DESC);
        List<AbstractInsnNode> real = realInsns(mn);

        // Exact patched shape (12 real insns):
        //   0: getstatic instance, 1: astore 0, 2: aload 0, 3: ifnonnull L_ret,
        //   4: new NPM, 5: dup, 6: invokespecial <init>, 7: astore 0,
        //   8: aload 0, 9: putstatic instance, 10: aload 0, 11: areturn
        if (real.size() == 12
            && isField(real.get(0), Opcodes.GETSTATIC, NTGL_NPM, "instance", NTGL_NPM_DESC)
            && real.get(1).getOpcode() == Opcodes.ASTORE
            && real.get(2).getOpcode() == Opcodes.ALOAD
            && real.get(3).getOpcode() == Opcodes.IFNONNULL
            && real.get(4).getOpcode() == Opcodes.NEW
            && real.get(5).getOpcode() == Opcodes.DUP
            && isMethod(real.get(6), Opcodes.INVOKESPECIAL, NTGL_NPM, "<init>", "()V")
            && real.get(7).getOpcode() == Opcodes.ASTORE
            && real.get(8).getOpcode() == Opcodes.ALOAD
            && isField(real.get(9), Opcodes.PUTSTATIC, NTGL_NPM, "instance", NTGL_NPM_DESC)
            && real.get(10).getOpcode() == Opcodes.ALOAD
            && real.get(11).getOpcode() == Opcodes.ARETURN) {
            return null;
        }
        // Unpatched shape (2 real insns): getstatic instance, areturn
        if (real.size() != 2
            || !isField(real.get(0), Opcodes.GETSTATIC, NTGL_NPM, "instance", NTGL_NPM_DESC)
            || real.get(1).getOpcode() != Opcodes.ARETURN) {
            throw new IllegalStateException("Unexpected NetworkProjectileManager.get() body (real insns=" + real.size() + ")");
        }
        notes.add("NetworkProjectileManager.get(): lazy-init instance when null");
        if (!apply) {
            return null;
        }

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();

        LabelNode lRet = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, NTGL_NPM, "instance", NTGL_NPM_DESC));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        ins.add(new TypeInsnNode(Opcodes.NEW, NTGL_NPM));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, NTGL_NPM, "<init>", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, NTGL_NPM, "instance", NTGL_NPM_DESC));
        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{NTGL_NPM}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 1;
        return emitClass(cr, cn);
    }

    private static byte[] emitClass(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        return out;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() >= 0) out.add(insn);
        }
        return out;
    }

    private static boolean isField(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof FieldInsnNode fi
            && fi.getOpcode() == opcode
            && owner.equals(fi.owner)
            && name.equals(fi.name)
            && desc.equals(fi.desc);
    }

    private static boolean isMethod(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof MethodInsnNode mi
            && mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc);
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (isMethod(insn, opcode, owner, name, desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
        return m;
    }

    private static void rewriteJarSingleEntry(Path jarPath, String targetEntry, byte[] newBytes)
        throws IOException, InterruptedException {
        String fname = jarPath.getFileName().toString();
        Path tmp = jarPath.resolveSibling(fname + ".swarmp2omp.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(
                     new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                Set<String> seen = new HashSet<>();
                byte[] copyBuf = new byte[IO_BUF];
                boolean replaced = false;
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (!seen.add(name)) {
                        throw new IOException("Duplicate ZIP entry in " + fname + ": " + name);
                    }
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    if (targetEntry.equals(name)) {
                        writeEntryBytes(zos, name, newBytes, in.getMethod(), in.getTime());
                        replaced = true;
                    } else if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        byte[] stripped = stripManifestDigests(readAll(zf.getInputStream(in)));
                        writeEntryBytes(zos, name, stripped, in.getMethod(), in.getTime());
                    } else if (in.getMethod() == ZipEntry.STORED || name.endsWith("/")) {
                        byte[] data = name.endsWith("/") ? new byte[0] : readAll(zf.getInputStream(in));
                        writeEntryBytes(zos, name, data, ZipEntry.STORED, in.getTime());
                    } else {
                        ZipEntry out = new ZipEntry(name);
                        if (in.getTime() >= 0) out.setTime(in.getTime());
                        out.setMethod(ZipEntry.DEFLATED);
                        zos.putNextEntry(out);
                        try (InputStream is = zf.getInputStream(in)) {
                            int n;
                            while ((n = is.read(copyBuf)) >= 0) {
                                zos.write(copyBuf, 0, n);
                            }
                        }
                        zos.closeEntry();
                    }
                }
                if (!replaced) {
                    throw new IOException("Target entry not written: " + targetEntry);
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void verifyZip(Path path) throws IOException {
        Set<String> seen = new HashSet<>();
        byte[] buf = new byte[IO_BUF];
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) {
                    throw new IOException("Duplicate ZIP entry after rewrite: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    while (is.read(buf) >= 0) {
                        // full stream + CRC verification
                    }
                }
            }
        }
    }

    private static void writeEntryBytes(ZipOutputStream zos, String name, byte[] data, int origMethod, long time)
        throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) out.setTime(time);
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) zos.write(data);
        zos.closeEntry();
    }

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) return false;
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) continue;
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[IO_BUF];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable.")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in required:
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in required):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = [info.filename for info in zf.infolist()]
        if len(names) != len(set(names)):
            seen: set[str] = set()
            dups = [n for n in names if n in seen or seen.add(n)]
            raise RuntimeError(f"DUPLICATE_ZIP_ENTRIES: {jar_path.name} -> {dups[:5]}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2o_mp_npes_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2oMpNpesAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            check=False,
        )
        if comp.returncode != 0:
            err = (comp.stdout + comp.stderr).decode("utf-8", errors="replace")
            print("javac failed:\n" + err, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2oMpNpesAsmPatcher", mode, str(mods_dir)],
            check=False,
        )
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2o dedicated-server MP client NPE patcher (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    mods_dir = Path(args.apply if args.apply else args.check)
    if not mods_dir.is_dir():
        print(f"MISSING_MODS_DIR: {mods_dir}", file=sys.stderr)
        return 1
    for jar_name in ALL_JARS:
        jp = mods_dir / jar_name
        if not jp.is_file():
            print(f"MISSING_JAR: {jp}", file=sys.stderr)
            return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, mods_dir, args.asm_dir)
    if rc != 0:
        return rc

    if mode == "check":
        for jar_name in ALL_JARS:
            verify_zip_integrity(mods_dir / jar_name)
        dt = time.monotonic() - t0
        print(f"Checked {len(ALL_JARS)} jars: 0 problem(s) ({dt:.2f}s).")
    else:
        dt = time.monotonic() - t0
        print(f"Apply complete across {len(ALL_JARS)} jars ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
