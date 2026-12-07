# Chạy hai luồng nhận diện

Từ thư mục gốc project, chạy:

```powershell
.\scripts\Dual-Pipelines.cmd
```

Mở http://127.0.0.1:5173/User/index.html và đăng nhập bằng tài khoản đang dùng. Chọn **Luồng cũ** hoặc **Luồng mới** ở ô **Chọn luồng nhận diện**, ngay phía trên nút phân tích ảnh. Muốn so sánh, gửi cùng một ảnh qua từng lựa chọn. Mỗi lần phân tích là một lượt quét riêng. Kết quả và lịch sử ghi rõ luồng đã sử dụng. Thử lại một lượt quét mới sẽ giữ nguyên luồng của lượt đó.

- **Luồng cũ — YOLO11n + ResNet50 cũ:** YOLO định vị vật thể bằng `best_new.pt`. ResNet50 từ `best_resnet50_yolo.pth` phân loại bốn vật liệu thủy tinh, kim loại, giấy và nhựa. Luồng này không có mô hình đã học đầy đủ thuộc tính nắp và nhãn.
- **Luồng mới — YOLO11s + ResNet50 mới:** YOLO định vị toàn vật thể, thân, nắp và nhãn bằng `yolo11s-regions.pt`. Các vùng cắt được đưa vào một ResNet50 dùng chung backbone. Mô hình gốc có đầu loại vật thể và đầu vật liệu chung. Bản ngày 05/12/2026 `resnet50-parts-20261205-cap` thêm đầu nắp kim loại/nhựa. File `ModelAI/trashsmart/models/region-classifier-active.json` chọn checkpoint và kiểm tra SHA256. Các trọng số gốc vẫn được giữ nguyên.

Luồng mới còn giới hạn dữ liệu vật liệu của bộ phận. Đã thử huấn luyện vật liệu nhãn bằng khai báo bao bì Open Food Facts, nhưng kết quả kiểm tra chưa đạt nên chưa đưa đầu nhãn vào sử dụng. Đầu nắp mới đúng 14/16 mẫu kiểm tra nhỏ của nguồn, chưa thể coi là độ chính xác trên mọi ảnh thực tế. Thân chai dùng dự đoán vật liệu toàn chai khi đối tượng đã được nhận dạng là chai và vật liệu đã đạt ngưỡng. Giao diện ghi rõ nguồn này, không coi đó là kết quả đã kiểm chứng trên vùng cắt thân. Nếu chưa đủ căn cứ từ toàn chai thì thân vẫn chưa xác định. Không tìm thấy nắp hoặc nhãn cũng không tự kết luận chúng không tồn tại. Xem [thử nghiệm và nguồn dữ liệu](REGION_CASCADE.md).

## Điểm tin cậy và xác nhận vật liệu

YOLO cung cấp điểm định vị khung. ResNet50 mới cung cấp hai điểm riêng cho loại vật thể và vật liệu. Các điểm này thuộc từng dự đoán, không phải độ chính xác đo trên tập kiểm thử. Giao diện không dùng trung bình các điểm làm độ chính xác tổng thể. Lý do chưa xác định được tách thành điểm vật liệu chưa đạt ngưỡng và vùng chưa có dữ liệu vật liệu để sử dụng đầu ra. Điểm cao trên vùng chưa được hỗ trợ vẫn không đủ để kết luận vật liệu.

Mỗi lượt quét mới lưu kích thước ảnh, tọa độ, phiên bản mô hình và hồ sơ xác nhận cho vật thể cùng các bộ phận tìm thấy. Có thể xác nhận từng vùng hoặc sửa thông tin chai. Khi sửa thông tin chai, cần chọn riêng đồng ý đóng góp ảnh, nhãn và xác nhận các khung vùng đúng nếu muốn gửi nhãn vào dữ liệu học. Không đồng ý thì chỉ cập nhật thông tin của lượt quét.

Nhãn đóng góp chờ quản trị viên duyệt trước khi được xuất để huấn luyện. Dự đoán AI ban đầu và xác nhận người dùng được giữ riêng. Một lần xác nhận bổ sung một nhãn dữ liệu, không cập nhật trực tiếp trọng số đang phục vụ. Cần tổng hợp nhãn đã duyệt, kiểm tra trùng ảnh và chia tập độc lập, huấn luyện ứng viên rồi đánh giá trước khi triển khai phiên bản mới. Lượt quét cũ chưa lưu kích thước ảnh có thể sửa thuộc tính, nhưng cần quét lại ảnh để tạo đầy đủ hồ sơ đóng góp dữ liệu học.

## Quản lý tiến trình

```powershell
# Xem tiến trình và khả năng nạp mô hình
.\scripts\Dual-Pipelines.cmd -Action Status

# Tắt đúng các tiến trình do script này khởi động
.\scripts\Dual-Pipelines.cmd -Action Stop
```

Hai AI chạy ở `127.0.0.1:8000` và `127.0.0.1:8001`, backend ở cổng `8080`, frontend ở cổng `5173`. Cả hai dùng chung backend và cơ sở dữ liệu hiện tại. Backend lưu `pipelineKey` cho từng lượt quét và không tự chuyển sang luồng kia khi có lỗi. Lượt quét lịch sử chưa lưu phiên bản mô hình không được gán chắc chắn là YOLO11n. Khi thử lại lượt cũ không có khóa luồng và không phải chế độ bộ phận, hệ thống dùng luồng cũ và lưu lựa chọn này.

Script chạy các dịch vụ nền với cửa sổ ẩn, có thể gọi lại để dùng tiếp các tiến trình còn chạy. Script chỉ đổi chính sách chạy PowerShell cho tiến trình được gọi, không đổi chính sách của Windows. Cần MySQL đang chạy và cấu hình cục bộ hiện có. Khi mã backend thay đổi, script sẽ build lại JAR trước khi khởi động. Nếu backend đang chạy, tắt bằng lệnh trên rồi khởi động lại.

Đường dẫn Python, Java và Node mặc định phù hợp với máy hiện tại. Có thể truyền `-Python`, `-Java`, `-Node` với đường dẫn khác khi chuyển máy. Nhật ký và PID lưu trong `ModelAI/outputs/dual-pipelines/`. Kiểm tra ảnh thực tế gần nhất được lưu ở `live-verification.json`. Hai trọng số mới đã được kiểm tra kiến trúc và SHA256 trước khi sao chép vào thư mục mô hình, bản ghi ở `installed-models.json`. Các trọng số cũ được giữ nguyên.

Để kiểm tra hai AI bằng cùng một ảnh, dùng Python đã cài các thư viện ML:

```powershell
python ModelAI/scripts/check_dual_pipelines.py --image "duong-dan-anh.jpg"
```

Lệnh này gọi API thật và cơ chế lưu ảnh Cloudinary đang cấu hình của ứng dụng. Bỏ `--image` để chỉ kiểm tra trạng thái. Thời gian của một ảnh thử không phải kết quả đánh giá tốc độ hoặc độ chính xác trên toàn bộ tập dữ liệu. Xem [REGION_CASCADE.md](REGION_CASCADE.md) để biết thiết kế và giới hạn dữ liệu.
