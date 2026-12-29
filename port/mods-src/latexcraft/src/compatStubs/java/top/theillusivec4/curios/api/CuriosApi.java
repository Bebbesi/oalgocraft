package top.theillusivec4.curios.api;

import java.util.Optional;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.Item;
import top.theillusivec4.curios.api.type.capability.ICurioItem;
import top.theillusivec4.curios.api.type.capability.ICuriosItemHandler;

public final class CuriosApi {
    private CuriosApi() {
    }

    public static void registerCurio(Item item, ICurioItem curio) {
    }

    public static Optional<ICuriosItemHandler> getCuriosInventory(LivingEntity entity) {
        return Optional.empty();
    }

    public static ICuriosItemHandler getCuriosInventoryOrNull(LivingEntity entity) {
        return null;
    }
}
