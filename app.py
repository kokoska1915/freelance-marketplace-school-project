import html
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "orders.json"
PORT = int(os.environ.get("PORT", "10000"))
SITE_ORIGIN = os.environ.get("SITE_ORIGIN", "https://kokoska1915.github.io")
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
WEBHOOK_SECRET = secrets.token_urlsafe(32)
LOCK = threading.Lock()
SESSIONS = {}
OFFSET = 0


def read_env_file():
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


read_env_file()
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", BOT_TOKEN).strip()
PUBLIC_URL = os.environ.get("PUBLIC_URL", PUBLIC_URL).rstrip("/")
SITE_ORIGIN = os.environ.get("SITE_ORIGIN", SITE_ORIGIN).rstrip("/")


def load_orders():
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


orders = load_orders()


def save_orders():
    temporary = DATA.with_suffix(".tmp")
    temporary.write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(DATA)


def clean(value, limit=500):
    return str(value or "").strip()[:limit]


def public_order(order):
    return {key: order.get(key) for key in ("id", "title", "description", "category", "budget", "term", "client", "status", "createdAt")}


def add_order(values, chat_id=None):
    item = {
        "id": int(time.time() * 1000),
        "title": clean(values.get("title"), 120),
        "description": clean(values.get("description"), 1200),
        "category": clean(values.get("category"), 40) or "Другое",
        "budget": clean(values.get("budget"), 40) or "Договорная",
        "term": clean(values.get("term"), 80) or "обсуждается",
        "client": clean(values.get("client"), 80) or "Заказчик",
        "chat_id": chat_id,
        "status": "Открыт",
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    if not item["title"] or not item["description"]:
        raise ValueError("Нужны название и описание заказа")
    with LOCK:
        orders.insert(0, item)
        save_orders()
    return item


def telegram(method, payload=None, timeout=35):
    if not BOT_TOKEN:
        raise RuntimeError("В настройках сервера не задан TELEGRAM_BOT_TOKEN")
    body = json.dumps(payload or {}).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Ошибка Telegram API"))
    return result.get("result")


def send_message(chat_id, text):
    return telegram("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}, timeout=15)


def handle_message(message):
    if not message or not message.get("text"):
        return
    chat_id = message["chat"]["id"]
    sender = message.get("from", {})
    name = "@" + sender["username"] if sender.get("username") else clean(sender.get("first_name"), 80) or "Заказчик"
    text = message["text"].strip()
    command = text.split()[0].split("@", 1)[0] if text.startswith("/") else ""

    if command == "/start":
        return send_message(chat_id, "Привет! Я бот сервиса «Связка».\n\n/new — разместить заказ\n/orders — открытые заказы\n/take ID — откликнуться\n/track ID — посмотреть статус\n/status ID статус — изменить статус своего заказа")

    if command == "/cancel":
        SESSIONS.pop(chat_id, None)
        return send_message(chat_id, "Создание заказа отменено.")

    if command == "/new":
        parts = text[len(command):].strip().split("|") if text != command else []
        if len(parts) >= 4:
            title, description, budget, term = [part.strip() for part in parts[:4]]
            category = parts[4].strip() if len(parts) > 4 else "Другое"
            item = add_order({"title": title, "description": description, "budget": budget, "term": term, "category": category, "client": name}, chat_id)
            return send_message(chat_id, f"Заказ #{item['id']} опубликован!\n{html.escape(item['title'])}\nБюджет: {html.escape(item['budget'])} ₸\n\nПроверить: /track {item['id']}")
        SESSIONS[chat_id] = {"step": 0, "values": {"client": name}}
        return send_message(chat_id, "Создадим заказ пошагово.\n\nНапишите название проекта.\n\n/cancel — отмена")

    if chat_id in SESSIONS and not text.startswith("/"):
        session = SESSIONS[chat_id]
        fields = ["title", "description", "budget", "term"]
        session["values"][fields[session["step"]]] = clean(text, 1200)
        session["step"] += 1
        prompts = ["Теперь кратко опишите задачу:", "Укажите бюджет в тенге (или «договорная»):", "Какой срок выполнения?"]
        if session["step"] < len(fields):
            return send_message(chat_id, prompts[session["step"] - 1])
        item = add_order(session["values"], chat_id)
        SESSIONS.pop(chat_id, None)
        return send_message(chat_id, f"Готово! Заказ #{item['id']} появился на сайте.\nБюджет: {html.escape(item['budget'])} ₸\n\nСтатус: /track {item['id']}")

    if command == "/orders":
        with LOCK:
            open_orders = [item for item in orders if item["status"] == "Открыт"][:8]
        if not open_orders:
            return send_message(chat_id, "Открытых заказов пока нет. Создать заказ: /new")
        lines = [f"#{item['id']} · {html.escape(item['title'])}\n{html.escape(item['budget'])} ₸ · {html.escape(item['term'])}\nОтклик: /take {item['id']}" for item in open_orders]
        return send_message(chat_id, "Открытые заказы:\n\n" + "\n\n".join(lines))

    args = text.split(maxsplit=2)
    if command in ("/take", "/track") and len(args) >= 2 and args[1].isdigit():
        with LOCK:
            item = next((row for row in orders if str(row["id"]) == args[1]), None)
            if not item:
                return send_message(chat_id, "Заказ не найден. Посмотреть открытые: /orders")
            if command == "/track":
                return send_message(chat_id, f"Заказ #{item['id']}: {html.escape(item['title'])}\nСтатус: {html.escape(item['status'])}\nБюджет: {html.escape(item['budget'])} ₸")
            if item["status"] != "Открыт":
                return send_message(chat_id, f"Заказ уже получил статус «{html.escape(item['status'])}».")
            item["status"] = "Есть отклик"
            item["freelancer"] = name
            item["freelancer_chat_id"] = chat_id
            save_orders()
            owner_chat_id = item.get("chat_id")
        if owner_chat_id and owner_chat_id != chat_id:
            try:
                send_message(owner_chat_id, f"На ваш заказ #{item['id']} откликнулся фрилансер {html.escape(name)}.")
            except Exception as exc:
                print("Не удалось отправить уведомление заказчику:", exc)
        return send_message(chat_id, f"Ваш отклик на заказ #{item['id']} записан. Статус: «Есть отклик».")

    if command == "/status" and len(args) == 3 and args[1].isdigit():
        with LOCK:
            item = next((row for row in orders if str(row["id"]) == args[1]), None)
            if not item:
                return send_message(chat_id, "Заказ не найден.")
            if chat_id not in (item.get("chat_id"), item.get("freelancer_chat_id")):
                return send_message(chat_id, "Менять статус могут только заказчик и откликнувшийся фрилансер.")
            item["status"] = clean(args[2], 60)
            save_orders()
            owner_chat_id = item.get("chat_id")
        if owner_chat_id and owner_chat_id != chat_id:
            try:
                send_message(owner_chat_id, f"Статус заказа #{item['id']} изменён: {html.escape(item['status'])}.")
            except Exception as exc:
                print("Не удалось отправить уведомление:", exc)
        return send_message(chat_id, f"Статус заказа #{item['id']} обновлён: «{html.escape(item['status'])}».")

    return send_message(chat_id, "Не понял команду. Напишите /start, чтобы увидеть список команд.")


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, data, cors=True):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cors:
            self.send_header("Access-Control-Allow-Origin", SITE_ORIGIN)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", SITE_ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self):
        route = urlparse(self.path).path
        if route in ("/", "/health"):
            return self.send_json(200, {"ok": True, "service": "Svyazka Telegram bot", "botConfigured": bool(BOT_TOKEN)})
        if route == "/api/orders":
            with LOCK:
                return self.send_json(200, [public_order(item) for item in orders])
        return self.send_json(404, {"error": "Не найдено"})

    def do_POST(self):
        route = urlparse(self.path).path
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size > 20000:
            return self.send_json(413, {"error": "Слишком большой запрос"})
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
        except json.JSONDecodeError:
            return self.send_json(400, {"error": "Некорректный JSON"})

        if route == "/api/orders":
            if self.headers.get("Origin", "").rstrip("/") != SITE_ORIGIN:
                return self.send_json(403, {"error": "Запрос разрешён только с сайта проекта"}, cors=False)
            try:
                item = add_order({**body, "client": body.get("telegram") or body.get("client") or "Заказчик"})
                return self.send_json(201, public_order(item))
            except (ValueError, TypeError) as exc:
                return self.send_json(400, {"error": str(exc)})
        parts = route.strip("/").split("/")
        if len(parts) == 4 and parts[:2] == ["api", "orders"] and parts[2].isdigit() and parts[3] == "take":
            if self.headers.get("Origin", "").rstrip("/") != SITE_ORIGIN:
                return self.send_json(403, {"error": "Запрос разрешён только с сайта проекта"}, cors=False)
            with LOCK:
                item = next((row for row in orders if str(row["id"]) == parts[2]), None)
                if not item:
                    return self.send_json(404, {"error": "Заказ не найден"})
                if item["status"] != "Открыт":
                    return self.send_json(409, {"error": "Заказ уже получил отклик"})
                item["status"] = "Есть отклик"
                item["freelancer"] = clean(body.get("freelancer"), 80) or "Фрилансер"
                save_orders()
                owner_chat_id = item.get("chat_id")
            if owner_chat_id and BOT_TOKEN:
                try:
                    send_message(owner_chat_id, f"На ваш заказ #{item['id']} откликнулся фрилансер {html.escape(item['freelancer'])}.")
                except Exception as exc:
                    print("Не удалось отправить уведомление заказчику:", exc)
            return self.send_json(200, public_order(item))

        if route == "/telegram/webhook":
            if not WEBHOOK_SECRET or not secrets.compare_digest(self.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), WEBHOOK_SECRET):
                return self.send_json(403, {"error": "Неверная подпись вебхука"}, cors=False)
            try:
                handle_message(body.get("message"))
            except Exception as exc:
                print("Ошибка обработки Telegram update:", exc)
            return self.send_json(200, {"ok": True}, cors=False)
        return self.send_json(404, {"error": "Не найдено"})

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def install_webhook():
    if not BOT_TOKEN or not PUBLIC_URL:
        return False
    try:
        telegram("setWebhook", {
            "url": PUBLIC_URL + "/telegram/webhook",
            "secret_token": WEBHOOK_SECRET,
            "allowed_updates": ["message"],
            "drop_pending_updates": False,
        })
        print("Telegram webhook установлен.")
        return True
    except Exception as exc:
        print("Не удалось установить webhook:", exc)
        return False


def poll_updates():
    global OFFSET
    print("Вебхук не включён; Telegram работает в режиме polling.")
    while True:
        try:
            updates = telegram("getUpdates", {"offset": OFFSET, "timeout": 25, "allowed_updates": ["message"]}, timeout=35)
            for update in updates:
                OFFSET = update["update_id"] + 1
                try:
                    handle_message(update.get("message"))
                except Exception as exc:
                    print("Ошибка обработки Telegram update:", exc)
        except Exception as exc:
            print("Ошибка polling Telegram:", exc)
            time.sleep(4)


if __name__ == "__main__":
    webhook_ready = install_webhook()
    if BOT_TOKEN and not webhook_ready:
        threading.Thread(target=poll_updates, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"API запущен на порту {PORT}.")
    server.serve_forever()

