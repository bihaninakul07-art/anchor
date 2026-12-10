"""Provider-agnostic LLM router: Groq primary with automatic NVIDIA NIM / Google Gemini fallback + Vision OCR."""
from __future__ import annotations

import json
import os
import re
from . import config


class LLMError(RuntimeError):
    pass


def _est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class LLM:
    def __init__(self, provider: str | None = None):
        self.provider = (provider or config.LLM_PROVIDER).lower()
        self._clients: dict[str, object] = {}

        if self.provider == "mock":
            return

        if self.provider not in {"groq", "nim", "gemini"}:
            raise LLMError(f"Unknown LLM_PROVIDER '{self.provider}'. Use groq, nim, gemini or mock.")

        # Validate that at least the primary or a fallback key is configured
        if not self._has_key(self.provider) and not self._fallback_order(self.provider):
            hint = {
                "groq": "GROQ_API_KEY is not set (free key at console.groq.com/keys).",
                "nim": "NVIDIA_API_KEY is not set (free key at build.nvidia.com).",
                "gemini": "GEMINI_API_KEY is not set (free key at aistudio.google.com).",
            }[self.provider]
            raise LLMError(hint)

    def _has_key(self, prov: str) -> bool:
        return bool(
            (prov == "groq" and os.getenv("GROQ_API_KEY"))
            or (prov == "nim" and os.getenv("NVIDIA_API_KEY"))
            or (prov == "gemini" and os.getenv("GEMINI_API_KEY"))
        )

    def _client(self, prov: str):
        if prov in self._clients:
            return self._clients[prov]
        from openai import OpenAI

        if prov == "groq":
            c = OpenAI(base_url=config.GROQ_BASE_URL, api_key=os.getenv("GROQ_API_KEY"), timeout=45)
        elif prov == "nim":
            c = OpenAI(base_url=config.NIM_BASE_URL, api_key=os.getenv("NVIDIA_API_KEY"), timeout=75)
        elif prov == "gemini":
            c = OpenAI(base_url=config.GEMINI_BASE_URL, api_key=os.getenv("GEMINI_API_KEY"), timeout=60)
        else:
            raise LLMError(f"Unsupported provider: {prov}")
        self._clients[prov] = c
        return c

    def _fallback_order(self, primary: str) -> list[str]:
        candidates = [p for p in ("groq", "nim", "gemini") if p != primary and self._has_key(p)]
        return candidates

    def _call_provider(
        self, prov: str, system: str, user: str, temperature: float, json_mode: bool, fast: bool = False
    ) -> str:
        client = self._client(prov)
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if prov == "groq":
            model = config.GROQ_FAST_MODEL if fast else config.GROQ_MODEL
            kw = dict(model=model, temperature=temperature, max_tokens=4096, messages=msgs)
            if json_mode:
                try:
                    r = client.chat.completions.create(response_format={"type": "json_object"}, **kw)
                    return r.choices[0].message.content or ""
                except Exception:
                    pass
            r = client.chat.completions.create(**kw)
            return r.choices[0].message.content or ""

        if prov == "nim":
            kw = dict(model=config.NIM_MODEL, temperature=temperature, max_tokens=6144, messages=msgs)
            try:
                r = client.chat.completions.create(
                    extra_body={"chat_template_kwargs": {"enable_thinking": False}}, **kw
                )
            except Exception:
                r = client.chat.completions.create(**kw)
            return re.sub(r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S).strip()

        if prov == "gemini":
            kw = dict(model=config.GEMINI_MODEL, temperature=temperature, max_tokens=4096, messages=msgs)
            if json_mode:
                try:
                    r = client.chat.completions.create(response_format={"type": "json_object"}, **kw)
                    return r.choices[0].message.content or ""
                except Exception:
                    pass
            r = client.chat.completions.create(**kw)
            return r.choices[0].message.content or ""

        raise LLMError(f"Unsupported provider: {prov}")

    def chat(
        self,
        system: str,
        user: str,
        temperature: float = 0.3,
        json_mode: bool = False,
        fast: bool = False,
    ) -> str:
        if self.provider == "mock":
            return _mock(system, user)

        est = _est_tokens(system + user)
        order: list[str] = []
        fallbacks = self._fallback_order(self.provider)

        # Route oversized prompts around Groq's 8K TPM free-tier cap when NIM or Gemini is available
        if self.provider == "groq" and est > config.GROQ_SAFE_INPUT_TOKENS and fallbacks:
            order = fallbacks + (["groq"] if self._has_key("groq") else [])
        else:
            if self._has_key(self.provider):
                order.append(self.provider)
            order.extend(fallbacks)

        last_err: Exception | None = None
        for prov in order:
            try:
                return self._call_provider(prov, system, user, temperature, json_mode, fast=fast)
            except Exception as e:
                last_err = e
                continue
        raise LLMError(f"All configured LLM providers failed: {last_err}") from last_err

    def json(self, system: str, user: str, temperature: float = 0.3, retries: int = 2, fast: bool = False):
        """Ask for JSON and parse robustly; retry on malformed output."""
        last = None
        for _ in range(retries + 1):
            raw = self.chat(
                system + "\nReturn ONLY valid JSON, no prose, no code fences.",
                user,
                temperature,
                json_mode=True,
                fast=fast,
            )
            try:
                return parse_json(raw)
            except ValueError as e:
                last = e
        raise LLMError(f"Model returned invalid JSON: {last}")

    def ocr_images(self, images_b64: list[str], prompt: str | None = None) -> list[str]:
        """Extract clean text/equations/diagrams from page images using Gemini -> NIM -> Groq Vision."""
        if not images_b64:
            return []
        if self.provider == "mock":
            return [f"Mock OCR extracted text for page {i + 1}." for i in range(len(images_b64))]

        instruction = prompt or (
            "Transcribe all readable text, headings, bullet points, formulas, and brief labels from diagrams "
            "in this lecture slide or page image. Output plain text only—no commentary."
        )
        # Prefer Gemini (native multimodal), then NIM VL, then Groq Vision
        vision_order = [
            p
            for p in ("gemini", "nim", "groq")
            if self._has_key(p)
        ]
        if not vision_order:
            raise LLMError("No vision-capable API key configured for OCR.")

        out: list[str] = []
        for img in images_b64:
            url = img if img.startswith("data:") else f"data:image/jpeg;base64,{img}"
            content = [
                {"type": "text", "text": instruction},
                {"type": "image_url", "image_url": {"url": url}},
            ]
            text = ""
            last_err: Exception | None = None
            for prov in vision_order:
                model = {
                    "gemini": config.GEMINI_MODEL,
                    "nim": config.NIM_VISION_MODEL,
                    "groq": config.GROQ_VISION_MODEL,
                }[prov]
                try:
                    r = self._client(prov).chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": content}],
                        temperature=0.1,
                        max_tokens=1500,
                    )
                    text = re.sub(
                        r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S
                    ).strip()
                    break
                except Exception as e:
                    last_err = e
                    continue
            if not text and last_err:
                raise LLMError(f"OCR failed: {last_err}") from last_err
            out.append(text)
        return out


def parse_json(raw: str):
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", raw, re.S)
        if m:
            try:
                return json.loads(m.group(1))
            except json.JSONDecodeError:
                pass
    raise ValueError("no parseable JSON found")


def _mock(system: str, user: str) -> str:
    s = system.lower()
    if "viva examiner" in s:
        return json.dumps({
            "question": "Mock viva: explain how congestion window (cwnd) reacts to packet loss in TCP.",
            "marks": 10,
            "rubric": ["Defines cwnd", "Explains AIMD / multiplicative decrease", "Contrasts timeout vs fast retransmit"],
            "topic": "Congestion control",
            "source": "mock",
        })
    if "marking a student" in s:
        return json.dumps({
            "score": 7,
            "max": 10,
            "hit": ["Defines cwnd", "Mentions multiplicative decrease"],
            "missed": ["Contrasts timeout vs fast retransmit"],
            "feedback": "Good explanation of AIMD; add the distinction between 3 duplicate ACKs and RTO timeouts.",
            "model_answer": "TCP regulates sending rate using cwnd, halving it on 3 duplicate ACKs and resetting to 1 MSS on timeout.",
        })
    if "glossary" in s:
        return json.dumps({"terms": [{"term": "AIMD", "definition": "Additive Increase Multiplicative Decrease congestion control.", "source": "mock"}]})
    if "likely exam" in s or "likely exam questions" in s:
        return json.dumps({"questions": [{"question": "Compare TCP Tahoe and TCP Reno congestion control.", "why": "Core comparison stressed across slides.", "topic": "Congestion control", "marks": 5, "source": "mock"}]})
    if "study coach" in s or "revision plan" in s:
        return json.dumps({
            "days": [
                {"day": "Mon", "task": "Congestion control: AIMD, Reno"},
                {"day": "Tue", "task": "Distance vector and count-to-infinity"},
                {"day": "Wed", "task": "Mixed quiz on weak topics"},
                {"day": "Thu", "task": "Viva: TCP and routing"},
            ]
        })
    if "mcq" in s:
        n = int(re.search(r"exactly (\d+)", s).group(1)) if re.search(r"exactly (\d+)", s) else 4
        return json.dumps({
            "questions": [{
                "question": f"Mock question {i + 1}: which statement matches the uploaded material?",
                "options": ["Option A", "Option B", "Option C", "Option D"],
                "answer": "A",
                "explanation": "Matches the lecture slide definition.",
                "topic": "General",
                "difficulty": "medium",
                "source": "mock",
            } for i in range(n)]
        })
    if "question paper" in s:
        return json.dumps({
            "sections": [{
                "title": "Section A — Short answer",
                "instructions": "Answer all questions.",
                "questions": [{
                    "text": "Define congestion window (cwnd) and state its unit.",
                    "marks": 2,
                    "bloom": "Remember",
                    "topic": "Congestion control",
                    "source": "mock",
                }],
            }]
        })
    if "syllabus topics" in s:
        return json.dumps({"topics": ["TCP handshake", "Congestion control", "Subnetting", "Distance vector"]})
    if "flashcard" in s:
        return json.dumps({"cards": [{"front": "What does AIMD stand for?", "back": "Additive Increase, Multiplicative Decrease.", "topic": "Congestion control"}]})
    if "verdict" in s:
        return json.dumps({"verdict": "supported", "unsupported_claims": []})
    return "Mock answer grounded in your uploaded slides. [1]"
