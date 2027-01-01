#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix patcher for CarryOn player pickup & release on MC 26.4.

Target JAR: `QoL-Bundle-26.4.jar` (`tschipp/carryon/*`, common/server/network classes ONLY;
100% disjoint from CarryOn client rendering classes).

Root causes fixed:
1. `PlayerMixin.stopRiding()`:
   - Previously cleared carrier's `CarryOnData` IN PLACE on BOTH client and server WITHOUT calling
     `CarryOnDataManager.setCarryData` AND BEFORE `super.stopRiding()`.
   - On client: `ClientPacketListener.handleSetEntityPassengersPacket` calls `vehicle.ejectPassengers()`,
     which invoked `PlayerMixin.stopRiding()` and wiped remote/carried players' client `CarryOnData`
     on the first tick after pickup (snapping carried player onto carrier's head and dropping carry arms).
   - On server: clearing `CarryOnData` without `setCarryData` left carrier's client permanently stuck in
     `CarryType.PLAYER` (locked hotbar, blocked containers, invisible hands, stuck carry arms), AND
     clearing BEFORE `super.stopRiding()` made `EntityMixin.onDismountPassenger` dead code so carrier's
     client NEVER received dismount packets (carried player stayed visually glued to carrier forever).
   - Fix: server-only check before `super.stopRiding()`, full cleanup + `setCarryData` + Slowness removal
     + `ClientboundSetPassengersPacket(carrier)` to carrier & rider + `ClientboundStartRidingOtherPlayerPacket(..., false)`
     broadcast + fall/velocity/flying-tick reset + `needsSync = true` AFTER `super.stopRiding()`.
2. `EntityMixin.onDismountPassenger`:
   - Adds `cancellable = true` to `@Inject` and returns either the exact `PlacementHandler.tryPlaceEntity`
     target position (eliminating the double `ClientboundPlayerPositionPacket` race on release) or
     `carrier.position()` on Shift-dismount/forced release (eliminating vanilla `carrier.getBoundingBox().maxY`
     ceiling suffocation in 2-3 block rooms). Keeps `oalgo$sendPacketSafe` intact for stacked patchers.
3. `CarryOnData.clear()`:
   - Resets `this.keyPressed = false` to match the freshly cleared `CompoundTag` (fixes stuck server-side
     `keyPressed = true` causing accidental pickups without holding the carry key).
4. `CarryOnDataSyncHandler.sendToPlayer`:
   - Allows syncing cleared `CarryOnData` while a player is on the death screen (`!isAlive()`), preventing
     stale carry state on death while preserving `connection != null`, `!isRemoved()`, and `tickCount > 0`.
5. `PickupHandler.tryPickupEntity` (player branch):
   - Guards against self/dead/spectator/cross-level/already-vehicle/riding-cycle/locked-seat pickups,
     wakes sleeping target, cleanly releases any player the target was carrying, sets `carry.setCarryingPlayer`
     BEFORE `startRiding` (with rollback if `startRiding` returns `false`) so initial `positionRider` places
     the carried player in front instead of on top of the carrier's head, then syncs `CarryOnData` +
     authoritative `ClientboundSetPassengersPacket(carrier)` to carrier + `ClientboundStartRidingOtherPlayerPacket`.
6. `PlacementHandler.tryPlaceEntity` / `tryStackEntity` / `placeCarried`:
   - Validates carried player is alive, in the same level, and actually riding `carrier` before teleporting
     (fixes cross-world/stale-UUID abduction); checks headroom (`noCollision` standing / `DOWN` overhang /
     crouching) to prevent wall/ceiling suffocation; uses single-teleport `PENDING_RELEASE_POS` release;
     fixes `tryStackEntity` ignoring `startRiding` failure & missing same-tick guard & missing carrier/target
     passenger sync; fixes `placeCarried` not sending dismount sync packets.
7. `CommonEvents.onEntityRightClick`:
   - Because the carried player sits 0.6 blocks directly in front of the carrier's crosshair, right-clicking
     a block behind them hits the carried player's hitbox (`EntityInteract`). Now raycasts through the carried
     player to the block behind them and calls `PlacementHandler.tryPlaceEntity` cleanly.
8. `CarryOnCommon.onCarryTick` & `onRiderDisconnected`:
   - Adds O(1) stale-player-carry watchdog in `onCarryTick` (catches `/tp`, portals, `removeVehicle()`,
     dimension change, spectator switch, death, disconnect within 1 tick); fixes `onRiderDisconnected` to
     handle BOTH carried-player AND carrier logout/death.
9. `CommandCarryOn.handleClear`:
   - Ejects and syncs carried player before clearing `CarryOnData`.
10. `ClientboundStartRidingOtherPlayerPacket`, `ClientboundStartRidingPacket`, `ServerboundCarryKeyPressedPacket`:
    - Null-guards client player/level; prevents delayed stop-riding packets from dismounting a player off a
      new unrelated vehicle; fixes `force = true, sendEventAndTriggers = false`; avoids clobbering `carry.tick`
      and broadcasting redundant attachment syncs on Shift press/release.

Usage:
  python -B port/tools/patch_carryon_player_pickup_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_carryon_player_pickup_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_carryon_player_pickup_26_4.py --self-test [jar_or_dir]

Exit codes: 0 ok/patched, 1 pending (--check), 2 error.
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
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path("QoL-Bundle-26.4.jar")
JAR_NAME = "QoL-Bundle-26.4.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
HELPER_ENTRY = "tschipp/carryon/common/carry/OalgoCarryPlayerHelper.class"

TARGETS = (
    "tschipp/carryon/mixin/PlayerMixin.class",
    "tschipp/carryon/mixin/EntityMixin.class",
    "tschipp/carryon/common/carry/CarryOnData.class",
    "tschipp/carryon/carry/CarryOnDataSyncHandler.class",
    "tschipp/carryon/common/carry/PickupHandler.class",
    "tschipp/carryon/common/carry/PlacementHandler.class",
    "tschipp/carryon/CarryOnCommon.class",
    "tschipp/carryon/events/CommonEvents.class",
    "tschipp/carryon/common/command/CommandCarryOn.class",
    "tschipp/carryon/networking/clientbound/ClientboundStartRidingOtherPlayerPacket.class",
    "tschipp/carryon/networking/clientbound/ClientboundStartRidingPacket.class",
    "tschipp/carryon/networking/serverbound/ServerboundCarryKeyPressedPacket.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchCarryOnPlayerPickup {
    static final String HELPER = "tschipp/carryon/common/carry/OalgoCarryPlayerHelper";
    static final String MARKER_FIELD = "OALGO_PLAYER_FIX_VERSION";
    static final int MARKER_VERSION = 2;

    static final String PLAYER_MIXIN = "tschipp/carryon/mixin/PlayerMixin";
    static final String ENTITY_MIXIN = "tschipp/carryon/mixin/EntityMixin";
    static final String CARRY_DATA = "tschipp/carryon/common/carry/CarryOnData";
    static final String CARRY_TYPE = "tschipp/carryon/common/carry/CarryOnData$CarryType";
    static final String CARRY_MGR = "tschipp/carryon/common/carry/CarryOnDataManager";
    static final String SYNC_HANDLER = "tschipp/carryon/carry/CarryOnDataSyncHandler";
    static final String PICKUP = "tschipp/carryon/common/carry/PickupHandler";
    static final String PLACEMENT = "tschipp/carryon/common/carry/PlacementHandler";
    static final String COMMON = "tschipp/carryon/CarryOnCommon";
    static final String COMMON_EVENTS = "tschipp/carryon/events/CommonEvents";
    static final String CMD_CARRYON = "tschipp/carryon/common/command/CommandCarryOn";
    static final String PKT_OTHER = "tschipp/carryon/networking/clientbound/ClientboundStartRidingOtherPlayerPacket";
    static final String PKT_START = "tschipp/carryon/networking/clientbound/ClientboundStartRidingPacket";
    static final String PKT_KEY = "tschipp/carryon/networking/serverbound/ServerboundCarryKeyPressedPacket";
    static final String PKT_BASE = "tschipp/carryon/networking/PacketBase";
    static final String CONSTANTS = "tschipp/carryon/Constants";
    static final String CFG_COMMON = "tschipp/carryon/common/config/CarryConfig$Common";
    static final String CFG_SETTINGS = "tschipp/carryon/common/config/CarryConfig$Common$Settings";
    static final String SERVICES = "tschipp/carryon/platform/Services";
    static final String IPLATFORM = "tschipp/carryon/platform/services/IPlatformHelper";
    static final String LIST_HANDLER = "tschipp/carryon/common/config/ListHandler";
    static final String SIZE_HELPER = "tschipp/carryon/utils/SizeHelper";
    static final String SCRIPT = "tschipp/carryon/common/scripting/CarryOnScript";
    static final String SCRIPT_EFFECTS = "tschipp/carryon/common/scripting/CarryOnScript$ScriptEffects";

    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String HORSE = "net/minecraft/world/entity/animal/equine/Horse";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String POSE = "net/minecraft/world/entity/Pose";
    static final String ENTITY_DIMS = "net/minecraft/world/entity/EntityDimensions";
    static final String CLIP_CTX = "net/minecraft/world/level/ClipContext";
    static final String CLIP_BLOCK = "net/minecraft/world/level/ClipContext$Block";
    static final String CLIP_FLUID = "net/minecraft/world/level/ClipContext$Fluid";
    static final String BLOCK_HIT = "net/minecraft/world/phys/BlockHitResult";
    static final String HIT_TYPE = "net/minecraft/world/phys/HitResult$Type";
    static final String ATTRIBUTES = "net/minecraft/world/entity/ai/attributes/Attributes";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    static final String MOB_EFFECTS = "net/minecraft/world/effect/MobEffects";
    static final String MOB_EFFECT_INST = "net/minecraft/world/effect/MobEffectInstance";
    static final String SOUND_EVENTS = "net/minecraft/sounds/SoundEvents";
    static final String SOUND_EVENT = "net/minecraft/sounds/SoundEvent";
    static final String SOUND_SOURCE = "net/minecraft/sounds/SoundSource";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String SWING_ANIM = "net/minecraft/world/item/component/SwingAnimation";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String INTERACTION_RESULT = "net/minecraft/world/InteractionResult";
    static final String INTERACTION_SUCCESS = "net/minecraft/world/InteractionResult$Success";
    static final String SGPLI = "net/minecraft/server/network/ServerGamePacketListenerImpl";
    static final String PACKET = "net/minecraft/network/protocol/Packet";
    static final String PKT_SET_PASSENGERS = "net/minecraft/network/protocol/game/ClientboundSetPassengersPacket";
    static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    static final String COMMANDS = "net/minecraft/commands/Commands";
    static final String CMD_SRC = "net/minecraft/commands/CommandSourceStack";
    static final String GAME_PROFILE = "com/mojang/authlib/GameProfile";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String ENTITY_INTERACT = "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$EntityInteract";
    static final String ATTACH_HOLDER = "net/neoforged/neoforge/attachment/IAttachmentHolder";
    static final String ATTACH_SYNC_HANDLER = "net/neoforged/neoforge/attachment/AttachmentSyncHandler";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    static final String DESC_IS_CARRIED = "(L" + PLAYER + ";L" + ENTITY + ";)Z";
    static final String DESC_RESOLVE_DISMOUNT = "(L" + ENTITY + ";L" + LIVING + ";)L" + VEC3 + ";";
    static final String DESC_SYNC_DISMOUNT = "(L" + SERVER_PLAYER + ";L" + ENTITY + ";)V";
    static final String DESC_ON_DISMOUNTED = "(L" + SERVER_PLAYER + ";L" + PLAYER + ";)V";
    static final String DESC_ON_STOPPED_RIDING = "(L" + ENTITY + ";L" + PLAYER + ";Z)V";
    static final String DESC_CLEANUP_STALE = "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";)V";
    static final String DESC_TRY_PICKUP_PLAYER = "(L" + SERVER_PLAYER + ";L" + PLAYER + ";L" + CARRY_DATA + ";Ljava/util/Optional;)Z";
    static final String DESC_TRY_PLACE_PLAYER = "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";L" + PLAYER + ";L" + BLOCK_POS + ";L" + DIRECTION + ";L" + VEC3 + ";)Z";
    static final String DESC_TRY_STACK_IF_PLAYER = "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";L" + ENTITY + ";)Z";
    static final String DESC_HANDLE_CARRYING_INTERACT = "(L" + ENTITY_INTERACT + ";L" + SERVER_PLAYER + ";L" + ENTITY + ";L" + CARRY_DATA + ";)V";
    static final String DESC_VALIDATE_TICK = "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";)Z";
    static final String DESC_ON_DISCONNECT = "(L" + PLAYER + ";)V";
    static final String DESC_BEFORE_CLEAR = "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";)V";
    static final String DESC_PKT_OTHER = "(L" + PLAYER + ";IIZ)V";
    static final String DESC_PKT_START = "(L" + PLAYER + ";IZ)V";
    static final String DESC_PKT_KEY = "(L" + PLAYER + ";Z)V";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static boolean callsHelper(MethodNode mn, String helperMethod) {
        if (mn == null) return false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && HELPER.equals(mi.owner) && helperMethod.equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    static void verifyClassBytes(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major version > 69 on " + label + ": " + (cn.version & 0xFFFF));
        }
        // Check duplicate (name, desc) fields & methods
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field " + fn.name + ":" + fn.desc + " in " + label);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!seenMethods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc + " in " + label);
            }
        }
        // Structural & instruction check via CheckClassAdapter (works standalone without MC jars)
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), true), 0);
        // Full dataflow verification via BasicVerifier (checks stack height, categories, frames, handlers)
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        // Scan constant pool Utf8s for client leaks
        String rawText = new String(bytes, java.nio.charset.StandardCharsets.ISO_8859_1);
        if (rawText.contains("net/minecraft/client/")) {
            throw new IllegalStateException("Client class leak detected in server/common class " + label);
        }
    }

    // =========================================================================
    // Generate OalgoCarryPlayerHelper.class (Java 21/25 major 65, COMPUTE_MAXS)
    // =========================================================================
    static byte[] buildHelperClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                HELPER, null, "java/lang/Object", null);

        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                MARKER_FIELD, "I", null, MARKER_VERSION).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "PENDING_RELEASE_POS", "Ljava/lang/ThreadLocal;", null, null).visitEnd();

        // <clinit>
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitTypeInsn(Opcodes.NEW, "java/lang/ThreadLocal");
            mv.visitInsn(Opcodes.DUP);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false);
            mv.visitFieldInsn(Opcodes.PUTSTATIC, HELPER, "PENDING_RELEASE_POS", "Ljava/lang/ThreadLocal;");
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(2, 0);
            mv.visitEnd();
        }
        // private <init>
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(1, 1);
            mv.visitEnd();
        }

        emitRunScriptCommand(cw);
        emitPlayLavaPop(cw);
        emitGetPassengerCount(cw);
        emitGetTopPassenger(cw);
        emitHasRoom(cw);
        emitIsCarriedByPlayerOnServer(cw);
        emitResolveDismountLocation(cw);
        emitSyncDismountPacketsAndReset(cw);
        emitOnCarriedPlayerDismounted(cw);
        emitOnPlayerStoppedRidingPlayer(cw);
        emitCleanupStalePlayerCarry(cw);
        emitTryPickupPlayer(cw);
        emitTryPlaceCarriedPlayer(cw);
        emitTryStackCarriedPlayerIfPlayer(cw);
        emitHandleCarryingEntityInteract(cw);
        emitValidateCarriedPlayerTick(cw);
        emitOnPlayerDisconnectOrDeath(cw);
        emitBeforeClearCommand(cw);
        emitHandleStartRidingOtherPacket(cw);
        emitHandleStartRidingPacket(cw);
        emitHandleCarryKeyPressed(cw);

        cw.visitEnd();
        return cw.toByteArray();
    }

    // private static void runScriptCommand(ServerPlayer player, String cmd)
    static void emitRunScriptCommand(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "runScriptCommand", "(L" + SERVER_PLAYER + ";Ljava/lang/String;)V", null, null);
        Label lRet = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getServer", "()L" + MC_SERVER + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MC_SERVER, "getCommands", "()L" + COMMANDS + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MC_SERVER, "createCommandSourceStack", "()L" + CMD_SRC + ";", false);
        mv.visitTypeInsn(Opcodes.NEW, "java/lang/StringBuilder");
        mv.visitInsn(Opcodes.DUP);
        mv.visitLdcInsn("/execute as ");
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getGameProfile", "()L" + GAME_PROFILE + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, GAME_PROFILE, "name", "()Ljava/lang/String;", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
        mv.visitLdcInsn(" run ");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, COMMANDS, "performPrefixedCommand", "(L" + CMD_SRC + ";Ljava/lang/String;)V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, "java/lang/String"}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(5, 3);
        mv.visitEnd();
    }

    // private static void playLavaPop(ServerPlayer player)
    static void emitPlayLavaPop(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "playLavaPop", "(L" + SERVER_PLAYER + ";)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getX", "()D", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getY", "()D", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getZ", "()D", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, SOUND_EVENTS, "LAVA_POP", "L" + SOUND_EVENT + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, SOUND_SOURCE, "PLAYERS", "L" + SOUND_SOURCE + ";");
        mv.visitLdcInsn(0.5F);
        mv.visitLdcInsn(0.5F);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "playSound",
                "(L" + ENTITY + ";DDDL" + SOUND_EVENT + ";L" + SOUND_SOURCE + ";FF)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(12, 1);
        mv.visitEnd();
    }

    // private static int getPassengerCount(Entity entity) (bounded to 64 to prevent infinite loop)
    static void emitGetPassengerCount(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "getPassengerCount", "(L" + ENTITY + ";)I", null, null);
        Label lLoop = new Label(), lEnd = new Label();
        mv.visitCode();
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitVarInsn(Opcodes.ISTORE, 1);
        mv.visitLabel(lLoop);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{ENTITY, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lEnd);
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitIntInsn(Opcodes.BIPUSH, 64);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isVehicle", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getPassengers", "()Ljava/util/List;", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        mv.visitJumpInsn(Opcodes.IFNE, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, ENTITY);
        mv.visitVarInsn(Opcodes.ASTORE, 0);
        mv.visitIincInsn(1, 1);
        mv.visitJumpInsn(Opcodes.GOTO, lLoop);
        mv.visitLabel(lEnd);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{ENTITY, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(2, 3);
        mv.visitEnd();
    }

    // private static Entity getTopPassenger(Entity entity) (bounded to 64)
    static void emitGetTopPassenger(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "getTopPassenger", "(L" + ENTITY + ";)L" + ENTITY + ";", null, null);
        Label lLoop = new Label(), lEnd = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitVarInsn(Opcodes.ISTORE, 2);
        mv.visitLabel(lLoop);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ENTITY, ENTITY, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lEnd);
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitIntInsn(Opcodes.BIPUSH, 64);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isVehicle", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getPassengers", "()Ljava/util/List;", false);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        mv.visitJumpInsn(Opcodes.IFNE, lEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, ENTITY);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitIincInsn(2, 1);
        mv.visitJumpInsn(Opcodes.GOTO, lLoop);
        mv.visitLabel(lEnd);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ENTITY, ENTITY, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(2, 4);
        mv.visitEnd();
    }

    // private static boolean hasRoom(Level level, Player player, Pose pose, Vec3 pos)
    static void emitHasRoom(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "hasRoom", "(L" + LEVEL + ";L" + PLAYER + ";L" + POSE + ";L" + VEC3 + ";)Z", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "getDimensions", "(L" + POSE + ";)L" + ENTITY_DIMS + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY_DIMS, "makeBoundingBox", "(L" + VEC3 + ";)L" + AABB + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/CollisionGetter", "noCollision",
                "(L" + ENTITY + ";L" + AABB + ";)Z", true);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(4, 4);
        mv.visitEnd();
    }

    // public static boolean isCarriedByPlayerOnServer(Player self, Entity vehicle)
    static void emitIsCarriedByPlayerOnServer(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "isCarriedByPlayerOnServer", DESC_IS_CARRIED, null, null);
        Label lFalse = new Label(), lCheckMatch = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getPassengers", "()Ljava/util/List;", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true);
        mv.visitInsn(Opcodes.ICONST_2);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, lCheckMatch);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lCheckMatch);
        mv.visitFrame(Opcodes.F_FULL, 5, new Object[]{PLAYER, ENTITY, LEVEL, SERVER_PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getCarryingPlayer", "(L" + LEVEL + ";)L" + PLAYER + ";", false);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lFalse);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lFalse);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{PLAYER, ENTITY}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(3, 5);
        mv.visitEnd();
    }

    // public static Vec3 resolveDismountLocation(Entity vehicle, LivingEntity passenger)
    static void emitResolveDismountLocation(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "resolveDismountLocation", DESC_RESOLVE_DISMOUNT, null, null);
        Label lNull = new Label(), lCheckLevel = new Label(), lSameLevel = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lNull);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lNull);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER, "PENDING_RELEASE_POS", "Ljava/lang/ThreadLocal;");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, VEC3);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IFNULL, lCheckLevel);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitInsn(Opcodes.ARETURN);
        // Cross-dimension safety: if carrier moved to another level, keep passenger safely at passenger.position()!
        mv.visitLabel(lCheckLevel);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ENTITY, LIVING, SERVER_PLAYER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lSameLevel);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "position", "()L" + VEC3 + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(lSameLevel);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ENTITY, LIVING, SERVER_PLAYER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lNull);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "position", "()L" + VEC3 + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(lNull);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{ENTITY, LIVING}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(3, 4);
        mv.visitEnd();
    }

    // public static void syncDismountPacketsAndReset(ServerPlayer carrier, Entity rider)
    static void emitSyncDismountPacketsAndReset(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "syncDismountPacketsAndReset", DESC_SYNC_DISMOUNT, null, null);
        Label lRet = new Label(), lAfterCarrierPkt = new Label(), lDiffLevel = new Label();
        Label lAfterRiderPkt = new Label(), lDoReset = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        // Always send authoritative ClientboundSetPassengersPacket(carrier) to carrier if connection != null
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitJumpInsn(Opcodes.IFNULL, lAfterCarrierPkt);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_SET_PASSENGERS);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_SET_PASSENGERS, "<init>", "(L" + ENTITY + ";)V", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SGPLI, "send", "(L" + PACKET + ";)V", false);
        mv.visitLabel(lAfterCarrierPkt);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        // Check if rider is in the same level as carrier (avoids cross-dimension unknown-entity passenger warnings!)
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2); // riderLevel -> slot 2
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 3); // carrierLevel -> slot 3
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lDiffLevel);
        // Same level: send ClientboundSetPassengersPacket(carrier) to rider if ServerPlayer with connection != null
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterRiderPkt);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitJumpInsn(Opcodes.IFNULL, lAfterRiderPkt);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_SET_PASSENGERS);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_SET_PASSENGERS, "<init>", "(L" + ENTITY + ";)V", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SGPLI, "send", "(L" + PACKET + ";)V", false);
        mv.visitLabel(lAfterRiderPkt);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, ENTITY, LEVEL, SERVER_LEVEL}, 0, new Object[0]);
        // Broadcast ClientboundStartRidingOtherPlayerPacket(carrier.id, rider.id, false) to carrierLevel
        mv.visitFieldInsn(Opcodes.GETSTATIC, SERVICES, "PLATFORM", "L" + IPLATFORM + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "PACKET_ID_START_RIDING_OTHER", "L" + IDENTIFIER + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_OTHER);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_OTHER, "<init>", "(IIZ)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, IPLATFORM, "sendPacketToAllPlayers",
                "(L" + IDENTIFIER + ";L" + PKT_BASE + ";L" + SERVER_LEVEL + ";)V", true);
        mv.visitJumpInsn(Opcodes.GOTO, lDoReset);
        // Different level (cross-dimension dismount): do NOT send ClientboundSetPassengersPacket(carrier) to rider;
        // instead broadcast StartRidingOther(carrier.id, rider.id, false) in rider's own ServerLevel so rider & observers detach cleanly!
        mv.visitLabel(lDiffLevel);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, ENTITY, LEVEL, SERVER_LEVEL}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_LEVEL);
        mv.visitJumpInsn(Opcodes.IFEQ, lDoReset);
        mv.visitFieldInsn(Opcodes.GETSTATIC, SERVICES, "PLATFORM", "L" + IPLATFORM + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "PACKET_ID_START_RIDING_OTHER", "L" + IDENTIFIER + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_OTHER);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_OTHER, "<init>", "(IIZ)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_LEVEL);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, IPLATFORM, "sendPacketToAllPlayers",
                "(L" + IDENTIFIER + ";L" + PKT_BASE + ";L" + SERVER_LEVEL + ";)V", true);
        // Reset fallDistance, deltaMovement, flyingTicks, and set needsSync=true if rider is dismounted
        mv.visitLabel(lDoReset);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, ENTITY, LEVEL, SERVER_LEVEL}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isPassenger", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "resetFallDistance", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "setDeltaMovement", "(L" + VEC3 + ";)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitFieldInsn(Opcodes.PUTFIELD, ENTITY, "needsSync", "Z");
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SGPLI, "resetFlyingTicks", "()V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, ENTITY}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(7, 4);
        mv.visitEnd();
    }

    // public static void onCarriedPlayerDismounted(ServerPlayer carrier, Player rider)
    static void emitOnCarriedPlayerDismounted(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "onCarriedPlayerDismounted", DESC_ON_DISMOUNTED, null, null);
        Label lRet = new Label(), lSync = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lSync);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "clear", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "setCarryData", "(L" + PLAYER + ";L" + CARRY_DATA + ";)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, MOB_EFFECTS, "SLOWNESS", "L" + HOLDER + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "removeEffect", "(L" + HOLDER + ";)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitLabel(lSync);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "syncDismountPacketsAndReset", DESC_SYNC_DISMOUNT, false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, PLAYER}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(3, 3);
        mv.visitEnd();
    }

    // public static void onPlayerStoppedRidingPlayer(Entity oldVehicle, Player rider, boolean wasCarried)
    // Handles BOTH carried-player dismount (clears carry+slowness+syncs packets) AND stacked player-on-player dismount
    // (syncs packets to oldVehicle ServerPlayer so their client detaches rider WITHOUT wiping oldVehicle's own CarryOnData!)
    static void emitOnPlayerStoppedRidingPlayer(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "onPlayerStoppedRidingPlayer", DESC_ON_STOPPED_RIDING, null, null);
        Label lRet = new Label(), lStackedOnly = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitJumpInsn(Opcodes.IFEQ, lStackedOnly);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "onCarriedPlayerDismounted", DESC_ON_DISMOUNTED, false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLabel(lStackedOnly);
        mv.visitFrame(Opcodes.F_FULL, 5, new Object[]{ENTITY, PLAYER, Opcodes.INTEGER, LEVEL, SERVER_PLAYER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "syncDismountPacketsAndReset", DESC_SYNC_DISMOUNT, false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{ENTITY, PLAYER, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(3, 5);
        mv.visitEnd();
    }

    // public static void cleanupStalePlayerCarry(ServerPlayer carrier, CarryOnData carry)
    static void emitCleanupStalePlayerCarry(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, null, null);
        Label lRet = new Label(), lNoKnown = new Label(), lAfterKnown = new Label();
        Label lAfterEject = new Label(), lAfterClear = new Label(), lUseKnown = new Label(), lDoSync = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        // Player known = carry.isCarrying(PLAYER) ? carry.getCarryingPlayer(carrier.level()) : null
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lNoKnown);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getCarryingPlayer", "(L" + LEVEL + ";)L" + PLAYER + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitJumpInsn(Opcodes.GOTO, lAfterKnown);
        mv.visitLabel(lNoKnown);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitLabel(lAfterKnown);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER}, 0, new Object[0]);
        // Entity firstPass = carrier.getFirstPassenger()
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getFirstPassenger", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        // if (carrier.isVehicle()) carrier.ejectPassengers()
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isVehicle", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterEject);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "ejectPassengers", "()V", false);
        mv.visitLabel(lAfterEject);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, ENTITY}, 0, new Object[0]);
        // Ensure carry cleared & synced & Slowness removed
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterClear);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "clear", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "setCarryData", "(L" + PLAYER + ";L" + CARRY_DATA + ";)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, MOB_EFFECTS, "SLOWNESS", "L" + HOLDER + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "removeEffect", "(L" + HOLDER + ";)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitLabel(lAfterClear);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, ENTITY}, 0, new Object[0]);
        // Entity targetRider = firstPass != null ? firstPass : known
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IFNULL, lUseKnown);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitJumpInsn(Opcodes.GOTO, lDoSync);
        mv.visitLabel(lUseKnown);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitLabel(lDoSync);
        mv.visitFrame(Opcodes.F_FULL, 5, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "syncDismountPacketsAndReset", DESC_SYNC_DISMOUNT, false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(3, 5);
        mv.visitEnd();
    }

    // public static boolean tryPickupPlayer(ServerPlayer carrier, Player otherPlayer, CarryOnData carry, Optional<CarryOnScript> scriptOpt)
    static void emitTryPickupPlayer(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "tryPickupPlayer", DESC_TRY_PICKUP_PLAYER, null, null);
        Label lFalse = new Label(), lCheckSleep = new Label(), lAfterSleep = new Label();
        Label lAfterOtherCarry = new Label(), lAfterScript = new Label(), lMountOk = new Label();
        Label lAfterCarrierPkt = new Label(), lAddSlow = new Label(), lRetTrue = new Label();
        mv.visitCode();
        // Null checks FIRST before reading any methods/fields!
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
        // Config check: pickupPlayers
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "COMMON_CONFIG", "L" + CFG_COMMON + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_COMMON, "settings", "L" + CFG_SETTINGS + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_SETTINGS, "pickupPlayers", "Z");
        mv.visitJumpInsn(Opcodes.IFEQ, lFalse);
        // Creative check: !carrier.isCreative() && otherPlayer.isCreative() -> false
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER, "isCreative", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lCheckSleep);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER, "isCreative", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitLabel(lCheckSleep);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        // Safety guards: self, dead, removed, spectator, already vehicle, cross-level, riding cycle
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isVehicle", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "hasIndirectPassenger", "(L" + ENTITY + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "hasIndirectPassenger", "(L" + ENTITY + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        // Wake sleeping target
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "isSleeping", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterSleep);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "stopSleeping", "()V", false);
        mv.visitLabel(lAfterSleep);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        // If target is ServerPlayer currently carrying a player, cleanly release their carried player first
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterOtherCarry);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterOtherCarry);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false);
        mv.visitLabel(lAfterOtherCarry);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        // Eject target's passengers and dismount target from any current vehicle
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "ejectPassengers", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "stopRiding", "()V", false);
        // If dismount was cancelled (locked seat/vehicle), abort pickup cleanly
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isPassenger", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lFalse);
        // Optional script commandInit
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IFNULL, lAfterScript);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterScript);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SCRIPT);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCRIPT, "scriptEffects", "()L" + SCRIPT_EFFECTS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCRIPT_EFFECTS, "commandInit", "()Ljava/lang/String;", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "runScriptCommand", "(L" + SERVER_PLAYER + ";Ljava/lang/String;)V", false);
        mv.visitLabel(lAfterScript);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        // Set carry.setCarryingPlayer(otherPlayer) BEFORE startRiding so initial positionRider places in front!
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "setCarryingPlayer", "(L" + PLAYER + ";)V", false);
        // boolean mounted = otherPlayer.startRiding(carrier, true, false)
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "startRiding", "(L" + ENTITY + ";ZZ)Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lMountOk);
        // Rollback carry if startRiding returned false!
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "clear", "()V", false);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lMountOk);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        // Sync CarryOnData FIRST so all clients know CarryType.PLAYER before riding packets!
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "setCarryData", "(L" + PLAYER + ";L" + CARRY_DATA + ";)V", false);
        // Send authoritative vanilla ClientboundSetPassengersPacket(carrier) directly to carrier
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitJumpInsn(Opcodes.IFNULL, lAfterCarrierPkt);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_SET_PASSENGERS);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_SET_PASSENGERS, "<init>", "(L" + ENTITY + ";)V", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SGPLI, "send", "(L" + PACKET + ";)V", false);
        mv.visitLabel(lAfterCarrierPkt);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        // Broadcast ClientboundStartRidingOtherPlayerPacket(carrier.id, otherPlayer.id, true)
        mv.visitFieldInsn(Opcodes.GETSTATIC, SERVICES, "PLATFORM", "L" + IPLATFORM + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "PACKET_ID_START_RIDING_OTHER", "L" + IDENTIFIER + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_OTHER);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_OTHER, "<init>", "(IIZ)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, IPLATFORM, "sendPacketToAllPlayers",
                "(L" + IDENTIFIER + ";L" + PKT_BASE + ";L" + SERVER_LEVEL + ";)V", true);
        // Swing hand & play pickup sound
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HAND, "MAIN_HAND", "L" + HAND + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, SWING_ANIM, "DEFAULT", "L" + SWING_ANIM + ";");
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "swing", "(L" + HAND + ";L" + SWING_ANIM + ";Z)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getOnPos", "()L" + BLOCK_POS + ";", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, SOUND_EVENTS, "ARMOR_EQUIP_GENERIC", "L" + HOLDER + ";");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SOUND_EVENT);
        mv.visitFieldInsn(Opcodes.GETSTATIC, SOUND_SOURCE, "AMBIENT", "L" + SOUND_SOURCE + ";");
        mv.visitInsn(Opcodes.FCONST_1);
        mv.visitLdcInsn(0.5F);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "playSound",
                "(L" + ENTITY + ";L" + BLOCK_POS + ";L" + SOUND_EVENT + ";L" + SOUND_SOURCE + ";FF)V", false);
        // Apply Slowness if !creative || slownessInCreative
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER, "isCreative", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAddSlow);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "COMMON_CONFIG", "L" + CFG_COMMON + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_COMMON, "settings", "L" + CFG_SETTINGS + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_SETTINGS, "slownessInCreative", "Z");
        mv.visitJumpInsn(Opcodes.IFEQ, lRetTrue);
        mv.visitLabel(lAddSlow);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.NEW, MOB_EFFECT_INST);
        mv.visitInsn(Opcodes.DUP);
        mv.visitFieldInsn(Opcodes.GETSTATIC, MOB_EFFECTS, "SLOWNESS", "L" + HOLDER + ";");
        mv.visitLdcInsn(100000000);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, COMMON, "potionLevel", "(L" + CARRY_DATA + ";L" + PLAYER + ";)I", false);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, MOB_EFFECT_INST, "<init>", "(L" + HOLDER + ";IIZZ)V", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "addEffect", "(L" + MOB_EFFECT_INST + ";)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitLabel(lRetTrue);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lFalse);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, PLAYER, CARRY_DATA, "java/util/Optional"}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(9, 6);
        mv.visitEnd();
    }

    // public static boolean tryPlaceCarriedPlayer(ServerPlayer carrier, CarryOnData carry, Player carried, BlockPos pos, Direction facing, Vec3 placementPos)
    static void emitTryPlaceCarriedPlayer(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "tryPlaceCarriedPlayer", DESC_TRY_PLACE_PLAYER, null, null);
        Label lStale = new Label(), lTryDown = new Label(), lTryCrouch = new Label(), lGotPos = new Label();
        Label lBlocked = new Label(), lAfterScript = new Label();
        Label tStart = new Label(), tEnd = new Label(), tCatch = new Label(), lAfterStop = new Label();
        Label lAfterEnsureClean = new Label();
        mv.visitTryCatchBlock(tStart, tEnd, tCatch, null);
        mv.visitCode();
        // Validate carried is alive, not removed, same level, actually riding carrier!
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lStale);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lStale);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lStale);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lStale);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lStale);
        // Level level = carrier.level() -> slot 6; Vec3 safePos -> slot 7
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 6);
        // Candidate 1: standing room at placementPos
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitFieldInsn(Opcodes.GETSTATIC, POSE, "STANDING", "L" + POSE + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "hasRoom", "(L" + LEVEL + ";L" + PLAYER + ";L" + POSE + ";L" + VEC3 + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lTryDown);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ASTORE, 7);
        mv.visitJumpInsn(Opcodes.GOTO, lGotPos);
        // Candidate 2: if facing == DOWN (clicked underside of ceiling), check pos.below()
        mv.visitLabel(lTryDown);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "DOWN", "L" + DIRECTION + ";");
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lTryCrouch);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "below", "()L" + BLOCK_POS + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 8);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase",
                "getCollisionShape", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)L" + VOXEL_SHAPE + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "isEmpty", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lTryCrouch);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, VEC3, "atBottomCenterOf", "(Lnet/minecraft/core/Vec3i;)L" + VEC3 + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 9);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitFieldInsn(Opcodes.GETSTATIC, POSE, "STANDING", "L" + POSE + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 9);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "hasRoom", "(L" + LEVEL + ";L" + PLAYER + ";L" + POSE + ";L" + VEC3 + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lTryCrouch);
        mv.visitVarInsn(Opcodes.ALOAD, 9);
        mv.visitVarInsn(Opcodes.ASTORE, 7);
        mv.visitJumpInsn(Opcodes.GOTO, lGotPos);
        // Candidate 3: crouching room at placementPos (1.5-block crawlspace)
        mv.visitLabel(lTryCrouch);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitFieldInsn(Opcodes.GETSTATIC, POSE, "CROUCHING", "L" + POSE + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "hasRoom", "(L" + LEVEL + ";L" + PLAYER + ";L" + POSE + ";L" + VEC3 + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lBlocked);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ASTORE, 7);
        // Got valid safePos in slot 7!
        mv.visitLabel(lGotPos);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL, VEC3}, 0, new Object[0]);
        // Optional script commandPlace
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getActiveScript", "()Ljava/util/Optional;", false);
        mv.visitVarInsn(Opcodes.ASTORE, 8);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterScript);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SCRIPT);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCRIPT, "scriptEffects", "()L" + SCRIPT_EFFECTS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCRIPT_EFFECTS, "commandPlace", "()Ljava/lang/String;", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "runScriptCommand", "(L" + SERVER_PLAYER + ";Ljava/lang/String;)V", false);
        mv.visitLabel(lAfterScript);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL, VEC3}, 0, new Object[0]);
        // Single-teleport release via PENDING_RELEASE_POS + carried.stopRiding()
        mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER, "PENDING_RELEASE_POS", "Ljava/lang/ThreadLocal;");
        mv.visitVarInsn(Opcodes.ALOAD, 7);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false);
        mv.visitLabel(tStart);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "stopRiding", "()V", false);
        mv.visitLabel(tEnd);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER, "PENDING_RELEASE_POS", "Ljava/lang/ThreadLocal;");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false);
        mv.visitJumpInsn(Opcodes.GOTO, lAfterStop);
        mv.visitLabel(tCatch);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL, VEC3}, 1, new Object[]{"java/lang/Throwable"});
        mv.visitVarInsn(Opcodes.ASTORE, 9);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HELPER, "PENDING_RELEASE_POS", "Ljava/lang/ThreadLocal;");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 9);
        mv.visitInsn(Opcodes.ATHROW);
        mv.visitLabel(lAfterStop);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL, VEC3}, 0, new Object[0]);
        // If dismount was cancelled by another mod, return false without clearing
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lAfterEnsureClean);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lAfterEnsureClean);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL, VEC3}, 0, new Object[0]);
        // Ensure cleanup if PlayerMixin was somehow bypassed
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        Label lSwing = new Label();
        mv.visitJumpInsn(Opcodes.IFEQ, lSwing);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "onCarriedPlayerDismounted", DESC_ON_DISMOUNTED, false);
        mv.visitLabel(lSwing);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL, VEC3}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HAND, "MAIN_HAND", "L" + HAND + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, SWING_ANIM, "DEFAULT", "L" + SWING_ANIM + ";");
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "swing", "(L" + HAND + ";L" + SWING_ANIM + ";Z)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        // Blocked (no headroom) -> play LAVA_POP, return false
        mv.visitLabel(lBlocked);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3, LEVEL}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "playLavaPop", "(L" + SERVER_PLAYER + ";)V", false);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        // Stale carry -> clean up carrier without touching remote player, return true
        mv.visitLabel(lStale);
        mv.visitFrame(Opcodes.F_FULL, 6, new Object[]{SERVER_PLAYER, CARRY_DATA, PLAYER, BLOCK_POS, DIRECTION, VEC3}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(5, 10);
        mv.visitEnd();
    }

    // public static boolean tryStackCarriedPlayerIfPlayer(ServerPlayer carrier, CarryOnData carry, Entity entityClicked)
    // Returns true if handled (caller should immediately return); false for CarryType.ENTITY to continue original logic.
    static void emitTryStackCarriedPlayerIfPlayer(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "tryStackCarriedPlayerIfPlayer", DESC_TRY_STACK_IF_PLAYER, null, null);
        Label lRetTrue = new Label(), lRetFalse = new Label(), lLavaAndTrue = new Label();
        Label lAfterHorse = new Label(), lForceFalse = new Label(), lDoMount = new Label();
        Label lAfterCleanup = new Label(), lAfterTopSync = new Label(), lAfterTopConn = new Label(), lAfterScript = new Label();
        mv.visitCode();
        // Same-tick debounce for BOTH entity & player stacking!
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, ENTITY, "tickCount", "I");
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getTick", "()I", false);
        mv.visitJumpInsn(Opcodes.IF_ICMPEQ, lRetTrue);
        // Only handle CarryType.PLAYER here; return false for CarryType.ENTITY
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lRetFalse);
        // Entity held = carrier.getFirstPassenger() -> slot 3
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getFirstPassenger", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        Label lHaveHeld = new Label();
        mv.visitJumpInsn(Opcodes.IFNONNULL, lHaveHeld);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lHaveHeld);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY}, 0, new Object[0]);
        // Reject self/carrier/same-root-vehicle
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lRetTrue);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRetTrue);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRetTrue);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getRootVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 4); // lowestEntity -> slot 4
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRetTrue);
        // Check stack limit
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "getPassengerCount", "(L" + ENTITY + ";)I", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "COMMON_CONFIG", "L" + CFG_COMMON + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_COMMON, "settings", "L" + CFG_SETTINGS + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_SETTINGS, "maxEntityStackLimit", "I");
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, lLavaAndTrue);
        // Entity topEntity = getTopPassenger(lowestEntity) -> slot 5
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "getTopPassenger", "(L" + ENTITY + ";)L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitJumpInsn(Opcodes.IFNULL, lRetTrue);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRetTrue);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRetTrue);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, LIST_HANDLER, "isStackingPermitted", "(L" + ENTITY + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lRetTrue);
        // Size check if entitySizeMattersStacking
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "COMMON_CONFIG", "L" + CFG_COMMON + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_COMMON, "settings", "L" + CFG_SETTINGS + ";");
        mv.visitFieldInsn(Opcodes.GETFIELD, CFG_SETTINGS, "entitySizeMattersStacking", "Z");
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterHorse);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, SIZE_HELPER, "getEntityHeight", "(L" + ENTITY + ";)F", false);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, SIZE_HELPER, "getEntityWidth", "(L" + ENTITY + ";)F", false);
        mv.visitInsn(Opcodes.FMUL);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, SIZE_HELPER, "getEntityHeight", "(L" + ENTITY + ";)F", false);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, SIZE_HELPER, "getEntityWidth", "(L" + ENTITY + ";)F", false);
        mv.visitInsn(Opcodes.FMUL);
        mv.visitInsn(Opcodes.FCMPL);
        mv.visitJumpInsn(Opcodes.IFGT, lLavaAndTrue);
        mv.visitLabel(lAfterHorse);
        mv.visitFrame(Opcodes.F_FULL, 6, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY}, 0, new Object[0]);
        // if (topEntity instanceof Horse) ((Horse)topEntity).setTamed(true)
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, HORSE);
        Label lTryMount = new Label();
        mv.visitJumpInsn(Opcodes.IFEQ, lTryMount);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitTypeInsn(Opcodes.CHECKCAST, HORSE);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, HORSE, "setTamed", "(Z)V", false);
        mv.visitLabel(lTryMount);
        mv.visitFrame(Opcodes.F_FULL, 6, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY}, 0, new Object[0]);
        // boolean force = (topEntity instanceof Player)
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lForceFalse);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitVarInsn(Opcodes.ISTORE, 6);
        mv.visitJumpInsn(Opcodes.GOTO, lDoMount);
        mv.visitLabel(lForceFalse);
        mv.visitFrame(Opcodes.F_FULL, 6, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitVarInsn(Opcodes.ISTORE, 6);
        mv.visitLabel(lDoMount);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY, Opcodes.INTEGER}, 0, new Object[0]);
        // Capture activeScript BEFORE startRiding (since startRiding -> stopRiding clears carry!) -> slot 7
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getActiveScript", "()Ljava/util/Optional;", false);
        mv.visitVarInsn(Opcodes.ASTORE, 7);
        // boolean mounted = entityHeld.startRiding(topEntity, force, false)
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "startRiding", "(L" + ENTITY + ";ZZ)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lLavaAndTrue);
        // Ensure carrier carry state cleared & synced (idempotent if PlayerMixin.stopRiding already ran)
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "clear", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "setCarryData", "(L" + PLAYER + ";L" + CARRY_DATA + ";)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, MOB_EFFECTS, "SLOWNESS", "L" + HOLDER + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "removeEffect", "(L" + HOLDER + ";)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitLabel(lAfterCleanup);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY, Opcodes.INTEGER, "java/util/Optional"}, 0, new Object[0]);
        // Sync carrier's empty passenger list (note: rider is now riding topEntity so syncDismountPacketsAndReset won't zero rider)
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "syncDismountPacketsAndReset", DESC_SYNC_DISMOUNT, false);
        // If topEntity is ServerPlayer, send ClientboundSetPassengersPacket(topSp) to topSp + broadcast StartRidingOther(topSp, held, true)
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterTopSync);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 8);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitJumpInsn(Opcodes.IFNULL, lAfterTopConn);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_SET_PASSENGERS);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_SET_PASSENGERS, "<init>", "(L" + ENTITY + ";)V", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SGPLI, "send", "(L" + PACKET + ";)V", false);
        mv.visitLabel(lAfterTopConn);
        mv.visitFrame(Opcodes.F_FULL, 9, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY, Opcodes.INTEGER, "java/util/Optional", SERVER_PLAYER}, 0, new Object[0]);
        mv.visitFieldInsn(Opcodes.GETSTATIC, SERVICES, "PLATFORM", "L" + IPLATFORM + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, CONSTANTS, "PACKET_ID_START_RIDING_OTHER", "L" + IDENTIFIER + ";");
        mv.visitTypeInsn(Opcodes.NEW, PKT_OTHER);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, PKT_OTHER, "<init>", "(IIZ)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, IPLATFORM, "sendPacketToAllPlayers",
                "(L" + IDENTIFIER + ";L" + PKT_BASE + ";L" + SERVER_LEVEL + ";)V", true);
        mv.visitLabel(lAfterTopSync);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY, Opcodes.INTEGER, "java/util/Optional"}, 0, new Object[0]);
        // Optional script commandPlace (captured before startRiding cleared carry!)
        mv.visitVarInsn(Opcodes.ALOAD, 7);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lAfterScript);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 7);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SCRIPT);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCRIPT, "scriptEffects", "()L" + SCRIPT_EFFECTS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCRIPT_EFFECTS, "commandPlace", "()Ljava/lang/String;", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "runScriptCommand", "(L" + SERVER_PLAYER + ";Ljava/lang/String;)V", false);
        mv.visitLabel(lAfterScript);
        mv.visitFrame(Opcodes.F_FULL, 8, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY, ENTITY, ENTITY, ENTITY, Opcodes.INTEGER, "java/util/Optional"}, 0, new Object[0]);
        // Swing hand & play HORSE_SADDLE sound
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HAND, "MAIN_HAND", "L" + HAND + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, SWING_ANIM, "DEFAULT", "L" + SWING_ANIM + ";");
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "swing", "(L" + HAND + ";L" + SWING_ANIM + ";Z)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getX", "()D", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getY", "()D", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getZ", "()D", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, SOUND_EVENTS, "HORSE_SADDLE", "L" + HOLDER + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, SOUND_SOURCE, "PLAYERS", "L" + SOUND_SOURCE + ";");
        mv.visitLdcInsn(0.5F);
        mv.visitLdcInsn(1.5F);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "playSound",
                "(L" + ENTITY + ";DDDL" + HOLDER + ";L" + SOUND_SOURCE + ";FF)V", false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lLavaAndTrue);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "playLavaPop", "(L" + SERVER_PLAYER + ";)V", false);
        mv.visitLabel(lRetTrue);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lRetFalse);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{SERVER_PLAYER, CARRY_DATA, ENTITY}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(12, 9);
        mv.visitEnd();
    }

    // public static void handleCarryingEntityInteract(EntityInteract event, ServerPlayer carrier, Entity target, CarryOnData carry)
    static void emitHandleCarryingEntityInteract(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "handleCarryingEntityInteract", DESC_HANDLE_CARRYING_INTERACT, null, null);
        Label lStack = new Label(), lIsCarried = new Label(), lCancel = new Label();
        mv.visitCode();
        // If carrying PLAYER and target is carrier's passenger, raycast block through carried player to release!
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lStack);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lStack);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getFirstPassenger", "()L" + ENTITY + ";", false);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lIsCarried);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lStack);
        mv.visitLabel(lIsCarried);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{ENTITY_INTERACT, SERVER_PLAYER, ENTITY, CARRY_DATA}, 0, new Object[0]);
        // Same-tick debounce: cancel without dropping
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETFIELD, ENTITY, "tickCount", "I");
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getTick", "()I", false);
        mv.visitJumpInsn(Opcodes.IF_ICMPEQ, lCancel);
        // Block raycast through carried player
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, ATTRIBUTES, "BLOCK_INTERACTION_RANGE", "L" + HOLDER + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LIVING, "getAttributeValue", "(L" + HOLDER + ";)D", false);
        mv.visitVarInsn(Opcodes.DSTORE, 4); // reach -> slots 4,5
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getEyePosition", "()L" + VEC3 + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 6); // eye -> slot 6
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getLookAngle", "()L" + VEC3 + ";", false);
        mv.visitVarInsn(Opcodes.DLOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 7); // end -> slot 7
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitTypeInsn(Opcodes.NEW, CLIP_CTX);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 7);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CLIP_BLOCK, "OUTLINE", "L" + CLIP_BLOCK + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, CLIP_FLUID, "NONE", "L" + CLIP_FLUID + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, CLIP_CTX, "<init>",
                "(L" + VEC3 + ";L" + VEC3 + ";L" + CLIP_BLOCK + ";L" + CLIP_FLUID + ";L" + ENTITY + ";)V", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter", "clip",
                "(L" + CLIP_CTX + ";)L" + BLOCK_HIT + ";", true);
        mv.visitVarInsn(Opcodes.ASTORE, 8); // hit -> slot 8
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitJumpInsn(Opcodes.IFNULL, lCancel);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_HIT, "getType", "()L" + HIT_TYPE + ";", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HIT_TYPE, "BLOCK", "L" + HIT_TYPE + ";");
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lCancel);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_HIT, "getBlockPos", "()L" + BLOCK_POS + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_HIT, "getDirection", "()L" + DIRECTION + ";", false);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, PLACEMENT, "tryPlaceEntity",
                "(L" + SERVER_PLAYER + ";L" + BLOCK_POS + ";L" + DIRECTION + ";Ljava/util/function/BiFunction;)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitLabel(lCancel);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{ENTITY_INTERACT, SERVER_PLAYER, ENTITY, CARRY_DATA}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, INTERACTION_RESULT, "SUCCESS", "L" + INTERACTION_SUCCESS + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY_INTERACT, "setCancellationResult", "(L" + INTERACTION_RESULT + ";)V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY_INTERACT, "setCanceled", "(Z)V", false);
        mv.visitInsn(Opcodes.RETURN);
        // Otherwise normal tryStackEntity
        mv.visitLabel(lStack);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{ENTITY_INTERACT, SERVER_PLAYER, ENTITY, CARRY_DATA}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, PLACEMENT, "tryStackEntity", "(L" + SERVER_PLAYER + ";L" + ENTITY + ";)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(8, 9);
        mv.visitEnd();
    }

    // public static boolean validateCarriedPlayerTick(ServerPlayer carrier, CarryOnData carry)
    // Returns true if carry state was stale/invalid and got cleaned up!
    static void emitValidateCarriedPlayerTick(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "validateCarriedPlayerTick", DESC_VALIDATE_TICK, null, null);
        Label lOk = new Label(), lCleanup = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lOk);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "getCarryingPlayer", "(L" + LEVEL + ";)L" + PLAYER + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lCleanup);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lCleanup);
        mv.visitLabel(lOk);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitLabel(lCleanup);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(3, 3);
        mv.visitEnd();
    }

    // public static void onPlayerDisconnectOrDeath(Player player)
    static void emitOnPlayerDisconnectOrDeath(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "onPlayerDisconnectOrDeath", DESC_ON_DISCONNECT, null, null);
        Label lRet = new Label(), lCheckSelf = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        // Role 1: player is riding a carrier ServerPlayer
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lCheckSelf);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lCheckSelf);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, PLACEMENT, "placeCarried", "(L" + SERVER_PLAYER + ";)V", false);
        // Role 2: player itself is carrying a player
        mv.visitLabel(lCheckSelf);
        mv.visitFrame(Opcodes.F_FULL, 1, new Object[]{PLAYER}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mv.visitVarInsn(Opcodes.ASTORE, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, PLACEMENT, "placeCarried", "(L" + SERVER_PLAYER + ";)V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 1, new Object[]{PLAYER}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(3, 3);
        mv.visitEnd();
    }

    // public static void beforeClearCommand(ServerPlayer player, CarryOnData carry)
    static void emitBeforeClearCommand(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "beforeClearCommand", DESC_BEFORE_CLEAR, null, null);
        Label lClear = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.GETSTATIC, CARRY_TYPE, "PLAYER", "L" + CARRY_TYPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "isCarrying", "(L" + CARRY_TYPE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lClear);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false);
        mv.visitLabel(lClear);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{SERVER_PLAYER, CARRY_DATA}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "clear", "()V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(2, 2);
        mv.visitEnd();
    }

    // public static void handleStartRidingOtherPacket(Player localPlayer, int mountId, int riderId, boolean ride)
    static void emitHandleStartRidingOtherPacket(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "handleStartRidingOtherPacket", DESC_PKT_OTHER, null, null);
        Label lRet = new Label(), lStop = new Label(), lMountNull = new Label(), lDoStop = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntity", "(I)L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 5); // mount -> slot 5
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntity", "(I)L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 6); // rider -> slot 6
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitJumpInsn(Opcodes.IFEQ, lStop);
        // ride == true
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "startRiding", "(L" + ENTITY + ";ZZ)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.RETURN);
        // ride == false
        mv.visitLabel(lStop);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitJumpInsn(Opcodes.IFNULL, lMountNull);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lDoStop);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "hasPassenger", "(L" + ENTITY + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lDoStop);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLabel(lMountNull);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitTypeInsn(Opcodes.INSTANCEOF, PLAYER);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitLabel(lDoStop);
        mv.visitFrame(Opcodes.F_FULL, 7, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, ENTITY, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "stopRiding", "()V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 4, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(4, 7);
        mv.visitEnd();
    }

    // public static void handleStartRidingPacket(Player localPlayer, int iden, boolean ride)
    static void emitHandleStartRidingPacket(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "handleStartRidingPacket", DESC_PKT_START, null, null);
        Label lRet = new Label(), lStop = new Label(), lDoStop = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "getEntity", "(I)L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRet);
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitJumpInsn(Opcodes.IFEQ, lStop);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "startRiding", "(L" + ENTITY + ";ZZ)Z", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitLabel(lStop);
        mv.visitFrame(Opcodes.F_FULL, 5, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "getVehicle", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lDoStop);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "hasPassenger", "(L" + ENTITY + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lRet);
        mv.visitLabel(lDoStop);
        mv.visitFrame(Opcodes.F_FULL, 5, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER, LEVEL, ENTITY}, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "stopRiding", "()V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[]{PLAYER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(4, 5);
        mv.visitEnd();
    }

    // public static void handleCarryKeyPressed(Player player, boolean pressed)
    static void emitHandleCarryKeyPressed(ClassWriter cw) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "handleCarryKeyPressed", DESC_PKT_KEY, null, null);
        Label lRet = new Label();
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNULL, lRet);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, CARRY_MGR, "getCarryData", "(L" + PLAYER + ";)L" + CARRY_DATA + ";", false);
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CARRY_DATA, "setKeyPressed", "(Z)V", false);
        mv.visitLabel(lRet);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[]{PLAYER, Opcodes.INTEGER}, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(2, 2);
        mv.visitEnd();
    }

    // =========================================================================
    // Individual Class Transformers (all use cr.accept(cn, 0) + COMPUTE_MAXS)
    // =========================================================================

    // 1. PlayerMixin.stopRiding()V
    static boolean patchPlayerMixin(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "stopRiding", "()V");
        if (mn == null) throw new IllegalStateException("PlayerMixin.stopRiding not found");
        boolean done = callsHelper(mn, "isCarriedByPlayerOnServer") && callsHelper(mn, "onPlayerStoppedRidingPlayer");
        if (!apply) return done;
        if (done) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lRet = new Label();
        mn.visitCode();
        // Entity vehicle = this.getVehicle();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER_MIXIN, "getVehicle", "()L" + ENTITY + ";", false);
        mn.visitVarInsn(Opcodes.ASTORE, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitTypeInsn(Opcodes.CHECKCAST, PLAYER);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "isCarriedByPlayerOnServer", DESC_IS_CARRIED, false);
        mn.visitVarInsn(Opcodes.ISTORE, 2);
        // super.stopRiding()
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL, LIVING, "stopRiding", "()V", false);
        // if (vehicle != null && this.getVehicle() != vehicle)
        //     onPlayerStoppedRidingPlayer(vehicle, (Player) this, wasCarried)
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitJumpInsn(Opcodes.IFNULL, lRet);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PLAYER_MIXIN, "getVehicle", "()L" + ENTITY + ";", false);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitJumpInsn(Opcodes.IF_ACMPEQ, lRet);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitTypeInsn(Opcodes.CHECKCAST, PLAYER);
        mn.visitVarInsn(Opcodes.ILOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "onPlayerStoppedRidingPlayer", DESC_ON_STOPPED_RIDING, false);
        mn.visitLabel(lRet);
        mn.visitFrame(Opcodes.F_FULL, 3, new Object[]{PLAYER_MIXIN, ENTITY, Opcodes.INTEGER}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(3, 3);
        mn.visitEnd();
        return true;
    }

    // 2. EntityMixin.onDismountPassenger (keep oalgo$sendPacketSafe intact for v25_slice08!)
    static boolean patchEntityMixin(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "onDismountPassenger",
                "(L" + LIVING + ";L" + CIR + ";)V");
        if (mn == null) throw new IllegalStateException("EntityMixin.onDismountPassenger not found");
        boolean hasCancel = false;
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i + 1 < an.values.size(); i += 2) {
                        if ("cancellable".equals(an.values.get(i)) && Boolean.TRUE.equals(an.values.get(i + 1))) {
                            hasCancel = true;
                        }
                    }
                }
            }
        }
        boolean done = hasCancel && callsHelper(mn, "resolveDismountLocation");
        if (!apply) return done;
        if (done) return false;
        // Set cancellable = true on @Inject
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc)) {
                    if (an.values == null) an.values = new ArrayList<>();
                    boolean found = false;
                    for (int i = 0; i + 1 < an.values.size(); i += 2) {
                        if ("cancellable".equals(an.values.get(i))) {
                            an.values.set(i + 1, Boolean.TRUE);
                            found = true;
                        }
                    }
                    if (!found) {
                        an.values.add("cancellable");
                        an.values.add(Boolean.TRUE);
                    }
                }
            }
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lRet = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitTypeInsn(Opcodes.CHECKCAST, ENTITY);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "resolveDismountLocation", DESC_RESOLVE_DISMOUNT, false);
        mn.visitVarInsn(Opcodes.ASTORE, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitJumpInsn(Opcodes.IFNULL, lRet);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false);
        mn.visitLabel(lRet);
        mn.visitFrame(Opcodes.F_FULL, 4, new Object[]{ENTITY_MIXIN, LIVING, CIR, VEC3}, 0, new Object[0]);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(2, 4);
        mn.visitEnd();
        return true;
    }

    // 3. CarryOnData.clear()V -> also reset this.keyPressed = false (keep oalgo$resolveCarriedPlayer untouched!)
    static boolean patchCarryOnData(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "clear", "()V");
        if (mn == null) throw new IllegalStateException("CarryOnData.clear not found");
        boolean done = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && CARRY_DATA.equals(fi.owner) && "keyPressed".equals(fi.name) && "Z".equals(fi.desc)) {
                done = true;
            }
        }
        if (!apply) return done;
        if (done) return false;
        boolean inserted = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList insns = new InsnList();
                insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
                insns.add(new InsnNode(Opcodes.ICONST_0));
                insns.add(new FieldInsnNode(Opcodes.PUTFIELD, CARRY_DATA, "keyPressed", "Z"));
                mn.instructions.insertBefore(n, insns);
                inserted = true;
                break;
            }
        }
        if (!inserted) throw new IllegalStateException("RETURN not found in CarryOnData.clear");
        return true;
    }

    // 4. CarryOnDataSyncHandler.sendToPlayer -> allow sync while player is on death screen (!isAlive) + safe instanceof check
    static boolean patchSyncHandler(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "sendToPlayer", "(L" + ATTACH_HOLDER + ";L" + SERVER_PLAYER + ";)Z");
        if (mn == null) throw new IllegalStateException("CarryOnDataSyncHandler.sendToPlayer not found");
        boolean hasIsAlive = false;
        boolean hasInstanceof = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && "isAlive".equals(mi.name)) hasIsAlive = true;
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && SERVER_PLAYER.equals(ti.desc)) hasInstanceof = true;
        }
        boolean done = !hasIsAlive && hasInstanceof;
        if (!apply) return done;
        if (done) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        Label lFalse = new Label();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_PLAYER);
        mn.visitJumpInsn(Opcodes.IFEQ, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitTypeInsn(Opcodes.CHECKCAST, SERVER_PLAYER);
        mn.visitVarInsn(Opcodes.ASTORE, 3);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mvNullCheck(mn, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "connection", "L" + SGPLI + ";");
        mn.visitJumpInsn(Opcodes.IFNULL, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitFieldInsn(Opcodes.GETFIELD, ENTITY, "tickCount", "I");
        mn.visitJumpInsn(Opcodes.IFLE, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 3);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mn.visitJumpInsn(Opcodes.IFNE, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false);
        mn.visitJumpInsn(Opcodes.IFNE, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitFieldInsn(Opcodes.GETFIELD, ENTITY, "tickCount", "I");
        mn.visitJumpInsn(Opcodes.IFLE, lFalse);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL, ATTACH_SYNC_HANDLER, "sendToPlayer",
                "(L" + ATTACH_HOLDER + ";L" + SERVER_PLAYER + ";)Z", true);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitLabel(lFalse);
        mn.visitFrame(Opcodes.F_FULL, 3, new Object[]{SYNC_HANDLER, ATTACH_HOLDER, SERVER_PLAYER}, 0, new Object[0]);
        mn.visitInsn(Opcodes.ICONST_0);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitMaxs(3, 4);
        mn.visitEnd();
        return true;
    }

    static void mvNullCheck(MethodVisitor mv, Label target) {
        mv.visitJumpInsn(Opcodes.IFNULL, target);
    }

    // 5. PickupHandler.tryPickupEntity (player branch -> OalgoCarryPlayerHelper.tryPickupPlayer)
    static boolean patchPickupHandler(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tryPickupEntity",
                "(L" + SERVER_PLAYER + ";L" + ENTITY + ";Ljava/util/function/Function;)Z");
        if (mn == null) throw new IllegalStateException("PickupHandler.tryPickupEntity not found");
        boolean done = callsHelper(mn, "tryPickupPlayer");
        if (!apply) return done;
        if (done) return false;
        // Locate: ALOAD 1; INSTANCEOF Player; IFEQ <entityBranch>; ALOAD 1; CHECKCAST Player; ASTORE 8
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int astoreIdx = -1;
        LabelNode entityBranchLbl = null;
        for (int i = 0; i + 5 < arr.length; i++) {
            if (arr[i] instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                    && arr[i + 1] instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && PLAYER.equals(ti.desc)
                    && arr[i + 2] instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ
                    && arr[i + 3] instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 1
                    && arr[i + 4] instanceof TypeInsnNode cc && cc.getOpcode() == Opcodes.CHECKCAST && PLAYER.equals(cc.desc)
                    && arr[i + 5] instanceof VarInsnNode st && st.getOpcode() == Opcodes.ASTORE && st.var == 8) {
                astoreIdx = i + 5;
                entityBranchLbl = ji.label;
                break;
            }
        }
        if (astoreIdx < 0 || entityBranchLbl == null) {
            throw new IllegalStateException("Player branch pattern not found in PickupHandler.tryPickupEntity");
        }
        // Remove all nodes strictly between arr[astoreIdx] and entityBranchLbl
        AbstractInsnNode cur = arr[astoreIdx].getNext();
        while (cur != null && cur != entityBranchLbl) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        if (cur != entityBranchLbl) {
            throw new IllegalStateException("entityBranchLbl not reached in PickupHandler.tryPickupEntity");
        }
        // Insert delegation: return OalgoCarryPlayerHelper.tryPickupPlayer(player, otherPlayer, carry, result);
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ALOAD, 8));
        call.add(new VarInsnNode(Opcodes.ALOAD, 7));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "tryPickupPlayer", DESC_TRY_PICKUP_PLAYER, false));
        call.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.insert(arr[astoreIdx], call);
        // Fix the StackMapFrame right after entityBranchLbl: previously it was F_CHOP(1) chopping slot 8 (Player)
        // which was appended inside the removed player branch! Now slot 8 was never appended in a frame,
        // so change that F_CHOP(1) to F_SAME!
        AbstractInsnNode scan = entityBranchLbl.getNext();
        while (scan != null && (scan instanceof LineNumberNode || scan instanceof LabelNode)) {
            scan = scan.getNext();
        }
        if (scan instanceof FrameNode fn && fn.type == Opcodes.F_CHOP) {
            mn.instructions.set(fn, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        }
        return true;
    }

    // 6. PlacementHandler:
    //    (a) oalgo$clearMissingCarriedPlayer -> delegate to cleanupStalePlayerCarry (keeps w4_s8 --check PASS!)
    //    (b) tryPlaceEntity (after w4_s8 null check & 9-local FrameNode!) -> delegate to tryPlaceCarriedPlayer
    //    (c) tryStackEntity (after CarryType check) -> delegate to tryStackCarriedPlayerIfPlayer
    //    (d) placeCarried (PLAYER branch ejectPassengers) -> delegate to cleanupStalePlayerCarry
    static boolean patchPlacementHandler(ClassNode cn, boolean apply) {
        MethodNode mClear = findMethod(cn, "oalgo$clearMissingCarriedPlayer",
                "(L" + SERVER_PLAYER + ";L" + CARRY_DATA + ";)V");
        MethodNode mPlace = findMethod(cn, "tryPlaceEntity",
                "(L" + SERVER_PLAYER + ";L" + BLOCK_POS + ";L" + DIRECTION + ";Ljava/util/function/BiFunction;)Z");
        MethodNode mStack = findMethod(cn, "tryStackEntity",
                "(L" + SERVER_PLAYER + ";L" + ENTITY + ";)V");
        MethodNode mDrop = findMethod(cn, "placeCarried", "(L" + SERVER_PLAYER + ";)V");
        if (mClear == null || mPlace == null || mStack == null || mDrop == null) {
            throw new IllegalStateException("Expected methods missing in PlacementHandler");
        }
        boolean doneClear = callsHelper(mClear, "cleanupStalePlayerCarry");
        boolean donePlace = callsHelper(mPlace, "tryPlaceCarriedPlayer");
        boolean doneStack = callsHelper(mStack, "tryStackCarriedPlayerIfPlayer");
        boolean doneDrop = callsHelper(mDrop, "cleanupStalePlayerCarry");
        if (!apply) return doneClear && donePlace && doneStack && doneDrop;
        if (doneClear && donePlace && doneStack && doneDrop) return false;

        // (a) oalgo$clearMissingCarriedPlayer
        if (!doneClear) {
            mClear.instructions.clear();
            mClear.tryCatchBlocks.clear();
            if (mClear.localVariables != null) mClear.localVariables.clear();
            mClear.visitCode();
            mClear.visitVarInsn(Opcodes.ALOAD, 0);
            mClear.visitVarInsn(Opcodes.ALOAD, 1);
            mClear.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false);
            mClear.visitInsn(Opcodes.RETURN);
            mClear.visitMaxs(2, 2);
            mClear.visitEnd();
        }

        // (b) tryPlaceEntity: replace [ALOAD 0; ejectPassengers ... ICONST_1; IRETURN] with tryPlaceCarriedPlayer call
        //     Preserves oalgo$clearMissingCarriedPlayer call AND w4_s8's 9-local FrameNode right before ALOAD 0!
        if (!donePlace) {
            AbstractInsnNode[] arr = mPlace.instructions.toArray();
            int startIdx = -1;
            int endIdx = -1;
            for (int i = 0; i + 1 < arr.length; i++) {
                if (arr[i] instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                        && arr[i + 1] instanceof MethodInsnNode mi && "ejectPassengers".equals(mi.name)) {
                    startIdx = i;
                    for (int j = i + 2; j < arr.length; j++) {
                        if (arr[j].getOpcode() == Opcodes.IRETURN) {
                            endIdx = j;
                            break;
                        }
                    }
                    break;
                }
            }
            if (startIdx < 0 || endIdx < 0) {
                throw new IllegalStateException("Player release block not found in PlacementHandler.tryPlaceEntity");
            }
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 8));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
            rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "tryPlaceCarriedPlayer", DESC_TRY_PLACE_PLAYER, false));
            rep.add(new InsnNode(Opcodes.IRETURN));
            mPlace.instructions.insertBefore(arr[startIdx], rep);
            for (int k = startIdx; k <= endIdx; k++) {
                mPlace.instructions.remove(arr[k]);
            }
        }

        // (c) tryStackEntity: right before `aload_0; invokevirtual ServerPlayer.level()` (after the CarryType check),
        //     insert: if (OalgoCarryPlayerHelper.tryStackCarriedPlayerIfPlayer(player, carry, entityClicked)) return;
        if (!doneStack) {
            AbstractInsnNode[] arr = mStack.instructions.toArray();
            AbstractInsnNode anchor = null;
            for (int i = 0; i + 2 < arr.length; i++) {
                if (arr[i] instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && arr[i + 1] instanceof MethodInsnNode mi && "level".equals(mi.name)
                        && arr[i + 2] instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ASTORE && v3.var == 3) {
                    anchor = arr[i];
                    break;
                }
            }
            if (anchor == null) {
                throw new IllegalStateException("level() anchor not found in PlacementHandler.tryStackEntity");
            }
            LabelNode contLbl = new LabelNode();
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "tryStackCarriedPlayerIfPlayer", DESC_TRY_STACK_IF_PLAYER, false));
            hook.add(new JumpInsnNode(Opcodes.IFEQ, contLbl));
            hook.add(new InsnNode(Opcodes.RETURN));
            hook.add(contLbl);
            hook.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mStack.instructions.insertBefore(anchor, hook);
        }

        // (d) placeCarried: replace `aload_0; invokevirtual ejectPassengers` with `aload_0; aload_1; invokestatic cleanupStalePlayerCarry`
        if (!doneDrop) {
            AbstractInsnNode[] arr = mDrop.instructions.toArray();
            boolean found = false;
            for (int i = 0; i + 1 < arr.length; i++) {
                if (arr[i] instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                        && arr[i + 1] instanceof MethodInsnNode mi && "ejectPassengers".equals(mi.name)) {
                    mDrop.instructions.insertBefore(arr[i + 1], new VarInsnNode(Opcodes.ALOAD, 1));
                    mDrop.instructions.set(arr[i + 1],
                            new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "cleanupStalePlayerCarry", DESC_CLEANUP_STALE, false));
                    found = true;
                    break;
                }
            }
            if (!found) {
                throw new IllegalStateException("ejectPassengers not found in PlacementHandler.placeCarried");
            }
        }
        return true;
    }

    // 7. CarryOnCommon:
    //    (a) onCarryTick -> stale player carry watchdog right inside `if (carry.isCarrying())`
    //    (b) onRiderDisconnected -> delegate to onPlayerDisconnectOrDeath (handles BOTH rider & carrier!)
    static boolean patchCarryOnCommon(ClassNode cn, boolean apply) {
        MethodNode mTick = findMethod(cn, "onCarryTick", "(L" + SERVER_PLAYER + ";)V");
        MethodNode mDisc = findMethod(cn, "onRiderDisconnected", "(L" + PLAYER + ";)V");
        if (mTick == null || mDisc == null) throw new IllegalStateException("Methods missing in CarryOnCommon");
        boolean doneTick = callsHelper(mTick, "validateCarriedPlayerTick");
        boolean doneDisc = callsHelper(mDisc, "onPlayerDisconnectOrDeath");
        if (!apply) return doneTick && doneDisc;
        if (doneTick && doneDisc) return false;

        if (!doneTick) {
            // Locate: ALOAD 1; INVOKEVIRTUAL isCarrying()Z; IFEQ <end>
            AbstractInsnNode[] arr = mTick.instructions.toArray();
            JumpInsnNode ifeqNode = null;
            for (int i = 0; i + 2 < arr.length; i++) {
                if (arr[i] instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                        && arr[i + 1] instanceof MethodInsnNode mi && "isCarrying".equals(mi.name) && "()Z".equals(mi.desc)
                        && arr[i + 2] instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ifeqNode = ji;
                    break;
                }
            }
            if (ifeqNode == null) throw new IllegalStateException("isCarrying check not found in CarryOnCommon.onCarryTick");
            // Find the FIRST existing FrameNode after ifeqNode (which is F_APPEND [CarryOnData] at tickCount==1 merge)
            // and convert it to F_SAME because our new contLbl frame already appends CarryOnData!
            AbstractInsnNode scan = ifeqNode.getNext();
            while (scan != null) {
                if (scan instanceof FrameNode fn) {
                    if (fn.type == Opcodes.F_APPEND) {
                        mTick.instructions.set(fn, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    }
                    break;
                }
                scan = scan.getNext();
            }
            LabelNode contLbl = new LabelNode();
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "validateCarriedPlayerTick", DESC_VALIDATE_TICK, false));
            hook.add(new JumpInsnNode(Opcodes.IFEQ, contLbl));
            hook.add(new InsnNode(Opcodes.RETURN));
            hook.add(contLbl);
            hook.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{CARRY_DATA}, 0, null));
            mTick.instructions.insert(ifeqNode, hook);
        }

        if (!doneDisc) {
            mDisc.instructions.clear();
            mDisc.tryCatchBlocks.clear();
            if (mDisc.localVariables != null) mDisc.localVariables.clear();
            mDisc.visitCode();
            mDisc.visitVarInsn(Opcodes.ALOAD, 0);
            mDisc.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "onPlayerDisconnectOrDeath", DESC_ON_DISCONNECT, false);
            mDisc.visitInsn(Opcodes.RETURN);
            mDisc.visitMaxs(1, 1);
            mDisc.visitEnd();
        }
        return true;
    }

    // 8. CommonEvents.onEntityRightClick -> delegate carrying branch to handleCarryingEntityInteract (keep playerAttack untouched!)
    static boolean patchCommonEvents(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "onEntityRightClick", "(L" + ENTITY_INTERACT + ";)V");
        if (mn == null) throw new IllegalStateException("CommonEvents.onEntityRightClick not found");
        boolean done = callsHelper(mn, "handleCarryingEntityInteract");
        if (!apply) return done;
        if (done) return false;
        // Locate: ALOAD 1; CHECKCAST ServerPlayer; ALOAD 3; INVOKESTATIC PlacementHandler.tryStackEntity
        AbstractInsnNode[] arr = mn.instructions.toArray();
        boolean found = false;
        for (int i = 0; i + 3 < arr.length; i++) {
            if (arr[i] instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                    && arr[i + 1] instanceof TypeInsnNode cc && cc.getOpcode() == Opcodes.CHECKCAST && SERVER_PLAYER.equals(cc.desc)
                    && arr[i + 2] instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3
                    && arr[i + 3] instanceof MethodInsnNode mi && PLACEMENT.equals(mi.owner) && "tryStackEntity".equals(mi.name)) {
                mn.instructions.insertBefore(arr[i], new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.insertBefore(arr[i + 3], new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.set(arr[i + 3],
                        new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "handleCarryingEntityInteract", DESC_HANDLE_CARRYING_INTERACT, false));
                found = true;
                break;
            }
        }
        if (!found) throw new IllegalStateException("tryStackEntity call not found in CommonEvents.onEntityRightClick");
        return true;
    }

    // 9. CommandCarryOn.handleClear -> release carried player before carry.clear()
    static boolean patchCommandCarryOn(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "handleClear", "(L" + CMD_SRC + ";Ljava/util/Collection;)I");
        if (mn == null) throw new IllegalStateException("CommandCarryOn.handleClear not found");
        boolean done = callsHelper(mn, "beforeClearCommand");
        if (!apply) return done;
        if (done) return false;
        AbstractInsnNode[] arr = mn.instructions.toArray();
        boolean found = false;
        for (int i = 0; i + 1 < arr.length; i++) {
            if (arr[i] instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 5
                    && arr[i + 1] instanceof MethodInsnNode mi && CARRY_DATA.equals(mi.owner) && "clear".equals(mi.name)) {
                mn.instructions.insertBefore(arr[i], new VarInsnNode(Opcodes.ALOAD, 4));
                mn.instructions.set(arr[i + 1],
                        new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "beforeClearCommand", DESC_BEFORE_CLEAR, false));
                found = true;
                break;
            }
        }
        if (!found) throw new IllegalStateException("carry.clear() not found in CommandCarryOn.handleClear");
        return true;
    }

    // 10. ClientboundStartRidingOtherPlayerPacket.handle(Player)V
    static boolean patchPktOther(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "handle", "(L" + PLAYER + ";)V");
        if (mn == null) throw new IllegalStateException("ClientboundStartRidingOtherPlayerPacket.handle not found");
        boolean done = callsHelper(mn, "handleStartRidingOtherPacket");
        if (!apply) return done;
        if (done) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, PKT_OTHER, "mount", "I");
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, PKT_OTHER, "rider", "I");
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, PKT_OTHER, "ride", "Z");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "handleStartRidingOtherPacket", DESC_PKT_OTHER, false);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(4, 2);
        mn.visitEnd();
        return true;
    }

    // 11. ClientboundStartRidingPacket.handle(Player)V
    static boolean patchPktStart(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "handle", "(L" + PLAYER + ";)V");
        if (mn == null) throw new IllegalStateException("ClientboundStartRidingPacket.handle not found");
        boolean done = callsHelper(mn, "handleStartRidingPacket");
        if (!apply) return done;
        if (done) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, PKT_START, "iden", "I");
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, PKT_START, "ride", "Z");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "handleStartRidingPacket", DESC_PKT_START, false);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(3, 2);
        mn.visitEnd();
        return true;
    }

    // 12. ServerboundCarryKeyPressedPacket.handle(Player)V
    static boolean patchPktKey(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "handle", "(L" + PLAYER + ";)V");
        if (mn == null) throw new IllegalStateException("ServerboundCarryKeyPressedPacket.handle not found");
        boolean done = callsHelper(mn, "handleCarryKeyPressed");
        if (!apply) return done;
        if (done) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitFieldInsn(Opcodes.GETFIELD, PKT_KEY, "pressed", "Z");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, HELPER, "handleCarryKeyPressed", DESC_PKT_KEY, false);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(2, 2);
        mn.visitEnd();
        return true;
    }

    static boolean checkHelperPresent(Path helperPath) throws Exception {
        if (!Files.isRegularFile(helperPath)) return false;
        byte[] raw = Files.readAllBytes(helperPath);
        byte[] expected = buildHelperClass();
        return Arrays.equals(raw, expected);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean apply = "apply".equals(mode);
        boolean pending = false;
        int patched = 0;

        Path helperIn = inDir.resolve(HELPER + ".class");
        boolean helperOk = checkHelperPresent(helperIn);
        if (!apply) {
            System.out.println((helperOk ? "OK " : "PENDING ") + HELPER);
            if (!helperOk) pending = true;
        } else if (!helperOk) {
            byte[] helperBytes = buildHelperClass();
            verifyClassBytes(helperBytes, HELPER);
            Path dst = outDir.resolve(HELPER + ".class");
            Files.createDirectories(dst.getParent());
            Files.write(dst, helperBytes);
            System.out.println("GENERATED " + HELPER + " (" + helperBytes.length + " B)");
            patched++;
        } else {
            System.out.println("NOOP " + HELPER);
        }

        for (int i = 3; i < args.length; i++) {
            String entry = args[i];
            byte[] raw = Files.readAllBytes(inDir.resolve(entry));
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            boolean res = switch (cn.name) {
                case PLAYER_MIXIN -> patchPlayerMixin(cn, apply);
                case ENTITY_MIXIN -> patchEntityMixin(cn, apply);
                case CARRY_DATA -> patchCarryOnData(cn, apply);
                case SYNC_HANDLER -> patchSyncHandler(cn, apply);
                case PICKUP -> patchPickupHandler(cn, apply);
                case PLACEMENT -> patchPlacementHandler(cn, apply);
                case COMMON -> patchCarryOnCommon(cn, apply);
                case COMMON_EVENTS -> patchCommonEvents(cn, apply);
                case CMD_CARRYON -> patchCommandCarryOn(cn, apply);
                case PKT_OTHER -> patchPktOther(cn, apply);
                case PKT_START -> patchPktStart(cn, apply);
                case PKT_KEY -> patchPktKey(cn, apply);
                default -> throw new IllegalStateException("Unexpected target: " + cn.name);
            };

            if (!apply) {
                System.out.println((res ? "OK " : "PENDING ") + cn.name);
                if (!res) pending = true;
            } else if (res) {
                // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES!
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyClassBytes(out, cn.name);
                Path dst = outDir.resolve(entry);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
                System.out.println("PATCHED " + cn.name + " (" + raw.length + " -> " + out.length + " B)");
                patched++;
            } else {
                System.out.println("NOOP " + cn.name);
            }
        }

        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
        System.out.println("TOTAL_PATCHED=" + patched);
    }
}
"""


def _compile_helper(tmp: Path) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchCarryOnPlayerPickup.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([javac_bin, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return java_bin, f"{asm_cp}{os.pathsep}{tmp}"


def _rewrite_jar_with_additions(
    jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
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
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = additions.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    fn_low = info.filename.lower()
                    if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                        info.compress_type = zipfile.ZIP_STORED
                    write_zip_entry(zout, info, data)
                for name, data in sorted(additions.items()):
                    if name in seen:
                        continue
                    zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _check_or_apply(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="carryon_player_") as td:
        tmp = Path(td)
        java_bin, cp = _compile_helper(tmp)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if HELPER_ENTRY in names:
                dst = in_dir / HELPER_ENTRY
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(HELPER_ENTRY))
            for t in TARGETS:
                if t not in names:
                    print(f"ERROR: missing expected class {t} in {jar_path.name}", file=sys.stderr)
                    return 2
                dst = in_dir / t
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(t))
        r = subprocess.run(
            [java_bin, "-cp", cp, "PatchCarryOnPlayerPickup", mode, str(in_dir), str(out_dir), *TARGETS],
            capture_output=True,
            text=True,
        )
        out_text = (r.stdout + r.stderr).strip()
        if out_text:
            print(out_text)
        if mode == "check":
            return 0 if r.returncode == 0 else (1 if r.returncode == 1 else 2)
        if r.returncode != 0:
            return 2
        repls: dict[str, bytes] = {}
        adds: dict[str, bytes] = {}
        if out_dir.exists():
            with zipfile.ZipFile(jar_path, "r") as zf:
                existing = set(zf.namelist())
            for f in sorted(out_dir.rglob("*.class")):
                rel = f.relative_to(out_dir).as_posix()
                raw = f.read_bytes()
                if rel in existing:
                    repls[rel] = raw
                else:
                    adds[rel] = raw
        if repls or adds:
            _rewrite_jar_with_additions(jar_path, repls, adds)
            verify_zip_integrity(jar_path)
            print(
                f"APPLIED {len(repls)} modified + {len(adds)} added classes to {jar_path.name} "
                f"sha256={sha256_file(jar_path)}"
            )
        else:
            print(f"NOOP {jar_path.name} (already patched)")
        return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="carryon_player_st_") as td:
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
            # Input jar was already patched; mutate helper entry to verify negative check returns 1
            neg_jar = tmp / "neg.jar"
            shutil.copy2(c1, neg_jar)
            with zipfile.ZipFile(c1, "r") as z:
                raw = z.read(HELPER_ENTRY)
            mutated = raw.replace(b"OALGO_PLAYER_FIX_VERSION", b"OALGO_PLAYER_FIX_VERSIOX")
            if mutated != raw:
                _rewrite_jar_with_additions(neg_jar, {HELPER_ENTRY: mutated}, {})
                neg_rc = _check_or_apply(neg_jar, "check")

        bad_jij: list[str] = []
        sigs: list[str] = []
        with zipfile.ZipFile(c1, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
            tz = z.testzip()
            for info in z.infolist():
                fn_low = info.filename.lower()
                if is_signature_entry(info.filename):
                    sigs.append(info.filename)
                if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        bad_jij.append(info.filename)

        idem = chk == 0 and h1 == h1b
        det = h1 == h2
        neg_ok = neg_rc == 1
        print(
            f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} "
            f"dups={dups} sigs={sigs} bad_jij={bad_jij}"
        )
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not sigs and not bad_jij) else 2


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Fix CarryOn player pickup, carrying sync, and release bugs in QoL-Bundle-26.4.jar."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 iff all fixes are applied (read-only)")
    g.add_argument("--apply", action="store_true", help="Apply fixes idempotently in place")
    g.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, and negative check tests")
    ap.add_argument("target", nargs="?", type=Path, default=DEFAULT_JAR, help="QoL-Bundle-26.4.jar or mods directory")
    args = ap.parse_args()
    jar = args.target / JAR_NAME if args.target.is_dir() else args.target
    if args.self_test:
        return _self_test(jar)
    return _check_or_apply(jar, "check" if args.check else "apply")


if __name__ == "__main__":
    raise SystemExit(main())
