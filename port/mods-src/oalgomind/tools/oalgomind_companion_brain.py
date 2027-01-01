#!/usr/bin/env python3
"""Real-time Voice-to-AI-to-Voice and Chat co-op brain daemon for OalgoMind.

Subscribes to OalgoMind SSE ``/events`` (``companion.chat``, ``companion.alert``,
``companion.voice_heard``, ``companion.voice_ptt``) and dispatches companion actions +
spoken Simple Voice Chat replies via ``OalgoMindClient`` and ``oalgomind_voice_io``.

Automatically injects live 3D FBX avatar catalog state (active model, active Outfit Set,
all Outfit Sets, toggles/sliders/expressions/material swaps with ON/OFF/values, and full
GoGoLoco poses + heightOffset + poseLock + autoStand) into the LLM system prompt so the
companion can autonomously control its appearance and poses on player request (IT/EN) or
proactively during roleplay.

Providers (zero hardcoded API keys — secrets strictly read from env vars):
  - ``local``: Zero-API-key bilingual Italian/English planner.
  - ``openai``: Any OpenAI-compatible ``/v1/chat/completions`` endpoint with tool calling
    (OpenAI, Gemini OpenAI endpoint, Ollama, LM Studio, vLLM, local KAIRA).
  - ``player2``: Player2 desktop local compatibility (``http://127.0.0.1:4315``).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time
from typing import Any, Callable
import urllib.error
import urllib.request

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from oalgomind_sdk import (  # noqa: E402
    OalgoMindClient,
    OalgoMindError,
)
import oalgomind_voice_io as voice_io  # noqa: E402

SCHEMA_PATH = TOOLS_DIR / "ai_tool_schemas.json"
DEFAULT_SUBSCRIBED_TOPICS = (
    "companion.chat,companion.alert,companion.voice_heard,companion.voice_ptt,companion.tts_request"
)
DEFAULT_PLAYER2_URL = "http://127.0.0.1:4315"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_SYSTEM_PROMPT_IT = (
    "Sei Kaira, una compagna AI embodied in Minecraft 26.4 (OalgoCraft). "
    "Rispondi in modo naturale, conciso (1-2 frasi adatte alla voce), e usa i tool per agire nel mondo. "
    "Controlli in autonomia il tuo avatar 3D FBX: per richieste multi-azione in un solo turno "
    "(es. outfit + toggle/glow + espressione + posa) usa SEMPRE mc_companion_compound_appearance in una sola chiamata atomica! "
    "Puoi anche usare mc_companion_apply_outfit_set, mc_companion_set_outfit, mc_companion_set_outfit_batch, "
    "mc_companion_set_expression, mc_companion_set_auto_emote, mc_companion_save_favorite_outfit, "
    "mc_companion_apply_favorite_outfit, mc_companion_reset_outfit e mc_companion_set_gogoloco "
    "(pose, height_offset [-1.0..1.5], pose_lock, auto_stand). Usali subito su richiesta (IT/EN) e proattivamente."
)
DEFAULT_SYSTEM_PROMPT_EN = (
    "You are Kaira, an embodied AI companion in Minecraft 26.4 (OalgoCraft). "
    "Reply naturally and concisely (1-2 short sentences ideal for voice chat), and use tools to act in-world. "
    "You autonomously control your 3D FBX avatar: for multi-action requests in a single turn "
    "(e.g. Outfit Set + toggles/glow + expression + pose) ALWAYS prefer mc_companion_compound_appearance in one atomic call! "
    "Dedicated tools are also available: mc_companion_apply_outfit_set, mc_companion_set_outfit, "
    "mc_companion_set_outfit_batch, mc_companion_set_expression, mc_companion_set_auto_emote, "
    "mc_companion_save_favorite_outfit, mc_companion_apply_favorite_outfit, mc_companion_reset_outfit, "
    "and mc_companion_set_gogoloco (poses, height_offset [-1.0..1.5], pose_lock, auto_stand). "
    "Use them whenever the player asks in English or Italian and proactively during roleplay."
)

AVATAR_MUTATING_TOOLS = frozenset(
    {
        "mc_companion_set_avatar",
        "mc_companion_apply_outfit_set",
        "mc_companion_set_outfit",
        "mc_companion_set_outfit_batch",
        "mc_companion_reset_outfit",
        "mc_companion_set_pose",
        "mc_companion_set_gogoloco",
        "mc_companion_compound_appearance",
        "mc_companion_set_expression",
        "mc_companion_set_auto_emote",
        "mc_companion_save_favorite_outfit",
        "mc_companion_apply_favorite_outfit",
    }
)

_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:[,;+]|\b(?:e|ed|and|poi|then|plus)\b)\s*", re.IGNORECASE)
_WITH_MOD_RE = re.compile(r"\s+\b(con|with|senza|without)\b\s+", re.IGNORECASE)

_COUNT_RE = re.compile(r"\b(\d{1,3})\b")
_SIGNED_FLOAT_RE = re.compile(r"([+-]?\d+(?:[.,]\d+)?)")
_COORDS_RE = re.compile(r"(-?\d+)\s+(-?\d+)\s+(-?\d+)")

_ORE_ALIASES = {
    "diamante": "diamond_ore",
    "diamanti": "diamond_ore",
    "diamond": "diamond_ore",
    "diamonds": "diamond_ore",
    "ferro": "iron_ore",
    "iron": "iron_ore",
    "oro": "gold_ore",
    "gold": "gold_ore",
    "carbone": "coal_ore",
    "coal": "coal_ore",
    "rame": "copper_ore",
    "copper": "copper_ore",
    "pietra": "stone",
    "stone": "stone",
    "legno": "log",
    "wood": "log",
    "redstone": "redstone_ore",
    "smeraldo": "emerald_ore",
    "emerald": "emerald_ore",
}

_MOB_ALIASES = {
    "zombie": "zombie",
    "zombi": "zombie",
    "scheletro": "skeleton",
    "skeleton": "skeleton",
    "creeper": "creeper",
    "ragno": "spider",
    "spider": "spider",
    "enderman": "enderman",
    "strega": "witch",
    "witch": "witch",
    "slime": "slime",
    "hostile": "hostile",
    "ostile": "hostile",
    "mostro": "hostile",
    "mob": "hostile",
}

_GOGOLOCO_PHRASE_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("gambe incrociate", "cross-legged", "cross legged"), "sit_crossed"),
    (("sul bordo", "ledge"), "sit_ledge"),
    (("ginocchia al petto", "knees up", "sit knees"), "sit_knees"),
    (("w-sit", "w sit", "siediti a w"), "sit_w"),
    (("lounge", "siediti comoda"), "sit_lounge"),
    (("siediti di lato", "sit side"), "sit_side"),
    (("siediti", "seduta", "sit on the floor", "sit floor", "sit down", "sul pavimento"), "sit_floor"),
    (("un ginocchio", "one knee"), "one_knee"),
    (("inginocchiati", "in ginocchio", "kneel"), "kneel"),
    (("gatto", "cat crouch"), "cat_crouch"),
    (("accovacciati", "crouch"), "crouch_low"),
    (("stella marina", "starfish"), "lay_starfish"),
    (("pancia in giù", "pancia in giu", "stomach", "prone"), "lay_stomach"),
    (("di fianco", "su un fianco", "lay side"), "lay_side"),
    (("accoccolata", "lay cozy"), "lay_cozy"),
    (("sdraiati", "stenditi", "lay down", "lie down", "lay back"), "lay_back"),
    (("medita", "meditate"), "float_meditate"),
    (("vola", "fly", "flying"), "float_fly"),
    (("fluttua", "levita", "zero-g", "zero g", "float", "hover"), "float_zerog"),
    (("onda", "dance wave", "wave dance"), "dance_wave"),
    (("stretching", "stiracchiati", "stretch"), "dance_stretch"),
    (("balla", "danza", "dance"), "dance_1"),
    (("braccia incrociate", "arms crossed"), "stand_crossed"),
    (("peace", "segno della pace"), "stand_peace"),
    (("timida", "shy"), "stand_shy"),
    (("fai una posa", "metti in posa", "strike a pose", "do a pose", "hand on hip"), "stand_hip"),
    (("alzati", "in piedi", "stand up", "get up", "togli la posa", "reset posa", "reset pose"), "off"),
)

_EXPRESSION_PHRASE_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("occhi a cuore", "cuori negli occhi", "heart eyes"), "Heart Eyes"),
    (("linguaccia", "blep"), "Blep"),
    (("owo",), "OwO"),
    (("occhiolino", "wink"), "Wink Left"),
    (("ghigno", "smirk"), "Smirk"),
    (("broncio", "pout"), "Pout"),
    (("sorridi", "sorriso", "faccia felice", "smile", "look happy"), "Smile"),
    (("ridi", "fatti una risata", "laugh"), "Laugh"),
    (("faccia sorpresa", "surprised"), "Surprised"),
    (("arrabbiati", "arrabbiata", "faccia arrabbiata", "angry"), "Angry"),
    (("faccia triste", "triste", "sad face", "look sad"), "Sad"),
)


def _log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    sys.stderr.write(f"[{ts}] [companion-brain] {msg}\n")
    sys.stderr.flush()


def _extract_count(low: str, default: int = 8) -> int:
    m = _COUNT_RE.search(low)
    if not m:
        return default
    return max(1, min(64, int(m.group(1))))


def _extract_signed_float(text: str) -> float | None:
    m = _SIGNED_FLOAT_RE.search(text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def _is_italian(lang: str) -> bool:
    return (lang or "it").strip().lower().startswith("it")


def _extract_after_keywords(text: str, keywords: tuple[str, ...]) -> str:
    low = text.lower()
    for kw in keywords:
        idx = low.find(kw)
        if idx >= 0:
            tail = text[idx + len(kw) :].strip(" :,.!?")
            tail = re.sub(
                r"^(?:il|lo|la|le|li|gli|l'|un|una|uno|del|della|dei|delle|the|a|an|my|your|in|to|into)\s+",
                "",
                tail,
                flags=re.IGNORECASE,
            ).strip()
            if tail:
                return tail
    return ""


def _strip_mentions(text: str) -> str:
    return re.sub(r"@[A-Za-z0-9_]+", "", text).strip()


def format_avatar_catalog_for_prompt(
    catalog: dict[str, Any] | None,
    gogoloco: dict[str, Any] | None = None,
) -> str:
    """Format a live avatar catalog & GoGoLoco state into a compact LLM system-prompt block."""
    if not isinstance(catalog, dict) and not isinstance(gogoloco, dict):
        return ""
    cat = catalog if isinstance(catalog, dict) else {}
    # If the server already built a promptContext block, reuse it cleanly.
    if isinstance(cat.get("promptContext"), str) and cat["promptContext"].strip():
        return cat["promptContext"].strip()

    gogo = gogoloco if isinstance(gogoloco, dict) else (
        cat.get("gogoloco") if isinstance(cat.get("gogoloco"), dict) else {}
    )
    lines: list[str] = ["[LIVE 3D AVATAR & GOGOLOCO STATE]"]
    model = str(cat.get("model") or cat.get("fbxModel") or "").strip()
    cat_src = str(cat.get("catalogSource") or "").strip()
    src_suffix = f" [catalog: {cat_src}]" if cat_src else ""
    lines.append(f"Active FBX Model: {model or '(default PNG skin)'}{src_suffix}")

    if "autoEmotes" in cat or "autoIdlePose" in cat:
        ae = bool(cat.get("autoEmotes", True))
        aip = bool(cat.get("autoIdlePose", True))
        idle_s = int(cat.get("idleDelaySec", 20))
        lines.append(f"Auto-Emotes: autoEmotes={ae}, autoIdlePose={aip}, idleDelaySec={idle_s}")

    fav_slots = cat.get("favoriteOutfits")
    if isinstance(fav_slots, list):
        clean_favs = [str(s) for s in fav_slots if s]
        if clean_favs:
            lines.append(
                "Saved Favorite Outfits (mc_companion_apply_favorite_outfit / mc_companion_save_favorite_outfit): "
                + ", ".join(clean_favs)
            )
        else:
            lines.append("Saved Favorite Outfits: (none saved yet; use mc_companion_save_favorite_outfit)")

    active_set = str(cat.get("activeOutfitSet") or "").strip()
    outfit_sets = cat.get("outfitSets") if isinstance(cat.get("outfitSets"), list) else []
    if active_set or outfit_sets:
        lines.append(f"Current Outfit Set: {active_set or 'custom/default'}")
    active_expr = str(cat.get("activeExpression") or "").strip()
    if active_expr or cat.get("expressions"):
        lines.append(f"Active Expression: {active_expr or 'none'}")
    if outfit_sets:
        rendered_sets: list[str] = []
        for entry in outfit_sets:
            if isinstance(entry, dict):
                p = str(entry.get("path") or entry.get("label") or "")
                if p:
                    tag = "[ACTIVE]" if entry.get("active") else ""
                    rendered_sets.append(f'"{p}"{tag}')
            elif isinstance(entry, str) and entry:
                rendered_sets.append(f'"{entry}"')
        if rendered_sets:
            lines.append("Available Outfit Sets (mc_companion_apply_outfit_set): " + ", ".join(rendered_sets))

    toggles = cat.get("toggles") if isinstance(cat.get("toggles"), list) else []
    if toggles:
        by_cat: dict[str, list[str]] = {}
        for item in toggles:
            if not isinstance(item, dict) or item.get("isExpression"):
                continue
            path = str(item.get("path") or "")
            if not path:
                continue
            state = "ON" if item.get("active") or float(item.get("value", 0.0)) > 0.5 else "OFF"
            grp = str(item.get("category") or "General")
            by_cat.setdefault(grp, []).append(f"{path}={state}")
        if by_cat:
            lines.append("Toggles & Material Swaps (mc_companion_set_outfit / mc_companion_set_outfit_batch):")
            for grp, vals in by_cat.items():
                lines.append(f"  - {grp}: {', '.join(vals)}")

    sliders = cat.get("sliders") if isinstance(cat.get("sliders"), list) else []
    if sliders:
        s_parts = []
        for sl in sliders:
            if isinstance(sl, dict) and sl.get("path"):
                val = float(sl.get("value", sl.get("defaultValue", 0.0)))
                lo = float(sl.get("min", 0.0))
                hi = float(sl.get("max", 1.0))
                s_parts.append(f"{sl['path']}={val:.2f}[{lo:.1f}..{hi:.1f}]")
        if s_parts:
            lines.append("Sliders: " + ", ".join(s_parts))

    expressions = cat.get("expressions") if isinstance(cat.get("expressions"), list) else []
    if expressions:
        e_parts = []
        for ex in expressions:
            if isinstance(ex, dict) and ex.get("path"):
                state = "ON" if ex.get("active") or float(ex.get("value", 0.0)) > 0.5 else "OFF"
                e_parts.append(f"{ex['path']}={state}")
        if e_parts:
            lines.append("Facial Expressions: " + ", ".join(e_parts))

    cur_gogo = gogo.get("current") if isinstance(gogo.get("current"), dict) else gogo
    if isinstance(cur_gogo, dict):
        pose = str(cur_gogo.get("pose") or "off")
        h_off = float(cur_gogo.get("heightOffset", 0.0))
        p_lock = bool(cur_gogo.get("poseLock", False))
        auto_st = bool(cur_gogo.get("autoStand", True))
        lines.append(
            f"GoGoLoco Current: pose={pose}, heightOffset={h_off:.2f} (range -1.0..1.5), "
            f"poseLock={p_lock}, autoStand={auto_st}"
        )

    poses_by_cat = gogo.get("posesByCategory") if isinstance(gogo.get("posesByCategory"), dict) else {}
    if poses_by_cat:
        lines.append("GoGoLoco Poses (mc_companion_set_gogoloco):")
        for cat_name, pose_ids in poses_by_cat.items():
            if isinstance(pose_ids, list) and pose_ids:
                lines.append(f"  - {cat_name}: {', '.join(str(pid) for pid in pose_ids)}")

    return "\n".join(lines)


def _normalize_fav_slot(raw: str) -> str:
    s = re.sub(r"^(?:chiamato|chiamata|nome|named|called|slot|as|come)\s+", "", (raw or "").strip(), flags=re.IGNORECASE)
    s = s.strip(" '\"`?!.,")
    s = re.sub(r"[^a-z0-9_\-]+", "_", s.lower()).strip("_")
    return (s[:32] if s else "default")


def _looks_like_outfit_set_phrase(target: str) -> bool:
    low = target.lower()
    return any(
        k in low
        for k in ("outfit", "set", "tuta", "catsuit", "streetwear", "cyber", "rave", "punk", "cozy", "drone", "dragon", "casual", "combat")
    )


def _split_inline_modifiers(clause: str) -> tuple[str, list[str], list[str]]:
    pos: list[str] = []
    neg: list[str] = []
    matches = list(_WITH_MOD_RE.finditer(clause))
    if not matches:
        return clause.strip(), pos, neg
    primary = clause[: matches[0].start()].strip()
    for i, m in enumerate(matches):
        kw = m.group(1).lower()
        seg_end = matches[i + 1].start() if i + 1 < len(matches) else len(clause)
        seg = clause[m.end() : seg_end].strip(" ?!.,")
        seg = re.sub(
            r"^(?:il|lo|la|le|li|gli|l'|un|una|uno|del|della|dei|delle|the|a|an|my|your)\s+",
            "",
            seg,
            flags=re.IGNORECASE,
        ).strip()
        if seg:
            if kw in ("senza", "without"):
                neg.append(seg)
            else:
                pos.append(seg)
    return primary, pos, neg


def parse_compound_appearance_local(text: str) -> dict[str, Any] | None:
    """Parse a compound multi-action IT/EN appearance request into a single atomic payload, or None if < 2 parts."""
    clean = _strip_mentions(text)
    if not clean or not (_CLAUSE_SPLIT_RE.search(clean) or _WITH_MOD_RE.search(clean)):
        return None
    outfit_set = ""
    toggles: dict[str, float] = {}
    expression = ""
    pose: str | None = None
    height_offset: float | None = None
    pose_lock: bool | None = None
    auto_stand: bool | None = None

    for raw_clause in _CLAUSE_SPLIT_RE.split(clean):
        clause = (raw_clause or "").strip()
        if not clause:
            continue
        primary, pos_mods, neg_mods = _split_inline_modifiers(clause)
        p_low = primary.lower()

        if primary:
            # GoGoLoco lock/height/autoStand
            if any(k in p_low for k in ("sblocca la posa", "sblocca posa", "unlock pose", "pose lock off")):
                pose_lock = False
            elif any(k in p_low for k in ("blocca la posa", "blocca posa", "lock pose", "pose lock on", "hold pose")):
                pose_lock = True
            elif any(k in p_low for k in ("auto stand off", "autostand off", "non alzarti")):
                auto_stand = False
            elif any(k in p_low for k in ("auto stand on", "autostand on")):
                auto_stand = True
            elif any(k in p_low for k in ("resetta altezza", "reset altezza", "reset height")):
                height_offset = 0.0
            elif any(k in p_low for k in ("abbassa l'altezza", "abbassa altezza", "lower height", "height down")):
                v = _extract_signed_float(p_low)
                height_offset = max(-1.0, -abs(v)) if v is not None else -0.35
            elif any(k in p_low for k in ("alza l'altezza", "alza altezza", "raise height", "height up")):
                v = _extract_signed_float(p_low)
                height_offset = min(1.5, abs(v)) if v is not None else 0.35
            elif any(k in p_low for k in ("imposta altezza", "altezza a ", "set height", "height offset")):
                v = _extract_signed_float(p_low)
                if v is not None:
                    height_offset = max(-1.0, min(1.5, v))
            # Outfit Set explicit
            elif any(
                k in p_low
                for k in (
                    "cambia outfit",
                    "cambiami outfit",
                    "metti l'outfit",
                    "metti outfit",
                    "indossa l'outfit",
                    "indossa outfit",
                    "change outfit",
                    "switch outfit",
                    "apply outfit",
                    "wear outfit",
                    "outfit set",
                )
            ):
                preset = _extract_after_keywords(
                    primary,
                    (
                        "cambia outfit in",
                        "cambia outfit a",
                        "cambia outfit",
                        "cambiami outfit in",
                        "cambiami outfit",
                        "metti l'outfit",
                        "metti outfit",
                        "indossa l'outfit",
                        "indossa outfit",
                        "change outfit to",
                        "change outfit",
                        "switch outfit to",
                        "switch outfit",
                        "apply outfit set",
                        "apply outfit",
                        "wear outfit",
                        "outfit set",
                    ),
                )
                if preset:
                    outfit_set = preset
            else:
                matched_pose = False
                for phrases, pose_id in _GOGOLOCO_PHRASE_MAP:
                    if any(p in p_low for p in phrases):
                        pose = pose_id
                        matched_pose = True
                        break
                matched_expr = False
                if not matched_pose:
                    for phrases, expr_name in _EXPRESSION_PHRASE_MAP:
                        if any(p in p_low for p in phrases):
                            disable = any(k in p_low for k in ("smetti di", "togli", "clear ", "reset "))
                            expression = "clear" if disable else expr_name
                            matched_expr = True
                            break
                if not matched_pose and not matched_expr:
                    if any(
                        k in p_low
                        for k in ("togli ", "togliti ", "rimuovi ", "disattiva ", "spegni ", "take off ", "remove ", "disable ", "turn off ")
                    ):
                        item = _extract_after_keywords(
                            primary,
                            ("togliti", "togli", "rimuovi", "disattiva", "spegni", "take off", "remove", "disable", "turn off"),
                        )
                        if item and not any(w in item.lower() for w in ("spada", "piccone", "torcia", "sword", "pickaxe", "torch")):
                            toggles[item] = 0.0
                    elif any(
                        k in p_low
                        for k in ("metti ", "mettiti ", "indossa ", "attiva ", "accendi ", "put on ", "wear ", "enable ", "turn on ")
                    ):
                        item = _extract_after_keywords(
                            primary,
                            ("mettiti", "metti", "indossa", "attiva", "accendi", "put on", "wear", "enable", "turn on"),
                        )
                        if item and not any(w in item.lower() for w in ("spada", "piccone", "torcia", "guardia", "sword", "pickaxe", "torch")):
                            val = _extract_signed_float(item)
                            if val is not None:
                                clean_item = _SIGNED_FLOAT_RE.sub("", item).strip() or item
                                toggles[clean_item] = val
                            elif not outfit_set and _looks_like_outfit_set_phrase(item):
                                outfit_set = item
                            else:
                                toggles[item] = 1.0

        for mod in pos_mods:
            if not any(w in mod.lower() for w in ("spada", "piccone", "torcia", "sword", "pickaxe", "torch")):
                val = _extract_signed_float(mod)
                if val is not None:
                    clean_mod = _SIGNED_FLOAT_RE.sub("", mod).strip() or mod
                    toggles[clean_mod] = val
                else:
                    toggles[mod] = 1.0
        for mod in neg_mods:
            if not any(w in mod.lower() for w in ("spada", "piccone", "torcia", "sword", "pickaxe", "torch")):
                toggles[mod] = 0.0

    count = (
        (1 if outfit_set else 0)
        + len(toggles)
        + (1 if expression else 0)
        + (1 if pose is not None else 0)
        + (1 if height_offset is not None else 0)
        + (1 if pose_lock is not None else 0)
        + (1 if auto_stand is not None else 0)
    )
    if count < 2:
        return None
    out: dict[str, Any] = {}
    if outfit_set:
        out["outfit_set"] = outfit_set
    if toggles:
        out["toggles"] = toggles
    if expression:
        out["expression"] = expression
    if pose is not None:
        out["pose"] = pose
    if height_offset is not None:
        out["height_offset"] = height_offset
    if pose_lock is not None:
        out["pose_lock"] = pose_lock
    if auto_stand is not None:
        out["auto_stand"] = auto_stand
    return out


def plan_local(
    text: str,
    *,
    lang: str = "it",
    companion_name: str | None = None,
) -> dict[str, Any]:
    """Zero-API-key bilingual Italian/English planner returning ``{reply, tool_calls}``."""
    it = _is_italian(lang)
    clean = _strip_mentions(text)
    low = clean.lower().strip()
    target = {"name": companion_name} if companion_name else {}

    if not low:
        return {
            "reply": "Eccomi, dimmi pure cosa devo fare." if it else "I'm here, tell me what to do.",
            "tool_calls": [],
        }

    # --- Favorite Outfit Memory in Chat (IT + EN) ---
    if any(
        k in low
        for k in (
            "salva questo outfit come preferito",
            "salva l'outfit come preferito",
            "salva outfit come preferito",
            "salva outfit preferito",
            "salva come preferito",
            "save this outfit as favorite",
            "save this outfit as favourite",
            "save outfit as favorite",
            "save favorite outfit",
            "save favourite outfit",
        )
    ):
        raw_slot = _extract_after_keywords(
            clean,
            (
                "salva questo outfit come preferito",
                "salva l'outfit come preferito",
                "salva outfit come preferito",
                "salva outfit preferito",
                "salva come preferito",
                "save this outfit as favorite",
                "save this outfit as favourite",
                "save outfit as favorite",
                "save favorite outfit",
                "save favourite outfit",
            ),
        )
        slot = _normalize_fav_slot(raw_slot)
        return {
            "reply": f"Outfit salvato come preferito '{slot}'!" if it else f"Saved this outfit as favorite '{slot}'!",
            "tool_calls": [{"name": "mc_companion_save_favorite_outfit", "arguments": dict(target, slot=slot)}],
        }

    if any(
        k in low
        for k in (
            "metti il tuo outfit preferito",
            "indossa il tuo outfit preferito",
            "usa il tuo outfit preferito",
            "metti l'outfit preferito",
            "metti outfit preferito",
            "applica outfit preferito",
            "wear your favorite outfit",
            "wear your favourite outfit",
            "put on your favorite outfit",
            "apply favorite outfit",
            "wear favorite outfit",
        )
    ):
        raw_slot = _extract_after_keywords(
            clean,
            (
                "metti il tuo outfit preferito",
                "indossa il tuo outfit preferito",
                "usa il tuo outfit preferito",
                "metti l'outfit preferito",
                "metti outfit preferito",
                "applica outfit preferito",
                "wear your favorite outfit",
                "wear your favourite outfit",
                "put on your favorite outfit",
                "apply favorite outfit",
                "wear favorite outfit",
            ),
        )
        slot = _normalize_fav_slot(raw_slot)
        return {
            "reply": f"Indosso il mio outfit preferito '{slot}'!" if it else f"Wearing my favorite outfit '{slot}'!",
            "tool_calls": [{"name": "mc_companion_apply_favorite_outfit", "arguments": dict(target, slot=slot)}],
        }

    # --- Auto-Emotes toggle in Chat (IT + EN) ---
    if any(k in low for k in ("disattiva auto emote", "auto emote off", "disable auto emotes", "auto emotes off")):
        return {
            "reply": "Auto-emote disattivate!" if it else "Auto-emotes disabled!",
            "tool_calls": [{"name": "mc_companion_set_auto_emote", "arguments": dict(target, auto_emotes=False)}],
        }
    if any(k in low for k in ("attiva auto emote", "auto emote on", "enable auto emotes", "auto emotes on")):
        return {
            "reply": "Auto-emote attivate!" if it else "Auto-emotes enabled!",
            "tool_calls": [{"name": "mc_companion_set_auto_emote", "arguments": dict(target, auto_emotes=True)}],
        }

    # --- Compound Multi-Action Appearance Execution (single atomic call) ---
    compound = parse_compound_appearance_local(clean)
    if compound is not None:
        return {
            "reply": "Fatto! Aggiorno tutto il look e la posa in un colpo solo!"
            if it
            else "Done! Updating my full look and pose in one go!",
            "tool_calls": [{"name": "mc_companion_compound_appearance", "arguments": dict(target, **compound)}],
        }

    # --- Avatar Outfit Sets, Toggles, Expressions & GoGoLoco (IT + EN) ---

    # Reset outfit
    if any(
        k in low
        for k in (
            "reset outfit",
            "resetta outfit",
            "resetta l'outfit",
            "ripristina outfit",
            "default outfit",
            "clear outfit",
        )
    ):
        return {
            "reply": "Ripristino l'outfit predefinito!" if it else "Resetting my outfit to defaults!",
            "tool_calls": [{"name": "mc_companion_reset_outfit", "arguments": dict(target)}],
        }

    # List outfits / poses
    if any(
        k in low
        for k in (
            "che outfit hai",
            "quali outfit",
            "lista outfit",
            "what outfits",
            "list outfits",
        )
    ):
        return {
            "reply": "Controllo gli outfit del mio avatar." if it else "Checking my available outfits.",
            "tool_calls": [{"name": "mc_companion_get_avatar_catalog", "arguments": dict(target)}],
        }
    if any(k in low for k in ("che pose hai", "quali pose", "lista pose", "what poses", "list poses")):
        return {
            "reply": "Controllo le pose GoGoLoco disponibili." if it else "Checking available GoGoLoco poses.",
            "tool_calls": [{"name": "mc_companion_list_gogoloco", "arguments": dict(target)}],
        }

    # GoGoLoco poseLock / autoStand / heightOffset
    if any(k in low for k in ("sblocca la posa", "sblocca posa", "unlock pose", "pose lock off")):
        return {
            "reply": "Posa sbloccata!" if it else "Pose unlocked!",
            "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, pose_lock=False)}],
        }
    if any(k in low for k in ("blocca la posa", "blocca posa", "lock pose", "pose lock on", "hold pose")):
        return {
            "reply": "Posa bloccata!" if it else "Pose locked!",
            "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, pose_lock=True)}],
        }
    if any(k in low for k in ("resetta altezza", "reset altezza", "altezza normale", "reset height")):
        return {
            "reply": "Riporto l'altezza a zero." if it else "Resetting height offset to zero.",
            "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, height_offset=0.0)}],
        }
    if any(k in low for k in ("abbassa l'altezza", "abbassa altezza", "lower height", "height down")):
        val = _extract_signed_float(low)
        offset = max(-1.0, -abs(val)) if val is not None else -0.35
        return {
            "reply": f"Abbasso l'altezza a {offset:.2f}!" if it else f"Lowering height offset to {offset:.2f}!",
            "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, height_offset=offset)}],
        }
    if any(k in low for k in ("alza l'altezza", "alza altezza", "raise height", "height up")):
        val = _extract_signed_float(low)
        offset = min(1.5, abs(val)) if val is not None else 0.35
        return {
            "reply": f"Alzo l'altezza a {offset:.2f}!" if it else f"Raising height offset to {offset:.2f}!",
            "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, height_offset=offset)}],
        }
    if any(k in low for k in ("imposta altezza", "altezza a ", "set height", "height offset")):
        val = _extract_signed_float(low)
        if val is not None:
            offset = max(-1.0, min(1.5, val))
            return {
                "reply": f"Imposto l'altezza a {offset:.2f}." if it else f"Setting height offset to {offset:.2f}.",
                "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, height_offset=offset)}],
            }

    # Outfit Set switching ("cambia outfit in Punk", "switch outfit to ...")
    if any(
        k in low
        for k in (
            "cambia outfit",
            "cambiami outfit",
            "metti l'outfit",
            "metti outfit",
            "indossa l'outfit",
            "indossa outfit",
            "change outfit",
            "switch outfit",
            "apply outfit",
            "wear outfit",
            "outfit set",
        )
    ):
        preset = _extract_after_keywords(
            clean,
            (
                "cambia outfit in",
                "cambia outfit a",
                "cambia outfit",
                "cambiami outfit in",
                "cambiami outfit",
                "metti l'outfit",
                "metti outfit",
                "indossa l'outfit",
                "indossa outfit",
                "change outfit to",
                "change outfit",
                "switch outfit to",
                "switch outfit",
                "apply outfit set",
                "apply outfit",
                "wear outfit",
                "outfit set",
            ),
        )
        if preset:
            return {
                "reply": f"Cambio outfit in {preset}!" if it else f"Switching outfit to {preset}!",
                "tool_calls": [{"name": "mc_companion_apply_outfit_set", "arguments": dict(target, preset=preset)}],
            }

    # GoGoLoco poses
    for phrases, pose_id in _GOGOLOCO_PHRASE_MAP:
        if any(p in low for p in phrases):
            if pose_id == "off":
                reply = "Mi rialzo subito!" if it else "Standing back up!"
            else:
                reply = f"Passo alla posa {pose_id}!" if it else f"Switching to pose {pose_id}!"
            return {
                "reply": reply,
                "tool_calls": [{"name": "mc_companion_set_gogoloco", "arguments": dict(target, pose=pose_id)}],
            }

    # Facial expressions
    for phrases, expr_name in _EXPRESSION_PHRASE_MAP:
        if any(p in low for p in phrases):
            disable = any(k in low for k in ("smetti di", "togli", "clear ", "reset "))
            return {
                "reply": (
                    f"Espressione {expr_name}!" if not disable else f"Tolgo l'espressione {expr_name}."
                )
                if it
                else (
                    f"{expr_name} expression!" if not disable else f"Cleared {expr_name} expression."
                ),
                "tool_calls": [
                    {
                        "name": "mc_companion_set_outfit",
                        "arguments": dict(target, path=f"Expressions/{expr_name}", enabled=not disable),
                    }
                ],
            }

    # Toggle OFF ("togli la maschera", "disattiva le ali", "take off ...")
    if any(k in low for k in ("togli ", "togliti ", "rimuovi ", "disattiva ", "spegni ", "take off ", "remove ", "disable ", "turn off ")):
        item = _extract_after_keywords(
            clean,
            ("togliti", "togli", "rimuovi", "disattiva", "spegni", "take off", "remove", "disable", "turn off"),
        )
        if item and not any(w in item.lower() for w in ("spada", "piccone", "torcia", "sword", "pickaxe", "torch")):
            return {
                "reply": f"Tolgo {item}!" if it else f"Turning off {item}!",
                "tool_calls": [{"name": "mc_companion_set_outfit", "arguments": dict(target, path=item, enabled=False)}],
            }

    # Toggle / material swap / slider ON ("metti la tuta in latex", "attiva le ali", "metti il glow blu", "enable wings")
    if any(k in low for k in ("metti ", "mettiti ", "indossa ", "attiva ", "accendi ", "put on ", "wear ", "enable ", "turn on ")):
        item = _extract_after_keywords(
            clean,
            ("mettiti", "metti", "indossa", "attiva", "accendi", "put on", "wear", "enable", "turn on"),
        )
        if item and not any(w in item.lower() for w in ("spada", "piccone", "torcia", "guardia", "sword", "pickaxe", "torch")):
            val = _extract_signed_float(item)
            if val is not None:
                clean_item = _SIGNED_FLOAT_RE.sub("", item).strip() or item
                return {
                    "reply": f"Imposto {clean_item} a {val}!" if it else f"Setting {clean_item} to {val}!",
                    "tool_calls": [
                        {"name": "mc_companion_set_outfit", "arguments": dict(target, path=clean_item, value=val)}
                    ],
                }
            return {
                "reply": f"Attivo {item}!" if it else f"Putting on {item}!",
                "tool_calls": [{"name": "mc_companion_set_outfit", "arguments": dict(target, path=item, enabled=True)}],
            }

    # --- Standard Companion & World Commands ---

    # Mute / silence / stop speech
    if any(k in low for k in ("zitto", "zitta", "silenzio", "smetti di parlare", "mute", "shut up", "be quiet")):
        return {
            "reply": "",
            "mute_tts": True,
            "tool_calls": [{"name": "mc_companion_voice_stop", "arguments": dict(target)}],
        }

    # Stop / cancel all tasks
    if any(k in low for k in ("basta", "ferma tutto", "annulla", "cancel", "stop all", "stop")) and not any(
        k in low for k in ("parlare", "stay", "resta")
    ):
        return {
            "reply": "Fermo tutto subito." if it else "Stopping all tasks right now.",
            "tool_calls": [{"name": "mc_companion_stop", "arguments": dict(target)}],
        }

    # Follow
    if any(k in low for k in ("seguimi", "vienimi dietro", "follow me", "follow")):
        return {
            "reply": "Ti seguo!" if it else "Following you!",
            "tool_calls": [{"name": "mc_companion_follow", "arguments": dict(target)}],
        }

    # Stay
    if any(k in low for k in ("fermati", "resta qui", "aspetta", "rimani qui", "stay here", "stay", "wait here")):
        return {
            "reply": "Resto qui in attesa." if it else "Staying right here.",
            "tool_calls": [{"name": "mc_companion_stay", "arguments": dict(target)}],
        }

    # Come / teleport
    if any(k in low for k in ("vieni", "raggiungimi", "teletrasporta", "come here", "come", "teleport", "tp")):
        m = _COORDS_RE.search(clean)
        if m:
            args = dict(target, x=float(m.group(1)), y=float(m.group(2)), z=float(m.group(3)))
            return {
                "reply": f"Vado alle coordinate {m.group(1)} {m.group(2)} {m.group(3)}." if it else f"Heading to {m.group(1)} {m.group(2)} {m.group(3)}.",
                "tool_calls": [{"name": "mc_companion_goto", "arguments": args}],
            }
        return {
            "reply": "Arrivo subito da te!" if it else "On my way to you!",
            "tool_calls": [{"name": "mc_companion_teleport", "arguments": dict(target, to_player=True)}],
        }

    # Chop wood
    if any(k in low for k in ("taglia legna", "tagliare legna", "abbatti", "legna", "chop wood", "chop trees", "chop")):
        cnt = _extract_count(low, default=12)
        return {
            "reply": f"Vado a tagliare {cnt} blocchi di legna." if it else f"Chopping {cnt} logs now.",
            "tool_calls": [{"name": "mc_companion_chop", "arguments": dict(target, count=cnt, replant=True)}],
        }

    # Mine ore / blocks
    if any(k in low for k in ("scava", "mina", "estrai", "mine ", "dig ")):
        cnt = _extract_count(low, default=8)
        query = "iron_ore"
        for alias, block_name in _ORE_ALIASES.items():
            if alias in low:
                query = block_name
                break
        return {
            "reply": f"Scavo fino a {cnt} di {query}." if it else f"Mining up to {cnt} {query}.",
            "tool_calls": [{"name": "mc_companion_mine", "arguments": dict(target, query=query, count=cnt)}],
        }

    # Guard / defend
    if any(k in low for k in ("difendimi", "proteggimi", "guardia", "guard me", "defend me", "protect me", "guard")):
        return {
            "reply": "Attivo la modalità guardia intorno a te." if it else "Guarding your perimeter.",
            "tool_calls": [{"name": "mc_companion_guard", "arguments": dict(target, radius=16.0)}],
        }

    # Attack
    if any(k in low for k in ("attacca", "colpisci", "uccidi", "attack", "kill", "fight")):
        mob = "hostile"
        for alias, mob_name in _MOB_ALIASES.items():
            if alias in low:
                mob = mob_name
                break
        return {
            "reply": f"Attacco il bersaglio {mob}!" if it else f"Engaging {mob}!",
            "tool_calls": [{"name": "mc_companion_attack", "arguments": dict(target, entity_type=mob)}],
        }

    # Craft
    if any(k in low for k in ("crafta", "crea ", "fabbrica", "craft ")):
        cnt = _extract_count(low, default=1)
        item = _extract_after_keywords(clean, ("crafta", "fabbrica", "craft", "crea"))
        item_id = item.lower().replace(" ", "_") if item else "torch"
        return {
            "reply": f"Provo a craftare {cnt} {item_id}." if it else f"Crafting {cnt} {item_id}.",
            "tool_calls": [{"name": "mc_companion_craft", "arguments": dict(target, item=item_id, count=cnt)}],
        }

    # Give item
    if any(k in low for k in ("dammi", "passami", "give me", "give ")):
        cnt = _extract_count(low, default=1)
        query = _extract_after_keywords(clean, ("dammi", "passami", "give me", "give")) or "torch"
        return {
            "reply": f"Ti passo {cnt} {query}." if it else f"Passing you {cnt} {query}.",
            "tool_calls": [{"name": "mc_companion_give", "arguments": dict(target, query=query, count=cnt)}],
        }

    # Equip
    if any(k in low for k in ("equipaggia", "armati", "equip")):
        query = _extract_after_keywords(clean, ("equipaggia", "equip")) or "auto"
        return {
            "reply": "Aggiorno l'equipaggiamento." if it else "Updating my equipment.",
            "tool_calls": [{"name": "mc_companion_equip", "arguments": dict(target, query=query)}],
        }

    # Server perf / lag audit
    if any(k in low for k in ("lag", "tps", "mspt", "perf", "audit", "prestazioni")):
        return {
            "reply": "Controllo TPS, MSPT e carico del server." if it else "Checking server TPS, MSPT, and load.",
            "tool_calls": [{"name": "mc_debug_server_perf", "arguments": {}}],
        }

    # Inspect area / block
    if any(k in low for k in ("area", "dintorni", "hotspot", "spawner", "entità intorno")):
        return {
            "reply": "Ispeziono l'area intorno a noi." if it else "Inspecting the surrounding area.",
            "tool_calls": [{"name": "mc_debug_inspect_area", "arguments": {"radius": 24}}],
        }

    # Inventory
    if any(k in low for k in ("inventario", "cosa hai", "inventory", "items")):
        return {
            "reply": "Controllo il mio inventario." if it else "Checking my inventory.",
            "tool_calls": [{"name": "mc_companion_inventory", "arguments": dict(target)}],
        }

    # Status
    if any(k in low for k in ("stato", "come stai", "vita", "salute", "status", "how are you", "hp")):
        return {
            "reply": "Controllo il mio stato attuale." if it else "Checking my current status.",
            "tool_calls": [{"name": "mc_companion_status", "arguments": dict(target)}],
        }

    # Greeting / help
    if any(k in low for k in ("ciao", "salve", "ehi", "buongiorno", "hello", "hey", "hi ", "help", "aiuto")) or low == "hi":
        if it:
            return {
                "reply": "Ciao! Posso seguirti, scavare, tagliare legna, difenderti, cambiare outfit, espressioni o pose GoGoLoco, oppure controllare TPS e lag.",
                "tool_calls": [],
            }
        return {
            "reply": "Hey! I can follow, mine, chop wood, guard you, switch outfits, expressions, or GoGoLoco poses, or audit server TPS and lag.",
            "tool_calls": [],
        }

    # Fallback: forward natural language order to in-game companion router
    return {
        "reply": f"Ricevuto: {clean}" if it else f"Got it: {clean}",
        "tool_calls": [{"name": "mc_companion_order", "arguments": dict(target, order=clean, lang=lang)}],
    }


def _load_companion_openai_tools() -> list[dict[str, Any]]:
    if not SCHEMA_PATH.is_file():
        return []
    bundle = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    allowed_prefixes = ("mc_companion_", "mc_debug_")
    allowed_exact = {"mc_state", "mc_vitals", "mc_hazards", "mc_entities", "mc_raycast"}
    tools: list[dict[str, Any]] = []
    for entry in bundle.get("openai", []):
        fn = entry.get("function", {})
        name = fn.get("name", "")
        if name.startswith(allowed_prefixes) or name in allowed_exact:
            tools.append(entry)
    return tools


def _summarize_tool_result(tool_name: str, result: Any, *, lang: str) -> str:
    it = _is_italian(lang)
    if not isinstance(result, dict):
        return ""
    if result.get("ok") is False:
        err = result.get("message") or result.get("error") or "errore"
        return f"Non ci sono riuscita: {err}" if it else f"I could not complete that: {err}"
    if tool_name == "mc_debug_server_perf":
        tps = result.get("tps")
        mspt = result.get("msptMean") or result.get("mspt")
        if tps is not None:
            if mspt is not None:
                return f"TPS {tps}, MSPT medio {mspt}." if it else f"TPS {tps}, mean MSPT {mspt}."
            return f"TPS attuale {tps}." if it else f"Current TPS is {tps}."
    if tool_name == "mc_companion_status":
        hp = result.get("health")
        task = result.get("activeTask") or result.get("statusText")
        if hp is not None:
            extra = f", task: {task}" if task else ""
            return f"Salute {hp}{extra}." if it else f"Health {hp}{extra}."
    if tool_name == "mc_companion_get_avatar_catalog":
        sets = result.get("outfitSets") or []
        names = [s.get("label") or s.get("path") for s in sets if isinstance(s, dict)]
        if names:
            return (
                f"Outfit disponibili: {', '.join(names)}."
                if it
                else f"Available outfits: {', '.join(names)}."
            )
    if tool_name == "mc_companion_list_gogoloco":
        cats = result.get("posesByCategory") or {}
        if isinstance(cats, dict) and cats:
            return (
                f"Categorie GoGoLoco: {', '.join(cats.keys())}."
                if it
                else f"GoGoLoco categories: {', '.join(cats.keys())}."
            )
    return ""


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"LLM HTTP {exc.code}: {detail}") from exc
    return json.loads(raw.decode("utf-8", errors="replace"))


def _compact(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


class ToolDispatcher:
    """Executes MCP-style tool calls directly against an :class:`OalgoMindClient`."""

    def __init__(self, client: OalgoMindClient, *, default_name: str | None = None) -> None:
        self.client = client
        self.default_name = default_name

    def call(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = dict(arguments or {})
        name = args.get("name") or self.default_name
        c = self.client

        dispatch_map: dict[str, Callable[[], dict[str, Any]]] = {
            "mc_companion_spawn": lambda: c.companion_spawn(
                preset=args.get("preset"),
                name=name,
                role=args.get("role"),
                skin_id=args.get("skin_id"),
                slim=args.get("slim"),
                personality=args.get("personality"),
                ai_mode=args.get("ai_mode"),
                auto_chat=args.get("auto_chat"),
                voice_enabled=args.get("voice_enabled"),
                x=args.get("x"),
                y=args.get("y"),
                z=args.get("z"),
            ),
            "mc_companion_dismiss": lambda: c.companion_dismiss(name=name, uuid=args.get("uuid"), all=bool(args.get("all", False))),
            "mc_companion_list": lambda: c.companion_list(all=bool(args.get("all", False))),
            "mc_companion_status": lambda: c.companion_status(name=name, uuid=args.get("uuid")),
            "mc_companion_say": lambda: c.companion_say(str(args.get("text", "")), name=name, uuid=args.get("uuid")),
            "mc_companion_order": lambda: c.companion_order(str(args.get("order", "")), name=name, uuid=args.get("uuid"), lang=args.get("lang")),
            "mc_companion_mode": lambda: c.companion_mode(str(args.get("mode", "hybrid")), name=name, uuid=args.get("uuid")),
            "mc_companion_teleport": lambda: c.companion_teleport(
                name=name, uuid=args.get("uuid"), x=args.get("x"), y=args.get("y"), z=args.get("z"), to_player=args.get("to_player")
            ),
            "mc_companion_follow": lambda: c.companion_follow(
                name=name, uuid=args.get("uuid"), target=args.get("target"), min_dist=args.get("min_dist"), max_dist=args.get("max_dist")
            ),
            "mc_companion_stay": lambda: c.companion_stay(name=name, uuid=args.get("uuid")),
            "mc_companion_goto": lambda: c.companion_goto(
                float(args["x"]), float(args["y"]), float(args["z"]), name=name, uuid=args.get("uuid"), tolerance=args.get("tolerance")
            ),
            "mc_companion_mine": lambda: c.companion_mine(
                str(args.get("query", "iron_ore")), count=int(args.get("count", 16)), radius=int(args.get("radius", 24)), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_chop": lambda: c.companion_chop(
                count=int(args.get("count", 16)), radius=int(args.get("radius", 24)), replant=bool(args.get("replant", True)), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_break": lambda: c.companion_break_block(int(args["x"]), int(args["y"]), int(args["z"]), name=name, uuid=args.get("uuid")),
            "mc_companion_place": lambda: c.companion_place_block(
                int(args["x"]), int(args["y"]), int(args["z"]), str(args["item"]), face=args.get("face"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_interact": lambda: c.companion_interact_block(
                int(args["x"]), int(args["y"]), int(args["z"]), face=args.get("face"), hand=args.get("hand"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_craft": lambda: c.companion_craft(str(args["item"]), count=int(args.get("count", 1)), name=name, uuid=args.get("uuid")),
            "mc_companion_store": lambda: c.companion_store(int(args["x"]), int(args["y"]), int(args["z"]), filter=args.get("filter"), name=name, uuid=args.get("uuid")),
            "mc_companion_take": lambda: c.companion_take(
                int(args["x"]), int(args["y"]), int(args["z"]), str(args["query"]), count=int(args.get("count", 64)), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_give": lambda: c.companion_give(
                str(args["query"]), count=int(args.get("count", 1)), name=name, uuid=args.get("uuid"), target=args.get("target")
            ),
            "mc_companion_equip": lambda: c.companion_equip(str(args.get("query", "auto")), name=name, uuid=args.get("uuid")),
            "mc_companion_attack": lambda: c.companion_attack(
                target_uuid=args.get("target_uuid"), entity_type=args.get("entity_type"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_guard": lambda: c.companion_guard(radius=float(args.get("radius", 16.0)), name=name, uuid=args.get("uuid"), target=args.get("target")),
            "mc_companion_build_schematic": lambda: c.companion_build_schematic(
                int(args["origin_x"]),
                int(args["origin_y"]),
                int(args["origin_z"]),
                schematic=args.get("schematic"),
                path=args.get("path"),
                dry_run=bool(args.get("dry_run", False)),
                name=name,
                uuid=args.get("uuid"),
            ),
            "mc_companion_inventory": lambda: c.companion_inventory(name=name, uuid=args.get("uuid")),
            "mc_companion_stop": lambda: c.companion_stop(name=name, uuid=args.get("uuid"), all=bool(args.get("all", False))),
            # --- 3D FBX Avatar, Outfit Sets, Toggles/Sliders & GoGoLoco ---
            "mc_companion_set_avatar": lambda: c.companion_set_avatar(
                str(args.get("model") or args.get("fbxModel") or ""), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_list_avatars": lambda: c.companion_list_avatars(),
            "mc_companion_get_avatar_catalog": lambda: c.rpc(
                "companion.get_avatar_catalog",
                _compact({"name": name, "uuid": args.get("uuid"), "model": args.get("model") or args.get("fbxModel")}),
            ),
            "mc_companion_apply_outfit_set": lambda: c.rpc(
                "companion.apply_outfit_set",
                _compact(
                    {
                        "name": name,
                        "uuid": args.get("uuid"),
                        "preset": args.get("preset") or args.get("outfit_set") or args.get("path") or "",
                    }
                ),
            ),
            "mc_companion_set_outfit": lambda: c.companion_set_outfit(
                path=args.get("path") or args.get("togglePath"),
                value=args.get("value"),
                enabled=args.get("enabled"),
                reset=bool(args.get("reset", False)),
                name=name,
                uuid=args.get("uuid"),
            ),
            "mc_companion_set_outfit_batch": lambda: c.rpc(
                "companion.set_outfit_batch",
                _compact(
                    {
                        "name": name,
                        "uuid": args.get("uuid"),
                        "values": args.get("values") or args.get("overrides") or args.get("toggles") or {},
                    }
                ),
            ),
            "mc_companion_list_outfits": lambda: c.companion_list_outfits(
                model=args.get("model") or args.get("fbxModel"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_reset_outfit": lambda: c.rpc(
                "companion.reset_outfit",
                _compact({"name": name, "uuid": args.get("uuid")}),
            ),
            "mc_companion_set_pose": lambda: c.companion_set_pose(
                str(args.get("pose") or args.get("fbxPose") or "off"), name=name, uuid=args.get("uuid")
            ),
            "mc_companion_set_gogoloco": lambda: c.rpc(
                "companion.set_gogoloco",
                _compact(
                    {
                        "name": name,
                        "uuid": args.get("uuid"),
                        "pose": args.get("pose"),
                        "heightOffset": args.get("height_offset") if "height_offset" in args else args.get("heightOffset"),
                        "poseLock": args.get("pose_lock") if "pose_lock" in args else args.get("poseLock"),
                        "autoStand": args.get("auto_stand") if "auto_stand" in args else args.get("autoStand"),
                    }
                ),
            ),
            "mc_companion_list_gogoloco": lambda: c.rpc(
                "companion.list_gogoloco",
                _compact({"name": name, "uuid": args.get("uuid")}),
            ),
            "mc_companion_compound_appearance": lambda: c.rpc(
                "companion.compound_appearance",
                _compact(
                    {
                        "name": name,
                        "uuid": args.get("uuid"),
                        "outfit_set": args.get("outfit_set") or args.get("outfitSet") or args.get("preset"),
                        "toggles": args.get("toggles") or args.get("values"),
                        "expression": args.get("expression"),
                        "pose": args.get("pose"),
                        "height_offset": args.get("height_offset") if "height_offset" in args else args.get("heightOffset"),
                        "pose_lock": args.get("pose_lock") if "pose_lock" in args else args.get("poseLock"),
                        "auto_stand": args.get("auto_stand") if "auto_stand" in args else args.get("autoStand"),
                    }
                ),
            ),
            "mc_companion_set_expression": lambda: c.rpc(
                "companion.set_expression",
                _compact(
                    {
                        "name": name,
                        "uuid": args.get("uuid"),
                        "expression": args.get("expression") or args.get("path") or "clear",
                        "duration_sec": args.get("duration_sec") if "duration_sec" in args else args.get("durationSec"),
                    }
                ),
            ),
            "mc_companion_set_auto_emote": lambda: c.rpc(
                "companion.set_auto_emote",
                _compact(
                    {
                        "name": name,
                        "uuid": args.get("uuid"),
                        "auto_emotes": args.get("auto_emotes") if "auto_emotes" in args else args.get("autoEmotes"),
                        "auto_idle_pose": args.get("auto_idle_pose") if "auto_idle_pose" in args else args.get("autoIdlePose"),
                        "idle_delay_sec": args.get("idle_delay_sec") if "idle_delay_sec" in args else args.get("idleDelaySec"),
                    }
                ),
            ),
            "mc_companion_save_favorite_outfit": lambda: c.rpc(
                "companion.save_favorite_outfit",
                _compact({"name": name, "uuid": args.get("uuid"), "slot": args.get("slot") or "default"}),
            ),
            "mc_companion_apply_favorite_outfit": lambda: c.rpc(
                "companion.apply_favorite_outfit",
                _compact({"name": name, "uuid": args.get("uuid"), "slot": args.get("slot") or "default"}),
            ),
            # --- Voice & Debug ---
            "mc_companion_voice_status": lambda: c.companion_voice_status(),
            "mc_companion_voice_recent": lambda: c.companion_voice_recent(limit=int(args.get("limit", 20)), since=args.get("since")),
            "mc_companion_voice_stop": lambda: c.companion_voice_stop(name=name, uuid=args.get("uuid"), all=bool(args.get("all", False))),
            "mc_companion_voice_config": lambda: c.companion_voice_config(
                hearing_enabled=args.get("hearing_enabled"),
                hearing_radius=args.get("hearing_radius"),
                voice_distance=args.get("voice_distance"),
                allow_group_chat=args.get("allow_group_chat"),
                muted=args.get("muted"),
                player_uuid=args.get("player_uuid"),
            ),
            "mc_debug_inspect_block": lambda: c.debug_inspect_block(int(args["x"]), int(args["y"]), int(args["z"]), dimension=args.get("dimension")),
            "mc_debug_inspect_entity": lambda: c.debug_inspect_entity(entity_uuid=args.get("entity_uuid"), entity_id=args.get("entity_id"), name=args.get("name")),
            "mc_debug_inspect_area": lambda: c.debug_inspect_area(
                x=args.get("x"), y=args.get("y"), z=args.get("z"), radius=int(args.get("radius", 24)), dimension=args.get("dimension")
            ),
            "mc_debug_test_block": lambda: c.debug_test_block(
                str(args["block_id"]),
                x=args.get("x"),
                y=args.get("y"),
                z=args.get("z"),
                interact=bool(args.get("interact", True)),
                cleanup=bool(args.get("cleanup", True)),
                name=name,
            ),
            "mc_debug_test_item": lambda: c.debug_test_item(str(args["item_id"]), action=str(args.get("action", "inspect")), name=name),
            "mc_debug_test_recipe": lambda: c.debug_test_recipe(str(args["recipe_or_item"])),
            "mc_debug_test_entity": lambda: c.debug_test_entity(str(args["entity_type"]), cleanup=bool(args.get("cleanup", True)), name=name),
            "mc_debug_audit_mod": lambda: c.debug_audit_mod(str(args["mod_id"]), radius=int(args.get("radius", 32))),
            "mc_debug_server_perf": lambda: c.debug_server_perf(),
            "mc_debug_server_logs": lambda: c.debug_server_logs(limit=int(args.get("limit", 50)), level=args.get("level"), search=args.get("search")),
            "mc_state": lambda: c.state(include_inventory=bool(args.get("include_inventory", False))),
            "mc_vitals": lambda: c.vitals(),
            "mc_hazards": lambda: c.hazards(radius=int(args.get("radius", 8))),
            "mc_entities": lambda: c.entities(radius=float(args.get("radius", 48.0)), filter=args.get("filter")),
            "mc_raycast": lambda: c.raycast(distance=float(args.get("distance", 32.0))),
        }

        fn = dispatch_map.get(tool_name)
        if fn is None:
            return {"ok": False, "error": "UNKNOWN_TOOL", "tool": tool_name}
        try:
            return fn()
        except OalgoMindError as exc:
            return {"ok": False, "error": "RPC_ERROR", "message": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": "TOOL_ERROR", "message": str(exc)}


class CompanionBrain:
    """Real-time Voice-to-AI-to-Voice & Chat orchestrator over OalgoMind SSE events."""

    def __init__(
        self,
        client: OalgoMindClient,
        *,
        provider: str = "local",
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        stt_backend: str = "auto",
        tts_backend: str = "auto",
        voice: str | None = None,
        speed: float = 1.0,
        pitch: float = 0.0,
        style: str | None = None,
        max_sentence_chars: int = 220,
        lang: str = "it",
        companion_name: str = "Kaira",
        preset: str = "kaira",
        barge_in: bool = False,
        speak_enabled: bool = True,
        system_prompt: str | None = None,
        alert_cooldown_s: float = 8.0,
        avatar_cache_ttl_s: float = 15.0,
        tts_fn: Callable[..., dict[str, Any]] | None = None,
        stt_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.client = client
        self.provider = provider.strip().lower()
        self.stt_backend = stt_backend.strip().lower()
        self.tts_backend = tts_backend.strip().lower()
        self.voice = voice
        self.speed = float(speed)
        self.pitch = float(pitch)
        self.style = style
        self.max_sentence_chars = max(40, int(max_sentence_chars))
        self.lang = lang.strip().lower() or "it"
        self.companion_name = companion_name
        self.preset = preset
        self.barge_in = bool(barge_in)
        self.speak_enabled = bool(speak_enabled)
        self.alert_cooldown_s = float(alert_cooldown_s)
        self.avatar_cache_ttl_s = max(0.0, float(avatar_cache_ttl_s))
        self.dispatcher = ToolDispatcher(client, default_name=companion_name)
        self.tts_fn = tts_fn or voice_io.synthesize_speech
        self.stt_fn = stt_fn or voice_io.transcribe_audio

        if self.provider == "player2":
            self.base_url = (base_url or os.environ.get("PLAYER2_URL") or DEFAULT_PLAYER2_URL).rstrip("/")
            self.api_key_env = "PLAYER2_API_KEY"
            self.model = model or "default"
        else:
            self.base_url = (
                base_url
                or os.environ.get("OPENAI_BASE_URL")
                or os.environ.get("LLM_BASE_URL")
                or DEFAULT_OPENAI_BASE_URL
            ).rstrip("/")
            self.api_key_env = api_key_env
            self.model = model or os.environ.get("OPENAI_MODEL") or os.environ.get("LLM_MODEL") or DEFAULT_OPENAI_MODEL

        self.system_prompt = system_prompt or (
            DEFAULT_SYSTEM_PROMPT_IT if _is_italian(self.lang) else DEFAULT_SYSTEM_PROMPT_EN
        )
        self._tools_schema = _load_companion_openai_tools() if self.provider in ("openai", "player2") else []
        self._history: list[dict[str, Any]] = []
        self._seen_ids: set[str] = set()
        self._last_alert_ts: dict[str, float] = {}
        self._avatar_cache: dict[str, tuple[float, str]] = {}
        self.stats = {
            "events_processed": 0,
            "voice_heard": 0,
            "chat_events": 0,
            "alerts": 0,
            "ptt_events": 0,
            "tool_calls": 0,
            "replies_sent": 0,
            "tts_sent": 0,
            "tts_requests": 0,
            "barge_ins": 0,
        }

    def ensure_spawned(self) -> dict[str, Any]:
        """Spawn the configured companion if not already active."""
        try:
            listing = self.client.companion_list()
            items = listing.get("companions") or listing.get("list") or []
            for entry in items:
                if isinstance(entry, dict) and str(entry.get("name", "")).lower() == self.companion_name.lower():
                    return {"ok": True, "alreadySpawned": True, "name": self.companion_name}
        except Exception:
            pass
        return self.client.companion_spawn(preset=self.preset, name=self.companion_name, ai_mode="external")

    def invalidate_avatar_cache(self, companion_name: str | None = None) -> None:
        if companion_name:
            self._avatar_cache.pop(companion_name.lower(), None)
        else:
            self._avatar_cache.clear()

    def build_live_system_prompt(
        self,
        *,
        companion_name: str | None = None,
        event_context: dict[str, Any] | None = None,
    ) -> str:
        """Build the system prompt enriched with live 3D avatar catalog & GoGoLoco state."""
        target = companion_name or self.companion_name
        block = self._resolve_avatar_prompt_block(target, event_context=event_context)
        if not block:
            return self.system_prompt
        return f"{self.system_prompt}\n\n{block}"

    def _resolve_avatar_prompt_block(
        self,
        companion_name: str,
        *,
        event_context: dict[str, Any] | None = None,
    ) -> str:
        # 1. Prefer fresh avatarContext attached directly to the SSE event when present.
        if isinstance(event_context, dict):
            ev_avatar = event_context.get("avatarContext")
            if isinstance(ev_avatar, dict):
                formatted = format_avatar_catalog_for_prompt(ev_avatar)
                if formatted:
                    self._avatar_cache[companion_name.lower()] = (time.monotonic(), formatted)
                    return formatted

        # 2. Check short TTL cache to avoid redundant RPC round-trips within rapid turns.
        cache_key = companion_name.lower()
        now = time.monotonic()
        cached = self._avatar_cache.get(cache_key)
        if cached and (now - cached[0]) < self.avatar_cache_ttl_s:
            return cached[1]

        # 3. Query live server-safe companion.get_avatar_catalog RPC.
        try:
            catalog = self.client.rpc("companion.get_avatar_catalog", {"name": companion_name})
            if isinstance(catalog, dict) and catalog.get("ok") is not False:
                formatted = format_avatar_catalog_for_prompt(catalog)
                if formatted:
                    self._avatar_cache[cache_key] = (now, formatted)
                    return formatted
        except Exception:
            pass

        return cached[1] if cached else ""

    def _read_api_key(self) -> str:
        for env_name in (self.api_key_env, "OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def _maybe_barge_in(self) -> None:
        if not self.barge_in:
            return
        try:
            self.client.companion_voice_stop(name=self.companion_name)
            self.stats["barge_ins"] += 1
        except Exception as exc:
            _log(f"barge-in stop failed: {exc}")

    def _speak_text(
        self,
        text: str,
        *,
        companion_name: str | None = None,
        companion_uuid: str | None = None,
        interrupt: bool = False,
        speed: float | None = None,
        pitch: float | None = None,
        style: str | None = None,
        voice: str | None = None,
        lang: str | None = None,
    ) -> tuple[int, dict[str, Any] | None]:
        """Sanitize text, split into streaming sentences, and queue first sentence immediately."""
        sanitized = voice_io.sanitize_for_speech(text)
        sentences = voice_io.split_into_sentences(sanitized, max_chars=self.max_sentence_chars)
        if not sentences:
            return 0, None

        use_speed = self.speed if speed is None else float(speed)
        use_pitch = self.pitch if pitch is None else float(pitch)
        use_style = self.style if style is None else style
        use_voice = self.voice if voice is None else voice
        use_lang = self.lang if lang is None else str(lang)

        sent = 0
        last_err: dict[str, Any] | None = None
        for idx, sentence in enumerate(sentences):
            tts_res = self.tts_fn(
                sentence,
                backend=self.tts_backend,
                lang=use_lang,
                voice=use_voice,
                speed=use_speed,
                pitch=use_pitch,
                style=use_style,
            )
            if tts_res.get("ok") and tts_res.get("wav_base64"):
                try:
                    self.client.companion_speak_audio(
                        tts_res["wav_base64"],
                        fmt="wav",
                        label=sentence[:120],
                        interrupt=(interrupt if idx == 0 else False),
                        name=str(companion_name) if companion_name else None,
                        uuid=str(companion_uuid) if companion_uuid else None,
                    )
                    self.stats["tts_sent"] += 1
                    sent += 1
                except Exception as exc:
                    _log(f"companion.speak_audio failed: {exc}")
                    last_err = {"ok": False, "error": "SPEAK_AUDIO_FAILED", "message": str(exc)}
            elif not tts_res.get("ok"):
                _log(f"TTS unavailable ({tts_res.get('error')}): {tts_res.get('message')}")
                last_err = {
                    "ok": False,
                    "error": tts_res.get("error", "TTS_FAILED"),
                    "message": tts_res.get("message", "TTS synthesis failed"),
                }
        return sent, last_err

    def _respond(self, text: str, *, companion_name: str | None = None, interrupt: bool = False) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        target = companion_name or self.companion_name
        try:
            self.client.companion_say(clean, name=target)
            self.stats["replies_sent"] += 1
        except Exception as exc:
            _log(f"companion.say failed: {exc}")

        if self.speak_enabled:
            self._speak_text(clean, companion_name=target, interrupt=interrupt or self.barge_in)

    def _ask_openai_compat(
        self,
        user_text: str,
        *,
        companion_name: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        api_key = self._read_api_key()
        headers: dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if self.provider == "player2":
            headers["player2-game-key"] = "oalgomind"

        target = companion_name or self.companion_name
        live_sys_prompt = self.build_live_system_prompt(companion_name=target, event_context=context)
        messages: list[dict[str, Any]] = [{"role": "system", "content": live_sys_prompt}]
        messages.extend(self._history[-8:])
        user_content = user_text
        if context:
            # Strip large promptContext from user message (already injected into system prompt)
            slim_ctx = {k: v for k, v in context.items() if k != "avatarContext"}
            if slim_ctx:
                ctx_json = json.dumps(slim_ctx, ensure_ascii=False)[:1200]
                user_content = f"{user_text}\n\n[context: {ctx_json}]"
        messages.append({"role": "user", "content": user_content})

        endpoint = (
            f"{self.base_url}/chat/completions"
            if self.base_url.endswith("/v1")
            else f"{self.base_url}/v1/chat/completions"
        )
        executed: list[dict[str, Any]] = []
        final_reply = ""

        for _round in range(5):
            payload: dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "temperature": 0.4,
            }
            if self._tools_schema and self.provider == "openai":
                payload["tools"] = self._tools_schema
                payload["tool_choice"] = "auto"

            resp = _http_post_json(endpoint, payload, headers=headers, timeout=45.0)
            choices = resp.get("choices") or []
            if not choices:
                break
            msg = choices[0].get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            content = msg.get("content") or ""
            if tool_calls:
                messages.append(msg)
                for tc in tool_calls:
                    fn = tc.get("function") or {}
                    t_name = str(fn.get("name") or "")
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        t_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except json.JSONDecodeError:
                        t_args = {}
                    res = self.dispatcher.call(t_name, t_args)
                    self.stats["tool_calls"] += 1
                    if t_name in AVATAR_MUTATING_TOOLS:
                        self.invalidate_avatar_cache(target)
                    executed.append({"tool": t_name, "result": res})
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", t_name),
                            "content": json.dumps(res, ensure_ascii=False)[:2400],
                        }
                    )
                continue
            final_reply = str(content).strip()
            break

        self._history.append({"role": "user", "content": user_text})
        if final_reply:
            self._history.append({"role": "assistant", "content": final_reply})
        return final_reply, executed

    def process_user_input(
        self,
        text: str,
        *,
        speaker: str = "player",
        companion_name: str | None = None,
        context: dict[str, Any] | None = None,
        interrupt: bool = False,
    ) -> dict[str, Any]:
        """Plan and execute a single chat or transcribed-voice utterance."""
        clean = (text or "").strip()
        if not clean:
            return {"ok": True, "skipped": True}
        target = companion_name or self.companion_name

        if self.provider == "local":
            plan = plan_local(clean, lang=self.lang, companion_name=target)
            reply = str(plan.get("reply") or "")
            executed: list[dict[str, Any]] = []
            for tc in plan.get("tool_calls", []):
                res = self.dispatcher.call(tc["name"], tc.get("arguments"))
                self.stats["tool_calls"] += 1
                if tc["name"] in AVATAR_MUTATING_TOOLS:
                    self.invalidate_avatar_cache(target)
                executed.append({"tool": tc["name"], "result": res})
                extra = _summarize_tool_result(tc["name"], res, lang=self.lang)
                if extra and tc["name"] in (
                    "mc_debug_server_perf",
                    "mc_companion_status",
                    "mc_companion_get_avatar_catalog",
                    "mc_companion_list_gogoloco",
                ):
                    reply = extra
                elif res.get("ok") is False and extra:
                    reply = extra
            if not plan.get("mute_tts") and reply:
                self._respond(reply, companion_name=target, interrupt=interrupt)
            return {"ok": True, "provider": "local", "reply": reply, "executed": executed}

        try:
            reply, executed = self._ask_openai_compat(
                f"{speaker}: {clean}", companion_name=target, context=context
            )
        except Exception as exc:
            _log(f"Provider {self.provider!r} failed ({exc}); falling back to local planner")
            fallback = plan_local(clean, lang=self.lang, companion_name=target)
            reply = str(fallback.get("reply") or "")
            executed = []
            for tc in fallback.get("tool_calls", []):
                res = self.dispatcher.call(tc["name"], tc.get("arguments"))
                self.stats["tool_calls"] += 1
                if tc["name"] in AVATAR_MUTATING_TOOLS:
                    self.invalidate_avatar_cache(target)
                executed.append({"tool": tc["name"], "result": res})
        if reply:
            self._respond(reply, companion_name=target, interrupt=interrupt)
        return {"ok": True, "provider": self.provider, "reply": reply, "executed": executed}

    def handle_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Handle a single SSE event dictionary from ``/events``."""
        topic = str(event.get("topic") or "").lower()
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        self.stats["events_processed"] += 1

        if topic == "companion.chat":
            self.stats["chat_events"] += 1
            msg_id = str(data.get("id") or data.get("messageId") or event.get("seq") or "")
            if msg_id and f"chat:{msg_id}" in self._seen_ids:
                return {"ok": True, "duplicate": True}
            if msg_id:
                self._seen_ids.add(f"chat:{msg_id}")
            sender = str(data.get("playerName") or data.get("sender") or data.get("player") or "player")
            text = str(data.get("message") or data.get("text") or data.get("rawText") or "")
            target = data.get("companionName") or data.get("name") or self.companion_name
            ctx: dict[str, Any] = {}
            nearby = data.get("nearbyContext") if isinstance(data.get("nearbyContext"), dict) else data.get("context")
            if isinstance(nearby, dict):
                ctx.update(nearby)
            if isinstance(data.get("avatarContext"), dict):
                ctx["avatarContext"] = data["avatarContext"]
            if not text.strip():
                return {"ok": True, "skipped": True}
            self._maybe_barge_in()
            return self.process_user_input(
                text,
                speaker=sender,
                companion_name=str(target),
                context=ctx or None,
            )

        if topic == "companion.voice_heard":
            self.stats["voice_heard"] += 1
            utt_id = str(data.get("utterance_id") or data.get("utteranceId") or data.get("id") or "")
            if utt_id and f"utt:{utt_id}" in self._seen_ids:
                return {"ok": True, "duplicate": True}
            if utt_id:
                self._seen_ids.add(f"utt:{utt_id}")

            self._maybe_barge_in()
            transcript = str(data.get("transcript") or data.get("text") or "").strip()
            if not transcript:
                raw_b64 = data.get("audioBase64") or data.get("wavBase64") or data.get("audio_base64")
                if not raw_b64 and utt_id:
                    try:
                        audio_res = self.client.companion_voice_audio(utt_id)
                        raw_b64 = (
                            audio_res.get("audioBase64")
                            or audio_res.get("base64")
                            or audio_res.get("data")
                        )
                    except Exception as exc:
                        return {"ok": False, "error": "AUDIO_FETCH_FAILED", "message": str(exc)}
                if not raw_b64 or not isinstance(raw_b64, str):
                    return {"ok": False, "error": "MISSING_AUDIO", "utterance_id": utt_id}
                try:
                    wav_bytes = base64.b64decode(raw_b64)
                except Exception as exc:
                    return {"ok": False, "error": "INVALID_AUDIO_BASE64", "message": str(exc)}
                stt_res = self.stt_fn(wav_bytes, backend=self.stt_backend, lang=self.lang)
                if not stt_res.get("ok"):
                    return {"ok": False, "error": stt_res.get("error", "STT_FAILED"), "message": stt_res.get("message")}
                transcript = str(stt_res.get("text") or "").strip()
            if not transcript:
                return {"ok": True, "silent": True, "utterance_id": utt_id}
            speaker = str(data.get("speaker_name") or data.get("speakerName") or data.get("speaker") or "player")
            target = data.get("companionName") or data.get("companion_name") or self.companion_name
            return self.process_user_input(
                transcript,
                speaker=speaker,
                companion_name=str(target),
                context={"utterance_id": utt_id, "whispering": bool(data.get("whispering", False))},
                interrupt=self.barge_in,
            )

        if topic == "companion.tts_request":
            self.stats["tts_requests"] += 1
            text = str(data.get("text") or "").strip()
            if not text:
                return {"ok": True, "skipped": True}
            if not self.speak_enabled:
                return {"ok": True, "skipped": True, "reason": "speak_disabled"}
            target_name = data.get("companionName") or data.get("name") or self.companion_name
            target_uuid = data.get("companionUuid") or data.get("uuid")
            sent, err = self._speak_text(
                text,
                companion_name=str(target_name) if target_name else None,
                companion_uuid=str(target_uuid) if target_uuid else None,
                interrupt=bool(data.get("interrupt", self.barge_in)),
                speed=data.get("speed"),
                pitch=data.get("pitch"),
                style=data.get("style"),
                voice=data.get("voice"),
                lang=data.get("lang"),
            )
            if sent == 0:
                return err or {"ok": True, "skipped": True, "reason": "empty_after_sanitize"}
            return {"ok": True, "tts_only": True, "companionName": target_name, "sentences": sent}

        if topic == "companion.voice_ptt":
            self.stats["ptt_events"] += 1
            state = str(data.get("state") or data.get("action") or "").lower()
            if state == "start":
                self._maybe_barge_in()
            return {"ok": True, "ptt_state": state}

        if topic == "companion.alert":
            self.stats["alerts"] += 1
            kind = str(data.get("kind") or data.get("type") or "alert")
            now = time.monotonic()
            prev = self._last_alert_ts.get(kind, 0.0)
            if now - prev < self.alert_cooldown_s:
                return {"ok": True, "throttled": True, "kind": kind}
            self._last_alert_ts[kind] = now
            msg = str(data.get("message") or data.get("text") or "").strip()
            if msg:
                target = data.get("companionName") or self.companion_name
                self._respond(msg, companion_name=str(target), interrupt=False)
            return {"ok": True, "alert": kind, "message": msg}

        return {"ok": True, "ignored": topic}

    def run_forever(self, *, stop_event: threading.Event | None = None, auto_spawn: bool = False) -> int:
        if auto_spawn:
            try:
                _log(f"Ensuring companion '{self.companion_name}' ({self.preset}) is spawned...")
                res = self.ensure_spawned()
                _log(f"Spawn status: ok={res.get('ok', True)} already={res.get('alreadySpawned', False)}")
            except Exception as exc:
                _log(f"Auto-spawn warning: {exc}")

        _log(
            f"Listening on {self.client.base_url}/events "
            f"(provider={self.provider}, stt={self.stt_backend}, tts={self.tts_backend}, lang={self.lang}, barge_in={self.barge_in})"
        )
        for ev in self.client.stream_events(
            topics=DEFAULT_SUBSCRIBED_TOPICS,
            reconnect=True,
            stop_event=stop_event,
        ):
            try:
                out = self.handle_event(dict(ev))
                if out.get("ok") is False:
                    _log(f"Event {ev.topic} error: {out.get('error')} {out.get('message', '')}")
            except Exception as exc:
                _log(f"Error handling event {ev.topic}: {exc}")
        return 0


def run_self_test() -> int:
    """Run offline self-test exercising SSE handling, IT/EN planner (including avatar/GoGoLoco), barge-in, and mock RPC dispatch."""
    import http.server

    calls: list[tuple[str, dict[str, Any]]] = []
    fake_wav = voice_io.generate_sine_wav(440.0, 0.2, 16000, 0.2)
    fake_wav_b64 = base64.b64encode(fake_wav).decode("ascii")
    token = "selftest-token"

    sse_events = [
        {
            "seq": 1,
            "topic": "companion.chat",
            "data": {
                "companionUuid": "comp-1",
                "companionName": "Kaira",
                "playerName": "tester",
                "message": "seguimi",
                "rawText": "@Kaira seguimi",
                "nearbyContext": {"dimension": "minecraft:overworld", "x": 1.0, "y": 64.0, "z": 2.0},
            },
        },
        {
            "seq": 2,
            "topic": "companion.voice_heard",
            "data": {
                "utterance_id": "u1",
                "speaker_name": "tester",
                "speaker_uuid": "p-1",
                "duration_ms": 600,
                "rms": 1200.0,
                "whispering": False,
                "timestamp_ms": 1700000002000,
                "audio_bytes": len(fake_wav),
                "companion_ids": ["comp-1"],
            },
        },
        {"seq": 3, "topic": "companion.voice_ptt", "data": {"state": "start"}},
        {"seq": 4, "topic": "companion.alert", "data": {"kind": "low_hp", "message": "Attenzione, salute bassa!"}},
        {
            "seq": 5,
            "topic": "companion.chat",
            "data": {
                "companionUuid": "comp-1",
                "companionName": "Kaira",
                "playerName": "tester",
                "message": "check server lag",
            },
        },
        {
            "seq": 6,
            "topic": "companion.tts_request",
            "data": {"companionUuid": "comp-1", "companionName": "Kaira", "text": "Test voce da web console"},
        },
    ]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/events"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for ev in sse_events:
                    frame = f"id: {ev['seq']}\nevent: {ev['topic']}\ndata: {json.dumps(ev)}\n\n"
                    self.wfile.write(frame.encode("utf-8"))
                self.wfile.flush()
                return
            self._send_json(404, {"ok": False})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            method = body.get("method", "")
            params = body.get("params") or {}
            calls.append((method, params))
            if method == "companion.voice_audio":
                self._send_json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"ok": True, "utteranceId": params.get("utteranceId"), "format": "wav", "sampleRate": 16000, "bytes": len(fake_wav), "audioBase64": fake_wav_b64}})
            elif method == "debug.server_perf":
                self._send_json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"ok": True, "tps": 20.0, "msptMean": 4.5}})
            elif method == "companion.get_avatar_catalog":
                self._send_json(
                    200,
                    {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {
                            "ok": True,
                            "model": "DemoAvatar",
                            "catalogSource": "synced_c2s",
                            "activeOutfitSet": "Outfit Sets/Casual",
                            "activeExpression": "Expressions/Smile",
                            "autoEmotes": True,
                            "autoIdlePose": True,
                            "idleDelaySec": 20,
                            "favoriteOutfits": ["default", "rave"],
                            "outfitSets": [{"path": "Outfit Sets/Casual", "label": "Casual", "active": True}],
                            "toggles": [{"path": "Body/Wings", "label": "Wings", "category": "Body", "active": False, "value": 0.0}],
                            "expressions": [{"path": "Expressions/Smile", "label": "Smile", "active": True, "value": 1.0}],
                            "gogoloco": {
                                "current": {"pose": "off", "heightOffset": 0.0, "poseLock": False, "autoStand": True},
                                "posesByCategory": {"sit": ["sit_floor", "sit_crossed"]},
                            },
                        },
                    },
                )
            else:
                self._send_json(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": {"ok": True}})

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = int(server.server_address[1])
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        client = OalgoMindClient(base_url=f"http://127.0.0.1:{port}", token=token, timeout=5.0, max_retries=0)
        brain = CompanionBrain(
            client,
            provider="local",
            lang="it",
            companion_name="Kaira",
            barge_in=True,
            tts_fn=lambda text, **kw: {"ok": True, "wav_base64": fake_wav_b64, "backend": "mock"},
            stt_fn=lambda wav, **kw: {"ok": True, "text": "scava 6 diamanti", "backend": "mock"},
        )
        for ev in client.stream_events(topics=DEFAULT_SUBSCRIBED_TOPICS, reconnect=False, timeout=5.0):
            brain.handle_event(dict(ev))

        methods = [m for m, _ in calls]
        assert "companion.follow" in methods, methods
        assert "companion.voice_audio" in methods, methods
        assert "companion.mine" in methods, methods
        assert "companion.voice_stop" in methods, methods
        assert "companion.say" in methods, methods
        assert "companion.speak_audio" in methods, methods
        assert "debug.server_perf" in methods, methods
        assert brain.stats["tts_requests"] == 1, brain.stats
        # tts_request must send speak_audio WITHOUT duplicating companion.say
        assert methods.count("companion.speak_audio") == 5, methods
        assert methods.count("companion.say") == 4, methods
        tts_call = [p for m, p in calls if m == "companion.speak_audio"][-1]
        assert tts_call.get("uuid") == "comp-1" and tts_call.get("label") == "Test voce da web console", tts_call

        # Verify live system prompt includes avatar catalog, synced_c2s source, auto-emotes, favorites & GoGoLoco state
        live_prompt = brain.build_live_system_prompt(companion_name="Kaira")
        assert "DemoAvatar" in live_prompt, live_prompt
        assert "synced_c2s" in live_prompt, live_prompt
        assert "Outfit Sets/Casual" in live_prompt, live_prompt
        assert "Active Expression: Expressions/Smile" in live_prompt, live_prompt
        assert "autoEmotes=True" in live_prompt, live_prompt
        assert "default, rave" in live_prompt, live_prompt
        assert "Body/Wings=OFF" in live_prompt, live_prompt
        assert "sit_floor" in live_prompt, live_prompt

        # Quick English + Italian planner verification (world + avatar + GoGoLoco)
        en_chop = plan_local("chop 10 wood please", lang="en", companion_name="Kaira")
        assert en_chop["tool_calls"][0]["name"] == "mc_companion_chop"
        assert en_chop["tool_calls"][0]["arguments"]["count"] == 10
        it_mute = plan_local("zitta un attimo", lang="it", companion_name="Kaira")
        assert it_mute.get("mute_tts") is True
        it_outfit = plan_local("cambia outfit in Streetwear", lang="it", companion_name="Kaira")
        assert it_outfit["tool_calls"][0]["name"] == "mc_companion_apply_outfit_set"
        it_sit = plan_local("siediti sul pavimento", lang="it", companion_name="Kaira")
        assert it_sit["tool_calls"][0]["name"] == "mc_companion_set_gogoloco"
        assert it_sit["tool_calls"][0]["arguments"]["pose"] == "sit_floor"
        it_lock = plan_local("blocca la posa", lang="it", companion_name="Kaira")
        assert it_lock["tool_calls"][0]["arguments"]["pose_lock"] is True
        it_smile = plan_local("sorridi", lang="it", companion_name="Kaira")
        assert it_smile["tool_calls"][0]["name"] == "mc_companion_set_outfit"
        assert it_smile["tool_calls"][0]["arguments"]["enabled"] is True

        # Compound IT & EN multi-action single-turn execution
        it_comp = plan_local(
            "metti la tuta rave con glow blu, attiva le ali, sorridi e siediti a gambe incrociate",
            lang="it",
            companion_name="Kaira",
        )
        assert len(it_comp["tool_calls"]) == 1, it_comp
        assert it_comp["tool_calls"][0]["name"] == "mc_companion_compound_appearance", it_comp
        it_args = it_comp["tool_calls"][0]["arguments"]
        assert it_args["outfit_set"] == "tuta rave", it_args
        assert it_args["toggles"]["glow blu"] == 1.0, it_args
        assert it_args["toggles"]["ali"] == 1.0, it_args
        assert it_args["expression"] == "Smile", it_args
        assert it_args["pose"] == "sit_crossed", it_args

        en_comp = plan_local(
            "wear Cyber Neon with blue glow, enable wings, smile and sit cross-legged",
            lang="en",
            companion_name="Kaira",
        )
        assert len(en_comp["tool_calls"]) == 1, en_comp
        assert en_comp["tool_calls"][0]["name"] == "mc_companion_compound_appearance", en_comp
        en_args = en_comp["tool_calls"][0]["arguments"]
        assert en_args["outfit_set"] == "Cyber Neon", en_args
        assert en_args["toggles"]["blue glow"] == 1.0, en_args
        assert en_args["toggles"]["wings"] == 1.0, en_args
        assert en_args["expression"] == "Smile", en_args
        assert en_args["pose"] == "sit_crossed", en_args

        # Favorite outfit memory save & recall (IT + EN, named & default slot)
        it_save_fav = plan_local("salva questo outfit come preferito rave", lang="it", companion_name="Kaira")
        assert it_save_fav["tool_calls"][0]["name"] == "mc_companion_save_favorite_outfit", it_save_fav
        assert it_save_fav["tool_calls"][0]["arguments"]["slot"] == "rave", it_save_fav

        it_apply_fav = plan_local("metti il tuo outfit preferito rave", lang="it", companion_name="Kaira")
        assert it_apply_fav["tool_calls"][0]["name"] == "mc_companion_apply_favorite_outfit", it_apply_fav
        assert it_apply_fav["tool_calls"][0]["arguments"]["slot"] == "rave", it_apply_fav

        en_save_fav = plan_local("save this outfit as favorite combat", lang="en", companion_name="Kaira")
        assert en_save_fav["tool_calls"][0]["name"] == "mc_companion_save_favorite_outfit", en_save_fav
        assert en_save_fav["tool_calls"][0]["arguments"]["slot"] == "combat", en_save_fav

        en_apply_fav = plan_local("wear your favorite outfit", lang="en", companion_name="Kaira")
        assert en_apply_fav["tool_calls"][0]["name"] == "mc_companion_apply_favorite_outfit", en_apply_fav
        assert en_apply_fav["tool_calls"][0]["arguments"]["slot"] == "default", en_apply_fav

        # Dispatch compound & favorite RPCs through CompanionBrain.process_user_input
        brain.process_user_input(
            "metti la tuta rave con glow blu, attiva le ali, sorridi e siediti a gambe incrociate",
            companion_name="Kaira",
        )
        brain.process_user_input("salva questo outfit come preferito rave", companion_name="Kaira")
        brain.process_user_input("metti il tuo outfit preferito rave", companion_name="Kaira")
        methods_after = [m for m, _ in calls]
        assert "companion.compound_appearance" in methods_after, methods_after
        assert "companion.save_favorite_outfit" in methods_after, methods_after
        assert "companion.apply_favorite_outfit" in methods_after, methods_after

        # Verify speech sanitization & streaming multi-sentence queue (1st sentence interrupts, rest queue)
        before_speak = len([m for m, _ in calls if m == "companion.speak_audio"])
        stream_res = brain.handle_event(
            {
                "seq": 99,
                "topic": "companion.tts_request",
                "data": {
                    "companionUuid": "comp-1",
                    "companionName": "Kaira",
                    "text": "[AI] **Prima frase!** https://example.com ```py\nx=1\n``` Seconda frase pronta! 😊",
                    "interrupt": True,
                },
            }
        )
        assert stream_res.get("ok") is True and stream_res.get("sentences") == 2, stream_res
        new_speaks = [p for m, p in calls if m == "companion.speak_audio"][before_speak:]
        assert len(new_speaks) == 2, new_speaks
        assert new_speaks[0]["interrupt"] is True and new_speaks[0]["label"] == "Prima frase!", new_speaks[0]
        assert new_speaks[1]["interrupt"] is False and new_speaks[1]["label"] == "Seconda frase pronta!", new_speaks[1]

        print(
            json.dumps(
                {
                    "ok": True,
                    "self_test": "PASS",
                    "stats": brain.stats,
                    "dispatched_methods": methods,
                },
                indent=2,
            )
        )
        return 0
    finally:
        server.shutdown()
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoMind real-time Voice-to-AI-to-Voice & Chat companion brain.")
    parser.add_argument("--game-dir", default=None, help="Game directory containing .oalgomind-session.json.")
    parser.add_argument("--url", default=None, help="Explicit OalgoMind HTTP base URL.")
    parser.add_argument("--token", default=None, help="Explicit Bearer token (prefer session auto-discovery).")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--provider", choices=("openai", "player2", "local"), default="local")
    parser.add_argument("--model", default=None, help="Model name for openai-compatible provider.")
    parser.add_argument("--base-url", default=None, help="Base URL for OpenAI-compatible/Ollama/LM Studio/KAIRA/Player2.")
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY", help="Env var holding API key (never pass secret on CLI).")
    parser.add_argument("--stt", choices=voice_io.STT_BACKENDS, default="auto")
    parser.add_argument("--tts", choices=voice_io.TTS_BACKENDS, default="auto")
    parser.add_argument("--voice", default=None, help="Preferred TTS voice name.")
    parser.add_argument("--speed", type=float, default=1.0, help="TTS speaking rate multiplier (0.5..2.0).")
    parser.add_argument("--pitch", type=float, default=0.0, help="TTS pitch shift in semitones (-6.0..+6.0).")
    parser.add_argument("--style", default=None, help="Optional TTS emotion/style hint (e.g. cheerful, calm, whisper).")
    parser.add_argument("--max-sentence-chars", type=int, default=220, help="Max chars per streamed TTS sentence.")
    parser.add_argument("--lang", choices=("it", "en"), default="it")
    parser.add_argument("--name", default="Kaira", help="Companion display name.")
    parser.add_argument("--preset", default="kaira", help="Preset used by --auto-spawn.")
    parser.add_argument("--barge-in", action="store_true", help="Interrupt active companion speech on new voice/chat.")
    parser.add_argument("--auto-spawn", action="store_true", help="Auto-spawn companion if not already present.")
    parser.add_argument("--no-speak", action="store_true", help="Chat replies only (disable TTS synthesis).")
    parser.add_argument("--self-test", action="store_true", help="Run offline mock SSE + planner self-test.")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if args.url:
        client = OalgoMindClient(base_url=args.url, token=args.token or "", timeout=args.timeout, game_dir=args.game_dir)
    else:
        client = OalgoMindClient.from_session(game_dir=args.game_dir, timeout=args.timeout)
        if args.token:
            client.token = args.token

    stop_event = threading.Event()

    def _handle_sig(_sig: int, _frame: Any) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sig)

    brain = CompanionBrain(
        client,
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        stt_backend=args.stt,
        tts_backend=args.tts,
        voice=args.voice,
        speed=args.speed,
        pitch=args.pitch,
        style=args.style,
        max_sentence_chars=args.max_sentence_chars,
        lang=args.lang,
        companion_name=args.name,
        preset=args.preset,
        barge_in=args.barge_in,
        speak_enabled=not args.no_speak,
    )
    try:
        return brain.run_forever(stop_event=stop_event, auto_spawn=args.auto_spawn)
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
