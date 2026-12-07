package com.example.hauiTrash.service;

import com.example.hauiTrash.client.YoloClient;
import com.example.hauiTrash.dto.AiResponseDetailsDTO;
import com.example.hauiTrash.entity.*;
import com.example.hauiTrash.mapper.ScanPredictionMapper;
import com.example.hauiTrash.mapper.ScanResponseMapper;
import com.example.hauiTrash.repository.AiRequestRepository;
import com.example.hauiTrash.security.CurrentAccount;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import java.time.Instant;

@Service
@RequiredArgsConstructor
public class ScanService {
    private final AiRequestRepository requests;
    private final CloudinaryService images;
    private final YoloClient model;
    private final CurrentAccount current;
    private final TransactionTemplate transactions;
    private final ScanPredictionMapper predictionMapper;
    private final ScanResponseMapper responseMapper;
    private final ComponentLearningService learning;

    public AiResponseDetailsDTO create(MultipartFile file) {
        return create(file,null);
    }

    public AiResponseDetailsDTO create(MultipartFile file,String pipeline) {
        String key=ScanPipelines.normalize(pipeline);
        Account account = current.get();
        String imageUrl = images.uploadImage(file);
        AiRequest request = requests.save(AiRequest.builder().account(account).cloudinaryUrl(imageUrl)
                .status(RequestStatus.UPLOADED).pipelineKey(key).build());
        return predict(request.getId());
    }

    public AiResponseDetailsDTO predict(Integer id) {
        AiRequest request = transactions.execute(tx -> {
            AiRequest found = requests.findForUpdate(id).orElseThrow(() -> missing());
            current.checkOwner(found);
            if (found.getFinishedAt() != null && found.getStatus() != RequestStatus.ERROR) return found;
            if (found.getStatus() == RequestStatus.PROCESSING && found.getProcessingAt() != null
                && found.getProcessingAt().isAfter(Instant.now().minusSeconds(300)))
                throw new ResponseStatusException(HttpStatus.CONFLICT, "Lượt quét đang được xử lý");
            if (found.getPipelineKey()==null) found.setPipelineKey(ScanPipelines.effective(found));
            found.setStatus(RequestStatus.PROCESSING);
            found.setProcessingAt(Instant.now());
            found.setErrorMessage(null);
            return requests.save(found);
        });
        if (request.getFinishedAt() != null && request.getStatus() != RequestStatus.PROCESSING) return detail(id);
        try {
            // Omit thresholds: the deployed AI configuration is the source of truth.
            String pipeline=ScanPipelines.effective(request);
            var result = "regions".equals(pipeline)
                ? model.predictByImageUrlForPipeline(id, request.getCloudinaryUrl(),pipeline)
                : model.predictByImageUrl(id, request.getCloudinaryUrl());
            if ("regions".equals(pipeline) && !"object_part_cascade".equals(result.getAnalysisMode()))
                throw new IllegalStateException("The selected AI service returned the wrong pipeline");
            if ("legacy".equals(pipeline) && "object_part_cascade".equals(result.getAnalysisMode()))
                throw new IllegalStateException("Legacy AI service returned the region pipeline");
            if (result.getDetections() == null)
                throw new IllegalStateException("Model response has no detections array");
            transactions.executeWithoutResult(tx -> {
                AiRequest saved = requests.findByIdWithDetections(id).orElseThrow(() -> missing());
                predictionMapper.apply(saved, result);
                requests.saveAndFlush(saved);
                learning.attachPrimaryCases(saved);
            });
        } catch (Exception error) {
            transactions.executeWithoutResult(tx -> {
                AiRequest failed = requests.findById(id).orElseThrow(() -> missing());
                failed.setStatus(RequestStatus.ERROR);
                failed.setErrorMessage("Không thể phân tích ảnh. Hãy kiểm tra dịch vụ AI và thử lại.");
                requests.save(failed);
            });
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                "Không thể phân tích ảnh. Lượt quét #" + id + " đã được lưu trong lịch sử để thử lại.");
        }
        return detail(id);
    }

    public AiResponseDetailsDTO detail(Integer id) {
        return transactions.execute(tx -> {
            AiRequest request = requests.findByIdWithDetections(id).orElseThrow(() -> missing());
            current.checkOwner(request);
            return toDetail(request);
        });
    }

    public AiResponseDetailsDTO toDetail(AiRequest request) {
        var result=responseMapper.toDetail(request);
        learning.enrich(result);
        return result;
    }

    public AiResponseDetailsDTO confirm(Integer id, Integer detectionId, java.util.Map<String, String> values, Boolean isBottle, String basis) {
        return confirm(id,detectionId,values,isBottle,basis,false,false);
    }

    public AiResponseDetailsDTO confirm(Integer id, Integer detectionId, java.util.Map<String, String> values, Boolean isBottle, String basis,Boolean trainingConsent,Boolean regionsCorrect) {
        return transactions.execute(tx -> {
            AiRequest request = requests.findForUpdate(id).orElseThrow(ScanService::missing);
            current.checkOwner(request);
            var detection = request.getDetections().stream().filter(d -> d.getId().equals(detectionId)).findFirst()
                .orElseThrow(ScanService::missing);
            if (request.getStatus() != RequestStatus.DONE || detection.getAttributesJson() == null)
                throw new ResponseStatusException(HttpStatus.CONFLICT, "Lượt quét chưa có thuộc tính để xác nhận.");
            if (isBottle == null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Cần xác nhận đối tượng là chai hay không.");
            if (Boolean.TRUE.equals(trainingConsent) && (!isBottle || !Boolean.TRUE.equals(regionsCorrect)))
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Cần xác nhận đây là chai và các khung vùng đúng trước khi đóng góp dữ liệu học.");
            var confirmed = new java.util.LinkedHashMap<String, com.example.hauiTrash.dto.BottleAttributeDTO>();
            if (isBottle) {
                if (!java.util.Set.of("PHYSICAL_CHECK", "PRODUCT_INFORMATION").contains(java.util.Objects.toString(basis, "")))
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Cần nêu căn cứ kiểm tra trực tiếp hoặc thông tin sản phẩm.");
                if (values == null || !values.keySet().equals(new java.util.HashSet<>(BottleAttributes.KEYS)))
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Cần đủ năm trường thuộc tính.");
                values.forEach((key, value) -> confirmed.put(key, com.example.hauiTrash.dto.BottleAttributeDTO.builder()
                    .value(value).status("not_applicable".equals(value) ? "NOT_APPLICABLE" : "unknown".equals(value) ? "UNKNOWN" : "KNOWN")
                    .source("HUMAN").verified(!"unknown".equals(value)).build()));
                try { BottleAttributes.validate(confirmed, false); }
                catch (IllegalArgumentException e) { throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage()); }
            }
            detection.setConfirmedAttributesJson(BottleAttributes.encode(confirmed));
            detection.setObjectStatus(isBottle ? "CONFIRMED_BOTTLE" : "NOT_BOTTLE");
            detection.setAttributeConfirmationBasis(isBottle ? basis : "VISUAL_NOT_BOTTLE");
            detection.setAttributeConfirmedAt(Instant.now());
            if (isBottle && "KNOWN".equals(confirmed.get("bodyMaterial").getStatus())) {
                var material = MaterialCatalog.find(confirmed.get("bodyMaterial").getValue());
                detection.setLabel(material.code());
                detection.setLabelDisplay("Chai " + material.name().toLowerCase(java.util.Locale.ROOT));
            }
            if (!isBottle) {
                var body = BottleAttributes.decode(detection.getAttributesJson()).get("bodyMaterial");
                var material = body == null ? null : MaterialCatalog.find(body.getValue());
                detection.setLabel(material == null ? "unknown" : material.code());
                detection.setLabelDisplay(material == null ? "Rác chưa xác định vật liệu" : "Rác " + material.name().toLowerCase(java.util.Locale.ROOT));
            }
            detection.setStatus((!isBottle && MaterialCatalog.find(detection.getLabel()) == null)
                || confirmed.values().stream().anyMatch(a -> "UNKNOWN".equals(a.getStatus())) ? "NEEDS_CONFIRM" : "DETECTED");
            requests.save(request);
            if (Boolean.TRUE.equals(trainingConsent)) learning.submitAttributeLabels(request,detection,confirmed,basis);
            return toDetail(request);
        });
    }

    public static RequestStatus status(AiRequest request) {
        return ScanResponseMapper.status(request);
    }
    private static ResponseStatusException missing() { return new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy lượt quét"); }
}
