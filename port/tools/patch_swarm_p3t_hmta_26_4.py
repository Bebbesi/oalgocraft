#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset/datapack patcher for BUG H1/H2/H5/H6
and Client C5/C6/C7 across 6 MC 26.4 JARs:

1. Mekanism-Suite-26.4.jar:
   - BUG H6: delete obsolete data/mekanism/data_maps/mekanism/chemical/chemical_solid_tag.json
     (data map removed in Mekanism 26.4).
   - Client C7: migrate 6x legacy assets/mekanism_extras/models/item/*_bucket.json
     (loader=neoforge:fluid_container) to MC 26.4 assets/mekanism_extras/items/*_bucket.json
     and delete legacy model JSONs.
   - Client C5 (JEI_MekanismMultiblocks_JeiPlugin.createWidget:174 evaporation_plant crash):
     rewrite INVOKEVIRTUAL Cached{Double,Int,Long,Boolean}Value.get() -> .getOrDefault() across
     all 10 giselle/jei_mekanism_multiblocks/client/jei/category/*.class classes so JEI startup
     before server config sync never throws IllegalStateException.
2. AE2-Suite-26.4.jar:
   - Client C5 (112x ae2cs:aggregator/* ClassCastException ItemStackTemplate -> ItemStack):
     patch com/moakiee/ae2lt/machine/largeoverload/LargeFactoryRecipes and
     com/moakiee/ae2lt/integration/recipeviewer/LargeFactoryDisplayRecipes to convert reflection
     outputs (itemOutput, output, result) via oalgo$asItemStack(Object) supporting both
     ItemStack and ItemStackTemplate.create().
   - Client C7 (12x ae2cs:*_seed.json unregistered ae2cs:grow_progress property):
     replace broken range_dispatch with each seed's base item model (ae2cs:item/<seed>_0).
   - BUG H2 (4x ae2cs ore + 7x extendedae_plus lattra_* unreachable loot tables):
     migrate legacy 1.21 "conditions"/"functions" to MC 26.4 "condition"/"modifier".
3. Worldgen-Suite-26.4.jar:
   - BUG H1: fix inverted start_height bounds in
     data/bloxysstructures/worldgen/structure/underground_structure.json
     (min_inclusive above_bottom: 24, max_inclusive absolute: -77).
   - Client C6: fix pre-1.21/texture-name mapIcon values (BANNER_RED / red_banner -> banner_red, etc.)
     in data/integrated_api/integrated_structure_map_trades/idas_maps.json to MC 26.4
     MapDecorationTypes registry keys.
4. integrated_dungeons_arise-26.4.jar:
   - Client C6: fix the same idas_maps.json mapIcon names to MC 26.4 banner_* registry keys.
5. Tinkers-Suite-26.4.jar:
   - BUG H5: make "#mantle:hide_in_display" optional (required: false) in
     data/ceramics/tags/fluid/hide_in_bucket.json.
6. spelunkery-26.4.jar:
   - Client C7 (2x neoforge:separate_transforms): migrate assets/spelunkery/items/{bunny_ears,true_crown}.json
     to MC 26.4 minecraft:select (property: minecraft:display_context, head -> _3d, fallback -> _2d)
     and delete legacy assets/spelunkery/models/item/{bunny_ears,true_crown}.json.

Strict bytecode/resource precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

MEKANISM_JEI_CLASSES = (
    "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerCoolingSimulation.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/DynamicTankCategory$DynamicTankWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/EvaporationPlantCategory$EvaporationPlantWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/FissionReactorCategory$FissionReactorCategoryWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/FusionReactorCategory$FusionReactorCategoryWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/LasersCategory$LaserWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/ResistiveHeaterCategory.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/SPSCategory$SPSWidget.class",
    "giselle/jei_mekanism_multiblocks/client/jei/category/TurbineCategory$TurbineWidget.class",
)

MEKANISM_BUCKETS = {
    "fluorinated_naquadah_uranium_fuel_bucket": "mekanism_extras:fluorinated_naquadah_uranium_fuel",
    "naquadah_hexafluoride_bucket": "mekanism_extras:naquadah_hexafluoride",
    "polonium-208_bucket": "mekanism_extras:polonium-208",
    "polonium_containing_solution_bucket": "mekanism_extras:polonium_containing_solution",
    "rich_naquadah_fuel_bucket": "mekanism_extras:rich_naquadah_fuel",
    "rich_uranium_fuel_bucket": "mekanism_extras:silicon_uranium_fuel",
}

MEKANISM_OBSOLETE_DATAMAP = "data/mekanism/data_maps/mekanism/chemical/chemical_solid_tag.json"

AE2_CLASSES = (
    "com/moakiee/ae2lt/machine/largeoverload/LargeFactoryRecipes.class",
    "com/moakiee/ae2lt/integration/recipeviewer/LargeFactoryDisplayRecipes.class",
)

AE2_SEEDS = (
    "certus_quartz_seed",
    "ember_seed",
    "ender_quartz_seed",
    "entro_crystal_seed",
    "fluix_crystal_seed",
    "irradiated_seed",
    "meteor_seed",
    "nether_quartz_seed",
    "quantum_crystal_seed",
    "redstone_crystal_seed",
    "resonating_seed",
    "rose_quartz_seed",
)

AE2_LOOT_TABLES = (
    "data/ae2cs/loot_table/blocks/certus_quartz_ore.json",
    "data/ae2cs/loot_table/blocks/charged_certus_quartz_ore.json",
    "data/ae2cs/loot_table/blocks/deepslate_certus_quartz_ore.json",
    "data/ae2cs/loot_table/blocks/deepslate_charged_certus_quartz_ore.json",
    "data/extendedae_plus/loot_table/blocks/lattra_budding_half.json",
    "data/extendedae_plus/loot_table/blocks/lattra_budding_hardly.json",
    "data/extendedae_plus/loot_table/blocks/lattra_budding_mostly.json",
    "data/extendedae_plus/loot_table/blocks/lattra_crystal_bud_large.json",
    "data/extendedae_plus/loot_table/blocks/lattra_crystal_bud_medium.json",
    "data/extendedae_plus/loot_table/blocks/lattra_crystal_bud_small.json",
    "data/extendedae_plus/loot_table/blocks/lattra_crystal_cluster.json",
)

WORLDGEN_UNDERGROUND = "data/bloxysstructures/worldgen/structure/underground_structure.json"
IDAS_MAPS = "data/integrated_api/integrated_structure_map_trades/idas_maps.json"
CERAMICS_TAG = "data/ceramics/tags/fluid/hide_in_bucket.json"
SPELUNKERY_ITEMS = ("bunny_ears", "true_crown")

BANNER_RENAMES = {
    "BANNER_RED": "banner_red",
    "red_banner": "banner_red",
    "BANNER_BROWN": "banner_brown",
    "brown_banner": "banner_brown",
    "BANNER_CYAN": "banner_cyan",
    "cyan_banner": "banner_cyan",
    "BANNER_YELLOW": "banner_yellow",
    "yellow_banner": "banner_yellow",
    "BANNER_ORANGE": "banner_orange",
    "orange_banner": "banner_orange",
    "BANNER_WHITE": "banner_white",
    "white_banner": "banner_white",
    "BANNER_BLACK": "banner_black",
    "black_banner": "banner_black",
    "BANNER_BLUE": "banner_blue",
    "blue_banner": "banner_blue",
    "BANNER_GREEN": "banner_green",
    "green_banner": "banner_green",
    "BANNER_PURPLE": "banner_purple",
    "purple_banner": "banner_purple",
    "BANNER_PINK": "banner_pink",
    "pink_banner": "banner_pink",
    "BANNER_LIME": "banner_lime",
    "lime_banner": "banner_lime",
    "BANNER_MAGENTA": "banner_magenta",
    "magenta_banner": "banner_magenta",
    "BANNER_GRAY": "banner_gray",
    "gray_banner": "banner_gray",
    "BANNER_LIGHT_GRAY": "banner_light_gray",
    "light_gray_banner": "banner_light_gray",
    "BANNER_LIGHT_BLUE": "banner_light_blue",
    "light_blue_banner": "banner_light_blue",
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class HmtaPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final Set<String> CACHED_OWNERS = Set.of(
        "mekanism/common/config/value/CachedDoubleValue",
        "mekanism/common/config/value/CachedIntValue",
        "mekanism/common/config/value/CachedLongValue",
        "mekanism/common/config/value/CachedBooleanValue"
    );

    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_STACK_TEMPLATE = "net/minecraft/world/item/ItemStackTemplate";
    static final String AS_STACK_HELPER = "oalgo$asItemStack";
    static final String AS_STACK_DESC = "(Ljava/lang/Object;)Lnet/minecraft/world/item/ItemStack;";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: HmtaPatcher <check|apply> <mekanism|ae2> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = 0;
        switch (target) {
            case "mekanism" -> {
                String[] classes = {
                    "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerCoolingSimulation.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/BoilerCategory$BoilerWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/DynamicTankCategory$DynamicTankWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/EvaporationPlantCategory$EvaporationPlantWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/FissionReactorCategory$FissionReactorCategoryWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/FusionReactorCategory$FusionReactorCategoryWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/LasersCategory$LaserWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/ResistiveHeaterCategory.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/SPSCategory$SPSWidget.class",
                    "giselle/jei_mekanism_multiblocks/client/jei/category/TurbineCategory$TurbineWidget.class"
                };
                for (String c : classes) {
                    pending += patchMekanismCachedGet(inDir, outDir, c, checkOnly);
                }
            }
            case "ae2" -> {
                pending += patchAe2LargeFactory(inDir, outDir,
                    "com/moakiee/ae2lt/machine/largeoverload/LargeFactoryRecipes.class", checkOnly);
                pending += patchAe2LargeFactory(inDir, outDir,
                    "com/moakiee/ae2lt/integration/recipeviewer/LargeFactoryDisplayRecipes.class", checkOnly);
            }
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
            }
        }
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static int patchMekanismCachedGet(Path inDir, Path outDir, String rel, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);
        int orig = 0, fixed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && CACHED_OWNERS.contains(mi.owner)) {
                    if ("get".equals(mi.name) && (mi.desc.equals("()D") || mi.desc.equals("()I") || mi.desc.equals("()J") || mi.desc.equals("()Z"))) {
                        orig++;
                    } else if ("getOrDefault".equals(mi.name) && (mi.desc.equals("()D") || mi.desc.equals("()I") || mi.desc.equals("()J") || mi.desc.equals("()Z"))) {
                        fixed++;
                    }
                }
            }
        }
        if (orig == 0 && fixed > 0) {
            System.out.println("OK_CLASS " + rel + " (calls=" + fixed + ")");
            return 0;
        }
        if (orig == 0) {
            System.err.println("PRECOND_FAIL [" + rel + "]: found 0 Cached*Value.get() or getOrDefault() calls");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel + " (orig=" + orig + ")");
            return 1;
        }
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && CACHED_OWNERS.contains(mi.owner) && "get".equals(mi.name)
                    && (mi.desc.equals("()D") || mi.desc.equals("()I") || mi.desc.equals("()J") || mi.desc.equals("()Z"))) {
                    mi.name = "getOrDefault";
                }
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("PATCHED_CLASS " + rel + " (calls=" + orig + ")");
        return 1;
    }

    static boolean isReflectionOutputProducer(AbstractInsnNode prev) {
        if (!(prev instanceof MethodInsnNode mi)) return false;
        if ("call".equals(mi.name) && "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;".equals(mi.desc)) {
            AbstractInsnNode p2 = prev.getPrevious();
            if (p2 instanceof LdcInsnNode ldc && ("result".equals(ldc.cst) || "itemOutput".equals(ldc.cst))) {
                return true;
            }
        }
        if ("java/lang/reflect/Field".equals(mi.owner) && "get".equals(mi.name)
            && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
            return true;
        }
        return false;
    }

    static MethodNode buildAsItemStackHelper() {
        // private static ItemStack oalgo$asItemStack(Object o) {
        //     if (o instanceof ItemStack s) return s;
        //     if (o instanceof ItemStackTemplate t) return t.create();
        //     return ItemStack.EMPTY;
        // }
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            AS_STACK_HELPER, AS_STACK_DESC, null, null);
        LabelNode lNotStack = new LabelNode();
        LabelNode lNotTemplate = new LabelNode();
        InsnList il = mn.instructions;

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNotStack);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK_TEMPLATE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotTemplate));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK_TEMPLATE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK_TEMPLATE, "create",
            "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNotTemplate);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.maxStack = 1;
        mn.maxLocals = 1;
        return mn;
    }

    static int patchAe2LargeFactory(Path inDir, Path outDir, String rel, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);

        boolean hasHelper = cn.methods.stream().anyMatch(m -> AS_STACK_HELPER.equals(m.name) && AS_STACK_DESC.equals(m.desc));
        List<TypeInsnNode> origCasts = new ArrayList<>();
        int fixedCalls = 0;

        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ITEM_STACK.equals(ti.desc)) {
                    if (isReflectionOutputProducer(ti.getPrevious())) {
                        origCasts.add(ti);
                    }
                } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && cn.name.equals(mi.owner) && AS_STACK_HELPER.equals(mi.name) && AS_STACK_DESC.equals(mi.desc)) {
                    fixedCalls++;
                }
            }
        }
        if (hasHelper && origCasts.isEmpty() && fixedCalls == 3) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (hasHelper || origCasts.size() != 3 || fixedCalls != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "]: expected 3 reflection ItemStack casts, found orig="
                + origCasts.size() + " fixed=" + fixedCalls + " hasHelper=" + hasHelper);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && origCasts.contains(ti)) {
                    MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, AS_STACK_HELPER, AS_STACK_DESC, false);
                    mn.instructions.set(ti, call);
                    n = call;
                }
            }
        }
        cn.methods.add(buildAsItemStackHelper());
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }
}
'''


def find_jdk_bin() -> pathlib.Path:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        p = pathlib.Path(java_home) / "bin"
        if (p / "javac.exe").exists() or (p / "javac").exists():
            return p
    for root in [
        pathlib.Path(r"C:\Program Files\Eclipse Adoptium"),
        pathlib.Path(r"C:\Program Files\Java"),
    ]:
        if root.is_dir():
            for d in sorted(root.iterdir(), reverse=True):
                b = d / "bin"
                if (b / "javac.exe").exists():
                    return b
    javac = shutil.which("javac")
    if javac:
        return pathlib.Path(javac).parent
    raise RuntimeError("No JDK found (set JAVA_HOME)")


def find_asm_cp(asm_dir: str | None) -> str:
    dirs: list[pathlib.Path] = []
    if asm_dir:
        dirs.append(pathlib.Path(asm_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    dirs.append(pathlib.Path.home() / ".gradle" / "caches")
    for d in dirs:
        if not d.is_dir():
            continue
        jars = sorted(
            {
                str(p)
                for p in d.rglob("asm*-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            }
        )
        if any("asm-tree-9." in j for j in jars) and any(
            os.path.basename(j).startswith("asm-9.") for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"No OW2 ASM 9.x jars found; pass --asm-dir (searched {dirs[:2]})")


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def migrate_condition_list(conds: list[dict]) -> object:
    if len(conds) != 1:
        raise ValueError(f"Unexpected condition list length {len(conds)}: {conds}")
    c = conds[0]
    ctype = c.get("condition")
    if ctype == "minecraft:match_tool":
        preds = c.get("predicate", {}).get("predicates", {}).get("minecraft:enchantments", [])
        if any(e.get("enchantments") == "minecraft:silk_touch" for e in preds):
            return "minecraft:tool/can_silk_touch"
        raise ValueError(f"Unexpected match_tool condition: {c}")
    if ctype == "minecraft:survives_explosion":
        return {"type": "minecraft:survives_explosion"}
    raise ValueError(f"Unsupported legacy condition type: {ctype}")


def migrate_function_list(funcs: list[dict]) -> list[dict]:
    out = []
    for f in funcs:
        fn = dict(f)
        ftype = fn.pop("function", None)
        if not ftype:
            raise ValueError(f"Missing 'function' key in {f}")
        ordered = {"type": ftype}
        ordered.update(fn)
        out.append(ordered)
    return out


def migrate_loot_entry(entry: dict) -> tuple[dict, bool]:
    changed = False
    res = dict(entry)
    if "conditions" in res:
        res["condition"] = migrate_condition_list(res.pop("conditions"))
        changed = True
    if "functions" in res:
        res["modifier"] = migrate_function_list(res.pop("functions"))
        changed = True
    if "children" in res:
        new_children = []
        for ch in res["children"]:
            mch, c = migrate_loot_entry(ch)
            new_children.append(mch)
            changed = changed or c
        res["children"] = new_children
    return res, changed


def migrate_loot_table_json(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    changed = False
    for pool in data.get("pools", []):
        if "conditions" in pool:
            pool["condition"] = migrate_condition_list(pool.pop("conditions"))
            changed = True
        new_entries = []
        for entry in pool.get("entries", []):
            me, c = migrate_loot_entry(entry)
            new_entries.append(me)
            changed = changed or c
        pool["entries"] = new_entries
    return (dump_json(data) if changed else raw), changed


def compute_mekanism_resources(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(zf.namelist())
    updates: dict[str, bytes] = {}
    deletes: set[str] = set()
    if MEKANISM_OBSOLETE_DATAMAP in names:
        deletes.add(MEKANISM_OBSOLETE_DATAMAP)
    for item_name, expected_fluid in MEKANISM_BUCKETS.items():
        legacy_model = f"assets/mekanism_extras/models/item/{item_name}.json"
        item_path = f"assets/mekanism_extras/items/{item_name}.json"
        desired = {
            "model": {
                "type": "neoforge:fluid_container",
                "cover_is_mask": False,
                "flip_gas": False,
                "fluid": expected_fluid,
                "textures": {
                    "base": "minecraft:item/bucket",
                    "fluid": "neoforge:item/mask/bucket_fluid",
                },
            }
        }
        desired_bytes = dump_json(desired)
        if legacy_model in names:
            model_obj = json.loads(zf.read(legacy_model).decode("utf-8"))
            if model_obj.get("loader") != "neoforge:fluid_container" or model_obj.get("fluid") != expected_fluid:
                raise ValueError(f"Precondition mismatch in {legacy_model}: {model_obj}")
            deletes.add(legacy_model)
            updates[item_path] = desired_bytes
        else:
            if item_path not in names:
                raise ValueError(f"Missing both {legacy_model} and {item_path}")
            cur_obj = json.loads(zf.read(item_path).decode("utf-8"))
            if cur_obj != desired:
                updates[item_path] = desired_bytes
    return updates, deletes


def compute_ae2_resources(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(zf.namelist())
    updates: dict[str, bytes] = {}
    for seed in AE2_SEEDS:
        path = f"assets/ae2cs/items/{seed}.json"
        if path not in names:
            raise ValueError(f"Missing AE2 seed item model {path}")
        desired = {"model": {"type": "minecraft:model", "model": f"ae2cs:item/{seed}_0"}}
        cur = json.loads(zf.read(path).decode("utf-8"))
        if cur != desired:
            if cur.get("model", {}).get("property") != "ae2cs:grow_progress":
                raise ValueError(f"Unexpected seed model format in {path}: {cur}")
            updates[path] = dump_json(desired)
    for lt in AE2_LOOT_TABLES:
        if lt not in names:
            raise ValueError(f"Missing AE2 loot table {lt}")
        new_bytes, changed = migrate_loot_table_json(zf.read(lt))
        if changed:
            updates[lt] = new_bytes
    return updates, set()


def patch_idas_maps_bytes(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    changed = False
    for entries in data.get("villagerMaps", {}).values():
        for e in entries:
            icon = e.get("mapIcon")
            if icon in BANNER_RENAMES:
                e["mapIcon"] = BANNER_RENAMES[icon]
                changed = True
    for entries in data.get("wanderingTraderMap", {}).values():
        for e in entries:
            icon = e.get("mapIcon")
            if icon in BANNER_RENAMES:
                e["mapIcon"] = BANNER_RENAMES[icon]
                changed = True
    return (dump_json(data) if changed else raw), changed


def compute_worldgen_resources(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(zf.namelist())
    updates: dict[str, bytes] = {}
    if WORLDGEN_UNDERGROUND not in names or IDAS_MAPS not in names:
        raise ValueError("Missing expected Worldgen-Suite data files")
    ug = json.loads(zf.read(WORLDGEN_UNDERGROUND).decode("utf-8"))
    sh = ug.get("start_height", {})
    if sh.get("min_inclusive") == {"absolute": -77} and sh.get("max_inclusive") == {"above_bottom": 24}:
        sh["min_inclusive"] = {"above_bottom": 24}
        sh["max_inclusive"] = {"absolute": -77}
        updates[WORLDGEN_UNDERGROUND] = dump_json(ug)
    elif sh.get("min_inclusive") == {"above_bottom": 24} and sh.get("max_inclusive") == {"absolute": -77}:
        pass
    else:
        raise ValueError(f"Unexpected underground_structure start_height: {sh}")
    new_idas, changed = patch_idas_maps_bytes(zf.read(IDAS_MAPS))
    if changed:
        updates[IDAS_MAPS] = new_idas
    return updates, set()


def compute_idas_resources(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    if IDAS_MAPS not in set(zf.namelist()):
        raise ValueError(f"Missing {IDAS_MAPS}")
    new_idas, changed = patch_idas_maps_bytes(zf.read(IDAS_MAPS))
    return ({IDAS_MAPS: new_idas} if changed else {}), set()


def compute_tinkers_resources(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    if CERAMICS_TAG not in set(zf.namelist()):
        raise ValueError(f"Missing {CERAMICS_TAG}")
    data = json.loads(zf.read(CERAMICS_TAG).decode("utf-8"))
    vals = data.get("values")
    if not isinstance(vals, list):
        raise ValueError(f"Invalid tag format in {CERAMICS_TAG}")
    has_raw = "#mantle:hide_in_display" in vals
    has_opt = {"id": "#mantle:hide_in_display", "required": False} in vals
    if has_raw and not has_opt:
        data["values"] = [
            {"id": "#mantle:hide_in_display", "required": False} if v == "#mantle:hide_in_display" else v
            for v in vals
        ]
        return {CERAMICS_TAG: dump_json(data)}, set()
    if not has_raw and has_opt:
        return {}, set()
    raise ValueError(f"Unexpected values in {CERAMICS_TAG}: {vals}")


def compute_spelunkery_resources(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], set[str]]:
    names = set(zf.namelist())
    updates: dict[str, bytes] = {}
    deletes: set[str] = set()
    for item in SPELUNKERY_ITEMS:
        item_path = f"assets/spelunkery/items/{item}.json"
        legacy_model = f"assets/spelunkery/models/item/{item}.json"
        desired = {
            "model": {
                "type": "minecraft:select",
                "property": "minecraft:display_context",
                "cases": [
                    {
                        "when": "head",
                        "model": {
                            "type": "minecraft:model",
                            "model": f"spelunkery:item/{item}_3d",
                        },
                    }
                ],
                "fallback": {
                    "type": "minecraft:model",
                    "model": f"spelunkery:item/{item}_2d",
                },
            }
        }
        desired_bytes = dump_json(desired)
        if item_path not in names:
            raise ValueError(f"Missing {item_path}")
        cur = json.loads(zf.read(item_path).decode("utf-8"))
        if legacy_model in names:
            m = json.loads(zf.read(legacy_model).decode("utf-8"))
            if m.get("loader") != "neoforge:separate_transforms":
                raise ValueError(f"Unexpected loader in {legacy_model}: {m}")
            deletes.add(legacy_model)
            updates[item_path] = desired_bytes
        else:
            if cur != desired:
                updates[item_path] = desired_bytes
    return updates, deletes


def detect_target(jar_path: pathlib.Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if all(c in names for c in MEKANISM_JEI_CLASSES):
        return "mekanism"
    if all(c in names for c in AE2_CLASSES):
        return "ae2"
    if WORLDGEN_UNDERGROUND in names and IDAS_MAPS in names:
        return "worldgen"
    if IDAS_MAPS in names:
        return "idas"
    if CERAMICS_TAG in names:
        return "tinkers"
    if all(f"assets/spelunkery/items/{i}.json" in names for i in SPELUNKERY_ITEMS):
        return "spelunkery"
    raise RuntimeError(f"Unrecognized target JAR: {jar_path}")


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes], deletes: set[str]
) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            by_name: dict[str, tuple[int, bytes]] = {}
            for info in zin.infolist():
                if info.is_dir() or info.filename in deletes:
                    continue
                by_name[info.filename] = (info.compress_type, zin.read(info.filename))
            for k, v in replacements.items():
                ctype = by_name[k][0] if k in by_name else zipfile.ZIP_DEFLATED
                by_name[k] = (ctype, v)
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for name in sorted(by_name.keys()):
                    ctype, data = by_name[name]
                    zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                    zi.compress_type = ctype
                    zi.external_attr = 0o644 << 16
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="BUG H + Client C5/C6/C7 patcher for Mekanism, AE2, Worldgen, IDAS, Tinkers, Spelunkery")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jdk = find_jdk_bin()
    javac = str(jdk / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_cp(args.asm_dir)

    overall_pending = 0
    with tempfile.TemporaryDirectory(prefix="hmta_patch_") as td:
        td_path = pathlib.Path(td)
        src = td_path / "HmtaPatcher.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        build_dir = td_path / "build"
        build_dir.mkdir()
        subprocess.run([javac, "-cp", asm_cp, "-d", str(build_dir), str(src)], check=True)
        run_cp = f"{build_dir}{os.pathsep}{asm_cp}"

        for raw_p in args.paths:
            jar_path = pathlib.Path(raw_p)
            if not jar_path.is_file():
                print(f"ERROR: missing JAR {jar_path}", file=sys.stderr)
                return 2
            try:
                target = detect_target(jar_path)
            except RuntimeError as ex:
                print(f"PRECOND_FAIL: {ex}", file=sys.stderr)
                return 2

            class_updates: dict[str, bytes] = {}
            class_pending = 0
            if target in ("mekanism", "ae2"):
                classes = MEKANISM_JEI_CLASSES if target == "mekanism" else AE2_CLASSES
                in_dir = td_path / f"in_{target}_{jar_path.stem}"
                out_dir = td_path / f"out_{target}_{jar_path.stem}"
                in_dir.mkdir(parents=True, exist_ok=True)
                out_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(jar_path, "r") as zf:
                    for cls in classes:
                        dst = in_dir / cls
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        dst.write_bytes(zf.read(cls))
                sub_mode = "check" if args.check else "apply"
                res = subprocess.run(
                    [java, "-cp", run_cp, "HmtaPatcher", sub_mode, target, str(in_dir), str(out_dir)],
                    capture_output=True,
                    text=True,
                )
                if res.stdout:
                    print(res.stdout.rstrip())
                if res.stderr:
                    print(res.stderr.rstrip(), file=sys.stderr)
                if res.returncode == 2:
                    return 2
                if res.returncode not in (0, 1):
                    return res.returncode
                if res.returncode == 1:
                    class_pending = 1
                if not args.check:
                    for cls in classes:
                        p = out_dir / cls
                        if p.exists():
                            class_updates[cls] = p.read_bytes()

            try:
                with zipfile.ZipFile(jar_path, "r") as zf:
                    if target == "mekanism":
                        res_updates, res_deletes = compute_mekanism_resources(zf)
                    elif target == "ae2":
                        res_updates, res_deletes = compute_ae2_resources(zf)
                    elif target == "worldgen":
                        res_updates, res_deletes = compute_worldgen_resources(zf)
                    elif target == "idas":
                        res_updates, res_deletes = compute_idas_resources(zf)
                    elif target == "tinkers":
                        res_updates, res_deletes = compute_tinkers_resources(zf)
                    elif target == "spelunkery":
                        res_updates, res_deletes = compute_spelunkery_resources(zf)
                    else:
                        raise ValueError(target)
            except Exception as ex:
                print(f"PRECOND_FAIL [{jar_path.name}]: {ex}", file=sys.stderr)
                return 2

            print(
                f"{jar_path.name} ({target}): class_pending={class_pending} "
                f"res_updates={len(res_updates)} res_deletes={len(res_deletes)}"
            )
            if args.check:
                if class_pending or res_updates or res_deletes:
                    overall_pending += 1
            else:
                all_updates = dict(res_updates)
                all_updates.update(class_updates)
                if all_updates or res_deletes:
                    rewrite_jar_deterministic(jar_path, all_updates, res_deletes)
                    print(
                        f"APPLIED {jar_path.name} ({target}): {len(all_updates)} updated, "
                        f"{len(res_deletes)} deleted | sha256={sha256_file(jar_path)}"
                    )
                else:
                    print(f"NOOP {jar_path.name} ({target}): already patched | sha256={sha256_file(jar_path)}")

    if args.check and overall_pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
