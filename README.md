# EventHub – Event and Ticket Booking Website

A beginner-friendly Flask + MySQL starter project designed to work with the six
tables already created in your `eventhub` database.

## Features included
- Public event listing and event detail pages
- Customer registration and login (passwords are hashed)
- Organizer event submission
- Admin approval of submitted events
- Booking creation and booking history
- QR image for each ticket
- Responsive homepage and event cards

## Important before you run
This is a local development version. It is **not yet ready for public launch**.
Paid bookings are deliberately left as `pending`; do not accept real money until
a payment gateway (for example, Razorpay) is integrated and payment signatures
are verified. Public deployment also requires HTTPS, secure secrets, production
database permissions, backups, privacy/terms pages, and testing.

The app uses the six existing tables: `users`, `events`, `venues`, `seats`,
`bookings`, and `tickets`. It expects the columns created in your earlier SQL steps.

## 1. Extract and open
1. Extract the ZIP file.
2. Open the extracted `EventHub` folder in VS Code.
3. Open Terminal > New Terminal.

## 2. Create a virtual environment
Windows CMD / VS Code terminal:

```cmd
python -m venv .venv
.venv\\Scripts\\activate
```

If PowerShell blocks activation, use CMD terminal, or run:

```cmd
.venv\\Scripts\\python.exe -m pip install -r requirements.txt
```

## 3. Install packages
```cmd
python -m pip install -r requirements.txt
```

## 4. Configure MySQL
1. Copy `.env.example` and rename the copy to `.env`.
2. Open `.env`.
3. Replace `your_mysql_root_password` with the MySQL root password you created.
4. Save the file.

Do not share your `.env` file or publish it to GitHub.

## 5. Run the website
Make sure MySQL Server is running, then:

```cmd
python app.py
```

Open this address in your browser:

`http://127.0.0.1:5000`

This address works only on your computer.

## 6. Create organizer/admin accounts
For safety, public registration creates customer accounts only.
1. Register through the website.
2. In MySQL, run one of the following commands using your registered email:

```sql
USE eventhub;
UPDATE users SET role='organizer' WHERE email='your-email@example.com';
```

For your own administrator account, use:

```sql
UPDATE users SET role='admin' WHERE email='your-email@example.com';
```

Log out and log in again after changing the role.

## 7. Event and ticket workflow
- An organizer submits an event.
- The event is saved as `pending`.
- An admin approves it from `/admin`.
- Approved events appear on the homepage.
- Customers can book one ticket per booking.
- Free tickets are confirmed immediately.
- Paid tickets remain pending until a real payment integration is added.

## Known starter-project limits
- One ticket is created per booking in this starter version.
- The seat table is used to assign the next available seat for that event.
- QR codes contain a ticket code. A secure staff-only scan/validation workflow
  still needs to be added before real venue entry.
- Payment gateway integration, email notifications, cancellation/refunds,
  rate limiting, CSRF protection, and production deployment are next-stage work.
