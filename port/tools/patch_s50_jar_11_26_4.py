#!/usr/bin/env python3
"""OalgoCraft S50 JAR-11 — Tinkers & Dark Magic Bytecode Bug-Fixer & Java 25 Optimizer.

Deterministic, idempotent OW2 ASM 9 bytecode & asset patcher covering ONLY the
5 exclusive JAR-11 slice JARs (MC 26.4, NeoForge 26.4.0.32-beta, Java 25 LTS):

  1. Tinkers-Suite-26.4.jar
     - tconstruct.mixins.json: compatibilityLevel JAVA_21 -> JAVA_25 (eliminates 17
       class-version 69 > 65 Mixin messages per client & server boot)
     - EmptyClayBucketItem.use: guard unchecked (ServerPlayer) cast before
       CriteriaTriggers.FILLED_BUCKET.trigger (prevents ClassCastException)
     - JEIPlugin.onRuntimeAvailable: guard 2x early ModConfigSpec.ConfigValue.get()
       against IllegalStateException before client config loads
     - JEIPlugin.findFirst: replace 5-stage Collection.stream() pipeline with
       zero-alloc iterator loop
     - VanillaFilteredRecipe.getRecipes: replace nested stream().flatMap().collect()
       pipeline with zero-Stream loop

  2. goety-3.2.3.jar
     - 7x hot chunk-load deadlock/stall guards (Level.getBlockState -> Level.isLoaded):
       RedstoneMonstrosity.tick, HostileRedstoneMonstrosity.tick,
       GraveMonstrosity.tick, AllyTrampler.aiStep, Trampler.aiStep,
       ModRavager.aiStep, HauntedMirrorBlock.entityInside (A4-J11)
     - 3x getAttribute(...) NPE guards:
       MagmaCubeServant.setSize, SlimeServant.setSize (3x), Crone.aiStep (4x)
     - SoulEnergyProvider.appendTooltip: guard early MainConfig.MaxArcaSouls.get()
     - ClientEvents: cache per-frame InteractionHand.values() and
       RippleRenderer$Pass.values()
     - Hot tick/AI/render zero-alloc stream eliminations:
       WardingCharmItem.inventoryTick, Warlock.aiStep, WarlockServant.aiStep,
       Codger.aiStep, VoidShock.tick, SurgingOrb.tick, RedstoneCube.tick,
       TesseractRadialMenuScreen.extractRenderState

  3. hexerei-26.4.jar
     - CrowEntity$LandOnOwnersShoulderGoal & OwlEntity$LandOnOwnersShoulderGoal:
       guard unchecked (ServerPlayer) cast in start() (reusing oalgo$asServerPlayer)
       AND null-guard this.owner in tick() (prevents CCE + NPE)
     - WallDryingRack.getShape: replace per-call Stream.of().reduce(Shapes::join)
       with 16-slot lazy O(1) VoxelShape[] cache
     - ConnectingTable.getShape: cache computed VoxelShape per BlockState in lazy
       thread-safe ConcurrentHashMap + replace Stream.reduce() with zero-alloc loop
     - CandleTile.tick: replace per-tick NonNullList.stream().allMatch() with loop
     - BroomEntity.tick / activate / interact: replace 2x per-tick
       List.stream().filter().toList() with lazy zero-alloc loops + cache BroomSlot.values()
     - PageDrawing.tick: replace per-tick in-loop ArrayList.stream().filter().toList().isEmpty()
       with zero-alloc primitive loop
     - assets/hexerei/models/block/belladonna_plant.json: fix missing texture ref
       hexerei:block/belladonna_plant -> hexerei:block/belladonna_plant_stage3 (A5-J11)

  4. eidolon_repraised-26.4.jar
     - MixinPlugin.onLoad: replace fragile JPMS ClassLoader.getResource check with
       LoadingModList.get().getModFileById("ars_nouveau") + fallback (A3-14)
     - ServerProxy.openCodexGui: guard unchecked (ServerPlayer) cast
     - EidolonOverlays$EidolonHearts.render: eliminate per-frame new java.util.Random()
       by reusing a single render-thread Random instance before setSeed(...)
     - EntityUtil.moveTowardsTarget: replace per-tick homing projectile
       List.stream().min(Comparator.comparingDouble(...)).get() with zero-alloc min loop
     - PurityIncense.tickEffect: replace per-tick activeEffects.stream()...toList().forEach()
       with lazy zero-alloc loop (0 allocs when no harmful effects)
     - Events.onDeath: replace Goblet List.stream().min(...).get() with zero-alloc loop
     - assets/eidolon_repraised/lang/en_us.json: add missing item.eidolon_repraised.illwood_sign
       and item.eidolon_repraised.polished_sign lang keys (A5-J11)

  5. macabre-26.4.jar
     - MCreator findEntityInWorldRange procedures: replace O(N log N)
       stream().sorted(Comparator.comparingDouble(...)).findFirst().orElse(null)
       with O(N) zero-alloc linear min scan
     - MCreator entity-tick / ability procedures: replace ALL
       List.stream().sorted(Comparator.comparingDouble(e -> e.distanceToSqr(vec))).toList()
       sites with zero-alloc fast path (size <= 1) and single-distance-eval insertion sort
     - MCreator procedures constant Identifier.parse("ns:path") hoisting (A4-J11):
       cache constant Identifier instances in lazy static fields (0 String parsing/allocs per tick)
     - BaalWhirlpoolOnEntityTickUpdateProcedure: guard unguarded getBlockState calls
       with hasChunk/isLoaded checks (A4-J11)
     - assets/macabre/models/displaysettings/bronchibreathing.item.json: fix missing
       particle texture item/bronchibreathing -> macabre:block/bronchibreathing (A5-J11)
     - assets/macabre/lang/en_us.json: add 58 missing entity.macabre.* lang keys (A5-J11)

Safety invariants:
- Strictly uses ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES).
- Explicit StackMapTable FrameNodes on every new/rewritten method.
- Every modified class passes CheckClassAdapter + BasicVerifier before acceptance.
- Preserves ZIP_STORED for META-INF/jarjar/*.jar & directories; strips JAR signatures.
- Atomic temp-file write + strict idempotent --check / --apply.

Usage:
  python port/tools/patch_s50_jar_11_26_4.py --check <jar_or_dir>... [--asm-dir <dir>]
  python port/tools/patch_s50_jar_11_26_4.py --apply <jar_or_dir>... [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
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
    "Tinkers-Suite-26.4.jar",
    "goety-3.2.3.jar",
    "hexerei-26.4.jar",
    "eidolon_repraised-26.4.jar",
    "macabre-26.4.jar",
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

public final class S50Jar11Patcher {
    static final class Stats {
        int classesPatched;
        int assetsPatched;
        int macabreFindNearest;
        int macabreSortVec;
        int macabreIdHoisted;
        List<String> notes = new ArrayList<>();
    }

    private static final String[][] MACABRE_MISSING_ENTITY_LANG = {
        {"entity.macabre.baal_attack", "Baal Attack"},
        {"entity.macabre.baal_eye", "Baal Eye"},
        {"entity.macabre.baal_eye_2", "Baal Eye"},
        {"entity.macabre.baal_whirlpool_proj", "Baal Whirlpool"},
        {"entity.macabre.blaster_proj", "Blaster Bolt"},
        {"entity.macabre.blood_blast", "Blood Blast"},
        {"entity.macabre.blood_bottle_proj", "Blood Bottle"},
        {"entity.macabre.bloodslash_proj", "Blood Slash"},
        {"entity.macabre.bone_proj", "Bone Shard"},
        {"entity.macabre.bone_wave", "Bone Wave"},
        {"entity.macabre.bonewhirl", "Bonewhirl"},
        {"entity.macabre.brain_proj", "Brain Projectile"},
        {"entity.macabre.bubble_proj", "Bubble"},
        {"entity.macabre.chainsword_proj", "Chainsword Slash"},
        {"entity.macabre.chainsword_proj_massive", "Massive Chainsword Slash"},
        {"entity.macabre.dagger_inv_proj", "Spectral Dagger"},
        {"entity.macabre.dagger_proj", "Thrown Dagger"},
        {"entity.macabre.deleted_mod_element", "Macabre Entity"},
        {"entity.macabre.essence_proj", "Essence Bolt"},
        {"entity.macabre.everlurking_eye_projectile", "Everlurking Eye"},
        {"entity.macabre.fire_wave", "Fire Wave"},
        {"entity.macabre.gargamaw_proj", "Gargamaw Projectile"},
        {"entity.macabre.gomoria_hand_proj", "Gomoria Hand"},
        {"entity.macabre.gorepump_proj", "Gorepump Shot"},
        {"entity.macabre.grossbow_proj", "Grossbow Bolt"},
        {"entity.macabre.grossbow_proj_massive", "Massive Grossbow Bolt"},
        {"entity.macabre.gumbombminiproj", "Mini Gum Bomb"},
        {"entity.macabre.gumbombproj", "Gum Bomb"},
        {"entity.macabre.gut_whip_proj", "Gut Whip"},
        {"entity.macabre.guts", "Guts"},
        {"entity.macabre.guts_proj", "Guts"},
        {"entity.macabre.heart_proj", "Heart Projectile"},
        {"entity.macabre.hollowman_wave_projectile", "Hollowman Wave"},
        {"entity.macabre.infest_proj", "Infestation Spore"},
        {"entity.macabre.kidneys_proj", "Kidneys Projectile"},
        {"entity.macabre.liver_proj", "Liver Projectile"},
        {"entity.macabre.lungs_proj", "Lungs Projectile"},
        {"entity.macabre.morphegor_bubble", "Morphegor Bubble"},
        {"entity.macabre.morphegor_vomit", "Morphegor Vomit"},
        {"entity.macabre.pierce_projectile", "Piercing Spike"},
        {"entity.macabre.projectile_observer", "Observer Bolt"},
        {"entity.macabre.projectile_spewer", "Spewer Glob"},
        {"entity.macabre.putrid_proj", "Putrid Bolt"},
        {"entity.macabre.range_attack_wave_projectile", "Shockwave"},
        {"entity.macabre.skin_transfer_projectile", "Skin Transfer"},
        {"entity.macabre.smite_proj", "Smite"},
        {"entity.macabre.spear_projectile", "Thrown Spear"},
        {"entity.macabre.spitter_projectile", "Spitter Acid"},
        {"entity.macabre.stomach_proj", "Stomach Projectile"},
        {"entity.macabre.valamon_bone_wave", "Valamon Bone Wave"},
        {"entity.macabre.valamon_eye", "Valamon Eye"},
        {"entity.macabre.valamon_eye_2", "Valamon Eye"},
        {"entity.macabre.valamon_grab", "Valamon Grasp"},
        {"entity.macabre.valamon_guts", "Valamon Guts"},
        {"entity.macabre.valamon_wave", "Valamon Wave"},
        {"entity.macabre.wave_1", "Blood Wave"},
        {"entity.macabre.wave_projectile", "Shockwave"},
        {"entity.macabre.whrilpool_proj", "Whirlpool"}
    };

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: S50Jar11Patcher <check|apply> <jar1> [jar2 ...]");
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
            System.out.printf("S50_JAR11 JAR=%s mode=%s changed=%s classes=%d assets=%d macFind=%d macSort=%d macId=%d%n",
                jar.getFileName(), args[0], changed, st.classesPatched, st.assetsPatched,
                st.macabreFindNearest, st.macabreSortVec, st.macabreIdHoisted);
            for (String note : st.notes) {
                System.out.println("  + " + note);
            }
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean isSigEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static String appendLangKeys(String jsonText, String[][] pairs, int[] addedCount) {
        List<String[]> missing = new ArrayList<>();
        for (String[] kv : pairs) {
            if (!jsonText.contains("\"" + kv[0] + "\"")) {
                missing.add(kv);
            }
        }
        if (missing.isEmpty()) return null;
        int closeIdx = jsonText.lastIndexOf('}');
        if (closeIdx < 0) return null;
        int prev = closeIdx - 1;
        while (prev >= 0 && Character.isWhitespace(jsonText.charAt(prev))) prev--;
        boolean needsComma = prev >= 0 && jsonText.charAt(prev) != '{' && jsonText.charAt(prev) != ',';
        StringBuilder sb = new StringBuilder(jsonText.length() + missing.size() * 48);
        sb.append(jsonText, 0, prev + 1);
        for (int i = 0; i < missing.size(); i++) {
            if (i > 0 || needsComma) sb.append(',');
            sb.append("\n  \"").append(missing.get(i)[0]).append("\": \"").append(missing.get(i)[1]).append("\"");
        }
        sb.append("\n}\n");
        addedCount[0] = missing.size();
        return sb.toString();
    }

    private static boolean processJar(Path jarPath, boolean apply, Stats st) throws Exception {
        String jname = jarPath.getFileName().toString();
        byte[] orig = Files.readAllBytes(jarPath);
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

        boolean changed = false;
        Map<String, byte[]> replacements = new HashMap<>();

        // Non-class JSON / asset / lang fixes
        if ("Tinkers-Suite-26.4.jar".equals(jname)) {
            byte[] mj = entryData.get("tconstruct.mixins.json");
            if (mj != null) {
                String txt = new String(mj, StandardCharsets.UTF_8);
                if (txt.contains("\"JAVA_21\"")) {
                    replacements.put("tconstruct.mixins.json", txt.replace("\"JAVA_21\"", "\"JAVA_25\"").getBytes(StandardCharsets.UTF_8));
                    changed = true;
                    st.assetsPatched++;
                    st.notes.add("tconstruct.mixins.json: compatibilityLevel JAVA_21 -> JAVA_25");
                }
            }
        } else if ("hexerei-26.4.jar".equals(jname)) {
            String path = "assets/hexerei/models/block/belladonna_plant.json";
            byte[] raw = entryData.get(path);
            if (raw != null) {
                String txt = new String(raw, StandardCharsets.UTF_8);
                if (txt.contains("\"hexerei:block/belladonna_plant\"")) {
                    replacements.put(path, txt.replace("\"hexerei:block/belladonna_plant\"", "\"hexerei:block/belladonna_plant_stage3\"").getBytes(StandardCharsets.UTF_8));
                    changed = true;
                    st.assetsPatched++;
                    st.notes.add("belladonna_plant.json: fixed missing texture -> belladonna_plant_stage3 (A5-J11)");
                }
            }
        } else if ("eidolon_repraised-26.4.jar".equals(jname)) {
            String path = "assets/eidolon_repraised/lang/en_us.json";
            byte[] raw = entryData.get(path);
            if (raw != null) {
                String txt = new String(raw, StandardCharsets.UTF_8);
                int[] added = new int[1];
                String upd = appendLangKeys(txt, new String[][]{
                    {"item.eidolon_repraised.illwood_sign", "Illwood Sign"},
                    {"item.eidolon_repraised.polished_sign", "Polished Wood Sign"}
                }, added);
                if (upd != null) {
                    replacements.put(path, upd.getBytes(StandardCharsets.UTF_8));
                    changed = true;
                    st.assetsPatched++;
                    st.notes.add("eidolon_repraised en_us.json: added " + added[0] + " missing sign item keys (A5-J11)");
                }
            }
        } else if ("macabre-26.4.jar".equals(jname)) {
            String mpath = "assets/macabre/models/displaysettings/bronchibreathing.item.json";
            byte[] mraw = entryData.get(mpath);
            if (mraw != null) {
                String txt = new String(mraw, StandardCharsets.UTF_8);
                if (txt.contains("\"item/bronchibreathing\"")) {
                    replacements.put(mpath, txt.replace("\"item/bronchibreathing\"", "\"macabre:block/bronchibreathing\"").getBytes(StandardCharsets.UTF_8));
                    changed = true;
                    st.assetsPatched++;
                    st.notes.add("bronchibreathing.item.json: fixed missing texture -> macabre:block/bronchibreathing (A5-J11)");
                }
            }
            String lpath = "assets/macabre/lang/en_us.json";
            byte[] lraw = entryData.get(lpath);
            if (lraw != null) {
                String txt = new String(lraw, StandardCharsets.UTF_8);
                int[] added = new int[1];
                String upd = appendLangKeys(txt, MACABRE_MISSING_ENTITY_LANG, added);
                if (upd != null) {
                    replacements.put(lpath, upd.getBytes(StandardCharsets.UTF_8));
                    changed = true;
                    st.assetsPatched++;
                    st.notes.add("macabre en_us.json: added " + added[0] + " missing entity.macabre.* keys (A5-J11)");
                }
            }
        }

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
            byte[] raw = entryData.get(name);
            byte[] out = transformClass(jname, name.substring(0, name.length() - 6), raw, st);
            if (out != null) {
                replacements.put(name, out);
                changed = true;
                st.classesPatched++;
            }
        }

        if (!changed || !apply) {
            return changed;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50tmp");
        try {
            try (ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(6);
                for (ZipEntry ze : entries) {
                    String name = ze.getName();
                    if (isSigEntry(name)) continue;
                    byte[] data = replacements.getOrDefault(name, entryData.get(name));
                    ZipEntry outZe = new ZipEntry(name);
                    if (ze.getTime() >= 0) outZe.setTime(ze.getTime());
                    String low = name.toLowerCase(Locale.ROOT);
                    boolean mustStore = ze.isDirectory()
                        || ze.getMethod() == ZipEntry.STORED
                        || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"));
                    if (mustStore) {
                        outZe.setMethod(ZipEntry.STORED);
                        outZe.setSize(data.length);
                        outZe.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        outZe.setCrc(crc.getValue());
                    } else {
                        outZe.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(outZe);
                    if (!ze.isDirectory() && data.length > 0) {
                        zos.write(data);
                    }
                    zos.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(tmp);
        }
        return true;
    }

    private static byte[] transformClass(String jarName, String clsName, byte[] raw, Stats st) throws Exception {
        if (!shouldInspect(jarName, clsName)) return null;

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean emitFrames = (cn.version & 0xFFFF) >= Opcodes.V1_6;
        boolean mod = false;

        if ("Tinkers-Suite-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "knightminer/ceramics/items/EmptyClayBucketItem":
                    mod |= patchCeramicsEmptyClayBucket(cn, emitFrames, st);
                    break;
                case "slimeknights/tconstruct/plugin/jei/JEIPlugin":
                    mod |= patchTConJeiPluginConfig(cn, emitFrames, st);
                    mod |= patchTConJeiFindFirst(cn, emitFrames, st);
                    break;
                case "slimeknights/tconstruct/library/recipe/display/VanillaFilteredRecipe":
                    mod |= patchTConVanillaFilteredRecipe(cn, emitFrames, st);
                    break;
            }
        } else if ("goety-3.2.3.jar".equals(jarName)) {
            switch (clsName) {
                case "com/Polarice3/Goety/common/entities/ally/golem/RedstoneMonstrosity":
                case "com/Polarice3/Goety/common/entities/hostile/illagers/HostileRedstoneMonstrosity":
                case "com/Polarice3/Goety/common/entities/ally/undead/GraveMonstrosity":
                    mod |= guardLevelGetBlockStateLoaded(cn, "tick", "()V", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/ally/illager/raider/AllyTrampler":
                case "com/Polarice3/Goety/common/entities/hostile/illagers/Trampler":
                case "com/Polarice3/Goety/common/entities/ally/illager/raider/ModRavager":
                    mod |= guardLevelGetBlockStateLoaded(cn, "aiStep", "()V", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/blocks/HauntedMirrorBlock":
                    mod |= guardLevelGetBlockStateLoaded(cn, "entityInside",
                        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/InsideBlockEffectApplier;Z)V",
                        emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/ally/MagmaCubeServant":
                case "com/Polarice3/Goety/common/entities/ally/SlimeServant":
                    mod |= guardAttrSetBaseValue(cn, "setSize", "(IZ)V", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/hostile/cultists/Crone":
                    mod |= guardCroneAttrModifiers(cn, emitFrames, st);
                    break;
                case "com/Polarice3/Goety/compat/jade/SoulEnergyProvider":
                    mod |= patchGoetyJadeConfigGuard(cn, emitFrames, st);
                    break;
                case "com/Polarice3/Goety/client/events/ClientEvents":
                    mod |= patchGoetyClientEventsEnums(cn, emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/items/curios/WardingCharmItem":
                    mod |= patchGoetyWardingCharm(cn, emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/hostile/cultists/Warlock":
                case "com/Polarice3/Goety/common/entities/ally/illager/cultist/WarlockServant":
                case "com/Polarice3/Goety/common/entities/hostile/cultists/Codger":
                    mod |= patchGoetyHarmfulEffectAnyMatch(cn, emitFrames, st);
                    break;
                case "com/Polarice3/Goety/common/entities/projectiles/VoidShock":
                case "com/Polarice3/Goety/common/entities/projectiles/SurgingOrb":
                case "com/Polarice3/Goety/common/entities/ally/golem/RedstoneCube":
                    mod |= patchGoetyListStreamFindFirst(cn, "tick", "()V", emitFrames, st);
                    break;
                case "com/Polarice3/Goety/client/gui/screen/inventory/TesseractRadialMenuScreen":
                    mod |= patchGoetyTesseractRadial(cn, emitFrames, st);
                    break;
            }
        } else if ("hexerei-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity$LandOnOwnersShoulderGoal":
                case "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity$LandOnOwnersShoulderGoal":
                    mod |= patchHexereiShoulderGoalStartAndTick(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/block/custom/WallDryingRack":
                    mod |= patchHexereiWallDryingRackShape(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/block/custom/ConnectingTable":
                    mod |= patchHexereiConnectingTableShape(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/tileentity/CandleTile":
                    mod |= patchHexereiCandleTileTick(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity":
                    mod |= patchHexereiBroomEntity(cn, emitFrames, st);
                    break;
                case "net/joefoxe/hexerei/data/books/PageDrawing":
                    mod |= patchHexereiPageDrawingTick(cn, emitFrames, st);
                    break;
            }
        } else if ("eidolon_repraised-26.4.jar".equals(jarName)) {
            switch (clsName) {
                case "alexthw/eidolon_repraised/mixin/MixinPlugin":
                    mod |= patchEidolonMixinPlugin(cn, emitFrames, st);
                    break;
                case "alexthw/eidolon_repraised/proxy/ServerProxy":
                    mod |= patchEidolonServerProxy(cn, emitFrames, st);
                    break;
                case "alexthw/eidolon_repraised/client/EidolonOverlays$EidolonHearts":
                    mod |= patchEidolonHeartsRandom(cn, emitFrames, st);
                    break;
                case "alexthw/eidolon_repraised/util/EntityUtil":
                    mod |= patchEidolonEntityUtilNearest(cn, emitFrames, st);
                    break;
                case "alexthw/eidolon_repraised/common/incense/PurityIncense":
                    mod |= patchEidolonPurityIncense(cn, emitFrames, st);
                    break;
                case "alexthw/eidolon_repraised/event/Events":
                    mod |= patchEidolonEventsOnDeath(cn, emitFrames, st);
                    break;
            }
        } else if ("macabre-26.4.jar".equals(jarName)) {
            if (clsName.startsWith("com/curseforge/macabre/procedures/")) {
                mod |= patchMacabreFindEntityInWorldRange(cn, emitFrames, st);
                mod |= patchMacabreSortByDistToVec(cn, emitFrames, st);
                mod |= patchMacabreHoistConstantIdentifiers(cn, emitFrames, st);
                if ("com/curseforge/macabre/procedures/BaalWhirlpoolOnEntityTickUpdateProcedure".equals(clsName)) {
                    mod |= patchMacabreBaalWhirlpoolLoaded(cn, emitFrames, st);
                }
            }
        }

        if (!mod) return null;

        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(clsName, out);
        return out;
    }

    private static boolean shouldInspect(String jarName, String clsName) {
        if ("macabre-26.4.jar".equals(jarName)) {
            return clsName.startsWith("com/curseforge/macabre/procedures/");
        }
        return switch (clsName) {
            case "knightminer/ceramics/items/EmptyClayBucketItem",
                 "slimeknights/tconstruct/plugin/jei/JEIPlugin",
                 "slimeknights/tconstruct/library/recipe/display/VanillaFilteredRecipe",
                 "com/Polarice3/Goety/common/entities/ally/golem/RedstoneMonstrosity",
                 "com/Polarice3/Goety/common/entities/hostile/illagers/HostileRedstoneMonstrosity",
                 "com/Polarice3/Goety/common/entities/ally/undead/GraveMonstrosity",
                 "com/Polarice3/Goety/common/entities/ally/illager/raider/AllyTrampler",
                 "com/Polarice3/Goety/common/entities/hostile/illagers/Trampler",
                 "com/Polarice3/Goety/common/entities/ally/illager/raider/ModRavager",
                 "com/Polarice3/Goety/common/blocks/HauntedMirrorBlock",
                 "com/Polarice3/Goety/common/entities/ally/MagmaCubeServant",
                 "com/Polarice3/Goety/common/entities/ally/SlimeServant",
                 "com/Polarice3/Goety/common/entities/hostile/cultists/Crone",
                 "com/Polarice3/Goety/compat/jade/SoulEnergyProvider",
                 "com/Polarice3/Goety/client/events/ClientEvents",
                 "com/Polarice3/Goety/common/items/curios/WardingCharmItem",
                 "com/Polarice3/Goety/common/entities/hostile/cultists/Warlock",
                 "com/Polarice3/Goety/common/entities/ally/illager/cultist/WarlockServant",
                 "com/Polarice3/Goety/common/entities/hostile/cultists/Codger",
                 "com/Polarice3/Goety/common/entities/projectiles/VoidShock",
                 "com/Polarice3/Goety/common/entities/projectiles/SurgingOrb",
                 "com/Polarice3/Goety/common/entities/ally/golem/RedstoneCube",
                 "com/Polarice3/Goety/client/gui/screen/inventory/TesseractRadialMenuScreen",
                 "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity$LandOnOwnersShoulderGoal",
                 "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity$LandOnOwnersShoulderGoal",
                 "net/joefoxe/hexerei/block/custom/WallDryingRack",
                 "net/joefoxe/hexerei/block/custom/ConnectingTable",
                 "net/joefoxe/hexerei/tileentity/CandleTile",
                 "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity",
                 "net/joefoxe/hexerei/data/books/PageDrawing",
                 "alexthw/eidolon_repraised/mixin/MixinPlugin",
                 "alexthw/eidolon_repraised/proxy/ServerProxy",
                 "alexthw/eidolon_repraised/client/EidolonOverlays$EidolonHearts",
                 "alexthw/eidolon_repraised/util/EntityUtil",
                 "alexthw/eidolon_repraised/common/incense/PurityIncense",
                 "alexthw/eidolon_repraised/event/Events" -> true;
            default -> false;
        };
    }

    private static void verifyClassBytes(String clsName, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + clsName + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!seenMethods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + clsName + ": " + mn.name + mn.desc);
            }
            if (mn.instructions != null && mn.instructions.size() > 0) {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                try {
                    analyzer.analyze(cn.name, mn);
                } catch (AnalyzerException ae) {
                    throw new IllegalStateException("BasicVerifier failed on " + clsName + "." + mn.name + mn.desc + ": " + ae.getMessage(), ae);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Shared ASM Helpers
    // -------------------------------------------------------------------------

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    // -------------------------------------------------------------------------
    // 1. Tinkers-Suite-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchCeramicsEmptyClayBucket(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "use",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        if (mn == null || hasMethod(cn, "oalgo$triggerFilledBucket")) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/advancements/triggers/FilledBucketTrigger".equals(mi.owner)
                && "trigger".equals(mi.name)
                && "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/item/ItemStack;)V".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                if (p2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                    mn.instructions.remove(ti);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$triggerFilledBucket",
                        "(Lnet/minecraft/advancements/triggers/FilledBucketTrigger;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V", false));
                    changed = true;
                    break;
                }
            }
            n = nxt;
        }
        if (!changed) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$triggerFilledBucket",
            "(Lnet/minecraft/advancements/triggers/FilledBucketTrigger;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V",
            null, null);
        LabelNode lRet = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/advancements/triggers/FilledBucketTrigger",
            "trigger", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/item/ItemStack;)V", false));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 3;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add("EmptyClayBucketItem.use: guarded ServerPlayer cast before FILLED_BUCKET.trigger");
        return true;
    }

    private static boolean patchTConJeiPluginConfig(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "onRuntimeAvailable", "(Lmezz/jei/api/runtime/IJeiRuntime;)V");
        if (mn == null || hasMethod(cn, "oalgo$safeConfigString")) return false;
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                && "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue".equals(mi.owner)
                && "get".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/lang/String".equals(ti.desc)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeConfigString",
                        "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                    count++;
                }
            }
            n = nxt;
        }
        if (count == 0) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeConfigString",
            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", null, null);
        LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/IllegalStateException"));
        h.instructions.add(lStart);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
            "get", "()Ljava/lang/Object;", false));
        h.instructions.add(lEnd);
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lCatch);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new LdcInsnNode(""));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 1;
        h.maxLocals = 1;
        cn.methods.add(h);
        st.notes.add("JEIPlugin.onRuntimeAvailable: guarded " + count + "x ConfigValue.get() against early-load ISE");
        return true;
    }

    private static boolean patchTConJeiFindFirst(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "findFirst",
            "(Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/lang/Object;");
        if (mn == null || hasMethod(cn, "oalgo$findFirst")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findFirst",
            "(Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findFirst",
            "(Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/lang/Object;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType",
            "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"net/minecraft/world/item/crafting/RecipeMap", "net/minecraft/world/item/crafting/RecipeType", "java/lang/Class", "java/util/Iterator"},
            0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value",
            "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "cast", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 5;
        cn.methods.add(h);
        st.notes.add("JEIPlugin.findFirst: 5-stage Stream pipeline -> zero-alloc iterator loop");
        return true;
    }

    private static boolean patchTConVanillaFilteredRecipe(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "getRecipes",
            "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/util/List;");
        if (mn == null || hasMethod(cn, "oalgo$collectFiltered")) return false;
        boolean isItf = (cn.access & Opcodes.ACC_INTERFACE) != 0;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectFiltered",
            "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/util/List;",
            isItf));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$collectFiltered",
            "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/item/crafting/RecipeMap;Lnet/minecraft/world/item/crafting/RecipeType;Ljava/lang/Class;)Ljava/util/List;",
            null, null);
        LabelNode lOuter = new LabelNode(), lInner = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
        Object[] outerLocals = {
            "net/minecraft/core/RegistryAccess", "net/minecraft/world/item/crafting/RecipeMap",
            "net/minecraft/world/item/crafting/RecipeType", "java/lang/Class",
            "java/util/ArrayList", "java/util/Iterator"
        };
        Object[] innerLocals = {
            "net/minecraft/core/RegistryAccess", "net/minecraft/world/item/crafting/RecipeMap",
            "net/minecraft/world/item/crafting/RecipeType", "java/lang/Class",
            "java/util/ArrayList", "java/util/Iterator",
            "net/minecraft/world/item/crafting/Recipe", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType",
            "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        h.instructions.add(lOuter);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value",
            "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, cn.name));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lOuter));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, cn.name));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, cn.name, "getFilteredRecipes",
            "(Lnet/minecraft/core/RegistryAccess;)Ljava/util/List;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 8));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));
        h.instructions.add(lInner);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuter));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "cast", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[]{}));
        h.instructions.add(new IincInsnNode(8, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInner));
        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 3;
        h.maxLocals = 11;
        cn.methods.add(h);
        st.notes.add("VanillaFilteredRecipe.getRecipes: nested stream().flatMap().collect() -> zero-Stream loop");
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. goety-3.2.3.jar
    // -------------------------------------------------------------------------

    private static boolean guardLevelGetBlockStateLoaded(ClassNode cn, String methodName, String methodDesc, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null || hasMethod(cn, "oalgo$getBlockStateIfLoaded")) return false;
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/world/level/Level".equals(mi.owner)
                && "getBlockState".equals(mi.name)
                && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBlockStateIfLoaded",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                replaced++;
            }
            n = nxt;
        }
        if (replaced == 0) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getBlockStateIfLoaded",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;",
            null, null);
        LabelNode lLoaded = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded",
            "(Lnet/minecraft/core/BlockPos;)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR",
            "Lnet/minecraft/world/level/block/Block;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState",
            "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lLoaded);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);
        st.notes.add(cn.name + "." + methodName + ": guarded " + replaced + "x getBlockState with Level.isLoaded()");
        return true;
    }

    private static boolean guardAttrSetBaseValue(ClassNode cn, String methodName, String methodDesc, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null || hasMethod(cn, "oalgo$setBaseValue")) return false;
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(mi.owner)
                && "setBaseValue".equals(mi.name) && "(D)V".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$setBaseValue",
                    "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V", false));
                replaced++;
            }
            n = nxt;
        }
        if (replaced == 0) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$setBaseValue", "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V", null, null);
        LabelNode lRet = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
            "setBaseValue", "(D)V", false));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 3;
        h.maxLocals = 3;
        cn.methods.add(h);
        st.notes.add(cn.name + "." + methodName + ": null-guarded " + replaced + "x AttributeInstance.setBaseValue");
        return true;
    }

    private static boolean guardCroneAttrModifiers(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "aiStep", "()V");
        if (mn == null || hasMethod(cn, "oalgo$removeModifier")) return false;
        int remCnt = 0, addCnt = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(mi.owner)) {
                if ("removeModifier".equals(mi.name) && "(Lnet/minecraft/resources/Identifier;)Z".equals(mi.desc)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeModifier",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/resources/Identifier;)Z", false));
                    remCnt++;
                } else if ("addTransientModifier".equals(mi.name) && "(Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V".equals(mi.desc)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$addTransientModifier",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V", false));
                    addCnt++;
                }
            }
            n = nxt;
        }
        if (remCnt == 0 && addCnt == 0) return false;
        if (remCnt > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$removeModifier",
                "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/resources/Identifier;)Z", null, null);
            LabelNode lNull = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                "removeModifier", "(Lnet/minecraft/resources/Identifier;)Z", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lNull);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        if (addCnt > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$addTransientModifier",
                "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V", null, null);
            LabelNode lRet = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                "addTransientModifier", "(Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V", false));
            h.instructions.add(lRet);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        st.notes.add("Crone.aiStep: null-guarded AttributeInstance removeModifier(" + remCnt + "x)/addTransientModifier(" + addCnt + "x)");
        return true;
    }

    private static boolean patchGoetyJadeConfigGuard(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "appendTooltip",
            "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/BlockAccessor;Lsnownee/jade/api/config/IPluginConfig;)V");
        if (mn == null || hasMethod(cn, "oalgo$safeConfigInt")) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                && "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue".equals(mi.owner)
                && "get".equals(mi.name) && "()Ljava/lang/Object;".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeConfigInt",
                    "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", false));
                changed = true;
            }
            n = nxt;
        }
        if (!changed) return false;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$safeConfigInt",
            "(Lnet/neoforged/neoforge/common/ModConfigSpec$ConfigValue;)Ljava/lang/Object;", null, null);
        LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/IllegalStateException"));
        h.instructions.add(lStart);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue",
            "get", "()Ljava/lang/Object;", false));
        h.instructions.add(lEnd);
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lCatch);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new LdcInsnNode(100000));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 1;
        h.maxLocals = 1;
        cn.methods.add(h);
        st.notes.add("SoulEnergyProvider.appendTooltip: guarded MaxArcaSouls.get() against early-load ISE");
        return true;
    }

    private static boolean patchGoetyClientEventsEnums(ClassNode cn, boolean emitFrames, Stats st) {
        boolean changed = false;
        MethodNode m1 = findMethod(cn, "RenderWorldLast", "(Lnet/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentBlocks;)V");
        if (m1 != null && !hasMethod(cn, "oalgo$hands")) {
            boolean hit = false;
            for (AbstractInsnNode n = m1.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "net/minecraft/world/InteractionHand".equals(mi.owner)
                    && "values".equals(mi.name) && "()[Lnet/minecraft/world/InteractionHand;".equals(mi.desc)) {
                    m1.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hands",
                        "()[Lnet/minecraft/world/InteractionHand;", false));
                    hit = true;
                }
                n = nxt;
            }
            if (hit) {
                addLazyEnumArrayCache(cn, "oalgo$HANDS", "oalgo$hands", "net/minecraft/world/InteractionHand", emitFrames);
                st.notes.add("ClientEvents.RenderWorldLast: cached InteractionHand.values() per frame");
                changed = true;
            }
        }
        MethodNode m2 = findMethod(cn, "RenderRipple", "(Lnet/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentBlocks;)V");
        if (m2 != null && !hasMethod(cn, "oalgo$passes")) {
            boolean hit = false;
            for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/Polarice3/Goety/client/render/RippleRenderer$Pass".equals(mi.owner)
                    && "values".equals(mi.name) && "()[Lcom/Polarice3/Goety/client/render/RippleRenderer$Pass;".equals(mi.desc)) {
                    m2.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$passes",
                        "()[Lcom/Polarice3/Goety/client/render/RippleRenderer$Pass;", false));
                    hit = true;
                }
                n = nxt;
            }
            if (hit) {
                addLazyEnumArrayCache(cn, "oalgo$PASSES", "oalgo$passes", "com/Polarice3/Goety/client/render/RippleRenderer$Pass", emitFrames);
                st.notes.add("ClientEvents.RenderRipple: cached RippleRenderer$Pass.values() per frame");
                changed = true;
            }
        }
        return changed;
    }

    private static void addLazyEnumArrayCache(ClassNode cn, String fieldName, String methodName, String enumInternal, boolean emitFrames) {
        String arrDesc = "[L" + enumInternal + ";";
        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                fieldName, arrDesc, null, null));
        }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            methodName, "()" + arrDesc, null, null);
        LabelNode lRet = new LabelNode();
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, arrDesc));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumInternal, "values", "()" + arrDesc, false));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, arrDesc));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{arrDesc}));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 0;
        cn.methods.add(h);
    }

    private static boolean patchGoetyWardingCharm(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "inventoryTick",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (mn == null || hasMethod(cn, "oalgo$findTargetingMob")) return false;
        if (findMethod(cn, "lambda$inventoryTick$0", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/entity/Mob;)Z") == null) return false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode aLoadPlayer = nextReal(mStream);
                AbstractInsnNode indy = aLoadPlayer != null ? nextReal(aLoadPlayer) : null;
                AbstractInsnNode mFilter = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mFind = mFilter != null ? nextReal(mFilter) : null;
                AbstractInsnNode aNull = mFind != null ? nextReal(mFind) : null;
                AbstractInsnNode mOrElse = aNull != null ? nextReal(aNull) : null;
                if (aLoadPlayer instanceof VarInsnNode && aLoadPlayer.getOpcode() == Opcodes.ALOAD
                    && indy instanceof InvokeDynamicInsnNode
                    && mFilter instanceof MethodInsnNode mf && "filter".equals(mf.name)
                    && mFind instanceof MethodInsnNode mff && "findFirst".equals(mff.name)
                    && aNull.getOpcode() == Opcodes.ACONST_NULL
                    && mOrElse instanceof MethodInsnNode moe && "orElse".equals(moe.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(mFilter);
                    mn.instructions.remove(mFind);
                    mn.instructions.remove(aNull);
                    mn.instructions.set(mOrElse, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findTargetingMob",
                        "(Ljava/util/List;Lnet/minecraft/world/entity/player/Player;)Ljava/lang/Object;", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$findTargetingMob", "(Ljava/util/List;Lnet/minecraft/world/entity/player/Player;)Ljava/lang/Object;", null, null);
                    LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"java/util/List", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$inventoryTick$0",
                        "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/entity/Mob;)Z", false));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"java/util/List", "net/minecraft/world/entity/player/Player", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new IincInsnNode(2, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 2;
                    h.maxLocals = 5;
                    cn.methods.add(h);
                    st.notes.add("WardingCharmItem.inventoryTick: List.stream().filter().findFirst() -> zero-alloc loop");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    private static boolean patchGoetyHarmfulEffectAnyMatch(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "aiStep", "()V");
        if (mn == null || hasMethod(cn, "oalgo$hasHarmfulEffect")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/Collection".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode indy = nextReal(mStream);
                AbstractInsnNode mAny = indy != null ? nextReal(indy) : null;
                if (indy instanceof InvokeDynamicInsnNode idn
                    && mAny instanceof MethodInsnNode ma && "java/util/stream/Stream".equals(ma.owner) && "anyMatch".equals(ma.name)
                    && idn.bsmArgs.length >= 2 && idn.bsmArgs[1] instanceof Handle bh
                    && bh.getTag() == Opcodes.H_INVOKESTATIC
                    && "(Lnet/minecraft/world/effect/MobEffectInstance;)Z".equals(bh.getDesc())) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.set(mAny, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasHarmfulEffect",
                        "(Ljava/util/Collection;)Z", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$hasHarmfulEffect", "(Ljava/util/Collection;)Z", null, null);
                    LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
                        new Object[]{"java/util/Collection", "java/util/Iterator"}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bh.getOwner(), bh.getName(), bh.getDesc(), false));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Collection"}, 0, new Object[]{}));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.maxStack = 1;
                    h.maxLocals = 2;
                    cn.methods.add(h);
                    st.notes.add(cn.name + ".aiStep: Collection.stream().anyMatch() -> zero-alloc loop");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    private static boolean patchGoetyListStreamFindFirst(ClassNode cn, String methodName, String methodDesc, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null || hasMethod(cn, "oalgo$listNonEmpty")) return false;
        int presCnt = 0, getCnt = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode mFind = nextReal(mStream);
                AbstractInsnNode mOpt = mFind != null ? nextReal(mFind) : null;
                if (mFind instanceof MethodInsnNode mf && "java/util/stream/Stream".equals(mf.owner) && "findFirst".equals(mf.name)
                    && mOpt instanceof MethodInsnNode mo && "java/util/Optional".equals(mo.owner)) {
                    nxt = mOpt.getNext();
                    if ("isPresent".equals(mo.name) && "()Z".equals(mo.desc)) {
                        mn.instructions.remove(mStream);
                        mn.instructions.remove(mFind);
                        mn.instructions.set(mOpt, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$listNonEmpty", "(Ljava/util/List;)Z", false));
                        presCnt++;
                    } else if ("get".equals(mo.name) && "()Ljava/lang/Object;".equals(mo.desc)) {
                        mn.instructions.remove(mStream);
                        mn.instructions.remove(mFind);
                        mn.instructions.set(mOpt, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$listFirst", "(Ljava/util/List;)Ljava/lang/Object;", false));
                        getCnt++;
                    }
                }
            }
            n = nxt;
        }
        if (presCnt == 0 && getCnt == 0) return false;
        if (presCnt > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$listNonEmpty", "(Ljava/util/List;)Z", null, null);
            LabelNode lEmpty = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lEmpty);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 1;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        if (getCnt > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$listFirst", "(Ljava/util/List;)Ljava/lang/Object;", null, null);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }
        st.notes.add(cn.name + "." + methodName + ": List.stream().findFirst() (" + presCnt + " isPresent, " + getCnt + " get) -> !isEmpty()/get(0)");
        return true;
    }

    private static boolean patchGoetyTesseractRadial(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (mn == null || hasMethod(cn, "oalgo$findByKey")) return false;
        if (findMethod(cn, "lambda$extractRenderState$0", "(Ljava/lang/String;Lcom/Polarice3/Goety/client/gui/radial/EntityRadialMenuItem;)Z") == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode aKey = nextReal(mStream);
                AbstractInsnNode indy = aKey != null ? nextReal(aKey) : null;
                AbstractInsnNode mFilter = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mFind = mFilter != null ? nextReal(mFilter) : null;
                AbstractInsnNode aNull = mFind != null ? nextReal(mFind) : null;
                AbstractInsnNode mOrElse = aNull != null ? nextReal(aNull) : null;
                if (aKey instanceof VarInsnNode && aKey.getOpcode() == Opcodes.ALOAD
                    && indy instanceof InvokeDynamicInsnNode
                    && mFilter instanceof MethodInsnNode mf && "filter".equals(mf.name)
                    && mFind instanceof MethodInsnNode mff && "findFirst".equals(mff.name)
                    && aNull.getOpcode() == Opcodes.ACONST_NULL
                    && mOrElse instanceof MethodInsnNode moe && "orElse".equals(moe.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(mFilter);
                    mn.instructions.remove(mFind);
                    mn.instructions.remove(aNull);
                    mn.instructions.set(mOrElse, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$findByKey",
                        "(Ljava/util/List;Ljava/lang/String;)Ljava/lang/Object;", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$findByKey", "(Ljava/util/List;Ljava/lang/String;)Ljava/lang/Object;", null, null);
                    LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/Polarice3/Goety/client/gui/radial/EntityRadialMenuItem"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$extractRenderState$0",
                        "(Ljava/lang/String;Lcom/Polarice3/Goety/client/gui/radial/EntityRadialMenuItem;)Z", false));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new IincInsnNode(2, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 2;
                    h.maxLocals = 5;
                    cn.methods.add(h);
                    st.notes.add("TesseractRadialMenuScreen.extractRenderState: List.stream().filter().findFirst() -> zero-alloc loop");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 3. hexerei-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchHexereiShoulderGoalStartAndTick(ClassNode cn, boolean emitFrames, Stats st) {
        boolean changed = false;
        MethodNode mStart = findMethod(cn, "start", "()V");
        if (mStart != null) {
            for (AbstractInsnNode n = mStart.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                    if (!hasMethod(cn, "oalgo$asServerPlayer")) {
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$asServerPlayer", "(Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/server/level/ServerPlayer;", null, null);
                        LabelNode lOk = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                        h.instructions.add(new InsnNode(Opcodes.ARETURN));
                        h.instructions.add(lOk);
                        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
                        h.instructions.add(new InsnNode(Opcodes.ARETURN));
                        h.maxStack = 1;
                        h.maxLocals = 1;
                        cn.methods.add(h);
                    }
                    mStart.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$asServerPlayer",
                        "(Lnet/minecraft/world/entity/LivingEntity;)Lnet/minecraft/server/level/ServerPlayer;", false));
                    changed = true;
                    st.notes.add(cn.name + ".start: guarded ServerPlayer cast (prevents CCE)");
                    break;
                }
                n = nxt;
            }
        }
        MethodNode mTick = findMethod(cn, "tick", "()V");
        if (mTick != null && !hasMethod(cn, "oalgo$intersectsOwner")) {
            for (AbstractInsnNode n = mTick.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mBb
                    && "net/minecraft/server/level/ServerPlayer".equals(mBb.owner)
                    && "getBoundingBox".equals(mBb.name)
                    && "()Lnet/minecraft/world/phys/AABB;".equals(mBb.desc)) {
                    AbstractInsnNode mInt = nextReal(mBb);
                    if (mInt instanceof MethodInsnNode mi
                        && "net/minecraft/world/phys/AABB".equals(mi.owner)
                        && "intersects".equals(mi.name)
                        && "(Lnet/minecraft/world/phys/AABB;)Z".equals(mi.desc)) {
                        mTick.instructions.remove(mBb);
                        mTick.instructions.set(mInt, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$intersectsOwner",
                            "(Lnet/minecraft/world/phys/AABB;Lnet/minecraft/server/level/ServerPlayer;)Z", false));

                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$intersectsOwner", "(Lnet/minecraft/world/phys/AABB;Lnet/minecraft/server/level/ServerPlayer;)Z", null, null);
                        LabelNode lNull = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
                            "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB",
                            "intersects", "(Lnet/minecraft/world/phys/AABB;)Z", false));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        h.instructions.add(lNull);
                        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        h.maxStack = 2;
                        h.maxLocals = 2;
                        cn.methods.add(h);
                        changed = true;
                        st.notes.add(cn.name + ".tick: null-guarded this.owner before getBoundingBox()");
                        break;
                    }
                }
                n = nxt;
            }
        }
        return changed;
    }

    private static boolean patchHexereiWallDryingRackShape(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "getShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;");
        if (mn == null || hasMethod(cn, "oalgo$getCachedShape")) return false;

        if (!hasField(cn, "oalgo$SHAPES")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null));
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getCachedShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getCachedShape", "(Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null);
        LabelNode lCacheOk = new LabelNode(), lMiss = new LabelNode(), lNotRightOnly = new LabelNode();
        LabelNode lNotLeftOnly = new LabelNode(), lNotBoth = new LabelNode(), lStore = new LabelNode();

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/HorizontalDirectionalBlock",
            "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LEFT", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "RIGHT", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "get2DDataValue", "()I", false));
        h.instructions.add(new InsnNode(Opcodes.ICONST_3));
        h.instructions.add(new InsnNode(Opcodes.IAND));
        h.instructions.add(new InsnNode(Opcodes.ICONST_2));
        h.instructions.add(new InsnNode(Opcodes.ISHL));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.ISHL));
        h.instructions.add(new InsnNode(Opcodes.IOR));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.IOR));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));

        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lCacheOk));
        h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        h.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/phys/shapes/VoxelShape"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        h.instructions.add(lCacheOk);
        Object[] cacheLocals = {
            "net/minecraft/world/level/block/state/BlockState", "net/minecraft/core/Direction",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"
        };
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, cacheLocals.length, cacheLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new InsnNode(Opcodes.AALOAD));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));

        h.instructions.add(lMiss);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, cacheLocals.length, cacheLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNotRightOnly));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotRightOnly));
        emitMapShapeGet(h, cn.name, "AABBS_RIGHT");
        emitMapShapeGet(h, cn.name, "AABBS");
        emitShapesOr(h);
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));

        h.instructions.add(lNotRightOnly);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, cacheLocals.length, cacheLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNotLeftOnly));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotLeftOnly));
        emitMapShapeGet(h, cn.name, "AABBS_LEFT");
        emitMapShapeGet(h, cn.name, "AABBS");
        emitShapesOr(h);
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));

        h.instructions.add(lNotLeftOnly);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, cacheLocals.length, cacheLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotBoth));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotBoth));
        emitMapShapeGet(h, cn.name, "AABBS_LEFT");
        emitMapShapeGet(h, cn.name, "AABBS_RIGHT");
        emitShapesOr(h);
        emitMapShapeGet(h, cn.name, "AABBS");
        emitShapesOr(h);
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lStore));

        h.instructions.add(lNotBoth);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, cacheLocals.length, cacheLocals, 0, new Object[]{}));
        emitMapShapeGet(h, cn.name, "AABBS");
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        h.instructions.add(lStore);
        Object[] storeLocals = {
            "net/minecraft/world/level/block/state/BlockState", "net/minecraft/core/Direction",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;",
            "net/minecraft/world/phys/shapes/VoxelShape"
        };
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, storeLocals.length, storeLocals, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new InsnNode(Opcodes.AASTORE));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 4;
        h.maxLocals = 7;
        cn.methods.add(h);
        st.notes.add("WallDryingRack.getShape: Stream.of().reduce(Shapes.join) -> 16-slot O(1) VoxelShape[] cache");
        return true;
    }

    private static void emitMapShapeGet(MethodNode h, String owner, String mapField) {
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, mapField, "Ljava/util/Map;"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
    }

    private static void emitShapesOr(MethodNode h) {
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/phys/shapes/BooleanOp", "OR", "Lnet/minecraft/world/phys/shapes/BooleanOp;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "join",
            "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/BooleanOp;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
    }

    private static boolean patchHexereiConnectingTableShape(ClassNode cn, boolean emitFrames, Stats st) {
        String shapeDesc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode orig = findMethod(cn, "getShape", shapeDesc);
        if (orig == null || hasMethod(cn, "oalgo$computeShape")) return false;

        for (AbstractInsnNode n = orig.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode indy = nextReal(mStream);
                AbstractInsnNode mRed = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mGet = mRed != null ? nextReal(mRed) : null;
                if (indy instanceof InvokeDynamicInsnNode
                    && mRed instanceof MethodInsnNode mr && "reduce".equals(mr.name)
                    && mGet instanceof MethodInsnNode mg && "get".equals(mg.name)) {
                    orig.instructions.remove(mStream);
                    orig.instructions.remove(indy);
                    orig.instructions.remove(mRed);
                    orig.instructions.set(mGet, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$orAll",
                        "(Ljava/util/List;)Ljava/lang/Object;", false));
                    break;
                }
            }
            n = nxt;
        }

        orig.name = "oalgo$computeShape";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        if (!hasField(cn, "oalgo$shapeCache")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$shapeCache", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        }

        MethodNode orAll = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$orAll", "(Ljava/util/List;)Ljava/lang/Object;", null, null);
        LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
        orAll.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orAll.instructions.add(new InsnNode(Opcodes.ICONST_0));
        orAll.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        orAll.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
        orAll.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        orAll.instructions.add(new InsnNode(Opcodes.ICONST_1));
        orAll.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        orAll.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orAll.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        orAll.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        orAll.instructions.add(lLoop);
        if (emitFrames) orAll.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"java/util/List", "net/minecraft/world/phys/shapes/VoxelShape", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        orAll.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        orAll.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        orAll.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        orAll.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        orAll.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orAll.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        orAll.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        orAll.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
        orAll.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/phys/shapes/BooleanOp", "OR", "Lnet/minecraft/world/phys/shapes/BooleanOp;"));
        orAll.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "join",
            "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/BooleanOp;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        orAll.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        orAll.instructions.add(new IincInsnNode(2, 1));
        orAll.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        orAll.instructions.add(lDone);
        if (emitFrames) orAll.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        orAll.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        orAll.instructions.add(new InsnNode(Opcodes.ARETURN));
        orAll.maxStack = 3;
        orAll.maxLocals = 4;
        cn.methods.add(orAll);

        MethodNode gs = new MethodNode(Opcodes.ACC_PUBLIC, "getShape", shapeDesc, null, null);
        LabelNode lMapOk = new LabelNode(), lMiss = new LabelNode();
        Object[] mapLocals = {
            cn.name, "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos",
            "net/minecraft/world/phys/shapes/CollisionContext", "java/util/concurrent/ConcurrentHashMap"
        };
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$shapeCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        gs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gs.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lMapOk));
        gs.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        gs.instructions.add(new InsnNode(Opcodes.DUP));
        gs.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        gs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gs.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$shapeCache", "Ljava/util/concurrent/ConcurrentHashMap;"));
        gs.instructions.add(lMapOk);
        if (emitFrames) gs.instructions.add(new FrameNode(Opcodes.F_FULL, mapLocals.length, mapLocals, 0, new Object[]{}));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
        gs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gs.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gs.instructions.add(new InsnNode(Opcodes.ARETURN));
        gs.instructions.add(lMiss);
        if (emitFrames) gs.instructions.add(new FrameNode(Opcodes.F_FULL, mapLocals.length, mapLocals, 0, new Object[]{}));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        gs.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$computeShape", shapeDesc, false));
        gs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        gs.instructions.add(new InsnNode(Opcodes.POP));
        gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        gs.instructions.add(new InsnNode(Opcodes.ARETURN));
        gs.maxStack = 5;
        gs.maxLocals = 7;
        cn.methods.add(gs);
        st.notes.add("ConnectingTable.getShape: ConcurrentHashMap<BlockState, VoxelShape> cache + zero-alloc Shapes.join loop");
        return true;
    }

    private static boolean patchHexereiCandleTileTick(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null || hasMethod(cn, "oalgo$allNoCandle")) return false;
        if (findMethod(cn, "lambda$tick$0", "(Lnet/joefoxe/hexerei/data/candle/CandleData;)Z") == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "net/minecraft/core/NonNullList".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode indy = nextReal(mStream);
                AbstractInsnNode mAll = indy != null ? nextReal(indy) : null;
                if (indy instanceof InvokeDynamicInsnNode
                    && mAll instanceof MethodInsnNode ma && "java/util/stream/Stream".equals(ma.owner) && "allMatch".equals(ma.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.set(mAll, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$allNoCandle",
                        "(Lnet/minecraft/core/NonNullList;)Z", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$allNoCandle", "(Lnet/minecraft/core/NonNullList;)Z", null, null);
                    LabelNode lLoop = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
                        new Object[]{"net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/joefoxe/hexerei/data/candle/CandleData"));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$tick$0",
                        "(Lnet/joefoxe/hexerei/data/candle/CandleData;)Z", false));
                    LabelNode lNext = new LabelNode();
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new IincInsnNode(1, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.maxStack = 2;
                    h.maxLocals = 3;
                    cn.methods.add(h);
                    st.notes.add("CandleTile.tick: NonNullList.stream().allMatch() -> zero-alloc loop");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    private static boolean patchHexereiBroomEntity(ClassNode cn, boolean emitFrames, Stats st) {
        boolean changed = false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn != null && !hasMethod(cn, "oalgo$filterPlayers")
            && findMethod(cn, "lambda$tick$0", "(Lnet/minecraft/world/entity/Entity;)Z") != null
            && findMethod(cn, "lambda$tick$1", "(Lnet/minecraft/world/entity/Entity;)Z") != null) {
            boolean p0 = false, p1 = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                    AbstractInsnNode n1 = nextReal(mStream);
                    if (!p0 && n1 instanceof InvokeDynamicInsnNode idn && "()Ljava/util/function/Predicate;".equals(idn.desc)) {
                        AbstractInsnNode mFilter = nextReal(idn);
                        AbstractInsnNode mToList = mFilter != null ? nextReal(mFilter) : null;
                        if (mFilter instanceof MethodInsnNode mf && "filter".equals(mf.name)
                            && mToList instanceof MethodInsnNode mt && "toList".equals(mt.name)) {
                            nxt = mToList.getNext();
                            mn.instructions.remove(mStream);
                            mn.instructions.remove(idn);
                            mn.instructions.remove(mFilter);
                            mn.instructions.set(mToList, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterPlayers",
                                "(Ljava/util/List;)Ljava/util/List;", false));
                            p0 = true;
                            n = nxt;
                            continue;
                        }
                    }
                    if (!p1 && n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        AbstractInsnNode indy = nextReal(vi);
                        AbstractInsnNode mFilter = indy != null ? nextReal(indy) : null;
                        AbstractInsnNode mToList = mFilter != null ? nextReal(mFilter) : null;
                        if (indy instanceof InvokeDynamicInsnNode
                            && mFilter instanceof MethodInsnNode mf && "filter".equals(mf.name)
                            && mToList instanceof MethodInsnNode mt && "toList".equals(mt.name)) {
                            nxt = mToList.getNext();
                            mn.instructions.remove(mStream);
                            mn.instructions.remove(indy);
                            mn.instructions.remove(mFilter);
                            mn.instructions.set(mToList, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterRideable",
                                "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", false));
                            p1 = true;
                            n = nxt;
                            continue;
                        }
                    }
                }
                n = nxt;
            }
            if (p0) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$filterPlayers", "(Ljava/util/List;)Ljava/util/List;", null, null);
                LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode(), lHasList = new LabelNode(), lRetList = new LabelNode();
                h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
                h.instructions.add(lLoop);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                    new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "lambda$tick$0", "(Lnet/minecraft/world/entity/Entity;)Z", false));
                h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
                h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                h.instructions.add(new InsnNode(Opcodes.DUP));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                h.instructions.add(lHasList);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
                    new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                h.instructions.add(new InsnNode(Opcodes.POP));
                h.instructions.add(lNext);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                    new Object[]{"java/util/List", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new IincInsnNode(2, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                h.instructions.add(lDone);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
                    new Object[]{"java/util/List", "java/util/ArrayList"}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRetList));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.instructions.add(lRetList);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.maxStack = 2;
                h.maxLocals = 5;
                cn.methods.add(h);
                changed = true;
            }
            if (p1) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$filterRideable", "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", null, null);
                LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode(), lHasList = new LabelNode(), lRetList = new LabelNode();
                h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
                h.instructions.add(lLoop);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
                    new Object[]{"java/util/List", cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "lambda$tick$1", "(Lnet/minecraft/world/entity/Entity;)Z", false));
                h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
                h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                h.instructions.add(new InsnNode(Opcodes.DUP));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                h.instructions.add(lHasList);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                    new Object[]{"java/util/List", cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                h.instructions.add(new InsnNode(Opcodes.POP));
                h.instructions.add(lNext);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
                    new Object[]{"java/util/List", cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new IincInsnNode(3, 1));
                h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                h.instructions.add(lDone);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
                    new Object[]{"java/util/List", cn.name, "java/util/ArrayList"}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRetList));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.instructions.add(lRetList);
                if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.maxStack = 2;
                h.maxLocals = 6;
                cn.methods.add(h);
                changed = true;
            }
            if (p0 || p1) {
                st.notes.add("BroomEntity.tick: 2x List.stream().filter().toList() -> lazy zero-alloc loops");
            }
        }
        if (!hasMethod(cn, "oalgo$broomSlots")) {
            String enumCls = "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity$BroomSlot";
            String arrDesc = "[L" + enumCls + ";";
            int enumHits = 0;
            for (MethodNode m : cn.methods) {
                if (m.instructions == null) continue;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && enumCls.equals(mi.owner) && "values".equals(mi.name) && ("()" + arrDesc).equals(mi.desc)) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$broomSlots", "()" + arrDesc, false));
                        enumHits++;
                    }
                    n = nxt;
                }
            }
            if (enumHits > 0) {
                addLazyEnumArrayCache(cn, "oalgo$BROOM_SLOTS", "oalgo$broomSlots", enumCls, emitFrames);
                st.notes.add("BroomEntity: cached " + enumHits + "x BroomSlot.values()");
                changed = true;
            }
        }
        return changed;
    }

    private static boolean patchHexereiPageDrawingTick(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null || hasMethod(cn, "oalgo$noneBookmarkHovered")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/ArrayList".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode iLoad = nextReal(mStream);
                AbstractInsnNode indy = iLoad != null ? nextReal(iLoad) : null;
                AbstractInsnNode mFilter = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mToList = mFilter != null ? nextReal(mFilter) : null;
                AbstractInsnNode mEmpty = mToList != null ? nextReal(mToList) : null;
                if (iLoad instanceof VarInsnNode && iLoad.getOpcode() == Opcodes.ILOAD
                    && indy instanceof InvokeDynamicInsnNode
                    && mFilter instanceof MethodInsnNode mf && "filter".equals(mf.name)
                    && mToList instanceof MethodInsnNode mt && "toList".equals(mt.name)
                    && mEmpty instanceof MethodInsnNode me && "isEmpty".equals(me.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(mFilter);
                    mn.instructions.remove(mToList);
                    mn.instructions.set(mEmpty, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$noneBookmarkHovered",
                        "(Ljava/util/ArrayList;I)Z", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$noneBookmarkHovered", "(Ljava/util/ArrayList;I)Z", null, null);
                    LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
                        new Object[]{"java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNext));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new IincInsnNode(2, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new InsnNode(Opcodes.IRETURN));
                    h.maxStack = 2;
                    h.maxLocals = 4;
                    cn.methods.add(h);
                    st.notes.add("PageDrawing.tick: ArrayList.stream().filter().toList().isEmpty() -> zero-alloc loop");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 4. eidolon_repraised-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchEidolonMixinPlugin(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "onLoad", "(Ljava/lang/String;)V");
        if (mn == null || hasMethod(cn, "oalgo$isArsLoaded")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lRet = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new LdcInsnNode("alexthw.eidolon_repraised.mixin"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isArsLoaded", "()Z", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "ars_nouveau", "Z"));
        mn.instructions.add(lRet);
        if (emitFrames) mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$isArsLoaded", "()Z", null, null);
        LabelNode lFallback = new LabelNode(), lFalse = new LabelNode();
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/LoadingModList", "get",
            "()Lnet/neoforged/fml/loading/LoadingModList;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new LdcInsnNode("ars_nouveau"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/loading/LoadingModList", "getModFileById",
            "(Ljava/lang/String;)Lnet/neoforged/fml/loading/moddiscovery/ModFileInfo;", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFallback);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/fml/loading/LoadingModList"}, 0, new Object[]{}));
        h.instructions.add(new LdcInsnNode(Type.getObjectType(cn.name)));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new LdcInsnNode("com/hollingsworth/arsnouveau/ArsNouveau.class"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ClassLoader", "getResource",
            "(Ljava/lang/String;)Ljava/net/URL;", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lFalse);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/neoforged/fml/loading/LoadingModList", "java/lang/ClassLoader"}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);
        st.notes.add("MixinPlugin.onLoad: JPMS-safe LoadingModList.getModFileById(\"ars_nouveau\") + fallback (A3-14)");
        return true;
    }

    private static boolean patchEidolonServerProxy(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "openCodexGui", "(Lnet/minecraft/world/entity/player/Player;)V");
        if (mn == null || hasMethod(cn, "oalgo$openCodexSafe")) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$openCodexSafe",
            "(Lnet/minecraft/world/entity/player/Player;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$openCodexSafe", "(Lnet/minecraft/world/entity/player/Player;)V", null, null);
        LabelNode lRet = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "alexthw/eidolon_repraised/network/OpenCodexPacket"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "alexthw/eidolon_repraised/network/OpenCodexPacket", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "alexthw/eidolon_repraised/network/Networking", "sendToPlayerClient",
            "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;Lnet/minecraft/server/level/ServerPlayer;)V", false));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 3;
        h.maxLocals = 1;
        cn.methods.add(h);
        st.notes.add("ServerProxy.openCodexGui: guarded ServerPlayer cast (prevents CCE)");
        return true;
    }

    private static boolean patchEidolonHeartsRandom(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (mn == null || hasMethod(cn, "oalgo$hudRandom")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/Random".equals(ti.desc)) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode init = dup != null ? nextReal(dup) : null;
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                    && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "java/util/Random".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                    mn.instructions.remove(ti);
                    mn.instructions.remove(dup);
                    mn.instructions.set(init, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hudRandom", "()Ljava/util/Random;", false));

                    if (!hasField(cn, "oalgo$HUD_RANDOM")) {
                        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            "oalgo$HUD_RANDOM", "Ljava/util/Random;", null, null));
                    }
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$hudRandom", "()Ljava/util/Random;", null, null);
                    LabelNode lRet = new LabelNode();
                    h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$HUD_RANDOM", "Ljava/util/Random;"));
                    h.instructions.add(new InsnNode(Opcodes.DUP));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                    h.instructions.add(new InsnNode(Opcodes.POP));
                    h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/Random"));
                    h.instructions.add(new InsnNode(Opcodes.DUP));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/Random", "<init>", "()V", false));
                    h.instructions.add(new InsnNode(Opcodes.DUP));
                    h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$HUD_RANDOM", "Ljava/util/Random;"));
                    h.instructions.add(lRet);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/util/Random"}));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 3;
                    h.maxLocals = 0;
                    cn.methods.add(h);
                    st.notes.add("EidolonHearts.render: eliminated per-frame new Random() (reuses render-thread Random before setSeed)");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    private static boolean patchEidolonEntityUtilNearest(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "moveTowardsTarget", "(Lnet/minecraft/world/entity/Entity;)V");
        if (mn == null || hasMethod(cn, "oalgo$nearestLiving")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode aEnt = nextReal(mStream);
                AbstractInsnNode indy = aEnt != null ? nextReal(aEnt) : null;
                AbstractInsnNode mCmp = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mMin = mCmp != null ? nextReal(mCmp) : null;
                AbstractInsnNode mGet = mMin != null ? nextReal(mMin) : null;
                if (aEnt instanceof VarInsnNode && aEnt.getOpcode() == Opcodes.ALOAD
                    && indy instanceof InvokeDynamicInsnNode
                    && mCmp instanceof MethodInsnNode mc && "comparingDouble".equals(mc.name)
                    && mMin instanceof MethodInsnNode mm && "min".equals(mm.name)
                    && mGet instanceof MethodInsnNode mg && "get".equals(mg.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(mCmp);
                    mn.instructions.remove(mMin);
                    mn.instructions.set(mGet, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nearestLiving",
                        "(Ljava/util/List;Lnet/minecraft/world/entity/Entity;)Ljava/lang/Object;", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$nearestLiving", "(Ljava/util/List;Lnet/minecraft/world/entity/Entity;)Ljava/lang/Object;", null, null);
                    LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "distanceToSqr",
                        "(Lnet/minecraft/world/entity/Entity;)D", false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                        new Object[]{"java/util/List", "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/LivingEntity",
                            Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "distanceToSqr",
                        "(Lnet/minecraft/world/entity/Entity;)D", false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    h.instructions.add(new InsnNode(Opcodes.DCMPG));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNext));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                        new Object[]{"java/util/List", "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/LivingEntity",
                            Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new IincInsnNode(5, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 4;
                    h.maxLocals = 10;
                    cn.methods.add(h);
                    st.notes.add("EntityUtil.moveTowardsTarget: per-tick List.stream().min().get() -> zero-alloc O(N) scan");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    private static boolean patchEidolonPurityIncense(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "tickEffect", "(I)V");
        if (mn == null || hasMethod(cn, "oalgo$removeHarmful")) return false;
        AbstractInsnNode mGetEff = null, mForEach = null;
        Handle predHandle = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/entity/LivingEntity".equals(mi.owner)
                && "getActiveEffects".equals(mi.name)) {
                mGetEff = mi;
            } else if (mGetEff != null && predHandle == null && n instanceof InvokeDynamicInsnNode idn
                && "test".equals(idn.name) && idn.bsmArgs.length >= 2 && idn.bsmArgs[1] instanceof Handle bh
                && bh.getTag() == Opcodes.H_INVOKESTATIC
                && "(Lnet/minecraft/world/effect/MobEffectInstance;)Z".equals(bh.getDesc())) {
                predHandle = bh;
            } else if (mGetEff != null && n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "forEach".equals(mi.name)) {
                mForEach = mi;
                break;
            }
        }
        if (mGetEff == null || mForEach == null || predHandle == null) return false;
        AbstractInsnNode cur = mGetEff;
        while (cur != mForEach) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.set(mForEach, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$removeHarmful",
            "(Lnet/minecraft/world/entity/LivingEntity;)V", false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$removeHarmful", "(Lnet/minecraft/world/entity/LivingEntity;)V", null, null);
        LabelNode lRet = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode(), lHasList = new LabelNode(), lRem = new LabelNode(), lRemLoop = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getActiveEffects",
            "()Ljava/util/Collection;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(lLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"net/minecraft/world/entity/LivingEntity", "java/util/Collection", "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRem));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/effect/MobEffectInstance"));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, predHandle.getOwner(), predHandle.getName(), predHandle.getDesc(), false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.instructions.add(lHasList);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{"net/minecraft/world/entity/LivingEntity", "java/util/Collection", "java/util/ArrayList", "java/util/Iterator",
                "net/minecraft/world/effect/MobEffectInstance"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/effect/MobEffectInstance", "getEffect",
            "()Lnet/minecraft/core/Holder;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lNext);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"net/minecraft/world/entity/LivingEntity", "java/util/Collection", "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        h.instructions.add(lRem);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"net/minecraft/world/entity/LivingEntity", "java/util/Collection", "java/util/ArrayList"}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        h.instructions.add(lRemLoop);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{"net/minecraft/world/entity/LivingEntity", "java/util/Collection", "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "removeEffect",
            "(Lnet/minecraft/core/Holder;)Z", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new IincInsnNode(3, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRemLoop));
        h.instructions.add(lRet);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/minecraft/world/entity/LivingEntity", "java/util/Collection"}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        h.maxStack = 3;
        h.maxLocals = 5;
        cn.methods.add(h);
        st.notes.add("PurityIncense.tickEffect: activeEffects.stream()...toList().forEach() -> lazy zero-alloc loop");
        return true;
    }

    private static boolean patchEidolonEventsOnDeath(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "onDeath", "(Lnet/neoforged/neoforge/event/entity/living/LivingDropsEvent;)V");
        if (mn == null || hasMethod(cn, "oalgo$nearestGoblet")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode aPos = nextReal(mStream);
                AbstractInsnNode indy = aPos != null ? nextReal(aPos) : null;
                AbstractInsnNode mCmp = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mMin = mCmp != null ? nextReal(mCmp) : null;
                AbstractInsnNode mGet = mMin != null ? nextReal(mMin) : null;
                if (aPos instanceof VarInsnNode && aPos.getOpcode() == Opcodes.ALOAD
                    && indy instanceof InvokeDynamicInsnNode idn
                    && idn.bsmArgs.length >= 2 && idn.bsmArgs[1] instanceof Handle bh
                    && bh.getTag() == Opcodes.H_INVOKESTATIC
                    && "(Lnet/minecraft/core/BlockPos;Lalexthw/eidolon_repraised/common/tile/GobletTileEntity;)D".equals(bh.getDesc())
                    && mCmp instanceof MethodInsnNode mc && "comparingDouble".equals(mc.name)
                    && mMin instanceof MethodInsnNode mm && "min".equals(mm.name)
                    && mGet instanceof MethodInsnNode mg && "get".equals(mg.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(mCmp);
                    mn.instructions.remove(mMin);
                    mn.instructions.set(mGet, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nearestGoblet",
                        "(Ljava/util/List;Lnet/minecraft/core/BlockPos;)Ljava/lang/Object;", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$nearestGoblet", "(Ljava/util/List;Lnet/minecraft/core/BlockPos;)Ljava/lang/Object;", null, null);
                    LabelNode lLoop = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "alexthw/eidolon_repraised/common/tile/GobletTileEntity"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bh.getOwner(), bh.getName(), bh.getDesc(), false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 6));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                        new Object[]{"java/util/List", "net/minecraft/core/BlockPos", "alexthw/eidolon_repraised/common/tile/GobletTileEntity",
                            Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "alexthw/eidolon_repraised/common/tile/GobletTileEntity"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, bh.getOwner(), bh.getName(), bh.getDesc(), false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    h.instructions.add(new InsnNode(Opcodes.DCMPG));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNext));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 3));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                        new Object[]{"java/util/List", "net/minecraft/core/BlockPos", "alexthw/eidolon_repraised/common/tile/GobletTileEntity",
                            Opcodes.DOUBLE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new IincInsnNode(5, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 4;
                    h.maxLocals = 10;
                    cn.methods.add(h);
                    st.notes.add("Events.onDeath: Goblet List.stream().min().get() -> zero-alloc O(N) scan");
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 5. macabre-26.4.jar
    // -------------------------------------------------------------------------

    private static boolean patchMacabreFindEntityInWorldRange(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "findEntityInWorldRange",
            "(Lnet/minecraft/world/level/LevelAccessor;Ljava/lang/Class;DDDD)Lnet/minecraft/world/entity/Entity;");
        if (mn == null || hasMethod(cn, "oalgo$nearestAt")) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                AbstractInsnNode d1 = nextReal(mStream);
                AbstractInsnNode d2 = d1 != null ? nextReal(d1) : null;
                AbstractInsnNode d3 = d2 != null ? nextReal(d2) : null;
                AbstractInsnNode indy = d3 != null ? nextReal(d3) : null;
                AbstractInsnNode mCmp = indy != null ? nextReal(indy) : null;
                AbstractInsnNode mSort = mCmp != null ? nextReal(mCmp) : null;
                AbstractInsnNode mFind = mSort != null ? nextReal(mSort) : null;
                AbstractInsnNode aNull = mFind != null ? nextReal(mFind) : null;
                AbstractInsnNode mOrElse = aNull != null ? nextReal(aNull) : null;
                if (d1 instanceof VarInsnNode && d1.getOpcode() == Opcodes.DLOAD
                    && d2 instanceof VarInsnNode && d2.getOpcode() == Opcodes.DLOAD
                    && d3 instanceof VarInsnNode && d3.getOpcode() == Opcodes.DLOAD
                    && indy instanceof InvokeDynamicInsnNode
                    && mCmp instanceof MethodInsnNode mc && "comparingDouble".equals(mc.name)
                    && mSort instanceof MethodInsnNode ms && "sorted".equals(ms.name)
                    && mFind instanceof MethodInsnNode mf && "findFirst".equals(mf.name)
                    && aNull.getOpcode() == Opcodes.ACONST_NULL
                    && mOrElse instanceof MethodInsnNode mo && "orElse".equals(mo.name)) {
                    mn.instructions.remove(mStream);
                    mn.instructions.remove(indy);
                    mn.instructions.remove(mCmp);
                    mn.instructions.remove(mSort);
                    mn.instructions.remove(mFind);
                    mn.instructions.remove(aNull);
                    mn.instructions.set(mOrElse, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$nearestAt",
                        "(Ljava/util/List;DDD)Ljava/lang/Object;", false));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$nearestAt", "(Ljava/util/List;DDD)Ljava/lang/Object;", null, null);
                    LabelNode lLoop = new LabelNode(), lScan = new LabelNode(), lNext = new LabelNode(), lDone = new LabelNode(), lNonEmpty = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
                    h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lNonEmpty);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 5,
                        new Object[]{"java/util/List", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoop));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lLoop);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
                        new Object[]{"java/util/List", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER, "net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 5));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr", "(DDD)D", false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 9));
                    h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                    h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));
                    h.instructions.add(lScan);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 8,
                        new Object[]{"java/util/List", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER,
                            "net/minecraft/world/entity/Entity", Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 5));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr", "(DDD)D", false));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 13));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 13));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 9));
                    h.instructions.add(new InsnNode(Opcodes.DCMPG));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNext));
                    h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 13));
                    h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 9));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
                    h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
                    h.instructions.add(lNext);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 8,
                        new Object[]{"java/util/List", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER,
                            "net/minecraft/world/entity/Entity", Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
                    h.instructions.add(new IincInsnNode(11, 1));
                    h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lScan));
                    h.instructions.add(lDone);
                    if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.maxStack = 7;
                    h.maxLocals = 15;
                    cn.methods.add(h);
                    st.macabreFindNearest++;
                    return true;
                }
            }
            n = nxt;
        }
        return false;
    }

    private static boolean patchMacabreSortByDistToVec(ClassNode cn, boolean emitFrames, Stats st) {
        if (hasMethod(cn, "oalgo$sortByDistToVec")) return false;
        int sites = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.name.startsWith("oalgo$")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof MethodInsnNode mStream && "java/util/List".equals(mStream.owner) && "stream".equals(mStream.name)) {
                    AbstractInsnNode aVec = nextReal(mStream);
                    AbstractInsnNode indy = aVec != null ? nextReal(aVec) : null;
                    AbstractInsnNode mCmp = indy != null ? nextReal(indy) : null;
                    AbstractInsnNode mSort = mCmp != null ? nextReal(mCmp) : null;
                    AbstractInsnNode mToList = mSort != null ? nextReal(mSort) : null;
                    if (aVec instanceof VarInsnNode && aVec.getOpcode() == Opcodes.ALOAD
                        && indy instanceof InvokeDynamicInsnNode idn
                        && "(Lnet/minecraft/world/phys/Vec3;)Ljava/util/function/ToDoubleFunction;".equals(idn.desc)
                        && idn.bsmArgs.length >= 2 && idn.bsmArgs[1] instanceof Handle bh
                        && bh.getTag() == Opcodes.H_INVOKESTATIC
                        && "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/entity/Entity;)D".equals(bh.getDesc())
                        && mCmp instanceof MethodInsnNode mc && "comparingDouble".equals(mc.name)
                        && mSort instanceof MethodInsnNode ms && "sorted".equals(ms.name)
                        && mToList instanceof MethodInsnNode mt && "toList".equals(mt.name)) {
                        nxt = mToList.getNext();
                        mn.instructions.remove(mStream);
                        mn.instructions.remove(indy);
                        mn.instructions.remove(mCmp);
                        mn.instructions.remove(mSort);
                        mn.instructions.set(mToList, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$sortByDistToVec",
                            "(Ljava/util/List;Lnet/minecraft/world/phys/Vec3;)Ljava/util/List;", false));
                        sites++;
                    }
                }
                n = nxt;
            }
        }
        if (sites == 0) return false;

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$sortByDistToVec", "(Ljava/util/List;Lnet/minecraft/world/phys/Vec3;)Ljava/util/List;", null, null);
        LabelNode lMulti = new LabelNode(), lFill = new LabelNode(), lFillDone = new LabelNode();
        LabelNode lSort = new LabelNode(), lInner = new LabelNode(), lInnerDone = new LabelNode(), lDone = new LabelNode();

        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lMulti));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));

        h.instructions.add(lMulti);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"java/util/List", "net/minecraft/world/phys/Vec3", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_DOUBLE));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));

        h.instructions.add(lFill);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{"java/util/List", "net/minecraft/world/phys/Vec3", Opcodes.INTEGER, "java/util/ArrayList", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFillDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "distanceToSqr",
            "(Lnet/minecraft/world/phys/Vec3;)D", false));
        h.instructions.add(new InsnNode(Opcodes.DASTORE));
        h.instructions.add(new IincInsnNode(5, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lFill));

        h.instructions.add(lFillDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 5));

        h.instructions.add(lSort);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{"java/util/List", "net/minecraft/world/phys/Vec3", Opcodes.INTEGER, "java/util/ArrayList", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new InsnNode(Opcodes.DALOAD));
        h.instructions.add(new VarInsnNode(Opcodes.DSTORE, 7));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.ISUB));
        h.instructions.add(new VarInsnNode(Opcodes.ISTORE, 9));

        h.instructions.add(lInner);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 9,
            new Object[]{"java/util/List", "net/minecraft/world/phys/Vec3", Opcodes.INTEGER, "java/util/ArrayList", "[D",
                Opcodes.INTEGER, "java/lang/Object", Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new JumpInsnNode(Opcodes.IFLT, lInnerDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.DALOAD));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 7));
        h.instructions.add(new InsnNode(Opcodes.DCMPL));
        h.instructions.add(new JumpInsnNode(Opcodes.IFLE, lInnerDone));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.DALOAD));
        h.instructions.add(new InsnNode(Opcodes.DASTORE));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new IincInsnNode(9, -1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInner));

        h.instructions.add(lInnerDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 7));
        h.instructions.add(new InsnNode(Opcodes.DASTORE));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IADD));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(new IincInsnNode(5, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lSort));

        h.instructions.add(lDone);
        if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{"java/util/List", "net/minecraft/world/phys/Vec3", Opcodes.INTEGER, "java/util/ArrayList", "[D", Opcodes.INTEGER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 5;
        h.maxLocals = 10;
        cn.methods.add(h);
        st.macabreSortVec += sites;
        return true;
    }

    private static boolean patchMacabreHoistConstantIdentifiers(ClassNode cn, boolean emitFrames, Stats st) {
        Map<String, String> strToGetter = new LinkedHashMap<>();
        int hoisted = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || "<clinit>".equals(mn.name) || mn.name.startsWith("oalgo$")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.indexOf(':') > 0) {
                    AbstractInsnNode call = nextReal(ldc);
                    if (call instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "net/minecraft/resources/Identifier".equals(mi.owner)
                        && "parse".equals(mi.name)
                        && "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;".equals(mi.desc)) {
                        String getter = strToGetter.get(s);
                        if (getter == null) {
                            int idx = strToGetter.size();
                            while (hasMethod(cn, "oalgo$id$" + idx) || hasField(cn, "oalgo$ID$" + idx)) idx++;
                            getter = "oalgo$id$" + idx;
                            strToGetter.put(s, getter);
                        }
                        nxt = call.getNext();
                        mn.instructions.remove(ldc);
                        mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, getter,
                            "()Lnet/minecraft/resources/Identifier;", false));
                        hoisted++;
                    }
                }
                n = nxt;
            }
        }
        if (hoisted == 0) return false;
        for (Map.Entry<String, String> e : strToGetter.entrySet()) {
            String literal = e.getKey();
            String getter = e.getValue();
            String field = "oalgo$ID$" + getter.substring("oalgo$id$".length());
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                field, "Lnet/minecraft/resources/Identifier;", null, null));
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                getter, "()Lnet/minecraft/resources/Identifier;", null, null);
            LabelNode lRet = new LabelNode();
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, field, "Lnet/minecraft/resources/Identifier;"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new LdcInsnNode(literal));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "parse",
                "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, field, "Lnet/minecraft/resources/Identifier;"));
            h.instructions.add(lRet);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"net/minecraft/resources/Identifier"}));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 0;
            cn.methods.add(h);
        }
        st.macabreIdHoisted += hoisted;
        return true;
    }

    private static boolean patchMacabreBaalWhirlpoolLoaded(ClassNode cn, boolean emitFrames, Stats st) {
        MethodNode mn = findMethod(cn, "execute",
            "(Lnet/minecraft/world/level/LevelAccessor;DDDLnet/minecraft/world/entity/Entity;)V");
        if (mn == null || hasMethod(cn, "oalgo$getBlockStateLoaded")) return false;
        int laCnt = 0, lvlCnt = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && "getBlockState".equals(mi.name)
                && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;".equals(mi.desc)) {
                if ("net/minecraft/world/level/LevelAccessor".equals(mi.owner)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBlockStateLoadedLA",
                        "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                    laCnt++;
                } else if ("net/minecraft/world/level/Level".equals(mi.owner)) {
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getBlockStateLoaded",
                        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                    lvlCnt++;
                }
            }
            n = nxt;
        }
        if (laCnt == 0 && lvlCnt == 0) return false;
        if (laCnt > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getBlockStateLoadedLA",
                "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;",
                null, null);
            LabelNode lLoaded = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            h.instructions.add(new InsnNode(Opcodes.ICONST_4));
            h.instructions.add(new InsnNode(Opcodes.ISHR));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            h.instructions.add(new InsnNode(Opcodes.ICONST_4));
            h.instructions.add(new InsnNode(Opcodes.ISHR));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "hasChunk", "(II)Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR",
                "Lnet/minecraft/world/level/block/Block;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState",
                "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lLoaded);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 4;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        if (lvlCnt > 0) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$getBlockStateLoaded",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;",
                null, null);
            LabelNode lLoaded = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded",
                "(Lnet/minecraft/core/BlockPos;)Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR",
                "Lnet/minecraft/world/level/block/Block;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState",
                "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lLoaded);
            if (emitFrames) h.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        st.notes.add("BaalWhirlpoolOnEntityTickUpdateProcedure: guarded getBlockState (LA=" + laCnt + ", Level=" + lvlCnt + ") with hasChunk/isLoaded (A4-J11)");
        return true;
    }
}
"""


def resolve_jars(inputs: list[Path]) -> list[Path]:
    resolved: list[Path] = []
    for p in inputs:
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    resolved.append(cand)
        elif p.is_file():
            resolved.append(p)
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return resolved


def run_patcher(mode: str, jars: list[Path], asm_dir: str | None = None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_s50_j11_") as tmpdir:
        src = Path(tmpdir) / "S50Jar11Patcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cp_sep = ";" if sys.platform == "win32" else ":"
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2

        cmd = [java, "-cp", f"{tmpdir}{cp_sep}{asm_cp}", "S50Jar11Patcher", mode, *[str(j) for j in jars]]
        run = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        sys.stdout.write(run.stdout)
        if run.returncode == 0 and mode == "apply":
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft S50 JAR-11 Tinkers & Dark Magic patcher")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("inputs", nargs="+", type=Path, help="Target JAR file(s) or mods directory")
    args = parser.parse_args(argv)

    try:
        jars = resolve_jars(args.inputs)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if not jars:
        print("ERROR: No target JAR-11 JARs found.", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    return run_patcher(mode, jars, asm_dir=args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
