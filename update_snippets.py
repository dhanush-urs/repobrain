import glob
for file in glob.glob('apps/api/app/agents/v2/*.py'):
    with open(file, 'r') as f:
        content = f.read()
    
    # Simple replacements
    new_content = content.replace('.snippet', '.source_excerpt')
    new_content = new_content.replace('snippet=', 'source_excerpt=')
    new_content = new_content.replace('"snippet":', '"source_excerpt":')
    new_content = new_content.replace('e.get("snippet"', 'e.get("source_excerpt"')
    
    if new_content != content:
        with open(file, 'w') as f:
            f.write(new_content)
        print(f"Updated {file}")
