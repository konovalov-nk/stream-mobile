# stream-mobile

Терминальный браузер роликов с Samsung Galaxy S21+ на Arch VM. Камеру настраиваешь через scrcpy; оригинал пишется в память телефона. TUI не распознаёт состояние записи и не пишет видео сам.

## Запуск

Нужны Python 3.10+, `adb` (`android-tools` на Arch) и `scrcpy` для графического зеркала. Сначала спарь телефон через **Для разработчиков → Беспроводная отладка** (`adb pair IP:порт`), затем проверь `adb devices -l`. Для прямого подключения используй адрес из основного экрана беспроводной отладки, а не порт окна спаривания.

Чтобы поставить команду в `~/.local/bin` без `sudo`, из корня репозитория запусти:

```bash
uv tool install .
stream-mobile
```

Если `~/.local/bin` нет в `PATH`, запусти `~/.local/bin/stream-mobile` напрямую или выполни `uv tool update-shell`. Для обновления из репозитория — `uv tool install --reinstall .`, для удаления — `uv tool uninstall stream-mobile`. Без установки из корня репозитория работает `python -m stream_mobile`.

Если телефон один, TUI находит его по ADB/mDNS, объединяет записи по адресу и mDNS-имени и переподключается при смене порта. Он не включает Wireless debugging и не выполняет `adb pair`. Если сервис не виден (`adb mdns services`), проверь Wi‑Fi и включи Wireless debugging на телефоне. Пока компьютер есть в **Paired devices**, спаривать снова не надо.

Если телефонов несколько, укажи `--serial adb-…._adb-tls-connect._tcp` из `adb devices -l` или переменную `STREAM_MOBILE_SERIAL`. `--serial IP:порт` фиксирует адрес вручную (полезно, если mDNS недоступен, но смену порта придётся указывать самому). `phone status` показывает состояние без принудительного переподключения; `phone connect` и TUI могут установить связь.

| Клавиша | Действие |
|---|---|
| `M` | Подключить телефон при необходимости и открыть scrcpy. Если зеркало уже открыто вне TUI, используй то окно. |
| `R` | Один раз нажать Start/Stop. Работает в любой ориентации; проверяй таймер в зеркале. |
| `F` | Обновить список готовых видео в `DCIM/Camera`, например после остановки записи. |
| `↑` / `↓` | Выбрать ролик. |
| `D` | Скачать оригинал в `~/Downloads` без перезаписи. Другая папка: `--downloads` или `STREAM_MOBILE_DOWNLOADS`. |
| `X` | Удалить выбранный файл с телефона только после подтверждения. |
| `Q` | Выйти. |

По строкам и кнопкам можно кликать мышью, если её поддерживает терминал. Для `R` открой штатную Samsung Camera в **Pro Video / Video** и включи **«Клавиши громкости → Снять фото или записать видео»**. Команда не проверяет режим камеры и не утверждает, что запись началась или закончилась.

## CLI без TUI

```bash
stream-mobile phone connect IP:порт
stream-mobile phone status
stream-mobile record
stream-mobile files list
stream-mobile files download ИМЯ.mp4 [ПАПКА]
stream-mobile files delete ИМЯ.mp4
```

Команды используют тот же `--serial` или `STREAM_MOBILE_SERIAL`, что и TUI. Тесты без телефона: `python -m unittest discover -s tests`.

## Продуктовая спека

Снимок `SPEC-CLI` и критериев приёмки хранится в [экспорте Coherence](.coherence/exports/stream-mobile-specs.jsonl). Для нового локального каталога с запущенным Dolt:

```bash
coherence-bootstrap project init --slug stream-mobile
coherence-bootstrap migrate
coherence-bootstrap db import-jsonl --env dev --in .coherence/exports/stream-mobile-specs.jsonl --confirm
```
