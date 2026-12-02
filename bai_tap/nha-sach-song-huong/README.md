# Nhà sách Sông Hương

Bài tập **Nhà sách trực tuyến** — ứng dụng Flask + SQLAlchemy + SQLite, giao diện
Bootstrap, bảo mật form bằng Flask-WTF CSRF, quản lý schema bằng Flask-Migrate.

- Họ tên: Nguyễn Đình Nhật Huy
- Mã sinh viên: 23T1080025
- Lớp: Phần mềm mã nguồn mở — Nhóm 2 (2026-2027.1.TIN4063.002)

## Công nghệ

| Thành phần | Phiên bản |
| --- | --- |
| Flask | >=3.1, <4 |
| Flask-SQLAlchemy | >=3.1, <4 |
| Flask-Migrate | >=4.0, <5 |
| Flask-WTF | >=1.2, <2 |
| WTForms | >=3.1, <4 |
| email-validator | >=2.0 |
| Bootstrap 5 | CDN |
| SQLite | đi kèm Python |

## Cấu trúc thư mục

```
nha-sach-song-huong/
├── app.py                 # models, form, routes, factory, CLI seed
├── data.py                # danh mục/sách mẫu cho lệnh seed
├── requirements.txt
├── static/
│   ├── style.css
│   ├── images/cover-placeholder.svg
│   └── covers/            # ảnh bìa người dùng tải lên (không đưa Git)
├── templates/
│   ├── base.html, error.html
│   ├── books.html, book_detail.html
│   ├── cart.html, checkout.html, order_detail.html
│   └── admin/             # index, books, book_form, categories, category_form,
│                          # orders, order_detail
└── tests/
    ├── conftest.py
    └── test_app.py
```

## Cài đặt

```bash
cd bai_tap/nha-sach-song-huong
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Bootstrap 5 được nạp qua CDN nên máy cần internet lần đầu để hiển thị đúng giao diện.
Logic và dữ liệu của ứng dụng vẫn chạy bình thường khi không có internet.

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `SECRET_KEY` | khóa ngẫu nhiên tạm thời mỗi tiến trình | Khóa ký session/CSRF. **Production phải đặt biến này.** |
| `AUTO_CREATE_TABLES` | `0` | `1` để tạo bảng tự động (test/chạy nhanh). Bình thường để `0` và dùng migration. |

`SECRET_KEY` không được đưa lên Git và không có khóa cứng trong mã nguồn. Khi chưa đặt,
ứng dụng sinh khóa ngẫu nhiên mới mỗi tiến trình (session/CSRF sẽ hết hạn sau khi khởi
động lại) và log cảnh báo; **không dùng cho production**.

## Tạo cơ sở dữ liệu (Flask-Migrate)

Cách đúng đắn để tạo schema, và cách Flask-Migrate quản lý vòng đời CSDL:

```bash
# Chỉ chạy lần đầu cho mỗi máy
flask --app app db init

# Sinh migration khi model thay đổi
flask --app app db migrate -m "initial"

# Áp dụng migration vào CSDL
flask --app app db upgrade
```

`instance/songhuong.db` là tệp SQLite sinh ra sau `db upgrade`, được `.gitignore` bỏ qua.

Để chạy nhanh mà không cần migration (ví dụ sinh viên chấm bài trên máy mới):

```bash
AUTO_CREATE_TABLES=1 flask --app app run
```

`create_app()` mặc định **không** tự tạo bảng, nhờ vậy migration vẫn là nguồn sự thật
duy nhất của schema. Các test gọi `db.create_all()` trong fixture, không dựa vào migration.

## Chạy ứng dụng

```bash
flask --app app run
# hoặc
python app.py
```

Mở <http://127.0.0.1:5000>. Trang chủ `/` chuyển hướng sang `/books`.

## Nạp dữ liệu mẫu

```bash
flask --app app seed
```

Thêm 4 danh mục và 8 sách mẫu, chỉ thêm mục còn thiếu (không ghi đè dữ liệu đã có).
Lệnh này cần bảng đã tồn tại: chạy `flask db upgrade` hoặc `AUTO_CREATE_TABLES=1` trước.

## Kiểm thử

```bash
python -m pytest
```

Fixture dùng SQLite trong bộ nhớ (`sqlite:///:memory:`), bật CSRF và tạo bảng bằng
`db.create_all()`. Nhóm kiểm thử gồm:

- định tuyến cơ bản và tìm/lọc sách, sách hết hàng;
- giỏ hàng lưu chỉ ID/số lượng, tôn trọng tồn kho, cập nhật/xóa/xóa hết;
- checkout: tạo đơn, giảm tồn kho, snapshot giá, phí vận chuyển (20.000; miễn phí
  từ 200.000), validation tên/điện thoại 10 số bắt đầu 0/địa chỉ/email, thiếu tồn kho
  không tạo đơn và nêu sản phẩm, CSRF bắt buộc;
- danh mục: trùng không phân biệt hoa thường, chỉ xóa danh mục rỗng;
- sách: validation giá ≥ 1.000, tồn kho ≥ 0, năm 1900–năm hiện tại, trùng tiêu đề,
  ảnh bìa JPG/PNG/WEBP tối đa 2MB, thay ảnh xóa ảnh cũ, sách đã có đơn không xóa được;
- đơn hàng: đúng luồng chuyển trạng thái, trạng thái cuối không đổi, hủy hoàn tồn kho
  một lần, lọc/tìm kiếm và thống kê.

## Quy tắc nghiệp vụ đã cài đặt

- **Giỏ hàng**: session chỉ lưu `{book_id: quantity}`, không lưu giá. Giá và thành tiền
  luôn đọc từ DB. Mọi thay đổi giỏ hàng là POST + CSRF + chuyển hướng (PRG).
- **Tồn kho**: thêm giỏ và cập nhật giỏ kiểm tra `quantity ≤ stock − đang có trong giỏ`.
  Checkout kiểm tra lại tồn kho ngay trước khi tạo đơn; nếu thiếu thì không tạo đơn và
  thông báo sách thiếu.
- **Đơn hàng**: trạng thái `Chờ xác nhận` → `Đang giao` → `Hoàn tất`, hoặc
  `Chờ xác nhận`/`Đang giao` → `Đã hủy`. `Hoàn tất` và `Đã hủy` là trạng thái cuối.
  Hủy đơn hoàn lại tồn kho đúng một lần; mỗi lần thay đổi trạng thái đều có mốc thời gian.
- **Sách**: tiêu đề duy nhất không phân biệt hoa thường; giá nguyên ≥ 1.000 ₫; tồn kho ≥ 0;
  năm 1900–năm hiện tại; ảnh bìa JPG/PNG/WEBP tối đa 2MB, tên tệp ngẫu nhiên, thay ảnh xóa
  ảnh cũ, sách được đơn hàng tham chiếu không xóa được.
- **Danh mục**: tên duy nhất không phân biệt hoa thường, chỉ xóa danh mục còn rỗng.

## Giới hạn / lưu ý triển khai

- **Khu vực `/admin` chưa có xác thực.** Đây là bài tập/demo; trước khi đưa vào production
  phải thêm đăng nhập và phân quyền (ví dụ Flask-Login + kiểm tra quyền trong mọi route
  `/admin`). Hiện tại bất kỳ ai cũng truy cập và thay đổi dữ liệu quản trị được.
- Không có biểu đồ thống kê (bài tập ghi không bắt buộc).
- Chưa có trang quên mật khẩu, thanh toán trực tuyến, hay tìm kiếm phức tạp.
- Khi chưa đặt `SECRET_KEY`, ứng dụng dùng khóa ngẫu nhiên tạm thời; production phải đặt biến môi trường.
- Bootstrap và các tài nguyên tĩnh khác nạp qua CDN.
