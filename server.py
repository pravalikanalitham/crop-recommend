"""
Crop Recommender API — MySQL edition.

Frontend -> FastAPI -> (existing Render ML API + MySQL)
Set DATABASE_URL in the environment. Example:
mysql+pymysql://crop_user:URL_ENCODED_PASSWORD@localhost:3306/crop_recommender
"""
import os
from datetime import datetime, timezone
from typing import Optional

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field as PydanticField
from sqlalchemy import (
    create_engine, Column, Integer, String, Float, DateTime, Date, JSON,
    ForeignKey, text
)
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.exc import SQLAlchemyError

load_dotenv()  # Reads local .env; hosted services should use their environment settings.

MODEL_API_URL = os.getenv(
    "MODEL_API_URL",
    "https://crop-recommendation-api-t9pk.onrender.com"
).rstrip("/")
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "mysql+pymysql://root:Pramisri%402008@127.0.0.1:3306/crop_recommender"
)
if DATABASE_URL.startswith("mysql+mysqldb://"):
    DATABASE_URL = DATABASE_URL.replace(
        "mysql+mysqldb://",
        "mysql+pymysql://",
        1
    )

elif DATABASE_URL.startswith("mysql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "mysql://",
        "mysql+pymysql://",
        1
    )

print("Database driver:", DATABASE_URL.split("://")[0])
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=1800,
    connect_args={"connect_timeout": 10},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

app = FastAPI(title="Crop Recommender API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class FieldRow(Base):
    __tablename__ = "fields"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(150), nullable=False)
    location = Column(String(255), nullable=True)
    soil = Column(String(100), nullable=True)
    area_acres = Column(Float, nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class RecommendationRow(Base):
    __tablename__ = "recommendations"
    id = Column(Integer, primary_key=True, autoincrement=True)
    inputs = Column(JSON, nullable=False)
    recommendations = Column(JSON, nullable=False)
    field_id = Column(Integer, ForeignKey("fields.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class SoilRecordRow(Base):
    __tablename__ = "soil_records"
    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False)
    Nitrogen = Column(Float, nullable=False)
    Phosphorous = Column(Float, nullable=False)
    Potassium = Column(Float, nullable=False)
    PH = Column(Float, nullable=False)
    Carbon = Column(Float, nullable=False)
    field_id = Column(Integer, ForeignKey("fields.id", ondelete="CASCADE"), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class RecommendationRequest(BaseModel):
    inputs: dict
    save: bool = True
    field_id: Optional[int] = None


class SoilRecord(BaseModel):
    date: str
    Nitrogen: float
    Phosphorous: float
    Potassium: float
    PH: float
    Carbon: float
    field_id: Optional[int] = None


class FieldCreate(BaseModel):
    name: str = PydanticField(min_length=1, max_length=150)
    location: Optional[str] = None
    soil: Optional[str] = None
    area_acres: Optional[float] = PydanticField(default=None, ge=0)


class FieldUpdate(FieldCreate):
    pass


class DoctorRequest(BaseModel):
    question: str = PydanticField(min_length=3, max_length=1500)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def require_field(db, field_id):
    if field_id is None:
        return
    if db.get(FieldRow, field_id) is None:
        raise HTTPException(status_code=404, detail="Field not found")


def field_dict(row):
    return {
        "_id": str(row.id),
        "name": row.name,
        "location": row.location,
        "soil": row.soil,
        "area_acres": row.area_acres,
    }


def recommendation_dict(row):
    created = row.created_at
    return {
        "_id": str(row.id),
        "inputs": row.inputs,
        "recommendations": row.recommendations,
        "field_id": str(row.field_id) if row.field_id is not None else None,
        "created_at": created.isoformat() if created else None,
    }


def soil_dict(row):
    return {
        "_id": str(row.id),
        "date": row.date.isoformat(),
        "Nitrogen": row.Nitrogen,
        "Phosphorous": row.Phosphorous,
        "Potassium": row.Potassium,
        "PH": row.PH,
        "Carbon": row.Carbon,
        "field_id": str(row.field_id) if row.field_id is not None else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@app.on_event("startup")
def create_tables():
    # Convenient for first deployment. schema.sql is also provided for manual setup.
    Base.metadata.create_all(bind=engine)


@app.get("/")
def home():
    return {"message": "Crop Recommender API is running", "database": "MySQL"}


@app.get("/health")
def health():
    model_ok = False
    try:
        response = requests.get(MODEL_API_URL + "/health", timeout=20)
        model_ok = response.ok
    except requests.RequestException:
        pass

    mysql_ok = False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        mysql_ok = True
    except SQLAlchemyError:
        pass

    return {"status": "ok", "model_api": model_ok, "mysql": mysql_ok}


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
        db = SessionLocal()
        try:
            require_field(db, req.field_id)
            row = RecommendationRow(
                inputs=req.inputs,
                recommendations=recs,
                field_id=req.field_id,
                created_at=datetime.now(timezone.utc),
            )
            db.add(row)
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(status_code=503, detail=f"MySQL save failed: {exc}")
        finally:
            db.close()

    return {"message": result.get("message", "Prediction generated"), "recommendations": recs}


@app.get("/api/history")
def history(limit: int = 30, field_id: Optional[int] = None):
    db = SessionLocal()
    try:
        query = db.query(RecommendationRow)
        if field_id is not None:
            query = query.filter(RecommendationRow.field_id == field_id)
        rows = query.order_by(RecommendationRow.created_at.desc()).limit(max(1, min(limit, 100))).all()
        return {"records": [recommendation_dict(row) for row in rows]}
    finally:
        db.close()


@app.post("/api/soil")
def save_soil(record: SoilRecord):
    db = SessionLocal()
    try:
        require_field(db, record.field_id)
        try:
            parsed_date = datetime.strptime(record.date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=422, detail="date must use YYYY-MM-DD format")

        row = SoilRecordRow(
            date=parsed_date,
            Nitrogen=record.Nitrogen,
            Phosphorous=record.Phosphorous,
            Potassium=record.Potassium,
            PH=record.PH,
            Carbon=record.Carbon,
            field_id=record.field_id,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
        return {"message": "Soil record saved"}
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"MySQL save failed: {exc}")
    finally:
        db.close()


@app.get("/api/soil")
def soil_history(limit: int = 30, field_id: Optional[int] = None):
    db = SessionLocal()
    try:
        query = db.query(SoilRecordRow)
        if field_id is not None:
            query = query.filter(SoilRecordRow.field_id == field_id)
        rows = query.order_by(SoilRecordRow.date.desc(), SoilRecordRow.id.desc()).limit(max(1, min(limit, 100))).all()
        return {"records": [soil_dict(row) for row in rows]}
    finally:
        db.close()


@app.get("/api/summary")
def summary():
    db = SessionLocal()
    try:
        recommendation_count = db.query(RecommendationRow).count()
        soil_count = db.query(SoilRecordRow).count()
        latest = db.query(RecommendationRow).order_by(RecommendationRow.created_at.desc()).first()
        crop = None
        if latest and latest.recommendations:
            crop = latest.recommendations[0].get("crop")
        return {
            "recommendations": recommendation_count,
            "soil_records": soil_count,
            "latest_crop": crop,
        }
    finally:
        db.close()


@app.get("/api/fields")
def list_fields():
    db = SessionLocal()
    try:
        rows = db.query(FieldRow).order_by(FieldRow.id.desc()).all()
        return {"records": [field_dict(row) for row in rows]}
    finally:
        db.close()


@app.post("/api/fields")
def add_field(field: FieldCreate):
    db = SessionLocal()
    try:
        row = FieldRow(**field.model_dump())
        db.add(row)
        db.commit()
        db.refresh(row)
        return {"message": "Field added", "record": field_dict(row)}
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"MySQL save failed: {exc}")
    finally:
        db.close()


@app.put("/api/fields/{field_id}")
def update_field(field_id: int, field: FieldUpdate):
    db = SessionLocal()
    try:
        row = db.get(FieldRow, field_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Field not found")
        for key, value in field.model_dump().items():
            setattr(row, key, value)
        db.commit()
        db.refresh(row)
        return {"message": "Field updated", "record": field_dict(row)}
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"MySQL update failed: {exc}")
    finally:
        db.close()


@app.delete("/api/fields/{field_id}")
def delete_field(field_id: int):
    db = SessionLocal()
    try:
        row = db.get(FieldRow, field_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Field not found")
        # Explicitly remove associated soil readings; recommendation history is retained
        # with field_id cleared by the database foreign-key rule.
        db.query(SoilRecordRow).filter(SoilRecordRow.field_id == field_id).delete(synchronize_session=False)
        db.delete(row)
        db.commit()
        return {"message": "Field and its soil records deleted"}
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"MySQL delete failed: {exc}")
    finally:
        db.close()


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
                            ),
                        },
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
        "Check whether symptoms appear on older leaves, newer leaves, stems, roots or fruit.",
        "Look for visible insects, webbing, fungal growth, waterlogging or recent weather changes.",
        "Compare affected plants with nearby healthy plants and take clear photos for an agricultural expert.",
    ]
    if any(w in q for w in ["yellow", "yellowing", "pale", "chlorosis"]):
        tips.append("Yellowing can have several causes, including nutrient, water, root or disease stress. A soil test and symptom pattern are needed before identifying the cause.")
    if any(w in q for w in ["spot", "spots", "patch", "blight", "fungus", "fungal"]):
        tips.append("Avoid handling wet affected plants and note whether spots are spreading after humid or rainy conditions. Do not assume every spot is fungal.")
    if any(w in q for w in ["wilt", "wilting", "dry"]):
        tips.append("Check soil moisture at root depth and inspect drainage. Wilting can occur with both insufficient water and root problems.")
    if any(w in q for w in ["insect", "pest", "worm", "caterpillar", "aphid"]):
        tips.append("Inspect the underside of leaves and growing tips; note the insect appearance and approximate number before choosing any control method.")
    answer = "Here is a safe first-check list based on your description:\n\n" + "\n".join(f"• {item}" for item in tips)
    answer += "\n\nThis is general guidance, not an AI diagnosis. Do not apply a pesticide or treatment based only on this response. Consult a local agronomist or agricultural extension officer for confirmation."
    return {"answer": answer, "type": "rule_based_guidance"}
