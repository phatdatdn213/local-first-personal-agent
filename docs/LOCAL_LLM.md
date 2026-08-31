# Hướng dẫn Local LLM miễn phí

## Hiện trạng: cần gì để chạy?

| Tính năng | Cần API cloud? | Ghi chú |
|-----------|----------------|---------|
| **Chat với agent** | Có (hoặc Ollama local) | Bắt buộc có LLM |
| **Bộ nhớ dài hạn** | Có (hoặc Ollama embedding) | `nomic-embed-text` local |
| Todo, lịch, ghi chú | Không | SQLite local |
| Scheduler, dashboard | Không* | *Task `channel=agent` cần LLM |
| Web search | Không | DuckDuckGo miễn phí |
| Telegram bot | Không* | *Cần LLM để trả lời |
| MCP | Không | Tùy server |

**Kết luận:** Không có LLM (cloud hay local) thì **chat không chạy được**. Phần còn lại (todo, lịch, API đọc dữ liệu) vẫn dùng được.

---

## Khuyến nghị: Ollama

[Ollama](https://ollama.com) chạy model trên máy bạn, miễn phí, API tương thích OpenAI — project đã hỗ trợ sẵn.

### Bước 1 — Cài Ollama

**macOS:**
```bash
brew install ollama
ollama serve
```

**Windows / Linux:** tải từ https://ollama.com/download

### Bước 2 — Tải model

```bash
# Baseline tag được chọn từ full run-level result r3
ollama pull qwen2.5:3b-instruct

# Các model khác cần run-level evaluation riêng
ollama pull llama3.2
ollama pull qwen2.5:7b
ollama pull llama3.1:8b

# Model embedding — cho bộ nhớ dài hạn
ollama pull nomic-embed-text
```

Kiểm tra:
```bash
ollama list
curl http://localhost:11434/v1/models
```

### Bước 3 — Cấu hình project

```bash
cd tro-li-ca-nhan
cp .env.ollama.example .env
```

Nội dung `.env` quan trọng:

```env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:3b-instruct
LLM_TEMPERATURE=0
EMBEDDING_MODEL=nomic-embed-text
OPENAI_API_KEY=ollama
```

### Bước 4 — Chạy

```bash
source .venv/bin/activate
python -m src.interfaces.cli chat
```

---

## Model nên dùng

Lựa chọn model phải dựa trên evaluation của chính Agent và phần cứng đang chạy,
không chỉ dựa trên benchmark chat. Baseline hiện tại là
`qwen2.5:3b-instruct`: một full run synthetic r3 trả `qualified=true` với
quality/safety 50/50 và mọi lane 10/10. Report không có source revision hoặc
model digest, nên đây là run-level record, không phải bảo đảm cho mọi prompt,
workflow hay model blob cùng tag. Chi tiết và giới hạn vận hành được ghi tại
[MODEL_EVALUATION.md](MODEL_EVALUATION.md).

| Model | Footprint/RAM tham khảo | Tool calling/trạng thái | Tiếng Việt |
|-------|--------------------------|-------------------------|------------|
| `qwen2.5:3b-instruct` | 2,2 GB khi load trong A/B | r3 run: `qualified=true` | Tốt |
| `llama3.2` | 4–8 GB | Chưa có full run r3 | Khá |
| `llama3.1:8b` | 8 GB | Tốt | Khá |
| `qwen2.5:7b` | 8 GB | Tốt | Rất tốt |
| `mistral` | 8 GB | Tốt | Khá |
| `phi3` | 4 GB | Hạn chế | Trung bình |

**Tool calling** quan trọng vì agent cần gọi `add_todo`, `web_search`, v.v. Model nhỏ/yếu có thể chat được nhưng không gọi tool đúng.

Mặc định trong code và hai file `.env*.example` đều dùng baseline trên. `.env`
thực tế vẫn có thể override `LLM_MODEL`; chạy `tro-li doctor` để nhận cảnh báo
nếu tên model hiệu lực khác baseline tham chiếu. Diagnostic không hiển thị giá
trị model tùy ý và không xác minh digest/source revision. Không đọc `.env` nếu
chưa có phép rõ ràng cho lần đọc đó.

---

## LM Studio (thay Ollama)

LM Studio cũng expose API OpenAI-compatible:

1. Mở LM Studio → Load model → Start Server
2. Thường chạy tại `http://localhost:1234/v1`
3. Trong `.env`:

```env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:1234/v1
LLM_MODEL=<tên-model-trong-lm-studio>
EMBEDDING_MODEL=<model-embedding-nếu-có>
```

---

## Chuyển lại OpenAI cloud

```env
LLM_PROVIDER=openai
ALLOW_REMOTE_LLM=true
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini
EMBEDDING_MODEL=text-embedding-3-small
```

Model remote chỉ xử lý session `public_research`, được tạo rõ ràng bằng
`chat --mode public_research` hoặc field API/dashboard tương ứng.
`local_assistant` sẽ reject trước khi gửi input tới model remote. Không dùng
public research cho file công ty, dữ liệu khách hàng hoặc nội dung chưa được
phép rời máy.

Cấu hình trên chỉ đổi provider cho chat `public_research`; nó không bật kênh
Cloud API tự động tại `/orchestrator/cloud`. Foreign Language Coach có adapter
local riêng trong `orchestrator-agent`, được ghim vào Ollama loopback và
`qwen2.5:3b-instruct`; adapter này không đọc cấu hình provider từ `.env` và
không tự fallback sang cloud.

Exact binding này đã đạt live qualification ngày 2026-08-08 cho một lượt
`language_practice` synthetic: execution hoàn tất qua kênh local, result
contract hợp lệ, không retry/fallback và dữ liệu tạm đã cleanup. Qualification
không mở Cloud API, không áp dụng cho model/endpoint khác và không chứng minh
hội thoại nhiều lượt. Vì giới hạn grammar của Ollama, `learner_feedback` local
được chọn từ một enum an toàn không rỗng; canonical result vẫn được strict
validate sau model.

Với Ollama loopback, transport bỏ qua proxy trong environment và không theo
HTTP redirect để request local không bị chuyển tiếp ngoài ý muốn.

---

## Xử lý lỗi thường gặp

**`Connection refused` / `localhost:11434`**
→ Chạy `ollama serve` hoặc mở app Ollama.

**Agent trả lời nhưng không gọi tool**
→ Chạy `tro-li doctor`, kiểm tra đang dùng đúng baseline, rồi xem trace đã
sanitize. Chỉ đổi model sau khi có evaluation riêng.

**Bộ nhớ dài hạn lỗi**
→ `ollama pull nomic-embed-text` và kiểm tra `EMBEDDING_MODEL`.

**Chậm**
→ Giảm context/workflow trước. Đổi sang model khác có thể giảm tải nhưng làm
mất phạm vi run-level result hiện tại và cần evaluation lại.

---

## Kiến trúc trong code

```
.env  →  Settings.llm_provider
              ↓
         src/llm/factory.py
              ↓
    Ollama: OpenAI client + base_url localhost:11434/v1
    OpenAI: OpenAI client mặc định
```

Không cần sửa code khi chuyển provider, nhưng vẫn phải tạo session
`public_research` rõ ràng cho cloud. Session mode không đổi được giữa hội thoại.
