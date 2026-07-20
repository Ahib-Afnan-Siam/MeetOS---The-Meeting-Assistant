"""Central configuration for the Meeting AI Assistant.

All runtime configuration is loaded from environment variables (.env) and
exposed as a single, cached Settings object. Keeping configuration in one
place means the rest of the codebase never calls os.getenv directly, which
makes it trivial to retarget the system at a new environment (local,
staging, production) or a new storage backend (file -> Redis -> Oracle 26ai).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Calculate backend root directory (the directory containing app/ and main.py)
BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Strongly-typed application settings.

    Every value can be overridden through an environment variable of the
    same (upper-cased) name, or through a key in the .env file.
    """

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ----- General -----------------------------------------------------
    app_name: str = "meeting-ai"
    environment: Literal["local", "staging", "production"] = "local"
    log_level: str = "INFO"
    log_json: bool = False

    # ----- Concurrency -------------------------------------------------
    # Maximum number of Google Meet sessions that may run at the same time.
    max_concurrent_sessions: int = 5

    # ----- Storage -----------------------------------------------------
    # Selects the storage backend implementation. Today only "file" is
    # implemented; "redis" and "oracle" are wired as stubs so the rest of
    # the system is already decoupled from the persistence mechanism.
    storage_backend: Literal["file", "redis", "oracle"] = "file"
    storage_root: Path = BACKEND_ROOT / "data/meetings"

    # Redis (future migration target) ----------------------------------
    redis_url: str = "redis://localhost:6379/0"
    redis_namespace: str = "meeting_ai"

    # Oracle 26ai (migration target) -----------------------------------
    oracle_dsn: str = ""
    oracle_host: str = ""
    oracle_port: int = 1521
    oracle_service: str = ""
    oracle_user: str = ""
    oracle_password: str = ""

    @property
    def computed_oracle_dsn(self) -> str:
        """Build Oracle DSN from host, port, and service name if not provided directly."""
        if self.oracle_dsn:
            return self.oracle_dsn
        if self.oracle_host and self.oracle_service:
            return f"(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST={self.oracle_host})(PORT={self.oracle_port}))(CONNECT_DATA=(SERVICE_NAME={self.oracle_service})))"
        return ""

    # DigitalOcean Spaces (Object Storage) ----------------------------
    spaces_access_key: str = ""
    spaces_secret_key: str = ""
    spaces_bucket: str = ""
    spaces_endpoint: str = ""
    spaces_key_prefix: str = ""

    # ----- Google / Playwright -----------------------------------------
    google_email: str = ""
    google_password: str = ""
    # Path to a Playwright storage_state.json holding an authenticated
    # Google session. Far safer than typing credentials on every run.
    google_storage_state: Path = BACKEND_ROOT / "auth/storage_state.json"
    headless: bool = True
    browser_channel: str = "chrome"  # use the real Chrome for Meet support

    # How the bot obtains an authenticated browser. Google blocks login on
    # browsers it detects as automated, so prefer "persistent" or "cdp":
    #   persistent -> reuse a real Chrome profile (login once by hand)
    #   cdp        -> attach to your own already-logged-in Chrome (most robust)
    #   launch     -> fresh context + storage_state (often blocked by Google)
    browser_connect_mode: Literal["persistent", "cdp", "launch"] = "persistent"
    # Master Chrome profile directory used for persistent mode. The bot makes
    # a per-session copy of this so parallel sessions don't lock each other.
    chrome_user_data_dir: Path = BACKEND_ROOT / "auth/chrome_profile"
    
    # ----- Assets ------------------------------------------------------
    # Path to fonts used for report generation/PDF rendering
    fonts_dir: Path = BACKEND_ROOT / "assets/fonts"
    # Endpoint of an externally launched Chrome started with
    # --remote-debugging-port=9222 (used only in cdp mode).
    cdp_endpoint: str = "http://localhost:9222"
    # A realistic desktop user-agent helps avoid the "unsupported browser" page.
    browser_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    browser_locale: str = "en-US"  # Keep bot browser UI locale stable
    meeting_caption_language: str = "Bengali (Bangladesh)"  # Default caption language

    join_timeout_seconds: int = 60
    # How long to stay in the meeting if no explicit end is detected.
    max_meeting_minutes: int = 180

    # ----- Audio recorder ----------------------------------------------
    audio_recording_enabled: bool = True  # Whether to record audio
    # ffmpeg input. On Linux with PulseAudio a virtual sink monitor is the
    # typical source, e.g. "meeting_sink.monitor".
    audio_input_format: str = "pulse"
    audio_input_device: str = "default"
    # PyAudio input device index. -1 = use the OS default input device.
    # Use `python -m recorder.list_devices` to find the index of e.g. VB-CABLE.
    audio_input_device_index: int = -1
    audio_sample_rate: int = 16000
    audio_channels: int = 1

    # ----- Whisper transcription ---------------------------------------
    # Engine: "faster-whisper" (recommended) or "openai-whisper".
    whisper_engine: Literal["faster-whisper", "openai-whisper"] = "faster-whisper"
    whisper_model: str = "base"
    whisper_device: str = "auto"  # auto | cpu | cuda
    whisper_compute_type: str = "int8"
    whisper_language: str = ""  # empty = auto-detect

    # ----- OpenRouter LLM ------------------------------------------------
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "meta-llama/llama-3.1-8b-instruct:free"
    openrouter_timeout_seconds: int = 120
    openrouter_max_tokens: int = 2048
    openrouter_temperature: float = 0.3

    # ----- Watchdog ---------------------------------------------------
    # Background watchdog that alerts when a pipeline stage stalls beyond
    # its expected duration.  Log-only in Phase 5A (no automatic recovery).
    watchdog_enabled: bool = True
    watchdog_join_timeout: int = 120         # JOINING stage max seconds
    watchdog_active_stall: int = 60          # ACTIVE: no progress for this long = alert
    watchdog_transcribe_timeout: int = 600   # TRANSCRIBING max seconds (10 min)
    watchdog_summarize_timeout: int = 300    # SUMMARIZING max seconds (5 min)
    watchdog_check_interval: int = 10        # seconds between watchdog checks

    # ----- Dashboard API -----------------------------------------------
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    
    # ----- JWT Auth ----------------------------------------------------
    jwt_secret_key: str = "your-secret-key-change-this-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60 * 24 * 7  # 1 week

    # ----- HRIS Auth ----------------------------------------------------
    hris_api_url: str = "http://hrisapi.prangroup.com:8083/v1/Login/UserValidationAp"  # Using actual API endpoint from curl test
    hris_auth_header: str = ""
    hris_s_key: str = ""
    bypass_hris_validation: bool = False  # Set to True to skip HRIS check in local dev

    def session_dir(self, session_id: str) -> Path:
        """Return the per-meeting output directory for a session id."""
        return self.storage_root / f"meeting_{session_id}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a process-wide cached Settings instance."""
    return Settings()  # type: ignore[call-arg]
