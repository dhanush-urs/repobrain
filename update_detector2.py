content = open("apps/api/app/parsers/framework_detector.py").read()

content = content.replace('if p.name in ignored:', 'if p.name.lower() in ignored:')

open("apps/api/app/parsers/framework_detector.py", "w").write(content)
