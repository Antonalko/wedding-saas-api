from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import String, Integer, Boolean, ForeignKey, DateTime, Numeric, JSON, Enum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
import enum

class Base(DeclarativeBase):
    pass

class RSVPStatus(str, enum.Enum):
    PENDING = "pending"
    ATTENDING = "attending"
    DECLINED = "declined"

class TransactionStatus(str, enum.Enum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"

class User(Base):
    """Владелец сайта (молодожены)"""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    
    # Связь со свадьбами (в B2C это будет 1 свадьба, в B2B - много)
    weddings: Mapped[List["Wedding"]] = relationship(back_populates="owner")

class Wedding(Base):
    """Настройки конкретной свадьбы"""
    __tablename__ = "weddings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    
    # Основная информация
    couple_names: Mapped[str] = mapped_column(String(100)) # "Анна и Михаил"
    event_date: Mapped[Optional[datetime]] = mapped_column(DateTime)
    location_address: Mapped[Optional[str]] = mapped_column(String(255))
    location_coords: Mapped[Optional[str]] = mapped_column(String(100)) # "56.8389,60.6057"
    welcome_text: Mapped[Optional[str]] = mapped_column(String(1000))
    
    # Расписание дня (удобно хранить в JSON, чтобы не плодить таблицы для MVP)
    # Формат: [{"time": "15:00", "title": "Сбор гостей"}, ...]
    schedule: Mapped[Optional[dict]] = mapped_column(JSON)
    
    # Дизайн
    template_id: Mapped[str] = mapped_column(String(50), default="minimal_1")
    main_photo_url: Mapped[Optional[str]] = mapped_column(String(500))
    
    # Финансы (СБП молодоженов)
    sbp_phone: Mapped[Optional[str]] = mapped_column(String(20))
    sbp_bank: Mapped[Optional[str]] = mapped_column(String(100))

    # Статусы (на будущее для Freemium)
    is_premium: Mapped[bool] = mapped_column(default=False)
    
    owner: Mapped["User"] = relationship(back_populates="weddings")
    guests: Mapped[List["Guest"]] = relationship(back_populates="wedding")
    gifts: Mapped[List["Gift"]] = relationship(back_populates="wedding")
    transactions: Mapped[List["Transaction"]] = relationship(back_populates="wedding")

class Guest(Base):
    """Список гостей и их персонализированные ссылки"""
    __tablename__ = "guests"

    id: Mapped[int] = mapped_column(primary_key=True)
    wedding_id: Mapped[int] = mapped_column(ForeignKey("weddings.id"))
    
    name: Mapped[str] = mapped_column(String(100)) # "Дядя Ваня"
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True) # Уникальный хэш для ссылки
    
    # Ответы гостя
    rsvp_status: Mapped[RSVPStatus] = mapped_column(default=RSVPStatus.PENDING)
    dietary_notes: Mapped[Optional[str]] = mapped_column(String(500)) # Аллергии, алкоголь
    needs_transfer: Mapped[bool] = mapped_column(default=False)
    
    wedding: Mapped["Wedding"] = relationship(back_populates="guests")
    transactions: Mapped[List["Transaction"]] = relationship(back_populates="guest")

class Gift(Base):
    """Подарки в вишлисте"""
    __tablename__ = "gifts"

    id: Mapped[int] = mapped_column(primary_key=True)
    wedding_id: Mapped[int] = mapped_column(ForeignKey("weddings.id"))
    
    title: Mapped[str] = mapped_column(String(200))
    image_url: Mapped[Optional[str]] = mapped_column(String(500))
    target_amount: Mapped[Optional[float]] = mapped_column(Numeric(10, 2)) # Цель (может быть null, если просто "Копилка")
    current_amount: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0) # Сколько уже собрали
    
    # На будущее для партнерских ссылок (CPA)
    affiliate_url: Mapped[Optional[str]] = mapped_column(String(1000))
    
    wedding: Mapped["Wedding"] = relationship(back_populates="gifts")

class Transaction(Base):
    """Транзакции (чаевые платформе и фиксация подарков)"""
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    wedding_id: Mapped[int] = mapped_column(ForeignKey("weddings.id"))
    guest_id: Mapped[Optional[int]] = mapped_column(ForeignKey("guests.id")) # Может быть пустым, если гость анонимный
    
    # Суммы разделены
    gift_amount: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0) # Обещанный перевод паре по СБП
    tip_amount: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0) # Реальный перевод тебе через ЮKassa
    
    status: Mapped[TransactionStatus] = mapped_column(default=TransactionStatus.PENDING)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    
    wedding: Mapped["Wedding"] = relationship(back_populates="transactions")
    guest: Mapped["Guest"] = relationship(back_populates="transactions")