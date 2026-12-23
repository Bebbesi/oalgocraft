package com.oalgocraft.core.mixin;

import com.oalgocraft.core.net.ChunkSendCache;
import java.util.BitSet;
import net.minecraft.network.protocol.game.ClientboundLevelChunkWithLightPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.network.PlayerChunkSender;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.lighting.LevelLightEngine;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Reuses cached immutable {@link ClientboundLevelChunkWithLightPacket} instances when multiple
 * players (or re-entering players) receive an unchanged chunk, while preserving NeoForge's
 * {@code AuxLightManager.sendLightDataTo}, {@code debugSynchronizers}, and
 * {@code ChunkWatchEvent.Sent} dispatch.
 */
@Mixin(PlayerChunkSender.class)
public abstract class ChunkSendCacheMixin {
    @Redirect(
            method = "sendChunk(Lnet/minecraft/server/network/ServerGamePacketListenerImpl;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/chunk/LevelChunk;)V",
            at = @At(
                    value = "NEW",
                    target = "(Lnet/minecraft/world/level/chunk/LevelChunk;Lnet/minecraft/world/level/lighting/LevelLightEngine;Ljava/util/BitSet;Ljava/util/BitSet;)Lnet/minecraft/network/protocol/game/ClientboundLevelChunkWithLightPacket;"
            )
    )
    private static ClientboundLevelChunkWithLightPacket oalgo$getOrBuildChunkPacket(
            LevelChunk chunk,
            LevelLightEngine lightEngine,
            BitSet skyMask,
            BitSet blockMask,
            ServerGamePacketListenerImpl listener,
            ServerLevel level,
            LevelChunk outerChunk) {
        if (skyMask != null || blockMask != null) {
            return new ClientboundLevelChunkWithLightPacket(chunk, lightEngine, skyMask, blockMask);
        }
        return ChunkSendCache.getOrBuild(level, chunk, lightEngine);
    }
}
