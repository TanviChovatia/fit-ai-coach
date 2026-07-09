import os
import re
import json
import asyncio
from pathlib import Path
from langchain_groq import ChatGroq
from langchain.tools import tool
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage, ToolMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from typing import Annotated, TypedDict
from dotenv import load_dotenv

load_dotenv()


# ── System Prompt ──────────────────────────────────────────────────────────────
def load_system_prompt():
    prompt_path = Path("prompt/system.txt")
    return prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else (
        "You are a helpful AI Fitness Assistant. Use chat history to avoid repeating questions."
    )

SYSTEM_PROMPT = load_system_prompt()


# ── Tools ──────────────────────────────────────────────────────────────────────
@tool
def bmi_calculator(weight: float, height: float) -> str:
    """Calculate BMI. weight in kg, height in cm."""
    bmi = float(weight) / ((float(height) / 100) ** 2)
    category = (
        "Underweight" if bmi < 18.5 else
        "Normal weight" if bmi < 25 else
        "Overweight" if bmi < 30 else
        "Obese"
    )
    return f"Calculated BMI: {round(bmi, 2)} ({category})"


@tool
def calorie_calculator(age: int, weight: float, height: float, activity_level: str, gender: str = "male") -> str:
    """
    Calculate daily maintenance calories using Mifflin-St Jeor formula.
    weight in kg, height in cm.
    activity_level: sedentary, moderate, active.
    gender: male or female.
    """
    # FIX: use correct BMR formula based on gender
    if gender.lower() in ("female", "f", "woman", "girl"):
        bmr = 10 * float(weight) + 6.25 * float(height) - 5 * int(age) - 161
    else:
        bmr = 10 * float(weight) + 6.25 * float(height) - 5 * int(age) + 5

    mult = {"sedentary": 1.2, "moderate": 1.55, "active": 1.725}
    calories = bmr * mult.get(activity_level.lower(), 1.2)
    return f"Estimated daily maintenance calories: {round(calories)} kcal"


def extract_profile_fields_via_llm(msg: str) -> dict:
    prompt = f"""
Analyze the following user message and extract any fitness profile details they have mentioned.
Return a JSON object containing ONLY the fields that are clearly present in the message. Do not guess or include fields not mentioned.

Allowed fields and format:
- name: string (Capitalized name)
- age: string (digits only, e.g. "30")
- gender: string ("Male" or "Female")
- height: string (digits in cm, e.g. "180")
- weight: string (digits in kg, e.g. "80")
- activity_level: string ("Sedentary", "Moderate", or "Active")
- goal: string (e.g. "lose weight", "build muscle")
- diet_preference: string ("Vegetarian", "Non-Vegetarian", or "Vegan")
- workout_experience: string ("Beginner", "Intermediate", or "Advanced")
- available_time: string (e.g. "45 min", "60 min")
- food_allergies: string (e.g. "peanut", "milk", "None")
- meal_frequency: string (number of meals, e.g. "3", "4")
- preferred_cuisine: string (e.g. "Indian", "Italian")
- workout_location: string ("Gym" or "Home")
- wake_up_time: string (e.g. "7:00 AM")
- sleep_time: string (e.g. "11:00 PM")
- additional_details: string (any medical conditions like "diabetes", "high BP", "None")

CRITICAL RULES:
1. Do NOT guess any field. Only extract fields if they are explicitly mentioned in the user message.
2. For 'name', only extract it if the user explicitly says their name (e.g., 'My name is X', 'I am X', 'call me X'). Do NOT extract adjectives, cuisines, or locations (e.g. 'Gujarati', 'Gym') as names.
3. If a field is not explicitly mentioned, do NOT include it in the JSON output at all.

Return ONLY valid JSON. If no fields are found, return {{}}.

User message: "{msg}"
"""
    try:
        llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.0)
        response = llm.invoke([HumanMessage(content=prompt)])
        content = response.content.strip()
        
        # Robust regex parsing for JSON block
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL | re.IGNORECASE)
        if json_match:
            json_str = json_match.group(1).strip()
        else:
            braces_match = re.search(r"(\{.*?\})", content, re.DOTALL)
            json_str = braces_match.group(1).strip() if braces_match else content.strip()
            
        data = json.loads(json_str)
        allowed = [
            "name", "age", "gender", "height", "weight", "activity_level",
            "goal", "diet_preference", "workout_experience", "available_time",
            "food_allergies", "meal_frequency", "preferred_cuisine",
            "workout_location", "wake_up_time", "sleep_time", "additional_details"
        ]
        return {k: str(v) for k, v in data.items() if k in allowed and v is not None}
    except Exception:
        return {}


# ── State ──────────────────────────────────────────────────────────────────────
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    summary: str


# ── create_agent ───────────────────────────────────────────────────────────────
def create_agent(model: str, tools: list, prompt: str):
    llm = ChatGroq(model=model, temperature=0.7)
    tools_map = {t.name: t for t in tools}
    llm_with_tools = llm.bind_tools(tools)
    memory = MemorySaver()

    system_message = SystemMessage(content=prompt)

    def summarize_messages(messages: list, existing_summary: str) -> str:
        if existing_summary:
            summary_prompt = (
                f"Previous summary: {existing_summary}\n\n"
                f"New messages:\n"
                f"{chr(10).join([f'{m.type}: {m.content}' for m in messages])}\n\n"
                "Update the summary to include new information. "
                "Keep it under 5 sentences. Focus only on: "
                "name, age, gender, height, weight, activity level, "
                "goal, diet preference, workout experience, available time, "
                "food allergies, meal frequency, preferred cuisine, "
                "workout location, wake-up time, sleep time, medical conditions."
                            )
        else:
            summary_prompt = (
                f"Summarize this fitness chatbot conversation in 3-4 sentences.\n"
                "Keep it under 5 sentences. Focus only on: "
                "name, age, gender, height, weight, activity level, "
                "goal, diet preference, workout experience, available time, "
                "food allergies, meal frequency, preferred cuisine, "
                "workout location, wake-up time, sleep time, medical conditions."
                f"Messages:\n"
                f"{chr(10).join([f'{m.type}: {m.content}' for m in messages])}"
            )
        response = llm.invoke([HumanMessage(content=summary_prompt)])
        return response.content

    def call_llm(state: AgentState):
        messages = state["messages"]
        summary = state.get("summary", "")

        if len(messages) > 10:
            old_messages = messages[:-4]
            recent_messages = messages[-4:]
            summary = summarize_messages(old_messages, summary)
            summary_message = SystemMessage(
                content=f"[Conversation Summary]: {summary}"
            )
            messages_to_send = [system_message, summary_message] + recent_messages
        else:
            messages_to_send = [system_message] + messages

        response = llm_with_tools.invoke(messages_to_send)
        return {
            "messages": [response],
            "summary": summary
        }

    def call_tools(state: AgentState):
        last_message = state["messages"][-1]
        tool_results = []
        for tool_call in last_message.tool_calls:
            try:
                tool_fn = tools_map[tool_call["name"]]
                result = tool_fn.invoke(tool_call["args"])
            except Exception as e:
                result = f"Tool {tool_call['name']} failed: {str(e)}. Ask user to provide valid inputs."
            tool_results.append(
                ToolMessage(
                    content=str(result),
                    tool_call_id=tool_call["id"],
                )
            )
        return {"messages": tool_results}

    def should_continue(state: AgentState):
        last_message = state["messages"][-1]
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "call_tools"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("call_llm", call_llm)
    graph.add_node("call_tools", call_tools)
    graph.set_entry_point("call_llm")
    graph.add_conditional_edges("call_llm", should_continue)
    graph.add_edge("call_tools", "call_llm")

    return graph.compile(checkpointer=memory)


agent = create_agent(
    model="llama-3.1-8b-instant",
    tools=[bmi_calculator, calorie_calculator],
    prompt=SYSTEM_PROMPT,
)


# ── chat_reply ─────────────────────────────────────────────────────────────────
async def chat_reply(user_message: str, thread_id: str, db_profile: dict) -> str:
    config = {"configurable": {"thread_id": thread_id}}
    known_data = {k: v for k, v in db_profile.items() if v}
    context = (
        f"CURRENT_DB_DATA (already collected, do NOT ask again): {known_data}\n\n"
        f"User Message: {user_message}"
    )
    result = await agent.ainvoke(
        {"messages": [HumanMessage(content=context)]},
        config=config
    )
    return result["messages"][-1].content


# ── plan prompt helpers ───────────────────────────────────────────────────────
def _build_medical_block(medical_restrictions: list | None = None, medical_tips: list | None = None) -> str:
    medical_block = ""
    if medical_restrictions:
        lines = "\n".join(f"- {r}" for r in medical_restrictions)
        medical_block += f"\nMEDICAL RESTRICTIONS:\n{lines}"

    if medical_tips:
        lines = "\n".join(f"- {t}" for t in medical_tips)
        medical_block += f"\nMEDICAL TIPS:\n{lines}"

    return medical_block


def _build_profile_context(profile: dict, medical_restrictions: list | None = None, medical_tips: list | None = None) -> str:
    medical_block = _build_medical_block(medical_restrictions, medical_tips)
    return f"""
User Profile:
- Age: {profile.get('age')}
- Gender: {profile.get('gender')}
- Height: {profile.get('height')}
- Weight: {profile.get('weight')}
- Activity: {profile.get('activity')}
- Goal: {profile.get('goal')}
- Diet: {profile.get('diet_preference')}
- Cuisine: {profile.get('preferred_cuisine')}
- Allergies: {profile.get('food_allergies')}
- Meals per day: {profile.get('meal_frequency')}
- Wake time: {profile.get('wake_up_time')}
- Sleep time: {profile.get('sleep_time')}
- Workout location: {profile.get('workout_location')}
- Workout experience: {profile.get('workout_experience')}
- Available time: {profile.get('available_time')}

{medical_block}
"""


def _build_global_rules() -> str:
    return """
STRICT RULES:
- Follow preferred cuisine strongly.
- Do NOT generate generic diet if cuisine is given.
- Respect diet type (veg/non-veg/vegan).
- Avoid allergies completely.
- Use meal frequency to decide number of meals.
- Align meals with wake and sleep time.
- Keep food realistic and culturally appropriate.

- Workout must match:
    • location (gym/home)
    • available time
    • experience level

- Keep plan practical and easy to follow.

# ── MEDICAL RULES (VERY IMPORTANT) ──
- Follow medical restrictions STRICTLY when present. Do NOT ignore them.
- NEVER include foods that conflict with medical conditions.

- For diabetes:
    • Avoid high sugar and refined carbs
    • Prefer low glycemic index foods

- For hypertension/high BP:
    • Keep salt low
    • Prefer heart-friendly foods

- For cholesterol:
    • Avoid fried, oily, and high saturated fat foods
    • Prefer fiber-rich and heart-healthy foods

- For PCOS:
    • Avoid excess sugar and processed foods
    • Prefer balanced meals with protein and fiber

- For thyroid:
    • Keep meals balanced and consistent
    • Avoid extreme calorie restriction

- For anemia:
    • Include iron-rich foods
    • Combine with vitamin C sources

- For acidity/GERD:
    • Avoid spicy, oily, and acidic foods
    • Prefer light and easy-to-digest meals

- For lactose intolerance:
    • Avoid regular dairy completely
    • Use lactose-free or plant-based alternatives

- For gluten intolerance:
    • Avoid wheat/gluten completely
    • Use gluten-free grains

- For pregnancy/postpartum:
    • Keep workouts gentle and safe
    • Avoid high intensity or risky exercises
    • Focus on nutrition, hydration, and recovery
"""


def _build_output_format() -> str:
    return """
OUTPUT FORMAT:

## BMI Score
## Daily Calories
## Macronutrients

## 7-Day Diet Plan
(day-wise, cuisine-specific, realistic foods)

## Weekly Workout Plan
(day-wise, with sets/reps/time)

## Tips
"""


def calculate_calories_and_macros(profile: dict) -> dict:
    try:
        weight_str = str(profile.get("weight") or "")
        weight_match = re.findall(r"\d+\.?\d*", weight_str)
        if not weight_match:
            return None
        weight_val = float(weight_match[0])

        height_str = str(profile.get("height") or "")
        height_match = re.findall(r"\d+\.?\d*", height_str)
        if not height_match:
            return None
        height_val = float(height_match[0])

        age_str = str(profile.get("age") or "")
        age_match = re.findall(r"\d+", age_str)
        if not age_match:
            return None
        age_val = int(age_match[0])

        gender = str(profile.get("gender") or "male").lower()
        activity = str(profile.get("activity") or profile.get("activity_level") or "sedentary").lower()
        goal = str(profile.get("goal") or "maintenance").lower()

        if gender in ("female", "f", "woman", "girl"):
            bmr = 10.0 * weight_val + 6.25 * height_val - 5.0 * age_val - 161.0
        else:
            bmr = 10.0 * weight_val + 6.25 * height_val - 5.0 * age_val + 5.0

        mult = {"sedentary": 1.2, "moderate": 1.55, "active": 1.725}
        act_mult = 1.2
        for k, v in mult.items():
            if k in activity:
                act_mult = v
                break
        maintenance = bmr * act_mult

        if any(x in goal for x in ["lose", "fat", "cut", "reduce"]):
            target = maintenance - 500
            goal_desc = "Weight Loss (500 kcal deficit)"
        elif any(x in goal for x in ["gain", "bulk", "increase", "muscle"]):
            target = maintenance + 400
            goal_desc = "Weight/Muscle Gain (400 kcal surplus)"
        else:
            target = maintenance
            goal_desc = "Maintenance"

        if "loss" in goal_desc.lower() or "muscle" in goal:
            p_pct, c_pct, f_pct = 35, 35, 30
        else:
            p_pct, c_pct, f_pct = 25, 50, 25

        p_grams = round((target * (p_pct / 100)) / 4)
        c_grams = round((target * (c_pct / 100)) / 4)
        f_grams = round((target * (f_pct / 100)) / 9)

        bmi = weight_val / ((height_val / 100) ** 2)
        category = (
            "Underweight" if bmi < 18.5 else
            "Normal weight" if bmi < 25 else
            "Overweight" if bmi < 30 else
            "Obese"
        )

        return {
            "bmi": round(bmi, 2),
            "bmi_category": category,
            "maintenance_calories": round(maintenance),
            "target_calories": round(target),
            "goal_desc": goal_desc,
            "protein_g": p_grams,
            "carbs_g": c_grams,
            "fat_g": f_grams,
            "macro_split": f"{p_pct}/{c_pct}/{f_pct}"
        }
    except Exception:
        return None


def extract_section_content(text: str) -> str:
    match = re.search(r"<updated_section>(.*?)</updated_section>", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text.replace("<updated_section>", "").replace("</updated_section>", "").strip()


async def generate_full_plan(
    profile: dict,
    thread_id: str,
    old_plan_text: str = None,
    modification_request: str = None,
    medical_restrictions: list = None,
    medical_tips: list = None,
) -> str:
    """
    Generates a full plan using a direct LLM call.
    """
    calc = calculate_calories_and_macros(profile)
    
    profile_context = _build_profile_context(profile, medical_restrictions, medical_tips)
    if calc:
        profile_context += f"""
Calculated Metrics:
- BMI: {calc['bmi']} ({calc['bmi_category']})
- Maintenance Calories: {calc['maintenance_calories']} kcal
- Target Calories: {calc['target_calories']} kcal ({calc['goal_desc']})
- Macronutrient Breakdown:
  • Protein: {calc['protein_g']}g ({calc['macro_split'].split('/')[0]}%)
  • Carbohydrates: {calc['carbs_g']}g ({calc['macro_split'].split('/')[1]}%)
  • Fats: {calc['fat_g']}g ({calc['macro_split'].split('/')[2]}%)
"""
    
    rules = _build_global_rules()
    output_format = _build_output_format()

    extra_instruction = ""
    if modification_request:
        extra_instruction = f"""

ADDITIONAL CHANGE REQUEST:
{modification_request}

Honor this request while generating the full plan.
"""

    prompt = f"""{profile_context}
{rules}

{output_format}
{extra_instruction}

IMPORTANT: You must write out the entire 7-day diet plan and weekly workout routine in full detail.
Do not summarize, do not skip days, do not write "same as Day 1", and do not leave any sections incomplete.
Ensure every section listed in the OUTPUT FORMAT is present and fully generated.
"""

    llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.3, max_tokens=6000)
    response = await llm.ainvoke([HumanMessage(content=prompt)])
    return response.content.strip()


async def modify_single_section(
    section_name: str,
    section_text: str,
    heading_hint: str,
    profile_context: str,
    rules: str,
    modification_request: str,
) -> tuple[str, str]:
    prompt = f"""{profile_context}
{rules}

SECTION EDIT MODE:
- Modify ONLY the requested section.
- Do NOT regenerate the entire plan.
- Keep the same heading for this section.
- You MUST wrap the entire updated section in <updated_section> and </updated_section> tags.
- Do not include any explanations, introductory text, or concluding text outside the XML tags.
- Keep the style practical and consistent with the rest of the user's plan.
- Respect the requested change exactly, but avoid unnecessary changes.

Target section: {section_name}

Section heading reference:
{heading_hint}

Current section:
{section_text}

User modification request:
{modification_request}

Return the updated section wrapped in <updated_section> and </updated_section> tags.
"""

    llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.2, max_tokens=4000)
    response = await llm.ainvoke([HumanMessage(content=prompt)])
    content = response.content.strip()
    cleaned = extract_section_content(content)
    return section_name, cleaned


async def modify_plan_sections(
    profile: dict,
    thread_id: str,
    section_map: dict,
    target_sections: list[str],
    modification_request: str,
    medical_restrictions: list = None,
    medical_tips: list = None,
) -> str:
    """
    Modify only selected plan sections and merge them back locally using parallel LLM requests.
    """
    profile_context = _build_profile_context(profile, medical_restrictions, medical_tips)
    rules = _build_global_rules()

    headings = {
        "summary": "## BMI Score\n## Daily Calories\n## Macronutrients",
        "diet": "## 7-Day Diet Plan",
        "workout": "## Weekly Workout Plan",
        "tips": "## Tips",
    }

    tasks = []
    for section_name in target_sections:
        section_text = (section_map or {}).get(section_name, "").strip()
        heading_hint = headings.get(section_name, "")
        if not section_text:
            section_text = heading_hint
        
        tasks.append(
            modify_single_section(
                section_name,
                section_text,
                heading_hint,
                profile_context,
                rules,
                modification_request
            )
        )
    
    results = await asyncio.gather(*tasks)
    
    updated_sections = dict(section_map)
    for section_name, cleaned_text in results:
        updated_sections[section_name] = cleaned_text

    ordered_sections = []
    for key in ["summary", "diet", "workout", "tips"]:
        part = updated_sections.get(key, "")
        if part and part.strip():
            ordered_sections.append(part.strip())

    return "\n\n".join(ordered_sections).strip()


async def classify_and_analyze_message(msg: str, has_old_plan: bool) -> dict:
    """
    Analyze the user's message using LLM to classify if they want to modify their plan,
    if it requires full regeneration, and which sections are targeted.
    """
    # If the user doesn't have an old plan, it cannot be a modification request.
    if not has_old_plan:
        return {
            "is_modification": False,
            "requires_full_regeneration": False,
            "target_sections": []
        }

    prompt = f"""
Analyze the user's message to determine their intent regarding their fitness/diet plan.
Classify the intent into a JSON object.

Allowed target sections: "summary", "diet", "workout", "tips"

Determine:
1. "is_modification": true if the user is requesting changes, updates, edits, swaps, or additions to their current diet/workout plan. (e.g. "I don't like broccoli", "change Tuesday workout", "remove paneer", "make workout easier"). false if they are just asking a general question, greeting, or saying something unrelated.
2. "requires_full_regeneration": true if the modification request is global or changes fundamental parameters like their weight, height, goal, or diet preference (vegetarian/vegan/non-veg), which requires recalculating calories/macros and rebuilding the entire plan. false if they are requesting minor, localized swaps or edits (like changing one exercise, swapping one ingredient, or modifying a specific day's routine).
3. "target_sections": a list containing any of the sections that need to be modified:
   - "summary": for calorie/macros changes or BMI details.
   - "diet": for food, meal, cuisine, ingredient swaps/changes.
   - "workout": for exercises, days, workout structure, reps/sets changes.
   - "tips": for hydration, recovery, general advice.

Return ONLY a valid JSON object block. Do not include any explanation or conversational text.

User message: "{msg}"
"""
    try:
        # Use a high quality model for intent classification
        llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.0)
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        content = response.content.strip()
        
        # Robust JSON parser
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL | re.IGNORECASE)
        if json_match:
            json_str = json_match.group(1).strip()
        else:
            braces_match = re.search(r"(\{.*?\})", content, re.DOTALL)
            json_str = braces_match.group(1).strip() if braces_match else content.strip()
            
        data = json.loads(json_str)
        return {
            "is_modification": bool(data.get("is_modification", False)),
            "requires_full_regeneration": bool(data.get("requires_regeneration", data.get("requires_full_regeneration", False))),
            "target_sections": [str(s) for s in data.get("target_sections", []) if s in ["summary", "diet", "workout", "tips"]]
        }
    except Exception:
        # Secure fallback: if anything fails, treat as a general Q&A / non-modification
        return {
            "is_modification": False,
            "requires_full_regeneration": False,
            "target_sections": []
        }


async def generate_grocery_list_from_plan(plan_text: str) -> dict:
    """
    Use the LLM to extract all food ingredients from the 7-day diet plan
    and group them by shopping category with approximate weekly quantities.
    Returns a dict: {"categories": [{"name": str, "items": [str, ...]}, ...]}
    """
    prompt = f"""You are a grocery list assistant. Extract ALL food ingredients from this 7-day diet plan and organize them into a weekly shopping list.

Group the items by the following categories (use only categories that have items):
- Proteins
- Vegetables & Fruits
- Grains & Cereals
- Dairy & Alternatives
- Fats & Oils
- Condiments & Spices
- Beverages & Others

RULES:
1. Combine duplicate ingredients across days and sum up approximate weekly quantities.
2. Add approximate weekly quantity to each item (e.g. "Chicken breast — 700g", "Eggs — 14 pcs").
3. Include ONLY food items — skip exercises, water intake instructions, and supplements.
4. Keep item names concise and clear.
5. Return ONLY valid JSON in this exact format, nothing else:

{{
  "categories": [
    {{
      "name": "Proteins",
      "items": ["Chicken breast — 700g", "Eggs — 14 pcs"]
    }},
    {{
      "name": "Vegetables & Fruits",
      "items": ["Spinach — 400g", "Banana — 7 pcs"]
    }}
  ]
}}

Diet Plan:
{plan_text[:4000]}
"""
    try:
        llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.0, max_tokens=2000)
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        content = response.content.strip()

        # Robust JSON extraction
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL | re.IGNORECASE)
        if json_match:
            json_str = json_match.group(1).strip()
        else:
            braces_match = re.search(r"(\{.*\})", content, re.DOTALL)
            json_str = braces_match.group(1).strip() if braces_match else content.strip()

        data = json.loads(json_str)
        # Validate structure
        if "categories" not in data or not isinstance(data["categories"], list):
            raise ValueError("Invalid grocery list structure")
        return data
    except Exception:
        return {
            "categories": [
                {"name": "All Items", "items": ["Could not parse grocery list. Please try again."]}
            ]
        }
