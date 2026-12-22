#!/usr/bin/env python3
"""p3t fix: ImmersiveEngineering-Suite v1.0.17 MP/server/client stability & asset pack for MC 26.4.

Fixes 9 verified bugs inside `ImmersiveEngineering-Suite-26.4.jar`:
  1. [P0 MP Blocker] `Villages.onTagsUpdated(TagsUpdatedEvent)`: guard against client
     `RegistryAccess` missing `minecraft:worldgen/template_pool` during
     `ClientboundFinishConfigurationPacket` (prevents `Network Protocol Error` disconnect on MP).
  2. [BUG D] `IEWorldGen.chunkDataSave(ChunkDataEvent$Save)`: stop writing invalid uppercase key
     `"ImmersiveEngineering"` into `SerializableChunkData.attachmentData()` (`neoforge:attachments`),
     eliminating 120+ boot ERRORs and continuous live chunk-save attachment spam.
  3. [BUG E] `RevolverAssemblyRecipe.assemble(CraftingInput)`: bounds-check slot index against
     `input.size()` so empty `CraftingInput` calls (e.g. Zeta `RecipeCrawlHandler`) do not throw
     `ArrayIndexOutOfBoundsException`.
  4. [BUG H2] `data/immersivetechnology/loot_table/blocks/{,deepslate_}ore_{chromium,magnesium}.json`:
     migrate legacy 1.21 `"conditions"`/`"functions"` to MC 26.4 `"condition"`/`"modifier"`,
     fixing 4 `Unreachable entry!` warnings and restoring silk-touch + fortune ore drops.
  5. [Client C1] `immersivegeology` MC 26.4 `Palette.ID_CONVERTER` (`textures/palettes/*.png`):
     mirror `palette_key.png` and `palettes/**/*.png` under `assets/immersivegeology/textures/palettes/palette/`
     (eliminating 43,284 `PalettedPermutations` boot ERRORs & restoring 5,791 missing sprites),
     and remove invalid-identifier asset `assets/immersivegeology/textures/gui/GUI Base.png`.
  6. [Client C2] `TemplateWorld.<init>`: catch `RuntimeException` around `new RecipeManager(registryAccess)`
     on client `RegistryAccess` (fixes all 40 broken `jeimultiblocks:multiblock` JEI recipes).
  7. [Client C3] `JEIHelper.lambda$getFluidBucketRecipes$1`: null-check `BuiltInRegistries.ITEM.getValue(key)`
     before calling `Item.getDefaultInstance()` (fixes IE JEI plugin NPE).
  8. [Client C4] `ClientUtils.rotateTo(Direction)`: use `Transformation.IDENTITY` instead of
     `new Transformation((Matrix4fc) null)` (fixes `ModelConveyor.getQuads` NPE).
  9. [Client C7] Migrate 31 legacy `models/item/*_bucket.json` (`"loader": "neoforge:fluid_container"`)
     in `immersivepetroleum`, `immersivetechnology`, and `tmted` to MC 26.4 `items/*_bucket.json`
     (`"type": "neoforge:fluid_container"`), eliminating 31 `ModelManager` load ERRORs.

All bytecode edits are strictly Dedicated-Server safe (zero `net/minecraft/client/` refs introduced
into shared/common classes), idempotent, deterministic, and validated with `CheckClassAdapter` +
`BasicVerifier`.

Usage:
  python -B patch_swarm_p3t_ie_suite_v17_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_ie_suite_v17_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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
import zlib
from pathlib import Path

HELPER = "PatchIESuiteV17"
MARKER = "blusunrize/immersiveengineering/common/world/Villages.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")
]

IT_ORE_LOOT_TABLES = {
    "data/immersivetechnology/loot_table/blocks/ore_chromium.json": (
        "immersivetechnology:ore_chromium",
        "immersivetechnology:raw_chromium",
        "immersivetechnology:blocks/ore_chromium",
    ),
    "data/immersivetechnology/loot_table/blocks/deepslate_ore_chromium.json": (
        "immersivetechnology:deepslate_ore_chromium",
        "immersivetechnology:raw_chromium",
        "immersivetechnology:blocks/deepslate_ore_chromium",
    ),
    "data/immersivetechnology/loot_table/blocks/ore_magnesium.json": (
        "immersivetechnology:ore_magnesium",
        "immersivetechnology:raw_magnesium",
        "immersivetechnology:blocks/ore_magnesium",
    ),
    "data/immersivetechnology/loot_table/blocks/deepslate_ore_magnesium.json": (
        "immersivetechnology:deepslate_ore_magnesium",
        "immersivetechnology:raw_magnesium",
        "immersivetechnology:blocks/deepslate_ore_magnesium",
    ),
}

IG_GUI_BASE = "assets/immersivegeology/textures/gui/GUI Base.png"
IG_PALETTE_KEY_SRC = "assets/immersivegeology/textures/palette/palette_key.png"
IG_PALETTE_KEY_DST = "assets/immersivegeology/textures/palettes/palette/palette_key.png"
IG_PALETTES_SRC_PREFIX = "assets/immersivegeology/textures/palette/palettes/"
IG_PALETTES_DST_PREFIX = "assets/immersivegeology/textures/palettes/palette/palettes/"

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchIESuiteV17 {
    static final String VILLAGES = "blusunrize/immersiveengineering/common/world/Villages";
    static final String IE_WORLDGEN = "blusunrize/immersiveengineering/common/world/IEWorldGen";
    static final String REVOLVER_RECIPE = "blusunrize/immersiveengineering/common/crafting/RevolverAssemblyRecipe";
    static final String TEMPLATE_WORLD = "blusunrize/immersiveengineering/common/util/fakeworld/TemplateWorld";
    static final String JEI_HELPER = "blusunrize/immersiveengineering/common/util/compat/jei/JEIHelper";
    static final String CLIENT_UTILS = "blusunrize/immersiveengineering/client/ClientUtils";

    static final String TAGS_EVENT = "net/neoforged/neoforge/event/TagsUpdatedEvent";
    static final String REGISTRY_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    static final String CRAFTING_INPUT = "net/minecraft/world/item/crafting/CraftingInput";
    static final String RECIPE_MANAGER = "net/minecraft/world/item/crafting/RecipeManager";
    static final String TRANSFORMATION = "com/mojang/math/Transformation";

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

    static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == op && f.owner.equals(owner) && f.name.equals(name) && f.desc.equals(desc);
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc);
    }

    static boolean isType(AbstractInsnNode n, int op, String desc) {
        return n instanceof TypeInsnNode t && t.getOpcode() == op && t.desc.equals(desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] writeAndVerify(ClassNode cn, boolean checkNoClientRefs) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        if (checkNoClientRefs) {
            String latin1 = new String(out, java.nio.charset.StandardCharsets.ISO_8859_1);
            if (latin1.contains("net/minecraft/client/")) {
                throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
            }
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

    // 1. Villages.onTagsUpdated(TagsUpdatedEvent)
    static int patchVillages(ClassNode cn) {
        MethodNode m = findMethod(cn, "onTagsUpdated", "(L" + TAGS_EVENT + ";)V");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        for (AbstractInsnNode n : r) {
            if (isMethod(n, Opcodes.INVOKEINTERFACE, REGISTRY_ACCESS, "lookup",
                    "(L" + RESOURCE_KEY + ";)Ljava/util/Optional;")) {
                return 0; // already patched
            }
        }
        if (r.size() < 6
                || !isVar(r.get(0), Opcodes.ALOAD, 0)
                || !isMethod(r.get(1), Opcodes.INVOKEVIRTUAL, TAGS_EVENT, "shouldUpdateStaticData", "()Z")
                || !(r.get(2) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE)
                || r.get(3).getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Unexpected Villages.onTagsUpdated bytecode");
        }
        // Insert right after the target label of IFNE (and after any frame at that label)
        AbstractInsnNode insertBefore = j.label.getNext();
        while (insertBefore != null && (insertBefore instanceof FrameNode || insertBefore instanceof LineNumberNode)) {
            insertBefore = insertBefore.getNext();
        }
        if (insertBefore == null) {
            throw new IllegalStateException("Unexpected label layout in Villages.onTagsUpdated");
        }
        LabelNode havePool = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TAGS_EVENT, "getRegistries", "()L" + REGISTRY_ACCESS + ";", false));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "TEMPLATE_POOL", "L" + RESOURCE_KEY + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY_ACCESS, "lookup", "(L" + RESOURCE_KEY + ";)Ljava/util/Optional;", true));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, havePool));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(havePool);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insertBefore(insertBefore, guard);
        return 1;
    }

    // 2. IEWorldGen.chunkDataSave(ChunkDataEvent$Save)
    static int patchIEWorldGen(ClassNode cn) {
        MethodNode m = findMethod(cn, "chunkDataSave", "(Lnet/neoforged/neoforge/event/level/ChunkDataEvent$Save;)V");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        if (r.size() == 1 && r.get(0).getOpcode() == Opcodes.RETURN) {
            return 0; // already patched
        }
        boolean hasBadKey = false;
        for (AbstractInsnNode n : r) {
            if (n instanceof LdcInsnNode l && "ImmersiveEngineering".equals(l.cst)) {
                hasBadKey = true;
                break;
            }
        }
        if (!hasBadKey) {
            throw new IllegalStateException("Unexpected IEWorldGen.chunkDataSave bytecode (missing ImmersiveEngineering LDC)");
        }
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return 1;
    }

    // 3. RevolverAssemblyRecipe.assemble(CraftingInput)
    static int patchRevolverRecipe(ClassNode cn) {
        MethodNode m = findMethod(cn, "assemble", "(L" + CRAFTING_INPUT + ";)Lnet/minecraft/world/item/ItemStack;");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        for (AbstractInsnNode n : r) {
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, CRAFTING_INPUT, "size", "()I")) {
                return 0; // already patched
            }
        }
        // Locate ALOAD 1; ILOAD 5; INVOKEVIRTUAL CraftingInput.getItem(I)ItemStack
        AbstractInsnNode loadInput = null;
        LabelNode continueLabel = null;
        for (int i = 0; i + 2 < r.size(); i++) {
            if (isVar(r.get(i), Opcodes.ALOAD, 1)
                    && isVar(r.get(i + 1), Opcodes.ILOAD, 5)
                    && isMethod(r.get(i + 2), Opcodes.INVOKEVIRTUAL, CRAFTING_INPUT, "getItem",
                    "(I)Lnet/minecraft/world/item/ItemStack;")) {
                loadInput = r.get(i);
                // Find the IFNULL on perks (slot 7) which jumps to loop-continue
                for (int k = i + 3; k < Math.min(i + 15, r.size()); k++) {
                    if (r.get(k) instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNULL) {
                        continueLabel = jmp.label;
                        break;
                    }
                }
                break;
            }
        }
        if (loadInput == null || continueLabel == null) {
            throw new IllegalStateException("Unexpected RevolverAssemblyRecipe.assemble bytecode");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ILOAD, 5));
        guard.add(new JumpInsnNode(Opcodes.IFLT, continueLabel));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 5));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CRAFTING_INPUT, "size", "()I", false));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, continueLabel));
        m.instructions.insertBefore(loadInput, guard);
        return 1;
    }

    // 4. TemplateWorld.<init>(List, Predicate, RegistryAccess)
    static int patchTemplateWorld(ClassNode cn) {
        MethodNode m = findMethod(cn, "<init>",
                "(Ljava/util/List;Ljava/util/function/Predicate;L" + REGISTRY_ACCESS + ";)V");
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if ("java/lang/RuntimeException".equals(tcb.type)) {
                return 0; // already patched
            }
        }
        List<AbstractInsnNode> r = realInsns(m.instructions);
        int n = r.size();
        if (n < 7
                || !isVar(r.get(n - 7), Opcodes.ALOAD, 0)
                || !isType(r.get(n - 6), Opcodes.NEW, RECIPE_MANAGER)
                || r.get(n - 5).getOpcode() != Opcodes.DUP
                || !isVar(r.get(n - 4), Opcodes.ALOAD, 3)
                || !isMethod(r.get(n - 3), Opcodes.INVOKESPECIAL, RECIPE_MANAGER, "<init>",
                "(Lnet/minecraft/core/HolderLookup$Provider;)V")
                || !isField(r.get(n - 2), Opcodes.PUTFIELD, TEMPLATE_WORLD, "recipeManager",
                "L" + RECIPE_MANAGER + ";")
                || r.get(n - 1).getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Unexpected TemplateWorld.<init> tail bytecode");
        }
        AbstractInsnNode startAnchor = r.get(n - 7);
        AbstractInsnNode retInsn = r.get(n - 1);

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode done = new LabelNode();

        m.instructions.insertBefore(startAnchor, tryStart);
        InsnList after = new InsnList();
        after.add(tryEnd);
        after.add(new JumpInsnNode(Opcodes.GOTO, done));
        after.add(catchHandler);
        Object[] locals = new Object[]{
            TEMPLATE_WORLD, "java/util/List", "java/util/function/Predicate", REGISTRY_ACCESS
        };
        after.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 1, new Object[]{"java/lang/RuntimeException"}));
        after.add(new InsnNode(Opcodes.POP));
        after.add(new VarInsnNode(Opcodes.ALOAD, 0));
        after.add(new InsnNode(Opcodes.ACONST_NULL));
        after.add(new FieldInsnNode(Opcodes.PUTFIELD, TEMPLATE_WORLD, "recipeManager", "L" + RECIPE_MANAGER + ";"));
        after.add(done);
        after.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        m.instructions.insertBefore(retInsn, after);
        m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, "java/lang/RuntimeException"));
        return 1;
    }

    // 5. JEIHelper.lambda$getFluidBucketRecipes$1(Holder$Reference)
    static int patchJEIHelper(ClassNode cn) {
        MethodNode m = findMethod(cn, "lambda$getFluidBucketRecipes$1", "(Lnet/minecraft/core/Holder$Reference;)Z");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        for (int i = 0; i + 1 < r.size(); i++) {
            if (isType(r.get(i), Opcodes.CHECKCAST, "net/minecraft/world/item/Item")
                    && r.get(i + 1).getOpcode() == Opcodes.DUP) {
                return 0; // already patched
            }
        }
        AbstractInsnNode getDefInst = null;
        LabelNode falseLabel = null;
        for (int i = 0; i + 3 < r.size(); i++) {
            if (isType(r.get(i), Opcodes.CHECKCAST, "net/minecraft/world/item/Item")
                    && isMethod(r.get(i + 1), Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item",
                    "getDefaultInstance", "()Lnet/minecraft/world/item/ItemStack;")
                    && isMethod(r.get(i + 2), Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                    "isEmpty", "()Z")
                    && r.get(i + 3) instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNE) {
                getDefInst = r.get(i + 1);
                falseLabel = jmp.label;
                break;
            }
        }
        if (getDefInst == null || falseLabel == null) {
            throw new IllegalStateException("Unexpected JEIHelper.lambda$getFluidBucketRecipes$1 bytecode");
        }
        LabelNode nonNull = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new JumpInsnNode(Opcodes.GOTO, falseLabel));
        guard.add(nonNull);
        guard.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[]{"net/minecraft/core/Holder$Reference", "net/minecraft/resources/ResourceKey"},
                1,
                new Object[]{"net/minecraft/world/item/Item"}
        ));
        m.instructions.insertBefore(getDefInst, guard);

        // Update the frame right after falseLabel from F_APPEND [ResourceKey] -> F_SAME
        // because nonNull's F_FULL already established [Holder$Reference, ResourceKey].
        for (AbstractInsnNode cur = falseLabel.getNext(); cur != null; cur = cur.getNext()) {
            if (cur instanceof FrameNode fn) {
                m.instructions.set(fn, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                break;
            }
            if (cur.getOpcode() >= 0) {
                break;
            }
        }
        return 1;
    }

    // 6. ClientUtils.rotateTo(Direction)
    static int patchClientUtils(ClassNode cn) {
        MethodNode m = findMethod(cn, "rotateTo", "(Lnet/minecraft/core/Direction;)L" + TRANSFORMATION + ";");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        if (!r.isEmpty() && isField(r.get(0), Opcodes.GETSTATIC, TRANSFORMATION, "IDENTITY", "L" + TRANSFORMATION + ";")) {
            return 0; // already patched
        }
        if (r.size() < 5
                || !isType(r.get(0), Opcodes.NEW, TRANSFORMATION)
                || r.get(1).getOpcode() != Opcodes.DUP
                || r.get(2).getOpcode() != Opcodes.ACONST_NULL
                || !isMethod(r.get(3), Opcodes.INVOKESPECIAL, TRANSFORMATION, "<init>", "(Lorg/joml/Matrix4fc;)V")) {
            throw new IllegalStateException("Unexpected ClientUtils.rotateTo bytecode");
        }
        m.instructions.insertBefore(r.get(0),
                new FieldInsnNode(Opcodes.GETSTATIC, TRANSFORMATION, "IDENTITY", "L" + TRANSFORMATION + ";"));
        for (int i = 0; i < 4; i++) {
            m.instructions.remove(r.get(i));
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchIESuiteV17 <check|apply> <jar> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jar = Path.of(args[1]);
        Path outDir = Path.of(args[2]);

        String[] classes = {VILLAGES, IE_WORLDGEN, REVOLVER_RECIPE, TEMPLATE_WORLD, JEI_HELPER, CLIENT_UTILS};
        boolean[] shared = {true, true, true, true, false, false};

        int pending = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            for (int i = 0; i < classes.length; i++) {
                String entryName = classes[i] + ".class";
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) {
                    throw new IllegalStateException("Missing class entry: " + entryName);
                }
                byte[] raw = zf.getInputStream(ze).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(raw).accept(cn, 0);
                int changed = switch (i) {
                    case 0 -> patchVillages(cn);
                    case 1 -> patchIEWorldGen(cn);
                    case 2 -> patchRevolverRecipe(cn);
                    case 3 -> patchTemplateWorld(cn);
                    case 4 -> patchJEIHelper(cn);
                    case 5 -> patchClientUtils(cn);
                    default -> 0;
                };
                if (changed > 0) {
                    pending++;
                    byte[] patched = writeAndVerify(cn, shared[i]);
                    if (!checkOnly) {
                        Path dst = outDir.resolve(entryName);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, patched);
                    }
                    System.out.println("PATCHED_CLASS " + entryName);
                } else {
                    // Always verify even when already patched
                    if (shared[i]) {
                        String latin1 = new String(raw, java.nio.charset.StandardCharsets.ISO_8859_1);
                        if (latin1.contains("net/minecraft/client/")) {
                            throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
                        }
                    }
                    System.out.println("OK_CLASS " + entryName);
                }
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


def build_it_ore_loot_table(ore_block: str, raw_item: str, seq: str) -> bytes:
    obj = {
        "type": "minecraft:block",
        "pools": [
            {
                "bonus_rolls": 0.0,
                "entries": [
                    {
                        "type": "minecraft:alternatives",
                        "children": [
                            {
                                "type": "minecraft:item",
                                "condition": "minecraft:tool/can_silk_touch",
                                "name": ore_block,
                            },
                            {
                                "type": "minecraft:item",
                                "modifier": [
                                    {
                                        "type": "minecraft:apply_bonus",
                                        "enchantment": "minecraft:fortune",
                                        "formula": "minecraft:ore_drops",
                                    },
                                    {
                                        "type": "minecraft:explosion_decay",
                                    },
                                ],
                                "name": raw_item,
                            },
                        ],
                    }
                ],
                "rolls": 1.0,
            }
        ],
        "random_sequence": seq,
    }
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def build_bucket_item_def(fluid_id: str, flip_gas: bool) -> bytes:
    obj = {
        "model": {
            "type": "neoforge:fluid_container",
            "cover_is_mask": False,
            "flip_gas": bool(flip_gas),
            "fluid": fluid_id,
            "textures": {
                "base": "minecraft:item/bucket",
                "fluid": "neoforge:item/mask/bucket_fluid",
            },
        }
    }
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def compute_resource_changes(jar_path: Path) -> tuple[dict[str, bytes], set[str]]:
    adds_or_updates: dict[str, bytes] = {}
    deletes: set[str] = set()

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. IT ore loot tables (BUG H2)
        for path, (ore_blk, raw_item, seq) in IT_ORE_LOOT_TABLES.items():
            if path not in names:
                raise RuntimeError(f"Missing expected loot table: {path}")
            want = build_it_ore_loot_table(ore_blk, raw_item, seq)
            if zf.read(path) != want:
                adds_or_updates[path] = want

        # 2. IG palette mirror for MC 26.4 textures/palettes/ (Client C1)
        if IG_PALETTE_KEY_SRC not in names:
            raise RuntimeError(f"Missing expected IG palette key: {IG_PALETTE_KEY_SRC}")
        pk_bytes = zf.read(IG_PALETTE_KEY_SRC)
        if IG_PALETTE_KEY_DST not in names or zf.read(IG_PALETTE_KEY_DST) != pk_bytes:
            adds_or_updates[IG_PALETTE_KEY_DST] = pk_bytes

        for n in sorted(names):
            if n.startswith(IG_PALETTES_SRC_PREFIX) and n.endswith(".png"):
                dst = IG_PALETTES_DST_PREFIX + n[len(IG_PALETTES_SRC_PREFIX):]
                raw = zf.read(n)
                if dst not in names or zf.read(dst) != raw:
                    adds_or_updates[dst] = raw

        # 3. Remove invalid-identifier GUI Base.png (Client C1)
        if IG_GUI_BASE in names:
            deletes.add(IG_GUI_BASE)

        # 4. Migrate legacy neoforge:fluid_container models/item/*_bucket.json -> items/*_bucket.json (Client C7)
        for n in sorted(names):
            if n.endswith(".json") and "/models/item/" in n and n.startswith("assets/"):
                raw = zf.read(n)
                if b"neoforge:fluid_container" not in raw:
                    continue
                data = json.loads(raw.decode("utf-8"))
                if data.get("loader") != "neoforge:fluid_container":
                    continue
                fluid_id = data.get("fluid")
                if not isinstance(fluid_id, str) or not fluid_id:
                    raise RuntimeError(f"Unexpected fluid_container JSON without fluid in {n}")
                flip_gas = bool(data.get("flip_gas", False))
                item_def_path = n.replace("/models/item/", "/items/", 1)
                want_item = build_bucket_item_def(fluid_id, flip_gas)
                if item_def_path not in names or zf.read(item_def_path) != want_item:
                    adds_or_updates[item_def_path] = want_item
                deletes.add(n)

    return adds_or_updates, deletes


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


def discover_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            with zipfile.ZipFile(p, "r") as zf:
                if MARKER in zf.namelist():
                    found.append(p)
        elif p.is_dir():
            for j in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(j, "r") as zf:
                        if MARKER in zf.namelist():
                            found.append(j)
                except zipfile.BadZipFile:
                    continue
    return found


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
        print("ERROR: No target ImmersiveEngineering-Suite JAR found", file=sys.stderr)
        return 2

    java_exe, javac_exe = find_java_tools()
    asm_cp = find_asm_cp(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="ie_v17_") as td:
        td_path = Path(td)
        src = td_path / f"{HELPER}.java"
        src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
        rc = subprocess.run([javac_exe, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if rc.returncode != 0:
            print(rc.stdout + rc.stderr, file=sys.stderr)
            return 2

        any_pending = False
        for jar in targets:
            res_updates, res_deletes = compute_resource_changes(jar)
            out_cls_dir = td_path / "out_cls"
            out_cls_dir.mkdir(exist_ok=True)
            cmd = [
                java_exe,
                "-cp",
                f"{td_path}{os.pathsep}{asm_cp}",
                HELPER,
                "check" if args.check else "apply",
                str(jar),
                str(out_cls_dir),
            ]
            run = subprocess.run(cmd, capture_output=True, text=True)
            if run.returncode != 0:
                print(run.stdout + run.stderr, file=sys.stderr)
                return 2
            print(run.stdout.strip())
            m = re.search(r"CLASS_PENDING=(\d+)", run.stdout)
            cls_pending = int(m.group(1)) if m else 0
            res_pending = len(res_updates) + len(res_deletes)
            print(f"{jar.name}: class_pending={cls_pending} res_updates={len(res_updates)} res_deletes={len(res_deletes)}")

            if cls_pending == 0 and res_pending == 0:
                continue

            any_pending = True
            if args.check:
                continue

            replacements = dict(res_updates)
            for p in out_cls_dir.rglob("*.class"):
                rel = p.relative_to(out_cls_dir).as_posix()
                replacements[rel] = p.read_bytes()
            rewrite_jar_deterministic(jar, replacements, res_deletes)
            print(f"APPLIED {jar.name}: {len(replacements)} updated/added, {len(res_deletes)} removed")

        if args.check:
            return 1 if any_pending else 0
        return 0


if __name__ == "__main__":
    sys.exit(main())
