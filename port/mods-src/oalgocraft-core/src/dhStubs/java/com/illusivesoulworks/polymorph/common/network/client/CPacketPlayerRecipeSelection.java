package com.illusivesoulworks.polymorph.common.network.client;

import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerPlayer;

/** Compile-only stub for optional Polymorph runtime integration. */
public record CPacketPlayerRecipeSelection(Identifier recipe) {
    public static void handle(CPacketPlayerRecipeSelection packet, ServerPlayer player) {
        throw new AssertionError("stub");
    }
}
