package com.oalgocraft.core.mixin;

import com.oalgocraft.core.perf.ValueInterner;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Interns {@link Identifier} namespace strings (permanently bounded), path strings (during
 * boot/reload), and {@link Identifier} instances (during boot/reload) to cut duplicate
 * {@code Identifier}/{@code String}/{@code byte[]} retention across 2.4M+ live instances.
 */
@Mixin(Identifier.class)
public abstract class IdentifierMixin {
    @ModifyVariable(
            method = "<init>(Ljava/lang/String;Ljava/lang/String;)V",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private static String oalgocraft$internNamespace(String namespace) {
        return ValueInterner.internNamespace(namespace);
    }

    @ModifyVariable(
            method = "<init>(Ljava/lang/String;Ljava/lang/String;)V",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 1)
    private static String oalgocraft$internPath(String path) {
        return ValueInterner.internPath(path);
    }

    @Inject(method = "createUntrusted", at = @At("RETURN"), cancellable = true)
    private static void oalgocraft$internCreated(
            String namespace, String path, CallbackInfoReturnable<Identifier> cir) {
        Identifier id = cir.getReturnValue();
        Identifier canonical = ValueInterner.internIdentifier(id);
        if (canonical != id) {
            cir.setReturnValue(canonical);
        }
    }

    @Inject(method = "withDefaultNamespace", at = @At("RETURN"), cancellable = true)
    private static void oalgocraft$internDefaultNamespace(
            String path, CallbackInfoReturnable<Identifier> cir) {
        Identifier id = cir.getReturnValue();
        Identifier canonical = ValueInterner.internIdentifier(id);
        if (canonical != id) {
            cir.setReturnValue(canonical);
        }
    }
}
