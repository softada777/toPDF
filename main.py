import os
import uuid
from datetime import datetime
from typing import List
from fastapi import FastAPI, UploadFile, File, HTTPException, Query, Depends
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, String, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
import img2pdf


UPLOAD_DIR = "uploads"
PDF_DIR = "pdfs"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(PDF_DIR, exist_ok=True)


SQLALCHEMY_DATABASE_URL = "sqlite:///./files.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class FileRecord(Base):
    __tablename__ = "files"
    id = Column(String, primary_key=True, index=True)
    original_name = Column(String)
    pdf_name = Column(String)
    session_id = Column(String)
    uploaded_at = Column(DateTime)

Base.metadata.create_all(bind=engine)

class FileInfo(BaseModel):
    id: str
    original_name: str
    pdf_name: str
    session_id: str
    uploaded_at: datetime

    class Config:
        from_attributes = True

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Для разработки разрешаем все домены
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def convert_to_pdf(image_path: str, pdf_path: str):
    with open(pdf_path, "wb") as f:
        f.write(img2pdf.convert(image_path))

@app.post("/upload/")
async def upload_file(
    session_id: str = Query(..., description="ID сессии"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    allowed_extensions = {'.png', '.bmp', '.jpg', '.jpeg', '.eps'}
    file_ext = os.path.splitext(file.filename)[1].lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(400, "Неподдерживаемый формат файла")

    file_id = str(uuid.uuid4())
    original_path = os.path.join(UPLOAD_DIR, f"{file_id}{file_ext}")
    with open(original_path, "wb") as f:
        f.write(await file.read())

    pdf_filename = f"{file_id}.pdf"
    pdf_path = os.path.join(PDF_DIR, pdf_filename)

    convert_to_pdf(original_path, pdf_path)

    db_record = FileRecord(
        id=file_id,
        original_name=file.filename,
        pdf_name=pdf_filename,
        session_id=session_id,
        uploaded_at=datetime.utcnow()
    )
    db.add(db_record)
    db.commit()

    return {"id": file_id, "message": "Файл загружен и сконвертирован"}

@app.get("/files/", response_model=List[FileInfo])
async def list_files(session_id: str = Query(...), db: Session = Depends(get_db)):
    files = db.query(FileRecord).filter(FileRecord.session_id == session_id).all()
    return files

@app.get("/download/original/{file_id}")
async def download_original(file_id: str, db: Session = Depends(get_db)):
    record = db.query(FileRecord).filter(FileRecord.id == file_id).first()
    if not record:
        raise HTTPException(404, "Файл не найден")

    for ext in ['.png', '.bmp', '.jpg', '.jpeg', '.eps']:
        path = os.path.join(UPLOAD_DIR, f"{file_id}{ext}")
        if os.path.exists(path):
            return FileResponse(path, filename=record.original_name)
    raise HTTPException(404, "Оригинальный файл не найден")

@app.get("/download/pdf/{file_id}")
async def download_pdf(file_id: str, db: Session = Depends(get_db)):
    record = db.query(FileRecord).filter(FileRecord.id == file_id).first()
    if not record:
        raise HTTPException(404, "Файл не найден")

    pdf_path = os.path.join(PDF_DIR, record.pdf_name)
    if not os.path.exists(pdf_path):
        raise HTTPException(404, "PDF не найден")

    return FileResponse(pdf_path, filename=record.pdf_name)

@app.get("/")
async def root():
    return {
        "message": "Сервис конвертации изображений в PDF",
        "endpoints": {
            "upload": "POST /upload/?session_id=xxx",
            "list_files": "GET /files/?session_id=xxx",
            "download_original": "GET /download/original/{file_id}",
            "download_pdf": "GET /download/pdf/{file_id}"
        },
        "docs": "/docs"
    }