# لاگ typi3t

## ۲۰۲۶-۱۲-۰۸ — آغاز پروژه

### انجام‌شده

- ریپوی مستقل `typi3t` ساخته شد: <https://github.com/harazbeton/typi3t>
- سند معماری از پروژهٔ مرجع منتقل و برای typi3t بازنویسی شد (`docs/architecture.md`).
- اسکلت پروژه ساخته شد: `core/`، `clients/`، `protocol/v1/`، `tests/`، `docs/decisions/`.
- `README.md`، `.gitignore`، `.editorconfig` و قالب ADR اضافه شد.
- commit اولیه: `dc79721`

### تصمیم‌ها

- **typi3t از `persian-voice-conversation` مستقل است.** آن پروژه به‌عنوان پیاده‌سازی مرجع و آزمایشگاه باقی می‌ماند.
- رابطهٔ دو پروژه: انتقال انتخابی بهبودها، بدون ادغام خودکار.
- معماری: هستهٔ بدون UI + کلاینت‌های نازک (ویندوز، اندروید IME، افزونهٔ مرورگر، وب دمو).
- تزریق متن سمت کلاینت است، نه هسته.
- دیکته (dictation) از دستیار (assistant) جدا است؛ LLM در دیکته پیش‌فرض خاموش.
- پیشنهاد اولیه: هسته Python، ویندوز Tauri، IPC محلی، رازها در keychain.

### کارهای باقی‌مانده

- [ ] نهایی‌کردن ADR-001 تا ADR-008 در `docs/decisions/`
- [ ] فاز ۰: ساخت بستهٔ `voicecore` و skeleton ماژول‌ها
- [ ] پروتکل v1: JSON Schema + نمونه‌های contract
- [ ] IPC server (named pipe / Unix socket)
- [ ] CLI آزمایشی: WAV → متن
- [ ] تست‌های contract و latency
- [ ] انتخاب مجوز پروژه (ADR-008)

### پرسش‌های باز

- مدل streaming فارسی: محلی، ابری، یا ترکیبی؟
- روش پیش‌فرض تزریق در ویندوز: `SendInput` یا کلیپ‌بورد؟
- آیا مدل‌ها در بستهٔ نصب باشند یا اولین اجرا دانلود شوند؟

---

## ۲۰۲۶-۱۲-۰۸ — فاز ۰ آغاز شد

### تصمیم‌های نهایی‌شده

- ADR-001: هسته Python 3.12+ به‌صورت sidecar.
- ADR-002: named pipe در ویندوز، Unix socket در مک/لینوکس، WebSocket loopback برای مرورگر.
- ADR-003: ASR ترکیبی (batch محلی برای MVP، streaming پشت رابط مشترک).
- ADR-004: کلاینت ویندوز Tauri 2 + helper Rust.
- ADR-005: UIA + SendInput، fallback کلیپ‌بورد، مسدودسازی فیلد حساس.
- ADR-006: رازها فقط در keychain سیستم‌عامل.

### پیاده‌شده

- `pyproject.toml` و پکیج `voicecore`
- پروتکل v1: پیام‌ها، validator، `control.schema.json`، `errors.json` و نمونه‌ها
- خواندن WAV، downmix و resample به 16kHz mono
- نرمال‌سازی فارسی
- بک‌اند `fake` و آداپتر `shenava`
- session دیکتهٔ batch
- پل WebSocket محلی با توکن و بررسی Origin
- CLI: `transcribe` و `serve`
- ۲۶ تست (contract، WAV، متن، session، CLI، IPC) — همه پاس

### باقی‌مانده

- [ ] named pipe / Unix socket
- [ ] اعتبارسنجی رسمی JSON Schema
- [ ] تست latency با WAVهای ثابت
- [ ] اتصال Shenava به مدل واقعی و اندازه‌گیری
- [ ] انتخاب مجوز (ADR-008)

### دستورهای تأیید

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[server]"
python -m unittest discover -s tests -v
python -m voicecore transcribe path\to\audio.wav --backend fake --json
```

---

## ۲۰۲۶-۱۲-۰۸ — تکمیل باقی‌ماندهٔ فاز ۰

### اضافه‌شده

- اعتبارسنجی رسمی پیام‌ها با `jsonschema` (Draft 2020-12) و پیش‌بارگذاری validator در شروع سرور.
- `voicecore/bench.py` و دستور `bench`: اندازه‌گیری p50/p95/min/max با warmup.
- تست‌های `test_schema.py` و `test_bench.py` — مجموع تست‌ها: ۳۱، همه پاس.

### اندازه‌گیری واقعی Shenava (CPU)

| مدت صدا | p50 | p95 | RTF |
|---------|-----|-----|-----|
| ۳٫۵۳s | ۱۳۱۰ms | ۱۴۴۲ms | ۰٫۳۷ |
| ۴٫۸۴s | ۱۰۱۸ms | ۱۱۶۷ms | ۰٫۲۱ |

- رونویسی درست: «سلام این یک آزمایش صدا است».
- خطای شناخته‌شده: «ضربدر» به «ضربج» تبدیل شد — نیاز به آداپتر ITN/اصلاح واژگان.

### باقی‌مانده (منتقل به فاز ۱)

- [ ] named pipe (ویندوز) / Unix socket (مک و لینوکس)
- [ ] تست latency خودکار در CI با WAVهای ثابت
- [ ] آداپتر ITN فارسی برای اصلاح خروجی ASR

### دستورهای تأیید

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m voicecore bench audio.wav --backend shenava --model-dir path\to\shenava --iterations 3
```

---

## ۲۰۲۶-۱۲-۰۸ — فاز ۱: MVP کلاینت ویندوز

### تصمیم اجرایی

Rust و MSVC Build Tools روی دستگاه نصب نیستند؛ بنابراین پوستهٔ Tauri فعلاً قابل build نبود.
MVP فاز ۱ با یک کلاینت بومی پایتون پیاده شد تا مسیر واقعی دیکته کامل شود؛ Tauri بعد از نصب زنجیرهٔ Rust اضافه می‌شود.

### پیاده‌شده (clients/windows)

- `hotkey.py` — هات‌کی سراسری با RegisterHotKey (toggle)
- `capture.py` — ضبط میکروفن با sounddevice، PCM16 mono 16kHz، محدودیت مدت
- `inject.py` — SendInput یونیکد (+ پشتیبانی surrogate)، کلیپ‌بورد با بازگردانی، تشخیص فیلد رمز و secure desktop
- `ipc.py` — کلاینت WebSocket پروتکل v1 (hello → session.start → audio → stop → final)
- `app.py` — ماشین حالت toggle و گزارش وضعیت
- `config.py` — `%APPDATA%\typi3t\client.json`
- `cli.py` — `run`, `once`, `devices`, `inject`, `selftest`, `config`

### تأیید

- ۷۰ تست پاس (۳۹ تست جدید کلاینت) + ۱ تست live.
- تست live تزریق واقعی روی پنجرهٔ Tk: متن «typi3t سلام» درست تایپ شد.
- زنجیرهٔ کامل کلاینت → هستهٔ Shenava با WAV واقعی: «سلام این یک آزمایش صدا است».
- `typi3t-client selftest` همه موارد PASS.
- `typi3t-client run` هات‌کی `ctrl+alt+shift+f12` را ثبت کرد و READY داد.

### محدودیت‌های فعلی

- [ ] overlay/tray و نمایش وضعیت ضبط
- [ ] named pipe به‌جای WebSocket
- [ ] push-to-talk (نیازمند low-level keyboard hook)
- [ ] پوستهٔ Tauri (نیازمند Rust + MSVC)
- [ ] تست میکروفن واقعی به‌صورت خودکار در CI

### دستورهای تأیید

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m voicecore serve --port 8765 --token test --backend shenava --model-dir path\to\shenava
.venv\Scripts\python.exe -m typi3t_client --config path\to\client.json run
```

---

## ۲۰۲۶-۱۲-۰۸ — overlay و tray فاز ۱

### اضافه‌شده

- `overlay.py` — نوار همیشه‌بالا با نقطهٔ وضعیت، زمان ضبط، متن وضعیت و ۱۴ ستون سطح صدا؛ با `WS_EX_NOACTIVATE` فوکوس نمی‌دزدد.
- `controller.py` — صف thread-safe؛ هات‌کی و tray هیچ‌وقت روی پردازش ASR بلاک نمی‌شوند.
- `tray.py` — آیکن tray اختیاری با pystray/Pillow (toggle + خروج).
- سنجش سطح صدا در `capture.py` (`peak_level`, `MicRecorder.level`).
- هات‌کی خروج `ctrl+alt+shift+q` و پرچم‌های `--no-overlay`, `--no-tray`, `--no-quit-hotkey`.
- `DictationApp` حالا `last_status`/`last_text` دارد و وضعیت دقیق‌تر (`done`/`error`) منتشر می‌کند.

### تأیید

- ۸۵ تست پاس + ۲ تست live (تزریق و overlay).
- تست live overlay: حالت‌های recording/processing/done و detail درست اعمال شد.
- smoke واقعی: `run` با overlay+console و overlay+tray هر دو READY و پایدار.

### باقی‌مانده

- [ ] push-to-talk با low-level keyboard hook
- [ ] named pipe به‌جای WebSocket
- [ ] جابه‌جایی overlay و پشتیبانی چند‌مانیتور
- [ ] پوستهٔ Tauri (نیازمند Rust + MSVC)

---

## ۲۰۲۶-۱۲-۰۹ — push-to-talk فاز ۱

### اضافه‌شده

- `KeyboardHookListener` در `hotkey.py` — low-level keyboard hook (`WH_KEYBOARD_LL`) با تشخیص modifier از `GetAsyncKeyState`، فیلتر auto-repeat و خوردن (suppress) خودِ کلید هات‌کی.
- `DictationApp.start()` و `stop()` مستقل از `toggle()`.
- `DictationController.request_start()` / `request_stop()` و پشتیبانی از رهاکردن سریع (stop بلافاصله بعد از start در صف).
- `hotkey_mode` در پیکربندی (`push-to-talk` پیش‌فرض، `toggle` جایگزین) و پرچم `run --mode`.
- گزارش `mode=` در خروجی READY.

### تأیید

- ۹۹ تست پاس (۱۴ تست جدید hotkey/controller/app/config) + ۲ تست live.
- تست واقعی hook با SendInput: `press`/`release` دقیقاً یک بار دریافت شد.
- تست end-to-end واقعی: پنجرهٔ Tk → نگه‌داشتن `ctrl+alt+shift+f10` → ضبط → رهاکردن → تزریق «سلام، این یک تست است.» در فیلد؛ ۳ اجرای متوالی پایدار.
- تست‌های overlay/tray و تزریق قبلی بدون تغییر پاس شدند.

### باقی‌مانده

- [ ] named pipe به‌جای WebSocket
- [ ] جابه‌جایی overlay و پشتیبانی چند‌مانیتور
- [ ] پوستهٔ Tauri (نیازمند Rust + MSVC)
- [ ] آداپتر ITN برای اصلاح خطاهای رایج ASR («ضربج» → «ضربدر»)

---

## ۲۰۲۶-۱۲-۰۹ — تایپ حین حرف‌زدن (streaming)

### تصمیم

- مدل Shenava offline/CTC است و partial کلمه‌به‌کلمه نمی‌دهد؛ پس مسیر «(الف) chunked سمت کلاینت» انتخاب شد، نه افزودن flush/partial به هسته.
- صدا با VAD انرژی‌محور به قطعه‌های مستقل تقسیم می‌شود؛ هر قطعه بلافاصله به هسته می‌رود و متنش تایپ می‌شود؛ رهاکردن کلید فقط دنبالهٔ صدا را تمام می‌کند.
- محدودیت صادقانه: تأخیر = زمان سکوت (پیش‌فرض ۰٫۷s) + زمان inference؛ «هم‌زمانی مطلق» با مدل offline ممکن نیست.

### اضافه‌شده

- `streaming.py` — `SpeechSegmenter` با آستانهٔ RMS، حذف سکوت ابتدا/انتها، حداقل طول، بستن قطعه با سکوت یا `stream_max_seconds`، و `flush()` برای دنباله.
- `capture.py` — `PcmBuffer` thread-safe (`pending`/`discard`/`take`) و `MicRecorder.pending()`/`discard()`/`halt()`؛ بافر دیگر به لیست chunk وابسته نیست.
- `app.py` — مسیر `_start_stream`/`_stop_stream`/`_stream_loop`/`_transcribe_and_type`؛ نخ پس‌زمینهٔ `typi3t-stream`؛ گزارش خطای core/inject؛ `cancel()` که تایپ باقی صدا را متوقف می‌کند.
- `inject.py` — `release_modifiers()`: قبل از هر تزریق، Ctrl/Alt/Shift/Win به‌صورت منطقی رها می‌شوند. دلیل: با نگه‌داشتن modifierها، بسیاری از کنترل‌ها ورودی Unicode را دور می‌ریزند (ریشهٔ باگ «متن تایپ نمی‌شد»).
- `config.py` — `streaming`, `stream_threshold`, `stream_silence_seconds`, `stream_min_seconds`, `stream_max_seconds` + اعتبارسنجی؛ default `streaming=true`.
- `cli.py` — `run --stream/--no-stream`، نمایش تنظیم‌های streaming در `config`، و `stream=on|off` در READY.
- تست‌ها: `tests/test_client_streaming.py` (segmenter/buffer) و `tests/test_client_streaming_app.py` (تایپ قبل از release، halt+flush، خطاها، cancel).

### تأیید

- ۱۲۳ تست پاس (۲ skip: live).
- تست دودی واقعی (میکروفن + هوک + هستهٔ fake + Tk): متن **قبل از رهاکردن کلید** در فیلد ظاهر شد (`typed before release: 'سلام، این یک تست است. '`)، سپس با release دنباله تایپ شد — `STREAMING E2E OK`.

### باقی‌مانده

- [ ] named pipe به‌جای WebSocket
- [ ] جابه‌جایی overlay و پشتیبانی چند‌مانیتور
- [ ] پوستهٔ Tauri (نیازمند Rust + MSVC)
- [ ] آداپتر ITN برای اصلاح خطاهای رایج ASR («ضربج» → «ضربدر»)
- [ ] VAD عصبی (Silero) به‌جای آستانهٔ انرژی برای محیط پرنویز
- [ ] partial واقعی کلمه‌به‌کلمه (نیازمند مدل streaming/online)

---

## ۲۰۲۶-۱۲-۰۹ — پس‌پردازش فارسی، میکروفن پایدار، کلیپ‌بورد ایمن

### تصمیم

- از مقایسه با `nimaone/persian-whisper-flow` (دیکته‌یار) فقط سه ایدهٔ کم‌ریسک گرفته شد؛ هسته/پروتکل/تست‌های خودمان حفظ شد.
- پس‌پردازش در **هسته** انجام می‌شود (نه کلاینت) تا همهٔ کلاینت‌ها یکسان بهره ببرند.
- اعداد تک‌واژه‌ای کوچک (< ۱۰) به‌صورت واژه می‌مانند تا متن طبیعی بماند؛ فقط عبارت‌های چندکلمه‌ای یا مقیاس‌دار (هزار/میلیون) به رقم تبدیل می‌شوند.

### اضافه‌شده

- `core/voicecore/text/fa_post.py`
  - `normalize_numbers()` — «بیست و سه»→`23`، «سی‌وپنج»/«بیستوسه»→`35`/`23`، «هزار و دویست»→`1200`، «سه ممیز چهارده»→`3.14`، «صفر ممیز پنج»→`0.5`؛ ترتیب غلط («سه بیست») و اعداد مستقل («چهار و پنج») ادغام نمی‌شوند.
  - `rejoin_prefixes()` — «می کنم»→«می‌کنم»، «نمی روم»→«نمی‌روم» (فقط واژهٔ کامل؛ «نیمه»/«میز» دست‌نخورده).
  - `post_process()` — ترکیب هر دو.
- `session.py` — `SessionConfig.post_process` (default `True`) و اعمال فقط برای زبان `fa`.
- `server/ipc.py` + `cli.py` — `VoiceServer(fa_post=...)` و پرچم `--no-fa-post` برای `serve` و `transcribe`.
- `capture.py`
  - `InputDevice.host_api` و `key` پایدار («نام [Host API]») در `as_dict`.
  - `find_device(key, index)`، `device_chain()` (کلید → اندیس → همان دستگاه روی Host APIهای دیگر → پیش‌فرض)، `probe_device()`، `detect_best_device()`.
  - `list_input_devices()` اکنون Host API را هم می‌خواند.
- `config.py` — `device_key` + اعتبارسنجی.
- `app.py` — `_open_recorder()` با زنجیرهٔ fallback؛ اگر دستگاه جابه‌جا شده باشد، اندیس/کلید جدید ذخیره می‌شود. سازگار با factoryهای تست که آرگومان نمی‌گیرند (`_accepts_device`).
- `inject.py`
  - `clipboard_text_preserved()` — تشخیص عکس/فایل در کلیپ‌بورد.
  - `paste_text()` تأخیر پیش‌فرض ۰٫۶s و بازیابی فوری در صورت خطای paste.
  - `inject_text(method="clipboard")` اگر کلیپ‌بورد غیرمتنی باشد به `SendInput` برمی‌گردد تا داده از دست نرود.
- `cli.py` — `devices` با Host API/key، دستور `probe [--save]`، `run --device/--device-key`، نمایش `device_key` در `config`.
- تست‌ها: `tests/test_fa_post.py` (۲۱ تست) و `DeviceTests` در `tests/test_client_capture.py`.

### تأیید

- ۱۵۱ تست پاس (۲ skip: live)؛ سه تست جدید کلیپ‌بورد/دستگاه هم پاس شدند.

### باقی‌مانده

- [ ] بنچمارک پنجرهٔ ۳–۴ ثانیه‌ای برای پیش‌نمایش partial در overlay (ادعای RTF≈۰٫۰۴ در ریپوی مرجع با اندازه‌گیری ۰٫۲۱–۰٫۳۷ ما نمی‌خواند)
- [ ] بسته‌بندی PyInstaller onedir + Inno Setup per-user (جایگزین عملی Tauri/Rust)
- [ ] ذخیره/بازیابی کامل کلیپ‌بورد برای فرمت‌های غیرمتنی (فعلاً fallback به SendInput)
- [ ] هات‌وورد/فرمان صوتی و enrollment (فعلاً خارج از محدوده)

---

## ۲۰۲۶-۱۲-۰۹ — پیش‌نمایش زندهٔ overlay + بنچمارک پنجره

### بنچمارک (Shenava Koochik، CPU، ۴ رشته)

سه کلیپ گفتار واقعی، warmup=1، iterations=3:

| پنجره | p50 | p95 | RTF |
|-------|-----|-----|-----|
| ۳٫۲–۳٫۳s | ۳۹۹–۴۱۲ms | ۴۱۴–۶۰۳ms | ۰٫۱۲–۰٫۱۴ |
| ۴٫۰s | ۴۸۸–۴۹۷ms | ۴۹۱–۵۲۸ms | ۰٫۱۲ |
| ۵٫۰s | ۵۹۹–۶۱۰ms | ۶۰۹–۶۲۹ms | ۰٫۱۲ |
| ۶٫۰s | ۶۹۸–۷۶۳ms | ۷۵۶–۸۱۲ms | ۰٫۱۲–۰٫۱۳ |
| ۱۰٫۰s | ۱۱۲۳–۱۲۰۰ms | ۱۱۹۲–۱۵۴۴ms | ۰٫۱۱–۰٫۱۲ |

نتیجه: تیک ۱٫۵s با پنجرهٔ ۴s راحت جا می‌شود؛ ادعای «هر ۸۰۰ms با پنجرهٔ ۱۰s» روی این ماشین ممکن نیست (۱۰s ≈ ۱٫۱–۱٫۵s)، ولی تیک ۲s با پنجرهٔ ۱۰s ممکن است. RTF این ماشین با اعداد قبلی (۰٫۲۱–۰٫۳۷) تفاوت دارد؛ احتمالاً کلیپ/کش متفاوت بوده — عدد معتبر برای تنظیم، همین جدول است.

### اضافه‌شده

- `streaming.py` — `SpeechSegmenter.preview_pcm(max_seconds)`: کپی صدای جملهٔ ناتمام (اختیاری فقط انتهای پنجره) بدون مصرف بافر.
- `config.py` — `preview` (default true)، `preview_interval_seconds=1.5`، `preview_window_seconds=4.0` + اعتبارسنجی.
- `app.py` — `on_partial` callback و `_maybe_preview()`؛ پیش‌نمایش فقط بعد از drain و تایپ قطعه‌های تمام‌شده اجرا می‌شود، هیچ متنی تایپ نمی‌کند، خطایش کش می‌شود (یک‌بار log) و دیکته را متوقف نمی‌کند. با بسته‌شدن قطعه، `on_partial("")` پیش‌نمایش را پاک می‌کند.
- `overlay.py` — متن پیش‌نمایش در حالت recording هم truncate می‌شود.
- `cli.py` — `run --preview/--no-preview`، نمایش preview در READY و `config`، اتصال `on_partial` به overlay.
- تست‌ها: ۳ تست `preview_pcm` + ۲ تست app (نمایش بدون تایپ، خاموش‌بودن)؛ `PassthroughSegmenter` تست هم API جدید را دارد.

### تأیید

- ۱۵۶ تست پاس (۲ skip: live).
- تست دودی واقعی (هستهٔ Shenava + کلیپ ۳٫۴s + app با preview): پیش‌نمایش «من متوجه زبان هندی نمی‌شوم» در حین صحبت نمایش داده شد، هیچ متنی تایپ نشد؛ بعد از stop همان متن یک‌بار تایپ شد.

### باقی‌مانده

- [ ] تست دودی واقعی پیش‌نمایش با میکروفن و overlay روی دسکتاپ
- [ ] بسته‌بندی PyInstaller onedir + Inno Setup per-user
- [ ] partial واقعی/streaming مدل (پیش‌نمایش فعلی re-decode است)

---

## ۲۰۲۶-۱۲-۱۰ — بسته‌بندی ویندوز (PyInstaller onedir + Inno Setup)

### انجام‌شده

- `pyinstaller 6.22.3` در `.venv` و `Inno Setup 6.7.3` (winget) نصب شد (`%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe`).
- `clients/windows/packaging/typi3t.spec`: سه exe در یک onedir —
  - `typi3t-core.exe` (voicecore serve، `collect_all("sherpa_onnx")` + دادهٔ `protocol/v1`)
  - `typi3t-client.exe` (کلاینت، `pystray._win32` و `PIL` از hookها)
  - `typi3t.exe` (لانچر، فقط stdlib)
- نقطه‌های ورود `entry_core.py` / `entry_client.py`: چون PyInstaller اسکریپت را `__main__` می‌سازد، `python -m pkg` و `from .cli import` داخل بسته شکسته بود (`ImportError: attempted relative import`). این دو فایل import مطلق انجام می‌دهند.
- `build.ps1`: build + کپی اختیاری مدل (`-ModelDir`) + کامپایل نصب‌کننده (`-Installer`).
- `typi3t.iss`: نصب per-user در `{localappdata}\Programs\typi3t`، بدون UAC، میان‌بر Start Menu و گزینهٔ Desktop.
- `config.py`: کلید `model_dir` + اعتبارسنجی و نمایش در `config`.
- `launcher.py`: ساخت/خواندن توکن در `client.json`، پیدا کردن مدل (`--model-dir` → config → `%LOCALAPPDATA%\typi3t\models\shenava` → `<app>\models\shenava` → `TYPI3T_MODEL_DIR`)، ارثی‌بردن پورت باز، انتظار تا ۱۲۰s، بستن هسته در پایان.
- `schema.py`: یافتن `protocol/v1` در حالت frozen (`sys._MEIPASS`).
- UTF-8 کنسول: `_enable_utf8_console()` به `voicecore/cli.py` و `launcher.py` اضافه شد (`SetConsoleOutputCP(65001)` در لانچر). بدون آن، `serve --help` و متن فارسی روی کنسول cp1252 کرش می‌کرد (`UnicodeEncodeError`).

### تأیید

- ۱۶۹ تست پاس (۲ skip: live)؛ ۱۳ تست لانچر.
- بیلد موفق: `dist\typi3t` ≈ ۵۴۳MB با مدل (بدون مدل ≈ ۱۰۵MB)، نصب‌کننده `dist\installer\typi3t-setup-0.1.0.exe` ≈ ۴۱۰MB.
- خروجی frozen: `typi3t-core.exe --version` و `typi3t-client.exe --version` → `0.1.0`؛ `serve --help` بدون کرش؛ `transcribe --backend shenava` روی WAV سکوت ≈۷s (بارگذاری مدل + DLLهای sherpa/onnxruntime)؛ `transcribe --backend fake --text "سلام دنیا ۱۲۳"` → «سلام دنیا 123».
- `typi3t.exe --config <temp> --backend fake run --help`: هسته بالا آمد، پورت باز شد، کلاینت اجرا و خارج شد، هسته بسته شد (هیچ پروسه/پورت باقی نماند).

### تصمیم‌ها

- مدل داخل مخزن نیست؛ فقط هنگام build با `-ModelDir` در `dist` کپی می‌شود (نصب‌کنندهٔ نهایی آن را همراه دارد).
- مدل در بستهٔ نصب داخل خود پوشهٔ برنامه است تا «نصب و اجرا» بدون تنظیم مدل کار کند.
- console برای هر سه exe روشن است تا خطاها و لاگ دیده شود؛ حالت بی‌کنسول در فاز بعد.
- امضا (Authenticode) و auto-update به فاز ۵ موکول شد.

### باقی‌مانده

- [ ] تست نصب واقعی روی ویندوز با نصب‌کننده و اجرای دیکته با میکروفن
- [ ] آیکون اختصاصی (فعلاً آیکون پیش‌فرض PyInstaller/Inno)
- [ ] امضای کد و کاهش هشدار SmartScreen
- [ ] نسخهٔ بی‌کنسول + اجرای خودکار در شروع ویندوز (اختیاری)

---

## ۲۰۲۶-۱۲-۱۱ — رفع «هیچ متنی تایپ نمی‌شود» (قطعه‌های کوتاه)

### نشانه

- نصب انجام شد، هات‌کی ضبط را شروع می‌کرد، overlay «در حال ضبط» بود، ولی هیچ متنی تایپ نمی‌شد و کنسول `empty transcript` می‌داد.
- `selftest`، میکروفن، SendInput و مدل جدا سالم بودند؛ `typi3t-client.exe inject "..."` متن را تایپ می‌کرد و هستهٔ frozen روی WAV مرجع متن درست می‌داد.

### علت اصلی

- `SpeechSegmenter` با `silence_seconds=0.7` صدا را به قطعه‌های ۰٫۳۸s و ۰٫۹۲s می‌شکست.
- مدل Shenava CTC برای قطعه‌های کوتاه/کم‌دامنه متن خالی برمی‌گرداند (اندازه‌گیری: ۰٫۴–۰٫۶s → خالی، ۰٫۸s → ناقص، ≥۱٫۲s → متن).
- میکروفن این لپ‌تاپ (Conexant) صدا را تکه‌تکه و کم‌دامنه می‌دهد (peak ≈ ۰٫۰۴–۰٫۱۴)، پس بریدن روی هر ۰٫۷s سکوت، جمله را وسط کلمه قطع می‌کرد.
- نتیجه: هیچ segment معنی‌داری تولید نمی‌شد و `_transcribe_and_type` بی‌صدا برمی‌گشت.

### اصلاح

- `streaming.py`: `normalize_pcm16()` (تقویت تا peak≈۰٫۶ با سقف ۴×) و `pad_pcm16()` (۰٫۲s سکوت در دو سر).
- `app.py`:
  - هر segment قبل از ارسال نرمال و pad می‌شود.
  - اگر رونویسی خالی برگردد، صدا دور ریخته نمی‌شود؛ در `_stream_carry` می‌ماند و به segment بعدی می‌چسبد (سقف ۱۵s).
  - هنگام stop، اگر carry باقی مانده باشد یک‌بار دیگر (بدون نگه‌داشتن) تلاش می‌شود.
- `config.py`: پیش‌فرض‌ها `stream_silence_seconds` ۰٫۷ → ۱٫۲ و `stream_min_seconds` ۰٫۳ → ۰٫۶.
- تست‌ها: ۶ تست کمکی صدا + ۲ تست carry؛ ۱۷۷ تست پاس (۲ skip).

### تأیید

- بازپخش همان صدای ضبط‌شده (۶s، میکروفن واقعی) از مسیر کامل app + هستهٔ Shenava: `status=done`، تایپ «تست می‌شد» در ۰٫۶s.
- قبل از اصلاح، همین صدا `empty_transcript` می‌داد.

### باقی‌مانده

- [ ] تست میدانی با هات‌کی واقعی بعد از نصب نسخهٔ جدید
- [ ] در صورت کیفیت پایین میکروفن: خاموش‌کردن Audio Enhancements یا افزایش Mic Boost در ویندوز

---

## ۲۰۲۶-۱۲-۱۱ — بافر پیوسته، WASAPI و پنجرهٔ تست

### نشانه

- با نگه‌داشتن هات‌کی متنِ ناقص/بی‌ربط تایپ می‌شد (`شته می‌شی`) یا هیچ متنی تایپ نمی‌شد؛ overlay و سطح صدا سالم بودند.
- `diag-rec.wav` (۶s، میکروفن همین لپ‌تاپ) روی هستهٔ واقعی حتی به‌صورت کامل هم متن خالی می‌داد، در حالی که همان مدل روی `in_001e8ef0.wav` (ضبط مرورگر در `voice-conversation`) دقیق بود.

### ریشه‌یابی (با داده)

- مدل/تنظیمات یکی است: `OfflineRecognizer.from_nemo_ctc`، `models/shenava`، `num_threads=4`، `greedy_search`.
- طول صدا مشکل نیست: همان کلیپ درست، ۲× و ۳× پشت‌سرهم (۸٫۴s) هم درست رونویسی شد؛ سکوت ۲s در دو سر هم مشکلی نساخت.
- مشکل صدا/جمع‌آوری است: در `diag-rec.wav` گفتار RMS≈۰٫۰۲–۰٫۰۴ و نویز پس‌زمینهٔ حاوی گفتار دور RMS≈۰٫۰۰۶ است (SNR کم)؛ در کلیپ مرورگر گفتار RMS≈۰٫۰۵–۰٫۱۱ و نویز لبه ≈۰٫۰۰۲ بود.
- آزمایش کنترل‌شده: کلیپ خوب را کوچک + با همان نویز مخلوط کردیم؛ حذف نویز/گین نرم‌افزاری متن را بهتر نکرد چون نویز خودش «گفتار» بود (مدل از نویز «قرار» می‌شنید). راه‌حل نرم‌افزاری نیست؛ میکروفن/فاصله/تقویت ورودی مهم است.
- همچنین `SpeechSegmenter._finish()` قطعه‌های کوتاه‌تر از `min_seconds` را کامل دور می‌ریخت (روی `diag-rec` فقط ۱٫۳۶s + ۰٫۳۲s از ۶s می‌ماند).

### اصلاح

- `streaming.py` — `SegmenterConfig.keep_short=True`: قطعهٔ کوتاه دور ریخته نمی‌شود و در بافر می‌ماند تا به کلمات بعدی بچسبد؛ تست `test_short_speech_is_kept_for_the_next_segment`.
- `app.py` — بافر پیوستهٔ `_stream_buffer`: هر بار **کل صدای جمله** (بدون بریدن) به مدل می‌رود، نه قطعهٔ بریده‌شده؛ متنی که تایپ شود بافر را پاک می‌کند، وگرنه صدا می‌ماند. سقف ۱۵s.
- `app.py` — گیت `stream_min_seconds` (پیش‌فرض ۱٫۵): صداهای کوتاه در میانهٔ صحبت فرستاده نمی‌شوند؛ هنگام رهاکردن کلید یک تلاش نهایی (`final=True`) روی همهٔ بافر.
- `capture.py` — `prefer_wasapi` (پیش‌فرض روشن): ورودی پیش‌فرض WASAPI با `WasapiSettings(auto_convert=True)` باز می‌شود (همان مسیر مرورگر)، با fallback خودکار؛ `MicRecorder.device` دستگاه واقعی باز‌شده را نگه می‌دارد و `host_api`/`device_name` برای عیب‌یابی اضافه شد.
- `config.py`/`cli.py` — `prefer_wasapi`، `stream_min_seconds=1.5`، پرچم `--wasapi/--no-wasapi` روی `run` و `testbox`.
- `testbox.py` — پنجرهٔ تست: نوار سطح صدا، اوج صدا، نام دستگاه/Host API، هشدار «صدا کم است»، پیش‌نمایش، TextBox برای تایپ مستقیم، تیک «تایپ واقعی (SendInput)»، «رونویسی کامل دوباره» (کل ضبط یک‌جا) و «ذخیرهٔ WAV» (`%APPDATA%\typi3t\last-recording.wav`). در push-to-talk به هات‌کی هم گوش می‌دهد.
- `cli.py` — دستور `testbox`؛ `launcher.py` — `typi3t.exe testbox` هم به کلاینت پاس می‌شود.

### تأیید

- ۱۸۰ تست پاس (۲ skip).
- بازپخش کلیپ مرورگر از مسیر کامل app + هستهٔ واقعی: `status=done` و «الان می‌تونی سریع تر بهمون جواب بدی» (۰٫۵s). همان فایل از مسیر قدیمی (قطعه‌های کوتاه) متن خالی می‌داد.
- `testbox` با هستهٔ واقعی: دستگاه «Microphone (Conexant SmartAudio HD) [Windows WASAPI] #9» باز شد؛ ضبط/توقف/نمایش سطح سالم.
- `diag-rec.wav` هنوز ضعیف است (نویز حاوی گفتار)؛ برای قضاوت نهایی باید ضبط تازه با `testbox` و فاصلهٔ نزدیک انجام شود.

### باقی‌مانده

- [ ] تست میدانی با `testbox`: صحبت نزدیک میکروفن و ذخیرهٔ WAV در صورت کیفیت پایین
- [ ] اگر صدا کم بود: بررسی Mic Boost / Audio Enhancements ویندوز یا انتخاب میکروفن دیگر با `probe --save`
- [ ] بازسازی نصب‌کننده با این تغییرات (پس از تأیید تست میدانی)

---

## ۲۰۲۶-۱۲-۱۱ — ریشه‌یابی «صدای کند و نافهم»: باگ استریو در ضبط

### علامت

- هر جمله در `testbox` متن بی‌ربط می‌داد («ش است»، «30 است»).
- WAV ذخیره‌شده برای خود کاربر هم قابل‌فهم نبود.
- همان جمله در مرورگر (همان لپ‌تاپ، همان میکروفن) بی‌عیب تشخیص داده می‌شد.

### آزمایش قطعی

- فایل `last-recording.wav` (۶٫۶۲s) با **نصف‌کردن نمونه‌ها** (`x[::2]`) شد ۳٫۳۱s و متن درست داد: «این یک آزمایش است».
- یعنی داده با **نرخ دو برابر** برچسب ۱۶kHz ذخیره شده بود (گفتار کند و یک اکتاو پایین‌تر).
- تست تُن ۱kHz با `sounddevice`:

| مسیر | نتیجه |
| --- | --- |
| WASAPI shared، `channels=1` (با/بدون auto_convert) | ۵۰۰Hz ❌ |
| MME / DirectSound، تک‌کاناله | ۵۰۰Hz ❌ |
| WASAPI **exclusive**، `channels=1` | ۱۰۰۰Hz ✅ |
| WASAPI shared، `channels=2` | **۱۰۰۰Hz** ✅ |

- فرمت mix دستگاه: ۴۸۰۰۰Hz، ۲ کانال، ۳۲bit. یعنی درایور در حالت shared با استریم تک‌کاناله نرخ را دو برابر تحویل می‌دهد.

### اصلاح

- `capture.py` — تابع `downmix_to_mono(indata, channels)`: میانگین‌گیری نمونه‌های درهم‌تنیدهٔ کانال‌ها به مونوی PCM16 (فقط stdlib).
- `MicRecorder.start()` حالا به ترتیب `(auto_convert, 2)`، `(auto_convert, 1)`، `(None, 2)`، `(None, 1)` را امتحان می‌کند و اولین استریم موفق را نگه می‌دارد؛ `MicRecorder.channels` تعداد کانال باز‌شده را می‌دهد.
- `cli.py` — `selftest` حالا `capture` را هم چک می‌کند و Host API و تعداد کانال را نشان می‌دهد.
- `clients/windows/README.md` — بخش «چرا استریو ضبط می‌شود؟».

### تأیید

- `MicRecorder` با `channels=2`: تُن ۱kHz → **۱۰۰۰Hz** و مدت ضبط درست (۴٫۰۴s).
- پخش کلیپ مرورگر از بلندگو و ضبط با مسیر جدید: همبستگی ۰٫۳۱ و متن «…یک آزمایش صدا…» (اکوی اتاق باقی است).
- ۱۹۰ تست پاس (۲ skip)؛ `selftest: PASS` با `capture: Windows WASAPI, 2 channel(s)`.

### تست میدانی (تأیید نهایی)

`testbox` با میکروفن واقعی (`Microphone (Conexant SmartAudio HD)`) و جملهٔ «این یک آزمایش صدا است»:

- WAV جدید: `rate=16000`، `channels=1`، `dur=6.32s`، `rms=0.0210`، `peak=0.186`.
- طیف: ۵۶٪ انرژی در باند ۵۰۰–۱۵۰۰Hz (باند گفتار)؛ ۴٪ زیر ۸۰Hz.
- مدل: **«این یک آزمایش صدا است.»** ✅

پس مسیر ضبط، نرخ نمونه و رونویسی حالا سالم است؛ نیازی به تقویت/حذف نویز نبود — فقط نرخ دو برابر شده بود.

### باقی‌مانده

- [x] تست میدانی `testbox` با همین اصلاح (صحبت نزدیک میکروفن)
- [x] بازسازی نصب‌کننده: `dist\installer\typi3t-setup-0.1.0.exe` (۴۲۵MB) — سه exe و مدل داخلش
- [ ] نصب نسخهٔ جدید و تست push-to-talk در Notepad (کاربر)
- [ ] اگر باز هم ضعیف بود: بررسی Echo/Noise از سمت اتاق، نه کد

---

## ۲۰۲۶-۱۲-۱۱ — افزودن موتور دوم tinyasr (الهام از Seda)

### انگیزه

پس از بررسی پروژهٔ `akitoohashi29-blip/seda` تصمیم شد فقط **قابلیت‌های مفید** آن
برداشته شود، بدون حذف یا تضعیف موتور/مدل فعلی (Shenava). مدل tinyasr به‌عنوان یک
**backend اختیاری** اضافه شد تا روی صدای واقعی خودمان ارزیابی شود.

### تغییرها

- `core/voicecore/asr/tinyasr.py` — backend جدید با `ctypes` روی `tinyasr.dll`
  (بدون بستهٔ پایتون اضافه)؛ شامل پارس رویدادهای `commit/partial/replace` و
  `TranscriptState`.
- `core/voicecore/asr/__init__.py` — صادر کردن `TinyAsrTranscriber`.
- `core/voicecore/cli.py` — `--backend` حالا `fake | shenava | tinyasr`؛
  پرچم‌های `--tinyasr-dir`، `--beam`، `--langs`، `--threads`. `bench` هم کار می‌کند.
- `clients/windows/typi3t_client/config.py` — فیلدهای `backend`، `tinyasr_dir`،
  `tinyasr_beam`، `tinyasr_langs` با اعتبارسنجی.
- `clients/windows/typi3t_client/cli.py` — `config --backend ... --tinyasr-dir ...`
  برای ذخیرهٔ انتخاب.
- `clients/windows/typi3t_client/launcher.py` — انتخاب backend از CLI یا `client.json`،
  مسیریابی `tinyasr_dir`، انتقال پرچم‌ها به هسته، **single-instance mutex** و
  `--autostart enable|disable|status` (فایل `.cmd` در Startup).
- `scripts/get-tinyasr.ps1` — دانلود قابل‌تکرار DLL + مدل + VAD با بررسی اندازه.
- `clients/windows/packaging/build.ps1` — پارامتر `-TinyAsrDir` (اختیاری؛ پیش‌فرض
  بسته‌بندی نمی‌شود چون GPL-3.0 است).
- `tests/test_asr_tinyasr.py` + تست‌های config/launcher — ۲۱۷ تست.

### اندازه‌گیری روی همین لپ‌تاپ (WAV واقعی ۶٫۳۲s)

| موتور | زمان | متن |
| --- | --- | --- |
| Shenava (greedy) | ~۰٫۵۶s | این یک آزمایش صدا است. |
| tinyasr beam=1 | ~۴٫۴s | این یک آزمایش صدا است. |
| tinyasr beam=4 | ~۳٫۶s | این یک آزمایش صدا است. |

- `langs="fa,en"` روی نمونهٔ فارسی به انگلیسی خراب می‌شد («In yet Osmoisha Sado asked»)،
  پس پیش‌فرض `fa` شد.
- نتیجه: دقت برابر، سرعت Shenava حدود ۶–۸ برابر بهتر → **Shenava پیش‌فرض می‌ماند**.

### مجوز

- tinyasr و `en-fa.tzf` هر دو **GPL-3.0** هستند؛ به‌طور پیش‌فرض در نصب‌کننده
  بسته‌بندی نمی‌شوند. سند `THIRD_PARTY_NOTICES.md` اضافه شد.

### باقی‌مانده

- [ ] تست میدانی tinyasr با هات‌کی واقعی (کاربر)
- [ ] تصمیم دربارهٔ مجوز خود typi3t (فایل LICENSE ندارد)
- [ ] ایدهٔ قرص شیشه‌ای (layered window + Pillow) از `ui.py` seda — هنوز پیاده نشده

---

## ۲۰۲۶-۱۲-۱۲ — قرص شیشه‌ای (pill) و پنجرهٔ تنظیمات

### قرص شیشه‌ای (`pill.py`)

- پنجرهٔ `WS_POPUP + WS_EX_LAYERED | NOACTIVATE | TOOLWINDOW | TOPMOST` با
  `UpdateLayeredWindow` و آلفای per-pixel؛ خروجی BGRA از پیش‌ضرب‌شده با numpy.
- **بلور پس‌زمینه:** یک اسنپ‌شات GDI از همان ناحیه (`BitBlt` + `CAPTUREBLT`)،
  بلور گاوسی (۱۸px) و تیره‌سازی با Pillow (پردهٔ مشکی ۳۵٪ + رنگ پایه ۷۲٪)؛
  اگر ضبط صفحه ممکن نبود، گرادیان تیره جای آن. پردهٔ تیره‌تر باعث شد متن
  پنجرهٔ پشت، از روی pill خوانده نشود.
- **متن فارسی:** چون Pillow این‌جا `raqm` ندارد، متن با GDI (`DrawTextW` +
  `Segoe UI` + `DT_RTLREADING` + `DT_END_ELLIPSIS`) در یک DIB رندر و به‌صورت
  ماسک روی تصویر ترکیب می‌شود؛ شکل‌دهی حروف درست است و متن بلند با «…» کوتاه می‌شود.
- بدون دزدیدن فوکوس: `WM_MOUSEACTIVATE → MA_NOACTIVATE` و
  `WM_NCHITTEST → HTTRANSPARENT`.
- API هم‌شکل با `Overlay` (`show/hide/close/run/state/detail`)؛ تایمر ۵۰ms برای
  سطح صدا و شمارنده، auto-hide برای done/error.
- صفرشدن دسته‌های ctypes (HWND/HDC ۶۴بیتی) تنظیم شد؛ خطای truncation رفع شد.
- `overlay_style` در `client.json` با مقدار پیش‌فرض `pill`؛ گزینهٔ `tk` هنوز هست و
  اگر Pillow/numpy نبود یا ساخت pill شکست خورد، **خودکار** به Tk برمی‌گردد.
- `run --overlay-style {pill,tk}` هم اضافه شد.

### پنجرهٔ تنظیمات (`settings.py`)

- `python -m typi3t_client settings` یا `typi3t.exe settings` (بدون نیاز به هسته و
  بدون قفل single-instance).
- سه زبانه: **موتور و مدل** (Shenava/tinyasr، مسیرها، beam، langs)،
  **دیکته و نمایش** (هات‌کی، حالت، زبان، تزریق، pill/tk، streaming، preview)،
  **میکروفن و سیستم** (لیست دستگاه‌ها، تست ۱ ثانیه‌ای با `probe_device`، WASAPI،
  اجرای خودکار در Startup).
- `config_from_form()` تابع خالص و تست‌پذیر است؛ فقط فیلدهای شناخته‌شده را عوض
  می‌کند و بقیه (token/port/timing) را حفظ می‌کند.
- لانچر مسیر `settings` را بدون بالا آوردن هسته اجرا می‌کند.

### تست

- رندر همهٔ حالت‌ها بدون پنجره بررسی و به PNG تبدیل شد؛ متن فارسی درست شکل می‌گیرد.
- اجرای واقعی pill با `show → recording → done → close` بدون خطا تمام شد.
- باز و بسته کردن پنجرهٔ تنظیمات با ۷ دستگاه میکروفن تست شد.
- **۲۳۷ تست پاس** (۲ skip).

### باقی‌مانده

- [ ] تست میدانی pill همراه دیکتهٔ واقعی (کاربر)
- [x] بیلد دوبارهٔ exe/نصب‌کننده با کد جدید (`dist\installer\typi3t-setup-0.1.0.exe`، ۴۲۵MB با مدل)

---

## ۲۰۲۶-۱۲-۱۲ — دیکشنری جایگزینی و مقایسه با Bayan

### مقایسه با [Bayan](https://github.com/WhoisGray/Bayan)

- Bayan همان موتور TinyASR پین‌شده (`5144cc9`، `en-fa.tzf` + Silero VAD) را دارد که ما
  به‌عنوان backend دوم اضافه کردیم؛ ولی محصولش «کارگاه رونویسی فایل/زیرنویس» است نه دیکته.
- روی `last-recording.wav` هر سه حالت (Shenava، tinyasr beam=4، beam=1) دقیقاً
  «این یک آزمایش صدا است.» دادند → روی نمونهٔ کوتاه تفاوت دقتی ندارند.
- ایده‌های قابل‌برداشت (بدون کپی کد، چون GPL-3.0 است): دیکشنری جایگزینی،
  کپشن صوت سیستم، تایم‌استمپ کلمه، پین/چک هش مدل.

### دیکشنری جایگزینی (`replacements.py`)

- نگاشت «عبارت شنیده‌شده → متن درست» روی متن نهایی، قبل از تزریق؛ در هر سه مسیر
  (دیکتهٔ ساده، استریم، پیش‌نمایش) اعمال می‌شود.
- یک‌گذر با alternation، بلندترین عبارت اول؛ نتیجه آبشاری نیست.
- مرز کلمه با احتساب نیم‌فاصله؛ `ی/ي` و `ک/ك` یکی؛ فاصله ≡ نیم‌فاصله؛ لاتین
  بی‌توجه به بزرگی/کوچکی حروف. مقدار خالی = حذف عبارت (فاصله‌های اضافی جمع می‌شوند).
- اعتبارسنجی: حداکثر ۲۰۰ قاعده، عبارت ۶۴ و متن ۲۰۰ نویسه، بدون newline/NUL.
- `ClientConfig.replacements` (پیش‌فرض `{}`)، نمایش تعداد در `config`، جدول ویرایش در
  تب «دیکته و نمایش» پنجرهٔ تنظیمات (افزودن/حذف/دابل‌کلیک، چیدمان راست‌به‌چپ).
- تست: ۲۱ تست جدید (apply/validation/app/config/settings)؛ **۲۵۸ تست پاس** (۲ skip).

---

## ۲۰۲۶-۱۲-۱۲ — آماده‌سازی برای کلاس درس: صدای سیستم و تفکیک گوینده

### سناریوها

- **کلاس/جلسهٔ آنلاین**: صدای استاد از خروجی سیستم می‌آید؛ ضبط loopback نیاز به میکروفن
  و تحمل نویز اتاق ندارد.
- **کلاس حضوری/پرنویز**: یک میکروفن دور، چند گوینده و همهمه؛ تنظیمات VAD/AGC باید
  محافظه‌کارتر باشد و برای متن نهایی باید گویندهٔ اصلی جدا شود.

### صدای سیستم (`systemaudio.py`)

- `SystemAudioRecorder` با همان رابط `MicRecorder` (`start/pending/discard/stop/halt/cancel/level`)
  روی بستهٔ `soundcard` (WASAPI loopback) — بدون تغییر مسیر پردازش app.
- تبدیل float32 استریو → PCM16 mono با `numpy`؛ بلوک ۲۰ms؛ سقف `max_seconds`؛ خطای دستگاه
  بلافاصله در `start()` بالا می‌آید (نه ضبط سکوت).
- انتخاب خروجی: `system_device` (بخشی از نام) یا بلندگوی پیش‌فرض؛ `probe_loopback` برای
  دکمهٔ تست.
- `capture_source` در config و `ClientConfig`؛ `app._open_recorder` برای منبع سیستمی زنجیرهٔ
  دستگاه میکروفن را طی نمی‌کند.
- وابستگی‌ها: `soundcard` و `numpy` فقط روی ویندوز (`sys_platform == 'win32'`)؛ PyInstaller
  با `collect_all("soundcard")`.
- UI: کمبوی «منبع صدا» در تب «میکروفن و سیستم»؛ انتخاب «صدای سیستم»، لیست میکروفن را
  غیرفعال و تست را روی loopback انجام می‌دهد.

### پروفایل محیط (`profiles.py`)

- `profile: normal|classroom`؛ `tunings_for(config)` اعداد مؤثر را می‌دهد.
- `classroom`: آستانهٔ VAD ≤۰٫۰۱۲، مکث ≥۱٫۸s، حداقل قطعه ≥۲s، پنجرهٔ پیش‌نمایش ≥۶s،
  AGC هدف ۰٫۱۲ و گین تا ۱۲×.
- مقادیر دستی سخت‌گیرانه‌تر همیشه برنده‌اند (min/max، نه override کور).
- `app.py` همهٔ این اعداد را از `tunings_for` می‌گیرد (segmenter، گیت طول، preview، AGC).

### تفکیک گوینده (`core/voicecore/diarize.py` + `lecture.py`)

- sherpa-onnx `OfflineSpeakerDiarization` (pyannote segmentation-3.0 + CAM++ 16k) و
  `SpeakerEmbeddingExtractor` برای voice-print.
- `merge_turns`: چسباندن نوبت‌های هم‌گوینده با فاصلهٔ <۰٫۸s، حذف «آها»ی کوتاه بین دو
  نوبت یک گوینده، و ادغام دوبارهٔ نتیجه.
- `transcribe --diarize [--speaker N|most] [--speaker-ref sample.wav] [--json|--plain]`
  با برچسب `[mm:ss–mm:ss] گوینده N:`.
- `--speaker-ref`: voice-print از نمونه + شباهت کسینوسی با طولانی‌ترین نوبت هر گوینده.
- مدل‌ها با `scripts/get-diarization-models.ps1` (~۳۳MB؛ HF برای segmentation چون
  bsdtar ویندوز bzip2 ندارد)؛ `build.ps1` در صورت وجود، خودکار در `dist` و نصب‌کننده می‌گذارد.
- `launcher.py`: `typi3t transcribe ...` و `typi3t bench ...` مستقیم به هسته پاس می‌شوند
  (بدون single-instance guard و بدون بالا آوردن سرور).

### اصلاح لانچر

- `client_command` فقط `run`/`testbox`/`settings` را می‌شناخت؛ بقیهٔ زیردستورها
  (`once`، `devices`، `probe`، `inject`، `selftest`، `config`) به‌عنوان آرگومان `run`
  رد می‌شدند و خطای «unrecognized arguments» می‌دادند. حالا فهرست کامل است.
- `settings`، `config`، `devices`، `probe` و `inject` بدون بالا آوردن هسته/مدل و بدون
  single-instance اجرا می‌شوند؛ `selftest` مثل `run` هسته را بالا می‌آورد چون به آن ping می‌زند.
- `selftest` حالا «system audio» را هم گزارش می‌کند (تعداد خروجی‌های loopback).
- منوی tray یک آیتم «تنظیمات…» گرفت که همان `typi3t-client … settings` را در
  پروسهٔ جدا اجرا می‌کند (قبلاً هیچ راهی از داخل برنامه به تنظیمات نبود).
- نصب‌کننده میان‌بر «تنظیمات typi3t» را در منوی Start می‌سازد.

### تأیید

- **۳۰۴ تست پاس** (۲ skip؛ ۴۶ تست جدید: profiles، systemaudio، diarize/lecture، config،
  settings، app، cli، launcher).
- دیاریزیشن واقعی روی `last-recording.wav`: یک گوینده، یک نوبت، `[00:00–00:04] گوینده 1`
  با Shenava («این یک آزمایش صدا است») و fake؛ `--speaker-ref` شباهت ۰٫۹۷ داد.
- `float_frames_to_pcm16` روی استریو/مونو/کلیپینگ و recorder با soundcard تقلبی تست شد؛
  ضبط واقعی loopback (پخش ۴۸k/۱۶k) قبلاً دستی تأیید شده بود.
- پنجرهٔ تنظیمات: کمبوهای منبع/پروفایل، غیرفعال‌شدن دستگاه در حالت سیستم، ذخیرهٔ مقادیر.

### محدودیت‌ها

- loopback صدای همهٔ برنامه‌ها را می‌گیرد (اعلان/موسیقی هم)؛ در جلسهٔ رسمی اعلان‌ها خاموش.
- دیاریزیشن صدا را جدا نمی‌کند؛ اگر دو نفر هم‌زمان حرف بزنند، یک قطعه می‌مانند.
- `soundcard` روی برخی درایورها/خروجی‌های غیرفعال خطا می‌دهد؛ `system_device` یا خروجی
  پیش‌فرض را عوض کن.
- برای کلاس حضوری، میکروفن یقه‌ای بی‌سیم مؤثرتر از هر تنظیم نرم‌افزاری است.

### باقی‌مانده

- [ ] تست میدانی loopback با یک جلسهٔ واقعی (کاربر)
- [ ] تست `--speaker-ref` روی ضبط واقعی با دو گوینده
- [x] بیلد/نصب‌کنندهٔ تازه با مدل‌های دیاریزیشن: `dist\typi3t` = ۵۷۸MB،
  `dist\installer\typi3t-setup-0.1.0.exe` = ۴۵۶٫۸MB
- [x] تست exe فریز‌شده: `selftest` همه PASS (شامل `system audio` = ۱ loopback)،
  `transcribe --diarize` → `[00:00–00:04] گوینده 1: ...`، `--speaker-ref` شباهت ۰٫۹۷

## ۲۰۲۶-۱۲-۱۳ — پوستهٔ وب محلی: خانه، مدل‌ها و تنظیمات

### معماری

- پوستهٔ مدرن (شبیه Walkie، RTL) یک وب‌اپ بدون build و بدون CDN است: HTML/CSS/JS
  در `typi3t_client/webui/assets/`. فونت Vazirmatn (woff2، OFL) باندل شده است.
- `webui/server.py`: سرور `ThreadingHTTPServer` روی `127.0.0.1` با پورت ephemeral.
  اولین بار توکن تصادفی در query می‌آید، بعد کوکی `HttpOnly; SameSite=Strict`.
  بدون توکن نه API و نه asset سرو می‌شود (`403`/`401`)؛ هدر CORS وجود ندارد.
- پنجره با `msedge.exe --app` (یا Chrome) و `--user-data-dir` اختصاصی در
  `%APPDATA%\typi3t\webprofile`؛ اگر هیچ مرورگری نبود، مرورگر پیش‌فرض.
  اندازه/جای پنجره از work area ویندوز (بدون taskbar) حساب می‌شود تا نوار ذخیره
  پایین صفحه بیرون نماند.
- بستن پنجره → `pagehide` + `sendBeacon` به `/api/close` (بدنهٔ غیر JSON هم قبول
  می‌شود) و خروج با مهلت ۱۰ ثانیه؛ idle timeout ۳۰ دقیقه برای ترک بی‌خبر.
- `pagehide` و `close` فقط با توکن معتبر: صفحهٔ تزریق‌شده از سایت دیگر نمی‌تواند
  پنجره را ببندد.

### تنظیمات

- JSON مرورگر با `form_from_payload` به همان دیکشنری فرم Tk تبدیل می‌شود، بعد
  `config_from_form` اعتبارسنجی و `client.json` را می‌نویسد؛ یعنی Tk و وب دقیقاً
  یک مسیر اعتبارسنجی دارند (هات‌کی، device، hotkey_mode، جایگزینی‌ها…).
- صفحه‌ها: **دیکته** (خلاصهٔ وضعیت + هات‌کی)، **مدل‌ها** (Shenava/tinyasr/diarization،
  اندازه، باز کردن پوشه)، **تنظیمات** (موتور/مسیرها/beam، هات‌کی و ضبط کلید، تزریق،
  نمای روی صفحه، منبع صدا و انتخاب دستگاه + تست ۱ ثانیه‌ای، پیش‌نمایش/streaming،
  اجرای خودکار در ویندوز، دیکشنری جایگزینی).
- ضبط هات‌کی سمت مرورگر: modifier اجباری است (مطابق `parse_hotkey`).
- انتخاب پوشه با دیالوگ بومی (`SHBrowseForFolderW`) از سرور؛ فایل‌ها از راه
  `/assets/` با محدودسازی `relative_to` سرو می‌شوند (path traversal تست شده).
- اگر سرور بالا نیاید یا مرورگری نبود، `settings` به پنجرهٔ Tk برمی‌گردد؛
  `settings --tk` هم برای انتخاب دستی همان Tk است. `ui --page <page>` پوسته را
  مستقیم روی صفحهٔ دلخواه باز می‌کند.
- `launcher.py`: `ui` به فهرست زیردستورهای کلاینت و `CLIENT_STANDALONE` اضافه شد
  (بدون هسته/مدل و بدون single-instance guard).

### بسته‌بندی

- `typi3t.spec` پوشهٔ `webui/assets` را در `typi3t_client/webui/assets` می‌ریزد؛
  `pyproject.toml` هم `typi3t_client.webui` و package-data را اضافه کرد.
- مجوز فونت Vazirmatn و متن OFL در `webui/assets/fonts/OFL.txt` و
  `THIRD_PARTY_NOTICES.md` ثبت شد.
- مسیر مدل در حالت frozen اول `exe/models/...` بعد `%LOCALAPPDATA%\Programs\typi3t\models`
  را امتحان می‌کند تا در نصب واقعی مسیر درست پیشنهاد شود.

### تأیید

- **۳۲۰ تست پاس** (۲ skip؛ ۱۶ تست جدید در `tests/test_webui.py`: توکن ۴۰۱/۴۰۳،
  سیاست کوکی، ماسک‌شدن token هسته، ذخیره/خطای هات‌کی، devices/models/check،
  path traversal، close با بدنهٔ beacon، اندازهٔ پنجره).
- تست واقعی در Edge و مرورگر داخلی: بارگذاری config، ذخیرهٔ هات‌کی معتبر، رد
  `f9` با پیام modifier، افزودن/ذخیرهٔ قاعدهٔ دیکشنری، غیرفعال‌شدن دستگاه در
  «صدای سیستم»، ضبط کلید، صفحهٔ مدل‌ها و ناوبری.

### باقی‌مانده

- [ ] Studio: آپلود صوت (WebSocket تکه‌تکه)، ویرایش و ذخیرهٔ متن (srt/txt/json).
- [ ] ترجمه: provider آنلاین سازگار OpenAI/Ollama + آفلاین اختیاری، TTS با SAPI.
- [ ] بازبینی بصری وردپرس پنجرهٔ `--app` (ارتفاع/اسکرول) روی نمایشگرهای مختلف.

---

## ۲۰۲۶-۱۲-۱۴ - استودیو و برش زمانی

### تصمیم‌ها

- برش روی مکث در خود هسته (`core/voicecore/segments.py`) انجام می‌شود، نه با
  تکیه بر diarization: `transcribe --timestamps --json` لیست `{start,end,text}`
  می‌دهد و هر مکث (پیش‌فرض ۰٫۶ ثانیه) یک قطعه را می‌بندد؛ طول هر قطعه با
  `--max-segment` (۱۸ ثانیه) محدود می‌شود. `--timestamps` با
  `--diarize/--speaker/--speaker-ref` ترکیب نمی‌شود و با کد ۲ رد می‌شود.
- رونویسی Studio همیشه از طریق subprocess هسته است (`typi3t-core transcribe` یا
  `python -m voicecore`) چون `voicecore` داخل exe کلاینت نیست. همان
  backend/model_dir/tinyasr از `client.json` به هسته پاس داده می‌شود.
- آپلود streaming با `Content-Length` و سقف ۱ گیگابایت (جدا از
  `MAX_BODY_BYTES=2MB` بقیهٔ API)؛ نام نمایشی sanitize می‌شود و نام فایل روی دیسک
  یک id تصادفی است تا تداخل/possible traversal نباشد.
- خروجی TXT/SRT/JSON سمت سرور ساخته می‌شود (زمان‌ها از UI می‌آیند) و Save As با
  دیالوگ بومی `GetSaveFileNameW` است؛ در تست‌ها این تابع mock می‌شود.
- تاریخچه در `%APPDATA%\typi3t\studio\history.json` با سقف ۲۵ job؛ فایل صوتی هر
  job در `studio\audio`. jobهایی که هنگام بسته‌شدن در حالت running بوده‌اند بعد
  از restart با وضعیت error و پیام روشن برمی‌گردند.

### تغییرها

- `core/voicecore/segments.py`: `SegmentOptions`، `SpeechSpan`، `split_speech`
  (RMS پنجره‌ای، ادغام burst کوتاه، split اجباری قطعهٔ بلند).
- `core/voicecore/cli.py`: `--timestamps`، `--silence`، `--threshold`،
  `--max-segment`؛ خروجی JSON یا خطوط `[mm:ss–mm:ss]`.
- `webui/studio.py`: store، اعتبارسنجی WAV/ffmpeg، خروجی‌ها، worker thread،
  cancel با terminate، payload/summary/history.
- `webui/dialogs.py`: `save_file` بومی برای خروجی.
- `server.py`: `/api/studio/upload` (streamed)، `transcribe`، `cancel`، `delete`،
  `history`، `job`، `save`، `audio` (Range/206)؛ `MAX_UPLOAD_BYTES`.
- UI استودیو: drag&drop، progress، گزینهٔ تفکیک گوینده، ادیتور قطعه‌ای با seek و
  هایلایت، شمارش قطعه/واژه، نمای «متن یکجا»، خروجی، تاریخچه، `Esc` = لغو.
- رفع باگ reload: هر بارگذاری صفحه یک «نسل» در کوکی `typi3t_page` می‌گیرد و
  beacon کهنه سرور را نمی‌بندد؛ `touch()` همان pending close را لغو می‌کند.
  همچنین `[hidden]{display:none!important}` تا کلاس‌های `display:flex/grid`
  بخش‌های مخفی استودیو را نشان ندهند.
- صفحهٔ `page-studio` از حالت «به‌زودی» درآمد و دکمهٔ «برو به استودیو» در خانه
  فعال شد؛ `PAGES` همان قبلی است و `ui --page studio` کار می‌کند.

### تأیید

- **۳۴۳ تست پاس** (۲ skip). ۲۳ تست جدید در `tests/test_studio.py` (برش و
  CLI، خروجی txt/srt/json، safe_name، store/history، parse، آپلود/رد پسوند،
  Range، رونویسی با backend=fake، save با mock دیالوگ، delete) و یک تست epoch
  در `tests/test_webui.py`.
- تست واقعی مرورگر (Edge/Chromium داخلی): آپلود WAV، رونویسی fake با ۲ قطعه،
  پخش و seek روی قطعه، نمای متن یکجا، تاریخچه و reload بدون بسته‌شدن سرور.
- Save As بومی، ffmpeg و exe نصب‌شده را کاربر دستی تست می‌کند.

### باقی‌مانده

- [ ] ترجمهٔ متن/صدا: provider سازگار OpenAI/Ollama + آفلاین اختیاری، TTS با SAPI.
- [ ] فیچرهای پیشنهادی از Walkie (بدون کپی کد GPL): هات‌کی تک‌کلید/F-key و
      ماوس، تاریخچهٔ دیکته، snippet، AI polish اختیاری، tinylid.
- [ ] جست‌وجو در تاریخچهٔ Studio و خروجی دسته‌ای.

---

## ۲۰۲۶-۱۲-۱۴ - ترجمه و TTS

### تصمیم‌ها

- provider-agnostic: هر سرویسی که `POST /v1/chat/completions` دارد (OpenAI یا
  gateway سازگار، Ollama محلی، یا سرویس سفارشی). `ollama` بدون کلید کار می‌کند و
  برای متن حساس انتخاب پیشنهادی است.
- متن‌های بلند روی پاراگراف و بعد جمله شکسته می‌شوند (`chunk_text`، سقف ۳۵۰۰
  نویسه در هر درخواست، کل ورودی ۵۰٬۰۰۰ نویسه) و پاسخ‌ها با یک خط خالی به هم
  می‌چسبند.
- کلید API در Windows Credential Manager (`typi3t/translate-api-key`)، نه در
  JSON؛ `translate.json` فقط provider/base_url/model/زبان/صدا/تایم‌اوت دارد.
- TTS با SAPI ویندوز از طریق PowerShell (بدون پکیج جدید). خروجی WAV در
  `%APPDATA%\typi3t\tts` و فقط ۸ فایل آخر می‌ماند.
- endpointهای جدید: `GET /api/translate/settings` (بدون کلید)،
  `POST settings/run/test/voices/tts` و `GET /api/translate/audio` با اعتبارسنجی
  id (`hex12.wav`) و پشتیبانی Range؛ مسیر `_serve_media` بین Studio و TTS مشترک شد.
- دکمهٔ «ترجمه» در استودیو متن نهایی را در `sessionStorage` می‌گذارد و صفحهٔ
  ترجمه همان را بار می‌کند؛ زبان‌ها در سرور به‌خاطر سپرده می‌شوند.
- UI شبیه Google Translate: دو پنل، انتخاب زبان، جابه‌جایی، `Ctrl+Enter`، کپی،
  شمارش نویسه/واژه و `Esc` برای توقف پخش. پنل provider جمع‌شو است تا صفحه شلوغ نباشد.

### تأیید

- **۳۷۵ تست پاس** (۳ skip). ۳۲ تست جدید در `tests/test_translate.py`: chunking،
  اعتبارسنجی تنظیمات، store/corrupt file، ترجمهٔ واقعی با fake provider
  (چند chunk، 401/404/timeout، نبود کلید)، Credential Manager، TTS واقعی SAPI،
  endpointهای وب، Range و رد traversal.
- تست دستی provider واقعی/Ollama، صدای نصب‌شده و exe نصب‌شده با کاربر است.

### باقی‌مانده

- [ ] ترجمهٔ فایل صوتی مستقیم (صدا → استودیو → ترجمه) و زیرنویس SRT ترجمه‌شده.
- [ ] مدل ترجمهٔ آفلاین اختیاری (OPUS-MT/NLLB) برای کسانی که به هیچ سرویسی وصل نمی‌شوند.
- [ ] فیچرهای پیشنهادی از Walkie (بدون کپی کد GPL): هات‌کی تک‌کلید/F-key و
      ماوس، تاریخچهٔ دیکته، snippet، AI polish اختیاری، tinylid.
- [ ] جست‌وجو در تاریخچهٔ Studio و خروجی دسته‌ای.

---

## ۲۰۲۶-۱۲-۱۴ - TTS چندموتوره (Piper + tiny-ava)

### تصمیم‌ها

- چهارچوب موتورها در `webui/tts.py`: `sapi` (موجود)، `piper` و `ava` با یک تابع
  مشترک `synthesize(text, target, engine, voice, speed)` و `engine_status()` برای
  صفحه/تنظیمات.
- مدل‌ها در `%APPDATA%\typi3t\tts` (override: `TYPI3T_TTS_DIR`). هیچ وزنی در گیت یا
  نصب‌کننده نیست؛ فقط با دکمهٔ «نصب» دانلود می‌شود (`install_engine` +
  `/api/translate/tts/install`).
- **Piper** با باینری رسمی MIT (`piper_windows_amd64.zip`) در subprocess، نه پکیج
  PyPI (GPL). صدای پیش‌فرض `fa_IR-gyro-medium`.
  - کشف شد `fa_IR-amir-medium` در `phoneme_id_map` دایفتانگ چندنویسه‌ای دارد
    (`aɪ`, `aʊ`, `eɪ`, ...) و باینری MIT نمی‌تواند ایندکس کند؛ پس صداهایی با کلید
    چندنویسه‌ای از فهرست پنهان می‌شوند (`piper_voices` فیلتر می‌کند،
    `PIPER_SAFE_VOICES` در کاتالوگ). صدای amir در تست واقعی «خطای ایندکس» داد.
- **tiny-ava** در `webui/ava_tts.py` پورت Python از `demo/worker.js`: نرمال‌سازی
  فارسی/عربی، split جمله (سقف ۹۵ نویسه، شکستن روی ویرگول)، BYT5 G2P greedy با
  کش session، تبدیل repr1 به IPA + stress، lexicon انگلیسی با fallback قاعده‌ای و
  خواندن حروف، اجرای `tiny-ava-v2.onnx` (24kHz) و نمونه‌سازی تا peak 0.99 با
  ۰٫۱۰ ثانیه سکوت بین جمله‌ها.
- تنظیمات ترجمه `tts_engine`/`tts_speed` گرفت (`voice` قبلی حفظ شد و برای SAPI
  همان نام صداست). سرعت ۰٫۵ تا ۲٫۰ محدود می‌شود؛ برای Piper به `length_scale`
  معکوس و برای ava به ورودی `speed` مدل می‌رود.
- `onnxruntime` به extra `tts` و به PyInstaller (`collect_all` + hidden import)
  اضافه شد تا tiny-ava در exe هم کار کند.

### تأیید

- **۳۸۹ تست پاس** (۳ skip)؛ ۱۴ تست جدید در `tests/test_tts.py` (نرمال‌سازی، split،
  stress/ezafe، فیلتر صدای ناسازگار، دستور Piper و `length_scale`، دلیگیت SAPI،
  گزارش فایل‌های گم‌شده).
- تست واقعی روی مدل‌های دانلودشده: tiny-ava («سلام، این یک آزمون صدا است.») →
  WAV 24kHz، ۲٫۴۲ ثانیه در ۲٫۶ ثانیه؛ Piper با `fa_IR-gyro-medium` → WAV 22.05kHz،
  ۱٫۸۶ ثانیه.
- تست انتها-به-انتها روی `WebShell` واقعی: `/api/translate/voices` هر سه موتور را
  برمی‌گرداند و `/api/translate/tts` برای ava و piper فایل RIFF می‌سازد. SAPI
  ویندوز صدای فارسی ندارد؛ حالا به‌جای خطای مبهم، پیام «از Piper یا tiny-ava
  استفاده کن» برمی‌گرداند.
- `node --check` روی `app.js` بدون خطا.

### باقی‌مانده

- [ ] تست دستی صفحهٔ ترجمه با هر سه موتور توسط کاربر (پخش در Edge/WebView2).
- [ ] دانلود بقیه صداهای Piper از UI و نشانگر پیشرفت دانلود (فعلاً فقط busy).
- [ ] tinylid و فیچرهای دیکته (هات‌کی تک‌کلید، Esc، تاریخچه، snippet، AI polish).

---

## ۲۰۲۶-۱۲-۱۴ - فیچرهای دیکته (Walkie-inspired)

### تصمیم‌ها

- **هات‌کی تک‌کلیدی:** `parse_hotkey` حالا کلیدهای `F1`–`F24` را بدون Modifier
  می‌پذیرد (`_is_function_key`)؛ حروف/اعداد تنها همچنان رد می‌شوند. UI فاینگر
  هم همین قاعده را دارد.
- **Esc برای لغو:** listener «esc» فقط وقتی `ui_state == "recording"` است ثبت
  می‌شود (`HotkeyListener(..., allow_bare=True, hotkey_id=0x545A)`) و بعد از
  ضبط آزاد می‌شود؛ پس Esc برنامه‌های دیگر سالم می‌ماند. `DictationController`
  دستور `cancel` و متد `request_cancel()` گرفت که `app.cancel()` را صدا می‌زند و
  هیچ متنی تایپ نمی‌کند. با `cancel_on_escape=false` کامل خاموش می‌شود.
- **تاریخچهٔ دیکته:** `history.py` فایل `dictation-history.json` را با قفل
  thread-safe و نوشتن atomic (tmp + replace) مدیریت می‌کند؛ سقف ۵۰، هر متن حداکثر
  ۴۰۰۰ نویسه، override با `TYPI3T_HISTORY`. daemon در `on_result` فقط برای
  `status == "done"` می‌نویسد. endpointها: `GET /api/history`،
  `POST /api/history/delete`، `POST /api/history/clear`.
- **AI polish اختیاری:** `webui/polish.py` با `complete_text` همان provider ترجمه
  کار می‌کند، دستور پیش‌فرض فقط نگارش/نقطه‌گذاری است، خطای provider باعث تایپ متن
  خام می‌شود. `config.polish` + `polish_prompt` در تنظیمات؛ در `cli.py` برای این
  حالت `streaming` خاموش می‌شود چون به متن کامل نیاز دارد. متن اصلاح‌شده همان است
  که تایپ و در تاریخچه ثبت می‌شود.
- **پوسته:** سوییچ‌های Esc/history/polish و textarea دستور در تنظیمات؛ کارت
  تاریخچه در صفحهٔ خانه با کپی/حذف/پاک‌کردن و تازه‌سازی هنگام برگشت فوکوس.
  `webui/__init__.py` lazy ماند تا daemon بدون `http.server` از polish استفاده کند.

### تأیید

- **۴۱۳ تست پاس** (۳ skip). تست‌های جدید: `tests/test_history.py` (ترتیب، سقف،
  حذف/پاک‌کردن، فایل خراب، override محیط، ورودی‌های معیوب)، `tests/test_polish.py`
  (متن خالی/بلند، مدل نبود، دستور پیش‌فرض/سفارشی، خطای provider، نتیجهٔ خالی)،
  F-key و `allow_bare` در `test_client_hotkey.py`، `request_cancel` در
  `test_client_controller.py`، و endpointها/فیلدهای جدید در `test_webui.py`.
- `py_compile` روی فایل‌های تغییریافته و `node --check` روی `app.js` بدون خطا.

### باقی‌مانده

- [ ] snippet (جایگزینی عبارت کوتاه با متن بلند) و tinylid (نیازمند باینری Rust).
- [ ] تست دستی کاربر: Esc در حین ضبط، هات‌کی F-key، کارت تاریخچه، polish با
      provider واقعی، و بیلد/نصب‌کنندهٔ جدید.




