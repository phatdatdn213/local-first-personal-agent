# Hybrid Storage và Obsidian

## Contract lưu trữ

Không có bước “chuyển sang Obsidian” và không có replication. Todo, Project,
Calendar, Inbox, Activity và Scheduler tiếp tục có một source of truth trong
SQLite. Với Knowledge note, SQLite giữ identity, đường dẫn, title, tag và quan
hệ; đúng một file Markdown managed giữ nội dung người dùng đọc/chỉnh sửa.

Ứng dụng không xuất hàng loạt Todo/Project thành Markdown, không chạy watcher,
không tự đồng bộ hai chiều và không tự nhận file lạ vào database. Legacy note
vẫn đọc được và không bị rewrite/migrate.

Tích hợp Obsidian dùng trực tiếp file Markdown local, không cần Obsidian API,
plugin hoặc dịch vụ cloud. Tool `save_research_note` là luồng **một chiều, chỉ
tạo mới**: một phiên `public_research` có thể lưu bản tổng hợp đã được người
dùng duyệt vào `NOTES_DIR`; tool không đọc, tìm kiếm, sửa hoặc ghi đè vault.
Dashboard có một reader riêng, chỉ đọc lại note nghiên cứu Agent-managed đã
đăng ký trong SQLite; reader không được dùng như tool của model.

## Cách dùng không cần migration

Mặc định:

```dotenv
NOTES_DIR=./data/notes
```

Cách an toàn và đơn giản nhất là giữ nguyên giá trị này rồi dùng chức năng
**Open folder as vault** của Obsidian để mở thư mục `data/notes` trong repository.
Obsidian có thể tạo thư mục cấu hình `.obsidian` bên trong; ứng dụng không đăng
ký thư mục đó vào SQLite và backup của Trợ Lý không bao gồm nó.

Không cần đổi `NOTES_DIR`, di chuyển file hay sửa database. Sau khi mở vault:

1. Tạo một phiên mới ở mode `public_research`.
2. Nghiên cứu thông tin đã được xác nhận là công khai.
3. Yêu cầu, ví dụ: `Lưu kết quả nghiên cứu này vào Obsidian`.
4. Kiểm tra đầy đủ title, content, sources và tags trong màn hình approval.
5. Chọn **Approve once** để tạo đúng một note mới.

## Xem lại trên dashboard

Mở `http://127.0.0.1:8000/dashboard`, chọn **Thêm → Kho nghiên cứu**.

- Tìm kiếm chỉ dùng title và tag đã đăng ký trong SQLite; query được gửi trong
  request body để không xuất hiện trong URL/access log.
- Danh sách chỉ nhận row có tag `research`, slug chính xác
  `research-<32 ký tự hex>` và đường dẫn đúng `NOTES_DIR/<slug>.md`.
- Detail chỉ đọc file thường UTF-8 có một hard link, không symlink và nằm dưới
  size cap. Reader mở file no-follow từ directory descriptor đã bind.
- HTTP không trả `file_path`, slug, raw database row hoặc tên vault.
- Nội dung và source được render bằng text node; dashboard không biến Markdown
  hoặc URL thành HTML/link thực thi.
- Endpoint luôn cần `API_KEY` đã cấu hình và trả `Cache-Control: no-store`.
- Reader không đưa note vào Qwen, cloud handoff, memory hoặc tool loop.

Nút **Mở Chat để nghiên cứu/lưu** chỉ chuyển panel. Người dùng vẫn phải tạo
phiên `public_research`, yêu cầu lưu vào Obsidian và duyệt nội dung. Nút
**AI bên ngoài** hiện chỉ tạo kết quả tư vấn, chưa tự ghi vault.

Mode của một phiên được cố định từ request đầu tiên. Nếu đang ở
`local_assistant`, hãy tạo phiên mới rồi chọn `public_research`.

## Dùng một vault Obsidian có sẵn

Nếu chưa có bất kỳ row nào trong bảng `notes`, có thể cấu hình một thư mục con
chuyên dụng bằng đường dẫn thật, tuyệt đối:

```dotenv
NOTES_DIR="/Users/you/Documents/My Vault/TroLy Research"
```

Các giới hạn bắt buộc:

- Không trỏ `NOTES_DIR` vào root của vault. Service đặt permission `0700` cho
  `NOTES_DIR` và `0600` cho file do nó tạo; dùng thư mục con giúp cô lập phạm vi.
- Không dùng symlink hoặc alias; backup/restore từ chối notes root là symlink.
  Dùng đường dẫn tuyệt đối thay cho path tương đối hoặc `~` để không phụ thuộc
  working directory và cơ chế expand path của process.
- Không đổi `NOTES_DIR` sau khi bảng `notes` đã có dữ liệu. SQLite lưu
  `file_path` vật lý; chỉ đổi biến môi trường sẽ làm metadata trỏ về root cũ.
- Phiên bản hiện tại không có migration command giữa hai notes root. Nếu đã có
  note, hãy giữ `NOTES_DIR` hiện tại và mở chính thư mục đó như một vault riêng.
- Không đặt file `.tlbackup` trong vault hoặc thư mục đang được cloud sync.

## Dữ liệu được tạo

Mỗi lần duyệt thành công tạo một file UTF-8 mới có tên ngẫu nhiên dạng
`research-<uuid>.md`. File có frontmatter tương thích Obsidian:

```markdown
---
type: note
source: public_research
created_at: "2026-07-27T10:00:00+00:00"
title: "Tiêu đề"
tags: ["research", "ai"]
---

# Tiêu đề

Nội dung tổng hợp...

## Nguồn

- <https://example.com/source>
```

`research` luôn được thêm vào tags. Sources chỉ nhận URL `http`/`https` công
khai, không nhận URL có username/password. Title, content, sources và tags đều có
quota hữu hạn.

Mọi note mới dùng cùng schema `type: note`; `source` chỉ nhận `manual`,
`inbox`, `public_research` hoặc `specialist_result`. File được ghi và `fsync`
trước khi metadata được commit. Nếu insert SQLite lỗi, file mới bị rollback;
nếu file write lỗi, SQLite không thay đổi.

## Kết quả Trợ lý chuyên môn

Execution `completed` có result schema v1 đã qua validator mới hiện nút
**Lưu kết quả này vào Kiến thức**. Backend đọc lại result canonical và bind
fingerprint với execution ID trước khi tạo preview. Chỉ **Cho phép lần này**
mới tạo đúng một Markdown file và một metadata row. Slug deterministic theo
execution ID ngăn lưu trùng mà không cần migration; reject, replay, stale result
và `Always allow` đều fail-closed. Bước lưu không gọi lại model, Cloud hoặc
external service.

## Source of truth và giới hạn chỉnh sửa

Đây chưa phải đồng bộ hai chiều:

- SQLite là nguồn quản lý inventory, identity, title, slug, tags, timestamps và
  `file_path` của note do Trợ Lý tạo.
- File Markdown là nguồn nội dung thực tế mà Obsidian hiển thị, gồm body,
  frontmatter và danh sách nguồn tại thời điểm capture.
- Title/tags xuất hiện trong cả SQLite và Markdown. Sửa frontmatter trong
  Obsidian không tự cập nhật SQLite: vault health báo **Có thay đổi cần xem
  lại**, người dùng mở preview rồi approve để cập nhật metadata.
- Có thể sửa body bằng Obsidian, nhưng `updated_at` trong SQLite không tự đổi và
  Kho nghiên cứu chỉ tìm title/tags trong SQLite, không tìm toàn bộ body.
- Không rename, move hoặc delete file managed nếu vẫn muốn Trợ Lý đọc và backup
  nó. Managed note hiện phải nằm trực tiếp tại `NOTES_DIR/<slug>.md`.
- Note tạo thủ công, attachment, canvas và cấu hình `.obsidian` là dữ liệu
  unmanaged. Trợ Lý không đọc hoặc tự xóa chúng.

Preview metadata bind SHA-256 fingerprint của revision. File đổi sau preview sẽ
bị coi là stale. Rename, move hoặc delete ngoài ứng dụng tiếp tục fail-closed;
không có workflow rename/move hoặc auto-reconciliation trong contract này.

## Vault health read-only

`GET /notes/vault-health` kiểm tra inventory đã đăng ký mà không sửa file hoặc
database: exact path trực tiếp dưới `NOTES_DIR`, regular UTF-8 file, không
symlink/hardlink, size/permission bounded, metadata frontmatter khớp SQLite và
managed orphan. Response không trả filesystem path và danh sách issue bị bound.
Unmanaged Markdown và `.obsidian` không được nhận vào inventory.

## Ranh giới bảo mật và approval

`save_research_note` chỉ được expose trong `public_research` và không có trong
`local_assistant`. Khi `TOOL_ROUTING_ENABLED=true` như mặc định, tool chỉ được
quảng bá khi câu lệnh người dùng khớp route lưu nghiên cứu rõ ràng; nó bị loại
khỏi fallback của câu hỏi thông thường. Nếu chủ động tắt routing, tập schema có
thể rộng hơn nhưng receipt và approval bên dưới vẫn là bắt buộc.

Mỗi note là một action `LOCAL_WRITE`:

- luôn cần **Approve once**;
- không hỗ trợ **Always allow**;
- không chạy từ background task;
- chỉ thực thi với receipt khớp chính xác arguments đã hiển thị để duyệt;
- trả ACK `PUBLIC` cố định, không trả database ID, slug hoặc đường dẫn vault.

Approval không tự xác nhận nội dung là an toàn. Chỉ lưu dữ liệu thực sự công
khai; không đưa file công ty, dữ liệu khách hàng, secret hoặc nội dung chưa được
phép rời máy vào phiên `public_research`.

Note đang sử dụng là plaintext local. FileVault/full-disk encryption bảo vệ dữ
liệu at rest; mã hóa của `.tlbackup` không mã hóa các file đang nằm trong vault.

## Backup và restore

Backup của Trợ Lý không phải backup toàn bộ Obsidian vault. Archive chỉ gồm:

- SQLite snapshot;
- các file Markdown được bảng `notes` tham chiếu chính xác.

Các mục sau không nằm trong `.tlbackup`:

- `.obsidian`;
- attachment, image, PDF, canvas;
- note tạo trực tiếp bằng Obsidian nhưng không có row trong SQLite;
- plugin/config và lịch sử sync của Obsidian.

Sửa body của một managed note được backup ở revision hiện tại nếu file vẫn ở
đúng path. Metadata drift, managed orphan, rename, move, delete,
symlink/hardlink, permission/encoding sai hoặc file lớn hơn quota làm backup
dừng an toàn. Restore giữ nguyên frontmatter và file unmanaged, nhưng dừng trước mutation
nếu incoming managed note trùng tên một file unmanaged.

Trước backup/restore:

1. Dừng API, CLI chat, Telegram và scheduler.
2. Đóng Obsidian và tạm dừng Obsidian Sync/iCloud/Dropbox cho vault.
3. Verify không có process khác sửa `DATA_DIR` hoặc `NOTES_DIR`.
4. Làm theo [runbook backup/restore](BACKUP_RESTORE.md).

## Khắc phục nhanh

- Không thấy note mới: kiểm tra đang mở đúng thư mục tương ứng với `NOTES_DIR`,
  sau đó refresh file explorer của Obsidian.
- Không có approval: tạo phiên `public_research` mới và dùng câu lệnh rõ như
  `Lưu kết quả nghiên cứu này vào Obsidian`.
- Backup báo metadata/path không nhất quán: đưa managed file về đúng path cũ;
  không tự sửa SQLite khi ứng dụng đang chạy.
- Muốn chuyển sang vault khác sau khi đã có note: chưa đổi `NOTES_DIR`; cần một
  migration có preflight, backup và rollback riêng.
