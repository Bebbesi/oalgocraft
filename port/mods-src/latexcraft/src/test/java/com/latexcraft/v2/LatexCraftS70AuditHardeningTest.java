package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.mixin.LatexCraftMixinPlugin;
import com.latexcraft.item.armor.WearableEvents;
import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import com.latexcraft.v2.tree.LatexTreeAuraHandler;
import com.mojang.blaze3d.vertex.PoseStack;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import org.junit.jupiter.api.Test;

/**
 * Regression guards for s70-fix-11 post-#1355 LatexCraft audit hardening:
 * nested cross-pose PoseStack matching, volatile Mixin log gate, and ServerStoppedEvent cleanup.
 */
class LatexCraftS70AuditHardeningTest {

    @Test
    void crossPosePopOnlyMatchesTopStateAndPoseStack() throws Exception {
        Class<?> cls = CrossPoseClientHandler.class;
        Method push = cls.getDeclaredMethod(
                "pushPoseEntry",
                net.minecraft.client.renderer.entity.state.LivingEntityRenderState.class,
                PoseStack.class
        );
        Method pop = cls.getDeclaredMethod(
                "popMatchingPose",
                net.minecraft.client.renderer.entity.state.LivingEntityRenderState.class,
                PoseStack.class
        );
        Method depth = cls.getDeclaredMethod("activePoseDepth");
        push.setAccessible(true);
        pop.setAccessible(true);
        depth.setAccessible(true);

        // Drain any residual thread-local state first
        assertEquals(0, (int) depth.invoke(null));

        AvatarRenderState outerState = new AvatarRenderState();
        AvatarRenderState innerState = new AvatarRenderState();
        PoseStack outerStack = new PoseStack();
        PoseStack innerStack = new PoseStack();

        outerStack.pushPose();
        push.invoke(null, outerState, outerStack);
        assertEquals(1, (int) depth.invoke(null));

        // Nested non-cross entity finishes with a different state or PoseStack: must NOT pop outer
        assertFalse((boolean) pop.invoke(null, innerState, innerStack));
        assertFalse((boolean) pop.invoke(null, innerState, outerStack));
        assertFalse((boolean) pop.invoke(null, outerState, innerStack));
        assertEquals(1, (int) depth.invoke(null));

        // Matching outer post pops exactly once and leaves PoseStack balanced
        assertTrue((boolean) pop.invoke(null, outerState, outerStack));
        assertEquals(0, (int) depth.invoke(null));
        assertThrows(RuntimeException.class, outerStack::popPose);

        // Extra pop on empty stack is a safe no-op
        assertFalse((boolean) pop.invoke(null, outerState, outerStack));
    }

    @Test
    void mixinPluginLoggedFlagIsVolatile() throws Exception {
        Field logged = LatexCraftMixinPlugin.class.getDeclaredField("logged");
        assertTrue(Modifier.isVolatile(logged.getModifiers()), "LatexCraftMixinPlugin.logged must be volatile");
    }

    @Test
    void tickHandlersDeclareServerStoppedCleanup() throws Exception {
        Method wStop = WearableEvents.class.getDeclaredMethod("onServerStopped", ServerStoppedEvent.class);
        Method tStop = LatexTreeAuraHandler.class.getDeclaredMethod("onServerStopped", ServerStoppedEvent.class);
        assertTrue(Modifier.isStatic(wStop.getModifiers()));
        assertTrue(Modifier.isStatic(tStop.getModifiers()));
        WearableEvents.clearState();
        LatexTreeAuraHandler.clearState();
    }
}
