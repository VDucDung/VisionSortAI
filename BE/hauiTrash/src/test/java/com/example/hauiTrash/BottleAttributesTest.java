package com.example.hauiTrash;

import com.example.hauiTrash.dto.*;
import com.example.hauiTrash.service.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class BottleAttributesTest {
    static Map<String, BottleAttributeDTO> fixture() {
        var result = new LinkedHashMap<String, BottleAttributeDTO>();
        for (String key : BottleAttributes.KEYS) result.put(key, new BottleAttributeDTO("unknown", null, "MODEL_UNAVAILABLE", "MODEL", false));
        result.put("bodyMaterial", new BottleAttributeDTO("plastic", .9f, "KNOWN", "MODEL", false));
        return result;
    }
    @Test void unknownPresenceCannotClaimKnownMaterial() {
        var values=fixture(); values.put("capMaterial",new BottleAttributeDTO("metal",.9f,"KNOWN","MODEL",false));
        assertThrows(IllegalArgumentException.class,()->BottleAttributes.validate(values,true));
    }
    @Test void absenceAndUnknownAreDifferentAndModelCannotClaimVerification() {
        var values=fixture();values.put("capPresence",new BottleAttributeDTO("absent",.95f,"KNOWN","MODEL",false));
        assertThrows(IllegalArgumentException.class,()->BottleAttributes.validate(values,true));
        values.put("capMaterial",new BottleAttributeDTO("not_applicable",null,"NOT_APPLICABLE","MODEL",false));
        BottleAttributes.validate(values,true);
        values.get("bodyMaterial").setVerified(true);
        assertThrows(IllegalArgumentException.class,()->BottleAttributes.validate(values,true));
    }
    @Test void humanConfirmationDoesNotOverwritePrediction() {
        var predicted=fixture();var confirmed=Map.of("bodyMaterial",new BottleAttributeDTO("glass",null,"KNOWN","HUMAN",true));
        var before=BottleAttributes.encode(predicted);
        var effective=BottleAttributes.effective(before,BottleAttributes.encode(confirmed));
        assertEquals("glass",effective.get("bodyMaterial").getValue());
        assertEquals("plastic",BottleAttributes.decode(before).get("bodyMaterial").getValue());
    }
    @Test void genericItemNeverBecomesAKnownBottleInTheGraph() {
        var result=BottleKnowledgeGraph.recommend(fixture(),"NEEDS_CONFIRM");
        assertEquals("NEEDS_INFORMATION",result.get("status"));
        assertTrue(((List<?>)result.get("facts")).isEmpty());
        assertTrue(((List<?>)result.get("paths")).isEmpty());
    }
    @Test void graphTraversesMaterialAndKeepsLocalAcceptanceConditional() {
        var result=BottleKnowledgeGraph.recommend(fixture(),"CONFIRMED_BOTTLE");
        assertEquals("NEEDS_INFORMATION",result.get("status"));
        assertFalse(((List<?>)result.get("paths")).isEmpty());
        assertTrue(result.get("condition").toString().contains("điểm thu gom"));
        assertFalse(((Map<?,?>)((List<?>)result.get("facts")).get(0)).get("verified").equals(true));
    }
}
