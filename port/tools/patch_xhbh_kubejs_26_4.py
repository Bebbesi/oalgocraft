#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for KubeJS-Suite-26.4.jar (MC 26.4).

Restores `ServerEvents.recipes` (and orders `ServerEvents.afterRecipes`) on MC 26.4 /
NeoForge 26.4.0.32-beta where Mojang moved recipes from `SimplePreparableReloadListener`
into `Registries.RECIPE` (`RegistryDataLoader`) and upstream KubeJS 26.4-8.0.6 left
`RecipesKubeEvent` and `RecipeSchemaStorage.fireEvents` completely unwired.

Fixes applied (preserves all prior KubeJS/Rhino/LootJS/BAT patches and ZIP_STORED JarJar):
1. `dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26.class` (new helper class):
   - Runs at post-bind (`ReloadableServerResources.updateComponentsAndStaticRegistryTags`
     RETURN), AFTER static registry tags and `Item` default `DataComponentMap`s are bound
     (preventing MC 26.4 `NullPointerException: Components not bound yet` from `ItemStack`
     codecs) and BEFORE `RecipeManager.finalizeRecipeLoading(FeatureFlagSet)`.
   - Refreshes `RegistryAccessContainer.current` to the full frozen `RegistryAccess` while
     preserving any cached tag lookups.
   - Invokes `ServerScriptManager.recipeSchemaStorage.fireEvents(...)`.
   - When `ServerEvents.RECIPES.hasListeners()`, reads raw recipe JSONs for recipes active
     in `RecipeManager.recipeMap()` (respecting MC/NeoForge load conditions and custom
     predicates), executes `RecipesKubeEvent` inside `ScopedValue.where(INSTANCE, event)`,
     differentially rebuilds `RecipeMap` (preserving untouched `RecipeHolder<?>`s,
     removing `event.removedRecipes`, and decoding only modified/added recipes with
     per-recipe error reporting via `handleFailedRecipe`), swaps `RecipeManager` via
     `kjs$replaceRecipes`, and calls `finishEvent()`.
   - Fires `ServerEvents.RECIPES_AFTER_LOADED` (`AfterRecipesLoadedKubeEvent`) after
     `ServerEvents.RECIPES` completes.
   - Provides MC 26.4 bare-string-compatible `ItemStack` codecs (`Codec.withAlternative`
     with `Item.CODEC_WITH_BOUND_COMPONENTS`) and `collectLearnableRecipes(RecipeMap)`.
2. `dev/latvian/mods/kubejs/recipe/component/ItemStackComponent.class`:
   - Replaces `ItemStack.CODEC` / `ItemStack.OPTIONAL_CODEC` reads in `<init>` with
     `KubeJSRecipeLoader26.itemStackCodec()` / `optionalItemStackCodec()` so MC 26.4
     bare-string `"result"` fields (110+ vanilla schema recipes) deserialize cleanly.
3. `dev/latvian/mods/kubejs/core/ReloadableServerResourcesKJS.class`:
   - Adds default `kjs$getResourceManager()` / `kjs$setResourceManager(ResourceManager)`.
4. `dev/latvian/mods/kubejs/core/mixin/ReloadableServerResourcesMixin.class`:
   - Adds `@Unique ResourceManager kjs$resourceManager`, `@Shadow @Final RegistryAccess registryAccess`,
     implements `kjs$getResourceManager` / `kjs$setResourceManager`, stores `resourceManager`
     in `kjs$bindServerScriptManager`, and adds `@Inject(method = "updateComponentsAndStaticRegistryTags",
     at = @At("RETURN"))` calling `KubeJSRecipeLoader26.onPostBind(...)`.
5. `dev/latvian/mods/kubejs/core/mixin/RecipeManagerMixin.class`:
   - Adds `@Shadow @Final @Mutable Collection<RecipeHolder<?>> learnableRecipes` and
     rebuilds it inside `kjs$replaceRecipes(RecipeMap)` so `ServerRecipeBook` stays in sync.
6. `dev/latvian/mods/kubejs/server/KubeJSReloadListener.class`:
   - Makes `onResourceManagerReload` a no-op because `ServerEvents.RECIPES_AFTER_LOADED`
     now fires from `KubeJSRecipeLoader26.onPostBind` after `ServerEvents.RECIPES`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_xhbh_kubejs_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_xhbh_kubejs_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_xhbh_kubejs_26_4.py --self-test <jar_or_dir>
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "KubeJS-Suite-26.4.jar"

EXISTING_CLASSES = [
    "dev/latvian/mods/kubejs/recipe/component/ItemStackComponent.class",
    "dev/latvian/mods/kubejs/core/ReloadableServerResourcesKJS.class",
    "dev/latvian/mods/kubejs/core/mixin/ReloadableServerResourcesMixin.class",
    "dev/latvian/mods/kubejs/core/mixin/RecipeManagerMixin.class",
    "dev/latvian/mods/kubejs/server/KubeJSReloadListener.class",
]

ADDED_CLASS = "dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26.class"
ALL_OUTPUT_CLASSES = EXISTING_CLASSES + [ADDED_CLASS]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class KubeJSXHBH264Patcher {
    static final String LOADER = "dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26";
    static final String ITEM_STACK_COMP = "dev/latvian/mods/kubejs/recipe/component/ItemStackComponent";
    static final String RSR_KJS = "dev/latvian/mods/kubejs/core/ReloadableServerResourcesKJS";
    static final String RSR_MIXIN = "dev/latvian/mods/kubejs/core/mixin/ReloadableServerResourcesMixin";
    static final String RM_MIXIN = "dev/latvian/mods/kubejs/core/mixin/RecipeManagerMixin";
    static final String RELOAD_LISTENER = "dev/latvian/mods/kubejs/server/KubeJSReloadListener";

    static final String NO_MIXIN_EX = "dev/latvian/mods/kubejs/core/NoMixinException";
    static final String RM_KJS = "dev/latvian/mods/kubejs/core/RecipeManagerKJS";
    static final String SSM = "dev/latvian/mods/kubejs/server/ServerScriptManager";
    static final String RAC = "dev/latvian/mods/kubejs/util/RegistryAccessContainer";
    static final String SCHEMA_STORAGE = "dev/latvian/mods/kubejs/recipe/schema/RecipeSchemaStorage";
    static final String RECIPES_EVENT = "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent";
    static final String AFTER_EVENT = "dev/latvian/mods/kubejs/recipe/AfterRecipesLoadedKubeEvent";
    static final String KUBE_RECIPE = "dev/latvian/mods/kubejs/recipe/KubeRecipe";
    static final String SERVER_EVENTS = "dev/latvian/mods/kubejs/plugin/builtin/event/ServerEvents";
    static final String EVENT_HANDLER = "dev/latvian/mods/kubejs/event/EventHandler";
    static final String EVENT_RESULT = "dev/latvian/mods/kubejs/event/EventResult";
    static final String KUBE_EVENT = "dev/latvian/mods/kubejs/event/KubeEvent";
    static final String SCRIPT_TYPE = "dev/latvian/mods/kubejs/script/ScriptType";
    static final String SCRIPT_TYPE_HOLDER = "dev/latvian/mods/kubejs/script/ScriptTypeHolder";
    static final String CONSOLE_JS = "dev/latvian/mods/kubejs/script/ConsoleJS";
    static final String CONSOLE_LINE = "dev/latvian/mods/kubejs/script/ConsoleLine";
    static final String CACHED_ITEM_TAGS = "dev/latvian/mods/kubejs/recipe/CachedItemTagLookup";
    static final String CACHED_TAGS = "dev/latvian/mods/kubejs/recipe/CachedTagLookup";

    static final String RSR = "net/minecraft/server/ReloadableServerResources";
    static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";
    static final String RESOURCE = "net/minecraft/server/packs/resources/Resource";
    static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String REG_ACCESS_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_LOOKUP_PROV = "net/minecraft/core/HolderLookup$Provider";
    static final String HOLDER_GETTER_PROV = "net/minecraft/core/HolderGetter$Provider";
    static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String FILE_TO_ID = "net/minecraft/resources/FileToIdConverter";
    static final String REG_OPS = "net/minecraft/resources/RegistryOps";
    static final String STRICT_JSON = "net/minecraft/util/StrictJsonParser";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String RECIPE_MGR = "net/minecraft/world/item/crafting/RecipeManager";
    static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String COND_OPS = "net/neoforged/neoforge/common/conditions/ConditionalOps";
    static final String ICOND_CTX = "net/neoforged/neoforge/common/conditions/ICondition$IContext";
    static final String CODEC = "com/mojang/serialization/Codec";
    static final String DYN_OPS = "com/mojang/serialization/DynamicOps";
    static final String JSON_OPS = "com/mojang/serialization/JsonOps";
    static final String DATA_RESULT = "com/mojang/serialization/DataResult";
    static final String DATA_RESULT_ERR = "com/mojang/serialization/DataResult$Error";
    static final String JSON_ELEM = "com/google/gson/JsonElement";
    static final String JSON_OBJ = "com/google/gson/JsonObject";
    static final String CALLBACK_INFO = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    static final String SCOPED_VALUE = "java/lang/ScopedValue";
    static final String SCOPED_CARRIER = "java/lang/ScopedValue$Carrier";

    static final Handle LMF_HANDLE = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;",
            false
    );

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassWriter sink = new ClassWriter(0);
        new ClassReader(out).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + vcn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    // =========================================================================
    // 1. New helper class: dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26
    // =========================================================================
    static byte[] buildLoaderClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V25;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = LOADER;
        cn.superName = "java/lang/Object";
        cn.sourceFile = "KubeJSRecipeLoader26.java";

        cn.innerClasses.add(new InnerClassNode(
                "java/lang/invoke/MethodHandles$Lookup", "java/lang/invoke/MethodHandles", "Lookup",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_STATIC));
        cn.innerClasses.add(new InnerClassNode(
                REG_ACCESS_FROZEN, REG_ACCESS, "Frozen",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));
        cn.innerClasses.add(new InnerClassNode(
                HOLDER_LOOKUP_PROV, "net/minecraft/core/HolderLookup", "Provider",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));
        cn.innerClasses.add(new InnerClassNode(
                HOLDER_GETTER_PROV, "net/minecraft/core/HolderGetter", "Provider",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));
        cn.innerClasses.add(new InnerClassNode(
                ICOND_CTX, "net/neoforged/neoforge/common/conditions/ICondition", "IContext",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));
        cn.innerClasses.add(new InnerClassNode(
                DATA_RESULT_ERR, DATA_RESULT, "Error",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL));
        cn.innerClasses.add(new InnerClassNode(
                SCOPED_CARRIER, SCOPED_VALUE, "Carrier",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL));
        cn.innerClasses.add(new InnerClassNode(
                "java/util/Map$Entry", "java/util/Map", "Entry",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "ITEM_STACK_CODEC", "L" + CODEC + ";", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "OPTIONAL_ITEM_STACK_CODEC", "L" + CODEC + ";", null, null));

        // private KubeJSRecipeLoader26()
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        // private static ItemStack holderToStack(Holder<Item>)
        {
            MethodNode mn = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "holderToStack", "(L" + HOLDER + ";)L" + ITEM_STACK + ";", null, null);
            mn.instructions.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            mn.instructions.add(new InsnNode(Opcodes.DUP));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
            mn.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(mn);
        }

        // public static Codec<ItemStack> itemStackCodec()
        cn.methods.add(buildCodecMethod("itemStackCodec", "ITEM_STACK_CODEC", "CODEC"));
        // public static Codec<ItemStack> optionalItemStackCodec()
        cn.methods.add(buildCodecMethod("optionalItemStackCodec", "OPTIONAL_ITEM_STACK_CODEC", "OPTIONAL_CODEC"));

        // public static Collection<RecipeHolder<?>> collectLearnableRecipes(RecipeMap)
        cn.methods.add(buildCollectLearnableRecipes());

        // private static void refreshRegistryAccess(RegistryAccess)
        cn.methods.add(buildRefreshRegistryAccess());

        // private static Map<Identifier, JsonElement> loadRawRecipeJson(ResourceManager, RecipeMap)
        cn.methods.add(buildLoadRawRecipeJson());

        // private static void decodeAndPut(RecipesKubeEvent, ConditionalOps, Codec, Map, KubeRecipe)
        cn.methods.add(buildDecodeAndPut());

        // private static void runRecipeEvent(RecipesKubeEvent, ConditionalOps, Map, RecipeManager)
        cn.methods.add(buildRunRecipeEvent());

        // public static void onPostBind(ReloadableServerResources, ServerScriptManager, ResourceManager, RegistryAccess)
        cn.methods.add(buildOnPostBind());

        return writeAndVerify(cn);
    }

    static MethodNode buildCodecMethod(String methodName, String cacheField, String itemStackField) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                methodName, "()L" + CODEC + ";", null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOADER, cacheField, "L" + CODEC + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, itemStackField, "L" + CODEC + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM, "CODEC_WITH_BOUND_COMPONENTS", "L" + CODEC + ";"));
        il.add(new InvokeDynamicInsnNode(
                "apply",
                "()Ljava/util/function/Function;",
                LMF_HANDLE,
                Type.getMethodType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKESTATIC, LOADER, "holderToStack",
                        "(L" + HOLDER + ";)L" + ITEM_STACK + ";", false),
                Type.getMethodType("(L" + HOLDER + ";)L" + ITEM_STACK + ";")
        ));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, CODEC, "withAlternative",
                "(L" + CODEC + ";L" + CODEC + ";Ljava/util/function/Function;)L" + CODEC + ";", true));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, LOADER, cacheField, "L" + CODEC + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));

        il.add(lRet);
        il.add(fnew(new Object[]{CODEC}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildCollectLearnableRecipes() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "collectLearnableRecipes",
                "(L" + RECIPE_MAP + ";)Ljava/util/Collection;",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "values", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop);
        il.add(fnew(new Object[]{RECIPE_MAP, "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE, "isSpecial", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fnew(new Object[]{RECIPE_MAP, "java/util/ArrayList", "java/util/Iterator"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "unmodifiableList",
                "(Ljava/util/List;)Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildRefreshRegistryAccess() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "refreshRegistryAccess",
                "(L" + REG_ACCESS + ";)V",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lCreate = new LabelNode();
        LabelNode lStore = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, REG_ACCESS_FROZEN));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, REG_ACCESS_FROZEN));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RAC, "current", "L" + RAC + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RAC, "registryAccess", "()L" + REG_ACCESS_FROZEN + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));

        il.add(lCreate);
        il.add(fnew(new Object[]{REG_ACCESS, REG_ACCESS_FROZEN, RAC}, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, RAC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RAC, "<init>", "(L" + REG_ACCESS_FROZEN + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lStore));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RAC, "cachedRegistryTags", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RAC, "cachedRegistryTags", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putAll", "(Ljava/util/Map;)V", true));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RAC, "cachedItemTags", "L" + CACHED_ITEM_TAGS + ";"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, RAC, "cachedItemTags", "L" + CACHED_ITEM_TAGS + ";"));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RAC, "cachedBlockTags", "L" + CACHED_TAGS + ";"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, RAC, "cachedBlockTags", "L" + CACHED_TAGS + ";"));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RAC, "cachedFluidTags", "L" + CACHED_TAGS + ";"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, RAC, "cachedFluidTags", "L" + CACHED_TAGS + ";"));

        il.add(lStore);
        il.add(fnew(new Object[]{REG_ACCESS, REG_ACCESS_FROZEN, RAC, RAC}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, RAC, "current", "L" + RAC + ";"));

        il.add(lRet);
        il.add(fnew(new Object[]{REG_ACCESS}, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildLoadRawRecipeJson() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "loadRawRecipeJson",
                "(L" + RES_MGR + ";L" + RECIPE_MAP + ";)Ljava/util/Map;",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseTry = new LabelNode();
        LabelNode lCloseEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lLog = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCloseTry, lCloseEnd, lCloseCatch, "java/lang/Throwable"));

        Object[] loopLocals = new Object[]{RES_MGR, RECIPE_MAP, "java/util/LinkedHashMap", FILE_TO_ID, "java/util/Iterator"};
        Object[] catchLocals = new Object[]{
                RES_MGR, RECIPE_MAP, "java/util/LinkedHashMap", FILE_TO_ID, "java/util/Iterator",
                "java/util/Map$Entry", IDENTIFIER, RES_KEY, "java/io/BufferedReader"
        };
        Object[] logLocals = new Object[]{
                RES_MGR, RECIPE_MAP, "java/util/LinkedHashMap", FILE_TO_ID, "java/util/Iterator",
                "java/util/Map$Entry", IDENTIFIER, RES_KEY, "java/io/BufferedReader", "java/lang/Throwable"
        };

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FILE_TO_ID, "registry",
                "(L" + RES_KEY + ";)L" + FILE_TO_ID + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILE_TO_ID, "listMatchingResources",
                "(L" + RES_MGR + ";)Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lLoop);
        il.add(fnew(loopLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILE_TO_ID, "fileToId",
                "(L" + IDENTIFIER + ";)L" + IDENTIFIER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create",
                "(L" + RES_KEY + ";L" + IDENTIFIER + ";)L" + RES_KEY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byKey",
                "(L" + RES_KEY + ";)L" + RECIPE_HOLDER + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RESOURCE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOURCE, "openAsReader", "()Ljava/io/BufferedReader;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STRICT_JSON, "parse",
                "(Ljava/io/Reader;)L" + JSON_ELEM + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/BufferedReader", "close", "()V", false));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lCatch);
        il.add(fnew(catchLocals, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLog));
        il.add(lCloseTry);
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/BufferedReader", "close", "()V", false));
        il.add(lCloseEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lLog));

        il.add(lCloseCatch);
        il.add(fnew(logLocals, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lLog);
        il.add(fnew(logLocals, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONSOLE_JS, "SERVER", "L" + CONSOLE_JS + ";"));
        il.add(new LdcInsnNode("Skipping unreadable recipe JSON"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONSOLE_JS, "warn",
                "(Ljava/lang/String;Ljava/lang/Throwable;)L" + CONSOLE_LINE + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fnew(loopLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildDecodeAndPut() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "decodeAndPut",
                "(L" + RECIPES_EVENT + ";L" + COND_OPS + ";L" + CODEC + ";Ljava/util/Map;L" + KUBE_RECIPE + ";)V",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCondFalse = new LabelNode();
        LabelNode lParseErr = new LabelNode();
        LabelNode lNoMarker1 = new LabelNode();
        LabelNode lUnkMsg = new LabelNode();
        LabelNode lHaveMsg = new LabelNode();
        LabelNode lNoMarker2 = new LabelNode();
        LabelNode lRet = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        Object[] baseLocals = new Object[]{RECIPES_EVENT, COND_OPS, CODEC, "java/util/Map", KUBE_RECIPE};
        Object[] tryLocals = new Object[]{
                RECIPES_EVENT, COND_OPS, CODEC, "java/util/Map", KUBE_RECIPE,
                IDENTIFIER, JSON_OBJ, RES_KEY, JSON_ELEM
        };
        Object[] errLocals = new Object[]{
                RECIPES_EVENT, COND_OPS, CODEC, "java/util/Map", KUBE_RECIPE,
                IDENTIFIER, JSON_OBJ, RES_KEY, JSON_ELEM, DATA_RESULT, "java/util/Optional"
        };
        Object[] optLocals = new Object[]{
                RECIPES_EVENT, COND_OPS, CODEC, "java/util/Map", KUBE_RECIPE,
                IDENTIFIER, JSON_OBJ, RES_KEY, JSON_ELEM, DATA_RESULT, "java/util/Optional", "java/util/Optional"
        };
        Object[] catchLocals = new Object[]{
                RECIPES_EVENT, COND_OPS, CODEC, "java/util/Map", KUBE_RECIPE,
                IDENTIFIER, JSON_OBJ, RES_KEY, JSON_ELEM, "java/lang/Throwable"
        };

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KUBE_RECIPE, "getOrCreateId", "()L" + IDENTIFIER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "json", "L" + JSON_OBJ + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create",
                "(L" + RES_KEY + ";L" + IDENTIFIER + ";)L" + RES_KEY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new LdcInsnNode("_kubejs_changed_marker"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JSON_OBJ, "remove",
                "(Ljava/lang/String;)L" + JSON_ELEM + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "parse",
                "(L" + DYN_OPS + ";Ljava/lang/Object;)L" + DATA_RESULT + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA_RESULT, "result", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lParseErr));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCondFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, RECIPE_HOLDER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RECIPE_HOLDER, "<init>",
                "(L" + RES_KEY + ";L" + RECIPE + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCondFalse);
        il.add(fnew(optLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove",
                "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lParseErr);
        il.add(fnew(errLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoMarker1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new LdcInsnNode("_kubejs_changed_marker"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JSON_OBJ, "add",
                "(Ljava/lang/String;L" + JSON_ELEM + ";)V", false));

        il.add(lNoMarker1);
        il.add(fnew(errLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA_RESULT, "error", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUnkMsg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DATA_RESULT_ERR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DATA_RESULT_ERR, "message", "()Ljava/lang/String;", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveMsg));

        il.add(lUnkMsg);
        il.add(fnew(optLocals, new Object[0]));
        il.add(new LdcInsnNode("Unknown recipe parse error"));

        il.add(lHaveMsg);
        il.add(fnew(optLocals, new Object[]{"java/lang/String"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/RuntimeException"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/RuntimeException", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPES_EVENT, "handleFailedRecipe",
                "(L" + IDENTIFIER + ";L" + JSON_ELEM + ";Ljava/lang/Throwable;)V", false));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCatch);
        il.add(fnew(tryLocals, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoMarker2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new LdcInsnNode("_kubejs_changed_marker"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JSON_OBJ, "add",
                "(Ljava/lang/String;L" + JSON_ELEM + ";)V", false));

        il.add(lNoMarker2);
        il.add(fnew(catchLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPES_EVENT, "handleFailedRecipe",
                "(L" + IDENTIFIER + ";L" + JSON_ELEM + ";Ljava/lang/Throwable;)V", false));

        il.add(lRet);
        il.add(fnew(baseLocals, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildRunRecipeEvent() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "runRecipeEvent",
                "(L" + RECIPES_EVENT + ";L" + COND_OPS + ";Ljava/util/Map;L" + RECIPE_MGR + ";)V",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lCopyLoop = new LabelNode();
        LabelNode lCopyDone = new LabelNode();
        LabelNode lRemLoop = new LabelNode();
        LabelNode lRemDone = new LabelNode();
        LabelNode lModLoop = new LabelNode();
        LabelNode lModDone = new LabelNode();
        LabelNode lAddLoop = new LabelNode();
        LabelNode lAddDone = new LabelNode();

        Object[] copyLocals = new Object[]{RECIPES_EVENT, COND_OPS, "java/util/Map", RECIPE_MGR, "java/util/LinkedHashMap", "java/util/Iterator"};
        Object[] codecLocals = new Object[]{RECIPES_EVENT, COND_OPS, "java/util/Map", RECIPE_MGR, "java/util/LinkedHashMap", CODEC, "java/util/Iterator"};

        // 1. discoverRecipes, postEvent, applyChanges
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPES_EVENT, "discoverRecipes",
                "(L" + REG_OPS + ";Ljava/util/Map;)V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPES_EVENT, "postEvent", "()V", false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPES_EVENT, "applyChanges", "(Ljava/util/Map;)V", false));

        // 2. LinkedHashMap finalHolders = new LinkedHashMap(); copy existing RecipeMap.values()
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MGR, "recipeMap", "()L" + RECIPE_MAP + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "values", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(lCopyLoop);
        il.add(fnew(copyLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCopyDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "id", "()L" + RES_KEY + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCopyLoop));

        // 3. Remove event.removedRecipes
        il.add(lCopyDone);
        il.add(fnew(copyLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPES_EVENT, "removedRecipes", "Ljava/util/Collection;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(lRemLoop);
        il.add(fnew(copyLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRemDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KUBE_RECIPE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KUBE_RECIPE, "getOrCreateId", "()L" + IDENTIFIER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRemLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create",
                "(L" + RES_KEY + ";L" + IDENTIFIER + ";)L" + RES_KEY + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "remove",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRemLoop));

        // 4. Codec conditionalCodec = ConditionalOps.createConditionalCodec(Recipe.DIRECT_CODEC);
        il.add(lRemDone);
        il.add(fnew(copyLocals, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE, "DIRECT_CODEC", "L" + CODEC + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COND_OPS, "createConditionalCodec",
                "(L" + CODEC + ";)L" + CODEC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // 5. Decode modified originalRecipes
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPES_EVENT, "originalRecipes", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lModLoop);
        il.add(fnew(codecLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lModDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KUBE_RECIPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "removed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lModLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KUBE_RECIPE, "hasChanged", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lModLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADER, "decodeAndPut",
                "(L" + RECIPES_EVENT + ";L" + COND_OPS + ";L" + CODEC + ";Ljava/util/Map;L" + KUBE_RECIPE + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lModLoop));

        // 6. Decode addedRecipes
        il.add(lModDone);
        il.add(fnew(codecLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RECIPES_EVENT, "addedRecipes", "Ljava/util/Collection;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lAddLoop);
        il.add(fnew(codecLocals, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAddDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KUBE_RECIPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "removed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAddLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADER, "decodeAndPut",
                "(L" + RECIPES_EVENT + ";L" + COND_OPS + ";L" + CODEC + ";Ljava/util/Map;L" + KUBE_RECIPE + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAddLoop));

        // 7. Build RecipeMap, replace on RecipeManager, call finishEvent
        il.add(lAddDone);
        il.add(fnew(codecLocals, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "values", "()Ljava/util/Collection;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RECIPE_MAP, "createClient",
                "(Ljava/util/List;)L" + RECIPE_MAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RM_KJS));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RM_KJS, "kjs$replaceRecipes",
                "(L" + RECIPE_MAP + ";)V", true));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPES_EVENT, "finishEvent", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildOnPostBind() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "onPostBind",
                "(L" + RSR + ";L" + SSM + ";L" + RES_MGR + ";L" + REG_ACCESS + ";)V",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterRecipes = new LabelNode();
        LabelNode lRet = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        Object[] argLocals = new Object[]{RSR, SSM, RES_MGR, REG_ACCESS};

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(lTryStart);
        // 1. Refresh RegistryAccessContainer.current
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADER, "refreshRegistryAccess",
                "(L" + REG_ACCESS + ";)V", false));

        // 2. ssm.recipeSchemaStorage.fireEvents(ssm.getRegistries(), resourceManager)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SSM, "recipeSchemaStorage", "L" + SCHEMA_STORAGE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SSM, "getRegistries", "()L" + RAC + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCHEMA_STORAGE, "fireEvents",
                "(L" + RAC + ";L" + RES_MGR + ";)V", false));

        // 3. if (ServerEvents.RECIPES.hasListeners()) { ... }
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SERVER_EVENTS, "RECIPES", "L" + EVENT_HANDLER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT_HANDLER, "hasListeners", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterRecipes));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSR, "getRecipeManager", "()L" + RECIPE_MGR + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new TypeInsnNode(Opcodes.NEW, COND_OPS));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, JSON_OPS, "INSTANCE", "L" + JSON_OPS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSR, "getRegistryLookup", "()L" + HOLDER_LOOKUP_PROV + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSR, "getConditionContext", "()L" + ICOND_CTX + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COND_OPS, "<init>",
                "(L" + DYN_OPS + ";L" + HOLDER_GETTER_PROV + ";L" + ICOND_CTX + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MGR, "recipeMap", "()L" + RECIPE_MAP + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADER, "loadRawRecipeJson",
                "(L" + RES_MGR + ";L" + RECIPE_MAP + ";)Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new TypeInsnNode(Opcodes.NEW, RECIPES_EVENT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RECIPES_EVENT, "<init>", "(L" + SSM + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPES_EVENT, "INSTANCE", "L" + SCOPED_VALUE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCOPED_VALUE, "where",
                "(L" + SCOPED_VALUE + ";Ljava/lang/Object;)L" + SCOPED_CARRIER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InvokeDynamicInsnNode(
                "run",
                "(L" + RECIPES_EVENT + ";L" + COND_OPS + ";Ljava/util/Map;L" + RECIPE_MGR + ";)Ljava/lang/Runnable;",
                LMF_HANDLE,
                Type.getMethodType("()V"),
                new Handle(Opcodes.H_INVOKESTATIC, LOADER, "runRecipeEvent",
                        "(L" + RECIPES_EVENT + ";L" + COND_OPS + ";Ljava/util/Map;L" + RECIPE_MGR + ";)V", false),
                Type.getMethodType("()V")
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCOPED_CARRIER, "run", "(Ljava/lang/Runnable;)V", false));

        // 4. if (ServerEvents.RECIPES_AFTER_LOADED.hasListeners()) { post AfterRecipesLoadedKubeEvent }
        il.add(lAfterRecipes);
        il.add(fnew(argLocals, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SERVER_EVENTS, "RECIPES_AFTER_LOADED", "L" + EVENT_HANDLER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT_HANDLER, "hasListeners", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SERVER_EVENTS, "RECIPES_AFTER_LOADED", "L" + EVENT_HANDLER + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SCRIPT_TYPE, "SERVER", "L" + SCRIPT_TYPE + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, AFTER_EVENT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AFTER_EVENT, "<init>", "(L" + RSR + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT_HANDLER, "post",
                "(L" + SCRIPT_TYPE_HOLDER + ";L" + KUBE_EVENT + ";)L" + EVENT_RESULT + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCatch);
        il.add(fnew(argLocals, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONSOLE_JS, "SERVER", "L" + CONSOLE_JS + ";"));
        il.add(new LdcInsnNode("Failed to execute KubeJS recipe events"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONSOLE_JS, "error",
                "(Ljava/lang/String;Ljava/lang/Throwable;)L" + CONSOLE_LINE + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(fnew(argLocals, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // =========================================================================
    // 2. Patch ItemStackComponent.<init>(ResourceKey, boolean, Optional)
    // =========================================================================
    static int patchItemStackComponent(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "<init>", "(L" + RES_KEY + ";ZLjava/util/Optional;)V");
        boolean hasStd = hasMethodCall(mn, LOADER, "itemStackCodec", "()L" + CODEC + ";");
        boolean hasOpt = hasMethodCall(mn, LOADER, "optionalItemStackCodec", "()L" + CODEC + ";");
        if (hasStd && hasOpt) return 0;

        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(ITEM_STACK) && fi.desc.equals("L" + CODEC + ";")) {
                if (fi.name.equals("CODEC")) {
                    mn.instructions.set(fi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, LOADER, "itemStackCodec", "()L" + CODEC + ";", false));
                    replaced++;
                } else if (fi.name.equals("OPTIONAL_CODEC")) {
                    mn.instructions.set(fi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, LOADER, "optionalItemStackCodec", "()L" + CODEC + ";", false));
                    replaced++;
                }
            }
            n = next;
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 ItemStack codec GETSTATICs in ItemStackComponent.<init>, found " + replaced);
        }
        return 1;
    }

    // =========================================================================
    // 3. Patch ReloadableServerResourcesKJS
    // =========================================================================
    static int patchReloadableServerResourcesKJS(ClassNode cn) {
        boolean hasGet = hasMethod(cn, "kjs$getResourceManager", "()L" + RES_MGR + ";");
        boolean hasSet = hasMethod(cn, "kjs$setResourceManager", "(L" + RES_MGR + ";)V");
        if (hasGet && hasSet) return 0;

        if (!hasGet) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "kjs$getResourceManager", "()L" + RES_MGR + ";", null, null);
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, NO_MIXIN_EX));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, NO_MIXIN_EX, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(m);
        }
        if (!hasSet) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "kjs$setResourceManager", "(L" + RES_MGR + ";)V", null, null);
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, NO_MIXIN_EX));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, NO_MIXIN_EX, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.ATHROW));
            cn.methods.add(m);
        }
        return 1;
    }

    // =========================================================================
    // 4. Patch ReloadableServerResourcesMixin
    // =========================================================================
    static int patchReloadableServerResourcesMixin(ClassNode cn) {
        boolean already = hasField(cn, "kjs$resourceManager")
                && hasField(cn, "registryAccess")
                && hasMethod(cn, "kjs$getResourceManager", "()L" + RES_MGR + ";")
                && hasMethod(cn, "kjs$setResourceManager", "(L" + RES_MGR + ";)V")
                && hasMethod(cn, "oalgo$fireRecipeEvents", "(L" + CALLBACK_INFO + ";)V");
        MethodNode bindMn = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("kjs$bindServerScriptManager")) {
                bindMn = mn;
                break;
            }
        }
        if (bindMn == null) {
            throw new IllegalStateException("Missing kjs$bindServerScriptManager in " + RSR_MIXIN);
        }
        boolean bindPatched = hasMethodCall(bindMn, RSR_KJS, "kjs$setResourceManager", "(L" + RES_MGR + ";)V");
        if (already && bindPatched) return 0;

        if (!hasField(cn, "kjs$resourceManager")) {
            FieldNode fn = new FieldNode(Opcodes.ACC_PRIVATE, "kjs$resourceManager", "L" + RES_MGR + ";", null, null);
            fn.visitAnnotation("Lorg/spongepowered/asm/mixin/Unique;", true).visitEnd();
            cn.fields.add(fn);
        }
        if (!hasField(cn, "registryAccess")) {
            FieldNode fn = new FieldNode(Opcodes.ACC_PRIVATE, "registryAccess", "L" + REG_ACCESS + ";", null, null);
            fn.visitAnnotation("Lorg/spongepowered/asm/mixin/Shadow;", true).visitEnd();
            fn.visitAnnotation("Lorg/spongepowered/asm/mixin/Final;", true).visitEnd();
            cn.fields.add(fn);
        }
        if (!hasMethod(cn, "kjs$getResourceManager", "()L" + RES_MGR + ";")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "kjs$getResourceManager", "()L" + RES_MGR + ";", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RSR_MIXIN, "kjs$resourceManager", "L" + RES_MGR + ";"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "kjs$setResourceManager", "(L" + RES_MGR + ";)V")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "kjs$setResourceManager", "(L" + RES_MGR + ";)V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, RSR_MIXIN, "kjs$resourceManager", "L" + RES_MGR + ";"));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        if (!bindPatched) {
            AbstractInsnNode retInsn = null;
            for (AbstractInsnNode n = bindMn.instructions.getLast(); n != null; n = n.getPrevious()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    retInsn = n;
                    break;
                }
            }
            if (retInsn == null) {
                throw new IllegalStateException("Missing RETURN in kjs$bindServerScriptManager");
            }
            InsnList add = new InsnList();
            add.add(new VarInsnNode(Opcodes.ALOAD, 10));
            add.add(new TypeInsnNode(Opcodes.CHECKCAST, RSR_KJS));
            add.add(new VarInsnNode(Opcodes.ALOAD, 5));
            add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RSR_KJS, "kjs$setResourceManager",
                    "(L" + RES_MGR + ";)V", true));
            bindMn.instructions.insertBefore(retInsn, add);
        }
        if (!hasMethod(cn, "oalgo$fireRecipeEvents", "(L" + CALLBACK_INFO + ";)V")) {
            MethodNode m = new MethodNode(
                    Opcodes.ACC_PRIVATE, "oalgo$fireRecipeEvents", "(L" + CALLBACK_INFO + ";)V", null, null);
            AnnotationVisitor injectAv = m.visitAnnotation("Lorg/spongepowered/asm/mixin/injection/Inject;", true);
            AnnotationVisitor methodArr = injectAv.visitArray("method");
            methodArr.visit(null, "updateComponentsAndStaticRegistryTags");
            methodArr.visitEnd();
            AnnotationVisitor atArr = injectAv.visitArray("at");
            AnnotationVisitor atAv = atArr.visitAnnotation(null, "Lorg/spongepowered/asm/mixin/injection/At;");
            atAv.visit("value", "RETURN");
            atAv.visitEnd();
            atArr.visitEnd();
            injectAv.visitEnd();

            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RSR));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RSR_MIXIN, "kjs$serverScriptManager", "L" + SSM + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RSR_MIXIN, "kjs$resourceManager", "L" + RES_MGR + ";"));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, RSR_MIXIN, "registryAccess", "L" + REG_ACCESS + ";"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADER, "onPostBind",
                    "(L" + RSR + ";L" + SSM + ";L" + RES_MGR + ";L" + REG_ACCESS + ";)V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        return 1;
    }

    // =========================================================================
    // 5. Patch RecipeManagerMixin (update learnableRecipes in kjs$replaceRecipes)
    // =========================================================================
    static int patchRecipeManagerMixin(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "kjs$replaceRecipes", "(L" + RECIPE_MAP + ";)V");
        boolean hasFld = hasField(cn, "learnableRecipes");
        boolean hasCall = hasMethodCall(mn, LOADER, "collectLearnableRecipes",
                "(L" + RECIPE_MAP + ";)Ljava/util/Collection;");
        if (hasFld && hasCall) return 0;

        if (!hasFld) {
            FieldNode fn = new FieldNode(
                    Opcodes.ACC_PRIVATE, "learnableRecipes", "Ljava/util/Collection;",
                    "Ljava/util/Collection<L" + RECIPE_HOLDER + "<*>;>;", null);
            fn.visitAnnotation("Lorg/spongepowered/asm/mixin/Mutable;", true).visitEnd();
            fn.visitAnnotation("Lorg/spongepowered/asm/mixin/Final;", true).visitEnd();
            fn.visitAnnotation("Lorg/spongepowered/asm/mixin/Shadow;", true).visitEnd();
            cn.fields.add(fn);
        }
        if (!hasCall) {
            AbstractInsnNode putRecipes = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && fi.owner.equals(RM_MIXIN) && fi.name.equals("recipes")) {
                    putRecipes = fi;
                    break;
                }
            }
            if (putRecipes == null) {
                throw new IllegalStateException("Missing PUTFIELD recipes in RecipeManagerMixin.kjs$replaceRecipes");
            }
            InsnList add = new InsnList();
            add.add(new VarInsnNode(Opcodes.ALOAD, 0));
            add.add(new VarInsnNode(Opcodes.ALOAD, 1));
            add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LOADER, "collectLearnableRecipes",
                    "(L" + RECIPE_MAP + ";)Ljava/util/Collection;", false));
            add.add(new FieldInsnNode(Opcodes.PUTFIELD, RM_MIXIN, "learnableRecipes", "Ljava/util/Collection;"));
            mn.instructions.insert(putRecipes, add);
        }
        return 1;
    }

    // =========================================================================
    // 6. Patch KubeJSReloadListener.onResourceManagerReload -> no-op
    // =========================================================================
    static int patchReloadListener(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onResourceManagerReload", "(L" + RES_MGR + ";)V");
        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) real.add(n);
        }
        if (real.size() == 1 && real.get(0).getOpcode() == Opcodes.RETURN) {
            return 0;
        }
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        int already = 0;

        // Check/emit new helper class
        byte[] expectedLoader = buildLoaderClass();
        Path existingLoaderPath = inDir.resolve(LOADER + ".class");
        if (Files.isRegularFile(existingLoaderPath) && Arrays.equals(Files.readAllBytes(existingLoaderPath), expectedLoader)) {
            already++;
        } else {
            pending++;
            if (mode.equals("apply")) {
                Path dst = outDir.resolve(LOADER + ".class");
                Files.createDirectories(dst.getParent());
                Files.write(dst, expectedLoader);
            }
        }

        String[] targets = {ITEM_STACK_COMP, RSR_KJS, RSR_MIXIN, RM_MIXIN, RELOAD_LISTENER};
        for (String name : targets) {
            Path inFile = inDir.resolve(name + ".class");
            byte[] raw = Files.readAllBytes(inFile);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            int changed = switch (name) {
                case ITEM_STACK_COMP -> patchItemStackComponent(cn);
                case RSR_KJS -> patchReloadableServerResourcesKJS(cn);
                case RSR_MIXIN -> patchReloadableServerResourcesMixin(cn);
                case RM_MIXIN -> patchRecipeManagerMixin(cn);
                case RELOAD_LISTENER -> patchReloadListener(cn);
                default -> throw new IllegalStateException(name);
            };

            if (changed == 0) {
                already++;
            } else {
                pending++;
                if (mode.equals("apply")) {
                    byte[] out = writeAndVerify(cn);
                    Path dst = outDir.resolve(name + ".class");
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            }
        }

        System.out.println("RESULT mode=" + mode + " pending=" + pending + " already=" + already);
        if (mode.equals("check") && pending > 0) {
            System.exit(1);
        }
    }
}
"""


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        cand = p / TARGET_JAR
        if not cand.is_file():
            raise FileNotFoundError(f"Missing {cand}")
        return cand
    if not p.is_file():
        raise FileNotFoundError(f"Missing {p}")
    return p


def rewrite_jar_atomic_with_additions(jar_path: Path, updates: dict[str, bytes]) -> None:
    """Replace existing entries and append new entries deterministically, preserving ZIP_STORED."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    stored_orig: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    if is_signature_entry(info.filename):
                        continue
                    data = updates.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        if not info.is_dir():
                            stored_orig.add(info.filename)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for new_name in sorted(k for k in updates if k not in seen):
                    out_info = zipfile.ZipInfo(new_name, date_time=(1980, 1, 1, 0, 0, 0))
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    out_info.external_attr = 0
                    zout.writestr(out_info, updates[new_name])

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
            for sname in stored_orig:
                ci = zchk.getinfo(sname)
                if ci.compress_type != zipfile.ZIP_STORED:
                    raise ValueError(f"ZIP_STORED lost for {sname} in {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_helper(work: Path) -> tuple[str, str]:
    work.mkdir(parents=True, exist_ok=True)
    javac, java = find_java_tools()
    asm_paths = find_asm_paths()
    cp = os.pathsep.join(asm_paths)
    src = work / "KubeJSXHBH264Patcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    proc = subprocess.run([javac, "-cp", cp, "-d", str(work), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, os.pathsep.join([str(work), cp])


def run_helper(jar_path: Path, mode: str, work: Path) -> tuple[int, str, dict[str, bytes]]:
    java, cp = compile_helper(work)
    in_dir = work / f"in_{mode}"
    out_dir = work / f"out_{mode}"
    if in_dir.exists():
        shutil.rmtree(in_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        present = set(zf.namelist())
        for rel in EXISTING_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
        if ADDED_CLASS in present:
            dst = in_dir / ADDED_CLASS
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(ADDED_CLASS))

    proc = subprocess.run(
        [java, "-cp", cp, "KubeJSXHBH264Patcher", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + "\n" + proc.stderr).strip()
    updates: dict[str, bytes] = {}
    if mode == "apply" and proc.returncode == 0:
        for rel in ALL_OUTPUT_CLASSES:
            cand = out_dir / rel
            if cand.is_file():
                updates[rel] = cand.read_bytes()
    return proc.returncode, msg, updates


def verify_stored_entries(jar_path: Path) -> list[str]:
    stored: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if not info.is_dir() and info.compress_type == zipfile.ZIP_STORED:
                stored.append(info.filename)
    return stored


def cmd_check(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="kjs_xhbh_chk_") as td:
        rc, msg, _ = run_helper(jar_path, "check", Path(td))
        print(f"CHECK {jar_path.name}: rc={rc} {msg}")
        return rc


def cmd_apply(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="kjs_xhbh_app_") as td:
        rc, msg, updates = run_helper(jar_path, "apply", Path(td))
        print(f"APPLY {jar_path.name}: rc={rc} updated={len(updates)} {msg}")
        if rc != 0:
            return rc
        if updates:
            rewrite_jar_atomic_with_additions(jar_path, updates)
            verify_zip_integrity(jar_path)
        print(f"FINAL {jar_path.name}: size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
        return 0


def cmd_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="kjs_xhbh_st_") as td:
        base = Path(td)
        c1 = base / "c1.jar"
        c2 = base / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        orig_stored = verify_stored_entries(c1)

        rc1, m1, upd1 = run_helper(c1, "apply", base / "w1")
        if rc1 != 0:
            print("FAIL r1:", m1)
            return 1
        if upd1:
            rewrite_jar_atomic_with_additions(c1, upd1)
        verify_zip_integrity(c1)
        sha1 = sha256_file(c1)
        stored_ok = (verify_stored_entries(c1) == orig_stored)

        rc_chk, m_chk, _ = run_helper(c1, "check", base / "wchk")
        if rc_chk != 0:
            print("FAIL post-check:", m_chk)
            return 1

        rc2, m2, upd2 = run_helper(c1, "apply", base / "w2")
        idem = (rc2 == 0 and len(upd2) == 0 and sha256_file(c1) == sha1)

        rc3, m3, upd3 = run_helper(c2, "apply", base / "w3")
        if rc3 != 0:
            print("FAIL det:", m3)
            return 1
        if upd3:
            rewrite_jar_atomic_with_additions(c2, upd3)
        det = (sha256_file(c2) == sha1)

        # NEG test: corrupt one target class bytes -> must fail loudly
        neg_jar = base / "neg.jar"
        shutil.copy2(jar_path, neg_jar)
        rewrite_jar_atomic_with_additions(neg_jar, {EXISTING_CLASSES[0]: b"\xca\xfe\xba\xbe\x00\x00\x00\x45bad"})
        rc_neg, _, _ = run_helper(neg_jar, "apply", base / "wneg")
        neg = (rc_neg != 0)

        print(
            f"SELF_TEST r1_updated={len(upd1)} post_chk={rc_chk} "
            f"IDEM={idem} DET={det} STORED={stored_ok} ({len(orig_stored)} entries) NEG={neg} sha={sha1}"
        )
        return 0 if (idem and det and stored_ok and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", metavar="JAR_OR_DIR")
    grp.add_argument("--apply", metavar="JAR_OR_DIR")
    grp.add_argument("--self-test", dest="self_test", metavar="JAR_OR_DIR")
    args = ap.parse_args()

    target = args.check or args.apply or args.self_test
    jar_path = resolve_target(target)
    if args.check:
        return cmd_check(jar_path)
    if args.apply:
        return cmd_apply(jar_path)
    return cmd_self_test(jar_path)


if __name__ == "__main__":
    sys.exit(main())
