from datetime import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from models import (db, User, Course, Exam, ExamExaminer, Rubric, Slot,
                    Booking, Evaluation, EvaluationScore)

app = Flask(__name__)
app.config["SECRET_KEY"] = "emp-dev-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///emp.db"

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "warning"

EXAM_TYPES = ["Viva", "Practical", "Project Demo", "Assessment"]
EXAM_STATUSES = ["Draft", "Slot Creation", "Booking Open", "Closed", "Completed"]


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def role_required(role):
    def decorator(f):
        @wraps(f)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role != role or current_user.status != "active":
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator


def parse_datetime(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def in_window(start, end):
    now = datetime.now()
    if start and now < start:
        return False
    if end and now > end:
        return False
    return True


def slot_creation_open(exam):
    # status and dates both need to allow it
    return exam.status == "Slot Creation" and in_window(exam.slot_creation_start, exam.slot_creation_end)


def booking_open(exam):
    return exam.status == "Booking Open" and in_window(exam.booking_start, exam.booking_end)


def slot_editable(slot):
    exam = slot.exam
    if exam.status not in ("Draft", "Slot Creation"):
        return False
    if exam.booking_start and datetime.now() >= exam.booking_start:
        return False
    return slot.booked_count == 0


DEMO_USERS = [
    ("Admin", "admin@emp.com", "admin123", "admin"),
    ("Meera", "meera@emp.com", "meera123", "examiner"),
    ("Arjun", "arjun@emp.com", "arjun123", "student"),
    ("Kavya", "kavya@emp.com", "kavya123", "student"),
]


def seed_users():
    for name, email, password, role in DEMO_USERS:
        if User.query.filter_by(email=email).first() is None:
            db.session.add(User(name=name, email=email,
                                password_hash=generate_password_hash(password),
                                role=role, status="active"))
            print(f"Seeded {role} -> {email} / {password}")
    db.session.commit()


with app.app_context():
    db.create_all()
    seed_users()


@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for(current_user.role + "_dashboard"))
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role")
        department = request.form.get("department", "").strip()
        phone = request.form.get("phone", "").strip()

        if not name or not email or not password:
            flash("Name, email and password are required.", "danger")
        elif role not in ("student", "examiner"):
            flash("Invalid role.", "danger")
        elif len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("This email is already registered.", "danger")
        else:
            # examiners need approval first
            status = "pending" if role == "examiner" else "active"
            user = User(name=name, email=email, role=role, status=status,
                        password_hash=generate_password_hash(password),
                        department=department, phone=phone)
            db.session.add(user)
            db.session.commit()
            if role == "examiner":
                flash("Registered! Please wait for admin approval before logging in.", "info")
            else:
                flash("Registered! You can log in now.", "success")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()

        if user is None or not check_password_hash(user.password_hash, password):
            flash("Wrong email or password.", "danger")
        elif user.status == "pending":
            flash("Your examiner account is waiting for admin approval.", "warning")
        elif user.status == "inactive":
            flash("Your account has been deactivated. Contact the admin.", "danger")
        else:
            login_user(user)
            return redirect(url_for(user.role + "_dashboard"))
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "info")
    return redirect(url_for("login"))


@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    stats = {
        "Courses": Course.query.count(),
        "Examinations": Exam.query.count(),
        "Examiners": User.query.filter_by(role="examiner").count(),
        "Students": User.query.filter_by(role="student").count(),
        "Slots": Slot.query.count(),
        "Bookings": Booking.query.count(),
    }
    pending = User.query.filter_by(role="examiner", status="pending").all()
    recent = Booking.query.order_by(Booking.booked_at.desc()).limit(5).all()
    return render_template("admin/dashboard.html", stats=stats, pending=pending, recent=recent)


@app.route("/admin/courses", methods=["GET", "POST"])
@role_required("admin")
def admin_courses():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        if not code or not name:
            flash("Course code and name are required.", "danger")
        elif Course.query.filter_by(code=code).first():
            flash("A course with this code already exists.", "danger")
        else:
            db.session.add(Course(code=code, name=name,
                                  description=request.form.get("description", "").strip(),
                                  status=request.form.get("status", "active")))
            db.session.commit()
            flash("Course added.", "success")
        return redirect(url_for("admin_courses"))
    courses = Course.query.order_by(Course.code).all()
    return render_template("admin/courses.html", courses=courses, edit=None)


@app.route("/admin/courses/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_edit_course(course_id):
    course = db.get_or_404(Course, course_id)
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        other = Course.query.filter_by(code=code).first()
        if not code or not name:
            flash("Course code and name are required.", "danger")
        elif other and other.id != course.id:
            flash("Another course already uses this code.", "danger")
        else:
            course.code = code
            course.name = name
            course.description = request.form.get("description", "").strip()
            course.status = request.form.get("status", "active")
            db.session.commit()
            flash("Course updated.", "success")
            return redirect(url_for("admin_courses"))
    courses = Course.query.order_by(Course.code).all()
    return render_template("admin/courses.html", courses=courses, edit=course)


@app.route("/admin/courses/<int:course_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_course(course_id):
    course = db.get_or_404(Course, course_id)
    if course.exams:
        flash("Cannot delete a course that has examinations. Mark it inactive instead.", "warning")
    else:
        db.session.delete(course)
        db.session.commit()
        flash("Course deleted.", "success")
    return redirect(url_for("admin_courses"))


@app.route("/admin/exams")
@role_required("admin")
def admin_exams():
    exams = Exam.query.order_by(Exam.id.desc()).all()
    return render_template("admin/exams.html", exams=exams, statuses=EXAM_STATUSES)


def fill_exam_from_form(exam):
    f = request.form
    try:
        course_id = int(f.get("course_id"))
        duration = int(f.get("duration"))
        max_marks = int(f.get("max_marks"))
    except (TypeError, ValueError):
        return "Course, duration and maximum marks must be valid numbers."
    if db.session.get(Course, course_id) is None:
        return "Choose a valid course."
    name = f.get("name", "").strip()
    if not name:
        return "Examination name is required."
    if f.get("exam_type") not in EXAM_TYPES:
        return "Choose a valid examination type."
    if duration <= 0 or max_marks <= 0:
        return "Duration and maximum marks must be more than 0."

    sc_start = parse_datetime(f.get("slot_creation_start"))
    sc_end = parse_datetime(f.get("slot_creation_end"))
    b_start = parse_datetime(f.get("booking_start"))
    b_end = parse_datetime(f.get("booking_end"))
    if sc_start and sc_end and sc_start >= sc_end:
        return "Slot creation end must be after slot creation start."
    if b_start and b_end and b_start >= b_end:
        return "Booking end must be after booking start."
    if sc_end and b_start and b_start < sc_end:
        return "Booking cannot start before slot creation ends."

    exam.course_id = course_id
    exam.name = name
    exam.exam_type = f.get("exam_type")
    exam.duration = duration
    exam.max_marks = max_marks
    exam.slot_creation_start = sc_start
    exam.slot_creation_end = sc_end
    exam.booking_start = b_start
    exam.booking_end = b_end
    return None


@app.route("/admin/exams/new", methods=["GET", "POST"])
@role_required("admin")
def admin_new_exam():
    exam = Exam()
    if request.method == "POST":
        error = fill_exam_from_form(exam)
        if error:
            flash(error, "danger")
        else:
            db.session.add(exam)
            db.session.commit()
            flash("Examination created. Now add its rubric.", "success")
            return redirect(url_for("admin_rubrics", exam_id=exam.id))
    courses = Course.query.filter_by(status="active").all()
    return render_template("admin/exam_form.html", exam=None, courses=courses, types=EXAM_TYPES)


@app.route("/admin/exams/<int:exam_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def admin_edit_exam(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    if request.method == "POST":
        error = fill_exam_from_form(exam)
        if error:
            db.session.rollback()
            flash(error, "danger")
        else:
            db.session.commit()
            flash("Examination updated.", "success")
            return redirect(url_for("admin_exams"))
    courses = Course.query.all()
    return render_template("admin/exam_form.html", exam=exam, courses=courses, types=EXAM_TYPES)


@app.route("/admin/exams/<int:exam_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_exam(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    if exam.slots:
        flash("This exam already has slots, so it is kept for history. Close it instead.", "warning")
    else:
        ExamExaminer.query.filter_by(exam_id=exam.id).delete()
        db.session.delete(exam)
        db.session.commit()
        flash("Examination deleted.", "success")
    return redirect(url_for("admin_exams"))


@app.route("/admin/exams/<int:exam_id>/status", methods=["POST"])
@role_required("admin")
def admin_exam_status(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    new_status = request.form.get("status")
    if new_status not in EXAM_STATUSES:
        flash("Invalid status.", "danger")
    elif new_status == "Booking Open" and not exam.slots:
        flash("No slots exist yet, so booking cannot be opened.", "warning")
    else:
        exam.status = new_status
        if new_status == "Completed":
            for slot in exam.slots:
                if slot.status != "Cancelled":
                    slot.status = "Completed"
        db.session.commit()
        flash(f"'{exam.name}' is now {new_status}.", "success")
    return redirect(request.referrer or url_for("admin_exams"))


@app.route("/admin/exams/<int:exam_id>/publish", methods=["POST"])
@role_required("admin")
def admin_publish(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    exam.results_published = not exam.results_published
    db.session.commit()
    flash("Results published." if exam.results_published else "Results hidden from students.", "success")
    return redirect(url_for("admin_exams"))


@app.route("/admin/exams/<int:exam_id>/rubrics", methods=["GET", "POST"])
@role_required("admin")
def admin_rubrics(exam_id):
    exam = db.get_or_404(Exam, exam_id)
    if request.method == "POST":
        criterion = request.form.get("criterion", "").strip()
        try:
            max_marks = int(request.form.get("max_marks"))
            weightage = float(request.form.get("weightage") or 1)
        except (TypeError, ValueError):
            max_marks = 0
            weightage = 0
        used = sum(r.max_marks for r in exam.rubrics)
        if not criterion or max_marks <= 0 or weightage <= 0:
            flash("Enter a criterion name and positive marks/weightage.", "danger")
        elif used + max_marks > exam.max_marks:
            flash(f"Rubric total would be more than the exam maximum ({exam.max_marks}).", "danger")
        else:
            db.session.add(Rubric(exam_id=exam.id, criterion=criterion, max_marks=max_marks,
                                  weightage=weightage,
                                  description=request.form.get("description", "").strip()))
            db.session.commit()
            flash("Criterion added.", "success")
        return redirect(url_for("admin_rubrics", exam_id=exam.id))
    total = sum(r.max_marks for r in exam.rubrics)
    return render_template("admin/rubrics.html", exam=exam, total=total)


@app.route("/admin/rubrics/<int:rubric_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_rubric(rubric_id):
    rubric = db.get_or_404(Rubric, rubric_id)
    exam_id = rubric.exam_id
    if EvaluationScore.query.filter_by(rubric_id=rubric.id).first():
        flash("Students have already been marked on this criterion, so it cannot be deleted.", "warning")
    else:
        db.session.delete(rubric)
        db.session.commit()
        flash("Criterion removed.", "success")
    return redirect(url_for("admin_rubrics", exam_id=exam_id))


@app.route("/admin/examiners")
@role_required("admin")
def admin_examiners():
    examiners = User.query.filter_by(role="examiner").order_by(User.status, User.name).all()
    exams = Exam.query.filter(Exam.status != "Completed").all()
    assignments = ExamExaminer.query.all()
    return render_template("admin/examiners.html", examiners=examiners, exams=exams,
                           assignments=assignments)


@app.route("/admin/examiners/<int:user_id>/<action>", methods=["POST"])
@role_required("admin")
def admin_examiner_action(user_id, action):
    examiner = db.get_or_404(User, user_id)
    if examiner.role != "examiner":
        abort(400)
    if action == "approve" or action == "activate":
        examiner.status = "active"
    elif action == "deactivate":
        examiner.status = "inactive"
    else:
        abort(400)
    db.session.commit()
    flash(f"{examiner.name} is now {examiner.status}.", "success")
    return redirect(request.referrer or url_for("admin_examiners"))


@app.route("/admin/assign", methods=["POST"])
@role_required("admin")
def admin_assign():
    try:
        exam_id = int(request.form.get("exam_id"))
        examiner_id = int(request.form.get("examiner_id"))
    except (TypeError, ValueError):
        abort(400)
    examiner = db.get_or_404(User, examiner_id)
    db.get_or_404(Exam, exam_id)
    if examiner.role != "examiner" or examiner.status != "active":
        flash("Only active examiners can be assigned.", "danger")
    elif ExamExaminer.query.filter_by(exam_id=exam_id, examiner_id=examiner_id).first():
        flash("Already assigned.", "info")
    else:
        db.session.add(ExamExaminer(exam_id=exam_id, examiner_id=examiner_id))
        db.session.commit()
        flash("Examiner assigned.", "success")
    return redirect(url_for("admin_examiners"))


@app.route("/admin/assign/<int:assign_id>/remove", methods=["POST"])
@role_required("admin")
def admin_unassign(assign_id):
    a = db.get_or_404(ExamExaminer, assign_id)
    has_slots = Slot.query.filter_by(exam_id=a.exam_id, examiner_id=a.examiner_id).first()
    if has_slots:
        flash("This examiner already made slots for the exam. Use 'change examiner' on the slots instead.", "warning")
    else:
        db.session.delete(a)
        db.session.commit()
        flash("Assignment removed.", "success")
    return redirect(url_for("admin_examiners"))


@app.route("/admin/students")
@role_required("admin")
def admin_students():
    students = User.query.filter_by(role="student").order_by(User.name).all()
    return render_template("admin/students.html", students=students)


@app.route("/admin/slots")
@role_required("admin")
def admin_slots():
    slots = Slot.query.order_by(Slot.date.desc(), Slot.start_time).all()
    examiners = User.query.filter_by(role="examiner", status="active").all()
    return render_template("admin/slots.html", slots=slots, examiners=examiners)


@app.route("/admin/slots/<int:slot_id>/change-examiner", methods=["POST"])
@role_required("admin")
def admin_change_examiner(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    try:
        new_id = int(request.form.get("examiner_id"))
    except (TypeError, ValueError):
        abort(400)
    examiner = db.get_or_404(User, new_id)
    if examiner.role != "examiner" or examiner.status != "active":
        flash("Choose an active examiner.", "danger")
    else:
        slot.examiner_id = examiner.id
        if not ExamExaminer.query.filter_by(exam_id=slot.exam_id, examiner_id=examiner.id).first():
            db.session.add(ExamExaminer(exam_id=slot.exam_id, examiner_id=examiner.id))
        db.session.commit()
        flash(f"Slot #{slot.id} now assigned to {examiner.name}.", "success")
    return redirect(url_for("admin_slots"))


@app.route("/admin/bookings")
@role_required("admin")
def admin_bookings():
    status = request.args.get("status", "")
    query = Booking.query
    if status:
        query = query.filter_by(status=status)
    bookings = query.order_by(Booking.booked_at.desc()).all()
    return render_template("admin/bookings.html", bookings=bookings, status=status)


@app.route("/admin/bookings/<int:booking_id>/reschedule", methods=["GET", "POST"])
@role_required("admin")
def admin_reschedule(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.status != "Booked":
        flash("Only active bookings can be rescheduled.", "warning")
        return redirect(url_for("admin_bookings"))

    if request.method == "POST":
        try:
            new_slot = db.get_or_404(Slot, int(request.form.get("slot_id")))
        except (TypeError, ValueError):
            abort(400)
        if new_slot.exam_id != booking.exam_id:
            flash("The new slot must be for the same examination.", "danger")
        elif new_slot.id == booking.slot_id:
            flash("That is the current slot.", "info")
        elif new_slot.status != "Available" or new_slot.available_seats <= 0:
            flash("That slot has no free seats.", "danger")
        else:
            old_slot = booking.slot
            old_slot.booked_count -= 1
            if old_slot.status == "Full":
                old_slot.status = "Available"
            booking.slot_id = new_slot.id
            new_slot.booked_count += 1
            if new_slot.booked_count >= new_slot.capacity:
                new_slot.status = "Full"
            db.session.commit()
            flash("Booking rescheduled.", "success")
            return redirect(url_for("admin_bookings"))

    options = Slot.query.filter(Slot.exam_id == booking.exam_id, Slot.id != booking.slot_id,
                                Slot.status == "Available").all()
    return render_template("admin/reschedule.html", booking=booking, options=options)


@app.route("/admin/search")
@role_required("admin")
def admin_search():
    q = request.args.get("q", "").strip()
    results = {"students": [], "examiners": [], "exams": [], "bookings": []}
    if q:
        like = f"%{q}%"
        id_match = int(q) if q.isdigit() else -1
        users = User.query.filter((User.name.ilike(like)) | (User.email.ilike(like)) |
                                  (User.id == id_match)).all()
        results["students"] = [u for u in users if u.role == "student"]
        results["examiners"] = [u for u in users if u.role == "examiner"]
        results["exams"] = Exam.query.filter((Exam.name.ilike(like)) | (Exam.id == id_match)).all()
        results["bookings"] = (Booking.query.join(User, Booking.student_id == User.id)
                               .filter((Booking.id == id_match) | (User.name.ilike(like))).all())
    return render_template("admin/search.html", q=q, results=results)


def my_exam_ids():
    return [a.exam_id for a in ExamExaminer.query.filter_by(examiner_id=current_user.id).all()]


@app.route("/examiner")
@role_required("examiner")
def examiner_dashboard():
    exams = Exam.query.filter(Exam.id.in_(my_exam_ids())).all()
    slots = Slot.query.filter_by(examiner_id=current_user.id).all()
    booked = sum(s.booked_count for s in slots)
    pending = (Booking.query.join(Slot).filter(Slot.examiner_id == current_user.id,
                                               Booking.status == "Booked").all())
    pending = [b for b in pending if b.evaluation is None]
    return render_template("examiner/dashboard.html", exams=exams, slots=slots,
                           booked=booked, pending=pending, slot_creation_open=slot_creation_open)


@app.route("/examiner/slots", methods=["GET", "POST"])
@role_required("examiner")
def examiner_slots():
    allowed = my_exam_ids()
    if request.method == "POST":
        error = save_slot(Slot(examiner_id=current_user.id), allowed, new=True)
        if error:
            flash(error, "danger")
        else:
            flash("Slot created.", "success")
        return redirect(url_for("examiner_slots"))
    exams = Exam.query.filter(Exam.id.in_(allowed)).all()
    open_exams = [e for e in exams if slot_creation_open(e)]
    slots = Slot.query.filter_by(examiner_id=current_user.id).order_by(Slot.date, Slot.start_time).all()
    return render_template("examiner/slots.html", slots=slots, open_exams=open_exams,
                           edit=None, slot_editable=slot_editable)


def save_slot(slot, allowed_exam_ids, new):
    f = request.form
    try:
        exam_id = int(f.get("exam_id")) if new else slot.exam_id
        date = datetime.strptime(f.get("date"), "%Y-%m-%d").date()
        start = datetime.strptime(f.get("start_time"), "%H:%M").time()
        end = datetime.strptime(f.get("end_time"), "%H:%M").time()
        capacity = int(f.get("capacity"))
    except (TypeError, ValueError):
        return "Please fill every field correctly."

    exam = db.session.get(Exam, exam_id)
    if exam is None or exam_id not in allowed_exam_ids:
        return "You are not assigned to this examination."
    if new and not slot_creation_open(exam):
        return "Slot creation is closed for this examination."
    if not new and not slot_editable(slot):
        return "This slot can no longer be changed."
    if end <= start:
        return "End time must be after start time."
    if capacity < 1 or capacity > 100:
        return "Capacity must be between 1 and 100."
    if date < datetime.now().date():
        return "The slot date cannot be in the past."


    slot.exam_id = exam_id
    slot.date = date
    slot.start_time = start
    slot.end_time = end
    slot.capacity = capacity
    if new:
        db.session.add(slot)
    db.session.commit()
    return None


@app.route("/examiner/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@role_required("examiner")
def examiner_edit_slot(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    if slot.examiner_id != current_user.id:
        abort(403)
    if not slot_editable(slot):
        flash("Booking has started (or the slot has bookings), so it cannot be edited.", "warning")
        return redirect(url_for("examiner_slots"))
    if request.method == "POST":
        error = save_slot(slot, my_exam_ids(), new=False)
        if error:
            db.session.rollback()
            flash(error, "danger")
        else:
            flash("Slot updated.", "success")
            return redirect(url_for("examiner_slots"))
    slots = Slot.query.filter_by(examiner_id=current_user.id).order_by(Slot.date, Slot.start_time).all()
    return render_template("examiner/slots.html", slots=slots, open_exams=[], edit=slot,
                           slot_editable=slot_editable)


@app.route("/examiner/slots/<int:slot_id>/delete", methods=["POST"])
@role_required("examiner")
def examiner_delete_slot(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    if slot.examiner_id != current_user.id:
        abort(403)
    if not slot_editable(slot):
        flash("This slot can no longer be removed.", "warning")
    else:
        db.session.delete(slot)
        db.session.commit()
        flash("Slot removed.", "success")
    return redirect(url_for("examiner_slots"))


@app.route("/examiner/slots/<int:slot_id>/students")
@role_required("examiner")
def examiner_slot_students(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    if slot.examiner_id != current_user.id:
        abort(403)
    bookings = [b for b in slot.bookings if b.status != "Cancelled"]
    return render_template("examiner/slot_students.html", slot=slot, bookings=bookings)


@app.route("/examiner/evaluate/<int:booking_id>", methods=["GET", "POST"])
@role_required("examiner")
def examiner_evaluate(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    # only your own slots
    if booking.slot.examiner_id != current_user.id:
        abort(403)
    if booking.status == "Cancelled":
        flash("This booking was cancelled.", "warning")
        return redirect(url_for("examiner_slot_students", slot_id=booking.slot_id))
    exam = booking.exam
    if not exam.rubrics:
        flash("The admin has not set a rubric for this exam yet.", "warning")
        return redirect(url_for("examiner_slot_students", slot_id=booking.slot_id))
    if exam.results_published:
        flash("Results are already published, marks are locked.", "info")

    if request.method == "POST" and not exam.results_published:
        marks = {}
        for r in exam.rubrics:
            try:
                value = float(request.form.get(f"rubric_{r.id}", ""))
            except ValueError:
                flash(f"Enter marks for '{r.criterion}'.", "danger")
                return redirect(request.url)
            if value < 0 or value > r.max_marks:
                flash(f"Marks for '{r.criterion}' must be between 0 and {r.max_marks}.", "danger")
                return redirect(request.url)
            marks[r.id] = value

        evaluation = booking.evaluation
        if evaluation is None:
            evaluation = Evaluation(booking_id=booking.id)
            db.session.add(evaluation)
        else:
            evaluation.scores.clear()
        for rubric_id, value in marks.items():
            evaluation.scores.append(EvaluationScore(rubric_id=rubric_id, marks=value))
        evaluation.total_marks = sum(marks.values())
        evaluation.remarks = request.form.get("remarks", "").strip()
        evaluation.evaluated_at = datetime.now()
        booking.status = "Completed"
        db.session.commit()
        flash("Marks submitted.", "success")
        return redirect(url_for("examiner_slot_students", slot_id=booking.slot_id))

    existing = {}
    if booking.evaluation:
        existing = {s.rubric_id: s.marks for s in booking.evaluation.scores}
    return render_template("examiner/evaluate.html", booking=booking, exam=exam, existing=existing)


@app.route("/student")
@role_required("student")
def student_dashboard():
    my_bookings = Booking.query.filter_by(student_id=current_user.id).all()
    active = [b for b in my_bookings if b.status == "Booked"]
    booked_exam_ids = [b.exam_id for b in active]
    open_exams = [e for e in Exam.query.filter_by(status="Booking Open").all() if booking_open(e)]
    available = [e for e in open_exams if e.id not in booked_exam_ids]
    open_slots = sum(1 for e in available for s in e.slots if s.status == "Available")
    today = datetime.now().date()
    upcoming = sorted([b for b in active if b.slot.date >= today], key=lambda b: (b.slot.date, b.slot.start_time))
    results = [b for b in my_bookings if b.evaluation and b.exam.results_published]
    return render_template("student/dashboard.html", available=available, open_slots=open_slots,
                           upcoming=upcoming, active=active, results=results)


@app.route("/student/exams")
@role_required("student")
def student_exams():
    q = request.args.get("q", "").strip()
    exam_type = request.args.get("type", "")
    query = Exam.query.join(Course).filter(Exam.status != "Draft")
    if q:
        like = f"%{q}%"
        query = query.filter((Exam.name.ilike(like)) | (Course.name.ilike(like)) | (Course.code.ilike(like)))
    if exam_type:
        query = query.filter(Exam.exam_type == exam_type)
    exams = query.all()
    booked = {b.exam_id: b for b in Booking.query.filter_by(student_id=current_user.id, status="Booked").all()}
    return render_template("student/exams.html", exams=exams, q=q, exam_type=exam_type,
                           types=EXAM_TYPES, booked=booked, booking_open=booking_open)


@app.route("/student/book/<int:slot_id>", methods=["POST"])
@role_required("student")
def student_book(slot_id):
    slot = db.get_or_404(Slot, slot_id)
    exam = slot.exam
    already = Booking.query.filter_by(student_id=current_user.id, exam_id=exam.id, status="Booked").first()

    if not booking_open(exam):
        flash("Booking is not open for this examination.", "danger")
    elif already:
        flash("You already have a booking for this examination.", "warning")
    elif slot.status != "Available" or slot.available_seats <= 0:
        flash("Sorry, this slot is full.", "danger")
    else:
        db.session.add(Booking(student_id=current_user.id, slot_id=slot.id, exam_id=exam.id))
        slot.booked_count += 1
        if slot.booked_count >= slot.capacity:
            slot.status = "Full"
        db.session.commit()
        flash("Slot booked!", "success")
        return redirect(url_for("student_bookings"))
    return redirect(url_for("student_exams"))


@app.route("/student/bookings")
@role_required("student")
def student_bookings():
    bookings = (Booking.query.filter_by(student_id=current_user.id)
                .order_by(Booking.booked_at.desc()).all())
    return render_template("student/bookings.html", bookings=bookings, booking_open=booking_open)


@app.route("/student/bookings/<int:booking_id>/cancel", methods=["POST"])
@role_required("student")
def student_cancel(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.student_id != current_user.id:
        abort(403)
    if booking.status != "Booked":
        flash("This booking cannot be cancelled.", "warning")
    elif not booking_open(booking.exam):
        flash("The booking deadline has passed, so you cannot cancel now.", "danger")
    else:
        booking.status = "Cancelled"  # keep row for history
        slot = booking.slot
        slot.booked_count -= 1
        if slot.status == "Full":
            slot.status = "Available"
        db.session.commit()
        flash("Booking cancelled.", "info")
    return redirect(url_for("student_bookings"))


@app.route("/student/results")
@role_required("student")
def student_results():
    bookings = Booking.query.filter_by(student_id=current_user.id).all()
    results = [b for b in bookings if b.evaluation and b.exam.results_published]
    return render_template("student/results.html", results=results)


@app.route("/student/profile", methods=["GET", "POST"])
@role_required("student")
def student_profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        new_password = request.form.get("new_password", "")
        if not name:
            flash("Name cannot be empty.", "danger")
        elif new_password and len(new_password) < 6:
            flash("New password must be at least 6 characters.", "danger")
        else:
            current_user.name = name
            current_user.phone = request.form.get("phone", "").strip()
            if new_password:
                current_user.password_hash = generate_password_hash(new_password)
            db.session.commit()
            flash("Profile updated.", "success")
        return redirect(url_for("student_profile"))
    return render_template("student/profile.html")


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, message="You are not allowed to open this page."), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message="Page not found."), 404


from api import api
app.register_blueprint(api)

if __name__ == "__main__":
    app.run(debug=True)
