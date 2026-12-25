package com.oalgocraft.core.commands;

import com.mojang.brigadier.context.CommandContext;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.mojang.brigadier.suggestion.SuggestionProvider;
import com.mojang.brigadier.suggestion.Suggestions;
import com.mojang.brigadier.suggestion.SuggestionsBuilder;
import net.minecraft.commands.suggestions.CustomSuggestion;
import net.minecraft.commands.suggestions.SerializableCustomSuggestion;
import net.minecraft.commands.suggestions.ServerOnlyCustomSuggestion;
import net.minecraft.commands.suggestions.SuggestLiteralString;
import net.minecraft.commands.suggestions.SuggestionContext;
import net.minecraft.server.MinecraftServer;

import java.util.List;
import java.util.Objects;
import java.util.concurrent.CompletableFuture;

/**
 * Adapts legacy raw Brigadier {@link SuggestionProvider} lambdas (from mods that have not yet
 * migrated to MC 26.4's sealed {@link CustomSuggestion} hierarchy) into a {@link ServerOnlyCustomSuggestion}
 * (the {@code non-sealed} subinterface of {@link CustomSuggestion}).
 *
 * <p>Both {@code generate} overloads delegate straight to the underlying {@link SuggestionProvider}
 * without calling {@link SuggestionContext#server()}, and {@link #serializable()} returns an empty
 * {@link SuggestLiteralString} (safe against codec casts and avoiding {@code AskServer.TYPE}, which
 * would reroute through {@code ClientCommandHandler}'s {@code ClientCommandSourceStack} dispatcher).
 */
public final class LegacySuggestionAdapter implements ServerOnlyCustomSuggestion {
    public static final SerializableCustomSuggestion EMPTY = new SuggestLiteralString(List.of());

    private final SuggestionProvider<?> delegate;

    private LegacySuggestionAdapter(SuggestionProvider<?> delegate) {
        this.delegate = Objects.requireNonNull(delegate, "delegate");
    }

    public static CustomSuggestion wrap(SuggestionProvider<?> provider) {
        if (provider == null) {
            return null;
        }
        if (provider instanceof CustomSuggestion.BrigadierWrapper<?> wrapper) {
            return wrapper.suggestion();
        }
        if (provider instanceof CustomSuggestion custom) {
            return custom;
        }
        return new LegacySuggestionAdapter(provider);
    }

    public static <T> CustomSuggestion.BrigadierWrapper<T> wrapToBrigadier(SuggestionProvider<?> provider) {
        CustomSuggestion wrapped = wrap(provider);
        return new CustomSuggestion.BrigadierWrapper<>(wrapped != null ? wrapped : EMPTY);
    }

    private static final java.util.Set<Class<?>> WARNED_CCE_CLASSES =
            java.util.concurrent.ConcurrentHashMap.newKeySet();

    @SuppressWarnings({"unchecked", "rawtypes"})
    @Override
    public CompletableFuture<Suggestions> generate(
            CommandContext<? extends SuggestionContext> context,
            SuggestionsBuilder builder
    ) throws CommandSyntaxException {
        try {
            return ((SuggestionProvider) delegate).getSuggestions(context, builder);
        } catch (ClassCastException e) {
            if (WARNED_CCE_CLASSES.add(delegate.getClass())) {
                com.oalgocraft.core.OalgoCraft.LOG.warn(
                        "[oalgocraft] legacy SuggestionProvider {} threw ClassCastException under MC 26.4 SuggestionContext; returning empty suggestions",
                        delegate.getClass().getName(), e);
            }
            return Suggestions.empty();
        }
    }

    @Override
    public CompletableFuture<Suggestions> generate(
            MinecraftServer server,
            CommandContext<? extends SuggestionContext> context,
            SuggestionsBuilder builder
    ) throws CommandSyntaxException {
        return generate(context, builder);
    }

    @Override
    public SerializableCustomSuggestion serializable() {
        return EMPTY;
    }
}
