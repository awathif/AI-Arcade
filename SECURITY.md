# Security notes and verification record

## Controls implemented

- The gateway stores Argon2id password hashes with per-password salts. Password text is not persisted, logged, or included in responses.
- Email and username are normalized/uniqueness-checked at the database boundary. Login failures have one generic message and a dummy Argon2 verification for unknown addresses.
- Access JWTs use HS256 with a 32+ byte secret, required `sub/iat/exp/jti/role/ver` claims, and a fixed accepted algorithm. Access is in an HttpOnly cookie; refresh tokens are random, hashed at rest, rotated, and reuse revokes the family.
- Password reset stores a SHA-256 digest of a random 30-minute single-use token. Email is sent through local Mailpit in development; the token is placed after `#` in the reset link, so the browser does not send it in an HTTP request URL.
- Rate limits are server-side. Redis is used when configured; the non-Redis mode is an in-process fallback for single-process local runs only. 429 responses carry `Retry-After`.
- Nuxt proxies only allowlisted routes. Game services require the gateway secret and player context. Game services and PostgreSQL/Redis are not published to the host.
- API responses set `Cache-Control: no-store`; response handlers do not serialize stack traces. Password hashes, reset-token hashes, model keys, game solutions and quiz keys are excluded from player responses.
- Compose does not use privileged containers, host networking, Docker socket mounts, or mounts of host folders outside the repository.

## HTTPS / transport capture

Caddy is pinned to **2.11.9** (the minimum named in the project brief, after the cited 2.11.8 security fixes) and its site uses `reverse_proxy` only. Caddy's automatic HTTPS redirect and local CA are used for `arcade.localhost`; HSTS is set by both proxy and gateway. For the secure demo set `SECURE_COOKIES=true`, trust Caddy's local CA on the test machine, and visit `https://arcade.localhost`.

### Stage 7 local verification, 4 December 2026

All three practice games finished through Nuxt and the gateway over HTTPS. The client verified a disposable certificate for `127.0.0.1`. Both session cookies included `Secure`, `HttpOnly`, and `SameSite=Lax`. Successful HTTPS sign-in also returned HSTS.

A loopback TCP relay recorded the raw bytes sent by the client to Nuxt before TLS termination. Both disposable sign-ins returned HTTP 200. The HTTP stream contained 289 client bytes and a readable test password. The HTTPS stream contained 930 client bytes and an encrypted application record. Searching the complete HTTPS stream for the same test password found no match.

![HTTP capture showing the readable disposable sign-in password](security/http-signin.png)

![HTTPS capture showing encrypted bytes and no password match](security/https-signin.png)

The check scanned 42 API responses for secret fields, test credentials, Argon2 hashes, and stack traces. All three game services rejected direct action requests without the internal headers. Each leaderboard showed only its own result and removed a deleted player's entry. Stopping the Kitchen left sign-in, Mystery, and Quiz available.

These screenshots show the earlier loopback relay on Windows.

### Caddy and OS packet verification, 6 December 2026

A fresh developer Compose stack started on a GitHub Actions Linux runner with disposable settings. The check confirmed Caddy **v2.11.9** and an HTTP **308** redirect from `/login` to `https://arcade.localhost/login`. The HTTPS client verified the hostname and Caddy's disposable root CA and negotiated **TLS 1.3**.

Both requests used a disposable sign-in attempt and received HTTP 401. The capture used Linux `AF_PACKET` on the loopback interface inside the web and Caddy network namespaces. The client inspected only packets for its disposable request.

| Path | Client payload packets | Client payload bytes | Disposable password found |
| --- | ---: | ---: | --- |
| Direct HTTP to Nuxt | 1 | 234 | Yes |
| HTTPS through Caddy | 3 | 1859 | No |

The local Windows Docker API returned a gateway error during the same check. The evidence above comes from the clean Linux runner. GitHub retains the sanitized summary only. [Packet evidence](security/caddy-transport-evidence.json) ? [Verification run](https://github.com/awathif/AI-Arcade/actions/runs/47540211867)

## Dependency review record

- Caddy: pinned to 2.11.9 in Compose; only reverse proxy behavior is configured. Re-check Caddy advisories at hand-in.
- Nuxt and Python game/provider frameworks: lockfiles and `pip-audit`/`npm audit` output still need a final review after installing all three service environments.

Use only disposable sign-in data in capture evidence. Keep real credentials and private certificate keys outside the repository.
