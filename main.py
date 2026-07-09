import re
import logging
from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session

from db import SessionLocal, engine, Base
from modeldb import User
from modell import ChatRequest, ChatResponse, GroceryRequest, ProgressRequest
from llmmodel import chat_reply, generate_full_plan, modify_plan_sections, extract_profile_fields_via_llm, classify_and_analyze_message, generate_grocery_list_from_plan
from updatedb import create_or_update_user, save_plan, get_latest_plan_by_identity, get_all_plans_by_user, log_progress_entry, get_progress_entries

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)
app = FastAPI()

REQUIRED_FIELDS = [
    "name",
    "age",
    "gender",
    "height",
    "weight",
    "activity_level",
    "goal",
    "diet_preference",
    "workout_experience",
    "available_time",
    "food_allergies",
    "meal_frequency",
    "preferred_cuisine",
    "workout_location",
    "wake_up_time",
    "sleep_time",
    "additional_details"
]

def is_profile_complete(user) -> bool:
    if not user:
        return False
    for field in REQUIRED_FIELDS:
        val = getattr(user, field, None)
        if field == "additional_details" and val is not None:
            continue
        if val is None or str(val).strip() == "":
            return False
    return True

def get_missing_fields(user) -> list[str]:
    if not user:
        return REQUIRED_FIELDS
    missing = []
    for field in REQUIRED_FIELDS:
        val = getattr(user, field, None)
        if field == "additional_details":
            if val is None:
                missing.append("medical conditions/restrictions")
            continue
        if val is None or str(val).strip() == "":
            missing.append(field.replace("_", " "))
    return missing


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# =========================
# INTELLIGENCE LAYER
# =========================

def calculate_bmi(weight, height):
    try:
        w = float(re.findall(r"\d+", str(weight))[0])
        h = float(re.findall(r"\d+", str(height))[0])
        return w / ((h / 100) ** 2)
    except Exception:
        return None


def auto_correct_goal(user):
    try:
        bmi = calculate_bmi(user.weight, user.height)
        goal = (user.goal or "").lower()

        if not bmi:
            return user.goal, None, None, None

        if bmi < 18.5:
            category = "underweight"
        elif bmi < 25:
            category = "normal"
        elif bmi < 30:
            category = "overweight"
        else:
            category = "obese"

        corrected_goal = user.goal
        reason = None

        if any(x in goal for x in ["lose", "fat", "cut", "reduce"]) and bmi < 18.5:
            corrected_goal = "gain healthy weight"
            reason = "Your BMI indicates you are underweight."

        if any(x in goal for x in ["gain", "bulk", "increase"]) and bmi > 25:
            corrected_goal = "lose fat"
            reason = "Your BMI indicates you are overweight."

        elif any(x in goal for x in ["muscle", "strength"]) and bmi < 17:
            corrected_goal = "gain weight first then build muscle"
            reason = "You need to build base body weight first."

        return corrected_goal, bmi, category, reason

    except Exception:
        return user.goal, None, None, None


def detect_recomposition(user, bmi):
    goal = (user.goal or "").lower()
    activity = (user.activity_level or "").lower()

    if bmi and 20 <= bmi <= 27 and ("lose" in goal or "gain" in goal):
        return True, "body recomposition (lose fat + build muscle)"

    if bmi and 20 <= bmi <= 27 and activity in ["moderate", "active"]:
        return True, "body recomposition (lose fat + build muscle)"

    return False, None


def medical_adjustments(user):
    medical = str(user.additional_details or "").lower()

    restrictions = []
    tips = []

    if "diabetes" in medical:
        restrictions.append("Avoid high sugar foods")
        tips.append("Prefer low glycemic index foods")

    if "bp" in medical or "hypertension" in medical:
        restrictions.append("Reduce salt intake")
        tips.append("Focus on heart-friendly foods")

    if "injury" in medical:
        restrictions.append("Avoid heavy workouts")
        tips.append("Focus on recovery exercises")

    # NEW CONDITIONS
    if "pcos" in medical or "pcod" in medical:
        restrictions.append("Avoid excessive sugar and highly processed foods")
        tips.append("Prefer high-fiber meals, balanced protein, and steady meal timing")

    if "thyroid" in medical or "hypothyroid" in medical or "hyperthyroid" in medical:
        restrictions.append("Keep meals balanced and avoid extreme calorie restriction")
        tips.append("Focus on consistent meal timing and nutrient-dense foods")

    if "cholesterol" in medical:
        restrictions.append("Limit fried foods, trans fats, and excess saturated fat")
        tips.append("Prefer oats, fruits, vegetables, legumes, and heart-friendly fats")

    if "anemia" in medical or "anaemia" in medical or "iron deficiency" in medical:
        restrictions.append("Avoid low-iron meal patterns")
        tips.append("Include iron-rich foods and combine them with vitamin C sources")

    if "pregnancy" in medical:
        restrictions.append("Avoid very intense workouts and unsafe food choices")
        tips.append("Prefer gentle activity, adequate hydration, and nutrient-dense meals")

    if "postpartum" in medical or "post partum" in medical or "after delivery" in medical:
        restrictions.append("Avoid overly aggressive calorie cuts and intense recovery workouts")
        tips.append("Focus on recovery, hydration, protein, and gradual exercise progression")

    if "acidity" in medical or "gerd" in medical or "acid reflux" in medical:
        restrictions.append("Avoid very spicy, oily, and acidic trigger foods")
        tips.append("Prefer lighter meals and avoid very heavy late-night eating")

    if "lactose intolerance" in medical or "lactose" in medical:
        restrictions.append("Avoid lactose-containing dairy foods")
        tips.append("Use lactose-free or dairy-free alternatives")

    if "gluten intolerance" in medical or "gluten" in medical or "celiac" in medical or "coeliac" in medical:
        restrictions.append("Avoid gluten-containing foods like wheat-based items")
        tips.append("Use naturally gluten-free grains and ingredients")

    # remove duplicates while keeping order
    restrictions = list(dict.fromkeys(restrictions))
    tips = list(dict.fromkeys(tips))

    return restrictions, tips


def confidence_score(user, corrected_goal, recomposition):
    score = 100
    if not user.age:
        score -= 10
    if not user.activity_level:
        score -= 10
    if not user.diet_preference:
        score -= 10
    if corrected_goal != (user.goal or ""):
        score -= 5
    if recomposition:
        score -= 5
    return max(score, 60)


# =========================
# EXTRA FIELD HELPERS
# =========================

def normalize_time_string(raw: str) -> str:
    if not raw:
        return raw
    return re.sub(r"\s+", " ", raw.strip()).upper()


def extract_extra_details(text: str) -> dict:
    data = {}
    lower = text.lower().strip()

    # workout experience
    if any(x in lower for x in ["beginner", "new to workout", "just started", "no experience"]):
        data["workout_experience"] = "Beginner"
    elif any(x in lower for x in ["intermediate", "some experience"]):
        data["workout_experience"] = "Intermediate"
    elif any(x in lower for x in ["advanced", "experienced", "training for years"]):
        data["workout_experience"] = "Advanced"

    # available time
    m = re.search(r"(\d{1,3})\s*(min|mins|minutes)\b", lower)
    if m:
        data["available_time"] = f"{m.group(1)} min"
    else:
        h = re.search(r"(\d{1,2})\s*(hour|hours|hr|hrs)\b", lower)
        if h:
            data["available_time"] = f"{int(h.group(1)) * 60} min"

    # food allergies
    if lower in ["none", "no", "no allergy", "no allergies"]:
        data["food_allergies"] = "None"
    else:
        allergy_keywords = [
            "peanut", "peanuts", "nuts", "almond", "milk", "dairy",
            "lactose", "gluten", "soy", "egg", "eggs", "fish", "shellfish"
        ]
        found = [a for a in allergy_keywords if a in lower]
        if found:
            data["food_allergies"] = ", ".join(sorted(set(found)))

    # meal frequency
    m = re.search(r"(\d{1,2})\s*(meals?|times?)\b", lower)
    if m:
        data["meal_frequency"] = m.group(1)

    # preferred cuisine
    known_cuisines = [
        "gujarati", "punjabi", "south indian", "north indian", "indian",
        "jain", "maharashtrian", "bengali", "rajasthani",
        "mediterranean", "italian", "mexican", "chinese", "thai",
        "korean", "japanese", "american", "continental", "middle eastern"
    ]
    for c in known_cuisines:
        if c in lower:
            data["preferred_cuisine"] = c.title()
            break

    if "preferred_cuisine" not in data:
        m = re.search(r"([a-zA-Z ]{3,30})\s*(?:cuisine|food|style)$", lower)
        if m:
            data["preferred_cuisine"] = m.group(1).strip().title()

    # workout location
    if lower in ["gym", "home"]:
        data["workout_location"] = lower.capitalize()
    elif "gym" in lower:
        data["workout_location"] = "Gym"
    elif "home" in lower:
        data["workout_location"] = "Home"

    # wake up
    m = re.search(r"wake(?:\s*up)?(?:\s*at)?\s*([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)", lower)
    if m:
        data["wake_up_time"] = normalize_time_string(m.group(1))

    # sleep
    m = re.search(r"(?:sleep|bedtime)(?:\s*at)?\s*([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)", lower)
    if m:
        data["sleep_time"] = normalize_time_string(m.group(1))

    return data


def get_next_extra_question(user):
    steps = [
        ("workout_experience", "What is your workout experience level? Beginner, Intermediate, or Advanced?"),
        ("available_time", "How much time can you give daily for exercise? For example: 30 min, 45 min, or 1 hour."),
        ("food_allergies", "Do you have any food allergies? If yes, tell me clearly. If not, reply 'None'."),
        ("meal_frequency", "How many meals do you prefer in a day? For example: 3, 4, or 5."),
        ("preferred_cuisine", "What cuisine do you prefer most for your diet plan? For example: Indian, Gujarati, South Indian, Punjabi, Mediterranean."),
        ("workout_location", "Do you prefer gym workout or home workout?"),
        ("wake_up_time", "What time do you usually wake up?"),
        ("sleep_time", "What time do you usually sleep?")
    ]
    for field, question in steps:
        if not getattr(user, field, None):
            return field, question
    return None, None


def strip_tags(reply: str) -> str:
    reply = re.sub(r"GOAL_DETECTED:[^\n]*", "", reply).strip()
    reply = re.sub(r"MEDICAL_DETECTED:[^\n]*", "", reply).strip()
    return reply.strip()


def extract_details(text: str) -> dict:
    data = {}
    lower = text.lower()

    # --- Name ---
    name_match = re.search(
        r"(?:my name is|i am|i'm|im|call me|name\s*[:\-]\s*)\s*([a-zA-Z]{2,20})\b",
        lower
    )
    if name_match:
        candidate = name_match.group(1).capitalize()
        skip = {"the", "a", "an", "my", "your", "going", "trying", "fine", "good", "well",
                "here", "this", "that", "happy", "ready", "female", "male", "old", "years"}
        if candidate.lower() not in skip:
            data["name"] = candidate
    if "name" not in data:
        cap = re.search(r"(?<![.\w])([A-Z][a-z]{2,14})(?![\w])", text)
        if cap:
            skip_cap = {"The", "Hi", "Hey", "Hello", "Yes", "No", "Ok", "Okay", "Sure", "Age",
                        "Male", "Female", "Please", "Weight", "Height", "Goal", "Diet", "Name",
                        "User", "Veg", "Good", "Fine", "Well", "Lose", "Build", "Stay", "Run"}
            if cap.group(1) not in skip_cap:
                data["name"] = cap.group(1)

    # --- Age ---
    age_match = re.search(
        r"(?:i am\s+|age\s*[:\-]?\s*|i'm\s*)(\d{1,2})\b(?!\s*(?:kg|cm|kilo))"
        r"|(\d{1,2})\s*(?:years?\s*old|yr\s*old|yrs?\s*old)"
        r"|(\d{1,2})\s*(?:years?|yrs?)\b"
        r"|\bage\s+(?:is\s+)?(\d{1,2})\b"
        r"|^(\d{1,2})$",
        lower.strip()
    )
    if age_match:
        raw = next(g for g in age_match.groups() if g is not None)
        if 10 <= int(raw) <= 90:
            data["age"] = str(raw)

    # --- Height & Weight ---
    height = re.search(r"(\d{3})\s*cm", lower)
    if height:
        data["height"] = str(height.group(1))

    weight = re.search(r"(\d{2,3})\s*kg", lower)
    if weight:
        data["weight"] = str(weight.group(1))

    # --- Gender ---
    if any(x in lower for x in ["female", "woman", "girl"]):
        data["gender"] = "Female"
    elif any(x in lower for x in ["male", "man", "boy"]):
        data["gender"] = "Male"

    # --- Activity ---
    if any(x in lower for x in ["sedentary", "not very active", "mostly sitting", "desk job", "little exercise"]):
        data["activity_level"] = "Sedentary"
    elif any(x in lower for x in ["very active", "highly active", "athlete", "train every day", "workout daily"]):
        data["activity_level"] = "Active"
    elif any(x in lower for x in ["moderate", "moderately", "sometimes", "few times a week", "3 times", "4 times", "3-4 times"]):
        data["activity_level"] = "Moderate"

    return data


def says_same_goal(text: str) -> bool:
    lower = text.lower()
    return any(p in lower for p in [
        "same", "same goal", "keep", "keep it", "yes same", "yes keep",
        "same one", "old goal", "previous goal", "no change", "as before"
    ])


def says_new_goal(text: str) -> bool:
    lower = text.lower()
    return any(p in lower for p in [
        "new goal", "different", "change", "want to", "i want", "new one",
        "no ", "not same", "different goal"
    ])


def wants_show_plan(text: str) -> bool:
    lower = text.lower()
    return any(p in lower for p in [
        "show my plan", "see my plan", "display my plan", "view my plan",
        "give me my plan", "my plan", "my chart", "old plan", "old chart",
        "previous plan", "previous chart", "same plan", "same chart",
        "last plan", "last chart"
    ])



def is_plan_modification_request(text: str) -> bool:
    lower = text.lower().strip()
    if not lower:
        return False

    direct_phrases = [
        "change breakfast", "change lunch", "change dinner", "swap breakfast",
        "swap lunch", "swap dinner", "make workout easier", "make it vegetarian",
        "make it vegan", "remove eggs", "reduce calories", "increase calories",
        "lower calories", "fewer calories", "more protein", "less protein",
        "remove", "replace", "swap", "change only", "edit my plan", "modify my plan",
        "update my plan", "adjust my plan", "tweak my plan", "improve my plan",
        "make breakfast", "make lunch", "make dinner", "easier workout",
        "harder workout", "lighter dinner", "heavier breakfast"
    ]
    if any(p in lower for p in direct_phrases):
        return True

    has_action = any(w in lower for w in [
        "change", "swap", "replace", "remove", "avoid", "exclude", "add",
        "increase", "decrease", "reduce", "lower", "raise", "make",
        "edit", "modify", "update", "adjust", "tweak"
    ])
    has_target = any(w in lower for w in [
        "breakfast", "lunch", "dinner", "snack", "meal", "diet", "workout",
        "exercise", "calories", "protein", "carbs", "fat", "vegetarian",
        "vegan", "non-veg", "non veg", "egg", "eggs", "paneer", "chicken"
    ])
    return has_action and has_target


def build_modification_request(raw_text: str) -> str:
    lower = raw_text.lower().strip()
    instructions = []

    for meal in ["breakfast", "lunch", "dinner", "snack"]:
        if f"change {meal} only" in lower or f"only change {meal}" in lower:
            instructions.append(f"Modify only the {meal} across the plan. Keep all other meals and workout as similar as possible unless needed for consistency.")
        elif f"change {meal}" in lower:
            instructions.append(f"Change the {meal} in the plan while keeping the rest as similar as possible.")
        if f"swap {meal}" in lower:
            instructions.append(f"Swap or replace the current {meal} with suitable alternatives that still fit the user's profile.")

    if "make workout easier" in lower or "easier workout" in lower or "easy workout" in lower:
        instructions.append("Make the workout easier: reduce intensity, simplify exercises, and keep it beginner-friendly and realistic.")
    if "make workout harder" in lower or "harder workout" in lower:
        instructions.append("Make the workout more challenging while keeping it safe and practical.")

    if "make it vegetarian" in lower or "make plan vegetarian" in lower:
        instructions.append("Convert the whole diet plan to vegetarian and remove all non-vegetarian foods.")
    if "make it vegan" in lower or "make plan vegan" in lower:
        instructions.append("Convert the whole diet plan to vegan and remove all animal-based foods.")
    if "make it non vegetarian" in lower or "make it non-vegetarian" in lower or "make plan non vegetarian" in lower:
        instructions.append("Convert the whole diet plan to non-vegetarian while keeping it balanced and practical.")

    cal_delta = re.search(r"(?:reduce|decrease|lower|cut)\s+calories\s+(?:by\s+)?(\d{2,4})", lower)
    if cal_delta:
        instructions.append(f"Reduce the daily calories by about {cal_delta.group(1)} kcal while keeping nutrition balanced.")
    cal_plus = re.search(r"(?:increase|raise|add)\s+calories\s+(?:by\s+)?(\d{2,4})", lower)
    if cal_plus:
        instructions.append(f"Increase the daily calories by about {cal_plus.group(1)} kcal while keeping nutrition balanced.")

    remove_items = sorted(set(re.findall(r"(?:remove|avoid|exclude|no)\s+([a-zA-Z][a-zA-Z\- ]{1,30})", lower)))
    for item in remove_items:
        cleaned = item.strip(" .,!?")
        if cleaned and cleaned not in {"change", "swap", "make", "reduce", "increase"}:
            instructions.append(f"Remove {cleaned} from the plan and replace it with suitable alternatives.")

    if "remove eggs" in lower or "no eggs" in lower or "without eggs" in lower:
        instructions.append("Remove eggs completely and replace them with suitable alternatives.")

    protein_delta = re.search(r"(?:increase|raise|add)\s+protein\s+(?:by\s+)?(\d{1,3})", lower)
    if protein_delta:
        instructions.append(f"Increase protein by about {protein_delta.group(1)} grams if practical.")
    elif "more protein" in lower or "high protein" in lower:
        instructions.append("Increase protein in the plan while keeping calories aligned with the goal.")

    if "less oil" in lower or "low oil" in lower:
        instructions.append("Keep meals lower in oil.")
    if "less spicy" in lower or "mild" in lower:
        instructions.append("Keep meals mildly spiced.")
    if "lighter dinner" in lower:
        instructions.append("Make dinner lighter and easier to digest.")
    if "heavier breakfast" in lower:
        instructions.append("Make breakfast more filling.")

    instructions = list(dict.fromkeys(instructions))
    if not instructions:
        return raw_text

    return (
        f"Original user modification request: {raw_text}\n\n"
        f"Structured modification instructions:\n- " + "\n- ".join(instructions)
    )




PLAN_SECTION_ORDER = ["summary", "diet", "workout", "tips"]


def split_plan_sections(text: str) -> dict:
    sections = {key: [] for key in PLAN_SECTION_ORDER}
    if not text or not text.strip():
        return {key: "" for key in PLAN_SECTION_ORDER}

    current = "summary"
    heading_re = re.compile(r"^\s*##\s+(.*)$")

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        match = heading_re.match(line)

        if match:
            heading = match.group(1).strip().lower()

            if any(x in heading for x in ["bmi", "daily calorie", "daily calories", "daily calorie requirement", "macronutrient", "macronutrients"]):
                current = "summary"
            elif "diet plan" in heading:
                current = "diet"
            elif "workout" in heading:
                current = "workout"
            elif any(x in heading for x in ["tips", "hydration", "recovery", "safety disclaimer", "safety"]):
                current = "tips"

        sections[current].append(raw_line)

    cleaned = {}
    for key in PLAN_SECTION_ORDER:
        cleaned[key] = "\n".join(sections[key]).strip()
    return cleaned


def merge_plan_sections(sections: dict) -> str:
    merged = []
    for key in PLAN_SECTION_ORDER:
        part = (sections or {}).get(key, "")
        if part and part.strip():
            merged.append(part.strip())
    return "\n\n".join(merged).strip()


def detect_target_sections(text: str) -> list[str]:
    lower = text.lower()
    targets = []

    if any(x in lower for x in [
        "breakfast", "lunch", "dinner", "snack", "meal", "diet", "food",
        "vegetarian", "vegan", "non vegetarian", "non-vegetarian", "non veg",
        "replace meal", "swap meal", "remove eggs", "remove egg", "egg", "eggs",
        "ingredient", "cuisine", "paneer", "chicken"
    ]):
        targets.append("diet")

    if any(x in lower for x in [
        "workout", "exercise", "training", "gym", "home workout", "home workout",
        "make workout easier", "make workout harder", "easier workout",
        "harder workout", "reduce exercise", "less exercise", "more exercise"
    ]):
        targets.append("workout")

    if any(x in lower for x in [
        "calorie", "calories", "protein", "carbs", "carbohydrate", "fat", "macros",
        "macronutrient", "more protein", "less protein", "high protein", "reduce calories",
        "increase calories", "lower calories"
    ]):
        targets.extend(["summary", "diet"])

    if any(x in lower for x in [
        "tips", "tip", "hydration", "water", "recovery", "sleep", "rest", "disclaimer", "safety"
    ]):
        targets.append("tips")

    if not targets:
        targets = ["diet"]

    deduped = []
    for item in targets:
        if item not in deduped:
            deduped.append(item)
    return deduped


def requires_full_regeneration(text: str) -> bool:
    lower = text.lower().strip()

    goal_change_patterns = [
        "change goal", "new goal", "different goal", "switch goal",
        "goal to", "instead of lose", "instead of gain", "instead of build muscle",
        "from weight loss", "from fat loss", "from build muscle", "from muscle gain"
    ]
    medical_change_terms = [
        "i have diabetes", "i am diabetic", "i have hypertension", "i have high bp",
        "i have injury", "i got injured", "pcos", "pcod", "thyroid", "cholesterol",
        "anemia", "anaemia", "pregnant", "pregnancy", "postpartum", "acid reflux",
        "gerd", "lactose intolerance", "gluten intolerance"
    ]

    if any(p in lower for p in goal_change_patterns):
        return True

    if any(term in lower for term in medical_change_terms) and any(
        w in lower for w in ["now", "recently", "add", "because", "also", "have", "got", "suffering", "condition"]
    ):
        return True

    return False


def build_plan_profile_from_user(user, goal_override=None):
    goal_value = goal_override if goal_override is not None else user.goal
    return {
        "name": user.name,
        "age": user.age,
        "gender": user.gender,
        "height": user.height,
        "weight": user.weight,
        "activity": user.activity_level,
        "diet_preference": user.diet_preference,
        "goal": goal_value,
        "workout_experience": user.workout_experience,
        "available_time": user.available_time,
        "food_allergies": getattr(user, "food_allergies", None),
        "meal_frequency": getattr(user, "meal_frequency", None),
        "preferred_cuisine": getattr(user, "preferred_cuisine", None),
        "workout_location": getattr(user, "workout_location", None),
        "wake_up_time": getattr(user, "wake_up_time", None),
        "sleep_time": getattr(user, "sleep_time", None),
    }

def extract_medical(text: str) -> str | None:
    lower = text.lower()
    found = []

    if any(x in lower for x in ["diabetes", "diabetic", "sugar"]):
        found.append("diabetes")

    if any(x in lower for x in ["bp", "blood pressure", "hypertension", "high bp", "high blood pressure"]):
        found.append("hypertension")

    if any(x in lower for x in ["injury", "injured", "fracture", "pain"]):
        found.append("injury")

    if any(x in lower for x in ["pcos", "pcod"]):
        found.append("pcos")

    if any(x in lower for x in ["thyroid", "hypothyroid", "hyperthyroid", "hypothyroidism", "hyperthyroidism"]):
        found.append("thyroid")

    if any(x in lower for x in ["cholesterol", "high cholesterol", "ldl", "hdl", "triglycerides"]):
        found.append("cholesterol")

    if any(x in lower for x in ["anemia", "anaemia", "iron deficiency", "low iron"]):
        found.append("anemia")

    if "postpartum" in lower or "post partum" in lower or "after delivery" in lower:
        found.append("postpartum")
    elif "pregnancy" in lower or "pregnant" in lower:
        found.append("pregnancy")

    if any(x in lower for x in ["acidity", "gerd", "acid reflux", "reflux"]):
        found.append("acidity/gerd")

    if any(x in lower for x in ["lactose intolerance", "lactose intolerant"]):
        found.append("lactose intolerance")

    if any(x in lower for x in ["gluten intolerance", "gluten intolerant", "celiac", "coeliac"]):
        found.append("gluten intolerance")

    if any(x in lower for x in ["none", "no condition", "healthy", "nothing", "nope", "nil"]):
        return "none"

    found = list(dict.fromkeys(found))
    return ", ".join(found) if found else None


PHASES = [
    {
        "stage": "collecting",
        "fields": ["name", "age", "gender", "height", "weight", "activity_level"],
        "instruction": "Please ask the user to provide their base details: name, age, gender, height, weight, and activity level. Greet them if they just introduced themselves, and ask for all of these fields together."
    },
    {
        "stage": "goal_pending",
        "fields": ["goal", "diet_preference"],
        "instruction": "Please ask the user to provide their fitness goal (e.g. lose weight, build muscle) and dietary preference (Vegetarian, Non-Vegetarian, Vegan)."
    },
    {
        "stage": "workout_pending",
        "fields": ["workout_location", "workout_experience", "available_time"],
        "instruction": "Please ask the user where they prefer to workout (Gym/Home), their experience level (Beginner/Intermediate/Advanced), and their available workout time per session."
    },
    {
        "stage": "meals_pending",
        "fields": ["meal_frequency", "preferred_cuisine", "food_allergies"],
        "instruction": "Please ask the user how many meals they eat daily, their preferred cuisine, and if they have any food allergies (tell them to reply 'None' if they don't have any)."
    },
    {
        "stage": "routine_pending",
        "fields": ["wake_up_time", "sleep_time"],
        "instruction": "Please ask the user for their typical wake-up and sleep times."
    },
    {
        "stage": "medical_pending",
        "fields": ["additional_details"],
        "instruction": "Please ask the user if they have any medical conditions (e.g. diabetes, high BP, injury) or physical limitations. Tell them to reply 'None' if they don't have any."
    }
]

def check_stage_and_get_prompt(user) -> tuple[str, str | None]:
    if not user:
        return "collecting", PHASES[0]["instruction"]
    for phase in PHASES:
        missing_in_phase = False
        for field in phase["fields"]:
            val = getattr(user, field, None)
            if val is None or str(val).strip() == "":
                missing_in_phase = True
                break
        if missing_in_phase:
            return phase["stage"], phase["instruction"]
    return "plan_ready", None

def get_phase_instruction(stage: str) -> str:
    for phase in PHASES:
        if phase["stage"] == stage:
            return phase["instruction"]
    return "Please help the user complete their profile."


@app.get("/get_profile")
async def get_profile(user_id: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        return {"found": False}
    return {
        "found": True,
        "name": user.name,
        "age": user.age,
        "gender": user.gender,
        "height": user.height,
        "weight": user.weight,
        "activity_level": user.activity_level,
        "diet_preference": user.diet_preference,
        "goal": user.goal,
        "workout_experience": getattr(user, "workout_experience", None),
        "available_time": getattr(user, "available_time", None),
        "food_allergies": getattr(user, "food_allergies", None),
        "meal_frequency": getattr(user, "meal_frequency", None),
        "preferred_cuisine": getattr(user, "preferred_cuisine", None),
        "workout_location": getattr(user, "workout_location", None),
        "wake_up_time": getattr(user, "wake_up_time", None),
        "sleep_time": getattr(user, "sleep_time", None),
        "medical_conditions": getattr(user, "additional_details", None),
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, db: Session = Depends(get_db)):
    uid = request.user_id
    sid = request.session_id
    msg = request.message.strip()

    user = db.query(User).filter(User.user_id == uid).first()

    base_extracted = extract_details(msg)
    extra_extracted = extract_extra_details(msg)
    llm_extracted = extract_profile_fields_via_llm(msg)
    extracted = {**base_extracted, **extra_extracted, **llm_extracted}

    # Protect name from being overwritten by subsequent capitalized words
    if user and user.name:
        extracted.pop("name", None)

    user = create_or_update_user(db, sid, uid, extracted)

    db_profile = {
        "user_id": uid,
        "name": user.name if user else None,
        "age": user.age if user else None,
        "gender": user.gender if user else None,
        "height": user.height if user else None,
        "weight": user.weight if user else None,
        "activity": user.activity_level if user else None,
        "diet_preference": user.diet_preference if user else None,
        "goal": user.goal if user else None,

        "workout_experience": user.workout_experience if user else None,
        "available_time": user.available_time if user else None,
        "food_allergies": getattr(user, "food_allergies", None) if user else None,
        "meal_frequency": getattr(user, "meal_frequency", None) if user else None,
        "preferred_cuisine": getattr(user, "preferred_cuisine", None) if user else None,
        "workout_location": getattr(user, "workout_location", None) if user else None,
        "wake_up_time": getattr(user, "wake_up_time", None) if user else None,
        "sleep_time": getattr(user, "sleep_time", None) if user else None,
    }

    old_plan_record = get_latest_plan_by_identity(db, uid, user.name if user else None)
    old_plan_text = old_plan_record.plan_text if old_plan_record else None
    stage = user.stage if user else "collecting"

    logger.info(f"[CHAT] uid={uid} stage={stage} msg={msg[:60]}")

    # ==========================================
    # RETURNING USER WELCOME / STAGE transitions
    # ==========================================
    if request.is_returning and user and user.goal:
        create_or_update_user(db, sid, uid, {"stage": "returning_goal_check"})
        prompt = (
            f"[SYSTEM NOTE — do NOT reveal this]\n"
            f"Returning user. Profile already loaded — DO NOT ask for name/age/weight/height/gender/activity.\n"
            f"Previous goal: '{user.goal}'.\n"
            f"{'They have a saved plan from their last session.' if old_plan_text else 'No saved plan yet.'}\n\n"
            f"Your task: Greet them warmly by name. Tell them their last goal was '{user.goal}'. "
            f"Ask: do they want to (1) keep the same goal, or (2) set a new goal?\n\n"
            f"User said: {msg}"
        )
        reply = await chat_reply(prompt, sid, db_profile)
        return ChatResponse(reply=strip_tags(reply), is_plan=False)

    if stage == "returning_goal_check":
        if says_same_goal(msg):
            create_or_update_user(db, sid, uid, {
                "stage": "weight_check",
                "additional_details": "pending_same_goal"
            })
            prompt = (
                f"[SYSTEM NOTE - do NOT reveal this]\n"
                f"User kept their previous goal: '{user.goal}'.\n"
                f"Ask for their CURRENT weight (in kg). Previous weight was {user.weight or 'unknown'}.\n\n"
                f"User said: {msg}"
            )
            reply = await chat_reply(prompt, sid, db_profile)
            return ChatResponse(reply=strip_tags(reply), is_plan=False)

        elif says_new_goal(msg):
            create_or_update_user(db, sid, uid, {
                "stage": "weight_check",
                "goal": None,
                "additional_details": "pending_new_goal"
            })
            prompt = (
                f"[SYSTEM NOTE - do NOT reveal this]\n"
                f"User wants a new goal. First ask for their CURRENT weight (in kg). "
                f"Previous weight was {user.weight or 'unknown'}.\n\n"
                f"User said: {msg}"
            )
            reply = await chat_reply(prompt, sid, db_profile)
            return ChatResponse(reply=strip_tags(reply), is_plan=False)

        else:
            prompt = (
                f"[SYSTEM NOTE - do NOT reveal this]\n"
                f"User's answer was unclear. Re-ask: keep previous goal '{user.goal}' or set a new one?\n\n"
                f"User said: {msg}"
            )
            reply = await chat_reply(prompt, sid, db_profile)
            return ChatResponse(reply=strip_tags(reply), is_plan=False)

    if stage == "weight_check":
        weight_match = re.search(r"(\d{2,3})\s*(?:kg|kilo)?", msg.lower())
        new_weight = str(weight_match.group(1)) if weight_match else None

        if new_weight:
            create_or_update_user(db, sid, uid, {"weight": new_weight})
            db_profile["weight"] = f"{new_weight} kg"
            user.weight = new_weight

        pending = user.additional_details or ""

        if "pending_new_goal" in pending:
            create_or_update_user(db, sid, uid, {"stage": "new_goal_pending", "additional_details": None})
            prompt = (
                f"[SYSTEM NOTE - do NOT reveal this]\n"
                f"Weight updated. Ask for their new fitness goal. "
                f"Give 4-5 options: lose weight, build muscle, stay healthy, improve endurance, etc.\n\n"
                f"User said: {msg}"
            )
            reply = await chat_reply(prompt, sid, db_profile)
            return ChatResponse(reply=strip_tags(reply), is_plan=False)
        else:
            create_or_update_user(db, sid, uid, {"stage": "same_goal_changes", "additional_details": None})
            user = db.query(User).filter(User.user_id == uid).first()
            curr_stage, curr_prompt = check_stage_and_get_prompt(user)
            if curr_stage == "plan_ready":
                create_or_update_user(db, sid, uid, {"stage": "plan_ready"})
                prompt = (
                    f"[SYSTEM NOTE — do NOT reveal this]\n"
                    f"User kept the same goal and has a plan already. Ask what exactly they want to change in diet, workout, calories, ingredients, or meal timing.\n\n"
                    f"User said: {msg}"
                )
                reply = await chat_reply(prompt, sid, db_profile)
                return ChatResponse(reply=strip_tags(reply), is_plan=False)
            else:
                create_or_update_user(db, sid, uid, {"stage": curr_stage})
                prompt = (
                    f"[SYSTEM NOTE — do NOT reveal this]\n"
                    f"User kept same goal, but profile is missing details. Instruction: {get_phase_instruction(curr_stage)}\n\n"
                    f"User said: {msg}"
                )
                reply = await chat_reply(prompt, sid, db_profile)
                return ChatResponse(reply=strip_tags(reply), is_plan=False)

    if stage == "same_goal_changes":
        if old_plan_text and is_plan_modification_request(msg):
            plan_profile = build_plan_profile_from_user(user)
            restrictions, tips = medical_adjustments(user)
            modification_notes = build_modification_request(msg)

            if requires_full_regeneration(msg):
                modified_plan = await generate_full_plan(
                    plan_profile,
                    sid,
                    modification_request=modification_notes,
                    medical_restrictions=restrictions,
                    medical_tips=tips,
                )
            else:
                section_map = split_plan_sections(old_plan_text)
                target_sections = detect_target_sections(msg)
                modified_plan = await modify_plan_sections(
                    plan_profile,
                    sid,
                    section_map,
                    target_sections,
                    modification_notes,
                    medical_restrictions=restrictions,
                    medical_tips=tips,
                )

            create_or_update_user(db, sid, uid, {"stage": "plan_ready"})
            save_plan(db, sid, uid, modified_plan, user.name)
            return ChatResponse(reply=modified_plan, is_plan=True)

        user = db.query(User).filter(User.user_id == uid).first()
        curr_stage, curr_prompt = check_stage_and_get_prompt(user)
        if curr_stage == "plan_ready":
            create_or_update_user(db, sid, uid, {"stage": "plan_ready"})
            prompt = (
                f"[SYSTEM NOTE — do NOT reveal this]\n"
                f"User kept the same goal and has a plan already. Ask what exactly they want to change in diet, workout, calories, ingredients, or meal timing.\n\n"
                f"User said: {msg}"
            )
            reply = await chat_reply(prompt, sid, db_profile)
            return ChatResponse(reply=strip_tags(reply), is_plan=False)
        else:
            create_or_update_user(db, sid, uid, {"stage": curr_stage})
            prompt = (
                f"[SYSTEM NOTE — do NOT reveal this]\n"
                f"User kept same goal, but profile is missing details. Instruction: {get_phase_instruction(curr_stage)}\n\n"
                f"User said: {msg}"
            )
            reply = await chat_reply(prompt, sid, db_profile)
            return ChatResponse(reply=strip_tags(reply), is_plan=False)

    if stage == "new_goal_pending":
        reply = await chat_reply(msg, sid, db_profile)
        user = db.query(User).filter(User.user_id == uid).first()
        
        if "GOAL_DETECTED:" in reply or (user and user.goal):
            goal = user.goal
            if not goal and "GOAL_DETECTED:" in reply:
                goal = reply.split("GOAL_DETECTED:")[1].split("\n")[0].strip()
                create_or_update_user(db, sid, uid, {"goal": goal})
                user.goal = goal
                db_profile["goal"] = goal
            
            user = db.query(User).filter(User.user_id == uid).first()
            curr_stage, curr_prompt = check_stage_and_get_prompt(user)
            if curr_stage == "plan_ready":
                create_or_update_user(db, sid, uid, {"stage": "plan_ready"})
                plan_profile = build_plan_profile_from_user(user)
                restrictions, tips = medical_adjustments(user)
                new_plan = await generate_full_plan(
                    plan_profile,
                    sid,
                    medical_restrictions=restrictions,
                    medical_tips=tips
                )
                save_plan(db, sid, uid, new_plan, user.name)
                reply_cleaned = re.sub(r"GOAL_DETECTED:[^\n]*", "", reply).strip()
                return ChatResponse(reply=f"{reply_cleaned}\n\nHere is your new personalized fitness plan:\n\n{new_plan}", is_plan=True)
            else:
                create_or_update_user(db, sid, uid, {"stage": curr_stage})
                prompt = (
                    f"[SYSTEM NOTE — do NOT reveal this]\n"
                    f"Goal set to '{user.goal}'. However, profile is missing details. Instruction: {get_phase_instruction(curr_stage)}\n\n"
                    f"User said: {msg}"
                )
                reply = await chat_reply(prompt, sid, db_profile)
                return ChatResponse(reply=strip_tags(reply), is_plan=False)
        
        return ChatResponse(reply=strip_tags(reply), is_plan=False)

    # ==========================================
    # ONBOARDING FLOW (PHASE-BASED GATHERING)
    # ==========================================
    # Check what details are missing and determine current stage
    curr_stage, curr_prompt = check_stage_and_get_prompt(user)

    if curr_stage != "plan_ready":
        # Force the database stage to match the phase onboarding stage
        create_or_update_user(db, sid, uid, {"stage": curr_stage})
        
        phase_instruction = get_phase_instruction(curr_stage)
        prompt = (
            f"[SYSTEM NOTE — do NOT reveal this]\n"
            f"User is in stage '{curr_stage}'.\n"
            f"Instruction: {phase_instruction}\n\n"
            f"User said: {msg}"
        )
        reply = await chat_reply(prompt, sid, db_profile)
        
        # After the LLM call (which might have run tool updates), check again if profile is complete
        user = db.query(User).filter(User.user_id == uid).first()
        post_stage, post_prompt = check_stage_and_get_prompt(user)
        if post_stage == "plan_ready":
            create_or_update_user(db, sid, uid, {"stage": "plan_ready"})
            plan_profile = build_plan_profile_from_user(user)
            restrictions, tips = medical_adjustments(user)
            new_plan = await generate_full_plan(
                plan_profile,
                sid,
                medical_restrictions=restrictions,
                medical_tips=tips
            )
            save_plan(db, sid, uid, new_plan, user.name)
            
            header = f"<b>Hello {user.name or 'User'}!</b>\n\nThank you for sharing your details. I have successfully compiled your fitness profile and generated your personalized plan."
            if user.additional_details and user.additional_details.lower() != "none":
                header = f"<b>Medical Detected: {user.additional_details}</b>\n\n" + header
                
            return ChatResponse(reply=f"{header}\n\nHere is your personalized plan:\n\n{new_plan}", is_plan=True)
            
        return ChatResponse(reply=strip_tags(reply), is_plan=False)

    # -------------------------------------------------------------
    # IF ONBOARDING WAS JUST COMPLETED ON THIS MESSAGE
    # -------------------------------------------------------------
    if stage != "plan_ready":
        # We transition to plan_ready stage and generate the plan
        create_or_update_user(db, sid, uid, {"stage": "plan_ready"})
        plan_profile = build_plan_profile_from_user(user)
        restrictions, tips = medical_adjustments(user)
        
        new_plan = await generate_full_plan(
            plan_profile,
            sid,
            medical_restrictions=restrictions,
            medical_tips=tips
        )
        save_plan(db, sid, uid, new_plan, user.name)
        
        header = f"<b>Hello {user.name or 'User'}!</b>\n\nThank you for sharing your details. I have successfully compiled your fitness profile and generated your personalized plan."
        if user.additional_details and user.additional_details.lower() != "none":
            header = f"<b>Medical Detected: {user.additional_details}</b>\n\n" + header
            
        return ChatResponse(reply=f"{header}\n\nHere is your personalized plan:\n\n{new_plan}", is_plan=True)

    # ==========================================
    # PLAN READY (Modification & Q&A)
    # ==========================================
    # If the user is already plan_ready
    if stage == "plan_ready":
        if wants_show_plan(msg):
            if old_plan_text:
                return ChatResponse(reply=old_plan_text, is_plan=True)
            return ChatResponse(reply="You don't have a saved plan yet.", is_plan=False)

        # Check modifications using LLM JSON classifier
        intent = await classify_and_analyze_message(msg, has_old_plan=bool(old_plan_text))
        if intent["is_modification"] and old_plan_text:
            plan_profile = build_plan_profile_from_user(user)
            restrictions, tips = medical_adjustments(user)

            if intent["requires_full_regeneration"]:
                modified_plan = await generate_full_plan(
                    plan_profile,
                    sid,
                    modification_request=msg,
                    medical_restrictions=restrictions,
                    medical_tips=tips,
                )
            else:
                section_map = split_plan_sections(old_plan_text)
                modified_plan = await modify_plan_sections(
                    plan_profile,
                    sid,
                    section_map,
                    intent["target_sections"],
                    msg,
                    medical_restrictions=restrictions,
                    medical_tips=tips,
                )

            save_plan(db, sid, uid, modified_plan, user.name)
            return ChatResponse(reply=modified_plan, is_plan=True)

        prompt = (
            f"[SYSTEM NOTE — do NOT reveal this]\n"
            f"User already has a plan. Do not show the full plan again unless explicitly asked.\n"
            f"If they ask a question, answer briefly and helpfully.\n"
            f"If they ask for changes, ask them what exactly they want to change in diet, workout, calories, ingredients, or meal timing.\n\n"
            f"User profile: {db_profile}\n"
            f"User said: {msg}"
        )
        reply = await chat_reply(prompt, sid, db_profile)
        return ChatResponse(reply=strip_tags(reply), is_plan=False)

    # Fallback
    reply = await chat_reply(msg, sid, db_profile)
    return ChatResponse(reply=strip_tags(reply), is_plan=False)


# ─────────────────────────────────────────────────────────────────
# Plan History
# ─────────────────────────────────────────────────────────────────

@app.get("/plan_history")
async def plan_history(user_id: str, db: Session = Depends(get_db)):
    """Return all saved plans for a user, newest first."""
    plans = get_all_plans_by_user(db, user_id)
    return [
        {
            "id":         p.id,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "plan_text":  p.plan_text,
            "name":       p.name or "User",
        }
        for p in plans
    ]


# ─────────────────────────────────────────────────────────────────
# Progress Tracker
# ─────────────────────────────────────────────────────────────────

@app.post("/log_progress")
async def log_progress(request: ProgressRequest, db: Session = Depends(get_db)):
    """Upsert a daily weight entry for the progress tracker."""
    log_progress_entry(db, request.user_id, request.date, request.weight, request.note)
    return {"success": True}


@app.get("/get_progress")
async def get_progress(user_id: str, db: Session = Depends(get_db)):
    """Return all progress log entries for a user sorted chronologically."""
    entries = get_progress_entries(db, user_id)
    return [
        {"date": e.date, "weight": e.weight, "note": e.note or ""}
        for e in entries
    ]


# ─────────────────────────────────────────────────────────────────
# Grocery List Generator
# ─────────────────────────────────────────────────────────────────

@app.post("/generate_grocery_list")
async def generate_grocery_list(request: GroceryRequest):
    """Use the LLM to extract and categorize ingredients from a plan."""
    data = await generate_grocery_list_from_plan(request.plan_text)
    return data
