package com.oalgocraft.client.mixin;

import java.util.Queue;
import net.minecraft.network.PacketProcessor;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes the client {@link PacketProcessor}'s pending packet queue so disconnect teardown can
 * drain stale tasks belonging to the closed connection.
 */
@Mixin(PacketProcessor.class)
public interface PacketProcessorAccessor {
    @Accessor("packetsToBeHandled")
    Queue<?> oalgocraft$getPacketsToBeHandled();
}
