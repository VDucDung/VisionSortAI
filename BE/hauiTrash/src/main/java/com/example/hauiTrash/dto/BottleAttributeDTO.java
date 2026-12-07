package com.example.hauiTrash.dto;

import lombok.*;

@Data @NoArgsConstructor @AllArgsConstructor @Builder
public class BottleAttributeDTO {
    private String value;
    private Float confidence;
    private String status;
    private String source;
    private Boolean verified;
}
