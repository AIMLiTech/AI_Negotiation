from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
import models, schemas
from database import get_db
from services import ollama_service
from websocket.manager import manager
import json
import csv
import logging
from typing import List, Optional
import datetime

logger = logging.getLogger(__name__)

PROPERTIES_CSV_PATH = r"C:\Users\mp331\Downloads\chennai_properties_augmented.csv"
_properties_cache = []

def load_csv_properties():
    global _properties_cache
    if _properties_cache:
        return _properties_cache
        
    try:
        properties = []
        with open(PROPERTIES_CSV_PATH, mode='r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    def safe_float(val, default=0.0):
                        if not val: return default
                        try: return float(val)
                        except ValueError: return default
                        
                    def safe_int(val, default=0):
                        if not val: return default
                        try: return int(float(val))
                        except ValueError: return default

                    prop = {
                        "property_id": row.get("property_id", ""),
                        "title": row.get("title", ""),
                        "description": row.get("description", ""),
                        "price_lakhs": safe_float(row.get("price_lakhs")),
                        "property_type": row.get("property_type", ""),
                        "bhk": safe_int(row.get("bhk")),
                        "built_area_sqft": safe_float(row.get("built_area_sqft")),
                        "locality": row.get("locality", ""),
                        "latitude": safe_float(row.get("latitude")) if row.get("latitude") else None,
                        "longitude": safe_float(row.get("longitude")) if row.get("longitude") else None,
                        "amenities": row.get("amenities", ""),
                        "furnishing": row.get("furnishing", ""),
                        "age_of_property": safe_int(row.get("age_of_property")),
                        "facing": row.get("facing", ""),
                        "floor_number": safe_int(row.get("floor_number")),
                        "total_floors": safe_int(row.get("total_floors")),
                        "metro_distance_km": safe_float(row.get("metro_distance_km")),
                        "listing_date": row.get("listing_date", ""),
                        "seller_type": row.get("seller_type", "")
                    }
                    properties.append(prop)
                except Exception as row_err:
                    logger.warning(f"Error parsing CSV row: {row_err}")
            _properties_cache = properties
            logger.info(f"Loaded {len(_properties_cache)} properties from CSV.")
    except Exception as e:
        logger.error(f"Error loading properties CSV from {PROPERTIES_CSV_PATH}: {e}")
        _properties_cache = []
    return _properties_cache

def sync_custom_properties_from_db(db: Session):
    global _properties_cache
    try:
        custom_negs = db.query(models.Negotiation).filter(models.Negotiation.property_id.like("custom_%")).all()
        seen = set()
        for neg in custom_negs:
            if neg.property_id in seen:
                continue
            seen.add(neg.property_id)
            
            # Check if it already exists in _properties_cache
            if any(p["property_id"] == neg.property_id for p in _properties_cache):
                continue
                
            # Reconstruct property dict
            locality = neg.location.replace(", Chennai", "") if neg.location else "OMR"
            bhk = 2
            if neg.bedrooms:
                try:
                    bhk = int(neg.bedrooms.split()[0])
                except:
                    pass
                    
            prop_dict = {
                "property_id": neg.property_id,
                "title": f"{neg.bedrooms} {neg.property_type} in {locality}",
                "description": f"Beautiful {neg.bedrooms} {neg.property_type} in {locality}",
                "price_lakhs": neg.listed_price / 100000.0 if neg.listed_price else 80.0,
                "property_type": neg.property_type or "Apartment",
                "bhk": bhk,
                "built_area_sqft": neg.sqft or 1200.0,
                "locality": locality,
                "latitude": None,
                "longitude": None,
                "amenities": neg.amenities or "Parking, Security, Power Backup, Gym, Pool",
                "furnishing": "Semi-Furnished",
                "age_of_property": 2,
                "facing": "East",
                "floor_number": 3,
                "total_floors": 5,
                "metro_distance_km": 1.2,
                "listing_date": neg.created_at.strftime("%Y-%m-%d") if (hasattr(neg, 'created_at') and neg.created_at) else "2026-06-19",
                "seller_type": "Owner",
                "seller_target_price": neg.seller_target_price,
                "seller_min_price": neg.seller_min_price,
                "seller_strategy": neg.seller_strategy
            }
            _properties_cache.insert(0, prop_dict)
        logger.info(f"Synced {len(seen)} custom properties from database to cache.")
    except Exception as e:
        logger.error(f"Error syncing custom properties from DB: {e}")

router = APIRouter(
    prefix="/negotiation",
    tags=["negotiation"]
)

@router.get("/properties", response_model=List[schemas.PropertyResponse])
def get_properties(
    search: Optional[str] = None,
    bhk: Optional[int] = None,
    locality: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    props = load_csv_properties()
    sync_custom_properties_from_db(db)
    filtered = props
    
    if search:
        search_lower = search.lower()
        filtered = [
            p for p in filtered
            if search_lower in p["title"].lower() or search_lower in p["locality"].lower() or search_lower in p["description"].lower()
        ]
        
    if locality:
        loc_lower = locality.lower()
        filtered = [p for p in filtered if loc_lower in p["locality"].lower()]
        
    if bhk is not None:
        filtered = [p for p in filtered if p["bhk"] == bhk]
        
    return filtered[:limit]

@router.post("/properties", response_model=schemas.PropertyResponse)
def post_property(prop_in: schemas.PropertyCreate, db: Session = Depends(get_db)):
    props = load_csv_properties()
    import uuid
    prop_id = f"custom_{uuid.uuid4().hex[:8]}"
    
    new_prop = {
        "property_id": prop_id,
        "title": prop_in.title,
        "description": f"Beautiful {prop_in.bhk} BHK property in {prop_in.locality}",
        "price_lakhs": prop_in.price_lakhs,
        "property_type": prop_in.property_type,
        "bhk": prop_in.bhk,
        "built_area_sqft": prop_in.built_area_sqft,
        "locality": prop_in.locality,
        "latitude": None,
        "longitude": None,
        "amenities": prop_in.amenities,
        "furnishing": prop_in.furnishing,
        "age_of_property": prop_in.age_of_property,
        "facing": prop_in.facing,
        "floor_number": prop_in.floor_number,
        "total_floors": prop_in.total_floors,
        "metro_distance_km": prop_in.metro_distance_km,
        "listing_date": datetime.datetime.utcnow().strftime("%Y-%m-%d"),
        "seller_type": prop_in.seller_type,
        "seller_target_price": prop_in.seller_target_price,
        "seller_min_price": prop_in.seller_min_price,
        "seller_strategy": prop_in.seller_strategy
    }
    props.insert(0, new_prop)
    
    # Pre-create negotiations for this property in "WaitingForBuyer" state using seller constraints
    price_val = prop_in.price_lakhs * 100000.0
    seller_target = prop_in.seller_target_price if prop_in.seller_target_price is not None else price_val
    seller_min = prop_in.seller_min_price if prop_in.seller_min_price is not None else price_val * 0.92
    seller_strategy = prop_in.seller_strategy if prop_in.seller_strategy is not None else "Moderate"
    
    buyers = [
        {"id": "rohan_verma", "name": "Rohan Verma"},
        {"id": "sarah_johnson", "name": "Sarah Johnson"},
        {"id": "mike_peterson", "name": "Mike Peterson"},
        {"id": "alex_kim", "name": "Alex Kim"},
        {"id": "james_lee", "name": "James Lee"},
        {"id": "daniel_lee", "name": "Daniel Lee"}
    ]
    
    for buyer in buyers:
        db_neg = models.Negotiation(
            property_id=prop_id,
            buyer_id=buyer["id"],
            seller_id="seller_1",
            listed_price=price_val,
            status="WaitingForBuyer",
            deal_closed=False,
            location=prop_in.locality + ", Chennai",
            city="Chennai",
            pincode="600" + str(100 + len(prop_in.locality) % 900),
            sqft=prop_in.built_area_sqft,
            bedrooms=f"{prop_in.bhk} BHK",
            property_type=prop_in.property_type,
            nearby_market_prices=f"₹{int(prop_in.price_lakhs * 0.95)}–{int(prop_in.price_lakhs * 1.05)} Lakhs",
            amenities=prop_in.amenities,
            seller_target_price=seller_target,
            seller_min_price=seller_min,
            seller_strategy=seller_strategy
        )
        db.add(db_neg)
    db.commit()
    
    return new_prop

@router.get("/properties/{property_id}", response_model=schemas.PropertyResponse)
def get_property_by_id(property_id: str, db: Session = Depends(get_db)):
    props = load_csv_properties()
    sync_custom_properties_from_db(db)
    prop = next((p for p in props if p["property_id"] == property_id), None)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    return prop

import asyncio
from database import SessionLocal

async def run_negotiation_simulation_task(negotiation_id: int, prop_title: str, prop_locality: str):
    logger.info(f"Starting background simulation task for negotiation {negotiation_id}")
    
    # 3 seconds initial delay to let WS client connect
    await asyncio.sleep(3.0)
    
    db = SessionLocal()
    try:
        db_neg = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
        if not db_neg:
            logger.error(f"Negotiation {negotiation_id} not found in background task")
            return
            
        buyer_target = db_neg.buyer_target_price or db_neg.listed_price
        buyer_max = db_neg.buyer_max_budget or (db_neg.listed_price * 1.05)
        buyer_strategy = db_neg.buyer_strategy or "Moderate"
        
        seller_target = db_neg.seller_target_price or db_neg.listed_price
        seller_min = db_neg.seller_min_price or (db_neg.listed_price * 0.92)
        seller_strategy = db_neg.seller_strategy or "Moderate"
        
        def to_lakhs(val):
            return round(val / 100000.0, 2)
            
        # Strategy-based step calculations
        # Round 1: Buyer Bot makes initial bid
        b_bid_1 = buyer_target
        if buyer_strategy == "Aggressive":
            b_bid_1 = buyer_target * 0.95
        elif buyer_strategy == "Cooperative":
            b_bid_1 = buyer_target * 1.02
        b_bid_1 = min(b_bid_1, buyer_max)
        
        # Round 2: Seller Response Counter
        discount_factor = 0.2 if seller_strategy == "Aggressive" else 0.5 if seller_strategy == "Moderate" else 0.8
        s_counter_1 = seller_target - (seller_target - seller_min) * discount_factor
        
        # Round 3: Buyer Counter Bid
        b_bid_2 = b_bid_1 + (buyer_max - b_bid_1) * (0.3 if buyer_strategy == "Aggressive" else 0.6 if buyer_strategy == "Moderate" else 0.9)
        
        # Round 4: Seller Response Counter
        s_counter_2 = s_counter_1 - (s_counter_1 - seller_min) * (0.4 if seller_strategy == "Aggressive" else 0.7 if seller_strategy == "Moderate" else 0.95)
        
        # Round 5: Buyer Final Bid
        b_bid_3 = buyer_max
        
        rounds_data = [
            {"sender_role": "buyer", "offer_price": b_bid_1, "message_type": "counter", "message": f"Buyer is interested in the property and has initiated a negotiation. Requested a starting offer of ₹{to_lakhs(b_bid_1)} Lakhs."},
            {"sender_role": "seller", "offer_price": s_counter_1, "message_type": "counter", "message": f"I've analyzed the market trends and comparable properties in this area. I've countered with ₹{to_lakhs(s_counter_1)} Lakhs."},
            {"sender_role": "buyer", "offer_price": b_bid_2, "message_type": "counter", "message": f"Buyer has analyzed the seller's counter and proposed a revised offer of ₹{to_lakhs(b_bid_2)} Lakhs."},
            {"sender_role": "seller", "offer_price": s_counter_2, "message_type": "counter", "message": f"Seller has offered a final concession to keep the deal moving forward. Countered at ₹{to_lakhs(s_counter_2)} Lakhs."},
            {"sender_role": "buyer", "offer_price": b_bid_3, "message_type": "counter", "message": f"Buyer has made their absolute final budget offer of ₹{to_lakhs(b_bid_3)} Lakhs."}
        ]
        
        for rd in rounds_data:
            # Check if paused/stopped in the meantime
            while True:
                db.refresh(db_neg)
                if db_neg.deal_closed or db_neg.status in ["Accepted", "Agreed", "Rejected", "Stopped"]:
                    logger.info(f"Negotiation {negotiation_id} was closed/agreed/stopped. Exiting background simulation.")
                    return
                if db_neg.status != "Paused":
                    break
                await asyncio.sleep(1.0)
                
            # Broadcast that the bot is processing this round's offer
            await manager.broadcast({
                "type": "processing",
                "data": {
                    "sender_role": rd["sender_role"],
                    "offer_price": rd["offer_price"]
                }
            }, negotiation_id)
            
            # Sleep 5 seconds (processing duration)
            await asyncio.sleep(5.0)

            # Check again after sleep
            db.refresh(db_neg)
            if db_neg.deal_closed or db_neg.status in ["Accepted", "Agreed", "Rejected", "Stopped"]:
                logger.info(f"Negotiation {negotiation_id} was closed/agreed/stopped. Exiting background simulation.")
                return

            db_message = models.Message(
                negotiation_id=negotiation_id,
                sender_id=rd["sender_role"],
                sender_role=rd["sender_role"],
                message=rd["message"],
                offer_price=rd["offer_price"],
                message_type=rd["message_type"]
            )
            db.add(db_message)
            
            db_neg.status = "Countered"
            db.commit()
            db.refresh(db_message)
            db.refresh(db_neg)
            
            # Broadcast message
            await manager.broadcast({
                "type": "chat_message",
                "data": {
                    "id": db_message.id,
                    "sender_role": rd["sender_role"],
                    "message": rd["message"],
                    "timestamp": db_message.timestamp.isoformat(),
                    "offer_price": rd["offer_price"]
                }
            }, negotiation_id)
            
            # Broadcast offer update
            await manager.broadcast({
                "type": "offer_update",
                "data": {
                    "status": "Countered",
                    "latest_offer": rd["offer_price"],
                    "action": "counter",
                    "last_offer_by": rd["sender_role"]
                }
            }, negotiation_id)
            
            # Generate and save AI suggestion
            try:
                history_ai = "\n".join([f"{m.sender_role}: {m.message}" for m in db_neg.messages[-5:]])
                ai_suggestion_dict = ollama_service.analyze_negotiation(
                    location=db_neg.location,
                    city=db_neg.city,
                    pincode=db_neg.pincode,
                    sqft=db_neg.sqft,
                    bedrooms=db_neg.bedrooms,
                    property_type=db_neg.property_type,
                    listed_price=db_neg.listed_price,
                    buyer_offer=rd["offer_price"] if rd["sender_role"] == "buyer" else db_neg.listed_price,
                    seller_counter=rd["offer_price"] if rd["sender_role"] == "seller" else None,
                    history=history_ai,
                    nearby_market_prices=db_neg.nearby_market_prices,
                    amenities=db_neg.amenities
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
            except Exception as ai_err:
                logger.error(f"Error generating AI suggestion: {ai_err}")
            
        # Check ZOPA and close negotiation at the end of simulation rounds
        db.refresh(db_neg)
        if not db_neg.deal_closed and db_neg.status not in ["Accepted", "Agreed", "Rejected", "Stopped"]:
            # Proposed negotiated price is midpoint between buyer max budget and seller min price
            negotiated_price = (buyer_max + seller_min) / 2.0
            negotiated_price_lakhs = round(negotiated_price / 100000.0, 2)
            negotiated_price = negotiated_price_lakhs * 100000.0
            
            # Broadcast that the bot is processing final stage
            await manager.broadcast({
                "type": "processing",
                "data": {
                    "sender_role": "bot",
                    "offer_price": negotiated_price
                }
            }, negotiation_id)

            await asyncio.sleep(5.0)

            # Check again after sleep
            db.refresh(db_neg)
            if db_neg.deal_closed or db_neg.status in ["Accepted", "Agreed", "Rejected", "Stopped"]:
                logger.info(f"Negotiation {negotiation_id} was closed/agreed/stopped. Exiting background simulation.")
                return

            db_neg.status = "AwaitingDecision"
            db_message = models.Message(
                negotiation_id=negotiation_id,
                sender_id="bot",
                sender_role="bot",
                message=f"Negotiation has reached the final stage. The negotiated price is ₹{negotiated_price_lakhs} Lakhs. Is this price acceptable to the buyer and the seller?",
                offer_price=negotiated_price,
                message_type="counter"
            )
            db.add(db_message)
            db.commit()
            db.refresh(db_message)
            db.refresh(db_neg)
            
            # Broadcast message
            await manager.broadcast({
                "type": "chat_message",
                "data": {
                    "id": db_message.id,
                    "sender_role": "bot",
                    "message": db_message.message,
                    "timestamp": db_message.timestamp.isoformat(),
                    "offer_price": negotiated_price
                }
            }, negotiation_id)
            
            # Broadcast status update
            await manager.broadcast({
                "type": "status_update",
                "data": {
                    "status": "AwaitingDecision",
                    "deal_closed": False
                }
            }, negotiation_id)
                
        logger.info(f"Finished background simulation rounds for negotiation {negotiation_id}.")
    except Exception as ex:
        logger.error(f"Error in background simulation task: {ex}")
    finally:
        db.close()

@router.post("/initialize-property/{property_id}")
def initialize_property_negotiations(
    property_id: str,
    req: schemas.InitializeNegotiationRequest,
    background_tasks: BackgroundTasks,
    role: str = "seller",
    db: Session = Depends(get_db)
):
    props = load_csv_properties()
    sync_custom_properties_from_db(db)
    prop = next((p for p in props if p["property_id"] == property_id), None)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
        
    # Find existing negotiations for this property
    existing = db.query(models.Negotiation).filter(models.Negotiation.property_id == property_id).all()
    
    # Check if there is an existing negotiation with seller parameters first
    existing_seller_target = None
    existing_seller_min = None
    existing_seller_strategy = None
    if existing:
        for e in existing:
            if e.seller_target_price is not None:
                existing_seller_target = e.seller_target_price
                existing_seller_min = e.seller_min_price
                existing_seller_strategy = e.seller_strategy
                break
                
    price_val = prop["price_lakhs"] * 100000.0
    
    seller_target = req.seller_target_price if req.seller_target_price is not None else (existing_seller_target if existing_seller_target is not None else price_val)
    seller_min = req.seller_min_price if req.seller_min_price is not None else (existing_seller_min if existing_seller_min is not None else price_val * 0.92)
    seller_strategy = req.seller_strategy if req.seller_strategy is not None else (existing_seller_strategy if existing_seller_strategy is not None else "Moderate")

    # If buyer parameters are NOT provided (meaning only seller posting/saving parameters),
    # we just create/update the negotiations in "WaitingForBuyer" state and return.
    if req.buyer_target_price is None:
        for neg in existing:
            db.query(models.Message).filter(models.Message.negotiation_id == neg.id).delete()
            db.query(models.AISuggestion).filter(models.AISuggestion.negotiation_id == neg.id).delete()
            db.delete(neg)
        db.commit()
        
        buyers = [
            {"id": "rohan_verma", "name": "Rohan Verma"},
            {"id": "sarah_johnson", "name": "Sarah Johnson"},
            {"id": "mike_peterson", "name": "Mike Peterson"},
            {"id": "alex_kim", "name": "Alex Kim"},
            {"id": "james_lee", "name": "James Lee"},
            {"id": "daniel_lee", "name": "Daniel Lee"}
        ]
        
        seeded_ids = []
        for buyer in buyers:
            db_neg = models.Negotiation(
                property_id=property_id,
                buyer_id=buyer["id"],
                seller_id="seller_1",
                listed_price=price_val,
                status="WaitingForBuyer",
                deal_closed=False,
                location=prop["locality"] + ", Chennai",
                city="Chennai",
                pincode="600" + str(100 + len(prop["locality"]) % 900),
                sqft=prop["built_area_sqft"],
                bedrooms=f"{prop['bhk']} BHK",
                property_type=prop["property_type"],
                nearby_market_prices=f"₹{int(prop['price_lakhs'] * 0.95)}–{int(prop['price_lakhs'] * 1.05)} Lakhs",
                amenities=prop["amenities"],
                seller_target_price=seller_target,
                seller_min_price=seller_min,
                seller_strategy=seller_strategy
            )
            db.add(db_neg)
            db.commit()
            db.refresh(db_neg)
            seeded_ids.append(db_neg.id)
            
        return {"status": "waiting", "message": "Initialized negotiations in waiting state", "ids": seeded_ids}

    # If buyer parameters are provided, delete existing waiting ones and run full simulation!
    for neg in existing:
        db.query(models.Message).filter(models.Message.negotiation_id == neg.id).delete()
        db.query(models.AISuggestion).filter(models.AISuggestion.negotiation_id == neg.id).delete()
        db.delete(neg)
    db.commit()
    
    buyer_target = req.buyer_target_price if (req.buyer_target_price and req.buyer_target_price > 0) else (price_val * 0.92)
    buyer_max = req.buyer_max_budget if (req.buyer_max_budget and req.buyer_max_budget > 0) else (price_val * 0.96)
    buyer_strat = req.buyer_strategy if (req.buyer_strategy and req.buyer_strategy != "string") else "Moderate"
    
    is_buyer_role = (role == "buyer")
    status_active = "Pending" if is_buyer_role else "Ongoing"
    
    buyers = [
        {"id": "rohan_verma", "name": "Rohan Verma", "status": status_active, "b_target": buyer_target, "b_max": buyer_max, "b_strat": buyer_strat},
        {"id": "sarah_johnson", "name": "Sarah Johnson", "status": status_active, "b_target": buyer_target * 0.95, "b_max": buyer_max * 0.98, "b_strat": "Aggressive"},
        {"id": "mike_peterson", "name": "Mike Peterson", "status": status_active, "b_target": buyer_target * 1.02, "b_max": buyer_max * 1.05, "b_strat": "Cooperative"},
        {"id": "alex_kim", "name": "Alex Kim", "status": "Other", "b_target": buyer_target * 0.90, "b_max": buyer_max * 0.93, "b_strat": "Aggressive"},
        {"id": "james_lee", "name": "James Lee", "status": "Other", "b_target": buyer_target * 0.88, "b_max": buyer_max * 0.90, "b_strat": "Aggressive"},
        {"id": "daniel_lee", "name": "Daniel Lee", "status": "Other", "b_target": buyer_target * 0.85, "b_max": buyer_max * 0.88, "b_strat": "Aggressive"}
    ]
    
    seeded_ids = []
    
    for buyer in buyers:
        db_neg = models.Negotiation(
            property_id=property_id,
            buyer_id=buyer["id"],
            seller_id="seller_1",
            listed_price=price_val,
            status="Ongoing" if buyer["status"] == "Ongoing" else "Pending",
            deal_closed=False,
            location=prop["locality"] + ", Chennai",
            city="Chennai",
            pincode="600" + str(100 + len(prop["locality"]) % 900),
            sqft=prop["built_area_sqft"],
            bedrooms=f"{prop['bhk']} BHK",
            property_type=prop["property_type"],
            nearby_market_prices=f"₹{int(prop['price_lakhs'] * 0.95)}–{int(prop['price_lakhs'] * 1.05)} Lakhs",
            amenities=prop["amenities"],
            buyer_target_price=buyer["b_target"],
            buyer_max_budget=buyer["b_max"],
            buyer_strategy=buyer["b_strat"],
            seller_target_price=seller_target,
            seller_min_price=seller_min,
            seller_strategy=seller_strategy
        )
        db.add(db_neg)
        db.commit()
        db.refresh(db_neg)
        
        # Start background simulation loop for ongoing negotiations
        if buyer["status"] == "Ongoing":
            background_tasks.add_task(
                run_negotiation_simulation_task,
                db_neg.id,
                prop["title"],
                prop["locality"]
            )
            
        seeded_ids.append(db_neg.id)
        
    return {"status": "success", "message": f"Initialized {len(seeded_ids)} negotiations with background simulation task queue", "ids": seeded_ids}

@router.post("/", response_model=schemas.Negotiation)
def start_negotiation(negotiation: schemas.NegotiationCreate, db: Session = Depends(get_db)):
    db_negotiation = models.Negotiation(**negotiation.model_dump())
    db.add(db_negotiation)
    db.commit()
    db.refresh(db_negotiation)
    return db_negotiation

@router.get("/property/{property_id}/negotiations", response_model=List[schemas.Negotiation])
def get_property_negotiations(property_id: str, db: Session = Depends(get_db)):
    negotiations = db.query(models.Negotiation).filter(models.Negotiation.property_id == property_id).all()
    return negotiations

@router.get("/{negotiation_id}", response_model=schemas.Negotiation)
def get_negotiation(negotiation_id: int, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    return db_negotiation


@router.post("/{negotiation_id}/offer")
async def send_offer(negotiation_id: int, offer: schemas.OfferAction, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    if db_negotiation.deal_closed:
        raise HTTPException(status_code=400, detail="Deal is already closed")

    message_text = f"Offer {offer.action}ed."
    
    # Track acceptance flags
    if offer.action == "accept":
        if offer.sender_role == "buyer":
            db_negotiation.buyer_accepted = True
            message_text = "Buyer has accepted the offer."
        else:
            db_negotiation.seller_accepted = True
            message_text = "Seller has accepted the offer."
            
        both_accepted = db_negotiation.buyer_accepted and db_negotiation.seller_accepted
        if both_accepted:
            db_negotiation.status = "Agreed"
            db_negotiation.deal_closed = True
        else:
            db_negotiation.status = "Accepted"
    elif offer.action == "reject":
        db_negotiation.status = "Rejected"
        db_negotiation.buyer_accepted = False
        db_negotiation.seller_accepted = False
    elif offer.counter_price:
        message_text = f"Counter offer: {offer.counter_price}"
        if offer.sender_role == "buyer":
            message_text = f"Buyer has countered with ₹{round(offer.counter_price / 100000.0, 2)} Lakhs."
        else:
            message_text = f"Seller has countered with ₹{round(offer.counter_price / 100000.0, 2)} Lakhs."
        db_negotiation.status = "Countered"
        # Reset acceptance on counter offer
        db_negotiation.buyer_accepted = False
        db_negotiation.seller_accepted = False

    # Get the latest offer value
    latest_offer_val = offer.counter_price
    last_offer_by = offer.sender_role
    if not latest_offer_val:
        last_counter_message = db.query(models.Message).filter(
            models.Message.negotiation_id == negotiation_id,
            models.Message.message_type == "counter"
        ).order_by(models.Message.id.desc()).first()
        if last_counter_message:
            latest_offer_val = last_counter_message.offer_price
            last_offer_by = last_counter_message.sender_role
        else:
            latest_offer_val = db_negotiation.listed_price
            last_offer_by = "seller"

    if offer.action == "accept" and db_negotiation.deal_closed:
        db_negotiation.agreed_price = latest_offer_val
        message_text += f" Deal agreed at ₹{round(latest_offer_val / 100000.0, 2)} Lakhs! Both buyer and seller have accepted."

    db_message = models.Message(
        negotiation_id=negotiation_id,
        sender_id=offer.sender_role,
        sender_role=offer.sender_role,
        message=message_text,
        offer_price=latest_offer_val if offer.action == "accept" else offer.counter_price,
        message_type=offer.action
    )
    db.add(db_message)
    db.commit()
    db.refresh(db_message)
    db.refresh(db_negotiation)
    
    # Calculate correct latest offer and who made it for broadcasting
    latest_offer_val = offer.counter_price
    last_offer_by = offer.sender_role
    if not latest_offer_val:
        last_counter_message = db.query(models.Message).filter(
            models.Message.negotiation_id == negotiation_id,
            models.Message.message_type == "counter"
        ).order_by(models.Message.timestamp.desc()).first()
        if last_counter_message:
            latest_offer_val = last_counter_message.offer_price
            last_offer_by = last_counter_message.sender_role

    # Broadcast the offer
    await manager.broadcast({
        "type": "offer_update",
        "data": {
            "status": db_negotiation.status,
            "latest_offer": latest_offer_val,
            "action": offer.action,
            "last_offer_by": last_offer_by
        }
    }, negotiation_id)

    # Generate AI recommendation if there's a counter
    if offer.counter_price:
        history = "\n".join([f"{m.sender_role}: {m.message}" for m in db_negotiation.messages[-5:]])
        ai_suggestion_dict = ollama_service.analyze_negotiation(
            location=db_negotiation.location,
            city=db_negotiation.city,
            pincode=db_negotiation.pincode,
            sqft=db_negotiation.sqft,
            bedrooms=db_negotiation.bedrooms,
            property_type=db_negotiation.property_type,
            listed_price=db_negotiation.listed_price,
            buyer_offer=offer.counter_price if offer.sender_role == 'buyer' else db_negotiation.listed_price,
            seller_counter=offer.counter_price if offer.sender_role == 'seller' else None,
            history=history,
            nearby_market_prices=db_negotiation.nearby_market_prices,
            amenities=db_negotiation.amenities
        )
        ai_suggestion = json.dumps(ai_suggestion_dict)
        db_ai_suggestion = models.AISuggestion(
            negotiation_id=negotiation_id,
            ai_suggestion=ai_suggestion
        )
        db.add(db_ai_suggestion)
        db.commit()
        db.refresh(db_ai_suggestion)
        
        await manager.broadcast({
            "type": "ai_suggestion",
            "data": ai_suggestion_dict
        }, negotiation_id)

    return {"status": "success", "message": "Offer updated", "current_status": db_negotiation.status}

@router.post("/{negotiation_id}/close")
async def close_deal(negotiation_id: int, agreed_price: float, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    db_negotiation.deal_closed = True
    db_negotiation.agreed_price = agreed_price
    db_negotiation.status = "Agreed"
    db.commit()

    await manager.broadcast({
        "type": "deal_closed",
        "data": {
            "agreed_price": agreed_price,
            "message": "Deal Closed Successfully"
        }
    }, negotiation_id)

    return {"status": "success", "message": "Deal closed"}

@router.put("/{negotiation_id}/listed-price")
async def update_listed_price(negotiation_id: int, listed_price: float, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    if db_negotiation.deal_closed:
        raise HTTPException(status_code=400, detail="Cannot change listed price of a closed deal")

    db_negotiation.listed_price = listed_price
    db.commit()

    # Broadcast listed price update
    await manager.broadcast({
        "type": "listed_price_update",
        "data": {
            "listed_price": listed_price
        }
    }, negotiation_id)

    # Get latest offer
    latest_counter = db.query(models.Message).filter(
        models.Message.negotiation_id == negotiation_id,
        models.Message.message_type == "counter"
    ).order_by(models.Message.id.desc()).first()
    
    current_offer = latest_counter.offer_price if latest_counter else listed_price
    
    # Generate new AI suggestion based on the new listed price
    history = "\n".join([f"{m.sender_role}: {m.message}" for m in db_negotiation.messages[-5:]])
    ai_suggestion_dict = ollama_service.analyze_negotiation(
        location=db_negotiation.location,
        city=db_negotiation.city,
        pincode=db_negotiation.pincode,
        sqft=db_negotiation.sqft,
        bedrooms=db_negotiation.bedrooms,
        property_type=db_negotiation.property_type,
        listed_price=listed_price,
        buyer_offer=current_offer,
        seller_counter=latest_counter.offer_price if latest_counter else None,
        history=history,
        nearby_market_prices=db_negotiation.nearby_market_prices,
        amenities=db_negotiation.amenities
    )
    ai_suggestion = json.dumps(ai_suggestion_dict)
    db_ai_suggestion = models.AISuggestion(
        negotiation_id=negotiation_id,
        ai_suggestion=ai_suggestion
    )
    db.add(db_ai_suggestion)
    db.commit()
    db.refresh(db_ai_suggestion)
    
    await manager.broadcast({
        "type": "ai_suggestion",
        "data": ai_suggestion_dict
    }, negotiation_id)

    return {"status": "success", "message": "Listed price updated", "listed_price": listed_price}


@router.put("/{negotiation_id}/property")
async def update_property(negotiation_id: int, property_data: schemas.PropertyUpdate, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    if db_negotiation.deal_closed:
        raise HTTPException(status_code=400, detail="Cannot change property details of a closed deal")

    # Update columns
    for key, value in property_data.model_dump(exclude_unset=True).items():
        setattr(db_negotiation, key, value)
    
    db.commit()
    db.refresh(db_negotiation)

    # Broadcast property update
    await manager.broadcast({
        "type": "property_update",
        "data": {
            "location": db_negotiation.location,
            "city": db_negotiation.city,
            "pincode": db_negotiation.pincode,
            "sqft": db_negotiation.sqft,
            "bedrooms": db_negotiation.bedrooms,
            "property_type": db_negotiation.property_type,
            "nearby_market_prices": db_negotiation.nearby_market_prices,
            "amenities": db_negotiation.amenities
        }
    }, negotiation_id)

    # Get latest offer
    latest_counter = db.query(models.Message).filter(
        models.Message.negotiation_id == negotiation_id,
        models.Message.message_type == "counter"
    ).order_by(models.Message.id.desc()).first()
    
    current_offer = latest_counter.offer_price if latest_counter else db_negotiation.listed_price
    
    # Generate new AI suggestion based on updated property info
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
    
    db_ai_suggestion = models.AISuggestion(
        negotiation_id=negotiation_id,
        ai_suggestion=ai_suggestion_str
    )
    db.add(db_ai_suggestion)
    db.commit()
    db.refresh(db_ai_suggestion)
    
    # Broadcast suggestion
    await manager.broadcast({
        "type": "ai_suggestion",
        "data": ai_suggestion_dict
    }, negotiation_id)

    return {"status": "success", "message": "Property details updated", "property": property_data}


@router.post("/{negotiation_id}/start")
async def start_negotiation_simulation(
    negotiation_id: int, 
    background_tasks: BackgroundTasks, 
    db: Session = Depends(get_db)
):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    # Clear previous messages and AI suggestions for a fresh run/restart
    db.query(models.Message).filter(models.Message.negotiation_id == negotiation_id).delete()
    db.query(models.AISuggestion).filter(models.AISuggestion.negotiation_id == negotiation_id).delete()
    
    db_negotiation.status = "Ongoing"
    db_negotiation.deal_closed = False
    db_negotiation.agreed_price = None
    db.commit()
    db.refresh(db_negotiation)
    
    # Broadcast status update
    await manager.broadcast({
        "type": "status_update",
        "data": {
            "status": "Ongoing",
            "deal_closed": False
        }
    }, negotiation_id)
    
    background_tasks.add_task(
        run_negotiation_simulation_task,
        db_negotiation.id,
        db_negotiation.location,
        db_negotiation.location
    )
    
    return {"status": "success", "message": "Simulation started", "current_status": db_negotiation.status}

@router.post("/{negotiation_id}/pause")
async def pause_negotiation_simulation(negotiation_id: int, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    db_negotiation.status = "Paused"
    db.commit()
    db.refresh(db_negotiation)
    
    # Broadcast status update
    await manager.broadcast({
        "type": "status_update",
        "data": {
            "status": "Paused"
        }
    }, negotiation_id)
    
    return {"status": "success", "message": "Simulation paused", "current_status": db_negotiation.status}

@router.post("/{negotiation_id}/resume")
async def resume_negotiation_simulation(negotiation_id: int, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    db_negotiation.status = "Ongoing"
    db.commit()
    db.refresh(db_negotiation)
    
    # Broadcast status update
    await manager.broadcast({
        "type": "status_update",
        "data": {
            "status": "Ongoing"
        }
    }, negotiation_id)
    
    return {"status": "success", "message": "Simulation resumed", "current_status": db_negotiation.status}

@router.post("/{negotiation_id}/stop")
async def stop_negotiation_simulation(negotiation_id: int, db: Session = Depends(get_db)):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    
    db_negotiation.status = "Stopped"
    db_negotiation.deal_closed = True
    db.commit()
    db.refresh(db_negotiation)
    
    # Broadcast status update
    await manager.broadcast({
        "type": "status_update",
        "data": {
            "status": "Stopped",
            "deal_closed": True
        }
    }, negotiation_id)
    
    return {"status": "success", "message": "Simulation stopped", "current_status": db_negotiation.status}

@router.post("/{negotiation_id}/update-params-and-restart")
async def update_params_and_restart(
    negotiation_id: int,
    req: schemas.InitializeNegotiationRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    db_negotiation = db.query(models.Negotiation).filter(models.Negotiation.id == negotiation_id).first()
    if not db_negotiation:
        raise HTTPException(status_code=404, detail="Negotiation not found")
        
    if req.buyer_target_price is not None:
        db_negotiation.buyer_target_price = req.buyer_target_price
    if req.buyer_max_budget is not None:
        db_negotiation.buyer_max_budget = req.buyer_max_budget
    if req.buyer_strategy is not None:
        db_negotiation.buyer_strategy = req.buyer_strategy
        
    if req.seller_target_price is not None:
        db_negotiation.seller_target_price = req.seller_target_price
    if req.seller_min_price is not None:
        db_negotiation.seller_min_price = req.seller_min_price
    if req.seller_strategy is not None:
        db_negotiation.seller_strategy = req.seller_strategy
        
    # Clear previous messages and AI suggestions for a fresh run
    db.query(models.Message).filter(models.Message.negotiation_id == negotiation_id).delete()
    db.query(models.AISuggestion).filter(models.AISuggestion.negotiation_id == negotiation_id).delete()
    
    db_negotiation.status = "Ongoing"
    db_negotiation.deal_closed = False
    db_negotiation.agreed_price = None
    db.commit()
    db.refresh(db_negotiation)
    
    # Broadcast status update
    await manager.broadcast({
        "type": "status_update",
        "data": {
            "status": "Ongoing",
            "deal_closed": False
        }
    }, negotiation_id)
    
    background_tasks.add_task(
        run_negotiation_simulation_task,
        db_negotiation.id,
        db_negotiation.location,
        db_negotiation.location
    )
    
    return {"status": "success", "message": "Simulation restarted with new parameters", "current_status": db_negotiation.status}

