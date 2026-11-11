package com.erp.admin.agent;

import com.erp.admin.security.DataScopeResolver;
import com.erp.admin.security.LoginUser;
import com.erp.admin.security.UserMapper;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;

@RestController
@RequestMapping("/api/agent/track")
public class TrackController {

    public record TrackRequest(String intent, String targetRef) {
    }

    private final TrackExtractClient client;
    private final DataScopeResolver dataScopeResolver;
    private final UserMapper userMapper;

    public TrackController(TrackExtractClient client,
                           DataScopeResolver dataScopeResolver,
                           UserMapper userMapper) {
        this.client = client;
        this.dataScopeResolver = dataScopeResolver;
        this.userMapper = userMapper;
    }

    @PostMapping("")
    public Map<String, Object> track(@RequestBody TrackRequest request,
                                     Authentication authentication) {
        if (request.intent() == null || request.intent().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "intent 不能为空");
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

        try {
            return client.track(userId, user.dataScope(), user.deptIds(),
                    request.intent(), request.targetRef());
        } catch (ResourceAccessException e) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "agent-svc 连接失败：" + e.getMessage());
        } catch (RuntimeException e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "追踪执行失败：" + e.getMessage());
        }
    }
}
