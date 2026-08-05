import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")

    # Left blank by default; app.py fills this in with a path inside the
    # Flask instance folder if no DATABASE_URL is provided.
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
    # NOTE: Google has started returning 404 "no longer available to new
    # users" for the entire Gemini 2.5 generation (and 1.5 before it) on
    # freshly created API keys, even though it isn't formally deprecated
    # yet. gemini-3.1-flash-lite is confirmed working for new keys as of
    # August 2026 and is the cheapest model in that generation, so it's
    # the default here. If you're on an older key that still has 2.5
    # access, gemini-2.5-flash-lite is slightly cheaper (see PRICING below).
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")

    SESSION_COST_CAP_USD = float(os.environ.get("SESSION_COST_CAP_USD", "0") or 0)

    # ------------------------------------------------------------------
    # Pricing constants — USD per 1,000,000 tokens, Standard/Paid tier,
    # text input/output.
    #
    # Source: https://ai.google.dev/gemini-api/docs/pricing
    # Verified: August 4, 2026.
    #
    # Google changes these regularly (three model generations shipped in
    # the few months before this was written). Re-check the pricing page
    # yourself before trusting this for anything beyond a class project —
    # that verification step is the actual point of this assignment.
    # ------------------------------------------------------------------
    PRICING = {
        "gemini-3.1-flash-lite": {"input": 0.25, "output": 1.50},
        "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
        "gemini-3-flash-preview": {"input": 0.50, "output": 3.00},
        # 2.5-generation models: cheaper, but Google is now returning 404s
        # for these on newly created API keys/projects (confirmed August
        # 2026 — see note above). Keep pricing here in case your key still
        # has access, or for reference.
        "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
        "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    }

    # Fallback used only if GEMINI_MODEL is set to something not in the
    # table above, so a typo or a new model name never silently reports
    # $0.00 instead of a real (if slightly stale) estimate.
    DEFAULT_RATES = {"input": 0.10, "output": 0.40}
