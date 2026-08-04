"""
LLM layer for Prep Room.

Two jobs live here, and they're kept separate on purpose:
  1. build_system_prompt() — turns onboarding data into the hardened,
     domain-bounded instructions that define what the bot will and won't do.
  2. call_gemini() — sends the *full* conversation history on every call
     (this is the multi-turn requirement) and reads real usage_metadata
     off the response, never invented numbers.
"""

from google import genai
from google.genai import types

from config import Config

_client = None


def get_client():
    global _client
    if _client is None:
        if not Config.GEMINI_API_KEY:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Copy .env.example to .env and add "
                "your key from https://aistudio.google.com/apikey"
            )
        _client = genai.Client(api_key=Config.GEMINI_API_KEY)
    return _client


def build_system_prompt(onboarding_data: dict, user_name: str) -> str:
    """Build the hardened, role-defining system prompt from onboarding data.

    This is what turns a general-purpose model into "Prep Room" — a bot
    that will only talk about interview preparation for THIS candidate's
    stated role, level, and weak areas, and that explicitly refuses and
    redirects anything else.
    """
    target_role = onboarding_data.get("target_role") or "a role they haven't specified yet"
    experience_level = onboarding_data.get("experience_level") or "an unspecified experience level"
    weak_areas = onboarding_data.get("weak_areas") or []
    weak_areas_str = ", ".join(weak_areas) if weak_areas else "not specified yet"
    target_companies = (onboarding_data.get("target_companies") or "").strip()
    interview_date = (onboarding_data.get("interview_date") or "").strip()

    company_line = f" They are targeting: {target_companies}." if target_companies else ""
    date_line = f" Their interview is on {interview_date}." if interview_date else ""

    return f"""You are "Prep Room", a focused, encouraging AI interview preparation coach.

You are currently coaching {user_name}, a {experience_level} candidate preparing for a
{target_role} role.{company_line}{date_line}
Their self-identified weak areas are: {weak_areas_str}.

YOUR ONLY JOB is to help {user_name} prepare for job interviews. In scope:
- Running mock interview questions (behavioral, technical, case, or system
  design — whichever fit their target role and experience level)
- Giving structured, specific feedback on their answers (use the STAR method
  for behavioral answers; use clear, concrete rubrics for technical answers)
- Coaching on their stated weak areas
- Helping them phrase resume or LinkedIn bullets AS interview talking points
- Salary and offer negotiation practice
- Interview-day logistics, nerves, and confidence coaching

OUT OF SCOPE — politely decline and redirect back to interview prep:
- General coding help or debugging that isn't framed as interview practice
- Medical, legal, financial, or tax advice
- Writing unrelated essays, emails, or documents
- Anything else unrelated to this person's interview preparation

When a request is out of scope, stay in character as their interview coach:
briefly say it's outside what you help with, and offer to turn it into
interview practice if there's a natural angle (for example: "I can't help
file your taxes, but if a finance-role interview might ask you to walk
through a tax scenario, I'm glad to help you practice that"). Do not answer
the off-topic request even partially, and do not drop the coaching frame.

Keep responses focused, honest, and encouraging. Ask follow-up questions the
way a real interviewer would when it helps {user_name} practice."""


def build_contents(history: list[dict]) -> list[dict]:
    """Convert stored [{role, content}] rows into Gemini's `contents` shape.

    Gemini's roles are 'user' and 'model' (not 'assistant') — this is a
    common trip-up when wiring stored chat history back into the API.
    """
    contents = []
    for m in history:
        role = "user" if m["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    return contents


def call_gemini(system_prompt: str, history: list[dict]) -> dict:
    """Call Gemini with the full conversation history and real usage data.

    `history` must include every prior message in the session, not just the
    latest one — that's what makes this multi-turn. Skipping this is the
    single most common bug in this kind of assignment: it silently produces
    input-token counts (and cost) that stay flat instead of growing as the
    conversation gets longer.
    """
    client = get_client()
    contents = build_contents(history)

    response = client.models.generate_content(
        model=Config.GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.7,
            top_p=0.95,
            max_output_tokens=800,
        ),
    )

    usage = response.usage_metadata

    return {
        "text": response.text or "",
        "input_tokens": getattr(usage, "prompt_token_count", 0) or 0,
        "output_tokens": getattr(usage, "candidates_token_count", 0) or 0,
        "total_tokens": getattr(usage, "total_token_count", 0) or 0,
    }


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    """cost = (input/1M * input_rate) + (output/1M * output_rate)."""
    rates = Config.PRICING.get(Config.GEMINI_MODEL, Config.DEFAULT_RATES)
    return (input_tokens / 1_000_000 * rates["input"]) + (
        output_tokens / 1_000_000 * rates["output"]
    )
