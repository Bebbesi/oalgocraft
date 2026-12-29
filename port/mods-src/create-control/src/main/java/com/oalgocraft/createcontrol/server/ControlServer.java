package com.oalgocraft.createcontrol.server;

import com.oalgocraft.createcontrol.ControlConfig;
import com.oalgocraft.createcontrol.CreateControl;
import com.oalgocraft.createcontrol.model.MachineEntry;
import com.oalgocraft.createcontrol.model.MachineQuery;
import com.oalgocraft.createcontrol.net.ActionPayload;
import com.oalgocraft.createcontrol.net.MachinePagePayload;
import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import it.unimi.dsi.fastutil.objects.Reference2LongMap;
import it.unimi.dsi.fastutil.objects.Reference2LongOpenHashMap;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.EntityJoinLevelEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;
import net.neoforged.neoforge.network.PacketDistributor;

/** The command and the open screens. Everything here runs on the server thread, and does nothing while no screen is open. */
public final class ControlServer {
    private static final TickSampler SAMPLER = TickSampler.INSTANCE;
    private static final MachineScanner SCANNER = new MachineScanner(SAMPLER);
    /** Open screens by player name. */
    private static final Map<String, Viewer> VIEWERS = new HashMap<>();
    private static final Reference2LongMap<Entity> CONTRAPTION_STARTS = new Reference2LongOpenHashMap<>();

    private static List<MachineEntry> machines = List.of();
    private static float totalMicros;
    private static boolean rescan;
    private static boolean updateQueued;

    private ControlServer() {
    }

    private static final class Viewer {
        private MachineQuery query = MachineQuery.DEFAULT;
        private boolean open = true;
        private boolean refresh = true;
        private Component notice;
    }

    /** No permission check: everybody may look. Deleting is checked in {@link #act}. */
    @SubscribeEvent
    public static void registerCommand(RegisterCommandsEvent event) {
        event.getDispatcher().register(Commands.literal("control_create").executes(context -> open(context.getSource())));
    }

    private static int open(CommandSourceStack source) throws com.mojang.brigadier.exceptions.CommandSyntaxException {
        ServerPlayer player = source.getPlayerOrException();
        if (!player.connection.hasChannel(MachinePagePayload.TYPE)) {
            source.sendFailure(Component.literal("Create Control is not installed on your client. Update the modpack."));
            return 0;
        }
        if (VIEWERS.isEmpty()) {
            SAMPLER.start();
            rescan = true;
        }
        VIEWERS.put(name(player), new Viewer());
        return 1;
    }

    public static void query(ServerPlayer player, MachineQuery query) {
        Viewer viewer = VIEWERS.get(name(player));
        if (viewer != null) {
            // Answered after the tick, so a flood of packets costs one search per tick at most.
            viewer.query = query;
            viewer.refresh = true;
        }
    }

    public static void act(ServerPlayer player, ActionPayload payload) {
        if (payload.action() == ActionPayload.Action.CLOSE) {
            close(name(player));
            return;
        }
        // The client only hides the buttons. This is the check that counts.
        if (!ControlConfig.isAdmin(name(player))) {
            CreateControl.LOGGER.warn("{} is not an admin and tried to {} Create machines", name(player), payload.action());
            return;
        }
        Viewer viewer = VIEWERS.get(name(player));
        if (viewer == null) {
            return;
        }
        viewer.refresh = true;
        if (payload.action() == ActionPayload.Action.DELETE) {
            viewer.notice = delete(player, payload);
            rescan = true;
        } else if (!payload.ids().isEmpty()) {
            MachineTarget target = SCANNER.target(payload.ids().getFirst());
            if (target == null || !MachineActions.teleport(player, target)) {
                viewer.notice = Component.translatable("create_control.notice.gone").withStyle(ChatFormatting.RED);
            }
        }
    }

    private static Component delete(ServerPlayer admin, ActionPayload payload) {
        Map<Integer, MachineEntry> known = new HashMap<>();
        machines.forEach(machine -> known.put(machine.id(), machine));
        int deleted = 0;
        var ids = new LinkedHashSet<>(payload.ids());
        for (int id : ids) {
            MachineTarget target = SCANNER.target(id);
            if (target != null && MachineActions.delete(admin, target, payload.dropItems())) {
                deleted++;
                MachineEntry machine = known.get(id);
                CreateControl.LOGGER.info("{} deleted {} ({}) placed by {} at {} in {} (drops: {})", name(admin), machine.block(), machine.category(),
                        machine.owner().isEmpty() ? "unknown" : machine.owner(),
                        machine.pos().map(pos -> pos.toShortString()).orElse("?"), machine.dimension(), payload.dropItems());
            }
        }
        return deleted == ids.size()
                ? Component.translatable("create_control.notice.deleted", deleted).withStyle(ChatFormatting.GREEN)
                : Component.translatable("create_control.notice.deleted_some", deleted, ids.size()).withStyle(ChatFormatting.YELLOW);
    }

    @SubscribeEvent
    public static void onServerTick(ServerTickEvent.Post event) {
        if (VIEWERS.isEmpty()) {
            return;
        }
        if (SAMPLER.endTick()) {
            rescan = true;
        }
        if (!updateQueued) {
            updateQueued = true;
            // Not now: this event is still inside the tick, while the trains move on another thread (see MachineScanner).
            MinecraftServer server = event.getServer();
            server.schedule(server.wrapRunnable(() -> updateViewers(server)));
        }
    }

    private static void updateViewers(MinecraftServer server) {
        updateQueued = false;
        if (VIEWERS.isEmpty()) {
            return;
        }
        if (rescan) {
            rescan = false;
            machines = SCANNER.scan(server);
            totalMicros = (float) machines.stream().mapToDouble(MachineEntry::micros).sum();
            VIEWERS.values().forEach(viewer -> viewer.refresh = true);
        }
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            Viewer viewer = VIEWERS.get(name(player));
            if (viewer != null && viewer.refresh) {
                viewer.refresh = false;
                send(server, player, viewer);
            }
        }
    }

    private static void send(MinecraftServer server, ServerPlayer player, Viewer viewer) {
        String name = name(player);
        MachineQuery.Result result = viewer.query.apply(machines);
        List<MachineEntry> rows = result.rows().stream()
                .map(row -> ControlConfig.canSeePosition(name, row.owner()) ? row : row.withoutPosition()).toList();
        PacketDistributor.sendToPlayer(player, new MachinePagePayload(viewer.open, ControlConfig.isAdmin(name), !SAMPLER.hasData(), rows,
                result.offset(), result.count(), result.micros(), machines.size(), totalMicros,
                server.getAverageTickTimeNanos() / 1_000_000F, Optional.ofNullable(viewer.notice)));
        viewer.open = false;
        viewer.notice = null;
    }

    @SubscribeEvent
    public static void onEntityTickStart(EntityTickEvent.Pre event) {
        if (SAMPLER.isActive() && event.getEntity() instanceof AbstractContraptionEntity contraption) {
            long start = SAMPLER.begin();
            if (start != 0) {
                CONTRAPTION_STARTS.put(contraption, start);
            }
        }
    }

    @SubscribeEvent
    public static void onEntityTickEnd(EntityTickEvent.Post event) {
        if (SAMPLER.isActive() && event.getEntity() instanceof AbstractContraptionEntity contraption && !contraption.level().isClientSide()) {
            SAMPLER.end(contraption, CONTRAPTION_STARTS.removeLong(contraption));
        }
    }

    @SubscribeEvent
    public static void onEntityJoin(EntityJoinLevelEvent event) {
        if (!event.getLevel().isClientSide() && MachineActions.isSuppressed(event.getEntity())) {
            event.setCanceled(true);
        }
    }

    @SubscribeEvent
    public static void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        close(event.getEntity().getGameProfile().name());
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        VIEWERS.clear();
        updateQueued = false;
        stop();
    }

    private static void close(String playerName) {
        if (VIEWERS.remove(playerName) != null && VIEWERS.isEmpty()) {
            stop();
        }
    }

    private static void stop() {
        SAMPLER.stop();
        CONTRAPTION_STARTS.clear();
        machines = List.of();
        totalMicros = 0;
    }

    private static String name(ServerPlayer player) {
        return player.getGameProfile().name();
    }
}
