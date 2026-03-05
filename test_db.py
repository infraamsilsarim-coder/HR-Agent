from src.database.database import SessionLocal
from src.database.models import EmployeeData


import os
from dotenv import load_dotenv

load_dotenv("../.env")  # adjust path
print(os.getenv("DATABASE_URL"))

db = SessionLocal()
new_emp = EmployeeData(firstname="Test", lastname="User", designation="Dev", salary=50000)
db.add(new_emp)
db.commit()
print("Inserted successfully")
db.close()
