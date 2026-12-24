#!/usr/bin/env python3
"""Swarm Wave 2 (MC 26.4) Core P0/P1 ABI patcher (`#218`).

Deterministic, idempotent `--apply` / `--check` script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves original `ZipEntry` compression (keeping `STORED` on `*-Suite` `.class` entries and
originally-`STORED` entries), writes modified nested `.jar` entries as `STORED` with exact
CRC32 and size, emits `COMPUTE_MAXS` with explicit `FrameNode`s, and atomically replaces jars
with cleanup of temporary files.

Jars covered (12 patched + 1 verified-safe untouched = 13):
  1. `AE2-Suite-26.4.jar` (3 sites): `FluidTintSource.colorAsStack(FluidStack)I` ->
     `(Lnet/minecraft/core/TypedInstance;)I` in `FluidBlitter`, `SkyStoneTankRenderer`,
     `FluidKeyRenderer`.
  2. `guideme-26.4.1-alpha.jar` (1 site): same `FluidTintSource.colorAsStack` swap in
     `guideme/internal/util/FluidBlitter`.
  3. `easy-villagers-neoforge-1.1.49+26.4.jar` (3 sites): `FluidTintSource.colorAsStack`
     swap in `FluidUtils` (1) + `ServerPlayer.openMenu(MenuProvider, Consumer)` routed to
     package-local `OalgoMenuProviderWrapper.openMenu` (2: `InventoryViewerBlock`,
     `TileEntityContainerProvider`).
  4. `pipez-neoforge-1.2.33+26.4.jar` (4 ABI sites + Mekanism 26.4 chemical API guard):
     - `FluidTintSource.colorAsStack` swap in `FluidUtils` (1).
     - `ServerPlayer.openMenu(MenuProvider, Consumer)` routed to package-local
       `OalgoMenuProviderWrapper.openMenu` (3: `FilterContainerProvider`,
       `PipeContainerProvider`, `TileEntityContainerProvider`).
     - Safe guard for Mekanism 26.4 chemical API removal (`IChemicalHandler`/`Action` removed,
       `ChemicalStack` `long`->`int`; upstream `pipez` already ported item/fluid/energy to
       NeoForge 26.4 Transfer API and stubbed `GasPipeBlock.canConnectTo` to `false` and
       `GasFilter` decoders to `null`):
       * `MekanismUtils.isMekanismInstalled()` requires `oalgo$hasLegacyMekApi()`
         (`Class.forName("mekanism.api.chemical.IChemicalHandler", false, cl)`).
       * `GasPipeType.getCapability()` returns `null` when `!isMekanismInstalled()`.
       * `ModCapabilities.<clinit>()` sets both fields to `null` and returns early when
         `!isMekanismInstalled()` so `ldc IChemicalHandler` never resolves.
       * `GasFilter.lambda$static$3` returns `null` when `!isMekanismInstalled()` (matching
         `lambda$static$1`).
       Item, fluid, energy, and universal pipes stay 100% intact; placing/opening gas pipes
       cannot throw `NoClassDefFoundError`/`NoSuchFieldError`/`NoSuchMethodError`.
  5. `BuildingWands_3.3.5_release_neoforge_26.4.jar` (1 site): `ServerPlayer.openMenu`
     routed to `net/nicguzzo/wands/compat/OalgoMenuProviderWrapper.openMenu`.
  6. `supermartijn642corelib-1.1.28.1-neoforge-mc26.4.jar` (2 sites):
     - `Player.openMenu(MenuProvider, Consumer)` in `CommonUtils.openContainer` routed to
       `com/supermartijn642/core/OalgoMenuProviderWrapper.openMenu`.
     - `ConditionalRecipeSerializer.<clinit>`: replace `StreamCodec.unit(null)` (which would
       throw `NPE`/`ISE` if `encode` were ever called) with `OalgoNullStreamCodec.INSTANCE`
       (`decode` -> `null`, `encode` -> no-op).
  7. `trashcans-1.1.2-neoforge-mc26.4.jar` (Mekanism 26.4 chemical API guard):
     - `Compatibility.init()` instantiates `MekanismCompatOn` only when
       `CommonUtils.isModLoaded("mekanism") && oalgo$hasLegacyMekApi()`, otherwise falls back
       to the mod's own `MekanismCompatOff`. Item, liquid, energy, and ultimate trash cans
       stay 100% intact.
  8. `Mekanism-Suite-26.4.jar` (1 site): `TileEntityBasicLaser.damageShield` calls
     `oalgo$onDamageBlock` bridging `float` -> `blocked ? Optional.of(f) : Optional.empty()`
     for NeoForge 26.4 `CommonHooks.onDamageBlock`.
  9. `fzzy_config-0.7.7+26.4+neoforge.jar` (4 sites): `Holder.getKey()` -> `Holder.keyOrNull()`
     in `ValidatedIdentifier$Companion` (`ofRegistryKey$lambda$13/19`,
     `ofDynamicKey$lambda$8/14`).
 10. `architectury-neoforge-23.2.3.jar` (3 sites): add `public static` `BlockAndLightGetter`
     bridge overloads for `getStillTexture`, `getFlowingTexture`, and `getColor` on
     `ClientFluidStackHooksImpl` (keeping the existing `BlockAndTintGetter` methods intact;
     casts when `instanceof BlockAndTintGetter`, otherwise passes `null`).
 11. `FramedBlocks-12.0.0.jar` (2 sites): remap relocated Catnip 26.4 classes:
     - `net/createmod/catnip/nbt/NBTProcessors` -> `net/createmod/catnip/api/nbt/NBTProcessors`
     - `net/createmod/catnip/components/ComponentProcessors` ->
       `net/createmod/catnip/api/data/component/ComponentProcessors`
 12. `kotlinforforge-6.6.0-all.jar` (JiJ `META-INF/jarjar/thedarkcolour.kfflib-neoforge-6.6.0.jar`,
     1 site): `PoseStackUtilKt.timesAssign(PoseStack, Quaternionf)` replaces removed
     `PoseStack.mulPose(Quaternionf)` with zero-allocation
     `PoseStack.rotateAround(Quaternionfc, 0f, 0f, 0f)`. Modified nested jar is written as
     `STORED` with exact CRC32 and size.
 13. `compactmachines-neoforge-7.0.89.jar` (verified-safe, untouched): verifies
     `PlayerRequestedLeavePacket` is a `java.lang.Record` with `equals(Object)Z`, so
     `StreamCodec.unit(new PlayerRequestedLeavePacket())` in `CMNetworks` is safe.

Usage:
    python port/tools/patch_swarm_w2_abi_core_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_w2_abi_core_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars


def _default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client"


def _find_java() -> str:
    candidates: list[Path] = [
        _default_client_root() / "runtime" / "java-25" / "bin" / "java.exe",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
                for jdk in sorted(adoptium.glob("jdk-25*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("java") or "java"


def _find_javac() -> str:
    candidates: list[Path] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
                for jdk in sorted(adoptium.glob("jdk-*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("javac") or "javac"


JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmW2AbiCorePatcher {
    private static final long FIXED_ENTRY_TIME_MS = 1704067200000L; // 2024-01-01T00:00:00Z

    // Shared descriptors
    private static final String FTS = "net/neoforged/neoforge/client/fluid/FluidTintSource";
    private static final String FTS_OLD_DESC = "(Lnet/neoforged/neoforge/fluids/FluidStack;)I";
    private static final String FTS_NEW_DESC = "(Lnet/minecraft/core/TypedInstance;)I";

    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String MENU_PROVIDER = "net/minecraft/world/MenuProvider";
    private static final String CONSUMER = "java/util/function/Consumer";
    private static final String OPT_INT = "java/util/OptionalInt";
    private static final String OPEN_MENU_OLD_DESC = "(L" + MENU_PROVIDER + ";L" + CONSUMER + ";)L" + OPT_INT + ";";
    private static final String OPEN_MENU_1_DESC = "(L" + MENU_PROVIDER + ";)L" + OPT_INT + ";";
    private static final String OPEN_MENU_WRAP_DESC =
            "(L" + PLAYER + ";L" + MENU_PROVIDER + ";L" + CONSUMER + ";)L" + OPT_INT + ";";

    private static final String MEK_LEGACY_IFACE = "mekanism.api.chemical.IChemicalHandler";
    private static final String MEK_HAS_LEGACY = "oalgo$hasLegacyMekApi";

    private static int pending = 0;
    private static int patchedJars = 0;

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmW2AbiCorePatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply;
        if ("apply".equals(mode)) {
            apply = true;
        } else if ("check".equals(mode)) {
            apply = false;
        } else {
            System.err.println("ERROR: mode must be apply or check, got: " + mode);
            System.exit(2);
            return;
        }
        Path modsDir = Paths.get(args[1]);
        if (!Files.isDirectory(modsDir)) {
            System.err.println("ERROR: mods directory not found: " + modsDir);
            System.exit(2);
            return;
        }

        // 1. AE2-Suite-26.4.jar
        processJar(modsDir, "AE2-Suite-26.4.jar", apply, (zf, updates, adds, notes) -> {
            patchFluidTint(zf, "appeng/client/gui/style/FluidBlitter.class", updates, notes);
            patchFluidTint(zf, "appeng/client/renderer/blockentity/SkyStoneTankRenderer.class", updates, notes);
            patchFluidTint(zf, "appeng/client/renderer/keytypes/FluidKeyRenderer.class", updates, notes);
        });

        // 2. guideme-26.4.1-alpha.jar
        processJar(modsDir, "guideme-26.4.1-alpha.jar", apply, (zf, updates, adds, notes) -> {
            patchFluidTint(zf, "guideme/internal/util/FluidBlitter.class", updates, notes);
        });

        // 3. easy-villagers-neoforge-1.1.49+26.4.jar
        processJar(modsDir, "easy-villagers-neoforge-1.1.49+26.4.jar", apply, (zf, updates, adds, notes) -> {
            String wrap = "de/maxhenkel/easyvillagers/corelib/inventory/OalgoMenuProviderWrapper";
            patchFluidTint(zf, "de/maxhenkel/easyvillagers/corelib/FluidUtils.class", updates, notes);
            ensureMenuWrapper(zf, wrap, adds, notes);
            patchOpenMenu(zf, "de/maxhenkel/easyvillagers/blocks/InventoryViewerBlock.class", SERVER_PLAYER, wrap, updates, notes);
            patchOpenMenu(zf, "de/maxhenkel/easyvillagers/corelib/inventory/TileEntityContainerProvider.class", SERVER_PLAYER, wrap, updates, notes);
        });

        // 4. pipez-neoforge-1.2.33+26.4.jar
        processJar(modsDir, "pipez-neoforge-1.2.33+26.4.jar", apply, (zf, updates, adds, notes) -> {
            String wrap = "de/maxhenkel/pipez/corelib/inventory/OalgoMenuProviderWrapper";
            patchFluidTint(zf, "de/maxhenkel/pipez/corelib/FluidUtils.class", updates, notes);
            ensureMenuWrapper(zf, wrap, adds, notes);
            patchOpenMenu(zf, "de/maxhenkel/pipez/gui/containerfactory/FilterContainerProvider.class", SERVER_PLAYER, wrap, updates, notes);
            patchOpenMenu(zf, "de/maxhenkel/pipez/gui/containerfactory/PipeContainerProvider.class", SERVER_PLAYER, wrap, updates, notes);
            patchOpenMenu(zf, "de/maxhenkel/pipez/corelib/inventory/TileEntityContainerProvider.class", SERVER_PLAYER, wrap, updates, notes);
            patchPipezMekanism(zf, updates, notes);
        });

        // 5. BuildingWands_3.3.5_release_neoforge_26.4.jar
        processJar(modsDir, "BuildingWands_3.3.5_release_neoforge_26.4.jar", apply, (zf, updates, adds, notes) -> {
            String wrap = "net/nicguzzo/wands/compat/OalgoMenuProviderWrapper";
            ensureMenuWrapper(zf, wrap, adds, notes);
            patchOpenMenu(zf, "net/nicguzzo/wands/compat/Compat.class", SERVER_PLAYER, wrap, updates, notes);
        });

        // 6. supermartijn642corelib-1.1.28.1-neoforge-mc26.4.jar
        processJar(modsDir, "supermartijn642corelib-1.1.28.1-neoforge-mc26.4.jar", apply, (zf, updates, adds, notes) -> {
            String wrap = "com/supermartijn642/core/OalgoMenuProviderWrapper";
            ensureMenuWrapper(zf, wrap, adds, notes);
            patchOpenMenu(zf, "com/supermartijn642/core/CommonUtils.class", PLAYER, wrap, updates, notes);
            patchSupermartijnConditionalRecipe(zf, updates, adds, notes);
        });

        // 7. trashcans-1.1.2-neoforge-mc26.4.jar
        processJar(modsDir, "trashcans-1.1.2-neoforge-mc26.4.jar", apply, (zf, updates, adds, notes) -> {
            patchTrashcansMekanism(zf, updates, notes);
        });

        // 8. Mekanism-Suite-26.4.jar
        processJar(modsDir, "Mekanism-Suite-26.4.jar", apply, (zf, updates, adds, notes) -> {
            patchMekanismLaser(zf, updates, notes);
        });

        // 9. fzzy_config-0.7.7+26.4+neoforge.jar
        processJar(modsDir, "fzzy_config-0.7.7+26.4+neoforge.jar", apply, (zf, updates, adds, notes) -> {
            patchFzzyHolderKey(zf, updates, notes);
        });

        // 10. architectury-neoforge-23.2.3.jar
        processJar(modsDir, "architectury-neoforge-23.2.3.jar", apply, (zf, updates, adds, notes) -> {
            patchArchitecturyFluidHooks(zf, updates, notes);
        });

        // 11. FramedBlocks-12.0.0.jar
        processJar(modsDir, "FramedBlocks-12.0.0.jar", apply, (zf, updates, adds, notes) -> {
            patchFramedBlocksCatnip(zf, updates, notes);
        });

        // 12. kotlinforforge-6.6.0-all.jar (nested kfflib JiJ)
        processJar(modsDir, "kotlinforforge-6.6.0-all.jar", apply, (zf, updates, adds, notes) -> {
            patchKotlinForForgePoseStack(zf, updates, notes);
        });

        // 13. compactmachines-neoforge-7.0.89.jar (verify-only)
        verifyCompactMachines(modsDir);

        if (apply) {
            System.out.println("SUMMARY apply: patched_jars=" + patchedJars + " (12 target jars + 1 verify-only)");
            System.exit(0);
        } else {
            if (pending == 0) {
                System.out.println("SUMMARY check: OK (all 13 jars verified clean)");
                System.exit(0);
            } else {
                System.out.println("SUMMARY check: PENDING items=" + pending);
                System.exit(1);
            }
        }
    }

    @FunctionalInterface
    private interface JarPatchFn {
        void run(ZipFile zf, Map<String, byte[]> updates, Map<String, byte[]> adds, List<String> notes) throws Exception;
    }

    private static void processJar(Path modsDir, String jarName, boolean apply, JarPatchFn fn) throws Exception {
        Path jarPath = modsDir.resolve(jarName);
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing required jar: " + jarPath);
        }
        Map<String, byte[]> updates = new LinkedHashMap<>();
        Map<String, byte[]> adds = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            fn.run(zf, updates, adds, notes);
        }
        boolean anyChange = !updates.isEmpty() || !adds.isEmpty();
        if (!anyChange) {
            System.out.println("OK      " + jarName);
            return;
        }
        if (apply) {
            for (Map.Entry<String, byte[]> e : updates.entrySet()) {
                if (e.getKey().endsWith(".class")) {
                    verifyClassBytes(e.getValue(), jarName + "!" + e.getKey());
                }
            }
            for (Map.Entry<String, byte[]> e : adds.entrySet()) {
                if (e.getKey().endsWith(".class")) {
                    verifyClassBytes(e.getValue(), jarName + "!" + e.getKey());
                }
            }
            rewriteJar(jarPath, updates, adds);
            patchedJars++;
            System.out.println("PATCHED " + jarName + " -> " + String.join("; ", notes));
        } else {
            pending += notes.size();
            System.out.println("PENDING " + jarName + " -> " + String.join("; ", notes));
        }
    }

    // -------------------------------------------------------------------------
    // 1/2/3/4: FluidTintSource.colorAsStack descriptor swap
    // -------------------------------------------------------------------------
    private static void patchFluidTint(ZipFile zf, String entry, Map<String, byte[]> updates, List<String> notes) throws IOException {
        byte[] orig = updates.containsKey(entry) ? updates.get(entry) : readEntry(zf, entry);
        ClassNode cn = readClass(orig);
        int hits = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode min
                        && FTS.equals(min.owner) && "colorAsStack".equals(min.name)) {
                    if (FTS_OLD_DESC.equals(min.desc)) {
                        min.desc = FTS_NEW_DESC;
                        hits++;
                    } else if (FTS_NEW_DESC.equals(min.desc)) {
                        already++;
                    }
                }
            }
        }
        if (hits == 0 && already == 0) {
            throw new IllegalStateException("Expected colorAsStack call not found in " + entry);
        }
        if (hits > 0) {
            updates.put(entry, writeClass(cn));
            notes.add(shortName(entry) + ": colorAsStack x" + hits);
        }
    }

    // -------------------------------------------------------------------------
    // 3/4/5/6: openMenu(MenuProvider, Consumer) wrapper + call rewrite
    // -------------------------------------------------------------------------
    private static void ensureMenuWrapper(ZipFile zf, String internalName, Map<String, byte[]> adds, List<String> notes) throws IOException {
        String entry = internalName + ".class";
        byte[] expected = buildMenuWrapperClass(internalName);
        verifyClassBytes(expected, entry);
        ZipEntry ze = zf.getEntry(entry);
        if (ze != null) {
            byte[] cur = readAll(zf, ze);
            if (Arrays.equals(cur, expected)) {
                return;
            }
            throw new IllegalStateException("Existing " + entry + " differs from expected wrapper");
        }
        adds.put(entry, expected);
        notes.add("+" + shortName(entry));
    }

    private static byte[] buildMenuWrapperClass(String internalName) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER | Opcodes.ACC_SYNTHETIC;
        cn.name = internalName;
        cn.superName = "java/lang/Object";
        cn.interfaces = List.of(MENU_PROVIDER);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "delegate", "L" + MENU_PROVIDER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "writer", "L" + CONSUMER + ";", null, null));

        // <init>(MenuProvider, Consumer)
        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(L" + MENU_PROVIDER + ";L" + CONSUMER + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, internalName, "delegate", "L" + MENU_PROVIDER + ";"));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, internalName, "writer", "L" + CONSUMER + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        init.maxStack = 2;
        init.maxLocals = 3;
        cn.methods.add(init);

        // getDisplayName()
        MethodNode gdn = new MethodNode(Opcodes.ACC_PUBLIC, "getDisplayName", "()Lnet/minecraft/network/chat/Component;", null, null);
        gdn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gdn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "delegate", "L" + MENU_PROVIDER + ";"));
        gdn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MENU_PROVIDER, "getDisplayName", "()Lnet/minecraft/network/chat/Component;", true));
        gdn.instructions.add(new InsnNode(Opcodes.ARETURN));
        gdn.maxStack = 1;
        gdn.maxLocals = 1;
        cn.methods.add(gdn);

        // createMenu(int, Inventory, Player)
        String cmDesc = "(ILnet/minecraft/world/entity/player/Inventory;L" + PLAYER + ";)Lnet/minecraft/world/inventory/AbstractContainerMenu;";
        MethodNode cm = new MethodNode(Opcodes.ACC_PUBLIC, "createMenu", cmDesc, null, null);
        cm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cm.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "delegate", "L" + MENU_PROVIDER + ";"));
        cm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MENU_PROVIDER, "createMenu", cmDesc, true));
        cm.instructions.add(new InsnNode(Opcodes.ARETURN));
        cm.maxStack = 4;
        cm.maxLocals = 4;
        cn.methods.add(cm);

        // shouldTriggerClientSideContainerClosingOnOpen()
        MethodNode stc = new MethodNode(Opcodes.ACC_PUBLIC, "shouldTriggerClientSideContainerClosingOnOpen", "()Z", null, null);
        stc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        stc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "delegate", "L" + MENU_PROVIDER + ";"));
        stc.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MENU_PROVIDER, "shouldTriggerClientSideContainerClosingOnOpen", "()Z", true));
        stc.instructions.add(new InsnNode(Opcodes.IRETURN));
        stc.maxStack = 1;
        stc.maxLocals = 1;
        cn.methods.add(stc);

        // writeClientSideData(ServerPlayer, AbstractContainerMenu, RegistryFriendlyByteBuf)
        String wcsdDesc = "(L" + SERVER_PLAYER + ";Lnet/minecraft/world/inventory/AbstractContainerMenu;Lnet/minecraft/network/RegistryFriendlyByteBuf;)V";
        MethodNode wcsd = new MethodNode(Opcodes.ACC_PUBLIC, "writeClientSideData", wcsdDesc, null, null);
        LabelNode lRet = new LabelNode();
        wcsd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wcsd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "writer", "L" + CONSUMER + ";"));
        wcsd.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        wcsd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wcsd.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, internalName, "writer", "L" + CONSUMER + ";"));
        wcsd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wcsd.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));
        wcsd.instructions.add(lRet);
        wcsd.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wcsd.instructions.add(new InsnNode(Opcodes.RETURN));
        wcsd.maxStack = 2;
        wcsd.maxLocals = 4;
        cn.methods.add(wcsd);

        // public static OptionalInt openMenu(Player, MenuProvider, Consumer)
        MethodNode om = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "openMenu", OPEN_MENU_WRAP_DESC, null, null);
        LabelNode lWrap = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        om.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        om.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        om.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lWrap));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        om.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "openMenu", OPEN_MENU_1_DESC, false));
        om.instructions.add(new InsnNode(Opcodes.ARETURN));
        om.instructions.add(lWrap);
        om.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        om.instructions.add(new TypeInsnNode(Opcodes.NEW, internalName));
        om.instructions.add(new InsnNode(Opcodes.DUP));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        om.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        om.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, internalName, "<init>", "(L" + MENU_PROVIDER + ";L" + CONSUMER + ";)V", false));
        om.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "openMenu", OPEN_MENU_1_DESC, false));
        om.instructions.add(new InsnNode(Opcodes.ARETURN));
        om.instructions.add(lEmpty);
        om.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        om.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT_INT, "empty", "()L" + OPT_INT + ";", false));
        om.instructions.add(new InsnNode(Opcodes.ARETURN));
        om.maxStack = 5;
        om.maxLocals = 3;
        cn.methods.add(om);

        return writeClass(cn);
    }

    private static void patchOpenMenu(
            ZipFile zf, String entry, String expectedOwner, String wrapperOwner,
            Map<String, byte[]> updates, List<String> notes) throws IOException {
        byte[] orig = updates.containsKey(entry) ? updates.get(entry) : readEntry(zf, entry);
        ClassNode cn = readClass(orig);
        int hits = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode min && "openMenu".equals(min.name)) {
                    if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && expectedOwner.equals(min.owner)
                            && OPEN_MENU_OLD_DESC.equals(min.desc)) {
                        min.setOpcode(Opcodes.INVOKESTATIC);
                        min.owner = wrapperOwner;
                        min.desc = OPEN_MENU_WRAP_DESC;
                        min.itf = false;
                        hits++;
                    } else if (insn.getOpcode() == Opcodes.INVOKESTATIC
                            && wrapperOwner.equals(min.owner)
                            && OPEN_MENU_WRAP_DESC.equals(min.desc)) {
                        already++;
                    }
                }
            }
        }
        if (hits == 0 && already == 0) {
            throw new IllegalStateException("Expected openMenu(MenuProvider, Consumer) not found in " + entry);
        }
        if (hits > 0) {
            updates.put(entry, writeClass(cn));
            notes.add(shortName(entry) + ": openMenu x" + hits);
        }
    }

    // -------------------------------------------------------------------------
    // Shared helper: private static synthetic boolean oalgo$hasLegacyMekApi()
    // -------------------------------------------------------------------------
    private static MethodNode buildHasLegacyMekApi(String ownerInternal) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MEK_HAS_LEGACY, "()Z", null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/Throwable"));
        InsnList il = mn.instructions;
        il.add(lStart);
        il.add(new LdcInsnNode(MEK_LEGACY_IFACE));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType(ownerInternal)));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lEnd);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 0;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 4. pipez Mekanism 26.4 safe guard
    // -------------------------------------------------------------------------
    private static void patchPipezMekanism(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        String muOwner = "de/maxhenkel/pipez/utils/MekanismUtils";
        String muEntry = muOwner + ".class";
        {
            ClassNode cn = readClass(readEntry(zf, muEntry));
            MethodNode isInst = requireMethod(cn, "isMekanismInstalled", "()Z", muEntry);
            if (findMethod(cn, MEK_HAS_LEGACY, "()Z") == null) {
                cn.methods.add(buildHasLegacyMekApi(muOwner));
                isInst.instructions.clear();
                isInst.tryCatchBlocks.clear();
                isInst.localVariables = null;
                LabelNode lFalse = new LabelNode();
                LabelNode lStore = new LabelNode();
                LabelNode lRet = new LabelNode();
                InsnList il = isInst.instructions;
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, muOwner, "isLoaded", "Ljava/lang/Boolean;"));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
                il.add(new LdcInsnNode("mekanism"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "isLoaded", "(Ljava/lang/String;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, muOwner, MEK_HAS_LEGACY, "()Z", false));
                il.add(new JumpInsnNode(Opcodes.GOTO, lStore));
                il.add(lFalse);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(lStore);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
                il.add(new FieldInsnNode(Opcodes.PUTSTATIC, muOwner, "isLoaded", "Ljava/lang/Boolean;"));
                il.add(lRet);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, muOwner, "isLoaded", "Ljava/lang/Boolean;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                isInst.maxStack = 2;
                isInst.maxLocals = 0;
                updates.put(muEntry, writeClass(cn));
                notes.add("MekanismUtils: guard legacy IChemicalHandler");
            }
        }

        String gptEntry = "de/maxhenkel/pipez/blocks/tileentity/types/GasPipeType.class";
        {
            ClassNode cn = readClass(readEntry(zf, gptEntry));
            MethodNode gc = requireMethod(cn, "getCapability", "()Lnet/neoforged/neoforge/capabilities/BlockCapability;", gptEntry);
            if (!containsInvoke(gc, Opcodes.INVOKESTATIC, muOwner, "isMekanismInstalled", "()Z")) {
                prependNullGuard(gc, muOwner);
                updates.put(gptEntry, writeClass(cn));
                notes.add("GasPipeType.getCapability: null guard");
            }
        }

        String mcOwner = "de/maxhenkel/pipez/capabilities/ModCapabilities";
        String mcEntry = mcOwner + ".class";
        {
            ClassNode cn = readClass(readEntry(zf, mcEntry));
            MethodNode clinit = requireMethod(cn, "<clinit>", "()V", mcEntry);
            if (!containsInvoke(clinit, Opcodes.INVOKESTATIC, muOwner, "isMekanismInstalled", "()Z")) {
                LabelNode lOk = new LabelNode();
                InsnList prefix = new InsnList();
                prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, muOwner, "isMekanismInstalled", "()Z", false));
                prefix.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                prefix.add(new InsnNode(Opcodes.ACONST_NULL));
                prefix.add(new FieldInsnNode(Opcodes.PUTSTATIC, mcOwner, "CHEMICAL_HANDLER_CAPABILITY", "Lnet/neoforged/neoforge/capabilities/BlockCapability;"));
                prefix.add(new InsnNode(Opcodes.ACONST_NULL));
                prefix.add(new FieldInsnNode(Opcodes.PUTSTATIC, mcOwner, "CHEMICAL_HANDLER_ITEM_CAPABILITY", "Lnet/neoforged/neoforge/capabilities/ItemCapability;"));
                prefix.add(new InsnNode(Opcodes.RETURN));
                prefix.add(lOk);
                prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                clinit.instructions.insertBefore(firstCodeInsn(clinit.instructions), prefix);
                updates.put(mcEntry, writeClass(cn));
                notes.add("ModCapabilities.<clinit>: guard IChemicalHandler LDC");
            }
        }

        String gfEntry = "de/maxhenkel/pipez/GasFilter.class";
        {
            ClassNode cn = readClass(readEntry(zf, gfEntry));
            MethodNode lam3 = requireMethod(cn, "lambda$static$3",
                    "(Lde/maxhenkel/pipez/GasFilter$ChemicalTagData;)Lde/maxhenkel/pipez/corelib/tag/Tag;", gfEntry);
            if (!containsInvoke(lam3, Opcodes.INVOKESTATIC, muOwner, "isMekanismInstalled", "()Z")) {
                prependNullGuard(lam3, muOwner);
                updates.put(gfEntry, writeClass(cn));
                notes.add("GasFilter.lambda$static$3: null guard");
            }
        }
    }

    private static void prependNullGuard(MethodNode mn, String muOwner) {
        LabelNode lOk = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, muOwner, "isMekanismInstalled", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        prefix.add(new InsnNode(Opcodes.ACONST_NULL));
        prefix.add(new InsnNode(Opcodes.ARETURN));
        prefix.add(lOk);
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(firstCodeInsn(mn.instructions), prefix);
    }

    // -------------------------------------------------------------------------
    // 6. supermartijn642corelib ConditionalRecipeSerializer.<clinit> StreamCodec.unit(null)
    // -------------------------------------------------------------------------
    private static void patchSupermartijnConditionalRecipe(
            ZipFile zf, Map<String, byte[]> updates, Map<String, byte[]> adds, List<String> notes) throws IOException {
        String codecOwner = "com/supermartijn642/core/data/recipe/OalgoNullStreamCodec";
        String codecEntry = codecOwner + ".class";
        String scIface = "net/minecraft/network/codec/StreamCodec";
        byte[] expectedCodec = buildNullStreamCodec(codecOwner, scIface);
        verifyClassBytes(expectedCodec, codecEntry);
        ZipEntry ze = zf.getEntry(codecEntry);
        if (ze == null) {
            adds.put(codecEntry, expectedCodec);
            notes.add("+OalgoNullStreamCodec.class");
        } else if (!Arrays.equals(readAll(zf, ze), expectedCodec)) {
            throw new IllegalStateException("Existing " + codecEntry + " differs from expected");
        }

        String crsEntry = "com/supermartijn642/core/data/recipe/ConditionalRecipeSerializer.class";
        ClassNode cn = readClass(readEntry(zf, crsEntry));
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V", crsEntry);
        boolean patched = false;
        boolean already = false;
        for (AbstractInsnNode insn : clinit.instructions.toArray()) {
            if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min
                    && scIface.equals(min.owner) && "unit".equals(min.name)
                    && ("(Ljava/lang/Object;)L" + scIface + ";").equals(min.desc)) {
                AbstractInsnNode prev = prevRealInsn(insn);
                if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                    clinit.instructions.remove(prev);
                    clinit.instructions.set(insn, new FieldInsnNode(Opcodes.GETSTATIC, codecOwner, "INSTANCE", "L" + scIface + ";"));
                    patched = true;
                }
            } else if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode fin
                    && codecOwner.equals(fin.owner) && "INSTANCE".equals(fin.name)) {
                already = true;
            }
        }
        if (!patched && !already) {
            throw new IllegalStateException("Expected StreamCodec.unit(null) not found in " + crsEntry);
        }
        if (patched) {
            updates.put(crsEntry, writeClass(cn));
            notes.add("ConditionalRecipeSerializer: OalgoNullStreamCodec");
        }
    }

    private static byte[] buildNullStreamCodec(String internalName, String scIface) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER | Opcodes.ACC_SYNTHETIC;
        cn.name = internalName;
        cn.superName = "java/lang/Object";
        cn.interfaces = List.of(scIface);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "INSTANCE", "L" + scIface + ";", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        init.maxStack = 1;
        init.maxLocals = 1;
        cn.methods.add(init);

        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, internalName));
        clinit.instructions.add(new InsnNode(Opcodes.DUP));
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, internalName, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, internalName, "INSTANCE", "L" + scIface + ";"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        clinit.maxStack = 2;
        clinit.maxLocals = 0;
        cn.methods.add(clinit);

        MethodNode decode = new MethodNode(Opcodes.ACC_PUBLIC, "decode", "(Ljava/lang/Object;)Ljava/lang/Object;", null, null);
        decode.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        decode.instructions.add(new InsnNode(Opcodes.ARETURN));
        decode.maxStack = 1;
        decode.maxLocals = 2;
        cn.methods.add(decode);

        MethodNode encode = new MethodNode(Opcodes.ACC_PUBLIC, "encode", "(Ljava/lang/Object;Ljava/lang/Object;)V", null, null);
        encode.instructions.add(new InsnNode(Opcodes.RETURN));
        encode.maxStack = 0;
        encode.maxLocals = 3;
        cn.methods.add(encode);

        return writeClass(cn);
    }

    // -------------------------------------------------------------------------
    // 7. trashcans Mekanism 26.4 safe guard
    // -------------------------------------------------------------------------
    private static void patchTrashcansMekanism(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        String compOwner = "com/supermartijn642/trashcans/compat/Compatibility";
        String compEntry = compOwner + ".class";
        String mekOn = "com/supermartijn642/trashcans/compat/mekanism/MekanismCompatOn";
        String mekOff = "com/supermartijn642/trashcans/compat/mekanism/MekanismCompatOff";
        ClassNode cn = readClass(readEntry(zf, compEntry));
        MethodNode init = requireMethod(cn, "init", "()V", compEntry);
        if (findMethod(cn, MEK_HAS_LEGACY, "()Z") != null) {
            return;
        }
        cn.methods.add(buildHasLegacyMekApi(compOwner));
        init.instructions.clear();
        init.tryCatchBlocks.clear();
        init.localVariables = null;
        LabelNode lOff = new LabelNode();
        LabelNode lPut = new LabelNode();
        InsnList il = init.instructions;
        il.add(new LdcInsnNode("mekanism"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/supermartijn642/core/CommonUtils", "isModLoaded", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOff));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, compOwner, MEK_HAS_LEGACY, "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOff));
        il.add(new TypeInsnNode(Opcodes.NEW, mekOn));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, mekOn, "<init>", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPut));
        il.add(lOff);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new TypeInsnNode(Opcodes.NEW, mekOff));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, mekOff, "<init>", "()V", false));
        il.add(lPut);
        il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{mekOff}));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, compOwner, "MEKANISM", "L" + mekOff + ";"));
        il.add(new InsnNode(Opcodes.RETURN));
        init.maxStack = 2;
        init.maxLocals = 0;
        updates.put(compEntry, writeClass(cn));
        notes.add("Compatibility.init: guard legacy IChemicalHandler -> MekanismCompatOff");
    }

    // -------------------------------------------------------------------------
    // 8. Mekanism TileEntityBasicLaser.damageShield CommonHooks.onDamageBlock
    // -------------------------------------------------------------------------
    private static void patchMekanismLaser(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        String owner = "mekanism/common/tile/laser/TileEntityBasicLaser";
        String entry = owner + ".class";
        String hooks = "net/neoforged/neoforge/common/CommonHooks";
        String oldDesc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/neoforged/neoforge/common/damagesource/DamageContainer;FZ)Lnet/neoforged/neoforge/event/entity/living/LivingShieldBlockEvent;";
        String newDesc = "(Lnet/minecraft/world/entity/LivingEntity;Lnet/neoforged/neoforge/common/damagesource/DamageContainer;Ljava/util/Optional;Z)Lnet/neoforged/neoforge/event/entity/living/LivingShieldBlockEvent;";
        String helper = "oalgo$onDamageBlock";

        ClassNode cn = readClass(readEntry(zf, entry));
        int hits = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min
                        && oldDesc.equals(min.desc)) {
                    if (hooks.equals(min.owner) && "onDamageBlock".equals(min.name)) {
                        min.owner = owner;
                        min.name = helper;
                        hits++;
                    } else if (owner.equals(min.owner) && helper.equals(min.name)) {
                        already++;
                    }
                }
            }
        }
        boolean hasHelper = findMethod(cn, helper, oldDesc) != null;
        if (hits == 0 && already == 0) {
            throw new IllegalStateException("Expected CommonHooks.onDamageBlock call not found in " + entry);
        }
        if (hits > 0 || !hasHelper) {
            if (!hasHelper) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, oldDesc, null, null);
                LabelNode lEmpty = new LabelNode();
                LabelNode lCall = new LabelNode();
                InsnList il = h.instructions;
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
                il.add(new VarInsnNode(Opcodes.FLOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                il.add(new JumpInsnNode(Opcodes.GOTO, lCall));
                il.add(lEmpty);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                il.add(lCall);
                il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/util/Optional"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, hooks, "onDamageBlock", newDesc, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                h.maxStack = 4;
                h.maxLocals = 5;
                cn.methods.add(h);
            }
            updates.put(entry, writeClass(cn));
            notes.add("TileEntityBasicLaser: oalgo$onDamageBlock x" + hits);
        }
    }

    // -------------------------------------------------------------------------
    // 9. fzzy_config Holder.getKey() -> Holder.keyOrNull()
    // -------------------------------------------------------------------------
    private static void patchFzzyHolderKey(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        String entry = "me/fzzyhmstrs/fzzy_config/validation/minecraft/ValidatedIdentifier$Companion.class";
        String holder = "net/minecraft/core/Holder";
        String desc = "()Lnet/minecraft/resources/ResourceKey;";
        ClassNode cn = readClass(readEntry(zf, entry));
        int hits = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode min
                        && holder.equals(min.owner) && desc.equals(min.desc)) {
                    if ("getKey".equals(min.name)) {
                        min.name = "keyOrNull";
                        hits++;
                    } else if ("keyOrNull".equals(min.name)) {
                        already++;
                    }
                }
            }
        }
        if (hits == 0 && already == 0) {
            throw new IllegalStateException("Expected Holder.getKey() calls not found in " + entry);
        }
        if (hits > 0) {
            updates.put(entry, writeClass(cn));
            notes.add("ValidatedIdentifier$Companion: keyOrNull x" + hits);
        }
    }

    // -------------------------------------------------------------------------
    // 10. architectury ClientFluidStackHooksImpl BlockAndLightGetter bridges
    // -------------------------------------------------------------------------
    private static void patchArchitecturyFluidHooks(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        String owner = "dev/architectury/hooks/client/fluid/neoforge/ClientFluidStackHooksImpl";
        String entry = owner + ".class";
        String balg = "net/minecraft/world/level/BlockAndLightGetter";
        String batg = "net/minecraft/client/renderer/block/BlockAndTintGetter";
        String mid = "Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/material/FluidState;";
        String sprite = "Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;";
        String[][] targets = {
                {"getStillTexture", sprite, "A"},
                {"getFlowingTexture", sprite, "A"},
                {"getColor", "I", "I"},
        };
        ClassNode cn = readClass(readEntry(zf, entry));
        int added = 0;
        for (String[] t : targets) {
            String name = t[0];
            String ret = t[1];
            boolean isInt = "I".equals(t[2]);
            String lightDesc = "(L" + balg + ";" + mid + ")" + ret;
            String tintDesc = "(L" + batg + ";" + mid + ")" + ret;
            if (findMethod(cn, name, tintDesc) == null) {
                throw new IllegalStateException("Missing target " + name + tintDesc + " in " + entry);
            }
            if (findMethod(cn, name, lightDesc) != null) {
                continue;
            }
            MethodNode bridge = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, name, lightDesc, null, null);
            LabelNode lNull = new LabelNode();
            LabelNode lCall = new LabelNode();
            InsnList il = bridge.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, batg));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, batg));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCall));
            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(lCall);
            il.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{batg}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, name, tintDesc, false));
            il.add(new InsnNode(isInt ? Opcodes.IRETURN : Opcodes.ARETURN));
            bridge.maxStack = 3;
            bridge.maxLocals = 3;
            cn.methods.add(bridge);
            added++;
        }
        if (added > 0) {
            updates.put(entry, writeClass(cn));
            notes.add("ClientFluidStackHooksImpl: +BlockAndLightGetter bridges x" + added);
        }
    }

    // -------------------------------------------------------------------------
    // 11. FramedBlocks -> relocated Catnip 26.4 classes
    // -------------------------------------------------------------------------
    private static void patchFramedBlocksCatnip(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        remapStaticOwner(zf,
                "io/github/xfacthd/framedblocks/common/compat/create/schematic/nbt/FramedItemFrameSafeNbtWriter.class",
                "net/createmod/catnip/nbt/NBTProcessors",
                "net/createmod/catnip/api/nbt/NBTProcessors",
                "itemProcessor",
                updates, notes);
        remapStaticOwner(zf,
                "io/github/xfacthd/framedblocks/common/compat/create/schematic/requirements/FramedItemFrameBlockEntityItemRequirement.class",
                "net/createmod/catnip/components/ComponentProcessors",
                "net/createmod/catnip/api/data/component/ComponentProcessors",
                "withUnsafeComponentsDiscarded",
                updates, notes);
    }

    private static void remapStaticOwner(
            ZipFile zf, String entry, String oldOwner, String newOwner, String methodName,
            Map<String, byte[]> updates, List<String> notes) throws IOException {
        ClassNode cn = readClass(readEntry(zf, entry));
        int hits = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode min
                        && methodName.equals(min.name)) {
                    if (oldOwner.equals(min.owner)) {
                        min.owner = newOwner;
                        hits++;
                    } else if (newOwner.equals(min.owner)) {
                        already++;
                    }
                }
            }
        }
        if (hits == 0 && already == 0) {
            throw new IllegalStateException("Expected " + methodName + " call not found in " + entry);
        }
        if (hits > 0) {
            updates.put(entry, writeClass(cn));
            notes.add(shortName(entry) + ": remap " + methodName + " x" + hits);
        }
    }

    // -------------------------------------------------------------------------
    // 12. kotlinforforge!kfflib PoseStackUtilKt.timesAssign
    // -------------------------------------------------------------------------
    private static void patchKotlinForForgePoseStack(ZipFile zf, Map<String, byte[]> updates, List<String> notes) throws IOException {
        String jijName = "META-INF/jarjar/thedarkcolour.kfflib-neoforge-6.6.0.jar";
        String targetCls = "thedarkcolour/kotlinforforge/neoforge/forge/PoseStackUtilKt.class";
        ZipEntry jijZe = zf.getEntry(jijName);
        if (jijZe == null) {
            throw new FileNotFoundException("Missing nested jar: " + jijName);
        }
        byte[] jijBytes = readAll(zf, jijZe);
        Path tmpIn = Files.createTempFile("kfflib_in_", ".jar");
        try {
            Files.write(tmpIn, jijBytes);
            byte[] clsBytes;
            try (ZipFile inner = new ZipFile(tmpIn.toFile())) {
                clsBytes = readEntry(inner, targetCls);
            }
            ClassNode cn = readClass(clsBytes);
            MethodNode mn = requireMethod(cn, "timesAssign",
                    "(Lcom/mojang/blaze3d/vertex/PoseStack;Lorg/joml/Quaternionf;)V", jijName + "!" + targetCls);
            String ps = "com/mojang/blaze3d/vertex/PoseStack";
            int hits = 0;
            int already = 0;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode min && ps.equals(min.owner)) {
                    if ("mulPose".equals(min.name) && "(Lorg/joml/Quaternionf;)V".equals(min.desc)) {
                        InsnList rep = new InsnList();
                        rep.add(new InsnNode(Opcodes.FCONST_0));
                        rep.add(new InsnNode(Opcodes.FCONST_0));
                        rep.add(new InsnNode(Opcodes.FCONST_0));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ps, "rotateAround", "(Lorg/joml/Quaternionfc;FFF)V", false));
                        mn.instructions.insertBefore(insn, rep);
                        mn.instructions.remove(insn);
                        hits++;
                    } else if ("rotateAround".equals(min.name) && "(Lorg/joml/Quaternionfc;FFF)V".equals(min.desc)) {
                        already++;
                    }
                }
            }
            if (hits == 0 && already == 0) {
                throw new IllegalStateException("Expected PoseStack.mulPose(Quaternionf) not found in " + targetCls);
            }
            boolean needsStore = jijZe.getMethod() != ZipEntry.STORED;
            if (hits > 0) {
                byte[] newCls = writeClass(cn);
                verifyClassBytes(newCls, jijName + "!" + targetCls);
                Map<String, byte[]> innerUpdates = Map.of(targetCls, newCls);
                rewriteJar(tmpIn, innerUpdates, Map.of());
                updates.put(jijName, Files.readAllBytes(tmpIn));
                notes.add("kfflib!PoseStackUtilKt: mulPose->rotateAround(0,0,0) + STORED");
            } else if (needsStore) {
                updates.put(jijName, jijBytes);
                notes.add("kfflib: rewrite nested jar as STORED");
            }
        } finally {
            Files.deleteIfExists(tmpIn);
        }
    }

    // -------------------------------------------------------------------------
    // 13. compactmachines verify-only
    // -------------------------------------------------------------------------
    private static void verifyCompactMachines(Path modsDir) throws IOException {
        String jarName = "compactmachines-neoforge-7.0.89.jar";
        Path jarPath = modsDir.resolve(jarName);
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing required jar: " + jarPath);
        }
        String entry = "dev/compactmods/machines/network/room/PlayerRequestedLeavePacket.class";
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ClassNode cn = readClass(readEntry(zf, entry));
            boolean isRecord = "java/lang/Record".equals(cn.superName);
            boolean hasEquals = findMethod(cn, "equals", "(Ljava/lang/Object;)Z") != null;
            if (!isRecord || !hasEquals) {
                throw new IllegalStateException(
                        "PlayerRequestedLeavePacket is not a Record with equals(Object): super="
                                + cn.superName + " hasEquals=" + hasEquals);
            }
        }
        System.out.println("OK      " + jarName + " (verify-only: PlayerRequestedLeavePacket is Record with equals)");
    }

    // -------------------------------------------------------------------------
    // ASM & ZIP utilities
    // -------------------------------------------------------------------------
    private static ClassNode readClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc, String ctx) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + name + desc + " in " + ctx);
        }
        return mn;
    }

    private static boolean containsInvoke(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == opcode && insn instanceof MethodInsnNode min
                    && owner.equals(min.owner) && name.equals(min.name) && desc.equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode firstCodeInsn(InsnList il) {
        for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                return n;
            }
        }
        return il.getFirst();
    }

    private static AbstractInsnNode prevRealInsn(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
            if (p.getOpcode() >= 0) {
                return p;
            }
        }
        return null;
    }

    private static String shortName(String entry) {
        int i = entry.lastIndexOf('/');
        return i >= 0 ? entry.substring(i + 1) : entry;
    }

    private static void verifyClassBytes(byte[] bytes, String name) {
        StringWriter sw = new StringWriter();
        try {
            ClassReader cr = new ClassReader(bytes);
            CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
            cr.accept(cca, 0);
        } catch (Throwable t) {
            t.printStackTrace(new PrintWriter(sw));
            throw new IllegalStateException("CheckClassAdapter failed for " + name + ":\n" + sw, t);
        }
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) {
            throw new FileNotFoundException("Missing entry: " + name + " in " + zf.getName());
        }
        return readAll(zf, ze);
    }

    private static byte[] readAll(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates, Map<String, byte[]> adds) throws IOException {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmw2abi.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                boolean classDefaultStored = false;
                Enumeration<? extends ZipEntry> scan = inZip.entries();
                while (scan.hasMoreElements()) {
                    ZipEntry e = scan.nextElement();
                    if (e.getName().endsWith(".class")) {
                        classDefaultStored = (e.getMethod() == ZipEntry.STORED);
                        break;
                    }
                }
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    byte[] replacement = updates.get(name);
                    byte[] raw;
                    ZipEntry outEntry = new ZipEntry(name);
                    boolean isNestedJar = name.toLowerCase(Locale.ROOT).endsWith(".jar");
                    boolean keepStored;
                    if (replacement != null) {
                        raw = replacement;
                        outEntry.setTime(FIXED_ENTRY_TIME_MS);
                        keepStored = ze.isDirectory() || ze.getMethod() == ZipEntry.STORED || isNestedJar;
                    } else {
                        raw = readAll(inZip, ze);
                        if (ze.getLastModifiedTime() != null) {
                            outEntry.setLastModifiedTime(ze.getLastModifiedTime());
                        }
                        if (ze.getExtra() != null) {
                            outEntry.setExtra(ze.getExtra());
                        }
                        if (ze.getComment() != null) {
                            outEntry.setComment(ze.getComment());
                        }
                        keepStored = ze.isDirectory() || ze.getMethod() == ZipEntry.STORED;
                    }
                    writeZipEntry(outZip, outEntry, raw, keepStored);
                }
                for (Map.Entry<String, byte[]> add : adds.entrySet()) {
                    String name = add.getKey();
                    byte[] raw = add.getValue();
                    ZipEntry outEntry = new ZipEntry(name);
                    outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    boolean keepStored = name.toLowerCase(Locale.ROOT).endsWith(".jar")
                            || (name.endsWith(".class") && classDefaultStored);
                    writeZipEntry(outZip, outEntry, raw, keepStored);
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }

    private static void writeZipEntry(ZipOutputStream outZip, ZipEntry outEntry, byte[] raw, boolean stored) throws IOException {
        if (stored) {
            CRC32 crc = new CRC32();
            crc.update(raw);
            outEntry.setMethod(ZipEntry.STORED);
            outEntry.setSize(raw.length);
            outEntry.setCompressedSize(raw.length);
            outEntry.setCrc(crc.getValue());
        } else {
            outEntry.setMethod(ZipEntry.DEFLATED);
        }
        outZip.putNextEntry(outEntry);
        if (raw.length > 0) {
            outZip.write(raw);
        }
        outZip.closeEntry();
    }
}
"""


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_javac()
    java = _find_java()
    with tempfile.TemporaryDirectory(prefix="swarm_w2_abi_core_") as td:
        td_path = Path(td)
        src = td_path / "SwarmW2AbiCorePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if c_res.returncode != 0:
            out = c_res.stdout.decode("utf-8", errors="replace")
            err = c_res.stderr.decode("utf-8", errors="replace")
            print(f"ERROR: javac failed:\n{out}{err}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmW2AbiCorePatcher", mode, str(mods_dir)],
            capture_output=True,
        )
        out = r_res.stdout.decode("utf-8", errors="replace").strip()
        err = r_res.stderr.decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Wave 2 core P0/P1 ABI fixes (13 jars)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check fixes in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2
    return run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
