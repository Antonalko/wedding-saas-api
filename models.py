from sqlalchemy import Column, Integer, String, Boolean, Float, Enum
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

class Gift(Base):
    __tablename__ = "gifts"
    id = Column(Integer, primary_key=True, index=True)
    wedding_id = Column(Integer, index=True)
    title = Column(String)
    target_amount = Column(Float)
    current_amount = Column(Float, default=0.0)
    image_url = Column(String, nullable=True)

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