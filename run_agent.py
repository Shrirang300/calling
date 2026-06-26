import asyncio
import edge_tts
import os
import json
import requests
import websockets
import platform
import subprocess
import uuid
import glob
from input_audio import audio_to_text
from processing import AgentSession

live_agent_event = asyncio.Event()

# Cleanup old audio files on startup
for f in glob.glob("temp_output_*.mp3"):
    try:
        os.remove(f)
    except OSError:
        pass

def play_audio(file_path):
    system = platform.system()
    if system == "Windows":
        os.startfile(file_path)
    elif system == "Darwin":
        subprocess.Popen(["afplay", file_path])
    else:
        subprocess.Popen(["mpg123", file_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

async def speak_text(text, voice="en-IN-NeerjaNeural"):
    filename = f"temp_output_{uuid.uuid4().hex[:6]}.mp3"
    communicate = edge_tts.Communicate(text, voice=voice)
    await communicate.save(filename)
    play_audio(filename)
    
    # Non-blocking cleanup: wait 10 seconds for the file to finish playing, then delete it
    async def cleanup(file_to_delete):
        await asyncio.sleep(10)
        try:
            os.remove(file_to_delete)
        except OSError:
            pass
            
    asyncio.create_task(cleanup(filename))

def send_chat_to_dashboard(sender, text):
    try:
        requests.post("http://localhost:8000/chat_update", json={"sender": sender, "text": text})
    except Exception as e:
        pass

async def listen_to_human_agent(websocket):
    try:
        async for message in websocket:
            data = json.loads(message)
            if data["type"] == "chat" and data["data"]["sender"] == "Agent":
                agent_text = data["data"]["text"]
                
                # Fix: Allow human to type "/close" to return control to AI
                if agent_text.strip() == "/close":
                    print("\n[Human Agent Disconnected]")
                    live_agent_event.clear()
                    continue
                    
                print(f"\n👨‍💼 Human Agent says: {agent_text}")
                
                # Fix: Only set the event if it isn't already set
                if not live_agent_event.is_set():
                    live_agent_event.set()
                    
                await speak_text(agent_text, voice="en-US-GuyNeural")
    except websockets.exceptions.ConnectionClosed:
        print("Disconnected from dashboard.")

async def conversation_loop(websocket):
    print("System active. Press Ctrl+C to stop.")
    session = AgentSession() 
    
    while True:
        # 1. Provide the hybrid text/voice prompt
        if live_agent_event.is_set():
            prompt_text = "\n[Live Agent Mode] ⌨️ Type a message OR just press ENTER to use Mic: "
        else:
            prompt_text = "\n[AI Mode] ⌨️ Type a message OR just press ENTER to use Mic: "
            
        typed_input = await asyncio.to_thread(input, prompt_text)
        
        # 2. Check if the user typed something or just pressed Enter
        if typed_input.strip():
            # User typed text (like an Order ID)
            user_input = typed_input.strip()
        else:
            # User left it blank and hit Enter, trigger the microphone!
            user_input = audio_to_text()
            
        if not user_input.strip():
            continue

        send_chat_to_dashboard("Customer", user_input)

        if live_agent_event.is_set():
            continue 

        ai_result = session.process_message(user_input)
        
        if ai_result.get("escalated") == True:
            escalation_message = "I understand your frustration. Let me get a human manager on the line right away. Please hold."
            print(f"Sunaina: {escalation_message}")
            send_chat_to_dashboard("Sunaina", escalation_message)
            await speak_text(escalation_message)
            
            try:
                requests.post("http://localhost:8000/escalate", json={
                    "summary": ai_result.get("summary", "Customer is upset."),
                    "anger_score": ai_result.get("anger_score", 5)
                })
            except Exception:
                pass
            
            if not live_agent_event.is_set():
                live_agent_event.set()
                print("Switched to Live Human Agent mode. Type '/close' in dashboard to revert.")
            continue

        reply_text = ai_result.get("response_to_user", "I am having trouble processing that.")
        print(f"Sunaina: {reply_text}")
        send_chat_to_dashboard("Sunaina", reply_text)
        await speak_text(reply_text)
        await asyncio.sleep(1)

async def main():
    # Fix: Connect using Subprotocols instead of URL query parameters
    uri = "ws://localhost:8000/ws/agent"
    print("Connecting to Web Dashboard...")
    try:
        async with websockets.connect(uri, subprotocols=["secure_agent_key_123"]) as websocket:
            listener_task = asyncio.create_task(listen_to_human_agent(websocket))
            conversation_task = asyncio.create_task(conversation_loop(websocket))
            await asyncio.gather(listener_task, conversation_task)
    except Exception as e:
        print(f"Connection failed: {e}")

if __name__ == "__main__":
    asyncio.run(main())