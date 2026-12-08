import os
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
import jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from database import SessionLocal
import models

load_dotenv()

# Секретный ключ подтягивается из .env (если его нет — используется запасной для разработки)
SECRET_KEY = os.getenv("SECRET_KEY", "super_secret_wedding_key")
ALGORITHM = "HS256"

# Настраиваем шифровальщик паролей
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Указываем FastAPI, где находится дверь для входа
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_password_hash(password):
    return pwd_context.hash(password)

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict):
    to_encode = data.copy()
    # Токен будет жить 7 дней
    expire = datetime.now(timezone.utc) + timedelta(days=7)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# Главная функция-охранник
def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    error = HTTPException(status_code=401, detail="Неверный токен или время истекло")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        if email is None:
            raise error
    except jwt.InvalidTokenError:
        raise error
        
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise error
    return user