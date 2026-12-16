"""The 34 provinces and cities of Vietnam since 1 July 2025 (Resolution 202/2025/QH15), in the app's three regions.

id          used in file names and in the app; never change one that was published
name/nameEn shown in the app, without "Tỉnh" / "Thành phố"
was/wasEn   the former provinces joined into it, so people still find the old name
Thanh Hóa is in the Central group (North Central Coast), although the old `vietnam-north.tar` box also covers it.
"""

REGIONS = [
    ("north", "Miền Bắc", "Northern Vietnam"),
    ("central", "Miền Trung & Tây Nguyên", "Central & Highlands"),
    ("south", "Miền Nam", "Southern Vietnam"),
]

# id, region, name, nameEn, former provinces (besides itself)
PROVINCES = [
    ("ha-noi", "north", "Hà Nội", "Hanoi", []),
    ("hai-phong", "north", "Hải Phòng", "Hai Phong", ["Hải Dương"]),
    ("quang-ninh", "north", "Quảng Ninh", "Quang Ninh", []),
    ("bac-ninh", "north", "Bắc Ninh", "Bac Ninh", ["Bắc Giang"]),
    ("hung-yen", "north", "Hưng Yên", "Hung Yen", ["Thái Bình"]),
    ("ninh-binh", "north", "Ninh Bình", "Ninh Binh", ["Hà Nam", "Nam Định"]),
    ("phu-tho", "north", "Phú Thọ", "Phu Tho", ["Vĩnh Phúc", "Hòa Bình"]),
    ("thai-nguyen", "north", "Thái Nguyên", "Thai Nguyen", ["Bắc Kạn"]),
    ("tuyen-quang", "north", "Tuyên Quang", "Tuyen Quang", ["Hà Giang"]),
    ("lao-cai", "north", "Lào Cai", "Lao Cai", ["Yên Bái"]),
    ("lai-chau", "north", "Lai Châu", "Lai Chau", []),
    ("dien-bien", "north", "Điện Biên", "Dien Bien", []),
    ("son-la", "north", "Sơn La", "Son La", []),
    ("lang-son", "north", "Lạng Sơn", "Lang Son", []),
    ("cao-bang", "north", "Cao Bằng", "Cao Bang", []),

    ("thanh-hoa", "central", "Thanh Hóa", "Thanh Hoa", []),
    ("nghe-an", "central", "Nghệ An", "Nghe An", []),
    ("ha-tinh", "central", "Hà Tĩnh", "Ha Tinh", []),
    ("quang-tri", "central", "Quảng Trị", "Quang Tri", ["Quảng Bình"]),
    ("hue", "central", "Huế", "Hue", []),
    ("da-nang", "central", "Đà Nẵng", "Da Nang", ["Quảng Nam"]),
    ("quang-ngai", "central", "Quảng Ngãi", "Quang Ngai", ["Kon Tum"]),
    ("gia-lai", "central", "Gia Lai", "Gia Lai", ["Bình Định"]),
    ("dak-lak", "central", "Đắk Lắk", "Dak Lak", ["Phú Yên"]),
    ("khanh-hoa", "central", "Khánh Hòa", "Khanh Hoa", ["Ninh Thuận"]),
    ("lam-dong", "central", "Lâm Đồng", "Lam Dong", ["Đắk Nông", "Bình Thuận"]),

    ("ho-chi-minh", "south", "TP. Hồ Chí Minh", "Ho Chi Minh City", ["Bình Dương", "Bà Rịa - Vũng Tàu"]),
    ("dong-nai", "south", "Đồng Nai", "Dong Nai", ["Bình Phước"]),
    ("tay-ninh", "south", "Tây Ninh", "Tay Ninh", ["Long An"]),
    ("dong-thap", "south", "Đồng Tháp", "Dong Thap", ["Tiền Giang"]),
    ("vinh-long", "south", "Vĩnh Long", "Vinh Long", ["Bến Tre", "Trà Vinh"]),
    ("an-giang", "south", "An Giang", "An Giang", ["Kiên Giang"]),
    ("can-tho", "south", "Cần Thơ", "Can Tho", ["Sóc Trăng", "Hậu Giang"]),
    ("ca-mau", "south", "Cà Mau", "Ca Mau", ["Bạc Liêu"]),
]

assert len(PROVINCES) == 34 and len({p[0] for p in PROVINCES}) == 34
