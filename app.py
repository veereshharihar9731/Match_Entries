
import os
import shutil
import math
from datetime import datetime, timedelta
from functools import wraps
from io import BytesIO

from authlib.integrations.flask_client import OAuth
from flask import (
    Flask, render_template, request, redirect, url_for, flash,
    send_file, send_from_directory, session, g, abort
)
from flask_sqlalchemy import SQLAlchemy
from openpyxl import Workbook
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename


# --------------------------------
# Flask application configuration
# --------------------------------

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "development-only-change-this-secret-before-deployment"
)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "0") == "1"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

default_database_path = (
    "/data/website.db" if os.name != "nt" and os.path.isdir("/data")
    else os.path.join(app.root_path, "website.db")
)
database_path = os.environ.get("DATABASE_PATH", default_database_path)
os.makedirs(os.path.dirname(os.path.abspath(database_path)), exist_ok=True)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + database_path.replace("\\", "/")

PRIVATE_UPLOAD_FOLDER = (
    os.environ.get("UPLOAD_FOLDER")
    or (
        "/data/uploads"
        if os.path.isdir("/data")
        else os.path.join(app.instance_path, "private_uploads")
    )
)
os.makedirs(PRIVATE_UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = PRIVATE_UPLOAD_FOLDER

LEGACY_PUBLIC_UPLOAD_FOLDER = os.path.join(
    app.root_path, "static", "uploads"
)

app.config["GOOGLE_CLIENT_ID"] = os.environ.get("GOOGLE_CLIENT_ID")
app.config["GOOGLE_CLIENT_SECRET"] = os.environ.get("GOOGLE_CLIENT_SECRET")
app.config["FACEBOOK_CLIENT_ID"] = os.environ.get("FACEBOOK_CLIENT_ID")
app.config["FACEBOOK_CLIENT_SECRET"] = os.environ.get("FACEBOOK_CLIENT_SECRET")


db = SQLAlchemy(app)
oauth = OAuth(app)


if app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"]:
    oauth.register(
        name="google",
        client_id=app.config["GOOGLE_CLIENT_ID"],
        client_secret=app.config["GOOGLE_CLIENT_SECRET"],
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


if app.config["FACEBOOK_CLIENT_ID"] and app.config["FACEBOOK_CLIENT_SECRET"]:
    oauth.register(
        name="facebook",
        client_id=app.config["FACEBOOK_CLIENT_ID"],
        client_secret=app.config["FACEBOOK_CLIENT_SECRET"],
        authorize_url="https://www.facebook.com/v19.0/dialog/oauth",
        access_token_url="https://graph.facebook.com/v19.0/oauth/access_token",
        api_base_url="https://graph.facebook.com/v19.0/",
        client_kwargs={"scope": "email,public_profile"},
    )


# --------------------------------
# Allowed values and helpers
# --------------------------------

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

ALLOWED_DAYS = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday"
]

ALLOWED_MARKETS = [
    "Toss", "6 OVER", "10 OVER", "15 OVER", "20 OVER", "Match Odds"
]


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def parse_entry_values(date_value, day, amount_value):
    try:
        entry_date = datetime.strptime(date_value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ValueError("Please select a valid date.")

    if day not in ALLOWED_DAYS:
        raise ValueError("Please select a valid day.")

    try:
        amount = float(amount_value)
        if not math.isfinite(amount) or amount < 0:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Please enter a valid amount.")

    return entry_date, day, amount


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped_view


def delete_private_match_photo(entry):
    """Delete only a photo belonging to the specified user's private folder."""
    filename = entry.photo_filename or ""
    expected_prefix = f"user_{entry.user_id}/"

    if not filename.startswith(expected_prefix):
        return

    user_folder = os.path.realpath(
        os.path.join(app.config["UPLOAD_FOLDER"], f"user_{entry.user_id}")
    )

    photo_path = os.path.realpath(
        os.path.join(app.config["UPLOAD_FOLDER"], filename)
    )

    try:
        if (
            os.path.commonpath([user_folder, photo_path]) == user_folder
            and os.path.isfile(photo_path)
        ):
            os.remove(photo_path)
    except (ValueError, OSError):
        app.logger.exception("Could not delete private match photo.")


def save_match_photo(photo, match_name, entry_date, user_id):
    """Save a new private photo using a unique filename."""
    original_filename = secure_filename(photo.filename)

    if not allowed_file(original_filename):
        raise ValueError(
            "Invalid photo format. Use PNG, JPG, JPEG, GIF or WEBP."
        )

    match_filename = secure_filename(
        match_name.replace(" ", "_")
    ) or "match"

    file_extension = original_filename.rsplit(".", 1)[1].lower()
    date_prefix = entry_date.strftime("%Y-%m-%d")

    user_upload_folder = os.path.join(
        app.config["UPLOAD_FOLDER"], f"user_{user_id}"
    )
    os.makedirs(user_upload_folder, exist_ok=True)

    unique_filename = (
        f"{date_prefix}_{match_filename}.{file_extension}"
    )

    counter = 2

    while os.path.exists(
        os.path.join(user_upload_folder, unique_filename)
    ):
        unique_filename = (
            f"{date_prefix}_{match_filename}_{counter}.{file_extension}"
        )
        counter += 1

    photo_path = os.path.join(
        user_upload_folder, unique_filename
    )

    photo.save(photo_path)

    return (
        f"user_{user_id}/{unique_filename}",
        photo_path
    )


def move_legacy_photos_for_user(user_id):
    """Move a user's old photos into their private, non-static folder."""
    entries = MatchEntry.query.filter_by(user_id=user_id).all()

    destination_folder = os.path.join(
        app.config["UPLOAD_FOLDER"], f"user_{user_id}"
    )
    os.makedirs(destination_folder, exist_ok=True)

    changed = False

    for entry in entries:
        filename = entry.photo_filename

        if not filename or filename.startswith("user_"):
            continue

        if filename.startswith("legacy/"):
            source = os.path.join(
                app.config["UPLOAD_FOLDER"], filename
            )
        else:
            source = os.path.join(
                LEGACY_PUBLIC_UPLOAD_FOLDER,
                os.path.basename(filename)
            )

        basename = os.path.basename(filename)
        destination = os.path.join(destination_folder, basename)

        if os.path.isfile(source):
            if os.path.abspath(source) != os.path.abspath(destination):
                if os.path.exists(destination):
                    root, ext = os.path.splitext(basename)
                    suffix = 2

                    while os.path.exists(destination):
                        basename = f"{root}_{suffix}{ext}"
                        destination = os.path.join(
                            destination_folder, basename
                        )
                        suffix += 1

                shutil.move(source, destination)

            entry.photo_filename = f"user_{user_id}/{basename}"
            changed = True

    if changed:
        db.session.commit()


def assign_legacy_records_to_first_user(user):
    """Give pre-authentication records and photos to the first account only."""
    first_user = User.query.order_by(User.id.asc()).first()

    if first_user and first_user.id == user.id:
        MatchEntry.query.filter(
            MatchEntry.user_id.is_(None)
        ).update(
            {MatchEntry.user_id: user.id},
            synchronize_session=False
        )

        ExpenseEntry.query.filter(
            ExpenseEntry.user_id.is_(None)
        ).update(
            {ExpenseEntry.user_id: user.id},
            synchronize_session=False
        )

        db.session.commit()
        move_legacy_photos_for_user(user.id)


def get_oauth_redirect_uri(provider):
    return url_for(
        f"{provider}_callback",
        _external=True
    )


def get_or_create_social_user(provider, provider_id, name, email):
    email = (email or "").strip().lower()

    if not provider_id:
        raise ValueError(
            "The social provider did not return an account ID."
        )

    if not email:
        raise ValueError(
            "The social account did not provide an email address."
        )

    provider_column = (
        User.google_id if provider == "google"
        else User.facebook_id
    )

    user = User.query.filter(
        provider_column == str(provider_id)
    ).first()

    if user:
        return user

    user = User.query.filter(
        db.func.lower(User.email) == email
    ).first()

    if user:
        if provider == "google":
            if user.google_id and user.google_id != str(provider_id):
                raise ValueError(
                    "This email is already linked to another Google account."
                )
            user.google_id = str(provider_id)
        else:
            if user.facebook_id and user.facebook_id != str(provider_id):
                raise ValueError(
                    "This email is already linked to another Facebook account."
                )
            user.facebook_id = str(provider_id)

        db.session.commit()
        return user

    user = User(
        name=(name or email.split("@")[0]).strip()[:150],
        email=email,
        google_id=str(provider_id) if provider == "google" else None,
        facebook_id=str(provider_id) if provider == "facebook" else None,
    )

    db.session.add(user)
    db.session.commit()

    assign_legacy_records_to_first_user(user)

    return user


@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = db.session.get(User, user_id) if user_id else None

    if user_id and g.user is None:
        session.clear()


@app.context_processor
def inject_auth_context():
    return {
        "current_user": g.get("user"),
        "google_login_enabled": bool(
            app.config["GOOGLE_CLIENT_ID"]
            and app.config["GOOGLE_CLIENT_SECRET"]
        ),
        "facebook_login_enabled": bool(
            app.config["FACEBOOK_CLIENT_ID"]
            and app.config["FACEBOOK_CLIENT_SECRET"]
        ),
    }


# --------------------------------
# Database models
# --------------------------------

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=True)
    google_id = db.Column(db.String(255), unique=True, nullable=True)
    facebook_id = db.Column(db.String(255), unique=True, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)


class MatchEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    entry_date = db.Column(db.Date, nullable=False)
    day = db.Column(db.String(20), nullable=False)
    match = db.Column(db.String(150), nullable=False)
    market = db.Column(db.String(50), nullable=False, default="Match Odds")
    entry_type = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    photo_filename = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)


class ExpenseEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    entry_date = db.Column(db.Date, nullable=False)
    day = db.Column(db.String(20), nullable=False)
    entry_type = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)


# --------------------------------
# Authentication routes
# --------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("home"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not password or not confirm_password:
            flash("Please complete all fields.", "error")
            return redirect(url_for("register"))

        if len(name) > 150:
            flash("Name must be 150 characters or fewer.", "error")
            return redirect(url_for("register"))

        if "@" not in email or len(email) > 255:
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect(url_for("register"))

        if User.query.filter(
            db.func.lower(User.email) == email
        ).first():
            flash(
                "An account with this email already exists.",
                "error"
            )
            return redirect(url_for("register"))

        user = User(
            name=name,
            email=email,
            password_hash=generate_password_hash(password),
        )

        db.session.add(user)
        db.session.commit()

        assign_legacy_records_to_first_user(user)

        session.clear()
        session["user_id"] = user.id

        flash(
            "Your account has been created successfully.",
            "success"
        )

        return redirect(url_for("home"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter(
            db.func.lower(User.email) == email
        ).first()

        if (
            not user
            or not user.password_hash
            or not check_password_hash(user.password_hash, password)
        ):
            flash("Invalid email or password.", "error")
            return redirect(url_for("login"))

        session.clear()
        session["user_id"] = user.id

        flash("Welcome back!", "success")

        return redirect(url_for("home"))

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/login/google")
def google_login():
    if not (
        app.config["GOOGLE_CLIENT_ID"]
        and app.config["GOOGLE_CLIENT_SECRET"]
    ):
        flash("Google login is not configured yet.", "error")
        return redirect(url_for("login"))

    return oauth.google.authorize_redirect(
        get_oauth_redirect_uri("google")
    )


@app.route("/login/google/callback")
def google_callback():
    try:
        token = oauth.google.authorize_access_token()

        profile = token.get("userinfo")

        if not profile:
            profile = oauth.google.get("userinfo").json()

        if not profile.get("email_verified"):
            raise ValueError(
                "Google did not confirm that this email is verified."
            )

        user = get_or_create_social_user(
            "google",
            profile.get("sub"),
            profile.get("name"),
            profile.get("email")
        )

        session.clear()
        session["user_id"] = user.id

        flash(
            "Signed in with Google successfully.",
            "success"
        )

        return redirect(url_for("home"))

    except Exception as exc:
        app.logger.exception("Google login failed")

        flash(
            str(exc) if isinstance(exc, ValueError)
            else "Google login failed. Please try again.",
            "error"
        )

        return redirect(url_for("login"))


@app.route("/login/facebook")
def facebook_login():
    if not (
        app.config["FACEBOOK_CLIENT_ID"]
        and app.config["FACEBOOK_CLIENT_SECRET"]
    ):
        flash("Facebook login is not configured yet.", "error")
        return redirect(url_for("login"))

    return oauth.facebook.authorize_redirect(
        get_oauth_redirect_uri("facebook")
    )


@app.route("/login/facebook/callback")
def facebook_callback():
    try:
        oauth.facebook.authorize_access_token()

        response = oauth.facebook.get("me?fields=id,name,email")
        profile = response.json()

        user = get_or_create_social_user(
            "facebook",
            profile.get("id"),
            profile.get("name"),
            profile.get("email")
        )

        session.clear()
        session["user_id"] = user.id

        flash(
            "Signed in with Facebook successfully.",
            "success"
        )

        return redirect(url_for("home"))

    except Exception as exc:
        app.logger.exception("Facebook login failed")

        flash(
            str(exc) if isinstance(exc, ValueError)
            else "Facebook login failed. Please try again.",
            "error"
        )

        return redirect(url_for("login"))


# --------------------------------
# Home page
# --------------------------------

@app.route("/")
@login_required
def home():
    match_query = MatchEntry.query.filter_by(user_id=g.user.id)
    expense_query = ExpenseEntry.query.filter_by(user_id=g.user.id)

    match_count = match_query.count()
    expense_count = expense_query.count()

    total_deposits = db.session.query(
        db.func.coalesce(db.func.sum(ExpenseEntry.amount), 0)
    ).filter(
        ExpenseEntry.user_id == g.user.id,
        db.func.lower(ExpenseEntry.entry_type) == "deposit"
    ).scalar()

    total_withdrawals = db.session.query(
        db.func.coalesce(db.func.sum(ExpenseEntry.amount), 0)
    ).filter(
        ExpenseEntry.user_id == g.user.id,
        db.func.lower(ExpenseEntry.entry_type) == "withdraw"
    ).scalar()

    total_profit = total_withdrawals - total_deposits

    total_wins = db.session.query(
        db.func.coalesce(db.func.sum(MatchEntry.amount), 0)
    ).filter(
        MatchEntry.user_id == g.user.id,
        db.func.lower(MatchEntry.entry_type) == "win"
    ).scalar()

    total_losses = db.session.query(
        db.func.coalesce(db.func.sum(MatchEntry.amount), 0)
    ).filter(
        MatchEntry.user_id == g.user.id,
        db.func.lower(MatchEntry.entry_type) == "loss"
    ).scalar()

    match_profit = total_wins - total_losses

    win_count = match_query.filter(
        db.func.lower(MatchEntry.entry_type) == "win"
    ).count()

    loss_count = match_query.filter(
        db.func.lower(MatchEntry.entry_type) == "loss"
    ).count()

    total_matches = win_count + loss_count

    win_percentage = (
        (win_count / total_matches) * 100
        if total_matches else 0
    )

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
@login_required
def dashboard():
    period = request.args.get("period", "30")
    today = datetime.now().date()

    if period == "today":
        start_date = today
    elif period == "7":
        start_date = today - timedelta(days=6)
    elif period == "30":
        start_date = today - timedelta(days=29)
    else:
        period = "all"
        start_date = None

    match_query = MatchEntry.query.filter_by(
        user_id=g.user.id
    )

    if start_date:
        match_query = match_query.filter(
            MatchEntry.entry_date >= start_date,
            MatchEntry.entry_date <= today
        )

    match_entries = match_query.order_by(
        MatchEntry.entry_date.asc()
    ).all()

    expense_query = ExpenseEntry.query.filter_by(
        user_id=g.user.id
    )

    if start_date:
        expense_query = expense_query.filter(
            ExpenseEntry.entry_date >= start_date,
            ExpenseEntry.entry_date <= today
        )

    expense_entries = expense_query.order_by(
        ExpenseEntry.entry_date.asc()
    ).all()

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

    total_deposits = sum(
        e.amount for e in expense_entries
        if e.entry_type.lower() == "deposit"
    )

    total_withdrawals = sum(
        e.amount for e in expense_entries
        if e.entry_type.lower() == "withdraw"
    )

    total_profit = total_withdrawals - total_deposits

    daily_data = {}

    for entry in match_entries:
        date_key = entry.entry_date.isoformat()

        daily_data.setdefault(
            date_key,
            {
                "wins": 0,
                "losses": 0,
                "deposits": 0,
                "withdrawals": 0
            }
        )

        key = (
            "wins"
            if entry.entry_type.lower() == "win"
            else "losses"
        )

        daily_data[date_key][key] += entry.amount

    for entry in expense_entries:
        date_key = entry.entry_date.isoformat()

        daily_data.setdefault(
            date_key,
            {
                "wins": 0,
                "losses": 0,
                "deposits": 0,
                "withdrawals": 0
            }
        )

        key = (
            "deposits"
            if entry.entry_type.lower() == "deposit"
            else "withdrawals"
        )

        daily_data[date_key][key] += entry.amount

    chart_dates = sorted(daily_data.keys())

    chart_labels = [
        datetime.strptime(d, "%Y-%m-%d").strftime("%d %b")
        for d in chart_dates
    ]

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
        key=lambda x: (
            x["created_at"]
            or datetime.combine(
                x["date"], datetime.min.time()
            )
        ),
        reverse=True
    )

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
        recent_activities=recent_activities[:10]
    )


# --------------------------------
# Match Entry page
# --------------------------------

@app.route("/match-entry", methods=["GET", "POST"])
@login_required
def match_entry():
    today = datetime.now()

    if request.method == "POST":
        match_name = request.form.get("match", "").strip()
        market = request.form.get("market", "").strip()
        entry_type = request.form.get("type", "").strip()
        amount_value = request.form.get("amount", "").strip()
        date_value = request.form.get("date", "").strip()
        day = request.form.get("day", "").strip()

        try:
            entry_date, day, amount = parse_entry_values(
                date_value, day, amount_value
            )
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("match_entry"))

        if not match_name or len(match_name) > 150:
            flash("Please enter a valid match name.", "error")
            return redirect(url_for("match_entry"))

        if market not in ALLOWED_MARKETS:
            flash("Please select a valid market.", "error")
            return redirect(url_for("match_entry"))

        if entry_type not in ["Win", "Loss"]:
            flash("Please select Win or Loss.", "error")
            return redirect(url_for("match_entry"))

        photo_filename = None
        photo = request.files.get("photo")

        if photo and photo.filename:
            try:
                photo_filename, _ = save_match_photo(
                    photo, match_name, entry_date, g.user.id
                )
            except ValueError as exc:
                flash(str(exc), "error")
                return redirect(url_for("match_entry"))

        new_entry = MatchEntry(
            user_id=g.user.id,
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

    entries = MatchEntry.query.filter_by(
        user_id=g.user.id
    ).order_by(MatchEntry.id.desc()).all()

    return render_template(
        "match_entry.html",
        entries=entries,
        today_date=today.strftime("%Y-%m-%d"),
        today_day=today.strftime("%A"),
        markets=ALLOWED_MARKETS
    )


# --------------------------------
# Edit Match Entry
# --------------------------------

@app.route(
    "/match-entry/edit/<int:entry_id>",
    methods=["GET", "POST"]
)
@login_required
def edit_match_entry(entry_id):
    entry = MatchEntry.query.filter_by(
        id=entry_id,
        user_id=g.user.id
    ).first_or_404()

    if request.method == "POST":
        match_name = request.form.get("match", "").strip()
        market = request.form.get("market", "").strip()
        entry_type = request.form.get("type", "").strip()

        try:
            entry_date, day, amount = parse_entry_values(
                request.form.get("date", "").strip(),
                request.form.get("day", "").strip(),
                request.form.get("amount", "").strip()
            )
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(
                url_for("edit_match_entry", entry_id=entry.id)
            )

        if not match_name or len(match_name) > 150:
            flash("Please enter a valid match name.", "error")
            return redirect(
                url_for("edit_match_entry", entry_id=entry.id)
            )

        if market not in ALLOWED_MARKETS:
            flash("Please select a valid market.", "error")
            return redirect(
                url_for("edit_match_entry", entry_id=entry.id)
            )

        if entry_type not in ["Win", "Loss"]:
            flash("Please select Win or Loss.", "error")
            return redirect(
                url_for("edit_match_entry", entry_id=entry.id)
            )

        old_photo_filename = entry.photo_filename
        new_photo_path = None

        photo = request.files.get("photo")

        if photo and photo.filename:
            try:
                new_photo_filename, new_photo_path = save_match_photo(
                    photo, match_name, entry_date, g.user.id
                )
            except ValueError as exc:
                flash(str(exc), "error")
                return redirect(
                    url_for("edit_match_entry", entry_id=entry.id)
                )

            entry.photo_filename = new_photo_filename

        entry.entry_date = entry_date
        entry.day = day
        entry.match = match_name
        entry.market = market
        entry.entry_type = entry_type
        entry.amount = amount

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()

            if new_photo_path and os.path.isfile(new_photo_path):
                os.remove(new_photo_path)

            raise

        if new_photo_path and old_photo_filename:
            old_photo_entry = type(
                "OldPhoto",
                (),
                {
                    "photo_filename": old_photo_filename,
                    "user_id": g.user.id
                }
            )()

            delete_private_match_photo(old_photo_entry)

        flash("Match entry updated successfully!", "success")

        return redirect(url_for("match_entry"))

    return render_template(
        "edit_match_entry.html",
        entry=entry,
        days=ALLOWED_DAYS,
        markets=ALLOWED_MARKETS
    )


# --------------------------------
# Delete Match Entry
# --------------------------------

@app.route(
    "/match-entry/delete/<int:entry_id>",
    methods=["POST"]
)
@login_required
def delete_match_entry(entry_id):
    entry = MatchEntry.query.filter_by(
        id=entry_id,
        user_id=g.user.id
    ).first_or_404()

    photo_filename = entry.photo_filename
    user_id = entry.user_id

    db.session.delete(entry)
    db.session.commit()

    if photo_filename:
        old_photo_entry = type(
            "OldPhoto",
            (),
            {
                "photo_filename": photo_filename,
                "user_id": user_id
            }
        )()

        delete_private_match_photo(old_photo_entry)

    flash("Match entry deleted successfully.", "success")

    return redirect(url_for("match_entry"))


# --------------------------------
# Match photo
# --------------------------------

@app.route("/match-photo/<int:entry_id>")
@login_required
def match_photo(entry_id):
    entry = MatchEntry.query.filter_by(
        id=entry_id,
        user_id=g.user.id
    ).first_or_404()

    if not entry.photo_filename:
        abort(404)

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        entry.photo_filename
    )


# --------------------------------
# Expense Entry page
# --------------------------------

@app.route("/expense-entry", methods=["GET", "POST"])
@login_required
def expense_entry():
    today = datetime.now()

    if request.method == "POST":
        entry_type = request.form.get("type", "").strip()

        try:
            entry_date, day, amount = parse_entry_values(
                request.form.get("date", "").strip(),
                request.form.get("day", "").strip(),
                request.form.get("amount", "").strip()
            )
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("expense_entry"))

        if entry_type not in ["Deposit", "Withdraw"]:
            flash("Please select Deposit or Withdraw.", "error")
            return redirect(url_for("expense_entry"))

        new_entry = ExpenseEntry(
            user_id=g.user.id,
            entry_date=entry_date,
            day=day,
            entry_type=entry_type,
            amount=amount
        )

        db.session.add(new_entry)
        db.session.commit()

        flash("Expense entry saved successfully!", "success")

        return redirect(url_for("expense_entry"))

    entries = ExpenseEntry.query.filter_by(
        user_id=g.user.id
    ).order_by(ExpenseEntry.id.desc()).all()

    return render_template(
        "expense_entry.html",
        entries=entries,
        today_date=today.strftime("%Y-%m-%d"),
        today_day=today.strftime("%A")
    )


# --------------------------------
# Edit Expense Entry
# --------------------------------

@app.route(
    "/expense-entry/edit/<int:entry_id>",
    methods=["GET", "POST"]
)
@login_required
def edit_expense_entry(entry_id):
    entry = ExpenseEntry.query.filter_by(
        id=entry_id,
        user_id=g.user.id
    ).first_or_404()

    if request.method == "POST":
        entry_type = request.form.get("type", "").strip()

        try:
            entry_date, day, amount = parse_entry_values(
                request.form.get("date", "").strip(),
                request.form.get("day", "").strip(),
                request.form.get("amount", "").strip()
            )
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(
                url_for("edit_expense_entry", entry_id=entry.id)
            )

        if entry_type not in ["Deposit", "Withdraw"]:
            flash("Please select Deposit or Withdraw.", "error")
            return redirect(
                url_for("edit_expense_entry", entry_id=entry.id)
            )

        entry.entry_date = entry_date
        entry.day = day
        entry.entry_type = entry_type
        entry.amount = amount

        db.session.commit()

        flash("Expense entry updated successfully!", "success")

        return redirect(url_for("expense_entry"))

    return render_template(
        "edit_expense_entry.html",
        entry=entry,
        days=ALLOWED_DAYS
    )


# --------------------------------
# Delete Expense Entry
# --------------------------------

@app.route(
    "/expense-entry/delete/<int:entry_id>",
    methods=["POST"]
)
@login_required
def delete_expense_entry(entry_id):
    entry = ExpenseEntry.query.filter_by(
        id=entry_id,
        user_id=g.user.id
    ).first_or_404()

    db.session.delete(entry)
    db.session.commit()

    flash("Expense entry deleted successfully.", "success")

    return redirect(url_for("expense_entry"))


# --------------------------------
# Export records to Excel
# --------------------------------

@app.route("/export", methods=["GET", "POST"])
@login_required
def export_page():
    if request.method == "POST":
        start_date_value = request.form.get("start_date", "")
        end_date_value = request.form.get("end_date", "")
        record_type = request.form.get("record_type", "")

        try:
            start_date = datetime.strptime(
                start_date_value, "%Y-%m-%d"
            ).date()

            end_date = datetime.strptime(
                end_date_value, "%Y-%m-%d"
            ).date()

        except ValueError:
            flash(
                "Please select valid start and end dates.",
                "error"
            )
            return redirect(url_for("export_page"))

        if start_date > end_date:
            flash(
                "Start date cannot be after end date.",
                "error"
            )
            return redirect(url_for("export_page"))

        if record_type not in ["match", "expense"]:
            flash("Please select a valid record type.", "error")
            return redirect(url_for("export_page"))

        workbook = Workbook()
        sheet = workbook.active

        if record_type == "match":
            sheet.title = "Match Entries"

            sheet.append([
                "ID", "Date", "Day", "Match",
                "Market", "Type", "Amount", "Photo"
            ])

            entries = MatchEntry.query.filter(
                MatchEntry.user_id == g.user.id,
                MatchEntry.entry_date >= start_date,
                MatchEntry.entry_date <= end_date
            ).order_by(
                MatchEntry.entry_date.asc()
            ).all()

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
                "ID", "Date", "Day", "Type", "Amount"
            ])

            entries = ExpenseEntry.query.filter(
                ExpenseEntry.user_id == g.user.id,
                ExpenseEntry.entry_date >= start_date,
                ExpenseEntry.entry_date <= end_date
            ).order_by(
                ExpenseEntry.entry_date.asc()
            ).all()

            for entry in entries:
                sheet.append([
                    entry.id,
                    entry.entry_date,
                    entry.day,
                    entry.entry_type,
                    entry.amount
                ])

            filename = "Expense_Entries.xlsx"

        sheet.freeze_panes = "A2"

        for cell in sheet[1]:
            cell.font = cell.font.copy(bold=True)

        for column in sheet.columns:
            max_length = max(
                len(str(cell.value or ""))
                for cell in column
            )

            sheet.column_dimensions[
                column[0].column_letter
            ].width = max_length + 3

        output = BytesIO()
        workbook.save(output)
        output.seek(0)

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
# To Install Service Worker for PWA
# --------------------------------

@app.route("/service-worker.js")
def service_worker():
    response = app.send_static_file("service-worker.js")
    response.headers["Service-Worker-Allowed"] = "/"
    return response


# --------------------------------
# About page
# --------------------------------

@app.route("/about")
def about():
    return render_template("about.html")


# --------------------------------
# Database creation and safe migrations
# --------------------------------

with app.app_context():
    db.create_all()

    inspector = inspect(db.engine)

    match_columns = [
        column["name"]
        for column in inspector.get_columns("match_entry")
    ]

    if "market" not in match_columns:
        db.session.execute(text(
            "ALTER TABLE match_entry "
            "ADD COLUMN market VARCHAR(50) "
            "NOT NULL DEFAULT 'Match Odds'"
        ))
        db.session.commit()

    if "user_id" not in match_columns:
        db.session.execute(
            text("ALTER TABLE match_entry ADD COLUMN user_id INTEGER")
        )
        db.session.commit()

    expense_columns = [
        column["name"]
        for column in inspector.get_columns("expense_entry")
    ]

    if "user_id" not in expense_columns:
        db.session.execute(
            text("ALTER TABLE expense_entry ADD COLUMN user_id INTEGER")
        )
        db.session.commit()

    first_user = User.query.order_by(User.id.asc()).first()

    if first_user:
        MatchEntry.query.filter(
            MatchEntry.user_id.is_(None)
        ).update(
            {MatchEntry.user_id: first_user.id},
            synchronize_session=False
        )

        ExpenseEntry.query.filter(
            ExpenseEntry.user_id.is_(None)
        ).update(
            {ExpenseEntry.user_id: first_user.id},
            synchronize_session=False
        )

        db.session.commit()

    if os.path.isdir(LEGACY_PUBLIC_UPLOAD_FOLDER):
        legacy_private_folder = os.path.join(
            app.config["UPLOAD_FOLDER"],
            "legacy"
        )

        os.makedirs(legacy_private_folder, exist_ok=True)

        for old_name in os.listdir(LEGACY_PUBLIC_UPLOAD_FOLDER):
            old_path = os.path.join(
                LEGACY_PUBLIC_UPLOAD_FOLDER,
                old_name
            )

            if not os.path.isfile(old_path):
                continue

            new_path = os.path.join(
                legacy_private_folder,
                old_name
            )

            if not os.path.exists(new_path):
                shutil.move(old_path, new_path)

            else:
                root, ext = os.path.splitext(old_name)
                counter = 2

                while os.path.exists(new_path):
                    candidate = f"{root}_{counter}{ext}"

                    new_path = os.path.join(
                        legacy_private_folder,
                        candidate
                    )

                    counter += 1

                shutil.move(old_path, new_path)

                for entry in MatchEntry.query.filter_by(
                    photo_filename=old_name
                ).all():
                    entry.photo_filename = (
                        f"legacy/{os.path.basename(new_path)}"
                    )

        for entry in MatchEntry.query.all():
            if (
                entry.photo_filename
                and not entry.photo_filename.startswith("user_")
                and not entry.photo_filename.startswith("legacy/")
            ):
                candidate = os.path.join(
                    legacy_private_folder,
                    os.path.basename(entry.photo_filename)
                )

                if os.path.isfile(candidate):
                    entry.photo_filename = (
                        f"legacy/{os.path.basename(candidate)}"
                    )

        db.session.commit()

        if first_user:
            move_legacy_photos_for_user(first_user.id)


# --------------------------------
# Run application
# --------------------------------

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
