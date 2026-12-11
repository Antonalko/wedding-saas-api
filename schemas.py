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
    region: Optional[str] = "Москва и МО"

class WeddingResponse(WeddingCreate):
    id: int
    user_id: int

    class Config:
        from_attributes = True

# --- СХЕМЫ ГОСТЯ ---
class GuestCreate(BaseModel):
    wedding_id: int
    first_name: str
    last_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    tg_nickname: Optional[str] = None
    max_nickname: Optional[str] = None
    private_note: Optional[str] = None
    plus_one: bool = False
    plus_one_name: Optional[str] = None
    children_count: int = 0
    drinks_json: Optional[str] = None


class GuestUpdate(BaseModel):
    first_name: str
    last_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    tg_nickname: Optional[str] = None
    max_nickname: Optional[str] = None
    table_id: Optional[int] = None
    private_note: Optional[str] = None
    plus_one: bool = False
    plus_one_name: Optional[str] = None
    children_count: int = 0


class GuestResponse(BaseModel):
    id: int
    wedding_id: int
    first_name: str
    last_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    tg_nickname: Optional[str] = None
    max_nickname: Optional[str] = None
    rsvp_status: str
    needs_transfer: bool
    dietary_notes: Optional[str] = None
    private_note: Optional[str] = None
    token: str
    table_id: Optional[int] = None
    plus_one: bool = False
    plus_one_name: Optional[str] = None
    children_count: int = 0

    class Config:
        from_attributes = True

class SeatingTableCreate(BaseModel):
    wedding_id: int
    name: str
    capacity: int = 8

class SeatingTableResponse(SeatingTableCreate):
    id: int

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
    target_amount: float = 0.0
    current_amount: float = 0.0
    image_url: Optional[str] = None
    is_unlimited: bool = False

class GiftResponse(GiftCreate):
    id: int

    class Config:
        from_attributes = True

# --- СХЕМЫ ТРАНЗАКЦИЙ (Оплата и Чаевые) ---
class TransactionCreate(BaseModel):
    guest_token: str
    gift_id: int
    gift_amount: float  # Сколько перевели паре
    tip_amount: float   # Сколько чаевых оставили сервису

# --- СХЕМЫ ПАРТНЁРОВ ---
class PartnerCreate(BaseModel):
    name: str
    category: str
    city: Optional[str] = None
    description: Optional[str] = None
    website_url: str
    contact_info: Optional[str] = None


class PartnerResponse(PartnerCreate):
    id: int
    status: Optional[str] = "approved"

    class Config:
        from_attributes = True


# --- СХЕМА ПРОФИЛЯ B2B-АГЕНТСТВА ---
class AgencyProfileUpdate(BaseModel):
    is_agency: bool = False
    agency_name: Optional[str] = None
    agency_logo_url: Optional[str] = None
    agency_website: Optional[str] = None