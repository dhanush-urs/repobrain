from enum import Enum

class EntityType(str, Enum):
    INTERNAL_SYMBOL = "INTERNAL_SYMBOL"
    INTERNAL_MODULE = "INTERNAL_MODULE"
    STANDARD_LIBRARY = "STANDARD_LIBRARY"
    EXTERNAL_PACKAGE = "EXTERNAL_PACKAGE"
    EXTERNAL_FRAMEWORK = "EXTERNAL_FRAMEWORK"
    EXTERNAL_SERVICE = "EXTERNAL_SERVICE"
    DATABASE = "DATABASE"
    RUNTIME = "RUNTIME"
    BUILD_TOOL = "BUILD_TOOL"
    TESTING_FRAMEWORK = "TESTING_FRAMEWORK"
    LANGUAGE = "LANGUAGE"
    REPOSITORY_FRAMEWORK = "REPOSITORY_FRAMEWORK"
    UNKNOWN = "UNKNOWN"

class Entity:
    def __init__(self, name: str, type: EntityType, language: str = None):
        self.name = name
        self.type = type
        self.language = language
