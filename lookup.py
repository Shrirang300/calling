import json
import os

def look_order(order_id):
    if not os.path.exists("Order.json"):
        print("Database Error: Order.json not found.")
        return None
        
    try:
        with open("Order.json", "r") as f:
            data = json.load(f)
            
        # Standardize the incoming ID
        target_id = str(order_id).strip().lower()
        
        for order in data.get("orders", []):
            # Standardize the database ID
            current_id = str(order.get("order_details", {}).get("order_number", "")).strip().lower()
            if current_id == target_id:
                return order
                
    except json.JSONDecodeError:
        print("Database Error: Order.json is malformed.")
        
    return None