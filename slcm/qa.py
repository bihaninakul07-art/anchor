"""Grounded Q&A: retrieval, cited answers, 'not in materials' guard, and a faithfulness check."""
from __future__ import annotations

from dataclasses import dataclass, field
from . import config
from .llm import LLM
from .store import VectorStore

QA_SYSTEM = """You are a study assistant. Answer ONLY using the numbered context excerpts.
Rules:
- Cite sources inline like [1], [2] using the excerpt numbers.
- If the context does not contain the answer, say exactly: "This is not covered in the uploaded materials." and stop.
- Be clear and concise; use short bullet points or steps when helpful. Explain like a good tutor."""

MODES = {
    "normal": "",
    "simple": "\nExplain it simply, as to a first-year student meeting the idea for the first time. Use a short everyday analogy if the context allows one.",
    "exam": "\nWrite it as a model exam answer: a one-line definition, then numbered key points, then a short conclusion. Keep it mark-worthy and tight.",
    "detailed": "\nGive a thorough explanation with headings, step-by-step reasoning and any formulas or examples that appear in the context.",
}

VERIFY_SYSTEM = """You check whether an ANSWER is supported by the CONTEXT.
Return JSON: {"verdict": "supported" | "partially_supported" | "unsupported", "unsupported_claims": [strings]}.
Give the verdict key first."""


@dataclass
class Answer:
    text: str
    sources: list[dict] = field(default_factory=list)
    grounded: bool = True
    verdict: str | None = None
    unsupported_claims: list[str] = field(default_factory=list)


def format_context(hits: list[dict]) -> str:
    return "\n\n".join(f"[{i}] ({h['source']} — {h['label']})\n{h['text']}" for i, h in enumerate(hits, 1))


def ask(
    llm: LLM,
    store: VectorStore,
    question: str,
    history: list[tuple[str, str]] | None = None,
    sources: list[str] | None = None,
    verify: bool = True,
    k: int = config.TOP_K,
    mode: str = "normal",
) -> Answer:
    hits = store.query(question, k=k, sources=sources)
    if not hits:
        return Answer("No study materials uploaded yet — upload some on the sidebar first.", [], False)
    relevant = [h for h in hits if h["distance"] <= config.MAX_DISTANCE]
    if not relevant:
        return Answer("This is not covered in the uploaded materials.", hits[:2], False)
    convo = ""
    if history:
        convo = "Previous conversation:\n" + "\n".join(f"{r}: {t}" for r, t in history[-6:]) + "\n\n"
    ctx = format_context(relevant)
    text = llm.chat(QA_SYSTEM + MODES.get(mode, ""), f"{convo}Context:\n{ctx}\n\nQuestion: {question}", temperature=0.2)
    ans = Answer(text=text, sources=relevant, grounded="not covered in the uploaded materials" not in text.lower())
    if verify and ans.grounded:
        try:
            v = llm.json(VERIFY_SYSTEM, f"CONTEXT:\n{ctx}\n\nANSWER:\n{text}", fast=True)
            ans.verdict = v.get("verdict")
            ans.unsupported_claims = v.get("unsupported_claims", []) or []
        except Exception:
            ans.verdict = None
    return ans


def summarize(llm: LLM, store: VectorStore, sources: list[str] | None, style: str = "bullet summary") -> str:
    from .generate import sample_context

    ctx = sample_context(store, sources, max_chars=9000)
    return llm.chat(
        "You summarize lecture material faithfully for students. Do not add facts not in the text.",
        f"Produce a {style} of the following material, organised by topic with headings.\n\n{ctx}",
    )
