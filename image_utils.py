import io
import os
import uuid
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_SIZE_BYTES = 15 * 1024 * 1024  # 15 МБ
MAX_IMAGE_SIDE = 1920
WEBP_QUALITY = 82


def save_compressed_image(file: UploadFile, upload_dir: str = "uploads") -> str:
    content = file.file.read(MAX_UPLOAD_SIZE_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Пустой файл")

    if len(content) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="Файл слишком большой (максимум 15 МБ)")

    try:
        with Image.open(io.BytesIO(content)) as img:
            # Исправляем поворот вертикальных фото со смартфонов (EXIF)
            img = ImageOps.exif_transpose(img)

            # Сохраняем прозрачность для PNG-логотипов, остальное переводим в RGB
            has_alpha = img.mode in ("RGBA", "LA") or (
                img.mode == "P" and "transparency" in img.info
            )
            img = img.convert("RGBA" if has_alpha else "RGB")

            # Уменьшаем слишком большие фото с сохранением пропорций
            img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)

            os.makedirs(upload_dir, exist_ok=True)
            filename = f"{uuid.uuid4().hex}.webp"
            filepath = os.path.join(upload_dir, filename)
            img.save(filepath, format="WEBP", quality=WEBP_QUALITY, method=6)
    except UnidentifiedImageError:
        raise HTTPException(
            status_code=400,
            detail="Можно загружать только изображения (JPG, PNG, WEBP)",
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Не удалось обработать изображение")

    return f"/uploads/{filename}"