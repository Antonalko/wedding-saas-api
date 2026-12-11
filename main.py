import os
from pathlib import Path
from typing import Optional
import secrets

from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import auth
import models
import schemas
from database import SessionLocal, engine
from image_utils import save_compressed_image
from og_utils import build_absolute_url, render_og_html

load_dotenv()

models.Base.metadata.create_all(bind=engine)
app = FastAPI(title="Wedding SaaS API")

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads"))
UPLOAD_DIR.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

allowed_origins_env = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173"
)
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in allowed_origins_env.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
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
    gallery_json: Optional[str] = None
    photographer_url: Optional[str] = None
    design_json: Optional[str] = None
    region: Optional[str] = None


class GuestTableAssign(BaseModel):
    table_id: Optional[int] = None


class RSVPUpdate(BaseModel):
    rsvp_status: str
    needs_transfer: bool = False
    dietary_notes: Optional[str] = None
    plus_one: bool = False
    plus_one_name: Optional[str] = None
    children_count: int = 0
    drinks_json: Optional[str] = None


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

class WishCreate(BaseModel):
    message: str

class SongCreate(BaseModel):
    track_title: str
    artist: Optional[str] = None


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
def upload_image(file: UploadFile = File(...)):
    relative_url = save_compressed_image(file, upload_dir=str(UPLOAD_DIR))
    return {"url": relative_url}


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
            pct = round((tx.gift_amount / g.target_amount) * 100, 1) if (not g.is_unlimited and g.target_amount > 0) else 0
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
            "is_unlimited": bool(g.is_unlimited),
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

    table_guests = db.query(models.Guest).filter(models.Guest.table_id == table_id).all()
    seated_count = sum(1 + (1 if g.plus_one else 0) + (g.children_count or 0) for g in table_guests)
    if table_data.capacity < seated_count:
        raise HTTPException(
            status_code=400,
            detail=f"За столом уже занято {seated_count} мест. Нельзя указать вместимость меньше этого числа"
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
    regions_map = {}

    for w in weddings:
        w_guests = [g for g in guests if g.wedding_id == w.id]
        w_txs = [tx for tx in transactions if tx.wedding_id == w.id]
        reg_name = (w.region or "").strip() or "Не указан"

        attending_seats = sum(
            1 + (1 if g.plus_one else 0) + (g.children_count or 0)
            for g in w_guests
            if g.rsvp_status == "attending"
        )
        gifts_sum = sum((tx.gift_amount or 0.0) for tx in w_txs)

        if reg_name not in regions_map:
            regions_map[reg_name] = {
                "region": reg_name,
                "weddings_count": 0,
                "guests_count": 0,
                "attending_seats": 0,
                "gifts_collected": 0.0,
            }
        regions_map[reg_name]["weddings_count"] += 1
        regions_map[reg_name]["guests_count"] += len(w_guests)
        regions_map[reg_name]["attending_seats"] += attending_seats
        regions_map[reg_name]["gifts_collected"] += gifts_sum

        weddings_list.append({
            "id": w.id,
            "couple_names": w.couple_names,
            "event_date": w.event_date,
            "region": reg_name,
            "owner_email": users_map.get(w.user_id, "Неизвестно"),
            "guests_count": len(w_guests),
            "attending_count": len([g for g in w_guests if g.rsvp_status == "attending"]),
            "gifts_collected": gifts_sum,
            "tips_collected": sum((tx.tip_amount or 0.0) for tx in w_txs),
        })

    regions_stats = sorted(
        regions_map.values(),
        key=lambda item: item["weddings_count"],
        reverse=True
    )

    return {
        "total_users": len(users),
        "total_weddings": len(weddings),
        "total_guests": len(guests),
        "total_gifts_volume": sum((tx.gift_amount or 0.0) for tx in transactions),
        "total_tips": sum((tx.tip_amount or 0.0) for tx in transactions),
        "regions_stats": regions_stats,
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

        other_guests = db.query(models.Guest).filter(
            models.Guest.table_id == data.table_id,
            models.Guest.id != guest_id
        ).all()
        seated_count = sum(1 + (1 if g.plus_one else 0) + (g.children_count or 0) for g in other_guests)
        guest_seats = 1 + (1 if db_guest.plus_one else 0) + (db_guest.children_count or 0)
        if seated_count + guest_seats > db_table.capacity:
            raise HTTPException(status_code=400, detail=f"За столом «{db_table.name}» недостаточно свободных мест")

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
    if data.gift_amount <= 0:
        raise HTTPException(status_code=400, detail="Сумма должна быть больше нуля")

    if not db_gift.is_unlimited:
        remaining = db_gift.target_amount - current
        if remaining <= 0:
            raise HTTPException(status_code=400, detail="Сбор на этот подарок уже полностью закрыт")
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

def get_agency_branding(db_wedding, db: Session):
    owner = db.query(models.User).filter(models.User.id == db_wedding.user_id).first()
    if owner and owner.is_agency and (owner.agency_name or owner.agency_logo_url):
        return {
            "name": owner.agency_name,
            "logo_url": owner.agency_logo_url,
            "website": owner.agency_website,
        }
    return None

@app.get("/invitation/{token}")
def get_invitation(token: str, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Ссылка недействительна")

    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == db_guest.wedding_id).first()
    wedding_gifts = db.query(models.Gift).filter(models.Gift.wedding_id == db_wedding.id).all()
    wedding_wishes = db.query(models.Wish).filter(models.Wish.wedding_id == db_wedding.id).order_by(models.Wish.id.desc()).all()
    wedding_songs = db.query(models.SongRequest).filter(models.SongRequest.wedding_id == db_wedding.id).order_by(models.SongRequest.id.desc()).all()
    guest_photos_count = db.query(models.GuestPhoto).filter(models.GuestPhoto.wedding_id == db_wedding.id).count()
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
        "wedding_id": db_wedding.id,
        "guest_name": f"{db_guest.first_name} {db_guest.last_name}",
        "drinks_json": db_guest.drinks_json,
        "guest_photos_count": guest_photos_count,
        "rsvp_status": db_guest.rsvp_status,
        "needs_transfer": db_guest.needs_transfer,
        "dietary_notes": db_guest.dietary_notes,
        "plus_one": db_guest.plus_one,
        "plus_one_name": db_guest.plus_one_name,
        "children_count": db_guest.children_count,
        "table_info": table_info,
        "couple_names": db_wedding.couple_names,
        "event_date": db_wedding.event_date,
        "location_address": db_wedding.location_address,
        "welcome_text": db_wedding.welcome_text,
        "cover_image_url": db_wedding.cover_image_url,
        "schedule_json": db_wedding.schedule_json,
        "dress_code_text": db_wedding.dress_code_text,
        "dress_code_colors": db_wedding.dress_code_colors,
        "gallery_json": db_wedding.gallery_json,
        "photographer_url": db_wedding.photographer_url,
        "design_json": db_wedding.design_json,
        "agency_branding": get_agency_branding(db_wedding, db),
        "sbp_phone": db_wedding.sbp_phone,
        "sbp_bank": db_wedding.sbp_bank,
        "wishes": [
            {
                "id": w.id,
                "author_name": w.author_name,
                "message": w.message
            } for w in wedding_wishes
        ],
        "songs": [
            {
                "id": s.id,
                "guest_name": s.guest_name,
                "track_title": s.track_title,
                "artist": s.artist
            } for s in wedding_songs
        ],
        "my_contributions": my_contributions,
        "gifts": [
            {
                "id": g.id,
                "title": g.title,
                "target_amount": g.target_amount,
                "current_amount": g.current_amount or 0.0,
                "image_url": g.image_url,
                "is_unlimited": bool(g.is_unlimited)
            } for g in wedding_gifts
        ]
    }


@app.put("/invitation/{token}/rsvp")
def update_rsvp(token: str, rsvp: RSVPUpdate, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    is_attending = rsvp.rsvp_status == "attending"
    db_guest.rsvp_status = rsvp.rsvp_status
    db_guest.needs_transfer = rsvp.needs_transfer if is_attending else False
    db_guest.dietary_notes = rsvp.dietary_notes if is_attending else None
    db_guest.plus_one = rsvp.plus_one if is_attending else False
    db_guest.plus_one_name = (
        rsvp.plus_one_name.strip() if (is_attending and rsvp.plus_one and rsvp.plus_one_name) else None
    )
    db_guest.children_count = max(0, rsvp.children_count or 0) if is_attending else 0
    db_guest.drinks_json = rsvp.drinks_json if is_attending else None

    db.commit()
    db.refresh(db_guest)
    return {
        "message": "Ответ сохранён",
        "rsvp_status": db_guest.rsvp_status,
        "needs_transfer": db_guest.needs_transfer,
        "dietary_notes": db_guest.dietary_notes,
        "plus_one": db_guest.plus_one,
        "plus_one_name": db_guest.plus_one_name,
        "children_count": db_guest.children_count,
        "drinks_json": db_guest.drinks_json,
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
    if data.gift_amount <= 0:
        raise HTTPException(status_code=400, detail="Сумма должна быть больше нуля")

    if not db_gift.is_unlimited:
        remaining = db_gift.target_amount - current
        if remaining <= 0:
            raise HTTPException(status_code=400, detail="Сбор на этот подарок уже полностью закрыт")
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

# --- Книга пожеланий ---

@app.post("/invitation/{token}/wishes")
def create_wish(token: str, data: WishCreate, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    text = data.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Текст пожелания не может быть пустым")

    new_wish = models.Wish(
        wedding_id=db_guest.wedding_id,
        guest_id=db_guest.id,
        author_name=f"{db_guest.first_name} {db_guest.last_name}".strip(),
        message=text
    )
    db.add(new_wish)
    db.commit()
    db.refresh(new_wish)
    return {
        "id": new_wish.id,
        "author_name": new_wish.author_name,
        "message": new_wish.message
    }


@app.get("/weddings/{wedding_id}/wishes")
def get_wedding_wishes(
    wedding_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(wedding_id, current_user.id, db)
    wishes = db.query(models.Wish).filter(models.Wish.wedding_id == wedding_id).order_by(models.Wish.id.desc()).all()
    return [{"id": w.id, "author_name": w.author_name, "message": w.message} for w in wishes]


@app.delete("/wishes/{wish_id}")
def delete_wish(
    wish_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_wish = db.query(models.Wish).filter(models.Wish.id == wish_id).first()
    if not db_wish:
        raise HTTPException(status_code=404, detail="Пожелание не найдено")

    get_owned_wedding(db_wish.wedding_id, current_user.id, db)
    db.delete(db_wish)
    db.commit()
    return {"message": "Пожелание удалено"}

# --- Плейлист для диджея ---

@app.post("/invitation/{token}/songs")
def create_song_request(token: str, data: SongCreate, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")

    title = data.track_title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Укажите название песни")

    new_song = models.SongRequest(
        wedding_id=db_guest.wedding_id,
        guest_id=db_guest.id,
        guest_name=f"{db_guest.first_name} {db_guest.last_name}".strip(),
        track_title=title,
        artist=data.artist.strip() if data.artist else None
    )
    db.add(new_song)
    db.commit()
    db.refresh(new_song)
    return {
        "id": new_song.id,
        "guest_name": new_song.guest_name,
        "track_title": new_song.track_title,
        "artist": new_song.artist
    }


@app.get("/weddings/{wedding_id}/songs")
def get_wedding_songs(
    wedding_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    get_owned_wedding(wedding_id, current_user.id, db)
    songs = db.query(models.SongRequest).filter(models.SongRequest.wedding_id == wedding_id).order_by(models.SongRequest.id.desc()).all()
    return [{"id": s.id, "guest_name": s.guest_name, "track_title": s.track_title, "artist": s.artist} for s in songs]


@app.delete("/songs/{song_id}")
def delete_song_request(
    song_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_song = db.query(models.SongRequest).filter(models.SongRequest.id == song_id).first()
    if not db_song:
        raise HTTPException(status_code=404, detail="Трек не найден")

    get_owned_wedding(db_song.wedding_id, current_user.id, db)
    db.delete(db_song)
    db.commit()
    return {"message": "Трек удалён"}

# --- Публичная статистика для главной страницы и партнёры ---

DEFAULT_PARTNERS = [
    {
        "id": 1,
        "name": "Агентство «Белый Рояль»",
        "category": "Свадебное агентство",
        "city": "Москва и МО",
        "description": "Организация камерных и масштабных свадеб под ключ.",
        "website_url": "https://example.com"
    },
    {
        "id": 2,
        "name": "Усадьба «Летний Сад»",
        "category": "Ресторан и площадка",
        "city": "Санкт-Петербург и ЛО",
        "description": "Панорамный шатёр у воды и авторское банкетное меню.",
        "website_url": "https://example.com"
    },
    {
        "id": 3,
        "name": "Gourmet Catering",
        "category": "Кейтеринг",
        "city": "Екатеринбург и Свердловская обл.",
        "description": "Выездной фуршет, пирамида из бокалов и банкетное обслуживание.",
        "website_url": "https://example.com"
    },
    {
        "id": 4,
        "name": "Студия «Свет и Кадр»",
        "category": "Фото и видео",
        "city": "Казань и Татарстан",
        "description": "Кинематографичная съёмка свадебного дня и Love Story.",
        "website_url": "https://example.com"
    }
]


@app.get("/public/landing-data")
def get_public_landing_data(db: Session = Depends(get_db)):
    weddings = db.query(models.Wedding).all()
    guests = db.query(models.Guest).all()
    db_partners = db.query(models.Partner).filter(
        (models.Partner.status == "approved") | (models.Partner.status.is_(None))
    ).all()

    regions_count = {}
    for w in weddings:
        reg = (w.region or "").strip() or "Москва и МО"
        regions_count[reg] = regions_count.get(reg, 0) + 1

    regions_list = [
        {"region": reg, "count": cnt}
        for reg, cnt in sorted(regions_count.items(), key=lambda x: x[1], reverse=True)
    ]

    partners_list = [
        {
            "id": p.id,
            "name": p.name,
            "category": p.category,
            "city": p.city,
            "description": p.description,
            "website_url": p.website_url,
        }
        for p in db_partners
    ] if db_partners else DEFAULT_PARTNERS

    return {
        "total_weddings": len(weddings),
        "total_guests": len(guests),
        "regions": regions_list,
        "partners": partners_list,
    }


@app.get("/admin/partners", response_model=list[schemas.PartnerResponse])
def get_admin_partners(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.id != 1:
        raise HTTPException(status_code=403, detail="Доступ только для администратора")
    return db.query(models.Partner).all()


@app.post("/admin/partners", response_model=schemas.PartnerResponse)
def create_partner(
    partner: schemas.PartnerCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.id != 1:
        raise HTTPException(status_code=403, detail="Доступ только для администратора")
    db_partner = models.Partner(**partner.model_dump(), status="approved")
    db.add(db_partner)
    db.commit()
    db.refresh(db_partner)
    return db_partner


@app.delete("/admin/partners/{partner_id}")
def delete_partner(
    partner_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.id != 1:
        raise HTTPException(status_code=403, detail="Доступ только для администратора")
    db_partner = db.query(models.Partner).filter(models.Partner.id == partner_id).first()
    if not db_partner:
        raise HTTPException(status_code=404, detail="Партнёр не найден")
    db.delete(db_partner)
    db.commit()
    return {"message": "Партнёр удалён"}
    
    # --- Живой фотоальбом от гостей по QR-коду ---

class GuestPhotoCreate(BaseModel):
    uploader_name: Optional[str] = None
    caption: Optional[str] = None
    image_url: str


@app.get("/public/weddings/{wedding_id}/album")
def get_guest_album(wedding_id: int, db: Session = Depends(get_db)):
    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == wedding_id).first()
    if not db_wedding:
        raise HTTPException(status_code=404, detail="Свадьба не найдена")

    photos = db.query(models.GuestPhoto).filter(
        models.GuestPhoto.wedding_id == wedding_id
    ).order_by(models.GuestPhoto.id.desc()).all()

    return {
        "wedding_id": db_wedding.id,
        "couple_names": db_wedding.couple_names,
        "event_date": db_wedding.event_date,
        "design_json": db_wedding.design_json,
        "agency_branding": get_agency_branding(db_wedding, db),
        "photos": [
            {
                "id": p.id,
                "uploader_name": p.uploader_name,
                "caption": p.caption,
                "image_url": p.image_url,
            }
            for p in photos
        ],
    }


@app.post("/public/weddings/{wedding_id}/album")
def add_guest_photo(wedding_id: int, data: GuestPhotoCreate, db: Session = Depends(get_db)):
    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == wedding_id).first()
    if not db_wedding:
        raise HTTPException(status_code=404, detail="Свадьба не найдена")

    new_photo = models.GuestPhoto(
        wedding_id=wedding_id,
        uploader_name=data.uploader_name.strip() if data.uploader_name else "Гость свадьбы",
        caption=data.caption.strip() if data.caption else None,
        image_url=data.image_url,
    )
    db.add(new_photo)
    db.commit()
    db.refresh(new_photo)
    return {
        "id": new_photo.id,
        "uploader_name": new_photo.uploader_name,
        "caption": new_photo.caption,
        "image_url": new_photo.image_url,
    }


@app.delete("/guest-photos/{photo_id}")
def delete_guest_photo(
    photo_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_photo = db.query(models.GuestPhoto).filter(models.GuestPhoto.id == photo_id).first()
    if not db_photo:
        raise HTTPException(status_code=404, detail="Фото не найдено")

    get_owned_wedding(db_photo.wedding_id, current_user.id, db)
    db.delete(db_photo)
    db.commit()
    return {"message": "Фото удалено"}

# --- Заявки «Стать партнёром» и модерация ---

@app.post("/public/partners/apply", response_model=schemas.PartnerResponse)
def apply_partner(partner: schemas.PartnerCreate, db: Session = Depends(get_db)):
    if not partner.name.strip() or not partner.website_url.strip():
        raise HTTPException(status_code=400, detail="Укажите название компании и ссылку на сайт")

    url = partner.website_url.strip()
    if not url.lower().startswith(("http://", "https://")):
        url = f"https://{url}"

    db_partner = models.Partner(
        name=partner.name.strip(),
        category=partner.category.strip(),
        city=partner.city.strip() if partner.city else None,
        description=partner.description.strip() if partner.description else None,
        website_url=url,
        contact_info=partner.contact_info.strip() if partner.contact_info else None,
        status="pending",
    )
    db.add(db_partner)
    db.commit()
    db.refresh(db_partner)
    return db_partner


@app.patch("/admin/partners/{partner_id}/approve", response_model=schemas.PartnerResponse)
def approve_partner(
    partner_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    if current_user.id != 1:
        raise HTTPException(status_code=403, detail="Доступ только для администратора")

    db_partner = db.query(models.Partner).filter(models.Partner.id == partner_id).first()
    if not db_partner:
        raise HTTPException(status_code=404, detail="Заявка партнёра не найдена")

    db_partner.status = "approved"
    db.commit()
    db.refresh(db_partner)
    return db_partner


# --- Профиль пользователя и режим B2B-агентства ---

@app.get("/users/me")
def get_my_profile(current_user: models.User = Depends(auth.get_current_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "is_agency": bool(current_user.is_agency),
        "agency_name": current_user.agency_name or "",
        "agency_logo_url": current_user.agency_logo_url or "",
        "agency_website": current_user.agency_website or "",
    }


@app.put("/users/me/agency")
def update_agency_profile(
    data: schemas.AgencyProfileUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user)
):
    db_user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    website = (data.agency_website or "").strip()
    if website and not website.lower().startswith(("http://", "https://")):
        website = f"https://{website}"

    db_user.is_agency = bool(data.is_agency)
    db_user.agency_name = (data.agency_name or "").strip() or None
    db_user.agency_logo_url = (data.agency_logo_url or "").strip() or None
    db_user.agency_website = website or None

    db.commit()
    db.refresh(db_user)
    return {
        "id": db_user.id,
        "email": db_user.email,
        "is_agency": bool(db_user.is_agency),
        "agency_name": db_user.agency_name or "",
        "agency_logo_url": db_user.agency_logo_url or "",
        "agency_website": db_user.agency_website or "",
    }


# --- OpenGraph-превью для мессенджеров (Telegram, WhatsApp, VK) ---

@app.get("/og/invitation/{token}", response_class=HTMLResponse)
def og_invitation(token: str, request: Request, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Приглашение не найдено")

    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == db_guest.wedding_id).first()
    if not db_wedding:
        raise HTTPException(status_code=404, detail="Свадьба не найдена")

    base_url = str(request.base_url).rstrip("/")
    title = f"Приглашение на свадьбу: {db_wedding.couple_names}"
    description = f"{db_guest.first_name}, приглашаем вас {db_wedding.event_date}! {db_wedding.location_address}"
    image_url = build_absolute_url(base_url, db_wedding.cover_image_url)

    return HTMLResponse(
        content=render_og_html(
            title=title,
            description=description,
            page_url=f"{base_url}/invitation/{token}",
            image_url=image_url,
        )
    )


@app.get("/og/w/{wedding_id}", response_class=HTMLResponse)
def og_wedding_public(wedding_id: int, request: Request, db: Session = Depends(get_db)):
    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == wedding_id).first()
    if not db_wedding:
        raise HTTPException(status_code=404, detail="Свадьба не найдена")

    base_url = str(request.base_url).rstrip("/")
    title = f"Свадьба {db_wedding.couple_names}"
    description = f"📅 {db_wedding.event_date} • 📍 {db_wedding.location_address}"
    image_url = build_absolute_url(base_url, db_wedding.cover_image_url)

    return HTMLResponse(
        content=render_og_html(
            title=title,
            description=description,
            page_url=f"{base_url}/w/{wedding_id}",
            image_url=image_url,
        )
    )


@app.get("/og/album/{wedding_id}", response_class=HTMLResponse)
def og_guest_album(wedding_id: int, request: Request, db: Session = Depends(get_db)):
    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == wedding_id).first()
    if not db_wedding:
        raise HTTPException(status_code=404, detail="Свадьба не найдена")

    base_url = str(request.base_url).rstrip("/")
    title = f"Фотоальбом свадьбы: {db_wedding.couple_names}"
    description = f"Загружайте и смотрите живые фото со свадьбы ({db_wedding.event_date})."
    image_url = build_absolute_url(base_url, db_wedding.cover_image_url)

    return HTMLResponse(
        content=render_og_html(
            title=title,
            description=description,
            page_url=f"{base_url}/album/{wedding_id}",
            image_url=image_url,
        )
    )