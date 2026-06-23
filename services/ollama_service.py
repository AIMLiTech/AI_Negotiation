import requests
import json
import logging
import re

OLLAMA_URL = "http://localhost:11434/api/generate"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def get_best_model() -> str:
    """Helper to detect installed models in Ollama and select the best one."""
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=1)
        if response.status_code == 200:
            models_data = response.json().get("models", [])
            installed_names = [m.get("name") for m in models_data]
            logger.info(f"Ollama installed models: {installed_names}")
            
            # Prioritize models (especially the user-requested llama3)
            for preferred in ["llama3:latest", "llama3", "llama3.2:latest", "llama3.2", "llama3.1:latest", "llama3.1"]:
                if preferred in installed_names:
                    logger.info(f"Using auto-detected model: {preferred}")
                    return preferred
            # If anything else is installed, return it
            if installed_names:
                return installed_names[0]
    except Exception as e:
        logger.warning(f"Failed to auto-detect Ollama models: {e}")
    return "llama3.2"  # Fallback to llama3.2 since we saw it's installed

def generate_ai_response(prompt: str) -> str:
    """Helper function to call Ollama local API."""
    model = get_best_model()
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=2)
        response.raise_for_status()
        data = response.json()
        return data.get("response", "").strip()
    except Exception as e:
        logger.error(f"Error calling Ollama API: {e}")
        return "AI Assistant is currently unavailable."

def analyze_negotiation(
    location: str,
    city: str,
    pincode: str,
    sqft: float,
    bedrooms: str,
    property_type: str,
    listed_price: float,
    buyer_offer: float,
    seller_counter: float = None,
    history: str = "",
    nearby_market_prices: str = "",
    amenities: str = ""
) -> dict:
    """Generates smart pricing suggestions and negotiation analysis in JSON format."""
    
    prompt = f"""Analyze this property negotiation.

Location:
{location or 'OMR, Chennai'}, {city or 'Chennai'} (Pincode: {pincode or '600097'})

Sqft:
{sqft or 1200}

Bedrooms:
{bedrooms or '2 BHK'}

Property Type:
{property_type or 'Apartment'}

Listed Price:
₹{int(listed_price // 100000) if listed_price else 80} Lakhs (₹{listed_price})

Buyer Offer:
₹{int(buyer_offer // 100000) if buyer_offer else 0} Lakhs (₹{buyer_offer})
"""
    if seller_counter:
        prompt += f"\nSeller Counter Offer:\n₹{int(seller_counter // 100000)} Lakhs (₹{seller_counter})\n"

    prompt += f"\nNearby Market Price:\n{nearby_market_prices or '₹74–78 Lakhs'}\n"
    prompt += f"\nAmenities:\n{amenities or 'Metro, School, IT Park'}\n"
    
    if history:
        prompt += f"\nNegotiation Message History:\n{history}\n"

    prompt += """
Return ONLY JSON. Do not include any explanation or intro text before/after the JSON.
Your JSON must strictly match this format:
{
  "location": "searched property location (e.g. OMR, Chennai)",
  "predicted_price": "market-based fair price predicted using sqft, bedrooms, location, amenities, demand (e.g. ₹74–78 Lakhs)",
  "market_trend": "High Demand or Medium Demand or Low Demand",
  "recommended_offer": "Suggest best negotiation amount for buyer (e.g. ₹75 Lakhs)",
  "seller_interest": "Predict seller interest level based on seller messages (High, Medium, Low, or Likely Negotiable)",
  "deal_probability": "Deal success probability in % based on buyer offer gap and messages (e.g. 82%)",
  "ai_advice": "Short smart advice for negotiation strategy under 2 sentences."
}
"""

    raw_response = generate_ai_response(prompt)
    return parse_ai_json_response(raw_response, location, listed_price, buyer_offer)

def parse_ai_json_response(response_text: str, location: str, listed_price: float, buyer_offer: float) -> dict:
    """Parses JSON from Ollama output, handling errors and markdown wrapping."""
    cleaned = response_text.strip()
    
    # Try finding JSON block
    if "```" in cleaned:
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
        if match:
            cleaned = match.group(1).strip()
            
    # Try finding the first '{' and last '}'
    if not (cleaned.startswith('{') and cleaned.endswith('}')):
        first_brace = cleaned.find('{')
        last_brace = cleaned.rfind('}')
        if first_brace != -1 and last_brace != -1:
            cleaned = cleaned[first_brace:last_brace+1]
            
    try:
        parsed = json.loads(cleaned)
        # Ensure all required keys are present
        required_keys = ["location", "predicted_price", "market_trend", "recommended_offer", "seller_interest", "deal_probability", "ai_advice"]
        for key in required_keys:
            if key not in parsed:
                parsed[key] = get_fallback_value(key, location, listed_price, buyer_offer)
        return parsed
    except Exception as e:
        logger.error(f"Failed to parse Ollama JSON response: {e}. Raw response: {response_text}")
        
        # Calculate dynamic fallback prices in Lakhs
        listed_lakhs = int(listed_price // 100000) if listed_price else 80
        buyer_lakhs = int(buyer_offer // 100000) if buyer_offer else 70
        
        predicted_min = int(listed_lakhs * 0.92)
        predicted_max = int(listed_lakhs * 0.97)
        recommended = int(listed_lakhs * 0.94)
        
        # If buyer offer is too low, recommend better range
        if buyer_lakhs < predicted_min:
            advice = f"Buyer offer is below market fair value. Recommend countering in the ₹{predicted_min}–{predicted_max} Lakhs range."
            rec_offer = f"₹{predicted_min} Lakhs"
        else:
            advice = "Buyer offer is close to fair value. Keep negotiating to close the deal."
            rec_offer = f"₹{buyer_lakhs} Lakhs"
            
        success_prob = 100 - abs(buyer_lakhs - recommended) * 5
        success_prob = min(95, max(25, success_prob))
        
        return {
            "location": location or "OMR, Chennai",
            "predicted_price": f"₹{predicted_min}–{predicted_max} Lakhs",
            "market_trend": "High Demand",
            "recommended_offer": rec_offer,
            "seller_interest": "Likely Negotiable",
            "deal_probability": f"{success_prob}%",
            "ai_advice": advice
        }

def get_fallback_value(key: str, location: str, listed_price: float, buyer_offer: float) -> str:
    """Generates a fallback value for a specific JSON key."""
    listed_lakhs = int(listed_price // 100000) if listed_price else 80
    buyer_lakhs = int(buyer_offer // 100000) if buyer_offer else 70
    predicted_min = int(listed_lakhs * 0.92)
    predicted_max = int(listed_lakhs * 0.97)
    
    if key == "location":
        return location or "OMR, Chennai"
    elif key == "predicted_price":
        return f"₹{predicted_min}–{predicted_max} Lakhs"
    elif key == "market_trend":
        return "High Demand"
    elif key == "recommended_offer":
        return f"₹{predicted_min} Lakhs"
    elif key == "seller_interest":
        return "Likely Negotiable"
    elif key == "deal_probability":
        return "75%"
    elif key == "ai_advice":
        return "Property price is slightly negotiable. Recommend negotiating in fair price range."
    return ""

def get_seller_sentiment(seller_message: str) -> str:
    """Analyzes the seller's interest based on their message."""
    prompt = f"""
    Analyze the following message from a real estate seller and determine their interest level in negotiating.
    Message: "{seller_message}"
    Classify their interest as one of: High, Medium, Low, or Likely Negotiable.
    Return ONLY the classification word or phrase.
    """
    return generate_ai_response(prompt)

def recommend_counter_offer(listed_price: float, buyer_offer: float) -> str:
    """Suggests a counter offer to the seller."""
    prompt = f"""
    You are an expert Real Estate AI.
    Property Listed Price: {listed_price}
    Buyer Offer: {buyer_offer}
    Suggest a strategic counter offer amount for the seller. Provide ONLY the number or a very short explanation.
    """
    return generate_ai_response(prompt)

def simulate_negotiation(
    prop_title: str,
    buyer_target: float,
    buyer_max: float,
    buyer_strategy: str,
    seller_target: float,
    seller_min: float,
    seller_strategy: str
) -> tuple:
    rounds = []
    
    # helper for lakhs formatting
    def to_lakhs(val):
        return round(val / 100000.0, 2)
        
    # Helper to call LLM for rephrasing, with local fallback
    def rephrase(role, msg_type, text, price=None):
        prompt = f"Rewrite this short real estate message from the {role} to sound natural and professional. Message type: {msg_type}. Keep the details. Message: '{text}'"
        if price:
            prompt += f" Make sure it mentions the price of ₹{price} Lakhs."
        phrased = generate_ai_response(prompt)
        if phrased and phrased != "AI Assistant is currently unavailable.":
            # Remove quotes
            phrased = phrased.replace('\"', '').replace('\'', '').strip()
            return phrased
        return text

    # Round 1: Buyer initial bid
    b_bid_1 = buyer_target
    if buyer_strategy == "Aggressive":
        b_bid_1 = buyer_target * 0.95
    elif buyer_strategy == "Cooperative":
        b_bid_1 = buyer_target * 1.02
    b_bid_1 = min(b_bid_1, buyer_max)
    
    msg_1_text = f"Hi! I'm interested in the property: '{prop_title}'. I would like to make an initial bid of ₹{to_lakhs(b_bid_1)} Lakhs."
    phrased_1 = rephrase("buyer", "counter", msg_1_text, to_lakhs(b_bid_1))
    rounds.append({
        "sender_role": "buyer",
        "message": phrased_1,
        "offer_price": b_bid_1,
        "message_type": "counter"
    })
    
    # Round 2: Seller response
    if b_bid_1 >= seller_min:
        # Seller accepts immediately if buyer bid meets or exceeds seller expectation
        final_price = b_bid_1
        msg_2_text = f"That is a reasonable offer. I am happy to agree to ₹{to_lakhs(final_price)} Lakhs. Let's proceed with the deal!"
        phrased_2 = rephrase("seller", "accept", msg_2_text, to_lakhs(final_price))
        rounds.append({
            "sender_role": "seller",
            "message": phrased_2,
            "offer_price": final_price,
            "message_type": "accept"
        })
        return rounds, final_price, "Agreed"

    # Counter offer from seller
    s_counter_1 = seller_target
    discount_factor = 0.2 if seller_strategy == "Aggressive" else 0.5 if seller_strategy == "Moderate" else 0.8
    s_counter_1 = seller_target - (seller_target - seller_min) * discount_factor
    
    msg_2_text = f"Thank you for the offer. However, ₹{to_lakhs(b_bid_1)} Lakhs is below my expectation. I can offer a discount and sell it for ₹{to_lakhs(s_counter_1)} Lakhs."
    phrased_2 = rephrase("seller", "counter", msg_2_text, to_lakhs(s_counter_1))
    rounds.append({
        "sender_role": "seller",
        "message": phrased_2,
        "offer_price": s_counter_1,
        "message_type": "counter"
    })
    
    # Round 3: Buyer response
    if s_counter_1 <= buyer_max:
        # Buyer accepts!
        final_price = s_counter_1
        msg_3_text = f"That works for me. I accept your counter offer of ₹{to_lakhs(final_price)} Lakhs. Let's close the deal."
        phrased_3 = rephrase("buyer", "accept", msg_3_text, to_lakhs(final_price))
        rounds.append({
            "sender_role": "buyer",
            "message": phrased_3,
            "offer_price": final_price,
            "message_type": "accept"
        })
        return rounds, final_price, "Agreed"
        
    # Buyer counter bid
    b_bid_2 = b_bid_1 + (buyer_max - b_bid_1) * (0.3 if buyer_strategy == "Aggressive" else 0.6 if buyer_strategy == "Moderate" else 0.9)
    msg_3_text = f"I appreciate the discount, but my budget has some constraints. Can we meet halfway at ₹{to_lakhs(b_bid_2)} Lakhs?"
    phrased_3 = rephrase("buyer", "counter", msg_3_text, to_lakhs(b_bid_2))
    rounds.append({
        "sender_role": "buyer",
        "message": phrased_3,
        "offer_price": b_bid_2,
        "message_type": "counter"
    })
    
    # Round 4: Seller response
    if b_bid_2 >= seller_min:
        final_price = b_bid_2
        msg_4_text = f"I can agree to ₹{to_lakhs(final_price)} Lakhs. Let's close the deal and proceed with drafting the sale agreement."
        phrased_4 = rephrase("seller", "accept", msg_4_text, to_lakhs(final_price))
        rounds.append({
            "sender_role": "seller",
            "message": phrased_4,
            "offer_price": final_price,
            "message_type": "accept"
        })
        return rounds, final_price, "Agreed"
        
    s_counter_2 = s_counter_1 - (s_counter_1 - seller_min) * (0.4 if seller_strategy == "Aggressive" else 0.7 if seller_strategy == "Moderate" else 0.95)
    msg_4_text = f"That is still a bit low. I can offer you a final discount and agree to ₹{to_lakhs(s_counter_2)} Lakhs if we sign this week."
    phrased_4 = rephrase("seller", "counter", msg_4_text, to_lakhs(s_counter_2))
    rounds.append({
        "sender_role": "seller",
        "message": phrased_4,
        "offer_price": s_counter_2,
        "message_type": "counter"
    })
    
    # Round 5: Buyer final response
    if s_counter_2 <= buyer_max:
        final_price = s_counter_2
        msg_5_text = f"That sounds fair. I accept the final counter offer of ₹{to_lakhs(final_price)} Lakhs."
        phrased_5 = rephrase("buyer", "accept", msg_5_text, to_lakhs(final_price))
        rounds.append({
            "sender_role": "buyer",
            "message": phrased_5,
            "offer_price": final_price,
            "message_type": "accept"
        })
        return rounds, final_price, "Agreed"
        
    # Buyer makes a final offer at their absolute maximum
    b_bid_3 = buyer_max
    msg_5_text = f"Unfortunately, ₹{to_lakhs(s_counter_2)} Lakhs is beyond my budget. The absolute maximum I can offer is ₹{to_lakhs(b_bid_3)} Lakhs. If you can agree to this, we have a deal."
    phrased_5 = rephrase("buyer", "counter", msg_5_text, to_lakhs(b_bid_3))
    rounds.append({
        "sender_role": "buyer",
        "message": phrased_5,
        "offer_price": b_bid_3,
        "message_type": "counter"
    })
    
    # Round 6: Seller final acceptance or deadlock
    if b_bid_3 >= seller_min:
        final_price = b_bid_3
        msg_6_text = f"Alright, since we are very close, I accept your offer of ₹{to_lakhs(final_price)} Lakhs to close this deal."
        phrased_6 = rephrase("seller", "accept", msg_6_text, to_lakhs(final_price))
        rounds.append({
            "sender_role": "seller",
            "message": phrased_6,
            "offer_price": final_price,
            "message_type": "accept"
        })
        return rounds, final_price, "Agreed"
    else:
        msg_6_text = f"Unfortunately, I cannot sell the property below ₹{to_lakhs(seller_min)} Lakhs. I will have to pass on this offer. Good luck with your search."
        phrased_6 = rephrase("seller", "reject", msg_6_text)
        rounds.append({
            "sender_role": "seller",
            "message": phrased_6,
            "message_type": "reject"
        })
        return rounds, None, "Rejected"
