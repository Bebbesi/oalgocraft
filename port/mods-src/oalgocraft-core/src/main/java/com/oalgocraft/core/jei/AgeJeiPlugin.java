package com.oalgocraft.core.jei;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.rules.AgeRules;
import com.oalgocraft.core.rules.ItemAges;
import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.sync.ClientState;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.JeiPlugin;
import mezz.jei.api.constants.VanillaTypes;
import mezz.jei.api.runtime.IJeiRuntime;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;

import java.util.concurrent.atomic.AtomicBoolean;

/** Hides future-Age items from JEI in a single bulk pass and restores them as the server advances the player's Age. */
@JeiPlugin
public final class AgeJeiPlugin implements IModPlugin {
    private static final Identifier UID = Identifier.fromNamespaceAndPath(OalgoCraft.MOD_ID, "age_lock");
    private static final AtomicBoolean LISTENER_REGISTERED = new AtomicBoolean(false);
    private static final AtomicBoolean REFRESH_QUEUED = new AtomicBoolean(false);
    private static final AgeJeiVisibility<Object, ItemStack> VISIBILITY =
            new AgeJeiVisibility<>(ItemAges::visibilityKey, ItemStack::isEmpty);
    private static volatile IJeiRuntime runtime;
    private static int lastLoggedHiddenStacks = -1;
    private static int lastAppliedAge = Integer.MIN_VALUE;
    private static boolean lastAppliedCreative;
    private static ItemAges lastAppliedRules;

    @Override
    public Identifier getPluginUid() {
        return UID;
    }

    @Override
    public void onRuntimeAvailable(IJeiRuntime jeiRuntime) {
        runtime = jeiRuntime;
        VISIBILITY.clear();
        resetAppliedState();
        if (LISTENER_REGISTERED.compareAndSet(false, true)) {
            ClientState.addListener(AgeJeiPlugin::refreshVisibility);
        }
        // Defer via mc.schedule (NOT mc.execute, which runs synchronously on the Render thread
        // inside JeiStarter's Sending Runtime) so all other JEI plugins (AE2 facade hiding,
        // KubeJS jei_cleanup, Tinkers, Sophisticated, AlmostUnified) finish their
        // onRuntimeAvailable removals before AgeJeiPlugin snapshots manager.getAllItemStacks().
        // The initialSyncDone guard in AgeJeiVisibility refreshes any unlocked Age > 1 stacks on
        // that first pass if an AgeSyncPacket or Creative-mode flag arrived before JEI finished.
        refreshVisibility();
    }

    @Override
    public void onRuntimeUnavailable() {
        runtime = null;
        VISIBILITY.clear();
        resetAppliedState();
    }

    private static void resetAppliedState() {
        lastLoggedHiddenStacks = -1;
        lastAppliedAge = Integer.MIN_VALUE;
        lastAppliedCreative = false;
        lastAppliedRules = null;
    }

    public static void refreshVisibility() {
        Minecraft mc = Minecraft.getInstance();
        if (!isSessionActive(mc, runtime != null)) return;
        if (REFRESH_QUEUED.compareAndSet(false, true)) {
            mc.schedule(() -> {
                REFRESH_QUEUED.set(false);
                applyVisibility();
            });
        }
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
        boolean creative = player.isCreative();
        ClientState.observeCreative(creative);
        int currentAge = ClientState.age();
        ItemAges clientAges = RulesManager.forSide(true);
        boolean hoverNameWasMasked = ClientState.consumeHoverNameMasked();
        boolean checkInitialPoison = hoverNameWasMasked && (creative || currentAge > 1);

        // Skip redundant 69k-stack snapshots when effective Age/Creative/Rules state has not changed.
        if (VISIBILITY.isInitialSyncDone()
                && !checkInitialPoison
                && lastAppliedAge == currentAge
                && lastAppliedCreative == creative
                && lastAppliedRules == clientAges) {
            return;
        }

        AgeRules rules = clientAges.rules();
        boolean allUnlocked = (creative && rules.exemptCreative()) || currentAge >= rules.maxAge();

        // Fast-path when player is fully unlocked, nothing is hidden, and no initial hover-name poison needs refresh.
        if (allUnlocked && VISIBILITY.hiddenItemCount() == 0 && !checkInitialPoison) {
            VISIBILITY.refresh(
                    true,
                    true,
                    java.util.List::of,
                    stack -> false,
                    null,
                    stacks -> {},
                    null,
                    stacks -> {}
            );
            lastAppliedAge = currentAge;
            lastAppliedCreative = creative;
            lastAppliedRules = clientAges;
            return;
        }

        var manager = currentRuntime.getIngredientManager();
        java.util.function.Predicate<ItemStack> lockedPredicate = allUnlocked
                ? stack -> false
                : stack -> clientAges.age(stack) > currentAge;
        int visibleAfter = VISIBILITY.refresh(
                true,
                true,
                manager::getAllItemStacks,
                lockedPredicate,
                checkInitialPoison ? stack -> clientAges.age(stack) > 1 : null,
                stacks -> manager.addIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks),
                stacks -> manager.refreshIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks),
                stacks -> manager.removeIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks)
        );
        lastAppliedAge = currentAge;
        lastAppliedCreative = creative;
        lastAppliedRules = clientAges;
        int hiddenNow = VISIBILITY.hiddenStackCount();
        if (hiddenNow != lastLoggedHiddenStacks) {
            lastLoggedHiddenStacks = hiddenNow;
            OalgoCraft.LOG.info(
                    "[oalgocraft] JEI visibility synced: visibleStacks={}, ageHiddenStacks={}, registryItems={}, creative={}, age={}",
                    visibleAfter,
                    hiddenNow,
                    BuiltInRegistries.ITEM.size(),
                    creative,
                    currentAge
            );
        }
    }
}
