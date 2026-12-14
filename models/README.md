# مدل‌های محلی

مدل‌های ASR/TTS در این پوشه قرار می‌گیرند و **در گیت نگه‌داری نمی‌شوند** (به `.gitignore` نگاه کن).

- هر مدل باید manifest با SHA-256، مجوز و حداقل منابع داشته باشد.
- دانلود باید resumable و قابل‌بررسی باشد.
- نسخهٔ اندروید ممکن است مدل کوچک‌تری دریافت کند.

## پوشه‌ها

| مسیر | مدل | مجوز | حجم |
| --- | --- | --- | --- |
| `models/shenava/` | Shenava Koochik (NeMo CTC) — پیش‌فرض | — | ~۴۵۸MB |
| `models/tinyasr/` | tinyasr `en-fa` (فارسی + انگلیسی) — اختیاری | **GPL-3.0** | ~۳۸MB |
| `models/diarization/` | pyannote segmentation + CAM++ voice-print — اختیاری | Apache-2.0 | ~۳۳MB |

`models/tinyasr/` را با `scripts/get-tinyasr.ps1` بگیر (شامل `tinyasr.dll`، `en-fa.tzf`،
`silero_vad.onnx`). چون GPL-3.0 است، به‌طور پیش‌فرض داخل نصب‌کننده بسته‌بندی نمی‌شود؛
برای بیلد با آن از `build.ps1 -TinyAsrDir .\models\tinyasr` استفاده کن.

`models/diarization/` را با `scripts/get-diarization-models.ps1` بگیر
(`segmentation.onnx` + `embedding.onnx`). فقط برای
`typi3t transcribe --diarize` لازم است؛ دیکتهٔ معمولی بدون آن هم کار می‌کند.
اگر هنگام بیلد موجود باشد، خودکار داخل نصب‌کننده می‌رود.

مدیریت مدل‌ها در `core/voicecore/models/` پیاده‌سازی می‌شود.

## مدل‌های TTS (Piper / tiny-ava)

مدل‌های گفتار در پوشهٔ دیگری می‌نشینند: پیش‌فرض `%APPDATA%\typi3t\tts`
(قابل تغییر با `TYPI3T_TTS_DIR`). ساختار:

| مسیر | محتوا | حجم |
| --- | --- | --- |
| `piper\piper.exe` + `espeak-ng-data` | باینری رسمی Piper (MIT) | ~۲۲MB |
| `piper\voices\fa_IR-*.onnx` | صدای فارسی Piper + `.onnx.json` | ~۶۳MB برای هر صدا |
| `tiny-ava\tiny-ava-v2.onnx` + json | مدل صدا | ~۳۶MB |
| `tiny-ava\g2p\g2p_encoder.onnx` + **`g2p_decoder.onnx`** | G2P فارسی | ~۸٫۴MB |
| `tiny-ava\lexicon_en.tsv` | واژه‌نامهٔ انگلیسی | ~۳٫۴MB |

نیازی به دانلود دستی نیست: در صفحهٔ ترجمه، موتور را انتخاب کن و «نصب مدل/صدا» را بزن.
برای tiny-ava باید `onnxruntime` نصب باشد (`pip install onnxruntime`؛ در بیلد
ویندوز همراه است).
