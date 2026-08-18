with open("scratch/update_insights.py", "r") as f:
    content = f.read()

content = content.replace("select(File.path, File.exclusion_reason)", "select(File.path)")
content = content.replace("row[1] or \"ignored\"", "\"ignored\"")

with open("scratch/update_insights.py", "w") as f:
    f.write(content)
