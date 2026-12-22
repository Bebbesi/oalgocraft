#!/usr/bin/env python3
"""p3t fix: TaCZ 1st-person left arm stays stuck raised after switching from 3rd person to 1st person.

Root cause (v1.0.15 / v1.0.16 client playtest):
  In MC 26.4, com.tacz.guns.util.RenderHelper.renderFirstPersonArm(LocalPlayer, HumanoidArm,
  PoseStack, int, MultiBufferSource) previously saved and restored PlayerModelRenderState around
  submitLeftHand/submitRightHand. When switching back from 3rd person (where TaCZ's third-person
  aim/hold animation posed the PlayerModel arms), restoring the stale 3rd-person arm pose left
  the 1st-person left arm stuck raised.

Fix (idempotent, OW2 ASM 9.x):
  Add private static RenderHelper.resetArmPart(ModelPart, boolean) and rewrite the 5-arg
  RenderHelper.renderFirstPersonArm to drop the PlayerModelRenderState save/restore and instead
  explicitly reset leftArm, leftSleeve, rightArm, and rightSleeve (resetPose(), scale=1.0F,
  visible=!player.isSpectator(), skipDraw=false) before calling submitRightHand/submitLeftHand
  inside AnimationRenderContext.hand(player). Preserves all META-INF/jarjar/*.jar entries as
  ZIP_STORED and leaves all other classes (including OalgoLazyTabList) untouched.

Usage:
  python -B patch_swarm_p3t_tacz_first_person_arm_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_tacz_first_person_arm_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

HELPER = "PatchTaczFirstPersonArm"
MARKERS = {"com/tacz/guns/util/RenderHelper.class"}
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTaczFirstPersonArm {
    static final String RH = "com/tacz/guns/util/RenderHelper";
    static final String LP = "net/minecraft/client/player/LocalPlayer";
    static final String ARM = "net/minecraft/world/entity/HumanoidArm";
    static final String PS = "com/mojang/blaze3d/vertex/PoseStack";
    static final String MBS = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource";
    static final String SBM = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/SubmitNodeMultiBufferSource";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String ERD = "net/minecraft/client/renderer/entity/EntityRenderDispatcher";
    static final String ER = "net/minecraft/client/renderer/entity/EntityRenderer";
    static final String AR = "net/minecraft/client/renderer/entity/player/AvatarRenderer";
    static final String SNC = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String EM = "net/minecraft/client/model/EntityModel";
    static final String PM = "net/minecraft/client/model/player/PlayerModel";
    static final String MP = "net/minecraft/client/model/geom/ModelPart";
    static final String ARC = "com/tacz/guns/client/animation/third/AnimationRenderContext";
    static final String PMRS = "com/tacz/guns/client/animation/third/PlayerModelRenderState";
    static final String SKIN = "net/minecraft/world/entity/player/PlayerSkin";
    static final String PMT = "net/minecraft/world/entity/player/PlayerModelType";
    static final String TEX = "net/minecraft/core/ClientAsset$Texture";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String ENT = "net/minecraft/world/entity/Entity";
    static final String THROW = "java/lang/Throwable";
    static final String TARGET_DESC = "(L" + LP + ";L" + ARM + ";L" + PS + ";IL" + MBS + ";)V";
    static final String RESET_DESC = "(L" + MP + ";Z)V";

    static MethodNode buildResetArmPart() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "resetArmPart", RESET_DESC, null, null);
        LabelNode lBody = new LabelNode();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lBody));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.instructions.add(lBody);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{MP, Opcodes.INTEGER}, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MP, "resetPose", "()V", false));
        for (String f : new String[]{"xScale", "yScale", "zScale"}) {
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new InsnNode(Opcodes.FCONST_1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, MP, f, "F"));
        }
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, MP, "visible", "Z"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, MP, "skipDraw", "Z"));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static void rewriteRenderFirstPersonArm(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        LabelNode lSpecFalse = new LabelNode();
        LabelNode lSpecDone = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lNotSlim = new LabelNode();
        LabelNode lSlimDone = new LabelNode();
        LabelNode lLeft = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseTry = new LabelNode();
        LabelNode lCloseEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lEnd = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROW));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lCloseTry, lCloseEnd, lCloseCatch, THROW));

        InsnList ins = m.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));

        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "getEntityRenderDispatcher", "()L" + ERD + ";", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ERD, "getRenderer", "(L" + ENT + ";)L" + ER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, AR));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, AR));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, SBM));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, SBM));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SBM, "collector", "()L" + SNC + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LP, "isSpectator", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lSpecFalse));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lSpecDone));

        Object[] base8 = new Object[]{LP, ARM, PS, Opcodes.INTEGER, MBS, ER, AR, SNC};
        ins.add(lSpecFalse);
        ins.add(new FrameNode(Opcodes.F_FULL, base8.length, base8, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(lSpecDone);
        ins.add(new FrameNode(Opcodes.F_FULL, base8.length, base8, 1, new Object[]{Opcodes.INTEGER}));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AR, "getModel", "()L" + EM + ";", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, PM));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 9));

        for (String field : new String[]{"leftArm", "leftSleeve", "rightArm", "rightSleeve"}) {
            ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, PM, field, "L" + MP + ";"));
            ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RH, "resetArmPart", RESET_DESC, false));
        }

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ARC, "hand", "(Ljava/lang/Object;)L" + ARC + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));

        Object[] base11 = new Object[]{LP, ARM, PS, Opcodes.INTEGER, MBS, ER, AR, SNC, Opcodes.INTEGER, PM, ARC};
        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LP, "getSkin", "()L" + SKIN + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SKIN, "model", "()L" + PMT + ";", false));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, PMT, "SLIM", "L" + PMT + ";"));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotSlim));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lSlimDone));

        ins.add(lNotSlim);
        ins.add(new FrameNode(Opcodes.F_FULL, base11.length, base11, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(lSlimDone);
        ins.add(new FrameNode(Opcodes.F_FULL, base11.length, base11, 1, new Object[]{Opcodes.INTEGER}));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 11));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LP, "getSkin", "()L" + SKIN + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SKIN, "body", "()L" + TEX + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TEX, "texturePath", "()L" + ID + ";", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 12));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ARM, "RIGHT", "L" + ARM + ";"));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lLeft));

        String submitDesc = "(L" + PS + ";L" + SNC + ";IL" + ID + ";Z)V";
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AR, "submitRightHand", submitDesc, false));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lTryEnd));

        Object[] base13 = new Object[]{LP, ARM, PS, Opcodes.INTEGER, MBS, ER, AR, SNC, Opcodes.INTEGER, PM, ARC, Opcodes.INTEGER, ID};
        ins.add(lLeft);
        ins.add(new FrameNode(Opcodes.F_FULL, base13.length, base13, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AR, "submitLeftHand", submitDesc, false));

        ins.add(lTryEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, base11.length, base11, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARC, "close", "()V", false));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lEnd));

        Object[] base12Throw = new Object[]{LP, ARM, PS, Opcodes.INTEGER, MBS, ER, AR, SNC, Opcodes.INTEGER, PM, ARC, THROW};
        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, base11.length, base11, 1, new Object[]{THROW}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRethrow));
        ins.add(lCloseTry);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARC, "close", "()V", false));
        ins.add(lCloseEnd);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lRethrow));

        ins.add(lCloseCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, base12Throw.length, base12Throw, 1, new Object[]{THROW}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 12));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THROW, "addSuppressed", "(L" + THROW + ";)V", false));

        ins.add(lRethrow);
        ins.add(new FrameNode(Opcodes.F_FULL, base12Throw.length, base12Throw, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new InsnNode(Opcodes.ATHROW));

        Object[] base5 = new Object[]{LP, ARM, PS, Opcodes.INTEGER, MBS};
        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, base5.length, base5, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.RETURN));
    }

    static boolean patch(ClassNode c) {
        MethodNode target = null;
        boolean hasReset = false;
        for (MethodNode m : c.methods) {
            if (m.name.equals("resetArmPart") && m.desc.equals(RESET_DESC)) hasReset = true;
            if (m.name.equals("renderFirstPersonArm") && m.desc.equals(TARGET_DESC)) target = m;
        }
        if (target == null) throw new IllegalStateException("5-arg renderFirstPersonArm not found in " + c.name);
        boolean callsReset = false;
        for (AbstractInsnNode i : target.instructions) {
            if (i instanceof MethodInsnNode x && x.owner.equals(RH) && x.name.equals("resetArmPart")) {
                callsReset = true;
                break;
            }
        }
        if (hasReset && callsReset) return false;
        boolean hasNewState = false, hasPrepareArm = false, hasHandCtx = false, hasSubmitRight = false, hasSubmitLeft = false;
        String submitDesc = "(L" + PS + ";L" + SNC + ";IL" + ID + ";Z)V";
        for (AbstractInsnNode i : target.instructions) {
            if (i instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals(PMRS)) {
                hasNewState = true;
            } else if (i instanceof MethodInsnNode x) {
                if (x.owner.equals(PMRS) && x.name.equals("prepareArm") && x.desc.equals("(L" + ARM + ";Z)V")) hasPrepareArm = true;
                else if (x.owner.equals(ARC) && x.name.equals("hand") && x.desc.equals("(Ljava/lang/Object;)L" + ARC + ";")) hasHandCtx = true;
                else if (x.owner.equals(AR) && x.name.equals("submitRightHand") && x.desc.equals(submitDesc)) hasSubmitRight = true;
                else if (x.owner.equals(AR) && x.name.equals("submitLeftHand") && x.desc.equals(submitDesc)) hasSubmitLeft = true;
            }
        }
        if (!hasNewState || !hasPrepareArm || !hasHandCtx || !hasSubmitRight || !hasSubmitLeft) {
            throw new IllegalStateException("unexpected RenderHelper.renderFirstPersonArm body: "
                    + "newPlayerModelRenderState=" + hasNewState
                    + " prepareArm=" + hasPrepareArm
                    + " handCtx=" + hasHandCtx
                    + " submitRightHand=" + hasSubmitRight
                    + " submitLeftHand=" + hasSubmitLeft);
        }
        if (!hasReset) c.methods.add(buildResetArmPart());
        rewriteRenderFirstPersonArm(target);
        return true;
    }

    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            ZipEntry en = z.getEntry(RH + ".class");
            if (en != null) {
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, 0);
                if (patch(c)) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    c.accept(cw);
                    byte[] out = cw.toByteArray();
                    new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                    changed.put(en.getName(), out);
                }
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    jars[prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([java_tool("javac"), "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return not MARKERS.isdisjoint(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True, check=True)
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es))")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no TaCZ jar with RenderHelper found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_tacz_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
