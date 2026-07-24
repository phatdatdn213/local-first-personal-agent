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
# Model chat — chọn một
ollama pull llama3.2        # Cân bằng, khuyên dùng
ollama pull qwen2.5:7b      # Tiếng Việt tốt
ollama pull llama3.1:8b     # Tool calling ổn định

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
LLM_MODEL=llama3.2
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

| Model | RAM ~ | Tool calling | Tiếng Việt |
|-------|-------|--------------|------------|
| `llama3.2` | 4–8 GB | Khá | Khá |
| `llama3.1:8b` | 8 GB | Tốt | Khá |
| `qwen2.5:7b` | 8 GB | Tốt | Rất tốt |
| `mistral` | 8 GB | Tốt | Khá |
| `phi3` | 4 GB | Hạn chế | Trung bình |

**Tool calling** quan trọng vì agent cần gọi `add_todo`, `web_search`, v.v. Model nhỏ/yếu có thể chat được nhưng không gọi tool đúng.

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
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini
EMBEDDING_MODEL=text-embedding-3-small
```

Model remote chỉ xử lý session `public_research`, được tạo rõ ràng bằng
`chat --mode public_research` hoặc field API/dashboard tương ứng.
`local_assistant` sẽ reject trước khi gửi input tới model remote. Không dùng
public research cho file công ty, dữ liệu khách hàng hoặc nội dung chưa được
phép rời máy.

Với Ollama loopback, transport bỏ qua proxy trong environment và không theo
HTTP redirect để request local không bị chuyển tiếp ngoài ý muốn.

---

## Xử lý lỗi thường gặp

**`Connection refused` / `localhost:11434`**
→ Chạy `ollama serve` hoặc mở app Ollama.

**Agent trả lời nhưng không gọi tool**
→ Đổi model lớn hơn (`llama3.1`, `qwen2.5`).

**Bộ nhớ dài hạn lỗi**
→ `ollama pull nomic-embed-text` và kiểm tra `EMBEDDING_MODEL`.

**Chậm**
→ Dùng model nhỏ hơn (`llama3.2:1b`) hoặc nâng RAM/GPU.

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
