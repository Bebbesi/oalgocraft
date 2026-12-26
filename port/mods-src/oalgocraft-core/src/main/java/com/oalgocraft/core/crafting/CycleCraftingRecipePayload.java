package com.oalgocraft.core.crafting;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;

/** C2S request asking the server to cycle the active crafting recipe for a container. */
public record CycleCraftingRecipePayload(int containerId, int delta) implements CustomPacketPayload {
    public static final Type<CycleCraftingRecipePayload> TYPE =
            new Type<>(Identifier.fromNamespaceAndPath(OalgoCraft.MOD_ID, "cycle_crafting_recipe"));
    public static final StreamCodec<RegistryFriendlyByteBuf, CycleCraftingRecipePayload> STREAM_CODEC =
            StreamCodec.composite(
                    ByteBufCodecs.VAR_INT, CycleCraftingRecipePayload::containerId,
                    ByteBufCodecs.VAR_INT, CycleCraftingRecipePayload::delta,
                    CycleCraftingRecipePayload::new);

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
