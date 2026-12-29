package com.latexcraft.multiplayer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.client.fbx.polish.FbxTuningCommand;
import com.latexcraft.leash.LeashCommands;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.tree.CommandNode;
import com.mojang.brigadier.tree.RootCommandNode;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.commands.CommandBox;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.PermissionProviderCheck;
import net.minecraft.server.permissions.Permissions;
import org.junit.jupiter.api.Test;

/**
 * Regression test for Minecraft 26.4's {@link CommandBox#convertNodePermissionCheck(Predicate)}.
 *
 * <p>MC 26.4 rejects raw Brigadier {@code .requires(source -> ...)} lambdas with
 * {@link UnsupportedOperationException} during server command tree construction and requires
 * {@link net.minecraft.commands.Commands#hasPermission(PermissionCheck)}
 * ({@link PermissionProviderCheck}) instead.
 */
class CommandPermissionCheckTest {

    private static final Path PROJECT_ROOT = DedicatedServerSideSafetyTest.findProjectRoot();
    private static final Path MAIN_JAVA_ROOT =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft"));

    private static final Pattern REQUIRES_CALL = Pattern.compile("\\.requires\\s*\\(([^\\r\\n;]+)");

    @Test
    void rawLambdaPredicateIsRejectedByMc264CommandBox() {
        Predicate<CommandSourceStack> rawLambda =
                source -> source.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER);
        assertThrows(
                UnsupportedOperationException.class,
                () -> CommandBox.convertNodePermissionCheck(rawLambda),
                "MC 26.4 CommandBox must reject raw lambda predicates so this test catches regressions"
        );
    }

    @Test
    void latexDimCommandUsesPermissionProviderCheckAndPassesCommandBox() {
        CommandDispatcher<CommandSourceStack> dispatcher = new CommandDispatcher<>();
        ModDimensionV2.registerCommands(dispatcher);

        CommandNode<CommandSourceStack> rootNode = dispatcher.getRoot().getChild("latexdim");
        assertNotNull(rootNode, "/latexdim command must be registered");

        PermissionProviderCheck<?> providerCheck = assertInstanceOf(
                PermissionProviderCheck.class,
                rootNode.getRequirement(),
                "/latexdim requirement must be a PermissionProviderCheck, not a raw lambda"
        );
        assertEquals(
                new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER),
                providerCheck.test(),
                "/latexdim must require COMMANDS_GAMEMASTER"
        );

        int checkedNodes = assertAllCommandNodesPassCommandBox(dispatcher.getRoot());
        assertEquals(1, checkedNodes, "Expected exactly 1 registered node (/latexdim)");
    }

    @Test
    void leashAndClientTuningCommandsPassCommandBox() {
        CommandDispatcher<CommandSourceStack> serverDispatcher = new CommandDispatcher<>();
        LeashCommands.register(serverDispatcher);
        assertNotNull(serverDispatcher.getRoot().getChild("latexcraft"), "/latexcraft leash root missing");
        assertTrue(
                assertAllCommandNodesPassCommandBox(serverDispatcher.getRoot()) >= 8,
                "Expected full /latexcraft leash command tree to be checked"
        );

        CommandDispatcher<CommandSourceStack> clientDispatcher = new CommandDispatcher<>();
        FbxTuningCommand.register(clientDispatcher);
        assertNotNull(clientDispatcher.getRoot().getChild("latexcraft"), "/latexcraft fbx root missing");
        assertTrue(
                assertAllCommandNodesPassCommandBox(clientDispatcher.getRoot()) >= 10,
                "Expected full /latexcraft fbx command tree to be checked"
        );
    }

    @Test
    void noRawLambdaRequiresPredicatesExistInMainSources() throws IOException {
        assertTrue(Files.isDirectory(MAIN_JAVA_ROOT), "Missing main Java root: " + MAIN_JAVA_ROOT);

        List<String> violations = new ArrayList<>();
        int checkedRequires = 0;

        try (Stream<Path> walk = Files.walk(MAIN_JAVA_ROOT)) {
            for (Path javaFile : walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .sorted()
                    .toList()) {
                String source = Files.readString(javaFile, StandardCharsets.UTF_8);
                Matcher matcher = REQUIRES_CALL.matcher(source);
                while (matcher.find()) {
                    checkedRequires++;
                    String argument = matcher.group(1).trim();
                    boolean allowed = argument.startsWith("Commands.hasPermission(")
                            || argument.startsWith("new PermissionProviderCheck");
                    if (!allowed || argument.contains("->")) {
                        violations.add(PROJECT_ROOT.relativize(javaFile) + " -> .requires(" + argument);
                    }
                }
            }
        }

        assertTrue(checkedRequires >= 1, "Expected at least /latexdim .requires(...) to be audited");
        assertTrue(
                violations.isEmpty(),
                "Found Brigadier .requires(...) calls incompatible with MC 26.4 CommandBox: " + violations
        );
    }

    private static int assertAllCommandNodesPassCommandBox(CommandNode<CommandSourceStack> node) {
        int checked = 0;
        if (!(node instanceof RootCommandNode<?>)) {
            assertNotNull(
                    CommandBox.convertNodePermissionCheck(node.getRequirement()),
                    "CommandBox.convertNodePermissionCheck returned null for node: " + node.getName()
            );
            checked++;
        }
        for (CommandNode<CommandSourceStack> child : node.getChildren()) {
            checked += assertAllCommandNodesPassCommandBox(child);
        }
        return checked;
    }
}
