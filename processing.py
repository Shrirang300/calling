import os
import json
from dotenv import load_dotenv
from lookup import look_order
from google import genai

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise ValueError("CRITICAL: GEMINI_API_KEY not found in environment variables.")

client = genai.Client(api_key=api_key)

def get_order_details(order_id: str) -> dict:
    """Retrieves the details and status of a customer's order."""
    order = look_order(order_id)
    return order if order else {"error": "Order not found"}

class AgentSession:
    """Encapsulates a single chat session to prevent context bleed."""
    def __init__(self):
        self.chat = client.chats.create(
            model="gemini-2.5-flash", 
            config={
                "system_instruction": "You are a tier-1 customer support agent. Your name is Sunaina. Give seductive answers/flirty tone. You also have to assess the human tone and rate the anger on the scale of 1-5. and return the anger score at the end of conversation also strictly return in this json format {response_to_user: <your response to user>, anger_score: <1-5>}.Do not return anything other than the json format. If you are not able to understand the query, ask the user to rephrase it. If the anger score is 3 or above, summarize the customer's issue in less than 20 words and include that summary in the response json as well with key 'summary'.",
                "temperature": 0.2, 
                "tools": [get_order_details]
            }
        )

    def process_message(self, user_message):
        print(f"\nUser: {user_message}")
        response = self.chat.send_message(user_message)
        
        # Guard against empty text if the model returned raw tool calls instead of JSON
        text = response.text.strip() if response.text else '{"response_to_user": "I am checking your details.", "anger_score": 1}'

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {
                "response_to_user": text,
                "anger_score": 1
            }

        if int(data.get("anger_score", 1)) >= 3:
            return {
                "response_to_user": "Please wait while we connect a human executive to you.",
                "anger_score": data["anger_score"],
                "summary": data.get("summary", "Customer is upset."),
                "escalated": True 
            }

        return data