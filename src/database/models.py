from sqlalchemy import Column, Integer, String, Float
from sqlalchemy.ext.declarative import declarative_base
from src.database.database import Base

#Base = declarative_base()

class EmployeeData(Base):
    __tablename__ = "employee_data"

    id          = Column(Integer, primary_key=True, index=True, autoincrement=True)     # autoincrement=True tells the database to automatically assign a number
    firstname   = Column(String, nullable=False)
    lastname    = Column(String, nullable=False)
    designation = Column(String, nullable=False, default="Employee")
    salary      = Column(Float, nullable=False, default=0.0)


