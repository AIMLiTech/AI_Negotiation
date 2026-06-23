from pydantic import BaseModel
from typing import List, Optional
import datetime

class MessageBase(BaseModel):
    sender_id: str
    sender_role: str
    message: str
    offer_price: Optional[float] = None
    message_type: str = "text"

class MessageCreate(MessageBase):
    pass

class Message(MessageBase):
    id: int
    negotiation_id: int
    timestamp: datetime.datetime

    class Config:
        from_attributes = True

class AISuggestionBase(BaseModel):
    ai_suggestion: str

class AISuggestion(AISuggestionBase):
    id: int
    negotiation_id: int
    created_at: datetime.datetime

    class Config:
        from_attributes = True

class NegotiationBase(BaseModel):
    property_id: str
    buyer_id: str
    seller_id: str
    listed_price: float
    location: Optional[str] = "OMR, Chennai"
    city: Optional[str] = "Chennai"
    pincode: Optional[str] = "600097"
    sqft: Optional[float] = 1200.0
    bedrooms: Optional[str] = "2 BHK"
    property_type: Optional[str] = "Apartment"
    nearby_market_prices: Optional[str] = "₹74-78 Lakhs"
    amenities: Optional[str] = "Metro, School, IT Park"

    # Bot configurations
    buyer_target_price: Optional[float] = None
    buyer_max_budget: Optional[float] = None
    buyer_strategy: Optional[str] = "Moderate"

    seller_target_price: Optional[float] = None
    seller_min_price: Optional[float] = None
    seller_strategy: Optional[str] = "Moderate"

class NegotiationCreate(NegotiationBase):
    pass

class Negotiation(NegotiationBase):
    id: int
    agreed_price: Optional[float] = None
    status: str
    deal_closed: bool
    buyer_accepted: bool = False
    seller_accepted: bool = False
    seller_sentiment: str = "Unknown"
    created_at: datetime.datetime
    messages: List[Message] = []
    ai_suggestions: List[AISuggestion] = []

    class Config:
        from_attributes = True

class PropertyUpdate(BaseModel):
    location: str
    city: Optional[str] = None
    pincode: Optional[str] = None
    sqft: Optional[float] = None
    bedrooms: Optional[str] = None
    property_type: Optional[str] = None
    nearby_market_prices: Optional[str] = None
    amenities: Optional[str] = None

class OfferAction(BaseModel):
    action: str # accept, reject, counter
    counter_price: Optional[float] = None
    sender_role: str

class PropertyResponse(BaseModel):
    property_id: str
    title: str
    description: str
    price_lakhs: float
    property_type: str
    bhk: int
    built_area_sqft: float
    locality: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    amenities: str
    furnishing: str
    age_of_property: int
    facing: str
    floor_number: int
    total_floors: int
    metro_distance_km: float
    listing_date: str
    seller_type: str
    seller_target_price: Optional[float] = None
    seller_min_price: Optional[float] = None
    seller_strategy: Optional[str] = None

class InitializeNegotiationRequest(BaseModel):
    buyer_target_price: Optional[float] = None
    buyer_max_budget: Optional[float] = None
    buyer_strategy: Optional[str] = None
    seller_target_price: Optional[float] = None
    seller_min_price: Optional[float] = None
    seller_strategy: Optional[str] = None

class PropertyCreate(BaseModel):
    title: str
    locality: str
    price_lakhs: float
    bhk: int
    built_area_sqft: float
    property_type: str = "Apartment"
    amenities: str = "Metro, School, IT Park"
    furnishing: str = "Semi-Furnished"
    age_of_property: int = 2
    facing: str = "East"
    floor_number: int = 3
    total_floors: int = 5
    metro_distance_km: float = 1.2
    seller_type: str = "Owner"
    seller_target_price: Optional[float] = None
    seller_min_price: Optional[float] = None
    seller_strategy: Optional[str] = "Moderate"

