import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.tree.analysis.Frame;
import org.objectweb.asm.tree.analysis.SourceInterpreter;
import org.objectweb.asm.tree.analysis.SourceValue;

/**
 * Finds the text calls that can get a color without alpha and gives them one. The Python script of the same patch
 * explains why and starts this program: GuiTextAlpha &lt;output folder&gt; &lt;jar&gt;...
 *
 * <p>A color can come from a constant, but also from a field, a parameter or another method. The program starts at the
 * text calls and follows the color backwards through all jars until no new source turns up.
 */
public final class GuiTextAlpha implements Opcodes {
    private static final String GRAPHICS = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String FONT = "net/minecraft/client/gui/Font";
    private static final String SUBMIT_TEXT = "(Lcom/mojang/blaze3d/vertex/PoseStack;FF"
            + "Lnet/minecraft/util/FormattedCharSequence;ZLnet/minecraft/client/gui/Font$DisplayMode;IIII)V";

    /** Where a color comes from. noAlpha: a constant without alpha. computed: something this program can't follow. */
    private record Color(boolean noAlpha, Set<Source> sources, boolean computed) {
    }

    /** A field (parameter -1, no descriptor), the result of a method (-1) or the parameter in this local variable. */
    private record Source(String owner, String name, String descriptor, int parameter) {
        String member() {
            return owner + "." + name + descriptor;
        }
    }

    /** A text call: the number-th one in the class. */
    private record TextCall(String jar, String className, int number, Color color) {
    }

    private interface ClassVisitor {
        void visit(String jar, String entry, byte[] bytes) throws IOException;
    }

    private static final class FollowCopies extends SourceInterpreter {
        FollowCopies() {
            super(ASM9);
        }

        @Override
        public SourceValue copyOperation(AbstractInsnNode instruction, SourceValue value) {
            return value.insns.isEmpty() ? super.copyOperation(instruction, value) : value;
        }
    }

    private final List<Path> jars;
    private final Queue<TextCall> calls = new ConcurrentLinkedQueue<>();
    private final Map<Source, Queue<Color>> origins = new ConcurrentHashMap<>();

    private GuiTextAlpha(List<Path> jars) {
        this.jars = jars;
    }

    public static void main(String[] args) throws IOException {
        new GuiTextAlpha(Arrays.stream(args).skip(1).map(Path::of).toList()).run(Path.of(args[0]));
    }

    private void run(Path output) throws IOException {
        forEachClass((jar, entry, bytes) -> findCalls(jar, bytes));
        Set<Source> known = new HashSet<>();
        Set<Source> next = new HashSet<>();
        calls.forEach(call -> next.addAll(call.color().sources()));
        while (!next.isEmpty()) {
            Set<Source> wanted = Set.copyOf(next);
            known.addAll(wanted);
            Set<String> names = new HashSet<>();
            Set<String> owners = new HashSet<>();
            wanted.forEach(source -> {
                names.add(source.member());
                owners.add(source.owner());
            });
            forEachClass((jar, entry, bytes) -> findOrigins(bytes, wanted, owners, names));
            next.clear();
            wanted.forEach(source -> origins.getOrDefault(source, new ArrayDeque<>())
                    .forEach(color -> next.addAll(color.sources())));
            next.removeAll(known);
        }

        Map<String, Map<String, Set<Integer>>> pending = new TreeMap<>();
        for (TextCall call : calls) {
            if (canMissAlpha(call.color())) {
                pending.computeIfAbsent(call.jar(), key -> new TreeMap<>())
                        .computeIfAbsent(call.className(), key -> new HashSet<>()).add(call.number());
            }
        }
        forEachClass((jar, entry, bytes) -> {
            Map<String, Set<Integer>> classes = pending.get(jar);
            if (classes != null && entry.endsWith(".class")) {
                Set<Integer> numbers = classes.get(new ClassReader(bytes).getClassName());
                if (numbers != null) {
                    Path file = output.resolve(jar.replace("!", ".nested/")).resolve(entry);
                    Files.createDirectories(file.getParent());
                    Files.write(file, patch(bytes, numbers));
                }
            }
        });
        pending.forEach((jar, classes) -> System.out.println("PENDING\t" + jar + "\t" + classes.size() + "\t"
                + classes.values().stream().mapToInt(Set::size).sum()));
    }

    // ---------------------------------------------------------------- reading the jars

    private void forEachClass(ClassVisitor visitor) throws IOException {
        List<IOException> errors = Collections.synchronizedList(new ArrayList<>());
        jars.parallelStream().forEach(jar -> {
            try (InputStream in = Files.newInputStream(jar)) {
                readJar(jar.getFileName().toString(), in, visitor);
            } catch (IOException e) {
                errors.add(new IOException(jar + ": " + e.getMessage(), e));
            }
        });
        if (!errors.isEmpty()) {
            throw errors.getFirst();
        }
    }

    private static void readJar(String jar, InputStream in, ClassVisitor visitor) throws IOException {
        ZipInputStream zip = new ZipInputStream(in);
        for (ZipEntry entry = zip.getNextEntry(); entry != null; entry = zip.getNextEntry()) {
            String name = entry.getName();
            if (name.endsWith(".class") && !name.startsWith("META-INF/") && !name.startsWith("net/minecraft/")
                    && !name.endsWith("module-info.class")) {
                visitor.visit(jar, name, zip.readAllBytes());
            } else if (name.endsWith(".jar") && !jar.contains("!")) {
                readJar(jar + "!" + name, new ByteArrayInputStream(zip.readAllBytes()), visitor);
            }
        }
    }

    // ---------------------------------------------------------------- following the color

    /** Returns how many arguments come after the color, or -1 if the call draws no text. */
    private static int argumentsAfterColor(MethodInsnNode call) {
        if (call.owner.equals(GRAPHICS)) {
            return switch (call.name) {
                case "text", "textWithWordWrap" -> call.desc.contains("Z)") ? 1 : 0;
                case "centeredText", "textWithBackdrop" -> 0;
                default -> -1;
            };
        }
        if (call.name.equals("submitText") && call.desc.equals(SUBMIT_TEXT)) {
            return 2; // background and outline
        }
        if (call.owner.equals(FONT) && call.name.equals("prepareText")) {
            return call.desc.contains("IZZI)") ? 3 : 2;
        }
        return call.owner.equals(FONT) && call.name.equals("prepare8xTextOutline") ? 0 : -1;
    }

    private void findCalls(String jar, byte[] bytes) {
        String text = new String(bytes, StandardCharsets.ISO_8859_1);
        if (!text.contains(GRAPHICS) && !text.contains("submitText") && !text.contains(FONT)) {
            return;
        }
        ClassNode node = read(bytes, ClassReader.SKIP_FRAMES);
        int number = 0;
        for (MethodNode method : node.methods) {
            Frame<SourceValue>[] frames = null;
            for (AbstractInsnNode instruction : method.instructions) {
                if (instruction instanceof MethodInsnNode call && argumentsAfterColor(call) >= 0) {
                    frames = frames == null ? analyze(node, method) : frames;
                    Frame<SourceValue> frame = frames[method.instructions.indexOf(instruction)];
                    if (frame != null) {
                        Color color = color(node, method, fromTop(frame, argumentsAfterColor(call)));
                        calls.add(new TextCall(jar, node.name, number, color));
                    }
                    number++;
                }
            }
        }
    }

    private void findOrigins(byte[] bytes, Set<Source> wanted, Set<String> owners, Set<String> names) {
        ClassReader reader = new ClassReader(bytes);
        if (!owners.contains(reader.getClassName()) && !mentions(reader, owners)) {
            return;
        }
        ClassNode node = read(bytes, ClassReader.SKIP_FRAMES);
        for (FieldNode field : node.fields) {
            Source source = new Source(node.name, field.name, "", -1);
            if (field.value instanceof Integer value && wanted.contains(source)) {
                add(source, new Color(value >>> 24 == 0, Set.of(), false));
            }
        }
        for (MethodNode method : node.methods) {
            Source result = new Source(node.name, method.name, method.desc, -1);
            boolean returns = wanted.contains(result);
            Frame<SourceValue>[] frames = null;
            for (AbstractInsnNode instruction : method.instructions) {
                boolean useful = switch (instruction) {
                    case MethodInsnNode call -> names.contains(call.owner + "." + call.name + call.desc);
                    case FieldInsnNode field -> (field.getOpcode() == PUTFIELD || field.getOpcode() == PUTSTATIC)
                            && names.contains(field.owner + "." + field.name);
                    default -> returns && instruction.getOpcode() == IRETURN;
                };
                if (!useful) {
                    continue;
                }
                frames = frames == null ? analyze(node, method) : frames;
                Frame<SourceValue> frame = frames[method.instructions.indexOf(instruction)];
                if (frame == null) {
                    continue;
                }
                if (instruction instanceof FieldInsnNode field) {
                    add(new Source(field.owner, field.name, "", -1), color(node, method, fromTop(frame, 0)));
                } else if (instruction instanceof MethodInsnNode call) {
                    Type[] types = Type.getArgumentTypes(call.desc);
                    int variable = call.getOpcode() == INVOKESTATIC ? 0 : 1;
                    for (int i = 0; i < types.length; i++) {
                        Source parameter = new Source(call.owner, call.name, call.desc, variable);
                        if (wanted.contains(parameter)) {
                            add(parameter, color(node, method, fromTop(frame, types.length - 1 - i)));
                        }
                        variable += types[i].getSize();
                    }
                } else {
                    add(result, color(node, method, fromTop(frame, 0)));
                }
            }
        }
    }

    private void add(Source source, Color color) {
        origins.computeIfAbsent(source, key -> new ConcurrentLinkedQueue<>()).add(color);
    }

    private static Color color(ClassNode owner, MethodNode method, SourceValue value) {
        boolean noAlpha = false;
        boolean computed = value.insns.isEmpty();
        Set<Source> sources = new HashSet<>();
        int parameters = Type.getArgumentsAndReturnSizes(method.desc) >> 2;
        if ((method.access & ACC_STATIC) != 0) {
            parameters--;
        }
        for (AbstractInsnNode origin : value.insns) {
            Integer constant = constant(origin);
            if (constant != null) {
                noAlpha |= constant >>> 24 == 0;
            } else if (origin instanceof MethodInsnNode call && call.desc.endsWith(")I")
                    && !call.owner.startsWith("net/minecraft/") && !call.owner.startsWith("java/")) {
                sources.add(new Source(call.owner, call.name, call.desc, -1));
            } else if (origin instanceof FieldInsnNode field && field.desc.equals("I")) {
                sources.add(new Source(field.owner, field.name, "", -1));
            } else if (origin instanceof VarInsnNode variable && variable.getOpcode() == ILOAD
                    && variable.var < parameters) {
                sources.add(new Source(owner.name, method.name, method.desc, variable.var));
            } else {
                computed = true;
            }
        }
        return new Color(noAlpha, sources, computed);
    }

    private static Integer constant(AbstractInsnNode instruction) {
        int opcode = instruction.getOpcode();
        if (opcode >= ICONST_M1 && opcode <= ICONST_5) {
            return opcode - ICONST_0;
        }
        if (instruction instanceof IntInsnNode number && opcode != NEWARRAY) {
            return number.operand;
        }
        return instruction instanceof LdcInsnNode ldc && ldc.cst instanceof Integer value ? value : null;
    }

    private boolean canMissAlpha(Color start) {
        Set<Source> seen = new HashSet<>();
        Queue<Color> open = new ArrayDeque<>(List.of(start));
        while (!open.isEmpty()) {
            Color color = open.remove();
            if (color.noAlpha()) {
                return true;
            }
            for (Source source : color.sources()) {
                if (seen.add(source) && !addsAlpha(source)) {
                    open.addAll(origins.getOrDefault(source, new ArrayDeque<>()));
                }
            }
        }
        return false;
    }

    /** Tells whether a method returns its parameter in one case and a computed color in another, as in withAlpha(int). */
    private boolean addsAlpha(Source source) {
        if (source.descriptor().isEmpty() || source.parameter() >= 0) {
            return false;
        }
        Queue<Color> results = origins.getOrDefault(source, new ArrayDeque<>());
        return results.stream().anyMatch(Color::computed)
                && results.stream().flatMap(color -> color.sources().stream()).anyMatch(from -> from.parameter() >= 0);
    }

    // ---------------------------------------------------------------- changing the calls

    /** Puts "color | (alpha == 0 ? 0xFF000000 : 0)" before the calls, without a jump, so the frames stay valid. */
    private static byte[] patch(byte[] bytes, Set<Integer> numbers) {
        ClassNode node = read(bytes, 0);
        int number = 0;
        for (MethodNode method : node.methods) {
            boolean changed = false;
            for (AbstractInsnNode instruction : method.instructions.toArray()) {
                if (instruction instanceof MethodInsnNode call && argumentsAfterColor(call) >= 0
                        && numbers.contains(number++)) {
                    InsnList code = new InsnList();
                    int after = argumentsAfterColor(call);
                    int variable = method.maxLocals;
                    method.maxLocals += after;
                    for (int i = 0; i < after; i++) {
                        code.add(new VarInsnNode(ISTORE, variable + i));
                    }
                    code.add(new InsnNode(DUP));
                    code.add(new IntInsnNode(BIPUSH, 24));
                    code.add(new InsnNode(IUSHR));
                    code.add(new InsnNode(ICONST_1));
                    code.add(new InsnNode(ISUB));
                    code.add(new IntInsnNode(BIPUSH, 31));
                    code.add(new InsnNode(ISHR));
                    code.add(new IntInsnNode(BIPUSH, 24));
                    code.add(new InsnNode(ISHL));
                    code.add(new InsnNode(IOR));
                    for (int i = after - 1; i >= 0; i--) {
                        code.add(new VarInsnNode(ILOAD, variable + i));
                    }
                    method.instructions.insertBefore(instruction, code);
                    changed = true;
                }
            }
            if (changed) {
                method.maxStack += 2;
                try {
                    new Analyzer<>(new BasicVerifier()).analyze(node.name, method);
                } catch (AnalyzerException e) {
                    throw new IllegalStateException(node.name + "." + method.name, e);
                }
            }
        }
        ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        node.accept(writer);
        return writer.toByteArray();
    }

    // ---------------------------------------------------------------- helpers

    private static ClassNode read(byte[] bytes, int options) {
        ClassNode node = new ClassNode();
        new ClassReader(bytes).accept(node, options);
        return node;
    }

    private static Frame<SourceValue>[] analyze(ClassNode owner, MethodNode method) {
        try {
            return new Analyzer<>(new FollowCopies()).analyze(owner.name, method);
        } catch (AnalyzerException e) {
            throw new IllegalStateException(owner.name + "." + method.name, e);
        }
    }

    private static SourceValue fromTop(Frame<SourceValue> frame, int depth) {
        return frame.getStack(frame.getStackSize() - 1 - depth);
    }

    /** Tells whether the constant pool has one of these class names, without reading the methods. */
    private static boolean mentions(ClassReader reader, Set<String> owners) {
        char[] buffer = new char[reader.getMaxStringLength()];
        for (int i = 1; i < reader.getItemCount(); i++) {
            int offset = reader.getItem(i);
            if (offset != 0 && reader.readByte(offset - 1) == 7 && owners.contains(reader.readUTF8(offset, buffer))) {
                return true;
            }
        }
        return false;
    }
}
