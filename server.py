"""
Crop Recommender API.
It proxies predictions to the user's existing Render ML API and stores
farmer inputs, predictions and soil records in MongoDB Atlas.
"""
import os
from datetime import datetime, timezone
from typing import Optional
import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pymongo import MongoClient, DESCENDING

MODEL_API_URL = os.getenv("MODEL_API_URL", "https://crop-recommendation-api-t9pk.onrender.com").rstrip("/")
MONGO_URI = os.getenv("MONGO_URI", "")
DB_NAME = os.getenv("DB_NAME", "Crop Recommender")

app = FastAPI(title="Crop Recommender API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict to your deployed frontend domain before production.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000) if MONGO_URI else None
db = client[DB_NAME] if client is not None else None

class RecommendationRequest(BaseModel):
    inputs: dict
    save: bool = True

class SoilRecord(BaseModel):
    date: str
    Nitrogen: float
    Phosphorous: float
    Potassium: float
    PH: float
    Carbon: float

class DoctorRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1500)

def mongo_ready():
    if db is None:
        raise HTTPException(status_code=503, detail="MongoDB is not configured. Set MONGO_URI in the environment.")

def clean_doc(doc):
    doc["_id"] = str(doc["_id"])
    if isinstance(doc.get("created_at"), datetime):
        doc["created_at"] = doc["created_at"].isoformat()
    return doc

@app.get("/")
def home():
    return {"message": "Crop Recommender API is running"}

@app.get("/health")
def health():
    model_ok = False
    try:
        response = requests.get(MODEL_API_URL + "/health", timeout=20)
        model_ok = response.ok
    except requests.RequestException:
        pass
    mongo_ok = False
    if client is not None:
        try:
            client.admin.command("ping")
            mongo_ok = True
        except Exception:
            pass
    return {"status": "ok", "model_api": model_ok, "mongodb": mongo_ok}

@app.post("/api/recommend")
def recommend(req: RecommendationRequest):
    try:
        response = requests.post(MODEL_API_URL + "/recommend", json=req.inputs, timeout=90)
        response.raise_for_status()
        result = response.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Model API request failed: {exc}")
    recs = result.get("recommendations", [])
    if req.save:
        mongo_ready()
        db.recommendations.insert_one({
            "inputs": req.inputs,
            "recommendations": recs,
            "created_at": datetime.now(timezone.utc)
        })
    return {"message": result.get("message", "Prediction generated"), "recommendations": recs}

@app.get("/api/history")
def history(limit: int = 30):
    mongo_ready()
    docs = list(db.recommendations.find().sort("created_at", DESCENDING).limit(max(1, min(limit, 100))))
    return {"records": [clean_doc(x) for x in docs]}

@app.post("/api/soil")
def save_soil(record: SoilRecord):
    mongo_ready()
    doc = record.model_dump()
    doc["created_at"] = datetime.now(timezone.utc)
    db.soil_records.insert_one(doc)
    return {"message": "Soil record saved"}

@app.get("/api/soil")
def soil_history(limit: int = 30):
    mongo_ready()
    docs = list(db.soil_records.find().sort("date", DESCENDING).limit(max(1, min(limit, 100))))
    return {"records": [clean_doc(x) for x in docs]}

@app.get("/api/summary")
def summary():
    mongo_ready()
    latest = db.recommendations.find_one(sort=[("created_at", DESCENDING)])
    crop = None
    if latest and latest.get("recommendations"):
        crop = latest["recommendations"][0].get("crop")
    return {
        "recommendations": db.recommendations.count_documents({}),
        "soil_records": db.soil_records.count_documents({}),
        "latest_crop": crop
    }

@app.post("/api/doctor")
def crop_doctor(req: DoctorRequest):
    # Optional LLM integration. Keep the key on the server; never put it in app.js.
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
                        {
                            "role": "system",
                            "content": (
                                "You are an agricultural information assistant. Give cautious, "
                                "plain-English first checks only. Ask for crop name, growth stage, "
                                "symptom location and onset if missing. Do not claim certainty, "
                                "do not prescribe pesticide products or dosages, and do not invent "
                                "local diagnoses. Explain that serious or spreading problems need "
                                "confirmation from a qualified local agronomist or agricultural "
                                "extension officer. Keep the answer concise and practical."
                            )
                        },
                        {"role": "user", "content": req.question}
                    ]
                },
                timeout=45
            )
            llm_response.raise_for_status()
            answer = llm_response.json()["choices"][0]["message"]["content"].strip()
            return {"answer": answer, "type": "llm_guidance"}
        except Exception:
            # Fall through to the transparent checklist if the provider is unavailable.
            pass

    # Fallback checklist works without an LLM key and is clearly labelled.
    q = req.question.lower()
    tips = [
        "Record the crop name, growth stage, when the issue began and how widely it has spread.",
        "Check whether the symptoms appear on older leaves, newer leaves, stems, roots or fruit.",
        "Look for visible insects, webbing, fungal growth, waterlogging or recent weather changes.",
        "Compare affected plants with nearby healthy plants and take clear photos for an agricultural expert."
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
