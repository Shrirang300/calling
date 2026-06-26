from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from lookup import look_order
from processing import AgentSession
from contextlib import asynccontextmanager
import edge_tts
import asyncio
import os
import uuid
import glob

AGENT_KEY = "secure_agent_key_123"
AUDIO_DIR = os.path.abspath("static_audio")
os.makedirs(AUDIO_DIR, exist_ok=True)

# Clean old audio files on startup
for f in glob.glob(os.path.join(AUDIO_DIR, "*.mp3")):
    try:
        os.remove(f)
    except OSError:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("🚀 Starting FastAPI Server...")
    yield
    print("🛑 Shutting down...")

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,  # can't combine "*" origins with credentials per browser spec
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static_audio", StaticFiles(directory=AUDIO_DIR), name="static_audio")


# ---------------------------------------------------------------------------
# Shared state
# ---------------------------------------------------------------------------

class ConnectionManager:
    """Tracks dashboard (human agent) connections, separate from the customer."""
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        dead = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                dead.append(connection)
        for d in dead:
            self.disconnect(d)

dashboard_manager = ConnectionManager()

# Single active customer session (mirrors the original one-customer-at-a-time design)
current_customer_ws: WebSocket | None = None
live_agent_mode = False
agent_session: AgentSession | None = None


async def generate_audio_url(text: str, voice: str = "en-IN-NeerjaNeural") -> str:
    """Generates TTS audio, saves it to disk, returns a URL the browser can play."""
    filename = f"{uuid.uuid4().hex[:8]}.mp3"
    path = os.path.join(AUDIO_DIR, filename)
    communicate = edge_tts.Communicate(text, voice=voice)
    await communicate.save(path)

    async def cleanup():
        await asyncio.sleep(60)
        try:
            os.remove(path)
        except OSError:
            pass
    asyncio.create_task(cleanup())

    return f"/static_audio/{filename}"


# ---------------------------------------------------------------------------
# HTML pages
# ---------------------------------------------------------------------------

customer_chat_page = """
<!DOCTYPE html>
<html>
    <head>
        <title>Support Chat</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #f4f7f6; display: flex; justify-content: center; padding: 20px; }
            .chat-container { width: 100%; max-width: 600px; background: white; border-radius: 10px; box-shadow: 0 4px 10px rgba(0,0,0,0.1); overflow: hidden; display: flex; flex-direction: column; height: 80vh; }
            .header { background: #2c3e50; color: white; padding: 15px; text-align: center; font-size: 1.2em; font-weight: bold; }
            .messages { flex: 1; padding: 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; background: #fafafa; }
            .msg { max-width: 80%; padding: 10px 15px; border-radius: 20px; font-size: 0.95em; line-height: 1.4; }
            .msg-Customer { background: #4caf50; align-self: flex-end; color: white; border-bottom-right-radius: 2px; }
            .msg-Sunaina { background: #fff3e0; align-self: flex-start; color: #e65100; border-bottom-left-radius: 2px; }
            .msg-Agent { background: #e3f2fd; align-self: flex-start; color: #0d47a1; border-bottom-left-radius: 2px; font-style: italic; }
            .input-area { display: flex; padding: 15px; background: white; border-top: 1px solid #eee; gap: 10px; }
            input[type="text"] { flex: 1; padding: 12px; border: 1px solid #ccc; border-radius: 20px; outline: none; font-size: 1em; }
            button { background: #2196f3; color: white; border: none; padding: 10px 20px; border-radius: 20px; cursor: pointer; font-weight: bold; }
            button:hover { background: #1976d2; }
            .mic-btn { background: #ff9800; }
            .mic-btn:hover { background: #e68a00; }
            .system-alert { text-align: center; color: red; font-weight: bold; font-size: 0.85em; margin: 10px 0; }
        </style>
    </head>
    <body>
        <div class="chat-container">
            <div class="header">💬 Customer Support</div>
            <div class="messages" id="messages">
                <div class="system-alert">Connecting...</div>
            </div>
            <div class="input-area">
                <input type="text" id="messageText" autocomplete="off" placeholder="Type a message..." onkeypress="handleKeyPress(event)"/>
                <button onclick="sendMessage()">Send</button>
                <button class="mic-btn" id="micBtn" onclick="startDictation()">🎤 Speak</button>
            </div>
        </div>
        <audio id="player" style="display:none"></audio>

        <script>
            const ws = new WebSocket(`ws://${window.location.host}/ws/customer`);
            const messagesDiv = document.getElementById("messages");
            const player = document.getElementById("player");

            ws.onopen = function() {
                messagesDiv.innerHTML = "";
            };

            const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (SpeechRecognition) {
                const recognition = new SpeechRecognition();
                recognition.continuous = false;
                recognition.interimResults = false;

                recognition.onresult = function(event) {
                    const text = event.results[0][0].transcript;
                    sendText(text);
                    document.getElementById('micBtn').innerText = "🎤 Speak";
                    document.getElementById('micBtn').style.backgroundColor = "#ff9800";
                };
                recognition.onerror = function(event) {
                    document.getElementById('micBtn').innerText = "🎤 Speak";
                    document.getElementById('micBtn').style.backgroundColor = "#ff9800";
                };
                window.startDictation = function() {
                    recognition.start();
                    document.getElementById('micBtn').innerText = "🎙️ Listening...";
                    document.getElementById('micBtn').style.backgroundColor = "red";
                };
            } else {
                document.getElementById('micBtn').style.display = 'none';
            }

            ws.onmessage = function(event) {
                const msg = JSON.parse(event.data);
                if (msg.type === "chat") {
                    appendMessage(msg.data.sender, msg.data.text);
                    if (msg.data.audio_url) {
                        player.src = msg.data.audio_url;
                        player.play().catch(() => {});
                    }
                } else if (msg.type === "escalation") {
                    const alertDiv = document.createElement("div");
                    alertDiv.className = "system-alert";
                    alertDiv.innerText = "🚨 Connecting you with a human agent...";
                    messagesDiv.appendChild(alertDiv);
                    scrollToBottom();
                }
            };

            ws.onclose = function() {
                const alertDiv = document.createElement("div");
                alertDiv.className = "system-alert";
                alertDiv.innerText = "Disconnected.";
                messagesDiv.appendChild(alertDiv);
            };

            function appendMessage(sender, text) {
                const messageDiv = document.createElement("div");
                messageDiv.className = `msg msg-${sender}`;
                messageDiv.innerHTML = `<strong>${sender}:</strong> ${text}`;
                messagesDiv.appendChild(messageDiv);
                scrollToBottom();
            }

            function sendText(text) {
                if (text.trim() !== "") {
                    ws.send(text);
                }
            }

            function sendMessage() {
                const input = document.getElementById("messageText");
                sendText(input.value);
                input.value = "";
            }

            function handleKeyPress(event) {
                if (event.key === "Enter") {
                    sendMessage();
                }
            }

            function scrollToBottom() {
                messagesDiv.scrollTop = messagesDiv.scrollHeight;
            }
        </script>
    </body>
</html>
"""

html_chat_page = """
<!DOCTYPE html>
<html>
    <head>
        <title>Live Agent Chat</title>
        <style>
            body { font-family: Arial, sans-serif; background-color: #f4f7f6; display: flex; justify-content: center; padding: 20px; }
            .chat-container { width: 100%; max-width: 600px; background: white; border-radius: 10px; box-shadow: 0 4px 10px rgba(0,0,0,0.1); overflow: hidden; display: flex; flex-direction: column; height: 80vh; }
            .header { background: #2c3e50; color: white; padding: 15px; text-align: center; font-size: 1.2em; font-weight: bold; }
            .messages { flex: 1; padding: 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; background: #fafafa; }
            .msg { max-width: 80%; padding: 10px 15px; border-radius: 20px; font-size: 0.95em; line-height: 1.4; }
            .msg-Customer { background: #e3f2fd; align-self: flex-start; color: #0d47a1; border-bottom-left-radius: 2px; }
            .msg-Sunaina { background: #fff3e0; align-self: flex-start; color: #e65100; border-bottom-left-radius: 2px; font-style: italic; }
            .msg-Agent { background: #4caf50; align-self: flex-end; color: white; border-bottom-right-radius: 2px; }
            .input-area { display: flex; padding: 15px; background: white; border-top: 1px solid #eee; gap: 10px; }
            input[type="text"] { flex: 1; padding: 12px; border: 1px solid #ccc; border-radius: 20px; outline: none; font-size: 1em; }
            button { background: #2196f3; color: white; border: none; padding: 10px 20px; border-radius: 20px; cursor: pointer; font-weight: bold; }
            button:hover { background: #1976d2; }
            .system-alert { text-align: center; color: red; font-weight: bold; font-size: 0.85em; margin: 10px 0; }
        </style>
    </head>
    <body>
        <div class="chat-container">
            <div class="header">👩‍💻 Live Agent Support Desk</div>
            <div class="messages" id="messages">
                <div class="system-alert">Waiting for customer connection...</div>
            </div>
            <div class="input-area">
                <input type="text" id="messageText" autocomplete="off" placeholder="Type a message or /close..." onkeypress="handleKeyPress(event)"/>
                <button onclick="sendMessage()">Send</button>
            </div>
        </div>

        <script>
            const ws = new WebSocket(`ws://${window.location.host}/ws/agent`, ["AGENT_KEY_PLACEHOLDER"]);
            const messagesDiv = document.getElementById("messages");

            ws.onmessage = function(event) {
                const msg = JSON.parse(event.data);
                if (msg.type === "chat") {
                    appendMessage(msg.data.sender, msg.data.text);
                } else if (msg.type === "escalation") {
                    const alertDiv = document.createElement("div");
                    alertDiv.className = "system-alert";
                    alertDiv.innerText = `🚨 ESCALATION (Score ${msg.data.anger_score}): ${msg.data.summary}`;
                    messagesDiv.appendChild(alertDiv);
                    scrollToBottom();
                }
            };

            function appendMessage(sender, text) {
                const messageDiv = document.createElement("div");
                messageDiv.className = `msg msg-${sender}`;
                messageDiv.innerHTML = `<strong>${sender}:</strong> ${text}`;
                messagesDiv.appendChild(messageDiv);
                scrollToBottom();
            }

            function sendMessage() {
                const input = document.getElementById("messageText");
                if (input.value.trim() !== "") {
                    ws.send(input.value);
                    input.value = "";
                }
            }

            function handleKeyPress(event) {
                if (event.key === "Enter") {
                    sendMessage();
                }
            }

            function scrollToBottom() {
                messagesDiv.scrollTop = messagesDiv.scrollHeight;
            }
        </script>
    </body>
</html>
""".replace("AGENT_KEY_PLACEHOLDER", AGENT_KEY)


@app.get("/", response_class=HTMLResponse)
async def get_customer_page():
    return customer_chat_page


@app.get("/chat", response_class=HTMLResponse)
async def get_chat_page():
    return html_chat_page


# ---------------------------------------------------------------------------
# Customer websocket — this is where the AI conversation now actually runs
# ---------------------------------------------------------------------------

@app.websocket("/ws/customer")
async def customer_websocket(websocket: WebSocket):
    global current_customer_ws, live_agent_mode, agent_session

    await websocket.accept()
    current_customer_ws = websocket
    live_agent_mode = False
    agent_session = AgentSession()

    try:
        while True:
            user_message = await websocket.receive_text()
            if not user_message.strip():
                continue

            await dashboard_manager.broadcast(
                {"type": "chat", "data": {"sender": "Customer", "text": user_message}}
            )

            if live_agent_mode:
                # Human agent is handling this customer; AI stays quiet.
                continue

            # Gemini call is blocking — run it off the event loop.
            ai_result = await asyncio.to_thread(agent_session.process_message, user_message)

            if ai_result.get("escalated"):
                escalation_text = "I understand your frustration. Let me get a human manager on the line right away. Please hold."
                audio_url = await generate_audio_url(escalation_text)

                await websocket.send_json(
                    {"type": "chat", "data": {"sender": "Sunaina", "text": escalation_text, "audio_url": audio_url}}
                )
                await dashboard_manager.broadcast(
                    {"type": "chat", "data": {"sender": "Sunaina", "text": escalation_text}}
                )
                await dashboard_manager.broadcast(
                    {
                        "type": "escalation",
                        "data": {
                            "summary": ai_result.get("summary", "Customer is upset."),
                            "anger_score": ai_result.get("anger_score", 5),
                        },
                    }
                )
                live_agent_mode = True
                continue

            reply_text = ai_result.get("response_to_user", "I am having trouble processing that.")
            audio_url = await generate_audio_url(reply_text)

            await websocket.send_json(
                {"type": "chat", "data": {"sender": "Sunaina", "text": reply_text, "audio_url": audio_url}}
            )
            await dashboard_manager.broadcast(
                {"type": "chat", "data": {"sender": "Sunaina", "text": reply_text}}
            )

    except WebSocketDisconnect:
        if current_customer_ws is websocket:
            current_customer_ws = None
            agent_session = None


# ---------------------------------------------------------------------------
# Human agent (dashboard) websocket
# ---------------------------------------------------------------------------

@app.websocket("/ws/agent")
async def agent_websocket(websocket: WebSocket):
    global live_agent_mode

    requested_protocols = websocket.headers.get("sec-websocket-protocol", "")
    if AGENT_KEY not in requested_protocols:
        await websocket.close(code=1008)
        return

    await websocket.accept(subprotocol=AGENT_KEY)
    await dashboard_manager.connect(websocket)

    try:
        while True:
            data = await websocket.receive_text()

            if data.strip() == "/close":
                live_agent_mode = False
                await dashboard_manager.broadcast(
                    {"type": "chat", "data": {"sender": "Agent", "text": "[Human agent disconnected — AI resumed]"}}
                )
                continue

            await dashboard_manager.broadcast(
                {"type": "chat", "data": {"sender": "Agent", "text": data}}
            )

            if current_customer_ws is not None:
                try:
                    await current_customer_ws.send_json(
                        {"type": "chat", "data": {"sender": "Agent", "text": data}}
                    )
                except Exception:
                    pass

    except WebSocketDisconnect:
        dashboard_manager.disconnect(websocket)


# ---------------------------------------------------------------------------
# REST endpoints (kept from the original)
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    sender: str
    text: str

@app.post("/chat_update")
async def broadcast_chat(message: ChatMessage):
    await dashboard_manager.broadcast({"type": "chat", "data": message.model_dump()})
    return {"status": "Chat updated"}

class EscalationEvent(BaseModel):
    summary: str
    anger_score: int

@app.post("/escalate")
async def trigger_escalation(event: EscalationEvent):
    await dashboard_manager.broadcast({"type": "escalation", "data": event.model_dump()})
    return {"status": "Alert sent"}

@app.get("/order/{order_id}")
def get_order_endpoint(order_id: str):
    order = look_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order