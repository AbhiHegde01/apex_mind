# Apex Mind: Context-Aware Personal News & Decision Intelligence Engine

> It doesn't show you the news. It tells you what to do about it.

Apex Mind is a **multi-agent AI system** that reads the internet every morning (≈280 headlines from 40+ outlets, plus 40 full articles), removes duplicates and filler, fact-checks every story, remembers how stories develop over days, forecasts what may happen next, and turns all of it into **decisions for one specific person**: their bike route, their stock holdings, their idle cash and their tech stack. It delivers a daily brief at 8 AM by email and in a dashboard with a chat agent.

MSRIT AI course project · LangGraph + FastAPI + React · total cost **₹0** (free tiers only).

---

## Quick start (Windows)

```powershell
.\start.ps1
```
Open **http://localhost:8000** and press **Run Agents**. The first run takes about 30–60 s.

Manual setup:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m playwright install chromium     # optional: live browser screenshots
copy .env.example .env                                     # then add keys (all optional)
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```
Frontend dev mode with hot reload, in a second terminal (opens on :5173 and proxies to :8000):
```powershell
cd frontend
npm install
npm run dev
```

### Free keys (all optional; it works without them in rule-based mode)
| Key in `backend/.env` | What it unlocks | Where |
|---|---|---|
| `GEMINI_API_KEY` | LLM reasoning: summaries, forecasts, explanations, chat | https://aistudio.google.com/apikey |
| `GROQ_API_KEY` | Fallback LLM (Llama 3.3 70B) | https://console.groq.com/keys |
| `TOMTOM_API_KEY` | Live traffic incidents and delays on your route | https://developer.tomtom.com |
| `GOOGLE_FACTCHECK_API_KEY` | Fact-check database lookups (Snopes, PolitiFact, Alt News, BOOM…) | Google Cloud console → Fact Check Tools API |
| `GITHUB_TOKEN` | Higher GitHub rate limit for Tech Radar | GitHub → Settings → Tokens (no scopes) |
| `SMTP_USER` / `SMTP_PASSWORD` | 8 AM email via Gmail | Gmail App Password: https://myaccount.google.com/apppasswords |

If Google retires the default model name, set `GEMINI_MODEL` to a current Flash model listed in AI Studio.

---

## The 9 agents

```
orchestrator → scout → distiller → verifier → chronicle ─┬→ commute ───┐
 (plans run)  (web)   (structure)  (fact-check) (memory + ├→ wealth ────┼→ advisor → email + UI
                                               forecast)  └→ techradar ─┘ (decides)
```
| Agent | What it does | Data (free) |
|---|---|---|
| **Orchestrator** | Loads your context, plans which specialists to run, runs them in parallel (LangGraph supervisor). Also powers the **chat agent**, which picks tools for each question. | — |
| **Scout** | 29 RSS feeds + targeted Google News searches built from *your* profile (holdings, city traffic, IPOs, gold). Reads full articles; a headless browser streams screenshots to Mission Control. | RSS, Google News RSS, trafilatura, Playwright |
| **Distiller** | Clusters duplicate coverage (TF-IDF), keeps outlets balanced, writes a no-fluff TL;DR, key facts, entities, sentiment, importance and *why it matters to you*. | local scikit-learn + LLM |
| **Verifier** | Credibility 0–100 = source reputation + independent corroboration + fact-check DB + clickbait detection + an LLM red-flag review. Also checks any pasted claim or WhatsApp forward against the live web. | Google Fact Check API |
| **Chronicle** | Long-term memory of **event threads** (e.g. US–Iran tensions). Links today's news to past events, reasons cause → effect, and writes scenarios with likelihoods, impacts and personal actions. It also reviews its own earlier predictions. | SQLite + LLM |
| **Commute** | Hourly rain and thunderstorm forecast at 5 points along your real route, at your departure times, plus air quality, live traffic incidents and civic news mentioning your route landmarks → **GO / CAUTION / SWITCH**. | OSRM, Open-Meteo, TomTom |
| **Wealth** | For each holding: technicals, credibility-weighted news, **compliance and governance red flags** (SEBI orders, ED, auditor exits, pledging, GSM/ASM, NSE filings) and forecast impact → a rule-based **ADD / HOLD / TRIM / EXIT / REVIEW** decision; the LLM only explains it. Also covers IPO verdicts, gold/silver/Nifty trends and an idle-cash allocation plan. | yfinance, NSE public API |
| **Tech Radar** | GitHub trending (with spam filtering), Hacker News, arXiv, Hugging Face and engineering blogs, matched to *your* skills and projects → **ADOPT / TRY / WATCH / IGNORE** on a radar, a hype filter, skills to learn, and **PATCH** alerts for vulnerable dependencies. | GitHub API, HN Algolia, arXiv, HF Hub, OSV.dev |
| **Advisor** | Collects all proposed Action Cards and **self-critiques** them (rejects any without evidence or with low confidence), ranks them, writes "Today in 30 seconds", and delivers the email and UI. | Jinja2, SMTP |

### Why the advice can be trusted (viva points)
- **Decisions use rules first and the LLM second.** Portfolio actions come from a transparent formula: `0.35·news + 0.25·technical − 0.25·compliance + 0.15·forecast`, and any hard compliance flag forces REVIEW. The LLM only explains the result.
- **Every card carries evidence links.** The Advisor rejects cards without them.
- **It runs without an LLM.** Every agent has a rule-based fallback, so it keeps working if API quotas run out.
- **Privacy:** all personal data stays in `backend/data/apexmind.db` on your laptop.
- *Educational decision support, not SEBI-registered investment advice.*

---

## UI pages
| Page | Shows |
|---|---|
| **Today** | 30-second summary, weather, Action Cards, developing stories with forecasts, the brief by category with credibility badges, and the stories filtered out as fake |
| **Mission Control** | Live LangGraph agent graph, a reasoning stream, live web activity with browser screenshots, counters, and run history with **Replay** (demo safety net if the venue Wi-Fi fails) |
| **Portfolio** | Holdings with decision chips, signal breakdown, compliance flags, evidence; markets; idle-cash pie; IPO radar |
| **Event Threads** | Storyline timelines, cause → effect chains, scenario likelihoods, self-evaluation of earlier predictions |
| **Fact Check** | Paste any claim → live verification; today's credibility distribution |
| **Tech Radar** | Interactive radar, digest, project-specific cards, dependency CVEs, skills to learn |
| **Ask Apex** | Chat: the orchestrator chooses tools (news search, portfolio, quotes, commute, threads, tech, verify) and answers with citations |
| **My Context** | Route on a map, commute times, money profile, tech stack, email and brief time |

## Daily 8 AM email
- While the backend runs, an in-process scheduler starts a run a few minutes before your **brief time** (set in My Context) and emails the result.
- To get the email even when the app isn't open, schedule this with Windows Task Scheduler:
  ```powershell
  C:\path\to\AI_Agent_Project\backend\.venv\Scripts\python.exe -m app.cli run --email
  ```
  Set "Start in" to the `backend` folder.

## Tests
```powershell
cd backend
.\.venv\Scripts\python -m pytest -q
```
The tests cover the decision rubric, compliance flags, credibility scoring, commute rain logic, dependency parsing, Advisor self-critique, and a full Distiller → Verifier → Chronicle → Advisor pipeline with a fake LLM.

## Project layout
```
backend/app/
  graph.py          LangGraph supervisor + run manager
  agents/           scout, distiller, verifier, chronicle, commute, wealth, techradar, advisor
  tools/            web/RSS, browser, geo (route/weather/traffic), market, tech, factcheck, mailer
  chat.py           tool-using chat agent (SSE)
  llm.py            Gemini → Groq router with SQLite cache
  main.py           REST + WebSocket API, serves the built frontend
  sources.yaml      feeds + source reputation table
frontend/src/pages/ Today, MissionControl, Portfolio, Threads, FactCheck, TechRadar, Chat, Profile
```
