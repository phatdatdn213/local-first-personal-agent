# Backup và restore dữ liệu local

## Phạm vi

Backup v1 là snapshot local được mã hóa, chỉ chứa:

- một SQLite snapshot nhất quán của `DATA_DIR/assistant.db`;
- các file Markdown được đúng bảng `notes` trong snapshot tham chiếu.

Trước khi đóng gói, read-only vault scanner đối chiếu snapshot SQLite với
managed Markdown hiện tại. Metadata drift, managed orphan, missing/wrong path,
symlink, hardlink, size, UTF-8 hoặc permission không hợp lệ làm backup dừng
trước khi tạo archive. Scanner không sửa hoặc tự nhận file.

SQLite snapshot bao gồm todo và metadata lifecycle local của chúng
(`archived_at`, `remind_at`) khi bảng metadata đã được khởi tạo. Reader hiện tại
vẫn chấp nhận archive v1 cũ chưa có bảng metadata này. Chiều ngược lại không
được cam kết: binary cũ có thể từ chối archive mới chứa bảng tùy chọn này.
Lịch sử `morning_briefings` cũng là bảng optional: archive cũ chưa có bảng vẫn
hợp lệ, còn snapshot mới được backup cùng SQLite local.

Projects & Goals là một optional schema set versioned để giữ tương thích với
archive legacy. Nếu snapshot có bất kỳ bảng Project nào, validator yêu cầu đủ
`schema_migrations`, `projects`, `project_milestones` và
`todo_project_relations`, cùng receipt `projects_goals=1`. Snapshot nửa
migration bị từ chối. Restore giữ nguyên toàn bộ Project/Milestone/Todo relation
trong SQLite; nó không tự chạy migration trên archive legacy.

Activity History cũng là optional schema set versioned. Nếu snapshot có bất kỳ
Activity artifact nào, validator yêu cầu đồng thời `todos.completed_at`,
`focus_sessions`, `daily_focus_targets` và receipt `activity_history=1`.
Snapshot nửa migration bị từ chối. Backend Focus history/daily targets được
backup; browser `localStorage` cũ vẫn không được import hoặc đưa vào archive.

Backup không chứa và restore không cấp lại:

- `.env` hoặc giá trị biến môi trường;
- Google credentials/token;
- `mcp_servers.json`;
- `approval_grants.json`;
- `scheduler_receipts.json`;
- log, cache, source code, model Ollama;
- conversation history, pending approval hoặc session đang nằm trong RAM.
- Markdown unmanaged và toàn bộ `.obsidian`.
- trạng thái Pomodoro, Focus Session, Daily Focus/check-in/đóng ngày và báo cáo
  dẫn xuất trong `localStorage` của browser.

Grant và scheduler receipt là trạng thái ủy quyền, không phải dữ liệu cá nhân
thông thường. Khôi phục chúng có thể làm sống lại một quyền đã bị thu hồi, nên
chúng bị loại khỏi format v1.

## Security contract

- Archive có đuôi `.tlbackup`, được mã hóa AES-256-GCM.
- Key được dẫn xuất từ passphrase bằng Scrypt; passphrase không được nhận qua
  command-line argument, `.env`, log hoặc manifest.
- Manifest và toàn bộ payload nằm bên trong lớp mã hóa; AES-GCM xác thực cả
  header canonical và ciphertext.
- Mỗi payload còn có size và SHA-256 để phát hiện lỗi/corruption ở cấp file.
- SQLite được tạo bằng SQLite backup API rồi chạy `PRAGMA quick_check` và kiểm
  tra schema; không raw-copy file database có thể có WAL/journal.
- Archive chỉ nhận allowlist cố định. Restore không dùng `extractall` và từ
  chối traversal, absolute/backslash path, entry trùng theo Unicode/casefold,
  symlink, non-regular entry, compression lạ và dữ liệu vượt quota.
- File archive, database và note được đặt permission `0600`; thư mục staging
  và notes vault được đặt `0700`.
- Backup không được ghi đè file có sẵn và không được đặt bên trong `DATA_DIR`
  hoặc `NOTES_DIR`.

Passphrase tối thiểu 12 ký tự. Mất passphrase đồng nghĩa không thể phục hồi
archive; ứng dụng không có backdoor hoặc recovery key.

## Điều kiện vận hành

Backup/restore là maintenance command trực tiếp, không phải Agent tool, MCP tool
hay API endpoint. Trước khi chạy:

1. Dừng CLI chat, API/dashboard, Telegram và scheduler. Nếu Morning Briefing
   LaunchAgent đã được cài, `bootout` đúng job trước khi tiếp tục.
2. Chắc chắn không có process khác dùng cùng `DATA_DIR`/`NOTES_DIR`.
3. Giữ archive trên storage local/private. Archive có thể chứa file công ty
   hoặc dữ liệu khách hàng, nên không tự đưa lên cloud hoặc gửi ra ngoài.

`--confirm-app-stopped` là xác nhận của operator. Maintenance lock ngăn hai lệnh
backup/restore của ứng dụng chạy đồng thời, nhưng phiên bản này chưa cưỡng chế
mọi process cũ phải giữ cùng lock.

## Tạo backup

```bash
tro-li backup \
  --output /duong-dan-local/tro-ly-2026-07-26.tlbackup \
  --confirm-app-stopped
```

CLI hỏi passphrase hai lần bằng hidden prompt. File đích phải chưa tồn tại.
Kết quả chỉ hiển thị snapshot ID, timestamp, số file và tổng byte; không hiển
thị title, note, memory, prompt hay passphrase.

## Verify read-only

```bash
tro-li backup-verify /duong-dan-local/tro-ly-2026-07-26.tlbackup
```

Verify giải mã và kiểm tra toàn bộ header, AEAD, manifest, hash, SQLite schema,
integrity và quan hệ DB ↔ note. Lệnh không khởi tạo database, không gọi LLM,
network, MCP hoặc scheduler và không sửa storage hiện tại.

Frontmatter canonical và body mới nhất được giữ byte-for-byte trong archive.
Restore roundtrip phải khôi phục đúng quan hệ một metadata row ↔ một managed
Markdown file; không import Todo/Project thành file và không chạy legacy-note
migration.

Ghi lại `snapshot_id` được verify; restore yêu cầu đúng giá trị này.

## Restore

```bash
tro-li restore /duong-dan-local/tro-ly-2026-07-26.tlbackup \
  --confirm-app-stopped \
  --confirm-snapshot-id SNAPSHOT_ID_DA_VERIFY
```

Có thể chọn đường dẫn rollback mới:

```bash
tro-li restore /duong-dan-local/tro-ly-2026-07-26.tlbackup \
  --confirm-app-stopped \
  --confirm-snapshot-id SNAPSHOT_ID_DA_VERIFY \
  --rollback-output /duong-dan-local/pre-restore.tlbackup
```

Restore thực hiện theo thứ tự:

1. Giải mã và preflight toàn bộ archive trước khi thay đổi target.
2. Nếu target hiện có database, tạo một encrypted pre-restore backup mới bằng
   cùng passphrase. Không có file nào bị overwrite.
3. Stage database và notes; rewrite `notes.file_path` theo `NOTES_DIR` hiện tại.
4. Chuyển scheduled task `pending`/`running` thành `blocked`.
5. Quarantine scheduler receipt hiện tại để task cũ không tái sử dụng quyền.
6. Thay các file được quản lý và verify lại; lỗi trong process sẽ tự rollback.

`approval_grants.json` và credential/token hiện tại được giữ nguyên, không bị
archive ghi đè. Note không được DB quản lý cũng được giữ nguyên; nếu note incoming
đụng tên một file không được quản lý, restore dừng trước khi mutation.

Sau restore, review các task `blocked` và tạo/lên lịch lại nếu vẫn cần. Việc đó
tạo approval/receipt mới thay vì tái sử dụng quyền cũ.
Khởi động ứng dụng một lần để `DataStore.initialize()` bổ sung lại bảng optional
nếu archive legacy chưa có. Chỉ bootstrap lại Morning Briefing LaunchAgent sau
khi database và dashboard đã được kiểm tra.

Riêng Projects & Goals không thuộc bootstrap optional này. Nếu database restore
chưa có schema `projects_goals` v1, phải tạo/verify một encrypted backup mới và
xin approval cho migration explicit; app không được auto-migrate khi startup.
Activity History cũng không thuộc bootstrap; migration v1 chỉ được xem xét sau
Projects v1 và phải lặp lại cùng backup/verify/approval maintenance gate.

## Rollback và giới hạn

- Pre-restore archive là đường rollback bền vững và phải được verify như mọi
  backup khác.
- Lỗi được bắt trong swap window sẽ khôi phục database, note và receipt trước
  đó.
- Mất điện hoặc process bị kill đúng trong swap window nhiều filesystem chưa có
  crash journal tự phục hồi. Giữ pre-restore archive và dừng app là bắt buộc.
- SQLite/note đang dùng trực tiếp vẫn chưa được mã hóa at rest; backup archive
  được mã hóa không thay thế FileVault/full-disk encryption.
- Session history và pending approval trong RAM không thể restore.
