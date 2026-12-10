"""Generators: topics, MCQs, question papers, flashcards, study plans (topic-balanced + citation-grounded)."""
from __future__ import annotations

import csv
import io
import math
from .llm import LLM
from .store import VectorStore

BLOOM = ["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"]
PRESETS = {
    "Mid-Semester": {
        "total_marks": 30,
        "duration": "1 hour",
        "sections": [
            ("Section A — Short answer", 2, 5),
            ("Section B — Medium answer", 5, 2),
            ("Section C — Long answer", 10, 1),
        ],
        "bloom": "mostly Remember/Understand/Apply",
    },
    "End-Semester": {
        "total_marks": 100,
        "duration": "3 hours",
        "sections": [
            ("Section A — Short answer", 2, 10),
            ("Section B — Medium answer", 5, 6),
            ("Section C — Long answer", 10, 4),
            ("Section D — Case/Design", 10, 1),
        ],
        "bloom": "balanced across Remember to Create, with at least 30% Apply/Analyze/Evaluate",
    },
    "Quiz / Class Test": {
        "total_marks": 20,
        "duration": "30 minutes",
        "sections": [("Section A — Short answer", 2, 5), ("Section B — Medium answer", 5, 2)],
        "bloom": "mostly Remember/Understand",
    },
}


def sample_context(store: VectorStore, sources: list[str] | None, max_chars: int = 8000) -> str:
    """Evenly spaced sample across the whole material (not just the start)."""
    rows = store.all_chunks(sources)
    if not rows:
        return ""
    total = sum(len(r["text"]) for r in rows)
    step = max(1, math.ceil(total / max_chars))
    picked = rows[::step] if step > 1 else rows
    out, used = [], 0
    for r in picked:
        if used + len(r["text"]) > max_chars:
            break
        out.append(f"({r['source']} — {r['label']})\n{r['text']}")
        used += len(r["text"])
    return "\n\n".join(out)


def extract_topics(llm: LLM, store: VectorStore, sources: list[str] | None = None, max_topics: int = 10) -> list[str]:
    ctx = sample_context(store, sources, max_chars=7500)
    if not ctx:
        return []
    data = llm.json(
        f"You analyse course material and list the main syllabus topics. Return JSON: "
        f'{{"topics": ["..."]}} with at most {max_topics} short, distinct topic names covering the whole material.',
        ctx,
        fast=True,
    )
    topics = data.get("topics", []) if isinstance(data, dict) else data
    return [str(t).strip() for t in topics if str(t).strip()][:max_topics]


def topic_evidence(store: VectorStore, topics: list[str], sources: list[str] | None, per_topic: int = 2) -> str:
    blocks = []
    for t in topics:
        hits = store.query(t, k=per_topic, sources=sources)
        body = "\n".join(f"({h['source']} — {h['label']}) {h['text']}" for h in hits)
        blocks.append(f"### TOPIC: {t}\n{body}")
    return "\n\n".join(blocks)


def _allocate(n: int, topics: list[str]) -> dict[str, int]:
    base, extra = divmod(n, len(topics))
    return {t: base + (1 if i < extra else 0) for i, t in enumerate(topics)}


def generate_mcqs(
    llm: LLM,
    store: VectorStore,
    n: int = 10,
    difficulty: str = "mixed",
    sources: list[str] | None = None,
    topics: list[str] | None = None,
) -> list[dict]:
    topics = topics or extract_topics(llm, store, sources)
    if not topics:
        return []
    topics = topics[:n] if n < len(topics) else topics
    alloc = _allocate(n, topics)
    plan = "\n".join(f"- {t}: {c} question(s)" for t, c in alloc.items() if c)
    data = llm.json(
        f"You write high-quality MCQs from study material. Generate exactly {n} MCQ questions following the plan. "
        "Rules: 4 options, exactly one correct; distractors must be plausible (common misconceptions), not silly; "
        "test understanding, not just recall; use ONLY the provided evidence; no 'all of the above'. "
        f"Difficulty: {difficulty}. Return JSON: "
        '{"questions": [{"question": str, "options": [4 strings, without letter prefixes], "answer": "A|B|C|D", '
        '"explanation": str, "topic": str, "difficulty": "easy|medium|hard", "source": "file — slide/page"}]}',
        f"PLAN:\n{plan}\n\nEVIDENCE:\n{topic_evidence(store, list(alloc), sources, per_topic=2)}",
        temperature=0.5,
    )
    qs = data.get("questions", []) if isinstance(data, dict) else data
    return [q for q in qs if _valid_mcq(q)]


def _valid_mcq(q: dict) -> bool:
    return (
        isinstance(q, dict)
        and q.get("question")
        and isinstance(q.get("options"), list)
        and len(q["options"]) == 4
        and str(q.get("answer", "")).strip().upper()[:1] in "ABCD"
        and str(q.get("answer", "")).strip() != ""
    )


def mcqs_to_markdown(qs: list[dict], with_answers: bool = True) -> str:
    out = []
    for i, q in enumerate(qs, 1):
        out.append(f"**Q{i}. {q['question']}**")
        out += [f"- {chr(65 + j)}. {o}" for j, o in enumerate(q["options"])]
        if with_answers:
            out.append(
                f"\n*Answer: {q['answer'].strip().upper()[:1]}* — {q.get('explanation', '')} "
                f"_(Topic: {q.get('topic', '-')}, Source: {q.get('source', '-')})_"
            )
        out.append("")
    return "\n".join(out)


def generate_paper(
    llm: LLM,
    store: VectorStore,
    exam_type: str = "Mid-Semester",
    course: str = "Course",
    sources: list[str] | None = None,
    topics: list[str] | None = None,
    sections: list[tuple[str, int, int]] | None = None,
    difficulty: str = "medium",
    instructions: str = "",
) -> dict:
    preset = PRESETS[exam_type]
    sections = sections or preset["sections"]
    topics = topics or extract_topics(llm, store, sources)
    if not topics:
        return {}
    spec = "\n".join(f"- {title}: {count} question(s) of {marks} marks each" for title, marks, count in sections)
    total = sum(m * c for _, m, c in sections)
    data = llm.json(
        "You are an experienced university examiner writing a question paper. "
        "Spread questions across ALL listed topics (no topic left uncovered where marks allow); "
        "never repeat a question; use only the evidence; short-answer questions test definitions/concepts, "
        "long-answer questions test application, analysis or design; every question must be answerable from the material. "
        f"Bloom's level guidance: {preset['bloom']}. Difficulty: {difficulty}. {instructions} "
        'Return JSON: {"sections": [{"title": str, "instructions": str, "questions": '
        '[{"text": str, "marks": int, "bloom": str, "topic": str, "source": "file — slide/page"}]}]}',
        f"EXAM: {exam_type} for {course}. Total marks {total}.\nSECTIONS:\n{spec}\n\nTOPICS: {', '.join(topics)}\n\n"
        f"EVIDENCE:\n{topic_evidence(store, topics, sources, per_topic=2)}",
        temperature=0.5,
    )
    paper = {
        "course": course,
        "exam_type": exam_type,
        "duration": preset["duration"],
        "total_marks": total,
        "topics": topics,
        "sections": data.get("sections", []),
    }
    paper["coverage"] = paper_coverage(paper)
    return paper


def paper_coverage(paper: dict) -> dict:
    """Marks per topic and per Bloom level — shown to the examiner as a blueprint check."""
    topics: dict[str, int] = {}
    bloom: dict[str, int] = {}
    total = 0
    for s in paper.get("sections", []):
        for q in s.get("questions", []):
            m = int(q.get("marks", 0) or 0)
            total += m
            topics[q.get("topic", "?")] = topics.get(q.get("topic", "?"), 0) + m
            bloom[q.get("bloom", "?")] = bloom.get(q.get("bloom", "?"), 0) + m
    missing = [t for t in paper.get("topics", []) if t not in topics]
    return {
        "by_topic": topics,
        "by_bloom": bloom,
        "generated_marks": total,
        "target_marks": paper.get("total_marks"),
        "uncovered_topics": missing,
    }


def generate_answer_key(llm: LLM, store: VectorStore, paper: dict, sources: list[str] | None = None) -> str:
    qs = [q for s in paper["sections"] for q in s.get("questions", [])]
    evidence = "\n\n".join(
        f"Q: {q['text']}\nEvidence:\n" + "\n".join(h["text"] for h in store.query(q["text"], k=2, sources=sources))
        for q in qs
    )
    return llm.chat(
        "You are an examiner writing a marking scheme. For each question give a model answer and a mark breakdown "
        "(e.g. 'Definition – 1, Example – 1'). Use only the evidence. Number answers to match the questions.",
        f"QUESTIONS WITH EVIDENCE:\n{evidence}",
        temperature=0.2,
    )


def generate_flashcards(
    llm: LLM, store: VectorStore, n: int = 15, sources: list[str] | None = None, topics: list[str] | None = None
) -> list[dict]:
    topics = topics or extract_topics(llm, store, sources)
    if not topics:
        return []
    data = llm.json(
        f"Create about {n} flashcards (key terms, definitions, formulas, cause→effect) from the evidence. Keep fronts "
        'as questions or terms and backs short. Return JSON: {"cards": [{"front": str, "back": str, "topic": str}]}',
        topic_evidence(store, topics, sources, per_topic=2),
        temperature=0.4,
    )
    return data.get("cards", []) if isinstance(data, dict) else data


def flashcards_to_anki_csv(cards: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    for c in cards:
        w.writerow([c["front"], c["back"], c.get("topic", "")])
    return buf.getvalue()


def study_plan(llm: LLM, topics: list[str], weak: list[str], days: int, hours_per_day: float) -> list[dict]:
    """Return structured day-by-day revision items for clean UI rendering."""
    n_days = min(days, 14)
    data = llm.json(
        f"You are a study coach. Make a realistic {n_days}-day revision plan weighted toward weak topics, "
        "including active-recall tasks (quizzes, viva, flashcards) and a final-day mock exam. "
        'Return JSON: {"days": [{"day": "Day 1 (Mon)", "task": "Short focused study task (max 12 words)"}]}',
        f"Topics: {topics}\nWeak topics: {weak or 'none recorded'}\n"
        f"Total days until exam: {days}\nHours per day: {hours_per_day}",
        temperature=0.4,
        fast=True,
    )
    rows = data.get("days", []) if isinstance(data, dict) else data
    return [
        {"day": str(r.get("day", f"Day {i + 1}")), "task": str(r.get("task", "")).strip()}
        for i, r in enumerate(rows)
        if isinstance(r, dict) and r.get("task")
    ]


def generate_glossary(llm: LLM, store: VectorStore, sources: list[str] | None = None, max_terms: int = 25) -> list[dict]:
    ctx = sample_context(store, sources, max_chars=9000)
    if not ctx:
        return []
    data = llm.json(
        f"You build a glossary from lecture material. List up to {max_terms} key terms a student must know. "
        "Definitions must come from the text, one or two sentences each. "
        'Return JSON: {"terms": [{"term": str, "definition": str, "source": "file — slide/page"}]}',
        ctx,
        temperature=0.2,
    )
    terms = data.get("terms", []) if isinstance(data, dict) else data
    terms = [t for t in terms if isinstance(t, dict) and t.get("term") and t.get("definition")]
    return sorted(terms, key=lambda t: t["term"].lower())


def likely_questions(
    llm: LLM, store: VectorStore, sources: list[str] | None = None, n: int = 10, topics: list[str] | None = None
) -> list[dict]:
    topics = topics or extract_topics(llm, store, sources)
    if not topics:
        return []
    data = llm.json(
        f"You are a seasoned lecturer. Predict the {n} most likely exam questions on this material. Favour ideas the "
        "slides stress (definitions, comparisons, derivations, worked procedures, anything flagged as important). "
        'Return JSON: {"questions": [{"question": str, "why": "one line on why it is likely", "topic": str, '
        '"marks": int, "source": "file — slide/page"}]}',
        topic_evidence(store, topics, sources, per_topic=2),
        temperature=0.4,
    )
    qs = data.get("questions", []) if isinstance(data, dict) else data
    return [q for q in qs if isinstance(q, dict) and q.get("question")][:n]


def viva_question(llm: LLM, store: VectorStore, topic: str, sources: list[str] | None = None) -> dict:
    ev = topic_evidence(store, [topic], sources, per_topic=4)
    d = llm.json(
        "You are a viva examiner. Ask ONE oral-exam style question on the topic, answerable only from the evidence. "
        "Make it a 'explain / why / compare' question, not a yes/no one. Return JSON: "
        '{"question": str, "marks": 10, "rubric": ["3-5 specific points a full-marks answer must contain"], '
        '"topic": str, "source": "file — slide/page"}',
        ev,
        temperature=0.5,
    )
    if not isinstance(d, dict) or not d.get("question"):
        return {}
    d["topic"] = d.get("topic") or topic
    return d


def grade_answer(
    llm: LLM, store: VectorStore, question: str, rubric: list[str], answer: str, sources: list[str] | None = None
) -> dict:
    hits = store.query(question, k=5, sources=sources)
    ev = "\n".join(f"({h['source']} — {h['label']}) {h['text']}" for h in hits)
    d = llm.json(
        "You are an examiner marking a student's answer using ONLY the evidence and rubric. Be fair but strict; "
        "give credit only for points actually present. Return JSON: "
        '{"score": int, "max": 10, "hit": [rubric points the student covered], "missed": [points missing or wrong], '
        '"feedback": "2-3 sentences of advice", "model_answer": "a short full-marks answer from the evidence"}',
        f"QUESTION: {question}\nRUBRIC: {rubric}\nEVIDENCE:\n{ev}\n\nSTUDENT ANSWER:\n{answer}",
        temperature=0.2,
    )
    if not isinstance(d, dict):
        return {}
    try:
        d["score"] = max(0, min(10, int(d.get("score", 0))))
    except (TypeError, ValueError):
        d["score"] = 0
    d["max"] = 10
    return d
