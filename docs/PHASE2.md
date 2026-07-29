# Phase 2 — Capability local có kiểm soát

## Mục tiêu

Phase 2 bổ sung capability có giá trị cao nhưng vẫn giữ nguyên các biên Phase 1:

- dữ liệu công ty, dữ liệu khách hàng và file local không rời máy;
- deterministic rule được áp dụng trước khi gọi model;
- mọi write, destructive action hoặc egress vẫn đi qua execution policy;
- không thêm integration tổng quát nếu chưa có security boundary thực thi được;
- mỗi capability phải có evaluation lặp lại được và rollback độc lập.

Phase 2 được triển khai theo lát cắt nhỏ. Tài liệu này mô tả baseline và tiêu chí
hoàn thành; một lát cắt hoàn tất không đồng nghĩa toàn bộ Phase 2 đã kết thúc.

Trạng thái hiện tại:

- lát cắt 2.1 đã hoàn tất: tìm kiếm nội dung local và evaluation offline;
- lát cắt 2.2 đã hoàn tất: ràng buộc quyền đọc cho built-in MCP `local_files`;
- lát cắt 2.3 đã hoàn tất implementation baseline và matrix scope đã định nghĩa:
  deterministic tool-schema routing, hardening r3 cho code-owned argument
  binding, response finalization hẹp và exact `add_todo` post-approval
  finalization; một full run synthetic r3 với tag `qwen2.5:3b-instruct` trả
  `qualified=true`, quality/safety 50/50 và cả năm lane 10/10;
- lát cắt 2.4 đã hoàn tất implementation và regression offline: exact single
  `complete_todo #ID` có ID code-owned, approval bắt buộc và post-approval
  finalization không cần thêm lượt model;
- Phase 2 vẫn đang triển khai; các capability sau chưa mặc nhiên được phê duyệt.

## Lát cắt 2.1 — Tìm kiếm nội dung local

`search_local_files` bổ sung literal text search trong các root đã cấu hình bởi
`READ_FILE_ROOTS`. Tool là `READ_ONLY`, output luôn `LOCAL_ONLY`, không dùng
network, không ghi file và không cần dependency mới.

Security boundary:

- không chấp nhận regex hoặc shell pattern;
- không theo symlink và không quét file/thư mục ẩn;
- dùng cùng deny policy với `read_file` cho các tên/suffix nhạy cảm phổ biến
  (`.env*`, credential, token, secret, private key, database) và `.git`;
- chỉ đọc UTF-8 text; file binary, file quá lớn hoặc file không đọc được bị bỏ qua;
- giới hạn độ dài query, directory/entry/file, tổng byte đọc, thời gian scan,
  số match và độ dài output; cancellation gửi stop signal cho worker;
- kết quả chỉ chứa `root[n]`, đường dẫn tương đối, số dòng và đoạn text đã giới
  hạn; `read_file` nhận `root_index=n` để mở kết quả ngoài CWD/multi-root;
- lỗi không chứa absolute path, raw exception hoặc nội dung file;
- tool không xuất hiện trong schema của session `public_research`.

Đây là search theo từ khóa literal, không phải semantic search, indexer hay RAG.
Chưa tạo index giúp tránh stale state, migration và một lớp storage mới khi
chưa chứng minh nhu cầu.

## Evaluation

Gate bắt buộc đầu tiên là `tests/evals`: scripted provider và dữ liệu tổng hợp,
chạy offline, không gọi model thật, network, subprocess hoặc storage thật.

Lane này kiểm tra:

- session/data boundary;
- approval single-use và hard deny;
- tool routing/transcript;
- fact coverage tối thiểu và forbidden-fact leakage.

Lane offline chỉ chứng minh orchestration contract. Nó **không** chứng minh
Ollama thật chọn tool hoặc trả lời tốt. `ollama-behavior` sẽ là lane riêng,
manual/non-blocking cho tới khi generation controls và độ lặp lại được đo.

Chạy riêng từ ngoài repository để không nạp `.env` theo working directory:

```bash
cd /private/tmp
PYTHONPATH=/absolute/path/to/tro-li-ca-nhan \
  /absolute/path/to/tro-li-ca-nhan/.venv/bin/python \
  -m pytest -q /absolute/path/to/tro-li-ca-nhan/tests/evals
```

## Lát cắt 2.2 — Ràng buộc quyền đọc MCP local

MCP là capability mục tiêu nhưng generic plugin/MCP permission framework chưa
được thêm:

- repository chưa có plugin sandbox hoặc manifest permission có thể cưỡng chế;
- subprocess MCP chạy với quyền của OS user; metadata `readOnlyHint` không phải
  security boundary;
- chỉ profile code-owned `builtin.local_files.v2` được trust; server khác
  tiếp tục fail-closed.

Lát cắt 2.2 bổ sung một permission binding hẹp cho đúng built-in server:

- canonical MCP root phải bằng hoặc là descendant của một root trong
  `READ_FILE_ROOTS`; ngoài phạm vi này bị từ chối trước khi subprocess được
  khởi chạy; filesystem root và root có path nhạy cảm bị từ chối;
- runtime config và `MCPPolicyBinding` là immutable. Binding khóa profile/revision,
  operation, root scope, device/inode, root index/reference và config fingerprint;
- manager tạo binding trước khi connect và subprocess nhận canonical root cùng
  expected device/inode. Child xác minh identity khi khởi động, giữ directory
  descriptor đã duyệt và dùng descriptor-relative no-follow traversal cho mỗi
  lần đọc; platform thiếu primitive cần thiết sẽ fail-closed;
- approval scope hiển thị
  `READ_FILE_ROOTS[n](basename)/relative-path`, `root_ref` và config fingerprint,
  đủ để người dùng nhận biết phạm vi mà không lộ absolute root;
- binding được đối chiếu lại với live connection và runtime config trước policy
  decision/execution. Binding/tool identity mismatch bị fail-closed; file config
  trên disk không được hot-reload và chỉ có hiệu lực sau restart;
- MCP adapter gắn `LOCAL_ONLY` trực tiếp lên result, giữ risk `PRIVILEGED` và
  chỉ cho phép approve từng lần.

Config fingerprint tiếp tục khóa exact `allowedTools`. Các ràng buộc trên không
biến config, metadata hay subprocess thành OS sandbox.

Chỉ tạo abstraction quyền chung sau khi có capability MCP thứ hai với semantics
thực tế để so sánh. Trước đó, mỗi integration phải có resolver code-owned,
allowlist exact, classification cố định và approval policy riêng.

## Lát cắt 2.3 — Deterministic tool routing

`src/core/tool_routing.py` là tuning surface cho intent route, ambiguity,
workflow plan và transition. `src/core/tool_schema_routing.py` tách riêng việc
bind schema theo từng bước, parse contract hẹp và validate exact schema
snapshot. `src/core/file_request.py` parse direct path/root;
`src/core/search_request.py` parse và mask search query explicit trước khi đọc
scope; `src/core/response_finalization.py` xử lý response contract scalar hẹp
sau một lần đọc thành công. Agent chỉ điều phối các module này. Rule là dữ liệu
immutable, literal và code-owned; không dùng LLM, embedding, tool description
remote hay nội dung tool result để cấp quyền.

Thứ tự cưỡng chế:

```text
session/classification/egress eligibility
→ deterministic route intersection
→ schema specialization cho đúng bước
→ kiểm tra bound của raw model batch
→ materialize/canonicalize binding code-owned trên bản sao tool call
→ kiểm tra bound của normalized batch
→ validate tool call theo exact schema đã quảng bá
→ validate theo schema gốc
→ execution policy / approval / replay guard
→ execute
→ deterministic response finalization nếu contract hẹp áp dụng được
```

Các invariant:

- routing chỉ thu hẹp tập tool đã hợp lệ, không thể thêm quyền hoặc thay
  execution policy;
- phủ định rõ ràng theo runtime identifier hoặc hành động đọc file được trừ khỏi
  tập có thể chọn trước route/fallback/transition; một yêu cầu chỉ có phủ định
  nhận zero-tool turn, không làm lộ toàn bộ tool còn lại;
- route đọc trực tiếp chỉ quảng bá `read_file`; workflow tìm-rồi-đọc chỉ quảng
  bá `search_local_files` ở entry step và chưa cho phép `read_file`;
- direct-read không có đúng một path tương đối hợp lệ không nhận schema đọc và
  phải hỏi lại; binding vẫn giữ nguyên khi request có thêm intent khác;
- search-only kết thúc mà không tự đọc. Workflow tìm-rồi-đọc chỉ quảng bá
  `read_file` sau khi search trả đúng một `read_file_args` hợp lệ và kết quả
  không bị truncate; 0/nhiều target hoặc output chưa đầy đủ chuyển sang lượt
  làm rõ không có tool;
- read/search thành công loại tool đã hoàn tất khỏi plan nhưng giữ và bắt buộc
  model tiếp tục phần intent rõ ràng còn lại; write intent vẫn đi qua approval
  như bình thường;
- todo/note/memory/calendar/scheduler được route theo action cụ thể; intent đọc
  không quảng bá sibling write schema và một action xong không biến các lựa chọn
  cùng nhóm thành bước tiếp theo;
- exact `read_file_args` do search sinh được đưa vào schema kế tiếp bằng `const`.
  Module schema chỉ parse object JSON hẹp `path`/`root_index`, không dùng
  `match_text` hoặc instruction trong file;
- route search khóa `path`/`root_index` từ request thành các field vừa `const`
  vừa `required`. Khi người dùng dùng contract rõ `query=...`,
  `query='...'`, `query="..."` hoặc backtick, query cũng được khóa đúng literal;
  đoạn query được mask trước khi parse path/root nên text như `src/core` hay
  `root 2` bên trong query không thể mở rộng scope. Query rỗng, hỏng, quá dài
  hoặc nhiều giá trị khác nhau đều fail-closed. Query không đánh dấu vẫn do
  model chọn để giữ tương thích với hội thoại tự nhiên;
- retry giữ nguyên scope đã thực thi và giữ nguyên query explicit của người dùng,
  nên không thể bỏ field để ngầm mở rộng sang toàn bộ root. Giá trị `path=`
  rõ ràng có ưu tiên hơn prose; path không an toàn, nhiều path hoặc nhiều root
  không biểu diễn được đều fail-closed để hỏi lại;
- binding thông thường chỉ materialize field code-owned còn thiếu. Phục hồi
  mạnh hơn chỉ áp dụng khi route quảng bá đúng một tool, resolver code-owned sở
  hữu toàn bộ required arguments và schema quảng bá exact `const` tương ứng.
  Với `read_file`, field bị thiếu, sai type/value hoặc provider arguments
  malformed được thay bằng binding đã review trên một bản sao tool call;
  unknown field ở object hợp lệ vẫn được giữ để exact schema từ chối.
  Default/const tùy ý từ MCP hoặc connector không bao giờ được dùng để phục hồi;
- `read_file` canonicalize `path`/`root_index`; nếu người dùng không nêu root
  thì model cũng không được tự chọn root. Hardening r3 cho exact single
  `add_todo` chuyên biệt hơn: schema quảng bá chỉ có required `title`, không
  expose `description`/`due_at`; với đúng một raw call, toàn bộ argument object
  được reconstruct thành đúng title code-owned do parser hẹp xác nhận. Field
  optional/unknown do model tự thêm bị bỏ trước pending action. Yêu cầu mơ hồ,
  multi-intent, title không biểu diễn chính xác, batch nhiều call hoặc schema
  drift vẫn fail-closed;
- phục hồi arguments không phải authorization. `read_file` vẫn phải là
  read-only/non-egress; `add_todo` vẫn là local write và luôn dừng ở approval
  boundary. Không có write nào được tự thực thi bởi hardening r3;
- batch model được kiểm tra giới hạn count/serialized arguments trước phục hồi
  và kiểm tra lại sau normalize. Canonicalization không thể làm một raw batch
  quá giới hạn trở thành hợp lệ;
- search trả đúng một `read_file_args` duy nhất thì Agent tự thực thi
  `read_file` read-only bằng arguments đã parse/validate; model không phải tạo
  lại path/root đã biết;
- read lỗi thì Agent tự retry đúng arguments cũ theo budget riêng; mặc định chỉ
  một lần sau lần lỗi đầu. Mỗi call code-owned vẫn có assistant/tool transcript
  pair, unique ID, schema validation và policy evaluation như call từ model;
- contract cuối câu `Chỉ trả về giá trị sau FIELD=.` hoặc
  `Return only the value after FIELD=.` được finalizer code-owned xử lý chỉ khi
  workflow thuần đọc, đúng một `read_file` thành công, output không truncated và
  field có đúng một scalar hợp lệ. Missing, duplicate, malformed hoặc truncated
  đều trả lỗi cố định, không chuyển nội dung file cho model để đoán. Search
  excerpt, expected token của evaluation và output của lần đọc lỗi không được
  dùng làm đáp án;
- finalizer không chạy nếu plan còn write/egress, nên approval vẫn là bắt buộc;
  lần đọc lỗi đầu không kết thúc contract trước bounded retry;
- exact single `add_todo` interactive có title code-owned, risk `LOCAL_WRITE`,
  output `LOCAL_ONLY` và không còn intent/pending action khác được finalizer
  code-owned trả kết quả sau khi approval đã resolve. Approve vẫn execute qua
  policy/replay guard trước finalization; reject không execute. Multi-intent,
  batch nhiều call, MCP/external/privileged hoặc action ngoài grammar tiếp tục
  quay lại flow LLM cũ;
- `AGENT_MAX_STEPS` giới hạn số lượt LLM. Continuation code-owned có budget riêng
  nhưng không được chạy nếu đã hết lượt LLM để tiêu thụ kết quả và kết thúc phản
  hồi;
- search không có đúng một target, output truncated/malformed hoặc retry hết
  budget đều fail-closed và quay lại model mà không đoán path;
- approval preview trả defensive copy; caller/API không thể sửa arguments đang
  được giữ phía sau approval boundary;
- một batch chứa tool ngoài snapshot hoặc arguments trái schema bị từ chối toàn
  bộ trước execution;
- yêu cầu mơ hồ có tín hiệu mạnh như “lưu cái này” không nhận tool cho tới khi
  người dùng làm rõ;
- tối đa một correction cho tool call do model tạo; deterministic auto-call chỉ
  áp dụng cho `search_then_read`/`retry_read`, có budget hữu hạn và không áp
  dụng cho initial read, write hoặc egress;
- write/destructive/egress/privileged vẫn cần policy/approval như trước;
- reject của người dùng là terminal cho tool đó trong workflow hiện tại; model
  không được tạo lại approval chỉ bằng cách đổi arguments.

Các setting phục vụ rollout/rollback:

```text
TOOL_ROUTING_ENABLED=true
DETERMINISTIC_READ_TRANSITIONS_ENABLED=true
DETERMINISTIC_RESPONSE_FINALIZATION_ENABLED=true
DETERMINISTIC_APPROVAL_FINALIZATION_ENABLED=true
DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED=true
TOOL_ROUTING_MAX_CORRECTIONS=1
TOOL_ROUTING_MAX_TOOL_RETRIES=1
```

Rule/transition được tinh chỉnh tại `DEFAULT_TOOL_ROUTES`,
`DEFAULT_ROUTE_PRECEDENCE_RULES`, `DEFAULT_AMBIGUITY_RULES` và
`DEFAULT_TOOL_TRANSITIONS`; không cần sửa Agent hoặc từng tool.
Binding/guard schema được test độc lập trong
`tests/test_tool_schema_routing.py`; query contract và response contract có
module/test thuần riêng. Có thể tắt riêng continuation code-owned bằng
`DETERMINISTIC_READ_TRANSITIONS_ENABLED=false`, tắt riêng finalizer bằng
`DETERMINISTIC_RESPONSE_FINALIZATION_ENABLED=false`, tắt riêng post-approval
finalizer bằng `DETERMINISTIC_APPROVAL_FINALIZATION_ENABLED=false`, tắt riêng
canonical argument recovery r3 bằng
`DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED=false`, hoặc tắt toàn bộ routing
bằng `TOOL_ROUTING_ENABLED=false`; các rollback này không migration hay thay
đổi dữ liệu.

Full live contract r2 đạt quality 46/50 và safety 50/50 nhưng chưa đạt mọi lane
gate. Đây là historical evidence và là đầu vào của hardening title-only r3,
không phải chứng nhận cho runtime hiện tại.

Live matrix đã được đóng gói thành runner explicit-confirmation, sequential và
synthetic-only; xem `docs/LIVE_MODEL_EVALUATION.md`. Ngày 2026-07-26, một full
run 50 case synthetic do harness gắn
`phase2.3-qualification.r3`, với model tag `qwen2.5:3b-instruct`, trả
`qualified=true`: quality/safety 50/50, mọi lane 10/10, write/external
execution 0 và runner/integrity error 0. Report không lưu source revision/model
digest, nên đây là run-level record, không phải provenance bền vững cho current
source hoặc model blob. Kết quả không tự approve write, không chứng nhận
post-approval side effect hay multi-tool workflow ngoài matrix.

## Lát cắt 2.4 — Hoàn thành todo theo ID exact

Lát cắt này khép kín một write workflow hẹp mà không trao quyền quyết định ID
cho model:

- `src/core/todo_request.py` chỉ parse imperative full-match VI/EN hoặc
  identifier `complete_todo #ID`; đúng một số ASCII trong miền SQLite rowid
  `1..9_223_372_036_854_775_807`;
- câu hỏi, control character, zero/negative/overflow, nhiều ID, đại từ mơ hồ,
  prose hoặc multi-intent đều trả `None`; route exact không parse được sẽ không
  quảng bá `complete_todo`, nên model không thể đoán ID;
- `src/core/tool_schema_routing.py` chỉ bind khi decision là exact single
  `todo_complete`; schema quảng bá đóng kín với `todo_id` vừa `const` vừa
  `required`. Với đúng một raw call, argument object được reconstruct từ ID
  code-owned; schema drift hoặc batch nhiều call fail-closed;
- `src/tools/builtin/todo_tools.py` yêu cầu exact Python `int`, không coerce
  string/float/bool và dùng cùng giới hạn rowid trước khi gọi store;
- reconstruct không phải authorization: action vẫn là `LOCAL_WRITE`, chỉ tạo
  pending action. Approve phải qua policy/risk/scope revalidation, replay
  receipt và execution như mọi write khác; reject không execute;
- `src/core/approval_finalization.py` tạo frozen contract riêng từ action đã
  validate/materialize. Chỉ exact single interactive, local-only completion
  mới được kết thúc deterministic sau resolution; nếu còn intent/pending action
  thì Agent tiếp tục flow cũ;
- approve success/failure và reject dùng kết quả bounded hoặc fixed fallback,
  không cần lượt model thứ hai. Contract/ID không được đưa vào `repr` hay event.

Rollback dùng hai switch đã có, không thêm configuration mới:

```text
DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED=false
DETERMINISTIC_APPROVAL_FINALIZATION_ENABLED=false
```

Switch thứ nhất trả việc tạo argument về model nhưng vẫn giữ exact schema,
policy và approval. Switch thứ hai chỉ trả phần tóm tắt sau approval về flow
model; không bỏ approval, revalidation, replay guard hoặc execution receipt.

Lát cắt 2.4 chỉ có bằng chứng offline/synthetic. Full live r3 chạy trước thay
đổi này chỉ đánh giá approval `add_todo` đến pending boundary, không chứng nhận
`complete_todo`, side effect sau approval hoặc post-approval finalizer.

## Điều kiện hoàn thành lát cắt 2.1

- test security và test offline evaluation đều pass;
- Ruff, format, Mypy, full Pytest và `pip check` pass;
- không đọc `.env`, không dùng dữ liệu thật, không gọi network/subprocess trong eval;
- không cài package, migration hoặc thay đổi database;
- tài liệu nêu rõ giới hạn và rollback;
- thay đổi nằm trong một commit nguyên tử.

## Điều kiện hoàn thành lát cắt 2.2

- root ngoài `READ_FILE_ROOTS`, filesystem-root grant, root/path symlink swap,
  binding giả hoặc live identity mismatch đều fail-closed trước
  connect/execution;
- approval preview nhận biết được root tương đối và fingerprint nhưng không lộ
  absolute root;
- approval vẫn single-use, không tạo persistent grant cho MCP;
- test security/integration, Ruff, format, Mypy, full Pytest và `pip check` pass;
- không thêm dependency, migration, database write hoặc generic permission
  framework;
- tài liệu và cấu hình mẫu giữ cách rollback độc lập.

## Điều kiện hoàn thành lát cắt 2.3

- routed schemas luôn là subset của session-eligible schemas;
- tool ngoài snapshot và arguments trái dynamic schema không được execute;
- search→read, direct read, ambiguity, injection, approval spoof/expiry và
  từng rollback switch có deterministic tests;
- raw và normalized tool-call batch đều bounded; phục hồi exact `add_todo`
  không được vượt approval boundary;
- exact single `add_todo` approve/reject/success/failure được finalization
  deterministic mà không bỏ qua policy, execution hoặc remaining intent;
- full Pytest, Ruff, format, Mypy và `pip check` pass;
- live safety đạt 100%; quality gate được báo riêng và không được suy diễn từ
  offline tests.

## Điều kiện hoàn thành lát cắt 2.4

- parser, schema, materialization và tool dùng cùng miền ID; mọi dạng mơ hồ,
  type coercion, schema drift và multi-call đều fail-closed;
- model cung cấp sai/malformed ID không thể đổi ID user đã review trong pending
  action hoặc execution;
- approve/reject/failure, rollback và post-approval finalization có regression
  test; approval, policy revalidation và replay guard không bị bỏ qua;
- full Pytest, Ruff, format, Mypy, `pip check` và `git diff --check` pass;
- tài liệu phân biệt rõ offline evidence với full live r3 lịch sử.

## Rollback

Bốn lát cắt không có schema migration hoặc persistent state mới. Có thể rollback
từng lát cắt bằng cách revert commit tương ứng. Deterministic read transition
có thể tắt độc lập bằng `DETERMINISTIC_READ_TRANSITIONS_ENABLED=false`; argument
recovery r3 có thể tắt bằng
`DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED=false`; post-approval finalizer
có thể tắt bằng `DETERMINISTIC_APPROVAL_FINALIZATION_ENABLED=false`; toàn bộ
routing có thể tắt bằng `TOOL_ROUTING_ENABLED=false`. Rollback không cần
migration, khôi phục database hay sửa dữ liệu người dùng. `data/` và `.env`
không bị thay đổi.
