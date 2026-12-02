"""Dữ liệu mẫu của quán; lưu file để Flask tự tải lại khi chạy debug."""

SHOP = {
    "name": "Cà phê Góc Nhỏ",
    "address": "12 Nguyễn Huệ, Huế",
    "phone": "0901 234 567",
    "open": 7,
    "close": 22,
}

PROMOTIONS = [
    "Giảm 10% cho sinh viên khi xuất trình thẻ.",
    "Mua 2 ly cà phê, tặng 1 bánh quy.",
    "Miễn phí nâng cỡ vào thứ Hai.",
]

MENU = [
    {"name": "cà phê đen", "price": 25000, "available": True},
    {"name": "cà phê sữa", "price": 30000, "available": True},
    {"name": "bạc xỉu", "price": 35000, "available": False},
    {"name": "trà đào", "price": 40000, "available": True},
    {"name": "ca cao nóng", "price": 45000, "available": False},
]
