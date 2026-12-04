from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import SessionLocal, engine
import models
import schemas
import secrets
from fastapi.security import OAuth2PasswordRequestForm
import auth
from fastapi.middleware.cors import CORSMiddleware

models.Base.metadata.create_all(bind=engine)
app = FastAPI(title="Wedding SaaS API")
# Список адресов, которым мы доверяем (потом добавишь сюда домен, например, "https://my-wedding-saas.ru")
origins = [
    "http://localhost:3000",      # Стандартный порт для React
    "http://localhost:5173",      # Стандартный порт для Vue (Vite)
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
    "*"                           # Звездочка временно разрешает запросы отовсюду (удобно для тестов)
]

# Добавляем настройку CORS в наше приложение
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,        # Какие домены пускаем
    allow_credentials=True,       # Разрешаем передавать куки и токены авторизации
    allow_methods=["*"],          # Разрешаем любые методы (GET, POST, PATCH, DELETE)
    allow_headers=["*"],          # Разрешаем любые заголовки
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.get("/")
def read_root():
    return {"message": "Ура! Сервер работает, а база данных создана."}

# ОБНОВЛЕННЫЙ ЭНДПОИНТ (С защитой от дубликатов)
@app.post("/users/", response_model=schemas.UserResponse)
def create_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    # Теперь пароль в базе будет зашифрован!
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
    # Проверяем, есть ли такой email
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    # Проверяем, совпадает ли пароль
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Неверный email или пароль")
    
    # Выдаем браслет (токен)
    access_token = auth.create_access_token(data={"sub": user.email})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/weddings/", response_model=schemas.WeddingResponse)
def create_wedding(
    wedding: schemas.WeddingCreate, 
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user) # ВАЖНО: Вызов охранника!
):
    wedding_data = wedding.model_dump()
    # Игнорируем то, что прислал пользователь, и жестко ставим ID того, кто залогинен
    wedding_data["user_id"] = current_user.id 
    
    db_wedding = models.Wedding(**wedding_data)
    db.add(db_wedding)
    db.commit()
    db.refresh(db_wedding)
    return db_wedding

# Эндпоинт 3: Создать гостя и сгенерировать токен
@app.post("/guests/", response_model=schemas.GuestResponse)
def create_guest(guest: schemas.GuestCreate, db: Session = Depends(get_db)):
    # Генерируем надежный случайный токен из 8 символов
    unique_token = secrets.token_urlsafe(8)
    
    db_guest = models.Guest(
        wedding_id=guest.wedding_id,
        name=guest.name,
        token=unique_token
    )
    db.add(db_guest)
    db.commit()
    db.refresh(db_guest)
    return db_guest

# ОБНОВЛЕННЫЙ Эндпоинт 4: Получить данные для сайта + Вишлист
@app.get("/invitation/{token}")
def get_invitation(token: str, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Ссылка недействительна")
        
    db_wedding = db.query(models.Wedding).filter(models.Wedding.id == db_guest.wedding_id).first()
    
    # Достаем все подарки, привязанные к этой свадьбе
    wedding_gifts = db.query(models.Gift).filter(models.Gift.wedding_id == db_wedding.id).all()
    
    return {
        "guest_name": db_guest.name,
        "rsvp_status": db_guest.rsvp_status,
        "couple_names": db_wedding.couple_names,
        "event_date": db_wedding.event_date,
        "location_address": db_wedding.location_address,
        "welcome_text": db_wedding.welcome_text,
        "sbp_phone": db_wedding.sbp_phone,
        "sbp_bank": db_wedding.sbp_bank,
        # Добавляем список подарков в ответ
        "gifts": [
            {
                "id": g.id,
                "title": g.title,
                "target_amount": g.target_amount,
                "current_amount": g.current_amount,
                "image_url": g.image_url
            } for g in wedding_gifts
        ]
    }

# Эндпоинт 5: Гость нажимает кнопку "Приду" или "Не смогу"
@app.patch("/guests/{token}/rsvp")
def update_rsvp(token: str, rsvp: schemas.RSVPUpdate, db: Session = Depends(get_db)):
    db_guest = db.query(models.Guest).filter(models.Guest.token == token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")
        
    # Обновляем данные
    db_guest.rsvp_status = rsvp.status
    db_guest.dietary_notes = rsvp.dietary_notes
    db_guest.needs_transfer = rsvp.needs_transfer
    
    db.commit()
    return {"message": "Ура! Ответ записан", "new_status": db_guest.rsvp_status}

# Эндпоинт 6: Добавить подарок в вишлист
@app.post("/gifts/", response_model=schemas.GiftResponse)
def create_gift(gift: schemas.GiftCreate, db: Session = Depends(get_db)):
    db_gift = models.Gift(**gift.model_dump())
    db.add(db_gift)
    db.commit()
    db.refresh(db_gift)
    return db_gift

# Эндпоинт 7: Получить список всех гостей конкретной свадьбы
@app.get("/weddings/{wedding_id}/guests", response_model=list[schemas.GuestResponse])
def get_wedding_guests(wedding_id: int, db: Session = Depends(get_db)):
    # Ищем всех гостей, у которых wedding_id совпадает с запрошенным
    guests = db.query(models.Guest).filter(models.Guest.wedding_id == wedding_id).all()
    return guests

# Эндпоинт 8: Фиксация перевода подарка и чаевых
@app.post("/transactions/")
def create_transaction(tx: schemas.TransactionCreate, db: Session = Depends(get_db)):
    # 1. Ищем гостя по токену
    db_guest = db.query(models.Guest).filter(models.Guest.token == tx.guest_token).first()
    if not db_guest:
        raise HTTPException(status_code=404, detail="Гость не найден")
        
    # 2. Ищем подарок и проверяем привязку к свадьбе
    db_gift = db.query(models.Gift).filter(models.Gift.id == tx.gift_id).first()
    if not db_gift or db_gift.wedding_id != db_guest.wedding_id:
        raise HTTPException(status_code=404, detail="Подарок не найден")

    # 3. Обновляем прогресс-бар (ПРАВИЛЬНОЕ СЛОЖЕНИЕ ЧИСЕЛ)
    db_gift.current_amount = float(db_gift.current_amount) + tx.gift_amount
    
    # 4. Создаем запись о транзакции (ПРАВИЛЬНЫЙ СТАТУС)
    db_tx = models.Transaction(
        wedding_id=db_guest.wedding_id,
        guest_id=db_guest.id,
        gift_amount=tx.gift_amount,
        tip_amount=tx.tip_amount,
        status=models.TransactionStatus.SUCCESS # Берем статус из наших моделей
    )
    db.add(db_tx)
    
    # Сохраняем всё в базу
    db.commit()
    
    return {
        "message": "Спасибо! Подарок учтен.",
        "gift_current_amount": db_gift.current_amount,
        "tip_recorded": tx.tip_amount
    }