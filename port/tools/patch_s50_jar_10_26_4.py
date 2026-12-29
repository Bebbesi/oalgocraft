#!/usr/bin/env python3
"""OalgoCraft S50 JAR-10 (Occult & Nature Magic) — Bytecode Bug-Fix & Java 25 Patcher.

Deterministic, idempotent OW2 ASM 9.x + resource patcher covering Slice JAR-10
(MC 26.4, NeoForge 26.4.0.32-beta, Temurin JDK 25):

  1. Malum-Suite-26.4.jar
     - data/malum/kubejs/recipe_schema/spirit_repair.json:
       Mark `validItems` optional (`"optional": []`) and allow empty lists
       (`"min": 0`), eliminating 24 KubeJS RecipeComponentValue WARNs/boot on
       regex-based `spirit_repair` recipes.
     - com/sammy/malum/core/handlers/SoulWardHandler.entityTick:
       Check `entity.hasData(SOUL_WARD)` first (avoiding redundant attribute
       lookup when Soul Ward is active) and stride non-player mobs without
       Soul Ward data to every 16th tick (`(tickCount & 15) == 0`), cutting
       per-tick `getAttributeValue(SOUL_WARD_CAPACITY)` overhead by >93% while
       preserving 20Hz player and active-Soul-Ward ticking.
     - com/sammy/malum/core/handlers/{SoulDataHandler,TouchOfDarknessHandler,
       GeasEffectHandler}.entityTick & Curio{Watcher,HiddenBlade}Necklace.entityTick:
       Fast-exit when `!entity.hasData(...)` to stop eagerly allocating default
       attachment objects and `ArrayList`s on every living entity every tick;
       replace capturing-lambda `forEach` in `GeasEffectHandler.entityTick` with
       a zero-allocation indexed loop.
     - com/sammy/malum/common/geas/oath/deliverance/UnmakersDisdainGeas
       .finalizedMalignantCritEvent:
       Null-guard `attacker.getAttribute(ATTACK_DAMAGE).getValue()` (default 0.0).
     - com/sammy/malum/common/payloads/waveform/OpenBlockEntityStateUpdatePayload
       .handle (C2S base for SpiritDiodeStateUpdatePayload & GustGizmoStateUpdatePayload):
       Enforce `!player.isSpectator()`, `level.isLoaded(pos)`, and 16-block reach
       (`distanceToSqr <= 256.0`) before `serverLevel.getBlockEntity(pos)`.
     - com/sammy/malum/common/payloads/waveform/SpiritDiodeVisualUpdatePayload.handle:
       Null-guard `player`/`level`/`pos` and check `level.isLoaded(pos)` before
       `level.getBlockEntity(pos)`.
     - team/lodestar/lodestone/handlers/ScreenshakeHandler.computeAngles:
       Fast-return when `intensity <= 0.0f` or `Minecraft.getInstance().level == null`
       (fixes NPE and avoids per-frame `ClientLevel.getRandom()` when idle).
     - com/sammy/malum/core/handlers/client/MalignantAegisRenderHandler.renderMalignantAegis
       & SoulWardRenderHandler.renderSoulWard:
       Null-guard `mc`, `mc.player`, `mc.level`, `mc.gui`, `mc.gui.hud`.
     - team/lodestar/lodestone/systems/sound/CachedBlockEntitySoundInstance.<clinit>:
       Wrap static `ACTIVE_SOUNDS` `WeakHashMap` with `Collections.synchronizedMap`.
     - com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity
       .serverTick:
       Replace `accelerators.stream().allMatch(IAltarAccelerator::canAccelerate)` with
       zero-allocation indexed loop.
     - com/sammy/malum/client/renderer/block/VoidDepotRenderer.extractRenderState:
       Replace per-frame `textToDisplay.stream().map(Component::literal).toList()`
       + `addAll` with zero-allocation indexed loop.

  2. Occultism-Suite-26.4.jar (+ nested JiJ codedefinedgui-26.4-neoforge-1.17.2.jar)
     - assets/occultism/models/block/chalk_glyph/0.json:
       Point missing `occultism:block/chalk_glyph/0` texture to existing
       `occultism:block/chalk_glyph/blank`.
     - com/klikli_dev/occultism/util/Math3DUtil.simpleTrace (both overloads):
       Replace `BlockPos.betweenClosedStream().map().sorted(Comparator).collect()`
       with direct zero-Stream O(N) straight-line traversal (and zero-List early
       exit on the Predicate overload).
     - com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity
       .activate:
       Guard `Level.getBlockState(pos)` inside `BlockPos.betweenClosed` with
       `level.isLoaded(pos)` (prevents synchronous unloaded-chunk force-loads).
     - com/klikli_dev/occultism/network/messages/MessageUpdateStacks.{compress,uncompress}:
       Close native zlib `Deflater`/`Inflater` via `try/finally { end(); }` (fixes
       native C-heap leak on every storage sync), cap upfront compress buffer size,
       guard `inflate` against `n == 0` infinite loop / >32 MiB zip-bomb, validate
       `0 <= count <= 65536`, and cap initial `ArrayList`/`IntArrayList` capacity at 256.
     - Packet decode unbounded-allocation OOM guards (`0 <= size <= 65536`,
       initial `ArrayList` capacity capped at `min(size, 256)`):
       * com/klikli_dev/occultism/network/messages/MessageUpdateLinkedMachines.decode
       * com/klikli_dev/modonomicon/book/BookCategory.readParallaxLayers
       * com/klikli_dev/modonomicon/networking/SyncResearchDataMessage.readList
     - com/klikli_dev/occultism/common/container/storage/StorageControllerContainerBase
       .findRecipeForMatrixClient:
       Null-guard `player`/`level`/`level.getServer()` (clears `currentRecipe` safely).
     - com/klikli_dev/occultism/common/entity/job/FilterableProcessingSpiritJob
       .matchesPickupItem:
       Replace `ingredients.stream().anyMatch(...)` with zero-alloc indexed loop.
     - com/klikli_dev/occultism/client/gui/storage/StorageControllerGuiBase
       .itemMatchesSearch:
       Replace `#` tooltip search `stream().map().collect(toList())` + `Joiner` +
       double `.toLowerCase()` with zero-Stream `StringBuilder` loop.
     - Nested JiJ `META-INF/jarjar/codedefinedgui-26.4-neoforge-1.17.2.jar` (ZIP_STORED):
       * MessageHandler$ClientMessageHandler.lambda$handleClient$0:
         Null-guard `mc`, `mc.player`, `mc.level`.
       * AttributeFilterDefinition.matches:
         Replace all 3 `List.stream().{anyMatch,allMatch,noneMatch}` branches with
         zero-allocation indexed loops.
     - Mixin configs (`modonomicon.mixins.json`, `modonomicon.neoforge.mixins.json`,
       `occultism.mixins.json`): bump `compatibilityLevel` to `JAVA_25`.

  3. ForbiddenArcanus-Suite-26.4.jar
     - assets/forbidden_arcanus/lang/en_us.json:
       Add missing English localization keys for `blood_test_tube`,
       `essence_utrem_jar`, `forbiddenomicon`, `omega_arcoin`, and `research_desk`.
     - com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity
       .serverTick:
       Eliminate 3 in-loop capturing lambdas (`PoiType` predicate cached per
       `EssenceType` ordinal + direct `Optional.isPresent()` jar attachment).

  4. NaturesAura-Suite-26.4.jar
     - de/ellpeck/naturesaura/blocks/tiles/{BlockEntityPlacer,BlockEntitySpring}:
       Guard cross-chunk `Level.getBlockState` and `Level.getFluidState` calls
       in `tick()` / `isLava()` with `Level.isLoaded(pos)`.
     - de/ellpeck/naturesaura/packet/ClientPacketHandlers.handleClient:
       Null-guard `mc`, `mc.level`, and `mc.player` (fixes NPE in case 0
       `ItemRangeVisualizer.visualize`).
     - vazkii/patchouli/client/handler/MultiblockVisualizationHandler.renderMultiblock:
       Null-guard `mc` and `mc.player` BEFORE `poseStack.pushPose()` (fixes NPE and
       prevents `PoseStack` imbalance).
     - de/ellpeck/naturesaura/api/misc/ILevelData.getOverworldData:
       Null-guard `level`, `level.getServer()`, and `server.getLevel(OVERWORLD)`.
     - de/ellpeck/naturesaura/blocks/tiles/BlockEntityBlastFurnaceBooster.tick:
       Short-circuit on `level instanceof ServerLevel`, `pos.below() instanceof
       BlastFurnaceBlockEntity`, and `oalgo$canBoost(getFurnaceData(bf))` BEFORE
       `canUseRightNow(6500)` and `RecipeManager.getRecipeFor(...)` (eliminates
       99-100% of per-tick recipe lookups and Aura area checks).
     - Mixin config (`patchouli_xplat.mixins.json`): bump `compatibilityLevel` to `JAVA_25`.

  5. Darkhax-Suite-26.4.jar
     - net/darkhax/bookshelf/common/api/data/codecs/stream/StreamCodecs.lambda$list$1:
       Validate `0 <= size <= 65536` and cap initial `ArrayList` capacity at
       `min(size, 256)` (blocks 4-byte OOM packet decode DoS).
     - Mixin configs (10 files: `attributefix.*`, `bookshelf.*`, `enchdesc.*`,
       `prickle.*`, `tipsmod.*`): bump `compatibilityLevel` to `JAVA_25`.

Safety invariants:
- ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES).
- Explicit Opcodes.F_FULL FrameNodes on every branch/loop/catch target in new methods.
- CheckClassAdapter + BasicVerifier + raw binary duplicate (name, desc) check.
- ZIP_STORED preserved for META-INF/jarjar/*.jar and directories; signatures stripped.

Usage:
  python port/tools/patch_s50_jar_10_26_4.py --check <mods_dir_or_jar>... [--asm-dir <dir>]
  python port/tools/patch_s50_jar_10_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    verify_zip_integrity,
)

TARGET_JARS = (
    "Malum-Suite-26.4.jar",
    "Occultism-Suite-26.4.jar",
    "ForbiddenArcanus-Suite-26.4.jar",
    "NaturesAura-Suite-26.4.jar",
    "Darkhax-Suite-26.4.jar",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class S50Jar10Patcher {
    private static final int ASM_API = Opcodes.ASM9;

    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String ENTITY_TICK_PRE = "net/neoforged/neoforge/event/tick/EntityTickEvent$Pre";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String MC_SERVER = "net/minecraft/server/MinecraftServer";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String BLAST_FURNACE_BE = "net/minecraft/world/level/block/entity/BlastFurnaceBlockEntity";
    private static final String ATTR_INST = "net/minecraft/world/entity/ai/attributes/AttributeInstance";
    private static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String MUTABLE_COMPONENT = "net/minecraft/network/chat/MutableComponent";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    private static final String REGISTRY_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String REG_BUF = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String FRIENDLY_BUF = "net/minecraft/network/FriendlyByteBuf";
    private static final String BYTE_BUF = "io/netty/buffer/ByteBuf";

    private static final int MAX_LIST_SIZE = 65536;
    private static final int MAX_INIT_CAP = 256;
    private static final int MAX_UNCOMPRESSED_BYTES = 33554432; // 32 MiB
    private static final double MAX_REACH_SQR = 256.0D;

    private static final String CDG_JIJ = "META-INF/jarjar/codedefinedgui-26.4-neoforge-1.17.2.jar";
    private static final String MALUM_REPAIR_SCHEMA = "data/malum/kubejs/recipe_schema/spirit_repair.json";
    private static final String OCC_CHALK_0_MODEL = "assets/occultism/models/block/chalk_glyph/0.json";
    private static final String FA_EN_US_LANG = "assets/forbidden_arcanus/lang/en_us.json";

    private static final Set<String> MIXIN_JSON_BUMP_OCC = Set.of(
        "modonomicon.mixins.json",
        "modonomicon.neoforge.mixins.json",
        "occultism.mixins.json"
    );
    private static final Set<String> MIXIN_JSON_BUMP_NA = Set.of(
        "patchouli_xplat.mixins.json"
    );
    private static final Set<String> MIXIN_JSON_BUMP_DH = Set.of(
        "attributefix.common.mixins.json",
        "attributefix.neoforge.mixins.json",
        "bookshelf.common.mixins.json",
        "bookshelf.neoforge.mixins.json",
        "enchdesc.common.mixins.json",
        "enchdesc.neoforge.mixins.json",
        "prickle.common.mixins.json",
        "prickle.neoforge.mixins.json",
        "tipsmod.mixins.json",
        "tipsmod.neoforge.mixins.json"
    );

    static final class Stats {
        int classesPatched;
        int assetsPatched;
        List<String> notes = new ArrayList<>();
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: S50Jar10Patcher <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jar = Path.of(args[i]);
            if (!Files.isRegularFile(jar)) {
                System.err.println("MISSING_JAR: " + jar);
                System.exit(2);
            }
            Stats st = new Stats();
            boolean changed = processJar(jar, apply, st);
            if (changed) anyPending = true;
            System.out.printf("S50_JAR10 JAR=%s mode=%s changed=%s classes=%d assets=%d%n",
                jar.getFileName(), args[0], changed, st.classesPatched, st.assetsPatched);
            for (String note : st.notes) {
                System.out.println("  + " + note);
            }
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean processJar(Path jarPath, boolean apply, Stats st) throws Exception {
        String jname = jarPath.getFileName().toString();
        byte[] orig = Files.readAllBytes(jarPath);
        byte[] patched = processZipBytes(jname, orig, apply, st, false);
        if (patched == null) return false;
        if (!apply) return true;

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50tmp");
        Files.write(tmp, patched);
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry zze = en.nextElement();
                try (InputStream is = zf.getInputStream(zze)) {
                    is.readAllBytes();
                }
            }
        }
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    private static byte[] processZipBytes(String jarName, byte[] orig, boolean apply, Stats st, boolean isNested) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);

            if (!isNested && "Occultism-Suite-26.4.jar".equals(jarName) && CDG_JIJ.equals(name)) {
                byte[] nestedOut = processZipBytes("codedefinedgui-jij", data, apply, st, true);
                if (nestedOut != null) {
                    anyChanged = true;
                    if (apply) replacements.put(name, nestedOut);
                }
                continue;
            }

            if ("Malum-Suite-26.4.jar".equals(jarName) && MALUM_REPAIR_SCHEMA.equals(name)) {
                byte[] jsonOut = patchMalumSpiritRepairSchema(data, st);
                if (jsonOut != null) {
                    anyChanged = true;
                    st.assetsPatched++;
                    if (apply) replacements.put(name, jsonOut);
                }
                continue;
            }

            if ("Occultism-Suite-26.4.jar".equals(jarName) && OCC_CHALK_0_MODEL.equals(name)) {
                byte[] jsonOut = patchOccChalkGlyph0Model(data, st);
                if (jsonOut != null) {
                    anyChanged = true;
                    st.assetsPatched++;
                    if (apply) replacements.put(name, jsonOut);
                }
                continue;
            }

            if ("ForbiddenArcanus-Suite-26.4.jar".equals(jarName) && FA_EN_US_LANG.equals(name)) {
                byte[] jsonOut = patchFaMissingLangKeys(data, st);
                if (jsonOut != null) {
                    anyChanged = true;
                    st.assetsPatched++;
                    if (apply) replacements.put(name, jsonOut);
                }
                continue;
            }

            if (isMixinBumpTarget(jarName, name)) {
                byte[] jsonOut = bumpMixinCompatLevel(name, data, st);
                if (jsonOut != null) {
                    anyChanged = true;
                    st.assetsPatched++;
                    if (apply) replacements.put(name, jsonOut);
                }
                continue;
            }

            if (!name.endsWith(".class") || name.equals("module-info.class") || name.startsWith("META-INF/versions/")) {
                continue;
            }

            String clsName = name.substring(0, name.length() - 6);
            byte[] out = transformClass(jarName, clsName, data, st);
            if (out != null) {
                anyChanged = true;
                st.classesPatched++;
                if (apply) replacements.put(name, out);
            }
        }

        if (!anyChanged) return null;
        if (!apply) return new byte[0];

        ByteArrayOutputStream baos = new ByteArrayOutputStream(orig.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry e : entries) {
                String name = e.getName();
                if (isSig(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry oe = new ZipEntry(name);
                if (e.getLastModifiedTime() != null) oe.setLastModifiedTime(e.getLastModifiedTime());
                int m = (e.isDirectory() || e.getMethod() == ZipEntry.STORED || name.startsWith("META-INF/jarjar/"))
                    ? ZipEntry.STORED : ZipEntry.DEFLATED;
                oe.setMethod(m);
                if (m == ZipEntry.STORED) {
                    oe.setSize(data.length);
                    oe.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    oe.setCrc(crc.getValue());
                }
                zos.putNextEntry(oe);
                if (!e.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    private static boolean isSig(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static boolean isMixinBumpTarget(String jarName, String entryName) {
        return switch (jarName) {
            case "Occultism-Suite-26.4.jar" -> MIXIN_JSON_BUMP_OCC.contains(entryName);
            case "NaturesAura-Suite-26.4.jar" -> MIXIN_JSON_BUMP_NA.contains(entryName);
            case "Darkhax-Suite-26.4.jar" -> MIXIN_JSON_BUMP_DH.contains(entryName);
            default -> false;
        };
    }

    private static byte[] bumpMixinCompatLevel(String entryName, byte[] data, Stats st) {
        String s = new String(data, StandardCharsets.UTF_8);
        String updated = s
            .replace("\"JAVA_17\"", "\"JAVA_25\"")
            .replace("\"JAVA_18\"", "\"JAVA_25\"")
            .replace("\"JAVA_21\"", "\"JAVA_25\"");
        if (updated.equals(s)) return null;
        st.notes.add(entryName + ": compatibilityLevel -> JAVA_25");
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] patchMalumSpiritRepairSchema(byte[] data, Stats st) {
        String s = new String(data, StandardCharsets.UTF_8);
        if (s.contains("\"min\": 0") && s.contains("\"optional\": []")) {
            return null;
        }
        // Normalize CRLF -> LF for reliable replacement
        String norm = s.replace("\r\n", "\n");
        String target =
            "    {\n" +
            "      \"name\": \"validItems\",\n" +
            "      \"role\": \"input\",\n" +
            "      \"type\": {\n" +
            "        \"type\": \"list\",\n" +
            "        \"component\": {\n" +
            "          \"type\": \"kubejs:registry_element\",\n" +
            "          \"registry\": \"minecraft:item\"\n" +
            "        }\n" +
            "      }\n" +
            "    }";
        String repl =
            "    {\n" +
            "      \"name\": \"validItems\",\n" +
            "      \"role\": \"input\",\n" +
            "      \"type\": {\n" +
            "        \"type\": \"list\",\n" +
            "        \"component\": {\n" +
            "          \"type\": \"kubejs:registry_element\",\n" +
            "          \"registry\": \"minecraft:item\"\n" +
            "        },\n" +
            "        \"min\": 0\n" +
            "      },\n" +
            "      \"optional\": []\n" +
            "    }";
        if (!norm.contains(target)) {
            throw new IllegalStateException("Unexpected spirit_repair.json structure");
        }
        String updated = norm.replace(target, repl);
        st.notes.add(MALUM_REPAIR_SCHEMA + ": validItems allow-empty (min=0) & optional=[] (A1-T3)");
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] patchOccChalkGlyph0Model(byte[] data, Stats st) {
        String s = new String(data, StandardCharsets.UTF_8);
        String missing = "\"occultism:block/chalk_glyph/0\"";
        String fixed = "\"occultism:block/chalk_glyph/blank\"";
        if (!s.contains(missing)) return null;
        String updated = s.replace(missing, fixed);
        st.notes.add(OCC_CHALK_0_MODEL + ": remap missing chalk_glyph/0 texture -> chalk_glyph/blank (A5-J10)");
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] patchFaMissingLangKeys(byte[] data, Stats st) {
        String s = new String(data, StandardCharsets.UTF_8);
        LinkedHashMap<String, String> required = new LinkedHashMap<>();
        required.put("block.forbidden_arcanus.essence_utrem_jar", "Essence Utrem Jar");
        required.put("block.forbidden_arcanus.forbiddenomicon", "Forbiddenomicon");
        required.put("block.forbidden_arcanus.research_desk", "Research Desk");
        required.put("item.forbidden_arcanus.blood_test_tube", "Blood Test Tube");
        required.put("item.forbidden_arcanus.omega_arcoin", "Omega Arcoin");

        List<Map.Entry<String, String>> missing = new ArrayList<>();
        for (Map.Entry<String, String> e : required.entrySet()) {
            if (!s.contains("\"" + e.getKey() + "\"")) {
                missing.add(e);
            }
        }
        if (missing.isEmpty()) return null;

        int closeIdx = s.lastIndexOf('}');
        if (closeIdx < 0) throw new IllegalStateException("Malformed JSON in " + FA_EN_US_LANG);
        String before = s.substring(0, closeIdx).replaceAll("\\s+$", "");
        String after = s.substring(closeIdx);
        StringBuilder sb = new StringBuilder(s.length() + 256);
        sb.append(before);
        for (Map.Entry<String, String> e : missing) {
            sb.append(",\n  \"").append(e.getKey()).append("\": \"").append(e.getValue()).append("\"");
        }
        sb.append("\n").append(after);
        st.notes.add(FA_EN_US_LANG + ": added " + missing.size() + " missing en_us lang keys (A5-J10)");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    // -------------------------------------------------------------------------
    // ASM Class Dispatch
    // -------------------------------------------------------------------------

    private static byte[] transformClass(String jarName, String clsName, byte[] data, Stats st) throws Exception {
        if (!isTargetClass(jarName, clsName)) return null;

        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major version > 69: " + clsName);
        }

        boolean mod = false;
        switch (jarName) {
            case "Malum-Suite-26.4.jar" -> {
                switch (clsName) {
                    case "com/sammy/malum/core/handlers/SoulWardHandler" ->
                        mod = patchMalumSoulWardTick(cn, st);
                    case "com/sammy/malum/core/handlers/SoulDataHandler" ->
                        mod = patchMalumHasDataTickGuard(cn, "LIVING_SOUL_INFO", st);
                    case "com/sammy/malum/core/handlers/TouchOfDarknessHandler" ->
                        mod = patchMalumHasDataTickGuard(cn, "TOUCH_OF_DARKNESS", st);
                    case "com/sammy/malum/common/item/curiosities/curios/sets/weeping/CurioWatcherNecklace" ->
                        mod = patchMalumHasDataTickGuard(cn, "CURIO_DATA", st);
                    case "com/sammy/malum/common/item/curiosities/curios/sets/weeping/CurioHiddenBladeNecklace" ->
                        mod = patchMalumHasDataTickGuard(cn, "CURIO_DATA", st);
                    case "com/sammy/malum/core/handlers/GeasEffectHandler" ->
                        mod = patchMalumGeasTick(cn, st);
                    case "com/sammy/malum/common/geas/oath/deliverance/UnmakersDisdainGeas" ->
                        mod = patchUnmakersDisdainGeas(cn, st);
                    case "com/sammy/malum/common/payloads/waveform/OpenBlockEntityStateUpdatePayload" ->
                        mod = patchMalumOpenStatePayload(cn, st);
                    case "com/sammy/malum/common/payloads/waveform/SpiritDiodeVisualUpdatePayload" ->
                        mod = patchMalumSpiritDiodeVisualPayload(cn, st);
                    case "team/lodestar/lodestone/handlers/ScreenshakeHandler" ->
                        mod = patchLodestoneScreenshake(cn, st);
                    case "com/sammy/malum/core/handlers/client/MalignantAegisRenderHandler" ->
                        mod = patchMalumHudNullGuard(cn, "renderMalignantAegis", st);
                    case "com/sammy/malum/core/handlers/client/SoulWardRenderHandler" ->
                        mod = patchMalumHudNullGuard(cn, "renderSoulWard", st);
                    case "team/lodestar/lodestone/systems/sound/CachedBlockEntitySoundInstance" ->
                        mod = patchLodestoneSyncWeakMap(cn, st);
                    case "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity" ->
                        mod = patchMalumSpiritAltarStream(cn, st);
                    case "com/sammy/malum/client/renderer/block/VoidDepotRenderer" ->
                        mod = patchMalumVoidDepotStream(cn, st);
                }
            }
            case "Occultism-Suite-26.4.jar" -> {
                switch (clsName) {
                    case "com/klikli_dev/occultism/util/Math3DUtil" ->
                        mod = patchOccMath3DUtilSimpleTrace(cn, st);
                    case "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity" ->
                        mod = patchOccGoldenBowlLoaded(cn, st);
                    case "com/klikli_dev/occultism/network/messages/MessageUpdateStacks" ->
                        mod = patchOccMessageUpdateStacks(cn, st);
                    case "com/klikli_dev/occultism/network/messages/MessageUpdateLinkedMachines" ->
                        mod = patchBoundedArrayListDecode(cn, "decode", "(L" + REG_BUF + ";)V", "readInt", st);
                    case "com/klikli_dev/modonomicon/book/BookCategory" ->
                        mod = patchBoundedArrayListDecode(cn, "readParallaxLayers", "(L" + REG_BUF + ";)Ljava/util/List;", "readVarInt", st);
                    case "com/klikli_dev/modonomicon/networking/SyncResearchDataMessage" ->
                        mod = patchBoundedArrayListDecode(cn, "readList", "(L" + REG_BUF + ";Lnet/minecraft/network/codec/StreamCodec;)Ljava/util/List;", "readVarInt", st);
                    case "com/klikli_dev/occultism/common/container/storage/StorageControllerContainerBase" ->
                        mod = patchOccStorageControllerClientGuard(cn, st);
                    case "com/klikli_dev/occultism/common/entity/job/FilterableProcessingSpiritJob" ->
                        mod = patchOccFilterableJobStream(cn, st);
                    case "com/klikli_dev/occultism/client/gui/storage/StorageControllerGuiBase" ->
                        mod = patchOccStorageSearchStream(cn, st);
                }
            }
            case "codedefinedgui-jij" -> {
                switch (clsName) {
                    case "com/klikli_dev/codedefinedgui/internal/network/MessageHandler$ClientMessageHandler" ->
                        mod = patchCdgClientHandlerGuard(cn, st);
                    case "com/klikli_dev/codedefinedgui/premade/filter/attribute/AttributeFilterDefinition" ->
                        mod = patchCdgAttributeFilterStream(cn, st);
                }
            }
            case "ForbiddenArcanus-Suite-26.4.jar" -> {
                if ("com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity".equals(clsName)) {
                    mod = patchFaQuantumInjectorLambdas(cn, st);
                }
            }
            case "NaturesAura-Suite-26.4.jar" -> {
                switch (clsName) {
                    case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityPlacer" ->
                        mod = patchNaPlacerLoaded(cn, st);
                    case "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpring" ->
                        mod = patchNaSpringLoaded(cn, st);
                    case "de/ellpeck/naturesaura/packet/ClientPacketHandlers" ->
                        mod = patchNaClientPacketGuard(cn, st);
                    case "vazkii/patchouli/client/handler/MultiblockVisualizationHandler" ->
                        mod = patchPatchouliMultiblockGuard(cn, st);
                    case "de/ellpeck/naturesaura/api/misc/ILevelData" ->
                        mod = patchNaILevelDataGuard(cn, st);
                    case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityBlastFurnaceBooster" ->
                        mod = patchNaBlastFurnaceBoosterFastPath(cn, st);
                }
            }
            case "Darkhax-Suite-26.4.jar" -> {
                if ("net/darkhax/bookshelf/common/api/data/codecs/stream/StreamCodecs".equals(clsName)) {
                    mod = patchBoundedArrayListDecode(cn, "lambda$list$1", "(Lnet/minecraft/network/codec/StreamCodec;L" + BYTE_BUF + ";)Ljava/util/List;", "readInt", st);
                }
            }
        }

        if (!mod) return null;

        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassStrict(out, jarName + "::" + clsName);
        return out;
    }

    private static boolean isTargetClass(String jarName, String clsName) {
        return switch (jarName) {
            case "Malum-Suite-26.4.jar" -> switch (clsName) {
                case "com/sammy/malum/core/handlers/SoulWardHandler",
                     "com/sammy/malum/core/handlers/SoulDataHandler",
                     "com/sammy/malum/core/handlers/TouchOfDarknessHandler",
                     "com/sammy/malum/common/item/curiosities/curios/sets/weeping/CurioWatcherNecklace",
                     "com/sammy/malum/common/item/curiosities/curios/sets/weeping/CurioHiddenBladeNecklace",
                     "com/sammy/malum/core/handlers/GeasEffectHandler",
                     "com/sammy/malum/common/geas/oath/deliverance/UnmakersDisdainGeas",
                     "com/sammy/malum/common/payloads/waveform/OpenBlockEntityStateUpdatePayload",
                     "com/sammy/malum/common/payloads/waveform/SpiritDiodeVisualUpdatePayload",
                     "team/lodestar/lodestone/handlers/ScreenshakeHandler",
                     "com/sammy/malum/core/handlers/client/MalignantAegisRenderHandler",
                     "com/sammy/malum/core/handlers/client/SoulWardRenderHandler",
                     "team/lodestar/lodestone/systems/sound/CachedBlockEntitySoundInstance",
                     "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity",
                     "com/sammy/malum/client/renderer/block/VoidDepotRenderer" -> true;
                default -> false;
            };
            case "Occultism-Suite-26.4.jar" -> switch (clsName) {
                case "com/klikli_dev/occultism/util/Math3DUtil",
                     "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity",
                     "com/klikli_dev/occultism/network/messages/MessageUpdateStacks",
                     "com/klikli_dev/occultism/network/messages/MessageUpdateLinkedMachines",
                     "com/klikli_dev/modonomicon/book/BookCategory",
                     "com/klikli_dev/modonomicon/networking/SyncResearchDataMessage",
                     "com/klikli_dev/occultism/common/container/storage/StorageControllerContainerBase",
                     "com/klikli_dev/occultism/common/entity/job/FilterableProcessingSpiritJob",
                     "com/klikli_dev/occultism/client/gui/storage/StorageControllerGuiBase" -> true;
                default -> false;
            };
            case "codedefinedgui-jij" -> switch (clsName) {
                case "com/klikli_dev/codedefinedgui/internal/network/MessageHandler$ClientMessageHandler",
                     "com/klikli_dev/codedefinedgui/premade/filter/attribute/AttributeFilterDefinition" -> true;
                default -> false;
            };
            case "ForbiddenArcanus-Suite-26.4.jar" ->
                "com/stal111/forbidden_arcanus/common/block/entity/QuantumInjectorBlockEntity".equals(clsName);
            case "NaturesAura-Suite-26.4.jar" -> switch (clsName) {
                case "de/ellpeck/naturesaura/blocks/tiles/BlockEntityPlacer",
                     "de/ellpeck/naturesaura/blocks/tiles/BlockEntitySpring",
                     "de/ellpeck/naturesaura/packet/ClientPacketHandlers",
                     "vazkii/patchouli/client/handler/MultiblockVisualizationHandler",
                     "de/ellpeck/naturesaura/api/misc/ILevelData",
                     "de/ellpeck/naturesaura/blocks/tiles/BlockEntityBlastFurnaceBooster" -> true;
                default -> false;
            };
            case "Darkhax-Suite-26.4.jar" ->
                "net/darkhax/bookshelf/common/api/data/codecs/stream/StreamCodecs".equals(clsName);
            default -> false;
        };
    }

    // -------------------------------------------------------------------------
    // Strict Verification (CheckClassAdapter + BasicVerifier + Duplicate Members)
    // -------------------------------------------------------------------------

    private static void verifyClassStrict(byte[] bytes, String label) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode chk = new ClassNode(ASM_API);
        cr.accept(new CheckClassAdapter(chk, false), 0);

        if ((chk.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Major > 69 in " + label);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            String k = fn.name + ":" + fn.desc;
            if (!fields.add(k)) throw new IllegalStateException("Duplicate field " + k + " in " + label);
        }
        Set<String> methods = new HashSet<>();
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            String k = mn.name + mn.desc;
            if (!methods.add(k)) throw new IllegalStateException("Duplicate method " + k + " in " + label);
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions != null && mn.instructions.size() > 0) {
                try {
                    analyzer.analyze(chk.name, mn);
                } catch (AnalyzerException e) {
                    throw new IllegalStateException("BasicVerifier failed on " + label + "#" + k + ": " + e.getMessage(), e);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Utility helpers
    // -------------------------------------------------------------------------

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return mn;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n == null ? null : n.getNext();
        while (n != null && n.getOpcode() == -1) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n == null ? null : n.getPrevious();
        while (n != null && n.getOpcode() == -1) n = n.getPrevious();
        return n;
    }

    private static FrameNode fFull(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && (owner == null || owner.equals(mi.owner)) && name.equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static void addCheckSizeHelper(ClassNode cn, String name) {
        if (findMethod(cn, name, "(I)I") != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, "(I)I", null, null);
        InsnList il = m.instructions;
        LabelNode lBad = new LabelNode();
        LabelNode lOk = new LabelNode();
        Object[] loc = new Object[]{Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new LdcInsnNode(MAX_LIST_SIZE));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lOk));
        il.add(lBad);
        il.add(fFull(loc, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Packet collection size out of bounds"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(lOk);
        il.add(fFull(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
    }

    private static void addCapInitHelper(ClassNode cn, String name) {
        if (findMethod(cn, name, "(I)I") != null) return;
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, "(I)I", null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new LdcInsnNode(MAX_INIT_CAP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(m);
    }

    private static boolean patchBoundedArrayListDecode(ClassNode cn, String mName, String mDesc, String readMethod, Stats st) {
        String chk = "oalgo$s50j10$checkSize";
        String cap = "oalgo$s50j10$capInit";
        MethodNode mn = requireMethod(cn, mName, mDesc);
        if (hasCall(mn, cn.name, chk)) return false;

        MethodInsnNode readCall = null;
        MethodInsnNode listInit = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (readCall == null && n instanceof MethodInsnNode mi && readMethod.equals(mi.name) && "()I".equals(mi.desc) && mi.owner.contains("ByteBuf")) {
                readCall = mi;
            }
            if (listInit == null && n instanceof MethodInsnNode mi && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name) && "(I)V".equals(mi.desc)) {
                listInit = mi;
            }
        }
        if (readCall == null || listInit == null) {
            throw new IllegalStateException("Anchor missing in " + cn.name + "." + mName);
        }
        addCheckSizeHelper(cn, chk);
        addCapInitHelper(cn, cap);
        mn.instructions.insert(readCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, chk, "(I)I", false));
        mn.instructions.insertBefore(listInit, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, cap, "(I)I", false));
        st.notes.add(cn.name + "." + mName + ": bounded size (<=65536) & capped ArrayList init (<=256)");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1. Malum-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchMalumSoulWardTick(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$tickFast";
        String mDesc = "(L" + ENTITY_TICK_PRE + ";)V";
        String hDesc = "(L" + LIVING_ENTITY + ";)V";
        MethodNode mn = requireMethod(cn, "entityTick", mDesc);
        if (hasCall(mn, cn.name, helper)) return false;

        if (findMethod(cn, helper, hDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lNoData = new LabelNode();
            LabelNode lCheckAttr = new LabelNode();
            LabelNode lRet = new LabelNode();
            Object[] loc = new Object[]{LIVING_ENTITY};
            String attTypes = "com/sammy/malum/registry/common/MalumAttachmentTypes";
            String attrs = "com/sammy/malum/registry/common/MalumAttributes";
            String swData = "com/sammy/malum/common/data/attachment/SoulWardData";
            InsnList il = h.instructions;

            // if (entity.level().isClientSide()) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            // if (entity.hasData(SOUL_WARD)) { entity.getData(SOUL_WARD).tickData(entity); return; }
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, attTypes, "SOUL_WARD", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "hasData", "(Ljava/util/function/Supplier;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNoData));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, attTypes, "SOUL_WARD", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, swData));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, swData, "tickData", "(L" + LIVING_ENTITY + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // if (!(entity instanceof Player) && (entity.tickCount & 15) != 0) return;
            il.add(lNoData);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCheckAttr));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, LIVING_ENTITY, "tickCount", "I"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            // if (entity.getAttributeValue(SOUL_WARD_CAPACITY) != 0.0) { getData(SOUL_WARD).tickData(entity); }
            il.add(lCheckAttr);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, attrs, "SOUL_WARD_CAPACITY", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getAttributeValue", "(Lnet/minecraft/core/Holder;)D", false));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCMPL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, attTypes, "SOUL_WARD", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "getData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, swData));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, swData, "tickData", "(L" + LIVING_ENTITY + ";)V", false));

            il.add(lRet);
            il.add(fFull(loc, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lDone = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TICK_PRE, "getEntity", "()L" + ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIVING_ENTITY));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING_ENTITY));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false));
        il.add(lDone);
        il.add(fFull(new Object[]{ENTITY_TICK_PRE, ENTITY}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        st.notes.add("SoulWardHandler.entityTick: hasData fast-path + 16-tick stride for non-player mobs (A4-J10)");
        return true;
    }

    private static boolean patchMalumHasDataTickGuard(ClassNode cn, String attachmentField, Stats st) {
        String impl = "oalgo$s50j10$entityTickImpl";
        String mDesc = "(L" + ENTITY_TICK_PRE + ";)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "entityTick", mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "entityTick", mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TICK_PRE, "getEntity", "()L" + ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIVING_ENTITY));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING_ENTITY));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/sammy/malum/registry/common/MalumAttachmentTypes", attachmentField, "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "hasData", "(Ljava/util/function/Supplier;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{ENTITY_TICK_PRE, ENTITY}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add(cn.name + ".entityTick: hasData(" + attachmentField + ") fast-exit (stops eager attachment alloc)");
        return true;
    }

    private static boolean patchMalumGeasTick(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$tickEffects";
        String mDesc = "(L" + ENTITY_TICK_PRE + ";)V";
        String hDesc = "(L" + LIVING_ENTITY + ";L" + ENTITY_TICK_PRE + ";)V";
        MethodNode mn = requireMethod(cn, "entityTick", mDesc);
        if (hasCall(mn, cn.name, helper)) return false;

        if (findMethod(cn, helper, hDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lRet = new LabelNode();
            String geasEff = "com/sammy/malum/core/systems/geas/GeasEffect";
            Object[] locLoop = new Object[]{LIVING_ENTITY, ENTITY_TICK_PRE, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = h.instructions;

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/sammy/malum/registry/common/MalumAttachmentTypes", "GEAS_SOUL_INFO", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "hasData", "(Ljava/util/function/Supplier;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getGeasEffects", "(L" + LIVING_ENTITY + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(lLoop);
            il.add(fFull(locLoop, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, geasEff));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, geasEff, "updateAttributes", "(L" + LIVING_ENTITY + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, geasEff, "update", "(L" + ENTITY_TICK_PRE + ";L" + LIVING_ENTITY + ";)V", false));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lRet);
            il.add(fFull(new Object[]{LIVING_ENTITY, ENTITY_TICK_PRE}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lDone = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY_TICK_PRE, "getEntity", "()L" + ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, LIVING_ENTITY));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING_ENTITY));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false));
        il.add(lDone);
        il.add(fFull(new Object[]{ENTITY_TICK_PRE, ENTITY}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        st.notes.add("GeasEffectHandler.entityTick: hasData(GEAS_SOUL_INFO) fast-exit + zero-alloc indexed loop");
        return true;
    }

    private static boolean patchUnmakersDisdainGeas(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$safeAttrValue";
        String hDesc = "(L" + ATTR_INST + ";)D";
        MethodNode mn = requireMethod(cn, "finalizedMalignantCritEvent",
            "(Lcom/sammy/malum/core/systems/events/MalignantCritEvent$Post;Lnet/minecraft/world/entity/LivingEntity;)V");
        if (hasCall(mn, cn.name, helper)) return false;

        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && ATTR_INST.equals(mi.owner) && "getValue".equals(mi.name) && "()D".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof MethodInsnNode pm && "getAttribute".equals(pm.name)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false));
                    changed = true;
                }
            }
            n = nxt;
        }
        if (!changed) throw new IllegalStateException("Missing getAttribute().getValue() in UnmakersDisdainGeas");

        if (findMethod(cn, helper, hDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lNonNull = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DRETURN));
            il.add(lNonNull);
            il.add(fFull(new Object[]{ATTR_INST}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATTR_INST, "getValue", "()D", false));
            il.add(new InsnNode(Opcodes.DRETURN));
            cn.methods.add(h);
        }
        st.notes.add("UnmakersDisdainGeas.finalizedMalignantCritEvent: null-safe ATTACK_DAMAGE getAttribute().getValue()");
        return true;
    }

    private static boolean patchMalumOpenStatePayload(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$handleImpl";
        String guard = "oalgo$s50j10$canAccess";
        String mDesc = "(L" + PAYLOAD_CTX + ";)V";
        String gDesc = "(L" + PAYLOAD_CTX + ";L" + BLOCK_POS + ";)Z";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "handle", mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        // Guard helper: ctx != null && player != null && !player.isSpectator() && level != null && pos != null && level.isLoaded(pos) && distSqr <= 256.0
        MethodNode g = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, guard, gDesc, null, null);
        InsnList gil = g.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lTrue = new LabelNode();
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        gil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isSpectator", "()Z", false));
        gil.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        gil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        gil.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        gil.add(new InsnNode(Opcodes.I2D));
        gil.add(new LdcInsnNode(0.5D));
        gil.add(new InsnNode(Opcodes.DADD));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
        gil.add(new InsnNode(Opcodes.I2D));
        gil.add(new LdcInsnNode(0.5D));
        gil.add(new InsnNode(Opcodes.DADD));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        gil.add(new InsnNode(Opcodes.I2D));
        gil.add(new LdcInsnNode(0.5D));
        gil.add(new InsnNode(Opcodes.DADD));
        gil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "distanceToSqr", "(DDD)D", false));
        gil.add(new LdcInsnNode(MAX_REACH_SQR));
        gil.add(new InsnNode(Opcodes.DCMPG));
        gil.add(new JumpInsnNode(Opcodes.IFLE, lTrue));
        gil.add(lFalse);
        gil.add(fFull(new Object[]{PAYLOAD_CTX, BLOCK_POS}, new Object[0]));
        gil.add(new InsnNode(Opcodes.ICONST_0));
        gil.add(new InsnNode(Opcodes.IRETURN));
        gil.add(lTrue);
        gil.add(fFull(new Object[]{PAYLOAD_CTX, BLOCK_POS, PLAYER, LEVEL}, new Object[0]));
        gil.add(new InsnNode(Opcodes.ICONST_1));
        gil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(g);

        MethodNode wrap = new MethodNode(origAcc, "handle", mDesc, null, null);
        LabelNode lOk = new LabelNode();
        InsnList wil = wrap.instructions;
        wil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wil.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        wil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, guard, gDesc, false));
        wil.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        wil.add(new InsnNode(Opcodes.RETURN));
        wil.add(lOk);
        wil.add(fFull(new Object[]{cn.name, PAYLOAD_CTX}, new Object[0]));
        wil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, mDesc, false));
        wil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("OpenBlockEntityStateUpdatePayload.handle: C2S !spectator + isLoaded + 16-block reach guard");
        return true;
    }

    private static boolean patchMalumSpiritDiodeVisualPayload(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$handleImpl";
        String mDesc = "(L" + PAYLOAD_CTX + ";)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "handle", mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "handle", mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{cn.name, PAYLOAD_CTX}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("SpiritDiodeVisualUpdatePayload.handle: S2C null + isLoaded guard");
        return true;
    }

    private static boolean patchLodestoneScreenshake(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$computeAnglesImpl";
        String mDesc = "(Lnet/neoforged/neoforge/client/event/ViewportEvent$ComputeCameraAngles;)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "computeAngles", mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "computeAngles", mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "intensity", "F"));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{"net/neoforged/neoforge/client/event/ViewportEvent$ComputeCameraAngles"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("ScreenshakeHandler.computeAngles: fast-return intensity<=0 & null mc.level guard");
        return true;
    }

    private static boolean patchMalumHudNullGuard(ClassNode cn, String mName, Stats st) {
        String impl = "oalgo$s50j10$renderImpl";
        String mDesc = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, mName, mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, mName, mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "Lnet/minecraft/client/gui/Gui;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "Lnet/minecraft/client/gui/Gui;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/gui/Gui", "hud", "Lnet/minecraft/client/gui/Hud;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{"net/minecraft/client/gui/GuiGraphicsExtractor"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add(cn.name + "." + mName + ": null-guard mc/player/level/gui/hud");
        return true;
    }

    private static boolean patchLodestoneSyncWeakMap(ClassNode cn, Stats st) {
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        if (hasCall(clinit, "java/util/Collections", "synchronizedMap")) return false;

        FieldInsnNode put = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && "ACTIVE_SOUNDS".equals(fi.name)) {
                put = fi;
                break;
            }
        }
        if (put == null) throw new IllegalStateException("Missing PUTSTATIC ACTIVE_SOUNDS");
        clinit.instructions.insertBefore(put, new MethodInsnNode(
            Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
        st.notes.add("CachedBlockEntitySoundInstance.<clinit>: wrap ACTIVE_SOUNDS WeakHashMap in Collections.synchronizedMap");
        return true;
    }

    private static boolean patchMalumSpiritAltarStream(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$allAcceleratorsValid";
        MethodNode mn = requireMethod(cn, "serverTick", "(L" + SERVER_LEVEL + ";)V");
        if (hasCall(mn, cn.name, helper)) return false;

        AbstractInsnNode streamCall = null;
        AbstractInsnNode indyCall = null;
        AbstractInsnNode allMatchCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof InvokeDynamicInsnNode && n2 instanceof MethodInsnNode m2
                    && "java/util/stream/Stream".equals(m2.owner) && "allMatch".equals(m2.name)) {
                    streamCall = mi;
                    indyCall = n1;
                    allMatchCall = m2;
                    break;
                }
            }
        }
        if (streamCall == null) throw new IllegalStateException("Missing accelerators.stream().allMatch in SpiritAltarBlockEntity.serverTick");

        mn.instructions.set(streamCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "(Ljava/util/List;)Z", false));
        mn.instructions.remove(indyCall);
        mn.instructions.remove(allMatchCall);

        if (findMethod(cn, helper, "(Ljava/util/List;)Z") == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, "(Ljava/util/List;)Z", null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lTrue = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = h.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(lLoop);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/sammy/malum/common/block/curiosities/spirit_altar/IAltarAccelerator"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/sammy/malum/common/block/curiosities/spirit_altar/IAltarAccelerator", "canAccelerate", "()Z", true));
            LabelNode lNext = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNext);
            il.add(fFull(loc, new Object[0]));
            il.add(new IincInsnNode(1, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lTrue);
            il.add(fFull(loc, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        st.notes.add("SpiritAltarBlockEntity.serverTick: accelerators.stream().allMatch -> zero-alloc indexed loop");
        return true;
    }

    private static boolean patchMalumVoidDepotStream(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$appendDisplayLines";
        String mDesc = "(Lcom/sammy/malum/common/block/curiosities/void_depot/VoidDepotBlockEntity;"
            + "Lcom/sammy/malum/client/renderer/block/VoidDepotRenderer$State;"
            + "FLnet/minecraft/world/phys/Vec3;"
            + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V";
        MethodNode mn = requireMethod(cn, "extractRenderState", mDesc);
        if (hasCall(mn, cn.name, helper)) return false;

        AbstractInsnNode n0 = null, n1 = null, n2 = null, n3 = null, n4 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                AbstractInsnNode a4 = nextReal(a3);
                if (a1 instanceof InvokeDynamicInsnNode
                    && a2 instanceof MethodInsnNode m2 && "map".equals(m2.name)
                    && a3 instanceof MethodInsnNode m3 && "toList".equals(m3.name)
                    && a4 instanceof MethodInsnNode m4 && "addAll".equals(m4.name)) {
                    n0 = mi; n1 = a1; n2 = a2; n3 = a3; n4 = a4;
                    break;
                }
            }
        }
        if (n0 == null) throw new IllegalStateException("Missing textToDisplay.stream().map().toList() in VoidDepotRenderer");

        mn.instructions.set(n0, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, "(Ljava/util/List;Ljava/util/List;)Z", false));
        mn.instructions.remove(n1);
        mn.instructions.remove(n2);
        mn.instructions.remove(n3);
        mn.instructions.remove(n4);

        if (findMethod(cn, helper, "(Ljava/util/List;Ljava/util/List;)Z") == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, "(Ljava/util/List;Ljava/util/List;)Z", null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = h.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lLoop);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COMPONENT, "literal", "(Ljava/lang/String;)L" + MUTABLE_COMPONENT + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fFull(loc, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        st.notes.add("VoidDepotRenderer.extractRenderState: per-frame Stream/toList -> zero-alloc indexed loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Occultism-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchOccMath3DUtilSimpleTrace(ClassNode cn, Stats st) {
        String dList = "(L" + BLOCK_POS + ";L" + DIRECTION + ";I)Ljava/util/List;";
        String dPred = "(L" + BLOCK_POS + ";L" + DIRECTION + ";ILjava/util/function/Predicate;)L" + BLOCK_POS + ";";
        MethodNode mList = requireMethod(cn, "simpleTrace", dList);
        MethodNode mPred = requireMethod(cn, "simpleTrace", dPred);
        if (!hasCall(mList, BLOCK_POS, "betweenClosedStream")) return false;

        // 1) simpleTrace(BlockPos origin, Direction dir, int distance) -> ArrayList<BlockPos>
        mList.instructions.clear();
        mList.tryCatchBlocks.clear();
        if (mList.localVariables != null) mList.localVariables.clear();
        {
            InsnList il = mList.instructions;
            LabelNode lPos = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locPre = new Object[]{BLOCK_POS, DIRECTION, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locLoop = new Object[]{BLOCK_POS, DIRECTION, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // steps
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getStepX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getStepY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getStepZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFGE, lPos));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFGE, lPos));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));

            il.add(lPos);
            il.add(fFull(locPre, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));

            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            il.add(lLoop);
            il.add(fFull(locLoop, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new TypeInsnNode(Opcodes.NEW, BLOCK_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_POS, "<init>", "(III)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fFull(locLoop, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 2) simpleTrace(BlockPos origin, Direction dir, int distance, Predicate<BlockPos> pred) -> zero-List early exit
        mPred.instructions.clear();
        mPred.tryCatchBlocks.clear();
        if (mPred.localVariables != null) mPred.localVariables.clear();
        {
            InsnList il = mPred.instructions;
            LabelNode lPos = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locPre = new Object[]{BLOCK_POS, DIRECTION, Opcodes.INTEGER, "java/util/function/Predicate", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locLoop = new Object[]{BLOCK_POS, DIRECTION, Opcodes.INTEGER, "java/util/function/Predicate", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // steps
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getStepX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getStepY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "getStepZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFGE, lPos));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new InsnNode(Opcodes.INEG));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFGE, lPos));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(lPos);
            il.add(fFull(locPre, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));

            il.add(lLoop);
            il.add(fFull(locLoop, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lDone));
            il.add(new TypeInsnNode(Opcodes.NEW, BLOCK_POS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_POS, "<init>", "(III)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNext);
            il.add(fFull(locLoop, new Object[0]));
            il.add(new IincInsnNode(11, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lDone);
            il.add(fFull(locLoop, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        st.notes.add("Math3DUtil.simpleTrace (both overloads): betweenClosedStream+sort -> direct O(N) walk (A4-J10)");
        return true;
    }

    private static boolean patchOccGoldenBowlLoaded(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$getLoadedState";
        String mDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + PLAYER + ";Lnet/minecraft/world/InteractionHand;Lnet/minecraft/core/Direction;)Z";
        String hDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        MethodNode mn = requireMethod(cn, "activate", mDesc);
        if (hasCall(mn, cn.name, helper)) return false;

        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && LEVEL.equals(mi.owner) && "getBlockState".equals(mi.name)
                && ("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";").equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false));
                replaced++;
            }
            n = nxt;
        }
        if (replaced == 0) throw new IllegalStateException("Missing Level.getBlockState in GoldenSacrificialBowlBlockEntity.activate");

        if (findMethod(cn, helper, hDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lLoaded = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BLOCK_STATE + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lLoaded);
            il.add(fFull(new Object[]{LEVEL, BLOCK_POS}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        st.notes.add("GoldenSacrificialBowlBlockEntity.activate: isLoaded-guarded " + replaced + " getBlockState calls in betweenClosed");
        return true;
    }

    private static boolean patchOccMessageUpdateStacks(ClassNode cn, Stats st) {
        String marker = "oalgo$s50j10$checkSize";
        if (findMethod(cn, marker, "(I)I") != null) return false;

        MethodNode comp = requireMethod(cn, "compress", "(L" + REGISTRY_ACCESS + ";)V");
        MethodNode uncomp = requireMethod(cn, "uncompress", "(L" + REGISTRY_ACCESS + ";)V");
        addCheckSizeHelper(cn, marker);
        addCapInitHelper(cn, "oalgo$s50j10$capInit");

        // Helper: oalgo$s50j10$compressBufSize(int stacksCount) -> clamp(stacksCount * 256, 256, 1048576)
        MethodNode bufCap = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$s50j10$compressBufSize", "(I)I", null, null);
        {
            InsnList il = bufCap.instructions;
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new LdcInsnNode(4096));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(bufCap);
        }

        // Rewrite compress(RegistryAccess) cleanly with try/finally { deflater.end(); } and capped buffer
        comp.instructions.clear();
        comp.tryCatchBlocks.clear();
        if (comp.localVariables != null) comp.localVariables.clear();
        {
            InsnList il = comp.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lLoop1 = new LabelNode();
            LabelNode lAfter1 = new LabelNode();
            LabelNode lLoop2 = new LabelNode();
            LabelNode lAfter2 = new LabelNode();
            comp.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            // Deflater d = new Deflater();
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/zip/Deflater"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/zip/Deflater", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "setLevel", "(I)V", false));

            // RegistryFriendlyByteBuf buf = decorator.apply(new FriendlyByteBuf(Unpooled.buffer(compressBufSize(stacks.size()))));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/network/connection/ConnectionType", "NEOFORGE", "Lnet/neoforged/neoforge/network/connection/ConnectionType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_BUF, "decorator", "(L" + REGISTRY_ACCESS + ";Lnet/neoforged/neoforge/network/connection/ConnectionType;)Ljava/util/function/Function;", false));
            il.add(new TypeInsnNode(Opcodes.NEW, FRIENDLY_BUF));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j10$compressBufSize", "(I)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/netty/buffer/Unpooled", "buffer", "(I)L" + BYTE_BUF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FRIENDLY_BUF, "<init>", "(L" + BYTE_BUF + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, REG_BUF));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeInt", "(I)L" + FRIENDLY_BUF + ";", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            Object[] loc1 = new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Deflater", REG_BUF, Opcodes.INTEGER};
            il.add(lLoop1);
            il.add(fFull(loc1, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfter1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "OPTIONAL_STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/codec/StreamCodec", "encode", "(Ljava/lang/Object;Ljava/lang/Object;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeInt", "(I)L" + FRIENDLY_BUF + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lit/unimi/dsi/fastutil/ints/IntList;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/IntList", "getInt", "(I)I", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeVarInt", "(I)L" + FRIENDLY_BUF + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

            il.add(lAfter1);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Deflater", REG_BUF}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "array", "()[B", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readableBytes", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "setInput", "([BII)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "finish", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/netty/buffer/Unpooled", "buffer", "(I)L" + BYTE_BUF + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "payload", "L" + BYTE_BUF + ";"));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_BYTE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            Object[] loc2 = new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Deflater", REG_BUF, "[B"};
            il.add(lLoop2);
            il.add(fFull(loc2, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "finished", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfter2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "deflate", "([B)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "payload", "L" + BYTE_BUF + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BYTE_BUF, "writeBytes", "([BII)L" + BYTE_BUF + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

            il.add(lAfter2);
            il.add(fFull(loc2, new Object[0]));
            il.add(lTryEnd);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "end", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatch);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Deflater"}, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Deflater", "end", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ATHROW));
        }

        // Rewrite uncompress(RegistryAccess) cleanly with try/finally { inflater.end(); },
        // bounded inflate loop (breaks on n==0 && needsInput/needsDictionary, max 32 MiB),
        // and bounded count (<=65536) + capped ArrayList/IntArrayList init (<=256).
        uncomp.instructions.clear();
        uncomp.tryCatchBlocks.clear();
        if (uncomp.localVariables != null) uncomp.localVariables.clear();
        {
            InsnList il = uncomp.instructions;
            LabelNode lOuterStart = new LabelNode();
            LabelNode lOuterEnd = new LabelNode();
            LabelNode lOuterCatch = new LabelNode();
            LabelNode lInfTryStart = new LabelNode();
            LabelNode lInfTryEnd = new LabelNode();
            LabelNode lInfCatch = new LabelNode();
            LabelNode lInfLoop = new LabelNode();
            LabelNode lInfBreak = new LabelNode();
            LabelNode lCheckTotal = new LabelNode();
            LabelNode lDecLoop = new LabelNode();
            LabelNode lDecSkipCount = new LabelNode();
            LabelNode lDecDone = new LabelNode();

            uncomp.tryCatchBlocks.add(new TryCatchBlockNode(lInfTryStart, lInfTryEnd, lInfCatch, "java/lang/Exception"));
            uncomp.tryCatchBlocks.add(new TryCatchBlockNode(lOuterStart, lOuterEnd, lOuterCatch, null));

            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/zip/Inflater"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/zip/Inflater", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(lOuterStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "payload", "L" + BYTE_BUF + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BYTE_BUF, "array", "()[B", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "setInput", "([B)V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/network/connection/ConnectionType", "NEOFORGE", "Lnet/neoforged/neoforge/network/connection/ConnectionType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_BUF, "decorator", "(L" + REGISTRY_ACCESS + ";Lnet/neoforged/neoforge/network/connection/ConnectionType;)Ljava/util/function/Function;", false));
            il.add(new TypeInsnNode(Opcodes.NEW, FRIENDLY_BUF));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "payload", "L" + BYTE_BUF + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BYTE_BUF, "readableBytes", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new LdcInsnNode(1048576));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/netty/buffer/Unpooled", "buffer", "(I)L" + BYTE_BUF + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FRIENDLY_BUF, "<init>", "(L" + BYTE_BUF + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, REG_BUF));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_BYTE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // totalBytes

            Object[] locInf = new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater", REG_BUF, "[B", Opcodes.INTEGER};
            il.add(lInfLoop);
            il.add(fFull(locInf, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "finished", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lInfBreak));

            il.add(lInfTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "inflate", "([B)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCheckTotal));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "needsInput", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lInfBreak));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "needsDictionary", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lInfBreak));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInfLoop));

            il.add(lCheckTotal);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater", REG_BUF, "[B", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new LdcInsnNode(MAX_UNCOMPRESSED_BYTES));
            LabelNode lWriteOk = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lWriteOk));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode("Compressed stack payload exceeds limit"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(lWriteOk);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater", REG_BUF, "[B", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "writeBytes", "([BII)L" + FRIENDLY_BUF + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lInfTryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lInfLoop));

            il.add(lInfCatch);
            il.add(fFull(locInf, new Object[]{"java/lang/Exception"}));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lInfBreak);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater", REG_BUF}, new Object[0]));

            // int count = checkSize(buf.readInt()); int cap = capInit(count);
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readInt", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, marker, "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j10$capInit", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "stacks", "Ljava/util/List;"));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/ints/IntArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/ints/IntArrayList", "<init>", "(I)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "slots", "Lit/unimi/dsi/fastutil/ints/IntList;"));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            Object[] locDec = new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater", REG_BUF, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            il.add(lDecLoop);
            il.add(fFull(locDec, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDecDone));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "OPTIONAL_STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/codec/StreamCodec", "decode", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readInt", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDecSkipCount));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "setCount", "(I)V", false));
            il.add(lDecSkipCount);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater", REG_BUF, Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ITEM_STACK, Opcodes.INTEGER}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stacks", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lit/unimi/dsi/fastutil/ints/IntList;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_BUF, "readVarInt", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/IntList", "add", "(I)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDecLoop));

            il.add(lDecDone);
            il.add(fFull(locDec, new Object[0]));
            il.add(lOuterEnd);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "end", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lOuterCatch);
            il.add(fFull(new Object[]{cn.name, REGISTRY_ACCESS, "java/util/zip/Inflater"}, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/zip/Inflater", "end", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.ATHROW));
        }

        st.notes.add("MessageUpdateStacks.{compress,uncompress}: close Deflater/Inflater in finally, bound inflate & allocs");
        return true;
    }

    private static boolean patchOccStorageControllerClientGuard(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$findRecipeClientImpl";
        if (findMethod(cn, impl, "()V") != null) return false;

        MethodNode orig = requireMethod(cn, "findRecipeForMatrixClient", "()V");
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "findRecipeForMatrixClient", "()V", null, null);
        LabelNode lClear = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "L" + PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "L" + PLAYER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getServer", "()L" + MC_SERVER + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lClear);
        il.add(fFull(new Object[]{cn.name}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "currentRecipe", "Lnet/minecraft/world/item/crafting/RecipeHolder;"));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("StorageControllerContainerBase.findRecipeForMatrixClient: null-guard level.getServer()");
        return true;
    }

    private static boolean patchOccFilterableJobStream(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$anyIngredientMatches";
        String mDesc = "(L" + ITEM_STACK + ";Ljava/util/List;)Z";
        String hDesc = "(Ljava/util/List;L" + ITEM_STACK + ";)Z";
        MethodNode mn = requireMethod(cn, "matchesPickupItem", mDesc);
        if (hasCall(mn, cn.name, helper)) return false;

        AbstractInsnNode nStream = null, nAload1 = null, nIndy = null, nAny = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                if (a1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                    && a2 instanceof InvokeDynamicInsnNode
                    && a3 instanceof MethodInsnNode m3 && "java/util/stream/Stream".equals(m3.owner) && "anyMatch".equals(m3.name)) {
                    nStream = mi; nAload1 = a1; nIndy = a2; nAny = a3;
                    break;
                }
            }
        }
        if (nStream == null) throw new IllegalStateException("Missing stream().anyMatch() in FilterableProcessingSpiritJob");

        mn.instructions.remove(nStream);
        mn.instructions.remove(nIndy);
        mn.instructions.set(nAny, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false));

        if (findMethod(cn, helper, hDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lFalse = new LabelNode();
            LabelNode lNext = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", ITEM_STACK, Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = h.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(lLoop);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, INGREDIENT));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "test", "(L" + ITEM_STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lNext);
            il.add(fFull(loc, new Object[0]));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lFalse);
            il.add(fFull(loc, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        st.notes.add("FilterableProcessingSpiritJob.matchesPickupItem: stream().anyMatch -> zero-alloc indexed loop");
        return true;
    }

    private static boolean patchOccStorageSearchStream(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$tooltipContains";
        String hDesc = "(Ljava/util/List;Ljava/lang/String;)Z";
        MethodNode mn = requireMethod(cn, "itemMatchesSearch", "(L" + ITEM_STACK + ";)Z");
        if (hasCall(mn, cn.name, helper)) return false;

        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (start == null && n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                start = mi;
            } else if (start != null && n instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner) && "contains".equals(mi.name)) {
                AbstractInsnNode after = nextReal(mi);
                if (after != null && after.getOpcode() == Opcodes.IRETURN) {
                    end = mi;
                    break;
                }
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Missing tooltip stream/contains anchor in StorageControllerGuiBase.itemMatchesSearch");
        }
        AbstractInsnNode cur = start;
        while (cur != null && cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.insertBefore(end, new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.set(end, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false));

        if (findMethod(cn, helper, hDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lNoSpace = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", "java/lang/String", "java/lang/StringBuilder", Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = h.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(lLoop);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNoSpace));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lNoSpace);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPONENT));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COMPONENT, "getString", "()Ljava/lang/String;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            il.add(lDone);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        st.notes.add("StorageControllerGuiBase.itemMatchesSearch: # tooltip Stream+Joiner+2x toLowerCase -> StringBuilder loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2b. Nested JiJ codedefinedgui
    // -------------------------------------------------------------------------

    private static boolean patchCdgClientHandlerGuard(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$handleClientImpl";
        String mDesc = "(Lcom/klikli_dev/codedefinedgui/internal/network/Message;)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "lambda$handleClient$0", mDesc);
        int origAcc = orig.access;
        orig.name = impl;

        MethodNode wrap = new MethodNode(origAcc, "lambda$handleClient$0", mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{"com/klikli_dev/codedefinedgui/internal/network/Message"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("codedefinedgui ClientMessageHandler.lambda$handleClient$0: null-guard mc/player/level");
        return true;
    }

    private static boolean patchCdgAttributeFilterStream(ClassNode cn, Stats st) {
        String helper = "oalgo$s50j10$matchRules";
        String stateCls = "com/klikli_dev/codedefinedgui/premade/filter/attribute/AttributeFilterState";
        String ctxCls = "com/klikli_dev/codedefinedgui/premade/filter/core/FilterMatchContext";
        String ruleCls = "com/klikli_dev/codedefinedgui/premade/filter/attribute/AttributeRule";
        String mDesc = "(L" + ITEM_STACK + ";L" + stateCls + ";L" + ctxCls + ";)Z";
        String hDesc = "(Ljava/util/List;L" + cn.name + ";L" + ITEM_STACK + ";L" + ctxCls + ";I)Z";
        MethodNode mn = requireMethod(cn, "matches", mDesc);
        if (hasCall(mn, cn.name, helper)) return false;

        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name)) {
                AbstractInsnNode a1 = nextReal(mi); // ALOAD 0
                AbstractInsnNode a2 = nextReal(a1); // ALOAD 1
                AbstractInsnNode a3 = nextReal(a2); // ALOAD 3
                AbstractInsnNode a4 = nextReal(a3); // INVOKEDYNAMIC
                AbstractInsnNode a5 = nextReal(a4); // Stream.{anyMatch,allMatch,noneMatch}
                if (a1 instanceof VarInsnNode v1 && v1.var == 0
                    && a2 instanceof VarInsnNode v2 && v2.var == 1
                    && a3 instanceof VarInsnNode v3 && v3.var == 3
                    && a4 instanceof InvokeDynamicInsnNode
                    && a5 instanceof MethodInsnNode m5 && "java/util/stream/Stream".equals(m5.owner)) {
                    int mode = switch (m5.name) {
                        case "anyMatch" -> 0;
                        case "allMatch" -> 1;
                        case "noneMatch" -> 2;
                        default -> -1;
                    };
                    if (mode >= 0) {
                        mn.instructions.remove(mi);
                        mn.instructions.set(a4, new InsnNode(Opcodes.ICONST_0 + mode));
                        MethodInsnNode rep = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hDesc, false);
                        mn.instructions.set(a5, rep);
                        replaced++;
                        nxt = rep.getNext();
                    }
                }
            }
            n = nxt;
        }
        if (replaced != 3) {
            throw new IllegalStateException("Expected 3 stream matches in AttributeFilterDefinition.matches, got " + replaced);
        }

        if (findMethod(cn, helper, hDesc) == null) {
            // mode 0 = anyMatch (return true on first match, else false)
            // mode 1 = allMatch (return false on first non-match, else true)
            // mode 2 = noneMatch (return false on first match, else true)
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, hDesc, null, null);
            LabelNode lLoop = new LabelNode();
            LabelNode lNotAny = new LabelNode();
            LabelNode lNotAll = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lEndTrue = new LabelNode();
            Object[] loc = new Object[]{"java/util/List", cn.name, ITEM_STACK, ctxCls, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] locHit = new Object[]{"java/util/List", cn.name, ITEM_STACK, ctxCls, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
            InsnList il = h.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));

            il.add(lLoop);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ruleCls));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "ruleMatches", "(L" + ruleCls + ";L" + ITEM_STACK + ";L" + ctxCls + ";)Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            // mode == 0 (ANY): if hit -> return true
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNotAny));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            // mode == 1 (ALL): if !hit -> return false
            il.add(lNotAny);
            il.add(fFull(locHit, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNotAll));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            // mode == 2 (NONE): if hit -> return false
            il.add(lNotAll);
            il.add(fFull(locHit, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lNext);
            il.add(fFull(loc, new Object[0]));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            // Loop end: mode != 0 ? true : false
            il.add(lEnd);
            il.add(fFull(loc, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEndTrue));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lEndTrue);
            il.add(fFull(loc, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        st.notes.add("codedefinedgui AttributeFilterDefinition.matches: 3x List.stream -> zero-alloc indexed loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. ForbiddenArcanus-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchFaQuantumInjectorLambdas(ClassNode cn, Stats st) {
        String tryHelper = "oalgo$s50j10$tryAttachJar";
        String predHelper = "oalgo$s50j10$getPoiPred";
        String predField = "oalgo$s50j10$poiPreds";
        String essType = "com/stal111/forbidden_arcanus/common/essence/EssenceType";
        String essStore = "com/stal111/forbidden_arcanus/common/block/entity/EssenceStorageBlockEntity";
        String faHelper = "com/stal111/forbidden_arcanus/OalgoFaSlice04Helper";
        String poiMgr = "net/minecraft/world/entity/ai/village/poi/PoiManager";
        String poiOcc = "net/minecraft/world/entity/ai/village/poi/PoiManager$Occupancy";
        String mDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + cn.name + ";)V";
        String tryDesc = "(L" + SERVER_LEVEL + ";L" + LEVEL + ";L" + BLOCK_POS + ";L" + cn.name + ";L" + essType + ";)V";
        String predDesc = "(L" + essType + ";)Ljava/util/function/Predicate;";

        MethodNode mn = requireMethod(cn, "serverTick", mDesc);
        if (hasCall(mn, cn.name, tryHelper)) return false;

        // Locate OalgoFaSlice04Helper.findLoadedNonEmptyJarPos(...) inside serverTick loop
        MethodInsnNode findCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && faHelper.equals(mi.owner) && "findLoadedNonEmptyJarPos".equals(mi.name)) {
                findCall = mi;
                break;
            }
        }
        if (findCall == null) {
            throw new IllegalStateException("Missing findLoadedNonEmptyJarPos in QuantumInjectorBlockEntity.serverTick");
        }

        // Walk backward to `aload 4; invokevirtual ServerLevel.getPoiManager`, capturing InvokeDynamic #3
        AbstractInsnNode startNode = null;
        InvokeDynamicInsnNode origPredIndy = null;
        for (AbstractInsnNode p = prevReal(findCall); p != null; p = prevReal(p)) {
            if (p instanceof InvokeDynamicInsnNode idy && origPredIndy == null && "test".equals(idy.name)) {
                origPredIndy = idy;
            }
            if (p instanceof MethodInsnNode pm && SERVER_LEVEL.equals(pm.owner) && "getPoiManager".equals(pm.name)) {
                AbstractInsnNode ld = prevReal(pm);
                if (ld instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                    startNode = ld;
                    break;
                }
            }
        }
        // Walk forward from findCall to `invokevirtual Optional.ifPresent`
        AbstractInsnNode endNode = null;
        for (AbstractInsnNode q = nextReal(findCall); q != null; q = nextReal(q)) {
            if (q instanceof MethodInsnNode qm && "java/util/Optional".equals(qm.owner) && "ifPresent".equals(qm.name)) {
                endNode = q;
                break;
            }
        }
        if (startNode == null || endNode == null || origPredIndy == null) {
            throw new IllegalStateException("Missing in-loop lambda anchors in QuantumInjectorBlockEntity.serverTick");
        }
        // Safety check: no FrameNode or jump/catch target inside [startNode..endNode]
        Set<LabelNode> targets = new HashSet<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji) targets.add(ji.label);
            else if (n instanceof TableSwitchInsnNode ts) { targets.add(ts.dflt); targets.addAll(ts.labels); }
            else if (n instanceof LookupSwitchInsnNode ls) { targets.add(ls.dflt); targets.addAll(ls.labels); }
        }
        for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
            targets.add(tc.start); targets.add(tc.end); targets.add(tc.handler);
        }
        for (AbstractInsnNode cur = startNode; cur != endNode; cur = cur.getNext()) {
            if (cur instanceof FrameNode) {
                throw new IllegalStateException("Unexpected FrameNode inside QuantumInjectorBlockEntity lambda span");
            }
            if (cur instanceof LabelNode ln && targets.contains(ln)) {
                throw new IllegalStateException("Unexpected branch target inside QuantumInjectorBlockEntity lambda span");
            }
        }

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, tryHelper, tryDesc, false));
        mn.instructions.insertBefore(startNode, repl);

        AbstractInsnNode cur = startNode;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode)) {
                mn.instructions.remove(cur);
            }
            if (cur == endNode) break;
            cur = nxt;
        }

        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (predField.equals(fn.name)) { hasField = true; break; }
        }
        if (!hasField) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                predField, "[Ljava/util/function/Predicate;", null, null));
        }

        if (findMethod(cn, predHelper, predDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, predHelper, predDesc, null, null);
            LabelNode lHasArr = new LabelNode();
            LabelNode lRet = new LabelNode();
            InsnList il = h.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, predField, "[Ljava/util/function/Predicate;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasArr));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, essType, "values", "()[L" + essType + ";", false));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/util/function/Predicate"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, predField, "[Ljava/util/function/Predicate;"));

            il.add(lHasArr);
            il.add(fFull(new Object[]{essType, "[Ljava/util/function/Predicate;"}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, essType, "ordinal", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InvokeDynamicInsnNode(origPredIndy.name, origPredIndy.desc, origPredIndy.bsm, origPredIndy.bsmArgs));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.AASTORE));

            il.add(lRet);
            il.add(fFull(new Object[]{essType, "[Ljava/util/function/Predicate;", Opcodes.INTEGER, "java/util/function/Predicate"}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        if (findMethod(cn, tryHelper, tryDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, tryHelper, tryDesc, null, null);
            LabelNode lRet = new LabelNode();
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getPoiManager", "()L" + poiMgr + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, predHelper, predDesc, false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, poiOcc, "ANY", "L" + poiOcc + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, faHelper, "findLoadedNonEmptyJarPos",
                "(L" + poiMgr + ";Ljava/util/function/Predicate;L" + BLOCK_POS + ";IL" + poiOcc + ";L" + LEVEL + ";)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, faHelper, "getLoadedNonEmptyJar", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, essStore));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "jarBlockEntity", "L" + essStore + ";"));
            il.add(lRet);
            il.add(fFull(new Object[]{SERVER_LEVEL, LEVEL, BLOCK_POS, cn.name, essType}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        st.notes.add("QuantumInjectorBlockEntity.serverTick: eliminated 3 in-loop capturing lambdas (A4-J10)");
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. NaturesAura-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static void addLoadedStateHelper(ClassNode cn, String helperName, String fallbackBlockField) {
        String hDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        if (findMethod(cn, helperName, hDesc) != null) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, hDesc, null, null);
        LabelNode lLoaded = new LabelNode();
        InsnList il = h.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, fallbackBlockField, "L" + BLOCK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BLOCK_STATE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lLoaded);
        il.add(fFull(new Object[]{LEVEL, BLOCK_POS}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
    }

    private static boolean patchNaPlacerLoaded(ClassNode cn, Stats st) {
        String hAir = "oalgo$s50j10$getLoadedOrAir";
        String hBedrock = "oalgo$s50j10$getLoadedOrBedrock";
        String hDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        MethodNode mn = requireMethod(cn, "tick", "()V");
        if (hasCall(mn, cn.name, hAir)) return false;

        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && LEVEL.equals(mi.owner) && "getBlockState".equals(mi.name)
                && ("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";").equals(mi.desc)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 2) {
            throw new IllegalStateException("Expected 2 getBlockState calls in BlockEntityPlacer.tick, got " + calls.size());
        }
        mn.instructions.set(calls.get(0), new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hAir, hDesc, false));
        mn.instructions.set(calls.get(1), new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hBedrock, hDesc, false));
        addLoadedStateHelper(cn, hAir, "AIR");
        addLoadedStateHelper(cn, hBedrock, "BEDROCK");
        st.notes.add("BlockEntityPlacer.tick: isLoaded-guarded both getBlockState calls in 11x11x11 loop (A4-J10)");
        return true;
    }

    private static boolean patchNaSpringLoaded(ClassNode cn, Stats st) {
        String hBedrock = "oalgo$s50j10$getLoadedOrBedrock";
        String lavaImpl = "oalgo$s50j10$isLavaImpl";
        String hDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        String lavaDesc = "(L" + BLOCK_POS + ";Z)Z";
        MethodNode tick = requireMethod(cn, "tick", "()V");
        if (hasCall(tick, cn.name, hBedrock) && findMethod(cn, lavaImpl, lavaDesc) != null) return false;

        int replaced = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && LEVEL.equals(mi.owner) && "getBlockState".equals(mi.name)
                && ("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";").equals(mi.desc)) {
                tick.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hBedrock, hDesc, false));
                replaced++;
            }
            n = nxt;
        }
        if (replaced == 0) {
            throw new IllegalStateException("Missing Level.getBlockState calls in BlockEntitySpring.tick");
        }
        addLoadedStateHelper(cn, hBedrock, "BEDROCK");

        if (findMethod(cn, lavaImpl, lavaDesc) == null) {
            MethodNode origLava = requireMethod(cn, "isLava", lavaDesc);
            int origAcc = origLava.access;
            origLava.name = lavaImpl;
            origLava.access = (origLava.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

            MethodNode wrap = new MethodNode(origAcc, "isLava", lavaDesc, null, null);
            LabelNode lFalse = new LabelNode();
            InsnList il = wrap.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, lavaImpl, lavaDesc, false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(fFull(new Object[]{cn.name, BLOCK_POS, Opcodes.INTEGER}, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(wrap);
        }
        st.notes.add("BlockEntitySpring.{tick,isLava}: isLoaded-guarded " + replaced + " getBlockState + all getFluidState calls (A4-J10)");
        return true;
    }

    private static boolean patchNaClientPacketGuard(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$handleClientImpl";
        String mDesc = "(Lde/ellpeck/naturesaura/packet/PacketClient;L" + PAYLOAD_CTX + ";)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "handleClient", mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "handleClient", mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{"de/ellpeck/naturesaura/packet/PacketClient", PAYLOAD_CTX}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("ClientPacketHandlers.handleClient: null-guard mc/level/player");
        return true;
    }

    private static boolean patchPatchouliMultiblockGuard(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$renderMultiblockImpl";
        String mDesc = "(L" + LEVEL + ";Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/world/phys/Vec3;)V";
        if (findMethod(cn, impl, mDesc) != null) return false;

        MethodNode orig = requireMethod(cn, "renderMultiblock", mDesc);
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "renderMultiblock", mDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, mDesc, false));
        il.add(lRet);
        il.add(fFull(new Object[]{cn.name, LEVEL, "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector", "net/minecraft/world/phys/Vec3"}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("MultiblockVisualizationHandler.renderMultiblock: null-guard mc/player before pushPose()");
        return true;
    }

    private static boolean patchNaILevelDataGuard(ClassNode cn, Stats st) {
        String mDesc = "(L" + LEVEL + ";)Lde/ellpeck/naturesaura/api/misc/ILevelData;";
        MethodNode mn = requireMethod(cn, "getOverworldData", mDesc);
        // Check idempotency: already checks getServer() for null
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getServer".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof VarInsnNode && n2 instanceof VarInsnNode) {
                    return false; // already patched
                }
            }
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lFallback = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getServer", "()L" + MC_SERVER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LEVEL, "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_SERVER, "getLevel", "(Lnet/minecraft/resources/ResourceKey;)L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getLevelData", mDesc, true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lFallback);
        il.add(fFull(new Object[]{LEVEL}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getLevelData", mDesc, true));
        il.add(new InsnNode(Opcodes.ARETURN));

        st.notes.add("ILevelData.getOverworldData: null-guard level, level.getServer(), and overworld ServerLevel");
        return true;
    }

    private static boolean patchNaBlastFurnaceBoosterFastPath(ClassNode cn, Stats st) {
        String impl = "oalgo$s50j10$tickImpl";
        if (findMethod(cn, impl, "()V") != null) return false;
        if (findMethod(cn, "oalgo$canBoost", "(Lnet/minecraft/world/inventory/ContainerData;)Z") == null) {
            throw new IllegalStateException("Expected oalgo$canBoost on BlockEntityBlastFurnaceBooster");
        }

        MethodNode orig = requireMethod(cn, "tick", "()V");
        int origAcc = orig.access;
        orig.name = impl;
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        MethodNode wrap = new MethodNode(origAcc, "tick", "()V", null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "L" + BLOCK_POS + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "below", "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BLAST_FURNACE_BE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLAST_FURNACE_BE));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/ellpeck/naturesaura/blocks/tiles/BlockEntityFurnaceHeater",
            "getFurnaceData", "(Lnet/minecraft/world/level/block/entity/AbstractFurnaceBlockEntity;)Lnet/minecraft/world/inventory/ContainerData;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canBoost", "(Lnet/minecraft/world/inventory/ContainerData;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, "()V", false));
        il.add(lRet);
        il.add(fFull(new Object[]{cn.name}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        st.notes.add("BlockEntityBlastFurnaceBooster.tick: fast-path oalgo$canBoost before canUseRightNow & RecipeManager.getRecipeFor");
        return true;
    }
}
"""


def resolve_targets(raw_args: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for item in raw_args:
        p = Path(item)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        jars.append(rp)
        elif p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                jars.append(rp)
        else:
            print(f"ERROR: path not found: {item}", file=sys.stderr)
            sys.exit(2)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft S50 JAR-10 (Occult & Nature Magic) bytecode patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if patches are applied (exit 0 ok, 1 pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="Mods directory or target JAR file(s)")
    args = parser.parse_args()

    jars = resolve_targets(args.targets)
    if not jars:
        print("ERROR: no matching target JARs found", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar10_") as td:
        tdir = Path(td)
        src = tdir / "S50Jar10Patcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tdir), str(src)], check=True)
        run_mode = "apply" if args.apply else "check"
        proc = subprocess.run(
            [java, "-Xmx1G", "-cp", f"{tdir}{os.pathsep}{asm_cp}", "S50Jar10Patcher", run_mode, *[str(j) for j in jars]],
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if args.apply and proc.returncode == 0:
            for j in jars:
                verify_zip_integrity(j)
        return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
