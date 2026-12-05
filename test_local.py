"""
test_local.py — Local tests for lambda_function.py
====================================================
Runs without AWS credentials by replacing the DynamoDB tables with
simple in-memory dictionaries that behave like the real thing.

Run from the cafe-serverless/ directory:
    python test_local.py
"""

import os
import sys
import json
import base64
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Point environment variables at fake table names before importing the module
# ---------------------------------------------------------------------------
os.environ["PRODUCTS_TABLE"]  = "test-products"
os.environ["ORDERS_TABLE"]    = "test-orders"
os.environ["CURRENCY"]        = "$"
os.environ["TIME_ZONE"]       = "America/New_York"
os.environ["SHOW_SERVER_INFO"] = "true"
os.environ["AWS_REGION"]      = "us-east-1"

# ---------------------------------------------------------------------------
# Fake in-memory DynamoDB tables
# ---------------------------------------------------------------------------
# Each class stores items in a plain Python list and implements only the
# methods the Lambda function actually calls: scan() and put_item().

class FakeProductsTable:
    """Pretends to be the DynamoDB products table."""

    def __init__(self):
        # Pre-load a few products that mirror the real SQL data
        self.items = [
            {
                "id": Decimal("1"), "product_name": "Croissant",
                "description": "Fresh, buttery and fluffy... Simply delicious!",
                "price": Decimal("1.50"), "product_group": Decimal("1"),
                "product_group_name": "Pastries",
                "image_url": "images/Croissants.jpg",
            },
            {
                "id": Decimal("2"), "product_name": "Donut",
                "description": "We have more than half-a-dozen flavors!",
                "price": Decimal("1.00"), "product_group": Decimal("1"),
                "product_group_name": "Pastries",
                "image_url": "images/Donuts.jpg",
            },
            {
                "id": Decimal("7"), "product_name": "Coffee",
                "description": "Freshly-ground black or blended Columbian coffee",
                "price": Decimal("3.00"), "product_group": Decimal("2"),
                "product_group_name": "Drinks",
                "image_url": "images/Coffee.jpg",
            },
        ]

    def scan(self):
        return {"Items": self.items}


def _check_no_floats(value, path="root"):
    """
    Recursively walk a value and raise TypeError if any number is a plain
    Python float.  Real DynamoDB rejects floats with:
      TypeError: Float types are not supported. Use Decimal types instead.
    Mirroring that here lets the tests catch any accidental float that slips
    into a put_item() call.
    """
    if isinstance(value, float):
        raise TypeError(
            f"Float types are not supported. Use Decimal types instead. "
            f"(found float at {path})"
        )
    elif isinstance(value, dict):
        for k, v in value.items():
            _check_no_floats(v, path=f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _check_no_floats(v, path=f"{path}[{i}]")


class FakeOrdersTable:
    """
    Pretends to be the DynamoDB orders table.
    put_item() raises TypeError on any Python float, matching real DynamoDB
    behaviour, so tests will catch any accidental float in the Lambda code.
    """

    def __init__(self):
        self.items = []  # starts empty

    def put_item(self, Item):
        """
        Store the order dict, but first check every value for plain floats.
        Real DynamoDB raises TypeError if you pass a float; we do the same so
        a test failure here means 'fix the Lambda code to use Decimal'.
        """
        _check_no_floats(Item)
        self.items.append(Item)

    def scan(self):
        return {"Items": self.items}


# ---------------------------------------------------------------------------
# Fake Lambda context object
# ---------------------------------------------------------------------------
class FakeContext:
    function_name       = "cafe-app"
    memory_limit_in_mb  = 256
    aws_request_id      = "test-request-id-1234"


# ---------------------------------------------------------------------------
# Patch boto3 BEFORE importing the Lambda module so the module never
# tries to connect to real AWS.
# ---------------------------------------------------------------------------
fake_products = FakeProductsTable()
fake_orders   = FakeOrdersTable()

# boto3.resource() normally returns a ServiceResource; we return a mock
# whose .Table() method returns our fake tables
fake_dynamodb = MagicMock()
fake_dynamodb.Table.side_effect = lambda name: (
    fake_products if "product" in name else fake_orders
)

# Apply the patch before the import so the module-level `dynamodb` variable
# gets our fake instead of a real client
with patch("boto3.resource", return_value=fake_dynamodb):
    import importlib
    import lambda_function
    # Re-inject the fake tables into the already-imported module
    lambda_function.products_table = fake_products
    lambda_function.orders_table   = fake_orders


# ---------------------------------------------------------------------------
# Helper: build a minimal API Gateway HTTP API event
# ---------------------------------------------------------------------------
def make_event(method="GET", path="/", body="", base64_encoded=False):
    return {
        "rawPath": path,
        "requestContext": {
            "http": {"method": method}
        },
        "body": body,
        "isBase64Encoded": base64_encoded,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestLambdaHandler(unittest.TestCase):

    ctx = FakeContext()

    # ---- Home page ---------------------------------------------------------

    def test_home_page_status(self):
        """GET / should return 200."""
        response = lambda_function.lambda_handler(make_event("GET", "/"), self.ctx)
        self.assertEqual(response["statusCode"], 200,
                         "Home page should return HTTP 200")

    def test_home_page_has_cafe_heading(self):
        """Home page body should contain the Café heading."""
        response = lambda_function.lambda_handler(make_event("GET", "/"), self.ctx)
        self.assertIn("Caf", response["body"],
                      "Home page should contain 'Caf' (from Café)")

    def test_home_page_has_server_info(self):
        """With SHOW_SERVER_INFO=true, the body should include the Lambda context box."""
        response = lambda_function.lambda_handler(make_event("GET", "/"), self.ctx)
        self.assertIn("cafe-app", response["body"],
                      "Server info box should show the function name")
        self.assertIn("test-request-id-1234", response["body"],
                      "Server info box should show the request ID")

    def test_home_page_nav_links(self):
        """Home page should have nav links to /menu and /history."""
        response = lambda_function.lambda_handler(make_event("GET", "/"), self.ctx)
        self.assertIn('href="/menu"',    response["body"])
        self.assertIn('href="/history"', response["body"])

    # ---- Menu page ---------------------------------------------------------

    def test_menu_page_status(self):
        """GET /menu should return 200."""
        response = lambda_function.lambda_handler(make_event("GET", "/menu"), self.ctx)
        self.assertEqual(response["statusCode"], 200)

    def test_menu_page_has_products(self):
        """Menu page should list all three fake products."""
        response = lambda_function.lambda_handler(make_event("GET", "/menu"), self.ctx)
        body = response["body"]
        self.assertIn("Croissant", body, "Menu should contain Croissant")
        self.assertIn("Donut",     body, "Menu should contain Donut")
        self.assertIn("Coffee",    body, "Menu should contain Coffee")

    def test_menu_page_has_group_headings(self):
        """Menu page should show Pastries and Drinks group headings."""
        response = lambda_function.lambda_handler(make_event("GET", "/menu"), self.ctx)
        body = response["body"]
        self.assertIn("Pastries", body)
        self.assertIn("Drinks",   body)

    def test_menu_page_has_prices(self):
        """Menu page should show prices with the currency symbol."""
        response = lambda_function.lambda_handler(make_event("GET", "/menu"), self.ctx)
        body = response["body"]
        self.assertIn("$1.50", body, "Should show Croissant price")
        self.assertIn("$3.00", body, "Should show Coffee price")

    def test_menu_page_has_order_form(self):
        """Menu page should contain a form that POSTs to /order."""
        response = lambda_function.lambda_handler(make_event("GET", "/menu"), self.ctx)
        self.assertIn('action="/order"', response["body"])
        self.assertIn('method="post"',   response["body"])

    def test_menu_active_nav(self):
        """Menu nav link should have class='active'."""
        response = lambda_function.lambda_handler(make_event("GET", "/menu"), self.ctx)
        self.assertIn('class="active"', response["body"])

    # ---- Place order (POST /order) -----------------------------------------

    def _post_order(self, quantities):
        """
        Helper: build the URL-encoded form body and POST it.
        quantities is a list like [2, 0, 1] matching the 3 fake products.
        """
        products = fake_products.items
        parts = []
        for i, product in enumerate(products):
            pid   = int(product["id"])
            name  = product["product_name"]
            price = float(product["price"])
            qty   = quantities[i] if i < len(quantities) else 0
            parts.append(f"productId%5B%5D={pid}")          # productId[]
            parts.append(f"productName%5B%5D={name.replace(' ', '+')}")  # productName[]
            parts.append(f"price%5B%5D={price:.2f}")         # price[]
            parts.append(f"quantity%5B%5D={qty}")            # quantity[]
        return "&".join(parts)

    def test_order_confirmation_status(self):
        """POST /order with valid items should return 200."""
        body = self._post_order([2, 0, 1])  # 2 croissants, 0 donuts, 1 coffee
        response = lambda_function.lambda_handler(
            make_event("POST", "/order", body), self.ctx
        )
        self.assertEqual(response["statusCode"], 200,
                         "Order confirmation should return HTTP 200")

    def test_order_confirmation_content(self):
        """Order confirmation should mention the products that were ordered."""
        # Clear orders so this test is isolated
        fake_orders.items.clear()
        body = self._post_order([1, 0, 0])  # 1 croissant
        response = lambda_function.lambda_handler(
            make_event("POST", "/order", body), self.ctx
        )
        html = response["body"]
        self.assertIn("Croissant", html, "Confirmation should mention ordered product")
        self.assertIn("Thank you", html, "Confirmation should include thank-you message")

    def test_order_saves_to_table(self):
        """Submitting an order should write exactly one item to the orders table."""
        fake_orders.items.clear()
        body = self._post_order([0, 3, 0])  # 3 donuts
        lambda_function.lambda_handler(make_event("POST", "/order", body), self.ctx)
        self.assertEqual(len(fake_orders.items), 1,
                         "One order should have been saved to DynamoDB")

    def test_order_total_calculation(self):
        """Order total should equal price × quantity for each item."""
        fake_orders.items.clear()
        # 2 croissants ($1.50) + 1 coffee ($3.00) = $6.00
        body = self._post_order([2, 0, 1])
        lambda_function.lambda_handler(make_event("POST", "/order", body), self.ctx)
        saved_order = fake_orders.items[0]
        self.assertEqual(float(saved_order["total_amount"]), 6.00,
                         "Order total should be 2×$1.50 + 1×$3.00 = $6.00")

    def test_order_has_order_number(self):
        """Saved order should have an order_number and order_id."""
        fake_orders.items.clear()
        body = self._post_order([1, 0, 0])
        lambda_function.lambda_handler(make_event("POST", "/order", body), self.ctx)
        saved = fake_orders.items[0]
        self.assertIn("order_id",     saved)
        self.assertIn("order_number", saved)
        # order_number is epoch-ms: should be a 13-digit string
        self.assertEqual(len(saved["order_number"]), 13,
                         "order_number should be a 13-digit epoch-ms string")

    def test_order_zero_total_redirects(self):
        """POSTing all zeros should redirect to /menu (not crash)."""
        body = self._post_order([0, 0, 0])
        response = lambda_function.lambda_handler(
            make_event("POST", "/order", body), self.ctx
        )
        self.assertEqual(response["statusCode"], 302,
                         "Zero-total order should redirect (302)")

    # ---- Order history -----------------------------------------------------

    def test_history_empty(self):
        """Order history should show a 'no orders' message when table is empty."""
        fake_orders.items.clear()
        response = lambda_function.lambda_handler(make_event("GET", "/history"), self.ctx)
        self.assertEqual(response["statusCode"], 200)
        self.assertIn("no orders", response["body"].lower(),
                      "Empty history should say there are no orders")

    def test_history_shows_orders(self):
        """Order history should list orders that have been placed."""
        fake_orders.items.clear()
        # Place two orders
        body1 = self._post_order([1, 0, 0])
        body2 = self._post_order([0, 2, 0])
        lambda_function.lambda_handler(make_event("POST", "/order", body1), self.ctx)
        lambda_function.lambda_handler(make_event("POST", "/order", body2), self.ctx)

        response = lambda_function.lambda_handler(make_event("GET", "/history"), self.ctx)
        html = response["body"]
        self.assertIn("Croissant", html, "History should show first order's product")
        self.assertIn("Donut",     html, "History should show second order's product")

    def test_history_active_nav(self):
        """Order History nav link should have class='active'."""
        response = lambda_function.lambda_handler(make_event("GET", "/history"), self.ctx)
        self.assertIn('class="active"', response["body"])

    # ---- Image serving -----------------------------------------------------

    def test_image_not_found(self):
        """Requesting a non-existent image should return 404."""
        response = lambda_function.lambda_handler(
            make_event("GET", "/images/does-not-exist.jpg"), self.ctx
        )
        self.assertEqual(response["statusCode"], 404,
                         "Missing image should return 404")

    def test_image_path_traversal_blocked(self):
        """Path traversal attempts (../) should return 400."""
        response = lambda_function.lambda_handler(
            make_event("GET", "/images/../lambda_function.py"), self.ctx
        )
        self.assertEqual(response["statusCode"], 400,
                         "Path traversal should be blocked with 400")

    def test_image_served_if_present(self):
        """A real image file should be returned as base64-encoded binary."""
        # Only run this test if the images folder exists next to this script
        images_dir = os.path.join(os.path.dirname(__file__), "reference", "cafe", "images")
        test_image = os.path.join(images_dir, "Croissants.jpg")

        if not os.path.isfile(test_image):
            self.skipTest("Reference images not present — skipping binary image test")

        # Temporarily point the module at the reference images folder
        original = lambda_function.IMAGES_DIR
        lambda_function.IMAGES_DIR = images_dir

        try:
            response = lambda_function.lambda_handler(
                make_event("GET", "/images/Croissants.jpg"), self.ctx
            )
            self.assertEqual(response["statusCode"], 200)
            self.assertTrue(response.get("isBase64Encoded", False),
                            "Image response should have isBase64Encoded=True")
            self.assertIn("image/jpeg", response["headers"].get("Content-Type", ""))
        finally:
            lambda_function.IMAGES_DIR = original

    # ---- 404 ---------------------------------------------------------------

    def test_unknown_path_returns_404(self):
        """An unknown path should return 404."""
        response = lambda_function.lambda_handler(
            make_event("GET", "/unknown-page"), self.ctx
        )
        self.assertEqual(response["statusCode"], 404)

    def test_404_body_contains_not_found(self):
        """404 page body should say 'not found'."""
        response = lambda_function.lambda_handler(
            make_event("GET", "/no-such-page"), self.ctx
        )
        self.assertIn("not found", response["body"].lower())

    # ---- HTML structure checks ---------------------------------------------

    def test_all_pages_have_copyright(self):
        """Every page should include the copyright footer."""
        for path in ["/", "/menu", "/history"]:
            response = lambda_function.lambda_handler(make_event("GET", path), self.ctx)
            self.assertIn("Amazon Web Services", response["body"],
                          f"{path} should contain copyright notice")

    def test_content_type_header(self):
        """HTML pages should return Content-Type: text/html."""
        response = lambda_function.lambda_handler(make_event("GET", "/"), self.ctx)
        ct = response.get("headers", {}).get("Content-Type", "")
        self.assertIn("text/html", ct,
                      "Content-Type header should be text/html")

    # ---- base64-encoded POST body ------------------------------------------

    def test_order_base64_encoded_body(self):
        """
        API Gateway sometimes base64-encodes the POST body.
        The function must decode it before parsing the form fields.
        """
        fake_orders.items.clear()

        # Build a plain form body, then base64-encode it as API Gateway would
        plain_body = self._post_order([2, 0, 0])   # 2 croissants
        encoded_body = base64.b64encode(plain_body.encode("utf-8")).decode("utf-8")

        response = lambda_function.lambda_handler(
            make_event("POST", "/order", encoded_body, base64_encoded=True),
            self.ctx
        )
        # Should parse successfully and return the confirmation page
        self.assertEqual(response["statusCode"], 200,
                         "Order with base64-encoded body should return 200")
        self.assertIn("Croissant", response["body"],
                      "Confirmation should mention the ordered product")
        self.assertEqual(len(fake_orders.items), 1,
                         "One order should have been saved despite base64 encoding")

    # ---- Invalid / missing timezone ----------------------------------------

    def test_invalid_timezone_falls_back_to_utc(self):
        """
        If TIME_ZONE is set to a name that zoneinfo can't find, the function
        must fall back to UTC instead of crashing, and the order must still save.
        """
        fake_orders.items.clear()
        original_tz = lambda_function.TIME_ZONE

        try:
            # Set an obviously invalid timezone name
            lambda_function.TIME_ZONE = "Not/A/Real_Zone"
            body = self._post_order([0, 1, 0])   # 1 donut
            response = lambda_function.lambda_handler(
                make_event("POST", "/order", body), self.ctx
            )
            self.assertEqual(response["statusCode"], 200,
                             "Order must succeed even with an invalid TIME_ZONE")
            self.assertEqual(len(fake_orders.items), 1,
                             "Order must be saved even with an invalid TIME_ZONE")
            # The date in the saved order should look like a real ISO date
            saved = fake_orders.items[0]
            self.assertRegex(saved["order_date"], r"^\d{4}-\d{2}-\d{2}$",
                             "order_date should be YYYY-MM-DD even when falling back to UTC")
        finally:
            lambda_function.TIME_ZONE = original_tz

    # ---- Order history sort order ------------------------------------------

    def test_history_newest_first(self):
        """
        Order history should show the most recent order first regardless of
        the order in which items come back from DynamoDB (which is not sorted).
        We inject orders with known order_numbers out of sequence and verify
        the page lists them newest-first.
        """
        fake_orders.items.clear()

        # Inject three orders with explicit order_numbers, out of sequence
        from decimal import Decimal
        fake_orders.items.extend([
            {
                "order_id": "id-b", "order_number": "1734220800200",  # middle
                "order_date": "2024-12-15", "order_time": "10:00:00",
                "total_amount": Decimal("1.00"),
                "items": [{"product_name": "Donut",     "price": Decimal("1.00"),
                           "quantity": 1, "amount": Decimal("1.00")}],
            },
            {
                "order_id": "id-a", "order_number": "1734220800100",  # oldest
                "order_date": "2024-12-15", "order_time": "09:00:00",
                "total_amount": Decimal("1.50"),
                "items": [{"product_name": "Croissant", "price": Decimal("1.50"),
                           "quantity": 1, "amount": Decimal("1.50")}],
            },
            {
                "order_id": "id-c", "order_number": "1734220800300",  # newest
                "order_date": "2024-12-15", "order_time": "11:00:00",
                "total_amount": Decimal("3.00"),
                "items": [{"product_name": "Coffee",    "price": Decimal("3.00"),
                           "quantity": 1, "amount": Decimal("3.00")}],
            },
        ])

        response = lambda_function.lambda_handler(make_event("GET", "/history"), self.ctx)
        html = response["body"]

        # Find the positions of each product name in the rendered HTML.
        # Newest order (Coffee, order_number …300) must appear before the
        # oldest (Croissant, order_number …100).
        pos_coffee    = html.find("Coffee")
        pos_donut     = html.find("Donut")
        pos_croissant = html.find("Croissant")

        self.assertGreater(pos_coffee, 0,    "Coffee (newest) should appear in history")
        self.assertGreater(pos_donut,  0,    "Donut (middle) should appear in history")
        self.assertGreater(pos_croissant, 0, "Croissant (oldest) should appear in history")

        self.assertLess(pos_coffee, pos_donut,
                        "Newest order (Coffee) should appear before middle order (Donut)")
        self.assertLess(pos_donut, pos_croissant,
                        "Middle order (Donut) should appear before oldest order (Croissant)")


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    loader  = unittest.TestLoader()
    suite   = loader.loadTestsFromTestCase(TestLambdaHandler)
    runner  = unittest.TextTestRunner(verbosity=2)
    result  = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
