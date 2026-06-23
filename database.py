from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# Azure SQL Database (MSSQL)
SQLALCHEMY_DATABASE_URL = (
    "mssql+pymysql://aimluser:Jan2026%40%23%24@"
    "prod-agi-realestate-sqlserver.database.windows.net:1433/"
    "prod-agi-realestate_aiml-model-trainingdata-database"
    "?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no"
)

engine = create_engine(SQLALCHEMY_DATABASE_URL, pool_pre_ping=True, pool_recycle=300)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
