#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for OalgoCraft MC 26.4 JAR-16
(Guns & Combat: TaCZ, JEG, NTGL, PointBlank, BetterCombat-Suite, Epic Knights,
Armor of the Ages).

Strictly skips `GunRefitScreen` in `tacz-neoforge-26.4-1.2.0-hotfix2.jar` to
preserve external Mixin targets. Uses `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)`
ONLY (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`), explicit `F_FULL` `FrameNode`s,
`CheckClassAdapter`, `BasicVerifier`, duplicate `(name, desc)` verification,
signature stripping, `ZIP_STORED` preservation for `META-INF/jarjar/*.jar`, and
atomic JAR replacement.

Patches applied across all 7 slice JARs:

  1. `tacz-neoforge-26.4-1.2.0-hotfix2.jar` (SKIP GunRefitScreen!):
     - `tacz.mixins.json` & nested JiJ `simplebedrockmodel.mixins.json`: upgrade
       `compatibilityLevel` (`JAVA_21`/`JAVA_8`) -> `JAVA_25`.
     - `TooltipEvent#onTooltip`: guard `RenderConfig.ENABLE_TACZ_ID_IN_TOOLTIP.get()`
       with `ClientConfig.CLIENT_CONFIG_SPEC.isLoaded()` to prevent
       `IllegalStateException: Cannot get config value before config is loaded`.
     - `HitboxHelper`: synchronize all 5 public static methods touching the 3
       `WeakHashMap`s + `LinkedList`s (fixes client/server thread race in
       singleplayer), read-only `get()` in `getPlayerVelocity` returning
       `Vec3.ZERO`, and guard empty list before `Math.clamp(ping, 0, size - 1)`
       in `getBoundingBox` / `getVelocity`.
     - `TaczRenderTypes`: `CACHE.get(key)` fast-path before capturing-lambda
       `computeIfAbsent` in all 5 per-frame getters (`laserBeam`,
       `stencilOcularWrite`, `stencilCircleInvert`, `stencilEqual`,
       `stencilGunBody`).
     - `DataHolder`: replace per-tick `stream().filter().collect(Collectors.toList())`
       in `gatherDirty` and `gatherAll` with direct `ArrayList` loops.
     - `BedrockGunModel#render`: cache `AttachmentType.values()` (eliminates
       per-frame enum array clone).
     - `ModernKineticGunItem#defaultTickReload`: cache `ReloadState$StateType.values()`.
     - `SoundManager#sendSoundToNearby`: replace per-shot `stream().filter().filter().forEach()`
       with zero-alloc indexed loop and shared empty payload array.
     - `SoundPlayManager#hasTaczSoundResource`: `get(id)` fast-path before
       capturing-lambda `computeIfAbsent`.

  2. `jegn-1.8.5+neoforge26.4.jar`:
     - `AnimatedGunItem`: cache `AimingHandler.get/isAiming` in `isClientAiming`
       and `GunPoseProfile.forGun/canApplySprintingAnimation` in
       `canApplySprintingAnimation`.
     - `GunItem`: cache all 5 hot reflection helpers (`minecraftInstance`,
       `isLocalClientPlayer`, `isFirstPersonCamera`,
       `currentFirstPersonMuzzlePosition`, `calculateInstantTrail`).
     - `NetworkHandler`: cache `Minecraft.getInstance`, `Minecraft.level`,
       `AimingHandler.get/isAiming`, `Minecraft.getConnection`, and resolved
       `send(Packet)` method in `sendToServer` (eliminates `Class.getMethods()`
       array clone + linear scan on every client-to-server packet).
     - `VehicleEntity`: cache `VehicleClientState.vehicleId`, `.clear`,
       `Options.getCameraType`, `CameraType.isFirstPerson`; replace per-tick
       `getPassengers().stream().filter().findFirst()` in `tickSwTurret` with
       zero-alloc indexed loop.
     - `VehicleDecoyEntity`: replace per-tick `stream().min(Comparator.comparingDouble(...))`
       in `findNearest` and `findNearestFlare` with indexed loops.
     - `ClientHudRenderer`: replace per-frame `String.format` in `formatCurrent`,
       `formatReserve`, and `formatMagazineReserve` with direct char-buffer
       digit formatting.
     - `GameplayActions#tick`: cache `EquipmentSlot.values()`.
     - Model texture fixes: remap broken `jeg:item/paintjob/scorched/burst_rifle`
       and `jeg:item/main` refs across 7 models (`burst_rifle/*`,
       `hollenfire_mk2/main.json`, `soulhunter_mk2/main.json`) to existing
       item textures.

  3. `ntgl-26.4-3.1.8.jar`:
     - `WeaponItem#getModifiedConfig`: synchronize on `this.modifiedGunCache`
       with `get(tag)` fast-path and direct miss computation (fixes singleplayer
       client/server `WeakHashMap` race and eliminates 3-arg capturing lambda
       allocation on every call).
     - `BoundingBoxManager#onPlayerTick`: guard `Config.COMMON.gameplay.improvedHitboxes.get()`
       against `IllegalStateException` before config load.
     - `assets/ntgl/lang/en_us.json`: add missing English translations for
       registered items, blocks, entities, and tooltip headers.

  4. `pointblank-neoforge-26.4-2.2.0.jar`:
     - `pointblank.mixins.json`, `pointblank.neoforge.mixins.json`,
       `pointblank.mixins.compat.playeranimator.json`: upgrade
       `compatibilityLevel` `JAVA_21` -> `JAVA_25`.
     - `CraftingContainerMenu`: erase client-only `FullTextSearchTree` field
       descriptor to `Object` (with `CHECKCAST` at client use) to prevent
       server-side reflection `NoClassDefFoundError`.
     - `GenericThrowableProjectile#tick` & `SlowProjectile#tick`: replace the
       remaining per-tick `trailEffects.stream().filter().map().toList()` with
       existing zero-alloc `oalgo$filterEffects`.
     - `Features`: add `LRUCache.get` fast-path before capturing-lambda
       `computeIfAbsent` in `getEnabledFeatures` & `getEnabledPhaseEffects`, and
       replace `stream().filter().map().toList()` in `getEnabledPhaseEffects`
       with an indexed loop.
     - `GunClientState#getOrCreateCanonicalState` &
       `GunStateAnimationController#getAnimation`: add `Map.get` fast-path before
       capturing-lambda `computeIfAbsent`.
     - `GunItemRenderer`: replace `String.split("/")` in
       `getAttachmentPathDepth` with zero-alloc char loop, and guard
       `lambda$adjustModelBonesForRender$0` with `LOGGER.isInfoEnabled()`.
     - `GunItemOverlay`: replace per-frame `String.format("%d/%d", ...)` in
       `renderGunOverlay` and `renderGunOverlay2` with `StringBuilder`.

  5. `BetterCombat-Suite-26.4.jar`:
     - `player_animation_library.mixins.json`,
       `player_animation_library-26_2_plus.mixins.json`,
       `player_animation_library-26_3_plus.mixins.json`: upgrade
       `compatibilityLevel` `JAVA_21` -> `JAVA_25`.
     - `TargetFinder#applyAttackRangeModifiers`: replace per-tick
       `sources.stream().map().sorted().toList()` with zero-alloc indexed loop
       and empty-sources fast-path.
     - `Packets$AttackAnimation#read`: cache `AnimatedHand.values()`.

  6. `epic-knights-26.4.jar`:
     - `PatternLayer#filterFromUnregistered`: replace per-frame `stream().filter().toList()`
       with zero-alloc indexed loop (returns input directly when all registered).
     - `HorseArmorDecorationLayer#submit`, `HeraldryItemStackRenderer#submit`,
       `PaviseBlockRenderer#submit`: replace per-frame `layers.stream().map(Pair::of)...`
       with zero-alloc empty fast-path + pre-sized `ArrayList` loop.
     - `MedievalWeaponItem#getAttackDamage` & `KnightItem#getPlumeDecorationInfo`:
       replace `stream().filter().findFirst()` with indexed loops.
     - `assets/magistuarmory/lang/en_us.json`: add missing
       `item.magistuarmory.cat_ears_decoration` translation.

  7. `armoroftheages-neoforge-26.4-1.8.0.jar`:
     - `ArmorSetEffectHandler#onPlayerTick`: add fast-path `$s50$shouldTick(Player)`
       skipping all 11 set-bonus checks when the player's HEAD slot is not an
       `armoroftheages` item and none of the 11 `*_ACTIVE` sets contain the player.
"""
from __future__ import annotations

import argparse
import io
import json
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

SLICE_JARS = (
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
    "jegn-1.8.5+neoforge26.4.jar",
    "ntgl-26.4-3.1.8.jar",
    "pointblank-neoforge-26.4-2.2.0.jar",
    "BetterCombat-Suite-26.4.jar",
    "epic-knights-26.4.jar",
    "armoroftheages-neoforge-26.4-1.8.0.jar",
)

MIXIN_COMPAT_TARGETS: dict[str, tuple[str, ...]] = {
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar": (
        "tacz.mixins.json",
    ),
    "pointblank-neoforge-26.4-2.2.0.jar": (
        "pointblank.mixins.json",
        "pointblank.neoforge.mixins.json",
        "pointblank.mixins.compat.playeranimator.json",
    ),
    "BetterCombat-Suite-26.4.jar": (
        "player_animation_library.mixins.json",
        "player_animation_library-26_2_plus.mixins.json",
        "player_animation_library-26_3_plus.mixins.json",
    ),
}

JIJ_MIXIN_COMPAT_TARGETS: dict[str, tuple[tuple[str, str], ...]] = {
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar": (
        (
            "META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar",
            "simplebedrockmodel.mixins.json",
        ),
    ),
}

MODEL_TEXTURE_FIXES: dict[str, tuple[tuple[str, dict[str, str]], ...]] = {
    "jegn-1.8.5+neoforge26.4.jar": (
        (
            "assets/jeg/models/special/burst_rifle/main.json",
            {"jeg:item/paintjob/scorched/burst_rifle": "jeg:item/burst_rifle"},
        ),
        (
            "assets/jeg/models/special/burst_rifle/ejector.json",
            {"jeg:item/paintjob/scorched/burst_rifle": "jeg:item/burst_rifle"},
        ),
        (
            "assets/jeg/models/special/burst_rifle/iron_sights.json",
            {"jeg:item/paintjob/scorched/burst_rifle": "jeg:item/burst_rifle"},
        ),
        (
            "assets/jeg/models/special/burst_rifle/magazine_default.json",
            {"jeg:item/paintjob/scorched/burst_rifle": "jeg:item/burst_rifle"},
        ),
        (
            "assets/jeg/models/item/non_animated_bak/burst_rifle.json",
            {"jeg:item/paintjob/scorched/burst_rifle": "jeg:item/burst_rifle"},
        ),
        (
            "assets/jeg/models/special/hollenfire_mk2/main.json",
            {"jeg:item/main": "jeg:item/hollenfire_mk2"},
        ),
        (
            "assets/jeg/models/special/soulhunter_mk2/main.json",
            {"jeg:item/main": "jeg:item/soulhunter_mk2"},
        ),
    ),
}

LANG_ADDITIONS: dict[str, tuple[tuple[str, dict[str, str]], ...]] = {
    "ntgl-26.4-3.1.8.jar": (
        (
            "assets/ntgl/lang/en_us.json",
            {
                "info.ntgl.header.explosive": "[ EXPLOSIVE ]",
                "info.ntgl.header.ranged": "[ RANGED ]",
                "block.ntgl.workbench_test": "Test Workbench",
                "item.ntgl.ammo_box": "Ammo Box",
                "item.ntgl.classic10mm": "Colt 6520",
                "item.ntgl.collimator_sight": "Collimator Sight",
                "item.ntgl.deathclaw_gauntlet": "Deathclaw Gauntlet",
                "item.ntgl.drum_magazine": "Drum Magazine",
                "item.ntgl.extended_magazine": "Extended Magazine",
                "item.ntgl.fatman": "Fat Man",
                "item.ntgl.flamer": "Flamer",
                "item.ntgl.frame_item": "Power Armor Frame",
                "item.ntgl.fuel": "Flamer Fuel",
                "item.ntgl.fusion_cell": "Fusion Cell",
                "item.ntgl.fusion_core": "Fusion Core",
                "item.ntgl.gatling": "Gatling Laser",
                "item.ntgl.grenade_old": "Old Grenade",
                "item.ntgl.hammer": "Sledgehammer",
                "item.ntgl.hammer_diamond": "Diamond Sledgehammer",
                "item.ntgl.hammer_stone": "Stone Sledgehammer",
                "item.ntgl.holographic_sight": "Holographic Sight",
                "item.ntgl.laser_pistol": "Laser Pistol",
                "item.ntgl.laser_rifle": "Laser Rifle",
                "item.ntgl.mini_nuke": "Mini Nuke",
                "item.ntgl.minigun": "Minigun",
                "item.ntgl.missile": "Missile",
                "item.ntgl.pipepistol": "Pipe Pistol",
                "item.ntgl.piperevolver": "Pipe Revolver",
                "item.ntgl.pistol10mm": "10mm Pistol",
                "item.ntgl.revolver": "Revolver",
                "item.ntgl.round127": "12.7mm Round",
                "item.ntgl.round22": ".22 LR Round",
                "item.ntgl.rpg": "Rocket Launcher",
                "item.ntgl.scout10mm": "10mm Scout Pistol",
                "item.ntgl.shotgun": "Shotgun",
                "item.ntgl.shotshell": "Shotgun Shell",
                "item.ntgl.t45_helmet": "T-45 Helmet",
                "item.ntgl.t45_body": "T-45 Chestplate",
                "item.ntgl.t45_left_arm": "T-45 Left Arm",
                "item.ntgl.t45_right_arm": "T-45 Right Arm",
                "item.ntgl.t45_left_leg": "T-45 Left Leg",
                "item.ntgl.t45_right_leg": "T-45 Right Leg",
                "entity.ntgl.ash_pile": "Ash Pile",
                "entity.ntgl.flying_gibs": "Gibs",
                "entity.ntgl.raider": "Raider",
                "entity.ntgl.brahmin": "Brahmin",
                "entity.ntgl.example_chassis": "Power Armor Chassis",
                "entity.ntgl.laser_projectile": "Laser Beam",
                "entity.ntgl.continuous_laser_projectile": "Continuous Laser Beam",
                "entity.ntgl.tesla_projectile": "Tesla Arc",
                "entity.ntgl.missile": "Missile",
                "entity.ntgl.arrow_like": "Arrow Projectile",
            },
        ),
    ),
    "epic-knights-26.4.jar": (
        (
            "assets/magistuarmory/lang/en_us.json",
            {
                "item.magistuarmory.cat_ears_decoration": "Cat Ears Decoration",
            },
        ),
    ),
}

CLASS_TARGETS: tuple[tuple[str, str, str], ...] = (
    # 1. TaCZ (NEVER touch GunRefitScreen!)
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/client/event/TooltipEvent.class", "tacz_tooltip"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/util/HitboxHelper.class", "tacz_hitbox"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/client/renderer/TaczRenderTypes.class", "tacz_rendertypes"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/entity/sync/core/DataHolder.class", "tacz_dataholder"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/client/model/BedrockGunModel.class", "tacz_bedrockgun"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/item/ModernKineticGunItem.class", "tacz_kineticgun"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/sound/SoundManager.class", "tacz_soundmgr"),
    ("tacz-neoforge-26.4-1.2.0-hotfix2.jar", "com/tacz/guns/client/sound/SoundPlayManager.class", "tacz_soundplay"),
    # 2. JEG
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/item/AnimatedGunItem.class", "jeg_animgun"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/item/GunItem.class", "jeg_gunitem"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/network/NetworkHandler.class", "jeg_network"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/vehicle/entity/base/VehicleEntity.class", "jeg_vehicle"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/vehicle/projectile/VehicleDecoyEntity.class", "jeg_decoy"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/client/ClientHudRenderer.class", "jeg_hud"),
    ("jegn-1.8.5+neoforge26.4.jar", "ttv/migami/jeg/advancement/GameplayActions.class", "jeg_actions"),
    # 3. NTGL
    ("ntgl-26.4-3.1.8.jar", "com/nukateam/ntgl/common/foundation/item/WeaponItem.class", "ntgl_weaponitem"),
    ("ntgl-26.4-3.1.8.jar", "com/nukateam/ntgl/common/util/managers/BoundingBoxManager.class", "ntgl_bbox"),
    # 4. PointBlank
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/inventory/CraftingContainerMenu.class", "pb_craftingmenu"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/entity/GenericThrowableProjectile.class", "pb_throwable"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/entity/SlowProjectile.class", "pb_slowproj"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/feature/Features.class", "pb_features"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/client/GunClientState.class", "pb_gunstate"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/client/controller/GunStateAnimationController.class", "pb_animctrl"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/client/render/GunItemRenderer.class", "pb_gunrenderer"),
    ("pointblank-neoforge-26.4-2.2.0.jar", "com/vicmatskiv/pointblank/client/gui/GunItemOverlay.class", "pb_hud"),
    # 5. BetterCombat-Suite
    ("BetterCombat-Suite-26.4.jar", "net/bettercombat/client/collision/TargetFinder.class", "bc_targetfinder"),
    ("BetterCombat-Suite-26.4.jar", "net/bettercombat/network/Packets$AttackAnimation.class", "bc_packet"),
    # 6. Epic Knights
    ("epic-knights-26.4.jar", "com/magistuarmory/client/render/PatternLayer.class", "ek_pattern"),
    ("epic-knights-26.4.jar", "com/magistuarmory/client/render/entity/layer/HorseArmorDecorationLayer.class", "ek_horse"),
    ("epic-knights-26.4.jar", "com/magistuarmory/client/render/tileentity/HeraldryItemStackRenderer.class", "ek_heraldry"),
    ("epic-knights-26.4.jar", "com/magistuarmory/client/render/tileentity/PaviseBlockRenderer.class", "ek_pavise"),
    ("epic-knights-26.4.jar", "com/magistuarmory/item/MedievalWeaponItem.class", "ek_weapon"),
    ("epic-knights-26.4.jar", "com/magistuarmory/item/armor/KnightItem.class", "ek_knight"),
    # 7. Armor of the Ages
    ("armoroftheages-neoforge-26.4-1.8.0.jar", "org/dawnoftime/armoroftheages/ArmorSetEffectHandler.class", "aota_seteffect"),
)

# Guard against accidentally targeting GunRefitScreen
assert all("GunRefitScreen" not in entry for _, entry, _ in CLASS_TARGETS)


JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS50Jar16 {
    static final String MARKER_FIELD = "$s50$jar16Patched";

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static void ensureField(ClassNode cn, int access, String name, String desc, Object initVal) {
        if (!hasField(cn, name, desc)) {
            cn.fields.add(new FieldNode(access, name, desc, null, initVal));
        }
    }

    static boolean hasMarker(ClassNode cn) {
        return hasField(cn, MARKER_FIELD, "Z");
    }

    static void addMarker(ClassNode cn) {
        ensureField(cn,
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER_FIELD, "Z", Boolean.TRUE);
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void resetMethodBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.maxStack = 0;
        mn.maxLocals = 0;
    }

    static void appendStaticInit(ClassNode cn, InsnList initInsns) {
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initInsns);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initInsns);
        }
    }

    static void addLazyEnumCache(ClassNode cn, String fieldName, String helperName, String enumInternal) {
        String arrDesc = "[L" + enumInternal + ";";
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            fieldName, arrDesc, null);
        if (!hasMethod(cn, helperName, "()" + arrDesc)) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, "()" + arrDesc, null, null);
            LabelNode done = new LabelNode();
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, arrDesc));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, done));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumInternal, "values", "()" + arrDesc, false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, arrDesc));
            h.instructions.add(done);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{arrDesc}));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
    }

    static int replaceEnumValuesInMethod(ClassNode cn, MethodNode mn, String enumInternal, String helperName) {
        String arrDesc = "[L" + enumInternal + ";";
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && enumInternal.equals(mi.owner)
                && "values".equals(mi.name)
                && ("()" + arrDesc).equals(mi.desc)) {
                mi.owner = cn.name;
                mi.name = helperName;
                replaced++;
            }
        }
        return replaced;
    }

    static AbstractInsnNode findLastReturn(MethodNode mn, int returnOpcode) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == returnOpcode) found = n;
        }
        if (found == null) throw new IllegalStateException("Missing return " + returnOpcode + " in " + mn.name);
        return found;
    }

    static void ensureEmptyArgsField(ClassNode cn, String fieldName) {
        if (!hasField(cn, fieldName, "[Ljava/lang/Object;")) {
            ensureField(cn,
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                fieldName, "[Ljava/lang/Object;", null);
            InsnList init = new InsnList();
            init.add(new InsnNode(Opcodes.ICONST_0));
            init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "[Ljava/lang/Object;"));
            appendStaticInit(cn, init);
        }
    }

    // ==================== 1. TACZ ====================

    static boolean patchTaczTooltip(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "onTooltip", "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V");
        LabelNode lRet = new LabelNode();
        LabelNode lBody = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tacz/guns/config/ClientConfig", "CLIENT_CONFIG_SPEC",
            "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tacz/guns/config/ClientConfig", "CLIENT_CONFIG_SPEC",
            "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec",
            "isLoaded", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tacz/guns/config/client/RenderConfig",
            "ENABLE_TACZ_ID_IN_TOOLTIP", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;"));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lBody));
        guard.add(lRet);
        guard.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"}, 0, new Object[]{}));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lBody);
        guard.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"}, 0, new Object[]{}));
        mn.instructions.insert(guard);
        addMarker(cn);
        return true;
    }

    static boolean patchTaczHitbox(ClassNode cn) {
        if (hasMarker(cn)) return false;
        String[] syncMethods = {
            "onPlayerTick:(Lnet/minecraft/world/entity/player/Player;)V",
            "onPlayerLoggedOut:(Lnet/minecraft/world/entity/player/Player;)V",
            "getPlayerVelocity:(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/phys/Vec3;",
            "getBoundingBox:(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/phys/AABB;",
            "getVelocity:(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/phys/Vec3;"
        };
        for (String sig : syncMethods) {
            int idx = sig.indexOf(':');
            MethodNode m = reqMethod(cn, sig.substring(0, idx), sig.substring(idx + 1));
            m.access |= Opcodes.ACC_SYNCHRONIZED;
        }

        // Rewrite getPlayerVelocity: read-only get(), return Vec3.ZERO on null/size<=1
        MethodNode gpv = reqMethod(cn, "getPlayerVelocity",
            "(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/phys/Vec3;");
        resetMethodBody(gpv);
        LabelNode gpvZero = new LabelNode();
        InsnList gi = gpv.instructions;
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PLAYER_POSITION", "Ljava/util/WeakHashMap;"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/LinkedList"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new JumpInsnNode(Opcodes.IFNULL, gpvZero));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "size", "()I", false));
        gi.add(new InsnNode(Opcodes.ICONST_1));
        gi.add(new JumpInsnNode(Opcodes.IF_ICMPLE, gpvZero));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "getFirst", "()Ljava/lang/Object;", false));
        gi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/Vec3"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "getLast", "()Ljava/lang/Object;", false));
        gi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/Vec3"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
        gi.add(new InsnNode(Opcodes.DUP));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        gi.add(new InsnNode(Opcodes.DSUB));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        gi.add(new InsnNode(Opcodes.DSUB));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        gi.add(new InsnNode(Opcodes.DSUB));
        gi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(gpvZero);
        gi.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/minecraft/world/entity/player/Player", "java/util/LinkedList"}, 0, new Object[]{}));
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/phys/Vec3", "ZERO", "Lnet/minecraft/world/phys/Vec3;"));
        gi.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite getBoundingBox(Player, int): single get() + non-empty guard
        MethodNode gbb = reqMethod(cn, "getBoundingBox",
            "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/phys/AABB;");
        resetMethodBody(gbb);
        LabelNode gbbFallback = new LabelNode();
        InsnList bi = gbb.instructions;
        bi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PLAYER_HITBOXES", "Ljava/util/WeakHashMap;"));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        bi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/LinkedList"));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new JumpInsnNode(Opcodes.IFNULL, gbbFallback));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "size", "()I", false));
        bi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        bi.add(new JumpInsnNode(Opcodes.IFLE, gbbFallback));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        bi.add(new InsnNode(Opcodes.I2L));
        bi.add(new InsnNode(Opcodes.ICONST_0));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        bi.add(new InsnNode(Opcodes.ICONST_1));
        bi.add(new InsnNode(Opcodes.ISUB));
        bi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
        bi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "get", "(I)Ljava/lang/Object;", false));
        bi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/AABB"));
        bi.add(new InsnNode(Opcodes.ARETURN));
        bi.add(gbbFallback);
        bi.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"net/minecraft/world/entity/player/Player", Opcodes.INTEGER, "java/util/LinkedList"},
            0, new Object[]{}));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
            "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        bi.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite getVelocity(Player, int): single get() + non-empty guard
        MethodNode gv = reqMethod(cn, "getVelocity",
            "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/phys/Vec3;");
        resetMethodBody(gv);
        LabelNode gvFallback = new LabelNode();
        InsnList vi = gv.instructions;
        vi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "PLAYER_VELOCITY", "Ljava/util/WeakHashMap;"));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        vi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/LinkedList"));
        vi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new JumpInsnNode(Opcodes.IFNULL, gvFallback));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "size", "()I", false));
        vi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vi.add(new JumpInsnNode(Opcodes.IFLE, gvFallback));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        vi.add(new InsnNode(Opcodes.I2L));
        vi.add(new InsnNode(Opcodes.ICONST_0));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vi.add(new InsnNode(Opcodes.ICONST_1));
        vi.add(new InsnNode(Opcodes.ISUB));
        vi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
        vi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        vi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedList", "get", "(I)Ljava/lang/Object;", false));
        vi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/Vec3"));
        vi.add(new InsnNode(Opcodes.ARETURN));
        vi.add(gvFallback);
        vi.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"net/minecraft/world/entity/player/Player", Opcodes.INTEGER, "java/util/LinkedList"},
            0, new Object[]{}));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getPlayerVelocity",
            "(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/phys/Vec3;", false));
        vi.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return true;
    }

    static void patchTaczRenderTypeGetter(ClassNode cn, String name, String desc, Object[] paramLocals) {
        MethodNode mn = reqMethod(cn, name, desc);
        // Find makeConcatWithConstants indy (producing key String) and apply indy (capturing lambda)
        InvokeDynamicInsnNode concatIndy = null;
        InvokeDynamicInsnNode lambdaIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy) {
                if ("makeConcatWithConstants".equals(indy.name)) concatIndy = indy;
                else if ("apply".equals(indy.name)) lambdaIndy = indy;
            }
        }
        if (concatIndy == null || lambdaIndy == null) {
            throw new IllegalStateException("Unexpected bytecode in TaczRenderTypes." + name);
        }
        // Stack right after concatIndy is: [Map CACHE, String key].
        // Store key in local `keySlot`, pop CACHE, do CACHE.get(key), return if non-null, else reload CACHE & key!
        int keySlot = paramLocals.length;
        int hitSlot = keySlot + 1;
        LabelNode miss = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(Opcodes.ASTORE, keySlot)); // stack: [CACHE]
        fast.add(new InsnNode(Opcodes.DUP));                // stack: [CACHE, CACHE]
        fast.add(new VarInsnNode(Opcodes.ALOAD, keySlot));  // stack: [CACHE, CACHE, key]
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        fast.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/rendertype/RenderType"));
        fast.add(new VarInsnNode(Opcodes.ASTORE, hitSlot)); // stack: [CACHE]
        fast.add(new VarInsnNode(Opcodes.ALOAD, hitSlot));
        fast.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        fast.add(new InsnNode(Opcodes.POP)); // pop CACHE
        fast.add(new VarInsnNode(Opcodes.ALOAD, hitSlot));
        fast.add(new InsnNode(Opcodes.ARETURN));
        fast.add(miss);
        Object[] localsAtMiss = Arrays.copyOf(paramLocals, paramLocals.length + 2);
        localsAtMiss[keySlot] = "java/lang/String";
        localsAtMiss[hitSlot] = "net/minecraft/client/renderer/rendertype/RenderType";
        fast.add(new FrameNode(Opcodes.F_FULL, localsAtMiss.length, localsAtMiss,
            1, new Object[]{"java/util/Map"}));
        fast.add(new VarInsnNode(Opcodes.ALOAD, keySlot));  // restore stack: [CACHE, key]
        mn.instructions.insert(concatIndy, fast);
    }

    static boolean patchTaczRenderTypes(ClassNode cn) {
        if (hasMarker(cn)) return false;
        patchTaczRenderTypeGetter(cn, "laserBeam",
            "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/rendertype/RenderType;",
            new Object[]{"net/minecraft/resources/Identifier"});
        patchTaczRenderTypeGetter(cn, "stencilOcularWrite",
            "(Lnet/minecraft/resources/Identifier;I)Lnet/minecraft/client/renderer/rendertype/RenderType;",
            new Object[]{"net/minecraft/resources/Identifier", Opcodes.INTEGER});
        patchTaczRenderTypeGetter(cn, "stencilCircleInvert",
            "(I)Lnet/minecraft/client/renderer/rendertype/RenderType;",
            new Object[]{Opcodes.INTEGER});
        patchTaczRenderTypeGetter(cn, "stencilEqual",
            "(Lnet/minecraft/resources/Identifier;IZ)Lnet/minecraft/client/renderer/rendertype/RenderType;",
            new Object[]{"net/minecraft/resources/Identifier", Opcodes.INTEGER, Opcodes.INTEGER});
        patchTaczRenderTypeGetter(cn, "stencilGunBody",
            "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/rendertype/RenderType;",
            new Object[]{"net/minecraft/resources/Identifier"});
        addMarker(cn);
        return true;
    }

    static void rewriteDataHolderGather(ClassNode cn, String methodName, boolean onlyDirty) {
        MethodNode mn = reqMethod(cn, methodName, "()Ljava/util/List;");
        resetMethodBody(mn);
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "dataMap", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/tacz/guns/entity/sync/core/DataEntry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        if (onlyDirty) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/entity/sync/core/DataEntry", "isDirty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/entity/sync/core/DataEntry", "getKey",
            "()Lcom/tacz/guns/entity/sync/core/SyncedDataKey;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/entity/sync/core/SyncedDataKey", "syncMode",
            "()Lcom/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode", "NONE",
            "Lcom/tacz/guns/entity/sync/core/SyncedDataKey$SyncMode;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(next);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{cn.name, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static boolean patchTaczDataHolder(ClassNode cn) {
        if (hasMarker(cn)) return false;
        rewriteDataHolderGather(cn, "gatherDirty", true);
        rewriteDataHolderGather(cn, "gatherAll", false);
        addMarker(cn);
        return true;
    }

    static boolean patchTaczBedrockGun(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "render",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/item/ItemStack;"
            + "Lnet/minecraft/world/item/ItemDisplayContext;Lnet/minecraft/client/renderer/rendertype/RenderType;"
            + "IIFFFFLcom/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource;)V");
        addLazyEnumCache(cn, "$s50$attachmentTypes", "$s50$getAttachmentTypes", "com/tacz/guns/api/item/attachment/AttachmentType");
        int n = replaceEnumValuesInMethod(cn, mn, "com/tacz/guns/api/item/attachment/AttachmentType", "$s50$getAttachmentTypes");
        if (n == 0) throw new IllegalStateException("No AttachmentType.values() in BedrockGunModel.render");
        addMarker(cn);
        return true;
    }

    static boolean patchTaczKineticGun(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "defaultTickReload",
            "(Lcom/tacz/guns/item/ModernKineticGunScriptAPI;)Lcom/tacz/guns/api/entity/ReloadState;");
        addLazyEnumCache(cn, "$s50$reloadStates", "$s50$getReloadStates", "com/tacz/guns/api/entity/ReloadState$StateType");
        int n = replaceEnumValuesInMethod(cn, mn, "com/tacz/guns/api/entity/ReloadState$StateType", "$s50$getReloadStates");
        if (n == 0) throw new IllegalStateException("No ReloadState$StateType.values() in defaultTickReload");
        addMarker(cn);
        return true;
    }

    static boolean patchTaczSoundMgr(ClassNode cn) {
        if (hasMarker(cn)) return false;
        ensureField(cn, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "$s50$EMPTY_PAYLOADS", "[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;", null);
        InsnList ci = new InsnList();
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$EMPTY_PAYLOADS",
            "[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;"));
        appendStaticInit(cn, ci);

        MethodNode mn = reqMethod(cn, "sendSoundToNearby",
            "(Lnet/minecraft/world/entity/LivingEntity;ILnet/minecraft/resources/Identifier;"
            + "Lnet/minecraft/resources/Identifier;Ljava/lang/String;FF)V");
        resetMethodBody(mn);
        // params: 0=entity, 1=distance, 2=gunId, 3=gunDisplayId, 4=soundName, 5=volume, 6=pitch
        // locals: 7=lvl/ServerLevel, 8=BlockPos, 9=ServerMessageSound, 10=List<ServerPlayer>,
        //         11=n, 12=i, 13=selfId, 14..15=maxDistSq, 16..17=px, 18..19=py, 20..21=pz, 22=player
        LabelNode retLbl = new LabelNode();
        LabelNode loopLbl = new LabelNode();
        LabelNode nextLbl = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerChunkCache",
            "chunkMap", "Lnet/minecraft/server/level/ChunkMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos",
            "containing", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ChunkMap",
            "getPlayers", "(Lnet/minecraft/world/level/ChunkPos;Z)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFLE, retLbl));
        // Build packet only when players list non-empty
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "getId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/tacz/guns/network/message/ServerMessageSound"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new VarInsnNode(Opcodes.FLOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/tacz/guns/network/message/ServerMessageSound", "<init>",
            "(ILnet/minecraft/resources/Identifier;Lnet/minecraft/resources/Identifier;Ljava/lang/String;FFI)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        // maxDistSq = (double)(distance * distance)
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.DSTORE, 20));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        Object[] loopLocals = new Object[]{
            "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER,
            "net/minecraft/resources/Identifier", "net/minecraft/resources/Identifier",
            "java/lang/String", Opcodes.FLOAT, Opcodes.FLOAT,
            "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
            "com/tacz/guns/network/message/ServerMessageSound", "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
        };
        il.add(loopLbl);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, nextLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new VarInsnNode(Opcodes.DLOAD, 18));
        il.add(new VarInsnNode(Opcodes.DLOAD, 20));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "distanceToSqr", "(DDD)D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 14));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, nextLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$EMPTY_PAYLOADS",
            "[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
            "sendToPlayer",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;"
            + "[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        il.add(nextLbl);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopLbl));
        il.add(retLbl);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            "net/minecraft/world/entity/LivingEntity", Opcodes.INTEGER,
            "net/minecraft/resources/Identifier", "net/minecraft/resources/Identifier",
            "java/lang/String", Opcodes.FLOAT, Opcodes.FLOAT
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchTaczSoundPlay(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "hasTaczSoundResource",
            "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/resources/Identifier;)Z");
        resetMethodBody(mn);
        LabelNode hitLbl = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SOUND_RESOURCE_EXISTS_CACHE", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hitLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$hasTaczSoundResource$0",
            "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/resources/Identifier;)Ljava/lang/Boolean;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SOUND_RESOURCE_EXISTS_CACHE", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(hitLbl);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/client/Minecraft", "net/minecraft/resources/Identifier", "java/lang/Boolean"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn);
        return true;
    }

    // ==================== 2. JEG ====================

    static boolean patchJegAnimGun(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int vf = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        ensureField(cn, vf, "$s50$aimGet", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$poseForGun", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$poseCanSprint", "Ljava/lang/reflect/Method;", null);
        String emptyField = hasField(cn, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;") ? "$oalgo$EMPTY_ARGS" : "$s50$EMPTY_ARGS";
        ensureEmptyArgsField(cn, emptyField);

        // 1) isClientAiming()Z
        MethodNode m1 = reqMethod(cn, "isClientAiming", "()Z");
        resetMethodBody(m1);
        LabelNode t1s = new LabelNode(), t1e = new LabelNode(), t1h = new LabelNode(), m1Have = new LabelNode();
        InsnList il = m1.instructions;
        il.add(t1s);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$aimGet", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, m1Have)); // branch only if need init -> actually invert!
        // Let's write cleanly: if (mGet == null || mIs == null) { init }
        m1.instructions.clear();
        LabelNode m1Ready = new LabelNode();
        LabelNode m1Init = new LabelNode();
        il.add(t1s);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$aimGet", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, m1Init));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, m1Ready));
        il.add(m1Init);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"java/lang/reflect/Method", "java/lang/reflect/Method"}, 0, new Object[]{}));
        il.add(new LdcInsnNode("ttv.migami.jeg.client.handler.AimingHandler"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName",
            "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("get"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$aimGet", "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("isAiming"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;"));
        il.add(m1Ready);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"java/lang/reflect/Method", "java/lang/reflect/Method"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(t1e);
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(t1h);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1,
            new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        m1.tryCatchBlocks.add(new TryCatchBlockNode(t1s, t1e, t1h, "java/lang/ReflectiveOperationException"));

        // 2) canApplySprintingAnimation(ItemStack)Z
        MethodNode m2 = reqMethod(cn, "canApplySprintingAnimation", "(Lnet/minecraft/world/item/ItemStack;)Z");
        resetMethodBody(m2);
        LabelNode notGun = new LabelNode(), t2s = new LabelNode(), t2e = new LabelNode(),
            t2h = new LabelNode(), m2Init = new LabelNode(), m2Ready = new LabelNode();
        InsnList i2 = m2.instructions;
        i2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "getItem", "()Lnet/minecraft/world/item/Item;", false));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 1));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i2.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
        i2.add(new JumpInsnNode(Opcodes.IFEQ, notGun));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i2.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 2));
        i2.add(t2s);
        i2.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$poseForGun", "Ljava/lang/reflect/Method;"));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 3));
        i2.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$poseCanSprint", "Ljava/lang/reflect/Method;"));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 4));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        i2.add(new JumpInsnNode(Opcodes.IFNULL, m2Init));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 4));
        i2.add(new JumpInsnNode(Opcodes.IFNONNULL, m2Ready));
        i2.add(m2Init);
        i2.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", cn.name,
            "java/lang/reflect/Method", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        i2.add(new LdcInsnNode("ttv.migami.jeg.client.render.gun.GunPoseProfile"));
        i2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName",
            "(Ljava/lang/String;)Ljava/lang/Class;", false));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 5));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 5));
        i2.add(new LdcInsnNode("forGun"));
        i2.add(new InsnNode(Opcodes.ICONST_1));
        i2.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        i2.add(new InsnNode(Opcodes.DUP));
        i2.add(new InsnNode(Opcodes.ICONST_0));
        i2.add(new LdcInsnNode(Type.getObjectType("net/minecraft/resources/Identifier")));
        i2.add(new InsnNode(Opcodes.AASTORE));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        i2.add(new InsnNode(Opcodes.DUP));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 3));
        i2.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$poseForGun", "Ljava/lang/reflect/Method;"));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 5));
        i2.add(new LdcInsnNode("canApplySprintingAnimation"));
        i2.add(new InsnNode(Opcodes.ICONST_0));
        i2.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        i2.add(new InsnNode(Opcodes.DUP));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 4));
        i2.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$poseCanSprint", "Ljava/lang/reflect/Method;"));
        i2.add(m2Ready);
        i2.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", cn.name,
            "java/lang/reflect/Method", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 3));
        i2.add(new InsnNode(Opcodes.ACONST_NULL));
        i2.add(new InsnNode(Opcodes.ICONST_1));
        i2.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        i2.add(new InsnNode(Opcodes.DUP));
        i2.add(new InsnNode(Opcodes.ICONST_0));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 2));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getStats", "()Lttv/migami/jeg/gun/GunStats;", false));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "ttv/migami/jeg/gun/GunStats", "id",
            "()Lnet/minecraft/resources/Identifier;", false));
        i2.add(new InsnNode(Opcodes.AASTORE));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 5));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 4));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 5));
        i2.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        i2.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        i2.add(t2e);
        i2.add(new InsnNode(Opcodes.IRETURN));
        i2.add(t2h);
        i2.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item", cn.name
        }, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        i2.add(new InsnNode(Opcodes.POP));
        i2.add(notGun);
        i2.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item"
        }, 0, new Object[]{}));
        i2.add(new InsnNode(Opcodes.ICONST_0));
        i2.add(new InsnNode(Opcodes.IRETURN));
        m2.tryCatchBlocks.add(new TryCatchBlockNode(t2s, t2e, t2h, "java/lang/ReflectiveOperationException"));

        addMarker(cn);
        return true;
    }

    static void emitCachedMcGetInstance(ClassNode cn, MethodNode mn, String fieldName, String emptyField) {
        resetMethodBody(mn);
        LabelNode ts = new LabelNode(), te = new LabelNode(), th = new LabelNode(), ready = new LabelNode();
        InsnList il = mn.instructions;
        il.add(ts);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/lang/reflect/Method;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, ready));
        il.add(new LdcInsnNode("net.minecraft.client.Minecraft"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName",
            "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("getInstance"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Ljava/lang/reflect/Method;"));
        il.add(ready);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/reflect/Method"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(te);
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(th);
        il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1,
            new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(ts, te, th, "java/lang/ReflectiveOperationException"));
    }

    static boolean patchJegGunItem(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int vf = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        ensureEmptyArgsField(cn, "$s50$EMPTY_ARGS");
        ensureField(cn, vf, "$s50$mcGetInst", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$mcPlayer", "Ljava/lang/reflect/Field;", null);
        ensureField(cn, vf, "$s50$mcOptions", "Ljava/lang/reflect/Field;", null);
        ensureField(cn, vf, "$s50$optGetCamType", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$camIsFP", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$fpMuzzlePos", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$calcTrail", "Ljava/lang/reflect/Method;", null);

        // 1) minecraftInstance()
        emitCachedMcGetInstance(cn, reqMethod(cn, "minecraftInstance", "()Ljava/lang/Object;"),
            "$s50$mcGetInst", "$s50$EMPTY_ARGS");

        // 2) isLocalClientPlayer(Player)
        MethodNode mLoc = reqMethod(cn, "isLocalClientPlayer", "(Lnet/minecraft/world/entity/player/Player;)Z");
        resetMethodBody(mLoc);
        LabelNode locFalse = new LabelNode(), locTs = new LabelNode(), locTe = new LabelNode(),
            locTh = new LabelNode(), locReady = new LabelNode();
        InsnList il = mLoc.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "minecraftInstance", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, locFalse));
        il.add(locTs);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$mcPlayer", "Ljava/lang/reflect/Field;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, locReady));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("player"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField",
            "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$mcPlayer", "Ljava/lang/reflect/Field;"));
        il.add(locReady);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/entity/player/Player", "java/lang/Object", "java/lang/reflect/Field"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, locFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(locTe);
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(locTh);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/entity/player/Player", "java/lang/Object"
        }, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(locFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/entity/player/Player", "java/lang/Object"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mLoc.tryCatchBlocks.add(new TryCatchBlockNode(locTs, locTe, locTh, "java/lang/ReflectiveOperationException"));

        // 3) isFirstPersonCamera()Z
        MethodNode mFp = reqMethod(cn, "isFirstPersonCamera", "()Z");
        resetMethodBody(mFp);
        LabelNode fpFalse = new LabelNode(), fpTs = new LabelNode(), fpTe = new LabelNode(), fpTh = new LabelNode();
        LabelNode fpOptReady = new LabelNode(), fpCamReady = new LabelNode(), fpIsReady = new LabelNode();
        InsnList fi = mFp.instructions;
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "minecraftInstance", "()Ljava/lang/Object;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, fpFalse));
        fi.add(fpTs);
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$mcOptions", "Ljava/lang/reflect/Field;"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new JumpInsnNode(Opcodes.IFNONNULL, fpOptReady));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        fi.add(new LdcInsnNode("options"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField",
            "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        fi.add(new InsnNode(Opcodes.DUP));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fi.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$mcOptions", "Ljava/lang/reflect/Field;"));
        fi.add(fpOptReady);
        fi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/reflect/Field"}, 0, new Object[]{}));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 2)); // options
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$optGetCamType", "Ljava/lang/reflect/Method;"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new JumpInsnNode(Opcodes.IFNONNULL, fpCamReady));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        fi.add(new LdcInsnNode("getCameraType"));
        fi.add(new InsnNode(Opcodes.ICONST_0));
        fi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        fi.add(new InsnNode(Opcodes.DUP));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fi.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$optGetCamType", "Ljava/lang/reflect/Method;"));
        fi.add(fpCamReady);
        fi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "java/lang/Object", "java/lang/reflect/Field", "java/lang/Object", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$EMPTY_ARGS", "[Ljava/lang/Object;"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 4)); // cameraType
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$camIsFP", "Ljava/lang/reflect/Method;"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fi.add(new JumpInsnNode(Opcodes.IFNONNULL, fpIsReady));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        fi.add(new LdcInsnNode("isFirstPerson"));
        fi.add(new InsnNode(Opcodes.ICONST_0));
        fi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        fi.add(new InsnNode(Opcodes.DUP));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        fi.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$camIsFP", "Ljava/lang/reflect/Method;"));
        fi.add(fpIsReady);
        fi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "java/lang/Object", "java/lang/reflect/Field", "java/lang/Object",
            "java/lang/reflect/Method", "java/lang/Object", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$EMPTY_ARGS", "[Ljava/lang/Object;"));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals",
            "(Ljava/lang/Object;)Z", false));
        fi.add(fpTe);
        fi.add(new InsnNode(Opcodes.IRETURN));
        fi.add(fpTh);
        fi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 1,
            new Object[]{"java/lang/ReflectiveOperationException"}));
        fi.add(new InsnNode(Opcodes.POP));
        fi.add(fpFalse);
        fi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        fi.add(new InsnNode(Opcodes.ICONST_0));
        fi.add(new InsnNode(Opcodes.IRETURN));
        mFp.tryCatchBlocks.add(new TryCatchBlockNode(fpTs, fpTe, fpTh, "java/lang/ReflectiveOperationException"));

        // 4) currentFirstPersonMuzzlePosition(Player, ItemStack)Vec3
        MethodNode mMuz = reqMethod(cn, "currentFirstPersonMuzzlePosition",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/phys/Vec3;");
        resetMethodBody(mMuz);
        LabelNode mts = new LabelNode(), mte = new LabelNode(), mth = new LabelNode(), mReady = new LabelNode(), mNull = new LabelNode();
        InsnList mi = mMuz.instructions;
        mi.add(mts);
        mi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$fpMuzzlePos", "Ljava/lang/reflect/Method;"));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mi.add(new JumpInsnNode(Opcodes.IFNONNULL, mReady));
        mi.add(new LdcInsnNode("net.minecraft.client.player.LocalPlayer"));
        mi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mi.add(new LdcInsnNode("ttv.migami.jeg.client.GunClientEvents"));
        mi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        mi.add(new LdcInsnNode("getCurrentFirstPersonMuzzlePosition"));
        mi.add(new InsnNode(Opcodes.ICONST_2));
        mi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new InsnNode(Opcodes.ICONST_0));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mi.add(new InsnNode(Opcodes.AASTORE));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new InsnNode(Opcodes.ICONST_1));
        mi.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/item/ItemStack")));
        mi.add(new InsnNode(Opcodes.AASTORE));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mi.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$fpMuzzlePos", "Ljava/lang/reflect/Method;"));
        mi.add(mReady);
        mi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mi.add(new InsnNode(Opcodes.ACONST_NULL));
        mi.add(new InsnNode(Opcodes.ICONST_2));
        mi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new InsnNode(Opcodes.ICONST_0));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mi.add(new InsnNode(Opcodes.AASTORE));
        mi.add(new InsnNode(Opcodes.DUP));
        mi.add(new InsnNode(Opcodes.ICONST_1));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mi.add(new InsnNode(Opcodes.AASTORE));
        mi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        mi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/phys/Vec3"));
        mi.add(new JumpInsnNode(Opcodes.IFEQ, mNull));
        mi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/Vec3"));
        mi.add(mte);
        mi.add(new InsnNode(Opcodes.ARETURN));
        mi.add(mth);
        mi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack"
        }, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        mi.add(new InsnNode(Opcodes.POP));
        mi.add(mNull);
        mi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        mi.add(new InsnNode(Opcodes.ACONST_NULL));
        mi.add(new InsnNode(Opcodes.ARETURN));
        mMuz.tryCatchBlocks.add(new TryCatchBlockNode(mts, mte, mth, "java/lang/ReflectiveOperationException"));

        // 5) calculateInstantTrail(Vec3, Vec3, GunStats, Player)V
        MethodNode mTr = reqMethod(cn, "calculateInstantTrail",
            "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;"
            + "Lttv/migami/jeg/gun/GunStats;Lnet/minecraft/world/entity/player/Player;)V");
        resetMethodBody(mTr);
        LabelNode tts = new LabelNode(), tte = new LabelNode(), tth = new LabelNode(), tReady = new LabelNode(), tRet = new LabelNode();
        InsnList ti = mTr.instructions;
        ti.add(tts);
        ti.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$calcTrail", "Ljava/lang/reflect/Method;"));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ti.add(new JumpInsnNode(Opcodes.IFNONNULL, tReady));
        ti.add(new LdcInsnNode("ttv.migami.jeg.client.BulletTrailCalculator"));
        ti.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        ti.add(new LdcInsnNode("calculateInstantTrail"));
        ti.add(new InsnNode(Opcodes.ICONST_4));
        ti.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/phys/Vec3")));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_1));
        ti.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/phys/Vec3")));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_2));
        ti.add(new LdcInsnNode(Type.getObjectType("ttv/migami/jeg/gun/GunStats")));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_3));
        ti.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/player/Player")));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ti.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$calcTrail", "Ljava/lang/reflect/Method;"));
        ti.add(tReady);
        ti.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/Vec3",
            "ttv/migami/jeg/gun/GunStats", "net/minecraft/world/entity/player/Player",
            "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ti.add(new InsnNode(Opcodes.ACONST_NULL));
        ti.add(new InsnNode(Opcodes.ICONST_4));
        ti.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_1));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_2));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new InsnNode(Opcodes.ICONST_3));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ti.add(new InsnNode(Opcodes.AASTORE));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(tte);
        ti.add(new JumpInsnNode(Opcodes.GOTO, tRet));
        ti.add(tth);
        ti.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/Vec3",
            "ttv/migami/jeg/gun/GunStats", "net/minecraft/world/entity/player/Player"
        }, 1, new Object[]{"java/lang/ReflectiveOperationException"}));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(tRet);
        ti.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/Vec3",
            "ttv/migami/jeg/gun/GunStats", "net/minecraft/world/entity/player/Player"
        }, 0, new Object[]{}));
        ti.add(new InsnNode(Opcodes.RETURN));
        mTr.tryCatchBlocks.add(new TryCatchBlockNode(tts, tte, tth, "java/lang/ReflectiveOperationException"));

        addMarker(cn);
        return true;
    }

    static boolean patchJegNetwork(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int vf = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        ensureEmptyArgsField(cn, "$s50$EMPTY_ARGS");
        ensureField(cn, vf, "$s50$mcGetInst", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$mcLevel", "Ljava/lang/reflect/Field;", null);
        ensureField(cn, vf, "$s50$mcGetConn", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$connSend", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$connClass", "Ljava/lang/Class;", null);
        ensureField(cn, vf, "$s50$aimGet", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;", null);

        // 1) minecraftInstance()
        emitCachedMcGetInstance(cn, reqMethod(cn, "minecraftInstance", "()Ljava/lang/Object;"),
            "$s50$mcGetInst", "$s50$EMPTY_ARGS");

        // 2) clientLevel()
        MethodNode mLvl = reqMethod(cn, "clientLevel", "()Ljava/lang/Object;");
        resetMethodBody(mLvl);
        LabelNode lNull = new LabelNode(), lts = new LabelNode(), lte = new LabelNode(), lth = new LabelNode(), lReady = new LabelNode();
        InsnList li = mLvl.instructions;
        li.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "minecraftInstance", "()Ljava/lang/Object;", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 0));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        li.add(lts);
        li.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$mcLevel", "Ljava/lang/reflect/Field;"));
        li.add(new VarInsnNode(Opcodes.ASTORE, 1));
        li.add(new VarInsnNode(Opcodes.ALOAD, 1));
        li.add(new JumpInsnNode(Opcodes.IFNONNULL, lReady));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        li.add(new LdcInsnNode("level"));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField",
            "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        li.add(new InsnNode(Opcodes.DUP));
        li.add(new VarInsnNode(Opcodes.ASTORE, 1));
        li.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$mcLevel", "Ljava/lang/reflect/Field;"));
        li.add(lReady);
        li.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/reflect/Field"}, 0, new Object[]{}));
        li.add(new VarInsnNode(Opcodes.ALOAD, 1));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        li.add(lte);
        li.add(new InsnNode(Opcodes.ARETURN));
        li.add(lth);
        li.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 1,
            new Object[]{"java/lang/ReflectiveOperationException"}));
        li.add(new InsnNode(Opcodes.POP));
        li.add(lNull);
        li.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
        li.add(new InsnNode(Opcodes.ACONST_NULL));
        li.add(new InsnNode(Opcodes.ARETURN));
        mLvl.tryCatchBlocks.add(new TryCatchBlockNode(lts, lte, lth, "java/lang/ReflectiveOperationException"));

        // 3) clientAiming()
        MethodNode mAim = reqMethod(cn, "clientAiming", "()Z");
        resetMethodBody(mAim);
        LabelNode ats = new LabelNode(), ate = new LabelNode(), ath = new LabelNode(), aInit = new LabelNode(), aReady = new LabelNode();
        InsnList ai = mAim.instructions;
        ai.add(ats);
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$aimGet", "Ljava/lang/reflect/Method;"));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;"));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aInit));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new JumpInsnNode(Opcodes.IFNONNULL, aReady));
        ai.add(aInit);
        ai.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/reflect/Method", "java/lang/reflect/Method"}, 0, new Object[]{}));
        ai.add(new LdcInsnNode("ttv.migami.jeg.client.handler.AimingHandler"));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new LdcInsnNode("get"));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ai.add(new InsnNode(Opcodes.DUP));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ai.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$aimGet", "Ljava/lang/reflect/Method;"));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new LdcInsnNode("isAiming"));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        ai.add(new InsnNode(Opcodes.DUP));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ai.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$aimIsAiming", "Ljava/lang/reflect/Method;"));
        ai.add(aReady);
        ai.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/reflect/Method", "java/lang/reflect/Method"}, 0, new Object[]{}));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new InsnNode(Opcodes.ACONST_NULL));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$EMPTY_ARGS", "[Ljava/lang/Object;"));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$EMPTY_ARGS", "[Ljava/lang/Object;"));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        ai.add(ate);
        ai.add(new InsnNode(Opcodes.IRETURN));
        ai.add(ath);
        ai.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1,
            new Object[]{"java/lang/ReflectiveOperationException"}));
        ai.add(new InsnNode(Opcodes.POP));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new InsnNode(Opcodes.IRETURN));
        mAim.tryCatchBlocks.add(new TryCatchBlockNode(ats, ate, ath, "java/lang/ReflectiveOperationException"));

        // 4) sendToServer(Object): cache getConnection() AND send(Packet) Method!
        MethodNode mSend = reqMethod(cn, "sendToServer", "(Ljava/lang/Object;)V");
        resetMethodBody(mSend);
        LabelNode sRet = new LabelNode(), sts = new LabelNode(), ste = new LabelNode(), sth = new LabelNode();
        LabelNode sConnMReady = new LabelNode(), sSendScan = new LabelNode(), sSendReady = new LabelNode();
        LabelNode sLoop = new LabelNode(), sNext = new LabelNode();
        InsnList si = mSend.instructions;
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "minecraftInstance", "()Ljava/lang/Object;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 1));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new JumpInsnNode(Opcodes.IFNULL, sRet));
        si.add(sts);
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$mcGetConn", "Ljava/lang/reflect/Method;"));
        si.add(new VarInsnNode(Opcodes.ASTORE, 2));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new JumpInsnNode(Opcodes.IFNONNULL, sConnMReady));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        si.add(new LdcInsnNode("getConnection"));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        si.add(new InsnNode(Opcodes.DUP));
        si.add(new VarInsnNode(Opcodes.ASTORE, 2));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$mcGetConn", "Ljava/lang/reflect/Method;"));
        si.add(sConnMReady);
        si.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$EMPTY_ARGS", "[Ljava/lang/Object;"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 3)); // conn
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new JumpInsnNode(Opcodes.IFNULL, sRet));
        // Check cached send method: if ($s50$connClass == conn.getClass() && sendM != null && sendM.getParameterTypes()[0].isInstance(pkt))
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 4)); // connCls
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$connSend", "Ljava/lang/reflect/Method;"));
        si.add(new VarInsnNode(Opcodes.ASTORE, 5)); // sendM
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$connClass", "Ljava/lang/Class;"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new JumpInsnNode(Opcodes.IF_ACMPNE, sSendScan));
        si.add(new VarInsnNode(Opcodes.ALOAD, 5));
        si.add(new JumpInsnNode(Opcodes.IFNULL, sSendScan));
        // Verify parameter compatibility using isInstance only on scan; ClientPacketListener has send(Packet) which matches all packets
        // To stay 100% safe for any overload (Packet vs CustomPacketPayload), also check isAssignableFrom on cached method:
        // Actually check cached method's first param type via getParameterTypes? Wait: getParameterTypes() clones Class[1].
        // Better: cache $s50$connParamType (Class) alongside $s50$connSend so check is 0-alloc `paramType.isInstance(pkt)`!
        ensureField(cn, vf, "$s50$connParamType", "Ljava/lang/Class;", null);
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$connParamType", "Ljava/lang/Class;"));
        si.add(new VarInsnNode(Opcodes.ASTORE, 6));
        si.add(new VarInsnNode(Opcodes.ALOAD, 6));
        si.add(new JumpInsnNode(Opcodes.IFNULL, sSendScan));
        si.add(new VarInsnNode(Opcodes.ALOAD, 6));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        si.add(new JumpInsnNode(Opcodes.IFNE, sSendReady));
        // Slow scan on first packet or class change
        si.add(sSendScan);
        si.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Class", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethods",
            "()[Ljava/lang/reflect/Method;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 6)); // methods[]
        si.add(new VarInsnNode(Opcodes.ALOAD, 6));
        si.add(new InsnNode(Opcodes.ARRAYLENGTH));
        si.add(new VarInsnNode(Opcodes.ISTORE, 7)); // len
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new VarInsnNode(Opcodes.ISTORE, 8)); // i
        si.add(sLoop);
        si.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
            "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Class", "java/lang/reflect/Method",
            "[Ljava/lang/reflect/Method;", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ILOAD, 8));
        si.add(new VarInsnNode(Opcodes.ILOAD, 7));
        si.add(new JumpInsnNode(Opcodes.IF_ICMPGE, sRet));
        si.add(new VarInsnNode(Opcodes.ALOAD, 6));
        si.add(new VarInsnNode(Opcodes.ILOAD, 8));
        si.add(new InsnNode(Opcodes.AALOAD));
        si.add(new VarInsnNode(Opcodes.ASTORE, 5));
        si.add(new LdcInsnNode("send"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 5));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "getName", "()Ljava/lang/String;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        si.add(new JumpInsnNode(Opcodes.IFEQ, sNext));
        si.add(new VarInsnNode(Opcodes.ALOAD, 5));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "getParameterCount", "()I", false));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new JumpInsnNode(Opcodes.IF_ICMPNE, sNext));
        si.add(new VarInsnNode(Opcodes.ALOAD, 5));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "getParameterTypes",
            "()[Ljava/lang/Class;", false));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new InsnNode(Opcodes.AALOAD));
        si.add(new VarInsnNode(Opcodes.ASTORE, 9)); // pType
        si.add(new VarInsnNode(Opcodes.ALOAD, 9));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        si.add(new JumpInsnNode(Opcodes.IFEQ, sNext));
        // Found! Publish paramType, sendM, connClass
        si.add(new VarInsnNode(Opcodes.ALOAD, 9));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$connParamType", "Ljava/lang/Class;"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 5));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$connSend", "Ljava/lang/reflect/Method;"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 4));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$connClass", "Ljava/lang/Class;"));
        si.add(new JumpInsnNode(Opcodes.GOTO, sSendReady));
        si.add(sNext);
        si.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
            "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Class", "java/lang/reflect/Method",
            "[Ljava/lang/reflect/Method;", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        si.add(new IincInsnNode(8, 1));
        si.add(new JumpInsnNode(Opcodes.GOTO, sLoop));
        si.add(sSendReady);
        si.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Class", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        si.add(new VarInsnNode(Opcodes.ALOAD, 5));
        si.add(new VarInsnNode(Opcodes.ALOAD, 3));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        si.add(new InsnNode(Opcodes.DUP));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new InsnNode(Opcodes.AASTORE));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        si.add(new InsnNode(Opcodes.POP));
        si.add(ste);
        si.add(new JumpInsnNode(Opcodes.GOTO, sRet));
        si.add(sth);
        si.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/Object"}, 1,
            new Object[]{"java/lang/ReflectiveOperationException"}));
        si.add(new InsnNode(Opcodes.POP));
        si.add(sRet);
        si.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        si.add(new InsnNode(Opcodes.RETURN));
        mSend.tryCatchBlocks.add(new TryCatchBlockNode(sts, ste, sth, "java/lang/ReflectiveOperationException"));

        addMarker(cn);
        return true;
    }

    static boolean patchJegVehicle(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int vf = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;
        String emptyField = hasField(cn, "$oalgo$EMPTY_ARGS", "[Ljava/lang/Object;") ? "$oalgo$EMPTY_ARGS" : "$s50$EMPTY_ARGS";
        ensureEmptyArgsField(cn, emptyField);
        ensureField(cn, vf, "$s50$vcsVehId", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$vcsClear", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$optGetCamType", "Ljava/lang/reflect/Method;", null);
        ensureField(cn, vf, "$s50$camIsFP", "Ljava/lang/reflect/Method;", null);

        // 1) clientVehicleId()I
        MethodNode mId = reqMethod(cn, "clientVehicleId", "()I");
        resetMethodBody(mId);
        LabelNode ts1 = new LabelNode(), te1 = new LabelNode(), th1 = new LabelNode(), r1 = new LabelNode();
        InsnList i1 = mId.instructions;
        i1.add(ts1);
        i1.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$vcsVehId", "Ljava/lang/reflect/Method;"));
        i1.add(new VarInsnNode(Opcodes.ASTORE, 0));
        i1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i1.add(new JumpInsnNode(Opcodes.IFNONNULL, r1));
        i1.add(new LdcInsnNode("ttv.migami.jeg.vehicle.client.VehicleClientState"));
        i1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        i1.add(new LdcInsnNode("vehicleId"));
        i1.add(new InsnNode(Opcodes.ICONST_0));
        i1.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        i1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        i1.add(new InsnNode(Opcodes.DUP));
        i1.add(new VarInsnNode(Opcodes.ASTORE, 0));
        i1.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$vcsVehId", "Ljava/lang/reflect/Method;"));
        i1.add(r1);
        i1.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/reflect/Method"}, 0, new Object[]{}));
        i1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i1.add(new InsnNode(Opcodes.ACONST_NULL));
        i1.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        i1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        i1.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
        i1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "intValue", "()I", false));
        i1.add(te1);
        i1.add(new InsnNode(Opcodes.IRETURN));
        i1.add(th1);
        i1.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        i1.add(new InsnNode(Opcodes.POP));
        i1.add(new InsnNode(Opcodes.ICONST_M1));
        i1.add(new InsnNode(Opcodes.IRETURN));
        mId.tryCatchBlocks.add(new TryCatchBlockNode(ts1, te1, th1, "java/lang/ReflectiveOperationException"));
        mId.tryCatchBlocks.add(new TryCatchBlockNode(ts1, te1, th1, "java/lang/LinkageError"));
        mId.tryCatchBlocks.add(new TryCatchBlockNode(ts1, te1, th1, "java/lang/RuntimeException"));

        // 2) clearClientVehicleState()V
        MethodNode mClr = reqMethod(cn, "clearClientVehicleState", "()V");
        resetMethodBody(mClr);
        LabelNode ts2 = new LabelNode(), te2 = new LabelNode(), th2 = new LabelNode(), r2 = new LabelNode(), ret2 = new LabelNode();
        InsnList i2 = mClr.instructions;
        i2.add(ts2);
        i2.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$vcsClear", "Ljava/lang/reflect/Method;"));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 0));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i2.add(new JumpInsnNode(Opcodes.IFNONNULL, r2));
        i2.add(new LdcInsnNode("ttv.migami.jeg.vehicle.client.VehicleClientState"));
        i2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        i2.add(new LdcInsnNode("clear"));
        i2.add(new InsnNode(Opcodes.ICONST_0));
        i2.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        i2.add(new InsnNode(Opcodes.DUP));
        i2.add(new VarInsnNode(Opcodes.ASTORE, 0));
        i2.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$vcsClear", "Ljava/lang/reflect/Method;"));
        i2.add(r2);
        i2.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/reflect/Method"}, 0, new Object[]{}));
        i2.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i2.add(new InsnNode(Opcodes.ACONST_NULL));
        i2.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        i2.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        i2.add(new InsnNode(Opcodes.POP));
        i2.add(te2);
        i2.add(new JumpInsnNode(Opcodes.GOTO, ret2));
        i2.add(th2);
        i2.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        i2.add(new InsnNode(Opcodes.POP));
        i2.add(ret2);
        i2.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        i2.add(new InsnNode(Opcodes.RETURN));
        mClr.tryCatchBlocks.add(new TryCatchBlockNode(ts2, te2, th2, "java/lang/ReflectiveOperationException"));
        mClr.tryCatchBlocks.add(new TryCatchBlockNode(ts2, te2, th2, "java/lang/LinkageError"));
        mClr.tryCatchBlocks.add(new TryCatchBlockNode(ts2, te2, th2, "java/lang/RuntimeException"));

        // 3) clientFirstPersonCamera()Z
        MethodNode mFp = reqMethod(cn, "clientFirstPersonCamera", "()Z");
        resetMethodBody(mFp);
        LabelNode fpFalse = new LabelNode(), ts3 = new LabelNode(), te3 = new LabelNode(), th3 = new LabelNode();
        LabelNode r3a = new LabelNode(), r3b = new LabelNode();
        InsnList i3 = mFp.instructions;
        i3.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "minecraftInstance", "()Ljava/lang/Object;", false));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 0));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i3.add(new LdcInsnNode("options"));
        i3.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "readField",
            "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 1));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i3.add(new JumpInsnNode(Opcodes.IFNULL, fpFalse));
        i3.add(ts3);
        i3.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$optGetCamType", "Ljava/lang/reflect/Method;"));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 2));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 2));
        i3.add(new JumpInsnNode(Opcodes.IFNONNULL, r3a));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        i3.add(new LdcInsnNode("getCameraType"));
        i3.add(new InsnNode(Opcodes.ICONST_0));
        i3.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        i3.add(new InsnNode(Opcodes.DUP));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 2));
        i3.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$optGetCamType", "Ljava/lang/reflect/Method;"));
        i3.add(r3a);
        i3.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/Object", "java/lang/Object", "java/lang/reflect/Method"}, 0, new Object[]{}));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 2));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i3.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 3));
        i3.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "$s50$camIsFP", "Ljava/lang/reflect/Method;"));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 4));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 4));
        i3.add(new JumpInsnNode(Opcodes.IFNONNULL, r3b));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 3));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        i3.add(new LdcInsnNode("isFirstPerson"));
        i3.add(new InsnNode(Opcodes.ICONST_0));
        i3.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        i3.add(new InsnNode(Opcodes.DUP));
        i3.add(new VarInsnNode(Opcodes.ASTORE, 4));
        i3.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "$s50$camIsFP", "Ljava/lang/reflect/Method;"));
        i3.add(r3b);
        i3.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "java/lang/Object", "java/lang/Object", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/reflect/Method"
        }, 0, new Object[]{}));
        i3.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 4));
        i3.add(new VarInsnNode(Opcodes.ALOAD, 3));
        i3.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, emptyField, "[Ljava/lang/Object;"));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        i3.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        i3.add(te3);
        i3.add(new InsnNode(Opcodes.IRETURN));
        i3.add(th3);
        i3.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/Object"}, 1,
            new Object[]{"java/lang/Throwable"}));
        i3.add(new InsnNode(Opcodes.POP));
        i3.add(fpFalse);
        i3.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/Object"}, 0, new Object[]{}));
        i3.add(new InsnNode(Opcodes.ICONST_0));
        i3.add(new InsnNode(Opcodes.IRETURN));
        mFp.tryCatchBlocks.add(new TryCatchBlockNode(ts3, te3, th3, "java/lang/ReflectiveOperationException"));
        mFp.tryCatchBlocks.add(new TryCatchBlockNode(ts3, te3, th3, "java/lang/LinkageError"));
        mFp.tryCatchBlocks.add(new TryCatchBlockNode(ts3, te3, th3, "java/lang/RuntimeException"));

        // 4) tickSwTurret(): replace getPassengers().stream().filter(lambda).findFirst().orElse(null)
        if (!hasMethod(cn, "$s50$findTurretOp",
                "(Ljava/util/List;Lttv/migami/jeg/vehicle/data/subdata/TurretInfo;)Lnet/minecraft/world/entity/Entity;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "$s50$findTurretOp",
                "(Ljava/util/List;Lttv/migami/jeg/vehicle/data/subdata/TurretInfo;)Lnet/minecraft/world/entity/Entity;",
                null, null);
            LabelNode lp = new LabelNode(), nx = new LabelNode(), nf = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "ttv/migami/jeg/vehicle/data/subdata/TurretInfo",
                "seatIndex", "()I", false));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3)); // targetSeat
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 4)); // n
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
            hi.add(lp);
            hi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "java/util/List", "ttv/migami/jeg/vehicle/data/subdata/TurretInfo",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, nf));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSeatIndex",
                "(Lnet/minecraft/world/entity/Entity;)I", false));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPNE, nx));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new InsnNode(Opcodes.ARETURN));
            hi.add(nx);
            hi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "java/util/List", "ttv/migami/jeg/vehicle/data/subdata/TurretInfo",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new IincInsnNode(5, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lp));
            hi.add(nf);
            hi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "java/util/List", "ttv/migami/jeg/vehicle/data/subdata/TurretInfo",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ACONST_NULL));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        MethodNode mTur = reqMethod(cn, "tickSwTurret", "()V");
        boolean replacedTurret = false;
        for (AbstractInsnNode n = mTur.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name) && "java/util/List".equals(mi.owner)) {
                // Sequence: stream() -> aload_0 -> aload_1 -> indy -> filter -> findFirst -> aconst_null -> orElse -> checkcast Entity
                AbstractInsnNode a0 = mi.getNext();
                AbstractInsnNode a1 = a0 != null ? a0.getNext() : null;
                AbstractInsnNode indy = a1 != null ? a1.getNext() : null;
                AbstractInsnNode filt = indy != null ? indy.getNext() : null;
                AbstractInsnNode ff = filt != null ? filt.getNext() : null;
                AbstractInsnNode anull = ff != null ? ff.getNext() : null;
                AbstractInsnNode orelse = anull != null ? anull.getNext() : null;
                AbstractInsnNode cast = orelse != null ? orelse.getNext() : null;
                if (a0 instanceof VarInsnNode && a1 instanceof VarInsnNode
                    && indy instanceof InvokeDynamicInsnNode
                    && filt instanceof MethodInsnNode && "filter".equals(((MethodInsnNode) filt).name)
                    && ff instanceof MethodInsnNode && "findFirst".equals(((MethodInsnNode) ff).name)
                    && anull.getOpcode() == Opcodes.ACONST_NULL
                    && orelse instanceof MethodInsnNode && "orElse".equals(((MethodInsnNode) orelse).name)
                    && cast instanceof TypeInsnNode && cast.getOpcode() == Opcodes.CHECKCAST) {
                    // Stack before `mi` is [List]. Replace mi..cast with:
                    // aload_0; swap; aload_1; invokevirtual $s50$findTurretOp
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new InsnNode(Opcodes.SWAP));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "$s50$findTurretOp",
                        "(Ljava/util/List;Lttv/migami/jeg/vehicle/data/subdata/TurretInfo;)Lnet/minecraft/world/entity/Entity;",
                        false));
                    mTur.instructions.insertBefore(mi, rep);
                    for (AbstractInsnNode rm : new AbstractInsnNode[]{mi, a0, a1, indy, filt, ff, anull, orelse, cast}) {
                        mTur.instructions.remove(rm);
                    }
                    replacedTurret = true;
                    break;
                }
            }
        }
        if (!replacedTurret) throw new IllegalStateException("Could not match stream in VehicleEntity.tickSwTurret");

        addMarker(cn);
        return true;
    }

    static void rewriteDecoyFindNearest(ClassNode cn, String methodName, boolean flareOnly) {
        MethodNode mn = reqMethod(cn, methodName,
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/phys/Vec3;D)Ljava/util/Optional;");
        resetMethodBody(mn);
        // params: 0=level, 1=pos, 2..3=radius
        // locals: 4=aabb, 5=list, 6=n, 7=i, 8=best, 9..10=bestDistSq, 11=cur, 12..13=d
        LabelNode lp = new LabelNode(), nx = new LabelNode(), done = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>",
            "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;)V", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate",
            "(D)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode(Type.getObjectType(cn.name)));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
            "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        il.add(new VarInsnNode(Opcodes.DSTORE, 9));
        Object[] loopLocs = new Object[]{
            "net/minecraft/world/level/Level", "net/minecraft/world/phys/Vec3", Opcodes.DOUBLE,
            "net/minecraft/world/phys/AABB", "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER, cn.name, Opcodes.DOUBLE
        };
        il.add(lp);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        if (flareOnly) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isSmokeDecoy", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, nx));
        }
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "distanceToSqr",
            "(Lnet/minecraft/world/phys/Vec3;)D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        LabelNode takeIt = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, takeIt));
        il.add(new VarInsnNode(Opcodes.DLOAD, 12));
        il.add(new VarInsnNode(Opcodes.DLOAD, 9));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, nx));
        il.add(takeIt);
        Object[] takeLocs = new Object[]{
            "net/minecraft/world/level/Level", "net/minecraft/world/phys/Vec3", Opcodes.DOUBLE,
            "net/minecraft/world/phys/AABB", "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER, cn.name, Opcodes.DOUBLE, cn.name, Opcodes.DOUBLE
        };
        il.add(new FrameNode(Opcodes.F_FULL, takeLocs.length, takeLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 12));
        il.add(new VarInsnNode(Opcodes.DSTORE, 9));
        il.add(nx);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lp));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable",
            "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static boolean patchJegDecoy(ClassNode cn) {
        if (hasMarker(cn)) return false;
        rewriteDecoyFindNearest(cn, "findNearest", false);
        rewriteDecoyFindNearest(cn, "findNearestFlare", true);
        addMarker(cn);
        return true;
    }

    static void emitCharDigit(InsnList il, int arrSlot, int idx, int valSlot, int div, boolean mod10) {
        il.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        il.add(new IntInsnNode(Opcodes.BIPUSH, idx));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '0'));
        il.add(new VarInsnNode(Opcodes.ILOAD, valSlot));
        if (div > 1) {
            il.add(new IntInsnNode(Opcodes.SIPUSH, div));
            il.add(new InsnNode(Opcodes.IDIV));
        }
        if (mod10) {
            il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
            il.add(new InsnNode(Opcodes.IREM));
        }
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2C));
        il.add(new InsnNode(Opcodes.CASTORE));
    }

    static boolean patchJegHud(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // formatCurrent(int) -> %03d clamped [0, 999]
        MethodNode mCur = reqMethod(cn, "formatCurrent", "(I)Ljava/lang/String;");
        resetMethodBody(mCur);
        InsnList c1 = mCur.instructions;
        c1.add(new InsnNode(Opcodes.ICONST_0));
        c1.add(new IntInsnNode(Opcodes.SIPUSH, 999));
        c1.add(new VarInsnNode(Opcodes.ILOAD, 0));
        c1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        c1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        c1.add(new VarInsnNode(Opcodes.ISTORE, 1));
        c1.add(new InsnNode(Opcodes.ICONST_3));
        c1.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_CHAR));
        c1.add(new VarInsnNode(Opcodes.ASTORE, 2));
        emitCharDigit(c1, 2, 0, 1, 100, false);
        emitCharDigit(c1, 2, 1, 1, 10, true);
        emitCharDigit(c1, 2, 2, 1, 1, true);
        c1.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
        c1.add(new InsnNode(Opcodes.DUP));
        c1.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c1.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([C)V", false));
        c1.add(new InsnNode(Opcodes.ARETURN));

        // formatReserve(int) -> %04d clamped [0, 9999]
        MethodNode mRes = reqMethod(cn, "formatReserve", "(I)Ljava/lang/String;");
        resetMethodBody(mRes);
        InsnList c2 = mRes.instructions;
        c2.add(new InsnNode(Opcodes.ICONST_0));
        c2.add(new IntInsnNode(Opcodes.SIPUSH, 9999));
        c2.add(new VarInsnNode(Opcodes.ILOAD, 0));
        c2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        c2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        c2.add(new VarInsnNode(Opcodes.ISTORE, 1));
        c2.add(new InsnNode(Opcodes.ICONST_4));
        c2.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_CHAR));
        c2.add(new VarInsnNode(Opcodes.ASTORE, 2));
        emitCharDigit(c2, 2, 0, 1, 1000, false);
        emitCharDigit(c2, 2, 1, 1, 100, true);
        emitCharDigit(c2, 2, 2, 1, 10, true);
        emitCharDigit(c2, 2, 3, 1, 1, true);
        c2.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
        c2.add(new InsnNode(Opcodes.DUP));
        c2.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c2.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([C)V", false));
        c2.add(new InsnNode(Opcodes.ARETURN));

        // formatMagazineReserve(int) -> "%02d MAG" clamped [0, 99]
        MethodNode mMag = reqMethod(cn, "formatMagazineReserve", "(I)Ljava/lang/String;");
        resetMethodBody(mMag);
        InsnList c3 = mMag.instructions;
        c3.add(new InsnNode(Opcodes.ICONST_0));
        c3.add(new IntInsnNode(Opcodes.BIPUSH, 99));
        c3.add(new VarInsnNode(Opcodes.ILOAD, 0));
        c3.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        c3.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        c3.add(new VarInsnNode(Opcodes.ISTORE, 1));
        c3.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        c3.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_CHAR));
        c3.add(new VarInsnNode(Opcodes.ASTORE, 2));
        emitCharDigit(c3, 2, 0, 1, 10, false);
        emitCharDigit(c3, 2, 1, 1, 1, true);
        char[] suffix = {' ', 'M', 'A', 'G'};
        for (int k = 0; k < suffix.length; k++) {
            c3.add(new VarInsnNode(Opcodes.ALOAD, 2));
            c3.add(new IntInsnNode(Opcodes.BIPUSH, 2 + k));
            c3.add(new IntInsnNode(Opcodes.BIPUSH, suffix[k]));
            c3.add(new InsnNode(Opcodes.CASTORE));
        }
        c3.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
        c3.add(new InsnNode(Opcodes.DUP));
        c3.add(new VarInsnNode(Opcodes.ALOAD, 2));
        c3.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([C)V", false));
        c3.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return true;
    }

    static boolean patchJegActions(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "tick", "(Lnet/minecraft/server/level/ServerPlayer;)V");
        addLazyEnumCache(cn, "$s50$equipSlots", "$s50$getEquipSlots", "net/minecraft/world/entity/EquipmentSlot");
        int n = replaceEnumValuesInMethod(cn, mn, "net/minecraft/world/entity/EquipmentSlot", "$s50$getEquipSlots");
        if (n == 0) throw new IllegalStateException("No EquipmentSlot.values() in GameplayActions.tick");
        addMarker(cn);
        return true;
    }

    // ==================== 3. NTGL ====================

    static boolean patchNtglWeaponItem(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "getModifiedConfig",
            "(Lnet/minecraft/world/item/ItemStack;)Lcom/nukateam/ntgl/common/data/config/weapon/WeaponConfig;");
        resetMethodBody(mn);
        LabelNode noGun = new LabelNode(), ts = new LabelNode(), te = new LabelNode(), th = new LabelNode(), hitLbl = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/nukateam/ntgl/common/foundation/init/NtglComponents",
            "getWeaponTag", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/nbt/CompoundTag;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("Gun"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag",
            "contains", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, noGun));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "modifiedGunCache", "Ljava/util/WeakHashMap;"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.MONITORENTER));
        il.add(ts);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/nukateam/ntgl/common/data/config/weapon/WeaponConfig"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hitLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$getModifiedConfig$0",
            "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/nbt/CompoundTag;)"
            + "Lcom/nukateam/ntgl/common/data/config/weapon/WeaponConfig;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/WeakHashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(hitLbl);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/nbt/CompoundTag",
            "java/util/WeakHashMap", "com/nukateam/ntgl/common/data/config/weapon/WeaponConfig"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(te);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(th);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/nbt/CompoundTag",
            "java/util/WeakHashMap"
        }, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        LabelNode thEnd = new LabelNode();
        il.add(thEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(noGun);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/nbt/CompoundTag"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "weaponConfig",
            "Lcom/nukateam/ntgl/common/data/config/weapon/WeaponConfig;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(ts, te, th, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(th, thEnd, th, null));
        addMarker(cn);
        return true;
    }

    static boolean patchNtglBbox(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "onPlayerTick", "(Lnet/neoforged/neoforge/event/tick/PlayerTickEvent$Post;)V");
        AbstractInsnNode lastRet = findLastReturn(mn, Opcodes.RETURN);
        LabelNode ts = new LabelNode(), te = new LabelNode(), th = new LabelNode();
        mn.instructions.insert(ts);
        mn.instructions.insertBefore(lastRet, te);
        InsnList handler = new InsnList();
        handler.add(th);
        handler.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            cn.name, "net/neoforged/neoforge/event/tick/PlayerTickEvent$Post"
        }, 1, new Object[]{"java/lang/IllegalStateException"}));
        handler.add(new InsnNode(Opcodes.POP));
        handler.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.insert(lastRet, handler);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(ts, te, th, "java/lang/IllegalStateException"));
        addMarker(cn);
        return true;
    }

    // ==================== 4. POINTBLANK ====================

    static boolean patchPbCraftingMenu(ClassNode cn) {
        if (hasMarker(cn)) return false;
        FieldNode stField = null;
        for (FieldNode f : cn.fields) {
            if ("searchTree".equals(f.name)
                && "Lnet/minecraft/client/searchtree/FullTextSearchTree;".equals(f.desc)) {
                stField = f;
                break;
            }
        }
        if (stField == null) {
            throw new IllegalStateException("Missing FullTextSearchTree searchTree field in " + cn.name);
        }
        stField.desc = "Ljava/lang/Object;";
        stField.signature = null;
        int puts = 0, gets = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                    && cn.name.equals(fi.owner)
                    && "searchTree".equals(fi.name)
                    && "Lnet/minecraft/client/searchtree/FullTextSearchTree;".equals(fi.desc)) {
                    fi.desc = "Ljava/lang/Object;";
                    if (fi.getOpcode() == Opcodes.PUTFIELD) {
                        puts++;
                    } else if (fi.getOpcode() == Opcodes.GETFIELD) {
                        m.instructions.insert(fi, new TypeInsnNode(
                            Opcodes.CHECKCAST, "net/minecraft/client/searchtree/FullTextSearchTree"));
                        gets++;
                    }
                }
            }
        }
        if (puts == 0 || gets == 0) {
            throw new IllegalStateException("Unexpected searchTree refs in " + cn.name + ": puts=" + puts + " gets=" + gets);
        }
        addMarker(cn);
        return true;
    }

    static boolean patchPbProjectileTrailStream(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "tick", "()V");
        String helperDesc = "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;";
        if (!hasMethod(cn, "oalgo$filterEffects", helperDesc)) {
            throw new IllegalStateException("Missing oalgo$filterEffects in " + cn.name);
        }
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                && "java/util/List".equals(mi.owner)
                && "stream".equals(mi.name)
                && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                // Match: stream() -> aload_0 -> indy(test) -> filter -> indy(apply) -> map -> toList
                AbstractInsnNode a0 = mi.getNext();
                AbstractInsnNode i1 = a0 != null ? a0.getNext() : null;
                AbstractInsnNode m1 = i1 != null ? i1.getNext() : null;
                AbstractInsnNode i2 = m1 != null ? m1.getNext() : null;
                AbstractInsnNode m2 = i2 != null ? i2.getNext() : null;
                AbstractInsnNode m3 = m2 != null ? m2.getNext() : null;
                if (a0 instanceof VarInsnNode && a0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) a0).var == 0
                    && i1 instanceof InvokeDynamicInsnNode
                    && m1 instanceof MethodInsnNode && "filter".equals(((MethodInsnNode) m1).name)
                    && i2 instanceof InvokeDynamicInsnNode
                    && m2 instanceof MethodInsnNode && "map".equals(((MethodInsnNode) m2).name)
                    && m3 instanceof MethodInsnNode && "toList".equals(((MethodInsnNode) m3).name)) {
                    next = m3.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterEffects", helperDesc, false));
                    mn.instructions.insertBefore(mi, rep);
                    for (AbstractInsnNode rm : new AbstractInsnNode[]{mi, a0, i1, m1, i2, m2, m3}) {
                        mn.instructions.remove(rm);
                    }
                    replaced++;
                }
            }
            n = next;
        }
        if (replaced == 0) throw new IllegalStateException("No trailEffects stream matched in " + cn.name + ".tick");
        addMarker(cn);
        return true;
    }

    static boolean patchPbFeatures(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1) getEnabledFeatures(ItemStack, Class): LRUCache.get(key) fast-path before computeIfAbsent
        MethodNode mFeat = reqMethod(cn, "getEnabledFeatures",
            "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/Class;)Ljava/util/List;");
        InvokeDynamicInsnNode featIndy = null;
        for (AbstractInsnNode n = mFeat.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy) { featIndy = indy; break; }
        }
        if (featIndy == null) throw new IllegalStateException("Missing indy in Features.getEnabledFeatures");
        resetMethodBody(mFeat);
        LabelNode fNull = new LabelNode(), fMiss = new LabelNode();
        InsnList fi = mFeat.instructions;
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/vicmatskiv/pointblank/util/MiscUtil", "getTag",
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/nbt/CompoundTag;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, fNull));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of",
            "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "selectedItemFeatureCache",
            "Lcom/vicmatskiv/pointblank/util/LRUCache;"));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/vicmatskiv/pointblank/util/LRUCache", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, fMiss));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new InsnNode(Opcodes.ARETURN));
        fi.add(fMiss);
        fi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/item/ItemStack", "java/lang/Class", "net/minecraft/nbt/CompoundTag",
            "com/mojang/datafixers/util/Pair", "java/util/List"
        }, 0, new Object[]{}));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "selectedItemFeatureCache",
            "Lcom/vicmatskiv/pointblank/util/LRUCache;"));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(featIndy);
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/vicmatskiv/pointblank/util/LRUCache", "computeIfAbsent",
            "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", false));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        fi.add(new InsnNode(Opcodes.ARETURN));
        fi.add(fNull);
        fi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/item/ItemStack", "java/lang/Class", "net/minecraft/nbt/CompoundTag"
        }, 0, new Object[]{}));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        fi.add(new InsnNode(Opcodes.ARETURN));

        // 2) getEnabledPhaseEffects(ItemStack, FirePhase): LRUCache.get fast-path + zero-alloc indexed loop
        MethodNode mPh = reqMethod(cn, "getEnabledPhaseEffects",
            "(Lnet/minecraft/world/item/ItemStack;Lcom/vicmatskiv/pointblank/item/GunItem$FirePhase;)Ljava/util/List;");
        InvokeDynamicInsnNode phIndy = null;
        for (AbstractInsnNode n = mPh.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && "apply".equals(indy.name)
                && indy.desc.contains("FirePhase")) {
                phIndy = indy;
                break;
            }
        }
        if (phIndy == null) throw new IllegalStateException("Missing indy in Features.getEnabledPhaseEffects");
        resetMethodBody(mPh);
        LabelNode pEmpty = new LabelNode(), pHit = new LabelNode(), pLoop = new LabelNode(),
            pNext = new LabelNode(), pDone = new LabelNode(), pHasOut = new LabelNode();
        InsnList pi = mPh.instructions;
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/vicmatskiv/pointblank/util/MiscUtil", "getTag",
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/nbt/CompoundTag;", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pi.add(new JumpInsnNode(Opcodes.IFNULL, pEmpty));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of",
            "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "enabledPhaseEffects",
            "Lcom/vicmatskiv/pointblank/util/LRUCache;"));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/vicmatskiv/pointblank/util/LRUCache", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pi.add(new JumpInsnNode(Opcodes.IFNONNULL, pHit));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "enabledPhaseEffects",
            "Lcom/vicmatskiv/pointblank/util/LRUCache;"));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pi.add(phIndy);
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/vicmatskiv/pointblank/util/LRUCache", "computeIfAbsent",
            "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", false));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        pi.add(pHit);
        pi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/item/ItemStack", "com/vicmatskiv/pointblank/item/GunItem$FirePhase",
            "net/minecraft/nbt/CompoundTag", "com/mojang/datafixers/util/Pair", "java/util/List"
        }, 0, new Object[]{}));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pi.add(new VarInsnNode(Opcodes.ISTORE, 5)); // n
        pi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        pi.add(new JumpInsnNode(Opcodes.IFLE, pEmpty));
        pi.add(new TypeInsnNode(Opcodes.NEW, "com/vicmatskiv/pointblank/feature/ConditionContext"));
        pi.add(new InsnNode(Opcodes.DUP));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/vicmatskiv/pointblank/feature/ConditionContext",
            "<init>", "(Lnet/minecraft/world/item/ItemStack;)V", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 6)); // ctx
        pi.add(new InsnNode(Opcodes.ACONST_NULL));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 7)); // out (ArrayList)
        pi.add(new InsnNode(Opcodes.ICONST_0));
        pi.add(new VarInsnNode(Opcodes.ISTORE, 8)); // i
        Object[] pLoopLocs = new Object[]{
            "net/minecraft/world/item/ItemStack", "com/vicmatskiv/pointblank/item/GunItem$FirePhase",
            "net/minecraft/nbt/CompoundTag", "com/mojang/datafixers/util/Pair", "java/util/List",
            Opcodes.INTEGER, "com/vicmatskiv/pointblank/feature/ConditionContext",
            "java/util/ArrayList", Opcodes.INTEGER
        };
        pi.add(pLoop);
        pi.add(new FrameNode(Opcodes.F_FULL, pLoopLocs.length, pLoopLocs, 0, new Object[]{}));
        pi.add(new VarInsnNode(Opcodes.ILOAD, 8));
        pi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        pi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, pDone));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pi.add(new VarInsnNode(Opcodes.ILOAD, 8));
        pi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 9));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond",
            "()Ljava/lang/Object;", false));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Predicate"));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        pi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test",
            "(Ljava/lang/Object;)Z", true));
        pi.add(new JumpInsnNode(Opcodes.IFEQ, pNext));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        pi.add(new JumpInsnNode(Opcodes.IFNONNULL, pHasOut));
        pi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        pi.add(new InsnNode(Opcodes.DUP));
        pi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        pi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        pi.add(pHasOut);
        Object[] pAddLocs = Arrays.copyOf(pLoopLocs, pLoopLocs.length + 1);
        pAddLocs[9] = "com/mojang/datafixers/util/Pair";
        pi.add(new FrameNode(Opcodes.F_FULL, pAddLocs.length, pAddLocs, 0, new Object[]{}));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst",
            "()Ljava/lang/Object;", false));
        pi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Supplier"));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(pNext);
        pi.add(new FrameNode(Opcodes.F_FULL, pLoopLocs.length, pLoopLocs, 0, new Object[]{}));
        pi.add(new IincInsnNode(8, 1));
        pi.add(new JumpInsnNode(Opcodes.GOTO, pLoop));
        pi.add(pDone);
        pi.add(new FrameNode(Opcodes.F_FULL, pLoopLocs.length, pLoopLocs, 0, new Object[]{}));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        pi.add(new JumpInsnNode(Opcodes.IFNULL, pEmpty));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        pi.add(new InsnNode(Opcodes.ARETURN));
        pi.add(pEmpty);
        pi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "net/minecraft/world/item/ItemStack", "com/vicmatskiv/pointblank/item/GunItem$FirePhase",
            "net/minecraft/nbt/CompoundTag"
        }, 0, new Object[]{}));
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        pi.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return true;
    }

    static boolean patchPbGunState(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "getOrCreateCanonicalState",
            "(Lnet/minecraft/world/item/ItemStack;Ljava/util/UUID;Lnet/minecraft/world/level/Level;)"
            + "Lcom/vicmatskiv/pointblank/client/GunClientState;");
        InvokeDynamicInsnNode origIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy) { origIndy = indy; break; }
        }
        if (origIndy == null) throw new IllegalStateException("Missing indy in GunClientState.getOrCreateCanonicalState");
        resetMethodBody(mn);
        LabelNode miss = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "noSlotStates", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(miss);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/item/ItemStack", "java/util/UUID", "net/minecraft/world/level/Level", cn.name
        }, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "noSlotStates", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(origIndy);
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "computeIfAbsent",
            "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchPbAnimCtrl(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "getAnimation", "(Ljava/lang/String;)Lcom/geckolib/animation/RawAnimation;");
        InvokeDynamicInsnNode origIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy) { origIndy = indy; break; }
        }
        if (origIndy == null) throw new IllegalStateException("Missing indy in GunStateAnimationController.getAnimation");
        resetMethodBody(mn);
        LabelNode miss = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animations", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/animation/RawAnimation"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(miss);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            cn.name, "java/lang/String", "com/geckolib/animation/RawAnimation"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "animations", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(origIndy);
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "computeIfAbsent",
            "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/animation/RawAnimation"));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchPbGunRenderer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "getAttachmentPathDepth", "(Ljava/lang/String;)I");
        resetMethodBody(mn);
        // Zero-alloc segment counter matching split("/") skipping empty tokens
        LabelNode retZero = new LabelNode(), lp = new LabelNode(), isSlash = new LabelNode(),
            nx = new LabelNode(), done = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2)); // len
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // depth
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // inSeg
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        Object[] locs = new Object[]{cn.name, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lp);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, isSlash));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNE, nx));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, nx));
        il.add(isSlash);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(nx);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lp));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/lang/String"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Guard lambda$adjustModelBonesForRender$0 with LOGGER.isInfoEnabled() before 9x String.format
        MethodNode mLog = reqMethod(cn, "lambda$adjustModelBonesForRender$0",
            "(Lcom/geckolib/animation/state/BoneSnapshot;)V");
        LabelNode lBody = new LabelNode();
        InsnList lg = new InsnList();
        lg.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lorg/slf4j/Logger;"));
        lg.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "isInfoEnabled", "()Z", true));
        lg.add(new JumpInsnNode(Opcodes.IFNE, lBody));
        lg.add(new InsnNode(Opcodes.RETURN));
        lg.add(lBody);
        lg.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"com/geckolib/animation/state/BoneSnapshot"}, 0, new Object[]{}));
        mLog.instructions.insert(lg);

        addMarker(cn);
        return true;
    }

    static boolean patchPbHud(ClassNode cn) {
        if (hasMarker(cn)) return false;
        if (!hasMethod(cn, "$s50$fmtSlash", "(II)Ljava/lang/String;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "$s50$fmtSlash", "(II)Ljava/lang/String;", null, null);
            InsnList hi = h.instructions;
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new IntInsnNode(Opcodes.BIPUSH, 12));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(I)Ljava/lang/StringBuilder;", false));
            hi.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(C)Ljava/lang/StringBuilder;", false));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(I)Ljava/lang/StringBuilder;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString",
                "()Ljava/lang/String;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"renderGunOverlay".equals(mn.name) && !"renderGunOverlay2".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof LdcInsnNode ldc && "%d/%d".equals(ldc.cst)) {
                    // Match: ldc "%d/%d", iconst_2, anewarray Object, dup, iconst_0, iload A, Integer.valueOf, aastore,
                    //        dup, iconst_1, iload B, Integer.valueOf, aastore, String.format
                    AbstractInsnNode[] seq = new AbstractInsnNode[14];
                    AbstractInsnNode cur = n;
                    boolean ok = true;
                    for (int k = 0; k < 14; k++) {
                        if (cur == null) { ok = false; break; }
                        seq[k] = cur;
                        cur = cur.getNext();
                    }
                    if (ok
                        && seq[1].getOpcode() == Opcodes.ICONST_2
                        && seq[2].getOpcode() == Opcodes.ANEWARRAY
                        && seq[5] instanceof VarInsnNode && seq[5].getOpcode() == Opcodes.ILOAD
                        && seq[10] instanceof VarInsnNode && seq[10].getOpcode() == Opcodes.ILOAD
                        && seq[13] instanceof MethodInsnNode
                        && "java/lang/String".equals(((MethodInsnNode) seq[13]).owner)
                        && "format".equals(((MethodInsnNode) seq[13]).name)) {
                        int varA = ((VarInsnNode) seq[5]).var;
                        int varB = ((VarInsnNode) seq[10]).var;
                        next = seq[13].getNext();
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ILOAD, varA));
                        rep.add(new VarInsnNode(Opcodes.ILOAD, varB));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "$s50$fmtSlash",
                            "(II)Ljava/lang/String;", false));
                        mn.instructions.insertBefore(seq[0], rep);
                        for (AbstractInsnNode rm : seq) mn.instructions.remove(rm);
                        replaced++;
                    }
                }
                n = next;
            }
        }
        if (replaced < 2) throw new IllegalStateException("Expected 2 %d/%d format sites in GunItemOverlay, got " + replaced);
        addMarker(cn);
        return true;
    }

    // ==================== 5. BETTERCOMBAT-SUITE ====================

    static boolean patchBcTargetFinder(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "applyAttackRangeModifiers", "(Lnet/minecraft/world/entity/player/Player;D)D");
        resetMethodBody(mn);
        // params: 0=player, 1..2=attackRange
        // locals: 3=sources, 4=n, 5=ctx, 6..7=addSum, 8..9=mulProd, 10=i, 11=mod, 12=op
        LabelNode emptyRet = new LabelNode(), lp = new LabelNode(), chkMul = new LabelNode(),
            nx = new LabelNode(), done = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/bettercombat/api/client/AttackRangeExtensions",
            "sources", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLE, emptyRet));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/bettercombat/api/client/AttackRangeExtensions$Context"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/bettercombat/api/client/AttackRangeExtensions$Context",
            "<init>", "(Lnet/minecraft/world/entity/player/Player;D)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.DSTORE, 6)); // addSum
        il.add(new InsnNode(Opcodes.DCONST_1));
        il.add(new VarInsnNode(Opcodes.DSTORE, 8)); // mulProd
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10)); // i
        Object[] loopLocs = new Object[]{
            "net/minecraft/world/entity/player/Player", Opcodes.DOUBLE,
            "java/util/List", Opcodes.INTEGER,
            "net/bettercombat/api/client/AttackRangeExtensions$Context",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
        };
        il.add(lp);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Function"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/bettercombat/api/client/AttackRangeExtensions$Modifier"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/bettercombat/api/client/AttackRangeExtensions$Modifier",
            "operation", "()Lnet/bettercombat/api/client/AttackRangeExtensions$Operation;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/bettercombat/api/client/AttackRangeExtensions$Operation",
            "ADD", "Lnet/bettercombat/api/client/AttackRangeExtensions$Operation;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, chkMul));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/bettercombat/api/client/AttackRangeExtensions$Modifier",
            "value", "()D", false));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, nx));
        il.add(chkMul);
        Object[] mulLocs = Arrays.copyOf(loopLocs, loopLocs.length + 2);
        mulLocs[8] = "net/bettercombat/api/client/AttackRangeExtensions$Modifier";
        mulLocs[9] = "net/bettercombat/api/client/AttackRangeExtensions$Operation";
        il.add(new FrameNode(Opcodes.F_FULL, mulLocs.length, mulLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/bettercombat/api/client/AttackRangeExtensions$Operation",
            "MULTIPLY", "Lnet/bettercombat/api/client/AttackRangeExtensions$Operation;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, nx));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/bettercombat/api/client/AttackRangeExtensions$Modifier",
            "value", "()D", false));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 8));
        il.add(nx);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lp));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.DRETURN));
        il.add(emptyRet);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "net/minecraft/world/entity/player/Player", Opcodes.DOUBLE, "java/util/List", Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new InsnNode(Opcodes.DRETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchBcPacket(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "read",
            "(Lnet/minecraft/network/FriendlyByteBuf;)Lnet/bettercombat/network/Packets$AttackAnimation;");
        addLazyEnumCache(cn, "$s50$animHands", "$s50$getAnimHands", "net/bettercombat/logic/AnimatedHand");
        int n = replaceEnumValuesInMethod(cn, mn, "net/bettercombat/logic/AnimatedHand", "$s50$getAnimHands");
        if (n == 0) throw new IllegalStateException("No AnimatedHand.values() in Packets$AttackAnimation.read");
        addMarker(cn);
        return true;
    }

    // ==================== 6. EPIC KNIGHTS ====================

    static boolean patchEkPattern(ClassNode cn) {
        // PatternLayer is an interface; detect idempotency by checking for List.stream in filterFromUnregistered
        MethodNode mn = reqMethod(cn, "filterFromUnregistered", "(Ljava/util/List;)Ljava/util/List;");
        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name) && "java/util/List".equals(mi.owner)) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) return false;
        resetMethodBody(mn);
        // Zero-alloc fast-path: if all registered, return original list directly; allocate ArrayList lazily on first unregistered entry!
        // locals: 0=list, 1=n, 2=out, 3=i, 4=pair, 5=opt, 6=j
        LabelNode retOrig = new LabelNode(), lp = new LabelNode(), unreg = new LabelNode(),
            backfill = new LabelNode(), bfLoop = new LabelNode(), nx = new LabelNode(), done = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLE, retOrig));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // out
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // i
        Object[] loopLocs = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};
        il.add(lp);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst",
            "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey",
            "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, unreg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier",
            "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath",
            "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/magistuarmory/misc/HeraldryRegistry", "isRegistered",
            "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, unreg));
        // Registered: if out != null, add pair
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, nx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, nx));
        // Unregistered: if out == null, allocate ArrayList and copy [0..i-1]
        il.add(unreg);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, nx));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] bfLocs = new Object[]{
            "java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER
        };
        il.add(bfLoop);
        il.add(new FrameNode(Opcodes.F_FULL, bfLocs.length, bfLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, nx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, bfLoop));
        il.add(nx);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lp));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocs.length, loopLocs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(retOrig);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchEkLayerStream(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // Add private static List $s50$toPairs(List layers)
        if (!hasMethod(cn, "$s50$toPairs", "(Ljava/util/List;)Ljava/util/List;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "$s50$toPairs", "(Ljava/util/List;)Ljava/util/List;", null, null);
            LabelNode emptyLbl = new LabelNode(), lp = new LabelNode(), done = new LabelNode();
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new JumpInsnNode(Opcodes.IFLE, emptyLbl));
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
            Object[] locs = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};
            hi.add(lp);
            hi.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/entity/BannerPatternLayers$Layer"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BannerPatternLayers$Layer",
                "pattern", "()Lnet/minecraft/core/Holder;", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BannerPatternLayers$Layer",
                "color", "()Lnet/minecraft/world/item/DyeColor;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/datafixers/util/Pair", "of",
                "(Ljava/lang/Object;Ljava/lang/Object;)Lcom/mojang/datafixers/util/Pair;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new IincInsnNode(3, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lp));
            hi.add(done);
            hi.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new InsnNode(Opcodes.ARETURN));
            hi.add(emptyLbl);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/List", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"submit".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                    AbstractInsnNode indy = mi.getNext();
                    AbstractInsnNode mapM = indy != null ? indy.getNext() : null;
                    AbstractInsnNode tail1 = mapM != null ? mapM.getNext() : null;
                    if (indy instanceof InvokeDynamicInsnNode
                        && mapM instanceof MethodInsnNode && "map".equals(((MethodInsnNode) mapM).name)
                        && tail1 instanceof MethodInsnNode) {
                        MethodInsnNode t1 = (MethodInsnNode) tail1;
                        if ("java/util/stream/Stream".equals(t1.owner) && "toList".equals(t1.name)) {
                            next = t1.getNext();
                            mn.instructions.insertBefore(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "$s50$toPairs", "(Ljava/util/List;)Ljava/util/List;", false));
                            for (AbstractInsnNode rm : new AbstractInsnNode[]{mi, indy, mapM, t1}) {
                                mn.instructions.remove(rm);
                            }
                            replaced++;
                        } else if ("java/util/stream/Collectors".equals(t1.owner) && "toList".equals(t1.name)) {
                            // Collectors.toList() -> Stream.collect() -> checkcast List
                            AbstractInsnNode colM = t1.getNext();
                            AbstractInsnNode castL = colM != null ? colM.getNext() : null;
                            if (colM instanceof MethodInsnNode && "collect".equals(((MethodInsnNode) colM).name)
                                && castL instanceof TypeInsnNode && castL.getOpcode() == Opcodes.CHECKCAST) {
                                next = castL.getNext();
                                mn.instructions.insertBefore(mi, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, cn.name, "$s50$toPairs", "(Ljava/util/List;)Ljava/util/List;", false));
                                for (AbstractInsnNode rm : new AbstractInsnNode[]{mi, indy, mapM, t1, colM, castL}) {
                                    mn.instructions.remove(rm);
                                }
                                replaced++;
                            }
                        }
                    }
                }
                n = next;
            }
        }
        if (replaced == 0) throw new IllegalStateException("No layers.stream() matched in " + cn.name + ".submit");
        addMarker(cn);
        return true;
    }

    static boolean patchEkWeapon(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "getAttackDamage", "(Lnet/minecraft/world/item/ItemStack;)F");
        resetMethodBody(mn);
        LabelNode lp = new LabelNode(), nx = new LabelNode(), notFound = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAttributeModifiers",
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/component/ItemAttributeModifiers;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/ItemAttributeModifiers",
            "modifiers", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        Object[] locs = new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lp);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, notFound));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/component/ItemAttributeModifiers$Entry"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/ItemAttributeModifiers$Entry",
            "modifier", "()Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeModifier",
            "id", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BASE_ATTACK_DAMAGE_ID",
            "Lnet/minecraft/resources/Identifier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
            "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeModifier",
            "amount", "()D", false));
        il.add(new InsnNode(Opcodes.D2F));
        il.add(new InsnNode(Opcodes.FRETURN));
        il.add(nx);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lp));
        il.add(notFound);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/NoSuchElementException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/NoSuchElementException", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        addMarker(cn);
        return true;
    }

    static boolean patchEkKnight(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = reqMethod(cn, "getPlumeDecorationInfo",
            "(Lnet/minecraft/world/item/ItemStack;)Lcom/magistuarmory/item/ArmorDecorationItem$DecorationInfo;");
        resetMethodBody(mn);
        LabelNode retNull = new LabelNode(), lp = new LabelNode(), nx = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/magistuarmory/component/ModDataComponents",
            "ARMOR_DECORATION", "Ldev/architectury/registry/registries/RegistrySupplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/architectury/registry/registries/RegistrySupplier",
            "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/component/DataComponentType"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retNull));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/magistuarmory/item/ModItems",
            "BIG_PLUME_DECORATION", "Ldev/architectury/registry/registries/RegistrySupplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "dev/architectury/registry/registries/RegistrySupplier",
            "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/magistuarmory/item/DyeableArmorDecorationItem"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/magistuarmory/item/DyeableArmorDecorationItem",
            "getIdentifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
            "toString", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // target
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/magistuarmory/item/ArmorDecorationItem",
            "getDecorationTags", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/nbt/ListTag;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/magistuarmory/item/ArmorDecorationItem",
            "createDecorations", "(Lnet/minecraft/nbt/ListTag;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // list
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // n
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        Object[] locs = new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "java/lang/String",
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lp);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/magistuarmory/item/ArmorDecorationItem$DecorationInfo"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/magistuarmory/item/ArmorDecorationItem$DecorationInfo",
            "name", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nx));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(nx);
        il.add(new FrameNode(Opcodes.F_FULL, locs.length, locs, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lp));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    // ==================== 7. ARMOR OF THE AGES ====================

    static boolean patchAotaSetEffect(ClassNode cn) {
        if (hasMarker(cn)) return false;
        String[] activeSets = {
            "DOMARU_ACTIVE", "PHARAOH_ACTIVE", "QUETZALCOATL_ACTIVE", "HOLY_ACTIVE",
            "RAIJIN_ACTIVE", "IRON_PLATE_ACTIVE", "O_YOROI_ACTIVE", "CENTURION_ACTIVE",
            "ANUBIS_ACTIVE", "EXALTED_AURUM_ACTIVE", "BAMBOO_ACTIVE"
        };
        for (String sf : activeSets) {
            if (!hasField(cn, sf, "Ljava/util/Set;")) {
                throw new IllegalStateException("Missing set field " + sf + " in " + cn.name);
            }
        }
        // Add private static boolean $s50$shouldTick(Player)
        if (!hasMethod(cn, "$s50$shouldTick", "(Lnet/minecraft/world/entity/player/Player;)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "$s50$shouldTick", "(Lnet/minecraft/world/entity/player/Player;)Z", null, null);
            LabelNode chkSets = new LabelNode(), retTrue = new LabelNode();
            InsnList hi = h.instructions;
            // ItemStack head = player.getItemBySlot(EquipmentSlot.HEAD);
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "HEAD",
                "Lnet/minecraft/world/entity/EquipmentSlot;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)Lnet/minecraft/world/item/ItemStack;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, chkSets));
            hi.add(new LdcInsnNode("armoroftheages"));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM",
                "Lnet/minecraft/core/DefaultedRegistry;"));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem",
                "()Lnet/minecraft/world/item/Item;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey",
                "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace",
                "()Ljava/lang/String;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            // Check 11 active sets (skip HashSet lookup & getUUID if empty!)
            hi.add(chkSets);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
                "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack"
            }, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ACONST_NULL));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2)); // lazy UUID
            for (String sf : activeSets) {
                LabelNode nextSet = new LabelNode();
                LabelNode haveUuid = new LabelNode();
                hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, sf, "Ljava/util/Set;"));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
                hi.add(new JumpInsnNode(Opcodes.IFNE, nextSet));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hi.add(new JumpInsnNode(Opcodes.IFNONNULL, haveUuid));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                    "getUUID", "()Ljava/util/UUID;", false));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hi.add(haveUuid);
                hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                    "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "java/util/UUID"
                }, 0, new Object[]{}));
                hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, sf, "Ljava/util/Set;"));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
                hi.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
                hi.add(nextSet);
                hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                    "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "java/util/UUID"
                }, 0, new Object[]{}));
            }
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new InsnNode(Opcodes.IRETURN));
            hi.add(retTrue);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
                "net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack"
            }, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ICONST_1));
            hi.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        // Rewrite onPlayerTick(Player) with fast-path guard
        MethodNode mn = reqMethod(cn, "onPlayerTick", "(Lnet/minecraft/world/entity/player/Player;)V");
        resetMethodBody(mn);
        LabelNode retLbl = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
            "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retLbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "$s50$shouldTick",
            "(Lnet/minecraft/world/entity/player/Player;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
        String[] applies = {
            "applyDomaru", "applyPharaoh", "applyQuetzalcoatl", "applyHoly", "applyRaijin",
            "applyIronPlate", "applyOYoroi", "applyCenturion", "applyAnubis", "applyExaltedAurum", "applyBamboo"
        };
        for (String ap : applies) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, ap,
                "(Lnet/minecraft/world/entity/player/Player;)V", false));
        }
        il.add(retLbl);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // ==================== VERIFICATION & DISPATCH ====================

    static void verifyClass(byte[] bytes) throws Exception {
        ClassReader vcr = new ClassReader(bytes);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, false), 0);
        // Check duplicate (name, desc) fields & methods
        Set<String> fSeen = new HashSet<>();
        for (FieldNode f : vcn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fSeen.add(k)) throw new IllegalStateException("Duplicate field " + k + " in " + vcn.name);
        }
        Set<String> mSeen = new HashSet<>();
        for (MethodNode m : vcn.methods) {
            String k = m.name + m.desc;
            if (!mSeen.add(k)) throw new IllegalStateException("Duplicate method " + k + " in " + vcn.name);
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi
                    && vcn.name.equals(fi.owner)
                    && fi.name.startsWith("$s50$")) {
                    if (!fSeen.contains(fi.name + ":" + fi.desc)) {
                        throw new IllegalStateException("Missing synthetic field " + fi.name + ":" + fi.desc + " in " + vcn.name);
                    }
                }
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            throw new IllegalArgumentException("Usage: PatchS50Jar16 <key> <in> <out> <check|apply>");
        }
        String key = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        String mode = args[3];

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: read with 0 (never EXPAND_FRAMES), write with COMPUTE_MAXS only!
        cr.accept(cn, 0);

        boolean changed = switch (key) {
            case "tacz_tooltip" -> patchTaczTooltip(cn);
            case "tacz_hitbox" -> patchTaczHitbox(cn);
            case "tacz_rendertypes" -> patchTaczRenderTypes(cn);
            case "tacz_dataholder" -> patchTaczDataHolder(cn);
            case "tacz_bedrockgun" -> patchTaczBedrockGun(cn);
            case "tacz_kineticgun" -> patchTaczKineticGun(cn);
            case "tacz_soundmgr" -> patchTaczSoundMgr(cn);
            case "tacz_soundplay" -> patchTaczSoundPlay(cn);
            case "jeg_animgun" -> patchJegAnimGun(cn);
            case "jeg_gunitem" -> patchJegGunItem(cn);
            case "jeg_network" -> patchJegNetwork(cn);
            case "jeg_vehicle" -> patchJegVehicle(cn);
            case "jeg_decoy" -> patchJegDecoy(cn);
            case "jeg_hud" -> patchJegHud(cn);
            case "jeg_actions" -> patchJegActions(cn);
            case "ntgl_weaponitem" -> patchNtglWeaponItem(cn);
            case "ntgl_bbox" -> patchNtglBbox(cn);
            case "pb_craftingmenu" -> patchPbCraftingMenu(cn);
            case "pb_throwable", "pb_slowproj" -> patchPbProjectileTrailStream(cn);
            case "pb_features" -> patchPbFeatures(cn);
            case "pb_gunstate" -> patchPbGunState(cn);
            case "pb_animctrl" -> patchPbAnimCtrl(cn);
            case "pb_gunrenderer" -> patchPbGunRenderer(cn);
            case "pb_hud" -> patchPbHud(cn);
            case "bc_targetfinder" -> patchBcTargetFinder(cn);
            case "bc_packet" -> patchBcPacket(cn);
            case "ek_pattern" -> patchEkPattern(cn);
            case "ek_horse", "ek_heraldry", "ek_pavise" -> patchEkLayerStream(cn);
            case "ek_weapon" -> patchEkWeapon(cn);
            case "ek_knight" -> patchEkKnight(cn);
            case "aota_seteffect" -> patchAotaSetEffect(cn);
            default -> throw new IllegalArgumentException("Unknown patch key: " + key);
        };

        if (!changed) {
            System.out.println("CLEAN");
            return;
        }
        if ("apply".equals(mode)) {
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            verifyClass(outBytes);
            Files.write(outPath, outBytes);
        }
        System.out.println("CHANGED");
    }
}
"""


def rewrite_jar_preserving_jarjar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s50_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                    seen.add(name)
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.internal_attr = info.internal_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.extra = b""
                    if (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (name.lower().startswith("meta-inf/jarjar/") and name.lower().endswith(".jar"))
                    ):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def patch_mixin_compat_json(raw: bytes) -> bytes | None:
    text = raw.decode("utf-8")
    obj = json.loads(text)
    if obj.get("compatibilityLevel") == "JAVA_25":
        return None
    obj["compatibilityLevel"] = "JAVA_25"
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def patch_jij_mixin_compat(raw_jar: bytes, mixin_json_entry: str) -> bytes | None:
    with zipfile.ZipFile(io.BytesIO(raw_jar), "r") as zin:
        if mixin_json_entry not in zin.namelist():
            raise FileNotFoundError(f"Missing {mixin_json_entry} inside nested JiJ jar")
        updated = patch_mixin_compat_json(zin.read(mixin_json_entry))
        if updated is None:
            return None
        out_buf = io.BytesIO()
        seen: set[str] = set()
        with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in nested JiJ jar: {name}")
                seen.add(name)
                data = updated if name == mixin_json_entry else zin.read(name)
                out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                if (
                    info.is_dir()
                    or info.compress_type == zipfile.ZIP_STORED
                    or (name.lower().startswith("meta-inf/jarjar/") and name.lower().endswith(".jar"))
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_zi, data)
        return out_buf.getvalue()


def patch_model_textures_json(raw: bytes, texture_map: dict[str, str]) -> bytes | None:
    obj = json.loads(raw.decode("utf-8"))
    textures = obj.get("textures")
    if not isinstance(textures, dict):
        return None
    changed = False
    for key, val in list(textures.items()):
        if isinstance(val, str) and val in texture_map:
            textures[key] = texture_map[val]
            changed = True
    if not changed:
        return None
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def patch_lang_additions_json(raw: bytes, additions: dict[str, str]) -> bytes | None:
    obj = json.loads(raw.decode("utf-8"))
    changed = False
    for key, val in additions.items():
        if key not in obj:
            obj[key] = val
            changed = True
    if not changed:
        return None
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 JAR-16 Guns & Combat ASM bytecode patcher")
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Check if all patches are applied (exit 0 if clean)")
    mode_grp.add_argument("--apply", action="store_true", help="Apply all patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    parser.add_argument("mods_dir", type=Path, help="Directory containing the slice mod JARs")
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    mods_dir = args.mods_dir.resolve()
    if not mods_dir.is_dir():
        print(f"ERROR: not a directory: {mods_dir}", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    by_jar: dict[str, list[tuple[str, str]]] = {}
    for jar_name, entry, key in CLASS_TARGETS:
        by_jar.setdefault(jar_name, []).append((entry, key))

    pending = 0
    applied = 0

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar16_") as td_str:
        td = Path(td_str)
        src = td / "PatchS50Jar16.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=td,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        for jar_name in SLICE_JARS:
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                print(f"  SKIP missing: {jar_name}")
                continue
            replacements: dict[str, bytes] = {}
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                # 1. Mixin JSON compatibilityLevel upgrades
                for mjson in MIXIN_COMPAT_TARGETS.get(jar_name, ()):
                    if mjson not in names:
                        print(f"  MISSING_MIXIN_JSON {jar_name} :: {mjson}", file=sys.stderr)
                        return 2
                    updated = patch_mixin_compat_json(zf.read(mjson))
                    if updated is not None:
                        pending += 1
                        print(f"  [{mode.upper()}] CHANGED mixin_compat     {jar_name} :: {mjson}")
                        if args.apply:
                            replacements[mjson] = updated
                    else:
                        print(f"  [{mode.upper()}] CLEAN   mixin_compat     {jar_name} :: {mjson}")

                # 1b. Nested JiJ Mixin JSON compatibilityLevel upgrades (stored ZIP_STORED)
                for jij_entry, mjson in JIJ_MIXIN_COMPAT_TARGETS.get(jar_name, ()):
                    if jij_entry not in names:
                        print(f"  MISSING_JIJ {jar_name} :: {jij_entry}", file=sys.stderr)
                        return 2
                    updated_jij = patch_jij_mixin_compat(zf.read(jij_entry), mjson)
                    if updated_jij is not None:
                        pending += 1
                        print(f"  [{mode.upper()}] CHANGED jij_mixin_compat {jar_name} :: {jij_entry}!/{mjson}")
                        if args.apply:
                            replacements[jij_entry] = updated_jij
                    else:
                        print(f"  [{mode.upper()}] CLEAN   jij_mixin_compat {jar_name} :: {jij_entry}!/{mjson}")

                # 1c. Model texture fixes
                for model_entry, tex_map in MODEL_TEXTURE_FIXES.get(jar_name, ()):
                    if model_entry not in names:
                        print(f"  MISSING_MODEL {jar_name} :: {model_entry}", file=sys.stderr)
                        return 2
                    updated_model = patch_model_textures_json(zf.read(model_entry), tex_map)
                    if updated_model is not None:
                        pending += 1
                        print(f"  [{mode.upper()}] CHANGED model_tex_fix    {jar_name} :: {model_entry}")
                        if args.apply:
                            replacements[model_entry] = updated_model
                    else:
                        print(f"  [{mode.upper()}] CLEAN   model_tex_fix    {jar_name} :: {model_entry}")

                # 1d. Lang additions
                for lang_entry, additions in LANG_ADDITIONS.get(jar_name, ()):
                    if lang_entry not in names:
                        print(f"  MISSING_LANG {jar_name} :: {lang_entry}", file=sys.stderr)
                        return 2
                    updated_lang = patch_lang_additions_json(zf.read(lang_entry), additions)
                    if updated_lang is not None:
                        pending += 1
                        print(f"  [{mode.upper()}] CHANGED lang_fix         {jar_name} :: {lang_entry}")
                        if args.apply:
                            replacements[lang_entry] = updated_lang
                    else:
                        print(f"  [{mode.upper()}] CLEAN   lang_fix         {jar_name} :: {lang_entry}")

                # 2. Class bytecode patches
                for entry, key in by_jar.get(jar_name, ()):
                    if entry not in names:
                        print(f"  MISSING_CLASS {jar_name} :: {entry}", file=sys.stderr)
                        return 2
                    in_f = td / f"{key}.in.class"
                    out_f = td / f"{key}.out.class"
                    in_f.write_bytes(zf.read(entry))
                    run = subprocess.run(
                        [java, "-cp", f"{td}{sep}{asm_cp}", "PatchS50Jar16", key, str(in_f), str(out_f), mode],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                    )
                    if run.returncode != 0:
                        sys.stderr.write(f"FAIL {key} ({jar_name} :: {entry}):\n{run.stdout}{run.stderr}\n")
                        return 2
                    status = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else "UNKNOWN"
                    if status == "CHANGED":
                        pending += 1
                        print(f"  [{mode.upper()}] CHANGED {key:16s} {jar_name} :: {entry}")
                        if args.apply:
                            replacements[entry] = out_f.read_bytes()
                    else:
                        print(f"  [{mode.upper()}] CLEAN   {key:16s} {jar_name} :: {entry}")

            if args.apply and replacements:
                rewrite_jar_preserving_jarjar(jar_path, replacements)
                applied += len(replacements)

    print(f"=== SUMMARY: mode={mode} pending={pending} applied={applied} ===")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
