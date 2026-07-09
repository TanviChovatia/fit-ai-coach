
import streamlit as st
import requests
import uuid
import re
from datetime import date as date_type

try:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos
    FPDF_AVAILABLE = True
except ImportError:
    FPDF_AVAILABLE = False

try:
    import plotly.graph_objects as go
    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False

# ─────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────
API_BASE = "http://127.0.0.1:8000"
API_URL  = f"{API_BASE}/chat"

PLAN_KEYWORDS_LOWER = [
    "bmi", "7-day", "daily calorie", "workout plan", "diet plan",
    "meal plan", "fitness plan", "nutrition", "exercise plan",
    "weekly plan", "day 1", "day 2", "breakfast", "lunch", "dinner"
]

# (display_label, message_sent_to_api)
MEAL_SWAP_CHIPS = [
    ("🔄 Swap breakfast",  "Swap Monday breakfast with a lighter, healthier option"),
    ("💪 More protein",    "Increase the protein content across my meal plan"),
    ("🏋️ Easier workout",  "Make the workout plan easier and more beginner-friendly"),
    ("🍽️ Lighter dinner",  "Suggest a lighter, easier-to-digest dinner option each day"),
    ("🥦 More vegetables", "Add more vegetables and greens to my daily meals"),
    ("⚡ More calories",   "Increase my daily calorie intake by about 200-300 kcal"),
    ("🔥 Harder workout",  "Make the workout plan more challenging and intense"),
    ("😴 Bedtime snack",   "Suggest a healthy bedtime snack for each day"),
]

CATEGORY_ICONS = {
    "Proteins":              "🥩",
    "Vegetables & Fruits":   "🥦",
    "Grains & Cereals":      "🌾",
    "Dairy & Alternatives":  "🥛",
    "Fats & Oils":           "🫒",
    "Condiments & Spices":   "🧂",
    "Beverages & Others":    "🧃",
    "All Items":             "🛒",
}


# ─────────────────────────────────────────────
# Helper Functions
# ─────────────────────────────────────────────
def is_plan_response(text: str) -> bool:
    lower = text.lower()
    return sum(1 for kw in PLAN_KEYWORDS_LOWER if kw in lower) >= 2


def split_plan_sections(plan_text: str):
    sections = {"summary": "", "diet": "", "workout": "", "tips": "", "safety": ""}
    current = None
    for line in plan_text.splitlines():
        l = line.lower()
        if "bmi score" in l or "daily calorie" in l or "macronutrient" in l:
            current = "summary"
        elif "diet plan" in l:
            current = "diet"
        elif "workout" in l:
            current = "workout"
        elif "hydration" in l or "tips" in l:
            current = "tips"
        elif "safety" in l:
            current = "safety"
        if current:
            sections[current] += line + "\n"
    return sections


def extract_profile(messages: list) -> dict:
    profile = {
        "name": None, "age": None, "gender": None, "height": None,
        "weight": None, "activity": None, "goal": None,
        "diet_preference": None, "preferred_cuisine": None,
        "wake_up_time": None, "sleep_time": None,
    }
    all_text  = " ".join(m["content"] for m in messages).lower()
    user_text = " ".join(m["content"] for m in messages if m["role"] == "user")

    for pattern in [
        r"(?:my name is|i am|call me|i'm|name[:\s]+)\s*([A-Z][a-z]{1,14})",
        r"(?:name is|called|hi,? i'?m)\s+([A-Z][a-z]{1,14})",
        r"(?:name[:\-\s]+)([A-Z][a-z]{1,14})",
    ]:
        m = re.search(pattern, user_text)
        if m:
            candidate = m.group(1).strip()
            if candidate.lower() not in ("the","a","an","my","your","their","our","is","am","are","be"):
                profile["name"] = candidate.capitalize()
                break

    for pattern in [
        r"i[' ]?m\s+(\d{1,2})\s*(?:years?(?:\s+old)?|yr)",
        r"i am\s+(\d{1,2})\s*(?:years?(?:\s+old)?|yr)?",
        r"(\d{1,2})\s*(?:years?\s+old|yr\s+old|yrs?\s+old)",
        r"age[:\s\-]+(\d{1,2})\b",
        r"\bage\s+(?:is\s+)?(\d{1,2})\b",
        r"(?:i[' ]?m|am)\s+(\d{1,2})\b",
    ]:
        m = re.search(pattern, all_text)
        if m:
            age_val = int(m.group(1))
            if 10 <= age_val <= 90:
                profile["age"] = str(age_val) + " yrs"
                break

    for pattern in [
        r"(\d{3})\s*cm",
        r"height[:\s\-]+(\d{3})\b",
        r"(\d{3})\s*(?:centimeters?|centimetres?)",
        r"i[' ]?m\s+(\d{3})\s*(?:cm|tall)",
    ]:
        m = re.search(pattern, all_text)
        if m:
            h = int(m.group(1))
            if 100 <= h <= 250:
                profile["height"] = f"{h} cm"
                break

    for pattern in [
        r"(\d{2,3})\s*kg",
        r"weight[:\s\-]+(\d{2,3})\b",
        r"i weigh\s+(\d{2,3})",
    ]:
        m = re.search(pattern, all_text)
        if m:
            w = int(m.group(1))
            if 30 <= w <= 300:
                profile["weight"] = f"{w} kg"
                break

    if any(x in all_text for x in ["female","woman","girl","she/her"]):
        profile["gender"] = "Female"
    elif any(x in all_text for x in ["male","man","boy","he/him"]):
        profile["gender"] = "Male"

    if any(x in all_text for x in ["sedentary","desk job","little exercise","mostly sitting"]):
        profile["activity"] = "Sedentary"
    elif any(x in all_text for x in ["very active","highly active","athlete","train every day"]):
        profile["activity"] = "Active"
    elif any(x in all_text for x in ["moderate","moderately","few times a week","3 times","4 times"]):
        profile["activity"] = "Moderate"
    elif "active" in all_text:
        profile["activity"] = "Active"

    for kw, lbl in [
        ("lose weight","Lose Weight"),("weight loss","Lose Weight"),("fat loss","Lose Fat"),
        ("lose fat","Lose Fat"),("burn fat","Lose Fat"),
        ("build muscle","Build Muscle"),("gain muscle","Build Muscle"),("bulk up","Bulk"),
        ("bulk","Bulk"),("muscle gain","Build Muscle"),
        ("stay healthy","Stay Healthy"),("be healthy","Stay Healthy"),
        ("maintain","Maintain"),("endurance","Endurance"),("stamina","Endurance"),
        ("get fit","Get Fit"),("fitness","Get Fit"),
    ]:
        if kw in all_text:
            profile["goal"] = lbl
            break

    if "vegan" in all_text:
        profile["diet_preference"] = "Vegan"
    elif any(x in all_text for x in ["non-vegetarian","non veg","nonveg","non-veg"]):
        profile["diet_preference"] = "Non-Vegetarian"
    elif any(x in all_text for x in ["vegetarian","veggie"]):
        profile["diet_preference"] = "Vegetarian"

    return profile


def generate_plan_pdf(plan_text: str, user_name: str = "User") -> bytes:
    """Generate a formatted, multi-section PDF from plan markdown using fpdf2."""
    if not FPDF_AVAILABLE:
        return b""
    try:
        class FitAIPDF(FPDF):
            def header(self):
                self.set_fill_color(61, 107, 79)
                self.rect(0, 0, 210, 17, "F")
                self.set_font("Helvetica", "B", 12)
                self.set_text_color(255, 255, 255)
                self.set_y(5)
                safe_name = user_name.encode("latin-1", errors="replace").decode("latin-1")
                self.cell(0, 7, f"FitAI Coach  |  7-Day Personalized Plan for {safe_name}", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                self.set_text_color(0, 0, 0)
                self.ln(15)

            def footer(self):
                self.set_y(-13)
                self.set_font("Helvetica", "I", 8)
                self.set_text_color(160, 160, 160)
                self.cell(0, 8, f"FitAI Coach  |  Personalized Fitness & Diet Plan  |  Page {self.page_no()}", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        pdf = FitAIPDF()
        pdf.set_auto_page_break(auto=True, margin=18)
        pdf.set_margins(15, 22, 15)
        pdf.add_page()

        for line in plan_text.splitlines():
            safe = line.encode("latin-1", errors="replace").decode("latin-1").strip()
            if not safe:
                pdf.ln(2)
                continue

            if safe.startswith("## "):
                pdf.ln(3)
                pdf.set_fill_color(228, 240, 232)
                pdf.set_font("Helvetica", "B", 11)
                pdf.set_text_color(61, 107, 79)
                pdf.cell(0, 8, safe[3:], fill=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                pdf.set_text_color(0, 0, 0)
                pdf.ln(1)
            elif safe.startswith("### "):
                pdf.set_font("Helvetica", "B", 10)
                pdf.set_text_color(45, 70, 55)
                pdf.multi_cell(0, 6, safe[4:], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                pdf.set_text_color(0, 0, 0)
            elif safe.startswith(("- ", "* ")):
                pdf.set_font("Helvetica", "", 9)
                pdf.multi_cell(0, 5, f"   {safe}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            elif safe.startswith("**") and safe.endswith("**"):
                pdf.set_font("Helvetica", "B", 9)
                pdf.multi_cell(0, 5, safe.strip("*"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            elif safe.startswith("|"):
                pdf.set_font("Helvetica", "", 8)
                pdf.multi_cell(0, 5, safe, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            else:
                pdf.set_font("Helvetica", "", 9)
                pdf.multi_cell(0, 5, safe, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        return bytes(pdf.output())
    except Exception:
        return b""


def render_plan_accordions(content: str):
    """Render plan text as styled accordion expanders."""
    sections = split_plan_sections(content)
    if sections["summary"]:
        with st.expander("📊 BMI & Daily Calories", expanded=True):
            st.markdown(sections["summary"])
    if sections["diet"]:
        with st.expander("🍽 7-Day Diet Plan"):
            st.markdown(sections["diet"])
    if sections["workout"]:
        with st.expander("🏋️ Weekly Workout Routine"):
            st.markdown(sections["workout"])
    if sections["tips"]:
        with st.expander("💧 Hydration & Recovery Tips"):
            st.markdown(sections["tips"])
    if sections["safety"]:
        with st.expander("⚠️ Safety Disclaimer"):
            st.markdown(sections["safety"])


def send_chat_message(message: str) -> tuple[str, bool]:
    """Send a message to the FastAPI backend and return (reply, is_plan)."""
    try:
        resp = requests.post(
            API_URL,
            json={
                "session_id":   st.session_state.session_id,
                "user_id":      st.session_state.user_id,
                "message":      message,
                "is_returning": False,
            },
            timeout=90,
        )
        resp.raise_for_status()
        res = resp.json()
        bot_reply = res.get("reply", "No reply received.")
        is_plan   = res.get("is_plan", False)
        if is_plan:
            st.session_state.latest_plan  = bot_reply
            st.session_state.grocery_list = None   # Reset grocery on new plan
        # Always refresh db_profile
        if st.session_state.user_id:
            try:
                pr = requests.get(f"{API_BASE}/get_profile",
                                  params={"user_id": st.session_state.user_id}, timeout=5)
                if pr.status_code == 200:
                    pd_data = pr.json()
                    if pd_data.get("found"):
                        def _fa(v): return f"{v} yrs" if v and "yrs" not in str(v) else v
                        def _fh(v): return f"{v} cm"  if v and "cm"  not in str(v) else v
                        def _fw(v): return f"{v} kg"  if v and "kg"  not in str(v) else v
                        st.session_state.db_profile = {
                            "name":              pd_data.get("name"),
                            "age":               _fa(pd_data.get("age")),
                            "gender":            pd_data.get("gender"),
                            "height":            _fh(pd_data.get("height")),
                            "weight":            _fw(pd_data.get("weight")),
                            "activity":          pd_data.get("activity_level"),
                            "diet_preference":   pd_data.get("diet_preference"),
                            "goal":              pd_data.get("goal"),
                            "preferred_cuisine": pd_data.get("preferred_cuisine"),
                            "wake_up_time":      pd_data.get("wake_up_time"),
                            "sleep_time":        pd_data.get("sleep_time"),
                        }
            except Exception:
                pass
        return bot_reply, is_plan
    except requests.exceptions.ConnectionError:
        return "⚠️ Can't connect to backend. Run: `uvicorn main:app --reload`", False
    except requests.exceptions.Timeout:
        return "⏳ Request timed out — please try again.", False
    except Exception as e:
        return f"⚠️ Error: {e}", False


# ─────────────────────────────────────────────
# Page Config
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="FitAI Coach", page_icon="🌿", layout="wide",
    initial_sidebar_state="expanded"
)

# ─────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@300;400;500;600;700;800&family=Syne:wght@700;800&display=swap');

:root {
  --grad-page:   linear-gradient(135deg, #eef2f7 0%, #e8f0eb 40%, #ede8f5 100%);
  --grad-side:   linear-gradient(160deg, #dce8df 0%, #d4e0ee 60%, #e0d8ef 100%);
  --surface:     rgba(255,255,255,0.72);
  --surface2:    rgba(255,255,255,0.55);
  --border:      rgba(160,190,175,0.35);
  --border2:     rgba(160,190,175,0.2);

  --sage:        #6b9e7a;
  --sage-light:  #a8c9b0;
  --sage-pale:   #e4f0e8;
  --sage-dark:   #3d6b4f;
  --blue-soft:   #7ba3c8;
  --purple-soft: #a48cc4;
  --text:        #2d3f35;
  --text-mid:    #567065;
  --text-muted:  #8aaa96;

  --radius:      16px;
  --radius-sm:   10px;
}

* { box-sizing: border-box; }
html, body, [class*="css"] {
  font-family: 'Nunito', sans-serif !important;
  color: var(--text) !important;
}
#MainMenu, footer, header { visibility: hidden; }
.block-container { padding: 0 !important; }
section[data-testid="stSidebar"] > div:first-child { padding-top: 0 !important; }

/* ══════════ PAGE BACKGROUND ══════════ */
.stApp {
  background: var(--grad-page) !important;
  background-attachment: fixed !important;
}

/* ══════════ SIDEBAR ══════════ */
section[data-testid="stSidebar"] {
  background: var(--grad-side) !important;
  background-attachment: fixed !important;
  border-right: 1px solid var(--border) !important;
  backdrop-filter: blur(12px);
}

.sb-brand {
  padding: 26px 22px 18px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 16px;
}
.sb-brand h1 {
  font-family: 'Syne', sans-serif;
  font-weight: 800;
  font-size: 1.45rem;
  color: var(--sage-dark) !important;
  margin: 0;
  letter-spacing: -0.3px;
}
.sb-brand p { color: var(--text-muted); font-size: 0.76rem; margin: 4px 0 0; font-weight: 400; }

.sb-section { padding: 0 18px; margin-bottom: 14px; }
.sb-label {
  font-size: 0.64rem;
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 1.6px;
  margin-bottom: 9px;
}

/* Profile card */
.profile-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  overflow: hidden;
  backdrop-filter: blur(10px);
  box-shadow: 0 2px 16px rgba(107,158,122,0.08);
}
.profile-header {
  padding: 12px 14px;
  border-bottom: 1px solid var(--border2);
  display: flex; align-items: center; gap: 10px;
  background: rgba(255,255,255,0.4);
}
.profile-avatar {
  width: 34px; height: 34px;
  background: linear-gradient(135deg, var(--sage-pale), #dde8f5);
  border: 1px solid var(--border);
  border-radius: 9px;
  display: flex; align-items: center; justify-content: center;
  font-size: 1rem; flex-shrink: 0;
}
.profile-name     { font-weight: 700; font-size: 0.88rem; color: var(--text); }
.profile-name-sub { font-size: 0.68rem; color: var(--text-muted); }

.profile-grid {
  display: grid; grid-template-columns: 1fr 1fr;
  gap: 1px; background: var(--border2);
}
.profile-cell { background: var(--surface2); padding: 8px 12px; }
.pc-label { font-size: 0.6rem; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.8px; margin-bottom: 2px; font-weight: 600; }
.pc-val   { font-size: 0.82rem; font-weight: 600; color: var(--sage-dark); }
.pc-empty { font-size: 0.82rem; color: #c5d8cc; }

.profile-goal {
  padding: 9px 14px;
  border-top: 1px solid var(--border2);
  display: flex; align-items: center; gap: 8px;
  background: rgba(255,255,255,0.3);
}
.pg-label { font-size: 0.6rem; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.8px; font-weight: 600; }
.pg-val   { font-size: 0.82rem; font-weight: 700; color: var(--sage); }
.pg-empty { font-size: 0.8rem; color: #c5d8cc; }

/* Progress bar */
.prog-wrap {
  background: rgba(160,190,175,0.2);
  border-radius: 99px; height: 5px;
  overflow: hidden; margin: 7px 0 3px;
}
.prog-fill {
  height: 100%; border-radius: 99px;
  background: linear-gradient(90deg, var(--sage-light), var(--sage));
  transition: width 0.6s ease;
}

/* Plan cards */
.plan-ready-card {
  background: linear-gradient(135deg, rgba(168,201,176,0.3), rgba(168,201,176,0.15));
  border: 1px solid var(--sage-light);
  border-left: 3px solid var(--sage);
  border-radius: var(--radius-sm);
  padding: 11px 14px; margin-bottom: 10px;
  backdrop-filter: blur(8px);
}
.prc-title { font-size: 0.8rem; font-weight: 700; color: var(--sage-dark); margin-bottom: 2px; }
.prc-sub   { font-size: 0.7rem; color: var(--sage); }

.plan-pending-card {
  background: var(--surface2);
  border: 1px dashed var(--border);
  border-radius: var(--radius-sm);
  padding: 14px; margin-bottom: 10px; text-align: center;
  backdrop-filter: blur(8px);
}
.plan-pending-card p { font-size: 0.76rem; color: var(--text-muted); margin: 6px 0 0; }

/* Buttons */
.stButton > button {
  background: var(--surface) !important;
  color: var(--text) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-sm) !important;
  font-family: 'Nunito', sans-serif !important;
  font-weight: 600 !important;
  font-size: 0.84rem !important;
  padding: 9px 14px !important;
  width: 100% !important;
  transition: all 0.2s !important;
  backdrop-filter: blur(8px) !important;
}
.stButton > button:hover {
  background: rgba(255,255,255,0.9) !important;
  border-color: var(--sage-light) !important;
  color: var(--sage-dark) !important;
  box-shadow: 0 3px 12px rgba(107,158,122,0.15) !important;
}

.stDownloadButton > button {
  background: linear-gradient(135deg, var(--sage), #5a8c6a) !important;
  color: #ffffff !important;
  border: none !important;
  border-radius: var(--radius-sm) !important;
  font-family: 'Nunito', sans-serif !important;
  font-weight: 700 !important;
  font-size: 0.85rem !important;
  padding: 10px 14px !important;
  width: 100% !important;
  transition: all 0.2s !important;
  box-shadow: 0 2px 10px rgba(107,158,122,0.3) !important;
}
.stDownloadButton > button:hover {
  background: linear-gradient(135deg, #7aad89, #4a7a5a) !important;
  box-shadow: 0 4px 18px rgba(107,158,122,0.4) !important;
  transform: translateY(-1px) !important;
}

/* Expander */
.streamlit-expanderHeader {
  background: var(--surface2) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-sm) !important;
  color: var(--text-muted) !important;
  font-size: 0.78rem !important;
}
.streamlit-expanderContent {
  background: var(--surface2) !important;
  border: 1px solid var(--border) !important;
  border-top: none !important;
}

/* Remove border, shadow and padding from the scrollable chat container */
[data-testid="stVerticalBlockBorderWrapper"] {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
}
[data-testid="stVerticalBlockBorderWrapper"] > div {
  padding: 0 !important;
}

hr { border-color: var(--border) !important; margin: 10px 0 !important; }

/* ══════════ TABS ══════════ */
.stTabs [data-baseweb="tab-list"] {
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius) !important;
  padding: 4px !important;
  gap: 4px !important;
  backdrop-filter: blur(10px) !important;
  margin: 14px 18px 0 !important;
}
.stTabs [data-baseweb="tab"] {
  border-radius: 10px !important;
  font-family: 'Nunito', sans-serif !important;
  font-weight: 700 !important;
  font-size: 0.84rem !important;
  color: var(--text-muted) !important;
  padding: 8px 20px !important;
  background: transparent !important;
  border: none !important;
  transition: all 0.2s !important;
}
.stTabs [aria-selected="true"] {
  background: linear-gradient(135deg, var(--sage), #5a8c6a) !important;
  color: #ffffff !important;
  box-shadow: 0 2px 10px rgba(107,158,122,0.3) !important;
}
.stTabs [data-baseweb="tab-panel"] {
  padding: 0 !important;
}

/* ══════════ CHAT TOPBAR ══════════ */
.chat-topbar {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  padding: 15px 30px;
  display: flex; align-items: center; gap: 13px;
  backdrop-filter: blur(14px);
  box-shadow: 0 1px 10px rgba(107,158,122,0.07);
}
.topbar-avatar {
  width: 38px; height: 38px;
  background: linear-gradient(135deg, var(--sage-light), var(--blue-soft));
  border-radius: 11px;
  display: flex; align-items: center; justify-content: center;
  font-size: 1.05rem; flex-shrink: 0;
  box-shadow: 0 2px 8px rgba(107,158,122,0.25);
}
.topbar-title { font-family:'Syne',sans-serif; font-weight:800; font-size:0.96rem; color:var(--text); margin:0; }
.topbar-sub   { font-size:0.72rem; color:var(--text-muted); margin:2px 0 0; }
.status-dot {
  display: inline-block; width: 7px; height: 7px;
  background: var(--sage);
  border-radius: 50%;
  box-shadow: 0 0 6px rgba(107,158,122,0.6);
  margin-right: 5px;
}

/* ══════════ CHAT BODY ══════════ */
.chat-body {
  max-width: 780px;
  margin: 0 auto;
  padding: 28px 24px 8px;
}

/* Welcome */
.welcome-wrap {
  text-align: center;
  padding: 52px 20px 36px;
  max-width: 460px;
  margin: 0 auto;
}
.welcome-icon {
  width: 68px; height: 68px;
  background: linear-gradient(135deg, var(--sage-pale), #dde8f5);
  border: 1px solid var(--border);
  border-radius: 20px;
  display: flex; align-items: center; justify-content: center;
  font-size: 1.9rem;
  margin: 0 auto 20px;
  box-shadow: 0 4px 20px rgba(107,158,122,0.15);
}
.welcome-wrap h2 {
  font-family: 'Syne', sans-serif;
  font-weight: 800; font-size: 1.65rem;
  color: var(--text); margin: 0 0 10px; letter-spacing: -0.4px;
}
.welcome-wrap p { color: var(--text-mid); font-size: 0.88rem; line-height: 1.65; margin-bottom: 24px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
.chip {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 7px 15px;
  font-size: 0.79rem;
  color: var(--text-mid);
  font-weight: 500;
  backdrop-filter: blur(8px);
  box-shadow: 0 1px 4px rgba(107,158,122,0.08);
}

/* User messages */
.user-row { display: flex; justify-content: flex-end; margin-bottom: 14px; }
.user-bubble {
  background: linear-gradient(135deg, rgba(107,158,122,0.18), rgba(107,158,122,0.1));
  border: 1px solid rgba(107,158,122,0.3);
  color: var(--sage-dark);
  border-radius: 18px 18px 4px 18px;
  padding: 11px 17px;
  max-width: 70%;
  font-size: 0.88rem;
  line-height: 1.55;
  font-weight: 500;
  backdrop-filter: blur(8px);
}

/* Bot messages */
div[data-testid="stChatMessage"] {
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: 4px 18px 18px 18px !important;
  padding: 14px 18px !important;
  margin-bottom: 14px !important;
  box-shadow: 0 2px 12px rgba(107,158,122,0.07) !important;
  backdrop-filter: blur(10px) !important;
  color: var(--text) !important;
}
div[data-testid="stChatMessage"] p,
div[data-testid="stChatMessage"] li { color: var(--text-mid) !important; font-size: 0.88rem !important; line-height: 1.6 !important; }
div[data-testid="stChatMessage"] h1,
div[data-testid="stChatMessage"] h2,
div[data-testid="stChatMessage"] h3 { color: var(--text) !important; font-family: 'Syne', sans-serif !important; }
div[data-testid="stChatMessage"] strong { color: var(--sage-dark) !important; }
div[data-testid="stChatMessage"] code  { background: var(--sage-pale) !important; color: var(--sage-dark) !important; border-radius: 4px !important; }
div[data-testid="stChatMessage"] pre   { background: var(--sage-pale) !important; border: 1px solid var(--border) !important; border-radius: 10px !important; }

/* Chat input */
div[data-testid="stBottom"] {
  background: var(--surface) !important;
  border-top: 1px solid var(--border) !important;
  backdrop-filter: blur(14px) !important;
}
.stChatInput textarea {
  background: rgba(255,255,255,0.7) !important;
  border: 1px solid var(--border) !important;
  border-radius: 12px !important;
  color: var(--text) !important;
  font-family: 'Nunito', sans-serif !important;
  font-size: 0.88rem !important;
}
.stChatInput textarea:focus {
  border-color: var(--sage-light) !important;
  box-shadow: 0 0 0 3px rgba(107,158,122,0.12) !important;
}
.stChatInput textarea::placeholder { color: var(--text-muted) !important; }

/* ══════════ MEAL SWAP CHIPS SECTION ══════════ */
.chips-section {
  max-width: 780px;
  margin: 4px auto 12px;
  padding: 14px 20px;
  background: linear-gradient(135deg, rgba(228,240,232,0.6), rgba(221,232,245,0.4));
  border: 1px solid var(--border);
  border-radius: var(--radius);
  backdrop-filter: blur(8px);
}
.chips-section-title {
  font-size: 0.65rem;
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 1.4px;
  margin-bottom: 10px;
}
/* Override button style inside chip section to look like chips */
.chips-section .stButton > button {
  border-radius: 20px !important;
  padding: 6px 12px !important;
  font-size: 0.78rem !important;
  font-weight: 600 !important;
  background: rgba(255,255,255,0.8) !important;
  border: 1px solid var(--border) !important;
  color: var(--text-mid) !important;
  transition: all 0.18s !important;
}
.chips-section .stButton > button:hover {
  background: linear-gradient(135deg,rgba(107,158,122,0.18),rgba(107,158,122,0.08)) !important;
  border-color: var(--sage-light) !important;
  color: var(--sage-dark) !important;
  transform: translateY(-1px) !important;
  box-shadow: 0 3px 10px rgba(107,158,122,0.18) !important;
}

/* ══════════ GROCERY LIST SECTION ══════════ */
.grocery-section {
  max-width: 780px;
  margin: 0 auto 20px;
  padding: 18px 22px;
  background: rgba(255,255,255,0.65);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  backdrop-filter: blur(10px);
  box-shadow: 0 2px 16px rgba(107,158,122,0.06);
}
.grocery-section-title {
  font-family: 'Syne', sans-serif;
  font-weight: 800;
  font-size: 1rem;
  color: var(--text);
  margin-bottom: 14px;
}
.grocery-category {
  background: var(--sage-pale);
  border: 1px solid var(--border);
  border-left: 3px solid var(--sage);
  border-radius: var(--radius-sm);
  padding: 10px 14px;
  margin-bottom: 10px;
}
.grocery-category-title {
  font-weight: 700;
  font-size: 0.84rem;
  color: var(--sage-dark);
  margin-bottom: 6px;
}
.grocery-item {
  font-size: 0.82rem;
  color: var(--text-mid);
  padding: 2px 0;
  display: flex;
  align-items: center;
  gap: 6px;
}

/* ══════════ PLAN HISTORY ══════════ */
.history-header {
  padding: 28px 30px 16px;
}
.history-header h2 {
  font-family: 'Syne', sans-serif;
  font-weight: 800;
  font-size: 1.3rem;
  color: var(--text);
  margin: 0 0 4px;
}
.history-header p { color: var(--text-muted); font-size: 0.84rem; margin: 0; }
.history-card {
  margin: 0 24px 14px;
  border-radius: var(--radius);
  overflow: hidden;
  border: 1px solid var(--border);
  background: var(--surface);
  backdrop-filter: blur(8px);
}
.history-card-header {
  padding: 12px 18px;
  background: linear-gradient(135deg, rgba(228,240,232,0.7), rgba(221,232,245,0.5));
  border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between;
}
.hc-badge {
  background: var(--sage);
  color: white;
  border-radius: 6px;
  padding: 3px 10px;
  font-size: 0.7rem;
  font-weight: 700;
}
.hc-date { font-size: 0.76rem; color: var(--text-muted); }

/* ══════════ PROGRESS TRACKER ══════════ */
.progress-header {
  padding: 28px 30px 16px;
}
.progress-header h2 {
  font-family: 'Syne', sans-serif;
  font-weight: 800;
  font-size: 1.3rem;
  color: var(--text);
  margin: 0 0 4px;
}
.progress-header p { color: var(--text-muted); font-size: 0.84rem; margin: 0; }
.stat-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 14px 16px;
  backdrop-filter: blur(8px);
  text-align: center;
}
.stat-label { font-size: 0.63rem; color: var(--text-muted); text-transform: uppercase; letter-spacing: 1px; font-weight: 700; margin-bottom: 4px; }
.stat-value { font-size: 1.35rem; font-weight: 800; color: var(--sage-dark); font-family: 'Syne', sans-serif; }
.stat-sub   { font-size: 0.7rem; color: var(--text-muted); margin-top: 2px; }
.stat-pos   { color: #e74c3c !important; }
.stat-neg   { color: #27ae60 !important; }

.log-form {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 20px 22px;
  backdrop-filter: blur(10px);
  margin-bottom: 18px;
}
.log-form-title {
  font-family: 'Syne', sans-serif;
  font-weight: 700;
  font-size: 0.92rem;
  color: var(--text);
  margin-bottom: 14px;
}

::-webkit-scrollbar { width: 4px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--sage-light); border-radius: 2px; opacity: 0.5; }
</style>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────
# Session State
# ─────────────────────────────────────────────
if "session_id"      not in st.session_state: st.session_state.session_id      = str(uuid.uuid4())
if "user_id"         not in st.session_state: st.session_state.user_id         = ""
if "messages"        not in st.session_state: st.session_state.messages        = []
if "latest_plan"     not in st.session_state: st.session_state.latest_plan     = None
if "msg_count"       not in st.session_state: st.session_state.msg_count       = 0
if "db_profile"      not in st.session_state: st.session_state.db_profile      = {}
if "is_returning"    not in st.session_state: st.session_state.is_returning    = False
if "grocery_list"    not in st.session_state: st.session_state.grocery_list    = None
if "grocery_loading" not in st.session_state: st.session_state.grocery_loading = False

# ─────────────────────────────────────────────
# Pre-render: Grocery list generation
# (runs silently before sidebar so spinner shows at top)
# ─────────────────────────────────────────────
if st.session_state.grocery_loading and st.session_state.latest_plan:
    with st.spinner("🛒 Generating your grocery list — extracting all ingredients…"):
        try:
            user_name_g = (st.session_state.db_profile.get("name") or "User")
            resp_g = requests.post(
                f"{API_BASE}/generate_grocery_list",
                json={"plan_text": st.session_state.latest_plan, "user_name": user_name_g},
                timeout=45,
            )
            resp_g.raise_for_status()
            st.session_state.grocery_list = resp_g.json()
        except Exception:
            st.session_state.grocery_list = {
                "categories": [{"name": "Error", "items": ["Could not generate grocery list. Please try again."]}]
            }
    st.session_state.grocery_loading = False
    st.rerun()


# ─────────────────────────────────────────────
# Sidebar
# ─────────────────────────────────────────────
with st.sidebar:
    st.markdown("""
    <div class="sb-brand">
      <h1>🌿 FitAI</h1>
      <p>Personalized fitness intelligence</p>
    </div>
    """, unsafe_allow_html=True)

    # ── User Identification ──────────────────────
    st.markdown('<div class="sb-section">', unsafe_allow_html=True)
    st.markdown('<div class="sb-label">User Identification</div>', unsafe_allow_html=True)

    email_input = st.text_input(
        "Your Email (unique ID)",
        placeholder="john@example.com",
        label_visibility="collapsed",
        value=st.session_state.user_id,
    )

    def is_valid_email(e: str) -> bool:
        return bool(re.match(r"^[\w\.+\-]+@[\w\-]+\.[a-zA-Z]{2,}$", e.strip()))

    if email_input:
        email_clean = email_input.strip().lower()
        if not is_valid_email(email_clean):
            st.markdown(
                '<div style="color:#c0392b;font-size:0.73rem;margin-top:4px;">⚠️ Please enter a valid email address</div>',
                unsafe_allow_html=True
            )
        elif email_clean != st.session_state.user_id:
            st.session_state.user_id      = email_clean
            st.session_state.session_id   = str(uuid.uuid4())
            st.session_state.messages     = []
            st.session_state.latest_plan  = None
            st.session_state.msg_count    = 0
            st.session_state.is_returning = False
            st.session_state.db_profile   = {}
            st.session_state.grocery_list = None

            try:
                r = requests.get(f"{API_BASE}/get_profile", params={"user_id": email_clean}, timeout=5)
                if r.status_code == 200:
                    data = r.json()
                    if data.get("found"):
                        def _fmt_age(v): return f"{v} yrs" if v and "yrs" not in str(v) else v
                        def _fmt_h(v):   return f"{v} cm"  if v and "cm"  not in str(v) else v
                        def _fmt_w(v):   return f"{v} kg"  if v and "kg"  not in str(v) else v
                        st.session_state.db_profile = {
                            "name":              data.get("name"),
                            "age":               _fmt_age(data.get("age")),
                            "gender":            data.get("gender"),
                            "height":            _fmt_h(data.get("height")),
                            "weight":            _fmt_w(data.get("weight")),
                            "activity":          data.get("activity_level"),
                            "diet_preference":   data.get("diet_preference"),
                            "goal":              data.get("goal"),
                            "preferred_cuisine": data.get("preferred_cuisine"),
                            "wake_up_time":      data.get("wake_up_time"),
                            "sleep_time":        data.get("sleep_time"),
                        }
                        st.session_state.is_returning = True
            except Exception:
                pass
            st.rerun()

    if st.session_state.user_id:
        uid_display = st.session_state.user_id
        st.markdown(
            f'<div style="font-size:0.68rem;color:var(--text-muted);margin-top:4px;">'
            f'ID: <code style="font-size:0.65rem;">{uid_display[:28]}{"..." if len(uid_display)>28 else ""}</code></div>',
            unsafe_allow_html=True
        )
    st.markdown('</div>', unsafe_allow_html=True)
    st.markdown("<hr>", unsafe_allow_html=True)

    # ── Profile Card ─────────────────────────────
    st.markdown('<div class="sb-section">', unsafe_allow_html=True)
    st.markdown('<div class="sb-label">Your Profile</div>', unsafe_allow_html=True)

    db_p   = st.session_state.get("db_profile", {})
    chat_p = extract_profile(st.session_state.messages)
    profile = {
        "name":            db_p.get("name")            or chat_p.get("name"),
        "age":             db_p.get("age")             or chat_p.get("age"),
        "gender":          db_p.get("gender")          or chat_p.get("gender"),
        "height":          db_p.get("height")          or chat_p.get("height"),
        "weight":          db_p.get("weight")          or chat_p.get("weight"),
        "activity":        db_p.get("activity")        or db_p.get("activity_level") or chat_p.get("activity"),
        "diet_preference": db_p.get("diet_preference") or chat_p.get("diet_preference"),
        "goal":            db_p.get("goal")            or chat_p.get("goal"),
        "preferred_cuisine": db_p.get("preferred_cuisine"),
        "wake_up_time":    db_p.get("wake_up_time"),
        "sleep_time":      db_p.get("sleep_time"),
    }

    if st.session_state.get("is_returning") and db_p.get("name"):
        st.markdown(f"""
        <div style="background:linear-gradient(135deg,rgba(107,158,122,0.2),rgba(123,163,200,0.15));
                    border:1px solid rgba(107,158,122,0.45);border-left:3px solid #6b9e7a;
                    border-radius:10px;padding:9px 13px;margin-bottom:10px;">
          <div style="font-size:0.76rem;font-weight:700;color:#3d6b4f;">👋 Welcome back, {db_p['name']}!</div>
          <div style="font-size:0.69rem;color:#567065;margin-top:2px;">Your profile has been restored automatically.</div>
        </div>
        """, unsafe_allow_html=True)

    filled = sum(1 for v in profile.values() if v)
    pct    = int((filled / len(profile)) * 100)
    gicon  = "👩" if profile["gender"] == "Female" else ("👨" if profile["gender"] == "Male" else "🧑")

    def val(v):
        return f'<span class="pc-val">{v}</span>' if v else '<span class="pc-empty">—</span>'

    st.markdown(f"""
    <div class="profile-card">
      <div class="profile-header">
        <div class="profile-avatar">{gicon}</div>
        <div>
          <div class="profile-name">{profile['name'] or 'Unknown'}</div>
          <div class="profile-name-sub">{profile['gender'] or 'Not specified'}</div>
        </div>
      </div>
      <div class="profile-grid">
        <div class="profile-cell"><div class="pc-label">Age</div>{val(profile['age'])}</div>
        <div class="profile-cell"><div class="pc-label">Weight</div>{val(profile['weight'])}</div>
        <div class="profile-cell"><div class="pc-label">Height</div>{val(profile['height'])}</div>
        <div class="profile-cell"><div class="pc-label">Activity</div>{val(profile['activity'])}</div>
        <div class="profile-cell"><div class="pc-label">Diet</div>{val(profile['diet_preference'])}</div>
        <div class="profile-cell"><div class="pc-label">Cuisine</div>{val(profile['preferred_cuisine'])}</div>
        <div class="profile-cell"><div class="pc-label">Wake Up</div>{val(profile['wake_up_time'])}</div>
        <div class="profile-cell"><div class="pc-label">Sleep</div>{val(profile['sleep_time'])}</div>
      </div>
      <div class="profile-goal">
        <span style="font-size:0.95rem;">🎯</span>
        <div>
          <div class="pg-label">Goal</div>
          {'<div class="pg-val">' + profile['goal'] + '</div>' if profile['goal'] else '<div class="pg-empty">Not set yet</div>'}
        </div>
      </div>
    </div>
    <div style="font-size:0.66rem; color:var(--text-muted); margin-top:7px;">{filled}/{len(profile)} fields collected</div>
    <div class="prog-wrap"><div class="prog-fill" style="width:{pct}%;"></div></div>
    """, unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)
    st.markdown("<hr>", unsafe_allow_html=True)

    # ── Plan Section ─────────────────────────────
    st.markdown('<div class="sb-section">', unsafe_allow_html=True)
    st.markdown('<div class="sb-label">Your Plan</div>', unsafe_allow_html=True)
    if st.session_state.latest_plan:
        st.markdown("""
        <div class="plan-ready-card">
          <div class="prc-title">✅ Plan Generated</div>
          <div class="prc-sub">Your 7-day plan is ready</div>
        </div>
        """, unsafe_allow_html=True)

        # PDF download
        plan_user_name = profile.get("name") or "User"
        pdf_bytes = generate_plan_pdf(st.session_state.latest_plan, plan_user_name)
        if pdf_bytes:
            st.download_button(
                "⬇  Download Plan (PDF)",
                data=pdf_bytes,
                file_name=f"fitai_plan_{plan_user_name.lower()}_{st.session_state.session_id[:6]}.pdf",
                mime="application/pdf",
                use_container_width=True,
                key="sidebar_dl_pdf",
            )
        else:
            # Fallback to txt if fpdf2 not installed
            st.download_button(
                "⬇  Download Plan (.txt)",
                data=st.session_state.latest_plan,
                file_name=f"fitai_plan_{st.session_state.session_id[:8]}.txt",
                mime="text/plain",
                use_container_width=True,
                key="sidebar_dl_txt",
            )

        # Grocery list button
        st.markdown('<div style="margin-top:8px;"></div>', unsafe_allow_html=True)
        if not st.session_state.grocery_list:
            if st.button("🛒  Generate Grocery List", use_container_width=True, key="btn_grocery_sidebar"):
                st.session_state.grocery_loading = True
                st.rerun()
        else:
            if st.button("🔄  Regenerate Grocery List", use_container_width=True, key="btn_regrocery_sidebar"):
                st.session_state.grocery_loading = True
                st.rerun()

    else:
        st.markdown("""
        <div class="plan-pending-card">
          <div style="font-size:1.3rem;">📋</div>
          <p>Complete the chat to generate your plan</p>
        </div>
        """, unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)
    st.markdown("<hr>", unsafe_allow_html=True)

    # ── New Session ──────────────────────────────
    st.markdown('<div class="sb-section">', unsafe_allow_html=True)
    if st.button("🔄  New Session", use_container_width=True, key="new_session_btn"):
        st.session_state.messages     = []
        st.session_state.session_id   = str(uuid.uuid4())
        st.session_state.latest_plan  = None
        st.session_state.msg_count    = 0
        st.session_state.is_returning = False
        st.session_state.grocery_list = None
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)


# ─────────────────────────────────────────────
# Main Area — 3 Tabs
# ─────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["💬  Chat", "📋  Plan History", "📈  Progress Tracker"])


# ══════════════════════════════════════════════
# TAB 1 — Chat
# ══════════════════════════════════════════════
with tab1:
    st.markdown("""
    <div class="chat-topbar">
      <div class="topbar-avatar">🏋️</div>
      <div>
        <div class="topbar-title">Personal Fitness Coach</div>
        <div class="topbar-sub"><span class="status-dot"></span>AI-powered · Personalized plans · Real-time guidance</div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    col_left, col_mid, col_right = st.columns([0.05, 9.9, 0.05])

    with col_mid:
        # Internally scrollable container for chat history (like GPT)
        chat_container = st.container(height=540)

        with chat_container:
            if not st.session_state.messages:
                st.markdown("""
                <div class="welcome-wrap">
                  <div class="welcome-icon">🌿</div>
                  <h2>Your AI Fitness Coach</h2>
                  <p>Tell me about yourself and I'll build a personalized 7-day workout &amp; diet plan tailored to your goals, body, and lifestyle.</p>
                  <div class="chips">
                    <span class="chip">💪 Build muscle</span>
                    <span class="chip">🏃 Lose weight</span>
                    <span class="chip">🧘 Stay healthy</span>
                    <span class="chip">⚡ More energy</span>
                    <span class="chip">🎯 Custom goal</span>
                  </div>
                </div>
                """, unsafe_allow_html=True)

            for msg in st.session_state.messages:
                if msg["role"] == "user":
                    st.markdown(f"""
                    <div class="user-row">
                      <div class="user-bubble">{msg["content"]}</div>
                    </div>
                    """, unsafe_allow_html=True)
                else:
                    with st.chat_message("assistant", avatar="🌿"):
                        if msg.get("is_plan", False):
                            render_plan_accordions(msg["content"])
                        else:
                            st.markdown(msg["content"])

        # ── Meal Swap Quick-Reply Chips ──────────────
        if st.session_state.latest_plan and st.session_state.user_id:
            st.markdown('<div class="chips-section">', unsafe_allow_html=True)
            st.markdown('<div class="chips-section-title">⚡ Quick Modifications — Click to apply instantly</div>', unsafe_allow_html=True)

            row1_cols = st.columns(4)
            for idx, col in enumerate(row1_cols):
                label, message = MEAL_SWAP_CHIPS[idx]
                with col:
                    if st.button(label, key=f"chip_{idx}", use_container_width=True):
                        st.session_state.messages.append({"role": "user", "content": message})
                        st.session_state.msg_count += 1
                        with st.spinner(f"Applying: {label}…"):
                            bot_reply, is_plan_r = send_chat_message(message)
                        st.session_state.messages.append({"role": "assistant", "content": bot_reply, "is_plan": is_plan_r})
                        st.rerun()

            row2_cols = st.columns(4)
            for idx, col in enumerate(row2_cols):
                label, message = MEAL_SWAP_CHIPS[idx + 4]
                with col:
                    if st.button(label, key=f"chip_{idx+4}", use_container_width=True):
                        st.session_state.messages.append({"role": "user", "content": message})
                        st.session_state.msg_count += 1
                        with st.spinner(f"Applying: {label}…"):
                            bot_reply, is_plan_r = send_chat_message(message)
                        st.session_state.messages.append({"role": "assistant", "content": bot_reply, "is_plan": is_plan_r})
                        st.rerun()

            st.markdown('</div>', unsafe_allow_html=True)  # end chips-section

        # ── Grocery List Display ─────────────────────
        if st.session_state.grocery_list:
            categories = st.session_state.grocery_list.get("categories", [])
            if categories:
                st.markdown('<div class="grocery-section">', unsafe_allow_html=True)
                st.markdown('<div class="grocery-section-title">🛒 Your Weekly Grocery List</div>', unsafe_allow_html=True)

                # Render in 2-column grid
                items_html = ""
                for cat in categories:
                    cat_name = cat.get("name", "Other")
                    icon     = CATEGORY_ICONS.get(cat_name, "🛒")
                    items    = cat.get("items", [])
                    items_li = "".join(
                        f'<div class="grocery-item">✓ {item}</div>'
                        for item in items
                    )
                    items_html += f"""
                    <div class="grocery-category">
                      <div class="grocery-category-title">{icon} {cat_name}</div>
                      {items_li}
                    </div>
                    """
                st.markdown(items_html, unsafe_allow_html=True)

                # Download grocery list as text
                grocery_text = "🛒 WEEKLY GROCERY LIST — FitAI Coach\n" + "="*40 + "\n\n"
                for cat in categories:
                    grocery_text += f"\n{cat.get('name', 'Other').upper()}\n"
                    grocery_text += "\n".join(f"  - {item}" for item in cat.get("items", [])) + "\n"
                st.download_button(
                    "⬇  Download Grocery List (.txt)",
                    data=grocery_text,
                    file_name="fitai_grocery_list.txt",
                    mime="text/plain",
                    key="dl_grocery",
                )
                st.markdown('</div>', unsafe_allow_html=True)  # end grocery-section

        # ── Chat Input (inside col_mid so it stays aligned and centered) ──────────
        user_input = st.chat_input("Share your name, age, weight, height, goal…")

        if user_input:
            st.session_state.messages.append({"role": "user", "content": user_input})
            st.session_state.msg_count += 1

            send_returning_flag = st.session_state.get("is_returning", False) and st.session_state.msg_count == 1

            with st.spinner("Thinking…"):
                try:
                    resp = requests.post(
                        API_URL,
                        json={
                            "session_id":   st.session_state.session_id,
                            "user_id":      st.session_state.user_id,
                            "message":      user_input,
                            "is_returning": send_returning_flag,
                        },
                        timeout=90,
                    )
                    resp.raise_for_status()
                    res_data  = resp.json()
                    bot_reply = res_data.get("reply", "No reply received.")
                    is_plan   = res_data.get("is_plan", False)
                    if is_plan:
                        st.session_state.latest_plan  = bot_reply
                        st.session_state.grocery_list = None
                    # Refresh profile
                    if st.session_state.user_id:
                        try:
                            pr = requests.get(f"{API_BASE}/get_profile",
                                              params={"user_id": st.session_state.user_id}, timeout=5)
                            if pr.status_code == 200:
                                pd_data = pr.json()
                                if pd_data.get("found"):
                                    def _fa(v): return f"{v} yrs" if v and "yrs" not in str(v) else v
                                    def _fh(v): return f"{v} cm"  if v and "cm"  not in str(v) else v
                                    def _fw(v): return f"{v} kg"  if v and "kg"  not in str(v) else v
                                    st.session_state.db_profile = {
                                        "name":              pd_data.get("name"),
                                        "age":               _fa(pd_data.get("age")),
                                        "gender":            pd_data.get("gender"),
                                        "height":            _fh(pd_data.get("height")),
                                        "weight":            _fw(pd_data.get("weight")),
                                        "activity":          pd_data.get("activity_level"),
                                        "diet_preference":   pd_data.get("diet_preference"),
                                        "goal":              pd_data.get("goal"),
                                        "preferred_cuisine": pd_data.get("preferred_cuisine"),
                                        "wake_up_time":      pd_data.get("wake_up_time"),
                                        "sleep_time":        pd_data.get("sleep_time"),
                                    }
                        except Exception:
                            pass
                except requests.exceptions.ConnectionError:
                    bot_reply = "⚠️ Can't connect. Run: `uvicorn main:app --reload`"
                    is_plan   = False
                except requests.exceptions.Timeout:
                    bot_reply = "⏳ Timed out — please try again."
                    is_plan   = False
                except Exception as e:
                    bot_reply = f"⚠️ Error: {e}"
                    is_plan   = False

            st.session_state.messages.append({"role": "assistant", "content": bot_reply, "is_plan": is_plan})
            st.rerun()


# ══════════════════════════════════════════════
# TAB 2 — Plan History
# ══════════════════════════════════════════════
with tab2:
    st.markdown("""
    <div class="history-header">
      <h2>📋 Plan History</h2>
      <p>All your previously generated and modified plans — newest first</p>
    </div>
    """, unsafe_allow_html=True)

    if not st.session_state.user_id:
        st.info("🔒 Enter your email in the sidebar to view your plan history.")
    else:
        try:
            hist_resp = requests.get(
                f"{API_BASE}/plan_history",
                params={"user_id": st.session_state.user_id},
                timeout=10,
            )
            hist_resp.raise_for_status()
            plans = hist_resp.json()
        except Exception:
            plans = []
            st.warning("⚠️ Could not load plan history. Make sure the backend is running.")

        if not plans:
            st.markdown("""
            <div style="text-align:center;padding:60px 20px;color:var(--text-muted);">
              <div style="font-size:3rem;margin-bottom:14px;">📭</div>
              <div style="font-size:1rem;font-weight:700;margin-bottom:6px;">No plans yet</div>
              <div style="font-size:0.84rem;">Complete the chat onboarding to generate your first plan.</div>
            </div>
            """, unsafe_allow_html=True)
        else:
            for i, plan in enumerate(plans):
                created_raw = plan.get("created_at", "")
                # Format date nicely
                try:
                    from datetime import datetime as dt_parse
                    dt_obj = dt_parse.fromisoformat(created_raw)
                    date_str = dt_obj.strftime("%d %b %Y, %I:%M %p")
                except Exception:
                    date_str = created_raw[:16] if created_raw else "Unknown date"

                plan_text = plan.get("plan_text", "")
                plan_name = plan.get("name", "User")
                label = "Latest Plan" if i == 0 else f"Plan #{len(plans) - i}"

                st.markdown(f"""
                <div class="history-card">
                  <div class="history-card-header">
                    <span class="hc-badge">{label}</span>
                    <span class="hc-date">🕐 {date_str}</span>
                  </div>
                </div>
                """, unsafe_allow_html=True)

                with st.expander(f"{'📌 ' if i == 0 else ''}View Plan — {date_str}", expanded=(i == 0)):
                    render_plan_accordions(plan_text)

                    # Per-plan PDF download
                    hist_pdf = generate_plan_pdf(plan_text, plan_name)
                    if hist_pdf:
                        st.download_button(
                            f"⬇  Download this Plan as PDF",
                            data=hist_pdf,
                            file_name=f"fitai_plan_{plan_name.lower()}_{i+1}.pdf",
                            mime="application/pdf",
                            key=f"hist_pdf_{plan.get('id', i)}",
                        )


# ══════════════════════════════════════════════
# TAB 3 — Progress Tracker
# ══════════════════════════════════════════════
with tab3:
    st.markdown("""
    <div class="progress-header">
      <h2>📈 Weekly Progress Tracker</h2>
      <p>Log your daily weight and track your fitness journey over time</p>
    </div>
    """, unsafe_allow_html=True)

    if not st.session_state.user_id:
        st.info("🔒 Enter your email in the sidebar to use the progress tracker.")
    else:
        # ── Load existing progress ──────────────────
        try:
            prog_resp = requests.get(
                f"{API_BASE}/get_progress",
                params={"user_id": st.session_state.user_id},
                timeout=10,
            )
            prog_resp.raise_for_status()
            progress_data = prog_resp.json()
        except Exception:
            progress_data = []

        # ── Stats row ───────────────────────────────
        if progress_data:
            start_w   = progress_data[0]["weight"]
            current_w = progress_data[-1]["weight"]
            delta     = round(current_w - start_w, 1)
            delta_str = f"{'▲' if delta > 0 else '▼'} {abs(delta)} kg"
            delta_cls = "stat-pos" if delta > 0 else ("stat-neg" if delta < 0 else "")
            entries_n = len(progress_data)

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.markdown(f"""
                <div class="stat-card">
                  <div class="stat-label">Starting Weight</div>
                  <div class="stat-value">{start_w} kg</div>
                  <div class="stat-sub">First log</div>
                </div>""", unsafe_allow_html=True)
            with c2:
                st.markdown(f"""
                <div class="stat-card">
                  <div class="stat-label">Current Weight</div>
                  <div class="stat-value">{current_w} kg</div>
                  <div class="stat-sub">Latest log</div>
                </div>""", unsafe_allow_html=True)
            with c3:
                st.markdown(f"""
                <div class="stat-card">
                  <div class="stat-label">Total Change</div>
                  <div class="stat-value {delta_cls}">{delta_str}</div>
                  <div class="stat-sub">Since first log</div>
                </div>""", unsafe_allow_html=True)
            with c4:
                st.markdown(f"""
                <div class="stat-card">
                  <div class="stat-label">Check-ins</div>
                  <div class="stat-value">{entries_n}</div>
                  <div class="stat-sub">Total entries</div>
                </div>""", unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)

        # ── Log Entry Form ───────────────────────────
        st.markdown('<div class="log-form">', unsafe_allow_html=True)
        st.markdown('<div class="log-form-title">📝 Log Today\'s Weight</div>', unsafe_allow_html=True)

        col_date, col_weight, col_note = st.columns([1.2, 1, 2])
        with col_date:
            log_date = st.date_input("Date", value=date_type.today(), key="prog_date", label_visibility="visible")
        with col_weight:
            log_weight = st.number_input("Weight (kg)", min_value=20.0, max_value=300.0,
                                          step=0.1, format="%.1f", key="prog_weight")
        with col_note:
            log_note = st.text_input("Note (optional)", placeholder="e.g. Felt great today!",
                                      key="prog_note", label_visibility="visible")

        if st.button("✅  Log Entry", key="btn_log_progress", use_container_width=False):
            if log_weight > 0:
                try:
                    log_resp = requests.post(
                        f"{API_BASE}/log_progress",
                        json={
                            "user_id": st.session_state.user_id,
                            "date":    log_date.strftime("%Y-%m-%d"),
                            "weight":  log_weight,
                            "note":    log_note,
                        },
                        timeout=10,
                    )
                    log_resp.raise_for_status()
                    st.success(f"✅ Weight logged: **{log_weight} kg** on {log_date.strftime('%d %b %Y')}")
                    st.rerun()
                except Exception as e:
                    st.error(f"⚠️ Could not save entry: {e}")
            else:
                st.warning("Please enter a valid weight.")
        st.markdown('</div>', unsafe_allow_html=True)

        # ── Plotly Weight Chart ──────────────────────
        if progress_data and PLOTLY_AVAILABLE:
            st.markdown("<br>", unsafe_allow_html=True)
            dates   = [entry["date"] for entry in progress_data]
            weights = [entry["weight"] for entry in progress_data]
            notes   = [entry.get("note", "") for entry in progress_data]

            fig = go.Figure()

            # Shaded area under line
            fig.add_trace(go.Scatter(
                x=dates, y=weights,
                fill="tozeroy",
                fillcolor="rgba(107,158,122,0.08)",
                line=dict(color="rgba(107,158,122,0)", width=0),
                showlegend=False, hoverinfo="skip",
            ))

            # Main line + markers
            fig.add_trace(go.Scatter(
                x=dates, y=weights,
                mode="lines+markers",
                name="Weight (kg)",
                line=dict(color="#6b9e7a", width=2.5, shape="spline", smoothing=0.8),
                marker=dict(
                    size=8, color="#6b9e7a",
                    line=dict(width=2, color="white"),
                    symbol="circle",
                ),
                text=notes,
                hovertemplate="<b>%{x}</b><br>Weight: %{y} kg<br>Note: %{text}<extra></extra>",
            ))

            # Trend reference line (first weight)
            if len(weights) > 1:
                fig.add_hline(
                    y=weights[0],
                    line=dict(color="rgba(164,140,196,0.4)", width=1.5, dash="dot"),
                    annotation_text=f"Start: {weights[0]} kg",
                    annotation_position="bottom right",
                    annotation_font_size=11,
                    annotation_font_color="#a48cc4",
                )

            fig.update_layout(
                paper_bgcolor="rgba(255,255,255,0.0)",
                plot_bgcolor="rgba(255,255,255,0.55)",
                font=dict(family="Nunito, sans-serif", color="#2d3f35"),
                margin=dict(l=0, r=0, t=30, b=0),
                title=dict(
                    text="Weight Progress Over Time",
                    font=dict(family="Syne, sans-serif", size=15, color="#2d3f35"),
                    x=0, xanchor="left",
                ),
                yaxis=dict(
                    title="Weight (kg)",
                    gridcolor="rgba(160,190,175,0.2)",
                    zeroline=False,
                    tickfont=dict(size=11),
                ),
                xaxis=dict(
                    title="Date",
                    gridcolor="rgba(160,190,175,0.15)",
                    tickfont=dict(size=11),
                ),
                hovermode="x unified",
                showlegend=False,
                height=350,
            )
            st.plotly_chart(fig, use_container_width=True)

        elif progress_data and not PLOTLY_AVAILABLE:
            # Basic table fallback
            st.markdown("**Weight Log:**")
            for entry in reversed(progress_data[-10:]):
                st.markdown(f"- **{entry['date']}** — {entry['weight']} kg"
                            + (f"  *({entry['note']})*" if entry.get('note') else ""))

        elif not progress_data:
            st.markdown("""
            <div style="text-align:center;padding:50px 20px;color:var(--text-muted);">
              <div style="font-size:3rem;margin-bottom:14px;">⚖️</div>
              <div style="font-size:1rem;font-weight:700;margin-bottom:6px;">No entries yet</div>
              <div style="font-size:0.84rem;">Log your first weight above to start tracking your progress.</div>
            </div>
            """, unsafe_allow_html=True)