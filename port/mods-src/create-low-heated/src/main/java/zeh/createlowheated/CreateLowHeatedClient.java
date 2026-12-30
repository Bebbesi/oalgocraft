package zeh.createlowheated;

import com.simibubi.create.foundation.item.ItemDescription;
import com.simibubi.create.foundation.item.TooltipModifier;
import net.createmod.catnip.api.client.lang.FontHelper;
import net.minecraft.world.item.Item;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.event.lifecycle.FMLClientSetupEvent;

/** Gives the burner the "Hold Shift" tooltip that Create's own blocks have. */
@Mod(value = CreateLowHeated.MOD_ID, dist = Dist.CLIENT)
public final class CreateLowHeatedClient {
    public CreateLowHeatedClient(IEventBus modBus) {
        modBus.addListener(CreateLowHeatedClient::onClientSetup);
    }

    private static void onClientSetup(FMLClientSetupEvent event) {
        event.enqueueWork(() -> {
            Item burner = CreateLowHeated.BASIC_BURNER_ITEM.get();
            TooltipModifier.REGISTRY.register(burner,
                    new ItemDescription.Modifier(burner, FontHelper.Palette.STANDARD_CREATE));
        });
    }
}
