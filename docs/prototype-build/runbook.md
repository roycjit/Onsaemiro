# Runbook: laptop setup

The Base is now the Mac: use [runbook-mac.md](runbook-mac.md). Read this only to set up the Windows laptop as the fallback Base, or to set it up again. Run the commands in PowerShell. Steps marked **(admin)** need "Run as administrator".

## 0. Before you start

- [ ] Check your employer's rules on personal data on this laptop. Keep the Spaces to things IT may see. For Taxes, amounts, IDs and documents stay out.
- [ ] Choose where the Library folder lives, for example `C:\Users\<you>\Documents\Companion Library`. Open this folder in Obsidian later.

## 1. Install the service

```powershell
cd C:\Users\<you>\Documents\Personal\companion\prototype
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m piper_tts.download_voices --download-dir voices en_US-lessac-medium de_DE-thorsten-medium
.venv\Scripts\python -c "from faster_whisper import WhisperModel; WhisperModel('small')"
.venv\Scripts\python -m pytest -q
```

The tests must pass (the slow ones are skipped). The two downloads are the only internet access: at run time the service loads the voices and the Whisper model from this laptop only.

## 2. Find the home-network address

```powershell
ipconfig
```

Use the IPv4 address of the Wi-Fi adapter, for example `192.168.1.20`. In your router, reserve this address for the laptop (DHCP reservation), so it does not change during the test. The Shortcuts use it.

Make sure Windows treats your home Wi-Fi as a **private** network: Settings › Network & internet › Wi-Fi › your network › Network profile type › Private.

## 3. Write the configuration

```powershell
copy companion.example.yaml companion.yaml
.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(24))"
```

Edit `companion.yaml`:

- `library_dir`: the folder from step 0.
- `token`: the value the last command printed. Copy it into the Shortcuts too ([Shortcuts guide](shortcuts-guide.md)).
- `listen`: `[127.0.0.1, <home-network address>]`. The service refuses any other address.
- `piper_voice_en` and `piper_voice_de`: the full paths of the two `.onnx` files in `prototype\voices`.
- `validation_start`: leave it for now. You set it on go-live day ([go-live checklist](go-live-checklist.md)).

`companion.yaml` is git-ignored because it holds the token.

## 4. Ollama: graphics chip on, model kept loaded

```powershell
setx OLLAMA_IGPU_ENABLE 1
setx OLLAMA_KEEP_ALIVE -1
```

Quit Ollama from the tray and start it again, so it reads the new settings. Then:

```powershell
ollama run qwen3.5:9b "Say ok"
ollama ps
```

`ollama ps` must show the model with `GPU` in the PROCESSOR column and `Forever` under UNTIL. The service also sends `keep_alive: -1` with every call.

## 5. Firewall: private networks only (admin)

```powershell
$py = (Resolve-Path .venv\Scripts\python.exe).Path
$pyw = (Resolve-Path .venv\Scripts\pythonw.exe).Path
New-NetFirewallRule -DisplayName "Companion Base" -Direction Inbound -Protocol TCP -LocalPort 8765 -Profile Private -Action Allow -Program $py
New-NetFirewallRule -DisplayName "Companion Base (pythonw)" -Direction Inbound -Protocol TCP -LocalPort 8765 -Profile Private -Action Allow -Program $pyw
```

If Windows shows a firewall prompt when the service first starts, allow **Private networks** only.

## 6. Start at login

```powershell
$cmd = (Resolve-Path scripts\start-companion.cmd).Path
schtasks /Create /TN "Companion Base" /SC ONLOGON /TR "`"$cmd`"" /RL LIMITED /F
schtasks /Run /TN "Companion Base"
```

The service writes its output to `prototype\companion.log`. Check that it runs:

```powershell
curl.exe http://127.0.0.1:8765/api/health
```

To stop it: `Get-Process pythonw | Stop-Process` (this stops every `pythonw` process).

## 7. Power: no sleep while plugged in, the lid does nothing

```powershell
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
```

A managed work laptop can override these settings by policy. If the laptop still sleeps, check Settings › System › Power, and ask IT.

## 8. Check from the phone

On the iPhone, on home Wi-Fi, open `http://<home-network address>:8765/api/health` in Safari. It shows `"status":"ok"` and `"model_loaded":true`.

## Daily use

| Page | Address on the laptop |
| --- | --- |
| Review | http://127.0.0.1:8765/review |
| Ask | http://127.0.0.1:8765/ask |
| Report | http://127.0.0.1:8765/report |

Each page asks once for the token and keeps it in the browser. Use `127.0.0.1`, not the home-network address, for the Ask page: the browser allows the microphone only on `localhost` or `127.0.0.1`.

To add a Space during the test, add a block to `spaces.md` in the Library folder. It shows up without a restart.

## Slow model tests

Run them by hand on this laptop to check the prompts and to measure times:

```powershell
.venv\Scripts\python scripts\make_voice_samples.py voices\en_US-lessac-medium.onnx voices\de_DE-thorsten-medium.onnx
$env:COMPANION_PIPER_EN = "voices\en_US-lessac-medium.onnx"; $env:COMPANION_PIPER_DE = "voices\de_DE-thorsten-medium.onnx"
.venv\Scripts\python -m pytest tests\test_slow_models.py --slow -s
```

Real phone recordings are better samples: put `en.m4a`, `de.m4a` and `mixed.m4a` in `tests\samples`.
