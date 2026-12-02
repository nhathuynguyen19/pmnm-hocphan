# Calculator

Ứng dụng máy tính viết bằng Python và Flask.

## Cấu trúc

```text
calculator/
├── src/
│   ├── app.py              # Ứng dụng Flask
│   ├── templates/
│   │   ├── home.html       # Layout chung và menu
│   │   └── calculator/
│   │       ├── index.html  # Ghép các template vào layout
│   │       ├── input.html  # Form A, B và toán tử
│   │       └── output.html # Kết quả phép tính
│   └── static/
│       └── css/
│           └── style.css   # Kiểu hiển thị
├── requirements.txt       # Thư viện Python
├── .gitignore
└── README.md
```

`.venv/` và `__pycache__/` là các thư mục cục bộ, được bỏ qua khi quản lý bằng Git.

## Cài đặt và chạy

Chạy các lệnh sau từ thư mục gốc `calculator/`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python src/app.py
```

Mở http://127.0.0.1:5000 trên trình duyệt. Nhấn `Ctrl+C` để dừng.

Ứng dụng hiện chạy ở chế độ debug, dùng cho phát triển cục bộ.

## Calculator

Menu Calculator mở `/calculator`; trang `/` cũng hiển thị máy tính.
Form gửi POST về cùng URL, nhận `a`, `b`, `op` với các toán tử `+`, `-`, `*`, `/`.
Số thập phân dùng dấu `.` hoặc `,` (không dùng dấu phân cách hàng nghìn).
Lỗi hiển thị dưới trường tương ứng; dữ liệu đã nhập được giữ lại.
Mỗi số được nhập tối đa 100 ký tự. Phép chia được tính với độ chính xác
200 chữ số có nghĩa; kết quả thập phân vô hạn sẽ được làm tròn theo giới hạn này.

## Kiểm tra

```bash
.venv/bin/python -B -m unittest discover -s tests -v
```

## Điểm học phần

Menu thứ hai mở `/course-grade`. Form gửi POST về cùng URL với ba ô:
chuyên cần (10%), giữa kỳ (30%), cuối kỳ (60%). Hàm `validate_score`
kiểm tra chung dữ liệu bắt buộc, định dạng thập phân và khoảng 0–10;
chấp nhận dấu `.` và `,`. Lỗi hiện dưới từng ô và giữ lại dữ liệu nhập.

Điểm học phần làm tròn một chữ số thập phân (5 làm tròn lên), sau đó
quy đổi: từ 8.5 là A, từ 7.0 là B, từ 5.5 là C, từ 4.0 là D,
còn lại là F. Cuối kỳ dưới 1 luôn là F (Điểm liệt).
Template nhập và kết quả nằm riêng trong `src/templates/course_grade/`.
