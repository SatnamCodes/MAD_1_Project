# Examination Management Portal (EMP)

MAD 1 project, September 2026 term. Satnam Singh, 25f2007541.

## Requirements

- Python 3.10 or newer
- pip and venv

## How to run

```bash
cd emp_project
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000 in a browser.

On the first run the SQLite database (`instance/emp.db`) and all tables are
created by `db.create_all()`, and the admin account is added automatically.

## Default admin login

- Email: `admin@emp.com`
- Password: `admin123`

Examiners and students register from the Register page. New examiners must
be approved by the admin before they can log in.

## Project structure

```
emp_project/
├── app.py            # Flask app, config and all controllers (routes)
├── models.py         # SQLAlchemy models (database tables)
├── api.py            # JSON API (Flask Blueprint)
├── api.yaml          # OpenAPI definition of the API
├── requirements.txt
├── static/style.css
└── templates/        # Jinja2 views: base.html, admin/, examiner/, student/
```

## Reset the database

Stop the app, delete the `instance/` folder, and run `python app.py` again.
