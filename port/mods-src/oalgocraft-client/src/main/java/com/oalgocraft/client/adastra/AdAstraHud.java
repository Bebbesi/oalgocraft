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
            ValueStorage energy = new ModifyOnlyContext(chest).find(EnergyApi.ITEM);
            if (energy != null) battery(graphics, minecraft.font, energy.getStoredAmount(), energy.getCapacity());
        }
    }

    private static void oxygen(GuiGraphicsExtractor graphics, Font font, long amount, long capacity) {
        double ratio = ratio(amount, capacity);
        int height = (int) (ratio * 52);
        PlanetData here = ClientData.getLocalData();
        int color = here != null && here.oxygen() ? 0xFF55FF55 : ratio <= 0 ? EMPTY : 0xFFFFFFFF;

        graphics.pose().pushMatrix();
        graphics.pose().scale(AdAstraConfigClient.oxygenBarScale);
        int x = AdAstraConfigClient.oxygenBarX;
        int y = AdAstraConfigClient.oxygenBarY;
        graphics.blitSprite(GuiPipeline.TEXTURED, OXYGEN_EMPTY, x, y, 62, 52);
        if (height > 0) {
            graphics.blitSprite(GuiPipeline.TEXTURED, OXYGEN, 62, 52, 0, 52 - height, x, y + 52 - height, 62, height);
        }
        graphics.centeredText(font, percent(ratio), x + 31, y + 55, color);
        graphics.pose().popMatrix();
    }

    private static void battery(GuiGraphicsExtractor graphics, Font font, long amount, long capacity) {
        double ratio = ratio(amount, capacity);
        int width = (int) (ratio * 49);

        graphics.pose().pushMatrix();
        graphics.pose().scale(AdAstraConfigClient.energyBarScale);
        int x = AdAstraConfigClient.energyBarX;
        int y = AdAstraConfigClient.energyBarY;
        graphics.blitSprite(GuiPipeline.TEXTURED, BATTERY_EMPTY, x, y, 49, 27);
        if (width > 0) graphics.blitSprite(GuiPipeline.TEXTURED, BATTERY, 49, 27, 0, 0, x, y, width, 27);
        graphics.centeredText(font, percent(ratio), x + 24, y + 30, ratio <= 0 ? EMPTY : 0xFF55FFFF);
        graphics.pose().popMatrix();
    }

    private static void rocket(GuiGraphicsExtractor graphics, Font font, double height, int launchTicks) {
        int middle = graphics.guiHeight() / 2;
        if (launchTicks >= 0) {
            graphics.pose().pushMatrix();
            graphics.pose().translate(graphics.guiWidth() / 2F, middle);
            graphics.pose().scale(4);
            graphics.centeredText(font, String.valueOf(Mth.ceil(launchTicks / 20F)), 0, -10, RED);
            graphics.pose().popMatrix();
        }
        // The rocket climbs along the bar until it leaves the atmosphere.
        double climbed = Math.clamp((height - 100) / Math.max(1, AdAstraConfig.atmosphereLeave - 100), 0D, 1D);
        graphics.blitSprite(GuiPipeline.TEXTURED, ROCKET_BAR, 0, middle, 16, 128);
        graphics.blitSprite(GuiPipeline.TEXTURED, ROCKET, 3, middle + 113 - (int) (climbed * 111), 8, 11);
    }

    private static void lander(GuiGraphicsExtractor graphics, Minecraft minecraft, Lander lander) {
        if (!lander.level().getBlockState(lander.getOnPos().below(2)).isAir()) return;
        int ground = lander.level().getHeight(Heightmap.Types.WORLD_SURFACE, lander.getBlockX(), lander.getBlockZ());
        int distance = Math.max(0, lander.getBlockY() - ground);

        graphics.pose().pushMatrix();
        graphics.pose().translate(graphics.guiWidth() / 2F, graphics.guiHeight() / 2F);
        graphics.pose().scale(1.4F);
        // The hint to slow down appears when the lander falls fast.
        float alpha = Math.clamp(-0.4F - (float) lander.getDeltaMovement().y(), 0F, 1F);
        Component hint = Component.translatable("message.ad_astra.lander.onboard",
                minecraft.options.keyJump.getTranslatedKeyMessage().getString().toUpperCase(Locale.ROOT));
        graphics.centeredText(minecraft.font, hint, 0, 60, ARGB.color(alpha, RED));
        int color = distance < 100 ? 0xFFFF5555 : distance < 300 ? 0xFFFFFF55 : 0xFF55FF55;
        graphics.centeredText(minecraft.font, String.valueOf(distance), 0, 30, color);
        graphics.pose().popMatrix();
    }

    static double ratio(long amount, long capacity) {
        return capacity <= 0 ? 0 : Math.clamp((double) amount / capacity, 0D, 1D);
    }

    private static String percent(double ratio) {
        return String.format(Locale.ROOT, "%.1f%%", ratio * 100);
    }

    private static Identifier sprite(String name) {
        return Identifier.fromNamespaceAndPath("ad_astra", "overlay/" + name);
    }
}
