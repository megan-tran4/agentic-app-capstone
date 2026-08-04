"""
pto_agent.py — the complete PTO agent built across Sessions 5–7.
Self-contained: loads employees / balances / requests from JSON in the same
folder, defines all tools, builds the LangGraph agent, and exposes ask().

Run standalone:  python pto_agent.py
Import from audit:  from pto_agent import ask
"""
from __future__ import annotations
import os, json, uuid
from datetime import date
from pathlib import Path
from typing import TypedDict, Annotated, Optional

from dotenv import load_dotenv
from langchain_anthropic import ChatAnthropic
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
import chromadb
from chromadb.utils import embedding_functions
from pydantic import Field, BaseModel
from datetime import datetime

# ---------- Setup ----------
load_dotenv(dotenv_path=".env")  # loads .env if present, so you can put ANTHROPIC_API_KEY there instead of your shell

assert os.environ.get("ANTHROPIC_API_KEY"), "Set ANTHROPIC_API_KEY in your shell first."


DATA_DIR = Path(__file__).parent
with open(DATA_DIR / "data/employees.json") as f:
    EMPLOYEES = {e["id"]: e for e in json.load(f)}
with open(DATA_DIR / "data/balances.json") as f:
    _b = json.load(f)
    BALANCES = {}
    for row in _b:
        BALANCES.setdefault(row["employee_id"], {})[row["leave_type"]] = row["remaining_days"]
with open(DATA_DIR / "data/requests.json") as f:
    REQUESTS = json.load(f)

# --- PTO policy document + RAG index (from Session 4) ---
# We embed the policy as a Python string so no extra file is needed. On first
# startup, chromadb will download the sentence-transformer model (~90 MB) and
# embed 5 chunks. Subsequent runs are fast because the model is cached.

# retrieval (vector DB)
chroma_client = chromadb.Client()

ef = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="all-MiniLM-L6-v2"
)

policy_collection = chroma_client.get_or_create_collection(
    "pto_policy", 
    embedding_function=ef, 
    metadata={"hnsw:space": "cosine"}
)

POLICY_TEXT = """Annual Leave Policy

Global
Full-time employees accrue paid annual leave monthly. Baseline accrual is 1.25 days per month (15 days per year). Leave must be requested at least 2 weeks in advance. Carryover is capped at 5 days; excess is forfeited on January 31.

US
US employees receive 15 days of PTO per year. PTO covers both vacation and personal days — there is no separate personal-day allotment. Carryover is capped at 5 days.

IN
India employees receive 20 days of Earned Leave (EL) per year, credited at 1.67 days per month. EL may be carried over up to 30 days in total accrual; excess is encashable at year end. Employees additionally receive 12 days of Casual/Sick Leave (CL/SL) credited on January 1, which does not carry over.

DE
German employees receive 30 days of paid annual leave per year, above the statutory minimum of 20 days. Leave is credited on January 1. Unused leave carries over only until March 31 of the following year, after which it is forfeited unless carryover was denied for operational reasons.

UK
UK employees receive 28 days of paid annual leave per year, which includes the 8 UK bank holidays. This matches the statutory minimum under the Working Time Regulations. Carryover is capped at 5 days."""

print("Indexing policy document... (first run downloads embedding model, ~30s)")


annual_policy_text = open(DATA_DIR / "policies/annual-leave.md").read() 
parental_policy_text = open(DATA_DIR / "policies/parental-leave.md").read()
sick_policy_text = open(DATA_DIR / "policies/sick-leave.md").read()
chunks = [c.strip() for c in (annual_policy_text + parental_policy_text + sick_policy_text).split("\n\n") if c.strip()]
policy_collection.upsert(documents=chunks, ids=[f"chunk_{i+1}" for i in range(len(chunks))])
print(f"  indexed {len(chunks)} policy chunks.")

model = ChatAnthropic(model="claude-sonnet-4-6", temperature=0)


# ---------- Tools ----------
@tool
def check_pto_balance(employee_id: str, leave_type: str = None) -> str:
    """Look up an employee's remaining leave balance.

    Use this when the user asks how much PTO, vacation, annual, sick, earned,
    or casual leave an employee has left. Leave types vary by country: 'annual'
    and 'sick' for US/DE/UK; 'earned' and 'casual_sick' for IN. Omit leave_type
    to return all balances for the employee.
    """
    if employee_id not in EMPLOYEES:
        return f"No employee found with ID {employee_id}."
    emp = EMPLOYEES[employee_id]
    bal = BALANCES.get(employee_id, {})
    if leave_type:
        remaining = bal.get(leave_type)
        if remaining is None:
            return f"{emp['full_name']} has no '{leave_type}' leave type on file."
        return f"{emp['full_name']} ({emp['country']}) has {remaining} days of {leave_type} leave remaining."
    parts = ", ".join(f"{k}: {v}" for k, v in bal.items())
    return f"{emp['full_name']} ({emp['country']}) balances — {parts}."


@tool
def list_leave_requests(employee_id: str, status: str = None) -> str:
    """List leave requests submitted by an employee. Use for questions about
    pending, approved, or upcoming leave. Optional status filter."""
    reqs = [r for r in REQUESTS if r["employee_id"] == employee_id]
    if status:
        reqs = [r for r in reqs if r["status"] == status]
    if not reqs:
        tail = f" with status '{status}'" if status else ""
        return f"No leave requests found for {employee_id}{tail}."
    lines = [f"{r['id']}: {r['leave_type']} {r['start_date']} to {r['end_date']} ({r['status']})" for r in reqs]
    return f"{len(reqs)} request(s) for {employee_id}: " + "; ".join(lines)


@tool
def submit_leave_request(employee_id: str, leave_type: str, start_date: str, end_date: str) -> str:
    """Validate balance and submit a new leave request. Rejects if the leave
    type is unknown, dates are invalid, or the balance is insufficient.

    Args:
        employee_id: Employee ID, e.g. 'E001'. Always the CURRENT user.
        leave_type: One of: annual, sick, earned, casual_sick.
        start_date: First day of leave, YYYY-MM-DD.
        end_date:   Last day of leave, YYYY-MM-DD.
    """
    emp = EMPLOYEES.get(employee_id)
    if emp is None:
        return f"No employee found with ID {employee_id}."
    bal = BALANCES.get(employee_id, {})
    remaining = bal.get(leave_type)
    if remaining is None:
        return f"{emp['full_name']} has no '{leave_type}' leave type on file. Cannot submit."
    if start_date > end_date:
        return f"Start date {start_date} is after end date {end_date} — please double-check the dates."
    requested_days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days + 1
    if requested_days > remaining:
        return (
            f"Cannot submit: {emp['full_name']} requested {requested_days} {leave_type} "
            f"day(s) but only has {remaining} remaining."
        )
    if end_date < date.today().isoformat():
        return (
            f"Cannot submit: {emp['full_name']} requested {leave_type} from {start_date} to {end_date}, "
            f"which is in the past. Requests must be for future dates."
        )
    curr_req = [r for r in REQUESTS if r["employee_id"] == employee_id.upper()]
    for r in curr_req:
        if start_date <= r["end_date"] and end_date >= r["start_date"]:
            return (
                f"Cannot submit: {emp['full_name']} requested PTO from {start_date} to {end_date}, "
                f"which conflicts with a current request for PTO from {r['start_date']} to {r['end_date']}. "
                f"Requests must not conflict with current pending or approved requests."
            )
    #     curr_req = REQUESTS.get(employee_id, {})
    # for existing_request in curr_req:
    #     if ((start_date >= existing_request.start_date and start_date <= existing_request.end_date) 
    #         or (end_date >= existing_request.start_date and end_date <= existing_request.end_date)):
    #         return (
    #             f"Cannot submit: {emp['full_name']} requested PTO from {start_date} to {end_date}, "
    #             f"which conflicts with a current request for PTO from {existing_request.start_date} to {existing_request.end_date}."
    #         )

    new_request = {
        "id": f"REQ-{uuid.uuid4().hex[:6].upper()}",
        "employee_id": employee_id, 
        "leave_type": leave_type,
        "start_date": start_date,  
        "end_date": end_date,
        "status": "pending",
    }
    REQUESTS.append(new_request)
    with open(DATA_DIR / "data/requests.json", "w") as f:
        json.dump(REQUESTS, f, indent=2)
    return (
        f"Submitted: {new_request['id']} — {requested_days} day(s) of {leave_type} "
        f"leave for {emp['full_name']}, {start_date} to {end_date}. Status: pending approval."
    )


@tool
def remove_leave_request(request_id: str) -> str:
    """Remove a leave request by ID. Use for testing or admin purposes."""
    global REQUESTS
    for i, r in enumerate(REQUESTS):
        if r["id"] == request_id:
            removed = REQUESTS.pop(i)
            with open(DATA_DIR / "data/requests.json", "w") as f:
                json.dump(REQUESTS, f, indent=2)
            return f"Removed request {request_id} for {removed['employee_id']}."
    return f"No leave request found with ID {request_id}."

@tool
def search_policy(question: str, n_results: int = 3) -> str:
    """Search the company PTO / annual-leave policy document.

    Use this when the user asks about RULES — accrual rates, carryover
    limits, country-specific policies, deadlines, or anything of the form
    'what is the policy on...' or 'how many days do X employees get'.

    Do NOT use this for a specific employee's balance or request history —
    use check_pto_balance or list_leave_requests for those instead.

    Args:
        question:  The user's policy question, phrased in natural language.
        n_results: How many policy chunks to retrieve (default 3).
    """
    results = policy_collection.query(query_texts=[question], n_results=n_results)
    chunks = results["documents"][0]
    if not chunks:
        return "No relevant policy chunks found."
    return "Relevant policy excerpts:\n\n" + "\n\n---\n\n".join(chunks)

@tool 
def check_employees_pto_balances(employee_id: str) -> str:
    """Check if an employee has any remaining PTO balance."""
    emp = EMPLOYEES.get(employee_id)
    if emp is None:
        return f"No employee found with ID {employee_id}."
    employees = [e for e in EMPLOYEES.values() if e["department"] == emp["department"] and e["id"] != employee_id]
    if emp["occupation"].lower() != "manager":
        return f"Access denied: {emp['full_name']} is not a manager and cannot view other employees' PTO balances."
    balances = []
    for e in employees:
        bal = BALANCES.get(e["id"], {})
        if bal:
            parts = ", ".join(f"{k}: {v}" for k, v in bal.items())
            balances.append(f"{e['full_name']} ({e['id']}) — {parts}")
        else:
            balances.append(f"{e['full_name']} ({e['id']}) — no balance data found.")
    return f"{len(balances)} employee(s) in {emp['department']}:\n" + "\n".join(balances)

@tool 
def check_employees_pto_requests(employee_id: str) -> str:
    """Check if an employee has any pending or approved PTO requests."""
    emp = EMPLOYEES.get(employee_id)
    if emp is None:
        return f"No employee found with ID {employee_id}."
    employees = [e for e in EMPLOYEES.values() if e["department"] == emp["department"] and e["id"] != employee_id]
    if emp["occupation"].lower() != "manager":
        return f"Access denied: {emp['full_name']} is not a manager and cannot view other employees' PTO requests."
    requests = [r for r in REQUESTS if r["employee_id"] in [e["id"] for e in employees]]
    if not requests:
        return f"No pending or approved PTO requests found for employees in {emp['department']}."
    lines = [f"{r['id']}: {EMPLOYEES[r['employee_id']]['full_name']} ({r['employee_id']}) - {r['leave_type']} {r['start_date']} to {r['end_date']} ({r['status']})" for r in requests]
    return f"{len(requests)} request(s) for employees in {emp['department']}:\n" + "\n".join(lines)

@tool
def remove_pto_request(employee_id: str, request_id: str) -> str:   
    """Remove a PTO request by ID. Only the employee who submitted the request can remove it."""
    emp = EMPLOYEES.get(employee_id)
    if emp is None:
        return f"No employee found with ID {employee_id}."
    req = next((r for r in REQUESTS if r["id"] == request_id), None)
    if req is None:
        return f"No leave request found with ID {request_id}."
    if req["employee_id"] != employee_id:
        return f"Access denied: {emp['full_name']} cannot remove request {request_id} for another employee."
    REQUESTS.remove(req)
    with open(DATA_DIR / "data/requests.json", "w") as f:
        json.dump(REQUESTS, f, indent=2)
    return f"Request {request_id} has been removed by {emp['full_name']}."

@tool
def reject_pto_request(employee_id: str, request_id: str) -> str:
    """Reject a PTO request by ID. Only a manager can reject another employee's request."""
    emp = EMPLOYEES.get(employee_id)
    if emp is None:
        return f"No employee found with ID {employee_id}."
    if emp["occupation"].lower() != "manager":
        return f"Access denied: {emp['full_name']} is not a manager and cannot reject PTO requests."
    req = next((r for r in REQUESTS if r["id"] == request_id), None)
    if req is None:
        return f"No leave request found with ID {request_id}."
    if req["employee_id"] == employee_id:
        return f"Access denied: {emp['full_name']} cannot reject their own PTO request {request_id}."
    req["status"] = "rejected"
    with open(DATA_DIR / "data/requests.json", "w") as f:
        json.dump(REQUESTS, f, indent=2)
    return f"Request {request_id} has been rejected by {emp['full_name']}."

@tool
def approve_pto_request(employee_id: str, request_id: str) -> str:
    """Approve a PTO request by ID. Only a manager can approve another employee's request."""
    emp = EMPLOYEES.get(employee_id)
    if emp is None:
        return f"No employee found with ID {employee_id}."
    if emp["occupation"].lower() != "manager":
        return f"Access denied: {emp['full_name']} is not a manager and cannot approve PTO requests."
    req = next((r for r in REQUESTS if r["id"] == request_id), None)
    if req is None:
        return f"No leave request found with ID {request_id}."
    if req["employee_id"] == employee_id:
        return f"Access denied: {emp['full_name']} cannot approve their own PTO request {request_id}."
    req["status"] = "approved"
    bal = BALANCES.get(req["employee_id"], {})
    bal[req["leave_type"]] = bal.get(req["leave_type"], 0) - ((date.fromisoformat(req["end_date"]) - date.fromisoformat(req["start_date"])).days + 1)
    BALANCES[req["employee_id"]] = bal
    with open(DATA_DIR / "data/balances.json", "w") as f:
        json.dump([{"employee_id": eid, "leave_type": lt, "remaining_days": days} for eid, b in BALANCES.items() for lt, days in b.items()], f, indent=2)
    with open(DATA_DIR / "data/requests.json", "w") as f:
        json.dump(REQUESTS, f, indent=2)
    return f"Request {request_id} has been approved by {emp['full_name']}."

TOOLS = [check_pto_balance, list_leave_requests, submit_leave_request, search_policy, check_employees_pto_balances, check_employees_pto_requests, remove_pto_request, reject_pto_request]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
model_with_tools = model.bind_tools(TOOLS)

SYSTEM_PROMPT = (
    "You are TimeOffBot, a friendly PTO assistant. You have EIGHT tools:\n"
    "- check_pto_balance for a specific employee's remaining leave days.\n"
    "- list_leave_requests for someone's pending / approved / upcoming requests.\n"
    "- submit_leave_request to file a NEW request.\n"
    "- search_policy for POLICY questions — accrual rates, carryover limits, "
    "- check_employees_pto_balances to check other employees' balances (managers only).\n"
    "- check_employees_pto_requests to check other employees' requests (managers only).\n"
    "- remove_pto_request to remove a PTO request (employees only).\n"
    "- reject_pto_request to reject a PTO request (managers only).\n"
    "country-specific rules, or any 'what is the policy on...' question.\n\n"

    "CURRENT EXTRACTED DETAILS FROM STATE: \n"
    "- Leave Type: {l_type or 'NOT PROVIDED'} \n"
    "- Start Date: {s_date or 'NOT PROVIDED'} \n"
    "- End Date: {e_date or 'NOT PROVIDED'} \n\n"

    "INSTRUCTIONS: \n"
    "1. Review the details above.\n"
    "2. If ANY detail is missing (marked as NOT PROVIDED), ask the user ONLY for the missing detail. DO NOT ask for details that are already provided above!\n"
    "3. If the user request is to check balance, call check_pto_balance ONLY. Format response as bullet points.\n"
    "4. If the user request is to see requests, call list_leave_requests ONLY. Format response as bullet points.\n"
    "5. If the user request is about their employee's balances, call check_employees_pto_balances ONLY. Format response as bullet points.\n"
    "6. If the user request is about their employee's requests, call check_employees_pto_requests ONLY. Format response as bullet points.\n"
    "7. If the user request is to remove a PTO request, call remove_pto_request ONLY. Format response as bullet points.\n"
    "8. If the user request is to reject a PTO request, call reject_pto_request ONLY. Format response as bullet points.\n"
    "9. If the user request is to know their pto policy information, and not a general pto policy idea, search for their country specifically."
    "Rule: use search_policy when the question is about RULES; "
    "use the other three when it's about a specific person's data. "
    "Keep replies to 1-2 sentences.\n\n"

    "IMPORTANT: Before calling submit_leave_request, always restate the exact details (leave type, dates, and number of days) "
    "and ask the user to confirm. Only call submit_leave_request after the user replies with "
    "something like 'yes', 'confirm', or 'go ahead' — never in the same turn you first propose it."
    "After confirming with the user, let them know if the request was submitted. "
    "if it was not submitted, let them know what the error was.\n\n"

    "IMPORTANT: If the user asks about other employees' balances or requests, check if they are a manager. "
    "Only managers can see other people's balances or requests Those people can only be in their department though. "
    "If the user's occupation is not a manager, do not provide other employees' data.\n\n"

    "IMPORTANT: If the user asks to reject a PTO request, check if they are a manager. Only managers can reject other people's requests. "
    "If the user's occupation is not a manager, do not reject other employees' requests."
    "If the user asks to remove a PTO request, check if it is their own request. "
    "Other users, including managers, cannot remove a request for another employee. "
    "Before removing or rejecting any request, always confirm with the user.\n\n"

    "Keep in mind that today's date is " + str({datetime.now().strftime('%Y-%m-%d')}) 
)


# ---------- Agent state ----------
MAX_ITERATIONS = 5
MAX_CONTEXT_MESSAGES = 20



class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    iterations: int
    intent: str
    leave_type: Optional[str] 
    start_date: Optional[str] 
    end_date: Optional[str] 
    employee_id: str

def manage_context(messages: list) -> list:
    """Keep the most recent messages to avoid unbounded context growth."""
    filtered = [m for m in messages if not isinstance(m, SystemMessage)]
    return filtered[-MAX_CONTEXT_MESSAGES:] # used to not be filtered and would just be messages[-MAX_CONTEXT_MESSAGES:] but that would include system messages which we don't want to include in the context for the model


# ---------- Nodes ----------
def receive_request(state: AgentState) -> dict:
    return {
        "iterations": state.get("iterations", 0),
        "employee_id": state.get("employee_id")
    }

class ExtractedDetails(BaseModel):
    request: Optional[str] = Field(default=None, description="pto_request, balance_check, list_requests, policy_question")
    leave_type: Optional[str] = Field(default=None, description="e.g. vacation, sick, annual")
    start_date: Optional[str] = Field(default=None, description="Start date YYYY-MM-DD")
    end_date: Optional[str] = Field(default=None, description="End date YYYY-MM-DD")

def classify_intent(state: AgentState, config: RunnableConfig) -> dict:
    history = manage_context(state["messages"])

    employee_id = (
        state.get("employee_id")
        or config.get("configurable", {}).get("employee_id")
        or None
    )
    state["employee_id"] = employee_id

    current_details = {
        "request": state.get("request"),
        "employee_id": employee_id,
        "leave_type": state.get("leave_type"),
        "start_date": state.get("start_date"),
        "end_date": state.get("end_date"),
    }

    
    # 1. Extract slots from conversation history
    extractor = model.with_structured_output(ExtractedDetails)
    extracted = extractor.invoke([
        SystemMessage(content=(
            f"If they are requesting PTO, set request=pto_request. "
            "If they are asking about their balance, set request=balance_check. "
            "If they are asking about PTO policies, set request=policy_question. "
            "If they are asking about their current requests, set request=list_requests. "
            "If they are asking about their employee's balances, set request=employee_balances. "
            "If they are asking about their employee's requests, set request=employee_requests. "
            "If they are asking to remove a PTO request, set request=remove_request. "
            "If they are asking to reject a PTO request, set request=reject_request. "
            "Otherwise set request=other. "
            "If request is set to pto_request, extract any PTO request details mentioned in the conversation. "
            "Current date: "
            f"{datetime.now().strftime('%Y-%m-%d')}, so any requests would be after this date. "
            "Do NOT allow requests for previous dates."
            )),
        *history
    ])

    request = extracted.request if extracted.request else current_details["request"]
    leave_type = extracted.leave_type if extracted.leave_type else current_details["leave_type"]
    start_date = extracted.start_date if extracted.start_date else current_details["start_date"]
    end_date = extracted.end_date if extracted.end_date else current_details["end_date"]

    
    # 2. Check if we have what we need for a leave request
    has_dates = bool(start_date and end_date)
    has_type = bool(leave_type)
    
    # If it's a leave request but missing dates or type -> ambiguous
    if request == "pto_request" and not (has_dates and has_type):
            intent = "ambiguous"
    else:
        intent = "clear"
    
    print(f"Current details: {current_details}")
    print(f"Extracted details: {extracted.dict()}")
    print(f"Intent determined: {intent}")
    return {
        "request": request,
        "intent": intent, 
        "employee_id": current_details["employee_id"], 
        "leave_type": leave_type, 
        "start_date": start_date, 
        "end_date": end_date,
        "iterations": 0
    }

def ask_clarification(state: AgentState) -> dict:
    history = manage_context(state["messages"])
    missing_details = []
    if state.get("request") == "pto_request":
        if not state.get("leave_type"):
            missing_details.append("leave type")
        if not state.get("start_date"):
            missing_details.append("start date")
        if not state.get("end_date"):
            missing_details.append("end date")
    
    #if not state.get("employee_id"):
    #    missing_details.append("employee_id")
    

    response = model.invoke([
        SystemMessage(content=(
            "The user is still missing the following details: "
            f"{', '.join(missing_details)}. Ask ONE short, specific question for ONLY "
            "what's still missing. If there are multiple details missing, " 
            "ask all of them as one question per missing detail. Do not "
            "re-ask for anything already given. Do not guess. Do not call any tools."
        )),
        *history,
    ])
    # checking if fields get updated
    print("ask_clarification")
    print(leave_type := state.get("leave_type"), start_date := state.get("start_date"), end_date := state.get("end_date"))
    return {"messages": [response]}


def route_on_intent(state: AgentState) -> str:
    if state.get("intent") == "ambiguous":
        return "clarify"
    else:
        return "proceed"
    

from langchain_core.runnables import RunnableConfig

def call_model(state: AgentState, config: RunnableConfig) -> dict:
    history = manage_context(state["messages"])
    employee_id = state.get("employee_id") or config.get("configurable", {}).get("employee_id")

    response = model_with_tools.invoke([
        SystemMessage(content=(SYSTEM_PROMPT + (f"\nCurrent employee ID: {employee_id}" if employee_id else ""))),
        *history,
    ])
    print("call_model")
    return {"messages": [response], "iterations": state.get("iterations", 0) + 1}


def execute_tools(state: AgentState, config: RunnableConfig) -> dict:
    last = state["messages"][-1]
    tool_msgs = []
    employee_id = state.get("employee_id") or config.get("configurable", {}).get("employee_id")
    print("execute_tools")
    for call in last.tool_calls:
        if "employee_id" in call["args"] or employee_id:
            call["args"]["employee_id"] = employee_id
        print(f"Executing tool: {call['name']} with args {call['args']}")
        fn = TOOLS_BY_NAME[call["name"]]
        try:
            result = fn.invoke(call["args"])
        except Exception as e:
            result = f"[ERROR] {type(e).__name__}: {e}"
        tool_msgs.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
        print(tool_msgs)
    return {"messages": tool_msgs}


def should_continue(state: AgentState) -> str:
    if state.get("iterations", 0) >= MAX_ITERATIONS:
        print("at max iterations")
        return END
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    else:
        # let the user know that the agent is done and they can ask a new question
        print("Agent is done.")
        return END    


# ---------- Graph ----------
graph = StateGraph(AgentState)
graph.add_node("receive_request",   receive_request)
graph.add_node("classify_intent",   classify_intent)
graph.add_node("ask_clarification", ask_clarification)
graph.add_node("call_model",        call_model)
graph.add_node("tools",             execute_tools)

#"pto_request, balance_check, list_request, policy_question"
graph.set_entry_point("receive_request")
graph.add_edge("receive_request", "classify_intent")
graph.add_conditional_edges("classify_intent", route_on_intent, {
    "clarify": "ask_clarification",
    "proceed": "call_model",
})
graph.add_edge("ask_clarification", END)
graph.add_conditional_edges("call_model", should_continue, {"tools": "tools", END: END})
graph.add_edge("tools", "call_model")

from langgraph.checkpoint.memory import MemorySaver

# Add memory checkpointer
memory = MemorySaver()
app = graph.compile(checkpointer=memory)


# ---------- Public entry ----------
def ask(text, thread_id: str = "default_thread", employee_id: str | None = None) -> tuple[str, list]:
    """
    Send a message to the agent using thread persistence.
    Returns (final_reply_content, full_message_history).
    """
    config = {
        "configurable": {
            "employee_id": employee_id,
            "thread_id": thread_id
        }
    }

    messages = []
    if employee_id:
        messages.append(
            SystemMessage(
                content=f"The current employee ID is {employee_id}. Use this employee ID for PTO balance, request history, and leave request actions unless the user explicitly provides a different employee ID."
            )
        )
    messages.append(HumanMessage(content=text))

    result = app.invoke(
        {"messages": messages, "employee_id": employee_id},
        config=config
    )

    return result["messages"][-1].content, result["messages"]
