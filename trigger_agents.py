import sys
import requests

API_URL = "http://localhost:8000/api/v1"
repos = requests.get(f"{API_URL}/repositories").json()
print("Repos response:", repos)
