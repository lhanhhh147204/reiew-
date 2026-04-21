-- ============================================================
-- MODULE_4_EXPORT_POWERBI/sql_views.sql
-- SQL Views cho PowerBI Dashboard — Travel Crawler v5.0
-- ============================================================

-- ── View 1: Tổng quan đánh giá theo nguồn ──────────────────
CREATE OR ALTER VIEW vw_TongQuan_NguonDuLieu AS
SELECT
    d.NguonDuLieu,
    COUNT(d.MaDanhGia)                          AS TongDanhGia,
    COUNT(DISTINCT d.MaCoSo)                    AS TongCoSo,
    AVG(CAST(d.SoDiem AS FLOAT))                AS DiemTrungBinh,
    SUM(CASE WHEN d.NgonNgu = 'vi'  THEN 1 ELSE 0 END) AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi' THEN 1 ELSE 0 END) AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'   THEN 1 ELSE 0 END) AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'   THEN 1 ELSE 0 END) AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'  THEN 1 ELSE 0 END) AS TrungLap,
    MIN(d.NgayDanhGia)                          AS NgaySomNhat,
    MAX(d.NgayDanhGia)                          AS NgayMuonNhat
FROM DanhGia d
WHERE d.NoiDungBinhLuan IS NOT NULL
GROUP BY d.NguonDuLieu;
GO

-- ── View 2: Đánh giá theo khu vực ───────────────────────────
CREATE OR ALTER VIEW vw_DanhGia_KhuVuc AS
SELECT
    k.MaKhuVuc,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,
    COUNT(d.MaDanhGia)                          AS TongDanhGia,
    COUNT(DISTINCT c.MaCoSo)                    AS TongCoSo,
    AVG(CAST(d.SoDiem AS FLOAT))                AS DiemTrungBinh,
    SUM(CASE WHEN d.NgonNgu = 'vi'  THEN 1 ELSE 0 END) AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi' THEN 1 ELSE 0 END) AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'   THEN 1 ELSE 0 END) AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'   THEN 1 ELSE 0 END) AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'  THEN 1 ELSE 0 END) AS TrungLap,
    AVG(CAST(c.SoSao AS FLOAT))                 AS SoSaoTrungBinh
FROM KhuVuc k
LEFT JOIN CoSoLuuTru c  ON k.MaKhuVuc  = c.MaKhuVuc
LEFT JOIN DanhGia d     ON c.MaCoSo    = d.MaCoSo
GROUP BY
    k.MaKhuVuc,
    k.TinhThanh,
    k.VungMien,
    k.QuocGia;
GO

-- ── View 3: Xu hướng đánh giá theo tháng ───────────────────
CREATE OR ALTER VIEW vw_XuHuong_TheoThang AS
SELECT
    YEAR(d.NgayDanhGia)                         AS Nam,
    MONTH(d.NgayDanhGia)                        AS Thang,
    FORMAT(d.NgayDanhGia, 'yyyy-MM')            AS NamThang,
    d.NguonDuLieu,
    COUNT(d.MaDanhGia)                          AS TongDanhGia,
    AVG(CAST(d.SoDiem AS FLOAT))                AS DiemTrungBinh,
    SUM(CASE WHEN d.NgonNgu = 'vi'  THEN 1 ELSE 0 END) AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi' THEN 1 ELSE 0 END) AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'   THEN 1 ELSE 0 END) AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'   THEN 1 ELSE 0 END) AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'  THEN 1 ELSE 0 END) AS TrungLap
FROM DanhGia d
WHERE
    d.NgayDanhGia IS NOT NULL
    AND d.NoiDungBinhLuan IS NOT NULL
GROUP BY
    YEAR(d.NgayDanhGia),
    MONTH(d.NgayDanhGia),
    FORMAT(d.NgayDanhGia, 'yyyy-MM'),
    d.NguonDuLieu;
GO

-- ── View 4: Top cơ sở lưu trú ───────────────────────────────
CREATE OR ALTER VIEW vw_Top_CoSoLuuTru AS
SELECT
    c.MaCoSo,
    c.TenCoSo,
    c.LoaiCoSo,
    c.DiaChiChiTiet,
    c.SoSao,
    c.DiemTrungBinh,
    c.UrlGoc,
    c.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    COUNT(d.MaDanhGia)                          AS TongDanhGia,
    SUM(CASE WHEN d.NgonNgu = 'vi'  THEN 1 ELSE 0 END) AS SoLuongVN,
    SUM(CASE WHEN d.NgonNgu != 'vi' THEN 1 ELSE 0 END) AS SoLuongQT,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'   THEN 1 ELSE 0 END) AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'   THEN 1 ELSE 0 END) AS TieuCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Trung lập'  THEN 1 ELSE 0 END) AS TrungLap,
    CAST(
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực' THEN 1.0 ELSE 0 END)
        / NULLIF(COUNT(d.MaDanhGia), 0) * 100
    AS DECIMAL(5,2))                            AS TiLeTichCuc
FROM CoSoLuuTru c
LEFT JOIN KhuVuc k  ON c.MaKhuVuc = k.MaKhuVuc
LEFT JOIN DanhGia d ON c.MaCoSo   = d.MaCoSo
GROUP BY
    c.MaCoSo,
    c.TenCoSo,
    c.LoaiCoSo,
    c.DiaChiChiTiet,
    c.SoSao,
    c.DiemTrungBinh,
    c.UrlGoc,
    c.NguonDuLieu,
    k.TinhThanh,
    k.VungMien;
GO

-- ── View 5: Phân tích cảm xúc tổng hợp ─────────────────────
CREATE OR ALTER VIEW vw_CamXuc_TongHop AS
SELECT
    d.NhanCamXuc,
    d.NgonNgu,
    d.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    c.LoaiCoSo,
    COUNT(d.MaDanhGia)                          AS SoLuong,
    AVG(CAST(d.SoDiem AS FLOAT))                AS DiemTrungBinh,
    MIN(d.NgayDanhGia)                          AS NgaySomNhat,
    MAX(d.NgayDanhGia)                          AS NgayMuonNhat
FROM DanhGia d
LEFT JOIN CoSoLuuTru c  ON d.MaCoSo    = c.MaCoSo
LEFT JOIN KhuVuc k      ON c.MaKhuVuc  = k.MaKhuVuc
WHERE d.NhanCamXuc IS NOT NULL
GROUP BY
    d.NhanCamXuc,
    d.NgonNgu,
    d.NguonDuLieu,
    k.TinhThanh,
    k.VungMien,
    c.LoaiCoSo;
GO

-- ── View 6: Loại khách theo khu vực ─────────────────────────
CREATE OR ALTER VIEW vw_LoaiKhach_KhuVuc AS
SELECT
    k.TinhThanh,
    k.VungMien,
    d.LoaiKhach,
    d.NgonNgu,
    COUNT(d.MaDanhGia)                          AS SoLuong,
    AVG(CAST(d.SoDiem AS FLOAT))                AS DiemTrungBinh,
    SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'   THEN 1 ELSE 0 END) AS TichCuc,
    SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'   THEN 1 ELSE 0 END) AS TieuCuc
FROM DanhGia d
LEFT JOIN CoSoLuuTru c  ON d.MaCoSo    = c.MaCoSo
LEFT JOIN KhuVuc k      ON c.MaKhuVuc  = k.MaKhuVuc
WHERE d.LoaiKhach IS NOT NULL
    AND d.LoaiKhach != ''
GROUP BY
    k.TinhThanh,
    k.VungMien,
    d.LoaiKhach,
    d.NgonNgu;
GO

-- ── View 7: Giá phòng theo khu vực ──────────────────────────
CREATE OR ALTER VIEW vw_GiaPhong_KhuVuc AS
SELECT
    k.TinhThanh,
    k.VungMien,
    c.LoaiCoSo,
    lp.TenLoai,
    COUNT(lsg.MaLichSu)                         AS SoLuongGia,
    AVG(CAST(lsg.Gia AS FLOAT))                 AS GiaTrungBinh,
    MIN(lsg.Gia)                                AS GiaThapNhat,
    MAX(lsg.Gia)                                AS GiaCaoNhat,
    lsg.DonViTien
FROM LichSuGia lsg
LEFT JOIN LoaiPhong lp      ON lsg.MaLoaiPhong  = lp.MaLoai
LEFT JOIN CoSoLuuTru c      ON lp.MaCoSo        = c.MaCoSo
LEFT JOIN KhuVuc k          ON c.MaKhuVuc       = k.MaKhuVuc
WHERE lsg.Gia > 0
GROUP BY
    k.TinhThanh,
    k.VungMien,
    c.LoaiCoSo,
    lp.TenLoai,
    lsg.DonViTien;
GO

-- ── View 8: Dashboard tổng hợp ──────────────────────────────
CREATE OR ALTER VIEW vw_Dashboard_TongHop AS
SELECT
    -- Thông tin cơ sở
    c.MaCoSo,
    c.TenCoSo,
    c.LoaiCoSo,
    c.SoSao,
    c.DiemTrungBinh,
    c.NguonDuLieu                               AS NguonCoSo,

    -- Thông tin khu vực
    k.TinhThanh,
    k.VungMien,
    k.QuocGia,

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
    d.NguonDuLieu                               AS NguonDanhGia,

    -- Thông tin loại phòng
    lp.TenLoai                                  AS TenLoaiPhong,
    lp.GiaCoSo,
    lp.SucChua,

    -- Computed columns
    YEAR(d.NgayDanhGia)                         AS Nam,
    MONTH(d.NgayDanhGia)                        AS Thang,
    DATEPART(QUARTER, d.NgayDanhGia)            AS Quy,
    CASE
        WHEN d.SoDiem >= 8.0 THEN N'Xuất sắc'
        WHEN d.SoDiem >= 6.0 THEN N'Tốt'
        WHEN d.SoDiem >= 4.0 THEN N'Trung bình'
        ELSE N'Kém'
    END                                         AS XepLoaiDiem,
    CASE
        WHEN d.NgonNgu = 'vi' THEN N'Khách Việt Nam'
        ELSE N'Khách Quốc tế'
    END                                         AS PhanLoaiKhach

FROM CoSoLuuTru c
LEFT JOIN KhuVuc k      ON c.MaKhuVuc  = k.MaKhuVuc
LEFT JOIN DanhGia d     ON c.MaCoSo    = d.MaCoSo
LEFT JOIN LoaiPhong lp  ON d.LoaiPhongDaO = lp.TenLoai
                        AND lp.MaCoSo = c.MaCoSo
WHERE d.NoiDungBinhLuan IS NOT NULL;
GO

-- ── Stored Procedure: Cập nhật điểm trung bình (tiếp) ───────
CREATE OR ALTER PROCEDURE sp_CapNhat_DiemTrungBinh
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE c
    SET c.DiemTrungBinh = sub.DiemTB
    FROM CoSoLuuTru c
    INNER JOIN (
        SELECT
            MaCoSo,
            AVG(CAST(SoDiem AS FLOAT)) AS DiemTB
        FROM DanhGia
        WHERE SoDiem > 0
            AND NoiDungBinhLuan IS NOT NULL
        GROUP BY MaCoSo
    ) sub ON c.MaCoSo = sub.MaCoSo;

    PRINT CONCAT(
        'sp_CapNhat_DiemTrungBinh hoàn thành | ',
        'Rows updated: ',
        @@ROWCOUNT
    );
END;
GO

-- ── Stored Procedure: Báo cáo tổng hợp ─────────────────────
CREATE OR ALTER PROCEDURE sp_BaoCao_TongHop
AS
BEGIN
    SET NOCOUNT ON;

    -- Tổng quan
    SELECT
        'Tổng quan'                             AS BaoCao,
        COUNT(DISTINCT c.MaCoSo)                AS TongCoSo,
        COUNT(d.MaDanhGia)                      AS TongDanhGia,
        SUM(CASE WHEN d.NgonNgu = 'vi'  THEN 1 ELSE 0 END) AS DanhGiaVN,
        SUM(CASE WHEN d.NgonNgu != 'vi' THEN 1 ELSE 0 END) AS DanhGiaQT,
        SUM(CASE WHEN d.NhanCamXuc IS NOT NULL  THEN 1 ELSE 0 END) AS DaPhanTich,
        AVG(CAST(d.SoDiem AS FLOAT))            AS DiemTB
    FROM CoSoLuuTru c
    LEFT JOIN DanhGia d ON c.MaCoSo = d.MaCoSo;

    -- Theo nguồn
    SELECT
        d.NguonDuLieu,
        COUNT(d.MaDanhGia)                      AS TongDanhGia,
        AVG(CAST(d.SoDiem AS FLOAT))            AS DiemTB,
        SUM(CASE WHEN d.NhanCamXuc = N'Tích cực'  THEN 1 ELSE 0 END) AS TichCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Tiêu cực'  THEN 1 ELSE 0 END) AS TieuCuc,
        SUM(CASE WHEN d.NhanCamXuc = N'Trung lập' THEN 1 ELSE 0 END) AS TrungLap
    FROM DanhGia d
    WHERE d.NoiDungBinhLuan IS NOT NULL
    GROUP BY d.NguonDuLieu
    ORDER BY TongDanhGia DESC;

    -- Theo vùng miền
    SELECT
        k.VungMien,
        COUNT(d.MaDanhGia)                      AS TongDanhGia,
        COUNT(DISTINCT c.MaCoSo)                AS TongCoSo,
        AVG(CAST(d.SoDiem AS FLOAT))            AS DiemTB
    FROM KhuVuc k
    LEFT JOIN CoSoLuuTru c  ON k.MaKhuVuc = c.MaKhuVuc
    LEFT JOIN DanhGia d     ON c.MaCoSo   = d.MaCoSo
    GROUP BY k.VungMien
    ORDER BY TongDanhGia DESC;
END;
GO

-- ── Index tối ưu cho PowerBI queries ────────────────────────
CREATE INDEX IF NOT EXISTS idx_DanhGia_NguonDuLieu
    ON DanhGia (NguonDuLieu)
    INCLUDE (SoDiem, NgonNgu, NhanCamXuc, NgayDanhGia);

CREATE INDEX IF NOT EXISTS idx_DanhGia_NgayDanhGia
    ON DanhGia (NgayDanhGia)
    INCLUDE (MaCoSo, SoDiem, NhanCamXuc, NgonNgu);

CREATE INDEX IF NOT EXISTS idx_DanhGia_NhanCamXuc
    ON DanhGia (NhanCamXuc)
    INCLUDE (MaCoSo, SoDiem, NgonNgu, NguonDuLieu);

CREATE INDEX IF NOT EXISTS idx_CoSo_MaKhuVuc
    ON CoSoLuuTru (MaKhuVuc)
    INCLUDE (TenCoSo, LoaiCoSo, SoSao, DiemTrungBinh);
GO