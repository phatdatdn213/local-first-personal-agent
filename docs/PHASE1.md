# Phase 1 — Core end-to-end ổn định

## Kết quả

Phase 1 hoàn thiện đường chạy local theo nguyên tắc fail-closed, không đổi
schema database và không có cloud fallback tự động.

Các thay đổi chính:

- Chat và embedding có timeout, retry budget, backoff và error taxonomy an toàn.
- Embedding lỗi không làm mất khả năng chat cơ bản; memory context chuyển sang
  degraded mode.
- Tool arguments được parse JSON strict và validate trước policy/execution.
- Persistent approval là explicit opt-in theo static scope + policy revision;
  built-in write tool mặc định chỉ approve-once. Grant v1/stale không cấp quyền.
- Tool-call ID sai/trùng và cùng side effect/egress với canonical,
  tool-normalized arguments trong một run bị chặn; action bị timeout/lỗi không
  được tự retry trong run đó.
- API có session tách biệt, TTL, giới hạn số lượng, response snapshot atomic và
  session-scoped approval.
- Trace ID/run ID dùng metadata allowlist; prompt, arguments, output, body và
  exception message không được ghi log.
- Scheduler claim task bằng compare-and-set trong SQLite, chống concurrent
  duplicate, cancel race và replay one-shot sau crash. Receipt approval HMAC
  được lưu ngoài DB mà không chứa prompt; task legacy/tampered bị block.
- Mypy, Ruff, Pytest, dependency check và GitHub Actions CI được chuẩn hóa.
- `tro-li doctor` kiểm tra cấu hình read-only; `--live` chỉ gọi
  `GET /v1/models` tới Ollama loopback.

## Failure semantics

| Thành phần | Hành vi |
|---|---|
| Ollama timeout/connection | Retry hữu hạn, sau đó trả safe error + trace ID |
| Auth/permission/bad request | Không retry |
| Embedding khi build context | Bỏ memory context, tiếp tục chat |
| Tool arguments sai | Không gọi policy, không approval, không execute |
| Persistent grant không opt-in/stale | Không cấp quyền; giữ approve-once |
| Tool-call/side effect lặp trong một run | Chặn trước lần execute tiếp theo |
| Tool exception | ToolResult generic, không log raw exception |
| One-shot scheduler crash | Không tự replay; chuyển sang trạng thái cần kiểm tra |
| Cron failure | Trở lại pending cho occurrence sau; dedupe theo phút |
| Task thiếu/sai approval receipt | Chuyển `blocked`, không chạy notifier/agent |
| Session hết TTL | Pending in-memory bị hủy cùng session |

Scheduler hiện cung cấp **at-most-once**, không phải exactly-once. Exactly-once
cần transactional outbox hoặc idempotency key từ notifier/provider và có thể
cần migration riêng.

## Verification

Các test dùng fake provider, temporary directory và temporary SQLite. Test
settings truyền `_env_file=None`, nên không đọc `.env` thật.

```bash
ruff check src tests
ruff format --check src tests
mypy
pytest -q
python -m pip check
```

Kết quả cuối sau MCP follow-up: **181 tests passed**, Ruff sạch, Mypy sạch
trên 60 source files và `pip check` không có broken requirement. Còn một
`StarletteDeprecationWarning` từ tổ hợp TestClient/httpx hiện tại; không ảnh
hưởng kết quả test nhưng cần theo dõi khi nâng dependency.

Không chạy migration, không kết nối Google/Telegram thật và không thay đổi
database production. Live smoke riêng đã xác nhận Ollama chat/embedding, tool
calling, REST API bằng prompt tổng hợp cùng storage tạm và built-in MCP
read-only qua stdio.

## Runbook local

1. Tự kiểm tra `.env`; không chia sẻ giá trị secret.
2. Chạy `python -m src.interfaces.cli doctor`.
3. Khi muốn kiểm tra Ollama loopback, chạy
   `python -m src.interfaces.cli doctor --live`.
4. Chạy bộ verification ở trên.
5. Chạy CLI chat trước, kiểm tra một read-only tool, một local-write approval,
   reject và approve-once. Chỉ kiểm tra always-allow nếu pending action công
   khai `allow_always=true` kèm persistent scope/revision cụ thể.
6. Sau đó mới chạy API/dashboard với `API_KEY` và xác nhận hai tab có session
   khác nhau.
7. Giữ `SCHEDULER_RESTORE_PENDING=false` cho tới khi review task cũ. Khi bật,
   task cũ thiếu receipt sẽ bị `blocked`; kiểm tra qua API/dashboard `scheduled`.

## Rollback

- Không có schema migration trong Phase 1.
- Toàn bộ thay đổi nằm ở source/config/test/docs và một dependency dev (`mypy`).
- Dừng process trước khi rollback code.
- Không xóa hoặc sửa `data/`; scheduler task đang `running` sẽ được xử lý theo
  cơ chế stale-claim khi restore được bật chủ động.
- Baseline Git đã được chốt tại commit `9e4dbe3` trước follow-up Phase 2, tạo
  điểm rollback rõ ràng cho MCP và các thay đổi tiếp theo.

## Follow-up đã hoàn tất

- Live MCP allowlist/approval với built-in local read-only server.
- Chuẩn hóa alias/tag `:latest` trong `doctor --live` để tránh warning giả.
- Cấu hình API key local trong file `.env` được Git ignore.

## Chưa hoàn tất / cần xác nhận riêng

- Durable occurrence ID/outbox cho exactly-once.
- Backup/restore có mã hóa hoặc snapshot được kiểm thử.
