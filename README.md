# Smart Stitching — Flask tailor booking storefront

A mobile-friendly starter storefront with registration, login, product catalogue, cart, checkout with a preferred fitting/pickup slot, order history and order detail pages.

## 1. Run locally (Windows 10/11)

1. Install Python 3.10 or newer from https://www.python.org/downloads/.
2. Extract this ZIP and open the `smart_stitching` folder in VS Code.
3. Open Terminal in that folder.
4. Create a virtual environment:

   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   ```

5. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

6. Set a session secret for this terminal:

   ```powershell
   $env:SECRET_KEY = "replace-this-with-a-long-random-secret"
   ```

7. Start the website:

   ```powershell
   python app.py
   ```

8. Open http://127.0.0.1:5000 in your browser. Register a user, log in, add products to cart, and place a test order.

The SQLite database (`smart_stitching.db`) is created automatically on first run.

## 2. Project structure

```text
smart_stitching/
├── app.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
└── templates/
    ├── home.html
    ├── products.html
    ├── register.html
    ├── login.html
    ├── cart.html
    ├── checkout.html
    ├── orders.html
    ├── order_detail.html
    └── error.html
```

All Python backend routes and database logic are in `app.py`. Each HTML page contains its own internal `<style>` block and JavaScript.

## 3. AWS deployment preparation

### EC2
- Launch an Ubuntu EC2 instance and allow inbound TCP 22 (restricted to your IP) and TCP 80/443 through a reverse proxy.
- Install Python, create a virtual environment, upload the project, and run `pip install -r requirements.txt`.
- Run with Gunicorn, for example: `gunicorn --workers 2 --bind 127.0.0.1:8000 app:app`.
- Put Nginx in front of Gunicorn and configure HTTPS with a valid certificate.
- Set `SECRET_KEY` as a strong secret in the EC2 environment; set `COOKIE_SECURE=true` after HTTPS is enabled.
- For production, use a persistent database such as DynamoDB or managed relational storage rather than instance-local SQLite.

### DynamoDB
- Create a table named `SmartStitchingOrders` with partition key `order_id` (String).
- Attach an EC2 IAM instance role with only `dynamodb:PutItem` permission for that table.
- Set `DYNAMODB_TABLE=SmartStitchingOrders` and `AWS_REGION=ap-south-1`.
- `app.py` writes a compact order record to DynamoDB when the table setting and boto3 are available.

### SNS
- Create an SNS topic for order notifications and subscribe an email address; confirm the subscription.
- Add `sns:Publish` permission for that topic ARN to the EC2 IAM role.
- Set `SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:ACCOUNT_ID:TOPIC_NAME`.
- On successful checkout, the app attempts to publish an order notification.

### IAM
Prefer an EC2 instance profile/role over storing AWS access keys in source code or `.env`. Grant only the required actions and exact resource ARNs. Do not use administrator permissions for the application.

## 4. Important production notes

- Passwords are stored using Werkzeug's secure password hashing helpers; plaintext passwords are never stored.
- POST forms use a session-bound CSRF token. Session cookies are HTTP-only and SameSite=Lax.
- Set a strong random `SECRET_KEY`; never deploy with the development fallback.
- Add HTTPS, rate limiting, input validation, backups, monitoring, and a production database before real customers use the site.
- The current checkout is a demo order flow; it does not process online payments or collect body measurements yet. Add a measurement form and payment provider only when those requirements are defined.
- AWS integration is optional. The website still runs locally without AWS credentials or AWS resources.
