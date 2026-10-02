with open('app/parsers/java_treesitter_parser.py', 'r') as f:
    content = f.read()

# Fix _extract_relationship_info to extract target entity from field type
old = '''    def _extract_relationship_info(self, annotation_node, relationship_type) -> dict | None:
        """Extract relationship info from JPA relationship annotations."""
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
                        
                        if name == "mappedBy":
                            return {
                                "type": relationship_type,
                                "mapped_by": value,
                                "target_entity": None  # Would need to infer from field type
                            }
        return None'''

new = '''    def _extract_relationship_info(self, annotation_node, relationship_type, field_type=None) -> dict | None:
        """Extract relationship info from JPA relationship annotations."""
        mapped_by = None
        target_entity = field_type
        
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
                        
                        if name == "mappedBy":
                            mapped_by = value
        
        # If no target_entity from field type, try to infer from annotation
        if not target_entity:
            for child in annotation_node.children:
                if child.type in ("argument_list", "annotation_argument_list"):
                    for arg_child in child.children:
                        if arg_child.type == "element_value_pair":
                            name = None
                            for pair_child in arg_child.children:
                                if pair_child.type == "identifier":
                                    name = pair_child.text.decode("utf-8")
                                elif pair_child.type in ("string_literal", "character_literal") and name == "targetEntity":
                                    target_entity = pair_child.text.decode("utf-8").strip("'").strip('"')
        
        if not target_entity:
            return None
        
        return {
            "type": relationship_type,
            "mapped_by": mapped_by,
            "target_entity": target_entity
        }'''

if old in content:
    content = content.replace(old, new)
    print('Fixed _extract_relationship_info')
else:
    print('Old not found')

with open('app/parsers/java_treesitter_parser.py', 'w') as f:
    f.write(content)

print('Done')