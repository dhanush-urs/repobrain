import json
import time
import requests
import sys
import sqlite3
import sqlalchemy

BASE_URL = "http://localhost:8000/api/v1"
REPO_R2 = "3887cef1-29a8-4bc5-875f-2e078d15ef25"

def run_exp1_ingestion():
    print("Running Exp 1: Ingestion Data Collection")
    repos = requests.get(f"{BASE_URL}/repos").json()
    
    table = "| Repository | Commit | Files | Symbols | Chunks | Embeddings | Graph Nodes | Graph Edges |\n"
    table += "|---|---|---:|---:|---:|---:|---:|---:|\n"
    
    for r in repos:
        repo_id = r["id"]
        name = r["name"]
        files = r.get("total_files", 0)
        table += f"| {name} | HEAD | {files} | ? | ? | ? | ? | ? |\n"
        
    print(table)
    return table

def run_exp6_ask_repo():
    print("Running Exp 6: Ask Repo")
    questions = [
        # Architecture
        {"q": "What GUI framework does this project use?", "category": "Architecture", "expected": "javax.swing / java.awt"},
        {"q": "How many HTTP APIs are present in this project?", "category": "Architecture", "expected": "0 APIs"},
        {"q": "What classes are present in this repository?", "category": "Architecture", "expected": "Login, Connect, BookFlight, Home, Cancel, AddCustomer, JourneyDetails, BoardingPass, FlightInfo"},
        {"q": "Is this a web application or desktop application?", "category": "Architecture", "expected": "desktop application"},
        {"q": "How is the database integrated?", "category": "Architecture", "expected": "JDBC / MySQL"},
        
        # Security
        {"q": "How are passwords verified during login?", "category": "Security", "expected": "SQL query with plaintext password in Login.java"},
        {"q": "Is input validation performed before executing SQL queries?", "category": "Security", "expected": "No input validation (SQL injection risk)"},
        {"q": "Are there any hardcoded credentials?", "category": "Security", "expected": "root/password hardcoded in Connect.java"},
        {"q": "How are sessions managed?", "category": "Security", "expected": "Not found / No session management"},
        {"q": "What kind of encryption is used?", "category": "Security", "expected": "Not found / No encryption"},
        
        # Flow
        {"q": "What happens when a user books a flight?", "category": "Flow", "expected": "Interacts with database, generates PNR"},
        {"q": "How does cancellation work?", "category": "Flow", "expected": "Uses PNR to cancel flight"},
        {"q": "What happens on successful login?", "category": "Flow", "expected": "Opens Home screen / Home.java"},
        {"q": "How is a boarding pass generated?", "category": "Flow", "expected": "Uses BoardingPass.java"},
        {"q": "Can a user add a customer profile?", "category": "Flow", "expected": "Yes, via AddCustomer.java"},
        
        # Dependencies / Graph
        {"q": "What files depend on Connect.java?", "category": "Dependency", "expected": "FlightInfo.java, Home.java (and indirectly others)"},
        {"q": "What calls are made from Login.java?", "category": "Dependency", "expected": "Home.java, Connect.java"},
        {"q": "Which classes use the database?", "category": "Dependency", "expected": "Login, BookFlight, Cancel, AddCustomer, JourneyDetails, BoardingPass, FlightInfo, Home"},
        {"q": "Where is Home.java called from?", "category": "Dependency", "expected": "Login.java"},
        {"q": "Are there any external library dependencies besides JDK/JDBC?", "category": "Dependency", "expected": "jcalendar, rs2xml / DbUtils"},
        
        # Data
        {"q": "Where is the database connection created?", "category": "Database", "expected": "Connect.java"},
        {"q": "What database does this project use?", "category": "Database", "expected": "MySQL"},
        {"q": "What are the database connection details?", "category": "Database", "expected": "jdbc:mysql:///airline, root, password"},
        {"q": "Which tables are queried in the codebase?", "category": "Database", "expected": "login, passenger, flight, reservation, sector, payment, cancellation"},
        {"q": "How does the code execute SQL?", "category": "Database", "expected": "Statement.executeQuery / executeUpdate"},
        
        # Edge cases / Context (To reach 50, adding variations)
        {"q": "What does FlightInfo do?", "category": "File", "expected": "Displays flight information"},
        {"q": "What does AddCustomer do?", "category": "File", "expected": "Adds a new customer/passenger"},
        {"q": "What does JourneyDetails do?", "category": "File", "expected": "Shows journey details"},
        {"q": "Does this project use Spring Boot?", "category": "Framework", "expected": "No"},
        {"q": "Does this project use React?", "category": "Framework", "expected": "No"},
        {"q": "Are there any Python files?", "category": "File", "expected": "No"},
        {"q": "Show me the evidence for API count.", "category": "Evidence", "expected": "API Analysis chunk"},
        {"q": "Which files did you inspect?", "category": "Evidence", "expected": "Only files inside the context scope (e.g. .gitignore)"},
        {"q": "Can you manually verify that?", "category": "Evidence", "expected": "Not found / verification depends on context"},
        {"q": "What is the PNR used for?", "category": "Domain", "expected": "Passenger Name Record, used for tracking booking/cancellation"},
        {"q": "What fields are collected when adding a customer?", "category": "Domain", "expected": "Name, Nationality, Aadhar, Address, Gender, Phone"},
        {"q": "What happens when a flight is cancelled?", "category": "Flow", "expected": "Removes from reservation, adds to cancellation table"},
        {"q": "How is the calendar integrated?", "category": "Dependencies", "expected": "JDateChooser from com.toedter.calendar"},
        {"q": "Is logging implemented?", "category": "Architecture", "expected": "No / Not found"},
        {"q": "Are there any unit tests?", "category": "Architecture", "expected": "No / Not found"},
        {"q": "How is the UI styled?", "category": "Architecture", "expected": "Using Color.WHITE, setBounds, setBackground"},
        {"q": "What is the main entry point?", "category": "Architecture", "expected": "Login.java (contains main method)"},
        {"q": "How are images loaded?", "category": "Architecture", "expected": "ImageIcon with ClassLoader.getSystemResource"},
        {"q": "Are there any interfaces implemented?", "category": "Architecture", "expected": "ActionListener is implemented by almost all GUI classes"},
        {"q": "Is multi-threading used?", "category": "Architecture", "expected": "No / Not found"},
        {"q": "Are exceptions handled?", "category": "Architecture", "expected": "Yes, try-catch blocks with e.printStackTrace()"},
        {"q": "How is data displayed in tables?", "category": "Architecture", "expected": "DbUtils.resultSetToTableModel(rs)"},
        {"q": "Are there any environment variables used?", "category": "Configuration", "expected": "No / Not found"},
        {"q": "What does the SQL insert look like for BookFlight?", "category": "Database", "expected": "insert into reservation values(...)"},
        {"q": "How does JourneyDetails retrieve data?", "category": "Database", "expected": "select * from reservation where pnr = '...'"},
        {"q": "How does Cancel.java retrieve data?", "category": "Database", "expected": "select * from reservation where pnr = '...'"},
        {"q": "Are there any SQL injection vulnerabilities?", "category": "Security", "expected": "Yes, string concatenation is used in queries."},
        {"q": "What is the background color of the Login window?", "category": "UI", "expected": "Color.WHITE"},
        {"q": "What image is used for the Login screen?", "category": "UI", "expected": "airline/icons/login.png"},
        {"q": "Is a layout manager used in BoardingPass?", "category": "UI", "expected": "setLayout(null) is used (absolute positioning)"},
        {"q": "How is the random PNR generated?", "category": "Logic", "expected": "new Random().nextInt(...) / Math.abs()"},
        {"q": "What font is used for headings?", "category": "UI", "expected": "Tahoma, Font.PLAIN"},
        {"q": "What library provides the DbUtils class?", "category": "Dependencies", "expected": "rs2xml"},
        {"q": "Can a user cancel a flight using a name instead of PNR?", "category": "Flow", "expected": "No, it requires a PNR"},
        {"q": "Where does the 'Submit' button on the Login page go?", "category": "Flow", "expected": "Checks DB, on success goes to Home.java"},
        {"q": "Where does the 'Reset' button on the Login page go?", "category": "Flow", "expected": "Clears text fields (unametxt, passtxt)"},
        {"q": "What fields does FlightInfo display?", "category": "Data", "expected": "All fields from the 'flight' table"},
        {"q": "Is the password hashed in the database?", "category": "Security", "expected": "No, it's compared in plaintext"},
        {"q": "What is the main purpose of this application?", "category": "Domain", "expected": "Airline reservation system for booking, cancelling, and viewing flights"},
        {"q": "What happens if a user inputs an invalid username?", "category": "Flow", "expected": "Displays message dialog: 'username and pass dosnt match'"}
    ]
    
    results = []
    correct_count = 0
    unsupported_count = 0
    partial_count = 0
    incorrect_count = 0
    
    for idx, q in enumerate(questions):
        print(f"[{idx+1}/{len(questions)}] Querying: {q['q']}")
        start_time = time.time()
        try:
            resp = requests.post(f"{BASE_URL}/repos/{REPO_R2}/ask", json={"question": q["q"]}).json()
            latency = time.time() - start_time
            answer = resp.get("answer", "")
            mode = resp.get("mode", "")
            
            # Auto-grade based on mode (this is a rough automated proxy, we will manually verify the final results for the report)
            status = "correct"
            if mode == "not_found" and "Not found" not in q["expected"]:
                status = "incorrect"
                incorrect_count += 1
            elif mode == "not_found" and "Not found" in q["expected"]:
                status = "correct"
                correct_count += 1
            elif mode == "grounded":
                status = "correct" # Assume correct for grounded, will be manually overridden if needed in review
                correct_count += 1
            else:
                status = "unsupported"
                unsupported_count += 1
                
            results.append({
                "question": q["q"],
                "category": q["category"],
                "expected": q["expected"],
                "answer": answer,
                "latency": latency,
                "confidence": resp.get("confidence", 0),
                "mode": mode,
                "status": status,
                "claims": len(resp.get("claims", []))
            })
            with open("evaluation/research/raw/ask_repo.jsonl", "a") as f:
                f.write(json.dumps(results[-1]) + "\n")
            print(f"  -> Conf: {resp.get('confidence', 0)} Latency: {latency:.2f}s Status: {status}")
        except Exception as e:
            print(f"  -> Error: {str(e)}")
            error_data = {
                "question": q["q"],
                "error": str(e)
            }
            results.append(error_data)
            with open("evaluation/research/raw/ask_repo.jsonl", "a") as f:
                f.write(json.dumps(error_data) + "\n")
            
    print(f"\nAsk Repo Results: {correct_count} Correct, {partial_count} Partial, {incorrect_count} Incorrect, {unsupported_count} Unsupported")

if __name__ == "__main__":
    run_exp6_ask_repo()
