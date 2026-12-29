#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + resource/NBT patcher for Supplementaries-Suite-26.4.jar (Wave 3 Slice 14).

Resource / data / NBT fixes:
  1. Removes dead `data/moonlight/color_sets/concrete.json` (`clayworks:concrete` absent from pack)
     and `data/moonlight/color_sets/rune.json` (`quark:blank_rune` removed in Quark 26.4).
  2. Updates `data/supplementaries/structure/galleon/galleon.nbt`: removes deleted MC 26.4
     `minecraft:hide_additional_tooltip` component from `supplementaries:flag` block entities and
     upgrades legacy `Mimic` `{Name, Properties}` -> `{id, properties}` on `supplementaries:rope_knot`.

Bytecode fixes (OW2 ASM 9.x, EXPAND_FRAMES + COMPUTE_MAXS, explicit Opcodes.F_NEW frames, no COMPUTE_FRAMES):
  3. `PlatHelperImpl.pathFromUri`: catches `FileSystemAlreadyExistsException` and retries `Path.of(uri)`
     so parallel `@Mod` constructors in the merged JAR never drop `pack.png`.
  4. `InMemoryPackResources.clearAllResources`: preserves `"pack.png"` across `rootResources.clear()`
     so `moonlight:dynamic_resources` keeps its icon across reloads.
  5. `ItemsUtilImpl.{extractFromContainerItemIntoSlot,addToContainerItem}`: uses mutable
     `SimpleContainer` + `VanillaContainerWrapper.ofUncached` + `ItemAccess.forHandlerIndex(..., 0)`
     and writes `holder.getItem(0).getComponentsPatch()` back via `ItemStack.applyComponents(DataComponentPatch)`
     (fixes infinite dupe on extract & permanent item void on insert for Sack/Quiver/Lunch Basket).
  6. `MineshaftElevatorPiece.fillPillarDownOrChainUp`: uses `new BlockPos$MutableBlockPos(x, i, z)`
     instead of `this.getWorldPos(x, i, z)` (fixes double-offset far-chunk worldgen).
  7. `BlockGeneratorBlockTile.tick`: null-checks `threadResult.get()` before calling
     `RoadSignFeature.applyPostProcess` (removes block cleanly instead of NPE when async search fails).
  8. `SlingshotProjectileEntity.onHitBlock`: guards `TntBehavior.igniteTntHack` + `level.removeBlock`
     with `TntBehavior.explodesWhenHitByFlamingArrow(blockstate)` (stops deleting non-TNT blocks).
  9. `SpriteUtils.savePaletteStrip`: closes `TextureImage` only in catch, not on normal return.
 10. `ModLiquidBlock.<init>`: passes `supplier.get()` to `super(...)` and drops dead pre-26.4 reflection
     on removed `LiquidBlock.{supplier,fluidStateCacheInitialized}` fields.
 11. `SelectableContainerItemHud.onKeyPressed`: flips `if (this.isActive())` -> `if (!this.isActive())`
     and SDL3 digit offset `key - 39` -> `key - 29` (`KEY_1..9 = 30..38`).
 12. `{Present,Cannon,NoticeBoard}ContainerMenu.quickMoveStack`: negates missing `!` on
     `moveItemStackTo(stack, 0, containerSize, false)`.
 13. `ColorPickerScreen.currentColor`: uses `ARGB.opaque(i)` instead of `ARGB.transparent(i)` when `!hasAlpha`.
 14. `FlammableLiquidBlock.burnStuffAroundLikeFire`: queries/lights neighbor `mutableblockpos` instead of `pos`.
 15. `BarnaclesMultifaceGrowthFeature.place`: advances `mutableblockpos.move(direction)` instead of resetting to `startPos`.
 16. `SpringWater.animateTick`: fixes negative muted volume `nextFloat()*0.25F - 0.25F` -> `+ 0.25F`.
 17. `FlagFromBannerRecipe.matches`: null-guards `BANNER_PATTERNS` on `FlagItem`.
 18. `DyeBottleItem.getClosestDye(ItemStack)` & `DyeBottleRecipe.assemble`: uses `getOrDefault(DYED_COLOR, DEFAULT_COLOR)`.
 19. `NoticeBoardBlockTile.getPageProgress`: removes truncating `(int)` cast on `(float)pageIndex / maxPageIndex`.
 20. `PedestalBlockTile.updateState`: checks updated `blockstate1` instead of old `blockstate` for `hasTile()`.
 21. `TextHolder`: guards `executeClickCommandsIfPresent` with `!level.isClientSide()`, and updates
     `this.renderMessagedFiltered = flag` in `getRenderMessages`.
 22. `ThrownGlowstickEntity.placeGlowstick`: guards world mutation with `!var1.isClientSide()`.
 23. `RedMerchantScreen.mouseDragged`: guards `if (this.isDragging && this.canScroll(i))` before `Math.clamp(..., 0, i - 7)`.
 24. `BuriedTreasureMixin.addSusSand`: guards `setBlock(var9, ...)` with `var5.isInside(var9)`.
 25. `{Water,Lava}CauldronBlockMixin.entityInside`: consumes 1 `SLIME_BLOCK` (`shrink(1)`) instead of discarding entire stack.
"""
from __future__ import annotations

import argparse
import gzip
import io
import shutil
import struct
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
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
DEAD_COLOR_SETS = (
    "data/moonlight/color_sets/concrete.json",
    "data/moonlight/color_sets/rune.json",
)
GALLEON_NBT = "data/supplementaries/structure/galleon/galleon.nbt"

TARGET_CLASSES = (
    "net/mehvahdjukaar/moonlight/api/platform/platform/PlatHelperImpl.class",
    "net/mehvahdjukaar/moonlight/api/resources/pack/InMemoryPackResources.class",
    "net/mehvahdjukaar/supplementaries/common/utils/platform/ItemsUtilImpl.class",
    "net/mehvahdjukaar/supplementaries/common/worldgen/MineshaftElevatorPiece.class",
    "net/mehvahdjukaar/supplementaries/common/block/tiles/BlockGeneratorBlockTile.class",
    "net/mehvahdjukaar/supplementaries/common/entities/SlingshotProjectileEntity.class",
    "net/mehvahdjukaar/moonlight/api/resources/textures/SpriteUtils.class",
    "net/mehvahdjukaar/moonlight/api/block/ModLiquidBlock.class",
    "net/mehvahdjukaar/supplementaries/client/hud/SelectableContainerItemHud.class",
    "net/mehvahdjukaar/supplementaries/common/inventories/PresentContainerMenu.class",
    "net/mehvahdjukaar/supplementaries/common/inventories/CannonContainerMenu.class",
    "net/mehvahdjukaar/supplementaries/common/inventories/NoticeBoardContainerMenu.class",
    "net/mehvahdjukaar/moonlight/api/client/gui/screen/ColorPickerScreen.class",
    "net/mehvahdjukaar/supplementaries/common/fluids/FlammableLiquidBlock.class",
    "net/mehvahdjukaar/supplementaries/common/worldgen/BarnaclesMultifaceGrowthFeature.class",
    "com/ordana/spelunkery/fluids/SpringWater.class",
    "net/mehvahdjukaar/supplementaries/common/items/crafting/FlagFromBannerRecipe.class",
    "net/mehvahdjukaar/amendments/common/item/DyeBottleItem.class",
    "net/mehvahdjukaar/amendments/common/recipe/DyeBottleRecipe.class",
    "net/mehvahdjukaar/supplementaries/common/block/tiles/NoticeBoardBlockTile.class",
    "net/mehvahdjukaar/supplementaries/common/block/tiles/PedestalBlockTile.class",
    "net/mehvahdjukaar/supplementaries/common/block/TextHolder.class",
    "com/ordana/spelunkery/entities/ThrownGlowstickEntity.class",
    "net/mehvahdjukaar/supplementaries/client/screens/RedMerchantScreen.class",
    "com/ordana/spelunkery/mixins/BuriedTreasureMixin.class",
    "com/ordana/spelunkery/mixins/WaterCauldronBlockMixin.class",
    "com/ordana/spelunkery/mixins/LavaCauldronBlockMixin.class",
)

# ---------------------------------------------------------------------------
# Minimal lossless NBT parser/writer for deterministic galleon.nbt cleanup
# ---------------------------------------------------------------------------

def _nbt_read(buf: bytes):
    pos = 0

    def u8() -> int:
        nonlocal pos
        v = buf[pos]
        pos += 1
        return v

    def i32() -> int:
        nonlocal pos
        v = struct.unpack_from(">i", buf, pos)[0]
        pos += 4
        return v

    def rstr() -> str:
        nonlocal pos
        ln = struct.unpack_from(">H", buf, pos)[0]
        pos += 2
        s = buf[pos : pos + ln].decode("utf-8")
        pos += ln
        return s

    def rpay(tid: int):
        nonlocal pos
        if tid == 1:
            v = struct.unpack_from(">b", buf, pos)[0]; pos += 1; return v
        if tid == 2:
            v = struct.unpack_from(">h", buf, pos)[0]; pos += 2; return v
        if tid == 3:
            return i32()
        if tid == 4:
            v = struct.unpack_from(">q", buf, pos)[0]; pos += 8; return v
        if tid == 5:
            v = struct.unpack_from(">f", buf, pos)[0]; pos += 4; return v
        if tid == 6:
            v = struct.unpack_from(">d", buf, pos)[0]; pos += 8; return v
        if tid == 7:
            ln = i32(); v = buf[pos : pos + ln]; pos += ln; return v
        if tid == 8:
            return rstr()
        if tid == 9:
            et = u8(); ln = i32(); return (et, [rpay(et) for _ in range(ln)])
        if tid == 10:
            items = []
            while True:
                t = u8()
                if t == 0:
                    break
                k = rstr()
                items.append((k, t, rpay(t)))
            return items
        if tid == 11:
            ln = i32(); v = list(struct.unpack_from(f">{ln}i", buf, pos)); pos += 4 * ln; return v
        if tid == 12:
            ln = i32(); v = list(struct.unpack_from(f">{ln}q", buf, pos)); pos += 8 * ln; return v
        raise ValueError(f"Unsupported NBT tag {tid} at {pos}")

    rt = u8()
    rname = rstr()
    return rt, rname, rpay(rt), pos


def _nbt_write(rt: int, rname: str, val) -> bytes:
    out = bytearray()

    def wstr(s: str) -> None:
        b = s.encode("utf-8")
        out.extend(struct.pack(">H", len(b)))
        out.extend(b)

    def wpay(tid: int, v) -> None:
        if tid == 1:
            out.extend(struct.pack(">b", v))
        elif tid == 2:
            out.extend(struct.pack(">h", v))
        elif tid == 3:
            out.extend(struct.pack(">i", v))
        elif tid == 4:
            out.extend(struct.pack(">q", v))
        elif tid == 5:
            out.extend(struct.pack(">f", v))
        elif tid == 6:
            out.extend(struct.pack(">d", v))
        elif tid == 7:
            out.extend(struct.pack(">i", len(v)))
            out.extend(v)
        elif tid == 8:
            wstr(v)
        elif tid == 9:
            et, lst = v
            out.append(et)
            out.extend(struct.pack(">i", len(lst)))
            for elem in lst:
                wpay(et, elem)
        elif tid == 10:
            for k, t, cv in v:
                out.append(t)
                wstr(k)
                wpay(t, cv)
            out.append(0)
        elif tid == 11:
            out.extend(struct.pack(">i", len(v)))
            out.extend(struct.pack(f">{len(v)}i", *v))
        elif tid == 12:
            out.extend(struct.pack(">i", len(v)))
            out.extend(struct.pack(f">{len(v)}q", *v))
        else:
            raise ValueError(f"Unsupported NBT tag {tid}")

    out.append(rt)
    wstr(rname)
    wpay(rt, val)
    return bytes(out)


def _gzip_det(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=6) as gz:
        gz.write(raw)
    return buf.getvalue()


def transform_galleon_nbt(gz_bytes: bytes) -> tuple[bytes, int]:
    """Strip minecraft:hide_additional_tooltip and upgrade legacy Mimic keys. Returns (bytes, change_count)."""
    raw = gzip.decompress(gz_bytes)
    rt, rname, root, consumed = _nbt_read(raw)
    if consumed != len(raw) or rt != 10:
        raise RuntimeError(f"Unexpected NBT structure in {GALLEON_NBT}: consumed={consumed}/{len(raw)} rt={rt}")
    changes = 0
    for bk, bt, bv in root:
        if bk == "blocks" and bt == 9 and bv[0] == 10:
            for block in bv[1]:
                for fk, ft, fv in block:
                    if fk == "nbt" and ft == 10:
                        for nk, nt, nv in list(fv):
                            if nk == "components" and nt == 10:
                                new_comps = [e for e in nv if e[0] != "minecraft:hide_additional_tooltip"]
                                if len(new_comps) != len(nv):
                                    changes += len(nv) - len(new_comps)
                                    nv[:] = new_comps
                            elif nk == "Mimic" and nt == 10:
                                keys = {e[0] for e in nv}
                                if "Name" in keys and "id" not in keys:
                                    upgraded = []
                                    for mk, mt, mv in nv:
                                        if mk == "Name":
                                            upgraded.append(("id", mt, mv))
                                            changes += 1
                                        elif mk == "Properties":
                                            upgraded.append(("properties", mt, mv))
                                            changes += 1
                                        else:
                                            upgraded.append((mk, mt, mv))
                                    nv[:] = upgraded
    if changes == 0:
        return gz_bytes, 0
    return _gzip_det(_nbt_write(rt, rname, root)), changes


JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchS14Supp {
    private static final String MARKER = "oalgo$S14";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int needs = 0;
        int patched = 0;
        int ok = 0;

        String[] specs = {
            "net/mehvahdjukaar/moonlight/api/platform/platform/PlatHelperImpl.class",
            "net/mehvahdjukaar/moonlight/api/resources/pack/InMemoryPackResources.class",
            "net/mehvahdjukaar/supplementaries/common/utils/platform/ItemsUtilImpl.class",
            "net/mehvahdjukaar/supplementaries/common/worldgen/MineshaftElevatorPiece.class",
            "net/mehvahdjukaar/supplementaries/common/block/tiles/BlockGeneratorBlockTile.class",
            "net/mehvahdjukaar/supplementaries/common/entities/SlingshotProjectileEntity.class",
            "net/mehvahdjukaar/moonlight/api/resources/textures/SpriteUtils.class",
            "net/mehvahdjukaar/moonlight/api/block/ModLiquidBlock.class",
            "net/mehvahdjukaar/supplementaries/client/hud/SelectableContainerItemHud.class",
            "net/mehvahdjukaar/supplementaries/common/inventories/PresentContainerMenu.class",
            "net/mehvahdjukaar/supplementaries/common/inventories/CannonContainerMenu.class",
            "net/mehvahdjukaar/supplementaries/common/inventories/NoticeBoardContainerMenu.class",
            "net/mehvahdjukaar/moonlight/api/client/gui/screen/ColorPickerScreen.class",
            "net/mehvahdjukaar/supplementaries/common/fluids/FlammableLiquidBlock.class",
            "net/mehvahdjukaar/supplementaries/common/worldgen/BarnaclesMultifaceGrowthFeature.class",
            "com/ordana/spelunkery/fluids/SpringWater.class",
            "net/mehvahdjukaar/supplementaries/common/items/crafting/FlagFromBannerRecipe.class",
            "net/mehvahdjukaar/amendments/common/item/DyeBottleItem.class",
            "net/mehvahdjukaar/amendments/common/recipe/DyeBottleRecipe.class",
            "net/mehvahdjukaar/supplementaries/common/block/tiles/NoticeBoardBlockTile.class",
            "net/mehvahdjukaar/supplementaries/common/block/tiles/PedestalBlockTile.class",
            "net/mehvahdjukaar/supplementaries/common/block/TextHolder.class",
            "com/ordana/spelunkery/entities/ThrownGlowstickEntity.class",
            "net/mehvahdjukaar/supplementaries/client/screens/RedMerchantScreen.class",
            "com/ordana/spelunkery/mixins/BuriedTreasureMixin.class",
            "com/ordana/spelunkery/mixins/WaterCauldronBlockMixin.class",
            "com/ordana/spelunkery/mixins/LavaCauldronBlockMixin.class",
        };

        for (String rel : specs) {
            Path src = inDir.resolve(rel);
            if (!Files.exists(src)) {
                throw new IllegalStateException("Missing class: " + rel);
            }
            byte[] raw = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean already = hasMarker(cn);
            if (already) {
                ok++;
                continue;
            }
            if (mode.equals("check")) {
                System.out.println("UNPATCHED_CLS " + rel);
                needs++;
                continue;
            }
            applyTransform(rel, cn);
            addMarker(cn);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            ClassNode chk = new ClassNode();
            new ClassReader(out).accept(chk, ClassReader.EXPAND_FRAMES);
            verifyClass(chk);
            Path dst = outDir.resolve(rel);
            Files.createDirectories(dst.getParent());
            Files.write(dst, out);
            patched++;
        }

        System.out.println("SUMMARY mode=" + mode + " ok=" + ok + " needs=" + needs + " patched=" + patched);
        if (mode.equals("check") && needs > 0) {
            System.exit(1);
        }
    }

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(MARKER)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            MARKER, "Z", null, Boolean.TRUE
        ));
    }

    private static void verifyClass(ClassNode cn) {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static void applyTransform(String rel, ClassNode cn) {
        switch (rel) {
            case "net/mehvahdjukaar/moonlight/api/platform/platform/PlatHelperImpl.class" -> patchPlatHelper(cn);
            case "net/mehvahdjukaar/moonlight/api/resources/pack/InMemoryPackResources.class" -> patchInMemoryPack(cn);
            case "net/mehvahdjukaar/supplementaries/common/utils/platform/ItemsUtilImpl.class" -> patchItemsUtilImpl(cn);
            case "net/mehvahdjukaar/supplementaries/common/worldgen/MineshaftElevatorPiece.class" -> patchMineshaftElevator(cn);
            case "net/mehvahdjukaar/supplementaries/common/block/tiles/BlockGeneratorBlockTile.class" -> patchBlockGenTile(cn);
            case "net/mehvahdjukaar/supplementaries/common/entities/SlingshotProjectileEntity.class" -> patchSlingshot(cn);
            case "net/mehvahdjukaar/moonlight/api/resources/textures/SpriteUtils.class" -> patchSpriteUtils(cn);
            case "net/mehvahdjukaar/moonlight/api/block/ModLiquidBlock.class" -> patchModLiquidBlock(cn);
            case "net/mehvahdjukaar/supplementaries/client/hud/SelectableContainerItemHud.class" -> patchSelectableHud(cn);
            case "net/mehvahdjukaar/supplementaries/common/inventories/PresentContainerMenu.class",
                 "net/mehvahdjukaar/supplementaries/common/inventories/CannonContainerMenu.class",
                 "net/mehvahdjukaar/supplementaries/common/inventories/NoticeBoardContainerMenu.class" -> patchQuickMoveInvert(cn);
            case "net/mehvahdjukaar/moonlight/api/client/gui/screen/ColorPickerScreen.class" -> patchColorPicker(cn);
            case "net/mehvahdjukaar/supplementaries/common/fluids/FlammableLiquidBlock.class" -> patchFlammableLiquid(cn);
            case "net/mehvahdjukaar/supplementaries/common/worldgen/BarnaclesMultifaceGrowthFeature.class" -> patchBarnacles(cn);
            case "com/ordana/spelunkery/fluids/SpringWater.class" -> patchSpringWater(cn);
            case "net/mehvahdjukaar/supplementaries/common/items/crafting/FlagFromBannerRecipe.class" -> patchFlagFromBanner(cn);
            case "net/mehvahdjukaar/amendments/common/item/DyeBottleItem.class" -> patchDyeBottleItem(cn);
            case "net/mehvahdjukaar/amendments/common/recipe/DyeBottleRecipe.class" -> patchDyeBottleRecipe(cn);
            case "net/mehvahdjukaar/supplementaries/common/block/tiles/NoticeBoardBlockTile.class" -> patchNoticeBoardTile(cn);
            case "net/mehvahdjukaar/supplementaries/common/block/tiles/PedestalBlockTile.class" -> patchPedestalTile(cn);
            case "net/mehvahdjukaar/supplementaries/common/block/TextHolder.class" -> patchTextHolder(cn);
            case "com/ordana/spelunkery/entities/ThrownGlowstickEntity.class" -> patchGlowstick(cn);
            case "net/mehvahdjukaar/supplementaries/client/screens/RedMerchantScreen.class" -> patchRedMerchant(cn);
            case "com/ordana/spelunkery/mixins/BuriedTreasureMixin.class" -> patchBuriedTreasure(cn);
            case "com/ordana/spelunkery/mixins/WaterCauldronBlockMixin.class" -> patchCauldronSlime(cn, true);
            case "com/ordana/spelunkery/mixins/LavaCauldronBlockMixin.class" -> patchCauldronSlime(cn, false);
            default -> throw new IllegalStateException("Unhandled class: " + rel);
        }
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    // 3. PlatHelperImpl.pathFromUri: handle FileSystemAlreadyExistsException by retrying Path.of(uri)
    private static void patchPlatHelper(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "pathFromUri", "(Ljava/net/URI;)Ljava/nio/file/Path;");
        clearBody(mn);
        LabelNode lTry1 = new LabelNode(), lEnd1 = new LabelNode(), lCatchNotFound = new LabelNode();
        LabelNode lTry2 = new LabelNode(), lEnd2 = new LabelNode(), lCatchInner = new LabelNode();
        LabelNode lCatchAlready = new LabelNode(), lCatchOuter = new LabelNode();
        InsnList il = mn.instructions;
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry1, lEnd1, lCatchNotFound, "java/nio/file/FileSystemNotFoundException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry1, lEnd1, lCatchOuter, "java/lang/Exception"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry2, lEnd2, lCatchAlready, "java/nio/file/FileSystemAlreadyExistsException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry2, lEnd2, lCatchInner, "java/lang/Exception"));
        il.add(lTry1);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Path", "of", "(Ljava/net/URI;)Ljava/nio/file/Path;", true));
        il.add(lEnd1);
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatchNotFound);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/net/URI"}, 1, new Object[]{"java/nio/file/FileSystemNotFoundException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(lTry2);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Map", "of", "()Ljava/util/Map;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/FileSystems", "newFileSystem", "(Ljava/net/URI;Ljava/util/Map;)Ljava/nio/file/FileSystem;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Path", "of", "(Ljava/net/URI;)Ljava/nio/file/Path;", true));
        il.add(lEnd2);
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatchAlready);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/net/URI", "java/nio/file/FileSystemNotFoundException"}, 1, new Object[]{"java/nio/file/FileSystemAlreadyExistsException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Path", "of", "(Ljava/net/URI;)Ljava/nio/file/Path;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatchInner);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/net/URI", "java/nio/file/FileSystemNotFoundException"}, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatchOuter);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/net/URI"}, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxLocals = 3;
        mn.maxStack = 2;
    }

    // 4. InMemoryPackResources.clearAllResources: preserve "pack.png" across rootResources.clear()
    private static void patchInMemoryPack(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "clearAllResources", "()Z");
        String self = cn.name;
        clearBody(mn);
        LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lNoIcon = new LabelNode();
        InsnList il = mn.instructions;
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.MONITORENTER));
        il.add(lTry);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "resources", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "rootResources", "Ljava/util/Map;"));
        il.add(new LdcInsnNode("pack.png"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[B"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "rootResources", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoIcon));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "rootResources", "Ljava/util/Map;"));
        il.add(new LdcInsnNode("pack.png"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNoIcon);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{self, "java/lang/Object", "[B"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, self, "searchTrie", "Lnet/mehvahdjukaar/moonlight/api/misc/ResourceLocationSearchTrie;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/mehvahdjukaar/moonlight/api/misc/ResourceLocationSearchTrie", "clear", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(lEnd);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{self, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.MONITOREXIT));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));
        mn.maxLocals = 4;
        mn.maxStack = 3;
    }

    // 5. ItemsUtilImpl: mutable SimpleContainer holder + sync DataComponentPatch back to containerStack
    private static void patchItemsUtilImpl(ClassNode cn) {
        String self = cn.name;
        String stackDesc = "Lnet/minecraft/world/item/ItemStack;";
        String playerDesc = "Lnet/minecraft/world/entity/player/Player;";
        String slotDesc = "Lnet/minecraft/world/inventory/Slot;";
        String rhDesc = "Lnet/neoforged/neoforge/transfer/ResourceHandler;";
        String sc = "net/minecraft/world/SimpleContainer";
        String scDesc = "L" + sc + ";";
        String safeOwner = "net/mehvahdjukaar/supplementaries/common/items/components/SafeOwner";

        // Add private static helper: oalgo$getHandler(ItemStack, Player, SimpleContainer) -> ResourceHandler
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getHandler",
            "(" + stackDesc + playerDesc + scDesc + ")" + rhDesc,
            null, null
        );
        InsnList hi = helper.instructions;
        LabelNode hNull = new LabelNode(), hNoOwner = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, hNull));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/VanillaContainerWrapper", "ofUncached", "(Lnet/minecraft/world/Container;)" + rhDesc, false));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/access/ItemAccess", "forHandlerIndex", "(" + rhDesc + "I)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", true));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/capabilities/Capabilities$Item", "ITEM", "Lnet/neoforged/neoforge/capabilities/ItemCapability;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess", "getCapability", "(Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/ResourceHandler"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, hNull));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mehvahdjukaar/supplementaries/reg/ModComponents", "SAFE_OWNER", "Ljava/util/function/Supplier;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/component/DataComponentType"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, safeOwner));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, hNoOwner));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, safeOwner, "canPlayerOpen", "(" + playerDesc + ")Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, hNull));
        hi.add(hNoOwner);
        hi.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", sc, "net/neoforged/neoforge/transfer/ResourceHandler", safeOwner}, 0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(hNull);
        hi.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player", sc}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // Private static helper: oalgo$syncBack(ItemStack target, SimpleContainer holder)
        MethodNode sync = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$syncBack",
            "(" + stackDesc + scDesc + ")V",
            null, null
        );
        InsnList si = sync.instructions;
        LabelNode sDone = new LabelNode();
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new InsnNode(Opcodes.ICONST_0));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sc, "getItem", "(I)" + stackDesc, false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 2));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, sDone));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        si.add(new JumpInsnNode(Opcodes.IFNE, sDone));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getComponentsPatch", "()Lnet/minecraft/core/component/DataComponentPatch;", false));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "applyComponents", "(Lnet/minecraft/core/component/DataComponentPatch;)V", false));
        si.add(sDone);
        si.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/item/ItemStack", sc, "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        si.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(sync);

        // Rewrite extractFromContainerItemIntoSlot: clean, leak-free, syncs back to containerStack
        MethodNode ex = reqMethod(cn, "extractFromContainerItemIntoSlot", "(" + playerDesc + stackDesc + slotDesc + ")Z");
        clearBody(ex);
        LabelNode exFalse = new LabelNode(), exLoop = new LabelNode(), exLoopEnd = new LabelNode();
        LabelNode exTxTry = new LabelNode(), exTxFail = new LabelNode(), exTxClose = new LabelNode();
        LabelNode exTxCatch = new LabelNode(), exCommitDone = new LabelNode(), exSup = new LabelNode();
        InsnList ei = ex.instructions;
        // locals: 0=player, 1=containerStack, 2=slot, 3=holder, 4=rh, 5=i, 6=itemRes, 7=outStack, 8=tx, 9=t1, 10=t2
        ex.tryCatchBlocks.add(new TryCatchBlockNode(exTxTry, exTxFail, exTxCatch, null));
        ex.tryCatchBlocks.add(new TryCatchBlockNode(exTxClose, exCommitDone, exSup, null));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "mayPickup", "(" + playerDesc + ")Z", false));
        ei.add(new JumpInsnNode(Opcodes.IFEQ, exFalse));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        ei.add(new JumpInsnNode(Opcodes.IF_ICMPNE, exFalse));
        ei.add(new TypeInsnNode(Opcodes.NEW, sc));
        ei.add(new InsnNode(Opcodes.DUP));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        ei.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/item/ItemStack"));
        ei.add(new InsnNode(Opcodes.DUP));
        ei.add(new InsnNode(Opcodes.ICONST_0));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new InsnNode(Opcodes.AASTORE));
        ei.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, sc, "<init>", "([Lnet/minecraft/world/item/ItemStack;)V", false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$getHandler", "(" + stackDesc + playerDesc + scDesc + ")" + rhDesc, false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ei.add(new JumpInsnNode(Opcodes.IFNULL, exFalse));
        ei.add(new InsnNode(Opcodes.ICONST_0));
        ei.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ei.add(exLoop);
        ei.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER}, 0, new Object[]{}));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "size", "()I", true));
        ei.add(new JumpInsnNode(Opcodes.IF_ICMPGE, exFalse));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", true));
        ei.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/transfer/item/ItemResource"));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "isEmpty", "()Z", false));
        ei.add(new JumpInsnNode(Opcodes.IFNE, exLoopEnd));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "toStack", "()" + stackDesc, false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "mayPlace", "(" + stackDesc + ")Z", false));
        ei.add(new JumpInsnNode(Opcodes.IFEQ, exFalse));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction", "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ei.add(exTxTry);
        ei.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler", "extract", "(ILnet/neoforged/neoforge/transfer/resource/Resource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", true));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        LabelNode exDoCommit = new LabelNode();
        ei.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, exDoCommit));
        ei.add(exTxFail);
        ei.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
        ei.add(new InsnNode(Opcodes.ICONST_0));
        ei.add(new InsnNode(Opcodes.IRETURN));
        ei.add(exDoCommit);
        ei.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource", "net/minecraft/world/item/ItemStack", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 0, new Object[]{}));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false));
        LabelNode exAfterTx = new LabelNode();
        ei.add(new JumpInsnNode(Opcodes.GOTO, exAfterTx));
        ei.add(exTxCatch);
        ei.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource", "net/minecraft/world/item/ItemStack", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 1, new Object[]{"java/lang/Throwable"}));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ei.add(exTxClose);
        ei.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
        ei.add(exCommitDone);
        ei.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ei.add(new InsnNode(Opcodes.ATHROW));
        ei.add(exSup);
        ei.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource", "net/minecraft/world/item/ItemStack", "net/neoforged/neoforge/transfer/transaction/Transaction", "java/lang/Throwable"}, 1, new Object[]{"java/lang/Throwable"}));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 10));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ei.add(new InsnNode(Opcodes.ATHROW));
        ei.add(exAfterTx);
        ei.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource", "net/minecraft/world/item/ItemStack", "net/neoforged/neoforge/transfer/transaction/Transaction"}, 0, new Object[]{}));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$syncBack", "(" + stackDesc + scDesc + ")V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "set", "(" + stackDesc + ")V", false));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        ei.add(new InsnNode(Opcodes.IRETURN));
        ei.add(exLoopEnd);
        ei.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER, "net/neoforged/neoforge/transfer/item/ItemResource"}, 0, new Object[]{}));
        ei.add(new IincInsnNode(5, 1));
        ei.add(new JumpInsnNode(Opcodes.GOTO, exLoop));
        ei.add(exFalse);
        ei.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot"}, 0, new Object[]{}));
        ei.add(new InsnNode(Opcodes.ICONST_0));
        ei.add(new InsnNode(Opcodes.IRETURN));

        // Rewrite addToContainerItem: mutable SimpleContainer holder + syncBack on non-simulate inserts
        MethodNode add = reqMethod(cn, "addToContainerItem", "(" + playerDesc + stackDesc + stackDesc + slotDesc + "ZZ)Z");
        clearBody(add);
        InsnList ai = add.instructions;
        // locals: 0=player, 1=containerStack, 2=stack, 3=slot, 4=simulate, 5=inSlot, 6=holder, 7=rh, 8=canFit/rem, 9=taken/copy, 10=leftover
        LabelNode aFalse = new LabelNode(), aInOrSim = new LabelNode(), aDoneLeft = new LabelNode();
        ai.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "mayPickup", "(" + playerDesc + ")Z", false));
        ai.add(new JumpInsnNode(Opcodes.IFEQ, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new JumpInsnNode(Opcodes.IF_ICMPNE, aFalse));
        ai.add(new TypeInsnNode(Opcodes.NEW, sc));
        ai.add(new InsnNode(Opcodes.DUP));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/item/ItemStack"));
        ai.add(new InsnNode(Opcodes.DUP));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new InsnNode(Opcodes.AASTORE));
        ai.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, sc, "<init>", "([Lnet/minecraft/world/item/ItemStack;)V", false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$getHandler", "(" + stackDesc + playerDesc + scDesc + ")" + rhDesc, false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ai.add(new JumpInsnNode(Opcodes.IFNULL, aFalse));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ai.add(new JumpInsnNode(Opcodes.IFNE, aInOrSim));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ai.add(new JumpInsnNode(Opcodes.IFNE, aInOrSim));
        // !inSlot && !simulate
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()" + stackDesc, false));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new InsnNode(Opcodes.ACONST_NULL));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "insertItemReturnRemaining", "(" + rhDesc + stackDesc + "ZLnet/neoforged/neoforge/transfer/transaction/TransactionContext;)" + stackDesc, false));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new InsnNode(Opcodes.ISUB));
        ai.add(new VarInsnNode(Opcodes.ISTORE, 8));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ai.add(new JumpInsnNode(Opcodes.IFLE, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "safeTake", "(II" + playerDesc + ")" + stackDesc, false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ai.add(new JumpInsnNode(Opcodes.IFNE, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new InsnNode(Opcodes.ACONST_NULL));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "insertItemReturnRemaining", "(" + rhDesc + stackDesc + "ZLnet/neoforged/neoforge/transfer/transaction/TransactionContext;)" + stackDesc, false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 10));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$syncBack", "(" + stackDesc + scDesc + ")V", false));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ai.add(new JumpInsnNode(Opcodes.IFNE, aDoneLeft));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "safeInsert", "(" + stackDesc + ")" + stackDesc, false));
        ai.add(new InsnNode(Opcodes.POP));
        ai.add(aDoneLeft);
        ai.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", Opcodes.INTEGER, Opcodes.INTEGER, sc, "net/neoforged/neoforge/transfer/ResourceHandler", Opcodes.INTEGER, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new InsnNode(Opcodes.IRETURN));
        // inSlot || simulate
        ai.add(aInOrSim);
        ai.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", Opcodes.INTEGER, Opcodes.INTEGER, sc, "net/neoforged/neoforge/transfer/ResourceHandler"}, 0, new Object[]{}));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()" + stackDesc, false));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ai.add(new InsnNode(Opcodes.ACONST_NULL));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/transfer/item/ItemUtil", "insertItemReturnRemaining", "(" + rhDesc + stackDesc + "ZLnet/neoforged/neoforge/transfer/transaction/TransactionContext;)" + stackDesc, false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        LabelNode aInserted = new LabelNode();
        ai.add(new JumpInsnNode(Opcodes.IFNE, aInserted));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, aFalse));
        ai.add(aInserted);
        ai.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", Opcodes.INTEGER, Opcodes.INTEGER, sc, "net/neoforged/neoforge/transfer/ResourceHandler", "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 4));
        LabelNode aNotSim = new LabelNode();
        ai.add(new JumpInsnNode(Opcodes.IFEQ, aNotSim));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new InsnNode(Opcodes.IRETURN));
        ai.add(aNotSim);
        ai.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", Opcodes.INTEGER, Opcodes.INTEGER, sc, "net/neoforged/neoforge/transfer/ResourceHandler", "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ai.add(new MethodInsnNode(Opcodes.INVOKESTATIC, self, "oalgo$syncBack", "(" + stackDesc + scDesc + ")V", false));
        ai.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ai.add(new JumpInsnNode(Opcodes.IFEQ, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "setCount", "(I)V", false));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()" + stackDesc, false));
        ai.add(new VarInsnNode(Opcodes.ASTORE, 9));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "mayPlace", "(" + stackDesc + ")Z", false));
        ai.add(new JumpInsnNode(Opcodes.IFEQ, aFalse));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ai.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "set", "(" + stackDesc + ")V", false));
        ai.add(new InsnNode(Opcodes.ICONST_1));
        ai.add(new InsnNode(Opcodes.IRETURN));
        ai.add(aFalse);
        ai.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"net/minecraft/world/entity/player/Player", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        ai.add(new InsnNode(Opcodes.ICONST_0));
        ai.add(new InsnNode(Opcodes.IRETURN));
    }

    // 6. MineshaftElevatorPiece.fillPillarDownOrChainUp: getWorldPos(x, i, z) -> new BlockPos$MutableBlockPos(x, i, z)
    private static void patchMineshaftElevator(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "fillPillarDownOrChainUp", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                && m.name.equals("getWorldPos") && m.desc.equals("(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;")) {
                AbstractInsnNode a3 = m.getPrevious();
                AbstractInsnNode a2 = a3.getPrevious();
                AbstractInsnNode a1 = a2.getPrevious();
                AbstractInsnNode recv = a1.getPrevious();
                if (recv instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    mn.instructions.insertBefore(recv, rep);
                    mn.instructions.remove(recv);
                    mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "(III)V", false));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 getWorldPos in MineshaftElevatorPiece, got " + hits);
    }

    // 7. BlockGeneratorBlockTile.tick: null-check threadResult.get() before applyPostProcess
    private static void patchBlockGenTile(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                && m.owner.equals("net/mehvahdjukaar/supplementaries/common/worldgen/RoadSignFeature")
                && m.name.equals("applyPostProcess")) {
                AbstractInsnNode getCall = n.getPrevious();
                if (getCall instanceof TypeInsnNode) getCall = getCall.getPrevious();
                if (getCall instanceof MethodInsnNode gm && gm.name.equals("get")) {
                    // Replace: <cfg> <serverLevel> <pos> <list> applyPostProcess
                    // with helper oalgo$applySafe(cfg, serverLevel, pos, list)
                    mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$applySafe", m.desc, false));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 applyPostProcess in BlockGeneratorBlockTile, got " + hits);
        MethodNode safe = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$applySafe",
            "(Lnet/mehvahdjukaar/supplementaries/common/worldgen/RoadSignFeature$Config;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Ljava/util/List;)V",
            null, null);
        InsnList il = safe.instructions;
        LabelNode lNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/mehvahdjukaar/supplementaries/common/worldgen/RoadSignFeature", "applyPostProcess", safe.desc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/mehvahdjukaar/supplementaries/common/worldgen/RoadSignFeature$Config",
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/core/BlockPos",
            "java/util/List"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "removeBlock", "(Lnet/minecraft/core/BlockPos;Z)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(safe);
    }

    // 8. SlingshotProjectileEntity.onHitBlock: guard igniteTntHack + removeBlock with explodesWhenHitByFlamingArrow
    private static void patchSlingshotHelper(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onHitBlock", "(Lnet/minecraft/world/phys/BlockHitResult;)V");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.endsWith("TntBehavior") && m.name.equals("igniteTntHack")) {
                AbstractInsnNode rem = n.getNext();
                while (rem != null && !(rem instanceof MethodInsnNode mm && mm.name.equals("removeBlock"))) {
                    rem = rem.getNext();
                }
                if (rem == null) throw new IllegalStateException("Missing removeBlock after igniteTntHack");
                AbstractInsnNode end = rem.getNext();
                if (end == null || end.getOpcode() != Opcodes.POP) throw new IllegalStateException("Expected POP after removeBlock");
                // Remove lvlLoad, posLoad, iconst_0, removeBlock, pop; replace igniteTntHack with oalgo$igniteIfTnt
                AbstractInsnNode cur = n.getNext();
                while (cur != end) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                mn.instructions.remove(end);
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$igniteIfTnt", m.desc, false));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 igniteTntHack in SlingshotProjectileEntity, got " + hits);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$igniteIfTnt",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)V",
            null, null);
        InsnList il = h.instructions;
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/mehvahdjukaar/supplementaries/common/block/fire_behaviors/TntBehavior",
            "explodesWhenHitByFlamingArrow", "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/mehvahdjukaar/supplementaries/common/block/fire_behaviors/TntBehavior",
            "igniteTntHack", h.desc, false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "removeBlock", "(Lnet/minecraft/core/BlockPos;Z)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
    }

    // 9. SpriteUtils.savePaletteStrip: remove premature close() on normal return path (keep close in catch)
    private static void patchSpriteUtils(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "savePaletteStrip", "(Lnet/minecraft/server/packs/resources/ResourceManager;Ljava/util/List;)Lnet/mehvahdjukaar/moonlight/api/resources/textures/TextureImage;");
        clearBody(mn);
        LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode(), lNull = new LabelNode();
        InsnList il = mn.instructions;
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Exception"));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lTry);
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/mehvahdjukaar/moonlight/api/resources/textures/TextureImage", "createNew", "(II)Lnet/mehvahdjukaar/moonlight/api/resources/textures/TextureImage;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);
        Handle impl = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "lambda$savePaletteStrip$0",
            "(Ljava/util/Iterator;Lnet/mehvahdjukaar/moonlight/api/resources/textures/PixelContext;)V", false);
        il.add(new InvokeDynamicInsnNode("accept", "(Ljava/util/Iterator;)Ljava/util/function/Consumer;", bsm,
            Type.getType("(Ljava/lang/Object;)V"), impl, Type.getType("(Lnet/mehvahdjukaar/moonlight/api/resources/textures/PixelContext;)V")));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/mehvahdjukaar/moonlight/api/resources/textures/TextureImage", "forEachPixel", "(Ljava/util/function/Consumer;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(lEnd);
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", "java/util/List", "net/mehvahdjukaar/moonlight/api/resources/textures/TextureImage"}, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/mehvahdjukaar/moonlight/api/resources/textures/TextureImage", "close", "()V", false));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/server/packs/resources/ResourceManager", "java/util/List", "net/mehvahdjukaar/moonlight/api/resources/textures/TextureImage", "java/lang/Exception"}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Failed to create palette strip"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/String;Ljava/lang/Throwable;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
    }

    // 10. ModLiquidBlock.<init>: super(supplier.get(), properties), remove dead reflection
    private static void patchModLiquidBlock(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "<init>", "(Ljava/util/function/Supplier;Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;)V");
        clearBody(mn);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/material/FlowingFluid"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/LiquidBlock", "<init>",
            "(Lnet/minecraft/world/level/material/FlowingFluid;Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "fluidState", "Ljava/util/function/Supplier;"));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    // 11. SelectableContainerItemHud.onKeyPressed: flip isActive() guard + key - 39 -> key - 29
    private static void patchSelectableHud(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "onKeyPressed", "(III)Z");
        int flipped = 0, fixedOff = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("isActive") && m.desc.equals("()Z")) {
                AbstractInsnNode j = nextReal(n.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ji.setOpcode(Opcodes.IFNE);
                    flipped++;
                }
            } else if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 39) {
                AbstractInsnNode sub = nextReal(n.getNext());
                if (sub != null && sub.getOpcode() == Opcodes.ISUB) {
                    ii.operand = 29;
                    fixedOff++;
                }
            }
        }
        if (flipped != 1 || fixedOff != 1) {
            throw new IllegalStateException("SelectableContainerItemHud unexpected: flipped=" + flipped + " fixedOff=" + fixedOff);
        }
    }

    // 12. {Present,Cannon,NoticeBoard}ContainerMenu.quickMoveStack: flip second moveItemStackTo jump IFNE <-> IFEQ
    private static void patchQuickMoveInvert(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;");
        List<JumpInsnNode> jumps = new ArrayList<>();
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("moveItemStackTo")) {
                AbstractInsnNode j = nextReal(n.getNext());
                if (j instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IFEQ || ji.getOpcode() == Opcodes.IFNE)) {
                    jumps.add(ji);
                }
            }
        }
        if (jumps.size() != 2 || jumps.get(0).getOpcode() != Opcodes.IFNE || jumps.get(1).getOpcode() != Opcodes.IFEQ) {
            throw new IllegalStateException("Unexpected quickMoveStack jumps in " + cn.name + ": " + jumps.size());
        }
        jumps.get(1).setOpcode(Opcodes.IFNE);
    }

    // 13. ColorPickerScreen.currentColor: ARGB.transparent -> ARGB.opaque
    private static void patchColorPicker(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "currentColor", "()I");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/util/ARGB") && m.name.equals("transparent") && m.desc.equals("(I)I")) {
                m.name = "opaque";
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 ARGB.transparent in ColorPickerScreen, got " + hits);
    }

    // 14. FlammableLiquidBlock.burnStuffAroundLikeFire: use mutableblockpos (var 7 or found via setWithOffset) instead of pos (var 2)
    private static void patchFlammableLiquid(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "burnStuffAroundLikeFire", null);
        int mutVar = -1;
        int posVar = 2;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setWithOffset")) {
                AbstractInsnNode a = m;
                // Find the aload of receiver for setWithOffset(pos, j, l, k)
                AbstractInsnNode p = m.getPrevious().getPrevious().getPrevious().getPrevious().getPrevious();
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                    mutVar = v.var;
                    break;
                }
            }
        }
        if (mutVar < 0) throw new IllegalStateException("Could not locate mutableblockpos var in FlammableLiquidBlock");
        int hits = 0;
        boolean inSection = false;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("getIgniteOdds")) {
                inSection = true;
            }
            if (inSection && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == posVar) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx instanceof MethodInsnNode m && (m.name.equals("getBlockState") || m.name.equals("getFireSpreadSpeed") || m.name.equals("tryLightUp"))) {
                    v.var = mutVar;
                    hits++;
                } else if (nx instanceof FieldInsnNode fi && fi.name.equals("UP")) {
                    // getFireSpreadSpeed(blockstate, level, pos, Direction.UP)
                    v.var = mutVar;
                    hits++;
                } else if (nx instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 1) {
                    // tryLightUp(null, state, pos, level, FireSoundType)
                    v.var = mutVar;
                    hits++;
                }
            }
        }
        if (hits < 3) throw new IllegalStateException("Expected >=3 pos->mut replacements in FlammableLiquidBlock, got " + hits);
    }

    // 15. BarnaclesMultifaceGrowthFeature.place: mutableblockpos.setWithOffset(startPos, direction) -> mutableblockpos.move(direction)
    private static void patchBarnacles(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "place", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("setWithOffset")
                && m.desc.equals("(Lnet/minecraft/core/Vec3i;Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos$MutableBlockPos;")) {
                AbstractInsnNode dirLoad = n.getPrevious();
                AbstractInsnNode startPosLoad = dirLoad.getPrevious();
                mn.instructions.remove(startPosLoad);
                mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, m.owner, "move",
                    "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 setWithOffset in BarnaclesMultifaceGrowthFeature, got " + hits);
    }

    // 16. SpringWater.animateTick: volume nextFloat()*0.25F - 0.25F -> + 0.25F
    private static void patchSpringWater(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "animateTick", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && Float.valueOf(0.25F).equals(ldc.cst)) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx != null && nx.getOpcode() == Opcodes.FSUB) {
                    mn.instructions.set(nx, new InsnNode(Opcodes.FADD));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 volume FSUB in SpringWater, got " + hits);
    }

    // 17. FlagFromBannerRecipe.matches: null-check BANNER_PATTERNS before layers()
    private static void patchFlagFromBanner(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "matches", null);
        // Find first call to BannerPatternLayers.layers() that lacks a preceding IFNULL guard
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/level/block/entity/BannerPatternLayers") && m.name.equals("layers")) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                    mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeLayers",
                        "(Lnet/minecraft/world/level/block/entity/BannerPatternLayers;)Ljava/util/List;", false));
                    hits++;
                }
            }
        }
        if (hits < 1) throw new IllegalStateException("Expected BannerPatternLayers.layers() in FlagFromBannerRecipe");
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeLayers",
            "(Lnet/minecraft/world/level/block/entity/BannerPatternLayers;)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/block/entity/BannerPatternLayers"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BannerPatternLayers", "layers", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    // 18a. DyeBottleItem.getClosestDye(ItemStack): get -> getOrDefault(DYED_COLOR, DEFAULT_COLOR)
    //      and widen DEFAULT_COLOR to public so DyeBottleRecipe.oalgo$safeRgb never throws IllegalAccessError
    private static void patchDyeBottleItem(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("DEFAULT_COLOR") && fn.desc.equals("Lnet/minecraft/world/item/component/DyedItemColor;")) {
                fn.access = (fn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
            }
        }
        MethodNode mn = reqMethod(cn, "getClosestDye", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/DyeColor;");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/ItemStack")
                && m.name.equals("get") && m.desc.equals("(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;")) {
                mn.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "DEFAULT_COLOR", "Lnet/minecraft/world/item/component/DyedItemColor;"));
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getOrDefault",
                    "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 ItemStack.get in DyeBottleItem.getClosestDye, got " + hits);
    }

    // 18b. DyeBottleRecipe.assemble: guard null DYED_COLOR.rgb() via helper
    private static void patchDyeBottleRecipe(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "assemble", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/item/component/DyedItemColor") && m.name.equals("rgb")) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeRgb",
                    "(Lnet/minecraft/world/item/component/DyedItemColor;)I", false));
                hits++;
            }
        }
        if (hits < 2) throw new IllegalStateException("Expected >=2 DyedItemColor.rgb() in DyeBottleRecipe.assemble, got " + hits);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeRgb",
            "(Lnet/minecraft/world/item/component/DyedItemColor;)I", null, null);
        InsnList il = h.instructions;
        LabelNode lOk = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mehvahdjukaar/amendments/common/item/DyeBottleItem", "DEFAULT_COLOR", "Lnet/minecraft/world/item/component/DyedItemColor;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/DyedItemColor", "rgb", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/component/DyedItemColor"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/DyedItemColor", "rgb", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
    }

    // 19. NoticeBoardBlockTile.getPageProgress: remove truncating F2I + I2F pair
    private static void patchNoticeBoardTile(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getPageProgress", "()F");
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.F2I) {
                AbstractInsnNode nx = nextReal(n.getNext());
                if (nx != null && nx.getOpcode() == Opcodes.I2F) {
                    mn.instructions.remove(n);
                    mn.instructions.remove(nx);
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 F2I+I2F in NoticeBoardBlockTile.getPageProgress, got " + hits);
    }

    // 20. PedestalBlockTile.serverSideUpdateWhenChanged: check updated blockstate1 instead of old blockstate for hasTile()
    private static void patchPedestalTile(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "serverSideUpdateWhenChanged", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.name.equals("hasTile")) {
                // Walk back to the aload of BlockState right before getValue(ITEM_STATUS)
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof MethodInsnNode mm && mm.name.equals("getValue"))) {
                    p = p.getPrevious();
                }
                if (p != null) {
                    AbstractInsnNode fs = p.getPrevious();
                    AbstractInsnNode v = fs != null ? fs.getPrevious() : null;
                    if (v instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                        vi.var = vi.var + 2; // blockstate1 = blockstate + 2 (params: 0=this, 1=registries, 2=blockstate, 3=flag, 4=blockstate1)
                        hits++;
                    }
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 hasTile check in PedestalBlockTile.updateState, got " + hits);
    }

    // 21. TextHolder: guard executeClickCommandsIfPresent with !level.isClientSide(); set renderMessagedFiltered = flag
    private static void patchTextHolder(ClassNode cn) {
        MethodNode exec = reqMethod(cn, "executeClickCommandsIfPresent", null);
        InsnList guard = new InsnList();
        LabelNode lCont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2)); // level
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
        exec.instructions.insert(guard);

        MethodNode render = reqMethod(cn, "getRenderMessages", "(ILnet/minecraft/client/gui/Font;)Lnet/minecraft/util/FormattedCharSequence;");
        int assigned = 0;
        for (AbstractInsnNode n : render.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/client/gui/Font") && m.name.equals("split")) {
                // After storing renderMessages[line] (AASTORE), store renderMessagedFiltered = flag (var 3)
                AbstractInsnNode p = n;
                while (p != null && p.getOpcode() != Opcodes.AASTORE) p = p.getNext();
                if (p != null) {
                    InsnList st = new InsnList();
                    st.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    st.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    st.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "renderMessagedFiltered", "Z"));
                    render.instructions.insert(p, st);
                    assigned++;
                }
            }
        }
        if (assigned != 1) throw new IllegalStateException("Expected 1 Font.split store in TextHolder.getRenderMessages, got " + assigned);
    }

    // 22. ThrownGlowstickEntity.placeGlowstick: guard entire body with if (var1.isClientSide()) return;
    private static void patchGlowstick(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "placeGlowstick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/phys/BlockHitResult;)V");
        InsnList guard = new InsnList();
        LabelNode lCont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/level/Level", "net/minecraft/world/phys/BlockHitResult"}, 0, new Object[]{}));
        mn.instructions.insert(guard);
    }

    // 23. RedMerchantScreen.mouseDragged: guard Math.clamp((int)f, 0, l) by requiring canScroll(i)
    private static void patchRedMerchant(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "mouseDragged", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETFIELD && f.name.equals("isDragging")) {
                AbstractInsnNode j = nextReal(n.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    InsnList extra = new InsnList();
                    extra.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    extra.add(new VarInsnNode(Opcodes.ILOAD, 6)); // i = offers.size()
                    extra.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "canScroll", "(I)Z", false));
                    extra.add(new JumpInsnNode(Opcodes.IFEQ, ji.label));
                    mn.instructions.insert(ji, extra);
                    hits++;
                    break;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 isDragging check in RedMerchantScreen.mouseDragged, got " + hits);
    }

    // 24. BuriedTreasureMixin.addSusSand: guard body with if (!var5.isInside(var9)) return;
    private static void patchBuriedTreasure(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "addSusSand", null);
        InsnList guard = new InsnList();
        LabelNode lCont = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5)); // BoundingBox var5
        guard.add(new VarInsnNode(Opcodes.ALOAD, 9)); // MutableBlockPos var9
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "isInside", "(Lnet/minecraft/core/Vec3i;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        Type[] args = Type.getArgumentTypes(mn.desc);
        Object[] locals = new Object[1 + args.length];
        locals[0] = cn.name;
        for (int i = 0; i < args.length; i++) locals[1 + i] = args[i].getInternalName();
        guard.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        mn.instructions.insert(guard);
    }

    // 25. {Water,Lava}CauldronBlockMixin.entityInside: shrink(1) + discard only if empty instead of unconditional remove()
    private static void patchCauldronSlime(ClassNode cn, boolean water) {
        MethodNode mn = reqMethod(cn, "entityInside", null);
        int hits = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/world/entity/item/ItemEntity") && m.name.equals("remove")) {
                // preceding insns: aload itementity, getstatic DISCARDED
                AbstractInsnNode disc = n.getPrevious();
                AbstractInsnNode entLoad = disc.getPrevious();
                if (entLoad instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) {
                    mn.instructions.remove(disc);
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$consumeOne",
                        "(Lnet/minecraft/world/entity/item/ItemEntity;)V", false));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 ItemEntity.remove in " + cn.name + ", got " + hits);
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$consumeOne",
            "(Lnet/minecraft/world/entity/item/ItemEntity;)V", null, null);
        InsnList il = h.instructions;
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "shrink", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/Entity$RemovalReason", "DISCARDED", "Lnet/minecraft/world/entity/Entity$RemovalReason;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "remove", "(Lnet/minecraft/world/entity/Entity$RemovalReason;)V", false));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/item/ItemEntity"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);
    }
}
"""
# Fix switch dispatch for SlingshotProjectileEntity to call patchSlingshotHelper cleanly
JAVA_PATCHER = JAVA_PATCHER.replace("-> patchSlingshot(cn);", "-> patchSlingshotHelper(cn);")


def _run_java_patcher(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="s14_supp_asm_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        cls_dir = work / "cls"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                p = in_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(zf.read(rel))
        src = work / "PatchS14Supp.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        c = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(cls_dir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        sep = ";" if sys.platform == "win32" else ":"
        r = subprocess.run([str(java), "-cp", f"{cls_dir}{sep}{asm_cp}", "PatchS14Supp", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
        out_text = (r.stdout + r.stderr).strip()
        reps: dict[str, bytes] = {}
        if mode == "apply":
            if r.returncode != 0:
                raise RuntimeError(f"Java patcher failed:\n{out_text}")
            for rel in TARGET_CLASSES:
                p = out_dir / rel
                if p.exists():
                    reps[rel] = p.read_bytes()
        return r.returncode, out_text, reps


def check_jar(jar_path: Path) -> tuple[bool, str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for dead in DEAD_COLOR_SETS:
            if dead in names:
                issues.append(f"DEAD_COLOR_SET:{dead}")
        if GALLEON_NBT not in names:
            raise RuntimeError(f"Missing {GALLEON_NBT} in {jar_path}")
        _, nbt_changes = transform_galleon_nbt(zf.read(GALLEON_NBT))
        if nbt_changes > 0:
            issues.append(f"GALLEON_NBT:{nbt_changes}")
    rc, msg, _ = _run_java_patcher(jar_path, "check")
    if rc != 0:
        issues.append(msg)
    if issues:
        return False, "NEEDS_PATCH " + " | ".join(issues)
    return True, f"PATCHED {jar_path.name} ({msg})"


def apply_jar(jar_path: Path) -> tuple[str, str]:
    ok, msg = check_jar(jar_path)
    if ok:
        return "ALREADY_PATCHED", msg

    _, asm_msg, reps = _run_java_patcher(jar_path, "apply")
    with zipfile.ZipFile(jar_path, "r") as zf:
        galleon_new, galleon_changes = transform_galleon_nbt(zf.read(GALLEON_NBT))
    if galleon_changes > 0:
        reps[GALLEON_NBT] = galleon_new

    tmp = jar_path.with_name(jar_path.name + ".s14.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in DEAD_COLOR_SETS or is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise RuntimeError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = reps.get(info.filename)
                replaced = data is not None
                if not replaced:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if replaced else info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.compress_type = zipfile.ZIP_STORED if (info.filename.endswith(".jar") or info.is_dir()) else zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        with zipfile.ZipFile(tmp, "r") as zchk:
            bad_jij = [zi.filename for zi in zchk.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]
            if bad_jij:
                raise RuntimeError(f"Bad JiJ compression: {bad_jij}")
            if len(zchk.namelist()) != len(set(zchk.namelist())):
                raise RuntimeError("Duplicate zip entries produced")
        atomic_replace(tmp, jar_path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return "PATCHED", f"dead_removed={len(DEAD_COLOR_SETS)} galleon_changes={galleon_changes} {asm_msg}"


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="s14_supp_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [zi.filename for zi in zf.infolist() if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}")
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
