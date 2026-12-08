# Связка — школьный проект

Сайт: https://kokoska1915.github.io/freelance-marketplace-school-project/
Код проекта: https://github.com/kokoska1915/freelance-marketplace-school-project

Сайт размещён на GitHub Pages. API и Telegram-бот запускаются как отдельный веб-сервис Python.

## Создать Telegram-бота

1. В Telegram откройте [@BotFather](https://t.me/BotFather) и отправьте `/newbot`.
2. Задайте отображаемое имя и уникальный username, который заканчивается на `bot`.
3. Сохраните выданный токен в тайне. Не добавляйте его в репозиторий и не отправляйте в чат.

## Развернуть API и бота на Render

1. В Render войдите через GitHub и создайте **New → Web Service**.
2. Подключите репозиторий `kokoska1915/freelance-marketplace-school-project`.
3. Установите: Runtime `Python 3`, Build command `pip install -r requirements.txt`, Start command `python app.py`.
4. Добавьте переменные окружения: `TELEGRAM_BOT_TOKEN` (токен от BotFather), `SITE_ORIGIN` = `https://kokoska1915.github.io`, `PUBLIC_URL` = адрес сервиса `https://...onrender.com`.
5. Нажмите Deploy. API автоматически задаст Telegram webhook. Проверьте, что `https://АДРЕС-СЕРВИСА/health` отвечает `"ok": true`.
6. В `index.html` замените `const API_BASE=''` на адрес вашего Render-сервиса, например `const API_BASE='https://имя.onrender.com'`, и обновите `index.html` в GitHub. Pages пересоберёт сайт.
7. Откройте бота и отправьте `/start`.

## Команды бота

- `/new` — создать заказ по шагам; `/cancel` — отменить ввод;
- `/orders` — показать открытые заявки;
- `/take ID` — откликнуться и уведомить заказчика;
- `/track ID` — проверить статус;
- `/status ID статус` — изменить статус заказчику или откликнувшемуся фрилансеру.

Формат быстрого заказа: `/new Название | Описание | Бюджет | Срок | Категория`.

### Ограничения бесплатного учебного запуска

На бесплатном Render-сервисе приложение засыпает после 15 минут без входящих запросов и может проснуться с задержкой. Локальный файл заказов не является постоянной базой данных и может очищаться при перезапуске или повторном развёртывании. Для демонстрационного школьного проекта этого достаточно; для постоянной работы потребуется постоянно запущенный сервис и внешняя база.
