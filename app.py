
import os
from datetime import datetime, timedelta
from io import BytesIO

from werkzeug.utils import secure_filename
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_file
)
from flask_sqlalchemy import SQLAlchemy
from openpyxl import Workbook
from sqlalchemy import inspect, text


# --------------------------------
# Flask application configuration
# --------------------------------

app = Flask(__name__)

app.config["SECRET_KEY"] = "my-flask-website-secret-key"

os.makedirs("/data", exist_ok=True)

app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:////data/website.db"

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

db = SQLAlchemy(app)


# --------------------------------
# Allowed values
# --------------------------------

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

ALLOWED_DAYS = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday"
]

ALLOWED_MARKETS = [
    "6 OVER",
    "10 OVER",
    "15 OVER",
    "20 OVER",
    "Match Odds"
]


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# --------------------------------
# Match Entry database model
# --------------------------------

class MatchEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    entry_date = db.Column(db.Date, nullable=False)
    day = db.Column(db.String(20), nullable=False)
    match = db.Column(db.String(150), nullable=False)
    market = db.Column(
        db.String(50),
        nullable=False,
        default="Match Odds"
    )
    entry_type = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    photo_filename = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)


# --------------------------------
# Expense Entry database model
# --------------------------------

class ExpenseEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    entry_date = db.Column(db.Date, nullable=False)
    day = db.Column(db.String(20), nullable=False)
    entry_type = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)


# --------------------------------
# Home page
# --------------------------------

@app.route("/")
def home():

    match_count = MatchEntry.query.count()
    expense_count = ExpenseEntry.query.count()

    # Expense calculations
    total_deposits = db.session.query(
        db.func.coalesce(db.func.sum(ExpenseEntry.amount), 0)
    ).filter(
        db.func.lower(ExpenseEntry.entry_type) == "deposit"
    ).scalar()

    total_withdrawals = db.session.query(
        db.func.coalesce(db.func.sum(ExpenseEntry.amount), 0)
    ).filter(
        db.func.lower(ExpenseEntry.entry_type) == "withdraw"
    ).scalar()

    total_profit = total_withdrawals - total_deposits

    # Match Win amount
    total_wins = db.session.query(
        db.func.coalesce(db.func.sum(MatchEntry.amount), 0)
    ).filter(
        db.func.lower(MatchEntry.entry_type) == "win"
    ).scalar()

    # Match Loss amount
    total_losses = db.session.query(
        db.func.coalesce(db.func.sum(MatchEntry.amount), 0)
    ).filter(
        db.func.lower(MatchEntry.entry_type) == "loss"
    ).scalar()

    # Net match profit
    match_profit = total_wins - total_losses

    # Count Wins and Losses
    win_count = MatchEntry.query.filter(
        db.func.lower(MatchEntry.entry_type) == "win"
    ).count()

    loss_count = MatchEntry.query.filter(
        db.func.lower(MatchEntry.entry_type) == "loss"
    ).count()

    total_matches = win_count + loss_count

    if total_matches > 0:
        win_percentage = (win_count / total_matches) * 100
    else:
        win_percentage = 0

    return render_template(
        "home.html",
        match_count=match_count,
        expense_count=expense_count,
        total_deposits=total_deposits,
        total_withdrawals=total_withdrawals,
        total_profit=total_profit,
        total_wins=total_wins,
        total_losses=total_losses,
        match_profit=match_profit,
        win_count=win_count,
        loss_count=loss_count,
        win_percentage=win_percentage
    )


# --------------------------------
# Analytics Dashboard
# --------------------------------

@app.route("/dashboard")
def dashboard():

    period = request.args.get("period", "30")
    today = datetime.now().date()

    # Date filters
    if period == "today":
        start_date = today
    elif period == "7":
        start_date = today - timedelta(days=6)
    elif period == "30":
        start_date = today - timedelta(days=29)
    else:
        period = "all"
        start_date = None

    # Fetch match entries
    match_query = MatchEntry.query

    if start_date:
        match_query = match_query.filter(
            MatchEntry.entry_date >= start_date,
            MatchEntry.entry_date <= today
        )

    match_entries = match_query.order_by(
        MatchEntry.entry_date.asc()
    ).all()

    # Fetch expense entries
    expense_query = ExpenseEntry.query

    if start_date:
        expense_query = expense_query.filter(
            ExpenseEntry.entry_date >= start_date,
            ExpenseEntry.entry_date <= today
        )

    expense_entries = expense_query.order_by(
        ExpenseEntry.entry_date.asc()
    ).all()

    # Match calculations
    total_wins = sum(
        e.amount for e in match_entries
        if e.entry_type.lower() == "win"
    )

    total_losses = sum(
        e.amount for e in match_entries
        if e.entry_type.lower() == "loss"
    )

    win_count = sum(
        1 for e in match_entries
        if e.entry_type.lower() == "win"
    )

    loss_count = sum(
        1 for e in match_entries
        if e.entry_type.lower() == "loss"
    )

    match_profit = total_wins - total_losses

    total_matches = win_count + loss_count

    win_percentage = (
        (win_count / total_matches) * 100
        if total_matches else 0
    )

    # Financial calculations
    total_deposits = sum(
        e.amount for e in expense_entries
        if e.entry_type.lower() == "deposit"
    )

    total_withdrawals = sum(
        e.amount for e in expense_entries
        if e.entry_type.lower() == "withdraw"
    )

    total_profit = total_withdrawals - total_deposits

    # Prepare daily chart data
    daily_data = {}

    for entry in match_entries:
        date_key = entry.entry_date.isoformat()

        if date_key not in daily_data:
            daily_data[date_key] = {
                "wins": 0,
                "losses": 0,
                "deposits": 0,
                "withdrawals": 0
            }

        if entry.entry_type.lower() == "win":
            daily_data[date_key]["wins"] += entry.amount
        else:
            daily_data[date_key]["losses"] += entry.amount

    for entry in expense_entries:
        date_key = entry.entry_date.isoformat()

        if date_key not in daily_data:
            daily_data[date_key] = {
                "wins": 0,
                "losses": 0,
                "deposits": 0,
                "withdrawals": 0
            }

        if entry.entry_type.lower() == "deposit":
            daily_data[date_key]["deposits"] += entry.amount
        else:
            daily_data[date_key]["withdrawals"] += entry.amount

    chart_dates = sorted(daily_data.keys())

    chart_labels = [
        datetime.strptime(d, "%Y-%m-%d").strftime("%d %b")
        for d in chart_dates
    ]

    # Recent activities
    recent_activities = []

    for entry in match_entries:
        recent_activities.append({
            "date": entry.entry_date,
            "created_at": entry.created_at,
            "category": "Match",
            "description": entry.match,
            "type": entry.entry_type,
            "amount": entry.amount
        })

    for entry in expense_entries:
        recent_activities.append({
            "date": entry.entry_date,
            "created_at": entry.created_at,
            "category": "Expense",
            "description": entry.entry_type,
            "type": entry.entry_type,
            "amount": entry.amount
        })

    recent_activities.sort(
        key=lambda x: x["created_at"] or datetime.combine(
            x["date"], datetime.min.time()
        ),
        reverse=True
    )

    recent_activities = recent_activities[:10]

    return render_template(
        "dashboard.html",
        period=period,
        total_wins=total_wins,
        total_losses=total_losses,
        match_profit=match_profit,
        win_count=win_count,
        loss_count=loss_count,
        win_percentage=win_percentage,
        total_deposits=total_deposits,
        total_withdrawals=total_withdrawals,
        total_profit=total_profit,
        chart_labels=chart_labels,
        daily_data=daily_data,
        recent_activities=recent_activities
    )


# --------------------------------
# Match Entry page
# --------------------------------

@app.route("/match-entry", methods=["GET", "POST"])
def match_entry():

    today = datetime.now()

    if request.method == "POST":

        match_name = request.form.get("match", "").strip()
        market = request.form.get("market", "").strip()
        entry_type = request.form.get("type", "").strip()
        amount_value = request.form.get("amount", "").strip()

        date_value = request.form.get("date", "").strip()
        day = request.form.get("day", "").strip()

        # Validate selected date
        try:
            entry_date = datetime.strptime(
                date_value, "%Y-%m-%d"
            ).date()
        except ValueError:
            flash("Please select a valid date.", "error")
            return redirect(url_for("match_entry"))

        # Validate selected day
        if day not in ALLOWED_DAYS:
            flash("Please select a valid day.", "error")
            return redirect(url_for("match_entry"))

        # Validate match name
        if not match_name:
            flash("Please enter the match name.", "error")
            return redirect(url_for("match_entry"))

        # Validate Market
        if market not in ALLOWED_MARKETS:
            flash("Please select a valid market.", "error")
            return redirect(url_for("match_entry"))

        # Validate Win / Loss
        if entry_type not in ["Win", "Loss"]:
            flash("Please select Win or Loss.", "error")
            return redirect(url_for("match_entry"))

        # Validate amount
        try:
            amount = float(amount_value)

            if amount < 0:
                raise ValueError

        except (ValueError, TypeError):
            flash("Please enter a valid amount.", "error")
            return redirect(url_for("match_entry"))

        # Handle optional photo upload
        photo_filename = None
        photo = request.files.get("photo")

        if photo and photo.filename:

            if not allowed_file(photo.filename):
                flash(
                    "Invalid photo format. Use PNG, JPG, JPEG, GIF or WEBP.",
                    "error"
                )
                return redirect(url_for("match_entry"))

            original_filename = secure_filename(photo.filename)

            match_filename = secure_filename(
                match_name.replace(" ", "_")
            )

            file_extension = original_filename.rsplit(".", 1)[1].lower()

            # Use the selected date in the photo filename
            date_prefix = entry_date.strftime("%Y-%m-%d")

            unique_filename = (
                f"{date_prefix}_{match_filename}.{file_extension}"
            )

            # Avoid overwriting an existing photo with the same name
            counter = 2

            while os.path.exists(
                os.path.join(
                    app.config["UPLOAD_FOLDER"],
                    unique_filename
                )
            ):
                unique_filename = (
                    f"{date_prefix}_{match_filename}_{counter}."
                    f"{file_extension}"
                )
                counter += 1

            photo_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                unique_filename
            )

            photo.save(photo_path)
            photo_filename = unique_filename

        # Save match entry in database
        new_entry = MatchEntry(
            entry_date=entry_date,
            day=day,
            match=match_name,
            market=market,
            entry_type=entry_type,
            amount=amount,
            photo_filename=photo_filename
        )

        db.session.add(new_entry)
        db.session.commit()

        flash("Match entry saved successfully!", "success")

        return redirect(url_for("match_entry"))

    # Display saved match entries
    entries = MatchEntry.query.order_by(
        MatchEntry.id.desc()
    ).all()

    return render_template(
        "match_entry.html",
        entries=entries,
        today_date=today.strftime("%Y-%m-%d"),
        today_day=today.strftime("%A"),
        markets=ALLOWED_MARKETS
    )


# --------------------------------
# Expense Entry page
# --------------------------------

@app.route("/expense-entry", methods=["GET", "POST"])
def expense_entry():

    today = datetime.now()

    if request.method == "POST":

        entry_type = request.form.get("type", "").strip()
        amount_value = request.form.get("amount", "").strip()

        date_value = request.form.get("date", "").strip()
        day = request.form.get("day", "").strip()

        # Validate selected date
        try:
            entry_date = datetime.strptime(
                date_value, "%Y-%m-%d"
            ).date()
        except ValueError:
            flash("Please select a valid date.", "error")
            return redirect(url_for("expense_entry"))

        # Validate selected day
        if day not in ALLOWED_DAYS:
            flash("Please select a valid day.", "error")
            return redirect(url_for("expense_entry"))

        # Validate Deposit / Withdraw
        if entry_type not in ["Deposit", "Withdraw"]:
            flash("Please select Deposit or Withdraw.", "error")
            return redirect(url_for("expense_entry"))

        # Validate amount
        try:
            amount = float(amount_value)

            if amount < 0:
                raise ValueError

        except (ValueError, TypeError):
            flash("Please enter a valid amount.", "error")
            return redirect(url_for("expense_entry"))

        # Save expense entry in database
        new_entry = ExpenseEntry(
            entry_date=entry_date,
            day=day,
            entry_type=entry_type,
            amount=amount
        )

        db.session.add(new_entry)
        db.session.commit()

        flash("Expense entry saved successfully!", "success")

        return redirect(url_for("expense_entry"))

    # Display saved expense entries
    entries = ExpenseEntry.query.order_by(
        ExpenseEntry.id.desc()
    ).all()

    return render_template(
        "expense_entry.html",
        entries=entries,
        today_date=today.strftime("%Y-%m-%d"),
        today_day=today.strftime("%A")
    )


# --------------------------------
# Export records to Excel
# --------------------------------

@app.route("/export", methods=["GET", "POST"])
def export_page():

    if request.method == "POST":

        start_date_value = request.form.get("start_date", "")
        end_date_value = request.form.get("end_date", "")
        record_type = request.form.get("record_type", "")

        # Validate dates
        try:
            start_date = datetime.strptime(
                start_date_value, "%Y-%m-%d"
            ).date()

            end_date = datetime.strptime(
                end_date_value, "%Y-%m-%d"
            ).date()

        except ValueError:
            flash("Please select valid start and end dates.", "error")
            return redirect(url_for("export_page"))

        if start_date > end_date:
            flash("Start date cannot be after end date.", "error")
            return redirect(url_for("export_page"))

        if record_type not in ["match", "expense"]:
            flash("Please select a valid record type.", "error")
            return redirect(url_for("export_page"))

        # Create Excel workbook
        workbook = Workbook()
        sheet = workbook.active

        if record_type == "match":

            sheet.title = "Match Entries"

            sheet.append([
                "ID",
                "Date",
                "Day",
                "Match",
                "Market",
                "Type",
                "Amount",
                "Photo"
            ])

            entries = MatchEntry.query.filter(
                MatchEntry.entry_date >= start_date,
                MatchEntry.entry_date <= end_date
            ).order_by(MatchEntry.entry_date.asc()).all()

            for entry in entries:
                sheet.append([
                    entry.id,
                    entry.entry_date,
                    entry.day,
                    entry.match,
                    entry.market,
                    entry.entry_type,
                    entry.amount,
                    entry.photo_filename or ""
                ])

            filename = "Match_Entries.xlsx"

        else:

            sheet.title = "Expense Entries"

            sheet.append([
                "ID",
                "Date",
                "Day",
                "Type",
                "Amount"
            ])

            entries = ExpenseEntry.query.filter(
                ExpenseEntry.entry_date >= start_date,
                ExpenseEntry.entry_date <= end_date
            ).order_by(ExpenseEntry.entry_date.asc()).all()

            for entry in entries:
                sheet.append([
                    entry.id,
                    entry.entry_date,
                    entry.day,
                    entry.entry_type,
                    entry.amount
                ])

            filename = "Expense_Entries.xlsx"

        # Format Excel sheet
        sheet.freeze_panes = "A2"

        for cell in sheet[1]:
            cell.font = cell.font.copy(bold=True)

        for column in sheet.columns:
            max_length = max(
                len(str(cell.value or "")) for cell in column
            )

            sheet.column_dimensions[
                column[0].column_letter
            ].width = max_length + 3

        # Save workbook in memory
        output = BytesIO()
        workbook.save(output)
        output.seek(0)

        # Download Excel file
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )
        )

    return render_template("export.html")


# --------------------------------
# About page
# --------------------------------

@app.route("/about")
def about():
    return render_template("about.html")


# --------------------------------
# Create database tables and migrate
# existing database if required
# --------------------------------

with app.app_context():

    db.create_all()

    inspector = inspect(db.engine)

    match_columns = [
        column["name"]
        for column in inspector.get_columns("match_entry")
    ]

    if "market" not in match_columns:

        db.session.execute(
            text(
                "ALTER TABLE match_entry "
                "ADD COLUMN market VARCHAR(50) "
                "NOT NULL DEFAULT 'Match Odds'"
            )
        )

        db.session.commit()


# --------------------------------
# Run application
# --------------------------------

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)