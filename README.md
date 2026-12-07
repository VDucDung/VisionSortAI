# VisionSortAI

Hệ thống TrashSmart gồm giao diện web, backend nghiệp vụ và dịch vụ AI nhận diện rác.

Ứng dụng hỗ trợ chọn **YOLO11n + ResNet50 cũ** hoặc **YOLO11s định vị vật thể/thân/nắp/nhãn → ResNet50 mới phân loại từng vùng cắt → gợi ý có điều kiện**. Cặp mô hình bộ phận đã hoàn thành huấn luyện ngày 04/12/2026 và được cài đặt để chạy đối chiếu theo yêu cầu. Chạy `.\scripts\Dual-Pipelines.cmd` và mở http://127.0.0.1:5173/User/index.html. Xem [hướng dẫn chạy hai luồng](docs/DUAL_PIPELINES.md) và [kiến trúc, dữ liệu và giới hạn](docs/REGION_CASCADE.md). Vật liệu bộ phận chưa đủ dữ liệu vẫn được hiển thị là chưa xác định.

[Cấu trúc mã nguồn và quy tắc phát triển](docs/PROJECT_STRUCTURE.md) mô tả các mô-đun FE, tầng ánh xạ BE, dịch vụ suy luận ModelAI và cách kiểm thử.

- [FE](FE/README.md): giao diện HTML/CSS/JavaScript; chạy bằng `node serve.mjs` từ thư mục `FE`, mặc định cổng 5173.
- [BE](BE/README.md): Spring Boot / Java 21, cấu hình MySQL và thông tin kết nối trong tệp local của máy.
- [ModelAI](ModelAI/INTEGRATION.md): FastAPI; entry point chính `trashsmart.pipeline.main:app`. Các tệp `api.py`, `apiv2.py`, `app.py` giữ vai trò tương thích cho những lệnh chạy cũ.
- [Thực nghiệm Original và Improved](ModelAI/trashsmart/yolo_training/ORIGINAL_IMPROVED.md): bốn cấu hình YOLO11n trên HAUI, TACO và UAVVaste, cùng các lệnh chạy nhận diện độc lập.

Dữ liệu, nhật ký, checkpoint và kết quả thực nghiệm nằm trong `ModelAI/outputs/` và `ModelAI/runs/`. Các thư mục này chứa hồ sơ nghiên cứu, không phải toàn bộ đều là tệp tạm. Việc dọn cache cần giữ các snapshot dữ liệu, cấu hình, trọng số và báo cáo đánh giá tương ứng.

Tệp môi trường và `application-local.properties` là cấu hình riêng của máy. Dùng tệp `.example` khi thiết lập môi trường mới.

Các đợt dọn dẹp lưu danh sách thay đổi trong `ModelAI/outputs/project-cleanup-*/`. Những tệp nguồn cũ được loại khỏi luồng chính có bản khôi phục tại `.cleanup-archive/`; các cache tải xuống có thể tạo lại được liệt kê riêng trong biên bản.

Tệp làm việc khi soạn báo cáo nằm trong `.work/`, bản Word đã xuất nằm trong `output/de-an/`. Các thư mục này được giữ cục bộ và không đưa vào Git. Ảnh render trung gian đã cất tại `.cleanup-archive/20261201-render-qa/`, kèm manifest và script khôi phục. Giữ các bản render kiểm tra cuối cùng ở vị trí cũ để tiếp tục đối chiếu báo cáo.
