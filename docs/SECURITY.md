# Security baseline

Phase 0 áp dụng nguyên tắc local-first và default-deny cho tool execution.

## Data boundary

- Ollama là provider mặc định cho chat và embedding.
- Chỉ endpoint Ollama loopback (`localhost`, `127.0.0.1`, `::1`) được xem là
  local; URL khác chịu policy model remote.
- HTTP client cho endpoint loopback bỏ qua proxy trong environment và không
  follow redirect, tránh prompt/embedding local bị chuyển tiếp ngoài máy.
- Nhánh Ollama luôn dùng credential placeholder; `OPENAI_API_KEY` không được
  chuyển vào Authorization header của process local.
- OpenAI remote chỉ được khởi tạo khi có cả API key và
  `ALLOW_REMOTE_LLM=true`.
- `local_assistant` là session mode mặc định. Mode này có baseline
  `LOCAL_ONLY`, yêu cầu model local và hard-deny tool gửi dữ liệu ra ngoài.
- `public_research` phải được chọn rõ ràng khi tạo session. Mode này không nạp
  profile, memory, rules, skills hoặc file local, kể cả khi provider là Ollama;
  tool trả dữ liệu `LOCAL_ONLY` bị hard-deny.
- Session mode được cố định từ request đầu tiên. Request hoặc approval sau đó
  không thể đổi mode; người dùng phải tạo session mới.
- Nội dung từ file local được gắn `LOCAL_ONLY`. Sau khi session nhận dữ liệu
  này, web, MCP hoặc tool gửi dữ liệu ra ngoài bị hard-deny.
- External tool không hỗ trợ persistent `always allow`; người dùng phải xem
  arguments và approve từng lần.

Session mode là nhãn do người dùng chọn, không phải bộ phân loại nội dung tự
động. Không chọn `public_research` cho workflow chứa dữ liệu công ty, khách
hàng hoặc nội dung chưa được phép rời máy.

## Approval model

| Risk | Default |
|---|---|
| `READ_ONLY` đã phân loại | Cho phép |
| `LOCAL_WRITE` | Approve once; always chỉ cho tool/scope opt-in rõ ràng |
| `EXTERNAL` | Approve once |
| `DESTRUCTIVE` | Approve once |
| `PRIVILEGED` / MCP | Approve once |
| `UNKNOWN` | Từ chối |

Pending action chỉ tồn tại trong RAM, hết hạn sau 5 phút và single-use. Tool
không được persistent approval mặc định; opt-in yêu cầu policy revision dương,
tập scope tĩnh và scope không phải `default`. Hiện chưa có built-in write tool
nào opt-in.

Approval cấp quyền thực thi cho action cụ thể sau khi policy đã cho phép đi tới
approval. Approval không declassify dữ liệu, không đổi session mode và không
thể override hard-deny: external tool trong `local_assistant` và local-only tool
trong `public_research` không tạo pending action để người dùng “approve qua”.

Standing grant schema v2 được lưu ở `data/approval_grants.json`, không chứa
prompt, arguments hoặc tool output. Grant v1/stale revision vẫn có thể được
liệt kê/thu hồi nhưng không cấp quyền. Grant chỉ được lưu sau khi tool trả
success; save/revoke cập nhật memory sau khi atomic file write thành công.
Grant tương tác không áp dụng cho scheduler nền.

Trong một agent run, tool-call ID sai/trùng bị reject trước execution. Tool có
risk khác `READ_ONLY` và cùng canonical validated arguments chỉ được
reserve/execute một lần, kể cả khi model đổi call ID. Replay hook materialize
schema default; tool có thể bổ sung normalize riêng (hiện `add_todo` chuẩn hóa
title). Receipt chỉ ở RAM và được reset ở user run mới.
Khi người dùng approve `schedule_task`, hệ thống lưu receipt HMAC bền vững,
không chứa title/prompt. Restore vẫn opt-in; task thiếu receipt hoặc bị sửa sau
approval chuyển sang `blocked`, không tạo side effect.

Model-generated tool arguments được kiểm tra strict trước `risk_for`, policy,
approval preview và execution. Sai type, thiếu field, field lạ, enum/range sai,
schema MCP không an toàn hoặc payload quá lớn đều fail-closed, không coercion.

## File access

`read_file` và `search_local_files` dùng chung path policy:

- chỉ đọc file text nằm trong `READ_FILE_ROOTS` (danh sách cách nhau bằng dấu phẩy);
- kiểm tra canonical path để chặn path traversal và symlink escape;
- chặn các tên/suffix nhạy cảm phổ biến: `.env*`, credential, token, secret,
  private key, package credential (`.npmrc`, `.pypirc`, `.netrc`) và database;
- `read_file` đọc tối đa 32 KB;
- `search_local_files` chỉ tìm literal theo dòng, không nhận regex, không theo
  symlink hoặc quét file ẩn và có quota cho query, số file, byte mỗi file, tổng
  byte, directory, entry, thời gian scan, số match và output; cancellation được
  chuyển thành cooperative stop signal cho worker;
- kết quả search chỉ trả root index, relative path, line number và excerpt đã
  giới hạn; `read_file` nhận cùng `root_index`, nên không cần lộ absolute path;
- cả hai tool luôn trả classification `LOCAL_ONLY` và bị ẩn khỏi
  `public_research`;
- không trả absolute path hoặc raw exception trong lỗi.

## MCP

Mỗi MCP server phải khai báo:

```json
{
  "enabled": true,
  "allowedTools": ["exact_original_tool_name"]
}
```

Server thiếu một trong hai điều kiện không được kết nối/expose. MCP allowlist
không phải execution permission; tool vẫn đi qua approval từng lần. Approval
scope có config fingerprint để người dùng nhận biết
config command/URL/allowlist đã thay đổi. Server stderr bị discard, call có
timeout và output cap.

Server built-in `src.mcp.servers.local_files` chỉ expose `read_file`. Policy
profile code-owned `builtin.local_files.v2` yêu cầu canonical MCP root bằng hoặc
là descendant của một root trong `READ_FILE_ROOTS`. Đường dẫn MCP phải là
relative, không được chứa thành phần `..`, đi qua denylist file nhạy cảm và giới
hạn 32 KB giống built-in tool. Filesystem root không được dùng làm permission
root cho MCP; configured root có path nhạy cảm cũng bị từ chối trước connect.

Runtime config và `MCPPolicyBinding` là immutable. Binding khóa policy
profile/revision, operation, root scope, filesystem device/inode, root
index/reference và config fingerprint. Manager tạo binding trước khi khởi chạy
subprocess; root ngoài allowlist bị từ chối mà không connect. Child nhận
canonical root cùng expected device/inode, xác minh identity khi khởi động, giữ
directory descriptor đã duyệt và mở từng relative path component bằng
descriptor-relative no-follow. Root hoặc parent component bị thay thành symlink
không chuyển quyền đọc sang target mới; platform thiếu primitive cần thiết sẽ
fail-closed. Tool annotations do server cung cấp chỉ là metadata; policy không
dùng chúng để bỏ qua approval.

Bootstrap chỉ auto-connect built-in server này khi executable là Python hiện
tại, module/argument khớp chính xác, root tuyệt đối tồn tại nhưng không phải
filesystem root, canonical root thuộc `READ_FILE_ROOTS` và config không truyền
environment tùy ý. Approval scope hiển thị
`READ_FILE_ROOTS[n](basename)/relative-path`, `root_ref` và config fingerprint;
absolute root không được đưa vào preview.

Manager đối chiếu binding với live connection và runtime config trước policy
decision/execution. Binding giả, stale hoặc mismatch bị fail-closed. Adapter
vẫn yêu cầu execution receipt `PRIVILEGED`, single-use từ một lượt tương tác
trước khi gọi MCP; built-in profile không được persistent `always allow`. File
config trên disk không được hot-reload; thay đổi chỉ có hiệu lực sau restart và
không sửa runtime snapshot đang hoạt động.

MCP adapter gắn `LOCAL_ONLY` trực tiếp lên mọi result, kể cả khi được gọi ngoài
agent loop; host không dựa riêng vào bước normalize sau execution. Generic MCP
permission framework chưa được coi là security boundary vì stdio subprocess
vẫn có quyền của OS user. Mọi stdio command, HTTP server hoặc MCP bên thứ ba
tiếp tục fail-closed trước connect cho tới khi có trust record code-owned riêng;
`enabled=true` không tự cấp quyền.

## HTTP và Telegram

- API chỉ được bind vào `localhost`, `127.0.0.1` hoặc `::1`; config hoặc CLI
  override non-loopback bị reject.
- API dữ liệu và approval mặc định bị tắt nếu chưa cấu hình `API_KEY`.
- API conversation có session ID opaque, TTL và giới hạn số session. Pending
  approval chỉ giải quyết được trong đúng session.
- API/dashboard mặc định `local_assistant`; dashboard khóa selector mode sau
  request đầu và yêu cầu tạo phiên mới để chuyển mode. Response chat công khai
  `session_mode` cùng `effective_classification`.
- Telegram bị tắt nếu chưa cấu hình allowlist
  `TELEGRAM_ALLOWED_USER_IDS`. Vì Telegram là kênh ngoài máy, agent chỉ nhận
  request qua `/public <yêu cầu>` và chạy `public_research`; text thông thường
  chỉ nhận cảnh báo, không được chuyển vào agent. Response hoặc approval-resume
  không còn classification `PUBLIC` sẽ bị giữ lại.
- Google Calendar tắt mặc định; OAuth/refresh không chạy trong bootstrap.
  `GET /calendar` luôn chỉ đọc storage local và không bootstrap Google client.
- Log không chứa notification body, task title, remote response body hoặc raw
  exception.
- Trace chỉ ghi allowlisted metadata như trace/run ID, tên event, tool, status,
  duration và exception class; không nhận prompt, arguments, output hay body.

## Provider failure

- Chat và embedding có timeout cho từng attempt, retry hữu hạn với exponential
  backoff và tắt retry ẩn của SDK.
- Chỉ timeout, connection, HTTP 408/409/429 và 5xx được retry.
- Không tự fallback từ Ollama sang cloud.
- Tool và scheduler execution cũng có timeout hữu hạn. Web search và calendar
  sync chạy ngoài event loop để không khóa toàn bộ agent.
- Embedding/memory retrieval lỗi sẽ làm context memory degraded nhưng không
  chặn chat cơ bản; lỗi provider trả thông báo an toàn kèm trace ID.

## Residual risks

- Hệ thống không tự phát hiện người dùng gắn nhãn sai. Nếu dữ liệu công
  ty/khách hàng bị đưa vào `public_research` hoặc `/public`, policy không thể
  khôi phục tính bí mật đã bị khai báo sai.
- Local stdio MCP vẫn có thể tự truy cập network theo quyền của process.
- Built-in `read_file` path-based và local search vẫn có race nếu file bị thay
  giữa kiểm tra và đọc. MCP `local_files` đã dùng bound directory descriptor và
  no-follow traversal, nhưng hard-link/bind-mount hoặc filesystem semantics đặc
  thù vẫn chưa có kernel-level sandbox.
- Search deadline/cancellation là cooperative; không thể ngắt một filesystem
  syscall đang treo. Chỉ cấu hình root local tin cậy, tránh network mount.
- SQLite và notes được bảo vệ bằng filesystem permission/`.gitignore`, chưa
  được mã hóa at rest.
- Scheduler có receipt approval v2 mang mode/classification public và
  at-most-once có chủ đích, chưa exactly-once/outbox. Receipt v1 cũ bị
  fail-closed và task tương ứng cần được duyệt/lên lịch lại.
- Replay guard cho write tool thông thường chỉ có hiệu lực trong một agent run;
  chưa có durable idempotency qua process restart hoặc giữa các session.
- Replay fingerprint không tự hiểu mọi tương đương ngữ nghĩa (Unicode, timezone,
  hoặc normalize riêng của service) nếu tool chưa khai báo replay hook phù hợp.
- Policy reload grant file trước evaluate/mutation và dùng atomic replace, nhưng
  chưa có OS-level lock cho hai process ghi đúng cùng thời điểm. Tránh chạy nhiều
  agent process dùng chung grant file.
- Telegram vẫn là integration tùy chọn và chưa được live-test trong Phase 1.
- File `.env` hiện tại cần permission `0600`; application không tự mở hoặc
  thay đổi nội dung file này.
- `constraints-dev.txt` mới là version snapshot base+dev cho Python 3.13,
  chưa có hashes/multi-platform lock, optional-extras lock hoặc security
  advisory scan.
