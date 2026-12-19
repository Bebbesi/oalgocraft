#!/usr/bin/env python3
"""Swarm Phase 2t JEI BeeRenderer, SkinLayers3D, and Distant Horizons ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing 3 client bugs from
live Minecraft 26.4 / NeoForge playtest logs:

1. `productivebees-26.4-13.13.0.jar`
   - `cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer.render`:
     Called `EntityRenderDispatcher.extractEntity(entity, 1.0f)` on cached,
     unspawned JEI `Bee` entities whose `Entity.id == 0`. In MC 26.4,
     `Entity.getId()` throws `IllegalStateException: Tried to access entity ID
     before ID assignment` (crashing JEI on page flip via
     `ItemModelResolver.updateForLiving`).
   - Adds synthetic helper `oalgo$ensureEntityId(Entity)` (`try { e.getId(); }
     catch (IllegalStateException ignored) { e.setId(-1); }`) and invokes it on
     the cached entity immediately before `EntityRenderDispatcher.extractEntity`.
2. `skinlayers3d-neoforge-1.12.0-mc26.4.jar`
   - `dev/tr7zw/skinlayers/SkinTextureLoader.loadSkin(GameProfile)`:
     Passed `sessionService.getPackedTextures(profile)` directly into
     `sessionService.unpackTextures(...)` without checking for `null` on
     offline/untextured profiles, throwing `NullPointerException: packedTextures
     is null`. Note that `SkinUtil.lambda$getTexture$0` inserts the future's
     result directly into a Guava `Cache` (which rejects `null` values).
   - Guards `packedTextures == null`, `textures == null`, and
     `textures.skin() == null`, returning an incomplete
     `new CompletableFuture<>()` so neither `unpackTextures` nor Guava
     `Cache.put(id, null)` throws.
3. `DistantHorizons-3.4.1-26.4-fabric-neoforge.jar`
   - `com/seibel/distanthorizons/common/wrappers/block/TintWithoutLevelOverrider.getBlockEntity`:
     Threw `UnsupportedOperationException` when block-color providers such as
     Amendments' `BrewingStandColor.colorInWorld` (which handles `null` cleanly
     via `instanceof BrewingStandBlockEntity`) queried it for block-entity tint.
   - Replaces the throw body with `return null;`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`,
explicit `F_NEW` frames, `CheckClassAdapter` + `BasicVerifier`), `ZIP_DEFLATED`
level 6 preserving `ZipEntry.STORED` entries and directories, verifies 0
duplicate ZIP entries + full CRC before `8x500ms` atomic replace, and checks
`testzip()`.

Usage:
    python port/tools/patch_swarm_p2t_jei_dh_fixes_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2t_jei_dh_fixes_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

PB_JAR = "productivebees-26.4-13.13.0.jar"
SL_JAR = "skinlayers3d-neoforge-1.12.0-mc26.4.jar"
DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"

TARGETS: tuple[tuple[str, str, str], ...] = (
    ("pb", PB_JAR, "cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer.class"),
    ("sl", SL_JAR, "dev/tr7zw/skinlayers/SkinTextureLoader.class"),
    ("dh", DH_JAR, "com/seibel/distanthorizons/common/wrappers/block/TintWithoutLevelOverrider.class"),
)

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchP2tJeiDhFixes {
    private static final String PB_CLS = "cy/jdkdigital/productivebees/client/render/ingredient/BeeRenderer";
    private static final String PB_HELPER = "oalgo$ensureEntityId";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ERD = "net/minecraft/client/renderer/entity/EntityRenderDispatcher";
    private static final String EXTRACT_DESC =
        "(Lnet/minecraft/world/entity/Entity;F)Lnet/minecraft/client/renderer/entity/state/EntityRenderState;";

    private static final String SL_CLS = "dev/tr7zw/skinlayers/SkinTextureLoader";
    private static final String SL_DESC =
        "(Lcom/mojang/authlib/GameProfile;)Ljava/util/concurrent/CompletableFuture;";
    private static final String SESSION_SVC = "com/mojang/authlib/minecraft/SessionService";
    private static final String PROFILE_TEXTURES = "com/mojang/authlib/minecraft/MinecraftProfileTextures";
    private static final String PROFILE_TEXTURE = "com/mojang/authlib/minecraft/MinecraftProfileTexture";
    private static final String CF = "java/util/concurrent/CompletableFuture";

    private static final String DH_CLS = "com/seibel/distanthorizons/common/wrappers/block/TintWithoutLevelOverrider";
    private static final String DH_DESC =
        "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;";

    private static ClassNode readClass(byte[] data) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndCheck(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                    "ASM BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(),
                    ex
                );
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static void patchProductiveBees(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode render = findMethod(
            cn,
            "render",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II"
            + "Lcy/jdkdigital/productivebees/common/crafting/ingredient/BeeIngredient;"
            + "Lnet/minecraft/client/Minecraft;)V"
        );
        if (render == null) {
            throw new IllegalStateException("Missing BeeRenderer.render(GuiGraphicsExtractor, int, int, BeeIngredient, Minecraft)");
        }
        if (findMethod(cn, PB_HELPER, "(L" + ENTITY + ";)V") != null) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH BeeRenderer.render missing entity ID assignment before extractEntity");
            System.exit(2);
        }

        MethodInsnNode extractCall = null;
        for (AbstractInsnNode insn = render.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals(ERD)
                    && mi.name.equals("extractEntity")
                    && mi.desc.equals(EXTRACT_DESC)) {
                extractCall = mi;
                break;
            }
        }
        if (extractCall == null) {
            throw new IllegalStateException("Could not find EntityRenderDispatcher.extractEntity in BeeRenderer.render");
        }

        // Add synthetic helper: try { entity.getId(); } catch (IllegalStateException e) { entity.setId(-1); }
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            PB_HELPER,
            "(L" + ENTITY + ";)V",
            null,
            null
        );
        InsnList hil = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();

        hil.add(lStart);
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getId", "()I", false));
        hil.add(new InsnNode(Opcodes.POP));
        hil.add(lEnd);
        hil.add(new JumpInsnNode(Opcodes.GOTO, lDone));

        hil.add(lCatch);
        hil.add(new FrameNode(
            Opcodes.F_NEW,
            1, new Object[] { ENTITY },
            1, new Object[] { "java/lang/IllegalStateException" }
        ));
        hil.add(new InsnNode(Opcodes.POP));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new InsnNode(Opcodes.ICONST_M1));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "setId", "(I)V", false));

        hil.add(lDone);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { ENTITY }, 0, new Object[0]));
        hil.add(new InsnNode(Opcodes.RETURN));

        helper.instructions = hil;
        helper.tryCatchBlocks = new ArrayList<>();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/IllegalStateException"));
        helper.maxStack = 2;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        // Call oalgo$ensureEntityId(entity) on slot 5 right before EntityRenderDispatcher.extractEntity
        // Find the `aload 7` pushing `erd` before `extractEntity` (actually slot 5 is `entity` - insert before `aload 7`).
        AbstractInsnNode insertBefore = extractCall;
        AbstractInsnNode prev = extractCall.getPrevious();
        while (prev != null) {
            if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                // Keep stepping back one more to `aload 7`
                AbstractInsnNode p2 = prev.getPrevious();
                if (p2 instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD) {
                    insertBefore = p2;
                } else {
                    insertBefore = prev;
                }
                break;
            }
            prev = prev.getPrevious();
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 5));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PB_CLS, PB_HELPER, "(L" + ENTITY + ";)V", false));
        render.instructions.insertBefore(insertBefore, call);

        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED BeeRenderer.render -> oalgo$ensureEntityId(entity) before extractEntity");
    }

    private static void patchSkinLayers(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode m = findMethod(cn, "loadSkin", SL_DESC);
        if (m == null) {
            throw new IllegalStateException("Missing SkinTextureLoader.loadSkin(GameProfile)");
        }
        // Check if already patched: contains `new java/util/concurrent/CompletableFuture`
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(CF)) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH SkinTextureLoader.loadSkin missing null guards for packedTextures/textures/skin");
            System.exit(2);
        }

        MethodInsnNode getPacked = null;
        MethodInsnNode unpack = null;
        MethodInsnNode getSkin = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.owner.equals(SESSION_SVC) && mi.name.equals("getPackedTextures")) {
                    getPacked = mi;
                } else if (mi.owner.equals(SESSION_SVC) && mi.name.equals("unpackTextures")) {
                    unpack = mi;
                } else if (mi.owner.equals(PROFILE_TEXTURES) && mi.name.equals("skin")) {
                    getSkin = mi;
                }
            }
        }
        if (getPacked == null || unpack == null || getSkin == null) {
            throw new IllegalStateException("Unexpected SkinTextureLoader.loadSkin bytecode shape");
        }

        // Guard 1: right after `getPackedTextures` -> `astore 1`
        AbstractInsnNode packedStore = getPacked.getNext();
        if (!(packedStore instanceof VarInsnNode vi1 && vi1.getOpcode() == Opcodes.ASTORE && vi1.var == 1)) {
            throw new IllegalStateException("Expected ASTORE 1 after getPackedTextures");
        }
        // Guard 2: right after `unpackTextures` -> `astore 2`
        AbstractInsnNode texStore = unpack.getNext();
        if (!(texStore instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ASTORE && vi2.var == 2)) {
            throw new IllegalStateException("Expected ASTORE 2 after unpackTextures");
        }

        // Replace body cleanly keeping exact same semantics when non-null:
        //   Property packed = Minecraft.getInstance().services().sessionService().getPackedTextures(profile);
        //   if (packed == null) return new CompletableFuture<>();
        //   MinecraftProfileTextures tex = Minecraft.getInstance().services().sessionService().unpackTextures(packed);
        //   if (tex == null) return new CompletableFuture<>();
        //   MinecraftProfileTexture skin = tex.skin();
        //   if (skin == null) return new CompletableFuture<>();
        //   return loadTexture(skin);
        String mc = "net/minecraft/client/Minecraft";
        String services = "net/minecraft/server/Services";
        String prop = "com/mojang/authlib/properties/Property";

        InsnList il = new InsnList();
        LabelNode lPackedOk = new LabelNode();
        LabelNode lTexOk = new LabelNode();
        LabelNode lSkinOk = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mc, "services", "()L" + services + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, services, "sessionService", "()L" + SESSION_SVC + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, SESSION_SVC, "getPackedTextures",
            "(Lcom/mojang/authlib/GameProfile;)L" + prop + ";", true
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lPackedOk));
        il.add(new TypeInsnNode(Opcodes.NEW, CF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CF, "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lPackedOk);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            2, new Object[] { "com/mojang/authlib/GameProfile", prop },
            0, new Object[0]
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mc, "services", "()L" + services + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, services, "sessionService", "()L" + SESSION_SVC + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, SESSION_SVC, "unpackTextures",
            "(L" + prop + ";)L" + PROFILE_TEXTURES + ";", true
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lTexOk));
        il.add(new TypeInsnNode(Opcodes.NEW, CF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CF, "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lTexOk);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            3, new Object[] { "com/mojang/authlib/GameProfile", prop, PROFILE_TEXTURES },
            0, new Object[0]
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, PROFILE_TEXTURES, "skin",
            "()L" + PROFILE_TEXTURE + ";", false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSkinOk));
        il.add(new TypeInsnNode(Opcodes.NEW, CF));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CF, "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lSkinOk);
        il.add(new FrameNode(
            Opcodes.F_NEW,
            4, new Object[] { "com/mojang/authlib/GameProfile", prop, PROFILE_TEXTURES, PROFILE_TEXTURE },
            0, new Object[0]
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, SL_CLS, "loadTexture",
            "(L" + PROFILE_TEXTURE + ";)L" + CF + ";", false
        ));
        il.add(new InsnNode(Opcodes.ARETURN));

        m.instructions = il;
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = new ArrayList<>();
        m.maxStack = 2;
        m.maxLocals = 4;

        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED SkinTextureLoader.loadSkin -> null-safe incomplete CompletableFuture");
    }

    private static void patchDistantHorizons(boolean checkOnly, Path inPath, Path outPath) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(inPath));
        MethodNode m = findMethod(cn, "getBlockEntity", DH_DESC);
        if (m == null) {
            throw new IllegalStateException("Missing TintWithoutLevelOverrider.getBlockEntity(BlockPos)");
        }
        boolean throwsUoe = false;
        boolean returnsNull = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals("java/lang/UnsupportedOperationException")) {
                throwsUoe = true;
            }
            if (insn.getOpcode() == Opcodes.ACONST_NULL) {
                returnsNull = true;
            }
        }
        if (returnsNull && !throwsUoe) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (checkOnly) {
            System.out.println("NEEDS_PATCH TintWithoutLevelOverrider.getBlockEntity throws UnsupportedOperationException");
            System.exit(2);
        }
        if (!throwsUoe) {
            throw new IllegalStateException("Unexpected TintWithoutLevelOverrider.getBlockEntity bytecode");
        }

        InsnList il = new InsnList();
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.instructions = il;
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = new ArrayList<>();
        m.maxStack = 1;
        m.maxLocals = 2;

        Files.write(outPath, writeAndCheck(cn));
        System.out.println("PATCHED TintWithoutLevelOverrider.getBlockEntity -> return null");
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: PatchP2tJeiDhFixes <check|apply> <pb|sl|dh> <inClass> <outClass>");
            System.exit(1);
        }
        boolean checkOnly = "check".equals(args[0]);
        String key = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        switch (key) {
            case "pb" -> patchProductiveBees(checkOnly, inPath, outPath);
            case "sl" -> patchSkinLayers(checkOnly, inPath, outPath);
            case "dh" -> patchDistantHorizons(checkOnly, inPath, outPath);
            default -> throw new IllegalArgumentException("Unknown target: " + key);
        }
    }
}
"""


def find_executable(env_var: str, candidates: tuple[str, ...], fallback_name: str) -> str:
    val = os.environ.get(env_var)
    if val and Path(val).is_file():
        return val
    for c in candidates:
        if Path(c).is_file():
            return c
    which = shutil.which(fallback_name)
    if which:
        return which
    raise FileNotFoundError(f"Could not find {fallback_name} (set {env_var})")


def find_asm_jars(asm_dir_arg: str | None) -> list[str]:
    roots: list[str] = []
    if asm_dir_arg:
        roots.append(asm_dir_arg)
    if os.environ.get("ASM_DIR"):
        roots.append(os.environ["ASM_DIR"])
    roots.extend(DEFAULT_ASM_ROOTS)

    wanted = ("asm", "asm-tree", "asm-util", "asm-analysis")
    for root_s in roots:
        root = Path(root_s)
        if not root.is_dir():
            continue
        found: list[str] = []
        for name in wanted:
            matches = sorted(root.glob(f"{name}/*/{name}-*.jar"))
            if not matches:
                matches = sorted(root.glob(f"{name}-*.jar"))
            if matches:
                found.append(str(matches[-1]))
        if len(found) == len(wanted):
            return found
    raise FileNotFoundError(
        "Could not locate OW2 ASM jars (asm, asm-tree, asm-util, asm-analysis). "
        "Pass --asm-dir <path>."
    )


def compile_helper(tmp_dir: Path, asm_jars: list[str]) -> tuple[str, str]:
    javac = find_executable("JAVAC", DEFAULT_JAVAC_CANDIDATES, "javac")
    java = find_executable("JAVA", DEFAULT_JAVA_CANDIDATES, "java")
    src = tmp_dir / "PatchP2tJeiDhFixes.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    cls_dir = tmp_dir / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(asm_jars)
    res = subprocess.run(
        [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(cls_dir), str(src)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            "Failed to compile PatchP2tJeiDhFixes.java:\n"
            + res.stderr.decode("utf-8", errors="replace")
        )
    return java, os.pathsep.join([str(cls_dir), *asm_jars])


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        last_err: Exception | None = None
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        assert last_err is not None
        raise last_err
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    t0 = time.monotonic()
    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 1
    asm_jars = find_asm_jars(asm_dir)
    problems = 0
    with tempfile.TemporaryDirectory(prefix="oalgo_p2t_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        for key, jar_name, entry_name in TARGETS:
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                print(f"MISSING {jar_name}")
                problems += 1
                continue
            with zipfile.ZipFile(jar_path, "r") as zf:
                if entry_name not in zf.namelist():
                    print(f"MISSING_ENTRY {jar_name} :: {entry_name}")
                    problems += 1
                    continue
                raw = zf.read(entry_name)
            in_cls = tmp / f"{key}.in.class"
            out_cls = tmp / f"{key}.out.class"
            in_cls.write_bytes(raw)
            res = subprocess.run(
                [java, "-cp", cp, "PatchP2tJeiDhFixes", mode, key, str(in_cls), str(out_cls)],
                capture_output=True,
            )
            stdout = res.stdout.decode("utf-8", errors="replace").strip()
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            if mode == "check":
                if res.returncode == 0 and stdout == "ALREADY_PATCHED":
                    print(f"OK {jar_name} :: {entry_name}")
                else:
                    print(f"FAIL {jar_name} :: {entry_name} ({stdout or stderr or f'rc={res.returncode}'})")
                    problems += 1
            else:
                if res.returncode != 0:
                    print(f"ERROR {jar_name} :: {entry_name} ({stderr or stdout})")
                    return 1
                if stdout == "ALREADY_PATCHED":
                    print(f"ALREADY_PATCHED {jar_name} :: {entry_name}")
                else:
                    rewrite_jar_atomic(jar_path, {entry_name: out_cls.read_bytes()})
                    print(f"PATCHED {jar_name} :: {entry_name} ({stdout})")
    dt = time.monotonic() - t0
    if mode == "check":
        print(f"Checked {len(TARGETS)} jars: {problems} problem(s) ({dt:.2f}s).")
        return 0 if problems == 0 else 1
    print(f"Apply complete across {len(TARGETS)} jars ({dt:.2f}s).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or check Phase 2t JEI/SkinLayers/DH fixes (MC 26.4).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Apply patches to jars in MODS_DIR")
    group.add_argument("--check", metavar="MODS_DIR", help="Check whether jars in MODS_DIR are patched")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    args = parser.parse_args(argv)
    if args.apply:
        return run("apply", Path(args.apply), args.asm_dir)
    return run("check", Path(args.check), args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
