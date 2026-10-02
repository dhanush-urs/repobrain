with open('app/parsers/javascript_parser.py', 'r') as f:
    content = f.read()

# The correct pattern: mongoose\.model\s*\(\s*["'](\w+)["']
# In a raw string with double quotes: r"mongoose\.model\s*\(\s*['\"](\w+)['\"]"
# In source code: model_call_pattern = re.compile(r"mongoose\\.model\\s*\\(\\s*[\\'\\\"](\\w+)[\\'\\\"]")

idx = content.find('model_call_pattern = re.compile')
if idx >= 0:
    end = content.find('\n', idx)
    current = content[idx:end]
    print('Current:', repr(current))
    
    # Use double-quoted raw string with single quotes inside
    new_line = 'model_call_pattern = re.compile(r"mongoose\\\\.model\\\\s*\\\\(\\\\s*[\\'\\\"](\\\\w+)[\\'\\\"]")'
    
    content = content[:idx] + new_line + content[end:]
    print('Replaced with:', repr(new_line))

with open('app/parsers/javascript_parser.py', 'w') as f:
    f.write(content)

print('Done')