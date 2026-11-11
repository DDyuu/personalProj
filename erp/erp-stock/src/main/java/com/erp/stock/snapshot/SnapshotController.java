package com.erp.stock.snapshot;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDate;
import java.util.Map;

@RestController
@RequestMapping("/internal/stock")
public class SnapshotController {

    private final SnapshotJob job;
    private final String internalToken;

    public SnapshotController(SnapshotJob job,
                              @Value("${erp.internal-token}") String internalToken) {
        this.job = job;
        this.internalToken = internalToken;
    }

    @PostMapping("/snapshot/run")
    @ResponseStatus(HttpStatus.OK)
    public Map<String, Object> run(@RequestHeader("X-ERP-Internal-Token") String token) {
        if (!internalToken.equals(token)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "invalid internal token");
        }
        int rows = job.run(LocalDate.now());
        return Map.of("rows", rows);
    }
}
