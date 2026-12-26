package com.oalgocraft.core.crafting;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.Identifier;

/** S2C snapshot of crafting recipe conflicts for a specific open container. */
public record CraftingConflictPayload(
        int containerId,
        int selectedIndex,
        int totalCount,
        String recipeId,
        String outputLabel,
        String modName
) implements CustomPacketPayload {
    public static final int MAX_STRING_CHARS = 256;
    public static final Type<CraftingConflictPayload> TYPE =
            new Type<>(Identifier.fromNamespaceAndPath(OalgoCraft.MOD_ID, "crafting_conflict"));
    public static final StreamCodec<RegistryFriendlyByteBuf, CraftingConflictPayload> STREAM_CODEC =
            StreamCodec.composite(
                    ByteBufCodecs.VAR_INT, CraftingConflictPayload::containerId,
                    ByteBufCodecs.VAR_INT, CraftingConflictPayload::selectedIndex,
                    ByteBufCodecs.VAR_INT, CraftingConflictPayload::totalCount,
                    ByteBufCodecs.stringUtf8(MAX_STRING_CHARS), CraftingConflictPayload::recipeId,
                    ByteBufCodecs.stringUtf8(MAX_STRING_CHARS), CraftingConflictPayload::outputLabel,
                    ByteBufCodecs.stringUtf8(MAX_STRING_CHARS), CraftingConflictPayload::modName,
                    CraftingConflictPayload::new);

    public CraftingConflictPayload {
        recipeId = clamp(recipeId);
        outputLabel = clamp(outputLabel);
        modName = clamp(modName);
    }

    public static CraftingConflictPayload empty(int containerId) {
        return new CraftingConflictPayload(containerId, 0, 0, "", "", "");
    }

    private static String clamp(String value) {
        if (value == null) {
            return "";
        }
        return value.length() > MAX_STRING_CHARS ? value.substring(0, MAX_STRING_CHARS) : value;
    }

    @Override
    public Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
