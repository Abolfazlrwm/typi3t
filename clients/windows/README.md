# کلاینت ویندوز typi3t

کلاینت بومی ویندوز برای فاز ۱: هات‌کی سراسری **push-to-talk** (نگه‌داشتن = ضبط، رهاکردن = تایپ)، ضبط میکروفن، ارسال به هسته، تزریق متن با `SendInput` و **overlay شیشه‌ای وضعیت**.

> وضعیت: **MVP کارکننده** — مسیر کامل میکروفن → Shenava → تزریق + overlay/tray + push-to-talk تست شده است.

## نصب

```powershell
cd C:\path\to\typi3t
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[server]"
pip install -e "clients\windows[ui]"   # [ui] فقط برای tray لازم است
```

## پیکربندی

فایل پیش‌فرض: `%APPDATA%\typi3t\client.json`

```powershell
python -m typi3t_client config --init     # ساخت فایل پیش‌فرض
python -m typi3t_client config            # نمایش مقدارها
python -m typi3t_client settings          # پنجرهٔ گرافیکی تنظیمات
```

```json
{
  "host": "127.0.0.1",
  "port": 8765,
  "token": "test",
  "hotkey": "ctrl+alt+space",
  "hotkey_mode": "push-to-talk",
  "language": "fa",
  "sample_rate": 16000,
  "device": null,
  "device_key": null,
  "prefer_wasapi": true,
  "capture_source": "microphone",
  "system_device": null,
  "profile": "normal",
  "model_dir": null,
  "backend": "shenava",
  "tinyasr_dir": null,
  "tinyasr_beam": 4,
  "tinyasr_langs": "fa",
  "inject_method": "sendinput",
  "overlay_style": "pill",
  "replacements": {},
  "max_seconds": 120.0,
  "show_partial": false,
  "streaming": true,
  "stream_threshold": 0.02,
  "stream_silence_seconds": 1.2,
  "stream_min_seconds": 1.5,
  "stream_max_seconds": 10.0,
  "preview": true,
  "preview_interval_seconds": 1.5,
  "preview_window_seconds": 4.0
}
```

> گزینه‌های `--config` باید **قبل** از نام دستور بیایند: `python -m typi3t_client --config path run`

## دیکشنری جایگزینی

موتورها اسم برندها و اصطلاحات داخلی را نمی‌شناسند. `replacements` یک نگاشت
«عبارت اشتباه → متن درست» است که روی متن نهایی، **قبل از تزریق** اعمال می‌شود:

```json
"replacements": {
  "چت جی پی تی": "ChatGPT",
  "وی اس کد": "VS Code",
  "آوا وب": "AvAweb"
}
```

- فقط **کل عبارت** جایگزین می‌شود؛ «سی» داخل «سیب» دست نمی‌خورد.
- `ی/ي` و `ک/ك` یکی گرفته می‌شوند و فاصله با نیم‌فاصله هم می‌خواند.
- عبارت بلندتر اول اعمال می‌شود و جایگزینی‌ها آبشاری نیستند (یک‌بار، یک‌گذر).
- مقدار خالی یعنی حذف عبارت (برای پرکننده‌ها مثل «امم»).
- سقف ۲۰۰ قاعده، هر عبارت حداکثر ۶۴ و متن جایگزین ۲۰۰ نویسه.
- در پنجرهٔ تنظیمات، تب «دیکته و نمایش» جدول ویرایش دارد (افزودن/حذف/دابل‌کلیک برای ویرایش).

## صدای سیستم (کلاس/جلسهٔ آنلاین)

با `capture_source: "system"` کلاینت به‌جای میکروفن، خروجی بلندگوها را با
WASAPI loopback ضبط می‌کند. صدای استاد در جلسهٔ آنلاین از سیستم می‌آید، پس
نویز اتاق و صدای دانشجوها اصلاً وارد نمی‌شود.

```json
"capture_source": "system",
"system_device": null,          // null = بلندگوی پیش‌فرض؛ یا بخشی از نام آن
"streaming": true,              // برای جلسهٔ طولانی روشن بماند
"max_seconds": 3600.0
```

- نیازمند بستهٔ `soundcard` است (در `pip install -e clients/windows` روی ویندوز نصب می‌شود).
- در تب «میکروفن و سیستم»، منبع صدا را روی «صدای سیستم» بگذار؛ دکمهٔ «تست ۱ ثانیه» اوج صدای پخش‌شده را نشان می‌دهد.
- `typi3t selftest` تعداد خروجی‌های loopback را هم گزارش می‌کند (`PASS system audio: 1 loopback output(s)`).
- حالت استریم توصیه می‌شود: متن هنگام صحبت تایپ می‌شود و حافظه با طول جلسه رشد نمی‌کند.
- اگر خروجی روی هدفون است، همان دستگاه پیش‌فرض قابل ضبط است؛ ویندوز برای هر خروجی یک loopback جدا می‌سازد.
- ضبط loopback شامل صدای اعلان‌ها و موسیقی هم می‌شود؛ در جلسهٔ رسمی اعلان‌ها را خاموش کن.

## پروفایل محیط

`profile` تنظیمات تشخیص را برای محیط تنظیم می‌کند:

| مقدار | کاربرد | اثر |
|---|---|---|
| `normal` | میکروفن نزدیک | همان اعداد `stream_*` و `preview_window_seconds` |
| `classroom` | میکروفن دور در کلاس پرنویز | آستانهٔ VAD حساس‌تر، مکث ۱٫۸s، حداقل ۲s برای هر segment، پیش‌نمایش ۶s، AGC قوی‌تر |

`classroom` هیچ‌وقت مقدار دستی سخت‌گیرانه‌تر را ضعیف نمی‌کند (آستانه پایین‌تر و
مکث بلندتر فقط جایگزین می‌شوند، نه برعکس).

## رونویسی کلاس با تفکیک گوینده (diarization)

برای ضبط حضوری که چند نفر حرف می‌زنند، کلاینت می‌تواند فایل را آفلاین به
«چه کسی، کِی، چه گفت» تبدیل کند. دو مدل لازم است (حدود ۳۳MB، در نصب‌کننده
همراه است اگر هنگام بیلد موجود باشد):

```powershell
.\scripts\get-diarization-models.ps1       # -> models\diarization
```

```powershell
# برچسب‌گذاری همهٔ گوینده‌ها با زمان
typi3t transcribe lecture.wav --diarize

# فقط صدای گویندهٔ اصلی (استاد)
typi3t transcribe lecture.wav --diarize --speaker most

# فقط صدای کسی که نمونه‌اش را داری (۵–۱۵ ثانیهٔ تمیز)
typi3t transcribe lecture.wav --diarize --speaker-ref teacher.wav

# خروجی ماشین‌خوان یا متن خالی بدون برچسب
typi3t transcribe lecture.wav --diarize --json
typi3t transcribe lecture.wav --diarize --plain
```

- شمارهٔ گوینده بر اساس ترتیب اولین ظهور است؛ `[mm:ss–mm:ss] گوینده N: متن`.
- قطعه‌های کوتاه هم‌گوینده با هم ادغام می‌شوند و «آها»های کوتاه بین دو جملهٔ یک نفر حذف می‌شوند.
- `--speaker-ref` از مدل voice-print استفاده می‌کند؛ شباهت کسینوسی چاپ می‌شود (بیش از ۰٫۶ معمولاً یعنی همان صدا).
- دیاریزیشن صدا را **جدا نمی‌کند**؛ فقط برچسب می‌زند. اگر استاد و دانشجو هم‌زمان حرف بزنند، هر دو در یک قطعه می‌مانند.
- دقت به کیفیت میکروفن و فاصله بستگی دارد؛ میکروفن یقه‌ای بی‌سیم از هر نرم‌افزاری مؤثرتر است.

## انتخاب و پایداری میکروفن

اندیس خام دستگاه بین بوت‌ها و اتصال/قطع USB جابه‌جا می‌شود. به همین دلیل کلاینت
علاوه بر `device`، یک `device_key` پایدار (نام دستگاه + Host API) هم نگه می‌دارد.
هنگام شروع ضبط این زنجیره امتحان می‌شود:

1. کلید پایدار (`device_key`)
2. اندیس ذخیره‌شده (`device`)
3. همان دستگاه روی Host APIهای دیگر (MME/WASAPI/WDM-KS/DirectSound)
4. میکروفن پیش‌فرض ویندوز

```powershell
python -m typi3t_client devices            # اندیس، Host API و کلید پایدار
python -m typi3t_client probe --save       # اندازه‌گیری همه، انتخاب قوی‌ترین و ذخیره
python -m typi3t_client run --device-key "Microphone (Realtek) [Windows WASAPI]"
```

`probe` چند لحظه هر میکروفن را باز می‌کند و peak را نشان می‌دهد؛ اگر همه ساکت
باشند، قوی‌ترین (حتی ۰) انتخاب می‌شود — قبل از `--save` حرف بزن.

### WASAPI به‌جای MME

پیش‌فرض `prefer_wasapi=true` است: اگر دستگاهی انتخاب نشده باشد، ورودی پیش‌فرض
**WASAPI** باز می‌شود (همان مسیری که مرورگرها برای `getUserMedia` استفاده
می‌کنند) و صدای ۱۶ کیلوهرتز با مبدل خود ویندوز ساخته می‌شود. مسیر قدیمی MME
(پیش‌فرض PortAudio) معمولاً کم‌صدا‌تر و پرنویزتر است. اگر WASAPI باز نشود،
کلاینت خودکار به مسیر ساده برمی‌گردد.

```powershell
python -m typi3t_client run --wasapi       # اجبار به ترجیح WASAPI (پیش‌فرض)
python -m typi3t_client run --no-wasapi    # برگشت به رفتار قبلی
python -m typi3t_client selftest           # Host API میکروفن باز‌شده را نشان می‌دهد
```

#### چرا استریو ضبط می‌شود؟

برخی درایورهای ویندوز (از جمله **Conexant SmartAudio HD**) در حالت shared وقتی
استریم **تک‌کاناله** باز می‌شود، داده را با **نرخ دو برابر** تحویل می‌دهند: یک تُن
۱kHz به‌صورت ۵۰۰Hz ضبط می‌شود و گفتار کند و کلفت می‌شود، در نتیجه مدل هیچ متنی
نمی‌دهد. مرورگرها هم به همین دلیل همیشه فرمت بومی دستگاه (استریو) را باز می‌کنند
و خودشان مونو می‌کنند.

`MicRecorder` حالا اول با `channels=2` باز می‌کند و در callback دو کانال را میانگین
می‌گیرد؛ فقط اگر دستگاه واقعاً تک‌کاناله باشد به `channels=1` برمی‌گردد. اگر
میکروفنی صدای «کند/کلفت» ضبط کرد یا متن همیشه خالی بود، `selftest` مقدار
`channels` را نشان می‌دهد:

```powershell
python -m typi3t_client selftest
```

## تایپ حین حرف‌زدن (streaming)

پیش‌فرض `streaming=true` است: هنگام نگه‌داشتن هات‌کی، صدا پیوسته جمع می‌شود و
در پایان هر جمله (سکوت کوتاه) **کل جملهٔ جمع‌شده** یک‌جا به مدل می‌رود و تایپ
می‌شود؛ رهاکردن کلید فقط بقیهٔ صدا را تمام می‌کند.

- قطعه وقتی تمام می‌شود که ۱٫۲ ثانیه سکوت باشد (`stream_silence_seconds`).
- اگر پیوسته حرف بزنی، هر ۱۰ ثانیه یک‌بار قطعه بسته می‌شود (`stream_max_seconds`).
- `stream_threshold` آستانهٔ صدا (RMS نرمال‌شده ۰..۱) است؛ در محیط پرنویز کمی بالاتر بگذار.
- هیچ صدایی دور ریخته نمی‌شود: بافر تا وقتی متنی تایپ نشود نگه داشته می‌شود
  (تا سقف ۱۵ ثانیه) و جملهٔ کوتاه به کلمات بعدی می‌چسبد.
- هر ارسال ۰٫۲ ثانیه سکوت در دو سر می‌گیرد و صدا با یک **AGC** (تقویت بر اساس RMS
  گفتار، نه اوج) به سطح آموزش مدل می‌رسد؛ صداهایی که از قبل بلند هستند دست‌نخورده
  می‌مانند. فریم‌های خیلی پایین‌تر از نویز کف اتاق هم کم می‌شوند.
- صداهای کمتر از `stream_min_seconds` (پیش‌فرض ۱٫۵ ثانیه) در میانهٔ صحبت برای
  رونویسی فرستاده نمی‌شوند و تا رسیدن کلمات بعدی نگه داشته می‌شوند؛ هنگام
  رهاکردن کلید یک تلاش نهایی روی همهٔ بافر انجام می‌شود.
- خاموش‌کردن: `run --no-stream` یا `"streaming": false` (آن‌وقت متن فقط بعد از رهاکردن کلید تایپ می‌شود).

### پیش‌نمایش زنده در overlay

پیش‌فرض `preview=true` است: تا وقتی جمله تمام نشده، هر ۱٫۵ ثانیه آخرین ۴ ثانیهٔ گفتار دوباره رونویسی و **فقط در overlay** نشان داده می‌شود؛ هیچ متنی تایپ نمی‌شود. به‌محض بسته‌شدن قطعه (سکوت کوتاه یا سقف ۱۰ ثانیه)، متن نهایی تایپ می‌شود و پیش‌نمایش پاک می‌شود.

- ترتیب اولویت: اول قطعه‌های تمام‌شده تایپ می‌شوند، بعد اگر وقت بود پیش‌نمایش به‌روز می‌شود.
- هزینه: هر پیش‌نمایش یک inference کامل است. بنچمارک این ماشین (Shenava Koochik، ۴ رشته، CPU): پنجرهٔ ۴s ≈ ۴۹۰ms، ۵s ≈ ۶۱۰ms، ۶s ≈ ۷۰۰ms، ۱۰s ≈ ۱۱۲۰ms (RTF≈۰٫۱۲)؛ پس تیک ۱٫۵ ثانیه‌ای جا می‌شود.
- تنظیم: `preview`, `preview_interval_seconds`, `preview_window_seconds` در `client.json`؛ یا `run --no-preview`.
- این پیش‌نمایش «partial واقعی» نیست: پنجره دوباره رمزگشایی می‌شود و ممکن است ابتدای متن با هر بار کمی تغییر کند.


> محدودیت مدل Shenava: offline/CTC است و partial کلمه‌به‌کلمه نمی‌دهد؛ بنابراین تایپ «در سکوت‌های کوتاه» انجام می‌شود، نه با هر کلمه.
>
> اگر هات‌کی شامل `Ctrl/Alt/Shift` باشد، کلاینت قبل از هر تزریق آن‌ها را به‌صورت منطقی رها می‌کند تا برنامهٔ مقصد کاراکترها را دور نریزد. بین دو دیکته، کلیدها را کامل رها کن.

## پس‌پردازش فارسی (هسته)

هسته بعد از نرمال‌سازی، این اصلاح‌ها را روی هر متن نهایی اعمال می‌کند:

- **اعداد گفتاری → رقم:** «بیست و سه» → `23`، «سه ممیز چهارده» → `3.14`، «دو هزار و پانصد» → `2500`؛ رقم‌های تک‌واژه‌ای کوچک («یک کتاب») به‌صورت واژه می‌مانند.
- **چسباندن پیشوند فعلی:** «می کنم» → «می‌کنم»، «نمی روم» → «نمی‌روم» (با نیم‌فاصله).
- فقط برای `language`های شروع‌شده با `fa` فعال است؛ خاموش‌کردن: `serve --no-fa-post` یا `transcribe --no-fa-post` یا `SessionConfig(post_process=False)`.

## اجرا

۱. هسته را بالا بیاور (یک ترمینال جدا):

```powershell
python -m voicecore serve --port 8765 --token test --backend shenava --model-dir "C:\path\to\shenava"
```

۲. کلاینت را اجرا کن:

```powershell
python -m typi3t_client run
```

خروجی موفق:

```text
core: 0.1.0 (capabilities: batch, dictation, assistant)
READY hotkey=ctrl+alt+space mode=push-to-talk stream=on core=127.0.0.1:8765 inject=sendinput ui=overlay quit=ctrl+alt+shift+q
hold the hotkey and speak; text is typed at short pauses, release to finish
```

**حالت پیش‌فرض push-to-talk + streaming است:** هات‌کی را نگه دار و حرف بزن → overlay «در حال ضبط» است و متن در سکوت‌های کوتاه همان‌جا تایپ می‌شود؛ رها کن → بقیهٔ صدا تبدیل و تایپ می‌شود. خودِ کلید هات‌کی خورده می‌شود و در فیلد مقصد تایپ نمی‌شود.

اگر حالت toggle را ترجیح می‌دهی:

```powershell
python -m typi3t_client run --mode toggle
```

یا در `client.json` مقدار `"hotkey_mode": "toggle"` را بگذار.

### overlay و tray

- **پیش‌فرض: قرص شیشه‌ای (pill)** — یک پنجرهٔ layered با آلفای per-pixel، گوشه‌های نرم،
  بلور پس‌زمینه و نوار سطح صدا. با `WS_EX_NOACTIVATE` و `HTTRANSPARENT` ساخته می‌شود،
  پس فوکوس فیلد فعال را نمی‌دزدد و کلیک‌ها از رویش رد می‌شوند.
- نوار سادهٔ قبلی با Tk هنوز هست: `run --overlay-style tk` یا `"overlay_style": "tk"`
  در `client.json`. اگر Pillow/numpy نبود یا pill ساخته نشد، خودکار به Tk برمی‌گردد.
- tray اختیاری است (نیازمند `pystray` + `Pillow`): کلیک → شروع/توقف، منوی «تنظیمات…»
  و «خروج».
- خروج بدون tray: هات‌کی `ctrl+alt+shift+q`.
- غیرفعال‌کردن: `run --no-overlay` / `run --no-tray` / `run --no-quit-hotkey`.

### پنجرهٔ تنظیمات و پوستهٔ وب

به‌جای ویرایش دستی JSON:

```powershell
python -m typi3t_client ui               # پوستهٔ مدرن، صفحهٔ خانه
python -m typi3t_client ui --page settings
python -m typi3t_client settings         # همان پوسته، مستقیم روی تنظیمات
# داخل بستهٔ نصب‌شده:
typi3t.exe settings
```

- پوسته یک سرور محلی روی `127.0.0.1` با پورت تصادفی است و در پنجرهٔ بی‌قاب
  Edge/Chrome (`--app`) باز می‌شود؛ اگر هیچ‌کدام نبود، مرورگر پیش‌فرض.
- هر بار یک توکن تصادفی در URL می‌آید و بعد در کوکی `HttpOnly; SameSite=Strict`
  می‌نشیند؛ بدون توکن هیچ API و حتی asset سرو نمی‌شود.
- بستن پنجره سرور را چند ثانیه بعد خاموش می‌کند؛ ترک بی‌خبر هم پس از ۳۰ دقیقه
  بی‌فعالیتی سرور را می‌بندد.
- فونت Vazirmatn داخل بسته است؛ به اینترنت نیازی نیست.
- برای برگشت به پنجرهٔ قدیمی Tk: `python -m typi3t_client settings --tk`.
  اگر پوسته وب به هر دلیلی بالا نیاید، خودکار همان Tk باز می‌شود.

از tray هم می‌شود: راست‌کلیک روی آیکون typi3t → «تنظیمات…». نصب‌کننده یک میان‌بر
«تنظیمات typi3t» در منوی Start هم می‌سازد.

صفحه‌های پوسته: **دیکته** (وضعیت و میان‌بر)، **مدل‌ها** (Shenava/tinyasr/diarization
و باز کردن پوشه) و **تنظیمات** (موتور و مدل، دیکته و نمایش، میکروفن و سیستم،
دیکشنری جایگزینی). استودیو و ترجمه در فاز بعدی فعال می‌شوند.
«ذخیره» مقادیر را در `%APPDATA%\typi3t\client.json` می‌نویسد؛ تغییرات در اجرای
بعدی اعمال می‌شوند.

## انتخاب موتور تشخیص (backend)

پیش‌فرض **Shenava** است و دست‌نخورده می‌ماند. یک موتور دوم **tinyasr** هم به‌صورت
**اختیاری** اضافه شده تا بتوان عملکردش را روی صدای خودت بسنجی:

```powershell
# ۱) فایل‌های tinyasr را بگیر (DLL + مدل ۳۴MB + VAD؛ مجموعاً ~۳۸MB)
.\scripts\get-tinyasr.ps1

# ۲) موتور را انتخاب و در client.json ذخیره کن
python -m typi3t_client config --backend tinyasr --tinyasr-dir models\tinyasr

# ۳) برگشت به Shenava (پیش‌فرض)
python -m typi3t_client config --backend shenava
```

یا یک‌باره بدون تغییر پیکربندی:

```powershell
python -m typi3t_client.launcher --backend tinyasr --tinyasr-dir models\tinyasr
```

| | Shenava (پیش‌فرض) | tinyasr (اختیاری) |
|---|---|---|
| مدل | ~۴۵۸MB (NeMo CTC) | ~۳۸MB (`en-fa.tzf`) |
| سرعت روی همین لپ‌تاپ | ~۰٫۶s برای ۶ ثانیه صدا | ~۳٫۶–۵s برای ۶ ثانیه صدا |
| زبان | فارسی | فارسی + انگلیسی |
| مجوز | — | **GPL-3.0** |

نکته‌ها:

- tinyasr با **ctypes** و بدون بستهٔ پایتون اضافه بارگذاری می‌شود؛ فقط `numpy` لازم است.
- `--beam` عرض جست‌وجو را تعیین می‌کند (پیش‌فرض ۴؛ `1` = حریص و سریع‌تر). `--langs fa`
  پیش‌فرض است؛ با `fa,en` خودش زبان را حدس می‌زند (روی نمونه‌های فارسی گاهی اشتباه
  به انگلیسی می‌رود، پس پیش‌فرض `fa` گذاشته شده).
- چون tinyasr و مدلش **GPL-3.0** هستند، پیش‌فرض در نصب‌کننده بسته‌بندی نمی‌شود. برای
  بیلد همراه آن: `build.ps1 -ModelDir ... -TinyAsrDir .\models\tinyasr`.

## دستورهای عیب‌یابی

| دستور | کار |
|-------|-----|
| `devices` | فهرست میکروفن‌ها با Host API و کلید پایدار |
| `probe --save` | اندازه‌گیری میکروفن‌ها و ذخیرهٔ قوی‌ترین |
| `selftest` | بررسی ویندوز، sounddevice، میکروفن، SendInput، پیکربندی و هسته |
| `testbox` | پنجرهٔ تست: سطح صدا، پیش‌نمایش، و تایپ متن در همان پنجره |
| `inject "متن"` | تزریق مستقیم متن به فیلد فعال |
| `once --seconds 3` | ضبط ۳ ثانیه و چاپ متن |
| `once --seconds 3 --inject` | ضبط ۳ ثانیه و تزریق متن |

### پنجرهٔ تست (`testbox`)

```powershell
python -m typi3t_client testbox
# داخل بستهٔ نصب‌شده:
typi3t.exe testbox
```

پنجره‌ای همیشه‌بالا باز می‌کند که مشکل را به اجزایش می‌شکند:

- **سطح صدا**: نوار سبز و اوج صدا؛ اگر بعد از ۱٫۵ ثانیه اوج صدا زیر آستانه بماند
  هشدار «صدا کم است» نشان می‌دهد.
- **میکروفن واقعی**: نام دستگاه و Host API باز‌شده (مثلاً `Windows WASAPI`).
- **پیش‌نمایش**: آنچه مدل می‌شنود، بدون تایپ.
- **TextBox**: متن به‌صورت مستقیم در همین پنجره تایپ می‌شود (بدون SendInput)؛
  با تیک «تایپ واقعی (SendInput)» دقیقاً مثل دیکتهٔ عادی عمل می‌کند.
- **رونویسی کامل دوباره**: کل صدای ضبط‌شده را یک‌جا به هسته می‌فرستد (دقیق‌ترین
  مسیر) تا با نتیجهٔ تایپ‌شدهٔ زنده مقایسه شود.
- **ذخیرهٔ WAV**: صدای آخرین ضبط را در `%APPDATA%\typi3t\last-recording.wav`
  ذخیره می‌کند تا در صورت کیفیت پایین بتوان همان فایل را بررسی کرد. این کار
  **خودکار** هم انجام می‌شود و آمار سطح صدا (peak، کف نویز، RMS گفتار) در لاگ
  چاپ می‌شود.

در حالت push-to-talk همین پنجره به هات‌کی هم گوش می‌دهد؛ می‌توانی دکمهٔ
«شروع/توقف» را بزنی یا هات‌کی را نگه داری و حرف بزنی.

## امنیت

- فیلد رمز با `EM_GETPASSWORDCHAR` تشخیص داده و مسدود می‌شود.
- وقتی هیچ پنجرهٔ فعالی نیست (secure desktop/UAC)، تزریق رد می‌شود.
- روش `clipboard` کلیپ‌بورد قبلی را بعد از ۰٫۶ ثانیه برمی‌گرداند؛ اگر کلیپ‌بورد عکس/فایل داشته باشد (قابل بازیابی نیست) به‌جای کلیپ‌بورد از تایپ مستقیم استفاده می‌شود.
- هیچ صدایی روی دیسک ذخیره نمی‌شود؛ بافر فقط در حافظه است. (استثنا: پنجرهٔ
  `testbox` برای عیب‌یابی، آخرین ضبط را در `%APPDATA%\typi3t\last-recording.wav`
  نگه می‌دارد؛ حالت عادی `run` چیزی ذخیره نمی‌کند.)

## محدودیت‌های فعلی

- اتصال به هسته فقط WebSocket loopback است؛ named pipe در فاز ۱ بعدی.
- هر قطعه/توقف، یک session تازه روی هسته می‌سازد (batch)؛ partial واقعی نیازمند مدل streaming است.
- تقسیم قطعه بر پایهٔ انرژی صدا (VAD ساده) است، نه VAD عصبی؛ در نویز شدید آستانه را بالا ببر.
- push-to-talk از low-level keyboard hook استفاده می‌کند.
- overlay روی مانیتور اصلی و پایین صفحه است (جابه‌جایی/چند‌مانیتور در آینده).
- پوستهٔ Tauri نیازمند نصب Rust و MSVC Build Tools است؛ برای توزیع فعلی استفاده نمی‌شود.
- بستهٔ ویندوز با PyInstaller onedir + Inno Setup ساخته می‌شود: [packaging/README.md](packaging/README.md).

## تست

```powershell
cd C:\path\to\typi3t
.venv\Scripts\python.exe -m unittest discover -s tests -v
# تست واقعی SendInput (یک پنجرهٔ Tk باز می‌کند):
$env:TYPI3T_LIVE_INJECT="1"
.venv\Scripts\python.exe -m unittest tests.test_client_inject_live -v
# تست واقعی overlay:
$env:TYPI3T_LIVE_UI="1"
.venv\Scripts\python.exe -m unittest tests.test_client_overlay_live -v
```

## ساختار

```text
typi3t_client/
├─ cli.py         # دستورها
├─ launcher.py    # اجرای هسته + کلاینت با هم (بستهٔ ویندوز)
├─ app.py         # ماشین حالت start/stop + streaming
├─ streaming.py   # تقسیم صدا به قطعه‌های گفتاری (silence/max)
├─ controller.py  # صف thread-safe برای هات‌کی/tray
├─ testbox.py     # پنجرهٔ تست سطح صدا / پیش‌نمایش / تایپ
├─ overlay.py     # پنجرهٔ وضعیت همیشه‌بالا (Tkinter)
├─ tray.py        # آیکن tray اختیاری (pystray)
├─ capture.py     # ضبط میکروفن + سطح صدا
├─ inject.py      # SendInput / کلیپ‌بورد / تشخیص فیلد حساس
├─ hotkey.py      # RegisterHotKey (toggle) + low-level hook (push-to-talk)
├─ ipc.py         # کلاینت WebSocket پروتکل v1
└─ config.py      # client.json
```
