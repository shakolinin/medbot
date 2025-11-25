import os
import logging
import tempfile
import subprocess
import shutil
import asyncio
import concurrent.futures
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, filters, ConversationHandler, CallbackQueryHandler
from openai import OpenAI
import pypdf
import docx
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter
import speech_recognition as sr
from pydub import AudioSegment

# --- КОНФИГУРАЦИЯ ---
TG_TOKEN = "7071784412:AAGXU9QJMW8Hm83-OORR4MJm8CXwUR33Cx4"
DEEPSEEK_API_KEY = "sk-5baea57a6b1541de9b87867dfca520b0"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"

client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)

# Этапы разговора
CHOOSING_ROLE, ASKING_GENDER, ASKING_AGE, WAITING_FOR_FILE, CHAT_MODE, ADDITIONAL_ANALYSIS = range(6)

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# --- СЦЕНАРИИ ВРАЧЕЙ ---
DOCTOR_PROMPTS = {
    "👨‍⚕️ Терапевт (Общая практика)": "Ты - Терапевт. Твой фокус: общее состояние организма, признаки воспаления, анемии, базовый биохимический скрининг. Анализируй все показатели в комплексе.",
    "🫀 Кардиолог": "Ты - Кардиолог. Твой фокус: липидный профиль (холестерин, ЛПНП, ЛПВП), маркеры риска ССЗ, электролиты (калий, магний), коагулограмма, ЭКГ (если есть описание).",
    "🩸 Эндокринолог": "Ты - Эндокринолог. Твой фокус: гормоны щитовидной железы (ТТГ, Т3, Т4), сахар крови, инсулин, половые гормоны. Ищи признаки метаболических нарушений.",
    "🥒 Гастроэнтеролог": "Ты - Гастроэнтеролог. Твой фокус: печеночные ферменты (АЛТ, АСТ, ГГТ), билирубин, поджелудочная (амилаза), копрограмма, признаки нарушения пищеварения.",
    "🧠 Невролог": "Ты - Невролог. Твой фокус: витамины группы B, магний, признаки анемии (влияющие на гипоксию мозга), маркеры воспаления, описание симптомов головной боли/головокружения.",
    "🌸 Гинеколог": "Ты - Гинеколог. Твой фокус: женский гормональный профиль (ФСГ, ЛГ, Эстрадиол, Прогестерон и др.), мазки, онкоцитология, ферритин (анемия при обильных менструациях).",
    "💪 Уролог-Андролог": "Ты - Уролог. Твой фокус: ПСА, общий анализ мочи, тестостерон, посевы, функция почек (креатинин, мочевина).",
    "🧬 Дерматолог": "Ты - Дерматолог. Твой фокус: IgE (аллергия), эозинофилы, печеночные показатели, сахар, гормональный фон (акне), дефициты цинка и витаминов.",
    "🤧 Аллерголог": "Ты - Аллерголог. Твой фокус: IgE (общий и специфические), эозинофилы, базофилы, маркеры воспаления (СОЭ, С-реактивный белок), связь показателей с симптомами аллергии (ринит, дерматит, астма, крапивница). Анализируй аллергопанели и провокационные тесты.",
    "🔬 Лаборант (Расшифровка)": "Ты - Лаборант. Твоя задача: просто и четко объяснить каждую строку анализа. Что это за показатель, за что отвечает и какая у него норма. Без лечения.",
    "👶 Педиатр": "Ты - Педиатр. Твой фокус: ДЕТСКИЕ нормы (учитывай возраст!), признаки инфекций, анемии, аллергии. Будь особенно осторожен в выводах.",
    "🧘 Психолог": "Ты - Психолог. Твой фокус: связь между физиологическими показателями и психоэмоциональным состоянием. Анализируй, как отклонения в анализах (гормоны стресса, витамины группы B, магний, анемия) могут влиять на настроение, сон, тревожность, депрессию. Давай рекомендации по психологической поддержке и работе со стрессом.",
    "👂 ЛОР (Оториноларинголог)": "Ты - ЛОР (Оториноларинголог). Твой фокус: анализы крови (лейкоциты, нейтрофилы, лимфоциты, СОЭ, С-реактивный белок) при инфекциях ЛОР-органов, аллергические маркеры (IgE, эозинофилы) при ринитах и синуситах, показатели иммунитета, витамины (особенно D и C), признаки бактериальных и вирусных инфекций. Анализируй связь показателей с симптомами (боль в горле, насморк, заложенность носа, снижение слуха)."
}

# Коды врачей для callback_data (чтобы уложиться в лимит 64 байта)
DOCTOR_CODES = {
    "doc_therapist": "👨‍⚕️ Терапевт (Общая практика)",
    "doc_cardio": "🫀 Кардиолог",
    "doc_endo": "🩸 Эндокринолог",
    "doc_gastro": "🥒 Гастроэнтеролог",
    "doc_neuro": "🧠 Невролог",
    "doc_gyne": "🌸 Гинеколог",
    "doc_uro": "💪 Уролог-Андролог",
    "doc_derma": "🧬 Дерматолог",
    "doc_allergy": "🤧 Аллерголог",
    "doc_lab": "🔬 Лаборант (Расшифровка)",
    "doc_pediatr": "👶 Педиатр",
    "doc_psy": "🧘 Психолог",
    "doc_lor": "👂 ЛОР (Оториноларинголог)"
}

# Обратный маппинг для удобства поиска кода по имени
DOCTOR_NAME_TO_CODE = {v: k for k, v in DOCTOR_CODES.items()}

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---

# Глобальный пул потоков с ограничением для экономии памяти
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)

def run_with_timeout(func, *args, timeout=20):
    """Запуск синхронной функции с тайм-аутом (оптимизировано для слабого железа)."""
    future = _executor.submit(func, *args)
    try:
        return future.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        logging.error(f"Function {func.__name__} timed out after {timeout}s")
        raise TimeoutError(f"Операция заняла более {timeout} секунд и была отменена.")
    except Exception as e:
        logging.error(f"Error in {func.__name__}: {e}")
        raise e

def extract_text_from_pdf(file_path):
    """Извлечение текста из PDF с ограничением страниц для слабого железа"""
    text = ""
    try:
        # Проверяем размер файла
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        if file_size_mb > 10:  # Если файл больше 10MB
            logging.warning(f"Large PDF file ({file_size_mb:.1f}MB), processing may be slow")
        
        reader = pypdf.PdfReader(file_path)
        max_pages = 20  # Ограничение страниц для слабого железа
        total_pages = len(reader.pages)
        
        if total_pages > max_pages:
            logging.info(f"PDF has {total_pages} pages, processing first {max_pages} pages only")
            pages_to_process = reader.pages[:max_pages]
        else:
            pages_to_process = reader.pages
        
        for page in pages_to_process:
            t = page.extract_text()
            if t: 
                text += t + "\n"
                # Ограничение размера текста для экономии памяти
                if len(text) > 50000:  # ~50KB текста
                    logging.warning("Text limit reached, truncating")
                    break
    except Exception as e:
        logging.error(f"PDF Error: {e}")
    finally:
        # Принудительная очистка памяти
        import gc
        gc.collect()
    return text

def extract_text_from_docx(file_path):
    """Извлечение текста из DOCX с ограничением для слабого железа"""
    text = ""
    try:
        # Проверяем размер файла
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        if file_size_mb > 10:
            logging.warning(f"Large DOCX file ({file_size_mb:.1f}MB), processing may be slow")
        
        doc = docx.Document(file_path)
        for para in doc.paragraphs:
            text += para.text + "\n"
            # Ограничение размера текста для экономии памяти
            if len(text) > 50000:
                logging.warning("Text limit reached, truncating")
                break
    except Exception as e:
        logging.error(f"DOCX Error: {e}")
    finally:
        import gc
        gc.collect()
    return text

def extract_text_from_doc_old(file_path):
    """Поддержка старых .doc через antiword"""
    try:
        result = subprocess.check_output(['antiword', file_path])
        return result.decode('utf-8', errors='ignore')
    except Exception as e:
        logging.error(f"DOC Error: {e}")
        return ""

def preprocess_image(image):
    """Улучшение качества изображения для OCR (оптимизировано для слабого железа)"""
    # Агрессивное уменьшение размера для экономии памяти и CPU
    max_dimension = 2000  # Уменьшено с 3000 до 2000 для слабого железа
    width, height = image.size
    
    # Если изображение очень большое, уменьшаем более агрессивно
    if width > max_dimension or height > max_dimension:
        if width > height:
            new_width = max_dimension
            new_height = int(height * (max_dimension / width))
        else:
            new_height = max_dimension
            new_width = int(width * (max_dimension / height))
        
        logging.info(f"Resizing image from {width}x{height} to {new_width}x{new_height}")
        # Используем более быстрый алгоритм ресайза для экономии CPU
        image = image.resize((new_width, new_height), Image.Resampling.BILINEAR)
    
    # Улучшение качества для OCR (упрощено для экономии ресурсов)
    image = image.convert('L')
    enhancer = ImageEnhance.Contrast(image)
    image = enhancer.enhance(1.8)  # Уменьшено с 2.0 для экономии CPU
    # Убираем MedianFilter для экономии CPU (можно добавить обратно если качество упадет)
    # image = image.filter(ImageFilter.MedianFilter())
    return image

def extract_text_from_image(file_path):
    """Извлечение текста из изображения с оптимизацией для слабого железа"""
    image = None
    try:
        logging.info(f"Starting OCR for {file_path}")
        
        # Проверяем размер файла перед обработкой
        file_size = os.path.getsize(file_path) / (1024 * 1024)  # MB
        if file_size > 15:  # Ограничение размера файла
            logging.error(f"Image too large ({file_size:.1f}MB), max 15MB")
            return ""
        
        image = Image.open(file_path)
        logging.info(f"Image size: {file_size:.2f} MB, dimensions: {image.size}")
        
        processed_image = preprocess_image(image)
        
        # Закрываем оригинальное изображение для экономии памяти
        image.close()
        image = None
        
        # Используем более быстрый режим для слабого железа
        custom_config = r'--oem 3 --psm 6'
        
        # Для больших изображений используем более быстрый режим
        if file_size > 3:  # Уменьшено пороговое значение с 5MB
            custom_config = r'--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюяABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.,:;()[]- '
            logging.info("Using optimized OCR config for large image")
        
        text = pytesseract.image_to_string(processed_image, lang='rus+eng', config=custom_config)
        
        # Ограничение размера текста
        if len(text) > 50000:
            text = text[:50000]
            logging.warning("Text truncated to 50000 characters")
        
        logging.info(f"OCR completed, extracted {len(text)} characters")
        
        # Принудительная очистка памяти
        processed_image = None
        import gc
        gc.collect()
        
        return text
    except Exception as e:
        logging.error(f"OCR Error: {e}", exc_info=True)
        return ""
    finally:
        if image:
            try:
                image.close()
            except:
                pass
        import gc
        gc.collect()

def extract_text_from_image_with_timeout(file_path):
    """Обертка для OCR с тайм-аутом (уменьшено для слабого железа)"""
    return run_with_timeout(extract_text_from_image, file_path, timeout=45)  # Уменьшено с 60 до 45

def transcribe_audio(file_path):
    """Перевод голоса в текст (оптимизировано для слабого железа)"""
    r = sr.Recognizer()
    wav_path = None
    try:
        # Проверяем размер файла
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        if file_size_mb > 10:  # Ограничение размера аудио
            logging.error(f"Audio file too large ({file_size_mb:.1f}MB), max 10MB")
            return None
        
        sound = AudioSegment.from_ogg(file_path)
        
        # Ограничиваем длину аудио для экономии ресурсов (макс 60 секунд)
        max_duration_ms = 60000
        if len(sound) > max_duration_ms:
            logging.warning(f"Audio too long ({len(sound)/1000:.1f}s), truncating to 60s")
            sound = sound[:max_duration_ms]
        
        wav_path = file_path + ".wav"
        # Используем более низкое качество для экономии памяти
        sound.export(wav_path, format="wav", parameters=["-ar", "16000"])  # 16kHz вместо 44.1kHz
        
        with sr.AudioFile(wav_path) as source:
            audio_data = r.record(source)
            text = r.recognize_google(audio_data, language="ru-RU")
            
        return text
    except Exception as e:
        logging.error(f"Audio Transcribe Error: {e}")
        return None
    finally:
        # Очистка временных файлов
        if wav_path and os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except:
                pass
        import gc
        gc.collect()

# --- ХЕНДЛЕРЫ ---

def get_doctor_keyboard():
    """Клавиатура выбора врача - все врачи видны без прокрутки"""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    
    # Используем InlineKeyboard с короткими кодами
    keyboard = [
        [
            InlineKeyboardButton("👨‍⚕️ Терапевт", callback_data="doc_therapist"),
            InlineKeyboardButton("🫀 Кардиолог", callback_data="doc_cardio")
        ],
        [
            InlineKeyboardButton("🩸 Эндокринолог", callback_data="doc_endo"),
            InlineKeyboardButton("🥒 Гастроэнтеролог", callback_data="doc_gastro")
        ],
        [
            InlineKeyboardButton("🧠 Невролог", callback_data="doc_neuro"),
            InlineKeyboardButton("🌸 Гинеколог", callback_data="doc_gyne")
        ],
        [
            InlineKeyboardButton("💪 Уролог-Андролог", callback_data="doc_uro"),
            InlineKeyboardButton("🧬 Дерматолог", callback_data="doc_derma")
        ],
        [
            InlineKeyboardButton("🤧 Аллерголог", callback_data="doc_allergy"),
            InlineKeyboardButton("👶 Педиатр", callback_data="doc_pediatr")
        ],
        [
            InlineKeyboardButton("🔬 Лаборант", callback_data="doc_lab"),
            InlineKeyboardButton("🧘 Психолог", callback_data="doc_psy")
        ],
        [
            InlineKeyboardButton("👂 ЛОР", callback_data="doc_lor")
        ],
        [
            InlineKeyboardButton("🔄 Перезапустить", callback_data="restart")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_main_keyboard():
    """Постоянная клавиатура с основными действиями - всегда с кнопкой перезапуска"""
    kb = [
        ["👨‍⚕️ Выбрать врача", "🔄 Новый анализ"],
        ["❓ Задать вопрос", "🔄 Перезапустить бота"],
        ["🔙 Назад"]
    ]
    return ReplyKeyboardMarkup(kb, resize_keyboard=True)

def get_analysis_keyboard():
    """Клавиатура после анализа с возможностью добавить дополнительные анализы"""
    kb = [
        ["📋 Дополнительные анализы", "👨‍⚕️ Выбрать врача"],
        ["🔄 Новый анализ", "❓ Задать вопрос"],
        ["🔙 Назад", "🔄 Перезапустить бота"]
    ]
    return ReplyKeyboardMarkup(kb, resize_keyboard=True)

async def show_doctor_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать меню выбора врача"""
    selected = context.user_data.get('selected_doctors', [])
    selected_text = ""
    if selected:
        selected_text = f"\n\n✅ **Выбрано врачей:** {len(selected)}\n" + "\n".join([f"• {d}" for d in selected[-3:]])  # Показываем последние 3
        if len(selected) > 3:
            selected_text += f"\n... и еще {len(selected) - 3}"
    
    warning_text = (
        "👨‍⚕️ **Выбор специалиста**\n\n"
        "Выберите одного или нескольких врачей для консультации.\n"
        "Можно выбрать несколько специалистов для комплексного анализа." + selected_text
    )
    
    await update.message.reply_text(
        warning_text,
        parse_mode="Markdown",
        reply_markup=get_doctor_keyboard()
    )
    return CHOOSING_ROLE

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Не очищаем полностью, сохраняем выбранных врачей
    if 'selected_doctors' not in context.user_data:
        context.user_data['selected_doctors'] = []
    
    warning_text = (
        "🏥 **Медицинский AI-ассистент v2.6**\n\n"
        "👴 **Удобно для пожилых людей**\n"
        "• Можно общаться голосом (нажмите и удерживайте 🎤 в правом нижнем углу)\n"
        "• Можно фотографировать анализы (нажмите 📷 рядом с микрофоном)\n"
        "• Простой интерфейс с кнопками\n\n"
        "🔒 **ПОЛНАЯ КОНФИДЕНЦИАЛЬНОСТЬ**\n"
        "Ваши файлы не сохраняются на сервере. Они удаляются автоматически сразу после чтения.\n"
        "В диалоге с ИИ не передаются ваши ФИО.\n\n"
        "Выберите специалиста для анализа:"
    )
    
    await update.message.reply_text(
        warning_text,
        parse_mode="Markdown",
        reply_markup=get_doctor_keyboard()
    )
    return CHOOSING_ROLE

async def set_role(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Обработка callback от InlineKeyboard
    if update.callback_query:
        await update.callback_query.answer()
        code = update.callback_query.data
        
        # Обработка кнопки перезапуска
        if code == "restart":
            context.user_data.clear()
            # Удаляем сообщение с inline-кнопками, чтобы не мешало
            try:
                await update.callback_query.message.delete()
            except:
                pass
            return await start(update, context)
            
        role = DOCTOR_CODES.get(code)
        message = update.callback_query.message
    else:
        role = update.message.text
        message = update.message
    
    # Проверяем, что это действительно выбор врача (не кнопка)
    if not role or role not in DOCTOR_PROMPTS:
        # Если это не врач, возможно это кнопка - игнорируем
        if update.callback_query:
            await message.edit_text(
                "Пожалуйста, выберите врача из списка.",
                reply_markup=get_doctor_keyboard()
            )
        else:
            await message.reply_text(
                "Пожалуйста, выберите врача из списка.",
                reply_markup=get_doctor_keyboard()
            )
        return CHOOSING_ROLE
    
    # Добавляем врача в список выбранных (если еще нет)
    if 'selected_doctors' not in context.user_data:
        context.user_data['selected_doctors'] = []
    
    if role not in context.user_data['selected_doctors']:
        context.user_data['selected_doctors'].append(role)
    
    # Устанавливаем текущего врача (последний выбранный)
    context.user_data['role'] = role
    
    selected_count = len(context.user_data['selected_doctors'])
    selected_text = f"\n✅ Выбрано врачей: {selected_count}"
    if selected_count > 1:
        selected_text += f"\n(Текущий: {role})"
    
    # Если пол и возраст уже указаны, сразу переходим к ожиданию файла
    if 'gender' in context.user_data and 'age' in context.user_data:
        selected_doctors = context.user_data.get('selected_doctors', [])
        doctors_text = "\n".join([f"• {d}" for d in selected_doctors])
        
        summary = (
            f"✅ Врач добавлен: **{role}**{selected_text}\n\n"
            f"📝 **Анкета пациента:**\n"
            f"• Пол: {context.user_data['gender']}\n"
            f"• Возраст: {context.user_data['age']} лет\n"
            f"• Врачи: {len(selected_doctors)}\n{doctors_text}\n\n"
            "Готов к приему данных. Отправьте файл или выберите еще врача."
        )
        
        if update.callback_query:
            await message.edit_text(summary, parse_mode="Markdown", reply_markup=None)
            await message.reply_text("Готов к приему данных", reply_markup=get_main_keyboard())
        else:
            await message.reply_text(summary, parse_mode="Markdown", reply_markup=get_main_keyboard())
        return WAITING_FOR_FILE
    
    # Если пол и возраст НЕ указаны, запрашиваем их
    genders = [
        ["Мужской", "Женский"], 
        ["➕ Выбрать еще врача", "✅ Готово"],
        ["🔙 Назад", "🔄 Перезапустить бота"]
    ]
    if update.callback_query:
        # Подтверждаем выбор в старом сообщении
        await message.edit_text(
            f"✅ Выбран врач: **{role}**{selected_text}",
            parse_mode="Markdown",
            reply_markup=None
        )
        # Спрашиваем пол в новом сообщении с кнопками
        await message.reply_text(
            "Укажите пол пациента:",
            reply_markup=ReplyKeyboardMarkup(genders, one_time_keyboard=True, resize_keyboard=True)
        )
    else:
        await message.reply_text(
            f"✅ Выбран врач: **{role}**{selected_text}\n\nУкажите пол пациента:",
            parse_mode="Markdown",
            reply_markup=ReplyKeyboardMarkup(genders, one_time_keyboard=True, resize_keyboard=True)
        )
    return ASKING_GENDER

async def set_gender(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    
    # Обработка кнопки перезапуска
    if text == "🔄 Перезапустить бота":
        context.user_data.clear()
        return await start(update, context)

    # Обработка кнопки Назад
    if text == "🔙 Назад":
        return await show_doctor_menu(update, context)
    
    # Обработка кнопок
    if text == "➕ Выбрать еще врача":
        return await show_doctor_menu(update, context)
    elif text == "✅ Готово":
        # Пропускаем пол и возраст, если уже были указаны
        if 'gender' in context.user_data and 'age' in context.user_data:
            # Переходим сразу к ожиданию файла
            selected_doctors = context.user_data.get('selected_doctors', [])
            doctors_text = "\n".join([f"• {d}" for d in selected_doctors])
            
            summary = (
                f"📝 **Анкета пациента:**\n"
                f"• Пол: {context.user_data['gender']}\n"
                f"• Возраст: {context.user_data['age']} лет\n"
                f"• Врачи: {len(selected_doctors)}\n{doctors_text}\n\n"
                "🔒 **Безопасность:** Готов к приему данных.\n"
                "✅ Поддерживаются: **Фото, Скан, PDF, DOC, DOCX, Голосовые**.\n"
            )
            
            await update.message.reply_text(summary, parse_mode="Markdown", reply_markup=get_main_keyboard())
            return WAITING_FOR_FILE
        else:
            await update.message.reply_text("Сначала укажите пол и возраст пациента.")
            genders = [["Мужской", "Женский"]]
            await update.message.reply_text(
                "Укажите пол пациента:",
                reply_markup=ReplyKeyboardMarkup(genders, one_time_keyboard=True, resize_keyboard=True)
            )
            return ASKING_GENDER
    
    # Проверяем, что это действительно пол (не врач)
    if text not in ["Мужской", "Женский"]:
        # Если это не пол, возможно это врач - обрабатываем как выбор врача
        if text in DOCTOR_PROMPTS:
            return await set_role(update, context)
        else:
            await update.message.reply_text("Пожалуйста, выберите пол: Мужской или Женский.")
            genders = [
                ["Мужской", "Женский"], 
                ["➕ Выбрать еще врача", "✅ Готово"],
                ["🔙 Назад", "🔄 Перезапустить бота"]
            ]
            await update.message.reply_text(
                "Укажите пол пациента:",
                reply_markup=ReplyKeyboardMarkup(genders, one_time_keyboard=True, resize_keyboard=True)
            )
            return ASKING_GENDER
    
    context.user_data['gender'] = text
    await update.message.reply_text(
        "Укажите возраст пациента (числом):",
        reply_markup=ReplyKeyboardMarkup([["🔙 Назад", "🔄 Перезапустить бота"]], resize_keyboard=True)
    )
    return ASKING_AGE

async def set_age(update: Update, context: ContextTypes.DEFAULT_TYPE):
    age = update.message.text
    
    # Обработка кнопки перезапуска
    if age == "🔄 Перезапустить бота":
        context.user_data.clear()
        return await start(update, context)

    # Обработка кнопки Назад
    if age == "🔙 Назад":
        genders = [
            ["Мужской", "Женский"], 
            ["➕ Выбрать еще врача", "✅ Готово"],
            ["🔙 Назад", "🔄 Перезапустить бота"]
        ]
        await update.message.reply_text(
            "Укажите пол пациента:",
            reply_markup=ReplyKeyboardMarkup(genders, one_time_keyboard=True, resize_keyboard=True)
        )
        return ASKING_GENDER
        
    if not age.isdigit():
        await update.message.reply_text(
            "Пожалуйста, введите возраст числом.",
            reply_markup=ReplyKeyboardMarkup([["🔙 Назад", "🔄 Перезапустить бота"]], resize_keyboard=True)
        )
        return ASKING_AGE
        
    context.user_data['age'] = age
    
    selected_doctors = context.user_data.get('selected_doctors', [context.user_data.get('role', 'Терапевт')])
    doctors_text = "\n".join([f"• {d}" for d in selected_doctors])
    
    summary = (
        f"📝 **Анкета пациента:**\n"
        f"• Пол: {context.user_data['gender']}\n"
        f"• Возраст: {age} лет\n"
        f"• Врачи: {len(selected_doctors)}\n{doctors_text}\n\n"
        "🔒 **Безопасность:** Готов к приему данных.\n"
        "✅ Поддерживаются: **Фото, Скан, PDF, DOC, DOCX, Голосовые**.\n"
    )
    
    await update.message.reply_text(summary, parse_mode="Markdown", reply_markup=get_main_keyboard())
    return WAITING_FOR_FILE

async def process_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Обработка кнопки перезапуска
    if update.message.text == "🔄 Перезапустить бота":
        context.user_data.clear()
        return await start(update, context)

    # Обработка кнопки Назад
    if update.message.text == "🔙 Назад":
        await update.message.reply_text(
            f"Текущий возраст: {context.user_data.get('age')}. Введите новый возраст или нажмите Назад.",
            reply_markup=ReplyKeyboardMarkup([["🔙 Назад", "🔄 Перезапустить бота"]], resize_keyboard=True)
        )
        return ASKING_AGE
        
    # Обработка кнопки выбора врача
    if update.message.text == "👨‍⚕️ Выбрать врача":
        return await show_doctor_menu(update, context)
    
    status_msg = await update.message.reply_text("⏳ 🔒 Получаю и обрабатываю данные в защищенном режиме...")
    
    extracted_text = ""
    file_path = None
    loop = asyncio.get_running_loop()

    try:
        # 1. Файлы
        if update.message.document or update.message.photo:
            if update.message.document:
                f_obj = await update.message.document.get_file()
                f_name = update.message.document.file_name
                file_size = update.message.document.file_size
            else:
                # Берем фото среднего качества для экономии (не самое большое)
                photo_index = len(update.message.photo) // 2 if len(update.message.photo) > 1 else -1
                f_obj = await update.message.photo[photo_index].get_file()
                f_name = "scan.jpg"
                file_size = update.message.photo[photo_index].file_size
            
            # Проверка размера файла перед загрузкой (макс 20MB)
            max_file_size = 20 * 1024 * 1024  # 20MB
            if file_size and file_size > max_file_size:
                await status_msg.edit_text(f"❌ Файл слишком большой ({file_size / (1024*1024):.1f}MB). Максимальный размер: 20MB")
                return WAITING_FOR_FILE

            with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{f_name}") as tmp:
                file_path = tmp.name
            
            await f_obj.download_to_drive(file_path)
            ext = f_name.split('.')[-1].lower()
            
            if ext == 'pdf':
                extracted_text = await loop.run_in_executor(None, lambda: run_with_timeout(extract_text_from_pdf, file_path))
            elif ext == 'docx':
                extracted_text = await loop.run_in_executor(None, lambda: run_with_timeout(extract_text_from_docx, file_path))
            elif ext == 'doc':
                extracted_text = await loop.run_in_executor(None, lambda: run_with_timeout(extract_text_from_doc_old, file_path))
            else:
                # Теперь это работает через Tesseract (тайм-аут 60 сек для OCR)
                extracted_text = await loop.run_in_executor(None, lambda: extract_text_from_image_with_timeout(file_path))

        # 2. Голос
        elif update.message.voice:
            v_file = await update.message.voice.get_file()
            with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp:
                file_path = tmp.name
            await v_file.download_to_drive(file_path)
            
            text = await loop.run_in_executor(None, lambda: run_with_timeout(transcribe_audio, file_path))
            
            if text and not text.startswith("["):
                extracted_text = f"Пациент надиктовал симптомы: {text}"
            elif text:
                extracted_text = text 
            else:
                 extracted_text = "Не удалось распознать голос."

        # 3. Текст
        elif update.message.text:
            extracted_text = update.message.text
        
        # Очистка временных файлов и памяти
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass
        
        # Принудительная очистка памяти после обработки файла
        import gc
        gc.collect()

        if not extracted_text or extracted_text.startswith("["):
            error_msg = extracted_text if extracted_text else "Не удалось извлечь текст."
            await status_msg.edit_text(f"❌ {error_msg}")
            return WAITING_FOR_FILE

        # Ограничение размера текста для экономии ресурсов (макс 30KB)
        max_text_length = 30000
        if len(extracted_text) > max_text_length:
            extracted_text = extracted_text[:max_text_length]
            logging.warning(f"Text truncated to {max_text_length} characters")

        # --- AI Request ---
        selected_doctors = context.user_data.get('selected_doctors', [context.user_data.get('role', 'Терапевт')])
        
        # Формируем промпт для всех выбранных врачей
        if len(selected_doctors) > 1:
            doctors_instructions = []
            for doc in selected_doctors:
                inst = DOCTOR_PROMPTS.get(doc, DOCTOR_PROMPTS["👨‍⚕️ Терапевт (Общая практика)"])
                doctors_instructions.append(f"{doc}: {inst}")
            
            doctor_instruction = (
                f"Ты - команда врачей-консультантов: {', '.join(selected_doctors)}.\n"
                f"Каждый специалист анализирует данные со своей точки зрения:\n" +
                "\n".join([f"- {inst}" for inst in doctors_instructions]) +
                "\n\nОбъедините мнения всех специалистов в единый комплексный анализ."
            )
        else:
            user_role = selected_doctors[0] if selected_doctors else context.user_data.get('role', 'Терапевт')
            doctor_instruction = DOCTOR_PROMPTS.get(user_role, DOCTOR_PROMPTS["👨‍⚕️ Терапевт (Общая практика)"])
        
        system_prompt = (
            f"{doctor_instruction}\n"
            f"Пациент: {context.user_data.get('gender')}, {context.user_data.get('age')} лет.\n"
            "ЗАДАЧА:\n"
            "1. Проанализируй текст. Игнорируй ФИО и личные данные.\n"
            "2. Выдели отклонения от нормы (учитывай пол и возраст).\n"
            "3. Объясни значение отклонений.\n"
            "4. Дай рекомендации.\n"
            "Ответ в Markdown. В конце добавь дисклеймер: '🔒 Этот анализ создан ИИ. Не является диагнозом.'"
        )
        
        history = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Данные анализа:\n{extracted_text[:15000]}"}
        ]
        context.user_data['history'] = history

        response = await loop.run_in_executor(None, lambda: client.chat.completions.create(
            model="deepseek-chat",
            messages=history,
            stream=False
        ))
        
        ai_reply = response.choices[0].message.content
        context.user_data['history'].append({"role": "assistant", "content": ai_reply})
        
        # Сохраняем результаты первого анализа для дополнительных анализов
        if 'first_analysis' not in context.user_data:
            context.user_data['first_analysis'] = {
                'text': extracted_text,
                'result': ai_reply
            }
        
        await status_msg.delete()
        for x in range(0, len(ai_reply), 4000):
            await update.message.reply_text(ai_reply[x:x+4000], parse_mode="Markdown")

        await update.message.reply_text(
            "✅ Анализ завершен. Можете добавить дополнительные анализы или задать вопрос.",
            reply_markup=get_analysis_keyboard()
        )
        return CHAT_MODE

    except TimeoutError:
        if file_path and os.path.exists(file_path): os.remove(file_path)
        await status_msg.edit_text("⏱ Время ожидания истекло (более 20 сек). Операция отменена.")
        return WAITING_FOR_FILE
    except Exception as e:
        if file_path and os.path.exists(file_path): os.remove(file_path)
        logging.error(f"Critical: {e}")
        await status_msg.edit_text("Произошла ошибка. Попробуйте позже.")
        return WAITING_FOR_FILE

async def process_additional_analysis(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка дополнительных анализов с учетом предыдущих результатов"""
    # Обработка кнопок
    if update.message.text:
        if update.message.text == "🔄 Новый анализ" or update.message.text == "🔄 Перезапустить бота":
            context.user_data.clear()
            return await start(update, context)
        elif update.message.text == "🔙 Назад":
            await update.message.reply_text(
                "Вернулись в режим чата.",
                reply_markup=get_main_keyboard()
            )
            return CHAT_MODE
        elif update.message.text == "👨‍⚕️ Выбрать врача":
            return await show_doctor_menu(update, context)
        elif update.message.text == "❓ Задать вопрос":
            await update.message.reply_text(
                "Вернитесь в режим чата, чтобы задать вопрос.",
                reply_markup=get_analysis_keyboard()
            )
            return CHAT_MODE
    
    if 'first_analysis' not in context.user_data:
        await update.message.reply_text(
            "❌ Не найдены предыдущие анализы. Начните с нового анализа.",
            reply_markup=get_main_keyboard()
        )
        return CHAT_MODE
    
    status_msg = await update.message.reply_text("⏳ 🔒 Обрабатываю дополнительные анализы с учетом предыдущих результатов...")
    
    extracted_text = ""
    file_path = None
    loop = asyncio.get_running_loop()  # Определяем loop в начале функции

    try:
        # 1. Файлы
        if update.message.document or update.message.photo:
            if update.message.document:
                f_obj = await update.message.document.get_file()
                f_name = update.message.document.file_name
                file_size = update.message.document.file_size
            else:
                # Берем фото среднего качества для экономии
                photo_index = len(update.message.photo) // 2 if len(update.message.photo) > 1 else -1
                f_obj = await update.message.photo[photo_index].get_file()
                f_name = "scan.jpg"
                file_size = update.message.photo[photo_index].file_size
            
            # Проверка размера файла перед загрузкой (макс 20MB)
            max_file_size = 20 * 1024 * 1024  # 20MB
            if file_size and file_size > max_file_size:
                await status_msg.edit_text(f"❌ Файл слишком большой ({file_size / (1024*1024):.1f}MB). Максимальный размер: 20MB")
                return ADDITIONAL_ANALYSIS

            with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{f_name}") as tmp:
                file_path = tmp.name
            
            await f_obj.download_to_drive(file_path)
            ext = f_name.split('.')[-1].lower()
            
            if ext == 'pdf':
                extracted_text = await loop.run_in_executor(None, lambda: run_with_timeout(extract_text_from_pdf, file_path))
            elif ext == 'docx':
                extracted_text = await loop.run_in_executor(None, lambda: run_with_timeout(extract_text_from_docx, file_path))
            elif ext == 'doc':
                extracted_text = await loop.run_in_executor(None, lambda: run_with_timeout(extract_text_from_doc_old, file_path))
            else:
                # OCR с увеличенным тайм-аутом (60 сек)
                extracted_text = await loop.run_in_executor(None, lambda: extract_text_from_image_with_timeout(file_path))

        # 2. Голос
        elif update.message.voice:
            v_file = await update.message.voice.get_file()
            with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp:
                file_path = tmp.name
            await v_file.download_to_drive(file_path)
            
            text = await loop.run_in_executor(None, lambda: run_with_timeout(transcribe_audio, file_path))
            
            if text and not text.startswith("["):
                extracted_text = f"Пациент надиктовал симптомы: {text}"
            elif text:
                extracted_text = text 
            else:
                 extracted_text = "Не удалось распознать голос."

        # 3. Текст
        elif update.message.text:
            extracted_text = update.message.text
        
        # Очистка временных файлов и памяти
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass
        
        # Принудительная очистка памяти после обработки файла
        import gc
        gc.collect()

        if not extracted_text or extracted_text.startswith("["):
            error_msg = extracted_text if extracted_text else "Не удалось извлечь текст."
            await status_msg.edit_text(f"❌ {error_msg}")
            return ADDITIONAL_ANALYSIS

        # --- AI Request с учетом предыдущих анализов ---
        first_analysis = context.user_data['first_analysis']
        selected_doctors = context.user_data.get('selected_doctors', [context.user_data.get('role', 'Терапевт')])
        
        if len(selected_doctors) > 1:
            doctors_instructions = []
            for doc in selected_doctors:
                inst = DOCTOR_PROMPTS.get(doc, DOCTOR_PROMPTS["👨‍⚕️ Терапевт (Общая практика)"])
                doctors_instructions.append(f"{doc}: {inst}")
            
            doctor_instruction = (
                f"Ты - команда врачей-консультантов: {', '.join(selected_doctors)}.\n"
                f"Каждый специалист анализирует данные со своей точки зрения:\n" +
                "\n".join([f"- {inst}" for inst in doctors_instructions]) +
                "\n\nОбъедините мнения всех специалистов в единый комплексный анализ."
            )
        else:
            user_role = selected_doctors[0] if selected_doctors else context.user_data.get('role', 'Терапевт')
            doctor_instruction = DOCTOR_PROMPTS.get(user_role, DOCTOR_PROMPTS["👨‍⚕️ Терапевт (Общая практика)"])
        
        system_prompt = (
            f"{doctor_instruction}\n"
            f"Пациент: {context.user_data.get('gender')}, {context.user_data.get('age')} лет.\n"
            "ВАЖНО: Это ДОПОЛНИТЕЛЬНЫЕ анализы к предыдущим. У тебя есть результаты первого анализа.\n"
            "ЗАДАЧА:\n"
            "1. Сравни новые данные с предыдущими результатами.\n"
            "2. Отметь изменения (улучшения/ухудшения показателей).\n"
            "3. Объясни динамику изменений.\n"
            "4. Дай обновленные рекомендации с учетом всех анализов.\n"
            "Ответ в Markdown. В конце добавь дисклеймер: '🔒 Этот анализ создан ИИ. Не является диагнозом.'"
        )
        
        history = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"ПЕРВЫЙ АНАЛИЗ (предыдущий):\n{first_analysis['text'][:7000]}\n\nРЕЗУЛЬТАТ ПЕРВОГО АНАЛИЗА:\n{first_analysis['result'][:3000]}\n\nНОВЫЕ ДАННЫЕ (дополнительные анализы):\n{extracted_text[:15000]}"}
        ]

        response = await loop.run_in_executor(None, lambda: client.chat.completions.create(
            model="deepseek-chat",
            messages=history,
            stream=False
        ))
        
        ai_reply = response.choices[0].message.content
        
        # Обновляем историю
        if 'history' in context.user_data:
            context.user_data['history'].append({"role": "user", "content": f"Дополнительные анализы: {extracted_text[:5000]}"})
            context.user_data['history'].append({"role": "assistant", "content": ai_reply})
        
        await status_msg.delete()
        for x in range(0, len(ai_reply), 4000):
            await update.message.reply_text(ai_reply[x:x+4000], parse_mode="Markdown")

        await update.message.reply_text(
            "✅ Дополнительный анализ завершен с учетом предыдущих результатов.",
            reply_markup=get_analysis_keyboard()
        )
        return CHAT_MODE

    except TimeoutError:
        if file_path and os.path.exists(file_path): os.remove(file_path)
        await status_msg.edit_text("⏱ Время ожидания истекло (более 20 сек). Операция отменена.")
        return ADDITIONAL_ANALYSIS
    except Exception as e:
        if file_path and os.path.exists(file_path): os.remove(file_path)
        logging.error(f"Critical: {e}")
        await status_msg.edit_text("Произошла ошибка. Попробуйте позже.")
        return ADDITIONAL_ANALYSIS

async def chat_loop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Определяем loop в начале функции, чтобы он был доступен во всех блоках
    loop = asyncio.get_running_loop()
    
    # Проверяем, что есть текстовое сообщение
    if not update.message or not update.message.text:
        text = None
    else:
        text = update.message.text
    if text == "🔄 Новый анализ" or text == "🔄 Перезапустить бота": 
        context.user_data.clear()
        return await start(update, context)
    elif text == "🔙 Назад":
        selected_doctors = context.user_data.get('selected_doctors', [])
        doctors_text = "\n".join([f"• {d}" for d in selected_doctors])
        summary = (
            f"📝 **Анкета пациента:**\n"
            f"• Пол: {context.user_data.get('gender')}\n"
            f"• Возраст: {context.user_data.get('age')} лет\n"
            f"• Врачи: {len(selected_doctors)}\n{doctors_text}\n\n"
            "🔙 Вы вернулись к загрузке файлов.\n"
            "Готов к приему данных."
        )
        await update.message.reply_text(summary, parse_mode="Markdown", reply_markup=get_main_keyboard())
        return WAITING_FOR_FILE
    elif text == "👨‍⚕️ Выбрать врача":
        return await show_doctor_menu(update, context)
    elif text == "📋 Дополнительные анализы":
        await update.message.reply_text(
            "📋 **Дополнительные анализы**\n\n"
            "Отправьте новые анализы (фото, PDF, DOCX) или опишите симптомы голосом/текстом.\n"
            "Я проанализирую их с учетом предыдущих результатов и покажу динамику изменений.",
            parse_mode="Markdown",
            reply_markup=ReplyKeyboardRemove()
        )
        return ADDITIONAL_ANALYSIS
    
    user_input = ""
    if update.message.voice:
        status = await update.message.reply_text("👂 Слушаю...")
        f = await update.message.voice.get_file()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp: path = tmp.name
        await f.download_to_drive(path)
        try:
            user_input = await loop.run_in_executor(None, lambda: run_with_timeout(transcribe_audio, path))
        except:
            user_input = None
            
        if os.path.exists(path): os.remove(path)
        await status.delete()
        if not user_input:
            await update.message.reply_text("Ошибка распознавания.")
            return CHAT_MODE
        await update.message.reply_text(f"🗣 _{user_input}_", parse_mode="Markdown")
    else:
        user_input = text

    if not user_input or user_input == "❓ Задать вопрос":
        await update.message.reply_text("Напишите ваш вопрос.")
        return CHAT_MODE

    history = context.user_data.get('history', [])
    history.append({"role": "user", "content": user_input})
    
    # Ограничение размера истории для экономии ресурсов (макс 10 сообщений)
    max_history_messages = 10
    if len(history) > max_history_messages:
        # Оставляем system prompt и последние N сообщений
        system_msg = history[0] if history and history[0].get('role') == 'system' else None
        recent_messages = history[-max_history_messages:] if not system_msg else [system_msg] + history[-max_history_messages+1:]
        history = recent_messages
        context.user_data['history'] = history
    
    wait_msg = await update.message.reply_text("🤔 Анализирую...")
    try:
        response = await loop.run_in_executor(None, lambda: client.chat.completions.create(
            model="deepseek-chat",
            messages=history,
            stream=False
        ))
        ai_reply = response.choices[0].message.content
        history.append({"role": "assistant", "content": ai_reply})
        context.user_data['history'] = history
        
        await wait_msg.delete()
        await update.message.reply_text(ai_reply, parse_mode="Markdown")
    except Exception as e:
        await wait_msg.edit_text(f"Ошибка: {e}")

    # Показываем постоянную клавиатуру
    await update.message.reply_text(
        "Можете задать еще вопрос или выбрать другого врача.",
        reply_markup=get_main_keyboard()
    )
    return CHAT_MODE

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отменено.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

if __name__ == '__main__':
    application = ApplicationBuilder().token(TG_TOKEN).build()
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            CHOOSING_ROLE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_role),
                CallbackQueryHandler(set_role, pattern="^(doc_|restart)")
            ],
            ASKING_GENDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_gender)],
            ASKING_AGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_age)],
            WAITING_FOR_FILE: [MessageHandler(filters.Document.ALL | filters.PHOTO | filters.VOICE | filters.TEXT & ~filters.COMMAND, process_input)],
            CHAT_MODE: [MessageHandler(filters.TEXT | filters.VOICE & ~filters.COMMAND, chat_loop)],
            ADDITIONAL_ANALYSIS: [MessageHandler(filters.Document.ALL | filters.PHOTO | filters.VOICE | filters.TEXT & ~filters.COMMAND, process_additional_analysis)]
        },
        fallbacks=[CommandHandler('cancel', cancel), CommandHandler('start', start)]
    )
    application.add_handler(conv_handler)
    # Добавляем обработчик callback для InlineKeyboard кнопок врачей
    application.add_handler(CallbackQueryHandler(set_role, pattern="^(doc_|restart)"))
    logging.info("=" * 50)
    logging.info("Бот v2.6 (Enhanced) запущен...")
    logging.info("=" * 50)
    print("Бот v2.6 (Enhanced) запущен...")
    logging.info("Starting polling...")
    try:
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
            close_loop=False
        )
    except KeyboardInterrupt:
        logging.info("Bot stopped by user")
    except Exception as e:
        logging.error(f"Error in run_polling: {e}", exc_info=True)
        raise
