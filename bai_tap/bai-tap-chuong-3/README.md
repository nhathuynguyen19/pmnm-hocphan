# Quản lý danh mục sách và sách

Hoàn thiện từ bài `bai-tap-chuong-3`, không tạo dự án mới.
Ứng dụng bài tập chạy cục bộ, dùng Flask + Jinja2 + Flask-SQLAlchemy + SQLite.
Không có đăng nhập, phân quyền, API ghi dữ liệu, quản lý bạn đọc hay nghiệp vụ mượn/trả.

## Đối chiếu các bài hiện có

| Bài | Hiện trạng trước khi bổ sung |
| --- | --- |
| `bai-tap-chuong-3` | Gần nhất: danh sách sách, lọc danh mục, chi tiết, thống kê; dữ liệu trong list Python; chưa CRUD/SQLite |
| `calculator` | Máy tính, form GET/POST; có mẫu Student và SQLite, không quản lý sách |
| `cafe` | Thông tin quán, menu, template; không quản lý sách |
| `../../buoi-hoc/chuong-3` | Bài thực hành Flask; không quản lý sách |

Không bài nào đáp ứng đủ cả bốn yêu cầu trước khi bổ sung.
`calculator.zip` là bản đóng gói bài máy tính, không được dùng làm nền dự án sách.

### Kiến thức đã học được sử dụng

Đối chiếu ghi chú `Phần mềm mã nguồn mở` trong Obsidian:
- Buổi 3: Python, venv, pip.
- Buổi 4: Jinja2, templates, kế thừa `base.html`, vòng lặp/điều kiện.
- Buổi 5: GET (`request.args`), POST (`request.form`).
- Buổi 6: ORM, Flask-SQLAlchemy, `DeclarativeBase`, model, SQLite trong `instance/`.
- Repository sử dụng giấy phép MIT ở `../../LICENSE`.

Không dùng SPA, Docker, dịch vụ cloud, biểu đồ hay framework giao diện mới.
Phần bổ sung nhỏ ngoài mẫu bài học: quan hệ một–nhiều/khóa ngoại, kiểm tra dữ liệu,
token chống gửi form giả mạo, hàm `create_app` để tách database khi kiểm thử.

## Chạy ứng dụng

Thực hiện trong thư mục `bai_tap/bai-tap-chuong-3`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app app seed
python app.py
```

Mở <http://127.0.0.1:5000>.

- Bảng được tạo tự động khi khởi tạo ứng dụng.
- `seed` là tùy chọn: thêm 4 danh mục và 5 sách từ `data.py` chỉ khi **cả hai bảng rỗng**.
- Chạy lại `seed` khi đã có dữ liệu sẽ không chèn trùng hoặc ghi đè.
- Dữ liệu lưu tại `instance/library.db`, được giữ sau khi tắt/chạy lại và không đưa lên Git.
- Không cần chạy seed nếu muốn tự nhập dữ liệu từ đầu.
- `SECRET_KEY` lấy từ môi trường nếu có, nếu không sinh tạm mỗi lần khởi động.
  Vì vậy form mở trước khi khởi động lại có thể hết hạn; tải lại trang rồi gửi lại.

## Bốn yêu cầu và cách nghiệm thu

| Yêu cầu | Trang/thao tác | Kết quả cần quan sát |
| --- | --- | --- |
| CRUD danh mục sách | `/categories`: thêm, xem, sửa, xóa | Tên được lưu, cập nhật và biến mất sau khi xóa danh mục rỗng |
| CRUD sách theo danh mục | `/books`: thêm, xem chi tiết, sửa, xóa; chọn danh mục khi lưu | Sách liên kết đúng danh mục; đổi danh mục rồi lọc lại thấy sách ở danh mục mới |
| Dashboard quản lý | `/` | Tổng danh mục, tổng đầu sách, số sẵn sàng; số sách từng danh mục; liên kết tới các trang quản lý |
| SQLite | Tắt rồi chạy lại ứng dụng | Danh mục và sách vừa nhập vẫn còn trong `instance/library.db` |

### Quy tắc đơn giản

- Tên danh mục: 1–100 ký tự sau khi bỏ khoảng trắng hai đầu, không trùng tên chính xác.
- Tên sách: 1–200 ký tự; tác giả: 1–100 ký tự; năm: số nguyên 1–9999.
- Mỗi sách bắt buộc thuộc một danh mục tồn tại; một danh mục có thể chưa có sách.
- Không xóa danh mục đang có sách (HTTP 409); cần chuyển hoặc xóa sách trước.
- Thao tác thay đổi dữ liệu dùng POST, có token trong form; GET không xóa dữ liệu.
- Xóa có hộp xác nhận trên trình duyệt; server vẫn kiểm tra dữ liệu độc lập.
- Dashboard đếm **đầu sách**, không phải số bản sách vật lý.
- `available` chỉ là trạng thái sẵn sàng, không triển khai hệ thống mượn/trả.

## Cấu trúc và CSDL

```text
app.py                 model, route, kiểm tra dữ liệu, lệnh seed
data.py                dữ liệu mẫu của bài cũ
templates/             base, dashboard, danh sách, form, chi tiết, lỗi
static/style.css       CSS cơ bản, không phụ thuộc CDN
instance/library.db    database tự tạo, không commit
```

- `category`: `id` khóa chính, `name` bắt buộc và duy nhất.
- `book`: `id` khóa chính, `title`, `author`, `year`, `available`, `category_id`.
- `book.category_id` là khóa ngoại tới `category.id`, có index và `ON DELETE RESTRICT`.
- Mỗi kết nối SQLite bật `PRAGMA foreign_keys=ON`; ORM truyền giá trị bằng tham số.
- `db.create_all()` chỉ tạo bảng chưa tồn tại, **không** cập nhật schema database cũ.
  Nếu sau này thay đổi model, cần có kế hoạch migration/backup riêng, không xóa database chứa dữ liệu thật.
- Hai API GET của bài cũ vẫn giữ: `/api/books`, `/api/books/<id>`; đọc từ SQLite.
  Bộ lọc `/books?category=<id>` hiện dùng ID danh mục thay vì tên như bài cũ.
