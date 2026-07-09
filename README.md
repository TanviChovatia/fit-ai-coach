# 🥗 Fit AI Coach — Personalized AI Fitness & Diet Planner

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110.0-green?logo=fastapi)
![Streamlit](https://img.shields.io/badge/Streamlit-UI-red?logo=streamlit)
![LangGraph](https://img.shields.io/badge/LangGraph-Agent-purple)
![Groq](https://img.shields.io/badge/Groq-llama--3.3--70b-orange)
![SQLite](https://img.shields.io/badge/Database-SQLite-lightblue?logo=sqlite)

**Fit AI Coach** is a fully conversational AI fitness assistant that collects your personal health profile through a natural multi-phase chat, then generates a **complete 7-day personalised diet & workout plan** tailored to your goals, medical conditions, and lifestyle. It also supports **targeted plan modifications** — change just your diet, just your workout, or anything in between — without regenerating the full plan.

---

## ✨ Features

| Feature | Description |
|---|---|
| 🗣️ **Conversational Onboarding** | Collects 17 user details across 6 natural conversation phases before generating a plan |
| 🧠 **LLM Profile Extraction** | Uses `llama-3.3-70b-versatile` to extract structured profile fields from free-form chat |
| 📋 **Full 7-Day Plan Generation** | Generates complete diet + workout + BMI + calories + tips plans without truncation |
| ✏️ **Section-Based Modifications** | Edits only the targeted section (diet / workout / tips) in parallel — without touching the rest |
| 🏥 **Medical Awareness** | Adapts plans for Diabetes, High BP, and Injuries using evidence-based rules |
| 🔒 **Persistent User Profiles** | Stores all 17 fields per user in SQLite via SQLAlchemy — resumes across sessions |
| 🎨 **Premium Streamlit UI** | Centered, scrollable ChatGPT-style chat view with quick-reply modification chips |
| 📄 **Professional PDF Export** | Generate styled, multi-page PDFs of your plans with headers, page numbers, and custom formatting |
| 📋 **Active Plan History Tab** | Retain and browse every plan ever generated or modified, each with its own PDF export |
| 📈 **Weekly Progress Tracker** | Log daily weight, monitor metrics (start, current, change), and view interactive Plotly spline charts |
| 🛒 **Categorized Grocery List** | One-click AI extraction of ingredients from your 7-day diet into a categorized shopping list |

---

## 🏗️ Project Architecture

```
fit-ai-coach/
│
├── main.py            # FastAPI backend — chat endpoint, stage machine, plan generation
├── llmmodel.py        # LLM layer — LangGraph agent, plan generator, section modifier, intent classifier
├── app.py             # Streamlit frontend — chat UI, sidebar profile card, plan accordions
│
├── modeldb.py         # SQLAlchemy database models (User, Plan)
├── db.py              # Database engine & session setup (SQLite → bottai.db)
├── updatedb.py        # DB helpers — create/update user, save plan, fetch latest plan
├── modell.py          # Pydantic request/response schemas (ChatRequest, ChatResponse)
│
├── prompt/
│   └── system.txt     # System prompt for the AI fitness assistant
│
├── requirements.txt   # Python dependencies
├── .env               # Environment variables (GROQ_API_KEY)
└── bottai.db          # SQLite database (auto-created on first run)
```

---

## 🔄 Conversational Pipeline

The bot collects profile details across **6 grouped phases** before generating a plan:

```
Phase 1 (collecting)      →  name, age, gender, height, weight, activity level
Phase 2 (goal_pending)    →  goal, diet preference (veg / non-veg / vegan)
Phase 3 (workout_pending) →  workout location, experience level, available time
Phase 4 (meals_pending)   →  meal frequency, preferred cuisine, food allergies
Phase 5 (routine_pending) →  wake-up time, sleep time
Phase 6 (medical_pending) →  medical conditions (diabetes, high BP, injury, etc.)
                           ↓
                    ✅ Full Plan Generated!
```

---

## 🧠 AI & LLM Stack

| Component | Model / Tool |
|---|---|
| Main chat agent | `llama-3.3-70b-versatile` via Groq |
| Profile field extractor | `llama-3.3-70b-versatile` (JSON mode) |
| Intent classifier | `llama-3.3-70b-versatile` (JSON mode) |
| Plan generator | `llama-3.3-70b-versatile` (max_tokens=6000) |
| Section modifier | `llama-3.3-70b-versatile` (max_tokens=4000, parallel execution) |
| Agent framework | LangGraph (StateGraph + MemorySaver) |
| Built-in tools | `bmi_calculator`, `calorie_calculator` |

---

## 🚀 Getting Started

### 1. Prerequisites

- Python 3.11 or 3.12
- A free [Groq API key](https://console.groq.com/)

### 2. Clone the Repository

```bash
git clone https://github.com/TanviChovatia/fit-ai-coach.git
cd fit-ai-coach
```

### 3. Create a Virtual Environment

```bash
python -m venv myenv

# Windows
myenv\Scripts\activate

# macOS / Linux
source myenv/bin/activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure Environment Variables

Create a `.env` file in the root directory:

```env
GROQ_API_KEY=your_groq_api_key_here
```

### 6. Run the Backend (FastAPI)

```bash
uvicorn main:app --reload
```

The API will be available at `http://127.0.0.1:8000`

### 7. Run the Frontend (Streamlit)

Open a **new terminal** and run:

```bash
streamlit run app.py
```

The UI will open in your browser at `http://localhost:8501`

---

## 🗄️ Database Schema

### `user` Table — 17 Profile Fields

| Column | Description |
|---|---|
| `user_id` | Persistent user identifier (e.g. email) |
| `name` | User's name |
| `stage` | Current onboarding phase |
| `goal` | Fitness goal (e.g. lose weight, build muscle) |
| `age` | Age in years |
| `gender` | Male / Female |
| `height` | Height in cm |
| `weight` | Weight in kg |
| `activity_level` | Sedentary / Moderate / Active |
| `diet_preference` | Vegetarian / Non-Vegetarian / Vegan |
| `workout_experience` | Beginner / Intermediate / Advanced |
| `available_time` | Minutes available per workout session |
| `food_allergies` | Food allergies or "None" |
| `meal_frequency` | Number of meals per day |
| `preferred_cuisine` | e.g. Indian, Italian, Mexican |
| `workout_location` | Gym / Home |
| `wake_up_time` | e.g. 7:00 AM |
| `sleep_time` | e.g. 11:00 PM |
| `additional_details` | Medical conditions |

### `plan` Table

| Column | Description |
|---|---|
| `user_id` | Linked user identifier |
| `name` | User's name |
| `session_id` | Session when plan was created |
| `plan_text` | Full plan text (Markdown) |
| `created_at` | Timestamp |

---

## 🔧 API Reference

### `POST /chat`

Main chat endpoint — handles onboarding, plan generation, and modifications.

**Request Body:**
```json
{
  "user_id": "user@example.com",
  "session_id": "unique-session-id",
  "message": "I want to lose weight",
  "is_returning": false
}
```

**Response:**
```json
{
  "reply": "Here is your personalized plan...",
  "is_plan": true
}
```

> `is_plan: true` signals the frontend to render the response inside plan accordions.

### `GET /get_profile?user_id=user@example.com`

Returns all 17 stored profile fields for a given user.

---

## 🏥 Medical Adaptation Rules

| Condition | Diet Adaptation | Workout Adaptation |
|---|---|---|
| **Diabetes** | Low glycemic index only — no white rice, white bread, sugar, juice, honey | Standard workouts |
| **High Blood Pressure** | No added salt, no processed food — potassium-rich foods (banana, spinach) | Moderate intensity only |
| **Injury** | No dietary restriction | No heavy compound lifts — physiotherapy-approved light exercises only |

---

## 🎨 UI Overview

- **Chat bubbles** — User and assistant messages in styled chat layout
- **Plan Accordions** — Plan rendered in expandable sections on `is_plan: True`:
  - 📊 BMI & Daily Calories
  - 🍽️ 7-Day Diet Plan
  - 🏋️ Weekly Workout Routine
  - 💧 Hydration & Recovery Tips
  - ⚠️ Safety Disclaimer
- **Sidebar Profile Card** — Shows live progress bar + all collected profile fields
- **Download Plan** — One-click download of the full plan as a `.txt` file

---

## 📄 License

This project is for educational and personal use. Feel free to fork and extend it.

---

## 🙋 Author

Made with ❤️ by **Tanvi Chovatia**
