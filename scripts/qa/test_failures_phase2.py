import requests
import subprocess
import time
import json

API_URL = "http://localhost:8000/api/v1"
COMPOSE_FILE = "infra/compose/docker-compose.dev.yml"

def run_cmd(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)

def test_service_failure(service_name, expected_health_status=None):
    print(f"\n--- Testing failure injection: Stopping {service_name} ---")
    run_cmd(f"docker-compose -f {COMPOSE_FILE} stop {service_name}")
    time.sleep(5)
    
    # Check health endpoint
    r = requests.get(f"{API_URL}/health/live")
    print(f"Health check status code: {r.status_code}")
    print(f"Health check response: {r.text}")
    
    # Try to hit repos endpoint
    r = requests.get(f"{API_URL}/repos")
    print(f"Repos endpoint status code: {r.status_code}")
    
    print(f"--- Restarting {service_name} ---")
    run_cmd(f"docker-compose -f {COMPOSE_FILE} start {service_name}")
    time.sleep(10)
    
def main():
    print("Starting Failure Injection Tests...")
    test_service_failure("neo4j")
    test_service_failure("redis")
    # Don't stop postgres or the entire app dies and won't recover without a restart
    
    # Check Ollama failure
    print("\n--- Testing failure injection: Stopping Ollama ---")
    run_cmd("docker stop repobrain-ollama")
    time.sleep(2)
    
    # Pick a repo
    r = requests.get(f"{API_URL}/repos")
    repos = r.json().get("items", [])
    if repos:
        repo_id = repos[0]["id"]
        # Hit Ask Repo
        r = requests.post(f"{API_URL}/repos/{repo_id}/ask", json={"question": "What is this?"})
        print(f"Ask Repo with dead Ollama status code: {r.status_code}")
        print(f"Response: {r.text}")
        
    print("--- Restarting Ollama ---")
    run_cmd("docker start repobrain-ollama")
    
    print("Failure Injection Tests Complete!")

if __name__ == "__main__":
    main()
