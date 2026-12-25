#!/usr/bin/env python3
"""Deterministic, idempotent Slice 34 patcher for Wave 3 (MC 26.4 / NeoForge 26.4).

Targets (resolved from client-v4-modlist.txt / server-v4-modlist.txt):
  1. tacz-neoforge-26.4-1.2.0-hotfix2.jar (JSON/ZIP only):
     - Fix 4 verified typo sound_effects in tacz_default_gun animations
       (ak74m, mrad, m95, qbz_191 — all target OGGs confirmed present).
     - Remove unresolvable sound_effects keyframes in
       assets/tacz/custom/tacz_default_gun/assets/tacz/animations/*.animation.json
       (incl. all 10 missing-sound WARNs reported by w3-log-2 #4225).
  2. pointblank-neoforge-26.4-2.2.0.jar (OW2 ASM, EXPAND_FRAMES, COMPUTE_MAXS):
     - MiscUtil.VEC3_WRITER / VEC3_READER lambdas: serialize/deserialize Vec3 doubles
       instead of throwing UnsupportedOperationException("Implement me").
     - MiscUtil.getTimestamp(ItemStack): null-guard TIMESTAMP_COMPONENT before unboxing.
     - EffectRequestPacket.handleEnqueued: null-guard this.startPosition before distanceToSqr.
     - EffectBroadcastPacket.launchEffect: null-guard minecraft.level before getEntity.
     - AimingFeature.applyAimingPosition: remove per-frame System.out.println("Scope matrix: ...").
  3. ntgl-26.4-3.1.8.jar (OW2 ASM, EXPAND_FRAMES, COMPUTE_MAXS):
     - ProjectileExplosion: remove 5 System.out.println("[NTGL] ...") debug blocks and
       the dead hashset.stream().filter(...).count() call in destroyBlocks().
     - WorkbenchRecipeSerializer.lambda$static$0: remove System.out.println("Workbench codec used").
  4. jegn-1.8.5+neoforge26.4.jar (JSON/ZIP only):
     - Restore 4 real 3D Blockbench workbench models from models_backup_final/block/
       to models/block/ (fixes missing-texture purple-black cubes; 0 missing tex/bad rot/UV/OOB).
     - Remove stale plural duplicate data/jeg/tags/blocks/penetrable.json (contains removed
       minecraft:grass & typo "minecraft: moss_carpet"; singular tags/block/penetrable.json exists).
  5. epic-knights-26.4.jar (OW2 ASM, EXPAND_FRAMES, COMPUTE_MAXS):
     - LanceItem.onHurtEntity: remove duplicate onBroken(player) call (fixes double ingot/stick
       drop dupe & double break sound when lance durability hits maxDamage - 1).
     - ClientEvents.onMouseInput: require action == 1 (InputConstants.PRESS) so melee/lance click
       does not fire on release too, and use KeyMapping.getKey() instead of getDefaultKey().

(BetterCombat-Suite-26.4.jar is HELD pending PR #743; armoroftheages-neoforge-26.4-1.8.0.jar is CLEAN.)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

DEFAULT_JARS = {
    "tacz": Path(r"C:\oalgocraft\_build\merged-suites-v4\tacz-neoforge-26.4-1.2.0-hotfix2.jar"),
    "pointblank": Path(r"C:\oalgocraft\_build\missing-mods-staged\pointblank-neoforge-26.4-2.2.0.jar"),
    "ntgl": Path(r"C:\oalgocraft\_build\missing-mods-staged\ntgl-26.4-3.1.8.jar"),
    "jegn": Path(r"C:\oalgocraft\_build\missing-mods-staged\jegn-1.8.5+neoforge26.4.jar"),
    "epic-knights": Path(r"C:\oalgocraft\_build\missing-mods-staged\epic-knights-26.4.jar"),
}

TACZ_ANIM_PREFIX = "assets/tacz/custom/tacz_default_gun/assets/tacz/animations/"
TACZ_SOUND_PREFIX = "assets/tacz/custom/tacz_default_gun/assets/tacz/tacz_sounds/"
TACZ_SOUND_TYPO_MAP = {
    "tacz:ak74m:ak74m_inspect_tilt": "tacz:ak74m/ak74m_inspect_tilt",
    "tacz:mag_drop_sound\\mag_drup_large_drum_dirt": "tacz:mag_drop_sound/mag_drup_large_drum_dirt",
    "tacz:m95/mag_drup_large_drum_dirt": "tacz:mag_drop_sound/mag_drup_large_drum_dirt",
    "tacz:qbz_191/qbz_95_reload_empty_fast_rotate": "tacz:qbz_95/qbz_95_reload_empty_fast_rotate",
}

JEG_WORKBENCH_MODELS = (
    "gunmetal_workbench.json",
    "gunnite_workbench.json",
    "scrap_workbench.json",
    "bak_gunnite_workbench.json",
)
JEG_STALE_PLURAL_TAG = "data/jeg/tags/blocks/penetrable.json"

ASM_LIBS = [
    Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm"),
    Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm"),
    Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
]


def _find_asm_cp() -> str:
    pat = re.compile(r"^(asm|asm-tree|asm-analysis|asm-util|asm-commons)-\d[\d.]*\.jar$")
    found: dict[str, str] = {}
    for root in ASM_LIBS + [Path.home() / ".gradle" / "caches"]:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            m = pat.match(p.name)
            if m and m.group(1) not in found:
                found[m.group(1)] = str(p)
        if all(k in found for k in ("asm", "asm-tree", "asm-analysis", "asm-util")):
            break
    missing = [k for k in ("asm", "asm-tree", "asm-analysis", "asm-util") if k not in found]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM jars: {missing} (found={found})")
    return os.pathsep.join(found[k] for k in sorted(found))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_zip(path: Path) -> dict:
    with zipfile.ZipFile(path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for info in z.infolist():
            fn = info.filename
            if (fn.startswith("META-INF/jars/") or fn.startswith("META-INF/jarjar/")) and fn.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(fn)
        if tz is not None or dups != 0 or bad_jij:
            raise RuntimeError(f"ZIP check failed on {path}: testzip={tz} dups={dups} bad_jij={bad_jij}")
        return {"entries": len(names), "dups": dups, "testzip": tz, "bad_jij": bad_jij}


def _rewrite_zip(jar: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    tmp = jar.with_suffix(jar.suffix + ".v25tmp")
    with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", allowZip64=True) as zout:
        for info in zin.infolist():
            name = info.filename
            if name in removals:
                continue
            is_jij = (name.startswith("META-INF/jars/") or name.startswith("META-INF/jarjar/")) and name.endswith(".jar")
            zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME if name in replacements else info.date_time)
            zi.compress_type = zipfile.ZIP_STORED if is_jij else info.compress_type
            zi.external_attr = info.external_attr
            data = replacements[name] if name in replacements else zin.read(name)
            zout.writestr(zi, data)
        existing = set(zin.namelist())
        for name in sorted(replacements):
            if name not in existing and name not in removals:
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, replacements[name])
    os.replace(tmp, jar)


def _kind_for_jar(jar: Path) -> str:
    n = jar.name.lower()
    if "tacz" in n:
        return "tacz"
    if "pointblank" in n:
        return "pointblank"
    if "ntgl" in n:
        return "ntgl"
    if "jeg" in n:
        return "jegn"
    if "epic-knights" in n or "magistuarmory" in n:
        return "epic-knights"
    raise ValueError(f"Unrecognized Slice 34 jar: {jar}")


# ---------------------------------------------------------------------------
# 1. TaCZ (JSON/ZIP)
# ---------------------------------------------------------------------------

def _process_tacz(mode: str, jar: Path) -> int:
    with zipfile.ZipFile(jar, "r") as z:
        names = z.namelist()
        oggs = {
            n[len(TACZ_SOUND_PREFIX):-4]
            for n in names
            if n.startswith(TACZ_SOUND_PREFIX) and n.endswith(".ogg")
        }
        replacements: dict[str, bytes] = {}
        remapped = 0
        removed = 0
        for n in sorted(names):
            if not (n.startswith(TACZ_ANIM_PREFIX) and n.endswith(".animation.json")):
                continue
            raw = z.read(n).decode("utf-8")
            obj = json.loads(raw)
            anims = obj.get("animations")
            if not isinstance(anims, dict):
                continue
            changed = False
            for adata in anims.values():
                if not isinstance(adata, dict):
                    continue
                se = adata.get("sound_effects")
                if not isinstance(se, dict):
                    continue
                new_se = {}
                for t, v in se.items():
                    if not isinstance(v, dict):
                        new_se[t] = v
                        continue
                    eff = v.get("effect", "")
                    if not isinstance(eff, str) or not eff:
                        new_se[t] = v
                        continue
                    if eff in TACZ_SOUND_TYPO_MAP:
                        target = TACZ_SOUND_TYPO_MAP[eff]
                        target_rel = target.split(":", 1)[1] if ":" in target else target
                        if target_rel in oggs:
                            nv = dict(v)
                            nv["effect"] = target
                            new_se[t] = nv
                            remapped += 1
                            changed = True
                            continue
                    rel = eff.split(":", 1)[1] if ":" in eff else eff
                    if rel in oggs:
                        new_se[t] = v
                    else:
                        removed += 1
                        changed = True
                if changed:
                    if new_se:
                        adata["sound_effects"] = new_se
                    else:
                        adata.pop("sound_effects", None)
            if changed:
                replacements[n] = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if not replacements:
        print(f"[OK] tacz already clean ({jar.name})")
        return 0
    if mode == "check":
        print(f"[NEEDS-PATCH] tacz files={len(replacements)} remapped={remapped} removed={removed}")
        return 1
    _rewrite_zip(jar, replacements, set())
    print(f"[PATCHED] tacz files={len(replacements)} remapped={remapped} removed={removed}")
    return 0


# ---------------------------------------------------------------------------
# 2. JEGN (JSON/ZIP)
# ---------------------------------------------------------------------------

def _process_jegn(mode: str, jar: Path) -> int:
    with zipfile.ZipFile(jar, "r") as z:
        names = set(z.namelist())
        replacements: dict[str, bytes] = {}
        removals: set[str] = set()
        for fn in JEG_WORKBENCH_MODELS:
            backup = f"assets/jeg/models_backup_final/block/{fn}"
            active = f"assets/jeg/models/block/{fn}"
            if backup not in names:
                raise RuntimeError(f"Missing backup model in jegn jar: {backup}")
            bdata = z.read(backup)
            # Validate JSON before copying
            obj = json.loads(bdata.decode("utf-8"))
            if not obj.get("elements"):
                raise RuntimeError(f"Backup model has no elements: {backup}")
            if active not in names or z.read(active) != bdata:
                replacements[active] = bdata
        if JEG_STALE_PLURAL_TAG in names:
            removals.add(JEG_STALE_PLURAL_TAG)
    if not replacements and not removals:
        print(f"[OK] jegn already clean ({jar.name})")
        return 0
    if mode == "check":
        print(f"[NEEDS-PATCH] jegn restore_models={len(replacements)} remove_plural_tags={len(removals)}")
        return 1
    _rewrite_zip(jar, replacements, removals)
    print(f"[PATCHED] jegn restore_models={len(replacements)} remove_plural_tags={len(removals)}")
    return 0


# ---------------------------------------------------------------------------
# 3. Bytecode patches via OW2 ASM (pointblank, ntgl, epic-knights)
# ---------------------------------------------------------------------------

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice34 {
    static final int FIXED_DOS_DATE = ((2026 - 1980) << 9) | (1 << 5) | 1;

    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) >= 0) out.write(buf, 0, n);
        return out.toByteArray();
    }

    static ClassNode load(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] save(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Verify with ASM BasicVerifier (no classloading required).
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(check, 0);
        for (MethodNode m : check.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException("ASM verification failed on " + check.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new RuntimeException("Method not found: " + cn.name + "." + name + desc);
    }

    static boolean isSystemOut(AbstractInsnNode insn) {
        return insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("java/lang/System") && fi.name.equals("out")
                && fi.desc.equals("Ljava/io/PrintStream;");
    }

    static boolean isPrintln(AbstractInsnNode insn) {
        return insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("java/io/PrintStream") && mi.name.equals("println")
                && mi.desc.equals("(Ljava/lang/String;)V");
    }

    static boolean isUnsupportedThrow(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW
                    && t.desc.equals("java/lang/UnsupportedOperationException")) {
                return true;
            }
        }
        return false;
    }

    static boolean removeSystemOutStatements(MethodNode m) {
        boolean changed = false;
        AbstractInsnNode n = m.instructions.getFirst();
        while (n != null) {
            if (isSystemOut(n)) {
                AbstractInsnNode cur = n.getNext();
                while (cur != null && !isPrintln(cur)) {
                    cur = cur.getNext();
                }
                if (cur != null && isPrintln(cur)) {
                    AbstractInsnNode after = cur.getNext();
                    AbstractInsnNode p = n;
                    while (p != after) {
                        AbstractInsnNode next = p.getNext();
                        m.instructions.remove(p);
                        p = next;
                    }
                    changed = true;
                    n = after;
                    continue;
                }
            }
            n = n.getNext();
        }
        return changed;
    }

    // ---- Point Blank ----
    static boolean patchMiscUtil(ClassNode cn, boolean apply) {
        boolean need = false;

        MethodNode w = findMethod(cn, "lambda$static$0", "(Lnet/minecraft/network/FriendlyByteBuf;Lnet/minecraft/world/phys/Vec3;)V");
        if (isUnsupportedThrow(w)) {
            need = true;
            if (apply) {
                w.instructions.clear();
                w.tryCatchBlocks.clear();
                w.localVariables = null;
                w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
                w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "writeDouble", "(D)Lnet/minecraft/network/FriendlyByteBuf;", false));
                w.instructions.add(new InsnNode(Opcodes.POP));
                w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
                w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "writeDouble", "(D)Lnet/minecraft/network/FriendlyByteBuf;", false));
                w.instructions.add(new InsnNode(Opcodes.POP));
                w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                w.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                w.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
                w.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "writeDouble", "(D)Lnet/minecraft/network/FriendlyByteBuf;", false));
                w.instructions.add(new InsnNode(Opcodes.POP));
                w.instructions.add(new InsnNode(Opcodes.RETURN));
            }
        }

        MethodNode r = findMethod(cn, "lambda$static$1", "(Lnet/minecraft/network/FriendlyByteBuf;)Lnet/minecraft/world/phys/Vec3;");
        if (isUnsupportedThrow(r)) {
            need = true;
            if (apply) {
                r.instructions.clear();
                r.tryCatchBlocks.clear();
                r.localVariables = null;
                r.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
                r.instructions.add(new InsnNode(Opcodes.DUP));
                r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                r.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "readDouble", "()D", false));
                r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                r.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "readDouble", "()D", false));
                r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                r.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/FriendlyByteBuf", "readDouble", "()D", false));
                r.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
                r.instructions.add(new InsnNode(Opcodes.ARETURN));
            }
        }

        MethodNode ts = findMethod(cn, "getTimestamp", "(Lnet/minecraft/world/item/ItemStack;)J");
        boolean tsPatched = false;
        MethodInsnNode longVal = null;
        for (AbstractInsnNode n = ts.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/lang/Long") && mi.name.equals("longValue") && mi.desc.equals("()J")) {
                longVal = mi;
                AbstractInsnNode prev = mi.getPrevious();
                while (prev instanceof FrameNode || prev instanceof LabelNode || prev instanceof LineNumberNode) prev = prev.getPrevious();
                if (prev != null && prev.getOpcode() == Opcodes.LRETURN) tsPatched = true;
            }
        }
        // Check if we already inserted a null guard (IFNONNULL right before longValue)
        if (longVal != null) {
            AbstractInsnNode scan = longVal.getPrevious();
            while (scan instanceof LabelNode || scan instanceof FrameNode || scan instanceof LineNumberNode) scan = scan.getPrevious();
            if (scan != null && scan.getOpcode() == Opcodes.LRETURN) tsPatched = true;
            else {
                for (AbstractInsnNode k = ts.instructions.getFirst(); k != longVal; k = k.getNext()) {
                    if (k.getOpcode() == Opcodes.IFNONNULL) {
                        tsPatched = true;
                        break;
                    }
                }
            }
        }
        if (longVal != null && !tsPatched) {
            need = true;
            if (apply) {
                LabelNode ok = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                ins.add(new InsnNode(Opcodes.POP));
                ins.add(new InsnNode(Opcodes.LCONST_0));
                ins.add(new InsnNode(Opcodes.LRETURN));
                ins.add(ok);
                ins.add(new FrameNode(Opcodes.F_NEW, 3,
                        new Object[]{"net/minecraft/world/item/ItemStack",
                                     "net/minecraft/core/component/PatchedDataComponentMap",
                                     "net/minecraft/core/component/DataComponentMap"},
                        1, new Object[]{"java/lang/Long"}));
                ts.instructions.insertBefore(longVal, ins);
            }
        }
        return need;
    }

    static boolean startsWithNullFieldGuard(MethodNode m, String owner, String field, String desc) {
        int seen = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null && seen < 4; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) continue;
            if (seen == 0 && n.getOpcode() != Opcodes.ALOAD) return false;
            if (seen == 1 && !(n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(owner) && fi.name.equals(field) && fi.desc.equals(desc))) return false;
            if (seen == 2 && n.getOpcode() != Opcodes.IFNONNULL) return false;
            if (seen == 3 && n.getOpcode() != Opcodes.RETURN) return false;
            seen++;
        }
        return seen == 4;
    }

    static boolean patchEffectRequestPacket(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "handleEnqueued", "(Lcom/vicmatskiv/pointblank/NetworkService$MessageContext;)V");
        if (startsWithNullFieldGuard(m, cn.name, "startPosition", "Lnet/minecraft/world/phys/Vec3;")) {
            return false;
        }
        if (apply) {
            LabelNode ok = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "startPosition", "Lnet/minecraft/world/phys/Vec3;"));
            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            ins.add(new InsnNode(Opcodes.RETURN));
            ins.add(ok);
            ins.add(new FrameNode(Opcodes.F_NEW, 2,
                    new Object[]{cn.name, "com/vicmatskiv/pointblank/NetworkService$MessageContext"},
                    0, new Object[]{}));
            m.instructions.insert(ins);
        }
        return true;
    }

    static boolean patchEffectBroadcastPacket(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "launchEffect", "(Lcom/vicmatskiv/pointblank/network/EffectBroadcastPacket;)V");
        // Check if already patched: look for GETFIELD Minecraft.level followed by IFNONNULL
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("level")) {
                AbstractInsnNode nx = n.getNext();
                if (nx != null && nx.getOpcode() == Opcodes.IFNONNULL) {
                    return false;
                }
                if (apply) {
                    // Insert right before `aload_1; getfield level`
                    AbstractInsnNode before = n.getPrevious();
                    LabelNode ok = new LabelNode();
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                    ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                    ins.add(new InsnNode(Opcodes.RETURN));
                    ins.add(ok);
                    ins.add(new FrameNode(Opcodes.F_NEW, 3,
                            new Object[]{"com/vicmatskiv/pointblank/network/EffectBroadcastPacket",
                                         "net/minecraft/client/Minecraft",
                                         "net/minecraft/world/entity/player/Player"},
                            0, new Object[]{}));
                    m.instructions.insertBefore(before, ins);
                }
                return true;
            }
        }
        throw new RuntimeException("Minecraft.level not found in EffectBroadcastPacket.launchEffect");
    }

    static boolean patchAimingFeature(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "applyAimingPosition", "(Lnet/minecraft/world/item/ItemStack;Lcom/mojang/blaze3d/vertex/PoseStack;FF)V");
        if (apply) {
            return removeSystemOutStatements(m);
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isSystemOut(n)) return true;
        }
        return false;
    }

    // ---- NTGL ----
    static boolean patchProjectileExplosion(ClassNode cn, boolean apply) {
        boolean need = false;
        MethodNode fin = findMethod(cn, "finalizeExplosion", "(Z)V");
        MethodNode des = findMethod(cn, "destroyBlocks", "()V");
        if (!apply) {
            for (AbstractInsnNode n = fin.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isSystemOut(n)) return true;
            }
            for (AbstractInsnNode n = des.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isSystemOut(n)) return true;
                if (n instanceof MethodInsnNode mi && mi.name.equals("stream") && mi.owner.equals("java/util/HashSet")) return true;
            }
            return false;
        }
        need |= removeSystemOutStatements(fin);
        need |= removeSystemOutStatements(des);
        // Also remove dead: aload_1; invokevirtual HashSet.stream; aload_0; indy test; invokeinterface filter; invokeinterface count; lstore 5
        for (AbstractInsnNode n = des.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashSet") && mi.name.equals("stream")) {
                AbstractInsnNode start = n.getPrevious();
                AbstractInsnNode cur = n;
                while (cur != null && cur.getOpcode() != Opcodes.LSTORE) cur = cur.getNext();
                if (start != null && cur != null && cur.getOpcode() == Opcodes.LSTORE) {
                    AbstractInsnNode after = cur.getNext();
                    AbstractInsnNode p = start;
                    while (p != after) {
                        AbstractInsnNode nx = p.getNext();
                        if (!(p instanceof LabelNode) && !(p instanceof FrameNode) && !(p instanceof LineNumberNode)) {
                            des.instructions.remove(p);
                        }
                        p = nx;
                    }
                    need = true;
                    break;
                }
            }
        }
        return need;
    }

    static boolean patchWorkbenchRecipeSerializer(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "lambda$static$0", "(Lcom/mojang/serialization/codecs/RecordCodecBuilder$Instance;)Lcom/mojang/datafixers/kinds/App;");
        if (apply) {
            return removeSystemOutStatements(m);
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isSystemOut(n)) return true;
        }
        return false;
    }

    // ---- Epic Knights ----
    static boolean patchLanceItem(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "onHurtEntity", "(Lnet/minecraft/world/damagesource/DamageSource;Lnet/minecraft/world/entity/LivingEntity;F)Z");
        // Detect two consecutive `getDamageValue; getMaxDamage; iconst_1; isub; if_icmplt; aload_0; aload_9; invokevirtual onBroken`
        List<AbstractInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("onBroken")
                    && mi.desc.equals("(Lnet/minecraft/world/entity/player/Player;)V")) {
                hits.add(n);
            }
        }
        if (hits.size() < 3) {
            return false; // already deduplicated (2 remaining: one at maxDamage-1, one at maxDamage)
        }
        if (!apply) return true;
        // Remove the FIRST duplicate block: `aload 10; invokevirtual getDamageValue; aload 10; getMaxDamage; iconst_1; isub; if_icmplt L; aload_0; aload_9; invokevirtual onBroken`.
        AbstractInsnNode firstOnBroken = hits.get(0);
        AbstractInsnNode p = firstOnBroken;
        boolean sawGetDamage = false;
        while (p != null) {
            if (!sawGetDamage && p instanceof MethodInsnNode mi && mi.name.equals("getDamageValue")) {
                sawGetDamage = true;
            } else if (sawGetDamage && p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 10) {
                break;
            }
            p = p.getPrevious();
        }
        if (p == null || !sawGetDamage) throw new RuntimeException("Could not locate start of duplicate onBroken check in LanceItem");
        AbstractInsnNode after = firstOnBroken.getNext();
        while (p != after) {
            AbstractInsnNode nx = p.getNext();
            if (!(p instanceof LineNumberNode)) {
                m.instructions.remove(p);
            }
            p = nx;
        }
        return true;
    }

    static boolean patchEkClientEvents(ClassNode cn, boolean apply) {
        MethodNode m = findMethod(cn, "onMouseInput", "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/client/input/MouseButtonInfo;I)Ldev/architectury/event/EventResult;");
        boolean hasActionGuard = false;
        int seen = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null && seen < 5; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) continue;
            if (seen == 0 && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 2) seen++;
            else if (seen == 1 && n.getOpcode() == Opcodes.ICONST_1) seen++;
            else if (seen == 2 && n.getOpcode() == Opcodes.IF_ICMPEQ) seen++;
            else if (seen == 3 && n instanceof MethodInsnNode mi && mi.name.equals("pass")) seen++;
            else if (seen == 4 && n.getOpcode() == Opcodes.ARETURN) { hasActionGuard = true; break; }
            else break;
        }
        boolean hasDefaultKey = false;
        MethodInsnNode defaultKeyNode = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/KeyMapping")
                    && mi.name.equals("getDefaultKey") && mi.desc.equals("()Lcom/mojang/blaze3d/platform/InputConstants$Key;")) {
                hasDefaultKey = true;
                defaultKeyNode = mi;
                break;
            }
        }
        if (hasActionGuard && !hasDefaultKey) return false;
        if (!apply) return true;
        if (!hasActionGuard) {
            LabelNode ok = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, ok));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/architectury/event/EventResult", "pass", "()Ldev/architectury/event/EventResult;", false));
            ins.add(new InsnNode(Opcodes.ARETURN));
            ins.add(ok);
            ins.add(new FrameNode(Opcodes.F_NEW, 3,
                    new Object[]{"net/minecraft/client/Minecraft",
                                 "net/minecraft/client/input/MouseButtonInfo",
                                 Opcodes.INTEGER},
                    0, new Object[]{}));
            m.instructions.insert(ins);
        }
        if (defaultKeyNode != null) {
            defaultKeyNode.name = "getKey";
        }
        return true;
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        Path jar = Paths.get(args[2]);
        boolean apply = mode.equals("apply");

        Map<String, Boolean> targets = new LinkedHashMap<>();
        switch (kind) {
            case "pointblank" -> {
                targets.put("com/vicmatskiv/pointblank/util/MiscUtil.class", false);
                targets.put("com/vicmatskiv/pointblank/network/EffectRequestPacket.class", false);
                targets.put("com/vicmatskiv/pointblank/network/EffectBroadcastPacket.class", false);
                targets.put("com/vicmatskiv/pointblank/feature/AimingFeature.class", false);
            }
            case "ntgl" -> {
                targets.put("com/nukateam/ntgl/common/util/world/ProjectileExplosion.class", false);
                targets.put("com/nukateam/ntgl/modules/crafting/recipe/WorkbenchRecipeSerializer.class", false);
            }
            case "epic-knights" -> {
                targets.put("com/magistuarmory/item/LanceItem.class", false);
                targets.put("com/magistuarmory/event/ClientEvents.class", false);
            }
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        Map<String, byte[]> updated = new LinkedHashMap<>();
        List<String> needed = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            for (String entryName : targets.keySet()) {
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) throw new RuntimeException("Missing class entry: " + entryName);
                byte[] orig = readAll(zf.getInputStream(ze));
                ClassNode cn = load(orig);
                boolean ch = switch (entryName) {
                    case "com/vicmatskiv/pointblank/util/MiscUtil.class" -> patchMiscUtil(cn, apply);
                    case "com/vicmatskiv/pointblank/network/EffectRequestPacket.class" -> patchEffectRequestPacket(cn, apply);
                    case "com/vicmatskiv/pointblank/network/EffectBroadcastPacket.class" -> patchEffectBroadcastPacket(cn, apply);
                    case "com/vicmatskiv/pointblank/feature/AimingFeature.class" -> patchAimingFeature(cn, apply);
                    case "com/nukateam/ntgl/common/util/world/ProjectileExplosion.class" -> patchProjectileExplosion(cn, apply);
                    case "com/nukateam/ntgl/modules/crafting/recipe/WorkbenchRecipeSerializer.class" -> patchWorkbenchRecipeSerializer(cn, apply);
                    case "com/magistuarmory/item/LanceItem.class" -> patchLanceItem(cn, apply);
                    case "com/magistuarmory/event/ClientEvents.class" -> patchEkClientEvents(cn, apply);
                    default -> false;
                };
                if (ch) {
                    needed.add(entryName);
                    if (apply) {
                        updated.put(entryName, save(cn));
                    }
                }
            }
        }

        if (needed.isEmpty()) {
            System.out.println("[OK] " + kind + " already clean (" + jar.getFileName() + ")");
            System.exit(0);
        }
        if (!apply) {
            System.out.println("[NEEDS-PATCH] " + kind + " classes=" + needed);
            System.exit(1);
        }

        Path tmp = jar.resolveSibling(jar.getFileName().toString() + ".v25tmp");
        try (ZipInputStream zin = new ZipInputStream(new BufferedInputStream(Files.newInputStream(jar)));
             ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            ZipEntry e;
            while ((e = zin.getNextEntry()) != null) {
                String name = e.getName();
                byte[] data = updated.containsKey(name) ? updated.get(name) : readAll(zin);
                ZipEntry ne = new ZipEntry(name);
                if (updated.containsKey(name)) {
                    ne.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0));
                } else {
                    ne.setTime(e.getTime());
                }
                boolean isJij = (name.startsWith("META-INF/jars/") || name.startsWith("META-INF/jarjar/")) && name.endsWith(".jar");
                if (isJij || e.getMethod() == ZipEntry.STORED) {
                    ne.setMethod(ZipEntry.STORED);
                    ne.setSize(data.length);
                    ne.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    ne.setCrc(crc.getValue());
                } else {
                    ne.setMethod(ZipEntry.DEFLATED);
                }
                zout.putNextEntry(ne);
                zout.write(data);
                zout.closeEntry();
            }
        }
        Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
        System.out.println("[PATCHED] " + kind + " classes=" + needed);
    }
}
"""


def _run_asm(kind: str, mode: str, jar: Path) -> subprocess.CompletedProcess:
    cp = _find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="slice34_asm_") as td:
        tdir = Path(td)
        src = tdir / "PatchSlice34.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        c = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stderr}\n{c.stdout}")
        r = subprocess.run(
            ["java", "-cp", cp + os.pathsep + str(tdir), "PatchSlice34", kind, mode, str(jar)],
            capture_output=True,
            text=True,
        )
        if r.stdout:
            print(r.stdout.strip())
        if r.stderr:
            print(r.stderr.strip(), file=sys.stderr)
        return r


def _dispatch(kind: str, mode: str, jar: Path) -> int:
    if kind == "tacz":
        return _process_tacz(mode, jar)
    if kind == "jegn":
        return _process_jegn(mode, jar)
    return _run_asm(kind, mode, jar).returncode


def _corrupt_for_negative_test(kind: str, patched_jar: Path, neg_jar: Path) -> None:
    if kind == "tacz":
        with zipfile.ZipFile(patched_jar, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename.endswith("ak74m.animation.json"):
                    data = data.replace(b"tacz:ak74m/ak74m_inspect_tilt", b"tacz:ak74m:ak74m_inspect_tilt")
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zout.writestr(zi, data)
    elif kind == "jegn":
        with zipfile.ZipFile(patched_jar, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for info in zin.infolist():
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zout.writestr(zi, zin.read(info.filename))
            zi = zipfile.ZipInfo(JEG_STALE_PLURAL_TAG, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zi, b'{"values":["minecraft:grass"]}')
    else:
        # Remove one patched class entry or replace with pre-patch class from original jar
        orig = DEFAULT_JARS[kind]
        target_cls = {
            "pointblank": "com/vicmatskiv/pointblank/util/MiscUtil.class",
            "ntgl": "com/nukateam/ntgl/modules/crafting/recipe/WorkbenchRecipeSerializer.class",
            "epic-knights": "com/magistuarmory/event/ClientEvents.class",
        }[kind]
        with zipfile.ZipFile(orig, "r") as zo:
            orig_bytes = zo.read(target_cls)
        with zipfile.ZipFile(patched_jar, "r") as zin, zipfile.ZipFile(neg_jar, "w") as zout:
            for info in zin.infolist():
                data = orig_bytes if info.filename == target_cls else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zout.writestr(zi, data)


def run_self_test(targets: list[tuple[str, Path]]) -> int:
    all_ok = True
    for kind, jar in targets:
        with tempfile.TemporaryDirectory(prefix=f"s34_test_{kind}_") as td:
            tdir = Path(td)
            a = tdir / jar.name
            b = tdir / ("b_" + jar.name)
            shutil.copy2(jar, a)
            shutil.copy2(jar, b)
            r0 = _dispatch(kind, "check", a)
            r1 = _dispatch(kind, "apply", a)
            chk = _dispatch(kind, "check", a)
            sha1 = _sha256(a)
            r2 = _dispatch(kind, "apply", a)
            sha2 = _sha256(a)
            rb = _dispatch(kind, "apply", b)
            shab = _sha256(b)
            neg = tdir / ("neg_" + jar.name)
            _corrupt_for_negative_test(kind, a, neg)
            rn = _dispatch(kind, "check", neg)
            zinfo = _verify_zip(a)
            idem = (chk == 0 and r2 == 0 and sha1 == sha2)
            det = (rb == 0 and sha1 == shab)
            neg_ok = (rn != 0)
            ok = (r1 == 0 and idem and det and neg_ok)
            all_ok &= ok
            print(
                f"SELF_TEST[{kind}] r0={r0} r1={r1} chk={chk} r2={r2} "
                f"IDEM={idem} DET={det} NEG={neg_ok} "
                f"testzip={zinfo['testzip']} dups={zinfo['dups']} bad_jij={zinfo['bad_jij']} "
                f"sha={sha1[:12]}"
            )
    return 0 if all_ok else 1


def _resolve_targets(args: argparse.Namespace) -> list[tuple[str, Path]]:
    if args.jar_opt:
        out = []
        for raw in args.jar_opt:
            p = Path(raw)
            out.append((_kind_for_jar(p), p))
        return out
    if args.jars:
        out = []
        for raw in args.jars:
            p = Path(raw)
            if p.is_dir():
                for kind, default_p in DEFAULT_JARS.items():
                    cand = p / default_p.name
                    if cand.exists():
                        out.append((kind, cand))
            else:
                out.append((_kind_for_jar(p), p))
        return out
    return list(DEFAULT_JARS.items())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jars", nargs="*")
    ap.add_argument("--jar", dest="jar_opt", action="append")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    targets = _resolve_targets(args)
    if not targets:
        print("No matching Slice 34 jars found.", file=sys.stderr)
        return 1

    if args.self_test:
        return run_self_test(targets)

    mode = "apply" if args.apply else "check"
    rc = 0
    for kind, jar in targets:
        r = _dispatch(kind, mode, jar)
        if r == 0 and mode == "apply":
            zi = _verify_zip(jar)
            print(f"UNLOCK_META[{kind}] path={jar} size={jar.stat().st_size} sha256={_sha256(jar)} testzip={zi['testzip']} dups={zi['dups']} bad_jij={zi['bad_jij']}")
        elif r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
