"""Interface localisation. English text is the key; Russian is a lookup table."""
from __future__ import annotations

_lang = "en"

LANGUAGES = {"English": "en", "Russian": "ru"}

RU = {
    # general
    "Yes": "Да", "No": "Нет", "OK": "ОК", "Cancel": "Отмена", "Dismiss": "Отмена", "Close": "Закрыть",
    "Save": "Сохранить", "Add": "Добавить", "Edit": "Изменить", "Delete": "Удалить", "Rename": "Переименовать",
    "Refresh": "Обновить", "Apply": "Применить", "Default": "По умолчанию", "Error": "Ошибка", "Warning": "Предупреждение",
    "Info": "Инфо", "Name": "Имя", "Size": "Размер", "Type": "Тип", "Status": "Статус", "Search": "Поиск",
    "Settings": "Настройки", "Loading...": "Загрузка...", "Working...": "Выполняется...", "Done": "Готово",
    "Enter name:": "Введите имя:", "Not connected": "Нет подключения", "On": "Вкл", "Off": "Выкл",
    # server list
    "Servers List": "Список серверов", "Server name": "Имя сервера", "IP": "IP", "User name": "Пользователь", "Connect": "Подключиться",
    "Disconnect": "Отключиться", "+Add new server": "+Добавить сервер", "Add new server": "Добавить сервер",
    "Edit server": "Редактировать сервер", "Delete server": "Удалить сервер", "Reboot": "Перезагрузить",
    "Name server:": "Имя сервера:", "IP:": "IP:", "User:": "Пользователь:", "Password:": "Пароль:",
    "Key passphrase (optional):": "Пароль ключа (необязательно):", "Password": "Пароль", "SSH-key": "SSH-ключ",
    "SSH-key:": "SSH-ключ:", "Enter SSH port: Default (22)": "Порт SSH: по умолчанию (22)", "Test": "Проверить",
    "Connection OK": "Соединение установлено", "Connection failed": "Не удалось подключиться",
    "You want to delete: [{name}, {ip}]?": "Удалить: [{name}, {ip}]?",
    "Reboot server [{name}, {ip}]?": "Перезагрузить сервер [{name}, {ip}]?",
    "Reboot command sent": "Команда перезагрузки отправлена", "Offline": "Недоступен", "Timeout": "Таймаут",
    "Connecting...": "Подключение...", "Connection lost": "Соединение потеряно",
    "Fill in the IP / host": "Укажите IP / хост", "Port must be a number 1-65535": "Порт должен быть числом 1-65535",
    "Select an SSH-key (add one in Settings -> SSH-key manager)": "Выберите SSH-ключ (добавьте его в Настройки -> Менеджер SSH-ключей)",
    "No servers yet. Click \"+Add new server\".": "Серверов пока нет. Нажмите «+Добавить сервер».",
    "paramiko is not installed. Run: pip install paramiko": "paramiko не установлен. Выполните: pip install paramiko",
    # sections
    "Folder": "Папка", "Performance": "Производительность", "Logs": "Логи", "Quick Events Console": "Консоль быстрых сценариев",
    "Firewall manager": "Менеджер фаервола", "Service management": "Управление службами", "Scripts library": "Библиотека скриптов",
    "Visual Cron scheduler": "Планировщик Cron",
    # settings
    "Application": "Приложение", "Themes": "Темы", "Backup": "Резервные копии", "SSH-key manager": "Менеджер SSH-ключей",
    "About VPS-manager": "О программе VPS-manager", "Language:": "Язык:", "Language": "Язык", "Auto start:": "Автозапуск:",
    "Reset app": "Сбросить приложение", "Reset themes": "Сбросить тему", "Reset all settings to default?": "Сбросить все настройки по умолчанию?",
    "Reset thems to default?": "Сбросить тему по умолчанию?", "Font": "Шрифт", "Background color": "Цвет фона", "Font color": "Цвет текста",
    "Theme preset:": "Готовая тема:", "Dark (3x-ui)": "Тёмная (3x-ui)", "Light (3x-ui)": "Светлая (3x-ui)",
    "Midnight": "Полночь", "Classic Light": "Классическая светлая",
    "Color code": "Код цвета", "Choose...": "Выбрать...", "Invalid color code": "Неверный код цвета",
    "Notifications:": "Уведомления:", "Create backup": "Создать копию", "Import backup": "Импорт копии", "Restore": "Восстановить",
    "Date create": "Дата создания", "Functional": "Действия", "Restore backup \"{name}\"? Current data will be replaced.": "Восстановить копию «{name}»? Текущие данные будут заменены.",
    "Delete backup \"{name}\"?": "Удалить копию «{name}»?", "Backup restored. Settings were reloaded.": "Копия восстановлена. Настройки перезагружены.",
    "Create SSH-key": "Создать SSH-ключ", "Import SSH-key": "Импорт SSH-ключа", "Key name": "Имя ключа", "Date added": "Дата добавления",
    "File / Fingerprint": "Файл / отпечаток", "Enter Path: Default({path})": "Путь: по умолчанию ({path})", "Public key": "Публичный ключ",
    "Public key (add it to ~/.ssh/authorized_keys on the server):": "Публичный ключ (добавьте его в ~/.ssh/authorized_keys на сервере):",
    "Copy": "Копировать", "Delete SSH-key \"{name}\" from the list? The key file stays on disk.": "Удалить SSH-ключ «{name}» из списка? Файл ключа останется на диске.",
    "Version": "Версия", "Remote VPS management over SSH: files, monitoring, firewall, services, scripts and cron.":
        "Удалённое управление VPS по SSH: файлы, мониторинг, фаервол, службы, скрипты и cron.",
    "CPU alert limit, %:": "Порог CPU, %:", "RAM alert limit, %:": "Порог RAM, %:",
    # files
    "Path": "Путь", "Date modified": "Дата изменения", "Icon": "Иконка", "New": "Создать", "File": "Файл", "Upload": "Загрузить",
    "Download": "Скачать", "Enter name.type(default: txt):": "Введите имя.тип (по умолчанию: txt):", "Enter folder name:": "Введите имя папки:",
    "Delete \"{name}\"?": "Удалить «{name}»?", "Protected system path: {path}": "Системный путь защищён: {path}",
    "Open": "Открыть", "Already exists: {name}": "Уже существует: {name}", "Disks": "Диски", "{free} free of {size}": "{free} свободно из {size}",
    "Uploaded: {name}": "Загружено: {name}", "Downloaded: {name}": "Скачано: {name}", "Select a file first": "Сначала выберите файл",
    "Rename to:": "Новое имя:", "Folder is empty": "Папка пуста",
    "Cannot create a folder inside a file: {name}": "Нельзя создать папку внутри файла: {name}",
    "Cannot create a file inside a file: {name}": "Нельзя создать файл внутри файла: {name}",
    # editor
    "Find:": "Найти:", "Saved": "Сохранено", "Data saved": "Данные сохранены",
    "Unsaved changes will be lost. Close the editor?": "Несохранённые изменения будут потеряны. Закрыть редактор?",
    "Not found": "Не найдено", "Find next": "Найти далее",
    # performance
    "CPU": "Процессор", "RAM": "ОЗУ", "Storage": "Диск", "Network": "Сеть", "Usage %": "Загрузка %", "Avg": "Сред", "Max": "Макс",
    "Graphic": "График", "Ping: {ms} ms": "Пинг: {ms} мс", "Total in/out": "Всего вх/исх", "In: Mbps": "Вх: Мбит/с", "Out: Mbps": "Исх: Мбит/с",
    "Core/Threads GHZ": "Ядра/Потоки ГГц", "Free": "Свободно",
    # logs
    "Clear": "Очистить", "Clear log \"{path}\"?": "Очистить лог «{path}»?", "Log is empty": "Лог пуст", "Log": "Лог",
    "Live": "Авто", "System (journalctl / syslog)": "Система (journalctl / syslog)",
    # quick events
    "Make websites": "Сайт", "Make file storage": "Файловое хранилище", "Make VPN": "VPN",
    "VPN protocol:": "Протокол VPN:", "Website:": "Сайт:", "File storage:": "Файловое хранилище:", "Enter port: Default ({port})": "Порт: по умолчанию ({port})",
    "Install": "Установить", "Install {title} on port {port}?": "Установить {title} на порт {port}?", "Installation is running...": "Установка выполняется...",
    "Client config": "Конфиг клиента", "Save client config": "Сохранить конфиг клиента", "WireGuard is ready. Save the client config?": "WireGuard готов. Сохранить конфиг клиента?",
    "Install finished": "Установка завершена", "Install failed": "Установка не удалась",
    # firewall
    "Firewall:": "Фаервол:", "Add new port": "Добавить порт", "Port:": "Порт:", "Note:": "Заметка:", "Allow IP: Any": "Разрешить IP: Все",
    "Allow IP: Custom": "Разрешить IP: Свои", "Open custom IP file": "Открыть файл с IP", "Active: SSH": "Активен: SSH", "Note": "Заметка",
    "ufw is not installed on the server. Install it?": "ufw не установлен на сервере. Установить?", "Rule": "Правило", "Source": "Источник",
    "Delete rule {port}/{proto}?": "Удалить правило {port}/{proto}?", "SSH port {port} is protected": "SSH-порт {port} защищён",
    "Select an IP file": "Выберите файл с IP", "Enable the firewall? SSH port {port} will stay open.": "Включить фаервол? SSH-порт {port} останется открытым.",
    # services
    "System service": "Системные службы", "Docker service": "Docker-службы", "All service": "Все службы", "Processes": "Процессы",
    "Start/Stop": "Старт/Стоп", "Restart": "Перезапуск", "Auto start": "Автозапуск", "Active": "Активна", "Inactive": "Остановлена",
    "System": "Системная", "Docker": "Docker",
    # scripts
    "Import": "Импорт", "Add new script": "Добавить скрипт", "Run": "Запуск", "Script output": "Вывод скрипта",
    "Enter script name:": "Введите имя скрипта:", "Delete script \"{name}\"?": "Удалить скрипт «{name}»?", "Run \"{name}\" on the server?": "Выполнить «{name}» на сервере?",
    "Exit code: {code}": "Код выхода: {code}",
    # cron
    "Schedule": "Расписание", "Link script": "Привязка скрипта", "Add new task": "Добавить задачу", "Run now": "Запустить сейчас",
    "Name:": "Имя:", "Time: HH:MM": "Время: ЧЧ:ММ", "Link on script": "Привязать скрипт", "Add task": "Добавить задачу",
    "Delete task \"{name}\"?": "Удалить задачу «{name}»?", "Edit task": "Изменить задачу", "Task name must be unique": "Имя задачи должно быть уникальным",
    "Select a script": "Выберите скрипт", "Script library is empty. Add a script first.": "Библиотека скриптов пуста. Сначала добавьте скрипт.",
    # notifications
    "SSH connection lost: {name}": "SSH-соединение потеряно: {name}", "Installation finished: {title}": "Установка завершена: {title}",
    "Installation failed: {title}": "Установка не удалась: {title}",
}


def set_language(code: str) -> None:
    global _lang
    _lang = code if code in ("en", "ru") else "en"


def get_language() -> str:
    return _lang


def t(text: str, **fmt) -> str:
    out = RU.get(text, text) if _lang == "ru" else text
    if fmt:
        try:
            return out.format(**fmt)
        except (KeyError, IndexError):
            return out
    return out
