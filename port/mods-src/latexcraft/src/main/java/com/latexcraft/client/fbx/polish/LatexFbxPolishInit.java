package com.latexcraft.client.fbx.polish;

import com.latexcraft.LatexCraft;
import com.latexcraft.config.LatexClientConfig;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.neoforge.common.NeoForge;
import org.jetbrains.annotations.Nullable;

/**
 * Single client-only initializer wiring LatexCraft's Wave-2 FBX material polish, separate client
 * config ({@code latexcraft-fbx-client.toml}), Iris/Oculus shadow-pass safety guard, and live
 * {@code /latexcraft fbx ...} tuning commands.
 *
 * <p>Call {@link #initClient(IEventBus, ModContainer)} from client-only setup ({@code Dist.CLIENT}).
 * Safe whether or not {@code fbxskins} or {@code Iris}/{@code Oculus} is installed.
 */
public final class LatexFbxPolishInit {
    private static volatile boolean initialized;

    private LatexFbxPolishInit() {}

    /**
     * Registers {@link LatexClientConfig} under its own {@code latexcraft-fbx-client.toml} filename
     * (idempotently), installs {@link FbxPolishHooks} onto {@code FbxWearableLayer}, attaches the
     * per-frame Iris state refresh listener, and registers {@link FbxTuningCommand}.
     */
    public static synchronized void initClient(IEventBus modEventBus, @Nullable ModContainer modContainer) {
        if (modContainer != null) {
            LatexClientConfig.register(modContainer);
        }
        if (initialized) {
            return;
        }
        initialized = true;

        if (modEventBus != null) {
            modEventBus.addListener(LatexClientConfig::onConfigEvent);
        }

        FbxPolishHooks.install();
        NeoForge.EVENT_BUS.addListener(FbxTuningCommand::onRegisterClientCommands);
        NeoForge.EVENT_BUS.addListener(FbxPolishHooks::onRenderFramePre);

        LatexCraft.LOGGER.info(
                "LatexCraft FBX polish initialized (config={}, irisDetected={})",
                LatexClientConfig.CONFIG_FILE_NAME,
                FbxMaterialPolisher.isIrisOrOculusPresent()
        );
    }

    /** Convenience overload when {@link LatexClientConfig#register(ModContainer)} is called separately. */
    public static void initClient(IEventBus modEventBus) {
        initClient(modEventBus, null);
    }
}
