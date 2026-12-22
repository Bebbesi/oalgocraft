#!/usr/bin/env python3
"""p3t fix: the v1.0.16 v3 client does not start (mixins of the new mods target pre-26.4 method bodies).

Root cause (v3 client boot test 2026-12-22 plus a static audit of all 6120 mixins against the 26.4 classes):
  Boot stops with "Critical injection failure: Redirector ae2lt$authorizeVerticalFlightInput ... Scanned 0 target(s)".
  Five mixins in three jars look for members that moved or changed type in 26.4 / NeoForge 26.4.0.32:
  - AE2 Lightning Tech LocalPlayerPhaseMovementMixin: aiStep now calls addDeltaMovement(DDD), not setDeltaMovement(Vec3).
  - Hexerei LocalPlayerMixin: ServerboundPlayerInputPacket is now created in sendChanges(), not tick().
  - Immersive Engineering SoundEngineMixin: NeoForge moved the body of play() to playWithoutEvent().
  - ExtendedAE Plus AbstractContainerScreenAccessor: the hoveredSlot field is gone (the slot is computed on demand).
  - ExtendedAE Plus ClusterAssemblerMatrixMixin: the shadowed crafter sets are java.util.Set, not ReferenceSet.
  Create: Food then fails to construct ("Common object's namespace does not match register namespace createfood"):
  it adds the renderer of farmersdelight:cooking_pot to its own DependentDeferredRegister.
  Then registration fails with "Adding duplicate value ... to registry": Botany Pots Tiers, Full Block
  Energistics and Spears register one non-capturing lambda (a single instance) under several keys, and the 26.4 client
  registries reject duplicate values.

Fix (idempotent, OW2 ASM 9.x): retarget the three injectors; read the hovered slot with the public
  AbstractContainerScreen.getRawHoveredSlot(), drop the obsolete "clear hovered slot" call and both accessors; use
  java.util.Set and java.util.Iterator in the matrix mixin; give the Farmer's Delight renderer its own register with
  the farmersdelight namespace; wrap each renderer provider so every entry is a distinct object. Jars are found by content, not by name.

Usage:
  python -B patch_swarm_p3t_v3_boot_mixins_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_v3_boot_mixins_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchV3BootMixins"
MARKERS = {
    "com/moakiee/ae2lt/mixin/client/LocalPlayerPhaseMovementMixin.class",
    "net/joefoxe/hexerei/mixin/LocalPlayerMixin.class",
    "blusunrize/immersiveengineering/mixin/coremods/client/SoundEngineMixin.class",
    "com/extendedae_plus/mixin/accessor/AbstractContainerScreenAccessor.class",
    "dev/averageanime/neoforge/CreateFood$ClientInit.class",
    "net/darkhax/bookshelf/neoforge/impl/util/NeoForgeRegistryHelper.class",
    "gripe/_90/fulleng/client/FullBlockEnergisticsClient.class",
    "com/doodle/spearsmod/client/ClientSetup.class",
}
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.commons.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchV3BootMixins {
    static final String AE2LT = "com/moakiee/ae2lt/mixin/client/LocalPlayerPhaseMovementMixin";
    static final String HEX = "net/joefoxe/hexerei/mixin/LocalPlayerMixin";
    static final String IE = "blusunrize/immersiveengineering/mixin/coremods/client/SoundEngineMixin";
    static final String FOOD = "dev/averageanime/neoforge/CreateFood$ClientInit", DDR = "net/neoforged/neoforge/client/registries/DependentDeferredRegister";
    static final String SHELF = "net/darkhax/bookshelf/neoforge/impl/util/NeoForgeRegistryHelper", BERP = "net/minecraft/client/renderer/blockentity/BlockEntityRendererProvider",
        BER = "net/minecraft/client/renderer/blockentity/BlockEntityRenderer", FULLENG = "gripe/_90/fulleng/client/FullBlockEnergisticsClient",
        SPEARS = "com/doodle/spearsmod/client/ClientSetup", ERP = "net/minecraft/client/renderer/entity/EntityRendererProvider";
    static final String EAEP = "com/extendedae_plus/";
    static final String ACC = EAEP + "mixin/accessor/AbstractContainerScreenAccessor";
    static final String MATRIX = EAEP + "mixin/extendedae/common/matrix/ClusterAssemblerMatrixMixin";
    static final String LP = "net/minecraft/client/player/LocalPlayer", ACS = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    static final String OLD_D = "(L" + LP + ";Lnet/minecraft/world/phys/Vec3;)V", NEW_D = "(L" + LP + ";DDD)V";
    static final String REFSET = "it/unimi/dsi/fastutil/objects/ReferenceSet", OBJIT = "it/unimi/dsi/fastutil/objects/ObjectIterator";

    static AnnotationNode injector(ClassNode c, String method) {
        for (MethodNode m : c.methods) if (m.name.equals(method) && m.visibleAnnotations != null)
            for (AnnotationNode a : m.visibleAnnotations) if (a.values != null && a.values.contains("at")) return a;
        throw new IllegalStateException("injector " + c.name + "." + method + " not found");
    }
    static boolean retarget(ClassNode c, String handler, String from, String to) {
        AnnotationNode a = injector(c, handler);
        int i = a.values.indexOf("method") + 1;
        if (a.values.get(i).equals(List.of(to))) return false;
        if (!a.values.get(i).equals(List.of(from))) throw new IllegalStateException("unexpected target " + a.values.get(i) + " in " + c.name);
        a.values.set(i, new ArrayList<>(List.of(to)));
        return true;
    }

    /** Wraps the provider passed to every RegisterHelper.register call of the method, so each entry is a new object. */
    static boolean distinctProviders(ClassNode c, String method, String provider, String renderer) {
        String type = "L" + provider + ";", sam = "(L" + provider + "$Context;)L" + renderer + ";";
        int calls = 0, wrapped = 0;
        for (MethodNode m : c.methods) {
            if (!m.name.startsWith(method)) continue;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (!(i instanceof MethodInsnNode x) || !x.name.equals("register") || !x.owner.endsWith("RegisterEvent$RegisterHelper")) continue;
                calls++;
                if (x.getPrevious() instanceof InvokeDynamicInsnNode d && d.desc.equals("(" + type + ")" + type)) continue;
                wrapped++;
                m.instructions.insertBefore(x, new InvokeDynamicInsnNode("create", "(" + type + ")" + type,
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getMethodType(sam), new Handle(Opcodes.H_INVOKEINTERFACE, provider, "create", sam, true), Type.getMethodType(sam)));
            }
        }
        if (calls == 0) throw new IllegalStateException("renderer registration not found in " + c.name);
        return wrapped > 0;
    }

    static boolean createFood(ClassNode c) {
        for (MethodNode m : c.methods) for (AbstractInsnNode i : m.instructions.toArray()) {
            if (!(i instanceof MethodInsnNode x) || !x.name.equals("registerRenderers") || !x.owner.endsWith("/FarmersDelightClient")) continue;
            if (!(x.getPrevious() instanceof VarInsnNode load)) return false;
            if (load.getOpcode() != Opcodes.ALOAD || !m.desc.startsWith("(Lnet/neoforged/bus/api/IEventBus;")) throw new IllegalStateException("unexpected renderer registration in " + c.name);
            InsnList own = new InsnList();
            own.add(new LdcInsnNode("farmersdelight"));
            own.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DDR, "createBlockEntityRenderers", "(Ljava/lang/String;)L" + DDR + "$BlockEntityRenderers;", false));
            own.add(new InsnNode(Opcodes.DUP));
            m.instructions.insertBefore(load, own);
            m.instructions.remove(load);
            m.instructions.insert(x, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DDR + "$BlockEntityRenderers", "register", "(Lnet/neoforged/bus/api/IEventBus;)V", false));
            m.instructions.insert(x, new VarInsnNode(Opcodes.ALOAD, 0));
            return true;
        }
        throw new IllegalStateException("registerRenderers call not found in " + c.name);
    }

    static boolean ae2lt(ClassNode c) {
        boolean hit = false;
        for (MethodNode m : c.methods) {
            if (!m.name.contains("ae2lt$authorizeVerticalFlightInput") || !m.desc.equals(OLD_D)) continue;
            hit = true;
            m.desc = NEW_D; m.localVariables = null;
            int v = (m.access & Opcodes.ACC_STATIC) != 0 ? 1 : 2;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (i instanceof VarInsnNode x && x.var == v) {
                    m.instructions.insertBefore(i, new VarInsnNode(Opcodes.DLOAD, v));
                    m.instructions.insertBefore(i, new VarInsnNode(Opcodes.DLOAD, v + 2));
                    m.instructions.set(i, new VarInsnNode(Opcodes.DLOAD, v + 4));
                } else if (i instanceof InvokeDynamicInsnNode d) {
                    d.desc = d.desc.replace("Lnet/minecraft/world/phys/Vec3;", "DDD");
                    Handle h = (Handle) d.bsmArgs[1];
                    d.bsmArgs[1] = new Handle(h.getTag(), h.getOwner(), h.getName(), NEW_D, h.isInterface());
                } else if (i instanceof MethodInsnNode x && x.name.equals("setDeltaMovement")) {
                    x.name = "addDeltaMovement"; x.desc = "(DDD)V";
                }
            }
        }
        if (hit) {
            AnnotationNode a = injector(c, "ae2lt$authorizeVerticalFlightInput");
            Object at = a.values.get(a.values.indexOf("at") + 1);
            AnnotationNode n = (AnnotationNode) (at instanceof List<?> l ? l.get(0) : at);
            n.values.set(n.values.indexOf("target") + 1, "L" + LP + ";addDeltaMovement(DDD)V");
        }
        return hit;
    }

    static boolean hoveredSlot(ClassNode c) {
        if (c.name.equals(ACC)) return c.methods.removeIf(m -> m.name.endsWith("etHoveredSlot"));
        boolean hit = false;
        for (MethodNode m : c.methods) for (AbstractInsnNode i : m.instructions.toArray()) {
            if (!(i instanceof MethodInsnNode x) || !x.owner.equals(ACC) || !x.name.endsWith("etHoveredSlot")) continue;
            hit = true;
            if (x.name.equals("eap$getHoveredSlot")) {
                TypeInsnNode cast = (TypeInsnNode) x.getPrevious();
                cast.desc = ACS;
                m.instructions.set(x, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACS, "getRawHoveredSlot", x.desc, false));
            } else {
                AbstractInsnNode nul = x.getPrevious(), cast = nul.getPrevious(), load = cast.getPrevious();
                if (nul.getOpcode() != Opcodes.ACONST_NULL || cast.getOpcode() != Opcodes.CHECKCAST || load.getOpcode() != Opcodes.ALOAD)
                    throw new IllegalStateException("unexpected setHoveredSlot call in " + c.name);
                for (AbstractInsnNode r : new AbstractInsnNode[]{load, cast, nul, x}) m.instructions.remove(r);
            }
        }
        return hit;
    }

    /** Returns the patched node, or null when the class needs no change. */
    static ClassNode patch(ClassNode c) {
        if (c.name.equals(AE2LT)) return ae2lt(c) ? c : null;
        if (c.name.equals(HEX)) return retarget(c, "redirectConstructor", "tick", "sendChanges") ? c : null;
        if (c.name.equals(IE)) return retarget(c, "adjustVolumeAtStart", "play", "playWithoutEvent") ? c : null;
        if (c.name.equals(FOOD)) return createFood(c) ? c : null;
        if (c.name.equals(SHELF)) return distinctProviders(c, "lambda$registerRenderers$1", BERP, BER) ? c : null;
        if (c.name.equals(FULLENG)) return distinctProviders(c, "lambda$new$1", BERP, BER) ? c : null;
        if (c.name.equals(SPEARS)) return distinctProviders(c, "lambda$registerRenderers$0", ERP, "net/minecraft/client/renderer/entity/EntityRenderer") ? c : null;
        if (c.name.equals(MATRIX)) {
            if (c.fields.stream().noneMatch(f -> f.desc.equals("L" + REFSET + ";"))) return null;
            ClassNode out = new ClassNode();
            c.accept(new ClassRemapper(out, new SimpleRemapper(Opcodes.ASM9, Map.of(REFSET, "java/util/Set", OBJIT, "java/util/Iterator"))));
            return out;
        }
        return c.name.startsWith(EAEP) && hoveredSlot(c) ? c : null;
    }

    // args: jar outDir [apply]   prints: "SITES n", "M entry"
    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            for (ZipEntry en : Collections.list(z.entries())) {
                String n = en.getName();
                if (!n.endsWith(".class")) continue;
                String cn = n.substring(0, n.length() - 6);
                if (!cn.equals(AE2LT) && !cn.equals(HEX) && !cn.equals(IE) && !cn.equals(FOOD) && !cn.equals(SHELF) && !cn.equals(FULLENG) && !cn.equals(SPEARS) && !cn.startsWith(EAEP)) continue;
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, 0);
                ClassNode p = patch(c);
                if (p == null) continue;
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                p.accept(cw);
                new ClassReader(cw.toByteArray()).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                changed.put(n, cw.toByteArray());
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent()); Files.write(p, en.getValue());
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
    missing = [k for k in ("core", "tree", "util", "analysis", "commons") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis", "commons"))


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
            def put(name, data, date_time, attr, stored):
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr,
                    info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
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
        print(f"ERROR: no jar with the affected mixins in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_boot_") as td:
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
