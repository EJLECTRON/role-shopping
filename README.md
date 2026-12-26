# Tote

Shared shopping lists for a small group. Django 5.2 handles accounts, password hashing, sessions, HTML templates and database migrations. SQLite stores everything in one local file. The interface uses plain CSS, local SVGs and a little JavaScript for password visibility and delete confirmation.

## Run locally

Tested with Python 3.12. From the project root on Linux or macOS, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open [Tote](http://127.0.0.1:8000/) and create an account. No default accounts or passwords are installed. Usernames are stored in lowercase. Local restarts sign users out unless you set a persistent `TOTE_SECRET_KEY`. Accounts and lists persist in `db.sqlite3`.

## Test on your phone

After local setup and migrations, run `./run-lan.sh` from the project root. Open the printed URL on a device connected to the same network. Press Ctrl+C to stop the server. Restart it after code changes.

The script uses the default network interface and port 8000. Use `./run-lan.sh 8001` for another port. If a VPN or another adapter changes the detected address, specify your computer's Wi-Fi address, for example `LAN_IP=192.168.0.13 ./run-lan.sh`.

Use a trusted network and a test password. The development server uses HTTP, shares your local database, and allows anyone who can reach it to register.

## Tests

```sh
python manage.py test
# Optional two-user browser test with Google Chrome installed
python -m pip install playwright
python manage.py test shopping.browser
```

Both commands use a separate test database. The browser test uses two isolated sessions at phone and desktop widths.

