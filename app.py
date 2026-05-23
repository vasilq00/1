from flask import *
import json, io # io   — для создания файла в памяти

# wraps нужен для декоратора — сохраняет имя оборачиваемой функции
from functools import wraps

from datetime import datetime

from config   import SECRET_KEY, USERS, BASE_CURRENCY
from database import save_rates, save_query, get_queries, weekly_change, load
from apis     import fetch_rates, ask_mistral


# Создаём flask-приложение.
app = Flask(__name__)
app.secret_key = SECRET_KEY

CURRENCY_META = {
    "USD": ("Доллар США",        "🇺🇸"),
    "GBP": ("Фунт стерлингов",   "🇬🇧"),
    "JPY": ("Японская иена",     "🇯🇵"),
    "CHF": ("Швейцарский франк", "🇨🇭"),
    "CNY": ("Китайский юань",    "🇨🇳"),
    "RUB": ("Российский рубль",  "🇷🇺"),
    "AUD": ("Австр. доллар",     "🇦🇺"),
    "CAD": ("Канадский доллар",  "🇨🇦"),
    "KRW": ("Южнокор. вона",     "🇰🇷"),
    "INR": ("Индийская рупия",   "🇮🇳"),
    "BRL": ("Бразильский реал",  "🇧🇷"),
    "MXN": ("Мексиканское песо", "🇲🇽"),
    "SEK": ("Шведская крона",    "🇸🇪"),
    "NOK": ("Норвежская крона",  "🇳🇴"),
    "PLN": ("Польский злотый",   "🇵🇱"),
    "TRY": ("Турецкая лира",     "🇹🇷"),
    "ZAR": ("Южноафр. рэнд",    "🇿🇦"),
    "SGD": ("Сингап. доллар",    "🇸🇬"),
    "HKD": ("Гонконг. доллар",   "🇭🇰"),
    "NZD": ("Новозел. доллар",   "🇳🇿"),
    "DKK": ("Датская крона",     "🇩🇰"),
    "CZK": ("Чешская крона",     "🇨🇿"),
    "HUF": ("Венгерский форинт", "🇭🇺"),
    "AED": ("Дирхам ОАЭ",        "🇦🇪"),
    "THB": ("Тайский бат",       "🇹🇭"),
}


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "username" not in session:       #нет имени в сессии — не вошёл
            return redirect(url_for("login"))
        return f(*args, **kwargs)           #выполняем оригинальный маршрут
    return wrapper



@app.route("/")
def index():
    if "username" in session:               # если уже залогинен — сразу на дашборд
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))       # иначе на страницу входа


#Страница входа
#get  просто показываем форму
#post пришли данные формы, проверяем логин/пароль
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if USERS.get(username) == password:
            session["username"] = username          # записываем в сессию
            return redirect(url_for("dashboard"))   #сразу на дашборд
        else:
            error = "Неверный логин или пароль"     # передадим ошибку в шаблон

    # render_template берёт login.html из папки templates и рендерит его
    # error=error — передаём переменную в шаблон
    return render_template("login.html", error=error)


# Выход из аккаунта — просто очищаем всю сессию и обратно на логин
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    username = session["username"]
    queries = get_queries(username, limit=8)
    return render_template("dashboard.html",
        username=username,
        base=BASE_CURRENCY,
        queries=queries
    )


#загрузить курсы
@app.route("/api/rates", methods=["POST"])
@login_required
def api_rates():
    username = session["username"]
    snapshot = fetch_rates()
    if "error" in snapshot:
        return jsonify({"success": False, "error": snapshot["error"]}), 500
    save_rates(username, snapshot)
    #формируем строки для таблицы
    rows = []
    for code, (name, flag) in CURRENCY_META.items():
        rate = snapshot["rates"].get(code)
        if not rate:
            continue  # Fixer иногда не возвращает некоторые валюты — пропускаем
        change = weekly_change(username, code)

        rows.append({
            "code":   code,
            "name":   name,
            "flag":   flag,
            "rate":   round(rate, 4),
            "change": change
        })

    #Топ10 самых волатильных валют за неделю
    #от большего к меньшему
    top = sorted(rows, key=lambda x: abs(x["change"]), reverse=True)[:10]

    #отдаём фронтенду всё что ему нужно для рендера таблицы и топа
    return jsonify({
        "success": True,
        "date":    snapshot["date"],   # дата курсов от Fixer
        "base":    snapshot["base"],   # базовая валюта
        "rows":    rows,               # все строки таблицы
        "top":     top                 # топ10 для колонки
    })


#запрос к ии
@app.route("/api/ask", methods=["POST"])
@login_required
def api_ask():
    username = session["username"]

    # Читаем JSON из тела запроса
    body = request.get_json()

    question = body.get("question", "").strip()
    currency = body.get("currency", "").upper().strip()
    snapshot = body.get("snapshot", {})  # снимок курсов который уже есть у фронтенда
    if not question or not currency or not snapshot:
        return jsonify({"success": False, "error": "Заполните все поля"}), 400

    #недельное изменение
    change = weekly_change(username, currency)
    #отправляем запрос к mistral
    answer = ask_mistral(question, currency, snapshot, change)
    #сохраняем вопрос и ответ в историю пользователя
    save_query(username, currency, question, answer)

    return jsonify({"success": True, "answer": answer})


#скачать свои данные
@app.route("/api/export")
@login_required
def api_export():
    username = session["username"]
    # загружаем все данные пользователя из его json
    data = load(username)
    data["exported_at"] = datetime.now().isoformat()  # добавляем метку времени экспорта
    json_bytes = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")

    buf = io.BytesIO(json_bytes)
    buf.seek(0)
    filename = f"forexai_{username}_{datetime.now().strftime('%Y%m%d')}.json"

    return send_file(buf, as_attachment=True,
                     download_name=filename, mimetype="application/json")
if __name__ == "__main__":
    app.run(debug=True, port=5000)
