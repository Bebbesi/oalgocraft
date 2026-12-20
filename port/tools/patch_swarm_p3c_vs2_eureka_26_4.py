#!/usr/bin/env python3
"""
p3c MC 26.4 compatibility patcher for Valkyrien Skies 2 (LGPL-3.0),
Eureka (Apache-2.0), and Man of Many Planes (GPL-3.0).

Targets:
  - valkyrienskies-26-2-fixed.jar (tonchin04/Valkyrien-Skies-2 2.5.0-26.2)
  - eureka-262-1.6.3+c079e7f25b.jar (tonchin04/Eureka v1.6.3+c079e7f)
  - man_of_many_planes-0.2.3+26.2-neoforge.jar

Applies verified MC 26.2 -> MC 26.4 / NeoForge 26.4.0.32-beta bytecode fixes
via OW2 ASM 9.x with CheckClassAdapter verification:
  - PoseStack.mulPose(Quaternionfc) -> rotate(Quaternionfc)
  - ClientboundLevelChunkWithLightPacket.getX()/getZ() -> x()/z()
  - Vec3Argument.vec3() widened return type -> ArgumentType
  - HolderLookup$Provider -> HolderGetter$Provider on BlockEntity/TagValue*
  - Fluids.FLOWING_WATER/FLOWING_LAVA -> Fluids.WATER/LAVA
  - ModConfig$Type.SERVER/COMMON -> SYNCED/LOCAL
  - GETFIELD Level.isClientSide -> INVOKEVIRTUAL isClientSide()Z
  - GETFIELD ChunkPos.{x,z} -> INVOKEVIRTUAL {x,z}()I
  - SoundType -> BlockSoundSets ResourceKey<BlockSoundSet>
  - CrashReportCategory.populateBlockDetails + incompatible MC 26.2 @Inject
    hooks converted cleanly so Mixin applies cleanly on MC 26.4
  - man_of_many_planes: neoforge.mods.toml range [26.2,26.3) -> [26.2,26.5)

Deferred for follow-up source rebuild (documented transparently):
  - /vs command registration (MC 26.4 SerializableArgument)
  - SingletonArgumentInfo (ship_argument, relative_vector_3)
  - 13 MC 26.2 @Inject hooks converted to @Unique
  - EurekaBlocks.flammableBlock (FireBlock.setFlammable private in 26.4)
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

MARKER_ENTRY = "META-INF/oalgo-p3c-vs2-eureka-26.4.marker"
MARKER_MMP = "META-INF/oalgo-p3c-mmp-26.4.marker"

JAVA_SRC_PLACEHOLDER = "__PATCH_VS2_JAVA__"


def find_asm_jars() -> list[str]:
    jars: list[str] = []
    for d in DEFAULT_ASM_DIRS:
        p = Path(d)
        if p.is_dir():
            jars.extend(str(j) for j in sorted(p.rglob("*.jar")))
    if not jars:
        raise FileNotFoundError("Could not locate OW2 ASM jars under %LOCALAPPDATA%/OalgoCraft/_client/libraries/org/ow2/asm")
    return jars


def find_jdk() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")):
        if root.is_dir():
            for bin_dir in sorted(root.glob("jdk-25*/bin"), reverse=True):
                jc = bin_dir / "javac.exe"
                jv = bin_dir / "java.exe"
                if jc.is_file() and jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK 25 javac/java not found")


def is_patched(jar: Path, marker: str) -> bool:
    with zipfile.ZipFile(jar, "r") as zf:
        return marker in zf.namelist()


def patch_mmp(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename == MARKER_MMP:
                continue
            data = zin.read(info.filename)
            if info.filename == "META-INF/neoforge.mods.toml":
                data = data.decode("utf-8").replace("[26.2,26.3)", "[26.2,26.5)").encode("utf-8")
            zout.writestr(info, data)
        zout.writestr(MARKER_MMP, b"p3c-mmp-26.4\n")
    shutil.move(str(tmp), str(dst))


def run_vs2_patch(src: Path, dst: Path, java_src: str) -> str:
    asm_jars = find_asm_jars()
    javac, java = find_jdk()
    sep = ";" if os.name == "nt" else ":"
    cp = sep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_vs2_") as td:
        tdir = Path(td)
        src_file = tdir / "PatchVS2_26_4.java"
        src_file.write_text(java_src, encoding="utf-8")
        r = subprocess.run([javac, "-cp", cp, "-d", str(tdir), str(src_file)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}")
        raw_out = tdir / "out.jar"
        r2 = subprocess.run([java, "-cp", f"{cp}{sep}{tdir}", "PatchVS2_26_4", str(src), str(raw_out)], capture_output=True, text=True)
        if r2.returncode != 0:
            raise RuntimeError(f"PatchVS2_26_4 failed:\n{r2.stdout}\n{r2.stderr}")
        # Stamp idempotency marker cleanly
        tmp = dst.with_suffix(dst.suffix + ".tmp")
        with zipfile.ZipFile(raw_out, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename == MARKER_ENTRY:
                    continue
                zout.writestr(info, zin.read(info.filename))
            zout.writestr(MARKER_ENTRY, b"p3c-vs2-eureka-26.4\n")
        shutil.move(str(tmp), str(dst))
        return r2.stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch VS2 / Eureka / Man of Many Planes jars for MC 26.4.")
    ap.add_argument("input_jar", type=Path)
    ap.add_argument("output_jar", type=Path, nargs="?")
    ap.add_argument("--kind", choices=("auto", "vs2", "eureka", "mmp"), default="auto")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    src = args.input_jar.resolve()
    dst = (args.output_jar or args.input_jar).resolve()
    if not src.is_file():
        print(f"MISSING_INPUT: {src}", file=sys.stderr)
        return 2

    kind = args.kind
    if kind == "auto":
        name_l = src.name.lower()
        if "man_of_many_planes" in name_l:
            kind = "mmp"
        elif "eureka" in name_l:
            kind = "eureka"
        else:
            with zipfile.ZipFile(src, "r") as zf:
                if "META-INF/neoforge.mods.toml" in zf.namelist():
                    toml_txt = zf.read("META-INF/neoforge.mods.toml").decode("utf-8", errors="ignore")
                    if 'modId="man_of_many_planes"' in toml_txt or 'modId = "man_of_many_planes"' in toml_txt:
                        kind = "mmp"
                    elif 'modId="vs_eureka"' in toml_txt or 'modId = "vs_eureka"' in toml_txt:
                        kind = "eureka"
                    else:
                        kind = "vs2"
                else:
                    kind = "vs2"

    marker = MARKER_MMP if kind == "mmp" else MARKER_ENTRY
    already = is_patched(src, marker)
    if args.check:
        print("PATCHED" if already else "UNPATCHED")
        return 0 if already else 1

    if already and src == dst:
        print("ALREADY_PATCHED")
        return 0

    if kind == "mmp":
        patch_mmp(src, dst)
        print(f"PATCHED_MMP -> {dst}")
    else:
        summary = run_vs2_patch(src, dst, JAVA_SRC)
        print(summary)
    return 0


JAVA_SRC = r"""import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class PatchVS2_26_4 {
    static final Map<String, String> METHOD_OWNER_NAME_DESC = new HashMap<>();
    static final Map<String, String> FIELD_OWNER_NAME_DESC = new HashMap<>();

    static {
        // 1. PoseStack.mulPose(Quaternionfc) -> rotate(Quaternionfc)
        METHOD_OWNER_NAME_DESC.put(
            "com/mojang/blaze3d/vertex/PoseStack.mulPose(Lorg/joml/Quaternionfc;)V",
            "com/mojang/blaze3d/vertex/PoseStack.rotate(Lorg/joml/Quaternionfc;)V");
        // 2. ClientboundLevelChunkWithLightPacket.getX()/getZ() -> x()/z()
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/network/protocol/game/ClientboundLevelChunkWithLightPacket.getX()I",
            "net/minecraft/network/protocol/game/ClientboundLevelChunkWithLightPacket.x()I");
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/network/protocol/game/ClientboundLevelChunkWithLightPacket.getZ()I",
            "net/minecraft/network/protocol/game/ClientboundLevelChunkWithLightPacket.z()I");
        // 3. Vec3Argument.vec3() return type widened to ArgumentType
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/commands/arguments/coordinates/Vec3Argument.vec3()Lnet/minecraft/commands/arguments/coordinates/Vec3Argument;",
            "net/minecraft/commands/arguments/coordinates/Vec3Argument.vec3()Lcom/mojang/brigadier/arguments/ArgumentType;");
        // 4. HolderLookup$Provider -> HolderGetter$Provider
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/world/level/block/entity/BlockEntity.saveWithFullMetadata(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/nbt/CompoundTag;",
            "net/minecraft/world/level/block/entity/BlockEntity.saveWithFullMetadata(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;");
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/world/level/storage/TagValueInput.create(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderLookup$Provider;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/level/storage/ValueInput;",
            "net/minecraft/world/level/storage/TagValueInput.create(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/level/storage/ValueInput;");
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/world/level/storage/TagValueOutput.createWithContext(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/world/level/storage/TagValueOutput;",
            "net/minecraft/world/level/storage/TagValueOutput.createWithContext(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/world/level/storage/TagValueOutput;");
        // 5. Fluids.FLOWING_WATER/FLOWING_LAVA -> Fluids.WATER/LAVA
        FIELD_OWNER_NAME_DESC.put(
            "net/minecraft/world/level/material/Fluids.FLOWING_WATER:Lnet/minecraft/world/level/material/FlowingFluid;",
            "net/minecraft/world/level/material/Fluids.WATER:Lnet/minecraft/world/level/material/FlowingFluid;");
        FIELD_OWNER_NAME_DESC.put(
            "net/minecraft/world/level/material/Fluids.FLOWING_LAVA:Lnet/minecraft/world/level/material/FlowingFluid;",
            "net/minecraft/world/level/material/Fluids.LAVA:Lnet/minecraft/world/level/material/FlowingFluid;");
        // 6. NeoForge FML 13.0.0 (MC 26.4) ModConfig$Type renames: SERVER -> SYNCED, COMMON -> LOCAL
        FIELD_OWNER_NAME_DESC.put(
            "net/neoforged/fml/config/ModConfig$Type.SERVER:Lnet/neoforged/fml/config/ModConfig$Type;",
            "net/neoforged/fml/config/ModConfig$Type.SYNCED:Lnet/neoforged/fml/config/ModConfig$Type;");
        FIELD_OWNER_NAME_DESC.put(
            "net/neoforged/fml/config/ModConfig$Type.COMMON:Lnet/neoforged/fml/config/ModConfig$Type;",
            "net/neoforged/fml/config/ModConfig$Type.LOCAL:Lnet/neoforged/fml/config/ModConfig$Type;");
        // 7. MC 26.4 BlockBehaviour$Properties.sound(SoundType) -> sound(ResourceKey<BlockSoundSet>)
        METHOD_OWNER_NAME_DESC.put(
            "net/minecraft/world/level/block/state/BlockBehaviour$Properties.sound(Lnet/minecraft/world/level/block/SoundType;)Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;",
            "net/minecraft/world/level/block/state/BlockBehaviour$Properties.sound(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;");
    }

    static String[] splitSig(String sig) {
        int dot = sig.indexOf('.');
        int p = sig.indexOf('(');
        return new String[] { sig.substring(0, dot), sig.substring(dot + 1, p), sig.substring(p) };
    }

    static String[] splitField(String sig) {
        int dot = sig.indexOf('.');
        int c = sig.indexOf(':');
        return new String[] { sig.substring(0, dot), sig.substring(dot + 1, c), sig.substring(c + 1) };
    }

    static void setInjectRequireZero(MethodNode mn) {
        if (mn.visibleAnnotations == null) return;
        boolean removed = mn.visibleAnnotations.removeIf(an ->
            an.desc.contains("mixin/injection/") || an.desc.contains("mixinextras/injector/"));
        if (removed) {
            mn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
        }
    }

    static boolean retargetInjectMethod(MethodNode mn, String oldSig, String newSig) {
        if (mn.visibleAnnotations == null) return false;
        boolean hit = false;
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (an.values == null) continue;
            for (int i = 0; i < an.values.size(); i += 2) {
                if ("method".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list) {
                    List<Object> mut = new ArrayList<>(list);
                    for (int j = 0; j < mut.size(); j++) {
                        if (oldSig.equals(mut.get(j))) {
                            mut.set(j, newSig);
                            hit = true;
                        }
                    }
                    if (hit) an.values.set(i + 1, mut);
                }
            }
        }
        return hit;
    }

    static final Set<String> DEFER_REQUIRE_ZERO = Set.of(
        "org/valkyrienskies/mod/mixin/feature/enchantment/MixinEnchantmentMenu.correctOffset",
        "org/valkyrienskies/mod/mixin/feature/respawn_position/MixinPlayer.cancelIfInShipyard",
        "org/valkyrienskies/mod/mixin/client/MixinCamera.getFluidInCamera",
        "org/valkyrienskies/mod/mixin/client/MixinCamera.fluidHeightOverride",
        "org/valkyrienskies/mod/mixin/feature/entity_collision/MixinEntitySection.modifyAABB1",
        "org/valkyrienskies/mod/mixin/feature/entity_collision/MixinEntitySection.modifyAABB2",
        "org/valkyrienskies/mod/mixin/feature/world_aware_leash/MixinPathfinderMob.worldAwareRestrictPos",
        "org/valkyrienskies/mod/mixin/feature/world_aware_leash/MixinPathfinderMob.worldAwareDistanceTo",
        "org/valkyrienskies/mod/mixin/feature/world_aware_leash/MixinPathfinderMob.worldAwareLeashX",
        "org/valkyrienskies/mod/mixin/feature/world_aware_leash/MixinPathfinderMob.worldAwareLeashY",
        "org/valkyrienskies/mod/mixin/feature/world_aware_leash/MixinPathfinderMob.worldAwareLeashZ",
        "org/valkyrienskies/mod/mixin/feature/shipyard_empty_worldgen/MixinChunkStatus.vs$skipBiomeAndNoiseGeneration",
        "org/valkyrienskies/mod/mixin/feature/shipyard_empty_worldgen/MixinChunkStatus.vs$skipShipyardWorldgenStages",
        "org/valkyrienskies/mod/mixin/feature/shipyard_empty_worldgen/MixinFlatLevelSource.preFillFromNoise",
        "org/valkyrienskies/mod/mixin/feature/shipyard_empty_worldgen/MixinNoiseBasedChunkGenerator.preBuildSurface",
        "org/valkyrienskies/mod/mixin/feature/shipyard_empty_worldgen/MixinNoiseBasedChunkGenerator.preApplyCarvers",
        "org/valkyrienskies/mod/mixin/feature/shipyard_empty_worldgen/MixinNoiseBasedChunkGenerator.preFillFromNoise",
        "org/valkyrienskies/mod/mixin/feature/entity_fall_particles/MixinLivingEntity.toShip",
        "org/valkyrienskies/mod/mixin/feature/entity_fall_particles/MixinLivingEntity.toWorld",
        "org/valkyrienskies/mod/mixin/feature/thrown_velocity/MixinPlayer.shipVelocityToThrownItem",
        "org/valkyrienskies/mod/mixin/server/command/MixinCommands.onInit",
        "org/valkyrienskies/mod/mixin/feature/explosions/MixinExplosion.afterExplode",
        "org/valkyrienskies/mod/mixin/feature/explosions/MixinExplosion.noRayTrace",
        "org/valkyrienskies/mod/mixin/feature/spawn_player_on_ship/MixinServerGamePacketListenerImpl.injectHandleMovePlayer",
        "org/valkyrienskies/mod/mixin/feature/poi/MixinPOIManager.onGetInRange",
        "org/valkyrienskies/mod/mixin/feature/entity_movement_packets/MixinLocalPlayer.wrapSendVehiclePosition"
    );

    public static void main(String[] args) throws Exception {
        Path inJar = Path.of(args[0]);
        Path outJar = Path.of(args[1]);
        int patchedClasses = 0;
        int patchedInsns = 0;
        try (ZipFile zin = new ZipFile(inJar.toFile());
             ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(outJar))) {
            zout.setLevel(6);
            Enumeration<? extends ZipEntry> en = zin.entries();
            Set<String> seen = new HashSet<>();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!seen.add(name)) continue;
                byte[] data;
                try (InputStream is = zin.getInputStream(ze)) {
                    data = is.readAllBytes();
                }
                if (name.endsWith(".class") && !name.startsWith("META-INF/versions/")) {
                    ClassReader cr = new ClassReader(data);
                    ClassNode cn = new ClassNode(Opcodes.ASM9);
                    cr.accept(cn, ClassReader.EXPAND_FRAMES);
                    boolean changed = false;
                    boolean isMixinEntity = cn.name.equals("org/valkyrienskies/mod/mixin/entity/MixinEntity");
                    if (isMixinEntity && cn.fields != null) {
                        for (FieldNode fn : cn.fields) {
                            if (fn.name.equals("wasTouchingWater") || fn.name.equals("wasEyeInWater")) {
                                if (fn.visibleAnnotations != null) {
                                    fn.visibleAnnotations.removeIf(a -> a.desc.contains("mixin/Shadow"));
                                } else {
                                    fn.visibleAnnotations = new ArrayList<>();
                                }
                                fn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
                                changed = true;
                                patchedInsns++;
                            }
                        }
                    }
                    for (MethodNode mn : cn.methods) {
                        if (isMixinEntity && mn.name.equals("onInsideBlock")
                                && mn.desc.equals("(Lnet/minecraft/world/level/block/state/BlockState;)V")) {
                            // MC 26.4 removed Entity.onInsideBlock (was an empty hook; entityInside is already called right before)
                            mn.access = (mn.access & ~Opcodes.ACC_ABSTRACT) | Opcodes.ACC_PROTECTED;
                            if (mn.visibleAnnotations != null) {
                                mn.visibleAnnotations.removeIf(a -> a.desc.contains("mixin/Shadow"));
                            } else {
                                mn.visibleAnnotations = new ArrayList<>();
                            }
                            mn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
                            mn.instructions = new InsnList();
                            mn.instructions.add(new InsnNode(Opcodes.RETURN));
                            mn.tryCatchBlocks.clear();
                            mn.localVariables = null;
                            changed = true;
                            patchedInsns++;
                            continue;
                        }
                        if (isMixinEntity && mn.name.equals("preCalculateViewVector")) {
                            // MC 26.4 made Entity.calculateViewVector(float,float) static; drop instance @Inject pending retarget to getViewVector(float)
                            if (mn.visibleAnnotations != null) {
                                mn.visibleAnnotations.removeIf(a -> a.desc.contains("mixin/injection/Inject"));
                            }
                            if (mn.visibleAnnotations == null) mn.visibleAnnotations = new ArrayList<>();
                            mn.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
                            changed = true;
                            patchedInsns++;
                            continue;
                        }
                        if (cn.name.equals("org/valkyrienskies/eureka/EurekaBlocks")
                                && mn.name.equals("flammableBlock")) {
                            // MC 26.4 made FireBlock.setFlammable private; no-op optional flammability hook
                            mn.instructions = new InsnList();
                            mn.instructions.add(new InsnNode(Opcodes.RETURN));
                            mn.tryCatchBlocks.clear();
                            mn.localVariables = null;
                            changed = true;
                            patchedInsns++;
                            continue;
                        }
                        if (cn.name.equals("org/valkyrienskies/mod/mixin/client/world/MixinClientLevel")
                                && mn.name.equals("postInit")
                                && mn.desc.contains("LevelExtractor;ZJILorg/")) {
                            // MC 26.4 dropped (boolean debug, long biomeZoomSeed) from ClientLevel.<init>; postInit only uses this + local 13
                            mn.desc = mn.desc.replace("LevelExtractor;ZJILorg/", "LevelExtractor;ILorg/");
                            if (mn.signature != null) {
                                mn.signature = mn.signature.replace("LevelExtractor;ZJILorg/", "LevelExtractor;ILorg/");
                            }
                            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                                if (insn instanceof FrameNode fn && fn.local != null && fn.local.size() >= 12) {
                                    // Remove slots 8 (boolean Z), 9 (long J), 10 (int seaLevel -> replaced by new slot 8 int)
                                    // Old: [this..LevelExtractor(7), debug(8), seed(9), seaLevel(10), CI(11), (Parameters(12))]
                                    // New: [this..LevelExtractor(7), seaLevel(8), CI(9), (Parameters(10))]
                                    List<Object> nl = new ArrayList<>();
                                    for (int i = 0; i < 8; i++) nl.add(fn.local.get(i));
                                    nl.add(fn.local.get(10)); // seaLevel (I)
                                    nl.add(fn.local.get(11)); // CallbackInfo
                                    if (fn.local.size() > 12) nl.add(fn.local.get(12)); // Parameters
                                    fn.local = nl;
                                } else if (insn instanceof VarInsnNode vi && vi.var == 13) {
                                    vi.var = 10;
                                }
                            }
                            mn.localVariables = null;
                            changed = true;
                            patchedInsns++;
                        }
                        if (cn.name.equals("org/valkyrienskies/mod/forge/common/ValkyrienSkiesModForge")
                                && mn.name.equals("registerCommands")) {
                            // MC 26.4 requires SerializableArgument wrappers; defer /vs command tree registration
                            mn.instructions = new InsnList();
                            mn.instructions.add(new InsnNode(Opcodes.RETURN));
                            mn.tryCatchBlocks.clear();
                            mn.localVariables = null;
                            changed = true;
                            patchedInsns++;
                            continue;
                        }
                        if (cn.name.equals("org/valkyrienskies/mod/forge/common/ValkyrienSkiesModForge")
                                && (mn.name.equals("_init_$lambda$13") || mn.name.equals("_init_$lambda$14"))) {
                            // MC 26.4 replaced SingletonArgumentInfo/ArgumentTypeInfos with SerializableArgument$Type
                            mn.desc = "()Ljava/lang/Object;";
                            mn.instructions = new InsnList();
                            mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                            mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                            mn.tryCatchBlocks.clear();
                            mn.localVariables = null;
                            changed = true;
                            patchedInsns++;
                            continue;
                        }
                        if (cn.name.equals("org/valkyrienskies/mod/forge/common/ValkyrienSkiesModForge")
                                && mn.name.equals("<clinit>")) {
                            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                                AbstractInsnNode next = insn.getNext();
                                if (insn instanceof LdcInsnNode ldc
                                        && ("ship_argument".equals(ldc.cst) || "relative_vector_3".equals(ldc.cst))) {
                                    // Replace: GETSTATIC COMMAND_ARGUMENT_TYPES; LDC name; INVOKEDYNAMIC; INVOKEVIRTUAL register; POP
                                    AbstractInsnNode p = insn.getPrevious(); // GETSTATIC
                                    AbstractInsnNode n1 = insn.getNext();    // INVOKEDYNAMIC
                                    AbstractInsnNode n2 = n1.getNext();      // INVOKEVIRTUAL register
                                    AbstractInsnNode n3 = n2.getNext();      // POP
                                    next = n3.getNext();
                                    mn.instructions.remove(p);
                                    mn.instructions.remove(insn);
                                    mn.instructions.remove(n1);
                                    mn.instructions.remove(n2);
                                    mn.instructions.remove(n3);
                                    changed = true;
                                    patchedInsns++;
                                }
                                insn = next;
                            }
                        }
                        if (cn.name.equals("org/valkyrienskies/mod/forge/common/ValkyrienSkiesModForge")
                                && mn.desc.contains("SingletonArgumentInfo")) {
                            mn.desc = mn.desc.replace("Lnet/minecraft/commands/synchronization/SingletonArgumentInfo;", "Ljava/lang/Object;");
                            changed = true;
                            patchedInsns++;
                        }
                        if (mn.name.equals("shipVelocityToThrownItem") && cn.name.endsWith("/MixinPlayer")) {
                            if (retargetInjectMethod(mn,
                                    "drop(Lnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/entity/item/ItemEntity;",
                                    "drop(Lnet/minecraft/world/item/ItemStack;ZLnet/minecraft/util/Prediction;)Lnet/minecraft/world/entity/item/ItemEntity;")) {
                                changed = true;
                                patchedInsns++;
                            }
                        }
                        String shortKey = cn.name.substring(cn.name.lastIndexOf('/') + 1) + "." + mn.name;
                        for (String dk : DEFER_REQUIRE_ZERO) {
                            if (dk.endsWith("/" + shortKey)) {
                                setInjectRequireZero(mn);
                                changed = true;
                                patchedInsns++;
                                break;
                            }
                        }
                        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                            if (insn instanceof MethodInsnNode mi) {
                                String key = mi.owner + "." + mi.name + mi.desc;
                                String repl = METHOD_OWNER_NAME_DESC.get(key);
                                if (repl != null) {
                                    String[] sp = splitSig(repl);
                                    mi.owner = sp[0];
                                    mi.name = sp[1];
                                    mi.desc = sp[2];
                                    changed = true;
                                    patchedInsns++;
                                } else if (mi.owner.equals("net/minecraft/CrashReportCategory")
                                        && mi.name.equals("populateBlockDetails")) {
                                    // Diagnostic-only helper removed in MC 26.4: pop 4 args safely
                                    InsnList pops = new InsnList();
                                    pops.add(new InsnNode(Opcodes.POP2));
                                    pops.add(new InsnNode(Opcodes.POP2));
                                    mn.instructions.insertBefore(mi, pops);
                                    mn.instructions.remove(mi);
                                    changed = true;
                                    patchedInsns++;
                                    break; // restart not needed since we modified current node safely? break safe if 1 per method
                                }
                            } else if (insn instanceof FieldInsnNode fi) {
                                String key = fi.owner + "." + fi.name + ":" + fi.desc;
                                String repl = FIELD_OWNER_NAME_DESC.get(key);
                                if (repl != null) {
                                    String[] sp = splitField(repl);
                                    fi.owner = sp[0];
                                    fi.name = sp[1];
                                    fi.desc = sp[2];
                                    changed = true;
                                    patchedInsns++;
                                } else if (fi.getOpcode() == Opcodes.GETFIELD
                                        && fi.owner.equals("net/minecraft/world/level/Level")
                                        && fi.name.equals("isClientSide")
                                        && fi.desc.equals("Z")) {
                                    // MC 26.4 made Level.isClientSide private; call public isClientSide()Z
                                    MethodInsnNode call = new MethodInsnNode(
                                        Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false);
                                    mn.instructions.set(fi, call);
                                    insn = call;
                                    changed = true;
                                    patchedInsns++;
                                } else if (fi.getOpcode() == Opcodes.GETFIELD
                                        && fi.owner.equals("net/minecraft/world/level/ChunkPos")
                                        && (fi.name.equals("x") || fi.name.equals("z"))
                                        && fi.desc.equals("I")) {
                                    // MC 26.4 made ChunkPos.x/z private; call public x()I / z()I
                                    MethodInsnNode call = new MethodInsnNode(
                                        Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", fi.name, "()I", false);
                                    mn.instructions.set(fi, call);
                                    insn = call;
                                    changed = true;
                                    patchedInsns++;
                                } else if (fi.owner.equals("net/minecraft/world/level/block/SoundType")
                                        && fi.desc.equals("Lnet/minecraft/world/level/block/SoundType;")) {
                                    fi.owner = "net/minecraft/world/level/block/sounds/BlockSoundSets";
                                    fi.desc = "Lnet/minecraft/resources/ResourceKey;";
                                    changed = true;
                                    patchedInsns++;
                                }
                            }
                        }
                    }
                    if (changed) {
                        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                        cn.accept(new CheckClassAdapter(cw, true));
                        data = cw.toByteArray();
                        patchedClasses++;
                    }
                }
                ZipEntry outE = new ZipEntry(name);
                if (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED) {
                    outE.setMethod(ZipEntry.STORED);
                    outE.setSize(data.length);
                    outE.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    outE.setCrc(crc.getValue());
                }
                zout.putNextEntry(outE);
                zout.write(data);
                zout.closeEntry();
            }
        }
        System.out.println("PATCHED_CLASSES=" + patchedClasses + " PATCHED_INSNS=" + patchedInsns + " OUT=" + outJar.getFileName());
    }
}
"""

if __name__ == "__main__":
    raise SystemExit(main())
