from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import os

from pydantic import BaseModel
from pto_agent import ask  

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

@app.post("/bot/response")
async def get_bot_response(request: MessageRequest):
    bot_response, _ = ask(request.user_message)  # call your Session 7 agent's entry point
    return {"response": bot_response}   
    