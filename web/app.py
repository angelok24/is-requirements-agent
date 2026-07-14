import asyncio
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import uuid
from urllib.parse import quote
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from docx import Document as DocxDocument
from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sessions.db")

app = FastAPI()
executor = ThreadPoolExecutor(max_workers=4)
jobs: dict = {}


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id          TEXT PRIMARY KEY,
                created_at  TEXT NOT NULL,
                system_name TEXT,
                criticality TEXT,
                uz_level    TEXT,
                passport    TEXT NOT NULL,
                result      TEXT NOT NULL,
                accepted    TEXT NOT NULL,
                rejected    TEXT NOT NULL
            )
        """)


init_db()


@app.post("/analyze")
async def analyze(file: UploadFile, uz_level: str = Form(default="")):
    job_id = str(uuid.uuid4())
    queue: asyncio.Queue = asyncio.Queue()
    jobs[job_id] = {
        "status": "pending",
        "result": None,
        "passport": None,
        "rejected": set(),
        "started_at": time.time(),
        "finished_at": None,
        "queue": queue,
    }

    content = await file.read()
    loop = asyncio.get_running_loop()

    def run_sync():
        from scripts.parse_passport import parse_passport, enrich_components
        from main import run
        from pipeline import checkpoint as ckpt

        def on_progress(event):
            loop.call_soon_threadsafe(queue.put_nowait, event)

        try:
            with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
                tmp.write(content)
                tmp_path = tmp.name

            try:
                on_progress({"step": "parse", "status": "running", "label": "Парсинг паспорта"})
                passport = parse_passport(tmp_path, enrich=False)
                on_progress({"step": "parse", "status": "done"})

                ckpt_key = ckpt.key(passport)

                cached_enrich = ckpt.load(ckpt_key, "enrich")
                if cached_enrich:
                    passport["components"] = cached_enrich
                    on_progress({
                        "step": "enrich",
                        "status": "done",
                        "system_name": passport.get("system_name", ""),
                    })
                else:
                    on_progress({"step": "enrich", "status": "running", "label": "Генерация описаний компонентов"})
                    enrich_components(passport)
                    ckpt.save(ckpt_key, "enrich", passport["components"])
                    on_progress({
                        "step": "enrich",
                        "status": "done",
                        "system_name": passport.get("system_name", ""),
                    })
            finally:
                os.unlink(tmp_path)

            result = run(passport, uz_level=uz_level or None, on_progress=on_progress, ckpt_key=ckpt_key)

            jobs[job_id]["passport"] = passport
            jobs[job_id]["result"] = result
            jobs[job_id]["status"] = "done"
            jobs[job_id]["finished_at"] = time.time()
            on_progress({"step": "done"})

        except Exception as e:
            jobs[job_id]["status"] = "error"
            on_progress({"step": "error", "message": str(e)})

    loop.run_in_executor(executor, run_sync)
    return {"job_id": job_id}


@app.get("/jobs/{job_id}/stream")
async def stream_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404)

    queue = jobs[job_id]["queue"]

    async def generate():
        while True:
            event = await queue.get()
            data = json.dumps(event, ensure_ascii=False)
            yield f"data: {data}\n\n"
            if event.get("step") in ("done", "error"):
                break

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/jobs/{job_id}/result")
async def get_result(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404)
    job = jobs[job_id]
    if job["status"] != "done":
        raise HTTPException(status_code=400, detail="Not ready")
    elapsed = round(job["finished_at"] - job["started_at"])
    return {**job["result"], "elapsed_seconds": elapsed, "rejected": list(job["rejected"])}


@app.post("/jobs/{job_id}/reject/{req_id}")
async def toggle_reject(job_id: str, req_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404)
    job = jobs[job_id]
    if req_id in job["rejected"]:
        job["rejected"].discard(req_id)
        return {"rejected": False}
    else:
        job["rejected"].add(req_id)
        return {"rejected": True}


@app.get("/jobs/{job_id}/export")
async def export_docx(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404)
    job = jobs[job_id]
    if job["status"] != "done":
        raise HTTPException(status_code=400)

    result = job["result"]
    rejected = job["rejected"]

    doc = DocxDocument()
    doc.add_heading(f"Требования ИБ: {result['system_name']}", 0)

    info_parts = [f"Критичность: {result['criticality']}"]
    if result.get("uz_level"):
        info_parts.append(f"Уровень защищённости: {result['uz_level']}")
    doc.add_paragraph(" | ".join(info_parts))

    active_reqs = [r for r in result["requirements"] if r["req_id"] not in rejected]
    doc.add_paragraph(f"Итого требований: {len(active_reqs)}")

    by_section = defaultdict(list)
    for req in active_reqs:
        by_section[req["section_code"]].append(req)

    confidence_labels = {1: "Точно", 2: "Вероятно", 3: "Возможно"}
    for code in sorted(by_section, key=lambda x: int(x)):
        reqs = by_section[code]
        doc.add_heading(f"Секция {code}. {reqs[0]['section_name']}", level=1)
        for req in reqs:
            label = confidence_labels.get(req["confidence_level"], "")
            doc.add_paragraph(f"[{req['req_id']}] [{label}] {req['req_text']}")

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    accepted_ids = [r["req_id"] for r in result["requirements"] if r["req_id"] not in rejected]
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO sessions
                (id, created_at, system_name, criticality, uz_level, passport, result, accepted, rejected)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(job["started_at"])),
                result.get("system_name", ""),
                result.get("criticality", ""),
                result.get("uz_level", ""),
                json.dumps(job["passport"], ensure_ascii=False),
                json.dumps(result, ensure_ascii=False),
                json.dumps(accepted_ids, ensure_ascii=False),
                json.dumps(list(rejected), ensure_ascii=False),
            ),
        )

    filename = f"requirements_{result['system_name']}.docx"
    return Response(
        content=buf.read(),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


app.mount("/", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static"), html=True), name="static")
