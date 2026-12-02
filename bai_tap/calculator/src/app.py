import os
import re
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
from pathlib import Path

from flask import Flask, render_template, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import func

app = Flask(__name__)

TEXT = {"Content-Type": "text/plain; charset=utf-8"}

class Base(DeclarativeBase):
    pass

db = SQLAlchemy(model_class=Base)

# Đảm bảo thư mục instance tồn tại (ngang hàng với thư mục src/)
instance_dir = Path(__file__).resolve().parent.parent / "instance"
instance_dir.mkdir(exist_ok=True)

app.config["SECRET_KEY"] = "dev-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{instance_dir / 'qlsv.db'}"

db.init_app(app)


class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    mssv = db.Column(db.String(10), unique=True)
    name = db.Column(db.String(100))
    gpa = db.Column(db.Float, default=0.0)

    def __repr__(self):
        return f"<Student {self.mssv} {self.name}>"


DECIMAL_PATTERN = re.compile(r"[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)")
OPERATIONS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a / b,
}


@app.route("/", methods=["GET", "POST"])
@app.route("/calculator", methods=["GET", "POST"])
def calculator():
    values = {name: request.form.get(name, "") for name in ("a", "b", "op")}
    errors = {}
    numbers = {}
    result = None

    if request.method == "POST":
        for name in ("a", "b"):
            raw = values[name].strip()
            if not raw:
                errors[name] = f"Please enter number {name.upper()}."
            elif len(raw) > 100:
                errors[name] = "Please enter no more than 100 characters."
            elif not DECIMAL_PATTERN.fullmatch(raw):
                errors[name] = "Invalid number. Use . or , as the decimal separator."
            else:
                numbers[name] = Decimal(raw.replace(",", "."))

        if values["op"] not in OPERATIONS:
            errors["op"] = "Please select +, -, * or /."
        if values["op"] == "/" and numbers.get("b") == 0:
            errors["b"] = "Cannot divide by zero. Please enter a nonzero B."

        if not errors:
            try:
                with localcontext() as context:
                    context.prec = 200
                    answer = OPERATIONS[values["op"]](numbers["a"], numbers["b"])
                    context.prec = max(200, answer.adjusted() + 3)
                    answer = answer.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                    if answer == 0:
                        answer = abs(answer)
                    result = format(answer, ".1f")
            except DecimalException:
                errors["op"] = "Unable to calculate with these values."

    return render_template(
        "calculator/index.html", values=values, errors=errors, result=result
    )


SCORE_FIELDS = (
    ("attendance", "Attendance", "10%"),
    ("midterm", "Midterm", "30%"),
    ("final", "Final exam", "60%"),
)


def validate_score(raw):
    """Trả về (điểm, lỗi) cho mọi ô điểm trong khoảng 0–10."""
    raw = raw.strip()
    if not raw:
        return None, "Please enter a score."
    if len(raw) > 100:
        return None, "Please enter no more than 100 characters."
    if not DECIMAL_PATTERN.fullmatch(raw):
        return None, "Invalid score. Use . or , as the decimal separator."
    score = Decimal(raw.replace(",", "."))
    if not Decimal("0") <= score <= Decimal("10"):
        return None, "Score must be between 0 and 10."
    return score, None


@app.route("/course-grade", methods=["GET", "POST"])
def course_grade():
    values = {name: request.form.get(name, "") for name, _, _ in SCORE_FIELDS}
    errors = {}
    scores = {}
    result = None
    if request.method == "POST":
        for name, _, _ in SCORE_FIELDS:
            score, error = validate_score(values[name])
            if error:
                errors[name] = error
            else:
                scores[name] = score
        if not errors:
            with localcontext() as context:
                context.prec = 200
                total = (
                    scores["attendance"] * Decimal("0.1")
                    + scores["midterm"] * Decimal("0.3")
                    + scores["final"] * Decimal("0.6")
                ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            letter = "F"
            if scores["final"] < 1:
                letter = "F (Automatic fail)"
            else:
                for threshold, grade in (
                    ("8.5", "A"), ("7.0", "B"), ("5.5", "C"), ("4.0", "D")
                ):
                    if total >= Decimal(threshold):
                        letter = grade
                        break
            result = {"total": format(abs(total), ".1f"), "letter": letter}
    return render_template(
        "course_grade/index.html", fields=SCORE_FIELDS,
        values=values, errors=errors, result=result,
    )


BMI_FIELDS = (
    ("height", "Height", "cm", 50, 250),
    ("weight", "Weight", "kg", 10, 300),
)


def validate_measurement(raw, label, minimum, maximum):
    raw = raw.strip()
    if not raw:
        return None, f"Please enter your {label.lower()}."
    if len(raw) > 100:
        return None, "Please enter no more than 100 characters."
    if not DECIMAL_PATTERN.fullmatch(raw):
        return None, "Invalid number. Use . or , as the decimal separator."
    value = Decimal(raw.replace(",", "."))
    if not minimum <= value <= maximum:
        return None, f"{label} must be between {minimum} and {maximum}."
    return value, None


@app.route("/bmi", methods=["GET", "POST"])
def bmi():
    values = {name: request.form.get(name, "") for name, *_ in BMI_FIELDS}
    errors = {}
    measurements = {}
    result = None
    if request.method == "POST":
        for name, label, unit, minimum, maximum in BMI_FIELDS:
            value, error = validate_measurement(values[name], label, minimum, maximum)
            if error:
                errors[name] = error
            else:
                measurements[name] = value
        if not errors:
            with localcontext() as context:
                context.prec = 220
                height_squared = (measurements["height"] / 100) ** 2
                # Compare before rounding, including at category boundaries.
                weight = measurements["weight"]
                if weight < Decimal("18.5") * height_squared:
                    category, color = "Underweight", "warning"
                elif weight < Decimal("23") * height_squared:
                    category, color = "Normal", "normal"
                elif weight < Decimal("25") * height_squared:
                    category, color = "Overweight", "warning"
                else:
                    category, color = "Obese", "danger"

                def rounded(value):
                    return format(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), ".1f")

                result = {
                    "bmi": rounded(weight / height_squared),
                    "category": category,
                    "color": color,
                    "show_weight_range": (
                        Decimal("18.5") * height_squared <= weight
                        <= Decimal("22.9") * height_squared
                    ),
                    "weight_min": rounded(Decimal("18.5") * height_squared),
                    "weight_max": rounded(Decimal("22.9") * height_squared),
                }
    return render_template(
        "bmi/index.html", fields=BMI_FIELDS, values=values, errors=errors, result=result
    )


@app.route("/them-mau")
def them_mau():
    """Seeding data: tạo 5 bạn sinh viên mẫu, trả về văn bản thuần"""
    try:
        students = [
            Student(mssv="MSSV001", name="Nguyen Van A", gpa=3.5),
            Student(mssv="MSSV002", name="Tran Thi B", gpa=3.2),
            Student(mssv="MSSV003", name="Le Van C", gpa=3.8),
            Student(mssv="MSSV004", name="Pham Thi D", gpa=2.9),
            Student(mssv="MSSV005", name="Hoang Van E", gpa=3.0),
        ]

        existing = {s.mssv for s in Student.query.all()}
        added = 0
        for s in students:
            if s.mssv not in existing:
                db.session.add(s)
                added += 1

        db.session.commit()

        return (
            f"Đã thêm {added} sinh viên mẫu.\n"
            f"Tổng hiện có {Student.query.count()} sinh viên trong cơ sở dữ liệu.",
            200,
            TEXT,
        )

    except Exception as e:
        return (
            f"Lỗi: {str(e)}",
            404,
            TEXT,
        )


@app.get("/thu-truy-van")
def try_queries():
    if db.session.scalar(
        db.select(func.count(Student.id))) == 0:
        return "Chưa có dữ liệu, hãy mở /them-mau trước.", 200, TEXT
    lines = []
    lines.append(f"1. get(3): {db.session.get(Student, 3)}")
    lines.append(f"2. get(99): {db.session.get(Student, 99)}")
    everyone = db.session.execute(
        db.select(Student)).scalars().all()
    lines.append(f"3. Tất cả: {len(everyone)} sinh viên")
    stmt = (db.select(Student)
            .where(Student.gpa >= 8)
            .order_by(Student.gpa.desc()))
    good = db.session.execute(stmt).scalars().all()
    lines.append(f"4. Điểm >= 8: {good}")
    binh = db.session.scalar(db.select(Student)
                             .filter_by(mssv="23T1020002"))
    lines.append(f"5. MSSV 23T1020002: {binh}")
    count = db.session.scalar(
        db.select(func.count(Student.id)))
    avg = db.session.scalar(db.select(func.avg(Student.gpa)))
    if avg is not None:
        lines.append(f"6. Số SV: {count}, điểm TB: {avg:.2f}")
    else:
        lines.append(f"6. Số SV: {count}, điểm TB: Chưa có dữ liệu")
    return "\n".join(lines), 200, TEXT


@app.route("/sinh-vien")
def sinh_vien():
    """Trang hiển thị bảng sinh viên (trống, sẽ điền sau)"""
    students = []
    return render_template("students/index.html", students=students)


# Tạo bảng trong cơ sở dữ liệu
with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(debug=True)
