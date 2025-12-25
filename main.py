import os
import uuid
from datetime import datetime
from typing import List
from fastapi import FastAPI, UploadFile, File, HTTPException, Query, Depends
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine, Column, String, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, Session
import img2pdf

# Настройки
UPLOAD_DIR = "uploads"
PDF_DIR = "pdfs"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(PDF_DIR, exist_ok=True)

# База данных SQLite
SQLALCHEMY_DATABASE_URL = "sqlite:///./files.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# Модель файла в БД
class FileRecord(Base):
    __tablename__ = "files"
    id = Column(String, primary_key=True, index=True)
    original_name = Column(String)
    pdf_name = Column(String)
    session_id = Column(String)
    uploaded_at = Column(DateTime)


Base.metadata.create_all(bind=engine)


# Pydantic модель для ответа
class FileInfo(BaseModel):
    id: str
    original_name: str
    pdf_name: str
    session_id: str
    uploaded_at: datetime

    model_config = ConfigDict(from_attributes=True)


app = FastAPI()

# Добавляем CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Вспомогательные функции
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def convert_to_pdf(image_path: str, pdf_path: str):
    """Конвертация изображения в PDF"""
    with open(pdf_path, "wb") as f:
        f.write(img2pdf.convert(image_path))


# 1. Загрузка файла и отложенная конвертация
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

    # Сохраняем оригинальный файл
    file_id = str(uuid.uuid4())
    original_path = os.path.join(UPLOAD_DIR, f"{file_id}{file_ext}")
    with open(original_path, "wb") as f:
        f.write(await file.read())

    # Генерируем имя PDF
    pdf_filename = f"{file_id}.pdf"
    pdf_path = os.path.join(PDF_DIR, pdf_filename)

    # Конвертируем в PDF
    try:
        convert_to_pdf(original_path, pdf_path)
    except Exception as e:
        # Если конвертация не удалась, удаляем файл
        if os.path.exists(original_path):
            os.remove(original_path)
        raise HTTPException(500, f"Ошибка конвертации: {str(e)}")

    # Записываем в БД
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


# 2. Получить список файлов для сессии
@app.get("/files/", response_model=List[FileInfo])
async def list_files(session_id: str = Query(...), db: Session = Depends(get_db)):
    files = db.query(FileRecord).filter(FileRecord.session_id == session_id).all()
    return files


# 3. Скачать оригинальный файл
@app.get("/download/original/{file_id}")
async def download_original(file_id: str, db: Session = Depends(get_db)):
    record = db.query(FileRecord).filter(FileRecord.id == file_id).first()
    if not record:
        raise HTTPException(404, "Файл не найден")

    # Ищем файл по расширению
    for ext in ['.png', '.bmp', '.jpg', '.jpeg', '.eps']:
        path = os.path.join(UPLOAD_DIR, f"{file_id}{ext}")
        if os.path.exists(path):
            return FileResponse(path, filename=record.original_name)
    raise HTTPException(404, "Оригинальный файл не найден")


# 4. Скачать PDF
@app.get("/download/pdf/{file_id}")
async def download_pdf(file_id: str, db: Session = Depends(get_db)):
    record = db.query(FileRecord).filter(FileRecord.id == file_id).first()
    if not record:
        raise HTTPException(404, "Файл не найден")

    pdf_path = os.path.join(PDF_DIR, record.pdf_name)
    if not os.path.exists(pdf_path):
        raise HTTPException(404, "PDF не найден")

    return FileResponse(pdf_path, filename=record.pdf_name)


# Корневой эндпоинт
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


# Запуск через python main.py
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)