#!/usr/bin/env python3
"""p3t fix: Server BUGs C, F, G + Hexerei JEI C5 for MC 26.4.

Fixes 4 verified bugs across 3 mods (`arphex`, `hexerei`, `the_bumblezone`):
  1. [BUG C — `arphex-26.4.jar`] `net/arphex/world/features/StructureFeature.place`:
     clamps `StructurePlaceSettings.setBoundingBox(...)` to `WorldGenRegion`'s exact writable
     chunk bounds (`isWithinWriteZone` radius 0 or 1), eliminating 659+
     `Detected setBlock in a far chunk ... currently generating: arphex:high_large_dust_slab` ERRORs.
  2. [BUG F — `hexerei-26.4.jar`] removes obsolete 1.21 `data/neoforge/loot_modifiers/global_loot_modifiers.json`
     (NeoForge 26.4 `LootModifierManager` loads `data/*/loot_modifiers/*.json` directly and fails
     parsing the legacy manifest with `No key type in MapLike[...]`).
  3. [Client C5 — `hexerei-26.4.jar`] `net/joefoxe/hexerei/fluid/PotionMixingRecipes`:
     removes the broken `if (mixingRecipes.isEmpty())` fallback in `createRecipes` that called
     `Ingredient.of(new ItemLike[0])` (throwing `UnsupportedOperationException: Ingredients can't be empty`
     in MC 26.4 and breaking `hexerei:jei_plugin`), and updates `createRecipe` to build
     `NonNullList.copyOf(List.of(ingredient, ingredient))` instead of padding 6 slots with empty ingredients.
  4. [BUG G — `the_bumblezone-26.4.jar`] `data/the_bumblezone/bz_pollen_puff_entity_flowers/goety.json`:
     fixes entity registry ID typos `goety:jungle_zombie_servent` -> `goety:jungle_zombie_servant`
     and `goety:mossy_skeleton_servent` -> `goety:mossy_skeleton_servant`, eliminating 3 boot ERRORs.

All bytecode edits are strictly Dedicated-Server safe (zero `net/minecraft/client/` refs),
idempotent, deterministic, and validated with `CheckClassAdapter` + `BasicVerifier`.

Usage:
  python -B patch_swarm_p3t_server_bugs_cfg_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_server_bugs_cfg_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HELPER = "PatchServerBugsCFG"
MARKER_ARPHEX = "net/arphex/world/features/StructureFeature.class"
MARKER_HEXEREI = "net/joefoxe/hexerei/fluid/PotionMixingRecipes.class"
MARKER_BZ = "data/the_bumblezone/bz_pollen_puff_entity_flowers/goety.json"

HEX_LEGACY_GLM = "data/neoforge/loot_modifiers/global_loot_modifiers.json"
HEX_REQ_MODIFIERS = (
    "data/hexerei/loot_modifiers/animal_fat_drops.json",
    "data/hexerei/loot_modifiers/sage_seed_drops.json",
)

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchServerBugsCFG {
    static final String ARPHEX_SF = "net/arphex/world/features/StructureFeature";
    static final String HEX_PMR = "net/joefoxe/hexerei/fluid/PotionMixingRecipes";

    static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    static final String SPS = "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BBOX = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    static final String FLUID_MIX_RECIPE = "net/joefoxe/hexerei/data/recipes/FluidMixingRecipe";
    static final String HEAT_COND = "net/joefoxe/hexerei/data/recipes/FluidMixingRecipe$HeatCondition";
    static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == var;
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        String latin1 = new String(out, java.nio.charset.StandardCharsets.ISO_8859_1);
        if (latin1.contains("net/minecraft/client/")) {
            throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
        }

        ClassNode v = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(v, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(v.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "." + mn.name + mn.desc + ": " + e, e);
            }
        }
        return out;
    }

    // 1. Arphex StructureFeature.place: clamp StructurePlaceSettings bounding box to WorldGenRegion write zone
    static int patchArphex(ClassNode cn) {
        MethodNode m = findMethod(cn, "place",
                "(L" + WGL + ";Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;L" + BLOCK_POS + ";)Z");
        for (MethodNode cand : cn.methods) {
            if ("oalgo$clampWriteBounds".equals(cand.name)) {
                return 0; // already patched
            }
        }
        List<AbstractInsnNode> r = realInsns(m.instructions);
        AbstractInsnNode storeSettings = null;
        for (int i = 0; i + 1 < r.size(); i++) {
            if (isMethod(r.get(i), Opcodes.INVOKEVIRTUAL, SPS, "addProcessor",
                    "(Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessor;)L" + SPS + ";")
                    && isVar(r.get(i + 1), Opcodes.ASTORE, 9)) {
                storeSettings = r.get(i + 1);
                break;
            }
        }
        if (storeSettings == null) {
            throw new IllegalStateException("Unexpected Arphex StructureFeature.place bytecode");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new VarInsnNode(Opcodes.ALOAD, 9));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ARPHEX_SF, "oalgo$clampWriteBounds",
                "(L" + WGL + ";L" + SPS + ";)V", false));
        m.instructions.insert(storeSettings, call);

        // Emit private static void oalgo$clampWriteBounds(WorldGenLevel level, StructurePlaceSettings settings)
        // locals: 0=WorldGenLevel, 1=StructurePlaceSettings, 2=WorldGenRegion, 3=ChunkPos, 4=int r
        MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$clampWriteBounds",
                "(L" + WGL + ";L" + SPS + ";)V",
                null,
                null
        );
        InsnList ins = h.instructions;
        LabelNode notRegion = new LabelNode();
        LabelNode radZero = new LabelNode();
        LabelNode haveRad = new LabelNode();

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, notRegion));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "getCenter", "()L" + CHUNK_POS + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // int r = region.isWithinWriteZone(new BlockPos((center.x() + 1) << 4, level.getMinY(), center.z() << 4)) ? 1 : 0;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.NEW, BLOCK_POS));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getMinY", "()I", true));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_POS, "<init>", "(III)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BLOCK_POS + ";)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, radZero));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, haveRad));

        Object[] fullLocals = new Object[]{WGL, SPS, WGR, CHUNK_POS};
        ins.add(radZero);
        ins.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.ICONST_0));

        ins.add(haveRad);
        ins.add(new FrameNode(Opcodes.F_FULL, fullLocals.length, fullLocals, 1, new Object[]{Opcodes.INTEGER}));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));

        // settings.setBoundingBox(new BoundingBox((cx-r)<<4, minY, (cz-r)<<4, ((cx+r)<<4)+15, maxY, ((cz+r)<<4)+15))
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new TypeInsnNode(Opcodes.NEW, BBOX));
        ins.add(new InsnNode(Opcodes.DUP));
        // minX
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHL));
        // minY
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getMinY", "()I", true));
        // minZ
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHL));
        // maxX
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        ins.add(new InsnNode(Opcodes.IADD));
        // maxY
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getMaxY", "()I", true));
        // maxZ
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new InsnNode(Opcodes.ICONST_4));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BBOX, "<init>", "(IIIIII)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPS, "setBoundingBox", "(L" + BBOX + ";)L" + SPS + ";", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(notRegion);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{WGL, SPS}, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(h);
        return 1;
    }

    // 2. Hexerei PotionMixingRecipes: remove empty Ingredient.of(new ItemLike[0]) in createRecipes & createRecipe
    static int patchHexerei(ClassNode cn) {
        int changed = 0;

        // 2a. createRecipes(Level): remove `if (mixingRecipes.isEmpty()) { mixingRecipes.add(createRecipe(Ingredient.of(empty), ...)); }`
        MethodNode m = findMethod(cn, "createRecipes", "(Lnet/minecraft/world/level/Level;)Ljava/util/List;");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        boolean hasEmptyOf = false;
        for (AbstractInsnNode n : r) {
            if (isMethod(n, Opcodes.INVOKESTATIC, INGREDIENT, "of", "([Lnet/minecraft/world/level/ItemLike;)L" + INGREDIENT + ";")) {
                hasEmptyOf = true;
                break;
            }
        }
        if (hasEmptyOf) {
            // Find: ALOAD 1; INVOKEINTERFACE List.isEmpty()Z; IFEQ L_ret ... L_ret: ALOAD 1; ARETURN
            int startIdx = -1;
            int endIdx = -1;
            for (int i = 0; i + 2 < r.size(); i++) {
                if (isVar(r.get(i), Opcodes.ALOAD, 1)
                        && isMethod(r.get(i + 1), Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z")
                        && r.get(i + 2) instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ) {
                    startIdx = i;
                    // Remove everything from startIdx up to (not including) the target of jmp (ALOAD 1; ARETURN)
                    AbstractInsnNode targetReal = jmp.label.getNext();
                    while (targetReal != null && targetReal.getOpcode() < 0) {
                        targetReal = targetReal.getNext();
                    }
                    for (int k = i + 3; k < r.size(); k++) {
                        if (r.get(k) == targetReal) {
                            endIdx = k;
                            break;
                        }
                    }
                    break;
                }
            }
            if (startIdx < 0 || endIdx < 0) {
                throw new IllegalStateException("Unexpected Hexerei PotionMixingRecipes.createRecipes bytecode");
            }
            // Also remove the FrameNode right after jmp.label (since no branch jumps to jmp.label anymore!)
            LabelNode retLabel = ((JumpInsnNode) r.get(startIdx + 2)).label;
            for (int k = startIdx; k < endIdx; k++) {
                m.instructions.remove(r.get(k));
            }
            for (AbstractInsnNode cur = retLabel.getNext(); cur != null; cur = cur.getNext()) {
                if (cur instanceof FrameNode fn) {
                    m.instructions.remove(fn);
                    break;
                }
                if (cur.getOpcode() >= 0) break;
            }
            changed++;
        }

        // 2b. createRecipe(Ingredient, FluidStack, FluidStack): use NonNullList.copyOf(List.of(ing, ing))
        MethodNode cr = findMethod(cn, "createRecipe",
                "(L" + INGREDIENT + ";L" + FLUID_STACK + ";L" + FLUID_STACK + ";)L" + FLUID_MIX_RECIPE + ";");
        List<AbstractInsnNode> rc = realInsns(cr.instructions);
        boolean crHasEmptyOf = false;
        for (AbstractInsnNode n : rc) {
            if (isMethod(n, Opcodes.INVOKESTATIC, INGREDIENT, "of", "([Lnet/minecraft/world/level/ItemLike;)L" + INGREDIENT + ";")) {
                crHasEmptyOf = true;
                break;
            }
        }
        if (crHasEmptyOf) {
            cr.instructions.clear();
            cr.tryCatchBlocks.clear();
            cr.localVariables = null;
            InsnList ins = cr.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/util/List;", true));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NON_NULL_LIST, "copyOf",
                    "(Ljava/util/Collection;)L" + NON_NULL_LIST + ";", false));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
            ins.add(new TypeInsnNode(Opcodes.NEW, FLUID_MIX_RECIPE));
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, HEAT_COND, "HEATED", "L" + HEAT_COND + ";"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FLUID_MIX_RECIPE, "<init>",
                    "(L" + NON_NULL_LIST + ";L" + FLUID_STACK + ";L" + FLUID_STACK + ";L" + HEAT_COND + ";)V", false));
            ins.add(new InsnNode(Opcodes.ARETURN));
            changed++;
        }

        return changed;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: PatchServerBugsCFG <check|apply> <arphex|hexerei> <jar> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        String mod = args[1];
        Path jar = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        String entryName = ("arphex".equals(mod) ? ARPHEX_SF : HEX_PMR) + ".class";

        int pending = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) {
                throw new IllegalStateException("Missing class entry: " + entryName);
            }
            byte[] raw = zf.getInputStream(ze).readAllBytes();
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, 0);
            int changed = "arphex".equals(mod) ? patchArphex(cn) : patchHexerei(cn);
            if (changed > 0) {
                pending++;
                byte[] patched = writeAndVerify(cn);
                if (!checkOnly) {
                    Path dst = outDir.resolve(entryName);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, patched);
                }
                System.out.println("PATCHED_CLASS " + entryName);
            } else {
                System.out.println("OK_CLASS " + entryName);
            }
        }
        System.out.println("CLASS_PENDING=" + pending);
    }
}
"""


def find_java_tools() -> tuple[str, str]:
    candidates: list[Path] = []
    jh = os.environ.get("JAVA_HOME")
    if jh:
        candidates.append(Path(jh) / "bin")
    for base in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")):
        if base.is_dir():
            for child in sorted(base.iterdir(), reverse=True):
                candidates.append(child / "bin")
    exe = ".exe" if os.name == "nt" else ""
    for b in candidates:
        j = b / f"java{exe}"
        jc = b / f"javac{exe}"
        if j.is_file() and jc.is_file():
            return str(j), str(jc)
    return "java", "javac"


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    jars: list[str] = []
    for d in dirs:
        if not d:
            continue
        p = Path(d)
        if p.is_dir():
            jars.extend(str(j) for j in sorted(p.rglob("*.jar")))
    if not jars:
        raise RuntimeError(f"No OW2 ASM jars found in {dirs}; pass --asm-dir")
    return os.pathsep.join(jars)


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes], deletes: set[str]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[int, bytes]] = {}
        for info in zin.infolist():
            name = info.filename
            if name in deletes or SIG_RE.match(name):
                continue
            if name in replacements:
                entries[name] = (zipfile.ZIP_DEFLATED, replacements[name])
            else:
                entries[name] = (info.compress_type, zin.read(name))
        for name, data in replacements.items():
            if name not in entries and name not in deletes:
                entries[name] = (zipfile.ZIP_DEFLATED, data)

    with zipfile.ZipFile(tmp_path, "w") as zout:
        for name in sorted(entries.keys()):
            ctype, data = entries[name]
            zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
            if name.endswith("/") or ctype == zipfile.ZIP_STORED:
                zi.compress_type = zipfile.ZIP_STORED
                zout.writestr(zi, data)
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compresslevel=DEFLATE_LEVEL)

    with zipfile.ZipFile(tmp_path, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_path.unlink(missing_ok=True)
            raise RuntimeError(f"Corrupt zip entry after write: {bad}")

    os.replace(tmp_path, jar_path)


def discover_targets(paths: list[str]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if (p.is_file() and p.suffix.lower() == ".jar") else sorted(p.glob("*.jar")) if p.is_dir() else []
        for j in cands:
            rj = j.resolve()
            if rj in seen:
                continue
            try:
                with zipfile.ZipFile(j, "r") as zf:
                    names = set(zf.namelist())
            except zipfile.BadZipFile:
                continue
            if MARKER_ARPHEX in names:
                found.append(("arphex", j))
                seen.add(rj)
            elif MARKER_HEXEREI in names:
                found.append(("hexerei", j))
                seen.add(rj)
            elif MARKER_BZ in names:
                found.append(("bumblezone", j))
                seen.add(rj)
    return found


def patch_bz_goety_json(jar_path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(MARKER_BZ).decode("utf-8")
    obj = json.loads(raw)
    changed = False
    new_obj: dict[str, object] = {}
    for k, v in obj.items():
        if k == "goety:jungle_zombie_servent":
            new_obj["goety:jungle_zombie_servant"] = v
            changed = True
        elif k == "goety:mossy_skeleton_servent":
            new_obj["goety:mossy_skeleton_servant"] = v
            changed = True
        else:
            new_obj[k] = v
    if not changed:
        if "goety:jungle_zombie_servant" not in obj or "goety:mossy_skeleton_servant" not in obj:
            raise RuntimeError("Unexpected bumblezone goety.json keys (neither servent nor servant)")
        return {}
    return {MARKER_BZ: (json.dumps(new_obj, indent=2) + "\n").encode("utf-8")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    targets = discover_targets(args.paths)
    if not targets:
        print("ERROR: No target arphex/hexerei/the_bumblezone JARs found", file=sys.stderr)
        return 2

    java_exe, javac_exe = find_java_tools()
    asm_cp = find_asm_cp(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="cfg_v17_") as td:
        td_path = Path(td)
        src = td_path / f"{HELPER}.java"
        src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
        rc = subprocess.run([javac_exe, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if rc.returncode != 0:
            print(rc.stdout + rc.stderr, file=sys.stderr)
            return 2

        any_pending = False
        for kind, jar in targets:
            replacements: dict[str, bytes] = {}
            deletes: set[str] = set()
            cls_pending = 0

            if kind in ("arphex", "hexerei"):
                out_cls_dir = td_path / f"out_{kind}"
                out_cls_dir.mkdir(exist_ok=True)
                run = subprocess.run(
                    [java_exe, "-cp", f"{td_path}{os.pathsep}{asm_cp}", HELPER,
                     "check" if args.check else "apply", kind, str(jar), str(out_cls_dir)],
                    capture_output=True, text=True
                )
                if run.returncode != 0:
                    print(run.stdout + run.stderr, file=sys.stderr)
                    return 2
                print(run.stdout.strip())
                m = re.search(r"CLASS_PENDING=(\d+)", run.stdout)
                cls_pending = int(m.group(1)) if m else 0
                if not args.check:
                    for p in out_cls_dir.rglob("*.class"):
                        replacements[p.relative_to(out_cls_dir).as_posix()] = p.read_bytes()

                if kind == "hexerei":
                    with zipfile.ZipFile(jar, "r") as zf:
                        names = set(zf.namelist())
                    for req in HEX_REQ_MODIFIERS:
                        if req not in names:
                            raise RuntimeError(f"Missing required hexerei loot modifier: {req}")
                    if HEX_LEGACY_GLM in names:
                        deletes.add(HEX_LEGACY_GLM)

            elif kind == "bumblezone":
                replacements.update(patch_bz_goety_json(jar))

            total_pending = cls_pending + len(replacements) + len(deletes)
            print(f"{jar.name} ({kind}): class_pending={cls_pending} res_updates={len(replacements) - (0 if args.check else cls_pending)} res_deletes={len(deletes)}")

            if total_pending == 0:
                continue

            any_pending = True
            if args.check:
                continue

            rewrite_jar_deterministic(jar, replacements, deletes)
            print(f"APPLIED {jar.name}: {len(replacements)} updated/added, {len(deletes)} removed")

        if args.check:
            return 1 if any_pending else 0
        return 0


if __name__ == "__main__":
    sys.exit(main())
