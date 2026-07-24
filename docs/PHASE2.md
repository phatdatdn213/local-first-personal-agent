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

## Rollback

Hai lát cắt không có schema migration hoặc persistent state mới. Có thể rollback
từng lát cắt bằng cách revert commit tương ứng. Riêng lát cắt 2.2 chỉ thay runtime
trust/binding contract; rollback không cần migration, khôi phục database hay sửa
dữ liệu người dùng. `data/` và `.env` không bị thay đổi.
