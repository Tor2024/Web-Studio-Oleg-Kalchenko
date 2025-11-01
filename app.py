from flask import Flask, send_from_directory, send_file, request, jsonify
import os
import socket
import json
from datetime import datetime, timedelta
import requests
import logging
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail

app = Flask(__name__)

# Настройка логирования
logging.basicConfig(
    filename='app.log',
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    encoding='utf-8'
)
logger = logging.getLogger(__name__)


# Путь к файлу с данными
DATA_DIR = 'data'
APPOINTMENTS_FILE = os.path.join(DATA_DIR, 'appointments.json')
VISITS_FILE = os.path.join(DATA_DIR, 'visits.json')
TELEGRAM_CONFIG_FILE = os.path.join(DATA_DIR, 'telegram_config.json')
PORTFOLIO_FILE = os.path.join(DATA_DIR, 'portfolio.json')

# Директория для изображений портфолио
PORTFOLIO_IMAGE_DIR = os.path.join('static', 'portfolio_images')

# Создаем директорию для данных, если её нет
if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR)

# Создаем директорию для изображений портфолио, если её нет
if not os.path.exists(PORTFOLIO_IMAGE_DIR):
    os.makedirs(PORTFOLIO_IMAGE_DIR)

# Инициализация файла, если его нет
if not os.path.exists(APPOINTMENTS_FILE):
    with open(APPOINTMENTS_FILE, 'w', encoding='utf-8') as f:
        json.dump({"appointments": [], "blocked_slots": {}}, f, ensure_ascii=False)

# Инициализация файла для посещений, если его нет
if not os.path.exists(VISITS_FILE):
    with open(VISITS_FILE, 'w', encoding='utf-8') as f:
        json.dump({"visits": {}}, f, ensure_ascii=False)

# Инициализация файла портфолио, если его нет
if not os.path.exists(PORTFOLIO_FILE):
    with open(PORTFOLIO_FILE, 'w', encoding='utf-8') as f:
        json.dump({"portfolio": []}, f, ensure_ascii=False)

# Словарь соответствий value → название услуги
SERVICE_LABELS = {
    'wartung': 'Wartung',
    'diagnose': 'Fahrzeugsdiagnose',
    'motor': 'Motorreparatur',
    'getriebe': 'Getriebereparatur',
    'fahrwerk': 'Reparatur von Fahrwerk und Aufhängung',
    'bremsen': 'Bremsenservice',
    'elektrik': 'Autoelektrik und Elektronik',
    'karosserie': 'Karosseriereparatur und Lackierung',
    'klima': 'Klimaanlagenservice',
    'reifen': 'Reifenmontage und Auswuchten'
}

# Функции для работы с данными
def read_appointments():
    with open(APPOINTMENTS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_appointments(data):
    # Создаем резервную копию
    backup_file = os.path.join(DATA_DIR, 'backups', 
                              f'appointments_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json')
    if not os.path.exists(os.path.dirname(backup_file)):
        os.makedirs(os.path.dirname(backup_file))
    
    # Сохраняем резервную копию
    with open(backup_file, 'w', encoding='utf-8') as f:
        json.dump(read_appointments(), f, ensure_ascii=False)
    
    # Сохраняем новые данные
    with open(APPOINTMENTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)

def read_visits():
    with open(VISITS_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_visits(data):
    with open(VISITS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)

def read_telegram_config():
    if not os.path.exists(TELEGRAM_CONFIG_FILE):
        # Значения по умолчанию (пустые)
        return {'token': '', 'chat_id': '', 'sendgrid_api_key': ''}
    with open(TELEGRAM_CONFIG_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_telegram_config(config):
    try:
        with open(TELEGRAM_CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False)
        return True, None
    except Exception as e:
        logger.error(f"Ошибка при сохранении telegram_config: {e}")
        return False, str(e)

def read_portfolio():
    with open(PORTFOLIO_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    # Обеспечиваем обратную совместимость: если есть 'image_url', преобразуем в 'image_urls'
    for item in data['portfolio']:
        if 'image_url' in item and isinstance(item['image_url'], str):
            item['image_urls'] = [item['image_url']]
            del item['image_url']
        elif 'image_url' not in item and 'image_urls' not in item:
            item['image_urls'] = [] # Убедимся, что image_urls всегда существует
    return data

def save_portfolio(data):
    # Создаем резервную копию
    backup_dir = os.path.join(DATA_DIR, 'backups')
    if not os.path.exists(backup_dir):
        os.makedirs(backup_dir)
    
    backup_file = os.path.join(backup_dir, 
                              f'portfolio_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json')
    
    # Сохраняем резервную копию
    with open(backup_file, 'w', encoding='utf-8') as f:
        json.dump(read_portfolio(), f, ensure_ascii=False)
    
    # Сохраняем новые данные
    with open(PORTFOLIO_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)

# Конфигурация для отправки email
EMAIL_ADDRESS = os.environ.get('EMAIL_USER', 'kalchenko2022@gmail.com') # Адрес отправителя

def send_email_message(subject, body, recipient_email):
    config = read_telegram_config() # Переименовал, так как теперь там и SendGrid ключ
    sendgrid_api_key = config.get('sendgrid_api_key')

    if not sendgrid_api_key:
        logger.error("API ключ SendGrid не задан.")
        return False

    message = Mail(
        from_email=EMAIL_ADDRESS,
        to_emails=recipient_email,
        subject=subject,
        html_content=body # Используем html_content для форматированного текста, если нужно
    )
    try:
        sendgrid_client = SendGridAPIClient(sendgrid_api_key)
        response = sendgrid_client.send(message)
        logger.info(f"Email отправлен через SendGrid на {recipient_email}. Status Code: {response.status_code}")
        return True
    except Exception as e:
        logger.error(f"Ошибка при отправке email через SendGrid на {recipient_email}: {e}")
        return False

def send_telegram_message(message):
    config = read_telegram_config()
    token = config.get('token')
    chat_id = config.get('chat_id')
    if not token or not chat_id:
        logger.error('Не задан token или chat_id для Telegram')
        return
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {"chat_id": chat_id, "text": message}
        response = requests.post(url, json=payload)
        if response.status_code == 200:
            logger.info(f"Telegram message sent: {message}")
        else:
            logger.error(f"Ошибка при отправке Telegram сообщения: {response.text}")
    except Exception as e:
        logger.error(f"Ошибка при отправке Telegram сообщения: {e}")

@app.route('/')
def index():
    # Регистрируем посещение главной страницы
    visits_data = read_visits()
    today_str = datetime.now().strftime('%Y-%m-%d')
    visits_data['visits'][today_str] = visits_data['visits'].get(today_str, 0) + 1
    save_visits(visits_data)
    try:
        return send_from_directory('.', 'index.html')
    except Exception as e:
        return f"Ошибка при загрузке страницы: {str(e)}", 500

@app.route('/api/portfolio', methods=['GET'])
def get_portfolio():
    try:
        portfolio_data = read_portfolio()
        return jsonify(portfolio_data)
    except Exception as e:
        logger.error(f"Ошибка при получении портфолио: {e}")
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/order', methods=['POST'])
def handle_order_form():
    try:
        data = request.json
        email = data.get('email')
        name = data.get('name', 'Не указано') # Получаем имя и устанавливаем значение по умолчанию
        phone = data.get('phone')
        package = data.get('package')
        description = data.get('description')

        if not email or not description or not package or not name: # Добавляем имя в валидацию
            return jsonify({'error': 'Имя, Email, пакет и описание обязательны'}), 400
        
        # Формируем сообщение для Telegram
        telegram_message = (
            f"Новый заказ!\n"
            f"Имя: {name}\n" # Добавляем имя в Telegram сообщение
            f"Email: {email}\n"
            f"Телефон: {phone or 'Не указан'}\n"
            f"Пакет: {package}\n"
            f"Описание задачи: {description}"
        )
        send_telegram_message(telegram_message)

        # Формируем сообщение для Email
        email_subject = f"Новый заказ: {package} от {name} ({email})" # Добавляем имя в тему Email
        email_body = telegram_message # Используем то же сообщение
        
        # Отправляем email на свой адрес (или другой, куда должны приходить заказы)
        # ВНИМАНИЕ: ЗАМЕНИТЕ 'your_receiving_email@example.com' НА АДРЕС ПОЛУЧАТЕЛЯ
        send_email_message(email_subject, email_body, EMAIL_ADDRESS)

        return jsonify({'success': True, 'message': 'Заказ успешно отправлен'}), 200

    except Exception as e:
        logger.error(f"Ошибка при обработке заказа: {e}")
        return jsonify({'error': 'Внутренняя ошибка сервера' + str(e)}), 500

@app.route('/api/admin/portfolio', methods=['POST'])
def add_portfolio_item():
    try:
        title = request.form.get('title')
        description = request.form.get('description')
        
        image_files = [
            request.files.get('image1'),
            request.files.get('image2'),
            request.files.get('image3')
        ]
        
        # Отфильтровываем пустые файлы
        image_files = [f for f in image_files if f and f.filename]

        if not title or not description:
            return jsonify({'error': 'Название и описание обязательны'}), 400
        
        if not image_files:
            return jsonify({'error': 'Хотя бы одно изображение обязательно'}), 400

        image_urls = []
        for image_file in image_files:
            image_filename = f"{os.urandom(16).hex()}_{image_file.filename}"
            image_path = os.path.join(PORTFOLIO_IMAGE_DIR, image_filename)
            image_file.save(image_path)
            image_urls.append(f'/{PORTFOLIO_IMAGE_DIR.replace(os.sep, "/")}/{image_filename}')

        portfolio_data = read_portfolio()
        new_item = {
            'id': os.urandom(16).hex(),
            'title': title,
            'description': description,
            'image_urls': image_urls # Теперь это массив
        }
        portfolio_data['portfolio'].append(new_item)
        save_portfolio(portfolio_data)

        return jsonify({'success': True, 'item': new_item}), 201
    except Exception as e:
        logger.error(f"Ошибка при добавлении элемента портфолио: {e}")
        return jsonify({'error': 'Внутренняя ошибка сервера: ' + str(e)}), 500

@app.route('/api/admin/portfolio/<item_id>', methods=['PUT'])
def update_portfolio_item(item_id):
    try:
        portfolio_data = read_portfolio()
        item_found = False
        for item in portfolio_data['portfolio']:
            if item['id'] == item_id:
                item['title'] = request.form.get('title', item['title'])
                item['description'] = request.form.get('description', item['description'])

                # Обработка нескольких изображений
                new_image_files = [
                    request.files.get('image1'),
                    request.files.get('image2'),
                    request.files.get('image3')
                ]
                
                # Убедимся, что image_urls существует и это список
                if 'image_urls' not in item or not isinstance(item['image_urls'], list):
                    item['image_urls'] = []

                # Проходим по новым файлам изображений
                for i, image_file in enumerate(new_image_files):
                    if image_file and image_file.filename:
                        # Если слот уже занят, удаляем старое изображение
                        if i < len(item['image_urls']) and item['image_urls'][i]:
                            old_image_path = os.path.join(app.root_path, item['image_urls'][i][1:])
                            if os.path.exists(old_image_path):
                                os.remove(old_image_path)

                        # Сохраняем новое изображение
                        image_filename = f"{os.urandom(16).hex()}_{image_file.filename}"
                        image_path = os.path.join(PORTFOLIO_IMAGE_DIR, image_filename)
                        image_file.save(image_path)
                        new_url = f'/{PORTFOLIO_IMAGE_DIR.replace(os.sep, "/")}/{image_filename}'

                        # Обновляем или добавляем URL в список
                        if i < len(item['image_urls']):
                            item['image_urls'][i] = new_url
                        else:
                            # Добавляем заглушки для пропущенных полей, если новый файл добавляется в конец
                            while len(item['image_urls']) < i:
                                item['image_urls'].append(None)
                            item['image_urls'].append(new_url)
                    else: # Если файл не загружен, но есть существующее изображение, оставляем его
                        if i >= len(item['image_urls']):
                            item['image_urls'].append(None) # Добавляем заглушку, если поля пропущены
                
                # Удаляем None значения из списка image_urls, если они остались (например, если пользователь убрал изображение)
                item['image_urls'] = [url for url in item['image_urls'] if url is not None]
                # Если после обновления не осталось изображений, добавляем проверку
                if not item['image_urls']:
                    return jsonify({'error': 'Хотя бы одно изображение обязательно для элемента портфолио'}), 400

                item_found = True
                break
            
        if not item_found:
            return jsonify({'error': 'Элемент портфолио не найден'}), 404

        save_portfolio(portfolio_data)
        return jsonify({'success': True, 'item': item}), 200
    except Exception as e:
        logger.error(f"Ошибка при обновлении элемента портфолио: {e}")
        return jsonify({'error': 'Внутренняя ошибка сервера: ' + str(e)}), 500

@app.route('/api/admin/portfolio/<item_id>', methods=['DELETE'])
def delete_portfolio_item(item_id):
    try:
        portfolio_data = read_portfolio()
        initial_len = len(portfolio_data['portfolio'])
        
        item_to_delete = next((item for item in portfolio_data['portfolio'] if item['id'] == item_id), None)
        if item_to_delete and 'image_urls' in item_to_delete and item_to_delete['image_urls']:
            for image_url in item_to_delete['image_urls']:
                image_path = os.path.join(app.root_path, image_url[1:])
                if os.path.exists(image_path):
                    os.remove(image_path)

        portfolio_data['portfolio'] = [item for item in portfolio_data['portfolio'] if item['id'] != item_id]

        if len(portfolio_data['portfolio']) == initial_len:
            return jsonify({'error': 'Элемент портфолио не найден'}), 404

        save_portfolio(portfolio_data)
        return jsonify({'success': True, 'message': 'Элемент портфолио успешно удален'}), 200
    except Exception as e:
        logger.error(f"Ошибка при удалении элемента портфолио: {e}")
        return jsonify({'error': 'Внутренняя ошибка сервера: ' + str(e)}), 500

# @app.route('/static/<path:path>') # Закомментировано: используем встроенный механизм Flask для статических файлов
# def serve_static(path):
#     try:
#         return send_from_directory('static', path)
#     except Exception as e:
#         return f"Ошибка при загрузке статического файла: {str(e)}", 500

# API endpoints
@app.route('/api/appointments', methods=['GET'])
def get_appointments():
    data = read_appointments()
    # Добавляем человекочитаемое название услуги для админки
    for appt in data.get('appointments', []):
        appt['service_label'] = SERVICE_LABELS.get(appt['service'], appt['service'])
    return jsonify(data)

@app.route('/api/admin/blocked_slots', methods=['POST'])
def update_blocked_slots():
    try:
        data = request.json
        date = data.get('date')
        time = data.get('time')
        action = data.get('action') # 'block', 'unblock', 'block_all'

        if not date or not action:
            return jsonify({'error': 'Дата и действие обязательны'}), 400

        appointments_data = read_appointments()

        if action == 'block':
            if not time:
                return jsonify({'error': 'Время обязательно для блокировки одного слота'}), 400
            if date not in appointments_data['blocked_slots']:
                appointments_data['blocked_slots'][date] = []
            if time not in appointments_data['blocked_slots'][date]:
                appointments_data['blocked_slots'][date].append(time)
                appointments_data['blocked_slots'][date].sort()
        elif action == 'unblock':
            if not time:
                return jsonify({'error': 'Время обязательно для разблокировки одного слота'}), 400
            if date in appointments_data['blocked_slots'] and time in appointments_data['blocked_slots'][date]:
                appointments_data['blocked_slots'][date].remove(time)
                if not appointments_data['blocked_slots'][date]:
                    del appointments_data['blocked_slots'][date]
        elif action == 'block_all':
            # Блокируем все слоты, которые не заняты пользователем
            all_slots = ["09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "14:00", "14:30", "15:00", "15:30", "16:00", "16:30", "17:00", "17:30"]
            booked_slots = [appt['time'] for appt in appointments_data['appointments'] if appt['date'] == date]
            slots_to_block = [slot for slot in all_slots if slot not in booked_slots]
            appointments_data['blocked_slots'][date] = booked_slots + slots_to_block
            appointments_data['blocked_slots'][date].sort()
        else:
            return jsonify({'error': 'Неизвестное действие. Используйте "block", "unblock" или "block_all"'}), 400

        save_appointments(appointments_data)
        return jsonify({'success': True, 'blocked_slots': appointments_data['blocked_slots']})

    except Exception as e:
        logger.error(f"Ошибка при обновлении заблокированных слотов: {e}")
        return jsonify({'error': 'Внутренняя ошибка сервера: ' + str(e)}), 500

@app.route('/api/appointments', methods=['POST'])
def create_appointment():
    try:
        data = request.json
        
        # Валидация данных
        required_fields = ['date', 'time', 'client', 'service']
        for field in required_fields:
            if field not in data:
                return jsonify({'error': f'Pflichtfeld fehlt: {field}'}), 400
        
        client_fields = ['name', 'email', 'phone']
        for field in client_fields:
            if field not in data['client'] or not str(data['client'][field]).strip():
                return jsonify({'error': f'Pflichtfeld des Kunden fehlt oder ist leer: {field}'}), 400
        
        # Проверка формата даты
        try:
            datetime.strptime(data['date'], '%Y-%m-%d')
        except ValueError:
            return jsonify({'error': 'Ungültiges Datumsformat'}), 400
        
        # Проверка формата времени
        try:
            datetime.strptime(data['time'], '%H:%M')
        except ValueError:
            return jsonify({'error': 'Ungültiges Zeitformat'}), 400
        
        # Проверка email
        if '@' not in data['client']['email']:
            return jsonify({'error': 'Ungültiges E-Mail-Format'}), 400
        
        # Чтение существующих записей
        appointments_data = read_appointments()
        
        # Проверка на дубликаты
        for appointment in appointments_data['appointments']:
            if (appointment['date'] == data['date'] and 
                appointment['time'] == data['time']):
                return jsonify({'error': 'Dieser Termin ist bereits vergeben'}), 400
        
        # Добавление новой записи
        new_appointment = {
            'id': f"{data['date']}_{data['time']}_{datetime.now().timestamp()}",
            'date': data['date'],
            'time': data['time'],
            'client': data['client'],
            'service': data['service'],
            'message': data.get('message', ''),
            'status': 'ожидает',
            'created_at': datetime.now().isoformat()
        }
        
        appointments_data['appointments'].append(new_appointment)
        
        # Обновление заблокированных слотов
        if data['date'] not in appointments_data['blocked_slots']:
            appointments_data['blocked_slots'][data['date']] = []
        appointments_data['blocked_slots'][data['date']].append(data['time'])
        
        # Сохранение данных
        save_appointments(appointments_data)
        
        # Отправка уведомления в Telegram
        service_label = SERVICE_LABELS.get(data['service'], data['service'])
        message = (
            f"Neue Anfrage!\n"
            f"Name: {data['client']['name']}\n"
            f"E-Mail: {data['client']['email']}\n"
            f"Telefon: {data['client']['phone']}\n"
            f"Leistung: {service_label}\n"
            f"Datum: {data['date']}\n"
            f"Uhrzeit: {data['time']}\n"
            f"Nachricht: {data.get('message', '').strip() or '—'}"
        )
        send_telegram_message(message)
        
        return jsonify({
            'success': True,
            'message': 'Termin erfolgreich erstellt',
            'appointment_id': new_appointment['id']
        })
        
    except Exception as e:
        return jsonify({'error': 'Interner Serverfehler: ' + str(e)}), 500

@app.route('/admin')
def admin():
    try:
        return send_from_directory('.', 'admin.html')
    except Exception as e:
        return f"Ошибка при загрузке админ-панели: {str(e)}", 500

@app.route('/admin/portfolio')
def admin_portfolio():
    try:
        return send_from_directory('.', 'admin_portfolio.html')
    except Exception as e:
        return f"Ошибка при загрузке админ-панели портфолио: {str(e)}", 500

@app.route('/access_denied')
def access_denied():
    # Отдаем статическую страницу "Доступ запрещен"
    return send_from_directory(app.root_path, 'access_denied.html')

@app.route('/api/admin/appointments', methods=['GET'])
def admin_get_appointments():
    try:
        data = read_appointments()
        print(f"Загружены записи: {data}")
        return jsonify(data)
    except Exception as e:
        print(f"Ошибка при загрузке записей: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/appointments/<appointment_id>/status', methods=['PUT'])
def update_appointment_status(appointment_id):
    try:
        data = request.get_json()
        new_status = data.get('status')
        
        if not new_status:
            return jsonify({'error': 'Статус не указан'}), 400
            
        appointments = read_appointments()
        found = False
        
        for appointment in appointments['appointments']:
            if appointment['id'] == appointment_id:
                appointment['status'] = new_status
                found = True
                break
                
        if not found:
            return jsonify({'error': 'Запись не найдена'}), 404
            
        save_appointments(appointments)
        return jsonify({'message': 'Статус успешно обновлен', 'status': new_status})
        
    except Exception as e:
        print(f"Ошибка при обновлении статуса: {str(e)}")
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/appointments/<appointment_id>', methods=['DELETE'])
def delete_appointment(appointment_id):
    try:
        appointments = read_appointments()
        found = False
        
        # Ищем запись для удаления
        for i, appointment in enumerate(appointments['appointments']):
            if appointment['id'] == appointment_id:
                # Удаляем время из заблокированных слотов
                if appointment['date'] in appointments['blocked_slots']:
                    appointments['blocked_slots'][appointment['date']] = [
                        time for time in appointments['blocked_slots'][appointment['date']]
                        if time != appointment['time']
                    ]
                    # Если больше нет заблокированных слотов на эту дату, удаляем дату
                    if not appointments['blocked_slots'][appointment['date']]:
                        del appointments['blocked_slots'][appointment['date']]
                
                # Удаляем запись
                del appointments['appointments'][i]
                found = True
                break
                
        if not found:
            return jsonify({'error': 'Запись не найдена'}), 404
            
        save_appointments(appointments)
        return jsonify({'message': 'Запись успешно удалена'})
        
    except Exception as e:
        print(f"Ошибка при удалении записи: {str(e)}")
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/analytics', methods=['GET'])
def analytics():
    # Получаем период в днях (30 или 365)
    period = request.args.get('period', default=30, type=int)
    # Подсчет заказов
    data = read_appointments()
    appointments = data.get('appointments', [])
    start_date = datetime.now().date() - timedelta(days=period)
    count_appt = 0
    for appt in appointments:
        try:
            appt_date = datetime.strptime(appt['date'], '%Y-%m-%d').date()
            if appt_date >= start_date:
                count_appt += 1
        except:
            continue
    # Подсчет посещений
    visits_raw = read_visits().get('visits', {})
    count_visits = 0
    for date_str, cnt in visits_raw.items():
        try:
            d = datetime.strptime(date_str, '%Y-%m-%d').date()
            if d >= start_date:
                count_visits += cnt
        except:
            continue
    return jsonify({'appointments': count_appt, 'visits': count_visits})

# API для получения и обновления настроек Telegram
@app.route('/api/telegram_config', methods=['GET'])
def get_telegram_config():
    config = read_telegram_config()
    return jsonify(config)

@app.route('/api/telegram_config', methods=['POST'])
def update_telegram_config():
    data = request.json
    if not data or 'token' not in data or 'chat_id' not in data:
        return jsonify({'error': 'Необходимы token и chat_id'}), 400
    success, error = save_telegram_config({'token': data['token'], 'chat_id': data['chat_id']})
    if not success:
        return jsonify({'error': f'Ошибка сохранения: {error}'}), 500
    return jsonify({'success': True})

def find_free_port(start_port=8080, max_port=9000):
    for port in range(start_port, max_port):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('', port))
            sock.close()
            return port
        except OSError:
            continue
    raise RuntimeError("Не удалось найти свободный порт")

if __name__ == '__main__':
    try:
        port = find_free_port()
        print(f"Запуск сервера на порту {port}...")
        print(f"Сайт будет доступен по адресу: http://localhost:{port}")
        print("Для остановки сервера нажмите Ctrl+C")
        app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)
    except Exception as e:
        print(f"Ошибка при запуске сервера: {str(e)}") 