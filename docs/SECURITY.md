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
  bản mô tả dữ liệu và tác động bằng ngôn ngữ tự nhiên rồi xác nhận từng lần.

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

Pending action giữ hai lớp tách biệt: exact tool/arguments/scope/risk dùng để
revalidate và execute (runtime cùng authenticated machine API), và một
presentation snapshot plain-text cho con người. Dashboard, CLI và Telegram chỉ
render snapshot. Presenter không thể hạ risk do core xác định; presenter thiếu
cho tool/MCP mới làm UI fail-closed và chỉ cho từ chối. Telegram giữ opaque
action ID trong callback của nút, không in ID vào tin nhắn.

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
environment tùy ý. Approval UI chỉ hiện đường dẫn tương đối được yêu cầu;
root index/reference, policy revision, config fingerprint và absolute root
không được đưa vào phần hiển thị cho người dùng.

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

## Agent connector

Agent connector là extension point tùy chọn, mặc định không đăng ký connector
nào. Registry là exact allowlist và bị seal trước runtime; mỗi profile sinh một
tool `delegate_agent_<agent_id>` cố định, không cho model truyền target động và
không tham gia routing fallback.

Connector local chỉ chạy trong `local_assistant`, luôn trả `LOCAL_ONLY` và mỗi
lần gọi cần receipt `PRIVILEGED` tương tác. Connector remote chỉ xuất hiện
trong `public_research`, nhận dữ liệu `PUBLIC`, được đánh dấu `EXTERNAL` và cũng
chỉ cho approve từng lần. Gateway hard-deny `LOCAL_ONLY` → remote trước khi gọi
connector; approval không nới data boundary và connector không opt-in
persistent grant.

Request chỉ chứa task, ID tương quan, mode/classification và depth; không chứa
history, memory, credential, tool registry hay approval object của Agent chính.
Gateway là chi tiết nội bộ và từ chối lời gọi thiếu execution authorization
khớp exact tool/arguments. Mode/classification được lấy từ proof single-use,
không nhận từ caller; `approval_id` được consume nguyên tử trước egress và
không được hoàn lại khi timeout/lỗi. Depth nằm trong context do gateway sở hữu
nên nested call không thể reset bằng argument. Delegation có timeout/quota,
exception detail không đi vào model. Result bị gắn classification bảo thủ hơn
và tiếp tục được bọc thành `untrusted_data`; output Agent ngoài không phải
instruction hay quyền thực thi. Root Agent sở hữu lifecycle gateway, còn
session fork chỉ dùng chung.

Operation mode hiện bị khóa ở `ADVISORY`; connector chỉ được trả kết quả và
không được tự ghi, xóa, gửi hoặc mutation production. Contract này không
sandbox code hoặc credential riêng của connector, nên mỗi implementation cụ
thể vẫn cần security review và test trước khi đăng ký. Side effect của Agent
con về sau cần proposal/approval protocol riêng. Xem
[`docs/AGENT_CONNECTORS.md`](AGENT_CONNECTORS.md).

## HTTP và Telegram

- API chỉ được bind vào `localhost`, `127.0.0.1` hoặc `::1`; config hoặc CLI
  override non-loopback bị reject.
- API dữ liệu và approval mặc định bị tắt nếu chưa cấu hình `API_KEY`.
- API conversation có session ID opaque, TTL và giới hạn số session. Pending
  approval chỉ giải quyết được trong đúng session.
- API/dashboard mặc định `local_assistant`; dashboard khóa selector mode sau
  request đầu và yêu cầu tạo phiên mới để chuyển mode. Response chat công khai
  `session_mode` cùng `effective_classification`.
- Dashboard không nhúng `API_KEY` từ server vào HTML. Sau khi người dùng nhập,
  key chỉ được giữ trong `sessionStorage` của tab để dùng cho `X-API-Key`; key
  sai bị xóa khỏi storage và polling endpoint bảo vệ bị dừng. Cơ chế này tiện
  cho máy local một người dùng nhưng key vẫn có thể được xem bởi JavaScript
  cùng origin hoặc DevTools, nên dashboard không được nạp script bên thứ ba.
- Telegram bị tắt nếu chưa cấu hình allowlist
  `TELEGRAM_ALLOWED_USER_IDS`. Vì Telegram là kênh ngoài máy, agent chỉ nhận
  request qua `/public <yêu cầu>` và chạy `public_research`; text thông thường
  chỉ nhận cảnh báo, không được chuyển vào agent. Response hoặc approval-resume
  không còn classification `PUBLIC` sẽ bị giữ lại. Pending approval công khai
  dùng nút tiếng Việt; opaque action ID chỉ nằm trong callback đã kiểm tra.
- Google Calendar tắt mặc định; OAuth/refresh không chạy trong bootstrap.
  `GET /calendar` luôn chỉ đọc storage local và không bootstrap Google client.
- Log không chứa notification body, task title, remote response body hoặc raw
  exception.
- Trace chỉ ghi allowlisted metadata như trace/run ID, tên event, tool, status,
  duration và exception class; không nhận prompt, arguments, output hay body.
- Archive/restore/reminder của todo là `LOCAL_WRITE` và cần approval tương tác.
  Xóa todo là `DESTRUCTIVE`, không hỗ trợ persistent approval và chỉ thực thi
  đúng một ID ở bất kỳ trạng thái nào. Reminder metadata được xóa trong cùng
  transaction. Nút dashboard gửi lệnh qua chat thay vì gọi mutation endpoint
  trực tiếp; `delete_completed_todo` cũ vẫn giữ contract completed/archived.
- Xóa note, memory, sự kiện local và lịch sử scheduled task đều là
  `DESTRUCTIVE`, chỉ cho `Approve once`. Hủy scheduled task cũng là destructive
  nhưng chỉ chuyển `pending`/`running`/`blocked` sang `cancelled`; hard-delete
  chỉ nhận `cancelled`/`completed`/`failed`. Tool phá hủy opt-out khỏi routing
  fallback và chỉ được quảng bá khi lệnh/ý định tương ứng rõ ràng.
- Xóa note kiểm tra containment trong `NOTES_DIR`, từ chối symlink, hardlink và
  file không thường; file được rename sang tombstone trước khi xóa metadata và
  được rollback nếu bước database lỗi. Xóa thành công không thể khôi phục nếu
  không có backup tạo trước đó.
- Browser reminder chỉ đọc `remind_at`, lưu receipt đã giao/đã xem trong
  localStorage của browser và không gửi nội dung ra ngoài. Nó chỉ phát khi
  dashboard đang mở; đây không phải background OS scheduler. Desktop
  notification mặc định không đưa title/description của todo lên lock screen.
- Daily Focus, check-in, đóng ngày và báo cáo tuần/tháng chỉ dùng
  `localStorage` versioned trong browser. Các module này không gọi LLM, API,
  network hoặc Notification và render chuỗi bằng `textContent`. Chỉ click rõ
  ràng **Yêu cầu hoàn thành Todo** mới gửi lệnh `complete_todo #ID` qua chat;
  lệnh không chứa title/reflection và vẫn đi qua approval. Check-in không bao
  giờ tự đổi trạng thái Todo.
- Reflection và bước tiếp theo không được đưa vào trace/log/model. Dữ liệu
  Daily Focus chưa mã hóa, không thuộc SQLite/`.tlbackup`, nên browser profile
  và FileVault vẫn là boundary bảo vệ at-rest. Xóa site data sẽ xóa dữ liệu
  này.
- Các lệnh Todo và action xóa/hủy resource có grammar deterministic cho đúng
  một ID. Schema gửi model khóa ID (và `remind_at` khi cần) thành hằng số; nếu
  thiếu ID, thiếu múi giờ hoặc có nhiều action, tool bị ẩn và fail closed.

## Backup và restore

Backup/restore chỉ có ở maintenance CLI, không được đăng ký thành Agent tool,
MCP tool hoặc HTTP API. Format v1 mã hóa AES-256-GCM với Scrypt và chỉ allowlist
SQLite snapshot cùng note Markdown được DB tham chiếu. CLI vẫn nạp application
settings theo cơ chế cấu hình bình thường để resolve storage path; backup
service không scan/copy `.env`. OAuth credential/token, MCP config, approval
grants, scheduler receipts và nội dung `.env` không được đưa vào archive.

Restore yêu cầu operator xác nhận app/scheduler đã dừng và cung cấp chính xác
snapshot ID đã verify. Toàn bộ archive được preflight trước mutation; target có
dữ liệu sẽ được backup tự động trước restore. Note path được rewrite theo
`NOTES_DIR`; scheduled task `pending`/`running` thành `blocked`, receipt hiện
tại được quarantine và phải có approval mới nếu muốn lên lịch lại. Approval
grant và credential hiện tại không bị restore ghi đè.

Chi tiết format, runbook, rollback và giới hạn:
[`docs/BACKUP_RESTORE.md`](BACKUP_RESTORE.md).

## Morning Briefing local

Morning Briefing là job code-owned, deterministic và không phải Agent tool,
MCP tool hoặc scheduler public. CLI nhận data directory, timezone và cutoff
qua arguments tuyệt đối; không gọi `get_settings()`, không đọc `.env` và không
khởi động Agent/Ollama/Google/Telegram/network.

Notification Center chỉ nhận aggregate `{event_count, upcoming_count,
next_event_time}`. Event title, description, location và nội dung khách hàng
không thể đi qua notifier interface. AppleScript là source tĩnh; title/body
được truyền bằng argv riêng với `shell=False`, stdout/stderr bị bỏ và lỗi chỉ
trả code/message cố định.

Snapshot chi tiết loại description nhưng giữ title/time/location trong SQLite
local để dashboard hiển thị. `GET /morning-briefings` yêu cầu API key và chỉ
phục vụ trên loopback. Dashboard render mọi trường dữ liệu bằng safe text DOM.

Atomic unique key `(local_date, timezone)` tạo semantics at-most-once. Crash sau
claim có thể làm mất notification trong ngày nhưng không tự replay side effect;
snapshot vẫn tồn tại local. LaunchAgent không chứa secret/environment variable.
Cài, kích hoạt, tắt hoặc xóa LaunchAgent là thay đổi OS ngoài repository và cần
operator xác nhận riêng.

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
- SQLite và notes đang dùng trực tiếp được bảo vệ bằng filesystem
  permission/`.gitignore`, chưa được mã hóa at rest. Archive backup được mã hóa
  nhưng không thay thế full-disk encryption.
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
- Backup/restore maintenance lock chỉ phối hợp giữa các maintenance command;
  app process hiện không giữ cùng OS lock. Vì notes và SQLite không có
  transaction chung, operator vẫn phải dừng mọi runtime trước khi backup hoặc
  restore. Power loss đúng lúc swap qua nhiều filesystem cần dùng pre-restore
  archive để phục hồi thủ công.
- Telegram vẫn là integration tùy chọn và chưa được live-test trong Phase 1.
- File `.env` hiện tại cần permission `0600`; application không tự mở hoặc
  thay đổi nội dung file này.
- `constraints-dev.txt` mới là version snapshot base+dev cho Python 3.13,
  chưa có hashes/multi-platform lock, optional-extras lock hoặc security
  advisory scan.
