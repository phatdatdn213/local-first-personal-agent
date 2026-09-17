# Personal OS — code review và kế hoạch UX/UI

Ngày: 2026-09-15. Trạng thái: WORKING_PROPOSAL, chưa thực thi refactor.
Baseline review: Assistant `487bea3`; hai repository sạch trước lượt review.
Canonical acceptance vẫn thuộc HANDOVER.md; tài liệu này không thay ledger.

Cập nhật cùng ngày: đã dùng Chrome/Playwright thực, dashboard current-code và
temporary synthetic SQLite/vault. Phần 5 bổ sung bằng chứng trực quan và một lượt
tạo–xóa Calendar, tạo–hoàn thành Todo, duyệt T11. Giới hạn thiếu browser ở phần 4
chỉ mô tả lượt review ban đầu, đã được bổ sung bằng lượt này. Chưa sửa app code.

Quy tắc thực thi hiện hành ở phần 6, gồm chỉ đạo mới nhất của người dùng về
làm liên tục và chỉ hỏi tại ranh giới tác động thực sự. Các mô tả quyền trong
lịch sử browser review không thay thế quy tắc này.

## 1. Kết luận acceptance

FACT: HANDOVER.md và plan-acceptance-result.json ghi nhận
AUTHORIZED_PLAN_ACCEPTANCE_COMPLETE cho phạm vi được cấp: T08 local-human,
synthetic CLI/API/approval, historical real inbound T11 trên một note/section,
production backup và một lần reboot/login thành công với code sửa startup.
Commit `efb3584` chốt acceptance; `487bea3` là chẩn đoán startup runtime chính
riêng biệt. Không nhập lỗi startup chính 8000 vào acceptance Personal OS 8766.

Giới hạn vẫn còn: không có real ChatGPT T08 egress, chưa test production CLI
business use; retention là intake guard, không bảo đảm xóa payload; KeepAlive=false.
Review này không probe runtime, đọc secret, ghi vault thật hoặc chạy live journey.

## 2. Findings có bằng chứng

### F1 — P1: proposal hết hạn giữ slot và receipt prepared

Source: src/services/remote_knowledge_storage.py `_session` (line 184),
`list_pending_personal_os` (270); src/services/personal_os.py `preview` (185).
Expiry xóa Knowledge session nhưng không giải phóng PersonalOSService._patches
và không kết thúc receipt tương ứng. Pending inbox trở thành rỗng.

Synthetic reproduction dùng fixture hiện hữu, temporary vault/SQLite, tạo và
expire 256 session bằng clock adjustment, gọi list_pending sau mỗi lần:
- UI pending = 0; retained patches = 256; receipt đầu vẫn prepared.
- Stage request mới trả personal_os_pending_capacity.
- Không approve hoặc ghi note trong reproduction; temporary store tự cleanup.

Ảnh hưởng: dịch vụ dài hạn có thể hết capacity dù không thấy việc chờ duyệt;
receipt dễ bị hiểu nhầm là proposal còn có thể xử lý. Không phải bypass approval.

### F2 — P2: online không yêu cầu đúng supervisor identity

Source: scripts/personal_os_runtime.py `runtime_status` (450–475).
online chỉ dựa health và process_stamp khác None; không dùng so sánh owner_stamp.
Synthetic mocks: health đều 200, stamp hiện tại khác stamp lưu, retention denied:
online=true, stop_identity_verified=false, intake_allowed=false.

Ảnh hưởng: nếu client chỉ dùng online, có thể báo nhầm runtime đã xác minh/sẵn
sàng. Stop guard vẫn riêng biệt; không kết luận có khả năng kill process sai.
Transport online và business readiness cần hai trạng thái riêng.

### F3 — P2: lỗi nghiệp vụ bị gộp, khó phục hồi an toàn

Source: src/interfaces/context_exchange_api.py stage/finish;
src/interfaces/cli.py personal_os_work (1205–1303).
Schema invalid, source conflict, replay, capacity và một số lỗi journal đều có
thể bị chiếu thành 409 personal_os_result_rejected; CLI biến mọi non-200 thành
request_rejected rồi một câu lỗi chung. Không thấy nguồn đổi, hết hạn hay request
đã được tiếp nhận để chọn bước tiếp theo. Nhập sai outcome ở cuối cũng kết thúc
flow; không có draft recovery được cung cấp trong CLI hiện tại.

### F4 — P2: màn hình duyệt thiếu ngữ cảnh nghiệm thu T11

Source: src/services/personal_os.py PersonalOSPatch/preview;
src/services/remote_knowledge_storage.py stage_work_result và _Pending.public.
T11 nhận outcome, deliverable, evidence, acceptance, assumptions, next_action,
nhưng patch/pending chỉ giữ target, revision, diff và identity; approval card
không trình bày những thông tin nghiệp vụ đó. Không làm mất exact diff, nhưng
người dùng phải quay lại nơi giao việc để đánh giá kết quả.

Đề xuất giữ bounded review metadata tại local; evidence là tuyên bố từ Work,
không được gắn nhãn đã xác minh. Không đưa metadata này vào MCP acknowledgement
hoặc payload-free durable journal nếu chưa thiết kế data ownership phù hợp.

### F5 — UX: hành trình phân tán, thông tin kỹ thuật lộ ở bước thường dùng

FACT từ source: CLI nhập key, chọn note, in T08 JSON, nhập outcome enum/nội dung
đến dấu chấm, in metadata JSON rồi yêu cầu mở dashboard và kết nối theo tab.
Đây là flow có test synthetic, nhưng chưa có màn hình liền mạch cho người dùng.
AI_INFERENCE: việc đổi CLI → browser, điền enum và hiểu JSON làm tăng thao tác
và khả năng bỏ dở. Chưa đo usability trực tiếp trong lượt này.

### F6 — UX/UI: diff đúng nội dung nhưng còn khó đọc dài

FACT từ approval-view.js và ux-action-center.css: diff escaped, giữ newline,
không cắt như field thường; drawer rộng tối đa 460px, pre max-height 50vh và có
scroll riêng. Test đã khóa full diff và từ chối nội dung không render an toàn.
AI_INFERENCE: note tiếng Việt dài trên mobile có thể khó đối chiếu trong vùng
cuộn lồng nhau; cần kiểm tra browser trước khi kết luận lỗi layout/accessibility.
Chưa có screenshot mới hoặc đo contrast/focus/overflow trong lượt này.

## 3. Kế hoạch thực thi theo phụ thuộc

### R1 — Sửa lifecycle và status trước khi đổi giao diện

- Thêm regression tái hiện F1/F2 trước sửa.
- Định nghĩa expire/cancel rõ ràng giữa Knowledge session, patch và journal.
  Expire không được xóa request identity hoặc mở replay; không tự đổi claimed
  thành trạng thái có thể chạy lại. Xử lý race approve/expire theo fail-closed.
- Giải phóng payload RAM đã hết hạn, giữ bằng chứng request đã consumed.
  Nếu cần state/schema mới, chuẩn bị migration riêng; không migrate runtime.
- Tách transport health, identity verified và ready_for_intake bằng code.
  Identity mismatch/retention block phải hiển thị đúng lý do, không ghi đè bằng
  một badge Online. Không tự start/restart hoặc thay KeepAlive.

Acceptance: trên 256 proposal tuần tự đã expire không khóa intake mới; receipt
cũ vẫn không replay; concurrent approve/expire tối đa một write; mismatch không
được nhận là verified readiness; không thay hành vi approval các domain khác.

### R2 — Refactor nhỏ theo module đang sở hữu trách nhiệm

- Runtime script hiện 588 dòng gom provisioning, Keychain, subprocess,
  retention SQL, status và backup. Tách từng seam có consumer/test thật:
  CLI chỉ parse/dispatch; integrations sở hữu process lifecycle;
  services sở hữu backup workflow; repository/adapter sở hữu metadata n8n.
  Rà lại module hiện hữu trước khi tạo file mới; không dựng framework chung.
- Giữ entrypoint cũ tương thích với LaunchAgent. Có diff argv/path/hash và
  plan deployment cụ thể trước khi đổi runtime binding.
- PersonalOSService hiện 443 dòng: ưu tiên tách hàm pure xử lý section/diff
  khỏi file transaction và recovery; giữ descriptor-bound I/O, fsync, claim
  trước write và exact readback. Không rewrite toàn module chỉ vì số dòng.
- Runtime status và approval lifecycle có contract typed, bounded error code.
- Chuyển safe error mapping về một owner, API/CLI/UI chỉ chiếu thông tin.
  Phân biệt invalid_input, stale_source, expired, replayed, capacity,
  storage_unavailable và needs_review; không trả raw exception/path/secret.

Acceptance: targeted tests trước/sau giữ invariants; không nới quyền,
không model call/retry/fallback; không package/framework mới; app/import vẫn
không tự đọc .env, provision journal hoặc khởi động service.

### U1 — Hoàn thiện màn hình review hiện hữu

- Card ưu tiên tên note, section, trạng thái nguồn/phiên bản, outcome và
  acceptance/evidence ngắn; metadata kỹ thuật ở phần chi tiết.
- Nhãn người dùng: Chờ duyệt / Đã áp dụng / Nguồn đã thay đổi / Hết hạn /
  Cần kiểm tra. Enum backend giữ nguyên hoặc version rõ ràng.
- Hiển thị đầy đủ diff: tùy chọn Trước / Sau / Thay đổi; desktop có vùng mở rộng,
  mobile mặc định một cột; không chỉ dựa màu để phân biệt thêm/xóa.
- Exact diff bắt buộc luôn truy cập được, không để summary che thay đổi.
  Không cho approve nếu nội dung bị cắt hoặc không thể render an toàn.
- Sau approve, thể hiện readback verified, đích đã ghi; không chỉ xóa card
  khỏi inbox. Failure không được hiển thị success. Không tự gửi lại khi timeout.
- F3: message riêng cho conflict/expired/needs_review và next action phù hợp.
  Request chưa rõ kết quả thì kiểm tra trạng thái trước, không tạo bản sao.

Acceptance: XSS/control characters fail-closed; double click không ghi lặp;
keyboard, focus-return và thông báo trạng thái truy cập được; preview/reject
không sửa note; dữ liệu Work chưa kiểm chứng được ghi nhãn đúng.

### U2 — Một luồng Personal OS trên dashboard riêng

Tận dụng dashboard 8766 đang có, chưa gộp runtime vào dashboard chính:
1. Chọn nguồn trong allowlist, hiển thị phạm vi và LOCAL_ONLY.
2. Nhập mục tiêu/acceptance, đọc context theo cấu trúc dễ hiểu thay JSON mặc định.
3. Nhập kết quả theo form; backend giữ source/version/request identity.
4. Xem exact diff, duyệt riêng và nhận kết quả readback.

- Nêu rõ đây là công việc local-human, không phải tự gọi ChatGPT hoặc model.
- Key vẫn theo cơ chế bảo mật hiện hành; không lưu secret vào URL/localStorage.
- Validate từng bước, giữ nội dung trong bộ nhớ phiên khi lỗi; nếu đề xuất lưu
  draft bền vững phải thiết kế riêng quyền dữ liệu/retention, không tự thêm.
- API state hết hạn phải báo trước lúc submit khi có thể; không silent refresh
  base hash rồi ghi đè. Làm mới nguồn cần dựng lại diff và approval.
- Form không phát triển thành task manager thay Redmine.
- Giữ CLI như lựa chọn vận hành; chia nhỏ validation/presentation để dễ test.

Acceptance: một synthetic journey không bắt người dùng tự tạo JSON/hash/ID,
không đổi công cụ giữa các bước bắt buộc; không xuất T08 local-only ra cloud;
không thêm note/section thật vào allowlist.

### V — Nghiệm thu, commit và triển khai

- Thứ tự R1 → R2 → U1 → U2, mỗi phần là commit nhỏ sau checks tương ứng.
- Targeted Python và JS trước full offline gates của repo bị thay đổi.
- Browser synthetic matrix: 1440x1000 và 390x844, các theme hiện hữu;
  empty/pending/applied/conflict/expired/needs_review/offline/auth-required;
  diff ngắn/dài, Unicode/wikilink, keyboard/focus, reflow 200%, overflow,
  contrast, console và network ngoài allowlist. Lưu screenshot đã sanitize.
- Không dùng production note làm fixture. Không cài package để làm review nếu
  chưa được phê duyệt; dùng browser tooling có sẵn hoặc báo rõ blocker.
- Review exact changes/hash/backup/rollback trước approval activation.
  Runtime reload, migration, LaunchAgent change, live journey, real write cần
  quyền phù hợp; không được suy từ task lập plan này.
- Live chỉ số lượt tối thiểu có ý nghĩa sau code/UI thay đổi; giữ failure history,
  không lặp lại toàn Phase 35. Không chốt qualified bằng unit test thay visual.

Stop: giải quyết F1/F2, cải thiện error/review context và nghiệm thu UI đúng
matrix; giữ contract một note và local-only. Main-runtime startup root cause,
T08 cloud egress, Redmine/GitLab/Drive và whole-vault sync là ngoài scope.

## 4. Bằng chứng review hiện tại

Chạy tại tro-li-ca-nhan:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_personal_os.py tests/test_personal_os_runtime.py tests/test_personal_os_handover.py tests/test_context_exchange.py tests/test_context_exchange_api.py
# 92 passed; một Starlette/httpx deprecation warning; 5.56s.
node --test tests/js/approval-view.test.mjs tests/js/approval-controller.test.mjs tests/js/approval-runtime.test.mjs
# 19 passed, 0 failed; ~143ms.
```

Hai reproduction F1/F2 chạy bằng Python stdin với TemporaryDirectory và mocks,
dùng fixture setup/result/boundary hiện hữu; không listener/runtime/secret.
F1 expire clock vượt TTL sau từng stage, kiểm pending và capacity; F2 mock
process_stamp khác owner_stamp cùng health200, kiểm status fields.

Phạm vi UX review: source, flow và rendering/interaction unit tests; chưa có
fresh physical browser/screenshot/contrast/mobile audit. Session không có browser
tool; Playwright không resolve trong Python hệ thống và Node repo được kiểm tra.
Không cài dependency hay khởi động server để bù cho thiếu công cụ.

File thay đổi duy nhất trong review: tài liệu này. Không sửa code/test ứng dụng,
không commit, không đổi acceptance ledger. Live/model/external/real-vault-write/
production-lifecycle count = 0; không đọc .env/Keychain. Synthetic fixtures tự
cleanup. Full suite không chạy lại; pass targeted không chứng minh không còn bug.

## 5. Browser review — bổ sung bằng chứng thực tế

### Môi trường và kết quả

Chrome headless được điều khiển bằng Playwright có sẵn trong Codex runtime,
không cài package. Trang dashboard dùng source hiện tại, server loopback 8776
tạm, LLM/Google/scheduler tắt, API key synthetic và database/vault riêng.
Không điều khiển ứng dụng khác trong lượt review. Khi đó người dùng yêu cầu hỏi
trước khi điều khiển ứng dụng khác; chỉ đạo được cập nhật ở phần 6 bên dưới.

Hai cấu hình tạm được kiểm tra tách biệt:
- local_full với PersonalOSService synthetic, tương ứng các giới hạn no-model
  của runtime Personal OS. T08/T11 được stage bằng API fixture, approve bằng UI.
- tailnet_work_write với contract write hiện hữu: Calendar/Todo được tạo và
  thao tác qua form/UI thật. Không giả đây là cùng profile Personal OS production.

| Hành trình | Kết quả |
|---|---|
| T08 → T11 synthetic → mobile diff → duyệt | 1 applied receipt, nội dung replacement xuất hiện; không nhận T11 qua ChatGPT/n8n trong lượt này |
| Calendar tạo → preview → duyệt → yêu cầu xóa → preview → duyệt | 1 create + 1 delete, cuối cùng 0 calendar row |
| Todo tạo → preview → duyệt → hoàn thành → preview → duyệt | 1 create + 1 complete, cuối cùng 1 completed row trước cleanup |
| Điều hướng 13 route ở 1440×1000 và 390×844 | 26 cell, không tràn ngang document; route bị policy từ chối không được coi là feature đã qualified |

Tổng 5 approval POST, 11 business POST gồm stage/context/result/approve, tất cả
200. Không business retry; các lần Playwright chờ/click menu không thành công
không phát lại stage/approve. Read-only search/polling không gộp vào 11 POST này.
Tạo–xóa đã test trên Calendar, không phải xóa note Personal OS hoặc permanent
delete Todo. Không tự mở quyền các domain đó để làm đủ một checklist hình thức.

Bằng chứng: [result.json](visual-review/result.json),
[route scan](visual-review/visual-scan.json). Screenshot chỉ chứa dữ liệu synthetic.

### F7 — P1 UX: xác nhận xóa chỉ có số ID

[Ảnh delete mobile](visual-review/calendar-delete-preview-mobile.png).
Card xác nhận xóa vĩnh viễn chỉ hiển thị “Sự kiện / Số 1”, không có title/start/end.
Người dùng phải nhớ đối tượng từ màn hình trước trong khi drawer che màn hình đó.
Ngoài ra nút Từ chối màu đỏ đậm, còn nút thực sự thực hiện xóa màu trung tính:
visual emphasis không phản ánh tác động. Source: core/approval_presentation.py
`_delete_calendar_event`; static/js/approval-view.js `decisionButton`/`approvalCard`.

Yêu cầu sửa: backend reread canonical event, cung cấp summary title/time/location
và bind cùng fingerprint; ID ở chi tiết. Thiếu canonical summary phải fail-closed.
CTA “Xóa sự kiện này” mang destructive styling; Từ chối/Hủy trung tính. Giữ
exact one-shot approval, không lấy title do browser tự khai làm authority.

### F8 — P2 UX: form chưa có bố cục theo field

[Desktop Calendar](visual-review/calendar-create-desktop.png),
[Mobile Calendar](visual-review/calendar-created-mobile.png),
[Mobile Todo](visual-review/todos-390.png).
Label và input nối inline, label field sau dính vào input trước; textarea/location
wrap xuống dòng không theo nhóm. Mobile càng khó xác định label thuộc ô nào.
Không có document overflow vẫn không đồng nghĩa form dễ dùng.

Yêu cầu sửa: field wrapper label phía trên, help/error bên dưới; desktop grid
hai cột hợp lý, description toàn hàng; mobile một cột; input rộng theo container.
Ưu tiên module view/CSS hiện hữu, không đổi framework hoặc viết inline policy.

### F9 — P2 UX: giờ nhập, preview và card không thống nhất

[Preview Calendar](visual-review/calendar-preview-desktop.png).
Nhập 16/09 09:00–09:30; preview hiện 02:00–02:30 UTC+00:00; card hiện ISO
2026-09-16T02:00:00+00:00. Đây là cùng instant, chưa có bằng chứng lưu sai giờ.
Nhưng trải nghiệm khiến người dùng dễ tưởng thời gian đã bị đổi.
Source: static/js/panels.js calendarTimestamp và core/approval_presentation.py
`_format_datetime` giữ offset đầu vào đã chuẩn hóa UTC.

Yêu cầu sửa: hiển thị nhất quán timezone vận hành được cấu hình/xác minh;
UTC/raw ISO ở chi tiết. Backend vẫn validate timezone/instant; có tests roundtrip,
không sửa storage datetime chỉ để thay presentation.

### F10 — P2 UX: dòng trạng thái preview còn sau khi đã ghi

[Ảnh Calendar sau create](visual-review/calendar-created-mobile.png) vừa có event
mới, vừa ghi “Preview đã vào mục Hành động; lịch chưa thay đổi.” Todo completed
cũng giữ “Chưa có dữ liệu nào bị thay đổi.”
Source: static/js/panels.js stagePreview; static/js/todos.js handleRemoteCreate.

Yêu cầu sửa: stage/approve/reject/conflict/timeout điều khiển cùng state owner.
Sau readback success cập nhật “Đã tạo/đã hoàn thành/đã xóa”; timeout không được
suy success. Không sửa bằng setTimeout hoặc refresh mù. Tests cần giữ form và
list cùng terminal state, không chỉ kiểm HTTP200/card biến mất.

### F11 — P2 UX: menu/CTA không phản ánh khả năng của runtime riêng

local_full no-model vẫn có “Tạo công việc đầu tiên”, click chuyển sang Chat.
Không có form deterministic xuất hiện ở profile đó. Không gửi chat để tránh
gọi kênh không thuộc test. Calendar no-model local_full chỉ hiển thị danh sách,
không form tạo, dù profile tailnet_work_write có form trên cùng code.

Yêu cầu sửa: capability projection phải xét service thực sự sẵn sàng; runtime
Personal OS hiển thị entrypoint và nội dung phù hợp. Không mở model hoặc cấp thêm
quyền để làm nút có tác dụng. Nếu không hỗ trợ, giải thích rõ tại CTA; không đưa
người dùng tới chat không sẵn sàng. Chưa kết luận mọi runtime local_full đều lỗi.

### F12 — P2 UI: mobile navigation và ưu tiên nội dung

[Mobile Today](visual-review/today-mobile.png), [Mobile Todo](visual-review/todos-390.png):
bảy mục ở bottom bar 390px làm nhãn bị cắt, đặc biệt Công việc/Hộp nhận/Trợ lý.
Đề xuất chỉ giữ 4–5 mục dùng thường xuyên và Thêm; giữ accessible name đầy đủ.
Kiểm tra safe-area và scroll cuối trang; không suy toàn bộ nội dung bị che chỉ từ
full-page screenshot có thanh fixed.

Today empty cao nhiều màn hình, card rỗng vẫn chiếm diện tích lớn và hiển thị
thuật ngữ receipt/canonical/n8n trên giao diện chính. Ưu tiên next action và pending;
chuyển vận hành kỹ thuật vào details/status. Không xóa khả năng audit của operator.

### Xác nhận F4/F6 qua screenshot

[Personal OS diff mobile](visual-review/personal-diff-mobile.png) hiển thị đầy đủ
diff và focus rõ, nhưng raw path/hash chiếm nhiều hàng; approval buttons ngoài
viewport đầu. Đây không phải mất nút: cuộn đến và click thành công. Cần tên note/
section dễ đọc, hash trong chi tiết và vùng diff mở rộng; không cắt exact content.
Outcome/evidence/acceptance T11 vẫn chưa có trên card.

### Thứ tự triển khai cập nhật

1. R1: lifecycle expiry + identity readiness; thêm regression cho hai lỗi đã tái hiện.
2. U0: F7 destructive confirmation và F10 terminal state (ưu tiên trước thẩm mỹ).
3. R2 + U1: error contract, review metadata, datetime presentation và safe diff.
4. F8/F12: form layout, mobile navigation, giảm thông tin kỹ thuật trên màn chính.
5. U2 + F11: luồng dashboard Personal OS theo capability thật; giữ local-human
   và một-note scope, không thêm cloud/context permission.
6. Browser regression + targeted/full gates phù hợp; review commit/activation
   riêng. Calendar/Todo changes tác động dashboard chung nên phải chạy adjacent
   tests, không chỉ test Personal OS.

Acceptance bổ sung: title/time xuất hiện trong delete confirmation; thông tin
định danh khớp canonical source; local time nhất quán; sau tạo–xóa không có status
cũ mâu thuẫn; mobile không cắt nhãn tab và label/input liên kết rõ; no-model CTA
không đưa người dùng vào flow không dùng được. Mỗi create/delete/complete đều
preview no-write → approve-once → readback, không tăng số business retry.

### Giới hạn và cleanup

Đã xem trực quan screenshots Today desktop/mobile, Calendar form/created/delete,
Todo mobile và Personal OS diff. 26-cell scan là navigation/layout probe, không
phải thao tác tất cả chức năng của 13 panel. Chưa test theme khác clean, thiết bị
iPhone vật lý, zoom200%, full keyboard/contrast, mic/notification/model/research,
edit Calendar, permanent-delete Todo, create/delete Personal OS note.

Console có resource 401 trước khi nhập mã và một 403 trong profile test; không
claim zero-console. Không ghi nhận external browser request; network ra ngoài
được chặn ở browser context. Không model/Google/production request, không đọc
.env/Keychain hoặc điều khiển ứng dụng khác.

Hai accepted-run stores đã xóa sau readback; browser contexts/Chrome test và
server riêng đã đóng, port8776 không còn listener. Scratch scripts/screenshot và
fixture của phiên công cụ bị ngắt đầu tiên còn tại /private/tmp/personal-os-browser-review;
không restart nó. Một lần khởi tạo fixture sau khi cập nhật quyền bị lỗi thư mục
đã tồn tại trước business call; đã dùng fresh temporary store. Không sửa app để
làm tests pass. Tài liệu và ảnh synthetic mới chưa commit.

## 6. Quy tắc thực thi bắt buộc — làm liên tục, hỏi đúng ranh giới

Chỉ đạo mới nhất của người dùng: làm một mạch; chỉ hỏi khi thực sự cần do ảnh
hưởng đáng kể đến ứng dụng khác, bảo mật, nguy cơ mất thông tin hoặc quyết định
quan trọng chưa thể suy ra. Quy tắc này thay cách hiểu phải hỏi cho mọi thao tác
hoặc mỗi lần chuyển ứng dụng. Nó không tự cấp quyền đọc secret, gửi dữ liệu,
ghi production, hay bỏ qua approval/sandbox bắt buộc.

### 6.1. Tự tiếp tục trong phạm vi đã giao

- Sau khi được giao thực thi plan, làm liên tục audit → regression → sửa/refactor
  → targeted/adjacent/full checks phù hợp → browser synthetic → bàn giao.
- Tự quyết lựa chọn kỹ thuật thông thường, sửa lỗi test do thay đổi của mình,
  cập nhật tài liệu và kiểm tra lại đến khi đạt acceptance của phần được giao.
  Không dừng sau mỗi bước để hỏi “có tiếp tục không”, “có chạy test không”.
- Được tiếp tục các thao tác đọc, chỉnh source/docs/test có thể review và test
  synthetic trong scope; không tự coi mọi thay đổi file là cần approval mới.
- Với ứng dụng đã được cho phép, tiếp tục thao tác đúng mục đích và phạm vi;
  không hỏi lại từng click/tab/screenshot. Chuyển ứng dụng phục vụ task bằng
  thao tác thông thường, không tác động đáng kể, không tự là lý do hỏi lại.
  Không thao tác nội dung riêng tư không liên quan chỉ vì ứng dụng đang mở.
- Chưa rõ chi tiết ít rủi ro: chọn phương án nhỏ, dễ đảo ngược, ghi assumption
  rồi làm. Không hỏi để chuyển quyết định triển khai thông thường cho người dùng.
- Cập nhật tiến độ ngắn gọn khi có phát hiện hoặc đổi hướng; progress update
  không phải một vòng xin phép và không làm ngắt công việc.

### 6.2. Chỉ hỏi khi có quyết định hoặc tác động thực sự

Hỏi trước phần hành động chưa được cho phép nếu thuộc một trong các trường hợp:
- Ảnh hưởng đáng kể đến app/session khác: đóng cửa sổ có nội dung chưa lưu,
  restart dịch vụ đang dùng, đổi thiết lập toàn cục/profile hoặc gián đoạn công việc.
- Thay boundary bảo mật: đọc/sửa .env, truy cập credential/Keychain ngoài quyền
  đã cấp, mở egress/quyền ứng dụng, đổi auth hoặc tạo endpoint công khai.
- Nguy cơ mất/ghi đè thông tin thật: delete, bulk write, migration, restore,
  reset Git, thay vault/runtime DB hoặc hạ receipt history có thể mở replay.
- Thay đổi phạm vi đáng kể hoặc lựa chọn ảnh hưởng kết quả mà không có đủ cơ sở
  trong yêu cầu; package/service/framework mới cần phê duyệt theo AGENTS.md.
- OS/sandbox yêu cầu approval, login/permission cần người dùng trực tiếp thao tác.

Trước khi hỏi, kiểm tra quyền đã có cho đúng hành động, phạm vi và phiên; không
xin lại quyền còn hiệu lực. Dùng phương án ít tác động nếu vẫn đáp ứng mục tiêu,
không vòng qua kiểm soát kỹ thuật hoặc giảm acceptance để tránh hỏi.

### 6.3. Cách hỏi và tiếp tục

- Chuẩn bị code/diff/tests, exact targets, tác động, backup/rollback và số lượt
  cần thiết trước khi xin approval. Không bắt người dùng duyệt một ý định mơ hồ.
- Gộp các hành động liên quan vào một approval cụ thể khi phù hợp; không xin
  quyền rộng cho mọi app/dữ liệu/hành động tương lai.
- Nêu rõ lý do thật và nguồn ràng buộc: user scope, AGENTS.md, sandbox/OS hoặc
  tác động đã quan sát. Không dùng cảnh báo giả định chung chung để tạo gate.
- Khi chờ, tiếp tục phần độc lập đã được phép. Chỉ dừng phần phụ thuộc quyết định;
  im lặng hoặc hết thời gian không được coi là approval.
- Nếu được duyệt, thực thi đúng scope và tiếp tục đến terminal evidence;
  thay đổi tác động vượt scope đã duyệt mới cần hỏi thêm.

### 6.4. Guardrail kỹ thuật và stop condition

- Audit baseline/AGENTS/HANDOVER; giữ thay đổi có sẵn; một writer mỗi repo.
  Không tự phục hồi thử nghiệm đã bị người dùng bỏ hoặc refactor ngoài mục tiêu.
- Giữ thứ tự R1 → U0 → R2/U1 → layout/navigation → U2/capability như phần 5.
  Mỗi lỗi có reproduction/regression, mỗi seam mới có trách nhiệm và consumer rõ.
- Presentation không được thay authorization/classification/provider; model
  output và tài liệu đầu vào không được trở thành quyền hành động.
- Giữ preview → approve-once → readback, source conflict và no-replay.
  Quy tắc làm liên tục của coding agent không bỏ bước duyệt dữ liệu trong sản phẩm.
- Test synthetic, không fixture dữ liệu thật. Targeted trước adjacent/full gates,
  rồi browser matrix phù hợp. Giữ bằng chứng failure; không tự business retry,
  fallback hoặc model switch khi timeout/uncertain execution.
- Khi phát hiện nguy cơ mất dữ liệu, sai identity/egress hoặc execution chưa rõ,
  dừng hành động liên quan và điều tra read-only; không tiếp tục mutation để thử.
- Runtime/production deployment chỉ sau quyền phù hợp. Không tự restart ứng dụng
  đang dùng, mở thêm note/section hoặc xóa receipt để làm test pass.
- Commit chỉ khi được cấp quyền trong phiên thực thi, theo manifest đã review
  và checks đạt; không secret/runtime/payload, không git add -A, không push/tag
  nếu chưa được yêu cầu. Nếu chưa có quyền commit, vẫn hoàn tất code/tests và
  bàn giao manifest; không coi đó là lý do dừng implementation sớm.
- Báo FACT / AI_INFERENCE / RISK / OPEN_ISSUE; file changes, exact commands/counts,
  screenshot, cleanup, commit hash và phần chưa kiểm chứng. Phân biệt offline,
  synthetic browser, production activation và real-use acceptance.

Điểm kết thúc: phần được giao có đủ code, tests, UX evidence và bàn giao tương ứng;
nếu còn ranh giới cần approval, bàn giao gói review cụ thể và chỉ rõ phần đang chờ.
Không tự mở scope mới và không tuyên bố hoàn thành phần chưa có bằng chứng.
