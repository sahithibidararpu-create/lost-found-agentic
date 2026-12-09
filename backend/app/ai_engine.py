"""Google Services Integration Module.

Integrates Google Gemini AI for semantic matching and intelligent
verification question generation, with fallback to local rule engines
when offline or when GEMINI_API_KEY is not configured.
"""
import os
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger("ai_engine")

GEMINI_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

gemini_model = None
if GEMINI_KEY:
    try:
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_KEY)
        gemini_model = genai.GenerativeModel("gemini-1.5-flash")
        logger.info("Google Gemini AI successfully initialized.")
    except Exception as e:
        logger.warning(f"Failed to initialize Google Gemini AI: {e}")

def is_google_ai_enabled() -> bool:
    return gemini_model is not None

async def ai_semantic_match_score(lost_desc: str, found_desc: str) -> Optional[float]:
    """Uses Google Gemini AI to evaluate semantic match probability between 0 and 100."""
    if not gemini_model:
        return None
    try:
        prompt = (
            f"You are a lost and found detective AI. Compare these two descriptions and respond with ONLY a single integer "
            f"between 0 and 100 representing probability that they refer to the exact same physical item.\n"
            f"Item A (Lost): {lost_desc}\n"
            f"Item B (Found): {found_desc}\n"
            f"Score (0-100):"
        )
        response = await gemini_model.generate_content_async(prompt)
        text = response.text.strip()
        score = float(text)
        return max(0.0, min(100.0, score))
    except Exception as e:
        logger.warning(f"Gemini matching error: {e}")
        return None
