import { state } from "./state.js";
import { apiErrorMessage } from "./api-error.js";
import {
  applyAccessCapabilities,
  dashboardRequestAllowed,
} from "./access-capabilities.js?v=20260916-todo-preview-1";

export class ApiError extends Error {
  constructor(message, status, authRevision) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.authRevision = authRevision;
  }
}

function requestHeaders({ omitSession = false } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (state.apiKey) headers["X-API-Key"] = state.apiKey;
  if (state.sessionId && !omitSession) headers["X-Session-ID"] = state.sessionId;
  return headers;
}

export async function api(path, options = {}) {
  const authRevision = state.authRevision;
  if (!dashboardRequestAllowed(path, options)) {
    throw new ApiError(
      "Chức năng này không được profile truy cập hiện tại cho phép.",
      403,
      authRevision,
    );
  }
  let response;
  const { omitSession = false, ...fetchOptions } = options;
  try {
    response = await fetch(path, {
      ...fetchOptions,
      headers: {
        ...requestHeaders({ omitSession }),
        ...options.headers,
      },
    });
  } catch (error) {
    throw new ApiError(
      "Không thể kết nối tới trợ lý trên Mac. Nếu vừa gửi thay đổi, kết quả chưa rõ; kiểm tra trạng thái trước khi gửi lại.",
      0,
      authRevision,
    );
  }
  if (!response.ok) {
    const responseBody = await response.text();
    throw new ApiError(
      apiErrorMessage(responseBody, response.status),
      response.status,
      authRevision,
    );
  }
  return response.json();
}

export async function loadAccessCapabilities() {
  return applyAccessCapabilities(await api("/access-capabilities"));
}

export function isApiKeyFailure(error) {
  return (
    error?.status === 401 ||
    (error?.status === 503 && String(error.message).includes("API_KEY"))
  );
}

export function isAccessDenied(error) {
  return error?.status === 403;
}
