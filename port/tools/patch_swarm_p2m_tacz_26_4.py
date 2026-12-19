#!/usr/bin/env python3
"""Swarm Phase 2m TACZ MC 26.4 port patcher (gunpack export + lazy TabConfig + lenient JSON + data schema).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  tacz-neoforge-26.4-1.2.0-hotfix2.jar

Fixes applied (6 patched classes, 1 new package-private helper class, 28 migrated data JSONs):

  1. Gunpack directory export (`com/tacz/guns/util/GetJarResources.class`):
     - In NeoForge 26.4 (`fancymodloader` `loader-13.0.0.jar`),
       `JarFileContents.findFile(String)` rejects directory entries
       (`!entry.isDirectory()`), so `GunMod.class.getResource("/assets/tacz/custom/tacz_default_gun")`
       always returns `null` and `copyModDirectory` silently skips exporting
       all 4,418 bundled files.
     - Redirect `Class.getResource(String)` in `copyModDirectory` to
       `private static synthetic oalgo$resolveDirectoryUrl`: checks direct
       `getResource`, probes `"/<rel>/gunpack.meta.json"` and strips the suffix,
       then falls back to `ProtectionDomain`/`CodeSource` (`file:` dir or jar
       verified via `oalgo$jarHasPrefix` with properly encoded `jar:` URI).
     - Redirect `JarURLConnection.getJarFile()` in `collectJarFingerprintLines`
       and `copyJarProtocolFolder` to `private static synthetic oalgo$openJarFile`,
       which falls back to opening `new JarFile(Paths.get(jarUrl.toURI()))` on
       `FileNotFoundException` when a jar lacks explicit directory zip entries.

  2. Lazy `TabConfig` default tabs & deferred icon materialization
     (`com/tacz/guns/resource/pojo/data/block/TabConfig.class`,
      `com/tacz/guns/resource/pojo/data/block/TabConfig$Deserializer.class`,
      new `com/tacz/guns/resource/pojo/data/block/OalgoLazyTabList.class`):
     - During MC 26.4 `ReloadableServerResources.loadResources`, decoding
       `tacz:gun_smith_table_crafting` recipes in `minecraft:recipe`
       `RegistryLoadTask` runs BEFORE `updateComponentsAndStaticRegistryTags()`
       binds item `Holder$Reference.components`. `GunSmithTableResult.<init>`
       references `TabConfig.TAB_EMPTY`, triggering `TabConfig.<clinit>`, which
       eagerly constructed 16 `TabConfig` icons via `AmmoItemBuilder.build()`,
       `GunItemBuilder.forceBuild(null)`, `AttachmentItemBuilder.build()`, and
       `ModItems.GUN_SMITH_TABLE.get().getDefaultInstance()` ->
       `NPE: Components not bound yet` (`ExceptionInInitializerError`), hanging
       `"Preparing for world creation..."`.
     - Immediately afterward, `CommonAssetsManager.blockData` runs during the
       same reload phase (still before component binding) and calls
       `TabConfig$Deserializer.deserialize`, which eagerly called
       `ItemStack.CODEC.parse(...)` -> `new ItemStack(...)` ->
       `NPE: Components not bound yet`.
     - Move `TabConfig.<clinit>`'s verbatim 16-tab `DEFAULT_TABS` builder into
       `private static synthetic oalgo$buildDefaultTabs()`, initialize
       `DEFAULT_TABS = new OalgoLazyTabList()` (a package-private
       `AbstractList<TabConfig>` + `RandomAccess` backed by double-checked
       `oalgo$getDefaultTabs()`), keeping all 17 `TAB_*` `Identifier`s eager
       with zero `ItemStack` construction in `<clinit>`.
     - Change `TabConfig$Deserializer.deserialize` from `ItemStack.CODEC` to
       `ItemStackTemplate.CODEC` and construct via `TabConfig.oalgo$fromTemplate`:
       attempts immediate `template.create()` when components are already bound
       (e.g. client sync / `/reload`), and on `NullPointerException` stores the
       `ItemStackTemplate` on transient synthetic `oalgo$iconTemplate` so
       `TabConfig.icon()` materializes and caches it lazily on first GUI access.

  3. Lenient Gson 2.15.0 JSON reading for gunpack assets & data
     (`com/tacz/guns/util/ResourceScanner.class`,
      `com/tacz/guns/client/resource/manager/PackInfoManager.class`,
      `com/tacz/guns/resource/manager/LazyJsonDataManager.class`):
     - MC 26.4 `GsonHelper.fromJson` enforces `Strictness.STRICT` under Gson
       2.15.0, rejecting 189/1,868 bundled `tacz_default_gun` JSONs containing
       `//` comments or trailing commas (74 client display/ads + 1
       `gunpack_info.json` + 114 server data/index/recipe_filters; all 189
       parse cleanly with `0` errors under `Strictness.LENIENT`).
     - Add `public static synthetic oalgo$fromJsonLenient(Gson, Reader, Class)`
       on `ResourceScanner` (matching MC 26.4 `GsonHelper.fromJson` null/empty
       and `IOException` -> `JsonParseException` semantics with
       `JsonReader.setStrictness(Strictness.LENIENT)`) and redirect all 4
       `GsonHelper.fromJson(Gson, Reader, Class)` sites across `ResourceScanner`
       (`scanDirectory`, `scanDirectoryAll`), `PackInfoManager`
       (`lambda$prepare$0`), and `LazyJsonDataManager` (`readResourceElement`).

  4. MC 26.4 advancement & loot-injector datapack schema migration
     (`assets/tacz/custom/tacz_default_gun/{,compat_1_21_1/}data/tacz/advancement/*.json`
      and `assets/tacz/custom/tacz_default_gun/{,compat_1_21_1/}data/tacz/tacz_loot_injectors/*.json`):
     - `4x` `minecraft:recipe_crafted` (`ammo_workbench`, `attachment_workbench`,
       `gun_smith_table`, `pegboard_place_gun`, both base & overlay = 8 files):
       rename legacy `recipe_id` -> `recipes` (`RecipeCraftedTrigger$TriggerInstance`),
       and drop the obsolete `vanilla_dye` fallback criterion referencing removed
       MC 1.21 `minecraft:armor_dye` from `pegboard_place_gun` (retaining
       `tacz:gun_pegboard_dye`).
     - `2x` `minecraft:item_used_on_block` (`display_case_place_gun`,
       `faith_into_chamber`, both base & overlay = 4 files): convert legacy
       `location` list (`condition` -> `type`) + sibling `item` predicate into
       a single MC 26.4 `minecraft:all_of` (`minecraft:location_check` +
       `minecraft:match_tool`) `LootItemCondition`.
     - `7x` `minecraft:player_killed_entity` (`dodge_this`, `gunship`,
       `hunt_showdown`, `invisible`, `sniper_showdown`, `times_changed`,
       `wings_of_theve`, both base & overlay = 14 files): wrap legacy bare
       `EntityPredicate` `player`/`entity` objects in
       `{"type": "minecraft:entity_properties", "entity": "this", "predicate": ...}`
       with namespaced `EntitySubPredicates` keys (`minecraft:entity_type`,
       `minecraft:equipment`, `minecraft:distance`, `minecraft:nbt`), omitting
       empty `{}` `entity` predicates.
     - `1x` `tacz_loot_injectors/spawn_bonus_chest_taurus943.json` (both base
       & overlay = 2 files): migrate legacy `functions`/`function` + untyped
       uniform `{min, max}` to MC 26.4 `modifier` / `type` /
       `{"type": "minecraft:uniform", "min": 38, "max": 45}`.

Preserves `ZipEntry.STORED` + CRC32 + size on existing `STORED` entries (including
all 6 nested JiJ jars) and dirs, uses explicit `DEFLATE` level 6 for compressed
entries, uses `ClassWriter.COMPUTE_MAXS` with exact compiler-emitted stack map
frames (never `COMPUTE_FRAMES`), validates every modified/added class with
`CheckClassAdapter(..., true)`, verifies full stream/CRC before `8x500ms` atomic
replace, and checks `zipfile.ZipFile.testzip()`.

Usage:
    python port/tools/patch_swarm_p2m_tacz_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2m_tacz_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

TARGET_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"

_LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(_LOCAL_APP_DATA / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\java.exe",
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\javac.exe",
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(_LOCAL_APP_DATA / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

# Minimal compile-time-only stubs for compiling template helpers with `javac --release 21 -g:none`.
# None of these stubs are ever written into the target jar.
COMPILE_STUBS: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": (
        "package net.minecraft.resources;\n"
        "public final class Identifier {}\n"
    ),
    "net/minecraft/world/item/ItemStack.java": (
        "package net.minecraft.world.item;\n"
        "public final class ItemStack {}\n"
    ),
    "net/minecraft/world/item/ItemStackTemplate.java": (
        "package net.minecraft.world.item;\n"
        "public final class ItemStackTemplate {\n"
        "    public ItemStack create() { return null; }\n"
        "}\n"
    ),
    "com/google/gson/Strictness.java": (
        "package com.google.gson;\n"
        "public enum Strictness { LENIENT, LEGACY_STRICT, STRICT }\n"
    ),
    "com/google/gson/stream/JsonReader.java": (
        "package com.google.gson.stream;\n"
        "import com.google.gson.Strictness;\n"
        "import java.io.Reader;\n"
        "public class JsonReader {\n"
        "    public JsonReader(Reader in) {}\n"
        "    public final void setStrictness(Strictness s) {}\n"
        "}\n"
    ),
    "com/google/gson/TypeAdapter.java": (
        "package com.google.gson;\n"
        "import com.google.gson.stream.JsonReader;\n"
        "import java.io.IOException;\n"
        "public abstract class TypeAdapter<T> {\n"
        "    public abstract T read(JsonReader in) throws IOException;\n"
        "}\n"
    ),
    "com/google/gson/Gson.java": (
        "package com.google.gson;\n"
        "public final class Gson {\n"
        "    public <T> TypeAdapter<T> getAdapter(Class<T> type) { return null; }\n"
        "}\n"
    ),
    "com/google/gson/JsonParseException.java": (
        "package com.google.gson;\n"
        "public class JsonParseException extends RuntimeException {\n"
        "    public JsonParseException(String msg) { super(msg); }\n"
        "    public JsonParseException(Throwable cause) { super(cause); }\n"
        "}\n"
    ),
}

# Compiled with `javac --release 21 -g:none` so spliced methods carry exact
# javac-generated StackMapTable frames and zero debug/BootstrapMethods churn.
# Avoids `+` string concatenation so no StringConcatFactory invokedynamic is emitted.
TEMPLATE_SOURCES: dict[str, str] = {
    "OalgoTaczDirResolverTemplate.java": r"""
import java.io.FileNotFoundException;
import java.io.IOException;
import java.net.JarURLConnection;
import java.net.URI;
import java.net.URL;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.CodeSource;
import java.security.ProtectionDomain;
import java.util.Enumeration;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;

final class OalgoTaczDirResolverTemplate {
    private OalgoTaczDirResolverTemplate() {
    }

    static URL oalgo$resolveDirectoryUrl(Class<?> resourceClass, String resourcePath) {
        if (resourceClass == null || resourcePath == null) {
            return null;
        }
        URL direct = resourceClass.getResource(resourcePath);
        if (direct != null) {
            return direct;
        }
        int start = 0;
        int end = resourcePath.length();
        while (start < end && resourcePath.charAt(start) == '/') {
            start++;
        }
        while (end > start && resourcePath.charAt(end - 1) == '/') {
            end--;
        }
        if (start >= end) {
            return null;
        }
        String rel = resourcePath.substring(start, end);
        String suffix = "/gunpack.meta.json";
        try {
            String probePath = new StringBuilder(rel.length() + 19)
                    .append('/')
                    .append(rel)
                    .append(suffix)
                    .toString();
            URL probe = resourceClass.getResource(probePath);
            if (probe != null) {
                String ext = probe.toExternalForm();
                if (ext.endsWith(suffix)) {
                    return URI.create(ext.substring(0, ext.length() - suffix.length())).toURL();
                }
            }
            ProtectionDomain pd = resourceClass.getProtectionDomain();
            CodeSource cs = pd != null ? pd.getCodeSource() : null;
            URL loc = cs != null ? cs.getLocation() : null;
            if (loc != null && "file".equals(loc.getProtocol())) {
                Path root = Paths.get(loc.toURI());
                if (Files.isDirectory(root)) {
                    Path dir = root.resolve(rel);
                    if (Files.isDirectory(dir)) {
                        return dir.toUri().toURL();
                    }
                } else if (Files.isRegularFile(root)) {
                    String prefix = new StringBuilder(rel.length() + 1)
                            .append(rel)
                            .append('/')
                            .toString();
                    if (oalgo$jarHasPrefix(root, prefix)) {
                        String slashRel = new StringBuilder(rel.length() + 1)
                                .append('/')
                                .append(rel)
                                .toString();
                        String rawPath = new URI(null, null, slashRel, null).getRawPath();
                        String rootUri = root.toUri().toASCIIString();
                        String jarUri = new StringBuilder(rootUri.length() + rawPath.length() + 5)
                                .append("jar:")
                                .append(rootUri)
                                .append('!')
                                .append(rawPath)
                                .toString();
                        return URI.create(jarUri).toURL();
                    }
                }
            }
        } catch (Exception ignored) {
            return null;
        }
        return null;
    }

    static boolean oalgo$jarHasPrefix(Path jarPath, String prefix) {
        try (JarFile jf = new JarFile(jarPath.toFile())) {
            if (jf.getJarEntry(prefix) != null) {
                return true;
            }
            Enumeration<JarEntry> entries = jf.entries();
            while (entries.hasMoreElements()) {
                JarEntry entry = entries.nextElement();
                if (entry.getName().startsWith(prefix)) {
                    return true;
                }
            }
        } catch (IOException ignored) {
            return false;
        }
        return false;
    }

    static JarFile oalgo$openJarFile(JarURLConnection conn) throws IOException {
        try {
            return conn.getJarFile();
        } catch (FileNotFoundException e) {
            URL jarUrl = conn.getJarFileURL();
            if (jarUrl != null && "file".equals(jarUrl.getProtocol()) && conn.getEntryName() != null) {
                try {
                    Path jarPath = Paths.get(jarUrl.toURI());
                    if (Files.isRegularFile(jarPath)) {
                        return new JarFile(jarPath.toFile());
                    }
                } catch (Exception ignored) {
                    // Fall through to rethrow original FileNotFoundException.
                }
            }
            throw e;
        }
    }
}
""",
    "OalgoLenientJsonTemplate.java": r"""
import com.google.gson.Gson;
import com.google.gson.JsonParseException;
import com.google.gson.Strictness;
import com.google.gson.stream.JsonReader;
import java.io.IOException;
import java.io.Reader;

final class OalgoLenientJsonTemplate {
    private OalgoLenientJsonTemplate() {
    }

    public static <T> T oalgo$fromJsonLenient(Gson gson, Reader reader, Class<T> clazz) {
        try {
            JsonReader jr = new JsonReader(reader);
            jr.setStrictness(Strictness.LENIENT);
            T result = gson.getAdapter(clazz).read(jr);
            if (result == null) {
                throw new JsonParseException("JSON data was null or empty");
            }
            return result;
        } catch (IOException e) {
            throw new JsonParseException(e);
        }
    }
}
""",
    "com/tacz/guns/resource/pojo/data/block/TabConfig.java": r"""
package com.tacz.guns.resource.pojo.data.block;

import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import java.util.List;

public final class TabConfig {
    private final Identifier id;
    private final String name;
    private final ItemStack icon;

    private static volatile List<TabConfig> oalgo$defaultTabsCache;
    private transient ItemStackTemplate oalgo$iconTemplate;
    private transient volatile ItemStack oalgo$cachedIcon;

    public TabConfig(Identifier id, String name, ItemStack icon) {
        this.id = id;
        this.name = name;
        this.icon = icon;
    }

    private static List<TabConfig> oalgo$buildDefaultTabs() {
        return List.of();
    }

    static List<TabConfig> oalgo$getDefaultTabs() {
        List<TabConfig> list = oalgo$defaultTabsCache;
        if (list == null) {
            synchronized (TabConfig.class) {
                list = oalgo$defaultTabsCache;
                if (list == null) {
                    list = oalgo$buildDefaultTabs();
                    oalgo$defaultTabsCache = list;
                }
            }
        }
        return list;
    }

    static TabConfig oalgo$fromTemplate(Identifier id, String name, ItemStackTemplate template) {
        ItemStack stack = null;
        if (template != null) {
            try {
                stack = template.create();
            } catch (NullPointerException ignored) {
                // Components not bound yet during ReloadableServerResources.loadResources;
                // materialize lazily on first icon() call.
            }
        }
        TabConfig cfg = new TabConfig(id, name, stack);
        if (stack == null) {
            cfg.oalgo$iconTemplate = template;
        }
        return cfg;
    }

    public ItemStack icon() {
        ItemStack cur = this.icon;
        if (cur != null) {
            return cur;
        }
        cur = this.oalgo$cachedIcon;
        if (cur == null) {
            ItemStackTemplate tpl = this.oalgo$iconTemplate;
            if (tpl != null) {
                cur = tpl.create();
                this.oalgo$cachedIcon = cur;
            }
        }
        return cur;
    }
}
""",
    "com/tacz/guns/resource/pojo/data/block/OalgoLazyTabList.java": r"""
package com.tacz.guns.resource.pojo.data.block;

import java.util.AbstractList;
import java.util.RandomAccess;

final class OalgoLazyTabList extends AbstractList<TabConfig> implements RandomAccess {
    OalgoLazyTabList() {
    }

    @Override
    public TabConfig get(int index) {
        return TabConfig.oalgo$getDefaultTabs().get(index);
    }

    @Override
    public int size() {
        return TabConfig.oalgo$getDefaultTabs().size();
    }
}
""",
}

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.commons.MethodRemapper;
import org.objectweb.asm.commons.SimpleRemapper;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;
import org.objectweb.asm.util.Textifier;
import org.objectweb.asm.util.TraceMethodVisitor;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2mTaczAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    // 1. GetJarResources
    private static final String DIR_TPL_OWNER = "OalgoTaczDirResolverTemplate";
    private static final String GJR_OWNER = "com/tacz/guns/util/GetJarResources";
    private static final String GJR_ENTRY = GJR_OWNER + ".class";
    private static final String COPY_MOD_DIR_NAME = "copyModDirectory";
    private static final String COPY_MOD_DIR_DESC =
            "(Ljava/lang/Class;Ljava/lang/String;Ljava/nio/file/Path;Ljava/lang/String;)V";
    private static final String HELPER_RESOLVE_NAME = "oalgo$resolveDirectoryUrl";
    private static final String HELPER_RESOLVE_DESC =
            "(Ljava/lang/Class;Ljava/lang/String;)Ljava/net/URL;";
    private static final String HELPER_JAR_HAS_PREFIX_NAME = "oalgo$jarHasPrefix";
    private static final String HELPER_JAR_HAS_PREFIX_DESC =
            "(Ljava/nio/file/Path;Ljava/lang/String;)Z";
    private static final String HELPER_OPEN_JAR_NAME = "oalgo$openJarFile";
    private static final String HELPER_OPEN_JAR_DESC =
            "(Ljava/net/JarURLConnection;)Ljava/util/jar/JarFile;";

    // 2. TabConfig + TabConfig$Deserializer + OalgoLazyTabList
    private static final String TAB_PKG = "com/tacz/guns/resource/pojo/data/block/";
    private static final String TAB_OWNER = TAB_PKG + "TabConfig";
    private static final String TAB_ENTRY = TAB_OWNER + ".class";
    private static final String TAB_DESER_OWNER = TAB_OWNER + "$Deserializer";
    private static final String TAB_DESER_ENTRY = TAB_DESER_OWNER + ".class";
    private static final String LAZY_LIST_OWNER = TAB_PKG + "OalgoLazyTabList";
    private static final String LAZY_LIST_ENTRY = LAZY_LIST_OWNER + ".class";

    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_TEMPLATE = "net/minecraft/world/item/ItemStackTemplate";
    private static final String FIELD_DEFAULT_TABS_CACHE = "oalgo$defaultTabsCache";
    private static final String FIELD_ICON_TEMPLATE = "oalgo$iconTemplate";
    private static final String FIELD_CACHED_ICON = "oalgo$cachedIcon";
    private static final String METHOD_BUILD_TABS = "oalgo$buildDefaultTabs";
    private static final String METHOD_GET_TABS = "oalgo$getDefaultTabs";
    private static final String METHOD_FROM_TEMPLATE = "oalgo$fromTemplate";
    private static final String METHOD_FROM_TEMPLATE_DESC =
            "(L" + IDENTIFIER + ";Ljava/lang/String;L" + ITEM_STACK_TEMPLATE + ";)L" + TAB_OWNER + ";";
    private static final String TAB_INIT_DESC =
            "(L" + IDENTIFIER + ";Ljava/lang/String;L" + ITEM_STACK + ";)V";
    private static final String TAB_DESER_DESC =
            "(Lcom/google/gson/JsonElement;Ljava/lang/reflect/Type;"
            + "Lcom/google/gson/JsonDeserializationContext;)L" + TAB_OWNER + ";";

    // 3. Lenient JSON reading (ResourceScanner, PackInfoManager, LazyJsonDataManager)
    private static final String JSON_TPL_OWNER = "OalgoLenientJsonTemplate";
    private static final String RES_SCANNER_OWNER = "com/tacz/guns/util/ResourceScanner";
    private static final String RES_SCANNER_ENTRY = RES_SCANNER_OWNER + ".class";
    private static final String PACK_INFO_OWNER = "com/tacz/guns/client/resource/manager/PackInfoManager";
    private static final String PACK_INFO_ENTRY = PACK_INFO_OWNER + ".class";
    private static final String LAZY_JSON_OWNER = "com/tacz/guns/resource/manager/LazyJsonDataManager";
    private static final String LAZY_JSON_ENTRY = LAZY_JSON_OWNER + ".class";
    private static final String GSON_HELPER_OWNER = "net/minecraft/util/GsonHelper";
    private static final String FROM_JSON_DESC =
            "(Lcom/google/gson/Gson;Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;";
    private static final String HELPER_LENIENT_NAME = "oalgo$fromJsonLenient";

    private static final int PRIV_STAT_SYNTH =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int PKG_STAT_SYNTH =
            Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    private static final int PUB_STAT_SYNTH =
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) throws Exception {
        if (args.length != 3 && args.length != 4) {
            System.err.println("Usage: SwarmP2mTaczAsmPatcher <apply|check> <jar> <templateDir> [jsonDir]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path jsonDir = args.length == 4 ? Path.of(args[3]) : null;
        int issues = processJar(Path.of(args[1]), Path.of(args[2]), jsonDir, apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, Path tplDir, Path jsonDir, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();

        byte[] dirTplBytes = Files.readAllBytes(tplDir.resolve(DIR_TPL_OWNER + ".class"));
        byte[] jsonTplBytes = Files.readAllBytes(tplDir.resolve(JSON_TPL_OWNER + ".class"));
        byte[] tabTplBytes = Files.readAllBytes(tplDir.resolve(TAB_ENTRY));
        byte[] lazyListBytes = Files.readAllBytes(tplDir.resolve(LAZY_LIST_ENTRY));
        // Validate compiled helper class before checking/writing
        checkClassBytes(lazyListBytes, LAZY_LIST_ENTRY, false);

        Map<String, byte[]> orig = new LinkedHashMap<>();
        long tabConfigTime = -1L;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entryName : List.of(
                    GJR_ENTRY, TAB_ENTRY, TAB_DESER_ENTRY,
                    RES_SCANNER_ENTRY, PACK_INFO_ENTRY, LAZY_JSON_ENTRY)) {
                ZipEntry e = zf.getEntry(entryName);
                if (e == null) {
                    throw new IllegalStateException("Missing " + entryName + " in " + fname);
                }
                orig.put(entryName, readAll(zf.getInputStream(e)));
                if (TAB_ENTRY.equals(entryName)) {
                    tabConfigTime = e.getTime();
                }
            }
            ZipEntry lazyEntry = zf.getEntry(LAZY_LIST_ENTRY);
            if (lazyEntry != null) {
                orig.put(LAZY_LIST_ENTRY, readAll(zf.getInputStream(lazyEntry)));
            }
        }

        List<String> issues = new ArrayList<>();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Map<String, byte[]> additions = new LinkedHashMap<>();

        // 1. GetJarResources
        processGetJarResources(orig.get(GJR_ENTRY), dirTplBytes, apply, issues, replacements);

        // 2. TabConfig + OalgoLazyTabList + TabConfig$Deserializer
        processTabConfig(orig.get(TAB_ENTRY), tabTplBytes, apply, issues, replacements);
        processLazyTabList(orig.get(LAZY_LIST_ENTRY), lazyListBytes, apply, issues, replacements, additions);
        processTabConfigDeserializer(orig.get(TAB_DESER_ENTRY), apply, issues, replacements);

        // 3. Lenient JSON readers
        processResourceScanner(orig.get(RES_SCANNER_ENTRY), jsonTplBytes, apply, issues, replacements);
        processSingleGsonHelperRedirect(
                orig.get(PACK_INFO_ENTRY), PACK_INFO_ENTRY,
                "lambda$prepare$0",
                "(Ljava/util/Map;Ljava/lang/String;Lnet/minecraft/server/packs/resources/Resource;)V",
                apply, issues, replacements);
        processSingleGsonHelperRedirect(
                orig.get(LAZY_JSON_ENTRY), LAZY_JSON_ENTRY,
                "readResourceElement",
                "(Lnet/minecraft/server/packs/resources/ResourceManager;L" + IDENTIFIER + ";)Lcom/google/gson/JsonElement;",
                apply, issues, replacements);

        // 4. Optional pre-computed JSON entry replacements (from Python data schema migrator)
        if (jsonDir != null && Files.isDirectory(jsonDir)) {
            List<Path> jsonFiles = new ArrayList<>();
            try (var stream = Files.walk(jsonDir)) {
                stream.filter(Files::isRegularFile).sorted().forEach(jsonFiles::add);
            }
            for (Path jf : jsonFiles) {
                String rel = jsonDir.relativize(jf).toString().replace('\\', '/');
                byte[] newBytes = Files.readAllBytes(jf);
                issues.add("UNPATCHED: data JSON needs MC 26.4 migration: " + rel);
                if (apply) {
                    replacements.put(rel, newBytes);
                }
            }
        }

        if (issues.isEmpty()) {
            System.out.println("OK " + fname + " (already patched)");
            return 0;
        }
        if (!apply) {
            for (String issue : issues) {
                System.out.println(issue);
            }
            return issues.size();
        }

        rewriteJar(jarPath, replacements, additions, tabConfigTime);
        System.out.println("PATCHED " + fname
                + " (modified=" + replacements.size() + ", added=" + additions.size() + ")");
        for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
            byte[] before = orig.get(e.getKey());
            int beforeLen = before != null ? before.length : 0;
            System.out.println("  MOD " + e.getKey() + " (" + beforeLen + " -> " + e.getValue().length + " B)");
        }
        for (Map.Entry<String, byte[]> e : additions.entrySet()) {
            System.out.println("  ADD " + e.getKey() + " (" + e.getValue().length + " B)");
        }
        return 0;
    }

    // ---- 1. GetJarResources ----

    private static void processGetJarResources(
            byte[] classBytes, byte[] dirTplBytes, boolean apply,
            List<String> issues, Map<String, byte[]> replacements) {
        ClassNode tpl = readClass(dirTplBytes);
        MethodNode expResolve = loadRemappedHelper(tpl, DIR_TPL_OWNER, GJR_OWNER, HELPER_RESOLVE_NAME, HELPER_RESOLVE_DESC, PRIV_STAT_SYNTH);
        MethodNode expHasPrefix = loadRemappedHelper(tpl, DIR_TPL_OWNER, GJR_OWNER, HELPER_JAR_HAS_PREFIX_NAME, HELPER_JAR_HAS_PREFIX_DESC, PRIV_STAT_SYNTH);
        MethodNode expOpenJar = loadRemappedHelper(tpl, DIR_TPL_OWNER, GJR_OWNER, HELPER_OPEN_JAR_NAME, HELPER_OPEN_JAR_DESC, PRIV_STAT_SYNTH);

        ClassNode cn = readClass(classBytes);
        MethodNode copyDir = requireMethod(cn, COPY_MOD_DIR_NAME, COPY_MOD_DIR_DESC);

        List<MethodInsnNode> rawGetRes = new ArrayList<>();
        int helperGetRes = 0;
        for (AbstractInsnNode insn = copyDir.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/lang/Class".equals(min.owner)
                        && "getResource".equals(min.name)
                        && "(Ljava/lang/String;)Ljava/net/URL;".equals(min.desc)) {
                    rawGetRes.add(min);
                } else if (min.getOpcode() == Opcodes.INVOKESTATIC
                        && GJR_OWNER.equals(min.owner)
                        && HELPER_RESOLVE_NAME.equals(min.name)
                        && HELPER_RESOLVE_DESC.equals(min.desc)) {
                    helperGetRes++;
                }
            }
        }
        boolean patchGetRes = false;
        if (rawGetRes.size() == 1 && helperGetRes == 0) {
            patchGetRes = true;
            issues.add("UNPATCHED: GetJarResources.copyModDirectory still calls Class.getResource directly");
        } else if (!(rawGetRes.isEmpty() && helperGetRes == 1)) {
            throw new IllegalStateException("Unexpected getResource counts in copyModDirectory: raw="
                    + rawGetRes.size() + " helper=" + helperGetRes);
        }

        List<MethodNode> jarOpenMethods = List.of(
                requireMethod(cn, "collectJarFingerprintLines", "(Ljava/net/URL;)Ljava/util/List;"),
                requireMethod(cn, "copyJarProtocolFolder", "(Ljava/net/URL;Ljava/nio/file/Path;)V"));
        Map<MethodNode, MethodInsnNode> jarOpenSites = new LinkedHashMap<>();
        for (MethodNode jm : jarOpenMethods) {
            List<MethodInsnNode> rawGetJar = new ArrayList<>();
            int helperGetJar = 0;
            for (AbstractInsnNode insn = jm.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode min) {
                    if (min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "java/net/JarURLConnection".equals(min.owner)
                            && "getJarFile".equals(min.name)
                            && "()Ljava/util/jar/JarFile;".equals(min.desc)) {
                        rawGetJar.add(min);
                    } else if (min.getOpcode() == Opcodes.INVOKESTATIC
                            && GJR_OWNER.equals(min.owner)
                            && HELPER_OPEN_JAR_NAME.equals(min.name)
                            && HELPER_OPEN_JAR_DESC.equals(min.desc)) {
                        helperGetJar++;
                    }
                }
            }
            if (rawGetJar.size() == 1 && helperGetJar == 0) {
                jarOpenSites.put(jm, rawGetJar.get(0));
                issues.add("UNPATCHED: GetJarResources." + jm.name + " still calls JarURLConnection.getJarFile directly");
            } else if (!(rawGetJar.isEmpty() && helperGetJar == 1)) {
                throw new IllegalStateException("Unexpected getJarFile counts in " + jm.name
                        + ": raw=" + rawGetJar.size() + " helper=" + helperGetJar);
            }
        }

        boolean resolveOk = methodMatches(cn, expResolve, issues);
        boolean hasPrefixOk = methodMatches(cn, expHasPrefix, issues);
        boolean openJarOk = methodMatches(cn, expOpenJar, issues);

        if (!apply || (!patchGetRes && jarOpenSites.isEmpty() && resolveOk && hasPrefixOk && openJarOk)) {
            return;
        }
        if (patchGetRes) {
            copyDir.instructions.set(rawGetRes.get(0),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, GJR_OWNER, HELPER_RESOLVE_NAME, HELPER_RESOLVE_DESC, false));
        }
        for (Map.Entry<MethodNode, MethodInsnNode> site : jarOpenSites.entrySet()) {
            site.getKey().instructions.set(site.getValue(),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, GJR_OWNER, HELPER_OPEN_JAR_NAME, HELPER_OPEN_JAR_DESC, false));
        }
        if (!resolveOk) {
            replaceOrAddMethod(cn, expResolve);
        }
        if (!hasPrefixOk) {
            replaceOrAddMethod(cn, expHasPrefix);
        }
        if (!openJarOk) {
            replaceOrAddMethod(cn, expOpenJar);
        }
        replacements.put(GJR_ENTRY, writeAndCheck(cn, GJR_ENTRY));
    }

    // ---- 2. TabConfig + OalgoLazyTabList + TabConfig$Deserializer ----

    private static void processTabConfig(
            byte[] classBytes, byte[] tabTplBytes, boolean apply,
            List<String> issues, Map<String, byte[]> replacements) {
        ClassNode tpl = readClass(tabTplBytes);
        MethodNode expGetTabs = loadExactMethod(tpl, METHOD_GET_TABS, "()Ljava/util/List;", PKG_STAT_SYNTH);
        MethodNode expFromTpl = loadExactMethod(tpl, METHOD_FROM_TEMPLATE, METHOD_FROM_TEMPLATE_DESC, PKG_STAT_SYNTH);
        MethodNode expIcon = loadExactMethod(tpl, "icon", "()L" + ITEM_STACK + ";", Opcodes.ACC_PUBLIC);

        ClassNode cn = readClass(classBytes);
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");

        FieldInsnNode putTabEmpty = findPutStatic(clinit, TAB_OWNER, "TAB_EMPTY", "L" + IDENTIFIER + ";");
        FieldInsnNode putDefaultTabs = findPutStatic(clinit, TAB_OWNER, "DEFAULT_TABS", "Ljava/util/List;");
        if (putTabEmpty == null || putDefaultTabs == null) {
            throw new IllegalStateException("Missing TAB_EMPTY or DEFAULT_TABS PUTSTATIC in TabConfig.<clinit>");
        }

        List<AbstractInsnNode> between = collectRealBetween(putTabEmpty, putDefaultTabs);
        boolean clinitPatched = isLazyTabClinit(between);
        boolean clinitOriginal = isOriginalTabClinit(between);
        if (!clinitPatched && !clinitOriginal) {
            throw new IllegalStateException("Unexpected TabConfig.<clinit> DEFAULT_TABS initializer (" + between.size() + " insns)");
        }
        if (!clinitPatched) {
            issues.add("UNPATCHED: TabConfig.<clinit> eagerly constructs DEFAULT_TABS ItemStacks");
        }

        MethodNode buildTabs = findMethod(cn, METHOD_BUILD_TABS, "()Ljava/util/List;");
        boolean buildTabsOk = buildTabs != null
                && buildTabs.access == PRIV_STAT_SYNTH
                && isValidBuildTabsMethod(buildTabs);
        if (!buildTabsOk) {
            if (clinitPatched) {
                throw new IllegalStateException("TabConfig.<clinit> patched but " + METHOD_BUILD_TABS + " missing/invalid");
            }
            issues.add("UNPATCHED: missing TabConfig." + METHOD_BUILD_TABS);
        }

        boolean cacheFieldOk = hasField(cn, FIELD_DEFAULT_TABS_CACHE, "Ljava/util/List;",
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC);
        boolean tplFieldOk = hasField(cn, FIELD_ICON_TEMPLATE, "L" + ITEM_STACK_TEMPLATE + ";",
                Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC);
        boolean cachedIconFieldOk = hasField(cn, FIELD_CACHED_ICON, "L" + ITEM_STACK + ";",
                Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC);
        if (!cacheFieldOk) {
            issues.add("UNPATCHED: missing TabConfig." + FIELD_DEFAULT_TABS_CACHE);
        }
        if (!tplFieldOk) {
            issues.add("UNPATCHED: missing TabConfig." + FIELD_ICON_TEMPLATE);
        }
        if (!cachedIconFieldOk) {
            issues.add("UNPATCHED: missing TabConfig." + FIELD_CACHED_ICON);
        }

        boolean getTabsOk = methodMatches(cn, expGetTabs, issues);
        boolean fromTplOk = methodMatches(cn, expFromTpl, issues);
        boolean iconOk = methodMatches(cn, expIcon, issues);

        if (!apply || (clinitPatched && buildTabsOk && cacheFieldOk && tplFieldOk
                && cachedIconFieldOk && getTabsOk && fromTplOk && iconOk)) {
            return;
        }

        if (!clinitPatched) {
            // Build oalgo$buildDefaultTabs() from the exact original <clinit> instructions
            MethodNode newBuild = new MethodNode(ASM_API, PRIV_STAT_SYNTH, METHOD_BUILD_TABS, "()Ljava/util/List;", null, null);
            for (AbstractInsnNode insn : between) {
                newBuild.instructions.add(insn.clone(Map.of()));
            }
            newBuild.instructions.add(new InsnNode(Opcodes.ARETURN));
            replaceOrAddMethod(cn, newBuild);

            // Remove original instructions & orphaned line numbers between putTabEmpty and putDefaultTabs
            List<AbstractInsnNode> toRemove = new ArrayList<>();
            for (AbstractInsnNode cur = putTabEmpty.getNext(); cur != null && cur != putDefaultTabs; cur = cur.getNext()) {
                if (cur.getOpcode() >= 0 || cur instanceof LineNumberNode) {
                    toRemove.add(cur);
                }
            }
            for (AbstractInsnNode r : toRemove) {
                clinit.instructions.remove(r);
            }
            InsnList lazyInit = new InsnList();
            lazyInit.add(new TypeInsnNode(Opcodes.NEW, LAZY_LIST_OWNER));
            lazyInit.add(new InsnNode(Opcodes.DUP));
            lazyInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LAZY_LIST_OWNER, "<init>", "()V", false));
            clinit.instructions.insertBefore(putDefaultTabs, lazyInit);
        }

        if (!cacheFieldOk) {
            replaceOrAddField(cn, new FieldNode(
                    ASM_API,
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    FIELD_DEFAULT_TABS_CACHE, "Ljava/util/List;", null, null));
        }
        if (!tplFieldOk) {
            replaceOrAddField(cn, new FieldNode(
                    ASM_API,
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_SYNTHETIC,
                    FIELD_ICON_TEMPLATE, "L" + ITEM_STACK_TEMPLATE + ";", null, null));
        }
        if (!cachedIconFieldOk) {
            replaceOrAddField(cn, new FieldNode(
                    ASM_API,
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    FIELD_CACHED_ICON, "L" + ITEM_STACK + ";", null, null));
        }
        if (!getTabsOk) {
            replaceOrAddMethod(cn, expGetTabs);
        }
        if (!fromTplOk) {
            replaceOrAddMethod(cn, expFromTpl);
        }
        if (!iconOk) {
            replaceOrAddMethod(cn, expIcon);
        }

        replacements.put(TAB_ENTRY, writeAndCheck(cn, TAB_ENTRY));
    }

    private static boolean isLazyTabClinit(List<AbstractInsnNode> insns) {
        if (insns.size() != 3) {
            return false;
        }
        if (!(insns.get(0) instanceof TypeInsnNode t) || t.getOpcode() != Opcodes.NEW || !LAZY_LIST_OWNER.equals(t.desc)) {
            return false;
        }
        if (insns.get(1).getOpcode() != Opcodes.DUP) {
            return false;
        }
        return insns.get(2) instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKESPECIAL
                && LAZY_LIST_OWNER.equals(m.owner)
                && "<init>".equals(m.name)
                && "()V".equals(m.desc);
    }

    private static boolean isOriginalTabClinit(List<AbstractInsnNode> insns) {
        if (insns.size() < 20) {
            return false;
        }
        if (!(insns.get(0) instanceof IntInsnNode ii) || ii.getOpcode() != Opcodes.BIPUSH || ii.operand != 16) {
            return false;
        }
        if (!(insns.get(1) instanceof TypeInsnNode ti) || ti.getOpcode() != Opcodes.ANEWARRAY || !TAB_OWNER.equals(ti.desc)) {
            return false;
        }
        AbstractInsnNode last = insns.get(insns.size() - 1);
        if (!(last instanceof MethodInsnNode m)
                || m.getOpcode() != Opcodes.INVOKESTATIC
                || !"java/util/List".equals(m.owner)
                || !"of".equals(m.name)
                || !"([Ljava/lang/Object;)Ljava/util/List;".equals(m.desc)) {
            return false;
        }
        for (AbstractInsnNode n : insns) {
            if (n instanceof JumpInsnNode || n instanceof TableSwitchInsnNode || n instanceof LookupSwitchInsnNode) {
                return false;
            }
        }
        return true;
    }

    private static boolean isValidBuildTabsMethod(MethodNode mn) {
        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                real.add(n);
            }
        }
        if (real.size() < 21 || real.get(real.size() - 1).getOpcode() != Opcodes.ARETURN) {
            return false;
        }
        return isOriginalTabClinit(real.subList(0, real.size() - 1));
    }

    private static void processLazyTabList(
            byte[] existingBytes, byte[] expectedBytes, boolean apply,
            List<String> issues, Map<String, byte[]> replacements, Map<String, byte[]> additions) {
        if (existingBytes != null && Arrays.equals(existingBytes, expectedBytes)) {
            return;
        }
        issues.add(existingBytes == null
                ? "UNPATCHED: missing " + LAZY_LIST_ENTRY
                : "DRIFT: " + LAZY_LIST_ENTRY + " differs from compiled template");
        if (!apply) {
            return;
        }
        checkClassBytes(expectedBytes, LAZY_LIST_ENTRY, true);
        if (existingBytes != null) {
            replacements.put(LAZY_LIST_ENTRY, expectedBytes);
        } else {
            additions.put(LAZY_LIST_ENTRY, expectedBytes);
        }
    }

    private static void processTabConfigDeserializer(
            byte[] classBytes, boolean apply,
            List<String> issues, Map<String, byte[]> replacements) {
        ClassNode cn = readClass(classBytes);
        MethodNode mn = requireMethod(cn, "deserialize", TAB_DESER_DESC);

        FieldInsnNode origCodec = null;
        FieldInsnNode patchedCodec = null;
        TypeInsnNode origCast = null;
        TypeInsnNode patchedCast = null;
        MethodInsnNode origInit = null;
        MethodInsnNode patchedFactory = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "CODEC".equals(fi.name) && "Lcom/mojang/serialization/Codec;".equals(fi.desc)) {
                if (ITEM_STACK.equals(fi.owner)) {
                    origCodec = fi;
                } else if (ITEM_STACK_TEMPLATE.equals(fi.owner)) {
                    patchedCodec = fi;
                }
            } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST) {
                if (ITEM_STACK.equals(ti.desc)) {
                    origCast = ti;
                } else if (ITEM_STACK_TEMPLATE.equals(ti.desc)) {
                    patchedCast = ti;
                }
            } else if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && TAB_OWNER.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && TAB_INIT_DESC.equals(mi.desc)) {
                    origInit = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && TAB_OWNER.equals(mi.owner)
                        && METHOD_FROM_TEMPLATE.equals(mi.name)
                        && METHOD_FROM_TEMPLATE_DESC.equals(mi.desc)) {
                    patchedFactory = mi;
                }
            }
        }

        if (patchedCodec != null && patchedCast != null && patchedFactory != null
                && origCodec == null && origCast == null && origInit == null) {
            return;
        }
        if (origCodec == null || origCast == null || origInit == null
                || patchedCodec != null || patchedCast != null || patchedFactory != null) {
            throw new IllegalStateException("Unexpected TabConfig$Deserializer.deserialize bytecode pattern");
        }

        // Verify exact NEW TabConfig; DUP; ALOAD 5; ALOAD 7; ALOAD 6; INVOKESPECIAL <init> sequence
        AbstractInsnNode a3 = prevReal(origInit);
        AbstractInsnNode a2 = prevReal(a3);
        AbstractInsnNode a1 = prevReal(a2);
        AbstractInsnNode dup = prevReal(a1);
        AbstractInsnNode nw = prevReal(dup);
        if (!(nw instanceof TypeInsnNode newTi && newTi.getOpcode() == Opcodes.NEW && TAB_OWNER.equals(newTi.desc))
                || dup == null || dup.getOpcode() != Opcodes.DUP
                || !(a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD)
                || !(a2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD)
                || !(a3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD)) {
            throw new IllegalStateException("Unexpected TabConfig constructor call sequence in Deserializer");
        }

        issues.add("UNPATCHED: TabConfig$Deserializer.deserialize eagerly parses ItemStack.CODEC before components are bound");
        if (!apply) {
            return;
        }

        origCodec.owner = ITEM_STACK_TEMPLATE;
        origCast.desc = ITEM_STACK_TEMPLATE;
        mn.instructions.remove(nw);
        mn.instructions.remove(dup);
        mn.instructions.set(origInit,
                new MethodInsnNode(Opcodes.INVOKESTATIC, TAB_OWNER, METHOD_FROM_TEMPLATE, METHOD_FROM_TEMPLATE_DESC, false));

        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (("L" + ITEM_STACK + ";").equals(lv.desc)) {
                    lv.desc = "L" + ITEM_STACK_TEMPLATE + ";";
                }
            }
        }

        replacements.put(TAB_DESER_ENTRY, writeAndCheck(cn, TAB_DESER_ENTRY));
    }

    // ---- 3. Lenient JSON reading (ResourceScanner, PackInfoManager, LazyJsonDataManager) ----

    private static void processResourceScanner(
            byte[] classBytes, byte[] jsonTplBytes, boolean apply,
            List<String> issues, Map<String, byte[]> replacements) {
        ClassNode tpl = readClass(jsonTplBytes);
        MethodNode expLenient = loadRemappedHelper(
                tpl, JSON_TPL_OWNER, RES_SCANNER_OWNER, HELPER_LENIENT_NAME, FROM_JSON_DESC, PUB_STAT_SYNTH);

        ClassNode cn = readClass(classBytes);
        List<MethodNode> targets = List.of(
                requireMethod(cn, "scanDirectory",
                        "(Lnet/minecraft/server/packs/resources/ResourceManager;"
                        + "Lnet/minecraft/resources/FileToIdConverter;Lcom/google/gson/Gson;)Ljava/util/Map;"),
                requireMethod(cn, "scanDirectoryAll",
                        "(Lnet/minecraft/server/packs/resources/ResourceManager;"
                        + "Lnet/minecraft/resources/FileToIdConverter;Lcom/google/gson/Gson;)Ljava/util/Map;"));

        Map<MethodNode, MethodInsnNode> sites = new LinkedHashMap<>();
        for (MethodNode mn : targets) {
            MethodInsnNode raw = findSingleGsonFromJsonSite(mn, RES_SCANNER_OWNER + "." + mn.name, issues);
            if (raw != null) {
                sites.put(mn, raw);
            }
        }
        boolean helperOk = methodMatches(cn, expLenient, issues);

        if (!apply || (sites.isEmpty() && helperOk)) {
            return;
        }
        for (Map.Entry<MethodNode, MethodInsnNode> site : sites.entrySet()) {
            site.getKey().instructions.set(site.getValue(),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, RES_SCANNER_OWNER, HELPER_LENIENT_NAME, FROM_JSON_DESC, false));
        }
        if (!helperOk) {
            replaceOrAddMethod(cn, expLenient);
        }
        replacements.put(RES_SCANNER_ENTRY, writeAndCheck(cn, RES_SCANNER_ENTRY));
    }

    private static void processSingleGsonHelperRedirect(
            byte[] classBytes, String entryName, String methodName, String methodDesc,
            boolean apply, List<String> issues, Map<String, byte[]> replacements) {
        ClassNode cn = readClass(classBytes);
        MethodNode mn = requireMethod(cn, methodName, methodDesc);
        MethodInsnNode raw = findSingleGsonFromJsonSite(mn, cn.name + "." + methodName, issues);
        if (!apply || raw == null) {
            return;
        }
        mn.instructions.set(raw,
                new MethodInsnNode(Opcodes.INVOKESTATIC, RES_SCANNER_OWNER, HELPER_LENIENT_NAME, FROM_JSON_DESC, false));
        replacements.put(entryName, writeAndCheck(cn, entryName));
    }

    private static MethodInsnNode findSingleGsonFromJsonSite(MethodNode mn, String label, List<String> issues) {
        List<MethodInsnNode> rawCalls = new ArrayList<>();
        int patchedCalls = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC) {
                if (GSON_HELPER_OWNER.equals(min.owner)
                        && "fromJson".equals(min.name)
                        && FROM_JSON_DESC.equals(min.desc)) {
                    rawCalls.add(min);
                } else if (RES_SCANNER_OWNER.equals(min.owner)
                        && HELPER_LENIENT_NAME.equals(min.name)
                        && FROM_JSON_DESC.equals(min.desc)) {
                    patchedCalls++;
                }
            }
        }
        if (rawCalls.size() == 1 && patchedCalls == 0) {
            issues.add("UNPATCHED: " + label + " still calls strict GsonHelper.fromJson");
            return rawCalls.get(0);
        }
        if (rawCalls.isEmpty() && patchedCalls == 1) {
            return null;
        }
        throw new IllegalStateException("Unexpected GsonHelper.fromJson counts in " + label
                + ": raw=" + rawCalls.size() + " patched=" + patchedCalls);
    }

    // ---- Shared ASM helpers ----

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static MethodNode loadRemappedHelper(
            ClassNode templateNode, String fromOwner, String toOwner,
            String name, String desc, int access) {
        MethodNode src = requireMethod(templateNode, name, desc);
        String[] exceptions = (src.exceptions == null || src.exceptions.isEmpty())
                ? null : src.exceptions.toArray(new String[0]);
        SimpleRemapper remapper = new SimpleRemapper(ASM_API, Map.of(fromOwner, toOwner));
        MethodNode dst = new MethodNode(ASM_API, access, name, desc, null, exceptions);
        src.accept(new MethodRemapper(dst, remapper));
        dst.localVariables = null;
        return dst;
    }

    private static MethodNode loadExactMethod(ClassNode templateNode, String name, String desc, int access) {
        MethodNode src = requireMethod(templateNode, name, desc);
        String[] exceptions = (src.exceptions == null || src.exceptions.isEmpty())
                ? null : src.exceptions.toArray(new String[0]);
        MethodNode dst = new MethodNode(ASM_API, access, name, desc, null, exceptions);
        src.accept(dst);
        dst.localVariables = null;
        return dst;
    }

    private static String renderMethod(MethodNode mn) {
        if (mn == null) {
            return "";
        }
        Textifier textifier = new Textifier(ASM_API) {
            {
                this.tab = "  ";
            }
        };
        mn.accept(new TraceMethodVisitor(textifier));
        StringWriter sw = new StringWriter();
        textifier.print(new PrintWriter(sw));
        return mn.access + "|" + mn.name + mn.desc + "|" + mn.exceptions + "\n" + sw;
    }

    private static boolean methodMatches(ClassNode cn, MethodNode expected, List<String> issues) {
        MethodNode cur = findMethod(cn, expected.name, expected.desc);
        if (cur != null && renderMethod(expected).equals(renderMethod(cur))) {
            return true;
        }
        issues.add(cur == null
                ? "UNPATCHED: missing " + cn.name + "." + expected.name + expected.desc
                : "DRIFT: " + cn.name + "." + expected.name + expected.desc + " bytecode differs from template");
        return false;
    }

    private static void replaceOrAddMethod(ClassNode cn, MethodNode replacement) {
        MethodNode existing = findMethod(cn, replacement.name, replacement.desc);
        if (existing != null) {
            int idx = cn.methods.indexOf(existing);
            cn.methods.set(idx, replacement);
        } else {
            cn.methods.add(replacement);
        }
    }

    private static boolean hasField(ClassNode cn, String name, String desc, int access) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc) && fn.access == access) {
                return true;
            }
        }
        return false;
    }

    private static void replaceOrAddField(ClassNode cn, FieldNode field) {
        cn.fields.removeIf(f -> field.name.equals(f.name) && field.desc.equals(f.desc));
        cn.fields.add(field);
    }

    private static FieldInsnNode findPutStatic(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && owner.equals(fi.owner)
                    && name.equals(fi.name)
                    && desc.equals(fi.desc)) {
                return fi;
            }
        }
        return null;
    }

    private static List<AbstractInsnNode> collectRealBetween(AbstractInsnNode startExcl, AbstractInsnNode endExcl) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode cur = startExcl.getNext(); cur != null && cur != endExcl; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) {
                list.add(cur);
            }
        }
        return list;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) {
            return null;
        }
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static byte[] writeAndCheck(ClassNode cn, String entryName) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        checkClassBytes(bytes, entryName, true);
        return bytes;
    }

    private static void checkClassBytes(byte[] bytes, String entryName, boolean log) {
        // Structural + frame syntax check without full classpath hierarchy resolution.
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        if (log) {
            System.out.println("CHECK_CLASS_OK " + entryName + " (" + bytes.length + " B)");
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
        }
        return mn;
    }

    // ---- Jar rewrite & integrity verification ----

    private static void rewriteJar(
            Path jarPath, Map<String, byte[]> replacements,
            Map<String, byte[]> additions, long addedEntryTime) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".p2mtacz.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), 65536))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean strippedSig = false;
                Enumeration<? extends ZipEntry> en = zf.entries();
                List<ZipEntry> entries = new ArrayList<>();
                Set<String> seen = new HashSet<>();
                while (en.hasMoreElements()) {
                    ZipEntry e = en.nextElement();
                    if (isSignatureFile(e.getName())) {
                        strippedSig = true;
                        continue;
                    }
                    entries.add(e);
                    seen.add(e.getName());
                }
                for (ZipEntry e : entries) {
                    String name = e.getName();
                    byte[] data = replacements.containsKey(name)
                            ? replacements.get(name)
                            : readAll(zf.getInputStream(e));
                    if (strippedSig && "META-INF/MANIFEST.MF".equalsIgnoreCase(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, e.getMethod(), e.getTime());
                }
                for (Map.Entry<String, byte[]> add : additions.entrySet()) {
                    if (seen.contains(add.getKey())) {
                        throw new IllegalStateException("Duplicate entry on add: " + add.getKey());
                    }
                    writeEntry(zos, add.getKey(), add.getValue(), ZipEntry.DEFLATED, addedEntryTime);
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
        } catch (Throwable t) {
            try {
                Files.deleteIfExists(tmp);
            } catch (IOException ignored) {
            }
            throw t;
        }
    }

    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[65536];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify full stream + CRC32
                    }
                }
            }
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time)
            throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) {
            return false;
        }
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) {
                continue;
            }
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) {
                    continue;
                }
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) {
                    continue;
                }
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        try (InputStream in = is) {
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) >= 0) {
                baos.write(buf, 0, n);
            }
            return baos.toByteArray();
        }
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate `{name}` executable")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots = [asm_dir] if asm_dir else list(DEFAULT_ASM_ROOTS)
    needed = ("asm", "asm-tree", "asm-util", "asm-analysis", "asm-commons")
    picked: dict[str, Path] = {}
    for root_str in roots:
        root = Path(root_str)
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("*.jar")):
            stem = jar.stem
            if stem.endswith(("-sources", "-javadoc")):
                continue
            for prefix in needed:
                if stem.startswith(prefix + "-") and stem[len(prefix) + 1 :][:1].isdigit():
                    picked[prefix] = jar
    missing = [p for p in needed if p not in picked]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars {missing} under {roots}")
    return [str(picked[p]) for p in needed]


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Zip integrity failure in {jar_path.name}: bad member {bad}")


_LOOT_CONDITION_TYPES: frozenset[str] = frozenset({
    "minecraft:all_of",
    "minecraft:any_of",
    "minecraft:entity_properties",
    "minecraft:inverted",
    "minecraft:location_check",
    "minecraft:match_block",
    "minecraft:match_tool",
    "minecraft:reference",
})

_ENTITY_SUB_PREDICATE_KEYS: dict[str, str] = {
    "type": "minecraft:entity_type",
    "location": "minecraft:location",
    "stepping_on": "minecraft:stepping_on",
    "movement_affected_by": "minecraft:movement_affected_by",
    "distance": "minecraft:distance",
    "movement": "minecraft:movement",
    "effects": "minecraft:effects",
    "nbt": "minecraft:nbt",
    "flags": "minecraft:flags",
    "equipment": "minecraft:equipment",
    "periodic_tick": "minecraft:periodic_tick",
    "vehicle": "minecraft:vehicle",
    "passenger": "minecraft:passenger",
    "targeted_entity": "minecraft:targeted_entity",
    "team": "minecraft:team",
    "slots": "minecraft:slots",
    "components": "minecraft:components",
    "predicates": "minecraft:predicates",
    "entity_tags": "minecraft:entity_tags",
}


def _replace_key_preserving_order(d: dict, old_key: str, new_key: str, new_val: object) -> dict:
    out: dict = {}
    for k, v in d.items():
        if k == old_key:
            out[new_key] = new_val
        else:
            out[k] = v
    return out


def _migrate_entity_condition(val: object) -> tuple[bool, object | None]:
    """Migrate a legacy bare EntityPredicate dict to MC 26.4 minecraft:entity_properties."""
    if not isinstance(val, dict):
        return False, val
    if val.get("type") in _LOOT_CONDITION_TYPES:
        return False, val
    if not val:
        # Empty legacy `"entity": {}` means unconditional; omit optional field in MC 26.4.
        return True, None
    mapped: dict = {}
    for k, v in val.items():
        mapped[_ENTITY_SUB_PREDICATE_KEYS.get(k, k)] = v
    return True, {
        "type": "minecraft:entity_properties",
        "entity": "this",
        "predicate": mapped,
    }


def _migrate_advancement_obj(obj: dict) -> bool:
    criteria = obj.get("criteria")
    if not isinstance(criteria, dict):
        return False
    changed = False
    removed_criteria: set[str] = set()
    for crit_name, crit in list(criteria.items()):
        if not isinstance(crit, dict):
            continue
        trigger = crit.get("trigger")
        conds = crit.get("conditions")
        if not isinstance(conds, dict):
            continue

        if trigger == "minecraft:recipe_crafted":
            rec_ref = conds.get("recipes", conds.get("recipe_id"))
            if rec_ref == "minecraft:armor_dye" and len(criteria) > 1:
                del criteria[crit_name]
                removed_criteria.add(crit_name)
                changed = True
                continue
            if "recipe_id" in conds and "recipes" not in conds:
                crit["conditions"] = _replace_key_preserving_order(
                    conds, "recipe_id", "recipes", conds["recipe_id"]
                )
                conds = crit["conditions"]
                changed = True

        elif trigger == "minecraft:item_used_on_block":
            loc = conds.get("location")
            if isinstance(loc, list):
                terms: list[dict] = []
                for elem in loc:
                    if isinstance(elem, dict):
                        if "condition" in elem and "type" not in elem:
                            elem = _replace_key_preserving_order(elem, "condition", "type", elem["condition"])
                        terms.append(elem)
                item_pred = conds.pop("item", None)
                if isinstance(item_pred, dict):
                    terms.append({"type": "minecraft:match_tool", "predicate": item_pred})
                if len(terms) == 1:
                    conds["location"] = terms[0]
                elif len(terms) > 1:
                    conds["location"] = {"type": "minecraft:all_of", "terms": terms}
                changed = True

        for ent_key in ("player", "entity"):
            if ent_key in conds:
                c_changed, migrated = _migrate_entity_condition(conds[ent_key])
                if c_changed:
                    if migrated is None:
                        del conds[ent_key]
                    else:
                        conds[ent_key] = migrated
                    changed = True

    if removed_criteria and isinstance(obj.get("requirements"), list):
        new_reqs = []
        for group in obj["requirements"]:
            if isinstance(group, list):
                filtered = [c for c in group if c not in removed_criteria]
                if filtered:
                    new_reqs.append(filtered)
        if new_reqs:
            obj["requirements"] = new_reqs
        else:
            del obj["requirements"]

    return changed


def _migrate_loot_injector_obj(obj: dict) -> bool:
    pools = obj.get("pools")
    if not isinstance(pools, list):
        return False
    changed = False
    for pool in pools:
        if not isinstance(pool, dict):
            continue
        entries = pool.get("entries")
        if not isinstance(entries, list):
            continue
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            if "functions" in entry and "modifier" not in entry:
                raw_fns = entry["functions"]
                if not isinstance(raw_fns, list) or not raw_fns:
                    continue
                migrated_fns: list[dict] = []
                for fn in raw_fns:
                    if not isinstance(fn, dict):
                        continue
                    fn_out = dict(fn)
                    if "function" in fn_out and "type" not in fn_out:
                        fn_out = _replace_key_preserving_order(fn_out, "function", "type", fn_out["function"])
                    if fn_out.get("type") == "minecraft:set_count":
                        cnt = fn_out.get("count")
                        if isinstance(cnt, dict) and "type" not in cnt and "min" in cnt and "max" in cnt:
                            fn_out["count"] = {"type": "minecraft:uniform", **cnt}
                    migrated_fns.append(fn_out)
                mod_val: object = migrated_fns[0] if len(migrated_fns) == 1 else migrated_fns
                entries[idx] = _replace_key_preserving_order(entry, "functions", "modifier", mod_val)
                changed = True
    return changed


def collect_json_migrations(jar_path: Path) -> dict[str, bytes]:
    """Return {zip_entry_name: migrated_utf8_bytes} for any TACZ data JSON needing MC 26.4 upgrade."""
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir() or not name.endswith(".json"):
                continue
            is_adv = "/data/tacz/advancement/" in name or name.startswith("data/tacz/advancement/")
            is_loot_inj = "/data/tacz/tacz_loot_injectors/" in name or name.startswith("data/tacz/tacz_loot_injectors/")
            if not (is_adv or is_loot_inj):
                continue
            raw = zf.read(name)
            text = raw.decode("utf-8")
            obj = json.loads(text)
            if not isinstance(obj, dict):
                continue
            changed = _migrate_advancement_obj(obj) if is_adv else _migrate_loot_injector_obj(obj)
            if changed:
                out_text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
                replacements[name] = out_text.encode("utf-8")
    return replacements


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    json_migrations = collect_json_migrations(jar_path)

    with tempfile.TemporaryDirectory(prefix="p2m_tacz_") as tmpdir:
        tmp = Path(tmpdir)
        stubs_src = tmp / "stubs_src"
        stubs_out = tmp / "stubs_out"
        tpl_src = tmp / "tpl_src"
        tpl_out = tmp / "tpl_out"
        patcher_out = tmp / "patcher_out"
        json_out = tmp / "json_out"
        for d in (stubs_src, stubs_out, tpl_src, tpl_out, patcher_out, json_out):
            d.mkdir(parents=True, exist_ok=True)

        for rel_name, payload in json_migrations.items():
            dst = json_out / rel_name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(payload)

        stub_files: list[str] = []
        for rel, body in COMPILE_STUBS.items():
            p = stubs_src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8", newline="\n")
            stub_files.append(str(p))

        stub_comp = subprocess.run(
            [javac, "--release", "21", "-g:none", "-d", str(stubs_out), *stub_files],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if stub_comp.returncode != 0:
            sys.stderr.write(stub_comp.stdout)
            sys.stderr.write(stub_comp.stderr)
            raise RuntimeError(f"javac (stubs) failed with rc={stub_comp.returncode}")

        tpl_files: list[str] = []
        for rel, body in TEMPLATE_SOURCES.items():
            p = tpl_src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8", newline="\n")
            tpl_files.append(str(p))

        tpl_comp = subprocess.run(
            [javac, "--release", "21", "-g:none", "-cp", str(stubs_out), "-d", str(tpl_out), *tpl_files],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if tpl_comp.returncode != 0:
            sys.stderr.write(tpl_comp.stdout)
            sys.stderr.write(tpl_comp.stderr)
            raise RuntimeError(f"javac (templates) failed with rc={tpl_comp.returncode}")

        src = tmp / "SwarmP2mTaczAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(patcher_out), str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            sys.stderr.write(comp.stderr)
            raise RuntimeError(f"javac (patcher) failed with rc={comp.returncode}")

        run_cp = os.pathsep.join([str(patcher_out), *asm_jars])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2mTaczAsmPatcher", mode, str(jar_path), str(tpl_out), str(json_out)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_file():
        return p
    return p / TARGET_JAR


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch TACZ gunpack export, lazy TabConfig, and lenient JSON parsing (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patch to mods dir (or TACZ jar)")
    group.add_argument("--check", metavar="MODS_DIR", help="Check mods dir (or TACZ jar) without modifying")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM directory")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    jar_path = resolve_target(args.apply or args.check)
    if not jar_path.is_file():
        sys.stderr.write(f"ERROR: Target jar not found: {jar_path}\n")
        return 2

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc == 0 and mode == "apply":
        verify_zip_integrity(jar_path)
    elapsed = time.monotonic() - t0
    print(f"DONE mode={mode} rc={rc} elapsed={elapsed:.2f}s")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
