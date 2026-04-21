-- ══════════════════════════════════════════════════════════════
-- DATABASE SCHEMA — HotelReviews Vietnam  (FIXED v2.0)
-- SQL Server 2019+
-- ══════════════════════════════════════════════════════════════

USE master;
GO

IF NOT EXISTS (
    SELECT name FROM sys.databases WHERE name = N'BIG_DATA'
)
    CREATE DATABASE BIG_DATA
    COLLATE Vietnamese_CI_AS;
GO

USE BIG_DATA;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 1: BẢNG DỮ LIỆU
-- ══════════════════════════════════════════════════════════════

-- ── 1. KhuVuc ─────────────────────────────────────────────────
-- FIX: Thêm cột QuocGia (được tham chiếu trong nhiều views)
IF OBJECT_ID('KhuVuc', 'U') IS NULL
CREATE TABLE KhuVuc (
    MaKhuVuc    INT           IDENTITY(1,1) PRIMARY KEY,
    TinhThanh   NVARCHAR(100) NOT NULL,
    VungMien    NVARCHAR(50)  NOT NULL
        CONSTRAINT CK_KhuVuc_VungMien
        CHECK (VungMien IN (
            N'Miền Bắc', N'Miền Trung', N'Miền Nam'
        )),
    QuocGia     NVARCHAR(100) NOT NULL DEFAULT N'Việt Nam', -- FIX: thêm mới
    Tier        NVARCHAR(10)  NULL
        CONSTRAINT CK_KhuVuc_Tier
        CHECK (Tier IN ('tier_1', 'tier_2', 'tier_3')),
    CreatedAt   DATETIME      DEFAULT GETDATE(),
    UpdatedAt   DATETIME      DEFAULT GETDATE(),

    CONSTRAINT UQ_KhuVuc_TinhThanh UNIQUE (TinhThanh),
    INDEX IX_KhuVuc_VungMien (VungMien),
    INDEX IX_KhuVuc_Tier     (Tier)
);
GO

-- ── 2. CoSoLuuTru ─────────────────────────────────────────────
IF OBJECT_ID('CoSoLuuTru', 'U') IS NULL
CREATE TABLE CoSoLuuTru (
    MaCoSo          INT            IDENTITY(1,1) PRIMARY KEY,
    MaKhuVuc        INT            NOT NULL
        REFERENCES KhuVuc(MaKhuVuc),
    TenCoSo         NVARCHAR(500)  NOT NULL,
    DiaChiChiTiet   NVARCHAR(500)  NULL,
    SoSao           FLOAT          NULL
        CONSTRAINT CK_CoSo_SoSao
        CHECK (SoSao BETWEEN 0 AND 5),
    LoaiCoSo        NVARCHAR(50)   NOT NULL DEFAULT N'Khách Sạn'
        CONSTRAINT CK_CoSo_LoaiCoSo
        CHECK (LoaiCoSo IN (
            N'Khách Sạn', N'Resort',   N'Homestay',
            N'Nhà Nghỉ',  N'Căn Hộ',  N'Villa',
            N'Bungalow',  N'Hostel'
        )),
    DiemTrungBinh   FLOAT          NULL,
    TongSoReview    INT            DEFAULT 0,
    MoTa            NVARCHAR(50)   NULL,        -- URL hash (dedup key)
    NguonDuLieu     NVARCHAR(100)  NULL,
    UrlGoc          NVARCHAR(1000) NULL,
    CreatedAt       DATETIME       DEFAULT GETDATE(),
    UpdatedAt       DATETIME       DEFAULT GETDATE(),

    INDEX IX_CoSo_KhuVuc   (MaKhuVuc),
    INDEX IX_CoSo_LoaiCoSo (LoaiCoSo),
    INDEX IX_CoSo_DiemTB   (DiemTrungBinh DESC),
    INDEX IX_CoSo_MoTa     (MoTa),
    INDEX IX_CoSo_NguonDL  (NguonDuLieu)
);
GO

-- ── 3. LoaiPhong_Ve ───────────────────────────────────────────
-- FIX: Thêm GiaCoSo, SucChua (được tham chiếu trong vw_Dashboard_TongHop)
IF OBJECT_ID('LoaiPhong_Ve', 'U') IS NULL
CREATE TABLE LoaiPhong_Ve (
    MaLoai      INT           IDENTITY(1,1) PRIMARY KEY,
    MaCoSo      INT           NOT NULL
        REFERENCES CoSoLuuTru(MaCoSo),
    TenLoai     NVARCHAR(200) NOT NULL,
    MoTa        NVARCHAR(500) NULL,
    GiaCoSo     FLOAT         NULL,             -- FIX: thêm mới
    SucChua     INT           NULL,             -- FIX: thêm mới (số người)
    CreatedAt   DATETIME      DEFAULT GETDATE(),

    CONSTRAINT UQ_LoaiPhong_CoSo_Ten
        UNIQUE (MaCoSo, TenLoai),
    INDEX IX_LoaiPhong_CoSo (MaCoSo)
);
GO

-- ── 4. LichSuGia ──────────────────────────────────────────────
-- Giữ nguyên, đây là bảng chuẩn
IF OBJECT_ID('LichSuGia', 'U') IS NULL
CREATE TABLE LichSuGia (
    MaGia           INT      IDENTITY(1,1) PRIMARY KEY,
    MaLoai          INT      NOT NULL
        REFERENCES LoaiPhong_Ve(MaLoai),
    GiaHienTai      FLOAT    NOT NULL
        CONSTRAINT CK_LichSuGia_GiaHienTai
        CHECK (GiaHienTai > 0),
    GiaGoc          FLOAT    NULL,
    PhanTramGiam    FLOAT    NULL
        CONSTRAINT CK_LichSuGia_PhanTramGiam
        CHECK (PhanTramGiam BETWEEN 0 AND 100),
    DonViTien       NVARCHAR(10) NOT NULL DEFAULT 'VND', -- FIX: thêm mới
    ConPhong        BIT      DEFAULT 1,
    NgayCheck       DATE     DEFAULT CAST(GETDATE() AS DATE),
    CreatedAt       DATETIME DEFAULT GETDATE(),

    INDEX IX_LichSuGia_MaLoai    (MaLoai),
    INDEX IX_LichSuGia_NgayCheck (NgayCheck DESC),
    INDEX IX_LichSuGia_Gia       (GiaHienTai)
);
GO

-- ── 5. DanhGia ────────────────────────────────────────────────
IF OBJECT_ID('DanhGia', 'U') IS NULL
CREATE TABLE DanhGia (
    MaDanhGia       INT            IDENTITY(1,1) PRIMARY KEY,
    MaCoSo          INT            NOT NULL
        REFERENCES CoSoLuuTru(MaCoSo),
    TenKhachHang    NVARCHAR(200)  NOT NULL DEFAULT N'Ẩn danh',
    QuocTich        NVARCHAR(100)  NULL,
    NgonNgu         NVARCHAR(10)   NOT NULL DEFAULT 'vi',
    LoaiKhach       NVARCHAR(50)   NULL,
    SoDiem          FLOAT          NULL
        CONSTRAINT CK_DanhGia_SoDiem
        CHECK (SoDiem BETWEEN 0 AND 10),
    NoiDungBinhLuan NVARCHAR(4000) NULL,
    TieuDe          NVARCHAR(500)  NULL,
    NgayDanhGia     DATE           NULL,
    LoaiPhongDaO    NVARCHAR(200)  NULL,
    NhanCamXuc      NVARCHAR(20)   NULL
        CONSTRAINT CK_DanhGia_NhanCamXuc
        CHECK (NhanCamXuc IN (
            N'Tích cực', N'Tiêu cực', N'Trung lập'
        )),
    ReviewHash      CHAR(32)       NULL,
    NguonDuLieu     NVARCHAR(100)  NULL,
    CreatedAt       DATETIME       DEFAULT GETDATE(),

    CONSTRAINT UQ_DanhGia_Hash
        UNIQUE (ReviewHash),
    INDEX IX_DanhGia_CoSo      (MaCoSo),
    INDEX IX_DanhGia_NgonNgu   (NgonNgu),
    INDEX IX_DanhGia_LoaiKhach (LoaiKhach),
    INDEX IX_DanhGia_CamXuc    (NhanCamXuc),
    INDEX IX_DanhGia_NgayDG    (NgayDanhGia DESC),
    INDEX IX_DanhGia_Diem      (SoDiem DESC),
    INDEX IX_DanhGia_NguonDL   (NguonDuLieu)
);
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 2: SEED DATA
-- ══════════════════════════════════════════════════════════════

IF NOT EXISTS (SELECT 1 FROM KhuVuc)
BEGIN
    INSERT INTO KhuVuc (TinhThanh, VungMien, Tier) VALUES
    -- Tier 1
    (N'Hà Nội',           N'Miền Bắc',   'tier_1'),
    (N'Hồ Chí Minh',      N'Miền Nam',   'tier_1'),
    (N'Đà Nẵng',          N'Miền Trung', 'tier_1'),
    (N'Khánh Hòa',        N'Miền Trung', 'tier_1'),
    (N'Kiên Giang',       N'Miền Nam',   'tier_1'),
    (N'Lâm Đồng',         N'Miền Trung', 'tier_1'),
    (N'Quảng Nam',        N'Miền Trung', 'tier_1'),
    (N'Thừa Thiên Huế',   N'Miền Trung', 'tier_1'),
    (N'Quảng Ninh',       N'Miền Bắc',   'tier_1'),
    (N'Lào Cai',          N'Miền Bắc',   'tier_1'),
    -- Tier 2
    (N'Bình Thuận',       N'Miền Trung', 'tier_2'),
    (N'Bà Rịa-Vũng Tàu', N'Miền Nam',   'tier_2'),
    (N'Ninh Bình',        N'Miền Bắc',   'tier_2'),
    (N'Hải Phòng',        N'Miền Bắc',   'tier_2'),
    (N'Bình Định',        N'Miền Trung', 'tier_2'),
    (N'Phú Yên',          N'Miền Trung', 'tier_2'),
    (N'Đắk Lắk',         N'Miền Trung', 'tier_2'),
    (N'Hà Giang',         N'Miền Bắc',   'tier_2'),
    (N'Điện Biên',        N'Miền Bắc',   'tier_2'),
    (N'Sơn La',           N'Miền Bắc',   'tier_2'),
    (N'Hòa Bình',         N'Miền Bắc',   'tier_2'),
    (N'Thanh Hóa',        N'Miền Trung', 'tier_2'),
    (N'Nghệ An',          N'Miền Trung', 'tier_2'),
    (N'Quảng Bình',       N'Miền Trung', 'tier_2'),
    -- Tier 3
    (N'An Giang',         N'Miền Nam',   'tier_3'),
    (N'Bạc Liêu',         N'Miền Nam',   'tier_3'),
    (N'Bắc Giang',        N'Miền Bắc',   'tier_3'),
    (N'Bắc Kạn',          N'Miền Bắc',   'tier_3'),
    (N'Bắc Ninh',         N'Miền Bắc',   'tier_3'),
    (N'Bến Tre',          N'Miền Nam',   'tier_3'),
    (N'Bình Dương',       N'Miền Nam',   'tier_3'),
    (N'Bình Phước',       N'Miền Nam',   'tier_3'),
    (N'Cà Mau',           N'Miền Nam',   'tier_3'),
    (N'Cần Thơ',          N'Miền Nam',   'tier_3'),
    (N'Cao Bằng',         N'Miền Bắc',   'tier_3'),
    (N'Đắk Nông',         N'Miền Trung', 'tier_3'),
    (N'Đồng Nai',         N'Miền Nam',   'tier_3'),
        (N'Đồng Tháp',        N'Miền Nam',   'tier_3'),
    (N'Gia Lai',          N'Miền Trung', 'tier_3'),
    (N'Hà Nam',           N'Miền Bắc',   'tier_3'),
    (N'Hà Tĩnh',          N'Miền Trung', 'tier_3'),
    (N'Hải Dương',        N'Miền Bắc',   'tier_3'),
    (N'Hậu Giang',        N'Miền Nam',   'tier_3'),
    (N'Hưng Yên',         N'Miền Bắc',   'tier_3'),
    (N'Kon Tum',          N'Miền Trung', 'tier_3'),
    (N'Lai Châu',         N'Miền Bắc',   'tier_3'),
    (N'Lạng Sơn',         N'Miền Bắc',   'tier_3'),
    (N'Long An',          N'Miền Nam',   'tier_3'),
    (N'Nam Định',         N'Miền Bắc',   'tier_3'),
    (N'Ninh Thuận',       N'Miền Trung', 'tier_3'),
    (N'Phú Thọ',          N'Miền Bắc',   'tier_3'),
    (N'Quảng Ngãi',       N'Miền Trung', 'tier_3'),
    (N'Quảng Trị',        N'Miền Trung', 'tier_3'),
    (N'Sóc Trăng',        N'Miền Nam',   'tier_3'),
    (N'Tây Ninh',         N'Miền Nam',   'tier_3'),
    (N'Thái Bình',        N'Miền Bắc',   'tier_3'),
    (N'Thái Nguyên',      N'Miền Bắc',   'tier_3'),
    (N'Tiền Giang',       N'Miền Nam',   'tier_3'),
    (N'Trà Vinh',         N'Miền Nam',   'tier_3'),
    (N'Tuyên Quang',      N'Miền Bắc',   'tier_3'),
    (N'Vĩnh Long',        N'Miền Nam',   'tier_3'),
    (N'Vĩnh Phúc',        N'Miền Bắc',   'tier_3'),
    (N'Yên Bái',          N'Miền Bắc',   'tier_3');
END
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 3: VIEWS
-- ══════════════════════════════════════════════════════════════

-- ── View 1: Tổng hợp theo tỉnh ────────────────────────────────
CREATE OR ALTER VIEW vw_TongHop_Tinh AS
SELECT
    kv.MaKhuVuc,
    kv.TinhThanh,
    kv.VungMien,
    kv.QuocGia,
    kv.Tier,
    COUNT(DISTINCT cs.MaCoSo)                        AS TongCoSo,
    COUNT(DISTINCT CASE
        WHEN cs.LoaiCoSo = N'Khách Sạn'
        THEN cs.MaCoSo END)                          AS SoKhachSan,
    COUNT(DISTINCT CASE
        WHEN cs.LoaiCoSo = N'Resort'
        THEN cs.MaCoSo END)                          AS SoResort,
    COUNT(DISTINCT CASE
        WHEN cs.LoaiCoSo = N'Homestay'
        THEN cs.MaCoSo END)                          AS SoHomestay,
    COUNT(dg.MaDanhGia)                              AS TongDanhGia,
    SUM(CASE WHEN dg.NgonNgu = 'vi'
             THEN 1 ELSE 0 END)                      AS KhachViet,
    SUM(CASE WHEN dg.NgonNgu != 'vi'
             THEN 1 ELSE 0 END)                      AS KhachQuocTe,
    ROUND(AVG(CAST(dg.SoDiem AS FLOAT)), 2)          AS DiemTrungBinh,
    ROUND(
        SUM(CASE WHEN dg.NhanCamXuc = N'Tích cực'
                 THEN 1.0 ELSE 0 END)
        / NULLIF(COUNT(dg.MaDanhGia), 0) * 100
    , 1)                                             AS TyLeTichCuc_Pct,
    ROUND(AVG(lg.GiaHienTai), 0)                     AS GiaTrungBinh_VND,
    ROUND(MIN(lg.GiaHienTai), 0)                     AS GiaThapNhat_VND,
    ROUND(MAX(lg.GiaHienTai), 0)                     AS GiaCaoNhat_VND
FROM KhuVuc kv
LEFT JOIN CoSoLuuTru   cs ON cs.MaKhuVuc = kv.MaKhuVuc
LEFT JOIN DanhGia      dg ON dg.MaCoSo   = cs.MaCoSo
LEFT JOIN LoaiPhong_Ve lp ON lp.MaCoSo   = cs.MaCoSo
LEFT JOIN LichSuGia    lg ON lg.MaLoai   = lp.MaLoai
GROUP BY
    kv.MaKhuVuc,
    kv.TinhThanh,
    kv.VungMien,
    kv.QuocGia,
    kv.Tier;
GO

-- ── View 2: Top khách sạn theo điểm ──────────────────────────
CREATE OR ALTER VIEW vw_TopKhachSan AS
SELECT TOP 1000
    cs.MaCoSo,
    cs.TenCoSo,
    cs.LoaiCoSo,
    cs.SoSao,
    kv.TinhThanh,
    kv.VungMien,
    kv.QuocGia,
    cs.DiemTrungBinh,
    cs.TongSoReview,
    ROUND(AVG(lg.GiaHienTai), 0)                     AS GiaTB_VND,
    ROUND(
        SUM(CASE WHEN dg.NhanCamXuc = N'Tích cực'
                 THEN 1.0 ELSE 0 END)
        / NULLIF(COUNT(dg.MaDanhGia), 0) * 100
    , 1)                                             AS TyLeTichCuc_Pct,
    SUM(CASE WHEN dg.NgonNgu = 'vi'
             THEN 1 ELSE 0 END)                      AS KhachViet,
    SUM(CASE WHEN dg.NgonNgu != 'vi'
             THEN 1 ELSE 0 END)                      AS KhachQuocTe,
    cs.NguonDuLieu,
    cs.UrlGoc
FROM CoSoLuuTru    cs
INNER JOIN KhuVuc      kv ON kv.MaKhuVuc = cs.MaKhuVuc
LEFT  JOIN DanhGia     dg ON dg.MaCoSo   = cs.MaCoSo
LEFT  JOIN LoaiPhong_Ve lp ON lp.MaCoSo  = cs.MaCoSo
LEFT  JOIN LichSuGia   lg ON lg.MaLoai   = lp.MaLoai
WHERE cs.DiemTrungBinh IS NOT NULL
GROUP BY
    cs.MaCoSo,    cs.TenCoSo,
    cs.LoaiCoSo,  cs.SoSao,
    kv.TinhThanh, kv.VungMien,
    kv.QuocGia,
    cs.DiemTrungBinh, cs.TongSoReview,
    cs.NguonDuLieu,   cs.UrlGoc
ORDER BY cs.DiemTrungBinh DESC, cs.TongSoReview DESC;
GO

-- ── View 3: Tổng quan theo nguồn dữ liệu ─────────────────────
CREATE OR ALTER VIEW vw_TongQuan_NguonDuLieu AS
SELECT
    d.NguonDuLieu,
    COUNT(d.MaDanhGia)                               AS TongDanhGia,
    COUNT(DISTINCT d.MaCoSo)                         AS TongCoSo,
    ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)           AS DiemTrungBinh,
    SUM(CASE WHEN d.NgonNgu = 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
             THEN 1 ELSE 0 END)                      AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
             THEN 1 ELSE 0 END)                      AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
             THEN 1 ELSE 0 END)                      AS TrungLap,
    MIN(d.NgayDanhGia)                               AS NgaySomNhat,
    MAX(d.NgayDanhGia)                               AS NgayMuonNhat
FROM DanhGia d
WHERE d.NoiDungBinhLuan IS NOT NULL
GROUP BY d.NguonDuLieu;
GO

-- ── View 4: Đánh giá theo khu vực ────────────────────────────
-- FIX: Bỏ k.QuocGia → đã thêm vào bảng KhuVuc
CREATE OR ALTER VIEW vw_DanhGia_KhuVuc AS
SELECT
    k.MaKhuVuc,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,
    COUNT(d.MaDanhGia)                               AS TongDanhGia,
    COUNT(DISTINCT c.MaCoSo)                         AS TongCoSo,
    ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)           AS DiemTrungBinh,
    SUM(CASE WHEN d.NgonNgu = 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
             THEN 1 ELSE 0 END)                      AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
             THEN 1 ELSE 0 END)                      AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
             THEN 1 ELSE 0 END)                      AS TrungLap,
    ROUND(AVG(CAST(c.SoSao AS FLOAT)), 2)            AS SoSaoTrungBinh
FROM KhuVuc k
LEFT JOIN CoSoLuuTru c ON k.MaKhuVuc = c.MaKhuVuc
LEFT JOIN DanhGia    d ON c.MaCoSo   = d.MaCoSo
GROUP BY
    k.MaKhuVuc,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier;
GO

-- ── View 5: Xu hướng đánh giá theo tháng ─────────────────────
CREATE OR ALTER VIEW vw_XuHuong_TheoThang AS
SELECT
    YEAR(d.NgayDanhGia)                              AS Nam,
    MONTH(d.NgayDanhGia)                             AS Thang,
    FORMAT(d.NgayDanhGia, 'yyyy-MM')                 AS NamThang,
    d.NguonDuLieu,
    COUNT(d.MaDanhGia)                               AS TongDanhGia,
    ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)           AS DiemTrungBinh,
    SUM(CASE WHEN d.NgonNgu = 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
             THEN 1 ELSE 0 END)                      AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
             THEN 1 ELSE 0 END)                      AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
             THEN 1 ELSE 0 END)                      AS TrungLap
FROM DanhGia d
WHERE
    d.NgayDanhGia     IS NOT NULL
    AND d.NoiDungBinhLuan IS NOT NULL
GROUP BY
    YEAR(d.NgayDanhGia),
    MONTH(d.NgayDanhGia),
    FORMAT(d.NgayDanhGia, 'yyyy-MM'),
    d.NguonDuLieu;
GO

-- ── View 6: Phân tích sentiment theo tháng ───────────────────
CREATE OR ALTER VIEW vw_Sentiment_TheoThang AS
SELECT
    kv.TinhThanh,
    kv.VungMien,
    YEAR(dg.NgayDanhGia)                             AS Nam,
    MONTH(dg.NgayDanhGia)                            AS Thang,
    dg.NhanCamXuc,
    dg.NgonNgu,
    COUNT(*)                                         AS SoLuong,
    ROUND(AVG(CAST(dg.SoDiem AS FLOAT)), 2)          AS DiemTB
FROM DanhGia dg
INNER JOIN CoSoLuuTru cs ON cs.MaCoSo   = dg.MaCoSo
INNER JOIN KhuVuc     kv ON kv.MaKhuVuc = cs.MaKhuVuc
WHERE
    dg.NgayDanhGia IS NOT NULL
    AND dg.NhanCamXuc  IS NOT NULL
GROUP BY     
    kv.TinhThanh,
    kv.VungMien,
    YEAR(dg.NgayDanhGia),
    MONTH(dg.NgayDanhGia),
    dg.NhanCamXuc,
    dg.NgonNgu;
GO

-- ── View 7: Top cơ sở lưu trú ────────────────────────────────
CREATE OR ALTER VIEW vw_Top_CoSoLuuTru AS
SELECT
    c.MaCoSo,
    c.TenCoSo,
    c.LoaiCoSo,
    c.DiaChiChiTiet,
    c.SoSao,
    c.DiemTrungBinh,
    c.TongSoReview,
    c.UrlGoc,
    c.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,
    COUNT(d.MaDanhGia)                               AS TongDanhGia,
    SUM(CASE WHEN d.NgonNgu = 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi'
             THEN 1 ELSE 0 END)                      AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
             THEN 1 ELSE 0 END)                      AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
             THEN 1 ELSE 0 END)                      AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
             THEN 1 ELSE 0 END)                      AS TrungLap,
    CAST(
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1.0 ELSE 0 END)
        / NULLIF(COUNT(d.MaDanhGia), 0) * 100
    AS DECIMAL(5,2))                                 AS TiLeTichCuc
FROM CoSoLuuTru c
LEFT JOIN KhuVuc  k ON c.MaKhuVuc = k.MaKhuVuc
LEFT JOIN DanhGia d ON c.MaCoSo   = d.MaCoSo
GROUP BY
    c.MaCoSo,
    c.TenCoSo,
    c.LoaiCoSo,
    c.DiaChiChiTiet,
    c.SoSao,
    c.DiemTrungBinh,
    c.TongSoReview,
    c.UrlGoc,
    c.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier;
GO

-- ── View 8: Phân tích cảm xúc tổng hợp ──────────────────────
CREATE OR ALTER VIEW vw_CamXuc_TongHop AS
SELECT
    d.NhanCamXuc,
    d.NgonNgu,
    d.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    c.LoaiCoSo,
    COUNT(d.MaDanhGia)                               AS SoLuong,
    ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)           AS DiemTrungBinh,
    MIN(d.NgayDanhGia)                               AS NgaySomNhat,
    MAX(d.NgayDanhGia)                               AS NgayMuonNhat
FROM DanhGia d
LEFT JOIN CoSoLuuTru c ON d.MaCoSo   = c.MaCoSo
LEFT JOIN KhuVuc     k ON c.MaKhuVuc = k.MaKhuVuc
WHERE d.NhanCamXuc IS NOT NULL
GROUP BY
    d.NhanCamXuc,
    d.NgonNgu,
    d.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    c.LoaiCoSo;
GO

-- ── View 9: Loại khách theo khu vực ──────────────────────────
CREATE OR ALTER VIEW vw_LoaiKhach_KhuVuc AS
SELECT
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,
    d.LoaiKhach,
    d.NgonNgu,
    COUNT(d.MaDanhGia)                               AS SoLuong,
    ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)           AS DiemTrungBinh,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
             THEN 1 ELSE 0 END)                      AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
             THEN 1 ELSE 0 END)                      AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
             THEN 1 ELSE 0 END)                      AS TrungLap
FROM DanhGia d
LEFT JOIN CoSoLuuTru c ON d.MaCoSo   = c.MaCoSo
LEFT JOIN KhuVuc     k ON c.MaKhuVuc = k.MaKhuVuc
WHERE
    d.LoaiKhach IS NOT NULL
    AND d.LoaiKhach != ''
GROUP BY
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,
    d.LoaiKhach,
    d.NgonNgu;
GO

-- ── View 10: Giá phòng theo khu vực ──────────────────────────
-- FIX: Sửa tên bảng LoaiPhong → LoaiPhong_Ve
--      Sửa tên cột MaLichSu → MaGia
--      Sửa tên cột Gia      → GiaHienTai
--      Thêm cột DonViTien vào LichSuGia
CREATE OR ALTER VIEW vw_GiaPhong_KhuVuc AS
SELECT
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,
    c.LoaiCoSo,
    lp.TenLoai                                       AS TenLoaiPhong,
    COUNT(lg.MaGia)                                  AS SoLuongGia,
    ROUND(AVG(CAST(lg.GiaHienTai AS FLOAT)), 0)      AS GiaTrungBinh,
    ROUND(MIN(lg.GiaHienTai), 0)                     AS GiaThapNhat,
    ROUND(MAX(lg.GiaHienTai), 0)                     AS GiaCaoNhat,
    lg.DonViTien
FROM LichSuGia     lg
LEFT JOIN LoaiPhong_Ve lp ON lg.MaLoai   = lp.MaLoai
LEFT JOIN CoSoLuuTru   c  ON lp.MaCoSo   = c.MaCoSo
LEFT JOIN KhuVuc       k  ON c.MaKhuVuc  = k.MaKhuVuc
WHERE lg.GiaHienTai > 0
GROUP BY
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,
    c.LoaiCoSo,
    lp.TenLoai,
    lg.DonViTien;
GO

-- ── View 11: Dashboard tổng hợp ──────────────────────────────
-- FIX: Bỏ lp.GiaCoSo, lp.SucChua tham chiếu sai bảng LoaiPhong
--      Dùng đúng LoaiPhong_Ve JOIN qua LoaiPhongDaO + MaCoSo
--      Bỏ k.QuocGia → đã có trong KhuVuc
CREATE OR ALTER VIEW vw_Dashboard_TongHop AS
SELECT
    -- Thông tin cơ sở
    c.MaCoSo,
    c.TenCoSo,
    c.LoaiCoSo,
    c.SoSao,
    c.DiemTrungBinh,
    c.NguonDuLieu                                    AS NguonCoSo,

    -- Thông tin khu vực
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    k.Tier,

    -- Thông tin đánh giá
    d.MaDanhGia,
    d.TenKhachHang,
    d.QuocTich,
    d.NgonNgu,
    d.LoaiKhach,
    d.SoDiem,
    d.NhanCamXuc,
    d.NgayDanhGia,
    d.LoaiPhongDaO,
    d.NguonDuLieu                                    AS NguonDanhGia,

    -- Thông tin loại phòng
    -- FIX: JOIN đúng qua LoaiPhong_Ve
    lp.TenLoai                                       AS TenLoaiPhong,
    lp.GiaCoSo,
    lp.SucChua,

    -- Computed columns
    YEAR(d.NgayDanhGia)                              AS Nam,
    MONTH(d.NgayDanhGia)                             AS Thang,
    DATEPART(QUARTER, d.NgayDanhGia)                 AS Quy,
    CASE
        WHEN d.SoDiem >= 8.0 THEN N'Xuất sắc'
        WHEN d.SoDiem >= 6.0 THEN N'Tốt'
        WHEN d.SoDiem >= 4.0 THEN N'Trung bình'
        ELSE N'Kém'
    END                                              AS XepLoaiDiem,
    CASE
        WHEN d.NgonNgu = 'vi' THEN N'Khách Việt Nam'
        ELSE N'Khách Quốc tế'
    END                                              AS PhanLoaiKhach
FROM CoSoLuuTru c
LEFT JOIN KhuVuc       k  ON c.MaKhuVuc       = k.MaKhuVuc
LEFT JOIN DanhGia      d  ON c.MaCoSo         = d.MaCoSo
-- FIX: JOIN LoaiPhong_Ve đúng cột
LEFT JOIN LoaiPhong_Ve lp ON lp.MaCoSo        = c.MaCoSo
                          AND lp.TenLoai       = d.LoaiPhongDaO
WHERE d.NoiDungBinhLuan IS NOT NULL;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 4: STORED PROCEDURES
-- ══════════════════════════════════════════════════════════════

-- ── SP 1: Cập nhật điểm trung bình ───────────────────────────
CREATE OR ALTER PROCEDURE sp_CapNhat_DiemTrungBinh
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE c
    SET
        c.DiemTrungBinh = sub.DiemTB,
        c.TongSoReview  = sub.TongReview,
        c.UpdatedAt     = GETDATE()
    FROM CoSoLuuTru c
    INNER JOIN (
        SELECT
            MaCoSo,
            ROUND(AVG(CAST(SoDiem AS FLOAT)), 2)     AS DiemTB,
            COUNT(*)                                  AS TongReview
        FROM DanhGia
        WHERE
            SoDiem            >  0
            AND NoiDungBinhLuan IS NOT NULL
        GROUP BY MaCoSo
    ) sub ON sub.MaCoSo = c.MaCoSo;

    PRINT CONCAT(
        N'✅ sp_CapNhat_DiemTrungBinh hoàn thành | ',
        N'Rows updated: ', @@ROWCOUNT
    );
END;
GO

-- ── SP 2: Thống kê nhanh ─────────────────────────────────────
CREATE OR ALTER PROCEDURE sp_ThongKe_Nhanh
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        N'Tổng cơ sở lưu trú'   AS ChiTieu,
        CAST(COUNT(*) AS NVARCHAR(50)) AS GiaTri
    FROM CoSoLuuTru
    UNION ALL
    SELECT
        N'Tổng đánh giá',
        CAST(COUNT(*) AS NVARCHAR(50))
    FROM DanhGia
    UNION ALL
    SELECT
        N'Tổng tỉnh thành',
        CAST(COUNT(*) AS NVARCHAR(50))
    FROM KhuVuc
    UNION ALL
    SELECT
        N'Khách Việt',
        CAST(SUM(CASE WHEN NgonNgu = 'vi'
                      THEN 1 ELSE 0 END) AS NVARCHAR(50))
    FROM DanhGia
    UNION ALL
    SELECT
        N'Khách Quốc Tế',
        CAST(SUM(CASE WHEN NgonNgu != 'vi'
                      THEN 1 ELSE 0 END) AS NVARCHAR(50))
    FROM DanhGia
    UNION ALL
    SELECT
        N'Điểm TB toàn quốc',
        CAST(ROUND(AVG(CAST(SoDiem AS FLOAT)), 2) AS NVARCHAR(50))
    FROM DanhGia
    WHERE SoDiem > 0
    UNION ALL
    SELECT
        N'Tỷ lệ tích cực %',
        CAST(ROUND(
            SUM(CASE WHEN NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(*), 0) * 100
        , 1) AS NVARCHAR(50))
    FROM DanhGia
    WHERE NhanCamXuc IS NOT NULL;
END;
GO

-- ── SP 3: Báo cáo tổng hợp ───────────────────────────────────
-- FIX: Bỏ ORDER BY trong subquery (không hợp lệ SQL Server)
CREATE OR ALTER PROCEDURE sp_BaoCao_TongHop
AS
BEGIN
    SET NOCOUNT ON;

    -- Tổng quan
    SELECT
        N'Tổng quan'                                 AS BaoCao,
        COUNT(DISTINCT c.MaCoSo)                     AS TongCoSo,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        SUM(CASE WHEN d.NgonNgu = 'vi'
                 THEN 1 ELSE 0 END)                  AS DanhGiaVN,
        SUM(CASE WHEN d.NgonNgu != 'vi'
                 THEN 1 ELSE 0 END)                  AS DanhGiaQT,
        SUM(CASE WHEN d.NhanCamXuc IS NOT NULL
                 THEN 1 ELSE 0 END)                  AS DaPhanTich,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB
    FROM CoSoLuuTru c
    LEFT JOIN DanhGia d ON c.MaCoSo = d.MaCoSo;

    -- Theo nguồn dữ liệu
    SELECT
        d.NguonDuLieu,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
                 THEN 1 ELSE 0 END)                  AS TrungLap,
        CAST(
            SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(d.MaDanhGia), 0) * 100
        AS DECIMAL(5,2))                             AS TiLeTichCuc
    FROM DanhGia d
    WHERE d.NoiDungBinhLuan IS NOT NULL
    GROUP BY d.NguonDuLieu;

    -- Theo vùng miền
    SELECT
        k.VungMien,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        COUNT(DISTINCT c.MaCoSo)                     AS TongCoSo,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
                 THEN 1 ELSE 0 END)                  AS TrungLap
    FROM KhuVuc k
    LEFT JOIN CoSoLuuTru c ON k.MaKhuVuc = c.MaKhuVuc
    LEFT JOIN DanhGia    d ON c.MaCoSo   = d.MaCoSo
    GROUP BY k.VungMien;

    -- Theo loại cơ sở
    SELECT
        c.LoaiCoSo,
        COUNT(DISTINCT c.MaCoSo)                     AS TongCoSo,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        ROUND(AVG(CAST(c.SoSao AS FLOAT)), 1)        AS SoSaoTB,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc,
        CAST(
            SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(d.MaDanhGia), 0) * 100
        AS DECIMAL(5,2))                             AS TiLeTichCuc
    FROM CoSoLuuTru c
    LEFT JOIN DanhGia d ON c.MaCoSo = d.MaCoSo
    GROUP BY c.LoaiCoSo;

    -- Theo tier
    SELECT
        k.Tier,
        COUNT(DISTINCT c.MaCoSo)                     AS TongCoSo,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NgonNgu = 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachViet,
        SUM(CASE WHEN d.NgonNgu != 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachQuocTe,
        CAST(
            SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(d.MaDanhGia), 0) * 100
        AS DECIMAL(5,2))                             AS TiLeTichCuc
    FROM KhuVuc k
    LEFT JOIN CoSoLuuTru c ON k.MaKhuVuc = c.MaKhuVuc
    LEFT JOIN DanhGia    d ON c.MaCoSo   = d.MaCoSo
    GROUP BY k.Tier;
END;
GO

-- ── SP 4: Tìm kiếm cơ sở lưu trú ────────────────────────────
CREATE OR ALTER PROCEDURE sp_TimKiem_CoSo
    @TinhThanh   NVARCHAR(100) = NULL,
    @LoaiCoSo    NVARCHAR(50)  = NULL,
    @SoSaoMin    FLOAT         = NULL,
    @SoSaoMax    FLOAT         = NULL,
    @DiemTBMin   FLOAT         = NULL,
    @GiaMin      FLOAT         = NULL,
    @GiaMax      FLOAT         = NULL,
    @PageSize    INT           = 20,
    @PageNumber  INT           = 1
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        c.MaCoSo,
        c.TenCoSo,
        c.LoaiCoSo,
        c.DiaChiChiTiet,
        c.SoSao,
        c.DiemTrungBinh,
        c.TongSoReview,
        c.UrlGoc,
        k.TinhThanh,
        k.VungMien,
        k.Tier,
        ROUND(AVG(lg.GiaHienTai), 0)                 AS GiaTB_VND,
        ROUND(MIN(lg.GiaHienTai), 0)                 AS GiaThapNhat_VND,
        CAST(
            SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(d.MaDanhGia), 0) * 100
        AS DECIMAL(5,2))                             AS TiLeTichCuc
    FROM CoSoLuuTru c
    INNER JOIN KhuVuc       k  ON c.MaKhuVuc = k.MaKhuVuc
    LEFT  JOIN DanhGia      d  ON c.MaCoSo   = d.MaCoSo
    LEFT  JOIN LoaiPhong_Ve lp ON lp.MaCoSo  = c.MaCoSo
    LEFT  JOIN LichSuGia    lg ON lg.MaLoai  = lp.MaLoai
    WHERE
        (@TinhThanh IS NULL OR k.TinhThanh = @TinhThanh)
        AND (@LoaiCoSo  IS NULL OR c.LoaiCoSo  = @LoaiCoSo)
        AND (@SoSaoMin  IS NULL OR c.SoSao     >= @SoSaoMin)
        AND (@SoSaoMax  IS NULL OR c.SoSao     <= @SoSaoMax)
        AND (@DiemTBMin IS NULL OR c.DiemTrungBinh >= @DiemTBMin)
    GROUP BY
        c.MaCoSo,
        c.TenCoSo,
        c.LoaiCoSo,
        c.DiaChiChiTiet,
        c.SoSao,
        c.DiemTrungBinh,
        c.TongSoReview,
        c.UrlGoc,
        k.TinhThanh,
        k.VungMien,
        k.Tier
    HAVING
        (@GiaMin IS NULL OR MIN(lg.GiaHienTai) >= @GiaMin)
        AND (@GiaMax IS NULL OR MIN(lg.GiaHienTai) <= @GiaMax)
    ORDER BY c.DiemTrungBinh DESC, c.TongSoReview DESC
    OFFSET (@PageNumber - 1) * @PageSize ROWS
    FETCH NEXT @PageSize ROWS ONLY;
END;
GO

-- ── SP 5: Thống kê theo khoảng thời gian ─────────────────────
CREATE OR ALTER PROCEDURE sp_ThongKe_KhoangThoiGian
    @TuNgay  DATE = NULL,
    @DenNgay DATE = NULL
AS
BEGIN
    SET NOCOUNT ON;

    -- Gán mặc định nếu NULL
    SET @TuNgay  = ISNULL(@TuNgay,  DATEADD(YEAR, -1, CAST(GETDATE() AS DATE)));
    SET @DenNgay = ISNULL(@DenNgay, CAST(GETDATE() AS DATE));

    -- Tổng quan khoảng thời gian
    SELECT
        @TuNgay                                      AS TuNgay,
        @DenNgay                                     AS DenNgay,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        COUNT(DISTINCT d.MaCoSo)                     AS TongCoSo,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NgonNgu = 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachViet,
        SUM(CASE WHEN d.NgonNgu != 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachQuocTe,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
                 THEN 1 ELSE 0 END)                  AS TrungLap,
        CAST(
            SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(d.MaDanhGia), 0) * 100
        AS DECIMAL(5,2))                             AS TiLeTichCuc
    FROM DanhGia d
    WHERE
        d.NgayDanhGia BETWEEN @TuNgay AND @DenNgay;

    -- Theo tháng trong khoảng
    SELECT
        YEAR(d.NgayDanhGia)                          AS Nam,
        MONTH(d.NgayDanhGia)                         AS Thang,
        FORMAT(d.NgayDanhGia, 'yyyy-MM')             AS NamThang,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc
    FROM DanhGia d
    WHERE
        d.NgayDanhGia     BETWEEN @TuNgay AND @DenNgay
        AND d.NgayDanhGia IS NOT NULL
    GROUP BY
        YEAR(d.NgayDanhGia),
        MONTH(d.NgayDanhGia),
        FORMAT(d.NgayDanhGia, 'yyyy-MM')
    ORDER BY Nam, Thang;
END;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 5: INDEX TỐI ƯU CHO POWERBI
-- FIX: Cú pháp SQL Server đúng (không dùng IF NOT EXISTS cho index)
-- ══════════════════════════════════════════════════════════════

-- DanhGia indexes
IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_DanhGia_NguonDuLieu'
    AND object_id = OBJECT_ID('DanhGia')
)
    CREATE INDEX idx_DanhGia_NguonDuLieu
        ON DanhGia (NguonDuLieu)
        INCLUDE (SoDiem, NgonNgu, NhanCamXuc, NgayDanhGia);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_DanhGia_NgayDanhGia'
    AND object_id = OBJECT_ID('DanhGia')
)
    CREATE INDEX idx_DanhGia_NgayDanhGia
        ON DanhGia (NgayDanhGia)
        INCLUDE (MaCoSo, SoDiem, NhanCamXuc, NgonNgu);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_DanhGia_NhanCamXuc'
    AND object_id = OBJECT_ID('DanhGia')
)
    CREATE INDEX idx_DanhGia_NhanCamXuc
        ON DanhGia (NhanCamXuc)
        INCLUDE (MaCoSo, SoDiem, NgonNgu, NguonDuLieu);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
        WHERE name = 'idx_CoSo_MaKhuVuc'
    AND object_id = OBJECT_ID('CoSoLuuTru')
)
    CREATE INDEX idx_CoSo_MaKhuVuc
        ON CoSoLuuTru (MaKhuVuc)
        INCLUDE (TenCoSo, LoaiCoSo, SoSao, DiemTrungBinh);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_CoSo_DiemTrungBinh'
    AND object_id = OBJECT_ID('CoSoLuuTru')
)
    CREATE INDEX idx_CoSo_DiemTrungBinh
        ON CoSoLuuTru (DiemTrungBinh DESC)
        INCLUDE (TenCoSo, LoaiCoSo, SoSao, TongSoReview);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_CoSo_LoaiCoSo'
    AND object_id = OBJECT_ID('CoSoLuuTru')
)
    CREATE INDEX idx_CoSo_LoaiCoSo
        ON CoSoLuuTru (LoaiCoSo)
        INCLUDE (MaKhuVuc, DiemTrungBinh, SoSao, TongSoReview);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_LichSuGia_MaLoai'
    AND object_id = OBJECT_ID('LichSuGia')
)
    CREATE INDEX idx_LichSuGia_MaLoai
        ON LichSuGia (MaLoai)
        INCLUDE (GiaHienTai, GiaGoc, DonViTien, ConPhong, NgayCheck);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_LichSuGia_NgayCheck'
    AND object_id = OBJECT_ID('LichSuGia')
)
    CREATE INDEX idx_LichSuGia_NgayCheck
        ON LichSuGia (NgayCheck DESC)
        INCLUDE (MaLoai, GiaHienTai, DonViTien, ConPhong);
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'idx_LoaiPhong_MaCoSo'
    AND object_id = OBJECT_ID('LoaiPhong_Ve')
)
    CREATE INDEX idx_LoaiPhong_MaCoSo
        ON LoaiPhong_Ve (MaCoSo)
        INCLUDE (TenLoai, GiaCoSo, SucChua);
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 6: KIỂM TRA TOÀN BỘ SCHEMA
-- ══════════════════════════════════════════════════════════════

-- Kiểm tra bảng
SELECT
    t.name                                           AS TenBang,
    p.rows                                           AS SoDong,
    CAST(
        SUM(a.total_pages) * 8.0 / 1024
    AS DECIMAL(10,2))                                AS DungLuong_MB
FROM sys.tables t
INNER JOIN sys.indexes     i ON t.object_id = i.object_id
INNER JOIN sys.partitions  p ON i.object_id = p.object_id
                             AND i.index_id = p.index_id
INNER JOIN sys.allocation_units a
                               ON p.partition_id = a.container_id
WHERE
    t.name IN (
        'KhuVuc', 'CoSoLuuTru',
        'LoaiPhong_Ve', 'LichSuGia', 'DanhGia'
    )
GROUP BY t.name, p.rows
ORDER BY t.name;
GO

-- Kiểm tra cột từng bảng
SELECT
    t.name                                           AS TenBang,
    c.name                                           AS TenCot,
    tp.name                                          AS KieuDuLieu,
    c.max_length                                     AS DoDai,
    c.is_nullable                                    AS ChoPhepNull,
    c.is_identity                                    AS LaIdentity,
    ISNULL(dc.definition, '')                        AS GiaTriMacDinh
FROM sys.tables     t
INNER JOIN sys.columns      c  ON t.object_id  = c.object_id
INNER JOIN sys.types        tp ON c.user_type_id = tp.user_type_id
LEFT  JOIN sys.default_constraints dc
                               ON c.default_object_id = dc.object_id
WHERE t.name IN (
    'KhuVuc', 'CoSoLuuTru',
    'LoaiPhong_Ve', 'LichSuGia', 'DanhGia'
)
ORDER BY t.name, c.column_id;
GO

-- Kiểm tra index
SELECT
    t.name                                           AS TenBang,
    i.name                                           AS TenIndex,
    i.type_desc                                      AS LoaiIndex,
    i.is_unique                                      AS LaUnique,
    STRING_AGG(c.name, ', ')
        WITHIN GROUP (ORDER BY ic.key_ordinal)       AS DanhSachCot
FROM sys.tables         t
INNER JOIN sys.indexes          i  ON t.object_id  = i.object_id
INNER JOIN sys.index_columns    ic ON i.object_id  = ic.object_id
                                   AND i.index_id  = ic.index_id
INNER JOIN sys.columns          c  ON ic.object_id = c.object_id
                                   AND ic.column_id = c.column_id
WHERE
    t.name IN (
        'KhuVuc', 'CoSoLuuTru',
        'LoaiPhong_Ve', 'LichSuGia', 'DanhGia'
    )
    AND i.type > 0
    AND ic.is_included_column = 0
GROUP BY t.name, i.name, i.type_desc, i.is_unique
ORDER BY t.name, i.name;
GO

-- Kiểm tra views
SELECT
    v.name                                           AS TenView,
    m.definition                                     AS NoiDung
FROM sys.views          v
INNER JOIN sys.sql_modules m ON v.object_id = m.object_id
WHERE v.name IN (
    'vw_TongHop_Tinh',
    'vw_TopKhachSan',
    'vw_TongQuan_NguonDuLieu',
    'vw_DanhGia_KhuVuc',
    'vw_XuHuong_TheoThang',
    'vw_Sentiment_TheoThang',
    'vw_Top_CoSoLuuTru',
    'vw_CamXuc_TongHop',
    'vw_LoaiKhach_KhuVuc',
    'vw_GiaPhong_KhuVuc',
    'vw_Dashboard_TongHop'
)
ORDER BY v.name;
GO

-- Kiểm tra stored procedures
SELECT
    p.name                                           AS TenSP,
    m.definition                                     AS NoiDung,
    p.create_date                                    AS NgayTao,
    p.modify_date                                    AS NgaySua
FROM sys.procedures     p
INNER JOIN sys.sql_modules m ON p.object_id = m.object_id
WHERE p.name IN (
    'sp_CapNhat_DiemTrungBinh',
    'sp_ThongKe_Nhanh',
    'sp_BaoCao_TongHop',
    'sp_TimKiem_CoSo',
    'sp_ThongKe_KhoangThoiGian'
)
ORDER BY p.name;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 7: CHẠY KIỂM TRA NHANH
-- ══════════════════════════════════════════════════════════════

-- Thống kê nhanh toàn hệ thống
EXEC sp_ThongKe_Nhanh;
GO

-- Kiểm tra seed data KhuVuc
SELECT
    Tier,
    VungMien,
    COUNT(*)                                         AS SoTinh
FROM KhuVuc
GROUP BY Tier, VungMien
ORDER BY Tier, VungMien;
GO

-- Tổng số tỉnh thành
SELECT
    COUNT(*)                                         AS TongSoTinh,
    SUM(CASE WHEN Tier = 'tier_1' THEN 1 ELSE 0 END) AS Tier1,
    SUM(CASE WHEN Tier = 'tier_2' THEN 1 ELSE 0 END) AS Tier2,
    SUM(CASE WHEN Tier = 'tier_3' THEN 1 ELSE 0 END) AS Tier3,
    SUM(CASE WHEN VungMien = N'Miền Bắc'   THEN 1 ELSE 0 END) AS MienBac,
    SUM(CASE WHEN VungMien = N'Miền Trung' THEN 1 ELSE 0 END) AS MienTrung,
    SUM(CASE WHEN VungMien = N'Miền Nam'   THEN 1 ELSE 0 END) AS MienNam
FROM KhuVuc;
GO

-- ══════════════════════════════════════════════════════════════
-- TỔNG KẾT CÁC THAY ĐỔI
-- ══════════════════════════════════════════════════════════════
/*
╔══════════════════════════════════════════════════════════════╗
║           BẢNG TÓM TẮT CÁC SỬA ĐỔI (FIXED v2.0)           ║
╠══════════╦═══════════════════════╦══════════════════════════╣
║  Bảng    ║  Thay đổi             ║  Lý do                   ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║ KhuVuc   ║ + QuocGia NVARCHAR    ║ Views tham chiếu k.QuocGia║
╠══════════╬═══════════════════════╬══════════════════════════╣
║LoaiPhong ║ + GiaCoSo FLOAT       ║ Dashboard tham chiếu     ║
║   _Ve    ║ + SucChua INT         ║ lp.GiaCoSo, lp.SucChua   ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║LichSuGia ║ + DonViTien NVARCHAR  ║ View GiaPhong dùng       ║
║          ║                       ║ lsg.DonViTien            ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║  Views   ║ Sửa LoaiPhong         ║ Tên bảng sai             ║
║          ║ → LoaiPhong_Ve        ║                          ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║  Views   ║ Sửa lsg.MaLichSu      ║ Tên cột sai              ║
║          ║ → lg.MaGia            ║                          ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║  Views   ║ Sửa lsg.Gia           ║ Tên cột sai              ║
║          ║ → lg.GiaHienTai       ║                          ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║  Index   ║ Sửa IF NOT EXISTS     ║ Cú pháp SQL Server       ║
║          ║ → sys.indexes check   ║ không hỗ trợ trực tiếp   ║
╠══════════╬═══════════════════════╬══════════════════════════╣
║   SPs    ║ Bỏ ORDER BY trong     ║ Không hợp lệ trong       ║
║          ║ subquery              ║ SQL Server                ║
╚══════════╩═══════════════════════╩══════════════════════════╝
*/
-- ══════════════════════════════════════════════════════════════
-- PHẦN 8: TRIGGERS
-- ══════════════════════════════════════════════════════════════

-- ── Trigger 1: Tự động cập nhật UpdatedAt cho KhuVuc ─────────
CREATE OR ALTER TRIGGER trg_KhuVuc_UpdatedAt
ON KhuVuc
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE KhuVuc
    SET UpdatedAt = GETDATE()
    FROM KhuVuc kv
    INNER JOIN inserted i ON kv.MaKhuVuc = i.MaKhuVuc;
END;
GO

-- ── Trigger 2: Tự động cập nhật UpdatedAt cho CoSoLuuTru ─────
CREATE OR ALTER TRIGGER trg_CoSo_UpdatedAt
ON CoSoLuuTru
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE CoSoLuuTru
    SET UpdatedAt = GETDATE()
    FROM CoSoLuuTru cs
    INNER JOIN inserted i ON cs.MaCoSo = i.MaCoSo;
END;
GO

-- ── Trigger 3: Tự động cập nhật DiemTrungBinh sau INSERT ─────
CREATE OR ALTER TRIGGER trg_DanhGia_CapNhat_DiemTB
ON DanhGia
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;

    -- Lấy danh sách MaCoSo bị ảnh hưởng
    DECLARE @AffectedCoSo TABLE (MaCoSo INT);

    INSERT INTO @AffectedCoSo (MaCoSo)
    SELECT DISTINCT MaCoSo FROM inserted
    UNION
    SELECT DISTINCT MaCoSo FROM deleted;

    -- Cập nhật DiemTrungBinh và TongSoReview
    UPDATE cs
    SET
        cs.DiemTrungBinh = ISNULL(sub.DiemTB, 0),
        cs.TongSoReview  = ISNULL(sub.TongReview, 0),
        cs.UpdatedAt     = GETDATE()
    FROM CoSoLuuTru cs
    INNER JOIN @AffectedCoSo aff ON cs.MaCoSo = aff.MaCoSo
    LEFT JOIN (
        SELECT
            MaCoSo,
            ROUND(AVG(CAST(SoDiem AS FLOAT)), 2)     AS DiemTB,
            COUNT(*)                                  AS TongReview
        FROM DanhGia
        WHERE
            SoDiem             >  0
            AND NoiDungBinhLuan IS NOT NULL
        GROUP BY MaCoSo
    ) sub ON sub.MaCoSo = cs.MaCoSo;
END;
GO

-- ── Trigger 4: Kiểm tra ReviewHash trước khi INSERT ──────────
CREATE OR ALTER TRIGGER trg_DanhGia_KiemTra_Hash
ON DanhGia
INSTEAD OF INSERT
AS
BEGIN
    SET NOCOUNT ON;

    -- Chỉ insert những dòng chưa tồn tại ReviewHash
    INSERT INTO DanhGia (
        MaCoSo,         TenKhachHang,   QuocTich,
        NgonNgu,        LoaiKhach,      SoDiem,
        NoiDungBinhLuan,TieuDe,         NgayDanhGia,
        LoaiPhongDaO,   NhanCamXuc,     ReviewHash,
        NguonDuLieu,    CreatedAt
    )
    SELECT
        i.MaCoSo,       i.TenKhachHang, i.QuocTich,
        i.NgonNgu,      i.LoaiKhach,    i.SoDiem,
        i.NoiDungBinhLuan, i.TieuDe,   i.NgayDanhGia,
        i.LoaiPhongDaO, i.NhanCamXuc,  i.ReviewHash,
        i.NguonDuLieu,  GETDATE()
    FROM inserted i
    WHERE NOT EXISTS (
        SELECT 1 FROM DanhGia dg
        WHERE dg.ReviewHash = i.ReviewHash
        AND   i.ReviewHash  IS NOT NULL
    );

    -- Log số dòng bị bỏ qua do trùng
    DECLARE @Inserted INT = @@ROWCOUNT;
    DECLARE @Total    INT = (SELECT COUNT(*) FROM inserted);
    DECLARE @Skipped  INT = @Total - @Inserted;

    IF @Skipped > 0
        PRINT CONCAT(
            N'⚠️ Bỏ qua ', @Skipped,
            N' đánh giá trùng ReviewHash'
        );
END;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 9: STORED PROCEDURES BỔ SUNG
-- ══════════════════════════════════════════════════════════════

-- ── SP 6: Xóa dữ liệu trùng (Dedup) ─────────────────────────
CREATE OR ALTER PROCEDURE sp_XoaDuLieuTrung
    @DryRun BIT = 1   -- 1: chỉ xem, 0: xóa thật
AS
BEGIN
    SET NOCOUNT ON;

    -- Tìm các bản ghi trùng ReviewHash
    SELECT
        ReviewHash,
        COUNT(*)                                     AS SoBanGhi,
        MIN(MaDanhGia)                               AS GiuLai,
        MAX(MaDanhGia)                               AS XoaDi
    INTO #TrungLap
    FROM DanhGia
    WHERE ReviewHash IS NOT NULL
    GROUP BY ReviewHash
    HAVING COUNT(*) > 1;

    DECLARE @SoTrung INT = (SELECT COUNT(*) FROM #TrungLap);

    PRINT CONCAT(N'🔍 Tìm thấy ', @SoTrung, N' nhóm trùng lặp');

    -- Hiển thị chi tiết
    SELECT
        tl.ReviewHash,
        tl.SoBanGhi,
        tl.GiuLai,
        tl.XoaDi,
        dg.MaCoSo,
        dg.NgayDanhGia,
        dg.NguonDuLieu
    FROM #TrungLap tl
    INNER JOIN DanhGia dg ON dg.MaDanhGia = tl.XoaDi;

    -- Nếu không phải DryRun thì xóa
    IF @DryRun = 0
    BEGIN
        DELETE dg
        FROM DanhGia dg
        INNER JOIN #TrungLap tl
            ON  dg.ReviewHash  = tl.ReviewHash
            AND dg.MaDanhGia  != tl.GiuLai;

        PRINT CONCAT(
            N'✅ Đã xóa ', @@ROWCOUNT,
            N' bản ghi trùng lặp'
        );
    END
    ELSE
        PRINT N'ℹ️ DryRun=1: Không xóa thật. Đặt @DryRun=0 để xóa.';

    DROP TABLE #TrungLap;
END;
GO

-- ── SP 7: Kiểm tra toàn vẹn dữ liệu ─────────────────────────
CREATE OR ALTER PROCEDURE sp_KiemTra_ToanVen
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Loi INT = 0;

    -- 1. CoSo không có KhuVuc hợp lệ
    DECLARE @CoSoKhongKhuVuc INT = (
        SELECT COUNT(*) FROM CoSoLuuTru cs
        WHERE NOT EXISTS (
            SELECT 1 FROM KhuVuc kv
            WHERE kv.MaKhuVuc = cs.MaKhuVuc
        )
    );

    -- 2. DanhGia không có CoSo hợp lệ
    DECLARE @DanhGiaKhongCoSo INT = (
        SELECT COUNT(*) FROM DanhGia dg
        WHERE NOT EXISTS (
            SELECT 1 FROM CoSoLuuTru cs
            WHERE cs.MaCoSo = dg.MaCoSo
        )
    );

    -- 3. DanhGia có SoDiem ngoài khoảng
    DECLARE @DiemSai INT = (
        SELECT COUNT(*) FROM DanhGia
        WHERE SoDiem NOT BETWEEN 0 AND 10
        AND   SoDiem IS NOT NULL
    );

    -- 4. CoSo có SoSao ngoài khoảng
    DECLARE @SoSaoSai INT = (
        SELECT COUNT(*) FROM CoSoLuuTru
        WHERE SoSao NOT BETWEEN 0 AND 5
        AND   SoSao IS NOT NULL
    );

    -- 5. ReviewHash trùng lặp
    DECLARE @HashTrung INT = (
        SELECT COUNT(*) FROM (
            SELECT ReviewHash
            FROM DanhGia
            WHERE ReviewHash IS NOT NULL
            GROUP BY ReviewHash
            HAVING COUNT(*) > 1
        ) sub
    );

    -- 6. DiemTrungBinh không khớp thực tế
    DECLARE @DiemKhongKhop INT = (
        SELECT COUNT(*)
        FROM CoSoLuuTru cs
        INNER JOIN (
            SELECT
                MaCoSo,
                ROUND(AVG(CAST(SoDiem AS FLOAT)), 2) AS DiemThucTe
            FROM DanhGia
            WHERE SoDiem > 0
            GROUP BY MaCoSo
        ) sub ON sub.MaCoSo = cs.MaCoSo
        WHERE ABS(ISNULL(cs.DiemTrungBinh, 0)
              - sub.DiemThucTe) > 0.01
    );

    -- Báo cáo kết quả
    SELECT
        N'CoSo không có KhuVuc'      AS KiemTra,
        @CoSoKhongKhuVuc             AS SoLoi,
        CASE WHEN @CoSoKhongKhuVuc = 0
             THEN N'✅ OK'
             ELSE N'❌ Lỗi' END      AS TrangThai
    UNION ALL SELECT
        N'DanhGia không có CoSo',
        @DanhGiaKhongCoSo,
        CASE WHEN @DanhGiaKhongCoSo = 0
             THEN N'✅ OK'
             ELSE N'❌ Lỗi' END
    UNION ALL SELECT
        N'SoDiem ngoài khoảng 0-10',
        @DiemSai,
        CASE WHEN @DiemSai = 0
             THEN N'✅ OK'
             ELSE N'❌ Lỗi' END
    UNION ALL SELECT
        N'SoSao ngoài khoảng 0-5',
        @SoSaoSai,
        CASE WHEN @SoSaoSai = 0
             THEN N'✅ OK'
             ELSE N'❌ Lỗi' END
    UNION ALL SELECT
        N'ReviewHash trùng lặp',
        @HashTrung,
        CASE WHEN @HashTrung = 0
             THEN N'✅ OK'
             ELSE N'⚠️ Cảnh báo' END
    UNION ALL SELECT
        N'DiemTrungBinh không khớp',
        @DiemKhongKhop,
        CASE WHEN @DiemKhongKhop = 0
             THEN N'✅ OK'
             ELSE N'⚠️ Cảnh báo' END;

    -- Tổng lỗi
    SET @Loi = @CoSoKhongKhuVuc
             + @DanhGiaKhongCoSo
             + @DiemSai
             + @SoSaoSai;

    IF @Loi = 0
        PRINT N'✅ Toàn vẹn dữ liệu: PASS';
    ELSE
        PRINT CONCAT(N'❌ Toàn vẹn dữ liệu: FAIL | Tổng lỗi: ', @Loi);
END;
GO

-- ── SP 8: Phân tích giá theo khu vực ─────────────────────────
CREATE OR ALTER PROCEDURE sp_PhanTich_Gia
    @TinhThanh  NVARCHAR(100) = NULL,
    @LoaiCoSo   NVARCHAR(50)  = NULL,
    @TuNgay     DATE          = NULL,
    @DenNgay    DATE          = NULL
AS
BEGIN
    SET NOCOUNT ON;

    SET @TuNgay  = ISNULL(@TuNgay,
                   DATEADD(MONTH, -3, CAST(GETDATE() AS DATE)));
    SET @DenNgay = ISNULL(@DenNgay, CAST(GETDATE() AS DATE));

    SELECT
        k.TinhThanh,
        k.VungMien,
        k.Tier,
        c.LoaiCoSo,
        lp.TenLoai                                   AS TenLoaiPhong,
        COUNT(lg.MaGia)                              AS SoLuongGia,
        ROUND(AVG(lg.GiaHienTai), 0)                 AS GiaTrungBinh,
        ROUND(MIN(lg.GiaHienTai), 0)                 AS GiaThapNhat,
        ROUND(MAX(lg.GiaHienTai), 0)                 AS GiaCaoNhat,
        ROUND(
            STDEV(lg.GiaHienTai), 0
        )                                            AS DoLechChuan,
        ROUND(AVG(lg.PhanTramGiam), 1)               AS PhanTramGiamTB,
        SUM(CASE WHEN lg.ConPhong = 1
                 THEN 1 ELSE 0 END)                  AS SoPhongConTrong,
        lg.DonViTien
        FROM LichSuGia     lg
    INNER JOIN LoaiPhong_Ve lp ON lg.MaLoai   = lp.MaLoai
    INNER JOIN CoSoLuuTru   c  ON lp.MaCoSo   = c.MaCoSo
    INNER JOIN KhuVuc       k  ON c.MaKhuVuc  = k.MaKhuVuc
    WHERE
        lg.GiaHienTai > 0
        AND lg.NgayCheck BETWEEN @TuNgay AND @DenNgay
        AND (@TinhThanh IS NULL OR k.TinhThanh = @TinhThanh)
        AND (@LoaiCoSo  IS NULL OR c.LoaiCoSo  = @LoaiCoSo)
    GROUP BY
        k.TinhThanh,
        k.VungMien,
        k.Tier,
        c.LoaiCoSo,
        lp.TenLoai,
        lg.DonViTien
    ORDER BY GiaTrungBinh DESC;
END;
GO

-- ── SP 9: Xuất dữ liệu cho PowerBI ───────────────────────────
CREATE OR ALTER PROCEDURE sp_XuatDuLieu_PowerBI
    @TuNgay      DATE         = NULL,
    @DenNgay     DATE         = NULL,
    @VungMien    NVARCHAR(50) = NULL,
    @NguonDuLieu NVARCHAR(100)= NULL
AS
BEGIN
    SET NOCOUNT ON;

    SET @TuNgay  = ISNULL(@TuNgay,
                   DATEADD(YEAR, -1, CAST(GETDATE() AS DATE)));
    SET @DenNgay = ISNULL(@DenNgay, CAST(GETDATE() AS DATE));

    -- Dataset 1: Đánh giá chi tiết
    SELECT
        d.MaDanhGia,
        d.MaCoSo,
        c.TenCoSo,
        c.LoaiCoSo,
        c.SoSao,
        k.TinhThanh,
        k.VungMien,
        k.QuocGia,
        k.Tier,
        d.TenKhachHang,
        d.QuocTich,
        d.NgonNgu,
        d.LoaiKhach,
        d.SoDiem,
        d.NhanCamXuc,
        d.NgayDanhGia,
        d.LoaiPhongDaO,
        d.NguonDuLieu,
        YEAR(d.NgayDanhGia)                          AS Nam,
        MONTH(d.NgayDanhGia)                         AS Thang,
        DATEPART(QUARTER, d.NgayDanhGia)             AS Quy,
        FORMAT(d.NgayDanhGia, 'yyyy-MM')             AS NamThang,
        CASE
            WHEN d.SoDiem >= 8.0 THEN N'Xuất sắc'
            WHEN d.SoDiem >= 6.0 THEN N'Tốt'
            WHEN d.SoDiem >= 4.0 THEN N'Trung bình'
            ELSE N'Kém'
        END                                          AS XepLoaiDiem,
        CASE
            WHEN d.NgonNgu = 'vi' THEN N'Khách Việt Nam'
            ELSE N'Khách Quốc tế'
        END                                          AS PhanLoaiKhach
    FROM DanhGia d
    INNER JOIN CoSoLuuTru c ON d.MaCoSo   = c.MaCoSo
    INNER JOIN KhuVuc     k ON c.MaKhuVuc = k.MaKhuVuc
    WHERE
        d.NoiDungBinhLuan IS NOT NULL
        AND d.NgayDanhGia BETWEEN @TuNgay AND @DenNgay
        AND (@VungMien    IS NULL OR k.VungMien    = @VungMien)
        AND (@NguonDuLieu IS NULL OR d.NguonDuLieu = @NguonDuLieu);

    -- Dataset 2: Tổng hợp theo tỉnh
    SELECT
        k.TinhThanh,
        k.VungMien,
        k.QuocGia,
        k.Tier,
        COUNT(DISTINCT c.MaCoSo)                     AS TongCoSo,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NgonNgu = 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachViet,
        SUM(CASE WHEN d.NgonNgu != 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachQuocTe,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
                 THEN 1 ELSE 0 END)                  AS TrungLap,
        CAST(
            SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                     THEN 1.0 ELSE 0 END)
            / NULLIF(COUNT(d.MaDanhGia), 0) * 100
        AS DECIMAL(5,2))                             AS TiLeTichCuc,
        ROUND(AVG(lg.GiaHienTai), 0)                 AS GiaTB_VND
    FROM KhuVuc k
    LEFT JOIN CoSoLuuTru   c  ON k.MaKhuVuc = c.MaKhuVuc
    LEFT JOIN DanhGia      d  ON c.MaCoSo   = d.MaCoSo
                              AND d.NgayDanhGia
                                  BETWEEN @TuNgay AND @DenNgay
    LEFT JOIN LoaiPhong_Ve lp ON lp.MaCoSo  = c.MaCoSo
    LEFT JOIN LichSuGia    lg ON lg.MaLoai  = lp.MaLoai
                              AND lg.NgayCheck
                                  BETWEEN @TuNgay AND @DenNgay
    WHERE
        (@VungMien IS NULL OR k.VungMien = @VungMien)
    GROUP BY
        k.TinhThanh,
        k.VungMien,
        k.QuocGia,
        k.Tier;

    -- Dataset 3: Xu hướng theo tháng
    SELECT
        YEAR(d.NgayDanhGia)                          AS Nam,
        MONTH(d.NgayDanhGia)                         AS Thang,
        FORMAT(d.NgayDanhGia, 'yyyy-MM')             AS NamThang,
        d.NguonDuLieu,
        k.VungMien,
        COUNT(d.MaDanhGia)                           AS TongDanhGia,
        ROUND(AVG(CAST(d.SoDiem AS FLOAT)), 2)       AS DiemTB,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'
                 THEN 1 ELSE 0 END)                  AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'
                 THEN 1 ELSE 0 END)                  AS TieuCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'
                 THEN 1 ELSE 0 END)                  AS TrungLap,
        SUM(CASE WHEN d.NgonNgu = 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachViet,
        SUM(CASE WHEN d.NgonNgu != 'vi'
                 THEN 1 ELSE 0 END)                  AS KhachQuocTe
    FROM DanhGia d
    INNER JOIN CoSoLuuTru c ON d.MaCoSo   = c.MaCoSo
    INNER JOIN KhuVuc     k ON c.MaKhuVuc = k.MaKhuVuc
    WHERE
        d.NgayDanhGia IS NOT NULL
        AND d.NgayDanhGia BETWEEN @TuNgay AND @DenNgay
        AND d.NoiDungBinhLuan IS NOT NULL
        AND (@VungMien    IS NULL OR k.VungMien    = @VungMien)
        AND (@NguonDuLieu IS NULL OR d.NguonDuLieu = @NguonDuLieu)
    GROUP BY
        YEAR(d.NgayDanhGia),
        MONTH(d.NgayDanhGia),
        FORMAT(d.NgayDanhGia, 'yyyy-MM'),
        d.NguonDuLieu,
        k.VungMien
    ORDER BY Nam, Thang;
END;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 10: VIEW SO SÁNH GIÁ THEO THỜI GIAN
-- ══════════════════════════════════════════════════════════════

CREATE OR ALTER VIEW vw_SoSanhGia_TheoThang AS
SELECT
    k.TinhThanh,
    k.VungMien,
    k.Tier,
    c.LoaiCoSo,
    lp.TenLoai                                       AS TenLoaiPhong,
    YEAR(lg.NgayCheck)                               AS Nam,
    MONTH(lg.NgayCheck)                              AS Thang,
    FORMAT(lg.NgayCheck, 'yyyy-MM')                  AS NamThang,
    COUNT(lg.MaGia)                                  AS SoLuongGia,
    ROUND(AVG(lg.GiaHienTai), 0)                     AS GiaTrungBinh,
    ROUND(MIN(lg.GiaHienTai), 0)                     AS GiaThapNhat,
    ROUND(MAX(lg.GiaHienTai), 0)                     AS GiaCaoNhat,
    ROUND(AVG(lg.PhanTramGiam), 1)                   AS PhanTramGiamTB,
    SUM(CASE WHEN lg.ConPhong = 1
             THEN 1 ELSE 0 END)                      AS SoPhongConTrong,
    lg.DonViTien
FROM LichSuGia     lg
INNER JOIN LoaiPhong_Ve lp ON lg.MaLoai  = lp.MaLoai
INNER JOIN CoSoLuuTru   c  ON lp.MaCoSo  = c.MaCoSo
INNER JOIN KhuVuc       k  ON c.MaKhuVuc = k.MaKhuVuc
WHERE lg.GiaHienTai > 0
GROUP BY
    k.TinhThanh,
    k.VungMien,
    k.Tier,
    c.LoaiCoSo,
    lp.TenLoai,
    YEAR(lg.NgayCheck),
    MONTH(lg.NgayCheck),
    FORMAT(lg.NgayCheck, 'yyyy-MM'),
    lg.DonViTien;
GO

-- ══════════════════════════════════════════════════════════════
-- PHẦN 11: KIỂM TRA CUỐI CÙNG
-- ══════════════════════════════════════════════════════════════

-- Chạy kiểm tra toàn vẹn
EXEC sp_KiemTra_ToanVen;
GO

-- Chạy thống kê nhanh
EXEC sp_ThongKe_Nhanh;
GO

-- Kiểm tra tất cả objects đã tạo
SELECT
    o.type_desc                                      AS LoaiObject,
    o.name                                           AS TenObject,
    o.create_date                                    AS NgayTao,
    o.modify_date                                    AS NgaySua
FROM sys.objects o
WHERE
    o.type IN ('U','V','P','TR')
    AND o.name IN (
        -- Tables
        'KhuVuc', 'CoSoLuuTru', 'LoaiPhong_Ve',
        'LichSuGia', 'DanhGia',
        -- Views
        'vw_TongHop_Tinh',       'vw_TopKhachSan',
        'vw_TongQuan_NguonDuLieu','vw_DanhGia_KhuVuc',
        'vw_XuHuong_TheoThang',  'vw_Sentiment_TheoThang',
        'vw_Top_CoSoLuuTru',     'vw_CamXuc_TongHop',
        'vw_LoaiKhach_KhuVuc',   'vw_GiaPhong_KhuVuc',
        'vw_Dashboard_TongHop',  'vw_SoSanhGia_TheoThang',
        -- Stored Procedures
        'sp_CapNhat_DiemTrungBinh','sp_ThongKe_Nhanh',
        'sp_BaoCao_TongHop',      'sp_TimKiem_CoSo',
        'sp_ThongKe_KhoangThoiGian','sp_XoaDuLieuTrung',
        'sp_KiemTra_ToanVen',     'sp_PhanTich_Gia',
        'sp_XuatDuLieu_PowerBI',
        -- Triggers
        'trg_KhuVuc_UpdatedAt',
        'trg_CoSo_UpdatedAt',
        'trg_DanhGia_CapNhat_DiemTB',
        'trg_DanhGia_KiemTra_Hash'
    )
ORDER BY o.type_desc, o.name;
GO
SELECT * FROM CoSoLuuTru
SELECT * FROM DanhGia
SELECT * FROM KhuVuc
SELECT * FROM LichSuGia
SELECT * FROM LoaiPhong_Ve