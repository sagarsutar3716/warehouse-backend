# Warehouse API

Backend for the Warehouse Management System, built with Django REST Framework. It manages warehouse locations, pallets, users and stock movements

## Tech Stack
- Python
- Django REST Framework
- SQLite (local development)
- PostgreSQL (production)

## Local Setup

Create and activate a virtual environment:

```bash
python -m venv .venv && . .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Set demo passwords in PowerShell:

```powershell
$env:EVAL_ADMIN_PASSWORD = "admin-password"
$env:EVAL_AUDITOR_PASSWORD = "auditor-password"
$env:EVAL_TECHNICIAN_PASSWORD = "technician-password"
```

Run migrations, seed data and start the server:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Backend runs at `http://127.0.0.1:8000/`.

## Deployment (PostgreSQL)

For production, configure the following environment variables on your hosting provider:

```text
DATABASE_URL=postgresql-connection-url
DJANGO_SECRET_KEY=secret-key
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=backend-domain.com
CORS_ALLOWED_ORIGINS=https://frontend-domain.com
```

Then deploy the application and run:

```bash
python manage.py migrate
python manage.py seed_demo
```

Use a production server such as Gunicorn instead of Django's development server. Configure the hosting provider to run the application using its assigned port.

## Demo Users

| Role | Username |
|---|---|
| Admin | `demo_admin` |
| Auditor | `demo_auditor` |
| Technician | `demo_technician` |

Passwords are configured through environment variables.

## Tests

```bash
python manage.py test wms
```

## Notes

- Admin manages users and warehouse operations.
- Technicians can load and unload pallets.
- Auditors have read-only access to reports.
- Pallet movements are saved for history.