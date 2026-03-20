from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel
from typing import Any, Optional
import json, os, datetime

app = FastAPI(title="Collecte TP")

ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "changeme")
RESULTS_FILE = "results.json"

# ── Modèle de soumission ──────────────────────────────────────────────────────
class Submission(BaseModel):
    student_id: str          # ex : "nom_prenom" ou numéro étudiant
    tp_name: str             # ex : "TP3_graphes"
    data: dict[str, Any]     # résultats libres en JSON

# ── Helpers ──────────────────────────────────────────────────────────────────
def load_results() -> list:
    if not os.path.exists(RESULTS_FILE):
        return []
    with open(RESULTS_FILE) as f:
        return json.load(f)

def save_results(results: list):
    with open(RESULTS_FILE, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

# ── Routes ───────────────────────────────────────────────────────────────────
@app.get("/")
def root():
    return {"status": "ok", "message": "Serveur collecte TP"}

@app.post("/submit")
def submit(submission: Submission):
    results = load_results()
    entry = {
        "timestamp": datetime.datetime.utcnow().isoformat(),
        **submission.model_dump()
    }
    results.append(entry)
    save_results(results)
    return {"status": "received", "timestamp": entry["timestamp"]}

@app.get("/results")
def get_results(tp_name: Optional[str] = None,
                x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="Token invalide")
    results = load_results()
    if tp_name:
        results = [r for r in results if r.get("tp_name") == tp_name]
    return {"count": len(results), "results": results}

@app.delete("/results")
def clear_results(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="Token invalide")
    save_results([])
    return {"status": "cleared"}
