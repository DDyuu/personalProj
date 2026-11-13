package com.erp.admin.biz;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import java.util.Map;
import java.util.NoSuchElementException;

@RestControllerAdvice(basePackages = "com.erp.admin.biz")
public class BizExceptionHandler {

    @ExceptionHandler(NoSuchElementException.class)
    public ResponseEntity<Map<String, String>> notFound(NoSuchElementException e) {
        return body(HttpStatus.NOT_FOUND, e, "资源不存在");
    }

    @ExceptionHandler(IllegalStateException.class)
    public ResponseEntity<Map<String, String>> conflict(IllegalStateException e) {
        return body(HttpStatus.CONFLICT, e, "当前状态不允许该操作");
    }

    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<Map<String, String>> unprocessable(IllegalArgumentException e) {
        return body(HttpStatus.UNPROCESSABLE_ENTITY, e, "参数校验失败");
    }

    private static ResponseEntity<Map<String, String>> body(HttpStatus status,
                                                            RuntimeException e,
                                                            String fallback) {
        String message = e.getMessage() == null || e.getMessage().isBlank()
                ? fallback : e.getMessage();
        return ResponseEntity.status(status).body(Map.of("message", message));
    }
}
