from src.database.database import SessionLocal
from src.database.models import EmployeeData
from rapidfuzz import process, fuzz    # for fuzzy matching 


def get_db():                             # in agent
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
    
def onboard(fname, lname, designation, salary, db):
    try:
        db.begin()
        new_employee = EmployeeData(
            firstname=fname,
            lastname=lname,
            designation=designation,
            salary=salary
        )
        db.add(new_employee)
        db.commit()
        db.refresh(new_employee)  # ensures the object is updated from DB
        return f"The employee {fname} {lname} is successfully onboarded at position {designation} with salary {salary}"
    except Exception as e:
        db.rollback()                              # Reverts all changes in the current transaction if an error occurs.
        print(f"Error onboarding employee: {e}")  # log the actual error
        return f"Could not onboard the employee {fname} {lname}"  
    

def search_employee_by_name(query_name, db):
    all_employees = db.query(EmployeeData).all()
    name_to_id = {}
    for emp in all_employees:
        # Single names
        name_to_id[emp.firstname] = emp.id
        name_to_id[emp.lastname] = emp.id
        # Full name
        full_name = f"{emp.firstname} {emp.lastname}"
        name_to_id[full_name] = emp.id

    all_candidates = list(name_to_id.keys())        
    
    # Use rapidfuzz to find close matches
    matches = process.extract(
        query_name,       # input from user/STT
        all_candidates,        # candidate employee names
        scorer=fuzz.token_sort_ratio,  # good for names
        limit=5,          # return top 5 matches
        score_cutoff=60   # minimum similarity threshold (0-100)
    )
    if matches:
        matched_ids = [name_to_id[name] for name, score, _ in matches]
        matched_names = [name for name, score, _ in matches]
        return {
            "original_query": query_name,
            "matched_ids": matched_ids,
            "matched_names": matched_names
        }
    
    # No matches found
    return {
        "original_query": query_name,
        "matched_ids": [],
        "matched_names": [],
        "message": f"No employee exists with name as '{query_name}'"
    }

def search_data(employee_id, db):
    emp = db.query(EmployeeData).filter(EmployeeData.id == employee_id).first()
    if not emp:
        return {"error": f"No employee found with ID {employee_id}"}

    return {
        "id": emp.id,
        "firstname": emp.firstname,
        "lastname": emp.lastname,
        "designation": emp.designation,
        "salary": emp.salary
    }

def update_data(employee_id, new_firstname, new_lastname, new_designation, new_salary, db):
    try:
        db.begin()
        employee = db.query(EmployeeData).filter(EmployeeData.id == employee_id).first() 
        if not employee:
            return {"error": f"No employee found with ID {employee_id}"}
        
        # Update fields only if new values are provided
        if new_firstname is not None:
            employee.firstname = new_firstname
        if new_lastname is not None:
            employee.lastname = new_lastname
        if new_designation is not None:
            employee.designation = new_designation
        if new_salary is not None:
            employee.salary = new_salary
        
        db.commit()
        db.refresh(employee)
        
        return {
            "message": f"Employee ID {employee_id} updated successfully",
            "updated_employee": {
                "id": employee.id,
                "firstname": employee.firstname,
                "lastname": employee.lastname,
                "designation": employee.designation,
                "salary": employee.salary
            }
        }
    
    except Exception as e:
        db.rollback()
        return {"error": f"Failed to update employee: {str(e)}"}   

def delete_data(employee_id, db):
    try:
        # Fetch the employee first
        employee = db.query(EmployeeData).filter(EmployeeData.id == employee_id).first()
        
        if not employee:
            return {"error": f"No employee found with ID {employee_id}"}
        
        # Delete the employee
        db.delete(employee)
        db.commit()
        
        return {"message": f"Employee ID {employee_id} ({employee.firstname} {employee.lastname}) has been deleted successfully."}
    
    except Exception as e:
        db.rollback()
        return {"error": f"Failed to delete employee: {str(e)}"}    






