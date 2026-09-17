# Todo preview — cache regression, 2026-09-16

## FACT

Người dùng báo bấm Hoàn thành tại Công việc bị chậm trước khi hiện duyệt.
Source review phát hiện entrypoint mới vẫn import các feature module bằng URL
immutable cũ. Module cũ giữ dependency tới bản access-capabilities khác với bản
app vừa cập nhật; controller không thấy capability mới. Điều này có thể đi vào
nhánh command thay vì proposal. Không nới quyền hoặc đổi provider để sửa.

Synthetic browser với module versioned trước 20260915 lấy từ baseline `487bea3`:
trước sửa, dashboard online nhưng click complete không POST proposal và không
hiện preview trong 4 giây. Sau sửa, preview hiện trong 60 ms, một POST proposal,
không approve completion, không JavaScript error. Đây là phép tái hiện cache,
không phải đo trực tiếp tab đã đăng nhập của người dùng.

Sửa `todos.js`: báo đang chuẩn bị preview, hiển thị lỗi transport có hướng dẫn
kiểm tra Hành động, chặn click lặp khi nút đang chờ. Giữ preview/no-write và
approve-once. Bump URL version `20260916-todo-preview-1` cho các dependency đã
thay đổi và các parent import có cache immutable (21 JS files), cùng app script
trong dashboard. Các module không đổi tiếp tục dùng cache cũ. Không thêm module
runtime mới, backend/source policy không đổi, không cần server restart.

## Tests và count

- `node --test tests/js/tasks-controller.test.mjs`: 9 passed, gồm delayed
  proposal, duplicate click, transport rejection và không gọi chat.
- `node --test tests/js/*.test.mjs`: 667 passed, 0 failed. Lượt full đầu:
  666 passed/1 failed do assertion URL version cũ; cập nhật assertion rồi đạt.
- `node /private/tmp/todo-preview-cache-check.cjs`: synthetic before/after như
  trên. Harness lưu để chạy lại ở `tests/fixtures/todo-preview-cache-check.cjs`;
  dùng Chrome/Playwright đã cài, fixture local port8778, model disabled.
- `git diff --check`: PASS. Không chạy lại Python vì không đổi Python/backend.
- Hai fixture độc lập: tổng 5 synthetic POST (2 create proposals, 2 create
  approvals, 1 complete proposal), 2 synthetic Todo creates, 0 completion write.
  Browser/server đóng và hai temporary stores đã xóa. Không retry business ID.
- Phiên sửa này: 0 production business request/write, 0 live inference,
  0 runtime restart, không đọc .env/Keychain, không package install/commit/push.

## AI_INFERENCE / RISK / OPEN_ISSUE

AI_INFERENCE: cache mismatch là nguyên nhân đã tái hiện phù hợp với triệu chứng;
chưa có trace từ tab thật để khẳng định đây là nguyên nhân duy nhất ở máy người dùng.
RISK/OPEN_ISSUE: tab đang mở vẫn chạy module đã nạp cho tới khi reload. Người dùng
cần ⌘R, nhập mã kết nối nếu được yêu cầu, rồi thử Hoàn thành. Nếu còn chậm, cần
đo request ở phiên đó; không suy synthetic 60 ms là cam kết latency production.
No-model và authorization boundaries giữ nguyên. Chưa đánh dấu real-use accepted.

File manifest cho riêng bản sửa tiếp theo:
[todo-preview-cache-files.json](todo-preview-cache-files.json).
