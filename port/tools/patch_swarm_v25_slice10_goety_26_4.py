#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + NBT + JSON patcher for goety-3.2.3.jar.

Addresses Wave 3 Slice 10 proven bugs & board findings (#4248, #4253, #4415, #4720, #4722, #4780, #4781):

Assets / Data:
  1. assets/goety/sounds.json: prefix all 133 unprefixed vanilla sound refs (verified 133/133 in MC 26.4 index 36.json)
     with `minecraft:`.
  2. 16 structure NBTs (15 under data/goety/structure/crypt/*.nbt + data/goety/structure/graveyard/basement_2.nbt):
     convert legacy `Owner: [I; a,b,c,d]` to lowercase UUID string for MC 26.4 `UUIDUtil.CODEC`, and remove
     `Item: {id:"minecraft:air"}` in `basement_2.nbt`.

Client / Input / Render / JEI / MC 26.4 Port:
  3. ColorUtil$ARGB: fix self-recursive `lerp(FII)I` -> `ARGB.srgbLerp(FII)I` and `opaque(I)I` -> `ARGB.opaque(I)I`.
  4. ClientEvents: SDL3 keycodes in `KeyInputs` (292->60, 293->61, 256->41, 290->58); null-guard `player` in `renderArm`
     and `RenderFire`; guard `targetList.isEmpty()` in `findNearby`.
  5. ModKeybindings: `key.goety.dismiss` 220 -> 49 (SDL3 KEY_BACKSLASH).
  6. DarkAnvilScreen: `addWidget` -> `addRenderableWidget`; SDL3 ESC 256 -> 41.
  7. FastFallDust$Provider: check `FallingBlock` before `getTintSource` and null-guard `getTintSource(blockstate, 0)`.
  8. EntityRadialMenuItem: unwrap `Optional<Float>` (`getFloatOr("Health", 0.0F)`) for `String.format("%.1f", ...)`.
  9. BossLoopMusic, PreBossLoopMusic, AggroBossLoopMusic: multiply by `trueVolume` instead of dividing.
 10. VineHookRenderer: alpha `255.0F` -> `1.0F` at `VertexConsumer.setColor(FFFF)`.
 11. BurrowingLaserRenderer, PrismaBeamRenderer, WaterJetRenderer: pass FOV degrees (float) to `Camera.getNearPlane(F)`
     instead of `getGameTimeDeltaPartialTick(false)`.
 12. ModBoatRenderer: remove redundant trailing `super.submit(...)` double-render.
 13. ClientInitEvents$1 (`colorBlock`): use thread-safe `level` parameter instead of `Minecraft.getInstance().level`.
 14. VoidShockBombModel: `Math.max(-10.0, ...)` -> `Math.max(-1.0, ...)`.
 15. WitchBrewCategory: rename Nether Wart duplicate slot `"catalystSlot"` -> `"netherWartSlot"`.

Mixins / Server / Gameplay / Worldgen / Network:
 16. RaidMixin: null-guard `raider` before dereferencing in `spawnCustomRaider`.
 17. EnderDragonMixin: make `@Inject` `cancellable = true` and return forwarded `hurt(...)` result to prevent double hit.
 18. IceBouquetTrapBlockEntity: only set `POWERED=false` when currently `true` (stops every-tick block update spam).
 19. ModTreeFeature: guard `lambda$place$0..3` and `setBlockKnownShape` with `WorldGenLevel.ensureCanWrite(pos)`.
 20. BlockFinder: fix `findIllagerWard` (both overloads) checking `new AABB(obeliskPos)` instead of `new AABB(blockPos)`.
 21. ServantUtil: guard `(ServerLevel)summoned.level()` in `FEET` branch (fixes client CCE on boots equip).
 22. Endersent: guard `ParticleUtil.circularParticles` calls with `level().isClientSide()` (dedicated server NCDFE).
 23. WitchBarterHelper: `decreaseTimer` sets `getTimer(witch) - 1` instead of `-1` and removes duplicate packet send.
 24. DarkScytheItem: remove `pPlayer.attack(pPlayer)` self-damage / StackOverflowError in `attackMobs`.
 25. SweetBerriedEffect: clamp `pAmplifier` to `[0, 3]` before `SweetBerryBushBlock.AGE`.
 26. WaystoneItem: bounds-check `getDirection` and `getFacing` against `DIRECTIONS.length`.
 27. CursedInfuserBlockEntity, GrimInfuserBlockEntity, CursedInfuserBlock, GrimInfuserBlock, NecroBrazierBlockEntity:
     replace fixed-size `NonNullList.clear()` (UnsupportedOperationException) with `oalgo$fillEmpty` / `inventory.clearContent()`.
 28. HoleBlockEntity: fix `readNetwork` bounds check `ordinal > 0 && ordinal < len + 1` -> `ordinal >= 0 && ordinal < len`.
 29. MandalaBlock: fix `affectNeighborsAfterRemoval` checking old `!state.is(this)` -> `!level.getBlockState(pos).is(this)`.
 30. BrewCauldronBlock: fix `entityInside` `if (remain != null)` -> `if (!remain.isEmpty())`.
 31. FocusBagContainer, BrewBagContainer, FocusPackContainer: fix `quickMoveStack` off-by-one (`11->10`, `21->20`).
 32. EternalCauldronContainer: fix early `return ItemStack.EMPTY` on successful `moveItemStackTo(0, 1)`.
 33. WBUpdatePacket: null-guard `packet.tag != null`.
 34. CSetDeltaMovement: require finite velocity components, clamp to `[-10.0, 10.0]`, and check distance `<= 64.0`.
 35. CTargetPlayerPacket: check distance `<= 64.0` before `mob.setTarget(player)`.
 36. QuakingSpell & Wight: bound downward `surroundTremor` loop with `blockPos.getY() >= level.getMinY()`.
 37. FrostNovaSpell & BarricadeSpell: fix `cooldown *= (int)discount` truncation -> `(int)(cooldown * discount)`.
 38. SonicBoomSpell: bound miss particle loop by `range + 7` instead of `destVec.length() + 7`.
 39. PrismaBeamSpell: guard `duration > 0`, clamp `d5` to `[0.0, 1.0]`, and guard `d3 > 1.0E-6`.
 40. ElectroOrbSpell: subtract `caster.position()` instead of `livingEntity.position()`.
 41. Gnasher$GnasherLookController: guard `getXRotD().isPresent()`.
 42. ModLeaveWaterGoal: un-invert `canContinueToUse` (`if (!this.shouldLeaveWater())`).
 43. Vizier: un-invert `GameRules.RAIDS` check in `die`.
 44. DeathArrow: replace no-op `heal(-voidDamage)` with `setHealth(Math.max(1.0F, getHealth() - voidDamage))`.
 45. ModFallingBlock: add `GOTO` after `DEBRIS` branch so it doesn't fall into `else` popup branch.
 46. VoidShock: apply `VOID_TOUCHED` to victim `entity` instead of shooter; guard `ds > 1.0E-4`.
 47. ModWitherSkull: check shooter `entity1 instanceof Player` instead of victim `livingEntity`.
 48. ScytheSlash: read `"Damage"` via `getFloatOr` into `setDamage` instead of `setLifespan`; guard block break server-side.
 49. Neollager: `itemstack.copy()` -> `itemstack.copyWithCount(1)` (banner dupe).
 50. HuntingIllagerEntity: remove 1 totem from `this.inventory` when equipping offhand (totem dupe).
 51. CryptSlimeServant: guard `dropCustomDeathLoot` with `this.shouldDropLoot(serverLevel)`.
 52. Ravaged: `10.0F / (this.getRavagedSize() + 1.0F)` (div0 Infinity).
 53. Doppelganger: cast bow from `getItemInHand(ProjectileUtil.getWeaponHoldingHand(...))` instead of mainhand.
 54. EnderKeeper: translate `getBoundingBox()` by delta `(vec3 - pos)` instead of absolute `vec3`.
 55. WitchStaff: extract brew via `WitchStaffItemHandler.get(stack).extractItem()`, pass brew to `setItem`/`getVelocity`,
     and do not shrink the staff.
 56. WindShrineExpansionStructure, WindShrineExits, CryptExits, CryptWingStructure: `Identifier.getPath()` -> `toString()`.
 57. ExtraServantTemplate: add missing abstract `OwnableEntity.getOwnerReference()`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames (never `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\goety-3.2.3.jar")

SOUNDS_JSON = "assets/goety/sounds.json"

NBT_TARGETS = (
    "data/goety/structure/crypt/catacomb_d.nbt",
    "data/goety/structure/crypt/corridor_corner_trap_a.nbt",
    "data/goety/structure/crypt/corridor_cross_trap_a.nbt",
    "data/goety/structure/crypt/corridor_straight_trap_a.nbt",
    "data/goety/structure/crypt/corridor_t_trap_a.nbt",
    "data/goety/structure/crypt/trap_hall_a.nbt",
    "data/goety/structure/crypt/trap_hall_b.nbt",
    "data/goety/structure/crypt/trap_hall_c.nbt",
    "data/goety/structure/crypt/trap_hall_d.nbt",
    "data/goety/structure/crypt/trap_hall_e.nbt",
    "data/goety/structure/crypt/trap_hall_f.nbt",
    "data/goety/structure/crypt/vault_a.nbt",
    "data/goety/structure/crypt/vault_b.nbt",
    "data/goety/structure/crypt/vault_c.nbt",
    "data/goety/structure/crypt/vault_d.nbt",
    "data/goety/structure/graveyard/basement_2.nbt",
)

CLASS_TARGETS = (
    "com/Polarice3/Goety/utils/ColorUtil$ARGB.class",
    "com/Polarice3/Goety/client/events/ClientEvents.class",
    "com/Polarice3/Goety/init/ModKeybindings.class",
    "com/Polarice3/Goety/client/gui/screen/inventory/DarkAnvilScreen.class",
    "com/Polarice3/Goety/client/particles/FastFallDust$Provider.class",
    "com/Polarice3/Goety/client/gui/radial/EntityRadialMenuItem.class",
    "com/Polarice3/Goety/client/audio/BossLoopMusic.class",
    "com/Polarice3/Goety/client/audio/AggroBossLoopMusic.class",
    "com/Polarice3/Goety/client/render/VineHookRenderer.class",
    "com/Polarice3/Goety/client/render/BurrowingLaserRenderer.class",
    "com/Polarice3/Goety/client/render/PrismaBeamRenderer.class",
    "com/Polarice3/Goety/client/render/WaterJetRenderer.class",
    "com/Polarice3/Goety/client/render/ModBoatRenderer.class",
    "com/Polarice3/Goety/init/ClientInitEvents$1.class",
    "com/Polarice3/Goety/client/render/model/VoidShockBombModel.class",
    "com/Polarice3/Goety/compat/jei/WitchBrewCategory.class",
    "com/Polarice3/Goety/mixin/RaidMixin.class",
    "com/Polarice3/Goety/mixin/EnderDragonMixin.class",
    "com/Polarice3/Goety/common/blocks/entities/IceBouquetTrapBlockEntity.class",
    "com/Polarice3/Goety/common/world/features/trees/features/ModTreeFeature.class",
    "com/Polarice3/Goety/utils/BlockFinder.class",
    "com/Polarice3/Goety/utils/ServantUtil.class",
    "com/Polarice3/Goety/common/entities/hostile/ender/Endersent.class",
    "com/Polarice3/Goety/utils/WitchBarterHelper.class",
    "com/Polarice3/Goety/common/items/equipment/DarkScytheItem.class",
    "com/Polarice3/Goety/common/effects/brew/block/SweetBerriedEffect.class",
    "com/Polarice3/Goety/common/items/WaystoneItem.class",
    "com/Polarice3/Goety/common/blocks/entities/CursedInfuserBlockEntity.class",
    "com/Polarice3/Goety/common/blocks/entities/GrimInfuserBlockEntity.class",
    "com/Polarice3/Goety/common/blocks/CursedInfuserBlock.class",
    "com/Polarice3/Goety/common/blocks/GrimInfuserBlock.class",
    "com/Polarice3/Goety/common/blocks/entities/NecroBrazierBlockEntity.class",
    "com/Polarice3/Goety/common/blocks/entities/HoleBlockEntity.class",
    "com/Polarice3/Goety/common/blocks/MandalaBlock.class",
    "com/Polarice3/Goety/common/blocks/BrewCauldronBlock.class",
    "com/Polarice3/Goety/client/inventory/container/FocusBagContainer.class",
    "com/Polarice3/Goety/client/inventory/container/BrewBagContainer.class",
    "com/Polarice3/Goety/client/inventory/container/FocusPackContainer.class",
    "com/Polarice3/Goety/client/inventory/container/EternalCauldronContainer.class",
    "com/Polarice3/Goety/common/capabilities/witchbarter/WBUpdatePacket.class",
    "com/Polarice3/Goety/common/network/client/CSetDeltaMovement.class",
    "com/Polarice3/Goety/common/network/client/CTargetPlayerPacket.class",
    "com/Polarice3/Goety/common/magic/spells/geomancy/QuakingSpell.class",
    "com/Polarice3/Goety/common/entities/hostile/Wight$AttackGoal.class",
    "com/Polarice3/Goety/common/magic/spells/frost/FrostNovaSpell.class",
    "com/Polarice3/Goety/common/magic/spells/geomancy/BarricadeSpell.class",
    "com/Polarice3/Goety/common/magic/spells/SonicBoomSpell.class",
    "com/Polarice3/Goety/common/magic/spells/abyss/PrismaBeamSpell.class",
    "com/Polarice3/Goety/common/magic/spells/storm/ElectroOrbSpell.class",
    "com/Polarice3/Goety/common/entities/ally/Gnasher$GnasherLookController.class",
    "com/Polarice3/Goety/common/entities/ai/ModLeaveWaterGoal.class",
    "com/Polarice3/Goety/common/entities/boss/Vizier.class",
    "com/Polarice3/Goety/common/entities/projectiles/DeathArrow.class",
    "com/Polarice3/Goety/common/entities/util/ModFallingBlock.class",
    "com/Polarice3/Goety/common/entities/projectiles/VoidShock.class",
    "com/Polarice3/Goety/common/entities/projectiles/ModWitherSkull.class",
    "com/Polarice3/Goety/common/entities/projectiles/ScytheSlash.class",
    "com/Polarice3/Goety/common/entities/ally/illager/Neollager.class",
    "com/Polarice3/Goety/common/entities/hostile/illagers/HuntingIllagerEntity.class",
    "com/Polarice3/Goety/common/entities/ally/CryptSlimeServant.class",
    "com/Polarice3/Goety/common/entities/ally/illager/raider/Ravaged.class",
    "com/Polarice3/Goety/common/entities/ally/Doppelganger.class",
    "com/Polarice3/Goety/common/entities/boss/EnderKeeper.class",
    "com/Polarice3/Goety/common/items/brew/WitchStaff.class",
    "com/Vivideru/Goety/common/world/structures/WindShrineExpansionStructure.class",
    "com/Vivideru/Goety/common/world/structures/WindShrineExits.class",
    "com/Vivideru/Goety/common/world/structures/crypt/CryptExits.class",
    "com/Vivideru/Goety/common/world/structures/crypt/CryptWingStructure.class",
    "com/Vivideru/Goety/common/entities/extra/ExtraServantTemplate.class",
    "com/Polarice3/Goety/common/entities/neutral/AbstractObsidianMonolith.class",
)

# ---------------------------------------------------------------------------
# Pure-Python deterministic NBT codec
# ---------------------------------------------------------------------------

def _read_nbt(data: bytes):
    buf = io.BytesIO(data)

    def rstr():
        n = struct.unpack(">H", buf.read(2))[0]
        return buf.read(n).decode("utf-8")

    def rtag(t: int):
        if t == 1:
            return ("byte", struct.unpack(">b", buf.read(1))[0])
        if t == 2:
            return ("short", struct.unpack(">h", buf.read(2))[0])
        if t == 3:
            return ("int", struct.unpack(">i", buf.read(4))[0])
        if t == 4:
            return ("long", struct.unpack(">q", buf.read(8))[0])
        if t == 5:
            return ("float", struct.unpack(">f", buf.read(4))[0])
        if t == 6:
            return ("double", struct.unpack(">d", buf.read(8))[0])
        if t == 7:
            n = struct.unpack(">i", buf.read(4))[0]
            return ("bytes", buf.read(n))
        if t == 8:
            return ("str", rstr())
        if t == 9:
            et = buf.read(1)[0]
            n = struct.unpack(">i", buf.read(4))[0]
            return ("list", et, [rtag(et) for _ in range(n)])
        if t == 10:
            items = []
            while True:
                et = buf.read(1)[0]
                if et == 0:
                    break
                nm = rstr()
                items.append((nm, et, rtag(et)))
            return ("comp", items)
        if t == 11:
            n = struct.unpack(">i", buf.read(4))[0]
            return ("ints", list(struct.unpack(f">{n}i", buf.read(4 * n))))
        if t == 12:
            n = struct.unpack(">i", buf.read(4))[0]
            return ("longs", list(struct.unpack(f">{n}q", buf.read(8 * n))))
        raise ValueError(f"Unknown NBT tag {t}")

    rt = buf.read(1)[0]
    rn = rstr()
    return rt, rn, rtag(rt)


def _write_nbt(rt: int, rn: str, root) -> bytes:
    buf = io.BytesIO()

    def wstr(s: str):
        b = s.encode("utf-8")
        buf.write(struct.pack(">H", len(b)))
        buf.write(b)

    def wtag(t: int, val):
        if t == 1:
            buf.write(struct.pack(">b", val[1]))
        elif t == 2:
            buf.write(struct.pack(">h", val[1]))
        elif t == 3:
            buf.write(struct.pack(">i", val[1]))
        elif t == 4:
            buf.write(struct.pack(">q", val[1]))
        elif t == 5:
            buf.write(struct.pack(">f", val[1]))
        elif t == 6:
            buf.write(struct.pack(">d", val[1]))
        elif t == 7:
            buf.write(struct.pack(">i", len(val[1])))
            buf.write(val[1])
        elif t == 8:
            wstr(val[1])
        elif t == 9:
            et, elems = val[1], val[2]
            buf.write(bytes([et]))
            buf.write(struct.pack(">i", len(elems)))
            for el in elems:
                wtag(et, el)
        elif t == 10:
            for nm, et, ev in val[1]:
                buf.write(bytes([et]))
                wstr(nm)
                wtag(et, ev)
            buf.write(b"\x00")
        elif t == 11:
            vals = val[1]
            buf.write(struct.pack(">i", len(vals)))
            buf.write(struct.pack(f">{len(vals)}i", *vals))
        elif t == 12:
            vals = val[1]
            buf.write(struct.pack(">i", len(vals)))
            buf.write(struct.pack(f">{len(vals)}q", *vals))
        else:
            raise ValueError(f"Unknown NBT tag {t}")

    buf.write(bytes([rt]))
    wstr(rn)
    wtag(rt, root)
    return buf.getvalue()


def _gzip_det(data: bytes) -> bytes:
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as gf:
        gf.write(data)
    return out.getvalue()


def _is_air_item(comp_val) -> bool:
    for nm, et, ev in comp_val[1]:
        if nm == "id" and et == 8 and ev[1] == "minecraft:air":
            return True
    return False


def _patch_nbt_node(val) -> bool:
    changed = False
    kind = val[0]
    if kind == "comp":
        new_items = []
        for nm, et, ev in val[1]:
            if nm == "Owner" and et == 11 and len(ev[1]) == 4:
                uid = str(uuid.UUID(bytes=struct.pack(">4i", *ev[1])))
                new_items.append((nm, 8, ("str", uid)))
                changed = True
            elif nm == "Item" and et == 10 and _is_air_item(ev):
                changed = True
            else:
                if _patch_nbt_node(ev):
                    changed = True
                new_items.append((nm, et, ev))
        val[1][:] = new_items
    elif kind == "list":
        for el in val[2]:
            if _patch_nbt_node(el):
                changed = True
    return changed


def patch_nbt_bytes(raw: bytes, check_only: bool) -> bytes | bool:
    is_gz = raw[:2] == b"\x1f\x8b"
    plain = gzip.decompress(raw) if is_gz else raw
    rt, rn, root = _read_nbt(plain)
    changed = _patch_nbt_node(root)
    if check_only:
        return changed
    if not changed:
        return raw
    out = _write_nbt(rt, rn, root)
    return _gzip_det(out) if is_gz else out


def patch_sounds_json(raw: bytes, existing_entries: set[str], check_only: bool) -> bytes | bool:
    data = json.loads(raw.decode("utf-8"))
    changed = False
    for _evt, body in data.items():
        if not isinstance(body, dict):
            continue
        sounds = body.get("sounds")
        if not isinstance(sounds, list):
            continue
        for i, entry in enumerate(sounds):
            if isinstance(entry, str):
                if ":" not in entry and f"assets/goety/sounds/{entry}.ogg" not in existing_entries:
                    sounds[i] = f"minecraft:{entry}"
                    changed = True
            elif isinstance(entry, dict):
                nm = entry.get("name")
                if isinstance(nm, str) and ":" not in nm and f"assets/goety/sounds/{nm}.ogg" not in existing_entries:
                    entry["name"] = f"minecraft:{nm}"
                    changed = True
    if check_only:
        return changed
    if not changed:
        return raw
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# Embedded OW2 ASM 9.x Java patcher (NO COMPUTE_FRAMES)
# ---------------------------------------------------------------------------

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice10Goety implements Opcodes {
    static final String M_FILL_EMPTY = "oalgo$fillEmpty";
    static final String M_CAN_WRITE = "oalgo$canWrite";
    static final String M_CLAMP_AGE = "oalgo$clampAge";
    static final String M_SAFE_DIR = "oalgo$safeDir";
    static final String M_SAFE_VEL = "oalgo$safeVel";
    static final String M_EQ_BOW = "oalgo$getBowItem";

    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String WORLD_GEN_LEVEL = "net/minecraft/world/level/WorldGenLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String DIRECTIONS = "com/Polarice3/Goety/utils/OalgoGoetyFast";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String ARGB = "net/minecraft/util/ARGB";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String ENTITY_REF = "net/minecraft/world/entity/EntityReference";

    static class Unpatched extends RuntimeException {
        Unpatched(String msg) { super(msg); }
    }

    static ClassNode readClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(F_NEW, locals.length, locals, stack.length, stack);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static boolean isIntConst(AbstractInsnNode n, int val) {
        if (n == null) return false;
        if (val >= -1 && val <= 5) return n.getOpcode() == ICONST_0 + val;
        if (n instanceof IntInsnNode ii && (ii.getOpcode() == BIPUSH || ii.getOpcode() == SIPUSH)) return ii.operand == val;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv == val;
        return false;
    }

    static AbstractInsnNode replaceIntConst(InsnList il, AbstractInsnNode n, int newVal) {
        AbstractInsnNode repl;
        if (newVal >= -1 && newVal <= 5) repl = new InsnNode(ICONST_0 + newVal);
        else if (newVal >= -128 && newVal <= 127) repl = new IntInsnNode(BIPUSH, newVal);
        else repl = new IntInsnNode(SIPUSH, newVal);
        il.set(n, repl);
        return repl;
    }

    static void addFillEmptyHelper(ClassNode cn) {
        if (hasMethod(cn, M_FILL_EMPTY, "(L" + NON_NULL_LIST + ";)V")) return;
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_FILL_EMPTY, "(L" + NON_NULL_LIST + ";)V", null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "fill", "(Ljava/util/List;Ljava/lang/Object;)V", false));
        il.add(new InsnNode(RETURN));
        m.maxLocals = 1;
        cn.methods.add(m);
    }

    static void requirePatch(boolean changed, boolean checkOnly, String msg) {
        if (!changed) throw new Unpatched(msg);
    }

    // -----------------------------------------------------------------------
    // 3. ColorUtil$ARGB: lerp -> ARGB.srgbLerp, opaque -> ARGB.opaque
    // -----------------------------------------------------------------------
    static byte[] patchColorUtilARGB(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode lerp = findMethod(cn, "lerp", "(FII)I");
        if (lerp != null) {
            for (AbstractInsnNode n = lerp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC && mi.owner.equals(cn.name) && mi.name.equals("lerp") && mi.desc.equals("(FII)I")) {
                    if (checkOnly) throw new Unpatched("ColorUtil$ARGB.lerp");
                    mi.owner = ARGB;
                    mi.name = "srgbLerp";
                    changed = true;
                }
            }
        }
        MethodNode op = findMethod(cn, "opaque", "(I)I");
        if (op != null) {
            for (AbstractInsnNode n = op.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC && mi.owner.equals(cn.name) && mi.name.equals("opaque") && mi.desc.equals("(I)I")) {
                    if (checkOnly) throw new Unpatched("ColorUtil$ARGB.opaque");
                    mi.owner = ARGB;
                    changed = true;
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 4. ClientEvents: SDL3 KeyInputs, null-guard player in renderArm/RenderFire, targetList.isEmpty() in findNearby
    // -----------------------------------------------------------------------
    static byte[] patchClientEvents(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;

        MethodNode key = findMethod(cn, "KeyInputs", null);
        if (key != null) {
            int[][] map = {{292, 60}, {293, 61}, {256, 41}, {290, 58}};
            for (AbstractInsnNode n = key.instructions.getFirst(); n != null; n = n.getNext()) {
                for (int[] pair : map) {
                    if (isIntConst(n, pair[0])) {
                        AbstractInsnNode nx = nextReal(n);
                        boolean match = (nx != null && (nx.getOpcode() == IF_ICMPNE || nx.getOpcode() == IF_ICMPEQ))
                                || (nx instanceof MethodInsnNode mi && mi.name.equals("isKeyDown"));
                        if (match) {
                            if (checkOnly) throw new Unpatched("ClientEvents.KeyInputs GLFW " + pair[0]);
                            n = replaceIntConst(key.instructions, n, pair[1]);
                            changed = true;
                            break;
                        }
                    }
                }
            }
        }

        // renderArm: insert if (player == null) return; after astore player
        MethodNode ra = findMethod(cn, "renderArm", null);
        if (ra != null && !hasMethod(cn, "oalgo$armGuarded", "()V")) {
            if (checkOnly) throw new Unpatched("ClientEvents.renderArm null guard");
            for (AbstractInsnNode n = ra.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(MINECRAFT) && fi.name.equals("player")) {
                    AbstractInsnNode st = nextReal(n);
                    if (st instanceof VarInsnNode vi && vi.getOpcode() == ASTORE) {
                        int slot = vi.var;
                        InsnList ins = new InsnList();
                        LabelNode ok = new LabelNode();
                        ins.add(new VarInsnNode(ALOAD, slot));
                        ins.add(new JumpInsnNode(IFNONNULL, ok));
                        ins.add(new InsnNode(RETURN));
                        ins.add(ok);
                        ins.add(fNew(new Object[]{"net/neoforged/neoforge/client/event/RenderArmEvent", "net/minecraft/client/player/AbstractClientPlayer"}, new Object[]{}));
                        ra.instructions.insert(st, ins);
                        changed = true;
                        break;
                    }
                }
            }
            MethodNode marker = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$armGuarded", "()V", null, null);
            marker.instructions.add(new InsnNode(RETURN));
            cn.methods.add(marker);
        }

        // RenderFire: add Minecraft.getInstance().player != null check
        MethodNode rf = findMethod(cn, "RenderFire", null);
        if (rf != null && !hasMethod(cn, "oalgo$fireGuarded", "()V")) {
            if (checkOnly) throw new Unpatched("ClientEvents.RenderFire null guard");
            InsnList head = new InsnList();
            LabelNode ok = new LabelNode();
            head.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            head.add(new FieldInsnNode(GETFIELD, MINECRAFT, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            head.add(new JumpInsnNode(IFNONNULL, ok));
            head.add(new InsnNode(RETURN));
            head.add(ok);
            head.add(fNew(new Object[]{"net/neoforged/neoforge/client/event/ExtractBlockScreenEffectEvent"}, new Object[]{}));
            rf.instructions.insert(head);
            MethodNode marker = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$fireGuarded", "()V", null, null);
            marker.instructions.add(new InsnNode(RETURN));
            cn.methods.add(marker);
            changed = true;
        }

        // findNearby: guard targetList.isEmpty() right before targetList.get(cycle)
        MethodNode fn = findMethod(cn, "findNearby", null);
        if (fn != null && !hasMethod(cn, "oalgo$safeTargetGet", "(Ljava/util/List;I)L" + LIVING + ";")) {
            if (checkOnly) throw new Unpatched("ClientEvents.findNearby targetList empty guard");
            for (AbstractInsnNode n = fn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("get") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                    AbstractInsnNode cc = nextReal(n);
                    if (cc instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && ti.desc.equals(ENTITY)) {
                        fn.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeTargetGet", "(Ljava/util/List;I)L" + LIVING + ";", false));
                        changed = true;
                        break;
                    }
                }
            }
            if (changed) {
                MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeTargetGet", "(Ljava/util/List;I)L" + LIVING + ";", null, null);
                InsnList il = m.instructions;
                LabelNode ok = new LabelNode();
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                il.add(new JumpInsnNode(IFEQ, ok));
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));
                il.add(ok);
                il.add(fNew(new Object[]{"java/util/List", INTEGER}, new Object[]{}));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                il.add(new InsnNode(IREM));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(CHECKCAST, LIVING));
                il.add(new InsnNode(ARETURN));
                m.maxLocals = 2;
                cn.methods.add(m);
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 5. ModKeybindings: key.goety.dismiss 220 -> 49
    // -----------------------------------------------------------------------
    static byte[] patchModKeybindings(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl != null) {
            for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "key.goety.dismiss".equals(ldc.cst)) {
                    AbstractInsnNode k = nextReal(n);
                    if (isIntConst(k, 220)) {
                        if (checkOnly) throw new Unpatched("ModKeybindings dismiss 220");
                        replaceIntConst(cl.instructions, k, 49);
                        changed = true;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 6. DarkAnvilScreen: addWidget -> addRenderableWidget; 256 -> 41
    // -----------------------------------------------------------------------
    static byte[] patchDarkAnvilScreen(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode si = findMethod(cn, "subInit", "()V");
        if (si != null) {
            for (AbstractInsnNode n = si.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("addWidget") && mi.owner.equals(cn.name)) {
                    if (checkOnly) throw new Unpatched("DarkAnvilScreen.subInit addWidget");
                    mi.name = "addRenderableWidget";
                    changed = true;
                }
            }
        }
        MethodNode kp = findMethod(cn, "keyPressed", null);
        if (kp != null) {
            for (AbstractInsnNode n = kp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isIntConst(n, 256)) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && nx.getOpcode() == IF_ICMPNE) {
                        if (checkOnly) throw new Unpatched("DarkAnvilScreen.keyPressed 256");
                        n = replaceIntConst(kp.instructions, n, 41);
                        changed = true;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 7. FastFallDust$Provider: null-guard getTintSource + check FallingBlock first
    // -----------------------------------------------------------------------
    static byte[] patchFastFallDustProvider(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$dustColor", null)) return null;
        if (checkOnly) throw new Unpatched("FastFallDust$Provider.createParticle");
        MethodNode m = findMethod(cn, "createParticle", null);
        if (m == null) return null;
        // Replace: getBlockColors().getTintSource(bs, 0).colorInWorld(bs, level, pos)
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("colorInWorld")) {
                AbstractInsnNode getTint = prevReal(n); // pos
                // Walk backwards to find getTintSource
                AbstractInsnNode cur = n.getPrevious();
                while (cur != null && !(cur instanceof MethodInsnNode m2 && m2.name.equals("getTintSource"))) {
                    cur = cur.getPrevious();
                }
                if (cur != null) {
                    // Replace colorInWorld call with static helper oalgo$dustColor(BlockTintSource, BlockState, BlockAndTintGetter, BlockPos)I
                    m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$dustColor",
                            "(Lnet/minecraft/client/color/block/BlockTintSource;L" + BLOCK_STATE + ";Lnet/minecraft/client/renderer/block/BlockAndTintGetter;L" + BLOCK_POS + ";)I", false));
                    found = true;
                    break;
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$dustColor",
                "(Lnet/minecraft/client/color/block/BlockTintSource;L" + BLOCK_STATE + ";Lnet/minecraft/client/renderer/block/BlockAndTintGetter;L" + BLOCK_POS + ";)I", null, null);
        InsnList il = h.instructions;
        LabelNode useTint = new LabelNode(), retDef = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/level/block/FallingBlock"));
        il.add(new JumpInsnNode(IFEQ, useTint));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/FallingBlock"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/FallingBlock", "getDustColor", "(L" + BLOCK_STATE + ";Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)I", false));
        il.add(new InsnNode(IRETURN));
        il.add(useTint);
        il.add(fNew(new Object[]{"net/minecraft/client/color/block/BlockTintSource", BLOCK_STATE, "net/minecraft/client/renderer/block/BlockAndTintGetter", BLOCK_POS}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, retDef));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/client/color/block/BlockTintSource", "colorInWorld", "(L" + BLOCK_STATE + ";Lnet/minecraft/client/renderer/block/BlockAndTintGetter;L" + BLOCK_POS + ";)I", true));
        il.add(new InsnNode(IRETURN));
        il.add(retDef);
        il.add(fNew(new Object[]{"net/minecraft/client/color/block/BlockTintSource", BLOCK_STATE, "net/minecraft/client/renderer/block/BlockAndTintGetter", BLOCK_POS}, new Object[]{}));
        il.add(new LdcInsnNode(-1));
        il.add(new InsnNode(IRETURN));
        h.maxLocals = 4;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 8. EntityRadialMenuItem: unwrap Optional<Float> from CompoundTag.getFloat
    // -----------------------------------------------------------------------
    static byte[] patchEntityRadialMenuItem(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "drawTooltips", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/CompoundTag") && mi.name.equals("getFloat") && mi.desc.equals("(Ljava/lang/String;)Ljava/util/Optional;")) {
                    if (checkOnly) throw new Unpatched("EntityRadialMenuItem.drawTooltips getFloat Optional");
                    InsnList repl = new InsnList();
                    repl.add(new InsnNode(FCONST_0));
                    repl.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getFloatOr", "(Ljava/lang/String;F)F", false));
                    repl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
                    m.instructions.insertBefore(n, repl);
                    m.instructions.remove(n);
                    changed = true;
                    break;
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 9. BossLoopMusic / PreBossLoopMusic / AggroBossLoopMusic: FDIV -> FMUL by trueVolume
    // -----------------------------------------------------------------------
    static byte[] patchBossMusic(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && fi.name.equals("trueVolume") && fi.desc.equals("F")) {
                    AbstractInsnNode op = nextReal(n);
                    if (op != null && op.getOpcode() == FDIV) {
                        if (checkOnly) throw new Unpatched(cn.name + ".tick fdiv trueVolume");
                        m.instructions.set(op, new InsnNode(FMUL));
                        changed = true;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 10. VineHookRenderer: alpha 255.0F -> 1.0F before setColor(FFFF)
    // -----------------------------------------------------------------------
    static byte[] patchVineHookRenderer(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("vertex0") && !m.name.equals("vertex")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("setColor") && mi.desc.equals("(FFFF)Lcom/mojang/blaze3d/vertex/VertexConsumer;")) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev instanceof LdcInsnNode ldc && Float.valueOf(255.0F).equals(ldc.cst)) {
                        if (checkOnly) throw new Unpatched("VineHookRenderer." + m.name + " alpha 255.0F");
                        m.instructions.set(prev, new InsnNode(FCONST_1));
                        changed = true;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 11. BurrowingLaserRenderer, PrismaBeamRenderer, WaterJetRenderer: FOV float instead of partialTick
    // -----------------------------------------------------------------------
    static byte[] patchBeamFov(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getNearPlane") && mi.desc.startsWith("(F)")) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev instanceof MethodInsnNode p2 && p2.name.equals("getGameTimeDeltaPartialTick")) {
                        if (checkOnly) throw new Unpatched(cn.name + "." + m.name + " getNearPlane(partialTick)");
                        // Walk back to invokevirtual getDeltaTracker()
                        AbstractInsnNode start = p2;
                        for (int k = 0; k < 5 && start != null; k++) {
                            if (start instanceof MethodInsnNode m0 && m0.owner.equals(MINECRAFT) && m0.name.equals("getInstance")) break;
                            start = start.getPrevious();
                        }
                        if (start != null && start instanceof MethodInsnNode m0 && m0.name.equals("getInstance")) {
                            AbstractInsnNode cur = start;
                            List<AbstractInsnNode> toRem = new ArrayList<>();
                            while (cur != null && cur != p2) {
                                toRem.add(cur);
                                cur = cur.getNext();
                            }
                            toRem.add(p2);
                            InsnList ins = new InsnList();
                            ins.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
                            ins.add(new FieldInsnNode(GETFIELD, MINECRAFT, "options", "Lnet/minecraft/client/Options;"));
                            ins.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/Options", "fov", "()Lnet/minecraft/client/OptionInstance;", false));
                            ins.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/OptionInstance", "get", "()Ljava/lang/Object;", false));
                            ins.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
                            ins.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                            ins.add(new InsnNode(I2F));
                            m.instructions.insertBefore(start, ins);
                            for (AbstractInsnNode r : toRem) m.instructions.remove(r);
                            changed = true;
                        }
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 12. ModBoatRenderer: remove redundant super.submit(...) double-render
    // -----------------------------------------------------------------------
    static byte[] patchModBoatRenderer(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "submit", "(Lnet/minecraft/client/renderer/entity/state/BoatRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V");
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL && mi.owner.equals("net/minecraft/client/renderer/entity/AbstractBoatRenderer") && mi.name.equals("submit")) {
                    if (checkOnly) throw new Unpatched("ModBoatRenderer.submit super.submit");
                    // Remove preceding aload 0..4 and the invokespecial
                    AbstractInsnNode a0 = n;
                    for (int k = 0; k < 5; k++) a0 = prevReal(a0);
                    List<AbstractInsnNode> rem = new ArrayList<>();
                    AbstractInsnNode c = a0;
                    while (c != null && c != n) { rem.add(c); c = c.getNext(); }
                    rem.add(n);
                    for (AbstractInsnNode r : rem) if (!(r instanceof LineNumberNode) && !(r instanceof LabelNode)) m.instructions.remove(r);
                    changed = true;
                    break;
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 13. ClientInitEvents$1: use level param instead of Minecraft.getInstance().level
    // -----------------------------------------------------------------------
    static byte[] patchClientInitEvents1(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$cauldronColor", null)) return null;
        MethodNode m = findMethod(cn, "colorInWorld", null);
        if (m == null) return null;
        if (checkOnly) throw new Unpatched("ClientInitEvents$1.colorInWorld");
        // Replace entire body: return (level != null && level.getBlockEntity(pos) instanceof BrewCauldronBlockEntity c) ? c.getColor() : BiomeColors.getAverageWaterColor(level, pos);
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        InsnList il = m.instructions;
        LabelNode fallback = new LabelNode();
        String CAULDRON = "com/Polarice3/Goety/common/blocks/entities/BrewCauldronBlockEntity";
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, fallback));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/client/renderer/block/BlockAndTintGetter", "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new TypeInsnNode(INSTANCEOF, CAULDRON));
        il.add(new JumpInsnNode(IFEQ, fallback));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new TypeInsnNode(CHECKCAST, CAULDRON));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CAULDRON, "getColor", "()I", false));
        il.add(new InsnNode(IRETURN));
        il.add(fallback);
        il.add(fNew(new Object[]{cn.name, BLOCK_STATE, "net/minecraft/client/renderer/block/BlockAndTintGetter", BLOCK_POS}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/renderer/BiomeColors", "getAverageWaterColor", "(Lnet/minecraft/client/renderer/block/BlockAndTintGetter;L" + BLOCK_POS + ";)I", false));
        il.add(new InsnNode(IRETURN));
        m.maxLocals = 5;
        MethodNode marker = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$cauldronColor", "()V", null, null);
        marker.instructions.add(new InsnNode(RETURN));
        cn.methods.add(marker);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 14. VoidShockBombModel: Math.max(-10.0, ...) -> Math.max(-1.0, ...)
    // -----------------------------------------------------------------------
    static byte[] patchVoidShockBombModel(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "setupAnim", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && Double.valueOf(-10.0).equals(ldc.cst)) {
                    if (checkOnly) throw new Unpatched("VoidShockBombModel -10.0");
                    ldc.cst = -1.0;
                    changed = true;
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 15. WitchBrewCategory: rename first "catalystSlot" (Nether Wart) -> "netherWartSlot"
    // -----------------------------------------------------------------------
    static byte[] patchWitchBrewCategory(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "setRecipe", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "netherWartSlot".equals(ldc.cst)) {
                    return null;
                }
            }
            int count = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "catalystSlot".equals(ldc.cst)) {
                    count++;
                    if (count == 1) {
                        if (checkOnly) throw new Unpatched("WitchBrewCategory dup catalystSlot");
                        ldc.cst = "netherWartSlot";
                        changed = true;
                    }
                }
            }
            if (changed && count < 2) {
                throw new IllegalStateException("WitchBrewCategory expected 2 catalystSlot literals, found " + count);
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 16. RaidMixin: null-guard raider in spawnCustomRaider
    // -----------------------------------------------------------------------
    static byte[] patchRaidMixin(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$raiderGuarded", "()V")) return null;
        MethodNode m = findMethod(cn, "spawnCustomRaider", null);
        if (m == null) return null;
        if (checkOnly) throw new Unpatched("RaidMixin.spawnCustomRaider null guard");
        InsnList head = new InsnList();
        LabelNode ok = new LabelNode();
        head.add(new VarInsnNode(ALOAD, 1));
        head.add(new JumpInsnNode(IFNONNULL, ok));
        head.add(new InsnNode(ACONST_NULL));
        head.add(new InsnNode(ARETURN));
        head.add(ok);
        head.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/raid/Raider", SERVER_LEVEL, BLOCK_POS}, new Object[]{}));
        m.instructions.insert(head);
        MethodNode mk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$raiderGuarded", "()V", null, null);
        mk.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mk);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 17. EnderDragonMixin: cancellable=true + setReturnValue
    // -----------------------------------------------------------------------
    static byte[] patchEnderDragonMixin(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "hurt", null);
        if (m == null || m.visibleAnnotations == null) return null;
        boolean already = false;
        AnnotationNode inj = null;
        for (AnnotationNode an : m.visibleAnnotations) {
            if (an.desc.equals("Lorg/spongepowered/asm/mixin/injection/Inject;")) {
                inj = an;
                if (an.values != null) {
                    for (int i = 0; i < an.values.size(); i += 2) {
                        if ("cancellable".equals(an.values.get(i)) && Boolean.TRUE.equals(an.values.get(i + 1))) {
                            already = true;
                        }
                    }
                }
            }
        }
        if (inj == null || already) return null;
        if (checkOnly) throw new Unpatched("EnderDragonMixin.hurt cancellable");
        if (inj.values == null) inj.values = new ArrayList<>();
        inj.values.add("cancellable");
        inj.values.add(Boolean.TRUE);
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/boss/enderdragon/EnderDragon") && mi.name.equals("hurt")) {
                AbstractInsnNode pop = nextReal(n);
                if (pop != null && pop.getOpcode() == POP) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ISTORE, 8));
                    repl.add(new VarInsnNode(ALOAD, 5));
                    repl.add(new VarInsnNode(ILOAD, 8));
                    repl.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
                    repl.add(new MethodInsnNode(INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
                    m.instructions.insertBefore(pop, repl);
                    m.instructions.remove(pop);
                    if (m.maxLocals < 9) m.maxLocals = 9;
                    break;
                }
            }
        }
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 18. IceBouquetTrapBlockEntity: only set POWERED=false when currently true
    // -----------------------------------------------------------------------
    static byte[] patchIceBouquetTrapBE(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$clearPowered", null)) return null;
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) return null;
        if (checkOnly) throw new Unpatched("IceBouquetTrapBlockEntity.tick POWERED spam");
        // Replace final setBlock call in tick() (the POWERED=false one) with helper oalgo$clearPowered(this)
        AbstractInsnNode lastSetBlock = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("setBlock")) {
                lastSetBlock = n;
            }
        }
        if (lastSetBlock == null) return null;
        // Replace setBlock with helper taking (Level, BlockPos, BlockState, int)Z
        m.instructions.set(lastSetBlock, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$clearPowered",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", false));
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$clearPowered",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", null, null);
        InsnList il = h.instructions;
        LabelNode skip = new LabelNode();
        String PROP = "com/Polarice3/Goety/common/blocks/IceBouquetTrapBlock";
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, PROP, "POWERED", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, skip));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "setBlock", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", false));
        il.add(new InsnNode(IRETURN));
        il.add(skip);
        il.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, INTEGER}, new Object[]{}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        h.maxLocals = 4;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 19. ModTreeFeature: guard lambda$place$0..3 and setBlockKnownShape with ensureCanWrite
    // -----------------------------------------------------------------------
    static byte[] patchModTreeFeature(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, M_CAN_WRITE, null)) return null;
        if (checkOnly) throw new Unpatched("ModTreeFeature ensureCanWrite guards");
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("lambda$place$") || m.name.equals("setBlockKnownShape")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("setBlock") && (mi.owner.equals(WORLD_GEN_LEVEL) || mi.owner.equals("net/minecraft/world/level/LevelWriter"))) {
                        AbstractInsnNode repl = new MethodInsnNode(INVOKESTATIC, cn.name, M_CAN_WRITE,
                                "(Lnet/minecraft/world/level/LevelWriter;L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", false);
                        m.instructions.set(n, repl);
                        n = repl;
                    }
                }
            }
        }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_CAN_WRITE,
                "(Lnet/minecraft/world/level/LevelWriter;L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", null, null);
        InsnList il = h.instructions;
        LabelNode doWrite = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(INSTANCEOF, WORLD_GEN_LEVEL));
        il.add(new JumpInsnNode(IFEQ, doWrite));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, WORLD_GEN_LEVEL));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, WORLD_GEN_LEVEL, "ensureCanWrite", "(L" + BLOCK_POS + ";)Z", true));
        il.add(new JumpInsnNode(IFNE, doWrite));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        il.add(doWrite);
        il.add(fNew(new Object[]{"net/minecraft/world/level/LevelWriter", BLOCK_POS, BLOCK_STATE, INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelWriter", "setBlock", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", true));
        il.add(new InsnNode(IRETURN));
        h.maxLocals = 4;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 20. BlockFinder:
    //     (a) findIllagerWard both overloads: new AABB(obeliskPos) -> new AABB(blockPos)
    //     (b) Null-guard entity/level/pos params on all Summon* / canTeleportTo methods
    //         calling getBoundingBox() (fixes P0 live NPE #5261 from AbstractObsidianMonolith).
    // -----------------------------------------------------------------------
    static void prependNullGuard(MethodNode m, int[] refSlots, Object[] paramTypes, InsnList retInsns) {
        InsnList g = new InsnList();
        LabelNode retLbl = new LabelNode();
        LabelNode okLbl = new LabelNode();
        for (int slot : refSlots) {
            g.add(new VarInsnNode(ALOAD, slot));
            g.add(new JumpInsnNode(IFNULL, retLbl));
        }
        g.add(new JumpInsnNode(GOTO, okLbl));
        g.add(retLbl);
        g.add(fNew(paramTypes, new Object[]{}));
        g.add(retInsns);
        g.add(okLbl);
        g.add(fNew(paramTypes, new Object[]{}));
        m.instructions.insert(g);
    }

    static byte[] patchBlockFinder(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("findIllagerWard")) continue;
            // In both overloads, `blockPos` is local 1! Check descriptor to be exact:
            int bpSlot = m.desc.contains("BlockPos;") ? 1 : -1;
            // For (ServerLevel, Player, int), blockPos is stored into local 3 right at start:
            if (bpSlot == -1 && m.desc.contains("Player;")) bpSlot = 3;
            if (bpSlot == -1) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL && mi.owner.equals(AABB) && mi.name.equals("<init>") && mi.desc.equals("(L" + BLOCK_POS + ";)V")) {
                    AbstractInsnNode arg = prevReal(n);
                    AbstractInsnNode nx = nextReal(n); // astore initialBB
                    AbstractInsnNode after = nextReal(nx); // new AABB
                    if (arg instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var != bpSlot && after instanceof TypeInsnNode ti && ti.desc.equals(AABB)) {
                        if (checkOnly) throw new Unpatched("BlockFinder.findIllagerWard " + m.desc);
                        vi.var = bpSlot;
                        changed = true;
                    }
                }
            }
        }
        if (!hasMethod(cn, "oalgo$summonNullGuarded", "()V")) {
            if (checkOnly) throw new Unpatched("BlockFinder Summon*/canTeleportTo entity null guards");
            int guarded = 0;
            for (MethodNode m : cn.methods) {
                if (m.name.equals("SummonPosition") && m.desc.equals("(L" + LEVEL + ";L" + ENTITY + ";DDD)L" + BLOCK_POS + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(DLOAD, 2));
                    r.add(new VarInsnNode(DLOAD, 4));
                    r.add(new VarInsnNode(DLOAD, 6));
                    r.add(new MethodInsnNode(INVOKESTATIC, BLOCK_POS, "containing", "(DDD)L" + BLOCK_POS + ";", false));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1}, new Object[]{LEVEL, ENTITY, DOUBLE, DOUBLE, DOUBLE}, r);
                    guarded++;
                } else if (m.name.equals("SummonPosition") && m.desc.equals("(L" + LEVEL + ";L" + ENTITY + ";L" + VEC3 + ";)L" + VEC3 + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(ALOAD, 2));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1, 2}, new Object[]{LEVEL, ENTITY, VEC3}, r);
                    guarded++;
                } else if (m.name.equals("SummonRadius") && m.desc.equals("(L" + BLOCK_POS + ";L" + ENTITY + ";L" + LEVEL + ";II)L" + BLOCK_POS + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(ALOAD, 0));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1, 2}, new Object[]{BLOCK_POS, ENTITY, LEVEL, INTEGER, INTEGER}, r);
                    guarded++;
                } else if ((m.name.equals("SummonAwayRadius") || m.name.equals("SummonWaterAwayRadius"))
                        && m.desc.equals("(L" + BLOCK_POS + ";L" + LIVING + ";L" + LEVEL + ";II)L" + BLOCK_POS + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(ALOAD, 0));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1, 2}, new Object[]{BLOCK_POS, LIVING, LEVEL, INTEGER, INTEGER}, r);
                    guarded++;
                } else if (m.name.equals("SummonRadiusSight") && m.desc.equals("(L" + BLOCK_POS + ";L" + LIVING + ";L" + LIVING + ";L" + LEVEL + ";I)L" + BLOCK_POS + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(ALOAD, 0));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1, 2, 3}, new Object[]{BLOCK_POS, LIVING, LIVING, LEVEL, INTEGER}, r);
                    guarded++;
                } else if (m.name.equals("SummonFurtherRadius") && m.desc.equals("(L" + BLOCK_POS + ";L" + LIVING + ";L" + LEVEL + ";)L" + BLOCK_POS + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(ALOAD, 0));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1, 2}, new Object[]{BLOCK_POS, LIVING, LEVEL}, r);
                    guarded++;
                } else if (m.name.equals("SummonFlyingRadius") && m.desc.equals("(L" + BLOCK_POS + ";L" + LIVING + ";L" + LEVEL + ";I)L" + BLOCK_POS + ";")) {
                    InsnList r = new InsnList();
                    r.add(new VarInsnNode(ALOAD, 0));
                    r.add(new InsnNode(ARETURN));
                    prependNullGuard(m, new int[]{0, 1, 2}, new Object[]{BLOCK_POS, LIVING, LEVEL, INTEGER}, r);
                    guarded++;
                } else if (m.name.equals("canTeleportTo") && m.desc.equals("(L" + LIVING + ";DDD)Z")) {
                    InsnList r = new InsnList();
                    r.add(new InsnNode(ICONST_0));
                    r.add(new InsnNode(IRETURN));
                    prependNullGuard(m, new int[]{0}, new Object[]{LIVING, DOUBLE, DOUBLE, DOUBLE}, r);
                    guarded++;
                }
            }
            if (guarded != 9) {
                throw new IllegalStateException("BlockFinder expected 9 guarded methods, got " + guarded);
            }
            MethodNode mk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$summonNullGuarded", "()V", null, null);
            mk.instructions.add(new InsnNode(RETURN));
            cn.methods.add(mk);
            changed = true;
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 58. AbstractObsidianMonolith: null-guard EntityType.create(...) in ownerlessBehavior
    //     before calling BlockFinder.SummonRadius (fixes P0 live NPE #5261).
    // -----------------------------------------------------------------------
    static byte[] patchAbstractObsidianMonolith(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$obsCreateGuarded", "()V")) return null;
        MethodNode m = findMethod(cn, "ownerlessBehavior", "()V");
        if (m == null) throw new IllegalStateException("AbstractObsidianMonolith.ownerlessBehavior missing");
        LabelNode skipLabel = null;
        VarInsnNode storeInsn = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (skipLabel == null && n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/Polarice3/Goety/utils/MobUtil")
                    && mi.name.equals("hasEntityTypesConfig")) {
                AbstractInsnNode jf = nextReal(n);
                if (jf instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    skipLabel = ji.label;
                }
            } else if (skipLabel != null && n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/entity/EntityType")
                    && mi.name.equals("create")
                    && mi.desc.equals("(L" + LEVEL + ";Lnet/minecraft/world/entity/EntitySpawnReason;)L" + ENTITY + ";")) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode vi && vi.getOpcode() == ASTORE) {
                    storeInsn = vi;
                    break;
                }
            }
        }
        if (skipLabel == null || storeInsn == null) {
            throw new IllegalStateException("AbstractObsidianMonolith.ownerlessBehavior create/skip anchor missing");
        }
        if (checkOnly) throw new Unpatched("AbstractObsidianMonolith.ownerlessBehavior EntityType.create null guard");
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, storeInsn.var));
        guard.add(new JumpInsnNode(IFNULL, skipLabel));
        guard.add(fNew(new Object[]{
                cn.name, INTEGER, SERVER_LEVEL, "net/minecraft/util/RandomSource",
                INTEGER, INTEGER,
                "net/minecraft/util/random/WeightedList",
                "net/minecraft/world/level/biome/MobSpawnSettings$SpawnerData",
                "net/minecraft/world/entity/EntityType",
                ENTITY
        }, new Object[]{}));
        m.instructions.insert(storeInsn, guard);
        MethodNode mk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$obsCreateGuarded", "()V", null, null);
        mk.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mk);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 21. ServantUtil: guard (ServerLevel)summoned.level() in FEET branch
    // -----------------------------------------------------------------------
    static byte[] patchServantUtil(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$spawnBoots", null)) return null;
        MethodNode m = findMethod(cn, "equipServantArmor", null);
        if (m == null) return null;
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && ti.desc.equals(SERVER_LEVEL)) {
                AbstractInsnNode nx = nextReal(n); // aload boots
                AbstractInsnNode sp = nextReal(nx); // spawnAtLocation
                if (sp instanceof MethodInsnNode mi && mi.name.equals("spawnAtLocation")) {
                    if (checkOnly) throw new Unpatched("ServantUtil.equipServantArmor ServerLevel cast");
                    // Replace checkcast + aload boots + spawnAtLocation with helper oalgo$spawnBoots(Mob, Level, ItemStack)ItemEntity
                    m.instructions.remove(n);
                    m.instructions.set(sp, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$spawnBoots",
                            "(Lnet/minecraft/world/entity/Mob;L" + LEVEL + ";L" + ITEM_STACK + ";)Lnet/minecraft/world/entity/item/ItemEntity;", false));
                    found = true;
                    break;
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$spawnBoots",
                "(Lnet/minecraft/world/entity/Mob;L" + LEVEL + ";L" + ITEM_STACK + ";)Lnet/minecraft/world/entity/item/ItemEntity;", null, null);
        InsnList il = h.instructions;
        LabelNode skip = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(INSTANCEOF, SERVER_LEVEL));
        il.add(new JumpInsnNode(IFEQ, skip));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(CHECKCAST, SERVER_LEVEL));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "spawnAtLocation", "(L" + SERVER_LEVEL + ";L" + ITEM_STACK + ";)Lnet/minecraft/world/entity/item/ItemEntity;", false));
        il.add(new InsnNode(ARETURN));
        il.add(skip);
        il.add(fNew(new Object[]{"net/minecraft/world/entity/Mob", LEVEL, ITEM_STACK}, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        h.maxLocals = 3;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 22. Endersent: guard ParticleUtil.circularParticles behind isClientSide()
    // -----------------------------------------------------------------------
    static byte[] patchEndersent(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        String desc = "(L" + LEVEL + ";Lnet/minecraft/core/particles/ParticleOptions;DDDDDDF)V";
        MethodNode existing = findMethod(cn, "oalgo$circularParticles", null);
        if (existing != null) {
            if (existing.desc.equals(desc)) return null;
            if (checkOnly) throw new Unpatched("Endersent oalgo$circularParticles wrong descriptor");
            cn.methods.remove(existing);
        } else {
            boolean found = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                            && mi.owner.equals("com/Polarice3/Goety/utils/ParticleUtil")
                            && mi.name.equals("circularParticles")
                            && mi.desc.equals(desc)) {
                        if (checkOnly) throw new Unpatched("Endersent ParticleUtil.circularParticles");
                        mi.owner = cn.name;
                        mi.name = "oalgo$circularParticles";
                        found = true;
                    }
                }
            }
            if (!found) return null;
        }
        // Wrap exact descriptor (Level, ParticleOptions, double, double, double, double, double, double, float)V
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$circularParticles", desc, null, null);
        InsnList il = h.instructions;
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, done));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(DLOAD, 2));
        il.add(new VarInsnNode(DLOAD, 4));
        il.add(new VarInsnNode(DLOAD, 6));
        il.add(new VarInsnNode(DLOAD, 8));
        il.add(new VarInsnNode(DLOAD, 10));
        il.add(new VarInsnNode(DLOAD, 12));
        il.add(new VarInsnNode(FLOAD, 14));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/Polarice3/Goety/utils/ParticleUtil", "circularParticles", desc, false));
        il.add(done);
        il.add(fNew(new Object[]{LEVEL, "net/minecraft/core/particles/ParticleOptions", DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE, FLOAT}, new Object[]{}));
        il.add(new InsnNode(RETURN));
        h.maxLocals = 15;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 23. WitchBarterHelper: decreaseTimer = getTimer(witch) - 1, no dup packet
    // -----------------------------------------------------------------------
    static byte[] patchWitchBarterHelper(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "decreaseTimer", null);
        if (m == null) return null;
        boolean already = true;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ICONST_M1) already = false;
        }
        if (already) return null;
        if (checkOnly) throw new Unpatched("WitchBarterHelper.decreaseTimer");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "getTimer", "(Lnet/minecraft/world/entity/raid/Raider;)I", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "setTimer", "(Lnet/minecraft/world/entity/raid/Raider;I)V", false));
        il.add(new InsnNode(RETURN));
        m.maxLocals = 1;
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 24. DarkScytheItem: remove pPlayer.attack(pPlayer) self-recursion
    // -----------------------------------------------------------------------
    static byte[] patchDarkScytheItem(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "attackMobs", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(PLAYER) && mi.name.equals("attack") && mi.desc.equals("(L" + ENTITY + ";)V")) {
                    AbstractInsnNode a1 = prevReal(n);
                    AbstractInsnNode a0 = prevReal(a1);
                    if (a0 instanceof VarInsnNode v0 && a1 instanceof VarInsnNode v1 && v0.getOpcode() == ALOAD && v1.getOpcode() == ALOAD && v0.var == v1.var) {
                        if (checkOnly) throw new Unpatched("DarkScytheItem.attackMobs self attack");
                        m.instructions.remove(a0);
                        m.instructions.remove(a1);
                        m.instructions.remove(n);
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 25. SweetBerriedEffect: clamp amplifier to [0, 3]
    // -----------------------------------------------------------------------
    static byte[] patchSweetBerriedEffect(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode existing = findMethod(cn, M_CLAMP_AGE, "(I)I");
        if (existing != null) {
            boolean badClamp = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("clamp") && mi.desc.equals("(III)I")) {
                    badClamp = true;
                    break;
                }
            }
            if (!badClamp) return null;
            if (checkOnly) throw new Unpatched("SweetBerriedEffect oalgo$clampAge Math.clamp(III)I");
            cn.methods.remove(existing);
        } else {
            MethodNode m = findMethod(cn, "applyBlockEffect", null);
            if (m == null) return null;
            boolean found = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Integer") && mi.name.equals("valueOf") && mi.desc.equals("(I)Ljava/lang/Integer;")) {
                    if (checkOnly) throw new Unpatched("SweetBerriedEffect age clamp");
                    m.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, cn.name, M_CLAMP_AGE, "(I)I", false));
                    found = true;
                    break;
                }
            }
            if (!found) return null;
        }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_CLAMP_AGE, "(I)I", null, null);
        InsnList il = h.instructions;
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false));
        il.add(new InsnNode(IRETURN));
        h.maxLocals = 1;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 26. WaystoneItem: bounds-check DIRECTIONS[index]
    // -----------------------------------------------------------------------
    static byte[] patchWaystoneItem(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, M_SAFE_DIR, null)) return null;
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("getDirection") && !m.name.equals("getFacing")) continue;
            if (!m.desc.equals("(Lnet/minecraft/nbt/CompoundTag;)L" + DIRECTION + ";")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == AALOAD) {
                    if (checkOnly) throw new Unpatched("WaystoneItem." + m.name + " DIRECTIONS AOOBE");
                    m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, M_SAFE_DIR, "([L" + DIRECTION + ";I)L" + DIRECTION + ";", false));
                    found = true;
                    break;
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_SAFE_DIR, "([L" + DIRECTION + ";I)L" + DIRECTION + ";", null, null);
        InsnList il = h.instructions;
        LabelNode bad = new LabelNode();
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFLT, bad));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IF_ICMPGE, bad));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(AALOAD));
        il.add(new InsnNode(ARETURN));
        il.add(bad);
        il.add(fNew(new Object[]{"[L" + DIRECTION + ";", INTEGER}, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        h.maxLocals = 2;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 27. NonNullList.clear() UOE -> Collections.fill(list, ItemStack.EMPTY)
    // -----------------------------------------------------------------------
    static byte[] patchNonNullListClear(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(NON_NULL_LIST) && mi.name.equals("clear") && mi.desc.equals("()V")) {
                    if (checkOnly) throw new Unpatched(cn.name + "." + m.name + " NonNullList.clear()");
                    AbstractInsnNode repl = new MethodInsnNode(INVOKESTATIC, cn.name, M_FILL_EMPTY, "(L" + NON_NULL_LIST + ";)V", false);
                    m.instructions.set(n, repl);
                    n = repl;
                    changed = true;
                }
            }
        }
        if (changed) {
            addFillEmptyHelper(cn);
            return emitVerified(cn);
        }
        return null;
    }

    // 27b. NecroBrazierBlockEntity.clearContent -> this.inventory.clearContent()
    static byte[] patchNecroBrazierBE(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "clearContent", "()V");
        if (m == null) return null;
        boolean hasClear = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(NON_NULL_LIST) && mi.name.equals("clear")) hasClear = true;
        }
        if (!hasClear) return null;
        if (checkOnly) throw new Unpatched("NecroBrazierBlockEntity.clearContent");
        m.instructions.clear();
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "inventory", "Lnet/minecraft/world/SimpleContainer;"));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/SimpleContainer", "clearContent", "()V", false));
        m.instructions.add(new InsnNode(RETURN));
        m.maxLocals = 1;
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 28. HoleBlockEntity.readNetwork: ordinal > 0 && ordinal < len + 1 -> ordinal >= 0 && ordinal < len
    // -----------------------------------------------------------------------
    static byte[] patchHoleBE(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "readNetwork", "(Lnet/minecraft/nbt/CompoundTag;)V");
        if (m == null) m = findMethod(cn, "readNetwork", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == IFLE) {
                    AbstractInsnNode nx = nextReal(n);
                    // Look for arraylength, iconst_1, iadd, if_icmpge
                    AbstractInsnNode p = nx;
                    for (int k = 0; k < 6 && p != null; k++) {
                        if (p.getOpcode() == ARRAYLENGTH && nextReal(p) != null && nextReal(p).getOpcode() == ICONST_1 && nextReal(nextReal(p)) != null && nextReal(nextReal(p)).getOpcode() == IADD) {
                            if (checkOnly) throw new Unpatched("HoleBlockEntity.readNetwork direction bounds");
                            m.instructions.set(n, new JumpInsnNode(IFLT, ((JumpInsnNode) n).label));
                            AbstractInsnNode ic1 = nextReal(p);
                            AbstractInsnNode iad = nextReal(ic1);
                            m.instructions.remove(ic1);
                            m.instructions.remove(iad);
                            changed = true;
                            break;
                        }
                        p = nextReal(p);
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 29. MandalaBlock.affectNeighborsAfterRemoval: !state.is(this) -> !level.getBlockState(pos).is(this)
    // -----------------------------------------------------------------------
    static byte[] patchMandalaBlock(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "affectNeighborsAfterRemoval", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_STATE) && mi.name.equals("is")
                    && (mi.desc.equals("(Lnet/minecraft/world/level/block/Block;)Z") || mi.desc.equals("(Ljava/lang/Object;)Z"))) {
                AbstractInsnNode a0 = prevReal(n); // aload 0 (this)
                AbstractInsnNode a1 = prevReal(a0); // aload 1 (state)
                if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 1) {
                    if (checkOnly) throw new Unpatched("MandalaBlock.affectNeighborsAfterRemoval old state check");
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 2)); // level (ServerLevel)
                    repl.add(new VarInsnNode(ALOAD, 3)); // pos (BlockPos)
                    repl.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
                    m.instructions.insertBefore(a1, repl);
                    m.instructions.remove(a1);
                    return emitVerified(cn);
                }
                break;
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 30. BrewCauldronBlock.entityInside: remain != null -> !remain.isEmpty()
    // -----------------------------------------------------------------------
    static byte[] patchBrewCauldronBlock(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "entityInside", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getCraftingRemainingItem")) {
                AbstractInsnNode cur = n;
                for (int k = 0; k < 20 && cur != null; k++) {
                    if (cur instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                        if (checkOnly) throw new Unpatched("BrewCauldronBlock.entityInside remain != null");
                        m.instructions.insertBefore(ji, new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
                        m.instructions.set(ji, new JumpInsnNode(IFNE, ji.label));
                        return emitVerified(cn);
                    }
                    cur = nextReal(cur);
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 31. Bag containers quickMoveStack off-by-one: 11->10 (FocusBag/BrewBag), 21->20 (FocusPack)
    // -----------------------------------------------------------------------
    static byte[] patchBagContainer(byte[] in, int oldN, int newN, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "quickMoveStack", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isIntConst(n, oldN)) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx != null && (nx.getOpcode() == IF_ICMPGE || nx.getOpcode() == ICONST_0 || nx.getOpcode() == ICONST_1
                            || (nx instanceof MethodInsnNode mi && mi.name.equals("getSlots"))
                            || (nx instanceof FieldInsnNode fi && fi.name.equals("slots"))
                            || (nx instanceof VarInsnNode vi && vi.getOpcode() == ALOAD))) {
                        if (checkOnly) throw new Unpatched(cn.name + ".quickMoveStack " + oldN);
                        n = replaceIntConst(m.instructions, n, newN);
                        changed = true;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 32. EternalCauldronContainer.quickMoveStack: don't early-return EMPTY on moveItemStackTo(0, 1) success
    // -----------------------------------------------------------------------
    static byte[] patchEternalCauldronContainer(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "quickMoveStack", null);
        if (m == null) return null;
        // Locate second moveItemStackTo (args 0, 1, false) followed by IFEQ -> if true returns ItemStack.EMPTY
        int idx = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("moveItemStackTo")) {
                idx++;
                if (idx == 2) {
                    AbstractInsnNode jf = nextReal(n);
                    AbstractInsnNode getEmpty = nextReal(jf);
                    AbstractInsnNode ret = nextReal(getEmpty);
                    if (jf instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ
                            && getEmpty instanceof FieldInsnNode fi && fi.owner.equals(ITEM_STACK) && fi.name.equals("EMPTY")
                            && ret != null && ret.getOpcode() == ARETURN) {
                        if (checkOnly) throw new Unpatched("EternalCauldronContainer.quickMoveStack early EMPTY");
                        // Find the end label right before `if (itemstack1.isEmpty())` (which is the jump target after the if/else chain)
                        // Safe replacement: invert? Wait - just jump to the common cleanup label (after the else-if chain!).
                        // Find `invokevirtual ItemStack.isEmpty()Z` after `jf`
                        // Reuse the existing cleanup label targeted by the first branch's GOTO (offset 72 -> 166).
                        LabelNode cleanLbl = null;
                        for (AbstractInsnNode c = m.instructions.getFirst(); c != null && c != n; c = c.getNext()) {
                            if (c instanceof JumpInsnNode jg && jg.getOpcode() == GOTO) {
                                cleanLbl = jg.label;
                            }
                        }
                        if (cleanLbl != null) {
                            m.instructions.insertBefore(getEmpty, new JumpInsnNode(GOTO, cleanLbl));
                            m.instructions.remove(getEmpty);
                            m.instructions.remove(ret);
                            return emitVerified(cn);
                        }
                    }
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 33. WBUpdatePacket: null-guard packet.tag before load
    // -----------------------------------------------------------------------
    static byte[] patchWBUpdatePacket(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        String desc = "(Lnet/minecraft/nbt/CompoundTag;Lcom/Polarice3/Goety/common/capabilities/witchbarter/IWitchBarter;)Lcom/Polarice3/Goety/common/capabilities/witchbarter/IWitchBarter;";
        MethodNode existing = findMethod(cn, "oalgo$safeLoad", null);
        if (existing != null) {
            if (existing.desc.equals(desc)) return null;
            if (checkOnly) throw new Unpatched("WBUpdatePacket oalgo$safeLoad wrong descriptor");
            cn.methods.remove(existing);
        } else {
            boolean found = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.endsWith("WitchBarterProvider") && mi.name.equals("load")) {
                        if (checkOnly) throw new Unpatched("WBUpdatePacket null tag guard");
                        m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeLoad", mi.desc, false));
                        found = true;
                    }
                }
            }
            if (!found) return null;
        }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeLoad", desc, null, null);
        InsnList il = h.instructions;
        LabelNode retBarter = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, retBarter));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/Polarice3/Goety/common/capabilities/witchbarter/WitchBarterProvider", "load", desc, false));
        il.add(new InsnNode(ARETURN));
        il.add(retBarter);
        il.add(fNew(new Object[]{"net/minecraft/nbt/CompoundTag", "com/Polarice3/Goety/common/capabilities/witchbarter/IWitchBarter"}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        h.maxLocals = 2;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 34. CSetDeltaMovement: finite + clamp [-10, 10] + distance <= 64
    // -----------------------------------------------------------------------
    static byte[] patchCSetDeltaMovement(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, M_SAFE_VEL, null)) return null;
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$consume$")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(ENTITY) && mi.name.equals("setDeltaMovement") && mi.desc.equals("(DDD)V")) {
                    if (checkOnly) throw new Unpatched("CSetDeltaMovement validation");
                    // Insert helper before setDeltaMovement: we need player too, so replace entire lambda body cleanly!
                    m.instructions.clear();
                    m.tryCatchBlocks.clear();
                    InsnList il = m.instructions;
                    il.add(new VarInsnNode(ALOAD, 0)); // Supplier ctx
                    il.add(new VarInsnNode(ALOAD, 1)); // CSetDeltaMovement packet
                    il.add(new MethodInsnNode(INVOKESTATIC, cn.name, M_SAFE_VEL, "(Ljava/util/function/Supplier;L" + cn.name + ";)V", false));
                    il.add(new InsnNode(RETURN));
                    found = true;
                    break;
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_SAFE_VEL,
                "(Ljava/util/function/Supplier;L" + cn.name + ";)V", null, null);
        InsnList il = h.instructions;
        LabelNode done = new LabelNode();
        // Check packet.x,y,z finite
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "x", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
        il.add(new JumpInsnNode(IFEQ, done));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "y", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
        il.add(new JumpInsnNode(IFEQ, done));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "z", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
        il.add(new JumpInsnNode(IFEQ, done));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "com/Polarice3/Goety/common/network/ModNetwork$Context"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/Polarice3/Goety/common/network/ModNetwork$Context", "getSender", "()L" + SERVER_PLAYER + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "mob", "I"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_LEVEL, "getEntity", "(I)L" + ENTITY + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, done));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "distanceToSqr", "(L" + ENTITY + ";)D", false));
        il.add(new LdcInsnNode(4096.0));
        il.add(new InsnNode(DCMPL));
        il.add(new JumpInsnNode(IFGT, done));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "x", "D"));
        il.add(new LdcInsnNode(-10.0));
        il.add(new LdcInsnNode(10.0));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "y", "D"));
        il.add(new LdcInsnNode(-10.0));
        il.add(new LdcInsnNode(10.0));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "z", "D"));
        il.add(new LdcInsnNode(-10.0));
        il.add(new LdcInsnNode(10.0));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "setDeltaMovement", "(DDD)V", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTFIELD, ENTITY, "needsSync", "Z"));
        il.add(done);
        il.add(fNew(new Object[]{"java/util/function/Supplier", cn.name}, new Object[]{}));
        il.add(new InsnNode(RETURN));
        h.maxLocals = 4;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 35. CTargetPlayerPacket: check distance <= 64 before mob.setTarget(player)
    // -----------------------------------------------------------------------
    static byte[] patchCTargetPlayerPacket(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$safeTarget", null)) return null;
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$consume$")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/Mob") && mi.name.equals("setTarget")) {
                    if (checkOnly) throw new Unpatched("CTargetPlayerPacket distance guard");
                    m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeTarget",
                            "(Lnet/minecraft/world/entity/Mob;L" + LIVING + ";)V", false));
                    found = true;
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeTarget",
                "(Lnet/minecraft/world/entity/Mob;L" + LIVING + ";)V", null, null);
        InsnList il = h.instructions;
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "distanceToSqr", "(L" + ENTITY + ";)D", false));
        il.add(new LdcInsnNode(4096.0));
        il.add(new InsnNode(DCMPL));
        il.add(new JumpInsnNode(IFGT, done));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/Mob", "setTarget", "(L" + LIVING + ";)V", false));
        il.add(done);
        il.add(fNew(new Object[]{"net/minecraft/world/entity/Mob", LIVING}, new Object[]{}));
        il.add(new InsnNode(RETURN));
        h.maxLocals = 2;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 36. QuakingSpell & Wight: bound downward surroundTremor loop with getMinY()
    // -----------------------------------------------------------------------
    static byte[] patchSurroundTremorMinY(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$belowOrMinY", null)) return null;
        MethodNode m = findMethod(cn, "surroundTremor", null);
        if (m == null) return null;
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(BLOCK_POS) && mi.name.equals("below") && mi.desc.equals("()L" + BLOCK_POS + ";")) {
                // Find enclosing loop condition `getRenderShape() != RenderShape.MODEL`
                AbstractInsnNode back = n.getPrevious();
                AbstractInsnNode cmp = null;
                for (int k = 0; k < 8 && back != null; k++) {
                    if (back instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPEQ) {
                        AbstractInsnNode f = prevReal(back);
                        if (f instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/world/level/block/RenderShape") && fi.name.equals("MODEL")) {
                            cmp = back;
                            break;
                        }
                    }
                    back = back.getPrevious();
                }
                if (cmp != null) {
                    // Check if local after `below()` is astore blockPos
                    AbstractInsnNode st = nextReal(n);
                    if (st instanceof VarInsnNode vi && vi.getOpcode() == ASTORE) {
                        if (checkOnly) throw new Unpatched(cn.name + ".surroundTremor unbounded below()");
                        // Right before `getRenderShape()` check, insert `if (blockPos.getY() < livingEntity.level().getMinY()) break;`
                        // Actually simpler: replace `blockState.getRenderShape()` + `getstatic MODEL`? No, call static helper:
                        // oalgo$shouldContinueDown(BlockState, BlockPos, LivingEntity)Z!
                        // Wait - finding `livingEntity` slot: in surroundTremor(LivingEntity, ...) slot 0 for static or 1 for instance
                        int leSlot = (m.access & ACC_STATIC) != 0 ? 0 : 1;
                        AbstractInsnNode gs = prevReal(prevReal(cmp)); // getRenderShape
                        AbstractInsnNode bsLoad = prevReal(gs);
                        if (gs instanceof MethodInsnNode mgs && mgs.name.equals("getRenderShape") && bsLoad instanceof VarInsnNode) {
                            InsnList args = new InsnList();
                            args.add(new VarInsnNode(ALOAD, vi.var));
                            args.add(new VarInsnNode(ALOAD, leSlot));
                            args.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$belowOrMinY",
                                    "(L" + BLOCK_STATE + ";L" + BLOCK_POS + ";L" + LIVING + ";)Z", false));
                            m.instructions.insertBefore(gs, args);
                            m.instructions.remove(gs);
                            m.instructions.remove(prevReal(cmp)); // getstatic MODEL
                            m.instructions.set(cmp, new JumpInsnNode(IFEQ, ((JumpInsnNode) cmp).label));
                            found = true;
                            break;
                        }
                    }
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$belowOrMinY",
                "(L" + BLOCK_STATE + ";L" + BLOCK_POS + ";L" + LIVING + ";)Z", null, null);
        InsnList il = h.instructions;
        LabelNode stop = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "level", "()L" + LEVEL + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getMinY", "()I", false));
        il.add(new JumpInsnNode(IF_ICMPLT, stop));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getRenderShape", "()Lnet/minecraft/world/level/block/RenderShape;", false));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/RenderShape", "MODEL", "Lnet/minecraft/world/level/block/RenderShape;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, stop));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));
        il.add(stop);
        il.add(fNew(new Object[]{BLOCK_STATE, BLOCK_POS, LIVING}, new Object[]{}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        h.maxLocals = 3;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 37. FrostNovaSpell & BarricadeSpell: cooldown = (int)(cooldown * discount)
    // -----------------------------------------------------------------------
    static byte[] patchCooldownDiscount(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode m = findMethod(cn, "SpellResult", null);
        if (m != null) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getCooldownDiscount")) {
                    AbstractInsnNode d2i = nextReal(n);
                    AbstractInsnNode imul = nextReal(d2i);
                    if (d2i != null && d2i.getOpcode() == D2I && imul != null && imul.getOpcode() == IMUL) {
                        if (checkOnly) throw new Unpatched(cn.name + ".SpellResult cooldown discount truncation");
                        // Stack before getCooldownDiscount: [cooldown(int), caster] -> after: [cooldown(int), discount(double)]
                        // Swap: replace D2I/IMUL with a static helper (ID)I? Wait: use static helper oalgo$applyDiscount(ID)I!
                        m.instructions.remove(d2i);
                        m.instructions.set(imul, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$applyDiscount", "(ID)I", false));
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (!changed) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$applyDiscount", "(ID)I", null, null);
        h.instructions.add(new VarInsnNode(ILOAD, 0));
        h.instructions.add(new InsnNode(I2D));
        h.instructions.add(new VarInsnNode(DLOAD, 1));
        h.instructions.add(new InsnNode(DMUL));
        h.instructions.add(new InsnNode(D2I));
        h.instructions.add(new InsnNode(IRETURN));
        h.maxLocals = 3;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 38. SonicBoomSpell: replace Math.floor(destVec.length()) + 7.0 with (double)range + 7.0
    // -----------------------------------------------------------------------
    static byte[] patchSonicBoomSpell(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "SpellResult", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("floor")) {
                AbstractInsnNode len = prevReal(n);
                AbstractInsnNode vecLoad = prevReal(len);
                if (len instanceof MethodInsnNode ml && ml.owner.equals(VEC3) && ml.name.equals("length") && vecLoad instanceof VarInsnNode) {
                    if (checkOnly) throw new Unpatched("SonicBoomSpell destVec.length() loop");
                    // `range` is local 6 (SpellResult: this=0, worldIn=1, caster=2, staff=3, spellStat=4, potency=5, range=6)
                    // Wait: verify local 6 is int via inspecting ISTORE before getSingleTarget or simply find `i2d` / `range` — safer: hard check `range` slot by finding `getRange()I`!
                    int rangeSlot = -1;
                    for (AbstractInsnNode c = m.instructions.getFirst(); c != null; c = c.getNext()) {
                        if (c instanceof MethodInsnNode mr && mr.name.equals("getRange")) {
                            AbstractInsnNode st = nextReal(c);
                            if (st instanceof VarInsnNode vs && vs.getOpcode() == ISTORE) { rangeSlot = vs.var; break; }
                        }
                    }
                    if (rangeSlot < 0) return null;
                    m.instructions.insertBefore(vecLoad, new VarInsnNode(ILOAD, rangeSlot));
                    m.instructions.insertBefore(vecLoad, new InsnNode(I2D));
                    m.instructions.remove(vecLoad);
                    m.instructions.remove(len);
                    m.instructions.remove(n);
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 39. PrismaBeamSpell: guard duration==0, clamp d5 in [0,1], guard d3 > 1e-6
    // -----------------------------------------------------------------------
    static byte[] patchPrismaBeamSpell(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$safeScale", null)) return null;
        MethodNode m = findMethod(cn, "useSpell", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("castDuration")) {
                AbstractInsnNode i2d = nextReal(n);
                AbstractInsnNode ddiv = nextReal(i2d);
                if (i2d != null && i2d.getOpcode() == I2D && ddiv != null && ddiv.getOpcode() == DDIV) {
                    if (checkOnly) throw new Unpatched("PrismaBeamSpell duration div0 hang");
                    m.instructions.remove(i2d);
                    m.instructions.set(ddiv, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeScale", "(DI)D", false));
                    // Also clamp d4 step `1.8 - d5` safely by clamping d5 to [0.0, 1.0] in helper!
                    // And guard d3 == 0 right after `Math.sqrt`:
                    for (AbstractInsnNode s = ddiv; s != null; s = s.getNext()) {
                        if (s instanceof MethodInsnNode ms && ms.owner.equals("java/lang/Math") && ms.name.equals("sqrt")) {
                            AbstractInsnNode st = nextReal(s); // dstore d3
                            if (st instanceof VarInsnNode vd && vd.getOpcode() == DSTORE) {
                                InsnList g = new InsnList();
                                LabelNode ok = new LabelNode();
                                g.add(new VarInsnNode(DLOAD, vd.var));
                                g.add(new LdcInsnNode(1.0E-6));
                                g.add(new InsnNode(DCMPG));
                                g.add(new JumpInsnNode(IFGT, ok));
                                g.add(new InsnNode(RETURN));
                                g.add(ok);
                                // Wait: frame locals vary; safer to skip early return and instead replace `sqrt` with `Math.max(1e-6, sqrt)`!
                                m.instructions.insert(s, new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
                                m.instructions.insert(s, new LdcInsnNode(1.0E-6));
                                break;
                            }
                        }
                    }
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeScale", "(DI)D", null, null);
                    InsnList il = h.instructions;
                    LabelNode zero = new LabelNode();
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new JumpInsnNode(IFLE, zero));
                    il.add(new VarInsnNode(DLOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new InsnNode(I2D));
                    il.add(new InsnNode(DDIV));
                    il.add(new InsnNode(DCONST_0));
                    il.add(new InsnNode(DCONST_1));
                    il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "clamp", "(DDD)D", false));
                    il.add(new InsnNode(DRETURN));
                    il.add(zero);
                    il.add(fNew(new Object[]{DOUBLE, INTEGER}, new Object[]{}));
                    il.add(new InsnNode(DCONST_0));
                    il.add(new InsnNode(DRETURN));
                    h.maxLocals = 3;
                    cn.methods.add(h);
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 40. ElectroOrbSpell: subtract caster.position() instead of livingEntity.position()
    // -----------------------------------------------------------------------
    static byte[] patchElectroOrbSpell(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "SpellResult", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(VEC3) && mi.name.equals("subtract")) {
                AbstractInsnNode posCall = prevReal(n);
                AbstractInsnNode targetLoad = prevReal(posCall);
                if (posCall instanceof MethodInsnNode mp && mp.name.equals("position") && targetLoad instanceof VarInsnNode vt && vt.getOpcode() == ALOAD && vt.var != 2) {
                    if (checkOnly) throw new Unpatched("ElectroOrbSpell subtracts target instead of caster");
                    vt.var = 2; // caster
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 41. Gnasher$GnasherLookController.tick: guard getXRotD().isPresent()
    // -----------------------------------------------------------------------
    static byte[] patchGnasherLookController(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$safeXRot", null)) return null;
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("get")) {
                if (checkOnly) throw new Unpatched("GnasherLookController unguarded getXRotD().get()");
                m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeXRot", "(Ljava/util/Optional;)Ljava/lang/Object;", false));
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeXRot", "(Ljava/util/Optional;)Ljava/lang/Object;", null, null);
                InsnList il = h.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new InsnNode(FCONST_0));
                il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                il.add(new InsnNode(ARETURN));
                h.maxLocals = 1;
                cn.methods.add(h);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 42. ModLeaveWaterGoal.canContinueToUse: un-invert shouldLeaveWater()
    // -----------------------------------------------------------------------
    static byte[] patchModLeaveWaterGoal(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "canContinueToUse", "()Z");
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("shouldLeaveWater")) {
                AbstractInsnNode jf = nextReal(n);
                if (jf instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    if (checkOnly) throw new Unpatched("ModLeaveWaterGoal inverted canContinueToUse");
                    m.instructions.set(ji, new JumpInsnNode(IFNE, ji.label));
                    return emitVerified(cn);
                }
                break;
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 43. Vizier.die: un-invert !getGameRule(GameRules.RAIDS, true)
    // -----------------------------------------------------------------------
    static byte[] patchVizier(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "die", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getGameRule")) {
                AbstractInsnNode jf = nextReal(n);
                while (jf != null && jf.getOpcode() != IFNE && jf.getOpcode() != IFEQ) {
                    if (jf instanceof TypeInsnNode || (jf instanceof MethodInsnNode mm && mm.name.equals("booleanValue"))) {
                        jf = nextReal(jf);
                    } else {
                        break;
                    }
                }
                if (jf instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    if (checkOnly) throw new Unpatched("Vizier.die inverted GameRules.RAIDS");
                    m.instructions.set(ji, new JumpInsnNode(IFEQ, ji.label));
                    return emitVerified(cn);
                }
                break;
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 44. DeathArrow.doPostHurtEffects: heal(-voidDamage) -> setHealth(Math.max(1.0F, getHealth() - voidDamage))
    // -----------------------------------------------------------------------
    static byte[] patchDeathArrow(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$voidHurt", null)) return null;
        MethodNode m = findMethod(cn, "doPostHurtEffects", null);
        if (m == null) return null;
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(LIVING) && mi.name.equals("heal") && mi.desc.equals("(F)V")) {
                AbstractInsnNode neg = prevReal(n);
                if (neg != null && neg.getOpcode() == FNEG) {
                    if (checkOnly) throw new Unpatched("DeathArrow heal(-voidDamage) no-op");
                    m.instructions.remove(neg);
                    m.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$voidHurt", "(L" + LIVING + ";F)V", false));
                    found = true;
                }
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$voidHurt", "(L" + LIVING + ";F)V", null, null);
        InsnList il = h.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(FCONST_1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "getHealth", "()F", false));
        il.add(new VarInsnNode(FLOAD, 1));
        il.add(new InsnNode(FSUB));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "setHealth", "(F)V", false));
        il.add(new InsnNode(RETURN));
        h.maxLocals = 2;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 45. ModFallingBlock.tick: add GOTO after DEBRIS branch so it skips MOBILE's else
    // -----------------------------------------------------------------------
    static byte[] patchModFallingBlock(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) return null;
        // Find `if (getMode() == DEBRIS)` jump target, check if instruction right before target is NOT GOTO
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("DEBRIS")) {
                AbstractInsnNode je = nextReal(n);
                if (je instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPNE) {
                    AbstractInsnNode beforeTarget = prevReal(ji.label);
                    if (beforeTarget != null && beforeTarget.getOpcode() != GOTO && beforeTarget.getOpcode() != RETURN) {
                        if (checkOnly) throw new Unpatched("ModFallingBlock.tick DEBRIS falls into else");
                        m.instructions.insertBefore(ji.label, new InsnNode(RETURN));
                        return emitVerified(cn);
                    }
                    break;
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 46. VoidShock: VOID_TOUCHED on victim (not shooter) + guard ds > 1e-4
    // -----------------------------------------------------------------------
    static byte[] patchVoidShock(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode hit = findMethod(cn, "onHitEntity", null);
        if (hit != null) {
            for (AbstractInsnNode n = hit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.name.equals("VOID_TOUCHED")) {
                    // Replace `living` (local 5) with victim `entity` (local 2) in the 3 checks/addEffect? Simpler: check if helper absent
                    if (!hasMethod(cn, "oalgo$applyVoidTouched", null)) {
                        if (checkOnly) throw new Unpatched("VoidShock.onHitEntity applies VOID_TOUCHED to shooter");
                        // Replace addEffect call to target `entity` (local 2) using static helper oalgo$applyVoidTouched(Entity, MobEffectInstance)Z
                        AbstractInsnNode cur = n;
                        while (cur != null && !(cur instanceof MethodInsnNode mi && mi.name.equals("addEffect"))) cur = cur.getNext();
                        if (cur != null) {
                            hit.instructions.insertBefore(cur, new VarInsnNode(ALOAD, 2)); // victim `entity`
                            hit.instructions.set(cur, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$applyVoidTouched",
                                    "(L" + LIVING + ";Lnet/minecraft/world/effect/MobEffectInstance;L" + ENTITY + ";)Z", false));
                            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$applyVoidTouched",
                                    "(L" + LIVING + ";Lnet/minecraft/world/effect/MobEffectInstance;L" + ENTITY + ";)Z", null, null);
                            InsnList il = h.instructions;
                            LabelNode no = new LabelNode();
                            il.add(new VarInsnNode(ALOAD, 2));
                            il.add(new TypeInsnNode(INSTANCEOF, LIVING));
                            il.add(new JumpInsnNode(IFEQ, no));
                            il.add(new VarInsnNode(ALOAD, 2));
                            il.add(new TypeInsnNode(CHECKCAST, LIVING));
                            il.add(new VarInsnNode(ALOAD, 1));
                            il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "addEffect", "(Lnet/minecraft/world/effect/MobEffectInstance;)Z", false));
                            il.add(new InsnNode(IRETURN));
                            il.add(no);
                            il.add(fNew(new Object[]{LIVING, "net/minecraft/world/effect/MobEffectInstance", ENTITY}, new Object[]{}));
                            il.add(new InsnNode(ICONST_0));
                            il.add(new InsnNode(IRETURN));
                            h.maxLocals = 3;
                            cn.methods.add(h);
                            changed = true;
                        }
                    }
                    break;
                }
            }
        }
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (tick != null && !hasMethod(cn, "oalgo$safeDs", null)) {
            for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("sqrt")) {
                    if (checkOnly) throw new Unpatched("VoidShock.tick div0 ds");
                    tick.instructions.insert(n, new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
                    tick.instructions.insert(n, new LdcInsnNode(1.0E-4));
                    MethodNode mk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeDs", "()V", null, null);
                    mk.instructions.add(new InsnNode(RETURN));
                    cn.methods.add(mk);
                    changed = true;
                    break;
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 47. ModWitherSkull.onHitEntity: check shooter (local 4) instead of victim (local 8)
    // -----------------------------------------------------------------------
    static byte[] patchModWitherSkull(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "onHitEntity", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("enchantedFocus")) {
                AbstractInsnNode aLoad = prevReal(n);
                if (aLoad instanceof VarInsnNode vp && vp.getOpcode() == ALOAD) {
                    // Find `entity1 instanceof Player` right before:
                    AbstractInsnNode cur = aLoad;
                    for (int k = 0; k < 8 && cur != null; k++) {
                        if (cur instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && ti.desc.equals(PLAYER)) {
                            AbstractInsnNode tgt = prevReal(cur);
                            AbstractInsnNode cc = nextReal(cur);
                            if (tgt instanceof VarInsnNode vt && vt.var != 4) {
                                // Find `this.getOwner()` local slot!
                                int ownerSlot = -1;
                                for (AbstractInsnNode g = m.instructions.getFirst(); g != null; g = g.getNext()) {
                                    if (g instanceof MethodInsnNode mo && mo.name.equals("getOwner")) {
                                        AbstractInsnNode st = nextReal(g);
                                        if (st instanceof VarInsnNode vs && vs.getOpcode() == ASTORE) { ownerSlot = vs.var; break; }
                                    }
                                }
                                if (ownerSlot < 0) return null;
                                if (checkOnly) throw new Unpatched("ModWitherSkull checks victim instead of shooter");
                                vt.var = ownerSlot;
                                // Find the checkcast Player right after IFEQ
                                AbstractInsnNode check = cur;
                                for (int j = 0; j < 4 && check != null; j++) {
                                    if (check instanceof TypeInsnNode t2 && t2.getOpcode() == CHECKCAST && t2.desc.equals(PLAYER)) {
                                        AbstractInsnNode prev2 = prevReal(check);
                                        if (prev2 instanceof VarInsnNode v2) v2.var = ownerSlot;
                                        break;
                                    }
                                    check = nextReal(check);
                                }
                                return emitVerified(cn);
                            }
                            break;
                        }
                        cur = cur.getPrevious();
                    }
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 48. ScytheSlash: read "Damage" into setDamage(getFloatOr); guard block break server-side
    // -----------------------------------------------------------------------
    static byte[] patchScytheSlash(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        MethodNode rd = findMethod(cn, "readAdditionalSaveData", null);
        if (rd != null) {
            for (AbstractInsnNode n = rd.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && "Damage".equals(ldc.cst)) {
                    AbstractInsnNode get = nextReal(nextReal(n));
                    AbstractInsnNode set = nextReal(get);
                    if (set instanceof MethodInsnNode ms && ms.name.equals("setLifespan")) {
                        if (checkOnly) throw new Unpatched("ScytheSlash loads Damage into setLifespan");
                        AbstractInsnNode defZero = nextReal(n);
                        rd.instructions.set(defZero, new LdcInsnNode(7.5F));
                        ((MethodInsnNode) get).name = "getFloatOr";
                        ((MethodInsnNode) get).desc = "(Ljava/lang/String;F)F";
                        ms.name = "setDamage";
                        ms.desc = "(F)V";
                        changed = true;
                        break;
                    }
                }
            }
        }
        MethodNode tk = findMethod(cn, "tick", "()V");
        if (tk != null && !hasMethod(cn, "oalgo$breakServer", null)) {
            for (AbstractInsnNode n = tk.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("com/Polarice3/Goety/utils/BlockFinder") && mi.name.equals("breakBlock")) {
                    if (checkOnly) throw new Unpatched("ScytheSlash client-side breakBlock");
                    tk.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$breakServer", mi.desc, false));
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$breakServer", mi.desc, null, null);
                    InsnList il = h.instructions;
                    LabelNode skip = new LabelNode();
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                    il.add(new JumpInsnNode(IFNE, skip));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new VarInsnNode(ALOAD, 3));
                    il.add(new MethodInsnNode(INVOKESTATIC, "com/Polarice3/Goety/utils/BlockFinder", "breakBlock", mi.desc, false));
                    il.add(new InsnNode(IRETURN));
                    il.add(skip);
                    il.add(fNew(new Object[]{LEVEL, BLOCK_POS, ITEM_STACK, ENTITY}, new Object[]{}));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new InsnNode(IRETURN));
                    h.maxLocals = 4;
                    cn.methods.add(h);
                    changed = true;
                    break;
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 49. Neollager.mobInteract: itemstack.copy() -> copyWithCount(1)
    // -----------------------------------------------------------------------
    static byte[] patchNeollager(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "mobInteract", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("copy") && mi.desc.equals("()L" + ITEM_STACK + ";")) {
                if (checkOnly) throw new Unpatched("Neollager banner dupe copy()");
                m.instructions.insertBefore(n, new InsnNode(ICONST_1));
                mi.name = "copyWithCount";
                mi.desc = "(I)L" + ITEM_STACK + ";";
                return emitVerified(cn);
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 50. HuntingIllagerEntity.tick: copyWithCount(1) + shrink(1) on inventory totem
    // -----------------------------------------------------------------------
    static byte[] patchHuntingIllager(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$takeTotem", null)) return null;
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("TOTEM_OF_UNDYING")) {
                AbstractInsnNode setSlot = n;
                for (int k = 0; k < 10 && setSlot != null; k++) {
                    if (setSlot instanceof MethodInsnNode ms && ms.name.equals("setItemSlot")) break;
                    setSlot = nextReal(setSlot);
                }
                if (setSlot != null && setSlot instanceof MethodInsnNode ms && ms.name.equals("setItemSlot")) {
                    if (checkOnly) throw new Unpatched("HuntingIllagerEntity totem dupe");
                    // Replace setItemSlot(slot, stack) with helper oalgo$takeTotem(this, slot, stack)
                    m.instructions.set(ms, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$takeTotem",
                            "(L" + cn.name + ";Lnet/minecraft/world/entity/EquipmentSlot;L" + ITEM_STACK + ";)V", false));
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$takeTotem",
                            "(L" + cn.name + ";Lnet/minecraft/world/entity/EquipmentSlot;L" + ITEM_STACK + ";)V", null, null);
                    InsnList il = h.instructions;
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new InsnNode(ICONST_1));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "split", "(I)L" + ITEM_STACK + ";", false));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "setItemSlot", "(Lnet/minecraft/world/entity/EquipmentSlot;L" + ITEM_STACK + ";)V", false));
                    il.add(new InsnNode(RETURN));
                    h.maxLocals = 3;
                    cn.methods.add(h);
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 51. CryptSlimeServant.dropCustomDeathLoot: guard with shouldDropLoot(serverLevel)
    // -----------------------------------------------------------------------
    static byte[] patchCryptSlimeServant(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$lootGuarded", "()V")) return null;
        MethodNode m = findMethod(cn, "dropCustomDeathLoot", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL && mi.name.equals("dropCustomDeathLoot")) {
                if (checkOnly) throw new Unpatched("CryptSlimeServant.dropCustomDeathLoot missing shouldDropLoot");
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(ALOAD, 0));
                g.add(new VarInsnNode(ALOAD, 1));
                g.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "shouldDropLoot", "(L" + SERVER_LEVEL + ";)Z", false));
                g.add(new JumpInsnNode(IFNE, ok));
                g.add(new InsnNode(RETURN));
                g.add(ok);
                g.add(fNew(new Object[]{cn.name, SERVER_LEVEL, "net/minecraft/world/damagesource/DamageSource", INTEGER}, new Object[]{}));
                m.instructions.insert(n, g);
                MethodNode mk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$lootGuarded", "()V", null, null);
                mk.instructions.add(new InsnNode(RETURN));
                cn.methods.add(mk);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 52. Ravaged.cannibalize: 10.0F / (getRavagedSize() + 1.0F)
    // -----------------------------------------------------------------------
    static byte[] patchRavaged(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        MethodNode m = findMethod(cn, "cannibalize", "(I)V");
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == FDIV) {
                AbstractInsnNode f1 = nextReal(n);
                AbstractInsnNode fadd = nextReal(f1);
                if (f1 != null && f1.getOpcode() == FCONST_1 && fadd != null && fadd.getOpcode() == FADD) {
                    if (checkOnly) throw new Unpatched("Ravaged.cannibalize div0");
                    m.instructions.remove(n);
                    m.instructions.insert(fadd, new InsnNode(FDIV));
                    return emitVerified(cn);
                }
                break;
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 53. Doppelganger.performRangedAttack: use bow from weapon holding hand, not hardcoded mainhand
    // -----------------------------------------------------------------------
    static byte[] patchDoppelganger(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, M_EQ_BOW, null)) return null;
        MethodNode m = findMethod(cn, "performRangedAttack", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/BowItem") && mi.name.equals("customArrow")) {
                // Find preceding getMainHandItem + checkcast BowItem -> replace entire sequence with helper oalgo$customArrow(this, arrow, ammo)
                AbstractInsnNode cur = n.getPrevious();
                AbstractInsnNode getMain = null;
                while (cur != null) {
                    if (cur instanceof MethodInsnNode m2 && m2.name.equals("getMainHandItem")) {
                        getMain = cur;
                        break;
                    }
                    cur = cur.getPrevious();
                }
                if (getMain != null) {
                    if (checkOnly) throw new Unpatched("Doppelganger blind BowItem mainhand cast");
                    // Replace `this.getMainHandItem().getItem() (BowItem)` + `...getMainHandItem()` by keeping stack clean via static helper:
                    // Even simpler: replace ALL `getMainHandItem()` between `getProjectile` and `customArrow` with `oalgo$getBowItem(this)`!
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_EQ_BOW, "(L" + LIVING + ";)L" + ITEM_STACK + ";", null, null);
                    InsnList il = h.instructions;
                    LabelNode mainOk = new LabelNode();
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "getMainHandItem", "()L" + ITEM_STACK + ";", false));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false));
                    il.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/item/BowItem"));
                    il.add(new JumpInsnNode(IFNE, mainOk));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "getOffhandItem", "()L" + ITEM_STACK + ";", false));
                    il.add(new InsnNode(ARETURN));
                    il.add(mainOk);
                    il.add(fNew(new Object[]{LIVING}, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, LIVING, "getMainHandItem", "()L" + ITEM_STACK + ";", false));
                    il.add(new InsnNode(ARETURN));
                    h.maxLocals = 1;
                    cn.methods.add(h);
                    for (AbstractInsnNode r = m.instructions.getFirst(); r != null; r = r.getNext()) {
                        if (r instanceof MethodInsnNode mr && mr.name.equals("getMainHandItem")) {
                            m.instructions.set(r, new MethodInsnNode(INVOKESTATIC, cn.name, M_EQ_BOW, "(L" + LIVING + ";)L" + ITEM_STACK + ";", false));
                        }
                    }
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 54. EnderKeeper.teleportTowards: getBoundingBox().move(vec3) -> delta (vec3 - pos)
    // -----------------------------------------------------------------------
    static byte[] patchEnderKeeper(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$boxAt", null)) return null;
        MethodNode m = findMethod(cn, "teleportTowards", null);
        if (m == null) return null;
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(AABB) && mi.name.equals("move") && mi.desc.equals("(L" + VEC3 + ";)L" + AABB + ";")) {
                if (checkOnly) throw new Unpatched("EnderKeeper.teleportTowards AABB.move(absPos)");
                // Replace `aabb.move(vec3)` with `oalgo$boxAt(aabb, vec3, this)`? Wait: `this` is local 0, push via inserting before `move`?
                // Actually: `aabb` and `vec3` are on stack. Insert `aload 0` then call `oalgo$boxAt(AABB, Vec3, Entity)AABB`!
                m.instructions.insertBefore(n, new VarInsnNode(ALOAD, 0));
                AbstractInsnNode repl = new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$boxAt", "(L" + AABB + ";L" + VEC3 + ";L" + ENTITY + ";)L" + AABB + ";", false);
                m.instructions.set(n, repl);
                n = repl;
                found = true;
            }
        }
        if (!found) return null;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$boxAt", "(L" + AABB + ";L" + VEC3 + ";L" + ENTITY + ";)L" + AABB + ";", null, null);
        InsnList il = h.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, VEC3, "x", "D"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "getX", "()D", false));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, VEC3, "y", "D"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "getY", "()D", false));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETFIELD, VEC3, "z", "D"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "getZ", "()D", false));
        il.add(new InsnNode(DSUB));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "move", "(DDD)L" + AABB + ";", false));
        il.add(new InsnNode(ARETURN));
        h.maxLocals = 3;
        cn.methods.add(h);
        return emitVerified(cn);
    }

    // -----------------------------------------------------------------------
    // 55. WitchStaff.use: extract brew instead of throwing/shrinking the staff
    // -----------------------------------------------------------------------
    static byte[] patchWitchStaff(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "oalgo$extractBrew", null)) return null;
        MethodNode m = findMethod(cn, "use", null);
        if (m == null) return null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("ThrownBrew") && mi.name.equals("setItem")) {
                if (checkOnly) throw new Unpatched("WitchStaff.use throws & shrinks staff");
                // Replace `itemstack` (local 4) passed to setItem & getVelocity with extracted brew stored in local 7; remove itemstack.shrink(1).
                AbstractInsnNode ld = prevReal(n);
                InsnList ex = new InsnList();
                ex.add(new VarInsnNode(ALOAD, 4));
                ex.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$extractBrew", "(L" + ITEM_STACK + ";)L" + ITEM_STACK + ";", false));
                ex.add(new VarInsnNode(ASTORE, 7));
                ex.add(new VarInsnNode(ALOAD, 7));
                m.instructions.insertBefore(ld, ex);
                m.instructions.remove(ld);
                // Replace getVelocity(itemstack) with getVelocity(brew)
                for (AbstractInsnNode c = n; c != null; c = c.getNext()) {
                    if (c instanceof MethodInsnNode mv && mv.name.equals("getVelocity")) {
                        AbstractInsnNode vld = prevReal(c);
                        if (vld instanceof VarInsnNode vv) vv.var = 7;
                    }
                    if (c instanceof MethodInsnNode ms && ms.owner.equals(ITEM_STACK) && ms.name.equals("shrink")) {
                        AbstractInsnNode ic = prevReal(ms);
                        AbstractInsnNode st = prevReal(ic);
                        m.instructions.remove(st);
                        m.instructions.remove(ic);
                        m.instructions.remove(ms);
                        break;
                    }
                }
                if (m.maxLocals < 8) m.maxLocals = 8;
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$extractBrew", "(L" + ITEM_STACK + ";)L" + ITEM_STACK + ";", null, null);
                InsnList il = h.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, "com/Polarice3/Goety/common/items/handler/WitchStaffItemHandler", "get",
                        "(L" + ITEM_STACK + ";)Lcom/Polarice3/Goety/common/items/handler/WitchStaffItemHandler;", false));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/Polarice3/Goety/common/items/handler/WitchStaffItemHandler", "extractItem", "()L" + ITEM_STACK + ";", false));
                il.add(new InsnNode(ARETURN));
                h.maxLocals = 1;
                cn.methods.add(h);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // -----------------------------------------------------------------------
    // 56. WindShrineExpansionStructure, WindShrineExits, CryptExits, CryptWingStructure: Identifier.getPath -> toString
    // -----------------------------------------------------------------------
    static byte[] patchIdentifierGetPath(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER) && mi.name.equals("getPath") && mi.desc.equals("()Ljava/lang/String;")) {
                    // Only rewrite when compared against a `goety:` string or `this.startJigsawName.toString()`
                    AbstractInsnNode nx = nextReal(n);
                    boolean match = (nx instanceof MethodInsnNode eq && (eq.name.equals("equals") || eq.name.equals("contains")));
                    if (match) {
                        if (checkOnly) throw new Unpatched(cn.name + "." + m.name + " Identifier.getPath()");
                        mi.name = "toString";
                        changed = true;
                    }
                }
            }
        }
        return changed ? emitVerified(cn) : null;
    }

    // -----------------------------------------------------------------------
    // 57. ExtraServantTemplate: add missing abstract OwnableEntity.getOwnerReference()
    // -----------------------------------------------------------------------
    static byte[] patchExtraServantTemplate(byte[] in, boolean checkOnly) {
        ClassNode cn = readClass(in);
        if (hasMethod(cn, "getOwnerReference", "()L" + ENTITY_REF + ";")) return null;
        if (checkOnly) throw new Unpatched("ExtraServantTemplate missing getOwnerReference()");
        MethodNode m = new MethodNode(ACC_PUBLIC, "getOwnerReference", "()L" + ENTITY_REF + ";",
                "()L" + ENTITY_REF + "<L" + LIVING + ";>;", null);
        InsnList il = m.instructions;
        LabelNode nullLbl = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "ownerId", "Ljava/util/UUID;"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, nullLbl));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, ENTITY_REF, "of", "(Ljava/util/UUID;)L" + ENTITY_REF + ";", false));
        il.add(new InsnNode(ARETURN));
        il.add(nullLbl);
        il.add(fNew(new Object[]{cn.name, "java/util/UUID"}, new Object[]{}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        m.maxLocals = 2;
        cn.methods.add(m);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        boolean anyUnpatched = false;
        String[] entries = {
            "com/Polarice3/Goety/utils/ColorUtil$ARGB.class",
            "com/Polarice3/Goety/client/events/ClientEvents.class",
            "com/Polarice3/Goety/init/ModKeybindings.class",
            "com/Polarice3/Goety/client/gui/screen/inventory/DarkAnvilScreen.class",
            "com/Polarice3/Goety/client/particles/FastFallDust$Provider.class",
            "com/Polarice3/Goety/client/gui/radial/EntityRadialMenuItem.class",
            "com/Polarice3/Goety/client/audio/BossLoopMusic.class",
            "com/Polarice3/Goety/client/audio/AggroBossLoopMusic.class",
            "com/Polarice3/Goety/client/render/VineHookRenderer.class",
            "com/Polarice3/Goety/client/render/BurrowingLaserRenderer.class",
            "com/Polarice3/Goety/client/render/PrismaBeamRenderer.class",
            "com/Polarice3/Goety/client/render/WaterJetRenderer.class",
            "com/Polarice3/Goety/client/render/ModBoatRenderer.class",
            "com/Polarice3/Goety/init/ClientInitEvents$1.class",
            "com/Polarice3/Goety/client/render/model/VoidShockBombModel.class",
            "com/Polarice3/Goety/compat/jei/WitchBrewCategory.class",
            "com/Polarice3/Goety/mixin/RaidMixin.class",
            "com/Polarice3/Goety/mixin/EnderDragonMixin.class",
            "com/Polarice3/Goety/common/blocks/entities/IceBouquetTrapBlockEntity.class",
            "com/Polarice3/Goety/common/world/features/trees/features/ModTreeFeature.class",
            "com/Polarice3/Goety/utils/BlockFinder.class",
            "com/Polarice3/Goety/utils/ServantUtil.class",
            "com/Polarice3/Goety/common/entities/hostile/ender/Endersent.class",
            "com/Polarice3/Goety/utils/WitchBarterHelper.class",
            "com/Polarice3/Goety/common/items/equipment/DarkScytheItem.class",
            "com/Polarice3/Goety/common/effects/brew/block/SweetBerriedEffect.class",
            "com/Polarice3/Goety/common/items/WaystoneItem.class",
            "com/Polarice3/Goety/common/blocks/entities/CursedInfuserBlockEntity.class",
            "com/Polarice3/Goety/common/blocks/entities/GrimInfuserBlockEntity.class",
            "com/Polarice3/Goety/common/blocks/CursedInfuserBlock.class",
            "com/Polarice3/Goety/common/blocks/GrimInfuserBlock.class",
            "com/Polarice3/Goety/common/blocks/entities/NecroBrazierBlockEntity.class",
            "com/Polarice3/Goety/common/blocks/entities/HoleBlockEntity.class",
            "com/Polarice3/Goety/common/blocks/MandalaBlock.class",
            "com/Polarice3/Goety/common/blocks/BrewCauldronBlock.class",
            "com/Polarice3/Goety/client/inventory/container/FocusBagContainer.class",
            "com/Polarice3/Goety/client/inventory/container/BrewBagContainer.class",
            "com/Polarice3/Goety/client/inventory/container/FocusPackContainer.class",
            "com/Polarice3/Goety/client/inventory/container/EternalCauldronContainer.class",
            "com/Polarice3/Goety/common/capabilities/witchbarter/WBUpdatePacket.class",
            "com/Polarice3/Goety/common/network/client/CSetDeltaMovement.class",
            "com/Polarice3/Goety/common/network/client/CTargetPlayerPacket.class",
            "com/Polarice3/Goety/common/magic/spells/geomancy/QuakingSpell.class",
            "com/Polarice3/Goety/common/entities/hostile/Wight$AttackGoal.class",
            "com/Polarice3/Goety/common/magic/spells/frost/FrostNovaSpell.class",
            "com/Polarice3/Goety/common/magic/spells/geomancy/BarricadeSpell.class",
            "com/Polarice3/Goety/common/magic/spells/SonicBoomSpell.class",
            "com/Polarice3/Goety/common/magic/spells/abyss/PrismaBeamSpell.class",
            "com/Polarice3/Goety/common/magic/spells/storm/ElectroOrbSpell.class",
            "com/Polarice3/Goety/common/entities/ally/Gnasher$GnasherLookController.class",
            "com/Polarice3/Goety/common/entities/ai/ModLeaveWaterGoal.class",
            "com/Polarice3/Goety/common/entities/boss/Vizier.class",
            "com/Polarice3/Goety/common/entities/projectiles/DeathArrow.class",
            "com/Polarice3/Goety/common/entities/util/ModFallingBlock.class",
            "com/Polarice3/Goety/common/entities/projectiles/VoidShock.class",
            "com/Polarice3/Goety/common/entities/projectiles/ModWitherSkull.class",
            "com/Polarice3/Goety/common/entities/projectiles/ScytheSlash.class",
            "com/Polarice3/Goety/common/entities/ally/illager/Neollager.class",
            "com/Polarice3/Goety/common/entities/hostile/illagers/HuntingIllagerEntity.class",
            "com/Polarice3/Goety/common/entities/ally/CryptSlimeServant.class",
            "com/Polarice3/Goety/common/entities/ally/illager/raider/Ravaged.class",
            "com/Polarice3/Goety/common/entities/ally/Doppelganger.class",
            "com/Polarice3/Goety/common/entities/boss/EnderKeeper.class",
            "com/Polarice3/Goety/common/items/brew/WitchStaff.class",
            "com/Vivideru/Goety/common/world/structures/WindShrineExpansionStructure.class",
            "com/Vivideru/Goety/common/world/structures/WindShrineExits.class",
            "com/Vivideru/Goety/common/world/structures/crypt/CryptExits.class",
            "com/Vivideru/Goety/common/world/structures/crypt/CryptWingStructure.class",
            "com/Vivideru/Goety/common/entities/extra/ExtraServantTemplate.class",
            "com/Polarice3/Goety/common/entities/neutral/AbstractObsidianMonolith.class",
        };
        for (String e : entries) {
            Path p = dir.resolve(e);
            if (!Files.exists(p)) continue;
            byte[] in = Files.readAllBytes(p);
            try {
                byte[] out = switch (e) {
                    case "com/Polarice3/Goety/utils/ColorUtil$ARGB.class" -> patchColorUtilARGB(in, checkOnly);
                    case "com/Polarice3/Goety/client/events/ClientEvents.class" -> patchClientEvents(in, checkOnly);
                    case "com/Polarice3/Goety/init/ModKeybindings.class" -> patchModKeybindings(in, checkOnly);
                    case "com/Polarice3/Goety/client/gui/screen/inventory/DarkAnvilScreen.class" -> patchDarkAnvilScreen(in, checkOnly);
                    case "com/Polarice3/Goety/client/particles/FastFallDust$Provider.class" -> patchFastFallDustProvider(in, checkOnly);
                    case "com/Polarice3/Goety/client/gui/radial/EntityRadialMenuItem.class" -> patchEntityRadialMenuItem(in, checkOnly);
                    case "com/Polarice3/Goety/client/audio/BossLoopMusic.class",
                         "com/Polarice3/Goety/client/audio/AggroBossLoopMusic.class" -> patchBossMusic(in, checkOnly);
                    case "com/Polarice3/Goety/client/render/VineHookRenderer.class" -> patchVineHookRenderer(in, checkOnly);
                    case "com/Polarice3/Goety/client/render/BurrowingLaserRenderer.class",
                         "com/Polarice3/Goety/client/render/PrismaBeamRenderer.class",
                         "com/Polarice3/Goety/client/render/WaterJetRenderer.class" -> patchBeamFov(in, checkOnly);
                    case "com/Polarice3/Goety/client/render/ModBoatRenderer.class" -> patchModBoatRenderer(in, checkOnly);
                    case "com/Polarice3/Goety/init/ClientInitEvents$1.class" -> patchClientInitEvents1(in, checkOnly);
                    case "com/Polarice3/Goety/client/render/model/VoidShockBombModel.class" -> patchVoidShockBombModel(in, checkOnly);
                    case "com/Polarice3/Goety/compat/jei/WitchBrewCategory.class" -> patchWitchBrewCategory(in, checkOnly);
                    case "com/Polarice3/Goety/mixin/RaidMixin.class" -> patchRaidMixin(in, checkOnly);
                    case "com/Polarice3/Goety/mixin/EnderDragonMixin.class" -> patchEnderDragonMixin(in, checkOnly);
                    case "com/Polarice3/Goety/common/blocks/entities/IceBouquetTrapBlockEntity.class" -> patchIceBouquetTrapBE(in, checkOnly);
                    case "com/Polarice3/Goety/common/world/features/trees/features/ModTreeFeature.class" -> patchModTreeFeature(in, checkOnly);
                    case "com/Polarice3/Goety/utils/BlockFinder.class" -> patchBlockFinder(in, checkOnly);
                    case "com/Polarice3/Goety/utils/ServantUtil.class" -> patchServantUtil(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/hostile/ender/Endersent.class" -> patchEndersent(in, checkOnly);
                    case "com/Polarice3/Goety/utils/WitchBarterHelper.class" -> patchWitchBarterHelper(in, checkOnly);
                    case "com/Polarice3/Goety/common/items/equipment/DarkScytheItem.class" -> patchDarkScytheItem(in, checkOnly);
                    case "com/Polarice3/Goety/common/effects/brew/block/SweetBerriedEffect.class" -> patchSweetBerriedEffect(in, checkOnly);
                    case "com/Polarice3/Goety/common/items/WaystoneItem.class" -> patchWaystoneItem(in, checkOnly);
                    case "com/Polarice3/Goety/common/blocks/entities/CursedInfuserBlockEntity.class",
                         "com/Polarice3/Goety/common/blocks/entities/GrimInfuserBlockEntity.class",
                         "com/Polarice3/Goety/common/blocks/CursedInfuserBlock.class",
                         "com/Polarice3/Goety/common/blocks/GrimInfuserBlock.class" -> patchNonNullListClear(in, checkOnly);
                    case "com/Polarice3/Goety/common/blocks/entities/NecroBrazierBlockEntity.class" -> patchNecroBrazierBE(in, checkOnly);
                    case "com/Polarice3/Goety/common/blocks/entities/HoleBlockEntity.class" -> patchHoleBE(in, checkOnly);
                    case "com/Polarice3/Goety/common/blocks/MandalaBlock.class" -> patchMandalaBlock(in, checkOnly);
                    case "com/Polarice3/Goety/common/blocks/BrewCauldronBlock.class" -> patchBrewCauldronBlock(in, checkOnly);
                    case "com/Polarice3/Goety/client/inventory/container/FocusBagContainer.class",
                         "com/Polarice3/Goety/client/inventory/container/BrewBagContainer.class" -> patchBagContainer(in, 11, 10, checkOnly);
                    case "com/Polarice3/Goety/client/inventory/container/FocusPackContainer.class" -> patchBagContainer(in, 21, 20, checkOnly);
                    case "com/Polarice3/Goety/client/inventory/container/EternalCauldronContainer.class" -> patchEternalCauldronContainer(in, checkOnly);
                    case "com/Polarice3/Goety/common/capabilities/witchbarter/WBUpdatePacket.class" -> patchWBUpdatePacket(in, checkOnly);
                    case "com/Polarice3/Goety/common/network/client/CSetDeltaMovement.class" -> patchCSetDeltaMovement(in, checkOnly);
                    case "com/Polarice3/Goety/common/network/client/CTargetPlayerPacket.class" -> patchCTargetPlayerPacket(in, checkOnly);
                    case "com/Polarice3/Goety/common/magic/spells/geomancy/QuakingSpell.class",
                         "com/Polarice3/Goety/common/entities/hostile/Wight$AttackGoal.class" -> patchSurroundTremorMinY(in, checkOnly);
                    case "com/Polarice3/Goety/common/magic/spells/frost/FrostNovaSpell.class",
                         "com/Polarice3/Goety/common/magic/spells/geomancy/BarricadeSpell.class" -> patchCooldownDiscount(in, checkOnly);
                    case "com/Polarice3/Goety/common/magic/spells/SonicBoomSpell.class" -> patchSonicBoomSpell(in, checkOnly);
                    case "com/Polarice3/Goety/common/magic/spells/abyss/PrismaBeamSpell.class" -> patchPrismaBeamSpell(in, checkOnly);
                    case "com/Polarice3/Goety/common/magic/spells/storm/ElectroOrbSpell.class" -> patchElectroOrbSpell(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/ally/Gnasher$GnasherLookController.class" -> patchGnasherLookController(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/ai/ModLeaveWaterGoal.class" -> patchModLeaveWaterGoal(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/boss/Vizier.class" -> patchVizier(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/projectiles/DeathArrow.class" -> patchDeathArrow(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/util/ModFallingBlock.class" -> patchModFallingBlock(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/projectiles/VoidShock.class" -> patchVoidShock(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/projectiles/ModWitherSkull.class" -> patchModWitherSkull(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/projectiles/ScytheSlash.class" -> patchScytheSlash(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/ally/illager/Neollager.class" -> patchNeollager(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/hostile/illagers/HuntingIllagerEntity.class" -> patchHuntingIllager(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/ally/CryptSlimeServant.class" -> patchCryptSlimeServant(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/ally/illager/raider/Ravaged.class" -> patchRavaged(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/ally/Doppelganger.class" -> patchDoppelganger(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/boss/EnderKeeper.class" -> patchEnderKeeper(in, checkOnly);
                    case "com/Polarice3/Goety/common/items/brew/WitchStaff.class" -> patchWitchStaff(in, checkOnly);
                    case "com/Vivideru/Goety/common/world/structures/WindShrineExpansionStructure.class",
                         "com/Vivideru/Goety/common/world/structures/WindShrineExits.class",
                         "com/Vivideru/Goety/common/world/structures/crypt/CryptExits.class",
                         "com/Vivideru/Goety/common/world/structures/crypt/CryptWingStructure.class" -> patchIdentifierGetPath(in, checkOnly);
                    case "com/Vivideru/Goety/common/entities/extra/ExtraServantTemplate.class" -> patchExtraServantTemplate(in, checkOnly);
                    case "com/Polarice3/Goety/common/entities/neutral/AbstractObsidianMonolith.class" -> patchAbstractObsidianMonolith(in, checkOnly);
                    default -> null;
                };
                if (!checkOnly && out != null) Files.write(p, out);
            } catch (Unpatched u) {
                anyUnpatched = true;
                System.out.println("UNPATCHED: " + e + " (" + u.getMessage() + ")");
            }
        }
        if (checkOnly && anyUnpatched) System.exit(1);
    }
}
"""


def _compile_asm(tmp: Path) -> str:
    asm_jars = find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars)
    src = tmp / "PatchSlice10Goety.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    subprocess.run([javac, "-cp", cp, str(src)], check=True)
    return cp + ";" + str(tmp)


def process_jar(jar_path: Path, check_only: bool) -> int:
    with tempfile.TemporaryDirectory(prefix="patch_s10_goety_") as td:
        tmp = Path(td)
        work = tmp / "work"
        work.mkdir()
        nbt_unpatched = []
        sounds_unpatched = False
        replacements: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            missing = [t for t in CLASS_TARGETS if t not in names]
            if missing:
                print(f"MISSING_CLASSES: {missing}", file=sys.stderr)
                return 2
            for t in CLASS_TARGETS:
                out = work / t
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(t))
            for nbt in NBT_TARGETS:
                if nbt in names:
                    raw = z.read(nbt)
                    if check_only:
                        if patch_nbt_bytes(raw, True):
                            nbt_unpatched.append(nbt)
                    else:
                        patched = patch_nbt_bytes(raw, False)
                        if patched != raw:
                            replacements[nbt] = patched
            if SOUNDS_JSON in names:
                raw = z.read(SOUNDS_JSON)
                if check_only:
                    if patch_sounds_json(raw, names, True):
                        sounds_unpatched = True
                else:
                    patched = patch_sounds_json(raw, names, False)
                    if patched != raw:
                        replacements[SOUNDS_JSON] = patched

        cp = _compile_asm(tmp)
        java = find_java_tool("java")
        mode = "check" if check_only else "apply"
        res = subprocess.run([java, "-cp", cp, "PatchSlice10Goety", mode, str(work)], check=False)
        if check_only:
            for n in nbt_unpatched:
                print(f"UNPATCHED: {n}")
            if sounds_unpatched:
                print(f"UNPATCHED: {SOUNDS_JSON}")
            if res.returncode != 0 or nbt_unpatched or sounds_unpatched:
                return 1
            return 0
        if res.returncode != 0:
            return res.returncode

        with zipfile.ZipFile(jar_path, "r") as z:
            for t in CLASS_TARGETS:
                new_bytes = (work / t).read_bytes()
                if new_bytes != z.read(t):
                    replacements[t] = new_bytes
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
        return 0


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_s10_goety_") as td:
        tdir = Path(td)
        a = tdir / "run_a.jar"
        b = tdir / "run_b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        rc_neg = process_jar(a, True)
        neg_ok = rc_neg == 1
        rc1 = process_jar(a, False)
        sha1 = sha256_file(a)
        chk1 = process_jar(a, True)
        rc2 = process_jar(a, False)
        sha2 = sha256_file(a)
        rcb = process_jar(b, False)
        shab = sha256_file(b)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]
        idem = sha1 == sha2
        det = sha1 == shab
        print(
            f"IDEM={idem} DET={det} NEG={neg_ok} rc1={rc1} chk1={chk1} rc2={rc2} rcb={rcb} "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}"
        )
        return 0 if (idem and det and neg_ok and rc1 == 0 and chk1 == 0 and rc2 == 0 and rcb == 0 and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
