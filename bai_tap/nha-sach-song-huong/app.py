"""Nhà sách Sông Hương - ứng dụng Flask cho bài tập nhà sách trực tuyến.

Chạy thử: ``python app.py`` hoặc ``flask --app app run``.
Tài khoản quản trị: bài tập chưa yêu cầu đăng nhập, vùng ``/admin`` cần
thêm xác thực trước khi triển khai thật (xem README).
"""

import os
import secrets
import sqlite3
from datetime import datetime
from urllib.parse import urlsplit

import click
from flask import (
    Flask,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from flask_wtf.csrf import CSRFProtect, generate_csrf
from flask_wtf.file import FileAllowed, FileSize
from sqlalchemy import event, or_
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase
from werkzeug.utils import secure_filename
from wtforms import FileField, IntegerField, SelectField, StringField, SubmitField
from wtforms.validators import (
    DataRequired,
    Email,
    Length,
    NumberRange,
    Optional,
    Regexp,
)

from data import SEED_BOOKS, SEED_CATEGORIES


# ---------------------------------------------------------------------------
# Hằng số nghiệp vụ
# ---------------------------------------------------------------------------

STATUS_PENDING = 'Chờ xác nhận'
STATUS_SHIPPING = 'Đang giao'
STATUS_COMPLETED = 'Hoàn tất'
STATUS_CANCELLED = 'Đã hủy'
STATUSES = (STATUS_PENDING, STATUS_SHIPPING, STATUS_COMPLETED, STATUS_CANCELLED)

# Chỉ cho phép chuyển trạng thái theo đúng luồng; trạng thái cuối không đổi được.
TRANSITIONS = {
    STATUS_PENDING: (STATUS_SHIPPING, STATUS_CANCELLED),
    STATUS_SHIPPING: (STATUS_COMPLETED, STATUS_CANCELLED),
    STATUS_COMPLETED: (),
    STATUS_CANCELLED: (),
}

SHIPPING_FEE = 20_000
FREE_SHIPPING_THRESHOLD = 200_000
LOW_STOCK_THRESHOLD = 5

COVER_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
COVER_MAX_BYTES = 2 * 1024 * 1024  # 2MB
CURRENT_YEAR = datetime.now().year


# ---------------------------------------------------------------------------
# Cơ sở dữ liệu
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
migrate = Migrate()
csrf = CSRFProtect()


@event.listens_for(Engine, 'connect')
def enable_foreign_keys(connection, record):
    """Bật khóa ngoại trên SQLite (mặc định SQLite không cưỡng chế)."""
    if isinstance(connection, sqlite3.Connection):
        connection.execute('PRAGMA foreign_keys=ON')


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    # Khóa ràng buộc phân biệt hoa thường, tạo bằng normalize_text().
    name_key = db.Column(db.String(100), nullable=False, unique=True)
    books = db.relationship('Book', back_populates='category')

    def __repr__(self):
        return f'<Category {self.name}>'


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    title_key = db.Column(db.String(200), nullable=False, unique=True)
    author = db.Column(db.String(100), nullable=False)
    publisher = db.Column(db.String(120), nullable=False, default='')
    category_id = db.Column(
        db.Integer,
        db.ForeignKey('category.id', ondelete='RESTRICT'),
        nullable=False,
        index=True,
    )
    category = db.relationship('Category', back_populates='books')
    price = db.Column(db.Integer, nullable=False)
    stock = db.Column(db.Integer, nullable=False, default=0)
    year = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, nullable=False, default='')
    cover = db.Column(db.String(255), nullable=True)
    order_items = db.relationship('OrderItem', back_populates='book')

    __table_args__ = (
        db.CheckConstraint('price >= 1000', name='ck_book_price_min'),
        db.CheckConstraint('stock >= 0', name='ck_book_stock_min'),
        db.CheckConstraint('year >= 1900', name='ck_book_year_min'),
    )

    def __repr__(self):
        return f'<Book {self.title}>'


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(120), nullable=True)
    address = db.Column(db.String(300), nullable=False)
    note = db.Column(db.String(500), nullable=True)
    payment_method = db.Column(db.String(30), nullable=False, default='Tiền mặt khi nhận hàng')
    status = db.Column(db.String(30), nullable=False, default=STATUS_PENDING)
    subtotal = db.Column(db.Integer, nullable=False, default=0)
    shipping_fee = db.Column(db.Integer, nullable=False, default=0)
    total = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    items = db.relationship(
        'OrderItem', back_populates='order', cascade='all, delete-orphan',
        order_by='OrderItem.id',
    )
    history = db.relationship(
        'OrderStatusHistory', back_populates='order', cascade='all, delete-orphan',
        order_by='OrderStatusHistory.created_at',
    )

    def __repr__(self):
        return f'<Order {self.id}>'


class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(
        db.Integer,
        db.ForeignKey('order.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    book_id = db.Column(
        db.Integer,
        db.ForeignKey('book.id', ondelete='RESTRICT'),
        nullable=False,
        index=True,
    )
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Integer, nullable=False)  # giá tại thời điểm đặt
    order = db.relationship('Order', back_populates='items')
    book = db.relationship('Book', back_populates='order_items')

    def __repr__(self):
        return f'<OrderItem {self.id}>'


class OrderStatusHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(
        db.Integer,
        db.ForeignKey('order.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    status = db.Column(db.String(30), nullable=False)
    note = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    order = db.relationship('Order', back_populates='history')


# ---------------------------------------------------------------------------
# Form (Flask-WTF, có CSRF)
# ---------------------------------------------------------------------------


class BookForm(FlaskForm):
    title = StringField('Tên sách', validators=[
        DataRequired(message='Tên sách là bắt buộc.'),
        Length(max=200, message='Tên sách tối đa 200 ký tự.'),
    ])
    author = StringField('Tác giả', validators=[
        DataRequired(message='Tác giả là bắt buộc.'),
        Length(max=100, message='Tác giả tối đa 100 ký tự.'),
    ])
    publisher = StringField('Nhà xuất bản', validators=[Optional(), Length(max=120)])
    category_id = SelectField('Danh mục', coerce=int, validators=[
        DataRequired(message='Hãy chọn danh mục.'),
    ])
    price = IntegerField('Giá (₫)', validators=[
        DataRequired(message='Giá là bắt buộc.'),
        NumberRange(min=1000, message='Giá phải từ 1.000 ₫ trở lên.'),
    ])
    stock = IntegerField('Tồn kho', validators=[
        DataRequired(message='Tồn kho là bắt buộc.'),
        NumberRange(min=0, message='Tồn kho không được nhỏ hơn 0.'),
    ])
    year = IntegerField('Năm xuất bản', validators=[
        DataRequired(message='Năm xuất bản là bắt buộc.'),
        NumberRange(min=1900, max=CURRENT_YEAR,
                    message='Năm xuất bản phải từ 1900 đến năm hiện tại.'),
    ])
    description = StringField('Mô tả', validators=[Optional(), Length(max=5000)])
    cover = FileField('Ảnh bìa (JPG/PNG/WEBP, tối đa 2MB)', validators=[
        Optional(),
        FileAllowed(['jpg', 'jpeg', 'png', 'webp'],
                    'Chỉ chấp nhận ảnh JPG, PNG hoặc WEBP.'),
        FileSize(max_size=COVER_MAX_BYTES, message='Ảnh bìa tối đa 2MB.'),
    ])
    submit = SubmitField('Lưu')


class CategoryForm(FlaskForm):
    name = StringField('Tên danh mục', validators=[
        DataRequired(message='Tên danh mục là bắt buộc.'),
        Length(max=100, message='Tên danh mục tối đa 100 ký tự.'),
    ])
    submit = SubmitField('Lưu')


class CheckoutForm(FlaskForm):
    name = StringField('Họ và tên', validators=[
        DataRequired(message='Họ và tên là bắt buộc.'),
        Length(max=120, message='Họ và tên tối đa 120 ký tự.'),
    ])
    phone = StringField('Số điện thoại', validators=[
        DataRequired(message='Số điện thoại là bắt buộc.'),
        Regexp(r'^0\d{9}$',
               message='Số điện thoại phải gồm đúng 10 chữ số và bắt đầu bằng 0.'),
    ])
    email = StringField('Email (không bắt buộc)', validators=[
        Optional(),
        Email(message='Địa chỉ email không hợp lệ.'),
        Length(max=120, message='Email tối đa 120 ký tự.'),
    ])
    address = StringField('Địa chỉ nhận hàng', validators=[
        DataRequired(message='Địa chỉ nhận hàng là bắt buộc.'),
        Length(max=300, message='Địa chỉ tối đa 300 ký tự.'),
    ])
    note = StringField('Ghi chú', validators=[Optional(), Length(max=500)])
    payment_method = SelectField('Phương thức thanh toán', choices=[
        ('Tiền mặt khi nhận hàng', 'Tiền mặt khi nhận hàng'),
        ('Chuyển khoản', 'Chuyển khoản'),
    ], validators=[DataRequired()])
    submit = SubmitField('Đặt hàng')


class OrderStatusForm(FlaskForm):
    status = SelectField('Trạng thái', validators=[
        DataRequired(message='Hãy chọn trạng thái.'),
    ])
    submit = SubmitField('Cập nhật')


# ---------------------------------------------------------------------------
# Tiện ích
# ---------------------------------------------------------------------------


def normalize_text(value):
    """Chuẩn hóa để so sánh không phân biệt hoa thường và khoảng trắng."""
    return ' '.join((value or '').strip().split()).casefold()


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def safe_redirect(target, default):
    """Chỉ chấp nhận đường dẫn nội bộ, tránh open redirect."""
    if target:
        parts = urlsplit(target)
        if target.startswith('/') and not target.startswith('//') and parts.netloc == '':
            return target
    return default


def get_cart():
    """Đọc giỏ hàng; session chỉ lưu {book_id: quantity}, không lưu giá."""
    raw = session.get('cart')
    if not isinstance(raw, dict):
        return {}
    cart = {}
    for key, quantity in raw.items():
        book_id = _int_or_none(key)
        qty = _int_or_none(quantity)
        if book_id is None or qty is None or book_id <= 0 or qty <= 0:
            continue
        cart[book_id] = cart.get(book_id, 0) + qty
    return cart


def save_cart(cart):
    session['cart'] = {str(book_id): int(qty) for book_id, qty in cart.items() if qty > 0}
    session.modified = True


def cart_items():
    """Trả về các dòng giỏ hàng kèm thông tin sách và thành tiền tính từ DB."""
    cart = get_cart()
    if not cart:
        return []
    books = db.session.scalars(
        db.select(Book).where(Book.id.in_(cart.keys())).order_by(Book.id)
    ).all()
    items = []
    for book in books:
        quantity = cart.get(book.id, 0)
        if quantity > 0:
            items.append({
                'book': book,
                'quantity': quantity,
                'line_total': book.price * quantity,
            })
    return items


def cart_count():
    return sum(item['quantity'] for item in cart_items())


def cart_subtotal():
    return sum(item['line_total'] for item in cart_items())


def shipping_for(subtotal):
    if subtotal <= 0:
        return 0
    return 0 if subtotal >= FREE_SHIPPING_THRESHOLD else SHIPPING_FEE


def _image_magic_ok(data, ext):
    if ext in ('.jpg', '.jpeg'):
        return data.startswith(b'\xff\xd8\xff')
    if ext == '.png':
        return data.startswith(b'\x89PNG\r\n\x1a\n')
    if ext == '.webp':
        return len(data) >= 12 and data[0:4] == b'RIFF' and data[8:12] == b'WEBP'
    return False


def save_cover_file(file_storage):
    """Lưu ảnh bìa dưới tên ngẫu nhiên; trả về tên file đã lưu."""
    filename = secure_filename(file_storage.filename or '')
    ext = os.path.splitext(filename)[1].lower()
    if ext not in COVER_EXTENSIONS:
        raise ValueError('Chỉ chấp nhận ảnh định dạng JPG, PNG hoặc WEBP.')
    file_storage.seek(0)
    data = file_storage.read()
    if len(data) > COVER_MAX_BYTES:
        raise ValueError('Ảnh bìa tối đa 2MB.')
    if not _image_magic_ok(data, ext):
        raise ValueError('Tệp ảnh không hợp lệ.')
    new_name = f"{secrets.token_hex(16)}{ext}"
    upload_dir = current_app.config['UPLOAD_FOLDER']
    os.makedirs(upload_dir, exist_ok=True)
    file_storage.seek(0)
    file_storage.save(os.path.join(upload_dir, new_name))
    return new_name


def remove_cover_file(filename):
    if not filename:
        return
    path = os.path.join(current_app.config['UPLOAD_FOLDER'], os.path.basename(filename))
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        current_app.logger.warning('Không xóa được ảnh bìa: %s', path)


def apply_conditions(statement, conditions):
    return statement.where(*conditions) if conditions else statement


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        # Production phải đặt SECRET_KEY qua môi trường. Khi chưa đặt (máy phát
        # triển), sinh khóa ngẫu nhiên cho mỗi tiến trình; không khóa nào nằm trong mã nguồn.
        SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI='sqlite:///songhuong.db',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        UPLOAD_FOLDER=os.path.join(
            os.path.abspath(os.path.dirname(__file__)), 'static', 'covers'
        ),
        # Cho phép form đi kèm ảnh dưới 2MB cộng dữ liệu form; FileSize vẫn kiểm tra 2MB.
        MAX_CONTENT_LENGTH=3 * 1024 * 1024,
        WTF_CSRF_ENABLED=True,
        # Mặc định KHÔNG tự tạo bảng: vòng đời schema do Flask-Migrate quản lý
        # (flask db init/migrate/upgrade). Bật cờ này cho test hoặc chạy nhanh.
        AUTO_CREATE_TABLES=os.environ.get('AUTO_CREATE_TABLES', '').lower() in ('1', 'true', 'yes'),
    )
    if not os.environ.get('SECRET_KEY'):
        app.logger.warning(
            'SECRET_KEY chưa được đặt qua biến môi trường; '
            'đang dùng khóa phát triển mặc định. Hãy đặt SECRET_KEY trước khi triển khai.'
        )
    if config:
        app.config.update(config)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Chỉ tạo bảng tự động khi được cấu hình (test/chạy nhanh); bình thường dùng migration.
    if app.config.get('AUTO_CREATE_TABLES'):
        with app.app_context():
            db.create_all()

    # ------------------------------------------------------------------
    # Context processor & template filter
    # ------------------------------------------------------------------

    @app.context_processor
    def inject_globals():
        return {
            'cart_count_value': cart_count,
            'csrf_token_value': generate_csrf,
            'current_year': datetime.now().year,
        }

    @app.template_filter('vnd')
    def vnd(value):
        try:
            return f'{int(value):,}'.replace(',', '.') + ' ₫'
        except (TypeError, ValueError):
            return value

    # ------------------------------------------------------------------
    # Cửa hàng
    # ------------------------------------------------------------------

    @app.route('/')
    def index():
        return redirect(url_for('books_list'))

    @app.route('/books')
    def books_list():
        q = request.args.get('q', '').strip()
        category_arg = request.args.get('category', '').strip()
        conditions = []
        if q:
            like = f'%{q}%'
            conditions.append(or_(Book.title.ilike(like), Book.author.ilike(like)))
        category_filter = None
        if category_arg:
            category_filter = _int_or_none(category_arg)
            if category_filter is None:
                abort(400, description='Mã danh mục không hợp lệ.')
            if db.session.get(Category, category_filter) is None:
                abort(404, description='Không tìm thấy danh mục.')
            conditions.append(Book.category_id == category_filter)
        query = apply_conditions(db.select(Book), conditions).order_by(Book.id.desc())
        books = db.session.scalars(query).all()
        categories = db.session.scalars(
            db.select(Category).order_by(Category.name)
        ).all()
        return render_template(
            'books.html', books=books, categories=categories, q=q,
            category_filter=category_filter,
        )

    @app.route('/books/<int:book_id>')
    def book_detail(book_id):
        book = db.get_or_404(Book, book_id)
        in_cart = get_cart().get(book.id, 0)
        return render_template(
            'book_detail.html', book=book, in_cart=in_cart,
            max_qty=max(0, book.stock - in_cart),
        )

    # ------------------------------------------------------------------
    # Giỏ hàng (session chỉ lưu ID và số lượng)
    # ------------------------------------------------------------------

    @app.route('/cart/add', methods=['POST'])
    def cart_add():
        book_id = _int_or_none(request.form.get('book_id'))
        quantity = _int_or_none(request.form.get('quantity', '1'))
        if book_id is None or quantity is None or quantity < 1:
            abort(400, description='Dữ liệu không hợp lệ.')
        book = db.session.get(Book, book_id)
        if book is None:
            abort(404, description='Không tìm thấy sách.')
        cart = get_cart()
        already = cart.get(book.id, 0)
        new_qty = already + quantity
        if new_qty > book.stock:
            flash(
                f'"{book.title}" chỉ còn {book.stock} bản trong kho; '
                f'bạn đã có {already} bản trong giỏ.',
                'danger',
            )
            return redirect(safe_redirect(request.form.get('next'), url_for('books_list')))
        cart[book.id] = new_qty
        save_cart(cart)
        flash(f'Đã thêm "{book.title}" vào giỏ hàng.', 'success')
        return redirect(safe_redirect(request.form.get('next'), url_for('books_list')))

    @app.route('/cart')
    def cart():
        items = cart_items()
        subtotal = sum(item['line_total'] for item in items)
        shipping = shipping_for(subtotal)
        return render_template(
            'cart.html', items=items, subtotal=subtotal,
            shipping=shipping, total=subtotal + shipping,
            free_shipping_threshold=FREE_SHIPPING_THRESHOLD,
        )

    @app.route('/cart/update', methods=['POST'])
    def cart_update():
        book_id = _int_or_none(request.form.get('book_id'))
        quantity = _int_or_none(request.form.get('quantity'))
        if book_id is None or quantity is None:
            abort(400, description='Dữ liệu không hợp lệ.')
        cart = get_cart()
        if quantity <= 0:
            cart.pop(book_id, None)
            save_cart(cart)
            flash('Đã xóa sản phẩm khỏi giỏ hàng.', 'success')
            return redirect(url_for('cart'))
        book = db.session.get(Book, book_id)
        if book is None:
            cart.pop(book_id, None)
            save_cart(cart)
            flash('Sản phẩm không còn tồn tại và đã được xóa khỏi giỏ.', 'warning')
            return redirect(url_for('cart'))
        if quantity > book.stock:
            flash(f'"{book.title}" chỉ còn {book.stock} bản trong kho.', 'danger')
            return redirect(url_for('cart'))
        cart[book_id] = quantity
        save_cart(cart)
        flash('Đã cập nhật số lượng.', 'success')
        return redirect(url_for('cart'))

    @app.route('/cart/remove', methods=['POST'])
    def cart_remove():
        book_id = _int_or_none(request.form.get('book_id'))
        if book_id is None:
            abort(400, description='Dữ liệu không hợp lệ.')
        cart = get_cart()
        cart.pop(book_id, None)
        save_cart(cart)
        flash('Đã xóa sản phẩm khỏi giỏ hàng.', 'success')
        return redirect(url_for('cart'))

    @app.route('/cart/clear', methods=['POST'])
    def cart_clear():
        session.pop('cart', None)
        session.modified = True
        flash('Đã xóa toàn bộ giỏ hàng.', 'success')
        return redirect(url_for('cart'))

    # ------------------------------------------------------------------
    # Thanh toán
    # ------------------------------------------------------------------

    @app.route('/checkout', methods=['GET', 'POST'])
    def checkout():
        items = cart_items()
        if not items:
            flash('Giỏ hàng đang trống, hãy chọn sách trước khi đặt hàng.', 'warning')
            return redirect(url_for('cart'))
        form = CheckoutForm()
        subtotal = sum(item['line_total'] for item in items)
        shipping = shipping_for(subtotal)

        if request.method == 'POST' and form.validate_on_submit():
            # Kiểm tra lại tồn kho ngay trước khi tạo đơn; không tạo đơn nếu thiếu.
            shortages = []
            for item in items:
                book = db.session.get(Book, item['book'].id)
                if book is None:
                    shortages.append(f'Sản phẩm #{item["book"].id} không còn tồn tại')
                elif book.stock < item['quantity']:
                    shortages.append(
                        f'"{book.title}" (còn {book.stock}, yêu cầu {item["quantity"]})'
                    )
            if shortages:
                flash('Không thể đặt hàng: ' + '; '.join(shortages) + '.', 'danger')
                return redirect(url_for('cart'))

            order = Order(
                customer_name=form.name.data.strip(),
                phone=form.phone.data.strip(),
                email=(form.email.data or '').strip() or None,
                address=form.address.data.strip(),
                note=(form.note.data or '').strip() or None,
                payment_method=form.payment_method.data,
                status=STATUS_PENDING,
                subtotal=subtotal,
                shipping_fee=shipping,
                total=subtotal + shipping,
            )
            db.session.add(order)
            db.session.flush()  # có order.id để gắn vào OrderItem
            for item in items:
                book = db.session.get(Book, item['book'].id)
                db.session.add(OrderItem(
                    order_id=order.id,
                    book_id=book.id,
                    quantity=item['quantity'],
                    unit_price=book.price,
                ))
                book.stock -= item['quantity']
            db.session.add(OrderStatusHistory(
                order_id=order.id, status=STATUS_PENDING, note='Tạo đơn hàng',
            ))
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash('Đặt hàng thất bại vì dữ liệu vừa thay đổi. Hãy thử lại.', 'danger')
                return redirect(url_for('cart'))

            order_id = order.id
            session.pop('cart', None)
            session.modified = True
            flash('Đặt hàng thành công! Chúng tôi sẽ liên hệ để xác nhận.', 'success')
            return redirect(url_for('order_detail', order_id=order_id))

        return render_template(
            'checkout.html', form=form, items=items, subtotal=subtotal,
            shipping=shipping, total=subtotal + shipping,
            free_shipping_threshold=FREE_SHIPPING_THRESHOLD,
        ), (400 if request.method == 'POST' and form.errors else 200)

    @app.route('/orders/<int:order_id>')
    def order_detail(order_id):
        order = db.get_or_404(Order, order_id)
        return render_template('order_detail.html', order=order)

    # ------------------------------------------------------------------
    # Quản trị - tổng quan
    # ------------------------------------------------------------------

    @app.route('/admin')
    def admin_index():
        book_count = db.session.scalar(db.select(db.func.count(Book.id))) or 0
        pending_orders = db.session.scalar(
            db.select(db.func.count(Order.id)).where(Order.status == STATUS_PENDING)
        ) or 0
        month_start = datetime.now().replace(
            day=1, hour=0, minute=0, second=0, microsecond=0,
        )
        completed_revenue = db.session.scalar(
            db.select(db.func.coalesce(db.func.sum(Order.total), 0)).where(
                Order.status == STATUS_COMPLETED,
                Order.created_at >= month_start,
            )
        ) or 0
        low_stock_count = db.session.scalar(
            db.select(db.func.count(Book.id)).where(Book.stock <= LOW_STOCK_THRESHOLD)
        ) or 0
        latest_orders = db.session.scalars(
            db.select(Order).order_by(Order.id.desc()).limit(5)
        ).all()
        low_stock_books = db.session.scalars(
            db.select(Book).where(Book.stock <= LOW_STOCK_THRESHOLD)
            .order_by(Book.stock, Book.title)
        ).all()
        return render_template(
            'admin/index.html', book_count=book_count,
            pending_orders=pending_orders, completed_revenue=completed_revenue,
            low_stock_count=low_stock_count, latest_orders=latest_orders,
            low_stock_books=low_stock_books, statuses=STATUSES,
        )

    # ------------------------------------------------------------------
    # Quản trị - sách
    # ------------------------------------------------------------------

    @app.route('/admin/books')
    def admin_books():
        q = request.args.get('q', '').strip()
        category_arg = request.args.get('category', '').strip()
        stock_filter = request.args.get('stock', 'all').strip()
        page = request.args.get('page', 1, type=int)
        if page < 1:
            page = 1
        if stock_filter not in ('all', 'available', 'low', 'out'):
            abort(400, description='Bộ lọc tồn kho không hợp lệ.')

        conditions = []
        if q:
            like = f'%{q}%'
            conditions.append(or_(Book.title.ilike(like), Book.author.ilike(like)))
        category_filter = None
        if category_arg:
            category_filter = _int_or_none(category_arg)
            if category_filter is None:
                abort(400, description='Mã danh mục không hợp lệ.')
            if db.session.get(Category, category_filter) is None:
                abort(404, description='Không tìm thấy danh mục.')
            conditions.append(Book.category_id == category_filter)
        if stock_filter == 'available':
            conditions.append(Book.stock > 0)
        elif stock_filter == 'low':
            conditions.append(Book.stock.between(1, LOW_STOCK_THRESHOLD))
        elif stock_filter == 'out':
            conditions.append(Book.stock == 0)

        query = apply_conditions(db.select(Book), conditions).order_by(Book.id.desc())
        pagination = db.paginate(query, page=page, per_page=5, error_out=False)
        categories = db.session.scalars(
            db.select(Category).order_by(Category.name)
        ).all()
        return render_template(
            'admin/books.html', books=pagination.items, pagination=pagination,
            categories=categories, q=q, category_filter=category_filter,
            stock_filter=stock_filter,
        )

    @app.route('/admin/books/new', methods=['GET', 'POST'])
    @app.route('/admin/books/<int:book_id>/edit', methods=['GET', 'POST'])
    def admin_book_form(book_id=None):
        book = db.get_or_404(Book, book_id) if book_id is not None else None
        categories = db.session.scalars(
            db.select(Category).order_by(Category.name)
        ).all()
        form = BookForm(obj=book) if book else BookForm()
        form.cover.data = None  # FileField không điền từ đường dẫn ảnh cũ
        form.category_id.choices = [
            (category.id, category.name) for category in categories
        ]

        if request.method == 'POST':
            form = BookForm()
            form.category_id.choices = [
                (category.id, category.name) for category in categories
            ]
            new_cover = None
            if form.validate_on_submit():
                title_key = normalize_text(form.title.data)
                duplicate = db.session.scalar(
                    db.select(Book).where(Book.title_key == title_key)
                )
                if duplicate and (book is None or duplicate.id != book.id):
                    form.title.errors.append(
                        'Tên sách đã tồn tại (phân biệt hoa thường).'
                    )
                if form.cover.data and not form.errors:
                    try:
                        new_cover = save_cover_file(form.cover.data)
                    except ValueError as exc:
                        form.cover.errors.append(str(exc))
            if not form.errors:
                if book is None:
                    book = Book()
                    db.session.add(book)
                old_cover = book.cover
                book.title = form.title.data.strip()
                book.title_key = title_key
                book.author = form.author.data.strip()
                book.publisher = (form.publisher.data or '').strip()
                book.category_id = form.category_id.data
                book.price = form.price.data
                book.stock = form.stock.data
                book.year = form.year.data
                book.description = (form.description.data or '').strip()
                if new_cover:
                    book.cover = new_cover
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    if new_cover:
                        remove_cover_file(new_cover)
                    abort(409, description='Dữ liệu vừa thay đổi, hãy tải lại trang.')
                if new_cover and old_cover:
                    remove_cover_file(old_cover)
                flash('Đã lưu sách.', 'success')
                return redirect(url_for('admin_books'))

        return render_template(
            'admin/book_form.html', form=form, book=book, categories=categories,
        ), (400 if request.method == 'POST' and form.errors else 200)

    @app.route('/admin/books/<int:book_id>/delete', methods=['POST'])
    def admin_book_delete(book_id):
        book = db.get_or_404(Book, book_id)
        if book.order_items:
            flash('Sách đã có trong đơn hàng, không thể xóa.', 'danger')
            return redirect(url_for('admin_books'))
        cover = book.cover
        db.session.delete(book)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, description='Sách vừa được thêm vào đơn hàng, hãy tải lại trang.')
        remove_cover_file(cover)
        flash('Đã xóa sách.', 'success')
        return redirect(url_for('admin_books'))

    # ------------------------------------------------------------------
    # Quản trị - danh mục
    # ------------------------------------------------------------------

    @app.route('/admin/categories', methods=['GET', 'POST'])
    def admin_categories():
        form = CategoryForm()
        if request.method == 'POST' and form.validate_on_submit():
            name_key = normalize_text(form.name.data)
            duplicate = db.session.scalar(
                db.select(Category).where(Category.name_key == name_key)
            )
            if duplicate:
                form.name.errors.append('Tên danh mục đã tồn tại (phân biệt hoa thường).')
            else:
                db.session.add(Category(name=form.name.data.strip(), name_key=name_key))
                db.session.commit()
                flash('Đã thêm danh mục.', 'success')
                return redirect(url_for('admin_categories'))
        categories = db.session.scalars(
            db.select(Category).order_by(Category.name)
        ).all()
        counts = dict(db.session.execute(
            db.select(Category.id, db.func.count(Book.id))
            .outerjoin(Book)
            .group_by(Category.id)
        ).all())
        return render_template(
            'admin/categories.html', categories=categories, counts=counts, form=form,
        ), (400 if request.method == 'POST' and form.errors else 200)

    @app.route('/admin/categories/new', methods=['GET', 'POST'])
    @app.route('/admin/categories/<int:category_id>/edit', methods=['GET', 'POST'])
    def admin_category_form(category_id=None):
        category = (
            db.get_or_404(Category, category_id) if category_id is not None else None
        )
        form = CategoryForm(obj=category) if category else CategoryForm()
        if request.method == 'POST':
            form = CategoryForm()
            if form.validate_on_submit():
                name_key = normalize_text(form.name.data)
                duplicate = db.session.scalar(
                    db.select(Category).where(Category.name_key == name_key)
                )
                if duplicate and (category is None or duplicate.id != category.id):
                    form.name.errors.append(
                        'Tên danh mục đã tồn tại (phân biệt hoa thường).'
                    )
            if not form.errors:
                if category is None:
                    category = Category()
                    db.session.add(category)
                category.name = form.name.data.strip()
                category.name_key = name_key
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    abort(409, description='Dữ liệu vừa thay đổi, hãy tải lại trang.')
                flash('Đã lưu danh mục.', 'success')
                return redirect(url_for('admin_categories'))
        return render_template(
            'admin/category_form.html', form=form, category=category,
        ), (400 if request.method == 'POST' and form.errors else 200)

    @app.route('/admin/categories/<int:category_id>/delete', methods=['POST'])
    def admin_category_delete(category_id):
        category = db.get_or_404(Category, category_id)
        if category.books:
            flash(
                f'Không thể xóa "{category.name}": còn {len(category.books)} sách.',
                'danger',
            )
            return redirect(url_for('admin_categories'))
        db.session.delete(category)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, description='Danh mục vừa có sách được thêm vào, hãy tải lại trang.')
        flash('Đã xóa danh mục.', 'success')
        return redirect(url_for('admin_categories'))

    # ------------------------------------------------------------------
    # Quản trị - đơn hàng
    # ------------------------------------------------------------------

    @app.route('/admin/orders')
    def admin_orders():
        q = request.args.get('q', '').strip()
        status_filter = request.args.get('status', 'all').strip()
        page = request.args.get('page', 1, type=int)
        if page < 1:
            page = 1
        if status_filter not in ('all',) + STATUSES:
            abort(400, description='Trạng thái không hợp lệ.')

        counts = dict(db.session.execute(
            db.select(Order.status, db.func.count(Order.id)).group_by(Order.status)
        ).all())
        all_count = sum(counts.values())

        conditions = []
        if status_filter != 'all':
            conditions.append(Order.status == status_filter)
        if q:
            like = f'%{q}%'
            if q.isdigit():
                conditions.append(or_(
                    Order.id == int(q),
                    Order.customer_name.ilike(like),
                    Order.phone.ilike(like),
                ))
            else:
                conditions.append(or_(
                    Order.customer_name.ilike(like),
                    Order.phone.ilike(like),
                ))

        filtered_count = db.session.scalar(
            apply_conditions(db.select(db.func.count(Order.id)), conditions)
        ) or 0
        filtered_value = db.session.scalar(
            apply_conditions(
                db.select(db.func.coalesce(db.func.sum(Order.total), 0)), conditions
            )
        ) or 0

        query = apply_conditions(db.select(Order), conditions).order_by(Order.id.desc())
        pagination = db.paginate(query, page=page, per_page=10, error_out=False)
        return render_template(
            'admin/orders.html', orders=pagination.items, pagination=pagination,
            counts=counts, all_count=all_count, statuses=STATUSES, q=q,
            status_filter=status_filter, filtered_count=filtered_count,
            filtered_value=filtered_value,
        )

    @app.route('/admin/orders/<int:order_id>')
    def admin_order_detail(order_id):
        order = db.get_or_404(Order, order_id)
        form = OrderStatusForm()
        form.status.choices = [
            (status, status) for status in TRANSITIONS.get(order.status, ())
        ]
        return render_template('admin/order_detail.html', order=order, form=form)

    @app.route('/admin/orders/<int:order_id>/status', methods=['POST'])
    def admin_order_status(order_id):
        order = db.get_or_404(Order, order_id)
        allowed = TRANSITIONS.get(order.status, ())
        form = OrderStatusForm()
        form.status.choices = [(status, status) for status in allowed]
        if not form.validate_on_submit():
            flash('Dữ liệu thay đổi trạng thái không hợp lệ.', 'danger')
            return redirect(url_for('admin_order_detail', order_id=order.id))

        new_status = form.status.data
        if new_status not in allowed:
            flash('Không thể chuyển trạng thái theo hướng này.', 'danger')
            return redirect(url_for('admin_order_detail', order_id=order.id))

        old_status = order.status
        if new_status == STATUS_CANCELLED and old_status != STATUS_CANCELLED:
            # Hủy đơn hoàn lại tồn kho một lần.
            for item in order.items:
                book = db.session.get(Book, item.book_id)
                if book is not None:
                    book.stock += item.quantity
        order.status = new_status
        db.session.add(OrderStatusHistory(
            order_id=order.id, status=new_status,
            note=f'Chuyển từ "{old_status}"',
        ))
        db.session.commit()
        flash('Đã cập nhật trạng thái đơn hàng.', 'success')
        return redirect(url_for('admin_order_detail', order_id=order.id))

    # ------------------------------------------------------------------
    # Lỗi
    # ------------------------------------------------------------------

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(409)
    @app.errorhandler(413)
    def error_page(error):
        code = getattr(error, 'code', 500)
        description = getattr(error, 'description', None) or 'Có lỗi xảy ra.'
        return render_template('error.html', code=code, description=description), code

    @app.errorhandler(500)
    def server_error(error):
        return render_template('error.html', code=500,
                               description='Có lỗi máy chủ, hãy thử lại.'), 500

    # ------------------------------------------------------------------
    # CLI
    # ------------------------------------------------------------------

    @app.cli.command('seed')
    def seed_command():
        """Nạp danh mục và sách mẫu; chỉ thêm mục còn thiếu."""
        added_categories = 0
        added_books = 0
        categories = {}
        for name in SEED_CATEGORIES:
            key = normalize_text(name)
            category = db.session.scalar(
                db.select(Category).where(Category.name_key == key)
            )
            if category is None:
                category = Category(name=name, name_key=key)
                db.session.add(category)
                db.session.flush()
                added_categories += 1
            categories[key] = category
        for item in SEED_BOOKS:
            key = normalize_text(item['title'])
            exists = db.session.scalar(
                db.select(Book).where(Book.title_key == key)
            )
            if exists is None:
                category = categories[normalize_text(item['category'])]
                db.session.add(Book(
                    title=item['title'], title_key=key, author=item['author'],
                    category_id=category.id, price=item['price'],
                    stock=item['stock'], year=item['year'],
                ))
                added_books += 1
        db.session.commit()
        click.echo(f'Đã thêm {added_categories} danh mục và {added_books} sách mẫu.')

    return app


app = create_app()


if __name__ == '__main__':
    app.run(debug=True)
