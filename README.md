# Trợ Lý Cá Nhân

AI Agent trợ lý cá nhân — bộ khung mẫu mở rộng được.

Baseline bảo mật và giới hạn hiện tại: [docs/SECURITY.md](docs/SECURITY.md).
Kết quả Phase 1 và runbook: [docs/PHASE1.md](docs/PHASE1.md).
Phạm vi và acceptance gate Phase 2: [docs/PHASE2.md](docs/PHASE2.md).
Runbook backup/restore: [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md).
Hướng dẫn lưu nghiên cứu vào Obsidian: [docs/OBSIDIAN.md](docs/OBSIDIAN.md).
Runbook Morning Briefing local: [docs/MORNING_BRIEFING.md](docs/MORNING_BRIEFING.md).
Contract Agent connector: [docs/AGENT_CONNECTORS.md](docs/AGENT_CONNECTORS.md).
Luồng AI bên ngoài trên dashboard: [docs/CLOUD_HANDOFF.md](docs/CLOUD_HANDOFF.md).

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
- **Projects & Goals MVP (offline/visual qualified):** list/detail/form local,
  Project/Milestone lifecycle code-owned, relation riêng với Todo và progress
  deterministic. Mọi create/update/status/link phải qua Action Center; không
  permanent delete. Exact runtime schema v1 đã migrate sau encrypted backup đã
  verify; integrity, legacy row counts, read API và post-migration backup đạt.
- **Activity History & Review (offline/visual/runtime qualified):**
  schema v1 explicit bổ sung `Todo.completed_at`, Focus terminal history và
  daily target có timezone. Focus/target write qua exact preview + Action
  Center; báo cáo ngày/tuần tính bằng code và nêu rõ dữ liệu thiếu. Exact runtime
  schema v1 đã migrate sau encrypted backup được verify; coverage backend bắt
  đầu từ migration receipt và không backfill dữ liệu browser/legacy.
- **Local Inbox (offline/visual/runtime qualified):** capture `text` hoặc
  voice transcript do người dùng chủ động nhập; lifecycle code-owned
  `new → reviewed → converted` và `new/reviewed → archived`. Mọi capture,
  transition và chuyển thành Todo/Note/Project link dùng exact preview + Action
  Center; không permanent delete, file capture, LLM classification hoặc quét
  clipboard/email/filesystem. Runtime schema v1 đã migrate sau encrypted backup
  được verify; database bắt đầu với Inbox rỗng và giữ nguyên mọi legacy row.
  Runtime dashboard capture/reject smoke ban đầu không ghi row. Phase 19 sau đó
  mở bounded remote text capture trong `TAILNET_WORK_WRITE`: preview không ghi,
  approve-once tăng đúng một canonical Inbox row, Mac/iPhone cùng read-back;
  conversion/model/Cloud/external call bằng `0` và backend/Serve đã cleanup.
  Phase 20 mở deterministic review/archive/Todo conversion trên cùng exact POST:
  proposal bind canonical state/content, approval reread và Inbox→Todo dùng một
  transaction. Runtime terminal tạo đúng một Todo/conversion, Mac/iPhone cùng
  canonical result. Phase 22 mở riêng Inbox→Note, Inbox→Project và bounded Notes
  list/detail: Note conversion rollback file/metadata/conversion như một unit,
  Project conversion chỉ ghi relation và bind canonical title/status. Runtime
  terminal đạt đúng `6` approve-once writes, Mac/iPhone cùng canonical Inbox,
  Note content và Project relation; permanent delete vẫn khóa.
- **Bounded Remote Runtime Session (offline/runtime qualified):** exact CLI tạo
  plan/fingerprint offline rồi chạy một owned `TAILNET_WORK_WRITE` session theo
  thứ tự verify encrypted backup → loopback backend → auth/capability preflight
  → foreground private Serve → operator completion → automatic cleanup. CLI
  không nhận key/passphrase qua argv, không retry/restore/rotate/replay và chỉ
  dừng process/config do runner sở hữu. Runtime terminal đạt auth `401/401/200`,
  Mac/iPhone cùng Online, mutation/write/model/Cloud/external bằng `0`; backend,
  Serve, port và config đều sạch. Đây vẫn là remote access tới canonical store,
  không phải replication.
- **Mobile Daily Work (offline/runtime qualified):** `TAILNET_WORK_WRITE` giữ
  exact inventory `54` và mở deterministic Todo create/update/complete/archive/
  restore, Calendar local create/update/delete, daily target và Focus session.
  Morning Briefing cùng scheduled status là read-only; scheduled run/cancel,
  permanent delete, `/chat`, Google, model, Cloud và external send vẫn khóa.
  Profile/memory tiếp tục Mac-only theo quyết định privacy. Terminal combined
  qualification ghi đúng `10` representative writes qua approval-once và cleanup
  toàn bộ owned backend/Serve/port/config.
- **Always-Ready Local Runtime (offline/runtime qualified):** exact CLI
  `private-runtime-status/start/stop` sở hữu một login LaunchAgent; backend vẫn
  bind `127.0.0.1` và chỉ private Serve được bật, Funnel bị kiểm tra/cấm. Một
  LaunchAgent riêng tạo và verify encrypted backup lúc `03:15`, chỉ prune
  archive prefix code-owned theo retention `14`; controlled pre-write backup
  không bị prune. Doctor chiếu safe state cho backend, Serve/Funnel, schema,
  backup freshness, Ollama, profile, cleanup và incident. Không secret qua argv,
  không auto-restore/retry/replay uncertain write.
- **Specialist handoff:** dashboard đã nối bốn specialist độc lập với
  `orchestrator-agent` qua subprocess/stdio v3: nghiên cứu dữ liệu public,
  Mentor lập lộ trình học/nghiên cứu, Foreign Language Coach thực hiện một
  lượt luyện ngoại ngữ và specialist soạn bản nháp email public. Mỗi
  specialist trả và lưu kết quả của
  chính nó; dashboard không ghép cứng hai công việc thành một workflow.
  Hạ tầng DAG và dependency bền vững được giữ lại cho `TaskRun` tổng
  quát trong tương lai, khi Orchestrator lập plan và gọi specialist theo từng
  bước. Form nghiên cứu vẫn tổ chức theo tám mục đích thay vì lĩnh
  vực cố định. Foreign Language Coach mặc định gọi trực tiếp
  `qwen2.5:3b-instruct` qua Ollama loopback; kênh Cloud API vẫn khóa vì chưa
  có adapter/credential/activation receipt. Luồng local không tự fallback sang
  cloud. Exact local binding đã đạt live qualification ngày 2026-08-08 cho một
  lượt synthetic với result contract hợp lệ và không retry/fallback.
  Phase 25 đã qualification thêm Local Mentor, Email Draft và Ask My Knowledge
  cùng Language Coach trong một synthetic-only acceptance: mỗi workflow đúng
  một local inference, UI hiển thị exact channel/provider/model, Email chỉ tạo
  draft, Knowledge bind nguồn local, NEEDS_REVIEW có operator outcome và mọi
  model output vẫn là advisory. Cloud, external send, retry, fallback và runtime
  canonical write đều bằng `0`.
  Phase 26 final acceptance đã đạt clean-source executor, temporary recovery
  drill và private Mac/iPhone GET-only journey: auth `401/401/200`, `25` GET,
  `10/10` canonical refresh, hai Local-AI status schema và zero mutation/write/
  inference/Cloud. Always-ready runtime dùng `KeepAlive=false`, chỉ báo start
  sau fresh backend/Serve readiness và không auto-retry startup failure.
  Nếu private Serve thoát sau khi runtime đã sẵn sàng, backend loopback tiếp
  tục chạy. Runtime chờ cùng nút Tailscale online và cấu hình Serve/Funnel sạch,
  rồi thử mở lại riêng Serve (tối đa ba lần mở cho mỗi sự cố). Lệnh dừng hủy
  việc nối lại. `private-runtime-status` hiển thị `reconnecting` hoặc
  `blocked` và mã lỗi nếu chưa nối lại được.

Capability hiện có gồm ReAct loop, memory/profile, todo, note, calendar local,
đọc/tìm kiếm file local, web search, lưu nghiên cứu công khai và đọc lại thư
viện Agent-managed trong Obsidian, MCP allowlist, nền tảng Agent connector có approval (không có
connector mặc định), REST API/dashboard, Focus Session/Pomodoro local, Daily
Focus/check-in/đóng ngày/báo cáo tiến triển local, Morning Briefing qua macOS
Notification Center, specialist handoff qua Orchestrator, Telegram tùy chọn
và scheduler.

Hybrid Storage giữ structured domain trong SQLite và Knowledge content trong
đúng một managed Markdown file. Note mới dùng frontmatter canonical; vault
health scan chỉ đọc và báo drift/topology/encoding/permission. Kết quả Trợ lý
chuyên môn đã validated có thể tạo preview rồi lưu approve-once vào Kiến thức;
metadata sửa trong Obsidian chỉ reconcile qua fingerprint + preview, không có
watcher, auto-sync, migration legacy hoặc model/Cloud trong bước lưu.

Phase 27 đã offline-qualify cổng n8n Secretary local với exact `6` read tool và
`5` proposal-only tool. n8n không có approval, SQL, filesystem/Obsidian write
hoặc specialist-routing authority; mọi write vẫn dừng ở preview của Trợ lý và
chỉ giao diện Trợ lý mới approve once. Workflow n8n đang inactive, không có
credential/tunnel/ChatGPT app live. Chi tiết tại
[`../docs/N8N_SECRETARY_BOUNDARY.md`](../docs/N8N_SECRETARY_BOUNDARY.md).

Phase 28.2 đã đạt implementation/offline và terminal live gate cho staged Work
Result. Artifact n8n riêng chỉ công bố `secretary_stage_work_result`; profile
kích hoạt bind account/workspace/app/tunnel bằng fingerprint và fail-closed nếu runtime chưa
running/healthy/ready hoặc tool catalog lệch. Proposal từ ChatGPT xuất hiện
trong Action Center với đúng session riêng, không thay session hội thoại; chỉ
approve-once trên giao diện mới ghi managed Markdown. Attempt 1 ngày 2026-09-06
giữ nguyên là failed evidence; reproduction xác định POST workflow khai báo raw
nhưng dùng `jsonBody`. Sau khi sửa sang JSON content, attempt 2 trên đúng
fingerprint đã tạo một pending proposal, screen approve-once ghi đúng một file,
còn approval replay và duplicate delivery đều bị chặn `409`. Một prompt không
có operator retry, fallback hoặc model API call. Tunnel/app được giữ làm
connection head, còn toàn bộ runtime và dữ liệu synthetic đã tắt/xóa.

Phase 29 Governed Context Exchange đã đạt full offline safety gate. Backend resolve
đúng một source canonical, tự quyết classification và tạo package bounded có
revision/fingerprint, provenance, purpose, field allowlist cùng egress manifest.
Caller label chỉ advisory; `local_only` luôn deny. Mọi class được phép vẫn phải
hiện exact preview trong Action Center và approve-once trước khi sinh receipt;
consume reread source, dùng receipt đúng một lần và chặn stale/replay/altered
package/classification drift. Artifact n8n/MCP riêng chỉ có hai tool stage và
consume, không có approval/declassification/SQL/filesystem authority. Không có
migration runtime hoặc live activation. Project schema v2 lưu classification
theo từng record; record v1 migrate thành `local_only`, UI tạo/đổi class đều qua
exact approval, và thay đổi class bump revision để Context Package cũ stale.

Baseline hiện tại là **1.614 Python test pass** và **654 JavaScript test
pass** cho state, storage, lifecycle, Daily Focus,
báo cáo tiến triển, Todo projection, approval presenter, refresh guard,
navigation, trang Hôm nay, speech-to-text, lệnh giọng nói on-device và TTS
local-only chạy riêng bằng Node built-in test.
Ruff lint, mypy và kiểm tra cú pháp ES module đều đạt.

### Production boundary

Release local-first chỉ hỗ trợ canonical Mac store, private iPhone access qua
loopback + Tailscale Serve, deterministic approval-backed domain writes và exact
local AI workflows đã qualified. Public/Funnel hosting, Cloud/OpenAI activation,
Google sync, Telegram send, scheduled-task run/cancel trên iPhone, permanent
delete và Profile/memory remote write đều intentionally disabled. Local failure
không được đổi model, retry hoặc fallback sang Cloud.

## Không gian làm việc · Obsidian local

Trên dashboard `LOCAL_FULL` có xác thực, mở **Thêm → Không gian làm việc**.
Khi dashboard chính `TAILNET_WORK_WRITE` được mở bằng đúng loopback
`http://127.0.0.1:8000` hoặc `http://localhost:8000` trên Mac, cùng nút này chỉ
chuyển trình duyệt sang `http://127.0.0.1:8766/dashboard#workspace-vaults`.
Nút không xuất hiện khi dashboard chính được mở bằng hostname Tailnet; runtime
`8000` không proxy hoặc cấp quyền đọc `/workspace-vaults`.
Runtime `8766` xác thực bằng biến `PERSONAL_OS_API_KEY` riêng trong `.env` có
quyền file `0600`; biến này không được dùng lại cho runtime `8000`.
Trên dashboard `8766`, panel **Không gian làm việc** ở lại local; các nút panel
khác chuyển về đúng hash tương ứng trên `http://127.0.0.1:8000/dashboard`.
**Tổng quan** gom các mục nổi bật và dẫn tới màn hình chi tiết của từng vault.
Khai báo các biến môi trường sau cho tiến trình Assistant bằng đường dẫn thư
mục vault tuyệt đối. Mỗi nguồn là tùy chọn và được đọc độc lập.

- `WORKSPACE_PERSONAL_OS_ROOT` — ghi chú chấm phiên và báo cáo tuần chất lượng
  bot AI CRM, cùng báo cáo `YYYY-MM-DD_RUN_TEST_…` hoặc `YYYY-MM-DD_TEST_TONG_…`
  trong `20_PROJECTS/*/TASK_NOTES/`.
- `WORKSPACE_WORK_KNOWLEDGE_ROOT` — hồ sơ `BK`, `TR`, `PB`, `EX` trong các thư
  mục con trực tiếp của `10-Cong-viec/`.
- `WORKSPACE_STRATEGIST_LAB_ROOT` — `10_LEARN/CURRICULUM.md`, lịch ôn của bài
  đang học và ghi chú `WS-…` trong `50_WORK_SAMPLES/`. Lộ trình hiển thị mục tiêu,
  tiến độ, các bài và bài tổng hợp theo từng giai đoạn. Tài liệu theo bài gồm
  câu hỏi tự ôn, `TOM_TAT.md` nếu có, và bài áp dụng khớp mã trong lộ trình.
- `WORKSPACE_RD_LAB_ROOT` — `00_HOME/RESEARCH_REGISTER.md`.

Dashboard đọc lại mỗi phút khi mục này đang mở. **Đọc tại đây** mở phần thân
ghi chú trên dashboard; liên kết Obsidian mở ghi chú gốc. Đường dẫn thư mục
phải dùng vị trí thật, không qua
symlink. Hạn và lịch ôn được hiển thị từ nguồn. Trang **Không gian làm việc**
chỉ có ở profile local có API key. Bản đọc vault không sao chép nội dung ghi
chú vào SQLite.

Trong profile `LOCAL_FULL`, **Lịch & nhắc** cũng hợp nhất một projection chỉ đọc
từ đúng hai nhóm **Hạn theo dõi** và **Lịch ôn** mỗi khi lịch được làm mới. Các
mục này hiển thị là sự kiện cả ngày với nhãn **Từ Vault · Chỉ đọc**, có ID ổn
định để chống trùng và không được ghi vào SQLite, sửa hoặc xóa qua Calendar.
Màn lịch dùng cửa sổ `31` ngày; phần tổng quan Hôm nay vẫn chỉ chọn sự kiện gần
nhất trong `14` ngày.
Nguồn lỗi, ngày lỗi và hàng không có identity nhắc việc hợp lệ bị bỏ theo hướng
fail-closed. `TAILNET_WORK_WRITE` nhận lịch ôn nếu đã kết nối Strategist Lab.
Lịch hạn của Work Knowledge vẫn cần `WORKSPACE_TAILNET_CALENDAR_ENABLED=true`.
Tailnet chỉ nhận ID mờ, tiêu đề an
toàn, ngày và nhãn nguồn; không nhận nội dung, trạng thái, detail, đường dẫn hay
URL Obsidian. Nếu ghi chú có `tailnet_title` an toàn thì projection dùng giá trị
đó. Nếu không, Work Knowledge dựng tiêu đề từ ID hồ sơ `BK`/`TR`/`PB`/`EX`, còn
Strategist Lab dựng từ ID bài `LU`/`CAP`, tên bài và mốc ôn. Vì vậy ngày hợp lệ được hiển
thị đọc-only mà không cần duyệt hoặc opt-in từng ghi chú.

Personal OS hiển thị **Bằng chứng từ RD_LAB** và RD_LAB hiển thị **Đã áp dụng
trong Personal OS** khi runbook canonical khai báo `promoted_from` khớp hồ sơ
đã duyệt trong sổ nghiên cứu. Các mục được đọc tại chỗ trong đúng vault nguồn.

Các module Trợ lý còn nhận projection chỉ đọc, không sao chép vào SQLite:

- **Công việc** chỉ nhận ID, tiêu đề và ngày hạn của hồ sơ Work Knowledge
  **Đang làm**. Toàn bộ tiêu đề `# ...` được chiếu qua Tailnet nên tiêu đề chỉ
  được chứa nhãn công việc/tên brand an toàn. Projection không nhận bước tiếp
  theo, nội dung thân note, đường dẫn hoặc URL Obsidian. Hồ sơ **Đang chờ** vẫn
  xuất hiện trong Không gian làm việc và, khi có hạn, trong Lịch & nhắc; chúng
  không kéo dài danh sách Todo đang làm vì chưa có hành động để hoàn thành.
- **Nghiên cứu** liệt kê đề tài trong sổ RD Lab. Mở chi tiết để đọc câu hỏi,
  mức tin cậy, độ bất định và nội dung tệp được đăng ký trong đúng thread.
- **Ghi chú** cho đọc lộ trình, tài liệu tự ôn, tóm tắt và bài áp dụng đã kết nối
  của Strategist Lab. Báo cáo Personal OS cho đọc các phần cấp hai mang tên
  **Kết quả**, **Tổng kết**, **Kết luận** hoặc **Điểm số**, kể cả tên có phần
  bổ sung như **Kết quả kiểm thử**.

Các thẻ này dùng ID âm ổn định, có nhãn **Từ Vault · Chỉ đọc**, không xuất hiện
trong catalog mutation và không có nút sửa/xóa. `TAILNET_WORK_WRITE` được phép
đọc các nội dung đã kết nối qua module tương ứng. API Không gian làm việc và
duyệt thư mục vault nằm ở runtime 8766.

Khi có đúng một mục tiêu **Chất lượng bot AI CRM** phân loại **Chỉ trên máy**,
chấm phiên, báo cáo tuần và kiểm thử trong `AI_CRM/TASK_NOTES` xuất hiện ở
**Mục tiêu → Báo cáo chất lượng bot**. Mục tiêu đọc phần kết quả từ vault dưới
dạng chỉ đọc. Các báo cáo này được bỏ khỏi danh sách Ghi chú để tránh trùng.
Nếu đổi tên mục tiêu hoặc tên bị trùng, báo cáo trở lại danh sách Ghi chú.

Khi dashboard 8000 làm mới **Cần quyết định**, nó đọc bảng trong
`20_PROJECTS/AI_CRM/LICH_CHAM_PHIEN.md` của Personal OS. Từ 08:00 giờ Việt Nam
vào ngày chấm ghi trong bảng, hàng `can_cham` hoặc `dang_cham` có thể tạo đề
xuất Todo nếu chưa có việc khớp. Bình thường, thứ Ba đến thứ Bảy chấm phiên
ngày trước đó, Chủ nhật nghỉ và thứ Hai chấm riêng hai phiên thứ Bảy và Chủ
nhật. Trợ lý dùng ngày đã ghi trong vault khi dời lịch do ngày lễ.
Hàng `da_cham` chỉ tạo đề xuất hoàn thành khi báo cáo liên kết
xác nhận đúng ngày phiên, đã duyệt và đã ghi kết quả, và chỉ khi khớp đúng một
Todo đang mở. Trợ lý kiểm tra lại nguồn khi duyệt. Các ngày phiên mới cần có
dòng tương ứng trong vault.

Với Food, mỗi booking `loai: booking` trong `10-Cong-viec/Food/BK-*.md` dùng
cặp `(id, nhom_todo)` để liên kết Todo. Các nhóm là `chot-booking`,
`san-xuat-clip`, `dang-bai` và `nhan-thanh-toan`. Mục **Tiến độ booking
Food** trong **Cần quyết định** hiển thị `buoc_id`, trạng thái, hạn hiện
tại và hai mốc riêng `dang_bai`, `thanh_toan`. Trường trống hoặc thiếu hiển
thị **Chưa xác minh**. Dashboard local hiển thị thêm việc cụ thể, người
đang chờ, bằng chứng chuyển bước và liên kết Obsidian khi có.

Các bước trong cùng nhóm dùng chung mã Todo. Khi nhóm mới đang làm, một lần
duyệt có thể đóng Todo cũ và tạo Todo mới trong cùng giao dịch. Nhóm mới đang
chờ chỉ đề xuất đóng Todo cũ. Hồ sơ hoàn tất chỉ đề xuất đóng Todo đang mở.
Khi vault ghi `thanh_toan: da_du`, Trợ lý đề xuất đóng Todo **Nhận thanh
toán** đang mở nếu hồ sơ vẫn ở nhóm đó. Todo **Đăng bài** vẫn mở trong lúc
chờ bài lên sóng, còn thiếu bài hoặc còn việc bàn giao. Mốc `dang_bai: da_dang`
xác nhận đã có bài công khai. Agent Food xác minh đã đăng đủ và bàn giao
theo cam kết trước khi ghi `Hoàn tất`. Trợ lý kiểm tra cả hai mốc trước
khi đề xuất đóng Todo còn lại của booking hoàn tất.
Todo cũ khớp mã booking và mã bước có thể được gắn nhóm sau khi duyệt, giữ
mã Todo và lịch sử. Trường hợp liên kết chưa rõ, hồ sơ có lỗi hoặc nhóm đã
đóng xuất hiện lại sẽ được đưa ra đối soát. Nếu có đúng một mục tiêu **Food**
đang mở loại **Chỉ trên máy**, lần duyệt có thể gắn Todo vào mục tiêu đó.

Ở dashboard chính cổng 8000, lần tải và các lần làm mới **Cần quyết định**
kiểm tra Work Knowledge đã cấu hình. Hồ sơ **Đang làm** chưa liên kết có thể
tạo đề xuất Todo. Khi tiêu đề hoặc hạn khác Todo đã liên kết, đề xuất hiển
thị giá trị cũ và mới. **Cho phép lần này** tạo hoặc cập nhật đúng một Todo
trong SQLite cổng 8000. Thẻ chỉ đọc được ẩn sau khi liên kết. Hành trình đọc
Todo đến hạn hoặc hoàn thành hôm nay. Hồ sơ không có hạn xuất hiện trong
Hành trình vào ngày hoàn thành. Việc từ chối được nhớ trong phiên runtime
cho phiên bản hồ sơ đang hiện diện. Mỗi lượt hiển thị tối đa tám đề xuất.

Trên Mac, **Thêm → Không gian làm việc** chuyển từ dashboard 8000 sang 8766.
Bấm **Công việc** hoặc **Hành trình** trên 8766 sẽ quay về 8000. Hai runtime
có mã kết nối và SQLite riêng. Phần xem và đọc ghi chú tại chỗ nằm ở 8766.
Runtime Personal OS 8766 lấy vị trí vault từ `workspace_roots` của cấu hình
riêng. Runtime 8000 dùng các thiết lập `WORKSPACE_*_ROOT` của Trợ lý chính.
Để cùng thấy một hồ sơ, hai cấu hình Work Knowledge cần trỏ đến cùng vault.

Để bật đề xuất nhắc việc trên phiên `LOCAL_FULL` có xác thực, đặt
`WORKSPACE_REMINDERS_ENABLED=true`. Work Knowledge và các mốc ôn chưa chấm
trong Strategist Lab dùng ngày từ vault và giờ do bạn chọn. Duyệt một lần tạo
hoặc cập nhật đúng một Todo gắn ghi chú, hiển thị trong **Lịch & nhắc**.
Dashboard cần mở để phát thông báo Todo đúng giờ.

### Công việc lặp theo lịch

Trên dashboard 8000, mở **Công việc → Tạo công việc**, nhập tên, chọn
**Hằng ngày**, **Hằng tuần** hoặc **Hằng tháng** trong ô **Lặp lại**.
Chọn thứ hoặc ngày trong tháng khi cần, để trống Thời hạn rồi duyệt một lần.
Trợ lý lưu lịch trong SQLite đã có sao lưu và tạo lượt đầu vào ngày khớp
lịch kể từ lúc duyệt. Mỗi lượt có hạn cuối ngày theo giờ Việt Nam, không
nhắc giờ. Tháng thiếu ngày đã chọn dùng ngày cuối tháng. Các lượt bỏ lỡ không được tạo
bù. Lượt chưa xong chuyển vào Lưu trữ sau ngày đến hạn. Lượt hoàn thành
giữ nguyên lịch sử.
Bấm **Dừng lặp** trong **Lịch lặp đã thiết lập** hoặc trên lượt gần nhất
rồi duyệt để ngừng tạo các lượt sau.

Hai lịch định kỳ Food được đọc từ `40-Quy-trinh/Lich-dinh-ky-Food/` trong Work
Knowledge. Duyệt thiết lập một lần ở **Cần quyết định** để tạo lượt tìm liên hệ
hằng ngày và lượt tổng kết tháng trước vào ngày 1. Mỗi lượt dùng `ma_viec + ky`
làm mã đối chiếu. Giờ nhắc lấy từ lịch đã duyệt, áp dụng qua cơ chế nhắc Todo
của dashboard. Đổi tên hoặc giờ trong vault tạo bản duyệt cập nhật cho các
lượt sau trên cùng một lịch. Khi dừng lặp, Trợ lý giữ lịch sử và dừng tạo lượt.

Trợ lý đọc kết quả từ `60-Review/YYYY-MM-DD-food-tim-lien-he-brand.md` hoặc
`60-Review/YYYY-MM-Food.md`. Chỉ hồ sơ có `trang_thai: hoan_tat` và đúng mã,
kỳ mới sinh đề xuất hoàn thành. Lượt đã vào Lưu trữ vẫn có thể được hoàn thành
sau khi duyệt. Mỗi lần làm mới kiểm tra tối đa 160 lượt Food chưa hoàn thành
gần đây.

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

Fresh editable install theo constraints, `pip check`, console `tro-li doctor`
từ CWD ngoài checkout và sibling Orchestrator bridge đã được qualification trên
macOS arm64/Python 3.13.7. Evidence và giới hạn nằm tại
[`../docs/CLEAN_MACHINE_SOURCE_QUALIFICATION.md`](../docs/CLEAN_MACHINE_SOURCE_QUALIFICATION.md).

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
`public_research` và tạo note mới sau **Approve once**. Dashboard chỉ đọc lại
đúng note `research-*` đã được Agent đăng ký, không quét toàn vault. Xem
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
  lịch, bản tin, ký ức, **Kho nghiên cứu**, ghi chú, hồ sơ và
  **AI bên ngoài** nằm trong **Thêm**. Trên màn hình nhỏ,
  navigation chuyển thành thanh điều hướng dưới cùng.
- Các ô văn bản được allowlist (Chat, kế hoạch/check-in/đóng ngày, form nghiên
  cứu, soạn email và tìm Kho nghiên cứu) có nút **Nói**. Capability chỉ bật
  khi trình duyệt cung cấp contract nhận dạng **on-device** có thể ép bằng
  `processLocally`; không fallback sang `webkitSpeechRecognition` hoặc speech
  cloud. Người dùng chọn Tiếng Việt/English và phải chủ động bấm tải gói ngôn
  ngữ nếu trình duyệt yêu cầu. Module chỉ chèn phần transcript final vào vị trí
  con trỏ, không tự gửi, lưu, gọi Agent/API hay ghi log; hãy đọc lại trước khi
  bấm hành động hiện có. API key, prompt output read-only, JSON kết quả cloud,
  select, ngày/giờ, số và checkbox không được gắn microphone. Trình duyệt không
  hỗ trợ contract local sẽ hiện trạng thái không hỗ trợ và khóa nút an toàn.
- Chế độ **Lệnh “Trợ lý”** tách riêng khỏi các nút **Nói**, mặc định tắt và
  không lưu trạng thái qua reload. Sau khi chủ động bật, dashboard chỉ xử lý
  câu đầu bắt đầu chính xác bằng `Trợ lý`; không fuzzy-match và không chuyển
  lệnh lạ sang model. Có thể nói liền, ví dụ `Trợ lý, mở lịch`, hoặc nói riêng
  `Trợ lý` rồi đọc lệnh trong 8 giây. Ngoài mở mục, bắt đầu tập trung và dừng
  nghe, allowlist còn nhận ba luồng hữu hạn: `thêm việc [cần làm] <tiêu đề>`,
  `thêm lịch|lên lịch <tiêu đề> ngày D tháng M năm YYYY lúc H giờ [MM]`, và
  `nghiên cứu [về] <chủ đề>`. Todo và sự kiện lịch được code bind thành đúng
  một đề xuất local và chỉ xuất hiện trong **Hành động**; database chưa đổi cho
  tới khi người dùng nói chính xác `Cho phép` trong trạng thái chờ hoặc duyệt
  trên màn hình. Quyết định bằng giọng nói được khóa vào đúng action vừa tạo,
  kiểm tra lại trước khi POST và luôn là quyền một lần; `luôn cho phép`, câu
  ghép, action cũ hoặc nhiều action cùng chờ đều fail-closed. Sau kết quả,
  `Không` dừng nghe; `Có` mở một cửa sổ lệnh tiếp theo không cần nói lại
  `Trợ lý`. Mỗi reply có timeout 12 giây; approval hết thời gian vẫn nằm trong
  **Hành động** để xử lý thủ công. Lịch voice luôn pin `sync_google=false`.
  Nghiên cứu chỉ mở form AI
  bên ngoài và điền chủ đề, không đánh dấu xác nhận PUBLIC, không tạo prompt và
  không gọi API. Câu hỏi tự do và lệnh xóa vẫn bị bỏ qua. Scheduler chạy Agent
  hoặc notifier external chưa được nối vào voice; từ `lên lịch` ở đây chỉ tạo
  sự kiện lịch local.
  Mỗi lần bật tự tắt sau 15 phút, tối đa 120 recognition session và 20 lệnh;
  các session im lặng được backoff tới 8 giây. Microphone cũng dừng khi trang
  bị ẩn hoặc khi dùng nút **Nói**. Từ kích hoạt không xác minh danh tính người
  nói, vì vậy hãy tắt chế độ này khi có TV, loa hoặc người khác ở gần máy.
- Chat có nút **Đọc** và **Dừng đọc** cho câu trả lời thành công. TTS dùng
  `speechSynthesis` có sẵn của trình duyệt nhưng chỉ chọn voice được đánh dấu
  `localService=true`; không có voice local đúng ngôn ngữ thì fail-closed,
  không fallback sang giọng remote. Ngôn ngữ đọc có thể theo lựa chọn nhập
  giọng nói hoặc khóa Tiếng Việt/English; khi gõ English cần chủ động chọn
  English. Tốc độ được giới hạn ở 0,8×/1×/1,2×. **Tự động đọc**
  mặc định tắt và không được lưu qua reload. Chỉ response chat có
  `finished=true` và không có action chờ duyệt mới được đưa vào bộ đọc; lỗi,
  thông báo phiên, Action Center và
  kết quả action không được tự đọc. Nội dung chỉ nằm trong RAM, tối đa 6.000 ký
  tự và từng đoạn tối đa 280 ký tự; không gọi API, không ghi log/storage.
  TTS Chat thông thường dừng dictation và lệnh “Trợ lý”. Riêng lời thoại xác
  nhận giữ phiên hội thoại nhưng microphone vẫn bị đóng trong toàn bộ thời gian
  phát và chỉ mở lại sau callback kết thúc cùng khoảng đệm 500 ms. Bật một
  microphone cũng dừng TTS để tránh loa tự kích hoạt lệnh. TTS dừng khi tab bị
  ẩn hoặc đóng, đồng thời có watchdog 45 giây cho từng đoạn để browser lỗi
  không giữ UI ở trạng thái đang đọc. Luồng English hiện là
  **Nói → kiểm tra transcript → Gửi → Đọc**; chưa tự gửi hoặc nghe liên tục.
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
- Panel **Kho nghiên cứu** tìm theo tiêu đề/tag và đọc nội dung các Markdown
  `research-*` do Agent tạo trong Obsidian. API bắt buộc key ngay cả khi API
  đọc chung được cấu hình mở, không trả `file_path`/slug, không quét vault,
  không render Markdown thành HTML và không tự đưa nội dung vào model. Tạo/xóa
  vẫn đi qua Chat `public_research` và approval.
- Panel **AI chuyên gia** cho phép tạo yêu cầu cho specialist nghiên cứu public,
  Mentor, Foreign Language Coach hoặc soạn bản nháp email; người dùng gửi
  prompt sang AI đã chọn rồi
  dán JSON trở lại để Orchestrator validate. Nghiên cứu dùng bốn trường chung
  (chủ đề, mục đích, mức hiểu biết,
  dạng kết quả), câu hỏi động theo một trong tám mục đích và phần nâng cao cho
  ngôn ngữ/nguồn/yêu cầu bổ sung. Form không phân loại theo lĩnh vực, nên cùng
  một luồng có thể dùng cho học tập, kỹ thuật, so sánh hoặc khám phá nhiều góc
  nhìn. Mentor dùng brief riêng có kết quả mong muốn, trình độ, nhịp thực hiện,
  cách tiếp cận và ngôn ngữ; kết quả có các giai đoạn, tiêu chí hoàn thành và
  phiên đầu tiên nhưng không tự tra cứu web hoặc thay đổi Todo/Lịch. Với đúng
  kết quả Local Mentor đã completed, người dùng có thể chọn tối đa 8 activity
  để tạo proposal Todo code-owned; Todo chỉ được ghi qua Action Center sau khi
  approve và flow không gọi lại model. Foreign
  Language Coach dùng registry mở rộng được, hiện kích hoạt English và trả một
  lượt hội thoại/sửa câu có cấu trúc; transcript không được dùng để giả vờ
  chấm phát âm. Coach cho chọn Local LLM hoặc Cloud AI API: Local LLM được xử
  lý ngay trên máy, còn Cloud chỉ bật khi Orchestrator có adapter thật. Không
  có silent fallback giữa hai kênh. Thay đổi
  nội dung sẽ bỏ xác nhận PUBLIC; giá trị form, prompt và result
  không được lưu vào browser storage. Panel không gọi OpenAI provider chung,
  không gửi history/memory và luôn hiển thị Cloud API thật là chưa được hỗ trợ
  trên dashboard cho các workflow chưa có adapter. Xem
  [docs/CLOUD_HANDOFF.md](docs/CLOUD_HANDOFF.md).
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
- Lịch sử browser legacy chỉ thêm phần tập trung kết thúc tự nhiên; pause/resume
  giữ cùng một lượt, còn reset/skip/đổi cấu hình không tạo record legacy. Phase
  8 phát một terminal event hẹp cho cả `completed` và `abandoned`; event chỉ
  hiện draft. Người dùng phải bổ sung reflection nếu muốn, xem exact preview và
  approve trước khi ghi Activity History backend. Không tự import record cũ từ
  `localStorage`.
- Daily Focus tạo một kế hoạch nhẹ theo ngày local: một Todo `active`, một hành
  động tiếp theo và 1–4 phiên cho **mỗi lần chạy**. **Một phiên là một lượt tập
  trung cộng với thời gian nghỉ ngay sau đó.** Mỗi lần bấm bắt đầu tạo hoặc tiếp
  tục một đợt có `runId` riêng rồi tự nối
  `tập trung → nghỉ → tập trung → nghỉ`; không cần bấm lại sau mỗi lần chuyển
  pha. Khi một đợt đã xong, có thể giữ hoặc đổi Todo/mục tiêu, chọn thêm 1–4
  phiên và chạy tiếp; tổng mục tiêu trong ngày là tổng các đợt đã tạo.
- Tạm dừng giữ nguyên chuỗi và nút **Tiếp tục chuỗi** chạy lại đúng pha đang dở.
  **Dừng & đặt lại**, bỏ qua, đổi cấu hình hoặc sang ngày local mới hủy phần tự
  chạy còn lại. Nếu Todo mất trạng thái `active` trong một phiên đang chạy,
  hệ thống vẫn hoàn tất cặp tập trung + nghỉ hiện tại rồi mới dừng, tránh làm
  mất một phiên vừa hoàn thành. Nếu đợt hôm nay vẫn còn phiên, nút Daily Focus
  sẽ tiếp tục đúng phần còn thiếu thay vì cộng thêm mục tiêu. Trong đợt đang dở,
  Todo và số phiên bị khóa nhưng hành động/mục tiêu cụ thể vẫn có thể sửa và lưu
  mà không đổi ngân sách phiên. Nếu không muốn tiếp tục đợt dở, người dùng có
  thể bấm **Kết thúc đợt dở** sau khi dừng Pomodoro; hệ thống giữ các phiên hoàn
  chỉnh, bỏ phần chưa làm khỏi mục tiêu và mở lại Todo/số phiên cho đợt mới.
- Sau mỗi phần tập trung kết thúc tự nhiên, dashboard hiện check-in gồm tiến triển,
  bị chặn, cần thêm một phiên hoặc **Yêu cầu hoàn thành Todo**. Ba lựa chọn đầu
  chỉ ghi local. Lựa chọn cuối chỉ gửi lệnh chứa Todo ID sang chat; Todo vẫn
  phải qua approval hiện có và không được xem là đã hoàn thành chỉ vì đã gửi
  yêu cầu. Reset, skip, break hoặc lượt tập trung tự do không phát lệnh Todo.
- **Đóng ngày** là thao tác rõ ràng của người dùng, cần một dòng tiến triển và
  có thể ghi bước tiếp theo cho ngày mai. Nó không tự complete, archive, xóa,
  dời Todo hoặc khởi động workflow khác. Ngày đã đóng là terminal trong schema
  hiện tại; check-in đang chờ phải được xử lý trước.
- Báo cáo browser legacy có hai chu kỳ: tuần hiện tại tính từ thứ Hai và tháng
  calendar chứa ngày tham chiếu. Số phiên/phút focus là dữ liệu được ghi từ
  Pomodoro; tiến triển, bị chặn và yêu cầu hoàn thành là check-in tự khai.
  Nó không tuyên bố là lịch sử Todo hoàn thành chính thức và không lưu
  aggregate/cache riêng. Báo cáo backend Phase 8 tách biệt dùng
  `todos.completed_at`, timezone, Focus history, daily target và Project/
  milestone snapshot; Todo legacy thiếu timestamp được ghi nhãn là dữ liệu
  thiếu thay vì suy đoán ngày.
- Daily Focus chỉ tính một phiên vào tiến độ kế hoạch khi phần tập trung mang
  đúng `runId` **và phần nghỉ ngay sau đó kết thúc tự nhiên**. Dừng/reset trong
  giờ nghỉ không biến lượt tập trung đó thành một phiên hoàn chỉnh. Pomodoro
  thủ công, kể cả khi từng chọn cùng Todo, vẫn chỉ tăng tổng lượt tập trung và
  không làm tăng mục tiêu Daily Focus. Khi automation kết thúc hoặc bị hủy,
  Focus Session trở về tập trung tự do.
- Trạng thái Pomodoro được lưu theo schema v4 có version trong `localStorage` và
  dùng thời điểm kết thúc tuyệt đối, nên refresh/reopen không làm đồng hồ chạy
  chậm theo số tick bị bỏ lỡ. Khi mở lại, dashboard chỉ kết thúc tối đa một
  phiên quá hạn. Nếu đó là chuỗi Daily Focus còn hiệu lực, pha kế tiếp tự chạy;
  nếu là Pomodoro độc lập, pha kế tiếp vẫn chờ người dùng bấm **Bắt đầu**. Dữ
  liệu v3 được nâng cấp với trạng thái chờ nghỉ rõ ràng; snapshot v3 (nếu có)
  được giữ để rollback. Dữ liệu v2 vẫn giữ tiến độ, còn v1 chỉ giữ cấu hình và
  tạo chu kỳ ngày mới. Bỏ qua phần tập trung không làm tăng số lượt hoàn thành.
- Cảnh báo Pomodoro được tách khỏi timer và subscribe lifecycle hoàn tất phiên.
  Dashboard luôn hiện một alert trong trang; desktop notification chỉ xin quyền
  sau khi bấm nút và chỉ dùng nội dung chung, không chứa todo, note hoặc dữ liệu
  cá nhân. Khi chuỗi tự chuyển pha, cảnh báo nói rõ pha kế tiếp đã tự động bắt
  đầu thay vì yêu cầu bấm lại. Chuông ba nốt dùng Web Audio local, kéo dài khoảng 2 giây với gain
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
- Lựa chọn, snapshot, lịch sử Focus browser legacy và vòng Daily Focus nằm trong các key
  `localStorage` versioned riêng của cùng origin, không được mã hóa, không nằm
  trong SQLite và không được bao gồm trong `.tlbackup`. Activity History
  backend là domain SQLite riêng sau migration và không đọc các key này. Daily Focus giữ tối đa
  400 ngày và 2.000 phase credit; xóa site data/browser profile sẽ mất dữ liệu
  và báo cáo. Nhiều tab dùng `phaseId` chung, merge theo ID và quy tắc xung đột
  xác định; đồng bộ vẫn là best-effort của browser, không phải transaction
  database.
- Daily Focus v4 dùng danh sách đợt append-only để cộng dồn mục tiêu, receipt
  hoàn tất focus + break và receipt kết thúc sớm để hòa giải nhiều tab theo
  `runId`. Nó đọc dữ liệu v3/v2/v1 nhưng chỉ ghi sang key v4, giữ nguyên các key
  cũ làm snapshot rollback. Lần ghi v4 đầu tiên merge lại snapshot tương thích
  mới nhất; nếu hai tab đồng thời tạo đợt, state giữ một đợt dở xác định và kết
  thúc sớm đợt xung đột thay vì nhân đôi mục tiêu. Snapshot cũ có thể lạc hậu
  sau khi v4 tiếp tục được sử dụng và không thay thế cho backup.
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
- **Cài đặt → Quản lý dữ liệu** cho phép xóa từng mục hoặc xóa cả nhóm
  Công việc, Dự án hay Hộp nhận trên runtime private có sao lưu mã hóa.
  Xóa cả nhóm cần xem trước số mục và duyệt một lần trong **Cần quyết định**.
  Backend chỉ xóa sau khi xác minh bản sao lưu và kiểm tra phạm vi vẫn khớp.
  Xóa Dự án gỡ liên kết và xóa cột mốc của dự án, giữ các Công việc.
  Xóa Hộp nhận giữ các bản ghi đã tạo từ mục đó. Tệp Obsidian và các nhóm
  ngoài phạm vi được giữ nguyên. Bản sao lưu vẫn có thể chứa dữ liệu đã xóa.
  **Lịch sử xóa gần đây** cho tra cứu 20 kết quả duyệt gần nhất, kể cả sau khi
  runtime khởi động lại. Trạng thái chưa xác nhận cần được kiểm tra trước khi
  thao tác lại. Biên nhận riêng chỉ lưu nhóm, ID, số mục, thời gian, trạng thái và
  mã bản sao lưu, không lưu nội dung bị xóa. Khôi phục dữ liệu từ bản sao lưu
  không thay đổi kết quả đã ghi tại thời điểm xóa.
- Chat trực tiếp trên web
- API dữ liệu mặc định yêu cầu `API_KEY`; nhập cùng key trên dashboard
- Dashboard lưu `API_KEY` cùng hạn dùng tối đa 24 giờ trong site storage của
  trình duyệt. Hết hạn, xóa thủ công hoặc nhận `401` sẽ xóa key; key sai/thiếu
  làm dashboard dừng polling endpoint bảo vệ thay vì tiếp tục tạo log `401`.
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
| GET | `/orchestrator/cloud/status` | Trạng thái AI thủ công, Local LLM và Cloud API |
| POST | `/orchestrator/cloud/handoffs` | Khởi tạo specialist theo kênh đã chọn; local không egress, manual/cloud cần xác nhận PUBLIC |
| GET | `/orchestrator/cloud/handoffs/{id}` | Khôi phục handoff hiện tại |
| POST | `/orchestrator/cloud/handoffs/{id}/result` | Validate JSON AI trả về cho luồng thủ công |
| GET | `/orchestrator/cloud/executions` | Liệt kê current specialist lifecycle bằng state filter và pagination giới hạn |
| GET | `/orchestrator/cloud/executions/{id}` | Đọc safe lifecycle metadata; không trả prompt/result thô |
| POST | `/research-notes/search` | Tìm metadata nghiên cứu theo tiêu đề/tag; không đặt query trong URL |
| GET | `/research-notes/{id}` | Đọc một note nghiên cứu Agent-managed; không trả đường dẫn file |
| POST | `/chat` | Chat với `session_mode`; thiếu `X-Session-ID` sẽ tạo session mới và trả ID/mode/classification |
| DELETE | `/session` | Đóng session hiện tại |
| GET | `/approvals` | Danh sách action đang chờ của session hiện tại |
| POST | `/approvals/{action_id}/approve` | Duyệt một action; có thể yêu cầu persistent grant nếu tool cho phép |
| POST | `/approvals/{action_id}/reject` | Từ chối một action đang chờ |
| GET | `/approval-grants` | Liệt kê persistent approval grant |
| DELETE | `/approval-grants/{tool_name}` | Thu hồi grant theo tool và scope |
| POST | `/todos/proposals` | Stage đúng một Todo-create preview deterministic; chỉ được remote write profile mở |
| GET | `/todos`, `/memories`, `/profile`, `/notes`, `/calendar`, `/scheduled`, `/morning-briefings`, `/tools` | Dữ liệu |

## Cấu trúc

```
tro-li-ca-nhan/
├── src/
│   ├── composition.py             # Project-root settings/path + bridge wiring
│   ├── core/
│   │   ├── agent.py               # Agent façade và orchestration
│   │   ├── agent_tool_selection.py # Session/data filter + route narrowing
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
│   │   ├── cloud_handoff_api.py   # DTO/auth cho Orchestrator handoff
│   │   ├── research_api.py        # DTO/auth cho Kho nghiên cứu local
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
│   │           ├── assistant-response-policy.js # Response nào được phép đọc
│   │           ├── speech-input.js # Dictation allowlist, không tự submit
│   │           ├── speech-recognition-adapter.js # On-device fail-closed
│   │           ├── speech-output-state.js # Language/rate/chunk bounds thuần
│   │           ├── speech-synthesis-adapter.js # Local voice only, fail-closed
│   │           ├── speech-output.js # TTS lifecycle + half-duplex microphone
│   │           ├── voice-command-registry.js # Wake phrase + rule allowlist
│   │           ├── voice-command-parser.js # Parser deterministic thuần
│   │           ├── voice-dialogue-parser.js # Reply theo đúng trạng thái
│   │           ├── voice-approval-state.js # Bind đúng một approval mới
│   │           ├── voice-approval-bridge.js # Capability quyết định một lần
│   │           ├── voice-command-actions.js # Command → capability inject
│   │           ├── voice-command-requests.js # Canonical local write proposal
│   │           ├── voice-command-controller.js # Vòng đời microphone/wake
│   │           ├── cloud-handoff.js # Specialist execution controller
│   │           ├── specialist-execution-channel.js # Local/manual/cloud policy
│   │           ├── cloud-handoff-confirmation.js # PUBLIC confirmation guard
│   │           ├── cloud-handoff-operation.js # Chặn request handoff chồng nhau
│   │           ├── cloud-handoff-request.js # Workflow -> backend request cũ
│   │           ├── cloud-handoff-state.js # Chỉ active handoff ID
│   │           ├── cloud-handoff-view.js # Safe advisory renderer
│   │           ├── research-intent-registry.js # 8 intent + field descriptor
│   │           ├── research-form-state.js # Immutable state/validation thuần
│   │           ├── research-request-builder.js # Form -> objective/constraints
│   │           ├── research-dynamic-form.js # Renderer/binding field động
│   │           ├── mentor-plan-request.js # Brief Mentor -> objective/constraints
│   │           ├── language-coach-registry.js # Registry ngôn ngữ hỗ trợ
│   │           ├── language-coach-request.js # Brief coaching -> objective/constraints
│   │           ├── research-library.js # Search/read controller
│   │           ├── research-library-view.js # Text-only research renderer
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
│   ├── integrations/
│   │   └── orchestrator_cloud.py  # Fixed subprocess/stdio bridge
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
│   │   ├── backup.py              # Snapshot/verify/restore orchestration
│   │   ├── backup_archive.py      # Strict JSON + encrypted envelope
│   │   └── backup_errors.py       # Stable bounded BackupError
│   ├── tools/                     # Built-in tools và execution metadata
│   ├── mcp/                       # MCP client, policy binding và server local
│   └── integrations/              # Telegram, notifier, Google
├── tests/
│   └── js/                         # Frontend contract bằng Node built-in
└── data/               # SQLite, notes, tokens
```

### Quy ước mở rộng module

- `composition.py` là nơi duy nhất sở hữu default source layout, project-root
  path resolution và default Orchestrator bridge. Domain module không tự suy
  ra workspace/CWD. Test có thể truyền `Settings` hoặc bridge tường minh.
- `Agent` là façade điều phối. Logic routing deterministic đặt trong module
  routing; session/data visibility và route narrowing đặt trong
  `agent_tool_selection`; giới hạn/replay đặt trong `run_safety`; thực thi tool
  đặt trong `tool_executor`. Không đưa các trách nhiệm này trở lại `agent.py`.
- `backup.py` điều phối snapshot/verify/restore; strict JSON, KDF và AES-GCM
  envelope thuộc `backup_archive.py`. `BackupError` được re-export để giữ public
  import compatibility.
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
- Form nghiên cứu giữ registry, state/validation, request builder và DOM
  renderer trong các module độc lập. Thêm intent bằng descriptor và test của
  domain; không đưa mapping prompt trở lại `cloud-handoff.js` hoặc HTML.
- Lệnh giọng nói mới phải được thêm bằng exact rule trong
  `voice-command-registry.js`, mapping thuần trong parser/executor và test đi
  kèm. Không fallback một câu không nhận diện sang LLM, không nối trực tiếp
  mutation API và không đưa logic command vào `app.js`. Reply duyệt/tiếp tục
  phải nằm trong `voice-dialogue-parser.js`; binding approval phải đi qua
  `voice-approval-state.js`, không chọn action theo vị trí hoặc “mới nhất”.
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
