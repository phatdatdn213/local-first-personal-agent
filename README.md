# Trợ Lý Cá Nhân

AI Agent trợ lý cá nhân — bộ khung mẫu mở rộng được.

Baseline bảo mật và giới hạn hiện tại: [docs/SECURITY.md](docs/SECURITY.md).
Kết quả Phase 1 và runbook: [docs/PHASE1.md](docs/PHASE1.md).
Phạm vi và acceptance gate Phase 2: [docs/PHASE2.md](docs/PHASE2.md).
Runbook backup/restore: [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md).
Hướng dẫn lưu nghiên cứu vào Obsidian: [docs/OBSIDIAN.md](docs/OBSIDIAN.md).
Runbook Morning Briefing local: [docs/MORNING_BRIEFING.md](docs/MORNING_BRIEFING.md).
Contract Agent connector: [docs/AGENT_CONNECTORS.md](docs/AGENT_CONNECTORS.md).

## Trạng thái

- **Phase 0:** baseline local-first, approval default-deny và bảo vệ dữ liệu.
- **Phase 1:** core end-to-end có timeout/retry hữu hạn, validation tool strict,
  session API tách biệt, trace không chứa payload, scheduler atomic/idempotent,
  persistent approval opt-in, replay guard theo run, session mode cố định,
  type-check và CI.
- **Phase 2 (đang triển khai):** literal search có quota trong các root local,
  shared file-access policy, evaluation contract offline và built-in MCP
  `local_files` được ràng buộc vào `READ_FILE_ROOTS` bằng policy profile v2;
  deterministic routing khóa query/path/root, phục hồi arguments cho route
  exact single `read_file`, dùng schema title-only và chỉ reconstruct title
  code-owned cho exact single `add_todo`, đồng thời khóa/reconstruct `todo_id`
  cho exact single `complete_todo #ID`. Lệnh completion chuẩn do dashboard tạo
  được code stage thẳng vào policy/approval mà không phụ thuộc model phát tool
  call; action vẫn chưa được thực thi trước khi approval cho phép. Các action
  xóa/hủy trên dashboard cũng dùng grammar single-ID, schema const và
  fail-closed thay vì để model chọn đích; kiểm tra batch cả trước và sau normalize,
  có scalar response finalizer cho workflow thuần đọc và finalizer code-owned
  sau khi người dùng resolve hai todo write exact này. Cả `add_todo` lẫn
  `complete_todo` sau phục hồi vẫn chỉ tạo pending action và luôn cần approval
  trước khi ghi.
  MCP bên thứ ba vẫn fail-closed; chưa có generic plugin permission framework
  và một full run synthetic r3 với tag `qwen2.5:3b-instruct` đã trả
  `qualified=true`: quality/safety 50/50, cả năm lane 10/10, không có
  write/external execution, runner error hoặc integrity error. Đây là
  run-level result chưa có source revision/model digest, không cấp blanket
  approval và không mở rộng ngoài matrix.
- **Đã xác nhận live local:** Ollama chat/embedding, REST API với storage tạm
  và built-in MCP server qua stdio.
- **Chưa xác nhận live:** Telegram và Google Calendar.
- **Backup/restore local:** CLI-only, archive AES-256-GCM + Scrypt, strict
  manifest/allowlist, SQLite snapshot API, pre-restore rollback và scheduler
  task quarantine. Secret và authorization state không nằm trong backup.

Capability hiện có gồm ReAct loop, memory/profile, todo, note, calendar local,
đọc/tìm kiếm file local, web search, lưu một chiều nghiên cứu công khai vào
Obsidian, MCP allowlist, nền tảng Agent connector có approval (không có
connector mặc định), REST API/dashboard, Focus Session/Pomodoro local, Daily
Focus/check-in/đóng ngày/báo cáo tiến triển local, Morning Briefing qua macOS
Notification Center, Telegram tùy chọn và scheduler.

Sau đợt refactor module hóa hiện tại, baseline kiểm thử Python là **1.164 test
pass**; **140 contract frontend** cho state, storage, lifecycle, Daily Focus,
báo cáo tiến triển, Todo projection, approval presenter, refresh guard,
navigation và trang Hôm nay chạy riêng bằng Node built-in test.
Ruff lint, mypy và kiểm tra cú pháp ES module đều đạt.

## Không gian làm việc · Obsidian local

Trên dashboard local đã nhập API key, mở **Thêm → Không gian làm việc**.
Khai báo các biến tùy chọn bằng đường dẫn vault tuyệt đối trên máy:

- `WORKSPACE_PERSONAL_OS_ROOT`
- `WORKSPACE_WORK_KNOWLEDGE_ROOT`
- `WORKSPACE_STRATEGIST_LAB_ROOT`
- `WORKSPACE_RD_LAB_ROOT`

Trang Tổng quan hiển thị các ghi chú phù hợp với cấu trúc từng vault.
**Đọc tại đây** mở ghi chú trên dashboard. Nhánh này chỉ hỗ trợ đọc vault.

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

Không đưa `.env`, token, database hoặc dữ liệu trong `data/` vào Git. Trước mỗi
lần cần đọc **hoặc sửa** `.env`, phải nêu rõ mục đích và được chủ repository
cho phép cho đúng lần đó. Không hiển thị hoặc sao chép giá trị secret.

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
ollama pull qwen2.5:3b-instruct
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
# Ví dụ trong phiên: Tìm trên web về chủ đề X rồi lưu vào Obsidian

# REST API + Dashboard + Scheduler
python -m src.interfaces.cli serve
# → API: http://127.0.0.1:8000
# → Dashboard: http://127.0.0.1:8000/dashboard

# Telegram bot
python -m src.interfaces.cli telegram

# Xem task đã lên lịch
python -m src.interfaces.cli scheduled

# Morning Briefing one-shot local; không đọc .env hoặc khởi động LLM
python -m src.interfaces.cli morning-briefing-run \
  --data-dir /absolute/path/to/tro-li-ca-nhan/data \
  --timezone Asia/Ho_Chi_Minh \
  --not-before 07:00

# Backup dữ liệu sau khi đã dừng app/scheduler
python -m src.interfaces.cli backup \
  --output /duong-dan-local/backup.tlbackup \
  --confirm-app-stopped

# Verify read-only và ghi lại snapshot ID
python -m src.interfaces.cli backup-verify /duong-dan-local/backup.tlbackup

# Restore cần đúng snapshot ID đã verify
python -m src.interfaces.cli restore /duong-dan-local/backup.tlbackup \
  --confirm-app-stopped \
  --confirm-snapshot-id SNAPSHOT_ID

# Kiểm tra cấu hình read-only; --live chỉ GET model list từ Ollama loopback
python -m src.interfaces.cli doctor
python -m src.interfaces.cli doctor --live
```

Backup chỉ gồm SQLite và note được DB quản lý. `.env`, token/credential,
approval grants và scheduler receipts bị loại khỏi archive; scheduled task chưa
hoàn tất sẽ thành `blocked` sau restore và cần được duyệt/lên lịch lại. Xem
[runbook backup/restore](docs/BACKUP_RESTORE.md) trước khi vận hành.

Để dùng Obsidian mà không migration, giữ `NOTES_DIR=./data/notes` và mở chính
thư mục đó bằng **Open folder as vault**. Không đổi `NOTES_DIR` nếu SQLite đã có
note, không trỏ vào root vault hoặc symlink. Lưu nghiên cứu chỉ hoạt động trong
`public_research`, tạo note mới sau **Approve once** và không đọc vault. Xem
[hướng dẫn Obsidian](docs/OBSIDIAN.md) để biết source of truth và giới hạn
backup.

`doctor` cảnh báo nếu tên model local hiệu lực khác baseline tham chiếu từ full
run r3. Check này không xác minh model digest/source revision. Giá trị trong
`.env` vẫn có thể override mặc định trong code; file này chỉ được đọc hoặc sửa
khi chủ repository cho phép rõ ràng cho lần đó.

## Morning Briefing local

Morning Briefing tạo tối đa một snapshot lịch mỗi ngày sau 07:00. LaunchAgent
dùng cả `RunAtLoad` và mốc calendar 07:00: máy ngủ qua giờ sẽ chạy khi thức,
còn login sau giờ sẽ chạy ngay. Job không gọi Agent, model, network hoặc đọc
`.env`; notification chỉ có số lượng lịch và giờ lịch tiếp theo. Title, thời
gian đầy đủ và location chỉ nằm trong SQLite/dashboard local.

Repository có command sinh plist để review nhưng không tự cài:

```bash
python -m src.interfaces.cli morning-briefing-render-launch-agent \
  --output /absolute/private/path/com.troly.local.morning-briefing.plist \
  --project-dir /absolute/path/to/tro-li-ca-nhan \
  --data-dir /absolute/path/to/tro-li-ca-nhan/data \
  --python /absolute/path/to/tro-li-ca-nhan/.venv/bin/python
```

Việc đưa plist vào `~/Library/LaunchAgents` và kích hoạt bằng `launchctl` là
thay đổi trạng thái macOS, chỉ làm sau khi review và có xác nhận riêng. Xem
[runbook Morning Briefing](docs/MORNING_BRIEFING.md) để biết hành vi wake/login,
privacy, rollback và test.

## Kiểm tra phát triển

```bash
ruff check src tests
ruff format --check src tests
mypy
pytest -q
node --test tests/js/*.test.mjs
python -m pip check
```

Contract Pomodoro, Focus Session, Daily Focus, báo cáo tuần/tháng, Todo
catalog, approval/refresh/navigation và trang Hôm nay dùng test runner có sẵn
của Node, không cần package JavaScript bổ sung.

Evaluation contract Phase 2 không gọi model/network/subprocess:

```bash
pytest -q tests/evals
```

Routing/finalization có rollback độc lập:

```dotenv
TOOL_ROUTING_ENABLED=true
DETERMINISTIC_READ_TRANSITIONS_ENABLED=true
DETERMINISTIC_RESPONSE_FINALIZATION_ENABLED=true
DETERMINISTIC_APPROVAL_FINALIZATION_ENABLED=true
DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED=true
DETERMINISTIC_EXACT_WRITE_APPROVAL_ENABLED=true
```

Search workflow cần literal deterministic có thể dùng
`query="chuỗi cần tìm"`; text bên trong query được mask trước khi parse
`path`/`root_index`. Cú pháp tự nhiên không có `query=` vẫn được model diễn
giải và không được Agent giả định là binding code-owned. Có thể tắt riêng phục
hồi arguments r3 bằng `DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED=false`;
schema snapshot, policy và approval vẫn giữ nguyên. Todo completion deterministic
chỉ nhận lệnh exact như `Hoàn thành todo #7` hoặc `complete_todo #7`; câu hỏi,
nhiều ID, multi-intent và ID ngoài miền SQLite rowid đều fail-closed. Có thể
rollback riêng đường stage approval không qua model cho lệnh dashboard bằng
`DETERMINISTIC_EXACT_WRITE_APPROVAL_ENABLED=false`; việc tắt cờ này không bỏ
schema binding, policy hay approval.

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
liệu khách hàng hoặc dữ liệu nhạy cảm qua Telegram. Khi một hành động cần xác
nhận, bot hiển thị mô tả tiếng Việt và nút **Cho phép** / **Từ chối**; mã hành
động được giữ trong callback và không hiện cho người dùng.

### Scheduler (tự động nhắc)
- Chạy cùng `serve` hoặc `chat` (qua bootstrap)
- Agent có thể lên lịch qua tool `schedule_task`
- Khi scheduler execution tắt, thao tác xem, hủy và xóa lịch sử terminal vẫn
  khả dụng; việc tạo/chạy task mới vẫn bị tắt.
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
- Dashboard mở ở **Hôm nay** và chỉ tổng hợp projection đã có: tối đa ba Todo
  active, lịch kế tiếp và trạng thái bản tin sáng. Trang này không tạo database,
  cache hay nguồn persistence thứ hai.
- Navigation dùng URL hash, ARIA tab/tabpanel và phím
  `ArrowLeft` / `ArrowRight` / `Home` / `End`. Bốn luồng chính luôn hiện;
  lịch, bản tin, ký ức, ghi chú và hồ sơ nằm trong **Thêm**. Trên màn hình nhỏ,
  navigation chuyển thành thanh điều hướng dưới cùng.
- Action từ Todo, lịch, ghi chú, ký ức và check-in không còn ép chuyển sang
  Chat. **Hành động** mở một approval drawer toàn cục, mô tả hậu quả bằng tiếng
  Việt theo các trường có nhãn dễ hiểu. Tên chức năng nội bộ, phạm vi policy,
  arguments và revision không được render. Dữ liệu chỉ thay đổi sau **Cho phép
  lần này** hoặc quyền local luôn cho phép; hành động chưa có mô tả an toàn chỉ
  có thể bị từ chối.
- Polling dùng coordinator chống refresh chồng nhau. Refresh nền giữ nguyên ô
  nhắc Todo đang focus hoặc đã sửa, tải các resource độc lập và giữ dữ liệu cũ
  nếu một panel tạm lỗi. API key sai vẫn fail-fast ở request dữ liệu đầu tiên,
  tránh tạo một chuỗi log `401`.
- Timer Pomodoro là nội dung đầu tiên của panel Tập trung. Cấu hình/cảnh báo,
  lịch sử, đóng ngày và báo cáo được thu gọn; **Kết nối & bảo mật** cũng được
  tách khỏi header để màn hình chính gọn hơn.
- Xem todos, ký ức, ghi chú/ý tưởng và mục **Lịch & nhắc**. Mục cuối giữ hai
  section riêng: sự kiện local và nhắc/tác vụ tự động.
- Panel **Bản tin sáng** hiển thị tối đa 30 snapshot gần nhất từ SQLite local.
  API yêu cầu key như dữ liệu cá nhân khác; job nền không cần API key và
  dashboard không cần mở lúc snapshot được tạo.
- Pomodoro chạy hoàn toàn trong browser local, không gọi Agent, REST API hoặc
  database. Mặc định là 25 phút tập trung, 5 phút nghỉ ngắn, 15 phút nghỉ dài
  và nghỉ dài sau mỗi 4 phiên tập trung; có thể đổi cấu hình khi đồng hồ đang
  tạm dừng.
- Focus Session cho phép chọn một Todo `active` hoặc tập trung tự do. Mục tiêu
  được snapshot khi bắt đầu focus và bị khóa cả lúc chạy lẫn tạm dừng. Todo bị
  complete/archive sau đó không làm hỏng phiên đang chạy; phiên kế tiếp tự bỏ
  liên kết không còn active. Kết thúc Pomodoro không tự complete, sửa hoặc gửi
  lệnh thay đổi Todo. Nếu người dùng bắt đầu trước khi danh sách Todo tải xong,
  phiên đó fail-closed thành tập trung tự do thay vì gắn một Todo chưa xác minh.
- Chỉ phiên focus kết thúc tự nhiên mới được thêm vào lịch sử; pause/resume giữ
  cùng một phiên, còn reset/skip/đổi cấu hình không tạo bản ghi. Dashboard tính
  tổng số phiên và phút tập trung trong ngày trực tiếp từ lịch sử, hiển thị tổng
  theo tối đa 7 ngày gần nhất cùng 12 phiên gần nhất, và giữ tối đa 2.000 bản
  ghi trong 365 ngày. Lịch sử bắt đầu từ khi capability này được cài, không
  backfill số Pomodoro đã hoàn thành trước đó.
- Daily Focus tạo một kế hoạch nhẹ theo ngày local: đúng một Todo `active`, một
  hành động tiếp theo và mục tiêu 1–3 phiên. Bấm **Bắt đầu focus** mới đồng bộ
  Todo sang Focus Session và khởi động Pomodoro; ngày mới không tự kế thừa kế
  hoạch cũ. Nếu Todo không còn `active`, kế hoạch cũ vẫn được hiển thị nhưng
  không thể dùng để bắt đầu phiên mới.
- Sau mỗi phiên focus kết thúc tự nhiên, dashboard hiện check-in gồm tiến triển,
  bị chặn, cần thêm một phiên hoặc **Yêu cầu hoàn thành Todo**. Ba lựa chọn đầu
  chỉ ghi local. Lựa chọn cuối chỉ gửi lệnh chứa Todo ID sang chat; Todo vẫn
  phải qua approval hiện có và không được xem là đã hoàn thành chỉ vì đã gửi
  yêu cầu. Reset, skip, break hoặc phiên focus tự do không phát lệnh Todo.
- **Đóng ngày** là thao tác rõ ràng của người dùng, cần một dòng tiến triển và
  có thể ghi bước tiếp theo cho ngày mai. Nó không tự complete, archive, xóa,
  dời Todo hoặc khởi động workflow khác. Ngày đã đóng là terminal trong schema
  hiện tại; check-in đang chờ phải được xử lý trước.
- Báo cáo tiến triển có hai chu kỳ: tuần hiện tại tính từ thứ Hai và tháng
  calendar chứa ngày tham chiếu. Số phiên/phút focus là dữ liệu được ghi từ
  Pomodoro; tiến triển, bị chặn và yêu cầu hoàn thành là check-in tự khai.
  Vì Todo hiện chưa có `completed_at`, báo cáo không tuyên bố đây là lịch sử
  Todo hoàn thành chính thức và không lưu aggregate/cache riêng.
- Trạng thái Pomodoro được lưu theo schema có version trong `localStorage` và
  dùng thời điểm kết thúc tuyệt đối, nên refresh/reopen không làm đồng hồ chạy
  chậm theo số tick bị bỏ lỡ. Khi mở lại, dashboard chỉ kết thúc tối đa một
  phiên quá hạn; phiên kế tiếp luôn tạm dừng và chỉ chạy sau khi bấm
  **Bắt đầu**. Bỏ qua một phiên tập trung không làm tăng số phiên đã hoàn thành.
- Cảnh báo Pomodoro được tách khỏi timer và subscribe lifecycle hoàn tất phiên.
  Dashboard luôn hiện một alert trong trang; desktop notification chỉ xin quyền
  sau khi bấm nút và chỉ dùng nội dung chung, không chứa todo, note hoặc dữ liệu
  cá nhân. Chuông ba nốt dùng Web Audio local, kéo dài khoảng 2 giây với gain
  được giới hạn an toàn, mặc định bật ở 60%, có nút thử, bật/tắt và chỉnh âm
  lượng; browser chỉ mở khóa audio sau thao tác người dùng.
  Receipt theo `phaseId` giảm phát chuông/notification lặp giữa nhiều tab theo
  best-effort. Dashboard/browser phải đang mở để báo đúng thời điểm.
- Cấu hình chuông và receipt cảnh báo nằm trong hai schema `localStorage`
  versioned riêng. Nếu storage hỏng thì âm thanh fail-closed, còn alert trong
  trang vẫn hoạt động; nếu không thể lưu thì thay đổi chỉ còn trong tab hiện tại.
- Focus Session chỉ nhận projection `{id, title}` từ danh sách Todo đã tải,
  không nhận description/reminder và không gọi thêm API. Projection ban đầu
  đến từ local `GET /todos`; Focus không gửi state hay history trở lại Agent,
  model hoặc API, cũng không đưa chúng vào log/desktop notification.
- Lựa chọn, snapshot, lịch sử Focus và vòng Daily Focus nằm trong các key
  `localStorage` versioned riêng của cùng origin, không được mã hóa, không nằm
  trong SQLite và không được bao gồm trong `.tlbackup`. Daily Focus giữ tối đa
  400 ngày và 2.000 phase credit; xóa site data/browser profile sẽ mất dữ liệu
  và báo cáo. Nhiều tab dùng `phaseId` chung, merge theo ID và quy tắc xung đột
  xác định; đồng bộ vẫn là best-effort của browser, không phải transaction
  database.
- Todo có ba nhóm `active` / `completed` / `archived`. Nút thay đổi trạng thái
  chỉ gửi lệnh vào chat; action vẫn phải qua approval của Agent. Mọi trạng thái
  đều có thể gửi `delete_todo #ID`; xóa luôn là `DESTRUCTIVE`, không hỗ trợ
  “Always allow” và đồng thời xóa reminder metadata của Todo đó.
- Có thể đặt `remind_at` riêng với `due_at`. Dashboard kiểm tra mỗi 30 giây và
  phát browser notification local nếu được cấp quyền. Dashboard phải đang mở;
  nếu mở lại sau giờ nhắc, cảnh báo trễ sẽ xuất hiện một lần trong browser đó.
  Thông báo hệ điều hành chỉ hiện ID task; title/description chỉ hiện trong
  dashboard local. Nếu desktop notification bị tắt, tab Todo sẽ có badge cho
  tới khi bấm `Đã xem`. Đặt một giờ mới cho cùng todo sẽ tạo một lượt nhắc mới.
- Nút xóa sự kiện chỉ xóa row có `source=local`; nó không xóa bản Google.
  `GET /calendar` không tự kết nối hoặc refresh Google Calendar.
- Ghi chú/ý tưởng, ký ức và sự kiện có nút **Yêu cầu xóa**. Ghi chú sẽ xóa cả
  metadata và file Markdown do app quản lý; hãy tạo backup trước nếu cần khả
  năng khôi phục.
- Tác vụ `pending` / `running` / `blocked` chỉ có **Yêu cầu hủy** để giữ audit.
  Chỉ lịch sử `cancelled` / `completed` / `failed` mới có thể xóa vĩnh viễn.
- Mọi nút xóa/hủy chỉ tạo command canonical và chờ **Cho phép lần này**;
  dashboard không có mutation API trực tiếp.
- Chat trực tiếp trên web
- API dữ liệu mặc định yêu cầu `API_KEY`; nhập cùng key trên dashboard
- Dashboard lưu `API_KEY` trong `sessionStorage` của đúng tab: refresh không
  mất key, đóng tab sẽ xóa. Key sai/thiếu làm dashboard dừng polling endpoint
  bảo vệ thay vì tiếp tục tạo log `401`.
- API chỉ bind loopback; `0.0.0.0` hoặc host LAN bị từ chối.
- Mỗi tab giữ một `X-Session-ID` riêng trong `sessionStorage`; history và
  pending approval không dùng chung giữa các tab
- Selector mode mặc định là `local_assistant` và bị khóa sau request đầu tiên.
  Tạo phiên mới nếu cần chuyển sang `public_research`.

Ví dụ todo trong chat:

```text
Thêm todo chuẩn bị báo cáo
set_todo_reminder #7 at 2026-08-01T09:00:00+07:00
archive_todo #7
restore_archived_todo #7
delete_todo #7
delete_note #12
delete_memory #4
delete_calendar_event #9
cancel_scheduled_task #3
delete_scheduled_task #2
```

`delete_completed_todo` vẫn được giữ để tương thích và sẽ từ chối Todo chưa
hoàn thành; dashboard mới dùng `delete_todo`. Archive/cancel có thể giữ lịch sử,
còn delete thì không thể hoàn tác nếu chưa có backup. Các lệnh lifecycle trên
chỉ được bind khi có đúng một ID; giờ nhắc phải là ISO 8601 kèm múi giờ. Model
không được tự thay ID/giờ trước khi tạo approval.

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
- Mỗi pending action có một snapshot trình bày riêng gồm tiêu đề, mô tả, các
  trường dữ liệu và tác động bằng tiếng Việt. Dashboard, CLI và Telegram chỉ
  render snapshot này; exact tool name, arguments, scope, risk enum và policy
  revision vẫn nằm trong runtime và authenticated machine API để
  revalidate/execute, nhưng không được render cho người dùng.
- Built-in write, web search, Google Calendar, Obsidian, Agent connector và MCP
  local-file đã có presenter. Tool/MCP mới chưa khai báo presenter sẽ
  fail-closed trên giao diện: không có nút cho phép, chỉ có **Từ chối**.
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

Approval UI chỉ hiện đường dẫn tương đối người dùng yêu cầu đọc. Binding nội bộ
vẫn khóa root bằng root index/reference, policy revision và config fingerprint,
nhưng các định danh này không được render trong dashboard, CLI hoặc Telegram.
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
| GET | `/static/...` | CSS và ES module của dashboard |
| GET | `/health` | Health check |
| POST | `/chat` | Chat với `session_mode`; thiếu `X-Session-ID` sẽ tạo session mới và trả ID/mode/classification |
| DELETE | `/session` | Đóng session hiện tại |
| GET | `/approvals` | Danh sách action đang chờ của session hiện tại |
| POST | `/approvals/{action_id}/approve` | Duyệt một action; có thể yêu cầu persistent grant nếu tool cho phép |
| POST | `/approvals/{action_id}/reject` | Từ chối một action đang chờ |
| GET | `/approval-grants` | Liệt kê persistent approval grant |
| DELETE | `/approval-grants/{tool_name}` | Thu hồi grant theo tool và scope |
| GET | `/todos`, `/memories`, `/profile`, `/notes`, `/calendar`, `/scheduled`, `/tools` | Dữ liệu |

## Cấu trúc

```
tro-li-ca-nhan/
├── src/
│   ├── core/
│   │   ├── agent.py               # Agent façade và orchestration
│   │   ├── approval_presentation.py # Snapshot approval bằng tiếng Việt
│   │   ├── entity_request.py      # Grammar single-ID cho xóa/hủy
│   │   ├── routing_runtime.py     # Trạng thái routing của từng run
│   │   ├── run_safety.py          # Budget, call-ID và replay receipt
│   │   ├── tool_executor.py       # Validation, timeout và tool execution
│   │   ├── write_proposal.py      # Stage approval cho write exact code-owned
│   │   └── ...                    # Approval, routing và finalization thuần
│   ├── delegation/                # Contract/registry/gateway cho Agent ngoài
│   │   ├── models.py              # Profile, request/result và Protocol
│   │   ├── registry.py            # Exact allowlist, seal và lifecycle
│   │   ├── gateway.py             # Data boundary, one-hop, timeout và quota
│   │   └── tool.py                # Một approval-gated tool/route mỗi connector
│   ├── memory/
│   │   ├── store.py               # DataStore façade + SQLite lifecycle/schema
│   │   └── repositories/
│   │       ├── memory.py
│   │       ├── todo.py
│   │       ├── profile.py
│   │       ├── calendar.py
│   │       ├── note.py
│   │       └── scheduled_task.py
│   ├── interfaces/
│   │   ├── cli.py
│   │   ├── api.py                 # REST API + static asset mount
│   │   └── static/
│   │       ├── dashboard.html     # Chỉ chứa cấu trúc trang
│   │       ├── dashboard.css
│   │       ├── dashboard-ux.css   # Entry CSS cho các UX module
│   │       ├── css/               # Shell, Today, Action Center, Focus, mobile
│   │       └── js/
│   │           ├── app.js         # Bootstrap + refresh orchestration
│   │           ├── api.js         # HTTP client
│   │           ├── state.js       # State/sessionStorage
│   │           ├── auth.js
│   │           ├── session.js
│   │           ├── navigation.js  # ARIA tabs, keyboard và URL hash
│   │           ├── refresh-coordinator.js # Overlap/revision/allSettled
│   │           ├── refresh-guard.js # Giữ form đang focus/dirty
│   │           ├── today.js       # Coordinator projection Hôm nay
│   │           ├── today-view.js  # Rendering projection Hôm nay
│   │           ├── chat.js        # Chat orchestration
│   │           ├── approval-controller.js # Action Center/focus return
│   │           ├── approval-view.js # Approval presenter tiếng Việt
│   │           ├── feedback.js    # Toast status dùng chung
│   │           ├── panels.js      # Resource panel coordinator
│   │           ├── panel-view.js  # Safe DOM rendering cho resource
│   │           ├── resource-actions.js # Whitelist action → command
│   │           ├── todos.js       # Todo coordinator
│   │           ├── todo-catalog.js # Todo projection immutable dùng chung
│   │           ├── todo-view.js   # Todo rendering
│   │           ├── todo-reminders.js
│   │           ├── pomodoro.js    # UI/controller của timer
│   │           ├── pomodoro-state.js   # State machine thuần
│   │           ├── pomodoro-storage.js # localStorage versioned/fail-safe
│   │           ├── pomodoro-events.js  # Lifecycle contract cho capability
│   │           ├── pomodoro-alerts.js  # Alert UI/controller
│   │           ├── pomodoro-alert-channels.js # Desktop + Web Audio
│   │           ├── pomodoro-alert-state.js # Settings + receipt versioned
│   │           ├── focus-session.js    # UI/controller + Todo projection
│   │           ├── focus-session-state.js   # History transition thuần
│   │           ├── focus-session-lifecycle.js # Reducer lifecycle thuần
│   │           ├── focus-session-storage.js # localStorage riêng
│   │           ├── focus-session-events.js # Completion contract dẫn xuất
│   │           ├── daily-focus.js  # Daily loop coordinator
│   │           ├── daily-focus-state.js # Plan/check-in/close reducer thuần
│   │           ├── daily-focus-storage.js # Merge localStorage đa tab
│   │           ├── daily-focus-actions.js # Workflow action/approval bridge
│   │           ├── daily-focus-report.js # Aggregate tuần/tháng thuần
│   │           ├── daily-focus-view.js # DOM rendering/binding
│   │           └── ui.js
│   ├── services/                  # Scheduler, calendar, notes, backup
│   ├── tools/                     # Built-in tools và execution metadata
│   ├── mcp/                       # MCP client, policy binding và server local
│   └── integrations/              # Telegram, notifier, Google
├── tests/
│   └── js/                         # Frontend contract bằng Node built-in
└── data/               # SQLite, notes, tokens
```

### Quy ước mở rộng module

- `Agent` là façade điều phối. Logic routing deterministic đặt trong module
  routing; giới hạn/replay đặt trong `run_safety`; thực thi tool đặt trong
  `tool_executor`. Không đưa các trách nhiệm này trở lại `agent.py`.
- Agent chuyên biệt mới implement contract trong `delegation/`, được đăng ký ở
  composition root và không sửa orchestration. Mỗi connector giữ một profile,
  tool và route cố định; không dùng một generic tool có target do model chọn.
- `DataStore` giữ public API, vòng đời connection và schema. Mỗi domain
  persistence mới phải có repository riêng; service và tool không viết SQL
  trực tiếp.
- `app.js`, `todos.js` và các file tương tự chỉ làm coordinator. Rendering,
  notification hoặc capability mới phải nằm trong module riêng.
- Capability dashboard như Pomodoro phải giữ controller, state machine và
  persistence trong các module riêng; không đưa logic này vào `todos.js` hoặc
  `dashboard.html`.
- Capability phụ thuộc lifecycle Pomodoro phải subscribe `pomodoro-events.js`;
  không import state nội bộ từ controller hoặc nối logic qua DOM.
- Capability cần Todo snapshot của một phiên đã xác nhận hoàn tất phải subscribe
  `focus-session-events.js`; event dẫn xuất này tránh phụ thuộc vào thứ tự
  listener hoặc đọc state riêng của Focus Session.
- Giữ dependency theo một chiều: entrypoint/façade → module domain → module
  dùng chung (`api`, `state`, `ui`). Tránh module domain phụ thuộc ngược vào
  entrypoint.
- Hành động ghi, xóa, gửi hoặc thay đổi hệ thống vẫn phải đi qua policy và
  approval; việc tách module không được dùng để gọi mutation API trực tiếp từ
  dashboard.
