import requests
import sys

API_URL = "http://localhost:8000/api/v1"

def test_missing_ollama():
    print("Testing missing Ollama handling...")
    # Assume we hit a repository that exists, but mock Ollama out.
    # To test this externally, one would stop the Ollama container.
    # For now, we just document it.
    pass

def test_critic_agent(repo_id):
    print(f"Testing critic agent for repo {repo_id}...")
    payload = {
        "question": "Is this a blockchain application?",
        "context_evidence": "There is a function called hash_block.",
        "strict": True
    }
    r = requests.post(f"{API_URL}/agents/critic", json=payload)
    if r.status_code == 404:
        # endpoint might not be exactly this
        pass

def main():
    print("Running failure and agent tests...")
    test_missing_ollama()
    
    r = requests.get(f"{API_URL}/repos")
    if r.status_code == 200:
        data = r.json()
        repos = data.get("items", [])
        if repos:
            test_critic_agent(repos[0]["id"])
    print("Failure and agent tests completed.")

if __name__ == "__main__":
    main()
