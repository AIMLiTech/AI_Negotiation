from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, ForeignKey, Text
from sqlalchemy.orm import relationship
import datetime
from database import Base

class Negotiation(Base):
    __tablename__ = "negotiations"

    id = Column(Integer, primary_key=True, index=True)
    property_id = Column(String(100), index=True)
    buyer_id = Column(String(100))
    seller_id = Column(String(100))
    listed_price = Column(Float)
    agreed_price = Column(Float, nullable=True)
    status = Column(String(50), default="Pending") # Pending, Accepted, Rejected, Countered, Agreed
    deal_closed = Column(Boolean, default=False)
    buyer_accepted = Column(Boolean, default=False)
    seller_accepted = Column(Boolean, default=False)
    seller_sentiment = Column(String(50), default="Unknown")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Buyer bot configuration
    buyer_target_price = Column(Float, nullable=True)
    buyer_max_budget = Column(Float, nullable=True)
    buyer_strategy = Column(String(50), default="Moderate") # Aggressive, Moderate, Cooperative

    # Seller bot configuration
    seller_target_price = Column(Float, nullable=True)
    seller_min_price = Column(Float, nullable=True)
    seller_strategy = Column(String(50), default="Moderate") # Aggressive, Moderate, Cooperative

    # Property info for AI Assistant
    location = Column(String(255), default="OMR, Chennai")
    city = Column(String(100), default="Chennai")
    pincode = Column(String(20), default="600097")
    sqft = Column(Float, default=1200.0)
    bedrooms = Column(String(50), default="2 BHK")
    property_type = Column(String(100), default="Apartment")
    nearby_market_prices = Column(String(255), default="₹74-78 Lakhs")
    amenities = Column(String(500), default="Metro, School, IT Park")

    messages = relationship("Message", back_populates="negotiation")
    ai_suggestions = relationship("AISuggestion", back_populates="negotiation")

class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    negotiation_id = Column(Integer, ForeignKey("negotiations.id"))
    sender_id = Column(String(100))
    sender_role = Column(String(50)) # buyer, seller
    message = Column(Text)
    offer_price = Column(Float, nullable=True)
    message_type = Column(String(50), default="text") # text, offer, accept, reject, counter
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)

    negotiation = relationship("Negotiation", back_populates="messages")

class AISuggestion(Base):
    __tablename__ = "ai_suggestions"

    id = Column(Integer, primary_key=True, index=True)
    negotiation_id = Column(Integer, ForeignKey("negotiations.id"))
    ai_suggestion = Column(Text)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    negotiation = relationship("Negotiation", back_populates="ai_suggestions")
