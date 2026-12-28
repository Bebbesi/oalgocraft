#!/usr/bin/env python3
"""Neon XHigh Deep Bug Hunt — Magic & Non-Overworld Dimensions OW2 ASM 9.x patcher.

Deterministic, idempotent --check / --apply patcher covering 13 jars / 42 classes
(MC 26.4, NeoForge 26.4.0.32-beta, Temurin JDK 25):

1. AdAstra-Suite-26.4.jar
   - earth/terrarium/adastra/common/utils/ModUtils.land:
     `teleportToDimension` returns `@Nullable Entity` (null when dimension travel is
     cancelled, e.g. Age Gate). Guard `teleported == null` before spawning the Lander
     and calling `teleported.startRiding(lander)` (prevents server NPE + ghost Lander
     + lost Rocket).

2. NaturesAura-Suite-26.4.jar
   - de/ellpeck/naturesaura/blocks/tiles/BlockEntityPickupStopper.{onLoad,setRemoved}
   - de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpawnLamp.{onLoad,setRemoved}
   - de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpring.{onLoad,setRemoved}:
     Guard `this.level == null` before `this.level.isClientSide()`.
   - de/ellpeck/naturesaura/blocks/BlockDimensionRail.getGoalCoords:
     Guard null `level.getServer()` and null `goalLevel` before `goalLevel.getRespawnData()`.

3. the_bumblezone-26.4.jar
   - com/telepathicgrunt/the_bumblezone/mixin/client/ClientPacketListenerMixin
     .bumblezone$setLevelLoadScreenNewLevel:
     Retarget `@ModifyArg` from NeoForge 26.4's deprecated 3-arg delegate
     `startWaitingForNewLevel(LocalPlayer, ClientLevel, Reason)` (which no longer
     calls `Minecraft.setScreenAndShow`) to the live 5-arg overload
     `(LocalPlayer, ClientLevel, Reason, ResourceKey, ResourceKey)V`, and guard
     `screen instanceof LevelLoadingScreenInterface && level != null`.
   - com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationHookup
     .teleportOutOfBz:
     Guard null `MinecraftServer`, invalid/unparseable `defaultDimension`, missing
     fallback dimension (falls back to `server.overworld()`), and null `targetLevel`.

4. compactmachines-neoforge-7.0.89.jar
   - dev/compactmods/machines/room/RoomBlocks.getInternalBlocks:
     Guard null `server` or null CompactDimension `ServerLevel` (returns completed
     future with empty `StructureTemplate`).
   - dev/compactmods/machines/client/machine/ClientMachinePacketHandler
     .openRoomPreviewScreen:
     Guard `mc == null || mc.level == null || mc.gui == null`.

5. TwilightForest-Suite-26.4.jar
   - twilightforest/network/AreaProtectionPacket$1.run:
     Guard null `ctx`, null `ctx.player()`, and null fallback `Minecraft.level`.
   - twilightforest/network/SpawnCharmPacket$1.run:
     Guard null `ctx`, null `ctx.player()`, non-ClientLevel, and null `mc.player`.
   - twilightforest/entity/SlideBlock.tick:
     Apply discarded `getDeltaMovement().multiply(0.98, 0.98, 0.98)` via `setDeltaMovement`.
   - twilightforest/entity/projectile/IceBomb.tick:
     Apply discarded `getDeltaMovement().multiply(0.1, 0.1, 0.1)` via `setDeltaMovement`.

6. Aether-Suite-26.4.jar
   - io/github/razordevs/deep_aether/item/gear/other/SliderEye.HandleServer:
     Assign both discarded `motion.multiply(1.0, -1.0, 1.0)` and `motion.add(0.0, 1.0, 0.0)`
     results back to local `motion` (slot 10).

7. ArsNouveau-Suite-26.4.jar
   - com/hollingsworth/arsnouveau/common/items/DominionWand
     .{useOn,getWandableBlock,interactLivingEntity}:
     Guard null `server.getLevel(storedDim)` via fallback to the current `Level`.
   - com/hollingsworth/arsnouveau/common/block/tile/WixieCauldronTile.rotateCraft:
     Guard `Level.getBlockEntity(BlockPos)` inside `betweenClosed` with a pre-call
     `if (this.level == null || !this.level.isLoaded(pos)) continue;` branch
     (preserving `INVOKEVIRTUAL Level.getBlockEntity` for AE2/arseng `WixieCauldronTileMixin`).
   - com/hollingsworth/arsnouveau/common/ritual/RitualMobCapture.tick:
     Guard `Level.getBlockState(BlockPos)` and `Level.getBlockEntity(BlockPos)` inside
     `betweenClosed` with `isLoaded(pos)`.
   - com/hollingsworth/arsnouveau/api/spell/AbstractCaster.castSpell:
     Guard null `fakePlayer.getAttribute(BLOCK_INTERACTION_RANGE)` (defaults to 4.5D).

8. IronsSpellbooks-Suite-26.4.jar
   - io/redspace/ironsspellbooks/entity/spells/fire_breath/FireBreathProjectile.tick:
     Guard `this.getOwner() == null` before griefing loop (still runs `super.tick()`).
   - io/redspace/ironsspellbooks/render/animation/AnimationHelper
     .{cancelPlayerAnimation,animatePlayerStart}:
     Guard null `player` and non-`AbstractClientPlayer` casts.
   - io/redspace/ironsspellbooks/player/ClientSpellCastHelper
     .{handleCastErrorMessage,handleClientboundOakskinParticles,
       handleClientboundOnClientCast,handleClientBoundOnCastStarted,
       handleClientBoundOnCastFinished}:
     Guard null `mc` / `mc.player` / `mc.level` / `mc.gui` and null `getPlayerByUUID`
     (while still resetting client cast state on `handleClientBoundOnCastFinished`).
   - net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity.<clinit>:
     Replace strong static `HashMap`s (`clashingWithMap`, `ownerMap`) that are never
     cleaned up with `Collections.synchronizedMap(new WeakHashMap<>())`.
   - io/redspace/ironsspellbooks/effect/AbyssalShroudEffect.doEffect:
     Assign discarded `offset.yRot(...)` to local 4.
   - io/redspace/ironsspellbooks/spells/fire/WallOfFireSpell.onRecastFinished:
     Assign discarded `avg.add(...)` and `avg.scale(...)` to local 8.
   - io/redspace/ironsspellbooks/spells/fire/BurningDashSpell.onCast:
     Assign discarded `dash.add(0, 0.25, 0)` to local 8.
   - io/redspace/ironsspellbooks/spells/lightning/VoltStrikeSpell.onCast:
     Assign both discarded `dash.add(...)` calls to local 12.
   - io/redspace/ironsspellbooks/spells/evocation/SummonHorseSpell.onCast:
     Assign discarded `spawn.add(...)` to local 9.
   - net/acetheeldritchking/cataclysm_spellbooks/spells/ice/CursedRushSpell.onCast:
     Assign discarded `dash.add(0, 0.25, 0)` to local 8.

9. Occultism-Suite-26.4.jar
   - com/klikli_dev/occultism/network/MessageHandler$ClientMessageHandler.handleClient:
     Guard `mc == null || mc.player == null || mc.level == null`.
   - com/klikli_dev/modonomicon/network/ClientMessageHandler.handleClient:
     Guard `mc == null || mc.player == null || mc.level == null`.
   - com/klikli_dev/modonomicon/data/BookDataManager.onRecipesUpdated:
     Guard `level == null` before `level.registryAccess()`.
   - com/klikli_dev/occultism/common/ritual/Ritual.{getSacrificialBowls,getRitualCatcher}:
     Guard `Level.getBlockEntity(BlockPos)` inside `betweenClosed` with `isLoaded(pos)`.

10. Malum-Suite-26.4.jar
    - com/sammy/malum/common/data/attachment/SoulWardData.recoverSoulWard:
      Guard null `entity` / null `SOUL_WARD_CAPACITY` attribute.
    - com/sammy/malum/common/data/attachment/MalignantInfluenceData.recoverAegis:
      Guard null `entity` / null `MALIGNANT_AEGIS_CAPACITY` attribute.
    - com/sammy/malum/common/data/attachment/StaffAbilityData.getStaffChargeLimit:
      Guard null `entity` / null `CHARGE_CAPACITY` attribute (defaults to 0.0D).
    - com/sammy/malum/common/item/curiosities/weapons/scythe/MalumScytheItem
      .getScytheDamage:
      Guard null `ATTACK_DAMAGE` and `MAGIC_DAMAGE` attributes (defaults to 0.0D).
    - team/lodestar/lodestone/client/LodestoneClientAccess.handleTotemOfUndying:
      Guard `mc == null || mc.level == null`.

11. Draconic-Suite-26.4.jar
    - codechicken/lib/util/ItemUtils.ejectItem:
      Assign discarded `pos.relative(side)` back to local `pos` (slot 1).
    - com/brandon3055/brandonscore/network/ClientPacketHandler
      .{handlePacket,handleEntitySpawn}:
      Guard null `mc.level` (cases 1/2/8) and null `mc.player` (cases 4/7) without
      blocking pre-world cases 14/15; fix `handleEntitySpawn` setting projectile owner
      to itself (`aload 16`) instead of the resolved owner entity (`aload 18`).
    - com/brandon3055/draconicevolution/blocks/tileentity/TileDislocatorReceptacle
      .deactivate:
      Guard `Level.getBlockEntity(BlockPos)` inside `betweenClosed` with `isLoaded(pos)`.

12. ForbiddenArcanus-Suite-26.4.jar
    - com/stal111/forbidden_arcanus/common/block/clibano/ClibanoMainPartBlock.dismantle:
      Guard `Level.getBlockEntity(BlockPos)` inside `betweenClosed` with `isLoaded(pos)`.

13. The_Undergarden-26.4-0.9.9.jar
    - quek/undergarden/event/UndergardenToolEvents.froststeelTickEvent:
      Guard null `entity.getAttribute(MOVEMENT_SPEED)` before `.getModifier(...)`.

Usage:
  py port/tools/patch_xhbh_magic_dims_26_4.py --check <mods_dir_or_jar>... [--asm-dir <dir>]
  py port/tools/patch_xhbh_magic_dims_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    verify_zip_integrity,
)

TARGET_JARS = (
    "AdAstra-Suite-26.4.jar",
    "NaturesAura-Suite-26.4.jar",
    "the_bumblezone-26.4.jar",
    "compactmachines-neoforge-7.0.89.jar",
    "TwilightForest-Suite-26.4.jar",
    "Aether-Suite-26.4.jar",
    "ArsNouveau-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
    "Malum-Suite-26.4.jar",
    "Draconic-Suite-26.4.jar",
    "ForbiddenArcanus-Suite-26.4.jar",
    "The_Undergarden-26.4-0.9.9.jar",
)

JAR_CLASSES: dict[str, tuple[str, ...]] = {
    "AdAstra-Suite-26.4.jar": (
        "earth/terrarium/adastra/common/utils/ModUtils.class",
    ),
    "NaturesAura-Suite-26.4.jar": (
        "de/ellpeck/naturesaura/blocks/tiles/BlockEntityPickupStopper.class",
        "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpawnLamp.class",
        "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpring.class",
        "de/ellpeck/naturesaura/blocks/BlockDimensionRail.class",
    ),
    "the_bumblezone-26.4.jar": (
        "com/telepathicgrunt/the_bumblezone/mixin/client/ClientPacketListenerMixin.class",
        "com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationHookup.class",
    ),
    "compactmachines-neoforge-7.0.89.jar": (
        "dev/compactmods/machines/room/RoomBlocks.class",
        "dev/compactmods/machines/client/machine/ClientMachinePacketHandler.class",
    ),
    "TwilightForest-Suite-26.4.jar": (
        "twilightforest/network/AreaProtectionPacket$1.class",
        "twilightforest/network/SpawnCharmPacket$1.class",
        "twilightforest/entity/SlideBlock.class",
        "twilightforest/entity/projectile/IceBomb.class",
    ),
    "Aether-Suite-26.4.jar": (
        "io/github/razordevs/deep_aether/item/gear/other/SliderEye.class",
    ),
    "ArsNouveau-Suite-26.4.jar": (
        "com/hollingsworth/arsnouveau/common/items/DominionWand.class",
        "com/hollingsworth/arsnouveau/common/block/tile/WixieCauldronTile.class",
        "com/hollingsworth/arsnouveau/common/ritual/RitualMobCapture.class",
        "com/hollingsworth/arsnouveau/api/spell/AbstractCaster.class",
    ),
    "IronsSpellbooks-Suite-26.4.jar": (
        "io/redspace/ironsspellbooks/entity/spells/fire_breath/FireBreathProjectile.class",
        "io/redspace/ironsspellbooks/render/animation/AnimationHelper.class",
        "io/redspace/ironsspellbooks/player/ClientSpellCastHelper.class",
        "net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity.class",
        "io/redspace/ironsspellbooks/effect/AbyssalShroudEffect.class",
        "io/redspace/ironsspellbooks/spells/fire/WallOfFireSpell.class",
        "io/redspace/ironsspellbooks/spells/fire/BurningDashSpell.class",
        "io/redspace/ironsspellbooks/spells/lightning/VoltStrikeSpell.class",
        "io/redspace/ironsspellbooks/spells/evocation/SummonHorseSpell.class",
        "net/acetheeldritchking/cataclysm_spellbooks/spells/ice/CursedRushSpell.class",
    ),
    "Occultism-Suite-26.4.jar": (
        "com/klikli_dev/occultism/network/MessageHandler$ClientMessageHandler.class",
        "com/klikli_dev/modonomicon/network/ClientMessageHandler.class",
        "com/klikli_dev/modonomicon/data/BookDataManager.class",
        "com/klikli_dev/occultism/common/ritual/Ritual.class",
    ),
    "Malum-Suite-26.4.jar": (
        "com/sammy/malum/common/data/attachment/SoulWardData.class",
        "com/sammy/malum/common/data/attachment/MalignantInfluenceData.class",
        "com/sammy/malum/common/data/attachment/StaffAbilityData.class",
        "com/sammy/malum/common/item/curiosities/weapons/scythe/MalumScytheItem.class",
        "team/lodestar/lodestone/client/LodestoneClientAccess.class",
    ),
    "Draconic-Suite-26.4.jar": (
        "codechicken/lib/util/ItemUtils.class",
        "com/brandon3055/brandonscore/network/ClientPacketHandler.class",
        "com/brandon3055/draconicevolution/blocks/tileentity/TileDislocatorReceptacle.class",
    ),
    "ForbiddenArcanus-Suite-26.4.jar": (
        "com/stal111/forbidden_arcanus/common/block/clibano/ClibanoMainPartBlock.class",
    ),
    "The_Undergarden-26.4-0.9.9.jar": (
        "quek/undergarden/event/UndergardenToolEvents.class",
    ),
}

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.LookupSwitchInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TableSwitchInsnNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class XhbhMagicDimsAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;

    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String MC_DESC = "L" + MC + ";";
    private static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    private static final String LOCAL_PLAYER_DESC = "L" + LOCAL_PLAYER + ";";
    private static final String ABSTRACT_CLIENT_PLAYER = "net/minecraft/client/player/AbstractClientPlayer";
    private static final String ABSTRACT_CLIENT_PLAYER_DESC = "L" + ABSTRACT_CLIENT_PLAYER + ";";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String PLAYER_DESC = "L" + PLAYER + ";";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String SERVER_PLAYER_DESC = "L" + SERVER_PLAYER + ";";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String LIVING_ENTITY_DESC = "L" + LIVING_ENTITY + ";";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ENTITY_DESC = "L" + ENTITY + ";";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String LEVEL_DESC = "L" + LEVEL + ";";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String SERVER_LEVEL_DESC = "L" + SERVER_LEVEL + ";";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String CLIENT_LEVEL_DESC = "L" + CLIENT_LEVEL + ";";
    private static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    private static final String MC_SERVER_DESC = "L" + MC_SERVER + ";";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String RESOURCE_KEY_DESC = "L" + RESOURCE_KEY + ";";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String IDENTIFIER_DESC = "L" + IDENTIFIER + ";";
    private static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_POS_DESC = "L" + BLOCK_POS + ";";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_STATE_DESC = "L" + BLOCK_STATE + ";";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String BLOCK_DESC = "L" + BLOCK + ";";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BLOCK_ENTITY_DESC = "L" + BLOCK_ENTITY + ";";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String VEC3_DESC = "L" + VEC3 + ";";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String HOLDER_DESC = "L" + HOLDER + ";";
    private static final String ATTR_INST = "net/minecraft/world/entity/ai/attributes/AttributeInstance";
    private static final String ATTR_INST_DESC = "L" + ATTR_INST + ";";
    private static final String ATTR_MOD = "net/minecraft/world/entity/ai/attributes/AttributeModifier";
    private static final String ATTR_MOD_DESC = "L" + ATTR_MOD + ";";
    private static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    private static final String PAYLOAD_CTX_DESC = "L" + PAYLOAD_CTX + ";";
    private static final String GUI = "net/minecraft/client/gui/Gui";
    private static final String GUI_DESC = "L" + GUI + ";";

    private static final String GET_BE_DESC = "(" + BLOCK_POS_DESC + ")" + BLOCK_ENTITY_DESC;
    private static final String GET_BS_DESC = "(" + BLOCK_POS_DESC + ")" + BLOCK_STATE_DESC;
    private static final String LOADED_BE_NAME = "oalgo$getLoadedBlockEntity";
    private static final String LOADED_BE_DESC = "(" + LEVEL_DESC + BLOCK_POS_DESC + ")" + BLOCK_ENTITY_DESC;
    private static final String LOADED_BS_NAME = "oalgo$getLoadedBlockState";
    private static final String LOADED_BS_DESC = "(" + LEVEL_DESC + BLOCK_POS_DESC + ")" + BLOCK_STATE_DESC;
    private static final String HANDLE_IMPL_NAME = "oalgo$handleClientImpl";

    private static final String BZ_OLD_METHOD =
        "startWaitingForNewLevel(Lnet/minecraft/client/player/LocalPlayer;"
            + "Lnet/minecraft/client/multiplayer/ClientLevel;"
            + "Lnet/minecraft/client/gui/screens/LevelLoadingScreen$Reason;)V";
    private static final String BZ_NEW_METHOD =
        "startWaitingForNewLevel(Lnet/minecraft/client/player/LocalPlayer;"
            + "Lnet/minecraft/client/multiplayer/ClientLevel;"
            + "Lnet/minecraft/client/gui/screens/LevelLoadingScreen$Reason;"
            + "Lnet/minecraft/resources/ResourceKey;"
            + "Lnet/minecraft/resources/ResourceKey;)V";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: XhbhMagicDimsAsmPatcher (--check|--apply) <classFile>...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }

        int pending = 0;
        for (int i = 1; i < args.length; i++) {
            Path path = Path.of(args[i]);
            byte[] orig = Files.readAllBytes(path);
            ClassNode cn = new ClassNode(ASM_API);
            new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

            List<String> changes = new ArrayList<>();
            patchClass(cn, changes);
            if (!changes.isEmpty()) {
                pending++;
                if (apply) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] updated = cw.toByteArray();
                    verifyClass(updated, cn.name);
                    Files.write(path, updated);
                    System.out.println("PATCHED " + cn.name + ": " + String.join("; ", changes));
                } else {
                    System.out.println("PENDING " + cn.name + ": " + String.join("; ", changes));
                }
            } else {
                verifyClass(orig, cn.name);
                System.out.println("OK " + cn.name);
            }
        }
        if (!apply && pending > 0) {
            System.exit(10);
        }
    }

    private static void patchClass(ClassNode cn, List<String> changes) {
        switch (cn.name) {
            // 1. AdAstra
            case "earth/terrarium/adastra/common/utils/ModUtils":
                patchAdAstraModUtilsLand(cn, changes);
                break;

            // 2. NaturesAura
            case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityPickupStopper":
            case "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpawnLamp":
            case "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpring":
                patchNaturesAuraNullLevel(cn, "onLoad", changes);
                patchNaturesAuraNullLevel(cn, "setRemoved", changes);
                break;
            case "de/ellpeck/naturesaura/blocks/BlockDimensionRail":
                patchNaturesAuraDimRail(cn, changes);
                break;

            // 3. The Bumblezone
            case "com/telepathicgrunt/the_bumblezone/mixin/client/ClientPacketListenerMixin":
                patchBumblezoneClientMixin(cn, changes);
                break;
            case "com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationHookup":
                patchBumblezoneTeleportOut(cn, changes);
                break;

            // 4. Compact Machines
            case "dev/compactmods/machines/room/RoomBlocks":
                patchCompactMachinesRoomBlocks(cn, changes);
                break;
            case "dev/compactmods/machines/client/machine/ClientMachinePacketHandler":
                patchCompactMachinesPreviewGuard(cn, changes);
                break;

            // 5. Twilight Forest
            case "twilightforest/network/AreaProtectionPacket$1":
                patchTfAreaProtectionPacket(cn, changes);
                break;
            case "twilightforest/network/SpawnCharmPacket$1":
                patchTfSpawnCharmPacket(cn, changes);
                break;
            case "twilightforest/entity/SlideBlock":
                patchSelfDeltaMultiplyPop(cn, "tick", "()V", 0.98D, changes);
                break;
            case "twilightforest/entity/projectile/IceBomb":
                patchSelfDeltaMultiplyPop(cn, "tick", "()V", 0.1D, changes);
                break;

            // 6. Aether (Deep Aether)
            case "io/github/razordevs/deep_aether/item/gear/other/SliderEye":
                patchSliderEyeVec3Pops(cn, changes);
                break;

            // 7. Ars Nouveau
            case "com/hollingsworth/arsnouveau/common/items/DominionWand":
                patchArsDominionWand(cn, changes);
                break;
            case "com/hollingsworth/arsnouveau/common/block/tile/WixieCauldronTile":
                patchWixieCauldronRotateCraft(cn, changes);
                break;
            case "com/hollingsworth/arsnouveau/common/ritual/RitualMobCapture":
                patchLoadedBlockState(cn, "tick", "()V", 1, changes);
                patchLoadedBlockEntity(cn, "tick", "()V", 1, changes);
                break;
            case "com/hollingsworth/arsnouveau/api/spell/AbstractCaster":
                patchArsAbstractCasterAttr(cn, changes);
                break;

            // 8. Iron's Spellbooks Suite
            case "io/redspace/ironsspellbooks/entity/spells/fire_breath/FireBreathProjectile":
                patchIronsFireBreathNullOwner(cn, changes);
                break;
            case "io/redspace/ironsspellbooks/render/animation/AnimationHelper":
                patchIronsAnimationHelper(cn, changes);
                break;
            case "io/redspace/ironsspellbooks/player/ClientSpellCastHelper":
                patchIronsClientSpellCastHelper(cn, changes);
                break;
            case "net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity":
                patchAcesDomainWeakMaps(cn, changes);
                break;
            case "io/redspace/ironsspellbooks/effect/AbyssalShroudEffect":
                patchVec3LocalPop(
                    cn, "doEffect",
                    "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/damagesource/DamageSource;)Z",
                    "yRot", "(F)" + VEC3_DESC, 4, 1, changes
                );
                break;
            case "io/redspace/ironsspellbooks/spells/fire/WallOfFireSpell":
                patchVec3LocalPop(
                    cn, "onRecastFinished",
                    "(Lnet/minecraft/server/level/ServerPlayer;"
                        + "Lio/redspace/ironsspellbooks/capabilities/magic/RecastInstance;"
                        + "Lio/redspace/ironsspellbooks/capabilities/magic/RecastResult;"
                        + "Lio/redspace/ironsspellbooks/api/spells/ICastDataSerializable;)V",
                    "add", "(" + VEC3_DESC + ")" + VEC3_DESC, 8, 1, changes
                );
                patchVec3LocalPop(
                    cn, "onRecastFinished",
                    "(Lnet/minecraft/server/level/ServerPlayer;"
                        + "Lio/redspace/ironsspellbooks/capabilities/magic/RecastInstance;"
                        + "Lio/redspace/ironsspellbooks/capabilities/magic/RecastResult;"
                        + "Lio/redspace/ironsspellbooks/api/spells/ICastDataSerializable;)V",
                    "scale", "(D)" + VEC3_DESC, 8, 1, changes
                );
                break;
            case "io/redspace/ironsspellbooks/spells/fire/BurningDashSpell":
                patchVec3LocalPop(
                    cn, "onCast",
                    "(Lnet/minecraft/world/level/Level;ILnet/minecraft/world/entity/LivingEntity;"
                        + "Lio/redspace/ironsspellbooks/api/spells/CastSource;"
                        + "Lio/redspace/ironsspellbooks/api/magic/MagicData;)V",
                    "add", "(DDD)" + VEC3_DESC, 8, 1, changes
                );
                break;
            case "io/redspace/ironsspellbooks/spells/lightning/VoltStrikeSpell":
                patchVec3LocalPop(
                    cn, "onCast",
                    "(Lnet/minecraft/world/level/Level;ILnet/minecraft/world/entity/LivingEntity;"
                        + "Lio/redspace/ironsspellbooks/api/spells/CastSource;"
                        + "Lio/redspace/ironsspellbooks/api/magic/MagicData;)V",
                    "add", "(DDD)" + VEC3_DESC, 12, 2, changes
                );
                break;
            case "io/redspace/ironsspellbooks/spells/evocation/SummonHorseSpell":
                patchVec3LocalPop(
                    cn, "onCast",
                    "(Lnet/minecraft/world/level/Level;ILnet/minecraft/world/entity/LivingEntity;"
                        + "Lio/redspace/ironsspellbooks/api/spells/CastSource;"
                        + "Lio/redspace/ironsspellbooks/api/magic/MagicData;)V",
                    "add", "(DDD)" + VEC3_DESC, 9, 1, changes
                );
                break;
            case "net/acetheeldritchking/cataclysm_spellbooks/spells/ice/CursedRushSpell":
                patchVec3LocalPop(
                    cn, "onCast",
                    "(Lnet/minecraft/world/level/Level;ILnet/minecraft/world/entity/LivingEntity;"
                        + "Lio/redspace/ironsspellbooks/api/spells/CastSource;"
                        + "Lio/redspace/ironsspellbooks/api/magic/MagicData;)V",
                    "add", "(DDD)" + VEC3_DESC, 8, 1, changes
                );
                break;

            // 9. Occultism & Modonomicon
            case "com/klikli_dev/occultism/network/MessageHandler$ClientMessageHandler":
                patchClientHandler(cn, "Lcom/klikli_dev/occultism/network/IMessage;", changes);
                break;
            case "com/klikli_dev/modonomicon/network/ClientMessageHandler":
                patchClientHandler(cn, "Lcom/klikli_dev/modonomicon/networking/Message;", changes);
                break;
            case "com/klikli_dev/modonomicon/data/BookDataManager":
                patchModonomiconBookDataManager(cn, changes);
                break;
            case "com/klikli_dev/occultism/common/ritual/Ritual":
                patchLoadedBlockEntity(
                    cn, "getSacrificialBowls",
                    "(" + LEVEL_DESC + BLOCK_POS_DESC + ")Ljava/util/List;", 1, changes
                );
                patchLoadedBlockEntity(
                    cn, "getRitualCatcher",
                    "(" + LEVEL_DESC + BLOCK_POS_DESC + ")Ljava/util/Map;", 1, changes
                );
                break;

            // 10. Malum & Lodestone
            case "com/sammy/malum/common/data/attachment/SoulWardData":
                patchMalumRecoverAttrGuard(
                    cn, "recoverSoulWard", "oalgo$recoverSoulWardImpl",
                    "com/sammy/malum/registry/common/MalumAttributes", "SOUL_WARD_CAPACITY",
                    "Lnet/neoforged/neoforge/registries/DeferredHolder;", changes
                );
                break;
            case "com/sammy/malum/common/data/attachment/MalignantInfluenceData":
                patchMalumRecoverAttrGuard(
                    cn, "recoverAegis", "oalgo$recoverAegisImpl",
                    "com/sammy/malum/registry/common/MalumAttributes", "MALIGNANT_AEGIS_CAPACITY",
                    "Lnet/neoforged/neoforge/registries/DeferredHolder;", changes
                );
                break;
            case "com/sammy/malum/common/data/attachment/StaffAbilityData":
                patchSafeAttributeValue(
                    cn, "getStaffChargeLimit", "(" + LIVING_ENTITY_DESC + ")I",
                    LIVING_ENTITY, 0.0D, 1, changes
                );
                break;
            case "com/sammy/malum/common/item/curiosities/weapons/scythe/MalumScytheItem":
                patchSafeAttributeValue(
                    cn, "getScytheDamage",
                    "(Lnet/minecraft/world/damagesource/DamageSource;" + LIVING_ENTITY_DESC + ")"
                        + "Lcom/sammy/malum/common/item/curiosities/weapons/scythe/MalumScytheItem$ScytheDamage;",
                    LIVING_ENTITY, 0.0D, 2, changes
                );
                break;
            case "team/lodestar/lodestone/client/LodestoneClientAccess":
                patchLodestoneTotemGuard(cn, changes);
                break;

            // 11. Draconic Suite (CodeChickenLib, BrandonsCore, DraconicEvolution)
            case "codechicken/lib/util/ItemUtils":
                patchCclItemUtilsEject(cn, changes);
                break;
            case "com/brandon3055/brandonscore/network/ClientPacketHandler":
                patchBrandonsCoreClientPacketHandler(cn, changes);
                break;
            case "com/brandon3055/draconicevolution/blocks/tileentity/TileDislocatorReceptacle":
                patchLoadedBlockEntity(cn, "deactivate", "()V", 1, changes);
                break;

            // 12. Forbidden & Arcanus
            case "com/stal111/forbidden_arcanus/common/block/clibano/ClibanoMainPartBlock":
                patchLoadedBlockEntity(
                    cn, "dismantle", "(" + LEVEL_DESC + BLOCK_POS_DESC + ")V", 1, changes
                );
                break;

            // 13. The Undergarden
            case "quek/undergarden/event/UndergardenToolEvents":
                patchUndergardenFroststeelAttr(cn, changes);
                break;

            default:
                throw new IllegalStateException("Unexpected class: " + cn.name);
        }
    }

    // =========================================================================
    // 1. AdAstra: ModUtils.land null-teleported guard
    // =========================================================================
    private static void patchAdAstraModUtilsLand(ClassNode cn, List<String> changes) {
        String desc = "(" + SERVER_PLAYER_DESC + SERVER_LEVEL_DESC + VEC3_DESC + ")V";
        MethodNode mn = requireMethod(cn, "land", desc);
        MethodInsnNode tpCall = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(mi.owner)
                    && "teleportToDimension".equals(mi.name)
                    && ("(" + ENTITY_DESC + SERVER_LEVEL_DESC + ")" + ENTITY_DESC).equals(mi.desc)) {
                tpCall = mi;
                break;
            }
        }
        if (tpCall == null) {
            throw new IllegalStateException("Missing teleportToDimension call in ModUtils.land");
        }
        AbstractInsnNode store = nextReal(tpCall);
        if (!(store instanceof VarInsnNode sv) || sv.getOpcode() != Opcodes.ASTORE || sv.var != 4) {
            throw new IllegalStateException("Expected ASTORE 4 after teleportToDimension in ModUtils.land");
        }
        AbstractInsnNode n1 = nextReal(store);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 4
                && n2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNONNULL
                && n3 != null && n3.getOpcode() == Opcodes.RETURN) {
            return;
        }
        LabelNode lContinue = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lContinue));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lContinue);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            5,
            new Object[] {SERVER_PLAYER, SERVER_LEVEL, VEC3, ENTITY, ENTITY},
            0,
            new Object[0]
        ));
        mn.instructions.insert(store, guard);
        changes.add("land: guard null teleportToDimension result before Lander spawn & startRiding");
    }

    // =========================================================================
    // 2. NaturesAura: null-level guards & BlockDimensionRail.getGoalCoords
    // =========================================================================
    private static void patchNaturesAuraNullLevel(ClassNode cn, String methodName, List<String> changes) {
        String helperName = "oalgo$isClientOrNull";
        String helperDesc = "(" + LEVEL_DESC + ")Z";
        MethodNode mn = requireMethod(cn, methodName, "()V");
        int raw = 0;
        int patched = 0;
        MethodInsnNode target = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && LEVEL.equals(mi.owner)
                        && "isClientSide".equals(mi.name) && "()Z".equals(mi.desc)) {
                    raw++;
                    target = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 1 && findMethod(cn, helperName, helperDesc) != null) {
            return;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected Level.isClientSide counts in " + cn.name + "." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ")"
            );
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null
            );
            LabelNode lTrue = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lTrue);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {LEVEL}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        mn.instructions.set(
            target,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false)
        );
        changes.add(methodName + ": guard null this.level before isClientSide()");
    }

    private static void patchNaturesAuraDimRail(ClassNode cn, List<String> changes) {
        String desc = "(" + LEVEL_DESC + BLOCK_POS_DESC + ")" + BLOCK_POS_DESC;
        String helperName = "oalgo$getGoalLevel";
        String helperDesc = "(" + LEVEL_DESC + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC;
        MethodNode mn = requireMethod(cn, "getGoalCoords", desc);

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        if (hasHelper && callsMethod(mn, cn.name, helperName, helperDesc)) {
            return;
        }

        MethodInsnNode getServerCall = null;
        MethodInsnNode getLevelCall = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && LEVEL.equals(mi.owner)
                        && "getServer".equals(mi.name) && ("()" + MC_SERVER_DESC).equals(mi.desc)) {
                    getServerCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && MC_SERVER.equals(mi.owner)
                        && "getLevel".equals(mi.name)
                        && ("(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC).equals(mi.desc)) {
                    getLevelCall = mi;
                }
            }
        }
        if (getServerCall == null || getLevelCall == null) {
            throw new IllegalStateException("Missing getServer/getLevel in BlockDimensionRail.getGoalCoords");
        }
        AbstractInsnNode store = nextReal(getLevelCall);
        if (!(store instanceof VarInsnNode sv) || sv.getOpcode() != Opcodes.ASTORE || sv.var != 3) {
            throw new IllegalStateException("Expected ASTORE 3 after getLevel in BlockDimensionRail.getGoalCoords");
        }

        if (!hasHelper) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null
            );
            LabelNode lNull = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getServer", "()" + MC_SERVER_DESC, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MC_SERVER, "getLevel",
                "(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC, false
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {LEVEL, RESOURCE_KEY}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        mn.instructions.remove(getServerCall);
        mn.instructions.set(
            getLevelCall,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false)
        );
        LabelNode lHasLevel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lHasLevel);
        guard.add(new FrameNode(
            Opcodes.F_NEW,
            4,
            new Object[] {cn.name, LEVEL, BLOCK_POS, SERVER_LEVEL},
            0,
            new Object[0]
        ));
        mn.instructions.insert(store, guard);
        changes.add("getGoalCoords: guard null MinecraftServer and null ServerLevel");
    }

    // =========================================================================
    // 3. The Bumblezone: ClientPacketListenerMixin + EntityTeleportationHookup
    // =========================================================================
    @SuppressWarnings("unchecked")
    private static void patchBumblezoneClientMixin(ClassNode cn, List<String> changes) {
        String screenType = "net/minecraft/client/gui/screens/Screen";
        String ifaceType = "com/telepathicgrunt/the_bumblezone/client/screens/LevelLoadingScreenInterface";
        String desc = "(L" + screenType + ";" + CLIENT_LEVEL_DESC + ")L" + screenType + ";";
        MethodNode mn = requireMethod(cn, "bumblezone$setLevelLoadScreenNewLevel", desc);

        boolean annUpdated = false;
        boolean annFound = false;
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/injection/ModifyArg;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i + 1 < an.values.size(); i += 2) {
                        if ("method".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> rawList) {
                            annFound = true;
                            List<Object> list = (List<Object>) rawList;
                            for (int j = 0; j < list.size(); j++) {
                                Object val = list.get(j);
                                if (BZ_OLD_METHOD.equals(val)) {
                                    list.set(j, BZ_NEW_METHOD);
                                    annUpdated = true;
                                } else if (!BZ_NEW_METHOD.equals(val)) {
                                    throw new IllegalStateException("Unexpected ModifyArg method target: " + val);
                                }
                            }
                        }
                    }
                }
            }
        }
        if (!annFound) {
            throw new IllegalStateException("Missing @ModifyArg(method=...) on " + cn.name);
        }
        if (annUpdated) {
            changes.add("@ModifyArg method retargeted to NeoForge 26.4 5-arg startWaitingForNewLevel");
        }

        boolean hasInstanceof = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && ifaceType.equals(ti.desc)) {
                hasInstanceof = true;
                break;
            }
        }
        if (!hasInstanceof) {
            LabelNode lStart = new LabelNode();
            LabelNode lRet = new LabelNode();
            LabelNode lEnd = new LabelNode();
            InsnList il = new InsnList();
            il.add(lStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ifaceType));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ifaceType));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "dimension", "()" + RESOURCE_KEY_DESC, false
            ));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, ifaceType, "theBumblezone$setNewLevel",
                "(" + RESOURCE_KEY_DESC + ")V", true
            ));
            il.add(lRet);
            il.add(new FrameNode(
                Opcodes.F_NEW, 3, new Object[] {cn.name, screenType, CLIENT_LEVEL}, 0, new Object[0]
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEnd);
            mn.instructions = il;
            if (mn.localVariables != null) {
                for (LocalVariableNode lv : mn.localVariables) {
                    lv.start = lStart;
                    lv.end = lEnd;
                }
            }
            changes.add("bumblezone$setLevelLoadScreenNewLevel: guard instanceof LevelLoadingScreenInterface & non-null level");
        }
    }

    private static void patchBumblezoneTeleportOut(ClassNode cn, List<String> changes) {
        String desc = "(" + LIVING_ENTITY_DESC + ")V";
        MethodNode mn = requireMethod(cn, "teleportOutOfBz", desc);
        String safeGetName = "oalgo$safeGetLevel";
        String safeGetDesc = "(" + MC_SERVER_DESC + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC;
        String fallbackName = "oalgo$resolveDefaultLevel";
        String fallbackDesc = "(" + MC_SERVER_DESC + ")" + SERVER_LEVEL_DESC;
        String queueName = "oalgo$queueTeleportIfPresent";
        String queueDesc = "(" + ENTITY_DESC + SERVER_LEVEL_DESC + ")V";

        if (findMethod(cn, safeGetName, safeGetDesc) != null
                && findMethod(cn, fallbackName, fallbackDesc) != null
                && findMethod(cn, queueName, queueDesc) != null
                && callsMethod(mn, cn.name, safeGetName, safeGetDesc)
                && callsMethod(mn, cn.name, fallbackName, fallbackDesc)
                && callsMethod(mn, cn.name, queueName, queueDesc)) {
            return;
        }

        // Locate the 2 MinecraftServer.getLevel calls and the BzWorldSavedData.queueEntityToTeleport call
        List<MethodInsnNode> getLevelCalls = new ArrayList<>();
        MethodInsnNode queueCall = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && MC_SERVER.equals(mi.owner)
                        && "getLevel".equals(mi.name)
                        && ("(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC).equals(mi.desc)) {
                    getLevelCalls.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "com/telepathicgrunt/the_bumblezone/entities/teleportation/BzWorldSavedData".equals(mi.owner)
                        && "queueEntityToTeleport".equals(mi.name)
                        && ("(" + ENTITY_DESC + RESOURCE_KEY_DESC + ")V").equals(mi.desc)) {
                    queueCall = mi;
                }
            }
        }
        if (getLevelCalls.size() != 2 || queueCall == null) {
            throw new IllegalStateException(
                "Unexpected structure in EntityTeleportationHookup.teleportOutOfBz (getLevel="
                    + getLevelCalls.size() + ", queue=" + (queueCall != null) + ")"
            );
        }

        // 1. Replace first getLevel with safeGetLevel
        MethodInsnNode firstGet = getLevelCalls.get(0);
        mn.instructions.set(
            firstGet,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, safeGetName, safeGetDesc, false)
        );

        // 2. Replace fallback sequence (getstatic DIMENSION, getstatic defaultDimension, tryParse, create, getLevel)
        //    leaving the preceding ALOAD 1 intact as jump target / argument to oalgo$resolveDefaultLevel(server)
        MethodInsnNode secondGet = getLevelCalls.get(1);
        AbstractInsnNode createCall = prevReal(secondGet);
        AbstractInsnNode tryParseCall = prevReal(createCall);
        AbstractInsnNode defDimField = prevReal(tryParseCall);
        AbstractInsnNode regDimField = prevReal(defDimField);
        if (!(createCall instanceof MethodInsnNode mCreate) || !"create".equals(mCreate.name)
                || !(tryParseCall instanceof MethodInsnNode mParse) || !"tryParse".equals(mParse.name)
                || !(defDimField instanceof FieldInsnNode fDef) || !"defaultDimension".equals(fDef.name)
                || !(regDimField instanceof FieldInsnNode fReg) || !"DIMENSION".equals(fReg.name)) {
            throw new IllegalStateException("Unexpected fallback sequence in teleportOutOfBz");
        }
        mn.instructions.remove(regDimField);
        mn.instructions.remove(defDimField);
        mn.instructions.remove(tryParseCall);
        mn.instructions.remove(createCall);
        mn.instructions.set(
            secondGet,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, fallbackName, fallbackDesc, false)
        );

        // 3. Replace ServerLevel.dimension() + BzWorldSavedData.queueEntityToTeleport(Entity, ResourceKey)
        //    with oalgo$queueTeleportIfPresent(Entity, ServerLevel)
        AbstractInsnNode dimCall = prevReal(queueCall);
        if (!(dimCall instanceof MethodInsnNode mDim)
                || !SERVER_LEVEL.equals(mDim.owner)
                || !"dimension".equals(mDim.name)) {
            throw new IllegalStateException("Expected ServerLevel.dimension() before queueEntityToTeleport");
        }
        mn.instructions.remove(dimCall);
        mn.instructions.set(
            queueCall,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, queueName, queueDesc, false)
        );

        // Add helper 1: oalgo$safeGetLevel
        if (findMethod(cn, safeGetName, safeGetDesc) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                safeGetName, safeGetDesc, null, null
            );
            LabelNode lNull = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MC_SERVER, "getLevel",
                "(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC, false
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {MC_SERVER, RESOURCE_KEY}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Add helper 2: oalgo$resolveDefaultLevel
        if (findMethod(cn, fallbackName, fallbackDesc) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                fallbackName, fallbackDesc, null, null
            );
            LabelNode lNullServer = new LabelNode();
            LabelNode lOverworld = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNullServer));
            il.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "com/telepathicgrunt/the_bumblezone/configs/BzDimensionConfigs",
                "defaultDimension", "Ljava/lang/String;"
            ));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOverworld));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse",
                "(Ljava/lang/String;)" + IDENTIFIER_DESC, false
            ));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOverworld));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "DIMENSION", RESOURCE_KEY_DESC));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, RESOURCE_KEY, "create",
                "(" + RESOURCE_KEY_DESC + IDENTIFIER_DESC + ")" + RESOURCE_KEY_DESC, false
            ));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MC_SERVER, "getLevel",
                "(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC, false
            ));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOverworld));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lOverworld);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {MC_SERVER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MC_SERVER, "overworld", "()" + SERVER_LEVEL_DESC, false
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNullServer);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {MC_SERVER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Add helper 3: oalgo$queueTeleportIfPresent
        if (findMethod(cn, queueName, queueDesc) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                queueName, queueDesc, null, null
            );
            LabelNode lSkip = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "dimension", "()" + RESOURCE_KEY_DESC, false
            ));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "com/telepathicgrunt/the_bumblezone/entities/teleportation/BzWorldSavedData",
                "queueEntityToTeleport", "(" + ENTITY_DESC + RESOURCE_KEY_DESC + ")V", false
            ));
            il.add(lSkip);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {ENTITY, SERVER_LEVEL}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        changes.add("teleportOutOfBz: guard null server, invalid defaultDimension, and null targetLevel");
    }

    // =========================================================================
    // 4. Compact Machines: RoomBlocks + ClientMachinePacketHandler
    // =========================================================================
    private static void patchCompactMachinesRoomBlocks(ClassNode cn, List<String> changes) {
        String roomInst = "dev/compactmods/machines/api/room/RoomInstance";
        String future = "java/util/concurrent/CompletableFuture";
        String structTpl = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
        String compactDim = "dev/compactmods/machines/api/dimension/CompactDimension";
        String desc = "(" + MC_SERVER_DESC + "L" + roomInst + ";)L" + future + ";";
        String implName = "oalgo$getInternalBlocksImpl";

        MethodNode orig = requireMethod(cn, "getInternalBlocks", desc);
        if (findMethod(cn, implName, desc) != null) {
            if (!callsMethod(orig, cn.name, implName, desc)) {
                throw new IllegalStateException("RoomBlocks.getInternalBlocks partially patched");
            }
            return;
        }
        String origSig = orig.signature;
        List<String> origEx = orig.exceptions == null ? null : new ArrayList<>(orig.exceptions);
        int wrapperAccess = orig.access;

        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode wrapper = new MethodNode(
            wrapperAccess, "getInternalBlocks", desc, origSig,
            origEx == null ? null : origEx.toArray(new String[0])
        );
        LabelNode lEmpty = new LabelNode();
        InsnList il = wrapper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, compactDim, "LEVEL_KEY", RESOURCE_KEY_DESC));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, MC_SERVER, "getLevel",
            "(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC, false
        ));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEmpty);
        il.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {MC_SERVER, roomInst}, 0, new Object[0]
        ));
        il.add(new TypeInsnNode(Opcodes.NEW, structTpl));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, structTpl, "<init>", "()V", false));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, future, "completedFuture",
            "(Ljava/lang/Object;)L" + future + ";", false
        ));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrapper);
        changes.add("getInternalBlocks: guard null server or CompactDimension ServerLevel");
    }

    private static void patchCompactMachinesPreviewGuard(ClassNode cn, List<String> changes) {
        String pkt = "dev/compactmods/machines/network/machine/OpenMachinePreviewScreenPacket";
        String desc = "(L" + pkt + ";)V";
        String implName = "oalgo$openRoomPreviewScreenImpl";
        MethodNode orig = requireMethod(cn, "openRoomPreviewScreen", desc);
        if (findMethod(cn, implName, desc) != null) {
            if (!callsMethod(orig, cn.name, implName, desc)) {
                throw new IllegalStateException("ClientMachinePacketHandler.openRoomPreviewScreen partially patched");
            }
            return;
        }
        int wrapperAccess = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode wrapper = new MethodNode(wrapperAccess, "openRoomPreviewScreen", desc, null, null);
        LabelNode lNull = new LabelNode();
        InsnList il = wrapper.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", GUI_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {pkt, MC}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrapper);
        changes.add("openRoomPreviewScreen: guard mc/level/gui null");
    }

    // =========================================================================
    // 5. Twilight Forest: AreaProtectionPacket$1, SpawnCharmPacket$1, SlideBlock, IceBomb
    // =========================================================================
    private static void patchTfAreaProtectionPacket(ClassNode cn, List<String> changes) {
        String implName = "oalgo$runImpl";
        MethodNode orig = requireMethod(cn, "run", "()V");
        if (findMethod(cn, implName, "()V") != null) {
            if (!callsMethod(orig, cn.name, implName, "()V")) {
                throw new IllegalStateException(cn.name + ".run partially patched");
            }
            return;
        }
        int wrapperAccess = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode wrapper = new MethodNode(wrapperAccess, "run", "()V", null, null);
        LabelNode lRet = new LabelNode();
        LabelNode lExec = new LabelNode();
        InsnList il = wrapper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "val$ctx", PAYLOAD_CTX_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()" + PLAYER_DESC, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()" + LEVEL_DESC, false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CLIENT_LEVEL));
        il.add(new JumpInsnNode(Opcodes.IFNE, lExec));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(lExec);
        il.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {cn.name, PAYLOAD_CTX, PLAYER}, 0, new Object[0]
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, "()V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrapper);
        changes.add("run: guard null ctx/player/ClientLevel via " + implName);
    }

    private static void patchTfSpawnCharmPacket(ClassNode cn, List<String> changes) {
        String implName = "oalgo$runImpl";
        MethodNode orig = requireMethod(cn, "run", "()V");
        if (findMethod(cn, implName, "()V") != null) {
            if (!callsMethod(orig, cn.name, implName, "()V")) {
                throw new IllegalStateException(cn.name + ".run partially patched");
            }
            return;
        }
        int wrapperAccess = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode wrapper = new MethodNode(wrapperAccess, "run", "()V", null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrapper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "val$ctx", PAYLOAD_CTX_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()" + PLAYER_DESC, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()" + LEVEL_DESC, false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CLIENT_LEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", LOCAL_PLAYER_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, "()V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] {cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrapper);
        changes.add("run: guard null ctx/player/ClientLevel/mc.player via " + implName);
    }

    private static void patchSelfDeltaMultiplyPop(
            ClassNode cn, String methodName, String methodDesc, double expectedFactor, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int raw = 0;
        int patched = 0;
        MethodInsnNode targetGetDelta = null;
        AbstractInsnNode targetPop = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && VEC3.equals(mi.owner)
                    && "multiply".equals(mi.name)
                    && ("(DDD)" + VEC3_DESC).equals(mi.desc)) {
                AbstractInsnNode c3 = prevReal(mi);
                AbstractInsnNode c2 = prevReal(c3);
                AbstractInsnNode c1 = prevReal(c2);
                AbstractInsnNode gd = prevReal(c1);
                if (isDoubleConst(c1, expectedFactor)
                        && isDoubleConst(c2, expectedFactor)
                        && isDoubleConst(c3, expectedFactor)
                        && gd instanceof MethodInsnNode mgd
                        && mgd.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "getDeltaMovement".equals(mgd.name)
                        && ("()" + VEC3_DESC).equals(mgd.desc)) {
                    AbstractInsnNode beforeGd = prevReal(gd);
                    AbstractInsnNode afterMi = nextReal(mi);
                    if (beforeGd instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                            && afterMi != null && afterMi.getOpcode() == Opcodes.POP
                            && !hasControlTargetBetween(mn, beforeGd, afterMi)) {
                        raw++;
                        targetGetDelta = mgd;
                        targetPop = afterMi;
                    } else if (beforeGd != null && beforeGd.getOpcode() == Opcodes.DUP
                            && afterMi instanceof MethodInsnNode mSet
                            && mSet.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "setDeltaMovement".equals(mSet.name)
                            && ("(" + VEC3_DESC + ")V").equals(mSet.desc)) {
                        patched++;
                    }
                }
            }
        }
        if (raw == 0 && patched == 1) {
            return;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected getDeltaMovement().multiply(" + expectedFactor + ") pattern in "
                    + cn.name + "." + methodName + " (raw=" + raw + ", patched=" + patched + ")"
            );
        }
        mn.instructions.insertBefore(targetGetDelta, new InsnNode(Opcodes.DUP));
        mn.instructions.set(
            targetPop,
            new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setDeltaMovement", "(" + VEC3_DESC + ")V", false)
        );
        changes.add(methodName + ": apply discarded getDeltaMovement().multiply(" + expectedFactor + ") via setDeltaMovement");
    }

    // =========================================================================
    // 6. Aether (Deep Aether): SliderEye.HandleServer 2x discarded Vec3 ops
    // =========================================================================
    private static void patchSliderEyeVec3Pops(ClassNode cn, List<String> changes) {
        String desc = "(" + PLAYER_DESC + "Lnet/minecraft/world/item/ItemStack;" + SERVER_LEVEL_DESC + ")V";
        patchVec3LocalPop(cn, "HandleServer", desc, "multiply", "(DDD)" + VEC3_DESC, 10, 1, changes);
        patchVec3LocalPop(cn, "HandleServer", desc, "add", "(DDD)" + VEC3_DESC, 10, 1, changes);
    }

    // =========================================================================
    // 7. Ars Nouveau: DominionWand, WixieCauldronTile, RitualMobCapture, AbstractCaster
    // =========================================================================
    private static void patchArsDominionWand(ClassNode cn, List<String> changes) {
        String helperName = "oalgo$getLevelOrFallback";
        String helperDesc = "(" + MC_SERVER_DESC + RESOURCE_KEY_DESC + LEVEL_DESC + ")" + LEVEL_DESC;
        String useOnCtx = "net/minecraft/world/item/context/UseOnContext";
        String useOnDesc = "(L" + useOnCtx + ";)Lnet/minecraft/world/InteractionResult;";
        String getWandDesc = "(L" + useOnCtx + ";" + BLOCK_POS_DESC + "Lnet/minecraft/core/Direction;)"
            + "Lcom/hollingsworth/arsnouveau/api/item/IWandable;";
        String interactDesc = "(Lnet/minecraft/world/item/ItemStack;" + PLAYER_DESC + LIVING_ENTITY_DESC
            + "Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;";

        boolean patchedAny = false;
        patchedAny |= patchDominionWandMethod(cn, "useOn", useOnDesc, true, useOnCtx, helperName, helperDesc);
        patchedAny |= patchDominionWandMethod(cn, "getWandableBlock", getWandDesc, true, useOnCtx, helperName, helperDesc);
        patchedAny |= patchDominionWandMethod(cn, "interactLivingEntity", interactDesc, false, null, helperName, helperDesc);

        if (patchedAny) {
            if (findMethod(cn, helperName, helperDesc) == null) {
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    helperName, helperDesc, null, null
                );
                LabelNode lFallback = new LabelNode();
                InsnList il = h.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, MC_SERVER, "getLevel",
                    "(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC, false
                ));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lFallback);
                il.add(new FrameNode(
                    Opcodes.F_NEW, 3, new Object[] {MC_SERVER, RESOURCE_KEY, LEVEL}, 0, new Object[0]
                ));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
            }
            changes.add("DominionWand: guard null server.getLevel(storedDim) with fallback level");
        }
    }

    private static boolean patchDominionWandMethod(
            ClassNode cn, String methodName, String methodDesc, boolean useOnFallback,
            String useOnCtx, String helperName, String helperDesc) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int raw = 0;
        int patched = 0;
        MethodInsnNode target = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && MC_SERVER.equals(mi.owner)
                        && "getLevel".equals(mi.name)
                        && ("(" + RESOURCE_KEY_DESC + ")" + SERVER_LEVEL_DESC).equals(mi.desc)) {
                    raw++;
                    target = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 1) {
            return false;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected server.getLevel count in DominionWand." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ")"
            );
        }
        if (useOnFallback) {
            mn.instructions.insertBefore(target, new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.insertBefore(
                target,
                new MethodInsnNode(Opcodes.INVOKEVIRTUAL, useOnCtx, "getLevel", "()" + LEVEL_DESC, false)
            );
        } else {
            mn.instructions.insertBefore(target, new VarInsnNode(Opcodes.ALOAD, 7));
        }
        mn.instructions.set(
            target,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false)
        );
        return true;
    }

    private static void patchWixieCauldronRotateCraft(ClassNode cn, List<String> changes) {
        MethodNode mn = requireMethod(cn, "rotateCraft", "()V");
        List<MethodInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && LEVEL.equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)
                    && GET_BE_DESC.equals(mi.desc)) {
                targets.add(mi);
            }
        }
        if (targets.size() != 1) {
            throw new IllegalStateException(
                "Unexpected Level.getBlockEntity count in " + cn.name + ".rotateCraft: " + targets.size()
            );
        }
        MethodInsnNode getBe = targets.get(0);
        AbstractInsnNode p1 = prevReal(getBe);
        AbstractInsnNode p2 = prevReal(p1);
        AbstractInsnNode p3 = prevReal(p2);
        if (!(p1 instanceof VarInsnNode posLoad) || posLoad.getOpcode() != Opcodes.ALOAD
                || !(p2 instanceof FieldInsnNode levelGet) || levelGet.getOpcode() != Opcodes.GETFIELD
                || !"level".equals(levelGet.name) || !LEVEL_DESC.equals(levelGet.desc)
                || !(p3 instanceof VarInsnNode thisLoad) || thisLoad.getOpcode() != Opcodes.ALOAD
                || thisLoad.var != 0) {
            throw new IllegalStateException(
                "Unexpected bytecode sequence before Level.getBlockEntity in " + cn.name + ".rotateCraft"
            );
        }

        // Locate the loop-continue label targeted by `if (be instanceof ArcanePedestalTile)` failure.
        LabelNode continueLabel = null;
        AbstractInsnNode cur = nextReal(getBe);
        for (int steps = 0; cur != null && steps < 12; steps++, cur = nextReal(cur)) {
            if (cur instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && "com/hollingsworth/arsnouveau/common/block/tile/ArcanePedestalTile".equals(ti.desc)) {
                AbstractInsnNode branch = nextReal(ti);
                if (branch instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    continueLabel = ji.label;
                }
                break;
            }
        }
        if (continueLabel == null) {
            throw new IllegalStateException(
                "Could not locate loop-continue label in " + cn.name + ".rotateCraft"
            );
        }

        // Idempotency check: pre-call `if (this.level == null || !this.level.isLoaded(pos)) continue;`
        AbstractInsnNode g1 = prevReal(thisLoad);
        AbstractInsnNode g2 = prevReal(g1);
        if (g1 instanceof JumpInsnNode jEq && jEq.getOpcode() == Opcodes.IFEQ && jEq.label == continueLabel
                && g2 instanceof MethodInsnNode mLoaded && mLoaded.getOpcode() == Opcodes.INVOKEVIRTUAL
                && LEVEL.equals(mLoaded.owner) && "isLoaded".equals(mLoaded.name)
                && ("(" + BLOCK_POS_DESC + ")Z").equals(mLoaded.desc)) {
            return;
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, levelGet.owner, levelGet.name, levelGet.desc));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, continueLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, levelGet.owner, levelGet.name, levelGet.desc));
        guard.add(new VarInsnNode(Opcodes.ALOAD, posLoad.var));
        guard.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BLOCK_POS_DESC + ")Z", false
        ));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, continueLabel));
        mn.instructions.insertBefore(thisLoad, guard);
        changes.add("rotateCraft: guard Level.getBlockEntity with pre-call isLoaded continue");
    }

    private static void patchArsAbstractCasterAttr(ClassNode cn, List<String> changes) {
        String desc = "(" + LEVEL_DESC + LIVING_ENTITY_DESC
            + "Lnet/minecraft/world/InteractionHand;Lnet/minecraft/network/chat/Component;"
            + "Lcom/hollingsworth/arsnouveau/api/spell/Spell;)Lnet/minecraft/world/InteractionResult;";
        patchSafeAttributeValue(cn, "castSpell", desc, PLAYER, 4.5D, 1, changes);
    }

    // =========================================================================
    // 8. Iron's Spellbooks Suite
    // =========================================================================
    private static void patchIronsFireBreathNullOwner(ClassNode cn, List<String> changes) {
        MethodNode mn = requireMethod(cn, "tick", "()V");
        MethodInsnNode boolVal = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/Boolean".equals(mi.owner)
                    && "booleanValue".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                boolVal = mi;
                break;
            }
        }
        if (boolVal == null) {
            throw new IllegalStateException("Missing SPELL_GREIFING check in FireBreathProjectile.tick");
        }
        AbstractInsnNode ifeq = nextReal(boolVal);
        if (!(ifeq instanceof JumpInsnNode ji) || ji.getOpcode() != Opcodes.IFEQ) {
            throw new IllegalStateException("Expected IFEQ after booleanValue() in FireBreathProjectile.tick");
        }
        LabelNode skipTarget = ji.label;
        AbstractInsnNode n1 = nextReal(ji);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 0
                && n2 instanceof MethodInsnNode m2 && "getOwner".equals(m2.name)
                && n3 instanceof JumpInsnNode j3 && j3.getOpcode() == Opcodes.IFNULL && j3.label == skipTarget) {
            return;
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getOwner", "()" + ENTITY_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, skipTarget));
        mn.instructions.insert(ji, guard);
        changes.add("tick: guard null getOwner() before griefing raycast loop");
    }

    private static void patchIronsAnimationHelper(ClassNode cn, List<String> changes) {
        // 1. cancelPlayerAnimation(AbstractClientPlayer)V -> null guard
        String cancelDesc = "(" + ABSTRACT_CLIENT_PLAYER_DESC + ")V";
        String cancelImpl = "oalgo$cancelPlayerAnimationImpl";
        MethodNode mCancel = requireMethod(cn, "cancelPlayerAnimation", cancelDesc);
        if (findMethod(cn, cancelImpl, cancelDesc) == null) {
            int acc = mCancel.access;
            mCancel.name = cancelImpl;
            mCancel.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
            mCancel.signature = null;

            MethodNode w = new MethodNode(acc, "cancelPlayerAnimation", cancelDesc, null, null);
            LabelNode lNull = new LabelNode();
            InsnList il = w.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, cancelImpl, cancelDesc, false));
            il.add(lNull);
            il.add(new FrameNode(
                Opcodes.F_NEW, 1, new Object[] {ABSTRACT_CLIENT_PLAYER}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(w);
            changes.add("cancelPlayerAnimation: guard null player");
        } else if (!callsMethod(mCancel, cn.name, cancelImpl, cancelDesc)) {
            throw new IllegalStateException("AnimationHelper.cancelPlayerAnimation partially patched");
        }

        // 2. animatePlayerStart(Player, Identifier)V -> instanceof AbstractClientPlayer guard
        String startDesc = "(" + PLAYER_DESC + IDENTIFIER_DESC + ")V";
        String startImpl = "oalgo$animatePlayerStartImpl";
        MethodNode mStart = requireMethod(cn, "animatePlayerStart", startDesc);
        if (findMethod(cn, startImpl, startDesc) == null) {
            int acc = mStart.access;
            mStart.name = startImpl;
            mStart.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
            mStart.signature = null;

            MethodNode w = new MethodNode(acc, "animatePlayerStart", startDesc, null, null);
            LabelNode lSkip = new LabelNode();
            InsnList il = w.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ABSTRACT_CLIENT_PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, startImpl, startDesc, false));
            il.add(lSkip);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {PLAYER, IDENTIFIER}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(w);
            changes.add("animatePlayerStart: guard null / non-AbstractClientPlayer");
        } else if (!callsMethod(mStart, cn.name, startImpl, startDesc)) {
            throw new IllegalStateException("AnimationHelper.animatePlayerStart partially patched");
        }
    }

    private static void patchIronsClientSpellCastHelper(ClassNode cn, List<String> changes) {
        // 1. handleCastErrorMessage(CastErrorPacket)V -> guard mc/player/gui null
        wrapStaticMcPlayerGuard(
            cn, "handleCastErrorMessage",
            "(Lio/redspace/ironsspellbooks/network/casting/CastErrorPacket;)V",
            "oalgo$handleCastErrorMessageImpl", true, false, changes
        );
        // 2. handleClientboundOakskinParticles(Vec3)V -> guard mc/player/level null
        wrapStaticMcPlayerGuard(
            cn, "handleClientboundOakskinParticles",
            "(" + VEC3_DESC + ")V",
            "oalgo$handleClientboundOakskinParticlesImpl", false, true, changes
        );
        // 3. handleClientboundOnClientCast(String, int, CastSource, ICastData)V -> guard mc/player/level null
        wrapStaticMcPlayerGuard(
            cn, "handleClientboundOnClientCast",
            "(Ljava/lang/String;ILio/redspace/ironsspellbooks/api/spells/CastSource;"
                + "Lio/redspace/ironsspellbooks/api/spells/ICastData;)V",
            "oalgo$handleClientboundOnClientCastImpl", false, true, changes
        );

        // 4. handleClientBoundOnCastStarted(UUID, String, int)V -> guard mc/player/level AND getPlayerByUUID != null
        String startedDesc = "(Ljava/util/UUID;Ljava/lang/String;I)V";
        String startedImpl = "oalgo$handleClientBoundOnCastStartedImpl";
        MethodNode mStart = requireMethod(cn, "handleClientBoundOnCastStarted", startedDesc);
        if (findMethod(cn, startedImpl, startedDesc) == null) {
            int acc = mStart.access;
            mStart.name = startedImpl;
            mStart.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
            mStart.signature = null;

            MethodNode w = new MethodNode(acc, "handleClientBoundOnCastStarted", startedDesc, null, null);
            LabelNode lRet = new LabelNode();
            InsnList il = w.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", LOCAL_PLAYER_DESC));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", LOCAL_PLAYER_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOCAL_PLAYER, "level", "()" + LEVEL_DESC, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, LEVEL, "getPlayerByUUID", "(Ljava/util/UUID;)" + PLAYER_DESC, false
            ));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, startedImpl, startedDesc, false));
            il.add(lRet);
            il.add(new FrameNode(
                Opcodes.F_NEW, 4,
                new Object[] {"java/util/UUID", "java/lang/String", Opcodes.INTEGER, MC},
                0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(w);
            changes.add("handleClientBoundOnCastStarted: guard mc/player/level and getPlayerByUUID null");
        } else if (!callsMethod(mStart, cn.name, startedImpl, startedDesc)) {
            throw new IllegalStateException("ClientSpellCastHelper.handleClientBoundOnCastStarted partially patched");
        }

        // 5. handleClientBoundOnCastFinished(UUID, String, boolean)V -> guard mc/player/level (still resetting cast state)
        String finDesc = "(Ljava/util/UUID;Ljava/lang/String;Z)V";
        String finImpl = "oalgo$handleClientBoundOnCastFinishedImpl";
        MethodNode mFin = requireMethod(cn, "handleClientBoundOnCastFinished", finDesc);
        if (findMethod(cn, finImpl, finDesc) == null) {
            int acc = mFin.access;
            mFin.name = finImpl;
            mFin.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
            mFin.signature = null;

            MethodNode w = new MethodNode(acc, "handleClientBoundOnCastFinished", finDesc, null, null);
            LabelNode lResetAndRet = new LabelNode();
            InsnList il = w.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lResetAndRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", LOCAL_PLAYER_DESC));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lResetAndRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lResetAndRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, finImpl, finDesc, false));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lResetAndRet);
            il.add(new FrameNode(
                Opcodes.F_NEW, 4,
                new Object[] {"java/util/UUID", "java/lang/String", Opcodes.INTEGER, MC},
                0, new Object[0]
            ));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "io/redspace/ironsspellbooks/player/ClientMagicData",
                "resetClientCastState", "(Ljava/util/UUID;)V", false
            ));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(w);
            changes.add("handleClientBoundOnCastFinished: guard mc/player/level null while preserving resetClientCastState");
        } else if (!callsMethod(mFin, cn.name, finImpl, finDesc)) {
            throw new IllegalStateException("ClientSpellCastHelper.handleClientBoundOnCastFinished partially patched");
        }
    }

    private static void wrapStaticMcPlayerGuard(
            ClassNode cn, String methodName, String desc, String implName,
            boolean checkGui, boolean checkLevel, List<String> changes) {
        MethodNode orig = requireMethod(cn, methodName, desc);
        if (findMethod(cn, implName, desc) != null) {
            if (!callsMethod(orig, cn.name, implName, desc)) {
                throw new IllegalStateException(cn.name + "." + methodName + " partially patched");
            }
            return;
        }
        int acc = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        Type[] argTypes = Type.getArgumentTypes(desc);
        int mcSlot = 0;
        List<Object> frameLocals = new ArrayList<>();
        for (Type t : argTypes) {
            frameLocals.add(asmFrameType(t));
            mcSlot += t.getSize();
        }
        frameLocals.add(MC);

        MethodNode w = new MethodNode(acc, methodName, desc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = w.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, mcSlot));
        il.add(new VarInsnNode(Opcodes.ALOAD, mcSlot));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, mcSlot));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", LOCAL_PLAYER_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        if (checkLevel) {
            il.add(new VarInsnNode(Opcodes.ALOAD, mcSlot));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        }
        if (checkGui) {
            il.add(new VarInsnNode(Opcodes.ALOAD, mcSlot));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", GUI_DESC));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        }
        int slot = 0;
        for (Type t : argTypes) {
            il.add(new VarInsnNode(t.getOpcode(Opcodes.ILOAD), slot));
            slot += t.getSize();
        }
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, desc, false));
        il.add(lRet);
        il.add(new FrameNode(
            Opcodes.F_NEW, frameLocals.size(), frameLocals.toArray(), 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        changes.add(methodName + ": guard mc/player" + (checkLevel ? "/level" : "") + (checkGui ? "/gui" : "") + " null");
    }

    private static void patchAcesDomainWeakMaps(ClassNode cn, List<String> changes) {
        MethodNode mn = requireMethod(cn, "<clinit>", "()V");
        int raw = 0;
        int patched = 0;
        List<AbstractInsnNode[]> rawSites = new ArrayList<>();

        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && cn.name.equals(fi.owner)
                    && ("clashingWithMap".equals(fi.name) || "ownerMap".equals(fi.name))) {
                AbstractInsnNode p1 = prevReal(fi);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                if (p1 instanceof MethodInsnNode init
                        && init.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/HashMap".equals(init.owner)
                        && "<init>".equals(init.name)
                        && "()V".equals(init.desc)
                        && p2 != null && p2.getOpcode() == Opcodes.DUP
                        && p3 instanceof TypeInsnNode nw
                        && nw.getOpcode() == Opcodes.NEW
                        && "java/util/HashMap".equals(nw.desc)) {
                    raw++;
                    rawSites.add(new AbstractInsnNode[] {nw, init});
                } else if (p1 instanceof MethodInsnNode syncCall
                        && syncCall.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/util/Collections".equals(syncCall.owner)
                        && "synchronizedMap".equals(syncCall.name)
                        && p2 instanceof MethodInsnNode init
                        && "java/util/WeakHashMap".equals(init.owner)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 2) {
            return;
        }
        if (raw != 2 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected static HashMap counts in AbstractDomainEntity.<clinit> (raw="
                    + raw + ", patched=" + patched + ")"
            );
        }
        for (AbstractInsnNode[] site : rawSites) {
            TypeInsnNode nw = (TypeInsnNode) site[0];
            MethodInsnNode init = (MethodInsnNode) site[1];
            nw.desc = "java/util/WeakHashMap";
            init.owner = "java/util/WeakHashMap";
            mn.instructions.insert(
                init,
                new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                    "(Ljava/util/Map;)Ljava/util/Map;", false
                )
            );
        }
        changes.add("<clinit>: replace static HashMap(clashingWithMap, ownerMap) with synchronized WeakHashMap");
    }

    // =========================================================================
    // 9. Occultism & Modonomicon
    // =========================================================================
    private static void patchModonomiconBookDataManager(ClassNode cn, List<String> changes) {
        String desc = "(" + LEVEL_DESC + ")V";
        String implName = "oalgo$onRecipesUpdatedImpl";
        MethodNode orig = requireMethod(cn, "onRecipesUpdated", desc);
        if (findMethod(cn, implName, desc) != null) {
            if (!callsMethod(orig, cn.name, implName, desc)) {
                throw new IllegalStateException("BookDataManager.onRecipesUpdated partially patched");
            }
            return;
        }
        int acc = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode w = new MethodNode(acc, "onRecipesUpdated", desc, null, null);
        LabelNode lNull = new LabelNode();
        InsnList il = w.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, desc, false));
        il.add(lNull);
        il.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {cn.name, LEVEL}, 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        changes.add("onRecipesUpdated: guard null level before registryAccess()");
    }

    // =========================================================================
    // 10. Malum & Lodestone
    // =========================================================================
    private static void patchMalumRecoverAttrGuard(
            ClassNode cn, String methodName, String implName,
            String attrOwner, String attrField, String attrFieldDesc, List<String> changes) {
        String desc = "(" + LIVING_ENTITY_DESC + "D)V";
        MethodNode orig = requireMethod(cn, methodName, desc);
        if (findMethod(cn, implName, desc) != null) {
            if (!callsMethod(orig, cn.name, implName, desc)) {
                throw new IllegalStateException(cn.name + "." + methodName + " partially patched");
            }
            return;
        }
        int acc = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode w = new MethodNode(acc, methodName, desc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = w.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, attrOwner, attrField, attrFieldDesc));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getAttribute",
            "(" + HOLDER_DESC + ")" + ATTR_INST_DESC, false
        ));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, desc, false));
        il.add(lRet);
        il.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {cn.name, LIVING_ENTITY, Opcodes.DOUBLE}, 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        changes.add(methodName + ": guard null entity or " + attrField + " AttributeInstance");
    }

    private static void patchLodestoneTotemGuard(ClassNode cn, List<String> changes) {
        String itemStack = "net/minecraft/world/item/ItemStack";
        String desc = "(" + PAYLOAD_CTX_DESC + "IL" + itemStack + ";)V";
        String implName = "oalgo$handleTotemOfUndyingImpl";
        MethodNode orig = requireMethod(cn, "handleTotemOfUndying", desc);
        if (findMethod(cn, implName, desc) != null) {
            if (!callsMethod(orig, cn.name, implName, desc)) {
                throw new IllegalStateException("LodestoneClientAccess.handleTotemOfUndying partially patched");
            }
            return;
        }
        int acc = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode w = new MethodNode(acc, "handleTotemOfUndying", desc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = w.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, desc, false));
        il.add(lRet);
        il.add(new FrameNode(
            Opcodes.F_NEW, 4,
            new Object[] {PAYLOAD_CTX, Opcodes.INTEGER, itemStack, MC},
            0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        changes.add("handleTotemOfUndying: guard mc/level null");
    }

    // =========================================================================
    // 11. Draconic Suite: ItemUtils.ejectItem & BrandonsCore ClientPacketHandler
    // =========================================================================
    private static void patchCclItemUtilsEject(ClassNode cn, List<String> changes) {
        String desc = "(" + LEVEL_DESC + BLOCK_POS_DESC
            + "Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/Direction;)V";
        MethodNode mn = requireMethod(cn, "ejectItem", desc);
        int raw = 0;
        int patched = 0;
        AbstractInsnNode popTarget = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && BLOCK_POS.equals(mi.owner)
                    && "relative".equals(mi.name)
                    && ("(Lnet/minecraft/core/Direction;)" + BLOCK_POS_DESC).equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi);
                if (next != null && next.getOpcode() == Opcodes.POP) {
                    raw++;
                    popTarget = next;
                } else if (next instanceof VarInsnNode nv && nv.getOpcode() == Opcodes.ASTORE && nv.var == 1) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 1) {
            return;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected BlockPos.relative pattern in ItemUtils.ejectItem (raw="
                    + raw + ", patched=" + patched + ")"
            );
        }
        mn.instructions.set(popTarget, new VarInsnNode(Opcodes.ASTORE, 1));
        changes.add("ejectItem: assign BlockPos.relative(side) result to local 1");
    }

    private static void patchBrandonsCoreClientPacketHandler(ClassNode cn, List<String> changes) {
        String pktCustom = "codechicken/lib/packet/PacketCustom";
        String commonProxy = "com/brandon3055/brandonscore/CommonProxy";
        String component = "net/minecraft/network/chat/Component";
        String msgSig = "net/minecraft/network/chat/MessageSignature";
        String handleDesc = "(L" + pktCustom + ";" + MC_DESC + ")V";

        // Part A: handlePacket null guards for cases 1/2/8 (mc.level), case 4 (mc.player), case 7 (mc.player)
        MethodNode mHandle = requireMethod(cn, "handlePacket", handleDesc);
        String beHelper = "oalgo$safeGetBlockEntity";
        String beHelperDesc = "(" + CLIENT_LEVEL_DESC + BLOCK_POS_DESC + ")" + BLOCK_ENTITY_DESC;
        String addUuidHelper = "oalgo$addPlayerUuid";
        String remUuidHelper = "oalgo$removePlayerUuid";
        String uuidHelperDesc = "(Ljava/util/Set;" + LOCAL_PLAYER_DESC + ")Z";
        String msgHelper = "oalgo$safeSendIndexedMessage";
        String msgHelperDesc = "(L" + commonProxy + ";" + PLAYER_DESC + "L" + component + ";L" + msgSig + ";)V";

        int rawBe = 0, patchedBe = 0;
        List<MethodInsnNode> beCalls = new ArrayList<>();
        int rawAdd = 0, patchedAdd = 0;
        MethodInsnNode addGetUuid = null, addSetCall = null;
        int rawRem = 0, patchedRem = 0;
        MethodInsnNode remGetUuid = null, remSetCall = null;
        int rawMsg = 0, patchedMsg = 0;
        MethodInsnNode msgCall = null;

        for (AbstractInsnNode insn : mHandle.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && CLIENT_LEVEL.equals(mi.owner)
                        && "getBlockEntity".equals(mi.name) && GET_BE_DESC.equals(mi.desc)) {
                    rawBe++;
                    beCalls.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && beHelper.equals(mi.name) && beHelperDesc.equals(mi.desc)) {
                    patchedBe++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && "java/util/Set".equals(mi.owner)
                        && "add".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof MethodInsnNode pg && LOCAL_PLAYER.equals(pg.owner)
                            && "getUUID".equals(pg.name)) {
                        rawAdd++;
                        addGetUuid = pg;
                        addSetCall = mi;
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && addUuidHelper.equals(mi.name) && uuidHelperDesc.equals(mi.desc)) {
                    patchedAdd++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && "java/util/Set".equals(mi.owner)
                        && "remove".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof MethodInsnNode pg && LOCAL_PLAYER.equals(pg.owner)
                            && "getUUID".equals(pg.name)) {
                        rawRem++;
                        remGetUuid = pg;
                        remSetCall = mi;
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && remUuidHelper.equals(mi.name) && uuidHelperDesc.equals(mi.desc)) {
                    patchedRem++;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && commonProxy.equals(mi.owner)
                        && "sendIndexedMessage".equals(mi.name)
                        && ("(" + PLAYER_DESC + "L" + component + ";L" + msgSig + ";)V").equals(mi.desc)) {
                    rawMsg++;
                    msgCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && msgHelper.equals(mi.name) && msgHelperDesc.equals(mi.desc)) {
                    patchedMsg++;
                }
            }
        }

        boolean handleAlreadyDone = rawBe == 0 && patchedBe == 3
            && rawAdd == 0 && patchedAdd == 1
            && rawRem == 0 && patchedRem == 1
            && rawMsg == 0 && patchedMsg == 1;
        if (!handleAlreadyDone) {
            if (rawBe != 3 || rawAdd != 1 || rawRem != 1 || rawMsg != 1) {
                throw new IllegalStateException(
                    "Unexpected ClientPacketHandler.handlePacket counts (be=" + rawBe
                        + ", add=" + rawAdd + ", rem=" + rawRem + ", msg=" + rawMsg + ")"
                );
            }
            for (MethodInsnNode c : beCalls) {
                mHandle.instructions.set(
                    c, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, beHelper, beHelperDesc, false)
                );
            }
            mHandle.instructions.remove(addGetUuid);
            mHandle.instructions.set(
                addSetCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, addUuidHelper, uuidHelperDesc, false)
            );
            mHandle.instructions.remove(remGetUuid);
            mHandle.instructions.set(
                remSetCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, remUuidHelper, uuidHelperDesc, false)
            );
            mHandle.instructions.set(
                msgCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, msgHelper, msgHelperDesc, false)
            );

            // Helper: oalgo$safeGetBlockEntity
            if (findMethod(cn, beHelper, beHelperDesc) == null) {
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    beHelper, beHelperDesc, null, null
                );
                LabelNode lNull = new LabelNode();
                InsnList il = h.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "getBlockEntity", GET_BE_DESC, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNull);
                il.add(new FrameNode(
                    Opcodes.F_NEW, 2, new Object[] {CLIENT_LEVEL, BLOCK_POS}, 0, new Object[0]
                ));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
            }
            // Helpers: oalgo$addPlayerUuid / oalgo$removePlayerUuid
            addSetUuidHelper(cn, addUuidHelper, uuidHelperDesc, "add");
            addSetUuidHelper(cn, remUuidHelper, uuidHelperDesc, "remove");
            // Helper: oalgo$safeSendIndexedMessage
            if (findMethod(cn, msgHelper, msgHelperDesc) == null) {
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    msgHelper, msgHelperDesc, null, null
                );
                LabelNode lSkip = new LabelNode();
                InsnList il = h.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, commonProxy, "sendIndexedMessage",
                    "(" + PLAYER_DESC + "L" + component + ";L" + msgSig + ";)V", false
                ));
                il.add(lSkip);
                il.add(new FrameNode(
                    Opcodes.F_NEW, 4, new Object[] {commonProxy, PLAYER, component, msgSig}, 0, new Object[0]
                ));
                il.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(h);
            }
            changes.add("handlePacket: guard null mc.level (cases 1/2/8) and mc.player (cases 4/7)");
        }

        // Part B: handleEntitySpawn fix projectile.setOwner(entity [slot 16]) -> setOwner(owner [slot 18])
        MethodNode mSpawn = requireMethod(cn, "handleEntitySpawn", handleDesc);
        int rawSelf = 0;
        int fixedOwner = 0;
        VarInsnNode wrongLoad = null;
        for (AbstractInsnNode insn : mSpawn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/entity/projectile/Projectile".equals(mi.owner)
                    && "setOwner".equals(mi.name)
                    && ("(" + ENTITY_DESC + ")V").equals(mi.desc)) {
                AbstractInsnNode pArg = prevReal(mi);
                AbstractInsnNode pRecv = prevReal(pArg);
                if (pRecv instanceof VarInsnNode vr && vr.getOpcode() == Opcodes.ALOAD && vr.var == 17
                        && pArg instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD) {
                    if (va.var == 16) {
                        rawSelf++;
                        wrongLoad = va;
                    } else if (va.var == 18) {
                        fixedOwner++;
                    }
                }
            }
        }
        if (rawSelf == 1 && fixedOwner == 0) {
            wrongLoad.var = 18;
            changes.add("handleEntitySpawn: fix Projectile.setOwner(entity) -> setOwner(owner)");
        } else if (!(rawSelf == 0 && fixedOwner == 1)) {
            throw new IllegalStateException(
                "Unexpected handleEntitySpawn setOwner pattern (rawSelf=" + rawSelf + ", fixed=" + fixedOwner + ")"
            );
        }
    }

    private static void addSetUuidHelper(ClassNode cn, String name, String desc, String setOp) {
        if (findMethod(cn, name, desc) != null) {
            return;
        }
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            name, desc, null, null
        );
        LabelNode lFalse = new LabelNode();
        InsnList il = h.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, LOCAL_PLAYER, "getUUID", "()Ljava/util/UUID;", false
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, "java/util/Set", setOp, "(Ljava/lang/Object;)Z", true
        ));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(
            Opcodes.F_NEW, 2, new Object[] {"java/util/Set", LOCAL_PLAYER}, 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
    }

    // =========================================================================
    // 13. The Undergarden: froststeelTickEvent null AttributeInstance guard
    // =========================================================================
    private static void patchUndergardenFroststeelAttr(ClassNode cn, List<String> changes) {
        String desc = "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)V";
        String helperName = "oalgo$getModifier";
        String helperDesc = "(" + ATTR_INST_DESC + IDENTIFIER_DESC + ")" + ATTR_MOD_DESC;
        MethodNode mn = requireMethod(cn, "froststeelTickEvent", desc);
        int raw = 0;
        int patched = 0;
        MethodInsnNode target = null;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && ATTR_INST.equals(mi.owner)
                        && "getModifier".equals(mi.name)
                        && ("(" + IDENTIFIER_DESC + ")" + ATTR_MOD_DESC).equals(mi.desc)) {
                    raw++;
                    target = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == 1 && findMethod(cn, helperName, helperDesc) != null) {
            return;
        }
        if (raw != 1 || patched != 0) {
            throw new IllegalStateException(
                "Unexpected getModifier counts in froststeelTickEvent (raw=" + raw + ", patched=" + patched + ")"
            );
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null
            );
            LabelNode lNull = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ATTR_INST, "getModifier",
                "(" + IDENTIFIER_DESC + ")" + ATTR_MOD_DESC, false
            ));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {ATTR_INST, IDENTIFIER}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        mn.instructions.set(
            target,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false)
        );
        changes.add("froststeelTickEvent: guard null AttributeInstance before getModifier()");
    }

    // =========================================================================
    // Shared reusable patch patterns
    // =========================================================================
    private static void patchClientHandler(ClassNode cn, String pktDesc, List<String> changes) {
        String desc = "(" + pktDesc + PAYLOAD_CTX_DESC + ")V";
        MethodNode orig = requireMethod(cn, "handleClient", desc);
        MethodNode impl = findMethod(cn, HANDLE_IMPL_NAME, desc);
        if (impl != null) {
            if (!callsMethod(orig, cn.name, HANDLE_IMPL_NAME, desc)) {
                throw new IllegalStateException(cn.name + ".handleClient partially patched");
            }
            return;
        }
        if ((orig.access & Opcodes.ACC_STATIC) == 0) {
            throw new IllegalStateException(cn.name + ".handleClient is not static");
        }
        String origSig = orig.signature;
        List<String> origEx = orig.exceptions == null ? null : new ArrayList<>(orig.exceptions);
        int wrapperAccess = orig.access;
        String pktInternal = pktDesc.substring(1, pktDesc.length() - 1);

        orig.name = HANDLE_IMPL_NAME;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
        orig.signature = null;

        MethodNode wrapper = new MethodNode(
            wrapperAccess, "handleClient", desc, origSig,
            origEx == null ? null : origEx.toArray(new String[0])
        );
        InsnList il = wrapper.instructions;
        LabelNode lNull = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()" + MC_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", LOCAL_PLAYER_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", CLIENT_LEVEL_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HANDLE_IMPL_NAME, desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lNull);
        il.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] {pktInternal, PAYLOAD_CTX, MC}, 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrapper);
        changes.add("handleClient: guard mc/player/level null via " + HANDLE_IMPL_NAME);
    }

    private static void patchLoadedBlockEntity(
            ClassNode cn, String methodName, String methodDesc, int expectedCount, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        MethodNode helper = findMethod(cn, LOADED_BE_NAME, LOADED_BE_DESC);
        int raw = 0;
        int patched = 0;
        List<MethodInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && LEVEL.equals(mi.owner)
                        && "getBlockEntity".equals(mi.name) && GET_BE_DESC.equals(mi.desc)) {
                    raw++;
                    targets.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && LOADED_BE_NAME.equals(mi.name) && LOADED_BE_DESC.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == expectedCount && helper != null) {
            return;
        }
        if (raw != expectedCount || patched != 0) {
            throw new IllegalStateException(
                "Unexpected getBlockEntity counts in " + cn.name + "." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ", expected=" + expectedCount + ")"
            );
        }
        if (helper == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                LOADED_BE_NAME, LOADED_BE_DESC, null, null
            );
            LabelNode lUnloaded = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BLOCK_POS_DESC + ")Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", GET_BE_DESC, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lUnloaded);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {LEVEL, BLOCK_POS}, 0, new Object[0]
            ));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        for (MethodInsnNode t : targets) {
            mn.instructions.set(
                t, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, LOADED_BE_NAME, LOADED_BE_DESC, false)
            );
        }
        changes.add(methodName + ": guard Level.getBlockEntity with isLoaded");
    }

    private static void patchLoadedBlockState(
            ClassNode cn, String methodName, String methodDesc, int expectedCount, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        MethodNode helper = findMethod(cn, LOADED_BS_NAME, LOADED_BS_DESC);
        int raw = 0;
        int patched = 0;
        List<MethodInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && LEVEL.equals(mi.owner)
                        && "getBlockState".equals(mi.name) && GET_BS_DESC.equals(mi.desc)) {
                    raw++;
                    targets.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && LOADED_BS_NAME.equals(mi.name) && LOADED_BS_DESC.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == expectedCount && helper != null) {
            return;
        }
        if (raw != expectedCount || patched != 0) {
            throw new IllegalStateException(
                "Unexpected getBlockState counts in " + cn.name + "." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ", expected=" + expectedCount + ")"
            );
        }
        if (helper == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                LOADED_BS_NAME, LOADED_BS_DESC, null, null
            );
            LabelNode lUnloaded = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(" + BLOCK_POS_DESC + ")Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUnloaded));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", GET_BS_DESC, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lUnloaded);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {LEVEL, BLOCK_POS}, 0, new Object[0]
            ));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", BLOCK_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()" + BLOCK_STATE_DESC, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        for (MethodInsnNode t : targets) {
            mn.instructions.set(
                t, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, LOADED_BS_NAME, LOADED_BS_DESC, false)
            );
        }
        changes.add(methodName + ": guard Level.getBlockState with isLoaded");
    }

    private static void patchSafeAttributeValue(
            ClassNode cn, String methodName, String methodDesc, String entityOwner,
            double defaultValue, int expectedCount, List<String> changes) {
        String helperName = "oalgo$getAttrValue";
        String helperDesc = "(L" + entityOwner + ";" + HOLDER_DESC + ")D";
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int raw = 0;
        int patched = 0;
        List<MethodInsnNode[]> pairs = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && entityOwner.equals(mi.owner)
                        && "getAttribute".equals(mi.name)
                        && ("(" + HOLDER_DESC + ")" + ATTR_INST_DESC).equals(mi.desc)) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof MethodInsnNode mv
                            && mv.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && ATTR_INST.equals(mv.owner)
                            && "getValue".equals(mv.name)
                            && "()D".equals(mv.desc)
                            && !hasControlTargetBetween(mn, mi, mv)) {
                        raw++;
                        pairs.add(new MethodInsnNode[] {mi, mv});
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                        && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (raw == 0 && patched == expectedCount && findMethod(cn, helperName, helperDesc) != null) {
            return;
        }
        if (raw != expectedCount || patched != 0) {
            throw new IllegalStateException(
                "Unexpected getAttribute().getValue() counts in " + cn.name + "." + methodName
                    + " (raw=" + raw + ", patched=" + patched + ", expected=" + expectedCount + ")"
            );
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null
            );
            LabelNode lDefault = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, entityOwner, "getAttribute",
                "(" + HOLDER_DESC + ")" + ATTR_INST_DESC, false
            ));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "getValue", "()D", false));
            il.add(new InsnNode(Opcodes.DRETURN));
            il.add(lDefault);
            il.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[] {entityOwner, HOLDER}, 0, new Object[0]
            ));
            if (defaultValue == 0.0D) {
                il.add(new InsnNode(Opcodes.DCONST_0));
            } else {
                il.add(new LdcInsnNode(defaultValue));
            }
            il.add(new InsnNode(Opcodes.DRETURN));
            cn.methods.add(h);
        }
        for (MethodInsnNode[] pair : pairs) {
            mn.instructions.remove(pair[0]);
            mn.instructions.set(
                pair[1],
                new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false)
            );
        }
        changes.add(methodName + ": guard null AttributeInstance before getValue() (" + expectedCount + "x)");
    }

    private static void patchVec3LocalPop(
            ClassNode cn, String methodName, String methodDesc,
            String vecMethod, String vecDesc, int expectedVar, int expectedCount, List<String> changes) {
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        int rawPop = 0;
        int alreadyStored = 0;
        List<AbstractInsnNode> popTargets = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && VEC3.equals(mi.owner)
                    && vecMethod.equals(mi.name)
                    && vecDesc.equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi);
                if (next == null) {
                    continue;
                }
                if (next.getOpcode() == Opcodes.POP) {
                    // Verify expectedVar was loaded in the preceding expression without control targets between
                    if (precededByLocalLoad(mn, mi, expectedVar)) {
                        rawPop++;
                        popTargets.add(next);
                    }
                } else if (next instanceof VarInsnNode nv
                        && nv.getOpcode() == Opcodes.ASTORE && nv.var == expectedVar
                        && precededByLocalLoad(mn, mi, expectedVar)) {
                    alreadyStored++;
                }
            }
        }
        if (rawPop == 0 && alreadyStored == expectedCount) {
            return;
        }
        if (rawPop != expectedCount || alreadyStored != 0) {
            throw new IllegalStateException(
                "Unexpected Vec3." + vecMethod + " pattern in " + cn.name + "." + methodName
                    + " (rawPop=" + rawPop + ", stored=" + alreadyStored + ", expected=" + expectedCount + ")"
            );
        }
        for (AbstractInsnNode pop : popTargets) {
            mn.instructions.set(pop, new VarInsnNode(Opcodes.ASTORE, expectedVar));
        }
        changes.add(
            methodName + ": assign Vec3." + vecMethod + "() result to local " + expectedVar
                + (expectedCount > 1 ? " (" + expectedCount + "x)" : "")
        );
    }

    private static boolean precededByLocalLoad(MethodNode mn, AbstractInsnNode call, int expectedVar) {
        int steps = 0;
        for (AbstractInsnNode cur = call.getPrevious(); cur != null && steps < 16; cur = cur.getPrevious()) {
            if (cur instanceof FrameNode || cur instanceof JumpInsnNode) {
                return false;
            }
            if (cur.getOpcode() < 0) {
                continue;
            }
            steps++;
            if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == expectedVar) {
                return !hasControlTargetBetween(mn, vi, call);
            }
        }
        return false;
    }

    // =========================================================================
    // Helpers & Verification
    // =========================================================================
    private static boolean isDoubleConst(AbstractInsnNode insn, double expected) {
        if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof Double d) {
            return Double.compare(d, expected) == 0;
        }
        return false;
    }

    private static Object asmFrameType(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.ARRAY, Type.OBJECT -> t.getInternalName();
            default -> throw new IllegalStateException("Unsupported type: " + t);
        };
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && owner.equals(mi.owner)
                    && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        for (AbstractInsnNode cur = insn == null ? null : insn.getPrevious(); cur != null; cur = cur.getPrevious()) {
            if (cur.getOpcode() >= 0) {
                return cur;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        for (AbstractInsnNode cur = insn == null ? null : insn.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) {
                return cur;
            }
        }
        return null;
    }

    private static boolean hasControlTargetBetween(MethodNode m, AbstractInsnNode start, AbstractInsnNode end) {
        Set<LabelNode> inner = new HashSet<>();
        for (AbstractInsnNode cur = start.getNext(); cur != null && cur != end; cur = cur.getNext()) {
            if (cur instanceof FrameNode) {
                return true;
            }
            if (cur instanceof LabelNode ln) {
                inner.add(ln);
            }
        }
        if (inner.isEmpty()) {
            return false;
        }
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof JumpInsnNode ji && inner.contains(ji.label)) {
                return true;
            }
            if (insn instanceof TableSwitchInsnNode ts) {
                if (inner.contains(ts.dflt)) {
                    return true;
                }
                for (LabelNode l : ts.labels) {
                    if (inner.contains(l)) {
                        return true;
                    }
                }
            }
            if (insn instanceof LookupSwitchInsnNode ls) {
                if (inner.contains(ls.dflt)) {
                    return true;
                }
                for (LabelNode l : ls.labels) {
                    if (inner.contains(l)) {
                        return true;
                    }
                }
            }
        }
        if (m.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if (inner.contains(tcb.start) || inner.contains(tcb.end) || inner.contains(tcb.handler)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static void verifyClass(byte[] bytecode, String className) {
        try {
            ClassReader cr = new ClassReader(bytecode);
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            ClassNode cn = new ClassNode(ASM_API);
            cr.accept(cn, 0);
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode mn : cn.methods) {
                if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                    continue;
                }
                analyzer.analyze(cn.name, mn);
            }
        } catch (RuntimeException | AnalyzerException ex) {
            throw new IllegalStateException("Bytecode verification failed for " + className + ": " + ex.getMessage(), ex);
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def verify_nested_jars(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar") and not info.is_dir():
                with zipfile.ZipFile(io.BytesIO(zf.read(info.filename)), "r") as nz:
                    bad = nz.testzip()
                    if bad is not None:
                        raise RuntimeError(f"Corrupt nested jar {jar_path.name}!{info.filename}!{bad}")


def run_patcher(targets: list[Path], apply: bool, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
    javac_exe, java_exe = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="xhbh_magic_dims_") as td:
        td_path = Path(td)
        java_src = td_path / "XhbhMagicDimsAsmPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "--release", "21", "-cp", cp, "-d", str(td_path), str(java_src)],
            capture_output=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(
                "javac failed:\n"
                + comp.stdout.decode("utf-8", "replace")
                + comp.stderr.decode("utf-8", "replace")
            )

        pending_jars = 0
        for jar_path in targets:
            classes = JAR_CLASSES[jar_path.name]
            cls_files: list[tuple[str, Path]] = []
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for entry in names:
                    if is_signature_entry(entry):
                        raise RuntimeError(f"Refusing to modify signed jar {jar_path.name} ({entry})")
                for idx, entry in enumerate(classes):
                    if entry not in names:
                        raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                    out_file = td_path / f"{jar_path.stem}_{idx}.class"
                    out_file.write_bytes(zf.read(entry))
                    cls_files.append((entry, out_file))

            cmd = [
                java_exe,
                "-cp",
                f"{td_path}{os.pathsep}{cp}",
                "XhbhMagicDimsAsmPatcher",
                "--apply" if apply else "--check",
                *(str(p) for _, p in cls_files),
            ]
            run = subprocess.run(cmd, capture_output=True)
            stdout = run.stdout.decode("utf-8", "replace").strip()
            stderr = run.stderr.decode("utf-8", "replace").strip()
            if run.returncode not in (0, 10):
                raise RuntimeError(
                    f"ASM patcher failed for {jar_path.name} (rc={run.returncode}):\n{stdout}\n{stderr}"
                )
            for line in stdout.splitlines():
                print(f"[{jar_path.name}] {line}")

            if apply:
                replacements: dict[str, bytes] = {}
                with zipfile.ZipFile(jar_path, "r") as zf:
                    for entry, cls_file in cls_files:
                        new_bytes = cls_file.read_bytes()
                        if new_bytes != zf.read(entry):
                            replacements[entry] = new_bytes
                if replacements:
                    rewrite_jar_atomic(jar_path, replacements)
                    verify_zip_integrity(jar_path)
                    verify_nested_jars(jar_path)
                    print(f"[APPLIED] {jar_path.name}: {len(replacements)} class(es) updated")
            elif run.returncode == 10:
                pending_jars += 1

        if not apply and pending_jars > 0:
            print(f"SUMMARY: {pending_jars} jar(s) pending patch")
            return 1
        if apply:
            print(f"SUMMARY: applied/verified {len(targets)} jar(s)")
        else:
            print(f"SUMMARY: OK ({len(targets)} jar(s) verified patched)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Neon XHigh Deep Bug Hunt — Magic & Non-Overworld Dimensions OW2 ASM 9.x patcher."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    mode.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise FileNotFoundError("No matching magic/dimension suite jars found in supplied path(s)")
        return run_patcher(targets, apply=apply_mode, asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
