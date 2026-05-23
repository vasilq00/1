import requests
import json

from datetime import datetime
from config import FIXER_API_KEY, MISTRAL_API_KEY, BASE_CURRENCY, SYSTEM_PROMPT

def fetch_rates():
    try:
        resp = requests.get(
            "https://data.fixer.io/api/latest",
            params={"access_key": FIXER_API_KEY, "base": BASE_CURRENCY},
            timeout=10
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            error = data.get("error", {})
            raise Exception(error.get("info", "Неизвестная ошибка Fixer"))

        return {
            "date":      data["date"],                    # дата курсов
            "timestamp": datetime.now().isoformat(),      # точное время нашего запроса
            "base":      data["base"],                    # базовая валюта (EUR)
            "rates":     data["rates"]                    # словарь всех курсов
        }

    except Exception as e:
        return {"error": str(e)}



#  mistral — аналитика по валюте
def ask_mistral(question, currency, snapshot, change_pct):
    rate = snapshot["rates"].get(currency)
    rate_str = f"{rate:.4f}" if rate else "н/д"
    context = (
        f"=== ДАННЫЕ ===\n"
        f"Валюта: {currency}\n"
        f"Текущий курс: 1 {snapshot['base']} = {rate_str} {currency}\n"
        f"Дата: {snapshot['date']}\n"
        f"Изменение за неделю: {change_pct:+.2f}%\n"
        f"==============\n\n"
        f"ВОПРОС: {question}"
    )

    try:
        resp = requests.post(
            "https://api.mistral.ai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {MISTRAL_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "mistral-large-latest",
                "temperature": 0.4,
                "max_tokens": 500,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": context}
                ]
            },

            timeout=30
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    except Exception as e:
        return f"Ошибка Mistral: {e}"
