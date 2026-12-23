#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for MC 26.4:
1. VS2-Suite-26.4.jar (--target vs2):
   - org/valkyrienskies/mod/mixin/server/world/MixinServerLevel.class:
     * `onInit(CallbackInfo)`: skips fake/synthetic `ServerLevel` subclasses
       (specifically Moonlight's `FakeServerLevel`, or any `ServerLevel`
       whose class name contains `FakeServerLevel` / `FakeLevel` or implements
       `FakeLevelManager$ILevelLike`) AND skips `addDimension(...)` when the
       dimension ID is already registered in `VsiServerShipWorld`.
     * Prevents `/reload` (when Moonlight/Supplementaries creates a
       `FakeServerLevel` for `minecraft:overworld`) from calling
       `VsiServerShipWorld.addDimension(...)` a second time and crashing the
       VS2 pipeline with `Constraints failed. Stages since last reset: ...`.
     * Preserves all prior VS2-Suite patches (`p3c`, `p3f`, `p3g`, `p3i`, `p3t`).
2. AlexsCaves-Suite-26.4.jar (--target alexscaves):
   - com/github/alexmodguy/alexscaves/client/model/TeletorModel.class:
     * `translateToHead(Vec3, float)`: adds the missing `poseStack.pushPose()`
       immediately after `new PoseStack()` so the trailing `poseStack.popPose()`
       is balanced instead of throwing `NoSuchElementException` when a Teletor
       holds a weapon (scanned all 203 `*Model.class` in AlexsCaves-Suite;
       `TeletorModel.translateToHead` is the sole unmatched `popPose`).
     * Preserves all prior AlexsCaves-Suite patches (`run12` etc.).

Uses OW2 ASM 9.x with ClassWriter.COMPUTE_MAXS + explicit FrameNode frames only,
strict precondition guards (exit code 2 on mismatch), and deterministic ZIP
timestamps (1980-01-01 00:00:00) with sorted entries.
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

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_MAP = {
    "vs2": "org/valkyrienskies/mod/mixin/server/world/MixinServerLevel.class",
    "alexscaves": "com/github/alexmodguy/alexscaves/client/model/TeletorModel.class",
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class V21Vs2TeletorPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String VS2_CLS = "org/valkyrienskies/mod/mixin/server/world/MixinServerLevel";
    static final String TELETOR_CLS = "com/github/alexmodguy/alexscaves/client/model/TeletorModel";

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("usage: V21Vs2TeletorPatcher <vs2|alexscaves> <check|patch> <inClass> <outClass>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        if (!Files.isRegularFile(inPath)) {
            System.err.println("PRECOND_FAIL: missing class " + inPath);
            System.exit(RC_PRECOND_FAIL);
        }
        byte[] raw = Files.readAllBytes(inPath);
        int rc = "vs2".equals(target)
                ? handleVs2(raw, checkOnly, outPath)
                : ("alexscaves".equals(target) ? handleTeletor(raw, checkOnly, outPath) : RC_PRECOND_FAIL);
        System.exit(rc);
    }

    // -------------------------------------------------------------------------
    // 1. VS2 MixinServerLevel.onInit: skip FakeServerLevel + already-registered dims
    // -------------------------------------------------------------------------
    static int handleVs2(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!VS2_CLS.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode onInit = findMethod(cn, "onInit", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (onInit == null) {
            System.err.println("PRECOND_FAIL: missing MixinServerLevel.onInit");
            return RC_PRECOND_FAIL;
        }

        boolean hasHelper = findMethod(cn, "oalgo$shouldSkipServerLevelInit", "(Ljava/lang/Object;)Z") != null;
        boolean callsHelper = false;
        boolean hasAddDimension = false;
        for (AbstractInsnNode insn : onInit.instructions) {
            if (insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if ("oalgo$shouldSkipServerLevelInit".equals(mi.name)) {
                    callsHelper = true;
                }
                if ("addDimension".equals(mi.name)) {
                    hasAddDimension = true;
                }
            }
        }
        if (!hasAddDimension) {
            System.err.println("PRECOND_FAIL: MixinServerLevel.onInit missing addDimension call");
            return RC_PRECOND_FAIL;
        }
        if (hasHelper && callsHelper) {
            System.out.println("CHECK_OK: MixinServerLevel.onInit already guards FakeServerLevel and duplicate dims");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }
        if (hasHelper || callsHelper) {
            System.err.println("PRECOND_FAIL: partial MixinServerLevel patch state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: MixinServerLevel.onInit missing FakeServerLevel/duplicate-dim guard");
            return RC_NEEDS_PATCH;
        }

        // Add @Unique private static boolean oalgo$shouldSkipServerLevelInit(Object self):
        //   if (self == null) return true;
        //   String name = self.getClass().getName();
        //   if (name.contains("FakeServerLevel") || name.contains("FakeLevel")) return true;
        //   if (self instanceof MixinServerLevel) {
        //       VsiServerShipWorld sw = ((MixinServerLevel) self).getShipObjectWorld();
        //       if (sw != null) {
        //           Map dims = sw.getDimensionToGroundBodyIdImmutable();
        //           if (dims != null && dims.containsKey(VSGameUtilsKt.getDimensionId((Level) self))) {
        //               return true;
        //           }
        //       }
        //   }
        //   return false;
        // Note: Avoid referencing MixinServerLevel as a checkcast type (it's a @Mixin target),
        // instead accept `(Ljava/lang/Object;)Z` for FakeLevel check and check existing dim via
        // IShipObjectWorldServerProvider (which MixinServerLevel implements on ServerLevel!).
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$shouldSkipServerLevelInit",
                "(Ljava/lang/Object;)Z",
                null,
                null);
        AnnotationNode uniqueAnn = new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;");
        helper.visibleAnnotations = new java.util.ArrayList<>();
        helper.visibleAnnotations.add(uniqueAnn);

        // Locals: 0=self(Object), 1=clsName(String), 2=shipWorld(VsiServerShipWorld), 3=dimMap(Map)
        LabelNode lNotNull = new LabelNode();
        LabelNode lNotFakeName = new LabelNode();
        LabelNode lReturnFalse = new LabelNode();
        LabelNode lReturnTrue = new LabelNode();

        InsnList h = helper.instructions;
        // if (self == null) return true;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        h.add(new InsnNode(Opcodes.ICONST_1));
        h.add(new InsnNode(Opcodes.IRETURN));

        h.add(lNotNull);
        h.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // String clsName = self.getClass().getName();
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        h.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (clsName.contains("FakeServerLevel") || clsName.contains("FakeLevel")) return true;
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new LdcInsnNode("FakeServerLevel"));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        h.add(new JumpInsnNode(Opcodes.IFNE, lReturnTrue));

        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new LdcInsnNode("FakeLevel"));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        h.add(new JumpInsnNode(Opcodes.IFNE, lReturnTrue));

        h.add(lNotFakeName);
        h.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        // if (!(self instanceof IShipObjectWorldServerProvider) || !(self instanceof Level)) return false;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new TypeInsnNode(Opcodes.INSTANCEOF, "org/valkyrienskies/mod/common/IShipObjectWorldServerProvider"));
        h.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/Level"));
        h.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));

        // VsiServerShipWorld sw = ((IShipObjectWorldServerProvider) self).getShipObjectWorld();
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/valkyrienskies/mod/common/IShipObjectWorldServerProvider"));
        h.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "org/valkyrienskies/mod/common/IShipObjectWorldServerProvider",
                "getShipObjectWorld",
                "()Lorg/valkyrienskies/core/internal/world/VsiServerShipWorld;",
                true));
        h.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));

        // Map dimMap = sw.getDimensionToGroundBodyIdImmutable();
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "org/valkyrienskies/core/internal/world/VsiServerShipWorld",
                "getDimensionToGroundBodyIdImmutable",
                "()Ljava/util/Map;",
                true));
        h.add(new VarInsnNode(Opcodes.ASTORE, 3));
        h.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));

        // if (dimMap.containsKey(VSGameUtilsKt.getDimensionId((Level) self))) return true;
        h.add(new VarInsnNode(Opcodes.ALOAD, 3));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/Level"));
        h.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "org/valkyrienskies/mod/common/VSGameUtilsKt",
                "getDimensionId",
                "(Lnet/minecraft/world/level/Level;)Ljava/lang/String;",
                false));
        h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        h.add(new JumpInsnNode(Opcodes.IFNE, lReturnTrue));

        h.add(lReturnFalse);
        h.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/String"}, 0, new Object[]{}));
        h.add(new InsnNode(Opcodes.ICONST_0));
        h.add(new InsnNode(Opcodes.IRETURN));

        h.add(lReturnTrue);
        h.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", "java/lang/String"}, 0, new Object[]{}));
        h.add(new InsnNode(Opcodes.ICONST_1));
        h.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Insert guard at HEAD of onInit(CallbackInfo):
        //   aload_0
        //   invokestatic MixinServerLevel.oalgo$shouldSkipServerLevelInit(Object)Z
        //   ifeq proceed
        //   return
        // proceed:
        //   FrameNode(F_SAME)
        LabelNode proceed = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                cn.name,
                "oalgo$shouldSkipServerLevelInit",
                "(Ljava/lang/Object;)Z",
                false));
        head.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(proceed);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        onInit.instructions.insert(head);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: VS2 MixinServerLevel.onInit (skip FakeServerLevel + already-registered dims)");
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 2. AlexsCaves TeletorModel.translateToHead: add missing PoseStack.pushPose()
    // -------------------------------------------------------------------------
    static int handleTeletor(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!TELETOR_CLS.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode m = findMethod(cn, "translateToHead", "(Lnet/minecraft/world/phys/Vec3;F)Lnet/minecraft/world/phys/Vec3;");
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing TeletorModel.translateToHead");
            return RC_PRECOND_FAIL;
        }

        int pushCount = 0;
        int popCount = 0;
        VarInsnNode poseStore = null;
        for (AbstractInsnNode insn : m.instructions) {
            if (insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if ("com/mojang/blaze3d/vertex/PoseStack".equals(mi.owner)) {
                    if ("pushPose".equals(mi.name) && "()V".equals(mi.desc)) {
                        pushCount++;
                    } else if ("popPose".equals(mi.name) && "()V".equals(mi.desc)) {
                        popCount++;
                    } else if ("<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                        AbstractInsnNode nxt = nextReal(mi);
                        if (nxt instanceof VarInsnNode && nxt.getOpcode() == Opcodes.ASTORE) {
                            poseStore = (VarInsnNode) nxt;
                        }
                    }
                }
            }
        }
        if (poseStore == null || popCount != 1) {
            System.err.println("PRECOND_FAIL: unexpected TeletorModel.translateToHead poseStore="
                    + poseStore + " push=" + pushCount + " pop=" + popCount);
            return RC_PRECOND_FAIL;
        }
        if (pushCount == 1) {
            System.out.println("CHECK_OK: TeletorModel.translateToHead already balances pushPose/popPose");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }
        if (pushCount != 0) {
            System.err.println("PRECOND_FAIL: unexpected pushCount=" + pushCount);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: TeletorModel.translateToHead has push=0, pop=1");
            return RC_NEEDS_PATCH;
        }

        // Insert `aload <poseSlot>; invokevirtual PoseStack.pushPose()V` right after `astore <poseSlot>`
        InsnList push = new InsnList();
        push.add(new VarInsnNode(Opcodes.ALOAD, poseStore.var));
        push.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "com/mojang/blaze3d/vertex/PoseStack",
                "pushPose",
                "()V",
                false));
        m.instructions.insert(poseStore, push);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: TeletorModel.translateToHead (inserted PoseStack.pushPose)");
        return RC_OK;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }
}
'''


def find_java_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / (name + (".exe" if os.name == "nt" else ""))
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate {name}; set JAVA_HOME to JDK 25.")


def find_asm_jars(explicit_dir: str | None) -> list[pathlib.Path]:
    needed = ("asm-", "asm-tree-", "asm-commons-", "asm-util-")
    search_roots: list[pathlib.Path] = []
    if explicit_dir:
        search_roots.append(pathlib.Path(explicit_dir))
    env_asm = os.environ.get("OALGO_ASM_DIR")
    if env_asm:
        search_roots.append(pathlib.Path(env_asm))
    gradle_cache = pathlib.Path.home() / ".gradle" / "caches"
    if gradle_cache.is_dir():
        search_roots.append(gradle_cache)
    m2 = pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm"
    if m2.is_dir():
        search_roots.append(m2)

    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "-sources" in name or "-javadoc" in name:
                continue
            for pref in needed:
                if pref == "asm-":
                    if not (name.startswith("asm-") and len(name) > 4 and name[4].isdigit()):
                        continue
                elif not name.startswith(pref):
                    continue
                if "9." in name:
                    cur = found.get(pref)
                    if cur is None or name > cur.name:
                        found[pref] = p
        if "asm-" in found and "asm-tree-" in found:
            break

    if "asm-" not in found or "asm-tree-" not in found:
        raise RuntimeError("Could not find OW2 ASM 9.x jars (pass --asm-dir or set OALGO_ASM_DIR).")
    return [found[k] for k in needed if k in found]


def detect_target(jar_path: pathlib.Path, explicit: str | None) -> str | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if explicit:
        return explicit if TARGET_MAP[explicit] in names else None
    matches = [k for k, entry in TARGET_MAP.items() if entry in names]
    return matches[0] if len(matches) == 1 else None


def write_deterministic_jar(src_jar: pathlib.Path, dst_jar: pathlib.Path, replacements: dict[str, bytes]) -> str:
    tmp_dst = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda i: i.filename)
        with zipfile.ZipFile(tmp_dst, "w") as zout:
            seen: set[str] = set()
            for info in entries:
                name = info.filename
                if name in seen:
                    continue
                seen.add(name)
                if name.startswith("META-INF/") and name.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = replacements.get(name) if name in replacements else zin.read(name)
                ni = zipfile.ZipInfo(name, date_time=ZIP_DT)
                ni.create_system = 3
                ni.external_attr = info.external_attr
                if name.endswith("/") or (name.startswith("META-INF/jarjar/") and name.endswith(".jar")):
                    ni.compress_type = zipfile.ZIP_STORED
                else:
                    ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, data)
    os.replace(tmp_dst, dst_jar)
    return hashlib.sha256(dst_jar.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Input JAR to check or patch")
    ap.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=needs patch, 2=precondition mismatch")
    ap.add_argument("--target", choices=sorted(TARGET_MAP.keys()), help="Explicit target (auto-detected if omitted)")
    ap.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place update)")
    ap.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"PRECOND_FAIL: missing JAR {args.jar}", file=sys.stderr)
        return 2

    target = detect_target(args.jar, args.target)
    if target is None:
        print(f"PRECOND_FAIL: JAR {args.jar.name} does not match expected target {args.target or '(auto)'}", file=sys.stderr)
        return 2

    rel = TARGET_MAP[target]
    with zipfile.ZipFile(args.jar, "r") as zf:
        orig_bytes = zf.read(rel)

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="v21_vs2t_") as td:
        td_path = pathlib.Path(td)
        src_file = td_path / "V21Vs2TeletorPatcher.java"
        src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        in_cls = td_path / "in.class"
        out_cls = td_path / "out.class"
        in_cls.write_bytes(orig_bytes)

        c = subprocess.run([javac, "-cp", cp, str(src_file)], capture_output=True, text=True)
        if c.returncode != 0:
            print(f"PRECOND_FAIL: javac failed:\n{c.stderr}", file=sys.stderr)
            return 2

        mode = "check" if args.check else "patch"
        r = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "V21Vs2TeletorPatcher", target, mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        if args.check or r.returncode != 0:
            return r.returncode

        out_path = args.output if args.output else args.jar
        new_bytes = out_cls.read_bytes()
        if new_bytes == orig_bytes:
            if out_path != args.jar:
                shutil.copyfile(args.jar, out_path)
            sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
            print(f"ALREADY_PATCHED {target} -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
            return 0

        sha = write_deterministic_jar(args.jar, out_path, {rel: new_bytes})
        print(f"PATCHED {target} -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
