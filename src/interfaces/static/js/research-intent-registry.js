function deepFreeze(value) {
  if (!value || typeof value !== "object" || Object.isFrozen(value)) {
    return value;
  }
  for (const item of Object.values(value)) deepFreeze(item);
  return Object.freeze(value);
}

function option(value, label) {
  return { value, label };
}

function field({
  id,
  label,
  kind,
  required = false,
  help,
  maxLength,
  options,
  defaultValue,
}) {
  const descriptor = {
    id,
    label,
    kind,
    type: kind,
    required,
    help,
  };
  if (maxLength !== undefined) descriptor.maxLength = maxLength;
  if (options !== undefined) descriptor.options = options;
  if (defaultValue !== undefined) descriptor.defaultValue = defaultValue;
  return descriptor;
}

const KNOWLEDGE_LEVEL_OPTIONS = [
  option("new", "Mới bắt đầu"),
  option("basic", "Biết kiến thức cơ bản"),
  option("intermediate", "Đã có kinh nghiệm"),
  option("advanced", "Muốn tìm hiểu chuyên sâu"),
];

const OUTPUT_FORMAT_OPTIONS = [
  option("simple_explanation", "Giải thích dễ hiểu"),
  option("summary_with_sources", "Tóm tắt có nguồn"),
  option("step_by_step", "Hướng dẫn từng bước"),
  option("lesson_and_exercises", "Bài học và bài tập"),
  option("comparison_table", "Bảng so sánh"),
  option("action_checklist", "Checklist hành động"),
  option("detailed_report", "Báo cáo chuyên sâu"),
];

const LANGUAGE_OPTIONS = [
  option("vi", "Tiếng Việt"),
  option("en", "Tiếng Anh"),
  option("bilingual", "Song ngữ Việt - Anh"),
];

const SOURCE_PRIORITY_OPTIONS = [
  option("official", "Nguồn chính thức"),
  option("academic", "Nghiên cứu học thuật"),
  option("reputable", "Nguồn uy tín, đa chiều"),
  option("practical", "Nguồn thực hành đáng tin cậy"),
];

const TIME_COMMITMENT_OPTIONS = [
  option("15_minutes_daily", "15 phút mỗi ngày"),
  option("30_minutes_daily", "30 phút mỗi ngày"),
  option("60_minutes_daily", "60 phút mỗi ngày"),
  option("flexible", "Thời gian linh hoạt"),
];

const rawIntents = [
  {
    id: "understand",
    label: "Hiểu một chủ đề",
    description: "Giải thích khái niệm, nguyên lý và ví dụ theo trình độ hiện tại.",
    fields: [
      field({
        id: "focus",
        label: "Điều bạn muốn hiểu rõ nhất",
        kind: "textarea",
        help: "Có thể để trống nếu muốn xem tổng quan.",
        maxLength: 400,
      }),
      field({
        id: "depth",
        label: "Mức độ chi tiết",
        kind: "select",
        required: true,
        help: "Chọn độ sâu phù hợp với nhu cầu hiện tại.",
        defaultValue: "standard",
        options: [
          option("overview", "Tổng quan nhanh"),
          option("standard", "Đủ hiểu và áp dụng"),
          option("in_depth", "Đi sâu vào nguyên lý"),
        ],
      }),
      field({
        id: "includeExamples",
        label: "Kèm ví dụ thực tế",
        kind: "checkbox",
        help: "Dùng ví dụ cụ thể để làm rõ nội dung.",
        defaultValue: true,
      }),
    ],
  },
  {
    id: "learn_skill",
    label: "Tìm tài liệu để học kỹ năng",
    description:
      "Tìm và kiểm chứng kiến thức, ví dụ cùng nguồn thực hành cho một kỹ năng.",
    fields: [
      field({
        id: "targetOutcome",
        label: "Bạn muốn làm được gì?",
        kind: "textarea",
        required: true,
        help: "Mô tả một kết quả có thể quan sát hoặc thực hành.",
        maxLength: 400,
      }),
      field({
        id: "timeCommitment",
        label: "Thời gian có thể dành",
        kind: "select",
        required: true,
        help: "Dùng để điều chỉnh khối lượng học và bài tập.",
        defaultValue: "30_minutes_daily",
        options: TIME_COMMITMENT_OPTIONS,
      }),
      field({
        id: "practiceMode",
        label: "Cách học ưu tiên",
        kind: "select",
        required: true,
        help: "Chọn cách luyện tập phù hợp nhất với bạn.",
        defaultValue: "balanced",
        options: [
          option("guided", "Hướng dẫn có ví dụ"),
          option("exercises", "Nhiều bài tập ngắn"),
          option("project", "Học qua dự án"),
          option("balanced", "Kết hợp cân bằng"),
        ],
      }),
    ],
  },
  {
    id: "learning_plan",
    label: "Nghiên cứu nền cho lộ trình học",
    description:
      "Tìm kiến thức nền, nguồn và điều kiện cần trước khi nhờ Mentor lập lộ trình.",
    fields: [
      field({
        id: "targetOutcome",
        label: "Kết quả cuối lộ trình",
        kind: "textarea",
        required: true,
        help: "Nêu năng lực hoặc sản phẩm bạn muốn đạt được.",
        maxLength: 400,
      }),
      field({
        id: "timeCommitment",
        label: "Thời gian có thể dành",
        kind: "select",
        required: true,
        help: "Dùng để giữ lộ trình thực tế.",
        defaultValue: "30_minutes_daily",
        options: TIME_COMMITMENT_OPTIONS,
      }),
      field({
        id: "duration",
        label: "Thời lượng lộ trình",
        kind: "select",
        required: true,
        help: "Chọn thời gian hoàn thành dự kiến.",
        defaultValue: "8_weeks",
        options: [
          option("2_weeks", "2 tuần"),
          option("4_weeks", "4 tuần"),
          option("8_weeks", "8 tuần"),
          option("12_weeks", "12 tuần"),
          option("6_months", "6 tháng"),
        ],
      }),
    ],
  },
  {
    id: "compare",
    label: "So sánh lựa chọn",
    description: "Đặt các lựa chọn trên cùng tiêu chí để hỗ trợ quyết định.",
    fields: [
      field({
        id: "candidates",
        label: "Các lựa chọn cần so sánh",
        kind: "textarea",
        required: true,
        help: "Ghi rõ các lựa chọn, có thể mỗi lựa chọn một dòng.",
        maxLength: 400,
      }),
      field({
        id: "criteria",
        label: "Tiêu chí quan trọng",
        kind: "textarea",
        help: "Ví dụ: chi phí, thời gian học, độ khó hoặc tính phù hợp.",
        maxLength: 400,
      }),
      field({
        id: "recommendationContext",
        label: "Hoàn cảnh để đưa ra khuyến nghị",
        kind: "textarea",
        help: "Nêu nhu cầu hoặc giới hạn ảnh hưởng đến lựa chọn.",
        maxLength: 400,
      }),
    ],
  },
  {
    id: "latest",
    label: "Tìm thông tin mới nhất",
    description: "Tra cứu cập nhật gần đây với mốc thời gian và nguồn rõ ràng.",
    fields: [
      field({
        id: "timeRange",
        label: "Khoảng thời gian",
        kind: "select",
        required: true,
        help: "Giới hạn độ mới của thông tin cần tìm.",
        defaultValue: "6_months",
        options: [
          option("30_days", "30 ngày gần đây"),
          option("3_months", "3 tháng gần đây"),
          option("6_months", "6 tháng gần đây"),
          option("12_months", "12 tháng gần đây"),
        ],
      }),
      field({
        id: "resultCount",
        label: "Số kết quả mong muốn",
        kind: "select",
        required: true,
        help: "Không buộc điền đủ nếu thiếu nguồn đáng tin cậy.",
        defaultValue: "5",
        options: [
          option("3", "3 kết quả"),
          option("5", "5 kết quả"),
          option("10", "10 kết quả"),
        ],
      }),
      field({
        id: "includeMaturity",
        label: "Phân biệt thực tế và thử nghiệm",
        kind: "checkbox",
        help: "Cho biết nội dung đã được sử dụng hay mới ở giai đoạn thử nghiệm.",
        defaultValue: true,
      }),
    ],
  },
  {
    id: "fact_check",
    label: "Kiểm chứng một nhận định",
    description: "Đối chiếu bằng chứng và nêu rõ phần đúng, sai hoặc chưa chắc chắn.",
    fields: [
      field({
        id: "claim",
        label: "Nhận định cần kiểm chứng",
        kind: "textarea",
        required: true,
        help: "Chép chính xác nội dung cần kiểm tra, không đưa dữ liệu nhạy cảm.",
        maxLength: 450,
      }),
      field({
        id: "claimContext",
        label: "Bối cảnh của nhận định",
        kind: "textarea",
        help: "Nêu nơi, thời điểm hoặc hoàn cảnh giúp tránh hiểu sai.",
        maxLength: 350,
      }),
      field({
        id: "evidenceStandard",
        label: "Mức bằng chứng",
        kind: "select",
        required: true,
        help: "Chọn cách đánh giá nguồn cho kết luận.",
        defaultValue: "balanced",
        options: [
          option("official", "Ưu tiên xác nhận chính thức"),
          option("academic", "Ưu tiên nghiên cứu học thuật"),
          option("balanced", "Đối chiếu nhiều nguồn đáng tin cậy"),
        ],
      }),
    ],
  },
  {
    id: "explore_perspectives",
    label: "Khám phá nhiều góc nhìn",
    description: "Trình bày các quan điểm khác nhau mà không đánh đồng niềm tin với bằng chứng.",
    fields: [
      field({
        id: "perspectiveMode",
        label: "Những góc nhìn cần ưu tiên",
        kind: "select",
        required: true,
        help: "Chọn cách tổ chức các quan điểm trong kết quả.",
        defaultValue: "balanced",
        options: [
          option("balanced", "Cân bằng các quan điểm chính"),
          option("scientific_cultural", "Khoa học và văn hóa"),
          option("historical_current", "Lịch sử và hiện tại"),
          option("supporting_opposing", "Ủng hộ và phản biện"),
        ],
      }),
      field({
        id: "traditionOrRegion",
        label: "Truyền thống, trường phái hoặc khu vực",
        kind: "text",
        help: "Có thể để trống nếu không muốn giới hạn góc nhìn.",
        maxLength: 250,
      }),
      field({
        id: "distinguishEvidence",
        label: "Phân biệt niềm tin và bằng chứng",
        kind: "checkbox",
        help: "Tách rõ truyền thống, trải nghiệm cá nhân và kết quả nghiên cứu.",
        defaultValue: true,
      }),
    ],
  },
  {
    id: "solve_problem",
    label: "Giải quyết một vấn đề",
    description: "Phân tích tình huống và đề xuất các bước hành động khả thi.",
    fields: [
      field({
        id: "situation",
        label: "Tình huống hiện tại",
        kind: "textarea",
        required: true,
        help: "Mô tả sự việc và những gì đã thử, không đưa dữ liệu nhạy cảm.",
        maxLength: 450,
      }),
      field({
        id: "desiredOutcome",
        label: "Kết quả mong muốn",
        kind: "textarea",
        required: true,
        help: "Nêu trạng thái bạn muốn đạt được sau khi giải quyết.",
        maxLength: 350,
      }),
      field({
        id: "practicalConstraints",
        label: "Giới hạn thực tế",
        kind: "textarea",
        help: "Ví dụ: thời gian, chi phí, công cụ hoặc điều không được làm.",
        maxLength: 350,
      }),
    ],
  },
];

export const RESEARCH_INTENT_IDS = deepFreeze(
  Object.fromEntries(rawIntents.map(({ id }) => [id, id])),
);

export const RESEARCH_INTENTS = deepFreeze(rawIntents);

const intentOptions = RESEARCH_INTENTS.map(({ id, label }) =>
  option(id, label),
);

export const COMMON_RESEARCH_FIELDS = deepFreeze([
  field({
    id: "topic",
    label: "Bạn muốn tìm hiểu gì?",
    kind: "textarea",
    required: true,
    help: "Nêu chủ đề cụ thể và không nhập dữ liệu nhạy cảm.",
    maxLength: 1_000,
  }),
  field({
    id: "intent",
    label: "Bạn muốn dùng kết quả để làm gì?",
    kind: "select",
    required: true,
    help: "Lựa chọn này quyết định các câu hỏi bổ sung bên dưới.",
    options: intentOptions,
  }),
  field({
    id: "knowledgeLevel",
    label: "Bạn hiện biết đến đâu?",
    kind: "select",
    required: true,
    help: "Giúp điều chỉnh cách giải thích và lượng kiến thức nền.",
    options: KNOWLEDGE_LEVEL_OPTIONS,
  }),
  field({
    id: "outputFormat",
    label: "Bạn muốn nhận kết quả theo dạng nào?",
    kind: "select",
    required: true,
    help: "Chọn cấu trúc kết quả dễ sử dụng nhất.",
    options: OUTPUT_FORMAT_OPTIONS,
  }),
  field({
    id: "language",
    label: "Ngôn ngữ kết quả",
    kind: "select",
    help: "Để trống nếu không có ưu tiên.",
    options: LANGUAGE_OPTIONS,
  }),
  field({
    id: "sourcePriority",
    label: "Nguồn ưu tiên",
    kind: "select",
    help: "Để trống để hệ thống chọn nguồn phù hợp với mục tiêu.",
    options: SOURCE_PRIORITY_OPTIONS,
  }),
  field({
    id: "extraNote",
    label: "Yêu cầu bổ sung",
    kind: "textarea",
    help: "Một yêu cầu ngắn chưa được các lựa chọn phía trên thể hiện.",
    maxLength: 400,
  }),
]);

const intentById = new Map(RESEARCH_INTENTS.map((item) => [item.id, item]));

export function listResearchIntents() {
  return RESEARCH_INTENTS;
}

export function getResearchIntent(id) {
  return typeof id === "string" ? intentById.get(id) || null : null;
}

export const listIntents = listResearchIntents;
export const getIntent = getResearchIntent;
