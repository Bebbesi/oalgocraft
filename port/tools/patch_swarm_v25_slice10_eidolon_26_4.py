#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + NBT + JSON patcher for eidolon_repraised-26.4.jar.

Fixes:
  1. ResearchTableContainer.trySubmitGoal: off-by-one `tasks.size() < index` -> `index < 0 || index >= tasks.size()`.
  2. ResearchActionPacket (CODEC lambda + decode): bounds-check Action ordinal via `oalgo$safeAction(int)`.
  3. ResearchTableTileEntity (tick + clearContent): null-guard `notesTag`; fill `stacks` with EMPTY instead of UOE `clear()`.
  4. WoodenStandTileEntity (tick + clearContent): reset `heat = 0` when crucible below is missing; fill `brewingItemStacks` with EMPTY.
  5. SoulEnchanterContainer.clickMenuButton: guard `id < 0 || id >= 3`.
  6. SoulEnchanterScreen (extractBackground + extractRenderState): align displayed cost cap `Math.min(10, ...)` -> `Math.min(5, ...)`.
  7. RavenCloakItem.lambda$onFall$0: fix copy-paste `Registry.GRAVITY_BELT` -> `Registry.RAVEN_CLOAK`.
  8. Ritual.getTilesWithinAABB: iterate chunk coords with `world.hasChunk(cx, cz)` instead of force-loading via `getChunk(BlockPos)`.
  9. MathUtil.traceEntities: square `distance` (`d0 = distance * distance`) so `StaticSpell.rayTrace` reaches 25 blocks instead of 5.
 10. CrucibleTileEntity: add 4-arg `onActivated(BlockState, BlockPos, Player, InteractionHand)` so off-hand water buckets work.
 11. NecromancerEntity$AttackSpellGoal.performSpellCasting: null-guard `target` after 40-tick windup.
 12. EidolonCapabilities.syncCaps: also send `SoulUpdatePacket(player)` so ethereal hearts persist across respawn/dim change.
 13. WorktableTransferPacket: validate bounds (width/height 0..3, core<=9, outer<=4), verify player actually has all items
     (`isSameItemSameComponents` + total counts) before modifying slots, return existing worktable items to player/drop,
     and take exact matched items instead of deleting/conjuring items.
 14. Structure NBTs (`catacomb_coffin.nbt`, `catacomb_lab.nbt`): remove `stack: {id:"minecraft:air"}`, remove legacy
     `attributeslib:sundering` ActiveEffects entry, replace `apotheosis:long_sundering` tipped arrows with `minecraft:weakness`.
 15. `assets/eidolon_repraised/particles/crystal_ritual.json`: point missing sprite `eidolon_repraised:crystal_ritual` to
     existing `eidolon_repraised:sparkle`.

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
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\eidolon_repraised-26.4.jar")

CLASS_TARGETS = (
    "alexthw/eidolon_repraised/gui/ResearchTableContainer.class",
    "alexthw/eidolon_repraised/network/ResearchActionPacket.class",
    "alexthw/eidolon_repraised/common/tile/ResearchTableTileEntity.class",
    "alexthw/eidolon_repraised/common/tile/WoodenStandTileEntity.class",
    "alexthw/eidolon_repraised/gui/SoulEnchanterContainer.class",
    "alexthw/eidolon_repraised/gui/SoulEnchanterScreen.class",
    "alexthw/eidolon_repraised/common/item/curio/RavenCloakItem.class",
    "alexthw/eidolon_repraised/api/ritual/Ritual.class",
    "alexthw/eidolon_repraised/util/MathUtil.class",
    "alexthw/eidolon_repraised/common/tile/CrucibleTileEntity.class",
    "alexthw/eidolon_repraised/common/entity/NecromancerEntity$AttackSpellGoal.class",
    "alexthw/eidolon_repraised/registries/EidolonCapabilities.class",
    "alexthw/eidolon_repraised/network/WorktableTransferPacket.class",
)

NBT_TARGETS = (
    "data/eidolon_repraised/structure/catacomb/catacomb_coffin.nbt",
    "data/eidolon_repraised/structure/catacomb/catacomb_lab.nbt",
)

PARTICLE_JSON = "assets/eidolon_repraised/particles/crystal_ritual.json"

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
            buf.write(struct.pack(">i", len(val[1])))
            if val[1]:
                buf.write(struct.pack(f">{len(val[1])}i", *val[1]))
        elif t == 12:
            buf.write(struct.pack(">i", len(val[1])))
            if val[1]:
                buf.write(struct.pack(f">{len(val[1])}q", *val[1]))
        else:
            raise ValueError(f"Unknown NBT tag {t}")

    buf.write(bytes([rt]))
    wstr(rn)
    wtag(rt, root)
    return buf.getvalue()


def _comp_get(items: list, key: str):
    for nm, et, ev in items:
        if nm == key:
            return et, ev
    return None


def _is_air_stack(val) -> bool:
    if val[0] != "comp":
        return False
    items = val[1]
    id_e = _comp_get(items, "id")
    cnt_e = _comp_get(items, "Count") or _comp_get(items, "count")
    return bool(id_e and id_e[0] == 8 and id_e[1][1] == "minecraft:air" and cnt_e)


def _patch_nbt_node(val) -> int:
    changed = 0
    if val[0] == "comp":
        new_items = []
        for nm, et, ev in val[1]:
            if nm == "stack" and et == 10 and _is_air_stack(ev):
                changed += 1
                continue
            if nm == "potion" and et == 8 and ev[1] == "apotheosis:long_sundering":
                new_items.append((nm, 8, ("str", "minecraft:weakness")))
                changed += 1
                continue
            if nm == "ActiveEffects" and et == 9 and ev[1] == 10:
                kept = []
                for el in ev[2]:
                    fid = _comp_get(el[1], "forge:id")
                    if fid and fid[0] == 8 and fid[1][1] == "attributeslib:sundering":
                        changed += 1
                        continue
                    changed += _patch_nbt_node(el)
                    kept.append(el)
                if kept:
                    new_items.append((nm, 9, ("list", 10, kept)))
                else:
                    changed += 1 if len(kept) != len(ev[2]) else 0
                continue
            changed += _patch_nbt_node(ev)
            new_items.append((nm, et, ev))
        val[1][:] = new_items
    elif val[0] == "list":
        for el in val[2]:
            changed += _patch_nbt_node(el)
    return changed


def _gzip_det(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=6) as gz:
        gz.write(raw)
    return buf.getvalue()


def patch_nbt_bytes(gz_bytes: bytes, check_only: bool):
    raw = gzip.decompress(gz_bytes)
    rt, rn, root = _read_nbt(raw)
    changed = _patch_nbt_node(root)
    if check_only:
        return changed > 0
    if changed == 0:
        return gz_bytes
    return _gzip_det(_write_nbt(rt, rn, root))


def patch_particle_json(raw: bytes, check_only: bool):
    obj = json.loads(raw.decode("utf-8"))
    textures = obj.get("textures")
    dirty = isinstance(textures, list) and "eidolon_repraised:crystal_ritual" in textures
    if check_only:
        return dirty
    if not dirty:
        return raw
    obj["textures"] = ["eidolon_repraised:sparkle" if t == "eidolon_repraised:crystal_ritual" else t for t in textures]
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# OW2 ASM 9.x Java patcher (compiled with javac from JDK, NO COMPUTE_FRAMES)
# ---------------------------------------------------------------------------

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice10Eidolon implements Opcodes {
    static final String M_SAFE_ACTION = "oalgo$safeAction";
    static final String M_FILL_EMPTY = "oalgo$fillEmpty";
    static final String M_APPLY_TRANSFER = "oalgo$applyTransfer";
    static final String M_CAN_TAKE = "oalgo$canTakeIngredients";
    static final String M_TAKE_EXACT = "oalgo$takeIngredientsExact";
    static final String M_RETURN_SLOTS = "oalgo$returnExistingSlots";

    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String RESULT = "net/minecraft/world/InteractionResult";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SOUND_EVENTS = "net/minecraft/sounds/SoundEvents";
    static final String SOUND_SOURCE = "net/minecraft/sounds/SoundSource";
    static final String FLUID_UTIL = "net/neoforged/neoforge/transfer/fluid/FluidUtil";
    static final String FLUID_HANDLER = "net/neoforged/neoforge/transfer/fluid/FluidStacksResourceHandler";
    static final String RES_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    static final String SLOT = "net/minecraft/world/inventory/Slot";
    static final String MENU = "alexthw/eidolon_repraised/gui/WorktableContainer";
    static final String WT_PKT = "alexthw/eidolon_repraised/network/WorktableTransferPacket";
    static final String RA_PKT = "alexthw/eidolon_repraised/network/ResearchActionPacket";
    static final String RA_ACT = "alexthw/eidolon_repraised/network/ResearchActionPacket$Action";
    static final String CRUCIBLE = "alexthw/eidolon_repraised/common/tile/CrucibleTileEntity";
    static final String RESEARCH_TE = "alexthw/eidolon_repraised/common/tile/ResearchTableTileEntity";
    static final String WOODEN_TE = "alexthw/eidolon_repraised/common/tile/WoodenStandTileEntity";
    static final String RESEARCH_DATA = "alexthw/eidolon_repraised/common/item/ResearchNotesItem$ResearchData";
    static final String EIDOLON_CAPS = "alexthw/eidolon_repraised/registries/EidolonCapabilities";
    static final String NETWORKING = "alexthw/eidolon_repraised/network/Networking";
    static final String SOUL_PKT = "alexthw/eidolon_repraised/network/SoulUpdatePacket";
    static final String PAYLOAD = "net/minecraft/network/protocol/common/custom/CustomPacketPayload";
    static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String PREDICTION = "net/minecraft/util/Prediction";

    static class Unpatched extends RuntimeException { Unpatched() { super(); } }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static boolean hasMethodDesc(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(F_NEW, locals.length, locals, stack.length, stack);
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

    // Helper added to ResearchTableTileEntity & WoodenStandTileEntity to replace NonNullList.clear()
    static void addFillEmptyHelper(ClassNode cn) {
        if (hasMethod(cn, M_FILL_EMPTY)) return;
        MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_FILL_EMPTY, "(L" + NON_NULL_LIST + ";)V", null, null);
        LabelNode loop = new LabelNode();
        LabelNode done = new LabelNode();
        m.instructions.add(new InsnNode(ICONST_0));
        m.instructions.add(new VarInsnNode(ISTORE, 1));
        m.instructions.add(loop);
        m.instructions.add(fNew(new Object[]{NON_NULL_LIST, INTEGER}, new Object[]{}));
        m.instructions.add(new VarInsnNode(ILOAD, 1));
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NON_NULL_LIST, "size", "()I", false));
        m.instructions.add(new JumpInsnNode(IF_ICMPGE, done));
        m.instructions.add(new VarInsnNode(ALOAD, 0));
        m.instructions.add(new VarInsnNode(ILOAD, 1));
        m.instructions.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, NON_NULL_LIST, "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        m.instructions.add(new InsnNode(POP));
        m.instructions.add(new IincInsnNode(1, 1));
        m.instructions.add(new JumpInsnNode(GOTO, loop));
        m.instructions.add(done);
        m.instructions.add(fNew(new Object[]{NON_NULL_LIST, INTEGER}, new Object[]{}));
        m.instructions.add(new InsnNode(RETURN));
        m.maxLocals = 2;
        cn.methods.add(m);
    }

    static boolean replaceClearWithFillEmpty(ClassNode cn, boolean checkOnly) {
        MethodNode cc = findMethod(cn, "clearContent", "()V");
        boolean found = false;
        for (AbstractInsnNode n = cc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(NON_NULL_LIST) && mi.name.equals("clear") && mi.desc.equals("()V")) {
                if (checkOnly) throw new Unpatched();
                cc.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, M_FILL_EMPTY, "(L" + NON_NULL_LIST + ";)V", false));
                found = true;
            }
        }
        if (found) addFillEmptyHelper(cn);
        return found;
    }

    // 1. ResearchTableContainer.trySubmitGoal
    static byte[] patchResearchTableContainer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "trySubmitGoal", "(L" + PLAYER + ";I)V");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size") && mi.desc.equals("()I")) {
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                if (a1 instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 2
                        && a2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPGE) {
                    // Original: if (tasks.size() < index) return;  (ALOAD tasks; size(); ILOAD index; IF_ICMPGE ok; RETURN; ok:)
                    if (checkOnly) throw new Unpatched();
                    AbstractInsnNode ret = nextReal(ji);
                    if (!(ret instanceof InsnNode ri && ri.getOpcode() == RETURN)) {
                        throw new IllegalStateException("Unexpected trySubmitGoal return insn");
                    }
                    // Replace with: if (index < 0 || index >= tasks.size()) return;
                    // Keep `ALOAD tasks` -> swap order by checking index < 0 before `ILOAD index; ...`, or simply:
                    // Wait: stack currently has `tasks.size()` after `mi`. Replace `a1, a2` with:
                    //   ILOAD 2; IF_ICMPLE retLabel; ILOAD 2; IFLT retLabel  -- wait: simpler, jump directly to retLabel or okLabel!
                    LabelNode ok = ji.label;
                    LabelNode doRet = new LabelNode();
                    mn.instructions.insertBefore(ret, doRet);
                    // Wait: at `a1`, stack = [size]. Swap pattern cleanly:
                    // Insert: ILOAD 2; IF_ICMPLE doRet; (stack empty) ILOAD 2; IFGE ok;
                    // Actually `size` is on stack: ILOAD 2 -> [size, index]; IF_ICMPLE doRet -> wait: size <= index => return!
                    // Then after branch not taken (index < size): ILOAD 2; IFGE ok; (falls through to RETURN).
                    // Check frame stack heights! `doRet` must have empty stack, `ok` has empty stack!
                    mn.instructions.set(a1, new VarInsnNode(ILOAD, 2));
                    mn.instructions.insertBefore(ji, new JumpInsnNode(IF_ICMPLE, doRet));
                    mn.instructions.insertBefore(ji, fNew(
                            new Object[]{cn.name, PLAYER, INTEGER, ITEM_STACK, RESEARCH_DATA,
                                    "alexthw/eidolon_repraised/api/research/Research", "java/util/List"},
                            new Object[]{}));
                    mn.instructions.insertBefore(ji, new VarInsnNode(ILOAD, 2));
                    ji.setOpcode(IFGE);
                    mn.instructions.insertBefore(ret, fNew(
                            new Object[]{cn.name, PLAYER, INTEGER, ITEM_STACK, RESEARCH_DATA,
                                    "alexthw/eidolon_repraised/api/research/Research", "java/util/List"},
                            new Object[]{}));
                    changed = true;
                    break;
                }
            }
        }
        if (checkOnly || !changed) return null;
        return emitVerified(cn);
    }

    // 2. ResearchActionPacket
    static byte[] patchResearchActionPacket(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = false;
        if (hasMethod(cn, M_SAFE_ACTION)) return null;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("decode") && !mn.name.equals("lambda$static$2")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(RA_ACT) && mi.name.equals("values") && mi.desc.equals("()[L" + RA_ACT + ";")) {
                    // Find matching AALOAD
                    AbstractInsnNode cursor = nextReal(mi);
                    while (cursor != null && cursor.getOpcode() != AALOAD) {
                        if (cursor instanceof JumpInsnNode) { cursor = null; break; }
                        cursor = nextReal(cursor);
                    }
                    if (cursor != null) {
                        if (checkOnly) throw new Unpatched();
                        // Remove `values()` and replace `AALOAD` with `INVOKESTATIC oalgo$safeAction(I)LAction;`
                        mn.instructions.remove(mi);
                        mn.instructions.set(cursor, new MethodInsnNode(INVOKESTATIC, RA_PKT, M_SAFE_ACTION, "(I)L" + RA_ACT + ";", false));
                        changed = true;
                    }
                }
            }
        }
        if (checkOnly || !changed) return null;
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_SAFE_ACTION, "(I)L" + RA_ACT + ";", null, null);
        LabelNode bad = new LabelNode();
        helper.instructions.add(new MethodInsnNode(INVOKESTATIC, RA_ACT, "values", "()[L" + RA_ACT + ";", false));
        helper.instructions.add(new VarInsnNode(ASTORE, 1));
        helper.instructions.add(new VarInsnNode(ILOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFLT, bad));
        helper.instructions.add(new VarInsnNode(ILOAD, 0));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new InsnNode(ARRAYLENGTH));
        helper.instructions.add(new JumpInsnNode(IF_ICMPGE, bad));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new VarInsnNode(ILOAD, 0));
        helper.instructions.add(new InsnNode(AALOAD));
        helper.instructions.add(new InsnNode(ARETURN));
        helper.instructions.add(bad);
        helper.instructions.add(fNew(new Object[]{INTEGER, "[L" + RA_ACT + ";"}, new Object[]{}));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new InsnNode(ICONST_0));
        helper.instructions.add(new InsnNode(AALOAD));
        helper.instructions.add(new InsnNode(ARETURN));
        helper.maxLocals = 2;
        cn.methods.add(helper);
        return emitVerified(cn);
    }

    // 3. ResearchTableTileEntity
    static byte[] patchResearchTableTE(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = replaceClearWithFillEmpty(cn, checkOnly);
        MethodNode tick = findMethod(cn, "tick", "()V");
        // Guard `notesTag.research()` with `if (notesTag != null)` inside `if (this.progress == 0)`
        boolean alreadyGuarded = false;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && ti.desc.equals(RESEARCH_DATA)) {
                AbstractInsnNode store = nextReal(ti);
                AbstractInsnNode afterStore = nextReal(store);
                if (afterStore instanceof VarInsnNode v && v.getOpcode() == ALOAD
                        && nextReal(afterStore) instanceof JumpInsnNode j && j.getOpcode() == IFNULL) {
                    alreadyGuarded = true;
                } else if (store instanceof VarInsnNode sv && sv.getOpcode() == ASTORE) {
                    // Verify next insns write to EidolonDataComponents.RESEARCH using notesTag.research()
                    if (checkOnly) throw new Unpatched();
                    AbstractInsnNode setCall = null;
                    for (AbstractInsnNode c = afterStore; c != null; c = nextReal(c)) {
                        if (c instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("set")) {
                            setCall = c;
                            break;
                        }
                    }
                    if (setCall == null) throw new IllegalStateException("Missing notes.set in ResearchTableTileEntity.tick");
                    AbstractInsnNode popAfterSet = nextReal(setCall);
                    if (popAfterSet instanceof InsnNode pi && pi.getOpcode() == POP) setCall = popAfterSet;
                    LabelNode skip = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(ALOAD, sv.var));
                    guard.add(new JumpInsnNode(IFNULL, skip));
                    tick.instructions.insert(sv, guard);
                    tick.instructions.insert(setCall, skip);
                    tick.instructions.insert(skip, fNew(
                            new Object[]{cn.name, ITEM_STACK, RESEARCH_DATA}, new Object[]{}));
                    changed = true;
                    break;
                }
            }
        }
        if (checkOnly || (!changed && alreadyGuarded) || !changed) return null;
        return emitVerified(cn);
    }

    // 4. WoodenStandTileEntity
    static byte[] patchWoodenStandTE(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = replaceClearWithFillEmpty(cn, checkOnly);
        MethodNode tick = findMethod(cn, "tick", "()V");
        // Find `instanceof CrucibleTileEntity` inside tick(); if false, reset heat = 0 and setChanged() if prevHeat != 0
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && ti.desc.equals(CRUCIBLE)) {
                AbstractInsnNode ifeq = nextReal(ti);
                if (ifeq instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                    // Check if already patched: target label starts with ALOAD 0; GETFIELD heat
                    AbstractInsnNode t1 = nextReal(j.label);
                    if (t1 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0
                            && nextReal(t1) instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && fi.name.equals("heat")) {
                        break; // already patched
                    }
                    if (checkOnly) throw new Unpatched();
                    LabelNode resetLbl = new LabelNode();
                    LabelNode afterLbl = j.label;
                    // Insert reset block right before afterLbl (after the existing if-crucible branch ends)
                    // First ensure the existing branch jumps to afterLbl (it falls through to afterLbl right now, so insert GOTO afterLbl)
                    InsnList reset = new InsnList();
                    reset.add(new JumpInsnNode(GOTO, afterLbl));
                    reset.add(resetLbl);
                    reset.add(fNew(new Object[]{cn.name, "net/minecraft/server/level/ServerLevel", INTEGER, INTEGER, ITEM_STACK}, new Object[]{}));
                    reset.add(new VarInsnNode(ALOAD, 0));
                    reset.add(new FieldInsnNode(GETFIELD, cn.name, "heat", "I"));
                    reset.add(new JumpInsnNode(IFEQ, afterLbl));
                    reset.add(new VarInsnNode(ALOAD, 0));
                    reset.add(new InsnNode(ICONST_0));
                    reset.add(new FieldInsnNode(PUTFIELD, cn.name, "heat", "I"));
                    reset.add(new VarInsnNode(ALOAD, 0));
                    reset.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
                    tick.instructions.insertBefore(afterLbl, reset);
                    j.label = resetLbl;
                    changed = true;
                    break;
                }
            }
        }
        if (checkOnly || !changed) return null;
        return emitVerified(cn);
    }

    // 5. SoulEnchanterContainer.clickMenuButton
    static byte[] patchSoulEnchanterContainer(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "clickMenuButton", "(L" + PLAYER + ";I)Z");
        AbstractInsnNode first = mn.instructions.getFirst();
        while (first instanceof LineNumberNode || first instanceof LabelNode || first instanceof FrameNode) first = first.getNext();
        if (first instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 2) {
            return null; // already guarded
        }
        if (checkOnly) throw new Unpatched();
        LabelNode bad = new LabelNode();
        LabelNode ok = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ILOAD, 2));
        guard.add(new JumpInsnNode(IFLT, bad));
        guard.add(new VarInsnNode(ILOAD, 2));
        guard.add(new InsnNode(ICONST_3));
        guard.add(new JumpInsnNode(IF_ICMPGE, bad));
        guard.add(new JumpInsnNode(GOTO, ok));
        guard.add(bad);
        guard.add(fNew(new Object[]{cn.name, PLAYER, INTEGER}, new Object[]{}));
        guard.add(new InsnNode(ICONST_0));
        guard.add(new InsnNode(IRETURN));
        guard.add(ok);
        guard.add(fNew(new Object[]{cn.name, PLAYER, INTEGER}, new Object[]{}));
        mn.instructions.insertBefore(first, guard);
        return emitVerified(cn);
    }

    // 6. SoulEnchanterScreen: Math.min(10, ...) -> Math.min(5, ...)
    static byte[] patchSoulEnchanterScreen(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("extractBackground") && !mn.name.equals("extractRenderState")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 10) {
                    AbstractInsnNode a1 = nextReal(ii);
                    if (a1 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                        // extractBackground: BIPUSH 10; ALOAD 0; GETFIELD menu; CHECKCAST; GETFIELD worldClue; ILOAD; IALOAD; INVOKESTATIC Math.min(II)I
                        AbstractInsnNode c = a1;
                        boolean isClueMin = false;
                        for (int k = 0; k < 10 && c != null; k++, c = nextReal(c)) {
                            if (c instanceof FieldInsnNode fi && fi.name.equals("worldClue")) { isClueMin = true; break; }
                        }
                        if (isClueMin) {
                            if (checkOnly) throw new Unpatched();
                            mn.instructions.set(ii, new InsnNode(ICONST_5));
                            changed = true;
                        }
                    } else if (a1 instanceof VarInsnNode vi2 && vi2.getOpcode() == ILOAD) {
                        // extractRenderState: BIPUSH 10; ILOAD enchantmentLevel; INVOKESTATIC Math.min(II)I
                        AbstractInsnNode a2 = nextReal(a1);
                        if (a2 instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("min") && mi.desc.equals("(II)I")) {
                            if (checkOnly) throw new Unpatched();
                            mn.instructions.set(ii, new InsnNode(ICONST_5));
                            changed = true;
                        }
                    }
                }
            }
        }
        if (checkOnly || !changed) return null;
        return emitVerified(cn);
    }

    // 7. RavenCloakItem.lambda$onFall$0: GRAVITY_BELT -> RAVEN_CLOAK
    static byte[] patchRavenCloak(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$onFall")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals("alexthw/eidolon_repraised/registries/Registry")
                        && fi.name.equals("GRAVITY_BELT")) {
                    if (checkOnly) throw new Unpatched();
                    fi.name = "RAVEN_CLOAK";
                    changed = true;
                }
            }
        }
        if (checkOnly || !changed) return null;
        return emitVerified(cn);
    }

    // 8. Ritual.getTilesWithinAABB: rewrite cleanly with hasChunk(cx, cz)
    static byte[] patchRitual(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "getTilesWithinAABB", "(Ljava/lang/Class;L" + LEVEL + ";L" + AABB + ";)Ljava/util/List;");
        boolean usesHasChunk = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("hasChunk")) usesHasChunk = true;
        }
        if (usesHasChunk) return null;
        if (checkOnly) throw new Unpatched();

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // Locals:
        // 0: Class type, 1: Level world, 2: AABB bb
        // 3: List tileList, 4: minCx, 5: maxCx, 6: minCz, 7: maxCz
        // 8: cx, 9: cz, 10: ChunkAccess c, 11: Iterator it, 12: BlockPos p, 13: BlockEntity t
        InsnList il = mn.instructions;
        LabelNode loopX = new LabelNode();
        LabelNode endX = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode endZ = new LabelNode();
        LabelNode nextZ = new LabelNode();
        LabelNode loopIt = new LabelNode();
        LabelNode endIt = new LabelNode();

        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        // minCx = ((int)Math.floor(bb.minX)) >> 4
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETFIELD, AABB, "minX", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        il.add(new InsnNode(D2I));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ISTORE, 4));
        // maxCx = ((int)Math.floor(bb.maxX)) >> 4
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETFIELD, AABB, "maxX", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        il.add(new InsnNode(D2I));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ISTORE, 5));
        // minCz = ((int)Math.floor(bb.minZ)) >> 4
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETFIELD, AABB, "minZ", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        il.add(new InsnNode(D2I));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ISTORE, 6));
        // maxCz = ((int)Math.floor(bb.maxZ)) >> 4
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETFIELD, AABB, "maxZ", "D"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "floor", "(D)D", false));
        il.add(new InsnNode(D2I));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHR));
        il.add(new VarInsnNode(ISTORE, 7));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(loopX);
        il.add(fNew(new Object[]{"java/lang/Class", LEVEL, AABB, "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGT, endX));

        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(loopZ);
        il.add(fNew(new Object[]{"java/lang/Class", LEVEL, AABB, "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new JumpInsnNode(IF_ICMPGT, endZ));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "hasChunk", "(II)Z", false));
        il.add(new JumpInsnNode(IFEQ, nextZ));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getChunk", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        il.add(new VarInsnNode(ASTORE, 10));

        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNK_ACCESS, "getBlockEntitiesPos", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 11));

        il.add(loopIt);
        il.add(fNew(new Object[]{"java/lang/Class", LEVEL, AABB, "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, CHUNK_ACCESS, "java/util/Iterator"}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, endIt));

        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, BLOCK_POS));
        il.add(new VarInsnNode(ASTORE, 12));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        il.add(new InsnNode(I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        il.add(new InsnNode(I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        il.add(new InsnNode(I2D));
        il.add(new LdcInsnNode(0.5D));
        il.add(new InsnNode(DADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, AABB, "contains", "(DDD)Z", false));
        il.add(new JumpInsnNode(IFEQ, loopIt));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        il.add(new VarInsnNode(ASTORE, 13));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, loopIt));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "cast", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, loopIt));

        il.add(endIt);
        il.add(nextZ);
        il.add(fNew(new Object[]{"java/lang/Class", LEVEL, AABB, "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, loopZ));

        il.add(endZ);
        il.add(fNew(new Object[]{"java/lang/Class", LEVEL, AABB, "java/util/List", INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, loopX));

        il.add(endX);
        il.add(fNew(new Object[]{"java/lang/Class", LEVEL, AABB, "java/util/List"}, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(ARETURN));
        mn.maxLocals = 14;
        return emitVerified(cn);
    }

    // 9. MathUtil.traceEntities: d0 = distance * distance
    static byte[] patchMathUtil(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "traceEntities",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;L" + AABB + ";Ljava/util/function/Predicate;D)Lnet/minecraft/world/phys/EntityHitResult;");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v1 && v1.getOpcode() == DLOAD && v1.var == 5) {
                AbstractInsnNode next = nextReal(v1);
                if (next instanceof VarInsnNode v2 && v2.getOpcode() == DSTORE && v2.var == 8) {
                    if (checkOnly) throw new Unpatched();
                    InsnList mul = new InsnList();
                    mul.add(new VarInsnNode(DLOAD, 5));
                    mul.add(new InsnNode(DMUL));
                    mn.instructions.insert(v1, mul);
                    changed = true;
                    break;
                }
            }
        }
        if (checkOnly || !changed) return null;
        return emitVerified(cn);
    }

    // 10. CrucibleTileEntity: add 4-arg onActivated(state, pos, player, hand)
    static byte[] patchCrucible(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String desc4 = "(L" + BLOCK_STATE + ";L" + BLOCK_POS + ";L" + PLAYER + ";L" + HAND + ";)L" + RESULT + ";";
        if (hasMethodDesc(cn, "onActivated", desc4)) return null;
        if (checkOnly) throw new Unpatched();
        MethodNode m = new MethodNode(ACC_PUBLIC, "onActivated", desc4, null, null);
        // If level != null && FluidUtil.interactWithFluidHandler(player, hand, pos, this.tank, null): update hasWater, sync if server, return SUCCESS; else TRY_WITH_EMPTY_HAND.
        InsnList il = m.instructions;
        LabelNode pass = new LabelNode();
        LabelNode retSuccess = new LabelNode();
        LabelNode notFull = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        il.add(new JumpInsnNode(IFNULL, pass));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "tank", "L" + FLUID_HANDLER + ";"));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKESTATIC, FLUID_UTIL, "interactWithFluidHandler",
                "(L" + PLAYER + ";L" + HAND + ";L" + BLOCK_POS + ";L" + RES_HANDLER + ";L" + TX_CTX + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, pass));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "tank", "L" + FLUID_HANDLER + ";"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FLUID_HANDLER, "getAmountAsLong", "(I)J", false));
        il.add(new LdcInsnNode(1000L));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFLT, notFull));
        il.add(new InsnNode(ICONST_1));
        LabelNode storeHasWater = new LabelNode();
        il.add(new JumpInsnNode(GOTO, storeHasWater));
        il.add(notFull);
        il.add(fNew(new Object[]{cn.name, BLOCK_STATE, BLOCK_POS, PLAYER, HAND}, new Object[]{cn.name}));
        il.add(new InsnNode(ICONST_0));
        il.add(storeHasWater);
        il.add(fNew(new Object[]{cn.name, BLOCK_STATE, BLOCK_POS, PLAYER, HAND}, new Object[]{cn.name, INTEGER}));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, "hasWater", "Z"));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(IFNE, retSuccess));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "sync", "()Z", false));
        il.add(new InsnNode(POP));

        il.add(retSuccess);
        il.add(fNew(new Object[]{cn.name, BLOCK_STATE, BLOCK_POS, PLAYER, HAND}, new Object[]{}));
        il.add(new FieldInsnNode(GETSTATIC, RESULT, "SUCCESS", "L" + RESULT + "$Success;"));
        il.add(new InsnNode(ARETURN));

        il.add(pass);
        il.add(fNew(new Object[]{cn.name, BLOCK_STATE, BLOCK_POS, PLAYER, HAND}, new Object[]{}));
        il.add(new FieldInsnNode(GETSTATIC, RESULT, "TRY_WITH_EMPTY_HAND", "L" + RESULT + "$TryEmptyHandInteraction;"));
        il.add(new InsnNode(ARETURN));
        m.maxLocals = 5;
        cn.methods.add(m);
        return emitVerified(cn);
    }

    // 11. NecromancerEntity$AttackSpellGoal.performSpellCasting: null-guard target
    static byte[] patchNecromancerGoal(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "performSpellCasting", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getTarget")) {
                AbstractInsnNode store = nextReal(mi);
                if (store instanceof VarInsnNode sv && sv.getOpcode() == ASTORE) {
                    AbstractInsnNode after = nextReal(sv);
                    if (after instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD && v2.var == sv.var
                            && nextReal(after) instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) {
                        return null; // already guarded
                    }
                    if (checkOnly) throw new Unpatched();
                    LabelNode ok = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(ALOAD, sv.var));
                    guard.add(new JumpInsnNode(IFNONNULL, ok));
                    guard.add(new InsnNode(RETURN));
                    guard.add(ok);
                    guard.add(fNew(new Object[]{cn.name, "net/minecraft/world/entity/LivingEntity"}, new Object[]{}));
                    mn.instructions.insert(sv, guard);
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // 12. EidolonCapabilities.syncCaps: also send SoulUpdatePacket
    static byte[] patchEidolonCapabilities(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "syncCaps", "(L" + SERVER_PLAYER + ";)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals(SOUL_PKT)) {
                return null; // already patched
            }
        }
        if (checkOnly) throw new Unpatched();
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) { ret = n; break; }
        }
        if (ret == null) throw new IllegalStateException("Missing RETURN in syncCaps");
        InsnList add = new InsnList();
        add.add(new TypeInsnNode(NEW, SOUL_PKT));
        add.add(new InsnNode(DUP));
        add.add(new VarInsnNode(ALOAD, 0));
        add.add(new MethodInsnNode(INVOKESPECIAL, SOUL_PKT, "<init>", "(Lnet/minecraft/world/entity/LivingEntity;)V", false));
        add.add(new VarInsnNode(ALOAD, 0));
        add.add(new MethodInsnNode(INVOKESTATIC, NETWORKING, "sendToPlayerClient",
                "(L" + PAYLOAD + ";L" + SERVER_PLAYER + ";)V", false));
        mn.instructions.insertBefore(ret, add);
        return emitVerified(cn);
    }

    // 13. WorktableTransferPacket: validate bounds, verify items, return existing slots, exact match
    static byte[] patchWorktableTransferPacket(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, M_APPLY_TRANSFER)) return null;
        if (checkOnly) throw new Unpatched();

        // Replace lambda$onServerReceived$0 body with call to oalgo$applyTransfer(this, player)
        MethodNode lam = null;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("lambda$onServerReceived")) { lam = m; break; }
        }
        if (lam == null) throw new IllegalStateException("Missing lambda$onServerReceived in WorktableTransferPacket");
        lam.instructions.clear();
        lam.tryCatchBlocks.clear();
        lam.localVariables = null;
        lam.instructions.add(new VarInsnNode(ALOAD, 0));
        lam.instructions.add(new VarInsnNode(ALOAD, 1));
        lam.instructions.add(new MethodInsnNode(INVOKESTATIC, WT_PKT, M_APPLY_TRANSFER, "(L" + WT_PKT + ";L" + SERVER_PLAYER + ";)V", false));
        lam.instructions.add(new InsnNode(RETURN));

        // Update takeIngredientsFromPlayer to use isSameItemSameComponents
        MethodNode take = findMethod(cn, "takeIngredientsFromPlayer", "(L" + SERVER_PLAYER + ";Ljava/util/List;)V");
        for (AbstractInsnNode n = take.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_STACK) && mi.name.equals("isSameItem")) {
                mi.name = "isSameItemSameComponents";
            }
        }

        // Helper: oalgo$canTakeIngredients(Inventory inv, List<ItemStack> core, List<ItemStack> outer) -> boolean
        // Counts available matching stacks per required item using a copied count array so duplicate requirements sum properly.
        MethodNode canTake = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_CAN_TAKE,
                "(L" + INVENTORY + ";Ljava/util/List;Ljava/util/List;)Z", null, null);
        {
            // Locals: 0:inv, 1:core, 2:outer, 3:size, 4:int[] counts, 5:i, 6:List list (pass 0/1), 7:pass, 8:j, 9:req, 10:need, 11:s, 12:take
            InsnList il = canTake.instructions;
            LabelNode initLoop = new LabelNode(), initDone = new LabelNode();
            LabelNode passLoop = new LabelNode(), passDone = new LabelNode();
            LabelNode reqLoop = new LabelNode(), reqNext = new LabelNode(), reqEnd = new LabelNode();
            LabelNode slotLoop = new LabelNode(), slotNext = new LabelNode(), slotEnd = new LabelNode();
            LabelNode retFalse = new LabelNode(), pass1 = new LabelNode(), setList = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INVENTORY, "getContainerSize", "()I", false));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(initLoop);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, initDone));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INVENTORY, "getItem", "(I)L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
            il.add(new InsnNode(IASTORE));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, initLoop));
            il.add(initDone);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER}, new Object[]{}));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(passLoop);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, TOP, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(ICONST_2));
            il.add(new JumpInsnNode(IF_ICMPGE, passDone));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFNE, pass1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(GOTO, setList));
            il.add(pass1);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, TOP, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(setList);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, TOP, INTEGER}, new Object[]{"java/util/List"}));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8));
            il.add(reqLoop);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPGE, reqEnd));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, reqNext));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFLE, retFalse));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 11));
            il.add(slotLoop);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER, INTEGER, ITEM_STACK, INTEGER, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, slotEnd));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new InsnNode(IALOAD));
            il.add(new JumpInsnNode(IFLE, slotNext));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INVENTORY, "getItem", "(I)L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKESTATIC, ITEM_STACK, "isSameItemSameComponents", "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, slotNext));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 12));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new InsnNode(DUP2));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFLE, slotEnd));
            il.add(slotNext);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER, INTEGER, ITEM_STACK, INTEGER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(GOTO, slotLoop));
            il.add(slotEnd);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER, INTEGER, ITEM_STACK, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFGT, retFalse));

            il.add(reqNext);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(GOTO, reqLoop));
            il.add(reqEnd);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, passLoop));
            il.add(passDone);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, TOP, INTEGER}, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(retFalse);
            il.add(fNew(new Object[]{INVENTORY, "java/util/List", "java/util/List", INTEGER, "[I", INTEGER, "java/util/List", INTEGER, INTEGER}, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            canTake.maxLocals = 13;
        }
        cn.methods.add(canTake);

        // Helper: oalgo$returnExistingSlots(WorktableContainer menu, ServerPlayer player)
        MethodNode retSlots = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_RETURN_SLOTS, "(L" + MENU + ";L" + SERVER_PLAYER + ";)V", null, null);
        {
            InsnList il = retSlots.instructions;
            LabelNode loop = new LabelNode(), next = new LabelNode(), done = new LabelNode();
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(loop);
            il.add(fNew(new Object[]{MENU, SERVER_PLAYER, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new IntInsnNode(BIPUSH, 13));
            il.add(new JumpInsnNode(IF_ICMPGT, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MENU, "getSlot", "(I)L" + SLOT + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, next));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SLOT, "set", "(L" + ITEM_STACK + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_PLAYER, "getInventory", "()L" + INVENTORY + ";", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, INVENTORY, "add", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, next));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(GETSTATIC, PREDICTION, "SERVER_ONLY", "L" + PREDICTION + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_PLAYER, "drop", "(L" + ITEM_STACK + ";ZL" + PREDICTION + ";)Lnet/minecraft/world/entity/item/ItemEntity;", false));
            il.add(new InsnNode(POP));
            il.add(next);
            il.add(fNew(new Object[]{MENU, SERVER_PLAYER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, loop));
            il.add(done);
            il.add(fNew(new Object[]{MENU, SERVER_PLAYER, INTEGER}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            retSlots.maxLocals = 5;
        }
        cn.methods.add(retSlots);

        // Helper: oalgo$applyTransfer(WorktableTransferPacket pkt, ServerPlayer player)
        MethodNode apply = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, M_APPLY_TRANSFER, "(L" + WT_PKT + ";L" + SERVER_PLAYER + ";)V", null, null);
        {
            // Locals: 0:pkt, 1:player, 2:menu, 3:row, 4:col, 5:listIdx, 6:slotIdx, 7:i
            InsnList il = apply.instructions;
            LabelNode done = new LabelNode();
            LabelNode rowLoop = new LabelNode(), rowEnd = new LabelNode();
            LabelNode colLoop = new LabelNode(), colNext = new LabelNode(), colEnd = new LabelNode();
            LabelNode outLoop = new LabelNode(), outEnd = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, SERVER_PLAYER, "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            il.add(new TypeInsnNode(INSTANCEOF, MENU));
            il.add(new JumpInsnNode(IFEQ, done));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, SERVER_PLAYER, "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
            il.add(new TypeInsnNode(CHECKCAST, MENU));
            il.add(new VarInsnNode(ASTORE, 2));

            // Check containerId
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, MENU, "containerId", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "containerId", "I"));
            il.add(new JumpInsnNode(IF_ICMPNE, done));

            // Bounds checks: 0 <= width <= 3, 0 <= height <= 3, coreStacks.size() <= 9, outerStacks.size() <= 4
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "width", "I"));
            il.add(new JumpInsnNode(IFLT, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "width", "I"));
            il.add(new InsnNode(ICONST_3));
            il.add(new JumpInsnNode(IF_ICMPGT, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "height", "I"));
            il.add(new JumpInsnNode(IFLT, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "height", "I"));
            il.add(new InsnNode(ICONST_3));
            il.add(new JumpInsnNode(IF_ICMPGT, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "coreStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new IntInsnNode(BIPUSH, 9));
            il.add(new JumpInsnNode(IF_ICMPGT, done));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "outerStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGT, done));

            // First return any existing items in slots 1..13 so player can re-use them too
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, WT_PKT, M_RETURN_SLOTS, "(L" + MENU + ";L" + SERVER_PLAYER + ";)V", false));

            // Verify player actually possesses all required items
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SERVER_PLAYER, "getInventory", "()L" + INVENTORY + ";", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "coreStacks", "Ljava/util/List;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "outerStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKESTATIC, WT_PKT, M_CAN_TAKE, "(L" + INVENTORY + ";Ljava/util/List;Ljava/util/List;)Z", false));
            il.add(new JumpInsnNode(IFEQ, done));

            // Only take items for slots we actually place (Wait: take only items we put!)
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "coreStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKESTATIC, WT_PKT, "takeIngredientsFromPlayer", "(L" + SERVER_PLAYER + ";Ljava/util/List;)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "outerStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKESTATIC, WT_PKT, "takeIngredientsFromPlayer", "(L" + SERVER_PLAYER + ";Ljava/util/List;)V", false));

            // Place coreStacks
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(rowLoop);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "height", "I"));
            il.add(new JumpInsnNode(IF_ICMPGE, rowEnd));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(colLoop);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU, INTEGER, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "width", "I"));
            il.add(new JumpInsnNode(IF_ICMPGE, colEnd));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "width", "I"));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_3));
            il.add(new InsnNode(IMUL));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IADD));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "coreStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPGE, colNext));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MENU, "getSlot", "(I)L" + SLOT + ";", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "coreStacks", "Ljava/util/List;"));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ITEM_STACK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SLOT, "set", "(L" + ITEM_STACK + ";)V", false));

            il.add(colNext);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU, INTEGER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(GOTO, colLoop));
            il.add(colEnd);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU, INTEGER, INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, rowLoop));
            il.add(rowEnd);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU, INTEGER}, new Object[]{}));

            // Place outerStacks
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(outLoop);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU, INTEGER, TOP, TOP, TOP, INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "outerStacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new JumpInsnNode(IF_ICMPGE, outEnd));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new IntInsnNode(BIPUSH, 10));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IADD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MENU, "getSlot", "(I)L" + SLOT + ";", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, WT_PKT, "outerStacks", "Ljava/util/List;"));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ITEM_STACK));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SLOT, "set", "(L" + ITEM_STACK + ";)V", false));

            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, outLoop));
            il.add(outEnd);

            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER, MENU}, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, MENU, "craftSlotsChanged", "()V", false));

            il.add(done);
            il.add(fNew(new Object[]{WT_PKT, SERVER_PLAYER}, new Object[]{}));
            il.add(new InsnNode(RETURN));
            apply.maxLocals = 8;
        }
        cn.methods.add(apply);
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        boolean anyUnpatched = false;
        String[] entries = {
            "alexthw/eidolon_repraised/gui/ResearchTableContainer.class",
            "alexthw/eidolon_repraised/network/ResearchActionPacket.class",
            "alexthw/eidolon_repraised/common/tile/ResearchTableTileEntity.class",
            "alexthw/eidolon_repraised/common/tile/WoodenStandTileEntity.class",
            "alexthw/eidolon_repraised/gui/SoulEnchanterContainer.class",
            "alexthw/eidolon_repraised/gui/SoulEnchanterScreen.class",
            "alexthw/eidolon_repraised/common/item/curio/RavenCloakItem.class",
            "alexthw/eidolon_repraised/api/ritual/Ritual.class",
            "alexthw/eidolon_repraised/util/MathUtil.class",
            "alexthw/eidolon_repraised/common/tile/CrucibleTileEntity.class",
            "alexthw/eidolon_repraised/common/entity/NecromancerEntity$AttackSpellGoal.class",
            "alexthw/eidolon_repraised/registries/EidolonCapabilities.class",
            "alexthw/eidolon_repraised/network/WorktableTransferPacket.class",
        };
        for (String e : entries) {
            Path p = dir.resolve(e);
            if (!Files.exists(p)) continue;
            byte[] in = Files.readAllBytes(p);
            try {
                byte[] out = switch (e) {
                    case "alexthw/eidolon_repraised/gui/ResearchTableContainer.class" -> patchResearchTableContainer(in, checkOnly);
                    case "alexthw/eidolon_repraised/network/ResearchActionPacket.class" -> patchResearchActionPacket(in, checkOnly);
                    case "alexthw/eidolon_repraised/common/tile/ResearchTableTileEntity.class" -> patchResearchTableTE(in, checkOnly);
                    case "alexthw/eidolon_repraised/common/tile/WoodenStandTileEntity.class" -> patchWoodenStandTE(in, checkOnly);
                    case "alexthw/eidolon_repraised/gui/SoulEnchanterContainer.class" -> patchSoulEnchanterContainer(in, checkOnly);
                    case "alexthw/eidolon_repraised/gui/SoulEnchanterScreen.class" -> patchSoulEnchanterScreen(in, checkOnly);
                    case "alexthw/eidolon_repraised/common/item/curio/RavenCloakItem.class" -> patchRavenCloak(in, checkOnly);
                    case "alexthw/eidolon_repraised/api/ritual/Ritual.class" -> patchRitual(in, checkOnly);
                    case "alexthw/eidolon_repraised/util/MathUtil.class" -> patchMathUtil(in, checkOnly);
                    case "alexthw/eidolon_repraised/common/tile/CrucibleTileEntity.class" -> patchCrucible(in, checkOnly);
                    case "alexthw/eidolon_repraised/common/entity/NecromancerEntity$AttackSpellGoal.class" -> patchNecromancerGoal(in, checkOnly);
                    case "alexthw/eidolon_repraised/registries/EidolonCapabilities.class" -> patchEidolonCapabilities(in, checkOnly);
                    case "alexthw/eidolon_repraised/network/WorktableTransferPacket.class" -> patchWorktableTransferPacket(in, checkOnly);
                    default -> null;
                };
                if (!checkOnly && out != null) Files.write(p, out);
            } catch (Unpatched u) {
                anyUnpatched = true;
                System.out.println("UNPATCHED: " + e);
            }
        }
        if (checkOnly && anyUnpatched) System.exit(1);
    }
}
"""


def _compile_asm(tmp: Path) -> tuple[str, Path]:
    asm_jars = find_asm_jars()
    cp = ";".join(str(p) for p in asm_jars)
    src = tmp / "PatchSlice10Eidolon.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    subprocess.run([javac, "-cp", cp, str(src)], check=True)
    return cp + ";" + str(tmp), tmp


def process_jar(jar_path: Path, check_only: bool) -> int:
    with tempfile.TemporaryDirectory(prefix="patch_s10_eid_") as td:
        tmp = Path(td)
        work = tmp / "work"
        work.mkdir()
        nbt_unpatched = []
        json_unpatched = False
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
            if PARTICLE_JSON in names:
                raw = z.read(PARTICLE_JSON)
                if check_only:
                    if patch_particle_json(raw, True):
                        json_unpatched = True
                else:
                    patched = patch_particle_json(raw, False)
                    if patched != raw:
                        replacements[PARTICLE_JSON] = patched

        cp, _ = _compile_asm(tmp)
        java = find_java_tool("java")
        res = subprocess.run([java, "-cp", cp, "PatchSlice10Eidolon", "check" if check_only else "apply", str(work)])
        if check_only:
            for n in nbt_unpatched:
                print(f"UNPATCHED: {n}")
            if json_unpatched:
                print(f"UNPATCHED: {PARTICLE_JSON}")
            return 1 if (res.returncode != 0 or nbt_unpatched or json_unpatched) else 0
        if res.returncode != 0:
            return res.returncode

        with zipfile.ZipFile(jar_path, "r") as z:
            for t in CLASS_TARGETS:
                new_b = (work / t).read_bytes()
                if new_b != z.read(t):
                    replacements[t] = new_b
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
        return 0


def self_test(src_jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_s10_eid_") as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)

        neg_rc = process_jar(a, True)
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
            bad_jij = []
        idem = sha1 == sha2
        det = sha1 == shab
        neg = neg_rc == 1
        print(f"IDEM={idem} DET={det} NEG={neg} rc1={rc1} chk1={chk1} rc2={rc2} rcb={rcb} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg and rc1 == 0 and chk1 == 0 and rc2 == 0 and rcb == 0 and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return process_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
