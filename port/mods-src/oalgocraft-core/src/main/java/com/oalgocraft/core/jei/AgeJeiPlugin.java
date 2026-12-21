package com.oalgocraft.core.jei;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.ItemAges;
import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.sync.ClientState;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.JeiPlugin;
import mezz.jei.api.constants.VanillaTypes;
import mezz.jei.api.runtime.IJeiRuntime;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;

import java.util.concurrent.atomic.AtomicBoolean;

/** Hides future-Age items from JEI and restores them as the server advances the player's Age. */
@JeiPlugin
public final class AgeJeiPlugin implements IModPlugin {
    private static final Identifier UID = Identifier.fromNamespaceAndPath(OalgoCraft.MOD_ID, "age_lock");
    private static final AtomicBoolean LISTENER_REGISTERED = new AtomicBoolean(false);
    private static final AgeJeiVisibility<Object, ItemStack> VISIBILITY =
            new AgeJeiVisibility<>(ItemAges::visibilityKey, ItemStack::isEmpty);
    private static volatile IJeiRuntime runtime;

    @Override
    public Identifier getPluginUid() {
        return UID;
    }

    @Override
    public void onRuntimeAvailable(IJeiRuntime jeiRuntime) {
        runtime = jeiRuntime;
        VISIBILITY.clear();
        if (LISTENER_REGISTERED.compareAndSet(false, true)) {
            ClientState.addListener(AgeJeiPlugin::refreshVisibility);
        }
        // Apply synchronously when already on the render thread so no AgeSyncPacket or game-mode
        // flip can slip between JEI's initial index build (where locked stacks were indexed as "???")
        // and the initial hide pass that caches them for later restore + search re-indexing.
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && mc.isSameThread()) {
            applyVisibility();
        } else {
            refreshVisibility();
        }
    }

    @Override
    public void onRuntimeUnavailable() {
        runtime = null;
        VISIBILITY.clear();
    }

    public static void refreshVisibility() {
        Minecraft mc = Minecraft.getInstance();
        if (!isSessionActive(mc, runtime != null)) return;
        mc.execute(AgeJeiPlugin::applyVisibility);
    }

    private static boolean isSessionActive(Minecraft mc, boolean hasRuntime) {
        if (mc == null) return false;
        ClientPacketListener connection = mc.getConnection();
        return AgeJeiVisibility.canRefresh(
                hasRuntime,
                mc.player != null,
                mc.level != null,
                connection != null && connection.getConnection().isConnected()
        );
    }

    private static void applyVisibility() {
        IJeiRuntime currentRuntime = runtime;
        Minecraft mc = Minecraft.getInstance();
        if (!isSessionActive(mc, currentRuntime != null)) return;

        Player player = mc.player;
        var manager = currentRuntime.getIngredientManager();
        boolean checkInitialPoison = player.isCreative() || ClientState.age() > 1;
        ItemAges clientAges = checkInitialPoison ? RulesManager.forSide(true) : null;
        VISIBILITY.refresh(
                true,
                true,
                manager::getAllItemStacks,
                stack -> AgeLock.isLocked(player, stack),
                clientAges == null ? null : stack -> clientAges.age(stack) > 1,
                stacks -> manager.addIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks),
                stacks -> manager.refreshIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks),
                stacks -> manager.removeIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks)
        );
    }
}
