#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + NBT + JSON patcher for Wave-6 worldgen fixes (MC 26.4).

Targets:
  Worldgen-Suite-26.4.jar
    1. com/craisinlord/integrated_api/utils/AsyncLocator.class (OW2 ASM 9.x):
       - Marks locatingExecutorService volatile and synchronizes setupExecutorService /
         shutdownExecutorService / executor lookup+submit via oalgo$submitLocate(Callable)
         so server shutdown cannot race locate() into NPE or RejectedExecutionException.
       - Calls shutdownNow() instead of shutdown() so in-flight slow structure searches
         (e.g. multi-second explorer map lookups) are interrupted promptly on stop.
       - Wraps lambda$locate$0 and lambda$locate$1 in try/catch calling
         CompletableFuture.completeExceptionally(Throwable) so failed searches never hang.
    2. data/terralith/structure/spire/layer4.nbt:
       - Migrates 4 legacy MC 1.20.x AttributeName IDs (minecraft:generic.{armor,
         armor_toughness,knockback_resistance,movement_speed}) to MC 26.4 IDs
         (minecraft:{armor,armor_toughness,knockback_resistance,movement_speed})
         with exact 2-byte big-endian NBT TAG_String lengths, re-gzipped with mtime=0.
    3. data/dungeons_arise/worldgen/template_pool/campsites/merchant_campsite/merchant_campsite_streets.json:
       - Removes the dead entry dungeons_arise:merchant_campsite/merchant_campsite_street_4
         (only street_4_main.nbt exists and is the start piece, matching illager_campsite_streets.json).
    - Preserves mr_crimson_curse 100% untouched (verified by SHA-256 digest of all entries).

  Yungs-Suite-26.4.jar
    1. data/betterdungeons/worldgen/template_pool/zombie_dungeon/terminators/big_stairs_terminators.json:
       - Fixes typo betterdungeons:zombie_dungeon/big_stairs_crumbled_0 ->
         betterdungeons:zombie_dungeon/big_stairs/big_stairs_crumbled_0 (matches shipped .nbt).
    2. data/betterfortresses/worldgen/template_pool/halls.json:
       - Fixes typo betterfortresses:halls/hall_4 -> betterfortresses:halls/hall_4_
         (matches shipped .nbt).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes only
(never ClassWriter.COMPUTE_FRAMES), verified with CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

WORLDGEN_JAR = "Worldgen-Suite-26.4.jar"
YUNGS_JAR = "Yungs-Suite-26.4.jar"

ASYNC_LOCATOR_CLS = "com/craisinlord/integrated_api/utils/AsyncLocator.class"
TERRALITH_LAYER4_NBT = "data/terralith/structure/spire/layer4.nbt"
MERCHANT_STREETS_JSON = (
    "data/dungeons_arise/worldgen/template_pool/campsites/merchant_campsite/merchant_campsite_streets.json"
)
MERCHANT_MISSING_LOC = "dungeons_arise:merchant_campsite/merchant_campsite_street_4"

YUNGS_STAIRS_JSON = (
    "data/betterdungeons/worldgen/template_pool/zombie_dungeon/terminators/big_stairs_terminators.json"
)
YUNGS_STAIRS_OLD = "betterdungeons:zombie_dungeon/big_stairs_crumbled_0"
YUNGS_STAIRS_NEW = "betterdungeons:zombie_dungeon/big_stairs/big_stairs_crumbled_0"
YUNGS_STAIRS_NBT = "data/betterdungeons/structure/zombie_dungeon/big_stairs/big_stairs_crumbled_0.nbt"

YUNGS_HALLS_JSON = "data/betterfortresses/worldgen/template_pool/halls.json"
YUNGS_HALLS_OLD = "betterfortresses:halls/hall_4"
YUNGS_HALLS_NEW = "betterfortresses:halls/hall_4_"
YUNGS_HALLS_NBT = "data/betterfortresses/structure/halls/hall_4_.nbt"


def _nbt_str(s: str) -> bytes:
    raw = s.encode("utf-8")
    return struct.pack(">H", len(raw)) + raw


ATTR_NAME_PREFIX = b"\x08\x00\rAttributeName"

ATTR_MIGRATIONS: tuple[tuple[bytes, bytes, str], ...] = (
    (
        ATTR_NAME_PREFIX + _nbt_str("minecraft:generic.armor"),
        ATTR_NAME_PREFIX + _nbt_str("minecraft:armor"),
        "armor",
    ),
    (
        ATTR_NAME_PREFIX + _nbt_str("minecraft:generic.armor_toughness"),
        ATTR_NAME_PREFIX + _nbt_str("minecraft:armor_toughness"),
        "armor_toughness",
    ),
    (
        ATTR_NAME_PREFIX + _nbt_str("minecraft:generic.knockback_resistance"),
        ATTR_NAME_PREFIX + _nbt_str("minecraft:knockback_resistance"),
        "knockback_resistance",
    ),
    (
        ATTR_NAME_PREFIX + _nbt_str("minecraft:generic.movement_speed"),
        ATTR_NAME_PREFIX + _nbt_str("minecraft:movement_speed"),
        "movement_speed",
    ),
)

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW6AsyncLocator {
    private static final String OWNER = "com/craisinlord/integrated_api/utils/AsyncLocator";
    private static final String FIELD_NAME = "locatingExecutorService";
    private static final String EXEC_DESC = "Ljava/util/concurrent/ExecutorService;";
    private static final String EXEC_OWNER = "java/util/concurrent/ExecutorService";
    private static final String FUTURE_DESC = "Ljava/util/concurrent/Future;";
    private static final String CALLABLE_DESC = "Ljava/util/concurrent/Callable;";
    private static final String SUBMIT_HELPER = "oalgo$submitLocate";
    private static final String SUBMIT_HELPER_DESC = "(" + CALLABLE_DESC + ")" + FUTURE_DESC;

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + name + desc);
    }

    private static boolean hasCall(MethodNode m, String owner, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) return true;
        }
        return false;
    }

    private static boolean hasCatchAll(MethodNode m) {
        for (TryCatchBlockNode t : m.tryCatchBlocks) {
            if ("java/lang/Throwable".equals(t.type)) return true;
        }
        return false;
    }

    private static void verify(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : cn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean patchLocate(MethodNode m, boolean checkOnly) {
        boolean already = hasCall(m, OWNER, SUBMIT_HELPER);
        if (already) return false;
        if (checkOnly) return true;

        // Expected shape:
        //   getstatic locatingExecutorService
        //   ifnonnull L_ready
        //   invokestatic setupExecutorService()V
        // L_ready:
        //   ... getstatic locatingExecutorService ... invokeinterface ExecutorService.submit(Callable)Future
        AbstractInsnNode n0 = nextReal(m.instructions.getFirst());
        AbstractInsnNode n1 = n0 == null ? null : nextReal(n0.getNext());
        AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
        if (!(n0 instanceof FieldInsnNode f0 && f0.getOpcode() == Opcodes.GETSTATIC && OWNER.equals(f0.owner) && FIELD_NAME.equals(f0.name)
                && n1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNONNULL
                && n2 instanceof MethodInsnNode mi2 && mi2.getOpcode() == Opcodes.INVOKESTATIC && "setupExecutorService".equals(mi2.name))) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected preamble in " + m.name + m.desc);
        }
        LabelNode targetLabel = j1.label;
        m.instructions.remove(n0);
        m.instructions.remove(n1);
        m.instructions.remove(n2);
        // Remove the FrameNode immediately following L_ready (no branch lands there anymore).
        AbstractInsnNode afterTarget = targetLabel.getNext();
        while (afterTarget != null && (afterTarget instanceof LineNumberNode || afterTarget instanceof FrameNode)) {
            AbstractInsnNode next = afterTarget.getNext();
            if (afterTarget instanceof FrameNode) {
                m.instructions.remove(afterTarget);
                break;
            }
            afterTarget = next;
        }

        boolean replacedGet = false;
        boolean replacedSubmit = false;
        for (AbstractInsnNode cur = m.instructions.getFirst(); cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            if (!replacedGet && cur instanceof FieldInsnNode fg && fg.getOpcode() == Opcodes.GETSTATIC
                    && OWNER.equals(fg.owner) && FIELD_NAME.equals(fg.name)) {
                m.instructions.remove(fg);
                replacedGet = true;
            } else if (!replacedSubmit && cur instanceof MethodInsnNode ms && ms.getOpcode() == Opcodes.INVOKEINTERFACE
                    && EXEC_OWNER.equals(ms.owner) && "submit".equals(ms.name)
                    && ("(" + CALLABLE_DESC + ")" + FUTURE_DESC).equals(ms.desc)) {
                m.instructions.set(ms, new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, SUBMIT_HELPER, SUBMIT_HELPER_DESC, false));
                replacedSubmit = true;
                break;
            }
            cur = nxt;
        }
        if (!replacedGet || !replacedSubmit) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing getstatic/submit in " + m.name + m.desc);
        }
        return true;
    }

    private static boolean wrapLambda(MethodNode m, Object[] paramLocals, boolean checkOnly) {
        if (hasCatchAll(m)) return false;
        if (checkOnly) return true;

        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        m.instructions.insert(lStart);
        m.instructions.add(lEnd);
        m.instructions.add(lCatch);
        m.instructions.add(new FrameNode(Opcodes.F_NEW, paramLocals.length, paramLocals, 1, new Object[]{"java/lang/Throwable"}));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/CompletableFuture",
                "completeExceptionally", "(Ljava/lang/Throwable;)Z", false));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/Throwable"));
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "check".equals(args[0]);
        Path work = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(work.resolve("in_async.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int pending = 0;
        int already = 0;

        // 1. volatile locatingExecutorService
        FieldNode fExec = null;
        for (FieldNode f : cn.fields) {
            if (FIELD_NAME.equals(f.name) && EXEC_DESC.equals(f.desc)) {
                fExec = f;
                break;
            }
        }
        if (fExec == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + FIELD_NAME);
        if ((fExec.access & Opcodes.ACC_VOLATILE) == 0) {
            pending++;
            if (!checkOnly) fExec.access |= Opcodes.ACC_VOLATILE;
        } else {
            already++;
        }

        // 2. synchronized setupExecutorService()
        MethodNode mSetup = reqMethod(cn, "setupExecutorService", "()V");
        if ((mSetup.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            pending++;
            if (!checkOnly) mSetup.access |= Opcodes.ACC_SYNCHRONIZED;
        } else {
            already++;
        }

        // 3. synchronized shutdownExecutorService() + shutdownNow()
        MethodNode mShut = reqMethod(cn, "shutdownExecutorService", "()V");
        boolean shutSync = (mShut.access & Opcodes.ACC_SYNCHRONIZED) != 0;
        boolean hasShutNow = hasCall(mShut, EXEC_OWNER, "shutdownNow");
        if (!shutSync || !hasShutNow) {
            pending++;
            if (!checkOnly) {
                mShut.access |= Opcodes.ACC_SYNCHRONIZED;
                if (!hasShutNow) {
                    boolean replaced = false;
                    for (AbstractInsnNode cur = mShut.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                        if (cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                                && EXEC_OWNER.equals(mi.owner) && "shutdown".equals(mi.name) && "()V".equals(mi.desc)) {
                            MethodInsnNode sn = new MethodInsnNode(Opcodes.INVOKEINTERFACE, EXEC_OWNER, "shutdownNow", "()Ljava/util/List;", true);
                            mShut.instructions.set(cur, sn);
                            mShut.instructions.insert(sn, new InsnNode(Opcodes.POP));
                            replaced = true;
                            break;
                        }
                    }
                    if (!replaced) throw new IllegalStateException("PRECONDITION_MISMATCH: shutdown() not found");
                }
            }
        } else {
            already++;
        }

        // 4. oalgo$submitLocate(Callable)Future
        if (!hasMethod(cn, SUBMIT_HELPER, SUBMIT_HELPER_DESC)) {
            pending++;
            if (!checkOnly) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                        SUBMIT_HELPER, SUBMIT_HELPER_DESC, null, null);
                LabelNode lNeed = new LabelNode();
                LabelNode lReady = new LabelNode();
                InsnList il = h.instructions;
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, EXEC_DESC));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNeed));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, EXEC_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EXEC_OWNER, "isShutdown", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lReady));
                il.add(lNeed);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/concurrent/Callable"}, 0, new Object[0]));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "setupExecutorService", "()V", false));
                il.add(lReady);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/concurrent/Callable"}, 0, new Object[0]));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, EXEC_DESC));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, EXEC_OWNER, "submit", SUBMIT_HELPER_DESC, true));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
            }
        } else {
            already++;
        }

        // 5. locate(ServerLevel, TagKey, ...) & locate(ServerLevel, HolderSet, ...)
        MethodNode mLocTag = reqMethod(cn, "locate",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/tags/TagKey;Lnet/minecraft/core/BlockPos;IZ)Lcom/craisinlord/integrated_api/utils/AsyncLocator$LocateTask;");
        MethodNode mLocSet = reqMethod(cn, "locate",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/HolderSet;Lnet/minecraft/core/BlockPos;IZ)Lcom/craisinlord/integrated_api/utils/AsyncLocator$LocateTask;");
        if (patchLocate(mLocTag, checkOnly)) pending++; else already++;
        if (patchLocate(mLocSet, checkOnly)) pending++; else already++;

        // 6. lambda$locate$0 and lambda$locate$1 try/catch -> completeExceptionally
        MethodNode mLam0 = reqMethod(cn, "lambda$locate$0",
                "(Ljava/util/concurrent/CompletableFuture;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/tags/TagKey;Lnet/minecraft/core/BlockPos;IZ)Ljava/lang/Boolean;");
        MethodNode mLam1 = reqMethod(cn, "lambda$locate$1",
                "(Ljava/util/concurrent/CompletableFuture;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/HolderSet;Lnet/minecraft/core/BlockPos;IZ)Ljava/lang/Boolean;");
        Object[] lam0Locals = new Object[]{
                "java/util/concurrent/CompletableFuture",
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/tags/TagKey",
                "net/minecraft/core/BlockPos",
                Opcodes.INTEGER,
                Opcodes.INTEGER
        };
        Object[] lam1Locals = new Object[]{
                "java/util/concurrent/CompletableFuture",
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/core/HolderSet",
                "net/minecraft/core/BlockPos",
                Opcodes.INTEGER,
                Opcodes.INTEGER
        };
        if (wrapLambda(mLam0, lam0Locals, checkOnly)) pending++; else already++;
        if (wrapLambda(mLam1, lam1Locals, checkOnly)) pending++; else already++;

        if (!checkOnly && pending > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verify(out);
            Files.write(work.resolve("out_async.class"), out);
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def gzip_deterministic(data: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(data)
    return buf.getvalue()


def crimson_curse_digest(jar_path: Path) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        entries = sorted(n for n in zf.namelist() if "crimson_curse" in n.lower())
        h = hashlib.sha256()
        for n in entries:
            h.update(n.encode("utf-8"))
            h.update(zf.read(n))
        return len(entries), h.hexdigest()


def run_async_locator_asm(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w6_drake_wg_") as td:
        work = Path(td)
        src = work / "PatchW6AsyncLocator.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        r = subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if ASYNC_LOCATOR_CLS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {ASYNC_LOCATOR_CLS}")
            (work / "in_async.class").write_bytes(zf.read(ASYNC_LOCATOR_CLS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([java, "-cp", f"{asm_cp};{work}", "PatchW6AsyncLocator", mode, str(work)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ASM runner failed:\n{r.stdout}\n{r.stderr}")
        pending = already = 0
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                parts = dict(tok.split("=") for tok in line.split()[1:])
                pending = int(parts["pending"])
                already = int(parts["already"])
        repl: dict[str, bytes] = {}
        out_p = work / "out_async.class"
        if not check_only and out_p.exists():
            repl[ASYNC_LOCATOR_CLS] = out_p.read_bytes()
        return pending, already, repl


def compute_worldgen_data(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    pending = already = 0
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. Terralith spire/layer4.nbt legacy generic.* AttributeName migration
        if TERRALITH_LAYER4_NBT not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TERRALITH_LAYER4_NBT}")
        raw = gzip.decompress(zf.read(TERRALITH_LAYER4_NBT))
        nbt_pending = 0
        nbt_already = 0
        new_raw = raw
        for old_b, new_b, label in ATTR_MIGRATIONS:
            old_c = new_raw.count(old_b)
            new_c = new_raw.count(new_b)
            if old_c == 1 and new_c == 0:
                nbt_pending += 1
                new_raw = new_raw.replace(old_b, new_b, 1)
            elif old_c == 0 and new_c == 1:
                nbt_already += 1
            else:
                raise RuntimeError(
                    f"PRECONDITION_MISMATCH: unexpected {label} counts old={old_c} new={new_c} in {TERRALITH_LAYER4_NBT}"
                )
        if nbt_pending > 0:
            pending += nbt_pending
            if not check_only:
                repl[TERRALITH_LAYER4_NBT] = gzip_deterministic(new_raw)
        else:
            already += nbt_already

        # 2. dungeons_arise merchant_campsite_streets.json dead missing street_4 entry
        if MERCHANT_STREETS_JSON not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {MERCHANT_STREETS_JSON}")
        ms_obj = json.loads(zf.read(MERCHANT_STREETS_JSON).decode("utf-8"))
        elems = ms_obj.get("elements", [])
        kept = [e for e in elems if e.get("element", {}).get("location") != MERCHANT_MISSING_LOC]
        if len(kept) < len(elems):
            if len(kept) != 5:
                raise RuntimeError(f"PRECONDITION_MISMATCH: expected 5 remaining streets, got {len(kept)}")
            pending += 1
            if not check_only:
                ms_obj["elements"] = kept
                repl[MERCHANT_STREETS_JSON] = (json.dumps(ms_obj, indent=2) + "\n").encode("utf-8")
        elif len(kept) == 5:
            already += 1
        else:
            raise RuntimeError(f"PRECONDITION_MISMATCH: unexpected element count {len(kept)} in {MERCHANT_STREETS_JSON}")

    return pending, already, repl


def compute_yungs_data(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    pending = already = 0
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        checks = [
            (YUNGS_STAIRS_JSON, YUNGS_STAIRS_NBT, YUNGS_STAIRS_OLD, YUNGS_STAIRS_NEW),
            (YUNGS_HALLS_JSON, YUNGS_HALLS_NBT, YUNGS_HALLS_OLD, YUNGS_HALLS_NEW),
        ]
        for json_path, nbt_path, old_loc, new_loc in checks:
            if json_path not in names or nbt_path not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {json_path} or {nbt_path}")
            obj = json.loads(zf.read(json_path).decode("utf-8"))
            old_hits = 0
            new_hits = 0
            for el in obj.get("elements", []):
                elem = el.get("element", {})
                loc = elem.get("location")
                if loc == old_loc:
                    old_hits += 1
                    elem["location"] = new_loc
                elif loc == new_loc:
                    new_hits += 1
            if old_hits == 1 and new_hits == 0:
                pending += 1
                if not check_only:
                    repl[json_path] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
            elif old_hits == 0 and new_hits == 1:
                already += 1
            else:
                raise RuntimeError(
                    f"PRECONDITION_MISMATCH: unexpected counts old={old_hits} new={new_hits} in {json_path}"
                )

    return pending, already, repl


def check_or_apply_jar(jar_path: Path, check_only: bool) -> tuple[int, int, int]:
    name = jar_path.name
    if name == WORLDGEN_JAR:
        cc_before = crimson_curse_digest(jar_path)
        pa, aa, ra = run_async_locator_asm(jar_path, check_only)
        pb, ab, rb = compute_worldgen_data(jar_path, check_only)
        repl = {**ra, **rb}
        if not check_only and repl:
            rewrite_jar_atomic(jar_path, repl)
            verify_zip_integrity(jar_path)
            cc_after = crimson_curse_digest(jar_path)
            if cc_before != cc_after:
                raise RuntimeError(f"CRIMSON_CURSE_CHANGED: {cc_before} -> {cc_after}")
        return pa + pb, aa + ab, len(repl)
    if name == YUNGS_JAR:
        pb, ab, rb = compute_yungs_data(jar_path, check_only)
        if not check_only and rb:
            rewrite_jar_atomic(jar_path, rb)
            verify_zip_integrity(jar_path)
        return pb, ab, len(rb)
    raise RuntimeError(f"Unsupported jar: {jar_path}")


def resolve_jars(paths: list[Path]) -> list[Path]:
    resolved: list[Path] = []
    for p in paths:
        if p.is_dir():
            for name in (WORLDGEN_JAR, YUNGS_JAR):
                cand = p / name
                if cand.is_file():
                    resolved.append(cand)
        elif p.is_file():
            resolved.append(p)
        else:
            raise FileNotFoundError(f"Missing path: {p}")
    if not resolved:
        raise FileNotFoundError("No matching Worldgen-Suite-26.4.jar or Yungs-Suite-26.4.jar found")
    return resolved


def self_test(paths: list[Path]) -> int:
    jars = resolve_jars(paths)
    with tempfile.TemporaryDirectory(prefix="w6_drake_st_") as td:
        root = Path(td)
        neg = root / WORLDGEN_JAR
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_or_apply_jar(neg, True)
        except Exception:
            neg_ok = True

        all_ok = neg_ok
        for src in jars:
            d1 = root / "run1"
            d2 = root / "run2"
            d1.mkdir(exist_ok=True)
            d2.mkdir(exist_ok=True)
            t1 = d1 / src.name
            t2 = d2 / src.name
            shutil.copy2(src, t1)
            shutil.copy2(src, t2)

            p0, _, _ = check_or_apply_jar(t1, True)
            _, _, u1 = check_or_apply_jar(t1, False)
            h1 = sha256_file(t1)
            p1, _, _ = check_or_apply_jar(t1, True)
            _, _, u2 = check_or_apply_jar(t1, False)
            h_idem = sha256_file(t1)

            _, _, _ = check_or_apply_jar(t2, False)
            h2 = sha256_file(t2)

            idem = (h1 == h_idem) and (u2 == 0) and (p1 == 0)
            det = (h1 == h2)
            print(f"SELF_TEST {src.name}: p0={p0} u1={u1} p1={p1} u2={u2} IDEM={idem} DET={det} NEG={neg_ok} sha256={h1}")
            all_ok = all_ok and idem and det
        return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="+", type=Path, help="Worldgen-Suite-26.4.jar / Yungs-Suite-26.4.jar or directory")
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.paths)

    jars = resolve_jars(args.paths)
    total_pending = 0
    total_already = 0
    for jar in jars:
        if args.check:
            p, a, _ = check_or_apply_jar(jar, True)
            print(f"CHECK {jar.name}: pending={p} already={a}")
            total_pending += p
            total_already += a
        else:
            p, a, u = check_or_apply_jar(jar, False)
            print(f"APPLY {jar.name}: pending={p} already={a} updated={u} sha256={sha256_file(jar)} size={jar.stat().st_size}")
            total_already += a
    if args.check:
        return 0 if total_pending == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
