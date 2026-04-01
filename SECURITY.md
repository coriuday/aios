# 🔒 Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 0.2.x   | :white_check_mark: |
| 0.1.x   | :white_check_mark: |
| < 0.1   | :x:                |

## Reporting a Vulnerability

AIOS takes security seriously, especially since it has autonomous system access. If you discover a security vulnerability, please follow these steps:

### Do NOT:
- Open a public GitHub issue for security vulnerabilities
- Share the vulnerability publicly on Discord, forums, or social media
- Exploit the vulnerability beyond what's necessary to verify it

### DO:
1. **Email**: Send details to `security@aios.local` (or open a draft security advisory on GitHub)
2. **Include**:
   - Description of the vulnerability
   - Steps to reproduce
   - Potential impact
   - Suggested fix (if you have one)
3. **Wait**: We will respond within 48 hours with an acknowledgment
4. **Coordinate**: We will work with you on a responsible disclosure timeline

## Security Architecture

### Autonomous Action Safety

AIOS includes a multi-layered safety engine to prevent harmful autonomous actions:

1. **Command Parsing**: Commands are parsed using `shlex` (not string matching) to prevent bypass techniques
2. **Dangerous Command Blocklist**: Commands like `rm -rf /`, `dd`, `mkfs`, `curl | bash` are blocked at the parser level
3. **Dangerous Path Protection**: References to `/dev/sda`, `/etc/shadow`, `/boot` are blocked
4. **Pipe-to-Interpreter Detection**: Patterns like `curl | bash` are flagged as critical risk
5. **Rate Limiting**: Maximum 10 autonomous actions per 5-minute window
6. **Action Audit Log**: All autonomous actions are logged to `~/.aios/logs/safety_audit.log`
7. **Undo Tracking**: Reversible actions have associated undo commands

### Data Privacy

- **100% Local**: All AI processing happens on-device via Ollama. No data leaves your machine.
- **No Telemetry**: AIOS does not collect or transmit any usage data.
- **Encrypted Memory**: Memory database (`~/.aios/memory/`) can be placed on an encrypted filesystem.
- **Vector Memory Isolation**: ChromaDB stores embeddings locally at `~/.aios/memory/chroma/`.

### Known Security Considerations

1. **LLM Prompt Injection**: AIOS processes user input through LLMs. Malicious prompts could potentially influence autonomous behavior. The safety engine provides defense-in-depth but is not a substitute for human oversight.
2. **Tool Registry**: Custom tools have full system access. Only install tools from trusted sources.
3. **MCP Servers**: Connected MCP servers have access to AIOS tool execution. Review MCP server permissions carefully.
4. **Browser Engine**: Playwright browser runs with your user permissions. Be cautious when automating web interactions.
5. **Unix Socket**: The daemon socket (`~/.aios/daemon.sock`) is restricted to owner-only (0600). Do not change permissions.

### Best Practices for Users

1. **Never run AIOS as root** — Always use a regular user account
2. **Review autonomous actions** — Check `~/.aios/logs/safety_audit.log` regularly
3. **Keep Ollama updated** — Security patches for the LLM runtime
4. **Use encrypted storage** — Place `~/.aios/` on an encrypted partition
5. **Monitor MCP connections** — Only connect to trusted MCP servers
6. **Set reasonable rate limits** — Adjust `RateLimiter` parameters based on your risk tolerance

## Security Changelog

### v0.0.1 (Current)
- Added `SafetyEngine` with command AST parsing (not string matching)
- Added rate limiting for autonomous actions
- Added action audit logging with undo capability
- Added dangerous path protection
- Added pipe-to-interpreter detection
- Unix socket permissions set to 0600

### v0.0.1
- Basic command blocklist for dangerous operations
- File read/write size limits
