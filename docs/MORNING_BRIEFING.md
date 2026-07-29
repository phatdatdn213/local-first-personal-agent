# Morning Briefing local trên macOS

## Mục tiêu và ranh giới

Morning Briefing tạo một bản chụp lịch của ngày hiện tại và gửi một thông báo
chung qua macOS Notification Center. Luồng chạy độc lập:

```text
LaunchAgent
→ morning-briefing-run
→ SQLite local
→ snapshot deterministic
→ osascript / Notification Center
```

Luồng này không khởi động Agent, Ollama, Google Calendar, Telegram, MCP, API
server hoặc dashboard. CLI nhận `data-dir`, timezone và giờ trực tiếp từ
arguments của LaunchAgent; nó không gọi `get_settings()` và không tự đọc
`.env`.

## Hành vi theo giờ bật máy

Policy mặc định là `07:00`, múi giờ `Asia/Ho_Chi_Minh`:

- login hoặc bật máy trước 07:00: command no-op; trigger 07:00 sẽ chạy sau;
- máy ngủ qua 07:00: `launchd` chạy job khi máy thức;
- login hoặc bật máy sau 07:00: `RunAtLoad` chạy job;
- nhiều lần wake/login trong cùng ngày: unique receipt `(local_date, timezone)`
  ngăn tạo và gửi trùng;
- ngày mới có receipt mới; không backfill các ngày cũ.

Nếu process chết sau khi snapshot đã được claim nhưng trước khi trạng thái
notification được ghi, hệ thống không tự replay trong ngày đó. Đây là
**at-most-once** có chủ đích để tránh thông báo trùng; snapshot vẫn có thể xem
trên dashboard.

## Nội dung và quyền riêng tư

Notification chỉ chứa:

- tổng số lịch trong ngày;
- giờ của lịch sắp tới gần nhất, nếu có.

Title, description, location và tên khách hàng không được chuyển vào
`osascript`, stdout/stderr hoặc log. Notification mặc định không phát âm thanh.

Snapshot chi tiết gồm title, thời gian và location, nhưng không sao chép
description. Snapshot nằm trong bảng `morning_briefings` của SQLite local và
chỉ được trả qua `GET /morning-briefings` có API key trên loopback. Dashboard
không nhúng dữ liệu này vào HTML tĩnh.

## Chạy một lần có chủ đích

Lệnh sau là một local write và có thể phát notification thật:

```bash
python -m src.interfaces.cli morning-briefing-run \
  --data-dir /absolute/path/to/tro-li-ca-nhan/data \
  --timezone Asia/Ho_Chi_Minh \
  --not-before 07:00
```

Lệnh từ chối tạo database mới nếu đường dẫn không có `assistant.db`. Lần chạy
đầu trên database hợp lệ sẽ bổ sung bảng optional `morning_briefings`.

## Sinh LaunchAgent để review

Lệnh render chỉ tạo một plist mới tại đường dẫn chỉ định; không tự cài hoặc
kích hoạt:

```bash
python -m src.interfaces.cli morning-briefing-render-launch-agent \
  --output /absolute/private/path/com.troly.local.morning-briefing.plist \
  --project-dir /absolute/path/to/tro-li-ca-nhan \
  --data-dir /absolute/path/to/tro-li-ca-nhan/data \
  --python /absolute/path/to/tro-li-ca-nhan/.venv/bin/python \
  --timezone Asia/Ho_Chi_Minh \
  --not-before 07:00
```

Plist dùng absolute `ProgramArguments`, `shell` không được sử dụng, không chứa
environment variables, API key, model config hoặc secret. File mới có
permission `0600` và không ghi đè file đã tồn tại.

Cài plist vào `~/Library/LaunchAgents` và gọi `launchctl bootstrap` là thay đổi
trạng thái macOS ngoài repository. Chỉ thực hiện sau khi người dùng review
đường dẫn và cho phép riêng. Rollback gồm `launchctl bootout` đúng label/path,
sau đó chuyển đúng plist ra khỏi `~/Library/LaunchAgents`.

## Dashboard

Panel **Bản tin sáng** tải tối đa 30 snapshot gần nhất từ API local. Dashboard
phải chạy để xem chi tiết nhưng không cần chạy khi job nền tạo bản tin. Event
được phân loại khi render thành `Sắp tới`, `Đang diễn ra` hoặc `Đã qua`; mọi
chuỗi lấy từ lịch đều được HTML-escape.

## Backup và kiểm thử

`morning_briefings` là bảng optional của backup schema v1, nên archive cũ chưa
có bảng vẫn được chấp nhận. Snapshot mới được đưa vào encrypted `.tlbackup`
cùng SQLite. Nếu LaunchAgent đã được cài, bootout nó trước backup/restore và
bootstrap lại sau khi maintenance hoàn tất.

Các test liên quan không phát notification thật:

```bash
pytest -q \
  tests/test_morning_briefing.py \
  tests/test_macos_notification.py \
  tests/test_morning_briefing_launch_agent.py \
  tests/test_morning_briefing_cli.py
node --test tests/js/morning-briefing-view.test.mjs
```
