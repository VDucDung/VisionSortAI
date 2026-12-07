# Cấu trúc mã nguồn VisionSortAI

Lu?ng m?i t? 03/12/2026 l? m?t YOLO11s ??nh v? v?t th? v? th?n/n?p/nh?n, c?t c?c v?ng r?i g?i m?t ResNet50 ph?n lo?i lo?i v?t th? v? v?t li?u. Ngu?n d? li?u v? quy tr?nh ? [REGION_CASCADE.md](REGION_CASCADE.md). `trashsmart/regions` gi? d? li?u, hu?n luy?n, m? h?nh v? gh?p k?t qu?. Lu?ng v?t li?u tr??c v?n c? th? ch?n b?ng c?u h?nh quay l?i v? ???c gi? cho d? li?u l?ch s?.

README của từng phần là nơi xem lệnh khởi động. Các entry point và đường dẫn tương thích được giữ để đọc dữ liệu lịch sử. Khi chưa nhập trọng số YOLO11s đã kiểm chứng, kiểm tra trạng thái model theo hướng dẫn triển khai trước khi chạy suy luận.

## Frontend

```text
FE/
  User/, Admin/              Các trang HTML và đường dẫn công khai
  assets/
    app.js                   Entry point gọi mountApplication(window)
    src/
      application.js         Ghép các mô-đun và điều phối trang
      core/runtime.js        Cấu hình, phiên đăng nhập, HTTP client
      ui/ui.js               Layout, biểu tượng, định dạng, thông báo
      features/
        auth.js              Đăng nhập, đăng ký và hộp thoại đăng nhập
        scan.js              Chọn/chụp ảnh và gửi lượt quét
        results.js           Vật liệu rác, thuộc tính chai, xác nhận và gợi ý
        history.js           Bộ lọc và lịch sử quét
        learning.js          Phản hồi vật liệu và duyệt nhãn HITL
        statistics.js        Dashboard và thống kê quản trị
        users.js             Quản lý người dùng
        profile.js           Hồ sơ quản trị
  tests/                     Kiểm thử DOM với chính các ES module
```

Mỗi lần `mountApplication(window)` tạo một context riêng. `runtime` sở hữu `session` và `account`; các feature sử dụng giá trị hiện tại qua context, tránh giữ bản sao phiên cũ sau đăng nhập/đổi hồ sơ. Các factory không truy cập DOM hoặc gọi API tại thời điểm import. Các phụ thuộc giữa feature được thể hiện bằng `context.results`, `context.learning`, v.v.; chỉ các hàm được mô-đun khác dùng mới xuất ra context.

Giữ `assets/app.js` mỏng. Khi bổ sung trang, thêm feature tương ứng rồi nối tại `application.js`. FE gọi BE qua `runtime.api`, không gọi trực tiếp AI hoặc tự thay đổi dự đoán. Không cần bundler hoặc thư viện chạy mới.

## Backend

```text
controller/                  Giao thức HTTP và kiểm tra đầu vào
security/                    Xác thực và phân quyền
service/                     Điều phối nghiệp vụ, giao dịch và trạng thái
mapper/
  ScanPredictionMapper.java  Kiểm tra hợp đồng AI, ánh xạ prediction vào entity
  ScanResponseMapper.java    Entity -> DTO kết quả và hướng dẫn vật liệu
client/                      Kết nối dịch vụ bên ngoài
repository/, entity/         Truy cập và biểu diễn dữ liệu
dto/                         Hợp đồng đầu vào/đầu ra
```

Luồng quét: controller → `ScanService` → `YoloClient`; sau khi AI trả kết quả, `ScanPredictionMapper` kiểm tra confidence/bộ phận/bounding box và ghi vào entity trong giao dịch do service quản lý. `ScanResponseMapper` dựng DTO cho FE. Hai mapper không gọi repository hoặc dịch vụ mạng.

`ScanService` giữ kiểm tra chủ sở hữu, chống xử lý trùng, giao dịch và ghi trạng thái lỗi/thử lại. Không đưa cuộc gọi mạng vào giao dịch cơ sở dữ liệu đang khóa lượt quét. `toDetail` và `status` trên service được giữ để các service hiện có tiếp tục dùng được.

Các luồng nghiệp vụ khác và các API trước đây giữ nguyên package hiện có; khi sửa chúng, tiếp tục áp dụng ranh giới controller/service/mapper/client thay vì thêm phép biến đổi DTO vào controller.

## ModelAI

```text
trashsmart/
  pipeline/
    main.py                  Entry point ASGI/CLI và hàm Python tương thích
    application.py           Ghép FastAPI và admission middleware
    routes.py                HTTP adapters và xử lý lỗi của endpoint
    schemas.py               Pydantic request schemas
    runtime.py               Tải lười model và khóa suy luận
    inference.py             YOLO11s -> một ResNet50 -> kết quả theo vật thể
    storage.py               Upload Cloudinary
    cli.py                   Chạy pipeline trên ảnh local
    input_limits.py          Tải/đọc ảnh và giới hạn đầu vào
    config.py, models.py      Cấu hình và loader trọng số
    utils.py                 Tiền xử lý và vẽ kết quả
  attributes/                ResNet50 năm đầu ra, dữ liệu và đánh giá thuộc tính
  components/                Công cụ dữ liệu, HITL và nhánh bộ phận thử nghiệm cũ
  training/                  Huấn luyện và đánh giá classifier vật liệu
  yolo_training/             Huấn luyện YOLO11s và các thực nghiệm detector lịch sử
  shared/                    Thành phần được các pipeline sử dụng chung
```

`create_app` nhận các callable `get_models`, `process_image`, `download_image_to_cv2`. Router không sở hữu model. Các endpoint dự đoán vẫn là hàm đồng bộ để FastAPI chạy công việc chặn trong thread pool; health dùng limiter riêng, liveness/metadata không phải chạy suy luận. `ModelRuntime` giữ model theo tiến trình và đảm bảo tải một lần khi có yêu cầu đồng thời.

Entry point `api:app`, `apiv2:app`, `app:app`, `trashsmart.pipeline.main:app`, cùng `python -m trashsmart.pipeline.main` được giữ. API chính không mount `/details` và không nạp thêm ResNet18. Nhánh `components` vẫn được giữ cho công cụ gán nhãn, dữ liệu và kiểm thử lịch sử, không coi là luồng suy luận chính.

Worker CPU hiện tại là `ModelAI/scripts/run_yolo11s_cpu.py`. Tiến độ, log, cấu hình và checkpoint của lần chạy nằm dưới `ModelAI/outputs/yolo11s-20261130/`. Tệp khởi tạo `ModelAI/yolo11s.pt` và các trọng số trong `trashsmart/models` vẫn giữ đúng đường dẫn để worker và các lệnh tiếp tục huấn luyện sử dụng.

Trong lúc thực nghiệm đang chạy, không chỉnh mã `yolo_training`, `training`, `shared`, cấu hình/chia tập dữ liệu hoặc checkpoint của lượt chạy đó. Các tiến trình con sẽ đọc mã nguồn từ đĩa khi bắt đầu lượt kế tiếp.

## Tệp cục bộ và lưu trữ

`.work/` giữ các script soạn báo cáo, dữ liệu kiểm tra và bản render cuối cùng. `output/de-an/` giữ các bản Word đã xuất. `.cleanup-archive/` giữ tệp cất đi cùng dữ liệu khôi phục. Ba thư mục này được bỏ qua trong Git. Không dùng việc dọn project để xóa `ModelAI/outputs`, `ModelAI/runs`, dữ liệu, checkpoint hoặc môi trường `.tools` đang được sử dụng.

Đợt dọn 01/12/2026 chỉ chuyển các thư mục chứa ảnh trang PNG trung gian vào `.cleanup-archive/20261201-render-qa/`. Hai bản render cuối cùng ở `.work/remove-bookmarks/render` và `.work/revision-wastewise/checked-render` được giữ. Manifest, hash kiểm chứng và kết quả bảo toàn training ở `ModelAI/outputs/project-cleanup-20261201/`.

## Kiểm chứng

Từ `FE`:

```powershell
npm.cmd test
npm.cmd run test:annotator
```

Từ `BE/hauiTrash`, dùng JDK 21:

```powershell
.\mvnw.cmd test
```

Từ `ModelAI`, với interpreter có các dependency AI và `python-docx` cho kiểm tra tài liệu:

```powershell
python -m unittest discover -s tests
```

Máy hiện tại có interpreter AI Python 3.14 và interpreter tài liệu Python 3.12 riêng. Đợt refactor ngày 19/11/2026 chạy bộ test AI và test tính toàn vẹn DOCX riêng trên hai interpreter; chi tiết và log ở `ModelAI/outputs/project-refactor-20261119/`. Không cài thêm dependency hoặc thay môi trường của training để phục vụ refactor.
