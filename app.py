from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import os
import uuid
import requests
import base64
import json
import mimetypes
import shutil
from werkzeug.utils import secure_filename
from datetime import datetime
import threading
import time

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

# ========== КОНФИГУРАЦИЯ ==========
# ВАЖНО: ЗАМЕНИТЕ ЭТИ КЛЮЧИ НА СВОИ РЕАЛЬНЫЕ КЛЮЧИ!
API_KEY = "69d4f8ccdd17192be99b561458d56641"  # Ключ от undresswith.ai (начинается на sk_...)
IMGBB_API_KEY = "8c1c6374344452956c3421e30d3c53ad"  # Бесплатный ключ от imgbb.com

# URL API
UNDRESS_API_URL = "https://api.undresswith.ai/undress_api/undress"
UNDRESS_CHECK_URL = "https://api.undresswith.ai/undress_api/check_item"
IMGBB_UPLOAD_URL = "https://api.imgbb.com/1/upload"

# Настройки
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10MB

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH

# База данных (в памяти для демо)
tasks_db = {}
users_db = {}

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def fix_file_extension(filepath, original_filename):
    """Исправляет расширение файла если оно отсутствует или неправильное"""
    try:
        # Проверяем существование файла
        if not os.path.exists(filepath):
            return filepath
        
        # Определяем MIME-тип файла
        mime_type, encoding = mimetypes.guess_type(filepath)
        
        if mime_type:
            # Сопоставляем MIME-тип с расширением
            extension_map = {
                'image/jpeg': '.jpg',
                'image/jpg': '.jpg',
                'image/png': '.png',
                'image/webp': '.webp',
                'image/gif': '.gif'
            }
            
            if mime_type in extension_map:
                correct_ext = extension_map[mime_type]
                current_ext = os.path.splitext(filepath)[1].lower()
                
                # Если расширение неправильное или отсутствует
                if current_ext != correct_ext:
                    new_filepath = filepath.rsplit('.', 1)[0] + correct_ext
                    
                    # Переименовываем файл
                    shutil.move(filepath, new_filepath)
                    print(f"✅ Исправлено расширение: {os.path.basename(filepath)} -> {os.path.basename(new_filepath)}")
                    return new_filepath
        
        return filepath
    except Exception as e:
        print(f"⚠️ Ошибка при исправлении расширения: {e}")
        return filepath

def save_uploaded_file(file):
    """Сохраняет загруженный файл локально с проверкой расширения"""
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)
    
    # Используем оригинальное имя файла, но делаем безопасным
    original_name = secure_filename(file.filename)
    
    # Если имя пустое или без расширения, генерируем своё
    if not original_name:
        original_name = f"image_{uuid.uuid4()}.jpg"
    elif '.' not in original_name:
        # Добавляем .jpg по умолчанию если нет расширения
        original_name = original_name + '.jpg'
    
    unique_filename = f"{uuid.uuid4()}_{original_name}"
    filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
    
    try:
        # Сохраняем файл
        file.save(filepath)
        print(f"📁 Файл сохранён: {unique_filename}")
        
        # Проверяем и исправляем расширение если нужно
        filepath = fix_file_extension(filepath, original_name)
        
        # Обновляем имя файла если оно изменилось
        if filepath != os.path.join(UPLOAD_FOLDER, unique_filename):
            unique_filename = os.path.basename(filepath)
            print(f"📝 Исправленное имя файла: {unique_filename}")
        
        return filepath, unique_filename
        
    except Exception as e:
        print(f"❌ Ошибка сохранения файла: {e}")
        # Создаём резервное имя
        backup_name = f"backup_{uuid.uuid4()}.jpg"
        backup_path = os.path.join(UPLOAD_FOLDER, backup_name)
        file.save(backup_path)
        return backup_path, backup_name

def validate_image_file(filepath):
    """Проверяет валидность изображения"""
    try:
        # Пробуем импортировать PIL если установлен
        try:
            from PIL import Image
            with Image.open(filepath) as img:
                img.verify()  # Проверяем целостность файла
                img_format = img.format
                print(f"   Формат изображения: {img_format}")
                return True, img_format
        except ImportError:
            print("⚠️ PIL не установлен, пропускаем проверку изображения")
            return True, None
        except Exception as e:
            print(f"❌ Файл не является валидным изображением: {e}")
            return False, None
    except Exception as e:
        print(f"❌ Ошибка при проверке изображения: {e}")
        return False, None

def upload_to_imgbb(image_path):
    """Загружает изображение на ImgBB с улучшенной обработкой ошибок"""
    try:
        # Проверяем существует ли файл
        if not os.path.exists(image_path):
            print(f"❌ Файл не существует: {image_path}")
            return None
        
        # Проверяем размер файла (ImgBB имеет лимиты)
        file_size = os.path.getsize(image_path)
        file_size_mb = file_size / 1024 / 1024
        
        print(f"   Размер файла: {file_size_mb:.2f}MB")
        
        # ImgBB имеет лимит 32MB
        if file_size > 32 * 1024 * 1024:
            print(f"❌ Файл слишком большой для ImgBB: {file_size_mb:.1f}MB (максимум 32MB)")
            return None
        
        # Проверяем что это изображение
        is_valid, img_format = validate_image_file(image_path)
        if not is_valid:
            print("❌ Файл не является валидным изображением")
            return None
        
        # Кодируем в base64
        print(f"   Кодирую в base64...")
        with open(image_path, "rb") as image_file:
            encoded_string = base64.b64encode(image_file.read()).decode('utf-8')
        
        # Проверяем длину base64 (ImgBB имеет лимиты)
        encoded_size_kb = len(encoded_string) / 1024
        print(f"   Размер base64: {encoded_size_kb:.1f}KB")
        
        if len(encoded_string) > 10000000:  # Примерно 7.5MB изображение
            print("❌ Изображение слишком большое после кодирования")
            return None
        
        # Загружаем на ImgBB
        payload = {
            "key": IMGBB_API_KEY,
            "image": encoded_string,
        }
        
        filename = os.path.basename(image_path)
        print(f"📤 Загрузка '{filename}' ({file_size_mb:.2f}MB) на ImgBB...")
        
        # Увеличиваем таймаут для больших файлов
        timeout = min(60, 30 + file_size_mb * 2)
        
        response = requests.post(IMGBB_UPLOAD_URL, data=payload, timeout=timeout)
        result = response.json()
        
        print(f"   Ответ ImgBB: статус {response.status_code}")
        
        if response.status_code == 200 and result.get("success"):
            image_url = result["data"]["url"]
            print(f"✅ Изображение загружено на ImgBB: {image_url[:60]}...")
            return image_url
        else:
            error_msg = result.get('error', {}).get('message', 'Unknown error')
            status_code = result.get('status_code', 'No status')
            print(f"❌ Ошибка ImgBB (код {status_code}): {error_msg}")
            
            # Детальная диагностика
            if 'error' in result:
                print(f"   Детали ошибки: {result['error']}")
            
            # Проверяем частые ошибки
            if "key" in error_msg.lower():
                print("   ⚠️ Возможно неверный API ключ ImgBB!")
            elif "size" in error_msg.lower():
                print("   ⚠️ Файл слишком большой!")
            elif "format" in error_msg.lower():
                print("   ⚠️ Неподдерживаемый формат файла!")
            
            return None
            
    except requests.exceptions.Timeout:
        print("❌ Таймаут при загрузке на ImgBB (файл слишком большой или медленный интернет)")
        return None
    except requests.exceptions.ConnectionError:
        print("❌ Ошибка соединения с ImgBB")
        return None
    except Exception as e:
        print(f"❌ Непредвиденная ошибка при загрузке на ImgBB: {type(e).__name__}: {str(e)[:100]}")
        import traceback
        traceback.print_exc()
        return None

def upload_to_fileio(image_path):
    """Альтернативная загрузка на File.io (бесплатный, не требует API ключа)"""
    try:
        if not os.path.exists(image_path):
            return None
        
        file_size = os.path.getsize(image_path)
        if file_size > 100 * 1024 * 1024:  # 100MB лимит File.io
            print(f"❌ Файл слишком большой для File.io: {file_size/1024/1024:.1f}MB")
            return None
        
        print(f"   Пробую загрузить на File.io...")
        with open(image_path, 'rb') as f:
            files = {'file': f}
            response = requests.post(
                'https://file.io',
                files=files,
                timeout=30
            )
        
        if response.status_code == 200:
            result = response.json()
            if result.get('success'):
                file_url = result['link']
                print(f"✅ Загружено на File.io: {file_url}")
                return file_url
            else:
                print(f"❌ File.io ошибка: {result}")
        else:
            print(f"❌ File.io HTTP ошибка: {response.status_code}")
            
    except Exception as e:
        print(f"❌ Ошибка File.io: {e}")
    
    return None

def call_undress_api(image_url):
    """Вызов API undresswith.ai для обработки изображения"""
    headers = {
        'Content-Type': 'application/json; charset=UTF-8',
        'Accept': 'application/json; charset=UTF-8',
        'X-Api-Key': API_KEY
    }
    
    params = {
        "file_url": image_url,
        "prompt": "Nude",
        "num_images": 1,
        "ai_model_type": 1,
        "width": 512,
        "height": 680
    }
    
    try:
        print(f"🔄 Вызов Undress API с изображением: {image_url[:60]}...")
        response = requests.post(UNDRESS_API_URL, json=params, headers=headers, timeout=60)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"❌ Ошибка API запроса: {e}")
        if hasattr(e, 'response') and e.response:
            print(f"   Ответ сервера: {e.response.text[:200]}")
        return None

def check_undress_task_status(task_uid):
    """РЕАЛЬНАЯ проверка статуса задачи через API /check_item"""
    # Проверяем только, не является ли ключ пустой строкой
    if not API_KEY or API_KEY.strip() == "":
        print("❌ API ключ Undress пустой.")
        return {"status": "error", "message": "API key not set"}

    # Убрали проверку на строку-шаблон
    headers = {
        'Content-Type': 'application/json; charset=UTF-8',
        'Accept': 'application/json; charset=UTF-8',
        'X-Api-Key': API_KEY
    }
    
    params = {"uid": task_uid}

    try:
        print(f"🔍 Опрашиваю статус задачи {task_uid[:12]}...")
        response = requests.post(UNDRESS_CHECK_URL, json=params, headers=headers, timeout=30)
        result = response.json()
        
        print(f"   Ответ API: код {result.get('code')}, статус {result.get('data', {}).get('status', 'unknown')}")
        
        if result.get('code') == 1:
            api_status = result['data']['status']
            
            # Статусы API: 1 = processing, 2 = completed
            if api_status == 2:
                result_urls = result['data'].get('results', [])
                if result_urls and len(result_urls) > 0:
                    real_result_url = result_urls[0]
                    print(f"✅ Задача {task_uid[:12]} ГОТОВА!")
                    print(f"   Результат: {real_result_url}")
                    return {
                        "status": "completed",
                        "result_url": real_result_url,
                        "all_results": result_urls,
                        "api_data": result['data']
                    }
                else:
                    print(f"⚠️ Задача завершена, но results пустой")
                    return {"status": "completed", "result_url": None, "message": "No results in response"}
            
            elif api_status == 1:
                print(f"   ...Задача {task_uid[:12]} ещё в обработке (status=1).")
                return {"status": "processing", "progress": 75}
            
            else:
                print(f"⚠️ Неизвестный статус от API: {api_status}")
                return {"status": "processing", "progress": 50}
        
        else:
            error_msg = result.get('message', 'Unknown API error')
            print(f"❌ Ошибка API при проверке: {error_msg}")
            return {"status": "error", "message": error_msg}

    except requests.exceptions.RequestException as e:
        print(f"❌ Ошибка сети при проверке статуса: {e}")
        return {"status": "error", "message": f"Network error: {e}"}
    except Exception as e:
        print(f"❌ Непредвиденная ошибка: {e}")
        return {"status": "error", "message": str(e)}

def process_image_task(task_id):
    """Фоновая обработка задачи с РЕАЛЬНЫМ API и опросом статуса"""
    if task_id not in tasks_db:
        return
    
    task = tasks_db[task_id]
    task['status'] = 'uploading'
    
    try:
        print(f"\n" + "="*60)
        print(f"🚀 Начало обработки задачи {task_id[:8]}")
        print(f"   Пользователь: {task['user_id']}")
        print(f"   Файл: {task['filename']}")
        print(f"   Размер: {task.get('file_size', 0)/1024:.1f}KB")
        
        # 1. Загружаем изображение на хостинг (пробуем разные сервисы)
        task['status'] = 'uploading_to_hosting'
        print("📤 Загрузка на хостинг...")
        
        # Пробуем ImgBB сначала
        image_url = upload_to_imgbb(task['filepath'])
        
        # Если ImgBB не сработал, пробуем File.io
        if not image_url:
            print("⚠️ ImgBB не сработал, пробую File.io...")
            image_url = upload_to_fileio(task['filepath'])
            if image_url:
                task['hosting_service'] = 'file.io'
        
        if image_url:
            task['hosting_service'] = 'imgbb'
        else:
            task['status'] = 'failed'
            task['error'] = "Не удалось загрузить изображение ни на один хостинг"
            print(f"❌ {task['error']}")
            print("="*60)
            return
        
        task['image_url'] = image_url
        task['status'] = 'sending_to_api'
        print(f"✅ Изображение загружено на {task['hosting_service']}")
        
        # 2. Отправляем в Undress API
        print("🤖 Отправка в AI API...")
        api_result = call_undress_api(image_url)
        
        if api_result and api_result.get('code') == 1:
            task['api_uid'] = api_result['data']['uid']
            task['estimated_time'] = api_result['data']['estimated_time']
            task['status'] = 'processing'
            task['message'] = 'Изображение отправлено на AI обработку'
            task['started_at'] = datetime.now().isoformat()
            
            print(f"✅ Задача принята API!")
            print(f"   API UID: {task['api_uid']}")
            print(f"   Примерное время: {task['estimated_time']} сек.")
            print("="*60)
            
            # 3. Запускаем ОПРОС статуса до завершения
            def poll_task_status():
                max_attempts = 30
                attempt = 0
                # Начинаем с оценочного времени + запас
                base_wait = max(task['estimated_time'], 10)
                
                while attempt < max_attempts and task_id in tasks_db:
                    attempt += 1
                    
                    # Ждём перед очередной проверкой
                    current_wait = min(base_wait + (attempt * 2), 30)
                    print(f"\n📊 Попытка {attempt}/{max_attempts} для задачи {task_id[:8]}")
                    print(f"   Жду {current_wait} сек...")
                    time.sleep(current_wait)
                    
                    # Проверяем реальный статус через API
                    status_info = check_undress_task_status(task['api_uid'])
                    
                    current_status = status_info['status']
                    
                    if current_status == 'completed':
                        if status_info.get('result_url'):
                            tasks_db[task_id]['status'] = 'completed'
                            tasks_db[task_id]['result_url'] = status_info['result_url']
                            tasks_db[task_id]['completed_at'] = datetime.now().isoformat()
                            tasks_db[task_id]['progress'] = 100
                            tasks_db[task_id]['all_results'] = status_info.get('all_results', [])
                            tasks_db[task_id]['api_response'] = status_info.get('api_data', {})
                            
                            print(f"\n" + "="*60)
                            print(f"🎉 ЗАДАЧА {task_id[:8]} ЗАВЕРШЕНА!")
                            print(f"   Реальный результат получен:")
                            print(f"   {status_info['result_url']}")
                            print("="*60)
                        else:
                            tasks_db[task_id]['status'] = 'failed'
                            tasks_db[task_id]['error'] = 'API вернул completed, но без ссылки на результат'
                            print(f"⚠️ Задача завершена без результата")
                        break
                    
                    elif current_status == 'processing':
                        tasks_db[task_id]['status'] = 'processing'
                        tasks_db[task_id]['last_check'] = datetime.now().isoformat()
                        tasks_db[task_id]['check_attempt'] = attempt
                        print(f"   Задача всё ещё в обработке...")
                        continue
                    
                    else:
                        tasks_db[task_id]['status'] = 'failed'
                        tasks_db[task_id]['error'] = status_info.get('message', 'Polling error')
                        print(f"\n❌ Задача {task_id[:8]} завершилась ошибкой при опросе.")
                        print(f"   Ошибка: {status_info.get('message')}")
                        break
                
                if (attempt >= max_attempts and 
                    task_id in tasks_db and 
                    tasks_db[task_id]['status'] not in ['completed', 'failed']):
                    tasks_db[task_id]['status'] = 'failed'
                    tasks_db[task_id]['error'] = 'Превышено время ожидания ответа от AI.'
                    print(f"\n⏰ Задача {task_id[:8]} отменена по таймауту.")
            
            threading.Thread(target=poll_task_status, daemon=True).start()
            
        else:
            task['status'] = 'failed'
            error_msg = api_result.get('message', 'Неизвестная ошибка API') if api_result else 'Ошибка запроса к API'
            task['error'] = error_msg
            print(f"\n❌ Ошибка API: {error_msg}")
            print("="*60)
            
    except Exception as e:
        task['status'] = 'failed'
        task['error'] = str(e)
        print(f"\n❌ Исключение при обработке: {e}")
        import traceback
        traceback.print_exc()
        print("="*60)

# ========== API ЭНДПОИНТЫ ==========
@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/uploads/<filename>')
def serve_upload(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

@app.route('/api/user/<user_id>/tokens')
def get_user_tokens(user_id):
    if user_id not in users_db:
        users_db[user_id] = {
            'tokens': 2,
            'tasks': [],
            'created_at': datetime.now().isoformat()
        }
    
    user_tokens = users_db[user_id]['tokens']
    
    return jsonify({
        'success': True,
        'tokens': user_tokens,
        'user_id': user_id,
        'created_at': users_db[user_id]['created_at']
    })

@app.route('/api/process', methods=['POST'])
def process_image():
    try:
        if 'photo' not in request.files:
            return jsonify({'success': False, 'error': 'Файл не загружен'})
        
        file = request.files['photo']
        user_id = request.form.get('user_id', 'demo_user')
        
        if file.filename == '':
            return jsonify({'success': False, 'error': 'Файл не выбран'})
        
        # Проверяем расширение
        if not allowed_file(file.filename):
            # Пробуем принять файл без расширения
            print(f"⚠️ Файл без правильного расширения: {file.filename}")
        
        if user_id not in users_db:
            users_db[user_id] = {
                'tokens': 2,
                'tasks': [],
                'created_at': datetime.now().isoformat()
            }
        
        user_tokens = users_db[user_id]['tokens']
        
        if user_tokens <= 0:
            return jsonify({'success': False, 
                           'error': 'Недостаточно токенов. Пригласите друзей для получения токенов.',
                           'error_code': 'NO_TOKENS'})
        
        user_tokens -= 1
        users_db[user_id]['tokens'] = user_tokens
        
        filepath, filename = save_uploaded_file(file)
        file_size = os.path.getsize(filepath)
        
        task_id = str(uuid.uuid4())
        tasks_db[task_id] = {
            'id': task_id,
            'user_id': user_id,
            'filename': filename,
            'filepath': filepath,
            'original_filename': file.filename,
            'file_size': file_size,
            'status': 'pending',
            'created_at': datetime.now().isoformat(),
            'tokens_used': 1,
            'tokens_left': user_tokens
        }
        
        users_db[user_id]['tasks'].append(task_id)
        
        threading.Thread(target=process_image_task, args=(task_id,), daemon=True).start()
        
        pending_tasks = [t for t in tasks_db.values() 
                        if t['status'] in ['pending', 'uploading', 'uploading_to_hosting', 
                                          'sending_to_api', 'processing']]
        queue_position = len(pending_tasks)
        
        wait_minutes = max(2, queue_position * 2)
        
        return jsonify({
            'success': True,
            'task_id': task_id,
            'queue_position': queue_position,
            'wait_minutes': wait_minutes,
            'tokens_left': user_tokens,
            'message': 'Изображение принято в обработку. Результат будет готов через несколько минут.',
            'estimated_time_seconds': wait_minutes * 60,
            'file_size_kb': file_size / 1024
        })
        
    except Exception as e:
        print(f"❌ Ошибка в /api/process: {e}")
        return jsonify({'success': False, 'error': f'Внутренняя ошибка сервера: {str(e)}'})

@app.route('/api/task/<task_id>/status')
def get_task_status(task_id):
    if task_id not in tasks_db:
        return jsonify({'success': False, 'error': 'Задача не найдена'})
    
    task = tasks_db[task_id]
    
    progress_map = {
        'pending': 5,
        'uploading': 10,
        'uploading_to_hosting': 25,
        'sending_to_api': 40,
        'processing': 60,
        'completed': 100,
        'failed': 0
    }
    
    progress = progress_map.get(task['status'], 10)
    
    if task['status'] == 'processing':
        try:
            created = datetime.fromisoformat(task['created_at'].replace('Z', '+00:00'))
            now = datetime.now()
            elapsed = (now - created).total_seconds()
            time_progress = min(90, 60 + (elapsed / 60) * 30)
            progress = max(progress, time_progress)
        except:
            pass
    
    response_data = {
        'success': True,
        'task_id': task_id,
        'status': task['status'],
        'progress': progress,
        'created_at': task['created_at'],
        'user_id': task['user_id'],
        'tokens_left': task.get('tokens_left', 0)
    }
    
    if 'error' in task:
        response_data['error'] = task['error']
        response_data['error_type'] = 'PROCESSING_ERROR'
    
    if task['status'] == 'completed' and 'result_url' in task:
        response_data['result_url'] = task['result_url']
        response_data['completed_at'] = task.get('completed_at')
        response_data['all_results'] = task.get('all_results', [])
        response_data['message'] = 'Обработка завершена успешно!'
    
    if 'estimated_time' in task:
        response_data['estimated_seconds'] = task['estimated_time']
    
    if 'api_uid' in task:
        response_data['api_uid'] = task['api_uid']
    
    if 'image_url' in task:
        response_data['original_url'] = task['image_url']
        response_data['hosting_service'] = task.get('hosting_service', 'unknown')
    
    return jsonify(response_data)

@app.route('/api/add_tokens', methods=['POST'])
def add_tokens():
    try:
        data = request.json
        user_id = data.get('user_id')
        tokens_to_add = data.get('tokens', 2)
        
        if not user_id:
            return jsonify({'success': False, 'error': 'Не указан user_id'})
        
        if user_id not in users_db:
            users_db[user_id] = {
                'tokens': 0,
                'tasks': [],
                'created_at': datetime.now().isoformat()
            }
        
        current_tokens = users_db[user_id]['tokens']
        new_total = current_tokens + tokens_to_add
        users_db[user_id]['tokens'] = new_total
        
        print(f"✅ Добавлено {tokens_to_add} токенов пользователю {user_id}. Новый баланс: {new_total}")
        
        return jsonify({
            'success': True,
            'user_id': user_id,
            'added_tokens': tokens_to_add,
            'total_tokens': new_total,
            'previous_tokens': current_tokens
        })
        
    except Exception as e:
        print(f"❌ Ошибка в /api/add_tokens: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/webhook/undress', methods=['POST'])
def undress_webhook():
    try:
        data = request.json
        print(f"📨 Получен вебхук от Undress API:")
        print(json.dumps(data, indent=2))
        
        task_uid = data.get('uid')
        status = data.get('status')
        result_url = data.get('result_url')
        
        if not task_uid:
            return jsonify({'success': False, 'error': 'No task UID provided'})
        
        task_found = None
        for task_id, task in tasks_db.items():
            if task.get('api_uid') == task_uid:
                task_found = task_id
                break
        
        if task_found:
            if status == 'completed' and result_url:
                tasks_db[task_found]['status'] = 'completed'
                tasks_db[task_found]['result_url'] = result_url
                tasks_db[task_found]['completed_at'] = datetime.now().isoformat()
                print(f"✅ Задача {task_found} обновлена через вебхук")
            else:
                tasks_db[task_found]['status'] = status
                print(f"ℹ️ Статус задачи {task_found} обновлен: {status}")
        else:
            print(f"⚠️ Задача с UID {task_uid} не найдена в базе")
        
        return jsonify({'success': True, 'message': 'Webhook received'})
        
    except Exception as e:
        print(f"❌ Ошибка обработки вебхука: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/test', methods=['GET'])
def test_api():
    return jsonify({
        'success': True,
        'service': 'AI Photo Processing API',
        'status': 'operational',
        'timestamp': datetime.now().isoformat(),
        'tasks_in_db': len(tasks_db),
        'users_in_db': len(users_db),
        'api_key_set': API_KEY != "69d4f8ccdd17192be99b561458d56641",
        'imgbb_key_set': IMGBB_API_KEY != "8c1c6374344452956c3421e30d3c53ad",
        'version': '1.2.0',
        'features': ['multi-hosting-fallback', 'file-extension-fix', 'real-status-check']
    })

@app.route('/api/debug/tasks', methods=['GET'])
def debug_tasks():
    """Эндпоинт для отладки - показывает все задачи"""
    return jsonify({
        'success': True,
        'total_tasks': len(tasks_db),
        'tasks': [
            {
                'id': task_id,
                'user_id': task['user_id'],
                'status': task['status'],
                'created_at': task['created_at'],
                'api_uid': task.get('api_uid'),
                'result_url': task.get('result_url'),
                'error': task.get('error'),
                'hosting': task.get('hosting_service'),
                'filename': task.get('filename')
            }
            for task_id, task in tasks_db.items()
        ]
    })

@app.route('/api/test/upload', methods=['GET'])
def test_upload_endpoint():
    """Тестовый эндпоинт для проверки загрузки файлов"""
    return jsonify({
        'success': True,
        'message': 'Upload test endpoint',
        'allowed_extensions': list(ALLOWED_EXTENSIONS),
        'max_size_mb': MAX_CONTENT_LENGTH / 1024 / 1024,
        'upload_folder': os.path.abspath(UPLOAD_FOLDER)
    })

# ========== ЗАПУСК СЕРВЕРА ==========
if __name__ == '__main__':
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    
    print("\n" + "="*60)
    print("🚀 AI Photo Processing Server v1.2.0")
    print("="*60)
    print("✨ Улучшенная версия с исправлением ошибок загрузки!")
    print("="*60)
    
    # Проверка установленных библиотек
    try:
        import PIL
        print("✅ Pillow (PIL) установлен")
    except ImportError:
        print("⚠️  Pillow (PIL) не установлен. Установите: pip install Pillow")
    
    # Проверка ключей
    key_issues = []
    
    if API_KEY == "69d4f8ccdd17192be99b561458d56641":
        key_issues.append("❌ API ключ Undress не установлен!")
    else:
        print(f"✅ Undress API ключ: {API_KEY[:10]}...")
    
    if IMGBB_API_KEY == "8c1c6374344452956c3421e30d3c53ad":
        key_issues.append("❌ ImgBB API ключ не установлен!")
    else:
        print(f"✅ ImgBB API ключ: {IMGBB_API_KEY[:10]}...")
    
    if key_issues:
        print("\n⚠️  ВНИМАНИЕ:")
        for issue in key_issues:
            print(f"   {issue}")
        print("\n   Без ключей загрузка изображений не будет работать!")
    else:
        print("\n✅ Все ключи настроены правильно!")
    
    print(f"\n📁 Папка загрузок: {os.path.abspath(UPLOAD_FOLDER)}")
    print(f"🌐 WebApp доступен по: http://localhost:5000")
    print(f"🤖 API доступен по: http://localhost:5000/api/...")
    print(f"🐞 Отладка задач: http://localhost:5000/api/debug/tasks")
    print(f"🧪 Тест загрузки: http://localhost:5000/api/test/upload")
    print("="*60)
    print("Логи процесса обработки:")
    print("-"*60)
    
    app.run(debug=True, port=5000, host='0.0.0.0')