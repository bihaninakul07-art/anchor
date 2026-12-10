"""Anchor web server (FastAPI). Serves /api/* and static frontend from /web.
Supports Vercel serverless (Pinecone + browser localStorage progress) and local dev (Chroma + disk progress).
"""
from __future__ import annotations

import os
import random
import re
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from slcm import config, generate as gen, qa
from slcm.export import paper_to_docx
from slcm.ingest import SUPPORTED, Unit, chunk_units, parse_file
from slcm.llm import LLM, LLMError
from slcm.progress import Progress
from slcm.store import VectorStore

WEB_DIR = Path(__file__).parent / "web"
MAX_UPLOAD_MB = int(os.getenv("SLCM_MAX_UPLOAD_MB", "20"))
RATE_PER_HOUR = int(os.getenv("SLCM_RATE_PER_HOUR", "80"))
SID_RE = re.compile(r"^[A-Za-z0-9_-]{8,48}$")

app = FastAPI(title="Anchor", docs_url="/api/docs", openapi_url="/api/openapi.json")
_lock = threading.Lock()
_chroma_client = None
_llm: LLM | None = None
_stores: dict[str, object] = {}
_topic_cache: dict[tuple, list[str]] = {}
_hits: dict[str, deque] = defaultdict(deque)

SAMPLE_UNITS = [
    (
        "CN_Unit3_Transport.pptx",
        [
            Unit("CN_Unit3_Transport.pptx", "Slide 1", "TCP Three-Way Handshake: Client sends SYN (seq=x). Server replies SYN-ACK (seq=y, ack=x+1). Client sends ACK (ack=y+1). Establishes reliable, full-duplex byte-stream connection."),
            Unit("CN_Unit3_Transport.pptx", "Slide 2", "TCP Flow Control vs Congestion Control: Flow control uses receive window (rwnd) to protect the receiver buffer. Congestion control uses congestion window (cwnd) to protect the network path."),
            Unit("CN_Unit3_Transport.pptx", "Slide 3", "Slow Start & Congestion Avoidance: Slow start doubles cwnd every RTT (exponential growth) until ssthresh. Above ssthresh, cwnd grows linearly (+1 MSS per RTT) using AIMD."),
            Unit("CN_Unit3_Transport.pptx", "Slide 4", "AIMD (Additive Increase Multiplicative Decrease): On 3 duplicate ACKs (TCP Reno fast retransmit), cwnd is halved (cwnd = cwnd/2) and ssthresh = cwnd. On RTO timeout, cwnd resets to 1 MSS."),
            Unit("CN_Unit3_Transport.pptx", "Slide 5", "UDP vs TCP: UDP is connectionless, no handshake, 8-byte header, no guaranteed delivery or ordering—ideal for DNS queries, VoIP, and real-time streaming."),
            Unit("CN_Unit3_Transport.pptx", "Slide 6", "DNS Resolution: Iterative vs Recursive queries. Root -> TLD -> Authoritative nameserver. Uses UDP port 53 for standard queries and TCP port 53 for zone transfers or large responses."),
        ],
    ),
    (
        "CN_Network_Layer.pdf",
        [
            Unit("CN_Network_Layer.pdf", "Page 1", "IPv4 Subnetting & CIDR: Classless Inter-Domain Routing uses prefix notation (/24). Subnet mask separates network prefix from host bits. Number of usable hosts = 2^(32-prefix) - 2."),
            Unit("CN_Network_Layer.pdf", "Page 2", "Distance Vector Routing (Bellman-Ford): Each router shares its distance table with immediate neighbors. Suffers from Count-to-Infinity problem on link failures; mitigated via Split Horizon and Poison Reverse."),
            Unit("CN_Network_Layer.pdf", "Page 3", "Link State Routing (OSPF / Dijkstra): Every router floods Link State Advertisements (LSAs) to build a complete topology map and computes shortest paths using Dijkstra's algorithm. Converges faster than Distance Vector."),
        ],
    ),
]


def _get_chroma():
    global _chroma_client
    with _lock:
        if _chroma_client is None:
            try:
                import chromadb
                _chroma_client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
            except Exception:
                return None
        return _chroma_client


def get_llm() -> LLM:
    global _llm
    with _lock:
        if _llm is None:
            _llm = LLM()
        return _llm


@app.exception_handler(LLMError)
async def _llm_error(_, exc: LLMError):
    return JSONResponse({"detail": str(exc)}, status_code=503)


class Ctx:
    def __init__(self, sid: str):
        self.sid = sid
        with _lock:
            st = _stores.get(sid)
        if st is None:
            st = VectorStore(collection=f"u{sid}", client=_get_chroma())
            with _lock:
                _stores[sid] = st
        self.store = st
        self.progress = Progress(config.DATA_DIR / "progress" / f"{sid}.json")

    @property
    def llm(self) -> LLM:
        return get_llm()


def ctx(x_session: str | None = Header(None)) -> Ctx:
    if not x_session or not SID_RE.match(x_session):
        raise HTTPException(400, "Missing or invalid session id.")
    return Ctx(x_session)


def llm_ctx(c: Ctx = Depends(ctx)) -> Ctx:
    now = time.time()
    q = _hits[c.sid]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE_PER_HOUR:
        raise HTTPException(429, "Hourly request limit reached. Take a breather and try again later.")
    q.append(now)
    return c


def topics_for(c: Ctx, sources: list[str] | None) -> list[str]:
    key = (c.sid, tuple(sorted(sources or [])), c.store.count())
    if key not in _topic_cache:
        _topic_cache[key] = gen.extract_topics(c.llm, c.store, sources)
    return _topic_cache[key]


def need_material(c: Ctx):
    if not c.store.count():
        raise HTTPException(400, "Nothing on your shelf yet. Upload lecture material or load the sample deck.")


class Sources(BaseModel):
    sources: list[str] | None = None


class UnitIn(BaseModel):
    label: str = Field(max_length=80)
    text: str = Field(max_length=100000)


class IngestReq(BaseModel):
    source: str = Field(min_length=1, max_length=160)
    units: list[UnitIn]


class OcrReq(BaseModel):
    images: list[str]


class AskReq(Sources):
    question: str = Field(min_length=2, max_length=1500)
    history: list[tuple[Literal["user", "assistant"], str]] = []
    verify: bool = True
    mode: Literal["normal", "simple", "exam", "detailed"] = "normal"


class McqReq(Sources):
    n: int = Field(8, ge=3, le=25)
    difficulty: Literal["mixed", "easy", "medium", "hard"] = "mixed"
    adaptive: bool = False
    topics: list[str] | None = None
    weak_topics: list[str] | None = None


class PaperReq(Sources):
    exam_type: str = "Mid-Semester"
    course: str = Field("Course", max_length=80)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    topics: list[str] | None = None
    instructions: str = Field("", max_length=300)


class PaperKeyReq(Sources):
    paper: dict


class PaperDocxReq(BaseModel):
    paper: dict
    key: str | None = None


class CardsReq(Sources):
    n: int = Field(12, ge=4, le=40)


class CardsCsvReq(BaseModel):
    cards: list[dict]


class SummaryReq(Sources):
    style: Literal["bullet summary", "one-page cheat sheet", "exam-focused revision notes"] = "bullet summary"


class LikelyReq(Sources):
    n: int = Field(10, ge=3, le=20)


class PlanReq(Sources):
    days: int = Field(7, ge=1, le=90)
    hours: float = Field(2, ge=0.5, le=12)
    weak_topics: list[str] | None = None


class VivaQReq(Sources):
    topic: str | None = Field(None, max_length=120)
    weak_topics: list[str] | None = None


class VivaGradeReq(Sources):
    question: str = Field(max_length=800)
    topic: str = Field("General", max_length=120)
    rubric: list[str] = []
    answer: str = Field(min_length=3, max_length=4000)


class ProgressItem(BaseModel):
    topic: str = Field(max_length=120)
    correct: bool


@app.get("/api/health")
def health():
    try:
        get_llm()
        ready, err = True, None
    except LLMError as e:
        ready, err = False, str(e)
    return {
        "ok": True,
        "provider": config.LLM_PROVIDER,
        "vector_backend": "chroma",
        "llm_ready": ready,
        "error": err,
        "supported": SUPPORTED,
        "max_upload_mb": MAX_UPLOAD_MB,
    }


@app.get("/api/sources")
def list_sources(c: Ctx = Depends(ctx)):
    srcs = c.store.sources()
    return {
        "sources": [
            {"name": n, "chunks": meta["chunks"], "units": meta["units"]}
            for n, meta in sorted(srcs.items())
        ]
    }


@app.post("/api/ingest")
def ingest_units(body: IngestReq, c: Ctx = Depends(ctx)):
    """Ingest pre-parsed text units from browser (supports 20 MB files within Vercel's 4.5 MB body limit)."""
    name = os.path.basename(body.source)
    existing = c.store.sources()
    if name not in existing and len(existing) >= config.MAX_FILES_PER_SESSION:
        raise HTTPException(400, f"Shelf limit reached ({config.MAX_FILES_PER_SESSION} files max per session).")
    units = [Unit(name, u.label, u.text) for u in body.units if u.text and u.text.strip()]
    chunks = chunk_units(units)
    if not chunks:
        raise HTTPException(400, "No readable text found in this file.")
    other_chunks = sum(v["chunks"] for k, v in existing.items() if k != name)
    if other_chunks + len(chunks) > config.MAX_CHUNKS_PER_SESSION:
        allowed = max(10, config.MAX_CHUNKS_PER_SESSION - other_chunks)
        chunks = chunks[:allowed]
    c.store.delete_source(name)
    c.store.add(chunks)
    return {"name": name, "ok": True, "chunks": len(chunks), "units": len({ch.label for ch in chunks})}


@app.post("/api/ocr")
def ocr_pages(body: OcrReq, c: Ctx = Depends(llm_ctx)):
    if not (1 <= len(body.images) <= 3):
        raise HTTPException(400, 'Send 1 to 3 images per OCR request.')
    texts = c.llm.ocr_images(body.images)
    return {"texts": texts}


@app.post("/api/sample")
def load_sample(c: Ctx = Depends(ctx)):
    added = []
    for name, units in SAMPLE_UNITS:
        chunks = chunk_units(units)
        c.store.delete_source(name)
        c.store.add(chunks)
        added.append({"name": name, "chunks": len(chunks), "units": len(units)})
    return {"ok": True, "sources": added}


@app.post("/api/upload")
def upload(files: list[UploadFile] = File(...), c: Ctx = Depends(ctx)):
    results = []
    for f in files[: config.MAX_FILES_PER_SESSION]:
        name = os.path.basename(f.filename or "file")
        data = f.file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            results.append({"name": name, "ok": False, "error": f"Larger than {MAX_UPLOAD_MB} MB."})
            continue
        try:
            chunks = chunk_units(parse_file(name, data))
            if not chunks:
                results.append({"name": name, "ok": False, "error": "No readable text found."})
                continue
            c.store.delete_source(name)
            c.store.add(chunks[: config.MAX_CHUNKS_PER_SESSION])
            results.append({"name": name, "ok": True, "chunks": len(chunks)})
        except ValueError as e:
            results.append({"name": name, "ok": False, "error": str(e)})
        except Exception:
            results.append({"name": name, "ok": False, "error": "Could not read this file."})
    return {"results": results}


@app.delete("/api/sources")
def delete_source(name: str, c: Ctx = Depends(ctx)):
    c.store.delete_source(name)
    return {"ok": True}


@app.post("/api/reset")
def reset(c: Ctx = Depends(ctx)):
    c.store.reset()
    c.progress.reset()
    return {"ok": True}


@app.api_route("/api/cleanup", methods=["GET", "POST"])
def cleanup(authorization: str | None = Header(None)):
    secret = os.getenv("CRON_SECRET")
    if secret and authorization != f"Bearer {secret}":
        raise HTTPException(401, "Unauthorized")
    if hasattr(VectorStore, "cleanup_expired"):
        deleted = VectorStore.cleanup_expired()
        return {"ok": True, "deleted_namespaces": deleted}
    return {"ok": True, "deleted_namespaces": 0}


@app.post("/api/topics")
def topics(body: Sources, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    return {"topics": topics_for(c, body.sources)}


@app.post("/api/ask")
def ask(body: AskReq, c: Ctx = Depends(llm_ctx)):
    a = qa.ask(c.llm, c.store, body.question, body.history, body.sources, body.verify, mode=body.mode)
    return {
        "answer": a.text,
        "grounded": a.grounded,
        "verdict": a.verdict,
        "unsupported": a.unsupported_claims,
        "sources": [{"source": s["source"], "label": s["label"], "text": s["text"]} for s in a.sources] if a.grounded else [],
    }


@app.post("/api/mcq")
def mcq(body: McqReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    weak = (body.weak_topics or c.progress.weak_topics()) if body.adaptive else None
    qs = gen.generate_mcqs(
        c.llm, c.store, body.n, body.difficulty, body.sources, topics=weak or body.topics or None
    )
    if not qs:
        raise HTTPException(502, "The model did not return usable questions. Please try again.")
    return {"questions": qs, "adaptive_used": bool(weak)}


@app.post("/api/paper")
def paper(body: PaperReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    if body.exam_type not in gen.PRESETS:
        raise HTTPException(400, f"exam_type must be one of {list(gen.PRESETS)}")
    p = gen.generate_paper(
        c.llm, c.store, body.exam_type, body.course, body.sources, body.topics or None,
        difficulty=body.difficulty, instructions=body.instructions,
    )
    if not p or not p.get("sections"):
        raise HTTPException(502, "The model did not return a usable paper. Please try again.")
    return p


@app.post("/api/paper/key")
def paper_key(body: PaperKeyReq, c: Ctx = Depends(llm_ctx)):
    try:
        return {"key": gen.generate_answer_key(c.llm, c.store, body.paper, body.sources)}
    except (KeyError, TypeError):
        raise HTTPException(400, "Malformed paper.")


@app.post("/api/paper/docx")
def paper_docx(body: PaperDocxReq, c: Ctx = Depends(ctx)):
    try:
        data = paper_to_docx(body.paper, body.key)
    except (KeyError, TypeError, AttributeError):
        raise HTTPException(400, "Malformed paper.")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{body.paper.get('course', 'paper')}_{body.paper.get('exam_type', '')}")
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{name}.docx"'},
    )


@app.post("/api/flashcards")
def flashcards(body: CardsReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    cards = [
        x for x in gen.generate_flashcards(c.llm, c.store, body.n, body.sources)
        if isinstance(x, dict) and x.get("front") and x.get("back")
    ]
    if not cards:
        raise HTTPException(502, "No flashcards came back. Please try again.")
    return {"cards": cards}


@app.post("/api/flashcards/anki")
def flashcards_csv(body: CardsCsvReq):
    try:
        text = gen.flashcards_to_anki_csv(body.cards)
    except KeyError:
        raise HTTPException(400, "Malformed cards.")
    return Response(text, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="flashcards.csv"'})


@app.post("/api/summary")
def summary(body: SummaryReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    return {"summary": qa.summarize(c.llm, c.store, body.sources, body.style)}


@app.post("/api/glossary")
def glossary(body: Sources, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    return {"terms": gen.generate_glossary(c.llm, c.store, body.sources)}


@app.post("/api/likely")
def likely(body: LikelyReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    return {"questions": gen.likely_questions(c.llm, c.store, body.sources, body.n, topics_for(c, body.sources))}


@app.post("/api/plan")
def plan(body: PlanReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    weak = body.weak_topics if body.weak_topics is not None else c.progress.weak_topics()
    return {"plan": gen.study_plan(c.llm, topics_for(c, body.sources), weak, body.days, body.hours)}


@app.post("/api/viva/question")
def viva_q(body: VivaQReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    topic = body.topic
    if not topic:
        weak = body.weak_topics or c.progress.weak_topics()
        topic = weak[0] if weak else random.choice(topics_for(c, body.sources) or ["General"])
    q = gen.viva_question(c.llm, c.store, topic, body.sources)
    if not q:
        raise HTTPException(502, "The examiner did not return a question. Please try again.")
    return q


@app.post("/api/viva/grade")
def viva_grade(body: VivaGradeReq, c: Ctx = Depends(llm_ctx)):
    need_material(c)
    g = gen.grade_answer(c.llm, c.store, body.question, body.rubric, body.answer, body.sources)
    if not g:
        raise HTTPException(502, "Could not mark that answer. Please try again.")
    c.progress.record_viva(body.topic, g["score"])
    return g


@app.get("/api/progress")
def get_progress(c: Ctx = Depends(ctx)):
    return {"topics": c.progress.summary(), "weak": c.progress.weak_topics(), "viva_avg": c.progress.viva_avg()}


@app.post("/api/progress")
def post_progress(items: list[ProgressItem], c: Ctx = Depends(ctx)):
    for it in items[:100]:
        c.progress.record(it.topic, it.correct)
    return {"topics": c.progress.summary(), "weak": c.progress.weak_topics(), "viva_avg": c.progress.viva_avg()}


@app.delete("/api/progress")
def reset_progress(c: Ctx = Depends(ctx)):
    c.progress.reset()
    return {"ok": True}


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
