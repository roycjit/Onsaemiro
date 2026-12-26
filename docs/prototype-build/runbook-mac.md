# Runbook: Mac as the Base

Read this to set up the Mac as the Base for the 14-day test, or to set it up again. Run the commands in Terminal. The Windows laptop is no longer needed; its steps are in [runbook.md](runbook.md), kept as a fallback.

Requirements: an Apple Silicon Mac (M1 or later) with at least 16 GB of memory. It stays at home, plugged in and awake for the 14 days. On an Intel Mac the models run on the processor only and are too slow.

## 1. Install the tools

1. Install Python 3.12 from python.org, or with Homebrew: `brew install python@3.12`.
2. Install Ollama from ollama.com and open it once.
3. Get the model and the code:

```sh
ollama pull qwen3.5:9b
cd ~
git clone https://github.com/<your-org>/onsaemiro.git
```

## 2. Install the service

```sh
cd ~/onsaemiro/prototype
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m piper_tts.download_voices --download-dir voices en_US-lessac-medium de_DE-thorsten-medium
.venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('large-v3-turbo')"
.venv/bin/python -m pytest -q
```

The tests must pass (the slow ones are skipped). The downloads in this step are the only internet access: at run time the service loads the model, the voices and Whisper from the Mac only.

## 3. Write the configuration

1. Find the Mac's home-network address: `ipconfig getifaddr en0`. In your router, reserve this address for the Mac (DHCP reservation), so it does not change. The phone app uses it.
2. Make a token: `.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(24))"`.
3. `cp onsaemiro.example.yaml onsaemiro.yaml`, then edit `onsaemiro.yaml`:
   - `library_dir`: for example `/Users/<you>/Documents/Onsaemiro Library`. Open this folder in Obsidian later.
   - `token`: the value from step 2. You paste it into the phone app once.
   - `listen`: `[127.0.0.1, <the Mac's address>]`. The service refuses any other address.
   - `piper_voice_en` and `piper_voice_de`: the two `.onnx` files in `voices/` (the example uses relative paths; run from `prototype/`).
   - `timezone`: leave empty for the Mac's own time zone.
   - `validation_start`: leave empty unless you are running the 14-day validation; set it on go-live day.
   - `listen`: `[127.0.0.1, auto]` follows your current Wi-Fi address; `auto` is replaced at startup.
   - `llm_api` / `api_url`: use Ollama (default) or an OpenAI-compatible server (for example `llm_api: openai`, `api_url: http://127.0.0.1:8080/v1`).
   - `tls_cert` and `tls_key`: see step 3a.

`onsaemiro.yaml` is git-ignored because it holds the token.

## 3a. HTTPS for the phone app

The iPhone gives the microphone and the offline mode only to HTTPS pages. A home certificate gives HTTPS without any outside service.

```sh
cd ~/onsaemiro/prototype
.venv/bin/python scripts/make_certs.py
security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db certs/onsaemiro-ca.pem
```

The script writes `certs/` (git-ignored); when `listen` has `auto`, the Base re-signs `base.pem` with the same home CA whenever your LAN IP changes. The second command makes the Mac trust the home certificate authority, so the Mac pages open without a warning. macOS asks for your password.

Then set in `onsaemiro.yaml`:

```yaml
tls_cert: certs/base.pem
tls_key: certs/base-key.pem
```

Keep `certs/onsaemiro-ca-key.pem` on the Mac only. The Base certificate is valid for 1 year. To renew it, or after the Mac's address changes, run the script again and restart the service. The phone needs no new step.

## 3b. Your Spaces

The service makes the Library folder on its first start. Then copy the starter Spaces into it, and edit them if you want:

```sh
cp ~/onsaemiro/prototype/spaces.example.md "<library_dir>/spaces.md"
```

## 4. Ollama: model kept loaded

```sh
launchctl setenv OLLAMA_KEEP_ALIVE -1
```

Quit Ollama from the menu bar and open it again. Then:

```sh
ollama run qwen3.5:9b "Say ok"
ollama ps
```

`ollama ps` must show `100% GPU` in the PROCESSOR column. The Mac needs no graphics setting. `launchctl setenv` does not survive a restart, but the service also sends "keep loaded" with every call, so the model stays loaded after the first one.

## 5. Start at login

```sh
cd ~/onsaemiro/prototype
sh scripts/install-mac-agent.sh
curl https://127.0.0.1:8765/api/health
```

The health call must show `"status":"ok"` and `"model_loaded":true`. The service writes its output to `~/onsaemiro/prototype/onsaemiro.log`. If the service stops, macOS starts it again after 30 seconds. This also covers a login while the Mac is away from home and the home address is missing.

Restart it, for example after a config change: `launchctl kickstart -k gui/$(id -u)/com.onsaemiro.base`.

Build and install the Mac app (needs Xcode Command Line Tools and Go):

```sh
cd ~/onsaemiro/macapp
sh build.sh --install
open /Applications/Onsaemiro.app
```

In the app, click the iPhone icon in the toolbar (**Connect iPhone**) and scan the QR code with the iPhone Camera. The phone pairs automatically; install the certificate profile from the sheet first if you use the home Wi-Fi route without Tailscale. Add the page to the Home Screen when Safari offers it.

## 6. Firewall

The first time the service starts, macOS can ask whether Python may accept incoming connections. Click **Allow**.

The macOS firewall cannot limit an app to one network. Two things protect the service instead: it listens only on the home address and on 127.0.0.1, and every call except health needs the token.

## 7. Keep the Mac awake

```sh
sudo pmset -c sleep 0 disksleep 0
```

Also turn on "Prevent automatic sleeping on the power adapter when the display is off". Find it in System Settings, under Displays › Advanced, or under Battery › Options. The place differs between macOS versions.

A MacBook sleeps when you close the lid, unless an external display is connected. Keep the lid open during the test.

## 8. The phone app

Install the app on the iPhone with the [phone app guide](phone-app.md). It takes about 10 minutes. The Shortcuts ([Shortcuts guide](shortcuts-guide.md)) are a backup only.

## Daily use

On the phone, use the app. On the Mac, use these pages:

| Page | Address on the Mac |
| --- | --- |
| Review | https://127.0.0.1:8765/review |
| Ask | https://127.0.0.1:8765/ask |
| Report | https://127.0.0.1:8765/report |

Each page asks once for the token and keeps it in the browser. Talk mode on the Ask page works at `127.0.0.1`: the browser asks once for the microphone.

To add a Space during the test, add a block to `spaces.md` in the Library folder (or copy `spaces.example.md` as a starting point). It shows up without a restart. To-dos are at `/todos` and in the Mac app's To-dos page.

## Slow model tests

Run them to check the prompts and to measure the times against the targets:

```sh
cd ~/onsaemiro/prototype
.venv/bin/python scripts/make_voice_samples.py voices/en_US-lessac-medium.onnx voices/de_DE-thorsten-medium.onnx
ONSAEMIRO_PIPER_EN=voices/en_US-lessac-medium.onnx ONSAEMIRO_PIPER_DE=voices/de_DE-thorsten-medium.onnx \
  .venv/bin/python -m pytest tests/test_slow_models.py --slow -s
```

## If the Mac fails

Switch to the Windows laptop with a cold switch: stop the service on the Mac (`launchctl bootout gui/$(id -u)/com.onsaemiro.base`), copy the whole Library folder to the laptop, set it up with [runbook.md](runbook.md), and change the address in the Shortcuts. Never run both at once. Check your employer's rules before your Library goes onto the work laptop.
