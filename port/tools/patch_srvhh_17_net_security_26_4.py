#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for server packet/network
security & anti-crash hardening across non-Create R2 suites (MC 26.4).

Confirmed bytecode fixes (14 JARs, 33 classes, 38 methods):

=== Tier 1: Remote OOM / DoS Decode Exploits (unbounded readVarInt/readInt) ===

1. `FluxNetworks-26.4-8.1.0-SNAPSHOT.jar`:
   - `sonar/fluxnetworks/register/Messages`:
     * `onUpdateNetwork`, `onEditConnection`, `onDisconnect`: enforce upper
       bound `<= 4096` (throwing `IllegalArgumentException`, matching existing
       `size <= 0` handling and `onUpdateConnections`'s `size > 7` bound) before
       allocating `new int[size]` / `new ArrayList<>(size)`.

2. `McJty-Suite-26.4.jar`:
   - `mcjty/lib/network/NetworkTools`:
     * `readStringList`, `readItemStackList`, `readBlockPosList`: validate
       `0 <= size <= 65536` (throwing `IllegalArgumentException`) and cap
       initial `ArrayList` capacity at `Math.min(size, 256)` so truncated
       packets cannot trigger pre-EOF heap exhaustion.

3. `ImmersiveEngineering-Suite-26.4.jar`:
   - `blusunrize/immersiveengineering/common/network/PacketUtils`:
     * `readList`: validate `0 <= size <= 65536` and cap initial `ArrayList`
       capacity at `Math.min(size, 256)`.

4. `Titanium-Suite-26.4.jar`:
   - `com/hrznstudio/titanium/network/CompoundSerializableDataHandler`:
     * `readRegistryArray`, `readIngredientArray`: validate
       `0 <= size <= 65536` before allocating `new ResourceKey[size]` /
       `new Ingredient[size]`.

5. `Storage-Addons-Suite-26.4.jar`:
   - `de/maxhenkel/pipez/corelib/codec/CodecUtils$3` & `$4`:
     * `decode`: validate `0 <= size <= 65536` and cap initial `ArrayList`
       capacity at `Math.min(size, 256)`.

6. `QoL-Bundle-26.4.jar`:
   - `de/maxhenkel/easyvillagers/corelib/codec/CodecUtils$3` & `$4`:
     * `decode`: validate `0 <= size <= 65536` and cap initial `ArrayList`
       capacity at `Math.min(size, 256)`.
   - `de/maxhenkel/gravestone/corelib/codec/CodecUtils$3` & `$4`:
     * `decode`: validate `0 <= size <= 65536` and cap initial `ArrayList`
       capacity at `Math.min(size, 256)`.

=== Tier 2: Chunk Force-Load, Cross-Dimension Grief, XP Theft & Spectator ===

All proximity-gated handlers add `oalgo$canAccess(Player, Level, BlockPos)`:
  `player != null && !player.isSpectator() && level != null && pos != null
   && level.isLoaded(pos)
   && player.distanceToSqr(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5) <= 256.0`
(16-block radius: generous for modded reach & latency while completely blocking
cross-base/cross-dimension griefing, remote XP theft, spectator abuse, and
arbitrary synchronous chunk loading via `level.getBlockEntity(pos)`.)

7. `hexerei-26.4.jar` (9 C2S `*ToServer` handlers):
   - `DrainCauldronToServer#onServerReceived` (`cauldronPos`)
   - `BookBookmarkDeleteToServer#onServerReceived` (`bookAltar`)
   - `BookBookmarkPageToServer#onServerReceived` (`bookAltar`)
   - `BookBookmarkSwapToServer#onServerReceived` (`bookAltar`)
   - `BookTurnPageToServer#onServerReceived` (`bookAltar`)
   - `CofferSyncCrowButtonToServer#onServerReceived` (`cofferTile`)
   - `HerbJarSyncCrowButtonToServer#onServerReceived` (`herbJarTile`)
   - `RecipeToServer#onServerReceived` (`pos`, also null-safe!)
   - `UpdateBookDataToServer#onServerReceived`: rejects spectators at entry
     and guards the altar branch (`type != 0`, `pos`) with `oalgo$canAccess`.

8. `Cucumber-Suite-26.4.jar` (ExtendedCrafting, 5 `playToServer` payloads):
   - `EjectModeSwitchPayload#lambda$handleServer$0` (`pos`)
   - `InputLimitSwitchPayload#lambda$handleServer$0` (`pos`)
   - `RunningSwitchPayload#lambda$handleServer$0` (`pos`)
   - `SaveRecipePayload#lambda$handleServer$0` (`pos`)
   - `SelectRecipePayload#lambda$handleServer$0` (`pos`)

9. `IronsSpellbooks-Suite-26.4.jar`:
   - `ScrollForgeSelectSpellPacket#lambda$handle$0` (`pos`)

10. `ArsNouveau-Suite-26.4.jar`:
    - `PacketSetScribeRecipe#onServerReceived` (`scribePos`): full
      `oalgo$canAccess` guard.
    - `PacketMountCamera#onServerReceived` (`pos`): rejects spectators and
      unloaded chunks (jumping to the existing `ars_nouveau.camera.not_loaded`
      message branch). Preserves intentional remote camera mounting for loaded
      cameras.
    - `PacketClientRequestDim#onServerReceived` (`pos`): guards
      `level != null && pos != null && level.isLoaded(pos)` before
      `getBlockEntity(pos)`.

11. `AE2-Suite-26.4.jar` (AppliedExperienced):
    - `es/degrassi/appex/network/client/CExperienceButtonClickedPacket#handle`
      (`entityPos`): blocks remote XP drain/injection & chunk force-load.
    - `es/degrassi/appex/network/client/CInvertExperienceButtonClickedPacket#handle`
      (`pos`): blocks remote invert toggle & chunk force-load.

12. `Supplementaries-Suite-26.4.jar` (Amendments):
    - `net/mehvahdjukaar/amendments/common/network/ServerBoundSyncLecternBookMessage#handle`
      (`pos`): blocks remote lectern overwrite & chunk force-load.

13. `StorageNetwork-Suite-26.4.jar` (flib):
    - `com/lothrazar/library/packet/BlockFacadeMessage#lambda$handle$0` (`pos`):
      preserves existing `hasChunkAt(pos)` and adds `!isSpectator()` + 16-block
      reach check.

14. `Occultism-Suite-26.4.jar`:
    - `com/klikli_dev/occultism/network/messages/MessageOpenStorageRemote#onServerReceived`:
      adds `level != null && pos != null && level.isLoaded(pos)` before
      `level.getBlockEntity(pos)` (prevents NPE on missing dimension and
      prevents force-loading arbitrary unloaded chunks while preserving
      cross-dimensional access to loaded/chunkloaded controllers).

Usage:
  py -B port/tools/patch_srvhh_17_net_security_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_srvhh_17_net_security_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

JAR_SPEC: dict[str, list[tuple[str, str]]] = {
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar": [
        ("flux_messages", "sonar/fluxnetworks/register/Messages.class"),
    ],
    "McJty-Suite-26.4.jar": [
        ("mcjty_net_tools", "mcjty/lib/network/NetworkTools.class"),
    ],
    "ImmersiveEngineering-Suite-26.4.jar": [
        ("ie_packet_utils", "blusunrize/immersiveengineering/common/network/PacketUtils.class"),
    ],
    "Titanium-Suite-26.4.jar": [
        ("titanium_data", "com/hrznstudio/titanium/network/CompoundSerializableDataHandler.class"),
    ],
    "Storage-Addons-Suite-26.4.jar": [
        ("pipez_codec3", "de/maxhenkel/pipez/corelib/codec/CodecUtils$3.class"),
        ("pipez_codec4", "de/maxhenkel/pipez/corelib/codec/CodecUtils$4.class"),
    ],
    "QoL-Bundle-26.4.jar": [
        ("ev_codec3", "de/maxhenkel/easyvillagers/corelib/codec/CodecUtils$3.class"),
        ("ev_codec4", "de/maxhenkel/easyvillagers/corelib/codec/CodecUtils$4.class"),
        ("gs_codec3", "de/maxhenkel/gravestone/corelib/codec/CodecUtils$3.class"),
        ("gs_codec4", "de/maxhenkel/gravestone/corelib/codec/CodecUtils$4.class"),
    ],
    "hexerei-26.4.jar": [
        ("hex_drain", "net/joefoxe/hexerei/util/message/DrainCauldronToServer.class"),
        ("hex_bm_del", "net/joefoxe/hexerei/util/message/BookBookmarkDeleteToServer.class"),
        ("hex_bm_page", "net/joefoxe/hexerei/util/message/BookBookmarkPageToServer.class"),
        ("hex_bm_swap", "net/joefoxe/hexerei/util/message/BookBookmarkSwapToServer.class"),
        ("hex_turn", "net/joefoxe/hexerei/util/message/BookTurnPageToServer.class"),
        ("hex_coffer", "net/joefoxe/hexerei/util/message/CofferSyncCrowButtonToServer.class"),
        ("hex_herb", "net/joefoxe/hexerei/util/message/HerbJarSyncCrowButtonToServer.class"),
        ("hex_recipe", "net/joefoxe/hexerei/util/message/RecipeToServer.class"),
        ("hex_book_data", "net/joefoxe/hexerei/util/message/UpdateBookDataToServer.class"),
    ],
    "Cucumber-Suite-26.4.jar": [
        ("ec_eject", "com/blakebr0/extendedcrafting/network/payload/EjectModeSwitchPayload.class"),
        ("ec_limit", "com/blakebr0/extendedcrafting/network/payload/InputLimitSwitchPayload.class"),
        ("ec_run", "com/blakebr0/extendedcrafting/network/payload/RunningSwitchPayload.class"),
        ("ec_save", "com/blakebr0/extendedcrafting/network/payload/SaveRecipePayload.class"),
        ("ec_select", "com/blakebr0/extendedcrafting/network/payload/SelectRecipePayload.class"),
    ],
    "IronsSpellbooks-Suite-26.4.jar": [
        ("iss_scroll_forge", "io/redspace/ironsspellbooks/network/ScrollForgeSelectSpellPacket.class"),
    ],
    "ArsNouveau-Suite-26.4.jar": [
        ("ars_scribe", "com/hollingsworth/arsnouveau/common/network/PacketSetScribeRecipe.class"),
        ("ars_camera", "com/hollingsworth/arsnouveau/common/network/PacketMountCamera.class"),
        ("ars_planarium", "com/hollingsworth/arsnouveau/common/network/PacketClientRequestDim.class"),
    ],
    "AE2-Suite-26.4.jar": [
        ("appex_xp", "es/degrassi/appex/network/client/CExperienceButtonClickedPacket.class"),
        ("appex_invert", "es/degrassi/appex/network/client/CInvertExperienceButtonClickedPacket.class"),
    ],
    "Supplementaries-Suite-26.4.jar": [
        ("amend_lectern", "net/mehvahdjukaar/amendments/common/network/ServerBoundSyncLecternBookMessage.class"),
    ],
    "StorageNetwork-Suite-26.4.jar": [
        ("flib_facade", "com/lothrazar/library/packet/BlockFacadeMessage.class"),
    ],
    "Occultism-Suite-26.4.jar": [
        ("occ_remote", "com/klikli_dev/occultism/network/messages/MessageOpenStorageRemote.class"),
    ],
}

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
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
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSrvhh17NetSec {
    static final String MARKER = "oalgo$srvhh17NetSec264";
    static final String CAN_ACCESS = "oalgo$srvhh17CanAccess";
    static final String IS_LOADED_ONLY = "oalgo$srvhh17IsLoaded";
    static final String CHECK_SIZE = "oalgo$srvhh17CheckSize";
    static final String CAP_INIT = "oalgo$srvhh17CapInit";

    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String IPAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    static final String MSG_CTX = "net/mehvahdjukaar/moonlight/api/platform/network/Message$Context";

    static final int MAX_FLUX_LIST = 4096;
    static final int MAX_GENERIC_LIST = 65536;
    static final int MAX_INIT_CAP = 256;
    static final double MAX_REACH_SQR = 256.0D; // 16 blocks

    static ClassNode readClass(Path p, String expectedName) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!expectedName.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name + " (expected " + expectedName + ")");
        }
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return m;
    }

    static void addMarker(ClassNode cn) {
        if (findMethod(cn, MARKER, "()V") != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER, "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 0;
        m.maxLocals = 0;
        cn.methods.add(m);
    }

    static void addCheckSizeHelper(ClassNode cn, int maxVal) {
        String desc = "(I)I";
        if (findMethod(cn, CHECK_SIZE, desc) != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, CHECK_SIZE, desc, null, null);
        InsnList il = m.instructions;
        LabelNode lBad = new LabelNode();
        LabelNode lOk = new LabelNode();
        // if (size < 0 || size > maxVal) throw new IllegalArgumentException(...)
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new LdcInsnNode(Integer.valueOf(maxVal)));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lOk));
        il.add(lBad);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { Opcodes.INTEGER }, 0, new Object[] {}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Packet collection size out of bounds"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { Opcodes.INTEGER }, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 3;
        m.maxLocals = 1;
        cn.methods.add(m);
    }

    static void addCapInitHelper(ClassNode cn) {
        String desc = "(I)I";
        if (findMethod(cn, CAP_INIT, desc) != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, CAP_INIT, desc, null, null);
        InsnList il = m.instructions;
        // return Math.min(size, MAX_INIT_CAP);
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new LdcInsnNode(Integer.valueOf(MAX_INIT_CAP)));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 2;
        m.maxLocals = 1;
        cn.methods.add(m);
    }

    /**
     * Adds:
     *   private static boolean oalgo$srvhh17CanAccess(Player p, Level l, BlockPos pos) {
     *       if (p == null || p.isSpectator() || l == null || pos == null) return false;
     *       if (!l.isLoaded(pos)) return false;
     *       return p.distanceToSqr(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5) <= 256.0;
     *   }
     */
    static void addCanAccessHelper(ClassNode cn) {
        String desc = "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z";
        if (findMethod(cn, CAN_ACCESS, desc) != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, CAN_ACCESS, desc, null, null);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lTrue = new LabelNode();
        Object[] locals = new Object[] { PLAYER, LEVEL, BLOCK_POS };

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(Double.valueOf(0.5D)));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(Double.valueOf(0.5D)));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new LdcInsnNode(Double.valueOf(0.5D)));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "distanceToSqr", "(DDD)D", false));
        il.add(new LdcInsnNode(Double.valueOf(MAX_REACH_SQR)));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLE, lTrue));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 3, locals, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_NEW, 3, locals, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 7;
        m.maxLocals = 3;
        cn.methods.add(m);
    }

    /**
     * Adds:
     *   private static boolean oalgo$srvhh17IsLoaded(Level l, BlockPos pos) {
     *       return l != null && pos != null && l.isLoaded(pos);
     *   }
     */
    static void addIsLoadedHelper(ClassNode cn) {
        String desc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z";
        if (findMethod(cn, IS_LOADED_ONLY, desc) != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, IS_LOADED_ONLY, desc, null, null);
        InsnList il = m.instructions;
        LabelNode lFalse = new LabelNode();
        Object[] locals = new Object[] { LEVEL, BLOCK_POS };
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 2, locals, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 2;
        m.maxLocals = 2;
        cn.methods.add(m);
    }

    static Object[] entryLocals(ClassNode cn, MethodNode mn) {
        boolean isStatic = (mn.access & Opcodes.ACC_STATIC) != 0;
        Type[] args = Type.getArgumentTypes(mn.desc);
        Object[] out = new Object[args.length + (isStatic ? 0 : 1)];
        int idx = 0;
        if (!isStatic) out[idx++] = cn.name;
        for (Type t : args) {
            out[idx++] = switch (t.getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
                case Type.FLOAT -> Opcodes.FLOAT;
                case Type.LONG -> Opcodes.LONG;
                case Type.DOUBLE -> Opcodes.DOUBLE;
                default -> t.getInternalName();
            };
        }
        return out;
    }

    static void patchArrayListCapAfterRead(ClassNode cn, MethodNode mn, String readMethodName, boolean alsoCapInit) {
        boolean found = false;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        for (AbstractInsnNode insn : arr) {
            if (insn instanceof MethodInsnNode mi && mi.name.equals(readMethodName)
                && (mi.desc.equals("()I")) && mi.owner.contains("ByteBuf")) {
                InsnList guard = new InsnList();
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CHECK_SIZE, "(I)I", false));
                mn.instructions.insert(insn, guard);
                found = true;
                break;
            }
        }
        if (!found) {
            throw new IllegalStateException("Could not find " + readMethodName + "()I in " + cn.name + "." + mn.name + mn.desc);
        }
        if (alsoCapInit) {
            boolean foundInit = false;
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof MethodInsnNode mi && mi.owner.equals("java/util/ArrayList")
                    && mi.name.equals("<init>") && mi.desc.equals("(I)V")) {
                    mn.instructions.insertBefore(insn,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAP_INIT, "(I)I", false));
                    foundInit = true;
                    break;
                }
            }
            if (!foundInit) {
                throw new IllegalStateException("Could not find new ArrayList(I) in " + cn.name + "." + mn.name + mn.desc);
            }
        }
    }

    static void patchFluxMessage(ClassNode cn, String methodName) {
        MethodNode mn = requireMethod(cn, methodName, null);
        // onUpdateNetwork reads readVarInt() once before newarray int;
        // onEditConnection/onDisconnect read readInt() then readVarInt() before new ArrayList(I)
        patchArrayListCapAfterRead(cn, mn, "readVarInt", !methodName.equals("onUpdateNetwork"));
    }

    static void insertEntryGuard(ClassNode cn, MethodNode mn, InsnList checkPrefix) {
        LabelNode lOk = new LabelNode();
        InsnList il = new InsnList();
        il.add(checkPrefix);
        il.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lOk);
        Object[] locals = entryLocals(cn, mn);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[] {}));
        mn.instructions.insert(il);
    }

    // Instance method onServerReceived(MinecraftServer, ServerPlayer) with BlockPos field on `this`
    static void guardHexerei(ClassNode cn, String posField) {
        addCanAccessHelper(cn);
        MethodNode mn = requireMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;L" + SERVER_PLAYER + ";)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, posField, "L" + BLOCK_POS + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAN_ACCESS,
            "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        insertEntryGuard(cn, mn, pre);
    }

    // UpdateBookDataToServer: reject spectators at entry, AND guard altar branch before getBlockEntity
    static void guardHexereiBookData(ClassNode cn) {
        addCanAccessHelper(cn);
        MethodNode mn = requireMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;L" + SERVER_PLAYER + ";)V");
        // Entry: if (player.isSpectator()) return;
        LabelNode lNotSpec = new LabelNode();
        InsnList entry = new InsnList();
        entry.add(new VarInsnNode(Opcodes.ALOAD, 2));
        entry.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false));
        entry.add(new JumpInsnNode(Opcodes.IFEQ, lNotSpec));
        entry.add(new InsnNode(Opcodes.RETURN));
        entry.add(lNotSpec);
        Object[] locals = entryLocals(cn, mn);
        entry.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[] {}));
        mn.instructions.insert(entry);

        // Altar branch: find the `getBlockEntity` call and insert guard right before its preceding `aload 2`
        MethodInsnNode getBe = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && mi.name.equals("getBlockEntity")) {
                getBe = mi;
                break;
            }
        }
        if (getBe == null) {
            throw new IllegalStateException("Missing getBlockEntity in " + cn.name);
        }
        // Walk back to the start of `aload 2; invokevirtual level(); aload 0; getfield pos; invokevirtual getBlockEntity`
        AbstractInsnNode anchor = getBe;
        int steps = 0;
        while (anchor != null && steps < 4) {
            anchor = anchor.getPrevious();
            if (!(anchor instanceof LabelNode) && !(anchor instanceof FrameNode) && !(anchor instanceof org.objectweb.asm.tree.LineNumberNode)) {
                steps++;
            }
        }
        if (!(anchor instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2)) {
            throw new IllegalStateException("Unexpected altar branch anchor in " + cn.name + ": " + anchor);
        }
        LabelNode lOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAN_ACCESS,
            "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lOk);
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[] {}));
        mn.instructions.insertBefore(anchor, guard);
    }

    // Static lambda(IPayloadContext, Payload) with BlockPos field on arg 1
    static void guardPayloadLambda(ClassNode cn, String methodName, String posField) {
        addCanAccessHelper(cn);
        MethodNode mn = requireMethod(cn, methodName, "(L" + IPAYLOAD_CTX + ";L" + cn.name + ";)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IPAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IPAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, posField, "L" + BLOCK_POS + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAN_ACCESS,
            "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        insertEntryGuard(cn, mn, pre);
    }

    // Static handle(Payload, IPayloadContext) with BlockPos field on arg 0
    static void guardPayloadHandle(ClassNode cn, String posField) {
        addCanAccessHelper(cn);
        MethodNode mn = requireMethod(cn, "handle", "(L" + cn.name + ";L" + IPAYLOAD_CTX + ";)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IPAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IPAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, posField, "L" + BLOCK_POS + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAN_ACCESS,
            "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        insertEntryGuard(cn, mn, pre);
    }

    // ArsNouveau PacketSetScribeRecipe: uses ServerPlayer.level()
    static void guardArsScribe(ClassNode cn) {
        addCanAccessHelper(cn);
        MethodNode mn = requireMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;L" + SERVER_PLAYER + ";)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "scribePos", "L" + BLOCK_POS + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAN_ACCESS,
            "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        insertEntryGuard(cn, mn, pre);
    }

    // ArsNouveau PacketMountCamera: reject spectator, and if !isLoaded(pos) jump to existing not_loaded branch
    static void guardArsCamera(ClassNode cn) {
        addIsLoadedHelper(cn);
        MethodNode mn = requireMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;L" + SERVER_PLAYER + ";)V");
        // Find the `ldc "ars_nouveau.camera.not_loaded"` instruction's preceding `aload 2`
        LdcInsnNode ldc = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode li && "ars_nouveau.camera.not_loaded".equals(li.cst)) {
                ldc = li;
                break;
            }
        }
        if (ldc == null) throw new IllegalStateException("Missing ars_nouveau.camera.not_loaded in " + cn.name);
        AbstractInsnNode notLoadedStart = ldc.getPrevious();
        while (notLoadedStart != null && !(notLoadedStart instanceof VarInsnNode)) {
            notLoadedStart = notLoadedStart.getPrevious();
        }
        if (notLoadedStart == null) throw new IllegalStateException("Missing not_loaded start in " + cn.name);
        Object[] locals4 = new Object[] { cn.name, "net/minecraft/server/MinecraftServer", SERVER_PLAYER, LEVEL };
        // Reuse existing LabelNode/FrameNode right before notLoadedStart if present
        LabelNode lNotLoaded = null;
        FrameNode existingFrame = null;
        AbstractInsnNode prev = notLoadedStart.getPrevious();
        while (prev != null && (prev instanceof LabelNode || prev instanceof FrameNode || prev instanceof org.objectweb.asm.tree.LineNumberNode)) {
            if (prev instanceof LabelNode ln && lNotLoaded == null) lNotLoaded = ln;
            if (prev instanceof FrameNode fn && existingFrame == null) existingFrame = fn;
            prev = prev.getPrevious();
        }
        if (lNotLoaded == null) {
            lNotLoaded = new LabelNode();
            mn.instructions.insertBefore(notLoadedStart, lNotLoaded);
        }
        if (existingFrame == null) {
            mn.instructions.insert(lNotLoaded, new FrameNode(Opcodes.F_NEW, locals4.length, locals4, 0, new Object[] {}));
        }

        // After `astore 3` (level stored), check spectator & isLoaded
        AbstractInsnNode astore3 = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                astore3 = insn;
                break;
            }
        }
        if (astore3 == null) throw new IllegalStateException("Missing astore 3 in " + cn.name);
        LabelNode lNotSpec = new LabelNode();
        LabelNode lLoaded = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lNotSpec));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lNotSpec);
        guard.add(new FrameNode(Opcodes.F_NEW, locals4.length, locals4, 0, new Object[] {}));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IS_LOADED_ONLY,
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
        guard.add(new JumpInsnNode(Opcodes.GOTO, lNotLoaded));
        guard.add(lLoaded);
        guard.add(new FrameNode(Opcodes.F_NEW, locals4.length, locals4, 0, new Object[] {}));
        mn.instructions.insert(astore3, guard);
    }

    // ArsNouveau PacketClientRequestDim: guard isLoaded(pos) before getBlockEntity(pos)
    static void guardArsPlanarium(ClassNode cn) {
        addIsLoadedHelper(cn);
        MethodNode mn = requireMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;L" + SERVER_PLAYER + ";)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "level", "L" + LEVEL + ";"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IS_LOADED_ONLY,
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        insertEntryGuard(cn, mn, pre);
    }

    // Supplementaries/Amendments ServerBoundSyncLecternBookMessage#handle(Message$Context)
    static void guardAmendmentsLectern(ClassNode cn) {
        addCanAccessHelper(cn);
        MethodNode mn = requireMethod(cn, "handle", "(L" + MSG_CTX + ";)V");
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MSG_CTX, "getPlayer", "()L" + PLAYER + ";", true));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MSG_CTX, "getPlayer", "()L" + PLAYER + ";", true));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, CAN_ACCESS,
            "(L" + PLAYER + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        insertEntryGuard(cn, mn, pre);
    }

    // Occultism MessageOpenStorageRemote: guard level != null && level.isLoaded(pos) before getBlockEntity(pos)
    static void guardOccultismRemote(ClassNode cn) {
        addIsLoadedHelper(cn);
        MethodNode mn = requireMethod(cn, "onServerReceived", "(Lnet/minecraft/server/MinecraftServer;L" + SERVER_PLAYER + ";)V");
        MethodInsnNode getBe = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && mi.name.equals("getBlockEntity")) {
                getBe = mi;
                break;
            }
        }
        if (getBe == null) throw new IllegalStateException("Missing getBlockEntity in " + cn.name);
        // Walk back to `aload 5` (ServerLevel) right before `aload 4; invokevirtual getPos(); invokevirtual getBlockEntity`
        AbstractInsnNode anchor = getBe;
        int steps = 0;
        while (anchor != null && steps < 3) {
            anchor = anchor.getPrevious();
            if (!(anchor instanceof LabelNode) && !(anchor instanceof FrameNode) && !(anchor instanceof org.objectweb.asm.tree.LineNumberNode)) {
                steps++;
            }
        }
        if (!(anchor instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5)) {
            throw new IllegalStateException("Unexpected Occultism anchor: " + anchor);
        }
        // Locals at anchor: [this, server, player, selectedCurio, globalBlockPos, serverLevel]
        Object[] locals6 = new Object[] {
            cn.name,
            "net/minecraft/server/MinecraftServer",
            SERVER_PLAYER,
            "com/klikli_dev/occultism/integration/curios/CuriosIntegration$SelectedCurio",
            "com/klikli_dev/occultism/api/common/data/GlobalBlockPos",
            SERVER_LEVEL
        };
        LabelNode lOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/klikli_dev/occultism/api/common/data/GlobalBlockPos", "getPos", "()L" + BLOCK_POS + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IS_LOADED_ONLY,
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lOk);
        guard.add(new FrameNode(Opcodes.F_NEW, locals6.length, locals6, 0, new Object[] {}));
        mn.instructions.insertBefore(anchor, guard);
    }

    static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : check.methods) {
            analyzer.analyze(check.name, m);
        }
    }

    static boolean patchOne(String key, String internalName, Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(inPath, internalName);
        if (findMethod(cn, MARKER, "()V") != null) {
            return false; // already patched
        }
        switch (key) {
            case "flux_messages" -> {
                addCheckSizeHelper(cn, MAX_FLUX_LIST);
                addCapInitHelper(cn);
                patchFluxMessage(cn, "onUpdateNetwork");
                patchFluxMessage(cn, "onEditConnection");
                patchFluxMessage(cn, "onDisconnect");
            }
            case "mcjty_net_tools" -> {
                addCheckSizeHelper(cn, MAX_GENERIC_LIST);
                addCapInitHelper(cn);
                patchArrayListCapAfterRead(cn, requireMethod(cn, "readStringList", null), "readInt", true);
                patchArrayListCapAfterRead(cn, requireMethod(cn, "readItemStackList", null), "readInt", true);
                patchArrayListCapAfterRead(cn, requireMethod(cn, "readBlockPosList", null), "readInt", true);
            }
            case "ie_packet_utils" -> {
                addCheckSizeHelper(cn, MAX_GENERIC_LIST);
                addCapInitHelper(cn);
                patchArrayListCapAfterRead(cn, requireMethod(cn, "readList", null), "readVarInt", true);
            }
            case "titanium_data" -> {
                addCheckSizeHelper(cn, MAX_GENERIC_LIST);
                patchArrayListCapAfterRead(cn, requireMethod(cn, "readRegistryArray", null), "readInt", false);
                patchArrayListCapAfterRead(cn, requireMethod(cn, "readIngredientArray", null), "readInt", false);
            }
            case "pipez_codec3", "ev_codec3", "gs_codec3" -> {
                addCheckSizeHelper(cn, MAX_GENERIC_LIST);
                addCapInitHelper(cn);
                patchArrayListCapAfterRead(cn,
                    requireMethod(cn, "decode", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)Ljava/util/List;"),
                    "readInt", true);
            }
            case "pipez_codec4", "ev_codec4", "gs_codec4" -> {
                addCheckSizeHelper(cn, MAX_GENERIC_LIST);
                addCapInitHelper(cn);
                patchArrayListCapAfterRead(cn,
                    requireMethod(cn, "decode", "(Lio/netty/buffer/ByteBuf;)Ljava/util/List;"),
                    "readInt", true);
            }
            case "hex_drain" -> guardHexerei(cn, "cauldronPos");
            case "hex_bm_del", "hex_bm_page", "hex_bm_swap", "hex_turn" -> guardHexerei(cn, "bookAltar");
            case "hex_coffer" -> guardHexerei(cn, "cofferTile");
            case "hex_herb" -> guardHexerei(cn, "herbJarTile");
            case "hex_recipe" -> guardHexerei(cn, "pos");
            case "hex_book_data" -> guardHexereiBookData(cn);
            case "ec_eject", "ec_limit", "ec_run", "ec_save", "ec_select" ->
                guardPayloadLambda(cn, "lambda$handleServer$0", "pos");
            case "iss_scroll_forge" -> guardPayloadLambda(cn, "lambda$handle$0", "pos");
            case "ars_scribe" -> guardArsScribe(cn);
            case "ars_camera" -> guardArsCamera(cn);
            case "ars_planarium" -> guardArsPlanarium(cn);
            case "appex_xp" -> guardPayloadHandle(cn, "entityPos");
            case "appex_invert" -> guardPayloadHandle(cn, "pos");
            case "amend_lectern" -> guardAmendmentsLectern(cn);
            case "flib_facade" -> guardPayloadLambda(cn, "lambda$handle$0", "pos");
            case "occ_remote" -> guardOccultismRemote(cn);
            default -> throw new IllegalArgumentException("Unknown patch key: " + key);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(outPath, out);
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException("Usage: PatchSrvhh17NetSec <key> <internalName> <inClass> <outClass>");
        }
        boolean changed = patchOne(args[0], args[1], Path.of(args[2]), Path.of(args[3]));
        System.out.println(changed ? "PATCHED" : "UP_TO_DATE");
    }
}
"""


def compile_java_helper(work_dir: Path, javac: str, asm_cp: str) -> Path:
    src = work_dir / "PatchSrvhh17NetSec.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    out_dir = work_dir / "classes"
    out_dir.mkdir(exist_ok=True)
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(out_dir), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return out_dir


def resolve_targets(raw_targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for jar_name in JAR_SPEC:
                candidate = p / jar_name
                if candidate.is_file() and candidate.resolve() not in seen:
                    found.append(candidate)
                    seen.add(candidate.resolve())
        elif p.is_file() and p.name in JAR_SPEC:
            if p.resolve() not in seen:
                found.append(p)
                seen.add(p.resolve())
    return found


def process_jar(jar_path: Path, apply: bool, java: str, cp: str, work_dir: Path) -> str:
    entries = JAR_SPEC[jar_path.name]
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for key, entry_name in entries:
            if entry_name not in names:
                raise FileNotFoundError(f"Missing {entry_name} in {jar_path.name}")
            raw_cls = zin.read(entry_name)
            in_cls = work_dir / f"{key}.in.class"
            out_cls = work_dir / f"{key}.out.class"
            if out_cls.exists():
                out_cls.unlink()
            in_cls.write_bytes(raw_cls)
            internal_name = entry_name[:-6]
            res = subprocess.run(
                [java, "-cp", cp, "PatchSrvhh17NetSec", key, internal_name, str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"Patch failed for {jar_path.name}:{entry_name} ({key}):\n{res.stdout}\n{res.stderr}"
                )
            status = res.stdout.strip()
            if status == "PATCHED":
                replacements[entry_name] = out_cls.read_bytes()
            elif status != "UP_TO_DATE":
                raise RuntimeError(f"Unexpected status for {key}: {status!r}")

    if not replacements:
        return "UP_TO_DATE"
    if not apply:
        return f"PENDING ({len(replacements)} classes)"

    tmp_jar = jar_path.with_name(jar_path.name + ".srvhh17.tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    return f"APPLIED ({len(replacements)} classes)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether JARs need patching")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place")
    ap.add_argument("--asm-dir", type=Path, default=None, help="Directory containing OW2 ASM 9.x JARs")
    ap.add_argument("targets", nargs="+", help="Mods directory or JAR paths")
    args = ap.parse_args(argv)

    try:
        targets = resolve_targets(args.targets)
        if not targets:
            print("No matching target JARs found.", file=sys.stderr)
            return 2
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
        sep = ";" if sys.platform == "win32" else ":"
        pending = False
        with tempfile.TemporaryDirectory(prefix="srvhh17_") as td:
            work_dir = Path(td)
            classes_dir = compile_java_helper(work_dir, javac, asm_cp)
            cp = f"{classes_dir}{sep}{asm_cp}"
            for jar_path in targets:
                status = process_jar(jar_path, args.apply, java, cp, work_dir)
                print(f"[{status}] {jar_path.name}")
                if status.startswith("PENDING"):
                    pending = True
        if args.check and pending:
            return 1
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
