#!/usr/bin/env python3
"""
p3r Log Cleanup Wave B (MC 26.4) - Runtime Server & Client Error / Spam Fixes.

Root causes (measured on dedicated server & client logs):
1. Supplementaries (`Supplementaries-Suite-26.4.jar` / `supplementaries-*.jar`):
   `CapabilityHandler.lambda$static$0()` registers the `supplementaries:antique_ink`
   data attachment with `AntiquableAttachment.CODEC.fieldOf("antique_ink")` (required
   field). Legacy 1.21.1 structure templates (e.g. Twilight Treehouses signs) store
   `"supplementaries:antique_ink": 0b` (bare ByteTag rather than CompoundTag
   `{"antique_ink": 0b}`). NeoForge 26.4's `AttachmentHolder.deserializeAttachments`
   passes an empty `ValueInput` via `rawChildOrEmpty`, causing `fieldOf` to fail
   with `IllegalStateException: Unable to read attachment due to an internal codec
   error` (14x-28x server ERROR stack traces on chunk generation).
2. Mantle (`Mantle-26.4-1.11-port.5.jar`):
   `BlockEntityPacket.handleThreadsafe` and `BlockEntityPacket.getBlockEntity` log
   `Mantle.logger.error("Failed to handle packet {}: No block entity at {}", ...)`
   and `World is not loaded at {}` when client-bound sync packets (such as Tinkers'
   Construct `FluidUpdatePacket`) arrive during normal chunk unload/load or block
   break races (42x spurious client ERROR lines).
3. YUNG's Better End Island (`Yungs-Suite-26.4.jar`):
   `ServerLevelMixin.betterendisland_tickInitialDragonSummonTrigger` calls
   `doInitialDragonSpawn()` every 5 ticks whenever any player is within 25 blocks of
   (0, 0) in The End while `!hasDragonEverSpawned && respawnStage == null`. If the 4
   summoning crystals are not present, `doInitialDragonSpawn()` and `spawnDragon(true)`
   spam `INFO: Starting initial dragon fight!` and
   `WARN: Unable to find all 4 summoning crystals. This shouldn't happen!` 4x/sec
   (114x server WARN lines in ~28s).

Fixes (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly commutative with all prior Mantle/Supplementaries/Yungs-Suite
patches, preserving ZIP_STORED on directories and nested *.jar entries):
1. `CapabilityHandler.lambda$static$0`: replaces `Codec.fieldOf("antique_ink")`
   with `Codec.lenientOptionalFieldOf("antique_ink", new AntiquableAttachment(false))`,
   preserving full modern `{"antique_ink": true/false}` round-tripping while cleanly
   defaulting legacy/empty tags to `false` with zero exceptions.
2. `BlockEntityPacket`: downgrades the two benign chunk/BE-race `Logger.error` calls
   (`No block entity at {}` and `World is not loaded at {}`) to `Logger.debug`,
   keeping genuine `Block entity type mismatch` at `ERROR`.
3. `EnderDragonFightMixin`: downgrades `doInitialDragonSpawn` (`Starting initial
   dragon fight!`, `info` -> `debug`) and `spawnDragon` missing-crystals log
   (`Unable to find all 4 summoning crystals...`, `warn` -> `debug`), while keeping
   `INFO: Found all crystals, starting initial dragon spawn.` when the fight actually
   starts and preserving 100% of dragon summoning behavior.

Usage:
  python -B port/tools/patch_swarm_p3r_log_cleanup_wave_b_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3r_log_cleanup_wave_b_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SUPP_CLS = "net/mehvahdjukaar/supplementaries/platform/CapabilityHandler.class"
SUPP_MARKER = "META-INF/oalgo-p3r-wave-b-supp-ink-26.4.marker"
SUPP_MARKER_VAL = b"p3r-wave-b-supp-ink-v1\n"

MANTLE_CLS = "slimeknights/mantle/network/packet/BlockEntityPacket.class"
MANTLE_MARKER = "META-INF/oalgo-p3r-wave-b-mantle-packet-26.4.marker"
MANTLE_MARKER_VAL = b"p3r-wave-b-mantle-packet-v1\n"

BEI_CLS = "com/yungnickyoung/minecraft/betterendisland/mixin/EnderDragonFightMixin.class"
BEI_MARKER = "META-INF/oalgo-p3r-wave-b-bei-crystals-26.4.marker"
BEI_MARKER_VAL = b"p3r-wave-b-bei-crystals-v1\n"

TARGETS = (
    ("supp", SUPP_CLS, SUPP_MARKER, SUPP_MARKER_VAL),
    ("mantle", MANTLE_CLS, MANTLE_MARKER, MANTLE_MARKER_VAL),
    ("bei", BEI_CLS, BEI_MARKER, BEI_MARKER_VAL),
)

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(SF|DSA|RSA|EC)$", re.IGNORECASE)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;

public final class PatchP3rLogCleanupWaveB {
    private static final String SUPP_CLS =
        "net/mehvahdjukaar/supplementaries/platform/CapabilityHandler";
    private static final String ANTIQUABLE_CLS =
        "net/mehvahdjukaar/supplementaries/platform/CapabilityHandler$AntiquableAttachment";
    private static final String CODEC_OWNER = "com/mojang/serialization/Codec";
    private static final String FIELD_OF_DESC =
        "(Ljava/lang/String;)Lcom/mojang/serialization/MapCodec;";
    private static final String LENIENT_OPT_DESC =
        "(Ljava/lang/String;Ljava/lang/Object;)Lcom/mojang/serialization/MapCodec;";

    private static final String MANTLE_CLS =
        "slimeknights/mantle/network/packet/BlockEntityPacket";
    private static final String LOG4J_LOGGER = "org/apache/logging/log4j/Logger";
    private static final String LOG_TWO_ARGS =
        "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V";
    private static final String LOG_ONE_ARG = "(Ljava/lang/String;)V";

    private static final String BEI_CLS =
        "com/yungnickyoung/minecraft/betterendisland/mixin/EnderDragonFightMixin";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException(
                "Usage: PatchP3rLogCleanupWaveB <kind:supp|mantle|bei> <mode:check|apply> <classFile>"
            );
        }
        String kind = args[0];
        String mode = args[1];
        Path clsPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(clsPath);

        boolean patched = switch (kind) {
            case "supp" -> isSuppPatched(raw);
            case "mantle" -> isMantlePatched(raw);
            case "bei" -> isBeiPatched(raw);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };

        if ("check".equals(mode)) {
            System.out.println("CHECK " + kind + "=" + patched);
            System.exit(patched ? 0 : 1);
            return;
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] out = patched ? raw : switch (kind) {
            case "supp" -> patchSupp(raw);
            case "mantle" -> patchMantle(raw);
            case "bei" -> patchBei(raw);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };

        verifyClass(kind, out);
        Files.write(clsPath, out);
        System.out.println("APPLIED " + kind + " changed=" + (!patched) + " verified=1/1");
    }

    private static void verifyClass(String label, byte[] bytecode) {
        ClassReader cr = new ClassReader(bytecode);
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(cr, false, new PrintWriter(sw));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + label + "." + mn.name + mn.desc + ": " + e.getMessage(),
                    e
                );
            }
        }
    }

    // ---- 1. Supplementaries: antique_ink attachment codec ----

    private static boolean isSuppPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (!"()Lnet/neoforged/neoforge/attachment/AttachmentType;".equals(mn.desc)) {
                continue;
            }
            boolean sawAntiqueInk = false;
            boolean sawLenient = false;
            boolean sawFieldOf = false;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && "antique_ink".equals(ldc.cst)) {
                    sawAntiqueInk = true;
                } else if (sawAntiqueInk && insn instanceof MethodInsnNode mi && CODEC_OWNER.equals(mi.owner)) {
                    if ("lenientOptionalFieldOf".equals(mi.name) && LENIENT_OPT_DESC.equals(mi.desc)) {
                        sawLenient = true;
                    } else if ("fieldOf".equals(mi.name) && FIELD_OF_DESC.equals(mi.desc)) {
                        sawFieldOf = true;
                    }
                }
            }
            if (sawAntiqueInk) {
                return sawLenient && !sawFieldOf;
            }
        }
        throw new IllegalStateException("Could not find antique_ink AttachmentType factory method in " + SUPP_CLS);
    }

    private static byte[] patchSupp(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        int patchedCount = 0;
        for (MethodNode mn : cn.methods) {
            if (!"()Lnet/neoforged/neoforge/attachment/AttachmentType;".equals(mn.desc)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && CODEC_OWNER.equals(mi.owner)
                        && "fieldOf".equals(mi.name)
                        && FIELD_OF_DESC.equals(mi.desc)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof LdcInsnNode ldc && "antique_ink".equals(ldc.cst)) {
                        InsnList repl = new InsnList();
                        repl.add(new TypeInsnNode(Opcodes.NEW, ANTIQUABLE_CLS));
                        repl.add(new InsnNode(Opcodes.DUP));
                        repl.add(new InsnNode(Opcodes.ICONST_0));
                        repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ANTIQUABLE_CLS, "<init>", "(Z)V", false));
                        repl.add(new MethodInsnNode(
                            Opcodes.INVOKEINTERFACE, CODEC_OWNER, "lenientOptionalFieldOf", LENIENT_OPT_DESC, true
                        ));
                        mn.instructions.insertBefore(mi, repl);
                        mn.instructions.remove(mi);
                        patchedCount++;
                        break;
                    }
                }
            }
        }
        if (patchedCount != 1) {
            throw new IllegalStateException("Expected 1 antique_ink Codec.fieldOf site, patched " + patchedCount);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // ---- 2. Mantle: BlockEntityPacket benign race log level ----

    private static boolean isMantlePatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        boolean handlePatched = false;
        boolean getBePatched = false;
        boolean foundHandle = false;
        boolean foundGetBe = false;
        for (MethodNode mn : cn.methods) {
            if ("handleThreadsafe".equals(mn.name)) {
                foundHandle = true;
                String state = checkLogLevelAfterLdc(mn, "Failed to handle packet {}: No block entity at {}", LOG_TWO_ARGS);
                if ("debug".equals(state)) {
                    handlePatched = true;
                }
            } else if ("getBlockEntity".equals(mn.name)
                    && "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Ljava/lang/Object;)Lnet/minecraft/world/level/block/entity/BlockEntity;".equals(mn.desc)) {
                foundGetBe = true;
                String state = checkLogLevelAfterLdc(mn, "Failed to handle packet {}: World is not loaded at {}", LOG_TWO_ARGS);
                if ("debug".equals(state)) {
                    getBePatched = true;
                }
            }
        }
        if (!foundHandle || !foundGetBe) {
            throw new IllegalStateException("Missing expected methods in " + MANTLE_CLS);
        }
        return handlePatched && getBePatched;
    }

    private static byte[] patchMantle(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        int patchedCount = 0;
        for (MethodNode mn : cn.methods) {
            if ("handleThreadsafe".equals(mn.name)) {
                if (rewriteLogLevelAfterLdc(mn, "Failed to handle packet {}: No block entity at {}", LOG_TWO_ARGS, "error", "debug")) {
                    patchedCount++;
                }
            } else if ("getBlockEntity".equals(mn.name)
                    && "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Ljava/lang/Object;)Lnet/minecraft/world/level/block/entity/BlockEntity;".equals(mn.desc)) {
                if (rewriteLogLevelAfterLdc(mn, "Failed to handle packet {}: World is not loaded at {}", LOG_TWO_ARGS, "error", "debug")) {
                    patchedCount++;
                }
            }
        }
        if (patchedCount != 2) {
            throw new IllegalStateException("Expected 2 Mantle BlockEntityPacket log sites, patched " + patchedCount);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // ---- 3. BetterEndIsland: EnderDragonFightMixin summoning crystals spam ----

    private static boolean isBeiPatched(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        boolean initPatched = false;
        boolean spawnPatched = false;
        boolean foundInit = false;
        boolean foundSpawn = false;
        for (MethodNode mn : cn.methods) {
            if ("doInitialDragonSpawn".equals(mn.name) && "()V".equals(mn.desc)) {
                foundInit = true;
                String state = checkLogLevelAfterLdc(mn, "Starting initial dragon fight!", LOG_ONE_ARG);
                if ("debug".equals(state)) {
                    initPatched = true;
                }
            } else if ("spawnDragon".equals(mn.name) && "(Z)V".equals(mn.desc)) {
                foundSpawn = true;
                String state = checkLogLevelAfterLdc(mn, "Unable to find all 4 summoning crystals. This shouldn't happen!", LOG_ONE_ARG);
                if ("debug".equals(state)) {
                    spawnPatched = true;
                }
            }
        }
        if (!foundInit || !foundSpawn) {
            throw new IllegalStateException("Missing expected methods in " + BEI_CLS);
        }
        return initPatched && spawnPatched;
    }

    private static byte[] patchBei(byte[] bytecode) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytecode).accept(cn, 0);
        int patchedCount = 0;
        for (MethodNode mn : cn.methods) {
            if ("doInitialDragonSpawn".equals(mn.name) && "()V".equals(mn.desc)) {
                if (rewriteLogLevelAfterLdc(mn, "Starting initial dragon fight!", LOG_ONE_ARG, "info", "debug")) {
                    patchedCount++;
                }
            } else if ("spawnDragon".equals(mn.name) && "(Z)V".equals(mn.desc)) {
                if (rewriteLogLevelAfterLdc(mn, "Unable to find all 4 summoning crystals. This shouldn't happen!", LOG_ONE_ARG, "warn", "debug")) {
                    patchedCount++;
                }
            }
        }
        if (patchedCount != 2) {
            throw new IllegalStateException("Expected 2 BetterEndIsland log sites, patched " + patchedCount);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p.getOpcode() < 0)) {
            p = p.getPrevious();
        }
        return p;
    }

    private static String checkLogLevelAfterLdc(MethodNode mn, String msg, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && msg.equals(ldc.cst)) {
                AbstractInsnNode cur = insn.getNext();
                int steps = 0;
                while (cur != null && steps < 8) {
                    if (cur instanceof MethodInsnNode mi
                            && LOG4J_LOGGER.equals(mi.owner)
                            && desc.equals(mi.desc)) {
                        return mi.name;
                    }
                    if (cur.getOpcode() >= 0) {
                        steps++;
                    }
                    cur = cur.getNext();
                }
            }
        }
        throw new IllegalStateException("Could not find logger call for message '" + msg + "' in " + mn.name + mn.desc);
    }

    private static boolean rewriteLogLevelAfterLdc(
        MethodNode mn, String msg, String desc, String expectedFrom, String targetTo
    ) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && msg.equals(ldc.cst)) {
                AbstractInsnNode cur = insn.getNext();
                int steps = 0;
                while (cur != null && steps < 8) {
                    if (cur instanceof MethodInsnNode mi
                            && LOG4J_LOGGER.equals(mi.owner)
                            && desc.equals(mi.desc)) {
                        if (targetTo.equals(mi.name)) {
                            return true;
                        }
                        if (!expectedFrom.equals(mi.name)) {
                            throw new IllegalStateException(
                                "Unexpected logger method " + mi.name + " for '" + msg + "' in " + mn.name
                            );
                        }
                        mi.name = targetTo;
                        return true;
                    }
                    if (cur.getOpcode() >= 0) {
                        steps++;
                    }
                    cur = cur.getNext();
                }
            }
        }
        return false;
    }
}
"""


def find_jdk() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        j = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        jc = Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        if j.is_file() and jc.is_file():
            return str(j), str(jc)
    j = shutil.which("java")
    jc = shutil.which("javac")
    if j and jc:
        return j, jc
    raise RuntimeError("Could not locate java and javac (set JAVA_HOME or PATH)")


def find_asm_jars(extra_dirs: list[Path] | None = None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    candidates: list[Path] = []
    if extra_dirs:
        candidates.extend(extra_dirs)
    env_dir = os.environ.get("OALGOCRAFT_ASM_DIR")
    if env_dir:
        for part in env_dir.split(os.pathsep):
            if part.strip():
                candidates.append(Path(part.strip()))
    home = Path.home()
    candidates.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            home / ".m2" / "repository" / "org" / "ow2" / "asm",
        ]
    )
    found: dict[str, Path] = {}
    for root in candidates:
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for art in needed:
                if re.match(rf"^{re.escape(art)}-9\.\d+(\.\d+)?\.jar$", name):
                    prev = found.get(art)
                    if prev is None or name > prev.name:
                        found[art] = jar
        if len(found) == len(needed):
            break
    missing = [art for art in needed if art not in found]
    if missing:
        raise RuntimeError(
            f"Missing OW2 ASM 9.x jars: {missing}. Pass --asm-dir <dir> or set OALGOCRAFT_ASM_DIR."
        )
    return [found[art] for art in needed]


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if not sec.strip():
            continue
        lines = [
            ln
            for ln in sec.split("\n")
            if not re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest(-Manifest)?:", ln, re.IGNORECASE)
        ]
        if idx == 0:
            kept.append("\n".join(lines))
        else:
            non_name = [ln for ln in lines if ln.strip() and not ln.startswith("Name:")]
            if non_name:
                kept.append("\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


class AsmRunner:
    def __init__(self, asm_dirs: list[Path] | None = None) -> None:
        self.java, self.javac = find_jdk()
        asm_jars = find_asm_jars(asm_dirs)
        sep = ";" if os.name == "nt" else ":"
        self.asm_cp = sep.join(str(p) for p in asm_jars)
        self.sep = sep
        self._td = tempfile.TemporaryDirectory(prefix="oalgo_p3r_wave_b_")
        self.tdir = Path(self._td.name)
        src_dir = self.tdir / "src"
        self.tool_dir = self.tdir / "tool"
        src_dir.mkdir()
        self.tool_dir.mkdir()

        java_src = src_dir / "PatchP3rLogCleanupWaveB.java"
        java_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        compile_af = self.tdir / "compile_cp.txt"
        compile_af.write_text(
            '-cp "' + self.asm_cp.replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )
        rc_c = subprocess.run(
            [self.javac, f"@{compile_af}", "-d", str(self.tool_dir), str(java_src)],
            capture_output=True,
            text=True,
        )
        if rc_c.returncode != 0:
            self.close()
            raise RuntimeError(f"javac failed:\n{rc_c.stdout}\n{rc_c.stderr}")

        self.run_af = self.tdir / "run_cp.txt"
        self.run_af.write_text(
            '-cp "' + (str(self.tool_dir) + self.sep + self.asm_cp).replace("\\", "\\\\") + '"\n',
            encoding="utf-8",
            newline="\n",
        )

    def run(self, kind: str, mode: str, class_bytes: bytes) -> tuple[int, bytes, str]:
        work_file = self.tdir / f"{kind}_{mode}.class"
        work_file.write_bytes(class_bytes)
        rc_r = subprocess.run(
            [self.java, f"@{self.run_af}", "PatchP3rLogCleanupWaveB", kind, mode, str(work_file)],
            capture_output=True,
            text=True,
        )
        msg = (rc_r.stdout + rc_r.stderr).strip()
        if mode == "check":
            return rc_r.returncode, class_bytes, msg
        if rc_r.returncode != 0:
            raise RuntimeError(f"ASM patcher failed ({kind}):\n{msg}")
        return 0, work_file.read_bytes(), msg

    def close(self) -> None:
        self._td.cleanup()


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".oalgo_p3r_wave_b_tmp_", suffix=".jar", dir=str(jar_path.parent)
    )
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, updates[name])
                    written.add(name)
                    continue
                data = zin.read(name)
                if name == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                if info.is_dir() or name.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
                written.add(name)

            for name in sorted(updates):
                if name in written:
                    continue
                zi = zipfile.ZipInfo(filename=name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
                written.add(name)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")

        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def discover_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str, str, bytes]]]]:
    jar_candidates: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                r = cand.resolve()
                if r not in seen:
                    seen.add(r)
                    jar_candidates.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar":
            r = p.resolve()
            if r not in seen:
                seen.add(r)
                jar_candidates.append(p)

    matched: list[tuple[Path, list[tuple[str, str, str, bytes]]]] = []
    for jar in jar_candidates:
        try:
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile:
            continue
        jar_targets = [t for t in TARGETS if t[1] in names]
        if jar_targets:
            matched.append((jar, jar_targets))
    return matched


def check_jar(
    runner: AsmRunner, jar: Path, jar_targets: list[tuple[str, str, str, bytes]]
) -> tuple[bool, list[str]]:
    details: list[str] = []
    all_ok = True
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for kind, cls_entry, marker, marker_val in jar_targets:
            marker_ok = marker in names and zf.read(marker) == marker_val
            rc, _, msg = runner.run(kind, "check", zf.read(cls_entry))
            ok = marker_ok and (rc == 0)
            if not ok:
                all_ok = False
            details.append(f"{kind}:{'OK' if ok else 'PENDING'}(marker={marker_ok},{msg})")
    return all_ok, details


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="p3r Log Cleanup Wave B (Supplementaries antique_ink, Mantle BlockEntityPacket, Yungs BetterEndIsland)"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether target JARs are patched")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently to target JARs")
    parser.add_argument("--asm-dir", action="append", default=[], help="Directory containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="+", help="Mods directory or target JAR path(s)")
    args = parser.parse_args(argv)

    asm_dirs = [Path(d) for d in args.asm_dir]
    matched = discover_targets(args.paths)
    if not matched:
        print(
            f"[p3r-log-cleanup-wave-b] ERROR: no matching Supplementaries/Mantle/Yungs-Suite JARs found in {args.paths}",
            file=sys.stderr,
        )
        return 2

    runner = AsmRunner(asm_dirs)
    pending = 0
    try:
        for jar, jar_targets in matched:
            ok, details = check_jar(runner, jar, jar_targets)
            if args.check:
                status = "OK" if ok else "PENDING"
                print(f"[p3r-log-cleanup-wave-b] CHECK {status}: {jar.name} ({'; '.join(details)})")
                if not ok:
                    pending += 1
            else:
                if ok:
                    print(f"[p3r-log-cleanup-wave-b] UP-TO-DATE: {jar.name} ({'; '.join(details)})")
                    continue
                updates: dict[str, bytes] = {}
                apply_msgs: list[str] = []
                with zipfile.ZipFile(jar, "r") as zf:
                    for kind, cls_entry, marker, marker_val in jar_targets:
                        _, new_bytes, msg = runner.run(kind, "apply", zf.read(cls_entry))
                        updates[cls_entry] = new_bytes
                        updates[marker] = marker_val
                        apply_msgs.append(msg)
                rewrite_jar(jar, updates)
                post_ok, post_details = check_jar(runner, jar, jar_targets)
                if not post_ok:
                    print(
                        f"[p3r-log-cleanup-wave-b] ERROR: post-apply check failed for {jar.name}: {'; '.join(post_details)}",
                        file=sys.stderr,
                    )
                    return 2
                print(
                    f"[p3r-log-cleanup-wave-b] APPLIED: {jar.name} ({'; '.join(apply_msgs)} | {'; '.join(post_details)})"
                )
    finally:
        runner.close()

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
