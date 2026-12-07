# Luồng hệ thống theo báo cáo HAUITRASH

Cập nhật 30/11/2026: người dùng yêu cầu chuyển project sang YOLO11s, nhận diện rác chung trước và phân tích chai sau. Bản mô tả dưới đây ghi nhận lần đồng bộ YOLO11n trước đó. Cấu hình mới và trạng thái huấn luyện ở [YOLO11S_MIGRATION.md](../ModelAI/YOLO11S_MIGRATION.md). Báo cáo Word chỉ cập nhật sau khi có kết quả thực nghiệm.

Tài liệu đối chiếu: `Vu_Duc_Dung_De_An_Cap_Nhat_HAUITRASH.docx` do người dùng cung cấp ngày 26/11/2026. Báo cáo được giữ nguyên. Từ bản này, luồng ứng dụng là:

```text
Ảnh → YOLO11n → khung của từng chai → cắt ảnh từng chai
    → một ResNet50 dùng chung backbone và năm đầu ra
    → kiểm tra sự hiện diện, vật liệu và độ tin cậy
    → đồ thị tri thức và điều kiện tiếp nhận → giao diện
```

Năm trường là `bodyMaterial`, `capPresence`, `capMaterial`, `labelPresence`, `labelMaterial`. Hai trường sự hiện diện phân loại `present/absent`. Ba trường vật liệu sử dụng các nhóm `glass/metal/paper/plastic`. `unknown` là trạng thái kết quả chưa đủ căn cứ, không phải một vật liệu. `not_applicable` chỉ dùng cho vật liệu của bộ phận đã được xác định không có. Mỗi đầu ra có điểm tin cậy và nguồn riêng. Phân loại không tạo tọa độ riêng của nắp hoặc nhãn.

## Các phần đã thay đổi

- AI: `trashsmart/attributes` chứa ResNet50 năm đầu ra, giải mã có điều kiện, xuất dữ liệu, huấn luyện có mặt nạ cho nhãn thiếu và đánh giá từng đầu ra. Pipeline gọi bộ phân loại một lần theo batch ảnh cắt. API chính không mount `/details` và không gọi mô hình phân loại bộ phận riêng.
- BE: lưu nguyên dự đoán, lưu xác nhận riêng, kiểm tra đủ năm trường và quan hệ có/không với vật liệu. `PATCH /api/v1/scans/{id}/attributes/{detectionId}` kiểm tra chủ sở hữu và không chạy suy luận. Yêu cầu nêu căn cứ kiểm tra trực tiếp hoặc thông tin sản phẩm. Phản hồi trả cả `predictedAttributes` và `attributes` sau xác nhận. Các lượt quét trước đây vẫn đọc được.
- Gợi ý: `bottle-knowledge.json` lưu cạnh vật liệu → hướng thu gom → điều kiện tiếp nhận. `BottleKnowledgeGraph` truy xuất đường dẫn cùng nguồn và yêu cầu bổ sung thông tin còn thiếu. Các quan hệ sinh từ dự đoán giữ nguồn MODEL và không được đánh dấu đã xác minh. Đây là đồ thị nguyên mẫu, chưa phải kho quy định thu gom đầy đủ của từng địa phương.
- FE: hiển thị ngay năm thuộc tính trong mỗi kết quả. Bỏ nút gọi “nhận diện chi tiết” độc lập. Người dùng có thể xác nhận vật liệu, đánh dấu không có bộ phận hoặc xác nhận vùng đó không phải chai. Không vẽ khung bộ phận từ các đầu ra phân loại. Phần dữ liệu và công cụ thử nghiệm cũ được giữ để bảo toàn hồ sơ, không nằm trong luồng quét hiện tại.

## Trạng thái trọng số và dữ liệu thực tế

Kiểm thử bằng trọng số thật xác nhận bộ phát hiện là YOLO11n. Tuy nhiên checkpoint hiện có lớp tên `item`, chưa phải một lớp chai đã được chứng minh phân biệt với các vật thể khác. Do đó các vùng này mang `objectStatus=NEEDS_CONFIRM` và không tự trở thành sự kiện chai trong đồ thị. Khi có detector chai đã huấn luyện, đặt `YOLO_BOTTLE_MODEL_PATH` đến trọng số YOLO11n tương ứng.

Chưa có checkpoint ResNet50 được huấn luyện đủ năm đầu ra. Khi chưa có `RESNET_ATTRIBUTE_MODEL_PATH`, loader chỉ tận dụng backbone và bộ phân loại vật liệu ResNet50 sẵn có. Bốn đầu ra mới chưa được huấn luyện không được chuyển thành kết luận. `/health` trả `attributeReadiness.trainedHeads` và `fullyTrained=false`. `modelsReady=true` chỉ nghĩa là tiến trình nạp được các trọng số hiện có.

Không đổi tên trọng số vật liệu cũ thành model năm đầu ra và không tự kích hoạt trọng số thử nghiệm. Cặp mô hình trong luồng ứng dụng vẫn chỉ gồm YOLO11n và ResNet50.

Kiểm kê các bản ghi đã rà soát trong nguồn ảnh hiện có xuất được 13 mẫu chai, đều ở train. Nhãn hợp lệ hiện có: thân nhựa 3, thân thủy tinh 6, có nắp 7, vật liệu nắp nhựa 3, có nhãn 11, vật liệu nhãn giấy 6 và nhựa 2. Chưa có val/test, chưa có nhãn xác minh vắng nắp hoặc vắng nhãn. Tập này chưa đủ để huấn luyện và đánh giá năm đầu ra. Không lấy 5.934 ảnh của HAUITRASH làm số ảnh đã gán đủ thuộc tính.

## Chuẩn bị và huấn luyện

Chạy từ `ModelAI` bằng interpreter đã có PyTorch/Torchvision:

```powershell
python -m trashsmart.attributes prepare --source D:/thacsi/DOAN/HAUI-TRASH/AI_DATASET/bottle_components --output outputs/bottle-attributes-next/dataset
python -m trashsmart.attributes train --data outputs/bottle-attributes-next/dataset --output outputs/bottle-attributes-next/run --initialization trashsmart/models/best_resnet50_yolo.pth --epochs 10 --batch 8
python -m trashsmart.attributes evaluate --data outputs/bottle-attributes-next/dataset --checkpoint outputs/bottle-attributes-next/run/best.pth --output outputs/bottle-attributes-next/test.json
```

Lệnh `prepare` chỉ xuất bản ghi đã rà soát, giữ nhóm sản phẩm và tập chia, kiểm tra ảnh trùng giữa các tập. Không ghi đè dữ liệu nguồn hoặc thư mục xuất cũ. Vật liệu phải có nhãn đã xác minh và căn cứ. Có bộ phận nhìn thấy là bằng chứng dương cho sự hiện diện. Thiếu khung bộ phận, kể cả đã gán hết những phần nhìn thấy, không được dùng làm bằng chứng bộ phận không tồn tại.

Trong mỗi chai của `02_annotations/annotations.jsonl`, có thể ghi thuộc tính trực tiếp, không cần khung riêng của bộ phận:

```json
{
  "id": "bottle-001",
  "bbox": [10, 20, 210, 440],
  "components": [],
  "attributes": {
    "bodyMaterial": {"value": "plastic", "verified": true, "basis": "Đã kiểm tra vật thể"},
    "capPresence": {"value": "absent", "verified": true, "basis": "Đã kiểm tra toàn bộ chai"},
    "labelPresence": {"value": "present", "verified": true, "basis": "Quan sát rõ nhãn"},
    "labelMaterial": {"value": "paper", "verified": true, "basis": "Đã tháo và kiểm tra nhãn"}
  }
}
```

Đây chỉ là ví dụ định dạng, không phải xác nhận cho một ảnh cụ thể. Các trường chưa xác minh để thiếu và được chuyển thành nhãn bỏ qua. Khi không có bộ phận, vật liệu tương ứng không tham gia mất mát. Ảnh cùng chai hoặc cùng mẫu sản phẩm phải giữ chung `groupId`. Cần bổ sung các nhóm độc lập cho val và test, mẫu không có chai, mẫu vắng bộ phận và vật liệu đủ đa dạng.

Lệnh train kiểm tra nhãn thật trong manifest trước khi tạo phiên chạy. Nếu thiếu nhiệm vụ hoặc tập chia, lệnh dừng với thông tin cụ thể. Khởi tạo backbone từ ResNet50 hiện có, huấn luyện năm đầu ra với trọng số mất mát bằng nhau. Checkpoint được chọn theo Macro-F1 validation. Ngưỡng 0,7 ban đầu chưa phải ngưỡng đã hiệu chỉnh. Lệnh evaluate báo Accuracy, Macro-F1 và ma trận nhầm lẫn trên crop gán nhãn. Đánh giá crop không bao gồm lỗi YOLO và không thay thế đánh giá toàn luồng hoặc các kịch bản gợi ý của báo cáo.

Sau khi có dữ liệu, huấn luyện và kiểm chứng phù hợp, đặt `RESNET_ATTRIBUTE_MODEL_PATH` tới checkpoint mới. Việc huấn luyện không tự thay model API. Thư mục `outputs/bottle-attributes-20261126/dataset` là lần xuất kiểm kê hiện tại, chưa sẵn sàng huấn luyện.

## Kiểm chứng thay đổi

Đã chạy các kiểm thử về một backbone/năm đầu ra, bỏ qua nhãn thiếu, vắng bộ phận và chưa rõ, chống rò rỉ nhóm, lưu dự đoán/xác nhận riêng, quyền truy cập, điều kiện gợi ý và luồng giao diện. Thử trọng số thật trên ảnh hai chai do người dùng cung cấp trả hai vùng, giữ yêu cầu xác nhận là chai và để các thuộc tính chưa huấn luyện ở trạng thái chưa rõ. Lần thử này không tải ảnh lên dịch vụ bên ngoài và không phải phép đo độ chính xác.

Kiểm thử giao diện DOM đã chạy. Kênh xem trình duyệt không sẵn sàng nên chưa xác minh trực quan trên trình duyệt thật. Nhật ký và bằng chứng kỹ thuật của phiên sửa nằm trong `.work/report-alignment/`.
