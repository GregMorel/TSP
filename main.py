from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel
from typing import Optional
import json, os, math, datetime, io
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

app = FastAPI(title="TSP Genetic Challenge")

ADMIN_TOKEN      = os.environ.get("ADMIN_TOKEN", "changeme")
LEADERBOARD_FILE = "leaderboard.json"
ALL_SUBMISSIONS  = "all_submissions.json"
INSTANCES_DIR    = "instances"

# ── Instances TSP ─────────────────────────────────────────────────────────────
INSTANCES: dict[str, dict] = {}

def load_instances():
    global INSTANCES
    if os.path.exists(INSTANCES_DIR):
        for fname in sorted(os.listdir(INSTANCES_DIR)):
            if fname.endswith(".json"):
                iid = fname.replace(".json", "")
                with open(os.path.join(INSTANCES_DIR, fname), encoding="utf-8") as f:
                    INSTANCES[iid] = json.load(f)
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

# ── Tri des instances par nombre de villes croissant ─────────────────────────
INSTANCES = dict(sorted(INSTANCES.items(), key=lambda kv: len(kv[1]["cities"])))

# ── Leaderboard ───────────────────────────────────────────────────────────────
def load_lb() -> dict:
    if not os.path.exists(LEADERBOARD_FILE):
        return {iid: [] for iid in INSTANCES}
    with open(LEADERBOARD_FILE, encoding="utf-8") as f:
        return json.load(f)

def save_lb(lb: dict):
    with open(LEADERBOARD_FILE, "w", encoding="utf-8") as f:
        json.dump(lb, f, indent=2, ensure_ascii=False)

# ── All submissions ───────────────────────────────────────────────────────────
def load_all() -> dict:
    if not os.path.exists(ALL_SUBMISSIONS):
        return {iid: [] for iid in INSTANCES}
    with open(ALL_SUBMISSIONS, encoding="utf-8") as f:
        return json.load(f)

def save_all(data: dict):
    with open(ALL_SUBMISSIONS, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# ── Helpers TSP ───────────────────────────────────────────────────────────────
def haversine(a, b) -> float:
    """Distance à vol d'oiseau en kilomètres entre deux points (lon, lat) en degrés."""
    R = 6371.0
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(h))

def euclidean(a, b) -> float:
    """Distance euclidienne entre deux points (x, y)."""
    return math.sqrt((a[0]-b[0])**2 + (a[1]-b[1])**2)

def dist(instance_id: str, a, b) -> float:
    """Choisit la métrique selon le type d'instance."""
    if INSTANCES[instance_id].get("geographic", True):
        return haversine(a, b)
    return euclidean(a, b)

def tour_distance(cities, order, geographic=True) -> float:
    n = len(cities)
    if geographic:
        return sum(haversine(cities[order[i]], cities[order[(i+1) % n]]) for i in range(n))
    return sum(euclidean(cities[order[i]], cities[order[(i+1) % n]]) for i in range(n))

def validate_solution(instance_id: str, order: list) -> tuple[bool, str, float]:
    if instance_id not in INSTANCES:
        return False, "Instance inconnue", 0.0
    inst = INSTANCES[instance_id]
    cities = inst["cities"]
    n = len(cities)
    if len(order) != n:
        return False, f"La solution doit contenir {n} villes, reçu {len(order)}", 0.0
    if sorted(order) != list(range(n)):
        return False, "La solution doit contenir chaque indice exactement une fois", 0.0
    geographic = inst.get("geographic", True)
    d = tour_distance(cities, order, geographic)
    return True, "OK", round(d, 4)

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
    return {"instance_id": instance_id, "name": inst["name"], "cities": inst["cities"], "geographic": inst.get("geographic", True)}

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

    existing = next((e for e in entries if e["student_id"] == sub.student_id), None)
    improved = False
    if existing is None:
        entries.append({"student_id": sub.student_id, "distance": dist, "timestamp": timestamp})
        improved = True
    elif dist < existing["distance"]:
        existing["distance"] = dist
        existing["timestamp"] = timestamp
        improved = True

    entries.sort(key=lambda e: e["distance"])
    lb[sub.instance_id] = entries[:5]
    save_lb(lb)

    all_data = load_all()
    if sub.instance_id not in all_data:
        all_data[sub.instance_id] = []
    existing_all = next((e for e in all_data[sub.instance_id] if e["student_id"] == sub.student_id), None)
    if existing_all is None:
        all_data[sub.instance_id].append({
            "student_id": sub.student_id, "distance": dist,
            "timestamp": timestamp, "tour": sub.tour
        })
    elif dist < existing_all["distance"]:
        existing_all["distance"] = dist
        existing_all["timestamp"] = timestamp
        existing_all["tour"] = sub.tour
    all_data[sub.instance_id].sort(key=lambda e: e["distance"])
    save_all(all_data)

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
    for iid in INSTANCES:
        result[iid] = {
            "name": INSTANCES[iid]["name"],
            "top5": lb.get(iid, [])
        }
    return result

@app.delete("/leaderboard")
def clear_leaderboard(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")
    save_lb({iid: [] for iid in INSTANCES})
    return {"status": "cleared"}

@app.get("/admin/all")
def get_all_submissions(instance_id: Optional[str] = None,
                        x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")
    data = load_all()
    if instance_id:
        return {instance_id: data.get(instance_id, [])}
    return data

@app.get("/admin/students")
def list_students(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")
    data = load_all()
    students = sorted({e["student_id"] for entries in data.values() for e in entries})
    return {"count": len(students), "students": students}


@app.delete("/admin/reset")
def reset_all(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")
    for f in [LEADERBOARD_FILE, ALL_SUBMISSIONS]:
        if os.path.exists(f):
            os.remove(f)
    return {"status": "reset", "deleted": [LEADERBOARD_FILE, ALL_SUBMISSIONS]}

@app.get("/admin/export")
def export_excel(x_admin_token: str = Header(...)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(403, "Token invalide")

    data = load_all()
    instance_ids = list(INSTANCES.keys())
    all_students = sorted({e["student_id"] for iid in instance_ids for e in data.get(iid, [])})

    wb = Workbook()
    header_font = Font(name="Arial", bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill("solid", start_color="1F3864")
    rank1_fill  = PatternFill("solid", start_color="FFD700")
    rank2_fill  = PatternFill("solid", start_color="C0C8D8")
    rank3_fill  = PatternFill("solid", start_color="CD7F32")
    center      = Alignment(horizontal="center", vertical="center")
    thin        = Side(style="thin", color="CCCCCC")
    border      = Border(left=thin, right=thin, top=thin, bottom=thin)

    def style_header(cell):
        cell.font = header_font; cell.fill = header_fill
        cell.alignment = center; cell.border = border

    def style_cell(cell, fill=None):
        cell.font = Font(name="Arial", size=10)
        cell.alignment = center; cell.border = border
        if fill: cell.fill = fill

    ws = wb.active
    ws.title = "Résumé"
    ws.freeze_panes = "B2"
    style_header(ws.cell(1, 1, "Étudiant"))
    ws.column_dimensions["A"].width = 22

    for col_idx, iid in enumerate(instance_ids, start=2):
        style_header(ws.cell(1, col_idx, INSTANCES[iid]["name"]))
        ws.column_dimensions[get_column_letter(col_idx)].width = 22

    total_col = len(instance_ids) + 2
    style_header(ws.cell(1, total_col, "Score total"))
    ws.column_dimensions[get_column_letter(total_col)].width = 14

    score_lookup = {
        (e["student_id"], iid): e["distance"]
        for iid in instance_ids
        for e in data.get(iid, [])
    }

    for row_idx, student in enumerate(all_students, start=2):
        ws.cell(row_idx, 1, student).font = Font(name="Arial", bold=True, size=10)
        ws.cell(row_idx, 1).border = border
        for col_idx, iid in enumerate(instance_ids, start=2):
            dist = score_lookup.get((student, iid))
            style_cell(ws.cell(row_idx, col_idx, round(dist, 2) if dist is not None else "—"))
        data_cols = [get_column_letter(c) for c in range(2, 2+len(instance_ids))]
        sum_formula = f'=SUMIF({data_cols[0]}{row_idx}:{data_cols[-1]}{row_idx},"<>"&"—")'
        ws.cell(row_idx, total_col, sum_formula).font = Font(name="Arial", size=10, bold=True)
        ws.cell(row_idx, total_col).border = border
        ws.cell(row_idx, total_col).alignment = center

    rank_fills = {1: rank1_fill, 2: rank2_fill, 3: rank3_fill}
    for iid in instance_ids:
        entries = sorted(data.get(iid, []), key=lambda e: e["distance"])
        ws2 = wb.create_sheet(title=INSTANCES[iid]["name"][:31])
        for col_idx, (h, w) in enumerate(zip(["Rang","Étudiant","Distance","Soumis le"],[8,22,14,22]), start=1):
            style_header(ws2.cell(1, col_idx, h))
            ws2.column_dimensions[get_column_letter(col_idx)].width = w
        ws2.freeze_panes = "A2"
        for rank, e in enumerate(entries, start=1):
            ts = e.get("timestamp","")[:19].replace("T"," ")
            for col_idx, val in enumerate([rank, e["student_id"], round(e["distance"],2), ts], start=1):
                style_cell(ws2.cell(rank+1, col_idx, val), rank_fills.get(rank))

    buf = io.BytesIO()
    wb.save(buf); buf.seek(0)
    filename = f"resultats_tsp_{datetime.datetime.utcnow().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

# ── Visualisation (protégée) ──────────────────────────────────────────────────
@app.get("/viz/data")
def viz_data(authorization: Optional[str] = Header(None)):
    if authorization != f"Bearer {ADMIN_TOKEN}":
        raise HTTPException(403, "Accès réservé.")
    all_data = load_all()
    result = {}
    for iid, inst in INSTANCES.items():
        entries = sorted(all_data.get(iid, []), key=lambda e: e["distance"])[:5]
        result[iid] = {
            "name": inst["name"],
            "cities": inst["cities"],
            "labels": inst.get("labels", []),
            "geographic": inst.get("geographic", False),
            "top5": [
                {"student_id": e["student_id"], "distance": round(e["distance"], 2),
                 "tour": e.get("tour", [])}
                for e in entries
            ]
        }
    return result

@app.get("/viz", response_class=HTMLResponse)
def viz_page():
    with open("viz.html", encoding="utf-8") as f:
        return f.read()

# ── Page leaderboard ──────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def leaderboard_page():
    with open("leaderboard.html", encoding="utf-8") as f:
        return f.read()
