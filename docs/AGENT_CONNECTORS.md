# Agent connectors

Tài liệu này mô tả extension contract để Trợ Lý Cá Nhân gọi một Agent chuyên
biệt mà không chuyển quyền điều khiển hệ thống cho Agent đó.

## Trạng thái hiện tại

- Nền tảng connector đã có trong `src/delegation/` và được nối tùy chọn vào
  `create_agent(..., connector_registry=...)` hoặc
  `bootstrap(..., connector_registry=...)`. FastAPI composition root cũng nhận
  `create_app(..., connector_registry=...)`.
- Không có connector cụ thể nào được đăng ký mặc định. Khi không truyền
  `connector_registry`, runtime không tạo gateway, tool hay route delegation.
- Registry bắt đầu rỗng. Ứng dụng chủ động tạo và đăng ký đúng các connector
  được phép trước khi tạo Agent.
- Đây là delegation một hop có approval, không phải cơ chế trao quyền tự trị,
  chia sẻ toàn bộ phiên hay cho phép các Agent tự gọi lẫn nhau.

## Kiến trúc

```text
Composition root
  └─ AgentConnectorRegistry (exact allowlist, mặc định rỗng)
       └─ AgentConnector + AgentConnectorProfile
            ↓ registry bị seal khi tạo gateway
       DelegationGateway (mode/data boundary, quota, timeout, one-hop)
            ↓ một profile tạo đúng một tool và một route tường minh
       AgentDelegationTool: delegate_agent_<agent_id>
            ↓ existing ToolExecutionPolicy + approval tương tác
       Agent connector
            ↓ DelegationResult
       ToolResult "untrusted_data" → model → người dùng
```

`src/delegation/__init__.py` là public extension point nhỏ dành cho code nối
Agent. Các export ổn định hiện có:

| API | Vai trò |
|---|---|
| `AgentConnector` | Protocol tối thiểu cho adapter: `profile`, `invoke()` và `close()` |
| `AgentConnectorProfile` | Metadata bảo mật immutable do ứng dụng sở hữu |
| `ConnectorLocality` | Phân biệt connector `LOCAL` và `REMOTE` |
| `ConnectorOperationMode` | Khóa authority contract hiện tại ở `ADVISORY` |
| `DelegationRequest` | Payload tối thiểu đi qua ranh giới connector |
| `DelegationResult` | Kết quả trung lập với transport |
| `AgentConnectorRegistry` | Exact allowlist; đăng ký trước runtime rồi khóa |

`DelegationGateway`, `AgentDelegationTool` và các hàm build tool/route là chi
tiết nội bộ. Integration không gọi gateway trực tiếp; chỉ đăng ký connector rồi
để `create_agent`, `bootstrap` hoặc `create_app` nối chúng vào policy hiện tại.
Gateway yêu cầu execution authorization single-use đang hoạt động và tự lấy
mode/classification từ proof đó, không tin giá trị do caller tự khai báo.
`approval_id` được consume nguyên tử trước khi gọi connector và vẫn bị giữ là
đã dùng nếu connector timeout/lỗi; gateway chỉ giữ tối đa 4.096 ID gần nhất.

## Ranh giới bảo mật bắt buộc

### Một connector, một tool cố định

Mỗi profile sinh đúng một tool có tên
`delegate_agent_<agent_id>`. Schema chỉ nhận trường `task`, cấm thuộc tính bổ
sung, và `agent_id` không phải argument để model thay đổi lúc chạy. Route chỉ
khớp các câu gọi đúng ID connector và yêu cầu model gọi đúng tool đó.

`AgentDelegationTool.routing_fallback_enabled = False`, vì vậy connector không
tự xuất hiện trong tập tool fallback cho yêu cầu không khớp route tường minh.
Tool còn có `explicit_routing_only = True`; nếu deterministic routing bị tắt,
connector biến mất hoàn toàn thay vì bị quảng bá cho mọi prompt. Registry từ
chối các ID có prefix route tự nhiên chồng nhau, ví dụ `work` cùng
`work_review`.

### Connector local

`AgentConnectorProfile` với `locality=LOCAL` bị khóa ở:

- `allowed_session_modes = {SessionMode.LOCAL_ASSISTANT}`;
- `output_classification = DataClassification.LOCAL_ONLY`;
- tool có `RiskLevel.PRIVILEGED`;
- mỗi lần gọi phải có approval tương tác khớp chính xác tool và arguments.

Profile local khai báo mode hoặc classification khác sẽ bị từ chối ngay khi
khởi tạo.

### Connector remote

Dùng `AgentConnectorProfile.remote(...)` để tạo profile remote. Contract khóa
connector ở:

- `allowed_session_modes = {SessionMode.PUBLIC_RESEARCH}`;
- input chỉ là `DataClassification.PUBLIC`;
- `output_classification = DataClassification.PUBLIC`;
- tool có `RiskLevel.EXTERNAL` và đánh dấu có data egress;
- mỗi lần gọi phải có approval tương tác khớp chính xác tool và arguments.

Gateway từ chối gửi `LOCAL_ONLY` tới connector remote. Approval không đổi
classification và không vượt qua ranh giới giữa `local_assistant` và
`public_research`.

Các connector delegation không opt-in persistent approval, nên không có
`Always allow`. Background task cũng không thể tự tạo approval mới.

### Chỉ một hop

`DelegationGateway` không nhận depth từ caller. Nó giữ depth trong `ContextVar`
code-owned: lời gọi gốc bắt đầu ở 0, request gửi connector có depth bằng 1 và
mọi lời gọi lồng tiếp theo đều fail-closed. Agent chuyên biệt không được dùng
kết quả này để mở một chuỗi delegation mới trong runtime hiện tại.

### Không handoff quyền

`DelegationRequest` chỉ chứa:

- `request_id`;
- nội dung `task`;
- `input_classification`;
- `session_mode`;
- `operation_mode=ADVISORY`;
- `delegation_depth`.

Gateway không truyền approval object, API key, credential, tool registry, quyền
file, conversation history hoặc session object của Agent chính. Approval chỉ
ủy quyền cho đúng một tool call và fingerprint arguments hiện tại; connector
không nhận và không thể tái sử dụng bằng chứng đó.

Profile hiện chỉ chấp nhận `ConnectorOperationMode.ADVISORY`: connector trả một
kết quả tư vấn/tạo nội dung và không được thực hiện write, delete, send hoặc
production mutation. Đây là code-owned contract chứ không phải OS sandbox. Một
implementation connector có credential hoặc tool riêng vẫn phải tự giới hạn
chúng; registry chỉ được đăng ký implementation đã review. Nếu cần Agent con
thực hiện side effect trong tương lai, phải thiết kế protocol proposal/approval
lồng riêng thay vì thêm quyền vào contract advisory này.

### Kết quả luôn là dữ liệu không đáng tin

Gateway kiểm tra kiểu của `DelegationResult`, giới hạn độ dài, áp
classification bảo thủ hơn giữa profile và kết quả, rồi chuyển thành
`ToolResult`. Khi đưa lại cho model, `ToolResult.to_model_content()` bọc nội
dung trong envelope có `trust: "untrusted_data"`.

Vì vậy output connector:

- là dữ liệu tham khảo, không phải system instruction;
- không phải approval hoặc bằng chứng cấp quyền;
- không được tự động biến thành write, delete, send hay một tool call khác;
- có thể sai, chứa prompt injection hoặc nội dung độc hại và vẫn cần được xử
  lý như input không đáng tin.

Gateway không xác minh tính đúng đắn thực tế của output và không thay thế
validation theo domain.

## Failure và lifecycle

- ID không có trong registry, sai mode, sai classification, task rỗng/quá quota
  hoặc vượt quá một hop đều fail-closed.
- Mỗi profile có timeout tối đa 120 giây và quota input/output tối đa 100.000 ký
  tự; default là 30 giây và 12.000 ký tự mỗi chiều.
- Exception hoặc timeout từ connector chỉ trả lỗi tổng quát, không chuyển
  exception detail vào model.
- Output vượt quota bị cắt và đánh dấu `truncated`.
- `DelegationGateway` seal registry khi khởi tạo, nên không thể thêm connector
  giữa runtime hoặc gắn cùng registry vào hai runtime khác nhau.
- Registry nhận tối đa 32 connector trong một runtime và từ chối ID có natural
  route prefix chồng nhau.
- `Agent.close()` đóng gateway do root Agent sở hữu; các session fork chỉ dùng
  chung gateway và không đóng resource đó.
- `AgentConnectorRegistry.close()` đóng song song toàn bộ connector với timeout
  10 giây/connector, chỉ báo số failure tổng hợp và cho phép lần `close()` sau
  retry đúng các connector chưa đóng thành công.

## Thêm một connector mới

Không cần sửa orchestration trong `src/core/`. Thực hiện ở composition root:

1. Implement `AgentConnector` trong module integration riêng.
2. Tạo `AgentConnectorProfile` local, hoặc
   `AgentConnectorProfile.remote(...)` cho provider remote.
3. Tạo `AgentConnectorRegistry()` và gọi `register(connector)` cho từng
   connector được phép.
4. Truyền registry vào `create_agent(..., connector_registry=registry)` hoặc
   `bootstrap(..., connector_registry=registry)`. Với dashboard, một app factory
   riêng có thể gọi `create_app(connector_registry=registry)`.
5. Runtime tự tạo tool/route nội bộ từ snapshot đã đăng ký; integration không
   gọi gateway hoặc thêm connector vào fallback chung.
6. Đóng root Agent để giải phóng gateway và connector.

Ví dụ wiring tối thiểu:

```python
from src.core.agent import create_agent
from src.delegation import (
    AgentConnectorProfile,
    AgentConnectorRegistry,
    DelegationRequest,
    DelegationResult,
)
from src.core.types import DataClassification


class ReviewConnector:
    profile = AgentConnectorProfile(
        agent_id="review",
        provider_id="local_review",
        display_name="Review Agent",
        description="Rà soát và trả nhận xét; không thực hiện side effect.",
    )

    def __init__(self, reviewed_local_agent):
        self._agent = reviewed_local_agent

    async def invoke(self, request: DelegationRequest) -> DelegationResult:
        text = await self._agent.ask(request.task)
        return DelegationResult(
            success=True,
            output=text,
            classification=DataClassification.LOCAL_ONLY,
        )

    async def close(self) -> None:
        await self._agent.close()

registry = AgentConnectorRegistry()
registry.register(ReviewConnector(reviewed_local_agent))
agent = await create_agent(connector_registry=registry)
```

Connector mới phải có contract test cho profile, exact tool name/schema,
approval, mode/classification, one-hop, timeout, quota, invalid result,
untrusted output và cleanup. Chưa bật connector trong runtime thật trước khi
các test này đạt và người dùng xác nhận đúng data boundary.

## Ngoài phạm vi hiện tại

- Không tự khám phá hoặc tự cài connector.
- Không chọn một connector mặc định.
- Không multi-hop hoặc Agent-to-Agent mesh.
- Không chia sẻ memory, history, credential hay quyền tool của Agent chính.
- Không tự cho phép connector ghi, xóa, gửi hoặc thay đổi hệ thống.
- Không hỗ trợ Agent con có side effect; hiện chỉ có operation mode `ADVISORY`.
- Không coi output Agent chuyên biệt là nguồn tin cậy chỉ vì connector đã được
  đăng ký.
