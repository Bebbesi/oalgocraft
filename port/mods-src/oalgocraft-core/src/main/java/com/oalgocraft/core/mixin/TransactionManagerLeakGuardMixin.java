package com.oalgocraft.core.mixin;

import com.oalgocraft.core.safety.TransactionLeakGuard;
import java.util.List;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import net.neoforged.neoforge.transfer.transaction.TransactionContext;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Defense-in-depth recovery in NeoForge's {@code TransactionManager#open} so a leaked root
 * {@link Transaction} from a buggy mod is cleanly aborted and logged instead of hard-crashing
 * the dedicated server thread.
 */
@Mixin(targets = "net.neoforged.neoforge.transfer.transaction.TransactionManager")
public abstract class TransactionManagerLeakGuardMixin {
    @Shadow
    @Final
    private List<Transaction> stack;

    @Shadow
    private int currentDepth;

    @Shadow
    @Final
    private Thread thread;

    @Inject(method = "open", at = @At("HEAD"))
    private void oalgocraft$recoverLeakedRootTransaction(
            TransactionContext parent,
            Class<?> caller,
            CallbackInfoReturnable<Transaction> cir
    ) {
        if (parent != null || this.currentDepth < 0 || !TransactionLeakGuard.isEnabled()) {
            return;
        }
        int leakedDepth = this.currentDepth;
        String leakedOwner = "unknown";
        if (!this.stack.isEmpty()) {
            try {
                leakedOwner = String.valueOf(this.stack.get(0));
            } catch (Throwable ignored) {
            }
        }
        TransactionLeakGuard.recordRecovery(leakedOwner, leakedDepth, caller, this.thread);

        while (this.currentDepth >= 0) {
            int before = this.currentDepth;
            try {
                if (before < this.stack.size()) {
                    Transaction leaked = this.stack.get(before);
                    if (leaked != null) {
                        leaked.close();
                    }
                }
            } catch (Throwable ignored) {
                // Ensure we always unwind the stuck depth even if a journal's rollback threw.
            }
            if (this.currentDepth >= before) {
                this.currentDepth = before - 1;
            }
        }
    }
}
