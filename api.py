from flask import Blueprint, jsonify, abort
from flask_login import login_required, current_user

from models import Exam, Booking

api = Blueprint("api", __name__, url_prefix="/api")


@api.route("/exams")
@login_required
def exams():
    data = []
    for e in Exam.query.all():
        data.append({
            "id": e.id,
            "course": e.course.code,
            "name": e.name,
            "type": e.exam_type,
            "max_marks": e.max_marks,
            "status": e.status,
            "slots": len(e.slots),
        })
    return jsonify(data)


@api.route("/bookings")
@login_required
def bookings():
    if current_user.role == "admin":
        rows = Booking.query.all()
    elif current_user.role == "student":
        rows = Booking.query.filter_by(student_id=current_user.id).all()
    else:
        abort(403)
    data = []
    for b in rows:
        data.append({
            "id": b.id,
            "student": b.student.name,
            "exam": b.exam.name,
            "slot_id": b.slot_id,
            "status": b.status,
        })
    return jsonify(data)
