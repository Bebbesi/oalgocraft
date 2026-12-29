#!/usr/bin/env python3
"""Deterministic, idempotent Wave-2 OPT-3 rapid-response patcher for Mod JARs A-M (MC 26.4 / Java 25).

Applies surgical, bytecode-verified P0/P1/P2 fixes across 26 A-M mod JARs covering
live QA regressions, silent world data loss, corrupt-NBT crashes, memory leaks,
concurrency races, dedicated-server client-class crashes, Mixin bugs, and broken
worldgen/loot/jigsaw datapacks:

  1. GeckoLib-Suite-26.4.jar
     - ItemArmorGeoLayer.lambda$submitRenderTask$1: deduplicate missing armor bone
       logs per (modelId, boneName) in bounded ConcurrentHashMap (2048 cap, zero
       steady-state allocation) and log at DEBUG (eliminates 50,640 ERRORs/12s).
  2. Abnormals-Suite-26.4.jar
     - FallenPineTreeFeature: replace shared mutable singleton instance fields
       logPositions/leafPositions with ThreadLocal cleared in place() try/finally.
     - atmospheric/worldgen/biome/hot_springs.json: move trees_old_growth_spruce_taiga
       immediately after trees_taiga (eliminates 31-node Overworld FeatureSorter cycle).
     - atmospheric/worldgen/template_pool/village/scrubland/town_centers.json:
       fix minecraft: -> atmospheric: zombie meeting_point_1 namespace.
  3. AlexsCaves-Suite-26.4.jar
     - ACWorldData: insert this.setDirty() in setDeepOneReputation,
       setPrimordialBossDefeatedOnce, and setFirstPrimordialBossDefeatTimestamp
       (fixes silent world data loss across restarts).
  4. AE2-Suite-26.4.jar
     - InfinityStorageManager.readNbt: guard 3x Optional.orElseThrow() per cell
       entry so one corrupt entry cannot wipe all Infinity Cells.
     - CrystalHarvestRecipes.datapackSync: guard event.getPlayer() != null.
     - WorkbenchUpgradeRecipeEvents & Lightning{Assembly,Simulation}RecipeService:
       store cached RecipeManager in WeakReference (plugs SP->MP retention leak).
     - BroadcastBandsField.writeToPacket: clamp string UTF length to 64 matching readUtf(64).
  5. Aether-Suite-26.4.jar
     - LargeAercloudChunk: synchronize postProcess & addAdditionalSaveData on this.
     - deep_aether/structure/sacred_lands/altar_camp.nbt: fix chest LootTable.
     - Nested ZIP_STORED cumulus_menus JiJ: deduplicate cumulus_menus.neoforge.mixins.json.
  6. AlmostReliable-Suite-26.4.jar
     - TagReloadHandler.run(): atomically check/capture/clear VANILLA_ITEM_TAGS,
       VANILLA_BLOCK_TAGS, and oalgo$rawItemTags under synchronized(LOCK).
  7. arphex-26.4.jar
     - ExtraProceduresSupport: hold oalgo$actLevel in WeakReference<ClientLevel>.
  8. Cataclysm-Suite-26.4.jar
     - cataclysm/structure/desert_occupied_village.nbt: fix village_desert_house LootTable.
  9. ClientQoL-Suite-26.4.jar
     - aeqc JeiUtil: mark jeiRuntime volatile and null-guard getHoveredStack() &
       lambda$getHoveredStack$0() (fixes live P1 NPE on early Ctrl+F while
       JEI-AsyncStart is still initializing).
     - aeqc BookmarkMissing.onClick(): null-guard JeiUtil.jeiRuntime at entry.
 10. Create-Suite-26.4.jar
     - CopycatBlockClient$WrappedBlockColor, CopycatClientColors$WrappedBlockColor,
       and CopycatClientColors$MultiWrappedBlockColor: return -1 (untinted) from
       color(BlockState) fallback instead of GrassColor (fixes grass-green copycat
       rendering under Vulkan/Bliss).
     - AtomicIcons: out-of-line render/submit bodies into AtomicIcons$OalgoClient,
       widen AtomicIcons$IconGeometry class/InnerClasses/<init>(III)V to public,
       and annotate render/submit @OnlyIn(Dist.CLIENT) matching AllIcons (fixes
       dedicated-server NoClassDefFoundError without client IllegalAccessError).
     - ServerWorldUtilsMixin: add @Pseudo for removed MC 26.4 VoiceChat class.
     - DataEventHandler: add @SubscribeEvent ServerStoppedEvent handler nulling registryAccess.
     - NutUI MenuActionPacket & DataPacket: bound C2S readInt counts [0, 4096] and cap init capacity.
     - create_easy_structures {schiene,weg}_freight_end.nbt: fix blank jigsaw pool "minecraft:".
     - Mirror legacy railways/structures/handcar/assembly.nbt -> railways/structure/.
 10. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar
     - DhClientLevel.isRendering(): null-guard this.clientside before dereferencing
       (fixes live shutdown/disconnect NPE).
     - BlockStateWrapper: mark 4 ignore/replacement ObjectOpenHashSet caches volatile
       and capture into a local variable in all 4 getters.
 11. Draconic-Suite-26.4.jar
     - BlockToStackHelper.getHarvester & TileGrinder.getFakePlayer: delegate directly
       to FakePlayerFactory.get(...) with static GameProfile (plugs full-server leak).
     - PlacedItem.SHAPE_CACHE: wrap with Int2ObjectMaps.synchronize(...).
 12. DungeonsAndTaverns-Suite-26.4.jar
     - Fix nonexistent witch_villa/bookshelf, pale_residence/decor_inside,
       stray_fort_walls jigsaw pools -> minecraft:empty and 3 illager_hideout loot typos.
 13. EnderIO-Suite-26.4.jar
     - MachineRecipeCaches, SlicerRecipeManager, SoulEngineBlockEntity:
       guard OnDatapackSyncEvent with if (event.getPlayer() != null) return.
     - ConduitBundleBlockEntity.loadAdditional: guard 3x Optional.orElseThrow().
     - ServerboundSet{Ghost,ItemFilter}SlotPacket: use ItemStack.OPTIONAL_STREAM_CODEC.
     - SoundHandler.stopSound: call SOUND_MAP.remove(pos) instead of put(pos, null).
 14. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar
     - ClientCache: synchronize static sNetworks accessors/mutators.
 15. ForbiddenArcanus-Suite-26.4.jar
     - Split server-safe bucket methods out of OalgoFaSlice03Helper into
       OalgoFaSlice03ServerHelper and retarget CapacityBucket & CapacityBucketItem
       (fixes dedicated-server NoClassDefFoundError on client ItemModel/BakingContext).
 16. FTB-Suite-26.4.jar
     - DetectorBlockEntity.loadAdditional: replace getString("Object").orElseThrow() with .orElse("").
     - QuestLink (64) & StructureTask (1024): bound writeUtf to match readUtf(N).
 17. goety-3.2.3.jar
     - JigsawPlacerWindShrineMixin: lower @Mixin priority 1100 -> 900.
     - goety/structure/ruined_monastery/rubbles_4.nbt: fix archaelogy -> archaeology typo.
 18. Iceberg-Suite-26.4.jar
     - EntityCollector.lambda$new$0 & CustomItemRenderer: clear entityCache and
       4 static preview entities on level unload.
 19. IronsSpellbooks-Suite-26.4.jar
     - AbstractDomainEntity.remove(RemovalReason): evict this from clashingWithMap
       (incl. peer lists) and ownerMap.
     - AzArmorRenderer.{renderPrepared,renderForBone}: null this.entity in try/finally.
 20. JEI-Suite-26.4.jar
     - JEResources.onCommandsRegister: guard registration on FMLEnvironment.getDist().isClient().
     - RegistryUtil (CHM + volatile REGISTRY_ACCESS + local capture),
       ClientCookingFuelRegistryProvider (volatile + local capture),
       ModHelper (CHM), SafeIngredientUtil (CHM.newKeySet), LimitedLogger (CHM),
       OalgoJeiAsyncStart.run() mode==2 abort check.
 21. LetsDo-Suite-26.4.jar
     - SetTextPacket.toNetwork: clamp writeUtf to 50 chars matching readUtf(50).
     - bloomingnature/structure/swamp_hut.nbt: fix village/village/tannery -> village/village_tannery.
 22. McJty-Suite-26.4.jar
     - Split PoseStack scratch helper out of OalgoXNetSlice9Helper into
       OalgoXNetSlice9ClientHelper and retarget CableWorldRenderer (fixes
       dedicated-server NoClassDefFoundError on PoseStack).
 23. Mekanism-Suite-26.4.jar
     - ExtraPacketHandler.lambda$new$0: no-op duplicate SyncAllSecurityData registration.
 24. Moogs-Suite-26.4.jar
     - StructurePoolMixin: retarget WrapOperation lambda$static$1 -> lambda$static$0.
     - Mirror legacy moogs_structures/structures/barn.nbt -> moogs_structures/structure/barn.nbt.
 25. mowziesmobs-26.4-1.8.2.jar
     - GeckoRenderPlayer.render: null currentPlayer and currentAnimatable alongside currentRootCollector.

Usage:
  python port/tools/patch_w2_opt3_am_hotfixes_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_w2_opt3_am_hotfixes_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "Abnormals-Suite-26.4.jar",
    "AE2-Suite-26.4.jar",
    "Aether-Suite-26.4.jar",
    "AlexsCaves-Suite-26.4.jar",
    "AlmostReliable-Suite-26.4.jar",
    "arphex-26.4.jar",
    "Cataclysm-Suite-26.4.jar",
    "ClientQoL-Suite-26.4.jar",
    "Create-Suite-26.4.jar",
    "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
    "Draconic-Suite-26.4.jar",
    "DungeonsAndTaverns-Suite-26.4.jar",
    "EnderIO-Suite-26.4.jar",
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar",
    "ForbiddenArcanus-Suite-26.4.jar",
    "FTB-Suite-26.4.jar",
    "GeckoLib-Suite-26.4.jar",
    "goety-3.2.3.jar",
    "Iceberg-Suite-26.4.jar",
    "IronsSpellbooks-Suite-26.4.jar",
    "JEI-Suite-26.4.jar",
    "LetsDo-Suite-26.4.jar",
    "McJty-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "Moogs-Suite-26.4.jar",
    "mowziesmobs-26.4-1.8.2.jar",
)

# ---------------------------------------------------------------------------
# Spec-compliant Minecraft binary NBT string-value patcher (TAG_String = 8)
# ---------------------------------------------------------------------------

def _nbt_read_str(buf: memoryview, pos: int) -> tuple[str, int]:
    (n,) = struct.unpack_from(">H", buf, pos)
    pos += 2
    s = bytes(buf[pos:pos + n]).decode("utf-8")
    return s, pos + n


def _nbt_write_str(out: bytearray, s: str) -> None:
    b = s.encode("utf-8")
    out.extend(struct.pack(">H", len(b)))
    out.extend(b)


def _nbt_patch_payload(tag_type: int, buf: memoryview, pos: int, out: bytearray, replacements: dict[str, str], count: list[int]) -> int:
    if tag_type == 1:  # Byte
        out.extend(buf[pos:pos + 1]); return pos + 1
    if tag_type == 2:  # Short
        out.extend(buf[pos:pos + 2]); return pos + 2
    if tag_type == 3:  # Int
        out.extend(buf[pos:pos + 4]); return pos + 4
    if tag_type == 4:  # Long
        out.extend(buf[pos:pos + 8]); return pos + 8
    if tag_type == 5:  # Float
        out.extend(buf[pos:pos + 4]); return pos + 4
    if tag_type == 6:  # Double
        out.extend(buf[pos:pos + 8]); return pos + 8
    if tag_type == 7:  # Byte_Array
        (n,) = struct.unpack_from(">i", buf, pos)
        end = pos + 4 + n
        out.extend(buf[pos:end]); return end
    if tag_type == 8:  # String
        s, pos = _nbt_read_str(buf, pos)
        repl = replacements.get(s)
        if repl is not None:
            s = repl
            count[0] += 1
        _nbt_write_str(out, s)
        return pos
    if tag_type == 9:  # List
        elem_type = buf[pos]
        (n,) = struct.unpack_from(">i", buf, pos + 1)
        out.extend(buf[pos:pos + 5])
        pos += 5
        for _ in range(n):
            pos = _nbt_patch_payload(elem_type, buf, pos, out, replacements, count)
        return pos
    if tag_type == 10:  # Compound
        while True:
            t = buf[pos]
            pos += 1
            out.append(t)
            if t == 0:
                return pos
            name, pos = _nbt_read_str(buf, pos)
            _nbt_write_str(out, name)
            pos = _nbt_patch_payload(t, buf, pos, out, replacements, count)
    if tag_type == 11:  # Int_Array
        (n,) = struct.unpack_from(">i", buf, pos)
        end = pos + 4 + 4 * n
        out.extend(buf[pos:end]); return end
    if tag_type == 12:  # Long_Array
        (n,) = struct.unpack_from(">i", buf, pos)
        end = pos + 4 + 8 * n
        out.extend(buf[pos:end]); return end
    raise ValueError(f"Unknown NBT tag type {tag_type} at offset {pos}")


def patch_gzip_nbt_strings(raw_gz: bytes, replacements: dict[str, str]) -> tuple[bytes, int]:
    """Return (patched_gzip_bytes, num_replaced). Preserves raw bytes if count == 0."""
    is_gz = len(raw_gz) >= 2 and raw_gz[0] == 0x1F and raw_gz[1] == 0x8B
    raw = gzip.decompress(raw_gz) if is_gz else raw_gz
    if not any(k.encode("utf-8") in raw for k in replacements):
        return raw_gz, 0
    mv = memoryview(raw)
    out = bytearray()
    count = [0]
    root_type = mv[0]
    if root_type != 10:
        raise ValueError(f"Expected root TAG_Compound (10), got {root_type}")
    out.append(10)
    root_name, pos = _nbt_read_str(mv, 1)
    _nbt_write_str(out, root_name)
    pos = _nbt_patch_payload(10, mv, pos, out, replacements, count)
    if pos != len(raw):
        raise ValueError(f"Trailing NBT bytes: {pos} != {len(raw)}")
    if count[0] == 0:
        return raw_gz, 0
    if not is_gz:
        return bytes(out), count[0]
    bio = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=bio, mtime=0) as gz:
        gz.write(out)
    return bio.getvalue(), count[0]


# ---------------------------------------------------------------------------
# Pure-Python resource / JSON / NBT / nested-JiJ patcher
# ---------------------------------------------------------------------------

def patch_resources(jar_path: Path, apply_mode: bool) -> tuple[bool, int]:
    """Check or apply JSON/NBT/mirror/JiJ resource fixes for jar_path.

    Returns (pending_or_changed, num_items).
    """
    name = jar_path.name
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        if name == "Abnormals-Suite-26.4.jar":
            hs_entry = "data/atmospheric/worldgen/biome/hot_springs.json"
            if hs_entry in names:
                raw = zf.read(hs_entry).decode("utf-8")
                obj = json.loads(raw)
                step9 = obj.get("features", [])[9]
                taiga = "minecraft:trees_taiga"
                og = "minecraft:trees_old_growth_spruce_taiga"
                if taiga in step9 and og in step9:
                    if step9.index(og) != step9.index(taiga) + 1:
                        step9.remove(og)
                        step9.insert(step9.index(taiga) + 1, og)
                        replacements[hs_entry] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
            tc_entry = "data/atmospheric/worldgen/template_pool/village/scrubland/town_centers.json"
            if tc_entry in names:
                raw = zf.read(tc_entry).decode("utf-8")
                old = "minecraft:village/scrubland/zombie/town_centers/scrubland_meeting_point_1"
                new = "atmospheric:village/scrubland/zombie/town_centers/scrubland_meeting_point_1"
                if old in raw:
                    replacements[tc_entry] = raw.replace(old, new).encode("utf-8")

        elif name == "Aether-Suite-26.4.jar":
            nbt_entry = "data/deep_aether/structure/sacred_lands/altar_camp.nbt"
            if nbt_entry in names:
                patched, cnt = patch_gzip_nbt_strings(
                    zf.read(nbt_entry),
                    {"minecraft:chests/altar_camp": "deep_aether:chests/dungeon/altar_camp"},
                )
                if cnt > 0:
                    replacements[nbt_entry] = patched
            jij_entry = "META-INF/jarjar/cumulus_menus-26.4-2.0.15-neoforge.jar"
            if jij_entry in names:
                jij_bytes = zf.read(jij_entry)
                with zipfile.ZipFile(io.BytesIO(jij_bytes), "r") as jzin:
                    mf_name = "cumulus_menus.neoforge.mixins.json"
                    if mf_name in jzin.namelist():
                        cfg = json.loads(jzin.read(mf_name).decode("utf-8"))
                        if cfg.get("client"):
                            cfg["client"] = []
                            new_cfg = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
                            jbio = io.BytesIO()
                            with zipfile.ZipFile(jbio, "w") as jzout:
                                for ji in jzin.infolist():
                                    if is_signature_entry(ji.filename):
                                        continue
                                    jdata = new_cfg if ji.filename == mf_name else jzin.read(ji.filename)
                                    write_zip_entry(jzout, ji, jdata)
                            replacements[jij_entry] = jbio.getvalue()

        elif name == "Cataclysm-Suite-26.4.jar":
            nbt_entry = "data/cataclysm/structure/desert_occupied_village.nbt"
            if nbt_entry in names:
                patched, cnt = patch_gzip_nbt_strings(
                    zf.read(nbt_entry),
                    {"minecraft:chests/village_desert_house": "minecraft:chests/village/village_desert_house"},
                )
                if cnt > 0:
                    replacements[nbt_entry] = patched

        elif name == "Create-Suite-26.4.jar":
            for nbt_entry in (
                "data/create_easy_structures/structure/schiene_freight_end.nbt",
                "data/create_easy_structures/structure/weg_freight_end.nbt",
            ):
                if nbt_entry in names:
                    patched, cnt = patch_gzip_nbt_strings(zf.read(nbt_entry), {"minecraft:": "minecraft:empty"})
                    if cnt > 0:
                        replacements[nbt_entry] = patched
            src_handcar = "data/railways/structures/handcar/assembly.nbt"
            dst_handcar = "data/railways/structure/handcar/assembly.nbt"
            if src_handcar in names and dst_handcar not in names:
                additions[dst_handcar] = zf.read(src_handcar)

        elif name == "DungeonsAndTaverns-Suite-26.4.jar":
            dnt_map = {
                "nova_structures:witch_villa/bookshelf": "minecraft:empty",
                "nova_structures:pale_residence/decor_inside": "minecraft:empty",
                "nova_structures:stray_fort_walls": "minecraft:empty",
                "nova_structures:chests/illager_hideout_lesser_meat": "nova_structures:chests/illager_hideout_meat",
                "nova_structures:chests/illager_hideout_raw_trash": "nova_structures:chests/illager_hideout_trash",
                "nova_structures:chests/illager_hideout_raw_weaponry": "nova_structures:chests/illager_hideout_weaponry",
            }
            for entry in sorted(names):
                if not entry.endswith(".nbt"):
                    continue
                if not entry.startswith("data/nova_structures/structure/"):
                    continue
                if not any(k in entry for k in ("witch_villa/", "pale_residence/", "stray_fort/", "illager_hideout/")):
                    continue
                patched, cnt = patch_gzip_nbt_strings(zf.read(entry), dnt_map)
                if cnt > 0:
                    replacements[entry] = patched

        elif name == "goety-3.2.3.jar":
            nbt_entry = "data/goety/structure/ruined_monastery/rubbles_4.nbt"
            if nbt_entry in names:
                patched, cnt = patch_gzip_nbt_strings(
                    zf.read(nbt_entry),
                    {"goety:archaelogy/ruined_monastery": "goety:archaeology/ruined_monastery"},
                )
                if cnt > 0:
                    replacements[nbt_entry] = patched

        elif name == "LetsDo-Suite-26.4.jar":
            nbt_entry = "data/bloomingnature/structure/swamp_hut.nbt"
            if nbt_entry in names:
                patched, cnt = patch_gzip_nbt_strings(
                    zf.read(nbt_entry),
                    {"minecraft:chests/village/village/tannery": "minecraft:chests/village/village_tannery"},
                )
                if cnt > 0:
                    replacements[nbt_entry] = patched

        elif name == "Moogs-Suite-26.4.jar":
            src_barn = "data/moogs_structures/structures/barn.nbt"
            dst_barn = "data/moogs_structures/structure/barn.nbt"
            if src_barn in names and dst_barn not in names:
                additions[dst_barn] = zf.read(src_barn)

    total = len(replacements) + len(additions)
    if total == 0:
        return False, 0
    if not apply_mode:
        return True, total

    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_res_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                fn_low = info.filename.lower()
                if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type
                write_zip_entry(zout, out_info, data)
            for add_name, add_bytes in sorted(additions.items()):
                ai = zipfile.ZipInfo(add_name, date_time=(2026, 1, 1, 0, 0, 0))
                ai.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ai, add_bytes, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return True, total


# ---------------------------------------------------------------------------
# OW2 ASM 9.x Java Transformer (ClassWriter.COMPUTE_MAXS ONLY + CheckClassAdapter)
# ---------------------------------------------------------------------------

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchW2Opt3 {
    static final String MARKER = "oalgo$w2Opt3Patched";

    static boolean hasMarker(ClassNode cn) {
        if (cn.fields == null) return false;
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasMarker(cn)) {
            int vis = ((cn.access & Opcodes.ACC_INTERFACE) != 0) ? Opcodes.ACC_PUBLIC : Opcodes.ACC_PRIVATE;
            cn.fields.add(new FieldNode(
                vis | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, 1
            ));
        }
    }

    static void addOnlyInClient(MethodNode m) {
        String desc = "Lnet/neoforged/api/distmarker/OnlyIn;";
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if (desc.equals(an.desc)) return;
            }
        } else {
            m.visibleAnnotations = new ArrayList<>();
        }
        AnnotationNode an = new AnnotationNode(desc);
        an.visitEnum("value", "Lnet/neoforged/api/distmarker/Dist;", "CLIENT");
        m.visibleAnnotations.add(an);
    }

    static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static MethodNode getOrCreateClinit(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        }
        return cl;
    }

    static void insertBeforeAllReturns(MethodNode mn, InsnList snippet) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) rets.add(n);
        }
        for (AbstractInsnNode r : rets) {
            mn.instructions.insertBefore(r, cloneInsnList(snippet));
        }
    }

    static InsnList cloneInsnList(InsnList src) {
        Map<LabelNode, LabelNode> labels = new HashMap<>();
        for (AbstractInsnNode n = src.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode l) labels.put(l, new LabelNode());
        }
        InsnList out = new InsnList();
        for (AbstractInsnNode n = src.getFirst(); n != null; n = n.getNext()) {
            out.add(n.clone(labels));
        }
        return out;
    }

    static void verifyClassBytes(byte[] bytes, String entryName) {
        // 1. Binary duplicate (name, desc) check (catches #6308)
        ClassNode checkCn = new ClassNode();
        ClassReader cr = new ClassReader(bytes);
        if ((cr.readUnsignedShort(6)) > 69) {
            throw new IllegalStateException("Major version > 69 in " + entryName);
        }
        cr.accept(checkCn, 0);
        Set<String> fKeys = new HashSet<>();
        boolean isIface = (checkCn.access & Opcodes.ACC_INTERFACE) != 0;
        for (FieldNode f : checkCn.fields) {
            if (!fKeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc + " in " + entryName);
            }
            if (isIface) {
                int req = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL;
                int allowed = req | Opcodes.ACC_SYNTHETIC;
                if ((f.access & req) != req || (f.access & ~allowed) != 0) {
                    throw new IllegalStateException("Illegal interface field modifiers 0x" + Integer.toHexString(f.access) + " on " + f.name + " in " + entryName);
                }
            }
        }
        Set<String> mKeys = new HashSet<>();
        for (MethodNode m : checkCn.methods) {
            if (!mKeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + m.name + m.desc + " in " + entryName);
            }
        }
        // 2. CheckClassAdapter + BasicVerifier
        ClassReader cr2 = new ClassReader(bytes);
        ClassWriter cwNull = new ClassWriter(0);
        cr2.accept(new CheckClassAdapter(cwNull, true), 0);
        for (MethodNode m : checkCn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(checkCn.name, m);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + entryName + "#" + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 1. GeckoLib-Suite: ItemArmorGeoLayer (#217 - 50,640 ERRORs/12s -> 0)
    // -------------------------------------------------------------------------
    static boolean patchGeckoItemArmorGeoLayer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "lambda$submitRenderTask$1",
            "(Lcom/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData;Lcom/geckolib/renderer/base/RenderPassInfo;)V"
        );
        if (mn == null) return false;

        if (!hasField(cn, "oalgo$missingBoneLog")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$missingBoneLog",
                "Ljava/util/concurrent/ConcurrentHashMap;",
                null, null
            ));
            MethodNode cl = getOrCreateClinit(cn);
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$missingBoneLog", "Ljava/util/concurrent/ConcurrentHashMap;"));
            insertBeforeAllReturns(cl, init);
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lCheckNullSet = new LabelNode();
        LabelNode lHaveSet = new LabelNode();
        LabelNode lUseFresh = new LabelNode();

        // String bone = data.boneName; (slot 2)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData", "boneName", "Ljava/lang/String;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // Identifier modelId = passInfo.model().properties().resourcePath(); (slot 3)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/base/RenderPassInfo", "model", "()Lcom/geckolib/cache/model/BakedGeoModel;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/cache/model/BakedGeoModel", "properties", "()Lcom/geckolib/cache/model/ModelProperties;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/cache/model/ModelProperties", "resourcePath", "()Lnet/minecraft/resources/Identifier;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // if (bone == null || modelId == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Set set = (Set) oalgo$missingBoneLog.get(modelId); (slot 4)
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$missingBoneLog", "Ljava/util/concurrent/ConcurrentHashMap;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (set != null) { if (set.contains(bone)) return; goto lHaveSet; }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lCheckNullSet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lHaveSet));

        // lCheckNullSet: if (map.size() >= 2048) return;
        ins.add(lCheckNullSet);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData",
            "com/geckolib/renderer/base/RenderPassInfo",
            "java/lang/String",
            "net/minecraft/resources/Identifier",
            "java/util/Set"
        }, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$missingBoneLog", "Ljava/util/concurrent/ConcurrentHashMap;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        // Set fresh = ConcurrentHashMap.newKeySet(); (slot 5)
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap", "newKeySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$missingBoneLog", "Ljava/util/concurrent/ConcurrentHashMap;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveSet));
        ins.add(lUseFresh);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // lHaveSet: if (set.add(bone)) LOGGER.debug(...)
        ins.add(lHaveSet);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData",
            "com/geckolib/renderer/base/RenderPassInfo",
            "java/lang/String",
            "net/minecraft/resources/Identifier",
            "java/util/Set"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/geckolib/GeckoLibConstants", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        ins.add(new LdcInsnNode("Unable to find bone {} for ItemArmorGeoLayer in model `{}`, skipping"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "debug", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));

        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData",
            "com/geckolib/renderer/base/RenderPassInfo"
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Abnormals-Suite: FallenPineTreeFeature (#241/#245 P0 ThreadLocal)
    // -------------------------------------------------------------------------
    static boolean patchFallenPineTreeFeature(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode place = findMethod(
            cn,
            "place",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;)Z"
        );
        if (place == null) return false;

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$tlLogs", "Ljava/lang/ThreadLocal;", null, null
        ));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$tlLeaves", "Ljava/lang/ThreadLocal;", null, null
        ));
        MethodNode cl = getOrCreateClinit(cn);
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        tlInit.add(new InsnNode(Opcodes.DUP));
        tlInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$tlLogs", "Ljava/lang/ThreadLocal;"));
        tlInit.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        tlInit.add(new InsnNode(Opcodes.DUP));
        tlInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$tlLeaves", "Ljava/lang/ThreadLocal;"));
        insertBeforeAllReturns(cl, tlInit);

        // Rewrite all GETFIELD/PUTFIELD of logPositions & leafPositions in existing methods
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.name.equals("<init>")) continue;
            List<FieldInsnNode> hits = new ArrayList<>();
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(cn.name)
                    && (fi.name.equals("logPositions") || fi.name.equals("leafPositions"))) {
                    hits.add(fi);
                }
            }
            for (FieldInsnNode fi : hits) {
                InsnList repl = new InsnList();
                if (fi.getOpcode() == Opcodes.GETFIELD) {
                    repl.add(new InsnNode(Opcodes.POP));
                    if (fi.name.equals("logPositions")) {
                        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getLogs", "()Ljava/util/HashMap;", false));
                    } else {
                        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getLeaves", "()Ljava/util/Set;", false));
                    }
                } else if (fi.getOpcode() == Opcodes.PUTFIELD) {
                    repl.add(new InsnNode(Opcodes.SWAP));
                    repl.add(new InsnNode(Opcodes.POP));
                    if (fi.name.equals("logPositions")) {
                        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$setLogs", "(Ljava/util/HashMap;)V", false));
                    } else {
                        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$setLeaves", "(Ljava/util/Set;)V", false));
                    }
                } else {
                    continue;
                }
                m.instructions.insertBefore(fi, repl);
                m.instructions.remove(fi);
            }
        }

        // Rename place -> oalgo$placeBody and create try/finally wrapper
        place.name = "oalgo$placeBody";
        place.access = Opcodes.ACC_PRIVATE;

        MethodNode wrapper = new MethodNode(
            Opcodes.ACC_PUBLIC,
            "place",
            place.desc,
            null, null
        );
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        wrapper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        InsnList wi = wrapper.instructions;
        wi.add(lTryStart);
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$placeBody", place.desc, false));
        wi.add(new VarInsnNode(Opcodes.ISTORE, 5));
        wi.add(lTryEnd);
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clearTL", "()V", false));
        wi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        wi.add(new InsnNode(Opcodes.IRETURN));
        wi.add(lCatch);
        wi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name,
            "net/minecraft/world/level/WorldGenLevel",
            "net/minecraft/world/level/chunk/ChunkGenerator",
            "net/minecraft/util/RandomSource",
            "net/minecraft/core/BlockPos"
        }, 1, new Object[]{"java/lang/Throwable"}));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clearTL", "()V", false));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        wi.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(wrapper);

        // Helpers: oalgo$setLogs, oalgo$getLogs, oalgo$setLeaves, oalgo$getLeaves, oalgo$clearTL
        MethodNode setLogs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$setLogs", "(Ljava/util/HashMap;)V", null, null);
        setLogs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLogs", "Ljava/lang/ThreadLocal;"));
        setLogs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setLogs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        setLogs.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(setLogs);

        MethodNode getLogs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getLogs", "()Ljava/util/HashMap;", null, null);
        LabelNode lLogsOk = new LabelNode();
        getLogs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLogs", "Ljava/lang/ThreadLocal;"));
        getLogs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        getLogs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/HashMap"));
        getLogs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        getLogs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getLogs.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lLogsOk));
        getLogs.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        getLogs.instructions.add(new InsnNode(Opcodes.DUP));
        getLogs.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        getLogs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        getLogs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLogs", "Ljava/lang/ThreadLocal;"));
        getLogs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getLogs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        getLogs.instructions.add(lLogsOk);
        getLogs.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/HashMap"}, 0, new Object[]{}));
        getLogs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getLogs.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getLogs);

        MethodNode setLeaves = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$setLeaves", "(Ljava/util/Set;)V", null, null);
        setLeaves.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLeaves", "Ljava/lang/ThreadLocal;"));
        setLeaves.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setLeaves.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        setLeaves.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(setLeaves);

        MethodNode getLeaves = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$getLeaves", "()Ljava/util/Set;", null, null);
        LabelNode lLeavesOk = new LabelNode();
        getLeaves.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLeaves", "Ljava/lang/ThreadLocal;"));
        getLeaves.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        getLeaves.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        getLeaves.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        getLeaves.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getLeaves.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lLeavesOk));
        getLeaves.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        getLeaves.instructions.add(new InsnNode(Opcodes.DUP));
        getLeaves.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        getLeaves.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        getLeaves.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLeaves", "Ljava/lang/ThreadLocal;"));
        getLeaves.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getLeaves.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        getLeaves.instructions.add(lLeavesOk);
        getLeaves.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Set"}, 0, new Object[]{}));
        getLeaves.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getLeaves.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getLeaves);

        MethodNode clearTl = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$clearTL", "()V", null, null);
        clearTl.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLogs", "Ljava/lang/ThreadLocal;"));
        clearTl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        clearTl.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$tlLeaves", "Ljava/lang/ThreadLocal;"));
        clearTl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        clearTl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clearTl);

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. AlexsCaves: ACWorldData (#228 P0 silent world data loss)
    // -------------------------------------------------------------------------
    static boolean patchACWorldData(ClassNode cn) {
        if (hasMarker(cn)) return false;
        String[][] targets = {
            {"setDeepOneReputation", "(Ljava/util/UUID;I)V"},
            {"setPrimordialBossDefeatedOnce", "(Z)V"},
            {"setFirstPrimordialBossDefeatTimestamp", "(J)V"},
        };
        int patched = 0;
        for (String[] t : targets) {
            MethodNode mn = findMethod(cn, t[0], t[1]);
            if (mn == null) continue;
            InsnList dirty = new InsnList();
            dirty.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dirty.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setDirty", "()V", false));
            insertBeforeAllReturns(mn, dirty);
            patched++;
        }
        if (patched == 0) return false;
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. AE2-Suite: InfinityStorageManager, CrystalHarvestRecipes,
    //    WorkbenchUpgradeRecipeEvents, Lightning*RecipeService, BroadcastBandsField
    // -------------------------------------------------------------------------
    static boolean patchInfinityStorageManager(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "readNbt",
            "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)Lcom/extendedae_plus/util/storage/InfinityStorageManager;"
        );
        if (mn == null) return false;

        // Locate ListTag.getCompound(I) -> ... -> Object2ObjectMap.put(...) POP inside loop
        AbstractInsnNode startNode = null;
        AbstractInsnNode endPop = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (startNode == null && n instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 3) {
                AbstractInsnNode n2 = v1.getNext();
                AbstractInsnNode n3 = n2 != null ? n2.getNext() : null;
                if (n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 5
                    && n3 instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/nbt/ListTag") && mi.name.equals("getCompound")) {
                    startNode = v1;
                }
            } else if (startNode != null && n instanceof MethodInsnNode mi
                && mi.owner.equals("it/unimi/dsi/fastutil/objects/Object2ObjectMap") && mi.name.equals("put")) {
                AbstractInsnNode nxt = mi.getNext();
                if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                    endPop = nxt;
                    break;
                }
            }
        }
        if (startNode == null || endPop == null) return false;

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ILOAD, 5));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$loadCellEntry",
            "(Lit/unimi/dsi/fastutil/objects/Object2ObjectMap;Lnet/minecraft/nbt/ListTag;ILnet/minecraft/core/HolderLookup$Provider;)V",
            false
        ));
        mn.instructions.insertBefore(startNode, call);
        AbstractInsnNode cur = startNode;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == endPop) break;
            cur = nxt;
        }

        // Helper: safe load with isEmpty checks
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$loadCellEntry",
            "(Lit/unimi/dsi/fastutil/objects/Object2ObjectMap;Lnet/minecraft/nbt/ListTag;ILnet/minecraft/core/HolderLookup$Provider;)V",
            null, null
        );
        LabelNode lRet = new LabelNode();
        InsnList hi = h.instructions;
        // CompoundTag entry = (CompoundTag) list.getCompound(idx).orElse(null); (slot 4)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "getCompound", "(I)Ljava/util/Optional;", false));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // UUID uuid = (UUID) entry.read("infinity_cell_uuid", UUIDUtil.CODEC).orElse(null); (slot 5)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new LdcInsnNode("infinity_cell_uuid"));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/UUIDUtil", "CODEC", "Lcom/mojang/serialization/Codec;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", false));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/UUID"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // CompoundTag data = (CompoundTag) entry.getCompound("infinity_cell_data").orElse(null); (slot 6)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new LdcInsnNode("infinity_cell_data"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getCompound", "(Ljava/lang/String;)Ljava/util/Optional;", false));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // map.put(uuid, InfinityDataStorage.loadFromNBT(data, provider));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "com/extendedae_plus/util/storage/InfinityDataStorage", "loadFromNBT",
            "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)Lcom/extendedae_plus/util/storage/InfinityDataStorage;",
            false
        ));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/Object2ObjectMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(lRet);
        hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "it/unimi/dsi/fastutil/objects/Object2ObjectMap",
            "net/minecraft/nbt/ListTag",
            Opcodes.INTEGER,
            "net/minecraft/core/HolderLookup$Provider"
        }, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        addMarker(cn);
        return true;
    }

    static boolean patchGuardDatapackSync(ClassNode cn, String methodName) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, methodName, "(Lnet/neoforged/neoforge/event/OnDatapackSyncEvent;)V");
        if (mn == null || (mn.access & Opcodes.ACC_STATIC) == 0) return false;
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/OnDatapackSyncEvent", "getPlayer", "()Lnet/minecraft/server/level/ServerPlayer;", false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/neoforged/neoforge/event/OnDatapackSyncEvent"}, 0, new Object[]{}));
        mn.instructions.insert(guard);
        addMarker(cn);
        return true;
    }

    static boolean patchWeakStaticField(ClassNode cn, String oldField, String fieldDesc, String refField) {
        if (hasMarker(cn)) return false;
        if (!hasField(cn, oldField)) return false;
        String internalType = fieldDesc.substring(1, fieldDesc.length() - 1);
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            refField, "Ljava/lang/ref/WeakReference;", null, null
        ));
        String getter = "oalgo$get_" + refField;
        String setter = "oalgo$set_" + refField;
        boolean touched = false;
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.name.equals("<clinit>")) continue;
            List<FieldInsnNode> hits = new ArrayList<>();
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(cn.name) && fi.name.equals(oldField) && fi.desc.equals(fieldDesc)) {
                    hits.add(fi);
                }
            }
            for (FieldInsnNode fi : hits) {
                if (fi.getOpcode() == Opcodes.GETSTATIC) {
                    m.instructions.set(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, getter, "()" + fieldDesc, false));
                    touched = true;
                } else if (fi.getOpcode() == Opcodes.PUTSTATIC) {
                    m.instructions.set(fi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, setter, "(" + fieldDesc + ")V", false));
                    touched = true;
                }
            }
        }
        if (!touched) return false;

        MethodNode gm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, getter, "()" + fieldDesc, null, null);
        LabelNode lNull = new LabelNode();
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, refField, "Ljava/lang/ref/WeakReference;"));
        gm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        gm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, internalType));
        gm.instructions.add(new InsnNode(Opcodes.ARETURN));
        gm.instructions.add(lNull);
        gm.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/ref/WeakReference"}, 0, new Object[]{}));
        gm.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        gm.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gm);

        MethodNode sm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, setter, "(" + fieldDesc + ")V", null, null);
        LabelNode lStoreNull = new LabelNode();
        sm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lStoreNull));
        sm.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        sm.instructions.add(new InsnNode(Opcodes.DUP));
        sm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sm.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        sm.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, refField, "Ljava/lang/ref/WeakReference;"));
        sm.instructions.add(new InsnNode(Opcodes.RETURN));
        sm.instructions.add(lStoreNull);
        sm.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{internalType}, 0, new Object[]{}));
        sm.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        sm.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, refField, "Ljava/lang/ref/WeakReference;"));
        sm.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(sm);

        addMarker(cn);
        return true;
    }

    static boolean patchWriteUtfBounded(ClassNode cn, String methodName, String methodDesc, String bufClass, int maxLen) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) return false;
        List<MethodInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.name.equals("writeUtf") && mi.desc.equals("(Ljava/lang/String;)Lnet/minecraft/network/FriendlyByteBuf;")) {
                hits.add(mi);
            }
        }
        if (hits.isEmpty()) return false;
        String helper = "oalgo$writeUtfBounded";
        String helperDesc = "(Lnet/minecraft/network/FriendlyByteBuf;Ljava/lang/String;)Lnet/minecraft/network/FriendlyByteBuf;";
        for (MethodInsnNode mi : hits) {
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, helperDesc, false));
        }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, helperDesc, null, null);
        LabelNode lWrite = new LabelNode();
        InsnList hi = h.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lWrite));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        hi.add(new IntInsnNode(Opcodes.SIPUSH, maxLen));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lWrite));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new IntInsnNode(Opcodes.SIPUSH, maxLen));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(lWrite);
        hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"net/minecraft/network/FriendlyByteBuf", "java/lang/String"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new IntInsnNode(Opcodes.SIPUSH, maxLen));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "writeUtf", "(Ljava/lang/String;I)Lnet/minecraft/network/FriendlyByteBuf;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. Aether-Suite: LargeAercloudChunk (#241 P1)
    // -------------------------------------------------------------------------
    static boolean patchLargeAercloudChunk(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("postProcess") || m.name.equals("addAdditionalSaveData")) {
                if ((m.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
                    m.access |= Opcodes.ACC_SYNCHRONIZED;
                    changed = true;
                }
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    // -------------------------------------------------------------------------
    // 6. AlmostReliable-Suite: TagReloadHandler.run() (#255 P1 race)
    // -------------------------------------------------------------------------
    static boolean patchTagReloadHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "run", "()V");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNotReady = new LabelNode();
        LabelNode lAfterSync = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        InsnList ins = mn.instructions;
        // synchronized (LOCK) { ... }
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOCK", "Ljava/lang/Object;"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new InsnNode(Opcodes.MONITORENTER));
        ins.add(lTryStart);
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "VANILLA_ITEM_TAGS", "Lcom/almostreliable/unified/utils/VanillaTagWrapper;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "VANILLA_BLOCK_TAGS", "Lcom/almostreliable/unified/utils/VanillaTagWrapper;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNotReady));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNotReady));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$rawItemTags", "Ljava/util/Map;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "VANILLA_ITEM_TAGS", "Lcom/almostreliable/unified/utils/VanillaTagWrapper;"));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "VANILLA_BLOCK_TAGS", "Lcom/almostreliable/unified/utils/VanillaTagWrapper;"));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$rawItemTags", "Ljava/util/Map;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new InsnNode(Opcodes.MONITOREXIT));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterSync));

        ins.add(lNotReady);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            "com/almostreliable/unified/utils/VanillaTagWrapper",
            "com/almostreliable/unified/utils/VanillaTagWrapper",
            Opcodes.TOP,
            "java/lang/Object"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new InsnNode(Opcodes.MONITOREXIT));
        ins.add(lTryEnd);
        ins.add(new InsnNode(Opcodes.RETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/lang/Object"
        }, 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new InsnNode(Opcodes.MONITOREXIT));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new InsnNode(Opcodes.ATHROW));

        ins.add(lAfterSync);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "com/almostreliable/unified/utils/VanillaTagWrapper",
            "com/almostreliable/unified/utils/VanillaTagWrapper",
            "java/util/Map"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, "com/almostreliable/unified/AlmostUnifiedCommon", "onTagLoaderReload",
            "(Lcom/almostreliable/unified/utils/VanillaTagWrapper;Lcom/almostreliable/unified/utils/VanillaTagWrapper;)V",
            false
        ));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/almostreliable/unified/utils/VanillaTagWrapper", "seal", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/almostreliable/unified/utils/VanillaTagWrapper", "seal", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastSealedItemTags", "Ljava/util/Map;"));
        ins.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 9. Create-Suite: ServerWorldUtilsMixin (@Pseudo), DataEventHandler,
    //    NutUI MenuActionPacket & DataPacket
    // -------------------------------------------------------------------------
    static boolean patchAddPseudo(ClassNode cn) {
        if (cn.invisibleAnnotations == null) cn.invisibleAnnotations = new ArrayList<>();
        for (AnnotationNode an : cn.invisibleAnnotations) {
            if ("Lorg/spongepowered/asm/mixin/Pseudo;".equals(an.desc)) return false;
        }
        cn.invisibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Pseudo;"));
        return true;
    }

    static boolean patchCreatingSpaceDataEventHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        if (findMethod(cn, "oalgo$onServerStopped", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V") != null) return false;
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "oalgo$onServerStopped",
            "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V",
            null, null
        );
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(new AnnotationNode("Lnet/neoforged/bus/api/SubscribeEvent;"));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "registryAccess", "Lnet/minecraft/core/RegistryAccess$Frozen;"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        addMarker(cn);
        return true;
    }

    static boolean patchNutUiBoundedPacket(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/network/FriendlyByteBuf;)V");
        if (ctor == null) return false;
        boolean touched = false;
        List<AbstractInsnNode> insns = new ArrayList<>();
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) insns.add(n);
        for (AbstractInsnNode n : insns) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("net/minecraft/network/FriendlyByteBuf") && mi.name.equals("readInt") && mi.desc.equals("()I")) {
                // Only bound counts stored into local int (not putfield dimension)
                if (mi.getNext() instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    ctor.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$boundCount", "(I)I", false));
                    touched = true;
                }
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && (mi.owner.equals("java/util/HashMap") || mi.owner.equals("java/util/ArrayList"))
                && mi.name.equals("<init>") && mi.desc.equals("(I)V")) {
                ctor.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$capInit", "(I)I", false));
                touched = true;
            }
        }
        if (!touched) return false;

        MethodNode bc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$boundCount", "(I)I", null, null);
        LabelNode lBad = new LabelNode();
        bc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        bc.instructions.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        bc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        bc.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        bc.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBad));
        bc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        bc.instructions.add(new InsnNode(Opcodes.IRETURN));
        bc.instructions.add(lBad);
        bc.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        bc.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        bc.instructions.add(new InsnNode(Opcodes.DUP));
        bc.instructions.add(new LdcInsnNode("Packet collection size out of bounds"));
        bc.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        bc.instructions.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(bc);

        MethodNode ci = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$capInit", "(I)I", null, null);
        LabelNode lOk = new LabelNode();
        ci.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ci.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        ci.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lOk));
        ci.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        ci.instructions.add(new InsnNode(Opcodes.IRETURN));
        ci.instructions.add(lOk);
        ci.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
        ci.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ci.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(ci);

        addMarker(cn);
        return true;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = (n != null) ? n.getNext() : null;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static int countFieldGetstatic(MethodNode mn, String fieldName) {
        int c = 0;
        if (mn.instructions == null) return 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fieldName.equals(fi.name)) {
                c++;
            }
        }
        return c;
    }

    // -------------------------------------------------------------------------
    // 10. DistantHorizons: BlockStateWrapper (#241 P1 4x volatile + local capture)
    // -------------------------------------------------------------------------
    static boolean patchDhBlockStateWrapper(ClassNode cn) {
        Set<String> volatileFields = Set.of(
            "rendererIgnoredBlocks",
            "rendererIgnoredCaveBlocks",
            "waterSurfaceReplacementBlocks",
            "waterSubsurfaceReplacementBlocks"
        );
        String[][] getters = {
            {"getRendererIgnoredBlocks", "rendererIgnoredBlocks"},
            {"getRendererIgnoredCaveBlocks", "rendererIgnoredCaveBlocks"},
            {"getWaterSurfaceReplacementBlocks", "waterSurfaceReplacementBlocks"},
            {"getWaterSubsurfaceReplacementBlocks", "waterSubsurfaceReplacementBlocks"},
        };
        String setDesc = "Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;";
        String getDesc = "(Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper;)" + setDesc;

        // Strict idempotency check: marker + all 4 volatile + all 4 getters have single GETSTATIC
        if (hasMarker(cn)) {
            boolean allOk = true;
            for (FieldNode f : cn.fields) {
                if (volatileFields.contains(f.name) && (f.access & Opcodes.ACC_VOLATILE) == 0) {
                    allOk = false;
                }
            }
            for (String[] g : getters) {
                MethodNode mn = findMethod(cn, g[0], getDesc);
                if (mn == null || countFieldGetstatic(mn, g[1]) != 1) {
                    allOk = false;
                }
            }
            if (allOk) return false;
        }

        int marked = 0;
        for (FieldNode f : cn.fields) {
            if (volatileFields.contains(f.name)) {
                f.access |= Opcodes.ACC_VOLATILE;
                marked++;
            }
        }
        if (marked != 4) {
            throw new IllegalStateException("BlockStateWrapper expected 4 volatile target fields, found " + marked);
        }

        int topFixed = 0;
        int botFixed = 0;
        for (String[] g : getters) {
            MethodNode mn = findMethod(cn, g[0], getDesc);
            if (mn == null) {
                throw new IllegalStateException("Missing BlockStateWrapper." + g[0]);
            }
            // Fix top double-read: getstatic f; ifnull L; getstatic f; areturn;
            // (skipping LabelNode/LineNumberNode/FrameNode between instructions!)
            AbstractInsnNode n0 = mn.instructions.getFirst();
            while (n0 != null && (n0 instanceof LabelNode || n0 instanceof LineNumberNode || n0 instanceof FrameNode)) {
                n0 = n0.getNext();
            }
            if (n0 instanceof FieldInsnNode f1 && f1.getOpcode() == Opcodes.GETSTATIC && f1.name.equals(g[1])) {
                AbstractInsnNode n1 = nextReal(f1);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNULL
                    && n2 instanceof FieldInsnNode f2 && f2.getOpcode() == Opcodes.GETSTATIC && f2.name.equals(g[1])
                    && n3 != null && n3.getOpcode() == Opcodes.ARETURN) {
                    int slot = Math.max(mn.maxLocals, 3);
                    InsnList top = new InsnList();
                    top.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, g[1], setDesc));
                    top.add(new VarInsnNode(Opcodes.ASTORE, slot));
                    top.add(new VarInsnNode(Opcodes.ALOAD, slot));
                    top.add(new JumpInsnNode(Opcodes.IFNULL, j1.label));
                    top.add(new VarInsnNode(Opcodes.ALOAD, slot));
                    top.add(new InsnNode(Opcodes.ARETURN));
                    mn.instructions.insertBefore(f1, top);
                    mn.instructions.remove(f1);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    topFixed++;
                }
            }
            // Fix bottom double-read: putstatic f; getstatic f; areturn -> dup; putstatic f; areturn
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode p && p.getOpcode() == Opcodes.PUTSTATIC && p.name.equals(g[1])) {
                    AbstractInsnNode nxt = nextReal(p);
                    AbstractInsnNode nxt2 = nextReal(nxt);
                    if (nxt instanceof FieldInsnNode g2 && g2.getOpcode() == Opcodes.GETSTATIC && g2.name.equals(g[1])
                        && nxt2 != null && nxt2.getOpcode() == Opcodes.ARETURN) {
                        mn.instructions.insertBefore(p, new InsnNode(Opcodes.DUP));
                        mn.instructions.remove(g2);
                        botFixed++;
                        break;
                    }
                }
            }
            int remaining = countFieldGetstatic(mn, g[1]);
            if (remaining != 1) {
                throw new IllegalStateException("BlockStateWrapper." + g[0] + " expected 1 getstatic after patch, found " + remaining);
            }
        }
        if (topFixed != 4 && !hasMarker(cn)) {
            throw new IllegalStateException("BlockStateWrapper expected 4 top local-capture fixes, got " + topFixed);
        }
        if (botFixed < 2 && !hasMarker(cn)) {
            throw new IllegalStateException("BlockStateWrapper expected 2 bottom dup-putstatic fixes, got " + botFixed);
        }
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 11. Draconic-Suite: BlockToStackHelper, TileGrinder, PlacedItem
    // -------------------------------------------------------------------------
    static boolean patchDraconicHarvester(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getHarvester", "(Lnet/minecraft/server/level/ServerLevel;)Lnet/neoforged/neoforge/common/util/FakePlayer;");
        if (mn == null) return false;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$HARVESTER_PROFILE", "Lcom/mojang/authlib/GameProfile;", null, null
        ));
        MethodNode cl = getOrCreateClinit(cn);
        InsnList pInit = new InsnList();
        pInit.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/authlib/GameProfile"));
        pInit.add(new InsnNode(Opcodes.DUP));
        pInit.add(new LdcInsnNode("060e69c4-6aed-11e6-8b77-86f30ca893d3"));
        pInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "fromString", "(Ljava/lang/String;)Ljava/util/UUID;", false));
        pInit.add(new LdcInsnNode("[Brandons-Core]"));
        pInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/authlib/GameProfile", "<init>", "(Ljava/util/UUID;Ljava/lang/String;)V", false));
        pInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$HARVESTER_PROFILE", "Lcom/mojang/authlib/GameProfile;"));
        insertBeforeAllReturns(cl, pInit);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lRet = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$HARVESTER_PROFILE", "Lcom/mojang/authlib/GameProfile;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/util/FakePlayerFactory", "get", "(Lnet/minecraft/server/level/ServerLevel;Lcom/mojang/authlib/GameProfile;)Lnet/neoforged/neoforge/common/util/FakePlayer;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/util/FakePlayer", "getMainHandItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/InteractionHand", "MAIN_HAND", "Lnet/minecraft/world/InteractionHand;"));
        ins.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/item/ItemStack"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "DIAMOND_PICKAXE", "Lnet/minecraft/world/item/Item;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/item/ItemStack", "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/util/FakePlayer", "setItemInHand", "(Lnet/minecraft/world/InteractionHand;Lnet/minecraft/world/item/ItemStack;)V", false));
        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/neoforged/neoforge/common/util/FakePlayer"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchDraconicTileGrinder(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getFakePlayer", "()Lnet/neoforged/neoforge/common/util/FakePlayer;");
        if (mn == null) return false;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$GRINDER_PROFILE", "Lcom/mojang/authlib/GameProfile;", null, null
        ));
        MethodNode cl = getOrCreateClinit(cn);
        InsnList pInit = new InsnList();
        pInit.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/authlib/GameProfile"));
        pInit.add(new InsnNode(Opcodes.DUP));
        pInit.add(new LdcInsnNode("5b5689b9-e43d-4282-a42a-dc916f3616b7"));
        pInit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "fromString", "(Ljava/lang/String;)Ljava/util/UUID;", false));
        pInit.add(new LdcInsnNode("Draconic Evolution Grinder"));
        pInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/authlib/GameProfile", "<init>", "(Ljava/util/UUID;Ljava/lang/String;)V", false));
        pInit.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$GRINDER_PROFILE", "Lcom/mojang/authlib/GameProfile;"));
        insertBeforeAllReturns(cl, pInit);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$GRINDER_PROFILE", "Lcom/mojang/authlib/GameProfile;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/common/util/FakePlayerFactory", "get", "(Lnet/minecraft/server/level/ServerLevel;Lcom/mojang/authlib/GameProfile;)Lnet/neoforged/neoforge/common/util/FakePlayer;", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchDraconicPlacedItem(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) return false;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && fi.name.equals("SHAPE_CACHE")) {
                cl.instructions.insertBefore(fi, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "it/unimi/dsi/fastutil/ints/Int2ObjectMaps", "synchronize",
                    "(Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;)Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;", false
                ));
                addMarker(cn);
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 13. EnderIO-Suite: ConduitBundleBlockEntity, Ghost/Filter codecs, SoundHandler
    // -------------------------------------------------------------------------
    static boolean patchEnderIoConduitBundle(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) return false;

        // Find the 2 loop header labels (the targets of the Iterator.hasNext() back-edges)
        // Outer loop: read("Conduit") -> orElseThrow -> checkcast Holder -> astore 5
        // Inner loop: read("Side") -> orElseThrow -> checkcast Direction -> astore 10
        //             read("Status") -> orElseThrow -> checkcast ConnectionStatus -> astore 11
        LabelNode outerLoopHead = null;
        LabelNode innerLoopHead = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && (v.var == 3 || v.var == 8)) {
                AbstractInsnNode nxt = v.getNext();
                if (nxt instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext")) {
                    // Find preceding LabelNode
                    AbstractInsnNode p = v.getPrevious();
                    while (p != null && !(p instanceof LabelNode)) {
                        if (!(p instanceof LineNumberNode || p instanceof FrameNode)) break;
                        p = p.getPrevious();
                    }
                    if (p instanceof LabelNode ln) {
                        if (v.var == 3 && outerLoopHead == null) outerLoopHead = ln;
                        if (v.var == 8 && innerLoopHead == null) innerLoopHead = ln;
                    }
                }
            }
        }
        if (outerLoopHead == null || innerLoopHead == null) return false;

        int patched = 0;
        List<MethodInsnNode> throwsHits = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("orElseThrow") && mi.desc.equals("()Ljava/lang/Object;")) {
                throwsHits.add(mi);
            }
        }
        for (MethodInsnNode mi : throwsHits) {
            AbstractInsnNode cast = mi.getNext();
            AbstractInsnNode store = cast != null ? cast.getNext() : null;
            if (cast instanceof TypeInsnNode tc && tc.getOpcode() == Opcodes.CHECKCAST
                && store instanceof VarInsnNode st && st.getOpcode() == Opcodes.ASTORE) {
                LabelNode targetLoop = null;
                if (st.var == 5 && tc.desc.equals("net/minecraft/core/Holder")) targetLoop = outerLoopHead;
                else if (st.var == 10 && tc.desc.equals("net/minecraft/core/Direction")) targetLoop = innerLoopHead;
                else if (st.var == 11 && tc.desc.equals("com/enderio/enderio/api/conduits/connection/ConnectionStatus")) targetLoop = innerLoopHead;
                if (targetLoop == null) continue;

                InsnList repl = new InsnList();
                repl.add(new InsnNode(Opcodes.ACONST_NULL));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                mn.instructions.insertBefore(mi, repl);
                mn.instructions.remove(mi);

                InsnList skip = new InsnList();
                skip.add(new VarInsnNode(Opcodes.ALOAD, st.var));
                skip.add(new JumpInsnNode(Opcodes.IFNULL, targetLoop));
                mn.instructions.insert(st, skip);
                patched++;
            }
        }
        if (patched != 3) return false;
        addMarker(cn);
        return true;
    }

    static boolean patchOptionalItemStackCodec(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/world/item/ItemStack") && fi.name.equals("STREAM_CODEC")) {
                fi.name = "OPTIONAL_STREAM_CODEC";
                changed = true;
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    static boolean patchEnderIoSoundHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "stopSound", "(Lnet/minecraft/core/BlockPos;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ACONST_NULL && n.getNext() instanceof MethodInsnNode mi
                && mi.owner.equals("it/unimi/dsi/fastutil/longs/Long2ObjectMap") && mi.name.equals("put")
                && mi.desc.equals("(JLjava/lang/Object;)Ljava/lang/Object;")) {
                mn.instructions.remove(n);
                mi.name = "remove";
                mi.desc = "(J)Ljava/lang/Object;";
                addMarker(cn);
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 14. FluxNetworks: ClientCache (#241 P1)
    // -------------------------------------------------------------------------
    static boolean patchFluxClientCache(ClassNode cn) {
        if (hasMarker(cn)) return false;
        Set<String> syncMethods = Set.of("release", "cleanup", "updateNetwork", "updateConnections", "getNetwork", "getAllNetworks", "deleteNetwork");
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (syncMethods.contains(m.name) && (m.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
                m.access |= Opcodes.ACC_SYNCHRONIZED;
                changed = true;
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    // -------------------------------------------------------------------------
    // 15. FTB-Suite: DetectorBlockEntity (#228 P0)
    // -------------------------------------------------------------------------
    static boolean patchFtbDetectorBlockEntity(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("orElseThrow") && mi.desc.equals("()Ljava/lang/Object;")) {
                InsnList repl = new InsnList();
                repl.add(new LdcInsnNode(""));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                mn.instructions.insertBefore(mi, repl);
                mn.instructions.remove(mi);
                addMarker(cn);
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 16. Goety: JigsawPlacerWindShrineMixin prio 1100 -> 900 (#245 P1)
    // -------------------------------------------------------------------------
    static boolean patchGoetyWindShrineMixinPrio(ClassNode cn) {
        List<AnnotationNode> all = new ArrayList<>();
        if (cn.invisibleAnnotations != null) all.addAll(cn.invisibleAnnotations);
        if (cn.visibleAnnotations != null) all.addAll(cn.visibleAnnotations);
        for (AnnotationNode an : all) {
            if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("priority".equals(an.values.get(i)) && Integer.valueOf(1100).equals(an.values.get(i + 1))) {
                        an.values.set(i + 1, Integer.valueOf(900));
                        return true;
                    }
                }
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 17. Iceberg-Suite: EntityCollector & CustomItemRenderer (#235 double P0)
    // -------------------------------------------------------------------------
    static boolean patchIcebergCustomItemRenderer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        if (findMethod(cn, "oalgo$clearCachedEntities", "()V") != null) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$clearCachedEntities", "()V", null, null);
        String[][] fields = {
            {"armorStand", "Lnet/minecraft/world/entity/decoration/ArmorStand;"},
            {"wolf", "Lnet/minecraft/world/entity/animal/wolf/Wolf;"},
            {"horse", "Lnet/minecraft/world/entity/animal/equine/Horse;"},
            {"cachedSpawnEntity", "Lnet/minecraft/world/entity/Entity;"},
            {"cachedArmorStandItem", "Lcom/mojang/datafixers/util/Pair;"},
            {"cachedHorseArmorItem", "Lcom/mojang/datafixers/util/Pair;"},
            {"cachedWolfArmorItem", "Lcom/mojang/datafixers/util/Pair;"},
            {"cachedEntityItem", "Lcom/mojang/datafixers/util/Pair;"},
        };
        for (String[] fd : fields) {
            if (hasField(cn, fd[0])) {
                m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fd[0], fd[1]));
            }
        }
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        addMarker(cn);
        return true;
    }

    static boolean patchIcebergEntityCollector(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "lambda$new$0", "(Lnet/minecraft/world/level/LevelAccessor;)V");
        if (mn == null) return false;
        InsnList extra = new InsnList();
        extra.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "entityCache", "Ljava/util/Map;"));
        extra.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        extra.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/iceberg/renderer/CustomItemRenderer", "oalgo$clearCachedEntities", "()V", false));
        insertBeforeAllReturns(mn, extra);
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 18. IronsSpellbooks-Suite: AbstractDomainEntity & AzArmorRenderer (#220/#235)
    // -------------------------------------------------------------------------
    static boolean patchIronsAbstractDomainEntity(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode rem = findMethod(cn, "remove", "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V");
        if (rem == null) return false;
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$cleanupStaticMaps", "()V", false));
        rem.instructions.insert(call);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$cleanupStaticMaps", "()V", null, null);
        LabelNode lDonePeers = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lSkipPeer = new LabelNode();
        InsnList hi = h.instructions;
        // ArrayList peers = (ArrayList) clashingWithMap.remove(this); (slot 1)
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clashingWithMap", "Ljava/util/Map;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lDonePeers));
        // Iterator it = peers.iterator(); (slot 2)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(lLoop);
        hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lDonePeers));
        // Object peer = it.next(); (slot 3)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPeer));
        // ArrayList peerList = (ArrayList) clashingWithMap.get(peer); (slot 4)
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "clashingWithMap", "Ljava/util/Map;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lSkipPeer));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "remove", "(Ljava/lang/Object;)Z", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(lSkipPeer);
        hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        hi.add(lDonePeers);
        hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/util/ArrayList"}, 0, new Object[]{}));
        // ownerMap.remove(this);
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ownerMap", "Ljava/util/Map;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        addMarker(cn);
        return true;
    }

    static boolean patchAzArmorRenderer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode rp = findMethod(
            cn, "renderPrepared",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/item/ItemStack;I)Z"
        );
        MethodNode rfb = findMethod(
            cn, "renderForBone",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lmod/azure/azurelib/render/AzBufferSource;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/EquipmentSlot;Lnet/minecraft/client/model/HumanoidModel;Lnet/minecraft/client/model/geom/ModelPart;I)Z"
        );
        if (rp == null && rfb == null) return false;
        if (rp != null) wrapClearEntityFinally(cn, rp, "oalgo$renderPreparedBody", new Object[]{
            cn.name, "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/world/entity/Entity", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER
        }, new int[]{Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ILOAD});
        if (rfb != null) wrapClearEntityFinally(cn, rfb, "oalgo$renderForBoneBody", new Object[]{
            cn.name, "com/mojang/blaze3d/vertex/PoseStack", "mod/azure/azurelib/render/AzBufferSource",
            "net/minecraft/world/entity/Entity", "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/entity/EquipmentSlot", "net/minecraft/client/model/HumanoidModel",
            "net/minecraft/client/model/geom/ModelPart", Opcodes.INTEGER
        }, new int[]{Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ILOAD});
        addMarker(cn);
        return true;
    }

    static void wrapClearEntityFinally(ClassNode cn, MethodNode orig, String bodyName, Object[] frameLocals, int[] argLoadOps) {
        int origAcc = orig.access;
        String origName = orig.name;
        String desc = orig.desc;
        orig.name = bodyName;
        orig.access = Opcodes.ACC_PRIVATE;

        MethodNode w = new MethodNode(origAcc, origName, desc, null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        w.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
        int tmpSlot = frameLocals.length;
        InsnList ins = w.instructions;
        ins.add(lStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        for (int i = 0; i < argLoadOps.length; i++) {
            ins.add(new VarInsnNode(argLoadOps[i], i + 1));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, bodyName, desc, false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, tmpSlot));
        ins.add(lEnd);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/Entity;"));
        ins.add(new VarInsnNode(Opcodes.ILOAD, tmpSlot));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, frameLocals.length, frameLocals, 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, tmpSlot));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "entity", "Lnet/minecraft/world/entity/Entity;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, tmpSlot));
        ins.add(new InsnNode(Opcodes.ATHROW));
        cn.methods.add(w);
    }

    // -------------------------------------------------------------------------
    // 19. JEI-Suite: 6-site JEI-AsyncStart race suite (#241 P1)
    // -------------------------------------------------------------------------
    static boolean patchHashMapToChm(ClassNode cn, String methodName, String methodDesc) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    static boolean patchJeiRegistryUtil(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // 1. REGISTRY_CACHE HashMap -> ConcurrentHashMap
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl != null) {
            for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashMap")) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                }
            }
        }
        // 2. REGISTRY_ACCESS volatile + single-read local capture in getRegistryAccess()
        for (FieldNode f : cn.fields) {
            if (f.name.equals("REGISTRY_ACCESS")) f.access |= Opcodes.ACC_VOLATILE;
        }
        MethodNode gra = findMethod(cn, "getRegistryAccess", "()Lnet/minecraft/core/RegistryAccess;");
        if (gra == null) return false;
        gra.instructions.clear();
        gra.tryCatchBlocks.clear();
        gra.localVariables = null;
        LabelNode lNull = new LabelNode();
        LabelNode lHaveLevel = new LabelNode();
        InsnList ins = gra.instructions;
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "REGISTRY_ACCESS", "Lnet/minecraft/core/RegistryAccess;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveLevel));
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalStateException"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new LdcInsnNode("Could not get registry, registry access is unavailable because the level is currently null"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "(Ljava/lang/String;)V", false));
        ins.add(new InsnNode(Opcodes.ATHROW));
        ins.add(lHaveLevel);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.TOP, "net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "REGISTRY_ACCESS", "Lnet/minecraft/core/RegistryAccess;"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchJeiCookingFuelProvider(ClassNode cn) {
        if (hasMarker(cn)) return false;
        for (FieldNode f : cn.fields) {
            if (f.name.equals("cachedProvider")) f.access |= Opcodes.ACC_VOLATILE;
        }
        MethodNode mn = findMethod(cn, "get", "()Lnet/minecraft/core/HolderLookup$Provider;");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lCreate = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "cachedProvider", "Lnet/minecraft/core/HolderLookup$Provider;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lCreate);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/RegistryUtil", "getRegistryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "create", "(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/core/HolderLookup$Provider;", false));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "cachedProvider", "Lnet/minecraft/core/HolderLookup$Provider;"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return true;
    }

    static boolean patchJeiSafeIngredientUtil(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) return false;
        boolean changed = false;
        List<TypeInsnNode> news = new ArrayList<>();
        for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")) {
                news.add(ti);
            }
        }
        for (TypeInsnNode ti : news) {
            AbstractInsnNode dup = ti.getNext();
            AbstractInsnNode init = dup != null ? dup.getNext() : null;
            if (dup != null && dup.getOpcode() == Opcodes.DUP
                && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("java/util/HashSet") && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                cl.instructions.insertBefore(ti, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap", "newKeySet",
                    "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false
                ));
                cl.instructions.remove(ti);
                cl.instructions.remove(dup);
                cl.instructions.remove(init);
                changed = true;
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    static boolean patchOalgoJeiAsyncStart(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode run = findMethod(cn, "run", "()V");
        if (run == null) return false;
        // Locate mode==2 block: aload_0; getfield pluginConsumer
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                && v.getNext() instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("pluginConsumer")) {
                LabelNode lRun = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isMainTrampolineAborted", "()Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, lRun));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lRun);
                guard.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[]{}));
                run.instructions.insertBefore(v, guard);

                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$isMainTrampolineAborted", "()Z", null, null);
                LabelNode lAbort = new LabelNode();
                InsnList hi = h.instructions;
                hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "CANCELLED", "Z"));
                hi.add(new JumpInsnNode(Opcodes.IFNE, lAbort));
                hi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ACTIVE_MC", "Lnet/minecraft/client/Minecraft;"));
                hi.add(new VarInsnNode(Opcodes.ASTORE, 0));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hi.add(new JumpInsnNode(Opcodes.IFNULL, lAbort));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                hi.add(new JumpInsnNode(Opcodes.IFNULL, lAbort));
                hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
                hi.add(new JumpInsnNode(Opcodes.IFNULL, lAbort));
                hi.add(new InsnNode(Opcodes.ICONST_0));
                hi.add(new InsnNode(Opcodes.IRETURN));
                hi.add(lAbort);
                hi.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
                hi.add(new InsnNode(Opcodes.ICONST_1));
                hi.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);

                addMarker(cn);
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 21. Mekanism-Suite: ExtraPacketHandler.lambda$new$0 (#228 P1)
    // -------------------------------------------------------------------------
    static boolean patchMekExtraPacketHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "lambda$new$0", "(Lnet/neoforged/neoforge/network/event/RegisterConfigurationTasksEvent;)V");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 22. Moogs-Suite: StructurePoolMixin lambda$static$1 -> lambda$static$0 (#245 P1)
    // -------------------------------------------------------------------------
    static boolean patchMoogsStructurePoolMixin(ClassNode cn) {
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (m.visibleAnnotations == null) continue;
            for (AnnotationNode an : m.visibleAnnotations) {
                if ("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i + 1 < an.values.size(); i += 2) {
                        if ("method".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list) {
                            @SuppressWarnings("unchecked")
                            List<Object> mlist = (List<Object>) list;
                            for (int j = 0; j < mlist.size(); j++) {
                                if ("lambda$static$1".equals(mlist.get(j))) {
                                    mlist.set(j, "lambda$static$0");
                                    changed = true;
                                }
                            }
                        }
                    }
                }
            }
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // 23. mowziesmobs: GeckoRenderPlayer.render (#235 P0)
    // -------------------------------------------------------------------------
    static boolean patchMowzieGeckoRenderPlayer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn, "render",
            "(Lnet/minecraft/client/player/AbstractClientPlayer;FFLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;Lcom/bobmowzie/mowziesmobs/client/render/entity/player/GeckoPlayer;)V"
        );
        if (mn == null) return false;
        InsnList clear = new InsnList();
        clear.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clear.add(new InsnNode(Opcodes.ACONST_NULL));
        clear.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentPlayer", "Lnet/minecraft/client/player/AbstractClientPlayer;"));
        clear.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clear.add(new InsnNode(Opcodes.ACONST_NULL));
        clear.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentAnimatable", "Lcom/bobmowzie/mowziesmobs/client/render/entity/player/GeckoPlayer;"));
        insertBeforeAllReturns(mn, clear);
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 24. Create-Suite Copycats WrappedBlockColor green tint fix (#284 P1)
    // -------------------------------------------------------------------------
    static boolean patchCopycatWrappedBlockColor(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode colorMethod = findMethod(cn, "color", "(Lnet/minecraft/world/level/block/state/BlockState;)I");
        if (colorMethod == null) return false;
        colorMethod.instructions.clear();
        colorMethod.tryCatchBlocks.clear();
        colorMethod.localVariables = null;
        colorMethod.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        colorMethod.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 25. DistantHorizons DhClientLevel.isRendering() null guard (#286 live NPE)
    // -------------------------------------------------------------------------
    static boolean patchDhClientLevelIsRendering(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "isRendering", "()Z");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lFalse = new LabelNode();
        InsnList ins = mn.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "clientside", "Lcom/seibel/distanthorizons/core/level/ClientLevelModule;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/seibel/distanthorizons/core/level/ClientLevelModule", "isRendering", "()Z", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lFalse);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "com/seibel/distanthorizons/core/level/ClientLevelModule"}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 26. JEI-Suite JEResources.onCommandsRegister client-only gate (#270 P1)
    // -------------------------------------------------------------------------
    static boolean patchJerCommandsClientGate(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "onCommandsRegister", "(Lnet/neoforged/neoforge/event/RegisterCommandsEvent;)V");
        if (mn == null) return false;
        LabelNode lClient = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/FMLEnvironment", "getDist", "()Lnet/neoforged/api/distmarker/Dist;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/api/distmarker/Dist", "isClient", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lClient));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lClient);
        guard.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/neoforged/neoforge/event/RegisterCommandsEvent"}, 0, new Object[]{}));
        mn.instructions.insert(guard);
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 27. McJty-Suite OalgoXNetSlice9Helper server-safe split (#270 P0)
    // -------------------------------------------------------------------------
    static byte[] buildXNetClientHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V25;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = "mcjty/xnet/OalgoXNetSlice9ClientHelper";
        cn.superName = "java/lang/Object";
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "SCRATCH_POSE", "Ljava/lang/ThreadLocal;", null, null
        ));
        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);

        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        cl.instructions.add(new InsnNode(Opcodes.DUP));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "SCRATCH_POSE", "Ljava/lang/ThreadLocal;"));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);

        MethodNode gsp = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getScratchPose", "()Lcom/mojang/blaze3d/vertex/PoseStack;", null, null);
        LabelNode lHave = new LabelNode();
        gsp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SCRATCH_POSE", "Ljava/lang/ThreadLocal;"));
        gsp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        gsp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/blaze3d/vertex/PoseStack"));
        gsp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gsp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gsp.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
        gsp.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/mojang/blaze3d/vertex/PoseStack"));
        gsp.instructions.add(new InsnNode(Opcodes.DUP));
        gsp.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mojang/blaze3d/vertex/PoseStack", "<init>", "()V", false));
        gsp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gsp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "SCRATCH_POSE", "Ljava/lang/ThreadLocal;"));
        gsp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gsp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        gsp.instructions.add(lHave);
        gsp.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"com/mojang/blaze3d/vertex/PoseStack"}, 0, new Object[]{}));
        gsp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gsp.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gsp);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, cn.name + ".class");
        return out;
    }

    static boolean patchMcJtyXNetHelper(ClassNode cn) {
        if (hasMarker(cn)) return false;
        // Remove SCRATCH_POSE field, newPoseStack(), getScratchPose(), and <clinit> indy
        // (CableWorldRenderer is retargeted directly to OalgoXNetSlice9ClientHelper.getScratchPose()).
        cn.fields.removeIf(f -> "SCRATCH_POSE".equals(f.name));
        cn.methods.removeIf(m -> "newPoseStack".equals(m.name) || "getScratchPose".equals(m.name));
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl != null) {
            // Remove the 3-instruction sequence: invokedynamic #1:get -> ThreadLocal.withInitial -> putstatic SCRATCH_POSE
            for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && "SCRATCH_POSE".equals(fi.name)) {
                    AbstractInsnNode p1 = fi.getPrevious();
                    AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                    if (p1 instanceof MethodInsnNode mi && "withInitial".equals(mi.name) && p2 instanceof InvokeDynamicInsnNode) {
                        cl.instructions.remove(p2);
                        cl.instructions.remove(p1);
                        cl.instructions.remove(fi);
                        break;
                    }
                }
            }
        }
        addMarker(cn);
        return true;
    }

    static boolean patchMcJtyCableWorldRenderer(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (m.instructions == null) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("mcjty/xnet/OalgoXNetSlice9Helper") && mi.name.equals("getScratchPose")) {
                    mi.owner = "mcjty/xnet/OalgoXNetSlice9ClientHelper";
                    changed = true;
                }
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    // -------------------------------------------------------------------------
    // 28. ForbiddenArcanus OalgoFaSlice03Helper server-safe split (#270 P0)
    // -------------------------------------------------------------------------
    static byte[] buildFaServerHelper(ClassNode origHelper) {
        String newOwner = "com/stal111/forbidden_arcanus/OalgoFaSlice03ServerHelper";
        ClassNode outCn = new ClassNode();
        outCn.version = Math.min(origHelper.version, Opcodes.V25);
        outCn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        outCn.name = newOwner;
        outCn.superName = "java/lang/Object";

        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        outCn.methods.add(ctor);

        Set<String> keep = Set.of("setFullness", "useBucket", "lambda$useBucket$0", "lambda$useBucket$1");
        for (MethodNode m : origHelper.methods) {
            if (!keep.contains(m.name)) continue;
            MethodNode copy = new MethodNode(m.access, m.name, m.desc, m.signature,
                m.exceptions == null ? null : m.exceptions.toArray(new String[0]));
            m.accept(copy);
            // Remap any self-references (invokestatic & InvokeDynamic lambda metafactory handles) to newOwner
            for (AbstractInsnNode n = copy.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(origHelper.name)) {
                    mi.owner = newOwner;
                } else if (n instanceof InvokeDynamicInsnNode indy && indy.bsmArgs != null) {
                    for (int i = 0; i < indy.bsmArgs.length; i++) {
                        if (indy.bsmArgs[i] instanceof Handle h && h.getOwner().equals(origHelper.name)) {
                            indy.bsmArgs[i] = new Handle(h.getTag(), newOwner, h.getName(), h.getDesc(), h.isInterface());
                        }
                    }
                }
            }
            outCn.methods.add(copy);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        outCn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, newOwner + ".class");
        return out;
    }

    static boolean patchFaBucketCaller(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (m.instructions == null) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("com/stal111/forbidden_arcanus/OalgoFaSlice03Helper")
                    && (mi.name.equals("setFullness") || mi.name.equals("useBucket"))) {
                    mi.owner = "com/stal111/forbidden_arcanus/OalgoFaSlice03ServerHelper";
                    changed = true;
                }
            }
        }
        if (changed) addMarker(cn);
        return changed;
    }

    // -------------------------------------------------------------------------
    // 29. Create-Suite AtomicIcons server-safe out-of-line (#270 P0)
    // -------------------------------------------------------------------------
    static byte[] buildAtomicIconsClient(ClassNode orig) {
        String newOwner = "com/mrh0/createatomic/index/AtomicIcons$OalgoClient";
        ClassNode outCn = new ClassNode();
        outCn.version = Opcodes.V25;
        outCn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        outCn.name = newOwner;
        outCn.superName = "java/lang/Object";

        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        outCn.methods.add(ctor);

        // public static void render(GuiGraphicsExtractor g, int x, int y, int iconX, int iconY)
        MethodNode r = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V", null, null);
        r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/gui/GuiPipeline", "TEXTURED", "Lnet/minecraft/client/gui/GuiPipeline;"));
        r.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, orig.name, "ICON_ATLAS", "Lnet/minecraft/resources/Identifier;"));
        r.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        r.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        r.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        r.instructions.add(new InsnNode(Opcodes.I2F));
        r.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        r.instructions.add(new InsnNode(Opcodes.I2F));
        r.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        r.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        r.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        r.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        r.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "blit", "(Lnet/minecraft/client/gui/GuiPipeline;Lnet/minecraft/resources/Identifier;IIFFIIII)V", false));
        r.instructions.add(new InsnNode(Opcodes.RETURN));
        outCn.methods.add(r);

        // public static void submit(PoseStack ms, SubmitNodeCollector collector, int light, int iconX, int iconY)
        MethodNode s = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;III)V", null, null);
        s.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        s.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        s.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, orig.name, "ICON_ATLAS", "Lnet/minecraft/resources/Identifier;"));
        s.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/renderer/rendertype/RenderTypes", "text", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/rendertype/RenderType;", false));
        s.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/mrh0/createatomic/index/AtomicIcons$IconGeometry"));
        s.instructions.add(new InsnNode(Opcodes.DUP));
        s.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        s.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        s.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        s.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/mrh0/createatomic/index/AtomicIcons$IconGeometry", "<init>", "(III)V", false));
        s.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/renderer/SubmitNodeCollector", "submitCustomGeometry", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/rendertype/RenderType;Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;)V", true));
        s.instructions.add(new InsnNode(Opcodes.RETURN));
        outCn.methods.add(s);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        outCn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out, newOwner + ".class");
        return out;
    }

    static boolean patchAtomicIcons(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode r = findMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V");
        MethodNode s = findMethod(cn, "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;I)V");
        if (r == null || s == null) return false;
        r.instructions.clear();
        r.tryCatchBlocks.clear();
        r.localVariables = null;
        r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        r.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        r.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iconX", "I"));
        r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        r.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iconY", "I"));
        r.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mrh0/createatomic/index/AtomicIcons$OalgoClient", "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V", false));
        r.instructions.add(new InsnNode(Opcodes.RETURN));

        s.instructions.clear();
        s.tryCatchBlocks.clear();
        s.localVariables = null;
        s.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        s.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        s.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        s.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        s.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iconX", "I"));
        s.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        s.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "iconY", "I"));
        s.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mrh0/createatomic/index/AtomicIcons$OalgoClient", "submit", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;III)V", false));
        s.instructions.add(new InsnNode(Opcodes.RETURN));
        addOnlyInClient(r);
        addOnlyInClient(s);
        if (cn.innerClasses != null) {
            for (InnerClassNode ic : cn.innerClasses) {
                if ("com/mrh0/createatomic/index/AtomicIcons$IconGeometry".equals(ic.name)) {
                    ic.access = (ic.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                }
            }
        }
        addMarker(cn);
        return true;
    }

    static boolean patchAtomicIconsIconGeometry(ClassNode cn) {
        MethodNode ctor = findMethod(cn, "<init>", "(III)V");
        if (ctor == null) return false;
        boolean clsPub = (cn.access & Opcodes.ACC_PUBLIC) != 0;
        boolean ctorPub = (ctor.access & Opcodes.ACC_PUBLIC) != 0;
        boolean innerPub = true;
        if (cn.innerClasses != null) {
            for (InnerClassNode ic : cn.innerClasses) {
                if ("com/mrh0/createatomic/index/AtomicIcons$IconGeometry".equals(ic.name) && (ic.access & Opcodes.ACC_PUBLIC) == 0) {
                    innerPub = false;
                }
            }
        }
        if (hasMarker(cn) && clsPub && ctorPub && innerPub) return false;
        cn.access = (cn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
        ctor.access = (ctor.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
        if (cn.innerClasses != null) {
            for (InnerClassNode ic : cn.innerClasses) {
                if ("com/mrh0/createatomic/index/AtomicIcons$IconGeometry".equals(ic.name)) {
                    ic.access = (ic.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                }
            }
        }
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 30. ClientQoL-Suite aeqc JeiUtil & BookmarkMissing null jeiRuntime (#336 P1)
    // -------------------------------------------------------------------------
    static boolean patchClientQoLJeiUtil(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean markedVolatile = false;
        for (FieldNode f : cn.fields) {
            if ("jeiRuntime".equals(f.name) && "Lmezz/jei/api/runtime/IJeiRuntime;".equals(f.desc)) {
                f.access |= Opcodes.ACC_VOLATILE;
                markedVolatile = true;
            }
        }
        if (!markedVolatile) {
            throw new IllegalStateException("Missing JeiUtil.jeiRuntime field");
        }
        String[][] methods = {
            {"getHoveredStack", "()Lappeng/api/stacks/GenericStack;"},
            {"lambda$getHoveredStack$0", "()Lmezz/jei/api/ingredients/ITypedIngredient;"},
        };
        int patched = 0;
        for (String[] spec : methods) {
            MethodNode mn = findMethod(cn, spec[0], spec[1]);
            if (mn == null || mn.instructions == null) {
                throw new IllegalStateException("Missing JeiUtil." + spec[0] + spec[1]);
            }
            AbstractInsnNode n0 = mn.instructions.getFirst();
            while (n0 != null && (n0 instanceof LabelNode || n0 instanceof LineNumberNode || n0 instanceof FrameNode)) {
                n0 = n0.getNext();
            }
            if (!(n0 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                  && "jeiRuntime".equals(fi.name))) {
                throw new IllegalStateException("Unexpected first insn in JeiUtil." + spec[0]);
            }
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "jeiRuntime", "Lmezz/jei/api/runtime/IJeiRuntime;"));
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lOk);
            guard.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"mezz/jei/api/runtime/IJeiRuntime"}));
            mn.instructions.insertBefore(fi, guard);
            mn.instructions.remove(fi);
            patched++;
        }
        if (patched != 2) {
            throw new IllegalStateException("Expected 2 patched JeiUtil methods, got " + patched);
        }
        addMarker(cn);
        return true;
    }

    static boolean patchClientQoLBookmarkMissing(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "onClick", "(Lappeng/menu/me/crafting/CraftConfirmMenu;)V");
        if (mn == null || mn.instructions == null) {
            throw new IllegalStateException("Missing BookmarkMissing.onClick");
        }
        LabelNode lOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/github/debris/aeqc/util/JeiUtil", "jeiRuntime", "Lmezz/jei/api/runtime/IJeiRuntime;"));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lOk);
        guard.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"appeng/menu/me/crafting/CraftConfirmMenu"}, 0, new Object[]{}));
        mn.instructions.insert(guard);
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // Dispatcher
    // -------------------------------------------------------------------------
    static boolean transform(String jarName, String entryName, ClassNode cn, Map<String, byte[]> added) {
        switch (jarName) {
            case "GeckoLib-Suite-26.4.jar":
                if (entryName.equals("com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer.class"))
                    return patchGeckoItemArmorGeoLayer(cn);
                return false;
            case "Abnormals-Suite-26.4.jar":
                if (entryName.equals("com/teamabnormals/environmental/common/levelgen/feature/FallenPineTreeFeature.class"))
                    return patchFallenPineTreeFeature(cn);
                return false;
            case "AlexsCaves-Suite-26.4.jar":
                if (entryName.equals("com/github/alexmodguy/alexscaves/server/level/storage/ACWorldData.class"))
                    return patchACWorldData(cn);
                return false;
            case "AE2-Suite-26.4.jar":
                if (entryName.equals("com/extendedae_plus/util/storage/InfinityStorageManager.class"))
                    return patchInfinityStorageManager(cn);
                if (entryName.equals("com/moakiee/ae2lt/machine/crystalcatalyzer/recipe/CrystalHarvestRecipes.class"))
                    return patchGuardDatapackSync(cn, "datapackSync");
                if (entryName.equals("me/myogoo/appliedtacz/event/WorkbenchUpgradeRecipeEvents.class"))
                    return patchWeakStaticField(cn, "oalgo$lastPatchedManager", "Lnet/minecraft/world/item/crafting/RecipeManager;", "oalgo$lastPatchedManagerRef");
                if (entryName.equals("com/moakiee/ae2lt/machine/lightningassembly/recipe/LightningAssemblyRecipeService.class"))
                    return patchWeakStaticField(cn, "cachedRecipeManager", "Lnet/minecraft/world/item/crafting/RecipeManager;", "oalgo$cachedManagerRef");
                if (entryName.equals("com/moakiee/ae2lt/machine/lightningchamber/recipe/LightningSimulationRecipeService.class"))
                    return patchWeakStaticField(cn, "cachedRecipeManager", "Lnet/minecraft/world/item/crafting/RecipeManager;", "oalgo$cachedManagerRef");
                if (entryName.equals("io/github/lounode/ae2cs/api/linker/broadcast/networking/BroadcastBandsField.class"))
                    return patchWriteUtfBounded(cn, "writeToPacket", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V", "net/minecraft/network/RegistryFriendlyByteBuf", 64);
                return false;
            case "Aether-Suite-26.4.jar":
                if (entryName.equals("com/aetherteam/aether/world/structurepiece/LargeAercloudChunk.class"))
                    return patchLargeAercloudChunk(cn);
                return false;
            case "AlmostReliable-Suite-26.4.jar":
                if (entryName.equals("com/almostreliable/unified/core/TagReloadHandler.class"))
                    return patchTagReloadHandler(cn);
                return false;
            case "arphex-26.4.jar":
                if (entryName.equals("net/arphex/extras/ExtraProceduresSupport.class"))
                    return patchWeakStaticField(cn, "oalgo$actLevel", "Lnet/minecraft/client/multiplayer/ClientLevel;", "oalgo$actLevelRef");
                return false;
            case "ClientQoL-Suite-26.4.jar":
                if (entryName.equals("com/github/debris/aeqc/util/JeiUtil.class"))
                    return patchClientQoLJeiUtil(cn);
                if (entryName.equals("com/github/debris/aeqc/feat/BookmarkMissing.class"))
                    return patchClientQoLBookmarkMissing(cn);
                return false;
            case "Create-Suite-26.4.jar":
                if (entryName.equals("com/railwayteam/railways/mixin/compat/voicechat/ServerWorldUtilsMixin.class"))
                    return patchAddPseudo(cn);
                if (entryName.equals("com/rae/creatingspace/content/event/DataEventHandler.class"))
                    return patchCreatingSpaceDataEventHandler(cn);
                if (entryName.equals("net/pinkcats/NutUI/menu/Connect/MenuActionPacket.class"))
                    return patchNutUiBoundedPacket(cn);
                if (entryName.equals("net/pinkcats/NutUI/menu/Connect/DataPacket.class"))
                    return patchNutUiBoundedPacket(cn);
                if (entryName.equals("com/simibubi/create/content/decoration/copycat/CopycatBlockClient$WrappedBlockColor.class")
                    || entryName.equals("com/copycatsplus/copycats/neoforge/CopycatClientColors$WrappedBlockColor.class")
                    || entryName.equals("com/copycatsplus/copycats/neoforge/CopycatClientColors$MultiWrappedBlockColor.class"))
                    return patchCopycatWrappedBlockColor(cn);
                if (entryName.equals("com/mrh0/createatomic/index/AtomicIcons.class")) {
                    boolean ch = patchAtomicIcons(cn);
                    if (ch) added.put("com/mrh0/createatomic/index/AtomicIcons$OalgoClient.class", buildAtomicIconsClient(cn));
                    return ch;
                }
                if (entryName.equals("com/mrh0/createatomic/index/AtomicIcons$IconGeometry.class"))
                    return patchAtomicIconsIconGeometry(cn);
                return false;
            case "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar":
                if (entryName.equals("com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper.class"))
                    return patchDhBlockStateWrapper(cn);
                if (entryName.equals("com/seibel/distanthorizons/core/level/DhClientLevel.class"))
                    return patchDhClientLevelIsRendering(cn);
                return false;
            case "Draconic-Suite-26.4.jar":
                if (entryName.equals("com/brandon3055/brandonscore/inventory/BlockToStackHelper.class"))
                    return patchDraconicHarvester(cn);
                if (entryName.equals("com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder.class"))
                    return patchDraconicTileGrinder(cn);
                if (entryName.equals("com/brandon3055/draconicevolution/blocks/PlacedItem.class"))
                    return patchDraconicPlacedItem(cn);
                return false;
            case "EnderIO-Suite-26.4.jar":
                if (entryName.equals("com/enderio/enderio/foundation/recipe/MachineRecipeCaches.class"))
                    return patchGuardDatapackSync(cn, "onRecipesUpdated");
                if (entryName.equals("com/enderio/enderio/content/machines/slicer/SlicerRecipeManager.class"))
                    return patchGuardDatapackSync(cn, "onRecipesUpdated");
                if (entryName.equals("com/enderio/enderio/content/machines/soul_engine/SoulEngineBlockEntity.class"))
                    return patchGuardDatapackSync(cn, "onReload");
                if (entryName.equals("com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity.class"))
                    return patchEnderIoConduitBundle(cn);
                if (entryName.equals("com/enderio/enderio/foundation/network/packets/ServerboundSetGhostSlotPacket.class"))
                    return patchOptionalItemStackCodec(cn);
                if (entryName.equals("com/enderio/enderio/foundation/network/packets/ServerboundSetItemFilterSlotPacket.class"))
                    return patchOptionalItemStackCodec(cn);
                if (entryName.equals("com/enderio/enderio/client/SoundHandler.class"))
                    return patchEnderIoSoundHandler(cn);
                return false;
            case "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar":
                if (entryName.equals("sonar/fluxnetworks/client/ClientCache.class"))
                    return patchFluxClientCache(cn);
                return false;
            case "ForbiddenArcanus-Suite-26.4.jar":
                if (entryName.equals("com/stal111/forbidden_arcanus/OalgoFaSlice03Helper.class")) {
                    if (hasMarker(cn)) return false;
                    added.put("com/stal111/forbidden_arcanus/OalgoFaSlice03ServerHelper.class", buildFaServerHelper(cn));
                    addMarker(cn);
                    return true;
                }
                if (entryName.equals("com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucket.class")
                    || entryName.equals("com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucketItem.class"))
                    return patchFaBucketCaller(cn);
                return false;
            case "FTB-Suite-26.4.jar":
                if (entryName.equals("dev/ftb/mods/ftbquests/block/entity/DetectorBlockEntity.class"))
                    return patchFtbDetectorBlockEntity(cn);
                if (entryName.equals("dev/ftb/mods/ftbquests/quest/QuestLink.class"))
                    return patchWriteUtfBounded(cn, "writeNetData", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V", "net/minecraft/network/RegistryFriendlyByteBuf", 64);
                if (entryName.equals("dev/ftb/mods/ftbquests/quest/task/StructureTask.class"))
                    return patchWriteUtfBounded(cn, "writeNetData", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V", "net/minecraft/network/RegistryFriendlyByteBuf", 1024);
                return false;
            case "goety-3.2.3.jar":
                if (entryName.equals("com/Vivideru/Goety/mixin/JigsawPlacerWindShrineMixin.class"))
                    return patchGoetyWindShrineMixinPrio(cn);
                return false;
            case "Iceberg-Suite-26.4.jar":
                if (entryName.equals("com/anthonyhilyard/iceberg/renderer/CustomItemRenderer.class"))
                    return patchIcebergCustomItemRenderer(cn);
                if (entryName.equals("com/anthonyhilyard/iceberg/util/EntityCollector.class"))
                    return patchIcebergEntityCollector(cn);
                return false;
            case "IronsSpellbooks-Suite-26.4.jar":
                if (entryName.equals("net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity.class"))
                    return patchIronsAbstractDomainEntity(cn);
                if (entryName.equals("mod/azure/azurelib/render/armor/AzArmorRenderer.class"))
                    return patchAzArmorRenderer(cn);
                return false;
            case "JEI-Suite-26.4.jar":
                if (entryName.equals("mezz/jei/common/util/RegistryUtil.class"))
                    return patchJeiRegistryUtil(cn);
                if (entryName.equals("mezz/jei/common/util/ClientCookingFuelRegistryProvider.class"))
                    return patchJeiCookingFuelProvider(cn);
                if (entryName.equals("mezz/jei/neoforge/platform/ModHelper.class"))
                    return patchHashMapToChm(cn, "<init>", "()V");
                if (entryName.equals("mezz/jei/common/util/SafeIngredientUtil.class"))
                    return patchJeiSafeIngredientUtil(cn);
                if (entryName.equals("mezz/jei/common/util/LimitedLogger.class"))
                    return patchHashMapToChm(cn, "<init>", "(Lorg/apache/logging/log4j/Logger;Ljava/time/Duration;)V");
                if (entryName.equals("mezz/jei/library/startup/OalgoJeiAsyncStart.class"))
                    return patchOalgoJeiAsyncStart(cn);
                if (entryName.equals("jeresources/neoforge/JEResources.class"))
                    return patchJerCommandsClientGate(cn);
                return false;
            case "LetsDo-Suite-26.4.jar":
                if (entryName.equals("net/satisfy/foundation/text/SetTextPacket.class"))
                    return patchWriteUtfBounded(cn, "toNetwork", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;Lnet/satisfy/foundation/text/SetTextPacket;)V", "net/minecraft/network/RegistryFriendlyByteBuf", 50);
                return false;
            case "McJty-Suite-26.4.jar":
                if (entryName.equals("mcjty/xnet/OalgoXNetSlice9Helper.class")) {
                    boolean ch = patchMcJtyXNetHelper(cn);
                    if (ch) added.put("mcjty/xnet/OalgoXNetSlice9ClientHelper.class", buildXNetClientHelper());
                    return ch;
                }
                if (entryName.equals("mcjty/xnet/modules/cables/client/CableWorldRenderer.class"))
                    return patchMcJtyCableWorldRenderer(cn);
                return false;
            case "Mekanism-Suite-26.4.jar":
                if (entryName.equals("com/jerry/mekextras/common/network/ExtraPacketHandler.class"))
                    return patchMekExtraPacketHandler(cn);
                return false;
            case "Moogs-Suite-26.4.jar":
                if (entryName.equals("com/finndog/moogs_structures/mixins/neoforge/structures/StructurePoolMixin.class"))
                    return patchMoogsStructurePoolMixin(cn);
                return false;
            case "mowziesmobs-26.4-1.8.2.jar":
                if (entryName.equals("com/bobmowzie/mowziesmobs/client/render/entity/player/GeckoRenderPlayer.class"))
                    return patchMowzieGeckoRenderPlayer(cn);
                return false;
            default:
                return false;
        }
    }

    static Set<String> targetClassesFor(String jarName) {
        return switch (jarName) {
            case "GeckoLib-Suite-26.4.jar" -> Set.of("com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer.class");
            case "Abnormals-Suite-26.4.jar" -> Set.of("com/teamabnormals/environmental/common/levelgen/feature/FallenPineTreeFeature.class");
            case "AlexsCaves-Suite-26.4.jar" -> Set.of("com/github/alexmodguy/alexscaves/server/level/storage/ACWorldData.class");
            case "AE2-Suite-26.4.jar" -> Set.of(
                "com/extendedae_plus/util/storage/InfinityStorageManager.class",
                "com/moakiee/ae2lt/machine/crystalcatalyzer/recipe/CrystalHarvestRecipes.class",
                "me/myogoo/appliedtacz/event/WorkbenchUpgradeRecipeEvents.class",
                "com/moakiee/ae2lt/machine/lightningassembly/recipe/LightningAssemblyRecipeService.class",
                "com/moakiee/ae2lt/machine/lightningchamber/recipe/LightningSimulationRecipeService.class",
                "io/github/lounode/ae2cs/api/linker/broadcast/networking/BroadcastBandsField.class"
            );
            case "Aether-Suite-26.4.jar" -> Set.of("com/aetherteam/aether/world/structurepiece/LargeAercloudChunk.class");
            case "AlmostReliable-Suite-26.4.jar" -> Set.of("com/almostreliable/unified/core/TagReloadHandler.class");
            case "arphex-26.4.jar" -> Set.of("net/arphex/extras/ExtraProceduresSupport.class");
            case "ClientQoL-Suite-26.4.jar" -> Set.of(
                "com/github/debris/aeqc/util/JeiUtil.class",
                "com/github/debris/aeqc/feat/BookmarkMissing.class"
            );
            case "Create-Suite-26.4.jar" -> Set.of(
                "com/railwayteam/railways/mixin/compat/voicechat/ServerWorldUtilsMixin.class",
                "com/rae/creatingspace/content/event/DataEventHandler.class",
                "net/pinkcats/NutUI/menu/Connect/MenuActionPacket.class",
                "net/pinkcats/NutUI/menu/Connect/DataPacket.class",
                "com/simibubi/create/content/decoration/copycat/CopycatBlockClient$WrappedBlockColor.class",
                "com/copycatsplus/copycats/neoforge/CopycatClientColors$WrappedBlockColor.class",
                "com/copycatsplus/copycats/neoforge/CopycatClientColors$MultiWrappedBlockColor.class",
                "com/mrh0/createatomic/index/AtomicIcons.class",
                "com/mrh0/createatomic/index/AtomicIcons$IconGeometry.class"
            );
            case "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar" -> Set.of(
                "com/seibel/distanthorizons/common/wrappers/block/BlockStateWrapper.class",
                "com/seibel/distanthorizons/core/level/DhClientLevel.class"
            );
            case "Draconic-Suite-26.4.jar" -> Set.of(
                "com/brandon3055/brandonscore/inventory/BlockToStackHelper.class",
                "com/brandon3055/draconicevolution/blocks/tileentity/TileGrinder.class",
                "com/brandon3055/draconicevolution/blocks/PlacedItem.class"
            );
            case "EnderIO-Suite-26.4.jar" -> Set.of(
                "com/enderio/enderio/foundation/recipe/MachineRecipeCaches.class",
                "com/enderio/enderio/content/machines/slicer/SlicerRecipeManager.class",
                "com/enderio/enderio/content/machines/soul_engine/SoulEngineBlockEntity.class",
                "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity.class",
                "com/enderio/enderio/foundation/network/packets/ServerboundSetGhostSlotPacket.class",
                "com/enderio/enderio/foundation/network/packets/ServerboundSetItemFilterSlotPacket.class",
                "com/enderio/enderio/client/SoundHandler.class"
            );
            case "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar" -> Set.of("sonar/fluxnetworks/client/ClientCache.class");
            case "ForbiddenArcanus-Suite-26.4.jar" -> Set.of(
                "com/stal111/forbidden_arcanus/OalgoFaSlice03Helper.class",
                "com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucket.class",
                "com/stal111/forbidden_arcanus/common/item/bucket/CapacityBucketItem.class"
            );
            case "FTB-Suite-26.4.jar" -> Set.of(
                "dev/ftb/mods/ftbquests/block/entity/DetectorBlockEntity.class",
                "dev/ftb/mods/ftbquests/quest/QuestLink.class",
                "dev/ftb/mods/ftbquests/quest/task/StructureTask.class"
            );
            case "goety-3.2.3.jar" -> Set.of("com/Vivideru/Goety/mixin/JigsawPlacerWindShrineMixin.class");
            case "Iceberg-Suite-26.4.jar" -> Set.of(
                "com/anthonyhilyard/iceberg/renderer/CustomItemRenderer.class",
                "com/anthonyhilyard/iceberg/util/EntityCollector.class"
            );
            case "IronsSpellbooks-Suite-26.4.jar" -> Set.of(
                "net/acetheeldritchking/aces_spell_utils/entity/spells/AbstractDomainEntity.class",
                "mod/azure/azurelib/render/armor/AzArmorRenderer.class"
            );
            case "JEI-Suite-26.4.jar" -> Set.of(
                "mezz/jei/common/util/RegistryUtil.class",
                "mezz/jei/common/util/ClientCookingFuelRegistryProvider.class",
                "mezz/jei/neoforge/platform/ModHelper.class",
                "mezz/jei/common/util/SafeIngredientUtil.class",
                "mezz/jei/common/util/LimitedLogger.class",
                "mezz/jei/library/startup/OalgoJeiAsyncStart.class",
                "jeresources/neoforge/JEResources.class"
            );
            case "LetsDo-Suite-26.4.jar" -> Set.of("net/satisfy/foundation/text/SetTextPacket.class");
            case "McJty-Suite-26.4.jar" -> Set.of(
                "mcjty/xnet/OalgoXNetSlice9Helper.class",
                "mcjty/xnet/modules/cables/client/CableWorldRenderer.class"
            );
            case "Mekanism-Suite-26.4.jar" -> Set.of("com/jerry/mekextras/common/network/ExtraPacketHandler.class");
            case "Moogs-Suite-26.4.jar" -> Set.of("com/finndog/moogs_structures/mixins/neoforge/structures/StructurePoolMixin.class");
            case "mowziesmobs-26.4-1.8.2.jar" -> Set.of("com/bobmowzie/mowziesmobs/client/render/entity/player/GeckoRenderPlayer.class");
            default -> Set.of();
        };
    }

    static boolean isSigEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchW2Opt3 <--check|--apply> <jar> [<jar> ...]");
            System.exit(2);
        }
        boolean apply = "--apply".equals(args[0]);
        boolean check = "--check".equals(args[0]);
        if (!apply && !check) System.exit(2);

        int pendingJars = 0;
        for (int idx = 1; idx < args.length; idx++) {
            Path jarPath = Path.of(args[idx]);
            String jarName = jarPath.getFileName().toString();
            Set<String> targets = targetClassesFor(jarName);
            if (targets.isEmpty()) continue;

            Map<String, byte[]> modified = new LinkedHashMap<>();
            Map<String, byte[]> added = new LinkedHashMap<>();
            try (ZipFile zf = new ZipFile(jarPath.toFile())) {
                for (String cls : targets) {
                    ZipEntry ze = zf.getEntry(cls);
                    if (ze == null) continue;
                    byte[] raw;
                    try (InputStream is = zf.getInputStream(ze)) {
                        raw = is.readAllBytes();
                    }
                    ClassReader cr = new ClassReader(raw);
                    ClassNode cn = new ClassNode();
                    cr.accept(cn, 0);
                    if (transform(jarName, cls, cn, added)) {
                        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES!)
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(cw);
                        byte[] out = cw.toByteArray();
                        verifyClassBytes(out, jarName + "!" + cls);
                        modified.put(cls, out);
                    }
                }
            }

            if (modified.isEmpty() && added.isEmpty()) {
                System.out.println("ASM " + jarName + ": APPLIED (0 pending)");
                continue;
            }
            if (check) {
                System.out.println("ASM " + jarName + ": PENDING (" + modified.size() + " mod, " + added.size() + " add)");
                pendingJars++;
                continue;
            }

            Path tmp = jarPath.resolveSibling(jarName + ".oalgo_asm_tmp");
            Set<String> written = new HashSet<>();
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String enName = ze.getName();
                    if (isSigEntry(enName)) continue;
                    written.add(enName);
                    byte[] data = modified.get(enName);
                    if (data == null) data = added.get(enName);
                    if (data == null) {
                        try (InputStream is = zin.getInputStream(ze)) {
                            data = is.readAllBytes();
                        }
                    }
                    ZipEntry outZe = new ZipEntry(enName);
                    outZe.setTime(ze.getTime());
                    String low = enName.toLowerCase(Locale.ROOT);
                    boolean store = ze.isDirectory() || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"))
                        || ze.getMethod() == ZipEntry.STORED;
                    if (store) {
                        outZe.setMethod(ZipEntry.STORED);
                        outZe.setSize(data.length);
                        outZe.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        outZe.setCrc(crc.getValue());
                    } else {
                        outZe.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outZe);
                    if (data.length > 0) zout.write(data);
                    zout.closeEntry();
                }
                for (Map.Entry<String, byte[]> ae : added.entrySet()) {
                    if (written.contains(ae.getKey())) continue;
                    ZipEntry outZe = new ZipEntry(ae.getKey());
                    outZe.setTime(1767225600000L);
                    outZe.setMethod(ZipEntry.DEFLATED);
                    zout.putNextEntry(outZe);
                    zout.write(ae.getValue());
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM " + jarName + ": PATCHED (" + modified.size() + " mod, " + added.size() + " add)");
        }
        if (check && pendingJars > 0) System.exit(1);
    }
}
"""


def collect_target_jars(target: Path) -> list[Path]:
    if target.is_file():
        if target.name in TARGET_JARS:
            return [target]
        return []
    if target.is_dir():
        found = []
        for jname in TARGET_JARS:
            p = target / jname
            if p.is_file():
                found.append(p)
        return found
    return []


def run_java_asm(mode_flag: str, jars: list[Path], asm_dir: Path | None) -> int:
    if not jars:
        return 0
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_w2_opt3_") as td:
        tdir = Path(td)
        src = tdir / "PatchW2Opt3.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([str(javac_exe), "-cp", asm_cp, str(src)], check=True)
        cmd = [str(java_exe), "-cp", f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}", "PatchW2Opt3", mode_flag]
        cmd.extend(str(j) for j in jars)
        r = subprocess.run(cmd)
        return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave-2 OPT-3 rapid-response A-M JAR patcher (MC 26.4 / Java 25).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", metavar="JAR_OR_DIR", help="Verify patch status (read-only; exit 0 if applied, 1 if pending)")
    g.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patches idempotently in place")
    ap.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args()

    target = Path(args.check or args.apply)
    if not target.exists():
        print(f"ERROR: path not found: {target}", file=sys.stderr)
        return 2

    jars = collect_target_jars(target)
    if not jars:
        print(f"ERROR: no matching OPT-3 target JARs under {target}", file=sys.stderr)
        return 2

    if args.check:
        rc_asm = run_java_asm("--check", jars, args.asm_dir)
        pending_res = 0
        for jp in jars:
            pend, cnt = patch_resources(jp, apply_mode=False)
            if pend:
                print(f"RES {jp.name}: PENDING ({cnt} entries)")
                pending_res += 1
            else:
                print(f"RES {jp.name}: APPLIED")
        if rc_asm != 0 or pending_res > 0:
            return 1
        print(f"OK: all {len(jars)} OPT-3 target JAR(s) fully patched.")
        return 0

    rc_asm = run_java_asm("--apply", jars, args.asm_dir)
    if rc_asm != 0:
        return rc_asm
    for jp in jars:
        changed, cnt = patch_resources(jp, apply_mode=True)
        if changed:
            print(f"RES {jp.name}: PATCHED ({cnt} entries)")
        verify_zip_integrity(jp)
    print(f"DONE: processed {len(jars)} OPT-3 target JAR(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
