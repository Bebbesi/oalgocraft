package top.theillusivec4.curios.api.type.capability;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Predicate;
import net.minecraft.world.item.ItemStack;
import top.theillusivec4.curios.api.SlotResult;
import top.theillusivec4.curios.api.type.inventory.ICurioStacksHandler;

public interface ICuriosItemHandler {
    Map<String, ICurioStacksHandler> getCurios();

    Optional<SlotResult> findFirstCurio(Predicate<ItemStack> filter);

    Optional<SlotResult> findFirstCurio(Predicate<ItemStack> filter, String slotId);

    List<SlotResult> findCurios(Predicate<ItemStack> filter);

    List<SlotResult> findCurios(String... slotIds);
}
