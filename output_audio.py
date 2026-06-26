import asyncio
import edge_tts
import os
from processing import run_gemini_agent


async def main():
    result = run_gemini_agent(
        "say something seductive and flirty"
    )
    text = result["response_to_user"]
    print("Gemini:", text)
    communicate = edge_tts.Communicate(
        text,
        voice="en-IN-NeerjaNeural"
    )
    await communicate.save("output.mp3")

    print("Saved output.mp3")

    os.startfile("output.mp3")

    
asyncio.run(main())
   