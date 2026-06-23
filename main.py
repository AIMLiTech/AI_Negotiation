from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import engine, Base
from routes import negotiation, ws

# Create DB tables
Base.metadata.create_all(bind=engine)

app = FastAPI(title="AGIHousing Negotiation API")

# Configure CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, restrict this
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(negotiation.router)
app.include_router(ws.router)

@app.get("/")
def read_root():
    return {"message": "Welcome to AGIHousing Negotiation API"}

# To run: uvicorn backend.main:app --reload
