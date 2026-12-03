import os, json, base64, hashlib, hmac, secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker, Session, relationship
from jose import jwt, JWTError
from openai import OpenAI

APP_DIR = Path(__file__).parent
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mediscan.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

SECRET_KEY = os.getenv("SECRET_KEY", "local-dev-only-change-me")
ALGORITHM = "HS256"
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-6.2-astra")
MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "15")) * 1024 * 1024
ALLOWED = {"application/pdf", "image/png", "image/jpeg"}

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    reports = relationship("Report", back_populates="owner", cascade="all, delete-orphan")

class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    analysis = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    owner = relationship("User", back_populates="reports")

Base.metadata.create_all(engine)

app = FastAPI(title="MediScan AI", version="1.0.0")
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def password_hash(password: str, salt: bytes | None = None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + "$" + digest.hex()

def password_ok(password, stored):
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        return hmac.compare_digest(password_hash(password, bytes.fromhex(salt_hex)), stored)
    except Exception:
        return False

def make_token(user_id: int):
    return jwt.encode({"sub": str(user_id), "exp": datetime.now(timezone.utc)+timedelta(hours=12)},
                      SECRET_KEY, algorithm=ALGORITHM)

def get_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please sign in.")
    try:
        payload = jwt.decode(authorization[7:], SECRET_KEY, algorithms=[ALGORITHM])
        uid = int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        raise HTTPException(401, "Session expired. Please sign in again.")
    user = db.query(User).filter(User.id == uid).first()
    if not user: raise HTTPException(401, "Account not found.")
    return user

class AuthIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class ChatIn(BaseModel):
    question: str = Field(min_length=2, max_length=1500)

SYSTEM = """You are MediScan AI, an educational assistant that explains medical reports.
You are not a doctor. Do not diagnose, prescribe, or recommend medication changes.
Never invent values, units, dates or reference ranges. Use the lab's printed ranges only.
Mark values unclear if unreadable or if the report does not provide enough context.
An out-of-range value is not itself a diagnosis. Explain uncertainty and context.
Return valid JSON with keys: report_type, report_date, summary, markers, key_observations,
questions_for_clinician, limitations, disclaimer.
markers is an array of objects with test_name, result, unit, reference_range, status
(low/high/within_range/unclear), explanation.
End disclaimer: Educational information only, not diagnosis or treatment. Consult a
qualified healthcare professional. For severe symptoms such as chest pain, severe
breathing difficulty, stroke symptoms, uncontrolled bleeding or unresponsiveness,
seek emergency care immediately."""

def ai_analyze(filename, mime, raw):
    key = os.getenv("OPENAI_API_KEY")
    if not key: raise RuntimeError("The website owner has not configured OPENAI_API_KEY.")
    client = OpenAI(api_key=key)
    b64 = base64.b64encode(raw).decode()
    uri = f"data:{mime};base64,{b64}"
    parts = [{"type":"input_text","text":"Analyze this medical report. Return only the JSON object requested in the system instructions. Do not guess unreadable values."}]
    if mime == "application/pdf":
        parts.append({"type":"input_file","filename":filename,"file_data":uri,"detail":"high"})
    else:
        parts.append({"type":"input_image","image_url":uri,"detail":"high"})
    response = client.responses.create(
        model=OPENAI_MODEL, instructions=SYSTEM,
        input=[{"role":"user","content":parts}],
        text={"format":{"type":"json_object"}},
        max_output_tokens=3500
    )
    return json.loads(response.output_text)

@app.get("/")
def home():
    return FileResponse(APP_DIR / "static" / "index.html")

@app.get("/api/health")
def health():
    return {"status":"ok", "service":"MediScan AI"}

@app.post("/api/auth/register")
def register(data: AuthIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists.")
    user = User(name=(data.name or "").strip(), email=email, password_hash=password_hash(data.password))
    if not user.name: raise HTTPException(422, "Name is required.")
    db.add(user); db.commit(); db.refresh(user)
    return {"token":make_token(user.id), "name":user.name}

@app.post("/api/auth/login")
def login(data: AuthIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.lower()).first()
    if not user or not password_ok(data.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect.")
    return {"token":make_token(user.id), "name":user.name}

@app.get("/api/auth/me")
def me(user: User = Depends(get_user)):
    return {"name":user.name, "email":user.email}

@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), user: User = Depends(get_user), db: Session = Depends(get_db)):
    mime = file.content_type or ""
    if mime not in ALLOWED: raise HTTPException(415, "Upload a PDF, PNG or JPG image.")
    raw = await file.read()
    if not raw: raise HTTPException(400, "The uploaded file is empty.")
    if len(raw) > MAX_BYTES: raise HTTPException(413, f"Maximum upload size is {MAX_BYTES//(1024*1024)} MB.")
    try:
        result = ai_analyze(Path(file.filename or "report").name, mime, raw)
    except Exception as e:
        raise HTTPException(502, f"AI analysis failed: {str(e)}")
    record = Report(user_id=user.id, filename=Path(file.filename or "report").name,
                    analysis=json.dumps(result))
    db.add(record); db.commit(); db.refresh(record)
    return {"id":record.id, "filename":record.filename, "created_at":record.created_at.isoformat(), "analysis":result}

@app.get("/api/reports")
def reports(user: User = Depends(get_user), db: Session = Depends(get_db)):
    rows = db.query(Report).filter(Report.user_id==user.id).order_by(Report.created_at.desc()).all()
    return [{"id":r.id,"filename":r.filename,"created_at":r.created_at.isoformat(),
             "report_type":json.loads(r.analysis).get("report_type","Medical report")} for r in rows]

@app.get("/api/reports/{rid}")
def get_report(rid: int, user: User = Depends(get_user), db: Session = Depends(get_db)):
    row = db.query(Report).filter(Report.id==rid, Report.user_id==user.id).first()
    if not row: raise HTTPException(404, "Report not found.")
    return {"id":row.id,"filename":row.filename,"created_at":row.created_at.isoformat(),"analysis":json.loads(row.analysis)}

@app.delete("/api/reports/{rid}")
def delete_report(rid: int, user: User = Depends(get_user), db: Session = Depends(get_db)):
    row = db.query(Report).filter(Report.id==rid, Report.user_id==user.id).first()
    if not row: raise HTTPException(404, "Report not found.")
    db.delete(row); db.commit()
    return {"deleted":True}

@app.post("/api/reports/{rid}/chat")
def chat(rid: int, data: ChatIn, user: User = Depends(get_user), db: Session = Depends(get_db)):
    row = db.query(Report).filter(Report.id==rid, Report.user_id==user.id).first()
    if not row: raise HTTPException(404, "Report not found.")
    if not os.getenv("OPENAI_API_KEY"): raise HTTPException(503, "AI service is not configured.")
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    prompt = "Report analysis JSON:\\n"+row.analysis+"\\n\\nQuestion: "+data.question
    try:
        response = client.responses.create(model=OPENAI_MODEL, instructions=SYSTEM+
          "\\nAnswer only using the provided analysis. State when information is missing.",
          input=prompt, max_output_tokens=1200)
        return {"answer":response.output_text}
    except Exception as e:
        raise HTTPException(502, f"Chat failed: {str(e)}")
