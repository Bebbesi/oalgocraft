#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for Create-Suite entity AI & chunk-leak bugs (#3584).

Fixes (`Create-Suite-26.4.jar`, `merged-suites-v4`):
1. `com.railwayteam.railways.content.conductor.ConductorEntity.tick()`:
   - Replaces permanent `TicketType.FORCED` (timeout=0L, persisted, never removed by
     `stopViewing()`/`remove()`/`die()`) with expiring `TicketType.ENDER_PEARL` (40t TTL,
     LOADING|SIMULATION|KEEP_DIMENSION_ACTIVE, non-persistent) and throttles the
     `(2*viewDistance+1)^2` ticket loop to `(tickCount % 15) == 0` (every 0.75s, <2s TTL),
     eliminating the permanent chunk-loading leak and reducing ChunkPos spam 15x.
2. `net.dshbwlto.createbionics.entity.custom.MatchboxEntity.tick()`:
   - Throttles the discarded A* `navigation.createPath(owner.getOnPos(), 0)` block to
     `(tickCount & 15) == 0`, preserving `WallClimberNavigation.pathToPosition` updates
     while cutting wasted A* pathfinding by 93.75%.
3. `net.dshbwlto.createbionics.entity.custom.OxhaulerEntity.tick()`:
   - Guards the 3 multipart `BlockPos.betweenClosed` plough/harvester/drill loops with
     `!level().isClientSide() && (tickCount & 1) == 0`, stopping client-side ghost
     `setBlock`/`destroyBlock` calls and halving server block-scan CPU.
4. `net.dshbwlto.createbionics.entity.custom.RepleteEntity.aiStep()`:
   - Throttles the 6-tail-part `BlockPos.betweenClosed` fluid-suction scan to
     `(tickCount & 3) == 0` (4x less `getBlockState`/`getFluidState` CPU).
5. `net.dshbwlto.createbionics.entity.custom.OrganEntity.tick()`:
   - Throttles the 100-block `level().getNearestPlayer(this, 100.0)` dev check to
     `(tickCount & 15) == 0` (16x less scan CPU).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Create-Suite-26.4.jar")
MC_MERGED_CANDIDATES = (
    Path(r"C:\oalgocraft\_build\gpucraft-repo\port\mods-src\gpucraft\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
)
NF_UNIVERSAL_CANDIDATES = (
    Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar"),
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_MAP = (
    ("conductor", "com/railwayteam/railways/content/conductor/ConductorEntity.class"),
    ("matchbox", "net/dshbwlto/createbionics/entity/custom/MatchboxEntity.class"),
    ("oxhauler", "net/dshbwlto/createbionics/entity/custom/OxhaulerEntity.class"),
    ("replete", "net/dshbwlto/createbionics/entity/custom/RepleteEntity.class"),
    ("organ", "net/dshbwlto/createbionics/entity/custom/OrganEntity.class"),
)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchCreateEntityAi {
    private static final String CONDUCTOR = "com/railwayteam/railways/content/conductor/ConductorEntity";
    private static final String MATCHBOX = "net/dshbwlto/createbionics/entity/custom/MatchboxEntity";
    private static final String OXHAULER = "net/dshbwlto/createbionics/entity/custom/OxhaulerEntity";
    private static final String REPLETE = "net/dshbwlto/createbionics/entity/custom/RepleteEntity";
    private static final String ORGAN = "net/dshbwlto/createbionics/entity/custom/OrganEntity";
    private static final String TICKET_TYPE = "net/minecraft/server/level/TicketType";
    private static final String LEVEL = "net/minecraft/world/level/Level";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String target = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean already = switch (target) {
            case "conductor" -> patchConductor(cn, mode);
            case "matchbox" -> patchMatchbox(cn, mode);
            case "oxhauler" -> patchOxhauler(cn, mode);
            case "replete" -> patchReplete(cn, mode);
            case "organ" -> patchOrgan(cn, mode);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        };

        if ("check".equals(mode)) {
            System.out.println(already ? "PATCHED" : "UNPATCHED");
            System.exit(already ? 0 : 1);
        }
        if (already) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED " + target);
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + target);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean patchConductor(ClassNode cn, String mode) {
        if (!CONDUCTOR.equals(cn.name)) throw new IllegalStateException("Unexpected: " + cn.name);
        MethodNode mn = findMethod(cn, "tick", "()V");
        boolean hasForced = false;
        boolean hasEnderPearl = false;
        boolean hasMod15 = false;
        FieldInsnNode forcedNode = null;
        JumpInsnNode viewerIf = null;

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && TICKET_TYPE.equals(fi.owner)) {
                if ("FORCED".equals(fi.name)) { hasForced = true; forcedNode = fi; }
                if ("ENDER_PEARL".equals(fi.name)) hasEnderPearl = true;
            }
            if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 15) {
                if (nextReal(ii) != null && nextReal(ii).getOpcode() == Opcodes.IREM) hasMod15 = true;
            }
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                    && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti);
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    viewerIf = ji;
                }
            }
        }
        if (hasEnderPearl && !hasForced && hasMod15) return true;
        if ("check".equals(mode)) return false;
        if (forcedNode == null || viewerIf == null) {
            throw new IllegalStateException("Anchors not found in ConductorEntity.tick (forced=" + forcedNode + ", viewerIf=" + viewerIf + ")");
        }
        forcedNode.name = "ENDER_PEARL";

        // Insert `if (this.tickCount % 15 != 0) goto viewerIf.label;` right after `astore_3` (before SectionPos.of(blockPosition))
        AbstractInsnNode castNode = nextReal(viewerIf); // CHECKCAST ServerPlayer
        AbstractInsnNode astoreNode = nextReal(nextReal(castNode)); // ASTORE 3 (after ALOAD 4; CHECKCAST; ASTORE 3)
        AbstractInsnNode insertBefore = null;
        for (AbstractInsnNode cur = viewerIf.getNext(); cur != null; cur = cur.getNext()) {
            if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                insertBefore = cur.getNext();
                break;
            }
        }
        if (insertBefore == null) throw new IllegalStateException("Could not find ASTORE 3 in ConductorEntity.tick");

        InsnList inj = new InsnList();
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, CONDUCTOR, "tickCount", "I"));
        inj.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        inj.add(new InsnNode(Opcodes.IREM));
        inj.add(new JumpInsnNode(Opcodes.IFNE, viewerIf.label));
        mn.instructions.insertBefore(insertBefore, inj);
        return false;
    }

    private static boolean patchMatchbox(ClassNode cn, String mode) {
        if (!MATCHBOX.equals(cn.name)) throw new IllegalStateException("Unexpected: " + cn.name);
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (hasTickCountAnd(mn, 15)) return true;
        if ("check".equals(mode)) return false;

        // Find `invokevirtual isTame()Z; ifeq L57`
        AbstractInsnNode aloadTame = null;
        LabelNode skipLabel = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "isTame".equals(mi.name) && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode next = nextReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                        && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    aloadTame = prev;
                    skipLabel = ji.label;
                    break;
                }
            }
        }
        if (aloadTame == null || skipLabel == null) throw new IllegalStateException("Matchbox isTame anchor not found");
        insertTickCountMaskGuard(mn, aloadTame, skipLabel, MATCHBOX, 15);
        return false;
    }

    private static boolean patchOxhauler(ClassNode cn, String mode) {
        if (!OXHAULER.equals(cn.name)) throw new IllegalStateException("Unexpected: " + cn.name);
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (hasTickCountAnd(mn, 1)) return true;
        if ("check".equals(mode)) return false;

        // Guard plough/harvester/drill block between `invokevirtual isPlough()Z` and `invokevirtual isInWater()Z`
        AbstractInsnNode aloadPlough = null;
        LabelNode waterLabel = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "isPlough".equals(mi.name) && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    aloadPlough = prev;
                }
            }
            if (aloadPlough != null && insn instanceof MethodInsnNode mi && "isInWater".equals(mi.name) && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode) {
                    // Find label immediately before `prev`
                    AbstractInsnNode back = prev.getPrevious();
                    while (back != null && !(back instanceof LabelNode)) back = back.getPrevious();
                    if (back instanceof LabelNode ln) {
                        waterLabel = ln;
                        break;
                    }
                }
            }
        }
        if (aloadPlough == null || waterLabel == null) throw new IllegalStateException("Oxhauler plough/water anchors not found");

        InsnList inj = new InsnList();
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OXHAULER, "level", "()L" + LEVEL + ";", false));
        inj.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        inj.add(new JumpInsnNode(Opcodes.IFNE, waterLabel));
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, OXHAULER, "tickCount", "I"));
        inj.add(new InsnNode(Opcodes.ICONST_1));
        inj.add(new InsnNode(Opcodes.IAND));
        inj.add(new JumpInsnNode(Opcodes.IFNE, waterLabel));
        mn.instructions.insertBefore(aloadPlough, inj);
        return false;
    }

    private static boolean patchReplete(ClassNode cn, String mode) {
        if (!REPLETE.equals(cn.name)) throw new IllegalStateException("Unexpected: " + cn.name);
        MethodNode mn = findMethod(cn, "aiStep", "()V");
        if (hasTickCountAnd(mn, 3)) return true;
        if ("check".equals(mode)) return false;

        // Guard the server fluid-suction block right after the client particle `if` (`getSynchedFluid()` loop -> `super.aiStep()`)
        AbstractInsnNode aloadServerCheck = null;
        LabelNode superLabel = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "getSynchedFluid".equals(mi.name)) {
                // Step back to `aload_0; invokevirtual level(); invokevirtual isClientSide(); ifne L330`
                AbstractInsnNode cur = insn;
                while (cur != null) {
                    if (cur instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        superLabel = ji.label;
                        AbstractInsnNode back = prevReal(cur); // isClientSide
                        if (back instanceof MethodInsnNode m2 && "isClientSide".equals(m2.name)) {
                            aloadServerCheck = prevReal(prevReal(m2)); // aload_0
                            break;
                        }
                    }
                    cur = cur.getPrevious();
                }
                if (aloadServerCheck != null) break;
            }
        }
        if (aloadServerCheck == null || superLabel == null) throw new IllegalStateException("Replete fluid anchor not found");
        insertTickCountMaskGuard(mn, aloadServerCheck, superLabel, REPLETE, 3);
        return false;
    }

    private static boolean patchOrgan(ClassNode cn, String mode) {
        if (!ORGAN.equals(cn.name)) throw new IllegalStateException("Unexpected: " + cn.name);
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (hasTickCountAnd(mn, 15)) return true;
        if ("check".equals(mode)) return false;

        // Guard `aload_0; invokevirtual level(); aload_0; ldc 100.0; invokevirtual getNearestPlayer; astore_1` ... up to `isSitting()`
        AbstractInsnNode aloadScan = null;
        LabelNode sittingLabel = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "getNearestPlayer".equals(mi.name)) {
                // prev: ldc 100.0, aload_0, invokevirtual level, aload_0
                AbstractInsnNode p = prevReal(prevReal(prevReal(prevReal(mi))));
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    aloadScan = p;
                }
            }
            if (aloadScan != null && insn instanceof MethodInsnNode mi && "isSitting".equals(mi.name) && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode back = prev.getPrevious();
                while (back != null && !(back instanceof LabelNode)) back = back.getPrevious();
                if (back instanceof LabelNode ln) {
                    sittingLabel = ln;
                    break;
                }
            }
        }
        if (aloadScan == null || sittingLabel == null) throw new IllegalStateException("Organ scan anchors not found");
        // Initialize slot 1 to null so the existing StackMapTable frame at sittingLabel (locals: [OrganEntity, Player]) stays valid.
        InsnList inj = new InsnList();
        inj.add(new InsnNode(Opcodes.ACONST_NULL));
        inj.add(new VarInsnNode(Opcodes.ASTORE, 1));
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, ORGAN, "tickCount", "I"));
        inj.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        inj.add(new InsnNode(Opcodes.IAND));
        inj.add(new JumpInsnNode(Opcodes.IFNE, sittingLabel));
        mn.instructions.insertBefore(aloadScan, inj);
        return false;
    }

    private static boolean hasTickCountAnd(MethodNode mn, int mask) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && "tickCount".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = nextReal(n1);
                if (n2 != null && n2.getOpcode() == Opcodes.IAND) {
                    if (mask == 1 && n1.getOpcode() == Opcodes.ICONST_1) return true;
                    if (mask == 3 && n1.getOpcode() == Opcodes.ICONST_3) return true;
                    if (n1 instanceof IntInsnNode ii && ii.operand == mask) return true;
                }
            }
        }
        return false;
    }

    private static void insertTickCountMaskGuard(MethodNode mn, AbstractInsnNode anchor, LabelNode skipLabel, String owner, int mask) {
        InsnList inj = new InsnList();
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "tickCount", "I"));
        if (mask == 1) inj.add(new InsnNode(Opcodes.ICONST_1));
        else if (mask == 3) inj.add(new InsnNode(Opcodes.ICONST_3));
        else inj.add(new IntInsnNode(Opcodes.BIPUSH, mask));
        inj.add(new InsnNode(Opcodes.IAND));
        inj.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));
        mn.instructions.insertBefore(anchor, inj);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }

    private static void verifyBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(checked.name, mn);
        }
    }
}
"""

JAVA_JVM_CHECK = r"""
import java.io.File;
import java.net.URL;
import java.net.URLClassLoader;
import java.util.ArrayList;
import java.util.List;

public class JvmVerifyLoad {
    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        int split = 0;
        for (int i = 0; i < args.length; i++) {
            if ("--".equals(args[i])) { split = i + 1; break; }
            urls.add(new File(args[i]).toURI().toURL());
        }
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), JvmVerifyLoad.class.getClassLoader())) {
            for (int i = split; i < args.length; i++) {
                Class<?> c = Class.forName(args[i], false, cl);
                c.getDeclaredMethods();
            }
        }
        System.out.println("VERIFIED_ALL");
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_jdk_tool(name: str) -> str:
    for base in (r"C:\oalgocraft\_build\jdk25", r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot", os.environ.get("JAVA_HOME")):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def compile_helpers(tmp: Path, asm_cp: str) -> None:
    javac = find_jdk_tool("javac")
    s1 = tmp / "PatchCreateEntityAi.java"
    s2 = tmp / "JvmVerifyLoad.java"
    s1.write_text(JAVA_HELPER, encoding="utf-8")
    s2.write_text(JAVA_JVM_CHECK, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(s1), str(s2)], check=True)


def run_helper(tmp: Path, asm_cp: str, mode: str, target: str, inp: Path, outp: Path | None = None) -> subprocess.CompletedProcess[str]:
    java = find_jdk_tool("java")
    cmd = [java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchCreateEntityAi", mode, target, str(inp)]
    if outp is not None:
        cmd.append(str(outp))
    return subprocess.run(cmd, capture_output=True, text=True)


def jvm_verify(tmp: Path, jar_path: Path) -> str:
    java = find_jdk_tool("java")
    extra = [str(jar_path)]
    jij_dir = tmp / "jij"
    jij_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, n in enumerate(zf.namelist()):
            if n.endswith(".jar"):
                out = jij_dir / f"nested_{i}.jar"
                out.write_bytes(zf.read(n))
                extra.append(str(out))
    for cand in (*MC_MERGED_CANDIDATES, *NF_UNIVERSAL_CANDIDATES):
        if cand.is_file():
            extra.append(str(cand))
    if len(extra) < 3:
        return "SKIPPED_NO_MC_CP"
    libs_root = Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries")
    if libs_root.is_dir():
        for lib in sorted(libs_root.rglob("*.jar")):
            extra.append(str(lib))
    dot_classes = [entry[:-6].replace("/", ".") for _, entry in TARGET_MAP]
    cmd = [java, "-Xverify:all", "-cp", str(tmp), "JvmVerifyLoad", *extra, "--", *dot_classes]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"JVM -Xverify:all failed: {res.stdout}\n{res.stderr}")
    return res.stdout.strip()


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, updates[info.filename])
                else:
                    ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ni.compress_type = info.compress_type
                    ni.external_attr = info.external_attr
                    zout.writestr(ni, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path) -> str:
    asm_cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helpers(tmp, asm_cp)
        patched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in TARGET_MAP:
                p = tmp / f"{key}.class"
                p.write_bytes(zf.read(entry))
                res = run_helper(tmp, asm_cp, "check", key, p)
                if res.returncode == 0 and res.stdout.strip() == "PATCHED":
                    patched += 1
        return "PATCHED" if patched == len(TARGET_MAP) else f"UNPATCHED ({patched}/{len(TARGET_MAP)})"


def apply_jar(jar_path: Path, verify_jvm: bool = True) -> tuple[str, str]:
    asm_cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helpers(tmp, asm_cp)
        updates: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in TARGET_MAP:
                inp = tmp / f"{key}_in.class"
                outp = tmp / f"{key}_out.class"
                inp.write_bytes(zf.read(entry))
                res = run_helper(tmp, asm_cp, "patch", key, inp, outp)
                if res.returncode != 0:
                    raise RuntimeError(f"Patch failed for {key}: {res.stdout}\n{res.stderr}")
                if not res.stdout.strip().startswith("ALREADY_PATCHED"):
                    updates[entry] = outp.read_bytes()
        if updates:
            rewrite_jar(jar_path, updates)
        jvm_st = jvm_verify(tmp, jar_path) if verify_jvm else "SKIPPED"
        return ("ALREADY_PATCHED" if not updates else "PATCHED"), jvm_st


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "r1.jar"
        c2 = tmp / "r2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        r1, jvm1 = apply_jar(c1, True)
        h1 = sha256_file(c1)
        r1b, _ = apply_jar(c1, False)
        h1b = sha256_file(c1)
        apply_jar(c2, False)
        h2 = sha256_file(c2)
        chk = check_jar(c1)
        bad, bad_jij = verify_jar_integrity(c1)

        asm_cp = os.pathsep.join(find_asm_jars())
        compile_helpers(tmp, asm_cp)
        neg_cls = tmp / "neg.class"
        with zipfile.ZipFile(c1, "r") as zf:
            neg_cls.write_bytes(zf.read(TARGET_MAP[1][1]))
        neg_ok = run_helper(tmp, asm_cp, "check", "conductor", neg_cls).returncode != 0

        idem = (h1 == h1b) and (r1b == "ALREADY_PATCHED")
        det = h1 == h2
        print(
            f"r1={r1} check={chk} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={bad} bad_jij={len(bad_jij)} jvm={jvm1} sha={h1[:12]}"
        )
        return 0 if (idem and det and neg_ok and bad is None and not bad_jij and chk == "PATCHED") else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    if args.check:
        st = check_jar(args.jar)
        print(st)
        return 0 if st == "PATCHED" else 1
    if args.apply:
        st, jvm_st = apply_jar(args.jar, True)
        bad, bad_jij = verify_jar_integrity(args.jar)
        if bad is not None or bad_jij:
            raise RuntimeError(f"Integrity failed: testzip={bad}, bad_jij={bad_jij}")
        print(f"{st} jvm={jvm_st} size={args.jar.stat().st_size} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
