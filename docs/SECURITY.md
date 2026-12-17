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

- Phase 16.0–16.4 checkpoint 2 thêm access profile server-owned, fail-closed trước route handling.
  `LOCAL_FULL` và pilot `TAILNET_READ_ONLY` đều dùng exact method/path matrix;
  unknown route/method trả safe code `access_profile_denied`. Remote read chỉ cho
  dashboard/health, từng static asset hiện hữu, `GET /todos`, `GET /calendar` và
  ba exact Projects GET. Projects/Calendar response được minimize và bound;
  mutation vẫn bị chặn. API key và
  access profile là hai gate độc lập; proxy/Tailscale/`X-Access-Profile` header
  không có authority. Chi tiết inventory và threat model nằm tại root
  `docs/ACCESS_DATA_SCOPE.md`. Capability endpoint có API-key gate và `no-store`;
  dashboard dùng projection để chặn request ngoài profile trước `fetch`, nhưng
  backend vẫn enforce độc lập trước service/model/write.
- Launcher `TAILNET_READ_ONLY` chỉ nhận `API_KEY` lowercase hex đúng 32 ký tự
  và ép LLM/scheduler disabled để remote read không khởi tạo model hoặc
  background write. `LOCAL_FULL` giữ API-key compatibility hiện hữu.
- Phase 16.4 live qualification sau approval data-scope xác nhận active process
  chiếu `tailnet_read_only`, Project/Calendar refresh ổn định và logical database
  checksum không đổi. Operator xác nhận iPhone/Mac đọc cùng canonical store;
  đây không phải replication. Backend/foreground Serve đã dừng sau Phase 16.5,
  trong khi Notes, Inbox, Briefing/scheduled và Profile/memory vẫn bị exact
  allowlist chặn. Phase 18 sau đó chỉ mở hai Activity Review GET trong
  `TAILNET_WORK_WRITE`; Activity mutation vẫn deny.
- Phase 16.5 thêm `TAILNET_TODO_WRITE` nhưng chỉ cho deterministic Todo-create
  preview và exact session-bound approve/reject. Launcher bắt buộc verify
  encrypted backup trước Uvicorn, tắt LLM/scheduler; `Always allow`, `/chat`,
  approval grants và mọi domain mutation khác vẫn deny. Approval receipt được
  consume trước persistence, nên replay/uncertain result không retry và không
  duplicate write. Live approve-once qualification đã tạo/verify encrypted
  backup trước write, tăng database đúng một row, xác nhận canonical equality
  trên Mac/iPhone rồi dừng Serve/backend; listener và Serve config đều false.
- Phase 17.0–17.2 thêm offline contract `TAILNET_WORK_WRITE`. Profile chỉ kế
  thừa exact read routes, shared one-time approvals và hai direct proposal
  route `POST /projects/actions`, `POST /calendar/actions`; Project/Calendar
  capability được chiếu độc lập. Calendar-local create dùng deterministic
  coordinator, browser không được gửi `source`/`sync_google`, backend luôn ghim
  `source=local`, `sync_google=false`. `/chat`, Calendar update/delete và
  persistent approval vẫn bị cấm.
- Phase 18 thêm capability Activity-read độc lập bằng exact
  `GET /activity-history/schema-status` và `GET /activity-history/review`.
  Browser chỉ chiếu read/write state từ server projection; header không cấp
  quyền và backend tiếp tục deny `POST /activity-history/actions`. Review
  deterministic, `narrative=null`, response bounded; LLM/Cloud/Google không nằm
  trên call path. Runtime qualification sau approval riêng đạt canonical
  Mac/iPhone equality, zero mutation/write/external call và full cleanup.
- Phase 19 thêm `inbox_read` và `inbox_capture` độc lập. Work profile chỉ mở ba
  Inbox GET và `POST /inbox/actions`; deterministic remote service chỉ nhận
  bounded text capture. Browser/proxy/model không cấp authority; review/archive/
  conversion/voice/file, persistent approval và `/chat` vẫn deny. Receipt được
  consume trước persistence, replay không ghi lần hai. Runtime approve-once đã
  tăng đúng một canonical Inbox row rồi cleanup; conversion/model/Cloud/
  external call bằng `0`.
- Phase 20 thêm `inbox_triage` và `inbox_to_todo` độc lập nhưng không thêm route.
  Discriminator validation, canonical reread, receipt consume, CAS và transaction
  là backend authority; `inbox_to_note`/`inbox_to_project`, permanent delete,
  model/Cloud và browser-generated authority tiếp tục deny. Runtime terminal sau
  approved restore tăng Todo/conversion đúng `+1`, Mac/iPhone canonical equality
  và full Serve/backend cleanup.
- Phase 21 thêm bounded runtime runner cho exact `TAILNET_WORK_WRITE` plan.
  Fingerprint bind profile/port/data scope/expected request-action/backup/server/
  Serve/cleanup/TTL; plan-only không đọc `.env`, Keychain, runtime hoặc network.
  Runtime không nhận secret qua argv và chỉ giữ safe status/counter. Backup phải
  verify trước backend, health/capability phải đạt trước private Serve; signal,
  timeout, failure và terminal completion đều cleanup exact owned process group,
  loopback port và Serve config. JSON structural status fail-closed trước hidden
  Foreground entry; Funnel/public exposure, retry, restore, key rotation, replay
  và domain write không nằm trong runner.
- Phase 22 mở exact Notes reads (`GET /notes`, `GET /notes/{slug}`) và hai
  discriminator `convert_inbox_to_note`/`link_inbox_to_project` trên Inbox POST
  hiện hữu. Notes list có limit/offset bounds và không trả `file_path`; detail
  chỉ đọc managed regular file với no-follow, hard-link/size/UTF-8 checks.
  Inbox→Note dùng một SQLite transaction cho metadata/conversion/state và xóa
  file đã stage nếu transaction lỗi; Inbox→Project bind lại canonical Inbox,
  Project title và status ngay lúc persistence và chỉ ghi relation. Receipt được
  consume trước persistence; reject/replay/Always-allow fail-closed. Runtime
  terminal ghi đúng sáu action đã fingerprint, model/Cloud/external bằng `0` và
  cleanup toàn bộ owned backend/Serve/port/config.
- Phase 23 không thêm route: exact inventory giữ `54`. Work profile mở Todo
  lifecycle, Calendar local update/delete, Activity target/Focus write và
  Morning Briefing/scheduled read bằng discriminator code-owned. Calendar luôn
  local, `sync_google=false`; scheduled mutation, permanent delete, `/chat`,
  model, Cloud và external send fail-closed. Profile/memory remote write là
  intentionally disabled vì privacy. Browser không mang active session của
  domain trước vào Activity proposal mới; approval vẫn bind session/action do
  backend mint và receipt vẫn one-time.
- Phase 24 thêm exact macOS operator lifecycle, không mở route/domain. Login và
  scheduled-backup LaunchAgent chỉ chứa code-owned argv, không environment,
  API key hoặc passphrase. Runtime bind loopback, derives exact local Tailnet
  DNS host vào in-memory host allowlist, kiểm tra Serve/Funnel trước activation,
  và chỉ stop label/process do nó sở hữu. API non-static response là `no-store`;
  dashboard giữ CSP, frame/referrer/content-type headers. Scheduled backup dùng
  SQLite online snapshot cùng bounded managed Note files, verify trước bounded
  prune và không bao giờ prune controlled pre-write archive. Restore vẫn cần
  approval mới; restart không giữ/replay pending approval.
- Phase 26 đổi private-runtime LaunchAgent sang `KeepAlive=false`: login vẫn
  start một lần bằng `RunAtLoad`, nhưng startup failure không tự retry backup,
  backend hoặc Serve. Operator `start` xóa stale state và chỉ trả thành công sau
  fresh backend/Serve/profile readiness; loaded-but-dead label không còn được
  chiếu là online. `stop` chỉ ghi cleanup clean sau actual Serve/Funnel probe.
  Work profile mở đúng hai read-only Local-AI status route; browser không nhận
  handoff/Answer authority và hai POST tương ứng vẫn default-deny.
- Phase 25 không mở route/domain và chỉ qualification bằng synthetic data.
  Language Coach, Mentor, Email Draft và Ask My Knowledge bind exact local
  channel/provider/model; model output tiếp tục là advisory và không mang write
  authority. Mentor Todo/Project đi qua approval contract hiện hữu. Email không
  có send action; Knowledge source references chỉ bind vào bounded local context.
  NEEDS_REVIEW không auto-retry, đổi model hoặc fallback Cloud. Visual fixture
  ghi Cloud/domain-write/external/real-data bằng `0` và đã cleanup.
- API chỉ được bind vào `localhost`, `127.0.0.1` hoặc `::1`; config hoặc CLI
  override non-loopback bị reject.
- API dữ liệu và approval mặc định bị tắt nếu chưa cấu hình `API_KEY`.
- API conversation có session ID opaque, TTL và giới hạn số session. Pending
  approval chỉ giải quyết được trong đúng session.
- API/dashboard mặc định `local_assistant`; dashboard khóa selector mode sau
  request đầu và yêu cầu tạo phiên mới để chuyển mode. Response chat công khai
  `session_mode` cùng `effective_classification`.
- Dashboard không nhúng `API_KEY` từ server vào HTML. Sau khi người dùng nhập,
  key được giữ trong site storage của trình duyệt với hạn dùng tối đa 24 giờ để
  dùng cho `X-API-Key`; key hết hạn hoặc sai bị xóa và polling endpoint bảo vệ
  bị dừng. Cơ chế này tiện cho máy local một người dùng nhưng key vẫn có thể
  được xem bởi JavaScript cùng origin hoặc DevTools, nên dashboard không được
  nạp script bên thứ ba và máy/trình duyệt phải thuộc quyền kiểm soát của người
  dùng.
- Speech-to-text trên dashboard fail-closed: chỉ dùng constructor chuẩn
  `SpeechRecognition` khi secure context hỗ trợ `processLocally` cùng
  `available()`/`install()`. Mỗi recognition session đặt
  `processLocally=true` trước `start()`; không dùng
  `webkitSpeechRecognition`, không fallback sang dịch vụ cloud và không gọi
  API của ứng dụng. Trình duyệt không chứng minh được contract này thì toàn bộ
  nút microphone bị khóa.
- Chỉ control text/textarea có `data-speech-input="true"` mới được gắn nút
  **Nói**. API key, secret, prompt/result máy, select, checkbox, số, ngày/giờ,
  control read-only/disabled/hidden đều bị loại. Dynamic form nghiên cứu cũng
  phải gắn allowlist rõ ràng; không tự quét mọi input trong DOM.
- Module speech không lưu audio/transcript trong browser storage, không log,
  không tự submit và chỉ chèn transcript final vào control hiện tại bằng một
  `input` event bình thường. Đổi panel, ẩn trang, sửa tay, disable/remove field
  hoặc đóng trang đều abort session. User vẫn phải review rồi tự bấm gửi/lưu;
  mọi write action phía Agent tiếp tục qua approval hiện có.
- Lệnh giọng nói là capability riêng và **tắt mặc định**. Trạng thái bật chỉ
  nằm trong RAM của tab, không tự khôi phục sau reload/BFCache và bị tắt khi
  dashboard ẩn hoặc đóng. Dictation theo ô và vòng nghe lệnh giành quyền
  microphone độc quyền; bắt đầu một chế độ sẽ abort chế độ còn lại.
- Parser lệnh chỉ nhận transcript final có prefix exact ở đầu câu là `Trợ lý`,
  không nhận `Trợ lí`, substring, fuzzy match hoặc kết quả còn interim. Người
  dùng có thể tách wake phrase và command thành hai lượt trong cửa sổ 8 giây.
  Câu không có wake phrase bị discard mà không đưa transcript vào DOM, storage
  hay log; command không nằm trong allowlist không được chuyển sang LLM. Sau
  khi một lệnh hợp lệ mở hội thoại, chỉ reply theo đúng state mới được nhận mà
  không cần lặp lại wake phrase.
- Global command parser không có rule approve/reject. Contextual dialogue chỉ
  nhận chính xác `Cho phép`/`Cho phép lần này` hoặc `Từ chối` khi lệnh voice vừa
  tạo đúng một approval mới, trước đó không có approval chờ và presentation cho
  phép duyệt. Quyết định được bind bằng opaque action ID, kiểm tra lại qua
  `/approvals`, chỉ gửi `always_allow=false` và capability bị tiêu thụ trước
  network boundary để không tự retry khi kết quả mơ hồ. `luôn cho phép`, câu
  ghép, action stale/multiple hoặc lời duyệt ngoài state đều fail-closed.
- Allowlist voice không có rule xóa dữ liệu, gửi email, gọi connector/MCP, thao
  tác file hay hỏi tự do. Todo và lịch chỉ đi qua exact proposal + approval;
  nghiên cứu chỉ điền form chưa xác nhận. Mỗi lần
  bật có deadline tuyệt đối 15 phút, quota 120 recognition session/20 lệnh và
  exponential backoff tối đa 8 giây cho session im lặng. Deadline được kiểm
  tra lại trước mỗi restart để không tự tiếp tục sau khi máy sleep quá hạn.
- Wake phrase **không xác minh người nói**. TV, video, loa hoặc người ở gần máy
  có thể phát đúng từ kích hoạt và reply trong cửa sổ hội thoại; UI phải hiển
  thị cảnh báo này và người dùng phải chủ động bật/tắt. Đây không phải cơ chế
  authentication; vì vậy voice approval chỉ áp dụng cho local add-Todo/lịch đã
  bind, một lần, và không được mở rộng sang xóa, gửi hay quyền lâu dài.
- Đọc câu trả lời là capability browser tùy chọn và không cài TTS model trong
  ứng dụng. Adapter chỉ nhận `SpeechSynthesisVoice` có `localService === true`
  và đúng allowlist `vi-VN`/`en-US`; không có voice phù hợp thì fail-closed,
  không dùng default voice hoặc voice remote. Boundary này dựa trên metadata do
  browser cung cấp; browser/OS bị compromise nằm ngoài threat model hiện tại.
- Auto-read mặc định tắt và không persist. Chỉ `data.response` của một request
  chat có `finished=true`, không có pending approval và do người dùng gửi từ
  Chat mới được đánh dấu có thể đọc. Lỗi, session status, Action Center, approval và
  action result luôn xóa candidate TTS. Text chỉ ở RAM, được giới hạn 6.000 ký
  tự, chia đoạn tối đa 280 ký tự và không được đưa vào log, storage hoặc API
  khác. Lượt mới cancel toàn bộ queue cũ; tab ẩn/đóng cũng dừng phát. Mỗi đoạn
  có watchdog 45 giây; thiếu cả callback kết thúc lẫn callback lỗi sẽ cancel
  synthesis và trả UI về trạng thái an toàn.
- TTS, dictation và lệnh “Trợ lý” chạy half-duplex. TTS Chat dừng cả hai đường
  microphone. TTS hội thoại giữ state nhưng recognition đã abort và không được
  mở lại trước callback kết thúc cùng cooldown 500 ms; lỗi/timeout/ẩn trang thì
  dừng fail-closed. Trước khi bật microphone, TTS bị cancel. Điều này ngăn loa
  của dashboard tự kích wake phrase hoặc tự trả lời approval. Âm
  thanh vẫn có thể làm lộ nội dung cho người ở gần máy, nên UI phải cảnh báo và
  không được bật auto-read mặc định. Voice bổ sung do người dùng tự tải qua
  browser/macOS là dependency hệ thống ngoài ứng dụng.
- Việc tải language pack chỉ xảy ra sau thao tác rõ ràng trên dashboard. Đây có
  thể là kết nối của trình duyệt tới nhà cung cấp browser để lấy model ngôn
  ngữ, nhưng không phải đường gửi audio/transcript của app. Response dashboard
  đặt `Permissions-Policy` chỉ cho microphone và on-device recognition ở cùng
  origin; dashboard tiếp tục không nạp script bên thứ ba.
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
- Chuỗi Daily Focus tự nối các pha Pomodoro hoàn toàn trong browser. Mỗi phiên
  gồm phần tập trung và phần nghỉ ngay sau đó; auto-run chỉ kết thúc sau phần
  nghỉ cuối. State v4 chỉ giữ ID Todo, ID chuỗi, ngày local, số lượt tập trung
  còn lại và cờ đang chờ nghỉ; không đọc description, file, memory hoặc dữ liệu
  khách hàng. Nó không cấp thêm
  quyền cho Agent và không thể complete, sửa, gửi hay xóa Todo. Pause chỉ treo
  chuỗi; reset, skip, đổi cấu hình và day boundary đều fail-closed bằng cách hủy
  auto-run. Nếu Todo không còn active trong focus hoặc break đang chạy, budget
  được hạ về đúng phiên hiện tại để hoàn tất phần nghỉ rồi mới dừng; hệ thống
  không bắt đầu thêm focus mới cho Todo đó.
- Mỗi đợt Daily Focus có một `runId` local riêng. Tiến độ chỉ tăng khi Focus
  completion mang `runId` thuộc kế hoạch và có receipt xác nhận phần nghỉ ngay
  sau đó đã kết thúc. Reset/hủy trong giờ nghỉ, Pomodoro thủ công hoặc tập trung
  tự do không thể bị cộng nhầm chỉ vì trùng Todo. Các đợt và receipt kết thúc
  sớm được merge append-only theo ID; sửa nội dung mục tiêu không sửa ngân sách
  của đợt đang dở, còn kết thúc sớm cần thao tác và xác nhận rõ từ người dùng.
- State v3 được migrate sang v4 và key v3 được giữ làm rollback snapshot khi đã
  tồn tại. Tab còn chạy code cũ chỉ ghi key v3 nên không thể ghi đè state v4.
- Reflection và bước tiếp theo không được đưa vào trace/log/model. Dữ liệu
  Daily Focus chưa mã hóa, không thuộc SQLite/`.tlbackup`, nên browser profile
  và FileVault vẫn là boundary bảo vệ at-rest. Xóa site data sẽ xóa dữ liệu
  này.
- Daily Focus v4 đọc state v3/v2/v1, chỉ ghi sang key v4 và giữ các key cũ làm
  snapshot rollback. Snapshot cũ không nhận cập nhật mới và vẫn là dữ liệu
  local chưa mã hóa.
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

## AI bên ngoài / Cloud handoff

Dashboard chỉ gọi một subprocess Orchestrator local bằng exact argv và bounded
JSON qua stdio; không dùng shell, OpenAI provider chung, history/memory hoặc
cloud credential. Mọi endpoint handoff bắt buộc `API_KEY` đã cấu hình ngay cả
khi general API auth được tắt, và response luôn `no-store`.

Browser gửi objective/constraints/workflow và thao tác xác nhận PUBLIC; server
mới tạo `classification_source=user_confirmed`, action và binding code-owned.
Prompt chỉ xuất hiện sau scanner của Orchestrator. Người dùng phải tự gửi sang
ChatGPT, nên không có network egress tự động trong luồng manual. DTO HTTP không
chứa packet, provider/model, idempotency key, fingerprint dưới dạng field điều
khiển top-level hoặc low-level error. Exact prompt/result envelope vẫn chứa
fingerprint để bind kết quả. Validation lỗi không echo raw pasted result.

Kết quả cloud được strict-parse/validate và render bằng `textContent`/DOM node;
không đưa vào model memory/tool loop, không tạo approval và không có quyền
write/delete/send. API thật còn fail-closed cho tới khi có adapter và activation
receipt độc lập. Chi tiết: [`docs/CLOUD_HANDOFF.md`](CLOUD_HANDOFF.md).

## Kho nghiên cứu Obsidian

Dashboard dùng reader tách biệt với tool ghi. Reader chỉ nhận note đã đăng ký
trong SQLite có tag `research`, slug UUID code-owned và exact path trực tiếp
dưới `NOTES_DIR`; nó không glob hoặc scan vault. Root được bind bằng directory
descriptor và leaf được mở no-follow; symlink, hardlink, file không thường,
invalid UTF-8, sai frontmatter hoặc quá size cap đều fail closed.

`POST /research-notes/search` và `GET /research-notes/{id}` luôn cần `API_KEY`
đã cấu hình, kể cả khi general API auth tắt. Response `no-store` chỉ chứa DTO
allowlist; không có path, slug, raw row hoặc tên vault. Query nằm trong request
body và validation error không echo input. Dashboard render content/source bằng
`textContent`, không tạo HTML hoặc link. Nội dung chỉ để người dùng đọc, không
tự đi vào Qwen, cloud handoff, memory hoặc tool loop.

Obsidian Sync/iCloud/Dropbox và community plugin nằm ngoài quyền kiểm soát của
Agent. Không đặt dữ liệu công ty/khách hàng trong vault có sync hoặc plugin
không tin cậy; file local vẫn là plaintext và cần full-disk encryption.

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
  app process hiện không giữ cùng OS lock. Manual backup/restore vẫn yêu cầu
  dừng runtime. Phase 24 scheduled backup là path read-only riêng: SQLite backup
  API tạo snapshot rồi thu đúng managed Note files được snapshot tham chiếu;
  remote Note edit/delete vẫn khóa. Restore không dùng online path và luôn cần
  dừng runtime + approval. Power loss đúng lúc restore swap qua nhiều filesystem
  cần dùng pre-restore archive để phục hồi thủ công.
- Telegram vẫn là integration tùy chọn và chưa được live-test trong Phase 1.
- File `.env` hiện tại cần permission `0600`; application không tự mở hoặc
  thay đổi nội dung file này.
- `constraints-dev.txt` mới là version snapshot base+dev cho Python 3.13,
  chưa có hashes/multi-platform lock, optional-extras lock hoặc security
  advisory scan.
