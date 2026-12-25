#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.11 patcher for Wave 3 Slice 33:
  - merged-suites-v5\\AdAstra-Suite-26.4.jar
  - merged-suites-v5\\SkyAesthetics-Suite-26.4.jar

Fixes (100% proven, zero overlap with PRs #738/#742/#744/#745):
AdAstra-Suite-26.4.jar:
  1. ResourcefulLibNeoForgeClient.{oalgo$registerStillFluidModel,oalgo$registerStillFluidExt}:
     also register flowing_<path> fluid from BuiltInRegistries.FLUID so NeoForge 26.4 stops
     logging 5x 'Missing FluidModel for fluid ad_astra:flowing_*' warnings and flowing
     fluids receive proper model/tint/overlay extensions.
  2. SpaceStationRecipe.consumeIngredients:
     track remaining count across all matching inventory slots instead of removing the full
     count from only the first matching slot and breaking (survival dupe/exploit fix).
  3. FluidUtils.moveContainerToItem:
     call container.setChanged() after updating container slots (matches moveItemToContainer).
  4. FloodFill3D.{run,lambda$static$0}:
     skip already-visited positions and unloaded chunks before getBlockState/enqueue in run(),
     and guard level.isLoaded(adjacentPos) in TEST_FULL_SEAL (prevents sync chunk loads and
     6x duplicate queue growth).
  5. EnergizerBlockEntity$1.set(long):
     null-guard EnergizerBlockEntity.this.level() before calling getGameTime().
  6. {CryoFreezer,Compressor,EtrionicBlastFurnace,NasaWorkbench}BlockEntity.update():
     null-guard this.level() before calling isClientSide() (matches Wave 2 updguard on
     FuelRefineryBlockEntity and OxygenLoaderBlockEntity).
  7. FlagBlock.updateShape:
     check Block.canSupportRigidBlock(level, pos.below()) instead of state.canSurvive(level, pos)
     on direction == DOWN updates so a neighbor update below a placed flag does not pop it
     (canSurvive requires pos.above().isAir(), which is false when the UPPER half is present).
  8. SlidingDoorBlock.{useWithoutItem,onWrench}:
     guard partState.cycle(OPEN/LOCKED) with partState.getBlock() instanceof SlidingDoorBlock.
  9. PipeBlock.updateShape:
     guard (Level)level casts with instanceof Level (prevents CCE on non-Level LevelAccessor).
 10. RangeOptionWidget.keyPressed:
     remove bogus '/ (this.width - 8)' divisor on already-normalized [0, 1] slider percent.
 11. 9 structure NBTs (DataVersion=5136, so MC 26.4 skips DFU):
     - crimson_room_{1..5}.nbt, crimson_tower_small.nbt, venus_tower.nbt,
       warped_watch_tower.nbt, village/moon/lunar_tower.nbt:
       * migrate legacy entity HandItems/ArmorItems -> equipment (mainhand/offhand/feet/legs/chest/head),
       * remove dead default HandDropChances/ArmorDropChances (all 0.085f),
       * remove Offers.Recipes[*].buyB when id == "minecraft:air" (9 hits in lunar_tower.nbt),
       * migrate ItemStack Count (byte) -> count (int) and tag -> components
         (drop Damage:0, display.color -> minecraft:dyed_color,
          StoredEnchantments -> minecraft:stored_enchantments).

SkyAesthetics-Suite-26.4.jar:
  1. SkyProperties$RenderCondition.isSkyRendered:
     return this.isPlayerAtHeight(player) instead of unconditional true when both biome and
     biomes are empty (so height_range-only sky conditions work).

Uses OW2 ASM 9.11 with EXPAND_FRAMES, explicit F_NEW StackMapTable frames, COMPUTE_MAXS,
CheckClassAdapter, and BasicVerifier.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ADASTRA = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
DEFAULT_SKY = Path(r"C:\oalgocraft\_build\merged-suites-v5\SkyAesthetics-Suite-26.4.jar")
ASM_DIR = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm")
MC_LIBS_DIR = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

MARKER_FIELD = "oalgo$w3_s33"

ADASTRA_TARGETS = [
    "com/teamresourceful/resourcefullib/neoforge/ResourcefulLibNeoForgeClient.class",
    "earth/terrarium/adastra/common/recipes/SpaceStationRecipe.class",
    "earth/terrarium/adastra/common/utils/FluidUtils.class",
    "earth/terrarium/adastra/common/utils/floodfill/FloodFill3D.class",
    "earth/terrarium/adastra/common/blockentities/machines/EnergizerBlockEntity$1.class",
    "earth/terrarium/adastra/common/blockentities/machines/CryoFreezerBlockEntity.class",
    "earth/terrarium/adastra/common/blockentities/machines/CompressorBlockEntity.class",
    "earth/terrarium/adastra/common/blockentities/machines/EtrionicBlastFurnaceBlockEntity.class",
    "earth/terrarium/adastra/common/blockentities/machines/NasaWorkbenchBlockEntity.class",
    "earth/terrarium/adastra/common/blocks/FlagBlock.class",
    "earth/terrarium/adastra/common/blocks/SlidingDoorBlock.class",
    "earth/terrarium/adastra/common/blocks/pipes/PipeBlock.class",
    "com/teamresourceful/resourcefulconfig/client/components/options/types/RangeOptionWidget.class",
]

SKY_TARGETS = [
    "fr/tathan/sky_aesthetics/client/settings/SkyProperties$RenderCondition.class",
]

ADASTRA_STRUCTURE_NBTS = [
    "data/ad_astra/structure/crimson_room_1.nbt",
    "data/ad_astra/structure/crimson_room_2.nbt",
    "data/ad_astra/structure/crimson_room_3.nbt",
    "data/ad_astra/structure/crimson_room_4.nbt",
    "data/ad_astra/structure/crimson_room_5.nbt",
    "data/ad_astra/structure/crimson_tower_small.nbt",
    "data/ad_astra/structure/venus_tower.nbt",
    "data/ad_astra/structure/village/moon/lunar_tower.nbt",
    "data/ad_astra/structure/warped_watch_tower.nbt",
]

# Minimal lossless NBT codec for deterministic structure template upgrades
_NBT_END, _NBT_BYTE, _NBT_SHORT, _NBT_INT, _NBT_LONG, _NBT_FLOAT, _NBT_DOUBLE = range(7)
_NBT_BYTES, _NBT_STRING, _NBT_LIST, _NBT_COMPOUND, _NBT_INTS, _NBT_LONGS = range(7, 13)
_NBT_NUM = {
    _NBT_BYTE: ">b",
    _NBT_SHORT: ">h",
    _NBT_INT: ">i",
    _NBT_LONG: ">q",
    _NBT_FLOAT: ">f",
    _NBT_DOUBLE: ">d",
}


def _nbt_read_bytes(buf: io.BytesIO) -> tuple[str, tuple]:
    def r(fmt: str):
        raw = buf.read(struct.calcsize(fmt))
        return struct.unpack(fmt, raw)[0]

    def rstr() -> str:
        return buf.read(r(">H")).decode("utf-8")

    def rtag(kind: int) -> tuple:
        if kind in _NBT_NUM:
            return (kind, r(_NBT_NUM[kind]))
        if kind == _NBT_BYTES:
            n = r(">i")
            return (kind, buf.read(n))
        if kind == _NBT_STRING:
            return (kind, rstr())
        if kind == _NBT_LIST:
            ek = r(">b")
            n = r(">i")
            return (kind, ek, [rtag(ek) for _ in range(n)])
        if kind == _NBT_COMPOUND:
            entries = []
            while True:
                nk = r(">b")
                if nk == _NBT_END:
                    break
                name = rstr()
                entries.append((name, rtag(nk)))
            return (kind, entries)
        if kind == _NBT_INTS:
            n = r(">i")
            return (kind, buf.read(n * 4))
        if kind == _NBT_LONGS:
            n = r(">i")
            return (kind, buf.read(n * 8))
        raise ValueError(f"Unsupported NBT tag type: {kind}")

    root_kind = r(">b")
    if root_kind != _NBT_COMPOUND:
        raise ValueError(f"Expected root compound, got {root_kind}")
    root_name = rstr()
    return root_name, rtag(root_kind)


def _nbt_write_bytes(root_name: str, root_tag: tuple) -> bytes:
    out = io.BytesIO()

    def wstr(s: str) -> None:
        b = s.encode("utf-8")
        out.write(struct.pack(">H", len(b)))
        out.write(b)

    def wtag(tag: tuple) -> None:
        kind = tag[0]
        if kind in _NBT_NUM:
            out.write(struct.pack(_NBT_NUM[kind], tag[1]))
        elif kind == _NBT_BYTES:
            out.write(struct.pack(">i", len(tag[1])))
            out.write(tag[1])
        elif kind == _NBT_STRING:
            wstr(tag[1])
        elif kind == _NBT_LIST:
            ek, items = tag[1], tag[2]
            out.write(struct.pack(">bi", ek, len(items)))
            for it in items:
                wtag(it)
        elif kind == _NBT_COMPOUND:
            for k, v in tag[1]:
                out.write(struct.pack(">b", v[0]))
                wstr(k)
                wtag(v)
            out.write(b"\x00")
        elif kind == _NBT_INTS:
            out.write(struct.pack(">i", len(tag[1]) // 4))
            out.write(tag[1])
        elif kind == _NBT_LONGS:
            out.write(struct.pack(">i", len(tag[1]) // 8))
            out.write(tag[1])
        else:
            raise ValueError(f"Unsupported NBT tag type: {kind}")

    out.write(struct.pack(">b", root_tag[0]))
    wstr(root_name)
    wtag(root_tag)
    return out.getvalue()


def _c_get(entries: list, key: str):
    for k, v in entries:
        if k == key:
            return v
    return None


def _c_set(entries: list, key: str, val: tuple) -> None:
    for i, (k, _) in enumerate(entries):
        if k == key:
            entries[i] = (key, val)
            return
    entries.append((key, val))


def _upgrade_item_compound(item_tag: tuple) -> tuple[tuple, bool]:
    entries = list(item_tag[1])
    changed = False
    out = []
    components = []
    existing_comp = _c_get(entries, "components")
    if existing_comp is not None and existing_comp[0] == _NBT_COMPOUND:
        components = list(existing_comp[1])
    for k, v in entries:
        if k == "Count" and v[0] == _NBT_BYTE:
            out.append(("count", (_NBT_INT, int(v[1]))))
            changed = True
        elif k == "tag" and v[0] == _NBT_COMPOUND:
            leftover = []
            for tk, tv in v[1]:
                if tk == "Damage" and tv[0] == _NBT_INT and tv[1] == 0:
                    changed = True
                elif tk == "display" and tv[0] == _NBT_COMPOUND:
                    d_left = []
                    for dk, dv in tv[1]:
                        if dk == "color" and dv[0] == _NBT_INT:
                            _c_set(components, "minecraft:dyed_color", dv)
                            changed = True
                        else:
                            d_left.append((dk, dv))
                    if d_left:
                        leftover.append((tk, (_NBT_COMPOUND, d_left)))
                elif tk == "StoredEnchantments" and tv[0] == _NBT_LIST:
                    ench_entries = []
                    ok = True
                    for et in tv[2]:
                        if et[0] != _NBT_COMPOUND:
                            ok = False
                            break
                        eid = _c_get(et[1], "id")
                        lvl = _c_get(et[1], "lvl")
                        if eid is None or lvl is None or eid[0] != _NBT_STRING:
                            ok = False
                            break
                        ench_entries.append((eid[1], (_NBT_INT, int(lvl[1]))))
                    if ok and ench_entries:
                        _c_set(components, "minecraft:stored_enchantments", (_NBT_COMPOUND, ench_entries))
                        changed = True
                    else:
                        leftover.append((tk, tv))
                else:
                    leftover.append((tk, tv))
            if leftover:
                out.append((k, (_NBT_COMPOUND, leftover)))
        elif k == "components":
            continue
        else:
            out.append((k, v))
    if components:
        out.append(("components", (_NBT_COMPOUND, components)))
    return (_NBT_COMPOUND, out), changed


def _upgrade_structure_nbt(gz_bytes: bytes) -> tuple[bytes, bool]:
    raw = gzip.decompress(gz_bytes)
    root_name, root_tag = _nbt_read_bytes(io.BytesIO(raw))
    entities = _c_get(root_tag[1], "entities")
    if entities is None or entities[0] != _NBT_LIST:
        return gz_bytes, False
    any_changed = False
    for ent in entities[2]:
        if ent[0] != _NBT_COMPOUND:
            continue
        ent_nbt = _c_get(ent[1], "nbt")
        if ent_nbt is None or ent_nbt[0] != _NBT_COMPOUND:
            continue
        nbt_entries = ent_nbt[1]
        equip_tag = _c_get(nbt_entries, "equipment")
        equip_entries = list(equip_tag[1]) if equip_tag is not None and equip_tag[0] == _NBT_COMPOUND else []
        hand = _c_get(nbt_entries, "HandItems")
        armor = _c_get(nbt_entries, "ArmorItems")
        new_entries = []
        ent_changed = False
        for k, v in nbt_entries:
            if k == "HandItems" and v[0] == _NBT_LIST:
                for slot_name, it in zip(("mainhand", "offhand"), v[2]):
                    if it[0] == _NBT_COMPOUND and it[1]:
                        up, _ = _upgrade_item_compound(it)
                        _c_set(equip_entries, slot_name, up)
                ent_changed = True
            elif k == "ArmorItems" and v[0] == _NBT_LIST:
                for slot_name, it in zip(("feet", "legs", "chest", "head"), v[2]):
                    if it[0] == _NBT_COMPOUND and it[1]:
                        up, _ = _upgrade_item_compound(it)
                        _c_set(equip_entries, slot_name, up)
                ent_changed = True
            elif k in ("HandDropChances", "ArmorDropChances") and v[0] == _NBT_LIST:
                # Only strip if every chance equals MC default 0.085f
                if all(abs(c[1] - 0.085) < 1e-5 for c in v[2]):
                    ent_changed = True
                else:
                    new_entries.append((k, v))
            elif k == "equipment":
                continue
            elif k == "Offers" and v[0] == _NBT_COMPOUND:
                o_entries = []
                o_changed = False
                for ok, ov in v[1]:
                    if ok == "Recipes" and ov[0] == _NBT_LIST:
                        new_recs = []
                        for rec in ov[2]:
                            if rec[0] != _NBT_COMPOUND:
                                new_recs.append(rec)
                                continue
                            r_entries = []
                            for rk, rv in rec[1]:
                                if rk == "buyB" and rv[0] == _NBT_COMPOUND:
                                    bid = _c_get(rv[1], "id")
                                    if bid is not None and bid[1] == "minecraft:air":
                                        o_changed = True
                                        continue
                                    up, ch = _upgrade_item_compound(rv)
                                    r_entries.append((rk, up))
                                    if ch:
                                        o_changed = True
                                elif rk in ("buy", "sell") and rv[0] == _NBT_COMPOUND:
                                    up, ch = _upgrade_item_compound(rv)
                                    r_entries.append((rk, up))
                                    if ch:
                                        o_changed = True
                                else:
                                    r_entries.append((rk, rv))
                            new_recs.append((_NBT_COMPOUND, r_entries))
                        o_entries.append((ok, (_NBT_LIST, ov[1], new_recs)))
                    else:
                        o_entries.append((ok, ov))
                if o_changed:
                    ent_changed = True
                new_entries.append((k, (_NBT_COMPOUND, o_entries)))
            else:
                new_entries.append((k, v))
        if equip_entries:
            new_entries.append(("equipment", (_NBT_COMPOUND, equip_entries)))
        if ent_changed:
            ent_nbt_list = list(ent[1])
            _c_set(ent_nbt_list, "nbt", (_NBT_COMPOUND, new_entries))
            ent[1][:] = ent_nbt_list
            any_changed = True
    if not any_changed:
        return gz_bytes, False
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(_nbt_write_bytes(root_name, root_tag))
    return buf.getvalue(), True

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSlice33 {
    private static final String MARKER = "oalgo$w3_s33";

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String kind = args[1]; // adastra | sky
        Path dir = Paths.get(args[2]);
        boolean isCheck = "check".equals(mode);
        List<String> failures = new ArrayList<>();
        List<String> changed = new ArrayList<>();

        if ("adastra".equals(kind)) {
            process(dir, "com/teamresourceful/resourcefullib/neoforge/ResourcefulLibNeoForgeClient.class",
                isCheck, PatchSlice33::patchResourcefulFluidClient, failures, changed);
            process(dir, "earth/terrarium/adastra/common/recipes/SpaceStationRecipe.class",
                isCheck, PatchSlice33::patchSpaceStationRecipe, failures, changed);
            process(dir, "earth/terrarium/adastra/common/utils/FluidUtils.class",
                isCheck, PatchSlice33::patchFluidUtils, failures, changed);
            process(dir, "earth/terrarium/adastra/common/utils/floodfill/FloodFill3D.class",
                isCheck, PatchSlice33::patchFloodFill3D, failures, changed);
            process(dir, "earth/terrarium/adastra/common/blockentities/machines/EnergizerBlockEntity$1.class",
                isCheck, PatchSlice33::patchEnergizerInner, failures, changed);
            for (String be : new String[] {
                "earth/terrarium/adastra/common/blockentities/machines/CryoFreezerBlockEntity.class",
                "earth/terrarium/adastra/common/blockentities/machines/CompressorBlockEntity.class",
                "earth/terrarium/adastra/common/blockentities/machines/EtrionicBlastFurnaceBlockEntity.class",
                "earth/terrarium/adastra/common/blockentities/machines/NasaWorkbenchBlockEntity.class"
            }) {
                process(dir, be, isCheck, PatchSlice33::patchMachineUpdateGuard, failures, changed);
            }
            process(dir, "earth/terrarium/adastra/common/blocks/FlagBlock.class",
                isCheck, PatchSlice33::patchFlagBlock, failures, changed);
            process(dir, "earth/terrarium/adastra/common/blocks/SlidingDoorBlock.class",
                isCheck, PatchSlice33::patchSlidingDoorBlock, failures, changed);
            process(dir, "earth/terrarium/adastra/common/blocks/pipes/PipeBlock.class",
                isCheck, PatchSlice33::patchPipeBlock, failures, changed);
            process(dir, "com/teamresourceful/resourcefulconfig/client/components/options/types/RangeOptionWidget.class",
                isCheck, PatchSlice33::patchRangeOptionWidget, failures, changed);
        } else if ("sky".equals(kind)) {
            process(dir, "fr/tathan/sky_aesthetics/client/settings/SkyProperties$RenderCondition.class",
                isCheck, PatchSlice33::patchSkyRenderCondition, failures, changed);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if (isCheck) {
            if (!failures.isEmpty()) {
                for (String f : failures) System.out.println("UNPATCHED: " + f);
                System.exit(1);
            }
            System.out.println("ALREADY_PATCHED " + kind);
        } else {
            for (String c : changed) System.out.println("PATCHED: " + c);
            System.out.println("CHANGED_COUNT=" + changed.size());
        }
    }

    @FunctionalInterface
    interface Transformer {
        boolean apply(ClassNode cn);
    }

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (!hasMarker(cn)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                MARKER, "Z", null, Boolean.TRUE));
        }
    }

    private static void process(Path dir, String rel, boolean isCheck, Transformer tx,
                                List<String> failures, List<String> changed) throws Exception {
        Path file = dir.resolve(rel);
        if (!Files.exists(file)) {
            throw new FileNotFoundException("Missing target class: " + rel);
        }
        byte[] bytes = Files.readAllBytes(file);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        if (hasMarker(cn)) {
            return;
        }
        if (isCheck) {
            failures.add(rel);
            return;
        }
        if (!tx.apply(cn)) {
            throw new IllegalStateException("Transformer did not match expected pattern in " + rel);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Structural and BasicVerifier sanity check
        ClassReader vr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vr.accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        Files.write(file, out);
        changed.add(rel);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static InsnList buildFlowingLookup(int idLocal, int flowingLocal) {
        // Identifier.fromNamespaceAndPath(id.getNamespace(), "flowing_" + id.getPath())
        InsnList il = new InsnList();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
            "FLUID", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, idLocal));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
            "getNamespace", "()Ljava/lang/String;", false));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("flowing_"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder",
            "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, idLocal));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
            "getPath", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder",
            "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder",
            "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
            "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry",
            "getValue", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/Fluid"));
        il.add(new VarInsnNode(Opcodes.ASTORE, flowingLocal));
        return il;
    }

    // 1. ResourcefulLibNeoForgeClient
    private static boolean patchResourcefulFluidClient(ClassNode cn) {
        int hits = 0;
        {
            MethodNode mn = findMethod(cn, "oalgo$registerStillFluidModel",
                "(Lnet/neoforged/neoforge/client/event/RegisterFluidModelsEvent;"
                + "Lnet/minecraft/world/level/material/Fluid;"
                + "Lnet/minecraft/client/renderer/block/FluidModel$Unbaked;"
                + "Lnet/minecraft/resources/Identifier;)V");
            AbstractInsnNode lastRet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
            }
            if (lastRet == null) return false;
            LabelNode end = new LabelNode();
            InsnList il = buildFlowingLookup(3, 5);
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids",
                "EMPTY", "Lnet/minecraft/world/level/material/Fluid;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent",
                "register",
                "(Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/client/renderer/block/FluidModel$Unbaked;)V",
                false));
            il.add(end);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[] {
                "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent",
                "net/minecraft/world/level/material/Fluid",
                "net/minecraft/client/renderer/block/FluidModel$Unbaked",
                "net/minecraft/resources/Identifier",
                "net/minecraft/world/level/material/Fluid",
                "net/minecraft/world/level/material/Fluid"
            }, 0, new Object[0]));
            mn.instructions.insertBefore(lastRet, il);
            hits++;
        }
        {
            MethodNode mn = findMethod(cn, "oalgo$registerStillFluidExt",
                "(Lnet/neoforged/neoforge/client/extensions/common/RegisterClientExtensionsEvent;"
                + "Lnet/neoforged/neoforge/client/extensions/common/IClientFluidExtensions;"
                + "[Lnet/minecraft/world/level/material/Fluid;"
                + "Lnet/minecraft/resources/Identifier;)V");
            AbstractInsnNode lastRet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
            }
            if (lastRet == null) return false;
            LabelNode doReg = new LabelNode();
            LabelNode end = new LabelNode();
            InsnList il = buildFlowingLookup(3, 5);
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/material/Fluids",
                "EMPTY", "Lnet/minecraft/world/level/material/Fluid;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFEQ, doReg));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, end));
            il.add(doReg);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[] {
                "net/neoforged/neoforge/client/extensions/common/RegisterClientExtensionsEvent",
                "net/neoforged/neoforge/client/extensions/common/IClientFluidExtensions",
                "[Lnet/minecraft/world/level/material/Fluid;",
                "net/minecraft/resources/Identifier",
                "net/minecraft/world/level/material/Fluid",
                "net/minecraft/world/level/material/Fluid"
            }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/level/material/Fluid"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/client/extensions/common/RegisterClientExtensionsEvent",
                "registerFluid",
                "(Lnet/neoforged/neoforge/client/extensions/common/IClientFluidExtensions;[Lnet/minecraft/world/level/material/Fluid;)V",
                false));
            il.add(end);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[] {
                "net/neoforged/neoforge/client/extensions/common/RegisterClientExtensionsEvent",
                "net/neoforged/neoforge/client/extensions/common/IClientFluidExtensions",
                "[Lnet/minecraft/world/level/material/Fluid;",
                "net/minecraft/resources/Identifier",
                "net/minecraft/world/level/material/Fluid",
                "net/minecraft/world/level/material/Fluid"
            }, 0, new Object[0]));
            mn.instructions.insertBefore(lastRet, il);
            hits++;
        }
        return hits == 2;
    }

    // 2. SpaceStationRecipe.consumeIngredients
    private static boolean patchSpaceStationRecipe(ClassNode cn) {
        MethodNode mn = findMethod(cn, "consumeIngredients",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)V");
        // Find: ASTORE 5 (IngredientHolder) followed by ICONST_0, ISTORE 6 ... ending at GOTO before outer loop
        AbstractInsnNode astore5 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ASTORE && vn.var == 5) {
                astore5 = n;
                break;
            }
        }
        if (astore5 == null) return false;
        // Find removeItem(II) and the jump right after POP, plus the loop exit target
        MethodInsnNode removeCall = null;
        JumpInsnNode outerGoto = null;
        for (AbstractInsnNode n = astore5.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/world/entity/player/Inventory".equals(mi.owner)
                && "removeItem".equals(mi.name) && "(II)Lnet/minecraft/world/item/ItemStack;".equals(mi.desc)) {
                removeCall = mi;
            }
            if (removeCall != null && n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                // Skip LabelNode/LineNumberNode/FrameNode to detect the break GOTO before IINC 6, 1
                AbstractInsnNode nxt = n.getNext();
                while (nxt instanceof LabelNode || nxt instanceof LineNumberNode || nxt instanceof FrameNode) {
                    nxt = nxt.getNext();
                }
                if (nxt instanceof IincInsnNode ii && ii.var == 6) {
                    outerGoto = ji;
                    break;
                }
            }
        }
        if (removeCall == null || outerGoto == null) return false;
        LabelNode afterInner = outerGoto.label;

        // Remove all instructions strictly between astore5 and afterInner
        AbstractInsnNode cur = astore5.getNext();
        while (cur != null && cur != afterInner) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        // Wait: preserve afterInner label! Build clean replacement loop:
        // int remaining = holder.count(); (local 7)
        // for (int i = 0; i < inv.getContainerSize() && remaining > 0; i++) {
        //   if (holder.ingredient().test(inv.getItem(i))) {
        //     remaining -= inv.removeItem(i, remaining).getCount();
        //   }
        // }
        Object[] loopLocals = new Object[] {
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/level/Level",
            "net/minecraft/world/item/crafting/RecipeHolder",
            "net/minecraft/world/entity/player/Inventory",
            "java/util/Iterator",
            "earth/terrarium/adastra/common/recipes/base/IngredientHolder",
            Opcodes.INTEGER,
            Opcodes.INTEGER
        };
        LabelNode loopHead = new LabelNode();
        LabelNode loopNext = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "earth/terrarium/adastra/common/recipes/base/IngredientHolder", "count", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/entity/player/Inventory", "getContainerSize", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, afterInner));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, afterInner));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "earth/terrarium/adastra/common/recipes/base/IngredientHolder",
            "ingredient", "()Lnet/minecraft/world/item/crafting/Ingredient;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/entity/player/Inventory", "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/crafting/Ingredient", "test", "(Lnet/minecraft/world/item/ItemStack;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/entity/player/Inventory", "removeItem", "(II)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(loopNext);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
        mn.instructions.insert(astore5, il);
        return true;
    }

    // 3. FluidUtils.moveContainerToItem -> add container.setChanged()
    private static boolean patchFluidUtils(ClassNode cn) {
        MethodNode mn = findMethod(cn, "moveContainerToItem",
            "(Lnet/minecraft/world/Container;"
            + "Learth/terrarium/common_storage_lib/storage/base/CommonStorage;"
            + "III)V");
        int inserts = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (("net/minecraft/world/Container".equals(mi.owner) && "setItem".equals(mi.name))
                    || ("net/minecraft/world/item/ItemStack".equals(mi.owner) && "grow".equals(mi.name))) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    call.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "net/minecraft/world/Container", "setChanged", "()V", true));
                    mn.instructions.insert(n, call);
                    inserts++;
                }
            }
        }
        return inserts == 2;
    }

    // 4. FloodFill3D.{run, lambda$static$0}
    private static boolean patchFloodFill3D(ClassNode cn) {
        int hits = 0;
        {
            MethodNode mn = findMethod(cn, "run",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;I"
                + "Learth/terrarium/adastra/common/utils/floodfill/FloodFill3D$SolidBlockPredicate;Z)"
                + "Ljava/util/Set;");
            // Locate getBlockState call and the IINC 12, 1 label right after enqueue
            MethodInsnNode getState = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getBlockState".equals(mi.name)) {
                    getState = mi;
                    break;
                }
            }
            if (getState == null) return false;
            AbstractInsnNode aload0 = getState.getPrevious().getPrevious();
            if (aload0 == null || aload0.getOpcode() != Opcodes.ALOAD) return false;
            LabelNode nextDir = null;
            for (AbstractInsnNode n = getState.getNext(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                    AbstractInsnNode nxt = ji.label.getNext();
                    while (nxt instanceof LineNumberNode || nxt instanceof FrameNode) {
                        nxt = nxt.getNext();
                    }
                    if (nxt instanceof IincInsnNode ii && ii.var == 12) {
                        nextDir = ji.label;
                        break;
                    }
                }
            }
            if (nextDir == null) return false;
            // Ensure FrameNode at nextDir has only 14 JVM slots (0..13; without BlockState local 14)
            // because the new guards jump here before local 14 is assigned.
            AbstractInsnNode fnScan = nextDir.getNext();
            while (fnScan instanceof LineNumberNode) fnScan = fnScan.getNext();
            if (fnScan instanceof FrameNode) {
                mn.instructions.remove(fnScan);
            }
            mn.instructions.insert(nextDir, new FrameNode(Opcodes.F_NEW, 13, new Object[] {
                "net/minecraft/world/level/Level",
                "net/minecraft/core/BlockPos",
                Opcodes.INTEGER,
                "earth/terrarium/adastra/common/utils/floodfill/FloodFill3D$SolidBlockPredicate",
                Opcodes.INTEGER,
                "java/lang/Object",
                "it/unimi/dsi/fastutil/longs/LongArrayFIFOQueue",
                Opcodes.LONG,
                "net/minecraft/core/BlockPos$MutableBlockPos",
                "[Lnet/minecraft/core/Direction;",
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "net/minecraft/core/Direction"
            }, 0, new Object[0]));
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/core/BlockPos$MutableBlockPos", "asLong", "()J", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/LongSet", "contains", "(J)Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFNE, nextDir));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, nextDir));
            mn.instructions.insertBefore(aload0, guard);
            hits++;
        }
        {
            MethodNode mn = findMethod(cn, "lambda$static$0",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
                + "Lnet/minecraft/world/level/block/state/BlockState;"
                + "Lit/unimi/dsi/fastutil/longs/LongSet;"
                + "Lit/unimi/dsi/fastutil/longs/LongArrayFIFOQueue;"
                + "Lnet/minecraft/core/Direction;)Z");
            MethodInsnNode getState = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getBlockState".equals(mi.name)) {
                    getState = mi;
                    break;
                }
            }
            if (getState == null) return false;
            AbstractInsnNode aload0 = getState.getPrevious().getPrevious();
            if (!(aload0 instanceof VarInsnNode v0) || v0.var != 0) return false;
            if (!(getState.getPrevious() instanceof VarInsnNode vPos)) return false;
            int adjLocal = vPos.var;
            LabelNode nextDir = null;
            for (AbstractInsnNode n = getState.getNext(); n != null; n = n.getNext()) {
                if (n instanceof IincInsnNode ii && ii.var == 9) {
                    AbstractInsnNode prev = n.getPrevious();
                    while (prev != null && !(prev instanceof LabelNode)) {
                        if (prev instanceof LineNumberNode || prev instanceof FrameNode) prev = prev.getPrevious();
                        else break;
                    }
                    if (prev instanceof LabelNode ln) {
                        nextDir = ln;
                        break;
                    }
                }
            }
            if (nextDir == null) return false;
            // Ensure FrameNode at nextDir stops before BlockPos local 11 (0..10) because
            // the axis-skip goto jumps before local 11 is assigned, and our isLoaded guard
            // jumps before BlockState local 12 is assigned.
            AbstractInsnNode fnScan2 = nextDir.getNext();
            while (fnScan2 instanceof LineNumberNode) fnScan2 = fnScan2.getNext();
            if (fnScan2 instanceof FrameNode) {
                mn.instructions.remove(fnScan2);
            }
            mn.instructions.insert(nextDir, new FrameNode(Opcodes.F_NEW, 11, new Object[] {
                "net/minecraft/world/level/Level",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState",
                "it/unimi/dsi/fastutil/longs/LongSet",
                "it/unimi/dsi/fastutil/longs/LongArrayFIFOQueue",
                "net/minecraft/core/Direction",
                "net/minecraft/world/phys/shapes/VoxelShape",
                "[Lnet/minecraft/core/Direction;",
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "net/minecraft/core/Direction"
            }, 0, new Object[0]));
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new VarInsnNode(Opcodes.ALOAD, adjLocal));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, nextDir));
            mn.instructions.insertBefore(aload0, guard);
            hits++;
        }
        return hits == 2;
    }

    // 5. EnergizerBlockEntity$1.set(long)
    private static boolean patchEnergizerInner(ClassNode cn) {
        MethodNode mn = findMethod(cn, "set", "(J)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/world/level/Level".equals(mi.owner)
                && "getGameTime".equals(mi.name)) {
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(ok);
                guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {
                    cn.name, Opcodes.LONG
                }, 1, new Object[] { "net/minecraft/world/level/Level" }));
                mn.instructions.insertBefore(n, guard);
                return true;
            }
        }
        return false;
    }

    // 6. Machine BE update() null level guard
    private static boolean patchMachineUpdateGuard(ClassNode cn) {
        MethodNode mn = findMethod(cn, "update", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/world/level/Level".equals(mi.owner)
                && "isClientSide".equals(mi.name)) {
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(ok);
                guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { cn.name },
                    1, new Object[] { "net/minecraft/world/level/Level" }));
                mn.instructions.insertBefore(n, guard);
                return true;
            }
        }
        return false;
    }

    // 7. FlagBlock.updateShape: replace state.canSurvive(level, pos) with Block.canSupportRigidBlock(level, pos.below())
    private static boolean patchFlagBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/core/Direction;"
            + "Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/world/level/LevelAccessor;"
            + "Lnet/minecraft/core/BlockPos;"
            + "Lnet/minecraft/core/BlockPos;)"
            + "Lnet/minecraft/world/level/block/state/BlockState;");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)
                && "canSurvive".equals(mi.name)) {
                AbstractInsnNode p1 = n.getPrevious(); // aload 5
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // aload 4
                AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null; // aload 1
                if (!(p3 instanceof VarInsnNode v1) || v1.var != 1) return false;
                if (!(p2 instanceof VarInsnNode v4) || v4.var != 4) return false;
                if (!(p1 instanceof VarInsnNode v5) || v5.var != 5) return false;
                InsnList repl = new InsnList();
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/core/BlockPos", "below", "()Lnet/minecraft/core/BlockPos;", false));
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/minecraft/world/level/block/Block", "canSupportRigidBlock",
                    "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Z", false));
                mn.instructions.remove(p3);
                mn.instructions.insertBefore(n, repl);
                mn.instructions.remove(n);
                return true;
            }
        }
        return false;
    }

    // 8. SlidingDoorBlock.{useWithoutItem, onWrench}
    private static boolean patchSlidingDoorBlock(ClassNode cn) {
        int hits = 0;
        {
            MethodNode mn = findMethod(cn, "useWithoutItem",
                "(Lnet/minecraft/world/level/block/state/BlockState;"
                + "Lnet/minecraft/world/level/Level;"
                + "Lnet/minecraft/core/BlockPos;"
                + "Lnet/minecraft/world/entity/player/Player;"
                + "Lnet/minecraft/world/phys/BlockHitResult;)"
                + "Lnet/minecraft/world/InteractionResult;");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && "OPEN".equals(fi.name)) {
                    AbstractInsnNode stateLoad = fi.getPrevious(); // aload 15
                    AbstractInsnNode posLoad = stateLoad != null ? stateLoad.getPrevious() : null; // aload 14
                    AbstractInsnNode lvlLoad = posLoad != null ? posLoad.getPrevious() : null; // aload 2
                    if (!(stateLoad instanceof VarInsnNode vs) || !(lvlLoad instanceof VarInsnNode)) return false;
                    LabelNode skip = findNextIincLabel(n, 12);
                    if (skip == null) return false;
                    // Insert F_NEW frame at skip if none is present (no prior jump targeted iinc 12, 1)
                    AbstractInsnNode fnSkip = skip.getNext();
                    while (fnSkip instanceof LineNumberNode) fnSkip = fnSkip.getNext();
                    if (!(fnSkip instanceof FrameNode)) {
                        mn.instructions.insert(skip, new FrameNode(Opcodes.F_NEW, 16, new Object[] {
                            cn.name,
                            "net/minecraft/world/level/block/state/BlockState",
                            "net/minecraft/world/level/Level",
                            "net/minecraft/core/BlockPos",
                            "net/minecraft/world/entity/player/Player",
                            "net/minecraft/world/phys/BlockHitResult",
                            "net/minecraft/core/BlockPos",
                            "net/minecraft/world/level/block/state/BlockState",
                            Opcodes.INTEGER,
                            "net/minecraft/core/Direction",
                            "[Learth/terrarium/adastra/common/blocks/properties/SlidingDoorPartProperty;",
                            Opcodes.INTEGER,
                            Opcodes.INTEGER,
                            "earth/terrarium/adastra/common/blocks/properties/SlidingDoorPartProperty",
                            "net/minecraft/core/BlockPos",
                            "net/minecraft/world/level/block/state/BlockState"
                        }, 0, new Object[0]));
                    }
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/level/block/state/BlockState", "getBlock",
                        "()Lnet/minecraft/world/level/block/Block;", false));
                    guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                    mn.instructions.insertBefore(lvlLoad, guard);
                    hits++;
                    break;
                }
            }
        }
        {
            MethodNode mn = findMethod(cn, "onWrench",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
                + "Lnet/minecraft/world/level/block/state/BlockState;"
                + "Lnet/minecraft/core/Direction;"
                + "Lnet/minecraft/world/entity/player/Player;"
                + "Lnet/minecraft/world/phys/Vec3;)V");
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && "LOCKED".equals(fi.name)) {
                    AbstractInsnNode stateLoad = fi.getPrevious(); // aload 14
                    AbstractInsnNode posLoad = stateLoad != null ? stateLoad.getPrevious() : null; // aload 13
                    AbstractInsnNode lvlLoad = posLoad != null ? posLoad.getPrevious() : null; // aload 1
                    if (!(stateLoad instanceof VarInsnNode vs) || !(lvlLoad instanceof VarInsnNode)) return false;
                    LabelNode skip = findNextIincLabel(n, 11);
                    if (skip == null) return false;
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, vs.var));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/level/block/state/BlockState", "getBlock",
                        "()Lnet/minecraft/world/level/block/Block;", false));
                    guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                    mn.instructions.insertBefore(lvlLoad, guard);
                    hits++;
                    break;
                }
            }
        }
        return hits == 2;
    }

    private static LabelNode findNextIincLabel(AbstractInsnNode from, int varIdx) {
        for (AbstractInsnNode n = from.getNext(); n != null; n = n.getNext()) {
            if (n instanceof IincInsnNode ii && ii.var == varIdx) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && (p instanceof LineNumberNode || p instanceof FrameNode)) {
                    p = p.getPrevious();
                }
                if (p instanceof LabelNode ln) return ln;
                return null;
            }
        }
        return null;
    }

    // 9. PipeBlock.updateShape: guard (Level)level casts with instanceof Level
    private static boolean patchPipeBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/core/Direction;"
            + "Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/world/level/LevelAccessor;"
            + "Lnet/minecraft/core/BlockPos;"
            + "Lnet/minecraft/core/BlockPos;)"
            + "Lnet/minecraft/world/level/block/state/BlockState;");
        AbstractInsnNode firstCast = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                && "net/minecraft/world/level/Level".equals(ti.desc)) {
                firstCast = n;
                break;
            }
        }
        if (firstCast == null) return false;
        AbstractInsnNode aload4 = firstCast.getPrevious();
        AbstractInsnNode aload0 = aload4 != null ? aload4.getPrevious() : null;
        if (!(aload0 instanceof VarInsnNode v0) || v0.var != 0) return false;
        if (!(aload4 instanceof VarInsnNode v4) || v4.var != 4) return false;
        // Find target label of Pass38CommonCompat.updateShapeSelf call (starts with aload 0, aload 1, aload 2, aload 3)
        LabelNode endIf = null;
        for (AbstractInsnNode n = firstCast.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "earth/terrarium/adastra/compat264/Pass38CommonCompat".equals(mi.owner)
                && "updateShapeSelf".equals(mi.name)) {
                // walk back 7 loads to the LabelNode
                AbstractInsnNode p = n;
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                // Ensure we found the label before aload 0 (not inside pipeChanged)
                AbstractInsnNode q = n.getPrevious();
                int loads = 0;
                while (q != null && loads < 7) {
                    if (q instanceof VarInsnNode) loads++;
                    q = q.getPrevious();
                }
                while (q != null && !(q instanceof LabelNode)) q = q.getPrevious();
                if (q instanceof LabelNode ln) {
                    endIf = ln;
                }
                break;
            }
        }
        if (endIf == null) return false;
        // Replace FrameNode at endIf with 7 locals (0..6) since instanceof Level skips local 7/8
        AbstractInsnNode fnEnd = endIf.getNext();
        while (fnEnd instanceof LineNumberNode) fnEnd = fnEnd.getNext();
        if (fnEnd instanceof FrameNode) {
            mn.instructions.remove(fnEnd);
        }
        mn.instructions.insert(endIf, new FrameNode(Opcodes.F_NEW, 7, new Object[] {
            cn.name,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/core/Direction",
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/LevelAccessor",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos"
        }, 0, new Object[0]));
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/Level"));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, endIf));
        mn.instructions.insertBefore(aload0, guard);
        return true;
    }

    // 10. RangeOptionWidget.keyPressed: remove '/ (this.width - 8)'
    private static boolean patchRangeOptionWidget(ClassNode cn) {
        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DDIV) {
                AbstractInsnNode f2d = n.getPrevious();
                AbstractInsnNode i2f = f2d != null ? f2d.getPrevious() : null;
                AbstractInsnNode isub = i2f != null ? i2f.getPrevious() : null;
                AbstractInsnNode bipush = isub != null ? isub.getPrevious() : null;
                AbstractInsnNode getf = bipush != null ? bipush.getPrevious() : null;
                AbstractInsnNode aload0 = getf != null ? getf.getPrevious() : null;
                if (f2d != null && f2d.getOpcode() == Opcodes.F2D
                    && i2f != null && i2f.getOpcode() == Opcodes.I2F
                    && isub != null && isub.getOpcode() == Opcodes.ISUB
                    && bipush instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 8
                    && getf instanceof FieldInsnNode fi && "width".equals(fi.name)
                    && aload0 instanceof VarInsnNode v0 && v0.var == 0) {
                    mn.instructions.remove(aload0);
                    mn.instructions.remove(getf);
                    mn.instructions.remove(bipush);
                    mn.instructions.remove(isub);
                    mn.instructions.remove(i2f);
                    mn.instructions.remove(f2d);
                    mn.instructions.remove(n);
                    return true;
                }
            }
        }
        return false;
    }

    // SkyAesthetics: SkyProperties$RenderCondition.isSkyRendered
    private static boolean patchSkyRenderCondition(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isSkyRendered", "()Z");
        AbstractInsnNode lastIret = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IRETURN) lastIret = n;
        }
        if (lastIret == null) return false;
        AbstractInsnNode prev = lastIret.getPrevious();
        if (prev == null || prev.getOpcode() != Opcodes.ICONST_1) return false;
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name,
            "isPlayerAtHeight", "(Lnet/minecraft/client/player/LocalPlayer;)Z", false));
        mn.instructions.insertBefore(prev, repl);
        mn.instructions.remove(prev);
        return true;
    }
}
"""


def find_asm_cp() -> str:
    jars = sorted(str(p) for p in ASM_DIR.rglob("*.jar"))
    if not jars:
        raise RuntimeError(f"No ASM jars found under {ASM_DIR}")
    return os.pathsep.join(jars)


def compile_helper(tmp: Path, asm_cp: str) -> Path:
    src = tmp / "PatchSlice33.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    out_dir = tmp / "cls"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["javac", "-cp", asm_cp, "-d", str(out_dir), str(src)],
        capture_output=True, text=True
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return out_dir


def detect_kind(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
    if ADASTRA_TARGETS[0] in names:
        return "adastra"
    if SKY_TARGETS[0] in names:
        return "sky"
    raise RuntimeError(f"Unrecognized jar for slice 33: {jar_path}")


def targets_for(kind: str) -> list[str]:
    return ADASTRA_TARGETS if kind == "adastra" else SKY_TARGETS


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_on_jar(mode: str, jar_path: Path, kind: str, helper_dir: Path, asm_cp: str, tmp: Path) -> int:
    work = tmp / f"work_{kind}_{mode}_{jar_path.stem}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    targets = targets_for(kind)
    with zipfile.ZipFile(jar_path, "r") as z:
        for t in targets:
            out = work / t
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(t))

    nbt_replacements: dict[str, bytes] = {}
    if kind == "adastra":
        nbt_unpatched = []
        with zipfile.ZipFile(jar_path, "r") as z:
            for nbt_name in ADASTRA_STRUCTURE_NBTS:
                orig = z.read(nbt_name)
                new_gz, ch = _upgrade_structure_nbt(orig)
                if ch:
                    nbt_unpatched.append(nbt_name)
                    nbt_replacements[nbt_name] = new_gz
        if mode == "check" and nbt_unpatched:
            for n in nbt_unpatched:
                print(f"UNPATCHED_NBT: {n}")

    cp = os.pathsep.join([str(helper_dir), asm_cp])
    res = subprocess.run(
        ["java", "-cp", cp, "PatchSlice33", mode, kind, str(work)],
        capture_output=True, text=True
    )
    if res.stdout:
        print(res.stdout, end="")
    if res.stderr:
        print(res.stderr, end="", file=sys.stderr)
    if mode == "check":
        if nbt_replacements:
            return 1
        return res.returncode
    if res.returncode != 0:
        return res.returncode

    if "CHANGED_COUNT=0" in res.stdout and not nbt_replacements:
        return 0

    replacements = {}
    if "CHANGED_COUNT=0" not in res.stdout:
        replacements.update({t: (work / t).read_bytes() for t in targets})
    replacements.update(nbt_replacements)
    for n in sorted(nbt_replacements):
        print(f"PATCHED_NBT: {n}")
    if nbt_replacements:
        print(f"NBT_CHANGED_COUNT={len(nbt_replacements)}")
    out_jar = tmp / f"out_{jar_path.name}"
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_jar, "w") as zout:
        for info in zin.infolist():
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            ni.compress_type = (
                zipfile.ZIP_STORED
                if info.filename.startswith(("META-INF/jars/", "META-INF/jarjar/")) and info.filename.endswith(".jar")
                else info.compress_type
            )
            ni.external_attr = info.external_attr
            data = replacements.get(info.filename)
            if data is None:
                data = zin.read(info.filename)
            zout.writestr(ni, data)

    # Validate output jar
    with zipfile.ZipFile(out_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed on {bad}")
        names = zchk.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError("Duplicate zip entries detected!")
        for n in names:
            if n.startswith(("META-INF/jars/", "META-INF/jarjar/")) and n.endswith(".jar"):
                info = zchk.getinfo(n)
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JiJ not ZIP_STORED: {n}")

    # Atomic replace
    stage = jar_path.with_suffix(jar_path.suffix + ".s33tmp")
    shutil.copy2(out_jar, stage)
    os.replace(stage, jar_path)
    return 0


def audit_jar(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith(("META-INF/jars/", "META-INF/jarjar/")) and n.endswith(".jar"):
                if z.getinfo(n).compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
        return (tz is None, dups, bad_jij)


def self_test(helper_dir: Path, asm_cp: str, adastra_jar: Path, sky_jar: Path, tmp: Path) -> int:
    ok = True
    for kind, src_jar in [("adastra", adastra_jar), ("sky", sky_jar)]:
        c1 = tmp / f"st_{kind}_1.jar"
        c2 = tmp / f"st_{kind}_2.jar"
        shutil.copy2(src_jar, c1)
        shutil.copy2(src_jar, c2)

        r0 = run_on_jar("check", c1, kind, helper_dir, asm_cp, tmp)
        r1 = run_on_jar("apply", c1, kind, helper_dir, asm_cp, tmp)
        sha1 = sha256_file(c1)
        chk = run_on_jar("check", c1, kind, helper_dir, asm_cp, tmp)
        r2 = run_on_jar("apply", c1, kind, helper_dir, asm_cp, tmp)
        sha2 = sha256_file(c1)

        # Determinism check on second fresh copy
        run_on_jar("apply", c2, kind, helper_dir, asm_cp, tmp)
        sha_det = sha256_file(c2)

        # Negative test: check returns 1 on unpatched copy
        neg_copy = tmp / f"st_{kind}_neg.jar"
        shutil.copy2(src_jar, neg_copy)
        rneg = run_on_jar("check", neg_copy, kind, helper_dir, asm_cp, tmp)

        tz_ok, dups, bad_jij = audit_jar(c1)
        idem = (sha1 == sha2) and (r2 == 0)
        det = (sha1 == sha_det)
        # If src_jar is already patched, r0==0 and neg is N/A on already-patched input; else r0==1 and rneg==1
        neg_ok = (rneg == 1) if r0 == 1 else True
        print(
            f"SELF_TEST[{kind}] r0={r0} r1={r1} chk={chk} r2={r2} "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip={'None' if tz_ok else 'BAD'} "
            f"dups={dups} bad_jij={bad_jij} sha={sha1}"
        )
        if not (r1 == 0 and chk == 0 and idem and det and neg_ok and tz_ok and dups == 0 and not bad_jij):
            ok = False
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 3 Slice 33 patcher (AdAstra + SkyAesthetics)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", nargs="?", const="ALL", metavar="JAR")
    g.add_argument("--apply", nargs="?", const="ALL", metavar="JAR")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--adastra-jar", type=Path, default=DEFAULT_ADASTRA)
    ap.add_argument("--sky-jar", type=Path, default=DEFAULT_SKY)
    args = ap.parse_args()

    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="s33_patch_") as td:
        tmp = Path(td)
        helper_dir = compile_helper(tmp, asm_cp)

        if args.self_test:
            return self_test(helper_dir, asm_cp, args.adastra_jar, args.sky_jar, tmp)

        mode = "check" if args.check is not None else "apply"
        spec = args.check if mode == "check" else args.apply
        if spec == "ALL":
            pairs = [("adastra", args.adastra_jar), ("sky", args.sky_jar)]
        else:
            p = Path(spec)
            pairs = [(detect_kind(p), p)]

        rc = 0
        for kind, jar in pairs:
            r = run_on_jar(mode, jar, kind, helper_dir, asm_cp, tmp)
            if r != 0:
                rc = r
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
