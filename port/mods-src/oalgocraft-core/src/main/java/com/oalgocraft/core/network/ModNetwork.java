package com.oalgocraft.core.network;

import com.oalgocraft.core.crafting.CraftingConflictClientState;
import com.oalgocraft.core.crafting.CraftingConflictManager;
import com.oalgocraft.core.crafting.CraftingConflictPayload;
import com.oalgocraft.core.crafting.CycleCraftingRecipePayload;
import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.sync.ClientState;
import net.minecraft.server.level.ServerPlayer;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;

public final class ModNetwork {
    private ModNetwork() {
    }

    public static void register(RegisterPayloadHandlersEvent event) {
        var registrar = event.registrar("1");
        registrar.playToClient(AgeStatePayload.TYPE, AgeStatePayload.STREAM_CODEC,
                (payload, context) -> context.enqueueWork(() -> ClientState.setAge(payload.age())));
        registrar.playToClient(RulesSyncPayload.TYPE, RulesSyncPayload.STREAM_CODEC,
                (payload, context) -> context.enqueueWork(() -> RulesManager.setClientFromJson(payload.json())));
        registrar.playToClient(CraftingConflictPayload.TYPE, CraftingConflictPayload.STREAM_CODEC,
                (payload, context) -> context.enqueueWork(() -> CraftingConflictClientState.update(
                        payload.containerId(),
                        payload.selectedIndex(),
                        payload.totalCount(),
                        payload.recipeId(),
                        payload.outputLabel(),
                        payload.modName())));
        registrar.playToServer(CycleCraftingRecipePayload.TYPE, CycleCraftingRecipePayload.STREAM_CODEC,
                (payload, context) -> context.enqueueWork(() -> {
                    if (context.player() instanceof ServerPlayer serverPlayer) {
                        CraftingConflictManager.cycle(serverPlayer, payload.containerId(), payload.delta());
                    }
                }));
    }
}
