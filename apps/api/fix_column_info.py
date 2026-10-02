with open('app/parsers/java_treesitter_parser.py', 'r') as f:
    content = f.read()

# Fix _extract_column_info to provide default values for boolean fields
old = '''    def _extract_column_info(self, annotation_node) -> dict | None:
        """Extract column info from @Column annotation."""
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal") and name == "name":
                                return pair_child.text.decode("utf-8").strip("'").strip('"')
                    elif arg_child.type in ("string_literal", "character_literal"):
                        return arg_child.text.decode("utf-8").strip("'").strip('"')
        return None'''

new = '''    def _extract_column_info(self, annotation_node) -> dict | None:
        """Extract column info from @Column annotation."""
        column_info = {
            "name": None,
            "nullable": True,
            "unique": False,
            "length": None,
            "type": None
        }
        for child in annotation_node.children:
            if child.type in ("argument_list", "annotation_argument_list"):
                for arg_child in child.children:
                    if arg_child.type == "element_value_pair":
                        name = None
                        value = None
                        for pair_child in arg_child.children:
                            if pair_child.type == "identifier":
                                name = pair_child.text.decode("utf-8")
                            elif pair_child.type in ("string_literal", "character_literal"):
                                value = pair_child.text.decode("utf-8").strip("'").strip('"')
                            elif pair_child.type in ("true", "false"):
                                value = pair_child.text.decode("utf-8") == "true"
                        
                        if name == "name":
                            column_info["name"] = value
                        elif name == "nullable":
                            column_info["nullable"] = value if isinstance(value, bool) else True
                        elif name == "unique":
                            column_info["unique"] = value if isinstance(value, bool) else False
                        elif name == "length":
                            try:
                                column_info["length"] = int(value) if value else None
                            except:
                                pass
        
        return column_info if column_info["name"] else None'''

if old in content:
    content = content.replace(old, new)
    print('Fixed _extract_column_info')
else:
    print('Old not found')

with open('app/parsers/java_treesitter_parser.py', 'w') as f:
    f.write(content)

print('Done')