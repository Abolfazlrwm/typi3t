# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: typi3t-core.exe, typi3t-client.exe, typi3t.exe (launcher)."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parents[2]
HERE = Path(SPECPATH)
CORE = ROOT / "core"
CLIENT = ROOT / "clients" / "windows"
PROTOCOL = ROOT / "protocol" / "v1"
WEB_ASSETS = CLIENT / "typi3t_client" / "webui" / "assets"

sherpa_datas, sherpa_binaries, sherpa_hidden = collect_all("sherpa_onnx")

try:
    soundcard_datas, soundcard_binaries, soundcard_hidden = collect_all("soundcard")
except Exception:  # noqa: BLE001 - system audio is optional on build machines
    soundcard_datas, soundcard_binaries, soundcard_hidden = [], [], []

try:
    ort_datas, ort_binaries, ort_hidden = collect_all("onnxruntime")
except Exception:  # noqa: BLE001 - tiny-ava TTS is optional
    ort_datas, ort_binaries, ort_hidden = [], [], []

core_analysis = Analysis(
    [str(HERE / "entry_core.py")],
    pathex=[str(CORE)],
    binaries=sherpa_binaries,
    datas=sherpa_datas + [(str(PROTOCOL), "protocol/v1")],
    hiddenimports=sherpa_hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter.test", "test"],
    noarchive=False,
)

client_analysis = Analysis(
    [str(HERE / "entry_client.py")],
    pathex=[str(CLIENT)],
    binaries=soundcard_binaries + ort_binaries,
    datas=soundcard_datas
    + ort_datas
    + [(str(WEB_ASSETS), "typi3t_client/webui/assets")],
    hiddenimports=[
        "pystray._win32",
        "soundcard",
        "typi3t_client.history",
        "typi3t_client.webui.ava_tts",
        "typi3t_client.webui.polish",
    ]
    + soundcard_hidden
    + ort_hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter.test", "test"],
    noarchive=False,
)

launcher_analysis = Analysis(
    [str(CLIENT / "typi3t_client" / "launcher.py")],
    pathex=[str(CLIENT)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter.test", "test"],
    noarchive=False,
)

core_exe = EXE(
    PYZ(core_analysis.pure),
    core_analysis.scripts,
    [],
    exclude_binaries=True,
    name="typi3t-core",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

client_exe = EXE(
    PYZ(client_analysis.pure),
    client_analysis.scripts,
    [],
    exclude_binaries=True,
    name="typi3t-client",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

launcher_exe = EXE(
    PYZ(launcher_analysis.pure),
    launcher_analysis.scripts,
    [],
    exclude_binaries=True,
    name="typi3t",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

COLLECT(
    core_exe,
    client_exe,
    launcher_exe,
    core_analysis.binaries,
    core_analysis.datas,
    client_analysis.binaries,
    client_analysis.datas,
    launcher_analysis.binaries,
    launcher_analysis.datas,
    strip=False,
    upx=False,
    name="typi3t",
)
