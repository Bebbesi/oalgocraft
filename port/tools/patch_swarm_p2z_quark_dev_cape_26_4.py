#!/usr/bin/env python3
"""Swarm Phase 2z Quark contributor-cape crash patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jar:
  Quark-26.4-4.1-490.jar (1 class: the mixin annotation only, no bytecode)

Crash (client, drawing a player, e.g. the survival inventory):
  java.lang.NullPointerException: Cannot invoke "net.minecraft.core.ClientAsset$Texture.texturePath()"
      because the return value of "net.minecraft.world.entity.player.PlayerSkin.cape()" is null
    at net.minecraft.client.renderer.entity.layers.CapeLayer.submit(CapeLayer.java:58)

  MC 26.4 `CapeLayer.submit(PoseStack, SubmitNodeCollector, int, AvatarRenderState, float, float)` calls
  `skin.cape()` twice: once for the `!= null` check (line 47) and once for the texture it draws (line 58).
  Quark's `org/violetmoon/quark/mixin/mixins/client/CapeLayerMixin.quark$useDevCape` is a MixinExtras
  `@ModifyExpressionValue` on `PlayerSkin.cape()` with `ordinal = 0`: for a player Quark counts as a developer
  (`ContributorRewardHandler.getTier(name) >= 99`, looked up by player name) it returns Quark's dev cape on the
  check only. A developer without a Mojang cape passes the check with the dev cape and then draws `null`.
  Offline players named `Dev` (the default of `scripts/launch_client.py`) hit it on the first inventory frame;
  in multiplayer every client that draws such a player crashes.

Fix:
  Removes `ordinal = 0` from that `@At`, so the modifier applies to both `cape()` calls: the check and the
  drawn texture agree (the dev cape for developers, the player's own cape for everyone else). Only the
  annotation changes; the method body and every other mixin stay as they are.

Keeps entry order, compression method and timestamps; validates the written class with
`CheckClassAdapter(..., true)`, verifies the full stream/CRC of the new jar before an
`8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2z_quark_dev_cape_26_4.py --apply <mods_dir|jar> [--asm-dir <path>]
    python port/tools/patch_swarm_p2z_quark_dev_cape_26_4.py --check <mods_dir|jar> [--asm-dir <path>]

Environment: OALGO_JAVA_EXE / OALGO_JAVAC_EXE pick the JDK (17 or newer).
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

TARGET_JAR = "Quark-26.4-4.1-490.jar"

_CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = tuple(
    c for c in (
        os.environ.get("OALGO_JAVA_EXE"),
        str(_CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe"),
        r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\java.exe",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
    ) if c
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = tuple(
    c for c in (
        os.environ.get("OALGO_JAVAC_EXE"),
        r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin\javac.exe",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    ) if c
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (str(_CLIENT_DIR / "libraries" / "org" / "ow2" / "asm"),)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2zQuarkDevCapeAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    private static final String MIXIN = "org/violetmoon/quark/mixin/mixins/client/CapeLayerMixin";
    private static final String MIXIN_ENTRY = MIXIN + ".class";
    private static final String METHOD = "quark$useDevCape";
    private static final String MODIFY_EXPRESSION_VALUE = "Lcom/llamalad7/mixinextras/injector/ModifyExpressionValue;";
    private static final String AT = "Lorg/spongepowered/asm/mixin/injection/At;";
    private static final String CAPE_TARGET =
        "Lnet/minecraft/world/entity/player/PlayerSkin;cape()Lnet/minecraft/core/ClientAsset$Texture;";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2zQuarkDevCapeAsmPatcher <apply|check> <jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        int issues = processJar(Path.of(args[1]), apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        byte[] orig;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(MIXIN_ENTRY);
            if (e == null) throw new FileNotFoundException("Missing " + MIXIN_ENTRY + " in " + fname);
            orig = readAll(zf.getInputStream(e));
        }

        List<String> notes = new ArrayList<>();
        byte[] patched = patchMixin(orig, notes, apply);

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }
        if (patched == null) {
            System.out.println("ASM already patched " + fname + " (0 changes)");
            return 0;
        }

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2zquark.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) continue;
                    byte[] data = MIXIN_ENTRY.equals(name) ? patched : readAll(zf.getInputStream(in));
                    if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
            System.out.println("ASM patched " + fname + " (1 class: " + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    // --- Drop ordinal = 0 from @ModifyExpressionValue(at = @At(target = PlayerSkin.cape())) ---
    private static byte[] patchMixin(byte[] orig, List<String> notes, boolean apply) {
        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(orig).accept(cn, 0);
        if (!MIXIN.equals(cn.name)) throw new IllegalStateException("Unexpected class name " + cn.name);
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (METHOD.equals(mn.name)) {
                if (target != null) throw new IllegalStateException("Two " + METHOD + " methods in " + MIXIN);
                target = mn;
            }
        }
        if (target == null) throw new IllegalStateException("Method " + METHOD + " not found in " + MIXIN);
        if (target.visibleAnnotations == null) throw new IllegalStateException(METHOD + " has no annotations");

        int capeAts = 0;
        int withOrdinal = 0;
        for (AnnotationNode an : target.visibleAnnotations) {
            if (!MODIFY_EXPRESSION_VALUE.equals(an.desc) || an.values == null) continue;
            for (int i = 0; i + 1 < an.values.size(); i += 2) {
                if (!"at".equals(an.values.get(i))) continue;
                Object v = an.values.get(i + 1);
                List<?> ats = v instanceof List<?> l ? l : List.of(v);
                for (Object o : ats) {
                    if (!(o instanceof AnnotationNode at) || !AT.equals(at.desc) || at.values == null) continue;
                    if (!CAPE_TARGET.equals(valueOf(at, "target"))) continue;
                    capeAts++;
                    int idx = indexOf(at, "ordinal");
                    if (idx >= 0) {
                        withOrdinal++;
                        if (apply) {
                            at.values.remove(idx + 1);
                            at.values.remove(idx);
                        }
                    }
                }
            }
        }
        if (capeAts == 0) {
            throw new IllegalStateException("No @ModifyExpressionValue @At(target = PlayerSkin.cape()) on "
                + MIXIN + "." + METHOD + " (jar changed?)");
        }
        if (withOrdinal == 0) return null;
        notes.add("CAPE_LAYER_DEV_CAPE_ALL_ORDINALS");
        if (!apply) return null;
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassNode(ASM_API), true), 0);
        return out;
    }

    private static Object valueOf(AnnotationNode an, String key) {
        int idx = indexOf(an, key);
        return idx >= 0 ? an.values.get(idx + 1) : null;
    }

    private static int indexOf(AnnotationNode an, String key) {
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) return i;
        }
        return -1;
    }

    // --- Helpers ---
    private static void verifyZip(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[16384];
            while (en.hasMoreElements()) {
                try (InputStream is = zf.getInputStream(en.nextElement())) {
                    while (is.read(buf) >= 0) {
                        // verify stream + CRC
                    }
                }
            }
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) return false;
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) continue;
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable (set OALGO_{name.upper()}_EXE).")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in required:
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in required):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2z_quark_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2zQuarkDevCapeAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "17", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2zQuarkDevCapeAsmPatcher", mode, str(jar_path)],
            check=False,
        )
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / TARGET_JAR
    return p


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2z Quark contributor-cape crash patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or Quark jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or Quark jar) to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    jar_path = resolve_target(args.apply if args.apply else args.check)
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc != 0:
        return rc
    verify_zip_integrity(jar_path)
    if mode == "check":
        dt = time.monotonic() - t0
        print(f"Checked {jar_path.name}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
