package dev.oalgocraft.portcompat;

import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.repository.Pack;
import net.minecraft.server.packs.repository.PackSource;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.event.AddPackFindersEvent;

@Mod("oalgocraft_port_compat")
public class OalgoPortCompat {
    public static final String MODID = "oalgocraft_port_compat";

    public OalgoPortCompat(IEventBus modEventBus) {
        modEventBus.addListener(this::addPackFinders);
    }

    private void addPackFinders(AddPackFindersEvent event) {
        if (event.getPackType() == PackType.SERVER_DATA) {
            event.addPackFinders(
                    Identifier.fromNamespaceAndPath(MODID, "datapacks/compat_overrides"),
                    PackType.SERVER_DATA,
                    Component.literal("OalgoCraft Port Compat Overrides"),
                    PackSource.BUILT_IN,
                    true,
                    Pack.Position.TOP
            );
        }
    }
}
