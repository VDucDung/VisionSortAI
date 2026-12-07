# Định vị vật thể và phân loại từng vùng ảnh

Kiểm tra ngày 05/12/2026 xác nhận snapshot gốc không có mẫu vật liệu nhãn. Đã thử cân bằng và chọn riêng hai đầu phân loại trên feature cache gốc, nhưng không có ứng viên vượt baseline theo tiêu chí validation. Sau đó đã bổ sung dữ liệu thành phần bao bì công khai. Bản triển khai `resnet50-parts-20261205-cap` thêm đầu phân loại nắp kim loại/nhựa vào cùng ResNet50. Toàn bộ backbone, đầu loại vật thể và đầu vật liệu chung được giữ nguyên theo từng tensor. Mô hình gốc vẫn được giữ riêng.

Dữ liệu bổ sung lấy từ [bản xuất thành phần có khối lượng của Open Food Facts](https://static.openfoodfacts.org/data/packagings.packagings-with-weights.csv) và ảnh từ kho S3 chính thức. Chỉ lấy khai báo thành phần có vật liệu không mâu thuẫn và có khối lượng đo hoặc khối lượng công bố dương. Các nhãn này là khai báo của nguồn, không phải vật liệu được dự án kiểm tra vật lý độc lập. Ảnh có thể thuộc phiên bản bao bì cũ. Tên nhãn, vật liệu, GTIN, thông tin khối lượng, URL ảnh, giấy phép và SHA256 đều được lưu. Hình học do YOLO đề xuất, không phải khung đã được kiểm duyệt thủ công toàn bộ.

Tập đầu có 413 crop nắp/nhãn. Sau khi loại sản phẩm đã xem trong pilot, đầu nắp học từ 106 crop, validation 12 crop và test 16 crop, tách theo nhóm tiền tố GTIN và loại ảnh trùng giữa các tập. Kết quả test nắp là 14/16 đúng, macro-F1 0,875. Đây là kiểm tra nhỏ trên ảnh sản phẩm của nguồn, chưa phải độ chính xác trên ảnh chụp thực tế tại Việt Nam. Đầu nhãn giấy/nhựa đạt 58/84 đúng, macro-F1 0,645, không đạt điều kiện triển khai. Tập mở rộng dùng 308 crop train gốc cùng ba biến đổi ảnh mỗi crop, 209 crop validation và giữ nguyên 84 crop test. Lượt này đạt 53/84 đúng, macro-F1 0,622, cũng không được triển khai. Đây là kiểm tra lặp lại, không phải tập test mù mới. Các nhóm test không được đưa vào train hoặc validation. Không suy từ ít lớp vật liệu thành khả năng phân biệt chắc chắn bằng ngoại hình.

Các manifest, feature cache, lịch sử chọn kiến trúc/epoch bằng validation, kết quả và trọng số thử nghiệm ở `ModelAI/outputs/classifier-recovery-20261205/`. `weighted-heads/evaluation.json` là lượt nắp được cài. `expanded-label-heads/evaluation.json` là thử nghiệm nhãn không đạt. Không hạ ngưỡng để biến mọi đầu ra nhãn thành kết luận. Phần nhãn tiếp tục cần xác nhận và dữ liệu kiểm chứng đúng ảnh, đúng phiên bản bao bì.

`trashsmart/models/region-classifier-active.json` chỉ rõ tên checkpoint đang dùng và SHA256. Không có file chọn phiên bản thì dùng mô hình gốc. File chọn tồn tại nhưng thiếu checkpoint hoặc sai SHA256 thì báo lỗi, không âm thầm dùng trọng số khác. `scripts/install_part_material_heads.py --experiments weighted-heads` kiểm tra kết quả đánh giá, SHA256 và việc giữ nguyên backbone/đầu chung trước khi cài. `/health` công bố phiên bản checkpoint, các lớp vật liệu bộ phận và ngưỡng đang nạp. Luồng cũ YOLO11n không dùng file chọn phiên bản này.

Định danh bộ phận `body/cap/label` nay lấy trực tiếp từ YOLO11s, với `objectSource=YOLO11s` nếu là vùng bộ phận riêng lẻ. ResNet50 không ghi đè định danh bộ phận bằng đầu phân loại ngữ nghĩa. Với vùng toàn vật thể, tên chai/lon/cốc vẫn do ResNet50 cung cấp. Các điểm tin cậy được ghi theo đúng nguồn. Thay đổi này không biến điểm vật liệu trên vùng chưa được huấn luyện thành kết luận vật liệu.

Danh mục [nguồn vật liệu nhãn](../ModelAI/trashsmart/regions/label_material_sources.json) lưu các dẫn chứng từ nhà sản xuất phim, nhà cung cấp vật liệu nhãn, đơn vị thiết kế bao bì và COTREP. Phạm vi áp dụng gắn với đúng dòng sản phẩm và thiết kế. Ví dụ một hãng có thể dùng cả nhãn giấy và màng nhựa ở các thời điểm khác nhau, nên không gán vật liệu chỉ theo tên hãng hoặc vật liệu thân chai.

Ngày 04/12/2026, theo yêu cầu chạy đối chiếu, cặp trọng số bộ phận đã huấn luyện được cài đặt và chạy song song với YOLO11n + ResNet50 cũ. Xem [hướng dẫn chạy hai luồng](DUAL_PIPELINES.md). Mỗi lượt quét chọn một luồng, hai cặp mô hình chạy ở hai tiến trình riêng.

Luồng mới theo yêu cầu ngày 03/12/2026 là FE gửi ảnh đến BE, BE gọi FastAPI, một YOLO11s định vị các vùng, cắt ảnh từng vùng và một ResNet50 phân loại tất cả ảnh cắt theo batch. BE lưu kết quả, kiểm tra thuộc tính, tạo gợi ý và trả về FE. Báo cáo Word chưa được sửa trong lần thay đổi này.

## Vai trò hai mô hình

YOLO11s có bốn lớp hình học: `object`, `body`, `cap`, `label`. `object` là toàn bộ vật thể rác. Ba lớp còn lại biểu diễn thân, nắp và nhãn chai. Mô hình này không được huấn luyện để quyết định vật liệu. NMS theo lớp giữ lại những khung toàn vật thể, thân và nhãn có thể chồng nhau.

Một ResNet50 dùng chung backbone và có hai đầu phân loại: loại vật thể và vật liệu. Loại vật thể gồm chai, lon, cốc, hộp chứa, túi/bao bì, giấy, hộp bìa, nắp, thân, nhãn và nhóm khác. Vật liệu vẫn là thủy tinh, kim loại, giấy và nhựa. Nhãn thiếu được che khỏi hàm mất mát. Không dùng thêm ResNet18 hay bộ phát hiện bộ phận thứ hai.

Một lần xử lý ảnh gọi YOLO một lần và gọi ResNet một batch cho các vùng đã tìm thấy. Bộ phận chỉ được ghép vào chai khi có một khung cha phù hợp. Nếu nhiều chai chồng nhau khiến quan hệ cha không rõ, hệ thống giữ trạng thái cần kiểm tra. Không tìm thấy nắp hoặc nhãn được hiểu là chưa quan sát được, không tự kết luận chúng không tồn tại.

## Dữ liệu và nguồn gốc

- SPIN của nhóm Josh Myers-Dean cung cấp hình học phân cấp vật thể, bộ phận và bộ phận nhỏ. Bản ảnh chai đã có trên máy gồm 483 ảnh, chia chính thức 409 train, 24 validation và 50 test. Dùng `Bottle Body`, `Bottle-Mouth-Cap` và `Bottle-Body-Label` để xuất khung. Nguồn: https://github.com/joshmyersdean/spin-api và datasheet https://raw.githubusercontent.com/joshmyersdean/spin-api/main/data_spec/datasheet.md. Nhãn công bố CC BY 4.0. Ảnh vẫn chịu điều kiện nguồn ImageNet/PartImageNet. SPIN không cung cấp vật liệu thân, nắp hoặc nhãn đã xác minh.
- TACO lấy từ kho Zenodo gốc https://doi.org/10.5281/zenodo.3354286 và tác giả https://github.com/pedropro/TACO. Bản archive này có 715 ảnh và 2.152 đối tượng. Tệp nhãn phải khớp SHA256 `b094bafa8ad5354fa41d415e9317dd467a731c6b5e18244419420751856b4cf8`. Không dùng tệp 1.500 ảnh hiện tại thay cho bản cũ vì ID annotation khác nhau. 154 ảnh có chai thiếu nhãn thân/nắp/nhãn đính kèm được loại khỏi dữ liệu YOLO, nhưng crop vật thể vẫn dùng cho ResNet. Vật liệu chỉ ánh xạ khi tên nhãn nguồn chỉ rõ. Metadata không đủ giấy phép từng ảnh, không diễn giải toàn bộ ảnh là CC BY hoặc tự cấp quyền phân phối lại.
- TrashNet lấy từ kho tác giả https://github.com/garythung/trashnet, giấy phép MIT. Dùng nhãn vật liệu và danh sách train/val/test đã phát hành, không tự tạo khung bộ phận hay loại vật thể. Loại cardboard và trash khỏi bài toán bốn vật liệu. Loại toàn bộ 6 thành viên của các nhóm ảnh trùng pixel để ngăn rò rỉ giữa tập chia.

Snapshot dùng để train là `ModelAI/outputs/region-cascade-20261203/training-data`. Có 1.044 ảnh cho detector và 5.661 crop/ảnh cho classifier. `manifest.json` giữ nguồn, nhóm, split, khung, nhãn, SHA256 của ảnh và nhãn. Các snapshot chuẩn bị trước đó không phải đầu vào của worker.

Nguồn SPIN phục vụ vị trí bộ phận, TACO bổ sung vật thể rác và nắp rời, TrashNet bổ sung vật liệu. Các nguồn này chưa cung cấp nhãn vật liệu của nhãn dán gắn trên chai. Không gán vật liệu cho nhãn chỉ vì nhìn giống giấy hoặc nhựa. Các vùng không có dữ liệu vật liệu tương ứng trả chưa xác định. Cần bổ sung ảnh gán nhãn vật liệu được kiểm tra trực tiếp, với các nhóm validation/test độc lập, trước khi công bố chất lượng phân loại từng bộ phận.

Ở bước ghép kết quả, thân chai có thể sử dụng vật liệu từ vùng toàn chai khi ResNet50 đã xác định đối tượng là chai và chấp nhận vật liệu. Kết quả này có nguồn `WHOLE_OBJECT`, không được tính là độ chính xác phân loại vật liệu vùng cắt thân. Vật liệu nhãn không được kế thừa từ chai. `LOW_CONFIDENCE` và `UNSUPPORTED_REGION` phân biệt việc thiếu điểm tin cậy với thiếu dữ liệu cho vùng. Backend giữ dự đoán gốc và áp dụng xác nhận người dùng riêng khi hiển thị. Xem [cách dùng điểm tin cậy và đóng góp nhãn](DUAL_PIPELINES.md).

## Huấn luyện và đánh giá

Từ `ModelAI`, dùng Python đã có PyTorch:

```powershell
python -u scripts/run_region_cascade_cpu.py
```

Worker có khóa chống chạy hai bản đồng thời. Chạy tuần tự để không tranh CPU: trích xuất đặc trưng ImageNet bằng ResNet50, học hai đầu phân loại, sau đó fine-tune YOLO11s từ trọng số COCO chính thức. Cấu hình YOLO: tối đa 60 epoch, ảnh 640, batch 4, CPU 4 luồng, seed 42, AdamW, patience 15. Chọn bằng validation và đánh giá test sau chọn trọng số.

ResNet50 trong lượt đầu dùng backbone ImageNet cố định và hai đầu học mới. Đây là cấu hình khởi đầu có thể chạy trên CPU, không phải đã fine-tune toàn bộ ResNet50. Feature cache có hash dữ liệu để tiếp tục nếu bị gián đoạn. Detector tiếp tục từ `last.pt`. Không thay test thành validation để chọn mô hình.

Tiến độ: `experiment/classifier/progress.json` và `experiment/progress.json`. Toàn bộ protocol, checkpoint và đánh giá lưu trong `experiment`. Kết quả cũ 95,79% của ResNet50 vật liệu và mAP của YOLO11s bốn vật liệu không phải kết quả cho kiến trúc mới.

## Trạng thái ứng dụng

Mặc định `PIPELINE_MODE=regions`. API chờ hai trọng số đúng nhiệm vụ ở `trashsmart/models/yolo11s-regions.pt` và `trashsmart/models/resnet50-regions.pth`. Chưa có các tệp này thì `/health` báo chưa sẵn sàng. Không tự nạp trọng số bốn vật liệu dưới tên detector bộ phận. Các trọng số cũ và kết quả huấn luyện cũ được giữ nguyên.

`PIPELINE_MODE=material` là phương án quay về luồng trước. Đường dẫn mới có thể cấu hình qua `YOLO_REGION_MODEL_PATH` và `RESNET_REGION_MODEL_PATH`. Chỉ triển khai ứng viên sau khi đánh giá và kiểm tra toàn luồng. Không tự triển khai sau khi train xong.

BE lưu riêng `objectLabel/objectConfidence` và nhãn/điểm vật liệu. Bộ phận được lưu trong `DetectionComponent` và không cộng thêm vào số vật thể toàn ảnh. FE hiển thị tên vật thể, bộ phận và trạng thái vật liệu chưa rõ. Những kết quả này vẫn đi qua kiểm tra dữ liệu và gợi ý có điều kiện của backend.
