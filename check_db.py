from sqlalchemy import create_engine
engine = create_engine('postgresql+psycopg://repobrain:repobrain@localhost:5432/repobrain')
try:
    with engine.connect() as conn:
        res = conn.execute("SELECT id, name FROM repositories LIMIT 20")
        for row in res:
            print(row)
except Exception as e:
    print(e)
