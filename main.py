from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from typing import Any, Optional
import json, os, math, datetime

app = FastAPI(title="TSP Genetic Challenge")

ADMIN_TOKEN  = os.environ.get("ADMIN_TOKEN", "changeme")
LEADERBOARD_FILE = "leaderboard.json"
INSTANCES_DIR    = "instances"

# ── Instances TSP (embarquées en dur, ou chargées depuis /instances/) ─────────
INSTANCES: dict[str, dict] = {}

def load_instances():
    global INSTANCES
    if os.path.exists(INSTANCES_DIR):
        for fname in sorted(os.listdir(INSTANCES_DIR)):
            if fname.endswith(".json"):
                iid = fname.replace(".json", "")
                with open(os.path.join(INSTANCES_DIR, fname)) as f:
                    INSTANCES[iid] = json.load(f)
    # Instances de démonstration si aucun fichier présent
    if not INSTANCES:
        INSTANCES = {
            "tiny_10": {
                "name": "Tiny (10 villes)",
                "cities": [(10,20),(30,5),(52,42),(64,18),(40,60),(75,30),(20,50),(55,70),(80,55),(45,35)]
            },
            "small_20": {
                "name": "Small (20 villes)",
                "cities": [(10,20),(30,5),(52,42),(64,18),(40,60),(75,30),(20,50),(55,70),(80,55),(45,35),
                           (15,75),(60,90),(90,20),(5,50),(70,70),(35,85),(85,40),(25,30),(50,10),(95,65)]
            },
            "medium_50": {
                "name": "Medium (50 villes)",
                "cities": [(int(88*((i*37+13)%97)/97), int(88*((i*53+7)%89)/89)) for i in range(50)]
            },
            "hard_100": {
                "name": "Hard (100 villes)",
                "cities": [(int(95*((i*41+17)%97)/97), int(95*((i*59+11)%89)/89)) for i in range(100)]
            },
            "extreme_200": {
                "name": "Extreme (200 villes)",
                "cities": [(int(99*((i*43+19)%97)/97), int(99*((i*61+13)%89)/89)) for i in range(200)]
            },
            "nightmare_500": {
                "name": "Nightmare (500 villes)",
                "cities": [(int(99*((i*47+23)%97)/97), int(99*((i*67+17)%89)/89)) for i in range(500)]
            },
        }

load_instances()

# ── Leaderboard ───────────────────────────────────────────────────────────────
def load_lb() -> dict:
    if not os.path.exists(LEADERBOARD_FILE):
        return {iid: [] for iid in INSTANCES}
    with open(LEADERBOARD_FILE) as f:
        return json.load(f)

def save_lb(lb: dict):
    with open(LEADERBOARD_FILE, "w") as f:
        json.dump(lb, f, indent=2, ensure_ascii=False)

# ── Helpers TSP ───────────────────────────────────────────────────────────────
def euclidean(a, b) -> float:
    return math.sqrt((a[0]-b[0])**2 + (a[1]-b[1])**2)

def tour_distance(cities, order) -> float:
    n = len(cities)
    return sum(euclidean(cities[order[i]], cities[order[(i+1) % n]]) for i in range(n))

def validate_solution(instance_id: str, order: list) -> tuple[bool, str, float]:
    if instance_id not in INSTANCES:
        return False, "Instance inconnue", 0.0
    cities = INSTANCES[instance_id]["cities"]
    n = len(cities)
    if len(order) != n:
        return False, f"La solution doit contenir {n} villes, reçu {len(order)}", 0.0
    if sorted(order) != list(range(n)):
        return False, "La solution doit contenir chaque indice exactement une fois", 0.0
    dist = tour_distance(cities, order)
    return True, "OK", round(dist, 4)

# ── Modèles ───────────────────────────────────────────────────────────────────
class Submission(BaseModel):
    student_id: str
    instance_id: str
    tour: list[int]

# ── Routes API ────────────────────────────────────────────────────────────────
@app.get("/instances")
def list_instances():
    return {iid: {"name": v["name"], "n_cities": len(v["cities"])} for iid, v in INSTANCES.items()}

@app.get("/instances/{instance_id}")
def get_instance(instance_id: str):
    if instance_id not in INSTANCES:
        raise HTTPException(404, "Instance introuvable")
    inst = INSTANCES[instance_id]
    return {"instance_id": instance_id, "name": inst["name"], "cities": inst["cities"]}

@app.post("/submit")
def submit(sub: Submission):
    valid, msg, dist = validate_solution(sub.instance_id, sub.tour)
    if not valid:
        raise HTTPException(400, detail=msg)

    lb = load_lb()
    if sub.instance_id not in lb:
        lb[sub.instance_id] = []

    entries = lb[sub.instance_id]
    timestamp = datetime.datetime.utcnow().isoformat()

    # Mettre à jour ou insérer le meilleur score de cet étudiant
    existing = next((e for e in entries if e["student_id"] == sub.student_id), None)
    improved = False
    if existing is None:
        entries.append({"student_id": sub.student_id, "distance": dist, "timestamp": timestamp})
        improved = True
    elif dist < existing["distance"]:
        existing["distance"] = dist
        existing["timestamp"] = timestamp
        improved = True

    # Trier et garder top 5
    entries.sort(key=lambda e: e["distance"])
    lb[sub.instance_id] = entries[:5]
    save_lb(lb)

    rank = next((i+1 for i, e in enumerate(lb[sub.instance_id]) if e["student_id"] == sub.student_id), None)
    in_top5 = rank is not None

    return {
        "status": "accepted",
        "distance": dist,
        "improved": improved,
        "in_top5": in_top5 and improved,
        "rank": rank if improved else None,
    }

@app.get("/leaderboard")
def get_leaderboard():
    lb = load_lb()
    result = {}
    for iid, entries in lb.items():
        result[iid] = {
            "name": INSTANCES[iid]["name"] if iid in INSTANCES else iid,
            "top5": entries
        }
    return result

@app.delete("/leaderboard")
def clear_leaderboard(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")
    save_lb({iid: [] for iid in INSTANCES})
    return {"status": "cleared"}

# ── Page leaderboard ──────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def leaderboard_page():
    with open("leaderboard.html") as f:
        return f.read()

# ── Debug leaderboard ─────────────────────────────────────────────────────────
@app.get("/debug/leaderboard")
def debug_leaderboard(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")
    with open(LEADERBOARD_FILE) as f:
        return json.load(f)
