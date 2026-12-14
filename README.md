# typi3t

[![CI](https://github.com/harazbeton/typi3t/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/harazbeton/typi3t/actions/workflows/ci.yml)

**تایپ صوتی فارسی در هر برنامه.** در ویندوز کلید میان‌بر را نگه دارید، صحبت کنید و متن را همان‌جا که نشانگر قرار دارد ببینید. تشخیص گفتار با مدل محلی انجام می‌شود.

[شروع سریع](#شروع-سریع) · [کلاینت ویندوز](clients/windows/README.md) · [اجرای تست‌ها](tests/README.md) · [پروتکل](protocol/v1/README.md)

---

## ایده

به‌جای یک اپ مستقل دیگر، typi3t یک **هستهٔ مشترک** می‌سازد که هر جا نشانگر (caret) هست، صدا را به متن تبدیل می‌کند و همان‌جا تایپ می‌کند:

- **ویندوز:** دیکته با میان‌بر سراسری، پیش‌نمایش شناور و تنظیمات محلی
- **استودیو:** رونویسی فایل، ویرایش قطعه‌های زمان‌دار و خروجی TXT، SRT و JSON
- **خط فرمان:** رونویسی WAV، تفکیک گوینده و سنجش تأخیر
- **در نقشهٔ راه:** صفحه‌کلید اندروید و افزونهٔ مرورگر

هسته هیچ UI ندارد؛ کلاینت‌ها UI، ضبط صدا و تزریق متن (text injection) را انجام می‌دهند.

---

## اصول

1. **Core/UI separation** — هسته فقط IPC و pipeline.
2. **Dictation ≠ Assistant** — دیکته بدون LLM؛ دستیار جداگانه.
3. **Focus-safe** — پنجرهٔ شناور هرگز فوکوس برنامهٔ مقصد را نمی‌دزدد.
4. **Local-first** — مسیر پیش‌فرض محلی؛ ابر فقط با انتخاب کاربر.
5. **No silent rewrite** — متن کاربر بدون اجازه بازنویسی نمی‌شود.
6. **Protocol first** — هر قابلیت اول در پروتکل، بعد در کلاینت‌ها.

---

## مستندات

- [معماری کامل](docs/architecture.md) — مؤلفه‌ها، پروتکل v1، امنیت، ریسک‌ها و نقشهٔ راه
- [هسته و مدل‌های گفتار](core/README.md)
- [پروتکل v1](protocol/v1/README.md)
- [تصمیمات معماری (ADR)](docs/decisions/README.md)

---

## ساختار مخزن

```text
typi3t/
├─ docs/
│  ├─ architecture.md        # سند مرجع معماری
│  └─ decisions/             # ADRها
├─ protocol/
│  └─ v1/                    # قرارداد IPC (JSON Schema + نمونه‌ها)
├─ core/
│  └─ voicecore/             # هستهٔ بدون UI (Python)
├─ clients/
│  └─ windows/               # کلاینت بومی، رابط وب محلی و بسته‌بندی
├─ tests/                    # تست‌های هسته، پروتکل و کلاینت
├─ notes/                    # لاگ تصمیم‌ها و کارهای باقی‌مانده
└─ README.md
```

---

## نقشهٔ راه

| فاز | خروجی | وضعیت |
|-----|-------|-------|
| ۰ | بازآرایی، پروتکل v1، daemon بدون UI | ✅ تمام |
| ۱ | MVP ویندوز (overlay + دیکته batch) | 🔄 در حال اجرا |
| ۲ | streaming + نتیجهٔ جزئی + پروفایل per-app | ⬜ |
| ۳ | اندروید (IME + bubble) | ⬜ |
| ۴ | افزونهٔ مرورگر | ⬜ |
| ۵ | سخت‌سازی، امضا، انتشار | ⬜ |

جزئیات و معیار پذیرش هر فاز در [سند معماری](docs/architecture.md) آمده است.

---

## شروع سریع

برای آزمایش هسته به **پایتون ۳.۱۱ یا جدیدتر** نیاز دارید. در PowerShell از ریشهٔ مخزن اجرا کنید؛ این مرحله به میکروفن، فایل صوتی یا مدل نیاز ندارد:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install ".[server]"
python -m voicecore serve --backend fake
```

خط `READY` یعنی سرور محلی آماده است. نشانی چاپ‌شده حاوی توکن اتصال است؛ آن را منتشر نکنید. با `Ctrl+C` سرور را متوقف کنید.

برای بررسی مسیر پردازش یک فایل WAV با پاسخ ثابت:

```powershell
python -m voicecore transcribe path\to\audio.wav --backend fake --text "سلام، این یک تست است." --json
```

برای **رونویسی واقعی**، مسیر فایل و پوشهٔ مدل Shenava (شامل `model.onnx` و `tokens.txt`) را جایگزین کنید:

```powershell
python -m pip install ".[server,asr]"
python -m voicecore transcribe path\to\audio.wav --backend shenava --model-dir path\to\shenava
```

برای توسعه و بررسی نصب بستهٔ نهایی، [راهنمای تست‌ها](tests/README.md) را ببینید.

### سنجش تأخیر (latency)

```powershell
python -m voicecore bench path\to\audio.wav --backend shenava --model-dir path\to\shenava --iterations 3 --json
```

اندازه‌گیری روی CPU (بدون GPU، warmup=1، مدل Shenava Koochik):

| مدت صدا | p50 | p95 | RTF تقریبی |
|---------|-----|-----|------------|
| ۳٫۵ ثانیه | ۱۳۱۰ms | ۱۴۴۲ms | ۰٫۳۷ |
| ۴٫۸ ثانیه | ۱۰۱۸ms | ۱۱۶۷ms | ۰٫۲۱ |

> اعداد به سخت‌افزار وابسته‌اند؛ فقط برای ثبت مبنای فاز ۰ هستند.

### کلاینت ویندوز (فاز ۱)

پس از نصب هسته با گزینهٔ `asr`، راه‌انداز می‌تواند هسته و کلاینت را با هم اجرا کند و توکن اتصال را بسازد:

```powershell
python -m pip install "./clients/windows[ui]"
python -m typi3t_client.launcher --backend shenava --model-dir path\to\shenava run
```

- هات‌کی پیش‌فرض `ctrl+alt+space` در حالت **push-to-talk** (نگه دار = ضبط، رها کن = پایان) و تزریق با `SendInput`.
- **streaming پیش‌فرض روشن است:** متن در سکوت‌های کوتاه حین حرف‌زدن تایپ می‌شود؛ `run --no-stream` خاموشش می‌کند.
- **پیش‌نمایش زنده در overlay:** هر ۱٫۵s آخرین ۴s گفتار دوباره رونویسی و در overlay نشان داده می‌شود (بدون تایپ)؛ `run --no-preview` خاموشش می‌کند.
- حالت جایگزین: `run --mode toggle`.
- overlay همیشه‌بالا وضعیت ضبط و سطح صدا را نشان می‌دهد؛ tray اختیاری است.
- **پس‌پردازش فارسی روشن است:** اعداد گفتاری → رقم و «می/نمی» جدا → چسبیده (`serve --no-fa-post` خاموشش می‌کند).
- میکروفن پایدار: `python -m typi3t_client devices` و `python -m typi3t_client probe --save`.
- خروج: `ctrl+alt+shift+q` یا منوی tray.
- عیب‌یابی: `python -m typi3t_client selftest`
- بسته‌بندی: `clients/windows/packaging/build.ps1 -Installer` (PyInstaller onedir + Inno Setup per-user)
- جزئیات: [clients/windows/README.md](clients/windows/README.md)

---

## رابطه با `persian-voice-conversation`

- typi3t یک **پروژهٔ مستقل** با ریپوی جداگانه است.
- پروژهٔ [persian-voice-conversation](https://github.com/harazbeton/persian-voice-conversation) به‌عنوان **پیاده‌سازی مرجع و آزمایشگاه** باقی می‌ماند.
- typi3t از صفر شروع می‌کند و هیچ وابستگی کدی به آن ندارد؛ فقط تجربه و الگوهایش را مبنا می‌گیرد.
- بهبودهای آیندهٔ آن پروژه در صورت نیاز به‌صورت انتخابی منتقل می‌شوند، نه ادغام خودکار.

---

## امنیت

- ضبط بدون نشانگر بصری ممنوع.
- تاریخچهٔ دیکته در ویندوز به‌صورت محلی ذخیره می‌شود؛ برای غیرفعال کردن آن `save_history` را روی `false` بگذارید. فایل‌های استودیو تاریخچهٔ جداگانه دارند.
- تزریق در فیلدهای رمز، secure desktop و صفحهٔ قفل ممنوع است.
- کلیدهای API فقط در keychain سیستم‌عامل.
- IPC محلی با توکن و محدود به کاربر جاری.

---

## مجوز

مجوز پروژه هنوز انتخاب نشده است (ADR-008). تا آن زمان، همهٔ حقوق محفوظ است.
