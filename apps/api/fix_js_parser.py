with open('app/parsers/javascript_parser.py', 'rb') as f:
    content = f.read()

# Fix all remaining broken newlines in count() calls
content = content.replace(b".count('\n')", b".count('\\n')")
content = content.replace(b'.count("\n")', b'.count("\\n")')
content = content.replace(b".count(chr(10))", b".count(chr(10))")

# Fix model_body.split
content = content.replace(b"model_body.split('\n')", b"model_body.split('\\n')")
content = content.replace(b'source.split("\n")', b'source.split("\\n")')

# Fix the class_body join
content = content.replace(b"class_body = '\n'.join", b"class_body = '\\n'.join")

with open('app/parsers/javascript_parser.py', 'wb') as f:
    f.write(content)

print('Fixed all newlines')