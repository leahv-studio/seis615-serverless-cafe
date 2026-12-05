# Café Serverless

A serverless rebuild of the original AWS Café PHP web application.  
The app lets customers browse a menu, place orders, and view order history.

---

## What it does

The original café ran on an EC2 instance with Apache, PHP, and MySQL.  
This version replaces all of that with three managed AWS services:

| Original | Serverless replacement |
|---|---|
| Apache + PHP files | One Python Lambda function |
| MySQL database | Two DynamoDB tables |
| EC2 URL | API Gateway HTTP API URL |

Every HTTP request hits the same API Gateway URL. API Gateway forwards it to the Lambda function, which looks at the path (`/`, `/menu`, `/order`, `/history`, `/images/…`), does the DynamoDB work, and returns an HTML page. No server to manage, no MySQL to maintain.

---

## Architecture

```
Browser
  │
  ▼
API Gateway HTTP API  (us-east-1)
  │  $default route — catches every path
  ▼
Lambda Function  (newest Python runtime)
  │
  ├── GET  /               → Home page
  ├── GET  /menu           → Menu page  ──► DynamoDB Scan (products table)
  ├── POST /order          → Place order ──► DynamoDB PutItem (orders table)
  ├── GET  /history        → Order history ──► DynamoDB Scan (orders table)
  └── GET  /images/{file}  → Serve image from deployment package
```

**DynamoDB — Products table**  
Partition key: `id` (Number)  
One item per product. Loaded with `aws dynamodb batch-write-item --request-file products.json`.

**DynamoDB — Orders table**  
Partition key: `order_id` (String, UUID)  
Each order is one item containing a list of line items. No sort key needed.

**Order numbers** are epoch-millisecond timestamps (e.g. `1734220800123`).  
They are unique across concurrent Lambda invocations, sort chronologically, and need no auto-increment counter.

---

## File list

| File | Purpose |
|---|---|
| `lambda_function.py` | The Lambda handler — the entire backend |
| `products.json` | 9 products formatted for `aws dynamodb batch-write-item` |
| `lambda-policy.json` | Least-privilege IAM policy to attach to the Lambda execution role |
| `build.sh` | Builds `build/cafe-app.zip` for upload to the Lambda console |
| `README.md` | This file |
| `reference/` | Original PHP app (read-only reference — not deployed) |

---

## Lambda configuration (set these in the console)

### Handler
```
lambda_function.lambda_handler
```

### Runtime
**Use the newest Python runtime available in the Lambda console.**  
The code uses only the standard library and boto3, both of which are included in every Lambda Python runtime. Any version Python 3.9 or later works; pick the highest number shown in the console.

### Memory
**256 MB** — the function is lightweight but image serving benefits from a bit of headroom.

### Timeout
**10 seconds** — DynamoDB calls are fast, but allow buffer for cold starts and image reads.

### Environment variables

| Variable | Description | Example value |
|---|---|---|
| `PRODUCTS_TABLE` | DynamoDB products table name | `cafe-products` |
| `ORDERS_TABLE` | DynamoDB orders table name | `cafe-orders` |
| `CURRENCY` | Symbol shown before prices | `$` |
| `TIME_ZONE` | IANA timezone for order timestamps | `America/New_York` |
| `SHOW_SERVER_INFO` | Show Lambda context box on every page | `true` |

---

## IAM execution role

The execution role needs two managed policies:

1. **AWSLambdaBasicExecutionRole** — attach this AWS-managed policy in the console. It covers CloudWatch Logs (creating log groups, streams, and writing log entries).

2. **lambda-policy.json** — attach this as an inline policy. It covers only DynamoDB:
   - `dynamodb:Scan` on `cafe-products` — the menu page reads every product.
   - `dynamodb:PutItem` and `dynamodb:Scan` on `cafe-orders` — placing an order writes one item; order history reads all of them.

---

## Loading the product data

After creating the DynamoDB products table run:

```bash
aws dynamodb batch-write-item \
    --request-items file://products.json \
    --region us-east-1
```

---

## Building the deployment package

Run from the `cafe-serverless/` directory:

```bash
bash build.sh
```

This creates `build/cafe-app.zip` containing:
- `lambda_function.py`
- `images/` (all 13 café images)

Upload `build/cafe-app.zip` when creating or updating the Lambda function.

---

## Notes

- **Images** are bundled inside the zip so no S3 bucket is needed. The function reads them from `/var/task/images/` and returns them as base64-encoded binary responses. API Gateway HTTP API supports this natively.
- **Order history** uses a DynamoDB `Scan`, which reads every item in the table. For an assignment this is fine; at production scale you would use a GSI or query pattern.
- **Timezone data**: `zoneinfo` is part of the Python standard library, but the actual timezone data files (e.g. `America/New_York`) come from the host OS. Current Lambda runtimes on Amazon Linux 2023 include them. If timestamps appear in UTC, your runtime may be missing the data files — add the `tzdata` PyPI package via a Lambda layer to fix it.

---

*Assignment 8 — December 2026*  
*Architecture: us-east-1*
