# DropStore · v0.3.1

Локальный прототип двух магазинов. Telegram, реальные платежи и публичный доступ отключены.

## Запуск

На Mac открой DropStore.command или запусти из корня репозитория

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m backend.app

Python 3.9+ с SQLite 3.35+. Оставь терминал открытым. Для остановки нажми Ctrl+C. Используй [Archive](http://127.0.0.1:8780/archive/) или [Noir](http://127.0.0.1:8780/noir/). Старые адреса на портах 8777–8779 больше не используются.

Для входа нажми «Продавец». В Finder нажми Cmd+Shift+точка и открой каталог .private внутри проекта. Выбери код нужного магазина и роли.

| Магазин | Владелец | Менеджер |
|---|---|---|
| Archive | archive-owner.txt | archive-manager.txt |
| Noir | noir-owner.txt | noir-manager.txt |

Владелец меняет цену и описание, менеджер работает с заказами. Коды меняются при перезапуске, сессия действует максимум 8 часов. Никому не передавай файлы с кодами. В отдельном приватном окне можно проверить путь покупателя.

## Хранение

По умолчанию используются shop-archive.sqlite и shop-noir.sqlite. Первый запуск Archive копирует цены, описания, покупателей и заявки из shop.sqlite версии v0.2, если она есть. Старая база остаётся на месте. Cookie, корзина и избранное старого адреса автоматически не переносятся. Прежние заказы увидит владелец. Перед изменениями делай резервные копии при остановленном сервере.

Для PostgreSQL 17 создай отдельную пустую базу разработки. Учётной записи нужны права создания схем. Установи драйвер и передай строку подключения через переменную окружения DROPSTORE_DATABASE_URL. Файл .env автоматически не читается.

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m backend.app

При первом запуске каждой схемы данные берутся из соответствующего SQLite-файла, если он найден. Дальнейшей синхронизации нет. Не переключай хранилища при активных заказах.

## Копия одного магазина

Останови сервер и выбери новые имена файлов. Копия содержит данные покупателей и ключи доступа. Храни её в зашифрованном хранилище. Контрольная сумма проверяет целостность, файл остаётся открытым текстом.

    .venv/bin/python -m backend.backup save shop-archive.sqlite .private/archive-01.dsbackup
    .venv/bin/python -m backend.backup restore .private/recovered.sqlite .private/archive-01.dsbackup

Восстановление сверяет все строки и требует нового файла. Для PostgreSQL добавь --postgres и укажи имя схемы drop_archive вместо пути базы, при восстановлении выбери новую схему drop_recovered. Используется DROPSTORE_DATABASE_URL.

## Проверки

Для локальной проверки нагрузки на временной SQLite выполни `.venv/bin/python -m tools.load`.


    .venv/bin/python -B -m unittest discover -s tests -v

Только для изолированной тестовой PostgreSQL задай TEST_DATABASE_URL и запусти ту же команду через .venv/bin/python. Сценарий создаёт и удаляет собственные временные схемы. Без переменной тесты PostgreSQL отмечаются skipped. Проверки CI смотри в [Actions](https://github.com/kencnbbbbb/TGBOT/actions).

[Архитектура](ARCHITECTURE.md) · [Аудит](AUDIT.md) · [Текущее состояние](PROGRESS.md) · [План](ROADMAP.md)
