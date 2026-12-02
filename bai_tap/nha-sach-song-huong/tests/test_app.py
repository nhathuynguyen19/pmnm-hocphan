"""Kiểm thử tự động cho Nhà sách Sông Hương.

Chạy từ thư mục gốc dự án: ``python -m pytest``.
"""

import io
import os
import re
from datetime import datetime

import pytest

from app import (
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_PENDING,
    STATUS_SHIPPING,
    Book,
    Category,
    Order,
    OrderStatusHistory,
    db,
    normalize_text,
)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def get_csrf(client, url='/books'):
    """Lấy CSRF token sau khi GET một trang có form."""
    response = client.get(url)
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    if not match:
        match = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', html)
    if match:
        return match.group(1)

    # GET trang có form POST để lấy token đã ký; session token thô không hợp lệ.
    response = client.get('/admin/books')
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    if not match:
        match = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', html)
    return match.group(1) if match else ''


def post_form(client, url, data, csrf_url=None):
    token = get_csrf(client, csrf_url or url)
    payload = dict(data)
    payload['csrf_token'] = token
    return client.post(url, data=payload)


def add_to_cart(client, book_id, quantity=1, next_url='/books'):
    return client.post('/cart/add', data={
        'csrf_token': get_csrf(client, '/books'),
        'book_id': book_id,
        'quantity': quantity,
        'next': next_url,
    })


def checkout(client, **overrides):
    data = {
        'name': 'Nguyễn Văn A',
        'phone': '0912345678',
        'email': '',
        'address': '123 Lê Lợi',
        'payment_method': 'Tiền mặt khi nhận hàng',
    }
    data.update(overrides)
    return post_form(client, '/checkout', data)


# ---------------------------------------------------------------------------
# Định tuyến cơ bản
# ---------------------------------------------------------------------------


def test_basic_routes(app, sample):
    client = app.test_client()
    assert client.get('/books').status_code == 200
    assert client.get(f"/books/{sample['b1']}").status_code == 200
    assert client.get('/books/9999').status_code == 404
    assert client.get('/cart').status_code == 200
    assert client.get('/admin').status_code == 200
    assert client.get('/admin/books').status_code == 200
    assert client.get('/admin/categories').status_code == 200
    assert client.get('/admin/orders').status_code == 200
    assert client.get('/').status_code == 302


def test_storefront_search_filter_and_sold_out(app, sample):
    client = app.test_client()
    html = client.get('/books', query_string={'q': 'Kiều'}).get_data(as_text=True)
    assert 'Truyện Kiều' in html
    assert 'Nhà giả kim' not in html

    html = client.get('/books', query_string={'category': sample['cat_kn']}).get_data(as_text=True)
    assert 'Đắc nhân tâm' in html
    assert 'Truyện Kiều' not in html

    # Sách hết hàng hiển thị trạng thái và không cho thêm.
    html = client.get('/books').get_data(as_text=True)
    assert 'Hết hàng' in html


# ---------------------------------------------------------------------------
# Giỏ hàng
# ---------------------------------------------------------------------------


def test_cart_stores_only_ids_and_quantities(app, sample):
    client = app.test_client()
    response = add_to_cart(client, sample['b1'], quantity=2)
    assert response.status_code == 302
    with client.session_transaction() as sess:
        assert sess['cart'] == {str(sample['b1']): 2}
        # Không lưu giá trong session.
        assert 'price' not in sess['cart']


def test_add_to_cart_respects_stock(app, sample):
    client = app.test_client()
    response = add_to_cart(client, sample['b1'], quantity=6)  # tồn kho 5
    assert response.status_code == 302
    with client.session_transaction() as sess:
        assert not sess.get('cart')


def test_cart_update_remove_and_clear(app, sample):
    client = app.test_client()
    add_to_cart(client, sample['b1'], quantity=2)
    response = client.post('/cart/update', data={
        'csrf_token': get_csrf(client, '/cart'),
        'book_id': sample['b1'],
        'quantity': 4,
    })
    assert response.status_code == 302
    with client.session_transaction() as sess:
        assert sess['cart'][str(sample['b1'])] == 4

    # Số lượng 0 thì xóa sản phẩm.
    response = client.post('/cart/update', data={
        'csrf_token': get_csrf(client, '/cart'),
        'book_id': sample['b1'],
        'quantity': 0,
    })
    assert response.status_code == 302
    with client.session_transaction() as sess:
        assert str(sample['b1']) not in sess.get('cart', {})

    add_to_cart(client, sample['b2'], quantity=1)
    response = client.post('/cart/clear', data={'csrf_token': get_csrf(client, '/cart')})
    assert response.status_code == 302
    with client.session_transaction() as sess:
        assert not sess.get('cart')


def test_empty_cart_has_no_checkout_button(app, sample):
    client = app.test_client()
    html = client.get('/cart').get_data(as_text=True)
    assert 'Tiến hành thanh toán' not in html
    response = client.get('/checkout')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/cart')
    assert 'Giỏ hàng đang trống' in client.get('/cart').get_data(as_text=True)
    assert 'bg-warning text-dark">0</span>' in client.get('/books').get_data(as_text=True)


def test_book_listing_title_links_to_detail_and_detail_has_quantity_controls(app, sample):
    client = app.test_client()
    listing = client.get('/books').get_data(as_text=True)
    assert f'href="/books/{sample["b1"]}">Truyện Kiều</a>' in listing
    detail = client.get(f'/books/{sample["b1"]}').get_data(as_text=True)
    assert 'data-quantity-step="-1"' in detail
    assert 'data-quantity-step="1"' in detail
    assert f'value="/books/{sample["b1"]}"' in detail


# ---------------------------------------------------------------------------
# Thanh toán
# ---------------------------------------------------------------------------


def test_checkout_success_creates_order_and_decreases_stock(app, sample):
    client = app.test_client()
    add_to_cart(client, sample['b2'], quantity=3)
    response = checkout(client)
    assert response.status_code == 302
    assert '/orders/' in response.headers['Location']

    with app.app_context():
        order = db.session.scalar(db.select(Order))
        assert order is not None
        assert order.status == STATUS_PENDING
        assert order.subtotal == 150000
        assert order.shipping_fee == 20000
        assert order.total == 170000
        assert len(order.items) == 1
        assert order.items[0].unit_price == 50000
        assert order.items[0].quantity == 3
        assert db.session.get(Book, sample['b2']).stock == 7
        assert len(order.history) >= 1

    with client.session_transaction() as sess:
        assert sess.get('cart', {}) == {}

    # Trang đơn hàng khách hàng hiển thị được.
    assert client.get(response.headers['Location']).status_code == 200


def test_checkout_shipping_threshold(app, sample):
    client = app.test_client()
    add_to_cart(client, sample['b2'], quantity=4)  # 200.000 -> miễn phí
    response = checkout(client)
    assert response.status_code == 302
    with app.app_context():
        order = db.session.scalar(db.select(Order))
        assert order.subtotal == 200000
        assert order.shipping_fee == 0
        assert order.total == 200000


@pytest.mark.parametrize('overrides', [
    {'name': ''},
    {'phone': '1234567890'},      # không bắt đầu bằng 0
    {'phone': '091234567'},       # 9 chữ số
    {'phone': '09123456789'},     # 11 chữ số
    {'address': ''},
    {'email': 'khong-phai-email'},
])
def test_checkout_validation(app, sample, overrides):
    client = app.test_client()
    add_to_cart(client, sample['b2'], quantity=1)
    response = checkout(client, **overrides)
    assert response.status_code == 400
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Order.id))) == 0


def test_checkout_stock_shortage_does_not_create_order(app, sample):
    client = app.test_client()
    add_to_cart(client, sample['b1'], quantity=5)  # đúng tồn kho
    with app.app_context():
        book = db.session.get(Book, sample['b1'])
        book.stock = 3
        db.session.commit()

    response = checkout(client)
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/cart')
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Order.id))) == 0
        assert db.session.get(Book, sample['b1']).stock == 3
    # Thông báo lỗi phải nêu đúng sản phẩm thiếu.
    html = client.get('/cart').get_data(as_text=True)
    assert 'Truyện Kiều' in html


def test_csrf_required(app, sample):
    client = app.test_client()
    response = client.post('/cart/add', data={
        'book_id': sample['b1'], 'quantity': 1,
    })
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Danh mục
# ---------------------------------------------------------------------------


def test_category_case_insensitive_unique(app, sample):
    client = app.test_client()
    response = post_form(client, '/admin/categories/new', {'name': 'văn học'})
    assert response.status_code == 400
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Category.id))) == 2


def test_category_can_be_added_from_categories_page(app, sample):
    client = app.test_client()
    response = post_form(client, '/admin/categories', {'name': 'Thiết kế'})
    assert response.status_code == 302
    html = client.get('/admin/categories').get_data(as_text=True)
    assert 'Thiết kế' in html
    assert 'Thêm danh mục' in html
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Category.id))) == 3


def test_category_delete_only_empty(app, sample):
    client = app.test_client()
    response = client.post(
        f"/admin/categories/{sample['cat_lit']}/delete",
        data={'csrf_token': get_csrf(client, '/admin/categories')},
    )
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/admin/categories')
    assert 'còn 2 sách' in client.get('/admin/categories').get_data(as_text=True)

    response = post_form(client, '/admin/categories/new', {'name': 'Danh mục trống'})
    assert response.status_code == 302
    with app.app_context():
        category = db.session.scalar(db.select(Category).where(
            Category.name_key == normalize_text('Danh mục trống')
        ))
        category_id = category.id
    response = client.post(
        f'/admin/categories/{category_id}/delete',
        data={'csrf_token': get_csrf(client, '/admin/categories')},
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Category, category_id) is None


# ---------------------------------------------------------------------------
# Sách
# ---------------------------------------------------------------------------


def test_book_validation(app, sample):
    client = app.test_client()
    base = {
        'title': 'Sách mới', 'author': 'Tác giả',
        'category_id': sample['cat_lit'], 'price': '10000',
        'stock': '1', 'year': '2020',
    }
    invalid = [
        {'price': '500'},
        {'stock': '-1'},
        {'year': '1800'},
        {'year': str(datetime.now().year + 1)},
        {'title': ''},
    ]
    for override in invalid:
        data = dict(base, **override)
        assert post_form(client, '/admin/books/new', data).status_code == 400, override


def test_book_title_case_insensitive_unique(app, sample):
    client = app.test_client()
    response = post_form(client, '/admin/books/new', {
        'title': 'truyện kiều', 'author': 'Người khác',
        'category_id': sample['cat_lit'], 'price': '10000',
        'stock': '1', 'year': '2020',
    })
    assert response.status_code == 400
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Book.id))) == 3


def test_book_cover_validation(app, sample):
    client = app.test_client()
    base = {
        'title': 'Sách ảnh', 'author': 'Tác giả',
        'category_id': sample['cat_lit'], 'price': '10000',
        'stock': '1', 'year': '2020',
    }
    # Sai định dạng.
    response = post_form(client, '/admin/books/new', dict(
        base, cover=(io.BytesIO(b'not an image'), 'evil.txt'),
    ))
    assert response.status_code == 400
    # Vượt quá 2MB.
    big = io.BytesIO(b'\xff\xd8\xff' + b'0' * (2 * 1024 * 1024))
    response = post_form(client, '/admin/books/new', dict(
        base, cover=(big, 'big.jpg'),
    ))
    assert response.status_code == 400


def test_book_cover_upload_replace_and_delete(app, sample):
    client = app.test_client()
    base = {
        'title': 'Sách ảnh', 'author': 'Tác giả',
        'category_id': sample['cat_lit'], 'price': '10000',
        'stock': '1', 'year': '2020',
    }
    response = post_form(client, '/admin/books/new', dict(
        base, cover=(io.BytesIO(b'\x89PNG\r\n\x1a\n' + b'0' * 100), 'cover.png'),
    ))
    assert response.status_code == 302
    with app.app_context():
        book = db.session.scalar(db.select(Book).where(
            Book.title_key == normalize_text('Sách ảnh')
        ))
        book_id = book.id
        first_cover = book.cover
        assert first_cover
    first_path = os.path.join(app.config['UPLOAD_FOLDER'], first_cover)
    assert os.path.isfile(first_path)

    # Thay ảnh: ảnh cũ phải bị xóa.
    response = post_form(client, f'/admin/books/{book_id}/edit', dict(
        base, cover=(io.BytesIO(b'\xff\xd8\xff' + b'0' * 100), 'new.jpg'),
    ))
    assert response.status_code == 302
    with app.app_context():
        second_cover = db.session.get(Book, book_id).cover
    assert second_cover != first_cover
    assert not os.path.exists(first_path)

    # Xóa sách: ảnh cũng bị xóa.
    response = client.post(
        f'/admin/books/{book_id}/delete',
        data={'csrf_token': get_csrf(client, '/admin/books')},
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Book, book_id) is None
    assert not os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], second_cover))


def test_book_referenced_by_order_cannot_be_deleted(app, sample, order_factory):
    order_factory(sample['b1'], quantity=1)
    client = app.test_client()
    html = client.get('/admin/books').get_data(as_text=True)
    assert 'disabled title="Sách đã có trong đơn hàng"' in html
    response = client.post(
        f"/admin/books/{sample['b1']}/delete",
        data={'csrf_token': get_csrf(client, '/admin/books')},
    )
    assert response.status_code == 302
    assert 'Sách đã có trong đơn hàng' in client.get('/admin/books').get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Book, sample['b1']) is not None


# ---------------------------------------------------------------------------
# Đơn hàng / trạng thái
# ---------------------------------------------------------------------------


def test_admin_transitions_and_terminal_state(app, sample, order_factory):
    order_id = order_factory(sample['b1'], quantity=2, stock_after=3)
    client = app.test_client()

    def post_status(status):
        return client.post(
            f'/admin/orders/{order_id}/status',
            data={
                'csrf_token': get_csrf(client, f'/admin/orders/{order_id}'),
                'status': status,
            },
        )

    # Không được nhảy từ Chờ xác nhận sang Hoàn tất.
    assert post_status(STATUS_COMPLETED).status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == STATUS_PENDING

    assert post_status(STATUS_SHIPPING).status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == STATUS_SHIPPING

    assert post_status(STATUS_COMPLETED).status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == STATUS_COMPLETED
        assert db.session.get(Book, sample['b1']).stock == 3  # không hoàn kho

    # Trạng thái cuối không thể thay đổi.
    assert post_status(STATUS_CANCELLED).status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == STATUS_COMPLETED


def test_cancel_restores_stock_once(app, sample, order_factory):
    order_id = order_factory(sample['b1'], quantity=2, stock_after=3)
    client = app.test_client()
    response = client.post(
        f'/admin/orders/{order_id}/status',
        data={
            'csrf_token': get_csrf(client, f'/admin/orders/{order_id}'),
            'status': STATUS_CANCELLED,
        },
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == STATUS_CANCELLED
        assert db.session.get(Book, sample['b1']).stock == 5
        histories = db.session.scalars(db.select(OrderStatusHistory).where(
            OrderStatusHistory.order_id == order_id
        )).all()
        assert len(histories) >= 2

    # Thử hủy lần nữa: đơn đã ở trạng thái cuối, tồn kho không đổi.
    response = client.post(
        f'/admin/orders/{order_id}/status',
        data={
            'csrf_token': get_csrf(client, f'/admin/orders/{order_id}'),
            'status': STATUS_SHIPPING,
        },
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Order, order_id).status == STATUS_CANCELLED
        assert db.session.get(Book, sample['b1']).stock == 5


def test_admin_orders_status_filter_and_search(app, sample, order_factory):
    pending_id = order_factory(sample['b1'], quantity=1, status=STATUS_PENDING)
    completed_id = order_factory(sample['b2'], quantity=1, status=STATUS_COMPLETED)
    client = app.test_client()

    html = client.get('/admin/orders', query_string={'status': STATUS_COMPLETED}).get_data(as_text=True)
    assert f'#{completed_id}' in html
    assert f'#{pending_id}' not in html

    html = client.get('/admin/orders', query_string={'q': 'Nguyễn Văn A'}).get_data(as_text=True)
    assert f'#{pending_id}' in html

    html = client.get('/admin/orders').get_data(as_text=True)
    assert '2 đơn hàng' in html  # tổng số đơn sau lọc/tìm kiếm


def test_admin_dashboard_stats(app, sample, order_factory):
    order_factory(sample['b1'], quantity=1, status=STATUS_PENDING)
    order_factory(sample['b2'], quantity=1, price=100000, status=STATUS_COMPLETED)
    client = app.test_client()
    html = client.get('/admin').get_data(as_text=True)
    assert 'Đơn chờ xác nhận' in html
    assert 'Doanh thu hoàn tất tháng này' in html
