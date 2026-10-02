with open('app/parsers/java_treesitter_parser.py', 'r') as f:
    content = f.read()

# Update field type extraction to handle generic_type
old = '''                # Extract field type from variable_declarator
                field_type = None
                for vc in node.children:
                    if vc.type == "variable_declarator":
                        # Find type_identifier in variable_declarator
                        for tc in vc.children:
                            if tc.type == "type_identifier":
                                field_type = tc.text.decode("utf-8")
                                # Handle generic types like List<Post> -> extract Post
                                if "<" in field_type and ">" in field_type:
                                    start = field_type.find("<")
                                    end = field_type.rfind(">")
                                    if start >= 0 and end > start:
                                        field_type = field_type[start+1:end]
                                break
                        break'''

new = '''                # Extract field type from variable_declarator or generic_type
                field_type = None
                for vc in node.children:
                    if vc.type == "variable_declarator":
                        # Find type_identifier or generic_type in variable_declarator
                        for tc in vc.children:
                            if tc.type in ("type_identifier", "generic_type"):
                                field_type = tc.text.decode("utf-8")
                                # Handle generic types like List<Post> -> extract Post
                                if "<" in field_type and ">" in field_type:
                                    start = field_type.find("<")
                                    end = field_type.rfind(">")
                                    if start >= 0 and end > start:
                                        field_type = field_type[start+1:end]
                                break
                        break'''

if old in content:
    content = content.replace(old, new)
    print('Fixed field type extraction for generic_type')
else:
    print('Old not found')

with open('app/parsers/java_treesitter_parser.py', 'w') as f:
    f.write(content)

print('Done')