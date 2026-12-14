# تست‌های typi3t

[گردش کار CI](../.github/workflows/ci.yml) روی هر درخواست ادغام و هر تغییر `main`، ارتباط کلاینت و هستهٔ نصب‌شده را در لینوکس و ویندوز بررسی می‌کند. مجموعهٔ کامل تست‌ها روی ویندوز اجرا می‌شود.

## توسعه در ویندوز

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[server]" -e "./clients/windows[ui]"
python -m unittest discover -s tests -v
```

## بررسی بستهٔ نصب‌شده

تست‌ها در حالت عادی کد را از مخزن می‌خوانند. برای اطمینان از اینکه قرارداد پروتکل همراه بسته منتشر می‌شود، از ریشهٔ مخزن با یک محیط مجازی **تازه و بدون نصب ویرایش‌پذیر** اجرا کنید:

```powershell
python -m pip install ".[server]" "./clients/windows[ui]"
python -m pip check
python -I tests/test_client_ipc.py -v
```

در حالت `-I` این تست مسیرهای سورس را به `sys.path` اضافه نمی‌کند. سرور محلی با مدل آزمایشی `fake` بالا می‌آید و کلاینت از طریق WebSocket یک ثانیه سکوت می‌فرستد و متن فارسی را بررسی می‌کند. میکروفن و مدل واقعی لازم نیست.

## تست‌های live (اختیاری)

- `test_client_inject_live.py` یک پنجرهٔ Tk باز می‌کند و فقط وقتی آن پنجره foreground باشد متن واقعی می‌فرستد؛ در غیر این صورت skip می‌شود.
- `test_client_overlay_live.py` overlay واقعی را باز می‌کند و وضعیت‌ها را بررسی می‌کند.

```powershell
$env:TYPI3T_LIVE_INJECT = "1"
python -m unittest tests.test_client_inject_live -v

$env:TYPI3T_LIVE_UI = "1"
python -m unittest tests.test_client_overlay_live -v
```

## پوشش

| فایل | موضوع |
|------|-------|
| `test_protocol.py` | پیام‌های v1 و validator |
| `test_schema.py` | اعتبارسنجی JSON Schema |
| `test_wav.py` | خواندن، downmix و resample |
| `test_text.py` | نرمال‌سازی فارسی |
| `test_session.py` | نشست دیکته |
| `test_asr.py` | خطای مدل Shenava |
| `test_bench.py` | سنجش تأخیر |
| `test_cli.py` | CLI هسته |
| `test_ipc.py` | سرور WebSocket |
| `test_client_config.py` | پیکربندی کلاینت |
| `test_client_hotkey.py` | تجزیهٔ هات‌کی + منطق push-to-talk |
| `test_client_inject.py` | رویدادهای SendInput و مسدودسازی |
| `test_client_app.py` | ماشین حالت toggle |
| `test_client_ipc.py` | کلاینت ↔ سرور واقعی |
| `test_client_capture.py` | محاسبهٔ سطح صدا |
| `test_client_controller.py` | صف thread-safe و وضعیت busy |
| `test_client_overlay.py` | برچسب/رنگ/زمان overlay |
| `test_client_inject_live.py` | تزریق واقعی (gated) |
| `test_client_overlay_live.py` | overlay واقعی (gated) |
