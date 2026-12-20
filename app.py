"""Sehat Saathi (100% free stack): Streamlit + Gemini free API + openFDA

Setup:
    pip install streamlit google-genai requests
    Get a free key (no credit card): https://aistudio.google.com/apikey
    export GEMINI_API_KEY="your-key"      # Windows: set GEMINI_API_KEY=your-key
    streamlit run app_free.py
"""
import os

import requests
import streamlit as st
from google import genai
from google.genai import types

# "gemini-flash-latest" always points to the current free Flash model.
# If you get a model error, check the model list at https://ai.google.dev/gemini-api/docs/models
MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")

DISCLAIMER = "⚠️ یہ صرف معلومات ہے، ڈاکٹر کا مشورہ نہیں۔ / This is information, not medical advice."

# ---------- Local database (add more Pakistani brands here or load from CSV) ----------
DRUGS = {
    "paracetamol": {
        "brands": ["panadol", "calpol", "disprol"],
        "uses": "Fever and mild to moderate pain",
        "how_to_take": "After food if stomach is sensitive; keep 4-6 hours between doses",
        "side_effects": "Rare at normal doses; overdose can seriously harm the liver",
        "warnings": "Do not combine with other paracetamol-containing medicines",
    },
    "amoxicillin + clavulanic acid": {
        "brands": ["augmentin", "amoclav"],
        "uses": "Bacterial infections (chest, throat, urinary, skin)",
        "how_to_take": "At the start of a meal; finish the full course",
        "side_effects": "Diarrhea, nausea, rash",
        "warnings": "Avoid if allergic to penicillin",
    },
    "omeprazole": {
        "brands": ["risek", "losec"],
        "uses": "Acidity, heartburn, stomach ulcers",
        "how_to_take": "30 minutes before breakfast on an empty stomach",
        "side_effects": "Headache, stomach upset",
        "warnings": "Long-term use should be doctor-supervised",
    },
}


# ---------- Tools (Gemini reads the docstrings to decide when to call them) ----------
def lookup_drug(name: str) -> dict:
    """Look up a medicine in the local Pakistani database by brand or generic name.

    Args:
        name: Brand name (e.g. Panadol) or salt name (e.g. paracetamol).
    """
    q = name.strip().lower()
    for salt, info in DRUGS.items():
        if q == salt or q in info["brands"] or q in salt:
            return {"found": True, "salt": salt, **info}
    return {"found": False, "message": f"'{name}' is not in the local database."}


def search_openfda(generic_name: str) -> dict:
    """Fallback: fetch official drug label info (US FDA) when a medicine is NOT in the
    local database. Use the generic/salt name in English.

    Args:
        generic_name: Generic name, e.g. ibuprofen, metformin.
    """
    # The US uses different names for a few common drugs.
    aliases = {"paracetamol": "acetaminophen", "salbutamol": "albuterol"}
    name = aliases.get(generic_name.strip().lower(), generic_name.strip().lower())
    try:
        r = requests.get(
            "https://api.fda.gov/drug/label.json",
            params={"search": f'openfda.generic_name:"{name}"', "limit": 1},
            timeout=10,
        )
        if r.status_code != 200:
            return {"found": False, "message": "No FDA label found."}
        label = r.json()["results"][0]
        pick = lambda k: (label.get(k) or ["n/a"])[0][:600]
        return {
            "found": True,
            "source": "openFDA",
            "uses": pick("indications_and_usage"),
            "warnings": pick("warnings"),
            "side_effects": pick("adverse_reactions"),
        }
    except Exception as e:
        return {"found": False, "message": f"FDA lookup failed: {e}"}


SYSTEM = f"""You are Sehat Saathi, a medicine information assistant for people in Pakistan.
- Reply in the user's language: Urdu, Roman Urdu or English. Keep it simple and short.
- For every medicine mentioned, call lookup_drug first. If it is not found, call search_openfda.
- Never invent medicine facts. If both tools fail, say so and suggest asking a pharmacist.
- Never diagnose, never prescribe, never change doses.
- End every answer with this line: {DISCLAIMER}"""

# ---------- Rule-based emergency check (runs BEFORE the AI on every message) ----------
RED_FLAGS = [
    "chest pain", "seene mein dard", "سینے میں درد",
    "can't breathe", "cannot breathe", "saans nahi", "سانس",
    "heavy bleeding", "bohat khoon", "خون",
    "unconscious", "behosh", "بے ہوش",
    "suicide", "khudkushi", "خودکشی",
]
EMERGENCY_MSG = (
    "🚨 **یہ ایمرجنسی ہو سکتی ہے۔ ابھی قریبی ہسپتال کی ایمرجنسی جائیں یا 1122 پر کال کریں۔**\n\n"
    "**This may be an emergency. Go to the nearest ER now or call 1122.**"
)


def is_emergency(text: str) -> bool:
    t = text.lower()
    return any(flag in t for flag in RED_FLAGS)


# ---------- Streamlit chat UI ----------
st.set_page_config(page_title="Sehat Saathi", page_icon="💊")
st.title("💊 Sehat Saathi")
st.caption("Type a medicine name (e.g. Panadol, Augmentin) in Urdu, Roman Urdu or English.")

api_key = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", None)
if not api_key:
    st.error("GEMINI_API_KEY not set. Get a free key at https://aistudio.google.com/apikey")
    st.stop()

if "session" not in st.session_state:
    client = genai.Client(api_key=api_key)
    # Passing Python functions as tools = the SDK runs the tool-calling loop for you.
    st.session_state.session = client.chats.create(
        model=MODEL,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM,
            tools=[lookup_drug, search_openfda],
        ),
    )
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

if prompt := st.chat_input("Medicine ka naam likhein..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        if is_emergency(prompt):
            reply = EMERGENCY_MSG
        else:
            try:
                with st.spinner("Soch raha hoon..."):
                    reply = st.session_state.session.send_message(prompt).text
            except Exception as e:
                reply = f"Sorry, the free API is busy or limited right now. Please try again in a minute.\n\n`{e}`"
        st.markdown(reply)

    st.session_state.messages.append({"role": "assistant", "content": reply})
