from fastapi import FastAPI, status, Request
from fastapi.middleware.cors import CORSMiddleware
import os
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from pto_agent import app as graph_app  # Import the compiled LangGraph app

app = FastAPI()
THREAD_EMPLOYEE_IDS: dict[str, str] = {}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def root():
    return {"status": "healthy"}

class MessageRequest(BaseModel):
    user_message: str
    session_id: str
    employee_id: str | None = None

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    print("\n--------------------------------------------------")
    print("❌ FASTAPI 422 VALIDATION ERROR:")
    print("Errors:", exc.errors())
    try:
        body = await request.json()
        print("Received Payload Body:", body)
    except Exception:
        print("Could not parse JSON body")
    print("--------------------------------------------------\n")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": exc.errors()},
    )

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

    messages = [HumanMessage(content=text)]

    result = graph_app.invoke(
        {"messages": messages, "employee_id": employee_id},
        config=config
    )

    return result["messages"][-1].content, result["messages"]

@app.post("/bot/response")
async def get_bot_response(request: MessageRequest):
    session_id = request.session_id or "default_session"
    if request.employee_id:
        THREAD_EMPLOYEE_IDS[session_id] = request.employee_id

    resolved_employee_id = request.employee_id or THREAD_EMPLOYEE_IDS.get(session_id)
    bot_response, _ = ask(request.user_message, thread_id=session_id, employee_id=resolved_employee_id)
    print(f"Bot response: {bot_response}")
    return {"response": bot_response}
    

@app.post("/login")
async def login(credentials: dict):
    user = credentials.get("user") or credentials.get("username")
    password = credentials.get("password")

    if user and password:
        return {
            "message": "Login successful",
            "token": f"token-{user}",
            "employee_id": user
        }

    # set this as the employee ID in the session for the agent to use
    

    return {"message": "Invalid credentials"}