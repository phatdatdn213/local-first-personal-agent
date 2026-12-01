import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const operationSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-operation.js",
    import.meta.url,
  ),
  "utf8",
);
const presentationSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-presentation.js",
    import.meta.url,
  ),
  "utf8",
);
const executionChannelSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-execution-channel.js",
    import.meta.url,
  ),
  "utf8",
);
const workflowRegistrySource = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-workflow-registry.js",
    import.meta.url,
  ),
  "utf8",
);
const replacements = new Map([
  [
    '"./api.js"',
    stub("export const api = (...args) => globalThis.__cloudTest.api(...args);"),
  ],
  [
    '"./cloud-handoff-confirmation.js"',
    stub(
      `export const bindPublicConfirmationGuard = (value) => {
        globalThis.__cloudTest.guard = value;
        return () => {
          if (!value.confirmation.checked) return false;
          value.confirmation.checked = false;
          value.onInvalidated();
          return true;
        };
      };`,
    ),
  ],
  [
    '"./cloud-handoff-copy.js"',
    stub("export const copyCompleteCloudPrompt = async () => {};"),
  ],
  [
    '"./cloud-handoff-operation.js"',
    JSON.stringify(dataModule(operationSource)),
  ],
  [
    '"./cloud-handoff-presentation.js?v=20260901-ux-refresh-1"',
    JSON.stringify(dataModule(presentationSource)),
  ],
  [
    '"./specialist-execution-channel.js"',
    JSON.stringify(dataModule(executionChannelSource)),
  ],
  [
    '"./email-draft-controller.js"',
    stub(`
      export const createEmailDraftController = ({setWorkflowStatus}) => ({
        workflow: "email_draft",
        localHelp: "Nội dung bản nháp email chỉ được tạo dưới dạng advisory draft; không có hành động gửi email.",
        localSubject: "Nội dung bản nháp email",
        buildRequest() {
          const values = {
            workflow: "email_draft",
            emailObjective: globalThis.__cloudTest.elements.get("cloudObjective").value,
            emailConstraintsText: globalThis.__cloudTest.elements.get("cloudConstraints").value,
            emailRecipient: globalThis.__cloudTest.elements.get("cloudRecipient").value,
          };
          globalThis.__cloudTest.buildInputs.push(values);
          return {workflow: "email_draft", objective: values.emailObjective, constraints: [], recipient: values.emailRecipient};
        },
        clearValidationStatus() {},
        focus() { globalThis.__cloudTest.elements.get("cloudObjective").focus(); },
        handleValidationError() { return false; },
        reset() {},
        setState({active, locked}) {
          const elements = globalThis.__cloudTest.elements;
          elements.get("cloudRecipientFields").hidden = !active;
          elements.get("cloudEmailFields").hidden = !active;
          elements.get("cloudRecipient").required = active;
          elements.get("cloudObjective").required = active;
          for (const id of ["cloudRecipient", "cloudObjective", "cloudConstraints"]) {
            elements.get(id).disabled = locked || !active;
          }
        },
      });
    `),
  ],
  [
    '"./mentor-plan-controller.js"',
    stub(`
      class MentorError extends Error { constructor() { super("Chủ đề là thông tin bắt buộc."); this.field = "mentorTopic"; } }
      const ids = ["mentorPlanType", "mentorTopic", "mentorDesiredOutcome", "mentorCurrentLevel", "mentorWeeks", "mentorSessionsPerWeek", "mentorMinutesPerSession", "mentorApproach", "mentorLanguage", "mentorBackground", "mentorExtraRequirements"];
      export const createMentorPlanController = ({setWorkflowStatus}) => ({
        workflow: "learning_plan",
        localHelp: "Lộ trình Mentor chỉ là tư vấn; không tự tạo Todo hoặc thay đổi Project.",
        localSubject: "Nội dung lộ trình Mentor",
        buildRequest() {
          if (globalThis.__cloudTest.mentorError) throw new MentorError();
          const values = {workflow: "learning_plan"};
          globalThis.__cloudTest.buildInputs.push(values);
          return {workflow: "learning_plan", objective: "Mentor", constraints: [], recipient: null};
        },
        clearValidationStatus() {},
        focus() { globalThis.__cloudTest.elements.get("mentorTopic").focus(); },
        handleValidationError(error) {
          if (!(error instanceof MentorError)) return false;
          setWorkflowStatus(error.message, "error");
          globalThis.__cloudTest.elements.get(error.field).focus();
          return true;
        },
        reset() {},
        setState({active, locked}) {
          globalThis.__cloudTest.elements.get("cloudMentorFields").hidden = !active;
          for (const id of ids) globalThis.__cloudTest.elements.get(id).disabled = locked || !active;
        },
      });
    `),
  ],
  [
    '"./public-research-controller.js"',
    stub(`
      export const createPublicResearchController = ({researchForm, setResearchStatus, setWorkflowStatus}) => ({
        workflow: "public_research",
        localHelp: "",
        localSubject: "",
        buildRequest() {
          const researchValues = researchForm.values();
          const values = {workflow: "public_research", researchValues};
          globalThis.__cloudTest.buildInputs.push(values);
          return {workflow: "public_research", objective: "Research", constraints: [], recipient: null};
        },
        clearValidationStatus() {
          if (globalThis.__cloudTest.elements.get("researchDynamicFieldsStatus").dataset.kind === "error") setResearchStatus("");
        },
        focus() { researchForm.focus(); },
        focusField(field) { return researchForm.focusField(field); },
        handleValidationError() { return false; },
        reset() { researchForm.reset(); },
        setState({active, locked}) {
          globalThis.__cloudTest.elements.get("cloudResearchFields").hidden = !active;
          researchForm.setDisabled(locked || !active);
        },
        setValues(value) { researchForm.setValues(value); },
        values() { return researchForm.values(); },
      });
    `),
  ],
  [
    '"./language-coach-controller.js"',
    stub(`
      class LanguageError extends Error { constructor() { super("Chủ đề là thông tin bắt buộc."); this.field = "languageCoachTopic"; } }
      const english = Object.freeze({
        id: "en", label: "English", targetName: "tiếng Anh",
        levelFramework: Object.freeze({id: "cefr", label: "CEFR"}),
        levels: Object.freeze([
          Object.freeze({id: "pre_a1", label: "Trước A1", description: "mới làm quen"}),
          Object.freeze({id: "a1", label: "A1", description: "sơ cấp ban đầu"}),
          Object.freeze({id: "a2", label: "A2", description: "sơ cấp"}),
        ]),
      });
      const replace = (select, values) => {
        const nodes = values.map(({id, label}) => {
          const option = select.ownerDocument.createElement("option");
          option.value = id; option.textContent = label; return option;
        });
        select.replaceChildren(...nodes); select.value = values[0]?.id || "";
      };
      export const populateLanguageCoachTargetOptions = ({profiles = [english], select = globalThis.__cloudTest.elements.get("languageCoachTargetLanguage")} = {}) => {
        const accepted = Object.freeze(profiles.filter((profile) => profile?.id && Array.isArray(profile.levels)));
        replace(select, accepted); return accepted;
      };
      export const populateLanguageCoachLevelOptions = ({frameworkLabel = globalThis.__cloudTest.elements.get("languageCoachLevelFramework"), profile, select = globalThis.__cloudTest.elements.get("languageCoachProficiencyLevel")} = {}) => {
        frameworkLabel.textContent = profile?.levelFramework?.label || "";
        replace(select, profile?.levels?.map((level) => ({id: level.id, label: level.label + " — " + level.description})) || []);
        return profile?.levels?.[0] || null;
      };
      export const createLanguageCoachController = ({onStateChange, setWorkflowStatus}) => {
        const profiles = populateLanguageCoachTargetOptions();
        const applyProfile = () => populateLanguageCoachLevelOptions({profile: profiles.find((item) => item.id === globalThis.__cloudTest.elements.get("languageCoachTargetLanguage").value)});
        applyProfile();
        globalThis.__cloudTest.elements.get("languageCoachMode").addEventListener("change", onStateChange);
        globalThis.__cloudTest.elements.get("languageCoachTargetLanguage").addEventListener("change", () => { applyProfile(); onStateChange(); });
        const ids = ["languageCoachTargetLanguage", "languageCoachProficiencyLevel", "languageCoachMode", "languageCoachTopic", "languageCoachLearnerInput", "languageCoachCorrectionStyle", "languageCoachExplanationLanguage", "languageCoachReplyLength", "languageCoachContext", "languageCoachExtraRequirements"];
        return {
          workflow: "language_practice",
          localHelp: "Phản hồi Language Coach chỉ là tư vấn; không có tool hoặc hành động hệ thống.",
          localSubject: "Nội dung luyện ngoại ngữ",
          buildRequest() {
            if (globalThis.__cloudTest.languageError) throw new LanguageError();
            const values = {workflow: "language_practice"};
            globalThis.__cloudTest.buildInputs.push(values);
            return {workflow: "language_practice", objective: "Language", constraints: [], recipient: null};
          },
          clearValidationStatus() {},
          focus() { globalThis.__cloudTest.elements.get("languageCoachTopic").focus(); },
          handleValidationError(error) {
            if (!(error instanceof LanguageError)) return false;
            setWorkflowStatus(error.message, "error");
            globalThis.__cloudTest.elements.get(error.field).focus(); return true;
          },
          reset() { applyProfile(); },
          setState({active, locked}) {
            globalThis.__cloudTest.elements.get("cloudLanguageCoachFields").hidden = !active;
            for (const id of ids) globalThis.__cloudTest.elements.get(id).disabled = locked || !active;
            globalThis.__cloudTest.elements.get("languageCoachLearnerInput").required = active && globalThis.__cloudTest.elements.get("languageCoachMode").value === "grammar_focus";
          },
        };
      };
    `),
  ],
  [
    '"./specialist-workflow-registry.js"',
    JSON.stringify(dataModule(workflowRegistrySource)),
  ],
  [
    '"./cloud-handoff-request.js"',
    stub(`
      export class CloudHandoffRequestValidationError extends Error {}
      export class LanguageCoachValidationError extends Error {
        constructor(field, message) {
          super(message);
          this.field = field;
        }
      }
      export class MentorPlanValidationError extends Error {
        constructor(field, message) {
          super(message);
          this.field = field;
        }
      }
      export class ResearchFormValidationError extends Error {}
      export const buildCloudHandoffRequest = (values) => {
        globalThis.__cloudTest.buildInputs.push(values);
        if (globalThis.__cloudTest.mentorError) {
          throw new MentorPlanValidationError(
            "mentorTopic",
            "Chủ đề là thông tin bắt buộc.",
          );
        }
        if (globalThis.__cloudTest.languageError) {
          throw new LanguageCoachValidationError(
            "languageCoachTopic",
            "Chủ đề là thông tin bắt buộc.",
          );
        }
        return {
          workflow: values.workflow,
          objective: values.workflow === "language_practice"
            ? "Luyện hội thoại tiếng Anh"
            : "Nghiên cứu public",
          constraints: [],
          recipient: null,
        };
      };
    `),
  ],
  [
    '"./language-coach-registry.js"',
    stub(`
      const english = Object.freeze({
        id: "en",
        label: "English",
        targetName: "tiếng Anh",
        levelFramework: Object.freeze({ id: "cefr", label: "CEFR" }),
        levels: Object.freeze([
          Object.freeze({ id: "pre_a1", label: "Trước A1", description: "mới làm quen" }),
          Object.freeze({ id: "a1", label: "A1", description: "sơ cấp ban đầu" }),
          Object.freeze({ id: "a2", label: "A2", description: "sơ cấp" }),
        ]),
      });
      export const listLanguageCoachLanguages = () => Object.freeze([english]);
      export const getLanguageCoachLanguage = (id) => id === "en" ? english : null;
    `),
  ],
  [
    '"./cloud-prompt-preview.js"',
    stub("export const parseCloudPromptPreview = () => true;"),
  ],
  [
    '"./cloud-handoff-state.js"',
    stub(`
      export const activeCloudExecutionId = () => globalThis.__cloudTest.activeId;
      export const activeSpecialistExecution = () => globalThis.__cloudTest.activeId
        ? Object.freeze({
            executionId: globalThis.__cloudTest.activeId,
            expectedChannel: globalThis.__cloudTest.expectedChannel || null,
          })
        : null;
      export const clearCloudExecutionId = () => { globalThis.__cloudTest.activeId = ""; };
      export const createCloudClientRequestId = () => "1234567890abcdef1234567890abcdef";
      export const rememberCloudExecutionId = (value) => { globalThis.__cloudTest.activeId = value; };
      export const rememberSpecialistExecution = (value, expectedChannel) => {
        globalThis.__cloudTest.activeId = value;
        globalThis.__cloudTest.expectedChannel = expectedChannel;
      };
    `),
  ],
  [
    '"./cloud-handoff-view.js?v=20260916-todo-preview-1"',
    stub(`
      export const applyCloudAvailability = (value) => Object.freeze({
        apiAvailable: value.api_available === true,
        localAvailable: value.local_available === true,
        localWorkflows: Object.freeze(
          Array.isArray(value.local_workflows) ? [...value.local_workflows] : [],
        ),
        manualAvailable: value.manual_available === true,
      });
      export const applyCloudHandoffSnapshot = (value) => {
        globalThis.__cloudTest.snapshots.push(value);
        return value.state || "prepared";
      };
      export const resetCloudHandoffView = () => { globalThis.__cloudTest.resets += 1; };
      export const setCloudWorkflowStatus = (message = "", kind = "info") => {
        globalThis.__cloudTest.status = { message, kind };
      };
    `),
  ],
  [
    '"./feedback.js"',
    stub("export const showToast = () => {};"),
  ],
  [
    '"./session.js"',
    stub("export const rememberActiveSession = (...args) => { globalThis.__cloudTest.rememberedSession = args; };"),
  ],
  [
    '"./mentor-todo-controller.js"',
    stub(`
      export const createMentorTodoController = ({approvalPort, onFailure}) => {
        const controller = {
          initialize() { globalThis.__cloudTest.mentorTodoInitialized = true; return true; },
          async stage(value) { globalThis.__cloudTest.mentorTodoStage = value; },
        };
        globalThis.__cloudTest.mentorTodoController = controller;
        return controller;
      };
    `),
  ],
  [
    '"./mentor-project-execution-controller.js"',
    stub(`
      export const createMentorProjectExecutionController = ({mentorTodoController}) => ({
        initialize() {
          globalThis.__cloudTest.mentorProjectInitialized = true;
          globalThis.__cloudTest.mentorProjectTodoDependency = mentorTodoController;
          return true;
        },
      });
    `),
  ],
  [
    '"./research-dynamic-form.js"',
    stub(`
      export const initializeResearchDynamicForm = () => globalThis.__cloudTest.research;
      export const setResearchDynamicFormStatus = (message = "", kind = "info") => {
        globalThis.__cloudTest.researchStatus = { message, kind };
      };
    `),
  ],
  [
    '"./manual-specialist-controller.js"',
    stub(`
      export const createManualSpecialistController = ({
        applySnapshot,
        availability,
        handleFailure,
        operationGate,
        setLocked,
        setStatus,
        validateSnapshot,
      }) => ({
        async copyPrompt() {},
        async submitResult() {
          if (operationGate.active() || !availability().manualAvailable) return;
          const executionId = globalThis.__cloudTest.activeId;
          const input = globalThis.__cloudTest.elements.get("cloudResultInput");
          const rawResult = input.value.trim();
          if (!executionId || !rawResult) {
            setStatus("Hãy dán toàn bộ JSON AI trả về.", "error"); input.focus(); return;
          }
          if (!operationGate.begin()) return;
          setLocked(); setStatus("Orchestrator đang kiểm tra kết quả…");
          try {
            const value = await globalThis.__cloudTest.api(
              "/orchestrator/cloud/handoffs/" + executionId + "/result",
              {method: "POST", body: JSON.stringify({raw_result: rawResult})},
            );
            validateSnapshot(value, "manual");
            input.value = "";
            globalThis.__cloudTest.activeId = value.execution_id;
            globalThis.__cloudTest.expectedChannel = "manual";
            applySnapshot(value, "manual"); setLocked(true);
          } catch (error) {
            handleFailure(error, "Kết quả chưa được chấp nhận."); input.focus();
          } finally {
            operationGate.finish(); setLocked();
          }
        },
      });
    `),
  ],
  [
    '"./specialist-workspace.js?v=20260916-todo-preview-1"',
    stub(`
      export const createSpecialistWorkspaceCoordinator = ({
        onAvailability,
        onFailure,
        restoreSession,
      }) => {
        const refreshStatus = async () => {
          try {
            const value = globalThis.__cloudTest.statusResponse;
            onAvailability(Object.freeze({
              apiAvailable: value.api_available === true,
              localAvailable: value.local_available === true,
              localWorkflows: Object.freeze(
                Array.isArray(value.local_workflows) ? [...value.local_workflows] : [],
              ),
              manualAvailable: value.manual_available === true,
            }));
            return value;
          } catch (error) {
            onFailure(error);
            throw error;
          }
        };
        return Object.freeze({
          initialize() {
            void refreshStatus().then(restoreSession).catch(() => {});
            return true;
          },
          refresh: refreshStatus,
          refreshStatus,
        });
      };
    `),
  ],
  [
    '"./ui.js"',
    stub(
      "export const element = (id) => globalThis.__cloudTest.elements.get(id);",
    ),
  ],
]);

let controllerSource = await readFile(
  new URL("../../src/interfaces/static/js/cloud-handoff.js", import.meta.url),
  "utf8",
);
for (const [specifier, replacement] of replacements) {
  controllerSource = controllerSource.replace(specifier, replacement);
}

class FakeElement {
  constructor(ownerDocument) {
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.checked = false;
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.listeners = new Map();
    this.required = false;
    this.value = "";
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  addEventListener(name, callback) {
    const listeners = this.listeners.get(name) || [];
    listeners.push(callback);
    this.listeners.set(name, listeners);
  }

  dispatch(name) {
    if (name === "click" && this.disabled) return false;
    const event = { preventDefault() {} };
    for (const callback of this.listeners.get(name) || []) callback(event);
    return true;
  }

  focus() {
    this.focused = true;
  }

  reset() {
    for (const item of globalThis.__cloudTest.elements.values()) {
      item.checked = false;
    }
  }
}

class FakeDocument {
  createElement() {
    return new FakeElement(this);
  }
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

function tick() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

test("locks New and duplicate submits while handoff requests are in flight", async () => {
  const elementIds = [
    "cloudWorkflow",
    "cloudExecutionChannelFields",
    "cloudExecutionChannel",
    "cloudExecutionChannelHelp",
    "cloudResearchFields",
    "cloudMentorFields",
    "cloudLanguageCoachFields",
    "cloudRecipientFields",
    "cloudEmailFields",
    "cloudRecipient",
    "cloudObjective",
    "cloudConstraints",
    "cloudPublicConfirmation",
    "cloudPublicConfirmationRow",
    "cloudRequestPrivacyNotice",
    "prepareCloudPromptButton",
    "newCloudHandoffButton",
    "saveSpecialistKnowledgeButton",
    "saveSpecialistKnowledgeStatus",
    "cloudResultInput",
    "submitCloudResultButton",
    "refreshCloudStatusButton",
    "cloudHandoffForm",
    "copyCloudPromptButton",
    "cloudPromptHeading",
    "researchDynamicFieldsStatus",
    "mentorPlanType",
    "mentorTopic",
    "mentorDesiredOutcome",
    "mentorCurrentLevel",
    "mentorWeeks",
    "mentorSessionsPerWeek",
    "mentorMinutesPerSession",
    "mentorApproach",
    "mentorLanguage",
    "mentorBackground",
    "mentorExtraRequirements",
    "languageCoachTargetLanguage",
    "languageCoachProficiencyLevel",
    "languageCoachLevelFramework",
    "languageCoachMode",
    "languageCoachTopic",
    "languageCoachLearnerInput",
    "languageCoachCorrectionStyle",
    "languageCoachExplanationLanguage",
    "languageCoachReplyLength",
    "languageCoachContext",
    "languageCoachExtraRequirements",
  ];
  const documentRef = new FakeDocument();
  const elements = new Map(
    elementIds.map((id) => [id, new FakeElement(documentRef)]),
  );
  const localOption = new FakeElement(documentRef);
  localOption.value = "local";
  const manualOption = new FakeElement(documentRef);
  manualOption.value = "manual";
  const cloudOption = new FakeElement(documentRef);
  cloudOption.value = "cloud";
  elements.get("cloudExecutionChannel").children = [
    localOption,
    manualOption,
    cloudOption,
  ];
  elements.get("cloudExecutionChannel").value = "local";
  elements.get("cloudWorkflow").value = "public_research";
  const prepareResponse = deferred();
  const resultResponse = deferred();
  const calls = [];
  globalThis.__cloudTest = {
    activeId: "",
    elements,
    resets: 0,
    research: {
      focus() {},
      focusField(field) {
        globalThis.__cloudTest.focusedResearchField = field;
        return true;
      },
      reset() {},
      setDisabled() {},
      setValues(value) {
        globalThis.__cloudTest.researchValues = structuredClone(value);
      },
      values() {
        if (globalThis.__cloudTest.failOnResearchRead) {
          throw new Error("Research form must not be read for this workflow");
        }
        return structuredClone(globalThis.__cloudTest.researchValues);
      },
    },
    buildInputs: [],
    failOnResearchRead: false,
    researchValues: {
      intent: "understand",
      intentFields: { depth: "standard", includeExamples: true },
      knowledgeLevel: "basic",
      outputFormat: "summary_with_sources",
      topic: "chủ đề cũ",
    },
    researchStatus: {},
    statusResponse: {
      available: true,
      api_available: false,
      local_available: true,
      local_workflows: ["language_practice", "email_draft", "learning_plan"],
      manual_available: true,
      message: "Local Language Coach đã sẵn sàng.",
    },
    snapshots: [],
    status: {},
    api(path, options) {
      calls.push({ options, path });
      if (path === "/orchestrator/cloud/status") {
        return Promise.resolve(structuredClone(globalThis.__cloudTest.statusResponse));
      }
      if (path === "/orchestrator/cloud/handoffs") {
        const body = JSON.parse(options.body);
        if (body.workflow === "language_practice") {
          return Promise.resolve({
            execution_id: "c".repeat(32),
            execution_channel:
              globalThis.__cloudTest.responseChannelOverride ||
              body.execution_channel,
            state: "prepared",
            workflow: "language_practice",
          });
        }
        return prepareResponse.promise;
      }
      if (path.startsWith("/projects?status=")) {
        const status = path.includes("status=active") ? "active" : "paused";
        return Promise.resolve({items: [{id: status === "active" ? 7 : 8, title: status, status}]});
      }
      if (path.includes("/mentor-project-execution?project_id=")) {
        return Promise.resolve({schema_version: "mentor_project_execution.v1", project: {id: 7}});
      }
      if (path.endsWith("/mentor-project-execution/actions")) {
        if (globalThis.__cloudTest.phase11Conflict) {
          throw new Error(
            "Sequence milestone đã được dùng. Hãy chọn sequence khác rồi tạo preview lại.",
          );
        }
        return Promise.resolve({
          status: "approval_required",
          session_id: "phase11-session",
          pending_approval: {id: "phase11-approval"},
        });
      }
      if (path.endsWith("/mentor-todo-proposals")) {
        return Promise.resolve({
          session_id: "phase11-todo-session",
          pending_approvals: [{id: "phase11-todo-approval"}],
        });
      }
      if (path.endsWith("/knowledge-proposal")) {
        return Promise.resolve({
          session_id: "remote-knowledge-session-test",
          pending_approval: { id: "remote-knowledge-action-test" },
        });
      }
      if (path.endsWith("/result")) return resultResponse.promise;
      throw new Error(`Unexpected test path: ${path}`);
    },
  };
  const controller = await import(dataModule(controllerSource));

  const cloudHandoff = controller.initializeCloudHandoff({
    approvalPort: {
      render(...args) {
        globalThis.__cloudTest.renderedApprovals = args;
      },
    },
  });
  await tick();
  assert.equal(
    elements.get("prepareCloudPromptButton").textContent,
    "Chuẩn bị yêu cầu nghiên cứu",
  );
  assert.equal(elements.get("cloudExecutionChannel").value, "local");
  assert.equal(typeof cloudHandoff.refreshStatus, "function");
  assert.equal(typeof cloudHandoff.refresh, "function");
  assert.equal(globalThis.__cloudTest.mentorTodoInitialized, true);
  assert.equal(globalThis.__cloudTest.mentorProjectInitialized, true);
  assert.equal(
    globalThis.__cloudTest.mentorProjectTodoDependency,
    globalThis.__cloudTest.mentorTodoController,
  );
  assert.deepEqual(
    elements.get("languageCoachTargetLanguage").children.map((option) => ({
      label: option.textContent,
      value: option.value,
    })),
    [{ label: "English", value: "en" }],
  );
  assert.equal(
    elements.get("languageCoachLevelFramework").textContent,
    "CEFR",
  );
  assert.deepEqual(
    elements.get("languageCoachProficiencyLevel").children.map(
      (option) => option.value,
    ),
    ["pre_a1", "a1", "a2"],
  );
  assert.equal(
    elements.get("languageCoachProficiencyLevel").children[0].textContent,
    "Trước A1 — mới làm quen",
  );
  const callsBeforeDraft = calls.length;
  elements.get("cloudPublicConfirmation").checked = true;
  assert.deepEqual(cloudHandoff.prefillResearchDraft("học tiếng Anh"), {
    prepared: true,
  });
  assert.equal(elements.get("cloudWorkflow").value, "public_research");
  assert.equal(globalThis.__cloudTest.researchValues.topic, "học tiếng Anh");
  assert.deepEqual(globalThis.__cloudTest.researchValues.intentFields, {
    depth: "standard",
    includeExamples: true,
  });
  assert.equal(elements.get("cloudPublicConfirmation").checked, false);
  assert.equal(globalThis.__cloudTest.focusedResearchField, "topic");
  assert.equal(calls.length, callsBeforeDraft);
  assert.match(
    globalThis.__cloudTest.status.message,
    /Chưa chuẩn bị hoặc gửi yêu cầu/u,
  );
  elements.get("cloudWorkflow").value = "email_draft";
  elements.get("cloudWorkflow").dispatch("change");
  assert.equal(elements.get("cloudResearchFields").hidden, true);
  assert.equal(elements.get("cloudRecipientFields").hidden, false);
  assert.equal(elements.get("cloudEmailFields").hidden, false);
  assert.equal(elements.get("cloudRecipient").required, true);
  assert.equal(elements.get("cloudExecutionChannelFields").hidden, false);
  assert.equal(localOption.disabled, false);
  assert.equal(manualOption.disabled, false);
  assert.equal(cloudOption.disabled, true);
  assert.equal(
    elements.get("prepareCloudPromptButton").textContent,
    "Soạn bản nháp trên máy",
  );
  assert.equal(elements.get("cloudPublicConfirmationRow").hidden, true);
  elements.get("cloudWorkflow").value = "learning_plan";
  elements.get("cloudWorkflow").dispatch("change");
  assert.equal(elements.get("cloudResearchFields").hidden, true);
  assert.equal(elements.get("cloudMentorFields").hidden, false);
  assert.equal(elements.get("cloudEmailFields").hidden, true);
  assert.equal(elements.get("mentorTopic").disabled, false);
  assert.equal(elements.get("cloudRecipient").required, false);
  assert.equal(elements.get("cloudExecutionChannelFields").hidden, false);
  assert.equal(localOption.disabled, false);
  assert.equal(manualOption.disabled, false);
  assert.equal(
    elements.get("prepareCloudPromptButton").textContent,
    "Tạo lộ trình trên máy",
  );
  assert.equal(elements.get("cloudPublicConfirmationRow").hidden, true);
  globalThis.__cloudTest.mentorError = true;
  elements.get("cloudHandoffForm").dispatch("submit");
  assert.equal(elements.get("mentorTopic").focused, true);
  assert.match(globalThis.__cloudTest.status.message, /bắt buộc/u);
  assert.equal(
    calls.filter(({ path }) => path === "/orchestrator/cloud/handoffs").length,
    0,
  );
  globalThis.__cloudTest.mentorError = false;
  elements.get("cloudWorkflow").value = "language_practice";
  elements.get("languageCoachMode").value = "grammar_focus";
  elements.get("cloudWorkflow").dispatch("change");
  assert.equal(elements.get("cloudResearchFields").hidden, true);
  assert.equal(elements.get("cloudMentorFields").hidden, true);
  assert.equal(elements.get("cloudLanguageCoachFields").hidden, false);
  assert.equal(elements.get("languageCoachTopic").disabled, false);
  assert.equal(elements.get("languageCoachLearnerInput").required, true);
  elements.get("languageCoachMode").value = "role_play";
  elements.get("languageCoachMode").dispatch("change");
  assert.equal(elements.get("languageCoachLearnerInput").required, false);
  assert.equal(
    elements.get("prepareCloudPromptButton").textContent,
    "Bắt đầu luyện trên máy",
  );
  assert.equal(elements.get("cloudExecutionChannelFields").hidden, false);
  assert.equal(elements.get("cloudPublicConfirmationRow").hidden, true);
  assert.equal(localOption.disabled, false);
  assert.equal(cloudOption.disabled, true);
  assert.match(
    elements.get("cloudRequestPrivacyNotice").textContent,
    /xử lý trên máy/u,
  );
  globalThis.__cloudTest.languageError = true;
  elements.get("cloudHandoffForm").dispatch("submit");
  assert.equal(elements.get("languageCoachTopic").focused, true);
  assert.match(globalThis.__cloudTest.status.message, /bắt buộc/u);
  assert.equal(
    calls.filter(({ path }) => path === "/orchestrator/cloud/handoffs").length,
    0,
  );
  globalThis.__cloudTest.languageError = false;
  globalThis.__cloudTest.failOnResearchRead = true;
  elements.get("cloudPublicConfirmation").checked = false;
  elements.get("cloudHandoffForm").dispatch("submit");
  await tick();
  const languageCalls = calls.filter(({ options, path }) =>
    path === "/orchestrator/cloud/handoffs" &&
    JSON.parse(options.body).workflow === "language_practice"
  );
  assert.equal(languageCalls.length, 1);
  assert.equal(
    JSON.parse(languageCalls[0].options.body).recipient,
    null,
  );
  assert.equal(
    JSON.parse(languageCalls[0].options.body).execution_channel,
    "local",
  );
  assert.equal(
    JSON.parse(languageCalls[0].options.body).public_data_confirmed,
    false,
  );
  const languageBuildInput = globalThis.__cloudTest.buildInputs.at(-1);
  assert.equal(languageBuildInput.workflow, "language_practice");
  assert.equal(
    Object.hasOwn(languageBuildInput, "researchValues"),
    false,
  );
  assert.equal(
    Object.hasOwn(languageBuildInput, "mentorValues"),
    false,
  );
  elements.get("newCloudHandoffButton").dispatch("click");
  globalThis.__cloudTest.failOnResearchRead = false;

  globalThis.__cloudTest.statusResponse.api_available = true;
  await cloudHandoff.refreshStatus();
  assert.equal(cloudOption.disabled, false);
  elements.get("cloudExecutionChannel").value = "cloud";
  elements.get("cloudExecutionChannel").dispatch("change");
  assert.equal(elements.get("cloudPublicConfirmationRow").hidden, false);
  assert.equal(
    elements.get("prepareCloudPromptButton").textContent,
    "Bắt đầu luyện với dịch vụ bên ngoài",
  );
  assert.match(
    elements.get("cloudExecutionChannelHelp").textContent,
    /gửi tới dịch vụ Cloud/u,
  );
  const cloudCallsBeforeConfirmation = calls.filter(({ options, path }) =>
    path === "/orchestrator/cloud/handoffs" &&
    JSON.parse(options.body).workflow === "language_practice"
  ).length;
  elements.get("cloudPublicConfirmation").checked = false;
  elements.get("cloudHandoffForm").dispatch("submit");
  assert.equal(
    calls.filter(({ options, path }) =>
      path === "/orchestrator/cloud/handoffs" &&
      JSON.parse(options.body).workflow === "language_practice"
    ).length,
    cloudCallsBeforeConfirmation,
  );

  const snapshotsBeforeMismatch = globalThis.__cloudTest.snapshots.length;
  globalThis.__cloudTest.responseChannelOverride = "local";
  elements.get("cloudPublicConfirmation").checked = true;
  elements.get("cloudHandoffForm").dispatch("submit");
  await tick();
  assert.equal(globalThis.__cloudTest.activeId, "");
  assert.equal(globalThis.__cloudTest.snapshots.length, snapshotsBeforeMismatch);
  assert.match(globalThis.__cloudTest.status.message, /cách xử lý khác/u);

  globalThis.__cloudTest.responseChannelOverride = "";
  elements.get("cloudHandoffForm").dispatch("submit");
  await tick();
  const latestLanguageBody = JSON.parse(
    calls
      .filter(({ options, path }) =>
        path === "/orchestrator/cloud/handoffs" &&
        JSON.parse(options.body).workflow === "language_practice"
      )
      .at(-1).options.body,
  );
  assert.equal(latestLanguageBody.execution_channel, "cloud");
  assert.equal(latestLanguageBody.public_data_confirmed, true);
  assert.equal(globalThis.__cloudTest.expectedChannel, "cloud");
  elements.get("newCloudHandoffButton").dispatch("click");

  const syntheticJapanese = Object.freeze({
    id: "ja",
    label: "日本語",
    targetName: "tiếng Nhật",
    levelFramework: Object.freeze({ id: "jlpt", label: "JLPT" }),
    levels: Object.freeze([
      Object.freeze({ id: "n5", label: "N5", description: "nhập môn" }),
      Object.freeze({ id: "n4", label: "N4", description: "sơ cấp" }),
    ]),
  });
  const acceptedProfiles = controller.populateLanguageCoachTargetOptions({
    profiles: [syntheticJapanese],
    select: elements.get("languageCoachTargetLanguage"),
  });
  controller.populateLanguageCoachLevelOptions({
    frameworkLabel: elements.get("languageCoachLevelFramework"),
    profile: acceptedProfiles[0],
    select: elements.get("languageCoachProficiencyLevel"),
  });
  assert.equal(elements.get("languageCoachTargetLanguage").value, "ja");
  assert.equal(elements.get("languageCoachLevelFramework").textContent, "JLPT");
  assert.deepEqual(
    elements.get("languageCoachProficiencyLevel").children.map(
      (option) => option.value,
    ),
    ["n5", "n4"],
  );

  elements.get("cloudWorkflow").value = "public_research";
  elements.get("cloudWorkflow").dispatch("change");
  assert.equal(elements.get("cloudResearchFields").hidden, false);
  assert.equal(elements.get("cloudMentorFields").hidden, true);
  assert.equal(elements.get("cloudLanguageCoachFields").hidden, true);
  assert.equal(elements.get("cloudRecipientFields").hidden, true);
  assert.equal(elements.get("cloudEmailFields").hidden, true);
  assert.equal(elements.get("cloudRecipient").required, false);
  const resetsBeforePublicRequest = globalThis.__cloudTest.resets;
  elements.get("cloudPublicConfirmation").checked = true;
  elements.get("cloudHandoffForm").dispatch("submit");

  assert.equal(elements.get("newCloudHandoffButton").disabled, true);
  assert.equal(elements.get("cloudWorkflow").disabled, true);
  assert.equal(elements.get("cloudResultInput").disabled, true);
  elements.get("cloudHandoffForm").dispatch("submit");
  elements.get("newCloudHandoffButton").dispatch("click");
  assert.equal(
    calls.filter(({ options, path }) =>
      path === "/orchestrator/cloud/handoffs" &&
      JSON.parse(options.body).workflow === "public_research"
    ).length,
    1,
  );
  assert.equal(globalThis.__cloudTest.resets, resetsBeforePublicRequest);

  prepareResponse.resolve({
    execution_channel: "manual",
    execution_id: "a".repeat(32),
    state: "prepared",
    workflow: "public_research",
  });
  await tick();
  assert.equal(elements.get("cloudPromptHeading").focused, true);
  assert.equal(elements.get("newCloudHandoffButton").disabled, false);
  assert.equal(elements.get("cloudWorkflow").disabled, true);
  const lockedTopic = globalThis.__cloudTest.researchValues.topic;
  assert.deepEqual(cloudHandoff.prefillResearchDraft("không được ghi đè"), {
    prepared: false,
    reason: "workflow_locked",
  });
  assert.equal(globalThis.__cloudTest.researchValues.topic, lockedTopic);

  elements.get("cloudResultInput").value = "{}";
  elements.get("submitCloudResultButton").dispatch("click");
  assert.equal(elements.get("newCloudHandoffButton").disabled, true);
  elements.get("submitCloudResultButton").dispatch("click");
  assert.equal(calls.filter(({ path }) => path.endsWith("/result")).length, 1);

  resultResponse.resolve({
    execution_channel: "manual",
    execution_id: "b".repeat(32),
    state: "prepared",
    workflow: "email_draft",
    step_id: "s2",
    completed_steps: 1,
    total_steps: 2,
    prompt: "Prompt bước hai",
  });
  await tick();
  assert.equal(elements.get("newCloudHandoffButton").disabled, false);
  assert.equal(globalThis.__cloudTest.snapshots.at(-1).state, "prepared");
  assert.equal(globalThis.__cloudTest.snapshots.at(-1).step_id, "s2");
  assert.equal(globalThis.__cloudTest.activeId, "b".repeat(32));
  assert.equal(globalThis.__cloudTest.expectedChannel, "manual");

  elements.get("saveSpecialistKnowledgeButton").dispatch("click");
  await tick();
  assert.equal(
    calls.at(-1).path,
    `/orchestrator/cloud/handoffs/${"b".repeat(32)}/knowledge-proposal`,
  );
  assert.deepEqual(globalThis.__cloudTest.rememberedSession, [
    "remote-knowledge-session-test",
    "local_assistant",
  ]);
  assert.deepEqual(globalThis.__cloudTest.renderedApprovals, [
    [{ id: "remote-knowledge-action-test" }],
    { focus: true },
  ]);
  assert.match(
    elements.get("saveSpecialistKnowledgeStatus").textContent,
    /chưa có dữ liệu nào bị thay đổi/u,
  );
});
