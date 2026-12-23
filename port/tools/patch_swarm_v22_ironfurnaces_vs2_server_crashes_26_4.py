#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for two MC 26.4 dedicated-server P0 crashes:

Targets (--target):
  qol  merged-suites-v5/QoL-Bundle-26.4.jar (preserves #352, #385):
       Fixes Iron Furnaces BlockIronFurnaceTileBase.getBurnTime(ItemStack, RecipeType, Level)
       passing LootContextParams.TOOL into LootContextParamSets.EMPTY (which forbids TOOL
       and immediately crashes the dedicated server with IllegalArgumentException whenever
       any non-Constant CookingFuel such as coal_block is fed via hopper or GUI).
       Adds a cached ContextKeySet (OALGO_FUEL_KEY_SET via oalgo$fuelKeySet()) allowing
       optional LootContextParams.TOOL and NeoForgeLootContextParams.QUERIED_STACK, and
       passes both optional params cleanly into LootParams$Builder.create(oalgo$fuelKeySet()).

  vs2  merged-suites-v4/VS2-Suite-26.4.jar (preserves #322, #329, #355, #366):
       Fixes Valkyrien Skies MixinMinecraftServer crashing empty servers when MC 26.4's
       pause-when-empty-seconds triggers MinecraftServer.tickServer's early return after
       @At("HEAD") preTick() without reaching @At("TAIL") postTick() ("Constraints failed ...
       missing [POST_TICK_START]").
       1) Retargets MixinMinecraftServer.preTick's @Inject @At from "HEAD" to
          @At(value="INVOKE",
              target="Lnet/minecraft/server/MinecraftServer;tickChildren(Ljava/util/function/BooleanSupplier;)V",
              shift=At.Shift.BEFORE)
          so paused ticks never call preTick() or postTick().
       2) Adds an instance boolean guard (oalgo$vsPreTickActive) on MixinMinecraftServer so
          preTickGame() and postTickGame() can never run out of phase even if another mixin
          aborts a tick mid-way.

Zero mixins added; uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit
FrameNodes only.

Exit codes:
  0 - patched (or up-to-date when --check)
  1 - pending (--check only)
  2 - invalid arguments / missing target / bytecode precondition mismatch
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (2026, 4, 1, 0, 0, 0)

IRONF_CLASS = "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class"
VS2_MS_MIXIN = "org/valkyrienskies/mod/mixin/server/MixinMinecraftServer.class"

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class IronFurnacesVs2AsmPatcher implements Opcodes {
    private static final String IRONF_OWNER =
            "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase";
    private static final String LOOT_PARAMS_BUILDER =
            "net/minecraft/world/level/storage/loot/LootParams$Builder";
    private static final String LOOT_PARAMS =
            "net/minecraft/world/level/storage/loot/LootParams";
    private static final String LOOT_CTX_PARAMS =
            "net/minecraft/world/level/storage/loot/parameters/LootContextParams";
    private static final String NEOFORGE_LOOT_CTX_PARAMS =
            "net/neoforged/neoforge/common/loot/NeoForgeLootContextParams";
    private static final String LOOT_CTX_PARAM_SETS =
            "net/minecraft/world/level/storage/loot/parameters/LootContextParamSets";
    private static final String CTX_KEY = "net/minecraft/util/context/ContextKey";
    private static final String CTX_KEY_SET = "net/minecraft/util/context/ContextKeySet";
    private static final String CTX_KEY_SET_BUILDER =
            "net/minecraft/util/context/ContextKeySet$Builder";
    private static final String FUEL_KEYSET_FIELD = "oalgo$fuelKeySet";
    private static final String FUEL_KEYSET_METHOD = "oalgo$getFuelKeySet";

    private static final String VS2_OWNER =
            "org/valkyrienskies/mod/mixin/server/MixinMinecraftServer";
    private static final String VS2_GUARD_FIELD = "oalgo$vsPreTickActive";
    private static final String INJECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    private static final String AT_DESC = "Lorg/spongepowered/asm/mixin/injection/At;";
    private static final String SHIFT_DESC = "Lorg/spongepowered/asm/mixin/injection/At$Shift;";
    private static final String TICK_CHILDREN_TARGET =
            "Lnet/minecraft/server/MinecraftServer;tickChildren(Ljava/util/function/BooleanSupplier;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: IronFurnacesVs2AsmPatcher <qol|vs2> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        boolean pending;
        try {
            if ("qol".equals(target)) {
                pending = patchIronFurnaces(dir, apply);
            } else if ("vs2".equals(target)) {
                pending = patchVs2(dir, apply);
            } else {
                System.err.println("Unknown target: " + target);
                System.exit(2);
                return;
            }
        } catch (IllegalStateException e) {
            System.err.println(e.getMessage());
            System.exit(2);
            return;
        }
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(path, cw.toByteArray());
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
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
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean patchIronFurnaces(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(IRONF_OWNER + ".class");
        ClassNode cn = readClass(p);
        MethodNode getBurnTime = requireMethod(
                cn,
                "getBurnTime",
                "(Lnet/minecraft/world/item/ItemStack;"
                        + "Lnet/minecraft/world/item/crafting/RecipeType;"
                        + "Lnet/minecraft/world/level/Level;)I");

        String withOptDesc = "(L" + CTX_KEY + ";Ljava/lang/Object;)L" + LOOT_PARAMS_BUILDER + ";";
        String createDesc = "(L" + CTX_KEY_SET + ";)L" + LOOT_PARAMS + ";";

        FieldInsnNode origEmpty = null;
        MethodInsnNode origCreate = null;
        int patchedCount = 0;

        for (AbstractInsnNode n = getBurnTime.instructions.getFirst(); n != null; n = n.getNext()) {
            // Original pattern:
            //   GETSTATIC LootContextParams.TOOL
            //   ALOAD 0
            //   INVOKEVIRTUAL LootParams$Builder.withOptionalParameter(ContextKey, Object)Builder
            //   GETSTATIC LootContextParamSets.EMPTY
            //   INVOKEVIRTUAL LootParams$Builder.create(ContextKeySet)LootParams
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && LOOT_CTX_PARAMS.equals(fi.owner) && "TOOL".equals(fi.name)) {
                AbstractInsnNode a1 = nextReal(n.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                if (a1 instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0
                        && a2 instanceof MethodInsnNode mOpt && mOpt.getOpcode() == INVOKEVIRTUAL
                        && LOOT_PARAMS_BUILDER.equals(mOpt.owner)
                        && "withOptionalParameter".equals(mOpt.name)
                        && withOptDesc.equals(mOpt.desc)
                        && a3 instanceof FieldInsnNode fEmpty && fEmpty.getOpcode() == GETSTATIC
                        && LOOT_CTX_PARAM_SETS.equals(fEmpty.owner) && "EMPTY".equals(fEmpty.name)
                        && a4 instanceof MethodInsnNode mCr && mCr.getOpcode() == INVOKEVIRTUAL
                        && LOOT_PARAMS_BUILDER.equals(mCr.owner) && "create".equals(mCr.name)
                        && createDesc.equals(mCr.desc)) {
                    if (origEmpty != null) {
                        throw new IllegalStateException("Multiple EMPTY LootParams sites in getBurnTime");
                    }
                    origEmpty = fEmpty;
                    origCreate = mCr;
                }
            }
            // Patched pattern:
            //   INVOKESTATIC BlockIronFurnaceTileBase.oalgo$getFuelKeySet()ContextKeySet
            //   INVOKEVIRTUAL LootParams$Builder.create(ContextKeySet)LootParams
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && IRONF_OWNER.equals(mi.owner) && FUEL_KEYSET_METHOD.equals(mi.name)
                    && ("()L" + CTX_KEY_SET + ";").equals(mi.desc)) {
                AbstractInsnNode a1 = nextReal(n.getNext());
                if (a1 instanceof MethodInsnNode mCr && mCr.getOpcode() == INVOKEVIRTUAL
                        && LOOT_PARAMS_BUILDER.equals(mCr.owner) && "create".equals(mCr.name)
                        && createDesc.equals(mCr.desc)) {
                    patchedCount++;
                }
            }
        }

        boolean hasField = findField(cn, FUEL_KEYSET_FIELD) != null;
        boolean hasHelper = findMethod(cn, FUEL_KEYSET_METHOD, "()L" + CTX_KEY_SET + ";") != null;

        if (origEmpty == null && patchedCount == 1 && hasField && hasHelper) {
            return false;
        }
        if (origEmpty == null || patchedCount != 0 || hasField || hasHelper) {
            throw new IllegalStateException(
                    "Precondition failed in BlockIronFurnaceTileBase.getBurnTime: orig="
                            + (origEmpty != null) + " patched=" + patchedCount
                            + " field=" + hasField + " helper=" + hasHelper);
        }
        if (!apply) {
            return true;
        }

        cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE,
                FUEL_KEYSET_FIELD,
                "L" + CTX_KEY_SET + ";",
                null,
                null));

        // private static ContextKeySet oalgo$getFuelKeySet() {
        //     ContextKeySet s = oalgo$fuelKeySet;
        //     if (s == null) {
        //         s = new ContextKeySet.Builder()
        //             .optional(LootContextParams.TOOL)
        //             .optional(NeoForgeLootContextParams.QUERIED_STACK)
        //             .build();
        //         oalgo$fuelKeySet = s;
        //     }
        //     return s;
        // }
        MethodNode helper = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                FUEL_KEYSET_METHOD,
                "()L" + CTX_KEY_SET + ";",
                null,
                null);
        LabelNode lRet = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new FieldInsnNode(GETSTATIC, IRONF_OWNER, FUEL_KEYSET_FIELD, "L" + CTX_KEY_SET + ";"));
        hl.add(new VarInsnNode(ASTORE, 0));
        hl.add(new VarInsnNode(ALOAD, 0));
        hl.add(new JumpInsnNode(IFNONNULL, lRet));
        hl.add(new TypeInsnNode(NEW, CTX_KEY_SET_BUILDER));
        hl.add(new InsnNode(DUP));
        hl.add(new MethodInsnNode(INVOKESPECIAL, CTX_KEY_SET_BUILDER, "<init>", "()V", false));
        hl.add(new FieldInsnNode(GETSTATIC, LOOT_CTX_PARAMS, "TOOL", "L" + CTX_KEY + ";"));
        hl.add(new MethodInsnNode(
                INVOKEVIRTUAL, CTX_KEY_SET_BUILDER, "optional",
                "(L" + CTX_KEY + ";)L" + CTX_KEY_SET_BUILDER + ";", false));
        hl.add(new FieldInsnNode(
                GETSTATIC, NEOFORGE_LOOT_CTX_PARAMS, "QUERIED_STACK", "L" + CTX_KEY + ";"));
        hl.add(new MethodInsnNode(
                INVOKEVIRTUAL, CTX_KEY_SET_BUILDER, "optional",
                "(L" + CTX_KEY + ";)L" + CTX_KEY_SET_BUILDER + ";", false));
        hl.add(new MethodInsnNode(
                INVOKEVIRTUAL, CTX_KEY_SET_BUILDER, "build", "()L" + CTX_KEY_SET + ";", false));
        hl.add(new VarInsnNode(ASTORE, 0));
        hl.add(new VarInsnNode(ALOAD, 0));
        hl.add(new FieldInsnNode(PUTSTATIC, IRONF_OWNER, FUEL_KEYSET_FIELD, "L" + CTX_KEY_SET + ";"));
        hl.add(lRet);
        hl.add(new FrameNode(F_FULL, 1, new Object[] { CTX_KEY_SET }, 0, new Object[0]));
        hl.add(new VarInsnNode(ALOAD, 0));
        hl.add(new InsnNode(ARETURN));
        cn.methods.add(helper);

        // Replace GETSTATIC LootContextParamSets.EMPTY with:
        //   GETSTATIC NeoForgeLootContextParams.QUERIED_STACK
        //   ALOAD 0
        //   INVOKEVIRTUAL LootParams$Builder.withOptionalParameter(ContextKey, Object)Builder
        //   INVOKESTATIC BlockIronFurnaceTileBase.oalgo$getFuelKeySet()ContextKeySet
        InsnList rep = new InsnList();
        rep.add(new FieldInsnNode(
                GETSTATIC, NEOFORGE_LOOT_CTX_PARAMS, "QUERIED_STACK", "L" + CTX_KEY + ";"));
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new MethodInsnNode(
                INVOKEVIRTUAL, LOOT_PARAMS_BUILDER, "withOptionalParameter", withOptDesc, false));
        rep.add(new MethodInsnNode(
                INVOKESTATIC, IRONF_OWNER, FUEL_KEYSET_METHOD, "()L" + CTX_KEY_SET + ";", false));
        getBurnTime.instructions.insertBefore(origEmpty, rep);
        getBurnTime.instructions.remove(origEmpty);

        // Ensure origCreate is still intact right after rep
        if (origCreate == null) {
            throw new IllegalStateException("Unexpected null origCreate");
        }
        writeClass(p, cn);
        return true;
    }

    private static AnnotationNode findInjectAt(MethodNode mn, String expectedMethod) {
        if (mn.visibleAnnotations == null) {
            return null;
        }
        for (AnnotationNode ann : mn.visibleAnnotations) {
            if (!INJECT_DESC.equals(ann.desc) || ann.values == null) {
                continue;
            }
            boolean methodOk = false;
            AnnotationNode atNode = null;
            for (int i = 0; i < ann.values.size(); i += 2) {
                String key = (String) ann.values.get(i);
                Object val = ann.values.get(i + 1);
                if ("method".equals(key) && val instanceof List<?> list && list.contains(expectedMethod)) {
                    methodOk = true;
                } else if ("at".equals(key) && val instanceof List<?> list && list.size() == 1
                        && list.get(0) instanceof AnnotationNode a && AT_DESC.equals(a.desc)) {
                    atNode = a;
                }
            }
            if (methodOk && atNode != null) {
                return atNode;
            }
        }
        return null;
    }

    private static Object getAnnValue(AnnotationNode ann, String key) {
        if (ann.values == null) {
            return null;
        }
        for (int i = 0; i < ann.values.size(); i += 2) {
            if (key.equals(ann.values.get(i))) {
                return ann.values.get(i + 1);
            }
        }
        return null;
    }

    private static boolean patchVs2(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(VS2_OWNER + ".class");
        ClassNode cn = readClass(p);
        MethodNode preTick = requireMethod(
                cn, "preTick", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        MethodNode postTick = requireMethod(
                cn, "postTick", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");

        AnnotationNode preAt = findInjectAt(preTick, "tickServer");
        AnnotationNode postAt = findInjectAt(postTick, "tickServer");
        if (preAt == null || postAt == null) {
            throw new IllegalStateException(
                    "Precondition failed: MixinMinecraftServer missing @Inject(tickServer) on preTick/postTick");
        }
        if (!"TAIL".equals(getAnnValue(postAt, "value"))) {
            throw new IllegalStateException(
                    "Precondition failed: postTick @At value is not TAIL: " + getAnnValue(postAt, "value"));
        }

        Object preVal = getAnnValue(preAt, "value");
        Object preTarget = getAnnValue(preAt, "target");
        boolean atIsOrig = "HEAD".equals(preVal) && preTarget == null;
        boolean atIsPatched = "INVOKE".equals(preVal) && TICK_CHILDREN_TARGET.equals(preTarget);
        if (!atIsOrig && !atIsPatched) {
            throw new IllegalStateException(
                    "Precondition failed: unexpected preTick @At: value=" + preVal + " target=" + preTarget);
        }

        boolean hasGuardField = findField(cn, VS2_GUARD_FIELD) != null;
        if (atIsPatched && hasGuardField) {
            return false;
        }
        if (!atIsOrig || hasGuardField) {
            throw new IllegalStateException(
                    "Precondition failed: partial VS2 patch state atPatched=" + atIsPatched
                            + " guardField=" + hasGuardField);
        }
        if (!apply) {
            return true;
        }

        // 1. Retarget preTick @At from HEAD -> INVOKE tickChildren BEFORE
        List<Object> newVals = new ArrayList<>();
        newVals.add("value");
        newVals.add("INVOKE");
        newVals.add("target");
        newVals.add(TICK_CHILDREN_TARGET);
        newVals.add("shift");
        newVals.add(new String[] { SHIFT_DESC, "BEFORE" });
        preAt.values = newVals;

        // 2. Add defensive instance boolean guard oalgo$vsPreTickActive so preTickGame/postTickGame
        //    can never get out of phase even if another mixin cancels or aborts tickServer.
        cn.fields.add(new FieldNode(ACC_PRIVATE, VS2_GUARD_FIELD, "Z", null, null));

        // Guard at start of preTick: if (this.oalgo$vsPreTickActive) return;
        LabelNode lPreProceed = new LabelNode();
        InsnList preHead = new InsnList();
        preHead.add(new VarInsnNode(ALOAD, 0));
        preHead.add(new FieldInsnNode(GETFIELD, VS2_OWNER, VS2_GUARD_FIELD, "Z"));
        preHead.add(new JumpInsnNode(IFEQ, lPreProceed));
        preHead.add(new InsnNode(RETURN));
        preHead.add(lPreProceed);
        preHead.add(new FrameNode(F_SAME, 0, null, 0, null));
        preTick.instructions.insert(preHead);

        // Set oalgo$vsPreTickActive = true right after vsPipeline.preTickGame()
        MethodInsnNode preGameCall = null;
        for (AbstractInsnNode n = preTick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEINTERFACE
                    && "org/valkyrienskies/core/internal/world/VsiPipeline".equals(mi.owner)
                    && "preTickGame".equals(mi.name) && "()V".equals(mi.desc)) {
                if (preGameCall != null) {
                    throw new IllegalStateException("Multiple preTickGame() calls in preTick");
                }
                preGameCall = mi;
            }
        }
        if (preGameCall == null) {
            throw new IllegalStateException("Missing vsPipeline.preTickGame() in preTick");
        }
        InsnList setActive = new InsnList();
        setActive.add(new VarInsnNode(ALOAD, 0));
        setActive.add(new InsnNode(ICONST_1));
        setActive.add(new FieldInsnNode(PUTFIELD, VS2_OWNER, VS2_GUARD_FIELD, "Z"));
        preTick.instructions.insert(preGameCall, setActive);

        // Guard at start of postTick: if (!this.oalgo$vsPreTickActive) return; this.oalgo$vsPreTickActive = false;
        LabelNode lPostProceed = new LabelNode();
        InsnList postHead = new InsnList();
        postHead.add(new VarInsnNode(ALOAD, 0));
        postHead.add(new FieldInsnNode(GETFIELD, VS2_OWNER, VS2_GUARD_FIELD, "Z"));
        postHead.add(new JumpInsnNode(IFNE, lPostProceed));
        postHead.add(new InsnNode(RETURN));
        postHead.add(lPostProceed);
        postHead.add(new FrameNode(F_SAME, 0, null, 0, null));
        postHead.add(new VarInsnNode(ALOAD, 0));
        postHead.add(new InsnNode(ICONST_0));
        postHead.add(new FieldInsnNode(PUTFIELD, VS2_OWNER, VS2_GUARD_FIELD, "Z"));
        postTick.instructions.insert(postHead);

        writeClass(p, cn);
        return true;
    }
}
"""


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on JAVA_HOME or PATH")


def find_asm_jars(asm_dir: pathlib.Path | None = None) -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    candidates: list[pathlib.Path] = []
    if asm_dir is not None:
        candidates.append(asm_dir)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR", "").strip()
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    home = pathlib.Path.home()
    candidates.extend([
        home / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        asm_core = None
        asm_tree = None
        for cand in sorted(root.rglob("asm-*.jar"), reverse=True):
            n = cand.name
            if n.endswith("-sources.jar") or n.endswith("-javadoc.jar"):
                continue
            if n.startswith("asm-tree-9.") and asm_tree is None:
                asm_tree = cand
            elif n.startswith("asm-9.") and asm_core is None:
                asm_core = cand
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate OW2 ASM 9.x asm + asm-tree jars")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".ifvs2_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_target(
    target: str,
    entry: str,
    jar_path: pathlib.Path,
    apply: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if entry not in set(zf.namelist()):
            print(f"ERROR: {jar_path.name} missing {entry}", file=sys.stderr)
            return 2
        extracted = zf.read(entry)

    try:
        javac, java = find_jdk_bin()
        asm_jars = find_asm_jars(asm_dir)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix=f"ifvs2_{target}_") as td_str:
        td = pathlib.Path(td_str)
        out_cls = td / entry
        out_cls.parent.mkdir(parents=True, exist_ok=True)
        out_cls.write_bytes(extracted)

        src = td / "IronFurnacesVs2AsmPatcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cp = os.pathsep.join(str(p) for p in asm_jars)
        comp = subprocess.run([javac, "--release", "21", "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        run_cp = str(td) + os.pathsep + cp
        chk = subprocess.run(
            [java, "-cp", run_cp, "IronFurnacesVs2AsmPatcher", target, "check", str(td)],
            capture_output=True,
            text=True,
        )
        if chk.stderr:
            sys.stderr.write(chk.stderr)
        if not apply:
            if chk.returncode == 0:
                print(f"{jar_path.name} [{target}]: up-to-date")
            elif chk.returncode == 1:
                print(f"{jar_path.name} [{target}]: pending")
            return chk.returncode

        if chk.returncode == 0:
            print(f"{jar_path.name} [{target}]: already up-to-date")
            return 0
        if chk.returncode != 1:
            return 2

        res = subprocess.run(
            [java, "-cp", run_cp, "IronFurnacesVs2AsmPatcher", target, "apply", str(td)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode != 0:
            return 2

        rewrite_jar_deterministic(jar_path, {entry: out_cls.read_bytes()})
        print(
            f"{jar_path.name} [{target}]: patched "
            f"({jar_path.stat().st_size:,} B) sha256={sha256_file(jar_path)}"
        )
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=("qol", "vs2"))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("jar", type=pathlib.Path, help="Target JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    entry = IRONF_CLASS if args.target == "qol" else VS2_MS_MIXIN
    return run_target(args.target, entry, args.jar, args.apply, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
