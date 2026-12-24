#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave A performance patcher for AE2-Suite-26.4.jar (#3121):
1. com/moakiee/ae2lt/machine/overloadfactory/recipe/InscriberProcessorRecipeLoader:
   - Delegates withDerived(...) to OalgoInscriberLoaderOpt.withDerived(...):
     * Replaces Stream pipeline with direct loop for PackResources lookup.
     * Reuses a single byte[16384] buffer across all ~45,000 recipe resources and performs
       a zero-alloc ASCII byte pre-filter for SOURCE_TYPES ("ae2:inscriber",
       "crafting_shaped", "crafting_shapeless", "overload_processing") before invoking
       StrictJsonParser.parse(String), skipping BufferedReader + Gson AST creation on
       non-matching mod recipes (~25,000+ files).
     * Avoids copying the 45,000-entry map when 0 derived recipes are produced.
   - Hoists ConditionalOps.createConditionalCodec(Recipe.DIRECT_CODEC) out of the
     addRecipes(...) loop into a static cached field on OalgoInscriberLoaderOpt.
2. appeng/util/CraftingRecipeUtil#getResult(Recipe<?>):
   - Delegates to OalgoCraftingResultCache.getResult(Recipe<?>) backed by a synchronized
     WeakHashMap<Recipe<?>, ItemStack>, returning cached.copy() (or ItemStack.EMPTY) to
     avoid repeated Recipe.display() / SlotDisplay allocations (~575 MB).
3. appeng/hooks/ticking/TickHandler#onServerLevelTickStart(LevelTickEvent$Pre):
   - Skips processQueue(null, level) + callQueue.put(level, null) when callQueue.remove(level)
     returns null (zero HashMap$Node churn on idle dimensions, zero new StackMapTable frames).

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS; preserves ZIP_STORED on
META-INF/jarjar/*.jar entries; deterministic timestamps; atomic rewrite.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MARKER_INSCRIBER = "com/moakiee/ae2lt/machine/overloadfactory/recipe/OalgoInscriberLoaderOpt.class"
MARKER_CRAFTING = "appeng/util/OalgoCraftingResultCache.class"
TARGET_INSCRIBER = "com/moakiee/ae2lt/machine/overloadfactory/recipe/InscriberProcessorRecipeLoader.class"
TARGET_CRAFTING = "appeng/util/CraftingRecipeUtil.class"
TARGET_TICK = "appeng/hooks/ticking/TickHandler.class"

FIXED_DT = (2026, 1, 1, 0, 0, 0)


def _find_jdk_bin(tool: str) -> str:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{tool}.exe",
        Path(os.environ.get("JAVA_HOME", "")) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return tool


def _find_asm_jars() -> list[str]:
    roots = [
        r"C:\oalgocraft\_build\porter-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\_worldgen_bench\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gradle-9.4.1\lib",
    ]
    for r in roots:
        if not os.path.isdir(r):
            continue
        asm = sorted(glob.glob(os.path.join(r, "**", "asm-9.*.jar"), recursive=True))
        tree = sorted(glob.glob(os.path.join(r, "**", "asm-tree-9.*.jar"), recursive=True))
        if asm and tree:
            return [asm[-1], tree[-1]]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm + asm-tree) JARs")


STUB_FILES: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public final class Identifier {
    public String getNamespace() { return null; }
}
""",
    "net/minecraft/resources/FileToIdConverter.java": """
package net.minecraft.resources;
public class FileToIdConverter {
    public Identifier fileToId(Identifier id) { return null; }
    public Identifier idToFile(Identifier id) { return null; }
}
""",
    "net/minecraft/server/packs/PackResources.java": """
package net.minecraft.server.packs;
public interface PackResources {}
""",
    "net/minecraft/server/packs/resources/IoSupplier.java": """
package net.minecraft.server.packs.resources;
import java.io.IOException;
@FunctionalInterface
public interface IoSupplier<T> {
    T get() throws IOException;
}
""",
    "net/minecraft/server/packs/resources/Resource.java": """
package net.minecraft.server.packs.resources;
import java.io.IOException;
import java.io.InputStream;
import net.minecraft.server.packs.PackResources;
public class Resource {
    public Resource(PackResources pack, IoSupplier<InputStream> supplier) {}
    public PackResources source() { return null; }
    public InputStream open() throws IOException { return null; }
}
""",
    "com/google/gson/JsonElement.java": """
package com.google.gson;
public abstract class JsonElement {
    public boolean isJsonObject() { return false; }
    public JsonObject getAsJsonObject() { return null; }
}
""",
    "com/google/gson/JsonObject.java": """
package com.google.gson;
public final class JsonObject extends JsonElement {
    public JsonElement get(String memberName) { return null; }
}
""",
    "com/google/gson/JsonPrimitive.java": """
package com.google.gson;
public final class JsonPrimitive extends JsonElement {
    public boolean isString() { return false; }
    public String getAsString() { return null; }
}
""",
    "com/google/gson/JsonParseException.java": """
package com.google.gson;
public class JsonParseException extends RuntimeException {}
""",
    "net/minecraft/util/StrictJsonParser.java": """
package net.minecraft.util;
import com.google.gson.JsonElement;
import com.google.gson.JsonParseException;
public final class StrictJsonParser {
    public static JsonElement parse(String json) throws JsonParseException { return null; }
}
""",
    "com/mojang/serialization/Codec.java": """
package com.mojang.serialization;
public interface Codec<A> {}
""",
    "com/mojang/serialization/DynamicOps.java": """
package com.mojang.serialization;
public interface DynamicOps<T> {}
""",
    "net/neoforged/neoforge/common/conditions/ICondition.java": """
package net.neoforged.neoforge.common.conditions;
public interface ICondition {
    interface IContext {}
}
""",
    "net/neoforged/neoforge/common/conditions/ConditionalOps.java": """
package net.neoforged.neoforge.common.conditions;
import com.mojang.serialization.Codec;
import java.util.Optional;
public class ConditionalOps<T> {
    public static <T> Codec<Optional<T>> createConditionalCodec(Codec<T> codec) { return null; }
}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public final class ItemStack {
    public static final ItemStack EMPTY = null;
    public boolean isEmpty() { return true; }
    public ItemStack copy() { return this; }
}
""",
    "net/minecraft/util/context/ContextMap.java": """
package net.minecraft.util.context;
public class ContextMap {
    public static final ContextMap EMPTY = null;
}
""",
    "net/minecraft/world/item/crafting/display/SlotDisplay.java": """
package net.minecraft.world.item.crafting.display;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.item.ItemStack;
public interface SlotDisplay {
    ItemStack resolveForFirstStack(ContextMap ctx);
}
""",
    "net/minecraft/world/item/crafting/display/RecipeDisplay.java": """
package net.minecraft.world.item.crafting.display;
public interface RecipeDisplay {
    SlotDisplay result();
}
""",
    "net/minecraft/world/item/crafting/Recipe.java": """
package net.minecraft.world.item.crafting;
import com.mojang.serialization.Codec;
import java.util.List;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
public interface Recipe<T> {
    Codec<Recipe<?>> DIRECT_CODEC = null;
    List<RecipeDisplay> display();
}
""",
    "com/moakiee/ae2lt/machine/overloadfactory/recipe/InscriberProcessorRecipeLoader.java": """
package com.moakiee.ae2lt.machine.overloadfactory.recipe;
import com.google.gson.JsonElement;
import com.mojang.serialization.DynamicOps;
import java.util.Map;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.common.conditions.ICondition;
public final class InscriberProcessorRecipeLoader {
    public static void addRecipes(Map<Identifier, JsonElement> map, DynamicOps<JsonElement> ops, ICondition.IContext ctx) {}
}
""",
}

HELPER_FILES: dict[str, str] = {
    "com/moakiee/ae2lt/machine/overloadfactory/recipe/OalgoInscriberLoaderOpt.java": """
package com.moakiee.ae2lt.machine.overloadfactory.recipe;

import com.google.gson.JsonElement;
import com.google.gson.JsonParseException;
import com.google.gson.JsonPrimitive;
import com.mojang.serialization.Codec;
import com.mojang.serialization.DynamicOps;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import net.minecraft.resources.FileToIdConverter;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.util.StrictJsonParser;
import net.minecraft.world.item.crafting.Recipe;
import net.neoforged.neoforge.common.conditions.ConditionalOps;
import net.neoforged.neoforge.common.conditions.ICondition;

public final class OalgoInscriberLoaderOpt {
    public static final Codec<Optional<Recipe<?>>> CONDITIONAL_RECIPE_CODEC =
            ConditionalOps.createConditionalCodec(Recipe.DIRECT_CODEC);

    private static final Set<String> SOURCE_TYPES = Set.of(
            "ae2:inscriber",
            "minecraft:crafting_shaped",
            "minecraft:crafting_shapeless",
            "ae2lt:overload_processing"
    );

    private static final byte[][] NEEDLES = new byte[][] {
            "ae2:inscriber".getBytes(StandardCharsets.US_ASCII),
            "crafting_shaped".getBytes(StandardCharsets.US_ASCII),
            "crafting_shapeless".getBytes(StandardCharsets.US_ASCII),
            "overload_processing".getBytes(StandardCharsets.US_ASCII)
    };

    private OalgoInscriberLoaderOpt() {}

    private static boolean containsAnyNeedle(byte[] buf, int len) {
        for (int n = 0; n < NEEDLES.length; n++) {
            byte[] needle = NEEDLES[n];
            int nlen = needle.length;
            if (len < nlen) continue;
            byte first = needle[0];
            int max = len - nlen;
            for (int i = 0; i <= max; i++) {
                if (buf[i] != first) continue;
                int j = 1;
                while (j < nlen && buf[i + j] == needle[j]) {
                    j++;
                }
                if (j == nlen) return true;
            }
        }
        return false;
    }

    public static Map<Identifier, Resource> withDerived(
            Map<Identifier, Resource> resources,
            FileToIdConverter converter,
            DynamicOps<JsonElement> ops,
            ICondition.IContext context) {
        PackResources pack = null;
        for (Map.Entry<Identifier, Resource> e : resources.entrySet()) {
            if ("ae2lt".equals(e.getKey().getNamespace())) {
                pack = e.getValue().source();
                break;
            }
        }
        if (pack == null) {
            return resources;
        }

        HashMap<Identifier, JsonElement> parsed = new HashMap<>();
        byte[] buf = new byte[16384];

        for (Map.Entry<Identifier, Resource> entry : resources.entrySet()) {
            try (InputStream in = entry.getValue().open()) {
                int len = 0;
                int r;
                while ((r = in.read(buf, len, buf.length - len)) != -1) {
                    len += r;
                    if (len == buf.length) {
                        buf = Arrays.copyOf(buf, buf.length << 1);
                    }
                }
                if (!containsAnyNeedle(buf, len)) {
                    continue;
                }
                String text = new String(buf, 0, len, StandardCharsets.UTF_8);
                JsonElement elem = StrictJsonParser.parse(text);
                if (elem.isJsonObject()) {
                    JsonElement typeElem = elem.getAsJsonObject().get("type");
                    if (typeElem instanceof JsonPrimitive prim && prim.isString()
                            && SOURCE_TYPES.contains(prim.getAsString())) {
                        parsed.put(converter.fileToId(entry.getKey()), elem);
                    }
                }
            } catch (IOException | JsonParseException ignored) {
            }
        }

        Set<Identifier> originalKeys = Set.copyOf(parsed.keySet());
        InscriberProcessorRecipeLoader.addRecipes(parsed, ops, context);

        if (parsed.size() <= originalKeys.size()) {
            return resources;
        }

        HashMap<Identifier, Resource> result = new HashMap<>(resources.size() + (parsed.size() - originalKeys.size()) + 16);
        result.putAll(resources);
        final PackResources finalPack = pack;
        for (Map.Entry<Identifier, JsonElement> e : parsed.entrySet()) {
            Identifier id = e.getKey();
            if (!originalKeys.contains(id)) {
                Identifier fileId = converter.idToFile(id);
                if (!result.containsKey(fileId)) {
                    byte[] bytes = e.getValue().toString().getBytes(StandardCharsets.UTF_8);
                    result.put(fileId, new Resource(finalPack, () -> new ByteArrayInputStream(bytes)));
                }
            }
        }
        return result;
    }
}
""",
    "appeng/util/OalgoCraftingResultCache.java": """
package appeng.util;

import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.display.RecipeDisplay;

public final class OalgoCraftingResultCache {
    private static final Map<Recipe<?>, ItemStack> CACHE =
            Collections.synchronizedMap(new WeakHashMap<>());

    private OalgoCraftingResultCache() {}

    public static ItemStack getResult(Recipe<?> recipe) {
        if (recipe == null) {
            return ItemStack.EMPTY;
        }
        ItemStack cached = CACHE.get(recipe);
        if (cached != null) {
            return cached.isEmpty() ? ItemStack.EMPTY : cached.copy();
        }
        List<RecipeDisplay> displays = recipe.display();
        ItemStack found = ItemStack.EMPTY;
        for (int i = 0, n = displays.size(); i < n; i++) {
            ItemStack stack = displays.get(i).result().resolveForFirstStack(ContextMap.EMPTY);
            if (!stack.isEmpty()) {
                found = stack;
                break;
            }
        }
        CACHE.put(recipe, found.isEmpty() ? ItemStack.EMPTY : found.copy());
        return found;
    }
}
""",
}

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class Ae2WaveAPatcher {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("inscriber".equals(mode)) {
            patchInscriber(cn);
        } else if ("crafting".equals(mode)) {
            patchCrafting(cn);
        } else if ("tick".equals(mode)) {
            patchTick(cn);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }

    private static void patchInscriber(ClassNode cn) {
        boolean patchedWithDerived = false;
        boolean patchedAddRecipes = false;
        for (MethodNode mn : cn.methods) {
            if ("withDerived".equals(mn.name)
                    && "(Ljava/util/Map;Lnet/minecraft/resources/FileToIdConverter;Lcom/mojang/serialization/DynamicOps;Lnet/neoforged/neoforge/common/conditions/ICondition$IContext;)Ljava/util/Map;".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "com/moakiee/ae2lt/machine/overloadfactory/recipe/OalgoInscriberLoaderOpt",
                        "withDerived",
                        mn.desc,
                        false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                patchedWithDerived = true;
            } else if ("addRecipes".equals(mn.name)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && "net/minecraft/world/item/crafting/Recipe".equals(fi.owner)
                            && "DIRECT_CODEC".equals(fi.name)) {
                        AbstractInsnNode next = fi.getNext();
                        if (next instanceof MethodInsnNode mi
                                && mi.getOpcode() == Opcodes.INVOKESTATIC
                                && "net/neoforged/neoforge/common/conditions/ConditionalOps".equals(mi.owner)
                                && "createConditionalCodec".equals(mi.name)) {
                            mn.instructions.insertBefore(fi, new FieldInsnNode(
                                    Opcodes.GETSTATIC,
                                    "com/moakiee/ae2lt/machine/overloadfactory/recipe/OalgoInscriberLoaderOpt",
                                    "CONDITIONAL_RECIPE_CODEC",
                                    "Lcom/mojang/serialization/Codec;"));
                            mn.instructions.remove(fi);
                            mn.instructions.remove(mi);
                            patchedAddRecipes = true;
                            break;
                        }
                    }
                }
            }
        }
        if (!patchedWithDerived || !patchedAddRecipes) {
            throw new IllegalStateException("inscriber patch failed: withDerived=" + patchedWithDerived + " addRecipes=" + patchedAddRecipes);
        }
    }

    private static void patchCrafting(ClassNode cn) {
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("getResult".equals(mn.name)
                    && "(Lnet/minecraft/world/item/crafting/Recipe;)Lnet/minecraft/world/item/ItemStack;".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "appeng/util/OalgoCraftingResultCache",
                        "getResult",
                        mn.desc,
                        false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                patched = true;
            }
        }
        if (!patched) {
            throw new IllegalStateException("crafting getResult not found");
        }
    }

    private static void patchTick(ClassNode cn) {
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            if ("onServerLevelTickStart".equals(mn.name)) {
                // Find: callQueue.remove(level) -> checkcast Queue -> astore 3
                // And find the target label of the existing IFNULL after callQueue.put(level, queue) -> astore 4 -> aload 4 -> ifnull L80
                VarInsnNode astore3 = null;
                LabelNode targetL80 = null;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (astore3 == null
                            && insn instanceof MethodInsnNode mi
                            && "java/util/Map".equals(mi.owner)
                            && "remove".equals(mi.name)) {
                        AbstractInsnNode n1 = mi.getNext();
                        AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                        if (n1 instanceof TypeInsnNode && n2 instanceof VarInsnNode vi
                                && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                            astore3 = vi;
                        }
                    } else if (astore3 != null && targetL80 == null
                            && insn instanceof JumpInsnNode ji
                            && ji.getOpcode() == Opcodes.IFNULL) {
                        AbstractInsnNode prev = ji.getPrevious();
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                            targetL80 = ji.label;
                            break;
                        }
                    }
                }
                if (astore3 == null || targetL80 == null) {
                    throw new IllegalStateException("tick anchor not found: astore3=" + astore3 + " targetL80=" + targetL80);
                }
                InsnList ins = new InsnList();
                ins.add(new InsnNode(Opcodes.ACONST_NULL));
                ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, targetL80));
                mn.instructions.insert(astore3, ins);
                patched = true;
            }
        }
        if (!patched) {
            throw new IllegalStateException("tick onServerLevelTickStart not found");
        }
    }
}
"""


def _compile_helpers_and_patcher(td: Path, asm_jars: list[str]) -> tuple[dict[str, bytes], Path]:
    javac = _find_jdk_bin("javac")
    stubs_dir = td / "stubs"
    helpers_dir = td / "helpers"
    stubs_out = td / "stubs_out"
    helpers_out = td / "helpers_out"
    patcher_dir = td / "patcher"
    for d in (stubs_dir, helpers_dir, stubs_out, helpers_out, patcher_dir):
        d.mkdir(parents=True, exist_ok=True)

    stub_srcs: list[str] = []
    for rel, src in STUB_FILES.items():
        p = stubs_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.strip() + "\n", encoding="utf-8")
        stub_srcs.append(str(p))

    subprocess.run(
        [javac, "--release", "25", "-g:none", "-d", str(stubs_out), *stub_srcs],
        check=True,
    )

    helper_srcs: list[str] = []
    for rel, src in HELPER_FILES.items():
        p = helpers_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.strip() + "\n", encoding="utf-8")
        helper_srcs.append(str(p))

    subprocess.run(
        [javac, "--release", "25", "-g:none", "-cp", str(stubs_out), "-d", str(helpers_out), *helper_srcs],
        check=True,
    )

    helper_bytes: dict[str, bytes] = {}
    for cls_file in sorted(helpers_out.rglob("*.class")):
        rel_name = cls_file.relative_to(helpers_out).as_posix()
        helper_bytes[rel_name] = cls_file.read_bytes()

    patcher_src = patcher_dir / "Ae2WaveAPatcher.java"
    patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    subprocess.run(
        [javac, "--release", "25", "-cp", cp, "-d", str(patcher_dir), str(patcher_src)],
        check=True,
    )
    return helper_bytes, patcher_dir


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    is_target = TARGET_INSCRIBER in names and TARGET_CRAFTING in names and TARGET_TICK in names
    if not is_target:
        return False, False
    already = MARKER_INSCRIBER in names and MARKER_CRAFTING in names
    return True, already


def _apply_jar(jar_path: Path) -> None:
    asm_jars = _find_asm_jars()
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        helper_bytes, patcher_dir = _compile_helpers_and_patcher(td, asm_jars)
        cp = os.pathsep.join([str(patcher_dir), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            patched_classes: dict[str, bytes] = {}
            for mode, entry in (
                ("inscriber", TARGET_INSCRIBER),
                ("crafting", TARGET_CRAFTING),
                ("tick", TARGET_TICK),
            ):
                in_f = td / f"{mode}_in.class"
                out_f = td / f"{mode}_out.class"
                in_f.write_bytes(zin.read(entry))
                subprocess.run(
                    [java_bin, "-cp", cp, "Ae2WaveAPatcher", mode, str(in_f), str(out_f)],
                    check=True,
                )
                patched_classes[entry] = out_f.read_bytes()

            tmp_jar = jar_path.with_suffix(".jar.tmp")
            written: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    fn = info.filename
                    new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    new_info.comment = info.comment
                    new_info.extra = info.extra
                    new_info.create_system = info.create_system
                    if fn in patched_classes:
                        zout.writestr(new_info, patched_classes[fn])
                    elif fn in helper_bytes:
                        zout.writestr(new_info, helper_bytes[fn])
                    else:
                        zout.writestr(new_info, zin.read(fn))
                    written.add(fn)
                for fn in sorted(helper_bytes.keys()):
                    if fn in written:
                        continue
                    new_info = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, helper_bytes[fn])
        os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave A performance patcher for AE2-Suite-26.4.jar")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        is_target, already = _is_patched(zf)

    if not is_target:
        print(f"ERROR: Not AE2-Suite-26.4.jar: {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if already:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        print(f"UNPATCHED: {jar_path.name}")
        return 1

    if already:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    _apply_jar(jar_path)
    print(f"PATCHED: {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
