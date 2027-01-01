package tschipp.carryon.client.render;

import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.entity.player.Player;

public final class CarriedObjectRender {
    public static boolean draw(
            Player player,
            PoseStack poseStack,
            int light,
            float partialTick,
            SubmitNodeCollector collector,
            boolean firstPerson) {
        return false;
    }
}
