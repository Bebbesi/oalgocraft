package com.oalgocraft.playtest.mixin.guard;

import net.minecraft.world.inventory.MenuType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Playtest-only accessor used to detect NeoForge {@code ExtendedMenuSupplier} menu types without
 * reflection when falling back to writing {@code BlockPos} client-side menu data.
 */
@Mixin(MenuType.class)
public interface MenuTypeAccessor {
    @Accessor("constructor")
    MenuType.MenuSupplier<?> oalgo$getConstructor();
}
