# مجوزها و اجزای شخص ثالث

typi3t خودش هنوز فایل `LICENSE` ندارد. تصمیم مجوز پروژه باید گرفته شود؛ این سند فقط
اجزای شخص ثالث و شرایطشان را شفاف می‌کند.

## اجزای پیش‌فرض (داخل نصب‌کننده)

| جزء | نقش | مجوز | لینک |
| --- | --- | --- | --- |
| **sherpa-onnx** | اجرای مدل NeMo CTC | Apache-2.0 | <https://github.com/k2-fsa/sherpa-onnx> |
| **Shenava Koochik** | مدل ASR فارسی پیش‌فرض | طبق مجوز سازندهٔ مدل | — |
| **websockets** | IPC هسته↔کلاینت | BSD-3-Clause | <https://github.com/python-websockets/websockets> |
| **jsonschema** | اعتبارسنجی پیام‌ها | MIT | <https://github.com/python-jsonschema/jsonschema> |
| **sounddevice / PortAudio** | ضبط صدا | MIT / MIT | <https://github.com/spatialaudio/python-sounddevice> |
| **soundcard** | ضبط loopback خروجی (صدای سیستم) | BSD-3-Clause | <https://github.com/bastibe/SoundCard> |
| **numpy** | پردازش نمونه‌ها | BSD-3-Clause | <https://numpy.org> |
| **Pillow** (اختیاری، tray) | آیکون tray | MIT-CMU | <https://python-pillow.org> |
| **pystray** (اختیاری، tray) | tray | LGPL-3.0 | <https://github.com/moses-palmer/pystray> |

## tinyasr (اختیاری — به‌طور پیش‌فرض بسته‌بندی نمی‌شود)

| جزء | نقش | مجوز |
| --- | --- | --- |
| **tinyasr** (`tinyasr.dll`) | موتور ASR جایگزین | **GPL-3.0** |
| **en-fa.tzf** | مدل فارسی + انگلیسی (~۳۴MB) | **GPL-3.0** |
| **silero_vad.onnx** | VAD عصبی | MIT (Silero) |

- منبع: <https://github.com/dkaraush/tinyasr>
- دانلود: `scripts/get-tinyasr.ps1`
- به‌دلیل **GPL-3.0**، فایل‌های tinyasr فقط برای **ارزیابی محلی** و به‌صورت اختیاری
  گرفته می‌شوند؛ داخل نصب‌کننده پیش‌فرض نیستند.
- اگر روزی tinyasr به‌صورت پیش‌فرض یا همراه بسته توزیع شود، توزیع typi3t باید شرایط
  GPL-3.0 (از جمله انتشار سورس) را رعایت کند. برای بیلد همراه آن:
  `build.ps1 -TinyAsrDir .\models\tinyasr`.

## diarization (اختیاری — با بیلد همراه می‌شود اگر موجود باشد)

| جزء | نقش | مجوز |
| --- | --- | --- |
| **pyannote segmentation-3.0** (`segmentation.onnx`) | تقسیم صدا به نوبت گوینده | MIT (pyannote) |
| **3D-Speaker CAM++** (`embedding.onnx`) | voice-print گوینده | Apache-2.0 (3D-Speaker) |

- منبع: <https://github.com/k2-fsa/sherpa-onnx/releases> و
  <https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0>
- دانلود: `scripts/get-diarization-models.ps1` (~۳۳MB)
- فقط برای `typi3t transcribe --diarize` لازم است. اگر هنگام بیلد در
  `models\diarization` باشد، خودکار داخل نصب‌کننده می‌رود
  (`build.ps1 -DiarizationDir ...`).

## فونت رابط وب (داخل برنامه)

| جزء | نقش | مجوز |
| --- | --- | --- |
| **Vazirmatn** (`webui/assets/fonts/*.woff2`) | فونت فارسی/لاتین رابط | SIL OFL-1.1 |

- منبع: <https://github.com/rastikerdar/vazirmatn>
- متن کامل مجوز: `clients/windows/typi3t_client/webui/assets/fonts/OFL.txt`
- OFL اجازهٔ باندل و توزیع همراه نرم‌افزار را می‌دهد؛ نام فونت نباید تغییر کند.

## TTS (اختیاری — مدل‌ها دانلودی)

| جزء | نقش | مجوز |
| --- | --- | --- |
| **Piper** (`piper.exe` + espeak-ng) | موتور TTS عصبی، جدا از برنامه | MIT |
| **onnxruntime** | اجرای مدل‌های ONNX (tiny-ava) | MIT |
| **tiny-ava v2** (`tiny-ava-v2.onnx` + G2P + lexicon) | صداهای فارسی/انگلیسی | **CC BY 4.0** |
| **persian-g2p-tiny** | G2P فارسی (BYT5 ONNX) | MIT |

- Piper: <https://github.com/rhasspy/piper> و صداها از
  <https://huggingface.co/rhasspy/piper-voices> (مدل‌ها مجوز خودشان را دارند؛
  بیشتر `MIT` و بعضی `CC BY 4.0`). باینری به‌صورت **فرایند جدا** اجرا می‌شود و
  کد GPL وارد پروژه نمی‌شود.
- tiny-ava: <https://github.com/mallahyari/tiny-ava> — استفاده از مدل با
  انتساب «Powered by tiny-ava (Mehdi Allahyari / OncillaAI)».
- G2P: <https://huggingface.co/mehdi-hf/persian-g2p-tiny> (MIT).
- مدل‌ها و باینری Piper هنگام بیلد **باندل نمی‌شوند**؛ فقط با دکمهٔ «نصب» در
  صفحهٔ ترجمه (یا `TYPI3T_TTS_DIR`) دانلود می‌شوند و در گیت نیستند.

## سیاست

- هیچ جزء GPL به‌طور پیش‌فرض داخل نصب‌کننده نیست.
- فایل‌های مدل در گیت نگه‌داری نمی‌شوند (`.gitignore`).
- هنگام افزودن هر جزء جدید، این جدول و `models/README.md` به‌روزرسانی شود.
