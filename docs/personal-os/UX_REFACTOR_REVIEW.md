# Personal OS UX refactor — review, 2026-09-15

> Evidence provenance notice (2026-09-16): a later R0–R4 browser harness overwrote
> shared screenshot names and `result.json` in `ux-refactor-evidence/`. This narrative
> is historical; those colliding files are no longer pristine evidence of this run.
> Original artifact bytes have not been restored. See the
> [incident and new evidence](REFACTOR_R0_R4_REVIEW.md#evidence-output-incident--fact--open_issue).

## FACT — phạm vi đã kiểm chứng

Thực thi [REFACTOR_UX_PLAN.md](REFACTOR_UX_PLAN.md), thứ tự R1 → U0 →
R2/U1 → F8/F12 → U2/F11 → kiểm thử. Source baseline:
`487bea3c1beeee2f4a051b4349d9aa78fb884a8c`. Chưa commit, push hoặc activation.
Acceptance hiện tại là offline và synthetic; không chuyển acceptance production
của phiên bản trước sang code mới.

| Phạm vi | Thay đổi và bằng chứng |
|---|---|
| R1 lifecycle | Expiry giải phóng patch/session và reject receipt prepared; không hạ claimed hoặc mở replay. Regression 256 lần hết hạn và race approve/expire. Readiness cần identity và retention, không chỉ HTTP online. |
| U0 Calendar/Todo | Delete preview lấy title/time từ canonical source, CTA “Xóa sự kiện này”. Terminal form chỉ cập nhật sau canonical readback/list refresh. Approve một lần; timeout không suy ra thành công. Test phục hồi Todo giữ đúng completed flag. |
| R2 ownership | Script runtime chỉ parse/dispatch; integration sở hữu host lifecycle, repository sở hữu retention SQL, service sở hữu backup/verify. Error contract cố định, không phát raw exception. Pure section replacement vẫn trong service hiện có. |
| U1 review | Outcome, evidence, acceptance, assumptions, next action; tên note dễ đọc; full diff/before/after và hash/path trong details. Conflict, expired, needs_review giữ nghĩa riêng. Calendar dùng timezone cấu hình, UTC ở details; tests alias và DST. |
| F8/F12 | Form hai cột desktop/một cột mobile, label rõ; mobile bốn mục + Thêm; Today gọn hơn, vận hành kỹ thuật trong details. |
| U2/F11 | Dashboard local-human: nguồn → context → kết quả → review → duyệt → status. Backend giữ source/hash/request authority; draft trong memory, clear khi auth đổi; không model/egress. Capability phản ánh service/model thực tế. |

Các module mới: `src/integrations/personal_os_runtime.py`,
`src/memory/repositories/n8n_metadata.py`, `src/interfaces/static/js/personal-os.js`.
Không thêm dependency/framework/schema. Các import URL frontend dùng version
`20260915-personal-os-ux-1`; nhiều file chỉ đổi version để tránh asset cache cũ.
Budget frontend tăng một module và 16 KiB cho flow mới, có contract test.
Danh sách đầy đủ và SHA256 trước/sau: [manifest](ux-refactor-evidence/manifest.json).
Plan và thư mục `visual-review/` có sẵn từ đầu phiên được giữ nguyên.

## Terminal test evidence

| Command | Result |
|---|---|
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider` | 1743 passed, 1 Starlette/httpx deprecation warning, 33.80s |
| `node --test tests/js/*.test.mjs` | 665 passed, 0 failed, 3.35s; chạy lại sau CSS cuối |
| `.venv/bin/ruff check src tests scripts/personal_os_runtime.py` | PASS |
| `.venv/bin/ruff format --check src tests` | PASS, 306 files |
| `.venv/bin/mypy` | PASS, 169 source files |
| `.venv/bin/mypy scripts/personal_os_runtime.py` | PASS |
| `.venv/bin/python -m compileall -q src scripts/personal_os_runtime.py` | PASS |
| `.venv/bin/python -m pip check` | PASS; không install |
| `git diff --check` | PASS |

Targeted và adjacent tests được chạy trước full gates, gồm lifecycle/concurrency,
runtime argv/identity, API/error projection, Calendar/Todo readback, auth revision,
timezone, delayed refresh, local-human draft và accessibility contracts.
R1 baseline tái hiện 5 failure/54 pass, sau sửa 59 pass.
Tóm tắt terminal được lưu tại [test-result.json](ux-refactor-evidence/test-result.json).

## Synthetic browser evidence

Harness: `tests/fixtures/personal-os-ux-visual.cjs` và
`tests/visual_personal_os_ux_app.py`; Chrome/Playwright đã có sẵn, port 8777,
temporary SQLite/notes, `_env_file=None`, model/Google/scheduler disabled,
chặn network ngoài loopback fixture.

- `node tests/fixtures/personal-os-ux-visual.cjs --work-only`:
  [business-result.json](ux-refactor-evidence/business-result.json) PASS — Calendar
  create/delete, Todo create/complete, preview → approve-once → readback,
  terminal form/list khớp nhau.
- Local-human source → context → result → exact diff → approve → status readback
  đạt ở [attempt-5](ux-refactor-evidence/attempt-5.json) và
  [attempt-6](ux-refactor-evidence/attempt-6.json). Hai run tổng thể vẫn FAIL do
  phần Calendar tiếp theo; không đổi nhãn run thành PASS.
- `node tests/fixtures/personal-os-ux-visual.cjs --read-only`:
  [result.json](ux-refactor-evidence/result.json) PASS — 117 route cells local_full
  (13 × 3 themes × 3 sizes) và 18 Calendar/Todo form cells tailnet_work_write;
  108 screenshot, không horizontal overflow, 9 keyboard focus-return checks.
  Viewports 1440×1000, 390×844, 720×1000 (reflow tương đương nửa desktop width).
- Pending/applied/conflict/expired/needs_review/offline/auth/empty/delete visuals
  dùng renderer fixtures; không phải chứng minh mọi backend failure bằng browser.
  Backend negative semantics được kiểm tra riêng bằng unit/component tests.
- Contrast tối thiểu của nav/form/CTA được đo: Clean 5.17:1, Cloudy 6.04:1,
  Focus 4.52:1. Không tuyên bố audit WCAG toàn ứng dụng.
- Final run: 0 page errors, 0 external requests; 8 resource console messages
  401/403 ở auth/capability boundaries. Không claim zero-console.
- Ảnh cuối đã xem trực quan gồm [delete mobile](ux-refactor-evidence/cloudy-390-delete.png),
  [Calendar mobile](ux-refactor-evidence/focus-390-calendar-form.png), và Today.
  Ảnh business trước đó là bằng chứng chức năng, có thể dùng màu trước sửa cuối.

### Lịch sử lỗi và count

Giữ nguyên attempt-1 (sandbox bind), attempt-2 (harness ready/online assertion),
attempt-3 (uppercase presentation assertion), attempt-4 (auth response race đã sửa),
attempt-5 (timezone alias đã sửa), attempt-6 (terminal/list race đã sửa).
`contrast-before.json` giữ lỗi contrast Clean 3.68:1; file
`layout-before-destructive-color.json` chỉ đo form/nav trước khi phát hiện CTA
Cloudy chữ tối trên nền đỏ. Final run bổ sung đo destructive CTA sau sửa.

Toàn bộ browser history của lần thực thi này có 20 business POST HTTP200:
work/result 6, Calendar actions 4, Todo proposals 2, approve 8. Tám approval gây
8 synthetic writes: 2 note, 4 Calendar, 2 Todo. Search POST đọc dữ liệu tính riêng.
Mỗi lần thử dùng fixture mới; không retry cùng business request khi execution
chưa rõ. Final visual run có 0 business POST, 1 search POST.
Final business/visual runs đóng browser/server và xác nhận temporary_removed=true.
Cleanup của các lần đầu được xử lý riêng; terminal của attempt-1/2 không có
cleanup proof đầy đủ như harness sau sửa, không suy ra từ exit code null.

Production writes/lifecycle/probes, real-data tests, live inference, external
send, `.env`/Keychain access trong phiên này: **0**.

## AI_INFERENCE / RISK / OPEN_ISSUE

AI_INFERENCE: evidence hỗ trợ acceptance implementation/offline/synthetic của
plan; chưa chứng minh hiệu quả với người dùng thật hay mọi chức năng ở 13 panel.

RISK: runtime đang chạy chưa được kiểm tra với code mới; lần startup kế tiếp sẽ
đọc working tree đã đổi. Không tự restart. Entry point/argv/LaunchAgent label giữ
nguyên nhưng implementation đã chuyển module, cần qualification khi activation.

OPEN_ISSUE: production activation/real-use của bản này **CHƯA ĐẠT** (chưa thực hiện).
Chưa test iPhone vật lý, browser zoom thực 200%, screen reader toàn flow,
mic/notification/model/research, live Calendar edit hay permanent-delete Todo.
Reflow 720px và keyboard focus-return không thay thế các kiểm tra này.
Không có sai lệch về permission/provider/note scope; production/commit được để
riêng đúng §6.4 của plan. Browser harness dùng đường dẫn Chrome/Playwright local,
cần điều chỉnh fixture nếu chuyển máy.

## Gói activation/rollback để review — chưa thực thi

1. Review diff và manifest, chốt commit được phép (không `git add -A`, push/tag).
   Xác nhận không prepared/claimed receipt trước cửa sổ activation; không xóa
   receipt để vượt guard. Thu identity và hash snapshot read-only theo quyền.
2. Backup mới, target chính xác:
   `data/personal-os/backups/ux-preactivation-20260915.posbackup`.
   Command từ repo: `.venv/bin/python scripts/personal_os_runtime.py backup
   --approve-backup --output data/personal-os/backups/ux-preactivation-20260915.posbackup`.
   Cần quyền đọc Keychain backup hiện có và ghi archive; exclusive-create,
   encrypted/private, temporary restore/readback verify. Không overwrite backup.
3. Sau approval lifecycle, một controlled stop/start job
   `com.troly.local.personal-os`; verify exact owned identity trước stop.
   Program path vẫn là `<repo>/.venv/bin/python`, entrypoint
   `<repo>/scripts/personal_os_runtime.py supervise`. Không sửa plist/KeepAlive,
   workflow/app config/schema. Installed plist chưa đọc hay sửa trong phiên này.
4. Một vòng read-only ba health GET (8766/5686/8782), supervisor identity và
   retention/receipt/readiness. Startup probes báo riêng. Không business POST
   hoặc real-note write trong acceptance này. Nếu không terminal success,
   giữ CHƯA ĐẠT, không tự restart/retry.
5. Rollback source theo baseline hash trong manifest: lưu riêng exact reviewed
   files trước activation, phục hồi đúng các file đó (không reset toàn repo),
   bỏ các module mới chỉ khi không còn consumer. Một controlled restart cần
   quyền tương ứng. Giữ nguyên receipt history; restore dữ liệu thật là hành
   động riêng cần approval, không tự restore archive hoặc hạ replay ledger.

Stop condition của lần thực thi này: code/tests/UX evidence/handover đã có;
commit và production activation chưa được cấp quyền trong phiên, không thực hiện.
