Markdown
# Wedding SaaS API

Бэкенд для сервиса создания свадебных сайтов-визиток и вишлистов.
Написан на FastAPI, база данных — SQLite (для MVP и локальной разработки).

## Как запустить проект

1. Склонируй репозиторий и зайди в папку:
   ```bash
   git clone [https://github.com/Antonalko/wedding-saas-api.git](https://github.com/Antonalko/wedding-saas-api.git)
   cd wedding-saas-api
Создай и активируй виртуальное окружение:

Bash
python -m venv venv

# Для Windows:
venv\Scripts\activate
# Для Mac/Linux:
source venv/bin/activate
Установи все зависимости:

Bash
pip install -r requirements.txt
Запусти сервер:

Bash
uvicorn main:app --reload
Документация и эндпоинты
После запуска сервера перейди по ссылке, чтобы увидеть весь список API-запросов и схем данных:
👉 http://127.0.0.1:8000/docs


### Шаг 3: Отправляем обновления в GitHub
Теперь закинем эти два новых файла в твой репозиторий. По очереди введи в терминал три привычные команды:
```bash
git add .
git commit -m "Добавил requirements.txt и инструкцию README"
git push