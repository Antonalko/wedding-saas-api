from sqlalchemy import Column, Integer, String, Float, Boolean, ForeignKey, Text, Enum
from database import Base
import enum

class TransactionStatus(str, enum.Enum):
    SUCCESS = "success"
    PENDING = "pending"
    FAILED = "failed"

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    is_agency = Column(Boolean, default=False)
    agency_name = Column(String, nullable=True)
    agency_logo_url = Column(String, nullable=True)
    agency_website = Column(String, nullable=True)

class Wedding(Base):
    __tablename__ = "weddings"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True)
    couple_names = Column(String)
    event_date = Column(String)
    location_address = Column(String)
    welcome_text = Column(String)
    sbp_phone = Column(String, nullable=True)
    sbp_bank = Column(String, nullable=True)
    cover_image_url = Column(String, nullable=True)     # Обложка свадьбы
    schedule_json = Column(String, nullable=True)       # Программа дня (JSON)
    dress_code_text = Column(String, nullable=True)     # Описание дресс-кода
    dress_code_colors = Column(String, nullable=True)   # Палитра цветов (JSON)
    gallery_json = Column(Text, nullable=True)
    photographer_url = Column(String, nullable=True)
    design_json = Column(Text, nullable=True)
    region = Column(String, nullable=True, default="Москва и МО")

class Guest(Base):
    __tablename__ = "guests"
    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, index=True)
    first_name = Column(String)
    last_name = Column(String)
    phone = Column(String, nullable=True)
    email = Column(String, nullable=True)
    tg_nickname = Column(String, nullable=True)
    max_nickname = Column(String, nullable=True)
    token = Column(String, unique=True, index=True)
    rsvp_status = Column(String, default="pending")
    dietary_notes = Column(String, nullable=True)
    needs_transfer = Column(Boolean, default=False)
    table_id = Column(Integer, index=True, nullable=True)
    private_note = Column(String, nullable=True)
    plus_one = Column(Boolean, default=False)
    plus_one_name = Column(String, nullable=True)
    children_count = Column(Integer, default=0)
    drinks_json = Column(Text, nullable=True)

class Gift(Base):
    __tablename__ = "gifts"

    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, ForeignKey("weddings.id"))
    title = Column(String)
    target_amount = Column(Float, default=0.0)
    current_amount = Column(Float, default=0.0)
    image_url = Column(String, nullable=True)
    is_unlimited = Column(Boolean, default=False)

class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, index=True)
    gift_id = Column(Integer, index=True, nullable=True)
    guest_id = Column(Integer, index=True, nullable=True)
    sender_name = Column(String, nullable=True)
    gift_amount = Column(Float)
    tip_amount = Column(Float)
    status = Column(Enum(TransactionStatus), default=TransactionStatus.SUCCESS)
    message = Column(String, nullable=True)

class SeatingTable(Base):
    __tablename__ = "seating_tables"
    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, index=True)
    name = Column(String)
    capacity = Column(Integer, default=8)

class Wish(Base):
    __tablename__ = "wishes"

    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, ForeignKey("weddings.id"))
    guest_id = Column(Integer, ForeignKey("guests.id"), nullable=True)
    author_name = Column(String, nullable=False)
    message = Column(Text, nullable=False)

class SongRequest(Base):
    __tablename__ = "song_requests"

    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, ForeignKey("weddings.id"))
    guest_id = Column(Integer, ForeignKey("guests.id"), nullable=True)
    guest_name = Column(String, nullable=False)
    track_title = Column(String, nullable=False)
    artist = Column(String, nullable=True)

class Partner(Base):
    __tablename__ = "partners"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    city = Column(String, nullable=True)
    description = Column(String, nullable=True)
    website_url = Column(String, nullable=False)
    contact_info = Column(String, nullable=True)
    status = Column(String, default="approved")
    contact_info = Column(String, nullable=True)
    status = Column(String, default="approved")

class GuestPhoto(Base):
    __tablename__ = "guest_photos"

    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, ForeignKey("weddings.id"))
    uploader_name = Column(String, nullable=True)
    caption = Column(String, nullable=True)
    image_url = Column(String, nullable=False)