package tschipp.carryon.client.render;

import net.minecraft.world.entity.player.Player;
import tschipp.carryon.common.carry.CarryOnData;

public interface ICarryOnRenderState {
    CarryOnData getCarryOnData();

    float getRenderWidth();

    Player getPlayer();
}
