# ModelAI

D?ch v? AI d?ng m?t YOLO11s ??nh v? `object/body/cap/label`, c?t t?ng v?ng v? m?t ResNet50 d?ng chung backbone ?? ph?n lo?i lo?i v?t th? v? v?t li?u. Lu?ng m?i, ngu?n d? li?u, gi?i h?n nh?n v? l?nh hu?n luy?n n?m trong [h??ng d?n cascade](../docs/REGION_CASCADE.md).

M?c ??nh API d?ng `PIPELINE_MODE=regions` v? ch? c?c tr?ng s? m?i ??ng nhi?m v?. L??t YOLO11s b?n v?t li?u tr??c ?? ho?n th?nh nh?ng kh?ng c? nh?n ??nh v? c?c b? ph?n. ResNet50 c? ch? ph?n lo?i v?t li?u. C?c k?t qu? c? kh?ng ph?i ?? ch?nh x?c c?a lu?ng m?i. V?t li?u nh?n d?n ch?a c? ground truth ph? h?p trong c?c ngu?n hi?n ???c ch?n.

## Tài liệu cần đọc

- [INTEGRATION.md](INTEGRATION.md): khởi động FastAPI và hợp đồng với backend.
- [YOLO11S_MIGRATION.md](YOLO11S_MIGRATION.md): dữ liệu, huấn luyện, tiếp tục từ checkpoint và nhập trọng số.
- [trashsmart/README.md](trashsmart/README.md): các lệnh chi tiết, kiểm thử và những quy trình nghiên cứu lịch sử.
- [COMPONENTS.md](COMPONENTS.md): nhánh nhận diện bộ phận thử nghiệm cũ. Không dùng làm mô tả API chính hiện tại.
- [GROUPED_DATA.md](GROUPED_DATA.md), [DATA_REVIEW_NEXT.md](DATA_REVIEW_NEXT.md) và [PARTIAL_MATERIAL_EXPORT.md](PARTIAL_MATERIAL_EXPORT.md): tổ chức nhóm ảnh và kiểm chứng nhãn thuộc tính.

## Mã đang dùng

`trashsmart/pipeline` giữ API, loader và suy luận. `trashsmart/attributes` giữ ResNet50 năm đầu ra. `trashsmart/yolo_training/yolo11s_workflow.py` giữ quy trình huấn luyện YOLO11s. `scripts/run_yolo11s_cpu.py` là worker CPU có thể tiếp tục từ `last.pt`.

`api.py`, `apiv2.py`, `app.py` và `train_rac.py` là các entry point tương thích. Giữ chúng khi dọn thư mục. `trashsmart/components` còn được công cụ dữ liệu, gán nhãn và kiểm thử lịch sử sử dụng. API chính không mount model bộ phận riêng.

## Dữ liệu và kết quả

`outputs/` và `runs/` chứa dữ liệu thực nghiệm, log, cấu hình, checkpoint và kết quả đánh giá. `trashsmart/models/` chứa trọng số triển khai hoặc lịch sử. Các tệp `yolo11n.pt`, `yolo11s.pt`, `yolov8n.pt` tại thư mục này là khởi tạo cho những lượt chạy tương ứng. Không di chuyển chúng trong khi huấn luyện.

`.tools/` là môi trường và công cụ cục bộ. Các tệp `.env` là cấu hình riêng của máy. Dùng tệp `.example` khi thiết lập môi trường mới và giữ nội dung bí mật ngoài Git.
