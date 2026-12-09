"""Spoločné nastavenie modelu Claude pre všetky AI volania služby.

Claude Sonnet 4.5 (claude-sonnet-4-5 / -20250929) Anthropic vyradil 30. 11. 2026 — API vracia 404.
Náhrada je Claude Sonnet 5.5. Ten odmieta temperature/top_p/top_k, thinking "disabled",
vynútený tool_choice ("any"/"tool") aj assistant prefill. Staré volania nepremýšľali
a majú malé max_tokens, preto posielame thinking "between_tools" (bez premýšľania).
"""
import os

MODEL = "claude-sonnet-5-5"
_VYRADENE = ("claude-sonnet-4-5", "claude-sonnet-4-2", "claude-opus-4-2", "claude-opus-4-1",
             "claude-opus-4-0", "claude-3")


def model_z_env(nazov: str = "ANTHROPIC_MODEL") -> str:
    """Model z premennej prostredia; vyradený alebo prázdny → MODEL."""
    m = (os.environ.get(nazov) or "").strip()
    return m if m and not m.startswith(_VYRADENE) else MODEL


def extra(model: str = MODEL) -> dict:
    """Polia navyše do tela požiadavky (pri SDK cez extra_body=...)."""
    return {"thinking": {"type": "between_tools"}} if model.startswith("claude-sonnet-5-5") else {}


def text(resp) -> str:
    """Text odpovede podľa typu bloku (SDK objekt aj JSON dict), nie content[0]."""
    content = resp.get("content") if isinstance(resp, dict) else getattr(resp, "content", None)
    out = []
    for b in content or []:
        if isinstance(b, dict):
            if b.get("type") == "text":
                out.append(b.get("text") or "")
        elif getattr(b, "type", "") == "text":
            out.append(getattr(b, "text", "") or "")
    return "".join(out)
