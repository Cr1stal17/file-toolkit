<img src="icon.png" width="96" align="right" alt="">

# FileToolkit: Файловый набор: дубликаты, переименование, конвертер, мониторинг

Четыре инструмента для работы с файлами в одной программе.

![FileToolkit](docs/screenshot.png)

## Что умеет

- **Поиск дубликатов**: одинаковые файлы (быстрое сравнение по размеру и хешу) и похожие фото, сохранённые в другом размере или формате. Лишние копии можно переместить в отдельную папку или сохранить список в CSV
- **Массовое переименование** по шаблону: `Отпуск_{n:03}`, `{date:%Y-%m-%d}_{name}`, замена по regex, регистр букв. Есть предпросмотр и отмена
- **Конвертер**: картинки (JPG/PNG/WEBP с уменьшением размера), картинки и PDF в один PDF, PDF в картинки, текст или Word, Excel и CSV в обе стороны, Word/Excel/PowerPoint в PDF
- **Мониторинг папок**: сообщает о новых файлах в журнале и в Telegram, может сразу раскладывать их по типам или запускать свою команду. При закрытии окна программа уходит в трей, и мониторинг продолжается

## Возможности интерфейса

- 6 языков: English, Русский, Українська, Deutsch, Español, Français. По умолчанию выбирается язык системы, сменить его можно в меню слева.
- Светлая, тёмная или системная тема.
- История всех операций хранится в локальной базе SQLite.
- Работает на Windows, macOS и Linux.
- Уведомления в Telegram. Укажите токен бота и ID чата в «Настройках» и нажмите «Отправить тест».

  Как получить: в Telegram откройте [@BotFather](https://t.me/BotFather), отправьте `/newbot` и скопируйте токен. Затем напишите своему боту любое сообщение, откройте `https://api.telegram.org/bot<ТОКЕН>/getUpdates` и скопируйте число из `"chat":{"id": ...}`.

## Установка

### Вариант 1. Готовая программа

Скачайте архив для своей системы на странице **Releases** этого репозитория, распакуйте его и запустите `FileToolkit`.

> Windows может показать предупреждение SmartScreen, потому что программа не подписана. Нажмите «Подробнее», затем «Выполнить в любом случае».
> На macOS при первом запуске нажмите на программу правой кнопкой мыши и выберите «Открыть».

### Вариант 2. Из исходников (Python 3.10+)

```bash
git clone https://github.com/Cr1stal17/file-toolkit.git
cd file-toolkit
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py              # окно программы
python app.py --lang en    # сразу на нужном языке
```

> На Linux для окна может понадобиться Tk: `sudo apt install python3-tk`.

## Командная строка

Всё то же самое доступно без окна, например для запуска по расписанию:

```bash
python filetools.py dupes   ~/Photos --photos --move-to ~/Photos_duplicates
python filetools.py rename  ~/Photos --template "Отпуск_{n:03}" --sort date
python filetools.py undo    ~/Photos
python filetools.py convert ~/Docs --to pdf --out ~/PDF
python filetools.py convert scan1.jpg scan2.jpg --to pdf --merge
python filetools.py watch   ~/Downloads --sort --tg-token ТОКЕН --tg-chat ЧАТ
```

> Для Word/Excel/PowerPoint → PDF нужен бесплатный [LibreOffice](https://www.libreoffice.org/) или Microsoft Word (Windows/macOS). Остальные преобразования работают без них.

Справка: `python filetools.py -h`. Язык сообщений задаётся флагом `--lang ru|en|uk|de|es|fr`.

## Где хранятся данные

Настройки, история и настройки Telegram лежат в файле `data.db`:

| Система | Папка |
|---|---|
| Windows | `%APPDATA%\FileToolkit` |
| macOS | `~/Library/Application Support/FileToolkit` |
| Linux | `~/.local/share/filetoolkit` |

Путь можно задать переменной окружения `FILETOOLKIT_DATA`.

## Обновления

Программа сама, не чаще раза в день, проверяет на GitHub, не вышла ли новая версия. Если вышла, она покажет, что нового, и предложит обновиться:
- **Обновить сейчас**: загрузка, проверка целостности (SHA-256), замена и перезапуск. Настройки и данные сохраняются;
- **Позже**: спросит снова при следующей проверке;
- **Пропустить эту версию**: больше не напоминать о ней.

Проверить вручную или отключить автопроверку можно в «Настройках» → «Обновления». Работает и для готовой программы (EXE / .app), и для запуска из исходников (`python app.py`).

### Как выпустить новую версию

1. Внесите изменения и поменяйте номер в `app.py`: `APP_NAME, VERSION = "FileToolkit", "1.6.1"`.
2. Загрузите и поставьте метку версии:
   ```bash
   git commit -am "Что изменилось"
   git push
   git tag v1.6.1 && git push origin v1.6.1
   ```
3. GitHub Actions прогонит тесты, соберёт программу для Windows, macOS и Linux и опубликует выпуск (вкладка **Releases**). Установленные программы сами предложат обновиться.

Метка должна совпадать с версией в `app.py`, иначе сборка остановится с понятной ошибкой.

## Автотесты

```bash
pip install -r requirements-dev.txt
pytest                # на Linux без экрана: xvfb-run -a pytest
```

Тесты проверяют логику программы, все 6 языков и открытие окна. GitHub запускает их сам на Windows, macOS и Linux после каждого пуша (вкладка **Actions**), и перед каждой сборкой EXE.

## Сборка EXE

```bash
pip install pyinstaller
python build.py          # dist/FileToolkit.exe (Windows), dist/FileToolkit.app (macOS), dist/FileToolkit (Linux)
python build.py --cli    # дополнительно консольная версия FileToolkit-cli
```

PyInstaller собирает программу только для той системы, на которой его запускают. Чтобы получить версии для всех трёх систем сразу, используйте GitHub Actions.

## Публикация на GitHub

```bash
git init
git add .
git commit -m "FileToolkit 1.6.0"
git branch -M main
git remote add origin https://github.com/Cr1stal17/file-toolkit.git
git push -u origin main
git tag v1.6.0 && git push origin v1.6.0   # запускает сборку и выпуск
```

После пуша тега GitHub Actions соберёт программу для Windows, macOS и Linux и приложит архивы к релизу. Ход сборки виден на вкладке **Actions**.

## Структура проекта

| Файл | Назначение |
|---|---|
| `app.py` | Окно программы (CustomTkinter) |
| `filetools.py` | Логика и версия для командной строки |
| `gui_common.py` | Общие элементы интерфейса: меню, журнал, история, настройки |
| `db.py` | Локальная база SQLite |
| `i18n.py`, `translations.py` | Языки интерфейса |
| `build.py` | Сборка EXE через PyInstaller |
| `tests/` | Автотесты (pytest) |
| `.github/workflows/tests.yml` | Запуск тестов на трёх системах |
| `.github/workflows/build.yml` | Автосборка для трёх систем |

---

## English

**FileToolkit**: duplicate finder (incl. similar photos), bulk renamer with templates and undo, document/image converter, folder monitor with Telegram alerts.

Interface in 6 languages (EN, RU, UK, DE, ES, FR), light/dark theme, SQLite history, Windows/macOS/Linux.

```bash
pip install -r requirements.txt
python app.py            # GUI
python filetools.py -h       # command line
python build.py          # single-file executable via PyInstaller
```
Push a tag like `v1.0.0` to let GitHub Actions build Windows, macOS and Linux versions and attach them to a release.
