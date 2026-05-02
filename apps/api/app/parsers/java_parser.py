"""
java_parser.py — Java static analysis parser for RepoBrain.

Extracts:
  - Symbols: classes, interfaces, methods (with line numbers)
  - Import edges (compile-time)
  - Call edges: method calls, constructor instantiations (runtime)
  - Event-listener edges: addActionListener, addMouseListener, etc. (event-trigger)

Design:
  - Regex-based (no external AST library required)
  - Conservative: only emits call edges for PascalCase names (local classes)
    or names that appear in import statements
  - Skips JVM stdlib classes to avoid false positives
  - Never raises — returns partial results on any error
"""

from __future__ import annotations

import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Import: import com.example.Foo;  or  import static com.example.Foo.bar;
_IMPORT_RE = re.compile(
    r"^\s*import\s+(?:static\s+)?([a-zA-Z_][a-zA-Z0-9_.]*(?:\.\*)?)\s*;",
    re.MULTILINE,
)

# Class definition: public class Foo extends Bar implements Baz
_CLASS_RE = re.compile(
    r"(?:public\s+|private\s+|protected\s+)?(?:abstract\s+|final\s+)?(?:class|interface|enum)\s+"
    r"([A-Z][a-zA-Z0-9_]*)",
    re.MULTILINE,
)

# Method definition: public void doSomething(...)
_METHOD_RE = re.compile(
    r"(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?"
    r"(?:[a-zA-Z_][a-zA-Z0-9_<>\[\],\s]*\s+)?([a-zA-Z_][a-zA-Z0-9_]*)\s*\([^)]*\)\s*"
    r"(?:throws\s+[^{]+)?\s*\{",
    re.MULTILINE,
)

# Constructor instantiation: new ClassName(...)
_NEW_RE = re.compile(r"\bnew\s+([A-Z][a-zA-Z0-9_]*)\s*\(", re.MULTILINE)

# Method call on object: someVar.methodName(  or  ClassName.staticMethod(
_METHOD_CALL_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\.\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\(",
    re.MULTILINE,
)

# Event listener registration: addActionListener, addMouseListener, etc.
_LISTENER_RE = re.compile(
    r"\.\s*(add(?:Action|Mouse|Key|Window|Item|Focus|Change|Component|Container|"
    r"Document|List|Table|Tree|Caret|Hierarchy|Input|Property|Veto)Listener)\s*\(",
    re.MULTILINE,
)

# actionPerformed / mouseClicked / etc. — event handler implementations
_EVENT_HANDLER_RE = re.compile(
    r"(?:public\s+)?(?:void\s+)?(actionPerformed|mouseClicked|mousePressed|mouseReleased|"
    r"keyPressed|keyReleased|keyTyped|windowClosed|windowOpened|itemStateChanged|"
    r"focusGained|focusLost|valueChanged|stateChanged)\s*\(",
    re.MULTILINE,
)

# JVM stdlib class names — never local files
_JVM_STDLIB_CLASSES = frozenset({
    "String", "Integer", "Long", "Double", "Float", "Boolean", "Byte", "Short",
    "Character", "Object", "Class", "Thread", "Runnable", "Exception",
    "RuntimeException", "Error", "StringBuilder", "StringBuffer",
    "ArrayList", "LinkedList", "HashMap", "HashSet", "TreeMap", "TreeSet",
    "LinkedHashMap", "LinkedHashSet", "Arrays", "Collections", "Math",
    "System", "Runtime", "Process", "ProcessBuilder",
    "File", "Path", "Paths", "Files", "InputStream", "OutputStream",
    "Reader", "Writer", "BufferedReader", "BufferedWriter", "FileReader",
    "FileWriter", "PrintWriter", "Scanner", "Random", "Date", "Calendar",
    "LocalDate", "LocalTime", "LocalDateTime", "BigDecimal", "BigInteger",
    "Optional", "Stream", "List", "Map", "Set", "Iterator",
    # Swing/AWT
    "JFrame", "JPanel", "JButton", "JLabel", "JTextField", "JPasswordField",
    "JTextArea", "JScrollPane", "JTable", "JList", "JComboBox", "JCheckBox",
    "JRadioButton", "JMenuBar", "JMenu", "JMenuItem", "JToolBar", "JDialog",
    "JOptionPane", "JFileChooser", "JColorChooser", "JTabbedPane", "JSplitPane",
    "JProgressBar", "JSlider", "JSpinner", "JTree", "JPopupMenu",
    "BorderLayout", "FlowLayout", "GridLayout", "GridBagLayout", "BoxLayout",
    "Color", "Font", "Dimension", "Point", "Rectangle", "ImageIcon",
    "ActionEvent", "MouseEvent", "KeyEvent", "WindowEvent", "ItemEvent",
    "ActionListener", "MouseListener", "KeyListener", "WindowListener",
    "ItemListener", "FocusListener", "ChangeListener",
    # JDBC
    "Connection", "Statement", "PreparedStatement", "ResultSet", "DriverManager",
    # Common exceptions
    "IllegalArgumentException", "NullPointerException", "IllegalStateException",
    "UnsupportedOperationException", "IndexOutOfBoundsException",
    # Spring (third-party, not local)
    "RestController", "Service", "Repository", "Component", "Autowired",
    "SpringApplication", "SpringBootApplication",
})

# JVM stdlib package prefixes — imports from these are never local
_JVM_STDLIB_PREFIXES = frozenset({
    "java", "javax", "jakarta", "android", "kotlin", "scala", "groovy",
    "org.w3c", "org.xml", "org.ietf", "org.omg", "sun", "jdk",
    "com.sun", "com.oracle", "org.springframework", "org.hibernate",
    "org.junit", "org.mockito", "org.slf4j", "org.apache",
    "com.google", "com.fasterxml", "io.netty",
})


class JavaParser:
    """
    Java static analysis parser.

    Produces:
    - symbols: class/interface/method definitions
    - dependencies: import (compile-time), call (runtime), event_trigger (event-driven)
    - imports_list: newline-separated import targets for fast fallback inference
    """

    language = "Java"
    SUPPORTED_EXTENSIONS = {".java"}

    def supports(self, file_path: Path) -> bool:
        return file_path.suffix.lower() == ".java"

    def parse(self, file_path: Path) -> dict:
        try:
            source = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            return {"symbols": [], "dependencies": [], "error": f"Failed to read: {exc}"}

        symbols: list[dict] = []
        dependencies: list[dict] = []
        import_targets: list[str] = []
        # Track imported simple class names for call resolution
        imported_simple_names: set[str] = set()

        # ── Imports ──────────────────────────────────────────────────────────
        for m in _IMPORT_RE.finditer(source):
            full_import = m.group(1).strip()
            top = full_import.split(".")[0].lower()
            if top in _JVM_STDLIB_PREFIXES:
                continue
            dependencies.append({
                "edge_type": "import",
                "source_ref": None,
                "target_ref": full_import,
                "graph_layer": "compile",
            })
            import_targets.append(full_import)
            # Track simple class name: "com.example.UserService" → "UserService"
            simple = full_import.split(".")[-1]
            if simple and simple != "*" and simple[0].isupper():
                imported_simple_names.add(simple)

        # ── Symbols ──────────────────────────────────────────────────────────
        for m in _CLASS_RE.finditer(source):
            name = m.group(1)
            line_no = source.count("\n", 0, m.start()) + 1
            symbols.append({
                "name": name,
                "symbol_type": "class",
                "signature": m.group(0).strip(),
                "start_line": line_no,
                "end_line": line_no,
            })

        for m in _METHOD_RE.finditer(source):
            name = m.group(1)
            # Skip constructors (PascalCase) and common false positives
            if name[0].isupper():
                continue
            if name in ("if", "for", "while", "switch", "catch", "try"):
                continue
            line_no = source.count("\n", 0, m.start()) + 1
            symbols.append({
                "name": name,
                "symbol_type": "method",
                "signature": m.group(0).strip().rstrip("{").strip(),
                "start_line": line_no,
                "end_line": line_no,
            })

        # ── Constructor instantiation edges (runtime) ─────────────────────────
        # new ClassName(...) → call edge to ClassName's file
        seen_calls: set[str] = set()
        for m in _NEW_RE.finditer(source):
            class_name = m.group(1)
            if class_name in _JVM_STDLIB_CLASSES:
                continue
            if class_name not in seen_calls:
                seen_calls.add(class_name)
                dependencies.append({
                    "edge_type": "call",
                    "source_ref": None,
                    "target_ref": class_name,
                    "graph_layer": "runtime",
                })

        # ── Method calls on imported objects (runtime) ────────────────────────
        # obj.method() where obj is an imported class name (static call)
        # or where obj is a known local variable of an imported type
        seen_method_calls: set[str] = set()
        for m in _METHOD_CALL_RE.finditer(source):
            obj = m.group(1)
            method = m.group(2)
            # Only track calls on PascalCase objects (likely class names / imported types)
            if obj[0].isupper() and obj not in _JVM_STDLIB_CLASSES:
                key = f"{obj}.{method}"
                if key not in seen_method_calls:
                    seen_method_calls.add(key)
                    dependencies.append({
                        "edge_type": "call",
                        "source_ref": obj,
                        "target_ref": method,
                        "graph_layer": "runtime",
                    })

        # ── Event listener edges (event-trigger) ─────────────────────────────
        # addActionListener(...) → marks this file as having event-driven connections
        seen_listeners: set[str] = set()
        for m in _LISTENER_RE.finditer(source):
            listener_type = m.group(1)
            if listener_type not in seen_listeners:
                seen_listeners.add(listener_type)
                dependencies.append({
                    "edge_type": "event_trigger",
                    "source_ref": None,
                    "target_ref": listener_type,
                    "graph_layer": "runtime",
                })

        # ── Event handler implementations ─────────────────────────────────────
        for m in _EVENT_HANDLER_RE.finditer(source):
            handler = m.group(1)
            dependencies.append({
                "edge_type": "event_handler",
                "source_ref": None,
                "target_ref": handler,
                "graph_layer": "runtime",
            })

        return {
            "symbols": symbols,
            "dependencies": dependencies,
            "imports_list": "\n".join(import_targets[:200]),
            "error": None,
        }
