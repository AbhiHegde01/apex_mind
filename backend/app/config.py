"""Central settings loaded from backend/.env (all keys optional)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)


def _b(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    gemini_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    groq_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    groq_base: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip().rstrip("/")
    llm_order: list[str] = field(
        default_factory=lambda: [p.strip() for p in os.getenv("LLM_ORDER", "gemini,groq").split(",") if p.strip()]
    )
    tomtom_key: str = os.getenv("TOMTOM_API_KEY", "").strip()
    factcheck_key: str = os.getenv("GOOGLE_FACTCHECK_API_KEY", "").strip()
    github_token: str = os.getenv("GITHUB_TOKEN", "").strip()
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port: int = int(os.getenv("SMTP_PORT", "587") or 587)
    smtp_user: str = os.getenv("SMTP_USER", "").strip()
    smtp_password: str = os.getenv("SMTP_PASSWORD", "").strip()
    email_from: str = os.getenv("EMAIL_FROM", "").strip()
    live_browser: bool = _b("LIVE_BROWSER", "1")
    max_extract: int = int(os.getenv("MAX_EXTRACT", "40") or 40)
    scheduler_enabled: bool = _b("SCHEDULER_ENABLED", "1")
    run_lead_minutes: int = int(os.getenv("RUN_LEAD_MINUTES", "5") or 5)
    db_path: Path = DATA_DIR / "apexmind.db"
    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36 ApexMind/1.0"

    def status(self) -> dict:
        return {
            "llm": bool(self.gemini_key or self.groq_key),
            "gemini": bool(self.gemini_key),
            "groq": bool(self.groq_key),
            "tomtom": bool(self.tomtom_key),
            "factcheck": bool(self.factcheck_key),
            "github": bool(self.github_token),
            "email": bool(self.smtp_user and self.smtp_password),
            "live_browser": self.live_browser,
            "scheduler": self.scheduler_enabled,
        }


settings = Settings()
