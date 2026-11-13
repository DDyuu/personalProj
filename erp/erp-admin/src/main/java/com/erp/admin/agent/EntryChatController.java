package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

/**
 * 单据录入 HITL 对话入口。
 *
 * 会话由客户端携带；这里只负责注入 JWT principal 并转发，权限字段
 * 一律以服务端解析结果覆盖，不信任请求体。
 */
@RestController
@RequestMapping("/api/agent/entry")
public class EntryChatController {

    public record ChatRequest(String action,
                              String fileName,
                              String contentType,
                              String contentBase64,
                              Map<String, Object> session,
                              Map<String, Object> answers) {
    }

    private final EntryExtractClient client;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public EntryChatController(EntryExtractClient client,
                               DataScopeResolver dataScopeResolver,
                               UserMapper userMapper) {
        this.client = client;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @PostMapping(value = "/chat", produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> chat(@RequestBody ChatRequest request,
                                    Authentication authentication) {
        Map<String, Object> payload = buildPayload(request, authentication);
        try {
            return client.chat(payload);
        } catch (ResourceAccessException e) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "agent-svc 连接失败：" + e.getMessage());
        } catch (RestClientResponseException e) {
            HttpStatus status = HttpStatus.resolve(e.getStatusCode().value());
            throw new ResponseStatusException(
                    status == null ? HttpStatus.UNPROCESSABLE_ENTITY : status,
                    e.getResponseBodyAsString());
        } catch (RuntimeException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "单据对话执行失败：" + e.getMessage());
        }
    }

    /**
     * 阶段事件 + 最终结果的 SSE，BFF 只做转发。
     */
    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public ResponseEntity<StreamingResponseBody> stream(
            @RequestBody ChatRequest request, Authentication authentication) {
        Map<String, Object> payload = buildPayload(request, authentication);
        StreamingResponseBody body = outputStream -> {
            try {
                client.streamChat(payload, outputStream);
            } catch (RuntimeException e) {
                writeSseError(outputStream, "单据对话流式响应中断");
            }
        };
        return ResponseEntity.ok()
                .contentType(MediaType.TEXT_EVENT_STREAM)
                .header("Cache-Control", "no-cache")
                .header("X-Accel-Buffering", "no")
                .body(body);
    }

    private Map<String, Object> buildPayload(ChatRequest request,
                                             Authentication authentication) {
        String action = request.action();
        if (!"start".equals(action) && !"answer".equals(action)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "action 必须是 start 或 answer");
        }
        if ("start".equals(action)
                && (request.fileName() == null || request.contentBase64() == null
                || request.contentBase64().isBlank())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "文件内容不能为空");
        }
        if ("answer".equals(action) && request.session() == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "缺少会话");
        }

        Long userId = (Long) authentication.getPrincipal();
        Map<String, Object> row = userMapper.findById(userId);
        if (row == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户不存在");
        }
        Long deptId = row.get("dept_id") == null ? null : ((Number) row.get("dept_id")).longValue();
        LoginUser user = dataScopeResolver.resolve(userId,
                String.valueOf(row.get("user_name")),
                String.valueOf(row.get("nick_name")), deptId);

        Map<String, Object> payload = new HashMap<>();
        payload.put("action", action);
        payload.put("user_id", userId);
        payload.put("data_scope", user.dataScope());
        payload.put("dept_ids", user.deptIds());
        if ("start".equals(action)) {
            payload.put("file_name", request.fileName());
            payload.put("content_type", request.contentType() == null
                    ? "text/plain" : request.contentType());
            payload.put("content_b64", request.contentBase64());
        } else {
            payload.put("session", request.session());
            payload.put("answers", request.answers() == null
                    ? Map.of() : request.answers());
        }
        return payload;
    }

    private void writeSseError(OutputStream output, String message) {
        try {
            String data = "{\"message\":\"" + message + "\"}";
            output.write(("event: error\ndata: " + data + "\n\n")
                    .getBytes(StandardCharsets.UTF_8));
            output.flush();
        } catch (IOException ignored) {
            // 客户端已断开，无需处理
        }
    }
}
