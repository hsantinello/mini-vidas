"""Painel web local para navegar pelas simulações."""
from __future__ import annotations

import gc
import json
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from ..config import RUNS_DIR

app = FastAPI(title="MINI VIDAS")
HERE = Path(__file__).resolve().parent


def _db(run: str) -> sqlite3.Connection:
    path = (RUNS_DIR / run / "sim.db").resolve()
    if RUNS_DIR.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "simulação não encontrada")
    return sqlite3.connect(path)


def _meta(c: sqlite3.Connection) -> dict:
    return {k: json.loads(v) for k, v in c.execute("SELECT key, value FROM meta")}


@app.get("/")
def index():
    return FileResponse(HERE / "index.html")


@app.get("/api/runs")
def runs():
    out = []
    for d in sorted(RUNS_DIR.glob("*/sim.db"), reverse=True):
        try:
            c = sqlite3.connect(d)
            m = _meta(c)
            last = c.execute("SELECT data FROM daily ORDER BY day DESC LIMIT 1").fetchone()
            c.close()
        except sqlite3.Error:
            continue
        last = json.loads(last[0]) if last else {}
        name = d.parent.name
        try:
            created = datetime.strptime(name[:15], "%Y%m%d_%H%M%S").strftime("%d/%m %H:%M")
        except ValueError:
            created = ""
        mode = m.get("mode") or ""
        out.append({"id": name, "title": m.get("scenario_title", "?"), "population": m.get("population"),
                    "years": m.get("years"), "mode": mode, "alive": last.get("population"),
                    "dead": last.get("dead_total"), "finished": "finished" in m, "created": created,
                    "seed": m.get("seed"), "dry_run": "dry-run" in mode or "_dryrun" in name,
                    "daily_model": m.get("daily_model", "rules"),
                    "uses_claude": bool(m.get("model_agent")) and "dry-run" not in mode})
    return out


@app.get("/api/batches")
def batches():
    out = []
    for f in sorted(RUNS_DIR.glob("*/lote.json"), reverse=True):
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))["meta"]
        except (OSError, ValueError, KeyError):
            continue
        out.append({"id": f.parent.name, **meta})
    return out


@app.get("/api/batches/{bid}")
def batch_detail(bid: str):
    f = (RUNS_DIR / bid / "lote.json").resolve()
    if f.parent.parent != RUNS_DIR.resolve() or not f.exists():
        raise HTTPException(404, "lote não encontrado")
    data = json.loads(f.read_text(encoding="utf-8"))
    md = f.parent / "resumo.md"
    data["summary_md"] = md.read_text(encoding="utf-8") if md.exists() else ""
    return data


@app.delete("/api/runs/{run}")
def delete_run(run: str):
    """Apaga uma simulação (pasta runs/<id>), a pedido do usuário pelo painel."""
    target = (RUNS_DIR / run).resolve()
    if target.parent != RUNS_DIR.resolve() or not ((target / "sim.db").exists() or (target / "lote.json").exists()):
        raise HTTPException(404, "simulação não encontrada")
    gc.collect()  # fecha conexões SQLite pendentes (no Windows, arquivo aberto não pode ser apagado)
    for attempt in range(3):
        try:
            shutil.rmtree(target)
            return {"deleted": run}
        except PermissionError:
            time.sleep(0.3)
            gc.collect()
    raise HTTPException(409, "a simulação está em uso (ainda rodando?)")


@app.get("/api/runs/{run}/summary")
def summary(run: str):
    c = _db(run)
    m = _meta(c)
    rows = [json.loads(r[0]) for r in c.execute("SELECT data FROM daily ORDER BY day")]
    kinds = dict(c.execute("SELECT kind, COUNT(*) FROM events GROUP BY kind").fetchall())
    causes: dict[str, int] = {}
    for (d,) in c.execute("SELECT data FROM events WHERE kind='morte'"):
        k = json.loads(d).get("cause", "?")
        causes[k] = causes.get(k, 0) + 1
    return {"meta": m, "daily": rows, "event_counts": kinds, "death_causes": causes}


@app.get("/api/runs/{run}/events")
def events(run: str, min_importance: int = 5, kind: str | None = None, limit: int = 400):
    c = _db(run)
    q = "SELECT day, kind, text, importance, people FROM events WHERE importance >= ?"
    args: list = [min_importance]
    if kind:
        q += " AND kind = ?"
        args.append(kind)
    q += " ORDER BY day DESC, importance DESC LIMIT ?"
    args.append(limit)
    return [{"day": d, "kind": k, "text": t, "importance": i, "people": json.loads(p)} for d, k, t, i, p in c.execute(q, args)]


@app.get("/api/runs/{run}/reports")
def reports(run: str):
    c = _db(run)
    return [{"period": p, "d0": d0, "d1": d1, "text": t, "source": s}
            for p, d0, d1, t, s in c.execute("SELECT period, d0, d1, text, source FROM reports ORDER BY d0")]


@app.get("/api/runs/{run}/people")
def people(run: str):
    c = _db(run)
    featured = set(_meta(c).get("featured", []))
    out = []
    for pid, data in c.execute("SELECT id, data FROM persons"):
        p = json.loads(data)
        out.append({"id": pid, "name": p["name"], "age": int(p["age"]), "sex": p["sex"], "profession": p["profession"],
                    "alive": p["alive"], "left": p["left_city"], "cause": p["death_cause"],
                    "group": (p.get("group") or {}).get("name"), "crimes": p["crimes"],
                    "wellbeing": round(p.get("wellbeing", 0), 2), "featured": pid in featured})
    diary_counts = dict(c.execute("SELECT person_id, COUNT(*) FROM diary GROUP BY person_id").fetchall())
    for p in out:
        p["diary"] = diary_counts.get(p["id"], 0)
    return out


@app.get("/api/runs/{run}/people/{pid}")
def person(run: str, pid: int):
    c = _db(run)
    r = c.execute("SELECT data FROM persons WHERE id = ?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "pessoa não encontrada")
    p = json.loads(r[0])
    p["diary"] = [{"day": d, "kind": k, "text": t, "source": s} for d, k, t, s in
                  c.execute("SELECT day, kind, text, source FROM diary WHERE person_id = ? ORDER BY day", (pid,))]
    p["events"] = [{"day": d, "kind": k, "text": t} for d, k, t, people in
                   c.execute("SELECT day, kind, text, people FROM events ORDER BY day")
                   if pid in json.loads(people)][-80:]
    return p
