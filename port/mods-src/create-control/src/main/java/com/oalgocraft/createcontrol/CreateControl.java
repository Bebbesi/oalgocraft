package com.oalgocraft.createcontrol;

import com.mojang.logging.LogUtils;
import com.mojang.serialization.Codec;
import com.oalgocraft.createcontrol.net.ControlNetwork;
import com.oalgocraft.createcontrol.server.ControlServer;
import com.oalgocraft.createcontrol.server.MachineOwners;
import com.oalgocraft.createcontrol.server.VoidRescue;
import java.util.function.Supplier;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.config.ModConfig;
import net.neoforged.neoforge.attachment.AttachmentType;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredRegister;
import net.neoforged.neoforge.registries.NeoForgeRegistries;
import org.slf4j.Logger;

@Mod(CreateControl.MOD_ID)
public final class CreateControl {
    public static final String MOD_ID = "create_control";
    public static final Logger LOGGER = LogUtils.getLogger();

    private static final DeferredRegister<AttachmentType<?>> ATTACHMENTS =
            DeferredRegister.create(NeoForgeRegistries.Keys.ATTACHMENT_TYPES, MOD_ID);

    /** Name of the player who placed a machine. Saved with the block entity, so it also survives a contraption move. */
    public static final Supplier<AttachmentType<String>> OWNER = ATTACHMENTS.register("owner",
            () -> AttachmentType.builder(() -> "").serialize(Codec.STRING.fieldOf("name"), name -> !name.isEmpty()).build());

    public CreateControl(IEventBus modBus, ModContainer container) {
        ATTACHMENTS.register(modBus);
        modBus.addListener(ControlNetwork::register);
        container.registerConfig(ModConfig.Type.LOCAL, ControlConfig.SPEC);
        NeoForge.EVENT_BUS.register(ControlServer.class);
        NeoForge.EVENT_BUS.register(MachineOwners.class);
        NeoForge.EVENT_BUS.register(VoidRescue.class);
    }
}
