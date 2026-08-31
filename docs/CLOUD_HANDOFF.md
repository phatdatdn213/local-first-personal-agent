# AI chuyên gia / Specialist handoff trên dashboard

## Trạng thái hiện tại

Dashboard đã nối với `orchestrator-agent` qua một bridge subprocess local,
versioned JSON qua stdio. Trợ lý cá nhân không import code nội bộ của
Orchestrator, không gọi model trực tiếp và không giữ cloud credential.

- Handoff thủ công tới AI cho từng specialist độc lập: **ĐÃ HOẠT ĐỘNG**.
- Foreign Language Coach qua Local LLM: **ĐÃ QUALIFY LIVE** ngày 2026-08-08
  với adapter Ollama loopback được ghim vào `qwen2.5:3b-instruct`.
  Qualification trả `state=completed`, `execution_channel=local`, result
  contract hợp lệ và không retry/fallback.
- Hạ tầng DAG/dependency bền vững: **ĐÃ CÓ TRONG ORCHESTRATOR**,
  nhưng dashboard chưa expose `TaskRun` ghép nhiều specialist.
- Cloud API tự động: **CHƯA ĐƯỢC KÍCH HOẠT**. Dashboard và contract đã có
  kênh riêng, nhưng adapter thật, credential và activation receipt chưa có nên
  không thể bật chỉ bằng API key.
- Fake cloud provider có trong mã Orchestrator để test offline, bị từ chối mặc
  định và không có switch trên dashboard.
- Không cần cloud API key hoặc package mới cho luồng thủ công. Dashboard vẫn
  bắt buộc một `API_KEY` local đã cấu hình để bảo vệ các endpoint handoff.

Hai thư mục cần là sibling trong cùng workspace:

```text
AI-Agent/
├── tro-li-ca-nhan/
└── orchestrator-agent/
```

Lệnh chạy Trợ lý không đổi:

```bash
cd /path/to/AI-Agent/tro-li-ca-nhan
source .venv/bin/activate
python -m src.interfaces.cli serve
```

Sau đó mở `http://127.0.0.1:8000/dashboard`, nhập API key dashboard và chọn
**Thêm → AI chuyên gia**.

## Luồng sử dụng

```text
Chọn một specialist độc lập
  -> nhập brief hữu hạn phù hợp với nghiên cứu, Mentor, luyện ngoại ngữ hoặc email
  -> browser chuyển câu trả lời thành objective + constraints hữu hạn
  -> chọn kênh được workflow hỗ trợ
     -> Local LLM: Personal Assistant gọi bridge local, Orchestrator kích hoạt
        đúng adapter/model đã ghim, gọi model rồi strict-validate kết quả
     -> Cloud API: chỉ chạy khi adapter và activation an toàn đã được cấu hình;
        nếu chưa có thì fail-closed, không tự chuyển sang local hoặc luồng khác
     -> AI thủ công: xác nhận PUBLIC, sao chép exact prompt và dán JSON AI trả về
  -> lưu kết quả riêng của specialist
  -> dashboard render kết quả advisory bằng text/DOM an toàn
```

Bốn workflow độc lập được allowlist:

- `public_research/read`: nghiên cứu dữ liệu công khai;
- `learning_plan/draft`: Mentor lập lộ trình học/nghiên cứu có nhịp thực hiện,
  mốc kiểm tra và phiên đầu tiên; không tự tra cứu web hoặc thay đổi dữ liệu;
- `language_practice/draft`: Foreign Language Coach thực hiện một lượt hội
  thoại/sửa câu; không tự chấm phát âm từ transcript và không thay đổi dữ liệu;
- `email_draft/draft`: soạn bản nháp email cho người nhận được nhập rõ ràng,
  không có quyền gửi.

Bốn specialist không phải các bước cố định của cùng một workflow. Nếu một task
sau này thật sự cần
nghiên cứu rồi soạn email, `TaskRun` sẽ để Orchestrator lập plan, lưu
`ResearchResult` riêng và chỉ chuyển projection cần thiết cho email specialist.
Chuỗi này không phải một workflow hard-code trên dashboard.

### Form nghiên cứu theo mục đích

Form `public_research` không chia theo lĩnh vực như tiếng Anh, Data hay tâm
linh. Người dùng nhập chủ đề tự do rồi chọn một trong tám mục đích; mỗi mục
đích chỉ mở những câu hỏi cần thiết:

| Mục đích | Câu hỏi bổ sung chính |
|---|---|
| Hiểu một chủ đề (`understand`) | Trọng tâm, độ sâu và có cần ví dụ thực tế |
| Tìm nguồn để học một kỹ năng (`learn_skill`) | Kết quả thực hành, thời gian học và loại nguồn cần tìm |
| Chuẩn bị kiến thức cho lộ trình (`learning_plan`) | Kiến thức nền, nguồn và điều kiện cần trước khi chuyển sang Mentor |
| So sánh lựa chọn (`compare`) | Các lựa chọn, tiêu chí và hoàn cảnh để khuyến nghị |
| Tìm thông tin mới nhất (`latest`) | Khoảng thời gian, số kết quả và mức độ trưởng thành của thông tin |
| Kiểm chứng một nhận định (`fact_check`) | Nhận định, bối cảnh và tiêu chuẩn bằng chứng |
| Khám phá nhiều góc nhìn (`explore_perspectives`) | Cách cân bằng quan điểm, truyền thống/khu vực và phân biệt niềm tin với bằng chứng |
| Giải quyết một vấn đề (`solve_problem`) | Tình huống, kết quả mong muốn và giới hạn thực tế |

Bốn trường chung luôn dùng là **chủ đề**, **mục đích**, **mức hiểu biết hiện
tại** và **dạng kết quả mong muốn**. Phần **Tùy chọn nâng cao** chứa ngôn ngữ,
nguồn ưu tiên và một yêu cầu bổ sung ngắn. Các lựa chọn này chỉ định hình yêu
cầu nghiên cứu; chúng không cấp thêm quyền cho Agent.

Registry mô tả field là dữ liệu bất biến, state/validation và request builder
là các module thuần tách khỏi DOM. Builder tạo contract v2
`{workflow, objective, constraints, recipient}` với objective tối đa 1.200 ký
tự, tối đa tám constraint và mỗi constraint không quá 500 ký tự. `recipient`
luôn là `null` cho nghiên cứu, Mentor và Language Coach; trường này chỉ hiển
thị, bắt buộc và tối đa 300 ký tự cho `email_draft`.

### Form Mentor

Form `learning_plan` nhận một brief độc lập gồm loại kế hoạch, chủ đề, kết quả
mong muốn, trình độ hiện tại, số tuần, số phiên mỗi tuần, số phút mỗi phiên,
cách tiếp cận, ngôn ngữ, kiến thức nền tùy chọn và tối đa ba yêu cầu bổ sung.
Module thuần chuyển toàn bộ brief thành `objective + constraints` hữu hạn để
scanner phía server kiểm tra mọi trường trước khi tạo prompt.

Kết quả `learning_plan_result.v1` có mục tiêu, nhịp thực hiện, 1–8 giai đoạn,
tiêu chí hoàn thành, phiên đầu tiên, câu hỏi tự đánh giá, câu hỏi cần specialist
nghiên cứu xử lý riêng và lưu ý an toàn. Mentor không tuyên bố đã nghiên cứu,
không tự gọi tool và không tự tạo Todo/Lịch.

### Form Foreign Language Coach

Workflow `language_practice` dùng registry ngôn ngữ riêng để không gắn logic
vào tiếng Anh. Phiên bản đầu chỉ kích hoạt English (`en`); thêm ngôn ngữ sau
được thực hiện bằng một profile registry mới và qualification tương ứng, không
cần tạo Agent khác.

Brief gồm ngôn ngữ đích, hệ và mức trình độ do profile ngôn ngữ khai báo, chế
độ luyện, chủ đề/tình huống, câu người học muốn nói, mức sửa lỗi, ngôn ngữ giải
thích, độ dài câu trả lời và yêu cầu bổ sung. English v1 dùng CEFR. Một handoff
hiện tương ứng một lượt coaching. Kết quả
`language_coach_result.v1` có câu trả lời, phản hồi cho người học, các sửa lỗi,
cụm từ hữu ích và câu hỏi tiếp theo. Specialist chỉ nhận transcript nên không
được tuyên bố đã nghe hoặc chấm phát âm. Dashboard mặc định chọn Local LLM;
người dùng có thể chọn Cloud AI API khi kênh đó thật sự sẵn sàng. Local không
yêu cầu xác nhận egress vì dữ liệu không rời máy; Cloud vẫn bắt buộc xác nhận
dữ liệu được phép gửi ra ngoài. Hai kênh không tự fallback cho nhau.

Do grammar Ollama không hỗ trợ đầy đủ JSON Schema canonical, schema transport
local dùng một projection cấu trúc hữu hạn. Trường `learner_feedback` hiện
chọn một trong ba câu phản hồi an toàn, không rỗng; vì vậy trường này ít cá
nhân hóa hơn các phần còn lại. Canonical schema vẫn nằm trong prompt và toàn
bộ kết quả vẫn qua strict `language_coach_result.v1` validation trước khi
dashboard hiển thị.

Kết quả chính được render bằng plain text có giữ xuống dòng, nên các lựa chọn
như hướng dẫn từng bước, bài học, checklist hoặc so sánh vẫn giữ được cấu trúc
cơ bản mà không cần render HTML/Markdown không tin cậy. Các kết luận và nguồn
tham khảo vẫn hiển thị riêng theo schema nghiên cứu hiện hữu.

Với `public_research`, prompt v2 gắn ngày tham chiếu do Orchestrator local cấp,
bắt buộc AI dùng web read-only và yêu cầu mỗi kết luận phải có nguồn
PUBLIC đã thực sự mở. Nếu AI không có khả năng tra cứu web, nó phải trả
failure envelope thay vì trả lời theo trí nhớ. Dashboard sẽ giải thích trường
hợp này bằng ngôn ngữ tự nhiên và không hiển thị mã lỗi kỹ thuật.

Dashboard chỉ đặt mục tiêu, yêu cầu bổ sung và ngày tham chiếu trong bản xem
trước dễ đọc. Exact prompt vẫn có phần binding và JSON Schema để Orchestrator
kiểm tra kết quả; phần này nằm trong **Nội dung đầy đủ được sao chép** và mặc
định được thu gọn. Nút sao chép luôn lấy toàn bộ exact prompt, không chỉ phần
đang hiển thị. Nếu parser không xác minh được bản xem trước từ contract
canonical, nút sao chép tự động sẽ bị khóa theo hướng fail-closed.

Định dạng prompt v3 tổng quát cho phép `dependency_results` chứa kết quả
PUBLIC đã được kiểm tra từ một bước trước. Parser dashboard vẫn
kiểm tra projection hữu hạn
(1–4 bước, step ID duy nhất, hash 64-hex, output printable và tổng output tối
đa 12 KB), nhưng bản xem trước chỉ hiển thị **số lượng** context; không render
lại raw output. Raw context chỉ nằm trong exact prompt thu gọn cần sao chép cho
AI. Đây là contract hạ tầng cho task composition tương lai, không
biến bốn specialist hiện tại thành một workflow chung.

Giá trị form, prompt và kết quả không được lưu trong `localStorage` hoặc
`sessionStorage`. Đổi bất kỳ trường nào sau khi xác nhận sẽ bỏ xác nhận PUBLIC
và yêu cầu người dùng đọc lại. Browser chỉ giữ `execution_id` opaque 32-hex
trong đúng tab để resume sau refresh. Key v2 tách khỏi key `handoff_id` cũ để
không diễn giải nhầm state. Dashboard có thể nhận execution ID mới từ
lifecycle tổng quát, nhưng public UI hiện chỉ tạo task một specialist. State
thật nằm trong hai SQLite store của Orchestrator tại
`.runtime/cloud-handoff.sqlite3` và `.runtime/specialist-dispatch-v2.sqlite3`.

## Ranh giới bảo mật

- Mọi endpoint `/orchestrator/cloud/*` bắt buộc server đã cấu hình `API_KEY` và
  request có đúng `X-API-Key`, kể cả khi API đọc local khác được cấu hình mở.
- Browser không được gửi `classification_source`, action, provider, model,
  packet, database path hoặc credential. Fingerprint không phải field điều
  khiển top-level; exact prompt/result envelope vẫn chứa fingerprint để bind
  kết quả. Backend tạo binding code-owned sau thao tác xác nhận PUBLIC rõ ràng.
- Nội dung có marker file công ty, dữ liệu khách hàng, secret, local path hoặc
  source reference bị chặn trước khi tạo handoff.
- Form theo mục đích không tự phân loại dữ liệu và không làm nội dung trở thành
  PUBLIC. Người dùng vẫn phải xác nhận rõ ràng; backend scanner và policy vẫn
  là lớp quyết định fail-closed trước khi tạo prompt.
- API chỉ trả DTO allowlist. Record, packet, idempotency key, provider/model và
  error code nội bộ không được serialize ra HTTP. Handoff thất bại chỉ trả một
  `failure_reason` đã allowlist để dashboard ánh xạ sang câu giải thích tự nhiên.
- Validation error không echo raw prompt hoặc JSON người dùng vừa dán.
- Response cloud dùng `Cache-Control: no-store`. Dashboard có CSP, frame deny,
  `nosniff` và referrer policy.
- Kết quả từ model là dữ liệu không đáng tin cậy và chỉ có quyền advisory. Nó
  không tự gọi tool, tạo approval, ghi file, gửi email hoặc thay đổi Todo.

Local LLM chỉ kết nối tới literal loopback `127.0.0.1:11434`, không dùng proxy,
DNS, redirect, tool call hay retry sang model khác. Không có cloud/network
egress ra ngoài máy trước khi người dùng chủ động gửi prompt thủ công hoặc
chọn một Cloud API đã được kích hoạt an toàn. **Sao chép prompt** chỉ là tiện
ích clipboard; người dùng vẫn có thể đọc lại hoặc dừng luồng.

## Module

```text
tro-li-ca-nhan/
  src/integrations/orchestrator_cloud.py   Fixed subprocess/stdio adapter
  src/interfaces/cloud_handoff_api.py      DTO, auth, error projection
  src/interfaces/static/js/
    cloud-handoff.js                       UI controller
    specialist-execution-channel.js       Local/manual/cloud policy
    cloud-handoff-confirmation.js          Reset xác nhận khi nội dung đổi
    cloud-handoff-copy.js                  Sao chép nguyên exact prompt
    cloud-handoff-operation.js             Khóa một thao tác mạng tại một thời điểm
    cloud-handoff-request.js               Chọn builder theo workflow
    cloud-handoff-state.js                 Chỉ giữ active execution ID v2
    cloud-handoff-view.js                  Text-only result renderer
    cloud-prompt-preview.js                Strict parser cho bản xem trước
    research-intent-registry.js            8 intent nghiên cứu + field descriptor
    research-form-state.js                 State/validation thuần, fail-closed
    research-request-builder.js            Form -> objective/constraints hữu hạn
    research-dynamic-form.js               Render/bind field động an toàn
    mentor-plan-request.js                 Brief Mentor -> objective/constraints hữu hạn
    language-coach-registry.js             Registry ngôn ngữ được kích hoạt
    language-coach-request.js              Brief coaching -> objective/constraints hữu hạn
    handoff-review-center.js               Read-only filter/page/detail controller
    handoff-review-view.js                 Plain-text safe metadata projection
  src/interfaces/static/css/
    ux-cloud-handoff.css

orchestrator-agent/
  src/orchestrator_agent/cloud_handoff_cli.py  Strict stdio composition root
  src/orchestrator_agent/specialist_dag_coordinator.py
  src/orchestrator_agent/specialist_dispatch_lifecycle.py
  src/orchestrator_agent/specialist_dispatch_store.py
  src/orchestrator_agent/cloud_handoff.py      Policy/workflow
  src/orchestrator_agent/cloud_handoff_store.py
```

HTTP surface:

| Method | Endpoint | Vai trò |
|---|---|---|
| `GET` | `/orchestrator/cloud/status` | Manual/API availability |
| `POST` | `/orchestrator/cloud/handoffs` | Tạo manual execution và exact prompt |
| `GET` | `/orchestrator/cloud/handoffs/{execution_id}` | Resume bước hiện tại |
| `POST` | `/orchestrator/cloud/handoffs/{execution_id}/result` | Validate JSON và cập nhật execution |
| `GET` | `/orchestrator/cloud/executions` | List current lifecycle; state filter và bounded pagination |
| `GET` | `/orchestrator/cloud/executions/{execution_id}` | Safe read-only lifecycle detail |

## Giới hạn còn lại

- Language Coach v1 tạo đúng một lượt độc lập qua Local LLM hoặc handoff thủ
  công. Local LLM đã qualification cho một lượt synthetic; hội thoại liên
  tục, tự chuyển lượt, lưu lịch sử bài học và phát ngay câu trả lời theo voice
  profile chưa được triển khai hoặc qualification.
- Kết quả validated được lưu trong Orchestrator và hiển thị trên dashboard;
  chưa đưa trở lại vòng suy luận Qwen hoặc memory của Trợ lý. Cần một ingress
  `untrusted advisory` riêng trước khi cho model tiếp tục xử lý kết quả.
- API cloud thật chưa được expose qua dashboard và chưa có adapter/credential/
  activation receipt. Không tái dùng
  OpenAI provider chung của chat vì đường đó có history/retry và không có exact
  handoff state.
- Dashboard chưa có `TaskRun`: không nhận graph, specialist, action hoặc
  dependency tùy ý từ browser. Khi phát triển phần này, Orchestrator phải
  lập plan, mỗi specialist phải lưu output riêng và dashboard mặc định chỉ
  hiển thị kết quả cuối; intermediate result chỉ hiển thị trong chi tiết
  audit/debug.
- Đã có danh sách/detail read-only và filter `NEEDS_REVIEW`. Chưa có
  xóa/retention/resolution UI vì current lifecycle chưa có legal transition
  tương ứng; thiết kế đó cần approval riêng.
