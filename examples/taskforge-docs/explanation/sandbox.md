# Running AI-generated code safely

Every golden solution, mutant and model attempt is untrusted code written by a model. TaskForge never imports it into its own process; it runs it in a sandbox chosen with `--sandbox` (default `auto`: Docker when it is running, otherwise the subprocess fallback, with a warning).

- **Docker backend** (used automatically when Docker is running): `--network none`, read-only
  filesystem, `--cap-drop ALL`, `no-new-privileges`, non-root user, memory/CPU/PID limits, and a hard timeout.
- **Subprocess fallback**: isolated interpreter (`-I`), minimal env, CPU/file-size/fd rlimits, and a
  process-group kill on timeout. Fine for development; **not** a security boundary.
- **Anti-reward-hacking:** the test runner tags its result line with a nonce read from stdin *before*
  any untrusted code is imported, so a solution can't print a fake "all tests passed" line
  (there's a test for exactly this).
