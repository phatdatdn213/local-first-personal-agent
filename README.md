# Trợ Lý Cá Nhân

AI Agent trợ lý cá nhân — bộ khung mẫu mở rộng được.

Baseline bảo mật và giới hạn hiện tại: [docs/SECURITY.md](docs/SECURITY.md).
Kết quả Phase 1 và runbook: [docs/PHASE1.md](docs/PHASE1.md).
Phạm vi và acceptance gate Phase 2: [docs/PHASE2.md](docs/PHASE2.md).

## Trạng thái

- **Phase 0:** baseline local-first, approval default-deny và bảo vệ dữ liệu.
- **Phase 1:** core end-to-end có timeout/retry hữu hạn, validation tool strict,
  session API tách biệt, trace không chứa payload, scheduler atomic/idempotent,
  persistent approval opt-in, replay guard theo run, session mode cố định,
  type-check và CI.
- **Phase 2 (đang triển khai):** literal search có quota trong các root local,
  shared file-access policy, evaluation contract offline và built-in MCP
  `local_files` được ràng buộc vào `READ_FILE_ROOTS` bằng policy profile v2.
  MCP bên thứ ba vẫn fail-closed; chưa có generic plugin permission framework.
- **Đã xác nhận live local:** Ollama chat/embedding, REST API với storage tạm
  và built-in MCP server qua stdio.
- **Chưa xác nhận live:** Telegram và Google Calendar.

Capability hiện có gồm ReAct loop, memory/profile, todo, note, calendar local,
đọc/tìm kiếm file local, web search, MCP allowlist, REST API/dashboard,
Telegram tùy chọn và scheduler.

## Cài đặt

```bash
cd tro-li-ca-nhan
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Hoặc cài theo version snapshot base + dev đã kiểm tra
pip install -c constraints-dev.txt -e ".[dev]"

# Tùy chọn
pip install -e ".[telegram]"   # Telegram bot
pip install -e ".[google]"     # Google Calendar

cp .env.ollama.example .env   # Mặc định: Local LLM qua Ollama
```

Không đưa `.env`, token, database hoặc dữ liệu trong `data/` vào Git. Khi hỗ
trợ/debug, chỉ đọc `.env` sau khi chủ repository cho phép rõ ràng cho lần đó.

## Local LLM miễn phí (Ollama)

**Không cần OpenAI API key.** Xem hướng dẫn chi tiết: [docs/LOCAL_LLM.md](docs/LOCAL_LLM.md)

OpenAI remote bị tắt mặc định. `local_assistant` là mode mặc định và chỉ chạy
với model local. Muốn dùng model remote phải chủ động tạo phiên
`public_research` mới cho dữ liệu đã xác nhận được phép rời máy. Mode public
không nạp profile, memory, rules, skills hoặc file local; tool trả dữ liệu
`LOCAL_ONLY` cũng bị execution policy chặn.

Tóm tắt:

```bash
# 1. Cài Ollama: https://ollama.com
brew install ollama          # macOS
ollama serve                 # chạy server

# 2. Tải model
ollama pull llama3.2
ollama pull nomic-embed-text

# 3. Cấu hình
cp .env.ollama.example .env

# 4. Chạy
python -m src.interfaces.cli chat
```

## Sử dụng

```bash
# Chat CLI (có scheduler)
python -m src.interfaces.cli chat

# Research public; mode cố định cho toàn bộ phiên
python -m src.interfaces.cli chat --mode public_research

# REST API + Dashboard + Scheduler
python -m src.interfaces.cli serve
# → API: http://127.0.0.1:8000
# → Dashboard: http://127.0.0.1:8000/dashboard

# Telegram bot
python -m src.interfaces.cli telegram

# Xem task đã lên lịch
python -m src.interfaces.cli scheduled

# Kiểm tra cấu hình read-only; --live chỉ GET model list từ Ollama loopback
python -m src.interfaces.cli doctor
python -m src.interfaces.cli doctor --live
```

## Kiểm tra phát triển

```bash
ruff check src tests
ruff format --check src tests
mypy
pytest -q
python -m pip check
```

Evaluation contract Phase 2 không gọi model/network/subprocess:

```bash
pytest -q tests/evals
```

## Phase 3 — Chi tiết

### Telegram Bot
1. Tạo bot qua [@BotFather](https://t.me/BotFather)
2. Điền `.env`:
   ```
   TELEGRAM_BOT_TOKEN=...
   TELEGRAM_ALLOWED_USER_IDS=123456789
   TELEGRAM_NOTIFY_CHAT_ID=123456789
   ```
3. `python -m src.interfaces.cli telegram`

Telegram là kênh bên ngoài. Tin nhắn text thông thường không chạy agent; chỉ
`/public <yêu cầu>` tạo request `public_research`. Không gửi file công ty, dữ
liệu khách hàng hoặc dữ liệu nhạy cảm qua Telegram.

### Scheduler (tự động nhắc)
- Chạy cùng `serve` hoặc `chat` (qua bootstrap)
- Agent có thể lên lịch qua tool `schedule_task`
- Kênh notification hiện giao qua Telegram; thiếu token/chat ID thì task fail
  an toàn thay vì bị đánh dấu hoàn thành giả
- Background task không được tự tạo quyền ghi mới; grant tương tác không tự áp dụng cho scheduler
- Persisted task cũ không được restore mặc định (`SCHEDULER_RESTORE_PENDING=false`)
  để tránh thay đổi hành vi ngoài ý muốn. Khi bật restore, chỉ task có receipt
  approval v2 mang provenance `public_research`/`PUBLIC` và HMAC khớp nội dung
  mới được nạp; receipt v1, task legacy hoặc task bị sửa đều chuyển `blocked`.
- `channel=agent` chạy trong một session `public_research` mới, không dùng
  profile/memory/rules/skills local. Output không còn `PUBLIC` sẽ không được gửi
  qua notifier.
- Scheduler dùng atomic claim và semantics **at-most-once** cho one-shot:
  sau crash không tự replay side effect không chắc chắn; task được đánh dấu
  để kiểm tra thủ công. Đây chưa phải exactly-once.

Ví dụ trong chat:
- Trong session `public_research`: *"Nhắc tôi uống nước lúc 3h chiều"* →
  `schedule_task`
- *"Mỗi sáng 8h gửi câu nhắc 'đứng dậy vận động'"* →
  `schedule_task` + `daily_at`

### Dashboard
- Mở `http://127.0.0.1:8000/dashboard`
- Xem todos, lịch, ký ức, ghi chú, task đã lên lịch
- Panel lịch chỉ đọc SQLite local; `GET /calendar` không tự kết nối hoặc refresh
  Google Calendar.
- Chat trực tiếp trên web
- API dữ liệu mặc định yêu cầu `API_KEY`; nhập cùng key trên dashboard
- API chỉ bind loopback; `0.0.0.0` hoặc host LAN bị từ chối.
- Mỗi tab giữ một `X-Session-ID` riêng trong `sessionStorage`; history và
  pending approval không dùng chung giữa các tab
- Selector mode mặc định là `local_assistant` và bị khóa sau request đầu tiên.
  Tạo phiên mới nếu cần chuyển sang `public_research`.

### Session modes

| Mode | Mục đích | Ranh giới |
|---|---|---|
| `local_assistant` (mặc định) | Công việc cá nhân/local | Baseline `LOCAL_ONLY`, yêu cầu model local và hard-deny external tool |
| `public_research` (explicit) | Research với dữ liệu đã xác nhận public | Không nạp local context và hard-deny tool trả dữ liệu `LOCAL_ONLY` |

Mode được cố định từ request đầu tiên của một session. Không thể đổi mode bằng
message hoặc approval; phải tạo session mới. REST client có thể bỏ
`session_mode` ở request đầu để dùng mặc định `local_assistant`, nhưng phải gửi
đúng mode đã chọn ở các request tiếp theo. Response `/chat` trả
`session_mode` và `effective_classification` để client hiển thị ranh giới thực
tế.

### Approval

- Tool read-only đã phân loại được chạy trực tiếp.
- Tool ghi local mặc định cần `approve once`. `Always allow` chỉ xuất hiện khi
  tool chủ động opt-in bằng policy revision và tập persistent scope tĩnh; hiện
  chưa có built-in write tool nào opt-in.
- Tool external, destructive và MCP chỉ cho phép approve từng lần.
- Approval chỉ cho phép action cụ thể; nó không declassify dữ liệu, không đổi
  session mode và không vượt qua hard-deny giữa local/public.
- API approval yêu cầu cấu hình `API_KEY`.
- Grant schema v2 được lưu local trong `data/approval_grants.json`, không chứa
  prompt, arguments hoặc output. Grant v1 là legacy/inactive và phải authorize
  lại; mỗi grant gắn policy revision.
- Tool-call ID trùng và side effect/egress có cùng canonical, tool-normalized
  arguments trong một agent run bị chặn. Guard này không thay thế idempotency
  bền vững qua process restart.
- Approval cho scheduler có receipt riêng trong `data/scheduler_receipts.json`;
  receipt chỉ chứa HMAC/metadata, không lưu title hoặc prompt.
- Xem/thu hồi grant bằng `tro-li approval-grants` và
  `tro-li revoke-grant TOOL SCOPE`.

### MCP

MCP mặc định không được kết nối. Mỗi server phải có `"enabled": true` và
`"allowedTools"` liệt kê chính xác tool được expose. Allowlist chỉ cho phép
discovery; mỗi lần thực thi MCP vẫn đi qua approval policy.

Repository có sẵn server stdio local tối thiểu `src.mcp.servers.local_files`.
Server chỉ expose `read_file`, nhận một root tuyệt đối khi khởi động và chỉ đọc
file text tương đối bên trong root đó. Sao chép `mcp_servers.example.json` thành
`mcp_servers.json`, thay hai đường dẫn tuyệt đối, kiểm tra root rồi mới bật
`"enabled": true`. File cấu hình thật được Git ignore. Metadata `readOnlyHint`
không tự cấp quyền; tool MCP vẫn yêu cầu approve từng lần.

Trước khi bật server, cấu hình `READ_FILE_ROOTS` sao cho canonical root truyền
cho MCP bằng hoặc nằm bên trong một root được phép. Ví dụ:

```dotenv
READ_FILE_ROOTS=/absolute/path/to/approved/workspace
```

Nếu không có quan hệ này, manager từ chối config trước khi khởi chạy subprocess.
Filesystem root (`/`) không được dùng làm permission root cho MCP, kể cả khi
được khai báo trong `READ_FILE_ROOTS`.

Trong giai đoạn hiện tại, bootstrap chỉ tin đúng built-in server này khi
`command` trỏ tới Python đang chạy ứng dụng, module/arguments khớp chính xác,
root là đường dẫn tuyệt đối tồn tại (không phải filesystem root), canonical root
thuộc `READ_FILE_ROOTS`, không có path nhạy cảm và `env` rỗng. Runtime config cùng
`MCPPolicyBinding` là immutable. Manager tạo binding profile
`builtin.local_files.v2` trước khi connect và chỉ truyền canonical root cho
subprocess. Binding khóa cả filesystem device/inode của root. Child xác minh
identity này khi khởi động, giữ directory descriptor đã duyệt và mở từng path
component bằng no-follow; root/path bị đổi thành symlink không chuyển quyền đọc
sang target mới. Platform thiếu primitive descriptor/no-follow cần thiết sẽ
fail-closed.

Approval scope hiển thị root dưới dạng
`READ_FILE_ROOTS[n](basename)/relative-path`, kèm `root_ref` và config
fingerprint để nhận biết phạm vi/thay đổi cấu hình nhưng không lộ absolute root.
Binding được đối chiếu lại với connection/config đang hoạt động trước policy và
execution; binding/tool identity stale hoặc mismatch bị fail-closed. File config
không được hot-reload: thay đổi trên disk chỉ có hiệu lực sau khi restart, còn
runtime snapshot đang chạy không đổi. MCP vẫn là `PRIVILEGED` và chỉ cho phép
approve từng lần. Config HTTP, command MCP khác hoặc server bên thứ ba bị chặn
trước khi connect; chỉ đặt `enabled=true` là chưa đủ.

Google Calendar cũng tắt mặc định. Chỉ khi đặt
`GOOGLE_CALENDAR_ENABLED=true`, thao tác list/sync Google mới được expose như
external action và yêu cầu approve từng lần.

## REST API

| Method | Endpoint | Mô tả |
|--------|----------|-------|
| GET | `/dashboard` | Web UI |
| GET | `/health` | Health check |
| POST | `/chat` | Chat với `session_mode`; thiếu `X-Session-ID` sẽ tạo session mới và trả ID/mode/classification |
| DELETE | `/session` | Đóng session hiện tại |
| GET | `/todos`, `/memories`, `/profile`, `/notes`, `/calendar`, `/scheduled`, `/tools` | Dữ liệu |

## Cấu trúc

```
tro-li-ca-nhan/
├── src/
│   ├── core/           # Agent, bootstrap
│   ├── services/       # Scheduler, calendar, notes
│   ├── integrations/   # Telegram, notifier, Google
│   ├── interfaces/     # CLI, API, dashboard
│   └── ...
└── data/               # SQLite, notes, tokens
```
