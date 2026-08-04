import { useState, useEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import './Chatbot.css'

type ChatbotProps = {
  employeeId?: string | null;
};

function Chatbot({ employeeId }: ChatbotProps) {
  const [] = useState(0)
  const [sessionId] = useState(() => {
    const existing = sessionStorage.getItem('chat-session-id');
    if (existing) {
      return existing;
    }

    const nextId = `chat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    sessionStorage.setItem('chat-session-id', nextId);
    return nextId;
  });

  // 1. Manage message log history
  const [messages, setMessages] = useState([{id: 0, text: "Hello! How can I assist you today?", sender: "bot", time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}]);
  
  // 2. Track user text input
  const [inputText, setInputText] = useState("");
  
  // Ref to target the bottom element for auto-scrolling
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  // 3. Keep scroll aligned to latest message
  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  // 4. Form submission handler
  const handleSendMessage = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!inputText.trim()) return;

    const newMsg = {
      id: Date.now(),
      text: inputText,
      sender: "user",
      time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };
    

    setMessages((prev) => [...prev, newMsg]);
    setInputText(""); // Clear text bar

  

    // use fastapi to return bot response
    fetch("http://localhost:8000/bot/response", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ user_message: inputText, session_id: sessionId, employee_id: employeeId })
    })
    .then(response => response.json())
    .then(data => {
      const botResponse = {
        id: Date.now() + 1,
        text: `${data.response}`,
        sender: "bot",
        time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      };
      setMessages((prev) => [...prev, botResponse]);
      console.log("Bot response received:", data.response);

    });
  };

  return (
    <div className="app-container">
      <div className="chat-container">
      {/* Header element */}
      <header className="chat-header">
      <div className="chat-header">
        <h3>PTO Agent</h3>
      </div>
      </header>

      {/* Message History Feed */}
      <div className="messages-list">
        {messages.map((msg) => (
          <div key={msg.id} className={`message-row ${msg.sender === 'user' ? 'own' : 'incoming'}`}>
            <div className="message-bubble">
              <p className="message-text"><ReactMarkdown>{msg.text}</ReactMarkdown></p>
              <span className="message-time">{msg.time}</span>
            </div>
          </div>
        ))}
        {/* Invisible anchor target for scrolling */}
        <div ref={messagesEndRef} />
      </div>

      {/* Input panel element */}
      <footer className="chat-footer">
      <form onSubmit={handleSendMessage} className="input-panel">
        <input
          type="text"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          placeholder="Type your message..."
        />
        <button type="submit">Send</button>
      </form>
      </footer>
    </div>
    </div>
  )
}

export default Chatbot
