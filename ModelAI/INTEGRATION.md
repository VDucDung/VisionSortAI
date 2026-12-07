# TrashSmart — Tích hợp FE / BE / AI

Lu?ng m?i t? 03/12/2026 d?ng m?t YOLO11s ??nh v? to?n v?t th? v? c?c b? ph?n, sau ?? m?t ResNet50 ph?n lo?i t?ng v?ng c?t. Xem [ki?n tr?c, d? li?u v? tr?ng th?i hu?n luy?n](../docs/REGION_CASCADE.md). C?c m? t? lu?ng thu?c t?nh ho?c b? ph?n c? b?n d??i ???c gi? l?m t?i li?u l?ch s?.

Luồng mới theo báo cáo được mô tả tại [REPORT_ALIGNMENT.md](../docs/REPORT_ALIGNMENT.md). API quét trả thêm `attributes`, `detectorConfidence`, `objectStatus`, `attributeModelVersion`. Một ResNet50 có năm đầu ra thay cho việc gọi nhận diện bộ phận riêng. `/details` không còn được mount trong ứng dụng chính. Các endpoint quét và trường cũ được giữ để đọc dữ liệu lịch sử.

API chính thức: `trashsmart.pipeline.main:app`. Các entry point `api:app`, `apiv2:app` và `app:app` cùng export một FastAPI để giữ tương thích với các lệnh chạy cũ.

Mã HTTP, schema, runtime model, suy luận, lưu ảnh và CLI được tách trong `trashsmart/pipeline/`; `main.py` giữ vai trò ghép ứng dụng và tương thích entry point. Xem [cấu trúc mã nguồn](../docs/PROJECT_STRUCTURE.md). Mã huấn luyện và nghiên cứu nằm trong các package riêng, không phụ thuộc router HTTP.

```powershell
cd .\ModelAI
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Nếu `python` chưa nằm trong PATH, dùng đường dẫn interpreter đã cài, ví dụ máy này:

```powershell
& "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe" -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Môi trường phát triển hiện tại đã có các thư viện. Khi dựng môi trường mới, xem các requirements/lock tương ứng nền tảng và phiên bản Python; không cài lock Linux Python 3.10 vào Python 3.14 Windows. Cấu hình `.env` bằng thông tin Cloudinary hợp lệ và checkpoint phù hợp; không commit thông tin bí mật.

- `GET /live`: tiến trình đang chạy, không nạp model.
- `GET /metadata`: phiên bản hợp đồng, thứ tự nhãn, giới hạn ảnh và các ngưỡng triển khai; không nạp model.
- `GET /health`: kiểm tra nạp được cả YOLO và ResNet; 503 nếu checkpoint/môi trường lỗi.
- `POST /predict-image-url`: JSON `request_id` (số dương), `image_url` (URL HTTP/S public). BE bỏ qua `conf`/`iou` để sử dụng cấu hình triển khai AI.

Kết quả dùng camelCase: `apiVersion: "1"`, `requestId`, `annotatedUrl`, `count`, `confidenceAvg`, `requiresConfirmation`, `detections`. Mỗi detection gồm `label`, `labelDisplay`, `confidence`, `needsConfirm`, `x1/y1/x2/y2`, `cropUrl` khi có.

Nhãn vật liệu: `glass`, `metal`, `paper`, `plastic`. `unknown` là trạng thái chưa đủ căn cứ, không phải lớp vật liệu thứ năm. Confidence thuộc [0,1]. BE lưu nguyên dự đoán AI và lưu xác nhận người dùng riêng, không dùng LLM hoặc vote để đổi dự đoán. Gợi ý truy từ thuộc tính qua đồ thị tri thức và điều kiện thu gom. Thuộc tính chưa rõ không được dùng để kết luận hướng xử lý cụ thể.

YOLO11s là kiến trúc triển khai mới. Mặc định nạp `trashsmart/models/yolo11s-waste.pt`, chỉ sau khi có trọng số huấn luyện thật. `YOLO_WASTE_MODEL_PATH` chọn tệp khác, `YOLO_MODEL_SCALE=s` kiểm tra scale thật bên trong checkpoint. Không đổi tên trọng số Nano thành Small. Bộ phát hiện giữ bốn nhóm rác và không suy diễn mọi vùng nhựa/thủy tinh là chai. ResNet50 nhận crop của từng chai và trả năm thuộc tính có quan hệ điều kiện. Checkpoint mới cần metadata `BottleResNet50`, scope `bottle-attributes` và đúng thứ tự lớp từng đầu ra. Trọng số vật liệu cũ chỉ khởi tạo phần đã học, không được coi là đã huấn luyện các thuộc tính nắp và nhãn. Trọng số gốc được giữ nguyên.

BE và AI có thể dùng cùng tài khoản Cloudinary. Ảnh gốc do BE upload phải có URL public để AI tải; cấu hình chặn URL nội bộ của AI được giữ nguyên. Nên chỉ mở dịch vụ AI trên mạng nội bộ/loopback sau BE.

```powershell
python -m unittest discover -s tests
```

Hướng dẫn vận hành toàn hệ thống và những điểm lệch đã sửa: `../../../BE/INTEGRATION.md` (từ thư mục dự án này).
