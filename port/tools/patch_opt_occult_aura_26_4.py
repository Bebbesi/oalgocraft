#!/usr/bin/env python3
"""Phase B OW2 ASM 9.x + lossless asset/JSON optimization patcher for Slice 8 JARs.

Targets (MC 26.4 / NeoForge 26.4.0.32-beta, JDK 25):
  1. Malum-Suite-26.4.jar
     - assets/malum/sounds.json: set stream=true on sound entries for long music discs
       (aesthetica, arcane_elegy) and ambient loops >=9s (~55.7 MiB PCM RAM saved on discs).
     - data/malum/jukebox_song/{aesthetica,arcane_elegy}.json: fix 20x ticks-as-seconds bug
       (7920.0 -> 396.0, 5320.0 -> 267.0).
     - Delete unreferenced assets/malum/textures/vfx/uv_test.png (396 KB).
     - team/lodestar/lodestone/systems/model/obj/data/FallbackPair: add missing hashCode().
     - com/sammy/malum/common/worldgen/WorldgenHelper.updateLeaves: convert non-Set logs
       (size > 8) to HashSet to eliminate O(L^2) Collection.contains().
     - com/sammy/malum/common/data/attachment/WindTunnelData.tickData: empty fast-return +
       isLoaded(source) guard around Level.getBlockEntity(source).
  2. eidolon_repraised-26.4.jar
     - assets/eidolon_repraised/sounds.json: move parousia stream=true inside sounds[] object
       (~15.5 MiB OpenAL PCM RAM saved).
     - alexthw/eidolon_repraised/common/ritual/RepellingRitual.tick: guard div-by-zero NaN
       when dx == 0 && dz == 0.
     - alexthw/eidolon_repraised/api/spells/{SignSequence,Spell}: add missing hashCode().
  3. hexerei-26.4.jar
     - Delete unreferenced root Hexerei.png (1.15 MB; book uses assets/hexerei/textures/book/hexerei.png).
     - NatureCovenLegProcessor.processBlock: check RED_STAINED_GLASS_PANE + WorldGenRegion.getCenter()
       / hasChunk() before calling LevelReader.getChunk().
     - NatureCovenStructure & DarkCovenStructure.afterPlace: clip betweenClosed bounds to ChunkPos
       and remove Exception.printStackTrace() stderr spam.
     - CandleTile.updateAnalog: sendBlockUpdated only when redstoneAnalogSignal actually changed.
     - BookOfShadowsAltarTile.tickCandles / tick: reuse BlockPos.ZERO (3x alloc/tick), guard
       getBlockEntity with isLoaded(), throttle getNearestPlayer to every 4 ticks.
     - CrowPerchRenderer.renderPerch: null-guard getPlayer()/level(), early-return on empty crowList,
       reuse ThreadLocal<HashMap>.
     - HexereiUtil.getTileEntitiesAroundPosition: eliminate O(N^2) ArrayList.contains() across
       disjoint chunk BE maps.
     - PageDrawing.tick: reuse bookmarkHoverAmountOld / bookmarkHovered ArrayLists instead of
       allocating 2 new ArrayLists every client tick.
  4. ForbiddenArcanus-Suite-26.4.jar
     - Delete 18 exact-duplicate unreferenced assets/forbidden_arcanus/textures/effect/magic_circle/**
       entries (and .mcmeta); renderer + atlas use entity/magic_circle/.
     - Lossless PNG metadata chunk strip (tEXt/iTXt/zTXt/eXIf/tIME/pHYs; pixel + ICC untouched).
     - valhelsia_core RemoveWaterProcessor.processBlock: guard target & neighbor getChunk with
       WorldGenRegion.getCenter() / hasChunk() and read neighbor state from LevelChunkSection.
     - QuantumInjectorBlockEntity.transferEssence: reuse non-null EssencePath; throttle active
       sendBlockUpdated to every 5 ticks (or empty transition).
     - CollectBloodTickEffect.tick: throttle to every 5 ticks (cachedHealth preserves 100% blood).
  5. NaturesAura-Suite-26.4.jar
     - Lossless PNG metadata chunk strip (tEXt/iTXt/zTXt/eXIf/tIME/pHYs).
     - Add de/ellpeck/naturesaura/api/aura/chunk/OalgoEmptyAuraChunk no-op sentinel.
     - IAuraChunk.getAuraChunk: guard !hasChunk / non-LevelChunk -> OalgoEmptyAuraChunk.INSTANCE.
     - PacketAuraChunk.tryHandle: guard !level.hasChunk(chunkX, chunkZ) -> return false.
     - NetherDecayEffect.update: throttle to every 10 ticks (matching sibling effects).
     - ItemPickaxe.inventoryTick: throttle to every 2 ticks (still catches all tickCount < 5 items).
  6. Occultism-Suite-26.4.jar
     - Lossless PNG metadata chunk strip (tEXt/iTXt/zTXt/eXIf/tIME/pHYs).
     - GoldenSacrificialBowlBlockEntity.tick: rate-limit missing-ingredients LOGGER.warn (1 per 10s).
     - TooltipHandler.onAddInformation: guard off-thread ItemTooltipEvent with isSameThread().
     - ClientPentacleManager.rebuild: extend empty-list retry backoff 20L -> 100L.

Strictly uses ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), CheckClassAdapter + BasicVerifier,
atomic jar replacement, and Python 3.12+ stdlib only.

Usage:
  py -3.14 port/tools/patch_opt_occult_aura_26_4.py --check --mods <mods_dir>
  py -3.14 port/tools/patch_opt_occult_aura_26_4.py --apply --mods <mods_dir>
  py -3.14 port/tools/patch_opt_occult_aura_26_4.py --check <jar_or_dir>...
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tool,
    is_signature_entry,
    sha256_file,
)

PATCH_MARKER_FIELD = "oalgo$optOccAuraPatched"

TARGET_JARS = (
    "Malum-Suite-26.4.jar",
    "eidolon_repraised-26.4.jar",
    "hexerei-26.4.jar",
    "ForbiddenArcanus-Suite-26.4.jar",
    "NaturesAura-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
)

MALUM_STREAM_EVENTS = (
    "aesthetica",
    "arcane_elegy",
    "the_heavens_sing",
    "the_unknown_weeps",
    "ritual_beginning_ambience",
    "ritual_evolution_ambience",
    "completed_ritual_ambience",
    "soulbinding_brazier_fuses",
)

MALUM_JUKEBOX_LENGTHS = {
    "data/malum/jukebox_song/aesthetica.json": 396.0,
    "data/malum/jukebox_song/arcane_elegy.json": 267.0,
}

PNG_STRIP_CHUNKS = frozenset({b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"tIME", b"pHYs"})
PNG_SIG = b"\x89PNG\r\n\x1a\n"
PNG_STRIP_JARS = frozenset({
    "ForbiddenArcanus-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
    "NaturesAura-Suite-26.4.jar",
})

MARKER_CLASSES_BY_JAR: dict[str, tuple[str, ...]] = {
    "Malum-Suite-26.4.jar": (
        "team/lodestar/lodestone/systems/model/obj/data/FallbackPair.class",
        "com/sammy/malum/common/worldgen/WorldgenHelper.class",
        "com/sammy/malum/common/data/attachment/WindTunnelData.class",
    ),
    "eidolon_repraised-26.4.jar": (
        "alexthw/eidolon_repraised/api/spells/SignSequence.class",
        "alexthw/eidolon_repraised/api/spells/Spell.class",
        "alexthw/eidolon_repraised/common/ritual/RepellingRitual.class",
    ),
    "hexerei-26.4.jar": (
        "net/joefoxe/hexerei/world/processor/NatureCovenLegProcessor.class",
        "net/joefoxe/hexerei/world/structure/structures/NatureCovenStructure.class",
        "net/joefoxe/hexerei/world/structure/structures/DarkCovenStructure.class",
        "net/joefoxe/hexerei/tileentity/CandleTile.class",
        "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class",
        "net/joefoxe/hexerei/client/renderer/CrowPerchRenderer.class",
        "net/joefoxe/hexerei/util/HexereiUtil.class",
        "net/joefoxe/hexerei/data/books/PageDrawing.class",
    ),
    "ForbiddenArcanus-Suite-26.4.jar": (
        "net/valhelsia/valhelsia_core/api/common/world/structure/processor/RemoveWaterProcessor.class",
        "com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity.class",
        "com/stal111/forbidden_arcanus/common/block/entity/forge/tick/CollectBloodTickEffect.class",
    ),
    "NaturesAura-Suite-26.4.jar": (
        "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk.class",
        "de/ellpeck/naturesaura/packet/PacketAuraChunk.class",
        "de/ellpeck/naturesaura/chunk/effect/NetherDecayEffect.class",
        "de/ellpeck/naturesaura/items/tools/ItemPickaxe.class",
    ),
    "Occultism-Suite-26.4.jar": (
        "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
        "com/klikli_dev/occultism/handlers/TooltipHandler.class",
        "com/klikli_dev/occultism/client/misc/ClientPentacleManager.class",
    ),
}

EXTRA_CLASSES_BY_JAR: dict[str, tuple[str, ...]] = {
    "NaturesAura-Suite-26.4.jar": (
        "de/ellpeck/naturesaura/api/aura/chunk/OalgoEmptyAuraChunk.class",
    ),
}


# ---------------------------------------------------------------------------
# Pure-Python lossless PNG chunk stripper & JSON/asset patchers
# ---------------------------------------------------------------------------

def strip_png_metadata(data: bytes) -> bytes | None:
    """Drop non-rendering PNG metadata chunks verbatim (zero pixel re-encode)."""
    if len(data) < 33 or data[:8] != PNG_SIG:
        return None
    pos = 8
    out = bytearray(PNG_SIG)
    changed = False
    saw_ihdr = False
    saw_iend = False
    while pos + 12 <= len(data):
        clen, ctype = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + clen
        if end > len(data):
            return None
        if ctype == b"IHDR":
            saw_ihdr = True
        if ctype in PNG_STRIP_CHUNKS:
            changed = True
        else:
            out.extend(data[pos:end])
        pos = end
        if ctype == b"IEND":
            saw_iend = True
            break
    if not changed or not saw_ihdr or not saw_iend or pos != len(data):
        return None
    return bytes(out)


def _patch_sounds_stream(raw: bytes, events: tuple[str, ...], drop_root_keys: tuple[str, ...] = ()) -> bytes | None:
    obj = json.loads(raw.decode("utf-8"))
    changed = False
    for ev_name in events:
        ev = obj.get(ev_name)
        if not isinstance(ev, dict):
            continue
        for rk in drop_root_keys:
            if rk in ev:
                del ev[rk]
                changed = True
        sounds = ev.get("sounds")
        if not isinstance(sounds, list):
            continue
        new_sounds = []
        for entry in sounds:
            if isinstance(entry, str):
                new_sounds.append({"name": entry, "stream": True})
                changed = True
            elif isinstance(entry, dict):
                if entry.get("stream") is not True:
                    upd = dict(entry)
                    upd["stream"] = True
                    new_sounds.append(upd)
                    changed = True
                else:
                    new_sounds.append(entry)
            else:
                new_sounds.append(entry)
        ev["sounds"] = new_sounds
    if not changed:
        return None
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _patch_jukebox_length(raw: bytes, target_sec: float) -> bytes | None:
    obj = json.loads(raw.decode("utf-8"))
    cur = obj.get("length_in_seconds")
    if isinstance(cur, (int, float)) and abs(float(cur) - target_sec) < 1e-6:
        return None
    obj["length_in_seconds"] = target_sec
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def plan_asset_changes(jar_path: Path) -> tuple[dict[str, bytes], set[str], list[str]]:
    """Return (replacements, deletions, descriptions) for non-class entries."""
    name = jar_path.name
    replacements: dict[str, bytes] = {}
    deletions: set[str] = set()
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        if name == "Malum-Suite-26.4.jar":
            if "assets/malum/sounds.json" in names:
                upd = _patch_sounds_stream(zf.read("assets/malum/sounds.json"), MALUM_STREAM_EVENTS)
                if upd is not None:
                    replacements["assets/malum/sounds.json"] = upd
                    notes.append("malum sounds.json stream=true")
            for jb_path, sec in MALUM_JUKEBOX_LENGTHS.items():
                if jb_path in names:
                    upd = _patch_jukebox_length(zf.read(jb_path), sec)
                    if upd is not None:
                        replacements[jb_path] = upd
                        notes.append(f"{jb_path} -> {sec}s")
            dead = "assets/malum/textures/vfx/uv_test.png"
            if dead in names:
                deletions.add(dead)
                notes.append("delete uv_test.png")

        elif name == "eidolon_repraised-26.4.jar":
            if "assets/eidolon_repraised/sounds.json" in names:
                upd = _patch_sounds_stream(
                    zf.read("assets/eidolon_repraised/sounds.json"),
                    ("parousia",),
                    drop_root_keys=("stream", "category"),
                )
                if upd is not None:
                    replacements["assets/eidolon_repraised/sounds.json"] = upd
                    notes.append("eidolon parousia stream=true inside sounds[]")

        elif name == "hexerei-26.4.jar":
            if "Hexerei.png" in names and "assets/hexerei/textures/book/hexerei.png" in names:
                deletions.add("Hexerei.png")
                notes.append("delete root Hexerei.png (1.15 MB)")

        elif name == "ForbiddenArcanus-Suite-26.4.jar":
            prefix = "assets/forbidden_arcanus/textures/effect/magic_circle/"
            dups = sorted(n for n in names if n.startswith(prefix) and not n.endswith("/"))
            if dups:
                deletions.update(dups)
                notes.append(f"delete {len(dups)} dup effect/magic_circle/*")

        if name in PNG_STRIP_JARS:
            saved = 0
            count = 0
            for fn in names:
                if fn in deletions or not fn.lower().endswith(".png"):
                    continue
                raw = zf.read(fn)
                stripped = strip_png_metadata(raw)
                if stripped is not None and len(stripped) < len(raw):
                    replacements[fn] = stripped
                    saved += len(raw) - len(stripped)
                    count += 1
            if count:
                notes.append(f"strip PNG metadata ({count} files, -{saved / 1024:.1f} KB raw)")

    return replacements, deletions, notes


# ---------------------------------------------------------------------------
# Embedded Java OW2 ASM 9.x patcher & verifier (COMPUTE_MAXS only)
# ---------------------------------------------------------------------------

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchOptOccultAura {
    static final String MARKER = "oalgo$optOccAuraPatched";
    static final String SYN_OWNER_DESC = "Z";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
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
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            int acc = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
            if ((cn.access & Opcodes.ACC_INTERFACE) != 0) {
                acc = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
            }
            cn.fields.add(new FieldNode(acc, MARKER, "Z", null, Boolean.TRUE));
        }
    }

    static int verifyClass(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter sink = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(sink, false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + " :: " + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return 1;
    }

    static byte[] writeClass(ClassNode cn, String label) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, label);
        return out;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    static boolean isConstInt(AbstractInsnNode insn, int val) {
        if (val >= -1 && val <= 5) return insn.getOpcode() == Opcodes.ICONST_0 + val;
        if (insn instanceof IntInsnNode ii) return (ii.getOpcode() == Opcodes.BIPUSH || ii.getOpcode() == Opcodes.SIPUSH) && ii.operand == val;
        if (insn instanceof LdcInsnNode li && li.cst instanceof Integer iv) return iv.intValue() == val;
        return false;
    }

    static boolean isPrevNext(AbstractInsnNode node, int[] ops) {
        return false;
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

    static void addSafeHashCodeFallbackPair(ClassNode cn) {
        if (hasMethod(cn, "hashCode", "()I")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", "()I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "defaultValue", "Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "overrideValue", "Ljava/lang/Object;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
    }

    static void addSafeHashCodeSpell(ClassNode cn) {
        if (hasMethod(cn, "hashCode", "()I")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", "()I", null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "registryName", "Lnet/minecraft/resources/Identifier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
    }

    static void addSafeHashCodeSignSequence(ClassNode cn) {
        if (hasMethod(cn, "hashCode", "()I")) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", "()I", null, null);
        InsnList il = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "seq", "Ljava/util/ArrayDeque;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/ArrayDeque"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "iterator", "()Ljava/util/Iterator;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "java/util/ArrayDeque", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "java/util/ArrayDeque", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
    }

    static MethodNode renameToImpl(ClassNode cn, String name, String desc, String implName, boolean makeStatic) {
        MethodNode orig = findMethod(cn, name, desc);
        orig.name = implName;
        int acc = orig.access;
        acc &= ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED);
        acc |= Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        if (makeStatic) acc |= Opcodes.ACC_STATIC;
        orig.access = acc;
        return orig;
    }

    // ---- 1. Malum ----

    static byte[] patchFallbackPair(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        addSafeHashCodeFallbackPair(cn);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchWorldgenHelper(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/world/level/LevelAccessor;Ljava/util/Collection;)V";
        MethodNode orig = findMethod(cn, "updateLeaves", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "updateLeaves", desc, "oalgo$updateLeavesImpl", true);

        MethodNode w = new MethodNode(origAcc, "updateLeaves", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lCall = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/Set"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lCall));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/LevelAccessor", "java/util/Collection"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$updateLeavesImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchWindTunnelData(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/world/entity/Entity;)V";
        MethodNode orig = findMethod(cn, "tickData", desc);
        int origAcc = orig.access;
        int replaced = 0;
        for (AbstractInsnNode insn : orig.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
                orig.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$getLoadedBlockEntity",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
                replaced++;
            }
        }
        if (replaced == 0) throw new IllegalStateException("WindTunnelData.tickData: getBlockEntity not found");

        // Helper: oalgo$getLoadedBlockEntity(Level, BlockPos)
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getLoadedBlockEntity",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", null, null);
        InsnList hl = h.instructions;
        LabelNode lRetNull = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lRetNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lRetNull);
        hl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.ACONST_NULL));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        // Wrapper: fast-return if influence.isEmpty() && activeTime == 0
        renameToImpl(cn, "tickData", desc, "oalgo$tickDataImpl", false);
        MethodNode w = new MethodNode(origAcc, "tickData", desc, orig.signature, null);
        InsnList wl = w.instructions;
        LabelNode lRun = new LabelNode();
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "influence", "Ljava/util/HashMap;"));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
        wl.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "activeTime", "I"));
        wl.add(new JumpInsnNode(Opcodes.IFNE, lRun));
        wl.add(new InsnNode(Opcodes.RETURN));
        wl.add(lRun);
        wl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$tickDataImpl", desc, false));
        wl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    // ---- 2. Eidolon ----

    static byte[] patchSignSequence(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        addSafeHashCodeSignSequence(cn);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchSpell(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        addSafeHashCodeSpell(cn);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchRepellingRitual(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "tick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lalexthw/eidolon_repraised/api/ritual/Ritual$RitualResult;");
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode li && li.cst instanceof Double dv && dv.doubleValue() == 90.0d) {
                AbstractInsnNode n1 = nextReal(li);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null;
                if (n1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD
                        && n2 instanceof MethodInsnNode lm && lm.name.equals("length") && lm.owner.equals("net/minecraft/world/phys/Vec3")
                        && n3 != null && n3.getOpcode() == Opcodes.DDIV
                        && n4 instanceof MethodInsnNode sm && sm.name.equals("scale") && sm.owner.equals("net/minecraft/world/phys/Vec3")) {
                    // Replace: [ldc 90.0, aload 9, length, ddiv, scale] -> [ldc 90.0, invokestatic oalgo$safeScale(Vec3, double)]
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.set(n4, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$safeScale",
                        "(Lnet/minecraft/world/phys/Vec3;D)Lnet/minecraft/world/phys/Vec3;", false));
                    hits++;
                }
            }
        }
        if (hits == 0) throw new IllegalStateException("RepellingRitual.tick: 90.0 / vec.length() pattern not found");

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeScale", "(Lnet/minecraft/world/phys/Vec3;D)Lnet/minecraft/world/phys/Vec3;", null, null);
        InsnList hl = h.instructions;
        LabelNode lOk = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "length", "()D", false));
        hl.add(new VarInsnNode(Opcodes.DSTORE, 3));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 3));
        hl.add(new LdcInsnNode(1.0e-4d));
        hl.add(new InsnNode(Opcodes.DCMPL));
        hl.add(new JumpInsnNode(Opcodes.IFGE, lOk));
        hl.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
        hl.add(new InsnNode(Opcodes.DUP));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 1));
        hl.add(new InsnNode(Opcodes.DCONST_0));
        hl.add(new InsnNode(Opcodes.DCONST_0));
        hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lOk);
        hl.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/phys/Vec3", Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 1));
        hl.add(new VarInsnNode(Opcodes.DLOAD, 3));
        hl.add(new InsnNode(Opcodes.DDIV));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "scale", "(D)Lnet/minecraft/world/phys/Vec3;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    // ---- 3. Hexerei ----

    static byte[] patchNatureCovenLegProcessor(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;";
        String infoCls = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo";
        MethodNode orig = findMethod(cn, "processBlock", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "processBlock", desc, "oalgo$processBlockImpl", false);

        MethodNode w = new MethodNode(origAcc, "processBlock", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lCheckRegion = new LabelNode();
        LabelNode lCall = new LabelNode();
        LabelNode lNonRegion = new LabelNode();
        // if (info.state().getBlock() != Blocks.STAINED_GLASS_PANE.red()) return info;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "state", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "STAINED_GLASS_PANE", "Lnet/minecraft/world/level/block/ColorCollection;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/ColorCollection", "red", "()Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lCheckRegion));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        // chunkPos = ChunkPos.containing(info.pos());
        il.add(lCheckRegion);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", infoCls,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNonRegion));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "getCenter", "()Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "containing", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "state", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getReturnBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)L" + infoCls + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // non-WorldGenRegion: check hasChunk
        il.add(lNonRegion);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", infoCls,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "hasChunk", "(II)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        // delegate
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", infoCls,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings"
        }, 0, new Object[]{}));
        for (int i = 0; i <= 6; i++) il.add(new VarInsnNode(Opcodes.ALOAD, i));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$processBlockImpl", desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchCovenStructure(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "afterPlace",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/levelgen/structure/BoundingBox;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/level/levelgen/structure/pieces/PiecesContainer;)V");
        int bcHits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("net/minecraft/core/BlockPos")
                    && mi.name.equals("betweenClosed")
                    && mi.desc.equals("(IIIIII)Ljava/lang/Iterable;")) {
                mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 6));
                mn.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$betweenClosedClipped",
                    "(IIIIIILnet/minecraft/world/level/ChunkPos;)Ljava/lang/Iterable;", false));
                bcHits++;
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.name.equals("printStackTrace")
                    && mi.desc.equals("()V")) {
                mn.instructions.set(mi, new InsnNode(Opcodes.POP));
            }
        }
        if (bcHits == 0) throw new IllegalStateException(cn.name + ".afterPlace: betweenClosed not found");

        // Helper: clip [minX..maxX] and [minZ..maxZ] to ChunkPos
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$betweenClosedClipped", "(IIIIIILnet/minecraft/world/level/ChunkPos;)Ljava/lang/Iterable;", null, null);
        InsnList hl = h.instructions;
        LabelNode lEmpty = new LabelNode();
        // minX = Math.max(minX, chunkPos.getMinBlockX())
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMinBlockX", "()I", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 0));
        // maxX = Math.min(maxX, chunkPos.getMaxBlockX())
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMaxBlockX", "()I", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // minZ = Math.max(minZ, chunkPos.getMinBlockZ())
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMinBlockZ", "()I", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // maxZ = Math.min(maxZ, chunkPos.getMaxBlockZ())
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "getMaxBlockZ", "()I", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // if (minX > maxX || minZ > maxZ || minY > maxY) return Collections.emptyList()
        hl.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEmpty));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEmpty));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lEmpty));
        for (int i = 0; i < 6; i++) hl.add(new VarInsnNode(Opcodes.ILOAD, i));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed", "(IIIIII)Ljava/lang/Iterable;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lEmpty);
        hl.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/ChunkPos"
        }, 0, new Object[]{}));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchCandleTile(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode orig = findMethod(cn, "updateAnalog", "()I");
        int origAcc = orig.access;
        int hits = 0;
        for (AbstractInsnNode insn : orig.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("sendBlockUpdated")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;I)V")) {
                orig.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$noopSendBlockUpdated",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;I)V", false));
                hits++;
            }
        }
        if (hits == 0) throw new IllegalStateException("CandleTile.updateAnalog: sendBlockUpdated not found");

        MethodNode noop = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$noopSendBlockUpdated",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;I)V", null, null);
        noop.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(noop);

        renameToImpl(cn, "updateAnalog", "()I", "oalgo$updateAnalogImpl", false);
        MethodNode w = new MethodNode(origAcc, "updateAnalog", "()I", orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "redstoneAnalogSignal", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$updateAnalogImpl", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "sendBlockUpdated",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;I)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchBookOfShadowsAltarTile(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode tc = findMethod(cn, "tickCandles", "()V");
        int zeroHits = 0;
        int beHits = 0;
        for (AbstractInsnNode insn : tc.instructions.toArray()) {
            // Replace new BlockPos(0, 0, 0) -> BlockPos.ZERO
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("net/minecraft/core/BlockPos")) {
                AbstractInsnNode d = nextReal(ti);
                AbstractInsnNode c1 = d != null ? nextReal(d) : null;
                AbstractInsnNode c2 = c1 != null ? nextReal(c1) : null;
                AbstractInsnNode c3 = c2 != null ? nextReal(c2) : null;
                AbstractInsnNode inv = c3 != null ? nextReal(c3) : null;
                if (d != null && d.getOpcode() == Opcodes.DUP
                        && c1 != null && c1.getOpcode() == Opcodes.ICONST_0
                        && c2 != null && c2.getOpcode() == Opcodes.ICONST_0
                        && c3 != null && c3.getOpcode() == Opcodes.ICONST_0
                        && inv instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("<init>") && mi.desc.equals("(III)V")) {
                    tc.instructions.remove(d);
                    tc.instructions.remove(c1);
                    tc.instructions.remove(c2);
                    tc.instructions.remove(c3);
                    tc.instructions.remove(inv);
                    tc.instructions.set(ti, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/BlockPos", "ZERO", "Lnet/minecraft/core/BlockPos;"));
                    zeroHits++;
                    continue;
                }
            }
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
                tc.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$getLoadedBlockEntity",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
                beHits++;
            }
        }
        if (zeroHits == 0 || beHits == 0) {
            throw new IllegalStateException("BookOfShadowsAltarTile.tickCandles: zeroHits=" + zeroHits + " beHits=" + beHits);
        }

        // Throttle tick() getNearestPlayer to every 4 ticks
        MethodNode t = findMethod(cn, "tick", "()V");
        int npHits = 0;
        for (AbstractInsnNode insn : t.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getNearestPlayer")
                    && mi.desc.equals("(DDDDZ)Lnet/minecraft/world/entity/player/Player;")) {
                // Before getNearestPlayer, stack is [Level, D, D, D, D, Z]; insert self-ref via helper or replace with cached check
                // Use a clean wrapper call: push this before the level load is fragile if jumped to; instead keep stack args and use helper
                // Check: only need self reference; insert ALOAD 0 right after the start of the getNearestPlayer call sequence?
                // Walk backwards to the matching ALOAD 0 immediately before GETFIELD level
                AbstractInsnNode scan = prevReal(mi);
                // Exact sequence in javap: aload 0, getfield level, aload 0, getfield worldPosition, getX, i2d, aload 0, getfield worldPosition, getY, i2d, aload 0, getfield worldPosition, getZ, i2d, ldc 5.0, iconst_0, invokevirtual getNearestPlayer
                int steps = 0;
                AbstractInsnNode levelGet = null;
                while (scan != null && steps < 25) {
                    if (scan instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("level")) {
                        levelGet = scan;
                        break;
                    }
                    scan = prevReal(scan);
                    steps++;
                }
                if (levelGet != null) {
                    t.instructions.insert(levelGet, new VarInsnNode(Opcodes.ALOAD, 0));
                    // Wait: stack order would be [Level, this, D, D, D, D, Z] -> push this before levelGet's ALOAD 0 instead
                    t.instructions.remove(levelGet.getNext());
                    AbstractInsnNode aload0 = prevReal(levelGet);
                    if (aload0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        t.instructions.insertBefore(aload0, new VarInsnNode(Opcodes.ALOAD, 0));
                        t.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$getNearestPlayerThrottled",
                            "(L" + cn.name + ";Lnet/minecraft/world/level/Level;DDDDZ)Lnet/minecraft/world/entity/player/Player;", false));
                        npHits++;
                    }
                }
            }
        }
        if (npHits == 0) throw new IllegalStateException("BookOfShadowsAltarTile.tick: getNearestPlayer pattern not found");

        // Helper: oalgo$getLoadedBlockEntity
        MethodNode hbe = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getLoadedBlockEntity",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", null, null);
        InsnList hl = hbe.instructions;
        LabelNode lNull = new LabelNode();
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lNull);
        hl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.ACONST_NULL));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hbe);

        // Helper: oalgo$getNearestPlayerThrottled
        MethodNode hnp = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getNearestPlayerThrottled",
            "(L" + cn.name + ";Lnet/minecraft/world/level/Level;DDDDZ)Lnet/minecraft/world/entity/player/Player;", null, null);
        InsnList nl = hnp.instructions;
        LabelNode lQuery = new LabelNode();
        // if (level == null) return null;
        nl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nl.add(new JumpInsnNode(Opcodes.IFNONNULL, lQuery));
        nl.add(new InsnNode(Opcodes.ACONST_NULL));
        nl.add(new InsnNode(Opcodes.ARETURN));
        nl.add(lQuery);
        nl.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "net/minecraft/world/level/Level",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
        }, 0, new Object[]{}));
        // if ((level.getGameTime() & 3L) != 0L && self.closestPlayer != null && !self.closestPlayer.isRemoved()) return self.closestPlayer;
        LabelNode lDoQuery = new LabelNode();
        nl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        nl.add(new LdcInsnNode(3L));
        nl.add(new InsnNode(Opcodes.LAND));
        nl.add(new InsnNode(Opcodes.LCONST_0));
        nl.add(new InsnNode(Opcodes.LCMP));
        nl.add(new JumpInsnNode(Opcodes.IFEQ, lDoQuery));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "closestPlayer", "Lnet/minecraft/world/entity/player/Player;"));
        nl.add(new JumpInsnNode(Opcodes.IFNULL, lDoQuery));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "closestPlayer", "Lnet/minecraft/world/entity/player/Player;"));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "isRemoved", "()Z", false));
        nl.add(new JumpInsnNode(Opcodes.IFNE, lDoQuery));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        nl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "closestPlayer", "Lnet/minecraft/world/entity/player/Player;"));
        nl.add(new InsnNode(Opcodes.ARETURN));
        nl.add(lDoQuery);
        nl.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "net/minecraft/world/level/Level",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
        }, 0, new Object[]{}));
        nl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        nl.add(new VarInsnNode(Opcodes.DLOAD, 2));
        nl.add(new VarInsnNode(Opcodes.DLOAD, 4));
        nl.add(new VarInsnNode(Opcodes.DLOAD, 6));
        nl.add(new VarInsnNode(Opcodes.DLOAD, 8));
        nl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        nl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getNearestPlayer", "(DDDDZ)Lnet/minecraft/world/entity/player/Player;", false));
        nl.add(new InsnNode(Opcodes.ARETURN));
        // Fix frame local count: locals are [0:self, 1:level, 2-3:x, 4-5:y, 6-7:z, 8-9:dist, 10:bool] -> 7 frame entries!
        cn.methods.add(hnp);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchCrowPerchRenderer(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/client/renderer/SubmitNodeCollector;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/item/ItemStack;)V";
        MethodNode orig = findMethod(cn, "renderPerch", desc);
        int origAcc = orig.access;
        // Replace new HashMap<>() with oalgo$borrowMap()
        int mapHits = 0;
        for (AbstractInsnNode insn : orig.instructions.toArray()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                AbstractInsnNode d = nextReal(ti);
                AbstractInsnNode inv = d != null ? nextReal(d) : null;
                if (d != null && d.getOpcode() == Opcodes.DUP
                        && inv instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    orig.instructions.remove(d);
                    orig.instructions.remove(inv);
                    orig.instructions.set(ti, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$borrowMap", "()Ljava/util/HashMap;", false));
                    mapHits++;
                }
            }
        }
        if (mapHits == 0) throw new IllegalStateException("CrowPerchRenderer.renderPerch: new HashMap<>() not found");

        // ThreadLocal field
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$PERCH_MAP", "Ljava/lang/ThreadLocal;", null, null));
        // Add lazy init inside oalgo$borrowMap (avoid touching <clinit>)
        MethodNode bm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$borrowMap", "()Ljava/util/HashMap;", null, null);
        InsnList bl = bm.instructions;
        LabelNode lHaveTl = new LabelNode();
        LabelNode lHaveMap = new LabelNode();
        bl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$PERCH_MAP", "Ljava/lang/ThreadLocal;"));
        bl.add(new InsnNode(Opcodes.DUP));
        bl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveTl));
        bl.add(new InsnNode(Opcodes.POP));
        bl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        bl.add(new InsnNode(Opcodes.DUP));
        bl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        bl.add(new InsnNode(Opcodes.DUP));
        bl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$PERCH_MAP", "Ljava/lang/ThreadLocal;"));
        bl.add(lHaveTl);
        bl.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 1, new Object[]{"java/lang/ThreadLocal"}));
        bl.add(new InsnNode(Opcodes.DUP));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        bl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
        bl.add(new VarInsnNode(Opcodes.ASTORE, 0));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        bl.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        bl.add(new InsnNode(Opcodes.DUP));
        bl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        bl.add(new VarInsnNode(Opcodes.ASTORE, 0));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new InsnNode(Opcodes.ARETURN));
        bl.add(lHaveMap);
        bl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/HashMap"}, 1, new Object[]{"java/lang/ThreadLocal"}));
        bl.add(new InsnNode(Opcodes.POP));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "clear", "()V", false));
        bl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(bm);

        // Guard wrapper: proxy/player/level null + empty crowList early return
        renameToImpl(cn, "renderPerch", desc, "oalgo$renderPerchImpl", true);
        MethodNode w = new MethodNode(origAcc, "renderPerch", desc, orig.signature, null);
        InsnList wl = w.instructions;
        LabelNode lHasProxy = new LabelNode();
        LabelNode lHasPlayer = new LabelNode();
        LabelNode lCall = new LabelNode();
        wl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/joefoxe/hexerei/Hexerei", "proxy", "Lnet/joefoxe/hexerei/util/SidedProxy;"));
        wl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasProxy));
        wl.add(new InsnNode(Opcodes.RETURN));
        wl.add(lHasProxy);
        wl.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/client/renderer/SubmitNodeCollector",
            "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        wl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/joefoxe/hexerei/Hexerei", "proxy", "Lnet/joefoxe/hexerei/util/SidedProxy;"));
        wl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/joefoxe/hexerei/util/SidedProxy", "getPlayer", "()Lnet/minecraft/world/entity/player/Player;", true));
        wl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wl.add(new JumpInsnNode(Opcodes.IFNULL, lHasPlayer));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
        wl.add(new JumpInsnNode(Opcodes.IFNULL, lHasPlayer));
        // FluteData check
        wl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/joefoxe/hexerei/item/ModDataComponents", "FLUTE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        wl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/joefoxe/hexerei/item/data_components/FluteData", "EMPTY", "Lnet/joefoxe/hexerei/item/data_components/FluteData;"));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getOrDefault", "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
        wl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/joefoxe/hexerei/item/data_components/FluteData"));
        wl.add(new VarInsnNode(Opcodes.ASTORE, 4));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wl.add(new JumpInsnNode(Opcodes.IFNULL, lHasPlayer));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/joefoxe/hexerei/item/data_components/FluteData", "crowList", "()Ljava/util/List;", false));
        wl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        wl.add(new JumpInsnNode(Opcodes.IFEQ, lCall));
        wl.add(lHasPlayer);
        wl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/client/renderer/SubmitNodeCollector",
            "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/player/Player"
        }, 0, new Object[]{}));
        wl.add(new InsnNode(Opcodes.RETURN));
        wl.add(lCall);
        wl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "net/minecraft/client/renderer/SubmitNodeCollector",
            "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/player/Player",
            "net/joefoxe/hexerei/item/data_components/FluteData"
        }, 0, new Object[]{}));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$renderPerchImpl", desc, false));
        wl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);

        // Fix oalgo$PERCH_MAP: wait, remove ACC_FINAL so PUTSTATIC inside oalgo$borrowMap is 100% legal in JDK 25!
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("oalgo$PERCH_MAP")) {
                fn.access &= ~Opcodes.ACC_FINAL;
                fn.access |= Opcodes.ACC_VOLATILE;
            }
        }
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchHexereiUtil(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "getTileEntitiesAroundPosition",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Ljava/lang/Integer;)Ljava/util/List;");
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("java/util/List")
                    && mi.name.equals("contains")
                    && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                mn.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$neverContains",
                    "(Ljava/util/List;Ljava/lang/Object;)Z", false));
                hits++;
            }
        }
        if (hits == 0) throw new IllegalStateException("HexereiUtil.getTileEntitiesAroundPosition: List.contains not found");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$neverContains", "(Ljava/util/List;Ljava/lang/Object;)Z", null, null);
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchPageDrawing(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "tick", "()V");
        int copyHit = 0;
        int clearHit = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/ArrayList")) {
                AbstractInsnNode d = nextReal(ti);
                AbstractInsnNode n1 = d != null ? nextReal(d) : null;
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                // Case 1: new ArrayList(this.bookmarkHoverAmount) -> oalgo$reuseCopy(this.bookmarkHoverAmountOld, this.bookmarkHoverAmount)
                if (d != null && d.getOpcode() == Opcodes.DUP
                        && n1 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && n2 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("bookmarkHoverAmount")
                        && n3 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && mi.owner.equals("java/util/ArrayList") && mi.desc.equals("(Ljava/util/Collection;)V")) {
                    mn.instructions.remove(d);
                    mn.instructions.insertBefore(n1, new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.insertBefore(n1, new FieldInsnNode(Opcodes.GETFIELD, cn.name, "bookmarkHoverAmountOld", "Ljava/util/ArrayList;"));
                    mn.instructions.set(n3, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$reuseCopy",
                        "(Ljava/util/ArrayList;Ljava/util/ArrayList;)Ljava/util/ArrayList;", false));
                    mn.instructions.remove(ti);
                    copyHit++;
                    continue;
                }
                // Case 2: new ArrayList() followed by putfield bookmarkHovered
                if (d != null && d.getOpcode() == Opcodes.DUP
                        && n1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals("java/util/ArrayList") && mi.name.equals("<init>") && mi.desc.equals("()V")
                        && n2 instanceof FieldInsnNode pf && pf.getOpcode() == Opcodes.PUTFIELD && pf.name.equals("bookmarkHovered")) {
                    mn.instructions.remove(d);
                    mn.instructions.insertBefore(ti, new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.insertBefore(ti, new FieldInsnNode(Opcodes.GETFIELD, cn.name, "bookmarkHovered", "Ljava/util/ArrayList;"));
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$reuseClear",
                        "(Ljava/util/ArrayList;)Ljava/util/ArrayList;", false));
                    mn.instructions.remove(ti);
                    clearHit++;
                }
            }
        }
        if (copyHit == 0 || clearHit == 0) {
            throw new IllegalStateException("PageDrawing.tick: copyHit=" + copyHit + " clearHit=" + clearHit);
        }

        // oalgo$reuseCopy(ArrayList old, ArrayList src)
        MethodNode rc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$reuseCopy", "(Ljava/util/ArrayList;Ljava/util/ArrayList;)Ljava/util/ArrayList;", null, null);
        InsnList rcl = rc.instructions;
        LabelNode lNew = new LabelNode();
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rcl.add(new JumpInsnNode(Opcodes.IFNULL, lNew));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rcl.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNew));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rcl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rcl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "addAll", "(Ljava/util/Collection;)Z", false));
        rcl.add(new InsnNode(Opcodes.POP));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rcl.add(new InsnNode(Opcodes.ARETURN));
        rcl.add(lNew);
        rcl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/ArrayList", "java/util/ArrayList"}, 0, new Object[]{}));
        rcl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        rcl.add(new InsnNode(Opcodes.DUP));
        rcl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rcl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        rcl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rc);

        // oalgo$reuseClear(ArrayList cur)
        MethodNode cl = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$reuseClear", "(Ljava/util/ArrayList;)Ljava/util/ArrayList;", null, null);
        InsnList cll = cl.instructions;
        LabelNode lNew2 = new LabelNode();
        cll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cll.add(new JumpInsnNode(Opcodes.IFNULL, lNew2));
        cll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        cll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cll.add(new InsnNode(Opcodes.ARETURN));
        cll.add(lNew2);
        cll.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/ArrayList"}, 0, new Object[]{}));
        cll.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        cll.add(new InsnNode(Opcodes.DUP));
        cll.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        cll.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(cl);

        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    // ---- 4. Forbidden & Arcanus ----

    static byte[] patchRemoveWaterProcessor(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String infoCls = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo";
        String desc = "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;L" + infoCls + ";Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)L" + infoCls + ";";
        MethodNode orig = findMethod(cn, "processBlock", desc);
        int origAcc = orig.access;

        // Inside impl:
        //  (a) Find the neighbor `LevelReader.getBlockState(BlockPos)` (pc=283..286) and replace with section.getBlockState(x&15,y&15,z&15)
        //  (b) Find the existing skip label (target of the neighbor water check IFEQ -> iinc 14, 1; goto loop)
        //      and before the neighbor getChunk(II) guard with !oalgo$canReadChunk(levelReader, cx, cz) -> goto skipLabel!
        LabelNode skipLabel = null;
        int bsHits = 0;
        for (AbstractInsnNode insn : orig.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("net/minecraft/world/level/LevelReader")
                    && mi.name.equals("getBlockState")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;")) {
                orig.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 10));
                orig.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$getSectionBlockState",
                    "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/chunk/LevelChunkSection;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                bsHits++;
            }
            if (insn instanceof IincInsnNode iinc && iinc.var == 14 && iinc.incr == 1) {
                AbstractInsnNode p = insn.getPrevious();
                while (p != null && !(p instanceof LabelNode) && p instanceof LineNumberNode) p = p.getPrevious();
                if (p instanceof LabelNode ln) skipLabel = ln;
                else {
                    // Check even through FrameNode
                    p = insn.getPrevious();
                    while (p != null && (p instanceof LineNumberNode || p instanceof FrameNode)) p = p.getPrevious();
                    if (p instanceof LabelNode ln2) skipLabel = ln2;
                }
            }
        }
        if (bsHits == 0 || skipLabel == null) {
            throw new IllegalStateException("RemoveWaterProcessor: bsHits=" + bsHits + " skipLabel=" + skipLabel);
        }

        // Guard the SECOND getChunk(II) (inside neighbor loop) with if (!oalgo$canReadChunk(level, chunkPos.x(), chunkPos.z())) goto skipLabel
        int gcSeen = 0;
        int gcGuarded = 0;
        for (AbstractInsnNode insn : orig.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("net/minecraft/world/level/LevelReader")
                    && mi.name.equals("getChunk")
                    && mi.desc.equals("(II)Lnet/minecraft/world/level/chunk/ChunkAccess;")) {
                gcSeen++;
                if (gcSeen == 2) {
                    // Right before getChunk(II), stack is [LevelReader, cx, cz]; store/check via oalgo$canReadChunk(level, local7.x, local7.z)
                    // Simpler: walk back to `aload 1` before `aload 7`, insert check BEFORE `aload 1`!
                    AbstractInsnNode a1 = prevReal(mi);
                    while (a1 != null && !(a1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
                        a1 = prevReal(a1);
                    }
                    if (a1 != null) {
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "x", "()I", false));
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "z", "()I", false));
                        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canReadChunk", "(Lnet/minecraft/world/level/LevelReader;II)Z", false));
                        guard.add(new JumpInsnNode(Opcodes.IFEQ, skipLabel));
                        orig.instructions.insertBefore(a1, guard);
                        gcGuarded++;
                    }
                }
            }
        }
        if (gcGuarded == 0) throw new IllegalStateException("RemoveWaterProcessor: neighbor getChunk not guarded (gcSeen=" + gcSeen + ")");

        // Helper: oalgo$canReadChunk(LevelReader, int cx, int cz)
        MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$canReadChunk", "(Lnet/minecraft/world/level/LevelReader;II)Z", null, null);
        hlCleanCanReadChunk(hc, cn.name);
        cn.methods.add(hc);

        // Helper: oalgo$getSectionBlockState(LevelReader, BlockPos, LevelChunkSection)
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getSectionBlockState",
            "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/chunk/LevelChunkSection;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
        InsnList hsl = hs.instructions;
        LabelNode lFallback = new LabelNode();
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hsl.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hsl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        hsl.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        hsl.add(new InsnNode(Opcodes.IAND));
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hsl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        hsl.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        hsl.add(new InsnNode(Opcodes.IAND));
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hsl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        hsl.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        hsl.add(new InsnNode(Opcodes.IAND));
        hsl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunkSection", "getBlockState", "(III)Lnet/minecraft/world/level/block/state/BlockState;", false));
        hsl.add(new InsnNode(Opcodes.ARETURN));
        hsl.add(lFallback);
        hsl.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/chunk/LevelChunkSection"
        }, 0, new Object[]{}));
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hsl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hsl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
        hsl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hs);

        // Wrapper checking target chunk before delegating to oalgo$processBlockImpl
        renameToImpl(cn, "processBlock", desc, "oalgo$processBlockImpl", false);
        MethodNode w = new MethodNode(origAcc, "processBlock", desc, orig.signature, null);
        InsnList wl = w.instructions;
        LabelNode lRun = new LabelNode();
        wl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, infoCls, "pos", "()Lnet/minecraft/core/BlockPos;", false));
        wl.add(new VarInsnNode(Opcodes.ASTORE, 7));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        wl.add(new InsnNode(Opcodes.ICONST_4));
        wl.add(new InsnNode(Opcodes.ISHR));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 7));
        wl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        wl.add(new InsnNode(Opcodes.ICONST_4));
        wl.add(new InsnNode(Opcodes.ISHR));
        wl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canReadChunk", "(Lnet/minecraft/world/level/LevelReader;II)Z", false));
        wl.add(new JumpInsnNode(Opcodes.IFNE, lRun));
        wl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        wl.add(new InsnNode(Opcodes.ARETURN));
        wl.add(lRun);
        wl.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            cn.name, "net/minecraft/world/level/LevelReader", "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos", infoCls,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
            "net/minecraft/core/BlockPos"
        }, 0, new Object[]{}));
        for (int i = 0; i <= 6; i++) wl.add(new VarInsnNode(Opcodes.ALOAD, i));
        wl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$processBlockImpl", desc, false));
        wl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static LabelNode lRetFalse() { return new LabelNode(); }

    static void hlCleanCanReadChunk(MethodNode hc, String owner) {
        hc.instructions.clear();
        InsnList il = hc.instructions;
        LabelNode lHas = new LabelNode();
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lHas));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion", "getCenter", "()Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/world/level/LevelReader", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/level/ChunkPos"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lHas);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/level/LevelReader", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "hasChunk", "(II)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    static byte[] patchQuantumInjector(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "transferEssence", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)V");
        int epHits = 0;
        int suHits = 0;
        // Track sendBlockUpdated count: 1st (pc=50) is empty-transition (keep immediate!), 2nd & 3rd (pc=160,174) are active-transfer (throttle!)
        int suSeen = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("com/stal111/forbidden_arcanus/client/particle/EssencePath")
                    && mi.name.equals("create")) {
                // Before call, stack is [EssenceType, BlockPos, BlockPos, RandomSource]; push this.essencePath before?
                // Walk backwards to `aload 0` right before `aload 3`? Simpler: append `aload 0; getfield essencePath` AFTER args and pass as last param!
                mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.insertBefore(mi, new FieldInsnNode(Opcodes.GETFIELD, cn.name, "essencePath", "Lcom/stal111/forbidden_arcanus/client/particle/EssencePath;"));
                mn.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$reuseEssencePath",
                    "(Lcom/stal111/forbidden_arcanus/common/essence/EssenceType;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;Lcom/stal111/forbidden_arcanus/client/particle/EssencePath;)Lcom/stal111/forbidden_arcanus/client/particle/EssencePath;", false));
                epHits++;
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("net/minecraft/server/level/ServerLevel")
                    && mi.name.equals("sendBlockUpdated")) {
                suSeen++;
                if (suSeen >= 2) {
                    mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 0));
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$throttledSendBlockUpdated",
                        "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;IL" + cn.name + ";)V", false));
                    suHits++;
                }
            }
        }
        if (epHits == 0 || suHits == 0) {
            throw new IllegalStateException("QuantumInjector.transferEssence: epHits=" + epHits + " suHits=" + suHits);
        }

        // oalgo$reuseEssencePath
        MethodNode he = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$reuseEssencePath",
            "(Lcom/stal111/forbidden_arcanus/common/essence/EssenceType;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;Lcom/stal111/forbidden_arcanus/client/particle/EssencePath;)Lcom/stal111/forbidden_arcanus/client/particle/EssencePath;", null, null);
        InsnList el = he.instructions;
        LabelNode lCreate = new LabelNode();
        el.add(new VarInsnNode(Opcodes.ALOAD, 4));
        el.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        el.add(new VarInsnNode(Opcodes.ALOAD, 4));
        el.add(new InsnNode(Opcodes.ARETURN));
        el.add(lCreate);
        el.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "com/stal111/forbidden_arcanus/common/essence/EssenceType",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/util/RandomSource",
            "com/stal111/forbidden_arcanus/client/particle/EssencePath"
        }, 0, new Object[]{}));
        for (int i = 0; i < 4; i++) el.add(new VarInsnNode(Opcodes.ALOAD, i));
        el.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/stal111/forbidden_arcanus/client/particle/EssencePath", "create",
            "(Lcom/stal111/forbidden_arcanus/common/essence/EssenceType;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)Lcom/stal111/forbidden_arcanus/client/particle/EssencePath;", false));
        el.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(he);

        // oalgo$throttledSendBlockUpdated
        MethodNode hs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$throttledSendBlockUpdated",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;IL" + cn.name + ";)V", null, null);
        InsnList sl = hs.instructions;
        LabelNode lSend = new LabelNode();
        LabelNode lDone = new LabelNode();
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getGameTime", "()J", false));
        sl.add(new LdcInsnNode(5L));
        sl.add(new InsnNode(Opcodes.LREM));
        sl.add(new InsnNode(Opcodes.LCONST_0));
        sl.add(new InsnNode(Opcodes.LCMP));
        sl.add(new JumpInsnNode(Opcodes.IFEQ, lSend));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "jarBlockEntity", "Lcom/stal111/forbidden_arcanus/common/block/entity/EssenceStorageBlockEntity;"));
        sl.add(new JumpInsnNode(Opcodes.IFNULL, lSend));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        sl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "jarBlockEntity", "Lcom/stal111/forbidden_arcanus/common/block/entity/EssenceStorageBlockEntity;"));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/stal111/forbidden_arcanus/common/block/entity/EssenceStorageBlockEntity", "getEssenceStorage", "()Lcom/stal111/forbidden_arcanus/common/essence/storage/EssenceStorage;", false));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/stal111/forbidden_arcanus/common/essence/storage/EssenceStorage", "isEmpty", "()Z", false));
        sl.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        sl.add(lSend);
        sl.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER, cn.name
        }, 0, new Object[]{}));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        sl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "sendBlockUpdated",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;I)V", false));
        sl.add(lDone);
        sl.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/block/state/BlockState", Opcodes.INTEGER, cn.name
        }, 0, new Object[]{}));
        sl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hs);

        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchCollectBlood(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V";
        MethodNode orig = findMethod(cn, "tick", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "tick", desc, "oalgo$tickImpl", false);

        MethodNode w = new MethodNode(origAcc, "tick", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lRun = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRun));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getGameTime", "()J", false));
        il.add(new LdcInsnNode(5L));
        il.add(new InsnNode(Opcodes.LREM));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            cn.name, "net/minecraft/server/level/ServerLevel",
            "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$tickImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    // ---- 5. NaturesAura ----

    static byte[] buildEmptyAuraChunk() {
        String name = "de/ellpeck/naturesaura/api/aura/chunk/OalgoEmptyAuraChunk";
        String iface = "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk";
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V25;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = name;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(iface);

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "INSTANCE", "L" + name + ";", null, null));

        // <init>()V
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // <clinit>()V
        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new TypeInsnNode(Opcodes.NEW, name));
        cl.instructions.add(new InsnNode(Opcodes.DUP));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, name, "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, name, "INSTANCE", "L" + name + ";"));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);

        // getIfLoaded(Level, BlockPos) -> IAuraChunk
        MethodNode gl = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getIfLoaded",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)L" + iface + ";", null, null);
        InsnList gll = gl.instructions;
        LabelNode lEmpty = new LabelNode();
        gll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gll.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gll.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        gll.add(new InsnNode(Opcodes.ICONST_4));
        gll.add(new InsnNode(Opcodes.ISHR));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        gll.add(new InsnNode(Opcodes.ICONST_4));
        gll.add(new InsnNode(Opcodes.ISHR));
        gll.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "hasChunk", "(II)Z", true));
        gll.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getChunk", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/chunk/ChunkAccess;", false));
        gll.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gll.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/chunk/LevelChunk"));
        gll.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        gll.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gll.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/chunk/LevelChunk"));
        gll.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/ellpeck/naturesaura/api/NaturesAuraAPI", "AURA_CHUNK_ATTACHMENT", "Lnet/neoforged/neoforge/attachment/AttachmentType;"));
        gll.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getData", "(Lnet/neoforged/neoforge/attachment/AttachmentType;)Ljava/lang/Object;", false));
        gll.add(new TypeInsnNode(Opcodes.CHECKCAST, iface));
        gll.add(new InsnNode(Opcodes.ARETURN));
        gll.add(lEmpty);
        gll.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        gll.add(new FieldInsnNode(Opcodes.GETSTATIC, name, "INSTANCE", "L" + name + ";"));
        gll.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gl);

        // No-op IAuraChunk + ValueIOSerializable methods
        String[] intZeroDescs = {
            "drainAura:(Lnet/minecraft/core/BlockPos;IZZ)I",
            "drainAura:(Lnet/minecraft/core/BlockPos;I)I",
            "storeAura:(Lnet/minecraft/core/BlockPos;IZZ)I",
            "storeAura:(Lnet/minecraft/core/BlockPos;I)I",
            "getDrainSpot:(Lnet/minecraft/core/BlockPos;)I",
        };
        for (String spec : intZeroDescs) {
            int p = spec.indexOf(':');
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, spec.substring(0, p), spec.substring(p + 1), null, null);
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        MethodNode gad = new MethodNode(Opcodes.ACC_PUBLIC, "getActualDrainSpot",
            "(Lnet/minecraft/core/BlockPos;Z)Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot;", null, null);
        gad.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        gad.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gad);

        MethodNode gt = new MethodNode(Opcodes.ACC_PUBLIC, "getType", "()Lde/ellpeck/naturesaura/api/aura/type/IAuraType;", null, null);
        gt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/ellpeck/naturesaura/api/NaturesAuraAPI", "TYPE_OTHER", "Lde/ellpeck/naturesaura/api/aura/type/BasicAuraType;"));
        gt.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gt);

        String[] voidDescs = {
            "markDirty:()V",
            "serialize:(Lnet/minecraft/world/level/storage/ValueOutput;)V",
            "deserialize:(Lnet/minecraft/world/level/storage/ValueInput;)V",
        };
        for (String spec : voidDescs) {
            int p = spec.indexOf(':');
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, spec.substring(0, p), spec.substring(p + 1), null, null);
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return writeClass(cn, name);
    }

    static byte[] patchIAuraChunk(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode m = findMethod(cn, "getAuraChunk",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/api/aura/chunk/OalgoEmptyAuraChunk", "getIfLoaded",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchPacketAuraChunk(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/world/level/Level;)Z";
        MethodNode orig = findMethod(cn, "tryHandle", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "tryHandle", desc, "oalgo$tryHandleImpl", false);

        MethodNode w = new MethodNode(origAcc, "tryHandle", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lRun = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRun));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunkX", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunkZ", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "hasChunk", "(II)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRun));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/level/Level"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$tryHandleImpl", desc, false));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchNetherDecayEffect(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/level/chunk/LevelChunk;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk;Lnet/minecraft/core/BlockPos;Ljava/lang/Integer;Lde/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot;)V";
        MethodNode orig = findMethod(cn, "update", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "update", desc, "oalgo$updateImpl", false);

        MethodNode w = new MethodNode(origAcc, "update", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lRun = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRun));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
        il.add(new LdcInsnNode(10L));
        il.add(new InsnNode(Opcodes.LREM));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "net/minecraft/world/level/Level",
            "net/minecraft/world/level/chunk/LevelChunk",
            "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk",
            "net/minecraft/core/BlockPos", "java/lang/Integer",
            "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk$DrainSpot"
        }, 0, new Object[]{}));
        for (int i = 0; i <= 6; i++) il.add(new VarInsnNode(Opcodes.ALOAD, i));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$updateImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchItemPickaxe(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V";
        MethodNode orig = findMethod(cn, "inventoryTick", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "inventoryTick", desc, "oalgo$inventoryTickImpl", false);

        MethodNode w = new MethodNode(origAcc, "inventoryTick", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lRun = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/Entity", "tickCount", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack",
            "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/Entity",
            "net/minecraft/world/entity/EquipmentSlot"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack",
            "net/minecraft/server/level/ServerLevel", "net/minecraft/world/entity/Entity",
            "net/minecraft/world/entity/EquipmentSlot"
        }, 0, new Object[]{}));
        for (int i = 0; i <= 4; i++) il.add(new VarInsnNode(Opcodes.ALOAD, i));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$inventoryTickImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    // ---- 6. Occultism ----

    static byte[] patchGoldenSacrificialBowl(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "tick", "()V");
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("org/slf4j/Logger")
                    && mi.name.equals("warn")
                    && mi.desc.equals("(Ljava/lang/String;)V")) {
                mn.instructions.set(mi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, cn.name, "oalgo$warnThrottled",
                    "(Lorg/slf4j/Logger;Ljava/lang/String;)V", false));
                hits++;
            }
        }
        if (hits == 0) throw new IllegalStateException("GoldenSacrificialBowlBlockEntity.tick: Logger.warn not found");
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$lastWarnMs", "J", null, null));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$warnThrottled", "(Lorg/slf4j/Logger;Ljava/lang/String;)V", null, null);
        InsnList hl = h.instructions;
        LabelNode lSkip = new LabelNode();
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        hl.add(new VarInsnNode(Opcodes.LSTORE, 2));
        hl.add(new VarInsnNode(Opcodes.LLOAD, 2));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastWarnMs", "J"));
        hl.add(new InsnNode(Opcodes.LSUB));
        hl.add(new LdcInsnNode(10000L));
        hl.add(new InsnNode(Opcodes.LCMP));
        hl.add(new JumpInsnNode(Opcodes.IFLT, lSkip));
        hl.add(new VarInsnNode(Opcodes.LLOAD, 2));
        hl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastWarnMs", "J"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;)V", true));
        hl.add(lSkip);
        hl.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"org/slf4j/Logger", "java/lang/String", Opcodes.LONG}, 0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchTooltipHandler(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        String desc = "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V";
        MethodNode orig = findMethod(cn, "onAddInformation", desc);
        int origAcc = orig.access;
        renameToImpl(cn, "onAddInformation", desc, "oalgo$onAddInformationImpl", true);

        MethodNode w = new MethodNode(origAcc, "onAddInformation", desc, orig.signature, null);
        InsnList il = w.instructions;
        LabelNode lRun = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRun));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lRun);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$onAddInformationImpl", desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(w);
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    static byte[] patchClientPentacleManager(byte[] in) {
        ClassNode cn = readClass(in);
        if (hasField(cn, MARKER)) return null;
        MethodNode mn = findMethod(cn, "rebuild", "(Lnet/minecraft/core/BlockPos;)V");
        int hits = 0;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode li && li.cst instanceof Long lv && lv.longValue() == 20L) {
                li.cst = Long.valueOf(100L);
                hits++;
            }
        }
        if (hits == 0) throw new IllegalStateException("ClientPentacleManager.rebuild: 20L not found");
        addMarker(cn);
        return writeClass(cn, cn.name);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "patch"
        String jarName = args[1];
        Path inDir = Paths.get(args[2]);
        Path outDir = Paths.get(args[3]);
        Files.createDirectories(outDir);
        int patched = 0;
        Map<String, byte[]> outputs = new LinkedHashMap<>();

        if (jarName.equals("Malum-Suite-26.4.jar")) {
            putIf(outputs, "team/lodestar/lodestone/systems/model/obj/data/FallbackPair.class",
                patchFallbackPair(Files.readAllBytes(inDir.resolve("team/lodestar/lodestone/systems/model/obj/data/FallbackPair.class"))));
            putIf(outputs, "com/sammy/malum/common/worldgen/WorldgenHelper.class",
                patchWorldgenHelper(Files.readAllBytes(inDir.resolve("com/sammy/malum/common/worldgen/WorldgenHelper.class"))));
            putIf(outputs, "com/sammy/malum/common/data/attachment/WindTunnelData.class",
                patchWindTunnelData(Files.readAllBytes(inDir.resolve("com/sammy/malum/common/data/attachment/WindTunnelData.class"))));
        } else if (jarName.equals("eidolon_repraised-26.4.jar")) {
            putIf(outputs, "alexthw/eidolon_repraised/api/spells/SignSequence.class",
                patchSignSequence(Files.readAllBytes(inDir.resolve("alexthw/eidolon_repraised/api/spells/SignSequence.class"))));
            putIf(outputs, "alexthw/eidolon_repraised/api/spells/Spell.class",
                patchSpell(Files.readAllBytes(inDir.resolve("alexthw/eidolon_repraised/api/spells/Spell.class"))));
            putIf(outputs, "alexthw/eidolon_repraised/common/ritual/RepellingRitual.class",
                patchRepellingRitual(Files.readAllBytes(inDir.resolve("alexthw/eidolon_repraised/common/ritual/RepellingRitual.class"))));
        } else if (jarName.equals("hexerei-26.4.jar")) {
            putIf(outputs, "net/joefoxe/hexerei/world/processor/NatureCovenLegProcessor.class",
                patchNatureCovenLegProcessor(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/world/processor/NatureCovenLegProcessor.class"))));
            putIf(outputs, "net/joefoxe/hexerei/world/structure/structures/NatureCovenStructure.class",
                patchCovenStructure(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/world/structure/structures/NatureCovenStructure.class"))));
            putIf(outputs, "net/joefoxe/hexerei/world/structure/structures/DarkCovenStructure.class",
                patchCovenStructure(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/world/structure/structures/DarkCovenStructure.class"))));
            putIf(outputs, "net/joefoxe/hexerei/tileentity/CandleTile.class",
                patchCandleTile(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/tileentity/CandleTile.class"))));
            putIf(outputs, "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class",
                patchBookOfShadowsAltarTile(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class"))));
            putIf(outputs, "net/joefoxe/hexerei/client/renderer/CrowPerchRenderer.class",
                patchCrowPerchRenderer(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/client/renderer/CrowPerchRenderer.class"))));
            putIf(outputs, "net/joefoxe/hexerei/util/HexereiUtil.class",
                patchHexereiUtil(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/util/HexereiUtil.class"))));
            putIf(outputs, "net/joefoxe/hexerei/data/books/PageDrawing.class",
                patchPageDrawing(Files.readAllBytes(inDir.resolve("net/joefoxe/hexerei/data/books/PageDrawing.class"))));
        } else if (jarName.equals("ForbiddenArcanus-Suite-26.4.jar")) {
            putIf(outputs, "net/valhelsia/valhelsia_core/api/common/world/structure/processor/RemoveWaterProcessor.class",
                patchRemoveWaterProcessor(Files.readAllBytes(inDir.resolve("net/valhelsia/valhelsia_core/api/common/world/structure/processor/RemoveWaterProcessor.class"))));
            putIf(outputs, "com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity.class",
                patchQuantumInjector(Files.readAllBytes(inDir.resolve("com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity.class"))));
            putIf(outputs, "com/stal111/forbidden_arcanus/common/block/entity/forge/tick/CollectBloodTickEffect.class",
                patchCollectBlood(Files.readAllBytes(inDir.resolve("com/stal111/forbidden_arcanus/common/block/entity/forge/tick/CollectBloodTickEffect.class"))));
        } else if (jarName.equals("NaturesAura-Suite-26.4.jar")) {
            Path extra = inDir.resolve("de/ellpeck/naturesaura/api/aura/chunk/OalgoEmptyAuraChunk.class");
            if (!Files.exists(extra)) {
                outputs.put("de/ellpeck/naturesaura/api/aura/chunk/OalgoEmptyAuraChunk.class", buildEmptyAuraChunk());
            }
            putIf(outputs, "de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk.class",
                patchIAuraChunk(Files.readAllBytes(inDir.resolve("de/ellpeck/naturesaura/api/aura/chunk/IAuraChunk.class"))));
            putIf(outputs, "de/ellpeck/naturesaura/packet/PacketAuraChunk.class",
                patchPacketAuraChunk(Files.readAllBytes(inDir.resolve("de/ellpeck/naturesaura/packet/PacketAuraChunk.class"))));
            putIf(outputs, "de/ellpeck/naturesaura/chunk/effect/NetherDecayEffect.class",
                patchNetherDecayEffect(Files.readAllBytes(inDir.resolve("de/ellpeck/naturesaura/chunk/effect/NetherDecayEffect.class"))));
            putIf(outputs, "de/ellpeck/naturesaura/items/tools/ItemPickaxe.class",
                patchItemPickaxe(Files.readAllBytes(inDir.resolve("de/ellpeck/naturesaura/items/tools/ItemPickaxe.class"))));
        } else if (jarName.equals("Occultism-Suite-26.4.jar")) {
            putIf(outputs, "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
                patchGoldenSacrificialBowl(Files.readAllBytes(inDir.resolve("com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class"))));
            putIf(outputs, "com/klikli_dev/occultism/handlers/TooltipHandler.class",
                patchTooltipHandler(Files.readAllBytes(inDir.resolve("com/klikli_dev/occultism/handlers/TooltipHandler.class"))));
            putIf(outputs, "com/klikli_dev/occultism/client/misc/ClientPentacleManager.class",
                patchClientPentacleManager(Files.readAllBytes(inDir.resolve("com/klikli_dev/occultism/client/misc/ClientPentacleManager.class"))));
        }

        for (Map.Entry<String, byte[]> e : outputs.entrySet()) {
            Path dst = outDir.resolve(e.getKey());
            Files.createDirectories(dst.getParent());
            Files.write(dst, e.getValue());
            patched++;
        }
        System.out.println("ASM_OK jar=" + jarName + " mode=" + mode + " emitted=" + patched);
    }

    static void putIf(Map<String, byte[]> map, String key, byte[] val) {
        if (val != null) map.put(key, val);
    }
}
"""


def _class_has_marker(data: bytes) -> bool:
    return PATCH_MARKER_FIELD.encode("utf-8") in data


def jar_needs_class_patch(jar_path: Path) -> bool:
    name = jar_path.name
    targets = MARKER_CLASSES_BY_JAR.get(name, ())
    extras = EXTRA_CLASSES_BY_JAR.get(name, ())
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for ex in extras:
            if ex not in names:
                return True
        for cls in targets:
            if cls not in names:
                raise FileNotFoundError(f"Expected class {cls} missing in {jar_path}")
            if not _class_has_marker(zf.read(cls)):
                return True
    return False


def compile_java_patcher(tmp_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    asm_jars = find_asm_jars(asm_dir)
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    src = tmp_dir / "PatchOptOccultAura.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + res.stdout.decode("utf-8", "replace")
            + res.stderr.decode("utf-8", "replace")
        )
    return java, str(tmp_dir) + os.pathsep + asm_cp


def run_asm_for_jar(jar_path: Path, tmp_dir: Path, java_exe: str, cp: str) -> dict[str, bytes]:
    name = jar_path.name
    in_dir = tmp_dir / f"in_{name}"
    out_dir = tmp_dir / f"out_{name}"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls in MARKER_CLASSES_BY_JAR.get(name, ()) + EXTRA_CLASSES_BY_JAR.get(name, ()):
            if cls in names:
                dst = in_dir / cls
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(cls))

    res = subprocess.run(
        [java_exe, "-cp", cp, "PatchOptOccultAura", "patch", name, str(in_dir), str(out_dir)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"ASM patch failed for {name}:\n"
            + res.stdout.decode("utf-8", "replace")
            + res.stderr.decode("utf-8", "replace")
        )
    emitted: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        emitted[rel] = p.read_bytes()
    return emitted


def rewrite_jar_with_deletions(jar_path: Path, replacements: dict[str, bytes], deletions: set[str]) -> None:
    """Atomically rewrite jar applying replacements & deletions while preserving JiJ ZIP_STORED."""
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if fn in deletions or is_signature_entry(fn):
                        continue
                    if fn in written:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {fn}")
                    written.add(fn)
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for fn in sorted(replacements.keys()):
                    if fn in written or fn in deletions:
                        continue
                    data = replacements[fn]
                    out_info = zipfile.ZipInfo(fn, date_time=(2026, 1, 1, 0, 0, 0))
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                    written.add(fn)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")

        last_err: Exception | None = None
        for _ in range(10):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        assert last_err is not None
        raise last_err
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_targets(mods_dir: str | None, positional: list[str]) -> list[Path]:
    paths: list[Path] = []
    if mods_dir:
        d = Path(mods_dir)
        for j in TARGET_JARS:
            p = d / j
            if p.is_file():
                paths.append(p)
    for raw in positional:
        p = Path(raw)
        if p.is_dir():
            for j in TARGET_JARS:
                cand = p / j
                if cand.is_file() and cand not in paths:
                    paths.append(cand)
        elif p.is_file() and p.name in TARGET_JARS and p not in paths:
            paths.append(p)
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description="Slice 8 OW2 ASM + lossless asset optimization patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all present target jars are patched, 1 otherwise.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically to all present target jars.")
    parser.add_argument("--mods", default=None, help="Mods directory containing slice 8 JARs.")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory.")
    parser.add_argument("targets", nargs="*", help="Optional jar files or mods directories.")
    args = parser.parse_args()

    jars = resolve_targets(args.mods, args.targets)
    if not jars:
        print("NO_TARGET_JARS_FOUND", file=sys.stderr)
        return 2

    if args.check:
        unpatched = 0
        for jp in jars:
            rep, dels, notes = plan_asset_changes(jp)
            cls_need = jar_needs_class_patch(jp)
            if rep or dels or cls_need:
                unpatched += 1
                detail = list(notes)
                if cls_need:
                    detail.append("ASM classes unpatched")
                print(f"UNPATCHED {jp.name}: {', '.join(detail)}")
            else:
                print(f"PATCHED   {jp.name}")
        return 1 if unpatched else 0

    with tempfile.TemporaryDirectory(prefix="oalgo_s8_") as td:
        tmp_dir = Path(td)
        java_exe: str | None = None
        cp: str | None = None

        for jp in jars:
            rep, dels, notes = plan_asset_changes(jp)
            cls_need = jar_needs_class_patch(jp)
            if not rep and not dels and not cls_need:
                print(f"SKIP_ALREADY_PATCHED {jp.name} sha256={sha256_file(jp)}")
                continue
            if cls_need:
                if java_exe is None or cp is None:
                    java_exe, cp = compile_java_patcher(tmp_dir, args.asm_dir)
                emitted = run_asm_for_jar(jp, tmp_dir, java_exe, cp)
                rep.update(emitted)
                notes.append(f"ASM classes={len(emitted)}")
            before_sz = jp.stat().st_size
            rewrite_jar_with_deletions(jp, rep, dels)
            after_sz = jp.stat().st_size
            delta = after_sz - before_sz
            print(f"APPLIED {jp.name}: {before_sz} -> {after_sz} ({delta:+d} B) sha256={sha256_file(jp)} [{'; '.join(notes)}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
