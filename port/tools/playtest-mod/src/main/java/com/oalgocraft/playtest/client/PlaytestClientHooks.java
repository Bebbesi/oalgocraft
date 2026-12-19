package com.oalgocraft.playtest.client;

import com.oalgocraft.playtest.PlaytestConfig;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.MenuScreens;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RenderFrameEvent;
import net.neoforged.neoforge.common.NeoForge;

/**
 * Client-only playtest hooks running batched creative-tab, MenuScreens, tooltip, and
 * frame-counting checks on the render thread without freezing the client.
 */
public final class PlaytestClientHooks {
    private static final TooltipFlag FLAG_NORMAL = new TooltipFlag.Default(false, false);
    private static final TooltipFlag FLAG_ADVANCED = new TooltipFlag.Default(true, false);

    private static List<Identifier> tooltipItems;
    private static int tooltipCursor;
    private static int pauseScreenTicks;

    private PlaytestClientHooks() {
    }

    public static void register() {
        NeoForge.EVENT_BUS.addListener(PlaytestClientHooks::onClientTick);
        NeoForge.EVENT_BUS.addListener(PlaytestClientHooks::onRenderFramePost);
    }

    private static void clearTooltipState() {
        tooltipItems = null;
        tooltipCursor = 0;
    }

    private static void handleClientThrowable(String phase, String id, String step, Throwable t) {
        if (PlaytestLogger.isFatalError(t)) {
            clearTooltipState();
            PlaytestState.clientTooltipPhaseRequested = false;
            PlaytestState.clientInitPhaseRequested = false;
            PlaytestLogger.get().recordFatalAndFlush(phase, id, step, t);
            PlaytestLogger.rethrowIfFatal(t);
        }
        PlaytestLogger.get().recordFailure(phase, id, step, t);
    }

    private static void onClientTick(ClientTickEvent.Post event) {
        if (!PlaytestState.active) {
            pauseScreenTicks = 0;
            clearTooltipState();
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc.level == null || mc.player == null) {
            pauseScreenTicks = 0;
            return;
        }
        PlaytestState.recordClientTick();

        if (PlaytestState.dismissInitialScreenRequested) {
            PlaytestState.dismissInitialScreenRequested = false;
            try {
                if (mc.gui.screen() != null) {
                    PlaytestLogger.get().progress(
                            "Dismissing initial modal screen: " + mc.gui.screen().getClass().getName(),
                            true
                    );
                    mc.gui.setScreen(null);
                }
            } catch (Throwable t) {
                handleClientThrowable("init", "initial_screen", "dismiss", t);
            }
        }

        if (PlaytestState.menuOpenExpected && !PlaytestState.menuScreenOpened) {
            if (mc.gui.screen() != null) {
                PlaytestState.menuScreenOpened = true;
            }
        }

        if (!PlaytestState.menuOpenExpected && PlaytestState.consumeClientCloseScreenRequest()) {
            try {
                if (mc.player.containerMenu != mc.player.inventoryMenu) {
                    mc.player.closeContainer();
                }
            } catch (Throwable t) {
                handleClientThrowable("blocks", PlaytestState.pendingMenuBlockId, "client_close_container", t);
            }
            try {
                if (mc.gui.screen() != null) {
                    mc.gui.setScreen(null);
                }
            } catch (Throwable t) {
                handleClientThrowable("blocks", PlaytestState.pendingMenuBlockId, "client_clear_screen", t);
            }
        }

        Screen currentScreen = mc.gui.screen();
        boolean hasPauseScreen = false;
        if (currentScreen != null) {
            try {
                hasPauseScreen = currentScreen.isPauseScreen();
            } catch (Throwable t) {
                String phase = PlaytestState.currentPhase.isEmpty() ? "init" : PlaytestState.currentPhase;
                handleClientThrowable(phase, PlaytestState.currentEntryId, "check_pause_screen", t);
            }
        }
        pauseScreenTicks = nextPauseScreenTicks(
                pauseScreenTicks,
                PlaytestState.active,
                PlaytestState.menuOpenExpected,
                hasPauseScreen
        );
        if (shouldDismissPauseScreen(pauseScreenTicks)) {
            pauseScreenTicks = 0;
            PlaytestState.consumeClientCloseScreenRequest();
            try {
                PlaytestLogger.get().progress(
                        "Dismissing unexpected pause screen: " + currentScreen.getClass().getName()
                                + " (entry=" + PlaytestState.currentEntryId + ")",
                        true
                );
                mc.gui.setScreen(null);
            } catch (Throwable t) {
                String phase = PlaytestState.currentPhase.isEmpty() ? "init" : PlaytestState.currentPhase;
                handleClientThrowable(phase, PlaytestState.currentEntryId, "dismiss_pause_screen", t);
            }
        }

        if (PlaytestState.clientInitPhaseRequested && !PlaytestState.clientInitPhaseDone) {
            PlaytestState.clientInitPhaseRequested = false;
            runClientInitPhase(mc);
            PlaytestState.clientInitPhaseDone = true;
        }

        if (PlaytestState.clientTooltipPhaseRequested && !PlaytestState.clientTooltipPhaseDone) {
            stepClientTooltips(mc);
        } else if (tooltipItems != null) {
            clearTooltipState();
        }

        if (PlaytestState.clientBeSyncRequested && !PlaytestState.clientBeSyncMatched) {
            try {
                checkClientBeSync(mc);
            } catch (Throwable t) {
                handleClientThrowable("blocks", PlaytestState.currentEntryId, "client_be_sync", t);
            }
        }
    }

    public static int nextPauseScreenTicks(
            int currentTicks,
            boolean active,
            boolean menuOpenExpected,
            boolean hasPauseScreen
    ) {
        if (!active || menuOpenExpected || !hasPauseScreen) {
            return 0;
        }
        return currentTicks + 1;
    }

    public static boolean shouldDismissPauseScreen(int consecutivePauseTicks) {
        return consecutivePauseTicks >= PlaytestConfig.PAUSE_SCREEN_DISMISS_TICKS;
    }

    private static void checkClientBeSync(Minecraft mc) {
        Map<BlockPos, BlockEntityType<?>> expected = PlaytestState.expectedClientBlockEntities;
        if (expected == null || expected.isEmpty()) {
            PlaytestState.clientBeSyncMismatch00 = 0;
            PlaytestState.clientBeSyncMismatch10 = 0;
            PlaytestState.clientBeSyncSampleMismatch = "";
            PlaytestState.clientBeSyncMismatchCount = 0;
            PlaytestState.clientBeSyncMatched = true;
            return;
        }
        Map<BlockPos, String> expectedBlocks = PlaytestState.expectedClientBlockIds;
        int mismatches = 0;
        int m00 = 0;
        int m10 = 0;
        String sample = null;
        for (Map.Entry<BlockPos, BlockEntityType<?>> entry : expected.entrySet()) {
            BlockPos pos = entry.getKey();
            BlockEntity clientBe = mc.level.getBlockEntity(pos);
            BlockEntityType<?> want = entry.getValue();
            boolean bad = want == null ? (clientBe != null) : (clientBe == null || clientBe.getType() != want);
            if (bad) {
                mismatches++;
                int cx = pos.getX() >> 4;
                if (cx == 0) {
                    m00++;
                } else if (cx == 1) {
                    m10++;
                }
                if (sample == null) {
                    BlockEntityType<?> got = clientBe != null ? clientBe.getType() : null;
                    String srvBlock = expectedBlocks != null ? expectedBlocks.getOrDefault(pos, "?") : "?";
                    String cliBlock = describeBlock(mc.level.getBlockState(pos).getBlock());
                    sample = "(" + pos.toShortString()
                            + ", srvBe=" + describeBeType(want)
                            + ", cliBe=" + describeBeType(got)
                            + ", srvBlock=" + srvBlock
                            + ", cliBlock=" + cliBlock + ")";
                }
            }
        }
        PlaytestState.clientBeSyncMismatch00 = m00;
        PlaytestState.clientBeSyncMismatch10 = m10;
        PlaytestState.clientBeSyncSampleMismatch = sample != null ? sample : "";
        PlaytestState.clientBeSyncMismatchCount = mismatches;
        if (mismatches == 0) {
            PlaytestState.clientBeSyncMatched = true;
        }
    }

    private static String describeBeType(BlockEntityType<?> type) {
        if (type == null) {
            return "null";
        }
        Identifier key = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(type);
        return key != null ? key.toString() : type.getClass().getSimpleName();
    }

    private static String describeBlock(Block block) {
        if (block == null) {
            return "null";
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        return key != null ? key.toString() : block.getClass().getSimpleName();
    }

    private static void onRenderFramePost(RenderFrameEvent.Post event) {
        if (!PlaytestState.active || !PlaytestState.menuOpenExpected) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc.gui.screen() != null) {
            PlaytestState.menuScreenOpened = true;
            PlaytestState.menuFramesRendered++;
        }
    }

    private static void runClientInitPhase(Minecraft mc) {
        PlaytestLogger log = PlaytestLogger.get();
        // 1. Rebuild creative mode tabs
        try {
            if (mc.player != null && mc.player.connection != null && mc.level != null) {
                CreativeModeTabs.tryRebuildTabContents(
                        mc.player.connection.enabledFeatures(),
                        true,
                        mc.level.registryAccess()
                );
                log.recordPass("creative_tabs");
                log.progress("creative_tabs rebuild OK (tabs=" + CreativeModeTabs.allTabs().size() + ")", true);
            }
        } catch (Throwable t) {
            handleClientThrowable("creative_tabs", "minecraft:creative_mode_tabs", "tryRebuildTabContents", t);
        }

        // 2. Audit MenuScreens.getConstructor for every registered MenuType
        List<Identifier> menuIds = new ArrayList<>(BuiltInRegistries.MENU.keySet());
        menuIds.sort(Comparator.comparing(Identifier::toString));
        int missing = 0;
        int skipped = 0;
        for (Identifier id : menuIds) {
            String keyStr = id.toString();
            try {
                MenuType<?> type = BuiltInRegistries.MENU.getValue(id);
                if (type == null) {
                    continue;
                }
                if (MenuScreens.getConstructor(type) == null) {
                    String skipReason = PlaytestConfig.menuScreenSkipReason(keyStr);
                    if (skipReason != null) {
                        skipped++;
                        log.recordSkip("creative_tabs");
                        log.progress("MenuScreens SKIP_EXPECTED " + keyStr + " (" + skipReason + ")", false);
                    } else {
                        missing++;
                        log.recordFailure("creative_tabs", keyStr, "missing_menu_screen", "MissingMenuScreen",
                                "MenuScreens.getConstructor returned null");
                    }
                } else {
                    log.recordPass("creative_tabs");
                }
            } catch (Throwable t) {
                handleClientThrowable("creative_tabs", keyStr, "get_menu_constructor", t);
            }
        }
        log.progress("MenuScreens audit done: total=" + menuIds.size() + " missing=" + missing + " skipped=" + skipped, true);
    }

    private static void stepClientTooltips(Minecraft mc) {
        PlaytestLogger log = PlaytestLogger.get();
        if (tooltipItems == null) {
            tooltipItems = new ArrayList<>(BuiltInRegistries.ITEM.keySet());
            tooltipItems.sort(Comparator.comparing(Identifier::toString));
            tooltipCursor = 0;
            log.progress("items(client_tooltips) start total=" + tooltipItems.size(), true);
        }
        Item.TooltipContext ctx = Item.TooltipContext.of(mc.level, mc.player);
        int end = Math.min(tooltipCursor + PlaytestConfig.ITEM_BATCH_PER_TICK, tooltipItems.size());
        for (int i = tooltipCursor; i < end; i++) {
            Identifier id = tooltipItems.get(i);
            String keyStr = id.toString();
            Item item = BuiltInRegistries.ITEM.getValue(id);
            if (item == null || item == Items.AIR) {
                continue;
            }
            ItemStack stack = new ItemStack(item);
            if (stack.isEmpty()) {
                continue;
            }
            try {
                stack.getTooltipLines(ctx, mc.player, FLAG_NORMAL);
                stack.getTooltipLines(ctx, mc.player, FLAG_ADVANCED);
                log.recordPass("items");
            } catch (Throwable t) {
                handleClientThrowable("items", keyStr, "client_tooltip", t);
            }
        }
        tooltipCursor = end;
        if (tooltipCursor % 2500 == 0 || tooltipCursor == tooltipItems.size()) {
            log.progress("items(client_tooltips) " + tooltipCursor + "/" + tooltipItems.size(), true);
        }
        if (tooltipCursor >= tooltipItems.size()) {
            clearTooltipState();
            PlaytestState.clientTooltipPhaseRequested = false;
            PlaytestState.clientTooltipPhaseDone = true;
        }
    }
}
