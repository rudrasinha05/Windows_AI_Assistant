# Windows AI Assistant — BABA V5

Existing Windows desktop/voice assistant with Gemini Live, floating HUD, local
voice components, Hermes/Claude/Codex workflows and an MCP client.

## Current desktop features

- Run `desktop_windows.bat` after installing the requirements in the project environment.
- **Apps & Connections** lists BABA integrations with honest detected/login/verified status.
- MCP supports HTTP, SSE and stdio, encrypted Windows OAuth storage and explicit local
  confirmation for changes. Zomato requires provider client approval and user sign-in.
- See [MCP setup and verification](MCP_SETUP.md) for authentication, controls and limitations.
- Gemini Live and remote agents/MCP services require internet and their existing account
  access. The local speech/Ollama path has different connectivity requirements.
- Credentials, logs, personal configuration, audio recordings, backups and `.venv`
  are intentionally excluded. Supply your own configuration locally; never commit keys.

Validation on the development laptop: 95 tests run, 91 passed, 4 skipped. The latest
connection UI refinements were additionally checked with 8 passing connection tests.
No real order/payment was made. Authenticated Zomato and live audio smoke tests remain pending.

## Existing local voice setup guide

The original guide below describes the local voice path; its offline behavior does
not apply to Gemini Live or remote MCP services.

# BABA V5 — hamesha sunne wali Hinglish assistant (Windows)

Tum bolo, BABA turant karti hai. Koi wake word nahi. Sab kuch tumhare laptop pe chalta hai (setup ke baad internet nahi chahiye).

## Kaise kaam karti hai
| Step | Kya use hota hai |
|---|---|
| Kab bole, kab chup hue | **Silero VAD** (~0.5 s chup = baat khatam) |
| Kya bola | **faster-whisper** (`small`, Hindi + English) NVIDIA GPU pe. Galat suna shabd ("ग्राम ख्लोए") bhi awaaz ke hisaab se command samjha jata hai |
| Seedhe kaam | Rules, **bina AI ke**: sabse tez |
| Baaki baatein | **Claude Code** (laptop ka login, API key nahi): smart jawab, web search, files padhna, baat yaad. Backup: Ollama `qwen2.5:3b` |
| Awaaz | **Kokoro `hf_alpha`**: Hindi female, GPU pe. Command ke fixed jawab pehle se tayyar (turant bajte hain) |

## Bolo, aur ye hoga
| Tum bolo | BABA |
|---|---|
| chrome kholo / क्रोम खोलो / open chrome | Chrome kholti hai |
| notepad, calculator, file explorer, settings, task manager, vs code kholo | wo app |
| youtube / gmail / google / whatsapp kholo | wo site |
| youtube pe kesariya chalao / koi gaana chalao | **pehla video seedha chalati hai** |
| google pe python tutorial search karo | Google search |
| downloads / documents / desktop kholo | wo folder |
| awaaz badhao / kam karo / mute | volume |
| gaana roko / next song | media |
| time kya hua / aaj kya date hai | bol ke batati hai |
| screenshot lo / lock screen | wahi |
| kuch bhi aur ("tum kaun ho", "neural network kya hai") | AI se jawab |
| **chup ho jao** | so jaati hai; sirf "baba" / "jarvis" / "uth jao" pe jaagti hai |
| **ruko** / Ctrl+Alt+S | turant bolna band |
| Ctrl+Alt+B | sula / jagao |

Jab BABA bol rahi hoti hai tab mic band rehta hai, taaki wo apni hi awaaz na sune. Use rokna ho to Ctrl+Alt+S dabao.

## Install
1. `setup_windows.bat`: libraries + models + tests + self-test (BABA khud bolke khud sunti hai).
   NVIDIA GPU ho to GPU libraries khud lagti hain (~1.3 GB extra, ek baar). Bina GPU ke bhi chalegi, par slow.
2. `launch_windows.bat` = tray me chupchaap chalegi. `stop_windows.bat` = band. `run_console.bat` = live dekho kya suna aur kitne ms laga.
3. `e2e_windows.bat` = poora test bina mic ke: doosri awaaz commands bolti hai, BABA asli me kaam karti hai,
   aur `e2e_logs\result.txt` me har command ka time likha jata hai.

## Laptop pe naapi hui speed (Lenovo IdeaPad Gaming 3, GTX 1650)
| Hissa | CPU pe | GPU pe |
|---|---|---|
| Awaaz: 1 chhota vakya | 2.2-3.8 s | ~0.35 s |
| Sunna: 3.5 s ki baat | 6.3 s | ~0.8 s |
| AI (Claude haiku): pehli awaaz | - | ~2.6-4.5 s (pehle 1.6 s me "एक सेकंड..."), web search wala ~15 s ("जी, देखती हूँ..." turant) |
| Command ka jawab ("क्रोम खोल दिया") | - | turant (pehle se tayyar) |

Poora test (`e2e_windows.bat`, asli models + asli Windows kaam), baat khatam hone se BABA ki awaaz tak:
command (Chrome, Downloads, Notepad, time, YouTube, gaana roko, search, chup/jaago) **1.3-2.9 s**,
AI wale sawaal **~3.1-3.3 s**. Isme 0.5 s wo bhi hai jo BABA ruk ke dekhti hai ki aapki baat khatam hui ya nahi.

Settings: `%USERPROFILE%\BABA-Assistant\settings.json`. Log: `%USERPROFILE%\BABA-Assistant\logs\baba.log` (har baat ka time).

## Smart dimaag (Claude)
- Ek hi Claude process chalu rehta hai, isliye har sawaal pe 6-8 s ka start-up nahi lagta aur pichli baat yaad rehti hai.
- "ये याद रखना" bolo to `BABA-Assistant\memory.md` me likh leti hai, agli baar bhi yaad.
- Safe: Claude koi command/program nahi chala sakta, files badal/mita nahi sakta, message nahi bhej sakta.
  Sirf web search, aapki Documents/Desktop/Downloads/Projects files PADHNA, aur BABA ke apne gine-chune kaam.
- `settings.json` me `claude_model`: `haiku` (tez, Claude limit kam khaata hai) ya `sonnet` (aur smart, thoda slow).
- Dhyan: ye aapki wahi Claude limit use karta hai jo AGO ke kaam me lagti hai.
