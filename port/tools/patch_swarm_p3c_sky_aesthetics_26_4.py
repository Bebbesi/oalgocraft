#!/usr/bin/env python3
"""
p3c MC 26.4 compatibility patcher for sky_aesthetics-neoforge-2.1.4.jar (CC0-1.0).

Changes (idempotent, OW2 ASM 9.x + Compat264 helper compiled against local MC 26.4 libs):
  - Remaps the 4 RenderPearl -> Blaze3D class moves + RenderPipelines move.
  - Bridges RenderPipelines.{CELESTIAL,STARS} to RenderPipelines.sky(new SkyParameters(SkyElement.*)).
  - Wires getCompiledPipeline and createRenderPass to RenderPassLayouts.COLOR_DEPTH.
  - Updates TextureAtlas.{getSampler,getTextureView} -> getTexture().{sampler,textureView}().
  - Updates AbstractWidget.extractRenderState(g,mx,my,pt) -> extractRenderState(g).
  - Bridges MenuTabBar$Builder.addTabs -> addTab loop and Mth.clamp(III)I helper.
  - Sets SkyRenderState.shouldRenderDarkDisc -> false and SkyRenderer.renderDarkDisc -> no-op.
  - Updates LevelRendererMixin.addSkyPass (reads this.levelRenderState.cameraRenderState).
  - Bumps META-INF/neoforge.mods.toml range to minecraft/neoforge [26.4,).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MARKER_ENTRY = "META-INF/oalgo-p3c-sky-aesthetics-26.4.marker"


def default_client_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "OalgoCraft" / "_client"


def find_jdk() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")):
        if root.is_dir():
            for bin_dir in sorted(root.glob("jdk-25*/bin"), reverse=True):
                jc = bin_dir / "javac.exe"
                jv = bin_dir / "java.exe"
                if jc.is_file() and jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK 25 javac/java not found")


def is_patched(jar: Path) -> bool:
    with zipfile.ZipFile(jar, "r") as zf:
        return MARKER_ENTRY in zf.namelist()


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch sky_aesthetics-neoforge-2.1.4.jar for MC 26.4.")
    ap.add_argument("input_jar", type=Path)
    ap.add_argument("output_jar", type=Path, nargs="?")
    ap.add_argument("--exoconfig-jar", type=Path, required=True, help="Path to ExoConfig-26.4-neoforge-0.3.6.jar")
    ap.add_argument("--client-root", type=Path, default=default_client_root())
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    src = args.input_jar.resolve()
    dst = (args.output_jar or args.input_jar).resolve()
    exo = args.exoconfig_jar.resolve()
    libs = args.client_root.resolve() / "libraries"
    if not src.is_file() or not exo.is_file():
        print("MISSING_INPUT_OR_EXOCONFIG", file=sys.stderr)
        return 2

    already = is_patched(src)
    if args.check:
        print("PATCHED" if already else "UNPATCHED")
        return 0 if already else 1

    if already and src == dst:
        print("ALREADY_PATCHED")
        return 0

    javac, java = find_jdk()
    sep = ";" if os.name == "nt" else ":"
    asm_jars = [str(j) for j in sorted((libs / "org" / "ow2" / "asm").rglob("*.jar"))]
    mc_jars = [str(j) for j in sorted((libs / "net" / "neoforged").rglob("*.jar"))]
    mojang_jars = [str(j) for j in sorted((libs / "com" / "mojang").rglob("*.jar"))]
    joml_jars = [str(j) for j in sorted((libs / "org" / "joml").rglob("*.jar"))]
    jspec_jars = [str(j) for j in sorted((libs / "org" / "jspecify").rglob("*.jar"))]
    compile_cp = sep.join(mc_jars + mojang_jars + joml_jars + jspec_jars + [str(exo), str(src)])
    asm_cp = sep.join(asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_sky_") as td:
        tdir = Path(td)
        compat_file = tdir / "compat_src" / "fr" / "tathan" / "sky_aesthetics" / "Compat264.java"
        compat_file.parent.mkdir(parents=True, exist_ok=True)
        compat_file.write_text(COMPAT_SRC, encoding="utf-8")
        compat_out = tdir / "compat_out"
        compat_out.mkdir()
        rc = subprocess.run([javac, "-cp", compile_cp, "-d", str(compat_out), str(compat_file)], capture_output=True, text=True)
        if rc.returncode != 0:
            raise RuntimeError(f"Compat264 javac failed:\n{rc.stderr}")

        patch_file = tdir / "PatchSkyAesthetics.java"
        patch_file.write_text(PATCH_SRC, encoding="utf-8")
        rc2 = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(patch_file)], capture_output=True, text=True)
        if rc2.returncode != 0:
            raise RuntimeError(f"PatchSkyAesthetics javac failed:\n{rc2.stderr}")

        raw_out = tdir / "out.jar"
        compat_class = compat_out / "fr" / "tathan" / "sky_aesthetics" / "Compat264.class"
        rc3 = subprocess.run([java, "-cp", f"{tdir}{sep}{asm_cp}", "PatchSkyAesthetics", str(src), str(raw_out), str(compat_class)], capture_output=True, text=True)
        if rc3.returncode != 0:
            raise RuntimeError(f"PatchSkyAesthetics run failed:\n{rc3.stdout}\n{rc3.stderr}")

        tmp = dst.with_suffix(dst.suffix + ".tmp")
        with zipfile.ZipFile(raw_out, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                if info.filename == MARKER_ENTRY:
                    continue
                zout.writestr(info, zin.read(info.filename))
            zout.writestr(MARKER_ENTRY, b"p3c-sky-aesthetics-26.4\n")
        shutil.move(str(tmp), str(dst))
        print(rc3.stdout.strip())
    return 0


COMPAT_SRC = r"""package fr.tathan.sky_aesthetics;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.renderpearl.api.commands.CommandEncoder;
import com.mojang.renderpearl.api.commands.RenderPass;
import com.mojang.renderpearl.api.pipeline.CompiledRenderPipeline;
import com.mojang.renderpearl.api.textures.GpuSampler;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.tabs.MenuTabBar;
import net.minecraft.client.gui.components.tabs.Tab;
import net.minecraft.client.renderer.RenderPassLayouts;
import net.minecraft.client.renderer.SkyRenderer;
import net.minecraft.client.renderer.pipeline.RenderPipelines;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.network.chat.Component;
import org.joml.Vector4fc;

import java.lang.reflect.Method;
import java.util.Optional;
import java.util.OptionalDouble;
import java.util.function.Supplier;

public final class Compat264 {
    private Compat264() {}

    public static RenderPipeline celestialPipeline() {
        return RenderPipelines.sky(new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.CELESTIAL));
    }

    public static RenderPipeline starsPipeline() {
        return RenderPipelines.sky(new RenderPipelines.SkyParameters(SkyRenderer.SkyElement.STARS));
    }

    public static RenderPipeline registerPipeline(RenderPipeline p) {
        return p;
    }

    public static CompiledRenderPipeline getCompiledPipeline(RenderPipeline p) {
        return RenderSystem.getCompiledPipeline(p, RenderPassLayouts.COLOR_DEPTH.subpass(0));
    }

    public static RenderPass createRenderPass(
            CommandEncoder enc,
            Supplier<String> label,
            GpuTextureView color,
            Optional<Vector4fc> clearColor,
            GpuTextureView depth,
            OptionalDouble clearDepth
    ) {
        return enc.createRenderPass(label, RenderPassLayouts.COLOR_DEPTH, color, clearColor, depth, clearDepth);
    }

    public static GpuSampler getAtlasSampler(TextureAtlas atlas) {
        return atlas.getTexture().sampler();
    }

    public static GpuTextureView getAtlasTextureView(TextureAtlas atlas) {
        return atlas.getTexture().textureView();
    }

    public static void extractWidgetRenderState(AbstractWidget w, GuiGraphicsExtractor g, int mx, int my, float pt) {
        w.extractRenderState(g);
    }

    public static MenuTabBar.Builder addTabs(MenuTabBar.Builder builder, Tab[] tabs) {
        if (tabs != null) {
            for (Tab t : tabs) {
                Component title = Component.empty();
                try {
                    Method m = t.getClass().getMethod("getTabTitle");
                    Object r = m.invoke(t);
                    if (r instanceof Component c) title = c;
                } catch (Throwable ignored) {}
                builder.addTab(title, t);
            }
        }
        return builder;
    }

    public static int clamp(int value, int min, int max) {
        return value < min ? min : Math.min(value, max);
    }
}"""

PATCH_SRC = r"""import org.objectweb.asm.*;
import org.objectweb.asm.commons.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.jar.*;

public class PatchSkyAesthetics {
    static final Map<String, String> CLASS_MAP = Map.of(
        "com/mojang/renderpearl/api/pipeline/RenderPipeline", "com/mojang/blaze3d/pipeline/RenderPipeline",
        "com/mojang/renderpearl/api/pipeline/RenderPipeline$Builder", "com/mojang/blaze3d/pipeline/RenderPipeline$Builder",
        "com/mojang/renderpearl/api/pipeline/RenderPipeline$Snippet", "com/mojang/blaze3d/pipeline/RenderPipeline$Snippet",
        "com/mojang/renderpearl/api/vertex/VertexFormat", "com/mojang/blaze3d/vertex/VertexFormat",
        "net/minecraft/client/renderer/RenderPipelines", "net/minecraft/client/renderer/pipeline/RenderPipelines"
    );

    public static void main(String[] args) throws Exception {
        Path inJar = Path.of(args[0]);
        Path outJar = Path.of(args[1]);
        Path compatCls = Path.of(args[2]);

        Remapper remapper = new SimpleRemapper(CLASS_MAP);
        Set<String> written = new HashSet<>();

        try (JarFile jf = new JarFile(inJar.toFile());
             JarOutputStream jos = new JarOutputStream(Files.newOutputStream(outJar))) {
            var en = jf.entries();
            while (en.hasMoreElements()) {
                JarEntry e = en.nextElement();
                String name = e.getName();
                if (!written.add(name)) continue;
                byte[] data;
                try (InputStream is = jf.getInputStream(e)) { data = is.readAllBytes(); }

                if (name.equals("META-INF/neoforge.mods.toml")) {
                    String s = new String(data, StandardCharsets.UTF_8);
                    s = s.replace("versionRange = \"[26.3,)\"", "versionRange = \"[26.4,)\"");
                    data = s.getBytes(StandardCharsets.UTF_8);
                } else if (name.endsWith(".class")) {
                    ClassReader cr = new ClassReader(data);
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
                        String self;
                        @Override public void visit(int v, int acc, String cname, String sig, String sup, String[] ifaces) {
                            self = cname;
                            super.visit(v, acc, cname, sig, sup, ifaces);
                        }
                        @Override public MethodVisitor visitMethod(int acc, String mname, String desc, String sig, String[] ex) {
                            boolean isLrMixin = "fr/tathan/sky_aesthetics/neoforge/mixin/client/LevelRendererMixin".equals(self)
                                && "renderCustomSkyboxes".equals(mname)
                                && desc.equals("(Lcom/mojang/blaze3d/framegraph/FrameGraphBuilder;Lnet/minecraft/client/renderer/state/level/CameraRenderState;Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
                            if (isLrMixin) {
                                String newDesc = "(Lcom/mojang/blaze3d/framegraph/FrameGraphBuilder;Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
                                MethodVisitor mv = super.visitMethod(acc, mname, newDesc, null, ex);
                                return new MethodVisitor(Opcodes.ASM9, mv) {
                                    @Override public void visitVarInsn(int op, int var) {
                                        if (op == Opcodes.ALOAD && var == 2) {
                                            // replace CameraRenderState param with this.levelRenderState.cameraRenderState
                                            super.visitVarInsn(Opcodes.ALOAD, 0);
                                            super.visitFieldInsn(Opcodes.GETFIELD,
                                                "fr/tathan/sky_aesthetics/neoforge/mixin/client/LevelRendererMixin",
                                                "levelRenderState",
                                                "Lnet/minecraft/client/renderer/state/level/LevelRenderState;");
                                            super.visitFieldInsn(Opcodes.GETFIELD,
                                                "net/minecraft/client/renderer/state/level/LevelRenderState",
                                                "cameraRenderState",
                                                "Lnet/minecraft/client/renderer/state/level/CameraRenderState;");
                                        } else if (var >= 3) {
                                            super.visitVarInsn(op, var - 1);
                                        } else {
                                            super.visitVarInsn(op, var);
                                        }
                                    }
                                    @Override public void visitLocalVariable(String l, String d, String s, Label start, Label end, int idx) {
                                        // drop stale LVT entries for shifted method
                                    }
                                };
                            }
                            MethodVisitor mv = super.visitMethod(acc, mname, desc, sig, ex);
                            return new MethodVisitor(Opcodes.ASM9, mv) {
                                @Override public void visitMethodInsn(int op, String owner, String mn, String md, boolean itf) {
                                    if (owner.equals("net/minecraft/client/renderer/pipeline/RenderPipelines") && mn.equals("register")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "registerPipeline",
                                            "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;)Lcom/mojang/blaze3d/pipeline/RenderPipeline;", false);
                                    } else if (owner.equals("com/mojang/blaze3d/systems/RenderSystem") && mn.equals("getCompiledPipeline")
                                        && md.equals("(Lcom/mojang/blaze3d/pipeline/RenderPipeline;)Lcom/mojang/renderpearl/api/pipeline/CompiledRenderPipeline;")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "getCompiledPipeline", md, false);
                                    } else if (owner.equals("com/mojang/renderpearl/api/commands/CommandEncoder") && mn.equals("createRenderPass")
                                        && md.equals("(Ljava/util/function/Supplier;Lcom/mojang/renderpearl/api/textures/GpuTextureView;Ljava/util/Optional;Lcom/mojang/renderpearl/api/textures/GpuTextureView;Ljava/util/OptionalDouble;)Lcom/mojang/renderpearl/api/commands/RenderPass;")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "createRenderPass",
                                            "(Lcom/mojang/renderpearl/api/commands/CommandEncoder;" + md.substring(1), false);
                                    } else if (owner.equals("net/minecraft/client/renderer/texture/TextureAtlas") && mn.equals("getSampler")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "getAtlasSampler",
                                            "(Lnet/minecraft/client/renderer/texture/TextureAtlas;)Lcom/mojang/renderpearl/api/textures/GpuSampler;", false);
                                    } else if (owner.equals("net/minecraft/client/renderer/texture/TextureAtlas") && mn.equals("getTextureView")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "getAtlasTextureView",
                                            "(Lnet/minecraft/client/renderer/texture/TextureAtlas;)Lcom/mojang/renderpearl/api/textures/GpuTextureView;", false);
                                    } else if (owner.equals("net/minecraft/client/gui/components/AbstractWidget") && mn.equals("extractRenderState")
                                        && md.equals("(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "extractWidgetRenderState",
                                            "(Lnet/minecraft/client/gui/components/AbstractWidget;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V", false);
                                    } else if (owner.equals("net/minecraft/client/gui/components/tabs/MenuTabBar$Builder") && mn.equals("addTabs")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "addTabs",
                                            "(Lnet/minecraft/client/gui/components/tabs/MenuTabBar$Builder;[Lnet/minecraft/client/gui/components/tabs/Tab;)Lnet/minecraft/client/gui/components/tabs/MenuTabBar$Builder;", false);
                                    } else if (owner.equals("net/minecraft/util/Mth") && mn.equals("clamp") && md.equals("(III)I")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "clamp", "(III)I", false);
                                    } else if (owner.equals("net/minecraft/client/renderer/SkyRenderer") && mn.equals("renderDarkDisc")) {
                                        super.visitInsn(Opcodes.POP);
                                        super.visitInsn(Opcodes.POP);
                                    } else {
                                        super.visitMethodInsn(op, owner, mn, md, itf);
                                    }
                                }
                                @Override public void visitFieldInsn(int op, String owner, String fn, String fd) {
                                    if (op == Opcodes.GETFIELD && owner.equals("net/minecraft/client/renderer/state/level/SkyRenderState") && fn.equals("shouldRenderDarkDisc")) {
                                        super.visitInsn(Opcodes.POP);
                                        super.visitInsn(Opcodes.ICONST_0);
                                    } else if (op == Opcodes.GETSTATIC && owner.equals("net/minecraft/client/renderer/pipeline/RenderPipelines") && fn.equals("CELESTIAL")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "celestialPipeline",
                                            "()Lcom/mojang/blaze3d/pipeline/RenderPipeline;", false);
                                    } else if (op == Opcodes.GETSTATIC && owner.equals("net/minecraft/client/renderer/pipeline/RenderPipelines") && fn.equals("STARS")) {
                                        super.visitMethodInsn(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/Compat264", "starsPipeline",
                                            "()Lcom/mojang/blaze3d/pipeline/RenderPipeline;", false);
                                    } else {
                                        super.visitFieldInsn(op, owner, fn, fd);
                                    }
                                }
                            };
                        }
                    };
                    cr.accept(new ClassRemapper(cv, remapper), 0);
                    data = cw.toByteArray();
                }

                JarEntry out = new JarEntry(name);
                jos.putNextEntry(out);
                jos.write(data);
                jos.closeEntry();
            }
            // add Compat264.class
            String cn = "fr/tathan/sky_aesthetics/Compat264.class";
            if (written.add(cn)) {
                jos.putNextEntry(new JarEntry(cn));
                jos.write(Files.readAllBytes(compatCls));
                jos.closeEntry();
            }
        }
        System.out.println("Wrote " + outJar + " (" + Files.size(outJar) + " bytes)");
    }
}"""

if __name__ == "__main__":
    raise SystemExit(main())
