# Security Policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 1.x     | Yes       |
| < 1.0   | No        |

## Reporting a vulnerability

Please do not open a public issue for security problems.

Report vulnerabilities privately through GitHub Security Advisories: open the repository's **Security** tab and choose **Report a vulnerability** (or use the direct link `../../security/advisories/new`). We aim to acknowledge reports within 7 days.

## Threat model

ANTIK Remote is a personal tool for one computer and its owner. Its security model is:

- **Localhost only by default.** The API binds to `127.0.0.1`. Binding to a LAN address is possible but is opt-in, and the API prints a warning when it does so. Exposing it to a network you do not control is not supported.
- **Bearer token.** Every `/v1` request requires a per-installation token. It is generated on first start and stored in `.antik-remote/token` with owner-only permissions. Anyone with the token can control playback, the browser selection and the sleep timer.
- **No TLS.** The API speaks plain HTTP. Use an SSH tunnel (see the README) for remote access instead of exposing the port.
- **Browser debugging port.** When Brave or another Chromium-based browser is driven through its remote debugging port, any local process running as the same user can control that browser completely, including reading its logged-in sessions. Treat the local user account as the trust boundary.
- **Local data.** Browser profiles, the token and the sleep-timer state are stored in the project's `.antik-remote/` folder. Keep that folder private.

Reports about bypassing the bearer token, reaching the API from another host without the owner's explicit LAN binding, or exposing the token are in scope. Reports that require an attacker who already runs code as the owner are generally out of scope, though we welcome hardening suggestions.
