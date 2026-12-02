"""Cấu hình pytest cho dự án Nhà sách Sông Hương."""

import os
import sys

# Đưa thư mục gốc dự án vào sys.path để `import app` hoạt động khi chạy pytest.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import (  # noqa: E402
    Category,
    Book,
    Order,
    OrderItem,
    OrderStatusHistory,
    STATUS_PENDING,
    create_app,
    db,
    normalize_text,
)

TEST_CONFIG = {
    'TESTING': True,
    'SECRET_KEY': 'test-secret-key',
    'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
    'AUTO_CREATE_TABLES': True,
    'WTF_CSRF_ENABLED': True,
    'UPLOAD_FOLDER': '/tmp/opencode/nha-sach-song-huong-test-covers',
}


@pytest.fixture()
def app():
    application = create_app(TEST_CONFIG)
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def sample(app):
    """Tạo 2 danh mục và 3 sách; trả về ID dạng dict."""
    with app.app_context():
        cat_lit = Category(name='Văn học', name_key=normalize_text('Văn học'))
        cat_kn = Category(name='Kỹ năng sống', name_key=normalize_text('Kỹ năng sống'))
        db.session.add_all([cat_lit, cat_kn])
        db.session.flush()

        b1 = Book(
            title='Truyện Kiều', title_key=normalize_text('Truyện Kiều'),
            author='Nguyễn Du', category_id=cat_lit.id, price=100000,
            stock=5, year=2020,
        )
        b2 = Book(
            title='Nhà giả kim', title_key=normalize_text('Nhà giả kim'),
            author='Paulo Coelho', category_id=cat_lit.id, price=50000,
            stock=10, year=2021,
        )
        b3 = Book(
            title='Đắc nhân tâm', title_key=normalize_text('Đắc nhân tâm'),
            author='Dale Carnegie', category_id=cat_kn.id, price=80000,
            stock=0, year=2019,
        )
        db.session.add_all([b1, b2, b3])
        db.session.commit()

        return {
            'cat_lit': cat_lit.id,
            'cat_kn': cat_kn.id,
            'b1': b1.id,
            'b2': b2.id,
            'b3': b3.id,
        }


@pytest.fixture()
def order_factory(app):
    """Hàm tạo đơn hàng trực tiếp trong DB, giả lập sau checkout."""

    def make(book_id, quantity=2, price=50000, status=STATUS_PENDING, stock_after=None):
        with app.app_context():
            order = Order(
                customer_name='Nguyễn Văn A', phone='0912345678',
                address='123 Lê Lợi', email=None, status=status,
                payment_method='Tiền mặt khi nhận hàng',
                subtotal=price * quantity, shipping_fee=20000,
                total=price * quantity + 20000,
            )
            db.session.add(order)
            db.session.flush()
            db.session.add(OrderItem(
                order_id=order.id, book_id=book_id,
                quantity=quantity, unit_price=price,
            ))
            db.session.add(OrderStatusHistory(
                order_id=order.id, status=status, note='Tạo đơn hàng',
            ))
            if stock_after is not None:
                book = db.session.get(Book, book_id)
                book.stock = stock_after
            db.session.commit()
            return order.id

    return make
