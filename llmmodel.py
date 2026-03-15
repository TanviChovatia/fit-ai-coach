import os
from pathlib import Path
from langchain_groq import ChatGroq
from langchain.tools import tool
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph.message import add_messages
from langchain_core.messages import HumanMessage, ToolMessage, SystemMessage
from typing import Annotated, TypedDict
from dotenv import load_dotenv

load_dotenv()


# ── System Prompt ──────────────────────────────────────────────────────────────
def load_system_prompt():
    prompt_path = Path("prompt/sys1.txt")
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
def calorie_calculator(age: int, weight: float, height: float, activity_level: str) -> str:
    """Calculate daily maintenance calories. activity_level: sedentary, moderate, active."""
    bmr = 10 * float(weight) + 6.25 * float(height) - 5 * int(age) + 5
    mult = {"sedentary": 1.2, "moderate": 1.55, "active": 1.725}
    calories = bmr * mult.get(activity_level.lower(), 1.2)
    return f"Estimated daily maintenance calories: {round(calories)} kcal"


# ── State — summary field added for Middleware 1 (Summarization) ───────────────
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    summary: str   # stores compressed history of old messages


# ── create_agent ───────────────────────────────────────────────────────────────
def create_agent(model: str, tools: list, prompt: str):
    """
    Custom create_agent built from scratch using StateGraph.
    prompt= passed once at agent creation, exactly like create_react_agent.

    Usage:
        agent = create_agent(
            model="llama-3.1-8b-instant",
            tools=[bmi_calculator, calorie_calculator],
            prompt="You are a helpful assistant",
        )
        agent.invoke({"messages": [{"role": "user", "content": "..."}]})
    """

    llm = ChatGroq(model=model, temperature=0.7)
    tools_map = {t.name: t for t in tools}
    llm_with_tools = llm.bind_tools(tools)
    memory = MemorySaver()

    # system prompt set ONCE here at graph creation — same as create_react_agent
    system_message = SystemMessage(content=prompt)

    # ── Middleware 1 Helper: Summarization ─────────────────────────────────────
    def summarize_messages(messages: list, existing_summary: str) -> str:
        """
        Compresses old messages into a short paragraph.
        Preserves: name, age, gender, height, weight,
                   activity level, goal, diet, medical conditions.
        """
        if existing_summary:
            # extend existing summary with new messages
            summary_prompt = (
                f"Previous summary: {existing_summary}\n\n"
                f"New messages:\n"
                f"{chr(10).join([f'{m.type}: {m.content}' for m in messages])}\n\n"
                "Update the summary to include new information. "
                "Keep it under 5 sentences. Focus only on: "
                "name, age, gender, height, weight, activity level, "
                "goal, diet preference, medical conditions."
            )
        else:
            # first time summarizing
            summary_prompt = (
                f"Summarize this fitness chatbot conversation in 3-4 sentences.\n"
                f"Focus only on: name, age, gender, height, weight, "
                f"activity level, goal, diet preference, medical conditions.\n\n"
                f"Messages:\n"
                f"{chr(10).join([f'{m.type}: {m.content}' for m in messages])}"
            )

        response = llm.invoke([HumanMessage(content=summary_prompt)])
        return response.content

    # ── Node 1: call LLM — Middleware 1: Summarization ────────────────────────
    def call_llm(state: AgentState):
        messages = state["messages"]
        summary = state.get("summary", "")

        # trigger summarization when conversation exceeds 10 messages
        if len(messages) > 10:
            # split: old messages to summarize, recent 4 to keep as-is
            old_messages = messages[:-4]
            recent_messages = messages[-4:]

            # compress old messages into summary
            summary = summarize_messages(old_messages, summary)

            # replace old messages with 1 summary message + recent messages
            summary_message = SystemMessage(
                content=f"[Conversation Summary]: {summary}"
            )
            messages_to_send = [system_message, summary_message] + recent_messages
        else:
            # conversation still short — send everything normally
            messages_to_send = [system_message] + messages

        response = llm_with_tools.invoke(messages_to_send)
        return {
            "messages": [response],
            "summary": summary      # persist updated summary in state
        }

    # ── Node 2: call tools — Middleware 2: Tool Error Handling ─────────────────
    def call_tools(state: AgentState):
        last_message = state["messages"][-1]
        tool_results = []
        for tool_call in last_message.tool_calls:
            try:
                tool_fn = tools_map[tool_call["name"]]
                result = tool_fn.invoke(tool_call["args"])
            except Exception as e:
                # instead of crashing, return friendly message back to LLM
                result = f"Tool {tool_call['name']} failed: {str(e)}. Ask user to provide valid inputs."
            tool_results.append(
                ToolMessage(
                    content=str(result),
                    tool_call_id=tool_call["id"],
                )
            )
        return {"messages": tool_results}

    # ── Router: go to tools or end ─────────────────────────────────────────────
    def should_continue(state: AgentState):
        last_message = state["messages"][-1]
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "call_tools"
        return END

    # ── Build graph ────────────────────────────────────────────────────────────
    graph = StateGraph(AgentState)
    graph.add_node("call_llm", call_llm)
    graph.add_node("call_tools", call_tools)
    graph.set_entry_point("call_llm")
    graph.add_conditional_edges("call_llm", should_continue)
    graph.add_edge("call_tools", "call_llm")

    return graph.compile(checkpointer=memory)


# ── Instantiate agent — prompt= passed once, just like create_react_agent ──────
agent = create_agent(
    model="llama-3.1-8b-instant",
    tools=[bmi_calculator, calorie_calculator],
    prompt=SYSTEM_PROMPT,
)


# ── chat_reply ─────────────────────────────────────────────────────────────────
async def chat_reply(user_message: str, thread_id: str, db_profile: dict) -> str:
    """Standard conversational turn using thread-based memory."""
    config = {"configurable": {"thread_id": thread_id}}
    known_data = {k: v for k, v in db_profile.items() if v}
    context = f"CURRENT_DB_DATA (already collected, do NOT ask again): {known_data}\n\nUser Message: {user_message}"
    result = await agent.ainvoke(
        {"messages": [HumanMessage(content=context)]},
        config=config
    )
    return result["messages"][-1].content


# ── generate_full_plan ─────────────────────────────────────────────────────────
async def generate_full_plan(
    profile: dict,
    thread_id: str,
    old_plan_text: str = None,
    modification_request: str = None
) -> str:
    config = {"configurable": {"thread_id": thread_id}}

    if old_plan_text and modification_request:
        # User kept same goal but wants specific changes
        prompt = (
            f"Profile: {profile}.\n\n"
            f"PREVIOUS PLAN:\n{old_plan_text}\n\n"
            f"USER FEEDBACK / REQUESTED CHANGES:\n{modification_request}\n\n"
            "Based on the user's feedback and the problems they faced, generate a fully UPDATED 7-day plan. "
            "Address every concern they mentioned. Recalculate BMI and calories if needed. "
            "Format with clear markdown sections:\n"
            "## What Changed\n## BMI Score\n## Daily Calories\n"
            "## 7-Day Diet Plan\n## 7-Day Workout Plan\n## Tips"
        )
    elif old_plan_text and not modification_request:
        # Returning user with new goal — start fresh (ignore old plan)
        prompt = (
            f"Profile: {profile}.\n\n"
            "Generate a complete NEW 7-day fitness and meal plan for this updated goal. "
            "Use the tools to calculate BMI and daily calories. "
            "Format with clear markdown sections:\n"
            "## BMI Score\n## Daily Calories\n## 7-Day Diet Plan\n## 7-Day Workout Plan\n## Tips"
        )
    else:
        # Brand new user — fresh plan
        prompt = (
            f"Profile: {profile}.\n\n"
            "Using the tools available, calculate BMI and daily calories, then generate "
            "a complete 7-day fitness and meal plan. Format with clear markdown sections:\n"
            "## BMI Score\n## Daily Calories\n## 7-Day Diet Plan\n## 7-Day Workout Plan\n## Tips"
        )

    result = await agent.ainvoke(
        {"messages": [HumanMessage(content=prompt)]},
        config=config
    )
    return result["messages"][-1].content