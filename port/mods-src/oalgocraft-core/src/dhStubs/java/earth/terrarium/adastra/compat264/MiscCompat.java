package earth.terrarium.adastra.compat264;

import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.item.trading.MerchantOffer;
import org.jspecify.annotations.Nullable;

/** Compile-only stub of a class in Ad Astra. */
public final class MiscCompat {
    private MiscCompat() {}

    public interface ItemListing {
        @Nullable MerchantOffer getOffer(Entity trader, RandomSource random);
    }
}
