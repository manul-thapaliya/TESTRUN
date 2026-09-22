import ast


def get_full_name(node):
    """
    Convert an AST expression into a dotted name.

    Example:

        webdriver.Chrome

    becomes:

        "webdriver.Chrome"
    """

    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_full_name(node.value)

        if parent:
            return f"{parent}.{node.attr}"

        return node.attr

    return None


class PythonCompatibilityVisitor(ast.NodeVisitor):
    def __init__(self):
        self.imports = set()

        self.uses_selenium = False
        self.uses_pytest = False
        self.uses_unittest = False

        self.browsers = set()

        self.environment_variables = set()

        self.assertions_detected = 0

        self.test_functions = []

    def visit_Import(self, node):
        for alias in node.names:
            module_name = alias.name

            self.imports.add(module_name)

            if module_name.startswith("selenium"):
                self.uses_selenium = True

            if module_name == "pytest":
                self.uses_pytest = True

            if module_name == "unittest":
                self.uses_unittest = True

        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        module_name = node.module or ""

        self.imports.add(module_name)

        if module_name.startswith("selenium"):
            self.uses_selenium = True

        if module_name == "pytest":
            self.uses_pytest = True

        if module_name == "unittest":
            self.uses_unittest = True

        self.generic_visit(node)

    def visit_Call(self, node):
        function_name = get_full_name(node.func)

        if function_name:
            self.detect_browser(function_name)

            self.detect_environment_variable(
                node,
                function_name,
            )

            self.detect_unittest_assertion(
                function_name,
            )

        self.generic_visit(node)

    def visit_Subscript(self, node):
        """
        Detect:

            os.environ["ADMIN_EMAIL"]
        """

        target_name = get_full_name(node.value)

        if target_name == "os.environ":
            key = self.get_string_value(
                node.slice
            )

            if key:
                self.environment_variables.add(
                    key
                )

        self.generic_visit(node)

    def visit_Assert(self, node):
        self.assertions_detected += 1

        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        if node.name.startswith("test_"):
            self.test_functions.append(
                node.name
            )

        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        if node.name.startswith("test_"):
            self.test_functions.append(
                node.name
            )

        self.generic_visit(node)

    def detect_browser(self, function_name):
        browser_mapping = {
            "webdriver.Chrome": "chrome",
            "webdriver.Firefox": "firefox",
            "webdriver.Edge": "edge",
            "webdriver.Safari": "safari",
        }

        browser = browser_mapping.get(
            function_name
        )

        if browser:
            self.uses_selenium = True
            self.browsers.add(browser)

    def detect_environment_variable(
        self,
        node,
        function_name,
    ):
        supported_functions = {
            "os.getenv",
            "os.environ.get",
        }

        if function_name not in supported_functions:
            return

        if not node.args:
            return

        variable_name = self.get_string_value(
            node.args[0]
        )

        if variable_name:
            self.environment_variables.add(
                variable_name
            )

    def detect_unittest_assertion(
        self,
        function_name,
    ):
        """
        Detect calls such as:

            self.assertEqual(...)
            self.assertTrue(...)
            self.assertIn(...)
        """

        final_name = function_name.split(".")[-1]

        if final_name.startswith("assert"):
            self.assertions_detected += 1

    @staticmethod
    def get_string_value(node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                return node.value

        return None
    
def determine_framework(visitor):
    if visitor.uses_pytest and visitor.uses_selenium:
        return "pytest_selenium"

    if visitor.uses_unittest and visitor.uses_selenium:
        return "unittest_selenium"

    if visitor.uses_pytest:
        return "pytest"

    if visitor.uses_unittest:
        return "unittest"

    if visitor.uses_selenium:
        return "plain_selenium"

    return "plain_python"


def determine_reliability(visitor):
    if visitor.assertions_detected > 0:
        return "high"

    if visitor.uses_pytest or visitor.uses_unittest:
        return "structured"

    if visitor.uses_selenium:
        return "limited"

    return "unknown"


def analyze_python_source(source):
    try:
        tree = ast.parse(source)

    except SyntaxError as exc:
        return {
            "parse_success": False,
            "parse_error": str(exc),

            "framework": "",
            "uses_selenium": False,
            "uses_pytest": False,
            "uses_unittest": False,

            "browsers": [],
            "assertions_detected": 0,
            "environment_variables": [],
            "test_functions": [],

            "result_reliability": "unknown",
        }

    visitor = PythonCompatibilityVisitor()

    visitor.visit(tree)

    return {
        "parse_success": True,
        "parse_error": "",

        "framework": determine_framework(
            visitor
        ),

        "uses_selenium": visitor.uses_selenium,
        "uses_pytest": visitor.uses_pytest,
        "uses_unittest": visitor.uses_unittest,

        "browsers": sorted(
            visitor.browsers
        ),

        "assertions_detected": (
            visitor.assertions_detected
        ),

        "environment_variables": sorted(
            visitor.environment_variables
        ),

        "test_functions": sorted(
            visitor.test_functions
        ),

        "result_reliability": (
            determine_reliability(visitor)
        ),
    }    