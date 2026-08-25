# Security Policy

## Reporting a vulnerability

Do not open a public issue containing credentials, private Notion content, Steam account details, or an exploitable vulnerability. Use GitHub's private vulnerability reporting feature when it is enabled, or contact the repository maintainer privately.

Include the affected version, reproduction steps with sanitized data, and the expected impact. Never include a working API key or integration token.

## Credential exposure response

If a Steam API key or Notion integration token is exposed:

1. Revoke or rotate the credential immediately at the provider.
2. Remove it from the working tree.
3. Purge it from Git history using an appropriate history-rewrite tool.
4. Invalidate cached clones, CI variables, build artifacts, and logs where practical.
5. Review recent account/integration activity and permissions.

Adding the leaked file to `.gitignore` after it was committed does not remove it from Git history.

## Supported versions

Until the project reaches a stable release, security fixes target the latest commit on the default branch.

