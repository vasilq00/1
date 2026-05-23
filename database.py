import json
import os
from datetime import datetime, timedelta
from config import DATA_FOLDER


def _path(username):
    """Путь к файлу пользователя. Создаёт папку data/ если её нет."""
    os.makedirs(DATA_FOLDER, exist_ok=True)
    return os.path.join(DATA_FOLDER, f"{username}.json")


def load(username):
    """Загружает данные пользователя. Если файла нет — возвращает пустой профиль."""
    p = _path(username)
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "username":      username,
        "created_at":    datetime.now().isoformat(),
        "rates_history": [],   # снимки курсов
        "query_history": []    # вопросы к AI
    }


def save(username, data):
    """Записывает данные в файл."""
    with open(_path(username), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def save_rates(username, snapshot):
    """Добавляет снимок курсов, хранит только последние 7 дней."""
    data = load(username)
    data["rates_history"].append(snapshot)

    # Убираем снимки старше 7 дней
    cutoff = datetime.now() - timedelta(days=7)
    data["rates_history"] = [
        s for s in data["rates_history"]
        if datetime.fromisoformat(s["timestamp"]) >= cutoff
    ]
    save(username, data)


def save_query(username, currency, question, answer):
    """Сохраняет вопрос и ответ AI в историю."""
    data = load(username)
    data["query_history"].append({
        "timestamp": datetime.now().isoformat(),
        "currency":  currency,
        "question":  question,
        "answer":    answer
    })
    # Не более 100 записей
    data["query_history"] = data["query_history"][-100:]
    save(username, data)


def get_history(username):
    """Возвращает список снимков курсов."""
    return load(username).get("rates_history", [])


def get_queries(username, limit=10):
    """Возвращает последние запросы к AI (от новых к старым)."""
    queries = load(username).get("query_history", [])
    return list(reversed(queries[-limit:]))


def weekly_change(username, currency):
    """
    Считает % изменение курса между первым и последним снимком.
    Формула: ((новый - старый) / старый) * 100
    """
    history = get_history(username)
    if len(history) < 2:
        return 0.0

    old = history[0]["rates"].get(currency)
    new = history[-1]["rates"].get(currency)

    if not old or not new or old == 0:
        return 0.0

    return round(((new - old) / old) * 100, 3)
