#!/usr/bin/env python3
"""Deterministic, idempotent patcher for MC 26.4 ArPhEx nested sky RenderPass
crashes and Bosses of Mass Destruction (BOMD) GeckoLib 5 model/animation paths.

Root causes fixed:
  1. --target arphex (arphex-26.4.jar, preserves #304 & #313):
     - In NeoForge 26.4.0.32-beta, LevelRenderer.lambda$addSkyPass$0 posts
       RenderLevelStageEvent$AfterSky INSIDE the open COLOR_ONLY sky RenderPass
       (targets.sky) without exposing a RenderPass handle on AfterSky.
     - net/arphex/procedures/RenderTest6Procedure.drawSky(AfterSky) and
       net/arphex/procedures/RenderTest7Procedure.drawSky(AfterSky) both call
       drawStage(event, 1) -> WorldRendererSupport.drawInMainPass(...) ->
       CommandEncoder.createRenderPass(COLOR_DEPTH, ...), immediately crashing
       with IllegalStateException: "Close the existing render pass before
       creating a new one!".
     - net/arphex/procedures/RenderTest9SkyProcedure.afterSky(AfterSky) calls
       ProceduralSky.ceiling/layer -> ProceduralSky.draw(...) ->
       CommandEncoder.createRenderPass(COLOR_ONLY, ...) inside the same open
       sky RenderPass whenever a player is in dimension arphex:the_crawling.
     - Fixes (ClassWriter.COMPUTE_MAXS only):
       * Migrate RenderTest6Procedure.drawSky and RenderTest7Procedure.drawSky
         from RenderLevelStageEvent$AfterSky to RenderLevelStageEvent$AfterLevel
         (which fires after LevelRenderer.render() closes all passes, matching
         drawAfterLevel and letting drawInMainPass() open cleanly in Classic,
         OIT, and Iris Shaders ON/OFF).
       * Make RenderTest9SkyProcedure.afterSky(AfterSky) a clean no-op RETURN
         so entering arphex:the_crawling never triggers a nested sky RenderPass
         crash (nor draws an un-depth-tested opaque box over terrain).
  2. --target bomd (BOMD-Suite-26.4.jar):
     - GeckoLib 5 (GeckoLibResources) scans ONLY assets/<ns>/geckolib/models/**
       and assets/<ns>/geckolib/animations/**, and strips both prefix and suffix
       to build cache keys (<ns>:<name>).
     - BOMD-Suite-26.4.jar still stores all 6 model files under legacy
       assets/bosses_of_mass_destruction/geo/*.geo.json and all 6 animation
       files under assets/bosses_of_mass_destruction/animations/*.animation.json
       (never loaded by GeckoLib 5), and BMDClientRenderers still passes legacy
       "geo/<name>.geo.json" and "animations/<name>.animation.json" paths (14
       LDC sites across void_blossom, gauntlet, obsidilith, lich, comet,
       spore_ball/comet, levitation_block).
     - Fixes (ClassWriter.COMPUTE_MAXS only):
       * Relocate all 12 JSON assets to canonical GeckoLib 5 directories:
         assets/bosses_of_mass_destruction/geckolib/models/<name>.geo.json and
         assets/bosses_of_mass_destruction/geckolib/animations/<name>.animation.json.
       * Strip legacy "geo/" + ".geo.json" and "animations/" + ".animation.json"
         from all 14 LDC string constants in BMDClientRenderers.class so direct
         BakedModelCache / BakedAnimationCache lookups succeed with ZERO
         'Unable to find model' and ZERO 'Superfluous prefix or suffix' errors.

Strict precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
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

ARPHEX_TARGETS = (
    "net/arphex/procedures/RenderTest6Procedure.class",
    "net/arphex/procedures/RenderTest7Procedure.class",
    "net/arphex/procedures/RenderTest9SkyProcedure.class",
)

BOMD_RENDERERS_CLASS = "com/cerbon/bosses_of_mass_destruction/client/render/BMDClientRenderers.class"
BOMD_NAMES = (
    "comet",
    "gauntlet",
    "levitation_block",
    "lich",
    "obsidilith",
    "void_blossom",
)
BOMD_ASSET_MOVES = {
    **{
        f"assets/bosses_of_mass_destruction/geo/{n}.geo.json":
            f"assets/bosses_of_mass_destruction/geckolib/models/{n}.geo.json"
        for n in BOMD_NAMES
    },
    **{
        f"assets/bosses_of_mass_destruction/animations/{n}.animation.json":
            f"assets/bosses_of_mass_destruction/geckolib/animations/{n}.animation.json"
        for n in BOMD_NAMES
    },
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ArphexBomdPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String STAGE_BASE = "net/neoforged/neoforge/client/event/RenderLevelStageEvent";
    static final String AFTER_SKY = STAGE_BASE + "$AfterSky";
    static final String AFTER_LEVEL = STAGE_BASE + "$AfterLevel";
    static final String AFTER_SKY_DESC = "(L" + AFTER_SKY + ";)V";
    static final String AFTER_LEVEL_DESC = "(L" + AFTER_LEVEL + ";)V";
    static final String DRAW_STAGE_DESC = "(L" + STAGE_BASE + ";I)V";
    static final String SUBSCRIBE_EVENT_DESC = "Lnet/neoforged/bus/api/SubscribeEvent;";

    static final String RT6_REL = "net/arphex/procedures/RenderTest6Procedure.class";
    static final String RT7_REL = "net/arphex/procedures/RenderTest7Procedure.class";
    static final String RT9_REL = "net/arphex/procedures/RenderTest9SkyProcedure.class";
    static final String BOMD_REL = "com/cerbon/bosses_of_mass_destruction/client/render/BMDClientRenderers.class";
    static final String BOMD_NS = "bosses_of_mass_destruction";
    static final String ID_OWNER = "net/minecraft/resources/Identifier";
    static final String ID_FROM_DESC = "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;";

    static final Map<String, String> BOMD_LEGACY_MAP = Map.ofEntries(
        Map.entry("geo/comet.geo.json", "comet"),
        Map.entry("geo/gauntlet.geo.json", "gauntlet"),
        Map.entry("geo/levitation_block.geo.json", "levitation_block"),
        Map.entry("geo/lich.geo.json", "lich"),
        Map.entry("geo/obsidilith.geo.json", "obsidilith"),
        Map.entry("geo/void_blossom.geo.json", "void_blossom"),
        Map.entry("animations/comet.animation.json", "comet"),
        Map.entry("animations/gauntlet.animation.json", "gauntlet"),
        Map.entry("animations/levitation_block.animation.json", "levitation_block"),
        Map.entry("animations/lich.animation.json", "lich"),
        Map.entry("animations/obsidilith.animation.json", "obsidilith"),
        Map.entry("animations/void_blossom.animation.json", "void_blossom")
    );

    static final Map<String, Integer> BOMD_EXPECTED_CANONICAL_COUNTS = Map.of(
        "comet", 4,
        "gauntlet", 2,
        "levitation_block", 2,
        "lich", 2,
        "obsidilith", 2,
        "void_blossom", 2
    );

    static final Map<String, Integer> BOMD_EXPECTED_LEGACY_COUNTS = Map.ofEntries(
        Map.entry("geo/comet.geo.json", 2),
        Map.entry("geo/gauntlet.geo.json", 1),
        Map.entry("geo/levitation_block.geo.json", 1),
        Map.entry("geo/lich.geo.json", 1),
        Map.entry("geo/obsidilith.geo.json", 1),
        Map.entry("geo/void_blossom.geo.json", 1),
        Map.entry("animations/comet.animation.json", 2),
        Map.entry("animations/gauntlet.animation.json", 1),
        Map.entry("animations/levitation_block.animation.json", 1),
        Map.entry("animations/lich.animation.json", 1),
        Map.entry("animations/obsidilith.animation.json", 1),
        Map.entry("animations/void_blossom.animation.json", 1)
    );

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: V21ArphexBomdPatcher <arphex|bomd> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        String mode = args[1];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[2]);
        Path outDir = Paths.get(args[3]);
        if ("arphex".equals(target)) {
            System.exit(runArphex(checkOnly, inDir, outDir));
        } else if ("bomd".equals(target)) {
            System.exit(runBomd(checkOnly, inDir, outDir));
        } else {
            System.err.println("PRECOND_FAIL: invalid target " + target);
            System.exit(RC_PRECOND_FAIL);
        }
    }

    static boolean hasSubscribeEvent(MethodNode m) {
        if (m.visibleAnnotations == null) return false;
        for (AnnotationNode an : m.visibleAnnotations) {
            if (SUBSCRIBE_EVENT_DESC.equals(an.desc)) return true;
        }
        return false;
    }

    static int processDrawSkyClass(String rel, boolean checkOnly, Path inDir, Path outDir) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode skyMethod = null;
        MethodNode levelMethod = null;
        for (MethodNode m : cn.methods) {
            if ("drawSky".equals(m.name)) {
                if (AFTER_SKY_DESC.equals(m.desc)) skyMethod = m;
                else if (AFTER_LEVEL_DESC.equals(m.desc)) levelMethod = m;
                else {
                    System.err.println("PRECOND_FAIL: unexpected drawSky desc " + m.desc + " in " + rel);
                    return RC_PRECOND_FAIL;
                }
            }
        }
        if (skyMethod != null && levelMethod != null) {
            System.err.println("PRECOND_FAIL: both AfterSky and AfterLevel drawSky exist in " + rel);
            return RC_PRECOND_FAIL;
        }
        MethodNode target = (skyMethod != null) ? skyMethod : levelMethod;
        if (target == null || !hasSubscribeEvent(target)) {
            System.err.println("PRECOND_FAIL: missing @SubscribeEvent drawSky in " + rel);
            return RC_PRECOND_FAIL;
        }

        boolean callsDrawStage = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ("drawStage".equals(mi.name) && DRAW_STAGE_DESC.equals(mi.desc) && cn.name.equals(mi.owner)) {
                    callsDrawStage = true;
                }
                if (AFTER_SKY.equals(mi.owner)) {
                    System.err.println("PRECOND_FAIL: drawSky invokes AfterSky-specific method " + mi.name + " in " + rel);
                    return RC_PRECOND_FAIL;
                }
            } else if (n instanceof FieldInsnNode fi && AFTER_SKY.equals(fi.owner)) {
                System.err.println("PRECOND_FAIL: drawSky accesses AfterSky-specific field " + fi.name + " in " + rel);
                return RC_PRECOND_FAIL;
            } else if (n instanceof TypeInsnNode ti && AFTER_SKY.equals(ti.desc)) {
                System.err.println("PRECOND_FAIL: drawSky references AfterSky type op in " + rel);
                return RC_PRECOND_FAIL;
            }
        }
        if (!callsDrawStage) {
            System.err.println("PRECOND_FAIL: drawSky does not call drawStage in " + rel);
            return RC_PRECOND_FAIL;
        }

        if (levelMethod != null) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        skyMethod.desc = AFTER_LEVEL_DESC;
        if (skyMethod.localVariables != null) {
            String oldVarDesc = "L" + AFTER_SKY + ";";
            String newVarDesc = "L" + AFTER_LEVEL + ";";
            for (LocalVariableNode lv : skyMethod.localVariables) {
                if (oldVarDesc.equals(lv.desc)) {
                    lv.desc = newVarDesc;
                }
            }
        }
        boolean hasAfterLevelInner = false;
        if (cn.innerClasses != null) {
            for (InnerClassNode ic : cn.innerClasses) {
                if (AFTER_LEVEL.equals(ic.name)) {
                    hasAfterLevelInner = true;
                    break;
                }
            }
        }
        if (!hasAfterLevelInner) {
            if (cn.innerClasses == null) cn.innerClasses = new ArrayList<>();
            cn.innerClasses.add(new InnerClassNode(AFTER_LEVEL, STAGE_BASE, "AfterLevel", Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
    }

    static int processRt9Sky(boolean checkOnly, Path inDir, Path outDir) throws Exception {
        Path src = inDir.resolve(RT9_REL);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + RT9_REL);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if ("afterSky".equals(cand.name) && AFTER_SKY_DESC.equals(cand.desc)) {
                m = cand;
                break;
            }
        }
        if (m == null || !hasSubscribeEvent(m)) {
            System.err.println("PRECOND_FAIL: missing @SubscribeEvent afterSky(AfterSky) in " + RT9_REL);
            return RC_PRECOND_FAIL;
        }

        List<AbstractInsnNode> realInsns = new ArrayList<>();
        boolean callsRenderProceduralSky = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) continue;
            realInsns.add(n);
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "renderProceduralSky".equals(mi.name)) {
                callsRenderProceduralSky = true;
            }
        }

        if (realInsns.size() == 1 && realInsns.get(0).getOpcode() == Opcodes.RETURN) {
            return RC_OK;
        }
        if (!callsRenderProceduralSky) {
            System.err.println("PRECOND_FAIL: unexpected afterSky body in " + RT9_REL + " (realInsns=" + realInsns.size() + ")");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        InsnList noop = new InsnList();
        noop.add(new InsnNode(Opcodes.RETURN));
        m.instructions = noop;
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = null;

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(RT9_REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
    }

    static int runArphex(boolean checkOnly, Path inDir, Path outDir) throws Exception {
        int r6 = processDrawSkyClass(RT6_REL, checkOnly, inDir, outDir);
        int r7 = processDrawSkyClass(RT7_REL, checkOnly, inDir, outDir);
        int r9 = processRt9Sky(checkOnly, inDir, outDir);
        if (r6 == RC_PRECOND_FAIL || r7 == RC_PRECOND_FAIL || r9 == RC_PRECOND_FAIL) {
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            if (r6 == RC_OK && r7 == RC_OK && r9 == RC_OK) {
                System.out.println("CHECK_OK: arphex RenderTest6/7/9Sky already patched");
                return RC_OK;
            }
            System.out.println("CHECK_NEEDS_PATCH: arphex r6=" + r6 + " r7=" + r7 + " r9=" + r9);
            return RC_NEEDS_PATCH;
        }
        return RC_OK;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
            if (!(p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
                return p;
            }
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode q = n.getNext(); q != null; q = q.getNext()) {
            if (!(q instanceof LabelNode || q instanceof LineNumberNode || q instanceof FrameNode)) {
                return q;
            }
        }
        return null;
    }

    static int runBomd(boolean checkOnly, Path inDir, Path outDir) throws Exception {
        Path src = inDir.resolve(BOMD_REL);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + BOMD_REL);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        Map<String, Integer> legacyCounts = new HashMap<>();
        Map<String, Integer> canonicalCounts = new HashMap<>();
        List<LdcInsnNode> legacyNodes = new ArrayList<>();

        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof LdcInsnNode ldc) || !(ldc.cst instanceof String s)) continue;
                AbstractInsnNode prev = prevReal(n);
                AbstractInsnNode next = nextReal(n);
                boolean isBomdIdCall = (prev instanceof LdcInsnNode pLdc && BOMD_NS.equals(pLdc.cst))
                    && (next instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && ID_OWNER.equals(mi.owner)
                        && "fromNamespaceAndPath".equals(mi.name)
                        && ID_FROM_DESC.equals(mi.desc));
                if (BOMD_LEGACY_MAP.containsKey(s)) {
                    if (!isBomdIdCall) {
                        System.err.println("PRECOND_FAIL: legacy GeckoLib string not in Identifier.fromNamespaceAndPath: " + s);
                        return RC_PRECOND_FAIL;
                    }
                    legacyCounts.merge(s, 1, Integer::sum);
                    legacyNodes.add(ldc);
                } else if (isBomdIdCall && BOMD_EXPECTED_CANONICAL_COUNTS.containsKey(s)) {
                    canonicalCounts.merge(s, 1, Integer::sum);
                } else if (s.startsWith("geo/") || s.endsWith(".geo.json") || s.startsWith("animations/") || s.endsWith(".animation.json")) {
                    System.err.println("PRECOND_FAIL: unexpected GeckoLib path literal in BMDClientRenderers: " + s);
                    return RC_PRECOND_FAIL;
                }
            }
        }

        if (legacyCounts.isEmpty() && BOMD_EXPECTED_CANONICAL_COUNTS.equals(canonicalCounts)) {
            if (checkOnly) {
                System.out.println("CHECK_OK: bomd BMDClientRenderers already uses GeckoLib 5 canonical paths");
            }
            return RC_OK;
        }

        if (!BOMD_EXPECTED_LEGACY_COUNTS.equals(legacyCounts) || !canonicalCounts.isEmpty()) {
            System.err.println("PRECOND_FAIL: BMDClientRenderers path counts mismatch legacy=" + legacyCounts + " canonical=" + canonicalCounts);
            return RC_PRECOND_FAIL;
        }

        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: bomd BMDClientRenderers has " + legacyNodes.size() + " legacy GeckoLib 4 paths");
            return RC_NEEDS_PATCH;
        }

        for (LdcInsnNode ldc : legacyNodes) {
            ldc.cst = BOMD_LEGACY_MAP.get((String) ldc.cst);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(BOMD_REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    for env_var in ("OALGO_ASM_DIR", "ASM_LIB_DIR"):
        env_dir = os.environ.get(env_var)
        if env_dir:
            candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set OALGO_ASM_DIR / ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(
    src_jar: pathlib.Path,
    out_jar: pathlib.Path,
    replacements: dict[str, bytes],
    renames: dict[str, str] | None = None,
) -> None:
    renames = renames or {}
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            dst_name = renames.get(name, name)
            if dst_name in replacements:
                data = replacements[dst_name]
                compress_type = zipfile.ZIP_DEFLATED
            elif name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if dst_name.startswith("META-INF/jarjar/") and dst_name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[dst_name] = (data, compress_type)

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def run_java_patcher(
    target: str,
    rel_classes: tuple[str, ...],
    src_jar: pathlib.Path,
    check_only: bool,
    asm_dir: str | None,
) -> tuple[int, dict[str, bytes]]:
    class_bytes: dict[str, bytes] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        names = set(zin.namelist())
        for rel in rel_classes:
            if rel not in names:
                print(f"PRECOND_FAIL: missing {rel} in {src_jar}", file=sys.stderr)
                return 2, {}
            class_bytes[rel] = zin.read(rel)

    asm_cp = find_asm_classpath(asm_dir)
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix=f"v21_{target}_patch_") as td:
        work_dir = pathlib.Path(td)
        in_dir = work_dir / "in"
        out_dir = work_dir / "out"
        cls_dir = work_dir / "classes"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()

        for rel, data in class_bytes.items():
            f = in_dir / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

        java_src = work_dir / "V21ArphexBomdPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        cproc = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(java_src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            sys.stderr.write(cproc.stdout)
            sys.stderr.write(cproc.stderr)
            raise RuntimeError(f"javac failed with rc={cproc.returncode}")

        mode = "check" if check_only else "apply"
        proc = subprocess.run(
            [java, "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "V21ArphexBomdPatcher", target, mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)

        outputs: dict[str, bytes] = {}
        if not check_only and proc.returncode == 0:
            for rel in rel_classes:
                p = out_dir / rel
                if p.is_file():
                    outputs[rel] = p.read_bytes()
        return proc.returncode, outputs


def patch_arphex(src_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool, asm_dir: str | None) -> int:
    rc, outputs = run_java_patcher("arphex", ARPHEX_TARGETS, src_jar, check_only, asm_dir)
    if check_only or rc != 0:
        return rc
    if outputs:
        rewrite_jar_deterministic(src_jar, out_jar, outputs)
    elif out_jar != src_jar:
        shutil.copy2(src_jar, out_jar)
    print(f"PATCH_OK: target=arphex jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
    return 0


def check_bomd_assets(src_jar: pathlib.Path) -> int:
    with zipfile.ZipFile(src_jar, "r") as zin:
        names = set(zin.namelist())
    legacy_present = [k for k in BOMD_ASSET_MOVES if k in names]
    canonical_present = [v for v in BOMD_ASSET_MOVES.values() if v in names]
    total = len(BOMD_ASSET_MOVES)
    if len(canonical_present) == total and not legacy_present:
        return 0
    if len(legacy_present) == total and not canonical_present:
        return 1
    print(
        f"PRECOND_FAIL: bomd assets inconsistent legacy={len(legacy_present)}/{total} "
        f"canonical={len(canonical_present)}/{total}",
        file=sys.stderr,
    )
    return 2


def patch_bomd(src_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool, asm_dir: str | None) -> int:
    asset_state = check_bomd_assets(src_jar)
    if asset_state == 2:
        return 2

    rc, outputs = run_java_patcher("bomd", (BOMD_RENDERERS_CLASS,), src_jar, check_only, asm_dir)
    if rc == 2:
        return 2

    if check_only:
        if asset_state == 0 and rc == 0:
            print("CHECK_OK: bomd assets and BMDClientRenderers already migrated to GeckoLib 5")
            return 0
        print(f"CHECK_NEEDS_PATCH: bomd assets={asset_state} bytecode={rc}")
        return 1

    renames = BOMD_ASSET_MOVES if asset_state == 1 else {}
    if outputs or renames:
        rewrite_jar_deterministic(src_jar, out_jar, outputs, renames=renames)
    elif out_jar != src_jar:
        shutil.copy2(src_jar, out_jar)
    print(f"PATCH_OK: target=bomd jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fix ArPhEx nested AfterSky RenderPass crashes and BOMD GeckoLib 5 model/animation paths."
    )
    parser.add_argument("--target", required=True, choices=("arphex", "bomd"), help="Target JAR profile")
    parser.add_argument("--jar", required=True, help="Path to target JAR")
    parser.add_argument("--out", default=None, help="Output JAR path (defaults to in-place --jar)")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition failed)")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    src_jar = pathlib.Path(args.jar).resolve()
    out_jar = pathlib.Path(args.out).resolve() if args.out else src_jar
    if not src_jar.is_file():
        print(f"PRECOND_FAIL: JAR not found: {src_jar}", file=sys.stderr)
        return 2

    if args.target == "arphex":
        return patch_arphex(src_jar, out_jar, args.check, args.asm_dir)
    return patch_bomd(src_jar, out_jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
