package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.mixin.AdAstraSuitTankAccessor;
import earth.terrarium.adastra.api.systems.PlanetData;
import earth.terrarium.adastra.client.config.AdAstraConfigClient;
import earth.terrarium.adastra.client.utils.ClientData;
import earth.terrarium.adastra.common.config.AdAstraConfig;
import earth.terrarium.adastra.common.entities.vehicles.Lander;
import earth.terrarium.adastra.common.items.armor.SpaceSuitItem;
import earth.terrarium.common_storage_lib.context.impl.ModifyOnlyContext;
import earth.terrarium.common_storage_lib.energy.EnergyApi;
import earth.terrarium.common_storage_lib.storage.base.ValueStorage;
import java.util.Locale;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;

/**
 * What Ad Astra shows on the screen: the oxygen of the suit, the energy of the jet suit, the height and countdown of a
 * rocket and the distance of a lander to the ground. The 26.4 port of the mod lost this screen, so players could not
 * see how much oxygen they had left.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class AdAstraHud {
    private static final Identifier OXYGEN_EMPTY = sprite("oxygen_tank_empty");
    private static final Identifier OXYGEN = sprite("oxygen_tank");
    private static final Identifier BATTERY_EMPTY = sprite("battery_empty");
    private static final Identifier BATTERY = sprite("battery");
    private static final Identifier ROCKET_BAR = sprite("rocket_bar");
    private static final Identifier ROCKET = sprite("rocket");

    private static final int RED = 0xFFE53253;
    private static final int EMPTY = 0xFFDC143C;

    private AdAstraHud() {}

    @SubscribeEvent
    public static void register(RegisterHudLayersEvent event) {
        if (!ModList.get().isLoaded("ad_astra")) return;
        event.registerAboveAll(Identifier.fromNamespaceAndPath(OalgoCraftClient.MOD_ID, "ad_astra"), AdAstraHud::render);
    }

    @SubscribeEvent
    public static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        lastEnergyChest = null;
        lastEnergyGameTime = Long.MIN_VALUE;
        hasCachedEnergy = false;
        lastLanderGameTime = Long.MIN_VALUE;
        lastLanderAirBelow = false;
        lastLaunchSeconds = Integer.MIN_VALUE;
        lastLanderDistance = Integer.MIN_VALUE;
        lastJumpKeyMsg = null;
        lastLanderHint = null;
        if (ModList.get() != null && ModList.get().isLoaded("ad_astra")) {
            FlagRenderer.releaseCachedTextures();
        }
    }

    private static void render(GuiGraphicsExtractor graphics) {
        Minecraft minecraft = Minecraft.getInstance();
        LocalPlayer player = minecraft.player;
        if (player == null || player.isSpectator() || minecraft.gui.hud.isHidden()
                || minecraft.getDebugOverlay().showDebugScreen()) return;

        if (player.getVehicle() instanceof RocketCountdown rocket) {
            rocket(graphics, minecraft.font, player.getVehicle().getY(), rocket.oalgocraft$launchTicks());
        } else if (player.getVehicle() instanceof Lander lander) {
            lander(graphics, minecraft, lander);
        }

        ItemStack chest = player.getItemBySlot(EquipmentSlot.CHEST);
        if (!SpaceSuitItem.hasFullSet(player) || !(chest.getItem() instanceof SpaceSuitItem suit)) return;
        oxygen(graphics, minecraft.font, SpaceSuitItem.getOxygenAmount(player), ((AdAstraSuitTankAccessor) suit).getTankSize());
        if (SpaceSuitItem.hasFullJetSuitSet(player)) {
            long gameTime = player.level().getGameTime();
            if (chest != lastEnergyChest || gameTime != lastEnergyGameTime) {
                lastEnergyChest = chest;
                lastEnergyGameTime = gameTime;
                ValueStorage energy = new ModifyOnlyContext(chest).find(EnergyApi.ITEM);
                if (energy != null) {
                    hasCachedEnergy = true;
                    cachedEnergyAmount = energy.getStoredAmount();
                    cachedEnergyCapacity = energy.getCapacity();
                } else {
                    hasCachedEnergy = false;
                }
            }
            if (hasCachedEnergy) {
                battery(graphics, minecraft.font, cachedEnergyAmount, cachedEnergyCapacity);
            }
        }
    }

    private static void oxygen(GuiGraphicsExtractor graphics, Font font, long amount, long capacity) {
        double ratio = ratio(amount, capacity);
        int height = (int) (ratio * 52);
        PlanetData here = ClientData.getLocalData();
        int color = here != null && here.oxygen() ? 0xFF55FF55 : ratio <= 0 ? EMPTY : 0xFFFFFFFF;

        int rawX = AdAstraConfigClient.oxygenBarX;
        int rawY = AdAstraConfigClient.oxygenBarY;
        float scale = AdAstraConfigClient.oxygenBarScale;
        if (isLegacyDefault(rawX, rawY, scale, 5, 25) || isLegacyDefault(rawX, rawY, scale, 110, 5)) {
            rawX = -6;
            rawY = 6;
            scale = 0.5F;
        }
        float scaledW = 62F * scale;
        float scaledH = 52F * scale;
        float x = rawX < 0 ? graphics.guiWidth() - scaledW + rawX : rawX;
        float y = rawY;

        graphics.pose().pushMatrix();
        graphics.pose().translate(x, y);
        graphics.pose().scale(scale);
        graphics.blitSprite(GuiPipeline.TEXTURED, OXYGEN_EMPTY, 0, 0, 62, 52);
        if (height > 0) {
            graphics.blitSprite(GuiPipeline.TEXTURED, OXYGEN, 62, 52, 0, 52 - height, 0, 52 - height, 62, height);
        }
        graphics.pose().popMatrix();
        graphics.centeredText(font, percent(ratio), Math.round(x + scaledW / 2F), Math.round(y + scaledH + 2F), color);
    }

    private static void battery(GuiGraphicsExtractor graphics, Font font, long amount, long capacity) {
        double ratio = ratio(amount, capacity);
        int width = (int) (ratio * 49);

        int rawX = AdAstraConfigClient.energyBarX;
        int rawY = AdAstraConfigClient.energyBarY;
        float scale = AdAstraConfigClient.energyBarScale;
        if (isLegacyDefault(rawX, rawY, scale, 11, 95) || isLegacyDefault(rawX, rawY, scale, 117, 75)) {
            rawX = -6;
            rawY = 48;
            scale = 0.5F;
        }
        float scaledW = 49F * scale;
        float scaledH = 27F * scale;
        float x = rawX < 0 ? graphics.guiWidth() - (62F * scale + scaledW) / 2F + rawX : rawX;
        float y = rawY;

        graphics.pose().pushMatrix();
        graphics.pose().translate(x, y);
        graphics.pose().scale(scale);
        graphics.blitSprite(GuiPipeline.TEXTURED, BATTERY_EMPTY, 0, 0, 49, 27);
        if (width > 0) graphics.blitSprite(GuiPipeline.TEXTURED, BATTERY, 49, 27, 0, 0, 0, 0, width, 27);
        graphics.pose().popMatrix();
        graphics.centeredText(font, percent(ratio), Math.round(x + scaledW / 2F), Math.round(y + scaledH + 2F),
                ratio <= 0 ? EMPTY : 0xFF55FFFF);
    }

    private static boolean isLegacyDefault(int x, int y, float scale, int legacyX, int legacyY) {
        return x == legacyX && y == legacyY && Math.abs(scale - 1.0F) < 0.01F;
    }

    private static void rocket(GuiGraphicsExtractor graphics, Font font, double height, int launchTicks) {
        int middle = graphics.guiHeight() / 2;
        if (launchTicks >= 0) {
            graphics.pose().pushMatrix();
            graphics.pose().translate(graphics.guiWidth() / 2F, middle);
            graphics.pose().scale(4);
            int seconds = Mth.ceil(launchTicks / 20F);
            if (seconds != lastLaunchSeconds) {
                lastLaunchSeconds = seconds;
                lastLaunchSecondsText = Integer.toString(seconds);
            }
            graphics.centeredText(font, lastLaunchSecondsText, 0, -10, RED);
            graphics.pose().popMatrix();
        }
        // The rocket climbs along the bar until it leaves the atmosphere.
        double climbed = Math.clamp((height - 100) / Math.max(1, AdAstraConfig.atmosphereLeave - 100), 0D, 1D);
        graphics.blitSprite(GuiPipeline.TEXTURED, ROCKET_BAR, 0, middle, 16, 128);
        graphics.blitSprite(GuiPipeline.TEXTURED, ROCKET, 3, middle + 113 - (int) (climbed * 111), 8, 11);
    }

    private static void lander(GuiGraphicsExtractor graphics, Minecraft minecraft, Lander lander) {
        long gameTime = lander.level().getGameTime();
        int bx = lander.getBlockX();
        int by = lander.getBlockY();
        int bz = lander.getBlockZ();
        if (gameTime != lastLanderGameTime || bx != lastLanderX || by != lastLanderY || bz != lastLanderZ) {
            lastLanderGameTime = gameTime;
            lastLanderX = bx;
            lastLanderY = by;
            lastLanderZ = bz;
            lastLanderAirBelow = lander.level().getBlockState(lander.getOnPos().below(2)).isAir();
            if (lastLanderAirBelow) {
                int ground = lander.level().getHeight(Heightmap.Types.WORLD_SURFACE, bx, bz);
                lastLanderDistanceCached = Math.max(0, by - ground);
            }
        }
        if (!lastLanderAirBelow) return;
        int distance = lastLanderDistanceCached;

        graphics.pose().pushMatrix();
        graphics.pose().translate(graphics.guiWidth() / 2F, graphics.guiHeight() / 2F);
        graphics.pose().scale(1.4F);
        // The hint to slow down appears when the lander falls fast.
        float alpha = Math.clamp(-0.4F - (float) lander.getDeltaMovement().y(), 0F, 1F);
        Component keyMsg = minecraft.options.keyJump.getTranslatedKeyMessage();
        if (keyMsg != lastJumpKeyMsg || lastLanderHint == null) {
            lastJumpKeyMsg = keyMsg;
            lastLanderHint = Component.translatable("message.ad_astra.lander.onboard",
                    keyMsg.getString().toUpperCase(Locale.ROOT));
        }
        graphics.centeredText(minecraft.font, lastLanderHint, 0, 60, ARGB.color(alpha, RED));
        int color = distance < 100 ? 0xFFFF5555 : distance < 300 ? 0xFFFFFF55 : 0xFF55FF55;
        if (distance != lastLanderDistance) {
            lastLanderDistance = distance;
            lastLanderDistanceText = Integer.toString(distance);
        }
        graphics.centeredText(minecraft.font, lastLanderDistanceText, 0, 30, color);
        graphics.pose().popMatrix();
    }

    static double ratio(long amount, long capacity) {
        return capacity <= 0 ? 0 : Math.clamp((double) amount / capacity, 0D, 1D);
    }

    private static final String[] PERCENT_CACHE = new String[1001];
    private static int lastLaunchSeconds = Integer.MIN_VALUE;
    private static String lastLaunchSecondsText = "0";
    private static Component lastJumpKeyMsg;
    private static Component lastLanderHint;
    private static int lastLanderDistance = Integer.MIN_VALUE;
    private static String lastLanderDistanceText = "0";
    private static ItemStack lastEnergyChest;
    private static long lastEnergyGameTime = Long.MIN_VALUE;
    private static boolean hasCachedEnergy;
    private static long cachedEnergyAmount;
    private static long cachedEnergyCapacity;
    private static long lastLanderGameTime = Long.MIN_VALUE;
    private static int lastLanderX = Integer.MIN_VALUE;
    private static int lastLanderY = Integer.MIN_VALUE;
    private static int lastLanderZ = Integer.MIN_VALUE;
    private static boolean lastLanderAirBelow;
    private static int lastLanderDistanceCached;

    static String percent(double ratio) {
        int tenths = Math.clamp((int) Math.round(ratio * 1000.0D), 0, 1000);
        String cached = PERCENT_CACHE[tenths];
        if (cached != null) {
            return cached;
        }
        int whole = tenths / 10;
        int frac = tenths % 10;
        String formatted = whole + "." + frac + "%";
        PERCENT_CACHE[tenths] = formatted;
        return formatted;
    }

    private static Identifier sprite(String name) {
        return Identifier.fromNamespaceAndPath("ad_astra", "overlay/" + name);
    }
}
