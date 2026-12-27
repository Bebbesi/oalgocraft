#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for sable-neoforge-26.4-2.0.7.jar (bundled Veil 4.4.1).

Fixes four confirmed GLSL codegen bugs in `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`:
  1. Forward-declaration NPE & corrupt braces:
     - `NativeGlslTreeWriter.visitFunction(GlslFunctionNode)` unconditionally called
       `node.visit(this.visitor.indent())` (throwing `NullPointerException: this.body is null`
       in `GlslFunctionNode.visit:37`) and `visitFunctionDeclarationEnd(node)` (emitting `}`).
     - `NativeGlslNodeWriter.visitFunctionDeclaration(GlslFunctionNode)` emitted ` {\n;\n`
       before checking `node.getBody() == null`.
     - Guarded both so forward declarations emit `<header>;\n` cleanly (fixes Flywheel's
       `assets/flywheel/flywheel/internal/api_impl.glsl` and raw Distant Horizons
       `fog/blaze/frag.fsh`).
  2. Standalone unary statement semicolon/indent/newline drop:
     - `NativeGlslNodeWriter.visitUnary(GlslUnaryNode)` omitted `addIndent()` and
       `accept("", false, true)` when `!this.forceInline`, turning `i++; ++i; i--; --i;`
       into `i++++ii----i` and `s.x++;` into `s.x++}`.
     - Expression contexts in `NativeGlslNodeWriter` all pass `inline()` (`forceInline=true`),
       so guarding on `!this.forceInline` fixes statements without altering expressions.
  3. `do { ... } while (cond);` mis-emitted as `while (cond) { ... }`:
     - `NativeGlslNodeWriter.visitWhileLoop` / `visitWhileLoopEnd` ignored
       `GlslWhileLoopNode.getLoopType() == GlslWhileLoopNode.Type.DO`.
  4. `NativeGlslNodeWriter.trimSemicolon()` missing empty-`StringBuilder` check
     (preventing `StringIndexOutOfBoundsException` when `builder.length() == 0`) and
     void `return` emitting `return\n;\n` instead of `return;\n`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` with explicit `F_NEW`
stack-map frames, verified with `CheckClassAdapter` and `BasicVerifier`. Preserves original
ZIP order, attributes, dates, and compression types inside both Veil and Sable JARs (atomic
replacement).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

SABLE_GLOB = "sable-neoforge-*.jar"
VEIL_ENTRY = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar"
TREE_WRITER_CLASS = "foundry/veil/impl/client/render/shader/processor/NativeGlslTreeWriter.class"
NODE_WRITER_CLASS = "foundry/veil/impl/client/render/shader/processor/NativeGlslNodeWriter.class"
FIXED_ZIP_TIME = (2025, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchVeilGlslWriter {
    static final String TREE = "foundry/veil/impl/client/render/shader/processor/NativeGlslTreeWriter";
    static final String NODE = "foundry/veil/impl/client/render/shader/processor/NativeGlslNodeWriter";
    static final String FUNC = "io/github/ocelot/glslprocessor/api/node/function/GlslFunctionNode";
    static final String FUNC_HEADER = "io/github/ocelot/glslprocessor/api/grammar/GlslFunctionHeader";
    static final String NODE_LIST = "io/github/ocelot/glslprocessor/api/node/GlslNodeList";
    static final String GLSL_NODE = "io/github/ocelot/glslprocessor/api/node/GlslNode";
    static final String NODE_VISITOR = "io/github/ocelot/glslprocessor/api/visitor/GlslNodeVisitor";
    static final String WHILE = "io/github/ocelot/glslprocessor/api/node/branch/GlslWhileLoopNode";
    static final String WHILE_TYPE = WHILE + "$Type";
    static final String UNARY = "io/github/ocelot/glslprocessor/api/node/expression/GlslUnaryNode";
    static final String RETURN_NODE = "io/github/ocelot/glslprocessor/api/node/branch/GlslReturnNode";
    static final String SB = "java/lang/StringBuilder";
    static final String CHARSEQ = "java/lang/CharSequence";

    static final String VISIT_FUNC_DESC = "(L" + FUNC + ";)L" + NODE_VISITOR + ";";
    static final String VISIT_WHILE_DESC = "(L" + WHILE + ";)L" + NODE_VISITOR + ";";
    static final String VISIT_WHILE_END_DESC = "(L" + WHILE + ";)V";
    static final String VISIT_UNARY_DESC = "(L" + UNARY + ";)V";
    static final String VISIT_RETURN_DESC = "(L" + RETURN_NODE + ";)V";
    static final String ACCEPT_DESC = "(" + "L" + CHARSEQ + ";ZZ)V";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean callsMethod(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n : m.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasVoidReturnSkipNewline(MethodNode m) {
        for (AbstractInsnNode n : m.instructions) {
            if (n instanceof LdcInsnNode l && "return".equals(l.cst)) {
                AbstractInsnNode a = l.getNext();
                AbstractInsnNode b = a != null ? a.getNext() : null;
                AbstractInsnNode c = b != null ? b.getNext() : null;
                if (a != null && b != null && c instanceof MethodInsnNode mi
                        && mi.owner.equals(NODE) && mi.name.equals("accept") && mi.desc.equals(ACCEPT_DESC)) {
                    return a.getOpcode() == Opcodes.ICONST_1 && b.getOpcode() == Opcodes.ICONST_0;
                }
            }
        }
        return false;
    }

    static boolean isTreePatched(ClassNode cn) {
        MethodNode m = findMethod(cn, "visitFunction", VISIT_FUNC_DESC);
        return callsMethod(m, FUNC, "getBody", "()L" + NODE_LIST + ";");
    }

    static boolean isNodePatched(ClassNode cn) {
        MethodNode decl = findMethod(cn, "visitFunctionDeclaration", VISIT_FUNC_DESC);
        boolean declOk = false;
        boolean sawBodyCheck = false;
        boolean sawOpenBrace = false;
        for (AbstractInsnNode n : decl.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(FUNC) && mi.name.equals("getBody")) {
                if (!sawOpenBrace) sawBodyCheck = true;
            }
            if (n instanceof LdcInsnNode l && " {".equals(l.cst)) {
                sawOpenBrace = true;
                declOk = sawBodyCheck;
            }
        }
        MethodNode trim = findMethod(cn, "trimSemicolon", "()V");
        boolean trimOk = callsMethod(trim, SB, "charAt", "(I)C");
        MethodNode ret = findMethod(cn, "visitReturn", VISIT_RETURN_DESC);
        boolean retOk = hasVoidReturnSkipNewline(ret);
        MethodNode unary = findMethod(cn, "visitUnary", VISIT_UNARY_DESC);
        boolean unaryOk = callsMethod(unary, NODE, "addIndent", "()V")
                && callsMethod(unary, NODE, "accept", ACCEPT_DESC);
        MethodNode wl = findMethod(cn, "visitWhileLoop", VISIT_WHILE_DESC);
        boolean wlOk = callsMethod(wl, WHILE, "getLoopType", "()L" + WHILE_TYPE + ";");
        MethodNode wle = findMethod(cn, "visitWhileLoopEnd", VISIT_WHILE_END_DESC);
        boolean wleOk = callsMethod(wle, WHILE, "getLoopType", "()L" + WHILE_TYPE + ";");
        return declOk && trimOk && retOk && unaryOk && wlOk && wleOk;
    }

    static boolean patchTree(ClassNode cn) {
        if (isTreePatched(cn)) return false;
        MethodNode m = findMethod(cn, "visitFunction", VISIT_FUNC_DESC);
        InsnList insns = m.instructions;
        AbstractInsnNode callVisit = null;
        AbstractInsnNode callEnd = null;
        for (AbstractInsnNode n : insns) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(FUNC) && mi.name.equals("visit")
                    && mi.desc.equals("(L" + NODE_VISITOR + ";)V")) {
                callVisit = n;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals(NODE)
                    && mi.name.equals("visitFunctionDeclarationEnd") && mi.desc.equals("(L" + FUNC + ";)V")) {
                callEnd = n;
            }
        }
        if (callVisit == null || callEnd == null) {
            throw new IllegalStateException("Unexpected NativeGlslTreeWriter.visitFunction bytecode");
        }
        // Find the `aload_1` that starts `node.visit(this.visitor.indent());`
        AbstractInsnNode visitStart = callVisit;
        while (visitStart != null && !(visitStart instanceof VarInsnNode v
                && v.getOpcode() == Opcodes.ALOAD && v.var == 1)) {
            visitStart = visitStart.getPrevious();
        }
        if (visitStart == null) {
            throw new IllegalStateException("Could not find start of node.visit(...) in visitFunction");
        }
        LabelNode skipBody = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FUNC, "getBody", "()L" + NODE_LIST + ";", false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, skipBody));
        insns.insertBefore(visitStart, guard);

        InsnList after = new InsnList();
        after.add(skipBody);
        after.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[] { TREE, FUNC, "java/lang/String" }, 0, new Object[0]));
        insns.insert(callEnd, after);

        m.maxStack = Math.max(m.maxStack, 3);
        m.maxLocals = Math.max(m.maxLocals, 3);
        return true;
    }

    static boolean patchNode(ClassNode cn) {
        if (isNodePatched(cn)) return false;

        // 1. visitFunctionDeclaration: check getBody() == null BEFORE appending " {"
        MethodNode decl = findMethod(cn, "visitFunctionDeclaration", VISIT_FUNC_DESC);
        decl.instructions.clear();
        decl.tryCatchBlocks.clear();
        decl.localVariables = null;
        LabelNode hasBody = new LabelNode();
        InsnList di = decl.instructions;
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new VarInsnNode(Opcodes.ALOAD, 1));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FUNC, "getHeader", "()L" + FUNC_HEADER + ";", false));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "visitFunctionHeader", "(L" + FUNC_HEADER + ";)V", false));
        di.add(new VarInsnNode(Opcodes.ALOAD, 1));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FUNC, "getBody", "()L" + NODE_LIST + ";", false));
        di.add(new JumpInsnNode(Opcodes.IFNONNULL, hasBody));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new LdcInsnNode(""));
        di.add(new InsnNode(Opcodes.ICONST_0));
        di.add(new InsnNode(Opcodes.ICONST_1));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "accept", ACCEPT_DESC, false));
        di.add(new InsnNode(Opcodes.ACONST_NULL));
        di.add(new InsnNode(Opcodes.ARETURN));
        di.add(hasBody);
        di.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { NODE, FUNC }, 0, new Object[0]));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new LdcInsnNode(" {"));
        di.add(new InsnNode(Opcodes.ICONST_0));
        di.add(new InsnNode(Opcodes.ICONST_0));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "accept", ACCEPT_DESC, false));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "indent", "()L" + NODE + ";", false));
        di.add(new InsnNode(Opcodes.ARETURN));
        decl.maxStack = 4;
        decl.maxLocals = 2;

        // 2. trimSemicolon: guard empty StringBuilder
        MethodNode trim = findMethod(cn, "trimSemicolon", "()V");
        trim.instructions.clear();
        trim.tryCatchBlocks.clear();
        trim.localVariables = null;
        LabelNode trimDone = new LabelNode();
        InsnList ti = trim.instructions;
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "builder", "L" + SB + ";"));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "length", "()I", false));
        ti.add(new InsnNode(Opcodes.DUP));
        ti.add(new JumpInsnNode(Opcodes.IFLE, trimDone));
        ti.add(new InsnNode(Opcodes.ICONST_1));
        ti.add(new InsnNode(Opcodes.ISUB));
        ti.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "builder", "L" + SB + ";"));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "charAt", "(I)C", false));
        ti.add(new org.objectweb.asm.tree.IntInsnNode(Opcodes.BIPUSH, 59));
        LabelNode trimRet = new LabelNode();
        ti.add(new JumpInsnNode(Opcodes.IF_ICMPNE, trimRet));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "builder", "L" + SB + ";"));
        ti.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "deleteCharAt", "(I)L" + SB + ";", false));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(trimRet);
        ti.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { NODE, Opcodes.INTEGER }, 0, new Object[0]));
        ti.add(new InsnNode(Opcodes.RETURN));
        ti.add(trimDone);
        ti.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { NODE }, 1, new Object[] { Opcodes.INTEGER }));
        ti.add(new InsnNode(Opcodes.POP));
        ti.add(new InsnNode(Opcodes.RETURN));
        trim.maxStack = 2;
        trim.maxLocals = 2;

        // 3. visitReturn: emit "return;\n" instead of "return\n;\n" for void return
        MethodNode ret = findMethod(cn, "visitReturn", VISIT_RETURN_DESC);
        boolean patchedRet = false;
        for (AbstractInsnNode n : ret.instructions) {
            if (n instanceof LdcInsnNode l && "return".equals(l.cst)) {
                AbstractInsnNode a = l.getNext();
                AbstractInsnNode b = a != null ? a.getNext() : null;
                AbstractInsnNode c = b != null ? b.getNext() : null;
                if (a != null && a.getOpcode() == Opcodes.ICONST_0 && b != null && b.getOpcode() == Opcodes.ICONST_0
                        && c instanceof MethodInsnNode mi && mi.owner.equals(NODE) && mi.name.equals("accept")) {
                    ret.instructions.set(a, new InsnNode(Opcodes.ICONST_1));
                    patchedRet = true;
                    break;
                }
            }
        }
        if (!patchedRet) {
            throw new IllegalStateException("Could not find void return accept(\"return\", false, false)");
        }

        // 4. visitUnary: addIndent() before and accept("", false, true) after when !this.forceInline
        MethodNode unary = findMethod(cn, "visitUnary", VISIT_UNARY_DESC);
        if (!callsMethod(unary, NODE, "addIndent", "()V")) {
            // Find the single RETURN instruction
            AbstractInsnNode retInsn = null;
            for (AbstractInsnNode n : unary.instructions) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    if (retInsn != null) {
                        throw new IllegalStateException("Expected single RETURN in visitUnary");
                    }
                    retInsn = n;
                }
            }
            if (retInsn == null) {
                throw new IllegalStateException("Missing RETURN in visitUnary");
            }
            LabelNode afterIndent = new LabelNode();
            InsnList head = new InsnList();
            head.add(new VarInsnNode(Opcodes.ALOAD, 0));
            head.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "forceInline", "Z"));
            head.add(new JumpInsnNode(Opcodes.IFNE, afterIndent));
            head.add(new VarInsnNode(Opcodes.ALOAD, 0));
            head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "addIndent", "()V", false));
            head.add(afterIndent);
            head.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { NODE, UNARY }, 0, new Object[0]));
            unary.instructions.insert(head);

            // Insert trailing semicolon/newline before RETURN (preserve jump targets into retInsn's label!)
            LabelNode skipSemi = new LabelNode();
            InsnList tail = new InsnList();
            tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tail.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "forceInline", "Z"));
            tail.add(new JumpInsnNode(Opcodes.IFNE, skipSemi));
            tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
            tail.add(new LdcInsnNode(""));
            tail.add(new InsnNode(Opcodes.ICONST_0));
            tail.add(new InsnNode(Opcodes.ICONST_1));
            tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "accept", ACCEPT_DESC, false));
            tail.add(skipSemi);
            tail.add(new FrameNode(Opcodes.F_NEW, 4,
                    new Object[] { NODE, UNARY, UNARY + "$Operand", GLSL_NODE },
                    0, new Object[0]));
            unary.instructions.insertBefore(retInsn, tail);
            unary.maxStack = Math.max(unary.maxStack, 4);
            unary.maxLocals = Math.max(unary.maxLocals, 5);
        }

        // 5. visitWhileLoop: handle GlslWhileLoopNode.Type.DO -> "do {"
        MethodNode wl = findMethod(cn, "visitWhileLoop", VISIT_WHILE_DESC);
        if (!callsMethod(wl, WHILE, "getLoopType", "()L" + WHILE_TYPE + ";")) {
            LabelNode normalWhile = new LabelNode();
            InsnList wli = new InsnList();
            wli.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WHILE, "getLoopType", "()L" + WHILE_TYPE + ";", false));
            wli.add(new FieldInsnNode(Opcodes.GETSTATIC, WHILE_TYPE, "DO", "L" + WHILE_TYPE + ";"));
            wli.add(new JumpInsnNode(Opcodes.IF_ACMPNE, normalWhile));
            wli.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "addIndent", "()V", false));
            wli.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wli.add(new LdcInsnNode("do {"));
            wli.add(new InsnNode(Opcodes.ICONST_0));
            wli.add(new InsnNode(Opcodes.ICONST_0));
            wli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "accept", ACCEPT_DESC, false));
            wli.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "indent", "()L" + NODE + ";", false));
            wli.add(new InsnNode(Opcodes.ARETURN));
            wli.add(normalWhile);
            wli.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { NODE, WHILE }, 0, new Object[0]));
            wl.instructions.insert(wli);
            wl.maxStack = Math.max(wl.maxStack, 4);
        }

        // 6. visitWhileLoopEnd: handle GlslWhileLoopNode.Type.DO -> "<base>} while(<cond>);\n"
        MethodNode wle = findMethod(cn, "visitWhileLoopEnd", VISIT_WHILE_END_DESC);
        wle.instructions.clear();
        wle.tryCatchBlocks.clear();
        wle.localVariables = null;
        LabelNode normalEnd = new LabelNode();
        InsnList ei = wle.instructions;
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WHILE, "getLoopType", "()L" + WHILE_TYPE + ";", false));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, WHILE_TYPE, "DO", "L" + WHILE_TYPE + ";"));
        ei.add(new JumpInsnNode(Opcodes.IF_ACMPNE, normalEnd));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "builder", "L" + SB + ";"));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new FieldInsnNode(Opcodes.GETFIELD, NODE, "base", "Ljava/lang/String;"));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)L" + SB + ";", false));
        ei.add(new LdcInsnNode("} while("));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(Ljava/lang/String;)L" + SB + ";", false));
        ei.add(new InsnNode(Opcodes.POP));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WHILE, "getCondition", "()L" + GLSL_NODE + ";", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "inline", "()L" + NODE + ";", false));
        ei.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, GLSL_NODE, "visit", "(L" + NODE_VISITOR + ";)V", true));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "trimSemicolon", "()V", false));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new LdcInsnNode(")"));
        ei.add(new InsnNode(Opcodes.ICONST_0));
        ei.add(new InsnNode(Opcodes.ICONST_1));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "accept", ACCEPT_DESC, false));
        ei.add(new InsnNode(Opcodes.RETURN));
        ei.add(normalEnd);
        ei.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { NODE, WHILE }, 0, new Object[0]));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE, "acceptClosing", "()V", false));
        ei.add(new InsnNode(Opcodes.RETURN));
        wle.maxStack = 4;
        wle.maxLocals = 2;

        return true;
    }

    static byte[] writeAndVerify(ClassNode cn, ClassLoader loader) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), loader, false, new PrintWriter(sw));
        String err = sw.toString();
        if (!err.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter failed for " + cn.name + ":\n" + err);
        }
        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, 0);
        for (MethodNode mn : verifyNode.methods) {
            new Analyzer<BasicValue>(new BasicVerifier()).analyze(verifyNode.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 5 || args.length > 6) {
            System.err.println("Usage: PatchVeilGlslWriter <check|apply> <treeIn> <nodeIn> <treeOut> <nodeOut> [verifyCp]");
            System.exit(2);
        }
        String mode = args[0];
        ClassNode tree = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[1]))).accept(tree, ClassReader.EXPAND_FRAMES);
        ClassNode node = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[2]))).accept(node, ClassReader.EXPAND_FRAMES);

        if ("check".equals(mode)) {
            boolean ok = isTreePatched(tree) && isNodePatched(node);
            System.out.println("treePatched=" + isTreePatched(tree) + " nodePatched=" + isNodePatched(node));
            System.exit(ok ? 0 : 1);
        }
        ClassLoader loader = null;
        if (args.length == 6 && !args[5].isEmpty()) {
            String[] parts = args[5].split(java.io.File.pathSeparator);
            java.net.URL[] urls = new java.net.URL[parts.length];
            for (int i = 0; i < parts.length; i++) urls[i] = Path.of(parts[i]).toUri().toURL();
            loader = new java.net.URLClassLoader(urls, PatchVeilGlslWriter.class.getClassLoader());
        }
        boolean c1 = patchTree(tree);
        boolean c2 = patchNode(node);
        byte[] out1 = c1 ? writeAndVerify(tree, loader) : Files.readAllBytes(Path.of(args[1]));
        byte[] out2 = c2 ? writeAndVerify(node, loader) : Files.readAllBytes(Path.of(args[2]));
        Files.write(Path.of(args[3]), out1);
        Files.write(Path.of(args[4]), out2);
        System.out.println("changedTree=" + c1 + " changedNode=" + c2);
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if target.is_dir():
        matches = sorted(target.glob(SABLE_GLOB))
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise FileNotFoundError(f"No {SABLE_GLOB} found in {target}")
        raise RuntimeError(f"Multiple {SABLE_GLOB} matches in {target}: {matches}")
    raise FileNotFoundError(f"Target does not exist: {target}")


def find_veil_entry(zf: zipfile.ZipFile) -> str:
    if VEIL_ENTRY in zf.namelist():
        return VEIL_ENTRY
    matches = [n for n in zf.namelist() if n.startswith("META-INF/jarjar/veil-neoforge-") and n.endswith(".jar")]
    if len(matches) == 1:
        return matches[0]
    raise FileNotFoundError(f"Could not find bundled Veil JAR in sable JAR (matches={matches})")


def compile_patcher(tmp: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchVeilGlslWriter.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def check_jar(target: Path) -> int:
    try:
        jar_path = resolve_jar(target)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"ERROR: {exc}")
        return 1
    with tempfile.TemporaryDirectory(prefix="veil_chk_") as td:
        tmp = Path(td)
        try:
            with zipfile.ZipFile(jar_path, "r") as zf:
                veil_name = find_veil_entry(zf)
                veil_bytes = zf.read(veil_name)
        except Exception as exc:
            print(f"ERROR: {jar_path.name}: {exc}")
            return 1
        veil_jar = tmp / "veil.jar"
        veil_jar.write_bytes(veil_bytes)
        with zipfile.ZipFile(veil_jar, "r") as vz:
            if TREE_WRITER_CLASS not in vz.namelist() or NODE_WRITER_CLASS not in vz.namelist():
                print(f"ERROR: Missing target classes in {veil_name}")
                return 1
            tree_in = tmp / "TreeIn.class"
            node_in = tmp / "NodeIn.class"
            tree_in.write_bytes(vz.read(TREE_WRITER_CLASS))
            node_in.write_bytes(vz.read(NODE_WRITER_CLASS))
        java, cp = compile_patcher(tmp)
        res = subprocess.run(
            [java, "-cp", cp, "PatchVeilGlslWriter", "check", str(tree_in), str(node_in), str(tree_in), str(node_in)],
            capture_output=True,
            text=True,
        )
        print(res.stdout.strip() or res.stderr.strip())
        return res.returncode


def apply_jar(target: Path) -> int:
    jar_path = resolve_jar(target)
    with tempfile.TemporaryDirectory(prefix="veil_apply_") as td:
        tmp = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            veil_name = find_veil_entry(zf)
            veil_bytes = zf.read(veil_name)
        veil_jar = tmp / "veil.jar"
        veil_jar.write_bytes(veil_bytes)
        with zipfile.ZipFile(veil_jar, "r") as vz:
            tree_in = tmp / "TreeIn.class"
            node_in = tmp / "NodeIn.class"
            tree_in.write_bytes(vz.read(TREE_WRITER_CLASS))
            node_in.write_bytes(vz.read(NODE_WRITER_CLASS))
            verify_jars = [str(veil_jar)]
            for n in vz.namelist():
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    sub = tmp / Path(n).name
                    sub.write_bytes(vz.read(n))
                    verify_jars.append(str(sub))
        tree_out = tmp / "TreeOut.class"
        node_out = tmp / "NodeOut.class"
        java, cp = compile_patcher(tmp)
        res = subprocess.run(
            [java, "-cp", cp, "PatchVeilGlslWriter", "apply", str(tree_in), str(node_in), str(tree_out), str(node_out),
             os.pathsep.join(verify_jars)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"PatchVeilGlslWriter failed:\n{res.stderr}\n{res.stdout}")
        msg = res.stdout.strip()
        print(msg)
        if "changedTree=false changedNode=false" in msg:
            print(f"ALREADY_PATCHED {jar_path.name}")
            return 0
        rewrite_jar_atomic(
            veil_jar,
            {
                TREE_WRITER_CLASS: tree_out.read_bytes(),
                NODE_WRITER_CLASS: node_out.read_bytes(),
            },
        )
        verify_zip_integrity(veil_jar)
        rewrite_jar_atomic(jar_path, {veil_name: veil_jar.read_bytes()})
        verify_zip_integrity(jar_path)
        print(f"PATCHED {jar_path.name} ({veil_name}) sha256={sha256_file(jar_path)}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("target", type=Path, help="sable-neoforge-*.jar or mods directory")
    args = ap.parse_args()
    if args.check:
        return check_jar(args.target)
    return apply_jar(args.target)


if __name__ == "__main__":
    raise SystemExit(main())
