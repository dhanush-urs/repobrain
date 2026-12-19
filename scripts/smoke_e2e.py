#!/usr/bin/env python3
"""Live acceptance smoke test. Creates or reuses a repository; never deletes data."""
import argparse
import json
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo_url', help='Public Git repository URL')
    parser.add_argument('--branch', default='main')
    parser.add_argument('--base', default='http://localhost:3000', help='Frontend URL (tests its API proxy too)')
    parser.add_argument('--timeout', type=int, default=1200)
    parser.add_argument('--query', default='def')
    args = parser.parse_args()
    base = args.base.rstrip('/')

    def call(path, data=None):
        req = Request(base + '/api/v1' + path, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
        with urlopen(req, timeout=660) as response:
            return json.load(response)

    with urlopen(base, timeout=30) as response:
        assert response.status == 200
    assert call('/health/ready')['status'] == 'ready'
    assert call('/health/workers')['status'] == 'ok'
    assert call('/llm/health')['generation_test'] is True
    try:
        repo_id = call('/repos', {'repo_url': args.repo_url, 'branch': args.branch})['id']
    except HTTPError as exc:
        if exc.code != 409:
            raise
        repo_id = json.load(exc)['detail']['repository_id']
    path = '/repos/' + repo_id
    deadline = time.monotonic() + args.timeout
    while True:
        repo = call(path)
        print('Indexing:', repo['status'], flush=True)
        if repo['status'] == 'ready':
            assert repo['total_files'] > 0
            break
        if repo['status'] in ('failed', 'error') or time.monotonic() >= deadline:
            raise RuntimeError(str(repo))
        time.sleep(5)
    assert call(path + '/files')['items']
    for suffix in ('/overview-insights', '/intelligence', '/graph/summary', '/hotspots'):
        assert isinstance(call(path + suffix), dict), suffix
        print('PASS', suffix)
    assert call(path + '/search', {'query': args.query})['items'], 'No search results'
    answer = call(path + '/ask', {'question': 'What is the purpose of this repository?', 'strict_grounding': True})
    assert answer.get('answer') and answer.get('citations'), 'Missing grounded answer or citations'
    assert answer.get('mode') != 'not_found', answer
    assert call(path + '/blueprint/generate', {})
    print('PASS: live repository smoke test', repo_id)


if __name__ == '__main__':
    main()
