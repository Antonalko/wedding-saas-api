import os
from pathlib import Path
from typing import Optional
import secrets
import shutil

from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import SessionLocal, engine

load_dotenv()

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")

models.Base.metadata.create_all(bind=engine)
app = FastAPI(title="Wedding SaaS API")

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL, "http://localhost:5173", "http://127.0.0.1:5173"],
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


# --- Дополнительные Pydantic-схемы ---

class WeddingUpdate(BaseModel):
    couple_names: str
    event_date: str
    location_address: str
    welcome_text: str
    sbp_phone: Optional[str] = None
    sbp_bank: Optional[str] = None
    cover_image_url: Optional[str] = None
    schedule_json: Optional[str] = None
    dress_code_text: Optional[str] = None
    dress_code_colors: Optional[str] = None


class GuestTableAssign(BaseModel):
    table_id: Optional[int] = None


class RSVPUpdate(BaseModel):
    rsvp_status: str
    needs_transfer: bool = False
    dietary_notes: Optional[str] = None


class ContributionCreate(BaseModel):
    gift_id: int
    gift_amount: float
    tip_amount: float = 0.0
    message: Optional[str] = None


class PublicContributionCreate(BaseModel):
    gift_id: int
    sender_name: str
    gift_amount: float
    tip_amount: float = 0.0
    message: Optional[str] = None


def get_owned_wedding(wedding_id: int, user_id: int, db: Session) -> models.Wedding:
    wedding = db.query(models.Wedding).filter(
        models.Wedding.id == wedding_id,
        models.Wedding.user_id == user_id
    ).first()
    if not wedding:
        raise HTTPException(status_code=403, detail="Нет доступа к этой свадьбе")
    return wedding


# --- Загрузка изображений ---

@app.post("/upload/")
async def upload_image(file: UploadFile = File(...)):
    ext = Path(file.filename).suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        raise HTTPException(status_code=400, detail="Поддерживаются только JPG, PNG, WEBP или GIF")

    filename = f"{secrets.token_hex(12)}{ext}"
    file_path = UPLOAD_DIR / filename

    with file_path.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    return {"url": f"{BACKEND_URL}/uploads/{filename}"}


# --- Авторизация и пользователи ---

@app.post("/users/", response_model=schemas.UserResponse)
def create_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    hashed_pw = auth.get_password_hash(user.password)
    db_user = models.User(email=user.email, hashed_password=hashed_pw)
    db.add(db_user)
    try:
        db.commit()
        db.refresh(db_user)
        return db_user
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Email уже занят")


@app.post("/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Неверный email или пароль")

    access_token = auth.create_access_token(data={"sub": user.email})
    return {"access_token": access_token, "token_type": "bearer"}


# --- Свадьбы ---

@app.get("/weddings/", response_model=list[schemas.WeddingResponse])
def get_weddings(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    return db.query(models.Wedding).filter(models.Wedding.user_id == current_user.id).all()


@app.post("/weddings/", response_model=schemas.WeddingResponse)
def create_wedding(
    wedding: schemas.WeddingCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    wedding_data = wedding.model_dump()
    wedding_data["user_id"] = current_user.id
    db_wedding = models.Wedding(**wedding_data)
    db.add(db_wedding)
    db.commit()
    db.refresh(db_wedding)
    return db_wedding


@app.get("/weddings/{wedding_id}")
def get_wedding_details(wedding_id: int, db: Session = Depends(get_db)):
    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == wedding_id).first()
    if not db_wedding:
        raise HTTPException(status_code=404, detail="Свадьба не найдена")

    db_gifts = db.query(models.Gift).filter(models.Gift.wedding_id == wedding_id).all()
    db_transactions = db.query(models.Transaction).filter(models.Transaction.wedding_id == wedding_id).all()
    db_guests = db.query(models.Guest).filter(models.Guest.wedding_id == wedding_id).all()

    guests_map = {g.id: f"{g.first_name} {g.last_name}" for g in db_guests}

    gifts_with_stats = []
    for g in db_gifts:
        gift_txs = [tx for tx in db_transactions if tx.gift_id == g.id]
        contributors = []
        for tx in gift_txs:
            name = guests_map.get(tx.guest_id) if tx.guest_id else (tx.sender_name or "Гость с витрины")
            pct = round((tx.gift_amount / g.target_amount) * 100, 1) if g.target_amount > 0 else 0
            contributors.append({
                "id": tx.id,
                "sender_name": name,
                "amount": tx.gift_amount,
                "percent": pct,
                "message": tx.message
            })

        gifts_with_stats.append({
            "id": g.id,
            "wedding_id": g.wedding_id,
            "title": g.title,
            "target_amount": g.target_amount,
            "current_amount": g.current_amount or 0.0,
            "image_url": g.image_url,
            "contributors": contributors
        })

    total_tips = sum((tx.tip_amount or 0.0) for tx in db_transactions)

    return {
        "wedding": db_wedding,
        "gifts": gifts_with_stats,
        "total_tips": total_tips
    }


@app.put("/weddings/{wedding_id}", response_model=schemas.WeddingResponse)
def update_wedding(
    wedding_id: int,
    wedding_data: WeddingUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_wedding = get_owned_wedding(wedding_id, current_user.id, db)

    for key, value in wedding_data.model_dump().items():
        setattr(db_wedding, key, value)

    db.commit()
    db.refresh(db_wedding)
    return db_wedding


# --- Гости ---

@app.get("/weddings/{wedding_id}/guests", response_model=list[schemas.GuestResponse])
def get_wedding_guests(
    wedding_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(wedding_id, current_user.id, db)
    return db.query(models.Guest).filter(models.Guest.wedding_id == wedding_id).all()


@app.post("/guests/", response_model=schemas.GuestResponse)
def create_guest(
    guest: schemas.GuestCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(guest.wedding_id, current_user.id, db)
    unique_token = secrets.token_urlsafe(8)
    db_guest = models.Guest(
        wedding_id=guest.wedding_id,
        first_name=guest.first_name,
        last_name=guest.last_name,
        phone=guest.phone,
        email=guest.email,
        tg_nickname=guest.tg_nickname,
        max_nickname=guest.max_nickname,
        private_note=guest.private_note,
        token=unique_token
    )
    db.add(db_guest)
    db.commit()
    db.refresh(db_guest)
    return db_guest


@app.put("/guests/{guest_id}", response_model=schemas.GuestResponse)
def update_guest(
    guest_id: int,
    guest_data: schemas.GuestUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_guest = db.query(models.Guest).filter(models.Guest.id == guest_id).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    get_owned_wedding(db_guest.wedding_id, current_user.id, db)

    for key, value in guest_data.model_dump().items():
        setattr(db_guest, key, value)

    db.commit()
    db.refresh(db_guest)
    return db_guest


@app.delete("/guests/{guest_id}")
def delete_guest(
    guest_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_guest = db.query(models.Guest).filter(models.Guest.id == guest_id).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    get_owned_wedding(db_guest.wedding_id, current_user.id, db)

    db.delete(db_guest)
    db.commit()
    return {"message": "Гость удалён"}


# --- Рассадка по столам ---

@app.get("/weddings/{wedding_id}/tables", response_model=list[schemas.SeatingTableResponse])
def get_wedding_tables(
    wedding_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(wedding_id, current_user.id, db)
    return db.query(models.SeatingTable).filter(models.SeatingTable.wedding_id == wedding_id).all()


@app.post("/tables/", response_model=schemas.SeatingTableResponse)
def create_table(
    table: schemas.SeatingTableCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(table.wedding_id, current_user.id, db)
    db_table = models.SeatingTable(**table.model_dump())
    db.add(db_table)
    db.commit()
    db.refresh(db_table)
    return db_table


@app.delete("/tables/{table_id}")
def delete_table(
    table_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_table = db.query(models.SeatingTable).filter(models.SeatingTable.id == table_id).first()
    if not db_table:
        raise HTTPException(status_code=404, detail="Стол не найден")

    get_owned_wedding(db_table.wedding_id, current_user.id, db)

    db.query(models.Guest).filter(models.Guest.table_id == table_id).update({"table_id": None})
    db.delete(db_table)
    db.commit()
    return {"message": "Стол удалён"}

class SeatingTableUpdate(BaseModel):
    name: str
    capacity: int


@app.put("/tables/{table_id}", response_model=schemas.SeatingTableResponse)
def update_table(
    table_id: int,
    table_data: SeatingTableUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_table = db.query(models.SeatingTable).filter(models.SeatingTable.id == table_id).first()
    if not db_table:
        raise HTTPException(status_code=404, detail="Стол не найден")

    get_owned_wedding(db_table.wedding_id, current_user.id, db)

    seated_count = db.query(models.Guest).filter(models.Guest.table_id == table_id).count()
    if table_data.capacity < seated_count:
        raise HTTPException(
            status_code=400,
            detail=f"За столом уже сидят {seated_count} чел. Нельзя указать вместимость меньше этого числа"
        )

    db_table.name = table_data.name
    db_table.capacity = table_data.capacity
    db.commit()
    db.refresh(db_table)
    return db_table


# --- Панель суперадмина ---

@app.get("/admin/stats")
def get_admin_stats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.id != 1:
        raise HTTPException(status_code=403, detail="Доступ только для администратора платформы")

    users = db.query(models.User).all()
    weddings = db.query(models.Wedding).all()
    guests = db.query(models.Guest).all()
    transactions = db.query(models.Transaction).all()

    users_map = {u.id: u.email for u in users}

    weddings_list = []
    for w in weddings:
        w_guests = [g for g in guests if g.wedding_id == w.id]
        w_txs = [tx for tx in transactions if tx.wedding_id == w.id]
        weddings_list.append({
            "id": w.id,
            "couple_names": w.couple_names,
            "event_date": w.event_date,
            "owner_email": users_map.get(w.user_id, "Неизвестно"),
            "guests_count": len(w_guests),
            "attending_count": len([g for g in w_guests if g.rsvp_status == "attending"]),
            "gifts_collected": sum((tx.gift_amount or 0.0) for tx in w_txs),
            "tips_collected": sum((tx.tip_amount or 0.0) for tx in w_txs),
        })

    return {
        "total_users": len(users),
        "total_weddings": len(weddings),
        "total_guests": len(guests),
        "total_gifts_volume": sum((tx.gift_amount or 0.0) for tx in transactions),
        "total_tips": sum((tx.tip_amount or 0.0) for tx in transactions),
        "weddings": weddings_list
    }

@app.patch("/guests/{guest_id}/table")
def assign_guest_table(
    guest_id: int,
    data: GuestTableAssign,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_guest = db.query(models.Guest).filter(models.Guest.id == guest_id).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    get_owned_wedding(db_guest.wedding_id, current_user.id, db)

    if data.table_id is not None:
        db_table = db.query(models.SeatingTable).filter(
            models.SeatingTable.id == data.table_id,
            models.SeatingTable.wedding_id == db_guest.wedding_id
        ).first()
        if not db_table:
            raise HTTPException(status_code=404, detail="Стол не найден")

        seated_count = db.query(models.Guest).filter(
            models.Guest.table_id == data.table_id,
            models.Guest.id != guest_id
        ).count()
        if seated_count >= db_table.capacity:
            raise HTTPException(status_code=400, detail=f"За столом «{db_table.name}» больше нет свободных мест")

    db_guest.table_id = data.table_id
    db.commit()
    db.refresh(db_guest)
    return {"id": db_guest.id, "table_id": db_guest.table_id}


# --- Вишлист и подарки ---

@app.post("/gifts/", response_model=schemas.GiftResponse)
def create_gift(
    gift: schemas.GiftCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(gift.wedding_id, current_user.id, db)
    db_gift = models.Gift(**gift.model_dump())
    db.add(db_gift)
    db.commit()
    db.refresh(db_gift)
    return db_gift


@app.delete("/gifts/{gift_id}")
def delete_gift(
    gift_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_gift = db.query(models.Gift).filter(models.Gift.id == gift_id).first()
    if not db_gift:
        raise HTTPException(status_code=404, detail="Подарок не найден")

    get_owned_wedding(db_gift.wedding_id, current_user.id, db)

    db.delete(db_gift)
    db.commit()
    return {"message": "Подарок удалён"}


# --- Публичные эндпоинты (Витрина и Персональное приглашение) ---

@app.post("/weddings/{wedding_id}/contribute")
def contribute_public(wedding_id: int, data: PublicContributionCreate, db: Session = Depends(get_db)):
    db_gift = db.query(models.Gift).filter(
        models.Gift.id == data.gift_id,
        models.Gift.wedding_id == wedding_id
    ).first()
    if not db_gift:
        raise HTTPException(status_code=404, detail="Подарок не найден")

    current = db_gift.current_amount or 0.0
    remaining = db_gift.target_amount - current

    if remaining <= 0:
        raise HTTPException(status_code=400, detail="Сбор на этот подарок уже полностью закрыт")
    if data.gift_amount <= 0:
        raise HTTPException(status_code=400, detail="Сумма должна быть больше нуля")
    if data.gift_amount > remaining:
        raise HTTPException(status_code=400, detail=f"Осталось собрать всего {remaining} ₽")

    sender = data.sender_name.strip() or "Анонимный гость"

    new_tx = models.Transaction(
        wedding_id=wedding_id,
        gift_id=db_gift.id,
        guest_id=None,
        sender_name=sender,
        gift_amount=data.gift_amount,
        tip_amount=data.tip_amount,
        message=data.message,
        status=models.TransactionStatus.SUCCESS
    )
    db.add(new_tx)

    db_gift.current_amount = current + data.gift_amount
    db.commit()
    db.refresh(db_gift)
    return {"id": db_gift.id, "current_amount": db_gift.current_amount}


@app.get("/invitation/{token}")
def get_invitation(token: str, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Ссылка недействительна")

    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == db_guest.wedding_id).first()
    wedding_gifts = db.query(models.Gift).filter(models.Gift.wedding_id == db_wedding.id).all()
    gifts_map = {g.id: g.title for g in wedding_gifts}

    guest_txs = db.query(models.Transaction).filter(models.Transaction.guest_id == db_guest.id).all()
    my_contributions = [
        {
            "id": tx.id,
            "gift_title": gifts_map.get(tx.gift_id, "Подарок из вишлиста"),
            "gift_amount": tx.gift_amount,
            "tip_amount": tx.tip_amount,
            "message": tx.message
        }
        for tx in guest_txs
    ]

    table_info = None
    if db_guest.table_id:
        db_table = db.query(models.SeatingTable).filter(models.SeatingTable.id == db_guest.table_id).first()
        if db_table:
            neighbors = db.query(models.Guest).filter(
                models.Guest.table_id == db_table.id,
                models.Guest.id != db_guest.id,
                models.Guest.rsvp_status != "declined"
            ).all()
            table_info = {
                "name": db_table.name,
                "neighbors": [f"{n.first_name} {n.last_name}" for n in neighbors]
            }

    return {
        "guest_name": f"{db_guest.first_name} {db_guest.last_name}",
        "rsvp_status": db_guest.rsvp_status,
        "needs_transfer": db_guest.needs_transfer,
        "dietary_notes": db_guest.dietary_notes,
        "table_info": table_info,
        "couple_names": db_wedding.couple_names,
        "event_date": db_wedding.event_date,
        "location_address": db_wedding.location_address,
        "welcome_text": db_wedding.welcome_text,
        "cover_image_url": db_wedding.cover_image_url,
        "schedule_json": db_wedding.schedule_json,
        "dress_code_text": db_wedding.dress_code_text,
        "dress_code_colors": db_wedding.dress_code_colors,
        "sbp_phone": db_wedding.sbp_phone,
        "sbp_bank": db_wedding.sbp_bank,
        "my_contributions": my_contributions,
        "gifts": [
            {
                "id": g.id,
                "title": g.title,
                "target_amount": g.target_amount,
                "current_amount": g.current_amount or 0.0,
                "image_url": g.image_url
            } for g in wedding_gifts
        ]
    }


@app.put("/invitation/{token}/rsvp")
def update_rsvp(token: str, rsvp: RSVPUpdate, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    db_guest.rsvp_status = rsvp.rsvp_status
    db_guest.needs_transfer = rsvp.needs_transfer if rsvp.rsvp_status == "attending" else False
    db_guest.dietary_notes = rsvp.dietary_notes if rsvp.rsvp_status == "attending" else None

    db.commit()
    db.refresh(db_guest)
    return {
        "message": "Ответ сохранён",
        "rsvp_status": db_guest.rsvp_status,
        "needs_transfer": db_guest.needs_transfer,
        "dietary_notes": db_guest.dietary_notes
    }


@app.post("/invitation/{token}/contribute")
def contribute_to_gift(token: str, data: ContributionCreate, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    db_gift = db.query(models.Gift).filter(
        models.Gift.id == data.gift_id,
        models.Gift.wedding_id == db_guest.wedding_id
    ).first()
    if not db_gift:
        raise HTTPException(status_code=404, detail="Подарок не найден")

    current = db_gift.current_amount or 0.0
    remaining = db_gift.target_amount - current

    if remaining <= 0:
        raise HTTPException(status_code=400, detail="Сбор на этот подарок уже полностью закрыт")
    if data.gift_amount <= 0:
        raise HTTPException(status_code=400, detail="Сумма должна быть больше нуля")
    if data.gift_amount > remaining:
        raise HTTPException(status_code=400, detail=f"Осталось собрать всего {remaining} ₽")

    new_tx = models.Transaction(
        wedding_id=db_guest.wedding_id,
        gift_id=db_gift.id,
        guest_id=db_guest.id,
        sender_name=f"{db_guest.first_name} {db_guest.last_name}",
        gift_amount=data.gift_amount,
        tip_amount=data.tip_amount,
        message=data.message,
        status=models.TransactionStatus.SUCCESS
    )
    db.add(new_tx)

    db_gift.current_amount = current + data.gift_amount
    db.commit()
    db.refresh(db_gift)
    db.refresh(new_tx)

    return {
        "id": db_gift.id,
        "current_amount": db_gift.current_amount,
        "contribution": {
            "id": new_tx.id,
            "gift_title": db_gift.title,
            "gift_amount": new_tx.gift_amount,
            "tip_amount": new_tx.tip_amount,
            "message": new_tx.message
        }
    }