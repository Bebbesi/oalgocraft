package com.oalgocraft.core.mixin;

import earth.terrarium.adastra.compat264.MiscCompat;
import earth.terrarium.adastra.compat264.PotionBrewingCompat;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.item.trading.MerchantOffer;
import net.minecraft.world.item.trading.MerchantOffers;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** The 26.4 port of Ad Astra left this method empty. It adds some random trades of a list to a Lunarian. */
@Pseudo
@Mixin(targets = "earth.terrarium.adastra.compat264.Pass38CommonCompat", remap = false)
public abstract class AdAstraOffersMixin {
    @Inject(method = "addOffersNoop", at = @At("HEAD"))
    private static void oalgocraft$addOffers(Object trader, MerchantOffers offers, MiscCompat.ItemListing[] listings,
                                             int count, CallbackInfo info) {
        if (!(trader instanceof Entity entity) || listings == null || listings.length == 0) return;
        List<MiscCompat.ItemListing> left = new ArrayList<>(listings.length);
        for (MiscCompat.ItemListing listing : listings) {
            if (listing != null) left.add(listing);
        }
        for (int added = 0; added < count && !left.isEmpty(); ) {
            MerchantOffer offer = left.remove(entity.getRandom().nextInt(left.size())).getOffer(entity, entity.getRandom());
            if (offer == null) continue;
            offers.add(offer);
            added++;
        }
    }

    /** It returned null, and the trade for tipped arrows calls a method on it. */
    @Inject(method = "potionBrewing", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$potionBrewing(Level level, CallbackInfoReturnable<PotionBrewingCompat> result) {
        result.setReturnValue(new PotionBrewingCompat());
    }
}
