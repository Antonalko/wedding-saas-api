from pydantic import BaseModel
from typing import Optional
from datetime import datetime

# --- СХЕМЫ ПОЛЬЗОВАТЕЛЯ ---
class UserCreate(BaseModel):
    email: str
    password: str

class UserResponse(BaseModel):
    id: int
    email: str
    
    class Config:
        from_attributes = True

# --- СХЕМЫ СВАДЬБЫ ---
class WeddingCreate(BaseModel):
    user_id: int
    couple_names: str
    event_date: Optional[datetime] = None
    location_address: Optional[str] = None
    welcome_text: Optional[str] = None

class WeddingResponse(WeddingCreate):
    id: int

    class Config:
        from_attributes = True

# --- СХЕМЫ ГОСТЯ ---
class GuestCreate(BaseModel):
    wedding_id: int
    name: str

class GuestResponse(GuestCreate):
    id: int
    token: str
    rsvp_status: str

    class Config:
        from_attributes = True

# --- СХЕМА ДЛЯ RSVP (Ответ гостя) ---
class RSVPUpdate(BaseModel):
    status: str  # Ожидаем "attending" или "declined"
    dietary_notes: Optional[str] = None
    needs_transfer: bool = False

# --- СХЕМЫ ПОДАРКА (Вишлист) ---
class GiftCreate(BaseModel):
    wedding_id: int
    title: str
    target_amount: Optional[float] = None
    image_url: Optional[str] = None
    affiliate_url: Optional[str] = None

class GiftResponse(GiftCreate):
    id: int
    current_amount: float # Сколько уже собрали
    
    class Config:
        from_attributes = True

# --- СХЕМЫ ТРАНЗАКЦИЙ (Оплата и Чаевые) ---
class TransactionCreate(BaseModel):
    guest_token: str
    gift_id: int
    gift_amount: float  # Сколько перевели паре
    tip_amount: float   # Сколько чаевых оставили сервису