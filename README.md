# My Flask Website

Responsive Flask website with two database-backed forms:
- Match Entry: date, day, match, type and amount are required; photo is optional.
- Expense Entry: date, day, type and amount are all required.

Records are stored in SQLite using Flask-SQLAlchemy. Uploaded photos are stored in `static/uploads/`.

## Run locally

```bash
python -m venv venv
```

Windows PowerShell:
```powershell
.\venv\Scripts\Activate.ps1
```

Ubuntu/Linux:
```bash
source venv/bin/activate
```

Install and run:
```bash
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

The database `website.db` is created automatically on first run.
