package com.oalgocraft.core.mixin.client;

import java.util.List;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.client.resources.model.geometry.QuadCollection;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(QuadCollection.class)
public interface QuadCollectionAccessor {
    @Accessor("unculled")
    List<BakedQuad> oalgocraft$getUnculled();

    @Accessor("north")
    List<BakedQuad> oalgocraft$getNorth();

    @Accessor("south")
    List<BakedQuad> oalgocraft$getSouth();

    @Accessor("east")
    List<BakedQuad> oalgocraft$getEast();

    @Accessor("west")
    List<BakedQuad> oalgocraft$getWest();

    @Accessor("up")
    List<BakedQuad> oalgocraft$getUp();

    @Accessor("down")
    List<BakedQuad> oalgocraft$getDown();
}
