# TrashSmart — Backend

Lu?ng m?i t? 03/12/2026 d?ng m?t YOLO11s ??nh v? to?n v?t th? v? c?c b? ph?n, sau ?? m?t ResNet50 ph?n lo?i t?ng v?ng c?t. Xem [ki?n tr?c, d? li?u v? tr?ng th?i hu?n luy?n](../docs/REGION_CASCADE.md). C?c m? t? lu?ng thu?c t?nh ho?c b? ph?n c? b?n d??i ???c gi? l?m t?i li?u l?ch s?.

Backend Spring Boot 3.5.9 / Java 21 cho nhận diện và phân loại vật liệu, lịch sử quét và quản trị người dùng.

Luồng mới theo [báo cáo HAUITRASH](../docs/REPORT_ALIGNMENT.md) lưu năm thuộc tính, điểm phát hiện và phiên bản mô hình cho từng chai. Xác nhận người dùng được lưu riêng với căn cứ và thời điểm. Gợi ý truy xuất các quan hệ trong đồ thị tri thức nguyên mẫu. Endpoint `/scans/{id}/detailed` đã ngừng sử dụng, trả 410 sau kiểm tra quyền. Chi tiết nằm ngay trong `GET /scans/{id}`.

Chạy từ thư mục `BE`:

```powershell
cd .\hauiTrash
.\mvnw.cmd clean spring-boot:run
```

Cần MySQL và database `HauiTrash`, cấu hình `hauiTrash/application-local.properties`. File cấu hình hiện có đã được giữ lại; khi thiết lập máy mới, xem `hauiTrash/application-local.example.properties`. AI chạy tại cổng 8000; backend mặc định 8080; FE tại 5173.

[Hướng dẫn toàn hệ thống, cấp admin, API và kết quả kiểm thử](INTEGRATION.md).

Luồng quét dùng `ScanService` để điều phối nghiệp vụ, `ScanPredictionMapper` để kiểm tra/ánh xạ đầu ra AI và `ScanResponseMapper` để dựng DTO. Xem [cấu trúc mã nguồn](../docs/PROJECT_STRUCTURE.md).

```powershell
cd .\hauiTrash
.\mvnw.cmd clean test
```

Kiểm thử khởi động/tích hợp dùng H2 tạm, không dùng MySQL thật. Không commit `application-local.properties` hoặc thông tin bí mật.
