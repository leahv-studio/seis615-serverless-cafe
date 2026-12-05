"""
Café Serverless - Lambda Function
===================================
This single file is the entire backend of the café web app.

How it works:
  - API Gateway receives every HTTP request and forwards it here as a Python
    dictionary called 'event'.
  - We look at event['rawPath'] (the URL path, e.g. '/menu') and
    event['requestContext']['http']['method'] (GET or POST) to decide which
    page to render.
  - We build an HTML string and return it.  API Gateway sends that HTML to
    the browser.

For images we return raw binary data (base64-encoded) instead of HTML.

DynamoDB table names come from environment variables so the same code works
regardless of what you name the tables in the console.
"""

import os
import json
import base64
import uuid
import time
import datetime
import urllib.parse
import boto3
from decimal import Decimal
from boto3.dynamodb.conditions import Key

# ---------------------------------------------------------------------------
# Configuration - read from Lambda environment variables
# ---------------------------------------------------------------------------

# DynamoDB table names (set these in the Lambda console)
PRODUCTS_TABLE = os.environ.get("PRODUCTS_TABLE", "cafe-products")
ORDERS_TABLE   = os.environ.get("ORDERS_TABLE",   "cafe-orders")

# Currency symbol shown before every price
CURRENCY = os.environ.get("CURRENCY", "$")

# IANA timezone name used to format order timestamps
TIME_ZONE = os.environ.get("TIME_ZONE", "America/New_York")

# Set to "true" to show the Lambda context info box at the top of every page
SHOW_SERVER_INFO = os.environ.get("SHOW_SERVER_INFO", "true").lower() == "true"

# ---------------------------------------------------------------------------
# DynamoDB resource - created once per container, reused across warm invocations
# ---------------------------------------------------------------------------
dynamodb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "us-east-1"))
products_table = dynamodb.Table(PRODUCTS_TABLE)
orders_table   = dynamodb.Table(ORDERS_TABLE)

# ---------------------------------------------------------------------------
# Path to images bundled inside the Lambda deployment zip
# ---------------------------------------------------------------------------
# __file__ is /var/task/lambda_function.py inside Lambda, so the images
# folder is /var/task/images/
IMAGES_DIR = os.path.join(os.path.dirname(__file__), "images")

# Map file extensions to MIME (content) types so the browser knows how to
# display each file
MIME_TYPES = {
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".gif":  "image/gif",
    ".svg":  "image/svg+xml",
}


# ===========================================================================
# ENTRY POINT
# ===========================================================================

def lambda_handler(event, context):
    """
    AWS calls this function for every HTTP request.

    'event'   - dictionary describing the HTTP request (path, method, body…)
    'context' - object with Lambda metadata (function name, memory, request ID)

    We return a dictionary that API Gateway turns into an HTTP response.
    Keys:
      statusCode  - HTTP status (200 = OK, 404 = Not Found, etc.)
      headers     - dictionary of HTTP headers
      body        - the response body (HTML text or base64 image data)
      isBase64Encoded - True only when returning binary image data
    """

    # Get the URL path, defaulting to "/" if missing
    path   = event.get("rawPath", "/")
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")

    # Route the request to the correct page handler
    if path == "/" or path == "/index":
        return page_home(context)

    elif path == "/menu":
        return page_menu(context)

    elif path == "/order" and method == "POST":
        return page_process_order(event, context)

    elif path == "/history":
        return page_order_history(context)

    elif path.startswith("/images/"):
        # Strip the leading "/images/" to get just the filename
        filename = path[len("/images/"):]
        return serve_image(filename)

    else:
        # Return a simple 404 for any unknown path
        return html_response(404, render_page(
            "Not Found",
            "<p class='center'>Page not found.</p>",
            context
        ))


# ===========================================================================
# PAGE HANDLERS
# Each function builds the HTML for one page and returns an API Gateway
# response dictionary.
# ===========================================================================

def page_home(context):
    """Renders the home page - matches index.php."""
    body = """
    <div id="mainContent">
      <div id="mainPictures" class="center">
        <table>
          <tr>
            <td><img src="/images/Coffee-and-Pastries.jpg" height="auto" width="490"></td>
            <td><img src="/images/Cake-Vitrine.jpg"        height="auto" width="450"></td>
          </tr>
        </table>
        <hr>
        <p>Our caf&eacute; offers an assortment of delicious and delectable pastries and
           coffees that will put a smile on your face. From cookies to croissants, tarts
           and cakes, each treat is especially prepared to excite your tastebuds and
           brighten your day!</p>
        <br>
        <table>
          <tr>
            <td bgcolor="aquamarine">
              <div class="cursiveText">Frank bakes a rich variety of cookies. Try them all!</div>
              <table><tr>
                <td><img src="/images/Cookies.jpg" height="auto" width="300"></td>
              </tr></table>
            </td>
            <td bgcolor="orange">
              <table><tr>
                <td><img src="/images/Cup-of-Hot-Chocolate.jpg" height="auto" width="200"></td>
                <td class="cursiveText">Tea,<br>Coffee,<br>Lattes,<br>and Hot Chocolate.<br>Yes, we have it!</td>
              </tr></table>
            </td>
            <td bgcolor="aquamarine">
              <div class="cursiveText">Our tarts are always<br/>a customer favorite!<br><br></div>
              <table><tr>
                <td><img src="/images/Strawberry-Tarts.jpg"            height="auto" width="170"></td>
                <td><img src="/images/Strawberry-Blueberry-Tarts.jpg"  height="auto" width="170"></td>
              </tr></table>
            </td>
          </tr>
        </table>
        <hr>
      </div>
    </div>

    <div id="aboutUs" class="center">
      <hr>
      <h2>About Us</h2>
      <table><tr>
        <td><img src="/images/Frank-Martha.jpg" height="auto" width="400"></td>
        <td><p>Frank and Martha have been adding sweetness to their customers&rsquo; lives
               since 2020. Frank&rsquo;s recipes have been passed down from his mother and
               use simple and fresh ingredients to produce delightful flavors. Both of them
               will personally greet you with a welcoming smile when you visit!</p></td>
      </tr></table>
      <hr>
    </div>

    <div id="contactUs" align="center">
      <hr>
      <h2>Contact Us</h2>
      <table><tr>
        <td><img src="/images/Coffee-Shop.jpg" height="auto" width="120"></td>
      </tr></table>
      <p>123 Any Street<br>Any Town, USA<br><br>Tel: +1-800-555-0193</p>
      <h3>Hours</h3>
      <div>Weekdays: 6:00am &ndash; 6:00pm<br>Saturday: 7:00am &ndash; 7:00pm<br>Closed on Sundays</div>
    </div>
    """
    return html_response(200, render_page("Caf\u00e9!", body, context, active="home"))


def page_menu(context):
    """
    Renders the menu page.
    Reads all products from DynamoDB, groups them by product_group,
    and builds an HTML order form - matches menu.php.
    """

    # Fetch every item from the products table
    response = products_table.scan()
    products = response.get("Items", [])

    # Sort products: first by product_group (1=Pastries, 2=Drinks), then by id
    products.sort(key=lambda p: (int(p.get("product_group", 1)), int(p["id"])))

    if not products:
        content = "<br><p class='center'>There are no items on the menu.</p>"
        return html_response(200, render_page("Caf\u00e9 Menu", content, context, active="menu"))

    # Build the form HTML
    # The form POSTs to /order when the customer clicks Submit
    rows = []
    current_group = None
    num_items = len(products)

    for product in products:
        group_num  = int(product.get("product_group", 1))
        group_name = product.get("product_group_name", "")

        # Print a group heading whenever the group changes
        if group_num != current_group:
            rows.append(f"<hr><div class='cursiveText'><p>{group_name}</p></div>")
            current_group = group_num

        pid   = int(product["id"])
        name  = product["product_name"]
        desc  = product.get("description", "")
        price = float(product["price"])
        image = product.get("image_url", "images/default-image.jpg")
        # Prefix image paths with / so they route through Lambda
        if not image.startswith("/"):
            image = "/" + image

        # Each product card matches the card layout in the original menu.php
        rows.append(f"""
        <div class="column">
          <div class="card">
            <img src="{image}" style="width:100%">
            <div class="container">
              <h2 class="productTitle">{name}</h2>
              <p class="center">{CURRENCY}{price:.2f}</p>
              <p class="center">{desc}</p>
              <input type="hidden" name="productId[]"   value="{pid}">
              <input type="hidden" name="productName[]" value="{name}">
              <input type="hidden" name="price[]"       value="{price:.2f}">
              <div class="center">
                Quantity: <input name="quantity[]" type="number" min="0" max="15" value="0"
                                 onchange="updateTotal({pid}, this.value, {price:.2f})">
              </div>
              <br>
            </div>
          </div>
        </div>
        """)

    # JavaScript to keep a running total and validate before submit
    # (copied from menu.php and adapted to use /order as the action)
    form_content = f"""
    <form id="orderForm" action="/order" method="post" onsubmit="return validateOrder()">
      {''.join(rows)}
      <div>
        <p class="center">Order Total: {CURRENCY}<span id="orderTotal">0.00</span></p>
      </div>
      <br>
      <input type="Submit" value="Submit Order" class="button">
      <br><br>
      <input type="Reset"  value="Reset Order"  class="button" onclick="resetForm()">
    </form>

    <script>
      var itemTotals = new Array({num_items});
      for (var i = 0; i < itemTotals.length; i++) {{ itemTotals[i] = 0.00; }}

      function calculateOrderTotal() {{
        var t = 0.00;
        for (var i = 0; i < itemTotals.length; i++) {{ t += itemTotals[i]; }}
        return t;
      }}

      function resetForm() {{
        document.getElementById("orderForm").reset();
        document.getElementById("orderTotal").innerHTML = "0.00";
        for (var i = 0; i < itemTotals.length; i++) {{ itemTotals[i] = 0.00; }}
      }}

      function updateTotal(itemNo, quantity, price) {{
        itemTotals[itemNo] = quantity * price;
        document.getElementById("orderTotal").innerHTML = calculateOrderTotal().toFixed(2);
      }}

      function validateOrder() {{
        if (calculateOrderTotal() <= 0.0) {{
          alert('Please select at least one item to buy.');
          return false;
        }}
      }}
    </script>
    """

    return html_response(200, render_page("Caf\u00e9 Menu", form_content, context, active="menu"))


def page_process_order(event, context):
    """
    Handles the form POST from the menu page.
    Reads the submitted quantities, calculates totals, writes one order
    document to DynamoDB, and shows the confirmation - matches processOrder.php.

    DynamoDB order document structure:
      order_id     (String, UUID)   - partition key, used internally
      order_number (String)         - human-readable, epoch-ms as string
      order_date   (String)         - e.g. "2024-12-15"
      order_time   (String)         - e.g. "14:32:07"
      total_amount (Decimal)        - total cost of the order
      items        (List)           - each item: name, price, quantity, amount
    """

    # Parse the URL-encoded form body that the browser sent
    # e.g. "productId[]=1&productId[]=2&quantity[]=2&quantity[]=0"
    body_raw = event.get("body", "") or ""

    # API Gateway may base64-encode the body for binary-safe transport
    if event.get("isBase64Encoded", False):
        body_raw = base64.b64decode(body_raw).decode("utf-8")

    # urllib.parse.parse_qs turns the query string into a dict of lists
    # e.g. {"productId[]": ["1","2"], "quantity[]": ["2","0"]}
    form = urllib.parse.parse_qs(body_raw, keep_blank_values=True)

    product_ids   = form.get("productId[]",   [])
    product_names = form.get("productName[]", [])
    prices        = form.get("price[]",       [])
    quantities    = form.get("quantity[]",    [])

    # Build a list of items where the customer ordered at least 1
    ordered_items = []
    total_amount  = Decimal("0.00")

    for i in range(len(product_ids)):
        qty = int(quantities[i]) if i < len(quantities) else 0
        if qty > 0:
            price  = Decimal(prices[i])
            amount = price * qty
            total_amount += amount
            ordered_items.append({
                "product_id":   int(product_ids[i]),
                "product_name": product_names[i] if i < len(product_names) else "",
                "price":        price,
                "quantity":     qty,
                "amount":       amount,
            })

    # If somehow the total is zero (someone bypassed JavaScript), redirect home
    if total_amount == 0:
        return html_response(302, "", headers={"Location": "/menu"})

    # Generate a unique order ID (UUID) and a human-readable order number
    # (milliseconds since epoch, padded to 13 digits)
    order_id     = str(uuid.uuid4())
    order_number = str(int(time.time() * 1000))  # e.g. "1734220800123"

    # Get the current date and time in the configured timezone
    # We use the UTC offset approach because Lambda has no pytz
    order_date, order_time = get_local_datetime()

    # Write the order to DynamoDB as one item
    # DynamoDB doesn't support Python float - use Decimal for all numbers
    orders_table.put_item(Item={
        "order_id":     order_id,
        "order_number": order_number,
        "order_date":   order_date,
        "order_time":   order_time,
        "total_amount": total_amount,
        "items": [
            {
                "product_id":   item["product_id"],
                "product_name": item["product_name"],
                "price":        item["price"],
                "quantity":     item["quantity"],
                "amount":       item["amount"],
            }
            for item in ordered_items
        ],
    })

    # Build the confirmation table rows
    item_rows = "".join(
        f"<tr>"
        f"<td align='center'>{item['product_name']}</td>"
        f"<td align='center'>{CURRENCY}{float(item['price']):.2f}</td>"
        f"<td align='center'>{item['quantity']}</td>"
        f"<td align='center'>{CURRENCY}{float(item['amount']):.2f}</td>"
        f"</tr>"
        for item in ordered_items
    )

    content = f"""
    <p class="center">Thank you for your order! It will be available for pickup
       within 15 minutes. Your order number and details are shown below.</p>
    <div>
      <p>
        <b>Order Number: {order_number}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
           Date: {order_date}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
           Time: {order_time}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
           Total Amount: {CURRENCY}{float(total_amount):.2f}</b>
      </p>
      <table style="width:80%">
        <tr>
          <th>Item</th><th>Price</th><th>Quantity</th><th>Amount</th>
        </tr>
        {item_rows}
      </table>
    </div>
    """

    return html_response(200, render_page("Caf\u00e9 Order Confirmation", content, context))


def page_order_history(context):
    """
    Shows all past orders, newest first - matches orderHistory.php.
    Reads every item from the orders table with a Scan, then sorts by
    order_number descending (order_number is an epoch-ms string, so
    lexicographic sort gives the correct chronological order).
    """

    response = orders_table.scan()
    orders   = response.get("Items", [])

    if not orders:
        content = "<p class='center'>You have no orders at this time.</p>"
        return html_response(200, render_page("Caf\u00e9 Order History", content, context, active="history"))

    # Sort newest order first (order_number is epoch-ms, larger = newer)
    orders.sort(key=lambda o: o.get("order_number", "0"), reverse=True)

    rows = []
    for order in orders:
        num   = order.get("order_number", "?")
        date  = order.get("order_date",   "?")
        time_ = order.get("order_time",   "?")
        total = float(order.get("total_amount", 0))
        items = order.get("items", [])

        # Order header
        rows.append(f"""
        <div>
          <p><b>Order Number: {num}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
                Date: {date}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
                Time: {time_}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
                Total Amount: {CURRENCY}{total:.2f}</b></p>
          <table style="width:80%">
            <tr><th>Item</th><th>Price</th><th>Quantity</th><th>Amount</th></tr>
        """)

        # One row per line item
        for item in items:
            iname   = item.get("product_name", "")
            iprice  = float(item.get("price",    0))
            iqty    = item.get("quantity",   0)
            iamount = float(item.get("amount",   0))
            rows.append(
                f"<tr>"
                f"<td align='center'>{iname}</td>"
                f"<td align='center'>{CURRENCY}{iprice:.2f}</td>"
                f"<td align='center'>{iqty}</td>"
                f"<td align='center'>{CURRENCY}{iamount:.2f}</td>"
                f"</tr>"
            )

        rows.append("</table></div><hr>")

    content = f"""
    <hr>
    <div class="cursiveText"><p>Order History</p></div>
    {''.join(rows)}
    """

    return html_response(200, render_page("Caf\u00e9 Order History", content, context, active="history"))


def serve_image(filename):
    """
    Reads an image from the 'images/' folder bundled in the deployment zip
    and returns it as a binary (base64-encoded) HTTP response.

    API Gateway HTTP API supports binary responses when isBase64Encoded is True.
    """
    # Sanitize: reject any path that tries to escape the images folder
    # (e.g. "../lambda_function.py")
    if ".." in filename or filename.startswith("/"):
        return {"statusCode": 400, "body": "Bad request"}

    filepath = os.path.join(IMAGES_DIR, filename)

    if not os.path.isfile(filepath):
        return {"statusCode": 404, "body": f"Image not found: {filename}"}

    # Determine the MIME type from the file extension
    ext = os.path.splitext(filename)[1].lower()
    mime = MIME_TYPES.get(ext, "application/octet-stream")

    with open(filepath, "rb") as f:
        image_data = f.read()

    # API Gateway requires binary bodies to be base64-encoded strings
    return {
        "statusCode": 200,
        "headers": {"Content-Type": mime},
        "body": base64.b64encode(image_data).decode("utf-8"),
        "isBase64Encoded": True,
    }


# ===========================================================================
# HTML HELPERS
# ===========================================================================

def render_page(title, content, context, active=""):
    """
    Wraps page content in the full HTML shell: header, nav bar, footer.
    This is the equivalent of the repeated header/footer in every PHP file.

    'active' is the nav link to highlight (home / menu / history).
    'context' is the Lambda context object - used for the server info box.
    """

    # Decide which nav links get the orange "active" highlight
    def nav_class(name):
        return ' class="active"' if name == active else ""

    # Build the Lambda context info box (replaces EC2 server info box)
    server_info_html = ""
    if SHOW_SERVER_INFO and context is not None:
        fn_name    = getattr(context, "function_name",    "unknown")
        memory     = getattr(context, "memory_limit_in_mb", "unknown")
        request_id = getattr(context, "aws_request_id",   "unknown")
        region     = os.environ.get("AWS_REGION", "unknown")

        server_info_html = f"""
        <hr>
        <div class="center">
          <h3>Server Information</h3>
          <p>
            Function: {fn_name}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
            Memory: {memory} MB&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
            Request ID: {request_id}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
            Region: {region}
          </p>
        </div>
        """

    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <title>{title}</title>
  <style>
    /* ---- Reset & body (styles.css) ---- */
    html {{ box-sizing: border-box; }}
    *, *:before, *:after {{ box-sizing: inherit; }}
    body {{ width:960px; margin:0 auto; overflow:auto;
           font-family:'Lucida Grande','Lucida Sans Unicode',sans-serif; font-size:15px; }}
    .center {{ text-align:center; }}
    .mainHeader {{ font-family:"Comic Sans MS",cursive; font-size:60px;
                   line-height:66px; color:#000; text-align:center; }}
    .cursiveText {{ font-family:"Comic Sans MS",cursive; font-size:18px;
                    line-height:24px; color:#000; text-align:center; }}
    /* ---- Nav bar (styles.css) ---- */
    .topnav {{ background-color:orange; height:31px; text-align:center; }}
    .topnav a {{ color:white; text-align:center; vertical-align:middle;
                 font-size:20px; padding:0 16px; text-decoration:none; }}
    .topnav a:hover {{ background-color:#ddd; color:black; }}
    .topnav a.active {{ background-color:aquamarine; color:black; }}
    /* ---- Product cards (menu.css) ---- */
    .column {{ float:left; width:33.3%; margin-bottom:16px; padding:0 8px; }}
    @media screen and (max-width:650px) {{ .column {{ width:100%; display:block; }} }}
    .card {{ box-shadow:0 4px 8px 0 rgba(0,0,0,0.2); height:350px; line-height:20px; }}
    .container {{ padding:0 16px; }}
    .container::after, .row::after {{ content:""; clear:both; display:table; }}
    .productTitle {{ text-align:center; font-size:18px; margin-bottom:5px; }}
    p.center {{ text-align:center; margin-top:5px; margin-bottom:5px; }}
    hr {{ clear:both; }}
    /* ---- Button (menu.css) ---- */
    .button {{ border:none; outline:0; display:inline-block; padding:8px; color:white;
               background-color:gray; text-align:center; cursor:pointer; width:100%; }}
    .button:hover {{ background-color:#555; }}
    /* ---- Table ---- */
    table {{ border-collapse:collapse; width:100%; }}
    th, td {{ padding:6px 12px; }}
    th {{ background-color:#f2f2f2; }}
  </style>
</head>
<body>
  <div id="header" class="mainHeader">
    <hr>
    <div class="center">Caf&eacute;</div>
  </div>
  <br>
  {server_info_html}
  <hr>
  <div class="topnav">
    <a href="/"             {nav_class("home")}>Home</a>
    <a href="/menu"         {nav_class("menu")}>Menu</a>
    <a href="/history"      {nav_class("history")}>Order History</a>
  </div>
  <hr>

  {content}

  <br>
  <div id="Copyright" class="center">
    <h5>&copy; 2020, Amazon Web Services, Inc. or its Affiliates. All rights reserved.</h5>
  </div>
</body>
</html>"""


def html_response(status_code, body, headers=None):
    """
    Builds the response dictionary that API Gateway expects.
    'body' should be an HTML string.
    """
    response_headers = {"Content-Type": "text/html; charset=utf-8"}
    if headers:
        response_headers.update(headers)
    return {
        "statusCode": status_code,
        "headers":    response_headers,
        "body":       body,
    }


# ===========================================================================
# UTILITY
# ===========================================================================

def get_local_datetime():
    """
    Returns (date_string, time_string) in the configured TIME_ZONE.

    'zoneinfo' is part of the Python standard library since Python 3.9, so
    the import itself always works on any current Lambda runtime.  However,
    the actual timezone data files (e.g. America/New_York) live on the host
    operating system under /usr/share/zoneinfo.  Whether those files exist
    depends on the Lambda runtime image: newer Amazon Linux 2023 runtimes
    include them, but it is not guaranteed.

    If ZoneInfo raises ZoneInfoNotFoundError (the data file is missing) or
    any other error, we fall back to UTC rather than crashing.  An order
    timestamped in UTC is better than no order at all.  The README tells you
    to set TIME_ZONE to a valid IANA name; if the runtime lacks the data
    files you will see UTC timestamps and can add the 'tzdata' package via a
    Lambda layer to fix it.
    """
    try:
        from zoneinfo import ZoneInfo
        tz  = ZoneInfo(TIME_ZONE)   # raises ZoneInfoNotFoundError if data missing
        now = datetime.datetime.now(tz)
    except Exception:
        # Fall back to UTC.  This handles both an unrecognised timezone name
        # and a runtime that lacks the /usr/share/zoneinfo data files.
        now = datetime.datetime.now(datetime.timezone.utc)

    return now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")
