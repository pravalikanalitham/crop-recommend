import os
from datetime import datetime, date
from decimal import Decimal
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text, bindparam
from sqlalchemy.exc import SQLAlchemyError

MODEL_API_URL = os.getenv("MODEL_API_URL", "https://crop-recommendation-api-t9pk.onrender.com").rstrip("/")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("mysql://"):
    DATABASE_URL = "mysql+pymysql://" + DATABASE_URL[len("mysql://"):]
DB_SSL = os.getenv("DB_SSL", "").lower() in ("1", "true", "yes")  # true for most cloud MySQL hosts

NUMERIC_INPUTS = ["Temperature", "Humidity", "Rainfall", "PH", "Nitrogen", "Phosphorous", "Potassium", "Carbon"]
CATEGORY_INPUTS = ["Soil", "Season", "Secondary_Season"]

app = FastAPI(title="Crop Recommender API", version="4.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict to your deployed frontend domain before public release.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = None
if DATABASE_URL:
    connect_args = {}
    if DB_SSL:
        import certifi
        connect_args["ssl"] = {"ca": certifi.where()}
    engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_recycle=280, connect_args=connect_args)


def init_db():
    """Apply schema.sql (CREATE TABLE IF NOT EXISTS + seed data)."""
    if engine is None:
        return
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
        with open(path, encoding="utf-8") as f:
            sql = "\n".join(l for l in f.read().splitlines() if not l.strip().startswith("--"))
        with engine.begin() as conn:
            for stmt in sql.split(";"):
                if stmt.strip():
                    conn.execute(text(stmt))
    except Exception as exc:
        print("DB init warning:", exc)


init_db()


# ---------------------------------------------------------------- models
class FieldIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    location: Optional[str] = Field(default=None, max_length=120)
    soil: Optional[str] = Field(default=None, max_length=40)
    area_acres: Optional[float] = Field(default=None, ge=0, le=999999)


class RecommendationRequest(BaseModel):
    inputs: dict
    save: bool = True
    field_id: Optional[str] = None


class SoilRecord(BaseModel):
    date: str
    Nitrogen: float = Field(ge=0)
    Phosphorous: float = Field(ge=0)
    Potassium: float = Field(ge=0)
    PH: float = Field(ge=0, le=14)
    Carbon: float = Field(ge=0)
    field_id: Optional[str] = None


class DoctorRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1500)


# ---------------------------------------------------------------- helpers
def db_ready():
    if engine is None:
        raise HTTPException(status_code=503, detail="Database is not configured. Set DATABASE_URL in the environment.")


def clean(d):
    for k, v in list(d.items()):
        if isinstance(v, (datetime, date)):
            d[k] = v.isoformat()
        elif isinstance(v, Decimal):
            d[k] = float(v)
    if "id" in d:
        d["_id"] = str(d["id"])
    return d


def fetch_all(sql, **params):
    db_ready()
    with engine.connect() as conn:
        return [clean(dict(r)) for r in conn.execute(text(sql), params).mappings()]


def fetch_one(sql, **params):
    rows = fetch_all(sql, **params)
    return rows[0] if rows else None


def execute(sql, **params):
    db_ready()
    with engine.begin() as conn:
        return conn.execute(text(sql), params)


def lookup_id(table, name, label):
    """Resolve a category name (Soil / Season) to its lookup-table id."""
    row = fetch_one(f"SELECT id FROM {table} WHERE name = :n", n=str(name).strip())
    if not row:
        valid = ", ".join(r["name"] for r in fetch_all(f"SELECT name FROM {table} ORDER BY id"))
        raise HTTPException(status_code=422, detail=f"{label} must be one of: {valid}")
    return row["id"]


def check_field(field_id):
    if field_id in (None, ""):
        return None
    try:
        fid = int(field_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="Field not found")
    if not fetch_one("SELECT id FROM fields WHERE id=:i", i=fid):
        raise HTTPException(status_code=404, detail="Field not found")
    return fid


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="date must look like YYYY-MM-DD")


# ---------------------------------------------------------------- basic
@app.get("/")
def home():
    return {"message": "Crop Recommender API is running"}


@app.get("/health")
def health():
    model_ok = False
    try:
        model_ok = requests.get(MODEL_API_URL + "/health", timeout=20).ok
    except requests.RequestException:
        pass
    db_ok = False
    if engine is not None:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            pass
    return {"status": "ok", "model_api": model_ok, "database": db_ok}


# ---------------------------------------------------------------- fields (CRUD)
FIELD_SELECT = ("SELECT f.id, f.name, f.location, st.name AS soil, f.area_acres, f.created_at "
                "FROM fields f LEFT JOIN soil_types st ON st.id = f.soil_type_id ")


@app.post("/api/fields")
def create_field(req: FieldIn):
    soil_id = lookup_id("soil_types", req.soil, "Soil type") if req.soil else None
    res = execute("INSERT INTO fields (name, location, soil_type_id, area_acres) VALUES (:n, :l, :s, :a)",
                  n=req.name.strip(), l=req.location, s=soil_id, a=req.area_acres)
    return fetch_one(FIELD_SELECT + "WHERE f.id=:i", i=res.lastrowid)


@app.get("/api/fields")
def list_fields():
    return {"records": fetch_all(FIELD_SELECT + "ORDER BY f.created_at DESC, f.id DESC")}


@app.put("/api/fields/{field_id}")
def update_field(field_id: int, req: FieldIn):
    check_field(field_id)
    soil_id = lookup_id("soil_types", req.soil, "Soil type") if req.soil else None
    execute("UPDATE fields SET name=:n, location=:l, soil_type_id=:s, area_acres=:a WHERE id=:i",
            n=req.name.strip(), l=req.location, s=soil_id, a=req.area_acres, i=field_id)
    return {"message": "Field updated"}


@app.delete("/api/fields/{field_id}")
def delete_field(field_id: int):
    check_field(field_id)
    # Foreign keys do the rest: soil_records are deleted (CASCADE), recommendations.field_id becomes NULL.
    execute("DELETE FROM fields WHERE id=:i", i=field_id)
    return {"message": "Field deleted"}


# ---------------------------------------------------------------- recommendations
@app.post("/api/recommend")
def recommend(req: RecommendationRequest):
    inp = req.inputs
    for key in NUMERIC_INPUTS:
        v = inp.get(key)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise HTTPException(status_code=422, detail=f"'{key}' is required and must be a number.")
    for key in CATEGORY_INPUTS:
        if not str(inp.get(key, "")).strip():
            raise HTTPException(status_code=422, detail=f"'{key}' is required.")
    soil_id = lookup_id("soil_types", inp["Soil"], "Soil")
    season_id = lookup_id("seasons", inp["Season"], "Season")
    season2_id = lookup_id("seasons", inp["Secondary_Season"], "Secondary_Season")
    field_id = check_field(req.field_id)

    try:
        response = requests.post(MODEL_API_URL + "/recommend", json=inp, timeout=90)
        response.raise_for_status()
        result = response.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Model API request failed: {exc}")
    recs = result.get("recommendations", [])

    if req.save:
        db_ready()
        try:
            with engine.begin() as conn:  # one transaction: all rows or none
                rec_id = conn.execute(text(
                    "INSERT INTO recommendations (field_id, temperature, humidity, rainfall, ph, nitrogen, "
                    "phosphorous, potassium, carbon, soil_type_id, season_id, secondary_season_id) VALUES "
                    "(:f, :t, :h, :r, :ph, :n, :p, :k, :c, :s, :se, :se2)"),
                    {"f": field_id, "t": inp["Temperature"], "h": inp["Humidity"], "r": inp["Rainfall"],
                     "ph": inp["PH"], "n": inp["Nitrogen"], "p": inp["Phosphorous"], "k": inp["Potassium"],
                     "c": inp["Carbon"], "s": soil_id, "se": season_id, "se2": season2_id}).lastrowid
                rank = 0
                for r in recs[:3]:
                    crop = str(r.get("crop", "")).strip()
                    if not crop:
                        continue
                    rank += 1
                    conn.execute(text("INSERT IGNORE INTO crops (name) VALUES (:n)"), {"n": crop})
                    crop_id = conn.execute(text("SELECT id FROM crops WHERE name=:n"), {"n": crop}).scalar()
                    conn.execute(text("INSERT INTO recommendation_results (recommendation_id, rank_no, crop_id, confidence) "
                                      "VALUES (:r, :k, :c, :f)"),
                                 {"r": rec_id, "k": rank, "c": crop_id,
                                  "f": max(0, min(100, float(r.get("confidence") or 0)))})
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=500, detail=f"Could not save recommendation: {exc.__class__.__name__}")
    return {"message": result.get("message", "Prediction generated"), "recommendations": recs}


@app.get("/api/history")
def history(limit: int = 30):
    limit = max(1, min(limit, 100))
    rows = fetch_all(
        "SELECT r.id, r.field_id, r.created_at, r.temperature, r.humidity, r.rainfall, r.ph, r.nitrogen, "
        "r.phosphorous, r.potassium, r.carbon, st.name AS soil, se.name AS season, se2.name AS secondary_season "
        "FROM recommendations r "
        "JOIN soil_types st ON st.id = r.soil_type_id "
        "JOIN seasons se ON se.id = r.season_id "
        "JOIN seasons se2 ON se2.id = r.secondary_season_id "
        "ORDER BY r.created_at DESC, r.id DESC LIMIT :l", l=limit)
    results = {}
    if rows:
        stmt = text("SELECT rr.recommendation_id, rr.rank_no, c.name AS crop, rr.confidence "
                    "FROM recommendation_results rr JOIN crops c ON c.id = rr.crop_id "
                    "WHERE rr.recommendation_id IN :ids ORDER BY rr.recommendation_id, rr.rank_no"
                    ).bindparams(bindparam("ids", expanding=True))
        with engine.connect() as conn:
            for x in conn.execute(stmt, {"ids": [r["id"] for r in rows]}).mappings():
                results.setdefault(x["recommendation_id"], []).append(
                    {"crop": x["crop"], "confidence": float(x["confidence"])})
    out = []
    for r in rows:
        out.append({
            "_id": r["_id"], "field_id": r["field_id"], "created_at": r["created_at"],
            "inputs": {"Temperature": r["temperature"], "Humidity": r["humidity"], "Rainfall": r["rainfall"],
                       "PH": r["ph"], "Nitrogen": r["nitrogen"], "Phosphorous": r["phosphorous"],
                       "Potassium": r["potassium"], "Carbon": r["carbon"], "Soil": r["soil"],
                       "Season": r["season"], "Secondary_Season": r["secondary_season"]},
            "recommendations": results.get(r["id"], []),
        })
    return {"records": out}


@app.delete("/api/history/{record_id}")
def delete_history(record_id: int):
    if not fetch_one("SELECT id FROM recommendations WHERE id=:i", i=record_id):
        raise HTTPException(status_code=404, detail="Record not found")
    execute("DELETE FROM recommendations WHERE id=:i", i=record_id)  # results cascade
    return {"message": "Recommendation deleted"}


# ---------------------------------------------------------------- soil records (CRUD)
SOIL_SELECT = ("SELECT id, field_id, record_date AS date, nitrogen AS Nitrogen, phosphorous AS Phosphorous, "
               "potassium AS Potassium, ph AS PH, carbon AS Carbon, created_at FROM soil_records ")


@app.post("/api/soil")
def save_soil(rec: SoilRecord):
    field_id = check_field(rec.field_id)
    execute("INSERT INTO soil_records (field_id, record_date, nitrogen, phosphorous, potassium, ph, carbon) "
            "VALUES (:f, :d, :n, :p, :k, :ph, :c)",
            f=field_id, d=parse_date(rec.date), n=rec.Nitrogen, p=rec.Phosphorous,
            k=rec.Potassium, ph=rec.PH, c=rec.Carbon)
    return {"message": "Soil record saved"}


@app.get("/api/soil")
def soil_history(limit: int = 30, field_id: Optional[int] = None):
    limit = max(1, min(limit, 100))
    if field_id is not None:
        rows = fetch_all(SOIL_SELECT + "WHERE field_id=:f ORDER BY record_date DESC, id DESC LIMIT :l", f=field_id, l=limit)
    else:
        rows = fetch_all(SOIL_SELECT + "ORDER BY record_date DESC, id DESC LIMIT :l", l=limit)
    return {"records": rows}


@app.put("/api/soil/{record_id}")
def update_soil(record_id: int, rec: SoilRecord):
    if not fetch_one("SELECT id FROM soil_records WHERE id=:i", i=record_id):
        raise HTTPException(status_code=404, detail="Record not found")
    field_id = check_field(rec.field_id)
    execute("UPDATE soil_records SET field_id=:f, record_date=:d, nitrogen=:n, phosphorous=:p, potassium=:k, "
            "ph=:ph, carbon=:c WHERE id=:i",
            f=field_id, d=parse_date(rec.date), n=rec.Nitrogen, p=rec.Phosphorous, k=rec.Potassium,
            ph=rec.PH, c=rec.Carbon, i=record_id)
    return {"message": "Soil record updated"}


@app.delete("/api/soil/{record_id}")
def delete_soil(record_id: int):
    if not fetch_one("SELECT id FROM soil_records WHERE id=:i", i=record_id):
        raise HTTPException(status_code=404, detail="Record not found")
    execute("DELETE FROM soil_records WHERE id=:i", i=record_id)
    return {"message": "Soil record deleted"}


@app.get("/api/summary")
def summary():
    n = lambda t: fetch_one(f"SELECT COUNT(*) AS n FROM {t}")["n"]
    latest = fetch_one(
        "SELECT c.name AS crop FROM recommendations r "
        "JOIN recommendation_results rr ON rr.recommendation_id = r.id AND rr.rank_no = 1 "
        "JOIN crops c ON c.id = rr.crop_id ORDER BY r.created_at DESC, r.id DESC LIMIT 1")
    top = fetch_all("SELECT c.name AS crop, COUNT(*) AS count FROM recommendation_results rr "
                    "JOIN crops c ON c.id = rr.crop_id WHERE rr.rank_no = 1 "
                    "GROUP BY c.name ORDER BY count DESC LIMIT 5")
    return {"recommendations": n("recommendations"), "soil_records": n("soil_records"), "fields": n("fields"),
            "latest_crop": latest["crop"] if latest else None, "top_crops": top}


# ---------------------------------------------------------------- crop doctor
@app.post("/api/doctor")
def crop_doctor(req: DoctorRequest):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if api_key:
        try:
            llm_response = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    "temperature": 0.2,
                    "messages": [
                        {"role": "system", "content": (
                            "You are an agricultural information assistant. Give cautious, "
                            "plain-English first checks only. Ask for crop name, growth stage, "
                            "symptom location and onset if missing. Do not claim certainty, "
                            "do not prescribe pesticide products or dosages, and do not invent "
                            "local diagnoses. Explain that serious or spreading problems need "
                            "confirmation from a qualified local agronomist or agricultural "
                            "extension officer. Keep the answer concise and practical.")},
                        {"role": "user", "content": req.question},
                    ],
                },
                timeout=45,
            )
            llm_response.raise_for_status()
            answer = llm_response.json()["choices"][0]["message"]["content"].strip()
            return {"answer": answer, "type": "llm_guidance"}
        except Exception:
            pass

    q = req.question.lower()
    tips = [
        "Record the crop name, growth stage, when the issue began and how widely it has spread.",
        "Check whether the symptoms appear on older leaves, newer leaves, stems, roots or fruit.",
        "Look for visible insects, webbing, fungal growth, waterlogging or recent weather changes.",
        "Compare affected plants with nearby healthy plants and take clear photos for an agricultural expert.",
    ]
    if any(w in q for w in ["yellow", "yellowing", "pale", "chlorosis"]):
        tips += ["Yellowing can have several causes, including nutrient, water, root or disease stress. A soil test and symptom pattern are needed before identifying the cause."]
    if any(w in q for w in ["spot", "spots", "patch", "blight", "fungus", "fungal"]):
        tips += ["Avoid handling wet affected plants and note whether spots are spreading after humid or rainy conditions. Do not assume every spot is fungal."]
    if any(w in q for w in ["wilt", "wilting", "dry"]):
        tips += ["Check soil moisture at root depth and inspect drainage. Wilting can occur with both insufficient water and root problems."]
    if any(w in q for w in ["insect", "pest", "worm", "caterpillar", "aphid"]):
        tips += ["Inspect the underside of leaves and growing tips; note the insect appearance and approximate number before choosing any control method."]
    answer = "Here is a safe first-check list based on the words in your description:\n\n" + "\n".join(f"• {x}" for x in tips)
    answer += "\n\nThis is general guidance, not an AI diagnosis. Do not apply a pesticide or treatment based only on this response. Consult a local agronomist or agricultural extension officer for confirmation."
    return {"answer": answer, "type": "rule_based_guidance"}
