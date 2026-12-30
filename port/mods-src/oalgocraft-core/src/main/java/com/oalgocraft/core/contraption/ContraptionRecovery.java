package com.oalgocraft.core.contraption;

import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.core.OalgoCraft;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.server.level.ServerLevel;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.LevelTickEvent;

/**
 * {@code /unstuck}, for every player: puts a stuck or lost Create Aeronautics contraption back where it last stood
 * still. Sable classes are only used in {@link SableContraptions}, which is not loaded without Sable.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class ContraptionRecovery {
    public static final String COMMAND = "unstuck";
    static final int SAMPLE_TICKS = 20;

    private ContraptionRecovery() {}

    public static boolean isAvailable() {
        return ModList.get().isLoaded("sable");
    }

    @SubscribeEvent
    public static void onRegisterCommands(RegisterCommandsEvent event) {
        if (isAvailable()) {
            event.getDispatcher().register(Commands.literal(COMMAND).executes(ctx -> recover(ctx.getSource())));
        }
    }

    private static int recover(CommandSourceStack source) throws CommandSyntaxException {
        return SableContraptions.recover(source.getPlayerOrException()) ? 1 : 0;
    }

    @SubscribeEvent
    public static void onLevelTick(LevelTickEvent.Post event) {
        if (event.getLevel() instanceof ServerLevel level && level.getGameTime() % SAMPLE_TICKS == 0
                && isAvailable()) {
            SableContraptions.sample(level);
        }
    }

    @SubscribeEvent
    public static void onPlayerLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() != null && isAvailable()) {
            SableContraptions.onPlayerLogout(event.getEntity().getUUID());
        }
    }

    @SubscribeEvent
    public static void onLevelUnload(LevelEvent.Unload event) {
        if (event.getLevel() instanceof ServerLevel level && isAvailable()) {
            SableContraptions.onLevelUnload(level);
        }
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        if (isAvailable()) {
            SableContraptions.clear();
        }
    }
}
