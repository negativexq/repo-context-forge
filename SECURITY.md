# Security Policy

## Reporting a Vulnerability

After the GitHub repository is published, report vulnerabilities through a
private GitHub security advisory. Please do not disclose a vulnerability in a
public issue before coordinated review and remediation.

Include the affected version, reproduction steps, expected security boundary,
and sanitized logs. Do not include real credentials or private repository
contents.

## Security Scope

Security-sensitive areas include:

- repository path traversal and containment,
- symlink escape from configured workspace roots,
- denied-file and secret exposure,
- arbitrary subprocess execution,
- mutation through Git operations,
- unsafe context-output paths or artifact reads,
- absolute host-path disclosure.

Analyzed repositories should be mounted individually and read-only. Container
isolation supplements, but does not replace, application path validation.
