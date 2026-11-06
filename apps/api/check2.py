with open('app/services/overview_insights_service.py', 'rb') as f:
    content = f.read()
lines = content.split(b'\n')
for i in range(440, 455):
    line = lines[i]
    leading = len(line) - len(line.lstrip())
    print(f'{i+1}: {leading} spaces: {repr(line[:80])}')
