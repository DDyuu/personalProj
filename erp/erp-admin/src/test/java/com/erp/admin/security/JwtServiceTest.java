package com.erp.admin.security;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class JwtServiceTest {

    private final JwtService service =
            new JwtService("test-secret-key-must-be-at-least-32-bytes", 3600);

    @Test
    void shouldIssueAndParseToken() {
        String token = service.issue(7L, "buyer");

        assertThat(service.parseUserId(token)).isEqualTo(7L);
        assertThat(service.parseUserName(token)).isEqualTo("buyer");
    }

    @Test
    void shouldRejectTamperedToken() {
        String token = service.issue(7L, "buyer");
        String tampered = token.substring(0, token.length() - 2) + "xx";

        assertThat(service.parseUserId(tampered)).isNull();
    }

    @Test
    void shouldRejectGarbage() {
        assertThat(service.parseUserId("not-a-token")).isNull();
    }
}
