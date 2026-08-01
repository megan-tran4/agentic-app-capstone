from fastapi import FastAPI, status, Request
from fastapi.middleware.cors import CORSMiddleware
import os
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from pto_agent import app as graph_app  # Import the compiled LangGraph app

app = FastAPI()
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

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    print("\n--------------------------------------------------")
    print("❌ FASTAPI GENERAL EXCEPTION:")
    print("Exception:", str(exc))
    try:
        body = await request.json()
        print("Received Payload Body:", body)
    except Exception:
        print("Could not parse JSON body")
    print("--------------------------------------------------\n")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": str(exc)},
    )

def ask(text, thread_id: str = "default_thread") -> tuple[str, list]:
    """
    Send a message to the agent using thread persistence.
    Returns (final_reply_content, full_message_history).
    """
    config = {
        "configurable": {
            "thread_id": thread_id  # Tells LangGraph which state/history to load
        }
    }
    
    # Send ONLY the new message. LangGraph retrieves history & extracted slots from thread memory!
    result = graph_app.invoke(
        {"messages": [HumanMessage(content=text)]}, 
        config=config
    )
    
    return result["messages"][-1].content, result["messages"]

@app.post("/bot/response")
async def get_bot_response(request: MessageRequest):
    session_id = request.session_id or "default_session"
    bot_response, _ = ask(request.user_message, thread_id=session_id)  
    print(f"Bot response: {bot_response}") 
    return {"response": bot_response}   
    