"""Ứng dụng Flask cho trang chủ và thực đơn quán cà phê."""

from datetime import datetime

from flask import Flask, abort, render_template, request

from data import MENU, PROMOTIONS, SHOP

app = Flask(__name__)


@app.template_filter("vnd")
def vnd(value):
    """Định dạng tiền Việt, ví dụ 25000 -> 25.000 đ."""
    return f"{value:,.0f}".replace(",", ".") + " đ"


@app.route("/")
def index():
    hour_text = request.args.get("gio")
    if hour_text is None:
        hour = datetime.now().hour
    else:
        try:
            hour = int(hour_text)
        except ValueError:
            abort(400, description="Tham số gio phải là số nguyên từ 0 đến 23.")
        if not 0 <= hour <= 23:
            abort(400, description="Tham số gio phải là số nguyên từ 0 đến 23.")

    is_open = SHOP["open"] <= hour < SHOP["close"]
    return render_template(
        "index.html", shop=SHOP, promotions=PROMOTIONS, hour=hour, is_open=is_open
    )


@app.route("/menu")
def menu():
    page = request.args.get("page", default=1, type=int)
    per_page = 3
    pages = max(1, (len(MENU) + per_page - 1) // per_page)
    if page < 1 or page > pages:
        abort(404)
    start = (page - 1) * per_page
    return render_template(
        "menu.html", shop=SHOP, menu=MENU,
        items=MENU[start:start + per_page], page=page, pages=pages, start=start,
    )


@app.route("/contact")
def contact():
    return render_template("contact.html", shop=SHOP)


@app.route("/khong-co")
def missing_page():
    abort(404)


@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html", shop=SHOP), 404


if __name__ == "__main__":
    app.run(debug=True)
