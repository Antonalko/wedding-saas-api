from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ссылка на локальную базу данных (создастся файл wedding_base.db)
SQLALCHEMY_DATABASE_URL = "sqlite:///./wedding_base.db"

# Создаем "движок" для общения с базой
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

# Создаем "фабрику сессий" (через нее мы будем записывать и читать данные)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)