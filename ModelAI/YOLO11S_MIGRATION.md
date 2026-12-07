# Chuyển sang YOLO11s

T?i li?u n?y ghi l?i l??t chuy?n sang YOLO11s b?n v?t li?u ?? ho?n th?nh. Y?u c?u m?i ng?y 03/12/2026 chuy?n sang ??nh v? v?t th? v? b? ph?n r?i ph?n lo?i t?ng crop b?ng ResNet50. Xem [ki?n tr?c v? d? li?u m?i](../docs/REGION_CASCADE.md).

Theo yêu cầu ngày 30/11/2026, project chọn YOLO11s để nhận diện rác chung, tiếp tục dùng một ResNet50 cho các vùng vật thể. Chỉ áp dụng thông tin nắp và nhãn khi vùng được xác nhận là chai. Không dùng ResNet18 trong API.

## Trạng thái triển khai

Cập nhật 01/12/2026: Colab báo hết hạn mức GPU. Kiểm tra runtime CPU được cấp lại chỉ thấy `.config` và `sample_data`, không có tệp dữ liệu hoặc checkpoint từ phiên cũ. Đã chuyển sang huấn luyện thật trên CPU của máy, đầy đủ dữ liệu, ảnh 640, batch 4, 4 luồng, tối đa 100 epoch và patience 20. Tiến độ nằm ở `outputs/yolo11s-20261130/cpu-experiment/progress.json`, nhật ký ở `cpu-training.stdout.log` và `cpu-training.stderr.log`. `cpu-job.json` lưu PID. Chưa cập nhật báo cáo và chưa triển khai trọng số từ lần chạy này.

Worker `scripts/run_yolo11s_cpu.py` giữ máy thức trong thời gian chạy và khôi phục hành vi thông thường khi kết thúc. Khi bị gián đoạn, chạy lại cùng worker sẽ tiếp tục từ `last.pt` nếu đã có checkpoint. Không chạy hai worker cùng lúc. CPU chậm hơn GPU, cần dựa vào thời gian epoch thực tế trước khi ước lượng ngày hoàn thành.

Mã và cấu hình chuyển sang `trashsmart/models/yolo11s-waste.pt`, scale `s`. Tệp này phải được tạo bằng huấn luyện và nhập qua bước kiểm chứng bên dưới. `best_new.pt` vẫn là YOLO11n lịch sử và không được đổi tên thành YOLO11s. Khi chưa có tệp Small thật, `/health` trả 503 và `/metadata` cho biết checkpoint chưa có. Đây là trạng thái chờ triển khai, chưa phải một model YOLO11s đã được huấn luyện.

`YOLO_WASTE_MODEL_PATH` chọn trọng số triển khai. `YOLO_MODEL_SCALE=s` kiểm tra kiến trúc bên trong checkpoint. Nếu cần quay lại bản cũ, phải cấu hình rõ cả `YOLO_WASTE_MODEL_PATH=trashsmart/models/best_new.pt` và `YOLO_MODEL_SCALE=n`. Không tự rơi về model cũ và thông báo sai phiên bản.

Phần dưới mô tả quy trình dự kiến. Trạng thái chạy thực tế nằm trong `outputs/yolo11s-20261130/status.json`. Báo cáo Word được giữ nguyên cho đến khi có kết quả huấn luyện và đánh giá.

## Dữ liệu

Bản sao độc lập lấy từ `D:/thacsi/DOAN/HAUI-TRASH/data/datasets`. Đây là dữ liệu detection có khung hoặc polygon và bốn lớp theo thứ tự `glass`, `metal`, `paper`, `plastic`. Giữ nguyên ID vật liệu, chuyển polygon thành khung bao. Không gộp cả bốn lớp thành `item`.

Train có 1.272 ảnh, 1.930 vật thể. Validation có 372 ảnh, 534 vật thể. Test có 182 ảnh, 261 vật thể. Kiểm tra giải mã ảnh, nhãn, hình học và hash pixel giữa các tập trước khi xuất. Bản sao và manifest nằm trong `outputs/yolo11s-20261130/bundle`. Mỗi ảnh và nhãn có SHA256 để kiểm tra khi chuyển máy. Dữ liệu gốc không sửa.

Đây là bốn nhóm vật liệu rác, chưa phải dữ liệu mười loại rác của bài WasteWise và chưa có nhãn phân biệt tất cả vật thể là chai hay không. Cách chia lịch sử giữ nguyên để đối chiếu. Test đã từng dùng trong nghiên cứu trước và có hạn chế các cảnh gần giống nhau, vì vậy không gọi đây là test bên ngoài hoàn toàn mới.

## Nơi huấn luyện

Máy này có Intel i5-13420H, khoảng 24 GB RAM, Intel UHD và PyTorch CPU. Không có GPU NVIDIA/CUDA. Chọn Colab GPU T4 miễn phí khi tài khoản còn tài nguyên và việc tải bộ dữ liệu cụ thể đã được chấp thuận. Không mua tài nguyên. GPU miễn phí và thời lượng chạy không được bảo đảm bởi Google.

Notebook: [yolo11s_waste_colab.ipynb](notebooks/yolo11s_waste_colab.ipynb). Gói tải lên: `outputs/yolo11s-20261130/yolo11s-training-bundle.zip`. Gói chỉ chứa ảnh/nhãn đã xuất, manifest, mã huấn luyện và trọng số Nano đối chiếu. Không gồm `.env`, khóa Roboflow/Cloudinary, báo cáo cá nhân hoặc cấu hình tài khoản.

Colab chọn **Runtime → Change runtime type → T4 GPU**, chạy ô và chọn gói ZIP trên. Notebook dùng Ultralytics `8.4.164`, cùng phiên bản project hiện tại. YOLO11s khởi tạo từ checkpoint COCO chính thức `yolo11s.pt`, tối đa 100 epoch, ảnh 640, batch 16, seed 42, AdamW, lr0 0,001, cosine schedule, patience 20. Best checkpoint chọn bằng validation mAP50–95. Nếu hết bộ nhớ, mở một thí nghiệm mới với batch nhỏ hơn và ghi lại thông số. Không thay batch giữa chừng rồi coi là cùng cấu hình.

Checkpoint `last.pt` được lưu trong `/content/yolo11s-experiment/training/weights`. Có thể tiếp tục trong cùng runtime bằng `--resume` và cùng protocol. Dữ liệu trên `/content` có thể mất khi Colab thu hồi máy. ZIP kết quả tự tải xuống sau khi huấn luyện và đánh giá xong. Không dùng thủ thuật tránh giới hạn phiên.

Nếu chọn CPU, chạy từ thư mục `ModelAI` bằng Python đã có PyTorch:

```powershell
python -u -m trashsmart.yolo_training.yolo11s_workflow train --bundle outputs/yolo11s-20261130/bundle --output outputs/yolo11s-20261130/cpu-experiment --epochs 100 --batch 4 --device cpu
```

CPU vẫn giữ ảnh 640 và dữ liệu đầy đủ, sẽ chậm hơn GPU. Notebook chỉ huấn luyện YOLO11s, không huấn luyện hoặc thay ResNet50.

## Đánh giá và nhập model

Sau khi chọn best bằng validation, chạy đánh giá bốn lớp trên validation và test, lưu P/R/F1 tổng hợp, mAP50, mAP50–95, chỉ số từng lớp, ma trận nhầm lẫn và thời gian suy luận. P/R của Ultralytics lấy theo điểm hoạt động của bộ đánh giá, không được diễn giải là precision và recall ở ngưỡng triển khai 0,35. F1 tổng hợp được tính từ P/R trung bình và không thay thế macro-F1 từng lớp.

YOLO11s và `best_new.pt` YOLO11n cũ còn được đánh giá chung ở bài toán định vị một lớp, cùng split và thiết lập suy luận. Nano cũ được huấn luyện theo công thức và số lớp khác, nên kết quả này chỉ là so sánh checkpoint triển khai, không phải thí nghiệm đối chứng chứng minh riêng kiến trúc Small tốt hơn Nano. Không so trực tiếp mAP bốn lớp với mAP một lớp.

Giải nén ZIP kết quả vào một thư mục mới trong `outputs`, sau đó:

```powershell
python -m trashsmart.yolo_training.yolo11s_workflow install --results outputs/yolo11s-20261130/colab-results --bundle outputs/yolo11s-20261130/bundle
```

Bước nhập yêu cầu protocol hoàn tất, hash dữ liệu/weights khớp, metrics hợp lệ, kiến trúc thật YOLO11s và đúng thứ tự bốn lớp. Thay tệp Small bằng thao tác nguyên tử, giữ bản sao nếu đã có bản Small trước. Không ghi đè Nano lịch sử. Khởi động lại API và kiểm tra `/health`, phiên bản trả trong response rồi chạy thử ảnh thật.

## Rác chung và chai

Pipeline giữ cả bốn loại vùng rác, cắt và gọi một ResNet50 theo batch. YOLO và ResNet có độ tin cậy riêng. Nhãn vật liệu của YOLO không được dùng để ghi đè kết quả ResNet. Kết quả vật thể chưa rõ là chai giữ `NEEDS_CONFIRM`. Không suy diễn nắp/nhãn từ một crop rác chung. Xác nhận không phải chai giữ vật thể trong kết quả, lịch sử, bộ lọc và thống kê. Gợi ý rác chung dùng hướng dẫn vật liệu có điều kiện, không gọi đồ thị thuộc tính chai cho vật thể đã xác nhận không phải chai.

ResNet50 hiện chỉ có trọng số vật liệu cũ. Bốn đầu ra nắp và nhãn chưa được huấn luyện đủ. Dữ liệu thuộc tính chai hiện còn thiếu nhãn và các nhóm validation/test độc lập. Đổi YOLO11n thành YOLO11s không giải quyết thiếu dữ liệu này. Không công bố độ chính xác nắp, nhãn hoặc vật liệu bộ phận khi chưa có thực nghiệm.

Nguồn: [Ultralytics YOLO11](https://docs.ultralytics.com/models/yolo11/), [giới hạn Colab miễn phí](https://research.google.com/colaboratory/faq.html).
