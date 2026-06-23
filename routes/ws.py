from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from sqlalchemy.orm import Session
import models
from database import get_db
from websocket.manager import manager
from services import ollama_service
import json
import re
from typing import Optional

def extract_price_from_text(text: str) -> Optional[float]:
    # We must require either a currency symbol '₹' or a unit like 'Lakhs' / 'Cr'
    match1 = re.search(r'₹\s*([\d,.]+)\s*(Cr|Lakhs?|L)?', text, re.IGNORECASE)
    if match1:
        try:
            val = float(match1.group(1).replace(',', ''))
            unit = match1.group(2).lower() if match1.group(2) else ""
            if 'cr' in unit:
                return val * 10000000.0
            elif 'l' in unit:
                return val * 100000.0
            else:
                if val < 15:
                    return val * 10000000.0
                else:
                    return val * 100000.0
        except ValueError:
            pass

    match2 = re.search(r'([\d,.]+)\s*(Cr|Lakhs?|L)\b', text, re.IGNORECASE)
    if match2:
        try:
            val = float(match2.group(1).replace(',', ''))
            unit = match2.group(2).lower()
            if 'cr' in unit:
                return val * 10000000.0
            else:
                return val * 100000.0
        except ValueError:
            pass
            
    return None

router = APIRouter()

@router.websocket("/ws/negotiation/{negotiation_id}/{client_role}")
async def websocket_endpoint(websocket: WebSocket, negotiation_id: int, client_role: str, db: Session = Depends(get_db)):
    await manager.connect(websocket, negotiation_id)
    
    # Send initial state
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if db_negotiation:
        # Get latest counter offer
        latest_counter = db.query(models.Message).filter(
            models.Message.negotiation_id == negotiation_id,
            models.Message.message_type == "counter"
        ).order_by(models.Message.id.desc()).first()
        
        latest_offer = latest_counter.offer_price if latest_counter else None
        last_offer_by = latest_counter.sender_role if latest_counter else None

        # Get latest AI suggestion
        latest_suggestion = db.query(models.AISuggestion).filter(
            models.AISuggestion.negotiation_id == negotiation_id
        ).order_by(models.AISuggestion.id.desc()).first()
        
        if not latest_suggestion:
            current_offer = latest_offer if latest_offer else db_negotiation.listed_price
            history = "\n".join([f"{m.sender_role}: {m.message}" for m in db_negotiation.messages[-5:]])
            ai_suggestion_dict = ollama_service.analyze_negotiation(
                location=db_negotiation.location,
                city=db_negotiation.city,
                pincode=db_negotiation.pincode,
                sqft=db_negotiation.sqft,
                bedrooms=db_negotiation.bedrooms,
                property_type=db_negotiation.property_type,
                listed_price=db_negotiation.listed_price,
                buyer_offer=current_offer,
                seller_counter=latest_counter.offer_price if latest_counter else None,
                history=history,
                nearby_market_prices=db_negotiation.nearby_market_prices,
                amenities=db_negotiation.amenities
            )
            ai_suggestion_str = json.dumps(ai_suggestion_dict)
            # Save it
            db_ai_suggestion = models.AISuggestion(
                negotiation_id=negotiation_id,
                ai_suggestion=ai_suggestion_str
            )
            db.add(db_ai_suggestion)
            db.commit()
            db.refresh(db_ai_suggestion)
            ai_suggestion_data = ai_suggestion_dict
        else:
            try:
                ai_suggestion_data = json.loads(latest_suggestion.ai_suggestion)
            except Exception:
                ai_suggestion_data = {
                    "location": db_negotiation.location,
                    "predicted_price": "₹74–78 Lakhs",
                    "market_trend": "High Demand",
                    "recommended_offer": "₹75 Lakhs",
                    "seller_interest": "Likely Negotiable",
                    "deal_probability": "75%",
                    "ai_advice": latest_suggestion.ai_suggestion
                }

        messages_list = [
            {
                "id": m.id,
                "sender_role": m.sender_role,
                "message": m.message,
                "timestamp": m.timestamp.isoformat(),
                "offer_price": m.offer_price
            }
            for m in db_negotiation.messages
        ]

        await manager.send_personal_message({
            "type": "init_state",
            "data": {
                "messages": messages_list,
                "listed_price": db_negotiation.listed_price,
                "property": {
                    "location": db_negotiation.location,
                    "city": db_negotiation.city,
                    "pincode": db_negotiation.pincode,
                    "sqft": db_negotiation.sqft,
                    "bedrooms": db_negotiation.bedrooms,
                    "property_type": db_negotiation.property_type,
                    "nearby_market_prices": db_negotiation.nearby_market_prices,
                    "amenities": db_negotiation.amenities
                },
                "offer_state": {
                    "status": db_negotiation.status,
                    "latest_offer": latest_offer,
                    "last_offer_by": last_offer_by
                },
                "ai_suggestion": ai_suggestion_data,
                "seller_sentiment": db_negotiation.seller_sentiment,
                "deal_closed": db_negotiation.deal_closed,
                "agreed_price": db_negotiation.agreed_price
            }
        }, websocket)

    try:
        while True:
            data = await websocket.receive_text()
            message_data = json.loads(data)
            
            message_type = message_data.get("message_type", "text")
            offer_price = message_data.get("offer_price")
            
            # Save message to DB
            db_message = models.Message(
                negotiation_id=negotiation_id,
                sender_id=client_role,
                sender_role=client_role,
                message=message_data.get("message", ""),
                message_type=message_type,
                offer_price=offer_price
            )
            db.add(db_message)
            
            if message_type == "counter" or message_type == "offer":
                db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
                if db_negotiation:
                    db_negotiation.status = "Countered"
                    
            db.commit()
            db.refresh(db_message)

            # Broadcast message
            await manager.broadcast({
                "type": "chat_message",
                "data": {
                    "id": db_message.id,
                    "sender_role": client_role,
                    "message": db_message.message,
                    "timestamp": db_message.timestamp.isoformat(),
                    "offer_price": db_message.offer_price
                }
            }, negotiation_id)
            
            if offer_price:
                await manager.broadcast({
                    "type": "offer_update",
                    "data": {
                        "status": "Countered",
                        "latest_offer": offer_price,
                        "action": "counter",
                        "last_offer_by": client_role
                    }
                }, negotiation_id)

            # Check seller sentiment if it's the seller
            if client_role == "seller":
                sentiment = ollama_service.get_seller_sentiment(db_message.message)
                # Save sentiment to DB
                db_negotiation_sentiment = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
                if db_negotiation_sentiment:
                    db_negotiation_sentiment.seller_sentiment = sentiment
                    db.commit()

                await manager.broadcast({
                    "type": "seller_sentiment",
                    "data": sentiment
                }, negotiation_id)

                # Trigger background task to simulate a buyer response if no other real clients are connected
                if len(manager.active_connections.get(negotiation_id, [])) < 2:
                    import asyncio
                    async def simulate_buyer_response(neg_id: int, seller_msg_text: str):
                        await asyncio.sleep(2.0)
                        
                        from database import SessionLocal
                        import re
                        db_session = SessionLocal()
                        try:
                            db_neg = db_session.query(models.Negotiation).filter(models.Negotiation.id == neg_id).first()
                            if not db_neg:
                                return
                            
                            buyer_name = db_neg.buyer_id
                            buyer_max = db_neg.buyer_max_budget or (db_neg.listed_price * 1.05)
                            buyer_max_lakhs = round(buyer_max / 100000.0, 2)
                            
                            # Parse a price from the seller's counter-offer
                            seller_price_lakhs = None
                            match = re.search(r'₹?\s*([\d,.]+)\s*(Cr|Lakhs?|L)?', seller_msg_text, re.IGNORECASE)
                            if match:
                                val = float(match.group(1).replace(',', ''))
                                unit = match.group(2).lower() if match.group(2) else ""
                                if 'cr' in unit:
                                    seller_price_lakhs = val * 100.0
                                else:
                                    seller_price_lakhs = val
                            else:
                                # Fallback to general numbers if no currency symbol/unit
                                match_num = re.search(r'([\d,.]+)', seller_msg_text)
                                if match_num:
                                    try:
                                        seller_price_lakhs = float(match_num.group(1).replace(',', ''))
                                    except:
                                        pass
                            
                            # Generate simulated reply
                            buyer_msg_text = ""
                            msg_lower = seller_msg_text.lower()
                            is_close = "agree" in msg_lower or "deal" in msg_lower or "accept" in msg_lower
                            
                            # Check if the seller rejected the max offer and entered a counter price
                            if seller_price_lakhs is not None:
                                seller_price_val = seller_price_lakhs * 100000.0
                                if seller_price_val <= buyer_max:
                                    # Buyer bot accepts the counter offer!
                                    buyer_msg_text = f"That works for me! I accept your counter-offer of ₹{seller_price_lakhs:.2f} Lakhs. Let's finalize the deal."
                                    
                                    db_buyer_msg = models.Message(
                                        negotiation_id=neg_id,
                                        sender_id=buyer_name,
                                        sender_role="buyer",
                                        message=buyer_msg_text,
                                        offer_price=seller_price_val,
                                        message_type="accept"
                                    )
                                    db_session.add(db_buyer_msg)
                                    
                                    db_neg.status = "Agreed"
                                    db_neg.deal_closed = True
                                    db_neg.agreed_price = seller_price_val
                                    db_session.commit()
                                    db_session.refresh(db_buyer_msg)
                                    db_session.refresh(db_neg)
                                    
                                    # Broadcast message
                                    await manager.broadcast({
                                        "type": "chat_message",
                                        "data": {
                                            "id": db_buyer_msg.id,
                                            "sender_role": "buyer",
                                            "message": db_buyer_msg.message,
                                            "timestamp": db_buyer_msg.timestamp.isoformat(),
                                            "offer_price": seller_price_val
                                        }
                                    }, neg_id)
                                    
                                    # Broadcast deal closed
                                    await manager.broadcast({
                                        "type": "deal_closed",
                                        "data": {
                                            "agreed_price": seller_price_val,
                                            "message": "Deal Closed Successfully"
                                        }
                                    }, neg_id)
                                    return
                                else:
                                    # Seller's price is higher than buyer's max budget. Counter back with buyer_max.
                                    buyer_msg_text = f"₹{seller_price_lakhs:.2f} Lakhs is beyond my maximum budget. The absolute highest I can afford is ₹{buyer_max_lakhs:.2f} Lakhs. Would you accept that?"
                                    
                                    db_buyer_msg = models.Message(
                                        negotiation_id=neg_id,
                                        sender_id=buyer_name,
                                        sender_role="buyer",
                                        message=buyer_msg_text,
                                        offer_price=buyer_max,
                                        message_type="counter"
                                    )
                                    db_session.add(db_buyer_msg)
                                    db_neg.status = "AwaitingSellerDecision"
                                    db_session.commit()
                                    db_session.refresh(db_buyer_msg)
                                    db_session.refresh(db_neg)
                                    
                                    # Broadcast message
                                    await manager.broadcast({
                                        "type": "chat_message",
                                        "data": {
                                            "id": db_buyer_msg.id,
                                            "sender_role": "buyer",
                                            "message": db_buyer_msg.message,
                                            "timestamp": db_buyer_msg.timestamp.isoformat(),
                                            "offer_price": buyer_max
                                        }
                                    }, neg_id)
                                    
                                    # Broadcast status update
                                    await manager.broadcast({
                                        "type": "status_update",
                                        "data": {
                                            "status": "AwaitingSellerDecision",
                                            "deal_closed": False
                                        }
                                    }, neg_id)
                                    return
                            
                            try:
                                system_prompt = f"You are simulating a property buyer named {buyer_name} negotiating with a seller. Respond realistically to: '{seller_msg_text}'."
                                raw_reply = ollama_service.generate_ai_response(system_prompt)
                                if raw_reply and raw_reply != "AI Assistant is currently unavailable.":
                                    buyer_msg_text = raw_reply
                            except Exception:
                                pass
                                
                            if not buyer_msg_text:
                                # Rule-based fallback simulator
                                if is_close:
                                    buyer_msg_text = "That works perfectly. I will instruct my bank to transfer the 30% advance tomorrow morning. Please share the draft sale agreement."
                                else:
                                    import random
                                    fallback_options = [
                                        f"I understand your point, but my budget has some constraints. Can we meet halfway at ₹{int(db_neg.listed_price * 0.93 // 100000)} Lakhs?",
                                        f"Is that your absolute best price? If we can agree on ₹{int(db_neg.listed_price * 0.90 // 100000)} Lakhs, I can proceed with immediate booking.",
                                        f"I would like to think about it. If you can include the parking and amenities charges in this amount, we have a deal."
                                    ]
                                    buyer_msg_text = random.choice(fallback_options)
                                    
                            # Save buyer message to DB
                            db_buyer_msg = models.Message(
                                negotiation_id=neg_id,
                                sender_id=buyer_name,
                                sender_role="buyer",
                                message=buyer_msg_text,
                                message_type="text"
                            )
                            db_session.add(db_buyer_msg)
                            db_session.commit()
                            db_session.refresh(db_buyer_msg)
                            
                            # Broadcast message
                            await manager.broadcast({
                                "type": "chat_message",
                                "data": {
                                    "id": db_buyer_msg.id,
                                    "sender_role": "buyer",
                                    "message": db_buyer_msg.message,
                                    "timestamp": db_buyer_msg.timestamp.isoformat()
                                }
                            }, neg_id)
                            
                            # Update AI suggestion after buyer reply
                            history_ai = "\n".join([f"{m.sender_role}: {m.message}" for m in db_neg.messages[-5:]])
                            ai_suggestion_dict = ollama_service.analyze_negotiation(
                                location=db_neg.location,
                                city=db_neg.city,
                                pincode=db_neg.pincode,
                                sqft=db_neg.sqft,
                                bedrooms=db_neg.bedrooms,
                                property_type=db_neg.property_type,
                                listed_price=db_neg.listed_price,
                                buyer_offer=db_neg.listed_price * 0.92,
                                seller_counter=None,
                                history=history_ai,
                                nearby_market_prices=db_neg.nearby_market_prices,
                                amenities=db_neg.amenities
                            )
                            ai_suggestion_str = json.dumps(ai_suggestion_dict)
                            db_ai_suggestion = models.AISuggestion(
                                negotiation_id=neg_id,
                                ai_suggestion=ai_suggestion_str
                            )
                            db_session.add(db_ai_suggestion)
                            db_session.commit()
                            
                            await manager.broadcast({
                                "type": "ai_suggestion",
                                "data": ai_suggestion_dict
                            }, neg_id)
                            
                        finally:
                            db_session.close()
                            
                    asyncio.create_task(simulate_buyer_response(negotiation_id, db_message.message))

            elif client_role == "buyer":
                # Trigger background task to simulate a seller response if no other real clients are connected
                if len(manager.active_connections.get(negotiation_id, [])) < 2:
                    import asyncio
                    async def simulate_seller_response(neg_id: int, buyer_msg_text: str):
                        await asyncio.sleep(2.0)
                        
                        from database import SessionLocal
                        db_session = SessionLocal()
                        try:
                            db_neg = db_session.query(models.Negotiation).filter(models.Negotiation.id == neg_id).first()
                            if not db_neg:
                                return
                            
                            ask_price_val = db_neg.listed_price
                            
                            # Generate simulated reply
                            seller_msg_text = ""
                            msg_lower = buyer_msg_text.lower()
                            is_close = "agree" in msg_lower or "deal" in msg_lower or "accept" in msg_lower
                            
                            try:
                                system_prompt = f"You are simulating a property seller negotiating with a buyer. Respond realistically to the buyer's message: '{buyer_msg_text}'."
                                raw_reply = ollama_service.generate_ai_response(system_prompt)
                                if raw_reply and raw_reply != "AI Assistant is currently unavailable.":
                                    seller_msg_text = raw_reply
                            except Exception:
                                pass
                                
                            if not seller_msg_text:
                                # Rule-based fallback simulator
                                if is_close:
                                    seller_msg_text = "That is great! I accept this proposal. Let's close the deal and proceed with drafting the sale agreement."
                                else:
                                    import random
                                    fallback_options = [
                                        f"Thank you for your response. However, my expectations are closer to ₹{int(ask_price_val * 0.97 // 100000)} Lakhs.",
                                        f"I appreciate your offer. Can we meet in the middle at ₹{int(ask_price_val * 0.95 // 100000)} Lakhs?",
                                        f"That is a bit low. I can offer you a discount and agree to ₹{int(ask_price_val * 0.96 // 100000)} Lakhs if we sign the contract this week."
                                    ]
                                    seller_msg_text = random.choice(fallback_options)
                                    
                            # Save seller message to DB
                            db_seller_msg = models.Message(
                                negotiation_id=neg_id,
                                sender_id="seller",
                                sender_role="seller",
                                message=seller_msg_text,
                                message_type="text"
                            )
                            db_session.add(db_seller_msg)
                            db_session.commit()
                            db_session.refresh(db_seller_msg)
                            
                            # Broadcast message
                            await manager.broadcast({
                                "type": "chat_message",
                                "data": {
                                    "id": db_seller_msg.id,
                                    "sender_role": "seller",
                                    "message": db_seller_msg.message,
                                    "timestamp": db_seller_msg.timestamp.isoformat()
                                }
                            }, neg_id)
                            
                            # Update AI suggestion after seller reply
                            history_ai = "\n".join([f"{m.sender_role}: {m.message}" for m in db_neg.messages[-5:]])
                            ai_suggestion_dict = ollama_service.analyze_negotiation(
                                location=db_neg.location,
                                city=db_neg.city,
                                pincode=db_neg.pincode,
                                sqft=db_neg.sqft,
                                bedrooms=db_neg.bedrooms,
                                property_type=db_neg.property_type,
                                listed_price=db_neg.listed_price,
                                buyer_offer=db_neg.listed_price * 0.92,
                                seller_counter=None,
                                history=history_ai,
                                nearby_market_prices=db_neg.nearby_market_prices,
                                amenities=db_neg.amenities
                            )
                            ai_suggestion_str = json.dumps(ai_suggestion_dict)
                            db_ai_suggestion = models.AISuggestion(
                                negotiation_id=neg_id,
                                ai_suggestion=ai_suggestion_str
                            )
                            db_session.add(db_ai_suggestion)
                            db_session.commit()
                            
                            await manager.broadcast({
                                "type": "ai_suggestion",
                                "data": ai_suggestion_dict
                            }, neg_id)
                            
                        finally:
                            db_session.close()
                            
                    asyncio.create_task(simulate_seller_response(negotiation_id, db_message.message))

            # Update AI suggestion based on the chat message and history
            db_negotiation_ai = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
            if db_negotiation_ai:
                latest_counter_ai = db.query(models.Message).filter(
                    models.Message.negotiation_id == negotiation_id,
                    models.Message.message_type == "counter"
                ).order_by(models.Message.id.desc()).first()
                
                current_offer_ai = latest_counter_ai.offer_price if latest_counter_ai else db_negotiation_ai.listed_price
                
                history_ai = "\n".join([f"{m.sender_role}: {m.message}" for m in db_negotiation_ai.messages[-5:]])
                ai_suggestion_dict = ollama_service.analyze_negotiation(
                    location=db_negotiation_ai.location,
                    city=db_negotiation_ai.city,
                    pincode=db_negotiation_ai.pincode,
                    sqft=db_negotiation_ai.sqft,
                    bedrooms=db_negotiation_ai.bedrooms,
                    property_type=db_negotiation_ai.property_type,
                    listed_price=db_negotiation_ai.listed_price,
                    buyer_offer=current_offer_ai,
                    seller_counter=latest_counter_ai.offer_price if latest_counter_ai else None,
                    history=history_ai,
                    nearby_market_prices=db_negotiation_ai.nearby_market_prices,
                    amenities=db_negotiation_ai.amenities
                )
                ai_suggestion_str = json.dumps(ai_suggestion_dict)
                db_ai_suggestion = models.AISuggestion(
                    negotiation_id=negotiation_id,
                    ai_suggestion=ai_suggestion_str
                )
                db.add(db_ai_suggestion)
                db.commit()
                
                await manager.broadcast({
                    "type": "ai_suggestion",
                    "data": ai_suggestion_dict
                }, negotiation_id)

    except WebSocketDisconnect:
        manager.disconnect(websocket, negotiation_id)
